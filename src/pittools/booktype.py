# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""The book type: what a DVD+R calls itself.

Some players only take a disc that calls itself a DVD-ROM. Many drives can write that, but
each maker has its own command for it, and it has to be given before the burn. Many newer
drives do it without being told, and refuse the command.

The commands come from dvd+rw-booktype by Andy Polyakov, which is in the public domain. As
it does, every one of these asks first whether the drive is of the right make, so that
nothing is ever set on a guess.
"""

from . import mmc

DVD_PLUS_R, DVD_PLUS_R_DL = 0x1B, 0x2B
ROM, PLUS_R, PLUS_R_DL = 0x01, 0xA1, 0xE1


def _lite_on(session, rom, _double):
    def asked():
        r = session.insist(bytes([0xDF, 0, 0x0F, 0, 0, 0, 0, 0x80, 0, 0, 0, 0]), alloc=128)
        return r.data[:1] if r.ok and r.data else None
    if asked() is None:
        return False
    r = session.insist(bytes([0xDF, 0, 0x0F, 1, rom, 0, 0, 0, 0, 0, 0, 0]), direction="none")
    return r.ok and asked() == bytes([rom])


def _lg(session, rom, double):
    def asked():
        r = session.insist(bytes([0xFA, 0, 0, 0, 0, 0, 0, 0, 4, 0]), alloc=4)
        return r.data if r.ok and len(r.data) == 4 else None
    if asked() is None:
        return False
    r = session.insist(b"\xFC\0+RTB\0\0\4\0", direction="out", data=bytes(4) if rom else b"\xA0\xE0\0\0")
    return r.ok and (asked() or b"\xFF\xFF")[double] >> 4 == (0 if rom else 0xE if double else 0xA)


def _plextor(session, rom, double):
    which = 0x0E if double else 0x0A
    if not session.insist(bytes([0xE9, 0, 0x22, which, 0, 0, 0, 0, 0, 8, 0, 0]), alloc=8).ok:
        return False
    return session.insist(bytes([0xE9, 0x10, 0x22, which, 0, rom, 0, 0, 0, 8, 0, 0]), alloc=8).ok


def _benq(session, rom, double):
    if not session.insist(b"\xFD\xF1BENQ".ljust(12, b"\0"), direction="none").ok:       # opens its settings
        return False
    book = ROM if rom else PLUS_R_DL if double else PLUS_R
    r = session.insist(bytes([0xFE, 5, book, double]).ljust(12, b"\0"), direction="none")
    session.insist(b"\xFD\xF2BENQ".ljust(12, b"\0"), direction="none")                  # and closes them
    return r.ok


def _ricoh(session, rom, double):
    # Its own page of settings. A Lite-On can have it too, but without the bit for underrun protection
    r = session.insist(bytes([0x5A, 0x08, 0x30, 0, 0, 0, 0, 0, 12, 0]), alloc=12)
    if not r.ok or len(r.data) < 11 or r.data[8] & 0x3F != 0x30 or not r.data[10] & 1:
        return False
    book = ROM if rom else PLUS_R_DL if double else PLUS_R
    return session.insist(bytes([0xF9, 0x14, book, 0xFF]).ljust(12, b"\0"), direction="none").ok


#        start of the vendor name -> what such a drive may be inside
MAKERS = {"HL-DT-ST": (_lg,), "PLEXTOR": (_plextor,), "BENQ": (_benq,), "PHILIPS": (_benq, _lite_on),
          "RICOH": (_ricoh,), "HP": (_lite_on, _lg, _ricoh), "_NEC": (_ricoh,), "NEC": (_ricoh,)}
OTHERS = (_lite_on, _lg)        # Asus and many others sell drives by these two under their own name


def can_be_set(profile):
    """Whether this kind of disc can call itself something else. DVD+RW can as well, but there
    it is a part of how the disc was formatted, so it is left alone."""
    return profile in (DVD_PLUS_R, DVD_PLUS_R_DL)


def ask_for(session, vendor, profile, rom):
    """Have the drive write that this disc is a DVD-ROM, or what it really is. Returns whether
    the drive took that."""
    ways = next((w for name, w in MAKERS.items() if vendor.upper().startswith(name)), OTHERS)
    return can_be_set(profile) and any(way(session, bool(rom), profile == DVD_PLUS_R_DL) for way in ways)


def of(session):
    """What the disc in the drive says that it is, such as "DVD-ROM", or None."""
    r = session.insist(mmc.read_disc_structure(0x00, 2052), alloc=2052)
    return mmc.parse_dvd_physical(r.data)["book_type"] if r.ok and len(r.data) >= 21 else None
