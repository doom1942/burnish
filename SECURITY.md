# Security

## Reporting a problem

Please report security problems privately, with
[Report a vulnerability](https://github.com/doom1942/pitglyph/security/advisories/new).
Only the maintainer can see it. Include what an attacker could do, and how to
reproduce it.

Pit Tools is looked after by one person in their spare time. You will get an
answer, but it may take some days. You will be credited in the release notes
unless you would rather not be.

## Supported versions

Fixes go into the newest release only.

## What to know about Pit Tools

- It runs as you, never as root, and installs nothing in the background. The one
  exception is `burn --with growisofs`, which uses `sudo` and says so.
- It sends commands straight to optical drives. The tests only read. Only Burn writes
  and erases. The app asks before it does, and the command line needs `--yes`.
- It goes online only when you choose Check for Updates, which asks GitHub for the
  newest version number.
- Each download has a checksum next to it, and a signed record of the source it was
  built from. To check one:
  `gh attestation verify PitTools.dmg --repo doom1942/pitglyph`
