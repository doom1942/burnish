# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""The burn switches that some drives have.

Most of them are in settings page 30h. It is the maker's own, so MMC does not describe it. An
ASUS SDRW-08D2S-U, which
Lite-On makes, says itself how it works: the first byte lists the switches it has, the
second those that are on, and the same bits are the only ones it lets a program change.

  Bit 5         Turns automatic speed control off. Ricoh drives have it in the same place,
                and Lite-On calls it SmartBurn.
  Bits 1 to 3   Not published. Lite-On has three more settings for burning, which are
                HyperTuning, Online HyperTuning and OverSpeed. ImgBurn lists them in that
                order with SmartBurn last, like the bits, so that is the best guess.

The drive cannot save them, so they only last until it loses power. They are put back as
they were in any case. On a finished disc, changing one makes the drive look at it afresh.

A Plextor that makes write strategies of its own has one switch here: not to use them.
strategies.py has the rest about those.
"""

import contextlib
from typing import NamedTuple

from . import mmc, strategies
from .drive import DriveError

PAGE = 0x30
OWN_OFF = 0x100             # not a bit of that page


class Switch(NamedTuple):
    key: str            # what the command line calls it
    bit: int
    name: str           # with what it may be, if that is not certain
    text: str
    phrase: str         # for the middle of a sentence, when it is not as usual


SWITCHES = (
    Switch("smartburn-off", 0x20, "SmartBurn off",
           "SmartBurn has the drive slow down by itself when it runs into trouble. It is on unless you turn it off.",
           "SmartBurn off"),
    Switch("a", 0x02, "Switch A (HyperTuning?)",
           "Not documented. Probably HyperTuning: the drive works out how to burn this disc before it starts.",
           "switch A on"),
    Switch("b", 0x04, "Switch B (Online HyperTuning?)",
           "Not documented. Probably Online HyperTuning: the drive goes on adjusting that while it burns.",
           "switch B on"),
    Switch("c", 0x08, "Switch C (OverSpeed?)",
           "Not documented. Probably OverSpeed: the drive offers faster speeds than the disc was made for.",
           "switch C on"),
    Switch("own-strategies-off", OWN_OFF, "Its own strategies off",
           "This drive can make write strategies of its own. With this, it only uses those in its firmware.",
           "its own strategies off"),
)
KNOWN = sum(s.bit for s in SWITCHES) - OWN_OFF


def named(keys):
    """The switches with these names, as bits."""
    bits = 0
    for key in keys:
        found = next((s for s in SWITCHES if s.key == key.strip().lower()), None)
        if not found:
            raise DriveError(f"there is no switch called {key.strip()}. There are: "
                             + ", ".join(s.key for s in SWITCHES))
        bits |= found.bit
    return bits


def keys(bits):
    return [s.key for s in SWITCHES if s.bit & bits]


def in_words(bits):
    names = [s.phrase for s in SWITCHES if s.bit & bits]
    return " and ".join(filter(None, (", ".join(names[:-1]), names[-1]))) if names else "no switch on"


def way_name(x, bits):
    """A way of burning in words, such as "6x with switch A on"."""
    return f"{x:g}x" + (f" with {in_words(bits)}" if bits else "")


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

    def describe(self):
        return [{"key": s.key, "name": s.name, "text": s.text, "on": bool(self.now & s.bit)}
                for s in SWITCHES if s.bit & self.available]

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
        cdb, data = mmc.mode_select(PAGE, bytes([self._page[0], self._page[1] & ~self.available | bits,
                                                 *self._page[2:]]))
        self.session.do(cdb, "changing the drive's switches", direction="out", data=data)
        self.session.wait_ready()
        self.now = self.read()
        if self.now != bits:
            raise DriveError(f"the drive did not keep its switches: it has {in_words(self.now)}")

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
