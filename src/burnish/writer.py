# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Burning and erasing, with the standard commands of MMC-5.

Every kind of disc wants something else around the data:

  CD-R, CD-RW     Told in advance what is coming, with a cue sheet. Written from 150
                  sectors before the start, and finished once the last sector is in.
  DVD-R, DVD-RW   Told in advance how much is coming, and finished in the same way.
  DVD+R           Written from the start. Then the track is closed, and the disc.
  DVD+RW          Prepared for its first use, and from then on written in place.

A disc that is not blank is erased first if it has to be, or refused if it can only be
written once. docs/ARCHITECTURE.md says where the recipes come from.

A DVD can also be written a stretch at a time, to change speed or to look at what has just
been burned. A DVD+R and a DVD+RW go on exactly where they left off. A DVD-R and a DVD-RW
leave a small gap, so that is only of use for a test burn.
"""

import contextlib
import statistics
import time
from typing import NamedTuple, Optional

from . import booktype, mmc, rates
from .drive import INTERRUPTED, DriveError

CD_R, CD_RW, DVD_R, DVD_RW_FORMATTED, DVD_RW, DVD_R_DL = 0x09, 0x0A, 0x11, 0x13, 0x14, 0x15
DVD_PLUS_RW, DVD_PLUS_R, DVD_PLUS_R_DL = 0x1A, 0x1B, 0x2B
CDS = {CD_R, CD_RW}
IN_ONE_GO = CDS | {DVD_R, DVD_RW, DVD_R_DL}             # told in advance how much is coming
PLUS_R = {DVD_PLUS_R, DVD_PLUS_R_DL}
ONCE = PLUS_R | {DVD_R, DVD_R_DL}                       # DVDs that can only be written once
WITHOUT_GAPS = PLUS_R | {DVD_PLUS_RW}                   # can pause anywhere and go on from there
ERASABLE = {CD_RW, DVD_RW_FORMATTED, DVD_RW}
BURNABLE = IN_ONE_GO | PLUS_R | ERASABLE | {DVD_PLUS_RW}

CHUNK = 2 * mmc.ECC         # sectors in one command, which is the 64 KB that every drive takes
STEP = 512                  # sectors in one step of the result (1 MiB)
PATIENCE = 240              # seconds. A drive may work on its laser for a minute before it takes more
PAUSE = 0.5                 # seconds without taking anything that count as a pause
USUAL_BUFFER = 2 << 20      # bytes, for a drive that does not say how much it can hold
SHORTEST_CD = 300           # sectors
TOO_FAST = 1.25             # times the speed that it was asked for, and it is another one
FASTEST = 60                # x. No drive burns anything that fast, apart from the simulated one
SPEED_JUMP = 1.2            # times as fast as just before is a change of speed, and not one that comes little by little


# --------------------------------------------------------------------------
# what a disc allows

def one_x(kind):
    """What drives call 1x in a write speed, in kB/s."""
    return {"cd": 176.4, "bd": 4495.5}.get(kind, rates.DVD_X)


def offered_speeds(disc):
    """The write speeds a drive has for this disc, as (x, kB/s), fastest first."""
    speeds = {round(kbps / one_x(disc["kind"]), 1): kbps for kbps in disc.get("write_speeds_kbps") or ()}
    return sorted(speeds.items(), reverse=True)


def listed_speeds(disc):
    """The same without those that the drive does not list, but goes along with (slower.py)."""
    return [s for s in offered_speeds(disc) if s[0] not in disc.get("unlisted_x", ())]


def slowest_speed(disc):
    """Use a listed speed or one that was timed on this drive and kind of disc."""
    own = [s for s in offered_speeds(disc) if s[0] not in disc.get("unlisted_x", ())
           or s[0] in disc.get("timed_x", ())]
    return own[-1] if own else None


def target(disc):
    """What can be burned on a disc, going by what info.gather() found. "problem" is why
    nothing can, or None."""
    profile, status, name = disc["profile"], disc.get("disc_status"), mmc.short_name(disc["type"])
    blank = status == "blank"
    result = {"room": disc.get("room"), "speeds_x": [x for x, _kbps in offered_speeds(disc)],
              "erasable": profile in ERASABLE, "erases_first": profile in ERASABLE and not blank,
              "replaces": profile in ERASABLE | {DVD_PLUS_RW} and not blank, "problem": None,
              "simulates": profile in IN_ONE_GO | ERASABLE, "two_layers": profile == DVD_PLUS_R_DL,
              "sets_book_type": booktype.can_be_set(profile), "checks_itself": profile in WITHOUT_GAPS,
              "is_open": is_open(disc)}
    least = slowest_speed(disc)
    if least:
        result["slowest_x"] = least[0]
    if disc["kind"] == "bd" and profile != 0x40:
        result["problem"] = "Burnish cannot burn Blu-ray discs yet"
    elif profile not in BURNABLE:
        result["problem"] = f"a {name} cannot be burned"
    elif profile not in ERASABLE | {DVD_PLUS_RW} and not blank:
        result["problem"] = f"this {name} already has something on it, and it can only be written once"
    return result


def is_open(disc):
    """Whether some program has burned something on this disc and never closed it."""
    if disc["profile"] == DVD_PLUS_RW:
        return disc.get("background_format") in ("running", "stopped") and disc.get("disc_status") != "blank"
    return disc["profile"] in BURNABLE and disc.get("disc_status") == "incomplete"


def sectors_for(size, kind):
    """How many sectors an image takes on a disc, which can be a few more than it has."""
    sectors = -(-size // mmc.SECTOR)
    return max(sectors, SHORTEST_CD) if kind == "cd" else -(-sectors // mmc.ECC) * mmc.ECC


# --------------------------------------------------------------------------
# erasing

def settle(session, what, limit, on_wait=None):
    """Wait for something that the drive does in its own time. on_wait(share) is called now
    and then, with how far it is or None if the drive does not say."""
    deadline = time.monotonic() + limit
    while True:
        r = session.execute(mmc.TEST_UNIT_READY, direction="none", timeout_ms=60000)
        if r.ok:
            return
        if not r.busy or time.monotonic() > deadline:
            raise DriveError(f"{what} failed: {r.why}")
        if on_wait:
            on_wait(mmc.progress_of(r.sense))
        time.sleep(0.25)


def for_real(session):
    """Turn the laser back up. After a simulated burn, a drive keeps it on low until somebody says otherwise. Erasing a
    disc does nothing then, although the drive says that it worked."""
    r = session.insist(mmc.mode_sense(mmc.WRITE_PARAMETERS), alloc=252)
    with contextlib.suppress(ValueError, IndexError):
        number, page = mmc.parse_mode_page(r.data) if r.ok else (0, b"")
        if number == mmc.WRITE_PARAMETERS and page[0] & mmc.TEST_WRITE:
            cdb, data = mmc.mode_select(number, bytes([page[0] & ~mmc.TEST_WRITE]) + page[1:])
            session.insist(cdb, direction="out", data=data)


def erase(session, whole=False, say=lambda text: None, on_wait=None):
    """Erase a CD-RW or DVD-RW. Quickly takes about a minute. Not every drive can."""
    session.wait_ready()
    for_real(session)
    r = session.insist(mmc.blank(whole), direction="none", timeout_ms=120000)
    if not r.ok and r.sense_key == 0x05 and not whole:
        say("This drive will not erase this disc quickly, so it erases all of it. That takes as long as filling it.")
        r = session.insist(mmc.blank(True), direction="none", timeout_ms=120000)
    if not r.ok and not r.busy:
        raise DriveError(f"erasing failed: {r.why}")
    settle(session, "erasing", 3 * 3600, on_wait)


# --------------------------------------------------------------------------
# burning

class CannotWrite(DriveError):
    """The drive could not write what it was given on this disc."""


class Burn:
    """How a burn went. Each step is [sector, sectors, seconds, how full the drive's own
    buffer was, in percent or None]."""

    def __init__(self, start=0):
        self.steps = []
        self.written = start        # where the drive has got to
        self.pauses = []            # [sector, seconds]
        self.ready_seconds = None   # until the drive had more than its buffer can hold
        self.close_seconds = None
        self.stopped = None         # why it ended early, if it did
        self.broke = False          # whether that was because the drive could not write on the disc


class Way(NamedTuple):
    """How to burn a disc, apart from how fast."""
    simulate: bool = False      # go through it with the laser on low
    calibrate: bool = True      # have the drive set its laser before it starts
    protect: bool = True        # let it pause if its buffer runs empty
    layer_break: Optional[int] = None       # sectors on the first of two layers. None shares them out


class Writer:
    def __init__(self, session, disc, way=Way()):       # noqa: B008 - it cannot be changed
        self.session, self.disc, self.profile, self.way = session, disc, disc["profile"], way
        self.reserved = None
        self.formatting = False     # a DVD+RW is being prepared while it is written
        self.laser_seconds = None   # how long the drive took to set its laser, the last time that it was asked to

    # -- before

    def prepare_steps(self, kbps):
        """Get a DVD ready to be written a stretch at a time."""
        if self.profile in IN_ONE_GO:
            cdb, data = mmc.write_parameters(in_steps=True)
            self.session.do(cdb, "setting up the burn", direction="out", data=data)
        elif self.profile == DVD_PLUS_RW:
            self._format()
        self.set_speed(kbps)
        if self.profile != DVD_PLUS_RW:
            self.calibrate()

    def finish_steps(self, on_wait=None):
        """The end of that. A DVD-R written like this has a track and a session to close."""
        if self.profile not in IN_ONE_GO:
            self.finish(on_wait)
            return
        self.flush(on_wait)
        self._close((mmc.CLOSE_TRACK,), "closing the track", on_wait, self.disc.get("last_track") or 1)
        self._close((mmc.CLOSE_SESSION,), "closing the disc", on_wait)

    def goes_on_at(self):
        """The next sector that can be written on a disc that is written in order, and how
        many are left from there."""
        for track in (0xFF, self.disc.get("last_track") or 1):          # the first means: the open one
            r = self.session.insist(mmc.read_track_information(track), alloc=36)
            about = mmc.parse_track_information(r.data) if r.ok else {"next_writable_lba": None}
            if about["next_writable_lba"] is not None:
                return about["next_writable_lba"], about["free_blocks"]
        raise DriveError("the drive does not say where writing can go on")

    def prepare(self, sectors, kbps):
        """Tell the drive what is coming, and how fast it should go."""
        session, profile, simulate = self.session, self.profile, self.way.simulate
        if simulate and profile not in IN_ONE_GO:
            raise DriveError(f"a {mmc.short_name(self.disc['type'])} has no simulation mode, so it would really be "
                             "written")
        if profile in IN_ONE_GO:
            cdb, data = mmc.write_parameters(simulate, profile in CDS, self.way.protect)
            session.do(cdb, "setting up the burn", direction="out", data=data)
            if simulate:
                self._only_pretends()
        if profile in CDS:
            self.set_speed(kbps)
            self.calibrate()               # before the cue sheet, which a drive could forget over it
            cdb, data = mmc.cue_sheet(sectors)
            session.do(cdb, "telling the drive what is coming", direction="out", data=data)
        elif profile in IN_ONE_GO:
            session.do(mmc.reserve_track(sectors), "reserving room on the disc", direction="none")
            self.reserved = sectors
            timed = profile == DVD_RW and kbps / rates.DVD_X in self.disc.get("timed_x", ())
            if timed:
                self._usual_speed(kbps)  # the same set-up as the real test, before calibration
            else:
                self.set_speed(kbps)
            self.calibrate()
            if timed:
                self.set_speed(kbps)  # some drives reconsider the speed when setting the laser
        else:
            if profile == DVD_PLUS_RW:
                self._format()
            elif profile == DVD_PLUS_R_DL:
                self._split_layers(sectors, self.way.layer_break)
            self.set_speed(kbps)
            if profile in PLUS_R:
                self.calibrate()

    def _only_pretends(self):
        """Make sure that the drive took the order not to write. One without such a mode may leave
        that part out and not say so."""
        r = self.session.insist(mmc.mode_sense(mmc.WRITE_PARAMETERS), alloc=252)
        with contextlib.suppress(DriveError, ValueError, IndexError):
            number, page = mmc.parse_mode_page(r.data) if r.ok else (0, b"")
            if number == mmc.WRITE_PARAMETERS and page[0] & mmc.TEST_WRITE:
                return
        raise DriveError("this drive has no simulation mode for this disc, so it would really be written")

    def set_speed(self, kbps):
        """Ask for a speed. Drives need not keep to it, so results show what was measured."""
        method = self.disc.get("speed_methods", {}).get(str(kbps))
        if self.profile == DVD_RW and (method or kbps / rates.DVD_X in self.disc.get("timed_x", ())):
            last = max(self.disc.get("room") or 0, 1) - 1
            if method == rates.TRACK and self.reserved:
                last = self.reserved - 1
            accepted = rates.request(self.session, method or rates.USUAL, kbps, last)
            if not accepted and not method:
                accepted = self.session.insist(mmc.set_cd_speed(0xFFFF, write_kbps=kbps), direction="none").ok
            if not accepted:
                raise DriveError("the drive refused the slow write speed that worked in the test")
            if not self.way.simulate:
                zones = rates.curve(self.session)
                if zones and not rates.matches(zones, kbps, min(self.reserved or 1, rates.TEST_SECTORS)):
                    raise DriveError("the drive now reports a different write speed. Run the slower speed test again")
            return True
        return self._usual_speed(kbps)

    def _usual_speed(self, kbps):
        if self.profile not in CDS:
            last = max(self.disc.get("room") or 0, 1) - 1
            r = self.session.insist(mmc.set_streaming(), direction="out",
                                    data=mmc.streaming_limits(max(kbps, 11080), last, kbps))
            if r.ok:
                return True
        return self.session.insist(mmc.set_cd_speed(0xFFFF, write_kbps=kbps), direction="none").ok

    def calibrate(self):
        """Have the drive set its laser for this disc. If it does not do that when asked,
        it does it by itself once it has to. Returns False if the disc has no room left for
        trying that."""
        if not self.way.calibrate:
            return True
        began = time.monotonic()
        r = self.session.insist(mmc.CALIBRATE, direction="none", timeout_ms=PATIENCE * 1000)
        used_up = r.asc == 0x73 and r.ascq in (0x01, 0x02, 0x10, 0x11)      # so it keeps the last result
        if not r.ok and r.sense_key == 0x03 and not used_up:
            raise DriveError(f"setting the laser failed: {r.why}")
        settle(self.session, "setting the laser", PATIENCE)
        self.laser_seconds = time.monotonic() - began
        return not used_up

    def _format(self):
        state = self.disc.get("background_format")
        if state in ("none", "stopped"):
            cdb, data = mmc.format_plus_rw(restart=state == "stopped")
            self.session.do(cdb, "preparing the DVD+RW", direction="out", data=data, timeout_ms=PATIENCE * 1000)
            settle(self.session, "preparing the DVD+RW", 600)
            self.disc = {**self.disc, "background_format": "running"}
        self.formatting = state != "complete"

    def _split_layers(self, sectors, layer_break):
        """Share the image between the two layers. Without this, the first one is filled."""
        room = self.disc.get("room") or 0
        if room and sectors <= room // 2:
            raise DriveError(f"the image is {mmc.size_text(sectors)}, which fits on one layer. The second layer of "
                             "this disc would stay empty, and players may not read it. Use a DVD+R.")
        r = self.session.execute(mmc.read_disc_structure(0x20, 12), alloc=12)
        if not r.ok or len(r.data) < 12 or r.data[4] & 0x80:        # it cannot, or it has been done already
            return
        most = int.from_bytes(r.data[8:12], "big")
        first = layer_break or -(-sectors // (2 * mmc.ECC)) * mmc.ECC
        if first % mmc.ECC or not sectors / 2 <= first <= most:
            raise DriveError(f"the second layer can start at a multiple of 16 sectors, from {-(-sectors // 2):,} to "
                             f"{most:,}")
        cdb, data = mmc.split_layers(first)
        self.session.do(cdb, "setting where the second layer starts", direction="out", data=data)

    # -- during

    def write(self, until, source, burn, on_ready=None, on_batch=None):
        """Write from where `burn` has got to up to sector `until`. source(sector, count) hands
        the data out in order. Adds to `burn` as it goes, so that an error leaves what there is."""
        buffer = (self.buffer() or {}).get("size") or USUAL_BUFFER
        began = marked = reported = time.monotonic()
        start = first = burn.written
        sent, filled = len(burn.steps), False
        for gap in range(-mmc.CD_GAP, 0, CHUNK) if self.profile in CDS else ():
            count = min(CHUNK, -gap)
            self._send(gap, count, bytes(count * mmc.SECTOR))
        while burn.written < until:
            count = min(CHUNK, until - burn.written)
            try:
                data = source(burn.written, count)
            except OSError as e:
                raise DriveError(f"the Mac could not read what goes at sector {burn.written:,}: {e.strerror}") from e
            asked = time.monotonic()
            self._send(burn.written, count, data)
            now = time.monotonic()
            burn.written += count
            if not filled:                          # so far it has only gone into the drive's buffer
                if (burn.written - start) * mmc.SECTOR > buffer:
                    filled, marked, first = True, now, burn.written
                    if burn.ready_seconds is None:
                        burn.ready_seconds = now - began
                    if on_ready:
                        on_ready()
                continue
            if now - asked > PAUSE:
                burn.pauses.append([burn.written - count, round(now - asked, 2)])
            if burn.written - first >= STEP or burn.written == until:
                level = self.buffer()
                burn.steps.append([first, burn.written - first, max(now - marked, 1e-6),
                                   round(100 - 100 * level["free"] / level["size"], 1) if level else None])
                marked, first = now, burn.written
                if on_batch and (now - reported > 0.1 or burn.written == until):
                    on_batch(burn, burn.steps[sent:])
                    sent, reported = len(burn.steps), now

    def _send(self, lba, count, data):
        deadline = time.monotonic() + PATIENCE
        while True:
            r = self.session.insist(mmc.write_10(lba, count), direction="out", data=data, timeout_ms=PATIENCE * 1000)
            if r.ok or r.sense_key == 0x01:             # 1: it worked after some trouble
                return
            if r.sense_key != 0x02 or r.asc != 0x04 or time.monotonic() > deadline:
                trouble = CannotWrite if r.sense_key in (0x03, 0x04) else DriveError
                raise trouble(f"writing stopped at sector {max(lba, 0):,}: {r.why}")
            time.sleep(0.01)                            # its buffer is full, or it is moving

    def buffer(self):
        """The drive's own buffer, or None if it does not say."""
        r = self.session.execute(mmc.read_buffer_capacity(), alloc=12)
        with contextlib.suppress(ValueError):
            level = mmc.parse_buffer_capacity(r.data) if r.ok else {"size": 0}
            return level if level["size"] and level["free"] <= level["size"] else None
        return None

    # -- after

    def flush(self, on_wait=None, limit=1800):
        """Get everything onto the disc. Written in one go, this also finishes it."""
        self.session.do(mmc.START_FLUSH, "finishing the burn", direction="none", timeout_ms=PATIENCE * 1000)
        settle(self.session, "finishing the burn", limit, on_wait)

    def finish(self, on_wait=None):
        """Close the disc, so that other drives can read it."""
        self.flush(on_wait)
        if self.profile in IN_ONE_GO:
            return
        self.session.do(mmc.FLUSH, "finishing the burn", direction="none", timeout_ms=600000)
        if self.profile == DVD_PLUS_RW:
            if self.formatting:
                self._close((mmc.STOP_FORMATTING,), "closing the disc", on_wait)
            self._close((mmc.CLOSE_SESSION,), "closing the disc", on_wait)
            return
        self._close((mmc.CLOSE_TRACK,), "closing the track", on_wait, self.disc.get("last_track") or 1)
        self._close((mmc.CLOSE_DISC_SHORT, mmc.CLOSE_DISC, mmc.CLOSE_SESSION), "closing the disc", on_wait)

    def finish_open(self, on_wait=None):
        """Close a disc that some program left open. Its last track may be closed already."""
        if self.profile in IN_ONE_GO:
            cdb, data = mmc.write_parameters(cd=self.profile in CDS)        # says that no more is coming
            self.session.insist(cdb, direction="out", data=data)
        self.flush(on_wait)
        if self.profile == DVD_PLUS_RW:
            self._close((mmc.STOP_FORMATTING,), "closing the disc", on_wait)
        else:
            with contextlib.suppress(DriveError):
                self._close((mmc.CLOSE_TRACK,), "closing the track", on_wait, self.disc.get("last_track") or 1)
        self._close((mmc.CLOSE_DISC_SHORT, mmc.CLOSE_DISC, mmc.CLOSE_SESSION) if self.profile in PLUS_R else
                    (mmc.CLOSE_SESSION,), "closing the disc", on_wait)

    def _close(self, ways, what, on_wait, track=0):
        """Drives differ in what they call closing a disc, so try the ways in turn. Being
        refused outright means that it does not know this one."""
        for way in ways:
            deadline = time.monotonic() + PATIENCE
            while True:
                r = self.session.execute(mmc.close(way, track), direction="none", timeout_ms=600000)
                if r.ok or not r.busy or time.monotonic() > deadline:
                    break
                time.sleep(0.25)
            if r.ok or r.sense_key != 0x05:
                break
        if not r.ok and r.sense_key != 0x01 and self.profile != DVD_PLUS_RW:    # an open one can still be read
            raise DriveError(f"{what} failed: {r.why}")
        settle(self.session, what, 1800, on_wait)


