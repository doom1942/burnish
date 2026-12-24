# How Burnish works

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

Step 4 fails while the disc is mounted, so Burnish unmounts it first. When a
program releases the drive, macOS sees the disc again and mounts it. A test
therefore has to keep one connection from start to finish, which is what
`macscsi --session` is for: commands in on stdin, replies out on stdout.

macOS also looks at a disc when it goes in, and then too step 4 fails for a while.
`open_drive()` in `drive.py` unmounts the disc and tries for up to 30 seconds.

`macscsi --session --shared` stops after step 2 and leaves the drive with macOS. It then
has only the calls of `MMCDeviceInterface`, which ask about the drive and the disc and
cannot read, write or erase. The app uses it to say what is in the drive while
the disc stays mounted. These calls have no way to ask for the size of a disc, or about
Blu-ray discs.

If the drive cannot be opened, `info` falls back to `dvd+rw-mediainfo` when that
is installed, and says that it did.

## The parts

| File | What it does |
|---|---|
| `src/macscsi.c` | Talks to IOKit. Lists drives and sends commands |
| `src/burnish/mmc.py` | Builds commands and decodes replies. No I/O |
| `src/burnish/drive.py` | Chooses a drive, unmounts, and holds the connection |
| `src/burnish/info.py` | Drive and disc details |
| `src/burnish/drivers.py` | Getting error counts from each family of drives |
| `src/burnish/scan.py` | Reading error counts and jitter across a disc, and grading it |
| `src/burnish/check.py` | Trying everything once, and noting what the drive answered |
| `src/burnish/bench.py` | Transfer rate, surface, seek, burst, spindle, CPU load |
| `src/burnish/blank.py` | Focus and tracking errors on a blank disc |
| `src/burnish/files.py` | Which files are on a disc, and which of them are on bad spots |
| `src/burnish/images.py` | Reads disc images in their various forms, and writes new ones |
| `src/burnish/build.py` | Makes a disc out of files and folders |
| `src/burnish/video.py` | DVD-Video: where its files have to be, and where a second layer can start |
| `src/burnish/writer.py` | Erasing and burning: what each kind of disc needs, and in what order |
| `src/burnish/booktype.py` | Telling a drive what a DVD+R should call itself |
| `src/burnish/burn.py` | Choosing a speed, simulated writes, and handing over to `cdrecord` |
| `src/burnish/ahead.py` | Reads what goes onto a disc some way ahead |
| `src/burnish/careful.py` | A burn that checks itself, and when it slows down |
| `src/burnish/warmth.py` | Warming a drive up, and the test that shows whether it helps |
| `src/burnish/forge.py` | Test burns: planning the stripes, burning them, and counting their errors |
| `src/burnish/learn.py` | What earlier burns say about the best way to burn a kind of disc |
| `src/burnish/auto.py` | The rules of Auto: which speed comes next, what came of it, and what to do with the disc in the drive |
| `src/burnish/switches.py` | The burn switches of some drives |
| `src/burnish/strategies.py` | The write strategies that some Plextors make |
| `src/burnish/shared.py` | The shared database: what goes in, what is let in, and going by it |
| `src/burnish/rank.py` | Which way to burn a kind of disc is best, out of everyone's discs |
| `src/burnish/picture.py` | Turns readings into what a chart can show, while they arrive |
| `src/burnish/report.py` | Judges, saves and loads results |
| `src/burnish/pages.py` | Draws the web pages |
| `src/burnish/output.py` | Text for people or events for programs, and the steps that commands share |
| `src/burnish/pitauto.py`, `src/burnish/pitburn.py`, `src/burnish/pitglyph.py`, `src/burnish/pitforge.py` | The commands: Auto, and those of each part |
| `src/burnish/cli.py` | Their options |
| `app/Sources/` | The Mac app, in SwiftUI |
| `app/build.sh`, `app/package.py` | Build the app, and the disk image people download |
| `.github/database.py` | Adds what people share to the database. A workflow runs it |
| `collector/` | Holds what people share until that has fetched it. Runs on Cloudflare |

