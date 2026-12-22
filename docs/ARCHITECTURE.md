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
  Desktop internal drives on a real ATAPI bus are the norm; most USB
  slim drives and their bridges only forward a standard MMC subset.

## The macOS equivalents

| Layer | Windows analogue | Notes |
|---|---|---|
| **IOKit `SCSITaskDeviceInterface`** (used here, `src/macscsi.c`) | ASPI / SPTI | The direct equivalent: user-space raw CDB pass-through to an ATAPI device (`IODVDServices`, `IOCompactDiscServices`, `IOSCSIPeripheralDeviceType05` services). `ObtainExclusiveAccess()` quiesces the kernel storage driver — and returns *busy* while a volume is mounted, so tests unmount first (`diskutil unmountDisk`, i.e. DiskArbitration). This is the transport cdrtools/libscg (`cdrecord`, `readcd`) and libburn use on macOS. |
| `MMCDeviceInterface` (IOKit) | SPTI subset | Apple's convenience wrappers for a few safe MMC commands (INQUIRY, tray, mode sense…) without exclusive access. Too limited for diagnostics. |
| **DiskArbitration framework** | Windows volume notifications | Mount/unmount/eject arbitration and callbacks. Control plane only — it cannot send CDBs, but it is what you ask to unmount a disc so `SCSITask` exclusive access succeeds. |
| `/dev/rdiskN` block device | `\\.\X:` handle | Plain sequential block I/O. Fine for transfer-rate/surface scans (after unmount), useless for vendor commands, and on modern macOS opening it RDWR is often denied even for root unless the volume is unmounted — which is why this project reads via the block device only for bulk scans and uses `SCSITask` for commands. |
| DiscBurn framework (`DiscBurning` / `DB` classes) | IMAPI (Windows image burning) | Apple's now-private/deprecated burning SPI behind Finder/Disk Utility optical burning. Not a public diagnostics API; not used here. |
| Raw USB (`IOUSBHost`, DriverKit system extensions) | USB bus-level access | The nuclear option: talk CBW/CSW directly to the USB mass-storage bridge, bypassing the storage stack entirely. On current macOS this needs a DriverKit extension for open access to devices; it would only help if the bridge forwards vendor CDBs, which most don't. |
| `drutil` | — | Deprecated CLI; segfaults on unsupported drives. Not used. |

### Current status of the `macscsi` helper on macOS 15

`src/macscsi.c` implements the plug-in route above (`IOCreatePlugInInterfaceForService`
→ `QueryInterface` → `ObtainExclusiveAccess` → `ExecuteTaskSync`). Tested on
macOS 15.8.3 against an ASUS SDRW-08D2S-U, plug-in creation for the
`IODVDServices` object fails with `kIOReturnNoResources` for every registered
plugin-type UUID (the service's `IOCFPlugInTypes` registers
`kIOMMCDeviceUserClientTypeID` → `SCSITaskLib.plugin`), even with the volume
unmounted — while cdrtools' libscg accesses the same drive fine, presumably
via the direct user-client `IOConnect` path, whose method selectors have no
public header in current SDKs. Consequences, by design:

- `info`/`quality` fall back to `dvd+rw-mediainfo` + `diskutil -plist`
  (structured, labelled `"transport"` in the output) when `macscsi` cannot
  attach.
- Transfer/surface/seek scans use `/dev/rdiskN` block reads after unmount,
  which works today; erase/burn use cdrtools' IOKit transport.
- Fixing native raw CDBs on macOS 15 means implementing that direct
  user-client path; it is isolated behind `macscsi` so the Python layer
  does not change when it lands.

So the transport question has a clean answer: **`SCSITaskDeviceInterface`
is macOS's ASPI/SPTI.** Everything DiscSpeed does with standard MMC
commands can be done through it, and this project's `macscsi` helper is a
thin, scriptable wrapper around exactly that.

## The quality-scan problem (PIE/PIF)

PIE/PIF counts come from the drive's servo/ECC telemetry, which MMC does
not standardise. To replicate KProbe/DiscSpeed quality graphs you need,
per chipset family:

1. the proprietary CDBs (e.g. Lite-On's error-buffer reads, Pioneer's
   vendor commands, BenQ's QScan commands),
2. firmware that implements them (usually specific internal desktop
   models with particular firmware revisions),
3. a transport/bridge that forwards non-standard CDBs to the drive
   (internal ATAPI/SATA: yes; most USB bridges: no).

None of the three is guaranteed by "the drive works in macOS". The ASUS
SDRW-08D2S-U, for example, is a Lite-On-derived slim USB drive (USB VID
`0x1c6b` = Philips & Lite-ON): macOS sees it via `IODVDServices`, standard
MMC works (this project and cdrtools both drive it), but there is no
evidence its firmware/bridge exposes Lite-On diagnostic commands, and
KProbe itself only ever supported a short list of desktop Lite-On models.

This project therefore implements quality scanning as a **detection +
probe framework**:

- `quality` identifies the chipset family from INQUIRY data,
- probes the transport with a harmless standard command (`READ BUFFER`),
- reports precisely which vendor command sets would be needed,
- and falls back to the two measurements that *are* meaningful on any
  drive/bridge: the **transfer-rate curve** (speed vs. position — dips,
  stalls and CAV ramp reveal marginal areas and, on rewritable media,
  burn quality indirectly) and the **surface/read-error scan** (every
  block read back, with an error map and optional image hash check).

If a future drive + bridge combo answers vendor CDBs, the extension
point is one file: add a chipset driver under `CHIPSETS` in
`src/discspeed.py` that issues its commands through the same `macscsi`
helper and returns per-sector PIE/PIF series for plotting. The transport
needs no changes — that is the point of building on `SCSITask`.

## Why some operations need the volume unmounted

`ObtainExclusiveAccess()` fails with busy while DiskArbitration has the
volume mounted, and the kernel re-claims `/dev/rdiskN` the moment the
disc looks readable. In practice:

- `info`/`quality` (single CDBs): unmount first (`--unmount`).
- bulk scans: unmount, scan the raw device, done. macOS may auto-remount
  afterwards when it sees a finished filesystem — harmless.

## Feature mapping (DiscSpeed/KProbe → discspeed-mac)

| DiscSpeed / KProbe feature | Status here |
|---|---|
| Drive/media information panel | ✅ `info` (INQUIRY, profiles/features, disc info, DVD structure incl. manufacturer ID, format capacities, track info, capacity) |
| Transfer Rate Test (graph, min/avg/max) | ✅ `transfer` (timed 1 MiB raw reads → SVG curve + CSV) |
| File / ISO read benchmark | ✅ `surface --iso` (same pass, hash-verified) |
| Surface / read-error scan | ✅ `surface` (bad-block map, error strip) |
| Seek / access-time test | ✅ `seek` (random reads, avg + inner/middle/outer thirds) |
| Erase (quick/full) | ✅ `erase` (cdrecord backend over IOKit transport) |
| Burn test / write emulation | ✅ `burn` (DAO via cdrecord; or growisofs DAO) |
| Quality scan (PIE/PIF graph) | 🔶 probe framework + chipset detection; per-chipset vendor drivers pending a drive/bridge that exposes them (see above) |
| Jitter / beta (Lite-On KProbe) | 🔶 same limitation as PIE/PIF |
| Burst / CPU usage tests | ⏳ not implemented (low value on modern hardware) |
| Native GUI | ⏳ CLI + HTML reports today; SwiftUI app is the roadmap item |
