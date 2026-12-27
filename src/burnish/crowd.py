# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""What everyone has found about drives and discs, on this Mac.

shared.py sends results out, and a workflow on GitHub makes one database of them all. This
fetches that, and goes by it where someone has no results of their own yet. It is give and take, so
Burnish only does this for people who have signed in with GitHub. That is no lock. The database is as
public as this program.

Nobody has to believe a stranger. What only one person has found is a hint, and Auto tries more
before it goes by it. beside() says how someone's own disc came out next to those of others. Once that
is shared as well, the database knows whether they got the same (rank.py).
"""

import contextlib
import functools
import hashlib
import json
import math
import os
import statistics
import subprocess
import time

from . import github, learn, mmc, rank, switches, writer
from .drive import DriveError

FORMAT = 1
HOME = f"{github.WEB}/{github.PROJECT}"
PAGE = HOME + "/tree/database"
ADDRESS = HOME + "/raw/database/burnish.json"
EVERY = 20 * 3600           # seconds between two looks for something new
MOST = 5_000_000            # bytes. The database would have to be split up long before that
CODE = 3                    # letters that someone goes by in the database
SIGN_IN = "what others have found is for people who have signed in with GitHub: burnish sign-in"


# --------------------------------------------------------------------------
# who is signed in

def _settings_file():
    return os.path.join(learn.folder(), "sharing.json")


def settings():
    """{"on": whether results are shared, None as long as nobody has decided; "account" and "id": who is signed in, or
    None; "secret"; "sent": names of results}."""
    found = {}
    with contextlib.suppress(OSError, ValueError), open(_settings_file(), encoding="utf-8") as f:
        found = json.load(f)
    return {"on": None, "account": None, "id": None, "secret": "", "sent": [],
            **(found if isinstance(found, dict) else {})}


def keep(**changed):
    """Remember these too."""
    now = {**settings(), **changed}
    os.makedirs(learn.folder(), exist_ok=True)
    part = _settings_file() + ".part"
    with open(part, "w", encoding="utf-8") as f:
        json.dump(now, f)
    os.replace(part, _settings_file())


def person(who, *about):
    """What someone goes by in the database, for one kind of disc in one drive. It only depends on the account, so
    nobody can pass for two people. And it is so short that tens of thousands of accounts share it, so it does not say
    who that is."""
    return hashlib.sha256("|".join(map(str, (who, *about))).encode("utf-8")).hexdigest()[:CODE]


# --------------------------------------------------------------------------
# the copy on this Mac

def file():
    """Where it is: with the results."""
    return os.path.join(learn.folder(), "database.json")


def readable(text):
    data = json.loads(text)
    if data["format"] != FORMAT:
        raise ValueError("this database needs a newer version of Burnish")
    for name in ("kinds", "burns", "drives"):
        if not isinstance(data[name], list):
            raise ValueError("it is not laid out as it should be")
    return data


@functools.lru_cache(maxsize=1)
def _read(path, _changed):
    with open(path, encoding="utf-8") as f:
        return readable(f.read(MOST))


def load():
    """All of it, or None if there is no copy, or if nobody is signed in. Nobody may change what is in it."""
    if settings()["account"]:
        with contextlib.suppress(OSError, ValueError, LookupError, TypeError):
            return _read(file(), os.stat(file()).st_mtime_ns)
    return None


def forget():
    with contextlib.suppress(OSError):
        os.remove(file())


def update(only_if_old=False):
    """Fetch the database. Returns whether it did. curl does the work, because it comes with
    macOS and trusts whom the Mac trusts."""
    if not settings()["account"]:
        forget()                                # one from before anybody had to sign in
        if only_if_old:
            return False
        raise DriveError(SIGN_IN)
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


# --------------------------------------------------------------------------
# going by it

def _can(disc, way):
    """Whether the drive offers what this way of burning needs, in a sensible order. A database can say anything."""
    switches.named(way["switches"])
    starts = [float(share) for share, _x in way.get("recipe", ())]
    in_order = starts == sorted(set(starts)) and (not starts or (starts[0] == 0 and starts[-1] < 1))
    offered = {x for x, _kbps in writer.offered_speeds(disc)}
    return in_order and {way["x"], *(x for _share, x in way.get("recipe", ()))} <= offered


def _of_others(kind):
    """The same without what someone's own discs say, or None if nobody else has tried the best way. In a large crowd
    nobody is told apart, because one person makes no difference there."""
    me = person(settings()["id"], kind["drive"], kind["disc"], kind["code"])
    if kind.get("who") == [me]:
        return None
    ways = []
    for way in kind.get("options", ()):
        if "each" in way:
            scores = [float(score) for who, score in way["each"] if who != me]
            way = {**way, "each": scores, "tried": len(scores), "agree": rank.agreeing(scores)}
        ways.append(way)
    return {**kind, "options": ways} if not ways or ways[0].get("tried", 1) else None


def found(drive_name, disc):
    """What others have found about this kind of disc, if this drive can do it. If nobody had the same firmware, it is
    what most people have found with another one. "same" says which it is, and "sure" whether it is more than what one
    person says."""
    code, rows = (disc or {}).get("manufacturer_code"), []
    kind = mmc.short_name(disc["type"]) if code else None
    for one in (load() or {}).get("kinds", ()) if code else ():
        with contextlib.suppress(LookupError, TypeError, ValueError, DriveError):
            if (learn.model_of(one["drive"]), one["disc"], one["code"]) == (learn.model_of(drive_name), kind, code) \
                    and _can(disc, one["best"]):
                count, theirs = one.get("tests", 0) + one.get("burns", 0), _of_others(one)
                if theirs:
                    rows.append((one["drive"] == drive_name, count, len(rows), theirs))
    if not rows:
        return None
    same, _count, _n, best = max(rows)
    return {**best, "from": "others", "same": same, "sure": any(way.get("agree", 0) > 1 for way in best["options"][:1])}


def with_what(theirs):
    """What drive others have found it with, in words."""
    return "with the same drive" + ("" if theirs["same"] else " and another firmware")


def in_words(theirs):
    """What others have found, for people."""
    backing = rank.backing(theirs["options"][0]) if theirs["options"] else ""
    return (f"What others have found {with_what(theirs)}: {theirs['verdict']['title']}. "
            + (f"{backing}. " if backing else "") + theirs["verdict"]["reason"])


def ways(drive_name, disc):
    """Every way that others have burned this kind of disc in, the best one first, with what came of it in words."""
    theirs, out = found(drive_name, disc) or {}, []
    for way in theirs.get("options", ()):
        with contextlib.suppress(LookupError, TypeError, ValueError, DriveError):
            if _can(disc, way):
                out.append({**{k: way[k] for k in ("name", "x", "switches", "used", "score", "more")},
                            "recipe": way.get("recipe"), "said": rank.in_brief(way), "same": theirs["same"],
                            "backing": rank.backing(way), "agree": way.get("agree", 0)})
    return out


def best_known(drive_name, disc):
    """The best known way to burn this kind of disc in this drive: from someone's own burns, or
    else from those of others. None if there are none. "from" says which it is. Burns that all had
    the same speed say little, so then others come first."""
    mine = learn.known(drive_name, disc)
    if mine and mine["against"]:
        return {**mine, "from": "own"}
    return found(drive_name, disc) or (mine and {**mine, "from": "own"})


def warm_up(drive_name):
    """Whether to warm this drive up, from someone's own test or from those of others, or None."""
    mine = learn.warm_up(drive_name)
    if mine:
        return {**mine, "from": "own"}
    for row in (load() or {}).get("drives", ()):
        with contextlib.suppress(LookupError, TypeError, ValueError):
            if row["drive"] == drive_name and row["warm_up"]:
                about = row["warm_up"]
                return {"helps": bool(about["helps"]), "minutes": float(about["minutes"]), "verdict": about["verdict"],
                        "from": "others"}
    return None


