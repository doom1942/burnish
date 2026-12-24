# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Quality scans: reading a drive's error counts across a disc, and judging them.
drivers.py knows how to get them from each family of drives."""

import contextlib
import math
import statistics
import time
from typing import NamedTuple

from . import mmc
from .drive import INTERRUPTED, DriveError, NoAnswer
from .drivers import NoReading


class Kind(NamedTuple):
    """What is measured on one kind of disc."""
    key: str
    name: str
    step: int               # sectors that one reading counts
    sectors_1x: float       # sectors per second at 1x
    command_kbps_1x: float  # what drives call 1x in a speed command
    first: str              # errors the first stage of correction fixed
    second: str             # errors it could not fix by itself
    first_unit: str
    second_unit: str
    group: int              # readings added together for the first limit
    first_limit: float
    second_limit: float
    first_uses: str         # judge the first limit by "max" or "avg"
    columns: tuple          # names in the CSV file
    speed: int              # default scan speed


KINDS = {
    "dvd": Kind("dvd", "DVD", 16, 1385000 / 2048, 1385, "PI errors", "PI failures",
                "in 8 ECC blocks", "in one ECC block", 8, 280, 4, "max",
                ("pi_errors", "pi_failures"), 4),
    "cd": Kind("cd", "CD", 75, 75, 176.4, "C1 errors", "C2 errors",
               "per second", "per second", 1, 220, 0, "max", ("c1", "c2"), 24),
    "bd": Kind("bd", "Blu-ray", 32, 4495500 / 2048, 4495.5, "LDC errors", "BIS errors",
               "in one ECC cluster, on average", "in one ECC cluster", 1, 13, 15, "avg",
               ("ldc", "bis"), 4),
}


# --------------------------------------------------------------------------
# scanning

class Scan:
    """Readings so far. Each sample is (sector, first, second, seconds). `jitter` is
    what run_jitter() returned, on drives that can measure it. `places` is how many
    places a quick scan looks at, and 0 if every sector was read."""

    def __init__(self, kind, places=0):
        self.kind, self.places = kind, places
        self.samples = []
        self.unreadable = []    # [first sector, next sector that could be read]
        self.stopped = None     # why it ended early, if it did
        self.skipped = 0        # answers that made no sense
        self.jitter = []

    @classmethod
    def load(cls, kind, samples, unreadable=(), stopped=None, places=0):
        scan = cls(kind, places)
        scan.samples, scan.unreadable, scan.stopped = list(samples), list(unreadable), stopped
        return scan


def run_scan(session, driver, end, on_batch=None, stall_seconds=15, start=0, most=None):
    """Read error counts from sector `start` up to sector `end`, or `most` readings if
    that is less, with a driver that has been started.

    on_batch(scan, new_samples) is called about ten times a second. Unreadable
    patches are recorded and skipped, in growing steps, so one scratch does not
    end the scan. A drive can also run out of time on one, but if that happens
    three times in a row it has hung.
    """
    kind = driver.kind
    scan = Scan(kind)
    started = moved = reported = time.monotonic()
    position, failures, timeouts, sent = start - kind.step, 0, 0, 0
    stride = kind.step      # how far this drive moves on between readings
    try:
        driver.move(session, start)
        while position + kind.step < end and (most is None or len(scan.samples) < most):
            try:
                sector, first, second = driver.read(session, position + kind.step)
                lost, over, why = False, False, None
                timeouts = 0
            except NoAnswer as e:
                timeouts += 1
                lost, over, why = True, not e.timed_out or timeouts == 3, str(e)
            except NoReading as e:
                lost, over, why = True, not e.damage, str(e)
            now = time.monotonic()
            if lost:
                if end - position < stride + kind.step and not failures:
                    break       # less than one reading was left
                if over or failures >= 40:
                    scan.stopped = f"the drive stopped at sector {max(position, 0):,}: {why}"
                    break
                if not failures:
                    scan.unreadable.append([position + kind.step, end])
                position += kind.step * min(2 ** failures, 64)
                failures += 1
                moved = now
                if position + kind.step < end:
                    driver.move(session, position + kind.step)
                continue
            if sector >= end:
                break           # it went past the end, and counted something else there
            if sector > position:
                if failures:
                    scan.unreadable[-1][1] = sector
                else:
                    stride = min(sector - position, 2 * kind.step)
                position, moved, failures = sector, now, 0
                if first is None:
                    scan.skipped += 1
                else:
                    scan.samples.append((sector, first, second, now - started))
            elif now - moved > stall_seconds:
                scan.stopped = f"the drive stopped moving at sector {sector:,}"
                break
            if on_batch and now - reported > 0.1:
                on_batch(scan, scan.samples[sent:])
                sent, reported = len(scan.samples), now
    except KeyboardInterrupt:
        scan.stopped = INTERRUPTED
    except DriveError as e:
        scan.stopped = str(e)
    if on_batch:
        with contextlib.suppress(KeyboardInterrupt):    # it is done, so there is nothing left to stop
            on_batch(scan, scan.samples[sent:])
    return scan


PLACES = 360                                    # that a quick scan looks at
READINGS = {"dvd": 16, "cd": 2, "bd": 8}        # at each of them


def worth_sampling(kind, end):
    """Whether a quick scan would leave out enough of the disc to be any quicker."""
    return end > 4 * PLACES * READINGS[kind.key] * kind.step


def run_quick(session, driver, end, on_batch=None):
    """Read error counts at places spread evenly over the disc. That takes minutes less
    than all of it, and can miss a small bad spot. on_batch is as in run_scan()."""
    kind = driver.kind
    scan = Scan(kind, PLACES)
    readings, began = READINGS[kind.key], time.monotonic()
    reported, sent = began, 0
    for place in range(PLACES):
        start = -(-end * place // (PLACES * kind.step)) * kind.step
        # Room for a drive that moves on further than it counts
        until = min(end, start + 2 * (readings + 1) * kind.step)
        at = time.monotonic() - began
        part = run_scan(session, driver, until, start=start, most=readings)
        scan.samples += [(sector, first, second, at + seconds) for sector, first, second, seconds in part.samples]
        scan.unreadable += part.unreadable
        scan.skipped += part.skipped
        now = time.monotonic()
        if on_batch and (now - reported > 0.1 or part.stopped or place + 1 == PLACES):
            try:
                on_batch(scan, scan.samples[sent:])
            except KeyboardInterrupt:
                part.stopped = part.stopped or INTERRUPTED
            sent, reported = len(scan.samples), now
        if part.stopped:
            scan.stopped = part.stopped
            break
    return scan


def stretches(scan):
    """The readings of a quick scan, place by place."""
    apart = 4 * scan.kind.step
    start = 0
    for i in range(1, len(scan.samples) + 1):
        if i == len(scan.samples) or not 0 < scan.samples[i][0] - scan.samples[i - 1][0] <= apart:
            yield scan.samples[start:i]
            start = i


def run_jitter(session, driver, end, places=400, on_batch=None):
    """Measure jitter and beta at places spread evenly over the disc, with a driver
    that can. Returns [(sector, jitter, beta, the drive's own number), ...], which is
    shorter if it was stopped. on_batch(new samples, share) is called about ten times
    a second."""
    samples, sent, reported = [], 0, time.monotonic()
    apart = max(driver.jitter_sectors, end // places)
    try:
        driver.start_jitter(session)
        for sector in range(0, end - driver.jitter_sectors + 1, apart):
            try:
                samples.append((sector, *driver.read_jitter(session, sector)))
            except NoReading as e:
                if not e.damage:
                    raise
            now = time.monotonic()
            if on_batch and now - reported > 0.1:
                on_batch(samples[sent:], sector / end)
                sent, reported = len(samples), now
    except KeyboardInterrupt:
        pass
    if on_batch:
        with contextlib.suppress(KeyboardInterrupt):
            on_batch(samples[sent:], 1)
    return samples


# --------------------------------------------------------------------------
# results

class Sums:
    """Adds up first-stage errors over what their limit applies to, which on a DVD
    is eight readings in a row. It goes by readings and not by sectors, because a
    drive can move on further than it counts: an ASUS SDRW-08D2S-U counts 16
    sectors and is 17 further on for the next reading."""

    def __init__(self, kind):
        self.kind = kind
        self.start = self.last = None       # the first and the latest sector in this sum
        self.count = self.total = 0

    def add(self, sector, first):
        """Take in the next reading. Returns where its sum starts and what it is so far."""
        kind = self.kind
        if self.start is None or self.count == kind.group or sector - self.last > kind.group * kind.step:
            self.start, self.count, self.total = sector, 0, 0       # it is full, or there was a gap
        self.last = sector
        self.count += 1
        self.total += first
        return self.start, self.total


def grouped(scan):
    """First-stage errors added up over what their limit applies to: [(first sector, sum), ...]"""
    sums = Sums(scan.kind)
    return list(dict(sums.add(sector, first) for sector, first, _second, _t in scan.samples).items())


def speed_curve(scan, points=300):
    """[(sector, x), ...] measured from the times of the readings."""
    samples = scan.samples
    if scan.places:         # only from one reading to the next in the same place
        return [(part[-1][0], (part[-1][0] - part[0][0]) / (part[-1][3] - part[0][3]) / scan.kind.sectors_1x)
                for part in stretches(scan) if part[-1][3] > part[0][3]]
    stride = max(1, len(samples) // points)
    curve = []
    for i in range(stride, len(samples), stride):
        a, b = samples[i - stride], samples[i]
        if b[3] > a[3]:
            curve.append((b[0], (b[0] - a[0]) / (b[3] - a[3]) / scan.kind.sectors_1x))
    return curve


def statistics_of(scan):
    kind, samples = scan.kind, scan.samples
    first = [total for _sector, total in grouped(scan)]
    second = [s[2] for s in samples]
    sectors = samples[-1][0] - samples[0][0] + kind.step
    elapsed = samples[-1][3] - samples[0][3]
    speeds = [x for _sector, x in speed_curve(scan)]
    edge = max(1, len(speeds) // 20)
    if scan.places:
        average = statistics.fmean(speeds) if speeds else 0
    else:
        average = (sectors - kind.step) / elapsed / kind.sectors_1x if elapsed else 0
    return {
        "scanned_mb": round(sectors * mmc.SECTOR / 1048576, 1),
        "coverage_pct": round(min(100.0, 100 * len(samples) * kind.step / sectors), 1),
        "elapsed_s": round(elapsed, 1),
        "speed_x": {
            "average": round(average, 2),
            "start": round(statistics.median(speeds[:edge]), 2) if speeds else 0,
            "end": round(statistics.median(speeds[-edge:]), 2) if speeds else 0,
        },
        "first": {
            "name": kind.first, "unit": kind.first_unit, "limit": kind.first_limit,
            "total": None if scan.places else sum(s[1] for s in samples), "max": max(first),
            "average": round(kind.group * statistics.fmean(s[1] for s in samples), 2),
            "over_limit": sum(1 for v in first if v > kind.first_limit),
        },
        "second": {
            "name": kind.second, "unit": kind.second_unit, "limit": kind.second_limit,
            "total": None if scan.places else sum(second), "max": max(second),
            "average": round(statistics.fmean(second), 3),
            "over_limit": sum(1 for v in second if v > kind.second_limit),
        },
        "unreadable": len(scan.unreadable),
    }


def jitter_stats(samples):
    """Averages and extremes, and how often each value of jitter came up. The bars
    of the histogram start at "from" and are "width" percent wide."""
    jitter, beta = [s[1] for s in samples], [s[2] for s in samples]
    low, high = min(jitter), max(jitter)
    width = next((w for w in (0.1, 0.2, 0.5, 1) if (high - low) / w < 36), 2)
    start = math.floor(low / width + 1e-9)
    counts = [0] * (math.floor(high / width + 1e-9) - start + 1)
    for value in jitter:
        counts[math.floor(value / width + 1e-9) - start] += 1
    return {"places": len(samples),
            **{name: {"average": round(statistics.fmean(v), 2), "min": round(min(v), 2), "max": round(max(v), 2)}
               for name, v in (("jitter", jitter), ("beta", beta))},
            "histogram": {"from": round(start * width, 2), "width": width, "counts": counts}}


# Share of each limit that a grade allows: (first stage, second stage)
GRADES = (("Excellent", 0.25, 0.50), ("Good", 0.50, 0.75), ("Acceptable", 1.0, 1.0))


def grade_of(kind, stats):
    """A grade and the reason for it. The rubric is in docs/results.md."""
    first, second = stats["first"], stats["second"]
    averaged = kind.first_uses == "avg"
    value = first["average" if averaged else "max"]
    if stats["unreadable"]:
        n = stats["unreadable"]
        return {"grade": "Bad", "reason": f"The drive could not read the disc in "
                                          f"{n} place{'s' if n > 1 else ''}."}
    for name, first_share, second_share in GRADES:
        if value <= kind.first_limit * first_share and second["max"] <= kind.second_limit * second_share:
            return {"grade": name, "reason": f"{kind.first} {'average' if averaged else 'peak at'} "
                                             f"{value:g} against a limit of {kind.first_limit:g}, and "
                                             f"{kind.second} peak at {second['max']} against "
                                             f"{kind.second_limit:g}."}
    over = [f"{label} {verb} {v:g}, over the limit of {limit:g}" for label, verb, v, limit in (
                (kind.first, "average" if averaged else "reach", value, kind.first_limit),
                (kind.second, "reach", second["max"], kind.second_limit)) if v > limit]
    return {"grade": "Poor", "reason": ", and ".join(over) + "."}


def score_of(scan):
    """How well a stretch of a DVD was burned, as one number to compare burns by. 0 is perfect
    and 100 is about as much as a player should have to cope with: PI errors at their limit
    on average, or one PI failure in every block. It goes by averages, because a speck of
    dust says nothing about the burn. What could not be read counts for a lot."""
    if not scan.samples:
        return 500.0
    lost = sum(until - start for start, until in scan.unreadable) / scan.kind.step
    first = statistics.fmean(total for _sector, total in grouped(scan)) / scan.kind.first_limit
    second = statistics.fmean(s[2] for s in scan.samples)
    return round(100 * (first + second + (1 if lost else 0) + 4 * lost / (lost + len(scan.samples))), 1)


class Curve:
    """The error score all over the part of a disc that is scanned, in so many equal parts, while the
    scan goes on. As score_of(), but without what could not be read."""
    PARTS = 48

    def __init__(self, kind, end):
        self.kind, self.end = kind, end
        self.sums = [[0, 0, 0] for _ in range(self.PARTS)]          # readings, first-stage and second-stage errors

    def add(self, samples):
        """Take in more readings. Returns what that changes: [[part, score], ...]"""
        changed = set()
        for sector, first, second, _t in samples:
            part = min(self.PARTS - 1, sector * self.PARTS // self.end)
            mine = self.sums[part]
            mine[0] += 1
            mine[1] += first
            mine[2] += second
            changed.add(part)
        return [[part, self.score(part)] for part in sorted(changed)]

    def score(self, part):
        count, first, second = self.sums[part]
        return round(100 * (self.kind.group * first / self.kind.first_limit + second) / count, 1) if count else None

    def scores(self):
        return [self.score(part) for part in range(self.PARTS)]


def trouble_spots(scan):
    """Every reading that breaks a limit or could not be read, worst first."""
    kind = scan.kind
    spots = [{"sector": start, "first": None, "second": None,
              "problem": f"unreadable, up to sector {until}"} for start, until in scan.unreadable]
    heavy = ({start for start, total in grouped(scan) if total > kind.first_limit}
             if kind.first_uses == "max" else set())
    sums, over = Sums(kind), []
    for sector, first, second, _t in scan.samples:
        start, _total = sums.add(sector, first)
        if second > kind.second_limit:
            over.append({"sector": sector, "first": first, "second": second,
                         "problem": f"{kind.second} over {kind.second_limit:g}"})
        elif start in heavy:
            over.append({"sector": sector, "first": first, "second": second,
                         "problem": f"in a stretch with {kind.first} over {kind.first_limit:g}"})
    over.sort(key=lambda s: (-s["second"], -s["first"], s["sector"]))
    return spots + over


def bad_spots(scan):
    """The same for files.affected(): [(first sector, next sector, what is wrong), ...]"""
    return [(start, until, "unreadable") for start, until in scan.unreadable] + \
        [(s["sector"], s["sector"] + scan.kind.step, "over the limits") for s in trouble_spots(scan)
         if s["first"] is not None]


def worst_sector(scan):
    """Where the disc is at its worst, even if nothing there broke a limit."""
    spots = trouble_spots(scan)
    return spots[0]["sector"] if spots else max(scan.samples, key=lambda s: (s[2], s[1]))[0]


def trouble_patches(scan):
    """trouble_spots() with neighbours joined up, worst first. Each patch has its
    sector range, how many readings were bad, and the worst counts in it."""
    kind, patches = scan.kind, []
    near = 4 * kind.group * kind.step
    for spot in sorted(trouble_spots(scan), key=lambda s: s["sector"]):
        lost = spot["first"] is None
        until = next((b for a, b in scan.unreadable if a == spot["sector"]), None) if lost else \
            spot["sector"] + kind.step
        last = patches[-1] if patches else None
        if last and last["unreadable"] == lost and spot["sector"] - last["until"] <= near:
            last["until"] = until
            last["readings"] += 1
            if not lost:
                last["first"] = max(last["first"], spot["first"])
                last["second"] = max(last["second"], spot["second"])
        else:
            patches.append({"sector": spot["sector"], "until": until, "readings": 1, "unreadable": lost,
                            "first": spot["first"], "second": spot["second"]})
    patches.sort(key=lambda p: (not p["unreadable"], -(p["second"] or 0), -(p["first"] or 0), p["sector"]))
    return patches
