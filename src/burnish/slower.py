# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Whether a drive burns a DVD-RW slower than it says.

A drive has a list of speeds for each kind of disc, and a way to set its laser for each of them. Asked for another
speed, it takes the closest one that it has, and does not say so. At least, that is what drives are known to do. Nobody
knows it of a drive before trying. So this asks for less than there is on the list, goes through a burn with the laser
on low, and measures how fast that was. A speed that works is remembered for that kind of disc, and is on offer like
any other from then on. It asks for 2x and for 1x whatever comes of the other one, because a drive could have just one
of them.

Some drives change speed on the way. The ASUS that this was first tried with goes from 3x to 4x after 270 MB. So each
of these burns is long enough to get past such a place, and a speed that the drive leaves again does not count.

Slower is not better by itself, because discs are made for certain speeds. For a DVD-RW made for 4x, the standard has
2x and 4x. It has 1x only for the first ones. So Auto leaves a new speed alone until a test burn has tried it.

Afterwards the disc has to be closed. What is on a DVD-RW and what closes it have to reach 35 mm from the middle, which
is where the first gigabyte ends. So a drive that takes that seriously with its laser on low as well is busy for some
minutes more, however short the burn was.
"""

import contextlib
import statistics

from . import crowd, info, learn, mmc, rates, signs, writer
from .drive import INTERRUPTED, DriveError

ASKS = (2.0, 1.0)           # x, in this order
SECTORS = rates.TEST_SECTORS         # of each try
SMALLEST = 32               # MB, because it can take a moment until the speed settles
LEAST = 1043 * 512          # that have something on them once the disc is closed
AROUND = 40                 # seconds until it starts
KIND = "DVD-RW"             # the only one that this works with


def _name(disc):
    return " ".join(filter(None, (mmc.short_name(disc["type"]), disc.get("manufacturer_code"))))


def slowest(disc):
    """The slowest speed on the drive's own list for this disc, or None."""
    own = writer.listed_speeds(disc)
    return own[-1][0] if own else None


def to_ask(disc):
    """The speeds that are worth asking for."""
    least = slowest(disc)
    return [x for x in ASKS if least and x * (1 + rates.TOLERANCE) < least]


def problem_with(disc, once_erased=False):
    """Why this cannot be tried with this disc, or None. `once_erased` is about how it would be then."""
    name = mmc.short_name(disc["type"])
    if disc["profile"] not in (writer.DVD_RW, writer.DVD_RW_FORMATTED):
        return f"this takes a DVD-RW, and this is a {name}"
    is_blank = disc["profile"] == writer.DVD_RW and disc.get("disc_status") == "blank"
    if not is_blank and not once_erased:
        return f"there is something on this {name}, and this takes a blank one"
    if slowest(disc) and not to_ask(disc):
        return f"the drive burns this disc at {slowest(disc):g}x as it is, and there is no point in less"
    if is_blank and not slowest(disc):              # it may only say so for a blank one
        return "the drive does not say how fast it burns this disc"
    return None


def seconds(disc, x):
    """How long one of these burns takes at most."""
    return AROUND + LEAST * mmc.SECTOR / 1000 / writer.one_x(disc["kind"]) / x


def minutes(disc):
    """How long all of it takes at most, unless the drive does go along with it."""
    return round(max(1, len(to_ask(disc))) * seconds(disc, slowest(disc) or 4) / 60, 1)


def outlook(drive_name, disc):
    """What it would be like with this disc, for choosing before it starts. "known" is whether it has been tried with
    such a disc already."""
    problem = problem_with(disc, once_erased=True)
    return {"problem": problem} if problem else {
        "problem": None, "minutes": minutes(disc), "erases": problem_with(disc) is not None,
        "known": is_known(drive_name, disc)}


