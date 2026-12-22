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
 * macscsi - minimal MMC/SCSI command runner using macOS IOKit's
 * SCSITaskDeviceInterface. This is the macOS equivalent of the
 * Windows ASPI/SPTI pass-through that tools like Nero DiscSpeed,
 * KProbe and ImgBurn use: it sends a raw CDB to an optical drive
 * and returns the data phase, task status and sense bytes.
 *
 * Usage:
 *   macscsi --device disk5|/dev/rdisk5|IODVDServices/0 \
 *           --cdb <hex bytes> --alloc <n> --dir in|out|none \
 *           [--timeout-ms 30000] [--data-out FILE] \
 *           [--data-in FILE] [--exclusive 1]
 *
 * Output (stdout, KEY=value lines):
 *   STATUS=0x00 SERVICE=0x.. TRANSFERRED=<n> SENSE_HEX=<hex> IOR=0x..
 *
 * Exit codes: 0 = GOOD status, 2 = CHECK CONDITION, 3 = transport/
 * routing failure, 4 = exclusive access busy (volume still mounted).
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <ctype.h>
#include <stdint.h>
#include <mach/mach.h>
#include <CoreFoundation/CoreFoundation.h>
#include <IOKit/IOKitLib.h>
#include <IOKit/IOBSD.h>
#include <IOKit/IOTypes.h>
#include <IOKit/scsi/SCSITaskLib.h>

static void usage(const char *argv0) {
    fprintf(stderr,
        "usage: %s --device SPEC --cdb HEX --alloc N --dir in|out|none\n"
        "          [--timeout-ms N] [--data-out FILE] [--data-in FILE]\n"
        "          [--exclusive 0|1]\n", argv0);
}

static int hexval(int c) {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}

static int parse_hex(const char *s, unsigned char *out, size_t cap) {
    size_t len = strlen(s), i, n = 0;
    while (len && (s[len-1] == ' ' || s[len-1] == ':')) len--;
    for (i = 0; i + 1 < len && n < cap; i += 2) {
        int hi = hexval((unsigned char)s[i]), lo = hexval((unsigned char)s[i+1]);
        if (hi < 0 || lo < 0) return -1;
        out[n++] = (unsigned char)((hi << 4) | lo);
    }
    return (int)n;
}

/* Try to obtain an SCSITaskDeviceInterface for a specific IOService. */
static SCSITaskDeviceInterface **open_task_interface(io_service_t service) {
    /* pluginType candidates: the device interface UUID itself, and the
     * SCSITaskLib factory UUID (SDKs/merges differ in which is registered). */
    CFUUIDRef plugin_types[3] = { kIOSCSITaskDeviceInterfaceID,
                                  kIOSCSITaskLibFactoryID,
                                  kIOMMCDeviceUserClientTypeID };
    int dbg = getenv("MACSCSI_DEBUG") != NULL;
    for (int t = 0; t < 3; t++) {
        IOCFPlugInInterface **plugin = NULL;
        SCSITaskDeviceInterface **iface = NULL;
        SInt32 score = 0;
        kern_return_t kr = IOCreatePlugInInterfaceForService(
            service, plugin_types[t],
            kIOSCSITaskDeviceInterfaceID, &plugin, &score);
        if (dbg) fprintf(stderr, "macscsi[debug] IOCreatePlugIn type#%d kr=0x%08x plugin=%p score=%d\n", t, kr, (void*)plugin, (int)score);
        if (kr != kIOReturnSuccess || plugin == NULL) continue;
        kr = (*plugin)->QueryInterface(plugin,
                 CFUUIDGetUUIDBytes(kIOSCSITaskDeviceInterfaceID),
                 (LPVOID *)&iface);
        (*plugin)->Release(plugin);
        if (dbg) fprintf(stderr, "macscsi[debug] QueryInterface kr=0x%08x iface=%p\n", kr, (void*)iface);
        if (kr != kIOReturnSuccess) continue;
        return iface;
    }
    return NULL;
}

