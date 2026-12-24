# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
# Temporary: made-up results at real drive speeds, for pictures of the app
import math, os, random, sys
sys.path.insert(0, "src")
from burnish import VERSION, bench, pitburn, pitglyph, report, scan
rng, out, end = random.Random(11), sys.argv[1], 2290432
os.makedirs(out, exist_ok=True)
DVD = scan.KINDS["dvd"]
disc = {"type": "DVD-R sequential", "kind": "dvd", "profile": 0x11, "manufacturer_code": "SIMULATED", "blocks": end, "layers": 1,
        "book_type": "DVD-R", "disc_status": "complete"}
name = "ASUS SDRW-08D2S-U FAKE"
def speed(sector, top): return top * math.sqrt(576 + sector / end * 2788) / 58
def bump(at, centre, width): return math.exp(-((at - centre) / width) ** 2)
t, samples = 0, []
for s in range(1, end - 15, 17):
    at = s / end
    level = 1.6 + 1.2 * at + 9 * max(0, at - .72) ** 1.4 * 4 + 5 * bump(at, .31, .012) + 13 * bump(at, .965, .02) + 1.2 * math.sin(at * 60) ** 2
    pie = max(0, int(rng.gauss(level, math.sqrt(level) * .9)))
    risk = .012 + .10 * max(0, at - .75) + .35 * bump(at, .31, .012) + .5 * bump(at, .965, .02)
    pif = sum(rng.random() < risk for _ in range(4))
    t += 17 / (speed(s, 8.05) * (1 + rng.gauss(0, .012)) * DVD.sectors_1x)
    samples.append((s, pie, pif, t))
scanned = scan.Scan.load(DVD, samples)
stats = scan.statistics_of(scanned)
record = {"format": 2, "test": "quality", "version": VERSION, "date": "2026-12-22T14:21:44", "drive": name, "disc": disc, "end": end,
          "driver": "Lite-On / MediaTek", "stats": stats, "grade": scan.grade_of(DVD, stats),
          "speed": {"requested_x": 8, "mode": "CAV", "accepted": True, "text": pitglyph._speed_text(8, True, True, stats["speed_x"])}}
from burnish import auto
curve = scan.Curve(DVD, end); curve.add(samples)
record.update(score=scan.score_of(scanned), curve=curve.scores()); record["advice"] = auto.advice(stats, record["score"])
print(record["score"], record["advice"]["title"]); report.save_scan(os.path.join(out, "demo-quality"), record, scanned)
def steps(kind):
    rows = []
    for s in range(0, end, 512):
        v, state = speed(s, 8.3) * (1 + rng.gauss(0, .008)), "good"
        if rng.random() < .004: v *= rng.uniform(.6, .85)
        if kind == "surface":
            mb = s // 512
            if 2236 <= mb < 2262: v *= .3
            if mb in (2243, 2249): v, state = v * .3, "recovered"
            if mb in (1501, 1502, 1503, 3320): v, state = v * .1, "bad"
        rows.append([s, 512, 512 / (v * DVD.sectors_1x), state])
    r = bench.Transfer(); r.steps, r.cpu = rows, [2.8]
    r.bad = [x for x in rows if x[3] == "bad"] * 3; r.recovered = [1, 2]
    bench.mark_slow(r)
    return r, bench.transfer_stats(r, DVD.sectors_1x)
