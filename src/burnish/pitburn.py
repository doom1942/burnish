# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""PitBurn: the commands that burn, erase and copy discs, and compare them with an image."""

import argparse
import contextlib
import os
import re
import time

from . import (
    ahead,
    auto,
    bench,
    booktype,
    burn,
    careful,
    crowd,
    files,
    images,
    info,
    learn,
    mmc,
    pitdrive,
    report,
    signs,
    slower,
    switches,
    versus,
    warmth,
    writer,
)
from .drive import DriveError, bsd_name, pick_drive
from .output import disc_line, duration, finish, gb, minutes, new_record, readable_disc, sentence, take
from .picture import COLUMNS, BurnPicture
from .pitglyph import Bench, open_bench, read_through, run_quality

STEP = 512                  # sectors that go into an image at a time (1 MiB)


def _more_paths(args):
    """Paths from a file, for when there are too many for a command. As from find -print0."""
    if not args.paths_from:
        return []
    try:
        with open(args.paths_from, encoding="utf-8", errors="surrogateescape") as f:
            return [path for path in f.read().split("\0") if path]
    except OSError as e:
        raise DriveError(f"{args.paths_from} could not be opened: {e.strerror}") from e


def _what(args, paths):
    """What is going to be burned: an image, or a disc made of files."""
    paths = paths + _more_paths(args)
    if not paths:
        raise DriveError("say what to burn: an image, or files and folders")
    return images.opened(paths, args.files, args.name)


def names_a_drive(text):
    return bool(text == "auto" or bsd_name(text) or re.fullmatch(r"id:[0-9a-fA-F]+|IO\w+Services/\d+", text))


def _drive_and_paths(args):
    """Tell the drive from the files. Naming the drive is optional, and it comes first."""
    given = args.what
    if (len(given) > 1 or getattr(args, "paths_from", None)) and given and names_a_drive(given[0]):
        args.device = given[0]
        return given[1:]
    args.device = None
    return given


def _one_path(args):
    paths = _drive_and_paths(args)
    if len(paths) != 1:
        raise DriveError(f"give one image, not {len(paths)}")
    return paths[0]


def confirm(args, what):
    if not args.yes:
        raise DriveError(f"this {what}. Add --yes if that is what you want")


def disc_to_write(session):
    details = info.gather(session)
    if not details["disc"]:
        raise DriveError(details["state"])
    return slower.add(session.drive_name, details["disc"]) if session.drive_name else details["disc"]


# --------------------------------------------------------------------------
# images

def cmd_image(args, out):
    """What a burn of this would put on a disc."""
    with contextlib.closing(_what(args, args.paths)) as what:
        about = what.about
    out.event("image", image=about)
    if not args.events:
        out.hint(f"{about['name']}: {gb(about['sectors'])}"
                 + (f", {about['label']}" if about["label"] not in ("", about["name"]) else "")
                 + (f", {about['count']:,} files in {about['system']}" if about["system"] else "")
                 + (", DVD-Video" if about["video"] else ""))
        if about["note"]:
            out.hint(about["note"])
    return 0


def cmd_build(args, out):
    """Make a disc image out of files and folders, without burning it."""
    args.files = True
    with contextlib.closing(_what(args, args.paths)) as plan, \
            contextlib.closing(images.NewImage(args.out, args.force)) as image:
        image.need(plan.sectors)
        if plan.about["note"]:
            out.say(plan.about["note"])
        out.say(f"Making an image of {gb(plan.sectors)}")
        out.event("start", record={"test": "build", "image": plan.about}, columns=COLUMNS)
        for sector in range(0, plan.sectors, STEP):
            count = min(STEP, plan.sectors - sector)
            try:
                image.write(plan.source(sector, count))
            except OSError as e:
                raise DriveError(f"the image could not be made: {e.strerror}") from e
            out.progress((sector + count) / plan.sectors, gb(sector + count), sector=sector + count)
        out.saving = True
        out.end_progress()
        made = image.finish()
        _say_changed(out, plan)
    out.event("built", image=made, path=image.path)
    out.hint(f"Image: {image.path}\nSHA-256: {made['sha256']}")
    return 0


