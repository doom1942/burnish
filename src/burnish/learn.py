# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""What earlier burns say about the best way to burn a kind of disc.

They come in stripes. A test burn has many, at different speeds. Any other burn that was
scanned afterwards has some as well: its parts, if it changed speed on the way, or else a
few pieces of the disc. A burn that was only there to try the switches of the drive (trials.py)
counts as one stripe, but as a steady one: it was in the same place as the others of its kind.

How many errors a stripe has depends at least as much on where it is on the disc as on how
it was burned, and no two are in the same place. So they are never simply averaged. All of
them together are taken to be

    the kind of disc   a smooth curve from the middle to the edge
  x this disc          how it differs from that, which is usually not a lot
  x the speed          a factor for each, which can be another one at the edge than in the middle
  x the switches       a factor for each

which is solved by least squares, with odd stripes counting for less. What comes with it is
how sure each factor is. Two speeds on one disc are easy to compare. On two discs that takes
more of them, because one disc can be better than the next. A difference only counts if there
is less than a 5% chance that any of the ones in the same test is not really there.

With several switches on, their factors are multiplied. If two of them were always on together,
nobody can tell which one it was, so then they count as one.

If one speed is best near the middle of a disc and another one further out, the answer is a
recipe: which speed to burn each part at. Only a disc that can pause can follow one.
"""

import contextlib
import glob
import itertools
import json
import math
import os
import re
import statistics
from typing import NamedTuple

from . import mmc, scan, switches, writer

PLACES = 8                      # points of the curve across the disc
OWN = 4                         # points of how one disc differs from it
TURNS = 3                       # points of what a speed does to it
DISCS_DIFFER = 0.3              # how much one disc usually differs from the next, as the logarithm of the errors
ANYTHING = 5.0                  # the same if it can be as different as it likes
ALONG_THEM = 0.15               # and how much more or less that is a third of the way further out
KNOWN_FROM = 4                  # how many discs that knowledge counts for, once there are results
SHOWN = 25                      # points of a curve in a chart
SAME = 1.03                     # a faster speed with this much more errors is as good
WORTH_IT = 0.9                  # a switch has to leave less than this share of the errors
PULLS_ITS_WEIGHT = 0.95         # and so does each of several that only help together, if a little less
STEADY = 0.06                   # how much two burns in the same place differ, as the logarithm of the errors
STEADY_WORTH = 8                # and as how many burns that knowledge counts
SAME_ANYWAY = "Nothing to compare"
LIMIT = 100                     # the score of a disc that players can still be expected to cope with
CHANGES = 3                     # of speed in a recipe, at most
SHORTEST = 3                    # points of the curve that each part of it takes up, at least
CHANGE_COSTS = 0.15             # of the errors at one point. A change has to be worth more than that
RECIPE_HELPS = 0.95             # and the whole recipe has to leave less than this share of the errors
RECIPE_SURE = 0.65              # of the certainty that a speed needs. On made-up discs where one speed is as
                                # good as another everywhere, that gives a recipe less than 5% of the time


MB = 512                        # sectors
PIECE = 256 * MB                # of a burn that counts as one stripe, at most
SETTLES = 24 * MB               # after a change of speed. That part says little about either
SMALLEST = 32 * MB              # of a piece that says enough


# --------------------------------------------------------------------------
# solving it

def _inverse(matrix):
    """The inverse of a small matrix, by elimination."""
    n = len(matrix)
    rows = [list(row) + [float(i == j) for j in range(n)] for i, row in enumerate(matrix)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(rows[r][col]))
        rows[col], rows[pivot] = rows[pivot], rows[col]
        rows[col] = [v / rows[col][col] for v in rows[col]]
        for r in range(n):
            if r != col and rows[r][col]:
                factor = rows[r][col]
                rows[r] = [a - factor * b for a, b in zip(rows[r], rows[col])]
    return [row[n:] for row in rows]


def _times(a, b):
    """One matrix times another."""
    columns = list(zip(*b))
    return [[_dot(row, column) for column in columns] for row in a]


def _root(matrix):
    """The square root of a small matrix that says how things vary together (Cholesky)."""
    out = [[0.0] * len(matrix) for _ in matrix]
    for i, row in enumerate(matrix):
        for j in range(i + 1):
            rest = row[j] - _dot(out[i][:j], out[j][:j])
            out[i][j] = math.sqrt(max(0.0, rest)) if i == j else rest / out[j][j] if out[j][j] > 1e-9 else 0.0
    return out


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _between(at, points):
    """How much each of so many evenly spaced points says about a place from 0 to 1."""
    place = min(max(at, 0.0), 1.0) * (points - 1)
    left = min(int(place), points - 2)
    out = [0.0] * points
    out[left], out[left + 1] = 1 - (place - left), place - left
    return out


def sure_factor(comparisons, spare):
    """How many standard errors a difference has to be, for so many comparisons to be 95% sure
    all together. With few results to spare it takes more."""
    z, v = statistics.NormalDist().inv_cdf(1 - 0.05 / 2 / comparisons), max(spare, 1.5)
    return z + (z ** 3 + z) / (4 * v) + (5 * z ** 5 + 16 * z ** 3 + 3 * z) / (96 * v * v)


def _scatter(rows, expected, worth, least):
    """How much stripes of one sort differ that should be the same, as (that, how many results are to spare for it).
    `rows` are (how far off, how much that is trusted, how much of it went into the answer), `expected` is what was
    known about it before, and `worth` how many stripes that counts for."""
    spare = max(least, len(rows) - sum(used for _miss, _trust, used in rows)) + worth
    return max(0.03, math.sqrt((sum(trust * miss * miss for miss, trust, _used in rows) + worth * expected ** 2)
                               / spare)), spare


def _shows_both(a, b, ways):
    """Whether two ways can be compared on one disc: it has both speeds, and every switch that only one of them has was
    on for some of it and off for the rest."""
    speeds, on = {x for x, _bits in ways}, [bits for _x, bits in ways]
    return {a[0], b[0]} <= speeds and all(any(bits & bit for bits in on) and not all(bits & bit for bits in on)
                                          for bit in switches.single(a[1] ^ b[1]))


class Belief(NamedTuple):
    """What to expect as long as there are no results, as logarithms of the errors."""
    speeds: float = 1.4         # how much a speed can change them
    switches: float = 1.4       # and a switch
    scatter: float = 0.2        # how much two stripes differ that should be the same
    worth: float = 0.0          # how many stripes that knowledge counts for


class Model:
    """The stripes of some burns, taken apart. A stripe is a dictionary with "at", "x", "bits",
    "disc" and "score", and "steady" if it was in the same place as others. There can also be speeds
    and switches without a stripe. `known` says how much some speeds can change the errors, if that
    is less than usual, as {x: that}."""

    def __init__(self, stripes, belief=Belief(), speeds=(), extras=(), known=None):     # noqa: B008 - it cannot be changed
        self.belief, self.known = belief, known or {}
        self.speeds = sorted({s["x"] for s in stripes} | set(speeds), reverse=True)
        self.extras = sorted({bit for on in [s["bits"] for s in stripes] + [*extras] for bit in switches.single(on)})
        self.discs = sorted({s["disc"] for s in stripes})
        # How many errors a disc has with only steady stripes says nothing about discs of this kind, just about switches
        self.apart_from_others = set(self.discs) - {s["disc"] for s in stripes if not s.get("steady")}
        self.first_speed = PLACES + OWN * len(self.discs)
        self.size = self.first_speed + TURNS * len(self.speeds) + len(self.extras)
        rows = [[(i, v) for i, v in enumerate(self.row(s["at"], s["x"], s["bits"], s["disc"])) if v] for s in stripes]
        values, steady = [math.log(max(s["score"], 1.0)) for s in stripes], [bool(s.get("steady")) for s in stripes]
        trust, self.spread, self.steady, spare = [1.0] * len(rows), belief.scatter, STEADY, 0.0
        self.differ, self.along = DISCS_DIFFER, ALONG_THEM
        for _again in range(4):
            # What is steadier than an ordinary stripe says more
            says = [(self.spread / self.steady) ** 2 if is_steady else 1.0 for is_steady in steady]
            weights = [a * b for a, b in zip(trust, says)]
            matrix = self._rules()
            right = [0.0] * self.size
            for row, value, weight in zip(rows, values, weights):
                for i, a in row:
                    right[i] += weight * a * value
                    for j, b in row:
                        matrix[i][j] += weight * a * b
            self.inverse = self._turned(matrix)
            self.answer = [_dot(row, right) for row in self.inverse]
            if not rows:
                break
            misses = [value - sum(a * self.answer[i] for i, a in row) for row, value in zip(rows, values)]
            alike = [abs(m) * math.sqrt(more) for m, more in zip(misses, says)]
            usual = max(0.02, 1.5 * statistics.median(alike))
            trust = [min(1.0, 2.0 * usual / max(m, 1e-9)) for m in alike]
            used = [t * more * sum(a * b * self.inverse[i][j] for i, a in row for j, b in row)
                    for row, t, more in zip(rows, trust, says)]
            spare = 0.0
            if not all(steady):
                self.spread, spare = _scatter([(m, t, u) for m, t, u, is_steady in zip(misses, trust, used, steady)
                                               if not is_steady], belief.scatter, belief.worth, 1.0)
            if any(steady):
                self.steady, more = _scatter([(m, t, u) for m, t, u, is_steady in zip(misses, trust, used, steady)
                                              if is_steady], STEADY, STEADY_WORTH, 0.0)
                spare += more
            self.differ = self._usual(DISCS_DIFFER, [[1 / OWN] * OWN])
            self.along = self._usual(ALONG_THEM, [[float(i == k + 1) - float(i == k) for i in range(OWN)]
                                                  for k in range(OWN - 1)])
        pairs = max(1, len(self.speeds) * (len(self.speeds) - 1) // 2 + len(self.extras))
        self.factor = sure_factor(pairs, spare if rows else belief.worth)
        self.factor_between = sure_factor(pairs, KNOWN_FROM + len(self.discs) - 2)      # there are far fewer discs
        self.on = {d: {(s["x"], s["bits"]) for s in stripes if s["disc"] == d} for d in self.discs}

    def knows(self, x, bits):
        """Whether there is anything to say about this speed with these switches on."""
        return x in self.speeds and set(switches.single(bits)) <= set(self.extras)

    def _turned(self, matrix):
        """The inverse of all of it. What belongs to one disc has nothing to do with any other disc, so each disc can
        be taken out on its own. That makes two hundred discs as quick as a few."""
        rest = [*range(PLACES), *range(self.first_speed, self.size)]
        blocks = [range(at, at + OWN) for at in range(PLACES, self.first_speed, OWN)]
        core, own, tied = [[matrix[i][j] for j in rest] for i in rest], [], []
        for block in blocks:
            own.append(_inverse([[matrix[i][j] for j in block] for i in block]))
            link = [[matrix[i][j] for j in rest] for i in block]
            tied.append(_times(own[-1], link))
            for line, part in zip(core, _times(list(zip(*link)), tied[-1])):
                line[:] = [a - b for a, b in zip(line, part)]
        core = _inverse(core)
        out = [[0.0] * self.size for _ in range(self.size)]
        for i, line in zip(rest, core):
            for j, v in zip(rest, line):
                out[i][j] = v
        reach = [_times(t, core) for t in tied]
        for block, mine, far in zip(blocks, own, reach):
            for i, line in zip(block, far):
                for j, v in zip(rest, line):
                    out[i][j] = out[j][i] = -v
            for other, theirs in zip(blocks, tied):
                for i, line in zip(block, _times(far, list(zip(*theirs)))):
                    out[i][other.start:other.stop] = line
            for i, line in zip(block, mine):
                for j, v in zip(block, line):
                    out[i][j] += v
        return out

    def _usual(self, expected, parts):
        """How much discs differ, from these and from what was expected. `parts` say what of the
        points of one disc to look at."""
        total, count = KNOWN_FROM * expected ** 2, KNOWN_FROM
        for disc, at in zip(self.discs, range(PLACES, self.first_speed, OWN)):
            for part in parts if disc not in self.apart_from_others else ():
                unsure = _dot(part, [_dot(part, line[at:at + OWN]) for line in self.inverse[at:at + OWN]])
                total += _dot(part, self.answer[at:at + OWN]) ** 2 + self.spread ** 2 * max(0.0, unsure)
                count += 1
        return math.sqrt(total / count)

    def _rules(self):
        """What to assume as long as the results do not say otherwise: that nothing makes much of a
        difference, and that curves do not zigzag."""
        m = [[0.0] * self.size for _ in range(self.size)]

        def rule(strength, *parts):
            for i, a in parts:
                for j, b in parts:
                    m[i][j] += strength * a * b

        def expect(usual, *parts):
            rule((self.spread / usual) ** 2, *parts)
        for k in range(1, PLACES - 1):
            rule(0.3, (k - 1, 1), (k, -2), (k + 1, 1))
        for k in range(PLACES - 1):
            rule(0.01, (k, 1), (k + 1, -1))
        for k in range(PLACES):
            rule(1e-6, (k, 1))
        for disc, at in zip(self.discs, range(PLACES, self.first_speed, OWN)):
            usual = ANYTHING if disc in self.apart_from_others else self.differ
            expect(usual, *((at + i, 1 / OWN) for i in range(OWN)))
            for k in range(at, at + OWN - 1):
                expect(self.along, (k, 1), (k + 1, -1))
        end = self.size - len(self.extras)
        for at in range(self.first_speed, end, TURNS):
            rule(0.3, (at, 1), (at + 1, -2), (at + 2, 1))
        for k in range(self.first_speed, end):
            expect(self.known.get(self.speeds[(k - self.first_speed) // TURNS], self.belief.speeds), (k, 1))
        for k in range(end, self.size):
            expect(self.belief.switches, (k, 1))
        return m

    def row(self, at, x, bits=0, disc=None):
        """What goes into the errors in one place. Without a disc, it is the usual one."""
        return [*_between(at, PLACES),
                *(v if disc == d else 0.0 for d in self.discs for v in _between(at, OWN)),
                *(v if s == x else 0.0 for s in self.speeds for v in _between(at, TURNS)),
                *(float(bool(bits & bit)) for bit in self.extras)]

    def level(self, disc):
        """How many times the errors of a usual disc this one has, whatever it was burned like. As a logarithm."""
        at = PLACES + OWN * self.discs.index(disc)
        return sum(self.answer[at:at + OWN]) / OWN

    def expected(self, at, x, disc=None, bits=0):
        """The score to expect in one place."""
        return math.exp(_dot(self.row(at, x, bits, disc), self.answer))

    def apart(self, rows, others):
        """How far apart two ways are on average, each given as rows of the same places. As the
        logarithm of how many times the errors, and how unsure that is (one standard error)."""
        n = len(rows)
        difference = [(sum(a) - sum(b)) / n for a, b in zip(zip(*rows), zip(*others))]
        return _dot(difference, self.answer), self.unsure(difference)

    def unsure(self, difference):
        """How unsure something is that is made up of the answer like this (one standard error)."""
        return self.spread * math.sqrt(max(0.0, _dot(difference, [_dot(line, difference) for line in self.inverse])))

    def curve(self, x, bits=0, points=SHOWN):
        """The score to expect from the middle of the disc to the edge."""
        return [math.exp(_dot(self.row(i / (points - 1), x, bits), self.answer)) for i in range(points)]

    def draw(self, ways, other, luck, eager=1.0):
        """How far apart each of these ways could really be from another one, as logarithms of the errors.
        Every way is rows of the same places. Returns what is expected, and one of the ways in which it
        could be. `luck` is a random.Random, and `eager` how much it can do."""
        apart = [[(sum(a) - sum(b)) / len(rows) for a, b in zip(zip(*rows), zip(*other))] for rows in ways]
        expected = [_dot(difference, self.answer) for difference in apart]
        half = [[_dot(line, difference) for line in self.inverse] for difference in apart]
        root = _root([[_dot(a, b) for b in half] for a in apart])
        dice = [luck.gauss(0, self.spread * eager) for _ in apart]
        return expected, [e + _dot(line, dice) for e, line in zip(expected, root)]

    def average(self, x, bits=0):
        """(score to expect on average, how that changes with each part of the answer). `x` can
        also be a speed for each of the SHOWN points."""
        speeds = x if isinstance(x, list) else [x] * SHOWN
        rows = [self.row(i / (SHOWN - 1), speeds[i], bits) for i in range(SHOWN)]
        scores = [math.exp(_dot(row, self.answer)) for row in rows]
        total = sum(scores)
        return total / len(scores), [_dot(scores, column) / total for column in zip(*rows)]

    def compare(self, a, b, surer=1.0):
        """How many times the errors of way b way a has, as (that, lowest, highest). It is sure
        to be in between. A way is (x, bits). It takes more to be sure of two that were never on
        the same disc."""
        (one, slope), (other, slope_2) = self.average(*a), self.average(*b)
        apart = [x - y for x, y in zip(slope, slope_2)]
        error, ratio = self.unsure(apart), math.log(one / other)
        together = isinstance(a[0], list) or any(_shows_both(a, b, ways) for ways in self.on.values())
        factor = (self.factor if together else self.factor_between) * surer
        return tuple(math.exp(ratio + side * factor * error) for side in (0, -1, 1))

    def recipe(self, speeds):
        """The speed for each of the SHOWN points that leaves the fewest errors, without
        changing it more often than that is worth."""
        costs = {x: self.curve(x) for x in speeds}
        price = CHANGE_COSTS * min(statistics.fmean(c) for c in costs.values())
        done = {}

        def best(start, before, changes):
            """(what the rest of the disc costs from here, its speeds)"""
            if start == SHOWN:
                return 0.0, []
            key = start, before, changes
            if key not in done:
                options = []
                for x in speeds:
                    if x == before or (before and not changes):
                        continue
                    ends = range(start + SHORTEST, SHOWN - SHORTEST + 1) if changes > (before is not None) else ()
                    for end in (*ends, SHOWN):
                        cost, rest = best(end, x, changes - (before is not None))
                        cost += sum(costs[x][start:end]) + (price if before else 0)
                        options.append((cost, [x] * (end - start) + rest))
                done[key] = min(options, default=(math.inf, []))
            return done[key]
        return best(0, None, CHANGES)[1]


# --------------------------------------------------------------------------
# burns that were scanned afterwards

def ways_of(parts, bits):
    """The ways that the parts of a burn were burned, laid out like those of a test burn."""
    out = []
    for _start, kbps, x in parts:
        way = {"x": x, "kbps": kbps, "switches": switches.keys(bits), "name": switches.way_name(x, bits)}
        if way in out:
            out.remove(way)             # so that the last one is the one that it ended with
        out.append(way)
    return out


def of_burn(parts, bits, steps, scanned, room, end):
    """What a scan says about a burn, laid out like a test burn: {"ways", "stripes", "score"}, or
    None if that is nothing. `parts` is what speed it really had from where on, as
    [(first sector, kB/s, x)], and `steps` is what the burn was like."""
    if not room or not parts[0][2] or scanned.kind.key != "dvd":
        return None
    ways, stripes = ways_of(parts, bits), []
    for i, (start, _kbps, x) in enumerate(parts):
        until = min(end, parts[i + 1][0] if i + 1 < len(parts) else end)
        start += SETTLES if i else 0
        count = max(1, -(-(until - start) // PIECE))
        for n in range(count):
            first, last = (start + (until - start) * k // count for k in (n, n + 1))
            found = [s for s in scanned.samples if first <= s[0] < last]
            if last - first < SMALLEST or len(found) < 2 * scanned.kind.group:
                continue
            piece = scan.Scan.load(scanned.kind, found, [[max(a, first), min(b, last)] for a, b in scanned.unreadable
                                                         if a < last and b > first], places=scanned.places)
            real = [(s[1], s[2]) for s in steps if first <= s[0] < last]
            stats = scan.statistics_of(piece)
            stripes.append({
                "way": next(n for n, way in enumerate(ways) if way["x"] == x), "start": first, "sectors": last - first,
                "at": round((first + last) / 2 / room, 4), "score": scan.score_of(piece),
                "unreadable": len(piece.unreadable), "real_x": round(
                    sum(n for n, _s in real) / sum(s for _n, s in real) / scanned.kind.sectors_1x, 2) if real else None,
                **{key: {k: stats[part][k] for k in ("average", "max")}
                   for key, part in (("pi_errors", "first"), ("pi_failures", "second"))}})
    return {"ways": ways, "stripes": stripes, "score": scan.score_of(scanned)} if stripes else None


# --------------------------------------------------------------------------
# what it means

def percent(ratio):
    """1.5 as "50% more errors", 0.8 as "20% fewer errors" and 2.5 as "2.5 times the errors"."""
    if ratio >= 1.95:
        return f"{ratio:.1f} times the errors"
    return f"{100 * (ratio - 1):.0f}% more errors" if ratio >= 1 else f"{100 * (1 - ratio):.0f}% fewer errors"


def listed(items):
    return " and ".join(filter(None, (", ".join(items[:-1]), items[-1])))


def flatten(tests):
    """The stripes of these test burns in one list, as the model wants them. The burns that only tried the switches
    count as another disc, because the disc was erased in between."""
    out = []
    for n, test in enumerate(tests):
        for s in test.get("stripes", ()):
            if s.get("score") is not None:
                way = test["ways"][s["way"]]
                out.append({**s, "x": way["x"], "bits": switches.named(way["switches"]), "disc": n})
        tried = test.get("trials") or {"burns": ()}
        for burn in tried["burns"]:
            places = burn["places"]
            at = statistics.fmean(p["at"] for p in places) * tried["sectors"] / _room(test)
            score = math.exp(statistics.fmean(math.log(max(p["score"], 1.0)) for p in places))
            seen = {key: {"average": statistics.fmean(p[key]["average"] for p in places),
                          "max": max(p[key]["max"] for p in places)}
                    for key in ("pi_errors", "pi_failures") if all(p.get(key) for p in places)}
            out.append({"at": at, "x": tried["x"], "bits": switches.named(burn["switches"]), "disc": n + 0.5,
                        "score": score, "steady": True, **seen})
    return out


def keeps_speed(stripes):
    """Whether asking for another speed part-way changed anything. Near the middle of a disc
    every speed is held back alike, so only the outer half counts."""
    def average(x):
        seen = [s["real_x"] for s in stripes if s["x"] == x and s["at"] > 0.4 and s.get("real_x")]
        return statistics.fmean(seen) if seen else None
    speeds = sorted({s["x"] for s in stripes})
    slow, fast = average(speeds[0]), average(speeds[-1])
    return len(speeds) < 2 or not slow or not fast or fast > 1.08 * slow


def broke_down(tests):
    """The speeds that a burn broke down at."""
    return {test["ways"][test["failed"]]["x"] for test in tests if test.get("failed") is not None}


def _room(test):
    """How many sectors a disc of this kind has."""
    return test.get("room") or test["end"]


def work_out(tests):
    """What these burns of one kind of disc say, or None if that is nothing yet. "best" is how to
    burn it."""
    stripes = flatten(tests)
    across = [s for s in stripes if not s.get("steady")]        # the others are all from the start of the disc
    if len(across) < 2 * len({(s["x"], s["bits"]) for s in across}) or len(across) < 4:
        across, stripes = [], [s for s in stripes if s.get("steady")]
        if len(stripes) < 4:
            return None
    model = Model(stripes)
    speeds, (effects, on) = model.speeds, _switch_effects(model, stripes)
    burned = {(s["x"], s["bits"]) for s in across} or {(x, bits) for x in speeds for bits in (0, on)}
    ways = []
    for x, bits in sorted(burned, key=lambda way: (way[1], -way[0])):
        mine = [s for s in across or stripes if (s["x"], s["bits"]) == (x, bits)]
        seen = [s for s in mine if s.get("pi_errors")]
        ways.append({"x": x, "switches": switches.keys(bits), "name": switches.way_name(x, bits),
                     "score": round(model.average(x, bits)[0], 1),
                     "curve": [round(v, 1) for v in model.curve(x, bits)], "stripes": len(mine),
                     **{key: {"average": round(statistics.fmean(s[key]["average"] for s in seen), 2),
                              "max": max(s[key]["max"] for s in seen)} if seen else None
                        for key in ("pi_errors", "pi_failures")},
                     "real_x": [min(r), max(r)] if (r := [s["real_x"] for s in mine if s.get("real_x")]) else None,
                     "minutes": _minutes(mine, _room(tests[-1]))})
    scores, failed = {x: round(model.average(x, on)[0], 1) for x in speeds}, broke_down(tests)
    fit = [x for x in speeds if x not in failed] or [min(speeds)]
    lowest = min(scores[x] for x in fit)
    best = next(x for x in fit if scores[x] <= SAME * lowest)
    against = {x: model.compare((x, on), (best, on)) for x in speeds if x != best}
    differ = keeps_speed(stripes) or bool(failed) or any(low > 1 for _ratio, low, _high in against.values())
    recipe = _recipe(model, fit, best, tests[-1]) if differ else None
    made = sum(test.get("test") == "burn" for test in tests)
    result = {"ways": ways, "tests": len(tests) - made, "burns": made,
              "best": {"x": best, "switches": switches.keys(on)}, "switches": effects,
              "failed": sorted(failed),
              "against": [{"x": x, "ratio": round(r[0], 3), "sure": r[1] > 1 or r[2] < 1} for x, r in against.items()]}
    if recipe:
        result["best"]["recipe"] = recipe["parts"]
        result["recipe"] = recipe["text"]
    result["best"]["name"] = way_name(result["best"])
    gain = f" With {switches.in_words(on)}, there are {percent(model.compare((best, on), (best, 0))[0])}." if on else ""
    result["verdict"] = _verdict(result, scores, best, against, differ, gain)
    return result


def made_from(found):
    """What it goes by, in words: "2 test burns and 1 other burn"."""
    counts = [(found["tests"], "test burn"), (found.get("burns", 0), "other burn" if found["tests"] else "burn")]
    return listed([f"{n} {what}{'' if n == 1 else 's'}" for n, what in counts if n])


def way_name(best):
    """How to burn a kind of disc, in words: "6x", or "8x, then 6x with switch A on"."""
    speeds = [x for _share, x in best["recipe"]] if best.get("recipe") else [best["x"]]
    bits = switches.named(best["switches"])
    return ", then ".join(f"{x:g}x" for x in speeds) + (f" with {switches.in_words(bits)}" if bits else "")


def _recipe(model, fit, best, test):
    """Which speed to burn each part of the disc at, if that is better than any one speed. The
    parts are [(share of the disc that it starts at, x)]."""
    if len(fit) < 2 or test["disc"].get("profile") not in writer.WITHOUT_GAPS:
        return None
    speeds = model.recipe(fit)
    ratio, _low, high = model.compare((speeds, 0), (best, 0), RECIPE_SURE)
    if ratio > RECIPE_HELPS or high >= 1:
        return None
    parts = [[0.0, speeds[0]]] + [[round((i - 0.5) / (SHOWN - 1), 4), speeds[i]]
                                  for i in range(1, SHOWN) if speeds[i] != speeds[i - 1]]
    ends = [mmc.size_text(share * _room(test)) for share, _x in parts[1:]]
    said = [f"{x:g}x up to {end}" for (_share, x), end in zip(parts, ends)] + [f"{parts[-1][1]:g}x after that"]
    return {"parts": parts, "text": f"{listed(said)} leaves {percent(ratio)} than {best:g}x all along."}


def _minutes(stripes, sectors):
    """How long all of a disc takes at the speed that these were really burned at."""
    paces = [1 / s["real_x"] for s in stripes if s.get("real_x")]
    return round(statistics.fmean(paces) * sectors * 2048 / 1385000 / 60, 1) if paces else None


def _switch_effects(model, stripes):
    """What each switch does to the errors, and which ones to have on, as bits. Those that were always on together
    count as one. If none of them clearly helps, but the most promising ones do together, then it takes all of
    those."""
    always = {}
    for bit in model.extras:
        when = tuple(bool(s["bits"] & bit) for s in stripes)
        always[when] = always.get(when, 0) | bit

    def effect(bits, more=""):
        x = next(s["x"] for s in stripes if s["bits"] & bits)
        ratio, low, high = model.compare((x, bits), (x, 0))
        name, sure = switches.in_words(bits), high < 1 or low > 1
        said = percent(ratio) if sure else f"no clear difference, somewhere between {percent(low)} and {percent(high)}"
        return bits, ratio, high < 1 and ratio < WORTH_IT, {
            "key": switches.keys(bits)[0], "keys": switches.keys(bits), "ratio": round(ratio, 3), "sure": sure,
            "text": f"{name[0].upper()}{name[1:]}: {said}.{more}"}

    def were_on(bits):
        return any(s["bits"] & bits == bits for s in stripes)
    found = [effect(bits) for bits in always.values()]
    helps = sorted((e for e in found if e[2]), key=lambda e: e[1])
    on = sum(e[0] for e in helps)
    if helps and not were_on(on):                   # nobody knows yet what they do together
        on = helps[0][0]
    if not helps:
        useful = sorted((e for e in found if e[1] < PULLS_ITS_WEIGHT), key=lambda e: e[1])
        for n in range(2, len(useful) + 1):
            together = effect(sum(e[0] for e in useful[:n]), " It takes both." if n == 2 else " It takes all of them.")
            if together[2] and were_on(together[0]):
                on = together[0]
                found = [together, *(e for e in found if e not in useful[:n])]
                break
    names = [s.key for s in switches.SWITCHES]
    said = sorted((e[3] for e in found), key=lambda e: (not e["sure"], names.index(e["key"])))
    return said, on


def _verdict(result, scores, best, against, differ, gain=""):
    """The outcome as a title and the reason for it. `gain` is what the switches of the best way do, as a sentence."""
    failed = [x for x in result["failed"] if x != best]
    worse = [x for x in against if against[x][1] > 1 and x not in failed]
    close = [x for x in against if x not in worse and x not in failed]
    name, recipe = f"{best:g}x", result["best"].get("recipe")
    if len(scores) == 1:
        title, reason = f"Only {name} was tried", "To find the best speed, compare more than one."
    elif not differ:
        return {"title": SAME_ANYWAY,
                "reason": f"The drive burned at the same speed whatever it was asked for.{gain}"}
    elif not worse and not failed:
        title = "No clear winner"
        reason = (f"{listed([f'{x:g}x' for x in sorted(scores, reverse=True)])} are too close to call. {name} is "
                  "the one to use until more discs say otherwise.")
    else:
        title = f"Burns best at {name}"
        reason = listed([f"{x:g}x broke down" for x in sorted(failed, reverse=True)] +
                         [f"{x:g}x leaves {percent(against[x][0])}" for x in sorted(worse, reverse=True)]) + "."
        if close:
            reason += f" {listed([f'{x:g}x' for x in sorted(close, reverse=True)])} may be just as good."
    if recipe:
        title = f"Burns best at {', then '.join(f'{x:g}x' for _share, x in recipe)}"
        reason = f"{result['recipe']} Of the single speeds, {name} is best: {reason}" if worse or failed else \
            result["recipe"]
    if result["best"]["switches"]:
        words = switches.in_words(switches.named(result["best"]["switches"]))
        title = f"{title}, with {words}" if worse or recipe else f"Burns best with {words}"
        reason += gain
    if scores[best] > LIMIT:
        reason += (" Even then there are more errors than a player should have to cope with, so other discs may suit "
                   "this drive better.")
    return {"title": title, "reason": reason}


# --------------------------------------------------------------------------
# finding it again

def folder():
    """Where test burns are kept, so that later burns find them: with the app's results."""
    return os.environ.get("BURNISH_RESULTS") or \
        os.path.expanduser("~/Library/Application Support/Burnish/Results")


