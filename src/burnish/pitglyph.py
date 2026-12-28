# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""PitGlyph: the commands that look at a drive or test a disc. They only read."""

import contextlib
import json
import os
import time

from . import (
    auto,
    bench,
    blank,
    check,
    crowd,
    drivers,
    files,
    forge,
    info,
    mmc,
    pages,
    report,
    scan,
    signs,
    slower,
    strategies,
    switches,
    versus,
    warmth,
    writer,
)
from .drive import DriveError, Session, disc_sectors, list_drives, mount_points, open_drive, pick_drive
from .output import disc_line, finish, gb, minutes, new_record, readable_disc, sentence, take
from .picture import (
    CLASSES,
    COLUMNS,
    RINGS,
    STATES,
    BlankPicture,
    BurnPicture,
    ScanPicture,
    TransferPicture,
    jitter_lines,
    jitter_spread,
)


def _speed_text(requested, cav, accepted, measured=None):
    """How fast a disc was to be read, and how fast it was."""
    if not requested:
        text = "the drive's own choice"
    elif accepted:
        text = f"{requested:g}x asked for" + (" at a steady rate of turning" if cav else "")
    else:
        text = f"the drive's own choice (it refused {requested:g}x)"
    if measured:
        start, end, average = (measured[k] for k in ("start", "end", "average"))
        text += f", measured {start:g}x to {end:g}x"
        if accepted and requested and not 0.6 * requested <= average <= 1.25 * requested:
            text += ". The drive did not keep to the speed asked for"
        elif start and not cav and end > 1.5 * start:
            text += (". The drive turns at a steady rate while it reads, so it is slower near the middle and faster at "
                     "the edge")
    return text


def _measures(kind):
    """What a scan counts, for whoever draws it."""
    return {"first": {"name": kind.first, "unit": kind.first_unit, "limit": kind.first_limit, "uses": kind.first_uses},
            "second": {"name": kind.second, "unit": kind.second_unit, "limit": kind.second_limit}}


# --------------------------------------------------------------------------
# looking

def cmd_list(args, out):
    drives = []
    for d in list_drives():
        points = mount_points(d.bsd) if d.bsd else []
        drives.append({**d._asdict(), "name": d.name, "mounted_at": points[0] if points else None,
                       "makes_strategies": strategies.may_have_them(d.vendor, d.product)})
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
    drive = pick_drive(args.device)
    out.names = signs.names(drive.name)
    if args.shared:
        with Session(drive.selector, shared=True) as session:
            details, theirs = info.gather(session), switches.Switches(session)
    else:
        try:
            session = open_drive(drive, args.unmount, out.say)
        except DriveError as e:
            details = None if args.events else info.last_resort(drive, str(e))
            if not details:
                raise
            print(json.dumps(details, indent=2) if args.json else
                  f"The drive could not be opened directly: {e}\n"
                  f"These details come from {details['source']} instead.\n\n{details['text']}")
            return 0
        with session:
            details, theirs = info.gather(session), switches.Switches(session)
            if args.timing and details["disc"]:
                details["spindle"] = bench.spin_test(session)
    disc, details["switches"] = details["disc"], theirs.describe(signs.known(drive.name))
    if disc:
        slower.add(drive.name, disc)
    known = crowd.best_known(drive.name, disc) if disc else None
    if args.events:
        out.say(", ".join(filter(None, (disc["type"], disc["manufacturer_code"], gb(disc.get("blocks") or 0))))
                if disc else details["state"].capitalize())
        out.event("info", info=details, panel=info.panel(details), target=writer.target(disc) if disc else None,
                  test_burn={**forge.outlook(disc), "try_minutes": auto.minutes_to_try(disc, theirs.available)}
                  if disc else None, known=known, warm_up=crowd.warm_up(drive.name),
                  ways=crowd.ways(drive.name, disc) if disc else [],
                  warmth=warmth.outlook(disc) if disc else None,
                  slower=slower.outlook(drive.name, disc) if disc else None,
                  auto=auto.outlook(drive.name, disc, theirs.available) if disc else None)
    else:
        print(json.dumps(details, indent=2) if args.json else info.as_text(details))
        if known and not args.json:
            print("\n" + (crowd.in_words(known) if known["from"] == "others" else
                         f"Your own discs of this kind: {known['verdict']['title']}. {known['verdict']['reason']}"))
    return 0