### The app

The app holds no burning, measuring or judging of its own. It carries `macscsi` and the
Python files inside it, runs a command with `--events` for each task, and draws
what comes back. A saved result is opened the same way, with `show`, so it looks
exactly as it did live. Stop sends SIGINT.

Its window has two views. The simple one says what is in the drive, what can be done with it, and
what came of it. `Page.swift` works that out from what the tool has said, `Window.swift` lays it
out, and `Disc.swift` draws the disc. The advanced one has a screen for every tool, in `Views.swift`
and the files next to it. Its first screen is Auto, in `AutoView.swift`. That says the same as the
simple view, because both show the same `Page`. So you can switch at any time, and nothing has to be
kept in step. The toolbar belongs to both.

The downloaded app carries its own Python. One built with `make app` uses the Python 3
that comes with Apple's Command Line Tools, or one from Homebrew, MacPorts or
python.org. Results are kept in `~/Library/Application Support/Burnish/Results`. Those of
PitGlyph and Pit Tools, as the app was called before, are moved there when it starts.

`make app-test` starts the app twice with `BURNISH_TOUR` set. The first time, it runs every tool
on the simulated drive, stops one halfway, erases, burns, compares and copies a disc, makes a
test burn and a warm-up test, warms up, burns files on two more discs, and opens a saved result.
Afterwards macOS mounts an image that it made, to see that all files are in it. The second time,
it goes through the simple view: it gets to know the drive with a DVD-RW, burns two DVD+Rs with
Auto, and presses the buttons that a person would. Again and again it goes over to the advanced view
and back. It takes a picture of everything, and fails if anything went wrong.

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
reads, but some drives that do not know it may hang until they are unplugged. Burnish
says so if the drive never answers.

