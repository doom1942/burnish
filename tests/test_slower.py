# Burnish tests: whether a drive burns a DVD-RW slower than it says.
#
# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""The simulated drive lists 6x, 4x and 2x for a DVD-RW. With FAKE_SLOWER it goes along with less than that. Its clock
is not that of the computer, so these numbers are nearly always the same. A busy one makes them a little lower."""
import json
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_auto import Discs  # noqa: E402
from test_drive import DRIVE, WithClock  # noqa: E402

from burnish import auto, crowd, forge, learn, pitforge, signs, slower, writer  # noqa: E402
from burnish.drive import DriveError  # noqa: E402

CODE = "FAKEDISC0001"


def disc(speeds=(4, 3), **more):
    return {"type": "DVD-RW sequential", "kind": "dvd", "profile": writer.DVD_RW, "manufacturer_code": CODE,
            "disc_status": "blank", "write_speeds_kbps": [round(x * 1385) for x in speeds], "room": 2_298_496, **more}


def found(*pairs, slowest=3.0, asks=(2.0, 1.0)):
    """What came of asking for these speeds: (2.0, 3.0) is a drive that burned at 3x when it was asked for 2x."""
    tries = [{"asked_x": asked, "real_x": real, "problem": None if real else "it broke"} for asked, real in pairs]
    return {"slowest_x": slowest, "tries": tries, "works": [t["asked_x"] for t in tries if slower.does_it(t)],
            "not_asked": list(asks[len(tries):])}


class TestJudging(unittest.TestCase):
    def test_what_is_worth_asking_for(self):
        for speeds, asks in ((4, 3), [2, 1]), ((6, 4, 2), [1]), ((4,), [2, 1]), ((2, 1), []), ((), []):
            with self.subTest(speeds):
                self.assertEqual(slower.to_ask(disc(speeds)), asks)
        self.assertEqual(slower.outlook("A DRIVE", disc()),
                         {"problem": None, "minutes": 5.1, "erases": False, "known": False})
        self.assertTrue(slower.outlook("A DRIVE", disc(disc_status="complete"))["erases"])
        self.assertIsNone(slower.outlook("A DRIVE", disc((), disc_status="complete"))["problem"])
        self.assertIn("at 1x as it is", slower.outlook("A DRIVE", disc((2, 1)))["problem"])
        self.assertIn("does not say how fast", slower.outlook("A DRIVE", disc(()))["problem"])

    def test_what_counts_as_going_along(self):
        for made, works in ((((2, 2.0), (1, 1.0)), [2, 1]), (((2, 3.0),), []), (((2, 2.4), (1, 2.0)), [2]),
                            (((2, 1.9), (1, None)), [2]), (((2, None),), [])):
            with self.subTest(str(made)):
                self.assertEqual(found(*made)["works"], works)

    def test_in_words(self):
        def said(*made):
            return "{title}. {reason}".format(**slower.verdict(found(*made)))
        self.assertEqual(said((2, 2.02), (1, 1.0)),
                         "It also does 2x and 1x. Asked for 2x it went at 2.0x and asked for 1x it went at 1.0x, and "
                         "3x is the slowest speed that it lists. So those are on offer for this kind of disc from now "
                         "on. Only a test burn shows whether slower is better.")
        self.assertIn("It also does 2x. Asked for 2x it went at 2.0x and asked for 1x it went at 2.0x, and 3x is",
                      said((2, 2.0), (1, 2.0)))
        self.assertEqual(said((2, 3.0)),
                         "3x is as slow as it gets. Asked for 2x it went at 3.0x, so there was no point in asking for "
                         "1x. How fast it can burn each kind of disc is written into the drive, and no program can add "
                         "to that.")
        self.assertEqual(said((2, None)), "The drive did not go along with it. It gave up: it broke.")

    def test_auto_waits_for_a_test_burn(self):
        """Until then it stays with what the drive lists, and starts from the same speed as without this."""
        there = {**disc((4, 3, 2, 1)), "unlisted_x": [2.0, 1.0]}
        self.assertEqual([x for x, _kbps in auto.Choice(there, []).speeds], [4, 3])
        self.assertEqual(auto.Choice(there, []).one(2_000_000)[0], auto.Choice(disc(), []).one(2_000_000)[0])
        tested = {"date": "2026-12-28T12:00:00", "score": 100.0, "disc": there, "stripes": [], "ways": [
            {"x": x, "switches": [], "name": f"{x:g}x"} for x in (4.0, 3.0, 2.0)]}
        with mock.patch.object(learn, "broke_down", return_value=set()), \
                mock.patch.object(learn, "flatten", return_value=[]):
            self.assertEqual([x for x, _kbps in auto.Choice(there, [tested]).speeds], [4, 3, 2])


class TestSlower(WithClock, Discs):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.multiple(slower, ASKS=(2.0, 1.0), SECTORS=2048)
        patcher.start()
        self.addCleanup(patcher.stop)

    def about(self):
        return self.events("info")[1][-1]

    def speeds(self):
        return self.about()["target"]["speeds_x"]

    def test_most_drives_keep_to_their_list(self):
        self.assertEqual(self.speeds(), [6.0, 4.0, 2.0])
        self.assertEqual([self.about()["slower"][k] for k in ("problem", "known")], [None, False])
        code, out, err = self.cli("slower")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Asking the drive for 1x, although 2x is the slowest speed that it lists for this disc.", out)
        self.assertRegex(out, r"\nAsked for 1x, it went at (2\.0|1\.[6-9])x\n2x is as slow as it gets\. ")
        self.assertFalse(os.path.exists(self.disc), "something was burned")
        self.assertEqual((self.speeds(), self.about()["slower"]["known"]), ([6.0, 4.0, 2.0], True))
        self.assertRegex(self.cli("settings")[1], r"yes +Whether it burns slower than it says\. DVD-RW FAKEDISC0001: "
                                                  r"2x is as slow as it gets\. Asked for 1x it went at \d\.\dx\. How")

    def test_a_speed_that_works_is_on_offer_from_then_on(self):
        self.put_in("dvd", FAKE_SLOWER=1)
        code, events = self.events("slower")
        self.assertEqual(code, 0)
        made, = (e["made"] for e in events if e["event"] == "asked")
        self.assertEqual((made["asked_x"], made["problem"]), (1.0, None))
        self.assertAlmostEqual(made["real_x"], 1.0, delta=0.2)
        self.assertEqual(events[-1]["record"]["verdict"]["title"], "It also does 1x")
        self.assertEqual((events[-1]["record"]["test"], events[-1]["record"]["works"]), ("slower", [1.0]))
        step = next(e for e in events if e["event"] == "settings")["about"]["so_far"][1]
        self.assertEqual((step["key"], step["done"]), ("slower", True))
        self.assertEqual(self.speeds(), [6.0, 4.0, 2.0, 1.0])
        self.assertEqual([x for x, _minutes in self.about()["test_burn"]["speeds"]], [6.0, 4.0, 2.0, 1.0])
        self.assertEqual(self.burn("--speed", "1", "--after", "none")[0], 0)
        self.assertEqual(self.result("burn")["speed"]["requested_x"], 1.0)
        self.assertEqual({h & 15 for h in self.how()}, {1})
        self.new_disc("dvd-r")
        self.assertEqual(self.speeds()[-1], 2.0, "it was only tried with another kind of disc")

    def test_the_drive_is_still_the_same_one(self):
        """What it says about itself is shared once, and a burn is no reason to do that again."""
        self.be_signed_in()
        self.fill()
        self.assertEqual(self.cli("settings")[0], 0)
        about = signs.notes(DRIVE)["about"]
        self.assertEqual(self.cli("slower", "--erase")[0], 0)
        self.assertEqual(signs.notes(DRIVE)["about"], about)
        self.assertEqual([number for number, _size, mask in about["pages"] if mask], [0x30])

    def test_a_disc_with_something_on_it(self):
        self.fill()
        self.assertTrue(self.about()["slower"]["erases"])
        self.assertIn("Add --erase to replace that", self.cli("slower")[2])
        self.assertTrue(os.path.exists(self.disc))
        code, out, err = self.cli("slower", "--erase")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("2x is as slow as it gets", out)
        self.assertFalse(os.path.exists(self.disc))

    def test_discs_that_will_not_do(self):
        for kind in ("dvd+r", "dvd-r", "dvd+rw", "cd"):
            self.new_disc(kind)
            with self.subTest(kind):
                self.assertIn("this takes a DVD-RW, and this is a ", self.cli("slower")[2])
                self.assertIn("this takes a DVD-RW", self.about()["slower"]["problem"])
        self.assertIsNone(slower.known(DRIVE).get(CODE))

    def test_one_speed_after_the_other(self):
        """It is asked for 1x only if it goes along with 2x."""
        with mock.patch.object(writer, "listed_speeds", return_value=[(4.0, 5540), (3.0, 4155)]):
            self.put_in("dvd", FAKE_SLOWER=1)
            events = self.events("slower")[1]
            first, second = (e["made"]["real_x"] for e in events if e["event"] == "asked")
            self.assertAlmostEqual(first, 2.0, delta=0.4)
            self.assertAlmostEqual(second, 1.0, delta=0.2)
            self.assertEqual(events[-1]["record"]["verdict"]["title"], "It also does 2x and 1x")
            left = [e["remaining_s"] for e in events if e["event"] == "progress"]
            self.assertGreater(max(left), 700, "1x takes a lot longer")
            self.assertTrue(0 < left[0] <= 306)
            os.remove(signs.files()[0])
            self.put_in("dvd")
            with mock.patch.object(slower, "NEAR", 0.5):
                events = self.events("slower")[1]
            self.assertEqual([e["made"]["asked_x"] for e in events if e["event"] == "asked"], [2.0])
            self.assertIn("so there was no point in asking for 1x", events[-1]["record"]["verdict"]["reason"])

    def test_stopping(self):
        with mock.patch.object(writer.Writer, "write", side_effect=KeyboardInterrupt):
            self.assertEqual(self.cli("slower")[0], 130)
        self.assertEqual(slower.known(DRIVE), {})

    def test_what_works_for_others_works_here(self):
        with open(crowd.file(), "w", encoding="utf-8") as f:
            json.dump({"format": crowd.FORMAT, "burns": [], "drives": [], "kinds": [
                {"drive": DRIVE, "disc": "DVD-RW", "code": CODE, "options": [{"x": 4.0}, {"x": 1.0}, {"x": 0.1}]},
                {"drive": "SOMETHING ELSE 1", "disc": "DVD-RW", "code": CODE, "options": [{"x": 2.0}]}]}, f)
        self.assertEqual(self.speeds(), [6.0, 4.0, 2.0], "nobody is signed in")
        self.be_signed_in()
        self.assertEqual(self.speeds(), [6.0, 4.0, 2.0, 1.0])
        self.assertEqual(self.cli("slower")[0], 0)          # what this drive shows itself counts for more
        self.assertEqual(self.speeds(), [6.0, 4.0, 2.0])

    def test_getting_to_know_a_drive(self):
        self.put_in("dvd", FAKE_SLOWER=1)
        self.assertIn("slower", [s["key"] for s in self.about()["auto"]["steps"]])
        code, events = self.events("auto", "--yes")
        self.assertEqual(code, 0)
        self.assertEqual([e["key"] for e in events if e["event"] == "step"],
                         ["cold", "warm", "trials", "slower", "erase", "test", "count", "clear"])
        plans = [e for e in events if e["event"] == "plan"]
        self.assertEqual([p["speeds"] for p in plans], [[6.0, 4.0, 2.0], [6.0, 4.0, 2.0, 1.0]])
        before, after = ({s["key"]: s["minutes"] for s in p["steps"]} for p in plans)
        self.assertGreater(after["test"], before["test"])
        self.assertEqual({k for k in before if before[k] != after[k]} - {"count"}, {"test"})
        self.assertEqual([w["x"] for w in self.result("tune")["ways"]], [6.0, 4.0, 2.0, 1.0])
        self.assertNotIn("slower", [s["key"] for s in self.about()["auto"]["steps"]], "that is known by now")

    def test_getting_to_know_one_that_does_not_go_along(self):
        for name, about in (("nothing", {}), ("it breaks", {"side_effect": DriveError("the laser would not have it")})):
            self.new_disc("dvd")
            with self.subTest(name), mock.patch.object(pitforge, "ask_for_less", **(
                    about or {"side_effect": pitforge.ask_for_less})):
                code, events = self.events("auto", "--yes", "--erase")
                self.assertEqual((code, len([e for e in events if e["event"] == "plan"])), (0, 1))
                self.assertEqual([w["x"] for w in self.result("tune")["ways"]], [6.0, 4.0, 2.0])
                said = " ".join(e["text"] for e in events if e["event"] == "log")
                self.assertIn("could not be found out: the laser would not have it. It goes on" if about else
                              "2x is as slow as it gets", said)
            for path in signs.files():
                os.remove(path)

    def test_a_test_burn_shows_whether_it_is_better(self):
        """At 2x there are more errors everywhere, and at 1x even more."""
        slower.remember(DRIVE, disc(), found((1, 1.0), slowest=2.0, asks=(1.0,)))
        self.put_in("dvd", FAKE_SLOWER=1)
        code, out, err = self.cli("tune", "--yes", "--untested")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Burns best at 4x", out)
        self.assertRegex(out, r"\n1x: error score \d+")
        self.assertEqual(forge.outlook(self.open()[1])["speeds"][-1][0], 2.0)        # nothing says which drive that is


if __name__ == "__main__":
    unittest.main()
