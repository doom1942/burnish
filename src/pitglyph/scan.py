# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Quality scans: the error counts a drive's own error correction reports.

MMC has no command for these, so every chipset maker added one. Each family is
a Driver here. A driver only has to say which discs it handles, start at a given
sector, and return one reading at a time.
"""

import statistics
import struct
import time
from typing import NamedTuple

from . import mmc
from .drive import DriveError, NoAnswer


class Kind(NamedTuple):
    """What is measured on one kind of disc."""
    key: str
    name: str
    step: int               # sectors in one reading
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
# drivers

class NotSupported(DriveError):
    """This drive does not answer this driver's command."""


class Driver:
    name = ""
    kinds = ()

    def command(self, kind):
        """The CDB for one reading, and the length of its reply."""
        raise NotImplementedError

    def decode(self, kind, data):
        """(sector, first-stage errors, second-stage errors)"""
        raise NotImplementedError

    def probe(self, session, kind):
        """Take one reading at the start of the disc, or raise NotSupported."""
        session.do(mmc.seek(0), "moving to the start of the disc", direction="none")
        cdb, size = self.command(kind)
        try:
            r = session.execute(cdb, alloc=size)
        except NoAnswer as e:
            raise DriveError("the drive did not answer when asked for error counts, so it may not support them. "
                             "If it has stopped responding, unplug it and plug it in again.") from e
        if not r.ok:
            raise NotSupported(r.why)
        return self.decode(kind, r.data), r.data


class MediaTek(Driver):
    """Lite-On drives, and many others built on MediaTek chips.

    F3 0E reads one interval and returns its position (4 bytes) and two error
    counts (2 bytes each), big-endian. Byte 8 is the interval in sectors on
    DVDs, and zero on other discs. On CDs the position is minutes, seconds and
    frames. The format was learned from QPxTool's Lite-On plug-in. This code was
    written separately.
    """
    name = "Lite-On / MediaTek"
    kinds = ("dvd", "cd", "bd")

    def command(self, kind):
        interval = kind.step if kind.key == "dvd" else 0
        return bytes([0xF3, 0x0E, 0, 0, 0, 0, 0, 0, interval, 0, 0, 0]), 16

    def decode(self, kind, data):
        if len(data) < 8:
            raise NotSupported(f"unexpected reply: {data.hex() or 'empty'}")
        sector, first, second = struct.unpack(">IHH", data[:8])
        if kind.key == "cd":
            minute, second_, frame = data[1:4]
            if second_ > 59 or frame > 74:
                raise NotSupported(f"unexpected reply: {data[:8].hex()}")
            sector = (minute * 60 + second_) * 75 + frame
        return sector, first, second


DRIVERS = (MediaTek(),)


def find_driver(session, kind):
    """The driver this drive answers, with its first reading. Raises NotSupported."""
    refusals = []
    for driver in DRIVERS:
        if kind.key not in driver.kinds:
            continue
        try:
            reading, raw = driver.probe(session, kind)
            return driver, reading, raw
        except NotSupported as e:
            refusals.append(f"{driver.name}: {e}")
    raise NotSupported("; ".join(refusals) or f"no driver covers {kind.name}")


# --------------------------------------------------------------------------
# scanning

class Scan:
    """Readings so far. Each sample is (sector, first, second, seconds)."""

    def __init__(self, kind):
        self.kind = kind
        self.samples = []
        self.unreadable = []    # [first sector, next sector that could be read]
        self.stopped = None     # why it ended early, if it did

    @classmethod
    def load(cls, kind, samples, unreadable=(), stopped=None):
        scan = cls(kind)
        scan.samples, scan.unreadable, scan.stopped = list(samples), list(unreadable), stopped
        return scan


