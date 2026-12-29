/*
 * Copyright 2026 Lance D'Souza
 * Licensed under the Apache License, Version 2.0. See LICENSE.
 * SPDX-License-Identifier: Apache-2.0
 */
/*
 * A pretend optical drive for testing macscsi without hardware.
 *
 * Link this with src/macscsi.c instead of the IOKit framework (see "make
 * test"). It implements the few IOKit calls macscsi makes, applies the same
 * rules as Apple's plug-in about which interfaces exist, and answers commands
 * like a Lite-On-built USB DVD writer holding a finalised DVD-RW.
 *
 * FAKE_MAKER chooses whose way of reporting errors the drive uses: plextor, benq,
 * nec, asus, pioneer or lg. Unset means Lite-On's, and older is a Lite-On that
 * wants its older commands for CDs. plextor is a PX-716. plextor760 is a PX-760, which does not
 * count errors here, but makes write strategies when it is asked to.
 * FAKE_DISC chooses the disc: dvd (default, a DVD-RW), dvd-r, dvd-rdl, dvd+r, dvd+rw,
 * dvd+rdl, cd (a CD-R), cdaudio, cdrw or bd.
 * FAKE_BLOCKS sets its size in 2048-byte sectors (default 65536).
 * FAKE_DRIVE selects a fault:
 *   plain    rejects the Lite-On/MediaTek error-count command
 *   silent   never answers that command
 *   slow     never answers for one patch, as if it retried it for too long
 *   stuck    stops advancing part-way through a scan
 *   scratch  has an unreadable patch half-way across the disc
 *   weak     the same patch can be read, but only at 2x or slower
 *   mounted  the disc is mounted, so exclusive access is refused
 *   denied   macOS privacy settings block the drive
 *   empty    no disc
 *   blank    a blank disc
 *   breaks   stops taking data a quarter of the way through a burn
 *   flips    hands out one byte in the middle of the disc wrongly
 *   runout   a CD with two sectors at its end that cannot be read
 *   damaged  a disc whose last session is "reserved/damaged"
 *   sessions a disc that was written in two goes
 *   guarded  a disc with copy protection
 *   stays    the drive says that it opens, but the disc stays in
 *   quick    a blank DVD-RW that was only erased quickly
 *   closed   error counts only work once the disc is finished
 *   gaps     leaves a gap wherever a DVD+R pauses
 *   stubborn will not change its burn switches once a burn has begun
 *   earnest  has no test mode for writing, and does not say so when it is asked for
 *   fooled   takes a disc for a burned one after a burn with its laser on low, until it looks at it afresh
 *   convinced  the same, until the disc is erased
 *   secret   has a page of settings that nobody knows
 *   one      hands out its pages of settings one by one, and not all at once
 *   deaf     says yes to a change of its own settings, but stays as it is
 *   free     plays DVDs from every region
 *   two      two identical drives are connected
 * FAKE_DISC_FILE names the file that holds what is on a rewritable or writable
 * disc. Without the file the disc is blank. Burning writes to it and erasing
 * removes it. In a simulated burn it must not change. The drive is strict: it has to be
 * told what is coming in the way that kind of disc needs, then get every sector once and
 * in order, and be told that it is over. Until then a file ending in .open is next to it.
 * A blank disc also has focus and tracking errors, for the makers whose drives can say so.
 * After the drive has opened, FAKE_NEXT says that somebody puts in another disc. What is on
 * that is in a file with .2 at the end of its name, and then .3 and so on. With 1 it is of the same
 * kind, and only for the program that opened the drive. Otherwise it is the kind of all later ones,
 * as in FAKE_DISC. Which one is in the drive is then kept in a file ending in .number.
 * FAKE_LASER makes the errors on a burned disc depend on how it was burned: at 6x they climb
 * towards the edge, at 2x there are more everywhere, at 1x even more, and 4x is best. Set to a, burn switch A
 * also halves them. Set to turns, 6x is much better than 4x up to halfway and worse after that.
 * Set to cold, there are more if the disc stood still for a while before the burn, and the drive
 * has not done anything since. Set to own, there are fewer if a Plextor uses its own strategies.
 * With smart after any of these, as in "turns,smart", there are a third fewer with SmartBurn off.
 * What was burned how is kept in a file ending in .how.
 * FAKE_SIGNS says what burn switches A, B and C do, with a letter for each: h is HyperTuning, which takes the
 * laser longer to set, o is Online HyperTuning, which stops a burn now and then, and s is OverSpeed, which offers
 * a faster speed. Any other letter is a switch that does nothing. FAKE_LASER_PACE is like FAKE_PACE, only for that.
 * FAKE_CLOCK names a file. Then the drive only adds the seconds for its laser and for burning to those in there, and
 * takes no time over them.
 * FAKE_OWN names a file where a Plextor keeps those strategies. Without it, it has two.
 * FAKE_KEPT names a file where a drive keeps its region, and a Plextor or a Pioneer its own settings.
 * FAKE_DEGREES is how warm it says that it is. Without it, it does not know that question, as is usual.
 * FAKE_SPEEDS are the speeds that it lists, such as 4,3, in place of 6x, 4x and 2x.
 * FAKE_SLOWER are those that it does not list, but goes along with, such as 2,1. Asked for any other, it takes the next
 * slower one that it has. FAKE_SPEEDS_UP is after how many MB it leaves such a speed for the slowest one on its list.
 * FAKE_TRACK accepts 2x only on a request covering just the reserved track.
 * FAKE_MATCHED lets it burn at 2x only with an exact request at the same read and write speed.
 * FAKE_STEP is where it goes on at a fast speed, and how fast it is before that, as on a real SDRW-08D2S-U: 270,3. Without
 * it, it gets faster little by little.
 * FAKE_BUSY makes it turn away every so many writes once, as if its buffer were full.
 * FAKE_STRIDE is how many sectors the drive moves on between two error counts,
 * if that is more than one reading. On a real SDRW-08D2S-U it is mostly 17.
 * FAKE_PACE makes the drive take time, as a multiple of real speed: 1 is real
 * time, 60 is a minute of disc per second. Unset means instant.
 * FAKE_LOW_PACE is the same for burns with the laser on low. At 1, they are as fast as the drive says that they are,
 * however busy the computer is.
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>
#include <mach/mach.h>
#include <CoreFoundation/CoreFoundation.h>
#include <IOKit/IOKitLib.h>
#include <IOKit/IOBSD.h>
#include <IOKit/IOCFPlugIn.h>
#include <IOKit/scsi/SCSITaskLib.h>

enum { DRIVE = 3, ITERATOR = 99 };

static const char *next_disc(void) {                      /* if the next ones are of another kind */
    const char *next = getenv("FAKE_NEXT");
    return next && strcmp(next, "1") && getenv("FAKE_DISC_FILE") ? next : NULL;
}
static FILE *number_file(const char *mode) {
    static char path[1024];
    if (!next_disc()) return NULL;
    snprintf(path, sizeof path, "%s.number", getenv("FAKE_DISC_FILE"));
    return fopen(path, mode);
}
static int disc_number;         /* the first one is 1 */
static int which_number(void) {
    if (!disc_number) {
        FILE *f = number_file("rb");
        if (!f || fscanf(f, "%d", &disc_number) != 1) disc_number = 1;
        if (f) fclose(f);
    }
    return disc_number;
}
static const char *disc_file(void) {
    static char path[1000];
    const char *file = getenv("FAKE_DISC_FILE");
    if (!file || which_number() == 1) return file;
    snprintf(path, sizeof path, "%s.%d", file, which_number());
    return path;
}
static int fault(const char *name) {
    const char *f = getenv("FAKE_DRIVE"), *file = disc_file();
    if (!strcmp(name, "blank") && file && access(file, F_OK)) return 1;
    return f && !strcmp(f, name);
}
static uint32_t disc_room(void) {
    const char *s = getenv("FAKE_BLOCKS");
    return s ? (uint32_t)strtoul(s, NULL, 10) : 65536;
}
/* What can be read: what was burned, if this disc keeps that in a file. */
static uint32_t disc_blocks(void) {
    const char *file = disc_file();
    struct stat about;
    if (file && !stat(file, &about) && about.st_size >= 2048) return (uint32_t)(about.st_size / 2048);
    return disc_room();
}
static int made_by(const char *maker) {
    const char *s = getenv("FAKE_MAKER");
    return !strcmp(s ? s : "", maker);
}
/* The name in an INQUIRY: 8 letters for the maker, 16 for the model, 4 for the firmware. */
static const char *drive_name(void) {
    return made_by("plextor") ? "PLEXTOR DVDR   PX-716A  FAKE" : made_by("benq") ? "BENQ    DVD DD DW1640   FAKE" :
           made_by("plextor760") ? "PLEXTOR DVDR   PX-760A  FAKE" :
           made_by("nec") ? "_NEC    DVD_RW ND-4550A FAKE" : made_by("asus") ? "ASUS    DRW-1612BL      FAKE" :
           made_by("pioneer") ? "PIONEER DVD-RW  DVR-112 FAKE" : made_by("older") ? "PLDS    DVD-RW DS8A5SH  FAKE" :
           made_by("lg") ? "HL-DT-STBD-RE BU40N     FAKE" : "ASUS    SDRW-08D2S-U    FAKE";
}
static const char *disc(void) {
    const char *s = which_number() > 1 && next_disc() ? next_disc() : getenv("FAKE_DISC");
    return s ? s : "dvd";
}
static int disc_is(const char *kind) { return !strncmp(disc(), kind, strlen(kind)); }   /* cdrw is also a cd */
static const struct { const char *name, *type; uint8_t profile, rewritable; } discs[] = {
    { "dvd", "DVD-RW", 0x14, 1 }, { "dvd-r", "DVD-R", 0x11, 0 }, { "dvd-rdl", "DVD-R DL", 0x15, 0 },
    { "dvd+r", "DVD+R", 0x1B, 0 },
    { "dvd+rw", "DVD+RW", 0x1A, 1 }, { "dvd+rdl", "DVD+R DL", 0x2B, 0 }, { "cd", "CD-R", 0x09, 0 },
    { "cdaudio", "CD-R", 0x09, 0 }, { "cdrw", "CD-RW", 0x0A, 1 }, { "bd", "BD-R", 0x41, 0 } };
