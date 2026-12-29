# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""MMC commands and replies.

Pure functions: command builders return bytes, parsers take bytes. Nothing here
talks to a drive. Layouts are from MMC-6.
"""

import struct

SECTOR = 2048
CD_SECTOR = 2352         # with the parts around the data, or all of an audio sector


# --------------------------------------------------------------------------
# commands

TEST_UNIT_READY = bytes(6)
INQUIRY = bytes([0x12, 0, 0, 0, 36, 0])
READ_CAPACITY = bytes([0x25] + [0] * 9)


def get_configuration(alloc=4096):
    return struct.pack(">BBHBBBHB", 0x46, 0, 0, 0, 0, 0, alloc, 0)


def read_disc_information(alloc=34):
    return struct.pack(">B6xHB", 0x51, alloc, 0)


def read_track_information(track=1, alloc=36):
    return struct.pack(">BBIBHB", 0x52, 1, track, 0, alloc, 0)


def read_format_capacities(alloc=252):
    return struct.pack(">B6xHB", 0x23, alloc, 0)


def read_disc_structure(fmt, alloc, blu_ray=False):
    return struct.pack(">BBIBBHBB", 0xAD, 1 if blu_ray else 0, 0, 0, fmt, alloc, 0, 0)


def read_atip(alloc=28):
    return struct.pack(">BBB4xHB", 0x43, 0x02, 0x04, alloc, 0)


def read_last_session():
    """READ TOC format 1: where the last session starts."""
    return bytes([0x43, 0, 0x01, 0, 0, 0, 0, 0, 12, 0])


def read_toc(alloc=804):
    """READ TOC format 0: the tracks of the disc."""
    return struct.pack(">B6xHB", 0x43, alloc, 0)


def get_write_speeds(alloc=1032):
    """GET PERFORMANCE type 3: the write speeds this drive offers for this disc."""
    return struct.pack(">BBI2xHBB", 0xAC, 0, 0, (alloc - 8) // 16, 0x03, 0)


def get_write_performance(alloc=1032):
    """GET PERFORMANCE type 0, nominal write performance. Tolerance 10b, Write 1, Except 00b."""
    return struct.pack(">BBI2xHBB", 0xAC, 0x14, 0, (alloc - 8) // 16, 0, 0)


def seek(lba):
    return struct.pack(">BBI4x", 0x2B, 0, lba)


def read_10(lba, count):
    return struct.pack(">BBIBHB", 0x28, 0, lba, 0, count, 0)


def read_cd(lba, count):
    """Whole CD sectors, data or audio."""
    return struct.pack(">BBI", 0xBE, 0, lba) + count.to_bytes(3, "big") + bytes([0xF8, 0, 0])


def start_stop(start):
    return bytes([0x1B, 0, 0, 0, 0x01 if start else 0x00, 0])


ALLOW_REMOVAL = bytes([0x1E, 0, 0, 0, 0, 0])
EJECT = bytes([0x1B, 0, 0, 0, 0x02, 0])


def set_streaming():
    return bytes([0xB6, 0, 0, 0, 0, 0, 0, 0, 0, 0, 28, 0])


def streaming_limits(kbps, last_lba, write_kbps=None, *, exact=False):
    """Parameter data for SET STREAMING: this many kB in 1000 ms, whole disc.
    Writing gets the same speed as reading, unless it is given its own."""
    return struct.pack(">B3x6I", 2 if exact else 0, 0, last_lba, kbps, 1000, write_kbps or kbps, 1000)


RESTORE_SPEEDS = bytes([4]) + bytes(27)     # RDD in the SET STREAMING performance descriptor


def set_cd_speed(kbps, cav=False, write_kbps=0xFFFF):
    return struct.pack(">BBHH5xB", 0xBB, 1 if cav else 0, min(kbps, 0xFFFF), min(write_kbps, 0xFFFF), 0)


# --------------------------------------------------------------------------
# commands: writing. writer.py knows which ones a disc needs, and in what order

ECC = 16                # sectors in one error correction block of a DVD
CD_GAP = 150            # sectors before the first one of a CD, which have to be written too

CALIBRATE = bytes([0x54, 0x01, 0, 0, 0, 0, 0, 0, 0, 0])
FLUSH = bytes([0x35, 0, 0, 0, 0, 0, 0, 0, 0, 0])
START_FLUSH = bytes([0x35, 0x02, 0, 0, 0, 0, 0, 0, 0, 0])            # returns at once
STOP_FORMATTING, CLOSE_TRACK, CLOSE_SESSION, CLOSE_DISC_SHORT, CLOSE_DISC = 0, 1, 2, 5, 6


def write_10(lba, count):
    """A sector before the start of a CD has a negative number."""
    return struct.pack(">BBIBHB", 0x2A, 0, lba & 0xFFFFFFFF, 0, count, 0)


def _mode_select(page):
    """MODE SELECT for one page, for as long as the drive has power. Returns the command and
    its data."""
    data = bytes(8) + bytes(page)
    return struct.pack(">BB5xHB", 0x55, 0x10, len(data), 0), data


WRITE_PARAMETERS = 0x05     # the page with them
TEST_WRITE = 0x10           # in its first byte: go through it with the laser on low


def write_parameters(simulate=False, cd=False, protect=True, in_steps=False):
    """MODE SELECT with page 05h: the whole disc in one go, or a DVD-R or DVD-RW in as many
    steps as it takes. CDs, DVD-R and DVD-RW need it. DVD+R must not get it. With `protect`,
    no harm is done if the drive's buffer runs empty. The cue sheet of a CD has the kind of
    track and sector. Returns the command and its data."""
    page = bytearray(52)
    page[:3] = (WRITE_PARAMETERS, 50,
                (0x20 if in_steps else 0x02) | (0x40 if protect else 0) | (TEST_WRITE if simulate else 0))
    page[3:5] = (0, 0) if cd else (0x05, 0x08)
    if in_steps:
        page[3] |= 0xE0                 # there can be more later, and it comes in packets of the same size
        page[5] = page[13] = ECC        # which is that of a block, as is what links them
    page[15] = 150                      # frames of silence between tracks, from the days of audio
    return _mode_select(page)


# --------------------------------------------------------------------------
# commands: a maker's own settings. switches.py knows what they are

EVERY_PAGE = 0x3F           # instead of the number of one
TEMPERATURE = 0x0D          # and the page of a log, which was made for hard disks
OWN_FEATURES = 0xFF00       # from here on, the features are up to the maker


def mode_sense(page, changeable=False, alloc=252):
    """One page of settings as it is now, or a mask of what a program may change in it."""
    return bytes([0x5A, 0x08, (0x40 if changeable else 0) | page, 0, 0, 0, 0]) + alloc.to_bytes(2, "big") + b"\0"


def mode_select(page, body):
    return _mode_select(bytes([page, len(body)]) + body)


def log_sense(page, alloc=252):
    """LOG SENSE, for something that the drive keeps count of, as it is now."""
    return bytes([0x4D, 0, 0x40 | page, 0, 0, 0, 0]) + alloc.to_bytes(2, "big") + b"\0"


def report_region():
    """REPORT KEY, for which DVD region the drive is set to."""
    return bytes([0xA4, 0, 0, 0, 0, 0, 0, 0, 0, 8, 0x08, 0])


def set_region(region):
    """SEND KEY, to set that. Returns the command and its data."""
    return bytes([0xA3, 0, 0, 0, 0, 0, 0, 0, 0, 8, 0x06, 0]), bytes([0, 6, 0, 0, 0xFF ^ 1 << (region - 1), 0, 0, 0])


def reserve_track(sectors):
    return struct.pack(">B4xIB", 0x53, sectors, 0)


def cue_sheet(sectors):
    """SEND CUE SHEET for a CD that is one data track. Returns the command and its data."""
    end = sectors + CD_GAP
    rows = ((0x41, 0x00, 0, 0x14, 0, 0, 0, 0),              # the lead-in
            (0x41, 0x01, 0, 0x10, 0, 0, 0, 0),              # the gap before track 1
            (0x41, 0x01, 1, 0x10, 0, 0, 2, 0),              # track 1, from two seconds
            (0x41, 0xAA, 1, 0x14, 0, end // 4500, end // 75 % 60, end % 75))
    data = b"".join(map(bytes, rows))
    return bytes([0x5D, 0, 0, 0, 0, 0]) + len(data).to_bytes(3, "big") + b"\0", data


def close(function, track=0):
    return struct.pack(">BBBBHxxxB", 0x5B, 0x01, function, 0, track, 0)


def blank(whole):
    """BLANK, for a CD-RW or DVD-RW. Quickly, it only erases what says that something is there."""
    return bytes([0xA1, 0x10 | (0 if whole else 1)]) + bytes(10)


def format_plus_rw(restart=False):
    """FORMAT UNIT for a DVD+RW, in the background. Returns the command and its data."""
    data = bytes([0, 0x82, 0, 8]) + struct.pack(">IBBBB", 0xFFFFFFFF, 0x26 << 2, 0, 0, 1 if restart else 0)
    return bytes([0x04, 0x11, 0, 0, 0, 0]), data


def split_layers(sectors):
    """SEND DISC STRUCTURE format 20h: how much goes on the first layer. Returns the
    command and its data."""
    data = struct.pack(">HxxB3xI", 10, 0, sectors)
    return struct.pack(">B6xBHxB", 0xBF, 0x20, len(data), 0), data


def read_buffer_capacity():
    return bytes([0x5C, 0, 0, 0, 0, 0, 0, 0, 12, 0])


# --------------------------------------------------------------------------
# disc types

PROFILES = {
    0x0000: "No disc", 0x0002: "Removable disc", 0x0008: "CD-ROM",
    0x0009: "CD-R", 0x000A: "CD-RW", 0x0010: "DVD-ROM",
    0x0011: "DVD-R sequential", 0x0012: "DVD-RAM",
    0x0013: "DVD-RW restricted overwrite", 0x0014: "DVD-RW sequential",
    0x0015: "DVD-R DL sequential", 0x0016: "DVD-R DL layer jump",
    0x0017: "DVD-RW DL", 0x001A: "DVD+RW", 0x001B: "DVD+R",
    0x002A: "DVD+RW DL", 0x002B: "DVD+R DL", 0x0040: "BD-ROM",
    0x0041: "BD-R sequential", 0x0042: "BD-R random", 0x0043: "BD-RE",
}
CD = {0x08, 0x09, 0x0A}
DVD_DASH = {0x11, 0x13, 0x14, 0x15, 0x16, 0x17}
DVD_PLUS = {0x1A, 0x1B, 0x2A, 0x2B}
DVD = DVD_DASH | DVD_PLUS | {0x10, 0x12}
BLU_RAY = {0x40, 0x41, 0x42, 0x43}
REWRITABLE = {0x0A, 0x12, 0x13, 0x14, 0x17, 0x1A, 0x2A, 0x43}
REWRITTEN_IN_PLACE = {0x12, 0x13, 0x1A, 0x2A, 0x43}


def profile_name(number):
    return PROFILES.get(number, f"0x{number:04X}")


def short_name(name):
    """A disc as people say it: a DVD-RW, and not a DVD-RW sequential."""
    return name.split(" sequential")[0].split(" restricted")[0].split(" random")[0].split(" layer jump")[0]


def disc_kind(profile):
    """"cd", "dvd", "bd" or None."""
    return ("cd" if profile in CD else "dvd" if profile in DVD else
            "bd" if profile in BLU_RAY else None)


SIZES = {"cd": (359844,), "dvd": (2295104, 4173824), "bd": (12219392, 24438784)}      # with one layer, and with two


def size_of(kind, blocks):
    """About how many sectors fit on a disc that holds this many. A finished disc only says how many it has."""
    return max(blocks, next((size for size in SIZES.get(kind, ()) if blocks <= 1.01 * size), 0))


BOOK_TYPES = {0: "DVD-ROM", 1: "DVD-RAM", 2: "DVD-R", 3: "DVD-RW", 9: "DVD+RW",
              10: "DVD+R", 13: "DVD+RW DL", 14: "DVD+R DL"}

FEATURES = {
    0x0000: "Profile list", 0x0001: "Core", 0x0002: "Morphing",
    0x0003: "Removable medium", 0x0004: "Write protect", 0x0010: "Random readable",
    0x001D: "Multi-read", 0x001E: "CD read", 0x001F: "DVD read",
    0x0020: "Random writable", 0x0021: "Incremental streaming writable",
    0x0022: "Sector erasable", 0x0023: "Formattable",
    0x0024: "Hardware defect management", 0x0025: "Write once",
    0x0026: "Restricted overwrite", 0x0027: "CD-RW CAV write", 0x0028: "MRW",
    0x0029: "Enhanced defect reporting", 0x002A: "DVD+RW", 0x002B: "DVD+R",
    0x002C: "Rigid restricted overwrite", 0x002D: "CD track at once",
    0x002E: "CD mastering", 0x002F: "DVD-R/-RW write",
    0x0033: "Layer jump recording", 0x0037: "CD-RW media write support",
    0x0038: "BD-R pseudo-overwrite", 0x003A: "DVD+RW dual layer",
    0x003B: "DVD+R dual layer", 0x0040: "BD read", 0x0041: "BD write",
    0x0042: "Timely safe recording", 0x0050: "HD DVD read", 0x0051: "HD DVD write",
    0x0080: "Hybrid disc", 0x0100: "Power management", 0x0101: "S.M.A.R.T.",
    0x0102: "Embedded changer", 0x0103: "CD audio play", 0x0104: "Microcode upgrade", 0x0105: "Timeout",
    0x0106: "DVD CSS", 0x0107: "Real-time streaming", 0x0108: "Drive serial number",
    0x010A: "Disc control blocks", 0x010B: "DVD CPRM", 0x010C: "Firmware information",
    0x010D: "AACS", 0x0110: "VCPS", 0x0113: "SecurDisc",
}
COPY_PROTECTION = {0: "none", 1: "CSS or CPPM", 2: "CPRM", 3: "AACS"}


# --------------------------------------------------------------------------
# replies

def size_text(sectors):
    size = sectors * SECTOR
    return f"{size / 1e9:.2f} GB" if size >= 1e9 else f"{size / 1e6:.{0 if size >= 1e7 else 1}f} MB"


def _ascii(b):
    return b.decode("ascii", "replace").replace("\x00", " ").strip()


def _need(data, size, name):
    if len(data) < size:
        raise ValueError(f"short {name} data")


def parse_inquiry(data):
    _need(data, 36, "INQUIRY")
    return {
        "peripheral_device_type": data[0] & 0x1F,
        "vendor": _ascii(data[8:16]),
        "product": _ascii(data[16:32]),
        "revision": _ascii(data[32:36]),
    }


def parse_read_capacity(data):
    _need(data, 8, "READ CAPACITY")
    last_lba, block_size = struct.unpack(">II", data[:8])
    return {"blocks": last_lba + 1, "block_size": block_size,
            "bytes": (last_lba + 1) * block_size}


def parse_disc_information(data):
    _need(data, 24, "READ DISC INFORMATION")
    return {
        "disc_status": ("blank", "incomplete", "complete", "other")[data[2] & 0x03],
        "last_session": ("empty", "incomplete", "reserved/damaged",
                         "complete")[data[2] >> 2 & 0x03],
        "erasable": bool(data[2] & 0x10),
        "first_track": data[3],
        "sessions": data[9] << 8 | data[4],
        "first_track_in_last_session": data[10] << 8 | data[5],
        "last_track": data[11] << 8 | data[6],
        "background_format": ("none", "stopped", "running", "complete")[data[7] & 0x03],
    }


def parse_region(data):
    """{"region": 1 to 8, or None as long as nobody has set one; "left": how often it can still be changed;
    "enforced": whether the drive goes by it at all}"""
    _need(data, 8, "REPORT KEY")
    allowed = [n + 1 for n in range(8) if not data[5] >> n & 1]
    return {"region": allowed[0] if data[4] >> 6 and len(allowed) == 1 else None, "left": data[4] & 7,
            "enforced": data[6] != 0}


def parse_temperature(data):
    """How warm a drive is, in degrees Celsius, or None if it does not know either."""
    _need(data, 10, "LOG SENSE")
    if data[0] & 0x3F != TEMPERATURE or data[4:6] != b"\0\0" or data[7] < 2 or data[9] in (0, 0xFF):
        return None
    return data[9]


def parse_track_information(data):
    _need(data, 28, "READ TRACK INFORMATION")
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
    _need(data, 12, "READ FORMAT CAPACITIES")
    end = min(len(data), 4 + data[3])
    blocks, kind = struct.unpack(">IB", data[4:9])
    out = [{"current": ("reserved", "unformatted", "formatted", "no media")[kind & 0x03],
            "blocks": blocks}]
    for off in range(12, end - 7, 8):
        blocks, kind = struct.unpack(">IB", data[off:off + 5])
        out.append({"format_type": kind >> 2, "blocks": blocks})
    return out


def parse_get_configuration(data):
    _need(data, 8, "GET CONFIGURATION")
    current_profile = struct.unpack(">H", data[6:8])[0]
    end = min(len(data), struct.unpack(">I", data[:4])[0] + 4)
    features, profiles = [], []
    off = 8
    while off + 4 <= end:
        number, flags, size = struct.unpack(">HBB", data[off:off + 4])
        body = data[off + 4:off + 4 + size]
        features.append({"feature": number, "name": FEATURES.get(number, f"0x{number:04X}"),
                         "version": flags >> 2 & 0x0F, "current": bool(flags & 0x01)})
        if number == 0x0000:
            for i in range(0, len(body) - 3, 4):
                profile = struct.unpack(">H", body[i:i + 2])[0]
                profiles.append({"profile": profile, "name": profile_name(profile),
                                 "current": bool(body[i + 2] & 0x01)})
        off += 4 + size
    return {"current_profile": current_profile,
            "current_profile_name": profile_name(current_profile),
            "profiles": profiles, "features": features}


def parse_dvd_physical(data):
    """Disc structure format 00h."""
    _need(data, 21, "DVD structure")
    book = data[4] >> 4
    return {
        "book_type": BOOK_TYPES.get(book, f"0x{book:X}"),
        "part_version": data[4] & 0x0F,
        "layers": (data[6] >> 5 & 0x03) + 1,
        "opposite_track_path": bool(data[6] & 0x10),
        "data_start_sector": int.from_bytes(data[9:12], "big"),
        "data_end_sector": int.from_bytes(data[13:16], "big"),
        "layer_0_end_sector": int.from_bytes(data[17:20], "big"),
    }


def parse_dvd_copyright(data):
    """Disc structure format 01h."""
    _need(data, 6, "DVD copyright")
    closed = [i + 1 for i in range(8) if data[5] >> i & 1]
    return {"copy_protection": COPY_PROTECTION.get(data[4], f"0x{data[4]:02X}"),
            "regions": [r for r in range(1, 9) if r not in closed]}


def parse_bca(data):
    """Disc structure format 03h: the burst cutting area, as hex."""
    _need(data, 4, "BCA")
    size = struct.unpack(">H", data[:2])[0] - 2
    body = data[4:4 + max(size, 0)]
    return body.hex() if any(body) else "none"


def parse_media_id_dash(data):
    """Disc structure format 0Eh: manufacturer code of a DVD-R or DVD-RW."""
    _need(data, 35, "DVD lead-in")
    return _ascii(data[21:27] + data[29:35])


def parse_media_id_plus(data):
    """Disc structure format 11h: manufacturer code of a DVD+R or DVD+RW."""
    _need(data, 35, "DVD ADIP")
    return f"{_ascii(data[23:31])}-{_ascii(data[31:34])}-{data[34]:03d}"


def parse_media_id_blu_ray(data):
    """Blu-ray disc structure format 00h: manufacturer code."""
    _need(data, 116, "Blu-ray disc information")
    if data[4:6] != b"DI":
        raise ValueError("no Blu-ray disc information")
    return f"{_ascii(data[104:110])}-{_ascii(data[110:113])}-{data[115]:03d}"


def parse_layers_blu_ray(data):
    """The same: how many layers it has."""
    _need(data, 17, "Blu-ray disc information")
    return data[16] >> 4 or 1


def parse_atip(data):
    """Manufacturer code of a CD-R or CD-RW: the start time of its lead-in."""
    _need(data, 11, "ATIP")
    return f"{data[8]:02d}m{data[9]:02d}s{data[10]:02d}f"


def parse_atip_room(data):
    """The same: how many sectors fit, from the last place its lead-out can start."""
    _need(data, 15, "ATIP")
    return (data[12] * 60 + data[13]) * 75 + data[14] - CD_GAP


def parse_toc(data):
    """The tracks of a disc: [{"track", "data", "start"}, ...]"""
    _need(data, 4, "READ TOC")
    end = min(len(data), int.from_bytes(data[:2], "big") + 2)
    return [{"track": data[at + 2], "data": bool(data[at + 1] & 0x04),
             "start": int.from_bytes(data[at + 4:at + 8], "big")}
            for at in range(4, end - 7, 8) if data[at + 2] != 0xAA]


def parse_last_session(data):
    _need(data, 12, "READ TOC")
    return struct.unpack(">I", data[8:12])[0]


def parse_mode_page(data):
    """The number of a page of settings and what is in it, from the reply to mode_sense()."""
    _need(data, 10, "MODE SENSE")
    at = 8 + int.from_bytes(data[6:8], "big")           # there may be something else before it
    _need(data, at + 2, "MODE SENSE")
    _need(data, at + 2 + data[at + 1], "MODE SENSE")
    return data[at] & 0x3F, data[at + 2:at + 2 + data[at + 1]]


def parse_mode_pages(data):
    """The same for a reply with every page in it, as {number: what is in it}. Pages that are divided once more are
    left out."""
    _need(data, 8, "MODE SENSE")
    end = min(len(data), int.from_bytes(data[:2], "big") + 2)
    at, found = 8 + int.from_bytes(data[6:8], "big"), {}
    while at + 2 <= end:
        divided = data[at] & 0x40
        size = int.from_bytes(data[at + 2:at + 4], "big") + 4 if divided else data[at + 1] + 2
        if at + size > end:
            break                               # the rest did not fit into the reply
        if not divided:
            found.setdefault(data[at] & 0x3F, bytes(data[at + 2:at + size]))
        at += size
    return found


def parse_buffer_capacity(data):
    """The drive's write buffer: its size and how much of it is free, in bytes."""
    _need(data, 12, "READ BUFFER CAPACITY")
    size, free = struct.unpack(">II", data[4:12])
    return {"size": size, "free": free}