def run(session, disc, sectors, source, kbps, way=Way(), stage=lambda name: None,       # noqa: B008
        on_batch=None, on_wait=None, stops=(), at_stop=None, before_write=None):
    """The whole of a burn on a disc that is ready for it. What goes wrong is in the
    result, unless it was before the disc was touched. `stops` is sectors to pause before,
    for at_stop(writer, burn). Only the discs that leave no gap can do that. before_write runs once between laser
    calibration and the first data, for an explicit write speed test."""
    writer, burn = Writer(session, disc, way), Burn()
    stage("prepare")
    writer.prepare(sectors, kbps)
    began = None
    try:
        if before_write:
            before_write()
        for until in (*stops, sectors):
            writer.write(until, source, burn, lambda: stage("write"), on_batch)
            if until < sectors:
                writer.flush(limit=300)
                if disc["profile"] in PLUS_R and writer.goes_on_at()[0] != until:
                    raise DriveError(f"the drive left a gap at sector {until:,}, so the disc cannot be finished")
                at_stop(writer, burn)
        stage("close")
        began = time.monotonic()
        writer.finish(on_wait)
        burn.close_seconds = time.monotonic() - began
    except KeyboardInterrupt:
        burn.stopped = INTERRUPTED if began is None else "stopped before the disc was closed"
    except DriveError as e:
        burn.stopped, burn.broke = str(e), isinstance(e, CannotWrite)
    if burn.stopped and began is None:          # what it has taken can still go onto the disc
        with contextlib.suppress(DriveError, KeyboardInterrupt):
            writer.flush(limit=120)
    if way.simulate:
        with contextlib.suppress(DriveError):
            for_real(session)
    return burn