static int which_disc(void) {
    for (int i = 0; i < (int)(sizeof discs / sizeof *discs); i++) if (!strcmp(discs[i].name, disc())) return i;
    return 0;
}
static uint8_t profile(void) { return discs[which_disc()].profile; }
static int dash(void) { return profile() == 0x14 || profile() == 0x11 || profile() == 0x15; }
static void put16(uint8_t *p, uint32_t v) { p[0] = (uint8_t)(v >> 8); p[1] = (uint8_t)v; }
static void put32(uint8_t *p, uint32_t v) { put16(p, v >> 16); put16(p + 2, v); }
static uint32_t get32(const uint8_t *p) { return (uint32_t)p[0] << 24 | p[1] << 16 | p[2] << 8 | p[3]; }

/* ---- the drive -------------------------------------------------------- */

static uint32_t position;
static int testing;             /* a maker's test mode is on */
static int start_of_count = -1; /* first sector read since the last error counts, on drives that count those */
static uint32_t speed_kbps;     /* 0 = the drive's own choice */
static int attention = 1;       /* first command after a disc change fails */
static int opened;              /* 1 while the drive is open. Counts how often it was asked since */
static int calls_it_rom = -1;   /* whether a DVD+R becomes a DVD-ROM when it is finished */
static int rom(void) { return calls_it_rom < 0 ? made_by("") : calls_it_rom; }      /* this one does it by itself */

/* The sector patch that "scratch" and "weak" discs have trouble with. */
static int damaged(uint32_t lba) {
    uint32_t start = disc_blocks() / 2 / 16 * 16;
    if (lba < start || lba >= start + 64) return 0;
    return fault("scratch") || (fault("weak") && (!speed_kbps || speed_kbps > 2 * 1385));
}

static int damaged_reading(uint32_t lba, uint32_t sectors) {
    for (uint32_t i = 0; i < sectors; i++) if (damaged(lba + i)) return 1;
    return 0;
}

static int never_answers(uint32_t lba) {
    uint32_t start = disc_blocks() / 2 / 16 * 16;
    return fault("slow") && lba >= start && lba < start + 32;
}

/* Sleeps for as long as a real drive would take, divided by FAKE_PACE or whatever else the pace is. */
static void take_time_at(const char *pace, double seconds) {
    static double owed;
    if (!pace) return;
    owed += seconds / atof(pace);
    if (owed > 0.0005) { usleep((useconds_t)(owed * 1e6)); owed = 0; }
}

static void take_time(double seconds) { take_time_at(getenv("FAKE_PACE"), seconds); }

/* The time that setting the laser or burning takes. A test that measures it has a clock for that, which this puts
 * forward instead, because a busy computer takes longer over everything. */
static void take_time_by_clock(const char *own, double seconds) {
    const char *clock = getenv("FAKE_CLOCK");
    if (!clock) { take_time_at(own ? own : getenv("FAKE_PACE"), seconds); return; }
    double until_now = 0;
    FILE *f = fopen(clock, "rb");
    if (f) { if (fscanf(f, "%lf", &until_now) != 1) until_now = 0; fclose(f); }
    f = fopen(clock, "wb");
    if (f) { fprintf(f, "%f", until_now + seconds / (own ? atof(own) : 1)); fclose(f); }
}

/* What it does by itself after saying yes, such as erasing. */
static double busy_from, busy_until;
static double now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (double)t.tv_sec + (double)t.tv_nsec / 1e9;
}
static void burn_on_low(double seconds) {
    static double due;
    const char *pace = getenv("FAKE_LOW_PACE");
    if (!pace || getenv("FAKE_CLOCK")) { take_time_by_clock(NULL, seconds); return; }
    double at = now();
    due = (due < at - 0.5 ? at : due) + seconds / atof(pace);
    if (due > at) usleep((useconds_t)((due - at) * 1e6));
}
static void keep_busy(int by_itself, double seconds) {
    const char *pace = getenv("FAKE_PACE");
    if (!by_itself) { take_time(seconds); return; }
    busy_from = now();
    busy_until = busy_from + (pace ? seconds / atof(pace) : 0);
}

/* A constant-angular-velocity drive reads faster towards the outer edge. */
static double read_kbps(uint32_t lba) {
    double x1 = disc_is("cd") ? 150 : disc_is("bd") ? 4495 : 1385;
    double full = disc_is("cd") ? 24 * x1 : 8 * x1;
    double across = (double)lba / disc_blocks();
    double natural = full * (0.42 + 0.58 * across);
    return speed_kbps && speed_kbps < natural ? speed_kbps : natural;
}

/* The errors in one reading: more towards the edge, and one bad patch. */
static uint32_t step(void) { return disc_is("cd") ? 75 : disc_is("bd") ? 32 : 16; }
static uint32_t stride(void) {
    const char *s = getenv("FAKE_STRIDE");
    return s ? (uint32_t)strtoul(s, NULL, 10) : step();
}
/* A drive is cold once its disc has stood still for a moment, until it does some work. */
static double still_since;
static int cold;
/* How one block was burned: its speed in x, 16 if switch A was on, 32 if the drive was cold, 64 if a
 * Plextor only used the strategies in its firmware, and 128 if SmartBurn was off. */
static const char *how_file(void) {
    static char path[1024];
    snprintf(path, sizeof path, "%s.how", disc_file());
    return path;
}
static int laser_is(const char *name) {
    const char *laser = getenv("FAKE_LASER");
    return laser && !strncmp(laser, name, strlen(name)) && (!laser[strlen(name)] || laser[strlen(name)] == ',');
}
static int laser_errors(uint32_t at, uint32_t noise, uint32_t *first, uint32_t *second) {
    const char *laser = getenv("FAKE_LASER");
    FILE *f = laser && disc_file() ? fopen(how_file(), "rb") : NULL;
    int how = f && !fseek(f, (long)(at / 16), SEEK_SET) ? fgetc(f) : EOF;
    if (f) fclose(f);
    if (how == EOF || !how) return 0;
    double across = (double)at / disc_room(), errors = 9 + 6 * across;
    if ((how & 15) == 6) errors *= !laser_is("turns") ? 0.9 + 3 * across * across : across < 0.5 ? 0.4 : 1.8;
    if ((how & 15) <= 2) errors *= (how & 15) == 2 ? 1.8 : 2.6;
    if (how & 16 && laser_is("a")) errors *= 0.5;
    if (how & 32 && laser_is("cold")) errors *= 1.7;
    if (how & 64 && laser_is("own")) errors *= 0.5;
    if (how & 128 && strstr(laser, "smart")) errors *= 0.67;
    *first = (uint32_t)(errors * (0.7 + 0.6 * (noise & 63) / 63) + 0.5);
    *second = errors / 60 * 256 > (noise * 37 & 255);
    return 1;
}
static void count_errors(uint32_t at, uint32_t *first, uint32_t *second) {
    uint32_t noise = (at / step() * 2654435761u) >> 24;
    if (laser_errors(at, noise, first, second)) return;
    int mark = at / 1600 == disc_blocks() / 1600 * 2 / 3;
    *first = noise % 5 + (uint32_t)((uint64_t)at * 6 / disc_blocks()) + (mark ? 45 : 0);
    *second = mark ? 2 + noise % 5 : !disc_is("cd") && noise > 248;
}
static void put_time(uint8_t *p, uint32_t lba, int bcd) {
    uint32_t part[3] = { lba / 75 / 60, lba / 75 % 60, lba % 75 };
    for (int i = 0; i < 3; i++) p[i] = (uint8_t)(bcd ? part[i] / 10 << 4 | part[i] % 10 : part[i]);
}

static int check_condition(uint8_t sense[18], int key, int asc, int ascq) {
    memset(sense, 0, 18);
    sense[0] = 0x70; sense[2] = (uint8_t)key; sense[7] = 10;
    sense[12] = (uint8_t)asc; sense[13] = (uint8_t)ascq;
    return 0x02;
}

enum { NO_ANSWER = -1, NOT_MINE = -2 };

/* What a writer can do, as features of GET CONFIGURATION: number, current, size, data. */
static int erased = -1;         /* 1 if a DVD-RW was erased quickly. It then has to be written in one go */
static int quickly_erased(void) { return erased < 0 ? fault("quick") : erased; }
static size_t features(uint8_t *r, uint32_t first, int only) {
    /* The discs that a real SDRW-08D2S-U takes, after the one that is in it */
    static const uint8_t takes[] = { 0x2B, 0x1B, 0x1A, 0x16, 0x15, 0x14, 0x13, 0x11, 0x10, 0x0A, 0x09, 0x08 };
    int cd = disc_is("cd"), dvd = dash();
    struct { uint16_t number; uint8_t flags, size, data[4 * (1 + sizeof takes)]; } list[] = {
        { 0x0000, 0x03, 4, { 0, profile(), 1 } },
        { 0x0021, (uint8_t)(cd || (dvd && !quickly_erased())), 4, { 0x01 } },     /* incremental streaming */
        { 0x002D, (uint8_t)cd, 4, { 0x46 } },                   /* CD track at once: BUF, test write, RW */
        { 0x002E, (uint8_t)cd, 4, { 0x66, 0, 0x0C, 0 } },       /* CD mastering: BUF, SAO, test write, RW */
        { 0x002F, (uint8_t)dvd, 4, { 0x46 } },                  /* DVD-R and -RW: BUF, test write, RW */
        { 0x0107, 0x05, 4, { 0 } },                             /* real-time streaming, v1 */
    };
    for (size_t i = 0; i < sizeof takes; i++) {
        if (takes[i] == profile()) continue;
        list[0].data[list[0].size + 1] = takes[i];
        list[0].size += 4;
    }
    size_t n = 8;
    put16(r + 6, list[0].data[1]);
    for (size_t i = 0; i < sizeof list / sizeof *list; i++) {
        if (list[i].number < first || (only && list[i].number != first)) continue;
        put16(r + n, list[i].number); r[n + 2] = list[i].flags; r[n + 3] = list[i].size;
        memcpy(r + n + 4, list[i].data, list[i].size);
        n += 4 + list[i].size;
    }
    put32(r, (uint32_t)n - 4);
    return n;
}

