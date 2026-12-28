# Troubleshooting

## macOS won't open the app

I don't have a paid Apple certificate, so macOS says it couldn't verify Burnish. You have to allow it once:

1. Try to open Burnish, and click **Done** in the message.
2. Open System Settings, choose Privacy & Security, and scroll down to Security.
3. Click **Open Anyway** next to Burnish, and confirm with your password. The button only shows up for about an
   hour after step 1.

Want to be sure that the download is what was built from this source? Compare its checksum with the `.sha256` file
next to it, or run `gh attestation verify Burnish.dmg --repo doom1942/burnish`.

## Where are HyperTuning and the other drive settings?

Under **Your drive**, the second thing in the sidebar of the advanced view. Choose **Advanced** at the top of the
window, or press Command-2. If your drive has no such settings, they aren't there.
[What they do](tuning.md#hypertuning-and-friends).

## Where are Disc quality, Surface and the others?

In the advanced view too, under **Test a disc**. All your saved results are under **Results**, at the bottom of the
sidebar.

## My drive isn't in the list

Look for it in System Information, under USB or SATA. If it isn't there either, try another cable or port. Slim USB
drives often want more power than a hub gives them. In the app, choose **Drive > Look for Drives**.

Burnish only finds drives that can write. macOS doesn't hand out read-only ones in the same way.

## "This drive does not report error counts"

Then Burnish can't grade discs in it, and I'm afraid there's nothing you can do about it. Everything else works
without them. [These drives](drives.md) can do it.

## The drive stopped responding

Some drives hang if they're asked for error counts and don't know the command. Unplug it and plug it in again. Then
please [tell me which one it is](https://github.com/doom1942/burnish/issues/new?template=bug.yml), and I'll have
Burnish leave it alone.

## A disc came out worse than the last one

That happens. No two discs are quite the same, and early on Burnish also tries speeds that turn out worse. As long as
the score is under 100, the disc is fine. If a kind of disc keeps coming out over 100, your drive doesn't like it. Try
another kind.

## A burn went wrong

- **"Writing stopped at sector …"** The drive gave up. Try another disc first, then a slower speed. If every brand of
  disc fails, the laser may be worn out.
- **"The laser could not be set for this disc."** The drive doesn't get on with this brand, or the disc is bad.
- **"Not the same" after a burn.** Try another disc and a slower speed. If it's only a few sectors, and different ones
  each time, suspect the cable or the USB port.
- **Other drives can't read the disc.** Compare it with the image. If they're identical, the burn is right and the
  other drive just doesn't like the disc. If it's a DVD+R and an old player, try the book type DVD-ROM in Burn by hand.
  If another program burned it, it may never have been closed. Burnish offers to do that.
- **A burn broke off.** You can erase a CD-RW or DVD-RW and use it again. If a quick erase isn't enough, tick **Erase
  every sector**. A disc that can only be written once is lost.
- **"The drive is in use."** macOS looks at a disc when it goes in, which can take half a minute. Wait a moment and try
  again. When macOS asks what to do with a blank disc, choose **Ignore**.

## "The disc could not be unmounted"

Something's using it. Close any windows and files that are open on the disc, and anything that may be playing it.

## macOS asks whether Burnish may read a folder

It does that if something you want to burn is on your desktop, in Documents or in Downloads, or if you save an image
there. Burnish only touches what you picked. If you said no, you can change it in System Settings > Privacy & Security >
Files & Folders.

## I still have PitGlyph or Pit Tools

That's what Burnish used to be called. Your results have moved over already, so you can bin the old app.

## "The drive could not be opened"

- Another program has it. Quit any other burning or ripping programs.
- You started Burnish from Desktop, Documents or Downloads. macOS doesn't give programs in there access to drives. Move
  the app to Applications, or the source to another folder.

## Burnish doesn't use the speed I expected

It burns each part of a disc at the speed that left the fewest errors so far, or at one that's worth a try. If you'd
rather choose, use **Burn by hand** in the advanced view. It keeps to whatever you pick.

## It won't burn any slower

You get the speeds that your drive has for this disc. For a DVD-RW, Burnish can
[ask it for less](tuning.md#slower-than-it-says) and see whether it plays along. If it doesn't, another drive may have
more speeds for the same disc. Don't expect too much from it, though. Slower isn't always better.

## "The drive did not keep to 1x"

You asked for 1x, and the drive went faster, right away or further out. It has the last word on that, and no program can
hold it back. Your disc isn't broken. Have a look at its scan to see how it came out, and try the next speed up if you'd
rather have the whole disc burned at one speed.

## I asked for 2x, and the scan goes up to 3x

That's how drives read. They turn the disc at a steady rate, so they get faster towards the edge. The one number you
choose is somewhere in the middle. Leave it at **Recommended**, and all of your scans can be compared.

## It says one speed, and others say another

Your own discs count for more than everyone else's, so go with **Best known**. Your drive isn't quite like theirs, and
neither are your discs. [How Burnish checks what others say](database.md#is-it-true)

## "Untitled DVD" on the desktop and in the Finder

The Finder makes one when it opens a blank disc. If a DVD-RW gets erased a few times, it takes it for a new disc each
time and forgets to clear the old ones away.

- **To get rid of them for good**, tick **Keep Blank Discs Off the Desktop** in the Burnish menu. It sets macOS to do
  nothing when a blank disc turns up. You find the same thing in System Settings > CDs & DVDs, but only while a drive is
  plugged in. If it doesn't work right away, log out and back in once. Untick it, and macOS does what it did before.
- **"Untitled DVD.fpbf" on the desktop** is a burn folder. That's where the Finder collects what you'd like to burn. If
  there's nothing in it, put it in the Bin.
- **In the sidebar**, eject the disc, and if some are left, hold Command and drag them out.

If you still get them after that, [let me know](https://github.com/doom1942/burnish/issues/new/choose).

## "The database could not be fetched"

GitHub couldn't be reached. Burnish carries on with the copy it has and tries again later. Everything else works
without it.

## Another program or drive says something else

It will. Counts depend on the drive, its firmware and the read speed. See [what the results mean](results.md).

## None of the above

Choose **Help > Report a Problem** in the app, or see [getting help](../SUPPORT.md).
