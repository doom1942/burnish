# The disc database

If somebody else has the same drive as you and has already burned the same kind of disc, why start from
nothing? Every disc that's burned and scanned says something, so there's a database for it that everyone
fills together. It's [on GitHub](https://github.com/doom1942/burnish/tree/database), and anyone can look at
it.

## What's in it for you

- **Auto** starts from it with your first disc of a kind. After that, your own discs count for more.
- **Burn by hand** lists what has worked for others, the best way first. Click one to burn like that. In the
  simple view, **Choose how to burn it** gets you there.
- **Your drive** knows [which of its hidden switches is HyperTuning](tuning.md#which-is-which) if somebody
  has already found out with one like it.
- Your drive gets warmed up by itself if a test of the same drive showed that it helps.

**Disc database** in the advanced view shows all of it.

![Burn by hand. Under "What has worked for others" are three ways to burn this DVD+R. The first one, 6x and then 4x from 3.23 GB, was used 178 times by 43 people](images/burn-by-hand.png)

*I made up the people and discs in this picture.*

If nobody has your exact firmware, Burnish goes by the same drive with another one, and tells you.

The app fetches the database once a day while it's open, and doesn't send anything about you for that. If you
don't want it to, turn off **Keep it up to date** on the same screen.

## Sharing yours

> [!NOTE]
> **Automatic sharing isn't switched on yet.** I still have to set up the place where results go. Until then, Burnish
> doesn't ask, and **Share** on a result opens a form on GitHub that's already filled in.

As soon as there's something to share, Burnish asks if it may do that automatically. It asks once. If you say
yes, it sends every result when it's done, plus the ones you already have. You don't need an account and
there's nothing to fill in. If you say no, nothing goes anywhere, unless you press **Share** on a result.
Changed your mind? It's **Share Results Automatically** in the Burnish menu.

| What's sent | |
|---|---|
| Always | The name of the drive with its firmware, the date, and the version of Burnish |
| About the disc | What kind it is, its maker's code, and how much was burned |
| Burn | The speed of each part, the switches, and how long the drive was warmed up. The error score and real speed of each part, whether every byte was right, and whether the burn broke off |
| Test burn | The speeds and switches it compared. For each stripe, where it was, its error score and its real speed |
| Warm-up test | The speed, the times, and the error scores of each burn |
| Drive check | How the drive is connected, the version of macOS, Intel or Apple Silicon, and what works |
| Your drive | Who made it, what it burns, how much it buffers, which settings it has, and which hidden switch turned out to be what |

It never sends what you burned, the names of discs or files, your name, or the drive's serial number. Burns of
CDs aren't shared yet.

**Nobody can tell which results are yours.** Each carries a code, so that results from the same person about
the same kind of disc can be told from everyone else's. Your Mac makes that code from a secret it never sends,
and a different one for every drive and every kind of disc. The flip side is that a single result can't be
found and taken out again later.

**How it gets there.** GitHub doesn't take anything from people without an account. So your results go to
[a small program at Cloudflare](../collector/README.md) first, and GitHub picks them up from there every hour.
Like anything on the internet, that program gets told the address a result comes from. It counts those in
memory for an hour so that nobody can flood it, and never writes one down.

Whatever you share is public, under the [same licence](../LICENSE) as Burnish.

## How it finds the best way

A program does this every hour. I don't have to look at anything, and neither does anyone else.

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

**Nobody checks whether a result is true**, so have a look at how often a way was used. Auto only starts from
it, and your own discs have the last word.

You can't compare error scores between drives. Each of them counts in its own way.

## If you want to use it in something else

[burnish.json](https://github.com/doom1942/burnish/raw/database/burnish.json) has everything that Burnish goes
by, and [the developer docs](ARCHITECTURE.md#the-shared-database) describe it. The results themselves are in
the folder `kinds`. Go ahead.
