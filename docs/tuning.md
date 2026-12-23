# Tuning

How good a burned disc is depends on the drive, the disc and the speed together. PitForge
is the part of Pit Tools that finds out what is best with yours. It works from outside the
drive, with what every program may ask of it. It does not touch the drive's firmware.

## Test burns

A test burn fills one disc with stripes. Each is burned at another speed, in turns, from the
middle to the edge. Then the drive counts the errors in every stripe, and Pit Tools says
which speed suits this kind of disc.

1. Put in a disc of the kind that you want to know about, one that you can spare.
2. Open **Test burn**, choose the speeds to compare, and press Start. It takes 20 to 40
   minutes.
3. From then on, **Burn** offers "Best known" as the speed for that kind of disc, and
   chooses it by itself. **Best settings** lists what is known so far.

| Disc | |
|---|---|
| DVD+R, DVD-R | Used up by the test |
| DVD+RW | Everything on it is replaced. You can use it again |
| DVD-RW | Erased in full first, unless it is new. That takes about as long as filling it. You can use it again |
| CD, Blu-ray | Not yet |

Your drive has to report error counts, and [not all do](drives.md). To be sure of that
before a disc is used up, Pit Tools wants to have scanned a DVD in the same drive first.

### What the result says

The **error score** puts PI errors and PI failures together. 0 is perfect, and 100 is about
as much as a player should have to cope with. The graph shows it across the disc, with a line
for each speed and a dot for each stripe.

- **Burns best at 6x**: the other speeds have more errors, and that is no coincidence.
- **No clear winner**: they are too close to call. Any of them will do. Another test burn of
  the same kind of disc adds to this one.
- **Even then there are more errors than a player should have to cope with**: this drive and
  these discs do not go well together. Another brand will do more for you than any setting.

What is known belongs to one kind of disc in one drive with one firmware. Pit Tools tells
kinds of disc apart by the code of their maker, which Disc info shows too. It comes from the
saved test burns. Move one to the Trash in Results, and it is forgotten.

### Why stripes

Errors depend on where on the disc you look at least as much as on the speed. A disc is
often worst in the first few hundred megabytes and near the edge. Two discs of the same pack
differ as well. With stripes, every speed gets its share of every part of the same disc, and
[the sums](ARCHITECTURE.md#test-burns) allow for what is left of that.

## Burns that check themselves

Turn on **Check itself on the way** in Burn. Every 400 MB, the drive finishes what it is
writing and counts the errors in the last stretch. If there are too many, or if the Mac did
not keep up, the burn goes on at the next slower speed. It never goes below half of the speed
that it started with. The result shows the error score of each stretch.

This takes a few minutes longer. DVD+R and DVD+RW discs can do it, also with two layers,
because the drive can go on exactly where it paused. Every other disc is burned in one go.

## The drive's own switches

Some drives have settings for burning that their maker does not document. Pit Tools finds
them by asking the drive, and shows them under **Advanced** in Burn if there are any. It puts
them back after the burn, and they are gone in any case when the drive loses power.

| Switch | |
|---|---|
| SmartBurn off | SmartBurn has the drive slow down by itself when it runs into trouble. It is on unless you turn it off |
| Switch A | Probably HyperTuning: the drive works out how to burn this disc before it starts |
| Switch B | Probably Online HyperTuning: it goes on adjusting that while it burns |
| Switch C | Probably OverSpeed: it offers faster speeds than the disc was made for |

"Probably", because only the first one is documented anywhere. The names are those of the
other settings that Lite-On is known to have, in the order in which ImgBurn lists them.

A test burn can try each of them too. **Do not expect much.** On an ASUS SDRW-08D2S-U, 20
burns of the same DVD-RW with every combination of them showed no clear difference.

## What no program can change

- **The shape of the laser's pulses**, which makers call the write strategy. The drive has it
  in its firmware for each kind of disc.
- **The power of the laser**, on most drives. The drive works it out by itself before each
  burn.

So the disc and the speed are what is left to choose, and those two make the biggest
difference anyway.
