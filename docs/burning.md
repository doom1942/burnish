# Burning

## Drop it on the disc

1. **The first time, put in a DVD-RW or DVD+RW** if you have one, and press **Start**. Burnish
   burns it in a few ways, counts the errors, and sees how your drive does it best. That takes
   about 50 minutes. You only do it once, and the disc is empty again afterwards.
2. **Put in a blank disc**, and drop a film, a disc image, files or folders on the window.
3. Press **Burn**, and walk away.

Burnish warms the drive up if that helps it, burns the disc, compares every byte with what it
should be, and counts the errors. Then it says how good the disc is, and what it learned from
it. The next disc of the same kind goes by that, whatever you burn on it. [Tuning](tuning.md#auto)
says how that works, and what to expect.

Would you rather see it all happen? Switch to **Advanced** at the top of the window. It shows the same
burn with live graphs of the speed, the errors and the drive's buffer, and why Burnish burns it this
way.

You do not need the DVD-RW. Then the first disc has to teach it everything, and is still a
proper disc with your files on it.

If there is something on a rewritable disc, Burnish asks before it replaces that. **All discs**
has every disc that you have burned, each at the height of its errors. Click on one to look at
it.

### A disc that is already burned

Put it in, and press **Count the errors**. After a few minutes, Burnish says whether the disc is
fine or should be copied soon. It can compare the disc with an image, copy it to an image on
your Mac, or copy it to a new disc.

## What you can burn

**Disc images**: `.iso`, `.cdr` and `.img` files, `.bin` with or without its `.cue`, `.dvd`
files, and `.dmg` files that are not compressed. To turn a compressed one into a plain one,
run this in Terminal: `hdiutil convert disc.dmg -format UDTO -o disc`.

**Files and folders**: drop them on the window. They go straight onto the disc, so they need no
extra room on your Mac.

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
   company than the one on the box. If a kind of disc stays over 100 whatever Burnish tries, buy
   another kind.
2. **Stay with one kind of disc.** What Burnish learns belongs to one kind in one drive.
3. **Look at the errors, not at the speed.** The slowest speed is often not the best one.

## Burn by hand

**Burn by hand** in the advanced view lets you choose everything yourself. If others have burned the
same kind of disc in the same drive, it lists [what has worked for them](database.md) first, with how
often it was used and how good those discs are. Click on one of them to burn like that.

![Burn by hand: the files and folders that go on the disc and how much room they take. Next to them is a list of ways that have worked for others, and every setting](images/burn-by-hand.png)

| Setting | |
|---|---|
| Speed | The fastest it may go. Burnish offers what the drive says it can do with this disc, and what is known to be best. On a DVD+R or DVD+RW, you can also write [a recipe](tuning.md#recipes) with a speed for each part |
| Copies | One disc after the other. The drive opens after each, and the next one starts by itself once a blank disc is in. A disc with something on it is never touched |
| Warm the drive up first | Keeps the drive busy for ten minutes before it burns, without writing anything. [Some drives burn better that way](tuning.md#warming-up) |
| Check itself on the way | Counts errors every 400 MB, and goes on slower if there are too many. For DVD+R and DVD+RW. [More about it](tuning.md#burns-that-check-themselves) |
| Afterwards | Counts the errors on the new disc. A quick scan looks at 360 places, a full one at everything. A drive that cannot count errors compares instead |
| Compare every byte | Reads the disc and compares it with what was burned |
| Eject when it is done | Opens the drive when everything is over |

### More settings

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

**Copy to an image** makes one of a CD, DVD or Blu-ray disc with data on it. Places that fail are
read again slowly, up to three times. If something still cannot be read, the image has zeros
there, and Burnish says which files that is in. Each copy comes with a SHA-256 checksum, so
that you can tell whether someone else has the same image.

**Copy to a new disc** does the same first, then opens the drive and asks for a blank disc. The
image takes up to 4.7 GB on your Mac until the new disc is burned, or 8.5 GB for one with two
layers.

Burnish leaves copy-protected discs alone. It cannot copy music CDs, or discs that were
written in several goes, yet.
