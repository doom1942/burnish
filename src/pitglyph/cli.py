# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""The pitglyph command.

With --events, a command prints one JSON object per line instead of text. The
Mac app is built on that stream. docs/ARCHITECTURE.md describes it.
"""

import argparse
import hashlib
import json
import os
import signal
import sys
import time

from . import VERSION, bench, burn, check, drivers, info, mmc, report, scan
from .drive import DriveError, Session, disc_sectors, list_drives, mount_points, pick_drive, release_from_macos
from .picture import (
    CLASSES,
    COLUMNS,
    RINGS,
    STATES,
    ScanPicture,
    TransferPicture,
    jitter_lines,
    jitter_spread,
)


class Output:
    """Text for people, or events for programs."""

    def __init__(self, events):
        self.events = events
        self.saving = False         # the test is over, so it is too late to stop it
        self._progress = False
        self._printing = self._pending = False
        self._stopped_at = None

    def interrupt(self, *_signal):
        """Ctrl-C or Stop. The first one ends the test, which then saves what it
        has. More of them are ignored for a while, so they cannot cut that short."""
        now = time.monotonic()
        if self.saving or (self._stopped_at and now - self._stopped_at < 10):
            return
        self._stopped_at = now
        if self._printing:          # half an event would be no use to anyone
            self._pending = True
        else:
            raise KeyboardInterrupt

    def say(self, text):
        self.event("log", text=text)
        self.hint(text)

    def hint(self, text):
        """Something only a person at a terminal needs to know."""
        if not self.events:
            self.end_progress()
            print(text, flush=True)

    def event(self, name, **data):
        if self.events:
            line = json.dumps({"event": name, **data}, separators=(",", ":"))
            self._printing = True
            print(line, flush=True)
            self._printing = False
            if self._pending:
                self._pending = False
                raise KeyboardInterrupt

    def progress(self, share, text, **data):
        if self.events:
            self.event("progress", share=round(share, 4), **data)
        else:
            print(f"\r{100 * share:5.1f}%  {text:60}", end="", flush=True)
            self._progress = True

    def end_progress(self):
        if self._progress:
            print()
            self._progress = False


def _minutes(seconds):
    return f"{seconds / 60:.0f} min left" if seconds >= 90 else f"{seconds:.0f} s left"


def _gb(sectors):
    size = sectors * mmc.SECTOR
    return f"{size / 1e9:.2f} GB" if size >= 1e9 else f"{size / 1e6:.0f} MB"


# --------------------------------------------------------------------------
# shared steps

def _readable_disc(details):
    disc = details["disc"]
    if not disc:
        raise DriveError(details["state"])
    if disc.get("disc_status") == "blank" or not disc.get("blocks"):
        raise DriveError("this disc is blank, so there is nothing to read")
    return disc


def _record(test, drive_name, disc, end, **extra):
    keep = ("type", "kind", "profile", "manufacturer_code", "blocks", "layers", "book_type",
            "disc_status", "data_start_sector", "layer_0_end_sector")
    return {"format": 2, "test": test, "version": VERSION,
            "date": time.strftime("%Y-%m-%dT%H:%M:%S"), "drive": drive_name,
            "disc": {k: disc[k] for k in keep if k in disc}, "end": end, **extra}


def _speed_text(requested, cav, accepted, measured=None):
    mode = "CAV" if cav else "CLV"
    if not requested:
        text = "the drive's own choice"
    elif accepted:
        text = f"{requested:g}x {mode} requested"
    else:
        text = f"the drive's own choice (it refused {requested:g}x)"
    if measured:
        text += f", measured {measured['start']:g}x to {measured['end']:g}x"
        if accepted and requested and not 0.6 * requested <= measured["average"] <= 1.25 * requested:
            text += ". The drive did not keep to the speed asked for"
    return text


def _measures(kind):
    """What a scan counts, for whoever draws it."""
    return {"first": {"name": kind.first, "unit": kind.first_unit, "limit": kind.first_limit, "uses": kind.first_uses},
            "second": {"name": kind.second, "unit": kind.second_unit, "limit": kind.second_limit}}


def _finish(out, record, paths):
    out.end_progress()
    out.event("done", record=record, paths={k: os.path.abspath(p) for k, p in paths.items()})
    out.hint(f"Report: {paths['html']}")


def _claim(args, out):
    """Find the drive and take the disc from macOS."""
    drive = pick_drive(args.device)
    for point in release_from_macos(drive, args.unmount):
        out.say(f"Unmounted {point} so the test can have the drive. The disc stays in.")
    return drive


# --------------------------------------------------------------------------
# looking

def cmd_list(args, out):
    drives = []
    for d in list_drives():
        points = mount_points(d.bsd) if d.bsd else []
        drives.append({**d._asdict(), "name": d.name, "mounted_at": points[0] if points else None})
    if args.events:
        out.event("drives", drives=drives)
        return 0
    if args.json:
        print(json.dumps(drives, indent=2))
        return 0
    for d in drives:
        disc = f"{d['disc_type'] or 'disc'} in {d['bsd']}" if d["bsd"] else "no disc"
        out.say(f"{d['name']:36} {disc:20} {d['mounted_at'] or ''}")
    if not drives:
        out.say("No CD, DVD or Blu-ray writer is connected.")
    return 0


def cmd_info(args, out):
    drive = _claim(args, out)
    try:
        session = Session(drive.selector)
    except DriveError as e:
        details = None if args.events else info.last_resort(drive, str(e))
        if not details:
            raise
        print(json.dumps(details, indent=2) if args.json else
              f"The drive could not be opened directly: {e}\n"
              f"These details come from {details['source']} instead.\n\n{details['text']}")
        return 0
    with session:
        details = info.gather(session)
        if args.timing and details["disc"]:
            details["spindle"] = bench.spin_test(session)
    if args.events:
        disc = details["disc"]
        out.say(", ".join(filter(None, (disc["type"], disc["manufacturer_code"], _gb(disc.get("blocks") or 0))))
                if disc else details["state"].capitalize())
        out.event("info", info=details, panel=info.panel(details))
    else:
        print(json.dumps(details, indent=2) if args.json else info.as_text(details))
    return 0


# --------------------------------------------------------------------------
# everything, briefly

VERDICTS = {True: "yes", False: "no", None: "-"}


def cmd_check(args, out):
    """Find out what works with a drive. The result can be sent to someone else."""
    drive = _claim(args, out)
    out.say(f"Drive: {drive.name}\nThis takes one to two minutes. The disc is only read.")
    with Session(drive.selector) as session:
        out.event("start", record={"test": "check", "drive": drive.name})

        def begin(name, share):
            out.event("stage", stage=name)
            out.event("progress", share=round(share, 4))

        def tell(name, works, detail):
            out.event("check", row=[name, works, detail])
            out.hint(f"{VERDICTS[works]:4} {name:18} {detail}")
        result, checked = check.run(session, drive, begin, tell, args.untested)
        out.saving = True
    disc = (result["details"] or {}).get("disc") or {"type": "no disc"}
    record = {**_record("check", drive.name, disc, checked.blocks), **result}
    out.say(record["summary"])
    if result["stopped"]:
        out.say(f"Partial check: {result['stopped']}")
    _finish(out, record, report.save_check(report.base_name(args.out_dir, "check"), record))
    return 0


# --------------------------------------------------------------------------
# quality

def cmd_quality(args, out):
    drive = _claim(args, out)
    with Session(drive.selector) as session:
        out.event("opening", drive=drive.name)
        disc = _readable_disc(info.gather(session))
        kind = scan.KINDS.get(disc["kind"])
        if not kind:
            raise DriveError(f"quality scans do not cover {disc['type']}")
        out.say(f"Drive: {drive.name}\nDisc:  {disc['type']}, "
                f"{disc['manufacturer_code'] or 'no manufacturer code'}, {_gb(disc['blocks'])}")
        try:
            driver, reading = drivers.find_driver(session, kind, drive.vendor, disc["blocks"])
        except drivers.NotSupported as e:
            message = ("This drive does not report error counts, so PitGlyph cannot grade a disc in it. "
                       "The speed and surface tests still work.")
            out.event("unsupported", message=message, detail=str(e))
            out.hint(f"{message}\n({e})")
            return 2
        out.say(f"Error counts: supported ({driver.name})")
        if args.probe_only:
            out.hint("First reading: " + (f"sector {reading[0]}, {reading[1]} {kind.first}, {reading[2]} {kind.second}"
                                          if reading else "the disc is damaged at the start"))
            out.event("supported", driver=driver.name, reading=reading)
            return 0
        if reading and reading[0] >= disc["blocks"]:
            raise DriveError(f"the drive says it is at sector {reading[0]:,}, which is not on the disc, so its "
                             "replies use a format PitGlyph does not know")

        blocks = disc["blocks"]
        end = min(blocks, args.mb * 512) if args.mb else blocks
        x = args.speed or kind.speed
        accepted = driver.set_speed(session, x, args.cav)
        if not accepted:
            out.say(f"The drive refused {x:g}x, so it will read at its own speed.")
        out.say(f"Scanning {_gb(end)}")
        out.hint("Ctrl-C stops and saves what there is.")
        record = _record("quality", drive.name, disc, end, driver=driver.name)
        out.event("start", record=record, columns=COLUMNS, rings=RINGS, classes=CLASSES,
                  speed_accepted=accepted, requested_x=x,
                  **_measures(kind))
        picture = ScanPicture(kind, end, info.layer_break(disc)) if args.events else None

        def show(running, new):
            if not running.samples:
                return
            at, seconds = running.samples[-1][0], running.samples[-1][3]
            back = running.samples[-min(len(running.samples), 200)]
            pace = (at - back[0]) / (seconds - back[3]) if seconds > back[3] else 0
            share = min(1.0, (at + kind.step) / end)
            left = (end - at) / pace if pace else None
            changes = picture.add(new, running.unreadable) if picture else {}
            out.progress(share, f"{_gb(at)}  {pace / kind.sectors_1x:.1f}x  "
                                f"{_minutes(left) if left is not None else ''}",
                         sector=at, speed_x=round(pace / kind.sectors_1x, 2),
                         remaining_s=round(left) if left is not None else None, **changes)
        result = scan.run_scan(session, driver, end, on_batch=show)
        if driver.jitter_sectors and not result.stopped:
            _measure_jitter(session, driver, end, result, out)
        out.saving = True
    out.end_progress()
    if len(result.samples) < 2:
        raise DriveError(result.stopped or "the drive returned no readings")
    stats = scan.statistics_of(result)
    grade = scan.grade_of(kind, stats)
    covered = result.samples[-1][0] + kind.step
    if covered < blocks * 0.99:
        grade["covers"] = f"only the first {_gb(covered)} of {_gb(blocks)}"
    record.update(stats=stats, grade=grade, speed={
        "requested_x": x, "mode": "CAV" if args.cav else "CLV", "accepted": accepted,
        "text": _speed_text(x, args.cav, accepted, stats["speed_x"])})
    if result.jitter:
        record["jitter"] = scan.jitter_stats(result.jitter)
    paths = report.save_scan(report.base_name(args.out_dir, "quality"), record, result)
    if result.stopped:
        out.say(f"Partial scan: {result.stopped}")
    if result.skipped > 1:
        out.say(f"The drive gave no usable count in {result.skipped:,} places. They may be bad ones.")
    for part in ("first", "second"):
        s = stats[part]
        out.say(f"{s['name']}: total {s['total']:,}, average {s['average']:g}, worst {s['max']:,} "
                f"{s['unit']} (limit {s['limit']:g})")
    if result.jitter:
        jitter = record["jitter"]["jitter"]
        out.say(f"Jitter: average {jitter['average']:g}%, worst {jitter['max']:g}%. "
                f"Beta: average {record['jitter']['beta']['average']:g}%")
    out.say(f"Speed: {record['speed']['text']}")
    out.say(f"Grade: {grade['grade']}. {grade['reason']}"
            + (f" Covers {grade['covers']}." if grade.get("covers") else ""))
    _finish(out, record, paths)
    return 0


def _measure_jitter(session, driver, end, result, out):
    """The second part of a quality scan, on drives that can do it. Whatever goes
    wrong here, the scan is still saved."""
    def show(new, share):
        out.progress(share, f"{new[-1][1]:.1f}% jitter" if new else "", **jitter_lines(new, end))
    try:
        out.end_progress()
        out.say("Measuring jitter")
        out.event("stage", stage="jitter")
        driver.stop(session)
        result.jitter = scan.run_jitter(session, driver, end, on_batch=show)
        if result.jitter:
            out.event("progress", share=1, spread=_spread(result.jitter))
    except DriveError as e:
        out.say(f"Jitter could not be measured: {e}")
    except KeyboardInterrupt:
        pass


def _spread(samples):
    bars, ticks = jitter_spread(scan.jitter_stats(samples)["histogram"])
    return {"bars": sorted(bars.items()), "ticks": ticks}


# --------------------------------------------------------------------------
# timed tests

class Bench:
    """A disc opened for reading, by SCSI commands or /dev/rdisk."""

    def __init__(self, drive, disc, reader, session, megabytes):
        self.drive, self.disc, self.reader, self.session = drive, disc, reader, session
        self.kind = scan.KINDS[disc["kind"] or "dvd"]
        self.end = min(disc["blocks"], megabytes * 512) if megabytes else disc["blocks"]
        self.mb_s_1x = round(self.kind.sectors_1x * mmc.SECTOR / 1e6, 4)

    def set_speed(self, x, cav=False):
        """Ask for x, or for full speed if x is 0. None if there is no way to ask."""
        if not self.session:
            return None
        kbps = round(x * self.kind.command_kbps_1x) if x else 0xFFFF
        return self.session.set_read_speed(kbps, self.disc["blocks"] - 1, cav)

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        (self.session or self.reader).close()


def open_bench(args, out):
    drive = _claim(args, out)
    megabytes = getattr(args, "mb", 0)
    if args.via != "raw":
        try:
            session = Session(drive.selector)
        except DriveError as e:
            if args.via == "scsi" or not drive.bsd:
                raise
            out.say(f"Reading through /dev/rdisk instead, without speed control. The drive could "
                    f"not be opened directly: {e}")
        else:
            try:
                disc = _readable_disc(info.gather(session))
            except BaseException:
                session.close()
                raise
            return Bench(drive, disc, bench.ScsiReader(session), session, megabytes)
    if not drive.bsd:
        raise DriveError("there is no disc in the drive")
    disc = {"type": drive.disc_type or "disc", "manufacturer_code": None, "blocks": disc_sectors(drive.bsd),
            "kind": {"CD": "cd", "BD": "bd"}.get(drive.disc_type[:2], "dvd")}
    return Bench(drive, disc, bench.RawReader(drive.bsd), None, megabytes)


def _run_transfer(b, args, out, test):
    """The sequential read behind transfer, surface and benchmark."""
    x, surface = args.speed or 0, test == "surface"
    accepted = b.set_speed(x, args.cav)
    if x and not accepted:
        out.say(f"The drive did not take {x:g}x, so it will read at its own speed.")
    picture = TransferPicture(b.end) if args.events else None
    began = time.monotonic()

    def show(running, new):
        if not running.steps:
            return
        at = running.steps[-1][0] + running.steps[-1][1]
        recent = running.steps[-20:]
        rate = sum(s[1] for s in recent) / sum(s[2] for s in recent)
        passed = time.monotonic() - began
        left = passed * (b.end - at) / at
        changes = picture.add(new) if picture else {}
        bad = f"  {len(running.bad)} unreadable" if running.bad else ""
        out.progress(at / b.end, f"{_gb(at)}  {rate * mmc.SECTOR / 1e6:.2f} MB/s ({rate / b.kind.sectors_1x:.1f}x)"
                                 f"  CPU {running.cpu[-1] if running.cpu else 0:g}%  {_minutes(left)}{bad}",
                     sector=at, mb_s=round(rate * mmc.SECTOR / 1e6, 2), speed_x=round(rate / b.kind.sectors_1x, 2),
                     cpu_pct=running.cpu[-1] if running.cpu else None, remaining_s=round(left),
                     unreadable=len(running.bad), **changes)

    def slow_down(slowly):
        b.set_speed(args.retry_speed if slowly else x, args.cav)
    digest = hashlib.sha256() if getattr(args, "iso", None) else None
    block = None if not surface else 16 if b.kind.key == "cd" else b.kind.step
    result = bench.transfer(b.reader, b.end, on_batch=show, digest=digest, block=block,
                            set_speed=slow_down if surface and b.session and args.retry_speed else None)
    out.end_progress()
    bench.mark_slow(result)
    stats = bench.transfer_stats(result, b.kind.sectors_1x)
    speed = {"requested_x": x, "mode": "CAV" if args.cav else "CLV", "accepted": bool(accepted),
             "text": _speed_text(x, args.cav, accepted, {"start": stats["start"]["x"], "end": stats["end"]["x"],
                                                         "average": stats["average"]["x"]})}
    return result, stats, speed, digest


def _image_check(path, digest, end, complete):
    if not complete:
        return "not finished"
    want = hashlib.sha256()
    left = end * mmc.SECTOR
    with open(path, "rb") as f:
        while left and (part := f.read(min(1 << 20, left))):
            want.update(part)
            left -= len(part)
    return "the disc matches the image" if want.digest() == digest.digest() and not left else \
        "THE DISC DOES NOT MATCH THE IMAGE"


def cmd_transfer(args, out):
    test = args.cmd
    iso = getattr(args, "iso", None)
    if iso and not os.path.isfile(iso):
        raise DriveError(f"no such image: {iso}")
    with open_bench(args, out) as b:
        if iso:
            b.end = min(b.end, os.path.getsize(iso) // mmc.SECTOR)
        out.say(f"Drive: {b.drive.name}\nDisc:  {b.disc['type']}, {_gb(b.disc['blocks'])}\n"
                f"Reading {_gb(b.end)} with {b.reader.name}")
        out.hint("Ctrl-C stops and saves what there is.")
        record = _record(test, b.drive.name, b.disc, b.end, reader=b.reader.name)
        out.event("start", record=record, columns=COLUMNS, states=STATES, mb_s_1x=b.mb_s_1x)
        result, stats, speed, digest = _run_transfer(b, args, out, test)
        out.saving = True
    if not result.steps:
        raise DriveError(result.stopped or "nothing could be read")
    record.update(transfer=stats, speed=speed, stopped=result.stopped)
    if test == "surface":
        record["verdict"] = bench.surface_verdict(stats)
        out.say(f"{record['verdict']['title']}. {record['verdict']['reason']}")
    if digest:
        record["image"] = os.path.basename(iso)
        record["image_check"] = _image_check(iso, digest, b.end, not result.stopped)
    record["summary"] = bench.transfer_summary(stats)
    out.say(record["summary"])
    if stats["cpu_pct"] is not None:
        out.say(f"CPU load: {stats['cpu_pct']:g}%")
    if digest:
        out.say(f"Image check: {record['image_check']}")
    if result.stopped:
        out.say(f"Partial test: {result.stopped}")
    _finish(out, record, report.save_benchmark(report.base_name(args.out_dir, test), record, result.steps))
    return 2 if stats["regions"]["bad"] or "DOES NOT" in record.get("image_check", "") else 0


def _run_seeks(b, args, out):
    total, sent = args.samples + args.strokes * 2, dict.fromkeys(bench.SEEKS, 0)

    def show(results):
        done = sum(map(len, results.values()))
        name = next((n for n in reversed(list(bench.SEEKS)) if results[n]), "random")
        new = [[round(abs(t - f) / b.end, 4), round(ms, 2), n]
               for n, rows in results.items() for f, t, ms in rows[sent[n]:]]
        sent.update((n, len(rows)) for n, rows in results.items())
        latest = results[name][-1][2] if results[name] else 0
        out.progress(min(1.0, done / total), f"{bench.SEEKS[name]}: {latest:.0f} ms",
                     category=name, seeks=new)
    seeks = bench.seek_test(b.reader, b.end, args.samples, args.strokes, on_batch=show)
    out.end_progress()
    return seeks, bench.seek_stats(seeks)


def _say_seeks(out, stats):
    for name, s in stats.items():
        out.say(f"{bench.SEEKS[name] + ':':24}{s['average_ms']:6g} ms average, {s['median_ms']:g} ms median, "
                f"{s['samples']} seeks")


def cmd_seek(args, out):
    with open_bench(args, out) as b:
        out.event("start", record=_record("seek", b.drive.name, b.disc, b.end), categories=bench.SEEKS)
        seeks, stats = _run_seeks(b, args, out)
        out.saving = True
        record = _record("seek", b.drive.name, b.disc, b.end, reader=b.reader.name, seek=stats)
    if not stats:
        raise DriveError("no seek could be timed")
    _say_seeks(out, stats)
    record["summary"] = ", ".join(f"{bench.SEEKS[n].lower()} {s['average_ms']:g} ms" for n, s in stats.items()) + "."
    record["summary"] = record["summary"][0].upper() + record["summary"][1:]
    _finish(out, record, report.save_benchmark(report.base_name(args.out_dir, "seek"), record, seeks=seeks))
    return 0


def _say_burst(out, r):
    # Nothing about its size if the disc is as quick as the cache, or too small to tell
    size = f", which repeats up to {r['cache_repeats_kb']:,} KB" if r["cache_repeats_kb"] else ""
    out.say(f"Burst: {r['burst_mb_s']:g} MB/s from the drive's cache{size}")


def cmd_burst(args, out):
    with open_bench(args, out) as b:
        result = bench.burst_test(b.reader, b.end, args.block_kb // 2, args.count)
    out.event("burst", result=result)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        _say_burst(out, result)
    return 0


def cmd_spin(args, out):
    with Session(_claim(args, out).selector) as session:
        result = bench.spin_test(session)
    out.event("spin", result=result)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        out.say(f"Spin up and read: {result['spin_up_s']:g} s\nSpin down: {result['spin_down_s']:g} s")
    return 0


def cmd_benchmark(args, out):
    """Everything DiscSpeed's benchmark page shows, in one go."""
    with open_bench(args, out) as b:
        out.say(f"Drive: {b.drive.name}\nDisc:  {b.disc['type']}, {_gb(b.disc['blocks'])}")
        record = _record("benchmark", b.drive.name, b.disc, b.end, reader=b.reader.name)
        out.event("start", record=record, columns=COLUMNS, states=STATES, categories=bench.SEEKS, mb_s_1x=b.mb_s_1x)
        if b.session:
            record["spin"] = bench.spin_test(b.session)
            out.event("spin", result=record["spin"])
            out.say(f"Spin up and read: {record['spin']['spin_up_s']:g} s. "
                    f"Spin down: {record['spin']['spin_down_s']:g} s")
        record["burst"] = bench.burst_test(b.reader, b.end)
        out.event("burst", result=record["burst"])
        _say_burst(out, record["burst"])
        out.event("stage", stage="transfer")
        result, record["transfer"], record["speed"], _digest = _run_transfer(b, args, out, "transfer")
        seeks, record["stopped"] = {}, result.stopped
        if not result.stopped:
            out.event("stage", stage="seek", transfer=record["transfer"])
            seeks, record["seek"] = _run_seeks(b, args, out)
        out.saving = True
        _say_seeks(out, record.get("seek", {}))
    t, random_seek = record["transfer"], record.get("seek", {}).get("random")
    record["summary"] = (f"Average {t['average']['mb_s']:g} MB/s ({t['average']['x']:g}x), "
                         + (f"{random_seek['average_ms']:g} ms random seek, " if random_seek else "")
                         + f"{record['burst']['burst_mb_s']:g} MB/s burst.")
    if result.stopped:
        out.say(f"Partial test: {result.stopped}")
    out.say(record["summary"])
    _finish(out, record, report.save_benchmark(report.base_name(args.out_dir, "benchmark"), record,
                                               result.steps, seeks))
    return 0


