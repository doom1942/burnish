#!/usr/bin/env python3
# PitGlyph - Nero DiscSpeed / KProbe-style optical drive diagnostics for macOS.
#
# Copyright 2026 Lance D'Souza
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# SPDX-License-Identifier: Apache-2.0
"""
PitGlyph: Nero DiscSpeed / KProbe-style optical drive diagnostics for macOS.

The Windows tools this is modelled on talk to the drive over ASPI or SPTI with
raw MMC commands. macOS has a public equivalent, SCSITaskLib, which the
`macscsi` helper (src/macscsi.c) wraps. Transfer, surface and seek tests read
/dev/rdiskN instead, once the disc has been unmounted.

Commands:
  list                       enumerate external drives (diskutil -plist)
  info      <dev>            drive and disc details from standard MMC commands
  quality   <dev>            PI errors / PI failures across a DVD, as KProbe does
  transfer  <dev>            timed sequential read -> transfer-rate curve
  surface   <dev>            same pass + bad-block map (+ISO hash verify)
  seek      <dev>            random-access timing (DiscSpeed access-time test)
  erase     <dev>            blank a rewritable disc (cdrecord backend)
  burn      <dev> <iso>      burn an image DAO (cdrecord backend)

<dev> is a BSD name (disk5, /dev/rdisk5) or an IOKit service selector
(IODVDServices/0). Raw scans need the BSD name and an unmounted volume.

Error counts are not part of MMC, so each chipset maker has its own command for
them. `quality` supports the one used by Lite-On and other MediaTek-based
drives. See docs/ARCHITECTURE.md.
"""

import argparse
import csv
import hashlib
import html
import json
import os
import plistlib
import random
import re
import shutil
import statistics
import struct
import subprocess
import sys
import time

VERSION = "0.2.0"

# --------------------------------------------------------------------------
# small utilities

def run(cmd, timeout=120):
    """Run a command, return (returncode, stdout_bytes, stderr_bytes)."""
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       timeout=timeout)
    return p.returncode, p.stdout, p.stderr


def bsd_name(dev):
    """Normalise disk5 / rdisk5 / /dev/rdisk5 -> 'disk5' (None if not BSD)."""
    d = dev
    if d.startswith("/dev/"):
        d = d[5:]
    if re.fullmatch(r"rdisk\d+", d):
        d = "disk" + d[5:]
    return d if re.fullmatch(r"disk\d+", d) else None


def raw_path(dev):
    b = bsd_name(dev)
    if not b:
        raise SystemExit(f"raw scans need a BSD device (e.g. /dev/rdisk5), got {dev!r}")
    return f"/dev/r{b}"


def diskutil_plist(*args):
    rc, out, err = run(["diskutil", args[0], "-plist", *args[1:]])
    if rc != 0:
        raise SystemExit(f"diskutil {' '.join(args)} failed: "
                         f"{err.decode('utf-8', 'replace').strip()}")
    return plistlib.loads(out)


def find_macscsi():
    env = os.environ.get("MACSCSI")
    if env and os.path.isfile(env):
        return env
    here = os.path.dirname(os.path.abspath(__file__))
    for cand in (os.path.join(here, "..", "build", "macscsi"),
                 os.path.join(here, "macscsi")):
        cand = os.path.normpath(cand)
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    found = shutil.which("macscsi")
    return found


# --------------------------------------------------------------------------
# MMC parsers (pure functions, layouts from MMC-6)

def _ascii(b):
    return b.decode("ascii", "replace").strip().strip("\x00")


def parse_inquiry(data):
    if len(data) < 36:
        raise ValueError("short INQUIRY data")
    return {
        "peripheral_device_type": data[0] & 0x1F,
        "version": data[2],
        "vendor": _ascii(data[8:16]),
        "product": _ascii(data[16:32]),
        "revision": _ascii(data[32:36]),
    }


def parse_read_capacity(data):
    if len(data) < 8:
        raise ValueError("short READ CAPACITY data")
    last_lba, block_size = struct.unpack(">II", data[:8])
    return {"blocks": last_lba + 1, "block_size": block_size,
            "bytes": (last_lba + 1) * block_size}


def parse_disc_information(data):
    if len(data) < 24:
        raise ValueError("short READ DISC INFORMATION data")
    return {
        "disc_status": ("blank", "incomplete", "complete", "other")[data[2] & 0x03],
        "erasable": bool(data[2] & 0x10),
        "first_track": data[3],
        "sessions": data[9] << 8 | data[4],
        "first_track_in_last_session": data[10] << 8 | data[5],
        "last_track": data[11] << 8 | data[6],
        "last_session_lead_in": struct.unpack(">I", data[16:20])[0],
        "last_lead_out": struct.unpack(">I", data[20:24])[0],
    }


def parse_track_information(data):
    if len(data) < 28:
        raise ValueError("short READ TRACK INFORMATION data")
    return {
        "track_number": data[2],
        "session_number": data[3],
        "track_mode": data[5] & 0x0F,
        "damaged": bool(data[5] & 0x20),
        "blank": bool(data[6] & 0x40),
        "track_start_lba": struct.unpack(">I", data[8:12])[0],
        "next_writable_lba": (struct.unpack(">I", data[12:16])[0]
                              if data[7] & 0x01 else None),
        "free_blocks": struct.unpack(">I", data[16:20])[0],
        "track_size_blocks": struct.unpack(">I", data[24:28])[0],
    }


def parse_format_capacities(data):
    """Current capacity first, then each size the disc can be formatted to."""
    if len(data) < 12:
        raise ValueError("short READ FORMAT CAPACITIES data")
    end = min(len(data), 4 + data[3])
    blocks, kind = struct.unpack(">IB", data[4:9])
    out = [{"current": ("reserved", "unformatted", "formatted", "no media")[kind & 0x03],
            "blocks": blocks}]
    for off in range(12, end - 7, 8):
        blocks, kind = struct.unpack(">IB", data[off:off + 5])
        out.append({"format_type": kind >> 2, "blocks": blocks})
    return out


