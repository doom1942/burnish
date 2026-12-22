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
the full ASPI-vs-macOS layering and an honest discussion of which
DiscSpeed features (chipset PIE/PIF quality scans) are and aren't
reproducible on a given drive.

## Requirements

- macOS (developed on 15.8.3, x86_64; Apple Silicon expected to work)
- Xcode Command Line Tools (`clang`, for the `macscsi` helper)
- Python 3.8+ (standard library only — no pip installs)
- Optional, for `erase`/`burn` backends: `cdrecord` (cdrtools) or
  `growisofs` (dvd+rw-tools), e.g. via MacPorts/Homebrew
- Optional fallback info source: `dvd+rw-mediainfo`

## Build

```sh
make            # builds build/macscsi (IOKit SCSITaskDeviceInterface helper)
make test       # unit tests (parsers, device names, report generation)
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

# Chipset detection + quality-scan capability probe
python3 src/pitglyph.py quality IODVDServices/0

# DiscSpeed-style transfer-rate test + surface scan in one pass,
# verifying against the ISO you burned (hash compare included).
# Produces an HTML report with the speed curve and error map, plus CSV/JSON.
python3 src/pitglyph.py surface /dev/rdisk5 --unmount \
    --iso "/Volumes/Game Drive/DVD Work/THE_GREATEST_SHOWMAN_PAL_DVD.iso" \
    --out-dir .

# Access-time / seek test
python3 src/pitglyph.py seek /dev/rdisk5 --unmount

# Erase / burn (destructive; --yes required)
python3 src/pitglyph.py erase disk5 --type fast --yes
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
- `macscsi` can be used stand-alone to send any MMC command:

  ```sh
  build/macscsi --device disk5 --cdb 25252525252525252525 \
      --alloc 0 --dir none                      # TEST UNIT READY-ish example
  build/macscsi --device disk5 --cdb 12000000002400 \
      --alloc 36 --dir in --data-out inquiry.bin
  ```

## Example output

[`examples/sample-transfer-report.html`](examples/sample-transfer-report.html)
— a real scan of a freshly burned DVD-RW (inner-hub region rising to
outer-edge CAV speeds, zero read errors).

## What about PIE/PIF quality graphs?

Those numbers are not standard MMC: Lite-On, Pioneer and BenQ drives
expose them through proprietary vendor commands, usually only on specific
internal ATAPI models, and USB bridges frequently block them. `pitglyph
quality` detects the chipset family and probes the transport; where a
drive/bridge does answer vendor commands, the extension point is a
per-chipset driver issuing CDBs through the same `macscsi` helper.
Until then, the transfer curve + surface scan are the honest
media/burner health metrics available on macOS. Details in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Roadmap

- [ ] Per-chipset quality-scan drivers (Lite-On / Pioneer / BenQ) behind
      the probe framework, gated on empirical vendor-CDB support
- [ ] Read-speed control during scans (retry-at-low-speed surface scan)
- [ ] SwiftUI app wrapping the CLI core
- [ ] DiscSpeed-style CD/DVD "file benchmark" and burst tests

## License

Licensed under the Apache License, Version 2.0 — see [LICENSE](LICENSE)
and [NOTICE](NOTICE). Contributions are accepted under the same terms;
see [CONTRIBUTING.md](CONTRIBUTING.md).