# --------------------------------------------------------------------------
# saved results

def cmd_compare(args, out):
    if not 2 <= len(args.scans) <= 4:
        raise DriveError("compare takes two to four scans")
    loaded = []
    for path in args.scans:
        record, data = report.load(path)
        if record["test"] != "quality":
            raise DriveError(f"{path} is not a quality scan")
        name = os.path.splitext(os.path.basename(path))[0]
        code = record["disc"].get("manufacturer_code")
        loaded.append((f"{code}, {record['date'][:10]}" if code else name, record, data))
    if len({name for name, _r, _s in loaded}) < len(loaded):    # same disc, same day: number them
        loaded = [(f"{i}. {name}", r, s) for i, (name, r, s) in enumerate(loaded, 1)]
    page = report.compare_page(loaded)
    path = args.out or report.base_name(args.out_dir, "compare") + ".html"
    with open(path, "w", encoding="utf-8") as f:
        f.write(page)
    out.event("done", paths={"html": os.path.abspath(path)})
    for name, record, _scan in loaded:
        s = record["stats"]
        out.say(f"{name:32} {record['grade']['grade']:11} {s['first']['name']} worst {s['first']['max']:,}, "
                f"{s['second']['name']} worst {s['second']['max']:,}")
    out.hint(f"Report: {path}")
    return 0


