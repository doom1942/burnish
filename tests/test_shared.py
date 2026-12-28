# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Sharing results: what goes out, what is let in, and what comes of it."""

import importlib.util
import json
import math
import os
import random
import shutil
import stat
import subprocess
import sys
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
import inbox  # noqa: E402
from test_burning import WithDisc  # noqa: E402

from burnish import auto, crowd, drive, github, learn, rank, shared, switches, trials, warmth  # noqa: E402

spec = importlib.util.spec_from_file_location("database", HERE.parent / ".github" / "database.py")
database = importlib.util.module_from_spec(spec)
spec.loader.exec_module(database)

DRIVE, CODE = "ASUS SDRW-08D2S-U BA01", "MBIPG101-R05-001"
ABOUT = {"burnish": "0.10.0", "date": "2026-12-23", "drive": DRIVE}
DISC = {"disc": "DVD+R", "code": CODE}
SCORES = {8: 90, 6: 40, 4: 60}


def tune(scores=SCORES, **more):
    """A shared test burn where every speed has the same errors all over the disc."""
    speeds = list(scores)
    return {**ABOUT, **DISC, "test": "tune", "sectors": 2295104, "failed": None,
            "ways": [[float(x), ""] for x in speeds],
            "stripes": [[n % len(speeds), round(1000 * (n + 0.5) / 36), scores[speeds[n % len(speeds)]] + n % 4, 40]
                        for n in range(36)], **more}


def made(parts=((0, 6),), score=48, seed=0, **more):
    """A shared disc whose parts were burned at these speeds, as [(where it starts in thousandths, x)]."""
    luck = random.Random(seed)
    speeds, stripes = list(dict.fromkeys(x for _at, x in parts)), []
    for n in range(16):
        at = round(1000 * (n + 0.5) / 16)
        x = [x for start, x in parts if start <= at][-1]
        worse = {8: 1.2 + max(0, at - 400) / 400, 6: 1 + max(0, at - 650) / 400, 4: 1.12, 2: 1.5}[x]
        stripes.append([speeds.index(x), at, round(score * worse * math.exp(luck.gauss(0, 0.1))), 40])
    return {**ABOUT, "burnish": "0.12.0", **DISC, "test": "disc", "sectors": 2290000, "room": 2295104, "failed": None,
            "ways": [[float(x), ""] for x in speeds], "stripes": stripes, "parts": [[at, float(x)] for at, x in parts],
            "score": round(sum(s[2] for s in stripes) / 16, 1), "verified": True, "warm_up": 10, "auto": True, **more}


def burned(**more):
    return {**ABOUT, **DISC, "test": "burn", "sectors": 2290000, "x": 3.0, "real_x": 2.9, "recipe": False,
            "switches": "a", "warm_up": 0, "careful": False, "quick": True, "score": 82.0, "grade": "Bad",
            "pi_errors": [122.0, 633], "pi_failures": [0.39, 10], **more}


def checked(**more):
    return {**ABOUT, "test": "check", "connection": "USB 1c6b:a223", "mac": "macOS 15.8.3, x86_64",
            "counts": "Lite-On / MediaTek", "works": {"Error counts": True, "Jitter": None, "Cache": False}, **more}


def warmed(**more):
    burns = [[after, *[score + 3 * n for n in range(12)]] for after, score in
             (("rest", 560), ("work", 330), ("warm-up", 340), ("warm-up", 350), ("work", 345), ("rest", 540))]
    return {**ABOUT, "disc": "DVD-RW", "code": "OPTODISCW004", "test": "warmth", "x": 4.0, "rest": 30, "minutes": 10,
            "burns": burns, **more}


def set_up(scores=SCORES, helps=0.75, seed=0, **more):
    """A shared test burn that tried the switches of the drive first. With SmartBurn off there are this many times the
    errors, so that is how the rest of it was burned."""
    luck, burns = random.Random(seed), []
    for bits in trials.order(0x2E):
        keys = switches.keys(bits)
        level = 200 * (helps if "smartburn-off" in keys else 1) * math.exp(luck.gauss(0, 0.05))
        burns.append([",".join(keys), *(round(level * (1 + n / 40)) for n in range(12))])
    data = tune(scores)
    ways = [[x, "smartburn-off"] for x, _keys in data["ways"]]
    return {**data, "disc": "DVD-RW", "code": "OPTODISCW004", "ways": ways,
            "trials": {"x": 8.0, "sectors": 358400, "burns": burns}, **more}


EVERY = (tune, made, burned, checked, warmed, set_up)


BURNS = set_up()["trials"]["burns"]


def form(data):
    """What GitHub makes of the form."""
    text = data if isinstance(data, str) else json.dumps(data)
    return f"### Result\n\nTest burn\nDrive: something\n\n### Data\n\n```json\n{text}\n```"


class TestWhatIsLetIn(unittest.TestCase):
    def test_what_burnish_sends(self):
        for make in EVERY:
            with self.subTest(make.__name__):
                self.assertIsNone(shared.problem_with(make()))
                self.assertEqual(database.read(form(make())), (make(), None))

    def test_nothing_else(self):
        """One thing is wrong with each of these."""
        long, script = "A" * 200, "<script>alert(1)</script>"
        for make, changes in (
                (tune, {"drive": script}), (tune, {"drive": long}), (tune, {"drive": ""}), (tune, {"drive": None}),
                (tune, {"drive": "a|b"}), (tune, {"drive": "a\nb"}), (tune, {"drive": "[x](http://y)"}),
                (tune, {"code": script}), (tune, {"code": "`rm`"}), (tune, {"code": 7}), (tune, {"disc": "DVD-ROM"}),
                (tune, {"disc": "CD"}), (tune, {"date": "2031-01-01"}), (tune, {"date": "yesterday"}),
                (tune, {"test": "quality"}), (tune, {"test": None}), (tune, {"extra": 1}), (tune, {"burnish": "x"}),
                (tune, {"sectors": 5}), (tune, {"sectors": True}), (tune, {"ways": []}), (tune, {"ways": [[8, "z"]]}),
                (tune, {"ways": [[8, ""]] * 30}), (tune, {"stripes": []}), (tune, {"stripes": [[0, 1, 2]] * 9}),
                (tune, {"stripes": [[0, 1, 2, 3.5]] * 9}), (tune, {"stripes": [[9, 1, 2, 3]] * 9}),
                (tune, {"stripes": [[0, 1, 2, 3]] * 900}), (tune, {"failed": 7}), (tune, {"ways": "8"}),
                (made, {"room": 5}), (made, {"sectors": 9_000_000}), (made, {"parts": []}),
                (made, {"parts": [[5, 6.0]]}), (made, {"parts": [[0, 6.0], [0, 6.0]]}),
                (made, {"parts": [[0, 8.0]]}), (made, {"parts": [[0]]}),
                (made, {"verified": "yes"}), (made, {"auto": 1}), (made, {"score": -1}), (made, {"warm_up": None}),
                (made, {"stripes": []}), (made, {"stripes": [[1, 1, 2, 3]] * 9}), (made, {"by": "someone"}),
                (made, {"ways": [[6.0, ""], [6.0, "a"]]}), (made, {"failed": 1}),
                (burned, {"score": float("nan")}), (burned, {"score": -1}), (burned, {"score": "82"}),
                (burned, {"grade": script}), (burned, {"x": 99}), (burned, {"recipe": 1}), (burned, {"switches": "z"}),
                (burned, {"pi_errors": [1]}), (burned, {"warm_up": 1e9}), (burned, {"quick": None}),
                (checked, {"works": {}}), (checked, {"works": {script: True}}), (checked, {"works": {"Cache": 7}}),
                (checked, {"mac": script}), (checked, {"connection": long}), (checked, {"counts": script}),
                (warmed, {"burns": []}), (warmed, {"burns": [["sleep", 1, 2, 3, 4]] * 6}), (warmed, {"rest": 0}),
                (warmed, {"burns": [["rest", 1, 2, 3, 4]] * 6}), (warmed, {"burns": [["rest", 1, 2, 3, "4"]] * 6}),
                (set_up, {"trials": None}), (set_up, {"trials": []}), (set_up, {"trials": {"burns": BURNS}}),
                *((set_up, {"trials": {"x": 8.0, "sectors": 358400, "burns": BURNS, **wrong}}) for wrong in (
                    {"x": 99}, {"x": "8"}, {"sectors": 5}, {"sectors": 9_000_000}, {"burns": BURNS[:3]}, {"extra": 1},
                    {"burns": BURNS * 9}, {"burns": [["z", 1, 2, 3, 4]] * 4}, {"burns": [["a", 1, 2, 3]] * 4},
                    {"burns": [["a", 1, 2, 3, 4.5]] * 4}, {"burns": [[7, 1, 2, 3, 4]] * 4}, {"burns": [[]] * 4},
                    {"burns": [["", 1, 2, 3, -4]] * 4})),
                (made, {"trials": {"x": 8.0, "sectors": 358400, "burns": BURNS}})):
            with self.subTest(test=make.__name__, changes=str(changes)[:80]):
                self.assertIsNotNone(shared.problem_with({**make(), **changes}))
        for data in (None, [], "text", 7, {}, {"test": "tune"}, {"test": []}):
            self.assertIsNotNone(shared.problem_with(data))
        for make in EVERY:
            for name in make():
                data = make()
                del data[name]
                with self.subTest(test=make.__name__, missing=name):
                    self.assertEqual(shared.problem_with(data) is None, name == "trials")

    def test_what_is_not_a_form(self):
        for body in (None, "", "hello", "### Data\n\n_No response_", "### Data\n\n```json\n\n```", form("{"),
                     form("NaN"), form("[" * 5000 + "]" * 5000), form("{}")):
            with self.subTest(str(body)[:40]):
                self.assertIsNotNone(database.read(body)[1])


