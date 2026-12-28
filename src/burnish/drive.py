# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Finding optical drives and sending them commands, through the macscsi helper."""

import contextlib
import os
import plistlib
import re
import shutil
import signal
import subprocess
import threading
import time
from typing import NamedTuple, Optional

from . import mmc

HERE = os.path.dirname(os.path.abspath(__file__))
INTERRUPTED = "stopped before the end"      # why a test ended early, if a person stopped it


class DriveError(RuntimeError):
    """Something the user needs to know about, in words they can act on."""


class InUse(DriveError):
    """macOS or another program has the drive."""


class NoAnswer(DriveError):
    """A command that got no reply. timed_out is False if the drive has gone."""

    def __init__(self, status):
        super().__init__(NO_ANSWER.get(status, "the drive gave no answer"))
        self.timed_out = status in (0x01, 0x02)


# What macOS puts in place of a SCSI status when there was no reply (SCSITask.h)
NO_ANSWER = {0x01: "the drive took too long to answer", 0x02: "the drive took too long to answer",
             0x03: "the drive stopped responding", 0x04: "the drive is no longer connected",
             0x05: "the command did not reach the drive"}
NOT_DELIVERED = 1       # kSCSIServiceResponse_SERVICE_DELIVERY_OR_TARGET_FAILURE
EXIT_BUSY = 4           # macscsi: the drive is in use
BUSY, EXCLUSIVE = 0xE00002D5, 0xE00002C5        # kIOReturnBusy, kIOReturnExclusiveAccess


def find_helper():
    for path in (os.environ.get("MACSCSI"),
                 os.path.join(HERE, "..", "..", "build", "macscsi"),
                 shutil.which("macscsi")):
        if path and os.access(path, os.X_OK) and os.path.isfile(path):
            return os.path.normpath(path)
    raise DriveError("the macscsi helper is not built yet. Run: make")


# --------------------------------------------------------------------------
# which drive

class Drive(NamedTuple):
    selector: str
    iokit_class: str
    bsd: str            # BSD name of the disc in it, or ""
    vendor: str
    product: str
    revision: str
    disc_type: str      # what macOS calls the disc, or ""
    connection: str

    @property
    def name(self):
        return " ".join(filter(None, (self.vendor, self.product, self.revision)))


def list_drives():
    out = subprocess.run([find_helper(), "--list"], stdout=subprocess.PIPE, timeout=30)
    return [Drive(*line.split("\t")) for line in out.stdout.decode("utf-8", "replace").splitlines()
            if line.count("\t") == 7]


def bsd_name(text):
    """disk5, rdisk5 and /dev/rdisk5 all mean "disk5". None if it is not a disk."""
    m = re.fullmatch(r"(?:/dev/)?r?(disk\d+)", text)
    return m.group(1) if m else None


def pick_drive(text: Optional[str]) -> Drive:
    """The drive the user means. With no name given, there must be only one."""
    drives = list_drives()
    if not drives:
        raise DriveError("no CD, DVD or Blu-ray writer is connected")
    if text in (None, "", "auto"):
        if len(drives) > 1:
            names = "\n".join(f"  {d.bsd or d.selector:12} {d.name}" for d in drives)
            raise DriveError(f"more than one drive is connected. Say which one:\n{names}")
        return drives[0]
    bsd = bsd_name(text)
    for d in drives:
        if text == d.selector or (bsd and bsd == d.bsd):
            return d
    m = re.fullmatch(r"(IO\w+Services)/(\d+)", text)
    if m:
        same = [d for d in drives if d.iokit_class == m.group(1)]
        if int(m.group(2)) < len(same):
            return same[int(m.group(2))]
    raise DriveError(f"{text} is not a disc in a connected optical drive (see: burnish list)")


# --------------------------------------------------------------------------
# mounting

def _diskutil(*args):
    try:
        return subprocess.run(["diskutil", *args], stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=120)
    except FileNotFoundError:       # not macOS: nothing is mounted by diskutil
        return None


