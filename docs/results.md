# What the results mean

## The error score

One number for how good a disc is. **0 is perfect, and 100 is about as much as a player should
have to cope with.** It puts PI errors and PI failures together: 100 is PI errors at their limit
of 280 on average, or one PI failure in every block. It is Burnish's own, and it goes by averages,
so it says nothing about a scratch.

The simple view draws it on the disc, from the hub to the edge, so you see which part of the disc is
worst. The line of the disc before it is there too. Burnish says this about a disc:

| | |
|---|---|
| **A good start**, **A start** | The first one of its kind, with a score up to 100, or over it |
| **Your best one yet** | It has at least 3% fewer errors than every one before it |
| **Better than the last one** | But not the best |
| **As good as your best** | Within 3% of it |
| **Not your best one** | Discs differ, even in one pack, so that can happen |
| **This disc is not right** | It is not what it should be, however few errors it has. Burn it again |
| **This one is fine** | A disc that you had checked, with a score up to 100 |
| **Copy this one soon** | It can still be read, but its score is over 100 |
| **Copy this one now** | The drive could not read it in some places |

Two discs are compared where both of them have something, because the edge of a disc is often the
worst part.

Scores from different drives cannot be compared. The rest of this page is about the tools in the
advanced view.

## Disc quality

Every disc has errors. Drives correct them all the time, and you only lose data when
there are more than they can correct. These counts show how close a disc is to that.

Correction happens in two stages. The first number is what the first stage fixed. The
second is what it could not fix by itself and passed on.

| Disc | First number | Second number |
|---|---|---|
| DVD | **PI errors**, added up over 8 ECC blocks | **PI failures**, in one ECC block |
| CD | **C1 errors**, per second | **C2 errors**, per second |
| Blu-ray | **LDC errors**, in one ECC cluster | **BIS errors**, in one ECC cluster |

An ECC block is 32 KB on a DVD. A cluster is 64 KB on a Blu-ray disc.

The counts come from the drive and depend on it. They also change with the read
speed. **Compare discs on the same drive at the same speed**, and take a grade as a
guide rather than a measurement.

### Grades

| | PI errors | PI failures | C1 | C2 | LDC | BIS |
|---|---|---|---|---|---|---|
| Judged by | worst 8 blocks | worst block | worst second | worst second | average | worst cluster |
| Excellent, up to | 70 | 2 | 55 | 0 | 3.25 | 7 |
| Good, up to | 140 | 3 | 110 | 0 | 6.5 | 11 |
| Acceptable, up to | 280 | 4 | 220 | 0 | 13 | 15 |
| Poor | more | more | more | more | more | more |

The Acceptable row is the usual guideline for each kind of disc. The steps below it
are Burnish's own. A disc gets the best grade for which both of its numbers qualify.

**Bad** means the drive could not read or correct the disc somewhere, whatever the
counts are.

### Quick scan

A quick scan looks at 360 places spread evenly over the disc, and reads 16 ECC blocks at
each of them on a DVD. That is about 4% of a full one. It is graded in the same way. It
gives a good idea of a burn as a whole, because errors usually rise and fall slowly across
a disc. A scratch or a small bad spot can lie between two places, so scan the whole disc
before you trust it with something important.

A disc with little on it is always scanned whole.

### Files on bad spots

If a scan or a surface test finds bad spots, Burnish reads the folders on the disc and
says which files are on them.

- **Unreadable**: the drive could not read part of this file.
- **Different**: it could be read, but it is not what is in the image.
- **Over the limits**: it can be read, but the errors there are over the guideline.
- **Needed a retry** and **slow**: from a surface test, and as in the table below.

It knows ISO 9660 with its Joliet and Rock Ridge names, and UDF, which cover almost every
data disc and film. It does not know discs that only have a Mac file system, or music CDs.

### Blank discs

A blank disc has no errors to count, but it does have a groove for the laser to follow.
Lite-On, Plextor and BenQ drives can say how hard that is.

- **Tracking errors** show how far the laser strays from the groove.
- **Focus errors** show how far it is from being sharp.

![The Disc quality screen with a blank disc: graphs of tracking and focus errors](images/blank-disc.png)

A disc that is off-centre, warped or badly made has more of both, and the errors usually
rise towards the edge. The figures have no unit, and nobody has agreed on a limit. They
only mean something next to those of another blank in the same drive.

### Jitter and beta

