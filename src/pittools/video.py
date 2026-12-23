# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""DVD-Video: where its files have to be, and where the second layer of a disc can start.

A film is in title sets. Each has an .IFO file that says how far away its .VOB files are,
and where in them each scene ("cell") starts. Players go by that and not by the names, so
the files have to be exactly there. A second layer has to start with a scene and with a
block of 16 sectors, or players stumble over it.
"""

from . import mmc
from .drive import DriveError

FOLDER = "VIDEO_TS"
ONE_LAYER = 2_295_104           # sectors on a DVD+R
FIRST_LAYER = 2_086_912         # sectors on the first layer of a DVD+R DL, at most


def _number(data, at, size=4):
    return int.from_bytes(data[at:at + size], "big")


def scenes(info):
    """Where the scenes of a title set start, in sectors from the start of its titles. Not
    those that are filmed from several angles, because these are woven into each other."""
    starts = set()
    if info[:12] != b"DVDVIDEO-VTS":
        return []
    table = _number(info, 0xCC) * mmc.SECTOR
    for i in range(_number(info, table, 2)):
        chain = table + _number(info, table + 12 + 8 * i)
        cells = chain + _number(info, chain + 0xE8, 2)
        for at in range(cells, cells + 24 * _number(info, chain + 3, 1), 24):
            if len(info) >= at + 24 and info[at] >> 6 == 0:
                starts.add(_number(info, at + 8))
    return sorted(starts)


def layer_break(places, total):
    """The best place for the second layer to start: a scene in the second half of the disc,
    but as early as possible. `places` are their sectors on the disc. None if there is none."""
    return min((at for at in places if total <= 2 * at and at <= FIRST_LAYER), default=None)


def in_image(tree, reader, total):
    """Where the second layer of a finished image can start. None if there is no good place."""
    places = []
    for name, file in ((f.path.upper(), f) for f in tree.files):
        if name.startswith(f"{FOLDER}/VTS_") and name.endswith("_0.IFO") and len(file.extents) == 1:
            start, count = file.extents[0]
            info = reader.read(start, min(count, 2048))
            places += [start + _number(info, 0xC4) + at for at in scenes(info)]
    return layer_break([at for at in places if at % mmc.ECC == 0], total)


# --------------------------------------------------------------------------
# putting one together

class TitleSet:
    """The files of a title set, or of the first menu, and how far each is from its .IFO."""

    def __init__(self, name, files):
        self.name, self.wrong = name, None
        info, menu, backup = (files.get(f"{name}.{ending}") for ending in ("IFO", "VOB", "BUP"))
        titles = [files[n] for n in sorted(files) if n[:6] == name[:6] and n[7:] in {f"{i}.VOB" for i in range(1, 10)}]
        self.scenes = []
        if not info:
            self.wrong = f"{name}.IFO is missing"
            wanted = [(node, None) for node in (menu, *titles, backup) if node]
        else:
            data = _read(info)
            last, menu_at, titles_at = (_number(data, at) for at in (0x0C, 0xC0, 0xC4))
            wanted = [(info, 0)]
            if menu:
                wanted.append((menu, menu_at or None))
            wanted += [(node, titles_at or None if i == 0 else None) for i, node in enumerate(titles)]
            if backup:
                wanted.append((backup, last + 1 - backup.sectors if last else None))
            self.scenes = [titles_at + at for at in scenes(data)] if titles else []
        self.places, at = [], 0
        for node, place in wanted:
            place = at if place is None else place
            if place < at or place > at + 512:          # so the .IFO does not describe these files
                place, self.wrong = at, f"{name}.IFO describes other files than there are"
            self.places.append((node, place))
            at = place + node.sectors
        self.sectors = at


def _read(node):
    try:
        with open(node.path, "rb") as f:
            return f.read(4096 * mmc.SECTOR)
    except OSError as e:
        raise DriveError(f"{node.name} cannot be read: {e.strerror}") from e


def arrange(folder, start, after):
    """Say where the files of a DVD-Video go, from sector `start` on. `after` is how much comes
    behind them. Returns the files in order, where the last one ends, what looks wrong, and
    where a second layer can start."""
    files = {c.name: c for c in folder.children if not c.is_folder}
    names = [FOLDER, *sorted({n[:6] + "_0" for n in files if n.startswith("VTS_") and n[4:6].isdigit()})]
    sets = [TitleSet(name, files) for name in names]
    arranged = {id(node) for s in sets for node, _place in s.places}
    others = [c for _name, c in sorted(files.items()) if id(c) not in arranged]
    total = start + sum(s.sectors for s in sets) + sum(n.sectors for n in others) + after
    second, wrong = None, [s.wrong for s in sets if s.wrong]
    if total > ONE_LAYER:
        # A scene starts wherever it does, so its title set moves until that is the start of a block
        at, places = start, {}
        for s in sets:
            places.update((-(-(at + scene) // mmc.ECC) * mmc.ECC, (s, scene)) for scene in s.scenes)
            at += s.sectors
        second = layer_break(places, total + mmc.ECC)
        moved, scene = places.get(second, (None, 0))
    ordered, at = [], start
    for s in sets:
        if second and s is moved:
            at = second - scene
        for node, place in s.places:
            node.sector = at + place
            ordered.append(node)
        at += s.sectors
    for node in others:
        node.sector, at = at, at + node.sectors
    if total > ONE_LAYER and not second:
        wrong.append("the second layer cannot start between two scenes")
    return ordered + others, at, wrong, second
