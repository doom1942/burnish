/*
 * Copyright 2026 Lance D'Souza
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 *
 * SPDX-License-Identifier: Apache-2.0
 */
/*
 * macscsi - send raw SCSI/MMC commands to an optical drive on macOS.
 *
 * On Windows, Nero DiscSpeed and KProbe do this through ASPI or SPTI. The
 * macOS equivalent is Apple's public SCSITaskLib. For a CD, DVD or Blu-ray
 * drive it has to be opened in this order:
 *
 *   1. IOCreatePlugInInterfaceForService() with kIOMMCDeviceUserClientTypeID
 *      and kIOCFPlugInInterfaceID
 *   2. QueryInterface() for kIOMMCDeviceInterfaceID
 *   3. GetSCSITaskDeviceInterface()
 *   4. ObtainExclusiveAccess()
 *
 * Asking step 1 for kIOSCSITaskDeviceInterfaceID instead always fails with
 * kIOReturnNoResources, because the optical drive plug-in does not offer that
 * interface. That error does not mean macOS has blocked the drive.
 *
 * One command:
 *   macscsi --device disk5 --cdb 120000002400 --alloc 36 [--dir in|out|none]
 *           [--timeout-ms N] [--data-out FILE] [--data-in FILE]
 *
 * Many commands over one connection:
 *   macscsi --device disk5 --session
 *   Prints READY, then reads one request per line from stdin:
 *       CDBHEX in|out|none LENGTH TIMEOUT_MS
 *   After an "out" line come the LENGTH bytes to send. Each answer is a status
 *   line, followed by the bytes read, if any.
 *   Quality scans need this. They send one command per 32 KB of disc, and
 *   letting go of the drive in between lets macOS mount the disc again.
 *   With --shared, the drive stays with macOS, so it also works while the disc
 *   is mounted. Only commands that ask about the drive or the disc go through.
 *
 * Listing drives, without touching them:
 *   macscsi --list
 *   One tab-separated line per burner: selector, IOKit class, BSD name of the
 *   disc, vendor, product, firmware, disc type, connection. Unknown fields are
 *   empty.
 *
 * --device takes a BSD name (disk5, /dev/rdisk5), a selector from --list
 * (id:...), an IOKit class and index (IODVDServices/0), or "auto" for the first
 * burner found.
 *
 * Status line:
 *   STATUS=0x00 SERVICE=0x.. TRANSFERRED=n IOR=0x.. SENSE_HEX=..
 *
 * Exit codes: 0 good, 2 the drive reported an error, 3 could not talk to the
 * drive, 4 the drive is in use (usually a mounted disc), 64 bad arguments.
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <mach/mach.h>
#include <mach/mach_error.h>
#include <CoreFoundation/CoreFoundation.h>
#include <IOKit/IOKitLib.h>
#include <IOKit/IOBSD.h>
#include <IOKit/IOCFPlugIn.h>
#include <IOKit/scsi/SCSITaskLib.h>

enum { EXIT_GOOD = 0, EXIT_DRIVE_ERROR = 2, EXIT_TRANSPORT = 3, EXIT_BUSY = 4, EXIT_USAGE = 64 };

/* The connection type SCSITaskLib opens. Only used to explain a failure. */
enum { kSCSITaskLibConnectionType = 12 };

#define MAX_TRANSFER (1024 * 1024)

typedef struct {
    io_service_t service;
    IOCFPlugInInterface **plugin;
    MMCDeviceInterface **mmc;
    SCSITaskDeviceInterface **device;
    int exclusive;
} Drive;

typedef struct {
    IOReturn ior;
    SCSITaskStatus status;
    SCSIServiceResponse service;
    UInt64 transferred;
    SCSI_Sense_Data sense;
} Reply;

/* ---- finding the drive ------------------------------------------------ */

static CFMutableDictionaryRef match_burners(void) {
    CFMutableDictionaryRef outer = CFDictionaryCreateMutable(kCFAllocatorDefault, 0,
        &kCFTypeDictionaryKeyCallBacks, &kCFTypeDictionaryValueCallBacks);
    CFMutableDictionaryRef inner = CFDictionaryCreateMutable(kCFAllocatorDefault, 0,
        &kCFTypeDictionaryKeyCallBacks, &kCFTypeDictionaryValueCallBacks);
    CFDictionarySetValue(inner, CFSTR(kIOPropertySCSITaskDeviceCategory),
                         CFSTR(kIOPropertySCSITaskAuthoringDevice));
    CFDictionarySetValue(outer, CFSTR(kIOPropertyMatchKey), inner);
    CFRelease(inner);
    return outer;
}

