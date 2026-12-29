# The command line

Everything the app does, it does with a command called `burnish`, which is inside it. To use that from anywhere:

```sh
sudo ln -s "/Applications/Burnish.app/Contents/Resources/bin/burnish" /usr/local/bin/burnish
```

If you're working from the source, run `make` once and use `python3 src/burnish.py` wherever it says `burnish` here.

`burnish <command> --help` lists every option. This page is about the ones you're likely to want.

## Which drive

With one drive connected, you never have to name it. With more, add the name of the disc, such as `disk5`.
`burnish list` shows them. If it isn't clear which one you mean, Burnish asks you to say so and does nothing.

macOS hangs on to a disc as long as it's mounted. `--unmount` takes it away first. The disc stays in the drive, and
macOS usually mounts it again afterwards.

## Burning

`auto`, `burn`, `erase` and `close` change the disc, so they want a `--yes`.

```sh
burnish auto --yes                                # get to know the drive, with a DVD-RW or DVD+RW
burnish auto disc.iso --yes                       # burn this as well as possible, check it, and learn from it
burnish auto "My holiday" --copies 3 --yes        # files and folders work too
burnish discs                                     # every disc so far, and how good it is
```

[Here's what Auto does](tuning.md#auto). It keeps its results with those of the app, because that's where it looks for
earlier discs.

| Option of `auto` | |
|---|---|
| `--erase` | Replaces what's on a rewritable disc. Without it, a disc with something on it is left alone |
| `--copies` | How many discs. It waits for a blank one after each |
| `--no-warm-up` | Starts right away. `--warm-up-minutes` warms the drive up for longer or shorter than usual |
| `--switches`, `--without` | [Switches of the drive](tuning.md#hypertuning-and-friends) that it must always have on, or must not even try. Otherwise it has on what has helped so far, and tries HyperTuning |
| `--eject`, `--files`, `--name`, `--paths-from` | As for `burn` |

With `burn`, everything is up to you:

```sh
burnish burn disc.iso --yes                       # as fast as the disc allows, then a quick scan
burnish burn "My holiday" --yes                   # a folder. Several files and folders work too
burnish burn disc.iso --speed 4 --compare --after full --yes
burnish burn disc.iso --speed slowest --compare --after full --yes
burnish burn disc.iso --erase --yes               # replace what's on a rewritable disc
burnish burn disc.iso --copies 3 --compare --yes
burnish erase --yes                               # a CD-RW or DVD-RW, in about a minute
burnish erase --type full --yes                   # all of it, which takes as long as filling it
burnish close --yes                               # finish a disc that some program left open
burnish copy disc.iso --unmount                   # a disc to an image
burnish verify disc.iso --unmount                 # is this image what's on the disc?
burnish build "My holiday" -o holiday.iso         # an image of files and folders
burnish image disc.iso                            # what's in an image, and whether it can be burned
burnish eject --unmount
burnish writetest                                 # simulated writes, on a blank disc
```

[Burning](burning.md) says which images it takes and what each setting is for. `burn` goes flat out unless you tell it
otherwise, even if earlier burns have found a better speed. `--speed best` goes by those.

`--speed slowest` chooses the lowest speed the drive lists or that Burnish has timed locally for this kind of disc.
If the drive lists a minimum, Burnish refuses a lower manual DVD speed before erasing the disc unless that speed is
already on offer. With `--simulate`, a single lower speed is sent as requested so you can measure what happens.

| Option of `burn` | |
|---|---|
| `--speed` | The fastest it may go, in x, or `best` for what your own burns found, or else what others did. `8,6@2300` is [a recipe](tuning.md#recipes): 8x, and 6x from 2,300 MB on. `auto` picks speeds as `burnish auto` does |
| `--warm-up` | [Warms the drive up](tuning.md#warming-up) for 10 minutes first, or for as long as `--warm-up-minutes` says. `--speed best` does it without being asked if a test has shown that it helps, unless you add `--no-warm-up` |
| `--careful` | Counts errors every 400 MB, and slows down if there are too many. DVD+R and DVD+RW only |
| `--erase` | Erases a CD-RW or DVD-RW first, or writes over a DVD+RW. Without it, a disc with something on it is left alone |
| `--compare` | Compares every byte of the disc with what was burned |
| `--after` | `quick`, `full` or `none`: the scan that comes next. A drive that can't count errors compares instead |
| `--copies` | How many discs. It waits for a blank one after each |
| `--eject` | Opens the drive when it's all over |
| `--files` | Burns a file as it is, even if it's an image |
| `--name` | What to call a disc made of files |
| `--paths-from` | A file with more paths, each ending in a zero byte, which is what `find -print0` gives you |
| `--simulate` | Goes through all of it with the laser on low. For blank CD-R, CD-RW, DVD-R and DVD-RW discs |
| `--book-type` | `rom` has a DVD+R say that it's a DVD-ROM, `own` that it's a DVD+R |
| `--switches`, `--without` | [Switches of the drive](tuning.md#hypertuning-and-friends) to have on for this burn, or to leave off although `--speed best` would have them on, with commas in between: `hypertuning`, `online-hypertuning`, `overspeed`, `smartburn-off` or `own-strategies-off`. `a`, `b` and `c` work too |
| `--no-calibrate` | Doesn't have the drive set its laser first |
| `--no-underrun-protection` | Ruins the disc if the data doesn't come in time, instead of waiting for it |
| `--layer-break` | How many sectors go on the first layer of a DVD+R DL |
| `--with cdrecord` | Has `cdrecord` burn it, or `growisofs`. Those can do Blu-ray discs too |

A disc that can only be written once has to be blank. Burnish always closes a disc, so you can't add to it later. Nothing
stops a drive that's erasing. It carries on after Ctrl-C.

`verify` needs an image. If you burned files, compare them in the same go with `--compare`.

`writetest` keeps the laser on low, so nothing gets written. It shows how fast your Mac and drive can go without running
dry. How good a burn at that speed is, you only find out by burning a disc and scanning it.

## Your drive

```sh
burnish settings                                  # who made it, what it can do, and every setting it has
burnish settings --identify                       # which hidden switch is HyperTuning? Takes a blank DVD+R
burnish settings --blinks a                       # its light blinks twice in a row with switch A on
burnish settings --set powerec=off                # change one that a Plextor or a Pioneer keeps
burnish slower --preview                          # check the write plan on a blank DVD
burnish slower --erase                            # does it burn a DVD-RW slower than it says?
burnish region                                    # which DVDs it plays
burnish check --unmount                           # what works with it
```

`--identify` takes about five minutes, and the disc is still blank afterwards. [How it works](tuning.md#which-is-which).

`slower --preview` compares the fastest and slowest listed speeds with 2x and 1x. It asks the drive to restore its
defaults afterwards. It never erases, burns or saves a new speed. A reported plan is only a prediction.

By default, `slower` simulates writing and takes about ten minutes. `--erase` replaces any contents of a DVD-RW and
`--mb 100` watches each speed for 100 MB in place of 400. [What it's good for](tuning.md#slower-than-it-says).

### Requesting a lower speed during a real burn

**These commands write real data and erase existing contents.** Use a spare DVD-RW. Check `burnish list` first.
Each command runs a separate test. The second one erases the first.

```sh
burnish slower --write-test 2 --yes --erase --unmount
burnish slower --write-test 1 --yes --erase --unmount
```

Each test requests that exact multiplier, even if the drive lists a higher minimum. After reserving the track
and setting the laser, Burnish checks the drive's plans again. It can also request the speed just for the range
being written. It sends 400 MiB at full supply, times the transfer once the buffer fills and closes the disc.
Closing may add padding and take several minutes. Leave the disc in until the command finishes.

The drive can still run faster. Exit status 2 means the test finished without confirming the requested speed.
If the timing agrees with the request and there is no conflicting plan, Burnish remembers the speed and how
to request it. Use `burnish quality` before erasing the result if you want to scan it.

`region --set 2 --yes` changes the DVD region. **A drive lets you do that five times, ever.** After the fifth, it stays
the way it is, and nothing brings that back. Some drives only do it with a DVD from that region in them.

## Test burns

[What they're for](tuning.md#test-burns). `tune` uses up the disc and `warmth` burns it six times, so both want a
`--yes`.

```sh
burnish tune --yes                                # the four fastest speeds
burnish tune --speeds 8,6,4 --try-switches --yes  # these, and each switch of the drive
burnish tune --erase --yes                        # replace what's on a rewritable disc
burnish warmth --erase --yes                      # does it burn better once it's warm? About 3 hours
burnish learned                                   # what's known so far
burnish burn disc.iso --speed best --careful --yes
```

Results go where the app keeps its own, in `~/Library/Application Support/Burnish/Results`, because that's where `burn`
looks for them. `--out-dir` or `BURNISH_RESULTS` changes that. Both commands want to see a scan of a DVD from the same
drive in there first, as proof that it can count errors. `--untested` skips that. `warmth` has `--rest` and `--minutes`
for other times, and `--mb` for the size of each burn.

## The shared database

[What it is](database.md).

```sh
burnish sign-in                                   # sign in with GitHub first
burnish database --update                         # fetch the latest, and show it
burnish database OPTODISC                         # only what has this in it
burnish sharing now                               # send what others don't have yet
burnish sharing off                               # stay signed in, but share nothing. Or on
burnish share result.json --send                  # share only this one
burnish sign-out                                  # with --delete, what you've shared is deleted too
```

`sign-in` gives you a code to type in on GitHub. Then it sends what you have, and fetches what others have found. After that,
the command line only sends something with `sharing now`, and only fetches something with `database --update`, or with
`--update-if-old`, which looks once a day at most. `burn`, `tune` and `info` use the copy on your Mac, and `sign-out` removes it.
The app shares its sign-in with the command line, and does all of this by itself. `share` works without signing in: without
`--send`, it just shows you what it would share, plus a link to a form on GitHub with that filled in.

To check what others have found, make a [test burn](#test-burns) of the same kind of disc: `burnish tune`. It says how yours
came out next to theirs.

## Write strategies of a Plextor

For a PX-716, PX-755 or PX-760. [What they are](tuning.md#write-strategies-of-a-plextor).

```sh
burnish strategies                                # the list, and how the drive uses them
burnish strategies --mode auto                    # or off, on, forced
burnish strategies --off 3                        # don't use number 3
burnish strategies --delete 3 --yes
burnish strategies --create quick --yes           # not on a PX-716
```

## Testing discs

None of these change the disc.

| Command | |
|---|---|
| `list` | Drives, and the discs in them |
| `info` | What the drive and the disc say about themselves. `--timing` adds spin-up and spin-down. `--shared` leaves the disc mounted, and a few details out |
| `check` | What works with this drive. Tries a bit of everything, in a minute or two |
| `quality` | Error counts across the disc, with a grade. Jitter too, if the drive can measure it. For a blank disc, how well the laser stays on it |
| `benchmark` | Spin-up, burst rate, read speed and seek times in one go |
| `transfer`, `seek`, `burst`, `spin` | The parts of the benchmark on their own |
| `surface` | Slow and unreadable areas |
| `sector` | What's in a sector, byte by byte |

```sh
burnish info --unmount
burnish quality --unmount
burnish quality --unmount --quick                # 360 places, in a few minutes
burnish quality --unmount --speed 8 --mb 500     # at 8x, the first 500 MB only
burnish quality --unmount --probe-only           # can this drive do it at all?
burnish sector 16                                # what's in sector 16. --files says whose it is
burnish sector 16 --count 100 --out sectors.bin  # save 100 of them
```

Each test saves a web page with graphs, the readings as CSV, and a summary as JSON. `--out-dir` says where. Ctrl-C stops
a test and keeps what there is so far.

If `quality`, `surface`, `copy` or `verify` finds bad spots, it lists the files on them.

The JSON file from `check` also has every command that was sent and what the drive answered. That's what I need to find
out why something fails. The drive's serial number and the contents of the disc aren't in it.

`check --untested` also asks Lite-On drives for jitter, with a command from another program that nobody has confirmed. If
the drive hangs, unplug it and plug it in again.

## Saved results

```sh
burnish compare new.json                   # did it come out better than the last one of its kind?
burnish compare new.json old.json          # or than this one? Up to four scans on one graph
burnish show scan.json                     # a summary
burnish report scan.json                   # draw the web page again
```

`compare` says [which one has fewer errors](results.md#is-it-better-than-the-last-one) and saves a page with the graphs.
`--no-page` leaves out the page.

## For scripts

- `--events` prints one JSON object per line while something runs. [They're all listed here](ARCHITECTURE.md#events).
- `list`, `info`, `settings`, `burst`, `spin`, `learned`, `database` and `strategies` take `--json`.
- The exit code is 0 if all went well and 1 for an error. It's 2 if the drive can't do the test, the disc has unreadable
  areas or isn't the same, or a burn broke off. It's 130 if you stopped it before it had read anything.

The helper sends any SCSI command you like:

```sh
macscsi --list
macscsi --device disk5 --cdb 000000000000 --dir none     # TEST UNIT READY
macscsi --device disk5 --cdb 120000002400 --alloc 36     # INQUIRY
```

It's in `Burnish.app/Contents/MacOS`, or in `build` after running `make`. It does exactly what you tell it to, so be
careful with commands that write.
