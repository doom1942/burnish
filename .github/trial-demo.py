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
edit("src/burnish/pitburn.py", ("        left = (sectors - at) * mmc.SECTOR / 1e6 / mb_s\n", f"        left = (sectors - at) * mmc.SECTOR / 1e6 / mb_s * {PACE}\n"),
     ("    stats = writer.stats_of(result, disc[\"kind\"])\n", f"    stats = writer.stats_of(result, disc[\"kind\"])\n    for k in ('ready_s', 'write_s', 'close_s'):\n        stats[k] = round((stats[k] or 0) * {PACE}, 1)\n"))
edit("src/burnish/pitforge.py", ("        pace = min(3.0, max(1 / 3, passed / done)) if done > 60 else 1.0\n", "        pace = 1.0\n"))
edit("src/burnish/pitglyph.py", ("        left = (end - at) / pace if pace else None\n", f"        left = (end - at) / pace * {PACE} if pace else None\n"))
s = open("tests/fake_drive.c").read()
s = s.replace("{ 1, 1, 1.03, .98, 1.01, .97, 1.02 }", "{ 1, 1, 1.2, 1.12, .97, 1.0, .95 }")
open("tests/fake_drive.c", "w").write(s)
edit("app/Sources/Burnish/DiscTour.swift", ('''        var failures = await see("Get to know your drive")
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
