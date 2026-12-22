#!/bin/sh
# Runs the app's self-check on the simulated drive, with an app or a disk image:
#   app/test.sh build/PitGlyph.app
#
# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
set -eu
target=$1
cd "$(dirname "$0")/.."
root=$(pwd)
rm -rf build/tour

case $target in
*.dmg)
    # As people do: open the image, copy the app out, close the image
    place=$(mktemp -d)
    trap 'rm -rf "$place"' EXIT
    hdiutil attach "$target" -nobrowse -readonly -mountpoint "$place/image" >/dev/null
    cp -R "$place/image/PitGlyph.app" "$place/"
    hdiutil detach "$place/image" >/dev/null
    app=$place/PitGlyph.app
    codesign --verify --deep --strict "$app"
    ;;
*) app=$target ;;
esac

# A Plextor, because the app can show the most with one
MACSCSI=$root/build/macscsi-fake FAKE_MAKER=plextor FAKE_PACE=60 FAKE_BLOCKS=524288 PITGLYPH_TOUR=$root/build/tour \
    "$app/Contents/MacOS/PitGlyph"
# One full scan, one that was stopped, and one that was cut short by quitting
test "$(find build/tour/scans -name 'pitglyph-quality-*.json' | wc -l)" -eq 3

# The command line tool inside the app, by its own name and through a link
command=$app/Contents/Resources/bin/pitglyph
ln -sf "$(cd "$(dirname "$command")" && pwd)/pitglyph" build/pitglyph-link
MACSCSI=$root/build/macscsi-fake build/pitglyph-link list | grep SDRW-08D2S-U
"$command" --version

# Running it must not have changed the app, or it would no longer open
codesign --verify --deep --strict "$app"
echo "The app passed."
