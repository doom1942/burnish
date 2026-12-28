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
"""

import contextlib

from . import crowd, learn, mmc, signs, writer
from .drive import INTERRUPTED

ASKS = (2.0, 1.0)           # x
SECTORS = 48 * 512          # of each try
NEAR = 1.25                 # how close it has to come to that
AROUND = 30                 # seconds that a try takes on top of its burn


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
    if not slowest(disc):
        return "the drive does not say how fast it burns this disc"
    if not to_ask(disc):
        return f"the drive burns this disc at {slowest(disc):g}x as it is, and there is no point in less"
    if not once_erased and not (disc["profile"] == writer.DVD_RW and disc.get("disc_status") == "blank"):
        return f"there is something on this {name}, and this takes a blank one"
    return None


def minutes(disc):
    """Roughly how long it takes."""
    at_1x = SECTORS * mmc.SECTOR / 1000 / writer.one_x(disc["kind"])
    return round(sum(at_1x / x + AROUND for x in (slowest(disc), *to_ask(disc))) / 60, 1)


def outlook(drive_name, disc):
    """What it would be like with this disc, for choosing before it starts. "known" is whether it has been tried with
    such a disc already."""
    problem = problem_with(disc, once_erased=True)
    return {"problem": problem} if problem else {
        "problem": None, "minutes": minutes(disc), "erases": problem_with(disc) is not None,
        "known": _name(disc) in known(drive_name)}


def look(session, disc, on_try=lambda made, n, count: None, on_share=lambda share: None):
    """Ask for each of those speeds in turn, after the slowest one on the list. Nothing is burned. Returns what is worth
    keeping of it."""
    tries, asks = [], [slowest(disc), *to_ask(disc)]
    for n, x in enumerate(asks):
        def show(burn, _new, before=n):
            on_share((before + burn.written / SECTORS) / len(asks))
        made = writer.run(session, disc, SECTORS, lambda _sector, count: bytes(count * mmc.SECTOR),
                          round(x * writer.one_x(disc["kind"])), writer.Way(simulate=True), on_batch=show)
        if made.stopped == INTERRUPTED:
            raise KeyboardInterrupt
        real = writer.stats_of(made, disc["kind"]).get("average", {}).get("x")
        tries.append({"asked_x": x, "real_x": real, "problem": made.stopped})
        on_try(tries[-1], n, len(asks))
        if made.stopped:
            break
    return {"slowest_x": slowest(disc), "tries": tries, "works": works(tries)}


def works(tries):
    """The speeds that it went along with: about as slow as it was asked to be, and slower than it was at the slowest
    speed on its list. The first alone would not do, because some drives start below the speed that they say."""
    good = [t for t in tries if t["real_x"] and not t["problem"]]
    if not good or good[0] is not tries[0]:
        return []
    usual = good[0]["real_x"]
    return [t["asked_x"] for t in good[1:] if t["real_x"] <= min(NEAR * t["asked_x"], usual / NEAR)]


def verdict(found):
    """What came of it, in words."""
    asked = [t for t in found["tries"][1:] if t["real_x"] and not t["problem"]]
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
            "reason": f"{went}. How fast it can burn each kind of disc is written into the drive, and no program can "
                      "add to that."}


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
