# Drives

Every test except Disc quality uses standard commands that any CD, DVD or Blu-ray
writer understands. Error counts are different. There is no standard command for them,
so each maker added its own, and many drives have none.

To find out whether your drive reports them, press Start on the Disc quality screen. It
takes a few seconds.

## Drives that should report error counts

| Made by | Models | Discs |
|---|---|---|
| Lite-On, also under other names, and many others with MediaTek chips | Most | CD, DVD, Blu-ray |
| LG (`HL-DT-ST`) | Some, such as the BU40N. Newer firmware may refuse | CD, DVD, Blu-ray |
| Plextor | Premium, PX-708A2, PX-712A, PX-714A, PX-716A | CD, DVD |
| BenQ | DW1620, DW1625, DW1640, DW1650, DW1655 | CD, DVD |
| NEC and Optiarc | ND-3520 to ND-4650, AD-717x, AD-7260 | CD, DVD |
| ASUS | DRW-1612, DRW-1814, DRW-2014 | CD, DVD |

Drives that Nero DiscSpeed, KProbe or Opti Drive Control could scan are worth trying
too. USB is not a problem in itself.

These will not work:

- **Plextor PX-755 and PX-760.** They only answer after a password.
- **Pioneer.** They answer, but what their numbers count is not clear enough to grade a
  disc by.

[QPxTool](https://github.com/speed47/qpxtool), where PitGlyph learned the commands,
supports both, and has Mac builds that its maintainer marks as untested.

## What has been tried

**No drive has been confirmed yet.** Be the first: run Disc info and Disc quality,
then choose **Help > Report This Drive**.

| Drive | Firmware | Connection | Error counts | Other tests | PitGlyph |
|---|---|---|---|---|---|
| ASUS SDRW-08D2S-U | not recorded | USB | not tried | [Read speed and surface](../examples/sample-transfer-report.html) by `/dev/rdisk`, erase and burn work | 0.1.0 |

### Each kind of disc

**R** has worked on a real drive, **S** only on the simulated one.

| | CD | DVD | Blu-ray |
|---|---|---|---|
| Disc details | S | S | S |
| Read speed and surface | S | R | S |
| Seek, burst, spindle | S | S | S |
| Error counts | S | S | S |
| Erase | S | R | |
| Burn | R | R | |

## What is missing

- **Jitter.** Plextor and Lite-On drives can measure it. PitGlyph does not ask for it
  yet, and nobody seems to have published the command for Lite-On.
  [#11](https://github.com/doom1942/pitglyph/issues/11) has the details.
- **Errors that could not be corrected**: PO failures on DVDs and CU errors on CDs. Only
  Plextor and BenQ drives report them. PitGlyph marks those places as unreadable. On
  other drives it marks the places that could not be read at all.
