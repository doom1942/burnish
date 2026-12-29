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
    crowd,
    drivers,
    forge,
    learn,
    mmc,
    pitdrive,
    rates,
    report,
    signs,
    slower,
    strategies,
    switches,
    trials,
    warmth,
    writer,
)
from .drive import INTERRUPTED, DriveError
from .output import disc_line, duration, finish, gb, minutes, new_record, take, times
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
        if args.speeds and writer.offered_speeds(disc):
            burn.manual_parts(disc, min(args.speeds), disc.get("room") or 1)
        _needs_counts(args, drive)
        bits = switches.Switches(session).available if args.try_switches else 0
        if args.try_switches and not bits:
            out.say("This drive has no burn switches, so only speeds are compared.")
        tried, on, more = (), 0, {}
        if bits and disc["profile"] in warmth.TESTABLE:         # it can be burned as often as that takes
            out.say("Burning the start of the disc again and again, each time with other switches on")
            found, on, disc = try_switches(out, drive, session, disc)
            bits, more = 0, {"trials": found} if found else {}
        if forge.needs_erasing(disc):
            out.say("Erasing all of the disc first. That takes about as long as filling it.")
            disc = erase(out, session, True)
        if bits & switches.UNNAMED and signs.problem_with(disc) is None:        # first without burning anything
            tried = pitdrive.tell_apart_first(out, drive, session, disc, args.out_dir)
            disc = disc_to_write(session)
        tune(args, out, drive, session, disc, bits, more, tried, on)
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


def tune(args, out, drive, session, disc, bits, more=None, tried=(), always=0):
    """A test burn on a disc that is ready for it. `bits` are the switches of the drive to try, and `always` those to
    have on all along. `more` is what else to keep with the result, and `tried` is what the switches did before it.
    Returns the record."""
    theirs = crowd.found(drive.name, disc)
    if theirs:
        out.say(crowd.in_words(theirs))
    ways = forge.ways_to_try(forge.pick_speeds(disc, args.speeds), bits, always)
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
    record["others"] = crowd.beside(theirs, record)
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
    if record["others"]:
        out.say("{title}. {text}".format(**record["others"]))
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
# what do the switches do?

def burn_once(out, drive, session, disc, size, source, kbps, name):
    """Burn this much and count the errors in it. Returns what came of it, and the disc as it is then."""
    def show(running, _new):
        out.progress(0.8 * running.written / size, f"{name}, {gb(running.written)}", sector=running.written)
    out.event("stage", stage="write")
    out.burning = True
    result = writer.run(session, disc, size, source, kbps, on_batch=show)
    out.burning = False
    out.end_progress()
    if result.stopped == INTERRUPTED:
        raise KeyboardInterrupt
    if result.stopped:
        raise DriveError(f"{name} did not work: {result.stopped}")
    out.event("stage", stage="count")
    disc = _seen_afresh(session, size)
    try:
        places = warmth.count(session, drive.vendor, size)
    except drivers.NotSupported as e:
        raise Useless(NO_COUNTS) from e
    out.progress(1.0, f"{name}, errors counted", sector=size)
    out.end_progress()
    changed = writer.change_of(result, disc["kind"])
    return {"score": round(sum(p["score"] for p in places) / len(places), 1),
            "ready_s": round(result.ready_seconds or 0, 1), "places": places,
            **({"changed": {**changed, "at": round(changed["at"] / size, 3)}} if changed else {})}, disc


class Useless(DriveError):
    """Whatever comes after this would not say anything either."""


