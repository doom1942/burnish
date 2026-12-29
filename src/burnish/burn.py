# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Around a burn: whether it fits, how fast it can go, and simulated writes.

writer.py does the work. cdrecord and growisofs can still do it instead, for discs that
writer.py does not cover.
"""

import contextlib
import os
import shutil
import subprocess

from . import learn, mmc, writer
from .drive import DriveError, list_drives, release_from_macos

# --------------------------------------------------------------------------
# before burning

BEST = -1.0             # a speed: what earlier burns found
AUTO = -2.0             # the same, and trying now and then whether another one is even better
SLOWEST = -3.0          # the slowest listed or locally timed speed for this disc
MB = 512                # sectors
SHORTEST = 64 * MB      # of a part of a burn that is worth its own speed


def speed(text):
    """What can be given as a burn speed: a number, "best", "auto", "slowest", or a number for each part, such
    as 4,6@500,8@2000. That is 4x, 6x from 500 MB on and 8x from 2,000 MB on, and it comes back as
    [(first sector, x)]. These are millions of bytes, as in what people get to see."""
    named = {"auto": AUTO, "best": BEST, "slowest": SLOWEST}
    if text in named:
        return named[text]
    first, *others = text.split(",")
    if not others:
        return float(first)
    parts = [(0, float(first))]
    for part in others:
        x, at = part.split("@")
        parts.append((round(float(at) * MB * 1e6 / 2 ** 20), float(x)))
        if parts[-1][0] <= parts[-2][0]:
            raise ValueError("the parts are not in order")
    return parts


def pick_speed(disc, x):
    """The speed to ask for, as (kB/s, x): the fastest one on offer that is not over x, or
    simply the fastest if x is 0."""
    if x == SLOWEST:
        slowest = writer.slowest_speed(disc)
        if not slowest:
            raise DriveError("the drive did not give a minimum write speed for this disc")
        return slowest[1], slowest[0]
    offered = writer.offered_speeds(disc)
    if not offered:
        return (round(x * writer.one_x(disc["kind"])), x) if x else (0xFFFF, None)
    speed, kbps = next((o for o in offered if o[0] <= x + 0.05), offered[-1]) if x else offered[0]
    return kbps, speed


def parts_of(disc, speed, sectors):
    """A speed, or one for each part, as [(first sector, kB/s, x)] for a burn of this size."""
    out = []
    for start, x in speed if isinstance(speed, list) else [(0, speed)]:
        kbps, used = pick_speed(disc, x)
        start = start // MB * MB
        if out and (used == out[-1][2] or sectors - start < SHORTEST or start - out[-1][0] < SHORTEST):
            continue
        out.append((start, kbps, used))
    return out


def manual_parts(disc, speed, sectors, simulate=False):
    """A numeric DVD speed is an upper limit. Never round a manual request up to the drive's minimum."""
    offered = writer.offered_speeds(disc)
    if disc["kind"] == "dvd" and offered:
        least = offered[-1][0]
        for start, x in speed if isinstance(speed, list) else [(0, speed)]:
            if start < sectors and 0 < x < least - 0.05:
                if simulate and not isinstance(speed, list):
                    return [(0, round(x * writer.one_x("dvd")), x)]
                advice = "Choose slowest to use it"
                if disc["profile"] in (writer.DVD_RW, writer.DVD_RW_FORMATTED) and x in (1, 2):
                    advice += f", or test for {x:g}x with a blank DVD-RW"
                raise DriveError(f"the slowest available speed for this disc is {least:g}x. {advice}")
    return parts_of(disc, speed, sectors)


def in_words(parts):
    """The speeds of a burn: "6x", or "8x up to 2.45 GB, then 6x". If there are a lot, only which."""
    if len(parts) > 4:
        return "parts at " + learn.listed([f"{x:g}x" for x in sorted({x for _at, _kbps, x in parts}, reverse=True)])
    said = [f"{x:g}x up to {mmc.size_text(end[0])}" for (_at, _kbps, x), end in zip(parts, parts[1:])]
    return ", then ".join([*said, f"{parts[-1][2]:g}x"]) if parts[-1][2] else ""


class HasContent(DriveError):
    """There is something on the disc, and nobody has said that it can go."""


def ready(disc, sectors, may_erase, simulate=False):
    """Check that this many sectors can go on this disc. Returns writer.target()."""
    target, name = writer.target(disc), mmc.short_name(disc["type"])
    if target["problem"]:
        raise DriveError(target["problem"])
    if simulate and not target["simulates"]:
        raise DriveError(f"a {name} has no simulation mode, so it would really be written")
    if simulate and target["replaces"]:
        raise DriveError(f"a simulation needs a blank disc, and this {name} has something on it. Erase it first")
    if target["replaces"] and not may_erase:
        raise HasContent(f"this {name} already has something on it")
    if target["room"] and sectors > target["room"]:
        raise DriveError(f"the image is {mmc.size_text(sectors)}, and this {name} has room for "
                         f"{mmc.size_text(target['room'])}")
    return target


