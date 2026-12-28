# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""The drive itself: what it says about its settings, what the hidden ones do, and its DVD region."""

import contextlib
import json
import os

from . import crowd, explore, info, learn, makers, mmc, report, signs, slower, switches
from .drive import DriveError, Session, pick_drive
from .output import disc_line, finish, new_record, take

REGIONS = {1: "the US and Canada", 2: "Europe, Japan and the Middle East", 3: "Southeast Asia", 4: "Latin America and "
                                                                                                   "Oceania",
           5: "Africa, Russia and South Asia", 6: "China", 7: "reserved", 8: "ships and aircraft"}


# --------------------------------------------------------------------------
# which switch is which

def tell_apart(out, drive, session, disc, out_dir=None):
    """Find out what the hidden switches of this drive do, with a blank disc that stays blank. Returns the record."""
    problem = signs.problem_with(disc)
    if problem:
        raise DriveError(problem)
    out.say("Finding out what the drive's hidden switches do. That takes about five minutes. Nothing is burned, so the "
            "disc stays blank.")
    out.event("stage", stage="switches")

    def show(made, n, count):
        out.event("try", n=n, count=count, made=made)
        on = switches.in_words(switches.named(made["switches"]))
        took = "" if made["laser_s"] is None else f", {made['laser_s']:.1f} s for the laser"
        out.progress(min(1.0, (n + 1) / count), f"try {n + 1} of {count}, {on}{took}")
    trial = signs.Trial(session, disc, show)
    found = trial.run()
    out.end_progress()
    signs.remember(drive.name, found)
    out.names = signs.names(drive.name)
    record = new_record("settings", drive.name, disc, 0, tries=trial.tries, signs=found, notes=trial.notes,
                        verdict=signs.verdict(found))
    out.say("{title}. {reason}".format(**record["verdict"]))
    for note in trial.notes:
        out.say(note)
    paths = report.save_signs(report.base_name(out_dir or learn.folder(), "settings"), record)
    out.event("signs", record=record, paths=paths)
    return record, paths


def tell_apart_first(out, drive, session, disc, out_dir=None):
    """The same as the first step of something else, which goes on if this goes wrong. Returns the tries."""
    try:
        return tell_apart(out, drive, session, disc, out_dir)[0]["tries"]
    except DriveError as e:
        out.end_progress()
        out.say(f"What the switches do could not be found out: {e}. It goes on without that.")
        unnamed = switches.keys(switches.Switches(session).available & switches.UNNAMED)
        signs.remember(drive.name, {key: {"is": None, "why": f"Finding out what it is went wrong: {e}."}
                                    for key in unnamed})        # so that the next disc is not held up by it too
        return []


# --------------------------------------------------------------------------
# everything about the drive