# --------------------------------------------------------------------------
# checking it

def _whole(record, way, curves):
    """(the error score that all of a disc would have in this drive if it were burned like this, how many parts of this
    one say so). None if there are too few."""
    parts, keys = way.get("recipe") or [[0.0, way["x"]]], set(way["switches"])

    def usual(at):
        x = [x for start, x in parts if start <= at][-1]
        curve = curves[x]
        return x, sum(share * float(v) for share, v in zip(learn._between(at, len(curve)), curve))
    misses = []
    for stripe in record["stripes"]:
        made, (x, score) = record["ways"][stripe["way"]], usual(stripe["at"])
        if stripe.get("score") is not None and made["x"] == x and set(made["switches"]) == keys:
            misses.append(math.log(max(stripe["score"], 1.0) / max(score, 1.0)))
    if len(misses) < rank.ENOUGH:
        return None
    return statistics.fmean(usual(n / 8)[1] for n in range(9)) * math.exp(statistics.fmean(misses)), len(misses)


def beside(theirs, record):
    """How a burn or a test burn came out next to what others got: {"name", "theirs", "mine", "holds", "title",
    "text"}. `theirs` is what found() said about the disc before that. None if none of them has burned one like it."""
    rows = []
    for number, way in enumerate((theirs or {}).get("options", ())):
        with contextlib.suppress(LookupError, TypeError, ValueError, ArithmeticError):
            curves = {w["x"]: w["curve"] for w in theirs["ways"] if set(w["switches"]) == set(way["switches"])}
            mine, count = _whole(record, way, curves) or (None, 0)
            if mine and way["tried"]:
                rows.append((-number if record["test"] == "tune" else count, -number, way, mine))
    if not rows:
        return None
    way, mine = max(rows, key=lambda row: row[:2])[2:]              # of a test, the best way. Of a burn, what it was
    usual = statistics.median(way["each"]) if way.get("each") else float(way["score"])
    same, more = rank.alike(mine, usual), max(mine, 1.0) / max(usual, 1.0)
    holds, who = same or more < 1, "Someone else" if way["tried"] == 1 else f"{way['tried']:,} others"
    who = f"{who} {with_what(theirs)}"
    if record["test"] == "tune":
        holds, title, text = _after_a_test(way, usual, mine, who, holds, record["learned"])
    else:                       # A disc that is not full has fewer errors, and so would those of others
        mine, usual = record["score"], record["score"] / more
        said = f"{who} got about {usual:.0f} this way"
        title, text = (("The same as others got", f"{said}, so " + (
                           "it is right for your drive too." if usual <= rank.GOOD else
                           "that is usual for these discs in a drive like yours.")) if same else
                       ("Better than others got", f"{said}, and yours is better.") if holds else
                       ("Worse than others got", f"{said}. From now on Burnish goes by your own discs."))
    return {"name": way["name"], "theirs": round(usual), "mine": round(mine), "holds": holds, "title": title,
            "text": text}


def _after_a_test(way, usual, mine, who, holds, learned):
    """What a test burn says about the best way that others have found, as (whether it holds, title, text)."""
    if not way.get("recipe"):                   # the figure that stands there for this speed
        mine = next((w["score"] for w in learned["ways"]
                     if w["x"] == way["x"] and set(w["switches"]) == set(way["switches"])), mine)
    better = next((a for a in learned["against"] if a["x"] == way["x"] and a["sure"] and a["ratio"] > 1), None)
    if holds and better and not way.get("recipe"):
        return False, "Not right for your drive", (
            f"{who} found that {way['name']} is best. In your drive {learned['best']['name']} leaves "
            f"{learn.percent(1 / better['ratio'])}, so Burnish goes by that.")
    said = f"{who} got about {usual:.0f} at {way['name']}, and you got {mine:.0f}."
    if not holds:
        return False, "Not right for your drive", f"{said} Burnish goes by your own discs from now on."
    if way["tried"] == 1 and settings()["on"]:
        said += " Once your result is in the database too, that is confirmed."
    return True, "Right for your drive too", said