def look_afresh(session):
    """Have the drive take in the disc as if it had just been put in."""
    session.wait_ready()
    for spin in (False, True):
        session.execute(mmc.start_stop(spin), direction="none", timeout_ms=60000)
    session.wait_ready()


def fits(session, sectors):
    """Whether the drive knows about everything that was just burned. Some have to look at
    the disc afresh first."""
    for again in (True, False):
        with contextlib.suppress(DriveError, ValueError):
            session.wait_ready()
            r = session.execute(mmc.READ_CAPACITY, alloc=8)
            if r.ok and mmc.parse_read_capacity(r.data)["blocks"] >= sectors:
                return True
            if again:
                look_afresh(session)
    return False


# --------------------------------------------------------------------------
# changing discs

def eject(session):
    """Open the drive. The disc must not be mounted."""
    session.execute(mmc.ALLOW_REMOVAL, direction="none")
    session.do(mmc.EJECT, "opening the drive", direction="none", timeout_ms=60000)


NO_DISC, CHANGED = 0x3A, 0x28


def wait_for_disc(session, limit=1800, every=1):
    """Wait until the disc has been taken out, and there is one in the drive again. That one
    may be of no use."""
    deadline, gone = time.monotonic() + limit, False
    while True:
        r = session.execute(mmc.TEST_UNIT_READY, direction="none", timeout_ms=60000)
        if r.asc in (NO_DISC, CHANGED):
            gone = True
        elif gone:
            with contextlib.suppress(DriveError):
                session.wait_ready()
            if session.execute(mmc.TEST_UNIT_READY, direction="none", timeout_ms=60000).asc != NO_DISC:
                return
        if time.monotonic() > deadline:
            raise DriveError(f"no other disc was put in for {limit // 60} minutes")
        time.sleep(every)


