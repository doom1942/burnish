# The disc database

Every disc that is burned and scanned says something about its drive, and about that kind of
disc. So there is a database that everyone fills together. It is
[on GitHub](https://github.com/doom1942/pitglyph/tree/database), for anyone to look at.

## What you get from it

- **Auto** starts from it with the first disc of a kind that you burn. After that, your own discs
  count for more.
- **Burn by hand** lists the ways that have worked for others with the same drive and the same kind
  of disc, the best one first. Click on one to burn like that, or set everything yourself. From the
  simple view, **Choose how to burn it** takes you there.
- **Warm the drive up first** is on by itself if a test of the same drive showed that it
  helps. Here too, a test of your own comes first.
- **Disc database** shows all of it. It is in the advanced view.

![Burn by hand. Under "What has worked for others" are three ways to burn this DVD+R. The first one, 6x and then 4x from 3.23 GB, was used 178 times by 43 people](images/burn-by-hand.png)

*The people and discs in this picture are made up.*

If nobody has a drive with the same firmware, Burnish goes by the same model with another one,
and says so.

The app fetches the database once a day while it is open. Nothing about you is sent for that. To
stop it, turn off **Keep it up to date** on that screen.

## Sharing your results

Once there is something to share, Burnish asks whether it may do that automatically. It asks only
once. If you say yes, it sends each result when it is done, and those that you have already. It
takes no account and no form. If you say no, nothing is sent, unless you press **Share** on a
result. To change your mind, use **Share Results Automatically** in the Burnish menu.

| What is sent | |
|---|---|
| Always | The name of the drive with its firmware, the date, and the version of Burnish |
| Of the disc | What kind it is, its maker's code, and how much was burned |
| Burn | The speed of each part, the hidden switches, and how long the drive was warmed up. The error score and the real speed in each part, whether every byte was right, and whether the burn broke down |
| Test burn | The speeds and switches that it compared. For each stripe, where it was, its error score and its real speed |
| Warm-up test | The speed, the times, and the error scores of each burn |
| Drive check | How the drive is connected, the version of macOS, Intel or Apple Silicon, and what works |

What you burned, the names of discs and files, your name and the drive's serial number are never
sent. Burns of CDs are not shared yet.

**Nobody can tell whose a result is.** It carries a code, so that results about the same kind of
disc from the same person can be told from those of others. Your Mac makes the code from a secret
that it never sends, and makes another one for every drive and every kind of disc. That also means
that a single result cannot be found and taken out again later.

**How it gets there.** GitHub takes nothing from people without an account. So a result goes to a
small program at Cloudflare first, [the collector](../collector/README.md). It holds what it gets
until a program on GitHub fetches it, which happens every hour. Like everything on the internet,
it is told the address that a result comes from. It counts those in memory for an hour, so that
nobody can flood it, and never writes one down.

What you share is public, and under the [same licence](../LICENSE) as Burnish.

## How the best way is found

A program does this every hour, and nobody has to look at anything:

1. **It checks each result.** If a number in it is not possible, or if there is anything in it that
   does not belong there, it is thrown away.
2. **It puts discs together that were burned alike.** They had the same speeds one after the other,
   and changed them at about the same place, or in places that should leave as many errors. That
   makes one way to burn. It keeps the best of them, and counts how often all of them were used.
3. **It works out how many errors each way leaves.** That goes by every part of every disc, in the
   same way as [with your own discs](tuning.md#auto). If the discs of one way still came out better
   or worse than that, it counts too.
4. **It puts them in order.** Fewer errors come first. A way comes later if there is little to go
   by, or if discs went wrong with it. If two are as good as each other, the one that was used more
   often comes first.

What comes of it is, for example: "6x, then 4x from 3.2 GB. Used 200 times by 40 people, with very
good results: error score 47, and 198 of 200 discs were right". A disc is right if every byte on it
is what was burned.

One lucky disc does not come first, because nobody can say yet whether that was luck. And nobody
can decide much alone. Only the latest 12 discs of each person count for what is best, and it also
has to be best without the discs of anyone who has sent many of them.

The database keeps the latest 250 results about each kind of disc in each drive. Older ones are
only counted.

**Nobody checks whether a result is true.** So look at how often a way was used. Auto only starts
from it, and your own discs have the last word.

Error scores from different drives cannot be compared, because every drive counts in its own
way.

## For other programs

[burnish.json](https://github.com/doom1942/pitglyph/raw/database/burnish.json) has everything
in it that Burnish uses. [How it works](ARCHITECTURE.md#the-shared-database) describes it. The
folder `kinds` has the results themselves.