def model_of(drive_name):
    """The name without the firmware: "ASUS SDRW-08D2S-U" of "ASUS SDRW-08D2S-U BA01"."""
    return drive_name.rsplit(" ", 1)[0]


def kind_of(drive_name, disc):
    """What a test burn is about: the drive, and the kind of disc."""
    return drive_name, mmc.short_name(disc["type"]), disc["manufacturer_code"]


def reports_errors(drive_name, *folders):
    """Whether a saved scan or test burn shows that this drive can count the errors on a DVD."""
    for where, test in itertools.product({folder(), *filter(None, folders)}, ("quality", "tune")):
        for path in reversed(saved(test, where)):
            with contextlib.suppress(OSError, ValueError, LookupError, TypeError):
                with open(path, encoding="utf-8") as f:
                    record = json.load(f)
                if (record["test"], record["drive"], record["disc"]["kind"]) == (test, drive_name, "dvd"):
                    return True
    return False


def saved(test, where):
    """The saved results of a test, oldest first. Their names start with what the program was
    called at the time."""
    paths = glob.glob(os.path.join(glob.escape(where), f"*-{test}-*.json"))
    return sorted(paths, key=lambda path: os.path.basename(path).partition(f"-{test}-")[2].removesuffix(".json"))


def all_tests(where=None):
    """Every saved burn that says something, oldest first, as {what it is about: [records]}. That is
    every test burn, and every other burn that was scanned afterwards or broke down."""
    found = {}
    paths = [path for test in ("tune", "burn") for path in saved(test, where or folder())]
    for path in sorted(paths, key=lambda path: re.sub(r"^.*?-(tune|burn)-", "", os.path.basename(path))):
        try:
            with open(path, encoding="utf-8") as f:
                record = json.load(f)
            if record["test"] in ("tune", "burn") and (flatten([record]) or record.get("failed") is not None):
                found.setdefault(kind_of(record["drive"], record["disc"]), []).append({**record, "file": path})
        except (OSError, ValueError, LookupError, TypeError):
            continue                                        # not one of ours, or damaged
    return found


