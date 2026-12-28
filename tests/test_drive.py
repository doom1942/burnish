# Burnish tests: what a drive says about itself, telling its hidden switches apart, the settings of other makers, its
# DVD region, and looking at single sectors.
#
# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""With FAKE_SIGNS, the burn switches of the simulated drive really do something. Its letters say what: h for
HyperTuning, o for Online HyperTuning and s for OverSpeed, in the order of switches A, B and C."""
import contextlib
import gzip
import json
import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import inbox  # noqa: E402
import test_forge  # noqa: E402
from test_burning import WithDisc  # noqa: E402
from test_burnish import connect  # noqa: E402

from burnish import (  # noqa: E402
    auto,
    crowd,
    drive,
    explore,
    files,
    images,
    makers,
    mmc,
    shared,
    signs,
    switches,
    writer,
)

DRIVE = "ASUS SDRW-08D2S-U FAKE"


def tries(speeds=(8, 6, 4), **seconds):
    """What the drive did, with the seconds that it took each time: none=[12, 13], a=[30, 31]..."""
    return [{"switches": [] if key == "none" else [key], "speeds": list(speeds), "laser_s": s}
            for key, all_of_them in seconds.items() for s in all_of_them]


class Clock:
    """Time that also passes when the simulated drive says that it would have been busy with its laser. It takes none
    for that, so these tests are quick, and a busy computer makes no difference."""

    def __init__(self, path):
        self.path = path

    def monotonic(self):
        with contextlib.suppress(OSError, ValueError), open(self.path, encoding="ascii") as f:
            return time.monotonic() + float(f.read())
        return time.monotonic()

    def __getattr__(self, name):
        return getattr(time, name)


class WithClock(test_forge.Small):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(writer, "time", Clock(self.clock()))
        patcher.start()
        self.addCleanup(patcher.stop)

    def clock(self):
        return os.path.join(self.folder, "clock")

    def put_in(self, kind, **env):
        super().put_in(kind, **{"FAKE_PACE": 1000, "FAKE_CLOCK": self.clock(), "FAKE_SIGNS": "hos", **env})


class TestJudging(unittest.TestCase):
    PLAIN = (12.1, 12.4, 11.9, 12.0, 12.2)

    def names(self, made, there=("a", "b", "c")):
        found = signs.judge(made, there)
        return {key: sign["is"] for key, sign in found.items()}, found

    def test_the_one_that_takes_longer_is_hypertuning(self):
        names, found = self.names(tries(none=self.PLAIN, a=(30, 31, 30.5, 29), b=(12.1, 12.3), c=(12, 12.2)))
        self.assertEqual(names, {"a": "hypertuning", "b": None, "c": None})
        self.assertIn("the drive takes 30 seconds to set its laser before a burn, and 12 without it", found["a"]["why"])
        self.assertIn("the same speeds and took 12 seconds for its laser either way", found["b"]["why"])
        told = signs.verdict(found)
        self.assertEqual(told["title"], "Your drive has HyperTuning")
        self.assertIn("The other two have not shown what they are yet", told["reason"])

    def test_it_goes_by_what_happens_and_not_by_the_order(self):
        names, _found = self.names(tries(none=self.PLAIN, a=(12.1, 12.3), b=(30, 31, 30.5, 29), c=(12, 12.2)))
        self.assertEqual(names, {"a": None, "b": "hypertuning", "c": None})

    def test_a_faster_speed_is_overspeed(self):
        """Even if it takes longer to set the laser for that."""
        made = tries(none=self.PLAIN) + tries((12, 8, 6, 4), c=(20, 21, 20, 20))
        names, found = self.names(made, ["c"])
        self.assertEqual(names, {"c": "overspeed"})
        self.assertIn("offers 12x for this kind of disc, and 8x without it", found["c"]["why"])

    def test_the_last_one_is_what_is_left(self):
        made = tries(none=self.PLAIN, a=(30, 31, 30.5, 29), b=(12, 12)) + tries((12, 8), c=(12, 12))
        names, found = self.names(made)
        self.assertEqual(names, {"a": "hypertuning", "b": "online-hypertuning", "c": "overspeed"})
        self.assertIn("the other two are known now", found["b"]["why"])
        self.assertEqual(signs.verdict(found)["title"], "Your drive has HyperTuning, Online HyperTuning and OverSpeed")
        # but not on a drive that only has two of them, because then it can be either
        self.assertEqual(self.names(made, ["a", "b"])[0], {"a": "hypertuning", "b": None})

    def test_luck_does_not_count(self):
        for made in (tries(none=self.PLAIN, a=(30, 31)),                    # not often enough
                     tries(none=(12, 30, 13, 29, 12), a=(30, 12, 31, 13)),  # it is all over the place
                     tries(none=self.PLAIN, a=(13.5, 13.4, 13.6, 13.5)),    # too small a difference
                     tries(none=(60, 61, 60, 62, 61), a=(66, 67, 66, 68))):
            with self.subTest(str(made)[:60]):
                self.assertEqual(self.names(made, ["a"])[0], {"a": None})
        _names, found = self.names(tries(none=self.PLAIN, a=(30, 31)), ["a"])
        self.assertIn("That was not often enough to be certain", found["a"]["why"])
        self.assertEqual(signs.verdict(found)["title"], "Nothing gave the switches away")

    def test_the_first_try_does_not_count(self):
        slow_start = [{"switches": [], "speeds": [8], "laser_s": 40, "first": True}]
        self.assertEqual(self.names(slow_start + tries(none=self.PLAIN, a=(30, 31, 30.5, 29)), ["a"])[0],
                         {"a": "hypertuning"})

    def test_two_that_take_longer(self):
        both = tries(none=self.PLAIN, a=(45, 46, 45, 47), b=(20, 21, 20, 22))
        self.assertEqual(self.names(both, ["a", "b"])[0], {"a": "hypertuning", "b": None}, "it is the slower one")
        both = tries(none=self.PLAIN, a=(30, 31, 30, 32), b=(30, 31, 31, 30))
        names, found = self.names(both, ["a", "b"])
        self.assertEqual(names, {"a": None, "b": None})
        self.assertIn("But so it does with another switch", found["a"]["why"])

    def test_a_burn_that_stops_now_and_then(self):
        stripes = [{"switches": key, "stops": n} for key, all_of_them in (
            ([], (1, 0, 1, 2, 1, 0)), (["b"], (9, 12, 8, 10, 11, 9)), (["a"], (1, 1, 0, 2, 1, 1))) for n in all_of_them]
        names, found = self.names(stripes)
        self.assertEqual(names, {"a": None, "b": "online-hypertuning", "c": None})
        self.assertIn("stopped 9.8 times in each part of a test burn, and without it 0.8 times", found["b"]["why"])
        self.assertIn("no burn stopped more often", found["a"]["why"])
        self.assertEqual(found["c"]["why"], "It has not been tried yet.")

    def test_chance(self):
        self.assertAlmostEqual(signs.chance([3, 4], [1, 2]), 1 / 6)
        self.assertAlmostEqual(signs.chance([5, 6, 7, 8], [1, 2, 3, 4, 4.5]), 1 / 126)
        self.assertEqual(signs.chance([1, 1], [1, 1]), 1)
        self.assertLess(signs.chance(list(range(20, 32)), list(range(12))), 0.001)      # too many to try all ways

    def test_names_take_the_place_of_letters(self):
        text = "6x, then 4x with switch A on. Switch B on: no clear difference. Bandswitch A"
        self.assertEqual(switches.translate(text, {}), text)
        self.assertEqual(switches.translate(text, {"a": "HyperTuning"}),
                         "6x, then 4x with HyperTuning on. Switch B on: no clear difference. Bandswitch A")


class TestWhatADriveSays(WithDisc):
    def about(self, **env):
        self.use(BURNISH_RESULTS=self.folder, **env)
        code, out, err = self.cli("settings", "--json", "--shared")
        self.assertEqual((code, err), (0, ""))
        return json.loads(out)

    def test_every_page_of_settings(self):
        about = self.about(FAKE_DRIVE="secret")
        self.assertEqual([page[0] for page in about["pages"]], [0x05, 0x2A, 0x2B, 0x30])
        self.assertEqual((about["made_by"], about["drive"]), ("Lite-On", DRIVE))
        self.assertEqual([explore.in_words(s) for s in about["not_known"]], ["page 2Bh, byte 3, bits 5 and 4"])
        self.assertEqual([s["name"] for s in about["switches"]],
                         ["SmartBurn off", "Switch A, probably HyperTuning", "Switch B, probably Online HyperTuning",
                          "Switch C, probably OverSpeed"])
        self.assertIn("Nobody has checked on this drive yet", about["switches"][1]["text"])
        text = self.cli("settings")[1]
        for part in ("made by Lite-On", "burnish settings --identify", "page 2Bh, byte 3, bits 5 and 4"):
            self.assertIn(part, text)

    def test_a_drive_that_hands_them_out_one_by_one(self):
        self.assertEqual([page[0] for page in self.about(FAKE_DRIVE="one")["pages"]], [0x05, 0x2A, 0x30])

    def test_nothing_is_unknown_about_the_real_one(self):
        """The page of a real SDRW-08D2S-U: four switches, and two bytes that count how often a burn stopped."""
        real = test_forge.TestSwitches
        page = {switches.PAGE: (real.PAGE, real.MASK)}
        self.assertEqual(explore.not_known(page, 0x2E), [])
        self.assertEqual(explore.in_words(explore.not_known(page, 0)[0]), "page 30h, byte 1, bits 5, 3, 2 and 1")
        self.assertEqual(switches.Switches(real.Session(real.PAGE, real.MASK)).stops(), 27)

    def test_who_made_it(self):
        def made_by(vendor, connection):
            return explore.made_by(drive.Drive("", "", "", vendor, "", "", "", connection))
        self.assertEqual([made_by(*of) for of in (
            ("ASUS", "USB 1c6b:a223"), ("ASUS", "USB 152e:2571"), ("HL-DT-ST", "USB 13fd:0840"), ("PIONEER", "SATA"),
            ("ASUS", "SATA"), ("hp", "USB 03f0:1234"))], ["Lite-On", "LG", "LG", "Pioneer", None, None])

    def test_it_is_kept_without_how_it_is_set(self):
        self.about()
        kept = signs.notes(DRIVE)["about"]
        self.assertEqual(kept["has"], ["smartburn-off", "a", "b", "c"])
        self.assertTrue({"switches", "settings", "region"}.isdisjoint(kept))
        self.assertEqual(explore.keep({**kept, "switches": [], "buffer_kb": None}), signs.files()[0])
        self.assertEqual(signs.notes(DRIVE)["about"]["buffer_kb"], kept["buffer_kb"], "macOS cannot always ask for "
                                                                                      "that")


class TestTellingApart(WithClock):
    """On a blank disc, which stays blank."""

    def identify(self):
        code, out, err = self.cli("settings", "--identify", "--out-dir", self.folder)
        self.assertEqual((code, err), (0, ""))
        return out

    def test_the_whole_way(self):
        self.put_in("dvd+r")
        out = self.identify()
        self.assertIn("Your drive has HyperTuning, Online HyperTuning and OverSpeed", out)
        self.assertFalse(os.path.exists(self.disc), "something was burned")
        self.assertEqual(signs.names(DRIVE), {"a": "HyperTuning", "b": "Online HyperTuning", "c": "OverSpeed"})
        record = self.result("settings")
        order = [t["switches"] for t in record["tries"]]
        self.assertEqual(order[:10], [[], [], ["a"], ["b"], ["c"], [], ["c"], ["b"], ["a"], []])
        self.assertEqual(order[10:14], [["a"], [], ["a"], []], "the one that did something is tried again")
        page = self.saved_page("settings")
        for text in ("<h1>Your drive has HyperTuning", "How long the drive took to set its laser", ">HyperTuning on<",
                     "the disc is still blank"):
            self.assertIn(text, page)
        with connect() as session:
            self.assertEqual(switches.Switches(session).now, 0, "they were not put back")
        # from now on, they go by their names
        names = [s["name"] for s in json.loads(self.cli("settings", "--json")[1])["switches"]]
        self.assertEqual(names, ["SmartBurn off", "HyperTuning", "Online HyperTuning", "OverSpeed"])
        self.assertEqual(self.cli("show", self.paths(".json")[-1])[0], 0)
        self.assertEqual(self.cli("report", self.paths(".json")[-1])[0], 0)

    def test_a_drive_with_another_order(self):
        self.put_in("dvd-r", FAKE_SIGNS="sho")
        self.identify()
        self.assertEqual(signs.names(DRIVE), {"a": "OverSpeed", "b": "HyperTuning", "c": "Online HyperTuning"})
        self.assertEqual(signs.tuner(DRIVE, 0x2E), 0x04)

    def test_a_drive_that_gives_nothing_away(self):
        self.put_in("dvd+r", FAKE_SIGNS="---")
        self.assertIn("Nothing gave the switches away", self.identify())
        self.assertEqual((signs.names(DRIVE), signs.tuner(DRIVE, 0x2E)), ({}, 0x02))
        about = json.loads(self.cli("settings", "--json")[1])["switches"][1]
        self.assertEqual((about["name"], about["sure"]), ("Switch A, probably HyperTuning", False))
        self.assertIn("nothing gave it away", about["text"])
        self.assertFalse(signs.to_find_out(DRIVE, {"profile": 0x1B, "disc_status": "blank"}, 0x2E), "once is enough")

    def test_a_drive_that_only_sets_its_laser_when_a_burn_starts(self):
        self.put_in("dvd+r", FAKE_LASER_PACE=100000)
        self.assertIn("only sets its laser once a burn starts", self.identify())
        seconds = [t["laser_s"] for t in self.result("settings")["tries"]]
        self.assertEqual((len([s for s in seconds if s is not None]), seconds[-1]), (5, None))
        self.assertEqual(signs.names(DRIVE), {"c": "OverSpeed"})        # the speeds show it all the same

    def test_a_disc_that_will_not_do(self):
        for kind, why in (("dvd", "HyperTuning is for DVD+R and DVD-R"), ("dvd+rw", "and this is a DVD+RW")):
            self.put_in(kind)
            with self.subTest(kind):
                self.assertIn(why, self.cli("settings", "--identify")[2])
        self.put_in("dvd+r")
        self.fill()
        self.assertIn("takes a blank disc", self.cli("settings", "--identify")[2])

    def test_a_test_burn_finds_the_one_that_stops(self):
        """The drive counts for itself how often it does. The other two do nothing here, so that it is not the last
        one that is left."""
        self.put_in("dvd+r", FAKE_BLOCKS=65536, FAKE_SIGNS="-o-")
        code, out, _err = self.tune("--try-switches", "--speeds", "4", "--out-dir", self.folder)
        self.assertEqual(code, 0)
        self.assertIn("Your drive has Online HyperTuning", out)
        record = self.result("tune")
        self.assertEqual({key: sign["is"] for key, sign in record["signs"].items()},
                         {"a": None, "b": "online-hypertuning", "c": None})
        self.assertIn("4x with switch B on", [w["name"] for w in record["ways"]])       # the file stays as it was
        self.assertIn("4x with Online HyperTuning on", self.saved_page("tune"))
        self.assertIn("Your drive has Online HyperTuning", self.saved_page("tune"))
        self.assertIn("4x with Online HyperTuning on", self.cli("show", self.paths(".json")[-1])[1] + out)

    def test_somebody_who_saw_the_light_blink(self):
        self.put_in("dvd+r")
        self.assertEqual(self.cli("settings", "--blinks", "b")[0], 0)
        self.assertEqual(signs.names(DRIVE), {"b": "HyperTuning"})
        self.assertIn("blinks twice in a row", signs.known(DRIVE)["b"]["why"])

    def test_what_is_certain_stays(self):
        self.put_in("dvd+r")
        signs.remember(DRIVE, {"a": {"is": "hypertuning", "why": "Yes."}, "b": {"is": None, "why": "No idea."}})
        signs.remember(DRIVE, {"a": {"is": None, "why": "Not this time."}, "b": {"is": None, "why": "Still none."}})
        self.assertEqual(signs.known(DRIVE), {"a": {"is": "hypertuning", "why": "Yes."},
                                              "b": {"is": None, "why": "Still none."}})

    def test_no_two_can_be_the_same(self):
        self.use(BURNISH_RESULTS=self.folder)
        sure, none = {"is": "hypertuning", "why": "It took longer."}, {"is": None, "why": "Nothing."}
        signs.remember(DRIVE, {"a": sure, "b": none, "c": none})
        signs.remember(DRIVE, {"a": none, "b": sure, "c": none})            # the later one counts
        self.assertEqual({key: sign["is"] for key, sign in signs.known(DRIVE).items()},
                         {"a": None, "b": "hypertuning", "c": None})
        theirs = {"a": sure, "c": {"is": "overspeed", "why": "Yes."}}
        with mock.patch.object(signs, "_from_others", return_value=theirs):
            self.assertEqual(signs.names(DRIVE), {"b": "HyperTuning", "c": "OverSpeed"})

    def test_auto_finds_out_with_the_first_blank_disc(self):
        self.put_in("dvd+r")
        with mock.patch.multiple(auto, SHORTEST=4096):
            code, events = self.events("auto", self.image, "--yes", "--no-warm-up", "--out-dir", self.folder)
        self.assertEqual(code, 0)
        plan = next(e for e in events if e["event"] == "plan")
        self.assertEqual([s["key"] for s in plan["steps"]], ["switches", "write", "verify", "quality"])
        tried = [e for e in events if e["event"] == "try"]
        self.assertEqual((tried[0]["count"], tried[-1]["count"], len(tried)), (14, 14, 14))
        self.assertIn("HyperTuning", next(e for e in events if e["event"] == "signs")["record"]["verdict"]["title"])
        with open(self.disc, "rb") as f:                                # and the same disc was burned after that
            self.assertEqual(f.read(self.SIZE), self.content)
        # the next one does not need that any more, and knows what to call it
        os.remove(self.disc)
        plan = next(e for e in self.events("auto", self.image, "--yes", "--no-warm-up", "--out-dir", self.folder)[1]
                    if e["event"] == "plan")
        self.assertEqual([s["key"] for s in plan["steps"]], ["write", "verify", "quality"])
        self.assertNotIn("switch", plan["text"])


    def test_a_burn_goes_on_if_that_goes_wrong(self):
        self.put_in("dvd+r")
        with mock.patch.multiple(auto, SHORTEST=4096), \
                mock.patch.object(signs.Trial, "run", side_effect=drive.DriveError("the laser would not have it")):
            code, out, err = self.cli("auto", self.image, "--yes", "--no-warm-up", "--out-dir", self.folder)
        self.assertEqual((code, err), (0, ""))
        self.assertIn("could not be found out: the laser would not have it. It goes on without that.", out)
        with open(self.disc, "rb") as f:
            self.assertEqual(f.read(self.SIZE), self.content)
        self.assertIn("went wrong: the laser would not have it", signs.known(DRIVE)["a"]["why"])
        self.assertFalse(signs.to_find_out(DRIVE, {"profile": 0x1B, "disc_status": "blank"}, 0x2E), "once is enough")


class TestSoFar(WithClock):
    """What Burnish has found out about a drive until now."""

    def about(self):
        code, events = self.events("settings")
        self.assertEqual(code, 0)
        return next(e for e in events if e["event"] == "settings")["about"]

    def test_everything_that_there_is_to_find_out(self):
        self.put_in("dvd+r", FAKE_BLOCKS=65536, FAKE_LASER="a", FAKE_DRIVE="secret")
        about = self.about()
        self.assertEqual([(step["key"], step["done"]) for step in about["so_far"]],
                         [("speeds", False), ("slower", False), ("warm", False), ("trials", False),
                          ("switches", False), ("helps", False)])
        self.assertIn("about an hour and a half", about["so_far"][0]["text"])
        self.assertIn("The laser stays on low, so nothing is burned", about["so_far"][1]["text"])
        self.assertIn("takes a blank DVD+R or DVD-R", about["so_far"][4]["text"])
        self.assertEqual(about["not_known"][0]["text"], "page 2Bh, byte 3, bits 5 and 4")
        self.assertEqual((about["region"]["text"], about["regions"][1][0]),
                         ("Not set yet. It can still be changed 5 times", 2))
        self.assertEqual(about["file"], signs.files()[0])
        self.assertEqual(self.tune("--try-switches", "--speeds", "4", "--out-dir", self.folder)[0], 0)
        steps = {step["key"]: step for step in self.about()["so_far"]}
        self.assertEqual([key for key, step in steps.items() if step["done"]], ["speeds", "switches", "helps"])
        self.assertEqual(steps["switches"]["text"], "This drive has HyperTuning, Online HyperTuning and OverSpeed.")
        self.assertRegex(steps["helps"]["text"], r"^DVD\+R FAKEDISC-R01-001: \d+% fewer errors\.$")
        self.assertIn("Burns best with HyperTuning on", steps["speeds"]["text"])
        self.assertIn("yes Which of its hidden switches", self.cli("settings")[1])
        for command in ("learned", "discs", "database"):
            self.assertEqual(self.cli(command)[0], 0)
        self.assertIn("Burns best with HyperTuning on", self.cli("learned")[1])

    def test_lists_of_many_drives(self):
        """Each row goes by what is known about its own drive."""
        self.use(BURNISH_RESULTS=self.folder)
        other = "ASUS SDRW-08D2S-U LG00"
        signs.remember(DRIVE, {"a": {"is": "hypertuning", "why": "It took longer."}})
        rows = [{"drive": name, "text": "6x with switch A on", "keys": ["a"]} for name in (DRIVE, other, DRIVE)]
        self.assertEqual([row["text"] for row in signs.translated(rows)],
                         ["6x with HyperTuning on", "6x with switch A on", "6x with HyperTuning on"])
        self.assertEqual({row["keys"][0] for row in signs.translated(rows)}, {"a"})

    def test_a_drive_without_hidden_switches(self):
        self.use(FAKE_MAKER="lg")
        self.assertEqual([step["key"] for step in self.about()["so_far"]], ["speeds", "slower", "warm"])

    def test_what_the_disc_in_the_drive_is_good_for(self):
        def outlook(kind, **env):
            self.put_in(kind, **env)
            told = next(e for e in self.events("info")[1] if e["event"] == "info")["auto"]
            return told["tells_apart"], told["will_tell_apart"]
        self.assertEqual([outlook(kind) for kind in ("dvd+r", "dvd-r", "dvd", "dvd+rw")],
                         [(True, True), (True, True), (False, False), (False, False)])
        self.assertEqual(outlook("dvd+r", FAKE_MAKER="lg"), (False, False))
        signs.remember(DRIVE, {"a": {"is": None, "why": "Nothing gave it away."}})
        self.assertEqual(outlook("dvd+r", FAKE_MAKER=""), (True, False), "once is enough")

    def test_what_it_is_not(self):
        """If another switch is HyperTuning, the one that was thought to be it no longer is."""
        with connect() as session:
            told = switches.Switches(session).describe({"b": {"is": "hypertuning", "why": "It took longer."}})
        self.assertEqual([(s["name"], s["is"], s["sure"]) for s in told],
                         [("SmartBurn off", None, True), ("Switch A", None, False),
                          ("HyperTuning", "hypertuning", True), ("Switch C, probably OverSpeed", "overspeed", False)])
        self.assertIn("It is not HyperTuning", told[1]["text"])
        self.assertEqual([s["turns_off"] for s in told], ["SmartBurn", None, None, None])


class TestOtherMakers(WithDisc):
    def settings(self, maker, *changes, fault=""):
        self.use(FAKE_MAKER=maker, FAKE_KEPT=os.path.join(self.folder, "kept"), FAKE_DRIVE=fault,
                 BURNISH_RESULTS=self.folder)
        code, out, err = self.cli("settings", "--json", *[part for change in changes for part in ("--set", change)])
        return {s["key"]: s["now"] for s in json.loads(out)["settings"]} if code == 0 else err

    def test_a_plextor(self):
        usual = {"powerec": "on", "varirec-dvd": "off", "varirec-cd": "off", "gigarec": "off", "speedread": "off"}
        self.assertEqual(self.settings("plextor"), usual)
        changed = self.settings("plextor", "powerec=off", "varirec-dvd=-3", "gigarec=0.9", "speedread=on")
        self.assertEqual(changed, {**usual, "powerec": "off", "varirec-dvd": "-3", "gigarec": "0.9", "speedread": "on"})
        self.assertEqual(self.settings("plextor"), changed, "the drive keeps them")
        self.assertEqual(self.settings("plextor", "varirec-dvd=off")["varirec-dvd"], "off")

    def test_a_pioneer(self):
        usual = {"quiet": "standard", "dvd-speed": "usual", "pureread": "off", "low-peak": "off", "soft-tray": "off",
                 "light-off": "off"}
        self.assertEqual(self.settings("pioneer"), usual)
        new = {"quiet": "quiet", "dvd-speed": "optimal", "pureread": "perfect", "low-peak": "on", "soft-tray": "on",
               "light-off": "on"}
        self.assertEqual(self.settings("pioneer", *(f"{key}={value}" for key, value in new.items())), new)
        self.assertEqual(self.settings("pioneer", "pureread=master")["pureread"], "master")

    def test_what_goes_wrong(self):
        self.assertIn("did not take that. PoweRec is still on", self.settings("plextor", "powerec=off", fault="deaf"))
        self.assertIn("PoweRec can be off, on", self.settings("plextor", "powerec=maybe"))
        self.assertIn("no setting called quiet. There are: powerec", self.settings("plextor", "quiet=quiet"))
        self.assertIn("no setting called powerec\n", self.settings("", "powerec=off"))
        self.assertIn("such as powerec=off, and not powerec", self.settings("plextor", "powerec"))

    def test_makers_that_never_said_how(self):
        self.use(FAKE_MAKER="benq", BURNISH_RESULTS=self.folder)
        self.assertIn("BenQ drives also have SolidBurn, WOPC and OverSpeed", self.cli("settings")[1])
        self.assertIsNone(makers.not_published("PLEXTOR"))

    def test_nobody_else_is_asked(self):
        """Some of these commands mean something else to the drives of other makers."""
        with connect() as session, mock.patch.object(session, "execute") as asked:
            self.assertEqual(makers.settings(session, "ASUS"), [])
            asked.assert_not_called()


class TestRegion(WithDisc):
    def test_the_five_times(self):
        self.use(FAKE_KEPT=os.path.join(self.folder, "kept"))
        self.assertEqual(self.cli("region")[1], "No DVD region set yet, which can still be changed 5 times.\n")
        self.assertIn("uses up one of the 5 times", self.cli("region", "--set", "2")[2])
        self.assertIn("DVD region 2 (Europe", self.cli("region", "--set", "2", "--yes")[1])
        self.assertIn("is set to region 2 already", self.cli("region", "--set", "2", "--yes")[2])
        for n, said in ((1, "3 times"), (3, "2 times"), (4, "once"), (5, "cannot be changed any more")):
            self.assertIn(said, self.cli("region", "--set", str(n), "--yes")[1])
        self.assertIn("as often as it can be", self.cli("region", "--set", "2", "--yes")[2])

    def test_a_drive_without_one(self):
        self.use(FAKE_DRIVE="free")
        self.assertEqual(self.cli("region")[1], "Plays DVDs from every region.\n")
        self.assertIn("nothing to set", self.cli("region", "--set", "2", "--yes")[2])

    def test_bytes(self):
        """As in MMC-5: every region has a bit that is 0 if the drive plays it."""
        self.assertEqual(mmc.report_region().hex(), "a40000000000000000080800")
        self.assertEqual([part.hex() for part in mmc.set_region(2)], ["a30000000000000000080600", "00060000fd000000"])
        self.assertEqual(mmc.parse_region(bytes.fromhex("0006000064fd0100")),
                         {"region": 2, "left": 4, "enforced": True})
        self.assertEqual(mmc.parse_region(bytes.fromhex("0006000025000100"))["region"], None)


class TestClosing(WithDisc):
    def leave_open(self, kind):
        with contextlib.suppress(FileNotFoundError):
            os.remove(self.disc)
        self.put_in(kind)
        self.fill()
        with open(self.disc + ".open", "wb"):
            pass

    def test_every_kind(self):
        for kind in ("cd", "cdrw", "dvd-r", "dvd", "dvd+r", "dvd+rdl"):
            self.leave_open(kind)
            with self.subTest(kind):
                self.assertTrue(self.cli("info", "--json")[1].count('"incomplete"'))
                code, out, err = self.cli("close", "--yes")
                self.assertEqual((code, err), (0, ""))
                self.assertIn("Closed. Other drives and players can read it now.", out)
                self.assertFalse(os.path.exists(self.disc + ".open"))

    def test_what_cannot_be_closed(self):
        self.put_in("dvd+r")
        self.assertIn("nothing on this disc", self.cli("close", "--yes")[2])
        self.fill()
        self.assertIn("closed already", self.cli("close", "--yes")[2])
        self.assertIn("nothing can be added to the disc any more. Add --yes", self.cli("close")[2])


class TestSectors(WithDisc):
    def setUp(self):
        super().setUp()
        with gzip.open(os.path.join(HERE, "discs", "udf-2.50.img.gz")) as f:
            self.image_of_disc = f.read()
        with open(self.disc, "wb") as f:
            f.write(self.image_of_disc)

    def test_one(self):
        code, out, _err = self.cli("sector", "256")
        lines = out.splitlines()
        self.assertEqual((code, len(lines), lines[0]), (0, 129, "Sector 256"))
        self.assertEqual(lines[1][:54], "0000  " + self.image_of_disc[256 * 2048:256 * 2048 + 16].hex(" ") + " ")

    def test_which_file_it_is_in(self):
        with open(self.disc, "rb") as f:
            tree = files.read_tree(files.ImageReader(f), len(self.image_of_disc) // 2048)
        file = max(tree.files, key=lambda f: f.size)
        sector = file.extents[0][0] + 1
        self.assertEqual(files.at(tree, sector), (file, 2048))
        self.assertIsNone(files.at(tree, 0))
        out = self.cli("sector", str(sector), "--files")[1]
        self.assertIn(f"Sector {sector:,}, {file.path} from byte 2,048", out)

    def test_what_the_app_gets(self):
        code, out, _err = self.cli("sector", "16", "--files", "--count", "2", "--events")
        told = json.loads(out.splitlines()[-1])
        self.assertEqual((code, told["event"], told["first"], told["count"], told["size"]), (0, "sectors", 16, 2, 2048))
        self.assertEqual((len(told["lines"]), told["file"]), (128, None))
        self.assertIn("BEA01", told["lines"][0])

    def test_in_a_file(self):
        path = os.path.join(self.folder, "sectors.bin")
        code, out, _err = self.cli("sector", "disk5", "16", "--count", "4", "--out", path)
        self.assertEqual((code, out), (0, f"8,192 bytes in {path}\n"))
        with open(path, "rb") as f:
            self.assertEqual(f.read(), self.image_of_disc[16 * 2048:20 * 2048])

    def test_what_goes_wrong(self):
        last = len(self.image_of_disc) // 2048 - 1
        for given, why in (("99999999", f"this disc has sectors 0 to {last:,}"), ("x", "say which sector"),
                           ("-1", "")):
            with self.subTest(given), contextlib.suppress(SystemExit):
                self.assertIn(why, self.cli("sector", given)[2])
        self.assertIn("between 1 and 1,024", self.cli("sector", "5", "--count", "5000")[2])

    def test_dump(self):
        self.assertEqual(list(images.dump(b"Burnish \x00\xff and then", 0x20)), [
            "0020  42 75 72 6e 69 73 68 20 00 ff 20 61 6e 64 20 74  Burnish .. and t",
            "0030  68 65 6e                                         hen"])


class TestSharingADrive(test_forge.Small):
    def look(self, **env):
        self.use(BURNISH_RESULTS=self.folder, **env)
        self.assertEqual(self.cli("settings")[0], 0)
        return signs.files()[0]

    def test_what_goes_out(self):
        path = self.look(FAKE_DRIVE="secret")
        signs.remember(DRIVE, {"a": {"is": "hypertuning", "why": "It took longer."}, "b": {"is": None, "why": ""}})
        data, text = shared.contents(path)
        self.assertIsNone(shared.problem_with(json.loads(json.dumps(data))))
        self.assertEqual((data["test"], data["made_by"], data["switches"], data["signs"]),
                         ("drive", "Lite-On", "smartburn-off,a,b,c", {"a": "hypertuning"}))
        self.assertEqual(data["pages"][2], [0x2B, 6, "00000030"])
        self.assertIn("Burn switches: HyperTuning", text)
        self.assertIn("template=share.yml", shared.link_for(path)[0])
        self.assertNotIn("why", json.dumps(data))

    def test_how_warm_it_is(self):
        """Only if it says so. It is not kept, because it changes all the time."""
        def said(**env):
            self.use(BURNISH_RESULTS=self.folder, **env)
            return self.cli("settings")[1]
        self.assertIn("It is 41 °C warm", said(FAKE_DEGREES=41))
        self.assertIn("It does not say how warm it is", said(FAKE_DEGREES=255))         # which is how a drive says so
        self.assertIn("It does not say how warm it is", said())
        self.assertNotIn("temperature", Path(signs.files()[0]).read_text("utf-8"))
        for wrong in (b"\x0d\0\0\x06\0\x01\x01\x02\0\x46", b"\x0e\0\0\x06\0\0\x01\x02\0\x29"):
            self.assertIsNone(mmc.parse_temperature(wrong))

    def test_again_only_if_something_is_new(self):
        path = self.look()
        there = inbox.There().open(self)
        shared.sign_in(lambda *_code: None)
        self.assertEqual((shared.waiting(), shared.send_all(), shared.send_all()), ([path], 1, 0))
        self.look()
        self.assertEqual(shared.waiting(), [])
        signs.remember(DRIVE, {"a": {"is": "hypertuning", "why": "It took longer."}})
        self.assertEqual((shared.send_all(), shared.waiting()), (1, []))
        self.assertEqual([s["signs"] for s in there.got], [{}, {"a": "hypertuning"}])
        self.assertEqual(len({s["by"] for s in there.got}), 1)

    def test_what_is_let_in(self):
        good = shared.contents(self.look())[0]
        for changes in ({"made_by": "me"}, {"buffer_kb": 0}, {"buffer_kb": "2 MB"}, {"burns": ["DVD-R", "toast"]},
                        {"switches": "a,z"}, {"signs": {"smartburn-off": "hypertuning"}}, {"signs": {"a": "magic"}},
                        {"signs": {"a": "hypertuning", "b": "hypertuning"}}, {"signs": []}, {"features": [1]},
                        {"pages": [[1, 2]]}, {"pages": [[99, 2, ""]]}, {"pages": [[1, 1, "ffff"]]},
                        {"pages": [[1, 2, "<b>"]]}, {"pages": [[1, 2, "f"]]}, {"disc": "DVD-R"}, {"serial": "123"}):
            with self.subTest(str(changes)):
                self.assertIsNotNone(shared.problem_with({**good, **changes}))

    def test_what_everyone_gets(self):
        """What one drive has shown, all others of the same model know, whatever their firmware."""
        good = {**shared.contents(self.look(FAKE_DRIVE="secret"))[0], "drive": "ASUS SDRW-08D2S-U BA01"}
        said = [{**good, "by": by, "signs": found} for by, found in (
            ("1", {}), ("1", {"b": "hypertuning"}), ("2", {"b": "hypertuning", "c": "overspeed"}),
            ("3", {"a": "overspeed"}), ("4", {"a": "hypertuning"}))]
        data = shared.combine(said)
        row = data["drives"][0]
        self.assertEqual(row["signs"], {"b": {"is": "hypertuning", "drives": 2}, "c": {"is": "overspeed", "drives": 1}})
        self.assertEqual((row["asked"], row["not_known"], row["checks"]), (4, ["page 2Bh, byte 3, bits 5 and 4"], 0))
        with open(crowd.file(), "w", encoding="utf-8") as f:
            json.dump(data, f)
        self.assertEqual(signs.names(DRIVE), {}, "nobody has signed in")
        self.be_signed_in()
        self.assertEqual(signs.names(DRIVE), {"b": "HyperTuning", "c": "OverSpeed"})
        self.assertEqual(signs.known(DRIVE)["b"]["why"], "2 others like this one have shown that.")
        self.assertEqual((signs.names("ASUS SDRW-08D3S-U BA01"), signs.tuner(DRIVE, 0x2E)), ({}, 0x04))
        self.assertFalse(signs.to_find_out(DRIVE, {"profile": 0x1B, "disc_status": "blank"}, 0x2E))
        # its own signs come first
        signs.remember(DRIVE, {"b": {"is": "online-hypertuning", "why": "It stops."}, "c": {"is": None, "why": ""}})
        self.assertEqual(signs.names(DRIVE), {"b": "Online HyperTuning", "c": "OverSpeed"})

if __name__ == "__main__":
    unittest.main()