class TestTogether(unittest.TestCase):
    def test_test_burns_of_the_same_kind_add_up(self):
        data = shared.combine([tune(), tune({8: 85, 6: 44, 4: 61}, date="2026-12-24"), tune(code="OTHER-000-000"),
                               tune(code=None)])
        self.assertEqual([(k["code"], k["tests"], k["best"]["x"]) for k in data["kinds"]],
                         [(CODE, 2, 6.0), ("OTHER-000-000", 1, 6.0)])
        self.assertEqual((data["kinds"][0]["date"], data["results"]), ("2026-12-24", 4))
        self.assertEqual(data["kinds"][0]["verdict"]["title"], "Burns best at 6x")

    def test_a_switch_that_helps(self):
        """It is part of the best way, if enough people have seen that it helps."""
        (kind,) = shared.combine([set_up(by="aaa"), set_up(by="bbb", seed=1)])["kinds"]
        self.assertEqual((kind["best"]["name"], kind["tests"], kind["people"]), ("6x with SmartBurn off", 2, 2))
        self.assertEqual(kind["best"]["switches"], ["smartburn-off"])
        self.assertEqual((kind["options"][0]["tried"], kind["options"][0]["agree"]), (2, 2))
        self.assertIn("With SmartBurn off, there are 2", kind["verdict"]["reason"])
        others = auto.Others({**kind, "same": True, "sure": True})
        self.assertEqual((sorted(others.curves), others.switches), ([4.0, 6.0, 8.0], switches.named(["smartburn-off"])))
        (kind,) = shared.combine([set_up(by="aaa", helps=1)])["kinds"]
        self.assertEqual(kind["best"]["switches"], [])
        text = database.tables(shared.combine([set_up(by="aaa")]), "2026-12-23")
        self.assertIn(f"| DVD-RW | `OPTODISCW004` | {DRIVE} | 6x with SmartBurn off | 4", text)

    def test_burns(self):
        data = shared.combine([burned(), burned(score=90.0), burned(score=175.0), burned(switches=""), burned(x=8.0)])
        self.assertEqual(
            [(b["x"], b["switches"], b["burns"], b["score"], b["best"], b["worst"]) for b in data["burns"]],
            [(3.0, "", 1, 82.0, 82.0, 82.0), (3.0, "a", 3, 90.0, 82.0, 175.0), (8.0, "a", 1, 82.0, 82.0, 82.0)])

    def test_drives(self):
        data = shared.combine([checked(), checked(works={"Error counts": False}, connection="USB 152e:2571"), warmed()])
        (about,) = data["drives"]
        self.assertEqual((about["checks"], about["connections"]), (2, ["USB 152e:2571", "USB 1c6b:a223"]))
        self.assertEqual(about["works"], {"Error counts": [1, 1], "Cache": [0, 1]})
        self.assertEqual((about["warm_up"]["helps"], about["warm_up"]["minutes"]), (True, 10))

    def test_the_tables(self):
        text = database.tables(shared.combine([tune(), burned(), checked(), warmed()]), "2026-12-23")
        for line in ("4 results so far, the last one from 2026-12-23.",
                     f"| DVD+R | `{CODE}` | {DRIVE} | 6x | 41 | nobody else has tried it yet | 0 |  | 4x (+48%), "
                     "8x (+121%) |",
                     f"| {DRIVE} | USB 1c6b:a223 | Lite-On / MediaTek | yes | no | helps | 1 |"):
            self.assertIn(line, text)
        alone = database.tables(shared.combine([burned()]), "2026-12-23")
        self.assertIn(f"| DVD+R | `{CODE}` | {DRIVE} | 3x with switch A on | 82 | 1 |", alone)
        data = shared.combine([burned()])               # and by its real name once a drive like it has shown that
        data["drives"].append({
            "drive": DRIVE.rsplit(" ", 1)[0] + " ZZ99", "connections": [], "counts": None, "works": {}, "warm_up": None,
            "checks": 0, "made_by": "Lite-On", "burns": [], "buffer_kb": 384, "switches": ["a"],
            "signs": {"a": {"is": "hypertuning", "drives": 3}}, "not_known": [],
            "slower": {"OPTODISCW004": {"slowest": 3.0, "works": [2.0, 1.0], "drives": 1},
                       "OTHER1": {"slowest": 2.0, "works": [], "drives": 4}}})
        text = database.tables(data, "2026-12-23")
        self.assertIn(f"| {DRIVE} | 3x with HyperTuning on | 82 | 1 |", text)
        self.assertIn("| Lite-On |  | 384 KB | HyperTuning (a, 3 drives) | "
                      "`OPTODISCW004` at 2x and 1x, `OTHER1` not below 2x |  |", text)
        self.assertIn("Nobody has shared a disc yet", database.tables(shared.combine([]), "2026-12-23"))
        even = shared.combine([tune({8: 50, 6: 50, 4: 50})])
        self.assertIn(f"| {DRIVE} | 8x (nothing to compare) | ", database.tables(even, "2026-12-23"))
        used = shared.combine([made(by=f"p{n}", seed=n, verified=n != 3) for n in range(5)])
        self.assertIn(f"| {DRIVE} | 6x | 55 | 5 of 5 | 5 | 4 of 5 |", database.tables(used, "2026-12-23"))
        apart = shared.combine([made(by="p1", score=20), made(by="p2", score=300)])
        self.assertRegex(database.tables(apart, "2026-12-23"), r"\| 6x \| \d+ \| none of 2 \| 2 \|")

    def test_who_got_the_same(self):
        """Every burn and test burn says something about each speed in it, and nobody counts twice."""
        said = [made(by="aaa", seed=1), made(by="aaa", seed=2), made(by="bbb", seed=3, score=60),
                tune(by="ccc"), made(by="ddd", seed=4, score=400)]
        (kind,) = shared.combine(said)["kinds"]
        self.assertEqual((kind["people"], kind["who"]), (4, ["aaa", "bbb", "ccc", "ddd"]))
        first = kind["options"][0]
        self.assertEqual((first["name"], first["tried"], first["agree"]), ("6x", 4, 3))
        self.assertEqual([who for who, _score in first["each"]][-1], "ddd")
        self.assertGreater(first["each"][-1][1], 300)
        self.assertEqual({way["name"]: way["tried"] for way in kind["options"][1:]}, {"4x": 1, "8x": 1})
        many = shared.combine([made(by=f"{n:03x}", seed=n) for n in range(rank.EACH + 2)])["kinds"][0]
        self.assertEqual((many["options"][0]["tried"], "each" in many["options"][0], "who" in many), (12, False, False))

    def test_half_a_disc_says_as_much(self):
        """There are fewer errors near the middle, whoever has burned it."""
        half = made(by="bbb", seed=3)
        half["stripes"] = half["stripes"][:8]
        (kind,) = shared.combine([made(by="aaa", seed=1), half])["kinds"]
        (_one, less), (_two, more) = kind["options"][0]["each"]
        self.assertLess(more / less, 1.25)

    def test_one_warm_up_test_for_each(self):
        cold = [["rest", *[300] * 12], ["work", *[300] * 12], ["warm-up", *[300] * 12]] * 2
        said = [warmed(by="aaa"), *(warmed(by="bbb", burns=cold, date=f"2026-12-{day}") for day in (20, 21, 22)),
                warmed(by="ccc")]
        (row,) = shared.combine(said)["drives"]
        self.assertEqual((row["warm_up"]["tests"], row["warm_up"]["helps"]), (3, True))


