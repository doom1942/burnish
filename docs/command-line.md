# The command line

The app contains the `pittools` command. To use it from anywhere:

```sh
sudo ln -s "/Applications/Pit Tools.app/Contents/Resources/bin/pittools" /usr/local/bin/pittools
```

From a copy of the source, run `make` once, then use
`python3 src/pittools.py` in place of `pittools`.

## Which drive

If one drive is connected you never have to name it. With more, add the name of the
disc, such as `disk5`. `pittools list` shows them. Pit Tools refuses to guess.

macOS holds on to a disc while it is mounted. `--unmount` takes it away first. The
disc stays in the drive, and macOS usually mounts it again afterwards.

## Tests

None of these change the disc.

| Command | What it does |
|---|---|
| `list` | Drives, and the discs in them |
| `info` | What the drive and the disc say about themselves. `--timing` adds spin-up and spin-down. `--shared` leaves the disc mounted, and leaves some details out |
| `check` | What works with this drive. Tries everything briefly, in one to two minutes |
| `quality` | Error counts across the disc, with a grade. Jitter too, if the drive can measure it. With a blank disc, how well the laser stays on it |
| `benchmark` | Spin-up, burst rate, read speed and seek times in one go |
| `transfer`, `seek`, `burst`, `spin` | The parts of the benchmark on their own |
| `surface` | Slow and unreadable areas |
| `image` | What is in a disc image, and whether it can be burned |

```sh
pittools info --unmount
pittools check --unmount
pittools quality --unmount
pittools quality --unmount --quick                # 360 places, in a few minutes
pittools quality --unmount --speed 8 --mb 500     # at 8x, the first 500 MB only
pittools quality --unmount --probe-only           # can this drive do it at all?
pittools surface --unmount --iso disc.iso         # check against the image you burned
```

Each test saves a web page with graphs, the readings as CSV, and a summary as JSON.
`--out-dir` says where. Ctrl-C stops a test and saves what there is so far.

If `quality` or `surface` finds bad spots, it lists the files that are on them.

`pittools <command> --help` lists every option.

The JSON file from `check` also holds each command and what the drive answered, which is
what a developer needs to find out why something fails. The drive's serial number and the
contents of the disc are left out.

`check --untested` also asks Lite-On drives for jitter, with a command that another
program uses and nobody has confirmed. If the drive hangs, unplug it and plug it in again.

## Saved results

```sh
pittools compare first.json second.json     # up to four scans on one graph
pittools show scan.json                     # a summary
pittools report scan.json                   # draw the web page again
```

## Erasing and burning

These change the disc, so they need `--yes`.

```sh
pittools burn disc.iso --yes                       # as fast as the disc allows, then a quick scan
pittools burn disc.iso --speed 4 --after full --yes
pittools burn disc.iso --erase --yes               # replace what is on a rewritable disc
pittools erase --yes                               # a CD-RW or DVD-RW, in about a minute
pittools erase --type full --yes                   # all of it, which takes as long as filling it
pittools writetest                                 # simulated writes, on a blank disc
```

`burn` takes plain disc images: `.iso`, `.cdr`, and `.img` or `.dmg` files that are not
compressed. `hdiutil convert disc.dmg -format UDTO -o disc` turns a compressed one into a
plain one, and `hdiutil makehybrid -udf -iso -joliet -o disc.iso FOLDER` makes one from a
folder.

| Option | What it does |
|---|---|
| `--speed` | The fastest it may go, in x |
| `--erase` | Erases a CD-RW or DVD-RW first, or writes over a DVD+RW. Without it, a disc with something on it is left alone |
| `--after` | `quick`, `full`, `compare` (with the image, byte for byte) or `none`. A drive without error counts compares |
| `--simulate` | Goes through all of it with the laser on low. For CD-R, CD-RW, DVD-R and DVD-RW |
| `--layer-break` | How many sectors go on the first layer of a DVD+R DL. Without it, half |
| `--with cdrecord` | Has `cdrecord` burn it, or `growisofs`. They know Blu-ray discs too, which Pit Tools does not |

A disc that can only be written once has to be blank. Pit Tools always finishes a disc, so
nothing can be added to it later. Nothing stops a drive that is erasing. After Ctrl-C it
goes on by itself.

`writetest` keeps the laser at low power, so nothing is written. It shows the fastest
speed at which your computer and drive keep up. To see how good a real burn at that
speed is, burn a disc and scan it.

## For scripts

- `--events` prints one JSON object per line while a test runs. See
  [How it works](ARCHITECTURE.md#events).
- `list`, `info`, `burst` and `spin` take `--json`.
- The exit code is 0 if all went well, 1 for an error, 2 if the drive cannot do the
  test, the disc has unreadable areas or a burn broke off, and 130 if it was stopped
  before anything was read.

The helper sends any SCSI command by itself:

```sh
macscsi --list
macscsi --device disk5 --cdb 000000000000 --dir none     # TEST UNIT READY
macscsi --device disk5 --cdb 120000002400 --alloc 36     # INQUIRY
```

It is in `Pit Tools.app/Contents/MacOS`, or in `build` after running `make`.