def mount_points(bsd):
    out = _diskutil("list", "-plist", bsd)
    if out is None or out.returncode:
        return []
    points = []
    for disk in plistlib.loads(out.stdout).get("AllDisksAndPartitions", []):
        for part in [disk, *disk.get("Partitions", [])]:
            if part.get("MountPoint"):
                points.append(part["MountPoint"])
    return points


def disc_sectors(bsd):
    """The size of a disc in 2048-byte sectors, as macOS sees it."""
    out = _diskutil("info", "-plist", bsd)
    size = plistlib.loads(out.stdout).get("TotalSize", 0) if out and not out.returncode else 0
    if not size:
        raise DriveError(f"macOS does not report a size for {bsd}")
    return size // mmc.SECTOR


def release_from_macos(drive, unmount):
    """Make sure macOS is not using the disc. Unmounts it if allowed to, and
    returns where it was mounted."""
    points = mount_points(drive.bsd) if drive.bsd else []
    if points and not unmount:
        raise DriveError(f"the disc is mounted at {points[0]}. Add --unmount to unmount it first. "
                         "The disc stays in the drive.")
    if points:
        out = _diskutil("unmountDisk", drive.bsd)
        if out.returncode:
            raise DriveError("the disc could not be unmounted, so something is using it. "
                             f"Close any open files on it and try again. {out.stdout.decode().strip()}")
    return points


# --------------------------------------------------------------------------
# commands

@contextlib.contextmanager
def held_back():
    """Ctrl-C waits until the end of this block. In here a command is on its way, and its
    answer would otherwise be taken for that of the next one, such as the one that tidies
    up. If the drive hangs, pressing it again after a while does not wait."""
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    pressed = []

    def note(number, frame):
        if pressed and time.monotonic() - pressed[0][2] > 3:
            raise KeyboardInterrupt
        pressed.append((number, frame, time.monotonic()))
    before = {number: signal.signal(number, note) for number in (signal.SIGINT, signal.SIGTERM)}
    try:
        yield
    finally:
        for number, handler in before.items():
            signal.signal(number, handler)
    if pressed:
        number, frame, _when = pressed[0]
        if callable(before[number]):
            before[number](number, frame)
        elif before[number] == signal.SIG_DFL:
            raise KeyboardInterrupt


class Reply:
    def __init__(self, status, sense, data):
        self.ok = status == 0
        self.sense = sense
        self.data = data

    @property
    def sense_key(self):
        return self.sense[2] & 0x0F if len(self.sense) > 2 else 0

    @property
    def asc(self):
        return self.sense[12] if len(self.sense) > 12 else 0

    @property
    def ascq(self):
        return self.sense[13] if len(self.sense) > 13 else 0

    @property
    def busy(self):
        """Whether the drive only has to be asked again in a moment."""
        return self.sense_key in (0x02, 0x06) and self.asc != 0x3A

    @property
    def why(self):
        return mmc.sense_text(self.sense)


