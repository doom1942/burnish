# Burnish tests: burning, erasing, blank discs, quick scans and the files on a disc.
#
# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""The simulated drive is strict about writing. It turns away anything that comes out of
order, or before it was told what is coming in the way that kind of disc needs."""
import contextlib
import gzip
import io
import json
import os
import random
import shutil
import signal
import stat
import struct
import subprocess
import sys
import time
import unicodedata
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_burnish import DVD, SRC, Simulated, connect  # noqa: E402

from burnish import blank, burn, crowd, drive, files, images, info, mmc, report, scan, writer  # noqa: E402
from burnish.picture import COLUMNS, ScanPicture  # noqa: E402

EVERY_KIND = ("cd", "cdrw", "dvd-r", "dvd-rdl", "dvd", "dvd+r", "dvd+rw")


class TestCommands(unittest.TestCase):
    def test_bytes(self):
        """Against what cdrecord sends, and what a Lite-On drive took in real burns."""
        for built, expected in (
                (mmc.write_10(-150, 32), "2a00ffffff6a00002000"),
                (mmc.write_10(2290432, 32), "2a000022f30000002000"),
                (mmc.reserve_track(512000), "53000000000007d00000"),
                (mmc.close(mmc.CLOSE_TRACK, 1), "5b010100000100000000"),
                (mmc.close(mmc.CLOSE_DISC), "5b010600000000000000"),
                (mmc.blank(False), "a11100000000000000000000"),
                (mmc.blank(True), "a11000000000000000000000"),
                (mmc.read_buffer_capacity(), "5c000000000000000c00"),
                (mmc.read_last_session(), "43000100000000000c00"),
                (mmc.set_cd_speed(0xFFFF, write_kbps=4234), "bb00ffff108a000000000000")):
            self.assertEqual(built.hex(), expected)
        cdb, data = mmc.write_parameters()
        self.assertEqual(cdb.hex(), "55100000000000003c00")
        self.assertEqual(data.hex(), "00" * 8 + "0532420508" + "00" * 10 + "96" + "00" * 36)
        self.assertEqual(mmc.write_parameters(True, cd=True)[1][8:13].hex(), "0532520000")
        cdb, data = mmc.cue_sheet(2048)
        self.assertEqual((cdb.hex(), data.hex()), ("5d000000000000002000", "4100001400000000" "4101001000000000"
                                                   "4101011000000200" "41aa011400001d17"))
        self.assertEqual([part.hex() for part in mmc.format_plus_rw(restart=True)],
                         ["041100000000", "00820008ffffffff98000001"])
        self.assertEqual([part.hex() for part in mmc.split_layers(1024)],
                         ["bf0000000000002000" "0c0000", "000a00000000000000000400"])

    def test_replies(self):
        self.assertEqual(mmc.parse_buffer_capacity(bytes.fromhex("000a0000" "00060000" "00018000")),
                         {"size": 393216, "free": 98304})
        self.assertEqual(mmc.parse_atip_room(bytes([0, 26, 0, 0, 0xD0, 0, 0, 0, 97, 24, 1, 0, 79, 59, 74])), 359849)
        self.assertEqual(mmc.progress_of(bytes([0x70, 0, 2, 0, 0, 0, 0, 10, 0, 0, 0, 0, 4, 4, 0, 0x80, 0x40, 0])), 0.25)
        self.assertIsNone(mmc.progress_of(bytes(18)))


class TestTargets(unittest.TestCase):
    """What a disc allows, going by what the drive says about it."""

    def test_every_kind(self):
        for profile, status, erases, replaces, problem in (
                (0x09, "blank", False, False, None), (0x09, "complete", False, False, "written once"),
                (0x0A, "blank", False, False, None), (0x0A, "incomplete", True, True, None),
                (0x11, "blank", False, False, None), (0x11, "incomplete", False, False, "written once"),
                (0x13, "complete", True, True, None), (0x14, "complete", True, True, None),
                (0x1A, "complete", False, True, None), (0x1A, "blank", False, False, None),
                (0x1B, "blank", False, False, None), (0x2B, "complete", False, False, "written once"),
                (0x10, "complete", False, False, "cannot be burned"), (0x12, "blank", False, False, "cannot be burned"),
                (0x41, "blank", False, False, "Blu-ray"), (0x40, "complete", False, False, "cannot be burned")):
            with self.subTest(profile=hex(profile), status=status):
                target = writer.target({"profile": profile, "disc_status": status, "type": mmc.profile_name(profile),
                                        "kind": mmc.disc_kind(profile), "write_speeds_kbps": []})
                self.assertEqual((target["erases_first"], target["replaces"]), (erases, replaces))
                if problem:
                    self.assertIn(problem, target["problem"])
                else:
                    self.assertIsNone(target["problem"])

    def test_speeds(self):
        disc = {"kind": "dvd", "write_speeds_kbps": [11080, 8310, 5540, 3324]}
        for asked, given in ((0, 8), (16, 8), (8, 8), (7, 6), (4, 4), (2.4, 2.4), (1, 2.4)):
            self.assertEqual(burn.pick_speed(disc, asked)[1], given)
        self.assertEqual(burn.pick_speed({"kind": "cd", "write_speeds_kbps": []}, 10), (1764, 10))
        self.assertEqual(burn.pick_speed({"kind": "cd"}, 0), (0xFFFF, None))

    def test_sizes(self):
        self.assertEqual([writer.sectors_for(n, "dvd") for n in (1, 32768, 32769)], [16, 16, 32])
        self.assertEqual([writer.sectors_for(n, "cd") for n in (1, 2048 * 301 + 1)], [300, 302])


class WithDisc(Simulated):
    """A disc that can be written to. What is on it is in a file."""
    SIZE = 3_000_000

    def setUp(self):
        super().setUp()
        self.disc, self.image = (os.path.join(self.folder, name) for name in ("disc", "image.iso"))
        self.content = random.Random(1).randbytes(self.SIZE)
        with open(self.image, "wb") as f:
            f.write(self.content)
        self.put_in("dvd")

    def be_signed_in(self, number=583231):
        """As if someone had signed in with GitHub, which seeing what others have found takes."""
        crowd.keep(account="octocat", id=number, on=False)

    def put_in(self, kind, **env):
        """Put a blank disc in the drive, or go on with the one that is there."""
        self.use(**{"FAKE_DISC": kind, "FAKE_DISC_FILE": self.disc, "FAKE_BLOCKS": 8192, **env})

    def fill(self, sectors=2048):
        with open(self.disc, "wb") as f:
            f.write(b"something " * (sectors * 2048 // 10) + bytes(sectors * 2048 % 10))

    def on_disc(self):
        with open(self.disc, "rb") as f:
            return f.read()

    def burn(self, *args, image=None):
        return self.saving("burn", image or self.image, "--yes", *args)

    def result(self, test):
        """The newest saved result of one test."""
        with open(next(p for p in reversed(self.paths(".json")) if f"-{test}-" in p), encoding="utf-8") as f:
            return json.load(f)

    def open(self):
        """The drive, and what it says about the disc."""
        session = connect()
        self.addCleanup(session.close)
        return session, info.gather(session)["disc"]


class TestBurning(WithDisc):
    def test_every_kind_of_disc(self):
        for kind in EVERY_KIND:
            with self.subTest(kind):
                with contextlib.suppress(FileNotFoundError):
                    os.remove(self.disc)
                self.put_in(kind, FAKE_BUSY=5)
                code, out, err = self.burn("--compare", "--after", "none")
                self.assertEqual((code, err), (0, ""))
                self.assertIn("Identical. Every byte on the disc is what it should be", out)
                self.assertEqual(self.on_disc().rstrip(b"\0"), self.content.rstrip(b"\0"))
                self.assertFalse(os.path.exists(self.disc + ".open"), "the disc was not finished")
                record = self.result("burn")
                self.assertIsNone(record["stopped"])
                self.assertEqual(record["disc"]["blocks"], record["end"])
                self.assertEqual([a["test"] for a in record["after"]], ["verify"])
                self.assertEqual(record["after"][0]["title"], "Identical")
                for path in self.paths(".json") + self.paths(".csv") + self.paths(".html"):
                    os.remove(path)

    def answering(self, session, condition, sense, times=1):
        """Have the drive answer some commands with an error, once or a few times."""
        execute, left = session.execute, [times]

        def picky(cdb, **kw):
            if left[0] and condition(cdb):
                left[0] -= 1
                key, asc, ascq = sense
                return drive.Reply(2, bytes([0x70, 0, key, 0, 0, 0, 0, 10, 0, 0, 0, 0, asc, ascq]), b"")
            return execute(cdb, **kw)
        return mock.patch.object(session, "execute", picky)

    def write(self, session, disc, sectors=1472):
        with contextlib.closing(images.Image(self.image)) as image:
            return writer.run(session, disc, sectors, image.source, 5540)

    def test_a_drive_that_says_something_has_changed(self):
        """It has not done the command then, so it has to get it again."""
        for first in (0x55, 0x53, 0xB6, 0x54, 0x2A, 0x35):
            with self.subTest(hex(first)), connect() as session:
                disc = info.gather(session)["disc"]
                with self.answering(session, lambda cdb, first=first: cdb[0] == first, (6, 0x2A, 1), times=2):
                    self.assertIsNone(self.write(session, disc).stopped)
            self.assertTrue(self.on_disc().startswith(self.content))
            os.remove(self.disc)

    def test_a_laser_that_cannot_be_set(self):
        with connect() as session:
            disc = info.gather(session)["disc"]
            with self.answering(session, lambda cdb: cdb[0] == 0x54, (3, 0x73, 3)), \
                    self.assertRaisesRegex(drive.DriveError, "laser could not be set for this disc"):
                self.write(session, disc)
            # Without room for another try, or a command to ask for it, the drive sorts it out by itself
            for sense in ((3, 0x73, 1), (5, 0x20, 0)):
                with self.answering(session, lambda cdb: cdb[0] == 0x54, sense):
                    self.assertIsNone(self.write(session, disc).stopped)
                os.remove(self.disc)

    def test_ways_to_close_a_dvd_plus_r(self):
        self.put_in("dvd+r")
        for refused, problem in (((5,), None), ((5, 6), None), ((5, 6, 2), "closing the disc failed")):
            with self.subTest(refused), connect() as session:
                disc = info.gather(session)["disc"]
                with self.answering(session, lambda cdb, refused=refused: cdb[0] == 0x5B and cdb[2] in refused,
                                    (5, 0x24, 0), times=9):
                    stopped = self.write(session, disc).stopped
                (self.assertIn if problem else self.assertIs)(problem, stopped)
            os.remove(self.disc)
            with contextlib.suppress(FileNotFoundError):
                os.remove(self.disc + ".open")

    def test_an_image_that_disappears(self):
        def source(sector, count):
            if sector >= 1024:
                raise OSError(5, "Input/output error")
            return bytes(count * 2048)
        with connect() as session:
            result = writer.run(session, info.gather(session)["disc"], 1472, source, 5540)
        self.assertEqual(result.stopped, "the Mac could not read what goes at sector 1,024: Input/output error")

    def test_a_burn_goes_on_if_the_app_has_gone(self):
        self.put_in("dvd", FAKE_PACE=4, FAKE_BLOCKS=16384)
        with open(self.image, "ab") as f:
            f.write(bytes(20_000_000))
        p = subprocess.Popen([sys.executable, os.path.join(SRC, "burnish.py"), "burn", self.image, "--yes", "--events",
                              "--out-dir", self.folder], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        for line in p.stdout:
            if json.loads(line)["event"] == "progress":
                break
        p.stdout.close()
        p.wait(timeout=60)
        self.assertEqual(len(self.on_disc()) // 2048, writer.sectors_for(os.path.getsize(self.image), "dvd"))
        self.assertFalse(os.path.exists(self.disc + ".open"))
        self.assertIsNone(self.result("burn")["stopped"])

    def test_what_is_on_a_disc_is_safe(self):
        self.fill()
        before = self.on_disc()
        for kind, message in (("dvd", "Add --erase"), ("cdrw", "Add --erase"), ("dvd+rw", "Add --erase"),
                              ("dvd+r", "only be written once"), ("dvd-r", "only be written once"),
                              ("cd", "only be written once")):
            self.put_in(kind)
            with self.subTest(kind):
                code, _out, err = self.burn()
                self.assertEqual(code, 1)
                self.assertIn(message, err)
        self.put_in("dvd")
        self.assertIn("nothing was burned. Start again to erase it first",
                      json.loads(self.burn("--events")[1].splitlines()[-1])["message"])
        for kind in ("dvd+r", "dvd-r", "cd"):       # and --erase does not change that
            self.put_in(kind)
            self.assertIn("only be written once", self.burn("--erase")[2])
        self.assertEqual(self.on_disc(), before)
        self.assertIn("--yes", self.saving("burn", self.image)[2])

    def test_a_disc_can_be_burned_again(self):
        for kind in ("dvd", "cdrw", "dvd+rw"):
            self.fill(4096)
            self.put_in(kind)
            with self.subTest(kind):
                self.assertEqual(self.burn("--erase", "--after", "none")[0], 0)
                self.assertTrue(self.on_disc().startswith(self.content))
                record = self.saved(".json")
                self.assertEqual((record["erased"], "erase_s" in record), (kind != "dvd+rw",) * 2)

    def test_the_image_has_to_fit(self):
        self.put_in("dvd", FAKE_BLOCKS=1024)
        self.assertIn("3.0 MB, and this DVD-RW has room for 2.1 MB", self.burn()[2])
        self.assertFalse(os.path.exists(self.disc))

    def test_a_dvd_with_two_layers(self):
        self.put_in("dvd+rdl", FAKE_BLOCKS=8192)
        self.assertIn("fits on one layer", self.burn()[2])
        self.put_in("dvd+rdl", FAKE_BLOCKS=2560)
        self.assertIn("multiple of 16", self.burn("--layer-break", "1000")[2])
        self.assertFalse(os.path.exists(self.disc))
        with mock.patch.object(mmc, "split_layers", wraps=mmc.split_layers) as split:
            self.assertEqual(self.burn("--after", "none")[0], 0)
            split.assert_called_once_with(736)          # half of 1,472
        self.assertTrue(self.on_disc().startswith(self.content))

    def test_a_simulated_burn_writes_nothing(self):
        for kind in ("dvd", "dvd-r", "cd"):
            self.put_in(kind)
            with self.subTest(kind):
                code, out, _err = self.burn("--simulate")
                self.assertEqual(code, 0)
                self.assertIn("The simulation went well", out)
                self.assertFalse(os.path.exists(self.disc))
        for kind, fault in (("dvd+r", ""), ("dvd-r", "earnest"), ("cd", "earnest")):     # the last two would not say so
            self.put_in(kind, FAKE_DRIVE=fault)
            self.assertIn("no simulation mode", self.burn("--simulate")[2])
            self.assertFalse(os.path.exists(self.disc))
        self.fill()
        before = self.on_disc()
        self.put_in("dvd")                          # and it erases nothing, whatever else was said
        self.assertIn("a simulation needs a blank disc", self.burn("--simulate", "--erase")[2])
        self.assertEqual(self.on_disc(), before)

    def test_nobody_goes_on_pretending(self):
        """A drive keeps its laser on low until it hears otherwise, and would then only seem to erase a disc."""
        def is_erased():
            self.fill()
            writer.erase(session)
            return not os.path.exists(self.disc)
        self.put_in("dvd")
        session, disc = self.open()
        writer.run(session, disc, 1024, lambda _sector, count: bytes(count * 2048), 2770, writer.Way(simulate=True))
        r = session.do(mmc.mode_sense(mmc.WRITE_PARAMETERS), "reading that", alloc=252)
        self.assertFalse(mmc.parse_mode_page(r.data)[1][0] & mmc.TEST_WRITE)
        self.assertTrue(is_erased())
        cdb, data = mmc.write_parameters(simulate=True)         # as another program may have left it
        session.do(cdb, "pretending", direction="out", data=data)
        self.assertTrue(is_erased())

    def test_a_burn_that_breaks_off(self):
        with open(self.image, "ab") as f:
            f.write(bytes(3_000_000))
        for kind, advice in (("dvd", "can be burned again"), ("dvd+r", "cannot be used any more")):
            with contextlib.suppress(FileNotFoundError):
                os.remove(self.disc)
            self.put_in(kind, FAKE_DRIVE="breaks")
            with self.subTest(kind):
                code, out, _err = self.burn()
                self.assertEqual(code, 2)
                self.assertIn("writing stopped at sector 2,048: it could not write there", out)
                self.assertIn(advice, out)
                self.assertNotIn("Scanning", out)
                record = self.saved(".json")
                self.assertIn("sector 2,048", record["stopped"])
                self.assertIn("Failed burn", self.saved(".html"))
                self.assertGreater(len(self.saved(".csv")), 0)

    def test_the_new_disc_is_scanned(self):
        code, out, _err = self.burn("--speed", "4")
        self.assertEqual(code, 0)
        self.assertIn("Burning 3.0 MB at up to 4x", out)
        self.assertIn("so little on this disc that all of it", out)
        self.assertIn("Grade:", out)
        burned, scanned = self.result("burn"), self.result("quality")
        self.assertEqual((burned["after"][0]["title"], burned["after"][0]["reason"]),
                         (scanned["grade"]["grade"], scanned["grade"]["reason"]))
        self.assertEqual((burned["speed"]["requested_x"], burned["speed"]["offered_x"]), (4.0, [6.0, 4.0, 2.0]))
        page = next(p for p in self.paths(".html") if "-burn-" in p)
        with open(page, encoding="utf-8") as f:
            self.assertIn(burned["after"][0]["html"], f.read())

    def test_results_of_older_versions(self):
        """Version 0.7.0 kept one test after a burn, and the surface test compared with an image."""
        self.burn("--after", "full")
        path = next(p for p in self.paths(".json") if "-burn-" in p)
        with open(path, encoding="utf-8") as f:
            record = json.load(f)
        record["after"] = {"test": "quality", "json": "q.json", "html": "q.html", "summary": "Good. It is so. Really."}
        del record["settings"]
        with open(path, "w", encoding="utf-8") as f:
            json.dump(record, f)
        self.assertEqual(self.cli("report", path)[0], 0)
        with open(path.replace(".json", ".html"), encoding="utf-8") as f:
            self.assertIn("<b>Good.</b> It is so. Really. <a", f.read())
        done = json.loads(self.cli("show", path, "--events")[1].splitlines()[-1])
        self.assertEqual([(a["title"], a["reason"]) for a in done["record"]["after"]], [("Good", "It is so. Really.")])

        self.saving("surface")
        path = next(p for p in self.paths(".json") if "-surface-" in p)
        with open(path, encoding="utf-8") as f:
            record = json.load(f)
        record.update(image="old.iso", image_check="the disc matches the image")
        del record["transfer"]["different_sectors"], record["transfer"]["regions"]["different"]
        with open(path, "w", encoding="utf-8") as f:
            json.dump(record, f)
        self.assertEqual(self.cli("report", path)[0], 0)
        with open(path.replace(".json", ".html"), encoding="utf-8") as f:
            page = f.read()
        self.assertIn("the disc matches the image", page)
        self.assertIn("old.iso", page)

    def test_a_drive_without_error_counts_compares_instead(self):
        self.put_in("dvd", FAKE_DRIVE="plain")
        code, out, _err = self.burn()
        self.assertEqual(code, 0)
        self.assertIn("compared with what was burned instead", out)
        self.assertIn("Identical", out)
        self.assertEqual([a["title"] for a in self.result("burn")["after"]], ["Not scanned", "Identical"])

    def test_only_what_was_burned_is_scanned(self):
        """A DVD+RW is as big as ever, and still has the rest of what was on it."""
        self.fill(8192)
        self.put_in("dvd+rw")
        self.assertEqual(self.burn("--erase")[0], 0)
        self.assertEqual(self.saved(".json")["end"], 1472)

    def test_a_drive_that_has_to_look_again(self):
        with mock.patch.object(writer, "fits", return_value=False):
            code, out, _err = self.burn()
        self.assertEqual(code, 0)
        self.assertIn("look at the disc afresh", out)
        self.assertEqual(len(self.paths(".json")), 1)
        self.assertEqual([a["title"] for a in self.saved(".json")["after"]], ["Not tested yet"])
        self.assertIn("Not tested yet", self.saved(".html"))

    def test_speed_and_buffer_are_measured(self):
        self.put_in("dvd+r", FAKE_PACE=10, FAKE_BLOCKS=16384)
        with open(self.image, "ab") as f:
            f.write(bytes(20_000_000))
        began = time.monotonic()
        self.assertEqual(self.burn("--after", "none", "--speed", "2")[0], 0)
        took = time.monotonic() - began
        stats, rows = self.saved(".json")["burn"], self.saved(".csv")
        self.assertGreater(stats["ready_s"], 2)                 # it takes 20 s to set the laser, at ten times the pace
        self.assertGreater(stats["average"]["mb_s"], 0.9 * 23 / (took - 2))         # and that does not count
        self.assertLess(stats["average"]["x"], 20)
        self.assertEqual(stats["lowest_buffer_pct"], 94)
        self.assertEqual(int(rows[-1]["sector"]) + int(rows[-1]["sectors"]), self.saved(".json")["end"])
        self.assertEqual(rows[0]["drive_buffer_percent"], "93.8")

    def test_speeds_of_a_burn(self):
        burn = writer.Burn()
        burn.steps = [[512 * i, 512, 0.4 - 0.002 * i, 90.0] for i in range(100)]        # faster and faster
        burn.steps[30][2:] = 5, 40.0                                                    # but for one pause
        burn.written = 51200
        stats = writer.stats_of(burn, "dvd")
        self.assertEqual((stats["start"]["x"], stats["end"]["x"]), (1.91, 3.67))
        self.assertGreater(stats["min"]["x"], 1.85)             # one pause is not how slow it was
        self.assertAlmostEqual(stats["average"]["mb_s"], 104.86 / (0.3 * 100 + 5), places=1)
        self.assertEqual(stats["lowest_buffer_pct"], 40)

    def test_nothing_starts_without_the_drive(self):
        self.put_in("dvd", FAKE_DRIVE="mounted")
        with mock.patch.object(drive, "PATIENCE", 0):
            self.assertIn("in use", self.burn()[2])
        self.put_in("dvd", FAKE_DRIVE="empty")
        self.assertIn("no disc", self.burn()[2])

    def test_macos_may_need_a_moment(self):
        said, session = [], mock.Mock()
        tries = [drive.InUse("in use"), drive.InUse("in use"), session]
        with mock.patch.object(drive, "Session", side_effect=tries), mock.patch.object(drive.time, "sleep"):
            self.assertIs(drive.open_drive(drive.pick_drive(None), False, said.append), session)
        self.assertEqual(session.drive_name, "ASUS SDRW-08D2S-U FAKE")
        self.assertEqual(said, ["Waiting for macOS to let go of the disc"])

    def test_events(self):
        self.fill()
        events = [json.loads(line) for line in self.burn("--erase", "--events")[1].splitlines()]
        names = [e.get("stage", e["event"]) for e in events if e["event"] not in ("log", "progress")]
        self.assertEqual(names[:7], ["opening", "start", "erase", "prepare", "write", "close", "done"])
        self.assertEqual(names[7:9], ["next", "start"])
        self.assertEqual(names[-1], "done")
        progress = [e for e in events[:next(i for i, e in enumerate(events) if e["event"] == "done")] if "rate" in e]
        self.assertEqual(progress[-1]["share"], 1)
        self.assertEqual(progress[-1]["rate"][-1][0], COLUMNS - 1)
        # The log can end up in a report to someone else
        self.assertNotIn("image.iso", " ".join(e.get("text", "") for e in events))
        done = next(e for e in events if e["event"] == "done")
        shown = [json.loads(line) for line in self.cli("show", done["paths"]["json"], "--events")[1].splitlines()]
        self.assertEqual([e["event"] for e in shown], ["start", "progress", "done"])
        self.assertAlmostEqual(shown[1]["rate"][-1][1] / progress[-1]["rate"][-1][1], 1, delta=0.02)

    def test_stopping(self):
        self.put_in("dvd", FAKE_PACE=4, FAKE_BLOCKS=65536)
        with open(self.image, "ab") as f:
            f.write(bytes(60_000_000))
        p = subprocess.Popen([sys.executable, os.path.join(SRC, "burnish.py"), "burn", self.image, "--yes", "--events",
                              "--out-dir", self.folder], stdout=subprocess.PIPE, text=True)
        for line in p.stdout:
            if json.loads(line)["event"] == "progress":
                break
        p.send_signal(signal.SIGINT)
        events = [json.loads(line) for line in p.stdout.read().splitlines()]
        p.stdout.close()
        self.assertEqual((p.wait(timeout=20), events[-1]["event"]), (2, "done"))
        self.assertEqual(events[-1]["record"]["stopped"], "stopped before the end")
        self.assertNotIn("next", [e["event"] for e in events])


class TestErasing(WithDisc):
    def test_erase_and_check(self):
        for kind in ("dvd", "cdrw"):
            self.fill()
            self.put_in(kind)
            with self.subTest(kind):
                self.assertIn("confirms the disc is blank", self.cli("erase", "--yes")[1])
                self.assertFalse(os.path.exists(self.disc))
                self.assertIn("already blank", self.cli("erase", "--yes")[1])
        self.fill()
        self.assertIn("--yes", self.cli("erase")[2])
        self.assertTrue(os.path.exists(self.disc))

    def test_how_much_is_erased(self):
        for args, whole in (((), False), (("--type", "full"), True)):
            self.fill()
            with mock.patch.object(mmc, "blank", wraps=mmc.blank) as command:
                self.assertEqual(self.cli("erase", "--yes", *args)[0], 0)
                command.assert_called_once_with(whole)

    def test_a_drive_that_only_erases_all_of_it(self):
        self.fill()
        session, _disc = self.open()
        execute, said = session.execute, []

        def picky(cdb, **kw):
            if cdb[:2] == b"\xa1\x11":
                return drive.Reply(2, bytes([0x70, 0, 5, 0, 0, 0, 0, 10, 0, 0, 0, 0, 0x24, 0]), b"")
            return execute(cdb, **kw)
        with mock.patch.object(session, "execute", picky):
            writer.erase(session, say=said.append)
        self.assertIn("as long as filling it", said[0])
        self.assertFalse(os.path.exists(self.disc))

    def test_an_erase_goes_on_without_the_program(self):
        self.fill()
        self.put_in("dvd", FAKE_PACE=20)            # so that it takes half a minute
        p = subprocess.Popen([sys.executable, os.path.join(SRC, "burnish.py"), "erase", "--type", "full", "--yes",
                              "--events"], stdout=subprocess.PIPE, text=True)
        shares = []
        for line in p.stdout:
            event = json.loads(line)
            if event["event"] == "progress":
                shares.append(event["share"])
            if len(shares) == 4:
                break
        p.send_signal(signal.SIGINT)
        rest = p.communicate(timeout=10)[0]
        self.assertEqual(p.returncode, 130)
        self.assertEqual(shares, sorted(shares))
        self.assertLess(shares[-1], 0.3)
        self.assertIn("goes on erasing by itself", rest)

    def test_damaged_disc_gets_a_hint(self):
        self.fill()
        self.put_in("dvd", FAKE_DRIVE="damaged")
        self.assertIn("full erase usually recovers it", self.cli("erase", "--yes")[1])

    def test_an_erase_that_did_not_work(self):
        self.fill()
        with mock.patch.object(writer, "erase"):
            self.assertIn("says the disc is complete. Try a full erase", self.cli("erase", "--yes")[2])

    def test_wrong_kind_of_disc(self):
        self.fill()
        for kind, message in (("cd", "only be written once"), ("dvd+rw", "does not need erasing")):
            self.put_in(kind)
            self.assertIn(message, self.cli("erase", "--yes")[2])
        self.assertTrue(os.path.exists(self.disc))


class TestWriteTest(WithDisc):
    def test_it_finds_the_fastest_speed_without_trouble(self):
        session, disc = self.open()
        said = []
        result = burn.write_test(session, disc, said.append, speeds=[2, 4, 16], megabytes=4)
        self.assertEqual((result["recommended_x"], result["offered_x"]), (6, [2, 4, 6]))
        self.assertIn("up to 6x", "\n".join(said))
        self.assertEqual([r["used_x"] for r in result["results"]], [2, 4, 6])
        self.assertFalse(os.path.exists(self.disc))

    def test_it_never_uses_up_a_disc(self):
        self.put_in("dvd+r")
        self.assertIn("no simulation mode", self.cli("writetest")[2])
        self.put_in("dvd")
        self.assertEqual(self.cli("writetest", "--mb", "2")[0], 0)
        self.assertFalse(os.path.exists(self.disc))
        self.fill()
        self.assertIn("needs a blank disc", self.cli("writetest")[2])


FAKE_CDRECORD = """#!/bin/sh
echo "$@" >> "$FAKE_LOG"
exit ${FAKE_EXIT:-0}
"""


class TestOtherPrograms(WithDisc):
    def setUp(self):
        super().setUp()
        tool = os.path.join(self.folder, "cdrecord")
        with open(tool, "w", encoding="ascii") as f:
            f.write(FAKE_CDRECORD)
        os.chmod(tool, os.stat(tool).st_mode | stat.S_IXUSR)
        self.log = os.path.join(self.folder, "log")
        self.put_in("dvd", PATH=self.folder + os.pathsep + os.environ["PATH"], FAKE_LOG=self.log)

    def ran(self):
        with open(self.log, encoding="ascii") as f:
            return f.read()

    def test_the_speed_is_left_to_the_drive_unless_told(self):
        self.assertEqual(self.burn("--with", "cdrecord")[0], 0)
        self.assertIn("dev=IODVDServices/0 -dao -v", self.ran())        # speed=0 would mean the slowest
        self.burn("--with", "cdrecord", "--speed", "4")
        self.assertIn("speed=4 ", self.ran())

    def test_never_guesses_between_two_drives(self):
        with mock.patch.dict(os.environ, FAKE_DRIVE="two"):
            err = self.cli("burn", "disk5", self.image, "--yes", "--with", "cdrecord")[2]
        self.assertIn("more than one drive", err)
        self.assertFalse(os.path.exists(self.log))


@unittest.skipUnless(shutil.which("cdrecord"), "cdrecord is not installed")
class TestRealCdrecord(WithDisc):
    """The cdrecord people use, on the simulated drive. It shows that the drive takes what
    another program sends too."""

    def test_it_burns_the_same_disc(self):
        for kind in ("dvd", "cdrw"):
            with contextlib.suppress(FileNotFoundError):
                os.remove(self.disc)
            self.put_in(kind, RSH=os.path.join(HERE, "rscsi.py"))
            with self.subTest(kind):
                burned = subprocess.run([sys.executable, os.path.join(SRC, "burnish.py"), "burn", self.image, "--yes",
                                         "--with", "cdrecord", "--speed", "4", "--cdrecord-dev", "REMOTE:here:0,0,0"],
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
                                        timeout=120, check=False)
                self.assertEqual(burned.returncode, 0, burned.stdout)
                self.assertEqual(self.on_disc().rstrip(b"\0"), self.content.rstrip(b"\0"))


class TestBlankDiscs(WithDisc):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(blank.LiteOn, "pause", 0)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_each_family_sees_the_same_disc(self):
        for kind, blocks in (("dvd+r", 262144), ("cd", 359849)):
            for maker in ("", "older", "plextor", *(("benq",) if kind != "cd" else ())):
                self.put_in(kind, FAKE_MAKER=maker, FAKE_BLOCKS=blocks)
                with self.subTest(maker=maker, kind=kind), mock.patch.object(blank.time, "sleep"):
                    code, out, err = self.saving("quality")
                    self.assertEqual((code, err), (0, ""))
                    self.assertIn("blank, burns at", out)
                    record, rows = self.saved(".json"), self.saved(".csv")
                    self.assertEqual((record["test"], record["stopped"]), ("blank", None))
                    stats = record["blank"]["tracking"]
                    self.assertAlmostEqual(stats["average"], 31, delta=3)
                    self.assertLess(stats["thirds"][0], stats["thirds"][2])
                    self.assertEqual(rows[0]["tracking_error"], "18")
                    self.assertGreater(len(record["answers"]), 5)
                    self.assertIn("Tracking errors", self.saved(".html"))
        self.assertFalse(os.path.exists(self.disc))

    def test_a_drive_that_cannot(self):
        self.put_in("dvd+r", FAKE_MAKER="nec")
        code, out, _err = self.saving("quality")
        self.assertEqual(code, 2)
        self.assertIn("This disc is blank", out)
        self.assertEqual(self.paths(".json"), [])

    def test_a_drive_that_stops_halfway(self):
        self.put_in("dvd+r", FAKE_DRIVE="stuck")
        with mock.patch.object(blank.LiteOn, "stuck_after", 10):
            self.assertIn("Partial check: the drive stopped moving at sector", self.saving("quality")[1])

    def test_showing_it_again(self):
        self.put_in("dvd+r")
        done = json.loads(self.saving("quality", "--events")[1].splitlines()[-1])
        shown = [json.loads(line) for line in self.cli("show", done["paths"]["json"], "--events")[1].splitlines()]
        self.assertEqual([e["event"] for e in shown], ["start", "progress", "done"])
        self.assertEqual(shown[1]["tracking"][0], [0, 18])


class TestQuickScan(Simulated):
    BLOCKS = 2_295_104

    def test_it_looks_all_over_the_disc(self):
        self.use(FAKE_STRIDE=17)
        code, out, _err = self.saving("quality", "--quick")
        self.assertEqual(code, 0)
        self.assertIn("Looking at 360 places on 4.70 GB", out)
        record, data = report.load(self.paths(".json")[-1])
        self.assertEqual(record["sampled"], {"places": 360, "share_pct": 4.0})
        self.assertEqual((data.places, len(data.samples)), (360, 360 * 16))
        self.assertIn("a small bad spot can be missed", record["grade"]["covers"])
        self.assertIsNone(record["stats"]["first"]["total"])
        self.assertIn("not counted", self.saved(".html"))

    def test_it_agrees_with_a_whole_scan(self):
        for disc, blocks in (("dvd", self.BLOCKS // 4), ("cd", 340_000), ("bd", self.BLOCKS // 4)):
            self.use(FAKE_DISC=disc, FAKE_BLOCKS=blocks)
            averages = []
            for args in ((), ("--quick",)):
                self.saving("quality", *args)
                averages.append(self.saved(".json")["stats"]["first"]["average"])
            with self.subTest(disc):
                self.assertAlmostEqual(averages[1] / averages[0], 1, delta=0.05)

    def test_every_column_gets_a_value(self):
        self.saving("quality", "--quick")
        record, data = report.load(self.paths(".json")[-1])
        picture = ScanPicture(DVD, record["end"], quick=True)
        for at in range(0, len(data.samples), 7):       # as it comes in, a few at a time
            picture.add(data.samples[at:at + 7])
        self.assertEqual({len(picture.first), len(picture.second), len(picture.speed)}, {COLUMNS})
        whole = ScanPicture(DVD, record["end"], quick=True)
        whole.add(data.samples)
        self.assertEqual(sum(a != b for a, b in zip(picture.rings, whole.rings)), 0)

    def test_a_bad_place_is_found_and_does_not_end_it(self):
        self.use(FAKE_DRIVE="scratch")
        self.saving("quality", "--quick")
        record = self.saved(".json")
        self.assertEqual((record["grade"]["grade"], record["stopped"]), ("Bad", None))
        self.assertEqual(len(record["unreadable"]), 1)
        self.assertEqual(int(self.saved("-spots.csv")[0]["sector"]) // 16, self.BLOCKS // 2 // 16)

    def test_speed_is_only_measured_within_a_place(self):
        result = scan.Scan(DVD, 360)
        result.samples = [(0, 1, 0, 0.0), (17, 1, 0, 0.01), (6000, 1, 0, 1.0), (6017, 1, 0, 1.02)]
        self.assertEqual([len(part) for part in scan.stretches(result)], [2, 2])
        self.assertEqual([round(x * DVD.sectors_1x) for _at, x in scan.speed_curve(result)], [1700, 850])

    def test_a_disc_with_little_on_it_is_scanned_whole(self):
        self.use(FAKE_BLOCKS=8192)
        self.assertIn("all of it is scanned", self.saving("quality", "--quick")[1])
        self.assertNotIn("sampled", self.saved(".json"))

    def test_quick_scans_can_be_compared(self):
        self.saving("quality", "--quick")
        self.saving("quality", "--quick")
        self.assertEqual(self.saving("compare", *self.paths(".json"))[0], 0)


class TestCorrection(Simulated):
    def test_an_older_scan_is_put_right(self):
        self.use(FAKE_STRIDE=17)
        self.saving("quality")
        path = self.paths(".json")[-1]
        right = self.saved(".json")
        old = json.loads(json.dumps(right))
        old["version"] = "0.5.0"
        old["stats"]["first"].update(average=1.0, max=2)
        old["grade"].update(grade="Excellent", reason="Too good to be true.")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(old, f)
        out = self.cli("show", path)[1]
        self.assertIn("made with version 0.5.0", out)
        again = self.saved(".json")
        self.assertEqual((again["stats"], again["grade"]), (right["stats"], right["grade"]))
        self.assertEqual((again["version"], again["speed"]), ("0.5.0", right["speed"]))
        self.assertIn(right["grade"]["reason"], self.saved(".html"))
        self.assertNotIn("made with version", self.cli("show", path)[1])        # once is enough

    def test_a_folder_that_cannot_be_written(self):
        record = {"disc": {"kind": "dvd", "blocks": 4096}, "end": 4096, "version": "0.5.0", "speed": {},
                  "stats": {"first": {}, "second": {}}, "grade": {}}
        old = scan.Scan.load(DVD, [(i * 16, 3, 0, i / 100) for i in range(256)])
        with mock.patch.object(report, "save_scan", side_effect=PermissionError):
            self.assertTrue(report.correct("somewhere.json", record, old))
        self.assertEqual(record["stats"]["first"]["max"], 24)


class TestShared(WithDisc):
    """Asking about a disc without taking it from macOS."""

    def test_it_works_while_the_disc_is_mounted(self):
        self.fill()
        self.put_in("dvd", FAKE_DRIVE="mounted")
        event = json.loads(self.cli("info", "--shared", "--events")[1].splitlines()[-1])
        self.assertEqual((event["target"]["erases_first"], event["target"]["room"]), (True, 8192))
        self.assertEqual(event["target"]["speeds_x"], [6.0, 4.0, 2.0])
        disc = event["info"]["disc"]
        self.assertEqual((disc["type"], disc["manufacturer_code"]), ("DVD-RW sequential", "FAKEDISC0001"))
        self.assertIn("capacity", event["info"]["unavailable"])

    def test_it_cannot_do_anything_else(self):
        with drive.Session("auto", shared=True) as session:
            for cdb in (mmc.write_10(0, 1), mmc.blank(False), mmc.READ_CAPACITY, mmc.read_10(0, 1)):
                with self.assertRaises(drive.DriveError):
                    session.execute(cdb, alloc=0, direction="none")

    def test_every_kind_of_disc(self):
        for kind in (*EVERY_KIND, "dvd+rdl", "bd"):
            self.put_in(kind)
            with self.subTest(kind):
                target = json.loads(self.cli("info", "--shared", "--events")[1].splitlines()[-1])["target"]
                if kind == "bd":
                    self.assertIn("Blu-ray", target["problem"])
                else:
                    self.assertEqual((target["problem"], target["replaces"]), (None, False))
                    self.assertEqual(target["room"], 359849 if kind.startswith("cd") else 8192)


def make_image(folder, path, udf):
    """An image of a folder, by whatever this computer has for it."""
    if shutil.which("hdiutil"):
        command = ["hdiutil", "makehybrid", "-quiet", *(["-udf"] if udf else ["-iso", "-joliet"]),
                   "-default-volume-name", "TRIP", "-o", path, folder]
    elif shutil.which("genisoimage"):
        command = ["genisoimage", "-quiet", "-input-charset", "utf-8", "-V", "TRIP",
                   *(["-udf"] if udf else ["-R", "-J"]), "-o", path, folder]
    else:
        raise unittest.SkipTest("nothing here can make an image")
    subprocess.run(command, check=True, stderr=subprocess.DEVNULL)


class TestFiles(WithDisc):
    def make(self, udf):
        """Returns the image and what is in it: {path: contents}"""
        folder, rng = os.path.join(self.folder, f"trip-{udf}"), random.Random(5)
        inside = {"notes.txt": rng.randbytes(90), "holiday photos/beach at noon.jpg": rng.randbytes(700_000),
                  "holiday photos/day two/Größe.jpg": rng.randbytes(250_000), "empty": b""}
        inside.update({f"many/{i:03}.dat": rng.randbytes(rng.randrange(1, 5000)) for i in range(150)})
        for path, content in inside.items():
            os.makedirs(os.path.dirname(os.path.join(folder, path)), exist_ok=True)
            with open(os.path.join(folder, path), "wb") as f:
                f.write(content)
        image = os.path.join(self.folder, f"trip-{udf}.iso")
        make_image(folder, image, udf)
        return image, inside

    def test_the_extents_hold_the_files(self):
        for udf in (False, True):
            image, inside = self.make(udf)
            with self.subTest(udf=udf), open(image, "rb") as f:
                reader = files.ImageReader(f)
                tree = files.read_tree(reader, os.path.getsize(image) // 2048)
                self.assertEqual((tree.system, tree.label, tree.complete), ("UDF" if udf else "ISO 9660", "TRIP", True))
                # A Mac may write the ü as two characters
                found = {unicodedata.normalize("NFC", t.path): b"".join(reader.read(*e) for e in t.extents)[:t.size]
                         for t in tree.files if not t.path.endswith(".DS_Store")}
                self.assertEqual({k: v for k, v in found.items() if v != inside.get(k)}, {})
                self.assertEqual(set(found), set(inside))

    def test_discs_made_by_a_mac(self):
        """With newfs_udf and with hdiutil makehybrid -iso -joliet, both on macOS 15."""
        numbers = "".join(f"{i:07}\n" for i in range(2000)).encode()
        for name, system, label, inside in (
                # UDF 2.50 keeps its directories in a partition of their own
                ("udf-2.50.img.gz", "UDF", "SMALL", {"a folder/another/Größe.txt": b"first\n", "numbers.dat": numbers}),
                # Rock Ridge is there, but without the names. The label ends in zeros instead of spaces
                ("joliet-mac.iso.gz", "ISO 9660", "TRIP", {
                    "empty": b"", "notes.txt": b"a note\n", "holiday photos/beach at noon.txt": numbers,
                    "holiday photos/day two/Größe.txt": b"first\n"})):
            with self.subTest(name), gzip.open(os.path.join(HERE, "discs", name)) as f:
                data = f.read()
                reader = files.ImageReader(io.BytesIO(data))
                tree = files.read_tree(reader, len(data) // 2048)
                self.assertEqual((tree.system, tree.label, tree.complete), (system, label, True))
                found = {unicodedata.normalize("NFC", t.path): t for t in tree.files if not t.path.startswith(".")}
                self.assertEqual(set(found), set(inside))
                for path, content in inside.items():
                    held = b"".join(reader.read(*e) for e in found[path].extents)
                    if system == "UDF" and len(content) < 100:      # it shares its sector with what describes it
                        self.assertIn(content, held)
                    else:
                        self.assertEqual(held[:found[path].size], content)

    def test_bad_spots_get_the_names_of_files(self):
        image, _inside = self.make(True)
        size = os.path.getsize(image) // 2048
        self.put_in("dvd", FAKE_DRIVE="scratch", FAKE_BLOCKS=size)
        shutil.copy(image, self.disc)
        with open(image, "rb") as f:
            tree = files.read_tree(files.ImageReader(f), size)
        bad = size // 2 // 16 * 16
        hit = {t.path for t in tree.files for start, count in t.extents if start < bad + 64 and start + count > bad}
        self.assertTrue(hit)
        self.saving("surface")
        found = self.saved(".json")["files"]
        self.assertEqual({f["path"] for f in found["affected"] if f["problem"] == "unreadable"}, hit)
        self.assertIn(f"{len(hit)} of", files.summary(found))
        self.assertIn(f"{len(hit)} of them unreadable in places", self.saving("quality")[1])
        found = self.saved(".json")["files"]
        self.assertLessEqual(hit, {f["path"] for f in found["affected"]})
        self.assertIn("Files on the bad spots", self.saved(".html"))

    def test_affected_files_against_the_slow_way(self):
        rng = random.Random(3)
        for _ in range(200):
            inside = [files.File(str(i), 1, [(rng.randrange(300), rng.randrange(1, 40))
                                             for _ in range(rng.randrange(1, 4))]) for i in range(20)]
            spots = [(a, a + rng.randrange(1, 30), rng.choice(files.PROBLEMS)) for a in rng.sample(range(330), 5)]
            hits = [(f.path, spot) for f in inside for spot in spots
                    if any(s < spot[1] and s + n > spot[0] for s, n in f.extents)]
            worst = {path: min((spot[2] for p, spot in hits if p == path), key=files.PROBLEMS.index)
                     for path, _spot in hits}
            found = files.affected(files.Tree("UDF", "", inside, True), spots)
            self.assertEqual({f["path"]: f["problem"] for f in found["affected"]}, worst)
            self.assertEqual(found["outside"], len(set(spots) - {spot for _path, spot in hits}))

    def test_damage_never_breaks_it(self):
        rng = random.Random(9)
        for udf in (False, True):
            image, _inside = self.make(udf)
            with open(image, "rb") as f:
                good = f.read(600 * 2048)
            size = os.path.getsize(image) // 2048
            for _ in range(150):
                data = bytearray(good)
                for _ in range(rng.choice((1, 10, 300))):
                    data[rng.randrange(16 * 2048, len(data))] = rng.choice((0, 255, rng.randrange(256)))
                files.read_tree(files.ImageReader(io.BytesIO(data)), size, seconds=5)

    def test_a_disc_without_files(self):
        for sector in (bytes(2048), struct.pack("<H", 2) * 1024):
            self.assertIsNone(files.read_tree(mock.Mock(read=lambda _lba, count, sector=sector: sector * count), 4096))


if __name__ == "__main__":
    unittest.main()