/* Mode pages: 5 is how to write, 2Ah is what the drive can do. */
static uint8_t write_page[52] = { 0x05, 0x32, 0x40, 0x05, 0x08 };
static uint32_t write_kbps = 8310;
static int drive_switches;      /* in page 30h, as on a real SDRW-08D2S-U: it has four, and lists them first */
static int stops;               /* and how often it has stopped during a burn */
static int does(char what) {    /* whether a switch that does this is on */
    const char *signs = getenv("FAKE_SIGNS"), *at = signs ? strchr(signs, what) : NULL;
    return at && drive_switches >> (at - signs + 1) & 1;
}
/* Speeds in x, such as "4,3", as kB/s. Returns how many there are. */
static int speeds_in(const char *text, uint32_t *list, int most) {
    int n = 0;
    while (text && *text && n < most) {
        char *end;
        list[n++] = (uint32_t)(strtod(text, &end) * 1385 + 0.5);
        text = *end ? end + 1 : end;
    }
    return n;
}
static int own_speeds(uint32_t *list) {
    const char *own = getenv("FAKE_SPEEDS");
    return speeds_in(own ? own : "6,4,2", list, 4);
}
static void set_write_speed(uint32_t kbps) {
    uint32_t list[4], also[4];
    int n = own_speeds(list), i = 0;
    for (int k = speeds_in(getenv("FAKE_SLOWER"), also, 4); k-- > 0; ) if (also[k] == kbps) { write_kbps = kbps; return; }
    while (i < n - 1 && kbps < list[i]) i++;
    write_kbps = kbps >= 11080 && does('s') ? 11080 : list[i];
}
/* How fast it really burns there. Up to 3x it keeps that up all over the disc, and above that it gets there at the edge. */
static double real_kbps(uint32_t lba) {
    uint32_t list[4] = { 0 }, going = write_kbps;
    int n = own_speeds(list);
    const char *up = getenv("FAKE_SPEEDS_UP");
    if (up && going < list[n - 1] && lba >= atof(up) * 512) going = list[n - 1];
    uint32_t at[2];
    if (speeds_in(getenv("FAKE_STEP"), at, 2) == 2) return going > at[1] && lba < at[0] / 1385.0 * 512 ? at[1] : going;
    return going * (going < 5540 ? 1 : 0.6 + 0.4 * lba / disc_room());
}
static size_t mode_page(uint8_t *r, int page, int changeable) {
    if (page == 0x3F) {                         /* all of them, unless it only has them one by one */
        static const int pages[] = { 0x05, 0x2A, 0x30, 0x2B };
        size_t n = 0;
        for (int i = 0; i < 4 && !fault("one"); i++) n += mode_page(r + n, pages[i], changeable);
        return n;
    }
    if (page == 0x2B && fault("secret")) {      /* something of its maker's that nobody knows */
        memset(r, 0, 8); r[0] = 0x2B; r[1] = 6; r[3] = changeable ? 0 : 0x10; r[5] = changeable ? 0x30 : 0x20;
        return 8;
    }
    if (page == 0x05) { memcpy(r, write_page, sizeof write_page); return sizeof write_page; }
    if (page == 0x30 && made_by("")) {
        r[0] = 0x30; r[1] = 14;
        r[2] = changeable ? 0 : 0x2E; r[3] = changeable ? 0x2E : (uint8_t)drive_switches;
        put16(r + 4, changeable ? 0xFFFF : (uint32_t)stops);
        return 16;
    }
    if (page != 0x2A) return 0;
    r[0] = 0x2A; r[1] = 0x26; r[2] = 0x3F; r[3] = 0x17; r[4] = 0xF1; r[5] = 0x01; r[6] = 0x29;
    put16(r + 8, 11080); put16(r + 12, 1024); put16(r + 14, 11080);
    put16(r + 18, 8310); put16(r + 20, write_kbps); put16(r + 28, write_kbps); put16(r + 30, 3);
    uint32_t list[4] = { 0 };
    for (int i = own_speeds(list); i-- > 0; ) if (i < 3) put16(r + 34 + 4 * i, list[i]);
    r[1] = 0x2A;
    return 0x2C;
}

/* ---- writing ---------------------------------------------------------- */

static struct {
    int64_t next;           /* the only sector that can be written next */
    uint32_t reserved;      /* sectors promised with RESERVE TRACK or a cue sheet */
    int track_closed, writes, formatted;
} burn;
static int in_steps(void) { return dash() && !(write_page[2] & 15); }

/* A disc that is not finished has a file ending in .open next to it. */
static const char *open_mark(void) {
    static char path[1024];
    snprintf(path, sizeof path, "%s.open", disc_file());
    return path;
}
static int unfinished(void) { return disc_file() && !access(open_mark(), F_OK); }
static int fooled;              /* it thinks that the last burn was a real one */
static void begin_disc(void) { FILE *f = fopen(open_mark(), "wb"); if (f) fclose(f); }
static void finish_disc(void) { unlink(open_mark()); memset(&burn, 0, sizeof burn); cold = 0; }
static int own_mode(void);
static void note_how(int64_t lba, uint32_t count) {
    FILE *f = getenv("FAKE_LASER") ? fopen(how_file(), access(how_file(), F_OK) ? "wb" : "r+b") : NULL;
    if (f && !fseek(f, (long)(lba / 16), SEEK_SET))
        for (uint32_t i = 0; i < count; i += 16)
            fputc((int)(write_kbps / 1385) | (drive_switches & 2 ? 16 : 0) | (cold ? 32 : 0) | (own_mode() ? 0 : 64)
                  | (drive_switches & 0x20 ? 128 : 0), f);
    if (f) fclose(f);
}

/* Whether this disc can take a write there now. 0 or the reason, as a sense code. */
static int refuses(int64_t lba, uint32_t count) {
    int kind = write_page[2] & 15, cd = disc_is("cd");
    if (fooled || (!fault("blank") && !unfinished() && profile() != 0x1A)) return 0x3005;       /* it is finished */
    if (profile() == 0x1A && !burn.formatted && fault("blank")) return 0x3110;      /* not formatted */
    if (strchr(disc(), '+') && (lba % 16 || count % 16)) return 0x2400;             /* not whole blocks */
    if (in_steps() && (quickly_erased() || !(write_page[2] & 0x20) || write_page[5] != 16 || lba % 16 || count % 16))
        return 0x2C00;                                                              /* not a whole packet */
    if ((cd || dash()) && !in_steps() && (kind != 2 || !burn.reserved)) return 0x2C00;  /* not told what is coming */
    if (profile() != 0x1A && lba != burn.next) return 0x2102;                       /* out of order */
    if (lba + count > (int64_t)(burn.reserved ? burn.reserved : disc_room())) return 0x2100;
    return 0;
}

/* The pages of settings. A drive has them whether there is a disc in it or not. */
static int settings_command(const uint8_t *c, const uint8_t *d, size_t cap, uint8_t *r, size_t *len, size_t *asked,
                            uint8_t sense[18]) {
    switch (c[0]) {
    case 0x1A: case 0x5A: {                               /* MODE SENSE */
        size_t head = c[0] == 0x1A ? 4 : 8, n = mode_page(r + head, c[2] & 0x3F, c[2] >> 6 == 1);
        if (!n) return NOT_MINE;
        *len = head + n; *asked = c[0] == 0x1A ? c[4] : (size_t)(c[7] << 8 | c[8]);
        if (head == 4) r[0] = (uint8_t)(*len - 1);
        else put16(r, (uint32_t)*len - 2);
        return 0;
    }
    case 0x4D: {                                          /* LOG SENSE: how warm it is */
        const char *degrees = getenv("FAKE_DEGREES");
        if (!degrees || (c[2] & 0x3F) != 0x0D) return NOT_MINE;
        r[0] = 0x0D; put16(r + 2, 12); r[7] = 2; r[9] = (uint8_t)atoi(degrees); r[11] = 1; r[13] = 2; r[15] = 70;
        *len = 16; *asked = c[7] << 8 | c[8];
        return 0;
    }
    case 0x5C:                                            /* how full the buffer is. During a burn that changes */
        if (disc_file()) return NOT_MINE;
        put16(r, 10); put32(r + 4, 1048576); put32(r + 8, 1048576);
        *len = 12; *asked = c[7] << 8 | c[8];
        return 0;
    case 0x15: case 0x55: {                               /* MODE SELECT */
        size_t head = c[0] == 0x15 ? 4 : 8;
        if (cap == head + 16 && d[head] == 0x30 && made_by("")) {
            if (d[head + 1] != 14 || d[head + 2] != 0x2E || d[head + 3] & ~0x2E) return check_condition(sense, 5, 0x26, 0);
            if (fault("stubborn") && unfinished()) return check_condition(sense, 5, 0x2C, 0);
            attention |= d[head + 3] != drive_switches && !(dash() && unfinished());  /* it looks at the disc afresh */
            drive_switches = d[head + 3];
            return 0;
        }
        if (cap < head + 10 || (d[head] & 0x3F) != 0x05) return check_condition(sense, 5, 0x26, 0);
        memcpy(write_page + 2, d + head + 2, cap - head - 2 < 50 ? cap - head - 2 : 50);
        if (fault("earnest")) write_page[2] &= (uint8_t)~0x10;
        return 0;
    }
    default: return NOT_MINE;
    }
}

