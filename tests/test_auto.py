# Burnish tests: Auto, which burns every disc a little better than the last one.
#
# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
import contextlib
import html
import json
import math
import os
import random
import sys
import threading
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_burnish import connect  # noqa: E402
from test_forge import Small  # noqa: E402

from burnish import (  # noqa: E402
    ahead,
    auto,
    crowd,
    forge,
    learn,
    mmc,
    pitauto,
    pitforge,
    rank,
    scan,
    shared,
    signs,
    switches,
    trials,
    warmth,
    writer,
)
from burnish.drive import DriveError  # noqa: E402

ROOM = 2295104
FAKE = "ASUS SDRW-08D2S-U FAKE"


class TestReadAhead(unittest.TestCase):
    def test_everything_comes_out_in_order(self):
        data = random.Random(3).randbytes(3000 * 2048)
        asked = []

        def source(sector, count):
            asked.append((sector, count))
            return data[sector * 2048:(sector + count) * 2048]
        for sizes in ((32,), (1, 700, 3, 48), (3000,)):
            asked.clear()
            with contextlib.closing(ahead.ReadAhead(source, 3000, most=2)) as reader:
                reader.fill()
                out, sector, n = [], 0, 0
                while sector < 3000:
                    count = min(sizes[n % len(sizes)], 3000 - sector)
                    out.append(reader(sector, count))
                    self.assertEqual(len(out[-1]), count * 2048)
                    sector, n = sector + count, n + 1
            self.assertEqual(b"".join(out), data)
            self.assertEqual(asked, [(at, min(512, 3000 - at)) for at in range(0, 3000, 512)])

    def test_trouble_is_raised_where_it_matters(self):
        def source(sector, count):
            if sector:
                raise OSError(5, "Input/output error")
            return bytes(count * 2048)
        with contextlib.closing(ahead.ReadAhead(source, 2048)) as reader:
            reader.fill()                                   # does not wait for what will never come
            self.assertEqual(reader(0, 512), bytes(512 * 2048))
            with self.assertRaises(OSError):
                reader(512, 1)

    def test_it_ends_when_nobody_wants_more(self):
        before = threading.active_count()
        reader = ahead.ReadAhead(lambda _sector, count: bytes(count * 2048), 1 << 20, most=1)
        reader.close()
        self.assertEqual(threading.active_count(), before)


