# Burnish tests: which burn a disc comes from, and whether it came out better than another one.
#
# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
import json
import math
import os
import random
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_forge import Small  # noqa: E402

from burnish import learn, report, scan, versus  # noqa: E402
from burnish.drive import DriveError  # noqa: E402

DVD, END = scan.KINDS["dvd"], 2290224


def a_scan(first, second, bad_from=3.45, bad=(1.6, 4.0), read=3.0, end=END, seed=1, drive="ASUS SDRW-08D2S-U BA01"):
    """A record and a scan with this many errors of both kinds on average, and more by these shares from some GB on,
    like a DVD-RW of the drive that all of this was made for."""
    luck, found, at, seconds = random.Random(seed), scan.Scan(DVD), 0, 0.0
    while at < end:
        up = min(1.0, max(0.0, (at * 2048 / 1e9 - bad_from) / 0.4))
        means = first / DVD.group * (1 + bad[0] * up), second * (1 + bad[1] * up)
        found.samples.append((at, *(max(0, round(luck.gauss(m, math.sqrt(m) + 0.3))) for m in means), seconds))
        at, seconds = at + 17, seconds + 17 / (read * DVD.sectors_1x)
    record = {"test": "quality", "date": "2026-12-27T17:32:00", "drive": drive, "end": end,
              "disc": {"type": "DVD-RW sequential", "profile": 0x14, "kind": "dvd",
                       "manufacturer_code": "OPTODISCW004", "blocks": end}}
    report.judge(record, found, {"requested_x": 4.0, "mode": "CLV", "accepted": True})
    record["score"] = scan.score_of(found)
    return record, found


