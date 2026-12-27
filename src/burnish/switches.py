# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""The burn switches that some drives have.

Most of them are in settings page 30h. That page is the maker's own, so MMC does not describe
it, but an ASUS SDRW-08D2S-U (made by Lite-On) says itself how it works: the first byte lists
the switches it has, the second those that are on, and the same bits are the only ones that it
lets a program change.

  Bit 5         Turns automatic speed control off. Ricoh drives have it in the same place, and
                Lite-On calls it SmartBurn.
  Bits 1 to 3   Lite-On has not published these. It has three more settings for burning, which
                are HyperTuning, Online HyperTuning and OverSpeed. ImgBurn lists them in that
                order with SmartBurn last, just like the bits, and says that those three are off
                in a new drive and SmartBurn is on, which is how these bits come too. That is
                still a guess, so signs.py finds out from what the drive does.

The two bytes after them count how often the drive has stopped during a burn and picked up again,
at least on a Ricoh.

The drive cannot save the switches, so they only last until it loses power. They are put back as
they were in any case. On a finished disc, changing one makes the drive look at it afresh.

A Plextor that makes write strategies of its own has one switch here: not to use them.
strategies.py has the rest about those.
"""

import contextlib
import re
from typing import NamedTuple

from . import mmc, strategies
from .drive import DriveError

PAGE = 0x30
OWN_OFF = 0x100             # not a bit of that page


class Feature(NamedTuple):
    """Something that Lite-On sells, and that a switch without a published name can stand for."""
    name: str
    text: str


FEATURES = {
    "hypertuning": Feature("HyperTuning", "The drive works out for itself how to burn this disc, just before it "
                           "starts. Without it, the drive goes by what its firmware says about such discs."),
    "online-hypertuning": Feature("Online HyperTuning", "Now and then the drive looks at what it has just burned, and "
                                  "changes how it goes on."),
    "overspeed": Feature("OverSpeed", "The drive offers a faster speed than the disc was made for."),
}


class Switch(NamedTuple):
    key: str            # what the command line calls it
    bit: int
    name: str
    text: str
    phrase: str         # for the middle of a sentence, when it is not as usual
    maybe: str = ""     # which feature it probably is. Only signs.py can tell for certain
    turns_off: str = ""         # what goes off when it is on


SWITCHES = (
    Switch("smartburn-off", 0x20, "SmartBurn off",
           "SmartBurn has the drive slow down by itself when it runs into trouble. It is on unless you turn it off.",
           "SmartBurn off", turns_off="SmartBurn"),
    Switch("a", 0x02, "Switch A", "", "switch A on", "hypertuning"),
    Switch("b", 0x04, "Switch B", "", "switch B on", "online-hypertuning"),
    Switch("c", 0x08, "Switch C", "", "switch C on", "overspeed"),
    Switch("own-strategies-off", OWN_OFF, "Its own strategies off",
           "This drive can make write strategies of its own. Without those, it only uses the ones in its firmware.",
           "its own strategies off", turns_off="Its own strategies"),
)
KNOWN = sum(s.bit for s in SWITCHES) - OWN_OFF
UNNAMED = sum(s.bit for s in SWITCHES if s.maybe)


def named(keys):
    """The switches with these names, as bits. A feature stands for the switch that it probably is."""
    bits = 0
    for key in keys:
        found = next((s for s in SWITCHES if key.strip().lower() in (s.key, s.maybe)), None)
        if not found:
            raise DriveError(f"there is no switch called {key.strip()}. There are: "
                             + ", ".join(s.key for s in SWITCHES))
        bits |= found.bit
    return bits


def keys(bits):
    return [s.key for s in SWITCHES if s.bit & bits]


def single(bits):
    """These switches one by one."""
    return [s.bit for s in SWITCHES if s.bit & bits]


def in_words(bits):
    names = [s.phrase for s in SWITCHES if s.bit & bits]
    return " and ".join(filter(None, (", ".join(names[:-1]), names[-1]))) if names else "no switch on"


def way_name(x, bits):
    """A way of burning in words, such as "6x with switch A on"."""
    return f"{x:g}x" + (f" with {in_words(bits)}" if bits else "")


def translate(text, names):
    """The same text with the real names of the switches in it, as far as those are known: "6x with HyperTuning
    on". `names` is {"a": "HyperTuning"}. Results always say switch A, because its name may only be found later."""
    if not names:
        return text
    return re.sub(r"\b[Ss]witch ([ABC])\b", lambda m: names.get(m.group(1).lower(), m.group(0)), text)


def probably(names, bits=UNNAMED):
    """What these hidden switches of a Lite-On are likely to be, as a sentence. `names` are those that are certain."""
    guesses = [f"{s.name[0].lower()}{s.name[1:]} is probably {FEATURES[s.maybe].name}" for s in SWITCHES
               if s.maybe and s.bit & bits and s.key not in names and FEATURES[s.maybe].name not in names.values()]
    said = ", ".join(guesses[:-1]) + (" and " if guesses[1:] else "") + guesses[-1] if guesses else ""
    return f"{said[0].upper()}{said[1:]}." if said else ""


