# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""What can be burned: disc images in the forms that people have them, and files.

An Image and a build.Plan are used in the same way. `about` says what it is, and
source(sector, count) hands out the 2,048 bytes of each sector.
"""

import contextlib
import hashlib
import os
import re
import shutil

from . import build, files, mmc, video
from .drive import DriveError

RAW = mmc.CD_SECTOR                         # an image of a CD can have the parts around the data as well
SYNC = b"\0" + b"\xff" * 10 + b"\0"         # which then start with this
OTHER_KINDS = {".toc", ".nrg", ".mds", ".mdf", ".ccd", ".cdi", ".b5t", ".b6t", ".isz",
               ".zip", ".rar", ".7z", ".gz", ".bz2", ".xz"}


class Image:
    """A disc image. Raises DriveError if burning it would only waste a disc."""

    def __init__(self, path):
        self.name = os.path.basename(path)
        self.layer_break = None             # sectors on the first layer, if the image says so
        self.skip, self.stride = 0, mmc.SECTOR
        self.f = None
        try:
            ending = os.path.splitext(path)[1].lower()
            if ending == ".cue":
                path = self._read_cue(path)
            elif ending == ".dvd":
                path = self._read_dvd(path)
            self.path = path
            self.f = open(path, "rb")       # noqa: SIM115 - close() does
            self.size = os.path.getsize(path)
            self._look(ending)
        except OSError as e:
            self.close()
            raise DriveError(f"{self.name} could not be opened: {e.strerror}") from e
        except DriveError:
            self.close()
            raise

    def close(self):
        if self.f:
            self.f.close()

    @property
    def is_plain(self):
        """Whether the file is what goes on the disc, byte for byte."""
        return self.stride == mmc.SECTOR

    # -- what it is

    def _look(self, ending):
        if not self.size:
            raise DriveError(f"{self.name} is empty")
        self.f.seek(max(0, self.size - 512))
        if self.f.read(4) == b"koly":
            raise DriveError(f"{self.name} is a compressed Mac disk image, and nothing could read a disc of it. Turn "
                             "it into a plain one first: hdiutil convert IMAGE.dmg -format UDTO -o IMAGE")
        self.f.seek(0)
        if self.f.read(12) == SYNC:
            self._look_at_raw()
        self.sectors = self.size // RAW if self.stride == RAW else -(-self.size // mmc.SECTOR)
        tree = files.read_tree(self, self.sectors)
        if not tree and ending in OTHER_KINDS:
            raise DriveError(f"{self.name} is not a plain disc image. Burnish burns .iso, .cdr and .img images, "
                             ".bin with .cue, and .dmg images that are not compressed.")
        note = None
        if not tree and not self._is_apple():
            note = ("Burnish does not recognise what is in this file. If it is not a disc image, the disc will not "
                    "be readable.")
        elif _has_video(tree) and not self.layer_break and self.sectors > video.ONE_LAYER:
            self.layer_break = video.in_image(tree, self, self.sectors)
            if not self.layer_break:
                note = ("Players may have trouble with this DVD-Video: the second layer cannot start between two "
                        "scenes.")
        self.about = {"name": self.name, "size": self.sectors * mmc.SECTOR if self.stride == RAW else self.size,
                      "sectors": self.sectors, "label": tree.label if tree else "",
                      "system": tree.system if tree else "", "count": len(tree.files) if tree else None,
                      "video": _has_video(tree), "layer_break": self.layer_break, "note": note}

    def _look_at_raw(self):
        """Every sector has its kind behind the sync pattern. Audio has neither."""
        kinds = set()
        for sector in (0, self.size // RAW - 1):
            self.f.seek(sector * RAW)
            head = self.f.read(16)
            kinds.add(head[15] if head[:12] == SYNC else 0)
        if kinds == {1}:
            self.skip, self.stride = 16, RAW
            return
        what = "has audio tracks" if 0 in kinds else "is a Mode 2 CD, such as a game or a Video CD"
        raise DriveError(f"{self.name} {what}, which Burnish cannot burn yet")

    def _is_apple(self):
        """Whether it starts as Apple's own file systems and partition maps do."""
        self.f.seek(0)
        start = self.f.read(4096)
        return start[:2] == b"ER" or start[512:520] == b"EFI PART" or start[1024:1026] in (b"H+", b"HX", b"BD")

    # -- descriptions of an image in another file

    def _beside(self, path, name):
        """The file that a description is about. Paths in it are often from another computer."""
        name = name.replace("\\", "/")
        folder = os.path.dirname(path)
        for candidate in (os.path.join(folder, name), os.path.join(folder, os.path.basename(name))):
            if os.path.isfile(candidate):
                return candidate
        raise DriveError(f"{self.name} belongs to {os.path.basename(name)}, which is not next to it")

    def _read_cue(self, path):
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read(1 << 20)
        named = re.findall(r'^\s*FILE\s+(?:"([^"]+)"|(\S+))\s+(\w+)', text, re.M | re.I)
        tracks = re.findall(r"^\s*TRACK\s+\d+\s+(\S+)", text, re.M | re.I)
        if not named or not tracks:
            raise DriveError(f"{self.name} does not say which image it is about")
        if any(kind.upper() == "AUDIO" for kind in tracks):
            raise DriveError(f"{self.name} has audio tracks, which Burnish cannot burn yet")
        if len(named) > 1 or len(tracks) > 1:
            raise DriveError(f"{self.name} describes a CD with {len(tracks)} tracks, and Burnish burns CDs with one")
        return self._beside(path, named[0][0] or named[0][1])

    def _read_dvd(self, path):
        """Two lines: where the second layer starts, and the name of the image."""
        with open(path, encoding="utf-8", errors="replace") as f:
            lines = [line.strip() for line in f.read(1 << 16).splitlines() if line.strip()]
        for line in lines[:-1]:
            found = re.match(r"LayerBreak\s*=\s*(\d+)$", line, re.I)
            if found:
                self.layer_break = int(found.group(1)) or None
        if not lines:
            raise DriveError(f"{self.name} is empty")
        return self._beside(path, lines[-1])

    # -- what is in it

    def source(self, sector, count):
        """These sectors, filled up with zeros after the end."""
        self.f.seek(sector * self.stride)
        data = self.f.read(count * self.stride)
        if self.stride == RAW:
            data = b"".join(data[at + self.skip:at + self.skip + mmc.SECTOR] for at in range(0, len(data), RAW))
        return data.ljust(count * mmc.SECTOR, b"\0")

    read = source                           # as files.read_tree() asks for it