/* The disc's BSD name is published by a child of the drive's service. */
static int has_bsd_name(io_service_t service, const char *want) {
    char name[64] = "";
    CFTypeRef value = IORegistryEntrySearchCFProperty(service, kIOServicePlane,
        CFSTR(kIOBSDNameKey), kCFAllocatorDefault, kIORegistryIterateRecursively);
    if (!value) return 0;
    if (CFGetTypeID(value) == CFStringGetTypeID())
        CFStringGetCString((CFStringRef)value, name, sizeof name, kCFStringEncodingUTF8);
    CFRelease(value);
    return strcmp(name, want) == 0;
}

static io_service_t find_drive(const char *spec) {
    CFMutableDictionaryRef match;
    const char *bsd = NULL, *slash = strstr(spec, "Services/");
    long index = 0;

    if (slash) {                                    /* IODVDServices/0 */
        char class_name[64];
        size_t n = (size_t)(slash - spec) + strlen("Services");
        if (n >= sizeof class_name) return IO_OBJECT_NULL;
        memcpy(class_name, spec, n);
        class_name[n] = '\0';
        index = strtol(spec + n + 1, NULL, 10);
        match = IOServiceMatching(class_name);
    } else if (!strncmp(spec, "id:", 3)) {          /* from --list */
        match = IORegistryEntryIDMatching(strtoull(spec + 3, NULL, 16));
    } else {
        if (strcmp(spec, "auto") != 0) {            /* disk5, /dev/rdisk5 */
            bsd = strncmp(spec, "/dev/", 5) ? spec : spec + 5;
            if (!strncmp(bsd, "rdisk", 5)) bsd++;
        }
        match = match_burners();
    }

    io_iterator_t it = IO_OBJECT_NULL;
    io_service_t service, found = IO_OBJECT_NULL;
    if (!match || IOServiceGetMatchingServices(kIOMainPortDefault, match, &it) != KERN_SUCCESS)
        return IO_OBJECT_NULL;
    while (!found && (service = IOIteratorNext(it)) != IO_OBJECT_NULL) {
        if (bsd ? has_bsd_name(service, bsd) : index-- == 0) found = service;
        else IOObjectRelease(service);
    }
    IOObjectRelease(it);
    return found;
}

/* ---- listing drives --------------------------------------------------- */

/* Copies a string out of a CFString, or an empty string. */
static void copy_text(CFTypeRef value, char *out, size_t size) {
    out[0] = '\0';
    if (value && CFGetTypeID(value) == CFStringGetTypeID())
        CFStringGetCString((CFStringRef)value, out, (CFIndex)size, kCFStringEncodingUTF8);
    size_t n = strlen(out);
    while (n > 0 && out[n - 1] == ' ') out[--n] = '\0';
    for (char *p = out; *p; p++)
        if (*p == '\t' || *p == '\n') *p = ' ';
}

/* Reads one property of the drive, or of the disc below it. */
static void copy_property(io_service_t service, CFStringRef key, char *out, size_t size) {
    CFTypeRef value = IORegistryEntrySearchCFProperty(service, kIOServicePlane, key,
        kCFAllocatorDefault, kIORegistryIterateRecursively);
    copy_text(value, out, size);
    if (value) CFRelease(value);
}

/* Reads a number from whatever the drive is plugged in through. 0 if there is none. */
static int parent_number(io_service_t service, CFStringRef key) {
    SInt32 number = 0;
    CFTypeRef value = IORegistryEntrySearchCFProperty(service, kIOServicePlane, key,
        kCFAllocatorDefault, kIORegistryIterateRecursively | kIORegistryIterateParents);
    if (value && CFGetTypeID(value) == CFNumberGetTypeID())
        CFNumberGetValue((CFNumberRef)value, kCFNumberSInt32Type, &number);
    if (value) CFRelease(value);
    return number;
}