def blank_again(session, on_time=lambda: None):
    """After a burn with its laser on low, a drive can take the disc for a burned one until it looks at it afresh, or
    even until it erases it. There is nothing on it, so nothing is lost."""
    writer.look_afresh(session)
    disc = info.gather(session)["disc"]
    if disc and disc.get("disc_status") != "blank":
        writer.erase(session, on_wait=lambda _share: on_time())


def look(session, disc, sectors=0, on_ask=lambda x: None, on_try=lambda made: None, on_time=lambda: None):
    """Ask for each of those speeds in turn, for a burn of so many sectors. Nothing is burned. Returns what is worth
    keeping of it. A drive that gives up at one speed may still take the next."""
    tries = []
    for x in to_ask(disc):
        on_ask(x)
        try:
            if tries:
                blank_again(session, on_time)
            kbps = round(x * writer.one_x(disc["kind"]))
            room = disc.get("room")
            plans = rates.try_rates(session, kbps, room, sectors or SECTORS) if room else []
            method = next((p["method"] for p in plans if p["matches"] or (p["accepted"] and not p["zones"])),
                          rates.USUAL)
            # The write setup can reset the speed. Send the chosen request again after RESERVE TRACK.
            methods = {} if method == rates.USUAL else {str(kbps): method}
            made = writer.run(session, {**disc, "speed_methods": methods}, sectors or SECTORS,
                              lambda _sector, count: bytes(count * mmc.SECTOR), kbps, writer.Way(simulate=True),
                              on_batch=lambda _burn, _new: on_time(), on_wait=lambda _share: on_time())
        except DriveError as e:
            if not tries:
                raise
            tries.append({"asked_x": x, "real_x": None, "problem": str(e)})
        else:
            if made.stopped == INTERRUPTED:
                raise KeyboardInterrupt
            tries.append({**_measured(x, made, disc["kind"]), "method": method, "plans": plans})
        on_try(tries[-1])
    return {"slowest_x": slowest(disc), "tries": tries, "works": [t["asked_x"] for t in tries if does_it(t)]}


def write_test(session, disc, x, say, progress):
    """A real test on a blank DVD-RW. Send the requested speed even when the listed minimum is higher.

    The drive has reserved the track and set its laser by the time we repeat the request. It may select a
    different speed with test writing off. The first 400 MiB cover the speed change seen on some slim drives.
    """
    if x not in ASKS or disc["profile"] != writer.DVD_RW or disc.get("disc_status") != "blank":
        raise DriveError("a real speed test needs a blank sequential DVD-RW and a speed of 1x or 2x")
    room = disc.get("room")
    if not room or room < SECTORS:
        raise DriveError("there is not enough known space for the test track")
    kbps = round(x * rates.DVD_X)
    checked = []

    def after_calibration():
        # Probe the reserved range as well as the whole disc. Never slow the supply of data to fake a lower speed.
        plans = rates.try_rates(session, kbps, room, SECTORS, all_methods=True)
        accepted = [p for p in plans if p["accepted"]]
        if not accepted:
            raise DriveError("the drive refused every speed request")
        best = next((p for p in accepted if p["matches"]), None)
        if not best:
            best = next((p for p in accepted if p["method"] == rates.TRACK), accepted[0])
        plan = rates.trial(session, best["method"], kbps, room, SECTORS)
        if not plan["accepted"]:
            raise DriveError("the drive refused the final speed request")
        checked.append(plan)
        say(f"Requested {x:g}x after calibration ({plan['method']}). Drive reports {rates.describe(plan)}.")

    # Use the requested rate directly, independently of remembered results for previous discs.
    raw = {**disc, "speed_methods": {}, "timed_x": []}
    result = writer.run(session, raw, SECTORS, lambda _sector, count: bytes(count * mmc.SECTOR), kbps,
                        before_write=after_calibration, on_batch=lambda made, _new: progress(made.written / SECTORS))
    if result.stopped == INTERRUPTED:
        raise KeyboardInterrupt
    if result.stopped or result.written != SECTORS:
        raise DriveError(result.stopped or "the test track was not completed")
    return {**_measured(x, result, "dvd"), "physical": True, "method": checked[0]["method"], "plans": checked}


