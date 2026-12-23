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
- It sends commands straight to optical drives. Only burns, test burns and warm-up tests write
  and erase, and the app asks before each of them. The command line needs `--yes`.
- It goes online for two things. Once a day, the app fetches the
  [disc database](docs/database.md) from GitHub, unless you turn that off under Disc database.
  Check for Updates asks GitHub for the newest version number. Neither sends anything about you.
- Sharing a result opens a form in your browser, and nothing is sent until you send it there.
  What is in it is public.
- What others share is only ever read as data. A program on GitHub lets in what it knows, with
  numbers that are possible. The most that a false result can do is to have Burnish choose a
  speed that the drive offers, or one of its own switches, and Burnish says where that comes
  from.
- Each download has a checksum next to it, and a signed record of the source it was
  built from. To check one:
  `gh attestation verify Burnish.dmg --repo doom1942/pitglyph`