static int list_drives(void) {
    static const char *const names[] = { "Vendor Name", "Product Name", "Product Revision Level" };
    io_iterator_t it = IO_OBJECT_NULL;
    io_service_t service;

    if (IOServiceGetMatchingServices(kIOMainPortDefault, match_burners(), &it) != KERN_SUCCESS)
        return EXIT_TRANSPORT;
    while ((service = IOIteratorNext(it)) != IO_OBJECT_NULL) {
        io_name_t class_name = "";
        char text[128];
        uint64_t id = 0;
        IORegistryEntryGetRegistryEntryID(service, &id);
        IOObjectGetClass(service, class_name);
        printf("id:%llx\t%s", (unsigned long long)id, class_name);

        copy_property(service, CFSTR(kIOBSDNameKey), text, sizeof text);
        printf("\t%s", text);

        CFTypeRef info = IORegistryEntryCreateCFProperty(service, CFSTR("Device Characteristics"),
                                                         kCFAllocatorDefault, 0);
        int usable = info && CFGetTypeID(info) == CFDictionaryGetTypeID();
        for (int i = 0; i < 3; i++) {
            CFStringRef key = CFStringCreateWithCString(kCFAllocatorDefault, names[i],
                                                        kCFStringEncodingUTF8);
            copy_text(usable ? CFDictionaryGetValue((CFDictionaryRef)info, key) : NULL,
                      text, sizeof text);
            CFRelease(key);
            printf("\t%s", text);
        }
        if (info) CFRelease(info);

        copy_property(service, CFSTR("Type"), text, sizeof text);
        printf("\t%s", text);

        info = IORegistryEntryCreateCFProperty(service, CFSTR("Protocol Characteristics"),
                                               kCFAllocatorDefault, 0);
        usable = info && CFGetTypeID(info) == CFDictionaryGetTypeID();
        copy_text(usable ? CFDictionaryGetValue((CFDictionaryRef)info, CFSTR("Physical Interconnect"))
                         : NULL, text, sizeof text);
        if (info) CFRelease(info);
        printf("\t%s", text);
        /* The USB number tells who really made a drive. The same model can come from two. */
        int maker = parent_number(service, CFSTR("idVendor"));
        if (maker) printf(" %04x:%04x", (unsigned)maker, (unsigned)parent_number(service, CFSTR("idProduct")));
        printf("\n");
        IOObjectRelease(service);
    }
    IOObjectRelease(it);
    return EXIT_GOOD;
}

/* ---- opening and closing ---------------------------------------------- */

static int fail(const char *what, IOReturn ior, int code) {
    printf("ERROR=%s IOR=0x%08x\n", what, (unsigned)ior);
    fprintf(stderr, "macscsi: %s: 0x%08x %s\n", what, (unsigned)ior, mach_error_string(ior));
    return code;
}

/* IOCreatePlugInInterfaceForService() reports any failure to start as
 * kIOReturnNoResources. Open the same connection directly to see what the
 * kernel really said. */
static IOReturn underlying_error(io_service_t service) {
    io_connect_t connection = IO_OBJECT_NULL;
    IOReturn kr = IOServiceOpen(service, mach_task_self(), kSCSITaskLibConnectionType, &connection);
    if (kr == kIOReturnSuccess) IOServiceClose(connection);
    return kr;
}

static void close_drive(Drive *d) {
    if (d->exclusive) (*d->device)->ReleaseExclusiveAccess(d->device);
    if (d->device) (*d->device)->Release(d->device);
    if (d->mmc) (*d->mmc)->Release(d->mmc);
    if (d->plugin) IODestroyPlugInInterface(d->plugin);
    if (d->service) IOObjectRelease(d->service);
    memset(d, 0, sizeof *d);
}