def parse_write_speeds(data):
    """Write speeds in kB/s, fastest first."""
    _need(data, 8, "GET PERFORMANCE")
    end = min(len(data), struct.unpack(">I", data[:4])[0] + 4)
    speeds = {struct.unpack(">I", data[off + 12:off + 16])[0] for off in range(8, end - 15, 16)}
    return sorted(speeds - {0}, reverse=True)


def parse_write_performance(data):
    """Each zone as (first sector, first kB/s, last sector, last kB/s). Reject incomplete or read replies."""
    _need(data, 8, "GET PERFORMANCE")
    end = int.from_bytes(data[:4], "big") + 4
    if data[4] & 3 != 2 or end < 24 or end > len(data) or (end - 8) % 16:
        raise ValueError("no complete write performance data")
    zones = list(struct.iter_unpack(">4I", data[8:end]))
    expected = 0
    for first, start, last, finish in zones:
        if first != expected or last < first or not start or not finish:
            raise ValueError("inconsistent write performance zones")
        expected = last + 1
    return zones


def sense_text(sense):
    """A sense buffer in words where the meaning is common, else its codes."""
    if len(sense) < 14 or not any(sense):
        return "no reason given"
    key, asc, ascq = sense[2] & 0x0F, sense[12], sense[13]
    known = {
        (0x3A, None): "no disc", (0x11, None): "unreadable sector",
        (0x02, None): "could not find the sector", (0x20, 0x00): "command not supported",
        (0x21, 0x00): "past the end of the disc", (0x24, 0x00): "option not supported",
        (0x30, None): "wrong kind of disc", (0x04, 0x01): "still spinning up",
        (0x57, 0x00): "could not read the table of contents",
        (0x64, 0x00): "not a data track", (0x6F, None): "copy protected",
        (0x04, 0x07): "still busy, for example with erasing", (0x04, 0x08): "still writing",
        (0x0C, None): "it could not write there",
        (0x21, 0x02): "not where writing can go on", (0x26, None): "value not accepted",
        (0x27, None): "write protected", (0x2C, None): "out of order", (0x72, None): "the disc could not be closed",
        (0x73, None): "the laser could not be set for this disc",
    }
    text = known.get((asc, ascq)) or known.get((asc, None))
    codes = f"{key:X}/{asc:02X}/{ascq:02X}"
    return f"{text} ({codes})" if text else f"sense {codes}"


def progress_of(sense):
    """How far the drive is with a long job, from 0 to 1, if it says so while it is busy."""
    return int.from_bytes(sense[16:18], "big") / 65536 if len(sense) > 17 and sense[15] & 0x80 else None
