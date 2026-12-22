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

The Windows tools this is modelled on (Nero DiscSpeed, Lite-On KProbe,
ImgBurn's quality scan) talk to the drive over ASPI/SPTI with raw MMC
commands. The macOS equivalent used here is IOKit's SCSITaskDeviceInterface
(see src/macscsi.c - the `macscsi` helper), plus /dev/rdiskN block reads
after the volume is unmounted via DiskArbitration (`diskutil`).

Commands:
  list                       enumerate external drives (diskutil -plist)
  info      <dev>            INQUIRY / GET CONFIGURATION / READ DISC INFO /
                             READ DVD STRUCTURE / FORMAT CAPACITIES /
                             READ TRACK INFO / READ CAPACITY via macscsi
  transfer  <dev>            timed sequential read -> transfer-rate curve
  surface   <dev>            same pass + bad-block map (+ISO hash verify)
  seek      <dev>            random-access timing (DiscSpeed access-time test)
  quality   <dev>            chipset detection + vendor-command probe
  erase     <dev>            blank a rewritable disc (cdrecord backend)
  burn      <dev> <iso>      burn an image DAO (cdrecord backend)

<dev> is a BSD name (disk5, /dev/rdisk5) or an IOKit service selector
(IODVDServices/0). Raw scans need the BSD name and an unmounted volume.

True PIE/PIF "quality" numbers are NOT standard MMC: each chipset family
(Lite-On, Pioneer, BenQ, ...) exposes them through proprietary vendor
commands, usually only on internal ATAPI models with specific firmware.
`quality` implements the detection/probe framework for those command sets;
see docs/ARCHITECTURE.md for the full picture and limitations.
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
import tempfile
import time

VERSION = "0.1.0"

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
# MMC parsers (pure functions, unit-tested)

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
    if len(data) < 16:
        raise ValueError("short READ DISC INFORMATION data")
    status_code = data[2] & 0x03
    status = {0: "complete", 1: "incomplete", 2: "blank"}.get(status_code,
                                                             f"unknown({status_code})")
    return {
        "disc_status": status,
        "sessions": data[3],
        "first_track_in_last_session": data[4],
        "last_track": data[5],
        "last_session_lead_in_lba": struct.unpack(">I", data[7:11])[0],
        "last_lead_out_lba": struct.unpack(">I", data[11:15])[0],
    }


def parse_track_information(data):
    if len(data) < 22:
        raise ValueError("short READ TRACK INFORMATION data")
    state_code = data[5] & 0x03
    state = {0: "blank", 1: "invisible/incremental", 2: "complete",
             3: "complete/damaged"}.get(state_code, f"unknown({state_code})")
    return {
        "track_number": data[2] & 0x3F,
        "session_number": data[3],
        "track_mode": data[4] & 0x0F,
        "track_state": state,
        "track_start_lba": struct.unpack(">I", data[6:10])[0],
        "next_writable_lba": struct.unpack(">I", data[10:14])[0],
        "free_blocks": struct.unpack(">I", data[14:18])[0],
        "track_size_blocks": struct.unpack(">I", data[18:22])[0],
    }


def parse_format_capacities(data):
    if len(data) < 12:
        raise ValueError("short READ FORMAT CAPACITIES data")
    nbytes = struct.unpack(">H", data[2:4])[0]
    out = []
    for off in range(4, min(len(data), 4 + nbytes), 8):
        chunk = data[off:off + 8]
        if len(chunk) < 8:
            break
        descriptor_type = chunk[0] >> 5
        blocks = struct.unpack(">I", chunk[0:4])[0] & 0x1FFFFFFF
        out.append({"type": descriptor_type, "blocks": blocks})
    return out


PROFILE_NAMES = {
    0x0001: "No media", 0x0002: "Removable disc", 0x0008: "CD-ROM",
    0x0009: "CD-R", 0x000A: "CD-RW", 0x0010: "DVD-ROM", 0x0011: "DVD-R SR",
    0x0012: "DVD-RAM", 0x0013: "DVD-R DL SR", 0x0014: "DVD-R DL JR",
    0x0015: "DVD-RW SR", 0x0016: "DVD-RW RO", 0x0017: "DVD-RW DL",
    0x001A: "DVD+RW", 0x001B: "DVD+R", 0x0020: "DVD+RW DL",
    0x0021: "DVD+R DL", 0x0040: "BD-ROM", 0x0041: "BD-R SRM",
    0x0042: "BD-R RRM", 0x0043: "BD-RE",
}


def parse_get_configuration(data):
    if len(data) < 8:
        raise ValueError("short GET CONFIGURATION data")
    current_profile = struct.unpack(">H", data[4:6])[0]
    features = []
    profiles = []
    off = 8
    while off + 4 <= len(data):
        fnum = struct.unpack(">H", data[off:off + 2])[0]
        ver_byte, addlen = data[off + 2], data[off + 3]
        body = data[off + 4:off + 4 + addlen]
        features.append({"feature": fnum, "version": ver_byte & 0x0F,
                         "current": bool(ver_byte & 0x80),
                         "additional_length": addlen})
        if fnum == 0x0000:  # Profile List
            for i in range(0, len(body) - 3, 4):
                pno = struct.unpack(">H", body[i:i + 2])[0]
                profiles.append({
                    "profile": pno,
                    "name": PROFILE_NAMES.get(pno, f"0x{pno:04X}"),
                    "current": bool(body[i + 3] & 0x01),
                })
        off += 4 + addlen
        if addlen == 0 and fnum == 0xFFFF:
            break
    return {
        "current_profile": current_profile,
        "current_profile_name": PROFILE_NAMES.get(current_profile,
                                                  f"0x{current_profile:04X}"),
        "profiles": profiles,
        "features": features,
    }


def parse_dvd_structure_physical(data):
    """READ DVD STRUCTURE format 0 (physical format information), 16 bytes."""
    if len(data) < 16:
        raise ValueError("short DVD STRUCTURE data")
    book = data[4] & 0x0F
    names = {0: "DVD-ROM", 1: "DVD-R/DVD-RW", 2: "DVD-RAM", 9: "DVD+RW",
             10: "DVD+R", 11: "DVD+R DL"}
    return {
        "book_type": book,
        "book_type_name": names.get(book, f"0x{book:X}"),
        "part_version": data[5] >> 4,
        "disk_size_code": data[5] & 0x0F,
        "manufacturer_id": _ascii(data[9:13]),
    }


# --------------------------------------------------------------------------
# macscsi helper wrapper (IOKit SCSITaskDeviceInterface)

class MMCError(RuntimeError):
    pass


class MMCResult:
    def __init__(self, status, sense, data, transferred, returncode):
        self.status = status          # SCSITaskStatus (0x00 = GOOD)
        self.sense = sense            # bytes (18)
        self.data = data
        self.transferred = transferred
        self.returncode = returncode

    @property
    def ok(self):
        return self.status == 0x00

    def sense_str(self):
        s = self.sense
        if len(s) < 14:
            return "no sense"
        key, asc, ascq = s[2] & 0x0F, s[12], s[13]
        return f"sense key=0x{key:02x} ASC=0x{asc:02x} ASCQ=0x{ascq:02x} ({s.hex()})"


def mmc_execute(selector, cdb, alloc=0, direction="in", timeout_ms=60000,
                data_in=None, exclusive=True):
    helper = find_macscsi()
    if not helper:
        raise MMCError("macscsi helper not found - build it first: make (see README)")
    with tempfile.TemporaryDirectory() as td:
        data_file = os.path.join(td, "data.bin")
        cmd = [helper, "--device", selector, "--cdb", bytes(cdb).hex(),
               "--alloc", str(alloc), "--dir", direction,
               "--timeout-ms", str(timeout_ms),
               "--exclusive", "1" if exclusive else "0"]
        if alloc > 0 and direction == "in":
            cmd += ["--data-out", data_file]
        if data_in is not None:
            cmd += ["--data-in", data_in]
        rc, out, err = run(cmd, timeout=timeout_ms / 1000 + 30)
        text = out.decode("utf-8", "replace")
        fields = dict(re.findall(r"(\w+)=([^\s]+)", text))
        status = int(fields.get("STATUS", "0xff"), 16)
        sense = bytes.fromhex(fields.get("SENSE_HEX", "")) if fields.get("SENSE_HEX") else b""
        transferred = int(fields.get("TRANSFERRED", "0"))
        data = b""
        if alloc > 0 and direction == "in" and os.path.isfile(data_file):
            with open(data_file, "rb") as f:
                data = f.read()
        if rc == 4:
            raise MMCError("device busy / volume mounted - unmount it first "
                           "(diskutil unmountDisk) so exclusive MMC access is granted")
        if rc == 3 and status == 0xFF:
            raise MMCError(f"transport failure: {text.strip()} "
                           f"{err.decode('utf-8', 'replace').strip()}")
        return MMCResult(status, sense, data, transferred, rc)


def mmc_ok(selector, cdb, alloc=0, **kw):
    r = mmc_execute(selector, cdb, alloc=alloc, **kw)
    if not r.ok:
        raise MMCError(f"command {bytes(cdb).hex()} failed: {r.sense_str()}")
    return r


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
# info / quality

def gather_info(selector):
    """Collect the DiscSpeed 'drive + disc info' panel via standard MMC."""
    info = {}
    r = mmc_ok(selector, bytes([0x12, 0, 0, 0, 36, 0]), alloc=36)
    info["inquiry"] = parse_inquiry(r.data[:max(r.transferred, 36)])
    try:
        r = mmc_execute(selector, bytes([0x00, 0, 0, 0, 0, 0]), alloc=0,
                        direction="none")
        info["test_unit_ready"] = {"ok": r.ok, "sense": r.sense_str()}
    except MMCError as e:
        info["test_unit_ready"] = {"ok": False, "error": str(e)}
    commands = [
        ("get_configuration", bytes([0x46, 0, 0, 0, 0, 0, 0x08, 0x00, 0, 0]),
         2048, parse_get_configuration),
        ("disc_information", bytes([0x51, 0, 0, 0, 0, 0, 0, 0, 0x20, 0]),
         2048, parse_disc_information),
        ("format_capacities", bytes([0x23, 0, 0, 0, 0, 0, 0, 0, 0x20, 0]),
         2048, parse_format_capacities),
        ("capacity", bytes([0x25, 0, 0, 0, 0, 0, 0, 0, 0, 0]),
         8, parse_read_capacity),
        ("track_1", bytes([0x52, 0x01, 0, 0, 0, 1, 0, 0, 0x20, 0]),
         2048, parse_track_information),
        ("dvd_structure_physical", bytes([0xAD, 0, 0, 0, 0, 0, 0x10, 0, 0, 0]),
         2048, parse_dvd_structure_physical),
    ]
    for name, cdb, alloc, parser in commands:
        try:
            r = mmc_execute(selector, cdb, alloc=alloc)
            if r.ok:
                info[name] = parser(r.data)
            else:
                info[name] = {"error": r.sense_str()}
        except Exception as e:  # keep going: drives omit optional commands
            info[name] = {"error": str(e)}
    return info


CHIPSETS = [
    {
        "family": "Lite-On (KProbe)",
        "match": ["LITE-ON", "ATAPI", "SDRW", "DS-8", "DH-"],
        "windows_tools": "Lite-On KProbe, Nero DiscSpeed (quality scan on supported models)",
        "notes": "PIE/PIF/jitter via proprietary vendor commands; only certain "
                 "internal ATAPI models/firmware expose them. USB slim "
                 "Lite-On-derived drives generally do not.",
    },
    {
        "family": "Pioneer",
        "match": ["PIONEER", "DVR-"],
        "windows_tools": "Nero DiscSpeed quality scan, Pioneer DiscRecorder diagnostics",
        "notes": "DiscSpeed quality scan supported on many Pioneer burners via "
                 "vendor commands over ATAPI (SPTI).",
    },
    {
        "family": "BenQ/Philips",
        "match": ["BENQ", "DW-", "PHILIPS"],
        "windows_tools": "QScan, Nero DiscSpeed quality scan",
        "notes": "BenQ drives expose PIE/PIF counts; DiscSpeed quality scan supported.",
    },
    {
        "family": "Samsung/Toshiba (TSST)",
        "match": ["SAMSUNG", "TSST", "TOSHIBA", "TS-L"],
        "windows_tools": "Nero DiscSpeed (transfer/access tests; quality on some models)",
        "notes": "Quality-scan support is model-dependent.",
    },
]


def match_chipset(inquiry):
    hay = f"{inquiry.get('vendor','')} {inquiry.get('product','')}".upper()
    for c in CHIPSETS:
        if any(m in hay for m in c["match"]):
            return c
    return None


def parse_mediainfo_text(text):
    """Fallback parser for dvd+rw-mediainfo output (used when the macscsi
    IOKit plug-in transport is unavailable, e.g. macOS 15 returns
    kIOReturnNoResources from IOCreatePlugInInterfaceForService)."""
    out = {"source": "dvd+rw-mediainfo (fallback - macscsi transport unavailable)"}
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


def quality_probe(selector):
    try:
        info = gather_info(selector)
        probe_transport = "macscsi (IOKit SCSITaskDeviceInterface)"
    except MMCError:
        info = gather_info_fallback(selector)
        probe_transport = "unavailable (macscsi plug-in creation failed)"
        if info is None:
            info = {"inquiry": {}}
    info.setdefault("transport", probe_transport)
    inq = info.get("inquiry", {})
    chipset = match_chipset(inq)
    # Empirical transport probe: standard READ BUFFER (0x3C), harmless read.
    probe = {"command": "READ BUFFER mode=0 id=0 len=4", "result": None}
    try:
        r = mmc_execute(selector,
                        bytes([0x3C, 0, 0, 0, 0, 0, 0, 0, 0, 4]), alloc=4)
        probe["result"] = ("GOOD - drive answered vendor-adjacent command"
                           if r.ok else f"CHECK CONDITION: {r.sense_str()}")
    except MMCError as e:
        probe["result"] = (f"transport unavailable ({e}); falling back to "
                             f"dvd+rw-mediainfo/discutil data")
    return {
        "transport": probe_transport,
        "inquiry": inq,
        "chipset_family": chipset["family"] if chipset else "unknown",
        "chipset_info": chipset,
        "read_buffer_probe": probe,
        "pie_pif_quality_scan": (
            "implemented for this chipset" if False else
            "not available: PIE/PIF counters need chipset-specific vendor "
            "commands exposed by the drive firmware (and usually an internal "
            "ATAPI connection). Use transfer + surface tests instead; see "
            "docs/ARCHITECTURE.md."),
        "disc_status": info.get("disc_information", {}).get("disc_status"),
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
    doc = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>{html.escape(title)}</title>
<style>body{{background:#1a1a1a;color:#ddd;font-family:-apple-system,Helvetica,sans-serif;margin:24px}}
table{{border-collapse:collapse;margin:8px 0 20px}}td{{border:1px solid #444;padding:4px 12px}}
td:first-child{{color:#9ab}}h1{{font-size:22px}}h3{{margin-bottom:4px}}</style></head>
<body><h1>{html.escape(title)}</h1>
<p>Generated by PitGlyph {VERSION} · {time.strftime('%Y-%m-%d %H:%M:%S')}</p>
<h3>Transfer rate (DiscSpeed transfer-test equivalent)</h3>
{_svg_transfer(rows, errors)}
{_svg_error_strip(rows)}
<h3>Summary</h3><table>{stat_rows}</table>
{hash_html}{seek_html}
{("<h3>Device / media</h3><table>" + extra_rows + "</table>") if extra_rows else ""}
<p style="color:#888;font-size:12px">Transfer-rate and read-error results are "
"empirical (timed block reads). They are not PIE/PIF error counts - those "
"vendor diagnostics are chipset/firmware specific; see docs/ARCHITECTURE.md.</p>
</body></html>"""
    with open(path, "w") as f:
        f.write(doc)
    return path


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
        info = gather_info(selector)
        info["transport"] = "macscsi (IOKit SCSITaskDeviceInterface)"
    except MMCError as e:
        info = gather_info_fallback(selector)
        if info is None:
            print(f"MMC via macscsi failed: {e}", file=sys.stderr)
            print("fallback dvd+rw-mediainfo also unavailable. Build the "
                  "helper with `make`, unmount the volume first "
                  "(discspeed info --unmount), or check the device "
                  "selector (see `discspeed list`).", file=sys.stderr)
            return 1
        info["transport"] = ("dvd+rw-mediainfo fallback (macscsi plug-in "
                             f"creation failed: {e})")
    if args.json:
        print(json.dumps(info, indent=2, default=str))
    else:
        print(json.dumps(info, indent=2, default=str))
    return 0


def cmd_quality(args):
    selector = default_selector(args.device)
    result = quality_probe(selector)
    if args.json:
        print(json.dumps(result, indent=2, default=str))
    else:
        print(json.dumps(result, indent=2, default=str))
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
    base = os.path.join(args.out_dir, f"discspeed-{stamp}")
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

    pq = sub.add_parser("quality", help="chipset detection + quality-scan probe")
    pq.add_argument("device", nargs="?", default=None)
    pq.add_argument("--json", action="store_true")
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
