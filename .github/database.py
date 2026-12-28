#!/usr/bin/env python3
# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Adds results that people have shared to the database. The Database workflow runs it.

They come from two places. Burnish leaves most of them as comments on one issue, the inbox, for
people who have signed in with GitHub. This takes them from there and deletes the comments. The
others are issues with the label "shared result", from the form. What is in them comes from
anyone on the internet, so it is only ever read as data, and shared.problem_with() decides
whether it can stay. Nobody has to look at any of them.

In the branch "database", there is one file in the folder "kinds" for each kind of disc in each
drive, with its latest results. Older ones are only counted. From those, burnish.json and the
tables in README.md are made anew. There rank.py decides which way to burn a disc is best.

  database.py FOLDER      FOLDER is a checkout of the branch "database"
"""

import base64
import contextlib
import hashlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from burnish import crowd, learn, rank, shared, switches

LABEL, WITHDRAWN, INBOX = "shared result", "withdrawn", "inbox"
A_DAY = 25                  # forms from one person in one day that go in
AT_ONCE = 200               # results of one person that go in with one run
LETTERS = 300               # comments that one run goes through
AGAIN = 60                  # of one kind of disc from one person that are kept. After that, only the latest are
KEPT = 250                  # results of one kind of disc that are kept. Older ones are only counted
WHO, SECRET = re.compile(r"[0-9a-f]{16}"), re.compile(r"[0-9a-f]{32}")


# --------------------------------------------------------------------------
# where they come from

def gh(*args, text=None):
    done = subprocess.run(["gh", *map(str, args)], input=text, capture_output=True, text=True)
    if done.returncode:
        sys.exit(f"gh {args[0]} {args[1]} failed: {done.stderr.strip()}")
    return done.stdout


def issues(label, state):
    fields = "number,body,author,labels,createdAt"
    return sorted(json.loads(gh("issue", "list", "--label", label, "--state", state, "--limit", 500, "--json", fields)),
                  key=lambda issue: issue["number"])


def _data_in(body):
    """What stands under "Data" in a form or a comment. Returns (data, what is wrong with it)."""
    found = re.search(r"^### Data\s+```json\s*\n(.*?)\n```", (body or "").replace("\r\n", "\n"), re.M | re.S)
    if not found:
        return None, "the field Data is empty or has been changed"
    try:
        return json.loads(found.group(1)), None
    except (ValueError, RecursionError):
        return None, "what is in the field Data cannot be read"


def read(body):
    """The data in a form that someone has sent. Returns (data, what is wrong with it)."""
    data, problem = _data_in(body)
    return data, problem or shared.problem_with(data)


def letters(inbox):
    """The comments that Burnish has left there, oldest first, as {number: (who, what is in it)}. What people write
    there themselves stays."""
    pages = json.loads(gh("api", "--paginate", "--slurp",
                          f"repos/{{owner}}/{{repo}}/issues/{inbox}/comments?per_page=100"))
    found = [c for page in pages for c in page if re.search(r"^### Data\s", c["body"] or "", re.M)]
    return {c["id"]: ((c["user"] or {}).get("id"), _data_in(c["body"])[0]) for c in found[:LETTERS]}


def bound(who, by, about):
    """"by" as it is kept. It begins with what this account goes by, so that it counts as one person on every Mac. The
    rest is something that nobody else can send. Nobody can tell the account from any of it."""
    rest = hashlib.sha256(f"{who}|{by}".encode()).hexdigest()
    return (crowd.person(who, *about) + rest)[:16]


def person(result):
    """Who has sent this, as a short code. With a form comes what GitHub calls the account instead, and that has the
    same number in it that Burnish goes by."""
    by = str(result["by"])
    return by[:crowd.CODE] if WHO.fullmatch(by) else crowd.person(_number(by), *about(result["data"]))


def _number(name):
    """583231 for "MDQ6VXNlcjU4MzIzMQ==" or "U_kgDOAAjmLw", which say the same in an old way and in a new one."""
    with contextlib.suppress(ValueError, IndexError):
        if name.startswith("U_"):
            return int.from_bytes(base64.urlsafe_b64decode(name[2:] + "==")[3:], "big")
        return int(base64.b64decode(name, validate=True).decode("ascii").rpartition("User")[2])
    return name


def about(data):
    """The drive and the kind of disc that something is about. What is about a drive has no disc."""
    return (data["drive"], data["disc"], data["code"]) if data["test"] in ("disc", "tune", "burn") else \
        (data["drive"], None, None)


# --------------------------------------------------------------------------
# what is kept

def _name(*about):
    """The name of a file for this drive and kind of disc."""
    text = " ".join(str(a) for a in about if a)
    return re.sub(r"[^A-Za-z0-9+]+", "-", text).strip("-") + "-" + hashlib.sha256(text.encode()).hexdigest()[:6]


class Store:
    """The results in the branch, as {number of an issue: result} and {about(): {"results", "older"}}. A result is
    {"by", "day", "data"}, where "by" tells people apart without naming them."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self.reports = {int(path.stem): json.loads(path.read_text("utf-8"))
                        for path in (self.folder / "reports").glob("*.json")}
        self.kinds = {}
        for path in (self.folder / "kinds").glob("*.json"):
            kind = json.loads(path.read_text("utf-8"))
            self.kinds[tuple(kind.pop("about"))] = kind

    def everything(self):
        return [*self.reports.values(), *(r for kind in self.kinds.values() for r in kind["results"])]

    def take(self, found, today):
        """Go through what was in the inbox, as [(who, results or a wish)]. Returns how many results went in."""
        count, sent = 0, {}
        for who, letter in found:
            if isinstance(letter, dict) and set(letter) == {"take_back"}:
                self._take_back(who, letter["take_back"])
                continue
            for data in letter if isinstance(letter, list) else [letter]:
                sent[who] = sent.get(who, 0) + 1
                count += sent[who] <= AT_ONCE and self._add(who, data, today)
        for what in self.kinds:
            self._prune(what)
        return count

    def _add(self, who, data, today):
        """Returns whether it went in. If not, there is nobody to tell."""
        by = data.pop("by", None) if isinstance(data, dict) else None
        if not isinstance(by, str) or not WHO.fullmatch(by) or shared.problem_with(data):
            return False
        what = about(data)
        result = {"by": bound(who, by, what), "day": today, "data": data}
        mine = [r for r in self.kinds.get(what, {"results": []})["results"] if person(r) == person(result)]
        if any(_same(r["data"], data) for r in (*mine, *self.reports.values())):        # or it came with a form before
            return False
        self.kinds.setdefault(what, {"results": [], "older": []})["results"].append(result)
        return True

    def _take_back(self, who, secret):
        """Someone wants everything deleted that they have shared. The secret of their Mac tells which results are
        theirs."""
        if not isinstance(secret, str) or not SECRET.fullmatch(secret):
            return
        for what, kind in list(self.kinds.items()):
            kind["results"] = [r for r in kind["results"]
                               if r["by"] != bound(who, shared.mark(secret, r["data"]), what)]
            if not kind["results"] and not kind["older"]:
                del self.kinds[what]

    def _prune(self, what):
        """Keep the latest results. What is older is counted, and then goes."""
        kind, seen, keep, gone = self.kinds[what], {}, [], []
        for result in reversed(kind["results"]):
            who = person(result)
            seen[who] = seen.get(who, 0) + 1
            (keep if seen[who] <= AGAIN and len(keep) < KEPT else gone).append(result)
        if gone:
            kind["results"] = keep[::-1]
            if what[1]:
                kind["older"] = rank.counted(rank.ways_used([_as_test(r) for r in gone], kind["older"]))

    def write(self, today, inbox=None):
        """Make everything in the folder anew from these results. Without new ones, nothing changes. A rule can have
        become stricter since one went in. Then it is left out, but it stays in its file."""
        latest = max((r["day"] for r in self.everything()), default=today)
        good = [{**r["data"], "by": person(r)} for r in self.everything() if not shared.problem_with(r["data"])]
        older = {what: kind["older"] for what, kind in self.kinds.items() if kind["older"]}
        data = shared.combine(good, older, inbox)
        text = json.dumps({**data, "updated": latest}, separators=(",", ":"))
        crowd.readable(text)                   # Burnish has to be able to read it
        (self.folder / "burnish.json").write_text(text + "\n", "utf-8")
        (self.folder / "README.md").write_text(tables(data, latest), "utf-8")
        (self.folder / "state.json").unlink(missing_ok=True)            # from version 0.12.0
        self._files("reports", {str(number): report for number, report in self.reports.items()})
        self._files("kinds", {_name(*what): {"about": what, **kind} for what, kind in self.kinds.items()})

    def _files(self, folder, wanted):
        place = self.folder / folder
        place.mkdir(exist_ok=True)
        for path in place.glob("*.json"):
            if path.stem not in wanted:
                path.unlink()
        for name, what in wanted.items():
            (place / f"{name}.json").write_text(json.dumps(what, separators=(",", ":")) + "\n", "utf-8")