# --------------------------------------------------------------------------
# everything, briefly

VERDICTS = {True: "yes", False: "no", None: "-"}


def cmd_check(args, out):
    """Find out what works with a drive. The result can be sent to someone else."""
    drive, session = take(args, out)
    with session:
        out.say(f"Drive: {drive.name}\nThis takes one to two minutes. The disc is only read.")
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
    record = {**new_record("check", drive.name, disc, checked.blocks), **result}
    out.say(record["summary"])
    if result["stopped"]:
        out.say(f"Partial check: {result['stopped']}")
    finish(out, record, report.save_check(report.base_name(args.out_dir, "check"), record))
    return 0


# --------------------------------------------------------------------------
# quality

def cmd_quality(args, out):
    drive = pick_drive(args.device)
    label = next((os.path.basename(p) for p in mount_points(drive.bsd)), None) if drive.bsd else None
    with open_drive(drive, args.unmount, out.say) as session:
        out.event("opening", drive=drive.name)
        details = info.gather(session)
        disc = details["disc"]
        if disc and disc.get("disc_status") == "blank":
            return _check_blank(args, out, drive, session, disc)
        return run_quality(args, out, drive, session, readable_disc(details), label=label)


def _next_to(out, record, found, path, other=None):
    """Say how a scan compares with another one of this kind of disc, if there is one."""
    beside = versus.beside(record, found, path, other)
    if beside:
        out.event("versus", **beside)
        with_it = beside["with"]
        out.say(f"Next to the scan of {with_it['day']}" + (f" ({with_it['how']})" if with_it["how"] else "")
                + f": {versus.in_words(beside)}")
    return beside