for kind in ("benchmark", "surface"):
    r, stats = steps(kind)
    record = {"format": 2, "test": kind, "version": VERSION, "date": "2026-12-22T14:02:11", "drive": name, "disc": disc, "end": end,
              "reader": "SCSI commands", "transfer": stats, "stopped": None, "summary": bench.transfer_summary(stats),
              "speed": {"text": "the drive's own choice"}}
    seeks = {}
    if kind == "benchmark":
        def ms(a, b): return 74 + 135 * (abs(a - b) / end) ** .9 + rng.random() * 14 + (rng.expovariate(1 / 60) if rng.random() < .04 else 0)
        here, seeks = rng.randrange(end), {"random": [], "third": [], "full": []}
        for _ in range(1000):
            to = rng.randrange(end); seeks["random"].append((here, to, ms(here, to))); here = to
        for _ in range(200):
            a = rng.randrange(end * 2 // 3); seeks["third"].append((a, a + end // 3, ms(a, a + end // 3)))
            a, b = rng.randrange(end // 100), end - 1 - rng.randrange(end // 100); seeks["full"].append((a, b, ms(a, b)))
        record.update(seek=bench.seek_stats(seeks), burst={"burst_mb_s": 21.6, "block_kb": 64, "reads": 200, "cache_repeats_kb": 1024, "sizes": []},
                      spin={"spin_up_s": 2.4, "spin_down_s": 1.2})
    else:
        record["verdict"] = bench.surface_verdict(stats)
    report.save_benchmark(os.path.join(out, "demo-" + kind), record, r.steps, seeks)
# A test burn of a DVD+R, a burn at the best speed that checks itself, and a blank disc
from burnish import blank, forge, learn, writer
plus = {"type": "DVD+R", "kind": "dvd", "profile": 0x1B, "manufacturer_code": "FAKEDISC-R01-001", "disc_status": "blank", "layers": 1}
ways = forge.ways_to_try([(8.0, 11080), (6.0, 8310), (4.0, 5540), (3.0, 4155)])
stripes = []
for s in forge.plan(2295104, ways):
    at = (s.offset + s.sectors * .6) / 2295104
    level = 30 + 9 * bump(at, .1, .12) + 14 * max(0, at - .6)
    level *= {8: .74 + 2.6 * max(0, at - .5) ** 1.2 * 2.6, 6: 1, 4: 1.32, 3: 1.62}[s.way.x] * math.exp(rng.gauss(0, .1))
    pie, pif = level * 2.0, level / 100 * .29
    stripes.append({"way": ways.index(s.way), "start": s.offset, "sectors": s.sectors, "at": round(at, 4), "score": round(pie / 2.8 + 100 * pif, 1),
                    "real_x": round(min(s.way.x, 3.35 + 4.8 * at), 2), "unreadable": 0, "pi_errors": {"average": round(pie, 1), "max": round(pie * 1.7)},
                    "pi_failures": {"average": round(pif, 2), "max": 2 + int(pif * 4)}})
record = {"format": 2, "test": "tune", "version": VERSION, "date": "2026-12-23T10:41:15", "drive": name, "disc": plus, "end": 2295104,
          "ways": [{"x": w.x, "kbps": w.kbps, "switches": [], "name": w.name} for w in ways], "stripes": stripes, "notes": [], "failed": None, "stopped": None}
record["learned"] = learn.work_out([record]); record["verdict"] = record["learned"]["verdict"]
recipe = [[round(share * 2295104) // 16 * 16, x] for share, x in record["learned"]["best"]["recipe"]]
print(record["verdict"], recipe); report.save_tune(os.path.join(out, "burnish-tune-20261223-104115"), record)
rw = {**plus, "book_type": "DVD-ROM"}
sectors, result = 2289664, writer.Burn()
at, result.ready_seconds, result.close_seconds = 512, 24.6, 31.2
pauses = {int(x * sectors) // 512 * 512: s for x, s in ((.031, .7), (.108, .7), (.236, 1.9), (.402, .7), (.57, .7), (.731, .7), (.88, .7))}
while at < sectors:
    n = min(512, sectors - at)
    asked = [x for start, x in recipe if start <= at][-1]
    v = min(asked, 8.1 * math.sqrt(576 + at / 2295104 * 2788) / 58) * (1 + rng.gauss(0, .006))
    seconds = n * 2048 / 1385000 / v + pauses.get(at, 0)
    level = 92 - 6 * rng.random() - (25 * rng.random() if at in pauses else 0)
    result.steps.append([at, n, seconds, round(level, 1)]); at += n
    if at - n in pauses: result.pauses.append([at - n, pauses[at - n]])
result.written = sectors
stats = writer.stats_of(result, "dvd")
record = {"format": 2, "test": "burn", "version": VERSION, "date": "2026-12-23T10:12:08", "drive": name, "disc": rw, "end": sectors,
          "simulated": False, "erased": False, "image": {"name": "holiday.iso", "size": sectors * 2048, "label": "HOLIDAY"},
          "burn": stats, "pauses": result.pauses, "stopped": None, "settings": ["the drive was warmed up first", "checks itself on the way"], "after": [
              {"test": "verify", "json": "x.json", "html": "x.html", "title": "Identical",
               "reason": "Every byte on the disc is what it should be. Everything was read at the first try."},
              {"test": "quality", "json": "y.json", "html": "y.html", "title": "Good",
               "reason": "PI errors peak at 88 against a limit of 280, and PI failures peak at 3 against 4."}],
          "warm_up": {"minutes": 10, "how": "by following the groove of the blank disc"},
          "speed": {"requested_x": recipe[0][1], "offered_x": [8.0, 6.0, 4.0, 3.0], "parts": recipe,
                    "text": pitburn._write_speed_text([(start, 0, x) for start, x in recipe], stats)}}
from burnish import careful
check = careful.Check.__new__(careful.Check)
check.guard = careful.Guard([(8.0, 11080), (6.0, 8310), (4.0, 5540), (3.0, 4155)], [(start, 0, x) for start, x in recipe])
check.notes, check.found = [], []
start = 0
for stop in careful.stops_for(sectors):
    a = stop / 2295104
    score = round((31 + 9 * bump(a, .1, .12) + 12 * max(0, a - .6)) * math.exp(rng.gauss(0, .07)), 1)
    check.found.append({"start": start, "until": stop, "x": [x for begin, x in recipe if begin <= start][-1], "score": score}); start = stop
record["careful"] = {"checks": check.found, "notes": [], "summary": check.summary()}
record["summary"] = pitburn._burn_summary(record); print(record["summary"])
report.save_burn(os.path.join(out, "demo-burn"), record, result.steps)
samples, t = [], 0
for i in range(560):
    s = i * 4096
    a = s / 2295104
    t += .8
    samples.append((s, round(17 + 21 * a ** 2 + 3 * math.sin(a * 21) + rng.gauss(0, 1.1) + 9 * bump(a, .62, .015)),
                    round(23 + 11 * a + 2 * math.sin(a * 13 + 1) + rng.gauss(0, .8) + 5 * bump(a, .62, .02)), t))
stats = blank.statistics_of(samples, 2295104)
record = {"format": 2, "test": "blank", "version": VERSION, "date": "2026-12-23T10:03:51", "drive": name,
          "disc": {**rw, "type": "DVD+R", "profile": 0x1B}, "end": 2295104, "write_speeds_x": [8.0, 6.0, 4.0, 3.0], "driver": "Lite-On / MediaTek",
          "stopped": None, "blank": stats, "speed": {"requested_x": 8.0, "text": "8x"}, "summary": blank.summary_of(stats)}
print(record["summary"]); report.save_blank(os.path.join(out, "demo-blank"), record, samples)

# A warm-up test, much like the one time that this was seen on a real drive
from burnish import warmth
burns = []
for what in warmth.ORDER:
    level, places = {"rest": 1.0, "work": .62, "warm-up": .64}[what] * math.exp(rng.gauss(0, .03)), []
    for n in range(12):
        at = (n + .5) / 12
        score = (118 + 85 * bump(at, .55, .22) * (1 if what == "rest" else .35) - 24 * at) * level * math.exp(rng.gauss(0, .035))
        places.append({"at": round(at, 4), "score": round(score, 1), "unreadable": 0})
    burns.append({"after": what, "ready_s": 21.4, "places": places, "score": round(sum(p["score"] for p in places) / 12, 1)})
rw = {"type": "DVD-RW sequential", "kind": "dvd", "profile": 0x14, "manufacturer_code": "SIMULATED", "disc_status": "blank", "layers": 1, "blocks": 0}
record = {"format": 2, "test": "warmth", "version": VERSION, "date": "2026-12-23T13:20:09", "drive": name, "disc": rw, "end": warmth.SIZE,
          "x": 4.0, "kbps": 5540, "rest": 30, "minutes": 10, "order": list(warmth.ORDER), "burns": burns, "stopped": None,
          "how": "by following the groove of the blank disc"}
record["learned"] = warmth.work_out(burns); record["verdict"] = record["learned"]["verdict"]
print(record["verdict"]); report.save_warmth(os.path.join(out, "burnish-warmth-20261223-132009"), record)
