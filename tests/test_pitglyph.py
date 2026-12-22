#!/usr/bin/env python3
# PitGlyph tests.
#
# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Unit tests, plus end-to-end tests against a simulated drive.

The drive replies in TestReplies follow MMC-6. Those for the disc, track and
configuration were generated from the Linux kernel's struct definitions
(include/uapi/linux/cdrom.h), so they are independent of the code they check.

The end-to-end tests need build/macscsi-fake, which "make test" builds from
src/macscsi.c and tests/fake_drive.c.
"""
import contextlib
import csv
import hashlib
import io
import json
import os
import shutil
import signal
import stat
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "src")
sys.path.insert(0, SRC)
from pitglyph import bench, burn, check, cli, drive, drivers, info, mmc, report, scan  # noqa: E402
from pitglyph.picture import CLASSES, RINGS, ScanPicture, TransferPicture, ring_of  # noqa: E402

FAKE = os.environ.get("MACSCSI_FAKE", os.path.join(HERE, "..", "build", "macscsi-fake"))
DVD, CD, BD = scan.KINDS["dvd"], scan.KINDS["cd"], scan.KINDS["bd"]


class TestCommands(unittest.TestCase):
    """Every command byte for byte: lengths and formats sit in different places
    in each, and a drive answers a misplaced one with nothing useful."""

    def test_bytes(self):
        for built, expected in (
                (mmc.get_configuration(), "46000000000000100000"),
                (mmc.read_disc_information(), "51000000000000002200"),
                (mmc.read_track_information(), "52010000000100002400"),
                (mmc.read_format_capacities(), "2300000000000000fc00"),
                (mmc.read_disc_structure(0x0E, 68), "ad0000000000000e00440000"),
                (mmc.read_disc_structure(0, 4096, blu_ray=True), "ad0100000000000010000000"),
                (mmc.read_atip(), "43020400000000001c00"),
                (mmc.get_write_speeds(), "ac0000000000000000400300"),
                (mmc.seek(4096), "2b000000100000000000"),
                (mmc.read_10(2290432, 32), "28000022f30000002000"),
                (mmc.start_stop(True), "1b0000000100"),
                (mmc.set_streaming(), "b60000000000000000001c00"),
                (mmc.set_cd_speed(5540, cav=True), "bb0115a4ffff000000000000")):
            self.assertEqual(built.hex(), expected)
        self.assertEqual(mmc.streaming_limits(5540, 99).hex(),
                         "0000000000000000" "00000063" "000015a4000003e8" "000015a4000003e8")


class TestReplies(unittest.TestCase):
    def test_inquiry(self):
        got = mmc.parse_inquiry(b"\x05\x80\x02\x32\x1f\x00\x00\x00ASUS    SDRW-08D2S-U    BA01")
        self.assertEqual((got["vendor"], got["product"], got["revision"]), ("ASUS", "SDRW-08D2S-U", "BA01"))

    def test_read_capacity(self):
        got = mmc.parse_read_capacity(struct.pack(">II", 2290431, 2048))
        self.assertEqual((got["blocks"], got["bytes"]), (2290432, 4690804736))

    def test_finalised_disc(self):
        got = mmc.parse_disc_information(bytes.fromhex("00200e01010101" + "00" * 27))
        self.assertEqual((got["disc_status"], got["last_session"]), ("complete", "complete"))
        self.assertEqual((got["sessions"], got["last_track"], got["erasable"]), (1, 1, False))

    def test_blank_and_damaged_discs(self):
        blank = mmc.parse_disc_information(bytes.fromhex("00201001010101" + "00" * 27))
        self.assertEqual((blank["disc_status"], blank["erasable"]), ("blank", True))
        damaged = mmc.parse_disc_information(bytes.fromhex("00201a01010101" + "00" * 27))
        self.assertEqual(damaged["last_session"], "reserved/damaged")

    def test_track_information(self):
        got = mmc.parse_track_information(bytes.fromhex(
            "001a010100040101000000001122334400010203000000000022f30000000000"))
        self.assertEqual((got["track_number"], got["track_mode"]), (1, 4))
        self.assertEqual((got["next_writable_lba"], got["free_blocks"], got["track_size_blocks"]),
                         (0x11223344, 0x010203, 2290432))

    def test_get_configuration(self):
        got = mmc.parse_get_configuration(bytes.fromhex("0000001000000014" "00000308" "0014010000100000"))
        self.assertEqual(got["current_profile_name"], "DVD-RW sequential")
        self.assertEqual([(p["name"], p["current"]) for p in got["profiles"]],
                         [("DVD-RW sequential", True), ("DVD-ROM", False)])
        self.assertEqual(got["features"],
                         [{"feature": 0, "name": "Profile list", "version": 0, "current": True}])

    def test_format_capacities(self):
        got = mmc.parse_format_capacities(bytes.fromhex(
            "00000010" "0022f300" "02000800" "00231020" "54000010"))
        self.assertEqual(got, [{"current": "formatted", "blocks": 2290432},
                               {"format_type": 0x15, "blocks": 2297888}])

    def test_dvd_structures(self):
        got = mmc.parse_dvd_physical(bytes.fromhex("00130000" "32020200" "00030000" "0025f2ff" "0000000000"))
        self.assertEqual((got["book_type"], got["part_version"], got["layers"]), ("DVD-RW", 2, 1))
        self.assertEqual((got["data_start_sector"], got["data_end_sector"]), (0x30000, 0x25f2ff))
        self.assertEqual(mmc.parse_dvd_copyright(bytes.fromhex("0006000001fd0000")),
                         {"copy_protection": "CSS or CPPM", "regions": [2]})
        self.assertEqual(mmc.parse_bca(bytes.fromhex("00060000" "deadbeef")), "deadbeef")

    def test_two_layer_disc(self):
        disc = mmc.parse_dvd_physical(bytes.fromhex("00130000" "e2023200" "00030000" "00fcffff" "0022d7ff00"))
        self.assertEqual((disc["layers"], disc["opposite_track_path"]), (2, True))
        self.assertEqual(info.layer_break(disc), 0x22d7ff - 0x30000 + 1)

    def test_manufacturer_codes(self):
        dash = bytearray(68)
        dash[20:27], dash[28:35] = b"\x03OPTODI", b"\x04SCW004"
        self.assertEqual(mmc.parse_media_id_dash(bytes(dash)), "OPTODISCW004")
        plus = bytearray(260)
        plus[23:35] = b"MCC\x00\x00\x00\x00\x00004\x00"
        self.assertEqual(mmc.parse_media_id_plus(bytes(plus)), "MCC-004-000")
        blu_ray = bytearray(4096)
        blu_ray[4:6], blu_ray[104:113], blu_ray[115] = b"DI", b"VERBATIMe", 0
        self.assertEqual(mmc.parse_media_id_blu_ray(bytes(blu_ray)), "VERBAT-IMe-000")
        self.assertEqual(mmc.parse_atip(bytes([0, 26, 0, 0, 0, 0, 0, 0, 97, 24, 1, 0])), "97m24s01f")

    def test_write_speeds(self):
        data = struct.pack(">I4x", 36) + b"".join(struct.pack(">IIII", 0, 0, 0, k) for k in (5540, 8310))
        self.assertEqual(mmc.parse_write_speeds(data), [8310, 5540])

    def test_short_replies_are_rejected(self):
        for name in dir(mmc):
            if name.startswith("parse_"):
                with self.subTest(name), self.assertRaises(ValueError):
                    getattr(mmc, name)(b"\x05\x00")

    def test_sense_in_words(self):
        sense = bytearray(18)
        sense[2], sense[12] = 3, 0x11
        self.assertEqual(mmc.sense_text(bytes(sense)), "unreadable sector (3/11/00)")
        self.assertEqual(mmc.sense_text(bytes(18)), "no reason given")


class TestRealDrives(unittest.TestCase):
    """Answers recorded from real drives. See tests/replies."""

    @classmethod
    def setUpClass(cls):
        with open(os.path.join(HERE, "replies", "asus-sdrw-08d2s-u.json"), encoding="utf-8") as f:
            cls.said = json.load(f)

    def reply(self, name):
        return bytes.fromhex(self.said[name])

    def test_what_an_asus_says_about_itself_and_its_disc(self):
        self.assertEqual(mmc.parse_inquiry(self.reply("inquiry"))["revision"], "BA01")
        config = mmc.parse_get_configuration(self.reply("configuration"))
        self.assertEqual((config["current_profile_name"], len(config["profiles"]), len(config["features"])),
                         ("DVD+R", 12, 30))
        self.assertEqual(mmc.parse_disc_information(self.reply("disc_information"))["disc_status"], "complete")
        self.assertEqual(mmc.parse_track_information(self.reply("track_information"))["track_size_blocks"], 2290352)
        self.assertEqual(mmc.parse_format_capacities(self.reply("format_capacities")),
                         [{"current": "formatted", "blocks": 2295104}])
        self.assertEqual(mmc.parse_write_speeds(self.reply("write_speeds")), [11080, 8310, 5540, 4155])
        self.assertEqual(mmc.parse_media_id_plus(self.reply("manufacturer_code")), "MBIPG101-R05-001")

    def readings(self, start):
        driver = drivers.MediaTek(DVD, 2290352)
        return [driver.decode(bytes.fromhex(r), int(start)) for r in self.said["error_counts"][start]]

    def test_its_readings_are_added_up_eight_at_a_time(self):
        """It moves on 17 sectors for each reading of 16."""
        readings = self.readings("0")
        self.assertEqual([r[0] for r in readings[:4]], [1, 17, 34, 51])
        whole = scan.Scan.load(DVD, [(*r, i * 0.018) for i, r in enumerate(readings)])
        sums = [sum(r[1] for r in readings[i:i + 8]) for i in range(0, 40, 8)]
        self.assertEqual([total for _sector, total in scan.grouped(whole)], sums)
        stats, picture = scan.statistics_of(whole), ScanPicture(DVD, 2290352)
        for sample in whole.samples:
            picture.add([sample])
        self.assertEqual((stats["first"]["max"], stats["first"]["average"]), (243, sum(sums) / 5))
        self.assertEqual((picture.first_max, stats["coverage_pct"]), (243, 94.4))


class TestGrades(unittest.TestCase):
    def grade(self, kind, first, second, unreadable=0):
        stats = {"first": {"max": first, "average": first}, "second": {"max": second}, "unreadable": unreadable}
        return scan.grade_of(kind, stats)["grade"]

    def test_rubric_edges(self):
        for kind, first, second, expected in (
                (DVD, 70, 2, "Excellent"), (DVD, 71, 2, "Good"), (DVD, 70, 3, "Good"),
                (DVD, 140, 3, "Good"), (DVD, 141, 3, "Acceptable"), (DVD, 280, 4, "Acceptable"),
                (DVD, 281, 0, "Poor"), (DVD, 0, 5, "Poor"),
                (CD, 55, 0, "Excellent"), (CD, 220, 0, "Acceptable"), (CD, 1, 1, "Poor"),
                (BD, 3, 7, "Excellent"), (BD, 13, 15, "Acceptable"), (BD, 13.1, 0, "Poor")):
            with self.subTest(kind=kind.name, first=first, second=second):
                self.assertEqual(self.grade(kind, first, second), expected)
        self.assertEqual(self.grade(DVD, 0, 0, unreadable=1), "Bad")


class TestStatistics(unittest.TestCase):
    def setUp(self):
        # 16 ECC blocks, 0.1 s each: one PI error apiece, one block with 6 PI failures
        self.scan = scan.Scan.load(DVD, [(i * 16, 1, 6 if i == 5 else 0, i * 0.1) for i in range(16)])

    def test_statistics(self):
        s = scan.statistics_of(self.scan)
        self.assertEqual(scan.grouped(self.scan), [(0, 8), (128, 8)])
        self.assertEqual((s["first"]["total"], s["first"]["max"], s["second"]["max"]), (16, 8, 6))
        self.assertEqual((s["second"]["over_limit"], s["coverage_pct"]), (1, 100.0))
        self.assertEqual(s["speed_x"]["average"], round(240 / 1.5 / DVD.sectors_1x, 2))

    def test_sums_start_again_after_a_gap(self):
        samples = [(at, 1, 0, 0) for at in (*range(0, 80, 16), *range(320, 512, 16))]
        self.assertEqual(scan.grouped(scan.Scan.load(DVD, samples)), [(0, 5), (320, 8), (448, 4)])

    def test_jitter_statistics(self):
        samples = [(0, 8.0, 2, 1000), (75, 8.04, -1, 998), (150, 8.31, 2, 987), (225, 9.5, 1, 938)]
        stats = scan.jitter_stats(samples)
        self.assertEqual((stats["jitter"], stats["beta"]), ({"average": 8.46, "min": 8.0, "max": 9.5},
                                                            {"average": 1, "min": -1, "max": 2}))
        spread = stats["histogram"]
        self.assertEqual((spread["from"], spread["width"], sum(spread["counts"])), (8.0, 0.1, 4))
        self.assertEqual([i for i, n in enumerate(spread["counts"]) if n], [0, 3, 15])

    def test_neighbouring_trouble_is_one_patch(self):
        samples = [(i * 16, 0, 5 if 10 <= i < 14 or i == 500 else 0, i * 0.01) for i in range(600)]
        patches = scan.trouble_patches(scan.Scan.load(DVD, samples, unreadable=[[320, 480]]))
        self.assertEqual([(p["sector"], p["until"], p["readings"]) for p in patches],
                         [(320, 480, 1), (160, 224, 4), (8000, 8016, 1)])

    def test_picture_agrees_with_the_statistics(self):
        samples = [(i * 16, i % 7, i % 3, i * 0.005) for i in range(20000)]
        whole, whole_picture = scan.Scan.load(DVD, samples), ScanPicture(DVD, 320000)
        for at in range(0, 20000, 333):     # in batches, as a live scan arrives
            whole_picture.add(samples[at:at + 333])
        s = scan.statistics_of(whole)
        self.assertEqual((whole_picture.first_max, whole_picture.second_max), (s["first"]["max"], s["second"]["max"]))
        self.assertEqual((whole_picture.first_total, whole_picture.second_total),
                         (s["first"]["total"], s["second"]["total"]))
        self.assertEqual(max(whole_picture.first.values()), s["first"]["max"])

    def test_rings(self):
        rings = [ring_of(s, "dvd") for s in range(0, 2295104, 1000)]
        self.assertEqual((rings[0], rings[-1]), (0, RINGS - 1))
        self.assertEqual(rings, sorted(rings))
        half = 2086912                      # a two-layer disc comes back inwards
        self.assertEqual(ring_of(2 * half - 1, "dvd", half), 0)
        self.assertEqual(ring_of(half - 1, "dvd", half), ring_of(half + 1, "dvd", half))

    def test_slow_stretches_are_marked(self):
        result = bench.Transfer()
        result.steps = [[i * 512, 512, 0.5 if i == 40 else 0.1, "good"] for i in range(80)]
        bench.mark_slow(result)
        self.assertEqual([i for i, s in enumerate(result.steps) if s[3] == "slow"], [40])
        # A long slow stretch, on a disc that speeds up from 3.3x to 8x as they do
        result.steps = [[i * 512, 512, (1 if 900 <= i < 940 else .3) / (3.3 + 4.7 * i / 2000), "good"]
                        for i in range(2000)]
        bench.mark_slow(result)
        self.assertEqual([i for i, s in enumerate(result.steps) if s[3] == "slow"], list(range(900, 940)))


class TestMounting(unittest.TestCase):
    DISC = drive.Drive("id:1", "IODVDServices", "disk5", "ASUS", "X", "1", "DVD-RW", "USB")

    def test_mounted_disc_needs_permission(self):
        with mock.patch.object(drive, "mount_points", return_value=["/Volumes/Film"]):
            with self.assertRaisesRegex(drive.DriveError, "--unmount"):
                drive.release_from_macos(self.DISC, unmount=False)
            with mock.patch.object(drive, "_diskutil") as diskutil:
                diskutil.return_value = mock.Mock(returncode=0)
                drive.release_from_macos(self.DISC, unmount=True)
                diskutil.assert_called_once_with("unmountDisk", "disk5")
                diskutil.return_value = mock.Mock(returncode=1, stdout=b"in use by Finder")
                with self.assertRaisesRegex(drive.DriveError, "something is using it"):
                    drive.release_from_macos(self.DISC, unmount=True)

    def test_mount_points_are_found_on_partitions_too(self):
        plist = (b'<?xml version="1.0"?><plist version="1.0"><dict><key>AllDisksAndPartitions</key><array><dict>'
                 b'<key>DeviceIdentifier</key><string>disk5</string><key>Partitions</key><array><dict>'
                 b'<key>MountPoint</key><string>/Volumes/Data</string></dict></array></dict></array></dict></plist>')
        with mock.patch.object(drive, "_diskutil", return_value=mock.Mock(returncode=0, stdout=plist)):
            self.assertEqual(drive.mount_points("disk5"), ["/Volumes/Data"])


@unittest.skipUnless(os.path.isfile(FAKE), "simulated drive not built (run: make test)")
class Simulated(unittest.TestCase):
    BLOCKS = 65536

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", self.folder], check=False))
        self.use()

    def use(self, **env):
        """Choose the simulated disc and fault for the rest of this test."""
        base = {k: v for k, v in os.environ.items() if not k.startswith("FAKE_")}
        base.update(MACSCSI=FAKE, FAKE_BLOCKS=str(self.BLOCKS))
        base.update({k: str(v) for k, v in env.items()})
        patcher = mock.patch.dict(os.environ, base, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def cli(self, *args):
        """Run a command. Returns (exit code, stdout, stderr)."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def saving(self, *args):
        return self.cli(*args, "--out-dir", self.folder)

    def paths(self, ending):
        """Saved files with this ending, oldest first."""
        paths = [os.path.join(self.folder, n) for n in os.listdir(self.folder) if n.endswith(ending)]
        return sorted(paths, key=lambda p: os.stat(p).st_mtime_ns)

    def saved(self, ending):
        """The newest saved file with this ending, opened by its own kind."""
        with open(self.paths(ending)[-1], newline="", encoding="utf-8") as f:
            return json.load(f) if ending.endswith(".json") else \
                list(csv.DictReader(f)) if ending.endswith(".csv") else f.read()


