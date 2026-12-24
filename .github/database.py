#!/usr/bin/env python3
# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Adds results that people have shared to the database. The Database workflow runs it.

They come from two places. Burnish sends most of them to a collector (collector/worker.js),
which holds them until this fetches them. The others are issues with the label "shared result".
What is in them comes from anyone on the internet, so it is only ever read as data, and
shared.problem_with() decides whether it can stay. Nobody has to look at any of them.

In the branch "database", there is one file in the folder "kinds" for each kind of disc in each
drive, with its latest results. Older ones are only counted. From those, burnish.json and the
tables in README.md are made anew. There rank.py decides which way to burn a disc is best.

  database.py FOLDER      FOLDER is a checkout of the branch "database"
"""

import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from burnish import learn, rank, shared, switches

LABEL, WITHDRAWN = "shared result", "withdrawn"
A_DAY = 25                  # forms from one person in one day that go in
AGAIN = 60                  # of one kind of disc from one person that are kept. After that, only the latest are
KEPT = 250                  # results of one kind of disc that are kept. Older ones are only counted
COLLECTOR = os.environ.get("COLLECTOR") or None         # its address
FOR = "burnish-collector"   # whom the note from GitHub is for
WHO = re.compile(r"[0-9a-f]{16}")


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


def read(body):
    """The data in a form that someone has sent. Returns (data, what is wrong with it)."""
    found = re.search(r"^### Data\s+```json\s*\n(.*?)\n```", (body or "").replace("\r\n", "\n"), re.M | re.S)
    if not found:
        return None, "the field Data is empty or has been changed"
    try:
        data = json.loads(found.group(1))
    except (ValueError, RecursionError):
        return None, "what is in the field Data cannot be read"
    return data, shared.problem_with(data)


class Collector:
    """What Burnish has sent by itself. GitHub vouches for this workflow, so there is no password for it."""

    def __init__(self, address):
        self.address, self._note = address, None

    def _ask(self, method, query):
        if not self._note:
            ask = urllib.request.Request(f"{os.environ['ACTIONS_ID_TOKEN_REQUEST_URL']}&audience={FOR}", headers={
                "Authorization": f"Bearer {os.environ['ACTIONS_ID_TOKEN_REQUEST_TOKEN']}"})
            with urllib.request.urlopen(ask, timeout=30) as answer:
                self._note = json.load(answer)["value"]
        ask = urllib.request.Request(f"{self.address}?{query}", method=method,
                                     headers={"Authorization": f"Bearer {self._note}", "User-Agent": FOR})
        with urllib.request.urlopen(ask, timeout=60) as answer:
            return json.load(answer)

    def fetch(self, after):
        """Everything that waits, as [(number, data)]."""
        found, more = [], True
        while more:
            page = self._ask("GET", f"after={found[-1][0] if found else after}")
            found += [(r["n"], r["data"]) for r in page["results"]]
            more = page["more"] and page["results"]
        return found

    def forget(self, until):
        self._ask("DELETE", f"until={until}")


# --------------------------------------------------------------------------
# what is kept

def _name(*about):
    """The name of a file for this drive and kind of disc."""
    text = " ".join(str(a) for a in about if a)
    return re.sub(r"[^A-Za-z0-9+]+", "-", text).strip("-") + "-" + hashlib.sha256(text.encode()).hexdigest()[:6]


class Store:
    """The results in the branch, as {number of an issue: result} and {(drive, disc, code): {"results", "older"}}. For
    drives, disc and code are None. A result is {"by", "day", "data"}, where "by" tells people apart without naming
    them."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self.reports = {int(path.stem): json.loads(path.read_text("utf-8"))
                        for path in (self.folder / "reports").glob("*.json")}
        self.kinds, state = {}, self.folder / "state.json"
        for path in (self.folder / "kinds").glob("*.json"):
            kind = json.loads(path.read_text("utf-8"))
            self.kinds[tuple(kind.pop("about"))] = kind
        self.last = json.loads(state.read_text("utf-8"))["last"] if state.exists() else 0    # that was fetched

    def everything(self):
        return [*self.reports.values(), *(r for kind in self.kinds.values() for r in kind["results"])]

    def take(self, sent, today):
        """Go through what the collector had. Returns how many results went in."""
        known = {json.dumps([r["by"], r["data"]], sort_keys=True) for r in self.everything()}
        count = 0
        for number, data in sent:
            self.last = max(self.last, number)
            by = data.pop("by", None) if isinstance(data, dict) else None
            if not isinstance(by, str) or not WHO.fullmatch(by) or shared.problem_with(data):
                continue                                # there is nobody to tell
            result = {"by": by, "day": today, "data": data}
            if (key := json.dumps([by, data], sort_keys=True)) in known:
                continue
            known.add(key)
            about = (data["drive"], data["disc"], data["code"]) if data["test"] in ("disc", "tune", "burn") else \
                (data["drive"], None, None)
            self.kinds.setdefault(about, {"results": [], "older": []})["results"].append(result)
            count += 1
        for about in self.kinds:
            self._prune(about)
        return count

    def _prune(self, about):
        """Keep the latest results. What is older is counted, and then goes."""
        kind, seen, keep, gone = self.kinds[about], {}, [], []
        for result in reversed(kind["results"]):
            seen[result["by"]] = seen.get(result["by"], 0) + 1
            (keep if seen[result["by"]] <= AGAIN and len(keep) < KEPT else gone).append(result)
        if gone:
            kind["results"] = keep[::-1]
            if about[1]:
                kind["older"] = rank.counted(rank.ways_used([_as_test(r) for r in gone], kind["older"]))

    def write(self, today):
        """Make everything in the folder anew from these results. Without new ones, nothing changes. A rule can have
        become stricter since one went in. Then it is left out, but it stays in its file."""
        latest = max((r["day"] for r in self.everything()), default=today)
        good = [{**r["data"], "by": r["by"]} for r in self.everything() if not shared.problem_with(r["data"])]
        older = {about: kind["older"] for about, kind in self.kinds.items() if kind["older"]}
        data = shared.combine(good, older, COLLECTOR)
        text = json.dumps({**data, "updated": latest}, separators=(",", ":"))
        shared.readable(text)                  # Burnish has to be able to read it
        (self.folder / "burnish.json").write_text(text + "\n", "utf-8")
        (self.folder / "README.md").write_text(tables(data, latest), "utf-8")
        (self.folder / "state.json").write_text(json.dumps({"last": self.last}) + "\n", "utf-8")
        self._files("reports", {str(number): report for number, report in self.reports.items()})
        self._files("kinds", {_name(*about): {"about": about, **kind} for about, kind in self.kinds.items()})

    def _files(self, folder, wanted):
        place = self.folder / folder
        place.mkdir(exist_ok=True)
        for path in place.glob("*.json"):
            if path.stem not in wanted:
                path.unlink()
        for name, what in wanted.items():
            (place / f"{name}.json").write_text(json.dumps(what, separators=(",", ":")) + "\n", "utf-8")


