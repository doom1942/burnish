# Contributing

You don't have to write any code to be a big help.

**Tell me about your drive.** Put in a disc, go to **Your drive > Check** and press Start, then choose **Help > Report
This Drive**. It fills in the form for you, and it goes into [the disc database](docs/database.md). I want to hear about
drives that don't work just as much as about ones that do.

**Share your results.** Say yes when Burnish asks, or turn on **Share Results Automatically** in the Burnish menu.

**Tell me what's broken**, with **Help > Report a Problem**.

## Building it

You need Apple's Command Line Tools: `xcode-select --install`. Don't put the folder on your Desktop, in Documents or in
Downloads, because macOS won't let programs in there near a drive.

```sh
git clone https://github.com/doom1942/pitglyph.git
cd pitglyph
make app
open "build/Burnish.app"
```

| Command | |
|---|---|
| `make` | The helper, which is all the command line needs |
| `make app` | The app for this Mac |
| `make test` | Tests for the tools |
| `make app-test` | Tries everything in the app, and saves a picture of each screen to `build/tour` and `build/tour-disc` |
| `make lint` | Style checks. Run `python3 -m pip install -r requirements-dev.txt` first |

You don't need a drive. The tests bring their own, a simulated one that can also be scratched, empty, unplugged or in a
bad mood. The top of `tests/fake_drive.c` says how. `tests/replies` has what real drives answered. If you
`brew install cdrtools`, the tests also have `cdrecord` burn simulated discs, to keep the simulation honest.

[How it works](docs/ARCHITECTURE.md) shows you around the code.

## Pull requests

- For anything big, open an issue first. I'd hate for you to work on something that can't go in.
- One thing at a time, please, with a test.
- If people will notice the change, add a line to `CHANGELOG.md`.
- The checks have to pass. They build a disk image too, so you can download your change from the run and try it.

## A few rules

- **Only the standard library** in the Python code. The app and the helper only use what comes with macOS.
- **The app doesn't measure or judge anything.** The Python code does that, so that the app and the command line always
  say the same.
- **No code from GPL projects** such as QPxTool, cdrtools or redumper. Do read them to learn how a drive behaves, and say
  where you learned it. But write your own.
- **Be honest about hardware.** Say which drive and firmware you tried something on, or that it was only the simulated
  one.
- **Anything that can change a disc needs `--yes`**, and in the app a button that says so. If there's something on the
  disc, the app has to ask again. And it has to be sure which drive it's talking to.
- Start new source files with the same licence header as the others.

By contributing you agree to license your work under [Apache-2.0](LICENSE), and confirm that you have the right to.

There's a [code of conduct](CODE_OF_CONDUCT.md) as well. It's short.