The formats were learned from QPxTool's plug-ins, and for the older Lite-On and the
Pioneer commands from [OptiScan](https://github.com/dhucul/OptiScan) too, which tried them
on real drives. The code here was written separately. Both are GPL and this project is
Apache-2.0, so their code must not be copied in.

Pioneer drives answer for DVDs as well. QPxTool scales those numbers by rough factors, and
Pioneer's own manuals only say that the command is "vendor unique", so Burnish would not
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
on DVDs, and 36 - 0.024 x number on CDs, for drives up to the PX-716. Burnish does the
same and saves the number itself too. Nobody has checked it against a known disc.

**Lite-On** drives can measure jitter, but their command has never been published. OptiScan
asks for it on CDs with `DF 1B A1` and `DF 1B A2`, or `DF 1B 80`, and calls the meaning of
the answers provisional. `burnish check --untested` sends the same commands at six places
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
been tried on a real drive with Burnish, so the JSON file keeps some of the drive's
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

### Warming up

`warmth.warm()` keeps the drive busy with whatever the disc in it allows. It tries these in
turn:

1. With a blank disc, the commands for [checking one](#blank-discs), over and over. The drive
   follows the empty groove with its laser on.
2. With a blank disc that is burned in one go, a simulated burn.
3. With anything else, reading it.

After the first two, the drive is made to stop and start, so that nothing of it is left and it
takes in the disc warm. If there is no way, as with a blank DVD+R in a drive that does not
know the first commands, `pitburn.py` asks for another disc, and then for the first one again.

`warmth` burns the same 700 MB six times, in the order rest, work, warm-up, warm-up, work,
rest, so that wear and drift cancel out. It counts errors in 12 places of each. The logarithms
of the scores are averaged for each burn and compared as three groups. Six burns say little
about how much two of the same kind differ, so 6% is assumed from the start, with the weight
of eight burns. That is about what ten burns of the same disc in a real SDRW-08D2S-U showed.

### Write strategies of a Plextor

| Command | |
|---|---|
| `E4 00`, 8 bytes in | The low half of byte 2 is the mode: 0 off, 1 auto, 4 forced, 8 on. With `10h` plus a mode in byte 2 of the command, it changes |
| `E4 02`, 8 bytes in, then 8 + 32 for each | The list. Byte 6 is how many. Each has its number, `A1` for DVD+R or `25` for DVD-R, 12 letters of the maker's code, whether it is on in byte 15, how often it was used in 16 and 17, and the speed in 18 |
| `E4 04`, nothing in or out | Makes one for the disc in the drive. Byte 2 is 1 for a quick one and 5 for a full one, and 2 more adds it to those there are |
| `E5 02`, 10 bytes out | `00 08 02 00 00 00 01 02`, its number, and 1 for on, 0 for off or `FF` to delete it |

They were learned from QPxTool. As one of the [burn switches](#burn-switches), "its own
strategies off" is mode 0.

### Reading ahead

A slim drive has a buffer of its own that can be empty after a tenth of a second. `ahead.py` has
a thread that keeps up to 128 MiB ready, and a burn starts once 40 MiB are there.

## Auto

`auto.py` has the rules. There are only a few, and nothing in them but sums.

**What to do with a disc.** `outlook()` says it before anyone starts: get to know the drive with a
DVD-RW or DVD+RW, or burn something on anything else that is blank.

**Speeds.** On a DVD+R or DVD+RW with one layer, a burn stops at up to 15 places. `Explorer` counts
the errors in the last 16 MB before each and gives them to `Choice`, which chooses the speed for the
next stretch:

1. `learn.Model` takes all stripes of the last ten discs of this kind, and of this disc so far, apart.
   That says how many times the errors each speed leaves, and how unsure that is.
2. `Model.draw()` draws one of the ways in which it could really be, and Auto goes by that. This is
   known as Thompson sampling. A speed is tried as often as it is likely to be the best one, which
   is often as long as nobody knows, and hardly ever once it is clear.
3. A speed that is not the best as far as anyone knows only gets a share of a disc: all of the first
   one, then 40, 25, 15 and 10%. One that did badly is not tried again on the next 30% of the disc.

Discs are different, so a whole disc at one speed says little about that speed. That is why Auto does
not try out speeds on discs that are burned in one go. It uses the best one that is known, or the one
in the middle, and only another one after a disc with a score over 100.

**Switches** only do something when a burn starts, so switch A is on for all of a disc or not at all:
off for the first one, on for the second, and then whatever left fewer errors. After four discs, the
other way gets another chance if it is too close to call.

**On made-up discs**, the real code came this close to the fewest errors that were possible. Each row
is 100 made-up drives with four speeds and discs that differ by about 30%:

| | 1st disc | 2nd | 3rd | 4th | 5th | 6th |
|---|---|---|---|---|---|---|
| Speeds differ a little, in any way | 13% more | 5% | 4% | 2% | 2% | 2% |
| Fast ones get much worse towards the edge | 15% more | 6% | 5% | 3% | 2% | 2% |
| Another speed is far better from some place on | 45% more | 12% | 8% | 5% | 4% | 4% |

In the first row, burning every disc at full speed came to 29% more. If the switch helps, the first
disc is worse than this, because it does not have it on.

**What others have found** about a kind of disc is a first guess, as the curve of each speed in
[burnish.json](#what-is-in-it). The model then only has to find out how this drive differs from that.
It expects 15% or so, and 30% if theirs have another firmware. If at least four discs stand behind it,
the first disc only gets as many tries as a second one would, and only at speeds that others have
used. Here 12 other people had burned four
discs each, in drives that differ from this one by about 8%. Each row is 50 made-up drives:

| | 1st disc | 2nd | 3rd | 4th | 5th | 6th |
|---|---|---|---|---|---|---|
| Speeds differ a little, in any way | 3% more | 2% | 2% | 1% | 1% | 1% |
| Fast ones get much worse towards the edge | 3% more | 2% | 3% | 1% | 1% | 1% |
| Another speed is far better from some place on | 3% more | 2% | 3% | 2% | 1% | 1% |

**A scan afterwards** counts errors all over the disc, so it says more than the 16 MB at each stop.
`learn.of_burn()` cuts it into the parts that had a speed of their own, or into pieces of 256 MB,
and keeps them with the result, laid out like the stripes of a test burn. So everything that goes by
test burns also goes by these.

**Getting to know a drive** burns 730 MB twice, first with the drive as it is, and then again right
away. If the drive burned something less than 30 minutes ago, it does that only once, because then it
is not cold. After that comes a test burn. The cost of a cold start is kept with its result.

What Auto says about a disc is `verdict()`. It compares two discs in 25 places that both of them have.

## Test burns

`forge.plan()` makes about 40 stripes in rounds. Each round has every way of burning once, and
begins one further than the last, so that no way always gets the inner or the outer end of it.
The first 24 MB of a stripe, or a third, only let the drive settle. Errors are counted in up
to 32 MB after that. The rounds are not counted in order, so that a test that is stopped has
something from all of the disc.

`learn.Model` takes the logarithm of all scores apart into

- a curve with 8 points for the kind of disc,
- one with 4 points for how each disc differs from that,
- one with 3 points for each speed, and a number for each switch.

It is solved by least squares, with a little resistance against curves that zigzag and against
differences that the results do not show. How much discs usually differ starts from a guess, and
is then taken from the results. Stripes that are far off count for less, such as one with dust
on it. The same sums give how sure each comparison is. It takes more to be sure of two speeds that
were never on the same disc. The bar is set so that fewer than one comparison in twenty finds a
difference that is not there. `tests/test_forge.py` tries that on a few hundred made-up discs, and
on the one real test burn there is.

A speed is best if it has the fewest errors, or at most 3% more and is faster. A switch has to
be clearly better, by at least a tenth.

**Recipes.** `Model.recipe()` takes the curves of all speeds at 25 places and looks for the
speeds that leave the fewest errors in all, with at most three changes. A change costs as much
as 15% of the errors at one place, so that there is a reason for each. The recipe counts if
it is sure to be better than the best single speed, and by at least 5%. The margin for that is
two thirds of the one for a speed. On made-up discs where every speed is as good as any other
all over, a recipe then comes up in fewer than one test burn in twenty.

A burn follows a recipe by pausing at each change and asking for the next speed, on discs that
go on without a gap. If it also checks itself, the speed that the checks allow is the limit.

## The shared database

[database.md](database.md) says what it is for. `shared.contents()` picks what is shared of a saved
result, mostly as short lists of numbers. Once someone has said yes, `shared.send_all()` posts every
result to the collector with `curl`, and remembers its name in `sharing.json`, next to the results.
The database says where the collector is. If it does not, `shared.link_for()` puts a result in a
link to the form `ISSUE_TEMPLATE/share.yml`. GitHub allows about 8,000 letters for that.

[The collector](../collector/README.md) only holds results. Every hour, and whenever someone sends a
form, the workflow `database.yml` runs `.github/database.py`, which

1. fetches what the collector holds, and reads every open issue with the label "shared result",
2. lets in what `shared.problem_with()` has nothing against. That only knows a fixed set of
   fields and what each may hold, because anyone on the internet can send something. The text
   never becomes part of a command, and only its letters and digits become part of a file name,
3. adds each result to the file for its drive and kind of disc in the folder `kinds` of the branch
   `database`, or saves it as `reports/<number of the issue>.json` if it came from a form. A file
   keeps the latest 250 results, and at most 60 of one person. Of older ones, `rank.counted()` only
   keeps how often each way was used and what came of it,
4. makes `burnish.json` and the tables in `README.md` anew from all of them, with
   `shared.combine()`,
5. has the collector delete what is in the branch now, and answers and closes the forms. For those
   that it does not let in, it says why.

`state.json` has the number of the last result that was fetched. If something goes wrong halfway,
nothing is lost and nothing is taken twice. An issue with the label "withdrawn" is taken out.
Nothing in the branch is ever run.

### Which way is best

`rank.work_out()` decides that for each kind of disc:

1. The latest 12 discs of each person, and 120 of everyone, go into the same model as someone's own
   discs.
2. `rank.simple()` says what a disc was mostly burned like, in at most three speeds, because Auto
   tries another one here and there.
3. Ways with the same switches and the same speeds one after the other become one if they change
   them within an eighth of the disc, or if they should differ by less than 5%. The one that stands
   for all of them should leave the fewest errors, but does not change unusually early or late. A
   way that fewer than 2% of the discs had is left out.
4. What to expect of a way comes from the model. The discs that were burned that way can have come
   out better or worse than that, and this moves it. All discs of one person count as one for that,
   and about four people are needed for half of the difference to count.
5. The order goes by the logarithm of those errors, plus one standard error, plus one and a half
   times the chance that a disc goes wrong, which is one in twenty as long as nobody knows.
6. The same is done again without each person who has sent more than a tenth of the discs. For every
   way, the worst of these places counts.
7. Of all ways within 3% of the first one, the one that was used most comes first.

On made-up discs, the way that comes first then leaves 1 to 3% more errors on average than the best
one there is.

### What is in it

`burnish.json` has `format`, `results`, `updated`, `collector`, where to send results, and three
lists:

| List | One for each | Holds |
|---|---|---|
| `kinds` | drive, kind of disc and maker's code | `options`, the ways to burn it, the best one first, with `best` and `verdict` for that one. `ways` are the single speeds, each with its `curve` from the middle to the edge, for Auto to start from. How many `tests`, `burns` and `people`, and the `date` of the last one |
| `burns` | the same with a speed, switches or a recipe | How many `burns`, and `score` in the middle, `best` and `worst` |
| `drives` | drive | How many `checks`, what `works` as how many said yes and no, `counts` for whose way of counting errors it knows, `connections`, and `warm_up` |

Each of the `options` has `name`, `x`, `switches` and `recipe`, which is a list of places on the disc
and speeds. Then come how often it was `used`, by how many `people`, how many discs were `right` or
`wrong`, the `score` in the middle, the range that it `usually` is in, and how many percent `more`
errors than with the first one to expect.

Burnish fetches it with `curl`, which comes with macOS, and keeps the copy with the results.
`shared.best_known()` looks at the results on this Mac first and at the copy after that. It only
takes what the drive offers for the disc.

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
| `drives` | `list` | `drives`. `makes_strategies` is whether one makes write strategies of its own |
| `info` | `info` | `info`, the same as `info --json`, `panel`, the rows to show, `target`, what can be burned on the disc, `test_burn` and `warmth`, what those tests would be like with it, and `known` and `warm_up`, what earlier ones have shown. `from` in them is `own` or `others`. `ways` are those of others, the best one first, with what came of each in words as `said`, and `same`, whether that was with the same firmware. `auto` is what [Auto](#auto) can do with it: `does` is `set up`, `burn` or `null`, with `minutes` and `steps` for the first, and for the second `warm_up` in minutes and `full`, how long the steps take for a full disc. `discs` are those of the same kind so far, and `lesson` is what the next one goes by |
| `image` | `image` | `image`: its name, size, label and number of files, `items` with the size of each thing it is made of, and `note` if something about it is odd |
| `opening` | the drive is open | `drive` |
| `log` | something worth telling a person happens | `text` |
| `unsupported` | the drive does not report error counts, or cannot check a blank disc | `message`, `detail` |
| `supported` | `quality --probe-only` succeeded | `driver`, `reading` |
| `start` | a test begins | `record`, `columns`, and the names and limits of what is measured, or `mb_s_1x`. For a burn, `parts` as `[first sector, x]` |
| `plan` | Auto starts | `steps`, each with a `key` and about how many `minutes` it takes, and `text`, what is special about it. For a burn also its `number` among the discs of its kind, the scores of those `before` it, and `last`, those of the last one as `[place, score]` |
| `step` | getting to know a drive goes on with the next of them | `key`: `cold`, `warm`, `erase`, `test`, `count` or `clear` |
| `tried` | it has burned something with the drive cold or warm | `key` and `score` |
| `stage` | a test moves on to its next part | `stage`: `transfer` and `seek` in a benchmark, `jitter` and `files` after a scan, `warm`, `erase`, `prepare`, `write`, `count` and `close` in a burn or test burn, `strategy` while a drive makes one, or what `check` tries next. A warm-up test also has `rest`, and says which burn it is with `n`, `count` and `after` |
| `check` | `check` has tried something | `row`: its name, whether it works (`null` if it was not tried), and details |
| `progress` | about ten times a second | `share` from 0 to 1, and what changed since the last one |
| `spin`, `burst`, `write_speed` | one result | `result` |
| `stripe` | a test burn begins with the next stripe | `n`, `count` and `way`, which is a number in `ways` of the record |
| `counted` | it has counted the errors in one | `stripe`: where it is, how it was burned and what was found |
| `checked` | a burn has checked itself | `check`: the stretch, its speed and what was found, and `share`. Auto adds `next_x`, the speed that comes now, and whether it is only a try, as `new` and `next_new` |
| `burned` | a warm-up test has counted the errors of one burn | `n`, and `result`: what came before it, and the score in each place |
| `learned` | `learned` | `kinds`: the best way for each kind of disc, and why |
| `strategies` | `strategies` | `mode`, `modes` with what each means, `on_request`, whether the drive makes one when it is asked, `strategies`, and those that are `new` |
| `share` | `share` | `url` of the form, and `text`, what is in it |
| `shared` | `share --send` | `result`, the file that was sent |
| `sharing` | `sharing` | `on`, whether results are shared, or `null` if nobody has decided, `possible`, whether there is a collector, and how many were `sent` just now |
| `database` | `database` | `database`, the same as burnish.json, `page` on GitHub, and whether it was `fetched` just now |
| `erased` | `erase` has finished | `target`, as in `info` |
| `ejected` | `eject` has finished | |
| `built` | `build` has finished | `image`: its name, size and checksum, and `path` |
| `done` | the end | `record`, and `paths` of the saved files, and of the `image` after `copy` |
| `next` | after `done`, if a burn goes on | `test`: `verify`, `quality`, or `burn` for another copy. Its events follow |
| `verdict` | Auto has scanned the new disc | `record` of the burn, with `score`, `auto.verdict`, which has a `title` and a `reason`, or `short` for where the score can be seen anyway, and `auto.lesson` |
| `set_up` | Auto has got to know a drive | `record` of the test burn, and `cold_start`, what that cost, or `null` |
| `discs` | `discs` | `discs`: every disc that was burned and scanned or only scanned, oldest first, with its `score` and a `curve` of `[place, score]` |
| `insert` | it needs another disc | `message`, and for another copy `copy` and `copies`. It goes on by itself once there is one |
| `error` | it could not go on | `message` |

In `progress`, `first`, `second`, `speed`, `jitter`, `beta`, `rate`, `state`, `buffer`,
`tracking` and `focus` are lists of `[column, value]`. A chart has `columns` columns from the start of the disc to
the end. `lost` is the columns with a place that could not be read. `rings` is a
list of `[ring, class]` for the disc map, from the hub outwards. `curve` is a list of
`[part, error score]`, for 48 equal parts of what is scanned. `spread` comes last, and
is the histogram of jitter as `bars` in those columns, with `ticks` to label them.

SIGINT and SIGTERM both stop a test. It saves what it has and sends `done`. They are
ignored while a burned disc is being closed, because stopping would only spoil it.