def run_quality(args, out, drive, session, disc, after=None, label=None, burned=None):
    """A quality scan on a drive that is open. `after` takes the record once it is saved,
    if this is part of something bigger. `label` is what the disc is called, and `burned` is what
    versus.said() says about its burn, if that has only just been done."""
    kind = scan.KINDS.get(disc["kind"])
    if not kind:
        raise DriveError(f"quality scans do not cover {disc['type']}")
    out.say(f"Drive: {drive.name}\nDisc:  {disc_line(disc)}, {gb(disc['blocks'])}")
    try:
        driver, reading = drivers.find_driver(session, kind, drive.vendor, disc["blocks"])
    except drivers.NotSupported as e:
        message = ("This drive does not report error counts, so Burnish cannot grade a disc in it. "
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
                         "replies use a format Burnish does not know")

    blocks = disc["blocks"]
    end = min(blocks, args.mb * 512) if args.mb else blocks
    quick = args.quick and scan.worth_sampling(kind, end)
    x = args.speed or kind.speed
    accepted = driver.set_speed(session, x, args.cav)
    if not accepted:
        out.say(f"The drive refused {x:g}x, so it will read at its own speed.")
    if args.quick and not quick:
        out.say("There is so little on this disc that all of it is scanned.")
    out.say(f"Looking at {scan.PLACES} places on {gb(end)}" if quick else f"Scanning {gb(end)}")
    out.hint("Ctrl-C stops and saves what there is.")
    record = new_record("quality", drive.name, disc, end, driver=driver.name)
    if label:
        record["label"] = label
    if quick:
        record["sampled"] = {"places": scan.PLACES}
    out.event("start", record=record, columns=COLUMNS, rings=RINGS, classes=CLASSES,
              speed_accepted=accepted, requested_x=x, **_measures(kind))
    picture = ScanPicture(kind, end, info.layer_break(disc), quick) if args.events else None
    curve = scan.Curve(kind, end)

    def show(running, new):
        if not running.samples:
            return
        scores = curve.add(new)
        at, seconds = running.samples[-1][0], running.samples[-1][3]
        back = running.samples[-min(len(running.samples), 200)]
        pace = (at - back[0]) / (seconds - back[3]) if seconds > back[3] else 0
        share = min(1.0, (at + kind.step) / end)
        left = (end - at) / pace if pace else None
        changes = picture.add(new, running.unreadable) if picture else {}
        x_now = None if quick else round(pace / kind.sectors_1x, 2)     # in a quick scan it says how fast it gets on
        out.progress(share, f"{gb(at)}  {'' if quick else f'{pace / kind.sectors_1x:.1f}x'}  "
                            f"{minutes(left) if left is not None else ''}",
                     sector=at, speed_x=x_now, remaining_s=round(left) if left is not None else None, curve=scores,
                     **changes)
    result = (scan.run_quick if quick else scan.run_scan)(session, driver, end, on_batch=show)
    if driver.jitter_sectors and not result.stopped:
        _measure_jitter(session, driver, end, result, out)
    if not result.stopped and len(result.samples) > 1:
        with contextlib.suppress(DriveError):
            driver.stop(session)
        session.before_closing = None
        session.set_read_speed(0xFFFF, blocks - 1)
        _name_files(out, bench.ScsiReader(session), record, blocks, scan.bad_spots(result))
    out.saving = True
    out.end_progress()
    if len(result.samples) < 2:
        raise DriveError(result.stopped or "the drive returned no readings")
    report.judge(record, result, speed={"requested_x": x, "mode": "CAV" if args.cav else "CLV", "accepted": accepted})
    record.update(score=scan.score_of(result), curve=curve.scores())
    stats, grade = record["stats"], record["grade"]
    if not result.stopped:
        record["advice"] = auto.advice(stats, record["score"])
    record["speed"]["text"] = _speed_text(x, args.cav, accepted, stats["speed_x"])
    made = None if burned else versus.burn_of(record, None, versus.burns(args.out_dir))
    if burned or made:
        record["burned"] = burned or versus.said(made)
    paths = report.save_scan(report.base_name(args.out_dir, "quality"), record, result)
    if result.stopped:
        out.say(f"Partial scan: {result.stopped}")
    if result.skipped > 1:
        out.say(f"The drive gave no usable count in {result.skipped:,} places. They may be bad ones.")
    for part in ("first", "second"):
        s = stats[part]
        out.say(f"{s['name']}: " + (f"total {s['total']:,}, " if s["total"] is not None else "")
                + f"average {s['average']:g}, worst {s['max']:,} {s['unit']} (limit {s['limit']:g})")
    if result.jitter:
        jitter = record["jitter"]["jitter"]
        out.say(f"Jitter: average {jitter['average']:g}%, worst {jitter['max']:g}%. "
                f"Beta: average {record['jitter']['beta']['average']:g}%")
    out.say(f"Speed: {record['speed']['text']}")
    _say_files(out, record)
    out.say(f"Grade: {grade['grade']}. {grade['reason']}"
            + (f" Covers {grade['covers']}." if grade.get("covers") else ""))
    if made:
        out.say(f"Burned on {versus.day(made['date'])}: {made['how']}.")
        if versus.teach(args.out_dir, made, record, result, paths):
            out.say("Auto goes by this scan from now on, too.")
    if after:
        after(record, paths)
    if not result.stopped:
        with contextlib.suppress(DriveError):
            _next_to(out, record, result, paths["json"])
    finish(out, record, paths)
    return 0


