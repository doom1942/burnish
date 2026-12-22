# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Prints the release notes for a version: its part of the changelog, then how to
install it."""

import re
import sys
from pathlib import Path

INSTALL = """
## Installing

Download **PitGlyph.dmg**, open it, and drag PitGlyph into Applications. It needs macOS 13
or later and runs on Intel and Apple Silicon.

The first time you open it, macOS says it cannot check it. Open System Settings, choose
Privacy & Security, scroll down and click **Open Anyway**.
[More help](https://github.com/doom1942/pitglyph/blob/main/docs/troubleshooting.md)
"""


def notes(changelog, version):
    found = re.search(rf"^## {re.escape(version)} .*?\n(.*?)(?=^## |\Z)", changelog, re.S | re.M)
    if not found:
        sys.exit(f"CHANGELOG.md has nothing about {version}")
    return found.group(1).strip() + "\n" + INSTALL


if __name__ == "__main__":
    print(notes(Path("CHANGELOG.md").read_text(encoding="utf-8"), sys.argv[1]), end="")
