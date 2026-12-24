# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""PitForge: the commands that find out how a drive burns a kind of disc best, from its own
test burns and from those of others."""

import contextlib
import json
import time

from . import (
    burn,
    drivers,
    forge,
    learn,
    mmc,
    pitdrive,
    rank,
    report,
    shared,
    signs,
    strategies,
    switches,
    warmth,
    writer,
)
from .drive import INTERRUPTED, DriveError
from .output import disc_line, duration, finish, gb, minutes, new_record, take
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
        _may_use(args, disc)
        _needs_counts(args, drive)
        bits = switches.Switches(session).available if args.try_switches else 0
        if args.try_switches and not bits:
            out.say("This drive has no burn switches, so only speeds are compared.")
        if forge.needs_erasing(disc):
            out.say("Erasing all of the disc first. That takes about as long as filling it.")
            disc = erase(out, session, True)
        tried = ()
        if bits & switches.UNNAMED and signs.problem_with(disc) is None:        # first without burning anything
            tried = pitdrive.tell_apart_first(out, drive, session, disc, args.out_dir)
            disc = disc_to_write(session)
        tune(args, out, drive, session, disc, bits, tried=tried)
    return 0


def _may_use(args, disc):
    if writer.target(disc)["replaces"] and not args.erase:
        advice = "Start again to erase it first" if args.events else "Add --erase to replace that"
        raise burn.HasContent(f"this {mmc.short_name(disc['type'])} already has something on it, so nothing was "
                              f"burned. {advice}")


def _needs_counts(args, drive):
    if not args.untested and not learn.reports_errors(drive.name, args.out_dir):
        raise DriveError("a test burn is of no use if the drive does not count errors, and nothing shows yet that "
                         "this one does. Scan any DVD with something on it first (Disc quality)")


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


def tune(args, out, drive, session, disc, bits, more=None, tried=()):
    """A test burn on a disc that is ready for it. `more` is what else to keep with the result, and `tried` is what
    the switches of the drive did before it. Returns the record."""
    ways = forge.ways_to_try(forge.pick_speeds(disc, args.speeds), bits)
    test = forge.Test(session, disc, drive.vendor, ways, out.say)
    burning = forge.seconds_to_burn(test.plan, disc["profile"] in writer.ONCE)
    counting = forge.seconds_to_count(test.plan)
    clock = Countdown(sum(burning) + counting * len(test.plan))
    out.say(f"Comparing {', '.join(way.name for way in ways)}\n"
            f"Burning {len(test.plan)} stripes on {gb(test.end)}, and then counting the errors in them. "
            f"That takes about {5 * round(clock.whole / 300) or 5} minutes.")
    out.hint("Ctrl-C stops. Nothing is learned if that is before the errors are counted.")
    record = new_record("tune", drive.name, disc, test.end,
                        ways=[{"x": w.x, "kbps": w.kbps, "switches": switches.keys(w.switches), "name": w.name}
                              for w in ways], **(more or {}))
    try:
        base = report.base_name(args.out_dir or learn.folder(), "tune")
    except OSError as e:
        raise DriveError(f"the result could not be saved: {e.strerror}, {e.filename}") from e
    out.event("start", record=record, columns=COLUMNS,
              plan=forge.layout(((s.offset, s.sectors, ways.index(s.way)) for s in test.plan), test.end))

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
        out.event("step", key="count")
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
    if not stopped:
        with contextlib.suppress(DriveError):
            test.close()
    results = [s for s in test.stripes if "score" in s]
    record.update(stripes=results, notes=test.notes, failed=test.failed, stopped=stopped)
    record["learned"] = learn.work_out([record])
    if not record["learned"]:
        raise DriveError("the test was stopped before there was enough to learn anything from it" if stopped else
                         "too few stripes could be burned to learn anything from them")
    record["verdict"] = record["learned"]["verdict"]
    if bits & switches.UNNAMED:
        found = signs.judge([*tried, *signs.of_test_burn(record)], switches.keys(bits & switches.UNNAMED))
        record["signs"] = signs.remember(drive.name, found)
        record["signs_verdict"] = signs.verdict(record["signs"])
        record["names"] = out.names = signs.names(drive.name)
    earlier = learn.all_tests(args.out_dir).get(learn.kind_of(drive.name, disc)) if disc["manufacturer_code"] else None
    if earlier:
        known = learn.work_out([*earlier, record])
        record["together"] = {k: known[k] for k in ("tests", "burns", "best", "verdict")}
    paths = report.save_tune(base, record)
    _say_learned(out, record["learned"], record.get("together"))
    if record.get("signs"):
        out.say("{title}. {reason}".format(**record["signs_verdict"]))
    finish(out, record, paths)
    return record


def _say_learned(out, learned, together):
    for way in learned["ways"]:
        first, second = way["pi_errors"], way["pi_failures"]
        out.say(f"{way['name']}: error score {way['score']:.0f}" + (
            f", {first['average']:.0f} PI errors and {second['average']:.2f} PI failures on average" if first else ""))
    for switch in learned["switches"]:
        out.say(switch["text"])
    out.say(f"{learned['verdict']['title']}. {learned['verdict']['reason']}")
    if together:
        out.say(f"Together with earlier burns: {together['verdict']['title']}. {together['verdict']['reason']}")


# --------------------------------------------------------------------------
# is it better when it is warm?

def cmd_warmth(args, out):
    """Burn a rewritable disc again and again, with the drive cold and warm."""
    confirm(args, f"burns the disc {len(warmth.ORDER)} times, and replaces what is on it")
    if args.mb and args.mb < warmth.SMALLEST:
        raise DriveError(f"each burn has to have at least {warmth.SMALLEST} MB")
    drive, session = take(args, out)
    with session, burn.awake():
        out.event("opening", drive=drive.name)
        disc = disc_to_write(session)
        out.say(f"Drive: {drive.name}\nDisc:  {disc_line(disc)}")
        size = args.mb * warmth.MB if args.mb else warmth.SIZE
        problem = warmth.problem_with(disc, size)
        if problem:
            raise DriveError(problem)
        _may_use(args, disc)
        _needs_counts(args, drive)
        return _warmth(args, out, drive, session, disc, size)


def _warmth(args, out, drive, session, disc, size):
    kbps, x = burn.pick_speed(disc, args.speed)
    source = forge.test_data()
    parts = [warmth.seconds_for(what, disc, x, args.rest, args.minutes, size) for what in warmth.ORDER]
    clock = Countdown(sum(parts))
    out.say(f"Burning {gb(size)} at {x:g}x, {len(parts)} times: after {args.rest:g} minutes of rest, after other work, "
            f"and after {args.minutes:g} minutes of warming up. That takes about {duration(sum(parts))}. "
            "Leave the drive alone until then.")
    record = new_record("warmth", drive.name, disc, size, x=x, kbps=kbps, rest=args.rest, minutes=args.minutes,
                        order=list(warmth.ORDER), burns=[])
    try:
        base = report.base_name(args.out_dir or learn.folder(), "warmth")
    except OSError as e:
        raise DriveError(f"the result could not be saved: {e.strerror}, {e.filename}") from e
    out.event("start", record=record, columns=COLUMNS)
    stopped, how = None, None

    def step(n, name, seconds, before):
        """Say what comes now, and return what to call with how much of it is over."""
        out.end_progress()
        out.event("stage", stage=name, n=n, count=len(parts), after=warmth.ORDER[n])

        def show(share, *_more):
            left = clock.left(sum(parts[:n]) + before + share * seconds)
            out.progress(clock.share, f"burn {n + 1} of {len(parts)}, {STEPS[name]}  {minutes(left)}",
                         remaining_s=round(left))
        show(0.0)
        return show
    try:
        for n, what in enumerate(warmth.ORDER):
            whole, done = parts[n], 0
            if writer.target(disc)["erases_first"]:
                step(n, "erase", 60, done)
                writer.erase(session, False, out.say)
                disc = disc_to_write(session)
            if what != "work":
                warmth.rest(session, args.rest, step(n, "rest", 60 * args.rest, done))
                done += 60 * args.rest
            if what == "warm-up":
                how = warmth.warm(session, drive.vendor, disc, args.minutes, step(n, "warm", 60 * args.minutes, done))
                disc = disc_to_write(session)
                done += 60 * args.minutes
            show = step(n, "write", (whole - done) * 0.7, done)
            out.burning = True
            result = writer.run(session, disc, size, source, kbps,
                                on_batch=lambda running, _new, show=show: show(running.written / size))
            out.burning = False
            if result.stopped:
                if result.stopped == INTERRUPTED:
                    raise KeyboardInterrupt
                raise DriveError(f"burn {n + 1} did not work: {result.stopped}")
            step(n, "count", (whole - done) * 0.3, done + (whole - done) * 0.7)
            disc = _seen_afresh(session, size)
            burned = {"after": what, "ready_s": round(result.ready_seconds or 0, 1),
                      "places": warmth.count(session, drive.vendor, size)}
            burned["score"] = round(sum(p["score"] for p in burned["places"]) / len(burned["places"]), 1)
            record["burns"].append(burned)
            out.event("burned", n=n, result=burned)
            out.say(f"Burn {n + 1}, {warmth.AFTER[what].lower()}: error score {burned['score']:.0f}")
    except KeyboardInterrupt:
        stopped = INTERRUPTED
    except drivers.NotSupported as e:
        raise DriveError(NO_COUNTS) from e
    finally:
        out.burning = False
    out.saving = True
    out.end_progress()
    record.update(stopped=stopped, how=how)
    record["learned"] = warmth.work_out(record["burns"], args.minutes, args.rest)
    if not record["learned"]:
        raise DriveError("the test was stopped before there was enough to learn anything from it")
    record["verdict"] = record["learned"]["verdict"]
    paths = report.save_warmth(base, record)
    out.say(f"{record['verdict']['title']}. {record['verdict']['reason']}")
    finish(out, record, paths)
    return 0


STEPS = {"erase": "erasing", "rest": "resting", "warm": "warming up", "write": "burning", "count": "counting errors"}


def _seen_afresh(session, sectors):
    """Make sure that the drive knows about everything that was just burned. Returns the disc."""
    if not writer.fits(session, sectors):
        raise DriveError("the drive does not see what it has just burned")
    return disc_to_write(session)


# --------------------------------------------------------------------------
# strategies that the drive makes itself

def cmd_strategies(args, out):
    """Show the write strategies that a Plextor has made, change how it uses them, or have it
    make one."""
    changes = args.create or args.delete is not None
    if changes:
        confirm(args, "uses the disc in the drive" if args.create else "cannot be undone")
    drive, session = take(args, out)
    if not strategies.may_have_them(drive.vendor, drive.product):
        session.close()
        raise DriveError("only a Plextor PX-716, PX-755 or PX-760 is known to make write strategies of its own")
    with session, burn.awake():
        out.event("opening", drive=drive.name)
        own, new = strategies.Strategies(session, drive.product), []
        if args.mode:
            own.set_mode(args.mode)
        for number, on in ((args.on, True), (args.off, False)):
            if number is not None:
                own.turn(number, on)
        if args.delete is not None:
            own.delete(args.delete)
        disc = None
        if args.create:
            disc = disc_to_write(session)
            problem = strategies.problem_with(disc)
            if problem:
                raise DriveError(problem)
            out.say(f"Making a write strategy for {disc_line(disc)}. "
                    + ("That writes on the disc, and takes a while." if args.create == "full" else
                       "Nothing is written for that, and it takes a few minutes."))
            out.event("stage", stage="strategy")
            out.burning = True
            new = own.create(args.create == "full", args.add, lambda seconds: out.progress(
                0, f"making a strategy, {seconds:.0f} seconds so far"))
            out.burning = False
            out.end_progress()
            out.say(f"The drive has {'a new strategy for this kind of disc' if new else 'not made a new strategy'}.")
        rows = own.list()
    out.event("strategies", mode=own.mode, modes=[[name, strategies.MEANINGS[name]] for name in own.modes],
              on_request=own.on_request, strategies=rows, new=new)
    if args.json:
        print(json.dumps({"mode": own.mode, "strategies": rows}, indent=2))
        return 0
    out.hint(f"Mode: {own.mode}. The drive {strategies.MEANINGS[own.mode]}.")
    for s in rows:
        out.hint(f"  {s['number']:2}  {'on ' if s['on'] else 'off'}  {s['disc']}  {s['code']:12}  {s['x']}x, "
                 f"used {_times(s['used'], 'time')}")
    if not rows:
        out.hint("It has made none so far.")
    return 0


def cmd_learned(args, out):
    """What all burns so far have shown."""
    kinds = []
    for (drive, disc, code), tests in learn.all_tests(args.dir).items():
        found = learn.work_out(tests)
        if found:
            kinds.append({"drive": drive, "disc": disc, "manufacturer_code": code, "date": tests[-1]["date"], **found,
                          "from": learn.made_from(found)})
    kinds = signs.translated(kinds)
    out.event("learned", kinds=kinds)
    if args.json:
        print(json.dumps(kinds, indent=2))
        return 0
    for kind in kinds:
        out.hint(f"{kind['disc']} {kind['manufacturer_code'] or 'without a code'} in {kind['drive']}\n"
                 f"  {kind['verdict']['title']}. {kind['verdict']['reason']}\n"
                 f"  From {learn.made_from(kind)}, last on {kind['date'][:10]}")
    if not kinds:
        out.hint("Nothing yet. Test burns find out how a drive burns a kind of disc best: burnish tune")
    return 0


# --------------------------------------------------------------------------
# what others have found

def cmd_share(args, out):
    """Share one saved result, or say what that would be, with a link for doing it by hand."""
    if args.send:
        if not shared.send(args.result):
            raise DriveError("it could not be sent now. Try again later")
        out.event("shared", result=args.result)
        out.hint("Thank you. Everyone has it within a day.")
        return 0
    link, text = shared.link_for(args.result)
    out.event("share", url=link, text=text)
    out.hint(f"This would be shared:\n\n{text}\n\nTo do that, open this link and submit the form there:\n{link}")
    return 0


def cmd_sharing(args, out):
    """Whether every result is shared by itself, and sending those that others do not have yet."""
    if args.what in ("on", "off"):
        shared.turn(args.what == "on")
    sent = shared.send_all() if args.what in ("on", "now") else 0
    on, there = shared.settings()["on"], bool(shared.collector())
    out.event("sharing", on=on, possible=there, sent=sent)
    out.hint("Every result is shared, and which settings your drive has, so that everyone's first disc of a kind is a "
             "good one. What you burned and who you are is never in it. The app sends them by itself, and here it takes: "
             "burnish sharing now\n"
             "To stop that: burnish sharing off" if on else
             "Nothing is shared by itself. To have every result shared: burnish sharing on")
    if on and not there:
        out.hint("There is nowhere to send them yet. Look for that with: burnish database --update")
    if sent:
        out.say(f"Shared {_times(sent, 'result')}.")
    return 0


def cmd_database(args, out):
    """What is in the shared database."""
    fetched = (args.update or args.update_if_old) and shared.update(args.update_if_old)
    if fetched and not args.json:
        out.say("Fetched what others have found.")
    data = shared.load()
    if data:
        data = {**data, "kinds": signs.translated(data["kinds"]), "burns": signs.translated(data["burns"])}
    out.event("database", database=data, page=shared.PAGE, fetched=bool(fetched))
    if args.json:
        print(json.dumps(data, indent=2))
        return 0
    if not data:
        out.hint("There is no copy of the database on this computer yet. To fetch it: burnish database --update")
        return 0

    def wanted(row):
        return all(word.lower() in " ".join(str(v) for v in row.values()).lower() for word in args.find)
    for title, rows, line in (
            ("The best way to burn", data["kinds"], lambda k: f"{k['disc']} {k['code']} in {k['drive']}: "
             f"{shared.in_short(k)}" + (f", from {_times(k['tests'], 'test burn')}" if "options" not in k else
                                        "".join(f"\n    {o['name']}: {rank.in_words(o)}" for o in k["options"]))),
            ("How burns came out", data["burns"], lambda b: f"{b['disc']} {b['code']} in {b['drive']} at "
             f"{b['x'] or 0:g}x: error score {b['score']:g}, from {_times(b['burns'], 'burn')}"),
            ("Drives", data["drives"], lambda d: f"{d['drive']}: error counts by {d['counts'] or 'no known command'}")):
        found = [line(row) for row in rows if wanted(row)]
        if found:
            out.hint(f"{title}\n  " + "\n  ".join(found))
    out.hint(f"All of it: {shared.PAGE}")
    return 0


def _times(count, what):
    return f"{count} {what}{'' if count == 1 else 's'}"
