# Tuning

How good a burned disc is depends on the drive, the disc and the speed together. PitForge
is the part of Burnish that finds out what is best with yours. It works from outside the
drive, with what every program may ask of it. It does not touch the drive's firmware.

- [Auto](#auto) does it by itself with every disc that you burn.
- [Test burns](#test-burns) do it all at once, with a disc that you can spare.
- The [warm-up test](#warming-up) shows whether your drive burns better once it is warm.

The last two are under **Tune** in the advanced view.

## Auto

This is what happens when you drop something on the window and press Burn. There is no
artificial intelligence in it, and it needs no account. It burns, counts the errors, and keeps
what did best.

**On a DVD+R or DVD+RW**, the drive can pause and go on exactly where it was. So Burnish burns the
disc in up to 16 parts. After each, it counts the errors in it, and then chooses the speed for the
next one. It goes by every earlier disc of the same kind and by this one so far. Mostly that is
the speed that should leave the fewest errors there. Now and then it is another one that could
turn out to be better. The more it knows, the less often it does that.

**On a DVD-R, DVD-RW or CD**, everything has to go down in one go at one speed. One disc can only
say so much then, and two discs from one pack are never quite the same. So Burnish stays with
the speed that is best as far as it knows, and only tries another one if a disc came out badly.
A [test burn](#test-burns) tells you more about these.

| | |
|---|---|
| The first disc of a kind | Burnish tries every speed on parts of it, so it is good but not the best. If [others have burned this kind](database.md) in the same drive, it starts from what they found, and is much closer |
| The next few | Each comes closer to the best that this drive can do with this kind of disc |
| After that | There is less and less left to gain. A disc can still come out worse than the last one, because discs differ |

On made-up discs, the first one mostly had about 15% more errors than the best possible one, the
second 5%, and the fourth 2 to 3%. With what others had found to start from, the first one had 3%
more. [How it works](ARCHITECTURE.md#auto) has more numbers. **Nobody has tried this on a real drive
yet.**

If the drive has [a hidden switch](#the-drives-own-switches) that is probably HyperTuning, Auto
tries it on the second disc, and keeps it if it helps. It also warms the drive up first, unless
the drive is still warm or does not need it.

**A disc that went wrong counts too.** If the comparison finds something, or if the drive gives up,
the next disc does not make the same mistake.

### Getting to know a drive

With a DVD-RW or DVD+RW, Burnish can find out something before you burn anything that matters:

1. It burns part of the disc twice, first with the drive cold and then warm. That shows whether
   to warm it up from then on.
2. It fills the disc with rings at every speed, and counts the errors in each.
3. It erases the disc again.

That takes about 50 minutes. What it learns about the speeds only goes for this kind of disc. What
it learns about the drive goes for all of them.

## Test burns

A test burn fills one disc with stripes. Each is burned at another speed, in turns, from the
middle to the edge. Then the drive counts the errors in every stripe, and Burnish says
which speed suits this kind of disc.

1. Put in a disc of the kind that you want to know about, one that you can spare.
2. Choose **Tune > Test burn** and the speeds to compare, and press Start. It takes 20 to 40
   minutes.
3. From then on, Auto starts from there, and **Burn by hand** offers "Best known" as the speed.
   **Best settings** lists what is known so far.

| Disc | |
|---|---|
| DVD+R, DVD-R | Used up by the test |
| DVD+RW | Everything on it is replaced. You can use it again |
| DVD-RW | Erased in full first, unless it is new. That takes about as long as filling it. You can use it again |
| CD, Blu-ray | Not yet |

Your drive has to report error counts, and [not all do](drives.md). To be sure of that
before a disc is used up, Burnish wants to have scanned a DVD in the same drive first.

### What the result says

The **error score** puts PI errors and PI failures together. 0 is perfect, and 100 is about
as much as a player should have to cope with. The graph shows it across the disc, with a line
for each speed and a dot for each stripe.

- **Burns best at 6x**: the other speeds have more errors, and that is no coincidence.
- **Burns best at 8x, then 6x**: a recipe does better than any one speed.
- **No clear winner**: they are too close to call. Any of them will do. Another test burn of
  the same kind of disc adds to this one.
- **Even then there are more errors than a player should have to cope with**: this drive and
  these discs do not go well together. Another brand will do more for you than any setting.

What is known belongs to one kind of disc in one drive with one firmware. Burnish tells
kinds of disc apart by the code of their maker, which Disc info shows too. It comes from the
saved burns. Move one to the Trash in **Window > Results**, and it is forgotten.

### Why stripes

Errors depend on where on the disc you look at least as much as on the speed. A disc is
often worst in the first few hundred megabytes and near the edge. Two discs of the same pack
differ as well. With stripes, every speed gets its share of every part of the same disc, and
[the sums](ARCHITECTURE.md#test-burns) allow for what is left of that.

## Recipes

Sometimes one speed is best near the middle of a disc, and another one further out. A test
burn then comes to a **recipe**: which speed to burn each part at, such as 8x up to 2.3 GB
and 6x after that. Auto does that by itself. Burn by hand follows it when Speed is set to the
best known one, and its graph shows what the recipe asked for next to what the drive did.

- DVD+R and DVD+RW discs can follow a recipe, because the drive can go on exactly where it
  paused. Every other disc has to keep to one speed.
- A recipe has to leave at least 5% fewer errors than the best single speed, and that must
  not be a coincidence. It changes the speed three times at most.
- **You can write your own.** Choose **My own recipe** as the speed in Burn by hand. `8, 6@2300`
  is 8x, and 6x from 2,300 MB on.

## Warming up

A laser changes as it gets warm, and the drive sets it just before a burn. If the drive is
cold then, that may no longer fit a few minutes later. On an ASUS SDRW-08D2S-U, the first
burn after 40 minutes of rest left over 60% more errors than the ten after it. That was one
burn, so it proves nothing yet.

Auto and **Warm the drive up first** in Burn by hand keep the drive busy for ten minutes before
it burns. Nothing is written. Depending on the disc and the drive, the laser follows the groove of the
blank disc, goes through a burn on low, or reads what is on the disc. If nothing works with
the disc that is in it, Burn by hand asks for another one first, and then for yours again. Auto
never asks for another disc, and starts right away.

The **warm-up test** finds out whether that does your drive any good. It burns the same
DVD-RW or DVD+RW six times: twice after 30 minutes of rest, twice right after other work,
and twice after a rest and ten minutes of warming up. It takes about three hours, and the
drive has to be left alone until then. If warming up helps, Burnish does it by itself from then
on. [Getting to know a drive](#getting-to-know-a-drive) looks at the same thing with only two
burns.

![A warm-up test: after a rest, the errors climb far above those of the burns after other work or after warming up](images/warm-up-test.png)

## Burns that check themselves

Turn on **Check itself on the way** in Burn by hand. Every 400 MB, the drive finishes what it is
writing and counts the errors in the last stretch. If there are too many, or if the Mac did
not keep up, the burn goes on at the next slower speed. It never goes below half of the speed
that it started with. The result shows the error score of each stretch.

This takes a few minutes longer. DVD+R and DVD+RW discs can do it, also with two layers,
because the drive can go on exactly where it paused. Every other disc is burned in one go.
With a recipe, it does both. Auto does not need this, because it counts the errors on the way
in any case.

## The drive's own switches

Some drives have settings for burning that their maker does not document. Burnish finds
them by asking the drive, and shows them in Burn by hand if there are any. It puts
them back after the burn, and they are gone in any case when the drive loses power.

| Switch | |
|---|---|
| SmartBurn off | SmartBurn has the drive slow down by itself when it runs into trouble. It is on unless you turn it off |
| Switch A | Probably HyperTuning: the drive works out how to burn this disc before it starts |
| Switch B | Probably Online HyperTuning: it goes on adjusting that while it burns |
| Switch C | Probably OverSpeed: it offers faster speeds than the disc was made for |
| Its own strategies off | Only on a [Plextor](#write-strategies-of-a-plextor) that makes them |

"Probably", because only the first one is documented anywhere. The names are those of the
other settings that Lite-On is known to have, in the order in which ImgBurn lists them.

A test burn can try each of them too. **Do not expect much.** On an ASUS SDRW-08D2S-U, 20
burns of the same DVD-RW with every combination of A, B and C showed no clear difference.

## Write strategies of a Plextor

A write strategy is the shape of the laser's pulses for one kind of disc. Every drive has
many of them in its firmware. The Plextor PX-716, PX-755 and PX-760 also work out their own
by trying them on a disc, and keep up to 31 of those. Plextor calls that AutoStrategy.

With one of these drives, PitForge has a screen for it. It lists the strategies that the drive
has made, turns each on or off, deletes it, and says how the drive uses them:

| Mode | |
|---|---|
| Auto | Its own where there is one. For a disc that it does not know, it makes one |
| Off | Only those in its firmware |
| On | Its own where there is one, and it makes none. Not on a PX-716 |
| Forced | It makes a new one for every disc. Not on a PX-716 |

A PX-716 only makes them by itself, once it has burned a disc that it does not know a few
times. The other two also do it when you ask. **Quick** only simulates writing, so the disc
stays blank, but it can come to a slow one. **Full** writes on the disc and uses it up.

It can be worth it. CDRinfo [measured far fewer errors](https://cdrinfo.com/d7/content/plextor-px-760a?page=26)
near the end of a disc that a PX-760A had burned with a strategy of its own. A test burn that
tries the drive's switches compares both on a PX-716. The other two do not report errors to
Burnish.

**Nobody has tried this with Burnish on a real drive yet.** The commands are the ones that
[QPxTool](https://github.com/speed47/qpxtool) sends.

## What no program can change

- **The write strategy**, on every other drive. It is part of the firmware, and there is no
  command that gives the drive another one. A recipe is as close as a program can get.
- **The power of the laser**, on most drives. The drive works it out by itself before each
  burn.

So the disc, the speed, and what the drive did just before are what is left to choose. The
first two make the biggest difference anyway.
