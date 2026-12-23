#!/usr/bin/env python3
# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Adds results that people have shared to the database. The Database workflow runs it.

A shared result is an issue with the label "shared result". What is in it comes from anyone
on the internet, so it is only ever read as data, and shared.problem_with() decides whether
it can stay. Each one becomes a file in the folder "reports" of the branch "database". From
those, burnish.json and the tables in README.md are made anew.

  database.py FOLDER      FOLDER is a checkout of the branch "database"
"""

import json
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from burnish import shared, switches

LABEL, HELD, WITHDRAWN = "shared result", "needs a look", "withdrawn"
A_DAY = 25                  # results from one person that go in by themselves in one day
AGAIN = 60                  # test burns or burns of the same kind that count at most, for each person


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


def saved(folder):
    """Every result in the database, as {number of its issue: what was shared}. "by" tells people
    apart without naming them."""
    return {int(path.stem): json.loads(path.read_text("utf-8")) for path in (folder / "reports").glob("*.json")}


def add(waiting, reports):
    """Go through the issues that are waiting. Returns the new results, and what to say about
    each issue that does not go in: {number: (what, whether that settles it)}."""
    fresh, refused = {}, {}
    for issue in waiting:
        number, by = issue["number"], issue["author"].get("id") or issue["author"]["login"]
        data, problem = read(issue["body"])
        everything = [*reports.values(), *fresh.values()]
        mine = [r for r in everything if r["by"] == by]
        if problem:
            refused[number] = f"This could not go into the database by itself: {problem}.", False
        elif any(r["data"] == data for r in everything):
            refused[number] = "This result is already in the database, so there is nothing to add.", True
        elif sum(r["day"] == issue["createdAt"][:10] for r in mine) >= A_DAY:
            refused[number] = f"That makes more than {A_DAY} results in one day, so this one waits for a person.", False
        elif sum(_same_kind(r["data"], data) for r in mine) >= AGAIN:
            refused[number] = "There are many of your results about this kind of disc already, so this one waits " \
                              "for a person.", False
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


def tables(data, today):
    """README.md of the branch: everything in burnish.json, for people."""
    best = _table(("Disc", "Maker's code", "Drive", "Burns best at", "Error score", "Test burns"), (
        (k["disc"], _code(k["code"]), k["drive"], shared.in_short(k),
         next((f"{w['score']:.0f}" for w in k["ways"] if w["x"] == k["best"]["x"] and not w["switches"]), ""),
         k["tests"]) for k in data["kinds"]))
    burns = _table(("Disc", "Maker's code", "Drive", "Speed", "Error score", "Burns"), (
        (b["disc"], _code(b["code"]), b["drive"], _speed(b),
         f"{b['score']:.0f}" + (f" ({b['best']:.0f} to {b['worst']:.0f})" if b["burns"] > 1 else ""), b["burns"])
        for b in data["burns"]))
    names = [n for n in shared.CHECKS[2:] if any(n in d["works"] for d in data["drives"])]
    drives = _table(("Drive", "Connection", "Error counts by", *names, "Warming up", "Checks"), (
        (d["drive"], ", ".join(d["connections"]), d["counts"],
         *(_works(d["works"].get(n)) for n in names),
         "" if not d["warm_up"] else "helps" if d["warm_up"]["helps"] else "does not help", d["checks"])
        for d in data["drives"]))
    return f"""# What people have found with Burnish

{data["results"]:,} {"result" if data["results"] == 1 else "results"}, last updated on {today}. Burnish fetches
[burnish.json](burnish.json) and goes by it, unless you have made a test burn of your own.

**To add yours**, press Share in Burnish and submit the form that opens. A program checks it and
adds it, and these tables are made anew. [How it works]({shared.HOME}/blob/main/docs/database.md)

The error score is 0 for a perfect disc. 100 is about as much as a player should have to cope with. Scores
from different drives cannot be compared, because every drive counts in its own way. All of this is under
[the same licence]({shared.HOME}/blob/main/LICENSE) as Burnish.

## The best way to burn

{best if data["kinds"] else "Nobody has shared a test burn yet."}

## How burns came out

{burns if data["burns"] else "Nobody has shared a burn yet."}

## Drives

{drives if data["drives"] else "Nobody has shared a drive check yet."}
"""


def _speed(b):
    speed = "a recipe" if b["recipe"] else f"{b['x']:g}x" if b["x"] else ""
    return speed + (f" with {switches.in_words(switches.named(b['switches'].split(',')))}" if b["switches"] else "")


def _works(count):
    if not count or not sum(count):
        return ""
    yes, no = count
    return "yes" if not no else "no" if not yes else f"{yes} of {yes + no}"


def build(folder, reports, today):
    """Make everything in the folder anew from these results. A rule can have become stricter
    since one went in. Then it is left out, but its file stays."""
    data = shared.combine([r["data"] for _number, r in sorted(reports.items()) if not shared.problem_with(r["data"])])
    text = json.dumps({**data, "updated": today}, separators=(",", ":"))
    shared.readable(text)                      # Burnish has to be able to read it
    (folder / "burnish.json").write_text(text + "\n", "utf-8")
    (folder / "README.md").write_text(tables(data, today), "utf-8")
    place = folder / "reports"
    place.mkdir(exist_ok=True)
    for path in place.glob("*.json"):
        if int(path.stem) not in reports:
            path.unlink()
    for number, report in reports.items():
        (place / f"{number}.json").write_text(json.dumps(report, separators=(",", ":")) + "\n", "utf-8")


# --------------------------------------------------------------------------

def git(folder, *args):
    subprocess.run(["git", "-C", folder, *args], check=True)


def main(folder):
    today = time.strftime("%Y-%m-%d", time.gmtime())
    reports = saved(folder)
    gone = {issue["number"] for issue in issues(WITHDRAWN, "all")}
    waiting = [i for i in issues(LABEL, "open") if not {label["name"] for label in i["labels"]} & {HELD, WITHDRAWN}]
    fresh, refused = add(waiting, reports)
    reports = {n: r for n, r in {**reports, **fresh}.items() if n not in gone}
    build(folder, reports, today)
    git(folder, "add", "--all")
    if subprocess.run(["git", "-C", folder, "diff", "--cached", "--quiet"]).returncode:
        added = ", ".join(f"#{n}" for n in fresh) or "nothing new"
        git(folder, "-c", "user.name=github-actions[bot]",
            "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com", "commit", "--quiet",
            "--message", f"Shared results: {added}")
        git(folder, "push", "--quiet", "origin", "HEAD:database")
    for number in fresh:                        # only now is it true
        gh("issue", "comment", number, "--body", f"Thank you. This is in the [database]({shared.PAGE}) now, and "
           "Burnish fetches it within a day. If you want it taken out again, say so here.")
        gh("issue", "close", number, "--reason", "completed")
    for number, (why, settled) in refused.items():
        gh("issue", "comment", number, "--body", why + ("" if settled else " Someone will have a look."))
        if settled:
            gh("issue", "close", number, "--reason", "not planned")
        else:
            gh("issue", "edit", number, "--add-label", HELD)
    print(f"{len(fresh)} added, {len(refused)} not, {len(reports)} in all")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
