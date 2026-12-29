# Burnish tests: whether a drive burns a DVD-RW slower than it says.
#
# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""The simulated drive lists 6x, 4x and 2x for a DVD-RW, or what FAKE_SPEEDS says. With FAKE_SLOWER it goes along with
less than that. Its clock is not that of the computer, so these numbers are always the same."""
import contextlib
import json
import os
import statistics
import struct
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_auto import Discs  # noqa: E402
from test_drive import DRIVE, Clock, WithClock  # noqa: E402

from burnish import (  # noqa: E402
    auto,
    burn,
    crowd,
    forge,
    learn,
    mmc,
    pitforge,
    rates,
    shared,
    signs,
    slower,
    trials,
    versus,
    writer,
)
from burnish.drive import DriveError  # noqa: E402

CODE = "FAKEDISC0001"


def disc(speeds=(4, 3), **more):
    return {"type": "DVD-RW sequential", "kind": "dvd", "profile": writer.DVD_RW, "manufacturer_code": CODE,
            "disc_status": "blank", "write_speeds_kbps": [round(x * 1385) for x in speeds], "room": 2_298_496, **more}


def found(*pairs, slowest=3.0):
    """What came of asking for these speeds: (2.0, 3.0) is a drive that burned at 3x when it was asked for 2x."""
    tries = [{"asked_x": asked, "real_x": real, "problem": None if real else "it broke"} for asked, real in pairs]
    return {"slowest_x": slowest, "tries": tries, "works": [t["asked_x"] for t in tries if slower.does_it(t)]}


def a_burn(*parts):
    """How a burn went that had so many MB at each of these speeds."""
    burn = writer.Burn()
    for mb, x in parts:
        for _ in range(mb):
            burn.steps.append([burn.written, 512, 512 * 2.048 / 1385 / x, None])
            burn.written += 512
    return burn


class TestPlans(unittest.TestCase):
    def test_nominal_write_performance(self):
        self.assertEqual(mmc.get_write_performance(), bytes.fromhex("ac 14 00000000 0000 0040 00 00"))
        zones = [(0, 4155, 131071, 4155), (131072, 5540, 2297887, 5540)]
        data = struct.pack(">IB3x", 36, 2) + b"".join(struct.pack(">4I", *zone) for zone in zones)
        self.assertEqual(mmc.parse_write_performance(data), zones)
        self.assertEqual(rates.describe({"accepted": True, "zones": zones}), "3x, then 4x from 256 MiB")
        self.assertFalse(rates.matches(zones, 4155, 1000), "a later change is still a change")
        self.assertTrue(rates.matches(zones[:1], 4155, 131072))
        self.assertFalse(rates.matches(zones[:1], 4155, 131073))
        for bad in (data[:7], data[:-1], data[:4] + b"\0" + data[5:], data[:24] + data[8:24],
                    data[:12] + bytes(4) + data[16:], data[:3] + b"!" + data[4:]):
            with self.assertRaises(ValueError):
                mmc.parse_write_performance(bad)

    def test_preview_restores_the_defaults_on_failure(self):
        session = mock.Mock()
        session.insist.side_effect = [mock.Mock(ok=True), DriveError("disconnected"), mock.Mock(ok=True)]
        with self.assertRaisesRegex(DriveError, "disconnected"):
            rates.preview(session, disc())
        self.assertEqual([c.args[0][0] for c in session.insist.call_args_list], [0xB6, 0xAC, 0xB6])
        self.assertEqual(session.insist.call_args.kwargs["data"], bytes([4]) + bytes(27))

    def test_no_plan_still_allows_a_timed_test(self):
        session = mock.Mock()
        session.insist.side_effect = [mock.Mock(ok=True), mock.Mock(ok=False)]
        tried = rates.try_rates(session, 2770, 2000000, 200000)
        self.assertEqual(tried, [{"method": "normal", "accepted": True, "zones": [], "matches": False}])
        self.assertEqual(session.insist.call_args_list[0].kwargs["data"],
                         struct.pack(">7I", 0, 0, 1999999, 11080, 1000, 2770, 1000))

    def test_manual_requests_and_simulation(self):
        self.assertEqual(burn.manual_parts(disc(), burn.speed("slowest"), 512), [(0, 4155, 3)])
        for x in (1, 2):
            with self.assertRaisesRegex(DriveError, "slowest available speed"):
                burn.manual_parts(disc(), x, 512)
            self.assertEqual(burn.manual_parts(disc(), x, 512, simulate=True), [(0, 1385 * x, x)])
        with self.assertRaisesRegex(DriveError, "minimum write speed"):
            burn.manual_parts(disc(()), burn.SLOWEST, 512)
        self.assertEqual(writer.slowest_speed(disc((4, 3, 1), unlisted_x=[1])), (3, 4155))
        self.assertEqual(writer.STEP, 512)

    def test_decline_a_changed_plan_before_sending_data(self):
        session = mock.Mock()
        plan = struct.pack(">IB3x4I", 20, 2, 0, 4155, 2000000, 4155)
        session.insist.side_effect = [mock.Mock(ok=True), mock.Mock(ok=True, data=plan)]
        with self.assertRaisesRegex(DriveError, "different write speed"):
            writer.Writer(session, disc(timed_x=[2])).set_speed(2770)
        self.assertEqual([c.args[0][0] for c in session.insist.call_args_list], [0xB6, 0xAC])

    def test_one_slow_average_does_not_establish_a_speed(self):
        made = found((2, 2.0))["tries"][0]
        self.assertFalse(slower.does_it({**made, "last_x": 2.4}))
        self.assertFalse(slower.does_it({**made, "typical_x": 3.0}))
        refused = {"method": "normal", "zones": [(0, 4155, 2000000, 4155)], "matches": False}
        self.assertFalse(slower.does_it({**made, "plans": [refused], "method": "normal"}))
        old = {"slower": {"DVD-RW TEST": {**found((2, 2.4)), "works": [2]}}}
        self.assertEqual(slower.to_share(old)["TEST"]["works"], [])

    def test_writetest_does_not_recommend_a_request_that_was_rounded_up(self):
        with mock.patch.object(writer, "run", return_value=a_burn((60, 3))) as run:
            result = burn.write_test(None, disc(), lambda _msg: None, [2])
        self.assertEqual(run.call_args.args[4], 2770)
        self.assertEqual(result["results"][0]["sustained_x"], 3.0)
        self.assertIsNone(result["recommended_x"])


class TestJudging(unittest.TestCase):
    def test_what_is_worth_asking_for(self):
        for speeds, asks in ((4, 3), [2, 1]), ((6, 4, 2), [1]), ((4,), [2, 1]), ((2, 1), []), ((), []):
            with self.subTest(speeds):
                self.assertEqual(slower.to_ask(disc(speeds)), asks)
        self.assertEqual(slower.outlook("A DRIVE", disc()),
                         {"problem": None, "minutes": 10.1, "erases": False, "known": False})
        self.assertEqual(slower.outlook("A DRIVE", disc((4, 2)))["minutes"], 7.2)
        self.assertTrue(slower.outlook("A DRIVE", disc(disc_status="complete"))["erases"])
        self.assertIsNone(slower.outlook("A DRIVE", disc((), disc_status="complete"))["problem"])
        self.assertIn("at 1x as it is", slower.outlook("A DRIVE", disc((2, 1)))["problem"])
        self.assertIn("does not say how fast", slower.outlook("A DRIVE", disc(()))["problem"])

    def test_what_counts_as_going_along(self):
        for made, works in ((((2, 2.0), (1, 1.0)), [2, 1]), (((2, 3.0), (1, 3.0)), []), (((2, 2.4), (1, 2.0)), []),
                            (((2, 2.18), (1, 0.4)), [2]),
                            (((2, 3.0), (1, 1.0)), [1]), (((2, 1.9), (1, None)), [2]), (((2, None),), [])):
            with self.subTest(str(made)):
                self.assertEqual(found(*made)["works"], works)

    def test_a_drive_that_does_not_stay_there(self):
        """The first of these is what the ASUS does when it is asked for 4x."""
        self.assertIsNone(writer.sped_up(a_burn((270, 3.0), (730, 4.0)), "dvd", 4))
        at, x = writer.sped_up(a_burn((270, 2.0), (130, 3.0)), "dvd", 2)
        self.assertTrue(266 * 512 <= at <= 274 * 512)
        self.assertEqual(x, 3.0)
        self.assertEqual(writer.sped_up(a_burn((400, 3.0)), "dvd", 2), (0, 3.0))
        self.assertIsNone(writer.sped_up(a_burn((400, 2.2)), "dvd", 2), "that is close enough")
        self.assertIsNone(writer.sped_up(a_burn((3000, 1.0), (40, 1.6), (1000, 1.0)), "dvd", 1), "only for a while")
        self.assertIsNone(writer.sped_up(a_burn(), "dvd", 1))
        self.assertIsNone(writer.sped_up(a_burn((400, 3.0)), "dvd", None), "nothing was asked for")
        self.assertIsNone(writer.sped_up(a_burn((400, 180.0)), "dvd", 3), "that is no real drive")

        made = slower._measured(2.0, a_burn((270, 2.0), (130, 3.0)), "dvd")
        self.assertAlmostEqual(made["real_x"], 2.0, delta=0.1)
        self.assertEqual((made["then_x"], slower.does_it(made)), (3.0, False))
        self.assertRegex(slower.went(made), r"^it went at 2\.\dx for the first 28\d MB, and then at 3\.0x$")
        self.assertEqual([at for at, _x in writer.speeds_of(a_burn((90, 2.0)), "dvd")], [0, 32 * 512, 64 * 512])
        self.assertEqual([at for at, _x in writer.speeds_of(a_burn((79, 2.0)), "dvd")], [0, 32 * 512])
        self.assertNotIn("then_x", slower._measured(2.0, a_burn((400, 3.0)), "dvd"))

    def test_a_change_of_speed_on_the_way(self):
        changes = a_burn((270, 3.0), (430, 4.0))            # the ASUS at 4x, which also stops there for a moment
        changes.steps[270][2] += 3.3
        found_it = writer.change_of(changes, "dvd")
        self.assertEqual((found_it["from"], found_it["to"]), (3.0, 4.0))
        self.assertTrue(256 * 512 <= found_it["at"] <= 288 * 512)
        for name, made in (("steady", a_burn((700, 3.0))), ("too short to say", a_burn((60, 3.0), (60, 4.0))),
                           ("little by little", a_burn(*((10, 6 + 2 * n / 70) for n in range(70)))),
                           ("held up for a while", a_burn((300, 4.0), (90, 1.5), (300, 4.0))),
                           ("slower", a_burn((300, 4.0), (300, 3.0)))):
            with self.subTest(name):
                self.assertIsNone(writer.change_of(made, "dvd"))
        for before, asked, x in ((3.0, 4.0, 3.0), (None, 4.0, 0), (2.0, 4.0, 0), (3.0, 3.0, 0)):
            with self.subTest(before=before, asked=asked):
                burned = {"changed": {"from": before, "to": 4.0}} if before else {}
                self.assertEqual(trials.steadier(disc(), burned, asked), x)

    def test_a_cold_start_is_not_the_same_as_a_change_of_speed(self):
        """These two are burns 3 and 2 of the first test of the switches on the ASUS. They only differ after 270 MB."""
        def burned(*scores, **more):
            return {"score": statistics.fmean(scores), **more,
                    "places": [{"at": (n + 0.5) / 12, "score": s} for n, s in enumerate(scores)]}
        warm = burned(351, 568, 357, 230, 343, 260, 292, 193, 321, 155, 289, 166)
        cold = burned(339, 815, 418, 290, 447, 483, 575, 396, 583, 350, 561, 382)
        self.assertTrue(auto.cost_of_a_cold_start(cold, warm)["helps"])
        changed = {"changed": {"at": 0.37, "from": 3.0, "to": 4.0}}
        told = auto.cost_of_a_cold_start(cold, {**warm, **changed})
        self.assertEqual((told["cold"], told["warm"], told["helps"]), (465.5, 376.5, False))
        colder = burned(*(2 * p["score"] for p in warm["places"]), **changed)
        self.assertTrue(auto.cost_of_a_cold_start(colder, warm)["helps"], "that much is no luck")
        self.assertIsNone(auto.cost_of_a_cold_start(None, warm))

    def test_in_words(self):
        def said(*made):
            return "{title}. {reason}".format(**slower.verdict(found(*made)))
        self.assertEqual(said((2, 2.02), (1, 1.0)),
                         "It also does 2x and 1x. Asked for 2x, it went at 2.0x. Asked for 1x, it went at 1.0x. 2x and "
                         "1x are not on the drive's own list, which ends at 3x, but from now on you can pick them for "
                         "this kind of disc. Only a test burn shows whether slower is better.")
        self.assertIn("It also does 1x. Asked for 2x, it went at 3.0x. Asked for 1x, it went at 1.0x. 1x is not on the "
                      "drive's own list, which ends at 3x, but from now on you can pick it for this kind of disc. ",
                      said((2, 3.0), (1, 1.0)))
        self.assertIn("It also does 2x. Asked for 2x, it went at 2.0x. Asked for 1x, it gave up. 2x is not on",
                      said((2, 2.0), (1, None)))
        self.assertEqual(said((2, 3.0), (1, 3.0)),
                         "3x is as slow as it gets. Asked for 2x, it went at 3.0x. Asked for 1x, it went at 3.0x. How "
                         "slowly it can burn depends on the drive and disc. This test found no lower steady speed.")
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


class DrivesClock(Clock):
    """Only what the drive is busy with takes any time. So the speeds come out exactly, however slow the computer is."""

    def monotonic(self):
        with contextlib.suppress(OSError, ValueError), open(self.path, encoding="ascii") as f:
            return float(f.read())
        return 0.0


class TestSlower(WithClock, Discs):
    def setUp(self):
        super().setUp()
        for patcher in (mock.patch.multiple(slower, ASKS=(2.0, 1.0), SECTORS=2048),
                        mock.patch.object(writer, "time", DrivesClock(self.clock()))):
            patcher.start()
            self.addCleanup(patcher.stop)

    def about(self):
        return self.events("info")[1][-1]

    def speeds(self):
        return self.about()["target"]["speeds_x"]

    def test_preview_is_not_a_burn_or_a_saved_result(self):
        self.put_in("dvd", FAKE_SPEEDS="4,3", FAKE_STEP="256,3", FAKE_BLOCKS=2298496)
        code, events = self.events("slower", "--preview")
        self.assertEqual(code, 0)
        record = events[-1]["record"]
        self.assertTrue(record["restored"])
        four, three, two, one = record["speeds"]
        self.assertEqual(rates.describe(four["trials"][0]), "3x, then 4x from 256 MiB")
        self.assertTrue(three["trials"][0]["matches"])
        for row in two, one:
            self.assertEqual(tuple(t["method"] for t in row["trials"]), rates.METHODS)
            self.assertTrue(all(t["accepted"] and not t["matches"] for t in row["trials"]))
            self.assertEqual({rates.describe(t) for t in row["trials"]}, {"3x"})
        self.assertFalse(os.path.exists(self.disc))
        self.assertEqual(slower.known(DRIVE), {})

    def test_matched_request_is_timed_and_used_on_the_next_burn(self):
        self.put_in("dvd", FAKE_SPEEDS="4,3", FAKE_MATCHED=1)
        code, events = self.events("slower", "--preview")
        self.assertEqual(code, 0)
        self.assertTrue(events[-1]["record"]["speeds"][2]["trials"][1]["matches"])
        self.assertEqual(self.speeds(), [4, 3])
        code, events = self.events("slower")
        self.assertEqual(code, 0)
        record = events[-1]["record"]
        self.assertEqual(record["tries"][0]["method"], "matched exact")
        self.assertEqual(record["works"], [2.0])
        self.assertEqual(self.about()["target"]["slowest_x"], 2.0)
        self.assertEqual(self.burn("--speed", "slowest", "--after", "none")[0], 0)
        self.assertEqual({h & 15 for h in self.how()}, {2})

    def test_real_test_needs_explicit_permission_and_a_dvd_rw(self):
        self.fill()
        before = self.on_disc()
        self.assertIn("Add --yes", self.cli("slower", "--write-test", "2", "--erase")[2])
        self.assertIn("Add --erase", self.cli("slower", "--write-test", "1", "--yes")[2])
        self.assertIn("leave out --preview", self.cli("slower", "--write-test", "1", "--preview", "--yes")[2])
        self.assertEqual(before, self.on_disc())
        for kind in ("dvd-r", "dvd+r", "dvd+rw", "cd"):
            self.new_disc(kind)
            self.assertIn("only for a DVD-RW", self.cli("slower", "--write-test", "2", "--yes", "--erase")[2])
            self.assertFalse(os.path.exists(self.disc))

    def test_requested_rate_reaches_a_real_write_even_if_the_drive_predicts_a_clamp(self):
        self.put_in("dvd", FAKE_SPEEDS="4,3")
        self.fill()
        code, events = self.events("slower", "--write-test", "2", "--yes", "--erase")
        self.assertEqual(code, 2)
        result = events[-1]["record"]
        self.assertFalse(result["held"])
        self.assertEqual(result["made"]["method"], "track exact")
        self.assertAlmostEqual(result["made"]["real_x"], 3.0, delta=0.3)
        self.assertEqual({h & 15 for h in self.how()}, {3})
        self.assertEqual(len(self.on_disc()), slower.SECTORS * mmc.SECTOR)
        self.assertEqual(self.speeds(), [4, 3])

    def test_a_real_test_can_find_a_speed_only_accepted_after_track_reservation(self):
        self.put_in("dvd", FAKE_SPEEDS="4,3", FAKE_TRACK=1)
        code, events = self.events("slower", "--write-test", "2", "--yes")
        self.assertEqual(code, 0)
        self.assertTrue(events[-1]["record"]["held"])
        self.assertEqual({h & 15 for h in self.how()}, {2})
        self.new_disc("dvd", FAKE_SPEEDS="4,3", FAKE_TRACK=1)
        self.assertEqual(self.speeds(), [4, 3, 2])
        self.assertEqual(self.burn("--speed", "2", "--after", "none")[0], 0)
        self.assertEqual({h & 15 for h in self.how()}, {2})

    def test_refuse_before_erasing(self):
        self.put_in("dvd", FAKE_SPEEDS="4,3")
        self.fill()
        original = self.on_disc()
        self.assertIn("blank writable DVD", self.cli("slower", "--preview")[2])
        self.assertIn("leave out --erase", self.cli("slower", "--preview", "--erase")[2])
        self.assertIn("slowest available speed", self.burn("--speed", "2", "--erase")[2])
        self.assertIn("slowest available speed", self.cli("tune", "--yes", "--erase", "--speeds", "2,3")[2])
        self.assertEqual(self.on_disc(), original)

    def test_most_drives_keep_to_their_list(self):
        self.assertEqual(self.speeds(), [6.0, 4.0, 2.0])
        self.assertEqual([self.about()["slower"][k] for k in ("problem", "known")], [None, False])
        code, out, err = self.cli("slower")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Asking the drive for 1x, although 2x is the slowest speed that it lists for this disc.", out)
        self.assertRegex(out, r"\nAsked for 1x, it went at (2\.0|1\.[6-9])x\n2x is as slow as it gets\. ")
        self.assertIn("asked for 1x, with the laser on low", out)
        self.assertFalse(os.path.exists(self.disc), "something was burned")
        self.assertEqual((self.speeds(), self.about()["slower"]["known"]), ([6.0, 4.0, 2.0], True))
        self.assertRegex(self.cli("settings")[1], r"yes +Whether it burns slower than it says\. DVD-RW FAKEDISC0001: "
                                                  r"2x is as slow as it gets\. Asked for 1x, it went at \d\.\dx\. H")

    def test_a_speed_that_works_is_on_offer_from_then_on(self):
        self.put_in("dvd", FAKE_SLOWER=1)
        code, events = self.events("slower")
        self.assertEqual(code, 0)
        self.assertEqual([e["x"] for e in events if e["event"] == "asking"], [1.0])
        text, = (e["text"] for e in events if e["event"] == "asked")
        self.assertRegex(text, r"^Asked for 1x, it went at (1\.[01]|0\.\d)x$")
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

    def asking(self, **env):
        """What comes of it with a drive that lists 4x and 3x, as {asked: real} and in words, with all events."""
        for path in signs.files():
            os.remove(path)
        self.put_in("dvd", FAKE_SPEEDS="4,3", **env)
        code, events = self.events("slower")
        self.assertEqual(code, 0)
        return ({e["made"]["asked_x"]: e["made"]["real_x"] for e in events if e["event"] == "asked"},
                events[-1]["record"]["verdict"]["title"], events)

    def test_one_speed_after_the_other(self):
        """It is asked for 1x whatever comes of 2x, because a drive could have just one of them."""
        for slow, title, real in (("2,1", "It also does 2x and 1x", (2, 1)), ("1", "It also does 1x", (3, 1)),
                                  ("2", "It also does 2x", (2, 3)), ("", "3x is as slow as it gets", (3, 3))):
            with self.subTest(slow):
                made, said, events = self.asking(FAKE_SLOWER=slow)
                self.assertEqual(said, title)
                self.assertAlmostEqual(made[2.0], real[0], delta=0.2 * real[0])
                self.assertAlmostEqual(made[1.0], real[1], delta=0.2 * real[1])
                self.assertEqual(self.speeds(), [4.0, 3.0, *(float(x) for x in slow.split(",") if x)])
                left = [e["remaining_s"] for e in events if e["event"] == "progress"]
                self.assertTrue(0 < left[0] <= 606)
                self.assertEqual(max(left) > 700, slow.startswith("2"), "1x takes a lot longer if it goes along")

    def test_a_drive_that_speeds_up_on_the_way(self):
        with mock.patch.object(slower, "SECTORS", 65536):
            made, said, events = self.asking(FAKE_SLOWER="2,1", FAKE_SPEEDS_UP=50)
        self.assertEqual(said, "3x is as slow as it gets")
        self.assertAlmostEqual(made[1.0], 1.0, delta=0.2)
        self.assertRegex(events[-1]["record"]["verdict"]["reason"],
                         r"^Asked for 2x, it went at (2\.[01]|1\.\d)x for the first 5\d MB, and then at \d\.\dx\. "
                         r"Asked for 1x, it went at (1\.[01]|0\.\d)x for the first 5\d MB, and then at (3\.0|2\.\d)x\. "
                         r"A speed only counts if the drive keeps to it\. How slowly")
        self.assertEqual(self.speeds(), [4.0, 3.0])
        self.assertRegex(self.cli("settings")[1], r"for the first 5\d MB, and then at")

    def test_a_drive_that_takes_the_disc_for_a_burned_one(self):
        """Some do that after a burn with their laser on low, until they look at the disc afresh or have to erase it."""
        for fault, erased in (("fooled", 0), ("convinced", 2)):
            with self.subTest(fault), mock.patch.object(writer, "erase", wraps=writer.erase) as erase:
                made, title, events = self.asking(FAKE_SLOWER="2,1", FAKE_DRIVE=fault)
                self.assertEqual((title, sorted(made)), ("It also does 2x and 1x", [1.0, 2.0]))
                self.assertEqual(erase.call_count, erased)
                self.assertNotIn("so erase it", " ".join(e["text"] for e in events if e["event"] == "log"))
                self.assertEqual([e["stage"] for e in events if e["event"] == "stage"], ["slower"])

    def test_a_drive_that_gives_up_at_one_of_them(self):
        """It is asked for the other one all the same."""
        real = writer.run

        def run(*args, **options):
            made = real(*args, **options)
            if args[4] == 2770:
                made.stopped = "write error at sector 5"
            return made
        with mock.patch.object(writer, "run", side_effect=run):
            made, title, events = self.asking(FAKE_SLOWER="2,1")
        self.assertEqual(title, "It also does 1x")
        self.assertEqual(sorted(made), [1.0, 2.0])
        self.assertIn("Asked for 2x, it gave up. Asked for 1x, it went at ", events[-1]["record"]["verdict"]["reason"])
        self.assertEqual(self.speeds(), [4.0, 3.0, 1.0])
        self.assertFalse(self.about()["slower"]["known"], "2x is still open")
        self.assertEqual(slower.to_share(signs.notes(DRIVE)), {CODE: {"slowest": 3.0, "asked": [1.0], "works": [1.0]}})

        def refuse(*args, **options):
            if args[4] == 1385:
                raise DriveError("it will not have it")
            return run(*args, **options)
        with mock.patch.object(writer, "run", side_effect=refuse):
            _made, title, events = self.asking(FAKE_SLOWER="2,1")
        self.assertEqual(title, "The drive did not go along with it")
        self.assertEqual(events[-1]["record"]["verdict"]["reason"], "It gave up: it will not have it.")
        self.assertEqual(slower.to_share(signs.notes(DRIVE)), {})
        with mock.patch.object(writer, "run", side_effect=DriveError("nothing works")):
            self.assertIn("nothing works", self.cli("slower")[2])

    def test_how_long_to_watch(self):
        self.put_in("dvd", FAKE_SPEEDS="4,3")
        self.assertIn("each speed has to be watched for at least 32 MB", self.cli("slower", "--mb", "10")[2])
        with mock.patch.object(writer, "run", wraps=writer.run) as run:
            self.assertEqual(self.cli("slower", "--mb", "40")[0], 0)
            self.assertEqual({call.args[2] for call in run.call_args_list}, {40 * 512})

    def test_a_burn_that_does_not_keep_to_its_speed(self):
        fast = r"it went at (3\.0|2\.[5-9])x\."
        for speed, up, said, how in (
                ("1", 34, r"keep to 1x: from 3\d MB on, " + fast, r"1x for the first 3\d MB and then 3x"),
                ("1", 0, "keep to 1x: " + fast, "3x in place of 1x"), ("4", 0, None, "4x"), ("3", 34, None, "3x")):
            with self.subTest(speed, up=up):
                self.new_disc("dvd", FAKE_SPEEDS="4,3", FAKE_SLOWER="1", FAKE_SPEEDS_UP=up)
                slower.remember(DRIVE, disc(), found((2, 3.0), (1, 1.0)))
                code, out, _err = self.burn("--speed", speed, "--after", "none")
                self.assertEqual(code, 0)
                self.assertRegex(out, "The drive did not " + said) if said else self.assertNotIn("did not keep", out)
                record = self.result("burn")
                self.assertRegex(versus.how(record), f"^{how}, fully erased or new$")

    def test_an_answer_from_before_1x_was_asked_for_as_well(self):
        """Version 0.14.0 did not ask for 1x if a drive turned down 2x."""
        self.put_in("dvd", FAKE_SPEEDS="4,3")
        slower.remember(DRIVE, disc(), {**found((2, 3.0)), "not_asked": [1.0]})
        self.assertFalse(self.about()["slower"]["known"])
        self.assertEqual(self.cli("slower")[0], 0)
        self.assertTrue(self.about()["slower"]["known"])

    def test_drives_learn_from_others_of_their_kind(self):
        self.put_in("dvd", FAKE_SPEEDS="4,3", FAKE_SLOWER="1")
        self.be_signed_in()
        self.assertEqual(self.cli("settings")[0], 0)
        path, = shared.waiting()
        shared._settle([path])                          # as if it were on GitHub now
        self.assertEqual(shared.waiting(), [])
        self.assertEqual(self.cli("slower")[0], 0)
        self.assertEqual(shared.waiting(), [path], "there is something new about it")
        self.assertEqual(signs.files(), [path])
        data, text = shared.contents(path)
        self.assertEqual(data["slower"], {CODE: {"slowest": 3.0, "asked": [2.0, 1.0], "works": [1.0]}})
        self.assertIn("\nDVD-RW FAKEDISC0001: It also does 1x", text)
        no = {**data, "slower": {CODE: {"slowest": 3.0, "asked": [2.0, 1.0], "works": []}}}
        for others, works in (([data], [1.0]), ([data, no], []), ([data, no, data], [1.0])):
            row, = shared.combine([{**d, "by": str(n)} for n, d in enumerate(others)])["drives"]
            self.assertEqual(row["slower"], {CODE: {"slowest": 3.0, "works": works, "drives": len(others)}})
        with open(crowd.file(), "w", encoding="utf-8") as f:
            json.dump(shared.combine([{**data, "by": "a"}]), f)
        os.remove(path)
        self.assertEqual(self.speeds(), [4.0, 3.0, 1.0])
        self.assertNotIn("slower", [s["key"] for s in self.about()["auto"]["steps"]], "nobody has to do that twice")
        self.assertFalse(self.about()["slower"]["known"], "but anybody can")
        self.assertIn("DVD-RW FAKEDISC0001, says somebody else with this drive: It also does 1x.",
                      self.cli("settings")[1])

    def test_what_nobody_can_have_found(self):
        self.put_in("dvd", FAKE_SPEEDS="4,3")
        self.assertEqual(self.cli("slower")[0], 0)
        good = shared.contents(signs.files()[0])[0]
        self.assertIsNone(shared.problem_with(good))
        one = good["slower"][CODE]
        for change in ({"works": [3.0]}, {"works": [0.5], "asked": [0.5]}, {"x": 1}, {"slowest": "3"}, {"asked": []},
                       {"asked": [[1.0]]}, {"works": [2.0], "asked": [1.0]}, {"works": None}):
            with self.subTest(str(change)):
                self.assertIsNotNone(shared.problem_with({**good, "slower": {CODE: {**one, **change}}}))
        for bad in ({CODE: []}, {"x" * 40: one}, []):
            with self.subTest(str(bad)):
                self.assertIsNotNone(shared.problem_with({**good, "slower": bad}))

    def test_stopping(self):
        with mock.patch.object(writer.Writer, "write", side_effect=KeyboardInterrupt):
            self.assertEqual(self.cli("slower")[0], 130)
        self.assertEqual(slower.known(DRIVE), {})

    def test_a_drive_that_changes_its_speed_on_the_way(self):
        """At 4x, a burn is not like the next one from there on. So the switches of the drive are compared at 3x."""
        def made(*args, **env):
            self.new_disc("dvd", **{"FAKE_SPEEDS": "4,3", "FAKE_STEP": "2.2,3", **env})
            code, events = self.events(*args)
            self.assertEqual(code, 0)
            return events, [(len(e["switches"]), e["n"], e["count"]) for e in events if e["event"] == "trial"]
        with mock.patch.multiple(writer, PIECE=128, STEP=32):  # this whole test fits in 4 MiB
            events, tried = made("auto", "--yes")
            self.assertIn("This drive goes from 3x to 4x on the way. From there on, burns can differ a lot by "
                          "themselves. So the switches are compared at 3x, where it does not do that.",
                          [e["text"] for e in events if e["event"] == "log"])
            self.assertEqual(tried, [(n, at, 8) for at, n in enumerate((0, 4, 2, 2, 2, 2, 2, 2))])
            self.assertEqual([e["n"] for e in events if e["event"] == "burned"], list(range(8)))
            kept = self.result("tune")["trials"]
            self.assertEqual((kept["x"], len(kept["burns"])), (3.0, 8))
            self.assertFalse([b for b in kept["burns"] if "changed" in b])
            first, second = ({s["key"]: s["minutes"] for s in e["steps"]} for e in events if e["event"] == "plan")
            self.assertAlmostEqual(second["trials"], first["trials"] * 8 / 7, delta=0.2)

            _events, tried = made("tune", "--yes", "--try-switches", "--untested")
            self.assertEqual((tried[:3], len(tried)), ([(0, 0, 8), (0, 1, 9), (4, 2, 9)], 9))
            self.assertEqual(self.result("tune")["trials"]["x"], 3.0)

            _events, tried = made("auto", "--yes", FAKE_SPEEDS="4")         # and this one has nothing else on offer
            self.assertEqual(len(tried), 7)
            self.assertEqual(self.result("tune")["trials"]["x"], 4.0)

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
        slower.remember(DRIVE, disc(), found((1, 1.0), slowest=2.0))
        self.put_in("dvd", FAKE_SLOWER=1)
        code, out, err = self.cli("tune", "--yes", "--untested")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Burns best at 4x", out)
        self.assertRegex(out, r"\n1x: error score \d+")
        self.assertEqual(forge.outlook(self.open()[1])["speeds"][-1][0], 2.0)        # nothing says which drive that is


if __name__ == "__main__":
    unittest.main()
