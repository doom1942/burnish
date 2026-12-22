# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Results reduced to what a chart can show, kept up to date while a test runs.

The HTML reports and the Mac app both draw from these, so neither has to analyse
readings itself. A chart has a fixed number of columns from the start of the
disc to the end. The disc map has rings from the hub to the edge.
"""

import math

from . import mmc
from .scan import GRADES

COLUMNS = 720
RINGS = 40

#        inner and outer radius of the data area in mm, sectors in one full layer
SHAPES = {"cd": (25, 58, 359_849), "dvd": (24, 58, 2_295_104), "bd": (24, 58, 12_219_392)}
CLASSES = [name for name, _first, _second in GRADES] + ["Poor", "Unreadable"]
STATES = ["good", "slow", "recovered", "bad"]


def column_of(sector, end):
    return min(COLUMNS - 1, max(0, sector * COLUMNS // max(end, 1)))


def ring_of(sector, kind_key, layer_break=None):
    """Which ring a sector is on. Data fills equal areas, not equal radii."""
    inner, outer, full = SHAPES[kind_key]
    if layer_break and sector >= layer_break:       # the second layer runs back inwards
        sector = max(0, 2 * layer_break - sector)
    share = min(1.0, sector / max(full, layer_break or 0))
    radius = math.sqrt(inner ** 2 + share * (outer ** 2 - inner ** 2))
    return min(RINGS - 1, int((radius - inner) / (outer - inner) * RINGS))


def _level(value, limit, shares):
    for i, share in enumerate(shares):
        if value <= limit * share:
            return i
    return len(shares)


class ScanPicture:
    """first, second and speed are {column: value}. lost is the columns with a
    place that could not be read. rings is a list of indexes into CLASSES, from
    the hub outwards, or None where nothing has been read."""

    def __init__(self, kind, end, layer_break=None):
        self.kind, self.end, self.layer_break = kind, end, layer_break
        self.first, self.second, self.speed, self.lost = {}, {}, {}, set()
        self.rings = [None] * RINGS
        self.first_total = self.second_total = self.first_max = self.second_max = 0
        self._groups = {}       # running sums, for limits that cover several readings
        self._means = {}        # column -> [sum, count], for limits on an average
        self._pace = {}         # column -> [sectors, seconds]
        self._last = None
        self._patches = 0       # unreadable patches already drawn

    def add(self, samples, unreadable=()):
        """Take in new readings. Returns only what changed, ready to send."""
        kind, changed, rings = self.kind, {"first": set(), "second": set(), "speed": set()}, set()
        width = kind.group * kind.step
        averaged = kind.first_uses == "avg"
        first_shares, second_shares = [g[1] for g in GRADES], [g[2] for g in GRADES]

        def stain(sector, level):
            ring = ring_of(sector, kind.key, self.layer_break)
            if self.rings[ring] is None or level > self.rings[ring]:
                self.rings[ring] = level
                rings.add(ring)

        for sector, first, second, seconds in samples:
            column = column_of(sector, self.end)
            self.first_total += first
            self.second_total += second
            if averaged:
                mean = self._means.setdefault(column, [0, 0])
                mean[0] += first
                mean[1] += 1
                self.first[column] = round(mean[0] / mean[1], 2)
                self.first_max = max(self.first_max, first)
            else:
                group = sector // width
                total = self._groups[group] = self._groups.get(group, 0) + first
                column_first = column_of(group * width, self.end)
                self.first[column_first] = max(self.first.get(column_first, 0), total)
                self.first_max = max(self.first_max, total)
                changed["first"].add(column_first)
                stain(sector, _level(total, kind.first_limit, first_shares))
            changed["first"].add(column)
            self.second[column] = max(self.second.get(column, 0), second)
            self.second_max = max(self.second_max, second)
            changed["second"].add(column)
            stain(sector, _level(second, kind.second_limit, second_shares))
            if self._last and seconds > self._last[1]:
                pace = self._pace.setdefault(column, [0, 0.0])
                pace[0] += sector - self._last[0]
                pace[1] += seconds - self._last[1]
                self.speed[column] = round(pace[0] / pace[1] / kind.sectors_1x, 2)
                changed["speed"].add(column)
            self._last = (sector, seconds)
        lost = set()
        for start, until in list(unreadable)[self._patches:]:
            for sector in range(start, max(until, start + 1), kind.step):
                stain(sector, len(CLASSES) - 1)
                lost.add(column_of(sector, self.end))
            self._patches += 1
        self.lost |= lost
        return {
            "first": [[c, self.first[c]] for c in sorted(changed["first"]) if c in self.first],
            "second": [[c, self.second[c]] for c in sorted(changed["second"])],
            "speed": [[c, self.speed[c]] for c in sorted(changed["speed"])],
            "rings": [[r, self.rings[r]] for r in sorted(rings)],
            "lost": sorted(lost),
            "first_max": self.first_max, "second_max": self.second_max,
            "first_total": self.first_total, "second_total": self.second_total,
        }


class TransferPicture:
    """rate is {column: MB/s}. state is {column: index into STATES}."""

    def __init__(self, end):
        self.end = end
        self.rate, self.state = {}, {}
        self.counts = dict.fromkeys(STATES, 0)
        self._sums = {}

    def add(self, steps):
        rates, states = set(), set()
        for sector, sectors, seconds, state in steps:
            self.counts[state] += 1
            level = STATES.index(state)
            for column in range(column_of(sector, self.end),
                                column_of(sector + sectors - 1, self.end) + 1):
                if state != "bad":
                    total = self._sums.setdefault(column, [0, 0.0])
                    total[0] += sectors
                    total[1] += seconds
                    self.rate[column] = round(total[0] * mmc.SECTOR / total[1] / 1e6, 2)
                    rates.add(column)
                if level >= self.state.get(column, 0):
                    self.state[column] = level
                    states.add(column)
        return {"rate": [[c, self.rate[c]] for c in sorted(rates)],
                "state": [[c, self.state[c]] for c in sorted(states)], "counts": self.counts}
