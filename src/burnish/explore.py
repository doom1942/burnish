# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""What a drive says about itself: who made it, what it can do, and every setting that it has.

A drive keeps its settings on numbered pages, and says which bits of them a program can change. The
MMC standard describes a dozen of those pages. The others are up to the maker. That is where
HyperTuning and its like are, and where anything would be that nobody has found yet. So this
reads all of them.

It only asks, and never changes anything. switches.py has the few that are known well enough for
that. The others go into the shared database as they are: which page, and which bits. If enough
people have a drive, somebody may work out what they do, and then everyone knows.
"""

import contextlib
import re
import time

from . import info, learn, makers, mmc, signs, switches
from .drive import DriveError

STANDARD = {0x01: "reading errors", 0x03: "Mount Rainier", 0x05: "how to write", 0x07: "comparing", 0x08: "the cache",
            0x0D: "CDs", 0x0E: "sound", 0x18: "the connection", 0x19: "the connection", 0x1A: "saving power",
            0x1C: "reporting faults", 0x1D: "time limits", 0x2A: "what the drive can do"}
MAKERS = [("HL-DT-ST", "LG"), ("PLEXTOR", "Plextor"), ("PIONEER", "Pioneer"), ("BENQ", "BenQ"), ("_NEC", "NEC"),
          ("OPTIARC", "Optiarc"), ("SONY", "Sony"), ("TSSTCORP", "Toshiba Samsung"), ("MATSHITA", "Panasonic"),
          ("PLDS", "Lite-On"), ("LITE-ON", "Lite-On"), ("SLIMTYPE", "Lite-On"), ("RICOH", "Ricoh")]
# Asus, Dell, HP and others sell drives that come from someone else. The USB number tells from whom
USB = {"1c6b": "Lite-On", "152e": "LG", "093b": "Plextor", "08e4": "Pioneer", "04da": "Panasonic"}
WRITABLE = ("CD-R", "CD-RW", "DVD-R", "DVD-RW", "DVD-R DL", "DVD+R", "DVD+RW", "DVD+R DL", "DVD-RAM", "BD-R", "BD-RE")


# --------------------------------------------------------------------------
# asking

def pages(session):
    """Every page of settings, as {number: (what is on it, which bits of that a program can change)}."""
    found = [_all_at_once(session, changeable) for changeable in (False, True)]
    if min(map(len, found)) < 3:                    # some drives only hand them out one by one
        found = [_one_by_one(session, changeable, found[0]) for changeable in (False, True)]
    now, can = found
    return {number: (now[number], can.get(number, b"").ljust(len(now[number]), b"\0")[:len(now[number])])
            for number in sorted(now)}


def _all_at_once(session, changeable):
    with contextlib.suppress(DriveError, ValueError):
        r = session.insist(mmc.mode_sense(mmc.EVERY_PAGE, changeable, 4096), alloc=4096)
        return mmc.parse_mode_pages(r.data) if r.ok else {}
    return {}


def _one_by_one(session, changeable, known):
    found = dict(known) if not changeable else {}
    for number in range(mmc.EVERY_PAGE):
        with contextlib.suppress(DriveError, ValueError):
            r = session.insist(mmc.mode_sense(number, changeable), alloc=252)
            if r.ok and number not in found:
                got, contents = mmc.parse_mode_page(r.data)
                if got == number:                   # some answer with another one
                    found[number] = contents
    return found


def buffer_size(session):
    """How much the drive can hold before it has to write, in bytes, or None."""
    with contextlib.suppress(DriveError, ValueError):
        r = session.insist(mmc.read_buffer_capacity(), alloc=12)
        return mmc.parse_buffer_capacity(r.data)["size"] or None if r.ok else None
    return None


def temperature(session):
    """How warm the drive is, in degrees Celsius, or None if it does not say. The question was made for hard disks. No
    DVD drive is known to answer it, but asking does no harm."""
    with contextlib.suppress(DriveError, ValueError):
        r = session.insist(mmc.log_sense(mmc.TEMPERATURE), alloc=252)
        return mmc.parse_temperature(r.data) if r.ok else None
    return None


def made_by(drive):
    """Who really made it, as far as its name or its USB number says, or None."""
    name, number = drive.vendor.upper(), re.match(r"USB ([0-9a-f]{4}):", drive.connection or "")
    return next((maker for start, maker in MAKERS if name.startswith(start)),
                USB.get(number.group(1)) if number else None)


# --------------------------------------------------------------------------
# what is there

def not_known(found, available):
    """The settings that nobody knows: on a page of the maker's own, and with bits that can be changed. As
    [{"page", "byte", "bits", "now"}]. `available` are those that switches.py knows."""
    out = []
    for number, (now, can) in found.items():
        if number in STANDARD:
            continue
        for at, bits in enumerate(can):
            if number == switches.PAGE and available and available != switches.OWN_OFF:
                bits = 0 if at in (2, 3) else bits & ~available if at == 1 else bits        # those two only count
            if bits:
                out.append({"page": number, "byte": at, "bits": bits, "now": now[at] & bits})
    return out


def in_words(setting):
    """One of those: "page 30h, byte 2, all 8 bits"."""
    which = [str(n) for n in range(7, -1, -1) if setting["bits"] >> n & 1]
    bits = "all 8 bits" if len(which) == 8 else ("bit " if len(which) == 1 else "bits ") + learn.listed(which)
    return f"page {setting['page']:02X}h, byte {setting['byte']}, {bits}"


def look(session, drive):
    """Everything about a drive that is open, or that macOS hands questions on to."""
    details, found, set_now = info.gather(session), pages(session), switches.Switches(session)
    names = [mmc.short_name(p["name"]) for p in details["profiles"]]
    size = buffer_size(session)
    return {"drive": drive.name, "date": time.strftime("%Y-%m-%d"), "connection": drive.connection,
            "made_by": made_by(drive), "buffer_kb": size // 1024 if size else None,
            "burns": [name for name in WRITABLE if name in names],
            "features": [f["name"] for f in details["features"] if f["feature"] in mmc.FEATURES],
            "own_features": [f["feature"] for f in details["features"] if f["feature"] >= mmc.OWN_FEATURES],
            "switches": set_now.describe(signs.known(drive.name)), "not_known": not_known(found, set_now.available),
            "not_published": makers.not_published(drive.vendor),
            # What can change on the pages that all drives have is no news, and some say how it is set now instead
            "pages": [[number, len(now), "" if number in STANDARD else can.rstrip(b"\0").hex()]
                      for number, (now, can) in found.items()]}


# --------------------------------------------------------------------------
# keeping it, so that it can be shared without the drive

def keep(about, where=None):
    """Remember it with the results, unless nothing is new. Returns the file."""
    before = known(about["drive"], where) or {}
    if before and not about["buffer_kb"]:           # macOS has no way to ask for that on behalf of others
        about = {**about, "buffer_kb": before["buffer_kb"]}
    # How everything is set is not a part of it, and neither is how warm it was
    kept = {key: value for key, value in about.items()
            if key not in ("switches", "settings", "region", "regions", "temperature")}
    kept["has"] = [s["key"] for s in about["switches"]]
    if {**before, "date": ""} != {**kept, "date": ""}:
        return signs.keep(about["drive"], where, about=kept)
    return signs.keep(about["drive"], where)


def known(drive_name, where=None):
    """What the drive said the last time, or None."""
    return signs.notes(drive_name, where).get("about")