def _say_changed(out, plan):
    changed = getattr(plan, "changed", ())
    if changed:
        out.say(f"{len(changed):,} of the files got shorter in the meantime, so the end of them is empty.")


def cmd_copy(args, out):
    """Copy a disc to an image."""
    path = _one_path(args)
    drive, session = take(args, out)
    with session, burn.awake():
        out.event("opening", drive=drive.name)
        disc = readable_disc(info.gather(session))
        problem = bench.copy_problem(session, disc)
        if problem:
            raise DriveError(problem)
        with contextlib.closing(images.NewImage(path, args.force)) as image:
            b = Bench(drive, disc, bench.ScsiReader(session, only_data=True), session, 0)
            b.end = bench.end_of_data(b.reader, disc)
            image.need(b.end)
            return read_through(args, out, b, "copy", image=image)


def cmd_verify(args, out):
    """Compare a disc with an image."""
    with contextlib.closing(images.Image(_one_path(args))) as what, open_bench(args, out) as b:
        b.end = min(b.end, what.sectors)
        return read_through(args, out, b, "verify", what=what)


# --------------------------------------------------------------------------
# erasing and ejecting

def erase(out, session, whole):
    """Erase the disc, and make sure that it worked. Returns its details afterwards."""
    out.event("stage", stage="erase")
    began, usual = time.monotonic(), 0 if whole else 45         # seconds

    def show(share):
        passed = time.monotonic() - began
        guess = share if share else min(0.95, passed / usual) if usual else None
        if guess is not None:
            out.progress(guess, "erasing")
    try:
        writer.erase(session, whole, out.say, show)
    except KeyboardInterrupt:
        out.say("The drive goes on erasing by itself. Leave the disc in until it is done.")
        raise
    out.end_progress()
    disc = disc_to_write(session)
    if disc.get("disc_status") != "blank":
        raise DriveError(f"the drive finished erasing, but says the disc is {disc.get('disc_status')}."
                         + ("" if whole else " Try a full erase"))
    return disc


def cmd_erase(args, out):
    confirm(args, "destroys everything on the disc")
    drive, session = take(args, out)
    with session, burn.awake():
        out.event("opening", drive=drive.name)
        disc = disc_to_write(session)
        out.say(f"Drive: {drive.name}\nDisc:  {disc['type']}, {disc.get('disc_status', 'state unknown')}")
        if not writer.target(disc)["erasable"]:
            advice = ("It is rewritten in place, so it does not need erasing."
                      if disc["profile"] in mmc.REWRITABLE else "It can only be written once.")
            raise DriveError(f"a {mmc.short_name(disc['type'])} cannot be erased. {advice}")
        if disc.get("last_session") == "reserved/damaged":
            out.say("The last session is reserved or damaged. A full erase usually recovers it, a quick one may not.")
        if disc.get("disc_status") == "blank" and not args.force:
            out.say("The disc is already blank. Nothing to do.")
        else:
            out.say(f"Erasing {'all of the disc' if args.type in ('full', 'all') else 'the disc quickly'}")
            disc = erase(out, session, args.type in ("full", "all"))
            out.say("Erased. The drive confirms the disc is blank.")
    out.event("erased", target=writer.target(disc))
    return 0


def cmd_close(args, out):
    """Close a disc that some program burned something on and then left open."""
    confirm(args, "means that nothing can be added to the disc any more")
    drive, session = take(args, out)
    with session, burn.awake():
        out.event("opening", drive=drive.name)
        disc = disc_to_write(session)
        out.say(f"Drive: {drive.name}\nDisc:  {disc_line(disc)}, {disc.get('disc_status', 'state unknown')}")
        if not writer.is_open(disc):
            raise DriveError({"blank": "there is nothing on this disc, so there is nothing to close",
                              "complete": "this disc is closed already"}.get(disc.get("disc_status"),
                                                                             "a disc like this cannot be closed"))
        out.event("stage", stage="close")
        out.say("Closing the disc. That can take a few minutes, and nothing can stop it.")
        out.saving = out.burning = True
        writer.Writer(session, disc).finish_open(lambda share: share and out.progress(share, "closing"))
        out.end_progress()
        out.burning = False
        writer.look_afresh(session)
        disc = disc_to_write(session)
        if writer.is_open(disc):
            raise DriveError("the drive says that it is done, but also that the disc is still open")
        out.say("Closed. Other drives and players can read it now.")
    out.event("closed", target=writer.target(disc))
    return 0