/* The commands that only burning and erasing need. */
static int writer_command(const uint8_t *c, uint8_t *d, size_t cap, uint8_t *r, size_t *len, size_t *asked,
                          uint8_t sense[18]) {
    const char *path = disc_file();
    int pretend = write_page[2] & 0x10, plus_r = profile() == 0x1B || profile() == 0x2B;
    if (!path) return NOT_MINE;
    switch (c[0]) {
    case 0x03: *len = 18; *asked = c[4]; r[0] = 0x70; r[7] = 10; return 0;
    case 0x04:                                            /* FORMAT UNIT, for a DVD+RW */
        if (profile() != 0x1A || cap != 12 || d[8] >> 2 != 0x26) return check_condition(sense, 5, 0x24, 0);
        burn.formatted = 1;
        return 0;
    case 0x1E: return 0;                                  /* lock */
    case 0x54:                                            /* set the laser. A real one takes 12 to 30 seconds */
        if (getenv("FAKE_SIGNS")) {
            static int again;                             /* and never quite as long as the last time */
            double seconds = (does('h') ? 31 : 12) + 0.3 * (again++ * 7 % 5 - 2);
            take_time_by_clock(getenv("FAKE_LASER_PACE"), seconds);
        }
        return 0;
    case 0x35:                                            /* flush. Written in one go, that also finishes the disc */
        if (!plus_r && profile() != 0x1A && burn.reserved && burn.next >= burn.reserved) {
            double least = disc_is("cd") ? 0 : 0.233 * disc_room();         /* a DVD is always closed 35 mm out */
            double more = least > burn.reserved ? (least - burn.reserved) * 2.048 / write_kbps : 0;
            finish_disc();
            fooled = pretend && (fault("fooled") || fault("convinced"));
            keep_busy(c[1] & 2, 11 + more);
        }
        if (burn.next && (in_steps() || (plus_r && fault("gaps")))) burn.next += burn.next % 32 ? 0 : 16;
        return 0;
    case 0x5B:                                            /* CLOSE TRACK or SESSION */
        if (c[2] == 1) burn.track_closed = 1;
        else if (plus_r && !burn.track_closed) return check_condition(sense, 5, 0x2C, 0);
        else if (c[2] == 2 || c[2] == 5 || c[2] == 6) finish_disc();
        keep_busy(c[1] & 1, 6);
        return 0;
    case 0xBB: set_write_speed(c[4] << 8 | c[5]); return NOT_MINE;                      /* SET CD SPEED */
    case 0xB6:                                            /* SET STREAMING */
        if (cap >= 28) {
            set_write_speed(d[0] & 4 ? 0xFFFF : get32(d + 20));
            if ((d[0] & 2) && get32(d + 12) == 2770 && get32(d + 20) == 2770 &&
                (getenv("FAKE_MATCHED") || (getenv("FAKE_TRACK") && burn.reserved && get32(d + 8) == burn.reserved - 1)))
                write_kbps = 2770;
        }
        return NOT_MINE;
    case 0x53:                                            /* RESERVE TRACK */
        if (get32(c + 5) > disc_room()) return check_condition(sense, 5, 0x21, 0);
        burn.reserved = get32(c + 5); burn.next = 0;
        return 0;
    case 0x5D: {                                          /* SEND CUE SHEET: one data track, from the gap on */
        const uint8_t *last = d + cap - 8;
        if (!disc_is("cd") || cap % 8 || cap < 32 || d[0] != 0x41 || d[3] != 0x14 || last[1] != 0xAA)
            return check_condition(sense, 5, 0x26, 0);
        burn.reserved = (uint32_t)((last[5] * 60 + last[6]) * 75 + last[7] - 150); burn.next = -150;
        return 0;
    }
    case 0x5C: put16(r, 10); put32(r + 4, 1048576); put32(r + 8, burn.next > 0 ? 65536 : 1048576);
        *len = 12; *asked = c[7] << 8 | c[8]; return 0;
    case 0xBF:                                            /* SEND DISC STRUCTURE: how much on the first layer */
        if (profile() != 0x2B || c[7] != 0x20 || cap != 12 || get32(d + 8) % 16) return check_condition(sense, 5, 0x26, 0);
        return 0;
    case 0xAD:
        if (profile() != 0x2B || c[7] != 0x20) return NOT_MINE;
        put16(r, 10); put32(r + 8, disc_room() / 2); *len = 12; *asked = c[8] << 8 | c[9];
        return 0;
    case 0x2A: {                                          /* WRITE(10) */
        int64_t lba = (int32_t)get32(c + 2);
        uint32_t count = c[7] << 8 | c[8];
        int why = refuses(lba, count);
        if (cap != (size_t)count * 2048) return check_condition(sense, 5, 0x24, 0);
        if (why) return check_condition(sense, why == 0x3110 ? 3 : 5, why >> 8, why & 0xFF);
        if (getenv("FAKE_BUSY") && ++burn.writes % atoi(getenv("FAKE_BUSY")) == 0) return check_condition(sense, 2, 4, 8);
        if (fault("breaks") && lba >= disc_room() / 4) return check_condition(sense, 3, 0x0C, 0);
        if (lba == 0) take_time(20);                      /* it works out how to set the laser */
        if (does('o') && lba && lba % 1024 == 0) { stops++; take_time(2); }     /* and looks at what it has burned */
        if (pretend) burn_on_low(count * 2.048 / real_kbps(lba));
        else take_time_by_clock(NULL, count * 2.048 / real_kbps(lba));
        burn.next = lba + count;
        if (pretend) cold = 0;
        if (pretend || lba < 0) return 0;                 /* before the start is the gap */
        note_how(lba, count);
        if (access(path, F_OK)) begin_disc();
        FILE *f = fopen(path, access(path, F_OK) ? "wb" : "r+b");
        if (!f || fseek(f, (long)lba * 2048, SEEK_SET) || fwrite(d, 2048, count, f) != count || fclose(f))
            return check_condition(sense, 3, 0x0C, 0);
        return 0;
    }
    case 0xA1:                                            /* BLANK */
        if (!discs[which_disc()].rewritable || profile() == 0x1A) return check_condition(sense, 5, 0x30, 5);
        if (pretend) return 0;
        fooled = 0;
        unlink(path);
        unlink(how_file());
        finish_disc();
        keep_busy(c[1] & 0x10, c[1] & 7 ? 40 : 600);
        erased = (c[1] & 7) != 0;
        return 0;
    default: return NOT_MINE;
    }
}

/* ---- focus and tracking on a blank disc -------------------------------- */

/* More towards the edge, with a wobble. A disc that is off-centre has more tracking errors. */
static void focus_at(uint32_t lba, uint8_t *tracking, uint8_t *focus) {
    double across = (double)lba / disc_room();
    uint32_t wobble = (lba / 1024 * 2654435761u) >> 28;
    *tracking = (uint8_t)(18 + 30 * across * across + wobble % 7);
    *focus = (uint8_t)(24 + 14 * across + wobble % 5);
}

/* What Lite-On, Plextor and BenQ drives have for it. */
static int focus_command(const uint8_t *c, const uint8_t *d, size_t cap, uint8_t *r, size_t *len, size_t *asked,
                         uint8_t sense[18]) {
    static int running, polls;
    static uint32_t from, to;
    int cd = disc_is("cd"), lite_on = made_by("") || made_by("older");
    uint32_t apart = cd ? 4500 : 25600;
    *asked = cap;
    if (lite_on && !fault("plain") && c[0] == 0xDF && c[1] == 0x08 && c[2] == 0x01) {
        if (cap != 16 || d[0] || c[3] != (cd ? 0 : 3) || c[4] != (cd ? 2 : 0)) return check_condition(sense, 5, 0x24, 0);
        running = 1;
        return 0;
    }
    if (lite_on && running && c[0] == 0xDF && c[1] == 0x08 && c[2] == 0x02) {
        focus_at(position, r, r + 1); *len = 256;
        cold = 0;
        return 0;
    }
    if (lite_on && running && c[0] == 0xDF && c[1] == 0x02 && c[2] == 0x09) {      /* where it is by now */
        if (cd) put_time(r, position, 1);
        else put32(r, (position + (made_by("older") ? 0x30000 : 0)) << 8);
        *len = 256;
        take_time(disc_room() / 400 * 2.048 / 11080);
        if (!(fault("stuck") && position >= disc_room() / 2)) position += disc_room() / 400;
        if (position >= disc_room()) position = disc_room() - 1;
        return 0;
    }
    if (made_by("plextor") && c[0] == 0xF3 && c[1] == 0x1F) {
        if (c[2] == 0x04) { running = 0; return 0; }
        if (c[2] != 0x03 || c[3] != 0x01) return check_condition(sense, 5, 0x24, 0);
        from = cd ? (uint32_t)((c[4] * 60 + c[5]) * 75 + c[6]) : (uint32_t)(c[4] << 16 | c[5] << 8 | c[6]);
        to = cd ? (uint32_t)((c[7] * 60 + c[8]) * 75 + c[9] - 150) : (uint32_t)(c[7] << 16 | c[8] << 8 | c[9]);
        running = 1; polls = 0;
        return from || to >= disc_room() ? check_condition(sense, 5, 0x21, 0) : 0;
    }
    if (made_by("plextor") && c[0] == 0x00 && running && (uint32_t)polls * apart <= to)
        return check_condition(sense, 2, 4, 8);                                     /* it is still at it */
    if (made_by("plextor") && c[0] == 0xF5 && c[3] == 0x0C && c[9] == 0xCE && running) {
        polls++;
        cold = 0;
        take_time(apart * 2.048 / 11080);
        for (int i = 0; i < polls && i < 99 && (uint32_t)i * apart < to; i++)
            focus_at((uint32_t)i * apart, r + 8 + 2 * i, r + 9 + 2 * i);
        *len = 0xCE;
        return 0;
    }
    if (made_by("benq") && c[0] == 0xFD && c[1] == 0xFB && !memcmp(c + 2, "BENQ", 4) && testing && c[6] == 5) {
        uint32_t lba = (uint32_t)(c[8] << 16 | c[9] << 8 | c[10]) - 0x30000;
        *len = 8;
        if (c[7] == 2) { running |= c[11] == 3 ? 1 : 2; return 0; }
        if (cd || running != 3 || c[7] < 0x0D || c[7] > 0x13 || lba >= disc_room()) return check_condition(sense, 5, 0x24, 0);
        uint8_t tracking, focus;
        focus_at(lba, &tracking, &focus);
        put16(r + 3, tracking * 10u); put16(r + 5, focus * 10u);
        return 0;
    }
    return NOT_MINE;
}

/* ---- strategies that a Plextor makes itself ----------------------------- */

