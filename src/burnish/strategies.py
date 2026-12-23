# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Write strategies that a drive makes and keeps by itself, which Plextor calls AutoStrategy.

A write strategy is the shape of the laser's pulses for one kind of disc. Every drive has
them in its firmware. The PX-716, PX-755 and PX-760 can also work one out by trying it on a
disc, and keep up to 31 of those. The PX-716 only does that by itself, after it has burned a
disc that it does not know a few times. The other two also do it when a program asks. The
commands are the ones that QPxTool sends. Nobody has tried them on a real drive with Burnish
yet.

  E4 00 [10h + mode]      the mode, and how to change it
  E4 02                   the list, 32 bytes for each
  E4 04 [how]             make one for the disc in the drive. 1 is quick, which only simulates
                          writing, and 5 full. 2 more adds it to those there are for this disc,
                          and does not replace them
  E5 02                   turn one on or off, or delete it
"""

import re
import time

from . import mmc, writer
from .drive import DriveError

MODELS = re.compile(r"PX-7(16|55|60)")
ON_REQUEST = re.compile(r"PX-7(55|60)")
MODES = {"off": 0, "auto": 1, "forced": 4, "on": 8}
MEANINGS = {"off": "only uses those in its firmware",
            "auto": "uses its own where there is one, and makes one for a disc that it does not know",
            "forced": "makes a new one for every disc", "on": "uses its own where there is one, and makes none"}
KINDS = {0xA1: "DVD+R", 0x25: "DVD-R"}
PATIENCE = 1800             # seconds. A full one takes as long as burning a good part of the disc


def may_have_them(maker, model):
    """Whether it is worth asking a drive with this name."""
    return maker.strip().upper() == "PLEXTOR" and bool(MODELS.search(model))


def _command(session, code, *parts, alloc=0, data=b""):
    cdb = bytes([code, *parts]).ljust(9, b"\0") + (alloc or len(data)).to_bytes(2, "big") + b"\0"
    return session.do(cdb, "asking the drive about its strategies", alloc=alloc, data=data,
                      direction="out" if data else "in" if alloc else "none").data


class Strategies:
    """Those of one drive. Raises DriveError if it does not know what is meant. `on_request` is
    whether it makes one when it is asked to, and `modes` what it knows."""

    def __init__(self, session, model=""):
        self.session = session
        self.on_request = bool(ON_REQUEST.search(model))
        self.modes = tuple(MODES) if self.on_request else ("off", "auto")
        self.mode = self.ask_mode()

    def ask_mode(self, wanted=None):
        """The mode it is in now, or after changing it to this one."""
        parts = (0, 0x10 | MODES[wanted]) if wanted else ()
        data = _command(self.session, 0xE4, *parts, alloc=8)
        number = data[2] & 0x0F if len(data) > 2 else -1
        name = next((name for name, value in MODES.items() if value == number), None)
        if not name:
            raise DriveError("this drive does not say how it uses its own strategies")
        return name

    def set_mode(self, wanted):
        if wanted not in self.modes:
            raise DriveError(f"this drive only knows {' and '.join(self.modes)}")
        self.mode = self.ask_mode(wanted)
        if self.mode != wanted:
            raise DriveError(f"the drive stays on {self.mode}")

    def list(self):
        """[{"number", "disc", "code", "x", "on", "used"}]. "used" is how often."""
        count = _command(self.session, 0xE4, 2, alloc=8)[6]
        data = _command(self.session, 0xE4, 2, alloc=8 + 32 * count) if count else b""
        rows = [data[at:at + 32] for at in range(8, 8 + 32 * count, 32)]
        return [{"number": r[0], "disc": KINDS.get(r[1], f"0x{r[1]:02X}"), "x": r[18], "on": bool(r[15]),
                 "code": "".join(chr(c) if 32 < c < 127 else " " for c in r[2:14]).strip(),
                 "used": int.from_bytes(r[16:18], "big")} for r in rows if len(r) == 32]

    def _change(self, number, action):
        if number not in (s["number"] for s in self.list()):
            raise DriveError(f"there is no strategy {number} in this drive")
        _command(self.session, 0xE5, 2, data=bytes([0, 8, 2, 0, 0, 0, 1, 2, number, action]))

    def turn(self, number, on):
        self._change(number, int(on))

    def delete(self, number):
        self._change(number, 0xFF)

    def create(self, full=False, add=False, on_wait=lambda seconds: None):
        """Have the drive make one for the blank disc in it. Returns those that are new."""
        if not self.on_request:
            raise DriveError("this drive only makes strategies by itself, once it has burned a disc that it does not "
                             "know a few times")
        before = self.list()
        cdb = bytes([0xE4, 4, (5 if full else 1) | (2 if add else 0)]).ljust(12, b"\0")
        self.session.do(cdb, "making a strategy", direction="none", timeout_ms=120000)
        began = time.monotonic()
        writer.settle(self.session, "making a strategy", PATIENCE, lambda _share: on_wait(time.monotonic() - began))
        return [s for s in self.list() if s not in before]


def problem_with(disc):
    """Why no strategy can be made with this disc, or None."""
    if disc["profile"] not in (writer.DVD_PLUS_R, writer.DVD_R):
        return f"a strategy is made with a DVD+R or a DVD-R, and this is a {mmc.short_name(disc['type'])}"
    return None if disc.get("disc_status") == "blank" else "a strategy is made with a blank disc, and this one is not"


def for_disc(strategies, disc):
    """Those that are for this kind of disc."""
    def plain(code):
        return re.sub(r"[^A-Z0-9]", "", (code or "").upper())
    kind, code = mmc.short_name(disc["type"]), plain(disc.get("manufacturer_code"))
    return [s for s in strategies if s["disc"] == kind and s["code"] and code.startswith(plain(s["code"]))]