def cmd_sector_of(args, out):
    """Show what is in a sector, byte by byte."""
    try:
        args.sector = int(_one_path(args).replace(",", ""))
    except ValueError as e:
        raise DriveError("say which sector, as a number") from e
    if not 1 <= args.count <= 1024:
        raise DriveError("between 1 and 1,024 sectors can be shown at once")
    with open_bench(args, out) as b:
        last = b.disc["blocks"] - 1
        if not 0 <= args.sector <= last:
            raise DriveError(f"this disc has sectors 0 to {last:,}")
        count = min(args.count, last + 1 - args.sector)
        try:
            data = b.reader.read(args.sector, count)
        except bench.ReadError as e:
            raise DriveError(f"sector {args.sector:,} cannot be read: {e}" if count == 1 else
                             f"one of the sectors {args.sector:,} to {args.sector + count - 1:,} cannot be read: "
                             f"{e}") from e
        size, where = len(data) // count, None
        if args.files:
            where = _file_at(b, args.sector)
    out.event("sectors", first=args.sector, count=count, size=size, last=last, file=where,
              lines=list(images.dump(data[:size])))
    if args.out:
        try:
            with open(args.out, "wb") as f:
                f.write(data)
        except OSError as e:
            raise DriveError(f"{args.out} could not be written: {e.strerror}") from e
        out.say(f"{len(data):,} bytes in {args.out}")
    elif not args.events:
        for n in range(count):
            out.hint(f"Sector {args.sector + n:,}" + (f", {where['path']} from byte {where['at']:,}"
                                                      if where and not n else ""))
            out.hint("\n".join(images.dump(data[n * size:(n + 1) * size])))
    return 0


def _file_at(b, sector):
    """The file that a sector belongs to, as {"path", "at", "size"}, or None."""
    start = 0
    if b.session:
        r = b.session.execute(mmc.read_last_session(), alloc=12)
        start = mmc.parse_last_session(r.data) if r.ok and len(r.data) >= 12 else 0
    tree = files.read_tree(b.reader, b.disc["blocks"], start)
    found = files.at(tree, sector) if tree else None
    return {"path": found[0].path, "at": found[1], "size": found[0].size} if found else None


def cmd_eject(args, out):
    with take(args, out)[1] as session:
        writer.eject(session)
    out.event("ejected")
    return 0


# --------------------------------------------------------------------------
# burning

def cmd_burn(args, out):
    confirm(args, "writes to the disc")
    if args.tool and args.speed == burn.SLOWEST:
        raise DriveError("slowest needs Burnish to set the drive speed. Leave out --with")
    paths = _drive_and_paths(args)
    with contextlib.closing(_what(args, paths)) as what:
        if what.about["note"]:
            out.say(what.about["note"])
        if args.tool:
            if not isinstance(what, images.Image) or not what.is_plain:
                raise DriveError(f"{args.tool} can only burn a plain image")
            burn.burn_with(args.tool, pick_drive(args.device), what.path, args.speed, out.say, args.unmount,
                           args.cdrecord_dev)
            return 0
        if args.simulate:
            args.copies = 1
        drive, session = take(args, out)
        wanted = args.switches, args.without
        with session, burn.awake():
            out.event("opening", drive=drive.name)
            args.switches, args.without = (signs.meant(drive.name, names) for names in wanted)
            if args.speed == burn.AUTO and _say_plan(args, out, drive, session, what):
                out.event("step", key="switches")
                pitdrive.tell_apart_first(out, drive, session, disc_to_write(session), args.out_dir)
                args.switches, args.without = (signs.meant(drive.name, names) for names in wanted)
            args.warmed = _warm_up(args, out, drive, session, what)
            for copy in range(1, args.copies + 1):
                if copy > 1:
                    out.event("next", test="burn")
                    if not _change_disc(out, session, copy, args.copies):
                        return 0
                code = _burn_and_check(args, out, drive, session, what, copy)
                if code or out.stopped:
                    return code
            if args.eject or args.copies > 1:
                writer.eject(session)
    return 0


