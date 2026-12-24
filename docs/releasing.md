# Releasing

Notes for whoever makes a release, which so far means me.

## A new version

1. Set `VERSION` in `src/burnish/__init__.py`.
2. Add a section to the top of `CHANGELOG.md`. That becomes the release notes.
3. Open a pull request and merge it.

The [Release](../.github/workflows/release.yml) workflow sees the new number, builds the disk image, runs every test on the
app inside it, and publishes it. If a test fails, nothing gets published. If GitHub was having a bad day, choose Re-run
failed jobs.

A release can't be changed once it's out. If something's wrong with it, release the next number.

Pull requests build the disk image too. It's attached to the CI run for a week, so that people can try a change before
it's released.

## What people get

| File | |
|---|---|
| `Burnish.dmg` | The app, for Intel and Apple Silicon |
| `Burnish.dmg.sha256` | Its checksum |

GitHub also keeps a signed record of the commit and the workflow that built the disk image.
`gh attestation verify Burnish.dmg --repo doom1942/pitglyph` checks it.

To build the same thing on your own Mac, you need Xcode:

```sh
python3 -m pip install -r app/requirements.txt
make dmg
make dmg-test
```

## Having Apple check the app

Until this is set up, people have to allow the app in System Settings the first time. It takes a membership of the
[Apple Developer Program](https://developer.apple.com/programs/), which costs money every year.

1. In Xcode or on Apple's website, create a **Developer ID Application** certificate. Export it from Keychain Access as a
   `.p12` file with a password.
2. In App Store Connect, under Users and Access, Integrations, create a team key with the Developer role. Download the
   `.p8` file.
3. In the repository's settings, open Environments, `release`, and add these secrets:

| Secret | |
|---|---|
| `APPLE_CERTIFICATE` | The `.p12` file: `base64 -i certificate.p12 \| pbcopy` |
| `APPLE_CERTIFICATE_PASSWORD` | Its password |
| `APPLE_NOTARY_KEY` | The text of the `.p8` file |
| `APPLE_NOTARY_KEY_ID` | The key's ID |
| `APPLE_NOTARY_ISSUER` | The issuer ID above the list of keys |

The next release is then signed and checked. Take the part about the first time out of the README and
`docs/troubleshooting.md` afterwards.

**None of this has ever run**, because it needs the certificate. If it fails, the release stops before anything is
published.

## The Python inside the app

`app/python.json` pins the version and the checksums. To update it, pick a newer
[release](https://github.com/astral-sh/python-build-standalone/releases) and take the checksums of the two
`apple-darwin-install_only_stripped.tar.gz` files from its `SHA256SUMS`. Do that whenever Python has a security release.