class TestAdding(unittest.TestCase):
    def issue(self, number, data, by="U_1", day="2026-12-23"):
        return {"number": number, "body": form(data), "author": {"id": by, "login": "someone"}, "labels": [],
                "createdAt": f"{day}T10:00:00Z"}

    def test_what_goes_in(self):
        old = [{"by": "U_1", "day": "2026-12-01", "data": tune()}]
        fresh, refused = database.add([self.issue(2, burned()), self.issue(3, tune()), self.issue(4, burned()),
                                       self.issue(5, {"test": "tune"})], old)
        self.assertEqual(list(fresh), [2])
        self.assertEqual({n: "already in" in why for n, why in refused.items()}, {3: True, 4: True, 5: False})

    def test_nobody_can_flood_it(self):
        waiting = [self.issue(n, burned(score=float(n))) for n in range(1, 41)]
        waiting += [self.issue(n, burned(score=float(n)), by="U_2") for n in range(41, 43)]
        fresh, refused = database.add(waiting, [])
        self.assertEqual((len(fresh), len(refused)), (database.A_DAY + 2, 40 - database.A_DAY))
        many = [{"by": "U_1", "day": "2026-01-01", "data": burned(score=float(n))} for n in range(database.AGAIN)]
        self.assertEqual(database.add([self.issue(99, burned())], many)[0], {})
        self.assertEqual(list(database.add([self.issue(99, burned(code="OTHER-000-000"))], many)[0]), [99])


