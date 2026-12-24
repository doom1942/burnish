# Drives

Every test except Disc quality uses standard commands that any CD, DVD or Blu-ray
writer understands. So does everything in PitBurn except the book type. Error counts are
different. There is no standard command for them, so each maker added its own, and many
drives have none.

To find out what works with yours, put in a disc, choose **Test the drive** in the advanced view and
press Start.
It takes one to two minutes and only reads.

## Drives that should report error counts

| Made by | Models | Discs |
|---|---|---|
| Lite-On, also under other names, and many others with MediaTek chips | Most | CD, DVD, Blu-ray |
| LG (`HL-DT-ST`) | Some, such as the BU40N. Newer firmware may refuse | CD, DVD, Blu-ray |
| Plextor | Premium, PX-708A2, PX-712A, PX-714A, PX-716A | CD, DVD |
| BenQ | DW1620, DW1625, DW1640, DW1650, DW1655 | CD, DVD |
| NEC and Optiarc | ND-3520 to ND-4650, AD-717x, AD-7260 | CD, DVD |
| ASUS | DRW-1612, DRW-1814, DRW-2014 | CD, DVD |
| Pioneer | DVR-106 and later | CD |

Drives that Nero DiscSpeed, KProbe or Opti Drive Control could scan are worth trying
too. USB is not a problem in itself.

These will not work:

- **Plextor PX-755 and PX-760.** They only answer after a password. Burnish does know how to ask
  them for their [write strategies](tuning.md#write-strategies-of-a-plextor).
- **DVDs in Pioneer drives.** They answer, but in units that nobody has published, so
  Burnish cannot grade a disc by them.

[QPxTool](https://github.com/speed47/qpxtool), where Burnish learned most of the
commands, supports both, and has Mac builds that its maintainer marks as untested.

## Jitter

Disc quality measures jitter and beta after the error counts, if the drive can.

| Made by | Models | Firmware | Discs |
|---|---|---|---|
| Plextor | Premium, PX-708A2, PX-712A, PX-714A, PX-716A | Any | CD, DVD |

The percentages use QPxTool's scale and have not been checked on a real drive.

Lite-On drives can measure jitter too, but nobody seems to have published how to ask them.
[How it works](ARCHITECTURE.md#jitter) says what is known, and how you can help.

## Blank discs

Disc quality checks a blank disc if the drive can say how well its laser stays on it.

| Made by | Models | Discs |
|---|---|---|
| Lite-On, and others with MediaTek chips | Not known. Burnish asks, and says so if yours cannot | CD, DVD |
| Plextor | Premium, PX-708A2, PX-712A, PX-714A, PX-716A | CD, DVD |
| BenQ | DW1620, DW1625, DW1640, DW1650, DW1655 | DVD |

These commands have not been tried on a real drive yet.

## Discs that can be burned

| Disc | |
|---|---|
| CD-R, DVD-R, DVD+R | Blank ones |
| CD-RW, DVD-RW | Blank or not. What is on them is erased first |
| DVD+RW | Blank or not. What is on them is written over |
| DVD+R DL, DVD-R DL | Blank ones, with an image that needs both layers |
| Blu-ray, DVD-RAM | Not yet. For Blu-ray discs, `burnish burn --with growisofs` lets another program do it |

## Drives that can be told the book type

| Made by | |
|---|---|
| Lite-On, LG, Plextor, BenQ, Ricoh | Most of their DVD writers from about 2004 to 2010 |
| Others | Drives with one of those inside, under another name |

Newer drives often make every DVD+R a DVD-ROM without being told, and refuse the command.
None of these commands has been tried on a real drive with Burnish yet, except that the
ASUS below refuses the one for Lite-On.

## Drives with burn switches

[Tuning](tuning.md#the-drives-own-switches) says what they do.

| Made by | Models |
|---|---|
| Lite-On | The ASUS SDRW-08D2S-U below has them. Others of the same age may. Disc info lists them under Drive |

## Drives that make write strategies

| Made by | Models | Makes one when you ask |
|---|---|---|
| Plextor | PX-716 | No, only by itself |
| Plextor | PX-755, PX-760 | Yes |

None of this has been tried on a real drive with Burnish yet.

## What has been tried

| Drive | Firmware | Connection | What works |
|---|---|---|---|
| ASUS SDRW-08D2S-U, made by Lite-On | BA01 | USB `1c6b:a223` | Disc quality has scanned a whole DVD+R, and Burnish is [tested against what it answers](../tests/replies). The commands that PitBurn sends have erased and burned a DVD-RW and burned a DVD+R on it, sent by another program, and the DVD+R became a DVD-ROM. The same program has made a test burn of a DVD-RW on it, counted errors on a disc that was not finished, and flipped its burn switches. PitBurn and PitForge themselves, recipes, warming up, burns that check themselves, quick scans and the check of a blank disc have not been tried on it yet. [Read speed and surface](../examples/sample-transfer-report.html) worked by `/dev/rdisk` with version 0.1.0 |

ASUS sold the SDRW-08D2S-U with an LG inside too. The USB number shows which one you have:
`1c6b` is Lite-On and `152e` is LG.

**Is yours missing?** Run Drive check, then choose **Help > Report This Drive**. It goes into
[the disc database](database.md), which has the drives that others have reported.

### Each kind of disc

**R** has worked on a real drive, **S** only on the simulated one.

| | CD | DVD | Blu-ray |
|---|---|---|---|
| Disc details | S | R | S |
| Read speed and surface | S | R | S |
| Seek, burst, spindle | S | S | S |
| Error counts | S | R | S |
| Jitter | S | S | |
| Blank discs | S | S | |
| Copy and compare | S | S | S |
| Erase | S | S | |
| Burn | S | S | |
| Test burns, recipes, and burns that check themselves | | S | |
| Warming up | S | S | |

## What is missing

**Errors that could not be corrected**: PO failures on DVDs and CU errors on CDs. Only
Plextor and BenQ drives report them, and Lite-On drives that use its older command for
CDs. Burnish marks those places as unreadable. On other drives it marks the places that
could not be read at all.
