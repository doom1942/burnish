# The disc database

If somebody else has the same drive as you and has already burned the same kind of disc, why start from
nothing? Every disc that's burned and scanned says something, so there's a database for it that everyone
fills together.

It's give and take. [Sign in with GitHub](#sharing-yours), and you get what others have found, and they get what
you find. If you'd rather not, Burnish still burns, copies and tests your discs. It just has to find everything out
by itself.

## What's in it for you

- **Auto** starts from it with your first disc of a kind. After that, your own discs count for more.
- **Burn by hand** lists what has worked for others, the best way first. Click one to burn like that. In the
  simple view, **Choose how to burn it** gets you there.
- **Your drive** knows [which of its hidden switches is HyperTuning](tuning.md#which-is-which) if somebody
  has already found out with one like it.
- Your drive gets warmed up by itself if a test of the same drive showed that it helps.
- If somebody has found out that your drive [burns slower than it says](tuning.md#slower-than-it-says), you can pick those
  speeds right away.

**Disc database** in the advanced view shows all of it.

![Burn by hand. Under "What has worked for others" are three ways to burn this DVD+R. The first one, 6x and then 4x from 3.23 GB, was used 178 times by 43 people, and everyone who tried it got about the same](images/burn-by-hand.png)

*I made up the people and discs in this picture.*

If nobody has your exact firmware, Burnish goes by the same drive with another one, and tells you.

The app fetches the database once a day while it's open, and doesn't send anything about you for that. If you
don't want it to, turn off **Keep it up to date** on the same screen.

It's all [on GitHub](https://github.com/doom1942/burnish/tree/database) and in the open, so anyone can look at it
there. The sign-in isn't a lock, then. It's a deal.

## Is it true?

I can't check that, and the program that takes the results in only knows whether the numbers make sense. So
Burnish doesn't take anybody's word for it.

**You can check it on your drive.** Put in a disc of the same kind and pick **Check on my drive**, in Burn by hand or
in the Disc database. That opens a [test burn](tuning.md#test-burns). It tries every speed on that one disc, counts
the errors, and tells you if what others have found is right for your drive too. A DVD-RW or DVD+RW can be used again
afterwards.

**Every disc you burn checks it as well**, as long as its errors get counted. With your first one of a kind, Burnish
says what others got and what you got.

**The database counts how many people got the same.** Next to a way to burn it says something like "All 4 people who
tried it got about the same". That means at most twice as many errors, because even two discs from one pack can
differ by a third. With an error score under 50 it makes no difference any more.

**One person alone is only a hint.** Auto then tries other speeds on your first disc too, and doesn't go straight for
theirs. That takes two people who got the same. A GitHub account counts as one person, on however many Macs.

And your own discs always have the last word.

## Sharing yours

The first time you open Burnish, it asks if you want to sign in with GitHub. If you do, it shares every result
when it's done, plus the ones you already have, and you never have to think about it again. If you don't,
nothing goes anywhere, and you don't see what others have found. Changed your mind? **Sign In with GitHub** and
**Sign Out** are in the Burnish menu.

**Signing in takes a minute.** Burnish shows you a short code. You type that in on GitHub and press
**Authorize**. Burnish never sees your password. GitHub says there that Burnish can "act on your behalf", which
sounds like a lot, but all it can do is write in the issues of this project. You can
[take that back](https://github.com/settings/apps/authorizations) whenever you like.

| What's sent | |
|---|---|
| Always | The name of the drive with its firmware, the date, and the version of Burnish |
| About the disc | What kind it is, its maker's code, and how much was burned |
| Burn | The speed of each part, the switches, and how long the drive was warmed up. The error score and real speed of each part, whether every byte was right, and whether the burn broke off |
| Test burn | The speeds and switches it compared. For each stripe, where it was, its error score and its real speed. If it tried [each switch of the drive](tuning.md#do-they-help) first, the error scores of those burns |
| Warm-up test | The speed, the times, and the error scores of each burn |
| Drive check | How the drive is connected, the version of macOS, Intel or Apple Silicon, and what works |
| Your drive | Who made it, what it burns, how much it buffers, which settings it has, which hidden switch turned out to be what, and whether it burns a DVD-RW [slower than it says](tuning.md#slower-than-it-says) |

It never sends what you burned, the names of discs or files, or the drive's serial number. Burns of CDs aren't
shared yet.

**Can people see that it was you?** For about a minute. Burnish leaves your results as a comment on
[one issue](https://github.com/doom1942/burnish/issues/36), and GitHub puts your name next to it, as on any
comment. Anyone can read it there, and GitHub mails it to whoever follows that issue. A program then takes it into
the database and deletes the comment.

The database has no names. Each result in it carries a code, so that nobody counts twice. The first three letters come
from your account, and tens of thousands of other accounts have the same three. The rest comes from a secret on your
Mac.

**Need a break?** Untick **Share Results Automatically** in the Burnish menu. You stay signed in, and nothing goes out
until you tick it again.

**Want yours deleted?** Choose **Sign Out** in the Burnish menu, then **Sign Out and Delete Them**. A few minutes
later they're out of the database. Older versions of it are still in its history on GitHub, without your name.

**Only want to share one?** You don't have to sign in for that. Press **Share** on it and open the form. That one stays
on GitHub, with your name on it.

Why sign in at all? Because GitHub doesn't take anything from people it doesn't know, and I don't want to run a
server for this. The upside is that anybody who wants to pass for a hundred people needs a hundred accounts.

Whatever you share is public, under the [same licence](../LICENSE) as Burnish.

## How it finds the best way

A program does this whenever something new comes in. I don't have to look at anything, and neither does anyone
else.

1. **It checks every result.** If a number in it can't be true, or there's something in it that doesn't belong
   there, out it goes.
2. **It puts discs together that were burned alike**: the same speeds in the same order, changed at about the
   same place, or in places that should leave about as many errors. That's one way to burn. It keeps the best
   version and counts how often all of them were used.
3. **It works out how many errors each way leaves**, from every part of every disc. That's the same sum as for
   [your own discs](tuning.md#auto). If the discs of one way keep coming out better or worse than the sum says,
   that counts too.
4. **It puts them in order.** Fewer errors come first. A way drops back if there's little to go by, or if discs
   went wrong with it. If two are as good as each other, the more popular one wins.

You then see something like "6x, then 4x from 3.2 GB. Used 200 times by 40 people, with very good results:
error score 47, and 198 of 200 discs were right". A disc is right if every byte on it is.

One lucky disc doesn't go straight to the top, because nobody can tell yet whether it was luck. And no one
person can decide much. Only your latest 12 discs of a kind count, and a way also has to be the best without the
discs of anyone who has sent a lot of them.

The latest 250 results about each kind of disc in each drive are kept. Older ones are only counted.

You can't compare error scores between drives. Each of them counts in its own way.

## If you want to use it in something else

[burnish.json](https://github.com/doom1942/burnish/raw/database/burnish.json) has everything that Burnish goes
by, and [the developer docs](ARCHITECTURE.md#the-shared-database) describe it. The results themselves are in
the folder `kinds`. Go ahead.
