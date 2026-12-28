# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Which burn a disc comes from, and whether it came out better than another one.

A scan that somebody starts by hand knows nothing about the burn. But there is a record of every burn, and what is on
the disc says which one it was: the same kind of disc, with just as much on it. If that fits several burns, a disc that
can be burned again has the last of them on it. For any other disc it stays open.

Two scans are compared part by part. Many discs are fine up to some place and bad from there on, whatever the drive
does. If both have such a place, what comes before it and what comes after it are judged on their own.
"""

import contextlib
import json
import math
import os
import statistics
import time

from . import burn, learn, mmc, report, scan, switches, writer
from .drive import DriveError
from .info import layer_break
from .picture import ScanPicture

PARTS = scan.Curve.PARTS
CLOSE = 1.15            # two counts that are closer than this are called the same
CLOSER = 1.3            # and this, if the two were read in ways that change the counts by themselves
LEAST = 4               # parts on either side of the place where discs get worse
MOST = 40               # other scans to pick from
STEP = 12               # columns of a graph that share a point in the line of the other scan
SAME = "About the same"


# --------------------------------------------------------------------------
# which burn

def state_of(disc, erased):
    """How a DVD-RW was before a burn, or None for other discs. One that was erased quickly still has its old data on
    it, and cannot be written in steps."""
    if disc["profile"] != writer.DVD_RW:
        return None
    if not disc.get("in_steps"):
        return "quickly erased"
    return "fully erased" if erased else "fully erased or new"


def how(record):
    """How a disc was burned, in a few words: "4x, SmartBurn off and switch B on, quickly erased"."""
    speed = record.get("speed") or {}
    parts = [(start, None, x) for start, x in speed.get("parts") or [[0, speed.get("requested_x")]]]
    said, up = burn.in_words(parts) or "the drive's own speed", speed.get("sped_up")
    if up:                              # it did not keep to that
        said = (f"{said} for the first {mmc.size_text(up['sector'])} and then {up['x']:.0f}x" if up["sector"] else
                f"{up['x']:.0f}x in place of {said}")
    was = record.get("was") or ("quickly erased" if record.get("erased") else None)
    settings = [text.replace("the drive was ", "") for text in record.get("settings") or ()]
    return ", ".join(filter(None, (said, *settings, was)))


def _kind(record):
    return mmc.short_name(record["disc"]["type"]), record["disc"].get("manufacturer_code")


def about(record, path):
    """What matters about a burn when its disc turns up again."""
    after = record.get("after") or ()
    return {"file": os.path.basename(path), "date": record["date"], "how": how(record), "kind": _kind(record),
            "end": record["end"], "scans": [a.get("json") for a in after if isinstance(a, dict)]}


def day(text):
    """A date in a result as people write it: "28 December 2026, 01:03"."""
    with contextlib.suppress(ValueError):
        when = time.strptime(text[:16].replace("T", " "), "%Y-%m-%d %H:%M")
        return f"{when.tm_mday} {time.strftime('%B %Y, %H:%M', when)}"
    return text


def _records(test, where):
    for path in learn.saved(test, where):
        with contextlib.suppress(OSError, ValueError), open(path, encoding="utf-8") as f:
            yield path, json.load(f)


def burns(where):
    """Every disc that was burned and is good for something, oldest first."""
    out = []
    for path, record in _records("burn", where):
        with contextlib.suppress(LookupError, TypeError, AttributeError):
            if not record.get("simulated") and not record.get("stopped"):
                out.append(about(record, path))
    return out


def burn_of(record, path, known):
    """The one of these burns() that the disc of a scan comes from, or None if that is not clear."""
    name = os.path.basename(path or "")
    for made in known:
        if name and name in made["scans"]:
            return made
    fits = [made for made in known if made["kind"] == _kind(record) and made["date"] <= record["date"]
            and abs(made["end"] - record["disc"].get("blocks", record["end"])) < 2 * mmc.ECC]
    if not fits or (len(fits) > 1 and record["disc"].get("profile") in writer.ONCE | {writer.CD_R}):
        return None
    return fits[-1]


def said(made):
    """What a scan keeps about the burn of its disc."""
    return {"file": made["file"], "date": made["date"], "how": made["how"]} if made else None


def teach(folder, made, record, found, paths):
    """Let a burn learn from a scan of its disc that was only made later. Only one like Burnish would have made
    itself counts, because another reading speed changes the counts. Returns whether it did."""
    speed = record["speed"]
    if not made or found.stopped or record.get("score") is None or speed.get("requested_x") != found.kind.speed \
            or not speed.get("accepted") or speed.get("mode") == "CAV":
        return False
    path = os.path.join(folder, made["file"])
    try:
        burned, steps = report.load(path)
        room, asked = burned.get("room"), burned["speed"]
        if burned.get("score") is not None or "switches" not in burned or not room:
            return False
        parts = [(start, None, x) for start, x in asked.get("parts") or [[0, asked["requested_x"]]]]
        learned = learn.of_burn(parts, switches.named(burned["switches"]), steps, found, room, burned["end"])
        if not learned:
            return False
        burned.update(learned, room=room)
        burned.setdefault("after", []).append({"test": "quality", "title": record["grade"]["grade"],
                                               "reason": record["grade"]["reason"],
                                               **{k: os.path.basename(paths[k]) for k in ("json", "html")}})
        report.save_burn(os.path.splitext(path)[0], burned, steps)
    except (DriveError, OSError, LookupError, ValueError, TypeError):
        return False                        # an old or damaged one
    return True


# --------------------------------------------------------------------------
# two scans

def _entry(record, path, known):
    """What a list of scans says about one."""
    made = burn_of(record, path, known)
    return {"file": os.path.abspath(path), "date": record["date"], "day": day(record["date"]),
            "grade": record["grade"]["grade"], "score": record.get("score"),
            "read_x": record["stats"]["speed_x"]["average"], "name": record.get("label"),
            "how": made["how"] if made else None, "burn": made["file"] if made else None}


def others(record, path):
    """The other scans of this kind of disc that are saved in the same place, newest first."""
    where = os.path.dirname(os.path.abspath(path))
    out, known = [], burns(where)
    for other, r in _records("quality", where):
        with contextlib.suppress(LookupError, TypeError, AttributeError):
            if os.path.basename(other) != os.path.basename(path) and _kind(r) == _kind(record) and not r.get("stopped"):
                out.append(_entry(r, other, known))
    return out[::-1][:MOST]


def usual(record, path, found):
    """The one of these others() to compare with if nobody picks one: the last before it, of another burn if there is
    one."""
    made = burn_of(record, path, burns(os.path.dirname(os.path.abspath(path))))
    before = [other for other in found if other["date"] <= record["date"]]
    return next((o for o in before if o["burn"] and (not made or o["burn"] != made["file"])),
                before[0] if before else None)


def _levels(found, end):
    """How many errors of both kinds there are on average in each of so many equal parts of the first `end` sectors."""
    sums = [[0, 0, 0] for _ in range(PARTS)]
    for sector, first, second, _seconds in found.samples:
        if sector < end:
            part = sums[sector * PARTS // end]
            part[0] += 1
            part[1] += first
            part[2] += second
    return [(found.kind.group * first / count, second / count) if count else None for count, first, second in sums]


def _score(kind, level):
    """The error score of one of these parts. 100 is about as much as a player should have to put up with."""
    return 100 * (level[0] / kind.first_limit + level[1])


def _turns(kind, both):
    """The place in this list from which on both discs are a lot worse, or a lot better, or None. `both` has what
    _levels() says about the two, for each part that both scans cover."""
    def heights(which):
        return [math.log(1 + _score(kind, pair[which])) for pair in both]

    def scatter(values):
        mean = statistics.fmean(values)
        return sum((v - mean) ** 2 for v in values)
    mine, other = heights(0), heights(1)
    together = [(a + b) / 2 for a, b in zip(mine, other)]
    if len(together) < 2 * LEAST:
        return None
    at = min(range(LEAST, len(together) - LEAST + 1), key=lambda k: scatter(together[:k]) + scatter(together[k:]))
    steps = [statistics.fmean(line[at:]) - statistics.fmean(line[:at]) for line in (mine, other)]
    clear = scatter(together[:at]) + scatter(together[at:]) < 0.5 * scatter(together)
    if not clear or not (min(steps) > math.log(2) or max(steps) < -math.log(2)):
        return None
    before = statistics.fmean(together[:at])            # that is half-way up. Go back to where it begins
    while at > LEAST and min(steps) > 0 and together[at - 1] > before + 0.2 * statistics.fmean(steps):
        at -= 1
    return at


def _in_words(ratio, name, close):
    if 1 / close < ratio < close:
        return f"about as many {name}"
    if ratio >= 1.95:
        return f"{ratio:.1f} times as many {name}"
    return f"{100 * (ratio - 1):.0f}% more {name}" if ratio > 1 else f"{100 * (1 - ratio):.0f}% fewer {name}"


def _read_apart(mine, other):
    """What makes two scans count differently by itself, or None."""
    if mine["drive"] != other["drive"]:
        return ("The two were scanned in different drives, and those do not count alike, so only big differences mean "
                "something.")
    here, there = (r["stats"]["speed_x"]["average"] for r in (mine, other))
    if min(here, there) > 0 and max(here, there) / min(here, there) > 1.15:
        return (f"This one was read at {here:.1f}x on average, and the other one at {there:.1f}x. That alone changes "
                "the counts, so only big differences mean something. Scan both at the same speed to be sure.")
    return None


def compare(mine, other):
    """Whether the first of two scans has fewer errors than the second. Each is (record, scan). Returns None if they
    have too little in common."""
    (record, found), (record_2, found_2) = mine, other
    kind = found.kind
    if found_2.kind.key != kind.key:
        raise DriveError("these scans are of different kinds of disc, so their counts cannot be compared")
    end = min(record["end"], record_2["end"])
    pairs = list(zip(_levels(found, end), _levels(found_2, end)))
    where = [n for n, pair in enumerate(pairs) if None not in pair]
    both = [pairs[n] for n in where]
    if len(both) < LEAST:
        return None
    note = _read_apart(record, record_2)
    close = CLOSER if note else CLOSE
    turn = _turns(kind, both)
    pieces = [both[:turn], both[turn:]] if turn else [both]
    size = f"{where[turn] * end / PARTS * mmc.SECTOR / 1e9:.1f} GB" if turn else None
    rows, fewer, more = [], False, False
    for which, name, least in ((0, kind.first, kind.first_limit / 50), (1, kind.second, 0.02)):
        ratios = [(statistics.fmean(a[which] for a, _b in piece) + least)
                  / (statistics.fmean(b[which] for _a, b in piece) + least) for piece in pieces]
        if max(ratios) < CLOSE * min(ratios):           # the same all over the disc
            ratios = [(statistics.fmean(a[which] for a, _b in both) + least)
                      / (statistics.fmean(b[which] for _a, b in both) + least)]
        fewer, more = fewer or min(ratios) <= 1 / close, more or max(ratios) >= close
        texts = [_in_words(ratio, name, close) for ratio in ratios]
        text = texts[0] if len(set(texts)) == 1 else f"{texts[0]} up to {size}, and {texts[1]} after that"
        rows.append({"name": name, "text": text[0].upper() + text[1:] + ".", "ratios": [round(r, 3) for r in ratios]})
    title = ("Better in one way, worse in another" if fewer and more else "Better" if fewer else "Worse" if more else
             SAME)
    scores = [[statistics.fmean(_score(kind, pair[which]) for pair in piece) for piece in pieces] for which in (0, 1)]
    are_bad = turn and all(before < after and after > learn.LIMIT for before, after in scores)
    limit = (f"Both discs go bad at about {size}. That is more likely the disc than the burn, so it is better to put "
             "less than that on this kind." if are_bad else None)
    return {"title": title, "rows": rows, "note": note, "limit": limit,
            "until": round(where[turn] * end / PARTS) if turn else None}


def in_words(found):
    """The outcome of compare() in one line, for a log."""
    rows = [row["text"] for row in found["rows"]] if found["title"] != SAME else []
    return " ".join(filter(None, (found["title"] + ".", *rows, found["limit"], found["note"])))


def _line(columns):
    """The columns of a graph as fewer points, [[column, value], ...], so that a line through them can be read."""
    parts = {}
    for column, value in columns.items():
        parts.setdefault(column // STEP, []).append(value)
    return [[part * STEP + STEP // 2, round(statistics.fmean(values), 2)] for part, values in sorted(parts.items())]


def beside(record, found, path, other=None):
    """Everything about a scan next to another one: which ones there are, how they compare, and a line for each graph.
    `other` is the file of the one that somebody picked. None if there is nothing to compare it with."""
    known = others(record, path)
    picked = usual(record, path, known) if not other else None
    if not other and not picked:
        return None
    record_2, found_2 = report.load(other or picked["file"])
    if other:
        if record_2["test"] != "quality":
            raise DriveError(f"{other} is not a quality scan")
        picked = _entry(record_2, other, burns(os.path.dirname(os.path.abspath(other))))
    result = compare((record, found), (record_2, found_2))
    if not result:
        return None
    picture = ScanPicture(found.kind, record["end"], layer_break(record_2["disc"]), bool(found_2.places))
    picture.add([s for s in found_2.samples if s[0] < record["end"]], found_2.unreadable)
    return {"file": os.path.abspath(path), "others": known, "with": picked, **result,
            "first": _line(picture.first), "second": _line(picture.second)}