def _name_files(out, reader, record, blocks, spots):
    """Find out which files the bad spots are in. The drive has to read the folders of the
    disc for that, so it is only done if there are any."""
    if not spots:
        return
    out.end_progress()
    out.event("stage", stage="files")
    out.say("Finding the files on the bad spots")
    try:
        start = 0
        if reader.session:
            r = reader.session.execute(mmc.read_last_session(), alloc=12)
            start = mmc.parse_last_session(r.data) if r.ok and len(r.data) >= 12 else 0
        tree = files.read_tree(reader, blocks, start)
        if tree:
            record["files"] = files.affected(tree, spots)
        else:
            out.say("There is no file system on this disc that Burnish can read.")
    except DriveError as e:
        out.say(f"The files could not be listed: {e}")
    except KeyboardInterrupt:
        pass


def _say_files(out, record):
    """The log can end up in a report to someone else, so it never names a file."""
    found = record.get("files")
    if not found:
        return
    out.say("Files: " + files.summary(found))
    for f in found["affected"][:20]:
        out.hint(f"  {f['problem']:16} {f['path']}")
    if found["affected_count"] > 20:
        out.hint(f"  and {found['affected_count'] - 20:,} more, all listed on the page")


# --------------------------------------------------------------------------
# blank discs

def _check_blank(args, out, drive, session, disc):
    """What a quality scan does with a blank disc."""
    speeds = [x for x, _kbps in writer.offered_speeds(disc)]
    offered = ", ".join(f"{x:g}x" for x in speeds)
    out.say(f"Drive: {drive.name}\nDisc:  {disc_line(disc)}, blank" + (f", burns at {offered}" if speeds else ""))
    out.hint("Ctrl-C stops and saves what there is.")
    end = disc.get("room") or 0
    record = new_record("blank", drive.name, disc, end, write_speeds_x=speeds)
    out.event("start", record=record, columns=COLUMNS)
    picture = BlankPicture(end) if args.events else None

    def show(running, new):
        if not running.samples:
            return
        at, seconds = running.samples[-1][0], running.samples[-1][3]
        left = seconds * (end - at) / at if at else None
        out.progress(min(1.0, at / end), f"{gb(at)}  {minutes(left) if left is not None else ''}", sector=at,
                     remaining_s=round(left) if left is not None else None, **(picture.add(new) if picture else {}))
    try:
        result, x = blank.check(session, drive.vendor, disc, show)
    except drivers.NotSupported as e:
        message = ("This disc is blank, so it has no errors to count yet. This drive does not say how well its laser "
                   "stays on a blank disc either.")
        out.event("unsupported", message=message, detail=str(e))
        out.hint(f"{message}\n({e})")
        return 2
    out.saving = True
    out.end_progress()
    if len(result.samples) < 2:
        raise DriveError(result.stopped or "the drive returned no readings")
    record.update(driver=result.name, stopped=result.stopped, blank=blank.statistics_of(result.samples, end),
                  answers=result.answers, speed={"requested_x": x, "text": f"{x:g}x"})
    record["summary"] = blank.summary_of(record["blank"])
    if result.stopped:
        out.say(f"Partial check: {result.stopped}")
    out.say(record["summary"])
    finish(out, record, report.save_blank(report.base_name(args.out_dir, "blank"), record, result.samples))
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
    drive = pick_drive(args.device)
    megabytes = getattr(args, "mb", 0)
    if args.via != "raw":
        try:
            session = open_drive(drive, args.unmount, out.say)
        except DriveError as e:
            if args.via == "scsi" or not drive.bsd:
                raise
            out.say(f"Reading through /dev/rdisk instead, without speed control. The drive could "
                    f"not be opened directly: {e}")
        else:
            try:
                disc = readable_disc(info.gather(session))
            except BaseException:
                session.close()
                raise
            return Bench(drive, disc, bench.ScsiReader(session), session, megabytes)
    if not drive.bsd:
        raise DriveError("there is no disc in the drive")
    disc = {"type": drive.disc_type or "disc", "manufacturer_code": None, "blocks": disc_sectors(drive.bsd),
            "kind": {"CD": "cd", "BD": "bd"}.get(drive.disc_type[:2], "dvd")}
    return Bench(drive, disc, bench.RawReader(drive.bsd), None, megabytes)


CAREFUL = {"surface", "verify", "copy"}       # these find out exactly which sectors are bad, and try them again