class TestStore(WithDisc):
    """What is kept of the results that Burnish leaves in the inbox."""

    def store(self):
        return database.Store(self.folder)

    def sent(self, *results, who=1, by="ab" * 8):
        """A comment, as someone has left it."""
        return who, [{"by": by, **data} for data in results]

    def written(self):
        return json.loads(Path(self.folder, "burnish.json").read_text("utf-8"))

    def test_from_the_inbox_to_the_database(self):
        store = self.store()
        found = [self.sent(made(), made(seed=1)), self.sent(checked(), warmed(), tune(code="OTHER"))]
        self.assertEqual(store.take(found, "2027-01-01"), 5)
        Path(self.folder, "state.json").write_text("{}")            # version 0.12.0 had this
        store.write("2027-01-01", 36)
        data = self.written()
        self.assertEqual((data["results"], len(data["kinds"]), len(data["drives"]), data["inbox"]), (5, 2, 1, 36))
        self.assertEqual((data["kinds"][0]["burns"], data["kinds"][0]["people"]), (2, 1))
        names = sorted(path.name for path in Path(self.folder, "kinds").iterdir())
        self.assertEqual(len(names), 3)
        self.assertRegex(names[1], r"^ASUS-SDRW-08D2S-U-BA01-DVD\+R-MBIPG101-R05-001-[0-9a-f]{6}\.json$")
        self.assertEqual(len(self.store().everything()), 5)
        self.assertFalse(Path(self.folder, "state.json").exists())

    def test_what_does_not_go_in(self):
        store = self.store()
        wrong = [{**made(), "by": "someone"}, {**made(), "by": None}, {**made(), "score": -1}, {**made(), "extra": 1}]
        found = [(1, [self.sent(w)[1][0] for w in wrong]), *((1, w) for w in (None, [], "text", 7, {}, [None, 7]))]
        self.assertEqual((store.take(found, "2027-01-01"), store.everything()), (0, []))
        same = [self.sent(made(), made()), self.sent({**made(), "burnish": "0.13.0"}), self.sent(made(), by="cd" * 8),
                self.sent(made(), who=2)]
        self.assertEqual(store.take(same, "2027-01-01"), 2)         # someone else can have had the same
        self.assertEqual(store.take(same, "2027-01-02"), 0)
        store.reports = {7: {"by": "MDQ6VXNlcjE=", "day": "2026-12-23", "data": made(seed=7)}}
        self.assertEqual(store.take([self.sent(made(seed=7))], "2027-01-02"), 0)    # it came with a form already
        with mock.patch.object(database, "AT_ONCE", 3):
            self.assertEqual(store.take([self.sent(*(made(seed=n) for n in range(10, 20)))], "2027-01-03"), 3)

    def test_nobody_can_tell_who_it_was(self):
        """The part that says who it was could be any of thousands of accounts. No one can pass for someone else."""
        store, what = self.store(), (DRIVE, "DVD+R", CODE)
        store.take([self.sent(made(), who=583231)], "2027-01-01")
        (kept,) = store.everything()
        self.assertRegex(kept["by"], r"^[0-9a-f]{16}$")
        self.assertNotIn(kept["by"], ("ab" * 8, database.bound(583231, "", what), database.bound("", "ab" * 8, what)))
        self.assertEqual(database.person(kept), crowd.person(583231, *what))
        others = sum(crowd.person(n, *what) == database.person(kept) for n in range(200_000))
        self.assertGreater(others, 20)                              # GitHub has far more of them than that
        store.take([self.sent(made(seed=1), who=583231), self.sent(made(seed=2), who=2, by=kept["by"])], "2027-01-01")
        self.assertEqual([r["by"] == kept["by"] for r in store.everything()], [True, True, False])
        self.assertNotEqual(crowd.person(583231, *what), crowd.person(583231, DRIVE, "DVD-R", CODE))

    def test_one_account_is_one_person(self):
        """On however many Macs, and whatever a program sends that somebody has changed."""
        store = self.store()
        store.take([self.sent(made(seed=n), who=7, by=f"{n:016x}") for n in range(6)], "2027-01-01")
        store.take([self.sent(made(seed=9), who=8)], "2027-01-01")
        store.write("2027-01-01")
        (kind,) = self.written()["kinds"]
        first = kind["options"][0]
        self.assertEqual((kind["people"], first["used"], first["people"], first["tried"], first["agree"]),
                         (2, 7, 2, 2, 2))
        # Those who have filled in a form are people too, and one of them is also in the app
        for name, number in (("MDQ6VXNlcjU4MzIzMQ==", 583231), ("U_kgDOAAjmRw", 583239), ("someone", "someone")):
            self.assertEqual(database._number(name), number)
        store.reports = {n: {"by": by, "day": "2027-01-01", "data": made(seed=n)}
                         for n, by in ((5, "MDQ6VXNlcjc="), (6, "U_kgDOAAjmRw"), (7, "someone"))}
        store.write("2027-01-01")
        self.assertEqual(self.written()["kinds"][0]["people"], 4)

    def test_taking_it_all_back(self):
        store, secret, other = self.store(), "12" * 16, "34" * 16

        def of(secret, who):
            day = {"date": f"2026-12-{secret[:2]}" if secret < "3" else "2026-12-20"}
            results = [made(**day), made(seed=1, **day), made(code="OTHER", **day), checked(**day), warmed(**day)]
            return who, [{"by": shared.mark(secret, data), **data} for data in results]
        self.assertEqual(store.take([of(secret, 1), of(other, 1), of(secret, 2)], "2027-01-01"), 15)
        for who, wish in ((1, "56" * 16), (3, secret), (1, 7), (1, None), (1, secret[:-1])):    # none is theirs
            store.take([(who, {"take_back": wish})], "2027-01-01")
            self.assertEqual(len(store.everything()), 15)
        store.take([(1, {"take_back": secret})], "2027-01-01")
        self.assertEqual(len(store.everything()), 10)
        store.take([(1, {"take_back": other}), (2, {"take_back": secret}), of("78" * 16, 1)], "2027-01-01")
        self.assertEqual(len(store.everything()), 5)                # and starting anew works
        store.take([(1, {"take_back": "78" * 16})], "2027-01-01")
        self.assertEqual(store.kinds, {})

    def test_old_ones_are_only_counted(self):
        store = self.store()
        with mock.patch.multiple(database, KEPT=20, AGAIN=6):
            people = [f"{n:016x}" for n in range(8)]
            found = [self.sent(made(seed=n, verified=n != 5), who=n % 8, by=people[n % 8]) for n in range(64)]
            for n in range(0, 64, 16):
                store.take(found[n:n + 16], "2027-01-01")
        self.assertEqual(len(store.everything()), 20)
        store.write("2027-01-01")
        self.store().write("2027-01-02")                            # nothing is lost by reading it again
        data = self.written()
        (kind,) = data["kinds"]
        first = kind["options"][0]
        self.assertEqual((data["results"], kind["burns"], kind["people"]), (64, 64, 8))
        self.assertEqual([first[k] for k in ("name", "used", "right", "wrong", "people")], ["6x", 64, 63, 1, 8])


FAKE_GH = f"""#!{sys.executable}
import json, os, sys
folder = os.environ["GH_FOLDER"]
if sys.argv[1:3] == ["issue", "list"]:
    label = sys.argv[sys.argv.index("--label") + 1]
    issues = json.load(open(os.path.join(folder, "issues.json")))
    print(json.dumps([i for i in issues if label in [l["name"] for l in i["labels"]]]))
elif sys.argv[1:4] == ["api", "--paginate", "--slurp"]:
    assert sys.argv[4] == "repos/{{owner}}/{{repo}}/issues/36/comments?per_page=100", sys.argv
    print(open(os.path.join(folder, "comments.json")).read())
else:
    with open(os.path.join(folder, "said"), "a") as f:
        f.write(json.dumps(sys.argv[1:]) + "\\n")
"""


