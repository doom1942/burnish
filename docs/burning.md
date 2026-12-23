# Burning

## What you can burn

**Disc images**: `.iso`, `.cdr` and `.img` files, `.bin` with or without its `.cue`, `.dvd`
files, and `.dmg` files that are not compressed. To turn a compressed one into a plain one,
run this in Terminal: `hdiutil convert disc.dmg -format UDTO -o disc`.

**Files and folders**: drop them on the Burn screen. They go straight onto the disc, so they
need no extra room on your Mac.

- One folder on its own becomes the disc. Several things go next to each other.
- Every Mac, Windows PC and Linux computer can read the disc, with long names and names in
  any script. It uses UDF, with ISO 9660 and Joliet for older systems.
- `.DS_Store` and other files that only matter to Finder or Windows are left out.
- Files that are only in iCloud have to be downloaded first. Burnish says which ones.

**A DVD that players can play**: choose the folder that has the `VIDEO_TS` folder in it. Its
files then go exactly where a player looks for them. On a disc with two layers, the second one
starts with a new scene, so that players do not stumble. Burnish does not turn ordinary
videos into a DVD. A DVD authoring program does that.

Burnish cannot burn music CDs, or CDs with more than one track, yet.

## Getting a good disc

1. **Good blanks matter most.** Disc info shows who really made a disc, which can be another
   company than the one on the box.
2. **Find out the best speed.** The slowest one is often not it. A [test burn](tuning.md#test-burns)
   compares them all on one disc, and Burn uses what it finds. Until then, it goes by what
   [others have found](database.md) with the same drive and the same kind of disc.
3. **Look at the scan.** Burnish does a quick one after each burn unless you turn it off.
   Two to four scans fit on one graph in Results.
4. **Compare every byte.** This is on unless you turn it off. It takes about as long as
   reading the whole disc at full speed.

## The settings

| Setting | |
|---|---|
| Speed | The fastest it may go. Burnish offers what the drive says it can do with this disc, and what [test burns](tuning.md) found best. On a DVD+R or DVD+RW, you can also write [a recipe](tuning.md#recipes) with a speed for each part |
| Copies | One disc after the other. The drive opens after each, and the next one starts by itself once a blank disc is in. A disc with something on it is never touched |
| Warm the drive up first | Keeps the drive busy for ten minutes before it burns, without writing anything. [Some drives burn better that way](tuning.md#warming-up) |
| Check itself on the way | Counts errors every 400 MB, and goes on slower if there are too many. For DVD+R and DVD+RW. [More about it](tuning.md#burns-that-check-themselves) |
| Afterwards | Counts the errors on the new disc. A quick scan looks at 360 places, a full one at everything. A drive that cannot count errors compares instead |
| Compare every byte | Reads the disc and compares it with what was burned |
| Eject when it is done | Opens the drive when everything is over |

### Advanced

| Setting | |
|---|---|
| Set the laser first | The drive tries out its laser on a spare part of this very disc before it starts. Leave it on, unless you want to see what difference it makes |
| Underrun protection | If the Mac is too slow for a moment, the drive pauses and goes on where it was. Without it, the disc is lost |
| Test run | Goes through everything with the laser on low, so nothing is written. It needs a blank CD-R, CD-RW, DVD-R or DVD-RW. DVD+R and DVD+RW have no such mode |
| Book type | What a DVD+R calls itself. Some old players only take a disc that says it is a DVD-ROM |
| Layer 1 | For two layers: how many sectors go on the first one. With 0, Burnish chooses. A film goes on with a new scene, and anything else is split in half |
| SmartBurn off, Switch A, B and C | [The drive's own switches](tuning.md#the-drives-own-switches). They only show up if it has them |

**About the book type.** Every maker has its own command for it. Burnish knows those of
Lite-On, LG, Plextor, BenQ and Ricoh, and first makes sure which kind of drive it is. Many
newer drives take none of these and make every DVD+R a DVD-ROM by themselves. The result
always says what the disc has become. Some drives remember the setting, also for other
programs. DVD-R discs cannot call themselves anything else.

A disc is always finished, so nothing can be added to it later.

## Copying a disc

**Copy** makes an image of a CD, DVD or Blu-ray disc with data on it. Places that fail are
read again slowly, up to three times. If something still cannot be read, the image has zeros
there, and Burnish says which files that is in. Each copy comes with a SHA-256 checksum, so
that you can tell whether someone else has the same image.

Burnish leaves copy-protected discs alone. It cannot copy music CDs, or discs that were
written in several goes, yet.