def _block(kind, test):
    """How finely a test tells good sectors from bad ones."""
    return kind.step if kind.key != "cd" else 1 if test == "copy" else 16


def _run_transfer(b, args, out, test, sink=None, expect=None):
    """The sequential read behind all of the tests that read a disc from start to end."""
    x, careful = args.speed or 0, test in CAREFUL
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
        bad += "  not the same" if running.different else ""
        out.progress(at / b.end, f"{gb(at)}  {rate * mmc.SECTOR / 1e6:.2f} MB/s ({rate / b.kind.sectors_1x:.1f}x)"
                                 f"  CPU {running.cpu[-1] if running.cpu else 0:g}%  {minutes(left)}{bad}",
                     sector=at, mb_s=round(rate * mmc.SECTOR / 1e6, 2), speed_x=round(rate / b.kind.sectors_1x, 2),
                     cpu_pct=running.cpu[-1] if running.cpu else None, remaining_s=round(left),
                     unreadable=len(running.bad), **changes)

    def slow_down(slowly):
        b.set_speed(args.retry_speed if slowly else x, args.cav)
    result = bench.transfer(b.reader, b.end, on_batch=show, block=_block(b.kind, test) if careful else None,
                            set_speed=slow_down if careful and b.session and args.retry_speed else None,
                            sink=sink, expect=expect)
    out.end_progress()
    bench.mark_slow(result)
    if args.events and result.steps:        # which places were slow can only be told at the end
        at = result.steps[-1][0] + result.steps[-1][1]
        out.event("progress", share=round(at / b.end, 4), **TransferPicture(b.end).add(result.steps))
    stats = bench.transfer_stats(result, b.kind.sectors_1x)
    speed = {"requested_x": x, "mode": "CAV" if args.cav else "CLV", "accepted": bool(accepted),
             "text": _speed_text(x, args.cav, accepted, {"start": stats["start"]["x"], "end": stats["end"]["x"],
                                                         "average": stats["average"]["x"]})}
    return result, stats, speed


def cmd_transfer(args, out):
    with open_bench(args, out) as b:
        return read_through(args, out, b, args.cmd)