class TestTheWorkflow(WithDisc):
    """The program that the Database workflow runs, with a GitHub of our own."""

    def setUp(self):
        super().setUp()
        tool = Path(self.folder, "gh")
        tool.write_text(FAKE_GH, "utf-8")
        tool.chmod(tool.stat().st_mode | stat.S_IXUSR)
        self.origin, self.copy = Path(self.folder, "origin"), Path(self.folder, "copy")
        for command in (("init", "-q", "--bare", "-b", "database", self.origin),
                        ("clone", "-q", self.origin, self.copy)):
            subprocess.run(["git", *command], check=True, capture_output=True)
        self.use(PATH=self.folder + os.pathsep + os.environ["PATH"], GH_FOLDER=self.folder)

    def run_it(self, issues, comments=()):
        """Have it go through these issues: {number: (data, names of labels)}, and through what is in the inbox, as
        [(who, text)]. Returns what it said."""
        found = [{"id": 100 + n, "user": who and {"id": who}, "body": text} for n, (who, text) in enumerate(comments)]
        Path(self.folder, "comments.json").write_text(json.dumps([found[:2], found[2:]]), "utf-8")
        Path(self.folder, "issues.json").write_text(json.dumps([
            {"number": n, "body": form(data), "author": {"id": f"U_{n}", "login": "someone"},
             "labels": [{"name": label} for label in labels], "createdAt": "2026-12-23T10:00:00Z"}
            for n, (data, labels) in issues.items()]), "utf-8")
        said = Path(self.folder, "said")
        said.unlink(missing_ok=True)
        with mock.patch("builtins.print"):
            database.main(self.copy)
        return [json.loads(line) for line in said.read_text("utf-8").splitlines()] if said.exists() else []

    def git(self, *args):
        return subprocess.run(["git", "-C", self.origin, *args], capture_output=True, text=True).stdout

    def pushed(self, name):
        return self.git("show", f"database:{name}")

    def commits(self):
        return self.git("log", "--format=%s", "database").splitlines()

    def test_from_the_form_to_the_database(self):
        said = self.run_it({7: (tune(), ["shared result"]), 8: ("nonsense", ["shared result"]),
                            9: (warmed(), ["shared result"])})
        self.assertEqual([" ".join(s[1:3]) for s in said],
                         ["comment 7", "close 7", "comment 9", "close 9", "comment 8", "close 8"])
        self.assertIn("Thank you", said[0][4])
        self.assertIn("cannot be read", said[4][4])
        self.assertEqual(self.commits(), ["Shared results: #7, #9"])
        self.assertEqual(json.loads(self.pushed("burnish.json"))["results"], 2)
        self.assertIn(CODE, self.pushed("README.md"))
        # Nothing new, so nothing changes, on whatever day that is
        with mock.patch.object(database.time, "strftime", return_value="2027-01-31"):
            self.assertEqual(self.run_it({}), [])
        self.assertEqual(len(self.commits()), 1)
        # Someone wants theirs back
        self.assertEqual(self.run_it({7: (tune(), ["shared result", "withdrawn"])}), [])
        self.assertEqual(json.loads(self.pushed("burnish.json"))["kinds"], [])
        self.assertEqual((self.pushed("reports/7.json"), bool(self.pushed("reports/9.json"))), ("", True))

    def test_from_the_inbox_to_the_database(self):
        """Only what Burnish has left there is taken, and then it is gone."""
        here = {36: (None, ["inbox"])}
        letter = shared._letter("A burn", [{"by": "ab" * 8, **made(seed=n)} for n in range(3)])
        left = [(1, letter), (2, "What is this?"), (3, "### Data\n\nnot today"), (None, letter), (1, None)]
        said = self.run_it(here, left)
        self.assertEqual(said, [["api", "--method", "DELETE", f"repos/{{owner}}/{{repo}}/issues/comments/{n}"]
                                for n in (100, 102, 103)])
        data = json.loads(self.pushed("burnish.json"))
        self.assertEqual((data["results"], data["inbox"], self.commits()), (6, 36, ["Shared results: 6 from Burnish"]))
        self.assertEqual(self.run_it(here), [])
        self.assertEqual(len(self.commits()), 1)
        self.run_it(here, [(1, shared._letter("Please", {"take_back": "0" * 32}))])
        self.assertEqual(len(self.commits()), 1)                    # nobody has that secret

    def test_burnish_goes_by_it(self):
        """A drive that has never made a test burn burns the way that others have found."""
        name = "ASUS SDRW-08D2S-U FAKE"
        self.run_it({1: (tune(drive=name, code="FAKEDISC-R01-001"), ["shared result"]),
                     2: (warmed(drive=name, minutes=1), ["shared result"])})
        mine = os.path.join(self.folder, "mine")
        self.put_in("dvd+r", BURNISH_RESULTS=mine, BURNISH_DATABASE=(self.copy / "burnish.json").as_uri())
        self.be_signed_in()
        self.assertIn("no copy of the database", self.cli("database")[1])
        self.assertEqual(self.cli("database", "--update-if-old")[0], 0)
        self.assertNotIn("Fetched", self.cli("database", "--update-if-old")[1])
        out = self.cli("database", "R01")[1]
        self.assertIn("DVD+R FAKEDISC-R01-001 in ASUS SDRW-08D2S-U FAKE: 6x\n    6x: Only tried in test burns", out)
        self.assertNotIn("Drives", out)
        self.assertIn("What others have found with the same drive: Burns best at 6x", self.cli("info")[1])
        self.assertEqual(crowd.warm_up(name)["from"], "others")
        code, out, _err = self.burn("--speed", "best", "--no-warm-up", "--after", "none")
        self.assertEqual(code, 0)
        self.assertIn("is what others have found with the same drive.", out)
        self.assertIn("at up to 6x", out)
        # and it says what others have done, to choose from
        told = json.loads(self.cli("info", "--shared", "--events")[1].splitlines()[-1])
        self.assertEqual([w["name"] for w in told["ways"]], ["6x", "4x"])       # this drive offers no 8x
        self.assertIn("Only tried in test burns so far", told["ways"][0]["said"])
        self.assertIn("What others have found with the same drive: Burns best at 6x", told["auto"]["lesson"])
        with mock.patch.object(crowd, "load", return_value={"kinds": [{"drive": name, "disc": "DVD+R"}, None, 7]}):
            self.assertIsNone(crowd.best_known(name, {"type": "DVD+R", "manufacturer_code": "FAKEDISC-R01-001"}))

    def test_only_what_the_drive_can_do(self):
        """Whatever the database says, a burn only gets speeds that the drive offers, in a sensible order."""
        disc = {"type": "DVD+R", "manufacturer_code": CODE}
        recipes = (([[0.0, 8.0], [0.4797, 6.0]], True), ([[0.0, 16.0], [0.5, 6.0]], False), ([["a", 8.0]], False),
                   ([[0.1, 8.0], [0.5, 6.0]], False), ([[0.0, 8.0], [0.5, 6.0], [0.4, 8.0]], False),
                   ([[0.0, 8.0], [1.2, 6.0]], False))
        for best, good in (({}, True), ({"x": 16.0}, False), ({"switches": ["everything"]}, False),
                           *(({"recipe": recipe}, good) for recipe, good in recipes)):
            kind = {"drive": DRIVE, **DISC, "best": {"x": 6.0, "switches": [], **best}}
            with self.subTest(best), mock.patch.object(crowd, "load", return_value={"kinds": [kind]}), \
                    mock.patch.object(crowd.writer, "offered_speeds", return_value=[(8.0, 11080), (6.0, 8310)]):
                self.assertEqual(bool(crowd.best_known(DRIVE, disc)), good)

    def test_another_firmware(self):
        """The same model says something too, as long as nobody has the same firmware."""
        disc = {"type": "DVD+R", "manufacturer_code": CODE}

        def kind(firmware, x, **more):
            way = {"x": x, "switches": [], "name": f"{x:g}x"}
            return {"drive": f"ASUS SDRW-08D2S-U {firmware}", **DISC, "best": way, "tests": 0, "burns": 5, "options": [
                {**way, "used": 5, "people": 3, "right": 0, "wrong": 0, "score": 50, "more": 0, "tried": 3,
                 "agree": 3}],
                    "ways": [{"x": x, "switches": [], "curve": [50, 60, 70]}], **more}
        older, common, other = kind("AA00", 8.0), kind("AS02", 6.0, burns=40), kind("X", 8.0, drive="ASUS OTHER BA01")
        for kinds, x, same in (([older, common, other], 6.0, False), ([common, kind("BA01", 4.0, burns=1)], 4.0, True),
                               ([other], None, None)):
            with self.subTest(x), mock.patch.object(crowd, "load", return_value={"kinds": kinds}), \
                    mock.patch.object(crowd.writer, "offered_speeds",
                                      return_value=[(8.0, 11080), (6.0, 8310), (4.0, 5540)]):
                found = crowd.found(DRIVE, disc)
                self.assertEqual(found and (found["best"]["x"], found["same"]), x and (x, same))
                self.assertEqual([(w["x"], w["same"]) for w in crowd.ways(DRIVE, disc)], [(x, same)] if x else [])
                if found:
                    self.assertEqual(" and another firmware" in crowd.with_what(found), not same)
                    self.assertEqual(auto.Others(found).near, auto.NEARLY if same else auto.ROUGHLY)

    def test_a_download_that_goes_wrong(self):
        mine, bad = os.path.join(self.folder, "mine"), Path(self.folder, "bad.json")
        for text in ("", "<html>", '{"format": 99}', '{"format": 1}'):
            bad.write_text(text, "utf-8")
            self.use(BURNISH_RESULTS=mine, BURNISH_DATABASE=bad.as_uri())
            self.be_signed_in()
            with self.subTest(text):
                code, _out, err = self.cli("database", "--update")
                self.assertEqual(code, 1)
                self.assertRegex(err, "the database could not be (read|fetched)")
                self.assertIsNone(crowd.load())
        self.use(BURNISH_RESULTS=mine, BURNISH_DATABASE="http://localhost:9/nothing")
        self.assertIn("could not be fetched", self.cli("database", "--update")[2])


