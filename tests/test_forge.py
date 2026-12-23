# Pit Tools tests: test burns, the drive's burn switches, and burns that check themselves.
#
# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""With FAKE_LASER, the errors on a disc in the simulated drive depend on how it was burned.
At 6x they climb towards the edge, at 2x there are more everywhere, and 4x is best."""
import contextlib
import glob
import json
import math
import os
import random
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_burning import WithDisc  # noqa: E402
from test_pittools import connect  # noqa: E402

from pittools import careful, drive, forge, learn, mmc, scan, switches, writer  # noqa: E402

SPEEDS = [(8.0, 11080), (6.0, 8310), (4.0, 5540), (3.0, 4155)]


class TestSwitches(unittest.TestCase):
    PAGE = bytes.fromhex("2e00001b00000000000000000000")         # both from a real SDRW-08D2S-U
    MASK = bytes.fromhex("002effff00000000000000000000")

    class Session:
        """A drive with this page of settings, which may change it by itself."""

        def __init__(self, page, mask, keeps=True):
            self.page, self.mask, self.keeps, self.sent = page, mask, keeps, []

        def insist(self, cdb, alloc=0, direction="in", data=b"", **_kw):
            if cdb[0] == 0x55:
                self.sent.append(data)
                if self.keeps:
                    self.page = data[10:]
                return drive.Reply(0, b"", b"")
            body = self.mask if cdb[2] & 0x40 else self.page
            if not body:
                return drive.Reply(2, bytes([0x70, 0, 5, 0, 0, 0, 0, 10, 0, 0, 0, 0, 0x24, 0]), b"")
            return drive.Reply(0, b"", (bytes([0, 22, 0, 0, 0, 0, 0, 0, 0x30, len(body)]) + body).ljust(252, b"\0"))

        def do(self, cdb, _what, **kw):
            return self.insist(cdb, **kw)

        def wait_ready(self):
            pass

    def test_what_a_real_drive_has(self):
        theirs = switches.Switches(self.Session(self.PAGE, self.MASK))
        self.assertEqual((theirs.available, theirs.now), (0x2E, 0))
        self.assertEqual([s["key"] for s in theirs.describe()], ["smartburn-off", "a", "b", "c"])

    def test_changing_them_leaves_the_rest_of_the_page_alone(self):
        session = self.Session(self.PAGE, self.MASK)
        with switches.Switches(session).put_back() as theirs:
            theirs.set(switches.named(["a", "smartburn-off"]))
            theirs.set(switches.named(["a", "smartburn-off"]))          # nothing to do
            self.assertEqual(theirs.now, 0x22)
        self.assertEqual([data.hex() for data in session.sent],
                         ["00" * 8 + "300e" + "2e22001b" + "00" * 10, "00" * 8 + "300e" + "2e00001b" + "00" * 10])

    def test_they_are_put_back_after_a_mishap(self):
        session = self.Session(self.PAGE[:1] + b"\x04" + self.PAGE[2:], self.MASK)
        with contextlib.suppress(ZeroDivisionError), switches.Switches(session).put_back() as theirs:
            theirs.set(0x02)
            raise ZeroDivisionError
        self.assertEqual(session.page[1], 0x04)

    def test_another_makers_page_is_left_alone(self):
        for page, mask in ((b"", b""), (self.PAGE, b""), (self.PAGE, bytes(14)), (b"\x2e", b"\x2e"),
                           (b"\x3f" + self.PAGE[1:], b"\0\x3f" + bytes(12)), (bytes(14), bytes(14))):
            session = self.Session(page, mask)
            theirs = switches.Switches(session)
            with self.subTest(page=page.hex(), mask=mask.hex()):
                self.assertEqual((theirs.available, theirs.describe()), (0, []))
                with self.assertRaisesRegex(drive.DriveError, "no burn switches"):
                    theirs.set(0x02)
                self.assertEqual(session.sent, [])

    def test_a_drive_that_does_not_keep_them(self):
        session = self.Session(self.PAGE, self.MASK, keeps=False)
        with self.assertRaisesRegex(drive.DriveError, "did not keep its switches: it has no switch on"):
            switches.Switches(session).set(0x02)

    def test_names(self):
        self.assertEqual(switches.named([" A", "smartburn-off "]), 0x22)
        self.assertEqual(switches.in_words(0x2E), "SmartBurn off, switch A on, switch B on and switch C on")
        self.assertEqual(switches.way_name(4.0, 0x02), "4x with switch A on")
        with self.assertRaisesRegex(drive.DriveError, "no switch called d"):
            switches.named(["d"])


def made_up(ways, effect=lambda way, at: 0.0, noise=0.2, seed=1, spoil=lambda n, at: 0.0):
    """A test burn of a disc with its own ups and downs. effect(way, at) is what a way of burning
    does to the errors there, as a natural logarithm."""
    rng = random.Random(seed)
    ups = [rng.gauss(0, 0.4) for _ in range(4)]
    stripes = []
    for n, s in enumerate(forge.plan(2295104, ways)):
        at = (s.offset + s.sectors / 2) / 2295104
        level = math.log(50) + sum(u * math.cos(math.pi * i * at) for i, u in enumerate(ups))
        stripes.append({"way": ways.index(s.way), "at": at, "real_x": min(s.way.x, 3.3 + 4.7 * at),
                        "score": math.exp(level + effect(s.way, at) + rng.gauss(0, noise) + spoil(n, at))})
    return {"end": 2295104, "stripes": stripes,
            "ways": [{"x": w.x, "kbps": w.kbps, "switches": switches.keys(w.switches)} for w in ways]}


class TestLearning(unittest.TestCase):
    ways = forge.ways_to_try(SPEEDS)

    def titles(self, *args, discs=100, **kw):
        """How often each speed comes out best, and how often that is said to be sure."""
        found = [learn.work_out([made_up(self.ways, *args, seed=seed, **kw)]) for seed in range(discs)]
        return [f["best"]["x"] for f in found], [f["verdict"]["title"] for f in found]

    def test_a_speed_that_is_better(self):
        best, titles = self.titles(lambda way, at: {8: 0.8, 6: 0.4, 3: 0.4}.get(way.x, 0))
        self.assertGreater(best.count(4.0), 98)
        self.assertGreater(titles.count("Burns best at 4x"), 95)

    def test_a_speed_that_is_only_bad_at_the_edge(self):
        best, titles = self.titles(lambda way, at: 2.4 * max(0, at - 0.5) if way.x == 8 else 0)
        self.assertNotIn(8.0, best)
        self.assertGreater(sum(t.startswith("Burns best") for t in titles), 80)

    def test_nothing_is_made_up(self):
        """Neither from nothing, nor from a cold drive or dust. Now and then it has to be wrong:
        being 95% sure means just that."""
        for name, spoil in (("nothing", lambda n, at: 0), ("cold", lambda n, at: max(0, 0.8 - 8 * at)),
                            ("dust", lambda n, at: 2.5 if n in (7, 22) else 0)):
            with self.subTest(name):
                self.assertGreater(self.titles(spoil=spoil)[1].count("No clear winner"), 90)

    def test_a_drive_that_keeps_to_one_speed(self):
        test = made_up(self.ways)
        for stripe in test["stripes"]:
            stripe["real_x"] = 4.0
        self.assertEqual(learn.work_out([test])["verdict"]["title"], "Nothing to compare")

    def test_a_switch(self):
        ways = forge.ways_to_try(SPEEDS, 0x2E)
        self.assertEqual([w.name for w in ways[4:]], ["6x with SmartBurn off", "6x with switch A on",
                                                      "6x with switch B on", "6x with switch C on"])
        good = learn.work_out([made_up(ways, lambda way, at: -1.0 if way.switches == 2 else 0)])
        self.assertEqual(good["best"]["switches"], ["a"])
        self.assertEqual(good["best"]["name"], f"{good['best']['x']:g}x with switch A on")
        self.assertIn("with switch A on", good["verdict"]["title"])
        self.assertRegex(good["switches"][0]["text"], r"^Switch A on: [56]\d% fewer errors\.$")
        self.assertIn("no clear difference", good["switches"][1]["text"])
        bad = learn.work_out([made_up(ways, lambda way, at: 1.0 if way.switches == 4 else 0)])
        self.assertEqual(bad["best"]["switches"], [])
        self.assertRegex(bad["switches"][1]["text"], r"^Switch B on: 2\.\d times the errors\.$")

    def test_two_discs_say_more_than_one(self):
        def discs(count):
            """How often that many are enough to see that 8x has a quarter more errors."""
            tests = [[made_up(self.ways, lambda way, at: 0.22 if way.x == 8 else 0, seed=n + 100 * i)
                      for i in range(count)] for n in range(40)]
            return sum(any(a["x"] == 8 and a["sure"] for a in learn.work_out(t)["against"]) for t in tests)
        self.assertGreater(discs(2), discs(1) + 4)

    def test_a_worse_disc_does_not_change_the_comparison(self):
        first, second = made_up(self.ways, seed=3), made_up(self.ways, seed=4)
        before = learn.work_out([first, second])["against"]
        for stripe in second["stripes"]:
            stripe["score"] *= 4
        for a, b in zip(before, learn.work_out([first, second])["against"]):
            self.assertEqual((a["x"], a["sure"]), (b["x"], b["sure"]))
            self.assertAlmostEqual(a["ratio"], b["ratio"], delta=0.05)

    def test_a_speed_that_broke_down(self):
        test = {**made_up(self.ways, lambda way, at: 0 if way.x == 8 else 0.7), "failed": 0}
        found = learn.work_out([test])
        self.assertNotEqual(found["best"]["x"], 8.0)
        self.assertIn("8x broke down", found["verdict"]["reason"])

    def test_too_little_to_go_by(self):
        test = made_up(self.ways)
        for kept in (0, 3, 7):
            self.assertIsNone(learn.work_out([{**test, "stripes": test["stripes"][:kept]}]))

    def test_the_real_drive(self):
        """The test burn that PitForge made with an SDRW-08D2S-U on 22 December 2026."""
        with open(os.path.join(HERE, "replies", "real-test-burn.json"), encoding="utf-8") as f:
            found = learn.work_out([json.load(f)])
        for way, x, score in zip(found["ways"], (4.0, 3.0), (344, 304)):        # what PitForge made of it back then
            self.assertEqual(way["x"], x)
            self.assertAlmostEqual(way["score"], score, delta=0.05 * score)
        self.assertEqual(found["verdict"]["title"], "No clear winner")
        self.assertIn("other discs may suit this drive better", found["verdict"]["reason"])
        self.assertEqual(found["best"], {"x": 3.0, "switches": [], "name": "3x"})
        self.assertTrue(all("no clear difference" in s["text"] for s in found["switches"]), found["switches"])

    def test_words(self):
        self.assertEqual([learn._percent(r) for r in (0.8, 1.0, 1.5, 2.04)],
                         ["20% fewer errors", "0% more errors", "50% more errors", "2.0 times the errors"])
        self.assertEqual([learn._listed(items) for items in (["a"], ["a", "b"], ["a", "b", "c"])],
                         ["a", "a and b", "a, b and c"])


class TestPlans(unittest.TestCase):
    def test_every_way_is_tried_all_over_the_disc(self):
        for room, bits in ((2295104, 0), (2295104, 0x2E), (714544, 0), (4173824, 0x02)):
            ways = forge.ways_to_try(SPEEDS, bits)
            stripes = forge.plan(room, ways)
            with self.subTest(room=room, bits=bits):
                self.assertLess(stripes[-1].offset + stripes[-1].sectors + 32 * len(stripes), room + 1)
                self.assertGreater(stripes[-1].offset + stripes[-1].sectors, 0.95 * room)
                self.assertTrue(all(s.sectors >= forge.SHORTEST and not s.sectors % 16 for s in stripes))
                places = {way: [i for i, s in enumerate(stripes) if s.way == way] for way in ways}
                self.assertEqual(len({len(p) for p in places.values()}), 1)
                middles = [sum(p) / len(p) for p in places.values()]
                self.assertLess(max(middles) - min(middles), 0.12 * len(stripes))
                for s in stripes:
                    first, sectors = forge.settled(s.offset, s.sectors)
                    self.assertGreater(first, s.offset + 12 * forge.MB)
                    self.assertLessEqual(first + sectors, s.offset + s.sectors - forge.CLEAR)
                    self.assertGreaterEqual(sectors, 16 * forge.MB)

    def test_a_disc_that_is_too_small(self):
        with self.assertRaisesRegex(drive.DriveError, "not enough room"):
            forge.plan(65536, forge.ways_to_try(SPEEDS))

    def test_speeds(self):
        disc = {"kind": "dvd", "write_speeds_kbps": [22160, 16620, 11080, 8310, 5540, 3324]}
        self.assertEqual([x for x, _k in forge.pick_speeds(disc)], [16, 12, 8, 6])
        self.assertEqual([x for x, _k in forge.pick_speeds(disc, (4, 8.2, 8, 1))], [8, 4, 2.4])
        with self.assertRaisesRegex(drive.DriveError, "does not list its write speeds"):
            forge.pick_speeds({"kind": "dvd"})


class TestScores(unittest.TestCase):
    def score(self, first, second, unreadable=()):
        samples = [(16 * i, first, second, i / 100) for i in range(64)]
        return scan.score_of(scan.Scan.load(scan.KINDS["dvd"], samples, unreadable))

    def test_scores(self):
        self.assertEqual(self.score(0, 0), 0)
        self.assertEqual(self.score(35, 0), 100)        # 280 in 8 blocks
        self.assertEqual(self.score(0, 1), 100)
        self.assertEqual(self.score(7, 0), 20)
        self.assertGreater(self.score(0, 0, [[512, 1024]]), 200)
        self.assertEqual(scan.score_of(scan.Scan(scan.KINDS["dvd"])), 500)


class TestGuard(unittest.TestCase):
    def guard(self, x=8.0):
        return careful.Guard(SPEEDS, x)

    def test_it_slows_down_and_stays_there(self):
        guard = self.guard()
        said = [guard.judge(score, levels) for score, levels in (
            (10, [98]), (90, [98]), (20, [98]), (22, [98]), (25, [98, 98, 20]), (30, [98]), (200, [98]))]
        self.assertEqual(said, [None, "the error score reached 90, so it goes on at 6x", None, None,
                                "the Mac could not keep up, so it goes on at 4x", None,
                                "the error score reached 200, and 4x is as slow as it should go"])
        self.assertEqual((guard.x, guard.kbps), (4.0, 5540))

    def test_what_counts_as_trouble(self):
        for scores, levels, slower in (((71,), [98], True), ((69,), [98], False), ((14, 31), [98], True),
                                       ((16, 31), [98], False), ((5, 29), [98], False), ((5,), [29], True),
                                       ((5,), [98] * 9 + [0], False), ((5,), [98] * 7 + [0] * 2, True),
                                       ((None,), [29], True), ((None,), [], False)):
            guard = self.guard()
            for score in scores:
                guard.judge(score, levels)
            with self.subTest(scores=scores, levels=levels):
                self.assertEqual(guard.x < 8, slower)

    def test_the_slowest_speed(self):
        guard = self.guard(3.0)
        self.assertEqual(guard.judge(200), "the error score reached 200, and 3x is as slow as it should go")
        self.assertEqual(guard.x, 3.0)

    def test_it_never_goes_faster_than_was_asked_for(self):
        guard = self.guard(4.0)
        for _ in range(5):
            self.assertIsNone(guard.judge(1))
        self.assertEqual(guard.x, 4.0)

    def test_where_it_stops(self):
        leg = careful.LEG
        self.assertEqual(careful.stops_for(leg), [])
        self.assertEqual(careful.stops_for(leg + leg // 4), [])
        self.assertEqual(careful.stops_for(leg + leg // 4 + 16), [leg])
        self.assertEqual(len(careful.stops_for(2295104)), 11)


class Small(WithDisc):
    """Test burns and careful burns that fit on a small disc."""

    def setUp(self):
        super().setUp()
        for module, values in ((forge, {"SHORTEST": 512, "SAMPLE": 512, "CLEAR": 64, "IN_PLACE": 1024}),
                               (careful, {"LEG": 256, "SAMPLE": 128, "CLEAR": 32})):
            patcher = mock.patch.multiple(module, **values)
            patcher.start()
            self.addCleanup(patcher.stop)

    def put_in(self, kind, **env):
        super().put_in(kind, **{"FAKE_LASER": "speed", "PITTOOLS_RESULTS": self.folder, **env})

    def events(self, *args):
        code, out, _err = self.cli(*args, "--events")
        return code, [json.loads(line) for line in out.splitlines()]

    def tune(self, *args):
        return self.cli("tune", "--yes", "--untested", *args)


class TestTestBurns(Small):
    def put_in(self, kind, **env):
        super().put_in(kind, **{"FAKE_BLOCKS": 65536, **env})

    def new_disc(self):
        for path in glob.glob(self.disc + "*"):
            os.remove(path)

    def test_every_kind_of_dvd(self):
        for kind in ("dvd+r", "dvd-r", "dvd", "dvd+rw", "dvd+rdl"):
            self.new_disc()
            self.put_in(kind, **({"FAKE_BUSY": 7} if kind == "dvd-r" else {}))      # slow, so only once
            with self.subTest(kind):
                code, out, err = self.tune()
                self.assertEqual((code, err), (0, ""))
                self.assertIn("Burns best at 4x. 6x leaves 2", out)
                record = self.result("tune")
                self.assertEqual(record["learned"]["best"], {"x": 4.0, "switches": [], "name": "4x"})
                self.assertEqual((len(record["stripes"]), record["stopped"], record["notes"]), (36, None, []))
                # A disc that cannot be used again is closed, so that any drive can read it
                self.assertEqual(os.path.exists(self.disc + ".open"), kind == "dvd")

    def test_an_error_score_goes_with_the_right_stripe(self):
        self.put_in("dvd-r")                    # which leaves gaps, so that nothing is where it was planned
        self.tune()
        record = self.result("tune")
        with open(self.disc + ".how", "rb") as f:
            how = f.read()
        last, end = record["stripes"][-1], record["stripes"][-2]
        self.assertGreater(last["start"], end["start"] + end["sectors"])
        for stripe in record["stripes"]:
            burned_at = set(how[stripe["start"] // 16:(stripe["start"] + stripe["sectors"]) // 16])
            self.assertEqual(burned_at, {record["ways"][stripe["way"]]["x"]})

    def test_switches(self):
        self.put_in("dvd+r", FAKE_LASER="a")
        code, out, _err = self.tune("--try-switches", "--speeds", "6,4")
        self.assertEqual(code, 0)
        self.assertRegex(out, r"Switch A on: [45]\d% fewer errors\.")
        self.assertIn("Switch B on: no clear difference", out)
        self.assertRegex(out, r"Burns best (at 4x, )?with switch A on\.")
        self.assertEqual(self.result("tune")["learned"]["best"]["switches"], ["a"])

    def test_a_drive_that_will_not_switch_part_way(self):
        self.put_in("dvd+r", FAKE_DRIVE="stubborn")
        code, out, _err = self.tune("--try-switches")
        self.assertEqual(code, 0)
        self.assertIn("The drive will not change its switches part-way", out)
        record = self.result("tune")
        self.assertEqual(len(record["notes"]), 1)
        self.assertEqual({w["name"] for w in record["learned"]["ways"]}, {"6x", "4x", "2x"})

    def test_a_drive_without_switches(self):
        self.put_in("dvd+r", FAKE_MAKER="plextor")
        code, out, _err = self.tune("--try-switches")
        self.assertEqual(code, 0)
        self.assertIn("no burn switches, so only speeds are compared", out)

    def test_a_drive_that_wants_the_disc_closed(self):
        self.put_in("dvd+r", FAKE_DRIVE="closed")
        code, out, _err = self.tune()
        self.assertEqual(code, 0)
        self.assertIn("wants the disc closed", out)
        self.assertIn("Burns best at 4x", out)

    def test_a_burn_that_breaks_down(self):
        self.put_in("dvd+r", FAKE_DRIVE="breaks", FAKE_BLOCKS=65536 * 2)
        self.assertEqual(self.tune()[0], 0)
        record = self.result("tune")
        self.assertIsNotNone(record["failed"])
        self.assertIn("broke down at", record["notes"][0])
        self.assertIn(f"{record['ways'][record['failed']]['name']} broke down", record["verdict"]["reason"])

    def test_a_dvd_rw_is_erased_in_full_if_it_has_to_be(self):
        self.put_in("dvd", FAKE_DRIVE="quick")
        code, out, _err = self.tune()
        self.assertEqual(code, 0)
        self.assertIn("Erasing all of the disc first", out)
        code, _out, err = self.tune()
        self.assertEqual((code, err), (1, "error: this DVD-RW already has something on it, so nothing was burned. "
                                          "Add --erase to replace that\n"))
        self.assertEqual(self.tune("--erase")[0], 0)

    def test_what_it_refuses(self):
        for kind, args, why in (("cd", ("--untested",), "test burns are for DVD-R, DVD-RW, DVD+R and DVD+RW"),
                                ("bd", ("--untested",), "test burns are for"),
                                ("dvd+r", (), "Scan any DVD with something on it first")):
            self.put_in(kind)
            with self.subTest(kind):
                code, _out, err = self.cli("tune", "--yes", *args)
                self.assertEqual(code, 1)
                self.assertIn(why, err)
                self.assertFalse(os.path.exists(self.disc))
        self.assertIn("uses up a disc", self.cli("tune")[2])
        self.put_in("dvd+r", PITTOOLS_RESULTS=self.image)       # which is not a folder
        self.assertIn("could not be saved", self.tune()[2])
        self.assertFalse(os.path.exists(self.disc))

    def test_a_scan_shows_that_a_drive_counts_errors(self):
        self.use(FAKE_DISC="dvd+r")
        self.assertEqual(self.saving("quality", "--mb", "8")[0], 0)
        self.put_in("dvd+r")
        self.assertEqual(self.cli("tune", "--yes")[0], 0)

    def test_a_drive_that_turns_out_not_to_count_errors(self):
        self.put_in("dvd+r", FAKE_DRIVE="plain")
        code, _out, err = self.tune()
        self.assertEqual(code, 1)
        self.assertIn("this drive does not report error counts, so there is no way to tell which burn is better", err)

    def test_stopping(self):
        """While it burns there is nothing to learn. After that, there is what has been counted."""
        self.put_in("dvd+rw")
        write, calls = writer.Writer.write, []

        def interrupted(*args, **kw):
            calls.append(1)
            if len(calls) == 5:
                raise KeyboardInterrupt
            return write(*args, **kw)
        with mock.patch.object(writer.Writer, "write", interrupted):
            code, _out, err = self.tune()
        self.assertEqual(code, 1)
        self.assertIn("the test was stopped before there was enough to learn anything from it", err)
        self.assertEqual(self.paths("tune.json"), [])

        count, counted = forge.Counter.count, []

        def stopped(*args):
            counted.append(1)
            if len(counted) == 13:
                raise KeyboardInterrupt
            return count(*args)
        with mock.patch.object(forge.Counter, "count", stopped):
            self.assertEqual(self.tune("--erase")[0], 0)
        record = self.result("tune")
        self.assertEqual((record["stopped"], len(record["stripes"])), ("stopped before the end", 12))
        places = [s["at"] for s in record["stripes"]]
        self.assertTrue(min(places) < 0.15 and max(places) > 0.7, "those did not cover the disc")

    def test_what_is_known_afterwards(self):
        self.put_in("dvd+r")
        self.tune()
        self.assertNotIn("together", self.result("tune"))
        self.new_disc()
        self.tune()
        self.assertEqual(self.result("tune")["together"]["tests"], 2)
        out = self.cli("learned")[1]
        self.assertIn("DVD+R FAKEDISC-R01-001 in ASUS SDRW-08D2S-U FAKE\n  Burns best at 4x.", out)
        self.assertIn("From 2 test burns", out)
        kinds = json.loads(self.cli("learned", "--json")[1])
        self.assertEqual([(k["disc"], k["best"]["x"], k["tests"]) for k in kinds], [("DVD+R", 4.0, 2)])
        self.new_disc()
        self.assertIn("Test burns of this kind of disc: Burns best at 4x", self.cli("info")[1])
        told = self.events("info", "--shared")[1][-1]
        self.assertEqual(told["known"]["best"]["x"], 4.0)
        self.assertEqual([s["key"] for s in told["info"]["switches"]], ["smartburn-off", "a", "b", "c"])
        self.assertEqual([x for x, _minutes in told["test_burn"]["speeds"]], [6, 4, 2])
        self.assertIn("Nothing yet", self.cli("learned", "--dir", HERE)[1])
        with mock.patch.dict(os.environ, FAKE_DISC="dvd-r"):            # another kind of disc
            self.assertIsNone(self.events("info", "--shared")[1][-1]["known"])

    def test_events_and_pages(self):
        self.put_in("dvd+r")
        _code, events = self.events("tune", "--yes", "--untested")
        names = [e["event"] for e in events]
        self.assertEqual([names.count(name) for name in ("start", "stripe", "counted", "done")], [1, 36, 36, 1])
        start = next(e for e in events if e["event"] == "start")
        self.assertEqual(len(start["plan"]), 36)
        shares = [e["share"] for e in events if e["event"] == "progress"]
        self.assertEqual((shares, shares[-1]), (sorted(shares), 1))
        page = self.saved(".html")
        for text in ("<h1>Burns best at 4x</h1>", "Error score", "How each came out", "A full disc takes"):
            self.assertIn(text, page)
        path = self.paths(".json")[-1]
        os.remove(path.replace(".json", ".html"))
        self.assertEqual(self.cli("report", path)[0], 0)
        self.assertEqual(self.saved(".html"), page)
        self.assertIn("Burns best at 4x", self.cli("show", path)[1])
        shown = self.events("show", path)[1]
        self.assertEqual(sorted(shown[0]["plan"]), start["plan"])


class TestBestSpeed(Small):
    SIZE = 1_000_000

    def know(self, x, keys=()):
        record = {"test": "tune", "date": "2026-12-23T12:00:00", "drive": "ASUS SDRW-08D2S-U FAKE",
                  "disc": {"type": "DVD+R", "manufacturer_code": "FAKEDISC-R01-001"},
                  **made_up([forge.Way(8.0, 11080), forge.Way(6.0, 8310), forge.Way(4.0, 5540),
                             *([forge.Way(6.0, 8310, switches.named(keys))] if keys else [])],
                            lambda way, at: -1.0 if way.switches else 0 if way.x == x else 0.8, noise=0.05)}
        with open(os.path.join(self.folder, "pittools-tune-20261223-120000.json"), "w", encoding="utf-8") as f:
            json.dump(record, f)

    def how(self):
        with open(self.disc + ".how", "rb") as f:
            return set(f.read())

    def test_the_best_known_speed(self):
        self.put_in("dvd+r")
        self.know(4.0)
        code, out, _err = self.burn("--speed", "best", "--after", "none")
        self.assertEqual(code, 0)
        self.assertIn("at up to 4x", out)
        self.assertEqual(self.how(), {4})

    def test_the_best_known_switch(self):
        self.put_in("dvd+r")
        self.know(4.0, ["a"])
        self.assertEqual(self.burn("--speed", "best", "--after", "none")[0], 0)
        self.assertEqual(self.how(), {4 | 16})
        self.assertEqual(self.result("burn")["settings"], ["switch A on"])

    def test_nothing_known(self):
        self.put_in("dvd+r")
        code, out, _err = self.burn("--speed", "best", "--after", "none")
        self.assertEqual(code, 0)
        self.assertIn("no test burn of this kind of disc", out)
        self.assertEqual(self.how(), {6})

    def test_damaged_results_are_passed_over(self):
        for n, text in enumerate(("", "[]", '{"test": "tune"}', '{"test": "tune", "stripes": [{"score": 1}]}')):
            with open(os.path.join(self.folder, f"pittools-tune-20261223-12000{n}.json"), "w", encoding="utf-8") as f:
                f.write(text)
        self.assertEqual(learn.all_tests(self.folder), {})

    def test_switches_by_hand(self):
        for kind in ("dvd+r", "dvd", "cd"):
            with contextlib.suppress(FileNotFoundError):
                os.remove(self.disc)
            self.put_in(kind)
            with self.subTest(kind):
                code, out, err = self.burn("--switches", "a,smartburn-off", "--compare", "--after", "none")
                self.assertEqual((code, err), (0, ""))
                self.assertIn("Identical", out)
                self.assertEqual({h & 16 for h in self.how()}, {16})
                self.assertEqual(self.result("burn")["settings"], ["SmartBurn off and switch A on"])
        with connect() as session:
            self.assertEqual(switches.Switches(session).now, 0)

    def test_switches_that_are_not_there(self):
        self.put_in("dvd+r", FAKE_MAKER="plextor")
        code, _out, err = self.burn("--switches", "a")
        self.assertEqual((code, err), (1, "error: this drive has no burn switches\n"))
        self.assertFalse(os.path.exists(self.disc))
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(None):
            self.burn("--switches", "z")


class TestCarefulBurns(Small):
    SIZE = 12_000_000

    def test_it_slows_down(self):
        self.put_in("dvd+r")
        code, out, err = self.burn("--careful", "--compare", "--after", "none")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Identical", out)
        record = self.result("burn")
        self.assertEqual(self.on_disc().rstrip(b"\0"), self.content.rstrip(b"\0"))
        checks = record["careful"]["checks"]
        self.assertEqual([c["until"] for c in checks], list(range(256, 5633, 256)))
        self.assertEqual((checks[0]["x"], checks[-1]["x"]), (6.0, 4.0))
        self.assertIn("so it goes on at 4x", record["careful"]["notes"][0])
        self.assertRegex(record["summary"], r"It checked itself 22 times on the way and slowed down to 4x\. Its error "
                                            r"score was \d+ to \d+, and 100 is about the limit\.")
        with open(self.disc + ".how", "rb") as f:
            how = f.read()
        self.assertEqual((how[0], how[-1]), (6, 4))
        page = self.saved_page("burn")
        self.assertIn("Checked on the way", page)
        self.assertIn("so it goes on at 4x", page)

    def saved_page(self, test):
        with open(next(p for p in reversed(self.paths(".html")) if f"-{test}-" in p), encoding="utf-8") as f:
            return f.read()

    def test_every_maker_of_drives(self):
        """What some need to count errors has to be switched off again before more is written."""
        for kind in ("dvd+r", "dvd+rw"):
            usual = None
            for maker in ("", "plextor", "benq", "nec", "asus"):
                with contextlib.suppress(FileNotFoundError):
                    os.remove(self.disc)
                self.put_in(kind, FAKE_MAKER=maker)
                with self.subTest(maker=maker, kind=kind):
                    code, out, err = self.burn("--careful", "--compare", "--after", "none")
                    self.assertEqual((code, err), (0, ""))
                    self.assertIn("Identical", out)
                    scores = [round(c["score"]) for c in self.result("burn")["careful"]["checks"]]
                    self.assertEqual(len(scores), 22)
                    usual = usual or scores
                    for score, expected in zip(scores, usual):
                        self.assertAlmostEqual(score, expected, delta=6)

    def test_a_drive_that_cannot_check_an_open_disc(self):
        self.put_in("dvd+r", FAKE_DRIVE="closed")
        code, out, _err = self.burn("--careful", "--compare", "--after", "none")
        self.assertEqual(code, 0)
        self.assertIn("Identical", out)
        record = self.result("burn")
        self.assertEqual(len(record["careful"]["notes"]), 1)
        self.assertIn("The burn could not check itself", record["summary"])

    def test_a_gap_means_that_the_disc_is_lost(self):
        self.put_in("dvd+r", FAKE_DRIVE="gaps")
        code, _out, _err = self.burn("--careful")
        self.assertEqual(code, 2)
        self.assertIn("left a gap at sector 256", self.result("burn")["stopped"])

    def test_discs_that_are_burned_in_one_go(self):
        for kind in ("dvd-r", "dvd", "cd"):
            self.put_in(kind)
            with self.subTest(kind):
                code, _out, err = self.burn("--careful")
                self.assertEqual(code, 1)
                self.assertIn("is burned in one go, so it cannot be checked on the way", err)
                self.assertFalse(os.path.exists(self.disc))

    def test_stopping_during_a_check(self):
        self.put_in("dvd+rw")
        with mock.patch.object(forge.Counter, "count", side_effect=KeyboardInterrupt):
            code, _out, _err = self.burn("--careful")
        self.assertEqual(code, 2)
        self.assertEqual(self.result("burn")["stopped"], "stopped before the end")


class TestCommands(unittest.TestCase):
    def test_bytes(self):
        cdb, data = mmc.write_parameters(in_steps=True)         # what a real drive has burned a DVD-RW with
        self.assertEqual(cdb.hex(), "55100000000000003c00")
        self.assertEqual(data.hex(), "00" * 8 + "053260e508" "10" + "00" * 7 + "10" + "00" + "96" + "00" * 36)
        self.assertEqual(mmc.mode_sense(0x30).hex(), "5a08300000000000fc00")
        self.assertEqual(mmc.mode_sense(0x30, True).hex(), "5a08700000000000fc00")

    def test_replies(self):
        self.assertEqual(mmc.parse_mode_page(bytes(8) + b"\x30\x02\x2e\x04" + bytes(9)), (0x30, b"\x2e\x04"))
        self.assertEqual(mmc.parse_mode_page(bytes(7) + b"\x08" + bytes(8) + b"\xb0\x01\x2e"), (0x30, b"\x2e"))
        for reply in (bytes(4), bytes(7) + b"\x08\0\0\0", bytes(8) + b"\x30\x09ab"):
            with self.assertRaises(ValueError):
                mmc.parse_mode_page(reply)


if __name__ == "__main__":
    unittest.main()
