# Contributing

## Without writing code

**Report your drive.** Put in a disc, choose Drive > Drive Check and press Start, then choose
Help > Report This Drive. It fills in the form for you, and a program adds it to
[the disc database](docs/database.md). Drives that do not work are as useful to know about as
those that do.

**Share what you find.** Say yes when Burnish asks, or turn on Share Results Automatically in the
Burnish menu.

**Report a problem** with Help > Report a Problem.

## Building

You need Apple's Command Line Tools: `xcode-select --install`. Keep the folder outside
Desktop, Documents and Downloads, because macOS restricts drive access for programs
run from there.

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
| `make app-test` | Everything in the app. Saves a picture of each screen to `build/tour` and `build/tour-disc` |
| `make lint` | Style checks. First run `python3 -m pip install -r requirements-dev.txt` |

No drive is needed. The tests use a simulated one, which can also be scratched, empty
or unplugged: see the top of `tests/fake_drive.c`. `tests/replies` holds what real
drives answered. With `brew install cdrtools`, the tests also let `cdrecord` burn
simulated discs.

[How it works](docs/ARCHITECTURE.md) explains the parts.

## Pull requests

- For anything big, open an issue first, so that you do not work for nothing.
- Keep each one about one thing, and add a test.
- Add a line to `CHANGELOG.md` if people will notice the change.
- The checks have to pass before it can be merged. They also build a disk image, which
  you can download from the run to try the change.

## Rules

- **Standard library only** for the Python code. The app and the helper use only what
  comes with macOS.
- **The app does not measure or judge.** That belongs in the Python code, so that the
  app and the command line always agree.
- **Do not copy code from GPL projects** such as QPxTool, cdrtools or redumper. Reading
  them to learn how a drive behaves is fine. Say so where you did.
- **Be honest about hardware.** Say which drive and firmware something was tested on, or
  that it was only the simulated one.
- **Anything that can change a disc needs `--yes`**, and a button in the app that says so. If there
  is something on the disc, the app has to ask once more. It must be sure which drive it is for.
- New source files start with the licence header that the others have.

By contributing you agree to license your work under [Apache-2.0](LICENSE), and confirm
that you have the right to.

Please read the [code of conduct](CODE_OF_CONDUCT.md).