def about(switch, sign=None, taken=()):
    """What to show people about one switch: {"name", "text", ...}. `sign` is what signs.known() has about it, and
    `taken` are the features that other switches have turned out to be."""
    sign = sign or {}
    sure, maybe = FEATURES.get(sign.get("is")), FEATURES.get(switch.maybe if switch.maybe not in taken else None)
    if sure:
        name, text = sure.name, f"{sure.text} {sign['why']}"
    elif maybe:
        name = f"{switch.name}, probably {maybe.name}"
        text = f"{maybe.text} {sign.get('why') or 'Nobody has checked on this drive yet whether it really is that.'}"
    elif switch.maybe:
        name = switch.name
        text = f"It is not {FEATURES[switch.maybe].name}, as it was thought to be, because another switch is that."
    else:
        name, text = switch.name, switch.text
    return {"key": switch.key, "name": name, "text": text,
            "is": sign.get("is") if sure else switch.maybe if maybe else None,
            "sure": bool(sure) or not switch.maybe, "turns_off": switch.turns_off or None}


class Switches:
    """The switches of one drive. `available` is 0 if it has none."""

    def __init__(self, session):
        self.session = session
        self.available = self.now = self.before = 0
        self._page = b""
        self._own = None                # the strategies of a Plextor, and the mode that they were in
        self._mode = "auto"
        with contextlib.suppress(DriveError, ValueError):
            about = mmc.parse_inquiry(session.execute(mmc.INQUIRY, alloc=36).data)
            if strategies.may_have_them(about["vendor"], about["product"]):
                if not session.shared:          # macOS has no way to ask this for others, so it is taken for granted
                    self._own = strategies.Strategies(session)
                    self._mode = self._own.mode
                self.available, self.now = OWN_OFF, OWN_OFF if self._mode == "off" else 0
                self.before = self.now
                return
        with contextlib.suppress(DriveError, ValueError):
            page, mask = (self._ask(changeable) for changeable in (False, True))
            # Another maker's page 30h can be anything, so it has to look just like this one
            if len(page) == len(mask) >= 2 and page[0] and page[0] == mask[1] and not page[0] & ~KNOWN:
                self.available, self.now, self._page = page[0], page[1] & page[0], page
        self.before = self.now

    def _ask(self, changeable=False):
        r = self.session.insist(mmc.mode_sense(PAGE, changeable), alloc=252)
        number, contents = mmc.parse_mode_page(r.data) if r.ok else (PAGE, b"")
        return contents if number == PAGE else b""

    def describe(self, signs=None):
        """What to show people about each of them. `signs` is what signs.known() says about this drive."""
        found = {key: sign for key, sign in (signs or {}).items() if sign["is"]}
        return [{**about(s, (signs or {}).get(s.key), {sign["is"] for sign in found.values()}),
                 "on": bool(self.now & s.bit)} for s in SWITCHES if s.bit & self.available]

    def need(self, bits):
        """Make sure that the drive has these."""
        missing = bits & ~self.available
        if missing:
            raise DriveError("this drive has no burn switches" if not self.available else
                             f"this drive does not have everything that was asked for: {in_words(missing)}")

    def set(self, bits):
        """Have these on, and the others off. The drive may look at the disc afresh after it."""
        self.need(bits)
        if bits == self.now:
            return
        if self._own:
            self._own.set_mode("off" if bits else self._mode if self._mode != "off" else "auto")
            self.now = bits
            return
        page = self._ask() or self._page            # what else is on it may have changed
        cdb, data = mmc.mode_select(PAGE, bytes([page[0], page[1] & ~self.available | bits, *page[2:]]))
        self.session.do(cdb, "changing the drive's switches", direction="out", data=data)
        self.session.wait_ready()
        self.now = self.read()
        if self.now != bits:
            raise DriveError(f"the drive did not keep its switches: it has {in_words(self.now)}")

    def stops(self):
        """How often the drive has stopped during a burn and picked up again, or None if it does not count that.
        Whether it starts from 0 for every burn is up to the drive."""
        page = self._ask() if self.available and not self._own else b""
        return int.from_bytes(page[2:4], "big") if len(page) >= 4 else None

    def keep(self, bits):
        """Set them again if the drive has changed them by itself, as after it was given a disc."""
        self.now = self.read()
        self.set(bits)

    def read(self):
        if self._own:
            return OWN_OFF if self._own.ask_mode() == "off" else 0
        page = self._ask()
        return page[1] & self.available if len(page) > 1 else 0

    @contextlib.contextmanager
    def put_back(self):
        """Leave them as they were, whatever happens."""
        try:
            yield self
        finally:
            with contextlib.suppress(DriveError):
                self.session.wait_ready()
                self.now = self.read()          # a drive may have changed them by itself
                self.set(self.before)
