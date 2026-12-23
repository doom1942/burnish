<p align="center"><img src="docs/images/icon.png" width="128" alt=""></p>
<h1 align="center">Pit Tools</h1>
<p align="center">Test optical drives and discs on a Mac.</p>
<p align="center">
<a href="https://github.com/doom1942/pitglyph/releases/latest"><img src="https://img.shields.io/github/v/release/doom1942/pitglyph?label=release" alt="Latest release"></a>
<a href="https://github.com/doom1942/pitglyph/actions/workflows/ci.yml"><img src="https://github.com/doom1942/pitglyph/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
<a href="LICENSE"><img src="https://img.shields.io/github/license/doom1942/pitglyph" alt="Licence: Apache-2.0"></a>
</p>

Pit Tools burns discs, shows how well a CD, DVD or Blu-ray disc was burned and how
healthy your drive is, with live graphs. If you used Nero DiscSpeed or KProbe on
Windows, this is that kind of tool for macOS.

![The Disc quality screen: graphs of PI errors, PI failures and read speed, a map of the disc, and a grade](docs/images/disc-quality.png)

## Download

**[Download Pit Tools](https://github.com/doom1942/pitglyph/releases/latest/download/PitTools.dmg)**
for macOS 13 or later, on Intel and Apple Silicon.

Open it and drag Pit Tools into Applications. The first time you open the app, macOS
says that Apple could not verify it, because Pit Tools is not signed with a paid Apple
certificate. To allow it:

1. Click **Done**, not Move to Trash.
2. Open System Settings, choose Privacy & Security, scroll down and click
   **Open Anyway**.

You only do this once.

You can also [build it yourself](CONTRIBUTING.md#building), which avoids the
question.

> **Pit Tools is new.** One real drive so far is known to report error counts, an ASUS
> SDRW-08D2S-U, and Pit Tools is tested against what it answered. The tests only read, so
> they cannot harm a disc. **Burn** is the one part that writes, and it asks first. Nobody
> has burned a disc with it on a real drive yet, so try a rewritable one first. If you try
> Pit Tools, please run **Drive check** and say how it went with **Help > Report This
> Drive**.

## What it does

- **Disc quality** counts the errors your drive corrects while it reads, grades the
  disc, and names the files on its weak spots. A quick scan takes a few minutes. Your
  drive has to report these counts, and [not all do](docs/drives.md). A few also measure
  jitter. With a blank disc, it shows how well the laser stays on it.
- **Benchmark** measures read speed across the disc, seek times, burst rate,
  spin-up and CPU load.
- **Surface** finds slow and unreadable areas, and can check every byte against the
  image you burned.
- **Burn** burns a disc image, shows the write speed as it goes, and then scans the disc
  to see how good it is. It also erases rewritable discs.
- **Disc info** shows what the disc and the drive say about themselves, including
  who made the disc.
- **Drive check** finds out what works with your drive.
- **Saved** keeps every result, and puts up to four scans on one graph.

Everything also runs from the [command line](docs/command-line.md).

<img src="docs/images/burn.png" width="49%" alt="The Burn screen: write speed across the disc and how full the drive's buffer was"> <img src="docs/images/surface.png" width="49%" alt="The Surface screen: the disc as a grid of blocks, with slow and unreadable ones marked">

<img src="docs/images/benchmark.png" width="49%" alt="The Benchmark screen: read speed across the disc and a plot of seek times"> <img src="docs/images/blank-disc.png" width="49%" alt="The Disc quality screen with a blank disc: graphs of tracking and focus errors">

*The pictures show made-up discs in a simulated drive.*

## Learn more

- [What the results mean](docs/results.md), and how discs are graded
- [Drives](docs/drives.md) that should work, and what has been tried
- [Troubleshooting](docs/troubleshooting.md)
- [How it works](docs/ARCHITECTURE.md), for developers
- [What changed](CHANGELOG.md) in each version

## Taking part

A report about your drive is the most useful thing you can send, and takes two
minutes: run Drive check, then choose **Help > Report This Drive**. Code is welcome
too. See
[CONTRIBUTING.md](CONTRIBUTING.md), and [SECURITY.md](SECURITY.md) for anything
that should stay private.

## Licence

[Apache-2.0](LICENSE). The download also contains Python, under
[its own licences](THIRD_PARTY_NOTICES.md).

Pit Tools is an independent project. It is not affiliated with Nero AG or Lite-On.
DiscSpeed and KProbe are trademarks of their owners.