def run_scan(session, driver, kind, end, on_batch=None, stall_seconds=15):
    """Read error counts from the start of the disc up to sector `end`.

    on_batch(scan, new_samples) is called about ten times a second. Unreadable
    patches are recorded and skipped, in growing steps, so one scratch does not
    end the scan. A drive can also run out of time on one, but if that happens
    three times in a row it has hung.
    """
    scan = Scan(kind)
    cdb, size = driver.command(kind)
    started = moved = reported = time.monotonic()
    position, failures, timeouts, sent = -kind.step, 0, 0, 0
    try:
        session.do(mmc.seek(0), "moving to the start of the disc", direction="none")
        while position + kind.step < end:
            try:
                r = session.execute(cdb, alloc=size)
                lost, over, why = not r.ok, r.sense_key != 0x03, r.why
                timeouts = 0
            except NoAnswer as e:
                timeouts += 1
                lost, over, why = True, not e.timed_out or timeouts == 3, str(e)
            now = time.monotonic()
            if lost:
                if over or failures >= 40:
                    scan.stopped = f"the drive stopped at sector {max(position, 0):,}: {why}"
                    break
                if not failures:
                    scan.unreadable.append([position + kind.step, end])
                position += kind.step * min(2 ** failures, 64)
                failures += 1
                moved = now
                if position + kind.step < end:
                    session.do(mmc.seek(position + kind.step), "moving past a damaged patch",
                               direction="none")
                continue
            sector, first, second = driver.decode(kind, r.data)
            if sector > position:
                if failures:
                    scan.unreadable[-1][1] = sector
                position, moved, failures = sector, now, 0
                scan.samples.append((sector, first, second, now - started))
            elif now - moved > stall_seconds:
                scan.stopped = f"the drive stopped moving at sector {sector:,}"
                break
            if on_batch and now - reported > 0.1:
                on_batch(scan, scan.samples[sent:])
                sent, reported = len(scan.samples), now
    except KeyboardInterrupt:
        scan.stopped = "stopped before the end"
    except DriveError as e:
        scan.stopped = str(e)
    if on_batch:
        on_batch(scan, scan.samples[sent:])
    return scan


# --------------------------------------------------------------------------
# results

def grouped(scan):
    """First-stage errors added up over the interval their limit applies to."""
    kind = scan.kind
    if kind.group == 1:
        return [(s[0], s[1]) for s in scan.samples]
    width = kind.group * kind.step
    sums = {}
    for sector, first, _second, _t in scan.samples:
        sums[sector // width] = sums.get(sector // width, 0) + first
    return [(group * width, total) for group, total in sorted(sums.items())]


def speed_curve(scan, points=300):
    """[(sector, x), ...] measured from the times of the readings."""
    samples = scan.samples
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
    return {
        "scanned_mb": round(sectors * mmc.SECTOR / 1048576, 1),
        "coverage_pct": round(min(100.0, 100 * len(samples) * kind.step / sectors), 1),
        "elapsed_s": round(elapsed, 1),
        "speed_x": {
            "average": round((sectors - kind.step) / elapsed / kind.sectors_1x, 2) if elapsed else 0,
            "start": round(statistics.median(speeds[:edge]), 2) if speeds else 0,
            "end": round(statistics.median(speeds[-edge:]), 2) if speeds else 0,
        },
        "first": {
            "name": kind.first, "unit": kind.first_unit, "limit": kind.first_limit,
            "total": sum(s[1] for s in samples), "max": max(first),
            "average": round(statistics.fmean(first), 2),
            "over_limit": sum(1 for v in first if v > kind.first_limit),
        },
        "second": {
            "name": kind.second, "unit": kind.second_unit, "limit": kind.second_limit,
            "total": sum(second), "max": max(second),
            "average": round(statistics.fmean(second), 3),
            "over_limit": sum(1 for v in second if v > kind.second_limit),
        },
        "unreadable": len(scan.unreadable),
    }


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


def trouble_spots(scan):
    """Every reading that breaks a limit or could not be read, worst first."""
    kind = scan.kind
    spots = [{"sector": start, "first": None, "second": None,
              "problem": f"unreadable, up to sector {until}"} for start, until in scan.unreadable]
    width = kind.group * kind.step
    heavy = ({sector // width for sector, total in grouped(scan) if total > kind.first_limit}
             if kind.first_uses == "max" else set())
    over = []
    for sector, first, second, _t in scan.samples:
        if second > kind.second_limit:
            over.append({"sector": sector, "first": first, "second": second,
                         "problem": f"{kind.second} over {kind.second_limit:g}"})
        elif sector // width in heavy:
            over.append({"sector": sector, "first": first, "second": second,
                         "problem": f"in a stretch with {kind.first} over {kind.first_limit:g}"})
    over.sort(key=lambda s: (-s["second"], -s["first"], s["sector"]))
    return spots + over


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
