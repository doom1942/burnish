# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Signing in with GitHub, and writing a comment there for whoever did.

GitHub takes nothing from people it does not know, so sharing results needs this. Burnish asks
GitHub for a short code, the person types that in on GitHub's website, and GitHub gives Burnish
a key. The password never comes near Burnish. The key can do what both the person and the
"GitHub App" of this project may do, which is to write in the issues of this one project. It
lasts eight hours, and comes with another one that gets the next.

There is no secret in here. CLIENT only says which app is asking, and everyone may know it.

curl does the talking, because it comes with macOS and trusts whom the Mac trusts. The key is
kept in the Keychain. Neither ever stands in the arguments of a program, where others who use
the same Mac could read it.
"""

import base64
import contextlib
import json
import os
import subprocess
import time
import urllib.parse

from . import VERSION
from .drive import DriveError

CLIENT = "Iv23liOPybqLrCx0FHvw"
PROJECT, NUMBER = "doom1942/burnish", 1505639847    # its name, which can change, and its number, which cannot
WEB, API = "https://github.com", "https://api.github.com"
ENTRY = "Burnish: GitHub"       # what the key is called in the Keychain
EARLY = 300                     # seconds before a key runs out in which it is not used any more
WAIT = 30                       # seconds for an answer


class SignedOut(DriveError):
    """Nobody is signed in, or not any more."""


class Refused(DriveError):
    """GitHub did not take it. `never` says whether trying again is no use."""

    def __init__(self, message, never=False):
        super().__init__(message)
        self.never = never


# --------------------------------------------------------------------------
# asking GitHub

def _place(usual):
    """A test has a GitHub of its own."""
    return os.environ.get("BURNISH_GITHUB") or usual


def _quoted(text):
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _ask(address, body, *headers):
    """Send something. Returns (status, answer). Status 0 means that GitHub cannot be reached."""
    only = _quoted("=http" if address.startswith("http://127.0.0.1:") else "=https")
    lines = ["silent", "location", f"max-time = {WAIT}", f"proto = {only}", f"proto-redir = {only}",
             'write-out = "\\n%{http_code}"', f"user-agent = {_quoted('Burnish/' + VERSION)}",
             *(f"header = {_quoted(h)}" for h in ("Accept: application/json", *headers)), f"url = {_quoted(address)}"]
    if body is not None:
        lines.append(f"data-binary = {_quoted(body)}")
    try:
        done = subprocess.run(["curl", "--config", "-"], input="\n".join(lines).encode("utf-8"), capture_output=True,
                              timeout=2 * WAIT)
        answer, _line, status = done.stdout.decode("utf-8", "replace").rpartition("\n")
        status = int(status or 0)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return 0, {}
    try:
        found = json.loads(answer)
    except ValueError:
        found = {}
    return status, found if isinstance(found, dict) else {}


def _sign_in_step(what, **fields):
    status, answer = _ask(f"{_place(WEB)}/login/{what}", urllib.parse.urlencode({"client_id": CLIENT, **fields}))
    if not status:
        raise DriveError("GitHub cannot be reached. Check the connection to the internet")
    return answer


# --------------------------------------------------------------------------
# the key

def _security(*arguments, typed=None):
    """Apple's program for the Keychain. What is typed into it is seen by nobody else."""
    return subprocess.run(["/usr/bin/security", *arguments], input=typed, capture_output=True, text=True)