def _as_test(result):
    return shared.as_test({**result["data"], "by": person(result)})


def _same(a, b):
    """Whether two results are one and the same. Another version of Burnish can have sent it before."""
    return {**a, "burnish": ""} == {**b, "burnish": ""}


def add(waiting, everything):
    """Go through the issues that are waiting. Returns the new results, and what to say about
    each issue that does not go in."""
    fresh, refused = {}, {}
    for issue in waiting:
        number, by = issue["number"], issue["author"].get("id") or issue["author"]["login"]
        data, problem = read(issue["body"])
        known = [*everything, *fresh.values()]
        mine = [r for r in known if r["by"] == by]
        if problem:
            refused[number] = f"This couldn't go into the database: {problem}. If you think it should, say so here."
        elif any(r["data"] == data for r in known):
            refused[number] = "This result is already in the database, so there is nothing to add."
        elif sum(r["day"] == issue["createdAt"][:10] for r in mine) >= A_DAY:
            refused[number] = f"That makes more than {A_DAY} results in one day. Burnish can send them without a " \
                              "form: choose Sign In with GitHub in the Burnish menu."
        elif sum(_same_kind(r["data"], data) for r in mine) >= AGAIN:
            refused[number] = "There are enough of your results about this kind of disc in the database already."
        else:
            fresh[number] = {"by": by, "day": issue["createdAt"][:10], "data": data}
    return fresh, refused


