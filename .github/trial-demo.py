# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Temporary: makes the simulated drive and the times look like real ones, for pictures of the app."""
import re, sys
PACE = float(sys.argv[1])
def edit(path, *pairs):
    s = open(path).read()
    for old, new in pairs:
        assert s.count(old) == 1, (path, s.count(old), old[:80])
        s = s.replace(old, new)
    open(path, "w").write(s)
s = open("tests/fake_drive.c").read()
a = s.index("static int laser_errors("); b = s.index("static void count_errors(")
s = s[:a] + '''#include <math.h>
static int laser_errors(uint32_t at, uint32_t noise, uint32_t *first, uint32_t *second) {
    FILE *f = disc_file() ? fopen(how_file(), "rb") : NULL;
    int how = f && !fseek(f, (long)(at / 16), SEEK_SET) ? fgetc(f) : EOF;
    if (f) fclose(f);
    double a = (double)at / 2295104, hump = exp(-((a - .09) / .075) * ((a - .09) / .075));
    double slow = .5 + .5 * sin(a * 37) * sin(a * 11 + 2 + which_number()), e;
    if (how == EOF || !how) e = 32 + 20 * hump + 4 * slow + 5 * exp(-((a - .99) / .05) * ((a - .99) / .05));
    else {
        static const double luck[] = { 1, 1, 1.03, .98, 1.01, .97, 1.02 };
        double far = a > .6 ? a - .6 : 0;
        e = 11.6 + 5.5 * hump + 1.6 * a * a + 1.4 * slow;
        e *= (how & 15) == 6 ? .82 + 3.4 * pow(far, 1.15) : (how & 15) == 2 ? 1.5 - .15 * a : 1;
        if (how & 16) e *= .86;
        if (how & 32) e *= 1.28;
        e *= luck[which_number() % 7];
    }
    *first = (uint32_t)(e * (0.7 + 0.6 * (noise & 63) / 63) + 0.5);
    *second = e / 60 * 256 > (noise * 37 & 255);
    return 1;
}
''' + s[b:]
old = '''        if (!f || fseek(f, (long)lba * 2048, SEEK_SET) || fwrite(d, 2048, count, f) != count || fclose(f))
            return check_condition(sense, 3, 0x0C, 0);
'''
assert s.count(old) == 1
s = s.replace(old, '''        static const uint8_t nothing[2048];
        int empty = 1;
        for (uint32_t i = 0; i < count && empty; i++) empty = !memcmp(d + i * 2048, nothing, 2048);
        if (!f) return check_condition(sense, 3, 0x0C, 0);
        if (empty) ftruncate(fileno(f), (off_t)(lba + count) * 2048);
        else if (fseek(f, (long)lba * 2048, SEEK_SET) || fwrite(d, 2048, count, f) != count) return check_condition(sense, 3, 0x0C, 0);
        fclose(f);
''')
open("tests/fake_drive.c", "w").write(s)
edit("src/burnish/pitburn.py", ("        left = (sectors - at) * mmc.SECTOR / 1e6 / mb_s\n", "        left = minutes_left(at, sectors, check.now if check else parts[0][2])\n"),
     ("    stats = writer.stats_of(result, disc[\"kind\"])\n", """    stats = writer.stats_of(result, disc["kind"])
    stats.update(ready_s=21.0, write_s=round(minutes_left(0, sectors, parts[0][2]), 1), close_s=34.0)
"""),
     ("def _write(args, out, drive, session, what, disc, sectors, parts, way, plan):\n", """def speed_at(sector, asked):
    return min(asked or 6, 3.35 * math.sqrt(576 + sector / 2295104 * 2788) / 24)


def minutes_left(at, sectors, asked):
    step = 4096
    return sum(step * 2048 / 1385000 / speed_at(s, asked) for s in range(at, sectors, step))


def _write(args, out, drive, session, what, disc, sectors, parts, way, plan):
"""),
     ("import argparse\n", "import argparse\nimport math\n"),
     ("        at, recent = running.written, running.steps[-20:]\n", """        at, recent = running.written, running.steps[-20:]
        if picture:
            picture.asked, picture.stops = (check.now if check else parts[0][2]), checks
"""))
p = open("src/burnish/picture.py").read()
line = "self.rate[column] = round(total[0] * mmc.SECTOR / total[1] / 1e6, 2)\n"
one, two, three = p.split(line)
def lines(before, text):
    room = before[before.rindex("\n") + 1:]
    return ("\n" + room).join(text.strip().split("\n")) + "\n"
p = one + lines(one, """
import random
from .pitburn import speed_at
self.rate[column] = round(1.385 * speed_at(sector, 99) * (1 + random.Random(column).gauss(0, .006)), 2)
""") + two + lines(two, """
import random
from .pitburn import speed_at
luck = random.Random(column)
near = any(0 <= column - stop * 720 // self.end < 2 for stop in self.stops)
self.rate[column] = round(1.385 * speed_at(sector, self.asked) * (.62 if near else 1) * (1 + luck.gauss(0, .008)), 2)
level = round((70 if near else 90) + 5 * luck.random(), 1)
""") + three
assert p.count("        self.rate, self.buffer = {}, {}\n") == 1
p = p.replace("        self.rate, self.buffer = {}, {}\n", "        self.rate, self.buffer, self.asked, self.stops = {}, {}, None, []\n")
open("src/burnish/picture.py", "w").write(p)
edit("src/burnish/pitforge.py", ("        pace = min(3.0, max(1 / 3, passed / done)) if done > 60 else 1.0\n", "        pace = 1.0\n"))
edit("src/burnish/pitglyph.py", ("        left = (end - at) / pace if pace else None\n", f"        left = (end - at) / pace * {PACE} if pace else None\n"))
s = open("tests/fake_drive.c").read()
s = s.replace("{ 1, 1, 1.03, .98, 1.01, .97, 1.02 }", "{ 1, 1, 1.2, 1.12, .97, 1.0, .95 }")
open("tests/fake_drive.c", "w").write(s)
edit("app/Sources/Burnish/DiscTour.swift", ("for number in 1...2 {", "for number in 1...3 {"), ("if number == 1 { failures += press", "if number < 3 { failures += press"), ('''        var failures = await see("Get to know your drive")
''', '''        if let what = ProcessInfo.processInfo.environment["BURNISH_DEMO"] {
            if what == "old" {
                _ = await see("How good is it?")
                _ = press("Count the errors")
                _ = await Tour.wait(seconds: 180) { model.running == nil && model.results[.quality]?.report != nil }
                _ = await Tour.wait(seconds: 20) { model.plan.disc != nil }
                await Tour.picture("d old", folder)
            } else {
                _ = await Tour.wait(seconds: 20) { model.discs.count > 5 }
                model.showsAll = true
                await Tour.picture("d list", folder, wait: 2)
            }
            return []
        }
        var failures = await see("Get to know your drive")
'''))
