# Drives

Every test except Disc quality uses standard commands that any CD, DVD or Blu-ray
writer understands. Error counts are different. There is no standard command for them,
so each maker added its own, and many drives have none.

To find out what works with yours, put in a disc, open **Drive check** and press Start.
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

- **Plextor PX-755 and PX-760.** They only answer after a password.
- **DVDs in Pioneer drives.** They answer, but in units that nobody has published, so
  PitGlyph cannot grade a disc by them.

[QPxTool](https://github.com/speed47/qpxtool), where PitGlyph learned most of the
commands, supports both, and has Mac builds that its maintainer marks as untested.

## Jitter

Disc quality measures jitter and beta after the error counts, if the drive can.

| Made by | Models | Firmware | Discs |
|---|---|---|---|
| Plextor | Premium, PX-708A2, PX-712A, PX-714A, PX-716A | Any | CD, DVD |

The percentages use QPxTool's scale and have not been checked on a real drive.

Lite-On drives can measure jitter too, but nobody seems to have published how to ask them.
[How it works](ARCHITECTURE.md#jitter) says what is known, and how you can help.

## What has been tried

| Drive | Firmware | Connection | What works |
|---|---|---|---|
| ASUS SDRW-08D2S-U, made by Lite-On | BA01 | USB `1c6b:a223` | It answers the commands for disc details and error counts on a DVD+R, and PitGlyph is [tested against its answers](../tests/replies). A whole scan has not been run yet. [Read speed and surface](../examples/sample-transfer-report.html) by `/dev/rdisk`, erase and burn worked with version 0.1.0 |

ASUS sold the SDRW-08D2S-U with an LG inside too. The USB number shows which one you have:
`1c6b` is Lite-On and `152e` is LG.

**Is yours missing?** Run Drive check, then choose **Help > Report This Drive**.

### Each kind of disc

**R** has worked on a real drive, **S** only on the simulated one.

| | CD | DVD | Blu-ray |
|---|---|---|---|
| Disc details | S | S | S |
| Read speed and surface | S | R | S |
| Seek, burst, spindle | S | S | S |
| Error counts | S | S | S |
| Jitter | S | S | |
| Erase | S | R | |
| Burn | R | R | |

## What is missing

**Errors that could not be corrected**: PO failures on DVDs and CU errors on CDs. Only
Plextor and BenQ drives report them, and Lite-On drives that use its older command for
CDs. PitGlyph marks those places as unreadable. On other drives it marks the places that
could not be read at all.