class TestWhatABurnSays(unittest.TestCase):
    """Any burn that was scanned counts like a test burn."""

    @staticmethod
    def scanned(errors, end=ROOM, kind="dvd"):
        """A quick scan, where errors(sector) is what each reading counts."""
        samples = [(place + n * 16, errors(place), 0, 0.0) for place in range(0, end - 256, end // 360 // 16 * 16)
                   for n in range(16)]
        return scan.Scan.load(scan.KINDS[kind], samples, places=360)

    def test_one_speed(self):
        steps = [[at, 512, 512 / (1385000 / 2048) / 6, 90] for at in range(0, ROOM, 512)]
        found = learn.of_burn([(0, 8310, 6.0)], 2, steps, self.scanned(lambda at: 7), ROOM, ROOM)
        self.assertEqual(found["ways"], [{"x": 6.0, "kbps": 8310, "switches": ["a"], "name": "6x with switch A on"}])
        self.assertEqual(len(found["stripes"]), 18)
        self.assertTrue(all(19.5 <= s["score"] <= 20 for s in found["stripes"]))
        self.assertEqual({s["real_x"] for s in found["stripes"]}, {6.0})
        self.assertAlmostEqual(found["score"], 20.0)
        places = [s["at"] for s in found["stripes"]]
        self.assertEqual(places, sorted(places))
        self.assertTrue(places[0] < 0.05 and places[-1] > 0.95)

    def test_parts(self):
        """Each part gets its own errors, without the start of it, where the drive had to settle."""
        turn = 1000 * 512
        scanned = self.scanned(lambda at: 7 if at < turn else 70 if at < turn + 20 * 512 else 14)
        found = learn.of_burn([(0, 11080, 8.0), (turn, 5540, 4.0)], 0, [], scanned, ROOM, ROOM)
        self.assertEqual([w["x"] for w in found["ways"]], [8.0, 4.0])
        self.assertEqual({(found["ways"][s["way"]]["x"], round(s["score"], -1)) for s in found["stripes"]},
                         {(8.0, 20), (4.0, 40)})
        self.assertIsNone(found["stripes"][0]["real_x"])

    def test_the_curve_of_a_scan(self):
        """It grows with the scan, and says the same as the error score."""
        scanned = self.scanned(lambda at: 7 if at < ROOM // 2 else 14)
        curve, half = scan.Curve(scan.KINDS["dvd"], ROOM), len(scanned.samples) // 2
        first = curve.add(scanned.samples[:half])
        self.assertEqual((first[0], len(first)), ([0, 20.0], 24))
        self.assertIsNone(curve.scores()[30])
        curve.add(scanned.samples[half:])
        self.assertEqual((curve.scores()[0], curve.scores()[-1], len(curve.scores())), (20.0, 40.0, 48))
        self.assertAlmostEqual(sum(curve.scores()) / 48, scan.score_of(scanned), delta=0.5)

    def test_the_way_it_ended_with_comes_last(self):
        self.assertEqual([w["x"] for w in learn.ways_of([(0, 1, 8.0), (9, 2, 4.0), (20, 1, 8.0)], 0)], [4.0, 8.0])

    def test_nothing_to_learn(self):
        every = self.scanned(lambda at: 7)
        self.assertIsNone(learn.of_burn([(0, 0xFFFF, None)], 0, [], every, ROOM, ROOM))     # it did not list its speeds
        self.assertIsNone(learn.of_burn([(0, 8310, 6.0)], 0, [], every, None, ROOM))
        self.assertIsNone(learn.of_burn([(0, 4234, 24.0)], 0, [], self.scanned(lambda at: 7, kind="cd"), ROOM, ROOM))
        small = self.scanned(lambda at: 7, end=20 * 512)
        self.assertIsNone(learn.of_burn([(0, 8310, 6.0)], 0, [], small, ROOM, 20 * 512))

    def test_discs_that_only_had_one_speed_can_still_be_compared(self):
        """With enough of them, and never as easily as two speeds on one disc."""
        def disc(x, level, seed):
            rng = random.Random(seed)
            return {"test": "burn", "end": ROOM, "room": ROOM, "disc": {"profile": 0x11},
                    "ways": [{"x": x, "switches": []}],
                    "stripes": [{"way": 0, "at": n / 16, "score": level * math.exp(rng.gauss(0, 0.1)), "real_x": x}
                                for n in range(1, 16)]}
        few = learn.work_out([disc(8.0, 90, 1), disc(4.0, 50, 2)])
        self.assertEqual((few["best"]["x"], few["against"][0]["sure"], few["burns"], few["tests"]), (4.0, False, 2, 0))
        many = learn.work_out([disc(x, level, n) for n, (x, level) in enumerate([(8.0, 90), (4.0, 50)] * 4)])
        self.assertTrue(many["against"][0]["sure"])
        self.assertEqual(learn.made_from(many), "8 burns")
        self.assertEqual(learn.made_from({"tests": 1, "burns": 2}), "1 test burn and 2 other burns")


class World:
    """A made-up kind of disc: how many errors there are at each speed, all over the disc."""

    def __init__(self, seed):
        self.rng = random.Random(seed)
        self.lean = {x: [self.rng.gauss(0, 0.3) for _ in range(3)] for x in (8.0, 6.0, 4.0, 3.0)}
        self.lean[8.0][2] += 0.6                # fast speeds mostly have trouble at the edge

    def effect(self, x, at):
        a, b, c = self.lean[x]
        return a + (b - a) * at * 2 if at < 0.5 else b + (c - b) * (at - 0.5) * 2

    def disc(self, tests):
        """Burn another one. Returns how much worse it is than the best possible, and its record."""
        about = {"kind": "dvd", "profile": 0x1B, "room": ROOM, "write_speeds_kbps": [11080, 8310, 5540, 4155]}
        choice, level = auto.Choice(about, tests), 4 + self.rng.gauss(0, 0.3)
        edges = [0, *auto.stripes_for(about, ROOM), ROOM]
        left, last, ways, stripes, lost = round(choice.tries * (len(edges) - 1)), None, [], [], 0
        for start, end in zip(edges, edges[1:]):
            x, _kbps, new = choice.next(start, end - start, last, left > 0)
            left, last, at = left - new, x, (start + end) / 2 / ROOM
            errors = level + self.effect(x, at)
            lost += errors - level - min(self.effect(y, at) for y in self.lean)
            choice.note(start, end - start, x, math.exp(errors + self.rng.gauss(0, 0.2)))
            ways += [{"x": x, "switches": []}] if x not in [w["x"] for w in ways] else []
            stripes.append({"way": [w["x"] for w in ways].index(x), "at": at,
                            "score": math.exp(errors + self.rng.gauss(0, 0.1))})
        return lost / (len(edges) - 1), {"test": "burn", "end": ROOM, "ways": ways, "stripes": stripes}


DISC = {"kind": "dvd", "profile": 0x11, "room": ROOM, "write_speeds_kbps": [11080, 8310, 5540]}


class TestChoice(unittest.TestCase):
    def test_each_disc_is_better_than_the_last(self):
        """On average, because one disc can always be worse than the next."""
        lost = [[], [], [], []]
        for seed in range(12):
            world, tests = World(seed), []
            for each in lost:
                more, record = world.disc(tests)
                tests.append(record)
                each.append(more)
        average = [sum(each) / len(each) for each in lost]
        self.assertLess(average[1], 0.6 * average[0], average)
        self.assertLess(average[3], 0.3 * average[0], average)
        self.assertLess(average[3], 0.08, average)

    def burned(self, x, score, keys=()):
        return {"test": "burn", "end": ROOM, "score": score, "ways": [{"x": x, "switches": list(keys)}],
                "stripes": [{"way": 0, "at": n / 16, "score": score} for n in range(1, 16)]}

    def test_a_disc_in_one_go(self):
        """It starts in the middle, and only tries another speed after a bad disc."""
        def next_one(*tests):
            x, _kbps, new = auto.Choice(DISC, tests).one(ROOM)
            return x, new
        self.assertEqual(next_one(), (6.0, False))
        self.assertEqual(next_one(self.burned(6.0, 50)), (6.0, False))
        x, new = next_one(self.burned(6.0, 180))
        self.assertEqual((x != 6.0, new), (True, True))
        self.assertEqual(next_one(self.burned(6.0, 180), self.burned(8.0, 60)), (8.0, False))

    def test_a_speed_that_broke_down(self):
        broken = {"test": "burn", "end": ROOM, "ways": [{"x": 8.0, "switches": []}], "stripes": [], "failed": 0}
        self.assertEqual([x for x, _kbps in auto.Choice(DISC, [broken]).speeds], [6.0, 4.0])
        every = [{**broken, "ways": [{"x": x, "switches": []}]} for x in (8.0, 6.0, 4.0)]
        self.assertEqual([x for x, _kbps in auto.Choice(DISC, every).speeds], [4.0])       # it has to burn somehow

    def test_a_drive_that_does_not_list_its_speeds(self):
        choice = auto.Choice({**DISC, "write_speeds_kbps": []}, [self.burned(6.0, 50)])
        self.assertEqual((choice.speeds, choice.switches([0x02])), ([], (0, 0)))

    def test_what_nobody_has_used_waits(self):
        """The first disc keeps to speeds that others have used. The next one can find out about another one."""
        def choose(tests, burns=20, speeds=(6.0, 4.0), sure=True):
            ways = [{"x": x, "switches": [], "curve": [40, 50, 60]} for x in speeds]
            others = auto.Others({"tests": 0, "burns": burns, "ways": ways, "same": True, "sure": sure})
            return [x for x, _kbps in auto.Choice(DISC, tests, others).speeds]
        self.assertEqual(choose([]), [6.0, 4.0])
        self.assertEqual(choose([self.burned(6.0, 50)]), [8.0, 6.0, 4.0])
        self.assertEqual(choose([], burns=1), [8.0, 6.0, 4.0], "that is not much to go by")
        self.assertEqual(choose([], sure=False), [8.0, 6.0, 4.0], "nobody has confirmed it")
        self.assertEqual(choose([], speeds=(16.0,)), [8.0, 6.0, 4.0], "this drive cannot do that")

    def test_the_switch(self):
        on = switches.named(["a"])

        def choose(*scores, bits=on):
            """What comes after discs with these scores, where a negative one had the switch on."""
            tests = [self.burned(6.0, abs(score), ["a"] if score < 0 else []) for score in scores]
            return auto.Choice(DISC, tests).switches([bits])
        self.assertEqual(choose(), (0, 0))
        self.assertEqual(choose(60), (on, on))
        self.assertEqual(choose(60, bits=0), (0, 0))
        self.assertEqual(choose(60, -30), (on, 0))
        self.assertEqual(choose(60, -120), (0, 0))
        self.assertEqual(choose(60, -30, -30, -30, -30, -30), (on, 0))
        self.assertEqual(choose(60, -63, 60, 61, 60, 62), (on, on), "it could just have been a worse disc")

    def test_more_than_one_switch(self):
        """No disc tries more than one thing. What is known to help is on from the start."""
        off, a, b = (switches.named([key]) for key in ("smartburn-off", "a", "b"))

        def choose(*tests, sure=0):
            return auto.Choice(DISC, [self.burned(6.0, *test) for test in tests]).switches([off, a], sure)
        self.assertEqual(choose(), (0, 0))
        self.assertEqual(choose(sure=b), (b, 0))
        self.assertEqual(choose((60,)), (off, off))
        self.assertEqual(choose((60,), (30, ["smartburn-off"])), (off | a, a))
        self.assertEqual(choose((60,), (120, ["smartburn-off"])), (a, a))
        self.assertEqual(choose((60,), sure=off), (off | a, a))

    def test_a_bad_try_is_not_repeated_right_away(self):
        about = {**DISC, "profile": 0x1B}
        tests = [self.burned(6.0, 40) for _ in range(3)]
        choice = auto.Choice(about, tests)
        apart = ROOM // 16
        choice.note(0, apart, 6.0, 40)
        choice.note(apart, apart, 8.0, 160)
        self.assertNotEqual(choice.next(2 * apart, apart, 8.0)[0], 8.0)
        self.assertEqual(list(choice.no_good), [8.0])

    def test_without_counts_it_does_not_try_the_same_thing_for_ever(self):
        choice = auto.Choice({**DISC, "profile": 0x1B}, [])
        apart, seen = ROOM // 16, []
        for n in range(16):
            x, _kbps, _new = choice.next(n * apart, apart, seen[-1] if seen else None)
            choice.note(n * apart, apart, x, None)
            seen.append(x)
        self.assertEqual(set(seen), {8.0, 6.0, 4.0})

    def test_what_can_vary(self):
        def can(profile, sectors=ROOM, **more):
            return auto.can_vary({**DISC, "profile": profile, **more}, sectors)
        self.assertEqual([can(p) for p in (writer.DVD_PLUS_R, writer.DVD_PLUS_RW, writer.DVD_R, writer.DVD_RW)],
                         [True, True, False, False])
        self.assertFalse(can(writer.DVD_PLUS_R_DL, layers=2))
        self.assertFalse(can(writer.DVD_PLUS_R, 300 * 512))
        self.assertFalse(can(writer.DVD_PLUS_R, write_speeds_kbps=[5540]))
        stops = auto.stripes_for(DISC, ROOM)
        self.assertEqual((len(stops), {s % mmc.ECC for s in stops}), (15, {0}))
        self.assertEqual(len(auto.stripes_for(DISC, 1_000_000)), 6)


class TestVerdict(unittest.TestCase):
    @staticmethod
    def disc(score, until=1.0):
        return {"test": "burn", "score": score, "stripes": [{"at": n / 10, "score": score} for n in range(1, 10)
                                                              if n / 10 <= until]}

    def said(self, score, *before, **kw):
        return auto.verdict(self.disc(score, **kw), [self.disc(s) for s in before])

    def test_titles(self):
        self.assertEqual(self.said(60)["title"], "A good start")
        self.assertEqual(self.said(160)["title"], "A start")
        self.assertEqual(self.said(61, 175, 82)["title"], "Your best one yet")
        self.assertEqual(self.said(70, 60, 90)["title"], "Better than the last one")
        self.assertEqual(self.said(61, 60, 61)["title"], "As good as your best")
        self.assertEqual(self.said(90, 60, 61)["title"], "Not your best one")

    def test_reasons(self):
        self.assertIn("It has 26% fewer errors than the last one like it. Its error score is 61.",
                      self.said(61, 175, 82)["reason"])
        self.assertIn("Discs differ, even in one pack", self.said(90, 60, 61)["reason"])
        self.assertIn("about as many errors as the last one", self.said(61, 60, 61)["reason"])
        self.assertIn("other discs may suit this drive better", self.said(160, 200)["reason"])

    def test_a_disc_that_is_not_the_same(self):
        """However few errors it has, it is no good."""
        compared = {"test": "verify", "title": "Not the same", "reason": "1 sector is not right."}
        said = auto.verdict({**self.disc(20), "after": [compared]}, [self.disc(90)])
        self.assertEqual(said["title"], "This disc is not right")
        self.assertTrue(said["reason"].startswith("1 sector is not right."))

    def test_advice_about_a_disc(self):
        def said(score, unreadable=0):
            found = auto.advice({"unreadable": unreadable}, score)
            return found["title"], found["reason"]
        self.assertEqual(said(38)[0], "This one is fine")
        self.assertEqual(said(175)[0], "Copy this one soon")
        self.assertIn("it has 75% more errors than a player should have to cope with", said(175)[1])
        self.assertIn("it has 3.4 times the errors that a player should have to cope with", said(340)[1])
        self.assertEqual(said(38, 2)[0], "Copy this one now")
        self.assertIn("could not read it in one place.", said(38, 1)[1])

    def test_only_what_both_have_is_compared(self):
        """The edge is the worst part of a full disc, which must not count against it."""
        full = {"stripes": [{"at": n / 10, "score": 50 if n < 6 else 160} for n in range(1, 10)]}
        self.assertAlmostEqual(auto.ratio(full, self.disc(50, until=0.5)), 1)
        self.assertIsNone(auto.ratio(full, {"stripes": []}))


class Discs(Small):
    """Burns that fit on a small disc."""
    SIZE = 100_000_000

    def setUp(self):
        super().setUp()
        for module, values in ((auto, {"SHORTEST": 4096}), (trials, {"SIZE": 2048}),
                               (warmth, {"SAMPLE": 128, "PLACES": 8}),
                               (learn, {"PIECE": 4096, "SETTLES": 512, "SMALLEST": 1024})):
            patcher = mock.patch.multiple(module, **values)
            patcher.start()
            self.addCleanup(patcher.stop)

    def put_in(self, kind, **env):
        super().put_in(kind, **{"FAKE_BLOCKS": 65536, **env})

    def new_disc(self, kind="dvd+r", **env):
        for end in ("", ".how", ".open"):
            with contextlib.suppress(FileNotFoundError):
                os.remove(self.disc + end)
        self.put_in(kind, **env)

    def auto(self, *args):
        return self.cli("auto", self.image, "--yes", "--no-warm-up", *args)


class TestAutoBurns(Discs):
    def test_one_disc_after_the_other(self):
        """At 6x the errors climb towards the edge, at 2x there are more everywhere, and switch A halves them."""
        scores, titles = [], []
        for n in range(3):
            self.new_disc(FAKE_LASER="a")
            code, out, err = self.auto()
            self.assertEqual((code, err), (0, ""))
            self.assertIn("Identical", out)
            with open(self.disc, "rb") as f:
                self.assertEqual(f.read(self.SIZE), self.content)
            record = self.result("burn")
            scores.append(record["score"])
            self.assertEqual(record["auto"]["number"], n + 1)
            self.assertIn(record["auto"]["verdict"]["title"], out)
            self.assertEqual({h & 16 for h in self.how()}, {16 if n else 0})        # tried on the second, and then kept
            titles.append(record["auto"]["verdict"]["title"])
        self.assertLess(max(scores[1:]), 0.5 * scores[0])
        self.assertEqual(titles[:2], ["A good start", "Your best one yet"])
        self.assertIn("burns best at 4x", record["auto"]["lesson"])
        self.assertIn("This goes by 2 earlier discs of the same kind.", out)
        self.assertIn("A hidden switch that is probably HyperTuning is on, because that was better so far", out)
        with connect() as session:
            self.assertEqual(switches.Switches(session).now, 0)
        # and what is known about it now
        rows = self.cli("discs")[1].splitlines()
        self.assertEqual(len(rows), 3)
        self.assertRegex(rows[2], r"^\d{4}-\d\d-\d\d +\d+  DVD\+R FAKEDISC-R01-001  image$")
        told = self.events("discs")[1][0]["discs"]
        self.assertEqual([(d["score"], d["burned"]) for d in told], [(s, True) for s in scores])
        self.assertGreater(len(told[0]["curve"]), 8)
        self.new_disc()
        about = self.events("info", "--shared")[1][-1]
        self.assertEqual(about["auto"]["does"], "burn")
        self.assertEqual(list(about["auto"]["full"]), ["write", "verify", "quality"])
        self.assertEqual([d["score"] for d in about["auto"]["discs"]], scores)
        self.assertEqual(about["known"]["best"]["name"], "4x")
        self.assertIn("From 3 burns", self.cli("learned")[1])

    def test_what_is_saved(self):
        self.put_in("dvd+r")
        code, events = self.events("auto", self.image, "--yes", "--no-warm-up")
        self.assertEqual(code, 0)
        names = [e["event"] for e in events]
        self.assertEqual([names.count(n) for n in ("plan", "verdict", "error")], [1, 1, 0])
        plan = events[names.index("plan")]
        self.assertEqual([s["key"] for s in plan["steps"]], ["switches", "write", "verify", "quality"])
        self.assertEqual((plan["number"], plan["before"], plan["last"]), (1, [], []))
        start = next(e for e in events if e["event"] == "start")
        checks = [e["check"] for e in events if e["event"] == "checked"]
        self.assertEqual([c["until"] for c in checks], start["stops"])
        self.assertTrue(all("next_x" in c and c["score"] > 0 for c in checks))
        record = self.result("burn")
        # it is burned at the speed that was announced
        x = checks[0]["x"]
        self.assertEqual((start["requested_x"], start["parts"][0][1], record["speed"]["requested_x"]), (x, x, x))
        self.assertEqual(events[names.index("verdict")]["record"]["auto"]["verdict"], record["auto"]["verdict"])
        parts = record["speed"]["parts"]
        self.assertGreater(len(parts), 3)
        self.assertRegex(record["speed"]["text"], r"^parts at 6x, 4x and 2x asked for")
        self.assertIn("Its parts were burned at 6x, 4x and 2x", record["summary"])
        page = self.saved_page("burn")
        for text in ("<h2>A good start</h2>", "This is the first DVD+R of its kind", '<div class="recipe">'):
            self.assertIn(text, page)
        self.assertNotIn("Only a scan can tell that", page)
        path = next(p for p in self.paths(".json") if "-burn-" in p)
        self.assertEqual(self.cli("show", path)[0], 0)
        # everyone can learn from it, just as from a test burn
        for stripe in record["stripes"]:
            stripe["real_x"] = 4.0                  # this drive takes no time, which nobody would believe
        with open(path, "w", encoding="utf-8") as f:
            json.dump(record, f)
        with mock.patch.object(shared, "SMALLEST", 1000):
            data, text = shared.contents(path)
            self.assertIsNone(shared.problem_with(json.loads(json.dumps(data))))
        self.assertEqual((data["test"], data["sectors"], len(data["ways"])), ("disc", 48832, 3))
        self.assertTrue(text.startswith("Burn\n"), text)

    def test_a_disc_that_is_burned_in_one_go(self):
        self.put_in("dvd-r")
        code, out, _err = self.auto()
        self.assertEqual(code, 0)
        self.assertIn("It is burned at 4x.", out)
        record = self.result("burn")
        self.assertNotIn("parts", record["speed"])
        self.assertEqual([w["x"] for w in record["ways"]], [4.0])
        self.assertGreater(len(record["stripes"]), 8)

    def test_a_disc_with_something_on_it(self):
        for kind in ("dvd", "dvd+rw"):
            self.new_disc(kind)
            self.assertEqual(self.auto()[0], 0)
            with self.subTest(kind):
                self.assertIn("--erase", self.auto()[2])
                self.assertEqual(self.auto("--erase")[0], 0)

    def test_drives_that_count_no_errors(self):
        """One that wants the disc closed first, and one that never does. Other speeds are only of use if the
        drive is known to count errors in the end."""
        for ways, words in ((1, "the speed that is most likely to be good"), (3, "at the end which speeds were best")):
            self.new_disc(FAKE_DRIVE="closed")
            code, out, _err = self.auto()
            self.assertEqual(code, 0)
            self.assertIn(words, out)
            self.assertEqual(len(self.result("burn")["ways"]), ways)
            self.assertIn("Its error score is", out)
        self.new_disc(FAKE_DRIVE="plain")
        code, out, _err = self.auto()
        self.assertEqual(code, 0)
        self.assertIn("Identical", out)
        record = self.result("burn")
        self.assertEqual(("score" in record, "verdict" in record["auto"]), (False, False))

    def test_a_disc_that_came_out_wrong(self):
        """The next one goes by it all the same."""
        self.put_in("dvd+r", FAKE_DRIVE="flips")
        code, out, _err = self.auto()
        self.assertEqual(code, 2)
        self.assertIn("This disc is not right. 1 sector on the disc is not what it should be.", out)
        self.assertGreater(self.result("burn")["score"], 0)
        self.assertIn("The next one", out.splitlines()[-1])

    def test_discs_that_were_only_scanned(self):
        """They are listed too, but not those that Burnish has burned itself."""
        self.put_in("dvd+r")
        self.assertEqual(self.auto()[0], 0)
        self.assertEqual(self.cli("quality", "--out-dir", self.folder)[0], 0)
        burned, scanned = self.events("discs")[1][0]["discs"]
        self.assertEqual((burned["burned"], scanned["burned"], scanned["disc"]), (True, False, "DVD+R"))
        self.assertEqual((scanned["verdict"]["title"], len(scanned["curve"])), ("This one is fine", 48))
        self.assertAlmostEqual(scanned["curve"][-1][0], self.SIZE / 2048 / 2295104, delta=0.001)

    def test_a_speed_that_ruins_a_disc_is_not_used_again(self):
        self.put_in("dvd+r", FAKE_DRIVE="breaks")
        self.assertEqual(self.auto()[0], 2)
        record = self.result("burn")
        lost = record["ways"][record["failed"]]["x"]
        self.new_disc()
        self.assertEqual(self.auto()[0], 0)
        self.assertNotIn(lost, {w["x"] for w in self.result("burn")["ways"]})

    def test_stopping_says_nothing_about_a_speed(self):
        self.put_in("dvd+r")
        with mock.patch.object(auto.Explorer, "__call__", side_effect=KeyboardInterrupt):
            self.auto()
        self.assertNotIn("failed", self.result("burn"))
        self.assertEqual(learn.all_tests(self.folder), {})

    def test_warming_up(self):
        """Without a test it is worth the time, but not if the drive is still warm."""
        self.put_in("dvd+r")
        with mock.patch.object(warmth, "MINUTES", 0.005):
            code, out, _err = self.cli("auto", self.image, "--yes")
            self.assertEqual(code, 0)
            self.assertIn("Warming the drive up", out)
            self.assertEqual(self.result("burn")["warm_up"]["how"], "by following the groove of the blank disc")
            self.new_disc()
            self.assertNotIn("Warming the drive up", self.cli("auto", self.image, "--yes")[1])
            for path in self.paths(".json"):
                os.utime(path, (1, 1))
            self.new_disc(FAKE_DRIVE="plain", FAKE_MAKER="nec")             # it could only do that with another disc
            code, out, _err = self.cli("auto", self.image, "--yes")
        self.assertEqual(code, 0)
        self.assertIn("so it starts right away", out)

    def test_what_others_found_comes_first(self):
        """On a kind of disc that was never burned here, it starts with the best way that others know."""
        found = {"tests": 1, "same": True, "sure": True, "ways": [
            {"x": x, "switches": [], "score": score} for x, score in ((6.0, 90), (4.0, 80), (2.0, 20))]}
        about = {**DISC, "type": "DVD-R", "manufacturer_code": "X", "write_speeds_kbps": [8310, 5540, 2770]}
        with mock.patch.object(crowd, "found", return_value=found):
            plan = auto.Plan(FAKE, about, ROOM)
        self.assertEqual(plan.parts(), [(0, 2770, 2.0)])

    def test_what_others_found_is_checked(self):
        """By a test burn, by Auto, and by a burn at a speed that someone has chosen."""
        self.put_in("dvd+r")
        self.assertEqual(self.tune()[0], 0)
        with mock.patch.multiple(shared, SMALLEST=100, FASTEST=1000):
            data = shared.contents(self.paths(".json")[-1])[0]

        def begin(name, people, worse=1.0):
            """As someone else, who has never burned a disc like this, but knows what these people have found."""
            self.new_disc(BURNISH_RESULTS=os.path.join(self.folder, name))
            self.be_signed_in()
            theirs = {**data, "stripes": [[way, at, round(score * worse), x] for way, at, score, x in data["stripes"]]}
            with open(crowd.file(), "w", encoding="utf-8") as f:
                json.dump(shared.combine([{**theirs, "by": f"{n:03x}"} for n in range(people)]), f)

        def saved(test, where):
            path = learn.saved(test, where)[-1]
            with open(path, encoding="utf-8") as f, open(path[:-4] + "html", encoding="utf-8") as g:
                return json.load(f), g.read()
        begin("one", 2)
        told = self.events("info", "--shared")[1][-1]
        self.assertEqual({w["backing"] for w in told["ways"]}, {"Both people who tried it got about the same"})
        self.assertIn("Both people who tried it got about the same.", told["auto"]["lesson"])
        code, out, _err = self.tune()
        self.assertEqual(code, 0)
        self.assertIn("What others have found with the same drive: Burns best at 4x", out)
        self.assertRegex(out, r"Right for your drive too\. 2 others with the same drive got about \d+ at 4x, and you "
                              r"got \d+\.")
        record, page = saved("tune", learn.folder())
        self.assertTrue(record["others"]["holds"])
        self.assertIn("<h2>Right for your drive too</h2>", page)
        self.new_disc(BURNISH_RESULTS=learn.folder())                   # goes by its own test now, and still says so
        self.assertIn("The same as others got.", self.burn("--speed", "best", "--after", "quick")[1])
        self.assertIn("<h2>The same as others got</h2>", saved("burn", self.folder)[1])
        begin("two", 1)
        code, out, _err = self.auto()
        self.assertEqual(code, 0)
        self.assertIn("What others have shown is only a hint so far, because nobody has confirmed it.", out)
        self.assertRegex(out, r"A good start\. It is your first one of its kind\. Someone else with the same drive got "
                              r"about \d+ this way, so it is right for your drive too\. Its error score is")
        self.assertEqual(saved("burn", learn.folder())[1].count("Someone else with the same drive"), 1)
        begin("three", 3, worse=0.1)
        with mock.patch.object(rank, "PERFECT", 5):                     # the discs of this drive are all good
            out = self.burn("--speed", "best", "--after", "quick")[1]
        self.assertIn("The best way to burn it is what others have found with the same drive.", out)
        self.assertNotIn("Nobody has confirmed", out)
        self.assertFalse(saved("burn", self.folder)[0]["others"]["holds"])
        self.assertRegex(out, r"Worse than others got\. 3 others with the same drive got about \d+ this way\. From ")

    def test_somebody_who_knows_better(self):
        """A switch that is always on, or never, whatever the discs have shown."""
        def burn(*args):
            self.new_disc(FAKE_LASER="a")
            code, out, _err = self.auto(*args)
            self.assertEqual(code, 0)
            return {h & 16 for h in self.how()}, out
        on, out = burn("--switches", "hypertuning")
        self.assertEqual(on, {16})
        self.assertIn("It has switch A on, because you chose that.", out)
        self.assertEqual(burn("--without", "a")[0], {0})        # it was better with it, but still
        self.assertEqual(burn()[0], {16})
        # the name is that of the switch that has shown to be HyperTuning
        signs.remember(FAKE, {"b": {"is": "hypertuning", "why": "It took longer."}})
        on, out = burn("--switches", "hypertuning")
        self.assertEqual(on, {0}, "that is switch A")
        self.assertIn("It has HyperTuning on, because you chose that.", out)
        self.assertEqual({key for way in self.result("burn")["ways"] for key in way["switches"]}, {"b"})
        self.new_disc(FAKE_MAKER="lg")
        self.assertIn("no burn switches", self.auto("--switches", "a")[2])

    def test_it_needs_a_yes(self):
        self.put_in("dvd+r")
        self.assertIn("Add --yes", self.cli("auto", self.image)[2])
        self.assertIn("Add --yes", self.cli("auto")[2])
        self.assertFalse(os.path.exists(self.disc))


class TestSetUp(Discs):
    def set_up(self, *args):
        return self.cli("auto", "--yes", *args)

    def test_a_drive_that_is_better_once_it_is_warm(self):
        count, seen = warmth.count, []

        def cold_at_first(*args):
            seen.append(1)
            return [{**p, "score": p["score"] * (1.6 if len(seen) == 1 else 1)} for p in count(*args)]
        for kind in ("dvd", "dvd+rw"):
            self.new_disc(kind)
            for path in self.paths(".json"):
                os.remove(path)
            seen.clear()
            with self.subTest(kind), mock.patch.object(warmth, "count", cold_at_first):
                code, out, err = self.set_up()
                self.assertEqual((code, err), (0, ""))
                self.assertIn("this drive left 60% more errors than once it was warm", out)
                self.assertIn("Burns best at 4x", out)
                record = self.result("tune")
                self.assertTrue(record["cold_start"]["helps"])
                self.assertAlmostEqual(record["cold_start"]["ratio"], 1.6, delta=0.02)
                self.assertIn("60% more errors", self.saved_page("tune"))
                self.assertEqual(crowd.warm_up(FAKE)["verdict"]["title"], "Better once it is warm")
                self.assertEqual(auto.warming(FAKE), 0, "it is still warm")
                os.utime(self.paths(".json")[-1], (1, 1))
                self.assertEqual(auto.warming(FAKE), warmth.MINUTES)
        self.new_disc("dvd")

    def test_a_drive_that_does_not_care(self):
        self.put_in("dvd")
        code, events = self.events("auto", "--yes")
        self.assertEqual(code, 0)
        names = [e["event"] for e in events]
        steps = [e["key"] for e in events if e["event"] == "step"]
        self.assertEqual(steps, ["cold", "warm", "trials", "erase", "test", "count", "clear"])
        self.assertEqual(steps, [s["key"] for s in events[names.index("plan")]["steps"]])
        self.assertEqual([e["on"] for e in events if e["event"] == "trials"], [[]])
        self.assertIn("None of the drive's switches makes a clear difference", html.unescape(self.saved_page("tune")))
        done = events[names.index("set_up")]
        self.assertFalse(done["cold_start"]["helps"])
        self.assertEqual(done["record"]["learned"]["best"]["x"], 4.0)
        self.assertFalse(os.path.exists(self.disc), "the disc is empty again")
        self.assertEqual(crowd.warm_up(FAKE)["verdict"]["title"], "No need to warm up")
        # A drive that has just burned something is not cold, so that is left out the next time
        code, events = self.events("auto", "--yes")
        self.assertEqual([e["key"] for e in events if e["event"] == "step"],
                         ["warm", "trials", "erase", "test", "count", "clear"])
        self.assertIsNone(events[-1]["cold_start"])
        self.assertFalse(crowd.warm_up(FAKE)["helps"])

    def test_what_it_refuses(self):
        self.put_in("dvd+r")
        self.assertIn("say what to burn on this DVD+R", self.set_up()[2])
        self.fill()
        self.assertIn("a drive is set up with a DVD-RW or a DVD+RW, and this is a DVD+R", self.set_up()[2])
        self.new_disc("dvd")
        self.fill()
        self.assertIn("Add --erase to replace that", self.set_up()[2])
        self.assertEqual(self.set_up("--erase")[0], 0)
        self.new_disc("dvd", FAKE_DRIVE="plain")
        self.assertIn("does not report error counts", self.set_up()[2])

    def test_the_drive_can_be_named(self):
        self.put_in("dvd")
        with mock.patch.object(auto, "is_cold", return_value=False):
            self.assertEqual(self.set_up("disk5")[0], 0)

    def test_a_switch_that_helps(self):
        """Every burn after the first two has other switches on. What helps is on for the rest, and for all such discs
        from now on. With other discs it is worth a try."""
        off = switches.named(["smartburn-off"])
        for kind in ("dvd", "dvd+rw"):
            self.new_disc(kind, FAKE_LASER="1,smart")
            for path in self.paths(".json"):
                os.remove(path)
            with self.subTest(kind):
                code, events = self.events("auto", "--yes")
                self.assertEqual(code, 0)
                trials_made = [e for e in events if e["event"] == "trial"]
                self.assertEqual([len(e["switches"]) for e in trials_made], [4, 2, 2, 2, 2, 2, 2, 1])
                self.assertEqual([e["count"] for e in trials_made], [7] * 7 + [8], "one more to make sure")
                self.assertEqual(trials_made[-1]["text"], "SmartBurn off")
                self.assertEqual([e["n"] for e in events if e["event"] == "burned"], [None, *range(8)])
                said = next(e for e in events if e["event"] == "trials")
                self.assertRegex(said["text"], r"^These discs come out better with SmartBurn off: [23]\d% fewer err")
                record = self.result("tune")
                self.assertEqual((record["trials"]["on"], len(record["trials"]["burns"])), (["smartburn-off"], 9))
                self.assertEqual({tuple(way["switches"]) for way in record["ways"]}, {("smartburn-off",)})
                self.assertEqual(record["learned"]["best"]["name"], "4x with SmartBurn off")
                self.assertRegex(record["verdict"]["reason"], r"With SmartBurn off, there are [23]\d% fewer errors\.")
                page = html.unescape(self.saved_page("tune"))
                self.assertIn("What the drive's switches do", page)
                self.assertIn("Switch A is probably HyperTuning, switch B is probably Online HyperTuning and", page)
                with connect() as session:
                    self.assertEqual(switches.Switches(session).now, 0)
                self.assertEqual(self.events("info")[1][-1]["known"]["best"]["switches"], ["smartburn-off"])
                # and others get to know what each of them did, too
                with mock.patch.multiple(shared, SMALLEST=100, FASTEST=1000):
                    data = shared.contents(self.paths(".json")[-1])[0]
                self.assertEqual([len(burned[0].split(",")) for burned in data["trials"]["burns"]],
                                 [1, 4, 2, 2, 2, 2, 2, 2, 1])
                self.assertEqual(learn.work_out([shared.as_test(data)])["best"], record["learned"]["best"])
        self.new_disc("dvd+rw")
        code, out, _err = self.auto()
        self.assertEqual(code, 0)
        self.assertIn("It has SmartBurn off, because that was better so far.", out)
        self.assertEqual({h & 128 for h in self.how()}, {128})
        plans = []
        for _n in range(2):
            self.new_disc("dvd+r", FAKE_SIGNS="hos")
            code, out, _err = self.auto()
            self.assertEqual(code, 0)
            plans.append(self.result("burn")["auto"]["text"])
        self.assertNotIn("SmartBurn", plans[0])
        self.assertIn("It also tries SmartBurn off.", plans[1])
        self.assertEqual({h & 128 for h in self.how()}, {128})
        disc = {"profile": 0x1B, "type": "DVD+R", "manufacturer_code": "OTHER"}
        self.assertEqual(auto.helped_elsewhere(FAKE, disc), off)
        self.assertEqual(auto.helped_elsewhere("ANOTHER DRIVE 1", disc), 0)

    def test_burns_with_switches_that_go_wrong(self):
        """That is no reason to give up on the rest."""
        burn_once, made = pitforge.burn_once, []

        def fails(*args):
            made.append(args[-1])
            if len(made) == broken:
                raise DriveError("the laser would not have it")
            return burn_once(*args)
        for broken, count in ((7, 5), (4, None)):           # the first two were without any switch
            self.new_disc("dvd", FAKE_LASER="1,smart")
            made.clear()
            with self.subTest(broken), mock.patch.object(pitforge, "burn_once", fails), mock.patch.object(
                    pitauto, "burn_once", fails), mock.patch.object(auto, "is_cold", return_value=True):
                code, out, err = self.set_up("--erase")
                self.assertEqual((code, err), (0, ""))
                self.assertIn("went wrong: the laser would not have it. The ones after it were left out.", out)
                record = self.result("tune")
                self.assertEqual(len(record.get("trials", {"burns": ()})["burns"]), count or 0)
                self.assertGreater(len(record["stripes"]), 10)
            with connect() as session:
                self.assertEqual(switches.Switches(session).now, 0)

    def test_stopping(self):
        self.put_in("dvd")
        with mock.patch.object(forge.Counter, "count", side_effect=KeyboardInterrupt):
            self.assertEqual(self.set_up()[0], 130)
        self.assertEqual(self.paths(".json"), [])
        self.new_disc("dvd")
        with mock.patch.object(pitforge, "burn_once", side_effect=KeyboardInterrupt):
            self.assertEqual(self.set_up()[0], 130)
        self.assertEqual(self.paths(".json"), [])
        with connect() as session:
            self.assertEqual(switches.Switches(session).now, 0)
        # What the switches do is known by now, so that is not lost
        self.new_disc("dvd", FAKE_LASER="1,smart")
        with mock.patch.object(forge.Test, "burn", side_effect=KeyboardInterrupt):
            self.set_up()
        record = self.result("tune")
        self.assertEqual((record["stripes"], record["trials"]["on"]), ([], ["smartburn-off"]))
        self.assertEqual(record["learned"]["best"]["name"], "6x with SmartBurn off")
        self.assertIn("Partial test", self.saved_page("tune"))
        self.assertEqual(self.events("info")[1][-1]["known"]["best"]["switches"], ["smartburn-off"])

    def test_what_it_would_do(self):
        self.put_in("dvd")
        about = self.events("info")[1][-1]["auto"]
        self.assertEqual((about["does"], about["known"], about["discs"]), ("set up", False, []))
        self.assertEqual([s["key"] for s in about["steps"]],
                         ["cold", "warm", "trials", "erase", "test", "count", "clear"])
        minutes = {s["key"]: s["minutes"] for s in about["steps"]}
        self.assertAlmostEqual(minutes["trials"], 7 * minutes["warm"], delta=0.1)
        self.put_in("dvd", FAKE_MAKER="pioneer")
        about = self.events("info")[1][-1]["auto"]
        self.assertNotIn("trials", [s["key"] for s in about["steps"]], "it has no such switches")
        self.put_in("dvd+r", FAKE_MAKER="")
        self.assertEqual(self.events("info")[1][-1]["auto"]["does"], "burn")
        self.fill()
        self.assertIsNone(self.events("info")[1][-1]["auto"]["does"])


if __name__ == "__main__":
    unittest.main()
