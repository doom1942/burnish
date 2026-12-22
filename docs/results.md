# What the results mean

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
are PitGlyph's own. A disc gets the best grade for which both of its numbers qualify.

**Bad** means the drive could not read or correct the disc somewhere, whatever the
counts are.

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

## Drive check

**Works** means that the drive did it and the answer made sense. **Not tried** means that
something was missing, such as a disc, or a known command for that make of drive.

The line on error counts gives the averages at five places on the disc, and what one place
gave when it was read twice. The two should be close. If they are far apart, the counts
are not telling you about the disc.

## Benchmark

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

| | |
|---|---|
| Read normally | At about the same speed as the area around it |
| Slow | At less than 40% of that speed. The drive was struggling |
| Needed a retry | Failed at first, then read slowly |
| Unreadable | Failed every time |

The image check compares the disc with the file you burned. It has to match in every
byte.
