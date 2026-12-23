# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Checking a blank disc: how hard it is for the laser to stay in focus and on the track.

A blank has a groove for the laser to follow and nothing else. While following it, a drive
keeps correcting how high its lens is (focus) and where it points (tracking). A disc that
is warped or off-centre needs more of both. The figures are the drive's own. They have no
unit and no agreed limits, so they only compare blanks in the same drive at the same speed.

Three makers have a command for this. The ones used here are the ones QPxTool sends.
"""

import contextlib
import statistics
import struct
import time

from . import mmc, writer
from .drive import INTERRUPTED, DriveError, NoAnswer
from .drivers import NoReading, NotSupported, _ask, _bcd, _frames

SAMPLES = 120           # of the drive's own answers that are kept, to learn from


class _Way:
    """How one maker's drives do it. run() yields (sector, tracking, focus) until the end."""
    name = ""
    makers = ()             # names in the drive's vendor field. None means any drive
    kinds = ("dvd", "cd")

    def __init__(self, session, kind, end, x):
        self.session, self.kind, self.end, self.x = session, kind, end, x
        self.answers = []       # what the drive said, in hex: the first ones, and then some

    def run(self):
        raise NotImplementedError

    def stop(self):
        """Put the drive back to normal."""

    def keep(self, *replies):
        self.count = getattr(self, "count", 0) + 1
        if self.count <= SAMPLES // 3 or (self.count % 100 == 0 and len(self.answers) < SAMPLES):
            self.answers.append(" ".join(r[:24].hex() for r in replies))


class LiteOn(_Way):
    """Lite-On drives and others on MediaTek chips. The drive runs over the disc by itself.
    One command reads the two figures, and another one where it has got to."""
    name = "Lite-On / MediaTek"
    makers = None
    pause = 0.02            # seconds between two questions
    stuck_after = 400       # times in the same place

    def run(self):
        session, cd = self.session, self.kind == "cd"
        session.execute(mmc.start_stop(True), direction="none", timeout_ms=60000)
        session.wait_ready()
        session.execute(mmc.seek(0), direction="none")
        _ask(session, [0xDF, 0x08, 0x01, 0 if cd else 3, 2 if cd else 0, 0, 0, int(self.x) & 0xFF, 0, 0, 0, 0],
             data=bytes(16))
        base, last, same = None, -1, 0
        while True:
            figures = session.execute(bytes([0xDF, 0x08, 0x02]) + bytes(9), alloc=65536)
            place = session.execute(bytes([0xDF, 0x02, 0x09]) + bytes(9), alloc=65536)
            for r, size in ((figures, 2), (place, 3)):
                if not r.ok or len(r.data) < size:
                    raise NoReading(r.why if not r.ok else "an empty reply")
            self.keep(figures.data, place.data)
            sector = _frames(*map(_bcd, place.data[:3])) if cd else int.from_bytes(place.data[:3], "big")
            if base is None:            # where the drive starts to count: at the hub or at the first sector
                base = 150 if cd and sector >= 150 else 0x30000 if sector >= 0x2F000 and not cd else 0
            sector = max(0, sector - base)
            if sector < last - 1000:    # it has gone back to the start, so that was the end
                return
            same = same + 1 if sector == last else 0
            if same >= self.stuck_after:
                if last >= self.end * 0.98:
                    return
                raise DriveError(f"the drive stopped moving at sector {sector:,}")
            if sector != last:
                last = sector
                yield min(sector, self.end - 1), figures.data[0], figures.data[1]
            if sector >= self.end - 2048:
                return
            time.sleep(self.pause)

    def stop(self):
        self.session.execute(mmc.seek(0), direction="none")


