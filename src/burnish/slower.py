# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Whether a drive burns a DVD-RW slower than it says.

A drive has a list of speeds for each kind of disc, and a way to set its laser for each of them. Asked for another
speed, it takes the closest one that it has, and does not say so. At least, that is what drives are known to do. Nobody
knows it of a drive before trying. So this asks for less than there is on the list, goes through a burn with the laser
on low, and measures how fast that was. A speed that works is remembered for that kind of disc, and is on offer like
any other from then on.

Slower is not better by itself, because discs are made for certain speeds. For a DVD-RW made for 4x, the standard has
2x and 4x. It has 1x only for the first ones. So Auto leaves a new speed alone until a test burn has tried it.

Measuring takes half a minute, but then the disc has to be closed. What is on a DVD-RW and what closes it have to reach
35 mm from the middle, which is where the first gigabyte ends. So a drive that takes that seriously with its laser on
low as well is busy for some minutes more.
"""

import contextlib

from . import crowd, learn, mmc, signs, writer
from .drive import INTERRUPTED

ASKS = (2.0, 1.0)           # x, in this order
SECTORS = 48 * 512          # of each try
LEAST = 1043 * 512          # that have something on them once the disc is closed
NEAR = 1.25                 # how close it has to come to what it was asked for
AROUND = 40                 # seconds until it starts


def _name(disc):
    return " ".join(filter(None, (mmc.short_name(disc["type"]), disc.get("manufacturer_code"))))


def slowest(disc):
    """The slowest speed on the drive's own list for this disc, or None."""
    own = writer.listed_speeds(disc)
    return own[-1][0] if own else None


def to_ask(disc):
    """The speeds that are worth asking for."""
    least = slowest(disc)
    return [x for x in ASKS if least and x < least / NEAR]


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
    return round(seconds(disc, slowest(disc) or 4) / 60, 1)


def outlook(drive_name, disc):
    """What it would be like with this disc, for choosing before it starts. "known" is whether it has been tried with
    such a disc already."""
    problem = problem_with(disc, once_erased=True)
    return {"problem": problem} if problem else {
        "problem": None, "minutes": minutes(disc), "erases": problem_with(disc) is not None,
        "known": _name(disc) in known(drive_name)}


def look(session, disc, on_try=lambda made: None, on_time=lambda: None):
    """Ask for each of those speeds in turn, until the drive does not go along with one. Nothing is burned. Returns what
    is worth keeping of it."""
    tries, asks = [], to_ask(disc)
    for x in asks:
        made = writer.run(session, disc, SECTORS, lambda _sector, count: bytes(count * mmc.SECTOR),
                          round(x * writer.one_x(disc["kind"])), writer.Way(simulate=True),
                          on_batch=lambda _burn, _new: on_time(), on_wait=lambda _share: on_time())
        if made.stopped == INTERRUPTED:
            raise KeyboardInterrupt
        real = writer.stats_of(made, disc["kind"]).get("average", {}).get("x")
        tries.append({"asked_x": x, "real_x": real, "problem": made.stopped})
        on_try(tries[-1])
        if not does_it(tries[-1]):
            break
    return {"slowest_x": slowest(disc), "tries": tries, "works": [t["asked_x"] for t in tries if does_it(t)],
            "not_asked": asks[len(tries):]}


def does_it(made):
    """Whether the drive went along with it. These speeds are slow enough to keep up all over the disc."""
    return bool(made["real_x"]) and not made["problem"] and made["real_x"] <= NEAR * made["asked_x"]


def verdict(found):
    """What came of it, in words."""
    asked = [t for t in found["tries"] if t["real_x"] and not t["problem"]]
    if not asked:
        why = found["tries"][-1]["problem"] or "it did not say how fast it was"
        return {"title": "The drive did not go along with it", "reason": f"It gave up: {why}."}
    went = learn.listed([f"asked for {t['asked_x']:g}x it went at {t['real_x']:.1f}x" for t in asked])
    went = went[0].upper() + went[1:]
    if found["works"]:
        these = "those are" if len(found["works"]) > 1 else "that is"
        return {"title": f"It also does {learn.listed([f'{x:g}x' for x in found['works']])}",
                "reason": f"{went}, and {found['slowest_x']:g}x is the slowest speed that it lists. So {these} on "
                          "offer for this kind of disc from now on. Only a test burn shows whether slower is better."}
    return {"title": f"{found['slowest_x']:g}x is as slow as it gets",
            "reason": went + (f", so there was no point in asking for {found['not_asked'][0]:g}x"
                              if found["not_asked"] else "")
            + ". How fast it can burn each kind of disc is written into the drive, and no program can add to that."}


# --------------------------------------------------------------------------
# keeping it

def remember(drive_name, disc, found, where=None):
    signs.keep(drive_name, where, slower={**known(drive_name, where), _name(disc): found})


def known(drive_name, where=None):
    """What has been tried with this drive, {kind of disc: what look() found}."""
    kept = signs.notes(drive_name, where).get("slower")
    return kept if isinstance(kept, dict) else {}


def is_open(drive_name, disc):
    """Whether this can be tried with this disc, and has not been."""
    about = outlook(drive_name, disc)
    return not about["problem"] and not about["known"]


def add(drive_name, disc, where=None):
    """Put the speeds that are known to work for this kind of disc on the drive's list. Returns the disc."""
    own = writer.listed_speeds(disc)
    if own and not disc.get("unlisted_x"):
        mine = known(drive_name, where).get(_name(disc))
        new = [x for x in to_ask(disc) if x in (mine["works"] if mine else _of_others(drive_name, disc))]
        if new:
            disc["unlisted_x"] = new
            disc["write_speeds_kbps"] = [*disc["write_speeds_kbps"],
                                         *(round(x * writer.one_x(disc["kind"])) for x in new)]
    return disc


def _of_others(drive_name, disc):
    """The speeds that others have burned this kind of disc at, with the same drive and firmware."""
    used, kind = set(), (drive_name, mmc.short_name(disc["type"]), disc.get("manufacturer_code"))
    with contextlib.suppress(LookupError, TypeError, ValueError):
        for one in (crowd.load() or {}).get("kinds", ()) if kind[2] else ():
            if (one["drive"], one["disc"], one["code"]) == kind:
                used |= {float(way["x"]) for way in one.get("options", ())}
    return used


def in_words(drive_name, where=None):
    """All of that for the page about the drive, or None if nothing has been tried."""
    said = [(name, verdict(found)) for name, found in known(drive_name, where).items()]
    return " ".join(f"{name}: {v['title']}. {v['reason']}" for name, v in said[-2:]) or None
