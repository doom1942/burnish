# Burnish tests: test burns, the drive's burn switches, and burns that check themselves.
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
from types import MappingProxyType
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_burning import WithDisc  # noqa: E402
from test_burnish import connect  # noqa: E402

from burnish import (  # noqa: E402
    burn,
    careful,
    drive,
    forge,
    info,
    learn,
    mmc,
    scan,
    slower,
    strategies,
    switches,
    trials,
    warmth,
    writer,
)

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

        def execute(self, _cdb, alloc=0):
            return drive.Reply(0, b"", b"\x05\x80\x00\x32\x1f\0\0\0ASUS    SDRW-08D2S-U    BA01"[:alloc])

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
    return {"end": 2295104, "stripes": stripes, "disc": {"profile": 0x1B},
            "ways": [{"x": w.x, "kbps": w.kbps, "switches": switches.keys(w.switches)} for w in ways]}


def with_switches(effect, noise=learn.STEADY, seed=1, available=0x2E, more=()):
    """The burns that try the switches of a drive. effect(keys) is what those that are on do to the errors, as a natural
    logarithm, and `noise` is how much two burns differ that should be the same."""
    rng = random.Random(seed)
    spots, burns = [rng.gauss(0, 0.2) for _ in range(12)], []       # they are always in the same places
    for bits in [*trials.order(available), *more]:
        level = math.log(300) + effect(set(switches.keys(bits))) + rng.gauss(0, noise)
        scores = [math.exp(level + spot + rng.gauss(0, 0.1)) for spot in spots]
        burns.append({"switches": switches.keys(bits),
                      "places": [{"at": (n + 0.5) / 12, "score": score} for n, score in enumerate(scores)]})
    return {"x": 6.0, "sectors": 358400, "burns": burns}


