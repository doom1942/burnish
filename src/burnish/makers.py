# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Settings that only some makers have, such as Plextor's PoweRec or Pioneer's quiet mode.

The makers never published the commands for these, but others have worked them out and written
them down. The ones for Plextor are in both cdrecord and QPxTool, which agree. The ones for
Pioneer are in OptiScan and partly in QPxTool. What is here was written anew from those facts.
Nobody has tried it on a real drive with Burnish yet, so nothing is taken for granted: a setting
is only offered if the drive answers when it is asked about it, and after every change the drive
is asked again.

The drives keep most of these without power, so unlike the burn switches (switches.py) they stay
as they are until someone changes them back.

What is missing: BenQ (SolidBurn, WOPC, OverSpeed), Samsung (Magic Speed), and having a Lite-On
forget what it has learned about discs. Programs for Windows can do those, but nobody seems to
have written down how, and trying commands out on someone's drive could break it.
"""

import contextlib
from typing import Callable, NamedTuple

from .drive import DriveError

ON_OFF = (("off", "Off"), ("on", "On"))
NOT_PUBLISHED = {
    "BENQ": "SolidBurn, WOPC and OverSpeed", "PHILIPS": "SolidBurn, WOPC and OverSpeed", "TSSTCORP": "Magic Speed"}


class Setting(NamedTuple):
    key: str            # what the command line calls it
    name: str
    text: str
    choices: tuple      # of (value, what it is called)
    read: Callable      # returns one of these values, or None if the drive does not say
    write: Callable     # takes one of them

    def set(self, value):
        """Change it, and make sure that the drive did."""
        if value not in (v for v, _name in self.choices):
            raise DriveError(f"{self.name} can be " + ", ".join(v for v, _name in self.choices))
        self.write(value)
        now = self.read()
        if now != value:
            raise DriveError(f"the drive did not take that. {self.name} is still {now or 'as it was'}")

    def describe(self):
        return {"key": self.key, "name": self.name, "text": self.text, "choices": [list(c) for c in self.choices],
                "now": self.read()}


# --------------------------------------------------------------------------
# Plextor

POWER = {**{f"+{n}": n for n in range(1, 5)}, "0": 0, **{f"-{n}": 0x80 | n for n in range(1, 5)}}
ROOM = {"0.6": 0x83, "0.7": 0x82, "0.8": 0x81, "0.9": 0x84, "off": 0, "1.1": 4, "1.2": 1, "1.3": 2, "1.4": 3}


def _plextor(session):
    """Commands E9h and EDh. The first one asks for a mode by its number, or sets it with 10h in the second byte."""
    def ask(mode, *parts):
        r = session.insist(bytes([0xE9, 0, mode, *parts]).ljust(9, b"\0") + b"\0\x08\0", alloc=8)
        return r.data if r.ok and len(r.data) == 8 else None

    def tell(mode, *values):
        session.do(bytes([0xE9, 0x10, mode, *values]).ljust(12, b"\0"), "changing the drive's "
                                                                        "settings", direction="none")

    def name_of(table, value):
        return next((name for name, v in table.items() if v == value), None)

    def recommended():
        r = session.insist(b"\xED".ljust(9, b"\0") + b"\x08\0\0", alloc=8)
        return r.data if r.ok and len(r.data) == 8 else None

    def speed_read():
        data = ask(0xBB)
        return None if data is None else "on" if data[2] & 1 else "off"

    def varirec(kind):
        """How much laser power, for one kind of disc. The write strategy next to it stays as it is."""
        def state():
            return ask(2, 2 | kind)

        def read():
            data = state()
            return None if data is None else name_of(POWER, data[3]) if data[2] else "off"

        def write(value):
            tell(2, kind | (0 if value == "off" else 2), POWER.get(value, 0), state()[5])
        return read, write

    def powerec(value):
        session.do(bytes([0xED, 0x10 | (value == "on")]).ljust(12, b"\0"), "changing the drive's "
                                                                           "settings", direction="none")
    levels = (("off", "Off"), *((v, f"{v} power" if v != "0" else "Usual power") for v in sorted(POWER, key=int)))
    return [
        Setting("powerec", "PoweRec", "The drive picks the speed that it thinks a disc can take, which can be slower "
                "than the one that you ask for.", ON_OFF,
                lambda: None if recommended() is None else "on" if recommended()[2] & 1 else "off", powerec),
        Setting("varirec-dvd", "VariRec for DVDs", "Burns DVDs with a little more or less laser power than "
                                                   "usual.", levels,
                *varirec(0x10)),
        Setting("varirec-cd", "VariRec for CDs", "The same for CDs.", levels, *varirec(0)),
        Setting("gigarec", "GigaRec", "Puts more or less than usual on a CD-R. Less can make it easier to read, and "
                "with more than usual some players give up. It only lasts until the disc comes out.",
                tuple((v, "Off" if v == "off" else f"{v} times as much") for v in ROOM),
                lambda: None if ask(4) is None else name_of(ROOM, ask(4)[3]), lambda value: tell(4, 0, ROOM[value])),
        Setting("speedread", "SpeedRead", "Reads DVD-Videos at full speed. Without it the drive slows down for them, "
                "so that it is quieter.", ON_OFF, speed_read, lambda value: tell(0xBB, int(value == "on"))),
    ]


# --------------------------------------------------------------------------
# Pioneer

QUIET = {"standard": 0, "performance": 1, "quiet": 2}
PURE_READ = {"off": (0, 0, 0), "master": (1, 8, 64), "perfect": (1, 254, 1)}
DVD_SPEED = {"usual": 0, "optimal": 2}
UNKNOWN = 0xFF              # what a Pioneer says about something that it does not have


def _pioneer(session):
    """Everything about it is in buffer F4h. Changes go into buffer FAh, with a number for what is meant."""
    def about():
        for how in (2, 1):                          # older drives only know the second one
            r = session.insist(bytes([0x3C, how, 0xF4, 0, 0, 0, 0, 1, 0, 0]), alloc=256)
            if r.ok and len(r.data) == 256 and any(r.data):
                return r.data
        return bytes([UNKNOWN]) * 256

    def tell(number, *values):
        session.do(bytes([0x3B, 1, 0xFA, 0, 0, 0, 0, 1, 0, 0]), "changing the drive's settings", direction="out",
                   data=bytes([number, *values]).ljust(256, b"\0"))

    def quiet(value):
        # A part of asking for full speed: C0h is to keep it without power
        session.do(bytes([0xBB, 0, 0xFF, 0xFF, 0xFF, 0xFF, 0, 0, 0, 0, 0xC0 | QUIET[value], 0]),
                   "changing the drive's settings", direction="none")

    def switch(number, at):
        def read():
            return {0: "off", 1: "on"}.get(about()[at])
        return read, lambda value: tell(number, 0, int(value == "on"), 1)

    def pure_read():
        now = about()
        return "off" if not now[4] else "perfect" if now[5] == 254 else "master"
    has, found = about(), []
    modern = has[43] == 1
    if has[2] != UNKNOWN:
        found.append(Setting("quiet", "Quiet mode", "Quiet keeps the drive slow, performance keeps it fast, and with "
                             "the standard the drive decides.",
                             tuple((v, v.capitalize()) for v in QUIET),
                             lambda: next((v for v, n in QUIET.items() if n == about()[2]), None), quiet))
    if modern and has[10] == 1:
        found.append(Setting("dvd-speed", "Optimal writing speed for DVDs", "The drive looks at the disc and picks the "
                             "speed that burns it best, which can be a lot slower than the one that you ask for.",
                             (("usual", "Off"), ("optimal", "On")),
                             lambda: next((v for v, n in DVD_SPEED.items() if n == about()[13]), None),
                             # what it does with Blu-ray discs comes with it, and stays as it is
                             lambda value: tell(9, 0, about()[11], DVD_SPEED[value], 1)))
    if modern and has[9] not in (0, UNKNOWN):
        found.append(Setting("pureread", "PureRead", "What the drive does about a place on an audio CD that it cannot "
                             "read. Master fills it in after a few tries. Perfect tries harder, and then says that it "
                             "cannot.",
                             tuple((v, v.capitalize()) for v in PURE_READ), pure_read,
                             lambda value: tell(1, 0x80, *PURE_READ[value], 1, int(about()[28] == 1))))
    if modern and has[16] == 1:
        found.append(Setting("low-peak", "Peak power reducer", "Draws less current at once, for a drive that a weak "
                             "USB port cannot feed.", ON_OFF, *switch(10, 17)))
    if modern and has[20] != UNKNOWN:
        found.append(Setting("soft-tray", "Smooth tray", "Opens and closes more gently.", ON_OFF, *switch(11, 20)))
    if modern and has[24] != UNKNOWN:
        found.append(Setting("light-off", "Light off", "The light on the front stays dark.", ON_OFF, *switch(12, 24)))
    return found


# --------------------------------------------------------------------------

def has_some(vendor):
    """Whether drives with this name have settings that they keep."""
    return vendor.strip().upper() in ("PLEXTOR", "PIONEER")


def settings(session, vendor):
    """The settings of this drive that can be changed and that the burn switches do not cover."""
    if not has_some(vendor) or session.shared:          # macOS has no way to ask for these on behalf of others
        return []
    find = _plextor if vendor.strip().upper() == "PLEXTOR" else _pioneer
    found = []
    with contextlib.suppress(DriveError):
        for setting in find(session):
            with contextlib.suppress(DriveError, IndexError):
                if setting.read() is not None:
                    found.append(setting)
    return found


def not_published(vendor):
    """What this maker's own program can set, but nobody has said how, or None."""
    return NOT_PUBLISHED.get(vendor.strip().upper())


def change(session, vendor, wanted):
    """Change these settings: [(key, value)]."""
    there = {s.key: s for s in settings(session, vendor)}
    for key, _value in wanted:
        if key not in there:
            raise DriveError(f"this drive has no setting called {key}" + (
                ". There are: " + ", ".join(there) if there else ""))
    for key, value in wanted:
        there[key].set(value)
