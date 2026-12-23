# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Warming a drive up before a burn, and finding out whether that does any good.

A laser gets weaker as it warms up, and a drive sets it before a burn. If the drive is cold
by then, that no longer fits a few minutes later. An SDRW-08D2S-U that had rested for 40
minutes left over 60% more errors in its next burn than in the ten after that. That was one
burn, so there is also a test here. It burns the same rewritable disc again and again: after
a rest, right after other work, and after a rest and a warm-up.
"""

import contextlib
import math
import statistics
import time

from . import bench, blank, forge, learn, mmc, writer
from .drive import INTERRUPTED, DriveError
from .drivers import NoReading

MINUTES = 10                # of warming up, unless another number is given
REST = 30                   # minutes until a drive counts as cold
MB = 512                    # sectors
SIZE = 700 * MB             # of one burn. The worst part of a cold one was between 300 and 500 MB
SMALLEST = 100              # MB, if someone wants another size
PLACES = 12                 # where to count errors
SAMPLE = 8 * MB             # and how much in each
ONE_MORE = 60               # seconds of warming up that are worth another simulated burn
USUAL = 0.06                # how much two burns of the same kind differ, as the logarithm of their errors
USUAL_COUNTS = 8            # and as how many burns that knowledge counts
HELPS = 0.9                 # a warm-up has to leave less than this share of the errors
TESTABLE = {writer.DVD_RW, writer.DVD_RW_FORMATTED, writer.DVD_PLUS_RW}
AFTER = {"rest": "After a rest", "work": "Right after other work", "warm-up": "After warming up"}
ORDER = ("rest", "work", "warm-up", "warm-up", "work", "rest")      # so that wear and drift even out


class NotPossible(DriveError):
    """There is nothing that the drive could do with this disc without writing on it."""


# --------------------------------------------------------------------------
# warming up

def _over_a_blank(session, maker, disc, until, tell):
    """Have it follow the empty groove with its laser on, as for the check of a blank disc."""
    for way in blank.ways_for(maker, disc["kind"]) if disc.get("room") else ():
        run, seen = way(session, disc["kind"], disc["room"], blank.fastest(disc)), 0
        try:
            while time.monotonic() < until:
                before = seen
                with contextlib.closing(run.run()) as places:
                    for _place in places:
                        seen += 1
                        tell()
                        if time.monotonic() > until:
                            break
                if seen == before:
                    break
        except NoReading:
            if not seen:
                continue            # it is not one of these
        finally:
            with contextlib.suppress(DriveError):
                run.stop()
        if seen:
            return "by following the groove of the blank disc"
    return None


def _in_a_simulation(session, disc, until, tell):
    """Have it go through a burn with its laser on low. A fast one may have to do so again."""
    kbps, x = max((kbps, x) for x, kbps in writer.offered_speeds(disc)) if writer.offered_speeds(disc) else (0xFFFF, 4)
    again = False
    while not again or until - time.monotonic() > ONE_MORE:
        seconds = until - time.monotonic()
        sectors = round(seconds * 0.6 * x * writer.one_x(disc["kind"]) / 2.048)      # it is slower near the middle
        sectors = max(writer.SHORTEST_CD, min(sectors, disc.get("room") or sectors)) // mmc.ECC * mmc.ECC
        result = writer.run(session, disc, sectors, lambda _sector, count: bytes(count * mmc.SECTOR), kbps,
                            writer.Way(simulate=True), on_batch=lambda _burn, _new: tell())
        if result.stopped == INTERRUPTED:
            raise KeyboardInterrupt
        if result.stopped:
            raise DriveError(result.stopped)
        writer.look_afresh(session)
        again = True
    return "by simulating a burn"


def by_reading(session, disc, minutes, tell):
    """Have it read what is on the disc, over and over."""
    until, clock = _clock(minutes, tell)
    reader, sector, blocks = bench.ScsiReader(session), 0, disc["blocks"]
    session.set_read_speed(0xFFFF, blocks - 1)
    while time.monotonic() < until:
        count = min(bench.CHUNK, blocks - sector)
        with contextlib.suppress(bench.ReadError):          # a bad spot does no harm here
            reader.read(sector, count)
        sector = (sector + count) % blocks
        clock()
    return "by reading a disc"


def _clock(minutes, tell):
    """When it is over, and what to call now and then to say how far it is."""
    began, whole = time.monotonic(), minutes * 60
    return began + whole, lambda: tell(min(1.0, (time.monotonic() - began) / whole), max(0.0, began + whole
                                                                                         - time.monotonic()))


def warm(session, maker, disc, minutes=MINUTES, tell=lambda share, left: None):
    """Keep the drive busy with the disc that is in it, without writing on it. Returns how.
    Raises NotPossible."""
    if disc.get("disc_status") != "blank":
        if disc.get("blocks"):
            return by_reading(session, disc, minutes, tell)
        raise NotPossible("this disc has nothing on it that could be read")
    until, clock = _clock(minutes, tell)
    how = _over_a_blank(session, maker, disc, until, clock)
    if not how and disc["profile"] in writer.IN_ONE_GO:
        with contextlib.suppress(DriveError):       # not every drive has a mode for that
            how = _in_a_simulation(session, disc, until, clock)
    if not how:
        raise NotPossible(f"this drive has no way to warm up with a blank {mmc.short_name(disc['type'])} in it")
    writer.look_afresh(session)         # so that nothing of it is left, and the drive takes in the disc warm
    return how


# --------------------------------------------------------------------------
# the test

def problem_with(disc, size=None):
    """Why this disc is of no use for the test, or None."""
    if disc["profile"] not in TESTABLE:
        return (f"this test needs a DVD-RW or a DVD+RW, because it burns the same disc {len(ORDER)} times, and this is "
                f"a {mmc.short_name(disc['type'])}")
    if (disc.get("room") or 0) < (size or SIZE):
        return "there is not enough room on this disc for the test"
    return None


def outlook(disc):
    """What the test would be like with this disc, for choosing before it starts."""
    problem = problem_with(disc)
    if problem:
        return {"problem": problem}
    x = next((x for x, _kbps in writer.offered_speeds(disc)), 4)
    return {"problem": None, "minutes": round(sum(seconds_for(what, disc, x) for what in ORDER) / 60)}


def seconds_for(what, disc, x, rest=REST, minutes=MINUTES, size=None):
    """Roughly how long one of the burns takes, with everything before and after it."""
    burning = (size or SIZE) / forge.KIND.sectors_1x / min(x or 4, 3.2) + 60
    counting = PLACES * (SAMPLE / forge.KIND.sectors_1x / 2 + 2) + 10
    erasing = 0 if disc["profile"] == writer.DVD_PLUS_RW else 75
    before = {"rest": rest, "work": 0, "warm-up": rest + minutes}[what]
    return 60 * before + erasing + burning + counting


def rest(session, minutes, tell):
    """Leave the drive alone with the disc standing still."""
    session.execute(mmc.start_stop(False), direction="none", timeout_ms=60000)
    until, clock = _clock(minutes, tell)
    while time.monotonic() < until:
        time.sleep(min(1.0, max(0.0, until - time.monotonic())))
        clock()
    session.execute(mmc.start_stop(True), direction="none", timeout_ms=60000)
    session.wait_ready()


def count(session, maker, sectors):
    """The error score in PLACES places of a burn of this many sectors."""
    counter, found = forge.Counter(session, maker), []
    apart = (sectors - SAMPLE - forge.CLEAR) // (PLACES - 1) // mmc.ECC * mmc.ECC
    with counter.on(sectors):
        for n in range(PLACES):
            result = counter.count(n * apart, SAMPLE)
            found.append({"at": round((n * apart + SAMPLE / 2) / sectors, 4), **forge.figures(result)})
    return found


def work_out(burns, minutes=MINUTES, rested=REST):
    """What the burns say, or None if there are too few. Each has "after" and "places"."""
    logs = {}
    for burn in burns:
        logs.setdefault(burn["after"], []).append(statistics.fmean(math.log(max(p["score"], 1.0))
                                                                   for p in burn["places"]))
    if not {"rest", "work", "warm-up"} <= set(logs):
        return None
    apart = sum((v - statistics.fmean(values)) ** 2 for values in logs.values() for v in values)
    spare = len(burns) - len(logs) + USUAL_COUNTS
    spread = math.sqrt((apart + USUAL_COUNTS * USUAL ** 2) / spare)
    factor = learn.sure_factor(len(logs), spare)

    def compare(a, b):
        difference = statistics.fmean(logs[a]) - statistics.fmean(logs[b])
        margin = factor * spread * math.sqrt(1 / len(logs[a]) + 1 / len(logs[b]))
        return tuple(math.exp(difference + side * margin) for side in (0, -1, 1))
    cold, cured, left = compare("rest", "work"), compare("warm-up", "rest"), compare("warm-up", "work")
    helps, does_harm = cured[2] < 1 and cured[0] < HELPS, cold[1] > 1
    harm = (f"After {rested:g} minutes of rest, this drive leaves {learn.percent(cold[0])} than right after other "
            "work. ") if does_harm else ""
    if helps:
        title = "Warming up helps"
        reason = f"With {minutes:g} minutes of warming up, a cold drive leaves {learn.percent(cured[0])} than without."
    elif does_harm:
        title = "Warming up does not help"
        reason = (f"Warming it up for {minutes:g} minutes does not change that. So burn something that does not matter "
                  "first.")
    else:
        title = "Warming up makes no difference"
        reason = (f"This drive burns as well after {rested:g} minutes of rest as right after other work: somewhere "
                  f"between {learn.percent(cold[1])} and {learn.percent(cold[2])}.")
    return {"helps": helps, "verdict": {"title": title, "reason": harm + reason},
            "scores": {what: round(math.exp(statistics.fmean(values)), 1) for what, values in logs.items()},
            "ratios": {name: [round(v, 3) for v in ratio] for name, ratio in
                       (("rest", cold), ("cured", cured), ("warm-up", left))}}
