"""Temporary: sends results to the collector as Burnish does, and fetches them as the Database workflow does."""
import json, os, sys, tempfile, urllib.error, urllib.request
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]
import test_shared as t
from burnish import shared
HERE = "http://127.0.0.1:8787/results"
collector = t.database.Collector(HERE)
def check(what, got, wanted):
    print("ok" if got == wanted else "WRONG", what, got if got == wanted else f"{got} and not {wanted}", flush=True)
    if got != wanted: sys.exit(1)
def ask(method, headers=(), body=None, query=""):
    try:
        with urllib.request.urlopen(urllib.request.Request(HERE + query, method=method, data=body, headers=dict(headers)), timeout=30) as a: return a.status
    except urllib.error.HTTPError as e: return e.code
if sys.argv[1] == "main":
    check("a result", shared._post(HERE, {"by": "ab" * 8, **t.made()}), 202)
    check("a longer one", shared._post(HERE, {"by": "cd" * 8, **t.tune()}), 202)
    check("nonsense", shared._post(HERE, {"test": "something"}), 400)
    check("too much", shared._post(HERE, {"test": "disc", "more": "x" * 20000}), 413)
    check("without a note", ask("GET"), 403)
    check("with a wrong note", ask("GET", {"Authorization": "Bearer a.b.c"}), 403)
    try: collector.fetch(0); check("a note of another workflow", "taken", "refused")
    except urllib.error.HTTPError as e: check("a note of another workflow", e.code, 403)
if sys.argv[1] == "here":
    check("a drive check", shared._post(HERE, {"by": "ab" * 8, **t.checked()}), 202)
    got = collector.fetch(0)
    check("what waits", [(n, d["test"], d["by"]) for n, d in got], [(1, "disc", "ab" * 8), (2, "tune", "cd" * 8), (3, "check", "ab" * 8)])
    check("nothing was changed on the way", got[0][1], {"by": "ab" * 8, **t.made()})
    folder = tempfile.mkdtemp()
    store = t.database.Store(folder)
    check("what goes in", store.take(got, "2026-12-24"), 3)
    store.write("2026-12-24")
    print(json.loads(Path(folder, "burnish.json").read_text())["kinds"][0]["options"])
    collector.forget(store.last)
    check("afterwards", collector.fetch(0), [])
    check("the next one gets a new number", (shared._post(HERE, {"by": "ab" * 8, **t.made(seed=2)}), [n for n, _d in collector.fetch(0)]), (202, [4]))
    answers = [shared._post(HERE, {"by": "ab" * 8, **t.made(seed=n)}) for n in range(60)]
    print("one address", answers); check("one address in an hour", (answers[-1], 25 < answers.count(202) <= 40), (429, True))