def cmd_show(args, out):
    """Load a saved result. Prints a summary, or everything a chart needs."""
    record, data = report.load(args.result)
    if record["test"] == "check":
        out.event("start", record=record)
        for name, works, detail in record["rows"]:
            out.event("check", row=[name, works, detail])
            out.hint(f"{VERDICTS[works]:4} {name:18} {detail}")
        out.hint(record["summary"])
    elif record["test"] == "quality":
        kind = data.kind
        picture = ScanPicture(kind, record["end"], info.layer_break(record["disc"]))
        changes = picture.add(data.samples, data.unreadable)
        out.event("start", record=record, columns=COLUMNS, rings=RINGS, classes=CLASSES,
                  **_measures(kind))
        out.event("progress", share=1, **changes)
        if data.jitter:
            out.event("progress", share=1, **jitter_lines(data.jitter, record["end"]), spread=_spread(data.jitter))
        out.hint(f"{record['date']}  {record['drive']}\n{record['grade']['grade']}. {record['grade']['reason']}")
    else:
        steps, seeks = data
        one_x = scan.KINDS[record["disc"].get("kind") or "dvd"].sectors_1x
        out.event("start", record=record, columns=COLUMNS, states=STATES, categories=bench.SEEKS,
                  mb_s_1x=round(one_x * mmc.SECTOR / 1e6, 4))
        if steps:
            out.event("progress", share=1, **TransferPicture(record["end"]).add(steps))
        if seeks:
            out.event("progress", share=1, seeks=[[round(abs(b - a) / record["end"], 4), ms, n]
                                                  for n, rows in seeks.items() for a, b, ms in rows])
        out.hint(f"{record['date']}  {record['drive']}\n{record['summary']}")
    base = os.path.splitext(args.result)[0]
    paths = {k: f"{base}.{k}" for k in ("html", "csv", "json") if os.path.exists(f"{base}.{k}")}
    out.event("done", record=record, paths={k: os.path.abspath(p) for k, p in paths.items()})
    return 0


