"""Makes a database for the picture in the documents: many people with the simulated drive and its simulated DVD+R."""
import json, math, random, sys
root, out = sys.argv[1], sys.argv[2]
sys.path.insert(0, root + "/src")
from burnish import shared, rank
luck, ROOM, DRIVE = random.Random(5), 2295104, "ASUS SDRW-08D2S-U FAKE"
def errors(x, a):
    hump, far = math.exp(-((a - .09) / .075) ** 2), max(0, a - .6)
    e = 11.6 + 5.5 * hump + 1.6 * a * a + .7
    return e * {8: .8 + 1.5 * max(0, a - .28) ** 1.1, 6: .82 + 3.4 * far ** 1.15, 4: 1, 3: 1.12}[x] * 4.05 * .86
def disc(parts, by, day, verified=True, tries=0.0):
    level, stripes, real, speeds = math.exp(luck.gauss(0, .13)), [], [], []
    for n in range(16):
        a = (n + .5) / 16
        x = [v for start, v in parts if start <= a][-1]
        if luck.random() < tries: x = luck.choice([8, 6, 4, 3])
        if x not in speeds: speeds.append(x)
        if not real or real[-1][1] != x: real.append([round(1000 * n / 16), float(x)])
        stripes.append([speeds.index(x), round(1000 * a), round(level * errors(x, a) * math.exp(luck.gauss(0, .08))), round(10 * min(x, 3.4 + 5 * a))])
    return {"by": f"{by:03x}", "burnish": "0.12.0", "test": "disc", "date": day, "drive": DRIVE, "disc": "DVD+R", "code": "FAKEDISC-R01-001",
            "sectors": ROOM - luck.randrange(250000), "failed": None, "ways": [[float(x), ""] for x in speeds], "stripes": stripes, "room": ROOM,
            "score": round(sum(s[2] for s in stripes) / 16, 1), "parts": real, "verified": verified, "warm_up": 10, "auto": True}
reports = []
for n in range(233):
    kind = luck.random()
    way = [(0, 6), (luck.gauss(.7, .03), 4)] if kind < .84 else [(0, 6)] if kind < .92 else [(0, 4)] if kind < .97 else [(0, 8)]
    reports.append(disc(way, luck.randrange(43), f"2026-12-{1 + n % 23:02}", n not in (31, 144), .05 if len(way) > 1 else 0))
for r in reports: assert not shared.problem_with({k: v for k, v in r.items() if k != "by"}), r
data = {**shared.combine(reports), "updated": "2026-12-23"}
json.dump(data, open(out, "w"))
for o in data["kinds"][0]["options"]: print(o["name"], "|", rank.in_brief(o), "|", rank.backing(o), "| +", o["more"])