class TestTrials(unittest.TestCase):
    """What the burns with the switches of a drive on say about each of them."""
    DISC = MappingProxyType({"room": 2295104, "profile": 0x14})

    def on(self, effect, discs=100, **kw):
        """What is on afterwards, for so many drives."""
        return [tuple(switches.keys(trials.found(with_switches(effect, seed=seed, **kw), self.DISC)[1]))
                for seed in range(discs)]

    def test_the_order_is_fair(self):
        self.assertEqual(trials.order(0), [])
        for available, count in ((0x20, 4), (0x22, 4), (0x26, 8), (0x2E, 8)):
            with self.subTest(available):
                order, single = trials.order(available), switches.single(available)
                self.assertEqual((order[0], len(order)), (0, count))
                for bit in single:
                    on = [n for n, bits in enumerate(order) if bits & bit]
                    self.assertEqual(len(on), count / 2)
                    # Neither mostly early nor mostly late, and as often with any other one as without it
                    if count == 8:
                        self.assertLess(abs(sum(on) / 4 - 3.5), 0.6)
                    for other in single:
                        both = sum(bool(order[n] & other) for n in on)
                        self.assertEqual(both, count / 2 if other == bit else count / 4)

    def test_a_switch_that_helps(self):
        found = self.on(lambda keys: math.log(0.78) if "smartburn-off" in keys else 0)
        self.assertGreater(found.count(("smartburn-off",)), 85)
        effects, on = trials.found(with_switches(lambda keys: math.log(0.6) if "b" in keys else 0), self.DISC)
        self.assertEqual([e["keys"] for e in effects], [["b"], ["smartburn-off"], ["a"], ["c"]])
        self.assertRegex(effects[0]["text"], r"^Switch B on: [34]\d% fewer errors\.$")
        self.assertRegex(trials.in_words(effects, on), r"^These discs come out better with switch B on: [34]\d% fewer")

    def test_nothing_is_made_up(self):
        self.assertGreater(self.on(lambda keys: 0).count(()), 90)
        worse = lambda keys: math.log(1.6) if "c" in keys else 0          # noqa: E731
        self.assertGreater(self.on(worse).count(()), 90)
        for effect, said in ((worse, "and switch C on makes them worse"), (lambda keys: 0, "so they stay as they are")):
            self.assertIn(said, trials.in_words(*trials.found(with_switches(effect), self.DISC)))

    def test_two_that_only_help_together(self):
        both = lambda keys: math.log(0.6) if {"smartburn-off", "b"} <= keys else 0          # noqa: E731
        right, at_first = 0, 0
        for seed in range(60):
            more = []
            for n in range(trials.SURE + 1):
                tried = with_switches(both, seed=seed, more=more)
                on = switches.keys(trials.found(tried, self.DISC)[1])
                at_first += n == 0 and on == ["smartburn-off", "b"]
                more += trials.to_make_sure(tried, self.DISC)
            right += on == ["smartburn-off", "b"]
        # If it goes by one of them at first, another burn with just that shows the difference
        self.assertGreater(right, at_first)
        self.assertGreater(right, 45)

    def test_making_sure(self):
        off = switches.named(["smartburn-off"])
        helps = lambda keys: math.log(0.6) if "smartburn-off" in keys else 0          # noqa: E731
        self.assertEqual(trials.to_make_sure(with_switches(helps), self.DISC), [off])
        self.assertEqual(trials.to_make_sure(with_switches(helps, more=[off]), self.DISC), [])
        self.assertEqual(trials.to_make_sure(with_switches(lambda keys: 0), self.DISC), [])

    def test_together_with_a_test_burn(self):
        """The rest of the test has the switch on that helped. How many errors these burns had is no news about the disc
        or about the speeds, because they were all at its start and at the same speed."""
        def effect(keys):
            return math.log(0.7) if "smartburn-off" in keys else 0
        always = switches.named(["smartburn-off"])
        ways = forge.ways_to_try(SPEEDS[1:3], 0, always)
        self.assertEqual([way.name for way in ways], ["6x with SmartBurn off", "4x with SmartBurn off"])
        rings = made_up(ways, lambda way, at: 0.5 if way.x == 6 else 0, noise=0.1)
        alone, found = (learn.work_out([{**rings, **more}]) for more in ({}, {"trials": with_switches(effect)}))
        self.assertEqual(found["best"]["name"], "4x with SmartBurn off")
        self.assertRegex(found["verdict"]["title"], r"^Burns best at 4x, with SmartBurn off$")
        self.assertRegex(found["verdict"]["reason"], r"With SmartBurn off, there are [23]\d% fewer errors\.")
        self.assertEqual([way["name"] for way in found["ways"]], [way["name"] for way in alone["ways"]])
        for way, same in zip(found["ways"], alone["ways"]):
            self.assertAlmostEqual(way["score"] / same["score"], 1, delta=0.05)
        # and if it was stopped before the rest of it
        early = learn.work_out([{**rings, "stripes": [], "trials": with_switches(effect)}])
        self.assertEqual(early["best"]["name"], "6x with SmartBurn off")
        self.assertIsNone(learn.work_out([{**rings, "stripes": []}]))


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

    def test_a_recipe(self):
        """8x is best on the inner half of the disc, and 6x on the outer half."""
        def effect(way, at):
            return {8: 2.4 * max(0, at - 0.5), 6: 0.2, 4: 0.4, 3: 0.6}[way.x]
        found = [learn.work_out([made_up(self.ways, effect, noise=0.1, seed=seed)]) for seed in range(60)]
        recipes = [f["best"]["recipe"] for f in found if "recipe" in f["best"]]
        self.assertGreater(len(recipes), 40)
        for recipe in recipes:
            self.assertEqual((recipe[0], len(recipe)), ([0.0, 8.0], 2))
            self.assertTrue(0.3 < recipe[1][0] < 0.75, recipe)
        good = next(f for f in found if "recipe" in f["best"])
        self.assertRegex(good["best"]["name"], r"^8x, then [64]x$")
        self.assertRegex(good["verdict"]["title"], r"^Burns best at 8x, then [64]x$")
        self.assertRegex(good["verdict"]["reason"],
                         r"^8x up to 2\.\d\d GB and [64]x after that leaves \d+% fewer errors than [64]x all along\.")

    def test_a_disc_that_cannot_follow_a_recipe_gets_none(self):
        test = made_up(self.ways, lambda way, at: {8: 2.4 * max(0, at - 0.5), 6: 0.2}.get(way.x, 0.5), noise=0.05)
        self.assertIn("recipe", learn.work_out([test])["best"])
        test["disc"]["profile"] = 0x11
        self.assertNotIn("recipe", learn.work_out([test])["best"])

    def test_there_is_no_recipe_out_of_nothing(self):
        for effect in (lambda way, at: 0, lambda way, at: {8: 0.3, 4: 0.2, 3: 0.4}.get(way.x, 0)):
            found = [learn.work_out([made_up(self.ways, effect, seed=seed)]) for seed in range(150)]
            self.assertLess(sum("recipe" in f["best"] for f in found), 10)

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
        self.assertRegex(bad["switches"][0]["text"], r"^Switch B on: [23]\.\d times the errors\.$")

    def test_switches_that_were_always_on_together(self):
        """Nobody can tell which of the two it was, so they count as one."""
        def disc(seed, *keys):
            return {**made_up([forge.Way(6.0, 8310, switches.named(keys))], lambda way, at: -0.7 if keys else 0,
                              noise=0.05, seed=seed), "test": "burn"}
        found = learn.work_out([disc(n, *(("smartburn-off", "b") if n % 2 else ())) for n in range(12)])
        self.assertEqual(found["best"]["name"], "6x with SmartBurn off and switch B on")
        self.assertEqual([(s["keys"], s["sure"]) for s in found["switches"]], [(["smartburn-off", "b"], True)])
        self.assertRegex(found["switches"][0]["text"], r"^SmartBurn off and switch B on: \d\d% fewer errors\.$")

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
        self.assertEqual([learn.percent(r) for r in (0.8, 1.0, 1.5, 2.04)],
                         ["20% fewer errors", "0% more errors", "50% more errors", "2.0 times the errors"])
        self.assertEqual([learn.listed(items) for items in (["a"], ["a", "b"], ["a", "b", "c"])],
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
    def guard(self, *speeds):
        """One for a burn at this speed, or at more of them in turn, 1,000 sectors each."""
        kbps = dict(SPEEDS)
        return careful.Guard(SPEEDS, [(1000 * n, kbps[x], x) for n, x in enumerate(speeds or (8.0,))])

    def say(self, guard, score, levels=()):
        """What it says about a stretch. It then goes on as fast as it may."""
        said = guard.judge(score, levels)
        guard.x = guard.at(0)[0]
        return said

    def test_it_slows_down_and_stays_there(self):
        guard = self.guard()
        said = [self.say(guard, score, levels) for score, levels in (
            (10, [98]), (90, [98]), (20, [98]), (22, [98]), (25, [98, 98, 20]), (30, [98]), (200, [98]))]
        self.assertEqual(said, [None, "the error score reached 90, so it goes on at 6x", None, None,
                                "the Mac could not keep up, so it goes on at 4x", None,
                                "the error score reached 200, and 4x is as slow as it should go"])
        self.assertEqual(guard.at(0), (4.0, 5540))

    def test_what_counts_as_trouble(self):
        for scores, levels, slows in (((71,), [98], True), ((69,), [98], False), ((14, 31), [98], True),
                                      ((16, 31), [98], False), ((5, 29), [98], False), ((5,), [29], True),
                                      ((5,), [98] * 9 + [0], False), ((5,), [98] * 7 + [0] * 2, True),
                                      ((None,), [29], True), ((None,), [], False)):
            guard = self.guard()
            for score in scores:
                self.say(guard, score, levels)
            with self.subTest(scores=scores, levels=levels):
                self.assertEqual(guard.x < 8, slows)

    def test_the_slowest_speed(self):
        guard = self.guard(3.0)
        self.assertEqual(guard.judge(200), "the error score reached 200, and 3x is as slow as it should go")
        self.assertEqual(guard.x, 3.0)

    def test_it_never_goes_faster_than_was_asked_for(self):
        guard = self.guard(4.0)
        for _ in range(5):
            self.assertIsNone(self.say(guard, 1))
        self.assertEqual(guard.x, 4.0)

    def test_with_a_recipe(self):
        """Slowing down only puts a limit on the speed of the parts that come later."""
        guard = self.guard(6.0, 8.0, 3.0)
        self.assertEqual([guard.at(s)[0] for s in (0, 999, 1000, 1999, 2000, 9999)], [6, 6, 8, 8, 3, 3])
        guard.x = 8.0
        self.assertEqual(guard.judge(90), "the error score reached 90, so it goes on at no more than 6x")
        self.assertEqual([guard.at(s) for s in (1500, 2000)], [(6.0, 8310), (3.0, 4155)])
        guard.x = 6.0
        self.assertIn("no more than 4x", guard.judge(90))
        guard.x = 3.0
        self.assertIn("3x is as slow as it should go", guard.judge(90))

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
                               (careful, {"LEG": 256, "SAMPLE": 128, "CLEAR": 32}),
                               (burn, {"MB": 32, "SHORTEST": 128}),
                               (slower, {"ASKS": ()})):                 # test_slower.py is about that
            patcher = mock.patch.multiple(module, **values)
            patcher.start()
            self.addCleanup(patcher.stop)

    def put_in(self, kind, **env):
        super().put_in(kind, **{"FAKE_LASER": "speed", "BURNISH_RESULTS": self.folder, **env})

    def saved_page(self, test):
        with open(next(p for p in reversed(self.paths(".html")) if f"-{test}-" in p), encoding="utf-8") as f:
            return f.read()

    def know(self, x, keys=()):
        record = {**made_up([forge.Way(8.0, 11080), forge.Way(6.0, 8310), forge.Way(4.0, 5540),
                             *([forge.Way(6.0, 8310, switches.named(keys))] if keys else [])],
                            lambda way, at: -1.0 if way.switches else 0 if way.x == x else 0.8, noise=0.05),
                  "test": "tune", "date": "2026-12-23T12:00:00", "drive": "ASUS SDRW-08D2S-U FAKE",
                  "disc": {"type": "DVD+R", "profile": 0x1B, "manufacturer_code": "FAKEDISC-R01-001"}}
        with open(os.path.join(self.folder, "burnish-tune-20261223-120000.json"), "w", encoding="utf-8") as f:
            json.dump(record, f)

    def how(self):
        with open(self.disc + ".how", "rb") as f:
            return set(f.read())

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

    def test_switches_on_a_rewritable_disc(self):
        """That can be burned as often as it takes to try them all, and then once more with those that help."""
        for kind, erases, minutes in (("dvd", 9, 18), ("dvd+rw", 0, 10)):
            for end in ("", ".how"):
                with contextlib.suppress(FileNotFoundError):
                    os.remove(self.disc + end)
            self.put_in(kind, FAKE_LASER="speed,smart")
            with self.subTest(kind), mock.patch.object(trials, "SIZE", 2048), \
                    mock.patch.multiple(warmth, SAMPLE=128, PLACES=8):
                about = self.events("info")[1][-1]["test_burn"]
                self.assertEqual(about["try_minutes"], minutes, "8 short burns")
                code, events = self.events("tune", "--yes", "--untested", "--try-switches", "--speeds", "6,4")
                self.assertEqual(code, 0)
                self.assertEqual(sum(e["event"] == "trial" for e in events), 9)
                self.assertEqual(sum(e.get("stage") == "erase" for e in events), erases, "the last one is in full")
                record = self.result("tune")
                self.assertEqual(record["trials"]["on"], ["smartburn-off"])
                self.assertEqual(record["learned"]["best"]["name"], "4x with SmartBurn off")
                self.assertEqual({how & 128 for how in self.how() if how}, {128})      # some parts stay empty
                self.assertNotIn("signs", record)

    def test_a_drive_that_will_not_switch_part_way(self):
        self.put_in("dvd+r", FAKE_DRIVE="stubborn")
        code, out, _err = self.tune("--try-switches")
        self.assertEqual(code, 0)
        self.assertIn("The drive will not change its switches part-way", out)
        record = self.result("tune")
        self.assertEqual(len(record["notes"]), 1)
        self.assertEqual({w["name"] for w in record["learned"]["ways"]}, {"6x", "4x", "2x"})

    def test_a_drive_without_switches(self):
        self.put_in("dvd+r", FAKE_MAKER="benq")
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
        self.put_in("dvd+r", BURNISH_RESULTS=self.image)       # which is not a folder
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
        self.assertIn("Your own discs of this kind: Burns best at 4x", self.cli("info")[1])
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
        self.assertIn("Nothing is known yet about this kind of disc", out)
        self.assertEqual(self.how(), {6})

    def test_damaged_results_are_passed_over(self):
        for n, text in enumerate(("", "[]", '{"test": "tune"}', '{"test": "tune", "stripes": [{"score": 1}]}')):
            with open(os.path.join(self.folder, f"burnish-tune-20261223-12000{n}.json"), "w", encoding="utf-8") as f:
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

    def test_leaving_a_switch_off(self):
        """The best known way has it on, but somebody does not want it."""
        self.know(4, ["a"])
        self.put_in("dvd+r", FAKE_LASER="a")
        self.assertEqual(self.burn("--speed", "best", "--without", "a", "--after", "none")[0], 0)
        record = self.result("burn")
        self.assertEqual((record["settings"], record["speed"]["requested_x"]), ([], 4.0))

    def test_switches_that_are_not_there(self):
        self.put_in("dvd+r", FAKE_MAKER="benq")
        code, _out, err = self.burn("--switches", "a")
        self.assertEqual((code, err), (1, "error: this drive has no burn switches\n"))
        self.assertFalse(os.path.exists(self.disc))
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(None):
            self.burn("--switches", "z")


