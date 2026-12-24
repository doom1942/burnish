# Troubleshooting

## macOS will not open the app

Burnish is not signed with a paid Apple certificate, so macOS says that Apple could
not verify it, and asks you to allow it once:

1. Try to open Burnish, and click **Done** in the message.
2. Open System Settings, choose Privacy & Security, and scroll down to Security.
3. Click **Open Anyway** next to Burnish, and confirm with your password. The button
   only appears for about an hour after step 1.

To make sure the download is what was built from this source, compare its checksum
with the `.sha256` file next to it, or run
`gh attestation verify Burnish.dmg --repo doom1942/pitglyph`.

## Where are Disc quality, Surface and the others?

In the advanced view. Choose **Advanced** at the top of the window, or press Command-2. Quality,
Surface, Speed and Info are under **Test a disc**. The table of all saved results is **Results**, at
the bottom of the sidebar.

## My drive is not in the list

Look for it in System Information, under USB or SATA. If it is not there, try another
cable or port. Slim USB drives often need more power than a hub gives them. In the
app, choose Drive > Look for Drives.

Burnish finds drives that can write. macOS does not offer read-only drives to
programs in the same way.

## "This drive does not report error counts"

Then Burnish cannot grade discs in it, and nothing will change that. The other tests
do not need them. [Drives](drives.md) explains which ones do.

## The drive stopped responding

Some drives hang when they are asked for error counts and do not know the command.
Unplug the drive and plug it in again. Please
[say so](https://github.com/doom1942/pitglyph/issues/new?template=bug.yml), so that Burnish
can leave that drive alone.

## A disc came out worse than the last one

Two discs from one pack are never quite the same, and early on Burnish also tries out speeds that
may turn out worse. As long as the score is under 100, the disc is fine. If one kind of disc stays
over 100, it does not suit your drive. Try another kind.

## A burn went wrong

- **"Writing stopped at sector …"** The drive gave up. Try another disc first, and a
  slower speed. If every brand of disc fails, the laser may be worn out.
- **"The laser could not be set for this disc."** The drive does not get on with this
  brand of disc, or the disc is bad.
- **"Not the same" after a burn.** Try another disc and a slower speed. If only a few
  sectors are wrong each time, and in other places, the cable or the USB port may be bad.
- **The disc is not readable in other drives.** Compare it with the image. If it is
  identical, the burn is right, and the other drive does not like the disc. For a DVD+R in
  an old player, try the book type DVD-ROM in Burn by hand.
- **The disc is damaged after a burn that broke off.** A CD-RW or DVD-RW can be erased
  and used again. If a quick erase is not enough, tick **Erase every sector**. A disc
  that can only be written once cannot be saved.
- **"The drive is in use."** macOS looks at a disc when it goes in, and that can take
  half a minute. Wait, and try again. When macOS asks what to do with a blank disc,
  choose **Ignore**.

## "The disc could not be unmounted"

Something is using it. Close any windows and files that are open on the disc, and
programs that may be playing it, and try again.

## macOS asks whether Burnish may read a folder

It asks when something you want to burn is on your desktop, in Documents or in Downloads,
or when you save an image there. Burnish only touches what you chose. If you said no, you
can change that in System Settings > Privacy & Security > Files & Folders.

## I still have PitGlyph or Pit Tools

Those are earlier names of Burnish. Your results have moved to Burnish, so you can put the
old app in the Trash.

## "The drive could not be opened"

- Another program is using it. Quit other burning or ripping programs.
- Burnish was started from Desktop, Documents or Downloads. macOS restricts drive
  access for programs in those folders. Move the app to Applications, or the source
  to another folder.

## Burnish uses a speed that I did not choose

That is what it is for: it burns each part of a disc at the speed that left the fewest errors so
far, or at one that is worth a try. To choose yourself, use **Burn by hand** in the advanced view. That
offers the best speed that is known, from your own burns or from those that [others have shared](database.md),
and keeps to any other one that you choose.

## "The database could not be fetched"

Burnish could not reach GitHub. It goes on with the copy that it has, and tries again later.
Everything else works without it.

## Results differ from another program or drive

That is normal. Counts depend on the drive, its firmware and the read speed. See
[what the results mean](results.md).

## Something else

Choose Help > Report a Problem in the app. See also [getting help](../SUPPORT.md).
