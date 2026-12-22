# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""How each family of drives reports the errors it corrects.

MMC has no command for this, so every chipset maker added one. The formats were
learned by reading QPxTool, which is under the GPL. This code was written
separately. docs/drives.md says which of them have run on a real drive.
"""

import contextlib
import struct
import time

from . import mmc
from .drive import DriveError, NoAnswer


class NotSupported(DriveError):
    """No driver gets error counts from this drive."""


class NoReading(DriveError):
    """The drive answered, but not with error counts. `damage` is True if the
    disc is to blame, so that a scan can go on after the place."""

    def __init__(self, why, damage=False):
        super().__init__(why)
        self.damage = damage


def _ask(session, cdb, size=0, data=b""):
    """Send one command and return the reply."""
    r = session.execute(bytes(cdb), alloc=size, data=data,
                        direction="out" if data else "in" if size else "none")
    if not r.ok:
        raise NoReading(r.why, damage=r.sense_key == 0x03)
    if len(r.data) < size:
        raise NoReading(f"unexpected reply: {r.data.hex() or 'empty'}")
    return r.data


def _bcd(byte):
    return (byte >> 4) * 10 + (byte & 0x0F)


def _frames(minute, second, frame):
    """A CD position as a sector number."""
    if second > 59 or frame > 74:
        raise NoReading(f"unexpected position: {minute}:{second}:{frame}")
    return (minute * 60 + second) * 75 + frame


class Driver:
    name = ""
    makers = ()     # names in the drive's vendor field. None means any drive
    kinds = ()      # discs it handles: "cd", "dvd", "bd"

    def __init__(self, kind, blocks):
        self.kind, self.blocks = kind, blocks       # sectors on the disc

    def start(self, session):
        """Get ready to read from the first sector."""
        self.move(session, 0)

    def set_speed(self, session, x, cav=False):
        """Ask for a read speed. False if the drive refused."""
        return session.set_read_speed(round(x * self.kind.command_kbps_1x), self.blocks - 1, cav)

    def move(self, session, sector):
        """Go on from another sector."""
        session.do(mmc.seek(sector), "moving the laser", direction="none")

    def read(self, session, sector):
        """One reading: (sector, first-stage errors, second-stage errors).
        `sector` is the next one wanted. Drives that keep count ignore it."""
        raise NotImplementedError

    def stop(self, session):
        """Put the drive back to normal."""


class MediaTek(Driver):
    """Lite-On drives, and many others built on MediaTek chips.

    F3 0E reads one interval. The reply is its position (4 bytes) and two counts
    (2 bytes each), big-endian. Byte 8 is the interval in sectors on DVDs, and
    zero on other discs. On CDs the position is minutes, seconds and frames.
    """
    name = "Lite-On / MediaTek"
    makers = None
    kinds = ("dvd", "cd", "bd")

    def read(self, session, sector):
        dvd = self.kind.key == "dvd"
        return self.decode(_ask(session, [0xF3, 0x0E, 0, 0, 0, 0, 0, 0, self.kind.step if dvd else 0, 0, 0, 0], 16))

    def decode(self, data):
        sector, first, second = struct.unpack(">IHH", data[:8])
        return _frames(*data[1:4]) if self.kind.key == "cd" else sector, first, second


class LG(MediaTek):
    """LG drives. Some answer F3 0E as they are. Others only do in a test mode, which
    F8 0F switches on and off, and need a few seconds to settle in it."""
    name = "LG"
    makers = ("HL-DT-ST",)
    settle = 7      # seconds
    switched = False

    def _switch(self, session):
        _ask(session, [0xF8, 0x0F, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0])
        self.switched = not self.switched

    def start(self, session):
        super().start(session)
        try:
            self.read(session, 0)
        except NoReading as e:
            if not e.damage:
                self._switch(session)
                time.sleep(self.settle)
        super().start(session)

    def stop(self, session):
        if self.switched:
            self._switch(session)


class NEC(MediaTek):
    """NEC and Optiarc drives. The reply is laid out as above. F3 01 starts, F3 02
    sets the interval, F3 03 reads one and F3 0F ends. The interval is in sectors
    on CDs and in ECC blocks on DVDs."""
    name = "NEC / Optiarc"
    makers = ("NEC", "_NEC", "OPTIARC")
    kinds = ("dvd", "cd")

    def _command(self, session, number, interval=0, size=0):
        return _ask(session, [0xF3, number, 0, 0, 0, 0, 0, 0, interval, 0, 0, 0], size)

    def start(self, session):
        super().start(session)
        self._command(session, 0x01)
        self._command(session, 0x02, interval=75 if self.kind.key == "cd" else 1)

    def read(self, session, sector):
        return self.decode(self._command(session, 0x03, size=8))

    def stop(self, session):
        self._command(session, 0x0F, size=8)


class Asus(Driver):
    """Drives that ASUS made itself. A MODE SENSE that carries the letters AS gets
    a reading. The counts are little-endian. A CD moves on by itself. On a DVD the
    laser has to be sent to each place."""
    name = "ASUS"
    makers = ("ASUS",)
    kinds = ("dvd", "cd")

    def _command(self, session, number, size=0):
        return _ask(session, [0x5A, 0, 0x38, 0x41, 0x53, 0x10, 0, 0, 0, number], size)

    def start(self, session):
        if self._command(session, 4, size=20)[:4] != b"ASUS":
            raise NoReading("not one of these drives")
        self._command(session, 1)
        super().start(session)

    def read(self, session, sector):
        if self.kind.key == "dvd":
            self.move(session, sector)
        data = self._command(session, 0, size=8)
        first, second = struct.unpack("<HH", data[:4])
        return sector if self.kind.key == "dvd" else _frames(*data[5:8]), first, second

    def stop(self, session):
        self._command(session, 2)


class Plextor(Driver):
    """Plextor drives up to the PX-716. EA 15 starts counting, and EA 16 returns
    what was counted while the computer read the disc. EA 17 ends. Later models
    want a password first, and refuse."""
    name = "Plextor"
    makers = ("PLEXTOR",)
    kinds = ("dvd", "cd")

    def start(self, session):
        cd = self.kind.key == "cd"
        _ask(session, [0xEA, 0x15, 0, 0x01, 0, 0, 0, 0, 0 if cd else 1, 0x02 if cd else 0x12, 0, 0])

    def move(self, session, sector):
        pass            # each reading says where it is

    def read(self, session, sector):
        cd, until, problem = self.kind.key == "cd", min(sector + self.kind.step, self.blocks), None
        try:
            if cd:
                for at in range(sector, until, 15):
                    count = min(15, until - at)
                    _ask(session, mmc.read_cd(at, count), count * mmc.CD_SECTOR)
            else:
                _ask(session, mmc.read_10(sector, until - sector), (until - sector) * mmc.SECTOR)
        except NoReading as e:
            problem = e
        # Asking also starts the next count from zero, so it is done either way
        size = 0x1A if cd else 0x34
        data = _ask(session, [0xEA, 0x16, int(cd), 0, 0, 0, 0, 0, 0, 0, size, 0], size)
        if problem:
            raise problem
        first, second, *lost = (int.from_bytes(data[at:at + (2 if cd else 4)], "big")
                                for at in ((10, 22, 18, 20) if cd else (0x14, 0x24, 0x10, 0x28)))
        if any(lost):
            raise NoReading("errors that could not be corrected", damage=True)
        return sector, first, second

    def stop(self, session):
        _ask(session, [0xEA, 0x17, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0])


# What a BenQ drive calls each speed in its test mode
BENQ_SPEEDS = {"dvd": {1: 0x0C, 2: 0x0D, 4: 0x0E, 6: 0x0F, 8: 0x05, 12: 0x08, 16: 0x0A},
               "cd": {8: 0x10, 12: 0x12, 16: 0x13, 24: 0x06, 32: 0x08, 40: 0x09, 48: 0x0B}}


class BenQ(Driver):
    """BenQ DW1620 to DW1655. In test mode F9 sends an order and F8 fetches the
    answer. The drive reads on by itself. A new reading is ready when the answer
    starts with letters for the kind of disc."""
    name = "BenQ"
    makers = ("BENQ",)
    kinds = ("dvd", "cd")

    def _order(self, session, *order):
        _ask(session, [0xF9, 0, 0, 0, 0, 0, 0, 0, len(order), 0, 0, 0], data=bytes(order))

    def _obey(self, session, *order):
        self._order(session, *order)
        if any(_ask(session, [0xF8, 0, 0, 0, 0, 0, 0, 0, 2, 0, 0, 0], 2)):
            raise NoReading(f"the drive refused order {bytes(order[:2]).hex()}")

    def start(self, session):
        _ask(session, [0xFD, 0xF1, *b"BENQ", 0, 0, 0, 0, 0, 0])
        self.set_speed(session, self.kind.speed)
        self._obey(session, 0xC8, 0x99, 0x79, 0, 0, 0, 0, 0, 0, 0)
        super().start(session)

    def set_speed(self, session, x, cav=False):
        """The nearest speed it has that is not faster."""
        speeds = BENQ_SPEEDS[self.kind.key]
        self._obey(session, 0xD2, 0x0A, speeds[max((s for s in speeds if s <= x), default=min(speeds))], 0)
        return True

    def move(self, session, sector):
        address = sector + (0x30000 if self.kind.key == "dvd" else 0)
        self._obey(session, 0xD4, 0x91, *address.to_bytes(3, "big"), 0)

    def read(self, session, sector):
        dvd = self.kind.key == "dvd"
        for _attempt in range(400):
            self._order(session, 0xC1, 0x9A, 0, 0)
            data = _ask(session, [0xF8, 0, 0, 0, 0, 0, 0, 1, 2, 0, 0, 0], 258)
            if data[:4] == (b"\0dvd" if dvd else b"\0cdn"):
                break
            time.sleep(0.01)
        else:
            raise NoReading("the drive sent no more readings")

        def count(*places):
            return sum(struct.unpack_from(">H", data, at)[0] for at in places)
        if dvd:         # rows with one to five errors, rows beyond repair, blocks beyond repair
            at = int.from_bytes(data[7:10], "big") - 0x30000
            first, second, lost = count(0x0C, 0x0E, 0x10, 0x12, 0x14), count(0x16), count(0x38)
        else:           # E11, E21 and E31, then E12 and E22, then E32
            at = _frames(*map(_bcd, data[7:10]))
            first, second, lost = count(0x0C, 0x0E, 0x28), count(0x12), count(0x2A)
        if lost:
            raise NoReading("errors that could not be corrected", damage=True)
        return at, first, second

    def stop(self, session):
        with contextlib.suppress(NoReading):
            self.move(session, 0)
        _ask(session, [0xFD, 0xF2, *b"BENQ", 0, 0, 0, 0, 0, 0])


# In the order they are tried
DRIVERS = (Plextor, BenQ, NEC, Asus, LG, MediaTek)


def find_driver(session, kind, maker, blocks):
    """The driver this drive answers, started, and its first reading. That is None
    if the disc is damaged there. Raises NotSupported."""
    refusals = []
    for family in DRIVERS:
        if kind.key not in family.kinds or not (family.makers is None or maker.strip().upper() in family.makers):
            continue
        driver = family(kind, blocks)
        session.before_closing = driver.stop
        try:
            driver.start(session)
            return driver, driver.read(session, 0)
        except NoReading as e:
            if e.damage:
                return driver, None
            refusals.append(f"{driver.name}: {e}")
        except NoAnswer as e:
            raise DriveError("the drive did not answer when asked for error counts, so it may not support them. "
                             "If it has stopped responding, unplug it and plug it in again.") from e
        with contextlib.suppress(DriveError):
            driver.stop(session)
        session.before_closing = None
    raise NotSupported("; ".join(refusals))
