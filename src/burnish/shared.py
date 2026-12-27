# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""What people have found out about drives and discs, for everyone.

There is a database on GitHub, in the branch "database" of this project. Once someone has
signed in with GitHub (github.py), every result goes there by itself. Burnish leaves it as a
comment on one issue, the inbox. A workflow takes it from there within a minute, checks it,
deletes the comment, and works out what all results say together (rank.py). Burnish fetches
that, and goes by it where someone has no results of their own yet.

What is shared is what contents() puts in: the drive, the kind of disc and what came out. It
leaves out what was burned, the name of the disc and anything that would tell two drives of
the same kind apart. "by" says which results came from the same person, so that nobody counts
for too much. It is made from a secret that stays on this Mac, and is another one for each
drive and kind of disc, so nobody can tell from the database who someone is, or what else they
have shared.
"""

import contextlib
import fcntl
import hashlib
import json
import math
import os
import re
import secrets
import statistics
import subprocess
import time
import urllib.parse

from . import VERSION, explore, github, learn, mmc, rank, report, signs, switches, warmth, writer
from .drive import DriveError

FORMAT = 1
HOME = f"{github.WEB}/{github.PROJECT}"
PAGE = HOME + "/tree/database"
ADDRESS = HOME + "/raw/database/burnish.json"
LONGEST = 7500              # characters in a link. GitHub takes about 8,000
EVERY = 20 * 3600           # seconds between two looks for something new
MOST = 5_000_000            # bytes. The database would have to be split up long before that
INBOX = 36                  # the issue where results are left, unless the database names another one
MOST_SENT = 3000            # names of results to remember
AT_ONCE = 30                # results that are sent in one go
ROOM = 60_000               # characters of results in one comment. GitHub takes 65,536
SMALLEST = 10_000           # sectors of a burn that says something about a disc
FASTEST = 40                # x. No DVD writer is faster
DISCS = {"CD-R", "CD-RW", "DVD-R", "DVD-RW", "DVD-R DL", "DVD+R", "DVD+RW", "DVD+R DL"}
PROFILES = {mmc.short_name(name): number for number, name in reversed(mmc.PROFILES.items())}
CHECKS = ("Direct connection", "Disc details", "Error counts", "Jitter", "Read speed", "Speed control", "Seek time",
          "Cache", "Spin-up")


# --------------------------------------------------------------------------
# what is shared

def _of_test_burn(record):
    return {"sectors": record.get("room") or record["end"], "failed": record.get("failed"),
            "ways": [[w["x"], ",".join(w["switches"])] for w in record["ways"]],
            # which way, where on the disc in thousandths, the error score and the real speed in tenths of an x
            "stripes": [[s["way"], round(1000 * s["at"]), round(s["score"]), round(10 * (s.get("real_x") or 0))]
                        for s in record["stripes"] if s["score"] is not None]}


def _of_disc(record):
    """A burn, whether it went well or not. Those that did not are worth as much to others."""
    if record["simulated"] or record["disc"]["kind"] != "dvd":
        raise DriveError("only a real burn of a DVD says anything to others")
    if not record.get("ways") or (record["stopped"] and record.get("failed") is None):
        raise DriveError("only a burn that was scanned afterwards says anything to others")
    compared = next((a["title"] for a in record.get("after") or () if a["test"] == "verify"), None)
    parts = record["speed"].get("parts") or [[0, record["speed"]["requested_x"]]]
    room = record.get("room") or record["end"]
    return {**_of_test_burn(record), "sectors": record["end"], "room": room, "score": record.get("score"),
            "parts": [[round(1000 * start / room), x] for start, x in parts],      # the speed from where on
            "verified": None if compared in (None, "Not finished") else compared == "Identical",
            "warm_up": (record.get("warm_up") or {}).get("minutes", 0), "auto": bool(record.get("auto"))}


def _of_check(record):
    counts = (record["found"].get("error_counts") or {}).get("driver")
    return {"connection": record["connection"], "mac": record["computer"], "counts": counts,
            "works": {name: works for name, works, _detail in record["rows"] if name in CHECKS}}


def _of_warmth(record):
    return {"x": record["x"], "rest": record["rest"], "minutes": record["minutes"],
            "burns": [[b["after"], *(round(p["score"]) for p in b["places"])] for b in record["burns"]]}


# What each saved result is called here, for a program and for people
KINDS = {"tune": ("tune", "test burn", _of_test_burn), "burn": ("disc", "burn", _of_disc),
         "check": ("check", "drive check", _of_check), "warmth": ("warmth", "warm-up test", _of_warmth)}


def _is_about_a_drive(path):
    return os.path.basename(os.path.dirname(path)) == signs.FOLDER


def _of_drive(path):
    """What a drive says about itself, and which of its switches have shown what they are. How it is set stays out."""
    with open(path, encoding="utf-8") as f:
        kept = json.load(f)
    about = kept.get("about")
    if not about:
        raise DriveError("the drive has not been asked yet what it can do")
    found = {key: sign["is"] for key, sign in (kept.get("signs") or {}).items() if sign["is"]}
    data = {"burnish": VERSION, "test": "drive", "date": about["date"], "drive": kept["drive"],
            **{k: about[k] for k in ("made_by", "buffer_kb", "burns", "pages")}, "features": about["own_features"],
            "switches": ",".join(about["has"]), "signs": found}
    maker = f", made by {data['made_by']}" if data["made_by"] else ""
    said = ["What the drive can do", f"Drive: {data['drive']}{maker}", f"Settings: {len(data['pages'])} pages"]
    if found:
        said.append("Burn switches: " + learn.listed([switches.FEATURES[name].name for name in found.values()]))
    return data, "\n".join(said)


def contents(path):
    """What would be shared of a saved result, or of what a drive has said about itself. Returns (data for a program,
    text for people)."""
    if _is_about_a_drive(path):
        data, text = _of_drive(path)
        problem = problem_with(data)
        if problem:
            raise DriveError(f"this cannot be shared: {problem}")
        return data, text
    record, _data = report.load(path)
    if record["test"] not in KINDS:
        raise DriveError("only test burns, warm-up tests, burns and drive checks can be shared")
    kind, name, pick = KINDS[record["test"]]
    disc = record.get("disc") or {}
    data = {"burnish": VERSION, "test": kind, "date": record["date"][:10], "drive": record["drive"]}
    if disc.get("type"):
        data.update(disc=mmc.short_name(disc["type"]), code=disc.get("manufacturer_code"))
    if kind == "disc" and not data.get("code"):
        raise DriveError("this disc does not say who made it, so nobody could find it again")
    try:
        data.update(pick(record))
    except (LookupError, TypeError) as e:
        raise DriveError("this result comes from an older version, and something is missing in it") from e
    problem = problem_with(data)
    if problem:
        raise DriveError(f"this result cannot be shared: {problem}")
    if kind == "disc":
        came = "It broke down" if data["failed"] is not None else "It cannot be read everywhere" \
            if data["score"] is None else f"Error score {data['score']:g}"
        said = f"Burned at {rank.name_of([(at / 1000, x) for at, x in data['parts']][:4], 0, data['room'])}. {came}."
    elif kind == "check":
        said = record["summary"]
    else:
        said = "{title}. {reason}".format(**(record.get("verdict") or learn.work_out([record])["verdict"]))
    text = [name[0].upper() + name[1:], f"Drive: {data['drive']}",
            *([f"Disc: {data['disc']} {data['code'] or 'without a code'}"] if "disc" in data else []), said]
    return data, "\n".join(text)


def link_for(path):
    """A link to the form on GitHub with this result filled in, and what is in it. For someone who does not want
    Burnish to sign in."""
    data, text = contents(path)
    name = next((said for kind, said, _pick in KINDS.values() if kind == data["test"]), "settings")
    disc = f" of {data['disc']} {data['code'] or ''}".rstrip() + " in" if "disc" in data and data["test"] != "check" \
        else " of"
    fields = {"template": "share.yml", "title": f"Shared: {name}{disc} {data['drive']}", "result": text,
              "data": json.dumps(data, separators=(",", ":"))}
    link = f"{HOME}/issues/new?" + urllib.parse.urlencode(fields, quote_via=urllib.parse.quote, safe=",:/")
    if len(link) > LONGEST:
        raise DriveError("this result is too long for a link")
    return link, text


# --------------------------------------------------------------------------
# sending it

def _settings_file():
    return os.path.join(learn.folder(), "sharing.json")


def settings():
    """{"on": whether results are shared, None as long as nobody has decided; "account": who is signed in, or None;
    "secret"; "sent": names of results}."""
    found = {}
    with contextlib.suppress(OSError, ValueError), open(_settings_file(), encoding="utf-8") as f:
        found = json.load(f)
    return {"on": None, "account": None, "secret": "", "sent": [], **(found if isinstance(found, dict) else {})}


def _keep(changed):
    os.makedirs(learn.folder(), exist_ok=True)
    part = _settings_file() + ".part"
    with open(part, "w", encoding="utf-8") as f:
        json.dump(changed, f)
    os.replace(part, _settings_file())


def state():
    """What someone has decided, as {"on", "account"}. "on" is None as long as nobody has. A yes does not count if
    nobody is signed in, because nothing comes of it."""
    now = settings()
    return {"on": now["on"] if now["account"] or now["on"] is False else None, "account": now["account"]}


def turn(on):
    """Share every result from now on, or no longer."""
    if on and not settings()["account"]:
        raise DriveError("sign in with GitHub first: burnish sign-in")
    _keep({**settings(), "on": bool(on)})


def sign_in(show):
    """Have someone sign in with GitHub. That is a yes to sharing. `show` is for github.sign_in(). Returns the name of
    the account."""
    account = github.sign_in(show)
    _keep({**settings(), "account": account, "on": True})
    return account


def sign_out(delete=False):
    """Share nothing any more, and forget who was signed in. With `delete`, everything that was shared from this Mac is
    taken out of the database again."""
    if delete and settings()["secret"]:
        with _alone(), _noticing():
            github.comment(inbox(), _letter("Please delete everything that I have shared.",
                                            {"take_back": settings()["secret"]}))
            _keep({**settings(), "secret": "", "sent": []})
    github.sign_out()
    _keep({**settings(), "account": None, "on": False})


def inbox():
    """The number of the issue where results are left."""
    number = (load() or {}).get("inbox")
    return number if isinstance(number, int) and number > 0 else INBOX


def mark(secret, data):
    """Something that tells results of the same person apart from those of others."""
    kind = (data["disc"], str(data["code"])) if data["test"] in ("disc", "tune") else (data["test"],)
    about = "|".join([secret, data["drive"], *kind])
    return hashlib.sha256(about.encode("utf-8")).hexdigest()[:16]


def _secret():
    mine = settings()
    if not mine["secret"]:
        mine["secret"] = secrets.token_hex(16)
        _keep(mine)
    return mine["secret"]


def _short(data):
    return json.dumps(data, separators=(",", ":"))


def _letter(said, data):
    """A comment: what is in it for people, and then the same for the program that takes it in."""
    return f"{said}\n\n### Data\n\n```json\n{_short(data)}\n```\n"


@contextlib.contextmanager
def _alone():
    """Only one at a time, or some results would go out twice."""
    os.makedirs(learn.folder(), exist_ok=True)
    with open(os.path.join(learn.folder(), "sharing.lock"), "w", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


@contextlib.contextmanager
def _noticing():
    """Remember it if GitHub does not know someone any more."""
    try:
        yield
    except github.SignedOut:
        _keep({**settings(), "account": None})
        raise


def _packed(paths):
    """These results in as few comments as they fit in, as lists of (path, data, text)."""
    found, room = [], 0
    for path in paths:
        try:
            data, text = contents(path)
        except (DriveError, OSError, ValueError, LookupError, TypeError):
            with contextlib.suppress(OSError):
                if time.time() - os.path.getmtime(path) > 3600:     # it is nothing for others, and that will not change
                    _settle([path])
            continue
        data = {"by": mark(_secret(), data), **data}
        size = len(text) + len(_short(data)) + 10
        if not found or size > room:
            found.append([])
            room = ROOM
        found[-1].append((path, data, text))
        room -= size
    return found


def _leave(results):
    """Put them into the inbox. They are settled then, which they also are if GitHub can never take them."""
    said = "\n\n".join(text for _path, _data, text in results)
    paths = [path for path, _data, _text in results]
    try:
        with _noticing():
            github.comment(inbox(), _letter(said, [data for _path, data, _text in results]))
    except github.Refused as e:
        if e.never:
            _settle(paths)
        raise
    _settle(paths)


def send(path):
    """Share this one result, whatever is decided about the others."""
    data, text = contents(path)
    with _alone():
        _leave([(path, {"by": mark(_secret(), data), **data}, text)])


def _called(path):
    """What to remember it by. What is known about a drive can change, and then it goes out again."""
    if not _is_about_a_drive(path):
        return os.path.basename(path)
    with contextlib.suppress(OSError, ValueError, LookupError, TypeError, DriveError):
        data = {k: v for k, v in _of_drive(path)[0].items() if k not in ("date", "burnish")}
        digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode("utf-8")).hexdigest()[:8]
        return f"{os.path.basename(path)}#{digest}"
    return None


def _settle(paths):
    now = settings()
    _keep({**now, "sent": [*now["sent"], *map(_called, paths)][-MOST_SENT:]})


def waiting():
    """The results that others do not have yet, oldest first."""
    sent, found = set(settings()["sent"]), []
    for test in KINDS:
        for path in learn.saved(test, learn.folder()):
            if _called(path) not in sent:
                found.append(path)
    found += [path for path in signs.files() if _called(path) and _called(path) not in sent]
    return sorted(found, key=lambda path: os.path.getmtime(path))


def send_all():
    """Share everything that others do not have yet, if someone has agreed to that. Returns how many it were."""
    if not state()["on"]:
        return 0
    count = 0
    with _alone():
        for results in _packed(waiting()[-AT_ONCE:]):
            try:
                _leave(results)
            except github.Refused as e:
                if not e.never:
                    break
            except DriveError:                  # it cannot be reached, so the rest has to wait too
                break
            else:
                count += len(results)
    return count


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
        for value, most in zip(stripe, (len(ways) - 1, 1000, 5000, 10 * FASTEST)):
            _whole(value, "a stripe", 0, most)
    _expect(learn.work_out([as_test(d)]), "too few stripes")


def _check_disc(d):
    room = _whole(d["room"], "room", 10 * SMALLEST, 9_000_000)
    _whole(d["sectors"], "sectors", SMALLEST, room + 1000)
    ways = _list(d["ways"], "ways", 1, 20)
    for way in ways:
        _list(way, "a way", 2, 2)
        _number(way[0], "a speed", 1, 30)
        _switch_names(way[1], "a switch")
    _expect(len({keys for _x, keys in ways}) == 1, "switches")
    _expect(d["failed"] is None or _whole(d["failed"], "failed", 0, len(ways) - 1) is not None, "failed")
    for stripe in _list(d["stripes"], "stripes", 0 if d["failed"] is not None else 1, 80):
        _list(stripe, "a stripe", 4, 4)
        for value, most in zip(stripe, (len(ways) - 1, 1000, 5000, 10 * FASTEST)):
            _whole(value, "a stripe", 0, most)
    parts = _list(d["parts"], "parts", 1, 40)
    for part in parts:
        _list(part, "a part", 2, 2)
        _whole(part[0], "a part", 0, 1000)
        _number(part[1], "a part", 1, 30)
    starts = [at for at, _x in parts]
    _expect(starts[0] == 0 and starts == sorted(set(starts)), "parts")
    _expect({x for _at, x in parts} <= {x for x, _keys in ways}, "parts")
    _expect(d["score"] is None or _number(d["score"], "score", 0, 5000) is not None, "score")
    _expect(d["verified"] in (True, False, None) and isinstance(d["auto"], bool), "verified")
    _number(d["warm_up"], "warm_up", 0, 240)


def _check_burn(d):                 # as version 0.10 and 0.11 shared it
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


def _check_drive(d):
    makers = {maker for _start, maker in explore.MAKERS} | set(explore.USB.values())
    _expect(d["made_by"] is None or d["made_by"] in makers, "made_by")
    _expect(d["buffer_kb"] is None or _whole(d["buffer_kb"], "buffer_kb", 1, 65536) is not None, "buffer_kb")
    _expect(set(_list(d["burns"], "burns", 0, 20)) <= set(explore.WRITABLE), "burns")
    has = set(_switch_names(d["switches"], "switches").split(","))
    _expect(isinstance(d["signs"], dict) and set(d["signs"]) <= has & set(signs.LETTERS), "signs")
    names = list(d["signs"].values())
    _expect(set(names) <= set(switches.FEATURES) and len(set(names)) == len(names), "signs")
    for number in _list(d["features"], "features", 0, 32):
        _whole(number, "a feature", mmc.OWN_FEATURES, 0xFFFF)
    for page in _list(d["pages"], "pages", 0, 64):
        number, size, mask = _list(page, "a page", 3, 3)
        _whole(number, "a page", 0, 62)
        _whole(size, "a page", 0, 255)
        _expect(isinstance(mask, str) and re.fullmatch(r"([0-9a-f]{2})*", mask) and len(mask) <= 2 * size, "a page")


RULES = {"tune": (_check_test_burn, {"sectors", "failed", "ways", "stripes"}),
         "disc": (_check_disc, {"sectors", "room", "failed", "ways", "stripes", "parts", "score", "verified", "warm_up",
                                "auto"}),
         "burn": (_check_burn, {"sectors", "x", "real_x", "recipe", "switches", "warm_up", "careful", "quick", "score",
                                "grade", "pi_errors", "pi_failures"}),
         "check": (_check_check, {"connection", "mac", "counts", "works"}),
         "drive": (_check_drive, {"made_by", "buffer_kb", "burns", "pages", "features", "switches", "signs"}),
         "warmth": (_check_warmth, {"x", "rest", "minutes", "burns"})}


def problem_with(data):
    """What is wrong with something that someone wants to share, or None. This is all that stands
    between the internet and the database, so it only lets through what it knows."""
    try:
        _expect(isinstance(data, dict), "it is not a result")
        _expect(data.get("test") in RULES, "test")
        check, fields = RULES[data["test"]]
        about = {"burnish", "test", "date", "drive"} | (
            {"disc", "code"} if data["test"] not in ("check", "drive") or "disc" in data else set())
        _expect(set(data) == fields | about, "what is in it")
        _text(data["burnish"], "burnish", 12, r"\d{1,3}\.\d{1,3}\.\d{1,3}")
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
    """A shared burn or test burn as learn.py and rank.py want it."""
    if data["test"] == "burn":                          # from version 0.10 and 0.11. It only says that it was used
        ways, stripes = [[data["x"] or 1, data["switches"]]], []
        more = {"parts": [(0.0, float(data["x"] or 1))], "score": data["score"], "verified": None}
    else:
        ways, stripes = data["ways"], data["stripes"]
        more = {"parts": [(at / 1000, float(x)) for at, x in data.get("parts", ())], "score": data.get("score"),
                "verified": data.get("verified")}
    ways = [{"x": float(x), "switches": keys.split(",") if keys else []} for x, keys in ways]
    return {"test": "tune" if data["test"] == "tune" else "burn", "by": data.get("by") or "", "date": data["date"],
            "end": data["sectors"], "room": data.get("room") or data["sectors"], "failed": data.get("failed"),
            "disc": {"type": data.get("disc"), "profile": PROFILES.get(data.get("disc"))}, "ways": ways,
            "switches": ways[0]["switches"], **more,
            "stripes": [{"way": way, "at": at / 1000, "score": float(max(score, 1)), "real_x": real / 10 or None}
                        for way, at, score, real in stripes]}


def _as_burns(data):
    return [{"after": after, "places": [{"score": float(s)} for s in scores]} for after, *scores in data["burns"]]


def _grouped(reports, *keys):
    found = {}
    for r in sorted(reports, key=lambda r: r["date"]):
        found.setdefault(tuple(r.get(k) for k in keys), []).append(r)
    return sorted(found.items(), key=lambda item: tuple(str(v) for v in item[0]))


def _kind(about, said, older):
    """What is known about one kind of disc in one drive, or None if nobody has counted any errors yet."""
    tests = [as_test(r) for r in said]
    room = statistics.median(t["room"] for t in tests)
    worked = rank.work_out(tests, room, older)
    if not worked:
        return None
    ways, found = worked
    people = {t["by"] for t in tests} | {by for old in older for by in old["people"]}
    best = {k: ways[0][k] for k in ("x", "switches", "recipe", "name") if k in ways[0]}
    return {**dict(zip(("drive", "disc", "code"), about)), "tests": sum(t["test"] == "tune" for t in tests),
            "burns": sum(t["test"] == "burn" for t in tests) + sum(old["used"] for old in older), "people": len(people),
            "date": tests[-1]["date"], "best": best, "verdict": rank.verdict(ways) or found["verdict"], "options": ways,
            "ways": [{**{k: w[k] for k in ("name", "x", "switches", "score", "minutes")}, "curve": w["curve"][::3]}
                     for w in found["ways"]]}


def _came_out(about, said, kind):
    """How burns of this kind came out, one line for each way."""
    line = dict(zip(("drive", "disc", "code"), about))
    if kind:
        return [{**line, "x": o["x"], "switches": ",".join(o["switches"]), "recipe": "recipe" in o, "burns": o["used"],
                 "score": o["score"], "best": min(o.get("usually", [o["score"]])),
                 "worst": max(o.get("usually", [o["score"]])), "date": kind["date"]}
                for o in kind["options"] if o["used"]]
    burned = [r for r in said if r["test"] == "burn"]
    return [{**line, "x": x, "switches": keys, "recipe": recipe, "burns": len(same), "date": same[-1]["date"],
             "score": round(statistics.median(r["score"] for r in same), 1), "best": min(r["score"] for r in same),
             "worst": max(r["score"] for r in same)}
            for (x, keys, recipe), same in _grouped(burned, "x", "switches", "recipe")]


def _what_it_is(said):
    """What drives of one kind have said about themselves. Of every person only the latest counts."""
    latest = list({r.get("by"): r for r in said}.values())
    newest, votes = said[-1], {}
    for r in latest:
        for key, name in r["signs"].items():
            votes.setdefault(key, []).append(name)
    agreed = {}
    for key, names in sorted(votes.items()):
        name = statistics.mode(names)
        if 2 * names.count(name) > len(names):          # and not when it is anyone's guess
            agreed[key] = {"is": name, "drives": names.count(name)}
    agreed = {key: sign for key, sign in agreed.items() if all(             # no two of them can be the same thing
        sign["drives"] > other["drives"] for at, other in agreed.items() if at != key and other["is"] == sign["is"])}
    has = [key for key in newest["switches"].split(",") if key]
    pages = {number: (bytes(size), bytes.fromhex(mask).ljust(size, b"\0")) for number, size, mask in newest["pages"]}
    return {**{k: newest[k] for k in ("made_by", "buffer_kb", "burns", "features", "pages")},
            "asked": len(latest), "switches": has, "signs": agreed,
            "not_known": [explore.in_words(s) for s in explore.not_known(pages, switches.named(has))]}


def combine(reports, older=None, left_at=None):
    """The database: what these results say together. They have all been checked. `older` is what rank.counted() made
    of discs that are not kept any more, for each (drive, disc, code). `left_at` is the number of the inbox."""
    by_test = {name: [r for r in reports if r["test"] == name] for name in RULES}
    kinds, burns, older = [], [], older or {}
    for about, said in _grouped([r for name in ("tune", "disc", "burn") for r in by_test[name] if r["code"]],
                                "drive", "disc", "code"):
        kind = _kind(about, said, older.get(about, ()))
        burns += _came_out(about, said, kind)
        if kind:
            kinds.append(kind)
    drives = []
    for (drive,), mine in _grouped(by_test["check"] + by_test["warmth"] + by_test["drive"], "drive"):
        checks, warm, asked = ([r for r in mine if r["test"] == name] for name in ("check", "warmth", "drive"))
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
                        "verdict": (helps or said)[-1]["verdict"]} if warm else None,
            **(_what_it_is(asked) if asked else {})})
    count = len(reports) + sum(old["used"] for ways in older.values() for old in ways)
    return {"format": FORMAT, "results": count, "kinds": kinds, "burns": burns, "drives": drives,
            **({"inbox": left_at} if left_at else {})}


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


def _can(disc, way):
    """Whether the drive offers what this way of burning needs, in a sensible order. A database can say anything."""
    switches.named(way["switches"])
    starts = [float(share) for share, _x in way.get("recipe", ())]
    in_order = starts == sorted(set(starts)) and (not starts or (starts[0] == 0 and starts[-1] < 1))
    offered = {x for x, _kbps in writer.offered_speeds(disc)}
    return in_order and {way["x"], *(x for _share, x in way.get("recipe", ()))} <= offered


def others(drive_name, disc):
    """What others have found, if this drive can do it. If nobody had the same firmware, it is what most people have
    found with another one. "same" says which it is."""
    code, found = (disc or {}).get("manufacturer_code"), []
    kind = mmc.short_name(disc["type"]) if code else None
    for one in (load() or {}).get("kinds", ()) if code else ():
        with contextlib.suppress(LookupError, TypeError, ValueError, DriveError):
            if (learn.model_of(one["drive"]), one["disc"], one["code"]) == (learn.model_of(drive_name), kind, code) \
                    and _can(disc, one["best"]):
                count = one.get("tests", 0) + one.get("burns", 0)
                found.append((one["drive"] == drive_name, count, len(found), one))
    if not found:
        return None
    same, _count, _n, best = max(found)
    return {**best, "from": "others", "same": same}


def with_what(found):
    """What drive others have found it with, in words."""
    return "with the same drive" + ("" if found["same"] else " and another firmware")


def ways(drive_name, disc):
    """Every way that others have burned this kind of disc in, the best one first, with what came of it in words."""
    found, out = others(drive_name, disc) or {}, []
    for way in found.get("options", ()):
        with contextlib.suppress(LookupError, TypeError, ValueError, DriveError):
            if _can(disc, way):
                out.append({**{k: way[k] for k in ("name", "x", "switches", "used", "score", "more")},
                            "recipe": way.get("recipe"), "said": rank.in_brief(way), "same": found["same"]})
    return out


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