def read_through(args, out, b, test, after=None, what=None, image=None):
    """Read a disc that is open from start to end, and save how that went. `what` is what
    should be on it, to compare it with. `image` is where to write it. `after` is as in
    run_quality()."""
    out.say(f"Drive: {b.drive.name}\nDisc:  {b.disc['type']}, {gb(b.disc['blocks'])}\n"
            f"Reading {gb(b.end)} with {b.reader.name}")
    out.hint("Ctrl-C stops, and then no image is left behind." if image else "Ctrl-C stops and saves what there is.")
    record, block = new_record(test, b.drive.name, b.disc, b.end, reader=b.reader.name), _block(b.kind, test)
    if what:
        record["image"] = {k: what.about[k] for k in ("name", "size", "label")}
    out.event("start", record=record, columns=COLUMNS, states=STATES, mb_s_1x=b.mb_s_1x)
    result, stats, speed = _run_transfer(b, args, out, test, image and image.write, what and what.source)
    if test in CAREFUL and not result.stopped:
        _name_files(out, b.reader, record, b.disc["blocks"], bench.bad_spots(result, block))
    out.saving = True
    if not result.steps or (image and result.stopped):
        raise DriveError((result.stopped or "nothing could be read") + (". No image was made" if image else ""))
    paths = {}
    if image:
        record["image"] = image.finish()
        paths["image"] = image.path
    record.update(transfer=stats, speed=speed, stopped=result.stopped, summary=bench.transfer_summary(stats))
    if test == "surface":
        record["verdict"] = bench.surface_verdict(stats)
    elif test == "copy":
        record["verdict"] = bench.copy_verdict(stats, block)
    elif test == "verify":
        record["verdict"] = bench.verify_verdict(stats, block, b.disc["blocks"] < what.sectors, result.stopped)
    if test in CAREFUL:
        out.say(f"{record['verdict']['title']}. {record['verdict']['reason']}")
    out.say(record["summary"])
    if stats["cpu_pct"] is not None:
        out.say(f"CPU load: {stats['cpu_pct']:g}%")
    if image:
        out.hint(f"Image: {image.path}\nSHA-256: {record['image']['sha256']}")
    _say_files(out, record)
    if result.stopped:
        out.say(f"Partial test: {result.stopped}")
    paths.update(report.save_benchmark(report.base_name(args.out_dir, test), record, result.steps))
    if after:
        after(record, paths)
    finish(out, record, paths)
    return 2 if stats["regions"]["bad"] or stats["regions"]["different"] else 0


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
        out.event("start", record=new_record("seek", b.drive.name, b.disc, b.end), categories=bench.SEEKS)
        seeks, stats = _run_seeks(b, args, out)
        out.saving = True
        record = new_record("seek", b.drive.name, b.disc, b.end, reader=b.reader.name, seek=stats)
    if not stats:
        raise DriveError("no seek could be timed")
    _say_seeks(out, stats)
    times = [f"{bench.SEEKS[n].lower()} {s['average_ms']:g} ms" for n, s in stats.items()]
    record["summary"] = sentence(", ".join(times))
    finish(out, record, report.save_benchmark(report.base_name(args.out_dir, "seek"), record, seeks=seeks))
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
    with take(args, out)[1] as session:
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
        out.say(f"Drive: {b.drive.name}\nDisc:  {b.disc['type']}, {gb(b.disc['blocks'])}")
        record = new_record("benchmark", b.drive.name, b.disc, b.end, reader=b.reader.name)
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
        result, record["transfer"], record["speed"] = _run_transfer(b, args, out, "transfer")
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
    finish(out, record, report.save_benchmark(report.base_name(args.out_dir, "benchmark"), record,
                                               result.steps, seeks))
    return 0


# --------------------------------------------------------------------------
# saved results

def _open_result(path, out):
    """Load a saved result, and put its figures right if an older version worked them out."""
    record, data = report.load(path)
    if record["test"] == "quality" and report.correct(path, record, data):
        out.say(f"This scan was made with version {record['version']}. Its figures have been worked out again, "
                "because that version could get them too low.")
    return record, data