PROFILE_NAMES = {
    0x0000: "No disc", 0x0002: "Removable disc", 0x0008: "CD-ROM",
    0x0009: "CD-R", 0x000A: "CD-RW", 0x0010: "DVD-ROM",
    0x0011: "DVD-R sequential", 0x0012: "DVD-RAM",
    0x0013: "DVD-RW restricted overwrite", 0x0014: "DVD-RW sequential",
    0x0015: "DVD-R DL sequential", 0x0016: "DVD-R DL layer jump",
    0x0017: "DVD-RW DL", 0x001A: "DVD+RW", 0x001B: "DVD+R",
    0x002A: "DVD+RW DL", 0x002B: "DVD+R DL", 0x0040: "BD-ROM",
    0x0041: "BD-R sequential", 0x0042: "BD-R random", 0x0043: "BD-RE",
}
DVD_DASH_PROFILES = {0x11, 0x13, 0x14, 0x15, 0x16, 0x17}
DVD_PLUS_PROFILES = {0x1A, 0x1B, 0x2A, 0x2B}
DVD_PROFILES = DVD_DASH_PROFILES | DVD_PLUS_PROFILES | {0x10, 0x12}


def parse_get_configuration(data):
    if len(data) < 8:
        raise ValueError("short GET CONFIGURATION data")
    current_profile = struct.unpack(">H", data[6:8])[0]
    end = min(len(data), struct.unpack(">I", data[:4])[0] + 4)
    features = []
    profiles = []
    off = 8
    while off + 4 <= end:
        fnum = struct.unpack(">H", data[off:off + 2])[0]
        flags, addlen = data[off + 2], data[off + 3]
        body = data[off + 4:off + 4 + addlen]
        features.append({"feature": fnum, "version": (flags >> 2) & 0x0F,
                         "current": bool(flags & 0x01)})
        if fnum == 0x0000:  # Profile List
            for i in range(0, len(body) - 3, 4):
                pno = struct.unpack(">H", body[i:i + 2])[0]
                profiles.append({
                    "profile": pno,
                    "name": PROFILE_NAMES.get(pno, f"0x{pno:04X}"),
                    "current": bool(body[i + 2] & 0x01),
                })
        off += 4 + addlen
    return {
        "current_profile": current_profile,
        "current_profile_name": PROFILE_NAMES.get(current_profile,
                                                  f"0x{current_profile:04X}"),
        "profiles": profiles,
        "features": features,
    }


BOOK_TYPES = {0: "DVD-ROM", 1: "DVD-RAM", 2: "DVD-R", 3: "DVD-RW", 9: "DVD+RW",
              10: "DVD+R", 13: "DVD+RW DL", 14: "DVD+R DL"}


def parse_dvd_structure_physical(data):
    """READ DVD STRUCTURE format 00h (physical format information)."""
    if len(data) < 21:
        raise ValueError("short DVD STRUCTURE data")
    book = data[4] >> 4
    return {
        "book_type": book,
        "book_type_name": BOOK_TYPES.get(book, f"0x{book:X}"),
        "part_version": data[4] & 0x0F,
        "layers": (data[6] >> 5 & 0x03) + 1,
        "data_start_sector": int.from_bytes(data[9:12], "big"),
        "data_end_sector": int.from_bytes(data[13:16], "big"),
    }


def parse_media_id_dash(data):
    """READ DVD STRUCTURE format 0Eh: manufacturer code of a DVD-R or DVD-RW."""
    if len(data) < 35:
        raise ValueError("short DVD lead-in data")
    return _ascii(data[21:27] + data[29:35])


def parse_media_id_plus(data):
    """READ DVD STRUCTURE format 11h: manufacturer code of a DVD+R or DVD+RW."""
    if len(data) < 35:
        raise ValueError("short DVD ADIP data")
    return f"{_ascii(data[23:31])}-{_ascii(data[31:34])}-{data[34]:03d}"


# --------------------------------------------------------------------------
# macscsi helper wrapper (IOKit SCSITaskLib)

class MMCError(RuntimeError):
    pass


class MMCResult:
    def __init__(self, status, sense, data):
        self.status = status          # SCSI status (0x00 = GOOD)
        self.sense = sense            # bytes (18)
        self.data = data

    @property
    def ok(self):
        return self.status == 0x00

    def sense_codes(self):
        """(sense key, ASC, ASCQ), or zeros if the drive gave no reason."""
        if len(self.sense) < 14:
            return 0, 0, 0
        return self.sense[2] & 0x0F, self.sense[12], self.sense[13]

    def sense_str(self):
        return "sense key=0x%02x ASC=0x%02x ASCQ=0x%02x" % self.sense_codes()


class MMCSession:
    """An open, exclusive connection to one drive, through `macscsi --session`.

    The drive stays claimed until close(), so macOS cannot mount the disc again
    between commands.
    """

    def __init__(self, selector):
        helper = find_macscsi()
        if not helper:
            raise MMCError("macscsi helper not found - build it first: make (see README)")
        # A separate process group, so Ctrl-C reaches only this program. That
        # leaves time to save a partial scan and release the drive.
        self._proc = subprocess.Popen([helper, "--device", selector, "--session"],
                                      stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE, start_new_session=True)
        greeting = self._proc.stdout.readline().decode("utf-8", "replace").strip()
        if greeting != "READY":
            reason = self._proc.stderr.read().decode("utf-8", "replace").strip()
            self.close()
            raise MMCError(reason or greeting or "macscsi did not start")

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()

    def close(self):
        if not self._proc.stdin.closed:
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
        cdb = bytes(cdb)
        size = len(data) if direction == "out" else alloc
        request = f"{cdb.hex()} {direction} {size} {timeout_ms} {bytes(data).hex()}\n"
        try:
            self._proc.stdin.write(request.encode("ascii"))
            self._proc.stdin.flush()
            line = self._proc.stdout.readline().decode("ascii", "replace")
        except OSError:
            line = ""
        if not line:
            raise MMCError("lost the connection to the drive")
        fields = dict(re.findall(r"(\w+)=(\S+)", line))
        payload = self._proc.stdout.read(int(fields["TRANSFERRED"]))
        ior = int(fields["IOR"], 16)
        if ior:
            raise MMCError(f"macOS could not deliver command {cdb.hex()} (IOReturn 0x{ior:08x})")
        return MMCResult(int(fields["STATUS"], 16), bytes.fromhex(fields["SENSE_HEX"]), payload)


def wait_ready(session, timeout=40):
    """Wait for the disc to spin up. The first command after a disc change
    always fails with a unit attention, so that is not treated as an error."""
    deadline = time.monotonic() + timeout
    while True:
        r = session.execute(bytes(6), direction="none")     # TEST UNIT READY
        if r.ok:
            return
        key, asc, _ascq = r.sense_codes()
        if asc == 0x3A:
            raise MMCError("there is no disc in the drive")
        if key not in (0x02, 0x06) or time.monotonic() > deadline:
            raise MMCError(f"the drive is not ready: {r.sense_str()}")
        time.sleep(0.5)