def cmd_report(args, out):
    """Rebuild the HTML page of a saved result."""
    record, data = report.load(args.result)
    page = report.check_page(record) if record["test"] == "check" else \
        report.quality_page(record, data) if record["test"] == "quality" else report.benchmark_page(record, *data)
    path = args.out or os.path.splitext(args.result)[0] + ".html"
    with open(path, "w", encoding="utf-8") as f:
        f.write(page)
    out.say(path)
    return 0


# --------------------------------------------------------------------------
# writing

def _confirm(args, what):
    if not args.yes:
        raise DriveError(f"this {what}. Add --yes if that is what you want")


def cmd_erase(args, out):
    _confirm(args, "destroys everything on the disc")
    burn.erase(args.device, args.type, args.unmount, out.say, args.cdrecord_dev, args.force)
    return 0


def cmd_burn(args, out):
    _confirm(args, "writes to the disc")
    if not os.path.isfile(args.iso):
        raise DriveError(f"no such image: {args.iso}")
    burn.burn(args.device, args.iso, args.speed, out.say, args.unmount, args.cdrecord_dev,
              args.dvd_compat_growisofs)
    return 0


def cmd_writetest(args, out):
    speeds = [int(s) for s in args.speeds.split(",")] if args.speeds else None

    def each(r):
        out.event("write_speed", result=r)
        out.say(f"  {r['sustained_x']:g}x sustained" + (f", drive buffer never below {r['lowest_buffer_pct']}%"
                                                        if r["lowest_buffer_pct"] is not None else "")
                if r["ok"] and r["sustained_x"] else f"  failed: {r.get('problem', 'no speed reported')}")
    result = burn.write_test(args.device, out.say, speeds, args.mb, args.unmount, args.cdrecord_dev, each)
    out.event("done", result=result)
    out.say(f"Fastest speed that was sustained: {result['recommended_x']}x" if result["recommended_x"]
            else "No speed was sustained.")
    out.say("This only shows that the computer and drive keep up. Burn a disc and scan it to judge quality.")
    return 0