def _as_test(result):
    return shared.as_test({**result["data"], "by": result["by"]})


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
                              "form: turn on Share Results Automatically in the Burnish menu."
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


def tables(data, day):
    """README.md of the branch: everything in burnish.json, for people."""
    names = {learn.model_of(d["drive"]): {key: switches.FEATURES[sign["is"]].name for key, sign in d["signs"].items()}
             for d in data["drives"] if d.get("signs")}

    def named(row, text):               # HyperTuning in place of switch A, once a drive like it has shown that
        return switches.translate(text, names.get(learn.model_of(row["drive"])))
    best = _table(("Disc", "Maker's code", "Drive", "The best way", "Error score", "Used", "Right", "And then"), (
        (k["disc"], _code(k["code"]), k["drive"], named(k, shared.in_short(k)), k["options"][0]["score"],
         f"{k['options'][0]['used']:,}", _checked(k["options"][0]),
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
    settings = _table(("Drive", "Made by", "Burns", "Buffer", "Burn switches", "Settings nobody has explained"), (
        (d["drive"], d["made_by"], ", ".join(d["burns"]), f"{d['buffer_kb']:,} KB" if d["buffer_kb"] else "",
         ", ".join(_switch(key, d["signs"].get(key)) for key in d["switches"]), ", ".join(d["not_known"]))
        for d in told))
    return f"""# What people have found with Burnish

{data["results"]:,} {"result" if data["results"] == 1 else "results"} so far, the last one from {day}. This is where
[Burnish]({shared.HOME}) looks when you burn a kind of disc for the first time. It reads
[burnish.json](burnish.json), and the tables below say the same for people.

Most of this comes straight from people's Macs, once they've said yes to that. A program checks it, puts discs
together that were burned alike, and works out which way is best.
[Here's how]({shared.HOME}/blob/main/docs/database.md#how-it-finds-the-best-way)

An error score of 0 is perfect, and 100 is about as much as a player should have to put up with. You can't compare
scores between drives, because each of them counts in its own way. It's all under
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
    today = time.strftime("%Y-%m-%d", time.gmtime())
    store, collector = Store(folder), Collector(COLLECTOR) if COLLECTOR else None
    sent = collector.fetch(store.last) if collector else []
    count = store.take(sent, today)
    gone = {issue["number"] for issue in issues(WITHDRAWN, "all")}
    waiting = [i for i in issues(LABEL, "open") if WITHDRAWN not in {label["name"] for label in i["labels"]}]
    fresh, refused = add(waiting, store.everything())
    store.reports = {n: r for n, r in {**store.reports, **fresh}.items() if n not in gone}
    store.write(today)
    git(folder, "add", "--all")
    if subprocess.run(["git", "-C", folder, "diff", "--cached", "--quiet"]).returncode:
        added = [f"{count} sent by Burnish"] * bool(count) + [f"#{n}" for n in fresh]
        git(folder, "-c", "user.name=github-actions[bot]",
            "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com", "commit", "--quiet",
            "--message", f"Shared results: {', '.join(added) or 'nothing new'}")
        git(folder, "push", "--quiet", "origin", "HEAD:database")
    if sent:                                    # only now is it safe here
        collector.forget(store.last)
    for number in fresh:                        # and only now is it true
        gh("issue", "comment", number, "--body", f"Thank you. This is in the [database]({shared.PAGE}) now, and "
           "Burnish fetches it within a day. If you want it taken out again, say so here.")
        gh("issue", "close", number, "--reason", "completed")
    for number, why in refused.items():
        gh("issue", "comment", number, "--body", why)
        gh("issue", "close", number, "--reason", "not planned")
    print(f"{count + len(fresh)} added, {len(sent) - count + len(refused)} not, {len(store.everything())} in all")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