static int open_drive(Drive *d, const char *spec, int shared) {
    SInt32 score = 0;
    IOReturn kr;

    d->service = find_drive(spec);
    if (!d->service) {
        fprintf(stderr, "macscsi: no optical drive matches '%s'\n", spec);
        return fail("no_such_drive", kIOReturnNoDevice, EXIT_TRANSPORT);
    }

    kr = IOCreatePlugInInterfaceForService(d->service, kIOMMCDeviceUserClientTypeID,
                                           kIOCFPlugInInterfaceID, &d->plugin, &score);
    if (kr != kIOReturnSuccess || !d->plugin) {
        IOReturn real = underlying_error(d->service);
        fprintf(stderr, "macscsi: macOS would not open the drive. If this folder is inside "
                "Desktop, Documents or Downloads, move it elsewhere and try again: macOS "
                "restricts drive access for programs run from there.\n");
        return fail("plugin_failed", real != kIOReturnSuccess ? real : kr, EXIT_TRANSPORT);
    }

    HRESULT hr = (*d->plugin)->QueryInterface(d->plugin,
        CFUUIDGetUUIDBytes(kIOMMCDeviceInterfaceID), (LPVOID *)&d->mmc);
    if (hr != S_OK || !d->mmc) return fail("no_mmc_interface", kIOReturnUnsupported, EXIT_TRANSPORT);

    if (shared) return EXIT_GOOD;

    d->device = (*d->mmc)->GetSCSITaskDeviceInterface(d->mmc);
    if (!d->device) return fail("no_task_interface", kIOReturnUnsupported, EXIT_TRANSPORT);

    kr = (*d->device)->ObtainExclusiveAccess(d->device);
    if (kr != kIOReturnSuccess) {
        fprintf(stderr, "macscsi: the drive is in use. If the disc is mounted, run: "
                "diskutil unmountDisk <disk>\n");
        return fail("exclusive_busy", kr, EXIT_BUSY);
    }
    d->exclusive = 1;
    return EXIT_GOOD;
}

/* ---- running commands ------------------------------------------------- */

static Reply run_command(Drive *d, UInt8 *cdb, int cdb_len, void *data, size_t len, int dir,
                         UInt32 timeout_ms) {
    Reply r;
    memset(&r, 0, sizeof r);
    r.status = kSCSITaskStatus_No_Status;
    r.ior = kIOReturnNoMemory;

    SCSITaskInterface **task = (*d->device)->CreateSCSITask(d->device);
    if (!task) return r;

    SCSITaskSGElement range;
    memset(&range, 0, sizeof range);
    range.address = (uintptr_t)data;
    range.length = len;

    r.ior = (*task)->SetCommandDescriptorBlock(task, cdb, (UInt8)cdb_len);
    if (r.ior == kIOReturnSuccess && len > 0)
        r.ior = (*task)->SetScatterGatherEntries(task, &range, 1, len, (UInt8)dir);
    if (r.ior == kIOReturnSuccess)
        r.ior = (*task)->SetTimeoutDuration(task, timeout_ms);
    if (r.ior == kIOReturnSuccess)
        r.ior = (*task)->ExecuteTaskSync(task, &r.sense, &r.status, &r.transferred);
    (*task)->GetSCSIServiceResponse(task, &r.service);
    (*task)->Release(task);
    return r;
}

/* The commands that Apple's MMCDeviceInterface sends for a program that has not taken
 * the drive over. It has a call for each, so the command is taken apart again here. It
 * does not say how much the drive sent. The replies hold their own length. */
static Reply ask(Drive *d, const UInt8 *c, void *data, size_t len) {
    MMCDeviceInterface **m = d->mmc;
    UInt32 number = (UInt32)c[2] << 24 | (UInt32)c[3] << 16 | (UInt32)c[4] << 8 | c[5];
    UInt16 size = (UInt16)(len > 0xFFFF ? 0xFFFF : len);
    Reply r;
    memset(&r, 0, sizeof r);
    r.status = kSCSITaskStatus_No_Status;
    r.ior = kIOReturnUnsupported;
    switch (c[0]) {
    case 0x00: r.ior = (*m)->TestUnitReady(m, &r.status, &r.sense); break;
    case 0x12: r.ior = (*m)->Inquiry(m, data, size, &r.status, &r.sense); break;
    case 0x23: r.ior = (*m)->ReadFormatCapacities(m, data, size, &r.status, &r.sense); break;
    case 0x43: r.ior = (*m)->ReadTableOfContents(m, c[1] >> 1 & 1, c[2] & 15, c[6], data, size, &r.status, &r.sense); break;
    case 0x46: r.ior = (*m)->GetConfiguration(m, c[1] & 3, (UInt16)(c[2] << 8 | c[3]), data, size, &r.status, &r.sense); break;
    case 0x51: r.ior = (*m)->ReadDiscInformation(m, data, size, &r.status, &r.sense); break;
    case 0x52: r.ior = (*m)->ReadTrackInformation(m, c[1] & 3, number, data, size, &r.status, &r.sense); break;
    case 0x5A: r.ior = (*m)->ModeSense10(m, c[1] >> 4 & 1, c[1] >> 3 & 1, c[2] >> 6, c[2] & 63, data, size,
                                         &r.status, &r.sense); break;
    case 0xAC: r.ior = (*m)->GetPerformanceV2(m, c[1] & 31, number, (UInt16)(c[8] << 8 | c[9]), c[10], data, size,
                                              &r.status, &r.sense); break;
    case 0xAD: if (!(c[1] & 15))        /* it cannot ask about Blu-ray discs */
                   r.ior = (*m)->ReadDVDStructure(m, number, c[6], c[7], data, size, &r.status, &r.sense);
               break;
    }
    r.service = r.ior == kIOReturnSuccess ? kSCSIServiceResponse_TASK_COMPLETE : r.service;
    r.transferred = r.ior == kIOReturnSuccess && r.status == kSCSITaskStatus_GOOD ? size : 0;
    return r;
}

