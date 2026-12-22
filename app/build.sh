#!/bin/sh
# Builds build/PitGlyph.app for this Mac. Run it with: make app
# With UNIVERSAL=1 it runs on Intel and Apple Silicon, which needs Xcode.
#
# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
set -eu
cd "$(dirname "$0")/.."
app=build/PitGlyph.app
version=$(sed -n 's/^VERSION = "\(.*\)"/\1/p' src/pitglyph/__init__.py)

swift_build() {
    if [ -n "${UNIVERSAL:-}" ]; then
        set -- --arch arm64 --arch x86_64 "$@"
    fi
    swift build --configuration release --package-path app "$@"
}

if [ -n "${UNIVERSAL:-}" ]; then
    make --always-make helper ARCHS="-arch x86_64 -arch arm64"
else
    make helper
fi
swift_build
products=$(swift_build --show-bin-path)

rm -rf "$app"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources/core/pitglyph" "$app/Contents/Resources/bin"
cp "$products/PitGlyph" build/macscsi "$app/Contents/MacOS/"
cp src/pitglyph.py "$app/Contents/Resources/core/"
cp src/pitglyph/*.py "$app/Contents/Resources/core/pitglyph/"
cp app/pitglyph "$app/Contents/Resources/bin/"
cp app/PitGlyph.icns LICENSE NOTICE THIRD_PARTY_NOTICES.md "$app/Contents/Resources/"
sed "s/VERSION/$version/" app/Info.plist > "$app/Contents/Info.plist"

# Signed for this Mac only. Apple Silicon does not run unsigned programs.
codesign --force --sign - "$app/Contents/MacOS/macscsi"
codesign --force --sign - "$app"
echo "Built $app. To install it, drag it to Applications."
