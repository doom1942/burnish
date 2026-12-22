#!/usr/bin/env python3
# PitGlyph tests.
#
# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
import os
import struct
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import pitglyph as ds  # noqa: E402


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
        data = bytearray(36)
        data[0] = 0x05
        data[2] = 0x02
        data[8:16] = b"ASUS    "
        data[16:32] = b"SDRW-08D2S-U    "
        data[32:36] = b"BA01"
        got = ds.parse_inquiry(bytes(data))
        self.assertEqual(got["vendor"], "ASUS")
        self.assertEqual(got["product"], "SDRW-08D2S-U")
        self.assertEqual(got["revision"], "BA01")
        self.assertEqual(got["peripheral_device_type"], 5)

    def test_read_capacity(self):
        data = struct.pack(">II", 2290416, 2048)
        got = ds.parse_read_capacity(data)
        self.assertEqual(got["blocks"], 2290417)
        self.assertEqual(got["bytes"], 2290417 * 2048)

    def test_disc_information(self):
        data = bytearray(16)
        data[2] = 0  # complete
        data[3] = 1
        data[4] = 1
        data[5] = 1
        data[7:11] = struct.pack(">I", 0)
        data[11:15] = struct.pack(">I", 2298496)
        got = ds.parse_disc_information(bytes(data))
        self.assertEqual(got["disc_status"], "complete")
        self.assertEqual(got["sessions"], 1)
        self.assertEqual(got["last_lead_out_lba"], 2298496)

    def test_track_information(self):
        data = bytearray(22)
        data[2] = 1
        data[3] = 1
        data[5] = 2  # complete
        data[6:10] = struct.pack(">I", 0)
        data[10:14] = struct.pack(">I", 2290417)
        data[14:18] = struct.pack(">I", 7471)
        data[18:22] = struct.pack(">I", 2290417)
        got = ds.parse_track_information(bytes(data))
        self.assertEqual(got["track_number"], 1)
        self.assertEqual(got["track_state"], "complete")
        self.assertEqual(got["next_writable_lba"], 2290417)

    def test_format_capacities(self):
        # length = 8 (one descriptor), descriptor: type 0 in top 3 bits
        data = bytearray(12)
        data[2:4] = struct.pack(">H", 8)
        data[4:8] = struct.pack(">I", 2297888)
        got = ds.parse_format_capacities(bytes(data))
        self.assertEqual(got[0]["blocks"], 2297888)
        self.assertEqual(got[0]["type"], 0)

    def test_get_configuration(self):
        data = bytearray()
        features = b""
        # feature 0x0000 profile list: profile 0x0015 current, 0x0010 not
        body = struct.pack(">H", 0x0015) + b"\x00\x01" + \
            struct.pack(">H", 0x0010) + b"\x00\x00"
        features += struct.pack(">H", 0x0000) + bytes([0x80, len(body)]) + body
        # feature 0x0001 function: 4 bytes body
        features += struct.pack(">H", 0x0001) + bytes([0x81, 4]) + b"\x00" * 4
        data = struct.pack(">I", 4) + struct.pack(">H", 0x0015) + b"\x00\x00" \
            + struct.pack(">I", len(features))[:2] + b"\x00\x00" + features
        # header is 8 bytes: len(4) + current profile(2) + reserved(2)
        data = struct.pack(">I", len(features) + 4) + \
            struct.pack(">H", 0x0015) + b"\x00\x00" + features
        got = ds.parse_get_configuration(data)
        self.assertEqual(got["current_profile_name"], "DVD-RW SR")
        self.assertEqual([p["name"] for p in got["profiles"]],
                         ["DVD-RW SR", "DVD-ROM"])
        self.assertTrue(got["profiles"][0]["current"])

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
        with self.assertRaises(ValueError):
            ds.parse_inquiry(b"\x05\x00")
        with self.assertRaises(ValueError):
            ds.parse_read_capacity(b"\x00\x01")


class TestChipsets(unittest.TestCase):
    def test_liteon_family(self):
        c = ds.match_chipset({"vendor": "ASUS", "product": "SDRW-08D2S-U"})
        self.assertIsNotNone(c)
        self.assertIn("Lite-On", c["family"])

    def test_pioneer(self):
        c = ds.match_chipset({"vendor": "PIONEER", "product": "DVR-216D"})
        self.assertEqual(c["family"], "Pioneer")

    def test_unknown(self):
        self.assertIsNone(ds.match_chipset({"vendor": "ACME", "product": "X1"}))


class TestReportAndStats(unittest.TestCase):
    def test_median_smooth(self):
        self.assertEqual(ds.median_smooth([1, 100, 2], window=3)[1], 2)

    def test_write_report_smoke(self):
        rows = [{"offset_mb": float(i), "seconds": 0.1, "mbps": 5.0 + i * 0.01,
                 "ok": True} for i in range(50)]
        stats = {"chunks": 50, "avg_mbps": 5.2, "bad_blocks": 0}
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "r.html")
            ds.write_report(out, "t", stats, rows, [])
            text = open(out).read()
            self.assertIn("<svg", text)
            self.assertIn("Transfer rate", text)


if __name__ == "__main__":
    unittest.main()