class TestCrowd(WithDisc):
    """What others have found, for someone who has signed in, and whether it is right for their drive."""
    ME = 583231

    def setUp(self):
        super().setUp()
        self.use(BURNISH_RESULTS=self.folder, BURNISH_KEYCHAIN=os.path.join(self.folder, "keychain"))
        self.be_signed_in(self.ME)
        self.live = {"type": "DVD+R", "manufacturer_code": CODE}
        patcher = mock.patch.object(crowd.writer, "offered_speeds",
                                    return_value=[(8.0, 11080), (6.0, 8310), (4.0, 5540)])
        patcher.start()
        self.addCleanup(patcher.stop)

    def there(self, *reports):
        """Have a database made of these."""
        Path(crowd.file()).write_text(json.dumps(shared.combine(reports)), "utf-8")

    def found(self):
        return crowd.found(DRIVE, self.live)

    def mine(self, **more):
        return made(by=crowd.person(self.ME, DRIVE, "DVD+R", CODE), **more)

    @staticmethod
    def record(data):
        """A result of this Mac, as it is when it is done."""
        record = shared.as_test(data)
        if record["test"] == "tune":
            record["learned"] = learn.work_out([record])
        return record

    def test_only_for_people_who_have_signed_in(self):
        self.there(made(by="aaa"), made(by="bbb", seed=1))
        self.assertTrue(self.found())
        self.assertIn("in ASUS SDRW-08D2S-U BA01: 6x", self.cli("database")[1])
        crowd.keep(account=None, id=None)
        self.assertEqual((crowd.load(), self.found(), crowd.ways(DRIVE, self.live), crowd.warm_up(DRIVE)),
                         (None, None, [], None))
        self.assertIn("What others have found is for people who have signed in", self.cli("database")[1])
        self.assertEqual(json.loads(self.cli("database", "--json")[1]), None)
        self.assertIn("burnish sign-in", self.cli("database", "--update")[2])
        self.assertFalse(Path(crowd.file()).exists())               # a copy from before anybody had to sign in
        code, out, _err = self.cli("database", "--update-if-old", "--events")
        self.assertEqual((code, json.loads(out)["database"], json.loads(out)["fetched"]), (0, None, False))

    def test_signing_out_takes_it_away(self):
        self.there(made(by="aaa"))
        self.assertIn("is gone from this computer", self.cli("sign-out")[1])
        self.assertFalse(Path(crowd.file()).exists())

    def test_nobody_is_others_to_themselves(self):
        self.there(self.mine(), self.mine(seed=1))
        self.assertIsNone(self.found())
        self.assertEqual(crowd.ways(DRIVE, self.live), [])
        self.there(self.mine(), made(by="aaa", seed=1, parts=((0, 2),), score=90))
        self.assertIsNone(self.found(), "nobody else has tried the best way")
        self.there(self.mine(), made(by="aaa", seed=1, score=70))
        found = self.found()
        (score,) = found["options"][0]["each"]
        self.assertGreater(score, 60)
        self.assertEqual((found["options"][0]["tried"], found["sure"]), (1, False))
        self.assertIn("Only one person has found this so far.", crowd.in_words(found))
        self.there(self.mine(), made(by="aaa", seed=1), made(by="bbb", seed=2))
        self.assertTrue(self.found()["sure"])
        self.assertEqual(crowd.ways(DRIVE, self.live)[0]["backing"], "Both people who tried it got about the same")
        self.there(*(made(by=f"{n:03x}", seed=n) for n in range(15)))
        self.assertEqual((self.found()["options"][0]["tried"], self.found()["sure"]), (15, True))

    def test_one_person_alone_is_a_hint(self):
        """However many discs that person has burned."""
        self.there(*(made(by="aaa", seed=n) for n in range(9)))
        others = auto.Others(self.found())
        self.assertEqual((others.discs, others.sure, others.are_enough, others.near), (9, False, False, auto.ROUGHLY))
        self.there(*(made(by=f"aa{n % 2}", seed=n) for n in range(9)))
        others = auto.Others(self.found())
        self.assertEqual((others.sure, others.are_enough, others.near), (True, True, auto.NEARLY))
        self.there(made(by="aaa"), made(by="bbb", score=300))
        self.assertFalse(auto.Others(self.found()).sure)            # two who say different things

    def test_a_disc_next_to_those_of_others(self):
        self.there(made(by="aaa"), made(by="bbb", seed=1))
        for score, holds, title in ((50, True, "The same as others got"), (180, False, "Worse than others got"),
                                    (4, True, "The same as others got")):
            with self.subTest(score):
                said = crowd.beside(self.found(), self.record(made(seed=5, score=score)))
                self.assertEqual((said["holds"], said["title"], said["name"]), (holds, title, "6x"))
                self.assertAlmostEqual(said["theirs"], 55, delta=4)
                self.assertTrue(said["text"].startswith(
                    f"2 others with the same drive got about {said['theirs']} this way"))
        self.there(made(by="aaa", score=250))
        self.assertIn("so that is usual for these discs in a drive like yours",
                      crowd.beside(self.found(), self.record(made(seed=5, score=260)))["text"])
        said = crowd.beside(self.found(), self.record(made(seed=5)))
        self.assertEqual((said["title"], said["holds"]), ("Better than others got", True))
        self.assertTrue(said["text"].startswith("Someone else with the same drive got about 2"))
        # A disc that is half empty is compared with half a disc
        half = made(seed=5)
        half["stripes"] = half["stripes"][:8]
        half["score"] = sum(s[2] for s in half["stripes"]) / 8
        self.there(made(by="aaa"), made(by="bbb", seed=1))
        said = crowd.beside(self.found(), self.record(half))
        self.assertLess(said["theirs"], 54)
        self.assertEqual(said["mine"], round(half["score"]))

    def test_a_way_that_nobody_else_has_tried(self):
        self.there(made(by="aaa"), self.mine(parts=((0, 4),)))
        self.assertIsNone(crowd.beside(self.found(), self.record(made(parts=((0, 4),)))))
        self.assertIsNone(crowd.beside(None, self.record(made())))
        broken = {**made(), "failed": 0, "score": None, "verified": None, "stripes": []}
        self.assertIsNone(crowd.beside(self.found(), self.record(broken)))

    def test_what_auto_burned(self):
        """It is compared with the way that most of it was burned in."""
        self.there(made(by="aaa", parts=((0, 6), (660, 4))), made(by="bbb", parts=((0, 6), (650, 4)), seed=1),
                   made(by="ccc", parts=((0, 4),), seed=2))
        said = crowd.beside(self.found(), self.record(made(parts=((0, 6), (200, 8), (300, 6), (640, 4)), seed=5)))
        self.assertTrue(said["name"].startswith("6x, then 4x from "), said)
        self.assertTrue(said["holds"])

    def test_checking_it_with_a_test_burn(self):
        self.there(made(by="aaa", score=40))
        said = crowd.beside(self.found(), self.record(tune()))
        self.assertEqual((said["title"], said["holds"]), ("Right for your drive too", True))
        self.assertRegex(said["text"], r"^Someone else with the same drive got about 4\d at 6x, and you got 41\.$")
        crowd.keep(on=True)
        self.assertIn("that is confirmed", crowd.beside(self.found(), self.record(tune()))["text"])
        said = crowd.beside(self.found(), self.record(tune({8: 400, 6: 300, 4: 350})))
        self.assertEqual((said["title"], said["holds"]), ("Not right for your drive", False))
        self.assertIn("and you got 30", said["text"])
        said = crowd.beside(self.found(), self.record(tune({8: 90, 6: 60, 4: 30})))     # as good, but not the best
        self.assertEqual((said["title"], said["holds"]), ("Not right for your drive", False))
        self.assertRegex(said["text"], r"found that 6x is best\. In your drive 4x leaves (49|5\d)% fewer errors, so ")

    def test_a_database_that_makes_no_sense(self):
        """It can say anything, and a burn has to go on all the same."""
        self.there(made(by="aaa"), made(by="bbb", seed=1))
        good, record = self.found(), self.record(made(seed=5))
        for changes in ({"options": [{}]}, {"options": [None]}, {"ways": []}, {"ways": [{"x": 6.0}]}, {"options": []},
                        {"ways": [{"x": 6.0, "switches": [], "curve": ["a", 7]}]}):
            with self.subTest(changes):
                self.assertIsNone(crowd.beside({**good, **changes}, record))


