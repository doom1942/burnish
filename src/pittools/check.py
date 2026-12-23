# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Tries everything Pit Tools can do with a drive, on a small scale, and says what works.

This is for drives that nobody has tried yet. The result also holds what the drive
answered, so that a problem can be understood by someone who does not have it.
"""

import contextlib
import platform
import statistics
import time
from collections import Counter

from . import bench, drivers, info, scan
from .drive import INTERRUPTED, DriveError, NoAnswer

# Where on the disc, as a share of it. One place is read twice, because counts that
# come from the disc have to agree with themselves
PLACES = (("start", 0), ("a quarter", 0.25), ("halfway", 0.5), ("halfway again", 0.5),
          ("three quarters", 0.75), ("end", 1))
READINGS = 128          # error counts at each place
SPEEDS = {"dvd": (2, 4, 6, 8), "cd": (4, 8, 10, 16, 24), "bd": (2, 4, 6)}       # worth asking a drive for


class Log:
    """Notes every command and its answer. What is on the disc stays out of it, and
    so does the drive's serial number."""
    ANSWERS = 40        # to the same command in a row
    BYTES = 512         # of each answer

    def __init__(self, session):
        self.entries = []
        self._execute = session.execute
        session.execute = self.execute

    def execute(self, cdb, alloc=0, direction="in", timeout_ms=30000, data=b""):
        began = time.monotonic()
        try:
            r = self._execute(cdb, alloc=alloc, direction=direction, timeout_ms=timeout_ms, data=data)
        except DriveError as e:
            self._note(cdb, data, str(e), began)
            raise
        if not r.ok:
            self._note(cdb, data, r.why, began)
        elif cdb[0] not in (0x28, 0xBE):        # READ(10) and READ CD return the disc's contents
            reply = without_serial_number(r.data) if cdb[0] == 0x46 else r.data
            self._note(cdb, data, reply[:self.BYTES].rstrip(b"\0").hex() or "ok", began)
        return r

    def _note(self, cdb, data, answer, began):
        last = self.entries[-1] if self.entries else {}
        if last.get("command") != cdb.hex() or last.get("sent", "") != data.hex():
            last = {"command": cdb.hex(), **({"sent": data.hex()} if data else {}), "times": 0, "seconds": 0,
                    "answers": []}
            self.entries.append(last)
        last["times"] += 1
        last["seconds"] = round(last["seconds"] + time.monotonic() - began, 4)
        if len(last["answers"]) < self.ANSWERS:
            last["answers"].append(answer)


def without_serial_number(data):
    """A GET CONFIGURATION reply with the serial number, feature 0108h, blanked."""
    data, at = bytearray(data), 8
    while at + 4 <= len(data):
        size = data[at + 3]
        if data[at:at + 2] == b"\x01\x08":
            data[at + 4:at + 4 + size] = bytes(len(data[at + 4:at + 4 + size]))
        at += 4 + size
    return bytes(data)


