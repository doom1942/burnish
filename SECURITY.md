# Security

## Reporting a problem

Please report security problems privately, with
[Report a vulnerability](https://github.com/doom1942/pitglyph/security/advisories/new).
Only the maintainer can see it. Include what an attacker could do, and how to
reproduce it.

Burnish is looked after by one person in their spare time. You will get an
answer, but it may take some days. You will be credited in the release notes
unless you would rather not be.

## Supported versions

Fixes go into the newest release only.

## What to know about Burnish

- It runs as you, never as root, and installs nothing in the background. The one
  exception is `burn --with growisofs`, which uses `sudo` and says so.
- It sends commands straight to optical drives. Only burning, erasing and the tests that burn a
  disc change anything. In the app, each of them takes a button that says so, and a second question
  if there is something on the disc. The command line needs `--yes`, and `--erase` to replace what is
  on a disc.
- It goes online for three things. Once a day, the app fetches the
  [disc database](docs/database.md) from GitHub, unless you turn that off under Disc database.
  Check for Updates asks GitHub for the newest version number. Neither sends anything about you.
- The third is sharing results, and only after you have said yes to it. They go to
  [a small program at Cloudflare](collector/README.md) that anyone can send something to, and from
  there to the database, where they are public. [What is in them](docs/database.md#sharing-your-results)
  does not say who you are or what you burned.
- What others share is only ever read as data. A program on GitHub lets in what it knows, with
  numbers that are possible. The most that false results can do is to have Burnish start with a
  speed that the drive offers, or with one of its own switches, and Burnish says where that comes
  from. Your own discs soon count for more.
- Each download has a checksum next to it, and a signed record of the source it was
  built from. To check one:
  `gh attestation verify Burnish.dmg --repo doom1942/pitglyph`
