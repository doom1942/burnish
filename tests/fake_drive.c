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
 * wants its older commands for CDs.
 * FAKE_DISC chooses the disc: dvd (default, a DVD-RW), cd (a CD-R), cdaudio, cdrw
 * or bd.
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
 *   damaged  a disc whose last session is "reserved/damaged"
 *   two      two identical drives are connected
 * FAKE_DISC_FILE names the file that holds what is on a rewritable or writable
 * disc. Without the file the disc is blank. Burning writes to it and erasing
 * removes it. In a simulated burn it must not change.
 * FAKE_STRIDE is how many sectors the drive moves on between two error counts,
 * if that is more than one reading. On a real SDRW-08D2S-U it is mostly 17.
 * FAKE_PACE makes the drive take time, as a multiple of real speed: 1 is real
 * time, 60 is a minute of disc per second. Unset means instant.
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <mach/mach.h>
#include <CoreFoundation/CoreFoundation.h>
#include <IOKit/IOKitLib.h>
#include <IOKit/IOBSD.h>
#include <IOKit/IOCFPlugIn.h>
#include <IOKit/scsi/SCSITaskLib.h>

enum { DRIVE = 3, ITERATOR = 99 };

static int fault(const char *name) {
    const char *f = getenv("FAKE_DRIVE"), *disc = getenv("FAKE_DISC_FILE");
    if (!strcmp(name, "blank") && disc && access(disc, F_OK)) return 1;
    return f && !strcmp(f, name);
}
static uint32_t disc_blocks(void) {
    const char *s = getenv("FAKE_BLOCKS");
    return s ? (uint32_t)strtoul(s, NULL, 10) : 65536;
}
static int made_by(const char *maker) {
    const char *s = getenv("FAKE_MAKER");
    return !strcmp(s ? s : "", maker);
}
/* The name in an INQUIRY: 8 letters for the maker, 16 for the model, 4 for the firmware. */
static const char *drive_name(void) {
    return made_by("plextor") ? "PLEXTOR DVDR   PX-716A  FAKE" : made_by("benq") ? "BENQ    DVD DD DW1640   FAKE" :
           made_by("nec") ? "_NEC    DVD_RW ND-4550A FAKE" : made_by("asus") ? "ASUS    DRW-1612BL      FAKE" :
           made_by("pioneer") ? "PIONEER DVD-RW  DVR-112 FAKE" : made_by("older") ? "PLDS    DVD-RW DS8A5SH  FAKE" :
           made_by("lg") ? "HL-DT-STBD-RE BU40N     FAKE" : "ASUS    SDRW-08D2S-U    FAKE";
}
static int disc_is(const char *kind) {
    const char *s = getenv("FAKE_DISC");
    return !strncmp(s ? s : "dvd", kind, strlen(kind));     /* cdrw is also a cd */
}
static void put16(uint8_t *p, uint32_t v) { p[0] = (uint8_t)(v >> 8); p[1] = (uint8_t)v; }
static void put32(uint8_t *p, uint32_t v) { put16(p, v >> 16); put16(p + 2, v); }
static uint32_t get32(const uint8_t *p) { return (uint32_t)p[0] << 24 | p[1] << 16 | p[2] << 8 | p[3]; }

/* ---- the drive -------------------------------------------------------- */

static uint32_t position;
static int testing;             /* a maker's test mode is on */
static int start_of_count = -1; /* first sector read since the last error counts, on drives that count those */
static uint32_t speed_kbps;     /* 0 = the drive's own choice */
static int attention = 1;       /* first command after a disc change fails */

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

