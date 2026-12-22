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
| `src/pitglyph/drivers.py` | Getting error counts from each family of drives |
| `src/pitglyph/scan.py` | Reading error counts and jitter across a disc, and grading it |
| `src/pitglyph/check.py` | Trying everything once, and noting what the drive answered |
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

MMC has no command for these, so each maker added its own. In `drivers.py` a family of
drives is a `Driver`. It says which discs it handles and whose drives it is for, and
knows how to start, take one reading, go past a damaged place, and put the drive back
to normal. A scan uses the first family the drive answers. If there is none, it says
that the drive does not report error counts, and gives no grade.

A drive can also take a command it does not really know, and give the same empty answer
every time. So a family only counts if the second reading comes from further on.

| Family | Tried on drives named | Commands | What moves the laser |
|---|---|---|---|
| Plextor | `PLEXTOR` | `EA 15`, `EA 16`, `EA 17`, around ordinary reads | The computer |
| BenQ | `BENQ` | `FD F1`, `F9`, `F8`, `FD F2` | The drive |
| NEC / Optiarc | `NEC`, `_NEC`, `Optiarc` | `F3 01`, `F3 02`, `F3 03`, `F3 0F` | The drive |
| ASUS | `ASUS` | `5A`, with the letters `AS` in it | The drive on CDs, the computer on DVDs |
| Pioneer, CDs only | `PIONEER` | `3B 02 E1`, `3C 02 E1` | The drive, to where it is told |
| LG | `HL-DT-ST` | `F3 0E`, after `F8 0F` if needed | The drive |
| Lite-On / MediaTek | anything | `F3 0E` | The drive |
| Lite-On, older, CDs only | names that Lite-On made drives for | `DF A3`, `DF A0`, `DF 82`, `DF 97`, around ordinary reads | The computer |

A maker's own commands only go to its own drives. `F3 0E` goes to any drive. It only
reads, but some drives that do not know it may hang until they are unplugged. PitGlyph
says so if the drive never answers.

The formats were learned from QPxTool's plug-ins, and for the older Lite-On and the
Pioneer commands from [OptiScan](https://github.com/dhucul/OptiScan) too, which tried them
on real drives. The code here was written separately. Both are GPL and this project is
Apache-2.0, so their code must not be copied in.

Pioneer drives answer for DVDs as well. QPxTool scales those numbers by rough factors, and
Pioneer's own manuals only say that the command is "vendor unique", so PitGlyph would not
know what it is showing, and leaves them out.

### The Lite-On command

| | |
|---|---|
| Command | `F3 0E 00 00 00 00 00 00 10 00 00 00`, 16 bytes in |
| Byte 8 | On DVDs, sectors per reading: `10h` is 16, one ECC block. Zero on CDs and Blu-ray discs |
| Reply 0-3 | Position. A sector number, or minutes, seconds and frames in bytes 1-3 on CDs |
| Reply 4-5 | PI errors, C1 or LDC |
| Reply 6-7 | PI failures, C2 or BIS |

Seek to the start, then repeat. Each call reads the next stretch and returns its
counts: 16 sectors on DVDs, 75 on CDs, 32 on Blu-ray discs.

**The next stretch does not start where the last one ended.** An ASUS SDRW-08D2S-U
(firmware BA01, made by Lite-On) moves on 16 to 19 sectors on a DVD, mostly 17, and its
first position after a seek to 0 is 1. So it counts about 94% of the disc. PI errors are
therefore added up over eight readings in a row and not over 128 sectors, which would hold
seven or eight. What this drive answered is in `tests/replies`.

### Jitter

| Family | Commands | One reading |
|---|---|---|
| Plextor | `EA 15 10` starts, `EA 16 10` returns 16 bytes, `EA 17` ends | 256 sectors on DVDs, 75 on CDs, read by the computer |

Beta is in bytes 10-11, in tenths of a percent, and can be negative. Bytes 12-13 are a
number that falls as jitter rises. QPxTool turns it into percent with 32 - 0.024 x number
on DVDs, and 36 - 0.024 x number on CDs, for drives up to the PX-716. PitGlyph does the
same and saves the number itself too. Nobody has checked it against a known disc.

**Lite-On** drives can measure jitter, but their command has never been published. OptiScan
asks for it on CDs with `DF 1B A1` and `DF 1B A2`, or `DF 1B 80`, and calls the meaning of
the answers provisional. `pitglyph check --untested` sends the same commands at six places
and saves the answers without showing them as jitter. Comparing them with a drive or
program that is known to be right would settle it.

### Adding a family

1. Write a `Driver` in `drivers.py` and add it to `DRIVERS`. Give it `jitter_sectors`,
   `start_jitter` and `read_jitter` if it can measure jitter.
2. Teach `tests/fake_drive.c` its commands, under a new `FAKE_MAKER`.
3. Add it to `TestDrivers.MAKERS`. The tests then check that it finds the same errors as
   every other family, and that it leaves the drive as it was.

## The simulated drive

`tests/fake_drive.c` stands in for IOKit and answers like a USB writer, made by Lite-On
unless told otherwise. It follows the same rules as Apple's plug-in about which
interfaces exist, and it can be scratched, slow, stuck, mounted, silent or empty.
`make test` links it with the real `macscsi.c`, which covers everything from the
command line to the report.

Burning and erasing are tested with the real `cdrecord` if it is installed. It believes
the simulated drive is in another computer, and `tests/rscsi.py` plays the program it
expects to find there.

None of this proves that a real drive behaves the same way. What has been tried on real
ones is in [drives.md](drives.md).

`tests/replies` holds what real drives answered, and the tests decode it. To add a drive,
take the answers from the `commands` part of the JSON file that Drive check saves. It
leaves out the serial number and the contents of the disc.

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
| `stage` | a test moves on to its next part | `stage`: `transfer` and `seek` in a benchmark, `jitter` after a scan, or what `check` tries next |
| `check` | `check` has tried something | `row`: its name, whether it works (`null` if it was not tried), and details |
| `progress` | about ten times a second | `share` from 0 to 1, and what changed since the last one |
| `spin`, `burst`, `write_speed` | one result | `result` |
| `done` | the end | `record`, and `paths` of the saved files |
| `error` | it could not go on | `message` |

In `progress`, `first`, `second`, `speed`, `jitter`, `beta`, `rate` and `state` are lists of
`[column, value]`. A chart has `columns` columns from the start of the disc to
the end. `lost` is the columns with a place that could not be read. `rings` is a
list of `[ring, class]` for the disc map, from the hub outwards. `spread` comes last, and
is the histogram of jitter as `bars` in those columns, with `ticks` to label them.

SIGINT and SIGTERM both stop a test. It saves what it has and sends `done`.
