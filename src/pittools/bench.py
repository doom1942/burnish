# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Timed tests: transfer rate, surface, seek, burst, spin-up and CPU load."""

import contextlib
import ctypes
import os
import random
import statistics
import time

from . import mmc
from .drive import INTERRUPTED, DriveError, NoAnswer

CHUNK = 512             # sectors in one step of a transfer test (1 MiB)


# --------------------------------------------------------------------------
# reading the disc

class ReadError(Exception):
    """One place on the disc that could not be read."""
    timed_out = False       # the drive never answered, so trying again is slow and hopeless


class ScsiReader:
    """Reads through the drive connection. Can also set the read speed."""
    name = "SCSI commands"

    def __init__(self, session, only_data=False):
        self.session = session
        self.timeouts = 0       # in a row
        self.only_data = only_data
        self.audio = False      # the disc has audio tracks, which take another command

    def read(self, lba, count):
        # As many sectors per command as fit in 64 KB. Some drives cannot send more
        most, size = (27, mmc.CD_SECTOR) if self.audio else (32, mmc.SECTOR)
        parts = []
        for start in range(lba, lba + count, most):
            n = min(most, lba + count - start)
            command = mmc.read_cd(start, n) if self.audio else mmc.read_10(start, n)
            try:
                r = self.session.execute(command, alloc=n * size)
            except NoAnswer as e:
                self.timeouts += 1
                if not e.timed_out or self.timeouts == 5:       # it has gone, or it has hung
                    raise
                error = ReadError(str(e))
                error.timed_out = True
                raise error from e
            self.timeouts = 0
            if r.asc == 0x64 and not self.audio and not self.only_data:     # not a data track
                self.audio = True
                return self.read(lba, count)
            if not r.ok or len(r.data) != n * size:
                raise ReadError(r.why if not r.ok else "short read")
            parts.append(r.data)
        return b"".join(parts)


def copy_problem(session, disc):
    """Why a disc cannot be copied to an image, or None."""
    if disc.get("copy_protection") not in (None, "none"):
        return "this disc is copy protected, so Pit Tools leaves it alone"
    if (disc.get("sessions") or 1) > 1:
        return f"this disc was written in {disc['sessions']} goes, and Pit Tools can only copy one written in one go"
    if disc["kind"] == "cd":
        r = session.execute(mmc.read_toc(), alloc=804)
        tracks = mmc.parse_toc(r.data) if r.ok and len(r.data) >= 4 else []
        audio = sum(not t["data"] for t in tracks)
        if audio:
            return f"this CD has {_count(audio, 'audio track')}, and Pit Tools can only copy data yet"
        if len(tracks) > 1:
            return f"this CD has {len(tracks)} tracks, and Pit Tools can only copy CDs with one"
    return None


