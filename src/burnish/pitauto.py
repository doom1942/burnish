# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Auto: one command that does the best that can be done with the disc in the drive.

  A rewritable disc, and nothing to burn   Finds out what it can about the drive with it.
  Anything that can be burned              Burns it as well as Burnish knows how to, reads it
                                           back, and learns from it. auto.py has the rules.
"""

import argparse
import statistics

from . import auto, burn, drivers, forge, learn, mmc, signs, warmth, writer
from .drive import INTERRUPTED, DriveError
from .output import disc_line, gb, take
from .pitburn import cmd_burn, confirm, disc_to_write, erase, names_a_drive
from .pitforge import NO_COUNTS, tune


def cmd_auto(args, out):
    """Burn this as well as possible, or without anything to burn, find out about the drive."""
    args.device = args.what.pop() if len(args.what) == 1 and names_a_drive(args.what[0]) else None
    if args.what or args.paths_from:
        confirm(args, "writes to the disc")
        args.out_dir = args.out_dir or learn.folder()
        args.what = [*filter(None, [args.device]), *args.what]
        rest = {"speed": burn.AUTO, "compare": True, "after": "quick", "copies": args.copies, "simulate": False,
                "careful": False, "book_type": None, "layer_break": None, "calibrate": True,
                "underrun_protection": True, "tool": None, "cdrecord_dev": None}
        return cmd_burn(argparse.Namespace(**{**vars(args), **rest}), out)
    confirm(args, "replaces what is on the disc")
    drive, session = take(args, out)
    with session, burn.awake():
        out.event("opening", drive=drive.name)
        disc = disc_to_write(session)
        out.say(f"Drive: {drive.name}\nDisc:  {disc_line(disc)}")
        problem = auto.set_up_problem(disc)
        if problem:
            raise DriveError(problem)
        if writer.target(disc)["replaces"] and not args.erase:
            advice = "Start again to erase it first" if args.events else "Add --erase to replace that"
            raise burn.HasContent(f"this {mmc.short_name(disc['type'])} already has something on it, so nothing was "
                                  f"burned. {advice}")
        return _set_up(args, out, drive, session, disc)


# --------------------------------------------------------------------------
# finding out about a drive

def _set_up(args, out, drive, session, disc):
    """Burn the same thing twice, to see what a cold start costs. Then compare all speeds. The disc is
    empty again afterwards."""
    cold = auto.is_cold(drive.name)
    todo = auto.set_up_steps(disc, cold)
    out.event("plan", steps=[{"key": key, "minutes": minutes} for key, minutes in todo], number=None, before=[],
              text="Burnish finds out how this drive burns best. The disc is empty again afterwards.")
    out.say(f"Finding out how this drive burns best. That takes about {round(sum(m for _k, m in todo))} minutes, and "
            "nobody has to be there. The disc is empty again afterwards.")
    if not cold:
        out.say("The drive is still warm from its last burn, so this does not show what a cold start costs.")
    source, scores = forge.test_data(), {}
    for n, (step, _minutes) in enumerate(todo):
        if step not in ("cold", "warm"):
            break
        out.event("step", key=step)
        if writer.target(disc)["erases_first"]:
            disc = erase(out, session, False)
        size = min(args.mb * warmth.MB if args.mb else auto.FIRST, disc["room"] // mmc.ECC * mmc.ECC)
        scores[step], disc = _burn_once(out, drive, session, disc, size, source, burn.pick_speed(disc, 0)[0],
                                        f"burn {n + 1}")
        out.say(f"Burn {n + 1}, {'with the drive as it was' if step == 'cold' else 'with the drive warm'}: error score "
                f"{scores[step]:.0f}")
        out.event("tried", key=step, score=scores[step])
    start = auto.cost_of_a_cold_start(scores.get("cold"), scores.get("warm"))
    if start:
        out.say(start["text"])
    if forge.needs_erasing(disc):
        out.event("step", key="erase")
        out.say("Erasing all of the disc. That takes about as long as filling it.")
        disc = erase(out, session, True)
    out.event("step", key="test")
    args.speeds = ()
    record = tune(args, out, drive, session, disc, 0, {"cold_start": start} if start else {})
    if disc["profile"] in writer.ERASABLE and not out.stopped:
        out.event("step", key="clear")
        erase(out, session, False)
    out.event("set_up", record=record, cold_start=start)
    return 0


def _burn_once(out, drive, session, disc, size, source, kbps, name):
    """Burn this much and count the errors in it. Returns the error score, and the disc as it is then."""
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
    if not writer.fits(session, size):
        raise DriveError("the drive does not see what it has just burned")
    try:
        places = warmth.count(session, drive.vendor, size)
    except drivers.NotSupported as e:
        raise DriveError(NO_COUNTS) from e
    out.progress(1.0, f"{name}, errors counted", sector=size)
    out.end_progress()
    return round(statistics.fmean(p["score"] for p in places), 1), disc_to_write(session)


def cmd_discs(args, out):
    """Every disc that was burned and scanned, and how good it is."""
    found = signs.translated(auto.discs(args.dir))
    out.event("discs", discs=found)
    for d in found:
        out.hint(f"{d['date'][:10]}  {d['score']:6.0f}  {d['disc']} {d['code'] or ''}  {d['name']}")
    if not found:
        out.hint("Nothing yet. Every disc that Burnish burns and scans is listed here, with its error score.")
    return 0
