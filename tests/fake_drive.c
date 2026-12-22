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
 * FAKE_DISC chooses the disc: dvd (default), cd or bd.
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
 * FAKE_BLANK_FILE names a file. Once it exists the disc is blank, so a stand-in
 * for cdrecord can "erase" it.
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
    const char *f = getenv("FAKE_DRIVE"), *blank = getenv("FAKE_BLANK_FILE");
    if (!strcmp(name, "blank") && blank && !access(blank, F_OK)) return 1;
    return f && !strcmp(f, name);
}
static uint32_t disc_blocks(void) {
    const char *s = getenv("FAKE_BLOCKS");
    return s ? (uint32_t)strtoul(s, NULL, 10) : 65536;
}
static int disc_is(const char *kind) {
    const char *s = getenv("FAKE_DISC");
    return !strcmp(s ? s : "dvd", kind);
}
static void put16(uint8_t *p, uint32_t v) { p[0] = (uint8_t)(v >> 8); p[1] = (uint8_t)v; }
static void put32(uint8_t *p, uint32_t v) { put16(p, v >> 16); put16(p + 2, v); }
static uint32_t get32(const uint8_t *p) { return (uint32_t)p[0] << 24 | p[1] << 16 | p[2] << 8 | p[3]; }

/* ---- the drive -------------------------------------------------------- */

static uint32_t position;
static uint32_t speed_kbps;     /* 0 = the drive's own choice */
static int attention = 1;       /* first command after a disc change fails */