class Session:
    """An open, exclusive connection to one drive, through `macscsi --session`.

    The drive stays claimed until close(), so macOS cannot mount the disc again
    between commands.

    A shared one leaves the drive with macOS, so it also works while the disc is
    mounted. It can only ask about the drive and the disc.
    """

    before_closing = None       # called with the session, such as to leave a test mode
    drive_name = None           # what Burnish keeps things about the drive under

    def __init__(self, selector, shared=False):
        self.shared = shared
        # A separate process group, so Ctrl-C reaches only this program. That
        # leaves time to save a partial scan and release the drive.
        self._proc = subprocess.Popen([find_helper(), "--device", selector, "--session",
                                       *(["--shared"] if shared else [])],
                                      stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE, start_new_session=True)
        greeting = self._proc.stdout.readline().decode("utf-8", "replace").strip()
        if greeting != "READY":
            reason = self._proc.stderr.read().decode("utf-8", "replace").strip()
            self.close()
            raise (InUse if self._proc.returncode == EXIT_BUSY else DriveError)(
                reason.replace("macscsi: ", "") or "the drive could not be opened")

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()

    def close(self):
        if self.before_closing:
            with contextlib.suppress(DriveError):
                self.before_closing(self)
            self.before_closing = None
        if not self._proc.stdin.closed:
            with contextlib.suppress(OSError):
                self._proc.stdin.close()
        try:
            self._proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            self._proc.kill()
            self._proc.wait()
        self._proc.stdout.close()
        self._proc.stderr.close()

    def execute(self, cdb, alloc=0, direction="in", timeout_ms=30000, data=b""):
        """Send one command. direction is "in", "out" (sends data) or "none"."""
        size = len(data) if direction == "out" else alloc
        request = f"{cdb.hex()} {direction} {size} {timeout_ms}\n".encode("ascii")
        with held_back():
            try:
                self._proc.stdin.write(request + data if direction == "out" else request)
                self._proc.stdin.flush()
                line = self._proc.stdout.readline().decode("ascii", "replace")
            except OSError:
                line = ""
            if not line:
                raise DriveError("lost the connection to the drive")
            fields = dict(re.findall(r"(\w+)=(\S+)", line))
            payload = self._proc.stdout.read(int(fields["TRANSFERRED"]))
        ior = int(fields["IOR"], 16)
        if ior in (BUSY, EXCLUSIVE):
            raise InUse("another program is using the drive")
        if ior:
            raise DriveError(f"macOS could not deliver a command to the drive (0x{ior:08x})")
        status = int(fields["STATUS"], 16)
        if int(fields["SERVICE"], 16) == NOT_DELIVERED:
            raise NoAnswer(status)
        return Reply(status, bytes.fromhex(fields["SENSE_HEX"]), payload)

    def insist(self, cdb, **kw):
        """Like execute, but asks again if the drive only wanted to say that something had
        changed (a unit attention). It does not do the command then."""
        for _ in range(3):
            r = self.execute(cdb, **kw)
            if r.sense_key != 0x06:
                break
        return r

    def do(self, cdb, what, **kw):
        """For commands that must succeed."""
        r = self.insist(cdb, **kw)
        if not r.ok:
            raise DriveError(f"{what} failed: {r.why}")
        return r

    def wait_ready(self, timeout=40):
        """Wait for the disc to spin up. The first command after a disc change
        always fails with a unit attention, so that is not an error."""
        deadline = time.monotonic() + timeout
        delay = 0.05
        while True:
            r = self.execute(mmc.TEST_UNIT_READY, direction="none")
            if r.ok:
                return
            if r.asc == 0x3A:
                raise DriveError("there is no disc in the drive")
            if not r.busy or time.monotonic() > deadline:
                raise DriveError(f"the drive is not ready: {r.why}")
            time.sleep(delay)
            delay = min(delay * 2, 0.5)

    def set_read_speed(self, kbps, last_lba, cav=False):
        """Ask for a read speed. False if the drive refused.

        Drives may also accept a speed and not keep to it, so results always
        show the speed that was measured.
        """
        if not cav:
            r = self.execute(mmc.set_streaming(), direction="out",
                             data=mmc.streaming_limits(kbps, last_lba))
            if r.ok:
                return True
        return self.execute(mmc.set_cd_speed(kbps, cav), direction="none").ok


PATIENCE = 30           # seconds to wait for macOS to let go of a disc


def open_drive(drive, unmount, say=lambda text: None):
    """Take the disc from macOS and open the drive. macOS looks at a disc when it goes in
    and whenever a program lets go of it, so this can take a few tries."""
    deadline, told = time.monotonic() + PATIENCE, False
    while True:
        for point in release_from_macos(drive, unmount):
            say(f"Unmounted {point}. The disc stays in.")
        try:
            session = Session(drive.selector)
            session.drive_name = drive.name
            return session
        except InUse as e:
            if time.monotonic() > deadline:
                raise InUse("the drive is in use. macOS may still be looking at the disc, or another program has the "
                            f"drive. Wait a moment and try again ({str(e).splitlines()[-1]})") from e
        if not told:
            say("Waiting for macOS to let go of the disc")
            told = True
        time.sleep(0.5)
        # It may have been mounted under another name in the meantime
        drive = next((d for d in list_drives() if d.selector == drive.selector), drive)