def so_far(drive_name, available):
    """What Burnish has found out about this drive until now, and what is still open, for people. As [{"key",
    "title", "text", "done"}], in the order in which it finds that out by itself."""
    tests = {kind: tests for kind, tests in learn.all_tests().items() if kind[0] == drive_name}
    found = {kind: learn.work_out(burns) for kind, burns in tests.items()}
    learned = {f"{disc} {code or ''}".strip(): about for (_drive, disc, code), about in found.items() if about}
    takes = "an hour and a half" if available else "50 minutes"
    out = [_step("speeds", "How fast it burns best",
                 " ".join(f"{disc}: {about['verdict']['title']}." for disc, about in list(learned.items())[-3:]),
                 f"This takes a DVD-RW or a DVD+RW, about {takes}, and the disc can be used again."),
           _step("slower", "Whether it burns slower than it says", slower.in_words(drive_name),
                 "This takes a DVD-RW and about three minutes. The laser stays on low, so nothing is burned.")]
    warm = crowd.warm_up(drive_name)
    out.append(_step("warm", "Whether it has to be warm first",
                     "{title}. {reason}".format(**warm["verdict"]) if warm else "",
                     "A DVD-RW or DVD+RW shows that too."))
    if available:
        tried = [test["trials"]["text"] for burns in tests.values() for test in burns if test.get("trials")]
        out.append(_step("trials", "What each of its switches does to the errors", tried[-1] if tried else "",
                         "Getting to know the drive with a DVD-RW or DVD+RW shows that, too. The disc is burned again "
                         "and again for it, each time with other ones on."))
    if available & switches.UNNAMED:
        names = signs.names(drive_name)
        sure = switches.FEATURES[signs.LASER].name in names.values()
        out.append(_step("switches", "Which of its hidden switches is HyperTuning",
                         f"This drive has {learn.listed(sorted(set(names.values())))}." if sure else "",
                         "This takes a blank DVD+R or DVD-R and about five minutes. Nothing is burned, so the disc "
                         "stays blank."))
        keys = switches.keys(signs.tuner(drive_name, available))
        effects = [(disc, e["text"].partition(": ")[2]) for disc, about in learned.items() for e in about["switches"]
                   if e["keys"] == keys]
        clear = [f"{disc}: {text}" for disc, text in effects if not text.startswith("no clear")]
        out.append(_step("helps", "Whether HyperTuning makes your discs better", " ".join(clear[-3:]),
                         "Not clear yet. Auto goes on burning some discs with it and some without." if effects else
                         "Auto burns the second disc of each kind with it, and compares that with the first one."))
    return out


def _step(key, title, found, todo):
    return {"key": key, "title": title, "text": found or todo, "done": bool(found)}


def _wanted(text):
    key, _is, value = text.partition("=")
    if not value:
        raise DriveError(f"say what to change and to what, such as powerec=off, and not {text}")
    return key.strip().lower(), value.strip().lower()


def cmd_settings(args, out):
    """What the drive can do, and every setting that it has."""
    wanted = [_wanted(text) for text in args.set]
    drive = pick_drive(args.device)
    if args.blinks:
        signs.saw_it_blink(drive.name, switches.keys(switches.named([args.blinks]))[0])
    if args.shared and not wanted and not args.identify:
        with Session(drive.selector, shared=True) as session:
            about = explore.look(session, drive)
    else:
        drive, session = take(args, out)
        with session:
            if wanted:
                makers.change(session, drive.vendor, wanted)
            if args.identify:
                out.event("opening", drive=drive.name)
                disc = info.gather(session)["disc"]
                if not disc:
                    raise DriveError("this takes a blank DVD+R or DVD-R")
                out.say(f"Drive: {drive.name}\nDisc:  {disc_line(disc)}")
                out.event("start", record={"test": "settings", "drive": drive.name, "disc": disc})
                record, paths = tell_apart(out, drive, session, disc, args.out_dir)
            about = everything(session, drive)
    tell(out, drive, about)
    if args.identify:
        finish(out, record, paths)
        return 0
    if args.json:
        print(json.dumps(about, indent=2))
    else:
        out.hint(as_text(about))
    return 0


def everything(session, drive):
    """All that the drive says about itself. Some of it only comes if no other program is using it."""
    about = explore.look(session, drive)
    about["region"], about["regions"] = region_of(session), [[n, REGIONS[n]] for n in REGIONS]
    about["temperature"] = explore.temperature(session)
    about["settings"] = [s.describe() for s in makers.settings(session, drive.vendor)]
    return about


def tell(out, drive, about):
    """Keep that, add what Burnish has found out about the drive, and pass it on to the app."""
    about["file"] = os.path.abspath(explore.keep(about))
    if about.get("region"):
        about["region"]["text"] = region_in_words(about["region"], True)
    out.names = signs.names(drive.name)
    about["so_far"] = so_far(drive.name, sum(s.bit for s in switches.SWITCHES
                                             if s.key in [there["key"] for there in about["switches"]]))
    about["not_known"] = [{**s, "text": explore.in_words(s)} for s in about["not_known"]]
    about["keeps_some"] = makers.has_some(drive.vendor)
    out.event("settings", about=about)