/* Find the service named e.g. IODVDServices, picking the nth (0-based). */
static io_service_t find_named_service(const char *class_name, int index) {
    io_iterator_t iter = 0;
    io_service_t result = IO_OBJECT_NULL;
    int i = 0;
    if (IOServiceGetMatchingServices(kIOMainPortDefault,
            IOServiceMatching(class_name), &iter) != kIOReturnSuccess)
        return IO_OBJECT_NULL;
    io_service_t s;
    while ((s = IOIteratorNext(iter)) != IO_OBJECT_NULL) {
        if (i == index) { result = s; break; }
        IOObjectRelease(s);
        i++;
    }
    IOObjectRelease(iter);
    return result;
}

/* Walk from a BSD-name object up its parent chain trying to attach a
 * SCSITask interface at each level (the user client normally hangs off
 * an IOSCSI*PeripheralDevice ancestor of the IOBlockStorageDevice). */
static io_service_t find_bsd_service(const char *bsd_name,
                                     SCSITaskDeviceInterface ***out_iface) {
    io_object_t obj = IO_OBJECT_NULL;
    io_service_t cur;
    obj = IOServiceGetMatchingService(kIOMainPortDefault,
            IOBSDNameMatching(mach_task_self(), 0, bsd_name));
    if (obj == IO_OBJECT_NULL)
        return IO_OBJECT_NULL;
    cur = (io_service_t)obj;
    for (int depth = 0; depth < 12; depth++) {
        SCSITaskDeviceInterface **iface = open_task_interface(cur);
        if (iface) { *out_iface = iface; return cur; }
        io_service_t parent = IO_OBJECT_NULL;
        if (IORegistryEntryGetParentEntry(cur, kIOServicePlane, &parent)
                != kIOReturnSuccess || parent == IO_OBJECT_NULL)
            break;
        IOObjectRelease(cur);
        cur = parent;
    }
    IOObjectRelease(cur);
    return IO_OBJECT_NULL;
}

