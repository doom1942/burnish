# Burning

## The easy way

1. **Got a DVD-RW or DVD+RW? Put that in first** and press **Start**. Burnish uses it to
   [get to know your drive](tuning.md#getting-to-know-a-drive). It takes an hour or an hour and a half, you only do it
   once, and the disc is empty again when it's done.
2. **Put in a blank disc** and drop something on the window: a film, a disc image, files, folders.
3. Press **Burn** and go and do something else.

Burnish warms the drive up if that helps, burns the disc, compares every byte and counts the errors. Then
it tells you how good the disc is and what it learned from it. The next disc of the same kind goes by that,
whatever you put on it. [Tuning](tuning.md#auto) explains how.

No rewritable disc? Skip the first step. Your first disc then has to teach it everything, and it's still a
proper disc with your files on it.

If there's something on a rewritable disc, you're asked before it goes. **All discs**, at the top of the
window, has every disc you've burned, each at the height of its errors. Click one to have a look at it.

### Discs you've already got

Put one in and press **Count the errors**. A few minutes later you know whether it's fine or whether you
should copy it soon. From there you can compare it with an image, copy it to your Mac, or copy it straight
to a new disc.

Now and then a program burns a disc and never closes it, and then other players won't read it. Burnish
spots that and offers to **close it** for you.

## What you can burn

**Disc images.** `.iso`, `.cdr`, `.img`, `.bin` with or without its `.cue`, `.dvd`, and `.dmg` files that
aren't compressed. If yours is, `hdiutil convert disc.dmg -format UDTO -o disc` in Terminal turns it into
one that will do.

**Files and folders.** Drop them on the window. They go straight onto the disc, so you don't need any spare
room on your Mac for them.

- One folder on its own becomes the disc. Several things end up side by side.
- Macs, PCs and Linux can all read it, long names and all scripts included.
- `.DS_Store` and the other clutter that Finder and Windows leave behind stays off the disc.
- Files that only exist in iCloud have to be downloaded first. Burnish tells you which.

**A DVD for the telly.** Pick the folder that has `VIDEO_TS` in it, and Burnish puts everything where a
player expects it. On a two-layer disc it starts the second layer at a new scene, so the player doesn't
stumble in the middle of one. It can't turn ordinary videos into a DVD, though. You need an authoring
program for that.

Music CDs, and CDs with more than one track, aren't in yet. Nor is Blu-ray.

## How to get a good disc

1. **Buy decent blanks.** Nothing else makes as much difference. **Disc info** shows who really made a
   disc, and that's often not the name on the box. If a kind of disc stays over 100 whatever Burnish
   tries, buy something else.
2. **Stick with one kind.** What Burnish learns is about one kind of disc in one drive.
3. **Go by the errors and not the speed.** Burning as slowly as you can is old advice, and it isn't always
   right. When CDRinfo [tried it](https://cdrinfo.com/d7/content/dvd-burning-speed-vs-quality?page=9), most of
   the best burns came out at 4x or 8x.

## Doing it by hand

**Burn by hand** in the advanced view lets you set everything. If you've signed in and other people have burned the
same kind of disc in the same drive, [what worked for them](database.md) is at the top, with how often it was
used, how the discs came out and how many people got the same. Click one to burn like that. After the scan, Burnish
says how yours came out next to theirs.

![Burn by hand: the files and folders that go on the disc and how much room they take. Next to them is a list of ways that have worked for others, and every setting](images/burn-by-hand.png)

| Setting | |
|---|---|
| Speed | The fastest it may go. You get the speeds your drive offers for this disc, plus the best one that's known. For a DVD+R or DVD+RW you can also write [a recipe](tuning.md#recipes) with a speed for each part |
| Copies | The drive opens after each disc and carries on once there's a blank one in it. It won't touch a disc with something on it |
| Warm the drive up first | Ten minutes of exercise before the burn, with nothing written. [Some drives do better with it](tuning.md#warming-up) |
| Check itself on the way | Stops every 400 MB, counts the errors, and slows down if there are too many. DVD+R and DVD+RW only. [More on that](tuning.md#burns-that-check-themselves) |
| Afterwards | Counts the errors on the new disc, in 360 places or everywhere. If your drive can't count errors, it compares instead |
| Compare every byte | Reads the disc back and checks it against what was burned |
| Eject when it is done | Does what it says |

### More settings

| Setting | |
|---|---|
| Set the laser first | The drive tries its laser on a spare bit of this very disc before it starts. Leave it on, unless you're curious what happens without it |
| Underrun protection | If your Mac can't keep up for a moment, the drive waits and picks up where it was. Turn this off and the disc is ruined instead |
| Test run | Goes through the whole burn with the laser on low, so nothing is written. Needs a blank CD-R, CD-RW, DVD-R or DVD-RW. DVD+R and DVD+RW can't do it |
| Book type | What a DVD+R says it is. Some old players only play discs that claim to be a DVD-ROM |
| Layer 1 | How many sectors go on the first of two layers. Leave it at 0 and Burnish works it out |
| Of this drive | HyperTuning, SmartBurn and the like, [if your drive has them](tuning.md#hypertuning-and-friends) |

**More about the book type.** Every maker has its own command for it. Burnish knows the ones from Lite-On,
LG, Plextor, BenQ and Ricoh, and checks what it's talking to before it sends any of them. Lots of newer
drives ignore them all and turn every DVD+R into a DVD-ROM by themselves. Either way, the result tells you
what the disc has become. Some drives remember what you chose, for other programs too. A DVD-R can only
ever be a DVD-R.

Burnish always closes a disc when it's done, so you can't add anything to it later.

## Copying a disc

**Copy to an image** works for CDs, DVDs and Blu-ray discs with data on them. If a spot can't be read, the
drive slows down and tries it up to three more times. If that doesn't help, there are zeros in its place in
the image, and Burnish tells you which files that affects. You also get a SHA-256 checksum, which is handy
for checking whether somebody else has the same image.

**Copy to a new disc** does that first, then opens the drive and asks for a blank one. You need up to 4.7 GB
of free space on your Mac in the meantime, or 8.5 GB for two layers.

Copy-protected discs are left alone. Music CDs, and discs written in several sessions, don't work yet.
