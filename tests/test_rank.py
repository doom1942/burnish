# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Which of many ways to burn a kind of disc comes first."""

import math
import random
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
from burnish import learn, rank, switches  # noqa: E402

ROOM = 2295104


def errors(at, x):
    """A made-up drive: 8x is bad further out, 6x is best until two thirds, and 4x is a little worse everywhere."""
    return 50 * {8.0: 1.1 + 1.6 * max(0, at - 0.4), 6.0: 1 + 1.6 * max(0, at - 0.65), 4.0: 1.12, 2.0: 1.5}[x]


def disc(luck, parts, by="p", day=1, tries=0.0, good=True, score=None, bits=0):
    """A disc that was burned like this. Of its 16 parts, some had another speed, as with Auto."""
    level, stripes, real = math.exp(luck.gauss(0, 0.2)), [], []
    for n in range(16):
        at = (n + 0.5) / 16
        x = [x for start, x in parts if start <= at][-1]
        if luck.random() < tries:
            x = luck.choice([8.0, 6.0, 4.0, 2.0])
        if not real or real[-1][1] != x:
            real.append((n / 16, x))
        stripes.append({"at": at, "x": x, "score": score or errors(at, x) * level * math.exp(luck.gauss(0, 0.12))})
    speeds = sorted({s["x"] for s in stripes})
    keys = switches.keys(bits)
    return {"test": "burn", "by": by, "date": f"2027-01-{day:02d}", "end": ROOM, "room": ROOM, "failed": None,
            "disc": {"type": "DVD+R", "profile": 0x1B}, "ways": [{"x": x, "switches": keys} for x in speeds],
            "stripes": [{"way": speeds.index(s["x"]), "at": s["at"], "score": s["score"], "real_x": 4.0}
                        for s in stripes],
            "parts": real, "switches": keys, "score": sum(s["score"] for s in stripes) / 16, "verified": good}


class TestSimple(unittest.TestCase):
    def test_what_a_disc_was_mostly_burned_like(self):
        six, both = [(0.0, 6.0)], [(0.0, 6.0), (0.7, 4.0)]
        for parts, said in ((six, six), (both, both), ([(0.0, 6.0), (0.3, 8.0), (0.36, 6.0)], six),
                            ([(0.0, 6.0), (0.2, 2.0), (0.26, 6.0), (0.7, 4.0), (0.8, 8.0), (0.86, 4.0)], both),
                            ([(n / 16, x) for n, x in enumerate([8.0, 6.0, 4.0, 2.0] * 4)], None)):
            with self.subTest(parts):
                self.assertEqual(rank.simple(parts), said)

    def test_names(self):
        self.assertEqual(rank.name_of([(0.0, 6.0), (0.7, 4.0)], switches.named(["a"]), ROOM),
                         "6x, then 4x from 3.29 GB with switch A on")


