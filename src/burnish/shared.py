# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""What people have found out about drives and discs, for everyone.

There is a database on GitHub, in the branch "database" of this project. Sharing a result
opens a form there that is already filled in, so people see what they send, and nothing is
sent until they do it. A workflow then checks the result, adds it and works out what all of
them say together. Burnish fetches that, and goes by it where someone has not made a test
burn of their own.

What is shared is what link_for() puts in: the drive, the kind of disc and what came out. It
leaves out what was burned, the name of the disc and anything that would tell two drives of
the same kind apart.
"""

import contextlib
import json
import math
import os
import re
import statistics
import subprocess
import time
import urllib.parse

from . import VERSION, learn, mmc, report, switches, warmth, writer
from .drive import DriveError

FORMAT = 1
HOME = "https://github.com/doom1942/pitglyph"
PAGE = HOME + "/tree/database"
ADDRESS = HOME + "/raw/database/burnish.json"
LONGEST = 7500              # characters in a link. GitHub takes about 8,000
EVERY = 20 * 3600           # seconds between two looks for something new
MOST = 5_000_000            # bytes. The database would have to be split up long before that
SMALLEST = 10_000           # sectors of a burn that says something about a disc
FASTEST = 40                # x. No DVD writer is faster
DISCS = {"CD-R", "CD-RW", "DVD-R", "DVD-RW", "DVD-R DL", "DVD+R", "DVD+RW", "DVD+R DL"}
PROFILES = {mmc.short_name(name): number for number, name in reversed(mmc.PROFILES.items())}
CHECKS = ("Direct connection", "Disc details", "Error counts", "Jitter", "Read speed", "Speed control", "Seek time",
          "Cache", "Spin-up")


# --------------------------------------------------------------------------
# what is shared

def _score(stats):
    """The error score of a saved scan. scan.score_of() works it out from the readings."""
    if stats["unreadable"]:
        return None
    return round(100 * (stats["first"]["average"] / stats["first"]["limit"] + stats["second"]["average"]), 1)


def _in_parts(record):
    """Whether a burn had parts at different speeds and was scanned. It then says as much as a test burn,
    so it is shared as one."""
    return record["test"] == "burn" and len({s["way"] for s in record.get("stripes") or ()}) > 1


def _of_test_burn(record):
    return {"sectors": record.get("room") or record["end"], "failed": record.get("failed"),
            "ways": [[w["x"], ",".join(w["switches"])] for w in record["ways"]],
            # which way, where on the disc in thousandths, the error score and the real speed in tenths of an x
            "stripes": [[s["way"], round(1000 * s["at"]), round(s["score"]), round(10 * (s.get("real_x") or 0))]
                        for s in record["stripes"]]}


def _of_burn(record, folder):
    """A burn is only worth sharing together with the scan that came after it."""
    after = next((a for a in record.get("after") or () if a["test"] == "quality" and a.get("json")), None)
    if record["simulated"] or record["stopped"] or not after:
        raise DriveError("only a burn that was scanned afterwards says anything to others")
    scanned, _data = report.load(os.path.join(folder, os.path.basename(after["json"])))
    stats, score = scanned["stats"], _score(scanned["stats"])
    if score is None or record["disc"]["kind"] != "dvd":
        raise DriveError("only a DVD that could be read everywhere can be shared")
    said = record.get("settings") or []
    return {"sectors": record["end"], "x": record["speed"]["requested_x"], "real_x": record["burn"]["average"]["x"],
            "recipe": len(record["speed"].get("parts", ())) > 1,
            "switches": ",".join(s.key for s in switches.SWITCHES if any(s.phrase in text for text in said)),
            "warm_up": (record.get("warm_up") or {}).get("minutes", 0), "careful": bool(record.get("careful")),
            "quick": bool(scanned.get("sampled")), "score": score, "grade": scanned["grade"]["grade"],
            "pi_errors": [stats["first"]["average"], stats["first"]["max"]],
            "pi_failures": [stats["second"]["average"], stats["second"]["max"]]}


def _of_check(record):
    counts = (record["found"].get("error_counts") or {}).get("driver")
    return {"connection": record["connection"], "mac": record["computer"], "counts": counts,
            "works": {name: works for name, works, _detail in record["rows"] if name in CHECKS}}


def _of_warmth(record):
    return {"x": record["x"], "rest": record["rest"], "minutes": record["minutes"],
            "burns": [[b["after"], *(round(p["score"]) for p in b["places"])] for b in record["burns"]]}


KINDS = {"tune": ("test burn", _of_test_burn), "burn": ("burn", _of_burn), "check": ("drive check", _of_check),
         "warmth": ("warm-up test", _of_warmth)}


def contents(path):
    """What would be shared of a saved result. Returns (data for a program, text for people)."""
    record, _data = report.load(path)
    if record["test"] not in KINDS:
        raise DriveError("only test burns, warm-up tests, burns and drive checks can be shared")
    parts = _in_parts(record)
    name, pick = ("burn in parts", _of_test_burn) if parts else KINDS[record["test"]]
    disc = record.get("disc") or {}
    data = {"burnish": VERSION, "test": "tune" if parts else record["test"], "date": record["date"][:10],
            "drive": record["drive"]}
    if disc.get("type"):
        data.update(disc=mmc.short_name(disc["type"]), code=disc.get("manufacturer_code"))
    try:
        data.update(pick(record, os.path.dirname(path)) if data["test"] == "burn" else pick(record))
    except (LookupError, TypeError) as e:
        raise DriveError("this result comes from an older version, and something is missing in it") from e
    problem = problem_with(data)
    if problem:
        raise DriveError(f"this result cannot be shared: {problem}")
    if data["test"] in ("tune", "warmth"):
        verdict = record.get("verdict") or learn.work_out([record])["verdict"]
        said = f"{verdict['title']}. {verdict['reason']}"
    else:
        said = record["summary"] if record["test"] == "check" else \
            f"Error score {data['score']:g}, {data['grade'].lower()}"
    text = [name[0].upper() + name[1:], f"Drive: {data['drive']}",
            *([f"Disc: {data['disc']} {data['code'] or 'without a code'}"] if "disc" in data else []), said]
    return data, "\n".join(text)


def link_for(path):
    """A link to the form on GitHub with this result filled in, and what is in it."""
    data, text = contents(path)
    name = KINDS[data["test"]][0]
    title = f"Shared: {name} of {data['disc']} {data['code'] or ''}".rstrip() if data["test"] != "check" else \
        "Shared: drive check"
    fields = {"template": "share.yml", "title": f"{title} in {data['drive']}" if data["test"] != "check" else
              f"{title} of {data['drive']}", "result": text, "data": json.dumps(data, separators=(",", ":"))}
    link = f"{HOME}/issues/new?" + urllib.parse.urlencode(fields, quote_via=urllib.parse.quote, safe=",:/")
    if len(link) > LONGEST:
        raise DriveError("this result is too long for a link")
    return link, text


# --------------------------------------------------------------------------
# checking what others send

class _Wrong(Exception):
    pass


def _expect(good, what):
    if not good:
        raise _Wrong(what)


def _text(value, what, most=60, pattern=r"[A-Za-z0-9 ._+/():,#&-]+"):
    _expect(isinstance(value, str) and 0 < len(value) <= most and re.fullmatch(pattern, value), what)
    return value


def _number(value, what, low, high):
    _expect(isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
            and low <= value <= high, what)
    return value


def _whole(value, what, low, high):
    _expect(isinstance(value, int), what)
    return _number(value, what, low, high)


def _list(value, what, least, most):
    _expect(isinstance(value, list) and least <= len(value) <= most, what)
    return value


def _switch_names(value, what):
    names = {s.key for s in switches.SWITCHES}
    _expect(isinstance(value, str) and (not value or set(value.split(",")) <= names), what)
    return value


def _check_test_burn(d):
    _whole(d["sectors"], "sectors", 10 * SMALLEST, 9_000_000)
    ways = _list(d["ways"], "ways", 1, 20)
    for way in ways:
        _list(way, "a way", 2, 2)
        _number(way[0], "a speed", 1, 30)
        _switch_names(way[1], "a switch")
    _expect(d["failed"] is None or _whole(d["failed"], "failed", 0, len(ways) - 1) is not None, "failed")
    for stripe in _list(d["stripes"], "stripes", 4, 80):
        _list(stripe, "a stripe", 4, 4)
        for value, most in zip(stripe, (len(ways) - 1, 1000, 5000, 400)):
            _whole(value, "a stripe", 0, most)
    _expect(learn.work_out([as_test(d)]), "too few stripes")


def _check_burn(d):
    _whole(d["sectors"], "sectors", SMALLEST, 9_000_000)
    _expect(d["x"] is None or _number(d["x"], "x", 1, 30), "x")
    _number(d["real_x"], "real_x", 0.2, FASTEST)
    _switch_names(d["switches"], "switches")
    _number(d["warm_up"], "warm_up", 0, 240)
    _number(d["score"], "score", 0, 5000)
    _expect(d["grade"] in ("Excellent", "Good", "Acceptable", "Poor", "Bad"), "grade")
    for name in ("recipe", "careful", "quick"):
        _expect(isinstance(d[name], bool), name)
    for name, most in (("pi_errors", 14_000), ("pi_failures", 1000)):
        for value in _list(d[name], name, 2, 2):
            _number(value, name, 0, most)


def _check_check(d):
    _text(d["connection"], "connection")
    _text(d["mac"], "mac")
    _expect(d["counts"] is None or _text(d["counts"], "counts"), "counts")
    _expect(isinstance(d["works"], dict) and 0 < len(d["works"]) <= len(CHECKS), "works")
    for name, works in d["works"].items():
        _expect(name in CHECKS and works in (True, False, None), "works")


def _check_warmth(d):
    _number(d["x"], "x", 1, 30)
    _number(d["rest"], "rest", 5, 600)
    _number(d["minutes"], "minutes", 1, 240)
    for burn in _list(d["burns"], "burns", 3, 20):
        _expect(isinstance(burn, list) and len(burn) > 4 and burn[0] in warmth.AFTER, "a burn")
        for score in _list(burn[1:], "a burn", 4, 40):
            _whole(score, "a score", 0, 5000)
    _expect(warmth.work_out(_as_burns(d)), "too few burns")


RULES = {"tune": (_check_test_burn, {"sectors", "failed", "ways", "stripes"}),
         "burn": (_check_burn, {"sectors", "x", "real_x", "recipe", "switches", "warm_up", "careful", "quick", "score",
                                "grade", "pi_errors", "pi_failures"}),
         "check": (_check_check, {"connection", "mac", "counts", "works"}),
         "warmth": (_check_warmth, {"x", "rest", "minutes", "burns"})}


def problem_with(data):
    """What is wrong with something that someone wants to share, or None. This is all that stands
    between the internet and the database, so it only lets through what it knows."""
    try:
        _expect(isinstance(data, dict), "it is not a result")
        _expect(data.get("test") in RULES, "test")
        check, fields = RULES[data["test"]]
        about = {"burnish", "test", "date", "drive"} | ({"disc", "code"} if data["test"] != "check" or "disc" in data
                                                        else set())
        _expect(set(data) == fields | about, "what is in it")
        _text(data["burnish"], "burnish", 12, r"\d+\.\d+\.\d+")
        _text(data["date"], "date", 10, r"20\d\d-[01]\d-[0-3]\d")
        _expect(data["date"] <= time.strftime("%Y-%m-%d", time.gmtime(time.time() + 86400)), "date")
        _text(data["drive"], "drive", 30)
        if "disc" in data:
            _expect(data["disc"] in (DISCS if data["test"] != "check" else PROFILES), "disc")
            _expect(data["code"] is None or _text(data["code"], "code", 24), "code")
        check(data)
    except _Wrong as e:
        return f"something is wrong with {e}"
    except (KeyError, TypeError, ValueError, ArithmeticError, IndexError):
        return "it is not laid out as it should be"
    return None


# --------------------------------------------------------------------------
# what they say together

def as_test(data):
    """A shared test burn as learn.py wants it."""
    return {"end": data["sectors"], "disc": {"type": data.get("disc"), "profile": PROFILES.get(data.get("disc"))},
            "failed": data["failed"], "ways": [{"x": float(x), "switches": keys.split(",") if keys else []}
                                               for x, keys in data["ways"]],
            "stripes": [{"way": way, "at": at / 1000, "score": float(score), "real_x": real / 10 or None}
                        for way, at, score, real in data["stripes"]]}


def _as_burns(data):
    return [{"after": after, "places": [{"score": float(s)} for s in scores]} for after, *scores in data["burns"]]


def _grouped(reports, *keys):
    found = {}
    for r in sorted(reports, key=lambda r: r["date"]):
        found.setdefault(tuple(r.get(k) for k in keys), []).append(r)
    return sorted(found.items(), key=lambda item: tuple(str(v) for v in item[0]))


def combine(reports):
    """The database: what these results say together. They have all been checked."""
    by_test = {name: [r for r in reports if r["test"] == name] for name in KINDS}
    kinds, about = [], ("drive", "disc", "code")
    for (drive, disc, code), tests in _grouped([r for r in by_test["tune"] if r["code"]], *about):
        found = learn.work_out([as_test(t) for t in tests])
        if found:
            kinds.append({"drive": drive, "disc": disc, "code": code, "tests": len(tests), "date": tests[-1]["date"],
                          "best": found["best"], "verdict": found["verdict"],
                          "ways": [{k: w[k] for k in ("name", "x", "switches", "score", "minutes")}
                                   for w in found["ways"]]})
    burns = []
    for (drive, disc, code, x, keys, recipe), same in _grouped([r for r in by_test["burn"] if r["code"]], *about,
                                                               "x", "switches", "recipe"):
        scores = [r["score"] for r in same]
        burns.append({"drive": drive, "disc": disc, "code": code, "x": x, "switches": keys, "recipe": recipe,
                      "burns": len(same), "score": round(statistics.median(scores), 1), "best": min(scores),
                      "worst": max(scores), "date": same[-1]["date"]})
    drives = []
    for (drive,), mine in _grouped(by_test["check"] + by_test["warmth"], "drive"):
        checks, warm = ([r for r in mine if r["test"] == name] for name in ("check", "warmth"))
        said = [warmth.work_out(_as_burns(r), r["minutes"], r["rest"]) for r in warm]
        helps = [w for w in said if w["helps"]]
        drives.append({
            "drive": drive, "checks": len(checks), "date": mine[-1]["date"],
            "connections": sorted({r["connection"] for r in checks}),
            "counts": next((r["counts"] for r in reversed(checks) if r["counts"]), None),
            "works": {name: [sum(r["works"].get(name) is wanted for r in checks) for wanted in (True, False)]
                      for name in CHECKS if any(r["works"].get(name) is not None for r in checks)},
            "warm_up": {"tests": len(warm), "helps": len(helps) > len(warm) / 2,
                        "minutes": statistics.median(r["minutes"] for r in warm),
                        "verdict": (helps or said)[-1]["verdict"]} if warm else None})
    return {"format": FORMAT, "results": len(reports), "kinds": kinds, "burns": burns, "drives": drives}


def in_short(kind):
    """How to burn one of the kinds in the database, and whether that is certain: "6x", or "3x (no
    clear winner)"."""
    title = kind["verdict"]["title"]
    return kind["best"]["name"] + ("" if title.startswith("Burns best") else f" ({title[0].lower()}{title[1:]})")