def cmd_compare(args, out):
    """Up to four scans next to each other. With one or two it also says whether the last one is any better."""
    if len(args.scans) > 4:
        raise DriveError("compare takes up to four scans")
    beside = None
    if len(args.scans) < 3:
        record, data = _open_result(args.scans[-1], out)
        if record["test"] != "quality":
            raise DriveError(f"{args.scans[-1]} is not a quality scan")
        beside = _next_to(out, record, data, args.scans[-1], args.scans[0] if len(args.scans) == 2 else None)
        if not beside and len(args.scans) == 1:
            raise DriveError("there is no other scan of that kind of disc yet to compare it with")
        if args.no_page:
            out.event("done")
            return 0
        if len(args.scans) == 1:
            args.scans.insert(0, beside["with"]["file"])
    loaded = []
    for path in args.scans:
        record, data = _open_result(path, out)
        if record["test"] != "quality":
            raise DriveError(f"{path} is not a quality scan")
        name = os.path.splitext(os.path.basename(path))[0]
        code = record["disc"].get("manufacturer_code")
        loaded.append((f"{code}, {record['date'][:10]}" if code else name, record, data))
    if len({name for name, _r, _s in loaded}) < len(loaded):    # same disc, same day: number them
        loaded = [(f"{i}. {name}", r, s) for i, (name, r, s) in enumerate(loaded, 1)]
    page = pages.compare_page(loaded, versus.in_words(beside) if beside else "")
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
    record, data = _open_result(args.result, out)
    test, end = record["test"], record["end"]
    kind = scan.KINDS.get(record["disc"].get("kind") or "dvd")
    if test == "quality" and not record.get("burned"):          # from before 0.14.0
        made = versus.burn_of(record, args.result, versus.burns(os.path.dirname(os.path.abspath(args.result))))
        record.update({"burned": versus.said(made)} if made else {})
    if test == "check":
        out.event("start", record=record)
        for name, works, detail in record["rows"]:
            out.event("check", row=[name, works, detail])
            out.hint(f"{VERDICTS[works]:4} {name:18} {detail}")
        out.hint(record["summary"])
    elif test == "quality":
        picture = ScanPicture(kind, end, info.layer_break(record["disc"]), bool(data.places))
        out.event("start", record=record, columns=COLUMNS, rings=RINGS, classes=CLASSES, **_measures(kind))
        out.event("progress", share=1, **picture.add(data.samples, data.unreadable))
        if data.jitter:
            out.event("progress", share=1, **jitter_lines(data.jitter, end), spread=_spread(data.jitter))
        out.hint(f"{record['date']}  {record['drive']}\n{record['grade']['grade']}. {record['grade']['reason']}")
    elif test == "burn":
        out.event("start", record=record, columns=COLUMNS, requested_x=record["speed"]["requested_x"],
                  mb_s_1x=round(writer.one_x(kind.key) / 1000, 4))
        out.event("progress", share=1, **BurnPicture(end).add(data))
    elif test == "blank":
        out.event("start", record=record, columns=COLUMNS)
        out.event("progress", share=1, **BlankPicture(end).add(data))
    elif test == "tune":
        out.event("start", record=record, columns=COLUMNS,
                  plan=forge.layout(((s["start"], s["sectors"], s["way"]) for s in record["stripes"]), end))
    elif test == "settings":
        out.event("start", record=record)
        for n, made in enumerate(record["tries"]):
            out.event("try", n=n, count=len(record["tries"]), made=made)
    elif test == "warmth":
        out.event("start", record=record, columns=COLUMNS)
        for n, burned in enumerate(record["burns"]):
            out.event("burned", n=n, result=burned)
    else:
        steps, seeks = data
        out.event("start", record=record, columns=COLUMNS, states=STATES, categories=bench.SEEKS,
                  mb_s_1x=round(kind.sectors_1x * mmc.SECTOR / 1e6, 4))
        if steps:
            out.event("progress", share=1, **TransferPicture(end).add(steps))
        if seeks:
            out.event("progress", share=1, seeks=[[round(abs(b - a) / end, 4), ms, n]
                                                  for n, rows in seeks.items() for a, b, ms in rows])
    if test in ("tune", "warmth", "settings"):
        out.hint(f"{record['date']}  {record['drive']}\n{record['verdict']['title']}. {record['verdict']['reason']}")
    elif test not in ("check", "quality"):
        out.hint(f"{record['date']}  {record['drive']}\n{record['summary']}")
    base = os.path.splitext(args.result)[0]
    paths = {k: f"{base}.{k}" for k in ("html", "csv", "json") if os.path.exists(f"{base}.{k}")}
    if test == "quality" and not data.stopped and "json" in paths:
        with contextlib.suppress(DriveError):
            _next_to(out, record, data, paths["json"])
    out.event("done", record=record, paths={k: os.path.abspath(p) for k, p in paths.items()})
    return 0


def cmd_report(args, out):
    """Rebuild the HTML page of a saved result."""
    record, data = _open_result(args.result, out)
    draw = {"check": lambda: pages.check_page(record), "tune": lambda: pages.tune_page(record),
            "warmth": lambda: pages.warmth_page(record), "settings": lambda: pages.signs_page(record),
            "quality": lambda: pages.quality_page(record, data),
            "burn": lambda: pages.burn_page(record, data), "blank": lambda: pages.blank_page(record, data)}
    page = draw.get(record["test"], lambda: pages.benchmark_page(record, *data))()
    path = args.out or os.path.splitext(args.result)[0] + ".html"
    with open(path, "w", encoding="utf-8") as f:
        f.write(switches.translate(page, record.get("names")))
    out.say(path)
    return 0