A few drives can also measure how evenly the marks were burned. If yours can, the scan
goes on to measure 400 places. [Drives](drives.md#jitter) says which ones do.

- **Jitter** is how far the edges of the marks are from where they belong. Lower is
  better. The standards allow [8% on a DVD-R and 9% on a DVD+R](https://cdrinfo.com/d7/content/dvd-media-quality-tests-datarius?page=8),
  measured in a laboratory. The spread shows how often each value came up. A narrow one
  means an even burn.
- **Beta** is the balance between the marks and the gaps, which depends on the power of
  the laser. A level line is best, and a sudden step is worse than a high value.
  [QPxTool's guide](https://qpxtool.sourceforge.io/glossar.html) gives -5 to 15% for DVDs
  and -8 to 8% for CDs.

The drive reports a number of its own, so the percentages are estimates. They do not
count towards the grade.

## Burn

- **Write speed** is measured from when the drive starts to write. Before that it works
  out how to set its laser, which is **getting the laser ready**. Most drives pause a few
  times on the way to do that again, so dips are normal. If the burn followed
  [a recipe](tuning.md#recipes), **asked for** is what that wanted at each place. A drive can
  only go as fast as it can turn the disc, so it is slower than that near the middle.
- **Drive buffer** is how much data was waiting in the drive. If it keeps running empty,
  your computer or the disk with the image is too slow. The drive then stops and goes on
  where it left off, so the disc is still fine.
- **Checked on the way** is the error score of each stretch, if [Auto](tuning.md#auto) burned the
  disc or the burn [checked itself](tuning.md#burns-that-check-themselves). It comes from 16 MB at
  the end of each.

A burn that went smoothly can still give a bad disc. Only the tests afterwards tell. Both
matter: **Compare** shows whether everything is there today, and **Disc quality** shows how
much the drive had to correct to read it, so how much is left before it cannot.

## Test burn

There is a line for each speed, and a dot for the [error score](#the-error-score) of each stripe.
[Tuning](tuning.md#what-the-result-says) explains the rest.

## Warm-up test

There is a line for each of the six burns, all in the same place on the same disc. Orange ones
came after a rest, green ones right after other work, and purple ones after a rest and a
warm-up.

- **Warming up helps**: a cold drive leaves more errors, and a warm-up cures that.
- **Warming up does not help**: a cold drive leaves more errors, also after a warm-up. Burn
  something that does not matter first.
- **Warming up makes no difference**: this drive burns as well when it is cold.

Two burns of the same kind are never quite the same. A difference only counts if there is less
than a 5% chance that it is a coincidence.

## Drive check

**Works** means that the drive did it and the answer made sense. **Not tried** means that
something was missing, such as a disc, or a known command for that make of drive.

The line on error counts gives the averages at five places on the disc, and what one place
gave when it was read twice. The two should be close. If they are far apart, the counts
are not telling you about the disc.

## Benchmark

<img src="images/benchmark.png" width="75%" alt="The Benchmark screen: read speed across the disc and a plot of seek times">

- **Read speed** is in x and in MB/s. 1x is 1.385 MB/s for a DVD, 0.15 MB/s for a CD
  and 4.5 MB/s for a Blu-ray disc. Most drives turn the disc at a constant rate, so
  the speed rises towards the edge. Sudden dips are places the drive had trouble with.
- **Seek time** is how long it takes to move the laser and read one sector: to random
  places, across a third of the disc, and across all of it.
- **Burst rate** is how fast the drive sends data it already has in its cache. **Cache**
  is the most it could repeat without reading the disc again.
- **Spin up** is from standing still until the first sector is read. **Spin down** is
  how long the drive takes to say it has stopped.

## Surface

<img src="images/surface.png" width="75%" alt="The Surface screen: the disc as a grid of blocks, with slow and unreadable ones marked">

| | |
|---|---|
| Read normally | At about the same speed as the area around it |
| Slow | At less than 40% of that speed. The drive was struggling |
| Needed a retry | Failed at first, then read slowly |
| Unreadable | Failed every time |

## Compare

The same as Surface, and every sector is also compared with the image.

- **Identical**: every byte on the disc is what it should be.
- **Not the same**: some sectors have something else in them, could not be read, or are
  missing because the disc is too short. Burnish says how many, and which files they are in.

What is on the disc behind the end of the image does not count. A DVD+RW always has
something there.

## Copy

- **Complete**: everything could be read, so the image is the same as the disc.
- **Damaged**: some sectors could not be read, and the image has zeros in their place.

The SHA-256 checksum is the same for everyone who has the same image.
