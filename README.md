# PitGlyph

Nero DiscSpeed / Lite-On KProbe-style optical drive diagnostics for macOS —
read the glyphs in the pits, and judge the burn:
drive & media information, transfer-rate graphs, surface/read-error scans,
seek tests, erase/burn — through macOS's native SCSI task transport.

> Not affiliated with Nero AG or Lite-On. "DiscSpeed" and "KProbe" are
> trademarks of their respective owners; this project is an independent,
> clean-room reimplementation of the *workflow* for macOS.

## Why this exists

DiscSpeed (Windows) shows you how a burn actually performed: the transfer
curve, access times, and — on supported drives — PIE/PIF quality graphs.
On a Mac there was no equivalent: `drutil` is deprecated (and segfaults on
unsupported drives), Disk Utility dropped optical diagnostics, and
`growisofs`/`dvd+rw-format` often can't even open the raw device on modern
macOS. Meanwhile the hardware path that made the Windows tools possible —
raw MMC command pass-through, ASPI/SPTI — *does* have a macOS equivalent:
IOKit's `SCSITaskDeviceInterface`. This project builds the diagnostic
suite on top of it. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for
the full ASPI-vs-macOS layering and how PIE/PIF quality scans work.

## Requirements

- macOS (developed on 15.8.3, x86_64; Apple Silicon expected to work)
- Xcode Command Line Tools (`clang`, for the `macscsi` helper)
- Python 3.8+ (standard library only — no pip installs)
- This folder kept outside Desktop, Documents and Downloads. macOS restricts
  drive access for programs run from there
- Optional, for `erase`/`burn` backends: `cdrecord` (cdrtools) or
  `growisofs` (dvd+rw-tools), e.g. via MacPorts/Homebrew
- Optional fallback info source: `dvd+rw-mediainfo`

## Build

```sh
make            # builds build/macscsi (IOKit SCSITaskDeviceInterface helper)
make test       # unit tests, plus end-to-end tests on a simulated drive
make list       # smoke test: enumerate external drives
```

## Usage

Devices are given as a BSD name (`disk5`, `/dev/rdisk5`) or an IOKit
service selector (`IODVDServices/0`). Raw scans need the BSD name.

```sh
# What drives/discs are attached?
python3 src/pitglyph.py list

# Drive + media info panel (INQUIRY, profiles, disc info, DVD book type
# & manufacturer ID, format capacities, track info, capacity)
python3 src/pitglyph.py info disk5 --unmount

# Can this drive report PIE/PIF? If so, scan the first 100 MB, then the
# whole disc at 8x (the default is 4x). Produces an HTML report, CSV and JSON.
python3 src/pitglyph.py quality disk5 --unmount --probe-only
python3 src/pitglyph.py quality disk5 --unmount --mb 100
python3 src/pitglyph.py quality disk5 --unmount --speed 8

# DiscSpeed-style transfer-rate test + surface scan in one pass,
# verifying against the ISO you burned (hash compare included).
# Produces an HTML report with the speed curve and error map, plus CSV/JSON.
python3 src/pitglyph.py surface /dev/rdisk5 --unmount \
    --iso "/Volumes/Game Drive/DVD Work/THE_GREATEST_SHOWMAN_PAL_DVD.iso" \
    --out-dir .

# Access-time / seek test
python3 src/pitglyph.py seek /dev/rdisk5 --unmount

# Erase / burn (destructive; --yes required)
python3 src/pitglyph.py erase --type fast --yes
python3 src/pitglyph.py burn disk5 disc.iso --speed 4 --yes

# Regenerate a report from a previous scan CSV
python3 src/pitglyph.py report pitglyph-20261221-123800.csv --out report.html
```

Notes:

- Scans and most MMC commands need the volume **unmounted** first
  (exclusive device access). `--unmount` runs `diskutil unmountDisk`.
  The disc stays in the drive; macOS usually remounts it afterwards.
- Erase/burn default to the `cdrecord` backend talking over IOKit's
  `IODVDServices` transport, which — unlike the `/dev/rdiskN` block
  path — works as a normal user on current macOS. `--dvd-compat-growisofs`
  switches to `sudo growisofs -dvd-compat -dvd-compat` (DAO).
- `erase`, and `burn` through `cdrecord`, use the drive given by
  `--cdrecord-dev` (default `IODVDServices/0`) and ignore the disk name.
  Check that first if more than one optical drive is connected.
- `macscsi` can be used stand-alone to send any MMC command:

  ```sh
  build/macscsi --device disk5 --cdb 000000000000 --dir none   # TEST UNIT READY
  build/macscsi --device disk5 --cdb 120000002400 --alloc 36 \
      --data-out inquiry.bin                                   # INQUIRY
  ```

## Example output

[`examples/sample-transfer-report.html`](examples/sample-transfer-report.html)
— a real scan of a freshly burned DVD-RW (inner-hub region rising to
outer-edge CAV speeds, zero read errors).

## PIE/PIF quality graphs

`pitglyph quality` reads PI errors and PI failures from the drive itself, as
KProbe does. These counts are not part of MMC, so each chipset maker added its
own command. This tool uses the Lite-On one, which many other MediaTek-based
drives share. `--probe-only` checks whether a drive answers it.

**Status: tested against a simulated drive only.** No real drive has been
confirmed yet.

- **PI errors (PIE)** are errors that the first stage of DVD error correction
  fixed. The usual guideline is at most 280 in any 8 ECC blocks.
- **PI failures (PIF)** are rows that stage could not fix. The usual guideline
  is at most 4 in one ECC block.

Counts depend on the drive and read speed as well as the disc, so compare discs
on the same drive at the same speed.

[QPxTool](https://github.com/speed47/qpxtool) covers more chipsets and also
has macOS builds, which its maintainer marks as untested. It is a useful
cross-check. Details are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Roadmap

- [ ] Confirm the Lite-On/MediaTek PIE/PIF scan on real drives
- [ ] CD (C1/C2) and Blu-ray (LDC/BIS) scans, and Lite-On jitter
- [ ] Quality scans for other chipsets (BenQ, NEC/Optiarc, Pioneer, Plextor)
- [ ] Read-speed control during scans (retry-at-low-speed surface scan)
- [ ] SwiftUI app wrapping the CLI core
- [ ] DiscSpeed-style CD/DVD "file benchmark" and burst tests

## License

Licensed under the Apache License, Version 2.0 — see [LICENSE](LICENSE)
and [NOTICE](NOTICE). Contributions are accepted under the same terms;
see [CONTRIBUTING.md](CONTRIBUTING.md).