def try_switches(out, drive, session, disc, first=None, size=None):
    """Burn the start of this disc with the drive's switches in every combination that it takes (trials.py). `first` is
    such a burn with nothing on, if there was one just before. Returns what to keep of it, or None if it was too little
    to say anything, the switches to have on from now on, and the disc as it is then."""
    theirs, source = switches.Switches(session), forge.test_data()
    tried = {"x": None, "kbps": None, "sectors": trials.size_for(disc, size), "burns": [], "notes": []}
    todo, limit = trials.order(theirs.available), 0
    if first:
        limit = trials.steadier(disc, first, burn.pick_speed(disc, 0)[1])
        if limit:
            out.say(trials.why_slower(first, limit))
        else:
            tried["burns"].append({"switches": [], **first})
            out.event("burned", n=None, result=tried["burns"][0])
            todo = todo[1:]
    made, count, more = 0, len(todo), trials.SURE
    with theirs.put_back():
        while todo:
            bits = todo.pop(0)
            on, keys = switches.in_words(bits), switches.keys(bits)
            out.event("trial", n=made, count=count, switches=keys, text=on, about=switches.probably(out.names, bits))
            try:
                if writer.target(disc)["erases_first"]:
                    disc = erase(out, session, False)
                if not tried["x"]:                  # it can offer others for a disc with something on it
                    tried["kbps"], tried["x"] = burn.pick_speed(disc, limit)
                    if not tried["x"]:
                        raise Useless("the drive does not list its write speeds for this disc, so there is nothing to "
                                      "compare")
                theirs.set(bits)
                writer.look_afresh(session)         # so that it takes in the disc with them on
                theirs.keep(bits)
                burned, disc = burn_once(out, drive, session, disc, tried["sectors"], source, tried["kbps"],
                                         f"burn {made + 1} of {count}")
                if theirs.read() != bits:
                    raise DriveError("the drive changed its switches by itself")
            except Useless:
                raise
            except DriveError as e:
                out.burning = False
                out.end_progress()
                tried["notes"].append(f"The burn with {on} went wrong: {e}. The ones after it were left out.")
                out.say(tried["notes"][-1])
                break
            limit = 0 if tried["burns"] else trials.steadier(disc, burned, tried["x"])
            if limit:                               # then this one says little, and the same comes again at that speed
                out.say(trials.why_slower(burned, limit))
                tried["x"], todo, made, count = None, [bits, *todo], made + 1, count + 1
                continue
            tried["burns"].append({"switches": keys, **burned})
            out.event("burned", n=made, result=tried["burns"][-1])
            made += 1
            out.say(f"Burn {made} of {count}, {on}: error score {burned['score']:.0f}")
            if not todo and more:
                more -= 1
                todo = trials.to_make_sure(tried, disc)
                count += len(todo)
    if len(tried["burns"]) < trials.ENOUGH:
        return None, 0, disc
    effects, on = trials.found(tried, disc)
    tried.update(effects=effects, on=switches.keys(on), text=trials.in_words(effects, on))
    for effect in effects:
        out.say(effect["text"])
    out.say(tried["text"])
    out.event("trials", **{k: tried[k] for k in ("effects", "on", "text")})
    return tried, on, disc


# --------------------------------------------------------------------------
# does it burn slower than it says?

def cmd_slower(args, out):
    """Ask the drive for less than the speeds that it lists for a DVD-RW, and see whether it goes along with that."""
    if args.write_test is not None:
        if args.preview or args.mb:
            raise DriveError("leave out --preview and --mb for a real write test")
        confirm(args, "writes a real test track to the DVD-RW, which may burn faster than requested")
    if args.preview and (args.erase or args.mb):
        raise DriveError("leave out --erase and --mb for a speed preview")
    drive, session = take(args, out)
    with session, burn.awake():
        out.event("opening", drive=drive.name)
        disc = disc_to_write(session)
        out.say(f"Drive: {drive.name}\nDisc:  {disc_line(disc)}")
        if args.write_test is not None:
            return _real_speed_test(args, out, drive, session, disc)
        if args.preview:
            return _preview(out, drive, session, disc)
        problem = slower.problem_with(disc, once_erased=True)
        if problem:
            raise DriveError(problem)
        if args.mb and args.mb < slower.SMALLEST:
            raise DriveError(f"each speed has to be watched for at least {slower.SMALLEST} MB")
        if slower.problem_with(disc):
            _may_use(args, disc)
        out.event("start", record={"test": "slower", "drive": drive.name, "disc": disc})
        record, _disc = ask_for_less(out, drive, session, disc, args.mb)
        about = pitdrive.everything(session, drive)
    pitdrive.tell(out, drive, about)
    out.event("done", record=record, paths={})
    return 0


