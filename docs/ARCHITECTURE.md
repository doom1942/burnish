# Architecture: ASPI on Windows vs. the macOS equivalents

Nero DiscSpeed, Lite-On KProbe and ImgBurn quality scans do two different
things that are worth separating, because they have very different answers
on macOS:

1. **Standard MMC commands** (INQUIRY, READ TOC/Disc Info, transfer-rate
   reads, seek timing, blank/format, write) — portable protocol, needs a
   pass-through transport.
2. **PIE/PIF "quality" numbers** (parity inner/outer errors per sector,
   jitter, beta) — *not* standard MMC. Each chipset family exposes these
   through proprietary vendor commands that only that family's firmware
   implements. This is the chipset-specific part.

## The Windows stack (what DiscSpeed/KProbe use)

```
DiscSpeed / KProbe / ImgBurn
        |
   ASPI32  or  SPTI (IOCTL_SCSI_PASS_THROUGH[_DIRECT])
        |
   ATAPI drive (IDE/SATA/USB bridge)
```

- **ASPI** (Adaptec's old layer, kept alive by drivers) and **SPTI**
  (built into Windows) both let a user-mode program hand the drive an
  arbitrary 6/10/12/16-byte CDB and get back the data phase + sense data.
- For quality scans, the CDBs are **vendor-specific**: Lite-On drives
  answer proprietary ATAPI commands that dump internal error-counter
  buffers (KProbe is literally built around Lite-On's diagnostic
  registers); Pioneer and BenQ have their own vendor command sets, which
  is why DiscSpeed's quality scan lists supported drives model by model.
  USB drives can support this too (see "USB drives" below).

## The macOS equivalents

| Layer | Windows analogue | Notes |
|---|---|---|
| **IOKit `SCSITaskDeviceInterface`** (used here, `src/macscsi.c`) | ASPI / SPTI | The direct equivalent: user-space raw CDB pass-through to an ATAPI device (`IODVDServices`, `IOCompactDiscServices`, `IOSCSIPeripheralDeviceType05` services). `ObtainExclusiveAccess()` quiesces the kernel storage driver — and returns *busy* while a volume is mounted, so tests unmount first (`diskutil unmountDisk`, i.e. DiskArbitration). This is the transport cdrtools/libscg (`cdrecord`, `readcd`) and libburn use on macOS. |
| `MMCDeviceInterface` (IOKit) | SPTI subset | Apple's convenience wrappers for a few safe MMC commands (INQUIRY, tray, mode sense…) without exclusive access. Too limited for diagnostics by itself, but it is the way in: on an optical drive, `SCSITaskDeviceInterface` can only be obtained through it. |
| **DiskArbitration framework** | Windows volume notifications | Mount/unmount/eject arbitration and callbacks. Control plane only — it cannot send CDBs, but it is what you ask to unmount a disc so `SCSITask` exclusive access succeeds. |
| `/dev/rdiskN` block device | `\\.\X:` handle | Plain sequential block I/O. Fine for transfer-rate/surface scans (after unmount), useless for vendor commands, and on modern macOS opening it RDWR is often denied even for root unless the volume is unmounted — which is why this project reads via the block device only for bulk scans and uses `SCSITask` for commands. |
| DiscBurn framework (`DiscBurning` / `DB` classes) | IMAPI (Windows image burning) | Apple's now-private/deprecated burning SPI behind Finder/Disk Utility optical burning. Not a public diagnostics API; not used here. |
| Raw USB (`IOUSBHost`, DriverKit system extensions) | USB bus-level access | The nuclear option: talk CBW/CSW directly to the USB mass-storage bridge, bypassing the storage stack entirely. On current macOS this needs a DriverKit extension for open access to devices; Not needed here, because `SCSITaskLib` already sends vendor commands. |
| `drutil` | — | Deprecated CLI; segfaults on unsupported drives. Not used. |

### Opening an optical drive

The calls have to be made in this order:

1. `IOCreatePlugInInterfaceForService(service, kIOMMCDeviceUserClientTypeID,
   kIOCFPlugInInterfaceID, ...)`
2. `QueryInterface(kIOMMCDeviceInterfaceID)`
3. `GetSCSITaskDeviceInterface()`
4. `ObtainExclusiveAccess()`

Version 0.1.0 asked step 1 for `kIOSCSITaskDeviceInterfaceID`. The optical
drive plug-in does not offer that interface, so the call failed with
`kIOReturnNoResources`. That was mistaken for a macOS 15 restriction. It is
not one, and no private API is needed.

The same error has a second, unrelated cause. redumper's documentation reports
it when a program is run from Desktop, Documents or Downloads. `macscsi` looks
up the underlying error and says so.

### Holding the drive

When a program releases the drive, macOS sees the disc again and mounts it. A
scan therefore has to keep one connection from start to finish, which is what
`macscsi --session` is for: commands in on stdin, replies out on stdout.
`MMCSession` in `src/pitglyph.py` wraps it.

So the transport question has a clean answer: **`SCSITaskDeviceInterface`
is macOS's ASPI/SPTI.** Everything DiscSpeed does with standard MMC
commands can be done through it, and this project's `macscsi` helper is a
thin, scriptable wrapper around exactly that.

## Error counts (PIE/PIF)

MMC has no command for these, so each chipset family has its own.

### Lite-On and other MediaTek-based drives (implemented)

| | |
|---|---|
| Command | `F3 0E 00 00 00 00 00 00 10 00 00 00`, 16 bytes in |
| Byte 8 | Sectors per reading. `10h` is 16, one ECC block |
| Reply 0-3 | Sector number, big-endian |
| Reply 4-5 | PI errors |
| Reply 6-7 | PI failures |

Seek to the start, then repeat. Each call reads the next block and returns its
counts. The command only reads, but some drives that do not support it may hang
until they are unplugged.

The command format was learned from QPxTool's Lite-On plug-in. The code here
was written separately. QPxTool is GPL and this project is Apache-2.0, so its
code must not be copied in.

### USB drives

USB does not rule this out. MyCE's review of the Lite-On eTAU108, a USB slim
drive, says it reports PI errors, PI failures and jitter to DiscSpeed and Opti
Drive Control. QPxTool's notes list a Samsung USB drive, the SE-506CB, as
working with the command above.

The ASUS SDRW-08D2S-U has USB ID `1c6b:a223`, which the public USB ID list
assigns to the Lite-On eUAU108. Whether its firmware answers this command has
not been tested.

### Other chipsets (not implemented)

QPxTool has working plug-ins that show which commands to look at:

| Family | Commands |
|---|---|
| BenQ / Philips | `F8`, `F9`, `FD` |
| NEC / Optiarc | `F3` with sub-commands `01`, `02`, `03` |
| Pioneer | `3B` / `3C` (WRITE BUFFER / READ BUFFER) |
| Plextor | `EA` |

QPxTool does not read jitter from Lite-On drives. Finding that command would
take real reverse engineering, for example by capturing USB traffic while
DiscSpeed runs in a Windows virtual machine.

## Testing without a drive

`tests/fake_drive.c` stands in for IOKit and answers like a Lite-On-built USB
writer. It follows the same rules as Apple's plug-in about which interfaces
exist. `make test` links it with the real `macscsi.c`, which covers everything
from the command line to the report, including a mounted disc and an unreadable
block. It cannot prove that a real drive behaves the same way.

## Why some operations need the volume unmounted

`ObtainExclusiveAccess()` fails with busy while DiskArbitration has the
volume mounted, and the kernel re-claims `/dev/rdiskN` the moment the
disc looks readable. In practice:

- `info`/`quality`: unmount first (`--unmount`).
- bulk scans: unmount, scan the raw device, done. macOS may auto-remount
  afterwards when it sees a finished filesystem — harmless.

## Feature mapping (DiscSpeed/KProbe → PitGlyph)

| DiscSpeed / KProbe feature | Status here |
|---|---|
| Drive/media information panel | ✅ `info` (INQUIRY, profiles/features, disc info, DVD structure incl. manufacturer ID, format capacities, track info, capacity) |
| Transfer Rate Test (graph, min/avg/max) | ✅ `transfer` (timed 1 MiB raw reads → SVG curve + CSV) |
| File / ISO read benchmark | ✅ `surface --iso` (same pass, hash-verified) |
| Surface / read-error scan | ✅ `surface` (bad-block map, error strip) |
| Seek / access-time test | ✅ `seek` (random reads, avg + inner/middle/outer thirds) |
| Erase (quick/full) | ✅ `erase` (cdrecord backend over IOKit transport) |
| Burn test / write emulation | ✅ `burn` (DAO via cdrecord; or growisofs DAO) |
| Quality scan (PIE/PIF graph) | 🔶 `quality`, for DVDs in Lite-On/MediaTek drives. Tested on a simulated drive, not yet on real hardware |
| C1/C2 (CD), LDC/BIS (Blu-ray) | ⏳ not implemented |
| Jitter / beta (Lite-On KProbe) | ⏳ not implemented; the Lite-On command is not publicly documented |
| Burst / CPU usage tests | ⏳ not implemented (low value on modern hardware) |
| Native GUI | ⏳ CLI + HTML reports today; SwiftUI app is the roadmap item |
