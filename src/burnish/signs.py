# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Which burn switch is which, going by what each of them makes the drive do.

Three switches of the drives that Lite-On makes have no published name (switches.py). Lite-On
sells three things that they can stand for, and each of those gives itself away:

  HyperTuning          works out how to burn the disc before it starts, so with it on, the
                       drive takes longer to set its laser.
  OverSpeed            lets a disc be burned faster than it was made for, so with it on, the
                       drive offers a faster speed.
  Online HyperTuning   looks at what it has just burned, so with it on, a burn stops now and
                       then.

The first two show on a blank DVD+R or DVD-R without burning anything on it. A drive sets its
laser in an area next to the data, which has room for many tries, so the disc stays blank. The
third one takes a real burn, so a test burn that compares the switches looks out for it. Once
two of the three are known, the last switch has to be the last of them.

There is one more sign, for people: the author of ImgBurn says that the light on these drives
blinks twice in a row during a burn with HyperTuning on.

None of this goes by the names that the switches probably have. If a drive has them in another
order, that comes out here.
"""

import contextlib
import functools
import itertools
import json
import os
import re
import statistics

from . import info, learn, mmc, switches, writer
from .drive import DriveError

LONGER = 1.2                # times as long as without a switch counts as longer,
LEAST = 2.0                 # if it is this many seconds as well
MORE_STOPS = 1.5            # in each stripe of a test burn
BY_LUCK = 0.02              # how likely it may be that a difference is only chance
MANY = 12870                # ways of dealing out the numbers that are all looked at. That is 8 of 16
DOES_NOTHING = 1.0          # seconds. A drive that is done this fast has not set its laser at all
ONLY_R = "HyperTuning is for DVD+R and DVD-R, so it only shows with one of those"
FASTER, LASER, STOPPING = "overspeed", "hypertuning", "online-hypertuning"
LETTERS = {s.key: s for s in switches.SWITCHES if s.maybe}


# --------------------------------------------------------------------------
# what the numbers say

def chance(more, less):
    """How likely it is that these numbers are larger than those by nothing but luck, going by their order."""
    pool = sorted(more + less)
    rank = {v: statistics.fmean(i for i, w in enumerate(pool) if w == v) for v in pool}
    ranks, own = [rank[v] for v in more + less], sum(rank[v] for v in more)
    count = reached = 0
    for picked in itertools.islice(itertools.combinations(ranks, len(more)), MANY):
        count += 1
        reached += sum(picked) >= own - 1e-9
    return reached / count


def _differ(more, less, least, times=1.0):
    """Whether these are larger by enough to matter, and not by luck. With only a few of them it cannot be
    certain yet, and then this is None."""
    if len(more) < 2 or len(less) < 2:
        return None
    high, low = statistics.median(more), statistics.median(less)
    if high < low + least or high < low * times:
        return False
    return True if chance(more, less) <= BY_LUCK else None


def _s(seconds):
    return f"{seconds:.0f} second{'' if round(seconds) == 1 else 's'}"


def _seconds(tries, key):
    """How long the drive took to set its laser, each time that this switch was on alone, or none was."""
    wanted = [key] if key else []
    return [t["laser_s"] for t in tries if t["switches"] == wanted and t.get("laser_s") is not None
            and not t.get("first")]


def _stops(tries, key):
    """The same for how often it stopped in a stripe of a test burn."""
    return [t["stops"] for t in tries if t["switches"] == ([key] if key else []) and t.get("stops") is not None]


def _fastest(tries, key):
    return [max(t["speeds"]) for t in tries if t["switches"] == ([key] if key else []) and t.get("speeds")]


def of_test_burn(record):
    """What a test burn that compared the switches has to say, laid out like the tries on a blank disc."""
    ways = [{"x": w["x"], "switches": w["switches"]} for w in record["ways"]]
    same = {w["x"] for w in ways if w["switches"]}              # the only speed that the switches were tried at
    # Some drives count for themselves how often they stop. Otherwise it is how often the Mac had to wait
    counted = "stops" if any(s.get("stops") for s in record["stripes"]) else "pauses"
    return [{"switches": ways[s["way"]]["switches"], "laser_s": s.get("laser_s"), "stops": s.get(counted)}
            for s in record["stripes"] if ways[s["way"]]["x"] in same]


def judge(tries, there):
    """What the switches with these keys are: {key: {"is", "why"}}. "is" is None as long as that is not certain."""
    there = [key for key in there if key in LETTERS]
    found = {key: {"is": None, "why": ""} for key in there}
    usual, plain, still = _fastest(tries, None), _seconds(tries, None), _stops(tries, None)
    longer = {}
    for key in there:
        speeds, laser, stops = _fastest(tries, key), _seconds(tries, key), _stops(tries, key)
        slower, halts = _differ(laser, plain, LEAST, LONGER), _differ(stops, still, MORE_STOPS)
        if speeds and usual and min(speeds) > max(usual):
            found[key] = {"is": FASTER, "why": f"With it on, the drive offers {max(speeds):g}x for this kind of disc, "
                                               f"and {max(usual):g}x without it."}
        elif slower:
            longer[key] = statistics.median(laser)
        elif halts:
            found[key] = {"is": STOPPING, "why": f"With it on, the drive stopped {statistics.fmean(stops):.1f} times "
                                                 "in each part of a test burn, and without it "
                                                 f"{statistics.fmean(still):.1f} times."}
        elif slower is None and laser and plain and statistics.median(laser) >= statistics.median(plain) + LEAST:
            found[key]["why"] = (f"With it on, the drive took {_s(statistics.median(laser))} to set its laser, "
                                 f"and {statistics.median(plain):.0f} without it. That was not often enough to be "
                                 "certain.")
    _most(longer, {key: _seconds(tries, key) for key in longer}, plain, found)
    _last_one(found, there)
    for key in there:
        found[key]["why"] = found[key]["why"] or _nothing(tries, key)
    return found


def _most(longer, seconds, plain, found):
    """HyperTuning is the one that makes the drive take longest to set its laser. The other kind may add a little."""
    if not longer:
        return
    first, *rest = sorted(longer, key=longer.get, reverse=True)
    said = f"{_s(longer[first])} to set its laser before a burn, and {statistics.median(plain):.0f} without it"
    if all(_differ(seconds[first], seconds[other], LEAST) for other in rest):
        found[first] = {"is": LASER, "why": f"With it on, the drive takes {said}, because it works out its own way to "
                                            "burn the disc first."}
        return
    for key in longer:
        found[key]["why"] = (f"With it on, the drive takes {_s(longer[key])} to set its laser, and "
                             f"{statistics.median(plain):.0f} without it. But so it does with another switch.")


def _last_one(found, there):
    """With two of the three known, there is only one thing left for the last switch."""
    known, left = {f["is"] for f in found.values()} - {None}, [key for key in there if not found[key]["is"]]
    if len(there) == len(switches.FEATURES) and len(left) == 1 and len(known) == len(there) - 1:
        rest = next(name for name in switches.FEATURES if name not in known)
        found[left[0]] = {"is": rest, "why": "Lite-On has three settings like these, and the other two are known now."}


def _nothing(tries, key):
    """What there is to say about a switch that made no difference."""
    laser, plain, stops = _seconds(tries, key), _seconds(tries, None), _stops(tries, key)
    if not laser and not _fastest(tries, key) and not stops:
        return "It has not been tried yet."
    said = ["the drive offered the same speeds"] if _fastest(tries, key) else []
    if laser and plain and max(laser + plain) >= DOES_NOTHING:
        said.append(f"{'' if said else 'the drive '}took {_s(statistics.median(laser))} for its laser either way")
    if stops:
        said.append("no burn stopped more often")
    return f"It has been tried on this drive, and nothing gave it away: {learn.listed(said)}." if said else \
        "It has been tried on this drive, and nothing gave it away."


def verdict(found):
    """The outcome for people: {"title", "reason"}, and the same as "lines", with one for each of them. It goes without
    letters, because those give way to the names."""
    sure = sorted((f for f in found.values() if f["is"]), key=lambda f: list(switches.FEATURES).index(f["is"]))
    called = [switches.FEATURES[f["is"]].name for f in sure]
    if not sure:
        reason = ("With this disc it made no difference which of them was on. That can be up to the disc. A test burn "
                  "that compares the switches can find out more.")
        return {"title": "Nothing gave the switches away", "reason": reason, "lines": [reason]}
    said = [f"{name}: {f['why'][0].lower()}{f['why'][1:]}" if f["why"].startswith("With") else f"{name}: {f['why']}"
            for name, f in zip(called, sure)]
    left = len(found) - len(sure)
    if left:
        said.append(f"The other {'one has' if left == 1 else 'two have'} not shown what "
                    f"{'it is' if left == 1 else 'they are'} yet. A test burn that compares the switches can find out "
                    "more.")
    return {"title": f"Your drive has {learn.listed(called)}", "reason": " ".join(said), "lines": said}


# --------------------------------------------------------------------------
# trying them on a blank disc

def problem_with(disc):
    """Why nothing can be found out with this disc, or None."""
    if disc["profile"] not in writer.ONCE:
        return f"{ONLY_R}, and this is a {mmc.short_name(disc['type'])}"
    return None if disc.get("disc_status") == "blank" else "this takes a blank disc, and there is something on this one"


class Trial:
    """Turns each switch on and off on a blank disc, and watches what the drive does. Nothing is burned."""

    def __init__(self, session, disc, on_try=lambda made, n, count: None):
        self.session, self.on_try = session, on_try
        self.writer = writer.Writer(session, disc)
        self.tries, self.notes = [], []
        self.there, self.kbps = [], None
        self.sets_laser = True          # as long as it does when it is asked to

    def run(self):
        """Do all of it. Returns what judge() makes of it."""
        with switches.Switches(self.session).put_back() as drive:
            bits = [s.bit for s in LETTERS.values() if s.bit & drive.available]
            if not bits:
                raise DriveError("this drive has no burn switches without a name")
            self.there = switches.keys(sum(bits))
            order = [0, 0, *bits, 0, *reversed(bits), 0]            # the first one only gets the drive going
            self._go(drive, order, len(order) + 4)                  # mostly there is one to look at again
            # Those that seem to do something are tried again, so that it is not luck
            again = [b for bit in bits if self._seems(bit) for b in (bit, 0, bit, 0)]
            self._go(drive, again, len(order) + len(again))
        return judge(self.tries, self.there)

    def _seems(self, bit):
        with_it, without = _seconds(self.tries, switches.keys(bit)[0]), _seconds(self.tries, None)
        return _differ(with_it, without, LEAST, LONGER) is not False if with_it and without else False

    def _go(self, drive, order, count):
        for bits in order:
            n = len(self.tries)
            self.tries.append(self._try(drive, bits, n == 0))
            self.on_try(self.tries[-1], n, count)

    def _try(self, drive, bits, first):
        """What the drive does with this disc when these switches are on."""
        drive.set(bits)
        writer.look_afresh(self.session)
        drive.keep(bits)                            # it may have dropped them over that
        disc = info.gather(self.session)["disc"]
        if not disc:
            raise DriveError("the drive does not see the disc any more")
        offered = writer.offered_speeds(disc)
        made = {"switches": switches.keys(bits), "speeds": [x for x, _kbps in offered], "laser_s": None}
        if first:
            made["first"] = True
            self.kbps = offered[0][1] if offered else 0xFFFF
        if self.sets_laser:
            self.writer.set_speed(self.kbps)        # always the same, because a faster one can take longer to set up
            has_room = self.writer.calibrate()
            made["laser_s"] = round(self.writer.laser_seconds, 2)
            if not has_room:
                self.sets_laser, made["laser_s"] = False, None
                self.notes.append("The disc has no more room for trying the laser. It can still be burned.")
            elif len(self.tries) > 3 and all(t["laser_s"] < DOES_NOTHING for t in [*self.tries, made]):
                self.sets_laser = False
                self.notes.append("This drive only sets its laser once a burn starts, so HyperTuning does not show on "
                                  "a blank disc. A test burn that compares the switches can find it.")
        return made


# --------------------------------------------------------------------------
# keeping it

FOLDER = "drives"               # next to the results


def _file(drive_name, where=None):
    name = re.sub(r"[^A-Za-z0-9+]+", "-", drive_name).strip("-")
    return os.path.join(where or learn.folder(), FOLDER, name + ".json")


def files(where=None):
    """The files of all drives that something is known about."""
    folder = os.path.join(where or learn.folder(), FOLDER)
    names = sorted(os.listdir(folder)) if os.path.isdir(folder) else []
    return [os.path.join(folder, name) for name in names if name.endswith(".json")]


def notes(drive_name, where=None):
    """Everything that is kept about this drive: {"drive", "about", "signs"}. Either of the last two can be missing."""
    with contextlib.suppress(OSError, ValueError, LookupError, TypeError), \
            open(_file(drive_name, where), encoding="utf-8") as f:
        kept = json.load(f)
        if kept["drive"] == drive_name:
            return kept
    return {"drive": drive_name}


def keep(drive_name, where=None, **more):
    """Add to that. Returns the file."""
    path, before = _file(drive_name, where), notes(drive_name, where)
    if {**before, **more} != before:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".part", "w", encoding="utf-8") as f:
            json.dump({**before, **more}, f)
        os.replace(path + ".part", path)
    return path


def remember(drive_name, found, where=None):
    """Keep what a test has found about the switches. What was certain before stays, unless this is certain too."""
    merged = _together(notes(drive_name, where).get("signs") or {}, found)
    keep(drive_name, where, signs=merged)
    return merged


def _together(before, found):
    """What two of these say. If both are certain, `found` counts, and no two switches can be the same thing."""
    sure = {key: sign for key, sign in found.items() if sign["is"]}
    taken = {sign["is"] for sign in sure.values()}
    before = {key: sign for key, sign in before.items() if sign["is"] not in taken}
    return {**before, **{key: sign for key, sign in found.items()
                         if key in sure or not (before.get(key) or {}).get("is")}}


def saw_it_blink(drive_name, key, where=None):
    """Somebody has seen the light on the drive blink twice in a row during a burn with this switch on."""
    sign = {"is": LASER, "why": "The light on the drive blinks twice in a row during a burn with it on. The author of "
                                "ImgBurn says that this is how such a drive shows that HyperTuning is at work."}
    return remember(drive_name, {key: sign}, where)


def known(drive_name, where=None):
    """What is known about the switches of this drive: {key: {"is", "why"}}. What it has shown itself comes first,
    and then what the same model has shown others."""
    return _together(_from_others(drive_name), notes(drive_name, where).get("signs") or {})


@functools.lru_cache(maxsize=1)
def _drives_of_others(path, _changed):
    with open(path, encoding="utf-8") as f:
        return json.load(f)["drives"]


def _from_others(drive_name):
    """The same from the shared database, for drives of this model with any firmware."""
    out, path = {}, os.path.join(learn.folder(), "database.json")
    with contextlib.suppress(OSError, ValueError, LookupError, TypeError, AttributeError):
        rows = [d for d in _drives_of_others(path, os.stat(path).st_mtime_ns)
                if learn.model_of(d["drive"]) == learn.model_of(drive_name)]
        for row in sorted(rows, key=lambda d: d["drive"] == drive_name):
            for key, sign in (row.get("signs") or {}).items():
                if key in LETTERS and sign["is"] in switches.FEATURES:
                    count = int(sign["drives"])
                    whose = "Another drive like this one has" if count == 1 else f"{count} others like this one have"
                    out[key] = {"is": sign["is"], "why": f"{whose} shown that."}
    return out


def names(drive_name, where=None):
    """The names of its switches that are certain: {"a": "HyperTuning"}."""
    return {key: switches.FEATURES[sign["is"]].name for key, sign in known(drive_name, where).items() if sign["is"]}


def translated(rows):
    """The same rows, each about one "drive", with the real names of its switches in all texts."""
    names_of = functools.lru_cache(maxsize=None)(names)
    return [json.loads(switches.translate(json.dumps(row), names_of(row["drive"]))) for row in rows]


def meant(drive_name, wanted):
    """The switches that somebody means by these names, as bits. A feature is the switch that has shown itself to be
    that on this drive, or else the one that it probably is."""
    shown = {sign["is"]: key for key, sign in known(drive_name).items() if sign["is"]}
    return switches.named([shown.get(name, name) for name in wanted])


def tuner(drive_name, available):
    """The switch for HyperTuning, as a bit: the one that has shown it, or else the one that it probably is. 0 if
    the drive has none."""
    found = {key: sign["is"] for key, sign in known(drive_name).items()}
    key = next((key for key in LETTERS if found.get(key) == LASER), None) or \
        next((key for key, switch in LETTERS.items() if switch.maybe == LASER and not found.get(key)), None)
    return available & LETTERS[key].bit if key else 0


def to_find_out(drive_name, disc, available):
    """Whether nobody knows yet which switch of this drive is HyperTuning, and this disc would do for finding out.
    It is only tried once without being asked for."""
    unnamed = available & switches.UNNAMED
    return bool(unnamed) and problem_with(disc) is None and not notes(drive_name).get("signs") and \
        LASER not in (sign["is"] for sign in known(drive_name).values())
