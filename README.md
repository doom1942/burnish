# PitGlyph

A Mac app for testing optical drives and discs, in the spirit of Nero DiscSpeed
and Lite-On KProbe: read speed, seek times, surface scans, disc details, and
error counts from drives that report them.

> Not affiliated with Nero AG or Lite-On. "DiscSpeed" and "KProbe" are
> trademarks of their respective owners. This project is an independent
> reimplementation of the *workflow* for macOS.

![The disc quality screen: graphs of PI errors, PI failures and read speed, with a map of the disc and a grade](docs/disc-quality.png)

*The pictures here show made-up discs in a simulated drive.*

## Why this exists

On Windows, DiscSpeed and KProbe send commands straight to the drive through
ASPI or SPTI. macOS has its own way to do that, Apple's public
`SCSITaskLib`, and PitGlyph is built on it. Nothing had to be reverse
engineered to reach the drive.
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) explains how it works.

## Getting started

You need Apple's Command Line Tools: `xcode-select --install`. Keep this folder
outside Desktop, Documents and Downloads, because macOS restricts drive access
for programs run from there.

```sh
git clone https://github.com/doom1942/pitglyph.git
cd pitglyph
make app
open build/PitGlyph.app
```

Drag the app to Applications to keep it. It needs macOS 13 or later.

Everything also works from the command line, without the app:

```sh
make
python3 src/pitglyph.py list
python3 src/pitglyph.py quality --unmount --probe-only
```

## What it does

| Test | In the app | Command | Needs |
|---|---|---|---|
| Read speed, seek times, burst rate, spin-up, CPU load | Benchmark | `benchmark` | any drive |
| Error counts with a grade: PIE/PIF, C1/C2, LDC/BIS | Disc quality | `quality` | a drive that answers the Lite-On/MediaTek command |
| Slow and unreadable areas, with a check against an image | Surface | `surface` | any drive |
| Drive and disc details | Disc info | `info` | any drive |
| Compare two to four scans | Saved | `compare` | saved scans |
| Erase, burn, simulated writes | | `erase`, `burn`, `writetest` | `cdrecord` |

**Error counts have only been tested on a simulated drive so far.** Whether a
particular drive reports them takes a few seconds to find out: press Start on
Disc quality, or run `quality --probe-only`. The
[support matrix](docs/ARCHITECTURE.md#what-has-been-tested) lists what has been
tried on real hardware.

Tests unmount the disc first. It stays in the drive, and macOS usually mounts it
again afterwards.

![The benchmark screen: read speed across the disc and a plot of seek times](docs/benchmark.png)

![The surface screen: the disc as a grid of blocks, with slow and unreadable ones marked](docs/surface.png)

## The command line

If one drive is connected you never have to name it. With more, add the disc's
name, such as `disk5`. PitGlyph refuses to guess.

```sh
# The drive, its features, and everything the disc says about itself
python3 src/pitglyph.py info --unmount --timing

# Error counts across the whole disc, with graphs, a disc map and a grade
python3 src/pitglyph.py quality --unmount
python3 src/pitglyph.py quality --unmount --speed 8 --mb 500

# Transfer rate, 1,400 seeks, burst rate, spin-up and CPU load
python3 src/pitglyph.py benchmark --unmount

# Slow and unreadable areas. Bad ones are read again slowly. The image check
# compares every byte with the file you burned
python3 src/pitglyph.py surface --unmount --iso disc.iso

# Two scans on one graph, with the differences
python3 src/pitglyph.py compare first.json second.json

# These change the disc, so they need --yes, and cdrecord (brew install cdrtools)
python3 src/pitglyph.py erase --type quick --yes
python3 src/pitglyph.py burn disc.iso --speed 4 --yes
```

Tests save a web page with graphs, the readings as CSV, and a summary as JSON.
`--out-dir` says where. Ctrl-C stops a test and saves what there is so far.
`python3 src/pitglyph.py <command> --help` lists every option. Only Python's
standard library is needed.

Erasing and burning refuse to run while a second drive is connected, because
`cdrecord` has no reliable way to say which drive is meant.

The helper sends any MMC command:

```sh
build/macscsi --list
build/macscsi --device disk5 --cdb 000000000000 --dir none     # TEST UNIT READY
build/macscsi --device disk5 --cdb 120000002400 --alloc 36     # INQUIRY
```

## Reading the error counts

- **PI errors** (DVD) are errors the first stage of correction fixed. The usual
  guideline is at most 280 in 8 ECC blocks.
- **PI failures** (DVD) are rows that stage could not fix. The usual guideline is
  at most 4 in one ECC block.
- **C1 and C2** (CD) are the same idea. The guideline is at most 220 C1 errors a
  second, and no C2 errors.

The counts depend on the drive and the read speed as well as the disc, so
compare discs on the same drive at the same speed. The
[grades](docs/ARCHITECTURE.md#grades) are PitGlyph's own.

[QPxTool](https://github.com/speed47/qpxtool) covers more chipsets and also has
macOS builds, which its maintainer marks as untested. It is a useful
cross-check.

## Examples

[`examples/sample-transfer-report.html`](examples/sample-transfer-report.html)
is a real scan of a freshly burned DVD-RW, made with version 0.1.

## Development

No hardware is needed. `make test` runs the tools against a simulated drive, and
`make app-test` does the same with the app, saving a picture of every screen to
`build/tour`. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

Licensed under the Apache License, Version 2.0. See [LICENSE](LICENSE) and
[NOTICE](NOTICE). Contributions are accepted under the same terms.