static void print_reply(const Reply *r) {
    const unsigned char *sense = (const unsigned char *)&r->sense;
    printf("STATUS=0x%02x SERVICE=0x%02x TRANSFERRED=%llu IOR=0x%08x SENSE_HEX=",
           (unsigned)r->status, (unsigned)r->service, (unsigned long long)r->transferred,
           (unsigned)r->ior);
    for (size_t i = 0; i < 18; i++) printf("%02x", sense[i]);
    putchar('\n');
}

/* ---- parsing arguments ------------------------------------------------ */

static int hex_digit(int c) {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}

/* Returns the number of bytes, or -1 if s is not whole hex bytes that fit. */
static long parse_hex(const char *s, UInt8 *out, size_t cap) {
    size_t n = 0;
    for (; *s; s += 2, n++) {
        int hi = hex_digit(s[0]), lo = hi < 0 ? -1 : hex_digit(s[1]);
        if (lo < 0 || n >= cap) return -1;
        out[n] = (UInt8)(hi << 4 | lo);
    }
    return (long)n;
}

/* SCSITaskLib only accepts these command lengths. */
static int parse_cdb(const char *hex, UInt8 cdb[16]) {
    long n = parse_hex(hex, cdb, 16);
    return n == 6 || n == 10 || n == 12 || n == 16 ? (int)n : -1;
}

static int parse_dir(const char *s) {
    if (!strcasecmp(s, "in")) return kSCSIDataTransfer_FromTargetToInitiator;
    if (!strcasecmp(s, "out")) return kSCSIDataTransfer_FromInitiatorToTarget;
    if (!strcasecmp(s, "none")) return kSCSIDataTransfer_NoDataTransfer;
    return -1;
}

static int run_session(Drive *d, int shared) {
    UInt8 *data = malloc(MAX_TRANSFER);
    char *line = NULL;
    size_t cap = 0;
    if (!data) return EXIT_TRANSPORT;

    puts("READY");
    fflush(stdout);
    while (getline(&line, &cap, stdin) > 0) {
        char *save = NULL;
        const char *cdb_hex = strtok_r(line, " \n", &save);
        const char *dir_name = strtok_r(NULL, " \n", &save);
        const char *len_text = strtok_r(NULL, " \n", &save);
        const char *timeout_text = strtok_r(NULL, " \n", &save);
        UInt8 cdb[16];
        int cdb_len = cdb_hex ? parse_cdb(cdb_hex, cdb) : -1;
        int dir = dir_name ? parse_dir(dir_name) : -1;
        long len = len_text ? strtol(len_text, NULL, 10) : -1;
        long timeout = timeout_text ? strtol(timeout_text, NULL, 10) : -1;
        Reply r;

        int ok = cdb_len > 0 && dir >= 0 && len >= 0 && len <= MAX_TRANSFER && timeout > 0;
        if (ok) memset(data, 0, (size_t)len);
        if (dir == kSCSIDataTransfer_FromInitiatorToTarget && len > 0) {
            /* The bytes follow in any case, so without them there is no telling where the next line starts */
            if (len > MAX_TRANSFER || fread(data, 1, (size_t)len, stdin) != (size_t)len) break;
        }
        if (ok && shared) {
            r = ask(d, cdb, data, (size_t)len);
        } else if (ok) {
            r = run_command(d, cdb, cdb_len, data, dir == kSCSIDataTransfer_NoDataTransfer ? 0 : (size_t)len,
                            dir, (UInt32)timeout);
        } else {
            memset(&r, 0, sizeof r);
            r.status = kSCSITaskStatus_No_Status;
            r.ior = kIOReturnBadArgument;
        }
        if (dir != kSCSIDataTransfer_FromTargetToInitiator) r.transferred = 0;
        if (r.transferred > (UInt64)(len > 0 ? len : 0)) r.transferred = (UInt64)(len > 0 ? len : 0);
        print_reply(&r);
        fwrite(data, 1, (size_t)r.transferred, stdout);
        fflush(stdout);
    }
    free(line);
    free(data);
    return EXIT_GOOD;
}

