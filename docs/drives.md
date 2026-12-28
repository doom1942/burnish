# Which drives work

Almost everything in Burnish uses standard commands that any CD, DVD or Blu-ray writer understands. Error
counts are the big exception. There's no standard way to ask for them, so every maker came up with its own,
and lots of drives can't do it at all.

The quickest way to find out about yours: put in a disc, go to **Your drive > Check** in the advanced view and
press Start. It takes a minute or two and only reads.

## Error counts

These should work:

| Made by | Models | Discs |
|---|---|---|
| Lite-On, also under other names, and many others with MediaTek chips | Most | CD, DVD, Blu-ray |
| LG (`HL-DT-ST`) | Some, such as the BU40N. Newer firmware may refuse | CD, DVD, Blu-ray |
| Plextor | Premium, PX-708A2, PX-712A, PX-714A, PX-716A | CD, DVD |
| BenQ | DW1620, DW1625, DW1640, DW1650, DW1655 | CD, DVD |
| NEC and Optiarc | ND-3520 to ND-4650, AD-717x, AD-7260 | CD, DVD |
| ASUS | DRW-1612, DRW-1814, DRW-2014 | CD, DVD |
| Pioneer | DVR-106 and later | CD |

If Nero DiscSpeed, KProbe or Opti Drive Control could scan with your drive, there's a good chance that Burnish
can too. USB isn't a problem in itself.

These won't:

- **Plextor PX-755 and PX-760.** They want a password first. Burnish can still ask them about their
  [write strategies](tuning.md#write-strategies-of-a-plextor).
- **DVDs in a Pioneer.** You do get an answer, but in units that nobody has explained, so there's no way to
  grade a disc by it.

I learned most of the commands from [QPxTool](https://github.com/speed47/qpxtool). It supports both of those,
and has Mac builds that its maintainer marks as untested.

## What else a drive can do

| | Drives |
|---|---|
| **Hidden burn switches**, such as [HyperTuning](tuning.md#hypertuning-and-friends) | Made by Lite-On. Mine has them, and others of the same age may. **Your drive** shows what yours has |
| **Settings that the drive keeps** | [Plextor and Pioneer](tuning.md#plextor-and-pioneer) |
| **Write strategies of its own** | Plextor PX-716, PX-755 and PX-760. The last two also [make one when you ask](tuning.md#write-strategies-of-a-plextor) |
| **Jitter** | Plextor Premium, PX-708A2, PX-712A, PX-714A and PX-716A, for CDs and DVDs |
| **How good a blank disc is** | The same Plextors, the BenQs above for DVDs, and maybe a Lite-On. Burnish asks, and says so if yours can't |
| **Book type** | Most DVD writers from Lite-On, LG, Plextor, BenQ and Ricoh from about 2004 to 2010, and drives that have one of those inside. Newer ones often turn every DVD+R into a DVD-ROM by themselves |

Lite-On drives can measure jitter as well, but nobody seems to have published how to ask them. If you'd like
to help crack that, [here's what's known](ARCHITECTURE.md#jitter).

## Discs it can burn

| Disc | |
|---|---|
| CD-R, DVD-R, DVD+R | Blank ones |
| CD-RW, DVD-RW | Blank or not. What's on them gets erased first |
| DVD+RW | Blank or not. What's on them gets written over |
| DVD+R DL, DVD-R DL | Blank ones, if what you burn needs both layers |
| Blu-ray, DVD-RAM | Not yet. For Blu-ray, `burnish burn --with growisofs` hands the job to another program |

## What's been tried for real

Not much yet, and I'd rather say so than have you find out. Apart from my own drive, everything has only run
on a simulated one that answers the way drives are supposed to. **R** means it has worked on a real drive, and
**S** means only on the simulated one.

| | CD | DVD | Blu-ray |
|---|---|---|---|
| Disc details | S | R | S |
| Read speed and surface | S | R | S |
| Seek, burst, spindle | S | S | S |
| Error counts | S | R | S |
| Jitter | S | S | |
| Blank discs | S | S | |
| Copy and compare | S | S | S |
| Erase and burn | S | R | |
| Test burns | | R | |
| Recipes, and burns that check themselves | | S | |
| Warming up | S | R | |
| Hidden switches | | R | |
| Slower than the drive says | | R | |
| Settings of a drive, DVD region | | S | |

### ASUS SDRW-08D2S-U

This is the one I have. It's a slim USB drive made by Lite-On (`1c6b:a223`, firmware BA01).

- Disc quality has scanned a whole DVD+R on it, and the tests check Burnish against [what it
  answers](../tests/replies).
- Auto has got to know it with a DVD-RW, from start to finish. The error score was 408 with the drive cold, and 307
  once it was warm. 3x and 4x were too close to call, with 450 and 396. This drive doesn't get on with those discs:
  after about 3 GB, the errors climb to ten times what a player should have to put up with, at any speed.
- The same DVD-RW three times with Burn by hand, filled to the edge, and always read at 4x. The first burn was at 4x with
  switch A on, and scored 649. The second had SmartBurn off and switch B on in place of that, and scored 573. The third
  had the same settings as the second, but at 3x and after a full erase, and scored 477. All three go bad at about
  3.5 GB, so that's the disc. It's one burn each way, so some of it is luck.
- [The switch test](tuning.md#do-they-help) with that kind of disc: none of the four made a clear difference. But burns
  at 4x can differ a lot from each other after 270 MB, where this drive goes from 3x to 4x. So some of the difference
  between cold and warm above may have been luck, too. At 3x it keeps to that speed from start to finish.
- It says it burns those DVD-RWs at 4x and 3x, and it means it. [Asked for 2x and for 1x](tuning.md#slower-than-it-says),
  it went at 3x both times.
- Burnish hasn't burned a DVD+R on it yet. A script of mine that came before PitBurn has, with the same commands,
  and it came out as a DVD-ROM. The script also did a test burn on a DVD-RW, counted errors on a disc that wasn't
  finished yet, and flipped the burn switches.
- It doesn't take Lite-On's command for the book type.
- [Read speed and surface](../examples/sample-transfer-report.html) worked with version 0.1.0.

Watch out if you're looking for one: ASUS sold the same model with an LG inside. The USB number tells them
apart. `1c6b` is Lite-On, and `152e` is LG.

**Got another drive?** Run the check and pick **Help > Report This Drive**. It goes into
[the database](database.md) for everyone else who has one.

## What's missing

**Errors that couldn't be corrected**: PO failures on DVDs, and CU errors on CDs. Only Plextor and BenQ drives
report those, and Lite-On drives that use the older command for CDs. Burnish marks those places as unreadable.
On any other drive, it marks what couldn't be read at all.
