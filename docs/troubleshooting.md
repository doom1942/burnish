# Troubleshooting

## macOS will not open the app

PitGlyph is not signed with a paid Apple certificate, so macOS says that Apple could
not verify it, and asks you to allow it once:

1. Try to open PitGlyph, and click **Done** in the message.
2. Open System Settings, choose Privacy & Security, and scroll down to Security.
3. Click **Open Anyway** next to PitGlyph, and confirm with your password. The button
   only appears for about an hour after step 1.

To make sure the download is what was built from this source, compare its checksum
with the `.sha256` file next to it, or run
`gh attestation verify PitGlyph.dmg --repo doom1942/pitglyph`.

## My drive is not in the list

Look for it in System Information, under USB or SATA. If it is not there, try another
cable or port. Slim USB drives often need more power than a hub gives them. In the
app, choose Test > Look for Drives.

PitGlyph finds drives that can write. macOS does not offer read-only drives to
programs in the same way.

## "This drive does not report error counts"

Then PitGlyph cannot grade discs in it, and nothing will change that. The other tests
do not need them. [Drives](drives.md) explains which ones do.

## The drive stopped responding

Some drives hang when they are asked for error counts and do not know the command.
Unplug the drive and plug it in again. Please
[report the drive](https://github.com/doom1942/pitglyph/issues/new?template=drive.yml),
so that others know.

## "The disc could not be unmounted"

Something is using it. Close any windows and files that are open on the disc, and
programs that may be playing it, and try again.

## "The drive could not be opened"

- Another program is using it. Quit other burning or ripping programs.
- PitGlyph was started from Desktop, Documents or Downloads. macOS restricts drive
  access for programs in those folders. Move the app to Applications, or the source
  to another folder.

## Results differ from another program or drive

That is normal. Counts depend on the drive, its firmware and the read speed. See
[what the results mean](results.md).

## Something else

Choose Help > Report a Problem in the app. See also [getting help](../SUPPORT.md).
