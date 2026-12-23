#!/usr/bin/env python3
# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Builds the disk image people download, build/PitTools.dmg. Run it with: make dmg

The app in it runs on Intel and Apple Silicon and carries its own Python, so
nothing else has to be installed. Building for both at once needs Xcode, not only
the Command Line Tools.

The app is signed for this Mac only, unless SIGN_IDENTITY names a Developer ID
certificate. With NOTARY_KEY, NOTARY_KEY_ID and NOTARY_ISSUER set too, Apple
checks it and it opens without a warning. See docs/releasing.md.
"""

import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "build"
APP = BUILD / "Pit Tools.app"
DMG = BUILD / "PitTools.dmg"

# A Python made to be moved around. The version and checksums are pinned.
LOCK = json.loads((ROOT / "app" / "python.json").read_text())
SHORT = ".".join(LOCK["version"].split(".")[:2])
SOURCE = "https://github.com/astral-sh/python-build-standalone/releases/download/{build}/{name}"
LICENCES = "https://raw.githubusercontent.com/astral-sh/python-build-standalone/{build}/{name}"
LICENCE_FILES = ("bzip2", "cpython", "expat", "libffi", "liblzma", "mpdecimal", "openssl-3", "zlib")

# Parts of the standard library that Pit Tools never uses
UNUSED = shutil.ignore_patterns(
    "asyncio", "concurrent", "config-*", "curses", "dbm", "ensurepip", "idlelib", "multiprocessing",
    "pydoc_data", "_pyrepl", "site-packages", "sqlite3", "test", "tkinter", "turtle.py", "turtledemo",
    "unittest", "venv", "wsgiref", "xmlrpc", "__pycache__", "LICENSE.txt", "_sysconfig*", "build-details.json",
    "_asyncio.*", "_codecs_*", "_curses*", "_dbm.*", "_interp*", "_lsprof.*", "_multi*", "_remote_debugging.*",
    "_sqlite3.*", "_test*", "_tkinter.*", "_uuid.*", "_xx*", "_zoneinfo.*", "_zstd.*", "readline.*", "xx*")


def run(*command, **kw):
    result = subprocess.run([str(c) for c in command], **kw)
    if result.returncode:
        sys.exit(f"{command[0]} failed with code {result.returncode}. {(result.stderr or b'').decode()}")


def download(url, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    run("curl", "--fail", "--location", "--silent", "--show-error", "--retry", "3", "--output", path, url)


def fetch_python(arch):
    """The unpacked Python for one kind of Mac."""
    name = f"cpython-{LOCK['version']}+{LOCK['build']}-{arch}-apple-darwin-install_only_stripped.tar.gz"
    archive, folder = BUILD / "python" / name, BUILD / "python" / arch
    if not archive.exists():
        download(SOURCE.format(build=LOCK["build"], name=name), archive)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != LOCK["sha256"][arch]:
        archive.unlink()
        sys.exit(f"The checksum of {name} is wrong, so it was not used.")
    shutil.rmtree(folder, ignore_errors=True)
    with tarfile.open(archive) as tar:
        tar.extractall(folder, filter="data")
    return folder / "python"


def programs(folder):
    """Every compiled file in a folder."""
    return sorted(p for p in folder.rglob("*") if p.is_file() and not p.is_symlink()
                  and p.open("rb").read(4) in (b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe"))


def add_python(destination):
    """Put one Python for both kinds of Mac in the app."""
    intel, apple = fetch_python("x86_64"), fetch_python("aarch64")
    library = Path("lib") / f"python{SHORT}"
    shutil.copytree(intel / library, destination / library, ignore=UNUSED)
    (destination / "bin").mkdir()
    shutil.copy(intel / "bin" / f"python{SHORT}", destination / "bin" / "python3")
    for path in programs(destination):
        inside = path.relative_to(destination)
        other = apple / ("bin/python" + SHORT if inside.name == "python3" else inside)
        run("lipo", "-create", path, other, "-output", path)
    for name in LICENCE_FILES:
        file = f"LICENSE.{name}.txt"
        download(LICENCES.format(build=LOCK["build"], name=file), destination / "licences" / file)


def compile_python(resources):
    """Compile ahead of time. The app must not change once it is signed."""
    run(resources / "python" / "bin" / "python3", "-I", "-m", "compileall", "-q", "--invalidation-mode",
        "unchecked-hash", resources / "python" / "lib", resources / "core")


def sign(app):
    identity = os.environ.get("SIGN_IDENTITY") or "-"
    options = [] if identity == "-" else ["--options", "runtime", "--timestamp"]
    for path in [*programs(app / "Contents" / "Resources"), app / "Contents" / "MacOS" / "macscsi", app]:
        run("codesign", "--force", "--sign", identity, *options, path, stderr=subprocess.PIPE)
    run("codesign", "--verify", "--deep", "--strict", app)


def notarise(path):
    """Have Apple check a disk image or a zipped app. Waits for the answer."""
    run("xcrun", "notarytool", "submit", path, "--wait", "--key", os.environ["NOTARY_KEY"],
        "--key-id", os.environ["NOTARY_KEY_ID"], "--issuer", os.environ["NOTARY_ISSUER"])


def make_dmg(checked):
    # Until Apple checks the app, the window also says how to open it
    background = "background.png" if checked else "background-unchecked.png"
    DMG.unlink(missing_ok=True)
    try:
        import dmgbuild
    except ImportError:
        sys.exit("dmgbuild is not installed. Run: python3 -m pip install -r app/requirements.txt")
    dmgbuild.build_dmg(str(DMG), "Pit Tools", settings={
        "format": "ULMO", "files": [str(APP)], "symlinks": {"Applications": "/Applications"},
        "icon": str(ROOT / "app" / "PitTools.icns"), "background": str(ROOT / "app" / "dmg" / background),
        "window_rect": ((200, 160), (660, 420)), "icon_size": 112, "text_size": 13,
        "icon_locations": {"Pit Tools.app": (180, 176), "Applications": (480, 176)}})


def main():
    if platform.system() != "Darwin":
        sys.exit("The app can only be built on a Mac.")
    run(ROOT / "app" / "build.sh", env={**os.environ, "UNIVERSAL": "1"})
    resources = APP / "Contents" / "Resources"
    add_python(resources / "python")
    compile_python(resources)
    sign(APP)
    check = bool(os.environ.get("NOTARY_KEY") and os.environ.get("SIGN_IDENTITY"))
    if check:
        zipped = BUILD / "PitTools.zip"
        run("ditto", "-c", "-k", "--keepParent", APP, zipped)
        notarise(zipped)
        run("xcrun", "stapler", "staple", APP)
    make_dmg(check)
    if check:
        run("codesign", "--force", "--sign", os.environ["SIGN_IDENTITY"], "--timestamp", DMG)
        notarise(DMG)
        run("xcrun", "stapler", "staple", DMG)
        run("spctl", "--assess", "--type", "open", "--context", "context:primary-signature", "--verbose", DMG)
    digest = hashlib.sha256(DMG.read_bytes()).hexdigest()
    (BUILD / "PitTools.dmg.sha256").write_text(f"{digest}  PitTools.dmg\n")
    print(f"Built {DMG.relative_to(ROOT)}, {DMG.stat().st_size / 1e6:.1f} MB, "
          f"{'checked by Apple' if check else 'not checked by Apple'}.")


if __name__ == "__main__":
    main()