/* The sector patch that "scratch" and "weak" discs have trouble with. */
static int damaged(uint32_t lba) {
    uint32_t start = disc_blocks() / 2 / 16 * 16;
    if (lba < start || lba >= start + 64) return 0;
    return fault("scratch") || (fault("weak") && (!speed_kbps || speed_kbps > 2 * 1385));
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

static int check_condition(uint8_t sense[18], int key, int asc, int ascq) {
    memset(sense, 0, 18);
    sense[0] = 0x70; sense[2] = (uint8_t)key; sense[7] = 10;
    sense[12] = (uint8_t)asc; sense[13] = (uint8_t)ascq;
    return 0x02;
}

enum { NO_ANSWER = -1 };

/* Runs one command. Returns the SCSI status and sets *n to the reply length. */
static int drive_command(const uint8_t *c, int cdb_len, uint8_t *d, size_t cap, size_t *n,
                         uint8_t sense[18]) {
    static const int length_by_group[8] = { 6, 10, 10, 0, 16, 12, 0, 12 };
    static uint32_t head, cache_start, cache_end;         /* last read, and the 1 MB before it */
    uint8_t r[4096] = { 0 };
    size_t len = 0, asked = 0;
    *n = 0;
    if (cdb_len != length_by_group[c[0] >> 5]) return check_condition(sense, 5, 0x24, 0);
    if (fault("empty") && c[0] != 0x12) return check_condition(sense, 2, 0x3A, 0);
    if (attention && c[0] != 0x12) { attention = 0; return check_condition(sense, 6, 0x28, 0); }

    switch (c[0]) {
    case 0x00: return 0;                                  /* TEST UNIT READY */
    case 0x1B: take_time(c[4] & 1 ? 2.8 : 1.1); return 0; /* START STOP UNIT */
    case 0xBB: speed_kbps = c[2] << 8 | c[3]; return 0;   /* SET CD SPEED */
    case 0xB6:                                            /* SET STREAMING */
        if (cap >= 28) speed_kbps = get32(d + 12);
        return 0;
    case 0x12:                                            /* INQUIRY */
        r[0] = 5; r[1] = 0x80; r[4] = 31;
        memcpy(r + 8, "ASUS    SDRW-08D2S-U    FAKE", 28);
        len = 36; asked = c[4]; break;
    case 0x23:                                            /* READ FORMAT CAPACITIES */
        r[3] = 16; put32(r + 4, disc_blocks()); r[8] = 2; r[10] = 8;
        put32(r + 12, 2297888); r[16] = 0x15 << 2; r[19] = 16;
        len = 20; asked = c[7] << 8 | c[8]; break;
    case 0x25:                                            /* READ CAPACITY */
        put32(r, disc_blocks() - 1); put32(r + 4, 2048);
        len = asked = 8; break;
    case 0x2B:                                            /* SEEK */
        position = get32(c + 2); return 0;
    case 0x46:                                            /* GET CONFIGURATION */
        put32(r, 24 - 4);
        put16(r + 6, disc_is("cd") ? 0x09 : disc_is("bd") ? 0x41 : 0x14);
        r[10] = 0x03; r[11] = 8;                          /* profile list */
        put16(r + 12, r[7]); r[14] = 1; put16(r + 16, 0x10);
        put16(r + 20, 0x0107); r[22] = 0x04;              /* real-time streaming, v1 */
        len = 24; asked = c[7] << 8 | c[8]; break;
    case 0x51:                                            /* READ DISC INFORMATION */
        put16(r, 32);                                     /* rewritable; blank, damaged or complete */
        r[2] = fault("blank") ? 0x10 : fault("damaged") ? 0x1A : 0x1E;
        r[3] = r[4] = r[5] = r[6] = 1;
        len = 34; asked = c[7] << 8 | c[8]; break;
    case 0x52:                                            /* READ TRACK INFORMATION */
        put16(r, 34); r[2] = r[3] = 1; r[5] = 4; r[6] = 1;
        put32(r + 24, disc_blocks());
        len = 36; asked = c[7] << 8 | c[8]; break;
    case 0x28: {                                          /* READ(10) */
        uint32_t lba = get32(c + 2), count = c[7] << 8 | c[8];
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
            if ((i + 1) * 2048u <= cap) put32(d + i * 2048u, lba + i);
        }
        take_time(count * 2.048 / (cached ? 30000 : read_kbps(lba)));
        *n = count * 2048u < cap ? count * 2048u : cap;
        return 0;
    }
    case 0x43:                                            /* READ TOC: ATIP */
        if (!disc_is("cd") || (c[2] & 15) != 4) return check_condition(sense, 5, 0x24, 0);
        put16(r, 26); r[8] = 97; r[9] = 24; r[10] = 1;
        len = 28; asked = c[7] << 8 | c[8]; break;
    case 0xAC:                                            /* GET PERFORMANCE: write speeds */
        put32(r, 4 + 3 * 16);
        for (int i = 0; i < 3; i++) put32(r + 8 + 16 * i + 12, (uint32_t[]){ 8310, 5540, 2770 }[i]);
        len = asked = 8 + 3 * 16; break;
    case 0xAD:                                            /* READ DISC STRUCTURE */
        if (disc_is("bd") && c[1] == 1 && c[7] == 0) {
            put16(r, 4098); memcpy(r + 4, "DI", 2); memcpy(r + 104, "FAKEBDR01", 9); r[115] = 1;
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
    case 0xF3: {                                          /* Lite-On/MediaTek error counts */
        int cd = disc_is("cd");
        uint32_t step = cd ? 75 : disc_is("bd") ? 32 : 16;
        if (fault("silent") || never_answers(position)) return NO_ANSWER;
        if (fault("plain") || c[1] != 0x0E || c[8] != (disc_is("dvd") ? 16 : 0))
            return check_condition(sense, 5, 0x20, 0);
        if (position + step > disc_blocks()) return check_condition(sense, 5, 0x21, 0);
        if (damaged(position)) { take_time(1.5); return check_condition(sense, 3, 0x11, 0); }
        take_time(step * 2.048 / read_kbps(position));
        uint32_t noise = (position / step * 2654435761u) >> 24;
        uint32_t edge = (uint32_t)((uint64_t)position * 6 / disc_blocks());
        int mark = position / 1600 == disc_blocks() / 1600 * 2 / 3;   /* one bad patch */
        if (cd) { r[1] = (uint8_t)(position / 75 / 60); r[2] = position / 75 % 60; r[3] = position % 75; }
        else put32(r, position);
        put16(r + 4, noise % 5 + edge + (mark ? 45 : 0));
        put16(r + 6, mark ? 2 + noise % 5 : !cd && noise > 248);
        if (!(fault("stuck") && position >= disc_blocks() / 2)) position += step;
        len = asked = 16; break;
    }
    default: return check_condition(sense, 5, 0x20, 0);
    }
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
    (void)plane; (void)allocator; (void)options;
    if (fault("empty")) return NULL;
    if (CFEqual(key, CFSTR(kIOBSDNameKey))) return CFRetain(entry == DRIVE ? CFSTR("disk5") : CFSTR("disk6"));
    if (CFEqual(key, CFSTR("Type")))
        return CFRetain(disc_is("cd") ? CFSTR("CD-R") : disc_is("bd") ? CFSTR("BD-R") : CFSTR("DVD-RW"));
    return NULL;
}
CFTypeRef IORegistryEntryCreateCFProperty(io_registry_entry_t entry, CFStringRef key,
                                          CFAllocatorRef allocator, IOOptionBits options) {
    (void)entry; (void)allocator; (void)options;
    CFMutableDictionaryRef d = CFDictionaryCreateMutable(kCFAllocatorDefault, 0,
        &kCFTypeDictionaryKeyCallBacks, &kCFTypeDictionaryValueCallBacks);
    if (CFEqual(key, CFSTR("Device Characteristics"))) {
        CFDictionarySetValue(d, CFSTR("Vendor Name"), CFSTR("ASUS    "));
        CFDictionarySetValue(d, CFSTR("Product Name"), CFSTR("SDRW-08D2S-U    "));
        CFDictionarySetValue(d, CFSTR("Product Revision Level"), CFSTR("FAKE"));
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