def _keep(key, account):
    """Remember the key, and whose it is."""
    text = base64.b64encode(json.dumps({**key, "account": account}).encode("utf-8")).decode("ascii")
    file = os.environ.get("BURNISH_KEYCHAIN")               # a test must not touch a real Keychain
    if file:
        with open(os.open(file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="ascii") as f:
            f.write(text)
        return
    done = _security("-i", typed=f'add-generic-password -U -s "{ENTRY}" -a "Burnish" -l "{ENTRY}" -w "{text}"\n')
    if done.returncode or _kept() is None:
        raise DriveError("the Keychain did not take the key from GitHub, so you are not signed in")


def _kept():
    """The key as {"key", "until", "renew", "account"}, or None if nobody is signed in."""
    file = os.environ.get("BURNISH_KEYCHAIN")
    with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
        if file:
            with open(file, encoding="ascii") as f:
                text = f.read()
        else:
            text = _security("find-generic-password", "-s", ENTRY, "-a", "Burnish", "-w").stdout
        found = json.loads(base64.b64decode(text, validate=False))
        return {name: found[name] for name in ("key", "until", "renew", "account")}
    return None


def _key_in(answer):
    """The key in an answer of GitHub."""
    lasts = answer.get("expires_in")                        # one that does not run out says nothing about it
    return {"key": answer["access_token"], "until": time.time() + lasts if lasts else None,
            "renew": answer.get("refresh_token")}


def _renewed(kept):
    """The next key. GitHub takes the old ones back then."""
    if not kept["renew"]:
        raise SignedOut("GitHub does not know you any more. Sign in again")
    answer = _sign_in_step("oauth/access_token", grant_type="refresh_token", refresh_token=kept["renew"])
    if "access_token" not in answer:
        # Nobody has used Burnish for half a year, or the permission was taken away. The second one is what GitHub says
        # to a key that it does not know any more
        if answer.get("error") in ("bad_refresh_token", "incorrect_client_credentials"):
            raise SignedOut("your sign-in with GitHub has run out. Sign in again")
        raise DriveError("GitHub gave no answer that makes sense. Try again later")
    key = _key_in(answer)
    _keep(key, kept["account"])
    return {**key, "account": kept["account"]}


# --------------------------------------------------------------------------
# signing in and out

def sign_in(show):
    """Have someone sign in. `show` gets the code, the page to type it in on, and for how many seconds it is good.
    Returns the name of the account and its number, which stays when the name changes."""
    begun = _sign_in_step("device/code")
    try:
        code, page, device = begun["user_code"], begun["verification_uri"], begun["device_code"]
        pause, good_for = begun.get("interval", 5), begun.get("expires_in", 900)
    except KeyError as e:
        raise DriveError("GitHub gave no code to sign in with. Try again later") from e
    if not page.startswith((WEB + "/", _place(WEB) + "/")):
        raise DriveError("GitHub sent an address that is not its own")
    show(code, page, good_for)
    until = time.monotonic() + good_for
    while time.monotonic() < until:
        time.sleep(pause)
        answer = {}
        with contextlib.suppress(DriveError):               # it may be out of reach for a moment
            answer = _sign_in_step("oauth/access_token", device_code=device, repository_id=NUMBER,
                                   grant_type="urn:ietf:params:oauth:grant-type:device_code")
        if "access_token" in answer:
            return _found_out(_key_in(answer))
        problem = answer.get("error")
        if problem == "access_denied":
            raise Refused("you have pressed Cancel on GitHub")
        if problem == "expired_token":
            break
        if problem == "slow_down":
            pause = max(pause + 5, answer.get("interval", 0))
        elif problem not in ("authorization_pending", None):
            raise Refused("GitHub does not let Burnish sign anyone in at the moment")
    raise Refused("the code has run out. Try again with a new one")


def _found_out(key):
    """Whose key it is. Then it can be kept."""
    status, answer = _ask(_place(API) + "/user", None, f"Authorization: Bearer {key['key']}")
    if status != 200 or not isinstance(answer.get("login"), str) or not isinstance(answer.get("id"), int):
        raise Refused("GitHub did not say who has signed in. Try again")
    _keep(key, answer["login"])
    return answer["login"], answer["id"]


def sign_out():
    """Forget the key. GitHub keeps the permission until it is taken away there."""
    file = os.environ.get("BURNISH_KEYCHAIN")
    if file:
        with contextlib.suppress(OSError):
            os.remove(file)
    else:
        _security("delete-generic-password", "-s", ENTRY, "-a", "Burnish")


# --------------------------------------------------------------------------
# writing

def comment(issue, text):
    """Write a comment on an issue of this project, for whoever is signed in."""
    kept = _kept()
    if not kept:
        raise SignedOut("nobody is signed in")
    if kept["until"] and kept["until"] - EARLY < time.time():
        kept = _renewed(kept)
    address, body = f"{_place(API)}/repos/{PROJECT}/issues/{issue}/comments", json.dumps({"body": text})
    status, answer = _write(address, body, kept)
    if status == 401:                                       # it was taken back before its time
        status, answer = _write(address, body, _renewed(kept))
    if status == 201:
        return
    if status == 401:
        raise SignedOut("GitHub does not know you any more. Sign in again")
    if not status:
        raise DriveError("GitHub cannot be reached")
    raise Refused(f"GitHub did not take it: {answer.get('message') or status}", never=status == 422)


def _write(address, body, kept):
    return _ask(address, body, f"Authorization: Bearer {kept['key']}", "Content-Type: application/json",
                "X-GitHub-Api-Version: 2022-11-28")
