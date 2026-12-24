<p align="center"><img src="docs/images/icon.png" width="128" alt=""></p>
<h1 align="center">Burnish</h1>
<p align="center">Burns every disc a little better than the last one. For Mac.</p>
<p align="center">
<a href="https://github.com/doom1942/pitglyph/releases/latest"><img src="https://img.shields.io/github/v/release/doom1942/pitglyph?label=release" alt="Latest release"></a>
<a href="https://github.com/doom1942/pitglyph/actions/workflows/ci.yml"><img src="https://github.com/doom1942/pitglyph/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
<a href="LICENSE"><img src="https://img.shields.io/github/license/doom1942/pitglyph" alt="Licence: Apache-2.0"></a>
</p>

Drop a film, a disc image or a folder on the window. Burnish finds the best way to burn it on your
drive, compares every byte, and counts the errors on the new disc. What it learns from that goes
into the next one.

![A burned DVD+R fills the window. A line across it shows its errors, next to that of the disc before it. Next to the disc it says "Your best one yet"](docs/images/burned.png)

## How it goes

1. **Get to know your drive.** The first time, put in a DVD-RW if you have one, and press Start.
   Burnish burns it in a few ways, and sees how your drive does it best. That takes about 50
   minutes, and you can use the disc again.
2. **Put in a blank disc, drop something on it, and press Burn.** You can walk away.
3. **See how good it is.** Every disc gets one number: 0 is perfect, and 100 is about as much as a
   player should have to cope with.

It only measures, so there is no artificial intelligence in it, and it needs no account.
[How Auto works](docs/tuning.md#auto), and what to expect.

<img src="docs/images/set-up.png" width="49%" alt="A DVD-RW with rings burned at three speeds. Next to it, the steps of getting to know a drive"> <img src="docs/images/all-discs.png" width="49%" alt="Seven discs, each at the height of its error score. The later ones are lower">

Put in a disc that is already burned, and Burnish counts its errors and says whether to copy it soon.

<img src="docs/images/copy-soon.png" width="75%" alt="An old DVD+R with orange rings where it has too many errors. Next to it, it says Copy this one soon">

## Simple or advanced

What you see first is the **simple** view: the disc, what is happening to it, and one or two buttons.
The **advanced** view shows the same burn with live graphs of the speed, the errors and the drive's
buffer, and has every tool in a sidebar. Switch between them at the top of the window whenever you
like, also while a disc is being burned.

![The advanced view during a burn. Three graphs show the write speed, the errors next to those of the last disc, and the drive's buffer. Next to them are the plan and the reasons for it](docs/images/advanced.png)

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
> **Drive > Drive Check** and share what it says with **Help > Report This Drive**.

## The tools

If you used ImgBurn, Nero DiscSpeed or KProbe on Windows, everything that they do is in the advanced
view. The tools are in three parts, and all of them also run from the
[command line](docs/command-line.md).

<img src="docs/images/disc-quality.png" width="49%" alt="The Disc quality screen: graphs of PI errors, PI failures and read speed, the disc, and a grade"> <img src="docs/images/test-burn.png" width="49%" alt="The Test burn screen: stripes on the disc at four speeds, a graph of the error score of each, and the recipe that comes of it">

### PitBurn

- **Burn by hand** lets you choose everything: speed, number of copies, book type, setting the laser
  first, underrun protection, a test run with the laser on low, where the second layer starts, and
  the hidden burn switches of some drives. You see the write speed and the drive's buffer as it goes.
- It burns CD, DVD-R, DVD+R and rewritable discs, also with two layers. A folder with a `VIDEO_TS`
  in it becomes a DVD that players can play.
- It copies discs to images, compares a disc with an image byte by byte, erases rewritable discs, and
  makes a disc image out of files and folders.

### PitGlyph

- **Disc quality** counts the errors your drive corrects while it reads, grades the disc, and names
  the files on its weak spots. Your drive has to report these counts, and
  [not all do](docs/drives.md). A few also measure jitter. With a blank disc, it shows how well the
  laser stays on it.
- **Read speed** measures it across the disc, with seek times, burst rate, spin-up and CPU load.
- **Surface** finds slow and unreadable areas.
- **Disc info** shows what the disc and the drive say about themselves, including who made the disc.
- **Drive check** finds out what works with your drive.

### PitForge

- **Test burn** fills one disc with stripes at different speeds, counts the errors in each, and says
  which speed suits this kind of disc. If the middle and the edge like different ones, it makes a
  recipe.
- **Warm-up test** finds out whether your drive burns better once it is warm.
- **Best settings** lists what is known about each kind of disc in your drive.
- **Disc database** shows [what everyone has found](docs/database.md) about discs and drives.
- **AutoStrategy** is for three Plextor drives that work out write strategies of their own.

**Results** keeps everything, and puts up to four scans on one graph.

*The pictures show made-up discs in a simulated drive.*

## Learn more

- [Burning](docs/burning.md): the easy way, every setting, and how to get a good disc
- [Tuning](docs/tuning.md): how Auto learns, test burns, recipes, warming up, and hidden switches
- [The disc database](docs/database.md): what everyone's discs have shown, what is shared, and how
  the best way is found
- [What the results mean](docs/results.md), and how discs are graded
- [Drives](docs/drives.md) that should work, and what has been tried
- [Troubleshooting](docs/troubleshooting.md)
- [How it works](docs/ARCHITECTURE.md), for developers
- [What changed](CHANGELOG.md) in each version

## Taking part

Your discs can help everyone with the same drive, and theirs can help you. Burnish asks once whether
it may [share your results](docs/database.md) automatically. They say how a kind of disc was burned in
your drive and how good it is, but not what is on it or who you are. A drive check is just as useful,
and only takes two minutes.

Code is welcome too. See [CONTRIBUTING.md](CONTRIBUTING.md), and [SECURITY.md](SECURITY.md)
for anything that should stay private.

## Licence

[Apache-2.0](LICENSE). The download also contains Python, under
[its own licences](THIRD_PARTY_NOTICES.md).

Burnish was called PitGlyph until version 0.8.0, and then Pit Tools until 0.10.0. It is an
independent project, and is not affiliated with ImgBurn, Nero AG or Lite-On. DiscSpeed and
KProbe are trademarks of their owners.
