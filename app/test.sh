#!/bin/sh
# Runs the app's self-check on the simulated drive, with an app or a disk image:
#   app/test.sh "build/Burnish.app"
#
# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
set -eu
target=$1
cd "$(dirname "$0")/.."
root=$(pwd)
rm -rf build/tour

place=$(mktemp -d)
inbox=
trap 'rm -rf "$place"; [ -z "$inbox" ] || kill "$inbox"' EXIT
case $target in
*.dmg)
    # As people do: open the image, copy the app out, close the image
    hdiutil attach "$target" -nobrowse -readonly -mountpoint "$place/image" >/dev/null
    cp -R "$place/image/Burnish.app" "$place/"
    hdiutil detach "$place/image" >/dev/null
    app="$place/Burnish.app"
    codesign --verify --deep --strict "$app"
    ;;
*) app=$target ;;
esac

# What is on the disc, and an image to burn over it
mkdir -p build/tour/files
mkfile -n 1g build/tour/disc
for n in 1 2 3 4 5 6 7 8; do head -c 50000000 /dev/urandom >"build/tour/files/Film $n.mov"; done
hdiutil makehybrid -quiet -udf -iso -joliet -default-volume-name HOLIDAY -o build/tour/holiday.iso build/tour/files

# A result of PitGlyph, as the app was called until version 0.8.0
command=$app/Contents/Resources/bin/burnish
mkdir -p build/tour/PitGlyph/Scans
MACSCSI=$root/build/macscsi-fake FAKE_BLOCKS=8192 "$command" quality --out-dir build/tour/PitGlyph/Scans >/dev/null

# A GitHub to sign in to, where the app then leaves results
python3 tests/inbox.py 8425 build/tour/sent &
inbox=$!
curl --silent --retry 50 --retry-delay 1 --retry-connrefused --max-time 60 --output /dev/null http://127.0.0.1:8425/user

# A Plextor, because the app can show the most with one. Once it has opened, another disc goes in. It also burns
# slower than it says. What others have shared comes from a file
MACSCSI=$root/build/macscsi-fake FAKE_MAKER=plextor FAKE_PACE=60 FAKE_BLOCKS=524288 FAKE_NEXT=1 FAKE_LASER=speed FAKE_SLOWER=1 FAKE_LOW_PACE=1 \
    FAKE_DISC_FILE=$root/build/tour/disc FAKE_KEPT=$root/build/tour/kept BURNISH_TOUR=$root/build/tour BURNISH_TOUR_IMAGE=$root/build/tour/holiday.iso \
    BURNISH_DATABASE=file://$root/tests/replies/database.json BURNISH_GITHUB=http://127.0.0.1:8425 \
    BURNISH_KEYCHAIN=$root/build/tour/keychain "$app/Contents/MacOS/Burnish"
# The one of PitGlyph, a full scan, one that was stopped, a quick one, one after the burn, and one that was cut
# short by quitting
test "$(find build/tour/results -name 'burnish-quality-*.json' | wc -l)" -eq 6
test ! -e build/tour/PitGlyph
# The copy is what was burned. Both discs with the files are the same, and hold them
head -c "$(stat -f %z build/tour/holiday.iso)" build/tour/copy.iso | cmp - build/tour/holiday.iso
cmp build/tour/disc build/tour/disc.2
mkdir build/tour/mounted
hdiutil attach build/tour/made.iso -nobrowse -readonly -mountpoint build/tour/mounted >/dev/null
diff -r build/tour/files build/tour/mounted/files
cmp build/tour/copy.iso build/tour/mounted/copy.iso
hdiutil detach build/tour/mounted >/dev/null
rm -rf build/tour/disc* build/tour/files build/tour/*.iso build/tour/mounted
# The drive check, the test burn, the burn that was scanned and what the drive says about itself were shared by
# themselves, and that once more after it had burned slower than it says. Nothing else says anything to others
grep -ho '"test": "[a-z]*"' build/tour/sent/*.json
test "$(find build/tour/sent -name '*.json' | wc -l)" -eq 5

# Auto: a DVD-RW to get to know the drive with, and then one blank DVD+R after the other. The hidden switches of this
# drive do what a Lite-On calls HyperTuning, Online HyperTuning and OverSpeed, in that order, and its SmartBurn is
# in the way
rm -rf build/tour-disc
mkdir -p build/tour-disc/files
film="build/tour-disc/Holiday film.iso"
for n in 1 2 3 4; do head -c 155000000 /dev/urandom >"build/tour-disc/files/Film $n.mov"; done
hdiutil makehybrid -quiet -udf -iso -joliet -default-volume-name HOLIDAY -o "$film" build/tour-disc/files
MACSCSI=$root/build/macscsi-fake FAKE_PACE=60 FAKE_BLOCKS=524288 FAKE_DISC=dvd FAKE_NEXT=dvd+r FAKE_LASER=turns,smart \
    FAKE_SIGNS=hos FAKE_LASER_PACE=5 FAKE_LOW_PACE=1 FAKE_DISC_FILE=$root/build/tour-disc/disc BURNISH_TOUR=$root/build/tour-disc BURNISH_TOUR_OF=disc \
    BURNISH_TOUR_IMAGE="$root/$film" BURNISH_DATABASE=file://$root/tests/replies/database.json "$app/Contents/MacOS/Burnish"
for n in 2 3; do head -c "$(stat -f %z "$film")" "build/tour-disc/disc.$n" | cmp - "$film"; done
rm -rf build/tour-disc/disc* build/tour-disc/files "$film"

# The command line tool inside the app, by its own name and through a link
ln -sf "$(cd "$(dirname "$command")" && pwd)/burnish" build/burnish-link
MACSCSI=$root/build/macscsi-fake build/burnish-link list | grep SDRW-08D2S-U
"$command" --version

# Running it must not have changed the app, or it would no longer open
codesign --verify --deep --strict "$app"
echo "The app passed."