class Plextor(_Way):
    """Plextor drives. The drive runs over the disc by itself and fills a table with a pair of
    figures for every 25,600 sectors, or every minute on a CD."""
    name = "Plextor"
    makers = ("PLEXTOR",)
    places = 99

    def run(self):
        session, cd = self.session, self.kind == "cd"
        last = self.end - 1
        end = bytes([*divmod(last + 150, 4500)[:1], (last + 150) // 75 % 60, (last + 150) % 75]) if cd else \
            last.to_bytes(3, "big")
        apart, given = 4500 if cd else 25600, 0
        kbps = round(self.x * writer.one_x(self.kind))
        session.execute(mmc.set_cd_speed(0xFFFF, write_kbps=kbps), direction="none")
        _ask(session, bytes([0xF3, 0x1F, 0x03, 0x01, 0, 0, 0]) + end)
        while given < self.places and given * apart < self.end:
            working = not session.execute(mmc.TEST_UNIT_READY, direction="none").ok
            table = _ask(session, [0xF5, 0, 0, 0x0C, 0, 0, 0, 0, 0, 0xCE], 0xCE)
            self.keep(table)
            pairs = [tuple(table[at:at + 2]) for at in range(8, 8 + 2 * self.places, 2)]
            while given < self.places and all(pairs[given]) and given * apart < self.end:
                yield given * apart, *pairs[given]
                given += 1
            if not working:             # it is done, so there is nothing more to come
                return
            time.sleep(0.1)

    def stop(self):
        with contextlib.suppress(NoReading):
            _ask(self.session, [0xF3, 0x1F, 0x04, 0, 0, 0, 0, 0, 0, 0])


class BenQ(_Way):
    """BenQ drives, for DVDs. Each place is asked for by its address on the disc."""
    name = "BenQ"
    makers = ("BENQ",)
    kinds = ("dvd",)
    # What the drive calls its speeds
    speeds = ((16, 0x13), (12, 0x12), (10, 0x11), (8, 0x10), (6, 0x0F), (4, 0x0E), (0, 0x0D))

    def _order(self, what, address, last):
        return _ask(self.session, [0xFD, 0xFB, *b"BENQ", 5, what, *address.to_bytes(3, "big"), last], 8)

    def run(self):
        _ask(self.session, [0xFD, 0xF1, *b"BENQ", 0, 0, 0, 0, 0, 0])
        self._order(2, 0x25C000, 3)
        self._order(2, 0x030000, 4)
        speed = next(code for x, code in self.speeds if self.x >= x)
        for sector in range(0, self.end, 0x1000):
            data = self._order(speed, sector + 0x30000, 0)
            self.keep(data)
            tracking, focus = struct.unpack(">HH", data[3:7])
            yield sector, tracking / 10, focus / 10

    def stop(self):
        with contextlib.suppress(NoReading):
            _ask(self.session, [0xFD, 0xF2, *b"BENQ", 0, 0, 0, 0, 0, 0])


WAYS = (Plextor, BenQ, LiteOn)      # in the order they are tried


class Blank:
    """What was found on a blank disc. Each sample is (sector, tracking, focus, seconds)."""

    def __init__(self):
        self.samples = []
        self.name = ""
        self.answers = []
        self.stopped = None


def ways_for(maker, kind):
    """The ways worth trying with a drive of this make."""
    return [w for w in WAYS if kind in w.kinds and (w.makers is None or maker.strip().upper() in w.makers)]


def fastest(disc):
    """The speed to go over it at: the fastest one that the drive would burn it at."""
    return next((x for x, _kbps in writer.offered_speeds(disc)), 24 if disc["kind"] == "cd" else 4)


def check(session, maker, disc, on_batch=None):
    """Go over a blank disc once. on_batch(result, new samples) is called about ten times a
    second. Raises NotSupported."""
    kind, end = disc["kind"], disc.get("room")
    ways = ways_for(maker, kind)
    if ways and not end:
        raise DriveError("the drive does not say how big this disc is")
    x = fastest(disc)
    refusals = []
    for way in ways:
        run = way(session, kind, end, x)
        result, sent, reported = Blank(), 0, time.monotonic()
        result.name, result.answers = run.name, run.answers
        began = reported
        try:
            for sample in run.run():
                now = time.monotonic()
                result.samples.append((*sample, now - began))
                if on_batch and now - reported > 0.1:
                    on_batch(result, result.samples[sent:])
                    sent, reported = len(result.samples), now
        except KeyboardInterrupt:
            result.stopped = INTERRUPTED
        except NoAnswer as e:
            if not result.samples:
                raise DriveError("the drive did not answer when asked for focus and tracking errors, so it may not "
                                 "support them. If it has stopped responding, unplug it and plug it in again.") from e
            result.stopped = str(e)
        except NoReading as e:
            if not result.samples:
                refusals.append(f"{run.name}: {e}")
                with contextlib.suppress(DriveError):
                    run.stop()
                continue
            result.stopped = str(e)
        except DriveError as e:
            result.stopped = str(e)
        with contextlib.suppress(DriveError):
            run.stop()
        if on_batch:
            with contextlib.suppress(KeyboardInterrupt):
                on_batch(result, result.samples[sent:])
        return result, x
    raise NotSupported("; ".join(refusals) or f"no way is known for {disc['type']}")


def statistics_of(samples, end):
    """Averages and extremes, and the averages of the inner, middle and outer third."""
    result = {"places": len(samples)}
    for name, at in (("tracking", 1), ("focus", 2)):
        values = [s[at] for s in samples]
        thirds = [[s[at] for s in samples if s[0] * 3 // end == third] for third in range(3)]
        result[name] = {"average": round(statistics.fmean(values), 1), "max": round(max(values), 1),
                        "worst_sector": max(samples, key=lambda s, at=at: s[at])[0],
                        "thirds": [round(statistics.fmean(t), 1) if t else None for t in thirds]}
    return result


def summary_of(stats):
    parts = [f"{name.capitalize()} errors average {stats[name]['average']:g} and reach {stats[name]['max']:g}."
             for name in ("tracking", "focus")]
    return " ".join(parts)