def _plan(args, drive, session, disc, sectors):
    """How Auto goes about this disc."""
    theirs = switches.Switches(session)
    theirs.need(args.switches)
    return auto.Plan(drive.name, disc, sectors, theirs.available, args.switches, args.without)


def _say_plan(args, out, drive, session, what):
    """What is going to happen, and how long each part of it takes. Returns whether to find out about the drive's
    hidden switches first."""
    disc = disc_to_write(session)
    sectors, _target = _check_room(args, disc, what, True)
    if args.warm_up is None:
        args.warm_up = auto.warming(drive.name)
    plan = _plan(args, drive, session, disc, sectors)
    minutes = {"switches": auto.TO_TELL_APART, "warm": args.warm_up,
               **auto.minutes_for(disc["kind"], sectors, plan.parts()[0][2])}
    wanted = {"switches": plan.to_find_out, "warm": args.warm_up, "write": True, "verify": args.compare,
              "quality": args.after != "none"}
    before = auto.discs_of(plan.before)
    out.event("plan", steps=[{"key": key, "minutes": minutes[key]} for key in wanted if wanted[key]],
              text=plan.in_words(), number=len(plan.before) + 1, before=[d["score"] for d in before],
              last=auto.curve_of(before[-1]) if before else [])
    return plan.to_find_out


def _burn_and_check(args, out, drive, session, what, copy):
    """One disc, and everything that has to happen with it."""
    record, sectors, save, learn_from, base = _burn(args, out, drive, session, what, copy)
    if record["stopped"]:
        return 2
    if args.simulate or (args.after == "none" and not args.compare):
        return 0
    return _afterwards(args, out, drive, session, record, what, sectors, save, learn_from, base)


def _ask_for(out, session, what, again, problem, **about):
    """Open the drive and wait for a disc. `what` says which, and `again` is that for after a
    wrong one. problem(disc) is why it will not do, or None."""
    text = what
    while True:
        out.event("insert", message=text, **about)
        out.say(f"{text} It starts by itself.")
        writer.eject(session)
        writer.wait_for_disc(session)
        try:
            disc = disc_to_write(session)
            wrong = problem(disc)
        except DriveError:
            disc, wrong = None, "The drive cannot use that disc."
        if not wrong:
            return disc
        text = f"{wrong} {again}"


def _change_disc(out, session, copy, copies):
    """Open the drive for the next copy, and wait for a blank disc. False if nobody wants
    any more."""
    try:
        _ask_for(out, session, f"Put in disc {copy} of {copies}.", f"Put in a blank one as disc {copy} of {copies}.",
                 lambda disc: None if disc.get("disc_status") == "blank" else "That disc has something on it.",
                 copy=copy, copies=copies)
    except DriveError as e:
        raise DriveError(f"{e}, so {copy - 1} of {copies} copies were burned") from e
    except KeyboardInterrupt:
        out.say(f"Stopped after {copy - 1} of {copies} copies.")
        return False
    return True


def _warm_up(args, out, drive, session, what):
    """Warm the drive up before the first disc, if that was asked for or a test has shown that it
    helps. Returns what to note about it, or None."""
    minutes = args.warm_up
    if minutes is None and args.speed == burn.BEST:
        known = crowd.warm_up(drive.name)
        minutes = known["minutes"] if known and known["helps"] else 0
    if not minutes or args.simulate:
        return None
    disc = disc_to_write(session)
    _check_room(args, disc, what, True)             # it would be a pity to find out later that it does not fit

    def show(share, left):
        out.progress(share, f"warming up  {left / 60:.0f} min left", remaining_s=round(left))
    out.event("stage", stage="warm")
    out.say(f"Warming the drive up for {minutes:g} minutes. Nothing is written yet.")
    try:
        how = warmth.warm(session, drive.vendor, disc, minutes, show)
    except warmth.NotPossible as e:
        out.end_progress()
        if args.speed == burn.AUTO:                 # it asks for nothing but the disc to burn
            out.say(f"{sentence(str(e))[:-1]}, so it starts right away.")
            return None
        out.say(f"{sentence(str(e))[:-1]}, so another one is needed for that.")
        other = _ask_for(out, session, "Put in any disc with something on it, to warm the drive up.",
                         "Put in one that can be read.",
                         lambda disc: None if disc.get("blocks") and disc.get("disc_status") != "blank" else
                         "There is nothing on that disc.")
        out.event("stage", stage="warm")
        how = warmth.by_reading(session, other, minutes, show)
        out.end_progress()

        def problem(disc):
            try:
                _check_room(args, disc, what, True)
            except DriveError as e:
                return sentence(str(e))
        _ask_for(out, session, "Now put in the disc to burn.", "Put in the one to burn.", problem)
    out.end_progress()
    return {"minutes": minutes, "how": how}


