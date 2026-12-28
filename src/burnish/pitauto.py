# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Auto: one command that does the best that can be done with the disc in the drive.

  A rewritable disc, and nothing to burn   Finds out what it can about the drive with it.
  Anything that can be burned              Burns it as well as Burnish knows how to, reads it
                                           back, and learns from it. auto.py has the rules.
"""

import argparse

from . import auto, burn, forge, learn, mmc, signs, slower, switches, trials, warmth, writer
from .drive import DriveError
from .output import disc_line, take
from .pitburn import cmd_burn, confirm, disc_to_write, erase, names_a_drive
from .pitforge import ask_for_less_first, burn_once, try_switches, tune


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
    """Burn the same thing twice, to see what a cold start costs, and then with the switches of the drive on, to see
    what those do. Then compare all speeds. The disc is empty again afterwards."""
    cold, theirs = auto.is_cold(drive.name), switches.Switches(session)
    with theirs.put_back():
        if theirs.now:
            theirs.set(0)           # some other program may have left them on
        return _find_out(args, out, drive, session, disc, cold, auto.set_up_steps(
            disc, cold, theirs.available, slower.is_open(drive.name, disc)))


def _announce(out, disc, todo):
    out.event("plan", steps=[{"key": key, "minutes": minutes} for key, minutes in todo], number=None, before=[],
              speeds=[x for x, _kbps in writer.offered_speeds(disc)[:forge.MOST_SPEEDS]],
              text="Burnish finds out how this drive burns best. The disc is empty again afterwards.")


def _find_out(args, out, drive, session, disc, cold, todo):
    _announce(out, disc, todo)
    out.say(f"Finding out how this drive burns best. That takes about {round(sum(m for _k, m in todo))} minutes, and "
            "nobody has to be there. The disc is empty again afterwards.")
    if not cold:
        out.say("The drive is still warm from its last burn, so this does not show what a cold start costs.")
    source, made, tries = forge.test_data(), {}, any(step == "trials" for step, _minutes in todo)
    for n, (step, _minutes) in enumerate(todo):
        if step not in ("cold", "warm"):
            break
        out.event("step", key=step)
        if writer.target(disc)["erases_first"]:
            disc = erase(out, session, False)
        if tries:
            writer.look_afresh(session)         # as before the burns that these get compared with
        size = trials.size_for(disc, args.mb * warmth.MB)
        made[step], disc = burn_once(out, drive, session, disc, size, source, burn.pick_speed(disc, 0)[0],
                                     f"burn {n + 1}")
        out.say(f"Burn {n + 1}, {'with the drive as it was' if step == 'cold' else 'with the drive warm'}: error score "
                f"{made[step]['score']:.0f}")
        out.event("tried", key=step, score=made[step]["score"])
    start = auto.cost_of_a_cold_start(made.get("cold"), made.get("warm"))
    if start:
        out.say(start["text"])
    tried, on = None, 0
    if tries:
        if trials.steadier(disc, made["warm"], burn.pick_speed(disc, 0)[1]):    # then it does not count for this
            once = auto.minutes_for_one(disc)
            todo = [(step, round(m + once, 1) if step == "trials" else m) for step, m in todo]
            _announce(out, disc, todo)
        out.event("step", key="trials")
        out.say("Now the same again with the switches of the drive on, in different combinations")
        tried, on, disc = try_switches(out, drive, session, disc, made["warm"], size)
    if any(step == "slower" for step, _minutes in todo):
        out.event("step", key="slower")
        disc = ask_for_less_first(out, drive, session, disc, args.mb)
        if disc.get("unlisted_x"):              # those are tried as well then, which takes longer
            now = dict(auto.set_up_steps(disc))
            _announce(out, disc, [(step, now[step] if step in ("test", "count") else m) for step, m in todo])
    if forge.needs_erasing(disc):
        out.event("step", key="erase")
        out.say("Erasing all of the disc. That takes about as long as filling it.")
        disc = erase(out, session, True)
    out.event("step", key="test")
    args.speeds = ()
    more = {**({"cold_start": start} if start else {}), **({"trials": tried} if tried else {})}
    record = tune(args, out, drive, session, disc, 0, more, always=on)
    if disc["profile"] in writer.ERASABLE and not out.stopped:
        out.event("step", key="clear")
        erase(out, session, False)
    out.event("set_up", record=record, cold_start=start)
    return 0


def cmd_discs(args, out):
    """Every disc that was burned and scanned, and how good it is."""
    found = signs.translated(auto.discs(args.dir))
    out.event("discs", discs=found)
    for d in found:
        out.hint(f"{d['date'][:10]}  {d['score']:6.0f}  {d['disc']} {d['code'] or ''}  {d['name']}")
    if not found:
        out.hint("Nothing yet. Every disc that Burnish burns and scans is listed here, with its error score.")
    return 0