class TestRecipes(Small):
    SIZE = 12_000_000

    def follow(self, steps):
        """Have a test burn of this disc that came to this recipe: [(share of the disc, x)]."""
        self.know(4.0)
        patcher = mock.patch.object(learn, "_recipe", lambda *_args: {"parts": steps, "text": "The recipe."})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_recipe_is_followed(self):
        """On a disc that can pause, and with parts that are worth it."""
        self.put_in("dvd+r")
        self.follow([[0.0, 6.0], [0.3, 4.0], [0.305, 6.0], [0.9, 2.0]])
        code, out, err = self.burn("--speed", "best", "--compare", "--after", "none")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Identical", out)
        with open(self.disc + ".how", "rb") as f:
            how = f.read()
        turn = 8192 * 3 // 10 // 32 * 32
        self.assertIn("Burning 12 MB: 6x up to 5.0 MB, then 4x\n", out)
        self.assertEqual([how[at // 16] for at in (0, turn - 16, turn, len(how) * 16 - 16)], [6, 6, 4, 4])
        record = self.result("burn")
        self.assertEqual(record["speed"]["parts"], [[0, 6.0], [turn, 4.0]])
        self.assertRegex(record["speed"]["text"], r"^6x up to 5\.0 MB, then 4x asked for, measured ")
        self.assertIn("6x up to 5.0 MB, then 4x", self.saved_page("burn"))

    def test_a_test_burn_finds_one(self):
        """This drive burns the inner half best at 6x, and the outer half at 4x."""
        self.put_in("dvd+r", FAKE_LASER="turns", FAKE_BLOCKS=131072)
        patcher = mock.patch.object(learn, "keeps_speed", return_value=True)        # without FAKE_PACE it does not
        patcher.start()
        self.addCleanup(patcher.stop)
        code, out, _err = self.tune("--speeds", "6,4")
        self.assertEqual(code, 0)
        learned = self.result("tune")["learned"]
        self.assertEqual(learned["best"]["name"], "6x, then 4x")
        self.assertAlmostEqual(learned["best"]["recipe"][1][0], 0.5, delta=0.1)
        self.assertRegex(learned["recipe"], r"^6x up to 1[1-5]\d MB and 4x after that leaves \d+% fewer errors than 4x")
        for text in (out, self.saved_page("tune")):
            self.assertIn("Burns best at 6x, then 4x", text)
            self.assertIn(learned["recipe"], text)
        self.assertIn('<div class="recipe">', text)
        known = next(e for e in self.events("info", "--shared")[1] if e["event"] == "info")["known"]
        self.assertEqual((known["best"]["name"], known["from"]), ("6x, then 4x", "own"))

    def test_a_recipe_by_hand(self):
        self.put_in("dvd+rw")
        self.assertEqual(self.burn("--speed", "4,2@100,6@300", "--after", "none")[0], 0)
        self.assertEqual(self.result("burn")["speed"]["parts"], [[0, 4.0], [3040, 2.0]])      # no more than that fits
        os.remove(self.disc)
        self.put_in("dvd-r")
        self.assertIn("can only have one speed", self.burn("--speed", "4,6@500", "--after", "none")[2])
        with mock.patch.object(burn, "MB", 512):
            self.assertEqual(mmc.size_text(burn.speed("8,6@2300")[1][0]), "2.30 GB")
        for text in ("4,6@", "4@500", "4,6@500,8@400", "fast"):
            with self.subTest(text), self.assertRaises(ValueError):
                burn.speed(text)

    def test_with_checks_on_the_way(self):
        """The checks slow it down to 4x before the recipe would do that."""
        self.put_in("dvd+r")
        self.follow([[0.0, 6.0], [0.4, 4.0], [0.55, 2.0]])
        code, out, _err = self.burn("--speed", "best", "--careful", "--compare", "--after", "none")
        self.assertEqual(code, 0)
        self.assertIn("Identical", out)
        record = self.result("burn")
        self.assertIn("so it goes on at no more than 4x", record["careful"]["notes"][0])
        speeds = [c["x"] for c in record["careful"]["checks"]]
        self.assertEqual((speeds, {*speeds}), (sorted(speeds, reverse=True), {6.0, 4.0, 2.0}))


class TestWarmth(Small):
    SIZE = 1_000_000

    def setUp(self):
        super().setUp()
        patcher = mock.patch.multiple(warmth, SIZE=2048, SAMPLE=128, PLACES=8)
        patcher.start()
        self.addCleanup(patcher.stop)

    def warmth(self, *args):
        return self.cli("warmth", "--yes", "--untested", "--erase", "--rest", "0.01", "--minutes", "0.01", *args)

    def test_a_drive_that_burns_worse_when_it_is_cold(self):
        for kind in ("dvd", "dvd+rw"):
            self.put_in(kind, FAKE_LASER="cold")
            with self.subTest(kind):
                code, out, err = self.warmth()
                self.assertEqual((code, err), (0, ""))
                self.assertIn("Warming up helps. After 0.01 minutes of rest, this drive leaves ", out)
                record = self.result("warmth")
                self.assertEqual([b["after"] for b in record["burns"]], list(warmth.ORDER))
                self.assertEqual([len(b["places"]) for b in record["burns"]], [8] * 6)
                self.assertEqual(record["how"], "by following the groove of the blank disc" if kind == "dvd" else
                                 "by reading a disc")
                scores = record["learned"]["scores"]
                self.assertGreater(scores["rest"], 1.4 * scores["work"])
                self.assertAlmostEqual(scores["warm-up"] / scores["work"], 1, delta=0.05)
        page = self.saved(".html")
        for text in ("<h1>Warming up helps</h1>", "Right after other work", "Against a cold drive"):
            self.assertIn(text, page)
        path = self.paths(".json")[-1]
        os.remove(path.replace(".json", ".html"))
        self.assertEqual(self.cli("report", path)[0], 0)
        self.assertEqual(self.saved(".html"), page)
        self.assertIn("Warming up helps", self.cli("show", path)[1])
        self.assertEqual([e["event"] for e in self.events("show", path)[1]].count("burned"), 6)
        self.assertEqual(learn.warm_up("ASUS SDRW-08D2S-U FAKE")["minutes"], 0.01)
        self.assertIsNone(learn.warm_up("ASUS SDRW-08D2S-U A812"))
        # From then on, burning the best known way includes it, unless someone does not want that
        for args, warmed in ((("--speed", "best"), True), (("--speed", "best", "--no-warm-up"), False), ((), False)):
            self.assertEqual(self.burn("--erase", "--after", "none", *args)[0], 0)
            with self.subTest(args):
                self.assertEqual("warm_up" in self.result("burn"), warmed)

    def test_a_drive_that_does_not_care(self):
        self.put_in("dvd")
        code, out, _err = self.warmth()
        self.assertEqual(code, 0)
        self.assertIn("Warming up makes no difference. This drive burns as well after 0.01 minutes of rest", out)
        self.assertFalse(learn.warm_up("ASUS SDRW-08D2S-U FAKE")["helps"])

    def test_what_the_burns_say(self):
        """As they came out on a real drive: 567 when it was cold, and 319 to 384 after that."""
        def said(**scores):
            burns = [{"after": after.replace("_", "-"), "places": [{"score": score}]}
                     for after, those in scores.items() for score in those]
            return warmth.work_out(burns)["verdict"]["title"]
        self.assertEqual(said(rest=(567, 540), work=(343, 330), warm_up=(350, 384)), "Warming up helps")
        self.assertEqual(said(rest=(567, 540), work=(343, 330), warm_up=(560, 510)), "Warming up does not help")
        self.assertEqual(said(rest=(350, 384), work=(343, 330), warm_up=(319, 360)), "Warming up makes no difference")
        self.assertIsNone(warmth.work_out([{"after": "rest", "places": [{"score": 1}]}]))

    def test_what_it_refuses(self):
        for kind, why in (("dvd+r", "needs a DVD-RW or a DVD+RW"), ("cd", "needs a DVD-RW")):
            self.put_in(kind)
            self.assertIn(why, self.warmth()[2])
        self.put_in("dvd", FAKE_BLOCKS=1024)
        self.assertIn("not enough room", self.warmth()[2])
        self.assertIn("burns the disc 6 times", self.cli("warmth")[2])
        self.assertIn("at least 100 MB", self.warmth("--mb", "99")[2])
        self.put_in("dvd", FAKE_BLOCKS=100 * 512 - 16)
        self.assertIn("not enough room", self.warmth("--mb", "100")[2])

    def warm(self, kind, *args, **env):
        """Burn a disc after a very short warm-up. Returns how it warmed up."""
        self.put_in(kind, **env)
        code, out, err = self.burn("--warm-up-minutes", "0.005", "--after", "none", *args)
        self.assertEqual((code, err), (0, ""))
        return self.result("burn")["warm_up"]["how"], out

    def test_every_way_to_warm_up(self):
        for kind, maker, how in (("dvd+r", "", "by following the groove of the blank disc"),
                                 ("dvd-r", "plextor", "by following the groove of the blank disc"),
                                 ("dvd-r", "nec", "by simulating a burn"), ("cd", "nec", "by simulating a burn")):
            with contextlib.suppress(FileNotFoundError):
                os.remove(self.disc)
            with self.subTest(kind=kind, maker=maker):
                self.assertEqual(self.warm(kind, "--compare", FAKE_MAKER=maker)[0], how)
                self.assertIn("the drive was warmed up first", self.result("burn")["settings"])
        self.assertEqual(self.warm("dvd", "--erase")[0], "by reading a disc")       # with what was on it before

    def test_with_another_disc(self):
        """A drive that has nothing to do with a blank disc asks for another one, and then for this one."""
        for kind, name, fault in (("dvd+r", "DVD+R", "plain"), ("dvd-r", "DVD-R", "earnest")):
            with open(self.disc + ".2", "wb") as f:
                f.write(bytes(2048 * 4096))
            with contextlib.suppress(FileNotFoundError):
                os.remove(self.disc + ".3")
            with self.subTest(kind):
                how, out = self.warm(kind, FAKE_DRIVE=fault, FAKE_NEXT=1, FAKE_MAKER="nec")
                self.assertEqual(how, "by reading a disc")
                self.assertIn(f"no way to warm up with a blank {name} in it, so another one is needed", out)
                self.assertIn("Put in any disc with something on it, to warm the drive up. It starts by itself.", out)
                self.assertIn("Now put in the disc to burn. It starts by itself.", out)
                self.assertEqual([os.path.exists(self.disc + end) for end in ("", ".2", ".3")], [False, True, True])

    def test_it_is_not_in_vain(self):
        """If the image does not fit, it says so before it warms up."""
        self.put_in("dvd+r", FAKE_BLOCKS=256)
        code, out, err = self.burn("--warm-up", "--after", "none")
        self.assertEqual(code, 1)
        self.assertIn("has room for", err)
        self.assertNotIn("Warming", out)


class TestStrategies(Small):
    SIZE = 1_000_000

    def setUp(self):
        super().setUp()
        self.own = os.path.join(self.folder, "own")
        self.put_in("dvd+r", FAKE_MAKER="plextor", FAKE_OWN=self.own)

    def ask(self, *args):
        code, out, err = self.cli("strategies", *args)
        self.assertEqual((code, err), (0, ""))
        return out

    def test_the_list(self):
        listed = self.ask()
        self.assertIn("   1  on   DVD+R  RITEK   R04   16x, used 1 time\n", listed)
        self.assertIn("   2  on   DVD-R  TTG02         8x, used 2 times\n", listed)
        told = json.loads(self.ask("--json"))
        self.assertEqual((told["mode"], [s["code"] for s in told["strategies"]]), ("auto", ["RITEK   R04", "TTG02"]))
        for maker, modes in (("plextor", ["off", "auto"]), ("plextor760", ["off", "auto", "forced", "on"])):
            self.put_in("dvd+r", FAKE_MAKER=maker)
            event = next(e for e in self.events("strategies")[1] if e["event"] == "strategies")
            self.assertEqual((event["mode"], len(event["strategies"]), [name for name, _meaning in event["modes"]]),
                             ("auto", 2, modes))

    def test_changing_them(self):
        self.assertIn("Mode: off. The drive only uses those in its firmware", self.ask("--mode", "off"))
        self.assertIn("2  off", self.ask("--off", "2"))
        self.assertIn("2  on", self.ask("--on", "2"))
        self.assertNotIn("RITEK", self.ask("--delete", "1", "--yes"))
        self.assertIn("It has made none", self.ask("--delete", "2", "--yes"))
        self.assertIn("Mode: off", self.ask(), "the drive forgot it")
        self.assertIn("only knows off and auto", self.cli("strategies", "--mode", "forced")[2])
        self.assertIn("no strategy 7", self.cli("strategies", "--on", "7")[2])
        self.assertIn("only makes strategies by itself", self.cli("strategies", "--create", "quick", "--yes")[2])
        self.put_in("dvd+r", FAKE_MAKER="plextor760")
        self.assertIn("Mode: forced. The drive makes a new one for every disc", self.ask("--mode", "forced"))

    def test_making_one(self):
        self.put_in("dvd+r", FAKE_MAKER="plextor760", FAKE_OWN=self.own)
        for how in ("quick", "full"):
            out = self.ask("--create", how, "--yes")
            self.assertIn("Making a write strategy for DVD+R, FAKEDISC-R01-001", out)
            self.assertIn("a new strategy for this kind of disc", out)
        self.assertEqual(out.count("FAKEDISCR01"), 2)
        with connect() as session:
            disc = info.gather(session)["disc"]
            found = strategies.for_disc(strategies.Strategies(session).list(), disc)
            self.assertEqual([s["number"] for s in found], [3, 4])
        self.assertFalse(os.path.exists(self.disc), "something was burned")
        self.assertIn("Add --yes", self.cli("strategies", "--create", "quick")[2])
        self.put_in("dvd", FAKE_MAKER="plextor760")
        self.assertIn("with a DVD+R or a DVD-R", self.cli("strategies", "--create", "quick", "--yes")[2])
        self.put_in("dvd+r", FAKE_MAKER="plextor760")
        self.fill()
        self.assertIn("with a blank disc", self.cli("strategies", "--create", "quick", "--yes")[2])

    def test_other_drives_are_not_asked(self):
        for maker in ("", "benq", "nec"):
            self.put_in("dvd+r", FAKE_MAKER=maker)
            with self.subTest(maker):
                self.assertIn("only a Plextor", self.cli("strategies")[2])
        for name, known in (("DVDR   PX-716A", True), ("DVDR   PX-760A", True), ("DVDR   PX-712A", False),
                            ("DVDR   PX-891SA", False)):
            self.assertEqual(strategies.may_have_them("PLEXTOR", name), known)

    def test_burning_without_them(self):
        """A test burn can find out that the drive does better with the strategies in its firmware."""
        self.put_in("dvd+r", FAKE_MAKER="plextor", FAKE_OWN=self.own, FAKE_LASER="own", FAKE_BLOCKS=65536)
        self.assertEqual(self.cli("tune", "--yes", "--untested", "--try-switches", "--speeds", "4")[0], 0)
        self.assertEqual(self.result("tune")["learned"]["best"]["switches"], ["own-strategies-off"])
        told = self.events("info", "--shared")[1][-1]["info"]["switches"]
        self.assertEqual([(s["key"], s["on"]) for s in told], [("own-strategies-off", False)])
        for file in (self.disc, self.disc + ".how"):
            os.remove(file)
        self.assertEqual(self.burn("--speed", "best", "--after", "none")[0], 0)
        self.assertEqual({how & 64 for how in self.how()}, {64})
        self.assertEqual(self.result("burn")["settings"], ["its own strategies off"])
        self.assertIn("Mode: auto", self.ask(), "it was not put back")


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