static int run_once(Drive *d, UInt8 *cdb, int cdb_len, size_t len, int dir, UInt32 timeout_ms,
                    const char *data_in, const char *data_out) {
    UInt8 *data = calloc(1, len ? len : 1);
    if (!data) return EXIT_TRANSPORT;

    if (dir == kSCSIDataTransfer_FromInitiatorToTarget) {
        FILE *f = data_in ? fopen(data_in, "rb") : NULL;
        size_t got = f ? fread(data, 1, len, f) : 0;
        if (f) fclose(f);
        if (got != len) {
            fprintf(stderr, "macscsi: --data-in must supply %zu bytes\n", len);
            free(data);
            return EXIT_USAGE;
        }
    }
    Reply r = run_command(d, cdb, cdb_len, data, len, dir, timeout_ms);
    print_reply(&r);
    if (data_out && dir == kSCSIDataTransfer_FromTargetToInitiator && r.transferred > 0) {
        FILE *f = fopen(data_out, "wb");
        if (f) {
            fwrite(data, 1, (size_t)(r.transferred < len ? r.transferred : len), f);
            fclose(f);
        }
    }
    free(data);
    if (r.ior != kIOReturnSuccess) return EXIT_TRANSPORT;
    return r.status == kSCSITaskStatus_GOOD ? EXIT_GOOD : EXIT_DRIVE_ERROR;
}

static int usage(void) {
    fprintf(stderr,
        "usage: macscsi --list\n"
        "       macscsi --device disk5|IODVDServices/0|auto --session [--shared]\n"
        "       macscsi --device SPEC --cdb HEX [--alloc N] [--dir in|out|none]\n"
        "               [--timeout-ms N] [--data-out FILE] [--data-in FILE]\n"
        "A command is 6, 10, 12 or 16 bytes. Example, INQUIRY:\n"
        "       macscsi --device disk5 --cdb 120000002400 --alloc 36 --data-out inquiry.bin\n");
    return EXIT_USAGE;
}

int main(int argc, char **argv) {
    const char *device = NULL, *cdb_hex = NULL, *data_in = NULL, *data_out = NULL;
    long len = 0, timeout_ms = 30000;
    int session = 0, shared = 0, dir = kSCSIDataTransfer_FromTargetToInitiator;
    UInt8 cdb[16];
    int cdb_len = 0;

    for (int i = 1; i < argc; i++) {
        const char *arg = argv[i], *value = i + 1 < argc ? argv[i + 1] : NULL;
        if (!strcmp(arg, "--list")) return list_drives();
        if (!strcmp(arg, "--session")) { session = 1; continue; }
        if (!strcmp(arg, "--shared")) { shared = 1; continue; }
        if (!value) return usage();
        i++;
        if (!strcmp(arg, "--device")) device = value;
        else if (!strcmp(arg, "--cdb")) cdb_hex = value;
        else if (!strcmp(arg, "--alloc")) len = strtol(value, NULL, 10);
        else if (!strcmp(arg, "--timeout-ms")) timeout_ms = strtol(value, NULL, 10);
        else if (!strcmp(arg, "--data-in")) data_in = value;
        else if (!strcmp(arg, "--data-out")) data_out = value;
        else if (!strcmp(arg, "--dir")) { if ((dir = parse_dir(value)) < 0) return usage(); }
        else return usage();
    }
    if (!device || (!session && (!cdb_hex || shared))) return usage();
    if (!session) {
        cdb_len = parse_cdb(cdb_hex, cdb);
        if (cdb_len < 0 || len < 0 || len > MAX_TRANSFER || timeout_ms <= 0) return usage();
        if (dir == kSCSIDataTransfer_NoDataTransfer) len = 0;
    }

    Drive drive;
    memset(&drive, 0, sizeof drive);
    int code = open_drive(&drive, device, shared);
    if (code == EXIT_GOOD)
        code = session ? run_session(&drive, shared)
                       : run_once(&drive, cdb, cdb_len, (size_t)len, dir, (UInt32)timeout_ms,
                                  data_in, data_out);
    close_drive(&drive);
    return code;
}
