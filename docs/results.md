# What the results mean

## The error score

One number for how good a disc is. **0 is perfect, and 100 is about as much as a player should have to put up
with.** It rolls PI errors and PI failures into one: you get 100 if PI errors are at their limit of 280 on
average, or if there's one PI failure in every block. I made it up for Burnish. It goes by averages, so it won't
tell you about a scratch.

The simple view draws it on the disc itself, from the hub to the edge, so you can see which part is worst. The
line of the disc before it is there too. This is what Burnish may say about a disc:

| | |
|---|---|
| **A good start**, **A start** | It's the first one of its kind. The good one scored 100 or less |
| **Your best one yet** | It has at least 3% fewer errors than every one before it |
| **Better than the last one** | But not the best |
| **As good as your best** | Within 3% of it |
| **Not your best one** | It happens. Discs differ, even in one pack |
| **This disc is not right** | It isn't what it should be, however few errors it has. Burn it again |
| **This one is fine** | You had a disc checked, and it scored 100 or less |
| **Copy this one soon** | You can still read it, but it scored over 100 |
| **Copy this one now** | There are places that the drive couldn't read any more |

Two discs are only compared where both of them have something, because the edge is often the worst part.

Don't compare scores from different drives. Each drive counts in its own way.

The rest of this page is about the tools in the advanced view.

## Disc quality

Every disc has errors, even a brand new one. Drives fix them all the time without telling you, and you only lose
something once there are more than they can fix. These counts tell you how close a disc is to that.

It happens in two stages. The first number is what the first stage fixed. The second is what it couldn't fix and
had to pass on.

| Disc | First number | Second number |
|---|---|---|
| DVD | **PI errors**, added up over 8 ECC blocks | **PI failures**, in one ECC block |
| CD | **C1 errors**, per second | **C2 errors**, per second |
| Blu-ray | **LDC errors**, in one ECC cluster | **BIS errors**, in one ECC cluster |

An ECC block is 32 KB on a DVD. A cluster is 64 KB on a Blu-ray disc.

The drive does the counting, so the numbers say something about the drive as well, and they change with the read
speed. **Compare discs in the same drive at the same speed**, and treat a grade as a hint.

**Read speed** climbs from the hub to the edge, even if you've asked for one speed. Most drives turn the disc at a
steady rate, and further out more of it goes past the laser with every turn. If I ask mine for 2x, it starts at 1.4x
and ends up at 3.1x. That's fine, as long as you ask for the same speed every time. **Recommended** is 4x for a DVD.

### How it was burned

If Burnish burned the disc, the scan says how: at what speed, with which settings of the drive on, and for a DVD-RW
whether it had been erased quickly or in full. It works that out from the kind of disc and how much is on it. If two of
your discs look the same to it, it doesn't guess.

If you start such a scan yourself at the recommended speed, Auto learns from it too, just as from the one after a burn.

### Is it better than the last one?

Each scan is put next to another one of the same kind of disc. That's the last one from another burn, unless you pick a
different one. Its line is in both graphs, and Burnish tells you which of the two has fewer errors:

![The Disc quality screen with a DVD-RW. A white line above the bars shows that the burn before it had more errors, up to 3.4 GB. Next to the graphs it says how the disc was burned, and that it is better](images/next-to-another.png)

| | |
|---|---|
| **Better**, **Worse** | At least 15% fewer or more errors of one sort, and the other sort didn't go the other way |
| **About the same** | Less than that. If you burn the same thing twice, you don't get the same disc twice |
| **Better in one way, worse in another** | Say, fewer PI errors and more PI failures |

If both discs go bad from some place on, Burnish tells you where. That's usually the disc and not the burn. Another speed
won't help, but putting less on it will. What comes before that place and what comes after it are compared on their own.

If one of the scans was read faster than the other, or in another drive, that changes the counts all by itself. I read
one of my DVD-RWs twice. It scored 477 at 4x, and 605 at 2x. So Burnish warns you, and only believes in a difference of
30%.