static struct { int mode, count; uint8_t entry[31][32]; } own = { -1, 0, { { 0 } } };
static void own_add(uint8_t type, const char *code, uint8_t x) {
    uint8_t *e = own.entry[own.count++];
    memset(e, 0, 32);
    e[0] = (uint8_t)own.count; e[1] = type; e[15] = 1; e[17] = (uint8_t)own.count; e[18] = x;
    memcpy(e + 2, code, strlen(code) < 12 ? strlen(code) : 12);
}
static int own_mode(void) {
    const char *path = getenv("FAKE_OWN");
    FILE *f = own.mode < 0 && path ? fopen(path, "rb") : NULL;
    if (!made_by("plextor") && !made_by("plextor760")) return 1;
    if (f && fread(&own, sizeof own, 1, f) != 1) own.mode = -1;
    if (f) fclose(f);
    if (own.mode < 0) {
        own.mode = 1;
        own_add(0xA1, "RITEK   R04", 16); own_add(0x25, "TTG02", 8);
    }
    return own.mode;
}
/* A PX-716 only knows the modes off and auto, and makes no strategy when it is asked to. */
static int own_command(const uint8_t *c, const uint8_t *d, size_t cap, uint8_t *r, size_t *len, size_t *asked,
                       uint8_t sense[18]) {
    int newer = made_by("plextor760"), mode = c[2] & 15;
    if ((!made_by("plextor") && !newer) || (c[0] != 0xE4 && c[0] != 0xE5)) return NOT_MINE;
    own_mode();
    *asked = (size_t)(c[9] << 8 | c[10]);
    if (c[0] == 0xE4 && !c[1]) {
        if (c[2] & 0x10 && (mode < 2 || (newer && (mode == 4 || mode == 8)))) own.mode = mode;
        r[2] = (uint8_t)own.mode; *len = 8;
    } else if (c[0] == 0xE4 && c[1] == 2 && !c[2]) {
        *len = 8 + 32 * (size_t)own.count;
        put16(r, (uint32_t)*len - 2); r[6] = (uint8_t)own.count; r[7] = 32;
        memcpy(r + 8, own.entry, 32 * (size_t)own.count);
    } else if (newer && c[0] == 0xE4 && c[1] == 4 && c[2] & 1) {
        if (!fault("blank") || (profile() != 0x1B && profile() != 0x11)) return check_condition(sense, 5, 0x30, 0);
        own_add(profile() == 0x1B ? 0xA1 : 0x25, profile() == 0x1B ? "FAKEDISCR01" : "FAKEDISC0001", 8);
        keep_busy(1, c[2] & 4 ? 600 : 90);
    } else if (c[0] == 0xE5 && c[1] == 2 && cap == 10 && d[1] == 8 && d[2] == 2 && d[6] == 1 && d[7] == 2) {
        int at = 0;
        while (at < own.count && own.entry[at][0] != d[8]) at++;
        if (at == own.count) return check_condition(sense, 5, 0x26, 0);
        if (d[9] == 0xFF) memmove(own.entry[at], own.entry[at + 1], 32 * (size_t)(--own.count - at));
        else own.entry[at][15] = d[9];
    } else return check_condition(sense, 5, 0x24, 0);
    FILE *f = getenv("FAKE_OWN") ? fopen(getenv("FAKE_OWN"), "wb") : NULL;
    if (f) { fwrite(&own, sizeof own, 1, f); fclose(f); }
    return 0;
}

/* ---- what the drive keeps ---------------------------------------------- */

/* The region that it is set to, and the settings that Plextor and Pioneer have of their own. */
static struct { uint8_t known, region, left, powerec, varirec, power, giga, fast, quiet, pure[3], dvd, tray, light, peak; } kept;
static int kept_command(const uint8_t *c, const uint8_t *d, size_t cap, uint8_t *r, size_t *len, size_t *asked,
                        uint8_t sense[18]) {
    const char *path = getenv("FAKE_KEPT");
    int plextor = made_by("plextor") || made_by("plextor760"), changes = 0;
    if (!kept.known) {
        FILE *f = path ? fopen(path, "rb") : NULL;
        if (!f || fread(&kept, sizeof kept, 1, f) != 1) { memset(&kept, 0, sizeof kept); kept.left = 5; kept.powerec = 1; }
        if (f) fclose(f);
        kept.known = 1;
    }
    if (c[0] == 0xA4 && (c[10] & 63) == 8) {              /* REPORT KEY: the region */
        r[1] = 6; r[4] = (uint8_t)((kept.region ? 1 << 6 : 0) | 4 << 3 | kept.left);
        r[5] = kept.region ? (uint8_t)~(1 << (kept.region - 1)) : 0; r[6] = !fault("free");
        *len = 8; *asked = c[8] << 8 | c[9];
        return 0;
    }
    if (c[0] == 0xA3 && (c[10] & 63) == 6 && cap == 8) {  /* SEND KEY: another one */
        if (!kept.left) return check_condition(sense, 5, 0x6F, 5);
        for (int n = 0; n < 8; n++) if (!(d[4] >> n & 1)) kept.region = (uint8_t)(n + 1);
        kept.left--; changes = 1;
    } else if (plextor && c[0] == 0xED) {
        r[2] = kept.powerec; put16(r + 4, 11080);
        *len = 8; *asked = c[8] << 8 | c[9];
        if (!(c[1] & 0x10)) return 0;
        kept.powerec = c[1] & 1; *len = 0; changes = 1;
    } else if (plextor && c[0] == 0xE9 && !(c[1] & 0x10)) {
        switch (c[2]) {
        case 0x02: if (c[3] & 0x10) { r[2] = kept.varirec; r[3] = kept.power; r[5] = 3; } break;
        case 0x04: r[3] = kept.giga; break;
        case 0xBB: r[2] = kept.fast; break;
        default: return NOT_MINE;
        }
        *len = 8; *asked = c[9] << 8 | c[10];
        return 0;
    } else if (plextor && c[0] == 0xE9) {
        switch (c[2]) {
        case 0x02:                                        /* the strategy has to come along */
            if (!(c[3] & 0x10)) return 0;
            if (c[5] != 3) return check_condition(sense, 5, 0x24, 0);
            kept.varirec = c[3] >> 1 & 1; kept.power = c[4]; break;
        case 0x04: kept.giga = c[4]; break;
        case 0xBB: kept.fast = c[3]; break;
        default: return NOT_MINE;
        }
        changes = 1;
    } else if (made_by("pioneer") && c[0] == 0x3C && c[1] == 2 && c[2] == 0xF4) {
        memset(r, 0xFF, 256);
        r[2] = kept.quiet; r[4] = kept.pure[0]; r[5] = kept.pure[1]; r[6] = kept.pure[2]; r[9] = 1; r[10] = 1; r[11] = 0;
        r[13] = kept.dvd; r[16] = 1; r[17] = kept.peak; r[20] = kept.tray; r[24] = kept.light; r[28] = 0; r[43] = 1;
        *len = *asked = 256;
        return 0;
    } else if (made_by("pioneer") && c[0] == 0x3B && c[1] == 1 && c[2] == 0xFA && cap == 256) {
        switch (d[0]) {
        case 1: if (d[1] != 0x80 || d[5] != 1) return check_condition(sense, 5, 0x26, 0); memcpy(kept.pure, d + 2, 3); break;
        case 9: kept.dvd = d[3]; break;
        case 10: kept.peak = d[2]; break;
        case 11: kept.tray = d[2]; break;
        case 12: kept.light = d[2]; break;
        default: return check_condition(sense, 5, 0x26, 0);
        }
        changes = 1;
    } else if (made_by("pioneer") && c[0] == 0xBB && (c[10] & 0xC0) == 0xC0) {
        kept.quiet = c[10] & 63; changes = 1;
    } else return NOT_MINE;
    if (fault("deaf")) { kept.known = 0; return 0; }
    FILE *f = changes && path ? fopen(path, "wb") : NULL;
    if (f) { fwrite(&kept, sizeof kept, 1, f); fclose(f); }
    return 0;
}

/* ---- what a DVD+R calls itself ----------------------------------------- */

/* Each maker has its own command for it. The newer Lite-On has none. */
static int book_command(const uint8_t *c, const uint8_t *d, size_t cap, uint8_t *r, size_t *len, size_t *asked) {
    *asked = cap;
    if (made_by("older") && c[0] == 0xDF && !c[1] && c[2] == 0x0F) {
        if (c[3] == 1) calls_it_rom = c[4];
        else { r[0] = (uint8_t)rom(); *len = 128; }
        return 0;
    }
    if (made_by("lg") && c[0] == 0xFA) { r[0] = rom() ? 0 : 0xA0; r[1] = rom() ? 0 : 0xE0; *len = 4; return 0; }
    if (made_by("lg") && c[0] == 0xFC && !memcmp(c + 2, "+RTB", 4) && cap == 4) { calls_it_rom = !d[0]; return 0; }
    if (made_by("plextor") && c[0] == 0xE9 && c[2] == 0x22 && (c[3] == 0x0A || c[3] == 0x0E)) {
        if (c[1] == 0x10) calls_it_rom = c[5];
        r[2] = (uint8_t)rom(); *len = 8;
        return 0;
    }
    if (made_by("benq") && testing && c[0] == 0xFE && c[1] == 5) { calls_it_rom = c[2] == 1; return 0; }
    return NOT_MINE;
}