@contextlib.contextmanager
def awake():
    """Keep a Mac from going to sleep for as long as this lasts."""
    tool = shutil.which("caffeinate")
    process = subprocess.Popen([tool, "-dims", "-w", str(os.getpid())], stdout=subprocess.DEVNULL) if tool else None
    try:
        yield
    finally:
        if process:
            process.terminate()
            process.wait()


# --------------------------------------------------------------------------
# simulated writes

def write_test(session, disc, say, speeds=None, megabytes=64, on_result=None):
    """Simulated writes at each speed the drive offers for this disc.

    The laser stays at low power, so nothing is written. That shows whether the
    computer and the drive keep up at each speed. It cannot show how good a real
    burn at that speed would be: burn one and scan it for that.
    """
    if disc["profile"] not in writer.IN_ONE_GO:
        raise DriveError(f"a {mmc.short_name(disc['type'])} has no simulation mode, so a write test would use it "
                         "up. DVD-R, DVD-RW, CD-R and CD-RW work.")
    if disc.get("disc_status") != "blank":
        raise DriveError("a write test needs a blank disc. Nothing is written to it.")
    offered = [x for x, _kbps in reversed(writer.offered_speeds(disc))]
    chosen = sorted(speeds or offered)
    if not chosen:
        raise DriveError("the drive does not list its write speeds. Give some with --speeds 2,4,8")
    if offered and chosen[-1] > offered[-1]:
        say(f"This drive writes this disc at up to {offered[-1]:g}x, so faster requests will be capped.")
    sectors = min(megabytes * 512, (disc.get("room") or 1 << 30) // mmc.ECC * mmc.ECC)
    results = []
    for speed in chosen:
        kbps, used = pick_speed(disc, speed)
        if disc["kind"] == "dvd" and 0 < speed < used - 0.05:
            kbps, used = round(speed * writer.one_x("dvd")), speed
        say(f"Simulating {megabytes} MB at {speed:g}x")
        burn = writer.run(session, disc, sectors, lambda _sector, count: bytes(count * mmc.SECTOR), kbps,
                          writer.Way(simulate=True))
        stats = writer.stats_of(burn, disc["kind"])
        result = {"requested_x": speed, "used_x": used, "sustained_x": stats.get("average", {}).get("x"),
                  "lowest_buffer_pct": stats["lowest_buffer_pct"], "ok": not burn.stopped}
        if burn.stopped:
            result["problem"] = burn.stopped
        results.append(result)
        if on_result:
            on_result(result)
    # A drive that turns at one speed starts at 40% of what it reaches at the edge
    steady = [r["used_x"] for r in results if r["ok"] and r["sustained_x"] and r["sustained_x"] >= 0.4 * r["used_x"]
              and (not offered or r["used_x"] in offered)
              and (r["lowest_buffer_pct"] is None or r["lowest_buffer_pct"] > 5)]
    return {"disc": disc["type"], "offered_x": offered, "results": results, "recommended_x": max(steady, default=None)}


# --------------------------------------------------------------------------
# other programs

def _tool(name):
    path = shutil.which(name)
    if not path:
        package = "cdrtools" if name == "cdrecord" else "dvd+rw-tools"
        raise DriveError(f"{name} is not installed. It comes with {package}, for example: brew install {package}")
    return path


def cdrecord_device(drive, override=None):
    """What cdrecord calls this drive.

    It only takes a class and a number, and its versions disagree on how the
    numbers count. With one drive there is no doubt. With more, guessing could
    use up the wrong disc.
    """
    if override:
        return override
    if len(list_drives()) > 1:
        raise DriveError("more than one drive is connected, and cdrecord cannot be told reliably "
                         "which one to use. Disconnect the others, or give --cdrecord-dev yourself.")
    return f"{drive.iokit_class}/0"


def burn_with(tool, drive, path, speed, say, unmount=False, override=None):
    """Have cdrecord or growisofs do it."""
    release_from_macos(drive, unmount)
    if tool == "growisofs":
        if not drive.bsd:
            raise DriveError("growisofs needs the disc's name, such as disk5")
        command = ["sudo", _tool("growisofs"), "-dvd-compat", "-dvd-compat",
                   *([f"-speed={speed:g}"] if speed else []), "-Z", f"/dev/r{drive.bsd}={path}"]
    else:
        command = [_tool("cdrecord"), f"dev={cdrecord_device(drive, override)}", "-dao",
                   *([f"speed={speed:g}"] if speed else []), "-v", path]
    say("Running: " + " ".join(command))
    code = subprocess.call(command)
    if code:
        raise DriveError(f"the burn stopped with code {code}")