def end_of_data(reader, disc):
    """How much of a disc there is to copy, in sectors."""
    end = disc["blocks"]
    if disc["profile"] in mmc.REWRITTEN_IN_PLACE:       # these are always full, with old things at the end
        try:
            volume = reader.read(16, 1)
        except ReadError:
            return end
        used = int.from_bytes(volume[80:84], "little")
        if volume[:6] == b"\1CD001" and 0 < used < end:
            return min(end, -(-used // mmc.ECC) * mmc.ECC)
    elif disc["kind"] == "cd" and end > 3:              # some have two at the end that are only there to stop at
        for sector in (end - 1, end - 2):
            try:
                reader.read(sector, 1)
                return end
            except ReadError:
                continue
        return end - 2
    return end


class RawReader:
    """Reads /dev/rdiskN. Works without the helper, at the drive's own speed."""
    name = "/dev/rdisk"
    session = None

    def __init__(self, bsd):
        try:
            self.fd = os.open(f"/dev/r{bsd}", os.O_RDONLY)
        except OSError as e:
            raise DriveError(f"could not open /dev/r{bsd}: {e.strerror}") from e

    def read(self, lba, count):
        want, got = count * mmc.SECTOR, b""
        while len(got) < want:
            try:
                part = os.pread(self.fd, want - len(got), lba * mmc.SECTOR + len(got))
            except OSError as e:
                raise ReadError(e.strerror) from e
            if not part:
                raise ReadError("short read")
            got += part
        return got

    def close(self):
        os.close(self.fd)


# --------------------------------------------------------------------------
# CPU load

class CpuMeter:
    """System-wide CPU load between calls, as a percentage of all cores."""

    def __init__(self):
        self._last = self._ticks()

    @staticmethod
    def _ticks():
        """(busy, total) since boot, or None where neither source exists."""
        try:
            libc = ctypes.CDLL(None)
            host_statistics = libc.host_statistics          # macOS
            counts, size = (ctypes.c_uint * 4)(), ctypes.c_uint(4)
            if host_statistics(libc.mach_host_self(), 3, counts, ctypes.byref(size)):
                return None
            user, system, idle, nice = counts
            return user + system + nice, user + system + nice + idle
        except AttributeError:
            pass
        try:
            with open("/proc/stat", encoding="ascii") as f:  # Linux
                fields = [int(v) for v in f.readline().split()[1:9]]
            return sum(fields) - fields[3] - fields[4], sum(fields)
        except OSError:
            return None

    def percent(self):
        now, last = self._ticks(), self._last
        self._last = now
        if not now or not last or now[1] <= last[1]:
            return None
        return round(100 * (now[0] - last[0]) / (now[1] - last[1]), 1)


# --------------------------------------------------------------------------
# transfer rate and surface

class Transfer:
    """A sequential read. Each step is [sector, sectors, seconds, state], where
    state is good, slow, recovered, bad or different."""

    def __init__(self):
        self.steps = []
        self.cpu = []           # percent, about once a second
        self.bad = []           # first sector of each unreadable block
        self.recovered = []     # those that could be read on a slower retry
        self.different = []     # [first sector, how many] that have something else in them than they should
        self.stopped = None


def transfer(reader, end, on_batch=None, block=None, set_speed=None, attempts=3, sink=None, expect=None):
    """Read sectors 0 to `end`, timing each step.

    With `block`, a step that fails is read again in blocks of that many
    sectors, to find which ones cannot be read. Those get more attempts, slowly
    if `set_speed` is given: it is called with True before them and False after.

    sink(data) gets everything in order, with zeros for what cannot be read.
    expect(sector, count) says what should be there. Anything else is noted.
    """
    result, meter = Transfer(), CpuMeter()
    sent, reported, sampled = 0, time.monotonic(), time.monotonic()
    try:
        for lba in range(0, end, CHUNK):
            count = min(CHUNK, end - lba)
            start = time.monotonic()
            try:
                data, state = reader.read(lba, count), "good"
            except ReadError:
                data, state = bytes(count * mmc.SECTOR), "bad"
            now = time.monotonic()
            step = [lba, count, max(now - start, 1e-6), state]
            result.steps.append(step)
            if state == "bad" and block:
                data = _rescue(reader, result, step, block, set_speed, attempts)
            if expect and (block or state == "good"):
                _compare(result, step, data, expect(lba, count), block)
            if sink:
                sink(data)
            now = time.monotonic()
            if now - sampled >= 1 and (load := meter.percent()) is not None:
                result.cpu.append(load)
                sampled = now
            if on_batch and now - reported > 0.1:
                on_batch(result, result.steps[sent:])
                sent, reported = len(result.steps), now
    except KeyboardInterrupt:
        result.stopped = INTERRUPTED
    except DriveError as e:
        result.stopped = str(e)
    except OSError as e:                    # from the image, not from the disc
        result.stopped = f"the image could not be used: {e.strerror}"
    if not result.cpu and (load := meter.percent()) is not None:
        result.cpu.append(load)
    if on_batch:
        with contextlib.suppress(KeyboardInterrupt):    # it is done, so there is nothing left to stop
            on_batch(result, result.steps[sent:])
    return result


def _rescue(reader, result, step, block, set_speed, attempts):
    """Read a failed step block by block, then retry the blocks that fail."""
    lba, count = step[0], step[1]
    pieces, failed, hopeless = {}, [], set()
    for at in range(lba, lba + count, block):
        try:
            pieces[at] = reader.read(at, min(block, lba + count - at))
        except ReadError as e:
            failed.append(at)
            if e.timed_out:
                hopeless.add(at)
    if failed and set_speed:
        set_speed(True)
    for at in failed:
        size = min(block, lba + count - at)
        for _ in range(0 if at in hopeless else attempts):
            try:
                pieces[at] = reader.read(at, size)
                result.recovered.append(at)
                break
            except ReadError:
                continue
        else:
            pieces[at] = bytes(size * mmc.SECTOR)
            result.bad.append(at)
    if failed and set_speed:
        set_speed(False)
    if not any(at in result.bad for at in failed):
        step[3] = "recovered"
    return b"".join(pieces[at] for at in sorted(pieces))


def _compare(result, step, data, want, block):
    """Note the sectors that are not what they should be. Unreadable ones are known already."""
    if data == want:
        return
    lba, count = step[0], step[1]
    lost = {at + i for at in result.bad if lba <= at < lba + count for i in range(block or 0)}
    for i in range(count):
        part = slice(i * mmc.SECTOR, (i + 1) * mmc.SECTOR)
        if data[part] == want[part] or lba + i in lost:
            continue
        step[3] = "different"
        last = result.different[-1] if result.different else (0, 0)
        if sum(last) == lba + i:
            last[1] += 1
        else:
            result.different.append([lba + i, 1])


def mark_slow(result, factor=2.5):
    """Mark steps that took far longer than their neighbours. A drive slows down
    or re-reads where a disc is hard to read, so these are the weak spots. A
    twentieth of the disc is compared at a time, so a long bad stretch stands out
    and the normal rise in speed towards the edge does not."""
    rates = [s[1] / s[2] for s in result.steps]
    window = max(15, len(rates) // 40)
    for i, step in enumerate(result.steps):
        around = rates[max(0, i - window):i + window + 1]
        if step[3] == "good" and rates[i] * factor < statistics.median(around):
            step[3] = "slow"


def bad_spots(result, block):
    """What a surface test found, for files.affected(): [(first sector, next sector, what), ...]"""
    return sorted([(at, at + block, "unreadable") for at in result.bad]
                  + [(at, at + count, "different") for at, count in result.different]
                  + [(at, at + block, "needed a retry") for at in result.recovered]
                  + [(s[0], s[0] + s[1], "slow") for s in result.steps if s[3] == "slow"])


def transfer_stats(result, sectors_1x):
    """Speeds in MB/s (1 MB = 1,000,000 bytes) and in x."""
    good = [s for s in result.steps if s[3] != "bad"]
    sectors, seconds = sum(s[1] for s in result.steps), sum(s[2] for s in result.steps)
    rates = [s[1] / s[2] for s in good]
    # The median of nine neighbours, so one hiccup is not reported as the minimum
    smooth = [statistics.median(rates[max(0, i - 4):i + 5]) for i in range(len(rates))] or [0]
    edge = max(1, len(smooth) // 50)

    def speed(rate):
        return {"mb_s": round(rate * mmc.SECTOR / 1e6, 2), "x": round(rate / sectors_1x, 2)}
    states = [s[3] for s in result.steps]
    return {
        "read_mb": round(sectors * mmc.SECTOR / 1048576, 1),
        "elapsed_s": round(seconds, 1),
        "average": speed(sectors / seconds if seconds else 0),
        "start": speed(statistics.median(smooth[:edge])), "end": speed(statistics.median(smooth[-edge:])),
        "min": speed(min(smooth)), "max": speed(max(smooth)),
        "cpu_pct": round(statistics.fmean(result.cpu), 1) if result.cpu else None,
        "regions": {name: states.count(name) for name in ("good", "slow", "recovered", "bad", "different")},
        "unreadable_blocks": len(result.bad), "recovered_blocks": len(result.recovered),
        "different_sectors": sum(count for _at, count in result.different),
    }


def transfer_summary(stats):
    regions = stats["regions"]
    trouble = [f"{regions[k]:,} MB {label}" for k, label in
               (("slow", "slow"), ("recovered", "needed a retry"), ("bad", "unreadable"),
                ("different", "not the same")) if regions[k]]
    return (f"Average {stats['average']['mb_s']:g} MB/s ({stats['average']['x']:g}x), from "
            f"{stats['start']['x']:g}x to {stats['end']['x']:g}x. "
            + (", ".join(trouble) + "." if trouble else "Everything could be read."))


def _effort(stats):
    """How hard it was to read, if all of it could be read."""
    regions = stats["regions"]
    if regions["recovered"]:
        return f"{regions['recovered']:,} MB needed a second, slower read."
    if regions["slow"]:
        return f"{regions['slow']:,} MB was slow to read."
    return "Everything was read at the first try."


def _count(number, thing):
    return f"{number:,} {thing}{'s' if number != 1 else ''}"


def surface_verdict(stats):
    regions, lost = stats["regions"], stats["unreadable_blocks"]
    if regions["bad"]:
        reason = f"{_count(lost, 'block')} could not be read, even slowly." if lost else \
            f"{regions['bad']:,} MB could not be read."
        return {"title": "Damaged", "reason": reason}
    return {"title": "Readable", "reason": _effort(stats)}


def verify_verdict(stats, block, too_short=False, stopped=None):
    """What came out of comparing a disc with an image, or with the files that it was made of."""
    wrong, others = [], stats["different_sectors"]
    if others:
        wrong.append(f"{_count(others, 'sector')} on the disc {'is' if others == 1 else 'are'} not what "
                     f"{'it' if others == 1 else 'they'} should be.")
    if stats["regions"]["bad"]:
        wrong.append(f"{_count(stats['unreadable_blocks'] * block, 'sector')} could not be read.")
    if too_short:
        wrong.append("The disc is too short to have all of it.")
    if wrong:
        return {"title": "Not the same", "reason": " ".join(wrong)}
    if stopped:
        return {"title": "Not finished", "reason": "The disc is what it should be, as far as it was read."}
    return {"title": "Identical", "reason": f"Every byte on the disc is what it should be. {_effort(stats)}"}


def copy_verdict(stats, block):
    """What came out of copying a disc to an image."""
    if stats["regions"]["bad"]:
        lost = stats["unreadable_blocks"] * block
        return {"title": "Damaged", "reason": f"{_count(lost, 'sector')} could not be read, even slowly. The image has "
                                              "zeros in their place."}
    return {"title": "Complete", "reason": _effort(stats)}


# --------------------------------------------------------------------------
# seek, burst, spindle

SEEKS = {"random": "Random", "third": "One third of the disc", "full": "Full disc"}


def seek_test(reader, end, samples=1000, strokes=200, seed=42, on_batch=None):
    """Time single-sector reads after moving the laser. Returns
    {category: [(from, to, milliseconds), ...]}."""
    rng = random.Random(seed)
    results = {name: [] for name in SEEKS}
    third = end // 3

    def timed(category, start, target):
        begin = time.monotonic()
        try:
            reader.read(target, 1)
        except ReadError:
            return          # a damaged sector says nothing about seek time
        results[category].append((start, target, (time.monotonic() - begin) * 1000))
        if on_batch and sum(map(len, results.values())) % 10 == 0:
            on_batch(results)

    try:
        here = rng.randrange(end)
        for _ in range(samples):
            target = rng.randrange(end)
            timed("random", here, target)
            here = target
        for _ in range(strokes):
            start = rng.randrange(end - third)
            try:
                reader.read(start, 1)
            except ReadError:
                continue
            timed("third", start, start + third)
        here = 0
        for i in range(strokes):
            margin = rng.randrange(max(1, end // 100))
            target = end - 1 - margin if i % 2 == 0 else margin
            timed("full", here, target)
            here = target
    except KeyboardInterrupt:
        pass
    if on_batch:
        on_batch(results)
    return results


def seek_stats(results):
    out = {}
    for name, seeks in results.items():
        times = [ms for _a, _b, ms in seeks]
        if times:
            out[name] = {"samples": len(times), "average_ms": round(statistics.fmean(times), 1),
                         "median_ms": round(statistics.median(times), 1),
                         "max_ms": round(max(times), 1)}
    return out


def burst_test(reader, end, block=32, count=200):
    """Read one block over and over, so it comes from the drive's cache, then
    find the largest stretch the cache can repeat."""
    for place in (0.5, 0.25, 0.75, 0.1):    # somewhere undamaged
        lba = int(end * place) // 16 * 16
        try:
            reader.read(lba, block)
            break
        except ReadError:
            continue
    else:
        raise DriveError("the burst test found nowhere on the disc it could read")

    def rate(start, sectors, times=1):
        begin = time.monotonic()
        for _ in range(times):
            reader.read(start, sectors)
        return times * sectors * mmc.SECTOR / max(time.monotonic() - begin, 1e-9) / 1e6

    try:
        burst = rate(lba, block, count)
    except ReadError as e:
        raise DriveError(f"the burst test stopped: {e}") from e
    cached_kb, disc, sizes = 0, 0, []
    largest = 4096 * 1024 // mmc.SECTOR
    try:
        if lba + 4 * largest <= end:
            # What the disc itself gives nearby. A pause can only make a reading
            # too low, so the better of two counts, here and below
            disc = max(rate(lba + n * largest, largest) for n in (3, 2))
            for kb in (64, 128, 256, 512, 1024, 2048, 4096):
                sectors = kb * 1024 // mmc.SECTOR
                reader.read(lba, sectors)
                again = max(rate(lba, sectors) for _ in range(2))
                sizes.append({"kb": kb, "again_mb_s": round(again, 2)})
                if again > 1.5 * disc:
                    cached_kb = kb
    except ReadError:
        pass                                # keep the sizes measured so far
    return {"burst_mb_s": round(burst, 2), "block_kb": block * 2, "reads": count,
            "cache_repeats_kb": cached_kb, "disc_mb_s": round(disc, 2), "sizes": sizes}


def spin_test(session):
    """Seconds to stop the disc, and to start it and read from it again.

    Drives may report that they have stopped before the disc is still, so the
    first figure is the drive's word for it.
    """
    session.wait_ready()
    begin = time.monotonic()
    session.do(mmc.start_stop(False), "stopping the disc", direction="none", timeout_ms=60000)
    down = time.monotonic() - begin
    begin = time.monotonic()
    session.do(mmc.start_stop(True), "starting the disc", direction="none", timeout_ms=60000)
    session.wait_ready()
    session.do(mmc.read_10(0, 1), "reading after spin-up", alloc=mmc.SECTOR, timeout_ms=60000)
    return {"spin_down_s": round(down, 2), "spin_up_s": round(time.monotonic() - begin, 2)}