class TestOrder(unittest.TestCase):
    def setUp(self):
        self.luck = random.Random(7)

    def disc(self, *args, **more):
        return disc(self.luck, *args, **more)

    def ways(self, discs, older=()):
        return rank.work_out(discs, ROOM, older)[0]

    def test_one_lucky_disc_does_not_win(self):
        good = [self.disc([(0.0, 6.0), (self.luck.uniform(0.62, 0.72), 4.0)], f"p{n % 30}", 1 + n % 28, 0.12,
                          n % 50 != 7) for n in range(150)]
        lucky = self.disc([(0.0, 8.0)], "lucky", 28, score=12.0)
        first = self.ways([*good, lucky])[0]
        self.assertRegex(first["name"], r"^6x, then 4x from \d")
        self.assertGreater(first["used"], 130)              # they all count as one way, although no two are the same
        self.assertEqual((first["wrong"], first["people"]), (3, 30))
        self.assertEqual(first["right"] + first["wrong"], first["used"])
        self.assertAlmostEqual(first["score"], 53, delta=6)
        self.assertLess(first["usually"][0], first["score"])

    def test_what_goes_wrong_comes_later(self):
        discs = [self.disc([(0.0, 6.0), (0.66, 4.0)], f"p{n % 9}", good=n % 4 > 0) for n in range(40)]
        discs += [self.disc([(0.0, 4.0)], f"q{n % 9}") for n in range(40)]
        ways = self.ways(discs)
        self.assertEqual((ways[0]["name"], ways[0]["wrong"]), ("4x", 0))
        self.assertEqual((ways[1]["used"], ways[1]["wrong"]), (40, 10))
        self.assertEqual({w["used"] for w in ways[2:]}, {0})

    def test_how_discs_came_out(self):
        """Every part of a disc can be as good as expected for its speed, and the disc still worse than others."""
        def discs(more):
            for n in range(24):
                recipe = self.disc([(0.0, 6.0), (0.66, 4.0)], f"p{n % 12}")
                for stripe in recipe["stripes"]:
                    stripe["score"] *= more
                yield from (recipe, self.disc([(0.0, 4.0)], f"p{n % 12}"))
        for more, name in ((1.0, "6x, then 4x"), (1.4, "4x")):
            with self.subTest(more):
                self.assertTrue(self.ways(list(discs(more)))[0]["name"].startswith(name))

    def test_what_stands_for_a_way(self):
        """Neither the earliest nor the latest place to change the speed, even if that should be a little better."""
        tried = [((0.0, 6.0), (share, 4.0)) for share in (0.7, 0.55, 0.62, 0.64, 0.66)]
        self.assertEqual({parts[1][0] for parts in rank._usual(tried)}, {0.62, 0.64, 0.66})
        self.assertEqual(rank._usual(tried[:3]), tried[:3])
        self.assertEqual(rank._usual([((0.0, 6.0),)] * 9), [((0.0, 6.0),)])

    def test_unused_recipes_are_left_out(self):
        ways = self.ways([self.disc([(0.0, x)], f"p{n % 9}") for n in range(30) for x in (6.0, 4.0)])
        self.assertEqual([w["used"] > 0 for w in ways], [True, True])       # although a recipe should be better
        self.assertEqual({w["name"] for w in ways}, {"6x", "4x"})

    def test_nobody_decides_alone(self):
        """One person sends the same nonsense again and again."""
        nonsense = [self.disc([(0.0, 2.0)], "x", 28, score=2.0) for _n in range(60)]
        ways = self.ways([*nonsense, *(self.disc([(0.0, 6.0), (0.66, 4.0)], f"p{n}", 1, 0.1) for n in range(12))])
        self.assertTrue(ways[0]["name"].startswith("6x"))
        self.assertEqual(next(w for w in ways if w["name"] == "2x")["people"], 1)
        for way in ways[1:]:                    # and what to expect of the others goes by discs that are real
            if not way["used"]:
                self.assertAlmostEqual(way["score"], ways[0]["score"] * (1 + way["more"] / 100), delta=2)

    def test_what_nobody_has_used(self):
        tests = [{**self.disc([(0.0, 6.0)], f"p{n}", tries=1.0), "test": "tune", "parts": [], "score": None,
                  "verified": None} for n in range(3)]
        ways, found = rank.work_out(tests, ROOM)
        self.assertEqual({w["used"] for w in ways}, {0})
        self.assertEqual(ways[0]["x"], found["best"]["x"])
        self.assertIsNone(rank.verdict(ways))
        self.assertIn("Only tried in test burns so far", rank.in_words(ways[0]))
        self.assertIsNone(rank.work_out([], ROOM))

    def test_old_discs_still_count(self):
        """They are only counted once there are too many, and nothing is lost from the count."""
        discs = [self.disc([(0.0, 6.0), (0.66, 4.0)], f"p{n % 20}", 1 + n // 8, good=n % 30 != 3) for n in range(200)]
        older = rank.counted(rank.ways_used(discs[:100]))
        older = rank.counted(rank.ways_used(discs[100:150], older))
        all_of_them, some = self.ways(discs)[0], self.ways(discs[150:], older)[0]
        for key in ("used", "right", "wrong", "people"):
            self.assertEqual(all_of_them[key], some[key])
        self.assertAlmostEqual(all_of_them["score"], some["score"], delta=2)

    def test_who_got_about_the_same(self):
        for scores, count in (([], 0), ([50], 1), ([50, 90], 2), ([5, 100], 2), ([5, 101], 1), ([60, 130], 1),
                              ([60, 120], 2), ([300, 580, 2000], 2), ([10, 20, 400, 700, 45], 3)):
            with self.subTest(scores):
                self.assertEqual(rank.agreeing(scores), count)
        for tried, agree, said in ((0, 0, ""), (1, 1, "Only one person has found this so far"),
                                   (2, 1, "The 2 people who tried it got very different results"),
                                   (2, 2, "Both people who tried it got about the same"),
                                   (4, 4, "All 4 people who tried it got about the same"),
                                   (4, 3, "3 of the 4 people who tried it got about the same"),
                                   (40, 40, "Everyone who tried it got about the same"),
                                   (1200, 1100, "91% of the people who tried it got about the same")):
            with self.subTest(said):
                self.assertEqual(rank.backing({"tried": tried, "agree": agree}), said)

    def test_most_people_agree(self):
        """Their drives and discs differ a bit, and that is not a contradiction."""
        discs = []
        for n in range(30):
            mine, level = self.disc([(0.0, 6.0)], f"p{n}"), math.exp(self.luck.gauss(0, 0.3))
            for stripe in mine["stripes"]:
                stripe["score"] *= level
            discs.append({**mine, "score": mine["score"] * level})
        first = self.ways(discs)[0]
        self.assertEqual(first["tried"], 30)
        self.assertGreater(first["agree"], 26)

    def test_a_few_parts_say_nothing(self):
        """Auto tries another speed here and there."""
        odd = self.disc([(0.0, 6.0)], "a")
        odd["ways"].append({"x": 8.0, "switches": []})
        for stripe in odd["stripes"][:2]:
            stripe["way"] = 1
        ways = {w["name"]: w["tried"] for w in self.ways([odd, self.disc([(0.0, 6.0)], "b")])}
        self.assertEqual(ways, {"6x": 2, "8x": 0})

    def test_words(self):
        way = {"used": 200, "people": 40, "right": 198, "wrong": 2, "score": 47}
        once = {"used": 1, "people": 1, "right": 0, "wrong": 0}
        for changes, said in (
                ({}, "Used 200 times by 40 people, with very good results: error score 47, and 198 of 200 discs were "
                     "right"),
                ({"right": 200, "wrong": 0, "score": 80}, "Used 200 times by 40 people, with good results: error score "
                                                          "80, and every disc was right"),
                ({**once, "score": 150}, "Used once, with a poor result: error score 150"),
                ({"used": 2, "people": 1, "right": 2, "wrong": 0}, "Used twice, with very good results: error score "
                                                                   "47, and every disc was right"),
                ({**once, "right": 1}, "Used once, with a very good result: error score 47, and the disc was right"),
                ({**once, "wrong": 1}, "Used once, with a very good result: error score 47, but the disc was not "
                                       "right")):
            with self.subTest(said):
                self.assertEqual(rank.in_words({**way, **changes}), said)
        for changes, said in (
                ({}, "Used 200 times by 40 people: very good, score 47, 198 of 200 right"),
                ({"right": 200, "wrong": 0}, "Used 200 times by 40 people: very good, score 47, all right"),
                ({"right": 0, "wrong": 0, "score": 80}, "Used 200 times by 40 people: good, score 80"),
                ({**once, "right": 1}, "Used once: very good, score 47, right"),
                ({**once, "wrong": 1}, "Used once: very good, score 47, 0 of 1 right"),
                ({**once, "used": 0}, "Nobody has used it yet. Its score should be about 47")):
            with self.subTest(said):
                self.assertEqual(rank.in_brief({**way, **changes}), said)


class TestQuicker(unittest.TestCase):
    def test_the_same_answers(self):
        """Taking the discs out one by one is only quicker. It does not change anything."""
        luck = random.Random(3)
        for count in (0, 1, 4):
            stripes = learn.flatten([disc(luck, [(0.0, 6.0)], tries=0.6) for _n in range(count)])
            model = learn.Model(stripes, speeds=[8.0, 6.0], extras=[16])
            matrix = model._rules()
            for row in (model.row(s["at"], s["x"], s["bits"], s["disc"]) for s in stripes):
                for i, a in enumerate(row):
                    for j, b in enumerate(row):
                        matrix[i][j] += a * b
            slow, quick = learn._inverse(matrix), model._turned(matrix)
            most = max(abs(v) for line in slow for v in line)
            for one, other in zip(slow, quick):
                for a, b in zip(one, other):
                    self.assertAlmostEqual(a / most, b / most, places=9)


if __name__ == "__main__":
    unittest.main()
