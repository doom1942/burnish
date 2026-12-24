# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Judging results, and saving and loading them. pages.py draws them."""

import contextlib
import copy
import csv
import json
import os
import time

from . import VERSION, bench, mmc, pages, switches
from .drive import DriveError
from .scan import KINDS, Scan, grade_of, jitter_stats, statistics_of, trouble_spots

# --------------------------------------------------------------------------
# judging

def judge(record, scan, speed=None):
    """Work out the figures and the grade of a quality scan from its readings."""
    kind, stats = scan.kind, statistics_of(scan)
    grade = grade_of(kind, stats)
    covered, blocks = scan.samples[-1][0] + kind.step, record["disc"].get("blocks") or record["end"]
    if scan.places:
        record["sampled"] = {"places": scan.places, "share_pct": stats["coverage_pct"]}
        grade["covers"] = (f"{scan.places} places, which is {stats['coverage_pct']:g}% of the disc, so a small bad "
                           "spot can be missed")
        if scan.stopped:
            grade["covers"] = f"only a few places on the first {mmc.size_text(covered)} of {mmc.size_text(blocks)}"
    elif covered < blocks * 0.99:
        grade["covers"] = f"only the first {mmc.size_text(covered)} of {mmc.size_text(blocks)}"
    record.update(stats=stats, grade=grade)
    if speed:
        record["speed"] = speed
    if scan.jitter:
        record["jitter"] = jitter_stats(scan.jitter)


def correct(path, record, scan):
    """Bring the figures of a saved scan up to date with how they are worked out now. Before
    version 0.6.0, some drives were taken to skip less of a disc than they do, which made
    the PI errors too low. The readings themselves were right. Returns whether anything
    changed."""
    if len(scan.samples) < 2:
        return False
    fresh = copy.deepcopy(record)
    judge(fresh, scan)
    old, new = record["stats"], fresh["stats"]
    if (old["first"], old["second"]) == (new["first"], new["second"]) and \
            all(record["grade"].get(k) == fresh["grade"][k] for k in ("grade", "reason")):
        return False
    # The times in the file are rounded, so the speeds stay as they were
    record["stats"] = {**new, **{k: old[k] for k in ("speed_x", "elapsed_s") if k in old}}
    record.update(grade=fresh["grade"], corrected_by=VERSION)
    with contextlib.suppress(OSError):          # on a disk that cannot be written it is only shown
        save_scan(_base(path), record, scan)
    return True


# --------------------------------------------------------------------------
# files

def base_name(folder, test, when=None):
    os.makedirs(folder, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S", when or time.localtime())
    base = os.path.join(folder, f"burnish-{test}-{stamp}")
    path, n = base, 2
    while os.path.exists(path + ".json"):
        path, n = f"{base}-{n}", n + 1
    return path


def _write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def save_scan(base, record, scan):
    """Write a quality scan as .csv, .json and .html. Returns the paths."""
    first, second = scan.kind.columns
    paths = {"csv": base + ".csv", "json": base + ".json", "html": base + ".html"}
    _write_csv(paths["csv"], ["sector", first, second, "seconds"],
               ((a, b, c, f"{t:.4f}") for a, b, c, t in scan.samples))
    spots = trouble_spots(scan)
    if spots:
        paths["spots"] = base + "-spots.csv"
        _write_csv(paths["spots"], ["sector", first, second, "problem"],
                   ((s["sector"], "" if s["first"] is None else s["first"],
                     "" if s["second"] is None else s["second"], s["problem"]) for s in spots))
    if scan.jitter:
        paths["jitter"] = base + "-jitter.csv"
        _write_csv(paths["jitter"], ["sector", "jitter_percent", "beta_percent", "reported_by_drive"],
                   ((a, f"{j:.3f}", f"{b:.2f}", raw) for a, j, b, raw in scan.jitter))
        record["jitter_csv"] = os.path.basename(paths["jitter"])
    record.update(csv=os.path.basename(paths["csv"]), unreadable=scan.unreadable,
                  stopped=scan.stopped)
    return _write_both(paths, record, pages.quality_page(record, scan))


def save_benchmark(base, record, steps=None, seeks=None):
    """Write a timed test as .csv, .json and .html. Returns the paths."""
    paths = {"json": base + ".json", "html": base + ".html"}
    if steps:
        paths["csv"] = base + ".csv"
        _write_csv(paths["csv"], ["sector", "sectors", "seconds", "state"],
                   ((a, n, f"{t:.5f}", state) for a, n, t, state in steps))
        record["csv"] = os.path.basename(paths["csv"])
    if seeks:
        paths["seeks"] = base + "-seeks.csv"
        _write_csv(paths["seeks"], ["category", "from", "to", "milliseconds"],
                   ((name, a, b, f"{ms:.2f}") for name, rows in seeks.items() for a, b, ms in rows))
        record["seeks_csv"] = os.path.basename(paths["seeks"])
    return _write_both(paths, record, pages.benchmark_page(record, steps or [], seeks or {}))


def save_burn(base, record, steps):
    """Write how a burn went as .csv, .json and .html. Returns the paths."""
    paths = {"json": base + ".json", "html": base + ".html"}
    if steps:
        paths["csv"] = base + ".csv"
        _write_csv(paths["csv"], ["sector", "sectors", "seconds", "drive_buffer_percent"],
                   ((a, n, f"{t:.5f}", "" if level is None else level) for a, n, t, level in steps))
        record["csv"] = os.path.basename(paths["csv"])
    return _write_both(paths, record, pages.burn_page(record, steps))


def save_blank(base, record, samples):
    """Write the check of a blank disc as .csv, .json and .html. Returns the paths."""
    paths = {"csv": base + ".csv", "json": base + ".json", "html": base + ".html"}
    _write_csv(paths["csv"], ["sector", "tracking_error", "focus_error", "seconds"],
               ((a, f"{t:g}", f"{f:g}", f"{s:.3f}") for a, t, f, s in samples))
    record["csv"] = os.path.basename(paths["csv"])
    return _write_both(paths, record, pages.blank_page(record, samples))


def _write_both(paths, record, page):
    with open(paths["json"], "w", encoding="utf-8") as f:
        json.dump(record, f, indent=2)
    with open(paths["html"], "w", encoding="utf-8") as f:
        f.write(switches.translate(page, record.get("names")))
    return paths


def save_check(base, record):
    """Write a drive check as .json and .html. Returns the paths."""
    return _write_both({"json": base + ".json", "html": base + ".html"}, record, pages.check_page(record))


def save_tune(base, record):
    """Write a test burn as .json and .html. Returns the paths."""
    return _write_both({"json": base + ".json", "html": base + ".html"}, record, pages.tune_page(record))


def save_warmth(base, record):
    """Write a test of warming up as .json and .html. Returns the paths."""
    return _write_both({"json": base + ".json", "html": base + ".html"}, record, pages.warmth_page(record))


def save_signs(base, record):
    """Write what trying the burn switches showed, as .json and .html. Returns the paths."""
    return _write_both({"json": base + ".json", "html": base + ".html"}, record, pages.signs_page(record))


def _load_old(path):
    """A CSV file from version 0.1, which only timed reads of /dev/rdisk."""
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    starts = [round(float(r["offset_mb"]) * 512) for r in rows]
    size = starts[1] - starts[0] if len(starts) > 1 else 512
    result = bench.Transfer()
    result.steps = [[at, size, float(r["seconds"]), "good" if r["status"] == "ok" else "bad"]
                    for at, r in zip(starts, rows)]
    result.bad = [s[0] for s in result.steps if s[3] == "bad"]
    bench.mark_slow(result)
    stats = bench.transfer_stats(result, KINDS["dvd"].sectors_1x)
    when = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(os.path.getmtime(path)))
    return {"format": 2, "test": "surface", "version": "0.1", "date": when, "drive": "not recorded",
            "disc": {"type": "not recorded", "kind": "dvd"}, "end": starts[-1] + size, "reader": "/dev/rdisk",
            "transfer": stats, "summary": bench.transfer_summary(stats)}, (result.steps, {})