# --------------------------------------------------------------------------
# using it

def file():
    """Where the copy on this Mac is: with the results."""
    return os.path.join(learn.folder(), "database.json")


def readable(text):
    data = json.loads(text)
    if data["format"] != FORMAT:
        raise ValueError("this database needs a newer version of Burnish")
    for name in ("kinds", "burns", "drives"):
        if not isinstance(data[name], list):
            raise ValueError("it is not laid out as it should be")
    return data


def load():
    """The copy on this Mac, or None."""
    with contextlib.suppress(OSError, ValueError, LookupError, TypeError), open(file(), encoding="utf-8") as f:
        return readable(f.read(MOST))
    return None


def update(only_if_old=False):
    """Fetch the database. Returns whether it did. curl does the work, because it comes with
    macOS and trusts whom the Mac trusts."""
    if only_if_old:
        with contextlib.suppress(OSError):
            if 0 <= time.time() - os.path.getmtime(file()) < EVERY:
                return False
    address = os.environ.get("BURNISH_DATABASE") or ADDRESS
    only = "=file" if address.startswith("file:") else "=https"
    command = ["curl", "--fail", "--silent", "--show-error", "--location", "--max-time", "60",
               "--max-filesize", str(MOST), "--proto", only, "--", address]
    try:
        done = subprocess.run(command, capture_output=True, timeout=90)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise DriveError(f"the database could not be fetched: {e}") from e
    if done.returncode:
        why = done.stderr.decode("utf-8", "replace").strip().removeprefix(f"curl: ({done.returncode}) ")
        raise DriveError(f"the database could not be fetched: {why or 'curl stopped'}")
    try:
        text = done.stdout.decode("utf-8")
        readable(text)
    except (ValueError, LookupError, TypeError) as e:
        raise DriveError(f"the database could not be read: {e}") from e
    os.makedirs(learn.folder(), exist_ok=True)
    part = file() + ".part"
    with open(part, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(part, file())
    return True


def others(drive_name, disc):
    """What others have found, if this drive can do it."""
    code = (disc or {}).get("manufacturer_code")
    kind = mmc.short_name(disc["type"]) if code else None
    for found in (load() or {}).get("kinds", ()) if code else ():
        with contextlib.suppress(LookupError, TypeError, ValueError, DriveError):
            if (found["drive"], found["disc"], found["code"]) == (drive_name, kind, code):
                best = found["best"]
                offered = {x for x, _kbps in writer.offered_speeds(disc)}
                switches.named(best["switches"])
                starts = [float(share) for share, _x in best.get("recipe", ())]
                in_order = starts == sorted(set(starts)) and (not starts or (starts[0] == 0 and starts[-1] < 1))
                if in_order and {best["x"], *(x for _share, x in best.get("recipe", ()))} <= offered:
                    return {**found, "from": "others"}
    return None


def best_known(drive_name, disc):
    """The best known way to burn this kind of disc in this drive: from someone's own burns, or
    else from those of others. None if there are none. "from" says which it is. Burns that all had
    the same speed say little, so then others come first."""
    mine = learn.known(drive_name, disc)
    if mine and mine["against"]:
        return {**mine, "from": "own"}
    return others(drive_name, disc) or (mine and {**mine, "from": "own"})


def warm_up(drive_name):
    """Whether to warm this drive up, from someone's own test or from those of others, or None."""
    mine = learn.warm_up(drive_name)
    if mine:
        return {**mine, "from": "own"}
    for found in (load() or {}).get("drives", ()):
        with contextlib.suppress(LookupError, TypeError, ValueError):
            if found["drive"] == drive_name and found["warm_up"]:
                about = found["warm_up"]
                return {"helps": bool(about["helps"]), "minutes": float(about["minutes"]), "verdict": about["verdict"],
                        "from": "others"}
    return None
