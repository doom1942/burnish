# How PitGlyph works

For developers. If you want to know what the numbers mean, see [results.md](results.md).

## Reaching the drive

Windows tools send commands to a drive through ASPI, or through SPTI, which
replaced it. macOS has a direct equivalent in Apple's public `SCSITaskLib`.

| Layer | Windows | Used here for |
|---|---|---|
| `SCSITaskDeviceInterface` | ASPI, SPTI | Everything. Sends any command and returns the data and the error details |
| `MMCDeviceInterface` | none | The way in: an optical drive only hands out a `SCSITaskDeviceInterface` through this |
| `diskutil` (DiskArbitration) | volume notifications | Unmounting the disc |
| `/dev/rdiskN` | `\\.\D:` | Optional plain reads, with no speed control |

### Opening an optical drive

The calls have to be made in this order:

1. `IOCreatePlugInInterfaceForService(service, kIOMMCDeviceUserClientTypeID,
   kIOCFPlugInInterfaceID, ...)`
2. `QueryInterface(kIOMMCDeviceInterfaceID)`
3. `GetSCSITaskDeviceInterface()`
4. `ObtainExclusiveAccess()`

Version 0.1 asked step 1 for `kIOSCSITaskDeviceInterfaceID`. The optical drive
plug-in does not offer that interface, so the call failed with
`kIOReturnNoResources`. That was mistaken for a macOS 15 restriction. It is not
one, and no private API is needed.

The same error has a second, unrelated cause. redumper's documentation reports
it when a program is run from Desktop, Documents or Downloads. `macscsi` looks
up the underlying error and says so.

### Holding the drive

Step 4 fails while the disc is mounted, so PitGlyph unmounts it first. When a
program releases the drive, macOS sees the disc again and mounts it. A test
therefore has to keep one connection from start to finish, which is what
`macscsi --session` is for: commands in on stdin, replies out on stdout.

If the drive cannot be opened, `info` falls back to `dvd+rw-mediainfo` when that
is installed, and says that it did.

## The parts

| File | What it does |
|---|---|
| `src/macscsi.c` | Talks to IOKit. Lists drives and sends commands |
| `src/pitglyph/mmc.py` | Builds commands and decodes replies. No I/O |
| `src/pitglyph/drive.py` | Chooses a drive, unmounts, and holds the connection |
| `src/pitglyph/info.py` | Drive and disc details |
| `src/pitglyph/scan.py` | Error counts: vendor drivers, the scan, and grades |
| `src/pitglyph/bench.py` | Transfer rate, surface, seek, burst, spindle, CPU load |
| `src/pitglyph/burn.py` | Erasing, burning and simulated writes through `cdrecord` |
| `src/pitglyph/picture.py` | Turns readings into what a chart can show, while they arrive |
| `src/pitglyph/report.py` | Saves and loads results, and draws the web pages |
| `src/pitglyph/cli.py` | The commands |
| `app/Sources/` | The Mac app, in SwiftUI |
| `app/build.sh`, `app/package.py` | Build the app, and the disk image people download |

### The app

The app holds no measuring or judging of its own. It carries `macscsi` and the
Python files inside it, runs a command with `--events` for each test, and draws
what comes back. A saved result is opened the same way, with `show`, so it looks
exactly as it did live. Stop sends SIGINT.

The downloaded app carries its own Python. One built with `make app` uses the Python 3
that comes with Apple's Command Line Tools, or one from Homebrew, MacPorts or
python.org. Results are kept in `~/Library/Application Support/PitGlyph/Scans`.

`make app-test` starts the app with `PITGLYPH_TOUR` set. It then runs every test
on the simulated drive, stops one halfway, opens a saved result, takes a picture
of each screen, and fails if anything went wrong.

## Error counts

MMC has no command for these, so each chipset family has its own. In
`scan.py`, a family is a `Driver`: which discs it handles, the command for one
reading, and how to decode the reply. A quality scan asks each driver to take
one reading and uses the first that works. If none does, the scan says that the
drive does not report error counts and gives no grade.

### Lite-On and other MediaTek-based drives

| | |
|---|---|
| Command | `F3 0E 00 00 00 00 00 00 10 00 00 00`, 16 bytes in |
| Byte 8 | On DVDs, sectors per reading: `10h` is 16, one ECC block. Zero on CDs and Blu-ray discs |
| Reply 0-3 | Position. A sector number, or minutes, seconds and frames in bytes 1-3 on CDs |
| Reply 4-5 | PI errors, C1 or LDC |
| Reply 6-7 | PI failures, C2 or BIS |

Seek to the start, then repeat. Each call reads the next stretch and returns its
counts: 16 sectors on DVDs, 75 on CDs, 32 on Blu-ray discs. The command only
reads, but some drives that do not support it may hang until they are unplugged.
PitGlyph says so if the drive never answers.

The command format was learned from QPxTool's Lite-On plug-in. The code here was
written separately. QPxTool is GPL and this project is Apache-2.0, so its code
must not be copied in.

### Other chipsets

QPxTool has working plug-ins that show which commands to look at:

| Family | Commands |
|---|---|
| BenQ, Philips | `F8`, `F9`, `FD` |
| NEC, Optiarc | `F3` with sub-commands `01`, `02`, `03` |
| Pioneer | `3B` and `3C` (WRITE BUFFER and READ BUFFER) |
| Plextor | `EA` |

## The simulated drive

`tests/fake_drive.c` stands in for IOKit and answers like a Lite-On-built USB writer.
It follows the same rules as Apple's plug-in about which interfaces exist, and it can
be scratched, slow, stuck, mounted, silent or empty. `make test` links it with the real
`macscsi.c`, which covers everything from the command line to the report.

It cannot prove that a real drive behaves the same way. What has been tried on real
ones is in [drives.md](drives.md).

## Events

With `--events`, a command prints one JSON object per line, for programs that
want to show a test while it runs. The Mac app is built on this and does no
analysis of its own. Every object has an `event`:

| Event | When | Holds |
|---|---|---|
| `drives` | `list` | `drives` |
| `info` | `info` | `info`, the same as `info --json`, and `panel`, the rows to show |
| `opening` | the drive is open | `drive` |
| `log` | something worth telling a person happens | `text` |
| `unsupported` | the drive does not report error counts | `message`, `detail` |
| `supported` | `quality --probe-only` succeeded | `driver`, `reading` |
| `start` | a test begins | `record`, `columns`, and the names and limits of what is measured, or `mb_s_1x` |
| `stage` | `benchmark` moves on | `stage`: `transfer`, then `seek` |
| `progress` | about ten times a second | `share` from 0 to 1, and what changed since the last one |
| `spin`, `burst`, `write_speed` | one result | `result` |
| `done` | the end | `record`, and `paths` of the saved files |
| `error` | it could not go on | `message` |

In `progress`, `first`, `second`, `speed`, `rate` and `state` are lists of
`[column, value]`. A chart has `columns` columns from the start of the disc to
the end. `lost` is the columns with a place that could not be read. `rings` is a
list of `[ring, class]` for the disc map, from the hub outwards.

SIGINT and SIGTERM both stop a test. It saves what it has and sends `done`.