def _base(path):
    """What the names of all files of a result start with."""
    for ending in ("-spots.csv", "-seeks.csv", "-jitter.csv", ".json", ".csv", ".html"):
        if path.endswith(ending):
            return path[:-len(ending)]
    return path


def load(path):
    """Open a saved result from any of its files. Returns (record, data), where
    data is a Scan for a quality scan, (steps, seeks) for a timed test, the steps
    of a burn, the readings of a blank disc, and None for those that have no readings."""
    base = _base(path)
    folder = os.path.dirname(base)
    try:
        if path.endswith(".csv"):
            with open(path, encoding="utf-8") as f:
                if f.readline().strip() == "offset_mb,seconds,mbps,status":
                    return _load_old(path)
        with open(base + ".json", encoding="utf-8") as f:
            record = json.load(f)
        after = record.get("after")
        if isinstance(after, dict):                     # version 0.7.0 could only do one thing after a burn
            title, _, reason = after["summary"].partition(". ")
            record["after"] = [{**after, "title": title, "reason": reason}]
        if record["test"] in ("check", "tune", "warmth", "settings"):
            return record, None
        rows = []
        if record.get("csv"):
            with open(os.path.join(folder, record["csv"]), newline="", encoding="utf-8") as f:
                rows = list(csv.reader(f))[1:]
        if record["test"] == "quality":
            scan = Scan.load(KINDS[record["disc"]["kind"]],
                             ((int(a), int(b), int(c), float(t)) for a, b, c, t in rows),
                             record.get("unreadable", ()), record.get("stopped"),
                             record.get("sampled", {}).get("places", 0))
            if record.get("jitter_csv"):
                with open(os.path.join(folder, record["jitter_csv"]), newline="", encoding="utf-8") as f:
                    scan.jitter = [(int(a), float(j), float(b), int(raw)) for a, j, b, raw in list(csv.reader(f))[1:]]
            return record, scan
        if record["test"] == "burn":
            return record, [[int(a), int(n), float(t), float(level) if level else None] for a, n, t, level in rows]
        if record["test"] == "blank":
            return record, [(int(a), float(t), float(f), float(s)) for a, t, f, s in rows]
        steps = [[int(a), int(n), float(t), state] for a, n, t, state in rows]
        seeks = {}
        if record.get("seeks_csv"):
            with open(os.path.join(folder, record["seeks_csv"]), newline="", encoding="utf-8") as f:
                for name, a, b, ms in list(csv.reader(f))[1:]:
                    seeks.setdefault(name, []).append((int(a), int(b), float(ms)))
        return record, (steps, seeks)
    except (OSError, LookupError, ValueError, TypeError) as e:
        raise DriveError(f"{path} is not a saved Burnish result ({e})") from e