# --------------------------------------------------------------------------
# device enumeration

def list_devices():
    devs = []
    try:
        listing = diskutil_plist("list", "external")
    except SystemExit:
        listing = {}
    for entry in listing.get("AllDisksAndPartitions", []):
        for part in entry.get("Partitions", [entry]):
            ident = part.get("DeviceIdentifier") or entry.get("DeviceIdentifier")
            if not ident:
                continue
            try:
                info = diskutil_plist("info", f"/dev/{ident}")
            except SystemExit:
                continue
            devs.append({
                "bsd_name": ident,
                "raw": f"/dev/r{ident}",
                "media_name": info.get("MediaName") or info.get("Device / Media Name", ""),
                "volume_name": info.get("VolumeName", ""),
                "mount_point": info.get("MountPoint", ""),
                "mounted": bool(info.get("Mounted") or info.get("MountPoint")),
                "size_bytes": int(info.get("Size") or info.get("DiskSize", 0) or 0),
                "block_size": int(info.get("DeviceBlockSize", 2048) or 2048),
                "protocol": info.get("BusProtocol") or info.get("Protocol", ""),
                "removable": bool(info.get("RemovableMedia")),
                "erasable": info.get("OpticalMediaErasable", info.get("Optical Media Erasable")),
                "optical_media_type": info.get("OpticalMediaType") or info.get("Optical Media Type"),
                "optical_drive_type": info.get("OpticalDeviceType") or info.get("Optical Drive Type"),
                "file_system": info.get("FilesystemName") or info.get("FileSystemPersonality", ""),
                "whole_disk": bool(info.get("WholeDisk")),
            })
    return devs


def ensure_unmounted(dev, unmount=False):
    b = bsd_name(dev)
    if not b:
        return
    info = diskutil_plist("info", f"/dev/{b}")
    def is_mounted(i):
        return bool(i.get("Mounted") or i.get("MountPoint"))
    if is_mounted(info):
        if unmount:
            run(["diskutil", "unmountDisk", f"/dev/{b}"])
            time.sleep(1)
            info = diskutil_plist("info", f"/dev/{b}")
        if is_mounted(info):
            raise SystemExit(
                f"{b} is mounted at {info.get('MountPoint')}. Raw MMC/block "
                f"access needs exclusive access - rerun with --unmount "
                f"(runs: diskutil unmountDisk /dev/{b})")


# --------------------------------------------------------------------------
# drive and disc details

def read_dvd_structure_cdb(fmt, alloc):
    return bytes([0xAD, 0, 0, 0, 0, 0, 0, fmt, alloc >> 8, alloc & 0xFF, 0, 0])


def gather_info(session):
    """Collect the DiscSpeed 'drive + disc info' panel via standard MMC."""
    r = session.execute([0x12, 0, 0, 0, 36, 0], alloc=36)
    if not r.ok:
        raise MMCError(f"INQUIRY failed: {r.sense_str()}")
    info = {"inquiry": parse_inquiry(r.data)}

    def query(name, cdb, alloc, parser):
        try:
            r = session.execute(cdb, alloc=alloc)
            info[name] = parser(r.data) if r.ok else {"error": r.sense_str()}
        except ValueError as e:  # keep going: drives omit optional commands
            info[name] = {"error": str(e)}

    query("get_configuration", [0x46, 0, 0, 0, 0, 0, 0, 0x08, 0, 0], 2048,
          parse_get_configuration)
    query("disc_information", [0x51, 0, 0, 0, 0, 0, 0, 0, 34, 0], 34, parse_disc_information)
    query("format_capacities", [0x23, 0, 0, 0, 0, 0, 0, 0, 252, 0], 252,
          parse_format_capacities)
    query("capacity", [0x25, 0, 0, 0, 0, 0, 0, 0, 0, 0], 8, parse_read_capacity)
    query("track_1", [0x52, 1, 0, 0, 0, 1, 0, 0, 36, 0], 36, parse_track_information)
    profile = info["get_configuration"].get("current_profile")
    if profile in DVD_PROFILES:
        query("dvd_structure_physical", read_dvd_structure_cdb(0x00, 2052), 2052,
              parse_dvd_structure_physical)
    if profile in DVD_DASH_PROFILES:
        query("media_id", read_dvd_structure_cdb(0x0E, 68), 68, parse_media_id_dash)
    elif profile in DVD_PLUS_PROFILES:
        query("media_id", read_dvd_structure_cdb(0x11, 260), 260, parse_media_id_plus)
    return info


def parse_mediainfo_text(text):
    """Parse dvd+rw-mediainfo output, used when macscsi cannot open the drive."""
    out = {"source": "dvd+rw-mediainfo (fallback, macscsi could not open the drive)"}
    m = re.search(r"INQUIRY:\s*\[([^\]]+)\]\s*\[([^\]]+)\]\s*\[([^\]]+)\]", text)
    if m:
        out["inquiry"] = {"vendor": m.group(1).strip(),
                          "product": m.group(2).strip(),
                          "revision": m.group(3).strip(),
                          "peripheral_device_type": None}
    patterns = {
        "mounted_media": r"Mounted Media:\s*(.+)",
        "media_id": r"Media ID:\s*(\S+)",
        "disc_status": r"Disc status:\s*(\S+)",
        "last_session_state": r"State of Last Session:\s*(.+)",
        "track_state": r"Track State:\s*(.+)",
        "read_capacity": r"READ CAPACITY:\s*(.+)",
    }
    for key, pat in patterns.items():
        m = re.search(pat, text)
        if m:
            out[key] = m.group(1).strip()
    out["raw"] = text
    return out


def gather_info_fallback(selector):
    b = bsd_name(selector)
    if not b:
        for d in list_devices():
            if d.get("optical_media_type") or d.get("optical_drive_type"):
                b = d["bsd_name"]
                break
    if not b:
        return None
    exe = shutil.which("dvd+rw-mediainfo")
    if not exe:
        return None
    rc, out, _err = run([exe, f"/dev/r{b}"], timeout=60)
    text = out.decode("utf-8", "replace")
    if "INQUIRY" not in text:
        # likely "Resource busy": macOS remounted the volume and claims
        # the device. Unmount (like DiscSpeed grabbing the drive) & retry.
        run(["diskutil", "unmountDisk", f"/dev/{b}"])
        time.sleep(1)
        rc, out, _err = run([exe, f"/dev/r{b}"], timeout=60)
        text = out.decode("utf-8", "replace")
    if "INQUIRY" not in text:
        return None
    info = parse_mediainfo_text(text)
    info["bsd_name"] = b
    return info


