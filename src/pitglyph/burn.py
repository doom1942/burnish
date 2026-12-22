# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Erasing, burning and simulated writes, through cdrecord or growisofs."""

import re
import shutil
import subprocess
import time

from . import info, mmc
from .drive import DriveError, Session, _diskutil, list_drives, mount_points, pick_drive, release_from_macos

ERASE_TYPES = {"quick": "fast", "fast": "fast", "full": "all", "all": "all"}


def _tool(name):
    path = shutil.which(name)
    if not path:
        raise DriveError(f"{name} is not installed. It comes with "
                         f"{'cdrtools' if name == 'cdrecord' else 'dvd+rw-tools'}, for example: "
                         f"brew install {'cdrtools' if name == 'cdrecord' else 'dvd+rw-tools'}")
    return path


def cdrecord_device(drive, override=None):
    """What cdrecord calls this drive.

    It only takes a class and a number, and its versions disagree on how the
    numbers count. With one drive there is no doubt. With more, guessing could
    erase the wrong disc.
    """
    if override:
        return override
    if len(list_drives()) > 1:
        raise DriveError("more than one drive is connected, and cdrecord cannot be told reliably "
                         "which one to use. Disconnect the others, or give --cdrecord-dev yourself.")
    return f"{drive.iokit_class}/0"


def read_state(drive):
    """Disc details, leaving the drive free for cdrecord afterwards."""
    with Session(drive.selector) as session:
        details = info.gather(session)
    if not details["disc"]:
        raise DriveError(details["state"])
    return details["disc"]


def settle(drive, wait=8):
    """After the drive is released, macOS looks at the disc again and may mount
    it. Wait for that and undo it, so cdrecord can have the drive."""
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        again = next((d for d in list_drives() if d.selector == drive.selector), None)
        if again and again.bsd and mount_points(again.bsd):
            _diskutil("unmountDisk", again.bsd)
            return
        time.sleep(0.5)


def erase(name, how, unmount, say, override=None, force=False, wait=8):
    """Erase a rewritable CD or DVD-RW and check that it worked."""
    drive = pick_drive(name)
    release_from_macos(drive, unmount)
    disc = read_state(drive)
    say(f"Drive: {drive.name}\nDisc:  {disc['type']}, {disc.get('disc_status', 'state unknown')}")
    if disc["profile"] not in (0x0A, 0x13, 0x14, 0x17):
        advice = ("It is rewritten in place, so it does not need erasing."
                  if disc["profile"] in mmc.REWRITABLE else "It can only be written once.")
        raise DriveError(f"a {disc['type']} disc cannot be erased. {advice}")
    if disc.get("last_session") == "reserved/damaged":
        say("The last session is reserved or damaged. A full erase usually recovers it, "
            "a quick one may not.")
    if disc.get("disc_status") == "blank" and not force:
        say("The disc is already blank. Nothing to do.")
        return disc
    command = [_tool("cdrecord"), f"dev={cdrecord_device(drive, override)}",
               f"blank={ERASE_TYPES[how]}", *(["-force"] if force else []), "-v"]
    settle(drive, wait)
    say("Running: " + " ".join(command))
    code = subprocess.call(command)
    if code:
        raise DriveError(f"cdrecord stopped with code {code}. The disc may not be erased.")
    disc = read_state(drive)
    if disc.get("disc_status") != "blank":
        raise DriveError(f"cdrecord finished, but the drive says the disc is "
                         f"{disc.get('disc_status')}. Try a full erase.")
    say("Erased. The drive confirms the disc is blank.")
    return disc


def burn(name, iso, speed, say, unmount=False, override=None, growisofs=False):
    drive = pick_drive(name)
    release_from_macos(drive, unmount)
    if growisofs:
        if not drive.bsd:
            raise DriveError("growisofs needs the disc's name, such as disk5")
        command = ["sudo", _tool("growisofs"), "-dvd-compat", "-dvd-compat",
                   *([f"-speed={speed}"] if speed else []), "-Z", f"/dev/r{drive.bsd}={iso}"]
    else:
        command = [_tool("cdrecord"), f"dev={cdrecord_device(drive, override)}", "-dao",
                   *([f"speed={speed}"] if speed else []), "-v", iso]
    say("Running: " + " ".join(command))
    code = subprocess.call(command)
    if code:
        raise DriveError(f"the burn stopped with code {code}")


def write_test(name, say, speeds=None, megabytes=64, unmount=False, override=None, on_result=None):
    """Simulated writes at each speed the drive offers for this disc.

    The laser stays at low power, so nothing is written. That shows whether the
    computer and the drive keep up at each speed. It cannot show how good a real
    burn at that speed would be: burn one and scan it for that.
    """
    drive = pick_drive(name)
    release_from_macos(drive, unmount)
    disc = read_state(drive)
    if disc["profile"] not in mmc.DVD_DASH | {0x09, 0x0A}:
        raise DriveError(f"a {disc['type']} disc has no simulation mode, so a write test would use it "
                         "up. DVD-R, DVD-RW, CD-R and CD-RW work.")
    if disc.get("disc_status") != "blank":
        raise DriveError("a write test needs a blank disc. Nothing is written to it.")
    one_x = 176.4 if disc["kind"] == "cd" else 1385
    offered = sorted({round(kbps / one_x) for kbps in disc["write_speeds_kbps"]} - {0})
    chosen = sorted(speeds or offered)
    if not chosen:
        raise DriveError("the drive does not list its write speeds. Give some with --speeds 2,4,8")
    if offered and chosen[-1] > offered[-1]:
        say(f"This drive writes this disc at up to {offered[-1]}x, so faster requests will be capped.")
    sectors = megabytes * 512
    device, tool = cdrecord_device(drive, override), _tool("cdrecord")
    results = []
    for speed in chosen:
        say(f"Simulating {megabytes} MB at {speed}x")
        run = subprocess.run([tool, f"dev={device}", "-dummy", "-v", "gracetime=2", f"speed={speed}",
                              f"tsize={sectors}s", "-"], input=bytes(sectors * mmc.SECTOR),
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        text = run.stdout.decode("utf-8", "replace")
        average = re.search(r"Average write speed\s+([\d.]+)x", text)
        buffer = re.search(r"Min drive buffer fill was (\d+)%", text)
        used = re.search(r"at speed\s+([\d.]+)", text)
        result = {"requested_x": speed, "used_x": round(float(used.group(1))) if used else None,
                  "sustained_x": float(average.group(1)) if average else None,
                  "lowest_buffer_pct": int(buffer.group(1)) if buffer else None,
                  "ok": run.returncode == 0}
        if run.returncode:
            result["problem"] = (text.strip().splitlines() or ["no message"])[-1]
        results.append(result)
        if on_result:
            on_result(result)
    steady = [r for r in results if r["ok"] and r["sustained_x"]
              and r["sustained_x"] >= 0.9 * (r["used_x"] or r["requested_x"])
              and (r["lowest_buffer_pct"] is None or r["lowest_buffer_pct"] > 10)]
    best = max((r["used_x"] or r["requested_x"] for r in steady), default=None)
    return {"disc": disc["type"], "offered_x": offered, "results": results, "recommended_x": best}
