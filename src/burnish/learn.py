# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""What test burns say about the best way to burn a kind of disc.

How many errors a stripe has depends at least as much on where it is on the disc as on how
it was burned, and no two are in the same place. So they are never simply averaged. All of
them together are taken to be

    the disc       a smooth curve from the middle to the edge, another one for each test burn
  x the speed      a factor for each, which can be another one at the edge than in the middle
  x the switches   a factor for each

which is solved by least squares, with odd stripes counting for less. What comes with it is
how sure each factor is. A difference only counts if there is less than a 5% chance that
any of the ones in the same test is not really there.

If one speed is best near the middle of a disc and another one further out, the answer is a
recipe: which speed to burn each part at. Only a disc that can pause can follow one.
"""

import contextlib
import glob
import json
import math
import os
import statistics

from . import mmc, switches, writer

PLACES = 8                      # points of the curve across the disc
TURNS = 3                       # points of what a speed does to it
SHOWN = 25                      # points of a curve in a chart
SAME = 1.03                     # a faster speed with this much more errors is as good
WORTH_IT = 0.9                  # a switch has to leave less than this share of the errors
LIMIT = 100                     # the score of a disc that players can still be expected to cope with
CHANGES = 3                     # of speed in a recipe, at most
SHORTEST = 3                    # points of the curve that each part of it takes up, at least
CHANGE_COSTS = 0.15             # of the errors at one point. A change has to be worth more than that
RECIPE_HELPS = 0.95             # and the whole recipe has to leave less than this share of the errors
RECIPE_SURE = 0.65              # of the certainty that a speed needs. On made-up discs where one speed is as
                                # good as another everywhere, that gives a recipe less than 5% of the time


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


class Model:
    """The stripes of some test burns, taken apart. A stripe is a dictionary with "at", "x",
    "bits", "disc" and "score"."""

    def __init__(self, stripes):
        self.speeds = sorted({s["x"] for s in stripes}, reverse=True)
        self.extras = sorted({s["bits"] for s in stripes} - {0})
        self.discs = sorted({s["disc"] for s in stripes})
        self.size = PLACES * len(self.discs) + TURNS * len(self.speeds) + len(self.extras)
        rows = [self.row(s["at"], s["x"], s["bits"], s["disc"]) for s in stripes]
        values = [math.log(max(s["score"], 1.0)) for s in stripes]
        weights, rules = [1.0] * len(rows), self._rules()
        for _again in range(4):
            matrix = [row[:] for row in rules]
            right = [0.0] * self.size
            for row, value, weight in zip(rows, values, weights):
                for i, a in enumerate(row):
                    if a:
                        right[i] += weight * a * value
                        for j, b in enumerate(row):
                            matrix[i][j] += weight * a * b
            self.inverse = _inverse(matrix)
            self.answer = [_dot(row, right) for row in self.inverse]
            misses = [value - _dot(row, self.answer) for row, value in zip(rows, values)]
            usual = max(0.02, 1.5 * statistics.median(map(abs, misses)))
            weights = [min(1.0, 2.0 * usual / max(abs(m), 1e-9)) for m in misses]
        used = sum(w * _dot(row, [_dot(line, row) for line in self.inverse]) for row, w in zip(rows, weights))
        spare = max(1.0, len(rows) - used)
        self.spread = max(0.03, math.sqrt(sum(w * m * m for m, w in zip(misses, weights)) / spare))
        pairs = len(self.speeds) * (len(self.speeds) - 1) // 2
        self.factor = sure_factor(max(1, pairs + len(self.extras)), spare)

    def _rules(self):
        """What to assume as long as the results do not say otherwise: that nothing makes a
        difference, and that curves do not zigzag."""
        m = [[0.0] * self.size for _ in range(self.size)]

        def rule(strength, *parts):
            for i, a in parts:
                for j, b in parts:
                    m[i][j] += strength * a * b
        for at in range(0, PLACES * len(self.discs), PLACES):
            for k in range(at + 1, at + PLACES - 1):
                rule(0.3, (k - 1, 1), (k, -2), (k + 1, 1))
            for k in range(at, at + PLACES - 1):
                rule(0.01, (k, 1), (k + 1, -1))
        for at in range(PLACES * len(self.discs), self.size - len(self.extras), TURNS):
            rule(0.3, (at, 1), (at + 1, -2), (at + 2, 1))
        for k in range(PLACES * len(self.discs), self.size):
            rule(0.02, (k, 1))
        return m

    def row(self, at, x, bits=0, disc=None):
        """What goes into the errors in one place. Without a disc, it is the usual one."""
        share = [1 / len(self.discs) if disc is None else float(disc == d) for d in self.discs]
        return [*(v * s for s in share for v in _between(at, PLACES)),
                *(v if s == x else 0.0 for s in self.speeds for v in _between(at, TURNS)),
                *(float(bits == e) for e in self.extras)]

    def curve(self, x, bits=0, points=SHOWN):
        """The score to expect from the middle of the disc to the edge."""
        return [math.exp(_dot(self.row(i / (points - 1), x, bits), self.answer)) for i in range(points)]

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
        to be in between. A way is (x, bits)."""
        (one, slope), (other, slope_2) = self.average(*a), self.average(*b)
        apart = [x - y for x, y in zip(slope, slope_2)]
        error = self.spread * math.sqrt(max(0.0, _dot(apart, [_dot(row, apart) for row in self.inverse])))
        ratio = math.log(one / other)
        return tuple(math.exp(ratio + side * self.factor * surer * error) for side in (0, -1, 1))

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
# what it means

