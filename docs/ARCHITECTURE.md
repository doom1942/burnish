# How Pit Tools works

For developers. If you want to know what the numbers mean, see [results.md](results.md).

## Reaching the drive

Windows tools send commands to a drive through ASPI, or through SPTI, which
replaced it. macOS has a direct equivalent in Apple's public `SCSITaskLib`.

| Layer | Windows | Used here for |
|---|---|---|
| `SCSITaskDeviceInterface` | ASPI, SPTI | Everything. Sends any command and returns the data and the error details |
| `MMCDeviceInterface` | none | The way in: an optical drive only hands out a `SCSITaskDeviceInterface` through this. It can also ask about a disc that is mounted |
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

Step 4 fails while the disc is mounted, so Pit Tools unmounts it first. When a
program releases the drive, macOS sees the disc again and mounts it. A test
therefore has to keep one connection from start to finish, which is what
`macscsi --session` is for: commands in on stdin, replies out on stdout.

macOS also looks at a disc when it goes in, and then too step 4 fails for a while.
`open_drive()` in `drive.py` unmounts the disc and tries for up to 30 seconds.

`macscsi --session --shared` stops after step 2 and leaves the drive with macOS. It then
has only the calls of `MMCDeviceInterface`, which ask about the drive and the disc and
cannot read, write or erase. The Burn screen uses it to say what is in the drive while
the disc stays mounted. These calls have no way to ask for the size of a disc, or about
Blu-ray discs.

If the drive cannot be opened, `info` falls back to `dvd+rw-mediainfo` when that
is installed, and says that it did.

## The parts

| File | What it does |
|---|---|
| `src/macscsi.c` | Talks to IOKit. Lists drives and sends commands |
| `src/pittools/mmc.py` | Builds commands and decodes replies. No I/O |
| `src/pittools/drive.py` | Chooses a drive, unmounts, and holds the connection |
| `src/pittools/info.py` | Drive and disc details |
| `src/pittools/drivers.py` | Getting error counts from each family of drives |
| `src/pittools/scan.py` | Reading error counts and jitter across a disc, and grading it |
| `src/pittools/check.py` | Trying everything once, and noting what the drive answered |
| `src/pittools/bench.py` | Transfer rate, surface, seek, burst, spindle, CPU load |
| `src/pittools/blank.py` | Focus and tracking errors on a blank disc |
| `src/pittools/files.py` | Which files are on a disc, and which of them are on bad spots |
| `src/pittools/images.py` | Reads disc images in their various forms, and writes new ones |
| `src/pittools/build.py` | Makes a disc out of files and folders |
| `src/pittools/video.py` | DVD-Video: where its files have to be, and where a second layer can start |
| `src/pittools/writer.py` | Erasing and burning: what each kind of disc needs, and in what order |
| `src/pittools/booktype.py` | Telling a drive what a DVD+R should call itself |
| `src/pittools/burn.py` | Choosing a speed, simulated writes, and handing over to `cdrecord` |
| `src/pittools/careful.py` | A burn that checks itself, and when it slows down |
| `src/pittools/forge.py` | Test burns: planning the stripes, burning them, and counting their errors |
| `src/pittools/learn.py` | What test burns say about the best way to burn a kind of disc |
| `src/pittools/switches.py` | The burn switches of some drives |
| `src/pittools/picture.py` | Turns readings into what a chart can show, while they arrive |
| `src/pittools/report.py` | Judges, saves and loads results |
| `src/pittools/pages.py` | Draws the web pages |
| `src/pittools/output.py` | Text for people or events for programs, and the steps that commands share |
| `src/pittools/pitburn.py`, `src/pittools/pitglyph.py`, `src/pittools/pitforge.py` | The commands of each part |
| `src/pittools/cli.py` | Their options |
| `app/Sources/` | The Mac app, in SwiftUI |
| `app/build.sh`, `app/package.py` | Build the app, and the disk image people download |

### The app

The app holds no burning, measuring or judging of its own. It carries `macscsi` and the
Python files inside it, runs a command with `--events` for each task, and draws
what comes back. A saved result is opened the same way, with `show`, so it looks
exactly as it did live. Stop sends SIGINT.

The downloaded app carries its own Python. One built with `make app` uses the Python 3
that comes with Apple's Command Line Tools, or one from Homebrew, MacPorts or
python.org. Results are kept in `~/Library/Application Support/Pit Tools/Results`. Those of
PitGlyph, as the app was called before 0.8.0, are moved there when it starts.

