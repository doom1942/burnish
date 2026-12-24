# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""The drive itself: what it says about its settings, what the hidden ones do, and its DVD region."""

import contextlib
import json

from . import explore, info, learn, makers, mmc, report, signs, switches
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


# --------------------------------------------------------------------------
# everything about the drive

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
            about = explore.look(session, drive)
            about["region"] = region_of(session)
            about["settings"] = [s.describe() for s in makers.settings(session, drive.vendor)]
    explore.keep(about)
    out.event("settings", about=about)
    if args.identify:
        finish(out, record, paths)
        return 0
    if args.json:
        print(json.dumps(about, indent=2))
    else:
        out.hint(as_text(about))
    return 0


def as_text(about):
    """The same for people."""
    lines = [about["drive"] + (f", made by {about['made_by']}" if about["made_by"] else "")]
    if about["burns"]:
        lines.append("Burns " + learn.listed(about["burns"]))
    if about["buffer_kb"]:
        lines.append(f"Holds {about['buffer_kb']:,} KB before it has to write")
    if about.get("region"):
        lines.append(region_in_words(about["region"]))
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
        lines += [f"  {explore.in_words(s)}" for s in about["not_known"]]
    return "\n".join(lines)


# --------------------------------------------------------------------------
# the DVD region

def region_of(session):
    """The DVD region of the drive as from mmc.parse_region(), or None if it does not say."""
    with contextlib.suppress(DriveError, ValueError):
        r = session.insist(mmc.report_region(), alloc=8)
        return mmc.parse_region(r.data) if r.ok else None
    return None


def region_in_words(now):
    if not now["enforced"]:
        return "Plays DVDs from every region"
    times = "cannot be changed any more" if not now["left"] else \
        f"can still be changed {'once' if now['left'] == 1 else str(now['left']) + ' times'}"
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
