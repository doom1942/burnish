# Drives

Every test except Disc quality uses standard commands that any CD, DVD or Blu-ray
writer understands. Error counts are different. There is no standard command for
them, so each chip maker added its own, and many drives have none.

PitGlyph knows the command used by **Lite-On** and by many other drives built on
**MediaTek** chips. To find out whether your drive answers it, press Start on the Disc
quality screen. It takes a few seconds.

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

## Which drives are worth trying

- Drives made by Lite-On, also under other names. Many slim USB drives are.
- Drives that Nero DiscSpeed, KProbe or Opti Drive Control could scan with their
  "Lite-On" or "MediaTek" setting.

USB is not a problem in itself.

[QPxTool](https://github.com/speed47/qpxtool) covers more chips, such as those from
BenQ, NEC, Pioneer and Plextor. It has Mac builds, which its maintainer marks as
untested.

## What no drive can tell PitGlyph yet

- **Jitter.** Lite-On drives can measure it, but nobody seems to have published the
  command. [#11](https://github.com/doom1942/pitglyph/issues/11) explains how it could
  be found.
- **PO failures** on DVDs and **CU errors** on CDs. The Lite-On command does not
  report them. PitGlyph marks places that could not be read at all instead.
