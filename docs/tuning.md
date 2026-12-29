# Tuning

How well a disc turns out depends on the drive, the disc and the speed, and on how those three get along.
You can't look that up. You have to burn something and count the errors.

That's what this part of Burnish does, and it does most of it without being asked. It only ever talks to
the drive in ways that any program can. It never touches the firmware.

- [Auto](#auto) learns from every disc you burn.
- [HyperTuning](#hypertuning-and-friends) and the other settings that drives keep to themselves are under
  **Your drive**.
- [Test burns](#test-burns) and the [warm-up test](#warming-up) are for when you'd like to know now. They're
  under **Tune**.

## Auto

This is what runs when you drop something on the window and press Burn.

**A DVD+R or DVD+RW can stop and carry on** exactly where it was. So Burnish burns it in up to 16 parts.
After each one it counts the errors, looks at everything it knows about this kind of disc, and picks the
speed for the next. Usually that's the speed that should leave the fewest errors there. Every so often it's
another one that might turn out better, because if you never try anything you never find out. The more it
knows, the less it experiments.

**A DVD-R, DVD-RW or CD has to go down in one go**, at one speed, so it teaches you a lot less. And two discs
out of the same pack are never quite the same. So here Burnish sticks to the best speed it knows, and only
tries another if a disc came out badly. If you want to know more, do a [test burn](#test-burns).

What to expect:

| | |
|---|---|
| Your first disc of a kind | Good, but not the best your drive can do, since parts of it went on trying things out. If you've [signed in](database.md) and other people have burned this kind in the same drive, it starts from what they found and gets much closer |
| The next few | Closer each time |
| After that | There isn't much left to gain. One can still come out worse than the last, because discs differ |

I've only been able to test this on made-up discs so far. There, the first disc had about 15% more errors
than the best one possible, the second 5% and the fourth 2 to 3%. Starting from other people's results, the
first one had 3% more. [The numbers](ARCHITECTURE.md#auto) are in the developer docs. How it does on a real
drive is something I'd love to hear from you.

A disc that goes wrong is worth something too. If the comparison finds a mistake or the drive gives up, the
next disc won't do the same thing again.

### Getting to know a drive

With a DVD-RW or DVD+RW, Burnish can sort out a few things before you burn anything you care about:

1. It burns part of the disc with the drive cold, then does it again now that it's warm. If that made a
   difference, it warms the drive up from then on.
2. If your drive has [SmartBurn, HyperTuning and the like](#hypertuning-and-friends), it burns that part
   again and again with those on and off, to see [what each of them does](#do-they-help).
3. With a DVD-RW, it asks the drive to [go slower than it says it can](#slower-than-it-says).
4. It fills the disc with rings at every speed and counts the errors in each. If one of those settings
   helped, it's on for this.
5. It erases the disc again.

That's about an hour, or a good hour and a half if your drive has those settings. What it learns about speeds
and settings is only about this kind of disc. What it learns about warming up goes for all of them.

### Slower than it says

A drive has a list of speeds for each kind of disc. For my DVD-RWs, mine says 4x and 3x, and that's all there is. As
far as anyone knows, that list is part of the firmware. If a program asks for 2x, the drive takes the closest speed it
has, and doesn't tell you.

But nobody knows that about your drive until somebody has tried. So Burnish asks for 2x and then for 1x, goes through
a burn with the laser on low each time, and watches how fast it is. Nothing gets burned. It asks for 1x even if the drive
turns down 2x, because it could have just one of them. It's a step of getting to know your drive, and you can also do it
on its own: put in a DVD-RW, go to **Your drive** and press **Find out with this disc**. It takes about ten minutes, most
of which the drive spends on closing a disc that it hasn't burned.

If you have tried this disc before, press **Test slower speeds again**. Burnish now tries asking for matched read
and write speeds if the normal request does not give the expected write plan. A drive can accept a request and still
choose another speed, so Burnish times a simulated burn. The command `burnish slower --preview` shows the plans on a
blank DVD without starting a burn.

Under **Advanced**, choose **Burn by hand** and set **Speed** to **Slowest** for the lowest speed listed by the drive
or confirmed here on this kind of disc. For a quality comparison, use **Test burn** to write and scan a spare disc.

If a speed works, you can pick it for this kind of disc from then on, wherever you choose one. And if you've
[signed in](database.md), so can everyone else who has your drive. It works with any drive that burns DVD-RWs, but each
of them gives its own answer.

**Can Burnish make a drive stay that slow?** No. It can only ask, and the drive has the last word. Some change speed on
the way: if I ask mine for 4x, it does the first 270 MB at 3x. If I ask it for 3x, it stays there to the end. So Burnish
watches each speed for 400 MB, and doesn't count one that the drive leaves again. If a real burn goes faster than you
asked for, Burnish tells you, and from where on.

**Slower isn't better by itself.** A DVD-RW made for 4x is meant to be burned at 2x or 4x. 1x was only for the very
first ones. So Auto leaves a new speed alone until a test burn has tried it. A full DVD takes about an hour at 1x.

It takes a DVD-RW because you can go through a burn on it without burning anything. A DVD+RW can't do that.

## HyperTuning and friends

If you've used ImgBurn with a Lite-On drive, you may remember its settings for HyperTuning, OverSpeed and
SmartBurn. Lite-On never said how a program sets them. Plenty of drives with another name on the front are
made by Lite-On too, and may have them. Mine says ASUS.

Burnish finds them by asking the drive. Mine answers that it has four:

| | What it does |
|---|---|
| **SmartBurn** | Slows the drive down when it runs into trouble. It's on unless you turn it off |
| **HyperTuning** | Works out how to burn this very disc, just before it starts, instead of going by what the firmware says about such discs. It's [for write-once discs](https://myce.com/blog/other/lite-on-shm-165p6s-super-allwrite-dvd-burner-review-143/), so not for a DVD-RW |
| **Online HyperTuning** | Keeps checking what it has just burned, and adjusts |
| **OverSpeed** | Burns faster than the disc was made for |

### Do they help?

That's up to your drive and your discs, so Burnish tries it. **Get to know your drive** does it with a DVD-RW or
DVD+RW. **Tune > Test burn** does the same if you tick **With HyperTuning and the like**.

These settings only do something from the start of a burn. So Burnish burns the first 700 MB over and over, eight
times if your drive has three or four of them, each time with other ones on. Every one of them is on in half of
those burns. So each burn says something about all of them, and it shows if two of them only help together. If
something seems to help, there's one more burn with just that, to make sure.

Some drives start a fast burn slowly and change speed further out. Mine does that at 4x, and from there on its burns can
differ a lot, whatever is switched on. If yours does the same, Burnish compares the switches at the next speed down,
where the drive doesn't do that. It takes one more burn.

Then you get told about each of them: fewer errors, more errors, or no clear difference. Whatever clearly helps is
on from then on for that kind of disc, in Auto and as the "best known" in Burn by hand. For other kinds of disc it's
only a hint, so Auto tries it on the second one and compares that with the first.

**What I've seen so far**, always with one disc each, so none of it proves anything:

- A DVD+R with what I think is HyperTuning on scored 82. An older disc of the same kind scored 175.
- A DVD-RW with SmartBurn off and Online HyperTuning on had 40% fewer PI errors than the burn before it, up to
  3.4 GB. It had about as many PI failures, and it was as bad as ever at the edge.
- The same disc with the same settings, but erased in full and burned at 3x in place of 4x, had an error score of 477.
  It was 573 before. I don't know yet which of the two did it.
- I'd burned that kind of DVD-RW 20 times before, with every combination of HyperTuning, Online HyperTuning and
  OverSpeed, and couldn't tell the difference. SmartBurn was on for all of those.
- Then Burnish tested all four on it, with eight burns at 4x. None of them made a clear difference. So that better burn
  was probably luck.
- The same test showed where the luck comes in. At 4x, my drive does the first 270 MB at 3x, stops for a moment and goes
  on at 4x. Up to there, the eight burns were much alike. After it, the worst had twice the errors of the best, all the
  way to the end, and the switches don't explain that. At 3x it never changes speed, which may be why the burn at 3x came
  out best. It's also why Burnish now compares the switches at 3x on a drive like mine.

Every scan of a disc that you've burned with Burnish says [how it was burned](results.md#how-it-was-burned) and puts it
next to the last one, so you can keep score yourself, too.

### Which is which

SmartBurn is easy, because Ricoh drives have the same setting and that one is documented. The other three
come as nothing but bits, so until somebody has checked, Burnish calls them Switch A, B and C and says what
they probably are.

To find out for certain, put in a blank DVD+R or DVD-R, go to **Your drive** and press **Find out which is
which**. If you use Auto, it does this by itself with your first blank disc. Then it's simple. Burnish flips
one switch, has the drive get ready to burn, watches what it does, and moves on to the next:

- With **HyperTuning** on, the drive takes longer to set its laser.
- With **OverSpeed** on, it offers a faster speed for the disc.
- With **Online HyperTuning** on, it stops now and then during a burn. That needs a real one, so a test burn
  looks out for it. If the other two are known, it's also simply the one that's left.

It goes round twice and tries anything that looks different again, because one slow start could be a fluke.
The whole thing takes about five minutes. Drives set their laser in an area that's there for nothing else,
so **the disc is still blank afterwards** and you can burn it as usual.

If nothing gives a switch away, Burnish tells you that and leaves the name alone.

You can check with your own eyes, too. The author of ImgBurn says that the light on these drives
[blinks twice in a row](https://forum.imgburn.com/topic/18912-verify-error-with-ihas624-b/) while
HyperTuning is at work. If yours does that with a switch on, `burnish settings --blinks a` makes a note of
it.

What your drive shows goes into [the database](database.md) if you've signed in. If somebody with the same drive got
there first, you see the right names from the start.

### Turning them on

**Your drive** has a menu for each of them, and what you pick there goes for every disc. I'd leave them all at
**Up to Auto**. That has on what has helped with this kind of disc. If it hasn't been tried yet, HyperTuning
gets its turn on the second disc of each kind, and stays on if that one had fewer errors than the first.

A drive forgets these settings when it loses power. Burnish sets them again before each burn, and puts them
back afterwards.

### Settings nobody has explained

A drive keeps its settings on numbered pages, and it tells you which bits a program may change. Burnish
reads all of them. If it finds some that nobody has ever explained, they're listed under **Your drive**, and
it keeps its hands off them.

They go into the database too. That's how the next HyperTuning would get found: a few people with the same
drive compare notes, and one of them works out what it does.

### Plextor and Pioneer

Some of these makers' own settings are known well enough to change. The drive keeps them, for other programs
as well.

| | |
|---|---|
| Plextor | **PoweRec** picks a speed that the disc can take, which may be slower than the one you asked for. **VariRec** burns with a little more or less laser power. **GigaRec** puts more or less than usual on a CD-R. **SpeedRead** reads films at full speed |
| Pioneer | **Quiet mode**. **Optimal writing speed** does what PoweRec does. **PureRead** decides what happens to a spot on an audio CD that can't be read. Three more are about the current it draws, a gentler tray, and the light on the front |

Nobody has tried any of these with Burnish on a real drive yet, so it reads each one back after changing it
and tells you if the drive didn't take it.

BenQ drives have SolidBurn, WOPC and OverSpeed, and Samsung drives have Magic Speed. There are Windows
programs that set those, and one that makes a Lite-On forget what it has learned about discs. But I haven't
found anyone who wrote down how they do it, and I'm not going to guess on your drive. If you know,
[please tell me](https://github.com/doom1942/burnish/issues/new/choose).

## Test burns

A test burn gives you all the answers at once, for the price of a disc. It fills one with stripes, each at
another speed, from the hub to the edge. Then the drive counts the errors in every stripe.

1. Put in a disc of the kind you want to know about, and one you can spare.
2. Go to **Tune > Test burn**, tick the speeds to compare, and press Start. It takes 20 to 40 minutes.
3. From then on, Auto starts from what it found, and Burn by hand has a "Best known" speed. **Best settings**
   lists everything that's known so far.

| Disc | |
|---|---|
| DVD+R, DVD-R | The test uses it up |
| DVD+RW | You lose what's on it, and can use it again |
| DVD-RW | The same, but it's erased in full first unless it's new. That takes about as long as filling it |
| CD, Blu-ray | Not yet |

Your drive has to be able to count errors, and [not all of them can](drives.md). To make sure of that before
it uses up a disc, Burnish wants to have scanned a DVD in the drive first.

### What the result says

The **error score** rolls PI errors and PI failures into one. 0 is perfect, and 100 is about as much as a
player should have to put up with. The graph shows it across the disc, with a line for each speed and a dot
for each stripe.

- **Burns best at 6x.** The other speeds left more errors, and it wasn't luck.
- **Burns best at 8x, then 6x.** A recipe beats any single speed.
- **No clear winner.** It's too close to call, so any of them will do. Another test burn of the same kind of
  disc adds to this one.
- **Even then there are more errors than a player should have to cope with.** This drive and these discs
  don't get on. Another brand will do more for you than any setting.

All of this is about one kind of disc in one drive with one firmware. Burnish tells kinds of disc apart by
the maker's code on them, which you can see under Disc info. It works all of it out from your saved burns,
so if you move one to the Trash, it's forgotten.

### Why stripes?

Because where you look on a disc makes at least as much difference as the speed. The first few hundred
megabytes are often the worst, and so is the edge. Two discs from one pack differ as well. With stripes,
every speed gets its share of every part of the same disc, and [the sums](ARCHITECTURE.md#test-burns) take
care of the rest.

## Recipes

Sometimes one speed is best near the hub and another one further out. Then a test burn ends in a **recipe**,
such as 8x up to 2.3 GB and 6x after that. Auto comes up with these too. Burn by hand follows one if Speed is
set to the best known, and draws what the recipe asked for next to what the drive did.

- It only works on a DVD+R or DVD+RW, because nothing else can change speed halfway without a gap.
- A recipe has to leave at least 5% fewer errors than the best single speed, and not by luck. It changes the
  speed three times at most.
- **You can write your own.** Pick **My own recipe** as the speed in Burn by hand. `8, 6@2300` is 8x, then 6x
  from 2,300 MB on.

## Warming up

A laser changes as it warms up, and the drive only sets it just before a burn. If the drive was cold at that
moment, the setting may not fit any more a few minutes later. On my ASUS, the first burn after 40 minutes of
rest had over 60% more errors than the ten that came after it. When Burnish got to know the same drive a few
days later, it was a third more.

**More isn't better.** Those ten burns took over an hour, and they didn't get any better along the way. After a
few minutes, a drive loses heat as fast as it makes it, and that's as warm as it gets. Too much heat can hurt,
too: [somebody's two-layer discs](https://forum.imgburn.com/topic/17817-dvdr-dl-blanks-like-it-cool) kept failing
until he let the drive cool down in between.

To warm a drive up, Burnish keeps it busy for ten minutes without writing anything. It skips that if the drive
has been busy in the last twenty. Depending on the disc, the laser follows the empty groove, goes through a burn
on low, or just reads. If the disc in the drive isn't good for any of that, Burn by hand asks for another one
first and then for yours again. Auto doesn't bother you with that and starts right away.

I don't know of a DVD drive that says how warm it is. Burnish asks yours anyway. If it answers, you'll see that
under **Your drive**.

The **warm-up test** shows whether it does yours any good. It burns the same DVD-RW or DVD+RW six times:
twice after half an hour of rest, twice straight after other work, and twice after a rest and a warm-up. It
takes about three hours, and you have to leave the drive alone the whole time. If warming up helps, Burnish
does it by itself from then on. [Getting to know a drive](#getting-to-know-a-drive) looks at the same thing
with just two burns.

![A warm-up test: after a rest, the errors climb far above those of the burns after other work or after warming up](images/warm-up-test.png)

## Burns that check themselves

Tick **Check itself on the way** in Burn by hand, and the drive stops every 400 MB to count the errors in
what it just burned. If there are too many, or if your Mac couldn't keep up, it carries on at the next slower
speed. It won't go below half the speed it started with.

It adds a few minutes. It works on DVD+R and DVD+RW, two layers included, and together with a recipe. Auto
doesn't need it, because it counts errors on the way anyway.

## Write strategies of a Plextor

A write strategy is the shape of the laser's pulses for one kind of disc. Every drive has lots of them in its
firmware. The Plextor PX-716, PX-755 and PX-760 can also work out their own by trying them on a disc, and
they keep up to 31 of those. Plextor calls it AutoStrategy.

If you have one of these, there's a screen for it under **Tune**. It lists the ones your drive has made. You
can turn each of them on or off or delete it, and choose how the drive uses them:

| Mode | |
|---|---|
| Auto | Uses its own if it has one, and makes one for a disc it doesn't know |
| Off | Only uses the ones in its firmware |
| On | Uses its own if it has one, and doesn't make any. Not on a PX-716 |
| Forced | Makes a new one for every disc. Not on a PX-716 |

A PX-716 only makes them by itself, once it has burned an unknown disc a few times. The other two also make
one when you ask. **Quick** only pretends to write, so the disc stays blank, but the strategy it comes up
with can be a slow one. **Full** really writes, and uses the disc up.

It can be worth it. CDRinfo [measured far fewer errors](https://cdrinfo.com/d7/content/plextor-px-760a?page=26)
near the end of a disc that a PX-760A had burned its own way. On a PX-716, a test burn can compare both. The
other two won't tell Burnish about errors.

Nobody has tried this with Burnish on a real drive yet. It sends the same commands as
[QPxTool](https://github.com/speed47/qpxtool).

## What no program can change

- **The write strategy**, on any other drive. It's part of the firmware, and there's no command to give the
  drive another one. A recipe is as close as you can get from the outside.
- **The power of the laser**, on nearly all drives. They work that out by themselves before each burn.

So you're left with the disc, the speed, a few switches, and whatever the drive did just before. The first
two make the biggest difference anyway.