# --------------------------------------------------------------------------
# quality scan: PI errors and PI failures
#
# F3 0E is the error-count command of Lite-On and other MediaTek-based drives.
# Each call reads the next ECC block (16 sectors) and returns its position (4
# bytes), PI errors (2) and PI failures (2), big-endian. The command format
# comes from QPxTool's Lite-On plug-in; no code is shared with it.

ECC_SECTORS = 16
READ_ERROR_COUNTS = bytes([0xF3, 0x0E, 0, 0, 0, 0, 0, 0, ECC_SECTORS, 0, 0, 0])
DVD_1X_KBPS = 1385
PI8_LIMIT = 280     # PI errors in 8 consecutive ECC blocks
PIF_LIMIT = 4       # PI failures in one ECC block


def seek_to(session, lba):
    r = session.execute([0x2B, 0, *struct.pack(">I", lba), 0, 0, 0, 0], direction="none")
    if not r.ok:
        raise MMCError(f"seek to sector {lba} failed: {r.sense_str()}")


def set_read_speed(session, speed_x, last_lba):
    """Ask for a fixed read speed. Drives can round or ignore it, so reports
    show the measured speed."""
    kbps = round(speed_x * DVD_1X_KBPS)
    limits = struct.pack(">7I", 0, 0, last_lba, kbps, 1000, kbps, 1000)
    r = session.execute([0xB6, 0, 0, 0, 0, 0, 0, 0, 0, 0, len(limits), 0],
                        direction="out", data=limits)           # SET STREAMING
    if not r.ok:                                                # SET CD SPEED
        r = session.execute([0xBB, 0, *struct.pack(">HH", kbps, 0xFFFF), 0, 0, 0, 0, 0, 0],
                            direction="none")
    return r.ok


def parse_error_counts(data):
    """(sector, PI errors, PI failures) for one ECC block."""
    if len(data) < 8:
        raise MMCError(f"short error-count reply: {data.hex() or 'empty'}")
    return struct.unpack(">IHH", data[:8])


def scan_quality(session, end, on_progress=None):
    """Collect error counts from the current position up to sector `end`.

    Returns (samples, stopped). Each sample is (sector, PI errors, PI failures,
    seconds since the start). stopped says why the scan ended early, or None.
    """
    samples = []
    stalled = 0
    start = time.monotonic()
    try:
        while not samples or samples[-1][0] + ECC_SECTORS < end:
            r = session.execute(READ_ERROR_COUNTS, alloc=16)
            if not r.ok:
                where = samples[-1][0] if samples else 0
                return samples, f"read failed after sector {where}: {r.sense_str()}"
            lba, pie, pif = parse_error_counts(r.data)
            stalled = stalled + 1 if samples and lba <= samples[-1][0] else 0
            samples.append((lba, pie, pif, time.monotonic() - start))
            if stalled >= 200:
                return samples[:-stalled], f"the drive stopped advancing at sector {lba}"
            if on_progress and len(samples) % 256 == 0:
                on_progress(samples[-1])
    except KeyboardInterrupt:
        return samples, "stopped with Ctrl-C"
    except MMCError as e:
        return samples, str(e)
    return samples, None


def sum_pi8(samples):
    """PI errors summed over each run of 8 ECC blocks: [(sector, sum), ...]"""
    sums = {}
    for lba, pie, _pif, _t in samples:
        group = lba // (8 * ECC_SECTORS)
        sums[group] = sums.get(group, 0) + pie
    return [(group * 8 * ECC_SECTORS, total) for group, total in sorted(sums.items())]


def quality_stats(samples):
    pi8 = [total for _lba, total in sum_pi8(samples)]
    pif = [s[2] for s in samples]
    sectors = samples[-1][0] - samples[0][0] + ECC_SECTORS
    elapsed = samples[-1][3] or 1e-9
    return {
        "scanned_mb": round(sectors * 2048 / 1048576, 1),
        "coverage_pct": round(100 * len(samples) * ECC_SECTORS / sectors, 1),
        "elapsed_s": round(elapsed, 1),
        "avg_speed_x": round(sectors * 2.048 / elapsed / DVD_1X_KBPS, 2),
        "pi_errors_total": sum(s[1] for s in samples),
        "pi_errors_per_8_ecc_max": max(pi8),
        "pi_errors_per_8_ecc_avg": round(statistics.mean(pi8), 2),
        "pi_failures_total": sum(pif),
        "pi_failures_max": max(pif),
        "pi_failures_avg": round(statistics.mean(pif), 3),
        "ecc_blocks_over_pif_limit": sum(1 for v in pif if v > PIF_LIMIT),
        "within_limits": max(pi8) <= PI8_LIMIT and max(pif) <= PIF_LIMIT,
    }


# --------------------------------------------------------------------------
# raw timed scans (transfer-rate curve + surface/error map in one pass)

def _fill_read(fd, want):
    buf = b""
    while len(buf) < want:
        part = os.read(fd, want - len(buf))
        if not part:
            raise OSError(5, "short read")
        buf += part
    return buf


def scan_raw(dev, blocks, chunk_blocks=512, iso_path=None, on_progress=None):
    """Timed sequential read. Returns (rows, errors, sha256hex, elapsed).

    rows: list of dicts {offset_mb, seconds, mbps, ok}
    errors: list of (byte_offset, errno)
    """
    path = raw_path(dev)
    fd = os.open(path, os.O_RDONLY)
    h = hashlib.sha256() if iso_path else None
    rows, errors = [], []
    start = time.monotonic()
    done = 0
    try:
        while done < blocks:
            n = min(chunk_blocks, blocks - done)
            want = n * 2048
            t0 = time.monotonic()
            ok = True
            try:
                buf = _fill_read(fd, want)
            except OSError as e:
                ok = False
                errors.append((done * 2048, e.errno or 5))
                good = bytearray()
                for b in range(n):
                    os.lseek(fd, (done + b) * 2048, os.SEEK_SET)
                    try:
                        blk = _fill_read(fd, 2048)
                    except OSError as e2:
                        errors.append(((done + b) * 2048, e2.errno or 5))
                        blk = b""
                    good += blk.ljust(2048, b"\x00")
                buf = bytes(good)
                os.lseek(fd, (done + n) * 2048, os.SEEK_SET)
            dt = max(time.monotonic() - t0, 1e-9)
            if h is not None:
                h.update(buf)
            rows.append({"offset_mb": done * 2048 / 1048576,
                         "seconds": dt,
                         "mbps": (len(buf) / 1048576) / dt,
                         "ok": ok})
            done += n
            if on_progress and (len(rows) % 64 == 0 or done == blocks):
                on_progress(done, blocks, rows[-1], len(errors))
    finally:
        os.close(fd)
    elapsed = time.monotonic() - start
    return rows, errors, (h.hexdigest() if h else None), elapsed


