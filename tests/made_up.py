#!/usr/bin/env python3
"""Made-up scans for pictures of the app: two of each kind of disc, with the burns that they come from.
python3 made_up.py FOLDER (from the root of the repo)"""
import json, math, os, random, sys, time
sys.path.insert(0, os.path.join(os.getcwd(), "src"))
from burnish import report, scan
DVD, END, DRIVE = scan.KINDS["dvd"], 2289888, "ASUS SDRW-08D2S-U FAKE"
where = sys.argv[1]; os.makedirs(where, exist_ok=True)

def disc(kind, code, profile):
    return {"type": kind, "profile": profile, "kind": "dvd", "manufacturer_code": code, "blocks": END, "layers": 1, "disc_status": "complete"}

def save(when, about, first, second, how, most=12, seed=1):
    """first(share), second(share): how many errors of each kind there, on average."""
    luck, found, at, seconds = random.Random(seed), scan.Scan(DVD), 0, 0.0
    w = [luck.uniform(0, 6.28) for _ in range(4)]
    while at < END:
        s = at / END
        wave = 1 + 0.10 * math.sin(23 * s + w[0]) + 0.06 * math.sin(61 * s + w[1]) + 0.03 * math.sin(170 * s + w[2])
        m1, m2 = first(s) * wave / DVD.group, second(s) * wave
        a = max(0, round(luck.gauss(m1, 0.8 * math.sqrt(m1) + 0.2)))
        b = min(most, sum(luck.random() < m2 / 12 for _ in range(12)))
        found.samples.append((at, a, b, seconds))
        x = 1.83 + (4.11 - 1.83) * s ** 0.8
        at, seconds = at + 17, seconds + 17 / (x * DVD.sectors_1x)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.strptime(when, "%Y-%m-%dT%H:%M:%S"))
    begun = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.mktime(time.strptime(when, "%Y-%m-%dT%H:%M:%S")) - 1700))
    scan_file = os.path.join(where, f"burnish-quality-{stamp}")
    burn = {"format": 2, "test": "burn", "version": "0.14.0", "date": begun, "drive": DRIVE, "disc": about, "end": END, "simulated": False,
            "stopped": None, "summary": "Burned.", "erased": how[2] == "quickly erased", "was": how[2], "speed": {"requested_x": how[0], "offered_x": [4.0, 3.0]},
            "settings": how[1], "switches": [], "room": 2298496, "after": [{"test": "quality", "json": os.path.basename(scan_file) + ".json"}]}
    with open(os.path.join(where, "burnish-burn-" + begun.replace("-", "").replace(":", "").replace("T", "-") + ".json"), "w") as f:
        json.dump(burn, f)
    words = ", ".join([f"{how[0]:g}x", *how[1], how[2]] if how[2] else [f"{how[0]:g}x", *how[1]])
    record = {"format": 2, "test": "quality", "version": "0.14.0", "date": when, "drive": DRIVE, "end": END, "disc": about,
              "burned": {"file": "burnish-burn.json", "date": begun, "how": words}}
    report.judge(record, found, {"requested_x": 4.0, "mode": "CLV", "accepted": True})
    record["score"] = scan.score_of(found)
    report.save_scan(scan_file, record, found)
    print(when, words, record["grade"]["grade"], round(record["score"], 1), {k: record["stats"][k]["average"] for k in ("first", "second")})

def up(s, at=0.79, width=0.03):
    return 1 / (1 + math.exp(-(s - at) / width))
rw = disc("DVD-RW sequential", "SIMULATED", 0x14)
save("2026-12-27T17:32:11", rw, lambda s: 165 + 40 * (1 - s) + 190 * up(s), lambda s: 0.9 + 0.5 * (1 - s) + 5.5 * up(s), (4.0, [], "quickly erased"), seed=3)
save("2026-12-27T19:06:40", rw, lambda s: 96 + 25 * (1 - s) + 235 * up(s), lambda s: 0.75 + 0.4 * (1 - s) + 5.2 * up(s), (4.0, ["SmartBurn off"], "quickly erased"), seed=4)
r = disc("DVD+R", "SIMULATED-R05-001", 0x1B)
def patch(s, at, width, height): return height * math.exp(-((s - at) / width) ** 2)
save("2026-12-28T10:12:05", r, lambda s: 46 + 22 * s + patch(s, 0.31, 0.012, 60) + patch(s, 0.95, 0.02, 90), lambda s: 0.17 + patch(s, 0.31, 0.012, 1.3) + patch(s, 0.95, 0.02, 1.5), (8.0, [], ""), most=4, seed=5)
save("2026-12-28T11:20:37", r, lambda s: 27 + 11 * s + patch(s, 0.31, 0.012, 30) + patch(s, 0.95, 0.02, 45), lambda s: 0.07 + patch(s, 0.31, 0.012, 0.6) + patch(s, 0.95, 0.02, 0.8), (6.0, [], ""), most=3, seed=6)