/* Sleeps for as long as a real drive would take, divided by FAKE_PACE. */
static void take_time(double seconds) {
    static double owed;
    const char *pace = getenv("FAKE_PACE");
    if (!pace) return;
    owed += seconds / atof(pace);
    if (owed > 0.0005) { usleep((useconds_t)(owed * 1e6)); owed = 0; }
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
static void count_errors(uint32_t at, uint32_t *first, uint32_t *second) {
    uint32_t noise = (at / step() * 2654435761u) >> 24;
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
static size_t features(uint8_t *r, uint32_t first, int only) {
    int cd = disc_is("cd"), dvd = disc_is("dvd");
    struct { uint16_t number; uint8_t flags, size, data[8]; } list[] = {
        { 0x0000, 0x03, 8, { 0, (uint8_t)(disc_is("cdrw") ? 0x0A : cd ? 0x09 : disc_is("bd") ? 0x41 : 0x14), 1, 0, 0, 0x10 } },
        { 0x0021, (uint8_t)(cd || dvd), 4, { 0x01 } },          /* incremental streaming */
        { 0x002D, (uint8_t)cd, 4, { 0x46 } },                   /* CD track at once: BUF, test write, RW */
        { 0x002E, (uint8_t)cd, 4, { 0x66, 0, 0x0C, 0 } },       /* CD mastering: BUF, SAO, test write, RW */
        { 0x002F, (uint8_t)dvd, 4, { 0x46 } },                  /* DVD-R and -RW: BUF, test write, RW */
        { 0x0107, 0x05, 4, { 0 } },                             /* real-time streaming, v1 */
    };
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
static void set_write_speed(uint32_t kbps) { write_kbps = kbps >= 8310 ? 8310 : kbps >= 5540 ? 5540 : 2770; }
static size_t mode_page(uint8_t *r, int page) {
    if (page == 0x05) { memcpy(r, write_page, sizeof write_page); return sizeof write_page; }
    if (page != 0x2A) return 0;
    r[0] = 0x2A; r[1] = 0x26; r[2] = 0x3F; r[3] = 0x17; r[4] = 0xF1; r[5] = 0x01; r[6] = 0x29;
    put16(r + 8, 11080); put16(r + 12, 1024); put16(r + 14, 11080);
    put16(r + 18, 8310); put16(r + 20, write_kbps); put16(r + 28, write_kbps); put16(r + 30, 3);
    put16(r + 34, 8310); put16(r + 38, 5540); put16(r + 42, 2770);
    r[1] = 0x2A;
    return 0x2C;
}

/* The commands that only burning and erasing need. */
static int writer_command(const uint8_t *c, uint8_t *d, size_t cap, uint8_t *r, size_t *len, size_t *asked,
                          uint8_t sense[18]) {
    const char *path = getenv("FAKE_DISC_FILE");
    int pretend = write_page[2] & 0x10;
    if (!path) return NOT_MINE;
    switch (c[0]) {
    case 0x03: *len = 18; *asked = c[4]; r[0] = 0x70; r[7] = 10; return 0;
    case 0x1E: case 0x35: case 0x54: case 0x5B: return 0; /* lock, flush, calibrate, close */
    case 0x1A: case 0x5A: {                               /* MODE SENSE */
        size_t head = c[0] == 0x1A ? 4 : 8, n = mode_page(r + head, c[2] & 0x3F);
        if (!n) return check_condition(sense, 5, 0x24, 0);
        *len = head + n; *asked = c[0] == 0x1A ? c[4] : (size_t)(c[7] << 8 | c[8]);
        if (head == 4) r[0] = (uint8_t)(*len - 1);
        else put16(r, (uint32_t)*len - 2);
        return 0;
    }
    case 0x15: case 0x55: {                               /* MODE SELECT */
        size_t head = c[0] == 0x15 ? 4 : 8;
        if (cap < head + 10 || (d[head] & 0x3F) != 0x05) return check_condition(sense, 5, 0x26, 0);
        memcpy(write_page + 2, d + head + 2, cap - head - 2 < 50 ? cap - head - 2 : 50);
        return 0;
    }
    case 0xBB: set_write_speed(c[4] << 8 | c[5]); return NOT_MINE;                      /* SET CD SPEED */
    case 0xB6: if (cap >= 28) set_write_speed(get32(d + 20)); return NOT_MINE;          /* SET STREAMING */
    case 0x53: case 0x5D: return 0;                       /* RESERVE TRACK, SEND CUE SHEET */
    case 0x5C: put16(r, 10); put32(r + 4, 1048576); put32(r + 8, 65536); *len = 12; *asked = c[7] << 8 | c[8]; return 0;
    case 0x2A: {                                          /* WRITE(10) */
        uint32_t lba = get32(c + 2), count = c[7] << 8 | c[8];
        if (cap != (size_t)count * 2048) return check_condition(sense, 5, 0x24, 0);
        take_time(count * 2.048 / write_kbps);
        if (pretend || lba > 0xFF000000) return 0;        /* before the start is the gap */
        FILE *f = fopen(path, access(path, F_OK) ? "wb" : "r+b");
        if (!f || fseek(f, (long)lba * 2048, SEEK_SET) || fwrite(d, 2048, count, f) != count || fclose(f))
            return check_condition(sense, 3, 0x0C, 0);
        return 0;
    }
    case 0xA1: if (!pretend) unlink(path); return 0;      /* BLANK */
    default: return NOT_MINE;
    }
}

/* Runs one command. Returns the SCSI status and sets *n to the reply length. */
static int drive_command(const uint8_t *c, int cdb_len, uint8_t *d, size_t cap, size_t *n,
                         uint8_t sense[18]) {
    static const int length_by_group[8] = { 6, 10, 10, 0, 16, 12, 12, 12 };
    static uint32_t head, cache_start, cache_end;         /* last read, and the 1 MB before it */
    uint8_t r[4096] = { 0 };
    size_t len = 0, asked = 0;
    *n = 0;
    if (cdb_len != length_by_group[c[0] >> 5]) return check_condition(sense, 5, 0x24, 0);
    if (fault("empty") && c[0] != 0x12) return check_condition(sense, 2, 0x3A, 0);
    if (attention && c[0] != 0x12) { attention = 0; return check_condition(sense, 6, 0x28, 0); }
    int written = writer_command(c, d, cap, r, &len, &asked, sense);
    if (written > 0) return written;
    if (!written) goto reply;

    switch (c[0]) {
    case 0x00: return 0;                                  /* TEST UNIT READY */
    case 0x1B: take_time(c[4] & 1 ? 2.8 : 1.1); return 0; /* START STOP UNIT */
    case 0xBB: speed_kbps = c[2] << 8 | c[3]; return 0;   /* SET CD SPEED */
    case 0xB6:                                            /* SET STREAMING */
        if (cap >= 28) speed_kbps = get32(d + 12);
        return 0;
    case 0x12:                                            /* INQUIRY */
        r[0] = 5; r[1] = 0x80; r[4] = 31;
        memcpy(r + 8, drive_name(), 28);
        len = 36; asked = c[4]; break;
    case 0x23:                                            /* READ FORMAT CAPACITIES */
        r[3] = 16; put32(r + 4, disc_blocks()); r[8] = 2; r[10] = 8;
        put32(r + 12, 2297888); r[16] = 0x15 << 2; r[19] = 16;
        len = 20; asked = c[7] << 8 | c[8]; break;
    case 0x25:                                            /* READ CAPACITY */
        put32(r, disc_blocks() - 1); put32(r + 4, 2048);
        len = asked = 8; break;
    case 0x2B:                                            /* SEEK */
        position = get32(c + 2) + (stride() > step()); return 0;
    case 0x46:                                            /* GET CONFIGURATION */
        len = features(r, c[2] << 8 | c[3], (c[1] & 3) == 2);
        asked = c[7] << 8 | c[8]; break;
    case 0x51:                                            /* READ DISC INFORMATION */
        put16(r, 32);                                     /* rewritable; blank, damaged or complete */
        r[2] = (disc_is("cd") && !disc_is("cdrw") ? 0 : 0x10) | (fault("blank") ? 0 : fault("damaged") ? 0x0A : 0x0E);
        r[3] = r[4] = r[5] = r[6] = 1;
        len = 34; asked = c[7] << 8 | c[8]; break;
    case 0x52:                                            /* READ TRACK INFORMATION */
        put16(r, 34); r[2] = r[3] = 1; r[5] = 4; r[6] = 1;
        put32(r + 24, disc_blocks());
        if (fault("blank")) { r[6] |= 0x40; r[7] = 1; put32(r + 16, disc_blocks()); }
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
            if (damaged(lba + i)) { take_time(1.5); return check_condition(sense, 3, 0x11, 0); }
            if ((i + 1) * size <= cap) put32(d + i * size + (whole ? 16 : 0), lba + i);
        }
        if (testing && start_of_count < 0) start_of_count = (int)lba;
        take_time(count * 2.048 / (cached ? 30000 : read_kbps(lba)));
        *n = count * size < cap ? count * size : cap;
        return 0;
    }
    case 0x43:                                            /* READ TOC: ATIP */
        if (!disc_is("cd") || (c[2] & 15) != 4) return check_condition(sense, 5, 0x24, 0);
        put16(r, 26); r[4] = 0xD0; r[6] = disc_is("cdrw") ? 0xC0 : 0x80;
        r[8] = 97; r[9] = 24; r[10] = 1; r[12] = 79; r[13] = 59; r[14] = 74;
        len = 28; asked = c[7] << 8 | c[8]; break;
    case 0xAC:                                            /* GET PERFORMANCE: write speeds */
        put32(r, 4 + 3 * 16);
        for (int i = 0; i < 3; i++) put32(r + 8 + 16 * i + 12, (uint32_t[]){ 8310, 5540, 2770 }[i]);
        len = asked = 8 + 3 * 16; break;
    case 0xAD:                                            /* READ DISC STRUCTURE */
        if (disc_is("bd") && c[1] == 1 && c[7] == 0) {
            put16(r, 4098); memcpy(r + 4, "DI", 2); r[16] = 0x22; memcpy(r + 104, "FAKEBDR01", 9); r[115] = 1;
            len = sizeof r;
        } else if (!disc_is("dvd")) return check_condition(sense, 5, 0x30, 2);
        else if (c[7] == 0x01) { put16(r, 6); len = 8; }
        else if (c[7] == 0x00) {
            put16(r, 2050); r[4] = 0x32; r[5] = 0x02; r[6] = 0x02;
            put32(r + 8, 0x30000); put32(r + 12, 0x30000 + disc_blocks() - 1);
            len = 2052;
        } else if (c[7] == 0x0E) {
            put16(r, 66); r[20] = 3; memcpy(r + 21, "FAKEDI", 6); r[28] = 4; memcpy(r + 29, "SC0001", 6);
            len = 68;
        } else return check_condition(sense, 5, 0x24, 0);
        asked = c[8] << 8 | c[9]; break;
    case 0xF3: {                                          /* Lite-On/MediaTek and NEC error counts */
        int nec = made_by("nec");
        uint32_t first, second;
        if (fault("silent") || never_answers(position)) return NO_ANSWER;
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

static MMCDeviceInterface mmc_table = { .Release = release, .GetSCSITaskDeviceInterface = get_device };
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
        return CFRetain(disc_is("cdrw") ? CFSTR("CD-RW") : disc_is("cd") ? CFSTR("CD-R") : disc_is("bd") ? CFSTR("BD-R") :
                        CFSTR("DVD-RW"));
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
