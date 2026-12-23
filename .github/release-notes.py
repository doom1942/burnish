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

Download **PitTools.dmg**, open it, and drag Pit Tools into Applications. It needs macOS 13
or later and runs on Intel and Apple Silicon.

The first time you open it, macOS says that Apple could not verify it. Click **Done**. Then
open System Settings, choose Privacy & Security, scroll down and click **Open Anyway**.
[More help](https://github.com/doom1942/pitglyph/blob/main/docs/troubleshooting.md)
"""


def unwrap(text):
    """Put each paragraph and list item on one line. GitHub keeps every line break
    in a release, unlike in a file."""
    return re.sub(r"(?<=\S)\n *(?![-#\s]|\d+\. )", " ", text)


def notes(changelog, version):
    found = re.search(rf"^## {re.escape(version)} .*?\n(.*?)(?=^## |\Z)", changelog, re.S | re.M)
    if not found:
        sys.exit(f"CHANGELOG.md has nothing about {version}")
    return unwrap(found.group(1).strip() + "\n" + INSTALL.rstrip()) + "\n"


if __name__ == "__main__":
    print(notes(Path("CHANGELOG.md").read_text(encoding="utf-8"), sys.argv[1]), end="")
