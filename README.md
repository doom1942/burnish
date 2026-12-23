<p align="center"><img src="docs/images/icon.png" width="128" alt=""></p>
<h1 align="center">Burnish</h1>
<p align="center">Burn discs on a Mac, and see how well they were burned.</p>
<p align="center">
<a href="https://github.com/doom1942/pitglyph/releases/latest"><img src="https://img.shields.io/github/v/release/doom1942/pitglyph?label=release" alt="Latest release"></a>
<a href="https://github.com/doom1942/pitglyph/actions/workflows/ci.yml"><img src="https://github.com/doom1942/pitglyph/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
<a href="LICENSE"><img src="https://img.shields.io/github/license/doom1942/pitglyph" alt="Licence: Apache-2.0"></a>
</p>

If you used ImgBurn, Nero DiscSpeed or KProbe on Windows, this is that kind of tool for
macOS. It has three parts:

- **PitBurn** burns disc images, or your own files and folders. It also copies discs to
  images, and compares a disc with an image.
- **PitGlyph** tests discs and drives, with live graphs. It can count the errors on a
  disc, which shows how well it was burned.
- **PitForge** finds out how your drive burns a kind of disc best, and PitBurn then does it
  that way. What people find goes into [a database](docs/database.md) that everyone shares.

Burn a disc, and Burnish goes on to compare every byte and to count the errors by itself.

![The Disc quality screen: graphs of PI errors, PI failures and read speed, a map of the disc, and a grade](docs/images/disc-quality.png)

## Download

**[Download Burnish](https://github.com/doom1942/pitglyph/releases/latest/download/Burnish.dmg)**
for macOS 13 or later, on Intel and Apple Silicon.

Open it and drag Burnish into Applications. The first time you open the app, macOS
says that Apple could not verify it, because Burnish is not signed with a paid Apple
certificate. To allow it:

1. Click **Done**, not Move to Trash.
2. Open System Settings, choose Privacy & Security, scroll down and click
   **Open Anyway**.

You only do this once.

You can also [build it yourself](CONTRIBUTING.md#building), which avoids the
question.

> **Burnish is new.** It is tested on a simulated drive, and one real one is known to work
> for error counts, an ASUS SDRW-08D2S-U. The commands that PitBurn sends have burned a
> DVD-RW and a DVD+R on that drive, but they were sent by another program. Nobody has
> reported a disc burned with the app itself yet, so **try a rewritable disc first**. The
> tests in PitGlyph only read, so they cannot harm a disc. If you try Burnish, please run
> **Drive check** and share what it says with **Help > Report This Drive**.

## What it does

### PitBurn

- **Burn** puts an image, or files and folders, on a CD, DVD-R, DVD+R or rewritable disc,
  also with two layers. A folder with a `VIDEO_TS` in it becomes a DVD that players can
  play. You see whether it fits before you start, and the write speed and the drive's buffer
  as it goes. Then it compares the disc and scans it.
- It burns each kind of disc in **the best way that is known**, from your own test burns or
  from those that others have shared. That can be a recipe, with another speed for each part
  of the disc.
- It can **warm the drive up** before a burn, and **check itself on the way**: count the errors
  every 400 MB, and go on slower if there are too many (DVD+R and DVD+RW).
- **Advanced settings**: speed, number of copies, book type, setting the laser first,
  underrun protection, a test run with the laser on low, where the second layer starts, and
  the hidden burn switches of some drives.
- **Copy** makes an image of a data disc, and reads bad places again slowly.
- **Compare** checks every byte of a disc against an image, and names the files that are
  not the same.
- It also erases rewritable discs, and makes a disc image out of files and folders.

### PitGlyph

- **Disc quality** counts the errors your drive corrects while it reads, grades the
  disc, and names the files on its weak spots. A quick scan takes a few minutes. Your
  drive has to report these counts, and [not all do](docs/drives.md). A few also measure
  jitter. With a blank disc, it shows how well the laser stays on it.
- **Benchmark** measures read speed across the disc, seek times, burst rate,
  spin-up and CPU load.
- **Surface** finds slow and unreadable areas.
- **Disc info** shows what the disc and the drive say about themselves, including
  who made the disc.
- **Drive check** finds out what works with your drive.

### PitForge

- **Test burn** fills one disc with stripes at different speeds, counts the errors in each,
  and says which speed suits this kind of disc. If the middle and the edge like different
  ones, it makes a recipe. Burn goes by it from then on.
- **Warm-up test** finds out whether your drive burns better once it is warm.
- **Best settings** lists what is known about each kind of disc in your drive.
- **Disc database** shows what everyone has found about discs and drives. Press **Share** on a
  result to add yours.
- **AutoStrategy** is for three Plextor drives that work out write strategies of their own. It
  lists them, turns them on and off, and has the drive make new ones.

**Results** keeps everything, and puts up to four scans on one graph. All of it also runs
from the [command line](docs/command-line.md).

<img src="docs/images/burn-files.png" width="49%" alt="The Burn screen before a burn: a list of files, how much of the disc they take, and the settings"> <img src="docs/images/burn.png" width="49%" alt="The Burn screen after a burn: write speed across the disc, how full the drive's buffer was, and what the tests said">

<img src="docs/images/test-burn.png" width="49%" alt="The Test burn screen: stripes on the disc at four speeds, a graph of the error score of each, and the recipe that comes of it"> <img src="docs/images/warm-up-test.png" width="49%" alt="The Warm-up test screen: the error scores of six burns, two of them with the drive cold">

*The pictures show made-up discs in a simulated drive.*

## Learn more

- [Burning](docs/burning.md): what each setting does, and how to get a good disc
- [Tuning](docs/tuning.md): test burns, recipes, warming up, and hidden switches
- [The disc database](docs/database.md): what is shared, and what Burnish does with it
- [What the results mean](docs/results.md), and how discs are graded
- [Drives](docs/drives.md) that should work, and what has been tried
- [Troubleshooting](docs/troubleshooting.md)
- [How it works](docs/ARCHITECTURE.md), for developers
- [What changed](CHANGELOG.md) in each version

## Taking part

What you find out helps everyone with the same drive or the same discs. Press **Share** on a
test burn, a burn or a drive check. The form that opens is already filled in, and
[a program does the rest](docs/database.md). A drive check only takes two minutes, and is the
most useful one to begin with.

Code is welcome too. See [CONTRIBUTING.md](CONTRIBUTING.md), and [SECURITY.md](SECURITY.md)
for anything that should stay private.

## Licence

[Apache-2.0](LICENSE). The download also contains Python, under
[its own licences](THIRD_PARTY_NOTICES.md).

Burnish was called PitGlyph until version 0.8.0, and then Pit Tools until 0.10.0. It is an
independent project, and is not affiliated with ImgBurn, Nero AG or Lite-On. DiscSpeed and
KProbe are trademarks of their owners.