/* Runs one command. Returns the SCSI status and sets *n to the reply length. */
static int drive_command(const uint8_t *c, int cdb_len, uint8_t *d, size_t cap, size_t *n,
                         uint8_t sense[18]) {
    static const int length_by_group[8] = { 6, 10, 10, 0, 16, 12, 12, 12 };
    static uint32_t head, cache_start, cache_end;         /* last read, and the 1 MB before it */
    uint8_t r[4096] = { 0 };
    size_t len = 0, asked = 0;
    *n = 0;
    int shorter = (made_by("plextor") && (c[0] == 0xF3 || c[0] == 0xF5)) || (made_by("lg") && (c[0] == 0xFA || c[0] == 0xFC));
    if (cdb_len != (shorter ? 10 : length_by_group[c[0] >> 5])) return check_condition(sense, 5, 0x24, 0);
    if (opened && c[0] == 0x00 && ++opened > 3 && getenv("FAKE_NEXT")) {   /* somebody has put in another one */
        opened = 0; attention = 1; disc_number = which_number() + 1;
        memset(&burn, 0, sizeof burn);
    }
    if (c[0] == 0x1B && (c[4] & 3) == 2 && !fault("stays")) {
        FILE *f = number_file("wb");
        if (f) { fprintf(f, "%d", which_number() + 1); fclose(f); }
        opened = 1;
        return 0;
    }
    int done = kept_command(c, d, cap, r, &len, &asked, sense);
    if (done == NOT_MINE) done = settings_command(c, d, cap, r, &len, &asked, sense);
    if (done > 0) return done;
    if (!done) goto reply;
    if ((opened || fault("empty")) && c[0] != 0x12 && c[0] != 0x1E) return check_condition(sense, 2, 0x3A, 0);
    if (attention && c[0] != 0x12) { attention = 0; return check_condition(sense, 6, 0x28, 0); }
    if (c[0] != 0x12 && now() < busy_until) {             /* and it says how far it is */
        int status = check_condition(sense, 2, 4, 7);
        sense[15] = 0x80; put16(sense + 16, (uint32_t)(65535 * (now() - busy_from) / (busy_until - busy_from)));
        return status;
    }
    done = writer_command(c, d, cap, r, &len, &asked, sense);
    if (done == NOT_MINE) done = book_command(c, d, cap, r, &len, &asked);
    if (done == NOT_MINE) done = own_command(c, d, cap, r, &len, &asked, sense);
    if (done == NOT_MINE && fault("blank")) done = focus_command(c, d, cap, r, &len, &asked, sense);
    if (done > 0) return done;
    if (!done) goto reply;

    switch (c[0]) {
    case 0x00: return 0;                                  /* TEST UNIT READY */
    case 0x1B:                                            /* START STOP UNIT */
        if (c[4] & 1) cold |= still_since > 0 && now() - still_since > 0.2;
        if (c[4] & 1 && fault("fooled")) fooled = 0;
        still_since = c[4] & 1 ? 0 : now();
        take_time(c[4] & 1 ? 2.8 : 1.1);
        return 0;
    case 0xBB: speed_kbps = c[2] << 8 | c[3]; return 0;   /* SET CD SPEED */
    case 0xB6:                                            /* SET STREAMING */
        if (cap >= 28) speed_kbps = d[0] & 4 ? 0xFFFF : get32(d + 12);
        return 0;
    case 0x12:                                            /* INQUIRY */
        r[0] = 5; r[1] = 0x80; r[4] = 31;
        memcpy(r + 8, drive_name(), 28);
        len = 36; asked = c[4]; break;
    case 0x23:                                            /* READ FORMAT CAPACITIES */
        r[3] = 16; put32(r + 4, disc_room()); r[8] = fault("blank") ? 1 : 2; r[10] = 8;
        put32(r + 12, disc_room()); r[16] = 0x15 << 2; r[19] = 16;
        len = 20; asked = c[7] << 8 | c[8]; break;
    case 0x25:                                            /* READ CAPACITY */
        put32(r, fault("blank") ? 0 : disc_blocks() - 1); put32(r + 4, 2048);
        len = asked = 8; break;
    case 0x2B:                                            /* SEEK */
        position = get32(c + 2) + (stride() > step()); return 0;
    case 0x46:                                            /* GET CONFIGURATION */
        len = features(r, c[2] << 8 | c[3], (c[1] & 3) == 2);
        asked = c[7] << 8 | c[8]; break;
    case 0x51:                                            /* READ DISC INFORMATION */
        put16(r, 32);                                     /* rewritable; blank, damaged or complete */
        r[2] = discs[which_disc()].rewritable << 4 |
               (fooled ? 0x0E : fault("blank") ? 0 : fault("damaged") ? 0x0A : unfinished() ? 0x05 : 0x0E);
        r[3] = r[5] = r[6] = 1; r[4] = fault("sessions") ? 2 : 1;
        r[7] = profile() == 0x1A ? (fault("blank") ? 0 : 3) : 0;
        len = 34; asked = c[7] << 8 | c[8]; break;
    case 0x52:                                            /* READ TRACK INFORMATION */
        put16(r, 34); r[2] = r[3] = 1; r[5] = 4; r[6] = 1;
        put32(r + 24, disc_blocks());
        if (fault("blank")) {                             /* erased quickly, a DVD-RW may not say where it starts */
            int says = !quickly_erased() || disc_is("cd");
            r[6] |= 0x40; r[7] = (uint8_t)says; put32(r + 16, says ? disc_room() : 0);
        } else if (unfinished() && profile() != 0x1A) {   /* where it goes on */
            r[7] = 1; put32(r + 12, (uint32_t)burn.next); put32(r + 16, disc_room() - (uint32_t)burn.next);
        }
        len = 36; asked = c[7] << 8 | c[8]; break;
    case 0x28: case 0xBE: {                               /* READ(10), READ CD */
        int whole = c[0] == 0xBE;
        uint32_t lba = get32(c + 2), count = c[7] << 8 | c[8];
        size_t size = whole ? 2352 : 2048;
        if (whole && (!disc_is("cd") || c[9] != 0xF8)) return check_condition(sense, 5, 0x24, 0);
        if (!whole && disc_is("cdaudio")) return check_condition(sense, 5, 0x64, 0);
        if (fault("blank") || lba + count > disc_blocks()) return check_condition(sense, 5, 0x21, 0);
        int cached = lba >= cache_start && lba + count <= cache_end;
        if (!cached) {
            if (lba != head) {
                take_time(0.06 + 0.14 * (lba > head ? lba - head : head - lba) / disc_blocks());
                cache_start = lba;
            }
            head = cache_end = lba + count;
            if (cache_end - cache_start > 512) cache_start = cache_end - 512;
        }
        for (uint32_t i = 0; i < count; i++) {
            if (never_answers(lba + i)) return NO_ANSWER;
            if (damaged(lba + i) || (fault("runout") && lba + i >= disc_blocks() - 2)) {
                take_time(1.5);
                return check_condition(sense, 3, 0x11, 0);
            }
            if ((i + 1) * size <= cap) put32(d + i * size + (whole ? 16 : 0), lba + i);
        }
        if (disc_file() && !whole && cap >= count * size) {                   /* what was burned */
            FILE *f = fopen(disc_file(), "rb");
            if (f && !fseek(f, (long)lba * 2048, SEEK_SET) && fread(d, size, count, f) != count) memset(d, 0, count * size);
            if (f) fclose(f);
        }
        if (fault("flips") && lba <= disc_blocks() / 2 && lba + count > disc_blocks() / 2 && cap >= count * size)
            d[(disc_blocks() / 2 - lba) * size + 100] ^= 1;
        cold = 0;
        if (testing && start_of_count < 0) start_of_count = (int)lba;
        take_time(count * 2.048 / (cached ? 30000 : read_kbps(lba)));
        *n = count * size < cap ? count * size : cap;
        return 0;
    }
    case 0x43:                                            /* READ TOC: the tracks, and ATIP */
        if (disc_is("cd") && !c[2] && !fault("blank")) {
            int tracks = strcmp(disc(), "cdaudio") ? 1 : 3;
            r[2] = 1; r[3] = (uint8_t)tracks;
            for (int i = 0; i <= tracks; i++) {
                r[5 + 8 * i] = tracks == 1 ? 0x14 : 0x10; r[6 + 8 * i] = (uint8_t)(i < tracks ? i + 1 : 0xAA);
                put32(r + 8 + 8 * i, disc_blocks() / (uint32_t)tracks * (uint32_t)i);
            }
            len = (size_t)(12 + 8 * tracks); put16(r, (uint32_t)len - 2);
            asked = c[7] << 8 | c[8]; break;
        }
        if (!disc_is("cd") || (c[2] & 15) != 4) return check_condition(sense, 5, 0x24, 0);
        put16(r, 26); r[4] = 0xD0; r[6] = disc_is("cdrw") ? 0xC0 : 0x80;
        r[8] = 97; r[9] = 24; r[10] = 1; r[12] = 79; r[13] = 59; r[14] = 74;
        len = 28; asked = c[7] << 8 | c[8]; break;
    case 0xAC: {                                          /* GET PERFORMANCE: write speeds */
        if (c[10] == 0 && c[1] == 0x14) {                /* nominal write performance */
            uint32_t at[2], split = 0, last = disc_room() - 1;
            if (speeds_in(getenv("FAKE_STEP"), at, 2) == 2 && at[1] < write_kbps)
                split = (uint32_t)((uint64_t)at[0] * 512 / 1385);
            len = asked = 24;
            r[4] = 2;
            if (split && split <= last) {
                put32(r + 12, at[1]); put32(r + 16, split - 1); put32(r + 20, at[1]);
                put32(r + 24, split);
                len = asked = 40;
            }
            put32(r, (uint32_t)len - 4);
            put32(r + len - 12, write_kbps); put32(r + len - 8, last); put32(r + len - 4, write_kbps);
            break;
        }
        uint32_t list[5] = { 0 };
        int own = own_speeds(list);
        if (does('s')) list[own++] = 11080;
        put32(r, own * 16 + 4);
        for (int i = 0; i < own; i++) put32(r + 8 + 16 * i + 12, list[i]);
        len = asked = 8 + (size_t)own * 16; break;
    }
    case 0xAD:                                            /* READ DISC STRUCTURE */
        if (disc_is("bd") && c[1] == 1 && c[7] == 0) {
            put16(r, 4098); memcpy(r + 4, "DI", 2); r[16] = 0x22; memcpy(r + 104, "FAKEBDR01", 9); r[115] = 1;
            len = sizeof r;
        } else if (!disc_is("dvd")) return check_condition(sense, 5, 0x30, 2);
        else if (c[7] == 0x01) { put16(r, 6); r[4] = fault("guarded"); len = 8; }
        else if (c[7] == 0x00) {
            int plus_r = profile() == 0x1B || profile() == 0x2B;
            put16(r, 2050); r[4] = plus_r ? rom() && !fault("blank") ? 0x01 : profile() == 0x1B ? 0xA1 : 0xE1 : 0x32;
            r[5] = 0x02; r[6] = 0x02;
            put32(r + 8, 0x30000); put32(r + 12, 0x30000 + disc_blocks() - 1);
            len = 2052;
        } else if (c[7] == 0x11 && strchr(disc(), '+')) {
            put16(r, 258); memcpy(r + 23, "FAKEDISC", 8); memcpy(r + 31, "R01", 3); r[34] = 1;
            len = 260;
        } else if (c[7] == 0x0E && !strchr(disc(), '+')) {
            put16(r, 66); r[20] = 3; memcpy(r + 21, "FAKEDI", 6); r[28] = 4; memcpy(r + 29, "SC0001", 6);
            len = 68;
        } else return check_condition(sense, 5, 0x24, 0);
        asked = c[8] << 8 | c[9]; break;
    case 0xF3: {                                          /* Lite-On/MediaTek and NEC error counts */
        int nec = made_by("nec");
        uint32_t first, second;
        if (fault("silent") || never_answers(position)) return NO_ANSWER;
        if (fault("blank") && !fault("plain")) return check_condition(sense, 5, 0x64, 0);
        if (fault("closed") && unfinished()) return check_condition(sense, 5, 0x24, 0);
        if (nec && c[1] == 0x01) { testing = 1; return 0; }
        if (nec && c[1] == 0x02 && testing) return c[8] == (disc_is("cd") ? 75 : 1) ? 0 : check_condition(sense, 5, 0x24, 0);
        if (nec && c[1] == 0x0F && testing) { testing = 0; len = asked = 8; break; }
        if (fault("plain") || (nec ? c[1] != 0x03 || !testing :
                               !(made_by("") || (made_by("older") && !disc_is("cd")) || (made_by("lg") && testing)) || c[1] != 0x0E
                               || c[8] != (disc_is("dvd") ? 16 : 0)))
            return check_condition(sense, 5, 0x20, 0);
        if (position + step() > disc_blocks())
            return nec ? check_condition(sense, 3, 0x02, 0) : check_condition(sense, 5, 0x21, 0);
        if (damaged_reading(position, step())) { take_time(1.5); return check_condition(sense, 3, 0x11, 0); }
        take_time(step() * 2.048 / read_kbps(position));
        count_errors(position, &first, &second);
        if (disc_is("cd")) put_time(r + 1, position, 0);
        else put32(r, position);
        put16(r + 4, first);
        put16(r + 6, second);
        if (!(fault("stuck") && position >= disc_blocks() / 2)) position += stride();
        len = asked = nec ? 8 : 16; break;
    }
    case 0x5A: {                                          /* ASUS error counts, inside a MODE SENSE */
        uint32_t first, second;
        if (!made_by("asus") || memcmp(c + 2, "8AS\x10", 4)) return check_condition(sense, 5, 0x24, 0);
        if (c[9] == 4) { memcpy(r, "ASUS", 4); len = asked = 20; break; }
        if (c[9] == 1 || c[9] == 2) { testing = c[9] == 1; return 0; }
        if (c[9] || !testing) return check_condition(sense, 5, 0x24, 0);
        if (position + step() > disc_blocks()) return check_condition(sense, 5, 0x21, 0);
        if (damaged_reading(position, step())) return check_condition(sense, 3, 0x11, 0);
        count_errors(position, &first, &second);
        r[0] = (uint8_t)first; r[1] = (uint8_t)(first >> 8); r[2] = (uint8_t)second; r[3] = (uint8_t)(second >> 8);
        if (disc_is("cd")) { put_time(r + 5, position, 0); position += step(); }
        len = asked = 8; break;
    }
    case 0xDF: {                                          /* Lite-On, for CDs: the same, with other commands */
        static int ready, held;
        uint32_t first = 0, second = 0;
        if (!made_by("older")) return check_condition(sense, 5, 0x20, 0);
        if (!disc_is("cd")) return check_condition(sense, 5, 0x30, 0);
        len = asked = 256;
        if (c[1] == 0xA3) { testing = 0; ready = 0; break; }
        if (c[1] == 0xA0) { if (++ready == 4) testing = 1; break; }
        if (!testing) return check_condition(sense, 5, 0x24, 0);
        if (c[1] == 0x97) { start_of_count = -1; held = 0; break; }
        if (c[1] == 0x82 && c[2] == 0x09) { held = 1; break; }
        if (c[1] != 0x82 || c[2] != 0x05 || !held) return check_condition(sense, 5, 0x24, 0);
        if (start_of_count >= 0) count_errors((uint32_t)start_of_count, &first, &second);
        put16(r, first); put16(r + 2, second);
        break;
    }
    case 0x3B: case 0x3C: {                               /* Pioneer: WRITE BUFFER asks, READ BUFFER answers */
        static uint32_t wanted;
        uint32_t first, second;
        if (!made_by("pioneer") || c[1] != 2 || c[2] != 0xE1 || c[8] != 32) return check_condition(sense, 5, 0x24, 0);
        if (c[0] == 0x3B) {
            wanted = get32(d + 3) - 0x6000;
            return cap == 32 && d[0] == 0xFF && d[1] == 1 && d[10] == d[14] ? 0 : check_condition(sense, 5, 0x26, 0);
        }
        if (damaged_reading(wanted, step())) return check_condition(sense, 3, 0x11, 0);
        count_errors(wanted, &first, &second);
        put16(r + 13, first); put16(r + 5, second);
        len = asked = 32; break;
    }
    case 0xEA: {                                          /* Plextor: counts what is read in between */
        static int jitter;
        int cd = disc_is("cd");
        uint32_t first = 0, second = 0;
        if (!made_by("plextor")) return check_condition(sense, 5, 0x20, 0);
        if (c[1] == 0x15 && c[2] == 0x10 && c[3] == cd && c[8] == (cd ? 0 : 0x10)) { testing = jitter = 1; return 0; }
        if (c[1] == 0x15 && c[3] == 1 && c[8] == !cd && c[9] == (cd ? 0x02 : 0x12)) { testing = 1; jitter = 0; return 0; }
        if (c[1] == 0x17 && testing) { testing = 0; return 0; }
        if (c[1] == 0x16 && c[2] == 0x10 && testing && jitter) {
            /* jitter from 8% at the start to 10% at the edge, and beta from 4% to -2% */
            double across = start_of_count < 0 ? 0 : (double)start_of_count / disc_blocks();
            int wobble = start_of_count < 0 ? 0 : (int)((uint32_t)start_of_count / 256 * 2654435761u >> 27) - 16;
            put16(r + 10, (uint32_t)(int)(40 - 60 * across) & 0xFFFF);
            put16(r + 12, (uint32_t)(((cd ? 28 : 24) - 2 * across) / 0.024) + (uint32_t)wobble);
            start_of_count = -1;
            len = asked = 16; break;
        }
        if (c[1] != 0x16 || c[2] != cd || !testing || jitter) return check_condition(sense, 5, 0x24, 0);
        if (start_of_count >= 0) count_errors((uint32_t)start_of_count, &first, &second);
        start_of_count = -1;
        if (cd) { put16(r + 10, first); put16(r + 16, first); put16(r + 22, second); }
        else { put32(r + 0x14, first); put32(r + 0x24, second); }
        len = cd ? 0x1A : 0x34; asked = c[10]; break;
    }
    case 0xFD:                                            /* BenQ: test mode on and off */
        if (!made_by("benq") || memcmp(c + 2, "BENQ", 4) || (c[1] != 0xF1 && c[1] != 0xF2))
            return check_condition(sense, 5, 0x20, 0);
        testing = c[1] == 0xF1;
        return 0;
    case 0xF9: case 0xF8: {                               /* BenQ: an order, and its answer. LG: test mode */
        static int ready, waited, prepared;
        int cd = disc_is("cd");
        uint32_t first, second;
        if (made_by("lg") && c[0] == 0xF8 && c[1] == 0x0F) { testing = !testing; return 0; }
        if (!made_by("benq") || !testing) return check_condition(sense, 5, 0x20, 0);
        if (c[0] == 0xF9) {
            uint32_t to = cap >= 6 ? (uint32_t)(d[2] << 16 | d[3] << 8 | d[4]) - (cd ? 0 : 0x30000) : 0;
            if (cap != c[8] || cap < 4) return check_condition(sense, 5, 0x24, 0);
            ready = d[0] == 0xC1 && d[1] == 0x9A && prepared == 3 && ++waited % 50;          /* not always at once */
            if (d[0] == 0xD2 && d[1] == 0x0A) prepared |= 1;
            if (d[0] == 0xC8 && d[1] == 0x99 && d[2] == 0x79 && cap == 10) prepared |= 2;
            if (d[0] == 0xD4 && d[1] == 0x91 && cap == 6) position = to;
            return 0;
        }
        asked = c[7] << 8 | c[8];
        if (asked == 2) { len = 2; break; }
        len = 258;
        if (!ready || position + step() > disc_blocks()) break;
        memcpy(r, cd ? "\0cdn" : "\0dvd", 4);
        count_errors(position, &first, &second);
        if (cd) {                                         /* E11, E21, E31, E22, E32 */
            put_time(r + 7, position, 1);
            put16(r + 0x0C, first - first / 3); put16(r + 0x0E, first / 3);
            put16(r + 0x12, second); put16(r + 0x2A, damaged_reading(position, step()));
        } else {                                          /* rows with 1 or 2 errors, PIF, POF */
            uint32_t address = position + 0x30000;
            r[7] = (uint8_t)(address >> 16); put16(r + 8, address);
            put16(r + 0x0C, first - first / 3); put16(r + 0x0E, first / 3);
            put16(r + 0x16, second); put16(r + 0x38, damaged_reading(position, step()));
        }
        position += step();
        break;
    }
    default: return check_condition(sense, 5, 0x20, 0);
    }
reply:
    if (len > asked) len = asked;
    if (len > cap) len = cap;
    memcpy(d, r, len);
    *n = len;
    return 0;
}