int main(int argc, char **argv) {
    const char *device = NULL, *cdb_hex = NULL, *data_out = NULL, *data_in = NULL;
    long alloc = 0, timeout_ms = 30000;
    int dir = kSCSIDataTransfer_FromTargetToInitiator, exclusive = 1;

    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--device") && i+1 < argc) device = argv[++i];
        else if (!strcmp(argv[i], "--cdb") && i+1 < argc) cdb_hex = argv[++i];
        else if (!strcmp(argv[i], "--alloc") && i+1 < argc) alloc = atol(argv[++i]);
        else if (!strcmp(argv[i], "--timeout-ms") && i+1 < argc) timeout_ms = atol(argv[++i]);
        else if (!strcmp(argv[i], "--data-out") && i+1 < argc) data_out = argv[++i];
        else if (!strcmp(argv[i], "--data-in") && i+1 < argc) data_in = argv[++i];
        else if (!strcmp(argv[i], "--exclusive") && i+1 < argc) exclusive = atoi(argv[++i]);
        else if (!strcmp(argv[i], "--dir") && i+1 < argc) {
            const char *d = argv[++i];
            if (!strcasecmp(d, "in")) dir = kSCSIDataTransfer_FromTargetToInitiator;
            else if (!strcasecmp(d, "out")) dir = kSCSIDataTransfer_FromInitiatorToTarget;
            else if (!strcasecmp(d, "none")) { dir = kSCSIDataTransfer_NoDataTransfer; alloc = 0; }
            else { usage(argv[0]); return 64; }
        } else { usage(argv[0]); return 64; }
    }
    if (!device || !cdb_hex) { usage(argv[0]); return 64; }

    unsigned char cdb[16];
    int cdb_len = parse_hex(cdb_hex, cdb, sizeof(cdb));
    if (cdb_len <= 0) { fprintf(stderr, "bad --cdb hex\n"); return 64; }

    /* Resolve device -> service + task interface */
    io_service_t service = IO_OBJECT_NULL;
    SCSITaskDeviceInterface **dev_iface = NULL;

    if (strstr(device, "Services/") != NULL) {
        char class_name[64];
        const char *slash = strchr(device, '/');
        size_t clen = (size_t)(slash - device);
        if (clen >= sizeof(class_name)) return 64;
        memcpy(class_name, device, clen); class_name[clen] = '\0';
        int idx = atoi(slash + 1);
        service = find_named_service(class_name, idx);
        if (service != IO_OBJECT_NULL)
            dev_iface = open_task_interface(service);
    } else {
        /* BSD name: accept disk5, rdisk5, /dev/disk5, /dev/rdisk5 */
        char bsd[32];
        const char *p = device;
        if (!strncmp(p, "/dev/", 5)) p += 5;
        if (!strncmp(p, "rdisk", 5)) p += 1; /* rdisk5 -> disk5 */
        snprintf(bsd, sizeof(bsd), "%s", p);
        service = find_bsd_service(bsd, &dev_iface);
    }
    if (service == IO_OBJECT_NULL || dev_iface == NULL) {
        printf("STATUS=0xff IOR=0xe00002c0 ERROR=no_task_interface\n");
        fprintf(stderr, "macscsi: could not obtain SCSITaskDeviceInterface for '%s'\n", device);
        return 3;
    }

    if (exclusive) {
        IOReturn kr = (*dev_iface)->ObtainExclusiveAccess(dev_iface);
        if (kr != kIOReturnSuccess) {
            printf("STATUS=0xff IOR=0x%08x ERROR=exclusive_busy\n", kr);
            fprintf(stderr, "macscsi: ObtainExclusiveAccess failed 0x%08x "
                    "(is the volume still mounted? try: diskutil unmountDisk /dev/%s)\n",
                    kr, device);
            if (service != IO_OBJECT_NULL) IOObjectRelease(service);
            return 4;
        }
    }

    unsigned char *buffer = NULL;
    if (alloc > 0) {
        buffer = calloc(1, (size_t)alloc);
        if (!buffer) { fprintf(stderr, "out of memory\n"); return 3; }
        if (dir == kSCSIDataTransfer_FromInitiatorToTarget && data_in) {
            FILE *f = fopen(data_in, "rb");
            if (f) { (void)fread(buffer, 1, (size_t)alloc, f); fclose(f); }
        }
    }

    SCSITaskInterface **task = (*dev_iface)->CreateSCSITask(dev_iface);
    if (!task) {
        fprintf(stderr, "macscsi: CreateSCSITask failed\n");
        free(buffer);
        return 3;
    }
    (*task)->SetCommandDescriptorBlock(task, cdb, (UInt8)cdb_len);
    if (alloc > 0) {
        SCSITaskSGElement sg;
        memset(&sg, 0, sizeof(sg));
        sg.address = (mach_vm_address_t)(uintptr_t)buffer;
        sg.length = (mach_vm_size_t)alloc;
        (*task)->SetScatterGatherEntries(task, &sg, 1, (UInt64)alloc, (UInt8)dir);
    }
    (*task)->SetTimeoutDuration(task, (UInt32)timeout_ms);
    (*task)->SetTaskAttribute(task, kSCSITask_SIMPLE);

    unsigned char sense_raw[32];
    memset(sense_raw, 0, sizeof(sense_raw));
    SCSI_Sense_Data *sense = (SCSI_Sense_Data *)sense_raw;
    SCSITaskStatus status = kSCSITaskStatus_No_Status;
    UInt64 transferred = 0;
    IOReturn kr = (*task)->ExecuteTaskSync(task, sense, &status, &transferred);

    SCSIServiceResponse service_resp = 0;
    (*task)->GetSCSIServiceResponse(task, &service_resp);

    printf("STATUS=0x%02x SERVICE=0x%02x TRANSFERRED=%llu IOR=0x%08x SENSE_HEX=",
           status, service_resp, (unsigned long long)transferred, kr);
    for (size_t i = 0; i < 18; i++) printf("%02x", sense_raw[i]);
    printf("\n");

    if (data_out && buffer && transferred > 0) {
        FILE *f = fopen(data_out, "wb");
        if (f) { fwrite(buffer, 1, (size_t)transferred, f); fclose(f); }
    }

    (*task)->Release(task);
    if (exclusive) (*dev_iface)->ReleaseExclusiveAccess(dev_iface);
    (*dev_iface)->Release(dev_iface);
    if (service != IO_OBJECT_NULL) IOObjectRelease(service);
    free(buffer);

    if (kr != kIOReturnSuccess) return 3;
    return (status == kSCSITaskStatus_GOOD) ? 0 : 2;
}