def connect():
    return drive.Session(drive.pick_drive(None).selector)


class TestDrives(Simulated):
    def test_finding_a_drive(self):
        for text in (None, "auto", "disk5", "/dev/rdisk5", "IODVDServices/0", "id:1003"):
            with self.subTest(text):
                self.assertEqual(drive.pick_drive(text).product, "SDRW-08D2S-U")
        with self.assertRaisesRegex(drive.DriveError, "disk9"):
            drive.pick_drive("disk9")

    def test_two_drives_must_be_told_apart(self):
        self.use(FAKE_DRIVE="two")
        with self.assertRaisesRegex(drive.DriveError, "disk6"):
            drive.pick_drive(None)
        self.assertEqual(drive.pick_drive("disk6").selector, "id:1004")

    def test_open_failures_say_what_to_do(self):
        for fault, advice in (("mounted", "diskutil unmountDisk"), ("denied", "Documents")):
            self.use(FAKE_DRIVE=fault)
            with self.subTest(fault), self.assertRaisesRegex(drive.DriveError, advice):
                connect()

    def test_a_malformed_command_does_not_break_the_connection(self):
        with connect() as session:
            with self.assertRaises(drive.DriveError):
                session.execute(b"\x12\x00\x00", alloc=36)
            self.assertTrue(session.execute(mmc.INQUIRY, alloc=36).ok)

    def test_list(self):
        self.assertIn("DVD-RW in disk5", self.cli("list")[1])
        self.assertEqual(json.loads(self.cli("list", "--json")[1])[0]["connection"], "USB 1c6b:a223")
        self.use(FAKE_DRIVE="empty")
        self.assertIn("no disc", self.cli("list")[1])