class Check:
    """What is known so far. Each step below adds to it, and returns whether that
    works and the details. None means it was not tried."""

    def __init__(self, session, drive):
        self.session, self.drive = session, drive
        self.reader = bench.ScsiReader(session)
        self.details = self.kind = self.driver = None
        self.blocks = 0
        self.found = {}

    def disc_details(self):
        self.details = info.gather(self.session)
        disc = self.details["disc"]
        if not disc:
            return None, self.details["state"]
        if disc["kind"] and disc.get("blocks") and disc.get("disc_status") != "blank":
            self.kind, self.blocks = scan.KINDS[disc["kind"]], disc["blocks"]
        return True, ", ".join(filter(None, (disc["type"], disc["manufacturer_code"], disc.get("disc_status"))))

    def error_counts(self):
        try:
            self.driver, _reading = drivers.find_driver(self.session, self.kind, self.drive.vendor, self.blocks)
        except drivers.NotSupported as e:
            return False, str(e)
        kind, places = self.kind, []
        self.driver.set_speed(self.session, kind.speed)
        length = min(READINGS * kind.step, self.blocks // 8)
        for name, share in PLACES:
            start = int((self.blocks - length) * share) // kind.step * kind.step
            began = time.monotonic()
            until = self.blocks if share == 1 else start + length
            result = scan.run_scan(self.session, self.driver, until, start=start)
            if result.stopped == INTERRUPTED:
                raise KeyboardInterrupt
            places.append({"place": name, "start": start, "seconds": round(time.monotonic() - began, 2),
                           "unreadable": result.unreadable, "stopped": result.stopped,
                           "readings": [list(s[:3]) for s in result.samples]})
        steps = Counter(b[0] - a[0] for p in places for a, b in zip(p["readings"], p["readings"][1:]))
        self.found["error_counts"] = {"driver": self.driver.name, "places": places,
                                      "sectors_between_readings": dict(steps.most_common(6))}
        stopped = next((p["stopped"] for p in places if p["stopped"]), None)
        good = [p for p in places if p["readings"]]
        if not good:
            return False, f"{self.driver.name}: {stopped or 'no readings'}"

        def average(place, part):
            return statistics.fmean(r[part] for r in place["readings"]) * (kind.group if part == 1 else 1)

        def spread(part, digits):
            values = [average(p, part) for p in good]
            return f"{min(values):.{digits}g} to {max(values):.{digits}g}"
        text = (f"{self.driver.name}. {kind.first} {spread(1, 3)}, {kind.second} {spread(2, 2)} on average, "
                "depending on the place")
        twice = [average(p, 1) for p in good if p["place"].startswith("halfway")]
        if len(twice) == 2:
            text += f". The same place read twice gave {twice[0]:.3g} and {twice[1]:.3g}"
        return not stopped, f"{text}. {stopped}" if stopped else text

    def jitter(self):
        if not self.driver:
            return None, "needs a drive that reports error counts"
        if not self.driver.jitter_sectors:
            return None, "there is no known command for it on this make of drive"
        self.driver.stop(self.session)
        samples = scan.run_jitter(self.session, self.driver, self.blocks, places=20)
        self.found["jitter"] = [[s[0], round(s[1], 2), *s[2:]] for s in samples]
        if not samples:
            return False, "no readings"
        stats = scan.jitter_stats(samples)
        return True, f"{stats['jitter']['average']:g}% on average, beta {stats['beta']['average']:g}%"

    def _speed(self, share):
        """How fast 12 MB can be read there, in x, once the disc is up to speed."""
        length = min(16 * bench.CHUNK, self.blocks // 8)
        warm, problem = length // 4, None
        for nearby in (0, 0.15, -0.15):         # the disc may be damaged in one place
            start = int((self.blocks - length) * min(1, max(0, share + nearby)))
            try:
                self.reader.read(start, warm)
                began = time.monotonic()
                self.reader.read(start + warm, length - warm)
                return (length - warm) / (time.monotonic() - began) / self.kind.sectors_1x
            except bench.ReadError as e:
                problem = problem or e
        raise DriveError(str(problem)) from problem

    def read_speed(self):
        if self.session.before_closing:         # error counts are done, so leave that mode
            with contextlib.suppress(DriveError):
                self.session.before_closing(self.session)
            self.session.before_closing = None
        self.session.set_read_speed(0xFFFF, self.blocks - 1)
        x = self.found["read_speed_x"] = {name: round(self._speed(share), 2)
                                          for name, share in (("start", 0), ("halfway", 0.5), ("end", 1))}
        return True, f"{x['start']:g}x at the start, {x['halfway']:g}x halfway, {x['end']:g}x at the end"

    def speed_control(self):
        free = self.found.get("read_speed_x")
        want = max((x for x in SPEEDS[self.kind.key] if free and x <= free["end"] * 0.6), default=None)
        if not want:
            return None, "needs a drive that reads faster"
        accepted = self.session.set_read_speed(round(want * self.kind.command_kbps_1x), self.blocks - 1)
        got = self.found["limited_x"] = round(self._speed(0.5), 2)
        self.session.set_read_speed(0xFFFF, self.blocks - 1)
        if not accepted:
            return False, f"it refused {want}x"
        return got < free["halfway"] * 0.9, \
            f"asked for {want}x, it read at {got:g}x halfway. Left alone, at {free['halfway']:g}x"

    def seek_time(self):
        seeks = bench.seek_test(self.reader, self.blocks, samples=40, strokes=6)
        stats = self.found["seek"] = bench.seek_stats(seeks)
        if "random" not in stats:
            return False, "no seek could be timed"
        full = f", {stats['full']['average_ms']:.0f} ms across the disc" if "full" in stats else ""
        return True, f"{stats['random']['average_ms']:.0f} ms to a random place{full}"

    def cache(self):
        r = self.found["burst"] = bench.burst_test(self.reader, self.blocks, count=100)
        size = f". It repeats up to {r['cache_repeats_kb']:,} KB" if r["cache_repeats_kb"] else ""
        return True, f"{r['burst_mb_s']:g} MB/s{size}"

    def spindle(self):
        r = self.found["spin"] = bench.spin_test(self.session)
        return True, f"{r['spin_up_s']:g} s to spin up and read, {r['spin_down_s']:g} s to stop"

    def untested_jitter(self):
        """Ask a Lite-On drive for jitter with the commands OptiScan uses for CDs. What
        comes back has never been checked against a known value, so it is only noted."""
        if not isinstance(self.driver, (drivers.MediaTek, drivers.LiteOn)):
            return None, "needs a drive that Lite-On made"

        def ask(number, sector, size):
            cdb = bytes([0xDF, 0x1B, number, 0, *sector.to_bytes(4, "big"), 0, 0, 0, 0])
            return self.session.execute(cdb, alloc=size, timeout_ms=10000)
        starts = ask(0xA1, 0, 12).ok
        time.sleep(0.2)
        answers = []
        for share in (0.02, 0.25, 0.5, 0.5, 0.75, 0.98):
            sector = int(self.blocks * share)
            self.reader.read(sector, self.kind.step)
            for number, size in ((0xA2, 12), (0x80, 16)) if starts else ((0x80, 16),):
                r = ask(number, sector, size)
                answers.append({"sector": sector, "command": f"df1b{number:02x}", "answered": r.ok,
                                "answer": r.data.hex() if r.ok else r.why})
        self.found["untested_jitter"] = answers
        self.reader.read(0, 1)          # it still does its normal work
        if not any(a["answered"] for a in answers):
            return False, answers[0]["answer"]
        return True, "the drive answered. What the answers mean still has to be worked out"


STEPS = (("Disc details", Check.disc_details), ("Error counts", Check.error_counts), ("Jitter", Check.jitter),
         ("Read speed", Check.read_speed), ("Speed control", Check.speed_control), ("Seek time", Check.seek_time),
         ("Cache", Check.cache), ("Spin-up", Check.spindle))
UNTESTED = (("Untested jitter command", Check.untested_jitter),)


def computer():
    version = platform.mac_ver()[0]
    return f"{'macOS ' + version if version else platform.system()}, {platform.machine()}"


def run(session, drive, begin, tell, untested=False):
    """Work through STEPS, and UNTESTED if asked. begin(name, share done) is called
    before each one and tell(name, works, detail) after it. Returns (what to add to
    the record, the Check)."""
    steps = STEPS + (UNTESTED if untested else ())
    log, check, rows, stopped = Log(session), Check(session, drive), [], None

    def row(name, works, detail):
        rows.append([name, works, detail[:1].upper() + detail[1:]])
        tell(*rows[-1])
    try:
        row("Direct connection", True, f"Pit Tools talks to the drive itself, on {computer()}")
        for done, (name, step) in enumerate(steps):
            begin(name, done / len(steps))
            if done and not check.kind:
                row(name, None, "needs a disc with something on it")
                continue
            gone = False
            try:
                works, detail = step(check)
            except (DriveError, bench.ReadError) as e:
                works, detail = False, str(e)
                gone = isinstance(e, NoAnswer) and not e.timed_out
            row(name, works, detail)
            if gone:
                stopped = detail
                break
    except KeyboardInterrupt:
        stopped = INTERRUPTED
    good, bad = (sum(1 for r in rows if r[1] is wanted) for wanted in (True, False))
    kind = (check.details or {}).get("disc") or {}
    summary = (f"{good} of {good + bad} work" if bad else "Everything it tried works") + \
        (f" with this {kind['type']}." if kind else ". There was no disc in it.")
    return {"computer": computer(), "connection": drive.connection, "rows": rows, "summary": summary,
            "stopped": stopped, "details": check.details, "found": check.found, "commands": log.entries}, check

