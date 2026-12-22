# How PitGlyph works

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
| `app/` | The Mac app, in SwiftUI |

### The app

The app holds no measuring or judging of its own. It carries `macscsi` and the
Python files inside it, runs a command with `--events` for each test, and draws
what comes back. A saved result is opened the same way, with `show`, so it looks
exactly as it did live. Stop sends SIGINT.

It uses the Python 3 that comes with Apple's Command Line Tools, or one from
Homebrew, MacPorts or python.org. Results are kept in
`~/Library/Application Support/PitGlyph/Scans`.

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

These drives have no command for PO failures (DVD) or CU errors (CD) that anyone
has published. PitGlyph marks places the drive could not read at all instead.

The command format was learned from QPxTool's Lite-On plug-in. The code here was
written separately. QPxTool is GPL and this project is Apache-2.0, so its code
must not be copied in.

### USB drives

USB does not rule this out. MyCE's review of the Lite-On eTAU108, a USB slim
drive, says it reports PI errors, PI failures and jitter to DiscSpeed and Opti
Drive Control. QPxTool's notes list a Samsung USB drive, the SE-506CB, as
working with the command above.

The ASUS SDRW-08D2S-U has USB ID `1c6b:a223`, which the public USB ID list
assigns to the Lite-On eUAU108. Whether its firmware answers this command has
not been tested.

### Jitter

Lite-On drives can measure jitter, but nobody seems to have published the
command. Finding it would take real reverse engineering: capturing USB traffic
while DiscSpeed runs in a Windows virtual machine with the drive passed through.

### Other chipsets

QPxTool has working plug-ins that show which commands to look at:

| Family | Commands |
|---|---|
| BenQ, Philips | `F8`, `F9`, `FD` |
| NEC, Optiarc | `F3` with sub-commands `01`, `02`, `03` |
| Pioneer | `3B` and `3C` (WRITE BUFFER and READ BUFFER) |
| Plextor | `EA` |

## Grades

The limits are the usual guidelines. How the space under them is divided is
PitGlyph's own choice, not a standard.

| | DVD PI errors | DVD PI failures | CD C1 | CD C2 | Blu-ray LDC | Blu-ray BIS |
|---|---|---|---|---|---|---|
| Judged by | worst 8 ECC blocks | worst ECC block | worst second | worst second | average | worst cluster |
| Excellent | 70 | 2 | 55 | 0 | 3.25 | 7 |
| Good | 140 | 3 | 110 | 0 | 6.5 | 11 |
| Acceptable | 280 | 4 | 220 | 0 | 13 | 15 |
| Poor | more | more | more | more | more | more |

A disc gets the best grade for which both of its numbers qualify. A disc the
drive could not read somewhere is graded Bad whatever its counts.

## What has been tested

The simulated drive in `tests/fake_drive.c` stands in for IOKit and answers like
a Lite-On-built USB writer. It follows the same rules as Apple's plug-in about
which interfaces exist, and it can be scratched, stuck, mounted or empty.
`make test` links it with the real `macscsi.c`, which covers everything from the
command line to the report. It cannot prove that a real drive behaves the same
way.

**R** has worked on a real drive, **S** only on the simulated one.

| | CD | DVD | Blu-ray |
|---|---|---|---|
| Disc details | S | S | S |
| Transfer rate and surface, by SCSI commands | S | S | S |
| Transfer rate and surface, by `/dev/rdisk` | - | R | - |
| Seek, burst, spindle | S | S | S |
| Error counts | S | S | S |
| Erase | S | R | - |
| Burn | R | R | - |

| Drive | Firmware | Connection | Error counts | Everything else |
|---|---|---|---|---|
| ASUS SDRW-08D2S-U | not recorded | USB | not tried yet | Version 0.1: transfer rate by `/dev/rdisk`, erase, burn |

To add a drive, run `pitglyph quality --probe-only` with a disc in it and open an
issue with what it prints and the first line of `pitglyph info`.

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

## What DiscSpeed and KProbe do, and what PitGlyph does

| Feature | Here |
|---|---|
| Drive and disc details, with features, book type and manufacturer code | `info` |
| Transfer rate with minimum, maximum, average and CPU load | `benchmark`, `transfer` |
| Seek time: random, one third, full | `benchmark`, `seek` |
| Burst rate and cache | `benchmark`, `burst` |
| Spin-up and spin-down | `benchmark`, `spin`, `info --timing` |
| Surface scan, with slow retries of bad areas | `surface` |
| Checking a disc against its image | `surface --iso` |
| PIE/PIF, C1/C2, LDC/BIS | `quality`, on Lite-On and MediaTek drives |
| Speed and CLV/CAV for scans | `--speed`, `--cav` |
| Disc quality grade | `quality` |
| Comparing scans | `compare` |
| Quick and full erase | `erase` |
| Write speed test | `writetest`, as a simulated write |
| Jitter, beta, PO failures, CU errors | not possible yet, see above |