/* ---- SCSITaskLib interfaces ------------------------------------------- */

typedef struct { void *table; uint8_t cdb[16]; int cdb_len, status; void *data; size_t len; } Task;

static ULONG retain(void *self) { (void)self; return 1; }
static ULONG release(void *self) { (void)self; return 1; }
static ULONG task_release(void *self) { free(self); return 0; }

static IOReturn set_cdb(void *self, UInt8 *cdb, UInt8 size) {
    Task *t = self;
    if (size != 6 && size != 10 && size != 12 && size != 16) return kIOReturnBadArgument;
    memcpy(t->cdb, cdb, size);
    t->cdb_len = size;
    return kIOReturnSuccess;
}
static IOReturn set_buffer(void *self, SCSITaskSGElement *list, UInt8 count, UInt64 total, UInt8 dir) {
    Task *t = self;
    (void)count; (void)dir;
    t->data = (void *)(uintptr_t)list->address;
    t->len = (size_t)total;
    return kIOReturnSuccess;
}
static IOReturn set_timeout(void *self, UInt32 ms) { (void)self; return ms ? kIOReturnSuccess : kIOReturnBadArgument; }
static IOReturn execute(void *self, SCSI_Sense_Data *sense, SCSITaskStatus *status, UInt64 *moved) {
    Task *t = self;
    size_t n = 0;
    t->status = drive_command(t->cdb, t->cdb_len, t->data, t->len, &n, (uint8_t *)sense);
    *status = t->status == NO_ANSWER ? kSCSITaskStatus_TaskTimeoutOccurred : (SCSITaskStatus)t->status;
    *moved = n;
    return kIOReturnSuccess;
}
static IOReturn service_response(void *self, SCSIServiceResponse *out) {
    *out = ((Task *)self)->status == NO_ANSWER ? kSCSIServiceResponse_SERVICE_DELIVERY_OR_TARGET_FAILURE
                                               : kSCSIServiceResponse_TASK_COMPLETE;
    return kIOReturnSuccess;
}
static SCSITaskInterface task_table = {
    .Release = task_release, .SetCommandDescriptorBlock = set_cdb,
    .SetScatterGatherEntries = set_buffer, .SetTimeoutDuration = set_timeout,
    .ExecuteTaskSync = execute, .GetSCSIServiceResponse = service_response,
};

static int exclusive;
static IOReturn obtain(void *self) {
    (void)self;
    if (fault("mounted")) return kIOReturnBusy;
    exclusive = 1;
    return kIOReturnSuccess;
}
static IOReturn give_back(void *self) { (void)self; exclusive = 0; return kIOReturnSuccess; }
static SCSITaskInterface **create_task(void *self) {
    (void)self;
    if (!exclusive) return NULL;
    Task *t = calloc(1, sizeof *t);
    t->table = &task_table;
    return (SCSITaskInterface **)t;
}
static SCSITaskDeviceInterface device_table = {
    .Release = release, .ObtainExclusiveAccess = obtain,
    .ReleaseExclusiveAccess = give_back, .CreateSCSITask = create_task,
};
static SCSITaskDeviceInterface *device = &device_table;
static SCSITaskDeviceInterface **get_device(void *self) { (void)self; return &device; }