It's still just one disc next to another one. If you want to know whether a setting helps,
[let Burnish test it](tuning.md#do-they-help).

### Grades

| | PI errors | PI failures | C1 | C2 | LDC | BIS |
|---|---|---|---|---|---|---|
| Judged by | worst 8 blocks | worst block | worst second | worst second | average | worst cluster |
| Excellent, up to | 70 | 2 | 55 | 0 | 3.25 | 7 |
| Good, up to | 140 | 3 | 110 | 0 | 6.5 | 11 |
| Acceptable, up to | 280 | 4 | 220 | 0 | 13 | 15 |
| Poor | more | more | more | more | more | more |

The Acceptable row is the usual guideline for each kind of disc. The two above it are mine. A disc gets the best
grade that both of its numbers are good enough for.

**Bad** means there was a place that the drive couldn't read or fix, whatever the counts are.

### Quick scan

A quick scan looks at 360 places all over the disc. On a DVD it reads 16 ECC blocks at each of them, which comes
to about 4% of a full scan. Errors usually rise and fall slowly across a disc, so that tells you a lot about a
burn as a whole. A scratch can slip between two places, though. If you're going to trust a disc with something
important, scan all of it.

If there isn't much on a disc, it's always scanned whole.

### Files on bad spots

If a scan or a surface test finds bad spots, Burnish looks up which files are on them.

- **Unreadable**: part of this file can't be read.
- **Different**: it can be read, but it isn't what's in the image.
- **Over the limits**: it can be read, but there are more errors than there should be.
- **Needed a retry** and **slow**: from a surface test. The table further down says what they mean.

It understands ISO 9660, with its Joliet and Rock Ridge names, and UDF. That's nearly every data disc and film.
It doesn't understand music CDs, or discs that only have a Mac file system.

### Blank discs

There are no errors to count on a blank disc, but there is a groove for the laser to follow. Drives from Lite-On,
Plextor and BenQ can say how hard a time they have with it.

- **Tracking errors** are how far the laser strays from the groove.
- **Focus errors** are how far it is from being sharp.

![The Disc quality screen with a blank disc: graphs of tracking and focus errors](images/blank-disc.png)

A disc that's off-centre, warped or badly made has more of both, usually towards the edge. The figures don't have a
unit, and nobody has ever agreed on a limit. They only tell you something next to those of another blank in the
same drive.

### Jitter and beta

A few drives can also measure how evenly a disc was burned. If [yours is one of them](drives.md#what-else-a-drive-can-do),
the scan carries on and measures 400 places.

- **Jitter** is how far the edges of the marks are from where they should be. Lower is better. The standards allow
  [8% on a DVD-R and 9% on a DVD+R](https://cdrinfo.com/d7/content/dvd-media-quality-tests-datarius?page=8), measured
  in a laboratory. The spread shows how often each value came up. If it's narrow, the burn was even.
- **Beta** is the balance between marks and gaps, which comes down to the power of the laser. You want a level line.
  A sudden step is worse than a high value. [QPxTool's guide](https://qpxtool.sourceforge.io/glossar.html) gives -5
  to 15% for DVDs, and -8 to 8% for CDs.

The drive reports numbers of its own for these, so the percentages are estimates. They don't count towards the
grade.

## Burn

- **Write speed** starts when the drive starts to write. Before that, it's working out how to set its laser, which
  is what **getting the laser ready** means. Most drives stop a few times on the way to do it again, so don't worry
  about dips. If the burn followed [a recipe](tuning.md#recipes), **asked for** is what that wanted. The drive can
  only turn a disc so fast, so near the middle it's always slower than that.
- **Drive buffer** is how much data the drive had waiting. If it keeps running empty, your Mac or the disk with the
  image on it is too slow. The drive then waits and carries on, so the disc is still all right.
- **Checked on the way** is the error score of each stretch, if [Auto](tuning.md#auto) burned the disc or the burn
  [checked itself](tuning.md#burns-that-check-themselves). It's measured on the last 16 MB of each.

A burn can go perfectly and still give you a bad disc. You only know once you've tested it. **Compare** tells you
that everything's there today. **Disc quality** tells you how hard the drive had to work to read it, and so how much
margin is left.

## Test burn

There's a line for each speed, and a dot for the [error score](#the-error-score) of each stripe.
[Tuning](tuning.md#what-the-result-says) explains the rest.

## Hidden switches

The graph has a line for each switch and one with nothing on, and a dot for every time the drive set its laser. The
further to the right, the longer it took. On the right is the fastest speed it offered. An empty circle is the very
first try, which doesn't count because it also woke the drive up. [How to read it](tuning.md#which-is-which).

A difference only counts if the chance that it was luck is below 2%.

## Warm-up test

There's a line for each of the six burns, all in the same place on the same disc. Orange ones came after a rest,
green ones straight after other work, and purple ones after a rest and a warm-up.

- **Warming up helps**: a cold drive leaves more errors, and a warm-up cures it.
- **Warming up does not help**: a cold drive leaves more errors, and a warm-up doesn't cure it. Burn something you
  don't care about first.
- **Warming up makes no difference**: this drive burns just as well from cold.

Two burns are never quite the same. A difference only counts if the chance that it was luck is below 5%.

## Drive check

**Works** means that the drive did it and the answer made sense. **Not tried** means that something was missing,
such as a disc, or a command that anyone knows for that make of drive.

The line about error counts has the averages at five places on the disc, and what one place gave when it was read
twice. Those two should be close. If they're miles apart, the counts aren't telling you about the disc.

## Benchmark

<img src="images/benchmark.png" width="75%" alt="The Benchmark screen: read speed across the disc and a plot of seek times">

- **Read speed** is in x and in MB/s. 1x is 1.385 MB/s for a DVD, 0.15 MB/s for a CD and 4.5 MB/s for a Blu-ray
  disc. Most drives turn the disc at a constant rate, so they get faster towards the edge. Where the line suddenly
  dips, the drive had trouble.
- **Seek time** is how long it takes to move the laser and read one sector: to random places, across a third of the
  disc, and across all of it.
- **Burst rate** is how fast the drive sends what's already in its cache. **Cache** is the most it could repeat
  without going back to the disc.
- **Spin up** is from standing still until it has read the first sector. **Spin down** is how long it takes to say
  that it has stopped.

## Surface

<img src="images/surface.png" width="75%" alt="The Surface screen: the disc as a grid of blocks, with slow and unreadable ones marked">

| | |
|---|---|
| Read normally | About as fast as the area around it |
| Slow | Less than 40% of that speed. The drive was struggling |
| Needed a retry | Didn't work at first, then it did, slowly |
| Unreadable | Never worked |

## Sectors

What's really on the disc, 2 KB at a time, as bytes and as text. If the sector belongs to a file, it says which one
and how far into it you are. Most data discs start to say what they are at sector 16.

## Compare

Like Surface, but every sector is also checked against the image.

- **Identical**: every byte on the disc is what it should be.
- **Not the same**: some sectors hold something else, couldn't be read, or aren't there because the disc is too
  short. Burnish says how many, and which files they're in.

What comes after the end of the image doesn't count. A DVD+RW always has something there.

## Copy

- **Complete**: everything could be read, so the image is the same as the disc.
- **Damaged**: some sectors couldn't be read, and there are zeros in their place.

Everyone who has the same image gets the same SHA-256 checksum.
