# Temporary: made-up results at real drive speeds, for pictures of the app
import math, os, random, sys
sys.path.insert(0, "src")
from pitglyph import VERSION, bench, cli, report, scan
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
          "speed": {"requested_x": 8, "mode": "CAV", "accepted": True, "text": cli._speed_text(8, True, True, stats["speed_x"])}}
print(record["grade"]); report.save_scan(os.path.join(out, "demo-quality"), record, scanned)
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
