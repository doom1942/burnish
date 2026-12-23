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

## Burning

`burn` and `erase` change the disc, so they need `--yes`.

```sh
pittools burn disc.iso --yes                       # as fast as the disc allows, then a quick scan
pittools burn "My holiday" --yes                   # a folder. Several files and folders work too
pittools burn disc.iso --speed 4 --compare --after full --yes
pittools burn disc.iso --erase --yes               # replace what is on a rewritable disc
pittools burn disc.iso --copies 3 --compare --yes
pittools erase --yes                               # a CD-RW or DVD-RW, in about a minute
pittools erase --type full --yes                   # all of it, which takes as long as filling it
pittools copy disc.iso --unmount                   # a disc to an image
pittools verify disc.iso --unmount                 # is this image what is on the disc?
pittools build "My holiday" -o holiday.iso         # an image of files and folders
pittools image disc.iso                            # what is in an image, and whether it can be burned
pittools eject --unmount
pittools writetest                                 # simulated writes, on a blank disc
```

[Burning](burning.md) says which images it takes, and what each setting is for. `burn` goes at
full speed unless told otherwise, also if a test burn has found a better one.

| Option of `burn` | What it does |
|---|---|
| `--speed` | The fastest it may go, in x, or `best` for what test burns found |
| `--careful` | Counts errors every 400 MB, and goes on slower if there are too many. For DVD+R and DVD+RW |
| `--erase` | Erases a CD-RW or DVD-RW first, or writes over a DVD+RW. Without it, a disc with something on it is left alone |
| `--compare` | Then compares every byte of the disc with what was burned |
| `--after` | `quick`, `full` or `none`: the scan that comes next. A drive without error counts compares instead |
| `--copies` | How many discs. It waits for a blank one after each |
| `--eject` | Opens the drive when it is all over |
| `--files` | Burns a file as it is, even if it is an image |
| `--name` | What to call a disc made of files |
| `--paths-from` | A file with more paths, each ending in a zero byte, as `find -print0` gives |
| `--simulate` | Goes through all of it with the laser on low. For blank CD-R, CD-RW, DVD-R and DVD-RW discs |
| `--book-type` | `rom` has a DVD+R call itself a DVD-ROM, `own` what it really is |
| `--switches` | [Switches of the drive](tuning.md#the-drives-own-switches) to have on for this burn: `a`, `b`, `c` or `smartburn-off`, with commas in between |
| `--no-calibrate` | Does not have the drive set its laser first |
| `--no-underrun-protection` | Spoils the disc if the data does not come in time, and does not pause |
| `--layer-break` | How many sectors go on the first layer of a DVD+R DL |
| `--with cdrecord` | Has `cdrecord` burn it, or `growisofs`. They know Blu-ray discs too, which Pit Tools does not |

A disc that can only be written once has to be blank. Pit Tools always finishes a disc, so
nothing can be added to it later. Nothing stops a drive that is erasing. After Ctrl-C it
goes on by itself.

`verify` needs an image. A disc made of files can only be compared in the same go as the
burn, with `--compare`.

`writetest` keeps the laser at low power, so nothing is written. It shows the fastest
speed at which your computer and drive keep up. To see how good a real burn at that
speed is, burn a disc and scan it.

## Test burns

[Tuning](tuning.md) says what they are for. `tune` uses up the disc, so it needs `--yes`.

```sh
pittools tune --yes                                # the four fastest speeds
pittools tune --speeds 8,6,4 --try-switches --yes  # these, and each burn switch of the drive
pittools tune --erase --yes                        # replace what is on a rewritable disc
pittools learned                                   # what is known so far
pittools burn disc.iso --speed best --careful --yes
```

The results are saved with those of the app, in `~/Library/Application Support/Pit Tools/Results`,
because that is where `burn` looks. `--out-dir` or `PITTOOLS_RESULTS` changes that. `tune`
first wants to find a scan of a DVD in the same drive there, which shows that the drive counts
errors. `--untested` does without.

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

```sh
pittools info --unmount
pittools check --unmount
pittools quality --unmount
pittools quality --unmount --quick                # 360 places, in a few minutes
pittools quality --unmount --speed 8 --mb 500     # at 8x, the first 500 MB only
pittools quality --unmount --probe-only           # can this drive do it at all?
```

Each test saves a web page with graphs, the readings as CSV, and a summary as JSON.
`--out-dir` says where. Ctrl-C stops a test and saves what there is so far.

If `quality`, `surface`, `copy` or `verify` finds bad spots, it lists the files that are on them.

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

## For scripts

- `--events` prints one JSON object per line while a test runs. See
  [How it works](ARCHITECTURE.md#events).
- `list`, `info`, `burst` and `spin` take `--json`.
- The exit code is 0 if all went well, 1 for an error, 2 if the drive cannot do the
  test, the disc has unreadable areas or is not the same, or a burn broke off, and 130 if it
  was stopped before anything was read.

The helper sends any SCSI command by itself:

```sh
macscsi --list
macscsi --device disk5 --cdb 000000000000 --dir none     # TEST UNIT READY
macscsi --device disk5 --cdb 120000002400 --alloc 36     # INQUIRY
```

It is in `Pit Tools.app/Contents/MacOS`, or in `build` after running `make`.