def iso_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def median_smooth(values, window=15):
    if not values:
        return []
    half = window // 2
    out = []
    for i in range(len(values)):
        lo = max(0, i - half)
        hi = min(len(values), i + half + 1)
        out.append(statistics.median(values[lo:hi]))
    return out


def scan_stats(rows, elapsed):
    speeds = [r["mbps"] for r in rows]
    smooth = median_smooth(speeds)
    total_mb = sum(r["seconds"] * r["mbps"] for r in rows)
    ok_rows = [r for r in rows if r["ok"]]
    return {
        "chunks": len(rows),
        "total_mb": round(total_mb, 1),
        "elapsed_s": round(elapsed, 1),
        "avg_mbps": round(total_mb / elapsed, 2) if elapsed else 0,
        "min_mbps_smoothed": round(min(smooth), 2) if smooth else 0,
        "max_mbps_smoothed": round(max(smooth), 2) if smooth else 0,
        "slowest_ok_chunk_mbps": round(min((r["mbps"] for r in ok_rows),
                                           default=0), 2),
        "error_chunks": sum(1 for r in rows if not r["ok"]),
    }


# --------------------------------------------------------------------------
# seek / access-time test

def seek_test(dev, blocks, samples=120, read_blocks=32, seed=42):
    path = raw_path(dev)
    fd = os.open(path, os.O_RDONLY)
    rng = random.Random(seed)
    rows = []
    try:
        for _ in range(samples):
            lba = rng.randrange(0, max(1, blocks - read_blocks))
            t0 = time.monotonic()
            os.lseek(fd, lba * 2048, os.SEEK_SET)
            _fill_read(fd, read_blocks * 2048)
            dt = (time.monotonic() - t0) * 1000.0
            rows.append({"lba": lba, "offset_mb": lba * 2048 / 1048576,
                         "ms": dt})
    finally:
        os.close(fd)
    thirds = []
    for i in range(3):
        seg = [r["ms"] for r in rows
               if (i * blocks // 3) <= r["lba"] < ((i + 1) * blocks // 3)]
        thirds.append(round(statistics.mean(seg), 1) if seg else None)
    return {
        "samples": samples,
        "avg_ms": round(statistics.mean(r["ms"] for r in rows), 1),
        "median_ms": round(statistics.median(r["ms"] for r in rows), 1),
        "max_ms": round(max(r["ms"] for r in rows), 1),
        "inner_third_avg_ms": thirds[0],
        "middle_third_avg_ms": thirds[1],
        "outer_third_avg_ms": thirds[2],
    }, rows


# --------------------------------------------------------------------------
# HTML report (inline SVG, no dependencies)

def _svg_transfer(rows, errors, width=1000, height=340):
    if not rows:
        return "<p>no data</p>"
    smooth = median_smooth([r["mbps"] for r in rows])
    total_mb = max(r["offset_mb"] for r in rows) or 1
    ymax = max(smooth) * 1.15 or 1
    ml, mr, mt, mb = 55, 15, 15, 45
    iw, ih = width - ml - mr, height - mt - mb
    def X(mb): return ml + (mb / total_mb) * iw
    def Y(v): return mt + ih - (v / ymax) * ih
    pts = " ".join(f"{X(r['offset_mb']):.1f},{Y(s):.1f}"
                   for r, s in zip(rows, smooth))
    grid = []
    for i in range(6):
        v = ymax * i / 5
        y = Y(v)
        grid.append(f'<line x1="{ml}" y1="{y:.1f}" x2="{ml+iw}" y2="{y:.1f}" '
                    f'stroke="#333" stroke-width="0.5"/>'
                    f'<text x="{ml-6}" y="{y+4:.1f}" font-size="11" '
                    f'text-anchor="end" fill="#999">{v:.1f}</text>')
    xticks = []
    for frac in (0, 0.25, 0.5, 0.75, 1.0):
        x = X(total_mb * frac)
        xticks.append(f'<text x="{x:.1f}" y="{height-22}" font-size="11" '
                      f'text-anchor="middle" fill="#999">{total_mb*frac:.0f}</text>')
    err_marks = "".join(
        f'<line x1="{X(off/1048576):.1f}" y1="{mt}" x2="{X(off/1048576):.1f}" '
        f'y2="{mt+ih}" stroke="#ff5555" stroke-width="1.5"/>'
        for off, _e in errors)
    return (f'<svg width="{width}" height="{height}" '
            f'style="background:#111;border:1px solid #333">'
            f'{"".join(grid)}<polyline fill="none" stroke="#4da3ff" '
            f'stroke-width="1.5" points="{pts}"/>'
            f'{err_marks}{"".join(xticks)}'
            f'<text x="{ml+iw//2}" y="{height-4}" font-size="12" '
            f'text-anchor="middle" fill="#ccc">disc position (MB) '
            f'&rarr; (inner hub &#8594; outer edge)</text>'
            f'<text x="14" y="{mt+ih//2}" font-size="12" fill="#ccc" '
            f'transform="rotate(-90 14 {mt+ih//2})" text-anchor="middle">'
            f'MB/s (median-smoothed)</text></svg>')


def _svg_error_strip(rows, width=1000, height=34):
    if not rows:
        return ""
    total = max(r["offset_mb"] for r in rows) or 1
    rects = []
    run_ok = None
    def flush(start, end, ok):
        if end > start:
            x = start / total * width
            w = max(1, (end - start) / total * width)
            rects.append(f'<rect x="{x:.1f}" y="6" width="{w:.1f}" '
                         f'height="{height-14}" fill="{"#3ddc68" if ok else "#ff5555"}"/>')
    for r in rows:
        if run_ok is None:
            run_ok, start = r["ok"], r["offset_mb"]
        elif r["ok"] != run_ok:
            flush(start, r["offset_mb"], run_ok)
            run_ok, start = r["ok"], r["offset_mb"]
    flush(start, total, run_ok)
    return (f'<svg width="{width}" height="{height}" '
            f'style="background:#111;border:1px solid #333">{"".join(rects)}'
            f'<text x="8" y="{height-2}" font-size="10" fill="#ccc">'
            f'surface readability (green = read OK, red = error)</text></svg>')


def _axis_top(needed):
    """Smallest round axis maximum that splits into four whole-number steps."""
    scale = 1
    while True:
        for step in (1, 2, 3, 5):
            if 4 * step * scale >= needed:
                return 4 * step * scale
        scale *= 10


def _svg_bars(points, end, limit, floor, colour, label, width=1000, height=230):
    """Bars for (sector, value) pairs. Each pixel column shows its worst value."""
    ml, mr, mt, mb = 55, 15, 15, 45
    iw, ih = width - ml - mr, height - mt - mb
    columns = [0] * iw
    for sector, value in points:
        x = min(iw - 1, sector * iw // max(end, 1))
        columns[x] = max(columns[x], value)
    ymax = _axis_top(max(floor, max(columns) * 1.05))
    base = mt + ih
    def Y(v): return base - v / ymax * ih
    grid = "".join(
        f'<line x1="{ml}" y1="{Y(ymax*i/4):.1f}" x2="{ml+iw}" y2="{Y(ymax*i/4):.1f}" '
        f'stroke="#333" stroke-width="0.5"/>'
        f'<text x="{ml-6}" y="{Y(ymax*i/4)+4:.1f}" font-size="11" text-anchor="end" '
        f'fill="#999">{ymax*i//4}</text>' for i in range(5))
    ticks = "".join(
        f'<text x="{ml+iw*i/4:.1f}" y="{height-24}" font-size="11" text-anchor="middle" '
        f'fill="#999">{end*2048/1048576*i/4:.0f}</text>' for i in range(5))
    bars = "".join(f"M{ml+x+.5},{base}V{Y(v):.1f}" for x, v in enumerate(columns) if v)
    line = ""
    if limit <= ymax:
        line = (f'<line x1="{ml}" y1="{Y(limit):.1f}" x2="{ml+iw}" y2="{Y(limit):.1f}" '
                f'stroke="#ff5555" stroke-width="1" stroke-dasharray="6 4"/>')
    return (f'<svg width="{width}" height="{height}" '
            f'style="background:#111;border:1px solid #333">{grid}'
            f'<path d="{bars}" stroke="{colour}" stroke-width="1"/>{line}{ticks}'
            f'<text x="{ml+iw//2}" y="{height-6}" font-size="12" text-anchor="middle" '
            f'fill="#ccc">disc position (MB)</text>'
            f'<text x="14" y="{mt+ih//2}" font-size="12" fill="#ccc" '
            f'transform="rotate(-90 14 {mt+ih//2})" text-anchor="middle">{label}</text></svg>')


def _table(values):
    return "<table>" + "".join(
        f"<tr><td>{html.escape(str(k))}</td><td>{html.escape(str(v))}</td></tr>"
        for k, v in values.items()) + "</table>"


def _write_page(path, title, body, footnote):
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>{html.escape(title)}</title>
<style>body{{background:#1a1a1a;color:#ddd;font-family:-apple-system,Helvetica,sans-serif;margin:24px}}
table{{border-collapse:collapse;margin:8px 0 20px}}td{{border:1px solid #444;padding:4px 12px}}
td:first-child{{color:#9ab}}h1{{font-size:22px}}h3{{margin-bottom:4px}}</style></head>
<body><h1>{html.escape(title)}</h1>
<p>Generated by PitGlyph {VERSION} · {time.strftime('%Y-%m-%d %H:%M:%S')}</p>
{body}
<p style="color:#888;font-size:12px">{footnote}</p>
</body></html>
""")
    return path


def write_quality_report(path, title, samples, stats, end, details, stopped=None):
    warning = (f'<p style="color:#ffb454">Partial scan: {html.escape(stopped)}</p>'
               if stopped else "")
    body = f"""{warning}<h3>PI errors, summed over 8 ECC blocks (limit {PI8_LIMIT})</h3>
{_svg_bars(sum_pi8(samples), end, PI8_LIMIT, 10, "#4da3ff", "PI errors")}
<h3>PI failures per ECC block (limit {PIF_LIMIT})</h3>
{_svg_bars([(s[0], s[2]) for s in samples], end, PIF_LIMIT, PIF_LIMIT + 1, "#3ddc68", "PI failures")}
<h3>Summary</h3>{_table(stats)}
<h3>Drive and disc</h3>{_table(details)}"""
    return _write_page(path, title, body,
                       "Counts come from the drive's own error correction, so they vary between "
                       "drives and read speeds. Compare discs on the same drive at the same speed.")


def write_report(path, title, stats, rows, errors, hash_result=None,
                 seek_rows=None, seek_stats=None, extra=None):
    def row(k, v):
        return f"<tr><td>{html.escape(str(k))}</td><td>{html.escape(str(v))}</td></tr>"
    stat_rows = "".join(row(k, v) for k, v in stats.items())
    extra_rows = ""
    if extra:
        extra_rows = "".join(row(k, v) for k, v in extra.items())
    hash_html = ""
    if hash_result is not None:
        match = hash_result.get("match")
        verdict = "MATCH" if match else ("MISMATCH" if match is False else "")
        hash_html = (f"<h3>Image verification</h3><table>"
                     f"{row('disc SHA256', hash_result.get('disc',''))}"
                     f"{row('image SHA256', hash_result.get('iso',''))}"
                     f"{row('result', verdict)}</table>")
    seek_html = ""
    if seek_stats:
        seek_html = f"<h3>Access / seek test</h3><table>{''.join(row(k,v) for k,v in seek_stats.items())}</table>"
    body = f"""<h3>Transfer rate (DiscSpeed transfer-test equivalent)</h3>
{_svg_transfer(rows, errors)}
{_svg_error_strip(rows)}
<h3>Summary</h3><table>{stat_rows}</table>
{hash_html}{seek_html}
{("<h3>Device / media</h3><table>" + extra_rows + "</table>") if extra_rows else ""}"""
    return _write_page(path, title, body,
                       "Transfer-rate and read-error results are timed block reads. They are not "
                       "PI error counts; use the quality command for those.")


def load_csv(path):
    rows, errors = [], []
    with open(path) as f:
        for rec in csv.DictReader(f):
            ok = rec["status"] == "ok" if "status" in rec else rec.get("ok", "True") == "True"
            rows.append({"offset_mb": float(rec["offset_mb"]),
                         "seconds": float(rec["seconds"]),
                         "mbps": float(rec["mbps"]), "ok": ok})
            if not ok:
                errors.append((int(float(rec["offset_mb"]) * 1048576), 5))
    return rows, errors


# --------------------------------------------------------------------------
# commands

def cmd_list(args):
    devs = list_devices()
    if args.json:
        print(json.dumps(devs, indent=2))
        return 0
    for d in devs:
        print(f"{d['bsd_name']:8} {d['raw']:14} {d['media_name'] or '-':28} "
              f"{d['size_bytes']/1e9:.2f} GB  mounted={d['mounted']} "
              f"fs={d['file_system'] or '-'} erasable={d['erasable']}")
    return 0


def default_selector(dev):
    if dev:
        return dev
    return "IODVDServices/0"


def cmd_info(args):
    selector = default_selector(args.device)
    try:
        with MMCSession(selector) as session:
            try:
                wait_ready(session)
                state = "ready"
            except MMCError as e:
                state = str(e)
            info = gather_info(session)
            info["drive_state"] = state
            info["transport"] = "macscsi (IOKit SCSITaskLib)"
    except MMCError as e:
        info = gather_info_fallback(selector)
        if info is None:
            print(f"error: {e}", file=sys.stderr)
            return 1
        info["transport"] = f"dvd+rw-mediainfo fallback ({e})"
    print(json.dumps(info, indent=2, default=str))
    return 0


def cmd_quality(args):
    selector = default_selector(args.device)
    if bsd_name(selector):
        ensure_unmounted(selector, unmount=args.unmount)
    try:
        with MMCSession(selector) as session:
            return run_quality(session, args)
    except MMCError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


def run_quality(session, args):
    wait_ready(session)
    info = gather_info(session)
    config = info["get_configuration"]
    blocks = info["capacity"].get("blocks", 0)
    media_id = info.get("media_id")
    details = {
        "drive": "{vendor} {product} {revision}".format(**info["inquiry"]),
        "disc": config.get("current_profile_name", "unknown"),
        "manufacturer code": media_id if isinstance(media_id, str) else "not reported",
        "size": f"{blocks * 2048 / 1048576:.0f} MB",
    }
    for label, value in details.items():
        print(f"{label.capitalize() + ':':19}{value}")
    if config.get("current_profile") not in DVD_PROFILES:
        raise MMCError("the quality scan only covers DVDs so far")
    if info["disc_information"].get("disc_status") == "blank" or not blocks:
        raise MMCError("this disc has nothing on it to scan")

    seek_to(session, 0)
    first = session.execute(READ_ERROR_COUNTS, alloc=16)
    if not first.ok:
        print(f"Error counts:      not supported. The drive refused the Lite-On/MediaTek "
              f"command ({first.sense_str()}).")
        return 2
    lba, pie, pif = parse_error_counts(first.data)
    print(f"Error counts:      supported. First reply {first.data.hex()} "
          f"= sector {lba}, {pie} PI errors, {pif} PI failures")
    if lba >= blocks:
        raise MMCError("that position is not on the disc, so this drive must use a "
                       "different reply format")
    if args.probe_only:
        return 0

    end = min(blocks, args.mb * 512) if args.mb else blocks
    if not set_read_speed(session, args.speed, blocks - 1):
        print("The drive refused the speed request, so it will choose its own.")
    print(f"Scanning {end * 2048 / 1048576:.0f} MB at {args.speed:g}x. Ctrl-C stops and saves.")

    def progress(sample):
        print(f"\r{100 * sample[0] / end:5.1f}%  sector {sample[0]:>8}", end="", flush=True)
    samples, stopped = scan_quality(session, end, on_progress=progress)
    print()
    if not samples:
        raise MMCError(f"no readings: {stopped}")
    if stopped:
        print(f"Partial scan: {stopped}")

    os.makedirs(args.out_dir, exist_ok=True)
    base = os.path.join(args.out_dir, f"pitglyph-quality-{time.strftime('%Y%m%d-%H%M%S')}")
    with open(base + ".csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["sector", "pi_errors", "pi_failures", "seconds"])
        w.writerows((lba, pie, pif, f"{t:.4f}") for lba, pie, pif, t in samples)
    stats = quality_stats(samples)
    write_quality_report(base + ".html", f"Disc quality - {details['manufacturer code']}",
                         samples, stats, end, details, stopped)
    summary = {"stats": stats, "stopped": stopped, "details": details,
               "csv": base + ".csv", "report": base + ".html"}
    with open(base + ".json", "w") as f:
        json.dump(summary, f, indent=2)
    print(json.dumps(summary, indent=2))
    return 0


def _device_blocks(dev):
    b = bsd_name(dev)
    if not b:
        raise SystemExit("need a BSD device for raw scans (e.g. disk5)")
    info = diskutil_plist("info", f"/dev/{b}")
    size = int(info.get("Size") or info.get("DiskSize", 0) or 0)
    block = int(info.get("DeviceBlockSize", 2048) or 2048)
    if block != 2048:
        raise SystemExit(f"unexpected block size {block} (optical media is 2048)")
    return size // 2048


def cmd_transfer(args, surface=False):
    ensure_unmounted(args.device, unmount=args.unmount)
    blocks = args.blocks or _device_blocks(args.device)
    if args.iso:
        blocks = min(blocks, os.path.getsize(args.iso) // 2048)
    os.makedirs(args.out_dir, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    base = os.path.join(args.out_dir, f"pitglyph-{stamp}")
    def progress(done, total, last, nerr):
        print(f"\r{done*2048/1048576:8.0f} MiB / {total*2048/1048576:.0f} MiB "
              f"({100*done/total:5.1f}%)  {last['mbps']:5.2f} MB/s  errors={nerr}",
              end="", flush=True)
    print(f"Scanning {blocks*2048/1048576:.0f} MiB from {raw_path(args.device)} ...")
    rows, errors, digest, elapsed = scan_raw(
        args.device, blocks, chunk_blocks=args.chunk_mib * 512,
        iso_path=args.iso, on_progress=progress)
    print()
    csv_path = base + ".csv"
    with open(csv_path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["offset_mb", "seconds", "mbps", "status"])
        for r in rows:
            w.writerow([f"{r['offset_mb']:.3f}", f"{r['seconds']:.4f}",
                        f"{r['mbps']:.3f}", "ok" if r["ok"] else "error"])
    stats = scan_stats(rows, elapsed)
    stats["bad_blocks"] = len(errors)
    hash_result = None
    if args.iso:
        expected = iso_sha256(args.iso)
        hash_result = {"disc": digest, "iso": expected, "match": digest == expected}
        stats["sha256_match"] = hash_result["match"]
    seek_stats = seek_rows = None
    if args.seek:
        seek_stats, seek_rows = seek_test(args.device, blocks)
    extra = {"device": args.device}
    if args.iso:
        extra["image"] = args.iso
    report = write_report(base + ".html",
                          f"PitGlyph scan - {args.device}",
                          stats, rows, errors, hash_result=hash_result,
                          seek_rows=seek_rows, seek_stats=seek_stats,
                          extra=extra)
    summary = {"stats": stats, "csv": csv_path, "report": report,
               "sha256": hash_result}
    with open(base + ".json", "w") as f:
        json.dump(summary, f, indent=2, default=str)
    print(json.dumps(summary, indent=2, default=str))
    return 0 if not errors and (hash_result is None or hash_result["match"]) else 2


def cmd_seek(args):
    ensure_unmounted(args.device, unmount=args.unmount)
    blocks = args.blocks or _device_blocks(args.device)
    stats, rows = seek_test(args.device, blocks, samples=args.samples)
    print(json.dumps(stats, indent=2))
    return 0


def cmd_erase(args):
    if not args.yes:
        raise SystemExit("refusing to erase without --yes (this destroys the disc contents)")
    cmd = ["cdrecord", f"dev={args.cdrecord_dev}", f"blank={args.type}"]
    if args.force:
        cmd.append("-force")
    cmd.append("-v")
    print("running:", " ".join(cmd), flush=True)
    return subprocess.call(cmd)


def cmd_burn(args):
    if not args.yes:
        raise SystemExit("refusing to burn without --yes")
    if not os.path.isfile(args.iso):
        raise SystemExit(f"no such image: {args.iso}")
    if args.dvd_compat_growisofs:
        cmd = ["sudo", "growisofs", "-dvd-compat", "-dvd-compat",
               f"-speed={args.speed}", "-Z",
               f"{args.device}={args.iso}"]
    else:
        cmd = ["cdrecord", f"dev={args.cdrecord_dev}", "-dao",
               f"-speed={args.speed}", "-v", args.iso]
    print("running:", " ".join(cmd), flush=True)
    return subprocess.call(cmd)


def cmd_report(args):
    rows, errors = load_csv(args.csv)
    elapsed = sum(r["seconds"] for r in rows)
    stats = scan_stats(rows, elapsed)
    stats["bad_blocks"] = len(errors)
    write_report(args.out, f"PitGlyph report - {args.csv}",
                 stats, rows, errors)
    print(args.out)
    return 0


# --------------------------------------------------------------------------

def main(argv=None):
    p = argparse.ArgumentParser(prog="pitglyph",
        description="Nero DiscSpeed / KProbe-style optical diagnostics for macOS")
    sub = p.add_subparsers(dest="cmd", required=True)

    pl = sub.add_parser("list", help="list external drives")
    pl.add_argument("--json", action="store_true")
    pl.set_defaults(fn=cmd_list)

    pi = sub.add_parser("info", help="drive/disc info via MMC (macscsi)")
    pi.add_argument("device", nargs="?", default=None,
                    help="disk5, /dev/rdisk5 or IODVDServices/0")
    pi.add_argument("--json", action="store_true")
    pi.add_argument("--unmount", action="store_true",
                    help="unmount volume first (exclusive MMC access)")
    pi.set_defaults(fn=lambda a: (ensure_unmounted(a.device, a.unmount)
                                   if bsd_name(a.device or "") else None,
                                   cmd_info(a))[1])

    pq = sub.add_parser("quality", help="PI error / PI failure scan of a DVD")
    pq.add_argument("device", nargs="?", default=None)
    pq.add_argument("--unmount", action="store_true",
                    help="unmount the disc first (needed if it is mounted)")
    pq.add_argument("--probe-only", action="store_true",
                    help="only check whether the drive can report error counts")
    pq.add_argument("--speed", type=float, default=4, help="read speed, default 4x")
    pq.add_argument("--mb", type=int, default=0,
                    help="stop after this many MB (default: whole disc)")
    pq.add_argument("--out-dir", default=".")
    pq.set_defaults(fn=cmd_quality)

    for name, surf in (("transfer", False), ("surface", True)):
        ps = sub.add_parser(name, help="timed sequential read scan" +
                            (" + error map" if surf else ""))
        ps.add_argument("device")
        ps.add_argument("--blocks", type=int, default=0,
                        help="2048-byte blocks to read (default: whole disc)")
        ps.add_argument("--chunk-mib", type=int, default=1)
        ps.add_argument("--iso", default=None,
                        help="image file to hash-verify against the read data")
        ps.add_argument("--out-dir", default=".")
        ps.add_argument("--unmount", action="store_true")
        ps.add_argument("--seek", action="store_true",
                        help="also run the seek/access test afterwards")
        ps.set_defaults(fn=lambda a, s=surf: cmd_transfer(a, surface=s))

    pk = sub.add_parser("seek", help="random access-time test")
    pk.add_argument("device")
    pk.add_argument("--blocks", type=int, default=0)
    pk.add_argument("--samples", type=int, default=120)
    pk.add_argument("--unmount", action="store_true")
    pk.set_defaults(fn=cmd_seek)

    pe = sub.add_parser("erase", help="blank a rewritable disc (cdrecord)")
    pe.add_argument("device", nargs="?", default=None)
    pe.add_argument("--type", choices=["fast", "full", "all"], default="fast")
    pe.add_argument("--cdrecord-dev", default="IODVDServices/0")
    pe.add_argument("--force", action="store_true")
    pe.add_argument("--yes", action="store_true", help="required: destructive")
    pe.set_defaults(fn=cmd_erase)

    pb = sub.add_parser("burn", help="burn an ISO image (DAO)")
    pb.add_argument("device")
    pb.add_argument("iso")
    pb.add_argument("--speed", type=int, default=0, help="0 = drive default")
    pb.add_argument("--cdrecord-dev", default="IODVDServices/0")
    pb.add_argument("--dvd-compat-growisofs", action="store_true",
                    help="use sudo growisofs -dvd-compat -dvd-compat (DAO) instead")
    pb.add_argument("--yes", action="store_true", help="required: writes a disc")
    pb.set_defaults(fn=cmd_burn)

    pr = sub.add_parser("report", help="regenerate HTML report from a scan CSV")
    pr.add_argument("csv")
    pr.add_argument("--out", default="report.html")
    pr.set_defaults(fn=cmd_report)

    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