class TestTwoScans(unittest.TestCase):
    def said(self, *args):
        found = versus.compare(*args)
        return found["title"], [row["text"] for row in found["rows"]], found

    def test_better_worse_and_the_same(self):
        before, after = a_scan(320, 2.3), a_scan(190, 2.2, seed=2)
        title, rows, found = self.said(after, before)
        self.assertEqual(title, "Better")
        self.assertRegex(rows[0], r"^(39|4[01])% fewer PI errors\.$")
        self.assertEqual(rows[1], "About as many PI failures.")
        self.assertIsNone(found["note"])
        self.assertRegex(found["limit"], r"^Both discs go bad at about 3\.[45] GB\. That is more likely the disc than ")
        self.assertRegex(versus.in_words(found), r"^Better\. \d+% fewer PI errors\. About as many .* Both discs go bad")
        self.assertEqual(self.said(before, after)[0], "Worse")
        title, rows, found = self.said(a_scan(195, 2.25, seed=3), after)
        self.assertEqual((title, rows), ("About the same", ["About as many PI errors.", "About as many PI failures."]))
        self.assertRegex(versus.in_words(found), r"^About the same\. Both discs", "that says it all")

    def test_each_part_of_the_disc_counts_on_its_own(self):
        """The settings only helped where the disc was any good. That is what the three burns of 27 December 2026
        showed."""
        good = a_scan(200, 2.3, bad=(3.0, 4.0), seed=4)
        title, rows, _found = self.said(good, a_scan(340, 2.3, bad=(1.45, 4.0), seed=5))
        self.assertEqual(title, "Better")
        self.assertRegex(rows[0], r"^\d\d% fewer PI errors up to 3\.[45] GB, and about as many PI errors after that\.$")
        mixed, rows, _found = self.said(a_scan(200, 5.0, bad_from=9), a_scan(340, 2.3, bad_from=9, seed=5))
        self.assertEqual(mixed, "Better in one way, worse in another")
        self.assertEqual(rows[1], "2.1 times as many PI failures.")

    def test_getting_worse_is_not_going_bad(self):
        """Many good discs have more errors towards the edge. That is no reason to leave it empty."""
        _title, _rows, found = self.said(a_scan(40, 0.02), a_scan(42, 0.02, seed=8))
        self.assertIsNotNone(found["until"])
        self.assertIsNone(found["limit"])

    def test_nothing_is_made_of_a_few_errors(self):
        """Two good discs, where one has three PI failures and the other one."""
        title, rows, found = self.said(a_scan(20, 0.0003, bad_from=9), a_scan(20.5, 0.0001, bad_from=9, seed=7))
        self.assertEqual((title, rows[1], found["limit"]), ("About the same", "About as many PI failures.", None))

    def test_what_changes_the_counts_by_itself(self):
        slow, fast = a_scan(230, 2.6, read=2.2), a_scan(195, 2.2, seed=2)
        title, _rows, found = self.said(slow, fast)
        self.assertEqual(title, "About the same", "18% more is nothing at another reading speed")
        self.assertIn("This one was read at 2.2x on average, and the other one at 3.0x", found["note"])
        self.assertEqual(self.said(a_scan(230, 2.6), fast)[0], "Worse", "but it is at the same one")
        note = self.said(a_scan(230, 2.6, drive="PIONEER"), fast)[2]["note"]
        self.assertIn("in different drives", note)

    def test_only_what_both_have(self):
        """A disc with less on it is compared with the start of the other one, and one with next to nothing on it not
        at all."""
        whole = a_scan(200, 2.3)
        title, _rows, found = self.said(a_scan(200, 2.3, end=END // 2, seed=8), whole)
        self.assertEqual((title, found["until"]), ("About the same", None))
        short = scan.Scan.load(DVD, [s for s in whole[1].samples if s[0] < END // 48])
        self.assertIsNone(versus.compare((whole[0], short), whole))
        cd = scan.Scan.load(scan.KINDS["cd"], whole[1].samples)
        with self.assertRaisesRegex(DriveError, "different kinds of disc"):
            versus.compare((whole[0], cd), whole)


class TestWhichBurn(unittest.TestCase):
    def burn(self, date, end=END, scans=(), kind="DVD-RW", code="OPTODISCW004"):
        return {"file": f"burnish-burn-{date}.json", "date": date, "how": "4x", "kind": (kind, code), "end": end,
                "scans": list(scans)}

    def test_the_last_one_that_fits(self):
        record, _found = a_scan(20, 0.1, end=END)
        first, second, other, later = (self.burn("2026-12-27T16:01"), self.burn("2026-12-27T17:04"),
                                       self.burn("2026-12-27T17:20", end=END // 2), self.burn("2026-12-28T09:00"))
        self.assertIs(versus.burn_of(record, None, [first, second, other, later]), second)
        self.assertIsNone(versus.burn_of(record, None, [other, later]))
        self.assertIsNone(versus.burn_of(record, None, [self.burn("2026-12-27T17:04", code="ANOTHER")]))
        first["scans"].append("burnish-quality-1.json")             # it was scanned as part of the burn
        self.assertIs(versus.burn_of(record, "/x/burnish-quality-1.json", [first, second]), first)

    def test_a_disc_that_can_only_be_burned_once(self):
        """With two copies of a film there is no telling which of them this is."""
        record, _found = a_scan(20, 0.1)
        record["disc"].update(type="DVD+R", profile=0x1B)
        one, two = (self.burn(date, kind="DVD+R") for date in ("2026-12-26T10:00", "2026-12-26T11:00"))
        self.assertIs(versus.burn_of(record, None, [one]), one)
        self.assertIsNone(versus.burn_of(record, None, [one, two]))

    def test_in_words(self):
        record = {"speed": {"requested_x": 4.0}, "settings": ["SmartBurn off and switch B on",
                                                              "the drive was warmed up first"], "erased": True}
        self.assertEqual(versus.how(record), "4x, SmartBurn off and switch B on, warmed up first, quickly erased")
        self.assertEqual(versus.how({"speed": {"parts": [[0, 8.0], [1220704, 6.0]]}, "was": None}),
                         "8x up to 2.50 GB, then 6x")
        self.assertEqual(versus.how({"was": "fully erased"}), "the drive's own speed, fully erased")
        self.assertEqual(versus.day("2026-12-28T01:03:44"), "28 December 2026, 01:03")

    def test_how_a_dvd_rw_was_before(self):
        for profile, in_steps, erased, was in (
                (0x14, False, True, "quickly erased"), (0x14, True, True, "fully erased"),
                (0x14, True, False, "fully erased or new"), (0x1A, True, False, None), (0x1B, True, False, None)):
            self.assertEqual(versus.state_of({"profile": profile, "in_steps": in_steps}, erased), was)


class TestFromStartToEnd(Small):
    """On a small simulated DVD-RW, whose errors go by the speed and by SmartBurn."""

    def setUp(self):
        super().setUp()
        self.put_in("dvd", FAKE_LASER="turns,smart")
        smaller = mock.patch.multiple(learn, SMALLEST=64)
        smaller.start()
        self.addCleanup(smaller.stop)

    def test_a_burn_and_the_one_before_it(self):
        code, out, err = self.burn("--speed", "4", "--after", "full")
        self.assertEqual((code, err), (0, ""))
        self.assertNotIn("Next to the scan", out, "there is none yet")
        code, out, err = self.burn("--erase", "--speed", "4", "--switches", "smartburn-off", "--after", "full")
        self.assertEqual((code, err), (0, ""))
        self.assertRegex(out, r"Next to the scan of \d+ \w+ \d{4}, \d\d:\d\d \(4x, fully erased or new\): Better\. "
                              r"\d+% fewer PI errors\.")
        record = self.result("quality")
        self.assertEqual(record["burned"]["how"], "4x, SmartBurn off, quickly erased")
        self.assertIn("4x, SmartBurn off, quickly erased", self.saved_page("quality"))
        self.assertEqual([self.result("burn")[k] for k in ("was", "switches")], ["quickly erased", ["smartburn-off"]])
        events = self.events("show", [p for p in self.paths(".json") if "-quality-" in p][-1])[1]
        beside = next(e for e in events if e["event"] == "versus")
        self.assertEqual((beside["title"], len(beside["others"])), ("Better", 1))
        self.assertTrue(beside["first"] and beside["second"])

    def test_a_scan_that_somebody_starts_later(self):
        """It says how the disc was burned, and Auto learns from it, if it was read like the others."""
        self.assertEqual(self.burn("--speed", "4", "--after", "none")[0], 0)
        self.assertNotIn("score", self.result("burn"))
        code, out, err = self.saving("quality", "--speed", "2")
        self.assertEqual((code, err), (0, ""))
        self.assertRegex(out, r"Burned on \d+ \w+ \d{4}, \d\d:\d\d: 4x, fully erased or new\.")
        self.assertNotIn("Auto goes by", out, "it was read at another speed")
        code, out, _err = self.saving("quality")
        self.assertIn("Auto goes by this scan from now on, too.", out)
        burned = self.result("burn")
        self.assertEqual(burned["score"], self.result("quality")["score"])
        self.assertEqual(burned["after"][0]["title"], self.result("quality")["grade"]["grade"])
        self.assertEqual(len(next(iter(learn.all_tests(self.folder).values()))), 1)
        self.assertNotIn("Auto goes by", self.saving("quality")[1], "once is enough")

    def test_picking_the_other_one(self):
        for args in (("--speed", "4"), ("--erase", "--speed", "2"), ("--erase", "--speed", "4")):
            self.assertEqual(self.burn(*args, "--after", "full")[0], 0)
        scans = [p for p in self.paths(".json") if "-quality-" in p]
        code, events = self.events("compare", "--no-page", scans[0], scans[2])
        self.assertEqual((code, [e["event"] for e in events]), (0, ["versus", "log", "done"]))
        self.assertEqual(events[0]["title"], "About the same")
        self.assertEqual([os.path.basename(o["file"]) for o in events[0]["others"]],
                         [os.path.basename(p) for p in scans[1::-1]], "newest first")
        code, out, _err = self.cli("compare", "--no-page", scans[2])
        self.assertIn("(2x, quickly erased): Better", out)
        code, out, _err = self.saving("compare", scans[2])
        self.assertIn("Report: ", out)
        burned = next(p for p in self.paths(".json") if "-burn-" in p)
        code, _out, err = self.cli("compare", "--no-page", burned)
        self.assertEqual((code, "is not a quality scan" in err), (1, True))
        for path in scans[1:]:
            os.remove(path)
        self.assertIn("no other scan of that kind", self.cli("compare", "--no-page", scans[0])[2])

    def test_a_damaged_result_does_no_harm(self):
        self.assertEqual(self.burn("--speed", "4", "--after", "full")[0], 0)
        with open(os.path.join(self.folder, "burnish-quality-20261201-000000.json"), "w", encoding="utf-8") as f:
            f.write("{")
        with open(os.path.join(self.folder, "burnish-burn-20261201-000000.json"), "w", encoding="utf-8") as f:
            json.dump({"test": "burn"}, f)
        code, out, err = self.saving("quality")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Next to the scan of", out)


if __name__ == "__main__":
    unittest.main()
