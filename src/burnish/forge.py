# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Test burns: finding out how a drive burns one kind of disc best.

One disc is burned in rounds, from the middle to the edge. Every round has a stripe for
each speed, and for each switch of the drive if those are tried too, in another order each
time. Then the errors in every stripe are counted. learn.py works out what made the
difference.

A stripe needs a while to settle after the change of speed, so only the later part of it is
looked at. The shape of the laser's pulses stays up to the drive. No program can change that.
"""

import contextlib
import os
from typing import NamedTuple

from . import drivers, mmc, scan, switches, writer
from .drive import INTERRUPTED, DriveError

MB = 512                            # sectors
STRIPES = 40                        # about how many to burn
SHORTEST = 48 * MB                  # of a stripe that can still be settled and looked at
SAMPLE = 32 * MB                    # how much of each to count errors in
IN_PLACE = 80 * MB                  # is long enough where the rest of the disc can stay as it is
CLEAR = 2 * MB                      # to stay away from the end, because a drive reads ahead
MOST_SPEEDS = 4
CHECK_X = 4                         # error counts are the most comparable at this speed
KIND = scan.KINDS["dvd"]
TESTABLE = {writer.DVD_R, writer.DVD_RW, writer.DVD_RW_FORMATTED} | writer.WITHOUT_GAPS


class Way(NamedTuple):
    """One of the things to compare."""
    x: float
    kbps: int
    switches: int = 0

    @property
    def name(self):
        return switches.way_name(self.x, self.switches)


class Stripe(NamedTuple):
    offset: int                     # from the start of the test
    sectors: int
    way: Way


def problem_with(disc):
    """Why there can be no test burn on this disc, or None."""
    if disc["profile"] not in TESTABLE:
        return f"test burns are for DVD-R, DVD-RW, DVD+R and DVD+RW, and this is a {mmc.short_name(disc['type'])}"
    return writer.target(disc)["problem"]


def needs_erasing(disc):
    """Whether a DVD-RW has to be erased in full first. Without that it cannot be written in
    stretches, even if it is blank."""
    return disc["profile"] in writer.ERASABLE and not (disc.get("disc_status") == "blank" and disc["in_steps"])


def pick_speeds(disc, wanted=()):
    """The speeds to compare, as (x, kB/s) from fast to slow: the ones asked for, or the
    fastest few."""
    offered = writer.offered_speeds(disc)
    if not offered:
        raise DriveError("the drive does not list its write speeds for this disc, so there is nothing to compare")
    if wanted:
        return sorted({min(offered, key=lambda o: abs(o[0] - x)) for x in wanted}, reverse=True)
    return offered[:MOST_SPEEDS]


def outlook(disc):
    """What a test burn of this disc would be like, for choosing before it starts. "minutes" is
    for all of a disc at one speed, so with more of them it is their average."""
    problem = problem_with(disc)
    speeds = writer.offered_speeds(disc)[:MOST_SPEEDS]
    if problem or not speeds or not disc.get("room"):
        return {"problem": problem or "the drive does not say enough about this disc"}
    whole = disc["profile"] != writer.DVD_PLUS_RW or disc.get("background_format") != "complete"

    def minutes(ways):
        stripes = plan(disc["room"], ways, whole)
        return round((sum(seconds_to_burn(stripes)) + len(stripes) * seconds_to_count(stripes)) / 60, 1)
    try:
        return {"problem": None, "erases": needs_erasing(disc), "replaces": writer.target(disc)["replaces"],
                "speeds": [[x, minutes([Way(x, kbps)])] for x, kbps in speeds]}
    except DriveError as e:
        return {"problem": str(e)}


def ways_to_try(speeds, bits=0, always=0):
    """Each speed as it is, or with the switches that are always on, and each of `bits` at one speed in the middle."""
    middle = speeds[(len(speeds) - 1) // 2]
    return [Way(*speed, always) for speed in speeds] + [Way(*middle, always | bit)
                                                        for bit in switches.single(bits & ~always)]


def plan(room, ways, whole=True):
    """Stripes for this many sectors. The order moves on by one each round, so that no way
    always gets the inner or the outer end of it."""
    rounds = min(12, max(3, round(STRIPES / len(ways))))
    while rounds > 2 and room // (rounds * len(ways)) < SHORTEST:
        rounds -= 1
    count = rounds * len(ways)
    apart = (room - 2 * mmc.ECC * count) // count // mmc.ECC * mmc.ECC       # each can leave a small gap
    if apart < SHORTEST:
        raise DriveError("there is not enough room on this disc for a test burn")
    order = [way for n in range(rounds) for way in ways[n % len(ways):] + ways[:n % len(ways)]]
    return [Stripe(i * apart, apart if whole else min(apart, IN_PLACE), way) for i, way in enumerate(order)]


def layout(stripes, end):
    """Stripes for a picture of the disc: (first sector, sectors, way) as [from, to, way], where
    0 is the start of the disc and 1 the end."""
    return [[round(start / end, 4), round((start + sectors) / end, 4), way] for start, sectors, way in stripes]


def seconds_to_burn(stripes, afresh=False):
    """Roughly how long each of them takes. A fast speed is only reached further out, and the
    drive needs a moment around each stripe, more for a switch, and most to set its laser. `afresh` is
    whether it looks at the disc again for every switch."""
    out, tuned, bits = [], set(), 0
    for s in stripes:
        average = s.way.x if s.way.x <= 4 else (s.way.x + 4) / 2
        out.append(s.sectors / KIND.sectors_1x / average + 6 + (0 if s.way.x in tuned else 20)
                   + ((35 if afresh else 12) if s.way.switches != bits else 0))
        tuned.add(s.way.x)
        bits = s.way.switches
    return out


def seconds_to_count(stripes):
    """And to count the errors in one of them."""
    return SAMPLE / KIND.sectors_1x / 3 + 2 + 60 / len(stripes)             # with the closing of the disc


def settled(start, sectors):
    """The part of a stripe to look at: (first sector, how many)."""
    skip = min(sectors // 3, 24 * MB) // mmc.ECC * mmc.ECC
    return start + skip, min(SAMPLE, sectors - skip - CLEAR) // mmc.ECC * mmc.ECC


def test_data(size=MB * mmc.SECTOR):
    """Random data, used over and over. A disc scrambles every sector in its own way, so the
    repeats do no harm."""
    data = os.urandom(size + writer.CHUNK * mmc.SECTOR)

    def source(sector, count):
        at = sector * mmc.SECTOR % size
        return data[at:at + count * mmc.SECTOR]
    return source


class Counter:
    """Counts the errors in part of a disc that may not be finished."""

    def __init__(self, session, maker):
        self.session, self.maker = session, maker
        self.driver = None

    @contextlib.contextmanager
    def on(self, written):
        """Have the drive count errors for as long as this lasts, on a disc with this many
        sectors on it. Whatever that takes is switched off again, because more may have to be
        written. Raises drivers.NotSupported."""
        if self.driver is None:                 # this also starts it
            self.driver, _reading = drivers.find_driver(self.session, KIND, self.maker, written)
        else:
            self.driver.blocks = written
            self.session.before_closing = self.driver.stop
            self.driver.start(self.session)
        try:
            self.driver.set_speed(self.session, CHECK_X)
            yield
        finally:
            with contextlib.suppress(DriveError):
                self.driver.stop(self.session)
            self.session.before_closing = None

    def count(self, start, sectors):
        """A scan of these sectors."""
        result = scan.run_scan(self.session, self.driver, start + sectors, start=start)
        if result.stopped == INTERRUPTED:
            raise KeyboardInterrupt
        if result.stopped and len(result.samples) < 8:
            raise DriveError(result.stopped)
        return result


def figures(result):
    """What a scan of a stretch says about it."""
    if not result.samples:
        return {"score": scan.score_of(result), "unreadable": len(result.unreadable)}
    stats = scan.statistics_of(result)
    return {"score": scan.score_of(result), "unreadable": len(result.unreadable),
            **{key: {k: stats[part][k] for k in ("average", "max")}
               for key, part in (("pi_errors", "first"), ("pi_failures", "second"))}}


# --------------------------------------------------------------------------
# the test

class Test:
    """A test burn as it goes along. `stripes` has what was burned, and then how good it was."""

    def __init__(self, session, disc, maker, ways, say=lambda text: None):
        self.session, self.disc, self.ways, self.say = session, disc, ways, say
        self.whole = disc["profile"] != writer.DVD_PLUS_RW or disc.get("background_format") != "complete"
        self.plan = plan(disc.get("room") or 0, ways, self.whole)
        self.end = disc["room"]
        self.stripes = []
        self.notes = []
        self.failed = None              # the way, as a number, that the burn broke down with
        self.stuck = False              # the switches of the drive cannot be changed any more
        self.fresh = False              # the laser was set anew for the next stripe, because of a switch
        self.tuned = set()              # speeds that the drive has set its laser at
        self.closed = False
        self.counter = Counter(session, maker)
        self.writer = writer.Writer(session, disc)

    def note(self, text):
        self.notes.append(text)
        self.say(text)

    def burn(self, on_stripe=lambda stripe, n: None, on_batch=None):
        """Burn all stripes. on_batch(n, share of the stripe) is called now and then."""
        with switches.Switches(self.session).put_back() as drive:
            for way in self.ways:
                drive.need(way.switches)
            if self.plan[0].way.switches:
                drive.set(self.plan[0].way.switches)
                writer.look_afresh(self.session)            # so that it takes in the disc with them on
                drive.keep(self.plan[0].way.switches)
            self.writer.prepare_steps(self.plan[0].way.kbps)
            self.tuned.add(self.plan[0].way.kbps)
            source = test_data()
            for n, stripe in enumerate(self.plan):
                on_stripe(stripe, n)
                try:
                    self._burn_one(drive, stripe, source, on_batch and (lambda share, n=n: on_batch(n, share)))
                except KeyboardInterrupt:
                    with contextlib.suppress(DriveError, KeyboardInterrupt):    # it takes no other orders until then
                        self.writer.flush(limit=120)
                    raise
                except DriveError as e:
                    if len(self.stripes) < 2 * len(self.ways):
                        raise
                    how = "could not go on" if self.failed is None else f"broke down at {stripe.way.name}"
                    self.note(f"The burn {how}, {100 * stripe.offset // self.end}% of the way across the disc: {e}. "
                              f"The {len(self.stripes)} stripes before that still count.")
                    break

    def _burn_one(self, drive, stripe, source, show):
        way, start = stripe.way, stripe.offset
        in_place = self.disc["profile"] == writer.DVD_PLUS_RW
        if self.stuck:
            way = way._replace(switches=0)
        elif way.switches != drive.now:
            way = self._switch(drive, way)
        self.writer.set_speed(way.kbps)
        if way.kbps not in self.tuned:
            self.tuned.add(way.kbps)
            with contextlib.suppress(DriveError):       # then it goes on with what it has
                if not in_place:
                    self.writer.calibrate()
        if not in_place:
            start, left = self.writer.goes_on_at()
            if left < stripe.sectors:
                raise DriveError("the disc is full")
        going, number, anew = writer.Burn(start), self.ways.index(way), self.fresh
        self.fresh, before = False, drive.stops()
        try:
            self.writer.write(start + stripe.sectors, source, going,
                              on_batch=show and (lambda now, _new: show((now.written - start) / stripe.sectors)))
            self.writer.flush(limit=300)
        except DriveError:
            self.failed = number
            raise
        stats, after = writer.stats_of(going, "dvd"), drive.stops()
        self.stripes.append({
            "way": number, "start": start, "sectors": stripe.sectors,
            "real_x": stats.get("average", {}).get("x"), "ready_s": stats["ready_s"],
            "pauses": stats["pauses"], "lowest_buffer_pct": stats["lowest_buffer_pct"],
            **({"laser_s": round(self.writer.laser_seconds, 1)} if anew and self.writer.laser_seconds else {}),
            **({} if after is None else {"stops": after - before if before and after >= before else after})})

    def _switch(self, drive, way):
        """Change the drive's switches between two stripes. It may look at the disc afresh over
        that and forget how it was set up. It also works out how to burn when it sets its
        laser, so without doing that again one setting would leak into the next."""
        try:
            drive.set(way.switches)
        except DriveError as e:
            drive.now = drive.read()
            if drive.now:
                raise
            self.note(f"The drive will not change its switches part-way through this disc ({e}), so the rest is "
                      "burned without them.")
            self.stuck, way = True, way._replace(switches=0)
        if self.disc["profile"] in writer.ONCE and not self.stuck:
            # HyperTuning works something out about these when they go in, so as if this one just had
            writer.look_afresh(self.session)
            drive.keep(way.switches)
        self.writer.prepare_steps(way.kbps)
        self.fresh = True
        return way

    def count(self, on_result=lambda stripe: None):
        """Count the errors in every stripe."""
        written = self.stripes[-1]["start"] + self.stripes[-1]["sectors"]
        try:
            self._count(written, on_result)
        except drivers.NotSupported:
            self.say("The drive wants the disc closed before it counts errors.")
            self.closed = True
            self.writer.finish_steps()
            self._count(written, on_result)

    def _count(self, written, on_result):
        # Round after round, but jumping about, so that even the first few cover all of the disc
        order = sorted(range(len(self.stripes)), key=lambda n: int(f"{n // len(self.ways):06b}"[::-1], 2))
        with self.counter.on(written):
            for stripe in (self.stripes[n] for n in order):
                first, sectors = settled(stripe["start"], stripe["sectors"])
                result = self.counter.count(first, sectors)
                stripe.update(at=round((first + sectors / 2) / self.end, 4), **figures(result))
                on_result(stripe)

    def close(self):
        """Close the disc, so that it can be read like any other. One that will be erased anyway
        does not need that."""
        if self.disc["profile"] in writer.ERASABLE:
            self.writer.flush(limit=300)
        elif not self.closed:
            self.closed = True
            self.writer.finish_steps()