def keep_write_test(drive_name, disc, made):
    """A completed real test supersedes a simulation at that speed. Keep the other speed's result."""
    before = known(drive_name).get(_name(disc), {})
    answers = {t["asked_x"]: t for t in before.get("tries", ())}
    answers[made["asked_x"]] = made
    found = {"slowest_x": slowest(disc), "tries": [answers[x] for x in ASKS if x in answers]}
    remember(drive_name, disc, {**found, "works": _works(found)})


def _measured(x, burn, kind):
    """How fast that was. If the drive began with the speed that it was asked for and then left it, `real_x` is how fast
    it was before that, `until` is the sector, and `then_x` how fast it was from there on."""
    made = {"asked_x": x, "real_x": writer.stats_of(burn, kind).get("average", {}).get("x"), "problem": burn.stopped}
    windows = [real for _at, real in writer.speeds_of(burn, kind)]
    if windows:
        made["typical_x"] = statistics.median(windows)
        made["last_x"] = windows[-1]
    since, then_x = writer.sped_up(burn, kind, x) or (0, None)
    if since:
        before = [real for at, real in writer.speeds_of(burn, kind, writer.PIECE // 8) if at < since]
        made.update(real_x=round(statistics.median(before), 2), until=since, then_x=then_x)
    return made


def does_it(made):
    """Whether the drive went along with it, all the way. These speeds are slow enough to keep up all over the disc."""
    wanted = made["asked_x"]
    for plan in made.get("plans", ()):
        if plan["method"] == made["method"] and plan["zones"] and not plan["matches"]:
            return False  # a slow host can mask a faster drive, or a later zone can be beyond the test
    return not made["problem"] and not made.get("then_x") and all(
        value and wanted * (1 - rates.TOLERANCE) <= value <= wanted * (1 + rates.TOLERANCE)
        for value in (made["real_x"], made.get("typical_x", made["real_x"]), made.get("last_x", made["real_x"])))


def went(made):
    """How fast that was, in words."""
    if made["problem"] or not made["real_x"]:
        return "it gave up"
    said = f"it went at {made['real_x']:.1f}x"
    if made.get("then_x"):
        said += f" for the first {mmc.size_text(made['until'])}, and then at {made['then_x']:.1f}x"
    return said


def verdict(found):
    """What came of it, in words."""
    if not any(t["real_x"] and not t["problem"] for t in found["tries"]):
        why = found["tries"][-1]["problem"] or "it did not say how fast it was"
        return {"title": "The drive did not go along with it", "reason": f"It gave up: {why}."}
    said = " ".join(f"Asked for {t['asked_x']:g}x, {went(t)}." for t in found["tries"])
    if any(t.get("then_x") for t in found["tries"]):
        said += " A speed only counts if the drive keeps to it."
    works = [f"{x:g}x" for x in found["works"]]
    if works:
        said += (f" {learn.listed(works)} {'are' if works[1:] else 'is'} not on the drive's own list, which ends at "
                 f"{found['slowest_x']:g}x, but from now on you can pick {'them' if works[1:] else 'it'} for this kind "
                 "of disc. Only a test burn shows whether slower is better.")
    else:
        said += " How slowly it can burn depends on the drive and disc. This test found no lower steady speed."
    return {"title": title_of(found["slowest_x"], found["works"]), "reason": said}


# --------------------------------------------------------------------------
# keeping it

def remember(drive_name, disc, found, where=None):
    signs.keep(drive_name, where, slower={**known(drive_name, where), _name(disc): found})


def known(drive_name, where=None):
    """What has been tried with this drive, {kind of disc: what look() found}."""
    kept = signs.notes(drive_name, where).get("slower")
    if not isinstance(kept, dict):
        return {}
    return {name: {**found, "works": _works(found)} for name, found in kept.items()}


def _works(found):
    """Apply the same test to older results, some of which counted 2.4x as 2x."""
    return [t["asked_x"] for t in found["tries"] if does_it(t)]


def _answered(found):
    """The speeds that it was asked for without giving up."""
    return {t["asked_x"] for t in found["tries"] if not t["problem"]}


def is_known(drive_name, disc):
    """Whether this drive has answered for all of these speeds with such a disc. Version 0.14.0 left out 1x if it turned
    down 2x."""
    found = known(drive_name).get(_name(disc))
    return bool(found) and _answered(found) >= set(to_ask(disc))


def is_open(drive_name, disc):
    """Whether this can be tried with this disc, and neither this drive nor another one like it has been."""
    about = outlook(drive_name, disc)
    return not about["problem"] and not about["known"] and _name(disc) not in of_others(drive_name)


def add(drive_name, disc, where=None):
    """Put the speeds that are known to work for this kind of disc on the drive's list. Returns the disc."""
    own = writer.listed_speeds(disc)
    if own and not disc.get("unlisted_x"):
        mine = known(drive_name, where).get(_name(disc))
        works = mine["works"] if mine else {
            *of_others(drive_name).get(_name(disc), {}).get("works", ()), *_burned_at(drive_name, disc)}
        new = [x for x in to_ask(disc) if x in works]
        if new:
            if mine:
                disc["timed_x"] = new
                disc["speed_methods"] = {str(round(t["asked_x"] * rates.DVD_X)): t["method"] for t in mine["tries"]
                                         if t["asked_x"] in new and t.get("method") in rates.METHODS[1:]}
            disc["unlisted_x"] = new
            disc["write_speeds_kbps"] = [*disc["write_speeds_kbps"],
                                         *(round(x * writer.one_x(disc["kind"])) for x in new)]
    return disc


def to_share(kept):
    """What of it goes into the shared database, {maker's code: {"slowest", "asked", "works"}}. `kept` is what
    signs.notes() has."""
    return {name.partition(" ")[2]: {"slowest": found["slowest_x"], "asked": sorted(_answered(found), reverse=True),
                                     "works": _works(found)}
            for name, found in (kept.get("slower") or {}).items() if name.startswith(KIND + " ") and _answered(found)}


def of_others(drive_name):
    """What came of it with other drives of the same model and firmware, {kind of disc: {"slowest", "works", "drives"}}.
    Empty for people who have not signed in."""
    with contextlib.suppress(LookupError, TypeError, AttributeError):
        for row in (crowd.load() or {}).get("drives", ()):
            if row["drive"] == drive_name:
                return {f"{KIND} {code}": about for code, about in (row.get("slower") or {}).items()}
    return {}


def _burned_at(drive_name, disc):
    """The speeds that others have burned this kind of disc at, with the same model and firmware."""
    used, kind = set(), (drive_name, mmc.short_name(disc["type"]), disc.get("manufacturer_code"))
    with contextlib.suppress(LookupError, TypeError, ValueError):
        for one in (crowd.load() or {}).get("kinds", ()) if kind[2] else ():
            if (one["drive"], one["disc"], one["code"]) == kind:
                used |= {float(way["x"]) for way in one.get("options", ())}
    return used


def title_of(slowest_x, works):
    return (f"It also does {learn.listed([f'{x:g}x' for x in works])}" if works else
            f"{slowest_x:g}x is as slow as it gets")


def in_words(drive_name, where=None):
    """All of that for the page about the drive, or None if nothing has been tried."""
    mine = known(drive_name, where)
    said = [f"{name}: {v['title']}. {v['reason']}" for name, v in ((n, verdict(f)) for n, f in mine.items())]
    theirs = [f"{name}, says somebody else with this drive: {title_of(about['slowest'], about['works'])}."
              for name, about in of_others(drive_name).items() if name not in mine]
    return " ".join([*theirs[-2:], *said[-2:]]) or None
