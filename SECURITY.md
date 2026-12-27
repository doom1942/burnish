# Security

## Found something?

Please tell me in private, with
[Report a vulnerability](https://github.com/doom1942/burnish/security/advisories/new). Nobody else can see it. Say what
somebody could do with it, and how to reproduce it.

I look after Burnish by myself, in my spare time. You'll get an answer, but it may take a few days. I'll credit you in the
release notes, unless you'd rather I didn't.

Fixes go into the newest release only.

## What Burnish does and doesn't do

- **It runs as you**, never as root, and leaves nothing running in the background. The one exception is
  `burn --with growisofs`. That uses `sudo`, and says so.
- **It sends commands straight to your drive.** Only burning, erasing, closing and the tests that burn a disc change
  what's on it. In the app, each of those has a button that says so, and asks again if there's something on the disc. The
  command line wants `--yes`, and `--erase` to replace anything.
- **It can change settings of the drive.** The burn switches are put back after every burn, and the others stay the way
  you set them. A drive only lets you change its DVD region five times, so Burnish warns you before it does. It never
  touches the firmware.
- **It goes online for three things**, and only ever talks to GitHub. Once a day it fetches the
  [disc database](docs/database.md), unless you turn that off. **Check for Updates** asks for the newest version number.
  Neither sends anything about you.
- **The third is sharing results**, and only after you've signed in with GitHub. Burnish never sees your password. GitHub
  gives it a key that can only write in the issues of this project, and it keeps that in your Keychain. What you share is
  public. [It doesn't say](docs/database.md#sharing-yours) what you burned, and the database doesn't say who you are.
- **What others share is only ever read as data.** A program on GitHub lets in what it knows, with numbers that can be
  true. The worst that false results can do is to have Burnish start with a speed that your drive offers, or with one of
  its own switches, or call a switch by the wrong name. Burnish says where it got that from, and your own discs soon count
  for more.
- **You can check a download.** There's a checksum next to it, and GitHub keeps a signed record of the source it was built
  from: `gh attestation verify Burnish.dmg --repo doom1942/burnish`
