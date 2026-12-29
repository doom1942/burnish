# How Burnish works

This is for you if you want to change something, or if you're just curious how a Mac talks to a DVD drive. If you'd
rather know what the numbers mean, [that's over here](results.md).

## Talking to the drive

Windows tools send commands to a drive through ASPI, or through SPTI, which replaced it. macOS has its own way to do that
in `SCSITaskLib`. It's public, it's just not very well known.

| Layer | Windows | What Burnish uses it for |
|---|---|---|
| `SCSITaskDeviceInterface` | ASPI, SPTI | Everything. It sends any command, and returns the data and the error details |
| `MMCDeviceInterface` | none | The way in, because an optical drive only hands out a `SCSITaskDeviceInterface` through this. It can also ask about a disc that's mounted |
| `diskutil` (DiskArbitration) | volume notifications | Unmounting the disc |
| `/dev/rdiskN` | `\\.\D:` | Plain reads if you want them, with no control over the speed |

### Opening an optical drive

The order matters:

1. `IOCreatePlugInInterfaceForService(service, kIOMMCDeviceUserClientTypeID, kIOCFPlugInInterfaceID, ...)`
2. `QueryInterface(kIOMMCDeviceInterfaceID)`
3. `GetSCSITaskDeviceInterface()`
4. `ObtainExclusiveAccess()`

Version 0.1 got step 1 wrong. It asked for `kIOSCSITaskDeviceInterfaceID`, which the plug-in for optical drives doesn't
have, and got `kIOReturnNoResources` back. That looked like macOS 15 had locked everyone out. It hadn't, and there's no
need for a private API.

You can get the same error for a completely different reason. redumper's documentation mentions it when a program is run
from Desktop, Documents or Downloads. `macscsi` looks up what's really behind the error and says so.

### Holding on to it

Step 4 fails while the disc is mounted, so Burnish unmounts it first. As soon as a program lets go of the drive, macOS sees
the disc again and mounts it. So a test has to keep one connection from start to finish. That's what `macscsi --session` is
for: commands go in on stdin, and replies come out on stdout.

macOS also has a look at every disc that goes in, and step 4 fails while it does. `open_drive()` in `drive.py` unmounts the
disc and keeps trying for up to 30 seconds.

`macscsi --session --shared` stops after step 2 and leaves the drive with macOS. All it has then are the calls of
`MMCDeviceInterface`. Those can ask about the drive and the disc, but can't read, write or erase. The app uses this to say
what's in the drive while the disc stays mounted. There's no call for the size of a disc, for Blu-ray discs, or for most of
what a maker has added.

If the drive can't be opened, `info` falls back to `dvd+rw-mediainfo` if you have it, and says so.

## What's where

| File | What it does |
|---|---|
| `src/macscsi.c` | Talks to IOKit. Lists drives and sends commands |
| `src/burnish/mmc.py` | Builds commands and decodes replies. Doesn't talk to anything |
| `src/burnish/drive.py` | Picks a drive, unmounts, and holds the connection |
| `src/burnish/info.py` | Details about the drive and the disc |
| `src/burnish/explore.py` | Reads every setting that a drive has |
| `src/burnish/switches.py` | The burn switches: HyperTuning, SmartBurn and the like |
| `src/burnish/signs.py` | Works out which of those is which |
| `src/burnish/rates.py` | Requests DVD speeds and reads back the nominal write speeds by sector |
| `src/burnish/slower.py` | Asks a drive for slower speeds than it lists, and times it |
| `src/burnish/makers.py` | The settings that a Plextor or a Pioneer keeps |
| `src/burnish/strategies.py` | The write strategies that some Plextors make |
| `src/burnish/drivers.py` | Gets error counts out of each family of drives |
| `src/burnish/scan.py` | Reads error counts and jitter across a disc, and grades it |
| `src/burnish/versus.py` | Which burn a scanned disc comes from, and whether it's better than another one |
| `src/burnish/check.py` | Tries everything once, and writes down what the drive answered |
| `src/burnish/bench.py` | Transfer rate, surface, seek, burst, spindle, CPU load |
| `src/burnish/blank.py` | Focus and tracking errors on a blank disc |
| `src/burnish/files.py` | Which files are on a disc, and which of them are on bad spots |
| `src/burnish/images.py` | Reads disc images of all sorts, and writes new ones |
| `src/burnish/build.py` | Makes a disc out of files and folders |
| `src/burnish/video.py` | DVD-Video: where its files have to go, and where a second layer can start |
| `src/burnish/writer.py` | Erasing, burning and closing: what each kind of disc needs, and in what order |
| `src/burnish/booktype.py` | Tells a drive what a DVD+R should say it is |
| `src/burnish/burn.py` | Picks a speed, simulates writes, and hands over to `cdrecord` |
| `src/burnish/ahead.py` | Reads what goes onto a disc a good way ahead |
| `src/burnish/careful.py` | A burn that checks itself, and when it slows down |
| `src/burnish/warmth.py` | Warms a drive up, and tests whether that helps |
| `src/burnish/forge.py` | Test burns: plans the stripes, burns them, and counts their errors |
| `src/burnish/trials.py` | In what order to try the burn switches, and what came of it |
| `src/burnish/learn.py` | What earlier burns say about the best way to burn a kind of disc |
| `src/burnish/auto.py` | The rules of Auto: which speed is next, what came of it, and what to do with the disc in the drive |
| `src/burnish/shared.py` | The shared database: what goes in, and what's let in |
| `src/burnish/crowd.py` | What others have found: fetching it, going by it, and how someone's own discs came out next to theirs |
| `src/burnish/github.py` | Signs in with GitHub, keeps the key, and writes a comment |
| `src/burnish/rank.py` | Which way to burn a kind of disc is best, out of everyone's discs |
| `src/burnish/picture.py` | Turns readings into something a chart can show, while they come in |
| `src/burnish/report.py` | Judges, saves and loads results |
| `src/burnish/pages.py` | Draws the web pages |
| `src/burnish/output.py` | Text for people or events for programs, and the steps that commands share |
| `src/burnish/pitauto.py`, `src/burnish/pitburn.py`, `src/burnish/pitglyph.py`, `src/burnish/pitforge.py`, `src/burnish/pitdrive.py`, `src/burnish/pitshare.py` | The commands |
| `src/burnish/cli.py` | Their options |
| `app/Sources/` | The Mac app, in SwiftUI |
| `app/build.sh`, `app/package.py` | Build the app, and the disk image that people download |
| `.github/database.py` | Adds what people share to the database. A workflow runs it |

### The app

The app doesn't burn, measure or judge anything itself. It carries `macscsi` and the Python files around, runs a command
with `--events` for each task, and draws what comes back. It opens a saved result in the same way, with `show`, so that
looks exactly as it did live. Stop sends SIGINT.

There are two views. The simple one says what's in the drive, what you can do with it, and what came of that. `Page.swift`
works it out from what the tool has said, `Window.swift` lays it out, and `Disc.swift` draws the disc. The advanced one has a
screen for every tool, in `Views.swift` and the files next to it. Its first screen, Auto, says the same as the simple view,
because both of them show the same `Page`. That's why you can switch at any time and nothing has to be kept in step.

The app you download carries its own Python. If you build one with `make app`, it uses the Python 3 from Apple's Command
Line Tools, or one from Homebrew, MacPorts or python.org. Results go in `~/Library/Application Support/Burnish/Results`.
Anything left from PitGlyph and Pit Tools, as the app used to be called, moves there when it starts.

`make app-test` starts the app twice with `BURNISH_TOUR` set. The first time, it runs every tool on the simulated drive. It
stops one halfway, erases, burns, compares and copies a disc, does a test burn and a warm-up test, changes a setting of the
drive, closes a disc, burns files on two more, signs in to a made-up GitHub, and opens a saved result. Afterwards macOS mounts an
image that it made, to see that all the files are in there. The second time, it goes through the simple view: it gets to know the drive with a DVD-RW,
finds HyperTuning, burns two DVD+Rs, and presses the buttons a person would press. In between it keeps going over to the
advanced view and back. It takes a picture of everything, and fails if anything went wrong.

## Error counts

MMC has no command for these, so every maker added its own. In `drivers.py`, a family of drives is a `Driver`. It says which
discs it can do and whose drives it's for, and knows how to start, take a reading, get past a damaged spot, and put the drive
back to normal. A scan uses the first family that the drive answers to. If there isn't one, there's no grade.

Some drives say yes to a command they don't really know, and then give the same empty answer over and over. So a family only
counts if the second reading comes from further on.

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

A maker's own commands only go to its own drives. `F3 0E` goes to any drive. All it does is read, but a drive that doesn't know
it may hang until you unplug it. Burnish says so if a drive never answers.

I learned the formats from QPxTool's plug-ins. For the older Lite-On and the Pioneer commands,
[OptiScan](https://github.com/dhucul/OptiScan) helped too, and its author has tried them on real drives. The code here was
written separately. Both of those are GPL and this is Apache-2.0, so please don't copy from them.

Pioneer drives answer for DVDs as well. But QPxTool scales those numbers by rough factors, and Pioneer's own manuals only call
the command "vendor unique". Burnish wouldn't know what it was showing you, so it doesn't.

### The Lite-On command

| | |
|---|---|
| Command | `F3 0E 00 00 00 00 00 00 10 00 00 00`, 16 bytes in |
| Byte 8 | On DVDs, sectors per reading: `10h` is 16, one ECC block. Zero on CDs and Blu-ray discs |
| Reply 0-3 | Position. A sector number, or minutes, seconds and frames in bytes 1-3 on CDs |
| Reply 4-5 | PI errors, C1 or LDC |
| Reply 6-7 | PI failures, C2 or BIS |

Seek to the start, then keep asking. Each call reads the next stretch and returns its counts: 16 sectors on DVDs, 75 on CDs, 32
on Blu-ray discs.

**The next stretch doesn't start where the last one ended.** That's easy to get wrong, and Burnish did until version 0.6.0. An
ASUS SDRW-08D2S-U (firmware BA01, made by Lite-On) moves on 16 to 19 sectors on a DVD, mostly 17, and its first position after a
seek to 0 is 1. So it counts about 94% of the disc. That's why PI errors are added up over eight readings in a row, and not over
128 sectors, which would hold seven or eight. What this drive answered is in `tests/replies`.

### Jitter

| Family | Commands | One reading |
|---|---|---|
| Plextor | `EA 15 10` starts, `EA 16 10` returns 16 bytes, `EA 17` ends | 256 sectors on DVDs, 75 on CDs, read by the computer |

Beta is in bytes 10-11, in tenths of a percent, and can be negative. Bytes 12-13 are a number that goes down as jitter goes up.
QPxTool turns it into percent with 32 - 0.024 x number on DVDs, and 36 - 0.024 x number on CDs, for drives up to the PX-716.
Burnish does the same, and saves the number itself too. Nobody has checked that against a disc with a known jitter.

**Lite-On** drives can measure jitter, but their command was never published. OptiScan asks for it on CDs with `DF 1B A1` and
`DF 1B A2`, or `DF 1B 80`, and calls the meaning of the answers provisional. `burnish check --untested` sends the same commands
at six places and saves the answers, without calling them jitter. If you have a drive or a program that's known to be right,
putting the two side by side would settle it.

### Adding a family

1. Write a `Driver` in `drivers.py` and add it to `DRIVERS`. If it can measure jitter, give it `jitter_sectors`, `start_jitter`
   and `read_jitter`.
2. Teach `tests/fake_drive.c` its commands, under a new `FAKE_MAKER`.
3. Add it to `TestDrivers.MAKERS`. The tests then check that it finds the same errors as every other family, and leaves the
   drive as it was.

## The settings of a drive

A drive keeps its settings on numbered pages, and `MODE SENSE` can ask for two versions of each: how it's set, and which bits a
program may change. MMC describes about a dozen of them. The rest are up to the maker, and that's where the interesting ones
are.

`explore.pages()` reads all of them. `not_known()` then picks the bits that can be changed on pages that MMC doesn't describe and
that `switches.py` doesn't know. Burnish never writes to those. It lists them, and they go into the database.

### Burn switches

Page 30h belongs to the maker. The SDRW-08D2S-U answers `2E 00 00 1B 00 ..` for how it's set and `00 2E FF FF 00 ..` for what
may change. So the first byte lists the switches it has, and the second the ones that are on. The next two count how often the
drive has stopped during a burn and picked up again. At least they do on a Ricoh, where `cdrecord` shows them.

| Bit | |
|---|---|
| 1, 2, 3 | Switch A, B and C. Not documented |
| 5 | Turns automatic speed control off. Ricoh drives have the same bit there |

`switches.py` only believes a page that looks just like this, because another maker could use the number for something else.
It sets the switches with `MODE SELECT` before the disc is erased or burned, and then has the drive stop and start, so that it
takes the disc in with them. Afterwards it puts them back. If there's a finished disc in the drive, a change makes the drive
look at it again. Between two stripes of a DVD-RW, it didn't.

### Which one is HyperTuning

Lite-On has three more settings for burning: HyperTuning, Online HyperTuning and OverSpeed. ImgBurn lists them in that order with
SmartBurn last, just like the bits. ImgBurn's author also says that those three are off in a new drive and SmartBurn is on,
[and so they are here](https://forum.imgburn.com/topic/18912-verify-error-with-ihas624-b/). That's a good guess, and still a
guess. So `signs.py` ignores it and goes by what the drive does.

`Trial` needs a blank DVD+R or DVD-R. For each try it sets one switch, has the drive look at the disc again, notes which speeds it
offers, and then sends `SEND OPC INFORMATION`, which has the drive set its laser in the test area of the disc. The clock runs until
it's done. The order is nothing, nothing, A, B, C, nothing, C, B, A, nothing, so that a drive that slowly warms up doesn't look like
a switch. The first try doesn't count. Then everything that seems to do something gets two more goes, with nothing on in between.

`judge()` then decides:

| Sign | It's |
|---|---|
| The drive offers a faster speed than with nothing on | OverSpeed |
| It takes at least 2 seconds and 20% longer to set the laser. If two of them do, the one that takes clearly longest | HyperTuning |
| In a test burn, there are at least 1.5 more stops in each stripe | Online HyperTuning |
| The other two are known | Whatever is left |

A difference only counts if the chance that it was luck is below 2%. That comes from an exact rank test, which just asks how many of
all the ways to shuffle the numbers would look at least as good.

The names are kept in `drives/`, next to the results, with everything else that the drive has said about itself. Results always
say `a`, `b` and `c`, because the name may only turn up later. `Output` puts the names in when somebody reads them.

### Other makers

`makers.py` has the settings that a Plextor and a Pioneer keep. For Plextor they're in both `cdrecord` and QPxTool, which agree. For
Pioneer they're in OptiScan, and partly in QPxTool. Each is only offered if the drive answers when it's asked for it, and read back
after every change. Nobody has tried them with Burnish on a real drive.

### Write strategies of a Plextor

| Command | |
|---|---|
| `E4 00`, 8 bytes in | The low half of byte 2 is the mode: 0 off, 1 auto, 4 forced, 8 on. With `10h` plus a mode in byte 2 of the command, it changes |
| `E4 02`, 8 bytes in, then 8 + 32 for each | The list. Byte 6 is how many. Each has its number, `A1` for DVD+R or `25` for DVD-R, 12 letters of the maker's code, whether it is on in byte 15, how often it was used in 16 and 17, and the speed in 18 |
| `E4 04`, nothing in or out | Makes one for the disc in the drive. Byte 2 is 1 for a quick one and 5 for a full one, and 2 more adds it to those there are |
| `E5 02`, 10 bytes out | `00 08 02 00 00 00 01 02`, its number, and 1 for on, 0 for off or `FF` to delete it |

These come from QPxTool too. As one of the burn switches, "its own strategies off" is mode 0.

## Quick scans

A quick scan is `run_quick()` in `scan.py`. It runs the ordinary scan for 16 readings (2 on a CD, 8 on a Blu-ray disc) at each of
360 places, so it works with every family of drives. Speed is only measured between readings in the same place. The record has
`sampled`, and no totals.

## Blank discs

`blank.py` has a class for each maker. The commands are the ones that QPxTool sends. None of them has been tried on a real drive
with Burnish, so the JSON file keeps some of what the drive said in `answers`.

| Family | Commands |
|---|---|
| Lite-On / MediaTek | `DF 08 01` starts at the speed in byte 7, with byte 3 set to 3 on DVDs, or byte 4 set to 2 on CDs, and 16 zero bytes out. `DF 08 02` returns the tracking error in byte 0 and the focus error in byte 1. `DF 02 09` says where the laser is |
| Plextor | `F3 1F 03 01` starts, with the first and last sector. `F5` with `0C` in byte 3 returns 206 bytes, with a pair for every 25,600 sectors on DVDs or minute on CDs from byte 8. `F3 1F 04` ends |
| BenQ, DVDs only | `FD FB "BENQ" 05`, with a speed and an address. The answer has tenths in bytes 3-4 and 5-6 |

## Files

`files.py` reads just enough of ISO 9660 (ECMA-119, with Joliet and Rock Ridge) and UDF (ECMA-167) to list every file with its
extents. It tries UDF first, because the ISO 9660 side of a Windows disc often holds nothing but a note. It reads directories 64 KB
at a time, for 20 seconds at most, and a damaged one only costs you what's in it.

That only happens after a test that found bad spots, on the same connection, or when you ask whose a sector is. File names are kept
in the result and never in the log, because a problem report quotes the log.

## Burning

`writer.py` does this with the standard commands of MMC-5. What each kind of disc needs, and in what order, comes from MMC-5 and the
[recipes of the libburnia project](https://dev.lovelyhq.com/libburnia/libburn/src/tag/1.4.0/doc/cookbook.txt). I compared it with
what `cdrecord` sends to the simulated drive. There's no code from either in here.

| Disc | Before | The data | After |
|---|---|---|---|
| CD-R, CD-RW | Write parameters, speed, calibrate, cue sheet | From sector -150, starting with 150 empty ones | Flush |
| DVD-R, DVD-RW | Write parameters, reserve the track, speed, calibrate | From 0 | Flush |
| DVD+R | For two layers, where the second one starts. Speed, calibrate | From 0 | Flush, close the track, close the disc |
| DVD+RW | Format in the background if it is new, speed | From 0 | Flush, stop formatting, close the session |

- The first two are written in one go ("disc at once"), so they're finished as soon as the drive has everything. A DVD+R doesn't
  want write parameters at all.
- If a write answers "long write in progress", the drive's buffer is full. Send it again.
- The clock for the write speed starts once the drive has taken more than its buffer can hold. Until then, nothing has to have
  reached the disc.
- Drives don't agree on how a DVD+R should be closed, so there are three ways to try.
- Whatever comes afterwards happens on the same connection. If the drive still thinks that the disc is blank, it has to stop and
  start first.
- The connection also stays open between copies, so macOS never sees the discs in between. `wait_for_disc()` asks once a second, and
  only believes in a new disc after the drive has said that there was none.

### The book type

A DVD+R says in its lead-in what it is, and a drive can write DVD-ROM there. MMC has no command for it. The makers' own come from
`dvd+rw-booktype` by Andy Polyakov, which is in the public domain. As that does, `booktype.py` first asks something that only the
right make of drive answers. If it doesn't, nothing gets set.

| Made by | Asks | Sets |
|---|---|---|
| Lite-On | `DF 00 0F`, 128 bytes in | `DF 00 0F 01`, with 1 in byte 4 for DVD-ROM |
| LG | `FA`, 4 bytes in | `FC 00 "+RTB"`, with 4 bytes out: zeros for DVD-ROM, or `A0 E0 00 00` |
| Plextor | `E9 00 22 0A`, or `0E` for two layers | `E9 10 22 0A`, with 1 in byte 5 for DVD-ROM |
| BenQ | `FD F1 "BENQ"`, which also opens its settings | `FE 05`, with the book type in byte 2. Then `FD F2 "BENQ"` |
| Ricoh | Whether there is a mode page 30h | `F9 14`, with the book type in byte 2 |

### Burning in stretches

A burn that checks itself has to stop on the way, and so does a test burn. `Writer.write()` carries on from where it is, so each
stretch is one call, and a flush after it gets everything onto the disc.

| Disc | |
|---|---|
| DVD+R, DVD+R DL | The next block follows without a gap. `READ TRACK INFORMATION` has to confirm that |
| DVD+RW | Written in place, so anything goes |
| DVD-R, DVD-RW | "Incremental" write parameters in packets of 16 sectors, and no reserved track. The drive leaves a small gap, so it's asked where to go on. Only a test burn can live with that. A DVD-RW that was erased quickly can't do it. Feature 21h isn't active then |

To count errors on a disc that isn't finished, `forge.Counter` starts the driver for the drive, scans, and stops it again each time,
because some drives can't write in their test mode. It stays 2 MB away from the end of what's been written, because drives read
ahead.

### Closing a disc

`finish_open()` closes one that somebody else left open, with the same three tries as after a burn. `is_open()` goes by what the
drive says about the disc: "incomplete", or for a DVD+RW, that formatting in the background never finished.

### Warming up

`warmth.warm()` keeps the drive busy with whatever the disc in it allows. It tries these in turn:

1. With a blank disc, the commands for [checking one](#blank-discs), over and over. The drive follows the empty groove with its
   laser on.
2. With a blank disc that's burned in one go, a simulated burn.
3. With anything else, reading it.

After the first two, the drive has to stop and start, so that it takes the disc in again now that it's warm. Sometimes there's
no way, as with a blank DVD+R in a drive that doesn't know the first commands. Then `pitburn.py` asks for another disc, and after
that for the first one again.

`warmth` burns the same 700 MB six times, in the order rest, work, warm-up, warm-up, work, rest, so that wear and drift cancel out.
It counts errors in 12 places of each. The logarithms of the scores are averaged for each burn and compared as three groups. Six
burns don't say much about how far two of the same kind can be apart, so it starts by assuming 6%, with the weight of eight burns.
That's about what ten burns of the same disc in a real SDRW-08D2S-U showed.

### Reading ahead

A slim drive can run out of buffer after a tenth of a second. `ahead.py` has a thread that keeps up to 128 MiB ready, and a burn
starts once 40 MiB are there.

## Auto

`auto.py` has the rules. There aren't many, and they're nothing but sums.

**What to do with a disc.** `outlook()` says that before anyone starts: get to know the drive with a DVD-RW or DVD+RW, or burn
something on anything else that's blank.

**Speeds.** On a DVD+R or DVD+RW with one layer, a burn stops at up to 15 places. `Explorer` counts the errors in the last 16 MB
before each and hands them to `Choice`, which picks the speed for the next stretch:

1. `learn.Model` takes all stripes of the last ten discs of this kind, and of this disc so far, apart. That says how many times the
   errors each speed leaves, and how unsure that is.
2. `Model.draw()` draws one of the ways in which it could really be, and Auto goes by that. It's called Thompson sampling. A speed
   gets tried as often as it's likely to be the best one. That's often as long as nobody knows, and hardly ever once it's clear.
3. A speed that isn't the best as far as anyone knows only gets a share of a disc: all of the first one, then 40, 25, 15 and 10%. If
   it does badly, it doesn't get another go on the next 30% of the disc.

Discs differ, so one whole disc at one speed says little about that speed. That's why Auto doesn't try out speeds on discs that are
burned in one go. It uses the best one that's known, or the one in the middle, and only another one after a disc that scored over
100.

**Switches** only do something when a burn starts, so one is on for all of a disc or not at all. What `trials.py` has found to help with
this kind of disc is on, and so is what others have found, if two people agree. A switch that only might help is off for the first
disc, on for the second, and then whatever left fewer errors. After four discs, the other way gets another chance if it's too close to
call. Those that might help are the ones that did with another kind of disc in this drive, and HyperTuning. No disc tries more than one.
`signs.tuner()` says which switch is HyperTuning. With the first blank disc, Auto finds that out before it burns anything.

**On made-up discs**, the real code came this close to the fewest errors that were possible. Each row is 100 made-up drives with four
speeds and discs that differ by about 30%:

| | 1st disc | 2nd | 3rd | 4th | 5th | 6th |
|---|---|---|---|---|---|---|
| Speeds differ a little, in any way | 13% more | 5% | 4% | 2% | 2% | 2% |
| Fast ones get much worse towards the edge | 15% more | 6% | 5% | 3% | 2% | 2% |
| Another speed is far better from some place on | 45% more | 12% | 8% | 5% | 4% | 4% |

Burning every disc in the first row at full speed came to 29% more. If the switch helps, the first disc is worse than this, because
it doesn't have it on.

**What others have found** about a kind of disc is a first guess, as the curve of each speed in [burnish.json](#whats-in-it). The model
then only has to find out how this drive differs from that. It expects 15% or so, and 30% if theirs have another firmware, or if no two
people got the same. With at least four discs behind it and two people who agree, the first disc only gets as many tries as a second one
would, and only at speeds that others have used. Here 12 other people had burned four discs each, in drives that differ from this one by about 8%. Each row is 50 made-up drives:

| | 1st disc | 2nd | 3rd | 4th | 5th | 6th |
|---|---|---|---|---|---|---|
| Speeds differ a little, in any way | 3% more | 2% | 2% | 1% | 1% | 1% |
| Fast ones get much worse towards the edge | 3% more | 2% | 3% | 1% | 1% | 1% |
| Another speed is far better from some place on | 3% more | 2% | 3% | 2% | 1% | 1% |

**A scan afterwards** counts errors all over the disc, so it says more than the 16 MB at each stop. `learn.of_burn()` cuts it into the
parts that had a speed of their own, or into pieces of 256 MB, and keeps them with the result, laid out like the stripes of a test
burn. So everything that goes by test burns goes by these too.

**Getting to know a drive** burns 730 MB twice, first with the drive as it is, and then again right away. If the drive burned
something less than 30 minutes ago, once will do, because then it isn't cold. Then come [the switches](#trying-the-switches),
[slower speeds](#slower-than-the-drive-says) and a test burn. What a cold start costs is kept with its result. If the drive changes
speed on the way, only what it burned before that counts there.

What Auto says about a disc is `verdict()`. It compares two discs in 25 places that both of them have.

## Test burns

`forge.plan()` makes about 40 stripes, in rounds. Each round has every way of burning once, and starts one further along than the last,
so that no way always gets the inner or the outer end of it. The first 24 MB of a stripe, or a third of it, only let the drive settle.
Errors are counted in up to 32 MB after that. The rounds aren't counted in order, so that a test you stop has something from all over
the disc.

`learn.Model` takes the logarithm of all scores apart into

- a curve with 8 points for the kind of disc,
- one with 4 points for how each disc differs from that,
- one with 3 points for each speed, and a number for each switch.

It's solved by least squares, with a little resistance against curves that zigzag and against differences that the results don't show.
How much discs usually differ starts as a guess and is then taken from the results. Stripes that are far off count for less, such as
one with dust on it. The same sums say how sure each comparison is, and it takes more to be sure about two speeds that were never on
the same disc. The bar is set so that fewer than one comparison in twenty finds a difference that isn't there. `tests/test_forge.py`
tries that on a few hundred made-up discs, and on the one real test burn there is.

A speed is best if it has the fewest errors, or at most 3% more and is faster. A switch has to be clearly better, by a tenth at least.

### Trying the switches

Stripes can't say what a switch does, because it only does something from the start of a burn. A DVD-RW has to go down in one go, and
part-way through one, my drive doesn't even look at the disc again when a switch is flipped. So `pitforge.try_switches()` burns the first
700 MB of a rewritable disc again and again, always at the same speed, and counts the errors in the same 12 places.

`trials.ORDERS` says which switches are on in each burn. With three or four of them it takes eight burns, and with one or two it takes
four. Every switch is on in half of them. Any two are both on, both off, or only one or the other of them, equally often. That's called
a factorial design. All eight burns say something about each switch, so it takes half as many as trying them one at a time, and it shows
if two only do something together. The order is the one in which a drive that slowly changes on the way makes the least difference. The
first burn has nothing on, and while it gets to know a drive that's the one that it has just made with the drive warm.

Everything else has to be the same in these burns, and my drive makes that hard. Asked for 4x, it burns at 3x up to 270 MB, stops for
three seconds and goes on at 4x. In the first test on it, the errors before that place differed by 12% from burn to burn, and after it by
25%, with the same factor all the way to the end. No switch did as much. So `writer.change_of()` compares the speed in the three places
before and after each spot, 32 MB each, and looks for a change of more than 20%. A drive that gets faster little by little doesn't count.
If there is one, `trials.steadier()` takes the fastest speed on offer that's no faster than the drive was before that, and the burn with
nothing on is made again.

For `learn.Model`, each of these burns is one stripe, and a steady one: two burns in the same place differ by about 6%, where two stripes
of a test burn differ by 15 to 20%. It takes that 6% from my drive and corrects it by what it sees. With several switches on, their
factors multiply. How many errors these burns had in all is kept out of everything else, because it says nothing about the disc or the
speeds.

If a switch, or two of them together, clearly helps, there's another burn with just that, unless there has been one. That can happen
twice. Then the stripes of the test burn come, with whatever helped on all along. On made-up drives, a switch that leaves 20% fewer
errors is found in 9 of 10, one that leaves 12% fewer in half of them, and one that does nothing seems to help in 1 of 20.

**Recipes.** `Model.recipe()` takes the curves of all speeds at 25 places and looks for the speeds that leave the fewest errors in all,
with at most three changes. A change costs as much as 15% of the errors in one place, so there has to be a reason for each. The recipe
counts if it's sure to be better than the best single speed, and by at least 5%. The margin for that is two thirds of the one for a
speed. On made-up discs where every speed is as good as any other, a recipe comes up in fewer than one test burn in twenty.

A burn follows a recipe by pausing at each change and asking for the next speed, on discs that carry on without a gap. If it checks
itself as well, the speed that the checks allow is the limit.

### Slower than the drive says

A drive says which speeds it has for the disc in it, in GET PERFORMANCE. `burn.pick_speed()` only ever asks for one of those.
`slower.look()` also asks for 2x and for 1x, if the slowest one on the list is faster than that. A successful command alone says
little. `rates.try_rates()` asks for the nominal write plan with GET PERFORMANCE type 0. If the usual SET STREAMING request
does not work, it also tries matching read and write speeds, with and without Exact, and SET CD SPEED. A plan must cover
the simulated length and stay within 10% throughout every reported zone. A drive without a usable plan can still be timed.

Burnish repeats the selected request after reserving the track. It sends 400 MB with the test write bit on and times the
transfer once the buffer is full. The average, median and final measured speeds have to be within 15% of the request,
with no lasting increase or conflicting plan. This keeps 2.4x separate from 2x. Burnish reuses a successful method for
that drive and disc type. It checks a locally timed speed again before sending real data if the drive reports a plan.

The optional `slower --write-test` uses a real sequential DVD-RW track. It tests the speed controls after
reservation and laser calibration. One exact request covers only the reserved track. If every reported plan disagrees,
it still issues an accepted request and measures the resulting transfer. No pauses are inserted to manufacture
a lower average. A completed measurement supersedes a simulation for that speed and leaves the other speed alone.

Then the drive goes through closing the disc. What closes a DVD-RW has to reach
35 mm from the middle, [about 1 GB out](https://lists.alioth.debian.org/pipermail/debburn-devel/2011-March/000839.html), and I don't
know yet which drives go through all of that with the laser on low. So Burnish allows for five minutes each at 3x.

Why 400 MB? Asked for 4x, my drive burns at 3x up to about 270 MB, stops for three seconds, and goes on at 4x. One that did the same
from 1x to 3x would look as if it could do 1x. `writer.sped_up()` takes the speed of every 32 MB, and finds the place from which on a
drive was more than a quarter faster than it was asked to be. A speed that a drive leaves like that doesn't count. A burn at one
speed goes through the same check, and what comes of it is in its record as `sped_up`: the `sector`, how fast it was after that as
`x`, and `text` for people. It takes two such parts, so one slip doesn't count.

A drive stays in its test mode until it hears otherwise, and may then only pretend to erase a disc. `writer.for_real()` ends it, after
each simulated burn and before anything gets erased. A drive can also take the disc for a burned one after that. So before the next
speed, `slower.blank_again()` has it look at the disc afresh, and erases it if that isn't enough.

What came of it is kept with what's known about the drive, for each maker's code. From then on, `slower.add()` puts the speeds that
work on the list, as `unlisted_x`, before anything else looks at it. If nobody has asked this drive yet, it takes those that work for
others with the same drive and firmware, or that they have burned such a disc at. `Choice` leaves them out until a test burn has had
them, and `writer.listed_speeds()` has only what the drive says itself.

It only takes a DVD-RW, because that has a test mode and can be used again.

## Two scans

`versus.py` finds out which burn a disc comes from. A scan right after a burn is in the record of that burn. For any other, it looks
for burns of the same kind and code with as many sectors, before the scan. If there are several, the last one is on a disc that can
be burned again, and for others it stays open.

`compare()` takes the average of both counts in 48 equal parts of what both scans cover. `_turns()` then looks for the place where
both discs get worse: the one that splits the parts into two groups with the least scatter within them, on a logarithmic scale. It
counts if that takes away half of the scatter and both discs have at least twice the errors after it. If both have an error score
of over 100 from there on, Burnish advises to put less on such a disc. What's before and after is compared on its own. Two averages count as the same if they're within 15%, or 30% if the two were read at speeds more than 15%
apart, or in different drives. On my three burns of one disc, that finds the same place each time, 3.5 GB.

If a scan was started by hand and read as Burnish would have, `teach()` adds what it found to the record of the burn. So Auto goes by
it from then on.

## The shared database

[database.md](database.md) says what it's for. GitHub only takes something from people it knows, so `github.py` signs them in. It uses
[the way for programs that can't keep a secret](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-a-user-access-token-for-a-github-app):
GitHub hands out a code, the person types that in on GitHub's website, and `github.py` keeps asking until there's a key. The "GitHub
App" behind it belongs to me. It's installed in this project only, and may do nothing but write in its issues, so that's all a key is
good for. The client ID in `github.py` isn't a secret, and there is no other. A key lasts eight hours and comes with the means to get the
next one. Both are in the Keychain, put there by Apple's `security`, so that a new version of the app can still read them. Neither ever
shows up in the arguments of a program.

`shared.contents()` picks what's shared of a saved result, mostly as short lists of numbers. `shared.send_all()` puts everything that
others don't have yet into one comment on the inbox, which is [an issue](https://github.com/doom1942/burnish/issues/36), and remembers
the names of those results in `sharing.json`, next to them. What a drive says about itself goes along when there's something new in it.
For people who'd rather not sign in, `shared.link_for()` puts one result in a link to the form `ISSUE_TEMPLATE/share.yml`. GitHub allows
about 8,000 letters for that.

Whenever there's a new comment on the inbox, or somebody sends a form, the workflow `database.yml` runs `.github/database.py`, which

1. reads the comments that Burnish has left on the open issue with the label "inbox", and every open issue with the label "shared
   result",
2. lets in what `shared.problem_with()` has nothing against. That only knows a fixed set of fields and what each may hold, because
   anyone on the internet can send something. The text never becomes part of a command, and only its letters and digits become part of
   a file name,
3. adds each result to the file for its drive and kind of disc in the folder `kinds` of the branch `database`, or saves it as
   `reports/<number of the issue>.json` if it came from a form. A file keeps the latest 250 results, and at most 60 of one person. Of
   older ones, `rank.counted()` only keeps how often each way was used and what came of it,
4. makes `burnish.json` and the tables in `README.md` anew from all of them, with `shared.combine()`,
5. deletes the comments, now that what they said is in the branch, and answers and closes the forms. If it doesn't let one in, it says
   why.

If something goes wrong halfway, the comments are still there for the next run, and nothing gets in twice.

Each result comes with a code, `by`, that `shared.mark()` makes from a secret on that Mac, the drive and the kind of disc. The workflow
mixes it with the number of the account before it keeps it, so nobody can send something in somebody else's name. If someone wants their
results deleted, Burnish sends that secret, and the workflow can tell which ones are theirs.

In front of that come three letters from `crowd.person()`, which only depend on the account, the drive and the kind of disc. All that has
to do with people goes by those. So an account is one person, however many Macs it has or whatever somebody makes of the program. There
are 4,096 of them, so tens of thousands of accounts have the same ones, and hardly ever two who have burned the same discs in the same
drive. Burnish can work out its own, and so it doesn't take someone for others.

An issue with the label "withdrawn" is taken out. Nothing in the branch is ever run.

### Which way is best

`rank.work_out()` decides that for each kind of disc:

1. The latest 12 discs of each person, and 120 of everyone, go into the same model as somebody's own discs.
2. `rank.simple()` says what a disc was mostly burned like, in three speeds at most, because Auto tries another one here and there.
3. Ways with the same switches and the same speeds one after the other become one, if they change them within an eighth of the disc, or
   if they should differ by less than 5%. The one that stands for all of them should leave the fewest errors, but doesn't change
   unusually early or late. A way that fewer than 2% of the discs had is left out.
4. What to expect of a way comes from the model. The discs that were burned that way can have come out better or worse than that, and
   this moves it. All discs of one person count as one there, and it takes about four people for half of the difference to count.
5. The order goes by the logarithm of those errors, plus one standard error, plus one and a half times the chance that a disc goes
   wrong, which is one in twenty as long as nobody knows.
6. All of that is done again without each person who sent more than a tenth of the discs. For every way, the worst of these places
   counts.
7. Of all ways within 3% of the first one, the one that was used most comes first.
8. For each way it takes everyone who burned a disc like that, or tried it in a test burn, and works out what error score all of a disc
   would have had for them, going by what's usual in each place. Then it counts how many of them got about the same as each other: at most
   twice the errors, where 50 and less is all the same. On made-up discs in drives that differ by about 30%, that was true for 93% of all
   pairs.

On made-up discs, the way that ends up first leaves 1 to 3% more errors on average than the best one there is.

### What's in it

`burnish.json` has `format`, `results`, `updated`, `inbox`, the number of the issue for new ones, and three lists:

| List | One for each | Holds |
|---|---|---|
| `kinds` | drive, kind of disc and maker's code | `options`, the ways to burn it, the best one first, with `best` and `verdict` for that one. `ways` are the single speeds, each with its `curve` from the middle to the edge, for Auto to start from. How many `tests`, `burns` and `people`, `who` they are if there are ten at most, and the `date` of the last one |
| `burns` | the same with a speed, switches or a recipe | How many `burns`, and `score` in the middle, `best` and `worst` |
| `drives` | drive | How many `checks`, what `works` as how many said yes and no, `counts` for whose way of counting errors it knows, `connections`, and `warm_up`. If drives like it were `asked` about themselves: who it was `made_by`, `buffer_kb`, what it `burns`, `features`, `pages` of settings with the bits that can change, its `switches`, `signs`, which says what each of them turned out to be and how many drives have shown that, and `not_known`, where the settings are that nobody can explain. `slower` has the maker's codes of the DVD-RWs that such drives were asked to burn [slower than they say](#slower-than-the-drive-says): the `slowest` speed on the list, the ones below it that more than half of the `drives` go along with as `works` |

Each of the `options` has `name`, `x`, `switches` and `recipe`, which is a list of places on the disc and speeds. Then come how often it
was `used`, by how many `people`, how many discs were `right` or `wrong`, the `score` in the middle, the range that it `usually` is in,
and how many percent `more` errors than with the first one to expect. `tried` is how many people have burned a disc like that or tried it
in a test burn, and `agree` how many of them got about the same. If there are ten at most, `each` has what every one of them got.

Burnish fetches it with `curl`, which comes with macOS, and keeps the copy with the results. It only does so while someone is signed in,
and signing out removes the copy. The file itself is as public as this one. `crowd.best_known()` looks at the results on this Mac first
and at the copy after that. It only takes what the drive offers for the disc.

After a burn or a test burn, `crowd.beside()` compares it with what others got, in the places that this disc has something in, and keeps
that with the result as `others`.

## Making a disc of files

`build.py` works out where everything goes before anything is written. After that, `Plan.source(sector, count)` gives you any part of the
disc. So a disc is burned straight from the files, and compared with them afterwards, without an image in between.

The disc has three directories for the same files: UDF 1.02, ISO 9660 and Joliet. DVD players and every system since the 1990s can read
UDF 1.02. Names keep all their characters there. In Joliet they have 64 at most, and in ISO 9660 at most 31 plain ones. Files over 4 GB
are written in several stretches, which not every old system understands.

In a DVD-Video folder, each `.IFO` file says how far away its `.VOB` files are, and players go by that, so `video.py` puts them there. On a
disc with two layers, it moves a title set by up to 15 sectors, so that a scene in the second half of the disc starts with a block of 16
sectors, and the second layer starts with that scene.

I compared what comes out with what `genisoimage`, 7-Zip, `xorriso` and macOS make of it.

## The simulated drive

`tests/fake_drive.c` stands in for IOKit and answers like a USB writer, made by Lite-On unless you tell it otherwise. It has the same
rules as Apple's plug-in about which interfaces exist. It can be scratched, slow, stuck, mounted, silent or empty. `make test` links it
with the real `macscsi.c`, so that covers everything from the command line to the report.

It can open, and then somebody puts in another disc. It's strict about writing. Anything that comes out of order gets turned away, and so
does anything it hasn't been told to expect in the way that kind of disc needs. What was written ends up in a file. To make sure that's
fair, the real `cdrecord` burns discs in it too, if you have it. That one believes the simulated drive is in another computer, and
`tests/rscsi.py` plays the program it expects to find there.

None of this proves that a real drive behaves in the same way. What's been tried on real ones is in
[drives.md](drives.md#whats-been-tried-for-real).

`tests/replies` holds what real drives answered, and the tests decode it. To add a drive, take the answers from the `commands` part of the
JSON file that Drive check saves. It leaves out the serial number and the contents of the disc.

## Events

With `--events`, a command prints one JSON object per line, for programs that want to show something while it runs. The Mac app is built on
this and doesn't analyse anything itself. Every object has an `event`:

| Event | When | Holds |
|---|---|---|
| `drives` | `list` | `drives`. `makes_strategies` is whether one makes write strategies of its own |
| `info` | `info` | `info`, the same as `info --json`, `panel`, the rows to show, `target`, what can be burned on the disc, `test_burn` and `warmth`, what those tests would be like with it, and `known` and `warm_up`, what earlier ones have shown. `from` in them is `own` or `others`. `ways` are those of others, the best one first, with what came of each in words as `said`, how many got the same as `agree` and in words as `backing`, and `same`, whether that was with the same firmware. `auto` is what [Auto](#auto) can do with it: `does` is `set up`, `burn` or `null`, with `minutes` and `steps` for the first, and for the second `warm_up` in minutes and `full`, how long the steps take for a full disc. `discs` are those of the same kind so far, and `lesson` is what the next one goes by. `tells_apart` is whether this disc will do for finding out which hidden switch is which, and `will_tell_apart` whether the next burn does that. `slower` is about asking for less than the drive lists: the `problem` with this disc, or how many `minutes` it takes, whether it `erases` the disc first, and whether that's `known` already |
| `settings` | `settings` | `about`: `drive`, `made_by`, `burns`, `buffer_kb`, `switches` with what each is, does and whether that's `sure`, `settings` that the drive keeps with their `choices`, `region`, `not_known`, `not_published`, and `so_far`, what Burnish has found out about it and what's still to do. With `--shared`, `region` and `settings` are missing |
| `region` | `region` | `region`: its number, how often it can still be changed as `left`, and whether it is `enforced` |
| `try` | the drive has set its laser with one of its hidden switches on | `n`, `count`, and `made`: the `switches` that were on, `laser_s`, how long that took, and the `speeds` that the drive offered |
| `signs` | all of them have been tried | `record` and `paths` of what that showed |
| `asking` | the drive is asked for a slower speed than it lists, with the laser on low | `x`, that speed |
| `asked` | it has gone through a burn like that | `made`: `asked_x`, `real_x`, and the `problem` if it broke off. If it left that speed on the way, `until` is the sector and `then_x` how fast it was after that. `text` says it in words |
| `slower` | all of those have been tried | `record`, with `slowest_x`, the slowest speed that the drive lists, the ones below it that it `works` with, and `verdict` |
| `sectors` | `sector` | `first`, `count`, `size` and `last`, the `lines` to show for the first one, and the `file` that it belongs to |
| `image` | `image` | `image`: its name, size, label and number of files, `items` with the size of each thing it is made of, and `note` if something about it is odd |
| `opening` | the drive is open | `drive` |
| `log` | something worth telling a person happens | `text` |
| `unsupported` | the drive does not report error counts, or cannot check a blank disc | `message`, `detail` |
| `supported` | `quality --probe-only` succeeded | `driver`, `reading` |
| `start` | a test begins | `record`, `columns`, and the names and limits of what is measured, or `mb_s_1x`. For a burn, `parts` as `[first sector, x]` |
| `plan` | Auto starts | `steps`, each with a `key` and about how many `minutes` it takes, and `text`, what is special about it. While it gets to know a drive, `speeds` are the ones that it compares, and if there turn out to be more, it sends another plan. For a burn also its `number` among the discs of its kind, the scores of those `before` it, and `last`, those of the last one as `[place, score]` |
| `step` | Auto goes on with the next of them | `key`: `cold`, `warm`, `trials`, `slower`, `erase`, `test`, `count` or `clear` while it gets to know a drive, and `switches` before a burn |
| `tried` | it has burned something with the drive cold or warm | `key` and `score` |
| `stage` | a test moves on to its next part | `stage`: `transfer` and `seek` in a benchmark, `jitter` and `files` after a scan, `switches`, `slower`, `warm`, `erase`, `prepare`, `write`, `count` and `close` in a burn or test burn, `strategy` while a drive makes one, or what `check` tries next. A warm-up test also has `rest`, and says which burn it is with `n`, `count` and `after` |
| `check` | `check` has tried something | `row`: its name, whether it works (`null` if it was not tried), and details |
| `progress` | about ten times a second | `share` from 0 to 1, and what changed since the last one |
| `spin`, `burst`, `write_speed` | one result | `result` |
| `stripe` | a test burn begins with the next stripe | `n`, `count` and `way`, which is a number in `ways` of the record |
| `counted` | it has counted the errors in one | `stripe`: where it is, how it was burned and what was found |
| `checked` | a burn has checked itself | `check`: the stretch, its speed and what was found, and `share`. Auto adds `next_x`, the speed that comes now, and whether it is only a try, as `new` and `next_new` |
| `trial` | it burns the start of the disc once more, to see what the switches do | `n`, `count`, which can still grow, the `switches` that are on, the same in words as `text`, and `about`, what the hidden ones probably are |
| `burned` | the errors of one burn are counted, of those or of a warm-up test | `n`, and `result`: the `switches` that were on or what came before it, and the score in each place. `n` is `null` for one that was there already |
| `trials` | all of those are done | `effects`, what each switch does in words, with the `ratio` of the errors and whether that's `sure`, those to have `on` from now on, and `text` |
| `learned` | `learned` | `kinds`: the best way for each kind of disc, and why |
| `strategies` | `strategies` | `mode`, `modes` with what each means, `on_request`, whether the drive makes one when it is asked, `strategies`, and those that are `new` |
| `share` | `share` | `url` of the form, and `text`, what is in it |
| `shared` | `share --send` | `result`, the file that was sent |
| `code` | `sign-in` waits for someone to type it in | `code`, the `page` on GitHub for that, and for how many `seconds` it's good |
| `signed_in` | `sign-in` has worked | `account`, its name |
| `sharing` | `sharing`, `sign-in`, `sign-out` | `on`, whether results are shared, or `null` if nobody has decided, `account`, who is signed in, how many were `sent` just now, and the `problem` if the rest has to wait |
| `database` | `database` | `database`, the same as burnish.json, `page` on GitHub, and whether it was `fetched` just now |
| `erased`, `closed` | `erase` or `close` has finished | `target`, as in `info` |
| `ejected` | `eject` has finished | |
| `built` | `build` has finished | `image`: its name, size and checksum, and `path` |
| `versus` | a scan is over, or a saved one is opened, and there is another one of that kind of disc | `file`, the scan itself, `others`, those to pick from with `day`, `grade`, `score`, `how` and `read_x`, `with`, the one it's next to, `title`, `rows` in words with their `ratios`, `note` if they were read in different ways, `limit` if both get worse at the same place, and that place as `until`. `first` and `second` are the lines of the other one, as `[column, value]` |
| `done` | the end | `record`, and `paths` of the saved files, and of the `image` after `copy` |
| `next` | after `done`, if a burn goes on | `test`: `verify`, `quality`, or `burn` for another copy. Its events follow |
| `verdict` | the new disc has been scanned, and Auto burned it or others have burned one like it | `record` of the burn, with `score`, `auto.verdict`, which has a `title` and a `reason`, or `short` for where the score can be seen anyway, and `auto.lesson`. `others` has a `title` and a `text` about how it came out next to theirs, and whether it `holds` |
| `set_up` | Auto has got to know a drive | `record` of the test burn, and `cold_start`, what that cost, or `null` |
| `discs` | `discs` | `discs`: every disc that was burned and scanned or only scanned, oldest first, with its `score` and a `curve` of `[place, score]` |
| `insert` | it needs another disc | `message`, and for another copy `copy` and `copies`. It goes on by itself once there is one |
| `error` | it could not go on | `message` |

In `progress`, `first`, `second`, `speed`, `jitter`, `beta`, `rate`, `state`, `buffer`, `tracking` and `focus` are lists of
`[column, value]`. A chart has `columns` columns from the start of the disc to the end. `lost` is the columns with a place that couldn't be
read. `rings` is a list of `[ring, class]` for the disc map, from the hub outwards. `curve` is a list of `[part, error score]`, for 48 equal
parts of what's scanned. `spread` comes last, and is the histogram of jitter as `bars` in those columns, with `ticks` to label them.

SIGINT and SIGTERM both stop a test. It saves what it has and sends `done`. They're ignored while a burned disc is being closed, because
stopping then would only ruin it.