def _has_video(tree):
    return bool(tree) and any(f.path.upper().startswith(f"{video.FOLDER}/VIDEO_TS.") for f in tree.files)


def opened(paths, as_files=False, label=None):
    """One image, or a disc made of files and folders. close() it afterwards."""
    if as_files or len(paths) > 1 or os.path.isdir(paths[0]):
        return build.Plan(paths, label)
    return Image(paths[0])


class NewImage:
    """An image that is being made. It only gets its name once it is complete."""

    def __init__(self, path, replace=False):
        self.path = os.path.abspath(path)
        self.name = os.path.basename(path)
        self.part = self.path + ".part"
        self.size, self.digest = 0, hashlib.sha256()
        if os.path.isdir(self.path):
            raise DriveError(f"{self.name} is a folder. Give the image a name, such as disc.iso")
        if os.path.exists(self.path) and not replace:
            raise DriveError(f"{self.name} is there already. Add --force to replace it")
        try:
            self.f = open(self.part, "wb")          # noqa: SIM115 - finish() and close() do
        except OSError as e:
            raise DriveError(f"{self.name} could not be written there: {e.strerror}") from e

    def need(self, sectors):
        """Make sure that there is room for this much."""
        free = shutil.disk_usage(os.path.dirname(self.path)).free
        if sectors * mmc.SECTOR > free:
            raise DriveError(f"the image takes {mmc.size_text(sectors)}, and there is only room for "
                             f"{mmc.size_text(free // mmc.SECTOR)} there")

    def write(self, data):
        self.f.write(data)
        self.digest.update(data)
        self.size += len(data)

    def finish(self):
        """Give it its name. Returns what it is."""
        try:
            self.f.close()
            os.replace(self.part, self.path)
        except OSError as e:
            raise DriveError(f"{self.name} could not be saved: {e.strerror}") from e
        return {"name": self.name, "size": self.size, "sha256": self.digest.hexdigest()}

    def close(self):
        """Without finish(), nothing is left of it."""
        with contextlib.suppress(OSError):
            self.f.close()
        with contextlib.suppress(OSError):
            os.remove(self.part)


def dump(data, start=0):
    """Bytes as people look at them: where they are, in hexadecimal and as text, 16 in a line."""
    for at in range(0, len(data), 16):
        row = data[at:at + 16]
        pairs = " ".join(f"{b:02x}" for b in row)
        text = "".join(chr(b) if 32 <= b < 127 else "." for b in row)
        yield f"{start + at:04x}  {pairs:47}  {text}"
