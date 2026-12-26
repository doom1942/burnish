# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Which files are on a disc and where, so that a bad spot can be given a name.

Reads ISO 9660 (ECMA-119) with its Joliet and Rock Ridge names, and UDF (ECMA-167).
Between them they are on nearly every data disc. The layouts come from the standards.
"""

import bisect
import contextlib
import struct
import time
from typing import NamedTuple

from . import mmc
from .bench import ReadError
from .drive import DriveError

LISTED = 200            # affected files kept in a result
CACHED = 32             # sectors read at a time, which is 64 KB
DAMAGED = (ReadError, DriveError, ValueError, LookupError, struct.error)     # what a damaged disc can lead to


class File(NamedTuple):
    path: str
    size: int
    extents: list       # [(first sector, sectors), ...]


class Tree(NamedTuple):
    system: str
    label: str
    files: list
    complete: bool      # False if it took too long, or part of it could not be read


class ImageReader:
    """Reads an image as if it were a disc."""

    def __init__(self, f):
        self.f = f

    def read(self, lba, count):
        self.f.seek(lba * mmc.SECTOR)
        return self.f.read(count * mmc.SECTOR).ljust(count * mmc.SECTOR, b"\0")


class _Cache:
    """Directories are small and close together, so read them 64 KB at a time."""

    def __init__(self, reader, blocks, seconds):
        self.reader, self.blocks, self.parts = reader, blocks, {}
        self.deadline = time.monotonic() + seconds

    def read(self, sector, size):
        if not 0 <= sector < self.blocks:
            raise ValueError("outside the disc")
        out, end = b"", min(sector + -(-size // mmc.SECTOR), self.blocks)
        while sector < end:
            part, at = divmod(sector, CACHED)
            if part not in self.parts:
                if time.monotonic() > self.deadline:
                    raise TimeoutError
                self.parts[part] = self._fetch(part * CACHED)
            piece = self.parts[part][at * mmc.SECTOR:(at + end - sector) * mmc.SECTOR]
            if not piece:
                raise ReadError("unreadable")
            out += piece
            sector += len(piece) // mmc.SECTOR
        return out[:size]

    def _fetch(self, start):
        count = min(CACHED, self.blocks - start)
        try:
            return self.reader.read(start, count)
        except ReadError as e:
            if e.timed_out:
                raise
        out = b""
        with contextlib.suppress(ReadError):        # as far as it goes
            for sector in range(start, start + count):
                if time.monotonic() > self.deadline:
                    break
                out += self.reader.read(sector, 1)
        return out


def read_tree(reader, blocks, session_start=0, seconds=20):
    """The files on a disc, or None if it has no file system that this can read.
    `session_start` is where the last session begins, on a disc with more than one."""
    cache = _Cache(reader, blocks, seconds)
    for system in (_Udf, _Iso):
        with contextlib.suppress(TimeoutError, *DAMAGED):
            tree = system(cache, session_start).tree()
            if tree:
                return tree
    return None


class _System:
    """What both have in common: walking a tree of directories, which may be damaged."""
    name = ""

    def __init__(self, cache, start):
        self.cache, self.start = cache, start
        self.label, self.files, self.complete = "", [], True

    def tree(self):
        root = self.open()
        if root is None:
            return None
        waiting, seen = [("", root)], set()
        while waiting:
            path, directory = waiting.pop()
            if repr(directory) in seen:
                continue
            seen.add(repr(directory))
            try:
                for name, is_directory, thing in self.entries(directory):
                    if is_directory:
                        waiting.append((f"{path}{name}/", thing))
                    else:
                        self.files.append(File(path + name, *thing))
            except TimeoutError:
                self.complete = False
                break
            except DAMAGED:
                self.complete = False
        return Tree(self.name, self.label, sorted(self.files), self.complete) if self.files else None


# --------------------------------------------------------------------------
# ISO 9660

class _Iso(_System):
    name = "ISO 9660"

    def open(self):
        """Finds the root directory. A directory is (sector, size)."""
        self.joliet = self.rock_ridge = False
        self.skip = 0           # bytes to skip before the extra fields of Rock Ridge
        plain = joliet = None
        for sector in range(self.start + 16, self.start + 48):
            volume = self.cache.read(sector, mmc.SECTOR)
            if volume[1:6] != b"CD001" or volume[0] == 255:
                break
            if volume[0] == 1 and not plain:
                plain = volume
            elif volume[0] == 2 and volume[88:91] in (b"%/@", b"%/C", b"%/E"):
                joliet = volume
        if not plain:
            return None
        root = self._place(plain[156:190])
        self.label = plain[40:72].decode("ascii", "replace").strip("\0 ")       # filled up with either
        first = self.cache.read(root[0], mmc.SECTOR)
        extra = first[34:first[0]]
        if extra[:2] == b"SP" and extra[4:6] == b"\xbe\xef":
            self.rock_ridge, self.skip = True, extra[6]
        if joliet and not (self.rock_ridge and self._has_long_names(root)):
            self.joliet, root = True, self._place(joliet[156:190])
            self.label = joliet[40:72].decode("utf-16-be", "replace").strip("\0 ") or self.label
        return root

    def _has_long_names(self, directory):
        """Macs write Rock Ridge without the names, so those are only in Joliet."""
        return any(kind == b"NM" for record in self._records(directory) for kind, _body in self._extras(record))

    @staticmethod
    def _place(record):
        return struct.unpack("<I", record[2:6])[0] + record[1], struct.unpack("<I", record[10:14])[0]

    def _records(self, directory):
        data, at = self.cache.read(*directory), 0
        while at < len(data):
            size = data[at]
            if not size:                            # the rest of this sector is empty
                at = (at // mmc.SECTOR + 1) * mmc.SECTOR
                continue
            record = data[at:at + size]
            at += size
            if len(record) >= 34 and record[33:33 + record[32]] not in (b"\0", b"\1"):      # itself, and its parent
                yield record

    def entries(self, directory):
        unfinished = None
        for record in self._records(directory):
            flags = record[25]
            name, moved = self._name(record)
            place, length = self._place(record)
            if name is None:
                continue
            if moved is not None:                   # its real place is elsewhere, to limit the depth
                place, length = self._place(self.cache.read(moved, mmc.SECTOR)[:34])
                yield name, True, (place, length)
            elif flags & 0x02:
                yield name, True, (place, length)
            else:
                extent = (place, -(-length // mmc.SECTOR))
                if unfinished and unfinished[0] == name:
                    unfinished[1] += length
                    unfinished[2].append(extent)
                else:
                    unfinished = [name, length, [extent]]
                if not flags & 0x80:                # there is no more of it to come
                    yield name, False, (unfinished[1], [e for e in unfinished[2] if e[1]])
                    unfinished = None

    def _name(self, record):
        """The best name there is, and where a relocated directory went. The name is None
        for what is only there for the sake of the format."""
        raw = record[33:33 + record[32]]
        if self.joliet:
            return raw.decode("utf-16-be", "replace").split(";")[0].replace("/", ":"), None
        name = raw.decode("ascii", "replace").split(";")[0].rstrip(".")
        moved, better = None, b""
        if self.rock_ridge:
            for kind, body in self._extras(record):
                if kind == b"NM" and not body[0] & 0x06:
                    better += body[1:]
                elif kind == b"CL":
                    moved = struct.unpack("<I", body[:4])[0]
                elif kind == b"RE":
                    return None, None
        return (better.decode("utf-8", "replace") if better else name).replace("/", ":"), moved

    def _extras(self, record):
        """The fields of Rock Ridge for a file or directory, as (kind, contents)."""
        area = record[33 + record[32] + (1 - record[32] % 2) + self.skip:]
        for _ in range(16):                         # they can go on elsewhere
            follows = None
            while len(area) >= 4 and 4 <= area[2] <= len(area):
                kind, body = area[:2], area[4:area[2]]
                area = area[area[2]:]
                if kind == b"CE":
                    follows = [struct.unpack("<I", body[i:i + 4])[0] for i in (0, 8, 16)]
                elif kind == b"ST":
                    break
                else:
                    yield kind, body
            if not follows:
                return
            sector, offset, size = follows
            area = self.cache.read(sector, offset + size)[offset:]


# --------------------------------------------------------------------------
# UDF

def _tag(data, *kinds):
    """The kind of a UDF descriptor, which must be one of these."""
    kind = struct.unpack("<H", data[:2])[0]
    if kind not in kinds or (sum(data[:16]) - data[4]) & 0xFF != data[4]:
        raise ValueError("not a UDF descriptor of that kind")
    return kind


def _text(raw):
    """Characters of one or two bytes each, which the first byte tells."""
    if not raw or raw[0] not in (8, 16, 254, 255):
        return ""
    return raw[1:].decode("latin-1" if raw[0] in (8, 254) else "utf-16-be", "replace").strip("\0")


def _long(raw):
    """A place in UDF: (block, partition) and the length there."""
    length, block, partition = struct.unpack("<IIH", raw[:10])
    return (block, partition), length


class _Udf(_System):
    name = "UDF"

    def open(self):
        """Finds the root directory. A directory is the place of its file entry."""
        for anchor in (self.start + 256, self.cache.blocks - 1, self.cache.blocks - 257, self.start + 512):
            with contextlib.suppress(*DAMAGED):
                data = self.cache.read(anchor, 512)
                _tag(data, 2)
                break
        else:
            return None
        size, sector = struct.unpack("<II", data[16:24])
        starts, volume = {}, None
        for at in range(sector, sector + min(-(-size // mmc.SECTOR), 64)):
            data = self.cache.read(at, mmc.SECTOR)
            try:
                kind = _tag(data, 1, 4, 5, 6, 7, 8)
            except ValueError:
                break
            if kind == 5:
                number, start = struct.unpack("<H", data[22:24])[0], struct.unpack("<I", data[188:192])[0]
                starts[number] = start
            elif kind == 6:
                volume = data
            elif kind == 8:
                break
        if not volume or struct.unpack("<I", volume[212:216])[0] != mmc.SECTOR:
            return None
        self.label = _text(volume[84:84 + min(volume[211], 127)])
        self._partitions(volume, starts)
        place, _length = _long(volume[248:264])
        data = self._block(place)
        _tag(data, 256)
        return _long(data[400:416])[0]

    def _partitions(self, volume, starts):
        """How to find a block of each partition: a start, or a list of stretches."""
        self.partitions = []
        at, count = 440, struct.unpack("<I", volume[268:272])[0]
        for _ in range(min(count, 8)):
            kind, size = volume[at], volume[at + 1]
            if kind == 1:
                self.partitions.append(starts[struct.unpack("<H", volume[at + 4:at + 6])[0]])
            elif kind == 2 and b"*UDF Metadata Partition" in volume[at + 4:at + 36]:
                number, place = struct.unpack("<HI", volume[at + 38:at + 44])
                self.partitions.append(starts[number])          # to find the stretches with
                last = len(self.partitions) - 1
                self.partitions[last] = self._entry((place, last))[1]
            else:
                raise ValueError("a kind of partition this cannot read")
            at += max(size, 1)

    def _sector(self, place):
        block, partition = place
        where = self.partitions[partition]
        if isinstance(where, int):
            return where + block
        for start, length in where:
            if block < length:
                return start + block
            block -= length
        raise ValueError("outside its partition")

    def _block(self, place):
        return self.cache.read(self._sector(place), mmc.SECTOR)

    def _entry(self, place):
        """A file entry: (size, extents, contents if they are kept in the entry itself, is a directory)."""
        data = self._block(place)
        extended = _tag(data, 261, 266) == 266
        size = struct.unpack("<Q", data[56:64])[0]
        base = 216 if extended else 176
        attributes, used = struct.unpack("<II", data[base - 8:base])
        area = data[base + attributes:base + attributes + used]
        way = data[34] & 7
        if way == 3:
            return size, [(self._sector(place), 1)], area[:size], data[27] == 4
        extents, step = [], {0: 8, 1: 16}[way]
        for _ in range(64):                         # a list can go on in another block
            follows = None
            for at in range(0, len(area) - step + 1, step):
                length = struct.unpack("<I", area[at:at + 4])[0]
                kind, length = length >> 30, length & 0x3FFFFFFF
                if not length:
                    break
                where = _long(area[at:at + 16])[0] if way else (struct.unpack("<I", area[at + 4:at + 8])[0], place[1])
                if kind == 3:
                    follows = where
                    break
                if kind == 0:
                    extents.append((self._sector(where), -(-length // mmc.SECTOR)))
            if not follows:
                break
            data = self._block(follows)
            _tag(data, 258)
            area = data[24:24 + struct.unpack("<I", data[20:24])[0]]
        return size, extents, None, data[27] == 4

    def entries(self, directory):
        size, extents, data, _is_directory = self._entry(directory)
        if data is None:
            data = b"".join(self.cache.read(start, count * mmc.SECTOR) for start, count in extents)[:size]
        at = 0
        while at + 38 <= len(data):
            _tag(data[at:], 257)
            flags, name_size = data[at + 18], data[at + 19]
            place, _length = _long(data[at + 20:at + 36])
            own = struct.unpack("<H", data[at + 36:at + 38])[0]
            name = _text(data[at + 38 + own:at + 38 + own + name_size]).replace("/", ":")
            at += (38 + own + name_size + 3) // 4 * 4
            if flags & 0x0C:                        # deleted, or the parent
                continue
            if flags & 0x02:
                yield name, True, place
                continue
            try:
                length, where, inside, _is_directory = self._entry(place)
            except DAMAGED:
                self.complete = False               # where its contents are cannot be read, so it is lost
                with contextlib.suppress(*DAMAGED):
                    yield name, False, (0, [(self._sector(place), 1)])
                continue
            yield name, False, (length, where if inside is None else [(self._sector(place), 1)])


def at(tree, sector):
    """The file that a sector belongs to: (File, how many bytes into it), or None."""
    for file in tree.files:
        before = 0
        for start, count in file.extents:
            if start <= sector < start + count:
                return file, (before + sector - start) * mmc.SECTOR
            before += count
    return None


# --------------------------------------------------------------------------
# bad spots

PROBLEMS = ("unreadable", "different", "over the limits", "needed a retry", "slow")     # worst first


def affected(tree, spots):
    """The files that have bad spots, worst first. spots is [(first sector, next sector,
    one of PROBLEMS), ...]. Returns what goes into a result."""
    pieces = sorted((start, start + count, i) for i, f in enumerate(tree.files) for start, count in f.extents)
    starts, reach = [p[0] for p in pieces], []
    for piece in pieces:                            # how far anything that starts before this one gets
        reach.append(max(piece[1], reach[-1] if reach else 0))
    found, outside = {}, 0
    for first, until, problem in spots:
        at, hit = bisect.bisect_left(starts, until) - 1, False
        while at >= 0 and reach[at] > first:
            start, end, i = pieces[at]
            if end > first:
                hit = True
                worst, sectors = found.get(i, (len(PROBLEMS), {}))
                sectors[problem] = sectors.get(problem, 0) + min(end, until) - max(start, first)
                found[i] = min(worst, PROBLEMS.index(problem)), sectors
            at -= 1
        outside += not hit
    order = sorted(found, key=lambda i: (found[i][0], -max(found[i][1].values()), tree.files[i].path))
    return {"system": tree.system, "label": tree.label, "count": len(tree.files), "complete": tree.complete,
            "affected_count": len(order), "unreadable_count": sum(not found[i][0] for i in order), "outside": outside,
            "affected": [{"path": tree.files[i].path, "size": tree.files[i].size, "problem": PROBLEMS[found[i][0]],
                          "sectors": found[i][1][PROBLEMS[found[i][0]]], "sector": tree.files[i].extents[0][0]}
                         for i in order[:LISTED]]}


def summary(found):
    """In a sentence, without naming any."""
    if not found["affected_count"]:
        text = "No file is on a bad spot."
    else:
        n, lost = found["affected_count"], found["unreadable_count"]
        text = f"{n:,} of {found['count']:,} files {'are' if n != 1 else 'is'} on a bad spot"
        text += f", {lost:,} of them unreadable in places." if lost else "."
    return text + ("" if found["complete"] else " Not every folder could be read, so there may be more.")
