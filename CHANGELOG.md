# Changelog

Versions follow [semantic versioning](https://semver.org). Until 1.0, anything may
still change.

## 0.14.2 (28 December 2026)

**Finding out whether SmartBurn, HyperTuning and the like help gets more accurate, if your drive changes speed on the way.**

- **That test has run on my drive for the first time.** None of the four settings made a clear difference. But it showed why that's
  hard to tell. At 4x, my drive starts at 3x and goes on at 4x after 270 MB. Up to there, all eight burns were much alike. After it,
  the worst had twice the errors of the best, whatever was switched on.
- **So Burnish compares them at a speed where the drive doesn't do that.** On my drive that's 3x. It takes one more burn, which is
  about five minutes. If you've done this before with a drive like mine, it's worth doing again.
  [How it works](docs/tuning.md#do-they-help)
- **Cold or warm?** The same goes for finding out whether your drive burns better once it's warm. What it burned after such a change
  of speed doesn't count any more.

## 0.14.1 (28 December 2026)

**Burnish now asks your drive for 1x whatever it says to 2x. And if a burn gets faster than you asked for, it tells you.**

- **1x without 2x.** Burnish used to give up on 1x if the drive turned down 2x. But a drive could have just one of them, so now it
  asks for both. If yours has turned down 2x before, the button under **Your drive** is back.
- **Does it stay that slow?** Some drives change speed on the way. Mine starts a 4x burn at 3x and only speeds up after 270 MB. So
  Burnish watches each speed for 400 MB, and doesn't count one that the drive leaves again. That takes about ten minutes in place
  of five. [How it works](docs/tuning.md#slower-than-it-says)
- **"The drive did not keep to 1x."** Burnish can ask for a speed, but it can't make a drive stay there. If a burn goes faster than
  you asked for, you now see that, and from where on. A scan of that disc says so too.
- **Once somebody knows, everybody does.** Which slow speeds a drive goes along with is shared like everything else. If someone with
  your drive has found that out for your kind of DVD-RW, you can pick those speeds right away.
- **I was wrong about 3x.** I had written that burning slower did nothing for the DVD-RW in my drive. I'd compared two scans that
  were read at different speeds. Read at the same speed, the 3x burn is [the best one so far](docs/drives.md#asus-sdrw-08d2s-u).
- On the command line, `slower --mb 100` watches each speed for 100 MB.

## 0.14.0 (28 December 2026)

**Did that come out any better? Every scan now tells you how the disc was burned, and whether it has fewer errors than the last
one. And if your drive won't burn slowly enough for you, Burnish asks it nicely.**

- **Better or worse?** Each scan is put next to another one of the same kind of disc: the last one, or any that you pick. You see
  both in the graphs, and Burnish tells you which has fewer errors. If both go bad at the same place, it says where, because then
  it's the disc and not the burn. [How to read it](docs/results.md#is-it-better-than-the-last-one)
- **How was it burned?** The scan says at what speed, with which settings of the drive on, and whether a DVD-RW had been erased
  quickly or in full. That works for discs you've burned with earlier versions, too.
- **Two scans at different speeds?** Reading faster changes the counts all by itself. Burnish says so, and then only believes in
  big differences. Leave the scan speed on Recommended, and you don't have to think about it.
- **A scan you start yourself counts too.** Auto learns from it, just as from the one after a burn.
- **Slower than it says.** Say 3x is the slowest speed that your drive offers for a DVD-RW. Burnish can now ask it for 2x, and then
  for 1x, with the laser on low, so nothing gets burned. If the drive plays along, you can choose that speed from then on. It takes
  about five minutes, and it's part of getting to know your drive and a button under **Your drive**. I can't promise that any drive
  does it, and slower isn't always better. [Why](docs/tuning.md#slower-than-it-says)
- **Why does a scan at 2x go up to 3x?** Drives turn the disc at a steady rate, so they get faster towards the edge. The scan says
  that now, next to its speed.
- **Fixed: erasing a disc after a test run.** A drive keeps its laser on low after a test run, until somebody tells it otherwise.
  Until then it could say that it had erased a disc, and not have done it.
- On the command line, there's `slower`, and `compare` takes a single scan and puts it next to the last one.

## 0.13.0 (27 December 2026)

**Sign in with GitHub, and your first disc of a kind starts from what others have found. You don't have to take their word for
it: Burnish checks it on your drive. It also finds out whether SmartBurn, HyperTuning and the like do your discs any good.**

- **It asks when you open it for the first time.** It's give and take. If you sign in, you see what others have found, and
  every result of yours goes out by itself. If you don't, Burnish still burns, copies and tests your discs, but it has to find
  everything out on its own. [What's shared](docs/database.md#sharing-yours)
- **Is it true what others say?** Press **Check on my drive** in Burn by hand or in the Disc database. A test burn then tells you
  if their result is right for your drive too. Every other disc that you burn and scan checks it as well, and Burnish says what
  they got and what you got. [More about that](docs/database.md#is-it-true)
- **The database counts how many people got the same.** What only one person has found is just a hint, and Auto then tries more
  on your first disc. A GitHub account counts as one person.
- **Do SmartBurn and HyperTuning help?** If your drive has settings like that, **Get to know your drive** now tests all of
  them. It burns the start of the DVD-RW or DVD+RW again and again with them on and off, and tells you for each one if it leaves
  fewer errors, more, or as many. What helps is used from then on. It takes about 40 minutes more, and drives without such
  settings skip it. **Test burn** does the same with a rewritable disc. [How it works](docs/tuning.md#do-they-help)
- **Up to Auto** is now a choice for each of those settings under **Your drive**, not just for HyperTuning.
- **It all happens on GitHub**, without a server in between. You type in a short code there, and Burnish never sees your
  password. All it can do with your account is write in this project. GitHub shows your name next to a result for about a
  minute, until the database has it. There are no names in the database.
- **Changed your mind?** You can sign in or out in the Burnish menu, and have everything deleted that you've shared.
- **Your own results don't show up as somebody else's any more.** If yours and theirs disagree, Burnish goes by yours, and says
  so.
- **A DVD+RW is as good as a DVD-RW for getting to know your drive.** It always was, but Burnish only mentioned one of them.
- **Burnish has got to know its first real drive.** On my ASUS, a DVD-RW got an error score of 408 with the drive cold, and 307
  once it was warm. So on that drive, warming up pays.
- **No more pile of "Untitled DVD" in the Finder and on the desktop.** Tick **Keep Blank Discs Off the Desktop** in the Burnish
  menu, and macOS does nothing any more when a blank disc turns up. While it's open, Burnish also asks macOS for blank discs. If
  you still get them, tell me.
- **Your drive** now shows how warm the drive is, if it says so. I don't know of one that does, so tell me if yours is the
  first.
- On the command line, there are `sign-in` and `sign-out`.

## 0.12.0 (26 December 2026)

**Burnish digs up the settings your drive never told you about, and learns from everyone's discs as well as your own.**

- **HyperTuning, by name.** Drives made by Lite-On have burn settings that come without a label. Burnish now works out
  which is which. With a blank DVD+R in the drive, it flips each one and watches what the drive does. That takes about five
  minutes, and the disc stays blank. Auto does it by itself with your first blank disc.
  [How it tells](docs/tuning.md#which-is-which)
- **Your drive has a page of its own.** It shows everything the drive can do, every setting it has, which of those nobody
  has explained yet, and what Burnish has found out about it so far. You can also choose there when to have HyperTuning,
  SmartBurn and the others on, for every disc you burn.
- **Settings for Plextor and Pioneer drives**, such as PoweRec, VariRec, GigaRec and quiet mode.
- **Share your results automatically.** Burnish asks once. If you say yes, it sends every result when it's done: which drive
  and which kind of disc, how it was burned, and how it came out. There's no account and no form, and nobody can tell which
  results are yours. You can change your mind in the Burnish menu. [What's sent](docs/database.md#sharing-yours).
  It isn't switched on yet, because I still have to set up the place where results go. Burnish asks you once that's there.
- **The best way to burn, out of everyone's discs.** A program on GitHub goes through the results every hour, puts discs
  together that were burned alike, and works out which way leaves the fewest errors. It says how often each way was used and
  how many of those discs were right. What drives say about themselves goes in too, so if somebody with a drive like yours
  has found HyperTuning, you don't have to.
- **Take your pick.** Burn by hand lists what has worked for others with the same drive and the same kind of disc, the best
  way first. One click sets it. In the simple view, **Choose how to burn it** gets you there.
- **Auto starts from what others have found**, so your first disc of a kind is already a good one. On made-up discs it had
  about 3% more errors than the best one possible, instead of 15%. If nobody has your firmware, it goes by the same drive with
  another one, and says so.
- **Three things that ImgBurn could do and Burnish couldn't**: look at a disc sector by sector, close a disc that some
  program left open, and show or change the DVD region of a drive.
- The documents are rewritten, and I hope they're a nicer read. They've also moved: the project is now at
  [github.com/doom1942/burnish](https://github.com/doom1942/burnish). Old links still get you there.
- **Nobody has tried any of this on a real drive yet.** If you do, please tell me how it went.
- On the command line, there are `settings`, `region`, `close`, `sector` and `sharing`, `share` has `--send`, and `auto` has
  `--switches` and `--without`.

## 0.11.0 (24 December 2026)

**Drop something on the disc, and Burnish does the rest.** Every disc that it burns shows it how to
burn the next one better.

- **Auto.** It warms the drive up, burns the disc, compares every byte, counts the errors, and says
  how good the disc is next to the ones before it. A DVD+R or DVD+RW is burned in up to 16 parts,
  each at the speed that should leave the fewest errors there, or at one that is worth a try. What
  comes of it is kept for the next disc of the same kind, whatever is on that. It only measures.
  There is no artificial intelligence in it, and it needs no account.
- **Get to know your drive** once with a DVD-RW or DVD+RW, in about 50 minutes. It finds out whether
  the drive burns better once it is warm, and compares the speeds. The disc is empty again
  afterwards.
- **Two views, with a switch at the top.** The simple one is the disc. It has its colours, shows its
  errors from the hub to the edge, and only offers what can be done with it. The advanced one shows
  the same with live graphs of the write speed, the errors next to those of the last disc, and the
  drive's buffer. It has every tool in a sidebar. You can switch in the middle of a burn, and Burnish
  remembers which one you like.
- **Discs that are already burned.** Count the errors, and Burnish says whether a disc is fine or
  should be copied soon. It can copy it to a new disc in one go.
- **All discs** shows every disc that you have burned or checked, at the height of its errors.
- **Nobody has tried this on a real drive yet.** On made-up discs, the first one mostly had about 15%
  more errors than the best possible one, and the fourth 2 to 3%.
- Every scan now has an error score. A burn that was scanned also counts for Best settings, and one
  in parts can be shared like a test burn.
- A burn reads up to 128 MB ahead, so that a busy Mac does not make the drive pause.
- The disc database says so if there is no clear winner among the speeds.
- The disc on the quality screen now shows how many errors each ring has.
- Fixed: the app went on saying that it counts errors after a burn had checked itself for the first
  time.
- On the command line, `burnish auto` does the same, and `burnish discs` lists every disc.
  `burn --speed auto` chooses the speeds in the same way.

## 0.10.0 (23 December 2026)

Pit Tools is now **Burnish**. PitBurn, PitGlyph and PitForge keep their names inside it. Your
results come along by themselves, so you can put the old app in the Trash.

- **Recipes.** If the middle of a disc burns best at one speed and the edge at another, a test
  burn now says so, and Burn changes the speed on the way. You can also write a recipe of your
  own. For DVD+R and DVD+RW.
- **Warm the drive up first.** Burn can keep the drive busy for ten minutes before it burns.
  The new **Warm-up test** shows whether that helps yours. If it does, Burn does it by itself.
- **A database that everyone fills together.** Press **Share** on a test burn, a burn, a warm-up
  test or a drive check, and send the form that opens on GitHub. A program checks it and adds
  it. Burn goes by what others have found until you make a test burn of your own. The app now
  goes online once a day to fetch it, unless you turn that off under **Disc database**.
- **AutoStrategy** for the Plextor PX-716, PX-755 and PX-760, which make write strategies of
  their own. It lists them, turns them on and off, and has the last two make new ones.
- Nobody has tried any of this on a real drive yet.
- On the command line, `pittools` is now `burnish`, with new commands `warmth`, `strategies`,
  `share` and `database`. `burn` has `--warm-up`, and takes a recipe as `--speed 8,6@2300`.

## 0.9.0 (23 December 2026)

**PitForge** is the third part of Pit Tools. It finds out how your drive burns a kind of disc
best.

- **Test burn** fills one DVD with stripes at different speeds, counts the errors in each, and
  says which speed suits this kind of disc. It only calls a speed better if that is no
  coincidence. Several test burns of the same kind of disc add up.
- **Burn uses what it finds.** It chooses the best known speed by itself as soon as such a
  disc is in the drive. Best settings lists what is known so far.
- **Burns can check themselves.** Every 400 MB, the drive counts the errors in what it has just
  burned, and the burn goes on slower if there are too many. For DVD+R and DVD+RW.
- **Hidden burn switches.** Some Lite-On drives have four, and one of them is SmartBurn. Burn
  shows them under Advanced, and a test burn can try each of them.
- Nobody has tried this on a real drive with Pit Tools yet. The program that it comes from has
  made one test burn, of a DVD-RW.
- On the command line, there are `tune` and `learned`, and `burn` has `--speed best`,
  `--careful` and `--switches`.

## 0.8.0 (23 December 2026)

PitGlyph is now **Pit Tools**. It has two parts: **PitBurn** burns, copies and compares
discs, and **PitGlyph** tests them. Your results come along by themselves. The old app is
no longer needed, so you can put it in the Trash.

- **Burn files and folders**, and not only images. A folder with a `VIDEO_TS` in it becomes
  a DVD that players can play. You see how much of the disc it takes before you start.
- **Copy** makes an image of a data disc, with a checksum.
- **Compare** is a screen of its own. It compares sector by sector, so it says how much is
  not the same, and in which files.
- A burn can now be compared and scanned in one go, and that is what it does unless you
  change it.
- **Copies**: the drive opens after each disc, and the next one starts by itself.
- **Advanced settings** for a burn: book type, setting the laser first, underrun protection,
  a test run with the laser on low, and where the second layer starts.
- Images can also be `.bin` with `.cue`, and `.dvd` files with a layer break.
- On a disc with two layers, the second one starts with a new scene of a film.
- An eject button, a sidebar in place of the tabs, and a sound when something long is done.
- Nobody has tried any of this on a real drive yet, except the commands that burn a DVD-RW
  and a DVD+R. Try a rewritable disc first.
- On the command line, `pitglyph` is now `pittools`, with new commands `copy`, `verify`,
  `build` and `eject`. `verify disc.iso` replaces `surface --iso disc.iso`, and
  `burn --compare` replaces `burn --after compare`.

## 0.7.0 (23 December 2026)

- **Burn** is a new screen. Choose or drop a disc image, and it burns CD-R, CD-RW, DVD-R,
  DVD-RW, DVD+R and DVD+RW discs, also with two layers. It shows the write speed and the
  drive's buffer as it goes, and then scans the new disc. It erases rewritable discs too.
  No other program is needed any more. Nobody has burned a disc with it on a real drive
  yet, so try a rewritable disc first.
- **Quick scan** gives a grade in a few minutes, from 360 places on the disc.
- **Files on bad spots.** Disc quality and Surface say which files are on the weak or
  unreadable parts of a disc.
- **Blank discs.** Disc quality shows how well the laser stays on a blank disc, and how
  fast it can be burned. Lite-On, Plextor and BenQ drives have a command for it. It has
  not been tried on a real drive yet.
- Scans from before 0.6.0 are put right when you open them. Their PI errors were about 7%
  too low on some drives.
- PitGlyph waits for macOS to finish looking at a disc, and no longer gives up at once.
- On the command line, `burn` and `erase` no longer need `cdrecord`. `burn --with cdrecord`
  still uses it, and `--with growisofs` replaces `--dvd-compat-growisofs`. `burn` now scans
  the disc afterwards unless you add `--after none`.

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