def as_text(about):
    """The same for people."""
    lines = [about["drive"] + (f", made by {about['made_by']}" if about["made_by"] else "")]
    if about["burns"]:
        lines.append("Burns " + learn.listed(about["burns"]))
    if about["buffer_kb"]:
        lines.append(f"Holds {about['buffer_kb']:,} KB before it has to write")
    if about.get("region"):
        lines.append(region_in_words(about["region"]))
    if "temperature" in about:
        warm = about["temperature"]
        lines.append(f"It is {warm} °C warm" if warm else "It does not say how warm it is")
    if about["switches"]:
        lines += ["", "For burning, with: burnish burn --switches"]
        lines += [f"  {s['key']:15} {s['name']}{' (on)' if s['on'] else ''}. {s['text']}" for s in about["switches"]]
        if any(not s["sure"] for s in about["switches"]):
            lines.append("  To find out what the hidden ones do, put in a blank DVD+R or DVD-R: burnish settings "
                         "--identify")
    if about.get("settings"):
        key, choices = about["settings"][0]["key"], about["settings"][0]["choices"]
        lines += ["", f"Kept by the drive. To change one: burnish settings --set {key}={choices[0][0]}"]
        lines += [f"  {s['key']:15} {s['now']:12} {s['name']}. {s['text']}" for s in about["settings"]]
    if about["not_published"]:
        lines += ["", f"{about['made_by']} drives also have {about['not_published']}, but nobody has published how to "
                      "set those."]
    if about["not_known"]:
        lines += ["", "Settings that nobody knows the meaning of"]
        lines += [f"  {s['text']}" for s in about["not_known"]]
    lines += ["", "What Burnish has found out about it so far"]
    lines += [f"  {'yes' if step['done'] else 'no':4}{step['title']}. {step['text']}" for step in about["so_far"]]
    return "\n".join(lines)


# --------------------------------------------------------------------------
# the DVD region

def region_of(session):
    """The DVD region of the drive as from mmc.parse_region(), or None if it does not say."""
    with contextlib.suppress(DriveError, ValueError):
        r = session.insist(mmc.report_region(), alloc=8)
        return mmc.parse_region(r.data) if r.ok else None
    return None


def region_in_words(now, is_short=False):
    """`is_short` is for next to the words "DVD region"."""
    if not now["enforced"]:
        return "None. It plays DVDs from everywhere" if is_short else "Plays DVDs from every region"
    times = "cannot be changed any more" if not now["left"] else \
        f"can still be changed {'once' if now['left'] == 1 else str(now['left']) + ' times'}"
    if is_short:
        return f"{now['region']}, {REGIONS[now['region']]}. It {times}" if now["region"] else f"Not set yet. It {times}"
    return f"DVD region {now['region']} ({REGIONS[now['region']]}), which {times}" if now["region"] else \
        f"No DVD region set yet, which {times}"


def cmd_region(args, out):
    """Which DVDs the drive plays. A drive only lets that be changed five times, ever."""
    with take(args, out)[1] as session:
        now = region_of(session)
        if not now:
            raise DriveError("this drive does not say which DVD region it is set to")
        if args.set:
            if not now["enforced"]:
                raise DriveError("this drive plays DVDs from every region, so there is nothing to set")
            if now["region"] == args.set:
                raise DriveError(f"this drive is set to region {args.set} already")
            if not now["left"]:
                raise DriveError("the region of this drive has been changed as often as it can be")
            if not args.yes:
                raise DriveError(f"this uses up one of the {now['left']} times that the region of this drive can still "
                                 "be changed, and nothing brings that back. Add --yes if that is what you want")
            cdb, data = mmc.set_region(args.set)
            session.do(cdb, "changing the region", direction="out", data=data)
            now = region_of(session) or now
            if now["region"] != args.set:
                raise DriveError("the drive did not take that. Some only do with a DVD from that region in them")
    out.event("region", region=now)
    out.hint(region_in_words(now) + ".")
    return 0