# --------------------------------------------------------------------------

def build_parser():
    p = argparse.ArgumentParser(prog="pitglyph", description="Optical drive and disc diagnostics for macOS")
    p.add_argument("--version", action="version", version=f"pitglyph {VERSION}")
    p.add_argument("--debug", action="store_true", help=argparse.SUPPRESS)
    sub = p.add_subparsers(dest="cmd", required=True, metavar="command")

    def command(name, fn, text, device=True, saves=False):
        c = sub.add_parser(name, help=text, description=text)
        c.set_defaults(fn=fn)
        c.add_argument("--events", action="store_true", help="print JSON events, one per line")
        if device:
            c.add_argument("device", nargs="?", help="disk5, or leave out if one drive is connected")
            c.add_argument("--unmount", action="store_true", help="unmount the disc first if it is mounted")
        if saves:
            c.add_argument("--out-dir", default=".", help="where to save results (default: here)")
        return c

    def timed(c, whole=True):
        c.add_argument("--via", choices=("auto", "scsi", "raw"), default="auto",
                       help="how to read: SCSI commands, or /dev/rdisk (no speed control)")
        if whole:
            c.add_argument("--speed", type=float, default=0, help="read speed in x (default: full speed)")
            c.add_argument("--cav", action="store_true", help="constant rotation instead of constant speed")
            c.add_argument("--mb", type=int, default=0, help="stop after this many MB")

    c = command("list", cmd_list, "list optical drives and the discs in them", device=False)
    c.add_argument("--json", action="store_true")
    c = command("info", cmd_info, "drive and disc details")
    c.add_argument("--json", action="store_true")
    c.add_argument("--timing", action="store_true", help="also time spin-up and spin-down")

    c = command("check", cmd_check, "try everything briefly, to see what works with a drive", saves=True)
    c.add_argument("--untested", action="store_true",
                   help="also try a jitter command nobody has confirmed. If the drive hangs, unplug it")

    c = command("quality", cmd_quality, "error counts across the disc, with a grade", saves=True)
    c.add_argument("--probe-only", action="store_true", help="only check whether the drive can do this")
    c.add_argument("--speed", type=float, default=0, help="scan speed in x (default: 4 for DVD and BD, 24 for CD)")
    c.add_argument("--cav", action="store_true", help="constant rotation instead of constant speed")
    c.add_argument("--mb", type=int, default=0, help="stop after this many MB")

    c = command("benchmark", cmd_benchmark, "spin-up, burst, seek and transfer rate in one go", saves=True)
    timed(c)
    c.add_argument("--samples", type=int, default=1000, help="random seeks (default 1000)")
    c.add_argument("--strokes", type=int, default=200, help="one-third and full seeks (default 200 each)")
    timed(command("transfer", cmd_transfer, "transfer rate from the start of the disc to the end", saves=True))
    c = command("surface", cmd_transfer, "find slow and unreadable areas", saves=True)
    timed(c)
    c.add_argument("--iso", help="check the disc against this image")
    c.add_argument("--retry-speed", type=float, default=2, help="speed for retrying bad areas, 0 for no change")
    c = command("seek", cmd_seek, "seek times", saves=True)
    timed(c, whole=False)
    c.add_argument("--samples", type=int, default=1000, help="random seeks (default 1000)")
    c.add_argument("--strokes", type=int, default=200, help="one-third and full seeks (default 200 each)")
    c = command("burst", cmd_burst, "transfer rate from the drive's cache")
    timed(c, whole=False)
    c.add_argument("--block-kb", type=int, default=64, choices=(16, 32, 64))
    c.add_argument("--count", type=int, default=200, help="how many times to read it (default 200)")
    c.add_argument("--json", action="store_true")
    c = command("spin", cmd_spin, "spin-up and spin-down time")
    c.add_argument("--json", action="store_true")

    c = command("compare", cmd_compare, "overlay two to four saved quality scans", device=False, saves=True)
    c.add_argument("scans", nargs="+", help="saved .json, .csv or .html files")
    c.add_argument("--out", help="where to write the page")
    c = command("show", cmd_show, "summarise a saved result", device=False)
    c.add_argument("result")
    c = command("report", cmd_report, "rebuild the page of a saved result", device=False)
    c.add_argument("result")
    c.add_argument("--out")

    c = command("erase", cmd_erase, "erase a rewritable disc (needs cdrecord)")
    c.add_argument("--type", choices=sorted(burn.ERASE_TYPES), default="quick")
    c.add_argument("--force", action="store_true", help="erase even if the disc looks blank or damaged")
    c.add_argument("--cdrecord-dev", help="cdrecord's own name for the drive")
    c.add_argument("--yes", action="store_true", help="required: this destroys the contents")
    c = command("burn", cmd_burn, "burn an image (needs cdrecord or growisofs)")
    c.add_argument("iso")
    c.add_argument("--speed", type=int, default=0, help="burn speed in x (default: the drive's choice)")
    c.add_argument("--cdrecord-dev", help="cdrecord's own name for the drive")
    c.add_argument("--dvd-compat-growisofs", action="store_true", help="use growisofs instead")
    c.add_argument("--yes", action="store_true", help="required: this writes to the disc")
    c = command("writetest", cmd_writetest, "simulate writing at each speed (needs cdrecord and a blank disc)")
    c.add_argument("--speeds", help="for example 2,4,8 (default: every speed the drive offers)")
    c.add_argument("--mb", type=int, default=64, help="size of each simulated write (default 64)")
    c.add_argument("--cdrecord-dev", help="cdrecord's own name for the drive")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    out = Output(args.events)
    signal.signal(signal.SIGTERM, out.interrupt)
    if args.events or signal.getsignal(signal.SIGINT) != signal.SIG_IGN:
        signal.signal(signal.SIGINT, out.interrupt)
    try:
        return args.fn(args, out)
    except DriveError as e:
        out.end_progress()
        out.event("error", message=str(e))
        if not args.events:
            print(f"error: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        out.end_progress()
        out.event("error", message="stopped")
        return 130