`make app-test` starts the app with `PITTOOLS_TOUR` set. It then runs every test
on the simulated drive, stops one halfway, erases, burns, compares and copies a disc, makes a
test burn, burns files on two more discs, opens a saved result, takes a picture of each
screen, and fails if anything went wrong. Afterwards macOS mounts an image that it made, to see that all files
are in it.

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
reads, but some drives that do not know it may hang until they are unplugged. Pit Tools
says so if the drive never answers.

The formats were learned from QPxTool's plug-ins, and for the older Lite-On and the
Pioneer commands from [OptiScan](https://github.com/dhucul/OptiScan) too, which tried them
on real drives. The code here was written separately. Both are GPL and this project is
Apache-2.0, so their code must not be copied in.

Pioneer drives answer for DVDs as well. QPxTool scales those numbers by rough factors, and
Pioneer's own manuals only say that the command is "vendor unique", so Pit Tools would not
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
on DVDs, and 36 - 0.024 x number on CDs, for drives up to the PX-716. Pit Tools does the
same and saves the number itself too. Nobody has checked it against a known disc.

**Lite-On** drives can measure jitter, but their command has never been published. OptiScan
asks for it on CDs with `DF 1B A1` and `DF 1B A2`, or `DF 1B 80`, and calls the meaning of
the answers provisional. `pittools check --untested` sends the same commands at six places
and saves the answers without showing them as jitter. Comparing them with a drive or
program that is known to be right would settle it.

### Adding a family

1. Write a `Driver` in `drivers.py` and add it to `DRIVERS`. Give it `jitter_sectors`,
   `start_jitter` and `read_jitter` if it can measure jitter.
2. Teach `tests/fake_drive.c` its commands, under a new `FAKE_MAKER`.
3. Add it to `TestDrivers.MAKERS`. The tests then check that it finds the same errors as
   every other family, and that it leaves the drive as it was.

## Quick scans

A quick scan is `run_quick()` in `scan.py`. It calls the ordinary scan for 16 readings (2
on a CD, 8 on a Blu-ray disc) at each of 360 places, so it works with every family of
drives. Speed is only measured from one reading to the next in the same place. The record
has `sampled`, and no totals.

## Blank discs

`blank.py` has a class for each maker. The commands are the ones QPxTool sends. None has
been tried on a real drive with Pit Tools, so the JSON file keeps some of the drive's
answers in `answers`.

| Family | Commands |
|---|---|
| Lite-On / MediaTek | `DF 08 01` starts at the speed in byte 7, with byte 3 set to 3 on DVDs, or byte 4 set to 2 on CDs, and 16 zero bytes out. `DF 08 02` returns the tracking error in byte 0 and the focus error in byte 1. `DF 02 09` says where the laser is |
| Plextor | `F3 1F 03 01` starts, with the first and last sector. `F5` with `0C` in byte 3 returns 206 bytes, with a pair for every 25,600 sectors on DVDs or minute on CDs from byte 8. `F3 1F 04` ends |
| BenQ, DVDs only | `FD FB "BENQ" 05`, with a speed and an address. The answer has tenths in bytes 3-4 and 5-6 |

## Files

`files.py` reads just enough of ISO 9660 (ECMA-119, with Joliet and Rock Ridge) and UDF
(ECMA-167) to list every file with its extents. UDF comes first, because the ISO 9660 side
of a Windows disc often holds nothing but a note. Directories are read 64 KB at a time,
for at most 20 seconds, and a damaged one only costs what is in it.

It is only done after a test that found bad spots, on the same connection. File names are
kept in the result and never in the log, because a problem report quotes the log.

## Burning

`writer.py` does this with the standard commands of MMC-5. What each kind of disc needs,
and in what order, follows MMC-5 and the
[recipes of the libburnia project](https://dev.lovelyhq.com/libburnia/libburn/src/tag/1.4.0/doc/cookbook.txt),
and was compared with what `cdrecord` sends to the simulated drive. No code was taken from
either.

| Disc | Before | The data | After |
|---|---|---|---|
| CD-R, CD-RW | Write parameters, speed, calibrate, cue sheet | From sector -150, starting with 150 empty ones | Flush |
| DVD-R, DVD-RW | Write parameters, reserve the track, speed, calibrate | From 0 | Flush |
| DVD+R | For two layers, where the second one starts. Speed, calibrate | From 0 | Flush, close the track, close the disc |
| DVD+RW | Format in the background if it is new, speed | From 0 | Flush, stop formatting, close the session |

- The first two are written in one go ("disc at once"), so they are finished as soon as
  the drive has everything. DVD+R must not be sent write parameters.
- A write that answers "long write in progress" is simply sent again. The drive's buffer
  is full.
- The clock for the write speed starts when the drive has taken more than its buffer can
  hold. Until then nothing has to have reached the disc.
- Drives differ in how they want a DVD+R to be closed, so three ways are tried in turn.
- What comes afterwards happens on the same connection. A drive that still thinks the disc
  is blank is made to stop and start it first.
- For several copies the connection is kept as well, so macOS never sees the discs in
  between. `wait_for_disc()` asks once a second, and only believes in a new disc after the
  drive has said that there was none.

### The book type

A DVD+R says in its lead-in what it is, and a drive can write DVD-ROM there. MMC has no
command for this. Those of the makers were taken from `dvd+rw-booktype` by Andy Polyakov,
which is in the public domain. As that does, `booktype.py` first asks a question that only
the right make of drive answers, and sets nothing if it does not.

| Made by | Asks | Sets |
|---|---|---|
| Lite-On | `DF 00 0F`, 128 bytes in | `DF 00 0F 01`, with 1 in byte 4 for DVD-ROM |
| LG | `FA`, 4 bytes in | `FC 00 "+RTB"`, with 4 bytes out: zeros for DVD-ROM, or `A0 E0 00 00` |
| Plextor | `E9 00 22 0A`, or `0E` for two layers | `E9 10 22 0A`, with 1 in byte 5 for DVD-ROM |
| BenQ | `FD F1 "BENQ"`, which also opens its settings | `FE 05`, with the book type in byte 2. Then `FD F2 "BENQ"` |
| Ricoh | Whether there is a mode page 30h | `F9 14`, with the book type in byte 2 |

### Burning in stretches

A burn that checks itself, and a test burn, have to stop on the way. `Writer.write()` goes on
from where it is, so each stretch is one call, and a flush after it gets everything onto the
disc.

| Disc | |
|---|---|
| DVD+R, DVD+R DL | The next block follows without a gap. `READ TRACK INFORMATION` has to confirm that |
| DVD+RW | Written in place, so anything goes |
| DVD-R, DVD-RW | "Incremental" write parameters in packets of 16 sectors, and no reserved track. The drive leaves a small gap, so it is asked where to go on. Only a test burn can live with that. A DVD-RW that was erased quickly cannot do it. Feature 21h is not active then |

To count errors on a disc that is not finished, `forge.Counter` starts the driver for the
drive, scans, and stops it again each time, because some drives cannot write in their test
mode. It stays 2 MB away from the end of what has been written, because drives read ahead.

### Burn switches

Settings page 30h belongs to the maker, and MMC does not describe it. The SDRW-08D2S-U
answers `2E 00 00 1B 00 ..` for its present values, and `00 2E FF FF 00 ..` for what a
program may change. So the first byte lists the switches that it has, and the second has the
ones that are on. `switches.py` only believes a page that looks just like this, because
another maker could use the number for something else.

| Bit | |
|---|---|
| 1, 2, 3 | Switch A, B and C. Not documented |
| 5 | Turns automatic speed control off. Ricoh drives have the same bit there |

They are set with `MODE SELECT` before the disc is erased or burned, and then the drive is
made to stop and start, so that it takes the disc in with them. Afterwards they are put back.
On a finished disc, a change makes the drive look at it again. Between two stripes of a
DVD-RW it did not.

## Test burns

`forge.plan()` makes about 40 stripes in rounds. Each round has every way of burning once, and
begins one further than the last, so that no way always gets the inner or the outer end of it.
The first 24 MB of a stripe, or a third, only let the drive settle. Errors are counted in up
to 32 MB after that. The rounds are not counted in order, so that a test that is stopped has
something from all of the disc.

`learn.Model` takes the logarithm of all scores apart into a curve across each disc with 8
points, a curve with 3 points for each speed, and a number for each switch. It is solved by
least squares, with a little resistance against curves that zigzag and against differences
that the results do not show. Stripes that are far off count for less, such as one with dust
on it. The same sums give how sure each comparison is. The bar is set so that fewer than one
test burn in twenty finds a difference that is not there. `tests/test_forge.py` tries that
on a few hundred made-up discs, and on the one real test burn there is.

A speed is best if it has the fewest errors, or at most 3% more and is faster. A switch has to
be clearly better, by at least a tenth.

## Making a disc of files

`build.py` works out where everything goes before anything is written. After that,
`Plan.source(sector, count)` gives any part of the disc, so a disc is burned straight from
the files, and compared with them afterwards, without an image in between.

The disc has three directories for the same files: UDF 1.02, ISO 9660 and Joliet. UDF 1.02
is what DVD players and every system since the 1990s can read. Names keep all their
characters in UDF. In Joliet they have at most 64, and in ISO 9660 at most 31 plain ones.
Files over 4 GB are written in several stretches, which not every old system understands.

In a DVD-Video folder, each `.IFO` file says how far away its `.VOB` files are, and players
go by that. `video.py` puts them there. On a disc with two layers, it moves a title set by
up to 15 sectors, so that a scene in the second half of the disc starts with a block of 16
sectors, and the second layer starts with that scene.

What comes out was compared with what `genisoimage`, 7-Zip, `xorriso` and macOS make of it.

## The simulated drive

`tests/fake_drive.c` stands in for IOKit and answers like a USB writer, made by Lite-On
unless told otherwise. It follows the same rules as Apple's plug-in about which
interfaces exist, and it can be scratched, slow, stuck, mounted, silent or empty.
`make test` links it with the real `macscsi.c`, which covers everything from the
command line to the report.

It can open, and then somebody puts in another disc. It is strict about writing. It turns
away anything that comes out of order, or before it has been told what is coming in the
way that kind of disc needs, and it keeps what was written in a file. To show that this is
fair, the real `cdrecord` burns discs in it too, if it is installed. It believes the
simulated drive is in another computer, and `tests/rscsi.py` plays the program it expects
to find there.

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
| `info` | `info` | `info`, the same as `info --json`, `panel`, the rows to show, `target`, what can be burned on the disc, `test_burn`, what a test burn of it would be like, and `known`, what earlier ones have shown |
| `image` | `image` | `image`: its name, size, label and number of files, `items` with the size of each thing it is made of, and `note` if something about it is odd |
| `opening` | the drive is open | `drive` |
| `log` | something worth telling a person happens | `text` |
| `unsupported` | the drive does not report error counts, or cannot check a blank disc | `message`, `detail` |
| `supported` | `quality --probe-only` succeeded | `driver`, `reading` |
| `start` | a test begins | `record`, `columns`, and the names and limits of what is measured, or `mb_s_1x` |
| `stage` | a test moves on to its next part | `stage`: `transfer` and `seek` in a benchmark, `jitter` and `files` after a scan, `erase`, `prepare`, `write`, `count` and `close` in a burn or test burn, or what `check` tries next |
| `check` | `check` has tried something | `row`: its name, whether it works (`null` if it was not tried), and details |
| `progress` | about ten times a second | `share` from 0 to 1, and what changed since the last one |
| `spin`, `burst`, `write_speed` | one result | `result` |
| `stripe` | a test burn begins with the next stripe | `n`, `count` and `way`, which is a number in `ways` of the record |
| `counted` | it has counted the errors in one | `stripe`: where it is, how it was burned and what was found |
| `checked` | a burn has checked itself | `check`: the stretch, its speed and what was found, and `share` |
| `learned` | `learned` | `kinds`: the best way for each kind of disc, and why |
| `erased` | `erase` has finished | `target`, as in `info` |
| `ejected` | `eject` has finished | |
| `built` | `build` has finished | `image`: its name, size and checksum, and `path` |
| `done` | the end | `record`, and `paths` of the saved files, and of the `image` after `copy` |
| `next` | after `done`, if a burn goes on | `test`: `verify`, `quality`, or `burn` for another copy. Its events follow |
| `insert` | another copy needs a disc | `message`, `copy` and `copies`. It goes on by itself once there is one |
| `error` | it could not go on | `message` |

In `progress`, `first`, `second`, `speed`, `jitter`, `beta`, `rate`, `state`, `buffer`,
`tracking` and `focus` are lists of `[column, value]`. A chart has `columns` columns from the start of the disc to
the end. `lost` is the columns with a place that could not be read. `rings` is a
list of `[ring, class]` for the disc map, from the hub outwards. `spread` comes last, and
is the histogram of jitter as `bars` in those columns, with `ticks` to label them.

SIGINT and SIGTERM both stop a test. It saves what it has and sends `done`. They are
ignored while a burned disc is being closed, because stopping would only spoil it.