def _real_speed_test(args, out, drive, session, disc):
    """Only this explicit mode of slower may write a real track. Leave it in the drive for a quality scan."""
    if disc["profile"] not in (writer.DVD_RW, writer.DVD_RW_FORMATTED):
        raise DriveError("a real speed test is only for a DVD-RW")
    if disc["profile"] != writer.DVD_RW or disc.get("disc_status") != "blank":
        if not args.erase:
            raise DriveError("this DVD-RW needs erasing first. Add --erase to replace its contents")
        disc = erase(out, session, False)
    if not slower.slowest(disc):
        raise DriveError("the drive did not list its write speeds for this DVD-RW")
    x = args.write_test
    out.say(f"Writing a real test track at a requested {x}x. It may run faster. Leave the disc in until closed.")
    out.burning = True
    try:
        made = slower.write_test(session, disc, x, out.say, lambda share: out.progress(share, "writing test data"))
    finally:
        out.burning = False
        out.end_progress()
    out.say(f"Real write, requested {x}x, {slower.went(made)}.")
    if "typical_x" in made:
        out.say(f"Median {made['typical_x']:.2f}x, last sample {made['last_x']:.2f}x.")
    if x in slower.to_ask(disc):
        slower.keep_write_test(drive.name, disc, made)
    held = slower.does_it(made)
    out.say(f"{x}x confirmed over the test track." if held else f"The drive did not confirm a steady {x}x.")
    record = new_record("speed_write", drive.name, disc, slower.SECTORS, made=made, held=held)
    out.event("done", record=record, paths={})
    return 0 if held else 2


def _preview(out, drive, session, disc):
    """Get the hardware list without adding any speeds learned by Burnish."""
    if disc["profile"] not in writer.BURNABLE:
        raise DriveError("a speed preview needs a blank writable DVD")
    listed = [kbps for _, kbps in writer.listed_speeds(disc)]
    report = rates.preview(session, {**disc, "write_speeds_kbps": listed})
    out.say("Planned write speeds only. No data was written and no speeds were saved.")
    for row in report["speeds"]:
        source = "listed" if row["listed"] else "unlisted"
        for trial in row["trials"]:
            how = f"{source}, {trial['method']}"
            out.say(f"Asked for {row['asked_x']:g}x ({how}). Drive reports {rates.describe(trial)}.")
    if not report["restored"]:
        out.say("The drive declined to restore its default speeds. Reconnect it before burning.")
    out.event("done", record=new_record("speed_preview", drive.name, disc, 0, **report), paths={})
    return 0


def ask_for_less(out, drive, session, disc, mb=0):
    """Find out whether the drive burns this DVD-RW slower than it says. It is erased first if there is something on it,
    and blank afterwards. Returns the record, and the disc with the speeds that it has now."""
    if slower.problem_with(disc):
        disc = erase(out, session, False)
        problem = slower.problem_with(disc)             # it can have others for a blank one
        if problem:
            raise DriveError(problem)
    asks = slower.to_ask(disc)
    out.say(f"Asking the drive for {learn.listed([f'{x:g}x' for x in asks])}, although {slower.slowest(disc):g}x is "
            "the slowest speed that it lists for this disc. The laser stays on low, so nothing is burned. That takes "
            f"up to {round(slower.minutes(disc))} minutes, and longer if the drive goes along with it.")
    out.event("stage", stage="slower")
    began, whole, at = time.monotonic(), 60 * slower.minutes(disc), asks[0]

    def tell():
        left = max(0.0, whole - (time.monotonic() - began))
        out.progress(min(0.95, 1 - left / whole), f"asked for {at:g}x, with the laser on low", remaining_s=round(left))

    def ask(x):
        nonlocal at
        at = x
        out.event("asking", x=x)

    def show(made):
        nonlocal whole
        out.end_progress()
        text = f"Asked for {made['asked_x']:g}x, {slower.went(made)}"
        out.event("asked", made=made, text=text)
        out.say(text)
        for x in asks[asks.index(made["asked_x"]) + 1:]:        # one that goes along takes longer over the next one
            likely = x if slower.does_it(made) else slower.slowest(disc)
            whole = time.monotonic() - began + slower.seconds(disc, likely)
    found = slower.look(session, disc, mb * warmth.MB, ask, show, tell)
    slower.remember(drive.name, disc, found)
    record = new_record("slower", drive.name, disc, 0, **found, verdict=slower.verdict(found))
    out.say("{title}. {reason}".format(**record["verdict"]))
    out.event("slower", record=record)
    with contextlib.suppress(DriveError):
        slower.blank_again(session)
    disc = disc_to_write(session)
    if disc.get("disc_status") != "blank":
        out.say("The drive says that there is something on the disc now, so erase it before you use it again.")
    return record, disc


def ask_for_less_first(out, drive, session, disc, mb=0):
    """The same as a step of something else, which goes on if this goes wrong. Returns the disc."""
    try:
        return ask_for_less(out, drive, session, disc, mb)[1]
    except DriveError as e:
        out.end_progress()
        out.say(f"Whether the drive burns slower than it says could not be found out: {e}. It goes on without that.")
        return disc_to_write(session)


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
                 f"used {times(s['used'], 'time')}")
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