def _same_kind(a, b):
    return all(a.get(k) == b.get(k) for k in ("test", "drive", "disc", "code"))


# --------------------------------------------------------------------------
# the tables

def _table(header, rows):
    def cell(value):
        return "" if value in (None, "") else str(value).replace("|", "/")
    return "\n".join(["| " + " | ".join(header) + " |", "|" + "---|" * len(header),
                      *("| " + " | ".join(cell(v) for v in row) + " |" for row in rows)])


def _code(value):
    return f"`{value}`" if value else ""


def _checked(way):
    count = way["right"] + way["wrong"]
    return f"{way['right']:,} of {count:,}" if count else ""


def _agreed(way):
    """How many people got the same with it."""
    if way["tried"] < 2:
        return "nobody else has tried it yet"
    return rank.share(way) if way["tried"] > rank.EACH else f"{way['agree'] if way['agree'] > 1 else 'none'} of " \
        f"{way['tried']}"


def tables(data, day):
    """README.md of the branch: everything in burnish.json, for people."""
    names = {learn.model_of(d["drive"]): {key: switches.FEATURES[sign["is"]].name for key, sign in d["signs"].items()}
             for d in data["drives"] if d.get("signs")}

    def named(row, text):               # HyperTuning in place of switch A, once a drive like it has shown that
        return switches.translate(text, names.get(learn.model_of(row["drive"])))
    best = _table(("Disc", "Maker's code", "Drive", "The best way", "Error score", "People who got the same", "Used",
                   "Right", "And then"), (
        (k["disc"], _code(k["code"]), k["drive"], named(k, shared.in_short(k)), k["options"][0]["score"],
         _agreed(k["options"][0]), f"{k['options'][0]['used']:,}", _checked(k["options"][0]),
         named(k, ", ".join(f"{o['name'].replace(', then', ' then')} (+{o['more']}%)"
                            for o in k["options"][1:4] if o["more"])))
        for k in data["kinds"]))
    burns = _table(("Disc", "Maker's code", "Drive", "Speed", "Error score", "Burns"), (
        (b["disc"], _code(b["code"]), b["drive"], named(b, _speed(b)),
         f"{b['score']:.0f}" + (f" ({b['best']:.0f} to {b['worst']:.0f})" if b["burns"] > 1 else ""), b["burns"])
        for b in data["burns"]))
    checked = [n for n in shared.CHECKS[2:] if any(n in d["works"] for d in data["drives"])]
    drives = _table(("Drive", "Connection", "Error counts by", *checked, "Warming up", "Checks"), (
        (d["drive"], ", ".join(d["connections"]), d["counts"],
         *(_works(d["works"].get(n)) for n in checked),
         "" if not d["warm_up"] else "helps" if d["warm_up"]["helps"] else "does not help", d["checks"])
        for d in data["drives"]))
    told = [d for d in data["drives"] if "switches" in d]
    settings = _table(("Drive", "Made by", "Burns", "Buffer", "Burn switches", "Slower than it lists",
                       "Settings nobody has explained"), (
        (d["drive"], d["made_by"], ", ".join(d["burns"]), f"{d['buffer_kb']:,} KB" if d["buffer_kb"] else "",
         ", ".join(_switch(key, d["signs"].get(key)) for key in d["switches"]),
         ", ".join(_slower(code, found) for code, found in d.get("slower", {}).items()), ", ".join(d["not_known"]))
        for d in told))
    return f"""# What people have found with Burnish

{data["results"]:,} {"result" if data["results"] == 1 else "results"} so far, the last one from {day}. This is where
[Burnish]({shared.HOME}) looks when you burn a kind of disc for the first time. It reads
[burnish.json](burnish.json), and the tables below say the same for people.

All of this comes from people who burn with it and share how that went. A program checks it, puts discs together
that were burned alike, and works out which way is best.
[Here's how]({shared.HOME}/blob/main/docs/database.md#how-it-finds-the-best-way)

An error score of 0 is perfect, and 100 is about as much as a player should have to put up with. You can't compare
scores between drives, because each of them counts in its own way. What only one person has found is a hint. If you
have the same drive, [see if you get the same]({shared.HOME}/blob/main/docs/database.md#is-it-true). It's all under
[the same licence]({shared.HOME}/blob/main/LICENSE) as Burnish, so help yourself.

## The best way to burn

{best if data["kinds"] else "Nobody has shared a disc yet."}

## How burns came out

{burns if data["burns"] else "Nobody has shared a burn yet."}

## Drives

{drives if data["drives"] else "Nobody has shared a drive check yet."}

## What the drives say about themselves

{settings if told else "Nobody has shared this yet."}

Some drives have settings that their maker never explained. The last column says where they are. If you work out
what one of them does, [please tell me]({shared.HOME}/issues/new/choose), and Burnish can learn to use it.
"""