def _chosen(args, out, drive, disc):
    """The speed in x, or one for each part of the disc as [(first sector, x)], and the switches
    of the drive to have on. If earlier burns are to decide, that is what they found."""
    if args.speed != burn.BEST:
        if isinstance(args.speed, list) and disc["profile"] not in writer.WITHOUT_GAPS:
            raise DriveError(f"a {mmc.short_name(disc['type'])} is burned in one go, so it can only have one speed")
        return args.speed, args.switches
    known = crowd.best_known(drive.name, disc)
    if not known:
        out.say("Nothing is known yet about this kind of disc in this drive, so it is burned at full speed.")
        return 0, args.switches
    if known["from"] == "others":
        out.say(f"The best way to burn it is what others have found {crowd.with_what(known)}."
                + ("" if known["sure"] else " Nobody has confirmed that yet."))
    best, room = known["best"], disc.get("room")
    speed = [(round(share * room), x) for share, x in best["recipe"]] if best.get("recipe") and room else best["x"]
    return speed, (args.switches | switches.named(best["switches"])) & ~args.without


@contextlib.contextmanager
def _switched(session, bits):
    """Have these switches of the drive on for as long as this lasts. Yields a function that
    makes sure of it, and None if there are none."""
    if not bits:
        yield lambda: None
        return
    with switches.Switches(session).put_back() as theirs:
        theirs.set(bits)
        writer.look_afresh(session)         # so that it takes in the disc with them on
        yield lambda: theirs.keep(bits)


def _settings(args, way, target, bits):
    """What was chosen for a burn that is not the usual, in words for the report."""
    book_type = args.book_type if target["sets_book_type"] else None
    return [text for chosen, text in (
        (bits, switches.in_words(bits)), (args.warmed, "the drive was warmed up first"),
        (args.careful, "checks itself on the way"),
        (not way.calibrate, "the laser was not set first"), (not way.protect, "no underrun protection"),
        (way.layer_break and target["two_layers"], f"second layer from sector {way.layer_break or 0:,}"),
        (book_type == "rom", "asked to be a DVD-ROM"), (book_type == "own", "asked to be what it is"),
    ) if chosen]


def _check_room(args, disc, what, may_erase):
    """Make sure that it can go on this disc. Returns how many sectors it takes, and
    writer.target()."""
    sectors = writer.sectors_for(what.sectors * mmc.SECTOR, disc["kind"])
    try:
        return sectors, burn.ready(disc, sectors, args.erase and may_erase, args.simulate)
    except burn.HasContent as e:
        advice = "Start again to erase it first" if args.events else "Add --erase to replace that"
        raise DriveError(f"{e}, so nothing was burned. {advice}") from e