# --------------------------------------------------------------------------
# results

PIECE = 32 * 512                # sectors, for the speed at a place: long enough that a pause does not hide it


def speeds_of(burn, kind, piece=0):
    """How fast it went from place to place, as [(sector, x)], each over so many sectors. The last one can be only half
    as long."""
    piece = piece or PIECE
    found, at, sectors, seconds, last = [], None, 0, 0.0, len(burn.steps) - 1
    for i, (start, count, took, _level) in enumerate(burn.steps):
        at = start if at is None else at
        sectors, seconds = sectors + count, seconds + took
        if seconds and sectors >= (piece / 2 if i == last else piece):
            found.append((at, round(sectors * mmc.SECTOR / 1000 / one_x(kind) / seconds, 2)))
            at, sectors, seconds = None, 0, 0.0
    return found


def sped_up(burn, kind, x):
    """If the drive did not stay as slow as it was asked to be: (the sector from which on, how fast in x), or None.
    A drive can start with the speed that it was asked for, and leave it once it is further out. The sector is 0 if it
    never went that slow."""
    places = speeds_of(burn, kind) if x else []
    fast = [(at, real) for at, real in places if TOO_FAST * x < real < FASTEST]
    if len(fast) < 2 or len(fast) < len(places) / 20:
        return None
    since = 0
    if fast[0] != places[0]:            # it can have happened a little before that place
        since = min((at for at, real in speeds_of(burn, kind, PIECE // 8)
                     if real > TOO_FAST * x and at > fast[0][0] - PIECE), default=fast[0][0])
    return since, round(statistics.median(real for _at, real in fast), 2)


def change_of(burn, kind):
    """If the drive went on at a faster speed somewhere, all at once: {"at": the sector, "from": how fast it was just
    before that, in x, "to": and just after it}. Otherwise None. A drive like that stops there for a moment, and how
    the disc comes out from there on can be another matter each time (trials.py)."""
    places = [(at, x) for at, x in speeds_of(burn, kind) if x < FASTEST]
    speeds = [x for _at, x in places]
    for n in range(3, len(places) - 2):                 # medians, because it can happen in the middle of one of them
        before, after = statistics.median(speeds[n - 3:n]), statistics.median(speeds[n:n + 3])
        if after > SPEED_JUMP * max(before, statistics.median(speeds[:n])):  # and not just back to where it was
            return {"at": places[n][0], "from": before, "to": after}
    return None


def stats_of(burn, kind):
    """Speeds in MB/s (1 MB = 1,000,000 bytes) and in x, and what the time went on."""
    sectors, seconds = sum(s[1] for s in burn.steps), sum(s[2] for s in burn.steps)
    rates = [s[1] / s[2] for s in burn.steps]
    # The median of nine neighbours, so that one pause is not reported as the minimum
    smooth = [statistics.median(rates[max(0, i - 4):i + 5]) for i in range(len(rates))]
    edge = max(1, len(smooth) // 50)

    def speed(rate):
        return {"mb_s": round(rate * mmc.SECTOR / 1e6, 2), "x": round(rate * mmc.SECTOR / 1000 / one_x(kind), 2)}
    levels = [s[3] for s in burn.steps if s[3] is not None]
    measured = {"average": speed(sectors / seconds), "start": speed(statistics.median(smooth[:edge])),
                "end": speed(statistics.median(smooth[-edge:])), "min": speed(min(smooth)),
                "max": speed(max(smooth))} if rates else {}
    return {"written_mb": round(burn.written * mmc.SECTOR / 1048576, 1), **measured, "write_s": round(seconds, 1),
            "ready_s": round(burn.ready_seconds, 1) if burn.ready_seconds is not None else None,
            "close_s": round(burn.close_seconds, 1) if burn.close_seconds is not None else None,
            "pauses": len(burn.pauses), "paused_s": round(sum(s for _at, s in burn.pauses), 1),
            "lowest_buffer_pct": round(min(levels)) if levels else None}
