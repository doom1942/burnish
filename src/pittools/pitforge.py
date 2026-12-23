# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""PitForge: the commands that find out how a drive burns a kind of disc best."""

import contextlib
import json
import time

from . import burn, drivers, forge, learn, mmc, report, switches, writer
from .drive import INTERRUPTED, DriveError
from .output import disc_line, finish, gb, minutes, new_record, take
from .picture import COLUMNS
from .pitburn import confirm, disc_to_write, erase

NO_COUNTS = "this drive does not report error counts, so there is no way to tell which burn is better"


def cmd_tune(args, out):
    """Burn stripes at different speeds on one disc, and see which are best."""
    confirm(args, "uses up a disc that can only be written once, and replaces what is on any other")
    drive, session = take(args, out)
    with session, burn.awake():
        out.event("opening", drive=drive.name)
        disc = disc_to_write(session)
        out.say(f"Drive: {drive.name}\nDisc:  {disc_line(disc)}")
        problem = forge.problem_with(disc)
        if problem:
            raise DriveError(problem)
        if writer.target(disc)["replaces"] and not args.erase:
            advice = "Start again to erase it first" if args.events else "Add --erase to replace that"
            raise burn.HasContent(f"this {mmc.short_name(disc['type'])} already has something on it, so nothing was "
                                  f"burned. {advice}")
        if not args.untested and not learn.reports_errors(drive.name, args.out_dir):
            raise DriveError("a test burn is of no use if the drive does not count errors, and nothing shows yet that "
                             "this one does. Scan any DVD with something on it first (Disc quality)")
        bits = switches.Switches(session).available if args.try_switches else 0
        if args.try_switches and not bits:
            out.say("This drive has no burn switches, so only speeds are compared.")
        if forge.needs_erasing(disc):
            out.say("Erasing all of the disc first. That takes about as long as filling it.")
            disc = erase(out, session, True)
        return _tune(args, out, drive, session, disc, bits)


class Countdown:
    """How far something is, and how long it will still take. It starts from an estimate, and
    then goes by how that turns out."""

    def __init__(self, seconds):
        self.whole, self.share, self.began = seconds, 0.0, time.monotonic()

    def left(self, done):
        """`done` is how much of the estimated time is over by the estimate."""
        self.share = min(1.0, done / self.whole)
        passed = time.monotonic() - self.began
        pace = min(3.0, max(1 / 3, passed / done)) if done > 60 else 1.0
        return max(0.0, self.whole - done) * pace


def _tune(args, out, drive, session, disc, bits):
    ways = forge.ways_to_try(forge.pick_speeds(disc, args.speeds), bits)
    test = forge.Test(session, disc, drive.vendor, ways, out.say)
    burning, counting = forge.seconds_to_burn(test.plan), forge.seconds_to_count(test.plan)
    clock = Countdown(sum(burning) + counting * len(test.plan))
    out.say(f"Comparing {', '.join(way.name for way in ways)}\n"
            f"Burning {len(test.plan)} stripes on {gb(test.end)}, and then counting the errors in them. "
            f"That takes about {5 * round(clock.whole / 300) or 5} minutes.")
    out.hint("Ctrl-C stops. Nothing is learned if that is before the errors are counted.")
    record = new_record("tune", drive.name, disc, test.end,
                        ways=[{"x": w.x, "kbps": w.kbps, "switches": switches.keys(w.switches), "name": w.name}
                              for w in ways])
    try:
        base = report.base_name(args.out_dir or learn.folder(), "tune")
    except OSError as e:
        raise DriveError(f"the result could not be saved: {e.strerror}, {e.filename}") from e
    out.event("start", record=record, columns=COLUMNS,
              plan=[[round(s.offset / test.end, 4), round((s.offset + s.sectors) / test.end, 4), ways.index(s.way)]
                    for s in test.plan])

    def begin(stripe, n):
        out.event("stripe", n=n, count=len(test.plan), way=ways.index(stripe.way))

    def show(n, share):
        left = clock.left(sum(burning[:n]) + share * burning[n])
        out.progress(clock.share, f"stripe {n + 1} of {len(test.plan)}, {test.plan[n].way.name}  {minutes(left)}",
                     remaining_s=round(left))
    stopped = None
    out.event("stage", stage="write")
    try:
        out.burning = True
        test.burn(begin, show)
        out.end_progress()
        out.event("stage", stage="count")
        out.say("Counting the errors in each stripe")
        counted = []

        def each(stripe):
            counted.append(stripe)
            left = clock.left(clock.whole - counting * (len(test.stripes) - len(counted)))
            out.event("counted", stripe=stripe)
            out.progress(clock.share, f"{ways[stripe['way']].name}: error score {stripe['score']:.0f}  {minutes(left)}",
                         remaining_s=round(left))
        test.count(each)
    except KeyboardInterrupt:
        stopped = INTERRUPTED
    except drivers.NotSupported as e:
        raise DriveError(NO_COUNTS) from e
    except DriveError as e:
        if not any("score" in s for s in test.stripes):
            raise
        stopped = str(e)
    finally:
        out.burning = False
    out.saving = True
    out.end_progress()
    with contextlib.suppress(DriveError):
        if stopped:
            test.writer.flush(limit=120)
        else:
            test.close()
    results = [s for s in test.stripes if "score" in s]
    record.update(stripes=results, notes=test.notes, failed=test.failed, stopped=stopped)
    record["learned"] = learn.work_out([record])
    if not record["learned"]:
        raise DriveError("the test was stopped before there was enough to learn anything from it" if stopped else
                         "too few stripes could be burned to learn anything from them")
    record["verdict"] = record["learned"]["verdict"]
    earlier = learn.all_tests(args.out_dir).get(learn.kind_of(drive.name, disc)) if disc["manufacturer_code"] else None
    if earlier:
        known = learn.work_out([*earlier, record])
        record["together"] = {k: known[k] for k in ("tests", "best", "verdict")}
    paths = report.save_tune(base, record)
    _say_learned(out, record["learned"], record.get("together"))
    finish(out, record, paths)
    return 0


def _say_learned(out, learned, together):
    for way in learned["ways"]:
        first, second = way["pi_errors"], way["pi_failures"]
        out.say(f"{way['name']}: error score {way['score']:.0f}" + (
            f", {first['average']:.0f} PI errors and {second['average']:.2f} PI failures on average" if first else ""))
    for switch in learned["switches"]:
        out.say(switch["text"])
    out.say(f"{learned['verdict']['title']}. {learned['verdict']['reason']}")
    if together:
        out.say(f"Together with earlier test burns: {together['verdict']['title']}. {together['verdict']['reason']}")


def cmd_learned(args, out):
    """What all test burns so far have shown."""
    kinds = []
    for (drive, disc, code), tests in learn.all_tests(args.dir).items():
        found = learn.work_out(tests)
        if found:
            kinds.append({"drive": drive, "disc": disc, "manufacturer_code": code, "tests": len(tests),
                          "date": tests[-1]["date"], **found})
    out.event("learned", kinds=kinds)
    if args.json:
        print(json.dumps(kinds, indent=2))
        return 0
    for kind in kinds:
        out.hint(f"{kind['disc']} {kind['manufacturer_code'] or 'without a code'} in {kind['drive']}\n"
                 f"  {kind['verdict']['title']}. {kind['verdict']['reason']}\n"
                 f"  From {kind['tests']} test burn{'s' if kind['tests'] > 1 else ''}, last on {kind['date'][:10]}")
    if not kinds:
        out.hint("Nothing yet. Test burns find out how a drive burns a kind of disc best: pittools tune")
    return 0
