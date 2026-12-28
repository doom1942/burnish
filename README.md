<p align="center"><img src="docs/images/icon.png" width="128" alt=""></p>
<h1 align="center">Burnish</h1>
<p align="center">A disc burner for the Mac that checks its own work.</p>
<p align="center">
<a href="https://github.com/doom1942/burnish/releases/latest"><img src="https://img.shields.io/github/v/release/doom1942/burnish?label=release" alt="Latest release"></a>
<a href="https://github.com/doom1942/burnish/actions/workflows/ci.yml"><img src="https://github.com/doom1942/burnish/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
<a href="LICENSE"><img src="https://img.shields.io/github/license/doom1942/burnish" alt="Licence: Apache-2.0"></a>
</p>

I wanted Nero DiscSpeed and KProbe on my Mac, and neither was ever made for one. So I started writing
my own: a small tool that asks a DVD drive how many errors it has to correct while it reads a disc.

Then I scanned one of my DVDs, and it had nearly twice the errors it should. That's when this turned
into a burner. Most of the work since has gone into one question: how do you get the best possible
disc out of the drive you've already got?

![A burned DVD+R fills the window. A line across it shows its errors, next to that of the disc before it. Next to the disc it says "Your best one yet"](docs/images/burned.png)

## What it does

Drop a film, a disc image or a folder on the window and press **Burn**. Burnish burns the disc,
compares every byte with the original, counts the errors and gives the disc a score. 0 is perfect.
100 is about as much as a player should have to put up with.

Then it remembers what worked. It burns a DVD+R in parts, at different speeds, and checks each part
before it carries on, so even your first disc teaches it something. The next one starts from there.
There's no AI involved. It just counts errors and does more of whatever left fewer of them.

It's handy for old discs too. Put one in, and a few minutes later you know whether it's fine or
whether you should copy it while you still can.

<img src="docs/images/copy-soon.png" width="75%" alt="An old DVD+R with orange rings where it has too many errors. Next to it, it says Copy this one soon">

## Getting to know your drive

No two drives burn alike, so Burnish starts by finding out what yours is like.

- **With a DVD-RW or DVD+RW**, it tries every speed, counts the errors, and checks whether the drive does
  better once it's warm. That's about an hour on its own, once, and you get the disc back.
- **Does your drive have SmartBurn, HyperTuning and the like?** Drives made by Lite-On do, and Lite-On never
  said much about them. If you've heard of them, it's probably from ImgBurn. Burnish asks the drive which
  ones it has. Then it burns the same disc again and again with those on and off, and tells you which of
  them leave fewer errors. That takes 40 minutes more.
- **With your first blank DVD+R**, it finds out which of them is which. It flips them one by one and
  watches what changes. HyperTuning makes the drive take longer to set its laser. OverSpeed makes it offer
  a faster speed. The whole thing takes about five minutes, and the disc is still blank at the end.

![The drive's own page. HyperTuning, Online HyperTuning and OverSpeed each have a tick, and a graph shows how long the drive took to set its laser with each of them on](docs/images/your-drive.png)

You can skip both. Then it learns as it goes, and the first few discs just won't be your best.

## Get it

**[Download Burnish](https://github.com/doom1942/burnish/releases/latest/download/Burnish.dmg)**.
It needs macOS 13 or later, and runs on Intel and Apple Silicon.

The first time you open it, macOS will say it couldn't verify the app. That's because I haven't paid
Apple for a certificate. Click **Done** (not Move to Trash), then go to System Settings > Privacy &
Security, scroll down and click **Open Anyway**. You only have to do that once. If you'd rather not,
you can [build it yourself](CONTRIBUTING.md#building-it).

> [!WARNING]
> **This is new, so start with a rewritable disc.** I've only got one drive to test on, an ASUS
> SDRW-08D2S-U. Burnish has counted errors with it, and erased and burned a DVD-RW. The only DVD+R so far
> came from an earlier script of mine, with the same commands. Anything that only reads can't hurt a disc.
>
> If you try it, please run **Your drive > Check** and send me what it says. It takes two minutes, and
> it's the most useful thing you can do for this project.

## If you like buttons

The window you see first is the **simple** one: a disc, what's happening to it, and one or two things
to press. Flip the switch at the top to **Advanced** and you get the same burn with live graphs, plus
every tool in a sidebar. You can switch in the middle of a burn.

![The advanced view during a burn. Three graphs show the write speed, the errors next to those of the last disc, and the drive's buffer. Next to them are the plan and the reasons for it](docs/images/advanced.png)

If you know ImgBurn, DiscSpeed or KProbe, you'll find your way around:

- **PitBurn** burns, copies, compares and erases discs, and makes images. You can set the speed, book
  type, layer break, number of copies and the rest by hand.
- **PitGlyph** tests them. PI errors and failures, C1 and C2, jitter on the few drives that measure it,
  read speed, seek times, a surface scan, and a look at single sectors. It puts each scan next to the
  last one of that kind and tells you which disc came out better.
- **PitForge** tunes. Test burns that compare speeds on one disc, a warm-up test, and write strategies
  if you own one of the three Plextors that make their own.
- **Your drive** has every setting it will own up to, its DVD region, and a check of what works.

All of it runs from the [command line](docs/command-line.md) too.

<img src="docs/images/disc-quality.png" width="49%" alt="The Disc quality screen: graphs of PI errors and PI failures, with a white line for the disc before this one. Next to them are the disc, a grade, how it was burned, and that it is better"> <img src="docs/images/test-burn.png" width="49%" alt="The Test burn screen: stripes on the disc at four speeds, a graph of the error score of each, and the recipe that comes of it">

*The pictures are of made-up discs in a simulated drive.*

## Your discs can help someone else

If somebody with the same drive has burned the same kind of disc, why start from nothing? Sign in with
GitHub, and your first disc starts from [what everyone else has found](docs/database.md). In return, Burnish
shares how each of yours was burned and how it turned out, but never what's on it. You don't have to believe
anybody, either: Burnish checks it on your drive, and counts how many people got the same.

You don't have to sign in. Without it, Burnish finds everything out by itself.

## More

- [Burning](docs/burning.md), from dropping a file on the window to setting everything by hand
- [Tuning](docs/tuning.md): how it learns, HyperTuning, recipes, and warming a drive up
- [What the results mean](docs/results.md)
- [Which drives work](docs/drives.md), and how well
- [Troubleshooting](docs/troubleshooting.md)
- [How it works inside](docs/ARCHITECTURE.md), if you want to change it
- [What's new](CHANGELOG.md)

Bug reports, odd drives and pull requests are all welcome. [CONTRIBUTING.md](CONTRIBUTING.md) tells
you how, and [SECURITY.md](SECURITY.md) is for anything you'd rather tell me in private.

Burnish is free under the [Apache-2.0 licence](LICENSE), and the download has Python in it under
[its own](THIRD_PARTY_NOTICES.md). It used to be called PitGlyph, and then Pit Tools, in case you've
come across either. It has nothing to do with ImgBurn, Nero or Lite-On, whose names belong to them.
