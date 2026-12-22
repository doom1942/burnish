#!/bin/sh
# Builds build/PitGlyph.app. Run it with: make app
#
# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
set -eu
cd "$(dirname "$0")/.."
app=build/PitGlyph.app
version=$(sed -n 's/^VERSION = "\(.*\)"/\1/p' src/pitglyph/__init__.py)

swift build --configuration release --package-path app
products=$(swift build --configuration release --package-path app --show-bin-path)

rm -rf "$app"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources/core/pitglyph"
cp "$products/PitGlyph" build/macscsi "$app/Contents/MacOS/"
cp src/pitglyph.py "$app/Contents/Resources/core/"
cp src/pitglyph/*.py "$app/Contents/Resources/core/pitglyph/"
cp app/PitGlyph.icns LICENSE NOTICE "$app/Contents/Resources/"
sed "s/VERSION/$version/" app/Info.plist > "$app/Contents/Info.plist"

# Signed for this Mac only. Apple Silicon does not run unsigned programs.
codesign --force --sign - "$app/Contents/MacOS/macscsi"
codesign --force --sign - "$app"
echo "Built $app. To install it, drag it to Applications."