def _burn(args, out, drive, session, what, copy):
    """Erase the disc if need be, burn it and save how that went. Returns the record, how
    many sectors were burned, and how to save the record again."""
    disc, about = disc_to_write(session), what.about
    sectors, target = _check_room(args, disc, what, copy == 1)
    problem = careful.problem_with(disc) if args.careful else None
    if problem:
        raise DriveError(problem)
    way = writer.Way(args.simulate, args.calibrate, args.underrun_protection, args.layer_break or about["layer_break"])
    plan = None
    if args.speed == burn.AUTO:
        plan = _plan(args, drive, session, disc, sectors)
    theirs = plan.theirs if plan else crowd.found(drive.name, disc)
    speed, bits = (None, plan.bits) if plan else _chosen(args, out, drive, disc)

    def parts_for(current):
        if plan:
            return plan.parts()
        if args.speed == burn.BEST:
            return burn.parts_of(current, speed, sectors)
        return burn.manual_parts(current, speed, sectors, args.simulate)

    parts = parts_for(disc)
    at = ("" if not parts[0][2] else ", one part after the other" if plan and plan.varies else
          f" at up to {parts[0][2]:g}x" if len(parts) == 1 else f": {burn.in_words(parts)}")
    out.say(f"Drive: {drive.name}\nDisc:  {disc_line(disc)}\n"
            f"{'Simulating the burn of' if args.simulate else 'Burning'} {gb(sectors)}{at}"
            + (f", copy {copy} of {args.copies}" if args.copies > 1 else ""))
    out.hint(f"Image: {about['name']}\nCtrl-C stops, but then the disc cannot be read.")
    record = new_record("burn", drive.name, disc, sectors, simulated=args.simulate, erased=target["erases_first"],
                        image={k: about[k] for k in ("name", "size", "label")},
                        settings=_settings(args, way, target, bits), switches=switches.keys(bits))
    if args.warmed:
        record["warm_up"] = args.warmed
    if args.copies > 1:
        record["copy"] = [copy, args.copies]
    if plan:
        out.say(plan.in_words())
        record["auto"] = {"number": len(plan.before) + 1, "text": plan.in_words(),
                          "tries_switch": bool(plan.new_switch)}
    one_x = writer.one_x(disc["kind"])
    out.event("start", record=record, columns=COLUMNS, requested_x=parts[0][2], mb_s_1x=round(one_x / 1000, 4),
              parts=[[start, x] for start, _kbps, x in parts], room=disc.get("room"),
              stops=auto.stripes_for(disc, sectors) if plan and plan.varies else [])
    with _switched(session, bits) as make_sure:
        if target["erases_first"]:
            out.say("Erasing the disc first")
            began = time.monotonic()
            disc = erase(out, session, False)
            record["erase_s"] = round(time.monotonic() - began, 1)
            record["disc"].update((k, disc[k]) for k in record["disc"] if k in disc)
            burn.ready(disc, sectors, True)         # now the drive knows how much really fits
        elif bits:
            disc = disc_to_write(session)          # with a switch on, it can offer other speeds
        if plan:
            plan.look_at(disc)
        parts = parts_for(disc)
        make_sure()
        if args.book_type:
            _ask_book_type(args, out, session, drive, disc)
        result, check, parts = _write(args, out, drive, session, what, disc, sectors, parts, way, plan)
    out.end_progress()
    out.saving = True
    stats = writer.stats_of(result, disc["kind"])
    record["disc"]["blocks"] = result.written
    if disc.get("room"):
        record["room"] = disc["room"]
    was = versus.state_of(disc, target["erases_first"])
    if was:
        record["was"] = was
    record.update(burn=stats, pauses=result.pauses[:200], stopped=result.stopped,
                  speed={"requested_x": parts[0][2], "offered_x": [x for x, _kbps in writer.offered_speeds(disc)],
                         "text": _write_speed_text(parts, stats)})
    if len(parts) > 1:
        record["speed"]["parts"] = [[start, x] for start, _kbps, x in parts]
    elif parts[0][2]:
        up = writer.sped_up(result, disc["kind"], parts[0][2])
        if up:
            record["speed"]["sped_up"] = {
                "sector": up[0], "x": up[1], "text": f"The drive did not keep to {parts[0][2]:g}x: "
                + (f"from {gb(up[0])} on, " if up[0] else "") + f"it went at {up[1]:.1f}x"}
    if check:
        record["careful"] = {"checks": check.found, "notes": check.notes, "summary": check.summary()}
    if result.broke and parts[-1][2] and disc["kind"] == "dvd":         # so that no other disc is lost to it
        ways = learn.ways_of(parts, bits)
        record.update(ways=ways, stripes=[], failed=len(ways) - 1, room=disc.get("room"))
    if not args.simulate and not result.stopped and disc["profile"] in writer.PLUS_R and writer.fits(session, sectors):
        record["disc"]["book_type"] = booktype.of(session)
    record["summary"] = _burn_summary(record)
    out.say(record["summary"])
    _say_changed(out, what)
    base = report.base_name(args.out_dir, "burn")

    def save():
        return report.save_burn(base, record, result.steps)
    finish(out, record, save())
    out.saving = out.burning = False

    def learn_from(scanned):
        """Keep what a scan of the disc says about this way of burning, for the next one."""
        found = learn.of_burn(parts, bits, result.steps, scanned, disc.get("room"), sectors)
        if not found:
            return
        record.update(found, room=disc["room"])
        record["others"] = crowd.beside(theirs, record)
        if plan:
            record["auto"].update(verdict=auto.verdict(record, plan.before),
                                  lesson=auto.lesson([*plan.before, record], disc["room"]))
    return record, sectors, save, learn_from, base


