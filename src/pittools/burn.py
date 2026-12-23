# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Disc images, and burning them: what can go on a disc, and how fast.

writer.py does the work. cdrecord and growisofs can still do it instead, for discs that
writer.py does not cover.
"""

import contextlib
import os
import shutil
import subprocess

from . import files, mmc, writer
from .drive import DriveError, list_drives, release_from_macos

# --------------------------------------------------------------------------
# images

OTHER_KINDS = {".cue", ".toc", ".nrg", ".mds", ".mdf", ".ccd", ".cdi", ".b5t", ".b6t", ".isz",
               ".zip", ".rar", ".7z", ".gz", ".bz2", ".xz"}


def _apple(f, size):
    """What Apple's own file systems and partition maps start with."""
    f.seek(0)
    start = f.read(4096)
    return start[:2] == b"ER" or start[512:520] == b"EFI PART" or start[1024:1026] in (b"H+", b"HX", b"BD")


def describe(path):
    """An image, with what is on it: {"name", "size", "sectors", "label", "system", "count",
    "note"}. Raises DriveError if burning it would only waste a disc."""
    name = os.path.basename(path)
    if os.path.isdir(path):
        raise DriveError(f"{name} is a folder. Pit Tools burns disc images. To make one from a folder, run: "
                         "hdiutil makehybrid -udf -iso -joliet -o IMAGE.iso FOLDER")
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            return _describe(f, name, size)
    except OSError as e:
        raise DriveError(f"{name} could not be opened: {e.strerror}") from e


def _describe(f, name, size):
    ending = os.path.splitext(name)[1].lower()
    if not size:
        raise DriveError(f"{name} is empty")
    f.seek(max(0, size - 512))
    if f.read(4) == b"koly":
        raise DriveError(f"{name} is a compressed Mac disk image, and nothing could read a disc of it. Turn it into a "
                         "plain one first: hdiutil convert IMAGE.dmg -format UDTO -o IMAGE")
    f.seek(0)
    if f.read(12) == b"\0" + b"\xff" * 10 + b"\0":
        raise DriveError(f"{name} is a raw CD image, with 2,352 bytes in every sector. Pit Tools burns plain images, "
                         "with 2,048. Convert it to an .iso first.")
    tree = files.read_tree(files.ImageReader(f), -(-size // mmc.SECTOR))
    if not tree and ending in OTHER_KINDS:
        raise DriveError(f"{name} is not a plain disc image. Pit Tools burns .iso, .cdr, .img and .dmg images "
                         "that are not compressed.")
    known = tree or _apple(f, size)
    return {"name": name, "size": size, "sectors": -(-size // mmc.SECTOR),
            "label": tree.label if tree else "", "system": tree.system if tree else "",
            "count": len(tree.files) if tree else None,
            "note": None if known else "Pit Tools does not recognise what is in this file. If it is not a disc "
                                       "image, the disc will not be readable."}


def source_of(f):
    """Hands out an image sector by sector, filled up with zeros at the end."""
    def source(sector, count):
        f.seek(sector * mmc.SECTOR)
        return f.read(count * mmc.SECTOR).ljust(count * mmc.SECTOR, b"\0")
    return source


# --------------------------------------------------------------------------
# before burning

def pick_speed(disc, x):
    """The speed to ask for, as (kB/s, x): the fastest one on offer that is not over x, or
    simply the fastest if x is 0."""
    offered = writer.offered_speeds(disc)
    if not offered:
        return (round(x * writer.one_x(disc["kind"])), x) if x else (0xFFFF, None)
    speed, kbps = next((o for o in offered if o[0] <= x + 0.05), offered[-1]) if x else offered[0]
    return kbps, speed


class HasContent(DriveError):
    """There is something on the disc, and nobody has said that it can go."""


def ready(disc, sectors, may_erase):
    """Check that this many sectors can go on this disc. Returns writer.target()."""
    target, name = writer.target(disc), mmc.short_name(disc["type"])
    if target["problem"]:
        raise DriveError(target["problem"])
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
        say(f"Simulating {megabytes} MB at {speed:g}x")
        burn = writer.run(session, disc, sectors, lambda _sector, count: bytes(count * mmc.SECTOR), kbps, simulate=True)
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