def percent(ratio):
    """1.5 as "50% more errors", 0.8 as "20% fewer errors" and 2.5 as "2.5 times the errors"."""
    if ratio >= 1.95:
        return f"{ratio:.1f} times the errors"
    return f"{100 * (ratio - 1):.0f}% more errors" if ratio >= 1 else f"{100 * (1 - ratio):.0f}% fewer errors"


def _listed(items):
    return " and ".join(filter(None, (", ".join(items[:-1]), items[-1])))


def flatten(tests):
    """The stripes of these test burns in one list, as the model wants them."""
    out = []
    for n, test in enumerate(tests):
        for s in test["stripes"]:
            if s.get("score") is not None:
                way = test["ways"][s["way"]]
                out.append({**s, "x": way["x"], "bits": switches.named(way["switches"]), "disc": n})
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


def work_out(tests):
    """What these test burns of one kind of disc say, or None if that is nothing yet. "best"
    is how to burn it."""
    stripes = flatten(tests)
    speeds = sorted({s["x"] for s in stripes}, reverse=True)
    if len(stripes) < 2 * len({(s["x"], s["bits"]) for s in stripes}) or len(stripes) < 4:
        return None
    model = Model(stripes)
    ways = []
    for x, bits in sorted({(s["x"], s["bits"]) for s in stripes}, key=lambda way: (way[1], -way[0])):
        mine = [s for s in stripes if (s["x"], s["bits"]) == (x, bits)]
        seen = [s for s in mine if s.get("pi_errors")]
        ways.append({"x": x, "switches": switches.keys(bits), "name": switches.way_name(x, bits),
                     "score": round(model.average(x, bits)[0], 1),
                     "curve": [round(v, 1) for v in model.curve(x, bits)], "stripes": len(mine),
                     **{key: {"average": round(statistics.fmean(s[key]["average"] for s in seen), 2),
                              "max": max(s[key]["max"] for s in seen)} if seen else None
                        for key in ("pi_errors", "pi_failures")},
                     "real_x": [min(r), max(r)] if (r := [s["real_x"] for s in mine if s.get("real_x")]) else None,
                     "minutes": _minutes(mine, tests[-1]["end"])})
    plain = {w["x"]: w for w in ways if not w["switches"]}
    failed = {test["ways"][test["failed"]]["x"] for test in tests if test.get("failed") is not None}
    fit = [x for x in speeds if x in plain and x not in failed] or [min(plain)]
    lowest = min(plain[x]["score"] for x in fit)
    best = next(x for x in fit if plain[x]["score"] <= SAME * lowest)
    against = {x: model.compare((x, 0), (best, 0)) for x in plain if x != best}
    effects = _switch_effects(model, stripes)
    helps = [e for e in effects if e["high"] < WORTH_IT]
    differ = keeps_speed(stripes) or bool(failed) or any(low > 1 for _ratio, low, _high in against.values())
    recipe = _recipe(model, fit, best, tests[-1]) if differ else None
    result = {"ways": ways, "tests": len(tests), "best": {"x": best, "switches": []},
              "switches": [{k: e[k] for k in ("key", "text")} for e in effects],
              "failed": sorted(failed),
              "against": [{"x": x, "ratio": round(r[0], 3), "sure": r[1] > 1 or r[2] < 1} for x, r in against.items()]}
    if helps:
        result["best"]["switches"] = [min(helps, key=lambda e: e["ratio"])["key"]]
    if recipe:
        result["best"]["recipe"] = recipe["parts"]
        result["recipe"] = recipe["text"]
    result["best"]["name"] = way_name(result["best"])
    result["verdict"] = _verdict(result, plain, best, against, differ)
    return result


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
    ends = [mmc.size_text(share * test["end"]) for share, _x in parts[1:]]
    said = [f"{x:g}x up to {end}" for (_share, x), end in zip(parts, ends)] + [f"{parts[-1][1]:g}x after that"]
    return {"parts": parts, "text": f"{_listed(said)} leaves {percent(ratio)} than {best:g}x all along."}


def _minutes(stripes, sectors):
    """How long all of a disc takes at the speed that these were really burned at."""
    paces = [1 / s["real_x"] for s in stripes if s.get("real_x")]
    return round(statistics.fmean(paces) * sectors * 2048 / 1385000 / 60, 1) if paces else None