def _write(args, out, drive, session, what, disc, sectors, parts, way, plan):
    """The burn itself, and what it shows while it runs. Returns how it went, what was found on the way
    if errors were counted, and the speed that each part really had."""
    picture = BurnPicture(sectors) if args.events else None
    one_x, said = writer.one_x(disc["kind"]), set()

    def stage(name):
        out.end_progress()
        out.saving = name == "close"                # everything is written, so stopping would only spoil it
        out.burning = True
        out.event("stage", stage=name)
        if name not in said:
            said.add(name)
            out.say({"prepare": "Getting the laser ready", "write": "Writing", "close": "Closing the disc"}[name])

    def show(running, new):
        at, recent = running.written, running.steps[-20:]
        mb_s = sum(s[1] for s in recent) / sum(s[2] for s in recent) * mmc.SECTOR / 1e6
        left = (sectors - at) * mmc.SECTOR / 1e6 / mb_s
        level = running.steps[-1][3]
        out.progress(at / sectors, f"{gb(at)}  {mb_s:.2f} MB/s ({mb_s * 1000 / one_x:.1f}x)"
                     + (f"  buffer {level:.0f}%" if level is not None else "") + f"  {minutes(left)}",
                     sector=at, mb_s=round(mb_s, 2), speed_x=round(mb_s * 1000 / one_x, 2), buffer_pct=level,
                     remaining_s=round(left), **(picture.add(new) if picture else {}))

    def wait(share):
        if share:
            out.progress(share, "closing")

    def checked(found):
        if not found:
            out.end_progress()
            out.event("stage", stage="count")
            return
        out.event("checked", check=found, share=round(found["until"] / sectors, 4))
        if found.get("score") is not None:
            out.hint(f"  {gb(found['until'])}: error score {found['score']:.0f}, burned at {found['x']:g}x")
    check = None
    if plan and plan.varies:
        check = auto.Explorer(session, disc, drive.vendor, plan.choice, sectors, checked, out.say)
        checks = check.stops
    elif args.careful:
        check = careful.Check(session, disc, drive.vendor, parts, checked, out.say)
        checks = careful.stops_for(sectors)
    else:
        checks = []
    changes = {start: kbps for start, kbps, _x in parts[1:]}

    def at_stop(writing, running):
        if running.written in checks:
            check(writing, running)
        elif check:
            check.go_on(writing, running.written)
        else:
            writing.set_speed(changes[running.written])
    kbps = (check.parts if check else parts)[0][1]
    with contextlib.closing(ahead.ReadAhead(what.source, sectors)) as source:
        source.fill()
        result = writer.run(session, disc, sectors, source, kbps, way, stage, show, wait,
                            sorted({*checks, *changes}), at_stop)
    return result, check, check.parts if check else parts


def _ask_book_type(args, out, session, drive, disc):
    if not booktype.can_be_set(disc["profile"]):
        out.say(f"Only a DVD+R can call itself something else, so that is left out for this "
                f"{mmc.short_name(disc['type'])}.")
    elif not booktype.ask_for(session, drive.vendor, disc["profile"], args.book_type == "rom"):
        out.say("This drive decides by itself what a disc calls itself, so that could not be set.")


def _write_speed_text(parts, stats):
    asked = f"{burn.in_words(parts)} asked for" if parts[0][2] else "the drive's own choice"
    return asked + (f", measured {stats['start']['x']:g}x to {stats['end']['x']:g}x" if "start" in stats else "")


