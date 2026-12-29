# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""The burnish command.

With --events, a command prints one JSON object per line instead of text. The
Mac app is built on that stream. docs/ARCHITECTURE.md describes it.
"""

import argparse
import signal
import sys

from . import (
    VERSION,
    burn,
    pitauto,
    pitburn,
    pitdrive,
    pitforge,
    pitglyph,
    pitshare,
    scan,
    slower,
    strategies,
    switches,
    warmth,
)
from .drive import DriveError
from .output import Output


def _switches(text):
    """Their names. What HyperTuning is depends on the drive, so signs.meant() turns them into switches later."""
    try:
        switches.named(text.split(","))
    except DriveError as e:
        raise argparse.ArgumentTypeError(str(e)) from e
    return [name.strip().lower() for name in text.split(",")]


def _speeds(text):
    return [float(x) for x in text.split(",")]


def build_parser():
    p = argparse.ArgumentParser(prog="burnish", description="Burn discs, and test drives and discs, on a Mac")
    p.add_argument("--version", action="version", version=f"burnish {VERSION}")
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

    def via(c):
        c.add_argument("--via", choices=("auto", "scsi", "raw"), default="auto",
                       help="how to read: SCSI commands, or /dev/rdisk (no speed control)")

    def reads(c, part=False, retries=False):
        """A command that reads the disc from start to end, or part of it."""
        c.add_argument("--speed", type=float, default=0, help="read speed in x (default: full speed)")
        c.add_argument("--cav", action="store_true", help="constant rotation instead of constant speed")
        if part:
            c.add_argument("--mb", type=int, default=0, help="stop after this many MB")
        if retries:
            c.add_argument("--retry-speed", type=float, default=2, help="speed for retrying bad areas, 0 for no change")

    c = command("list", pitglyph.cmd_list, "list optical drives and the discs in them", device=False)
    c.add_argument("--json", action="store_true")
    c = command("info", pitglyph.cmd_info, "drive and disc details")
    c.add_argument("--json", action="store_true")
    c.add_argument("--shared", action="store_true", help="leave the disc mounted. Some details are then missing")
    c.add_argument("--timing", action="store_true", help="also time spin-up and spin-down")

    c = command("check", pitglyph.cmd_check, "try everything briefly, to see what works with a drive", saves=True)
    c.add_argument("--untested", action="store_true",
                   help="also try a jitter command nobody has confirmed. If the drive hangs, unplug it")

    c = command("settings", pitdrive.cmd_settings, "everything the drive can do, and every setting that it has")
    c.add_argument("--identify", action="store_true",
                   help="find out what its hidden burn switches do, with a blank DVD+R or DVD-R that stays blank")
    c.add_argument("--set", action="append", default=[], metavar="NAME=VALUE",
                   help="change one that the drive keeps (Plextor and Pioneer), such as powerec=off")
    c.add_argument("--blinks", metavar="SWITCH", help="the light on the drive blinks twice in a row during a burn with "
                   "this switch on, which is how a Lite-On shows HyperTuning")
    c.add_argument("--shared", action="store_true", help="leave the disc mounted. Some settings are then missing")
    c.add_argument("--out-dir", help="where to save what --identify shows (default: with those of the app)")
    c.add_argument("--json", action="store_true")
    c = command("region", pitdrive.cmd_region, "which DVD region the drive is set to")
    c.add_argument("--set", type=int, choices=range(1, 9), metavar="N", help="change it to this one, from 1 to 8. A "
                   "drive only lets that be done five times, ever")
    c.add_argument("--yes", action="store_true", help="required for --set")

    c = command("quality", pitglyph.cmd_quality,
                "error counts across the disc, with a grade, or a check of a blank one", saves=True)
    c.add_argument("--quick", action="store_true", help=f"look at {scan.PLACES} places, in minutes")
    c.add_argument("--probe-only", action="store_true", help="only check whether the drive can do this")
    c.add_argument("--speed", type=float, default=0, help="scan speed in x (default: 4 for DVD and BD, 24 for CD)")
    c.add_argument("--cav", action="store_true", help="constant rotation instead of constant speed")
    c.add_argument("--mb", type=int, default=0, help="stop after this many MB")

    c = command("benchmark", pitglyph.cmd_benchmark, "spin-up, burst, seek and transfer rate in one go", saves=True)
    via(c)
    reads(c, part=True)
    c.add_argument("--samples", type=int, default=1000, help="random seeks (default 1000)")
    c.add_argument("--strokes", type=int, default=200, help="one-third and full seeks (default 200 each)")
    c = command("transfer", pitglyph.cmd_transfer, "transfer rate from the start of the disc to the end", saves=True)
    via(c)
    reads(c, part=True)
    c = command("surface", pitglyph.cmd_transfer, "find slow and unreadable areas", saves=True)
    via(c)
    reads(c, part=True, retries=True)
    c = command("seek", pitglyph.cmd_seek, "seek times", saves=True)
    via(c)
    c.add_argument("--samples", type=int, default=1000, help="random seeks (default 1000)")
    c.add_argument("--strokes", type=int, default=200, help="one-third and full seeks (default 200 each)")
    c = command("burst", pitglyph.cmd_burst, "transfer rate from the drive's cache")
    via(c)
    c.add_argument("--block-kb", type=int, default=64, choices=(16, 32, 64))
    c.add_argument("--count", type=int, default=200, help="how many times to read it (default 200)")
    c.add_argument("--json", action="store_true")
    c = command("spin", pitglyph.cmd_spin, "spin-up and spin-down time")
    c.add_argument("--json", action="store_true")

    c = command("compare", pitglyph.cmd_compare, "lay up to four saved quality scans over each other, and say whether "
                "the last one is any better", device=False, saves=True)
    c.add_argument("scans", nargs="+", help="saved .json, .csv or .html files. With only one, it is compared with the "
                   "last one before it of that kind of disc")
    c.add_argument("--out", help="where to write the page")
    c.add_argument("--no-page", action="store_true", help="only say whether it is better")
    c = command("show", pitglyph.cmd_show, "summarise a saved result", device=False)
    c.add_argument("result")
    c = command("report", pitglyph.cmd_report, "rebuild the page of a saved result", device=False)
    c.add_argument("result")
    c.add_argument("--out")

    def on_files(name, fn, text, **kw):
        """A command about files, where naming the drive comes first and is optional."""
        c = command(name, fn, text, device=False, **kw)
        c.add_argument("--unmount", action="store_true", help="unmount the disc first if it is mounted")
        return c

    def paths_from(c):
        c.add_argument("--paths-from", metavar="FILE", help="a file with more paths, each ending in a zero byte")

    c = command("image", pitburn.cmd_image, "what is in a disc image, or on a disc made of these files", device=False)
    c.add_argument("paths", nargs="*", metavar="PATH", help="an image, or files and folders")
    paths_from(c)
    c.add_argument("--files", action="store_true", help="burn a file as it is, even if it is an image")
    c.add_argument("--name", help="what to call the disc")
    c = on_files("auto", pitauto.cmd_auto, "burn this as well as Burnish knows how to, and learn from it. Without "
                 "anything to burn: find out about the drive with a DVD-RW or DVD+RW")
    c.add_argument("what", nargs="*", metavar="PATH",
                   help="a drive if there are more than one (disk5), then an image, or files and folders")
    paths_from(c)
    c.add_argument("--files", action="store_true", help="burn a file as it is, even if it is an image")
    c.add_argument("--name", help="what to call a disc made of files")
    c.add_argument("--erase", action="store_true", help="replace what is on a rewritable disc")
    c.add_argument("--copies", type=int, default=1, help="how many discs to burn, one after the other")
    c.add_argument("--eject", action="store_true", help="open the drive when it is all done")
    c.add_argument("--no-warm-up", dest="warm_up", action="store_const", const=0, help="start right away")
    c.add_argument("--switches", type=_switches, default=(), metavar="LIST",
                   help="burn switches of the drive to always have on, such as hypertuning. By itself it has on what "
                        "has helped so far")
    c.add_argument("--without", type=_switches, default=(), metavar="LIST", help="those that it must not even try")
    c.add_argument("--warm-up-minutes", dest="warm_up", type=float, metavar="N",
                   help=f"warm the drive up for this long first (default: {warmth.MINUTES}, unless it is still warm or "
                        "does not need it)")
    c.add_argument("--mb", type=int, default=0, help=argparse.SUPPRESS)
    c.add_argument("--out-dir", help="where to save the results (default: with those of the app, where Auto looks)")
    c.add_argument("--yes", action="store_true", help="required: this writes to the disc")
    c = on_files("burn", pitburn.cmd_burn, "burn an image, or files and folders, then test the disc", saves=True)
    c.add_argument("what", nargs="*", metavar="PATH",
                   help="a drive if there are more than one (disk5), then an image, or files and folders")
    paths_from(c)
    c.add_argument("--files", action="store_true", help="burn a file as it is, even if it is an image")
    c.add_argument("--name", help="what to call a disc made of files")
    c.add_argument("--speed", type=burn.speed, default=0, metavar="X",
                   help="burn speed in x, slowest for the lowest listed or locally timed speed, "
                        "best for what earlier burns found, auto to also try whether another one is "
                        "better, or a recipe such as 4,6@500 for 4x and then 6x from 500 MB (default: the fastest for "
                        "this disc)")
    c.add_argument("--erase", action="store_true", help="replace what is on a rewritable disc")
    c.add_argument("--compare", action="store_true", help="then compare the disc with what was burned")
    c.add_argument("--after", choices=("none", "quick", "full"), default="quick",
                   help="then scan nothing, a few places, or all of it (default: quick)")
    c.add_argument("--copies", type=int, default=1, help="how many discs to burn, one after the other")
    c.add_argument("--eject", action="store_true", help="open the drive when it is all done")
    c.add_argument("--simulate", action="store_true", help="go through it with the laser on low (CD-R/RW, DVD-R/RW)")
    c.add_argument("--careful", action="store_true",
                   help="count errors on the way, and go slower if there are too many (DVD+R, DVD+RW)")
    c.add_argument("--warm-up", action="store_const", const=warmth.MINUTES,
                   help=f"warm the drive up for {warmth.MINUTES} minutes first (default: only with --speed best, if a "
                        "test has shown that it helps)")
    c.add_argument("--warm-up-minutes", dest="warm_up", type=float, metavar="N", help="the same for another time")
    c.add_argument("--no-warm-up", dest="warm_up", action="store_const", const=0,
                   help="do not, whatever a test has shown")
    c.add_argument("--switches", type=_switches, default=(), metavar="LIST",
                   help="switches of the drive to have on: " + ",".join(s.key for s in switches.SWITCHES))
    c.add_argument("--without", type=_switches, default=(), metavar="LIST",
                   help="those to leave off, even if --speed best would have them on")
    c.add_argument("--book-type", choices=("rom", "own"),
                   help="have a DVD+R call itself a DVD-ROM, or what it is (default: up to the drive)")
    c.add_argument("--layer-break", type=int, help="sectors on the first layer of a DVD+R DL (default: half)")
    c.add_argument("--no-calibrate", dest="calibrate", action="store_false",
                   help="do not have the drive set its laser before it starts")
    c.add_argument("--no-underrun-protection", dest="underrun_protection", action="store_false",
                   help="spoil the disc rather than pause if the data does not come in time")
    c.add_argument("--with", dest="tool", choices=("cdrecord", "growisofs"), help="have another program burn it")
    c.add_argument("--cdrecord-dev", help="cdrecord's own name for the drive")
    c.add_argument("--yes", action="store_true", help="required: this writes to the disc")
    c = command("build", pitburn.cmd_build, "make a disc image out of files and folders", device=False)
    c.add_argument("paths", nargs="*", metavar="PATH", help="files and folders")
    paths_from(c)
    c.add_argument("--out", "-o", required=True, metavar="IMAGE", help="where to write the image, such as disc.iso")
    c.add_argument("--name", help="what to call the disc")
    c.add_argument("--force", action="store_true", help="replace an image that is there already")
    c = on_files("copy", pitburn.cmd_copy, "copy a disc to an image", saves=True)
    c.add_argument("what", nargs="+", metavar="IMAGE",
                   help="a drive if there are more than one (disk5), then where to write the image, such as disc.iso")
    c.add_argument("--force", action="store_true", help="replace an image that is there already")
    reads(c, retries=True)
    c = on_files("verify", pitburn.cmd_verify, "compare a disc with an image", saves=True)
    c.add_argument("what", nargs="+", metavar="IMAGE",
                   help="a drive if there are more than one (disk5), then the image")
    via(c)
    reads(c, retries=True)
    c = command("erase", pitburn.cmd_erase, "erase a CD-RW or DVD-RW")
    c.add_argument("--type", choices=("quick", "fast", "full", "all"), default="quick")
    c.add_argument("--force", action="store_true", help="erase even if the disc looks blank or damaged")
    c.add_argument("--yes", action="store_true", help="required: this destroys the contents")
    c = command("close", pitburn.cmd_close, "finish a disc that some program left open, so that others can read it")
    c.add_argument("--yes", action="store_true", help="required: nothing can be added to the disc after that")
    c = on_files("sector", pitburn.cmd_sector_of, "show what is in a sector, byte by byte")
    c.add_argument("what", nargs="+", metavar="N", help="a drive if there are more than one (disk5), then the sector")
    c.add_argument("--count", type=int, default=1, help="how many of them (default 1)")
    c.add_argument("--files", action="store_true", help="also say which file it belongs to")
    c.add_argument("--out", metavar="FILE", help="save the bytes in a file, and do not show them")
    via(c)
    command("eject", pitburn.cmd_eject, "open the drive")
    c = command("writetest", pitburn.cmd_writetest, "simulate writing at each speed (needs a blank disc)")
    c.add_argument("--speeds", help="for example 2,4,8 (default: every speed the drive offers)")
    c.add_argument("--mb", type=int, default=64, help="size of each simulated write (default 64)")

    c = command("tune", pitforge.cmd_tune, "burn a test disc to find out how this drive burns it best (DVD)")
    c.add_argument("--speeds", type=_speeds, default=(), help="for example 8,6,4 (default: the four fastest)")
    c.add_argument("--try-switches", action="store_true", help="also try each burn switch of the drive, if it has any")
    c.add_argument("--erase", action="store_true", help="replace what is on a rewritable disc")
    c.add_argument("--untested", action="store_true", help="even if no saved scan shows that this drive counts errors")
    c.add_argument("--out-dir", help="where to save the result (default: with those of the app, where burns look)")
    c.add_argument("--yes", action="store_true", help="required: this uses up the disc")
    c = command("slower", pitforge.cmd_slower,
                "test lower DVD-RW speeds (simulated by default, --write-test writes real data)")
    c.add_argument("--write-test", type=int, choices=(1, 2),
                   help="really write a 400 MiB test track on a DVD-RW at the requested x, even if it may run faster")
    c.add_argument("--yes", action="store_true", help="required for a real --write-test")
    c.add_argument("--preview", action="store_true",
                   help="ask for planned speeds on a blank DVD without simulating, writing or erasing")
    c.add_argument("--erase", action="store_true", help="erase the DVD-RW first if there is something on it")
    c.add_argument("--mb", type=int, default=0,
                   help=f"how long to watch each speed for (default {slower.SECTORS // warmth.MB}, because some drives "
                        "change speed on the way)")

    c = command("warmth", pitforge.cmd_warmth,
                "find out whether this drive burns better once it is warm (DVD-RW, DVD+RW, about 3 hours)")
    c.add_argument("--rest", type=float, default=warmth.REST, metavar="N",
                   help=f"minutes until it counts as cold (default {warmth.REST})")
    c.add_argument("--minutes", type=float, default=warmth.MINUTES, metavar="N",
                   help=f"minutes of warming up (default {warmth.MINUTES})")
    c.add_argument("--mb", type=int, default=0,
                   help=f"size of each burn (default {warmth.SIZE // warmth.MB}, at least {warmth.SMALLEST})")
    c.add_argument("--speed", type=float, default=0, help="burn speed in x (default: the fastest for this disc)")
    c.add_argument("--erase", action="store_true", help="replace what is on the disc")
    c.add_argument("--untested", action="store_true", help="even if no saved scan shows that this drive counts errors")
    c.add_argument("--out-dir", help="where to save the result (default: with those of the app, where burns look)")
    c.add_argument("--yes", action="store_true", help="required: this burns the disc six times")
    c = command("strategies", pitforge.cmd_strategies, "write strategies that a Plextor PX-716, 755 or 760 has made")
    c.add_argument("--mode", choices=tuple(strategies.MODES), help="how the drive uses them. A PX-716 only knows off "
                   "and auto")
    c.add_argument("--on", type=int, metavar="N", help="use this one")
    c.add_argument("--off", type=int, metavar="N", help="do not use this one")
    c.add_argument("--delete", type=int, metavar="N", help="delete this one")
    c.add_argument("--create", choices=("quick", "full"),
                   help="have a PX-755 or PX-760 make one for the blank DVD+R or DVD-R in it. A quick one only "
                        "simulates writing. A full one uses up the disc")
    c.add_argument("--add", action="store_true", help="keep the ones that it has for this kind of disc")
    c.add_argument("--json", action="store_true")
    c.add_argument("--yes", action="store_true", help="required for --create and --delete")
    c = command("learned", pitforge.cmd_learned, "what burns have shown so far", device=False)
    c.add_argument("--dir", help="where the results are (default: with those of the app)")
    c.add_argument("--json", action="store_true")
    c = command("discs", pitauto.cmd_discs, "every disc that was burned and scanned, and how good it is", device=False)
    c.add_argument("--dir", help="where the results are (default: with those of the app)")
    command("sign-in", pitshare.cmd_sign_in, "sign in with GitHub, to see what others have found and share what you do",
            device=False)
    c = command("sign-out", pitshare.cmd_sign_out, "sign out of GitHub, and share nothing any more", device=False)
    c.add_argument("--delete", action="store_true", help="also have everything deleted that was shared from this Mac")
    c = command("share", pitshare.cmd_share, "share one saved result with everyone", device=False)
    c.add_argument("result", help="a saved test burn, warm-up test, burn or drive check")
    c.add_argument("--send", action="store_true", help="do it, instead of showing what would be shared. That takes a "
                   "sign-in")
    c = command("sharing", pitshare.cmd_sharing, "share every result by itself, or stop doing that", device=False)
    c.add_argument("what", nargs="?", choices=("on", "off", "now"), help="turn it on or off, or send what waits now")
    c = command("database", pitshare.cmd_database, "what everyone has found and shared. That takes a sign-in",
                device=False)
    c.add_argument("find", nargs="*", metavar="WORD", help="only what has these words in it, such as a maker's code")
    c.add_argument("--update", action="store_true", help="fetch the latest from GitHub first")
    c.add_argument("--update-if-old", action="store_true", help="the same, but at most once a day")
    c.add_argument("--json", action="store_true")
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