def _slower(code, found):
    """Whether a drive burns this DVD-RW slower than it lists."""
    works = " and ".join(f"{x:g}x" for x in found["works"])
    return f"{_code(code)} at {works}" if works else f"{_code(code)} not below {found['slowest']:g}x"


def _switch(key, sign):
    """A burn switch of a drive: what it has shown to be, or else what it is called."""
    if sign:
        return f"{switches.FEATURES[sign['is']].name} ({key}, {_drives(sign['drives'])})"
    return next(s.name for s in switches.SWITCHES if s.key == key)


def _drives(count):
    return "1 drive" if count == 1 else f"{count:,} drives"


def _speed(b):
    speed = "a recipe" if b["recipe"] else f"{b['x']:g}x" if b["x"] else ""
    return speed + (f" with {switches.in_words(switches.named(b['switches'].split(',')))}" if b["switches"] else "")


def _works(count):
    if not count or not sum(count):
        return ""
    yes, no = count
    return "yes" if not no else "no" if not yes else f"{yes} of {yes + no}"


# --------------------------------------------------------------------------

def git(folder, *args):
    subprocess.run(["git", "-C", folder, *args], check=True)


def main(folder):
    today, store = time.strftime("%Y-%m-%d", time.gmtime()), Store(folder)
    inbox = next((issue["number"] for issue in issues(INBOX, "open")), None)
    left = letters(inbox) if inbox else {}
    count = store.take(left.values(), today)
    gone = {issue["number"] for issue in issues(WITHDRAWN, "all")}
    waiting = [i for i in issues(LABEL, "open") if WITHDRAWN not in {label["name"] for label in i["labels"]}]
    fresh, refused = add(waiting, store.everything())
    store.reports = {n: r for n, r in {**store.reports, **fresh}.items() if n not in gone}
    store.write(today, inbox)
    git(folder, "add", "--all")
    if subprocess.run(["git", "-C", folder, "diff", "--cached", "--quiet"]).returncode:
        added = [f"{count} from Burnish"] * bool(count) + [f"#{n}" for n in fresh]
        git(folder, "-c", "user.name=github-actions[bot]",
            "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com", "commit", "--quiet",
            "--message", f"Shared results: {', '.join(added) or 'nothing new'}")
        git(folder, "push", "--quiet", "origin", "HEAD:database")
    for number in left:                         # only now are they safe here
        gh("api", "--method", "DELETE", f"repos/{{owner}}/{{repo}}/issues/comments/{number}")
    for number in fresh:                        # and only now is it true
        gh("issue", "comment", number, "--body", f"Thank you. This is in the [database]({crowd.PAGE}) now, and "
           "Burnish fetches it within a day. If you want it taken out again, say so here.")
        gh("issue", "close", number, "--reason", "completed")
    for number, why in refused.items():
        gh("issue", "comment", number, "--body", why)
        gh("issue", "close", number, "--reason", "not planned")
    print(f"{len(left)} comments and {len(fresh) + len(refused)} forms: {count + len(fresh)} results added, "
          f"{len(store.everything())} in all")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
