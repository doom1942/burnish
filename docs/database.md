# The disc database

What a test burn finds out is just as true for everyone else with the same drive and the same
kind of disc. So there is a database that everyone fills together. It is
[on GitHub](https://github.com/doom1942/pitglyph/tree/database), for anyone to look at.

## What Burnish does with it

- **Auto** starts from it with the first disc of a kind that you burn, and **Burn by Hand** offers
  it. After that, your own discs always come first.
- **Warm the drive up first** is on by itself if a test of the same drive showed that it
  helps. Here too, a test of your own comes first.
- **Disc database** shows all of it: the best way to burn each kind of disc, how burns came
  out, and what works with which drive. It is in the **Drive** menu.

The app fetches it once a day while it is open. Nothing about you is sent for that. To stop
it, turn off **Keep it up to date** on that screen.

## Sharing what you find

After a burn or after getting to know a drive, choose **Share what it found**. Test burns, warm-up
tests and drive checks have a **Share** button too, and so do all of them in Results.

1. Burnish shows what is in it.
2. A form opens on GitHub that is already filled in. It takes a free GitHub account.
3. Send it. A program checks it, adds it to the database and closes the form. That takes a
   minute or two, and everyone has it within a day.

| What is shared | |
|---|---|
| Always | The name of the drive with its firmware, the date, and the version of Burnish |
| Of the disc | What kind it is, its maker's code, and how much was burned |
| Test burn | The speeds and switches that it compared. For each stripe, where it was, its error score and its real speed |
| Warm-up test | The speed, the times, and the error scores of each burn |
| Burn | The speed and the settings, and the error counts and the grade from the scan. A disc that was burned in parts at different speeds is shared like a test burn, because it says as much |
| Drive check | How the drive is connected, the version of macOS, Intel or Apple Silicon, and what works |

What you burned, the names of discs and files, and the drive's serial number are never in it.

**What you share is public.** Everyone can see the form, with your GitHub name on it. The
database also notes which account a result came from, so that no one can fill it up alone. It
is under the [same licence](../LICENSE) as Burnish.

To take a result back, say so in the form. It then gets the label "withdrawn" and leaves the
database. The history on GitHub still has it.

## How it is put together

- Test burns of the same kind of disc in the same drive add up, as your own do.
- For burns with the same speed and settings, it gives the error score in the middle, and the
  best and the worst.
- For drives, it says how many checks found that something works.

A program lets a result in if it is laid out as it should be and every number in it is
possible. One person can add 25 in a day, and more have to wait for a look. **Nobody checks
whether a result is true.** So look at how many there are, and make a test burn of your own if
it matters.

Error scores from different drives cannot be compared, because every drive counts in its own
way.

## For other programs

[burnish.json](https://github.com/doom1942/pitglyph/raw/database/burnish.json) has everything
in it that Burnish uses. [How it works](ARCHITECTURE.md#the-shared-database) describes it. The
folder `reports` has every result as it was shared.
