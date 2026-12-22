#!/usr/bin/env python3
# PitGlyph tests.
#
# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Unit tests, plus end-to-end tests against a simulated drive.

The drive replies in TestParsers follow MMC-6. They were generated from the
Linux kernel's struct definitions (include/uapi/linux/cdrom.h), so they are
independent of the parsers they check.

The end-to-end tests need build/macscsi-fake, which "make test" builds from
src/macscsi.c and tests/fake_drive.c.
"""
import contextlib
import csv
import io
import json
import os
import struct
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
import pitglyph as ds  # noqa: E402

FAKE = os.environ.get("MACSCSI_FAKE", os.path.join(HERE, "..", "build", "macscsi-fake"))


class TestDeviceNames(unittest.TestCase):
    def test_bsd_name(self):
        self.assertEqual(ds.bsd_name("disk5"), "disk5")
        self.assertEqual(ds.bsd_name("rdisk5"), "disk5")
        self.assertEqual(ds.bsd_name("/dev/rdisk5"), "disk5")
        self.assertEqual(ds.bsd_name("/dev/disk12"), "disk12")
        self.assertIsNone(ds.bsd_name("IODVDServices/0"))

    def test_raw_path(self):
        self.assertEqual(ds.raw_path("/dev/rdisk5"), "/dev/rdisk5")


class TestParsers(unittest.TestCase):
    def test_inquiry(self):
        got = ds.parse_inquiry(b"\x05\x80\x02\x32\x1f\x00\x00\x00ASUS    SDRW-08D2S-U    BA01")
        self.assertEqual(got["vendor"], "ASUS")
        self.assertEqual(got["product"], "SDRW-08D2S-U")
        self.assertEqual(got["revision"], "BA01")
        self.assertEqual(got["peripheral_device_type"], 5)

    def test_read_capacity(self):
        got = ds.parse_read_capacity(struct.pack(">II", 2290431, 2048))
        self.assertEqual(got["blocks"], 2290432)
        self.assertEqual(got["bytes"], 4690804736)

    def test_finalised_disc(self):
        got = ds.parse_disc_information(bytes.fromhex("00200e01010101" + "00" * 27))
        self.assertEqual(got["disc_status"], "complete")
        self.assertEqual(got["sessions"], 1)
        self.assertEqual(got["last_track"], 1)
        self.assertFalse(got["erasable"])

    def test_blank_disc(self):
        got = ds.parse_disc_information(bytes.fromhex("00201001010101" + "00" * 27))
        self.assertEqual(got["disc_status"], "blank")
        self.assertTrue(got["erasable"])

    def test_track_information(self):
        got = ds.parse_track_information(bytes.fromhex(
            "001a010100040101000000001122334400010203000000000022f30000000000"))
        self.assertEqual(got["track_number"], 1)
        self.assertEqual(got["track_mode"], 4)
        self.assertEqual(got["next_writable_lba"], 0x11223344)
        self.assertEqual(got["free_blocks"], 0x010203)
        self.assertEqual(got["track_size_blocks"], 2290432)

    def test_get_configuration(self):
        got = ds.parse_get_configuration(bytes.fromhex(
            "0000001000000014" "00000308" "0014010000100000"))
        self.assertEqual(got["current_profile_name"], "DVD-RW sequential")
        self.assertEqual([(p["name"], p["current"]) for p in got["profiles"]],
                         [("DVD-RW sequential", True), ("DVD-ROM", False)])
        self.assertEqual(got["features"], [{"feature": 0, "version": 0, "current": True}])

    def test_format_capacities(self):
        got = ds.parse_format_capacities(bytes.fromhex(
            "00000010" "0022f300" "02000800" "00231020" "54000010"))
        self.assertEqual(got[0], {"current": "formatted", "blocks": 2290432})
        self.assertEqual(got[1], {"format_type": 0x15, "blocks": 2297888})

    def test_dvd_structure(self):
        got = ds.parse_dvd_structure_physical(bytes.fromhex(
            "00130000" "32020200" "00030000" "0025f2ff" "0000000000"))
        self.assertEqual(got["book_type_name"], "DVD-RW")
        self.assertEqual(got["part_version"], 2)
        self.assertEqual(got["layers"], 1)
        self.assertEqual(got["data_start_sector"], 0x30000)
        self.assertEqual(got["data_end_sector"], 0x25f2ff)

    def test_media_ids(self):
        dash = bytearray(68)
        dash[20:27], dash[28:35] = b"\x03OPTODI", b"\x04SCW004"
        self.assertEqual(ds.parse_media_id_dash(bytes(dash)), "OPTODISCW004")
        plus = bytearray(260)
        plus[23:35] = b"MCC\x00\x00\x00\x00\x00004\x00"
        self.assertEqual(ds.parse_media_id_plus(bytes(plus)), "MCC-004-000")

    def test_error_counts(self):
        self.assertEqual(ds.parse_error_counts(bytes.fromhex("0000008e00070001") + bytes(8)),
                         (142, 7, 1))
        with self.assertRaises(ds.MMCError):
            ds.parse_error_counts(b"\x00\x00")

    def test_parse_mediainfo_text(self):
        text = ("INQUIRY:                [ASUS    ][SDRW-08D2S-U    ][BA01]\n"
                " Mounted Media:         14h, DVD-RW Sequential\n"
                " Media ID:              OPTODISCW004\n"
                " Disc status:           complete\n"
                "READ CAPACITY:          2290432*2048=4690804736\n")
        got = ds.parse_mediainfo_text(text)
        self.assertEqual(got["inquiry"]["product"], "SDRW-08D2S-U")
        self.assertEqual(got["media_id"], "OPTODISCW004")
        self.assertEqual(got["disc_status"], "complete")

    def test_short_data_rejected(self):
        for parser in (ds.parse_inquiry, ds.parse_read_capacity, ds.parse_disc_information,
                       ds.parse_track_information, ds.parse_format_capacities,
                       ds.parse_get_configuration, ds.parse_dvd_structure_physical,
                       ds.parse_media_id_dash, ds.parse_media_id_plus):
            with self.subTest(parser.__name__), self.assertRaises(ValueError):
                parser(b"\x05\x00")


class TestReportAndStats(unittest.TestCase):
    def test_median_smooth(self):
        self.assertEqual(ds.median_smooth([1, 100, 2], window=3)[1], 2)

    def test_write_report_smoke(self):
        rows = [{"offset_mb": float(i), "seconds": 0.1, "mbps": 5.0 + i * 0.01,
                 "ok": True} for i in range(50)]
        stats = {"chunks": 50, "avg_mbps": 5.2, "bad_blocks": 0}
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "r.html")
            ds.write_report(out, "t", stats, rows, [])
            with open(out, encoding="utf-8") as f:
                text = f.read()
        self.assertIn("<svg", text)
        self.assertIn("Transfer rate", text)

    def test_quality_stats(self):
        # 16 ECC blocks at 0.1 s each: 1 PI error apiece, one with 6 PI failures
        samples = [(i * 16, 1, 6 if i == 5 else 0, (i + 1) * 0.1) for i in range(16)]
        self.assertEqual(ds.sum_pi8(samples), [(0, 8), (128, 8)])
        got = ds.quality_stats(samples)
        self.assertEqual(got["pi_errors_total"], 16)
        self.assertEqual(got["pi_errors_per_8_ecc_max"], 8)
        self.assertEqual(got["pi_failures_max"], 6)
        self.assertEqual(got["ecc_blocks_over_pif_limit"], 1)
        self.assertEqual(got["coverage_pct"], 100.0)
        self.assertEqual(got["avg_speed_x"], round(256 * 2.048 / 1.6 / 1385, 2))
        self.assertFalse(got["within_limits"])


@unittest.skipUnless(os.path.isfile(FAKE), "simulated drive not built (run: make test)")
class TestSimulatedDrive(unittest.TestCase):
    BLOCKS = 4096

    def setUp(self):
        self.use(None)

    def use(self, fault):
        env = {"MACSCSI": FAKE, "FAKE_BLOCKS": str(self.BLOCKS)}
        if fault:
            env["FAKE_DRIVE"] = fault
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)

    def cli(self, *args):
        """Run a command. Returns (exit code, stdout, stderr)."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = ds.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_opens_and_identifies_the_drive(self):
        for selector in ("IODVDServices/0", "auto", "disk5", "/dev/rdisk5"):
            with self.subTest(selector), ds.MMCSession(selector) as session:
                r = session.execute([0x12, 0, 0, 0, 36, 0], alloc=36)
                self.assertEqual(ds.parse_inquiry(r.data)["product"], "SDRW-08D2S-U")

    def test_open_failures_say_what_to_do(self):
        for fault, advice in (("mounted", "diskutil unmountDisk"), ("denied", "Documents")):
            self.use(fault)
            with self.subTest(fault), self.assertRaisesRegex(ds.MMCError, advice):
                ds.MMCSession("disk5")

    def test_unknown_drive(self):
        with self.assertRaisesRegex(ds.MMCError, "disk9"):
            ds.MMCSession("disk9")

    def test_rejects_a_malformed_command(self):
        with ds.MMCSession("auto") as session:
            with self.assertRaises(ds.MMCError):
                session.execute([0x12, 0, 0], alloc=36)
            self.assertTrue(session.execute([0x12, 0, 0, 0, 36, 0], alloc=36).ok)

    def test_info(self):
        with ds.MMCSession("auto") as session:
            ds.wait_ready(session)
            info = ds.gather_info(session)
        self.assertEqual(info["get_configuration"]["current_profile_name"], "DVD-RW sequential")
        self.assertEqual(info["disc_information"]["disc_status"], "complete")
        self.assertEqual(info["capacity"]["blocks"], self.BLOCKS)
        self.assertEqual(info["track_1"]["track_size_blocks"], self.BLOCKS)
        self.assertEqual(info["dvd_structure_physical"]["book_type_name"], "DVD-RW")
        self.assertEqual(info["media_id"], "FAKEDISC0001")

    def test_no_disc(self):
        self.use("empty")
        code, _out, err = self.cli("quality", "auto")
        self.assertEqual(code, 1)
        self.assertIn("no disc", err)

    def test_blank_disc_is_not_scanned(self):
        self.use("blank")
        code, _out, err = self.cli("quality", "auto")
        self.assertEqual(code, 1)
        self.assertIn("nothing on it", err)

    def test_probe(self):
        code, out, _err = self.cli("quality", "auto", "--probe-only")
        self.assertEqual(code, 0)
        self.assertIn("Error counts:      supported", out)

    def test_drive_without_error_counts(self):
        self.use("plain")
        code, out, _err = self.cli("quality", "auto")
        self.assertEqual(code, 2)
        self.assertIn("not supported", out)

    def scan(self, *extra):
        with tempfile.TemporaryDirectory() as td:
            code, out, _err = self.cli("quality", "auto", "--out-dir", td, *extra)
            self.assertEqual(code, 0)
            summary = json.loads(out[out.index("\n{") + 1:])
            with open(summary["csv"], newline="") as f:
                rows = list(csv.DictReader(f))
            with open(summary["report"], encoding="utf-8") as f:
                page = f.read()
        return summary, rows, page

    def test_full_scan(self):
        summary, rows, page = self.scan()
        # The probe reads the first ECC block; the scan covers the rest.
        self.assertEqual([int(r["sector"]) for r in rows], list(range(16, self.BLOCKS, 16)))
        self.assertIsNone(summary["stopped"])
        self.assertEqual(summary["stats"]["coverage_pct"], 100.0)
        self.assertEqual(summary["stats"]["pi_errors_total"], sum(int(r["pi_errors"]) for r in rows))
        self.assertEqual(page.count("<svg"), 2)
        self.assertNotIn("Partial scan", page)

    def test_short_scan(self):
        _summary, rows, _page = self.scan("--mb", "2")
        self.assertEqual(int(rows[-1]["sector"]), 1024 - 16)

    def test_partial_scans_are_saved(self):
        for fault, reason in (("scratch", "ASC=0x11"), ("stuck", "stopped advancing")):
            self.use(fault)
            with self.subTest(fault):
                summary, rows, page = self.scan()
                self.assertIn(reason, summary["stopped"])
                self.assertEqual(len(rows), self.BLOCKS // 32 - (1 if fault == "scratch" else 0))
                self.assertIn("Partial scan", page)


if __name__ == "__main__":
    unittest.main()