def _burn_summary(record):
    stats, disc = record["burn"], record["disc"]
    if record["stopped"]:
        done = f"The burn stopped after {stats['written_mb']:,.0f} MB: {record['stopped']}."
        rewritable = disc.get("profile") in writer.ERASABLE | {writer.DVD_PLUS_RW}
        return done + (" The disc can be burned again." if rewritable else " This disc cannot be used any more.")
    text = "Burned in " if not record["simulated"] else "The simulation went well. It took "
    text += duration(sum(stats[k] or 0 for k in ("ready_s", "write_s", "close_s")))
    if "average" in stats:
        text += f", at {stats['average']['x']:g}x on average"
    if record["speed"].get("sped_up"):
        text += f". {record['speed']['sped_up']['text']}"
    if disc.get("book_type") and not record["simulated"] and disc.get("profile") in writer.PLUS_R:
        text += f". The disc calls itself a {disc['book_type']}"
    if record.get("careful"):
        text += f". {record['careful']['summary'].rstrip('.')}"
    return text + "."


def _afterwards(args, out, drive, session, record, what, sectors, save, learn_from, base):
    """Compare and scan the new disc, as far as the burn asked for it."""
    def remember(test, title, reason, **files):
        record.setdefault("after", []).append({"test": test, "title": title, "reason": reason, **files})
        save()
    if not writer.fits(session, sectors):
        message = ("The drive has to look at the disc afresh before it can be tested. Take it out, put it back, and "
                   "start the test yourself.")
        out.say(message)
        remember("verify" if args.compare else "quality", "Not tested yet", message)
        return 0
    disc = readable_disc(info.gather(session))
    disc["blocks"] = min(disc["blocks"], sectors)       # a DVD+RW is always full, with whatever was on it before
    options = argparse.Namespace(out_dir=args.out_dir, events=args.events, speed=0, cav=False, mb=0, probe_only=False,
                                 quick=args.after == "quick", retry_speed=2)

    def note(result, paths):
        verdict = result.get("grade") or result["verdict"]
        if result["test"] == "quality" and not result["stopped"]:
            learn_from(report.load(paths["json"])[1])
        remember(result["test"], verdict.get("grade") or verdict["title"], verdict["reason"],
                 json=os.path.basename(paths["json"]), html=os.path.basename(paths["html"]))

    def compare():
        out.event("next", test="verify")
        out.hint("\nComparing the new disc with what was burned")
        b = Bench(drive, disc, bench.ScsiReader(session), session, 0)
        b.end = min(b.end, what.sectors)
        return read_through(options, out, b, "verify", note, what)
    code = compare() if args.compare else 0
    if (code and args.speed != burn.AUTO) or out.stopped or args.after == "none":
        return code                                 # Auto counts the errors in any case, to learn from what went wrong
    out.event("next", test="quality")
    out.hint("\nScanning the new disc")
    burned = versus.said(versus.about(record, base + ".json"))
    if run_quality(options, out, drive, session, disc, note, burned=burned) == 2:
        remember("quality", "Not scanned", "This drive does not report error counts.")
        if not args.compare:
            out.say("So the disc is compared with what was burned instead.")
            return compare()
        return code
    found, theirs = (record.get("auto") or {}).get("verdict"), record.get("others")
    if found:
        out.say(f"{found['title']}. {found['reason']}")
        if record["auto"]["lesson"]:
            out.say(record["auto"]["lesson"])
    elif theirs:
        out.say(f"{theirs['title']}. {theirs['text']}")
    if found or theirs:
        out.event("verdict", record=record)
    return code


def cmd_writetest(args, out):
    speeds = [float(s) for s in args.speeds.split(",")] if args.speeds else None

    def each(r):
        out.event("write_speed", result=r)
        out.say(f"  {r['sustained_x']:g}x measured" + (f", drive buffer never below {r['lowest_buffer_pct']}%"
                                                       if r["lowest_buffer_pct"] is not None else "")
                if r["ok"] and r["sustained_x"] else f"  failed: {r.get('problem', 'no speed measured')}")
    _drive, session = take(args, out)
    with session, burn.awake():
        result = burn.write_test(session, disc_to_write(session), out.say, speeds, args.mb, each)
    out.event("done", result=result)
    out.say(f"Fastest speed without trouble: {result['recommended_x']:g}x" if result["recommended_x"]
            else "No speed went without trouble.")
    out.say("This only shows that the computer and drive keep up. Burn a disc and scan it to judge quality.")
    return 0