def warm_up(drive_name, where=None):
    """What there is to say about warming up this drive, or None. A test of just that comes first.
    Otherwise it is what setting up the drive showed."""
    for path in reversed(saved("warmth", where or folder())):
        with contextlib.suppress(OSError, ValueError, LookupError, TypeError):
            with open(path, encoding="utf-8") as f:
                record = json.load(f)
            if (record["test"], record["drive"]) == ("warmth", drive_name):
                return {"helps": bool(record["learned"]["helps"]), "minutes": float(record["minutes"]),
                        "verdict": record["verdict"]}
    for path in reversed(saved("tune", where or folder())):
        with contextlib.suppress(OSError, ValueError, LookupError, TypeError):
            with open(path, encoding="utf-8") as f:
                record = json.load(f)
            if (record["test"], record["drive"]) == ("tune", drive_name) and record.get("cold_start"):
                found = record["cold_start"]
                return {"helps": bool(found["helps"]), "minutes": float(found["minutes"]), "verdict": {
                    "title": "Better once it is warm" if found["helps"] else "No need to warm up",
                    "reason": found["text"]}}
    return None


def known(drive_name, disc, where=None):
    """What there is about this kind of disc in this drive, or None. Without a manufacturer
    code, there is no telling whether it is the same kind."""
    if not disc.get("manufacturer_code"):
        return None
    tests = all_tests(where).get(kind_of(drive_name, disc))
    return work_out(tests) if tests else None
