# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Makes a disc out of files and folders, without needing room for an image first.

The disc gets three directories that point at the same files: UDF 1.02 (ECMA-167), which
every current system reads first, ISO 9660 (ECMA-119), and Joliet for its long names. A
folder with a VIDEO_TS in it becomes a DVD-Video disc. Its files then go where their own
.IFO files say that they are, because that is where players look.

Everything is worked out beforehand, in Plan. After that, Plan.source() can hand out any
sector, any number of times, so the same plan burns a disc and checks it afterwards.
"""

import binascii
import bisect
import functools
import os
import stat
import struct
import time
import unicodedata

from . import VERSION, mmc
from .drive import DriveError

SECTOR = mmc.SECTOR
PARTITION = 257                 # where UDF starts counting its blocks
VIDEO = "VIDEO_TS"
MOST_IN_EXTENT = 0x3FFFF800     # UDF: 30 bits, in whole sectors
MOST_IN_RECORD = 0xFFFFF800     # ISO 9660: 32 bits, in whole sectors
TAIL = 150                      # empty sectors at the end, because drives read ahead
DATALESS = 0x40000000           # a file that is only in iCloud

# What macOS and Windows leave in folders for themselves
JUNK = {".DS_Store", ".Spotlight-V100", ".Trashes", ".fseventsd", ".TemporaryItems", ".DocumentRevisions-V100",
        ".apdisk", ".VolumeIcon.icns", "Icon\r", "Thumbs.db", "desktop.ini", "$RECYCLE.BIN",
        "System Volume Information"}


class Node:
    """A file or folder that goes on the disc."""
    __slots__ = ("block", "children", "executable", "iso", "joliet", "name", "parent", "path", "sector", "size", "time",
                 "udf", "unique")

    def __init__(self, name, path=None, size=0, when=None, children=None):
        self.name, self.path, self.size = unicodedata.normalize("NFC", name), path, size
        self.time = when if when is not None else time.time()
        self.children = children            # None for a file
        self.parent, self.executable = None, False
        self.iso = self.joliet = self.udf = ""      # its names, which can be shorter than the real one
        self.sector = 0                     # where its contents are. For a folder, its names in UDF
        self.block = 0                      # where UDF describes it
        self.unique = 0

    @property
    def is_folder(self):
        return self.children is not None

    @property
    def sectors(self):
        return -(-self.size // SECTOR)


# --------------------------------------------------------------------------
# what goes on it

def _is_junk(name):
    return name in JUNK or name.startswith("._")


def _is_hidden(node):
    return node.name.startswith(".")


def _collect(path, name, folders):
    """A file, or a folder with all that is in it. `folders` are the ones that this is in,
    to notice a link that leads back to one of them."""
    try:
        about = os.stat(path)
        if stat.S_ISDIR(about.st_mode):
            here = (about.st_dev, about.st_ino)
            if here in folders:
                return None
            with os.scandir(path) as found:
                names = sorted(e.name for e in found if not _is_junk(e.name))
            children = [_collect(os.path.join(path, n), n, folders | {here}) for n in names]
            return Node(name, path, when=about.st_mtime, children=[c for c in children if c])
        if not stat.S_ISREG(about.st_mode):             # a socket or a device
            return None
        if getattr(about, "st_flags", 0) & DATALESS:
            raise DriveError(f"{name} is in iCloud and not on this Mac yet. Open it once, or choose Download Now in "
                             "Finder, and then try again.")
        with open(path, "rb"):                          # rather now than when the disc is half written
            pass
        node = Node(name, path, about.st_size, about.st_mtime)
        node.executable = bool(about.st_mode & 0o111)
        return node
    except FileNotFoundError:
        if os.path.islink(path):                        # to nowhere, so there is nothing to burn
            return None
        raise DriveError(f"{name} is not there any more") from None
    except OSError as e:
        raise DriveError(f"{name} cannot be read: {e.strerror}") from e


def _gather(paths):
    """The top of the disc. One folder on its own is what the disc will look like inside.
    Several things, or a folder that has to keep its name, go next to each other."""
    paths = [os.path.abspath(p) for p in paths]
    if len(paths) == 1 and os.path.isdir(paths[0]) and os.path.basename(paths[0]).upper() != VIDEO:
        return _collect(paths[0], "", frozenset())
    top = Node("", children=[])
    for path in paths:
        node = _collect(path, os.path.basename(path), frozenset())
        if node is None:
            raise DriveError(f"{os.path.basename(path)} cannot be burned")
        top.children.append(node)
    return top


def _all(top):
    """Every folder, each before what is in it, and every file."""
    folders, files, waiting = [], [], [top]
    while waiting:
        folder = waiting.pop()
        folders.append(folder)
        inside = []
        for child in folder.children:
            child.parent = folder
            (inside if child.is_folder else files).append(child)
        waiting += reversed(inside)
    return folders, files


def _total(node):
    """How big something is, with everything that is in it."""
    if not node.is_folder:
        return {"size": node.size, "count": 1}
    inside = [_total(c) for c in node.children]
    return {"size": sum(i["size"] for i in inside), "count": sum(i["count"] for i in inside)}


# --------------------------------------------------------------------------
# names

def _unique(taken, make):
    """A name that is not taken yet. make(ending) gives one, with a number at its end if need be."""
    name = wanted = make("")
    number = taken.get(wanted, 0)           # how far it got the last time, or thousands of them would take forever
    while name in taken:
        number += 1
        name = make(str(number))
    taken[wanted] = number
    taken.setdefault(name, 0)
    return name


def _plain(text):
    """Letters, digits and underscores, which is all that ISO 9660 promises to every system."""
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().upper()
    return "".join(c if c.isascii() and (c.isalnum() or c == "_") else "_" for c in text)


def _name_everything(folders, video):
    """Names for the three directories. Each of them has its own limits."""
    most, most_after_dot = (8, 3) if video else (22, 8)
    for folder in folders:
        plain, joliet, udf = {}, {}, {}
        for child in folder.children:
            stem, dot, ending = child.name.rpartition(".")
            if child.is_folder or not stem:         # no ending, or nothing but one
                stem, dot, ending = child.name, "", ""
            base, tail = _plain(stem) or "_", "" if child.is_folder else "." + _plain(ending)[:most_after_dot]
            child.iso = _unique(plain, lambda n, base=base, tail=tail: base[:most - len(n)] + n + tail)
            stem, tail = (stem, dot + ending) if len(ending) <= 10 else (child.name, "")
            child.udf = _unique(udf, lambda n, stem=stem, tail=tail: _fit(stem, n + tail, 255, _characters))
            stem, tail = (_allowed(part) for part in (stem, tail))
            child.joliet = _unique(joliet, lambda n, stem=stem, tail=tail: _fit(stem, n + tail, 128, _wide))


def _allowed(text):
    """Without what Joliet does not allow in a name."""
    return "".join("_" if c in '*/:;?\\' or ord(c) < 32 else c for c in text)


def _wide(text):
    return text.encode("utf-16-be")


def _fit(text, tail, most, encode):
    """As much of a text as fits in `most` bytes together with its tail, which always does."""
    while len(encode(text + tail)) > most:
        text = text[:-1]
    return text + tail


# --------------------------------------------------------------------------
# DVD-Video

def _video_folder(top):
    return next((c for c in top.children if c.is_folder and c.name.upper() == VIDEO), None)


def _pointer(node, at):
    with open(node.path, "rb") as f:
        f.seek(at)
        return int.from_bytes(f.read(4), "big")


def _arrange_video(folder, start):
    """Put the files of a DVD-Video where the .IFO files say that they are. Returns the
    files in order, where the last one ends, and what looks wrong."""
    files = {c.name: c for c in folder.children if not c.is_folder}
    ordered, wrong = [], []
    for name in [VIDEO, *sorted({n[:6] + "_0" for n in files if n.startswith("VTS_") and n[4:6].isdigit()})]:
        info, menu, backup = (files.get(f"{name}.{ending}") for ending in ("IFO", "VOB", "BUP"))
        titles = [files[n] for n in sorted(files) if n[:6] == name[:6] and n[7:] in {f"{i}.VOB" for i in range(1, 10)}]
        if not info:
            wrong.append(f"{name}.IFO is missing")
            place = [(n, None) for n in (menu, *titles, backup) if n]
        else:
            try:
                last, menu_at, titles_at = (_pointer(info, at) for at in (0x0C, 0xC0, 0xC4))
            except OSError as e:
                raise DriveError(f"{info.name} cannot be read: {e.strerror}") from e
            place = [(info, 0)]
            if menu:
                place.append((menu, menu_at or None))
            place += [(node, titles_at or None if i == 0 else None) for i, node in enumerate(titles)]
            if backup:
                place.append((backup, last + 1 - backup.sectors if last else None))
        at, off = start, False
        for node, offset in place:
            wanted = start + offset if offset is not None else at
            if wanted < at or wanted > at + 512:        # so the .IFO does not describe these files
                wanted, off = at, True
            node.sector, at = wanted, wanted + node.sectors
            ordered.append(node)
        if off:
            wrong.append(f"{name}.IFO describes other files than there are")
        start = at
    others = [c for n, c in sorted(files.items()) if c not in ordered]
    for node in others:
        node.sector, start = start, start + node.sectors
    return ordered + others, start, wrong


# --------------------------------------------------------------------------
# pieces of UDF

def _tag(kind, body, where):
    """A descriptor with its tag. `body` is what comes after the 16 bytes of that."""
    head = struct.pack("<HHBBHHHI", kind, 2, 0, 0, 1, binascii.crc_hqx(body, 0), len(body), where)
    return head[:4] + bytes([sum(head) & 0xFF]) + head[5:] + body


def _characters(text):
    """One byte for each character if that is enough, or else two."""
    try:
        return b"\x08" + text.encode("latin-1") if text else b""
    except UnicodeEncodeError:
        return b"\x10" + text.encode("utf-16-be")


def _field(text, size):
    """A name in a field of a fixed size. The last byte says how much of it is used."""
    raw = _characters(_fit(text, "", size - 1, _characters))
    return raw.ljust(size - 1, b"\0") + bytes([len(raw)])


_CHARSET = b"\0" + b"OSTA Compressed Unicode".ljust(63, b"\0")
_SYSTEM = bytes([3, 0])                             # a Mac


def _identity(name, suffix=b""):
    return b"\0" + name.ljust(23, b"\0") + suffix.ljust(8, b"\0")


_MAKER = _identity(b"*Pit Tools", _SYSTEM)
_DOMAIN = _identity(b"*OSTA UDF Compliant", b"\x02\x01")


def _stamp(when):
    t = time.localtime(when)
    zone = (t.tm_gmtoff or 0) // 60
    return struct.pack("<HhBBBBBBBB", 1 << 12 | zone & 0xFFF, t.tm_year, t.tm_mon, t.tm_mday, t.tm_hour, t.tm_min,
                       min(t.tm_sec, 59), 0, 0, 0)


def _place(block, length=SECTOR):
    return struct.pack("<IIH6x", length, block, 0)


def _both16(n):
    return struct.pack("<H", n) + struct.pack(">H", n)


def _both32(n):
    return struct.pack("<I", n) + struct.pack(">I", n)


# --------------------------------------------------------------------------

class Plan:
    """A disc that does not exist yet. source(sector, count) hands out any part of it."""

    def __init__(self, paths, label=None, joliet=True):
        self.made = time.time()
        top = _gather(paths)
        given = [top] if top.path else top.children         # as they were given, so before anything is added
        self.items = [{"path": path, **_total(node)} for path, node in zip(paths, given)]
        self.video = _video_folder(top)
        self.notes = []
        if self.video:
            self._prepare_video(top)
        self.top, self.joliet = top, joliet and not self.video
        self.folders, self.files = _all(top)
        if not self.files:
            raise DriveError("there are no files to burn")
        self.label = (label or self._usual_label(paths)).strip() or "DISC"
        _name_everything(self.folders, bool(self.video))
        self._lay_out()
        self._udf_directory = functools.lru_cache(8)(self._udf_directory)
        self.changed = set()            # files that were not what they were when this was planned
        self._open = (None, None)       # the last file that was read, and its path

    def close(self):
        if self._open[1]:
            self._open[1].close()
        self._open = (None, None)

    def _usual_label(self, paths):
        path = os.path.abspath(paths[0])
        if len(paths) > 1:
            return time.strftime("%Y-%m-%d", time.localtime(self.made))
        if os.path.basename(path).upper() == VIDEO:
            path = os.path.dirname(path)
        return os.path.basename(path if os.path.isdir(path) else os.path.splitext(path)[0])

    def _prepare_video(self, top):
        """Players want these names in capitals, and most want an AUDIO_TS, even an empty one."""
        self.video.name = VIDEO
        for child in self.video.children:
            child.name = child.name.upper()
        if not any(c.is_folder and c.name.upper() == "AUDIO_TS" for c in top.children):
            top.children.append(Node("AUDIO_TS", children=[], when=self.video.time))
        top.children.sort(key=lambda c: c.name)

    @property
    def about(self):
        """The same as images.Image says about an image."""
        return {"name": self.label, "size": self.sectors * SECTOR, "sectors": self.sectors, "label": self.label,
                "system": "UDF", "count": len(self.files), "video": bool(self.video), "layer_break": None,
                "items": self.items,
                "note": " ".join(self.notes) or None}

    # -- where everything goes

    def _lay_out(self):
        pieces, at = [], PARTITION + 2

        def put(count, kind, thing):
            nonlocal at
            pieces.append((at, count, kind, thing))
            at += count
            return at - count
        for number, folder in enumerate(self.folders):
            folder.unique = 16 + number if number else 0
            folder.block = put(1, self._udf_entry, folder) - PARTITION
            folder.size = 40 + sum((38 + len(_characters(c.udf)) + 3) // 4 * 4 for c in folder.children)
            folder.sector = put(folder.sectors, self._udf_names, folder)
        for number, node in enumerate(self.files):
            node.unique = 16 + len(self.folders) + number
            node.block = put(1, self._udf_entry, node) - PARTITION
        # Both sorted copies of the tree that ISO 9660 wants: its own names, and Joliet's
        self.trees = []
        for joliet in (False, True) if self.joliet else (False,):
            tree = _IsoTree(self, joliet)
            self.trees.append(tree)
            size = -(-len(tree.table("<")) // SECTOR)
            tree.little, tree.big = put(size, tree.table_part, "<"), put(size, tree.table_part, ">")
            for folder in tree.folders:
                size = tree.size_of(folder)
                where = put(size // SECTOR, tree.records, folder)
                tree.places[id(folder)] = where, size
        self.first_file = at = -(-at // mmc.ECC) * mmc.ECC
        ordered = []
        if self.video:
            ordered, at, wrong = _arrange_video(self.video, at)
            if wrong:
                self.notes.append(f"This does not look like a complete DVD-Video folder: {', and '.join(wrong)}. "
                                  "Players may not play the disc.")
        done = set(map(id, ordered))
        for node in self.files:
            if id(node) not in done:
                node.sector, at = at, at + node.sectors
                ordered.append(node)
        pieces += [(n.sector, n.sectors, self._contents, n) for n in ordered if n.size]
        # The last sector has to be known to UDF, and discs are written 16 sectors at a time
        self.sectors = -(-max(at + TAIL + 1, 304) // mmc.ECC) * mmc.ECC
        self.pieces = sorted(pieces, key=lambda p: p[0])
        self._starts = [p[0] for p in self.pieces]
        self._fixed = self._fixed_sectors()

    # -- handing it out

    def source(self, sector, count):
        """These sectors of the disc, as bytes."""
        out = bytearray(count * SECTOR)
        end = sector + count
        for at, data in self._fixed.items():
            if sector <= at < end:
                out[(at - sector) * SECTOR:(at - sector) * SECTOR + len(data)] = data
        i = max(bisect.bisect_right(self._starts, sector) - 1, 0)
        while i < len(self.pieces) and self.pieces[i][0] < end:
            start, size, make, thing = self.pieces[i]
            first, last = max(sector, start), min(end, start + size)
            if first < last:
                data = make(thing, first - start, last - first)
                at = (first - sector) * SECTOR
                out[at:at + len(data)] = data
            i += 1
        return bytes(out)

    def _contents(self, node, skip, count):
        """Part of a file. One that got shorter is filled up with zeros."""
        want = min(count * SECTOR, node.size - skip * SECTOR)
        if self._open[0] != node.path:
            self.close()
            self._open = node.path, open(node.path, "rb")       # noqa: SIM115 - kept for the next part
        f = self._open[1]
        f.seek(skip * SECTOR)
        data = f.read(want)
        if len(data) < want:
            self.changed.add(node.path)
        return data

    # -- UDF

    def _udf_entry(self, node, _skip, _count):
        """What UDF knows about a file or folder."""
        folder, where = node.is_folder, node.sector - PARTITION
        stretches = b"".join(struct.pack("<II", min(MOST_IN_EXTENT, node.size - at), where + at // SECTOR)
                             for at in range(0, node.size, MOST_IN_EXTENT))
        links = 1 + sum(c.is_folder for c in node.children) if folder else 1
        may = 0b00101 if folder or node.executable else 0b00100
        body = struct.pack("<IHHHBB6xH", 0, 4, 0, 1, 0, 4 if folder else 5, 0)
        body += struct.pack("<IIIHBBIQQ", 0xFFFFFFFF, 0xFFFFFFFF, may | may << 5 | may << 10, links, 0, 0, 0,
                            node.size, node.sectors)
        body += _stamp(node.time) * 3 + struct.pack("<I", 1) + bytes(16) + _MAKER
        body += struct.pack("<QII", node.unique, 0, len(stretches)) + stretches
        return _tag(261, body, node.block)

    def _udf_names(self, folder, skip, count):
        return self._udf_directory(folder)[skip * SECTOR:(skip + count) * SECTOR]

    def _udf_directory(self, folder):
        out, first = bytearray(), folder.sector - PARTITION
        for node, name, flags in [(folder.parent or folder, b"", 0x0A)] + [
                (c, _characters(c.udf), 0x02 * c.is_folder + _is_hidden(c)) for c in folder.children]:
            body = struct.pack("<HBB", 1, flags, len(name)) + _place(node.block) + b"\0\0" + name
            size = (38 + len(name) + 3) // 4 * 4
            out += _tag(257, body.ljust(size - 16, b"\0"), first + len(out) // SECTOR)
        return bytes(out)

    def _fixed_sectors(self):
        """What is always in the same place."""
        end, name = self.sectors - 1, self.label
        length = end - PARTITION
        sequence = [
            (1, struct.pack("<II", 1, 0) + _field(name, 32) + struct.pack("<HHHHII", 1, 1, 2, 2, 1, 1)
             + _field(f"{int(self.made):08X}{os.getpid() & 0xFFFFFFFF:08X}{name}", 128) + _CHARSET * 2 + bytes(16)
             + bytes(32) + _stamp(self.made) + _MAKER + bytes(92)),
            (4, struct.pack("<I", 2) + _identity(b"*UDF LV Info", b"\x02\x01" + _SYSTEM) + _CHARSET + _field(name, 128)
             + _field("", 36) * 3 + _MAKER + bytes(128)),
            (5, struct.pack("<IHH", 3, 1, 0) + _identity(b"+NSR02") + bytes(128)
             + struct.pack("<III", 1, PARTITION, length) + _MAKER + bytes(284)),
            (6, struct.pack("<I", 4) + _CHARSET + _field(name, 128) + struct.pack("<I", SECTOR) + _DOMAIN
             + _place(0, 2 * SECTOR) + struct.pack("<II", 6, 1) + _MAKER + bytes(128)
             + struct.pack("<II", 2 * SECTOR, 64) + struct.pack("<BBHH", 1, 6, 1, 0)),
            (7, struct.pack("<II", 5, 0) + bytes(488)),
            (8, bytes(496)),
        ]
        fixed = {}
        for start in (32, 48):
            for i, (kind, body) in enumerate(sequence):
                fixed[start + i] = _tag(kind, body, start + i)
        fixed[64] = _tag(9, _stamp(self.made) + struct.pack("<I8xQ24xIIII", 1, 16 + len(self.folders) + len(self.files),
                                                            1, 46, 0, length)
                         + _MAKER + struct.pack("<IIHHH", len(self.files), len(self.folders), 0x102, 0x102, 0x102), 64)
        fixed[65] = _tag(8, bytes(496), 65)
        for at in (256, end):
            fixed[at] = _tag(2, struct.pack("<IIII", 16 * SECTOR, 32, 16 * SECTOR, 48) + bytes(480), at)
        fixed[PARTITION] = _tag(256, _stamp(self.made) + struct.pack("<HHIIII", 3, 3, 1, 1, 0, 0) + _CHARSET
                                + _field(name, 128) + _CHARSET + _field(name, 32) + bytes(64)
                                + _place(self.top.block) + _DOMAIN + bytes(64), 0)
        fixed[PARTITION + 1] = _tag(8, bytes(496), 1)
        volumes = [tree.volume() for tree in self.trees]
        volumes.append(b"\xffCD001\1")
        volumes += [b"\0" + name + b"\1" for name in (b"BEA01", b"NSR02", b"TEA01")]
        fixed.update((16 + i, v.ljust(SECTOR, b"\0")) for i, v in enumerate(volumes))
        return fixed


class _IsoTree:
    """One of the two directories in the way of ISO 9660. The files are the same."""

    def __init__(self, plan, joliet):
        self.plan, self.joliet, self.places = plan, joliet, {}
        self.little = self.big = 0
        self._directory = functools.lru_cache(8)(self._directory)
        # Its table of folders goes by level, then by the folder above, then by name
        self.folders, level = [], [plan.top]
        while level:
            self.folders += level
            level = [c for folder in level for c in self._sorted(folder) if c.is_folder]
        self.numbers = {id(f): i for i, f in enumerate(self.folders, 1)}
        if len(self.folders) > 65535:
            raise DriveError("that is more folders than a disc can have")

    def _name(self, node):
        if self.joliet:
            return (node.joliet + ("" if node.is_folder else ";1")).encode("utf-16-be")
        return (node.iso + ("" if node.is_folder else ";1")).encode("ascii")

    def _sorted(self, folder):
        return sorted(folder.children, key=self._name)

    # -- the table of folders

    def table(self, order):
        out = bytearray()
        for folder in self.folders:
            name = b"\0" if folder is self.plan.top else self._name(folder)
            above = 1 if folder is self.plan.top else self.numbers[id(folder.parent)]
            where = self.places.get(id(folder), (0, 0))[0]
            out += struct.pack(order + "BBIH", len(name), 0, where, above) + name + bytes(len(name) % 2)
        return bytes(out)

    def table_part(self, order, skip, count):
        return self.table(order)[skip * SECTOR:(skip + count) * SECTOR]

    # -- the folders

    def size_of(self, folder):
        """How much its records take. None of them is split over two sectors."""
        used = 68
        for node in folder.children:
            name = len(self._name(node))
            one = 33 + name + (1 - name % 2)
            for _ in range(max(1, -(-node.size // MOST_IN_RECORD)) if not node.is_folder else 1):
                if used % SECTOR + one > SECTOR:
                    used = -(-used // SECTOR) * SECTOR
                used += one
        return -(-used // SECTOR) * SECTOR

    def records(self, folder, skip, count):
        return self._directory(folder)[skip * SECTOR:(skip + count) * SECTOR]

    def _directory(self, folder):
        above = folder.parent or folder
        out = bytearray(self._record(b"\0", *self.places[id(folder)], folder.time, 2))
        out += self._record(b"\1", *self.places[id(above)], above.time, 2)
        for node in self._sorted(folder):
            name = self._name(node)
            if node.is_folder:
                parts = [(*self.places[id(node)], 2)]
            else:
                parts = [(node.sector + at // SECTOR, min(MOST_IN_RECORD, node.size - at),
                          0x80 if node.size - at > MOST_IN_RECORD else 0)
                         for at in range(0, max(node.size, 1), MOST_IN_RECORD)]
                if not node.size:
                    parts = [(self.plan.first_file, 0, 0)]
            for where, size, flags in parts:
                record = self._record(name, where, size, node.time, flags | _is_hidden(node))
                if len(out) % SECTOR + len(record) > SECTOR:
                    out += bytes(-len(out) % SECTOR)
                out += record
        return bytes(out) + bytes(-len(out) % SECTOR)

    @staticmethod
    def _record(name, where, size, when, flags):
        t = time.localtime(when)
        date = struct.pack("BBBBBBb", min(max(t.tm_year - 1900, 0), 255), t.tm_mon, t.tm_mday, t.tm_hour, t.tm_min,
                           min(t.tm_sec, 59), (t.tm_gmtoff or 0) // 900)
        length = 33 + len(name) + (1 - len(name) % 2)
        return (struct.pack("BB", length, 0) + _both32(where) + _both32(size) + date + struct.pack("BBB", flags, 0, 0)
                + _both16(1) + bytes([len(name)]) + name).ljust(length, b"\0")

    # -- the volume

    def volume(self):
        def text(value, size):
            if self.joliet:
                return _wide(_fit(value, "", size // 2 * 2, _wide).ljust(size // 2)).ljust(size, b"\0")[:size]
            return value.encode("ascii")[:size].ljust(size)
        plan = self.plan
        date = time.strftime("%Y%m%d%H%M%S00", time.localtime(plan.made)).encode("ascii") \
            + struct.pack("b", (time.localtime(plan.made).tm_gmtoff or 0) // 900)
        never = b"0" * 16 + b"\0"
        table = len(self.table("<"))
        label = plan.label if self.joliet else _plain(plan.label)
        out = bytes([2 if self.joliet else 1]) + b"CD001\1\0" + text("", 32) + text(label, 32) + bytes(8)
        out += _both32(plan.sectors) + (b"%/E" if self.joliet else b"").ljust(32, b"\0")
        out += _both16(1) * 2 + _both16(SECTOR)
        out += _both32(table) + struct.pack("<II", self.little, 0) + struct.pack(">II", self.big, 0)
        out += self._record(b"\0", *self.places[id(plan.top)], plan.top.time, 2)
        out += text("", 128) * 3 + text(f"PIT TOOLS {VERSION}", 128) + text("", 37) * 3
        return out + date * 2 + never * 2 + b"\1\0"