def _switch_effects(model, stripes):
    out = []
    for bits in model.extras:
        x = next(s["x"] for s in stripes if s["bits"] == bits)
        ratio, low, high = model.compare((x, bits), (x, 0))
        name = switches.in_words(bits)
        text = (percent(ratio) if high < 1 or low > 1 else
                f"no clear difference, somewhere between {percent(low)} and {percent(high)}")
        out.append({"key": switches.keys(bits)[0], "ratio": ratio, "high": high,
                    "text": f"{name[0].upper()}{name[1:]}: {text}."})
    return out


def _verdict(result, plain, best, against, differ):
    """The outcome as a title and the reason for it."""
    failed = [x for x in result["failed"] if x != best]
    worse = [x for x in against if against[x][1] > 1 and x not in failed]
    close = [x for x in against if x not in worse and x not in failed]
    name, recipe = f"{best:g}x", result["best"].get("recipe")
    if len(plain) == 1:
        title, reason = f"Only {name} was tried", "To find the best speed, compare more than one."
    elif not differ:
        return {"title": "Nothing to compare",
                "reason": "The drive burned at the same speed whatever it was asked for."}
    elif not worse and not failed:
        title = "No clear winner"
        reason = (f"{_listed([f'{x:g}x' for x in sorted(plain, reverse=True)])} are too close to call. {name} is "
                  "the one to use until another test burn says more.")
    else:
        title = f"Burns best at {name}"
        reason = _listed([f"{x:g}x broke down" for x in sorted(failed, reverse=True)] +
                         [f"{x:g}x leaves {percent(against[x][0])}" for x in sorted(worse, reverse=True)]) + "."
        if close:
            reason += f" {_listed([f'{x:g}x' for x in sorted(close, reverse=True)])} may be just as good."
    if recipe:
        title = f"Burns best at {', then '.join(f'{x:g}x' for _share, x in recipe)}"
        reason = f"{result['recipe']} Of the single speeds, {name} is best: {reason}" if worse or failed else \
            result["recipe"]
    if result["best"]["switches"]:
        words = switches.in_words(switches.named(result["best"]["switches"]))
        title = f"{title}, with {words}" if worse or recipe else f"Burns best with {words}"
    score = plain[best]["score"]
    if score > LIMIT:
        reason += (" Even then there are more errors than a player should have to cope with, so other discs may suit "
                   "this drive better.")
    return {"title": title, "reason": reason}


# --------------------------------------------------------------------------
# finding it again

def folder():
    """Where test burns are kept, so that later burns find them: with the app's results."""
    return os.environ.get("BURNISH_RESULTS") or \
        os.path.expanduser("~/Library/Application Support/Burnish/Results")


def kind_of(drive_name, disc):
    """What a test burn is about: the drive, and the kind of disc."""
    return drive_name, mmc.short_name(disc["type"]), disc["manufacturer_code"]


def reports_errors(drive_name, *folders):
    """Whether a saved scan shows that this drive can count the errors on a DVD."""
    for where in {folder(), *filter(None, folders)}:
        for path in reversed(_saved("quality", where)):
            with contextlib.suppress(OSError, ValueError, LookupError, TypeError):
                with open(path, encoding="utf-8") as f:
                    record = json.load(f)
                if (record["test"], record["drive"], record["disc"]["kind"]) == ("quality", drive_name, "dvd"):
                    return True
    return False


def _saved(test, where):
    """The saved results of a test, oldest first. Their names start with what the program was
    called at the time."""
    paths = glob.glob(os.path.join(glob.escape(where), f"*-{test}-*.json"))
    return sorted(paths, key=lambda path: os.path.basename(path).partition(f"-{test}-")[2])


def all_tests(where=None):
    """Every saved test burn, oldest first, as {what it is about: [records]}."""
    found = {}
    for path in _saved("tune", where or folder()):
        try:
            with open(path, encoding="utf-8") as f:
                record = json.load(f)
            if record["test"] == "tune" and flatten([record]):
                found.setdefault(kind_of(record["drive"], record["disc"]), []).append(record)
        except (OSError, ValueError, LookupError, TypeError):
            continue                                        # not one of ours, or damaged
    return found


def warm_up(drive_name, where=None):
    """What the last test of warming up said about this drive, or None."""
    for path in reversed(_saved("warmth", where or folder())):
        with contextlib.suppress(OSError, ValueError, LookupError, TypeError):
            with open(path, encoding="utf-8") as f:
                record = json.load(f)
            if (record["test"], record["drive"]) == ("warmth", drive_name):
                return {"helps": bool(record["learned"]["helps"]), "minutes": float(record["minutes"]),
                        "verdict": record["verdict"]}
    return None


def known(drive_name, disc, where=None):
    """What there is about this kind of disc in this drive, or None. Without a manufacturer
    code, there is no telling whether it is the same kind."""
    if not disc.get("manufacturer_code"):
        return None
    tests = all_tests(where).get(kind_of(drive_name, disc))
    return work_out(tests) if tests else None