class TestSharing(WithDisc):
    """From a result on this Mac to what others get to see."""
    SIZE = 12_000_000

    def setUp(self):
        super().setUp()
        for patcher in (mock.patch.multiple(shared, SMALLEST=100, FASTEST=1000),
                        mock.patch.multiple(warmth, SIZE=2048, SAMPLE=128, PLACES=8)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def share(self, test):
        """What comes out at the other end."""
        path = next(p for p in reversed(self.paths(".json")) if f"-{test}-" in p)
        code, out, err = self.cli("share", path)
        self.assertEqual((code, err), (0, ""))
        link = out.splitlines()[-1]
        self.assertLess(len(link), shared.LONGEST)
        fields = urllib.parse.parse_qs(urllib.parse.urlsplit(link).query)
        self.assertEqual(fields["template"], ["share.yml"])
        self.assertIn(fields["result"][0], out)
        data, problem = database.read(form(fields["data"][0]))
        self.assertIsNone(problem)
        for private in (self.folder, "image.iso", os.path.basename(path)):
            self.assertNotIn(private, link)
        return data, fields["title"][0]

    def test_a_burn(self):
        self.put_in("dvd+r", FAKE_LASER="speed")
        with mock.patch.multiple(learn, PIECE=2048, SETTLES=256, SMALLEST=512):
            wanted = ("--speed", "4", "--switches", "a,smartburn-off", "--after", "quick", "--compare")
            self.assertEqual(self.burn(*wanted)[0], 0)
        data, title = self.share("burn")
        self.assertEqual(title, "Shared: burn of DVD+R FAKEDISC-R01-001 in ASUS SDRW-08D2S-U FAKE")
        self.assertEqual((data["ways"], data["parts"]), ([[4.0, "smartburn-off,a"]], [[0, 4.0]]))
        self.assertEqual((data["verified"], data["failed"], data["auto"]), (True, None, False))
        self.assertGreater(data["score"], 20)
        self.assertGreater(len(data["stripes"]), 1)

    def test_a_burn_that_broke_down(self):
        """It is worth as much to others as one that went well."""
        self.put_in("dvd+r", FAKE_DRIVE="breaks")
        self.assertNotEqual(self.burn("--speed", "6", "--after", "quick")[0], 0)
        data = self.share("burn")[0]
        self.assertEqual((data["failed"], data["stripes"], data["score"], data["verified"]), (0, [], None, None))

    def test_a_drive_check(self):
        self.use()
        self.saving("check")
        data, title = self.share("check")
        self.assertEqual(title, "Shared: drive check of ASUS SDRW-08D2S-U FAKE")
        self.assertTrue(data["works"]["Error counts"])
        self.assertEqual(data["connection"], "USB 1c6b:a223")

    def test_a_warm_up_test(self):
        self.put_in("dvd", FAKE_LASER="cold")
        self.assertEqual(self.saving("warmth", "--yes", "--untested", "--rest", "0.01", "--minutes", "0.01")[0], 0)
        path = self.paths(".json")[-1]
        record = json.loads(Path(path).read_text("utf-8"))
        Path(path).write_text(json.dumps({**record, "rest": 30, "minutes": 10}), "utf-8")
        self.assertEqual(self.share("warmth")[0]["burns"][0][0], "rest")

    def test_the_real_drive(self):
        """The test burn that was made with an SDRW-08D2S-U on 22 December 2026."""
        path = os.path.join(self.folder, "burnish-tune-20261222-131549.json")
        shutil.copy(HERE / "replies" / "real-test-burn.json", path)
        record = json.loads(Path(path).read_text("utf-8"))
        data, _title = self.share("tune")
        mine, theirs = learn.work_out([record]), learn.work_out([shared.as_test(data)])
        self.assertEqual(mine["verdict"], theirs["verdict"])
        for a, b in zip(mine["ways"], theirs["ways"]):
            self.assertAlmostEqual(a["score"] / b["score"], 1, delta=0.01)

    def test_what_is_not_worth_sharing(self):
        self.put_in("dvd+r")
        self.burn("--after", "none")
        path = self.paths(".json")[-1]
        self.assertIn("only a burn that was scanned afterwards", self.cli("share", path)[2])
        self.use()
        self.saving("surface")
        self.assertIn("only test burns, warm-up tests, burns", self.cli("share", self.paths(".json")[-1])[2])
        old = os.path.join(self.folder, "pitglyph-check-20261201-120000.json")
        with open(old, "w", encoding="utf-8") as f:
            json.dump({"format": 2, "test": "check", "date": "2026-12-01T12:00:00", "drive": DRIVE, "disc": None}, f)
        self.assertIn("comes from an older version", self.cli("share", old)[2])

    def test_a_result_that_is_too_long(self):
        path = os.path.join(self.folder, "burnish-tune-20261222-131549.json")
        shutil.copy(HERE / "replies" / "real-test-burn.json", path)
        with mock.patch.object(shared, "LONGEST", 500), self.assertRaisesRegex(drive.DriveError, "too long"):
            shared.link_for(path)


class TestSending(WithDisc):
    """What goes out by itself once someone has signed in."""

    def setUp(self):
        super().setUp()
        self.use(BURNISH_RESULTS=self.folder)
        self.there = inbox.There().open(self)

    def result(self, n, **changes):
        """A test burn that is already here."""
        record = json.loads((HERE / "replies" / "real-test-burn.json").read_text("utf-8"))
        record["disc"].update(changes)
        path = Path(self.folder, f"burnish-tune-2026122{n}-131549.json")
        path.write_text(json.dumps(record), "utf-8")
        return path

    def sign_in(self):
        return shared.sign_in(lambda *_code: None)

    def test_only_with_a_yes(self):
        self.result(1)
        self.assertEqual(shared.state(), {"on": None, "account": None})
        self.assertIn("sign in with GitHub: burnish sign-in", self.cli("sharing", "now")[1])
        self.assertIn("sign in with GitHub first", self.cli("sharing", "on")[2])
        self.assertEqual((self.there.tried, shared.state()["on"]), (0, None))
        code, out, _err = self.cli("sign-in")
        self.assertEqual(code, 0)
        for said in ("Open https://github.com/login/device and type in this code", inbox.CODE,
                     "You are signed in as octocat", "All it can do is write in its own project",
                     "Every result is shared", "Shared 1 result."):
            self.assertIn(said, out)
        self.assertEqual((len(self.there.got), shared.state()), (1, {"on": True, "account": "octocat"}))
        self.assertIn("signed in as octocat already", self.cli("sign-in")[1])
        self.result(2)
        self.cli("sharing", "off")
        self.assertIn("burnish sharing on", self.cli("sharing", "now")[1])
        self.assertEqual(len(self.there.got), 1)
        self.assertIn("Shared 1 result.", self.cli("sharing", "on")[1])

    def test_for_the_app(self):
        """It gets the code as an event, and whether someone has decided."""
        def events(*args):
            return [json.loads(line) for line in self.cli(*args, "--events")[1].splitlines()]
        self.assertEqual(events("sharing"),
                         [{"event": "sharing", "on": None, "account": None, "sent": 0, "problem": None}])
        self.assertEqual(events("sign-in"), [
            {"event": "code", "code": inbox.CODE, "page": "https://github.com/login/device", "seconds": 900},
            {"event": "signed_in", "account": "octocat"},
            {"event": "sharing", "on": True, "account": "octocat", "sent": 0, "problem": None}])
        self.result(1)
        self.there.status = 403
        self.assertEqual(events("sharing", "now")[0]["problem"], "GitHub did not take it: Not now")
        self.assertIn("The rest has to wait: GitHub did not take it: Not now.", self.cli("sharing", "now")[1])
        self.assertEqual(events("sign-out"),
                         [{"event": "sharing", "on": False, "account": None, "sent": 0, "problem": None}])

    def test_everything_once(self):
        self.result(1)
        self.result(2, manufacturer_code="OTHER")
        self.result(3)
        self.sign_in()
        self.assertEqual((shared.send_all(), shared.send_all()), (3, 0))
        ((number, text),) = self.there.letters                      # all of them in one comment
        self.assertEqual(number, shared.INBOX)
        self.assertTrue(text.startswith("Test burn\nDrive: ASUS SDRW-08D2S-U BA01\nDisc: DVD-RW OPTODISCW004\n"), text)
        by = [data["by"] for data in self.there.got]
        self.assertEqual((by[0], by[0] == by[1]), (by[2], False))       # another kind of disc could be from anyone
        for data in self.there.got:
            self.assertTrue(database.WHO.fullmatch(data.pop("by")))
            self.assertIsNone(shared.problem_with(data))
        for private in (crowd.settings()["secret"], self.folder, "131549", "octocat"):
            self.assertNotIn(private, text)
        # and the workflow can read it
        self.assertEqual(len(database._data_in(text)[0]), 3)

    def test_in_several_comments_if_there_are_many(self):
        for n in range(1, 6):
            self.result(n)
        self.sign_in()
        with mock.patch.object(shared, "ROOM", 3000):
            self.assertEqual(shared.send_all(), 5)
        self.assertGreater(len(self.there.letters), 1)
        self.assertEqual((len(self.there.got), shared.waiting()), (5, []))

    def test_one_by_hand(self):
        path = self.result(1)
        self.assertIn("sign in with GitHub first", self.cli("share", str(path), "--send")[2])
        self.sign_in()
        shared.turn(False)
        code, out, _err = self.cli("share", str(path), "--send")
        self.assertEqual((code, len(self.there.got), shared.waiting()), (0, 1, []))
        self.assertIn("Thank you", out)
        self.there.status = 403
        self.assertIn("GitHub did not take it: Not now", self.cli("share", str(self.result(2)), "--send")[2])
        self.assertEqual((len(shared.waiting()), shared.state()["on"]), (1, False))

    def test_what_is_not_taken(self):
        self.result(1)
        self.sign_in()
        for status in (403, 404, 500):
            self.there.status = status
            self.assertEqual((shared.send_all(), len(shared.waiting())), (0, 1))        # another time
        self.there.status = 422
        self.assertEqual((shared.send_all(), shared.waiting()), (0, []))                # never
        self.result(2)
        self.use(BURNISH_GITHUB="http://127.0.0.1:9")
        self.assertEqual((shared.send_all(), len(shared.waiting()), shared.state()["on"]), (0, 1, True))

    def test_github_does_not_know_them_any_more(self):
        """The permission can be taken away on GitHub. Then the app asks again."""
        self.result(1)
        self.sign_in()
        self.there.given += 7
        self.assertEqual((shared.send_all(), len(shared.waiting())), (0, 1))
        self.assertEqual(shared.state(), {"on": None, "account": None})
        self.assertIn("sign in with GitHub: burnish sign-in", self.cli("sharing", "now")[1])
        self.sign_in()
        self.assertEqual(shared.send_all(), 1)

    def test_signing_out(self):
        self.result(1)
        self.assertIn("Nobody was signed in", self.cli("sign-out")[1])
        self.sign_in()
        self.assertEqual(shared.send_all(), 1)
        out = self.cli("sign-out")[1]
        self.assertIn("Nothing is shared any more", out)
        self.assertIn("settings/apps/authorizations", out)
        self.assertEqual((shared.state(), github._kept(), len(self.there.letters)),
                         ({"on": False, "account": None}, None, 1))
        self.assertEqual(shared.waiting(), [])                      # they are still there

    def test_taking_everything_back(self):
        self.result(1)
        self.sign_in()
        shared.send_all()
        secret = crowd.settings()["secret"]
        self.assertIn("deleted within a few minutes", self.cli("sign-out", "--delete")[1])
        text = self.there.letters[-1][1]
        self.assertEqual(database._data_in(text), ({"take_back": secret}, None))
        self.assertTrue(text.startswith("Please delete everything"))
        store = database.Store(self.folder)
        store.take([(7, self.there.got)], "2027-01-01")
        self.assertEqual(len(store.everything()), 1)
        store.take([(7, database._data_in(text)[0])], "2027-01-01")
        self.assertEqual(store.everything(), [])
        self.assertEqual((crowd.settings()["secret"], len(shared.waiting())), ("", 1))     # it could go out again
        self.sign_in()
        shared.send_all()
        self.assertNotEqual(crowd.settings()["secret"], secret)

    def test_what_is_nothing_for_others(self):
        path = Path(self.folder, "burnish-burn-20261220-100000.json")
        path.write_text(json.dumps({"format": 2, "test": "burn", "simulated": True, "disc": {"kind": "dvd"}}), "utf-8")
        self.sign_in()
        self.assertEqual((shared.send_all(), len(shared.waiting())), (0, 1))    # it could still be going on
        os.utime(path, (1, 1))
        self.assertEqual((shared.send_all(), shared.waiting()), (0, []))
        self.assertEqual(self.there.tried, 0)

    def test_where_it_goes(self):
        """The database can name another issue, but never another place."""
        for said, number in ((40, 40), *((wrong, shared.INBOX) for wrong in (None, "../../x", -1, 0))):
            with self.subTest(said), mock.patch.object(crowd, "load", return_value={"inbox": said}):
                self.assertEqual(shared.inbox(), number)
        with mock.patch.object(crowd, "load", return_value=None):
            self.assertEqual(shared.inbox(), shared.INBOX)


if __name__ == "__main__":
    unittest.main()
