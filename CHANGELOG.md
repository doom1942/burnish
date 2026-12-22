# Changelog

Versions follow [semantic versioning](https://semver.org). Until 1.0, anything may
still change.

## 0.6.0 (22 December 2026)

- **Drive check** finds out what works with your drive in one to two minutes. It then
  fills in the report that tells others with the same drive.
- **PI errors came out about 7% too low** on drives that move on further than they count.
  The first real drive that was tried turned out to be one. A scan of a whole disc could
  also be called a partial one. Scan a disc again before you compare it with an older
  scan.
- **Jitter and beta**, with a histogram, on Plextor drives up to the PX-716.
- Disc quality for CDs in Pioneer drives, and in Lite-On drives that need an older
  command for them.
- Benchmark and Surface work with audio CDs.
- Disc info shows how many layers a Blu-ray disc has.
- Fixed: a drive that takes the command for error counts without knowing it was taken
  for one that can report them.

## 0.5.0 (22 December 2026)

- **Disc quality on more drives.** Until now it only knew the command that Lite-On
  uses. It now also knows those of LG, Plextor, BenQ, NEC, Optiarc and ASUS. None of
  them has been tried on a real drive yet, so please report how yours does.
- Plextor and BenQ drives also say where errors could not be corrected. Those places
  are marked as unreadable.
- Write tests start faster, and find the speed in the output of every `cdrecord`.
- Fixed: a scan of a whole CD could be called a partial one.
- Fixed: damage at the very start of a disc made it look as if the drive did not
  report error counts.

## 0.4.0 (22 December 2026)

The first version you can download.

- A disk image with an app for Intel and Apple Silicon. It carries its own Python,
  so there is nothing else to install.
- Help menu: report how your drive did, or a problem, with the details filled in.
- Check for Updates. The app never looks by itself.
- The app contains the `pitglyph` command.

## 0.3.0 (22 December 2026)

- **The Mac app**, with live graphs for every test, saved results, and pictures to
  share.
- Disc quality covers CDs and Blu-ray discs as well as DVDs. It takes a speed, gives
  a grade, draws a map of the disc, and carries on past a scratch.
- New tests: seek times by distance, burst rate, spin-up, CPU load, and simulated
  writes at each speed.
- The surface test reads bad areas again slowly and marks slow ones.
- Two to four scans can be compared on one graph.
- Fixed: `erase` and `burn` used the first drive they found, whichever was named.
- Fixed: `burn` asked for the slowest speed when none was given.
- Fixed: a full erase failed.

## 0.2.0 (22 December 2026)

- Fixed: no command could reach the drive. The error looked like a restriction in
  macOS 15, but PitGlyph was asking for the wrong interface.
- Fixed: details of the disc were decoded wrongly.
- Disc quality for DVDs, on drives that report PI errors and failures.

## 0.1.0 (21 December 2026)

- First version, for the command line: read speed, surface check, disc details,
  erasing and burning.