/* The calls that work without taking the drive over. Each sends one command. */
static IOReturn ask_drive(const uint8_t *cdb, int cdb_len, void *data, size_t len, SCSITaskStatus *status,
                          SCSI_Sense_Data *sense) {
    size_t n = 0;
    if (exclusive) return kIOReturnExclusiveAccess;
    *status = (SCSITaskStatus)drive_command(cdb, cdb_len, data, len, &n, (uint8_t *)sense);
    return kIOReturnSuccess;
}
#define ASK(length, ...) ask_drive((uint8_t[16]){ __VA_ARGS__ }, length, data, size, status, sense)
#define BYTE(value, n) (uint8_t)((value) >> 8 * (n))
#define REPLY void *data, UInt16 size, SCSITaskStatus *status, SCSI_Sense_Data *sense
static IOReturn mmc_ready(void *self, SCSITaskStatus *status, SCSI_Sense_Data *sense) {
    void *data = NULL; size_t size = 0; (void)self;
    return ASK(6, 0x00);
}
static IOReturn mmc_inquiry(void *self, SCSICmd_INQUIRY_StandardData *data, UInt32 size, SCSITaskStatus *status,
                            SCSI_Sense_Data *sense) { (void)self; return ASK(6, 0x12, 0, 0, 0, BYTE(size, 0)); }
static IOReturn mmc_formats(void *self, REPLY) { (void)self; return ASK(10, 0x23, 0, 0, 0, 0, 0, 0, BYTE(size, 1), BYTE(size, 0)); }
static IOReturn mmc_toc(void *self, UInt8 msf, UInt8 format, UInt8 track, REPLY) {
    (void)self; return ASK(10, 0x43, (uint8_t)(msf << 1), format, 0, 0, 0, track, BYTE(size, 1), BYTE(size, 0));
}
static IOReturn mmc_features(void *self, UInt8 which, UInt16 first, REPLY) {
    (void)self; return ASK(10, 0x46, which, BYTE(first, 1), BYTE(first, 0), 0, 0, 0, BYTE(size, 1), BYTE(size, 0));
}
static IOReturn mmc_disc(void *self, REPLY) { (void)self; return ASK(10, 0x51, 0, 0, 0, 0, 0, 0, BYTE(size, 1), BYTE(size, 0)); }
static IOReturn mmc_track(void *self, UInt8 kind, UInt32 number, REPLY) {
    (void)self; return ASK(10, 0x52, kind, BYTE(number, 3), BYTE(number, 2), BYTE(number, 1), BYTE(number, 0), 0,
                           BYTE(size, 1), BYTE(size, 0));
}
static IOReturn mmc_settings(void *self, UInt8 long_lba, UInt8 no_blocks, UInt8 which, UInt8 page, REPLY) {
    (void)self; return ASK(10, 0x5A, (uint8_t)(long_lba << 4 | no_blocks << 3), (uint8_t)(which << 6 | page), 0, 0, 0, 0,
                           BYTE(size, 1), BYTE(size, 0));
}
static IOReturn mmc_speeds(void *self, UInt8 kind, UInt32 lba, UInt16 most, UInt8 type, REPLY) {
    (void)self; return ASK(12, 0xAC, kind, BYTE(lba, 3), BYTE(lba, 2), BYTE(lba, 1), BYTE(lba, 0), 0, 0,
                           BYTE(most, 1), BYTE(most, 0), type);
}
static IOReturn mmc_structure(void *self, UInt32 address, UInt8 layer, UInt8 format, REPLY) {
    (void)self; return ASK(12, 0xAD, 0, BYTE(address, 3), BYTE(address, 2), BYTE(address, 1), BYTE(address, 0), layer,
                           format, BYTE(size, 1), BYTE(size, 0));
}
static MMCDeviceInterface mmc_table = {
    .Release = release, .GetSCSITaskDeviceInterface = get_device, .TestUnitReady = mmc_ready, .Inquiry = mmc_inquiry,
    .ReadFormatCapacities = mmc_formats, .ReadTableOfContents = mmc_toc, .GetConfiguration = mmc_features,
    .ReadDiscInformation = mmc_disc, .ReadTrackInformation = mmc_track, .GetPerformanceV2 = mmc_speeds,
    .ReadDVDStructure = mmc_structure, .ModeSense10 = mmc_settings,
};
static MMCDeviceInterface *mmc = &mmc_table;

/* Apple's optical drive plug-in offers these interfaces and no others. */
static HRESULT query(void *self, REFIID iid, LPVOID *out) {
    CFUUIDRef want = CFUUIDCreateFromUUIDBytes(kCFAllocatorDefault, iid);
    *out = CFEqual(want, kIOCFPlugInInterfaceID) ? self :
           CFEqual(want, kIOMMCDeviceInterfaceID) ? (void *)&mmc : NULL;
    CFRelease(want);
    return *out ? S_OK : E_NOINTERFACE;
}
static IOCFPlugInInterface plugin_table = { .QueryInterface = query, .AddRef = retain, .Release = release };
static IOCFPlugInInterface *plugin = &plugin_table;

kern_return_t IOCreatePlugInInterfaceForService(io_service_t service, CFUUIDRef type, CFUUIDRef iface,
                                                IOCFPlugInInterface ***out, SInt32 *score) {
    LPVOID found = NULL;
    (void)service;
    *score = 0;
    if (!CFEqual(type, kIOMMCDeviceUserClientTypeID)) return kIOReturnUnsupported;
    if (fault("denied") || query(&plugin, CFUUIDGetUUIDBytes(iface), &found) != S_OK)
        return kIOReturnNoResources;
    *out = found;
    return kIOReturnSuccess;
}
kern_return_t IODestroyPlugInInterface(IOCFPlugInInterface **p) { (void)p; return kIOReturnSuccess; }

/* ---- the IOKit registry, with one drive in it ------------------------- */

const mach_port_t kIOMainPortDefault = 0;
static int listed, drives;

CFMutableDictionaryRef IOServiceMatching(const char *name) {
    CFMutableDictionaryRef d = CFDictionaryCreateMutable(kCFAllocatorDefault, 0,
        &kCFTypeDictionaryKeyCallBacks, &kCFTypeDictionaryValueCallBacks);
    if (strcmp(name, "IODVDServices")) CFDictionarySetValue(d, CFSTR("no match"), CFSTR("no match"));
    return d;
}
CFMutableDictionaryRef IORegistryEntryIDMatching(uint64_t id) {
    return IOServiceMatching(id == 0x1000 + DRIVE ? "IODVDServices" : "none");
}
kern_return_t IOServiceGetMatchingServices(mach_port_t port, CFDictionaryRef match, io_iterator_t *it) {
    (void)port;
    drives = CFDictionaryGetValue(match, CFSTR("no match")) ? 0 : fault("two") ? 2 : 1;
    listed = 0;
    CFRelease(match);
    *it = ITERATOR;
    return KERN_SUCCESS;
}
io_object_t IOIteratorNext(io_iterator_t it) {
    (void)it;
    return listed < drives ? (io_object_t)(DRIVE + listed++) : IO_OBJECT_NULL;
}
kern_return_t IOObjectRelease(io_object_t object) { (void)object; return KERN_SUCCESS; }
CFTypeRef IORegistryEntrySearchCFProperty(io_registry_entry_t entry, const io_name_t plane, CFStringRef key,
                                          CFAllocatorRef allocator, IOOptionBits options) {
    (void)plane;
    if (options & kIORegistryIterateParents) {
        SInt32 number = CFEqual(key, CFSTR("idVendor")) ? 0x1C6B : CFEqual(key, CFSTR("idProduct")) ? 0xA223 : 0;
        return number ? CFNumberCreate(allocator, kCFNumberSInt32Type, &number) : NULL;
    }
    if (fault("empty")) return NULL;
    if (CFEqual(key, CFSTR(kIOBSDNameKey))) return CFRetain(entry == DRIVE ? CFSTR("disk5") : CFSTR("disk6"));
    if (CFEqual(key, CFSTR("Type")))
        return CFStringCreateWithCString(allocator, discs[which_disc()].type, kCFStringEncodingUTF8);
    return NULL;
}
CFTypeRef IORegistryEntryCreateCFProperty(io_registry_entry_t entry, CFStringRef key,
                                          CFAllocatorRef allocator, IOOptionBits options) {
    (void)entry; (void)allocator; (void)options;
    CFMutableDictionaryRef d = CFDictionaryCreateMutable(kCFAllocatorDefault, 0,
        &kCFTypeDictionaryKeyCallBacks, &kCFTypeDictionaryValueCallBacks);
    if (CFEqual(key, CFSTR("Device Characteristics"))) {
        static const struct { const char *key; int at, size; } parts[] = {
            { "Vendor Name", 0, 8 }, { "Product Name", 8, 16 }, { "Product Revision Level", 24, 4 } };
        for (int i = 0; i < 3; i++) {
            char text[17] = "";
            memcpy(text, drive_name() + parts[i].at, (size_t)parts[i].size);
            CFStringRef name = CFStringCreateWithCString(kCFAllocatorDefault, parts[i].key, kCFStringEncodingUTF8);
            CFStringRef value = CFStringCreateWithCString(kCFAllocatorDefault, text, kCFStringEncodingUTF8);
            CFDictionarySetValue(d, name, value);
            CFRelease(name);
            CFRelease(value);
        }
    } else {
        CFDictionarySetValue(d, CFSTR("Physical Interconnect"), CFSTR("USB"));
    }
    return d;
}
kern_return_t IORegistryEntryGetRegistryEntryID(io_registry_entry_t entry, uint64_t *id) {
    *id = 0x1000 + entry;
    return KERN_SUCCESS;
}
kern_return_t IOObjectGetClass(io_object_t object, io_name_t name) {
    (void)object;
    strcpy(name, disc_is("bd") ? "IOBDServices" : "IODVDServices");
    return KERN_SUCCESS;
}
kern_return_t IOServiceOpen(io_service_t service, task_port_t task, uint32_t type, io_connect_t *connect) {
    (void)service; (void)task; (void)type;
    *connect = 1;
    return fault("denied") ? kIOReturnNotPermitted : kIOReturnSuccess;
}
kern_return_t IOServiceClose(io_connect_t connect) { (void)connect; return KERN_SUCCESS; }