class TestInfo(Simulated):
    def test_dvd(self):
        details = json.loads(self.cli("info", "--json")[1])
        disc = details["disc"]
        self.assertEqual((disc["type"], disc["manufacturer_code"], disc["book_type"]),
                         ("DVD-RW sequential", "FAKEDISC0001", "DVD-RW"))
        self.assertEqual((disc["disc_status"], disc["blocks"]), ("complete", self.BLOCKS))
        self.assertEqual(disc["copy_protection"], "none")
        self.assertIn("burst cutting area", details["unavailable"])

    def test_text_panel(self):
        code, out, _err = self.cli("info", "--timing")
        self.assertEqual(code, 0)
        for text in ("FAKEDISC0001", "6x, 4x, 2x", "* DVD-RW sequential", "* Profile list",
                     "Real-time streaming", "Spin down"):
            self.assertIn(text, out)

    def test_cd_and_blu_ray_codes(self):
        for disc, code in (("cd", "97m24s01f"), ("bd", "FAKEBD-R01-001")):
            self.use(FAKE_DISC=disc)
            self.assertEqual(json.loads(self.cli("info", "--json")[1])["disc"]["manufacturer_code"], code)

    def test_layers_of_a_blu_ray_disc(self):
        self.use(FAKE_DISC="bd")
        disc = json.loads(self.cli("info", "--json")[1])["disc"]
        self.assertEqual((disc["layers"], info.layer_break(disc)), (2, self.BLOCKS // 2))

    def test_last_resort_is_labelled(self):
        tool = os.path.join(self.folder, "dvd+rw-mediainfo")
        with open(tool, "w", encoding="ascii") as f:
            f.write('#!/bin/sh\necho "INQUIRY: [ASUS    ][SDRW-08D2S-U    ][BA01] from $1"\n')
        os.chmod(tool, 0o755)
        self.use(FAKE_DRIVE="denied", PATH=self.folder + os.pathsep + os.environ["PATH"])
        code, out, _err = self.cli("info")
        self.assertEqual(code, 0)
        self.assertIn("could not be opened directly", out)
        self.assertIn("These details come from dvd+rw-mediainfo instead", out)
        self.assertIn("from /dev/rdisk5", out)
        self.assertEqual(json.loads(self.cli("info", "--json")[1])["source"], "dvd+rw-mediainfo")
        os.remove(tool)
        self.assertEqual(self.cli("info")[0], 1)

    def test_empty_drive_still_describes_itself(self):
        self.use(FAKE_DRIVE="empty")
        details = json.loads(self.cli("info", "--json")[1])
        self.assertEqual(details["drive"]["product"], "SDRW-08D2S-U")
        self.assertIsNone(details["disc"])


class TestQuality(Simulated):
    def test_dvd_from_start_to_end(self):
        code, out, _err = self.saving("quality")
        self.assertEqual(code, 0)
        record = self.saved(".json")
        with open(os.path.join(self.folder, record["csv"]), newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual([int(r["sector"]) for r in rows], list(range(0, self.BLOCKS, 16)))
        self.assertEqual(record["stats"]["first"]["total"], sum(int(r["pi_errors"]) for r in rows))
        self.assertEqual(record["stats"]["coverage_pct"], 100.0)
        self.assertEqual((record["grade"]["grade"], record["stopped"]), ("Poor", None))
        self.assertIn("Grade: Poor", out)
        page = self.saved(".html")
        self.assertEqual(page.count("data-at="), 3)
        self.assertIn("Trouble spots", page)
        self.assertGreater(len(self.saved("-spots.csv")), 0)

    def test_cd_and_blu_ray(self):
        for disc, blocks, columns in (("cd", 36000, {"c1", "c2"}), ("bd", 65536, {"ldc", "bis"})):
            self.use(FAKE_DISC=disc, FAKE_BLOCKS=blocks)
            with self.subTest(disc):
                self.assertEqual(self.saving("quality")[0], 0)
                record = self.saved(".json")
                with open(os.path.join(self.folder, record["csv"]), encoding="utf-8") as f:
                    rows = list(csv.DictReader(f))
                self.assertLessEqual(columns, set(rows[0]))
                step = scan.KINDS[disc].step
                self.assertEqual([int(r["sector"]) for r in rows], list(range(0, blocks - step + 1, step)))

    def test_probe(self):
        code, out, _err = self.cli("quality", "--probe-only")
        self.assertEqual(code, 0)
        self.assertIn("Error counts: supported", out)

    def test_jitter_is_measured_if_the_drive_can(self):
        for disc, blocks in (("dvd", self.BLOCKS), ("cd", 36000)):
            self.use(FAKE_MAKER="plextor", FAKE_DISC=disc, FAKE_BLOCKS=blocks)
            with self.subTest(disc):
                out = self.saving("quality")[1]
                self.assertRegex(out, r"Jitter: average 9\.0\d?%, worst 10\.3")
                record, loaded = report.load(self.paths(".html")[-1])
                self.assertEqual(scan.jitter_stats(loaded.jitter)["histogram"], record["jitter"]["histogram"])
                self.assertEqual(sum(record["jitter"]["histogram"]["counts"]), len(loaded.jitter))
                self.assertGreater(record["jitter"]["beta"]["max"], 3)
                self.assertLess(record["jitter"]["beta"]["min"], -1)
                self.assertIn("Spread of jitter", self.saved(".html"))
        self.use()
        self.saving("quality")
        self.assertNotIn("jitter", self.saved(".json"))
        self.assertNotIn("itter", self.saved(".html").replace("--jitter", ""))

    def test_unsupported_drive_is_not_graded(self):
        self.use(FAKE_DRIVE="plain")
        code, out, _err = self.saving("quality")
        self.assertEqual(code, 2)
        self.assertIn("does not report error counts", out)
        self.assertEqual(os.listdir(self.folder), [])

    def test_a_drive_that_never_answers(self):
        self.use(FAKE_DRIVE="silent")
        code, _out, err = self.saving("quality")
        self.assertEqual(code, 1)
        self.assertIn("unplug it and plug it in again", err)

    def test_short_scan_says_so(self):
        _code, out, _err = self.saving("quality", "--mb", "8")
        self.assertIn("only the first 8 MB", out)
        self.assertEqual(self.saved(".json")["end"], 4096)

    def test_a_scratch_does_not_end_the_scan(self):
        self.use(FAKE_DRIVE="scratch")
        self.saving("quality")
        record = self.saved(".json")
        self.assertEqual(record["unreadable"], [[32768, 32880]])
        self.assertEqual(record["grade"]["grade"], "Bad")
        self.assertIsNone(record["stopped"])
        page = self.saved(".html")
        self.assertIn('stroke="var(--lost)" stroke-width="2"', page)
        self.assertIn("Unreadable", page)

    def test_running_out_of_time_does_not_end_the_scan(self):
        self.use(FAKE_DRIVE="slow")
        self.saving("quality")
        record = self.saved(".json")
        self.assertEqual((record["unreadable"], record["stopped"]), ([[32768, 32816]], None))

    def test_a_drive_that_hangs_ends_the_scan_and_saves_it(self):
        with connect() as session:
            session.wait_ready()
            driver = drivers.MediaTek(DVD, self.BLOCKS)
            real = session.execute

            def hangs(cdb, **kw):
                if cdb[0] == 0xF3 and len(sent) > 9:
                    raise drive.NoAnswer(0x01)
                sent.append(cdb)
                return real(cdb, **kw)
            sent = []
            with mock.patch.object(session, "execute", hangs):
                result = scan.run_scan(session, driver, self.BLOCKS)
        self.assertIn("took too long to answer", result.stopped)
        self.assertEqual(len(result.samples), 9)

    def test_a_stuck_drive_ends_the_scan_and_saves_it(self):
        self.use(FAKE_DRIVE="stuck")
        with connect() as session:
            session.wait_ready()
            driver = drivers.MediaTek(DVD, self.BLOCKS)
            result = scan.run_scan(session, driver, self.BLOCKS, stall_seconds=0.2)
        self.assertIn("stopped moving", result.stopped)
        self.assertEqual(result.samples[-1][0], self.BLOCKS // 2)

    def test_nothing_to_scan(self):
        for fault, message in (("empty", "no disc"), ("blank", "blank")):
            self.use(FAKE_DRIVE=fault)
            code, _out, err = self.saving("quality")
            self.assertEqual(code, 1)
            self.assertIn(message, err)

    def test_a_disc_may_end_part_way_through_a_reading(self):
        self.use(FAKE_DISC="cd", FAKE_BLOCKS=9040)
        self.saving("quality")
        record = self.saved(".json")
        self.assertEqual((record["stopped"], record["unreadable"], record["grade"].get("covers")), (None, [], None))

    def test_a_drive_that_moves_on_further_than_it_counts(self):
        for blocks in range(4096, 4096 + 18):       # wherever that leaves it at the end of the disc
            self.use(FAKE_STRIDE=17, FAKE_BLOCKS=blocks)
            with self.subTest(blocks):
                self.saving("quality")
                record = self.saved(".json")
                self.assertEqual((record["stopped"], record["unreadable"]), (None, []))
                self.assertEqual(record["stats"]["coverage_pct"], 94.1)
                rows = self.saved(record["csv"])
                self.assertEqual([int(r["sector"]) for r in rows], list(range(1, blocks - 15, 17)))

    def test_a_scan_can_cover_a_stretch(self):
        with connect() as session:
            session.wait_ready()
            result = scan.run_scan(session, drivers.MediaTek(DVD, self.BLOCKS), 2048, start=1024)
        self.assertEqual([s[0] for s in result.samples], list(range(1024, 2048, 16)))

    def test_answers_past_the_end_are_not_counted(self):
        class Beyond(drivers.MediaTek):
            def read(self, session, sector):
                return (sector + 1, 9, 0) if sector < 160 else (4000, 9000, 9000)
        result = scan.run_scan(Recorder(), Beyond(DVD, 200), 200)
        self.assertEqual((max(s[1] for s in result.samples), result.unreadable, result.stopped), (9, [], None))


class Recorder:
    """Stands in for a drive. Notes each command, and answers from a list of
    (start of the command in hex, reply in hex, or a sense buffer if it is refused)."""

    def __init__(self, *answers):
        self.answers, self.sent = answers, []

    def execute(self, cdb, alloc=0, direction="in", data=b"", **_kw):
        self.sent.append(cdb.hex() + (" " + data.hex() if data else ""))
        for start, reply in self.answers:
            if cdb.hex().startswith(start):
                if isinstance(reply, bytes):
                    return drive.Reply(2, reply, b"")
                return drive.Reply(0, bytes(18), bytes.fromhex(reply).ljust(alloc, b"\0"))
        return drive.Reply(0, bytes(18), bytes(alloc))

    def do(self, cdb, _what, **kw):
        return self.execute(cdb, **kw)


def sense(key, asc, ascq=0):
    return bytes([0x70, 0, key, 0, 0, 0, 0, 10, 0, 0, 0, 0, asc, ascq, 0, 0, 0, 0])


class TestDrivers(Simulated):
    MAKERS = ("", "nec", "asus", "plextor", "benq", "lg")

    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(drivers.LG, "settle", 0)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_each_family_finds_the_same_errors(self):
        for disc, blocks in (("dvd", 8192), ("cd", 9000), ("cdaudio", 9000)):
            for fault in ("", "scratch"):
                found = {}
                for maker in self.MAKERS + (() if disc == "dvd" else ("older", "pioneer")):
                    self.use(FAKE_DISC=disc, FAKE_BLOCKS=blocks, FAKE_DRIVE=fault, FAKE_MAKER=maker)
                    self.assertEqual(self.saving("quality")[0], 0)
                    record = self.saved(".json")
                    del record["stats"]["elapsed_s"], record["stats"]["speed_x"]
                    found[record["driver"]] = [record[k] for k in ("stats", "unreadable", "stopped", "grade")]
                with self.subTest(disc=disc, fault=fault):
                    self.assertEqual(len(found), 6 if disc == "dvd" else 8)
                    first = found["Lite-On / MediaTek"]
                    self.assertEqual({k: v for k, v in found.items() if v != first}, {})

    def test_test_modes_are_left(self):
        for maker, disc, cdb, size in (("lg", "bd", "f30e00000000000000000000", 16),
                                       ("nec", "dvd", "f30300000000000000000000", 8),
                                       ("asus", "cd", "5a003841531000000000", 8),
                                       ("plextor", "dvd", "ea1700000000000000000000", 0),
                                       ("benq", "cd", "f80000000000000002000000", 2)):
            self.use(FAKE_MAKER=maker, FAKE_DISC=disc, FAKE_BLOCKS=4500)
            with self.subTest(maker), connect() as session:
                session.wait_ready()
                driver, _reading = drivers.find_driver(session, scan.KINDS[disc], drive.pick_drive(None).vendor, 4500)
                only_in_test_mode = {"cdb": bytes.fromhex(cdb), "alloc": size, "direction": "in" if size else "none"}
                self.assertIsNone(scan.run_scan(session, driver, 4500).stopped)
                driver.move(session, 0)
                self.assertTrue(session.execute(**only_in_test_mode).ok)
                if maker == "plextor":          # that was its command to leave
                    driver.start(session)
                session.before_closing(session)
                self.assertFalse(session.execute(**only_in_test_mode).ok)

    def test_commands(self):
        """Byte for byte, against what QPxTool sends."""
        for family, kind, expected in (
                (drivers.MediaTek, DVD, ["2b000000000000000000", "f30e00000000000010000000"]),
                (drivers.MediaTek, CD, ["2b000000000000000000", "f30e00000000000000000000"]),
                (drivers.LG, BD, ["2b000000000000000000", "f30e00000000000000000000", "2b000000000000000000",
                                  "f30e00000000000000000000"]),
                (drivers.NEC, DVD, ["2b000000000000000000", "f30100000000000000000000", "f30200000000000001000000",
                                    "f30300000000000000000000", "f30f00000000000000000000"]),
                (drivers.NEC, CD, ["2b000000000000000000", "f30100000000000000000000", "f3020000000000004b000000",
                                   "f30300000000000000000000", "f30f00000000000000000000"]),
                (drivers.Asus, CD, ["5a003841531000000004", "5a003841531000000001", "2b000000000000000000",
                                    "5a003841531000000000", "5a003841531000000002"]),
                (drivers.Plextor, DVD, ["ea1500010000000001120000", "28000000000000001000",
                                        "ea1600000000000000003400", "ea1700000000000000000000"]),
                (drivers.LiteOn, CD, ["2b000000000000000000", *(f"df{c}".ljust(24, "0") for c in (
                                          "a3", "a0000002", "a0", "a0000004", "a0000002", "97")),
                                      *(f"be00000000{at:02x}00000ff80000" for at in range(0, 75, 15)),
                                      *(f"df{c}".ljust(24, "0") for c in ("8209", "8205", "97", "a301"))]),
                (drivers.Pioneer, CD, ["2b000000000000000000",
                                       "3b02e100000000002000 ff0100000060000000004b0000004b00" + "00" * 16,
                                       "3c02e100000000002000"]),
                (drivers.Plextor, CD, ["ea1500010000000000020000",
                                       *(f"be00000000{at:02x}00000ff80000" for at in range(0, 75, 15)),
                                       "ea1601000000000000001a00", "ea1700000000000000000000"]),
                (drivers.BenQ, DVD, ["fdf142454e51000000000000",
                                     "f90000000000000004000000 d20a0e00", "f80000000000000002000000",
                                     "f9000000000000000a000000 c8997900000000000000", "f80000000000000002000000",
                                     "f90000000000000006000000 d49103000000", "f80000000000000002000000",
                                     "f90000000000000004000000 c19a0000", "f80000000000000102000000",
                                     "f90000000000000006000000 d49103000000", "f80000000000000002000000",
                                     "fdf242454e51000000000000"])):
            session = Recorder(("5a003841531000000004", b"ASUS".hex()), ("f800000000000001", "00647664000000030000"))
            driver = family(kind, 1000)
            driver.start(session)
            driver.read(session, 0)
            driver.stop(session)
            with self.subTest(family=family.name, kind=kind.key):
                self.assertEqual(session.sent, expected)

    def test_jitter_commands(self):
        for kind, start, reads, percent in (
                (DVD, "ea1510000000000010000000", [f"2800{at:08x}00001000" for at in range(0, 256, 16)], 8.0),
                (CD, "ea1510010000000000000000", [f"be00000000{at:02x}00000ff80000" for at in range(0, 75, 15)], 12.0)):
            session = Recorder(("ea16", "00" * 10 + "ffec" "03e8"))      # beta -20, jitter 1000
            driver = drivers.Plextor(kind, 1000)
            driver.start_jitter(session)
            jitter, beta, raw = driver.read_jitter(session, 0)
            with self.subTest(kind.key):
                self.assertEqual(session.sent, [start, *reads, "ea1610000000000000001000"])
                self.assertEqual((round(jitter, 6), beta, raw), (percent, -2, 1000))

    def test_a_clock_that_starts_at_two_seconds(self):
        """Some drives give the time on the CD itself, where the data starts at 0:02."""
        driver, times = drivers.MediaTek(CD, 9000), iter(("00000205", "00000300", "00000400"))
        session = Recorder()
        session.execute = lambda *a, **k: drive.Reply(0, bytes(18), bytes.fromhex(next(times)).ljust(16, b"\0"))
        self.assertEqual([driver.read(session, at)[0] for at in (0, 75, 150)], [5, 75, 150])

    def test_answers_that_cannot_be_right_are_left_out(self):
        self.assertEqual(drivers.MediaTek(BD, 1000).decode(bytes.fromhex("0000002026490001"), 32), (32, None, None))
        garbage = Recorder(("3c02e1", "00" * 13 + "ffff"))
        self.assertEqual(drivers.Pioneer(CD, 1000).read(garbage, 75), (75, None, None))
        self.assertEqual(len(garbage.sent), 4)      # asked twice

    def test_the_same_answer_again_and_again_is_not_support(self):
        impatient = mock.patch.object(drivers, "PATIENCE", 0.05)
        with impatient, self.assertRaisesRegex(drivers.NotSupported, "did not move on"):
            drivers.find_driver(Recorder(), DVD, "", 1000)

    def test_a_makers_commands_only_go_to_its_own_drives(self):
        session = Recorder(("f3", sense(5, 0x20)))
        with self.assertRaises(drivers.NotSupported):
            drivers.find_driver(session, DVD, "SONY", 1000)
        self.assertEqual(session.sent, ["2b000000000000000000", "f30e00000000000010000000"])

    def test_damage_at_the_start_does_not_mean_unsupported(self):
        driver, reading = drivers.find_driver(Recorder(("f3", sense(3, 0x11))), DVD, "", 1000)
        self.assertEqual((driver.name, reading), ("Lite-On / MediaTek", None))

    def test_nonsense_is_refused(self):
        for kind, reply in ((CD, "00014b00" "00000000"), (DVD, "0000")):
            session = Recorder(("f3", reply))
            session.execute = lambda *a, r=reply, **k: drive.Reply(0, bytes(18), bytes.fromhex(r))
            with self.subTest(kind.key), self.assertRaises(drivers.NoReading):
                drivers.MediaTek(kind, 1000).read(session, 0)

    def test_a_benq_drive_is_asked_for_a_speed_it_has(self):
        for x, code in ((1, "0c"), (5, "0e"), (8, "05"), (99, "0a")):
            session = Recorder()
            self.assertTrue(drivers.BenQ(DVD, 1000).set_speed(session, x))
            self.assertEqual(session.sent[0], f"f90000000000000004000000 d20a{code}00")


class TestCheck(Simulated):
    def check(self, *args, **env):
        self.use(**env)
        self.assertEqual(self.saving("check", *args)[0], 0)
        record = self.saved(".json")
        return record, {name: works for name, works, _detail in record["rows"]}

    def test_a_drive_that_can_do_everything(self):
        record, works = self.check(FAKE_MAKER="plextor")
        del works["Speed control"]          # the simulated drive is as fast as the computer
        self.assertEqual(set(works.values()), {True}, record["rows"])
        self.assertIn("FAKEDISC0001", record["rows"][1][2])
        self.assertIn("The same place read twice gave 35.9 and 35.9", record["rows"][2][2])
        self.assertIn("9.08% on average", record["rows"][3][2])
        page = self.saved(".html")
        self.assertIn("Drive check", page)
        self.assertIn("Works", page)
        code, out, _err = self.cli("show", self.paths(".json")[-1])
        self.assertEqual(code, 0)
        self.assertIn("Error counts", out)
        self.assertEqual(self.cli("report", self.paths(".json")[-1])[0], 0)

    def test_what_the_drive_answered_is_kept(self):
        record, _works = self.check(FAKE_STRIDE=17)
        counts = record["found"]["error_counts"]
        self.assertEqual(counts["sectors_between_readings"], {"17": 719})
        self.assertEqual([len(p["readings"]) for p in counts["places"]], [121] * 5 + [120])
        self.assertEqual(counts["places"][-1]["stopped"], None)         # right to the end of the disc
        f3 = next(c for c in record["commands"] if c["command"].startswith("f30e") and c["times"] > 9)
        self.assertEqual((f3["times"], len(f3["answers"]), f3["answers"][1][:8]), (121, 40, "00000012"))
        self.assertFalse([c for c in record["commands"] if c["command"].startswith("28")])      # but not the disc

    def test_the_serial_number_is_not_kept(self):
        data = bytes.fromhex("00000000" "0000001b" "010b000400000001"
                             "01080308" + b"SECRET12".hex() + "0107000412345678")
        clean = check.without_serial_number(data)
        self.assertEqual((len(clean), b"SECRET" in clean, clean[-4:].hex()), (len(data), False, "12345678"))
        self.assertEqual(clean.replace(bytes(8), b"SECRET12"), data)

    def test_what_cannot_be_tried(self):
        for fault, name, expected in (("empty", "Error counts", None), ("blank", "Cache", None), ("", "Jitter", None),
                                      ("plain", "Error counts", False), ("scratch", "Read speed", True)):
            with self.subTest(fault):
                record, works = self.check(FAKE_DRIVE=fault)
                self.assertIs(works[name], expected, record["rows"])
                self.assertIs(works["Direct connection"], True)

    def test_speed_control(self):
        for limited, expected in ((2.8, True), (5.8, False)):
            with connect() as session, mock.patch.object(check.Check, "_speed", side_effect=[3.4, 5.9, 8.1, limited]):
                tried = check.Check(session, drive.pick_drive(None))
                tried.disc_details()
                self.assertEqual(tried.read_speed(), (True, "3.4x at the start, 5.9x halfway, 8.1x at the end"))
                works, detail = tried.speed_control()
            self.assertIs(works, expected)
            self.assertEqual(detail, f"asked for 4x, it read at {limited}x halfway. Left alone, at 5.9x")
        with connect() as session:
            tried = check.Check(session, drive.pick_drive(None))
            tried.disc_details()
            self.assertGreater(tried._speed(0.5), 0)

    def test_an_audio_cd(self):
        record, works = self.check(FAKE_DISC="cdaudio", FAKE_BLOCKS=30000)
        self.assertEqual({works[n] for n in ("Error counts", "Read speed", "Seek time")}, {True}, record["rows"])
        self.assertEqual(self.saving("surface")[0], 0)
        self.assertEqual(self.saved(".json")["transfer"]["regions"]["bad"], 0)

    def test_the_untested_command_is_only_sent_if_asked(self):
        for args, sent in ((), False), (("--untested",), True):
            record, _works = self.check(*args, FAKE_DISC="cd", FAKE_BLOCKS=30000)
            self.assertEqual(any(c["command"].startswith("df1b") for c in record["commands"]), sent)

    def test_unplugged_halfway(self):
        self.use()
        with connect() as session:
            real = session.execute

            def gone(cdb, **kw):
                if cdb[0] == 0x28:
                    raise drive.NoAnswer(0x04)
                return real(cdb, **kw)
            session.execute = gone
            result, _check = check.run(session, drive.pick_drive(None), lambda *_a: None, lambda *_a: None)
        self.assertEqual(result["stopped"], "the drive is no longer connected")
        self.assertEqual(result["rows"][-1][:2], ["Read speed", False])

    def test_events(self):
        events = [json.loads(line) for line in self.saving("check", "--events")[1].splitlines()]
        rows = [e["row"] for e in events if e["event"] == "check"]
        self.assertEqual((events[-1]["event"], events[-1]["record"]["rows"]), ("done", rows))
        self.assertEqual([e["stage"] for e in events if e["event"] == "stage"], [r[0] for r in rows[1:]])


class TestTimed(Simulated):
    def image(self):
        """What the simulated disc holds: each sector starts with its number."""
        return b"".join(struct.pack(">I", i) + bytes(2044) for i in range(self.BLOCKS))

    def surface(self, fault, data=None):
        self.use(**({"FAKE_DRIVE": fault} if fault else {}))
        iso = os.path.join(self.folder, "disc.iso")
        with open(iso, "wb") as f:
            f.write(data or self.image())
        code, _out, _err = self.saving("surface", "--iso", iso)
        return code, self.saved(".json")

    def test_clean_disc_matches_its_image(self):
        code, record = self.surface(None)
        self.assertEqual((code, record["image_check"]), (0, "the disc matches the image"))
        self.assertEqual(record["transfer"]["read_mb"], 128.0)
        self.assertIsNotNone(record["transfer"]["cpu_pct"])

    def test_weak_blocks_are_rescued_slowly_and_still_match(self):
        code, record = self.surface("weak")
        self.assertEqual((code, record["image_check"]), (0, "the disc matches the image"))
        self.assertEqual((record["transfer"]["recovered_blocks"], record["transfer"]["unreadable_blocks"]), (4, 0))
        self.assertEqual(record["verdict"], {"title": "Readable", "reason": "1 MB needed a second, slower read."})
        self.assertIn("Needed a retry", self.saved(".html"))

    def test_unreadable_blocks_are_counted_once(self):
        code, record = self.surface("scratch")
        self.assertEqual((code, record["transfer"]["unreadable_blocks"]), (2, 4))
        self.assertEqual(record["transfer"]["regions"]["bad"], 1)
        self.assertIn("DOES NOT MATCH", record["image_check"])
        self.assertEqual(record["verdict"]["reason"], "4 blocks could not be read, even slowly.")

    def test_blocks_the_drive_gives_up_on(self):
        code, record = self.surface("slow")
        self.assertEqual((code, record["stopped"]), (2, None))
        self.assertEqual((record["transfer"]["unreadable_blocks"], record["transfer"]["recovered_blocks"]), (2, 0))

    def test_unplugged_halfway(self):
        class Unplugged:
            def execute(self, cdb, **_kw):
                if int.from_bytes(cdb[2:6], "big") >= 2048:
                    raise drive.NoAnswer(0x04)
                return drive.Reply(0, b"", bytes(32 * 2048))
        result = bench.transfer(bench.ScsiReader(Unplugged()), 8192, block=16)
        self.assertEqual((len(result.steps), result.stopped), (4, "the drive is no longer connected"))

    def test_wrong_image(self):
        wrong = bytearray(self.image())
        wrong[1000] ^= 1
        code, record = self.surface(None, bytes(wrong))
        self.assertEqual(code, 2)
        self.assertIn("DOES NOT MATCH", record["image_check"])

    def test_benchmark(self):
        code, out, _err = self.saving("benchmark", "--samples", "30", "--strokes", "10")
        self.assertEqual(code, 0)
        record = self.saved(".json")
        self.assertEqual({n: s["samples"] for n, s in record["seek"].items()}, {"random": 30, "third": 10, "full": 10})
        self.assertGreater(record["burst"]["burst_mb_s"], 0)
        self.assertIn("spin_up_s", record["spin"])
        page = self.saved(".html")
        for text in ("Transfer rate", "Seek time", "Burst rate", "Spindle"):
            self.assertIn(text, page)
        self.assertIn("random seek", out)

    def test_cache_size(self):
        self.use(FAKE_PACE=1)       # real time, so that a busy computer does not blur the difference
        result = json.loads(self.cli("burst", "--json", "--count", "50")[1])
        self.assertEqual(result["cache_repeats_kb"], 1024, result)
        self.use(FAKE_BLOCKS=8000)
        self.assertIn("MB/s from the drive's cache\n", self.cli("burst")[1])

    def test_seek_strokes_cover_their_distance(self):
        class Still:
            def read(self, lba, count):
                pass
        seeks = bench.seek_test(Still(), 300000, samples=50, strokes=40)
        self.assertEqual({b - a for a, b, _ms in seeks["third"]}, {100000})
        self.assertGreaterEqual(min(abs(b - a) for a, b, _ms in seeks["full"][1:]), 300000 * 0.97)

    def test_reading_without_the_helper(self):
        reader = bench.RawReader.__new__(bench.RawReader)
        path = os.path.join(self.folder, "raw")
        with open(path, "wb") as f:
            f.write(self.image()[:1024 * 2048])
        reader.fd = os.open(path, os.O_RDONLY)
        self.addCleanup(reader.close)
        digest = hashlib.sha256()
        result = bench.transfer(reader, 1024, digest=digest, block=16)
        self.assertEqual(digest.hexdigest(), hashlib.sha256(self.image()[:1024 * 2048]).hexdigest())
        self.assertEqual([s[3] for s in result.steps], ["good", "good"])
        with self.assertRaises(bench.ReadError):
            reader.read(1020, 16)


class TestSavedResults(Simulated):
    def test_round_trip_and_compare(self):
        self.saving("quality")
        self.use(FAKE_DRIVE="scratch")
        self.saving("quality")
        paths = self.paths(".json")
        record, loaded = report.load(paths[0])
        self.assertEqual(scan.statistics_of(loaded)["first"], record["stats"]["first"])
        for ending in (".csv", ".html"):    # any of its files opens the result
            self.assertEqual(report.load(paths[0][:-5] + ending)[0], record)
        code, out, _err = self.saving("compare", *paths)
        self.assertEqual(code, 0)
        with open(out.split("Report: ")[1].strip(), encoding="utf-8") as f:
            page = f.read()
        self.assertIn("Side by side", page)
        self.assertNotIn("different drives or speeds", page)
        code, out, _err = self.cli("show", paths[1])
        self.assertIn("Bad.", out)

    def test_different_discs_cannot_be_compared(self):
        self.saving("quality")
        self.use(FAKE_DISC="cd", FAKE_BLOCKS=9000)
        self.saving("quality")
        paths = self.paths(".json")
        code, _out, err = self.saving("compare", *paths)
        self.assertEqual(code, 1)
        self.assertIn("different kinds of disc", err)

    def test_files_from_version_0_1_still_open(self):
        path = os.path.join(self.folder, "discspeed-20261221-123800.csv")
        with open(path, "w", encoding="utf-8") as f:
            f.write("offset_mb,seconds,mbps,status\n" + "".join(
                f"{i}.000,0.2000,5.000,{'error' if i == 7 else 'ok'}\n" for i in range(40)))
        code, out, _err = self.cli("report", path)
        self.assertEqual(code, 0)
        with open(out.strip(), encoding="utf-8") as f:
            page = f.read()
        self.assertIn("Average 5.24 MB/s (3.79x)", page)
        self.assertIn("1 MB unreadable", page)

    def test_count_axes_have_whole_steps(self):
        for needed, top in ((1, 4), (4, 4), (5, 8), (16, 16), (281, 300), (400, 400), (430, 600)):
            with self.subTest(needed):
                self.assertEqual(report.axis_top(needed, whole=True), top)
        self.assertEqual(report.axis_top(10.4), 12)

    def test_large_numbers_are_written_out(self):
        self.assertEqual([report.num(v) for v in (1234567, 0.25, 12000.0, -34, 0)],
                         ["1,234,567", "0.25", "12,000", "-34", "0"])

    def test_other_files_are_refused(self):
        path = os.path.join(self.folder, "notes.csv")
        with open(path, "w", encoding="utf-8") as f:
            f.write("a,b\n1,2\n")
        self.assertIn("not a saved PitGlyph result", self.cli("show", path)[2])


class TestEvents(Simulated):
    def test_details_arrive_ready_to_show(self):
        event = self.events("info")[-1]
        self.assertIn(["Manufacturer", "FAKEDISC0001"], event["panel"]["disc"])
        self.assertIn(["Firmware", "FAKE"], event["panel"]["drive"])

    def events(self, *args):
        return [json.loads(line) for line in self.cli(*args, "--events")[1].splitlines()]

    def test_quality_stream(self):
        self.use(FAKE_PACE=800)
        events = self.events("quality", "--out-dir", self.folder)
        names = [e["event"] for e in events]
        self.assertEqual([n for n in names if n not in ("log", "progress")], ["opening", "start", "done"])
        self.assertIn("Scanning 134 MB", [e["text"] for e in events if e["event"] == "log"])
        progress = [e for e in events if e["event"] == "progress"]
        shares = [e["share"] for e in progress]
        self.assertGreater(len(shares), 2)
        self.assertEqual((shares, shares[-1]), (sorted(shares), 1.0))
        # Replaying the changes gives the same picture as the saved scan
        first, rings = {}, {}
        for e in progress:
            first.update(e["first"])
            rings.update(e["rings"])
        record, loaded = report.load(events[-1]["paths"]["json"])
        picture = ScanPicture(DVD, record["end"])
        picture.add(loaded.samples)
        self.assertEqual(first, picture.first)
        self.assertEqual(rings, {i: r for i, r in enumerate(picture.rings) if r is not None})
        self.assertLessEqual(max(rings.values()), len(CLASSES) - 1)

    def test_showing_a_saved_scan_sends_the_same_picture(self):
        done = self.events("quality", "--out-dir", self.folder)[-1]
        shown = self.events("show", done["paths"]["json"])
        self.assertEqual([e["event"] for e in shown], ["start", "progress", "done"])
        self.assertEqual(shown[2]["record"]["grade"], done["record"]["grade"])

    def test_jitter_arrives_after_the_scan(self):
        self.use(FAKE_MAKER="plextor", FAKE_PACE=400)
        done = self.events("quality", "--out-dir", self.folder)
        stage = next(i for i, e in enumerate(done) if e["event"] == "stage")
        self.assertFalse([e for e in done[:stage] if "jitter" in e])
        live = [e for e in done[stage:] if e["event"] == "progress"]
        shown = [e for e in self.events("show", done[-1]["paths"]["json"]) if "jitter" in e]
        for name in ("jitter", "beta"):
            self.assertEqual([c for e in live for c in e.get(name, ())], shown[0][name])
        self.assertEqual(live[-1]["spread"], shown[0]["spread"])
        self.assertEqual({len(live[-1]["spread"]["bars"][0]), len(live[-1]["spread"]["ticks"][0])}, {2})

    def test_stop_at_the_last_moment_loses_nothing(self):
        """Stop may arrive while the last event of a part is being printed."""
        for maker, last in (("", "progress"), ("plextor", "stage"), ("plextor", "spread")):
            self.use(FAKE_MAKER=maker, FAKE_BLOCKS=8192)
            real, told = cli.Output.event, []

            def event(out, name, told=told, last=last, real=real, **data):
                real(out, name, **data)
                if not told and (last in (name, *data)) and data.get("share", 1) == 1:
                    told.append(name)
                    raise KeyboardInterrupt
            with self.subTest(last=last), mock.patch.object(cli.Output, "event", event):
                self.assertEqual(self.events("quality", "--out-dir", self.folder)[-1]["event"], "done")
                self.assertTrue(told)

    def test_unreadable_places_are_marked_where_they_are(self):
        self.use(FAKE_DRIVE="scratch")
        done = self.events("quality", "--out-dir", self.folder)
        for events in (done, self.events("show", done[-1]["paths"]["json"])):
            lost = [c for e in events if e["event"] == "progress" for c in e["lost"]]
            self.assertEqual(lost, [360, 361])      # of 720 columns: halfway

    def test_transfer_stream(self):
        events = self.events("transfer", "--out-dir", self.folder)
        rate = {}
        for e in events:
            if e["event"] == "progress":
                rate.update(e["rate"])
        self.assertEqual(events[-1]["event"], "done")
        steps = report.load(events[-1]["paths"]["json"])[1][0]
        picture = TransferPicture(self.BLOCKS)
        picture.add(steps)
        self.assertEqual(set(rate), set(picture.rate))

    def test_benchmark_stream(self):
        events = self.events("benchmark", "--samples", "20", "--strokes", "5", "--out-dir", self.folder)
        names = [e["event"] for e in events if e["event"] not in ("log", "progress")]
        self.assertEqual(names, ["start", "spin", "burst", "stage", "stage", "done"])
        self.assertEqual([e["stage"] for e in events if e["event"] == "stage"], ["transfer", "seek"])
        self.assertEqual(sum(len(e.get("seeks", ())) for e in events), 30)      # each one once
        self.assertAlmostEqual(events[0].get("mb_s_1x", events[1].get("mb_s_1x")), 1.385, 3)

    def test_problems_are_events_too(self):
        self.use(FAKE_DRIVE="empty")
        self.assertEqual(self.events("quality")[-1], {"event": "error", "message": "there is no disc in the drive"})
        self.use(FAKE_DRIVE="plain")
        self.assertEqual(self.events("quality")[-1]["event"], "unsupported")

    def test_stopping_saves_what_there_is(self):
        self.use(FAKE_PACE=8)
        for test, stop in (("quality", signal.SIGINT), ("quality", signal.SIGTERM), ("benchmark", signal.SIGINT)):
            with self.subTest(test=test, stop=stop):
                p = subprocess.Popen([sys.executable, os.path.join(SRC, "pitglyph.py"), test, "--events",
                                      "--out-dir", self.folder], stdout=subprocess.PIPE, text=True)
                for line in p.stdout:
                    if json.loads(line)["event"] == "progress":
                        break
                time.sleep(0.3)
                for _ in range(4):          # an impatient person
                    p.send_signal(stop)
                    time.sleep(0.02)
                last = [json.loads(line) for line in p.stdout.read().splitlines()][-1]
                p.stdout.close()
                p.wait(timeout=20)
                self.assertEqual(last["event"], "done")
                self.assertEqual(last["record"]["stopped"], "stopped before the end")
                if test == "quality":
                    self.assertIn("covers", last["record"]["grade"])
                else:
                    self.assertNotIn("seek", last["record"])


FAKE_CDRECORD = """#!/bin/sh
echo "$@" >> "$FAKE_LOG"
case "$*" in
*blank=*) rm -f "$FAKE_DISC_FILE" ;;
*-dummy*)
    cat > /dev/null
    for a in "$@"; do case "$a" in speed=*) s=${a#speed=} ;; esac; done
    [ "$s" -gt 6 ] && u=6 || u=$s
    [ "$u" -ge 6 ] && r=3.1 || r=$u.0
    echo "Starting to write CD/DVD/BD at speed $u in dummy SAO mode for single session."
    echo "Average write speed   ${r}x."
    echo "Min drive buffer fill was 82%" ;;
esac
exit ${FAKE_EXIT:-0}
"""


class TestWriting(Simulated):
    def setUp(self):
        super().setUp()
        tool = os.path.join(self.folder, "cdrecord")
        with open(tool, "w", encoding="ascii") as f:
            f.write(FAKE_CDRECORD)
        os.chmod(tool, os.stat(tool).st_mode | stat.S_IXUSR)
        self.log = os.path.join(self.folder, "log")
        self.disc = os.path.join(self.folder, "disc")
        with open(self.disc, "wb") as f:
            f.write(b"something")
        self.tools()

    def tools(self, **env):
        self.use(PATH=self.folder + os.pathsep + os.environ["PATH"], FAKE_LOG=self.log,
                 FAKE_DISC_FILE=self.disc, **env)

    def erase(self, how="quick", **kw):
        said = []
        burn.erase(None, how, False, said.append, wait=0, **kw)
        return "\n".join(said)

    def ran(self):
        with open(self.log, encoding="ascii") as f:
            return f.read()

    def test_erase_and_check(self):
        self.assertIn("confirms the disc is blank", self.erase())
        self.assertIn("dev=IODVDServices/0 blank=fast -v", self.ran())
        self.assertIn("already blank", self.erase())

    def test_full_erase_uses_a_type_cdrecord_knows(self):
        self.erase("full")
        self.assertIn("blank=all", self.ran())

    def test_damaged_disc_gets_a_hint(self):
        self.tools(FAKE_DRIVE="damaged")
        self.assertIn("full erase usually recovers it", self.erase("full"))

    def test_erase_that_did_not_work_is_reported(self):
        self.tools(FAKE_EXIT=1)
        with self.assertRaisesRegex(drive.DriveError, "may not be erased"):
            self.erase()

    def test_wrong_kind_of_disc(self):
        self.tools(FAKE_DISC="cd")          # a CD-R
        with self.assertRaisesRegex(drive.DriveError, "only be written once"):
            self.erase()
        self.assertFalse(os.path.exists(self.log))

    def test_never_guesses_between_two_drives(self):
        self.tools(FAKE_DRIVE="two")
        for action in (lambda: burn.erase("disk5", "quick", False, lambda _t: None, wait=0),
                       lambda: burn.burn("disk5", __file__, 4, lambda _t: None)):
            with self.assertRaisesRegex(drive.DriveError, "more than one drive"):
                action()
        self.assertFalse(os.path.exists(self.log))

    def test_erase_and_burn_need_a_yes(self):
        for args in (["erase"], ["burn", __file__]):
            code, _out, err = self.cli(*args)
            self.assertEqual(code, 1)
            self.assertIn("--yes", err)
        self.assertFalse(os.path.exists(self.log))

    def test_burn_leaves_the_speed_to_the_drive_unless_told(self):
        self.assertEqual(self.cli("burn", __file__, "--yes")[0], 0)
        self.assertNotIn("speed=", self.ran())      # speed=0 would mean the slowest
        self.cli("burn", __file__, "--speed", "4", "--yes")
        self.assertIn("speed=4", self.ran())

    def test_write_test_finds_the_fastest_steady_speed(self):
        self.tools(FAKE_DRIVE="blank")
        said = []
        result = burn.write_test(None, said.append, speeds=[2, 4, 6, 16], megabytes=1)
        self.assertEqual(result["recommended_x"], 4)
        self.assertEqual(result["offered_x"], [2, 4, 6])
        self.assertIn("up to 6x", "\n".join(said))
        self.assertNotIn("blank=", self.ran())
        self.assertEqual(self.ran().count("-dummy"), 4)

    def test_write_test_needs_a_blank_disc(self):
        self.assertIn("needs a blank disc", self.cli("writetest")[2])


@unittest.skipUnless(shutil.which("cdrecord"), "cdrecord is not installed")
class TestRealCdrecord(Simulated):
    """Burning and erasing with the cdrecord people use, on the simulated drive."""

    def setUp(self):
        super().setUp()
        self.disc, self.image = (os.path.join(self.folder, n) for n in ("disc", "image.iso"))
        with open(self.image, "wb") as f:
            f.write(os.urandom(1 << 20))

    def run_tool(self, *args, disc="dvd"):
        env = {**os.environ, "FAKE_DISC": disc, "FAKE_DISC_FILE": self.disc, "RSH": os.path.join(HERE, "rscsi.py")}
        return subprocess.run([sys.executable, os.path.join(SRC, "pitglyph.py"), *args,
                               "--cdrecord-dev", "REMOTE:here:0,0,0"], env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True, errors="replace", timeout=120, check=False)

    def test_burn_then_erase(self):
        for disc in ("dvd", "cdrw"):
            with self.subTest(disc):
                burned = self.run_tool("burn", self.image, "--speed", "4", "--yes", disc=disc)
                self.assertEqual(burned.returncode, 0, burned.stdout)
                with open(self.disc, "rb") as a, open(self.image, "rb") as b:
                    self.assertTrue(a.read() == b.read())
                erased = self.run_tool("erase", "--yes", disc=disc)
                self.assertIn("The drive confirms the disc is blank", erased.stdout)
                self.assertFalse(os.path.exists(self.disc))

    def test_a_write_test_writes_nothing(self):
        for disc in ("dvd", "cdrw"):
            with self.subTest(disc):
                tested = self.run_tool("writetest", "--speeds", "2,6", "--mb", "2", disc=disc)
                self.assertEqual(tested.returncode, 0, tested.stdout)
                self.assertIn("Simulating 2 MB at 6x", tested.stdout)
                self.assertFalse(os.path.exists(self.disc))


if __name__ == "__main__":
    unittest.main()
