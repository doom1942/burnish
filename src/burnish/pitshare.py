# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""The commands for what everyone has found: looking at it, signing in with GitHub, and sharing."""

import json

from . import github, rank, shared, signs
from .drive import DriveError
from .output import times

WARNING = "GitHub says there that Burnish can act on your behalf. All it can do is write in its own project."


def cmd_share(args, out):
    """Share one saved result, or say what that would be, with a link for doing it by hand."""
    if args.send:
        if not shared.state()["account"]:
            raise DriveError("sign in with GitHub first: burnish sign-in")
        shared.send(args.result)
        out.event("shared", result=args.result)
        out.hint("Thank you. Everyone has it within a day.")
        return 0
    link, text = shared.link_for(args.result)
    out.event("share", url=link, text=text)
    out.hint(f"This would be shared:\n\n{text}\n\nTo do that, open this link and submit the form there:\n{link}")
    return 0


def cmd_sign_in(args, out):
    """Sign in with GitHub. That is what sharing takes, and a yes to it."""
    account = shared.state()["account"]
    if account:
        out.event("signed_in", account=account)
        out.hint(f"You are signed in as {account} already. To use another account, sign out first: burnish sign-out")
        return 0

    def show(code, page, seconds):
        out.event("code", code=code, page=page, seconds=seconds)
        out.hint(f"Open {page} and type in this code:\n\n  {code}\n\nThen press Authorize. {WARNING}")
    account = shared.sign_in(show)
    out.event("signed_in", account=account)
    out.hint(f"You are signed in as {account}.")
    return _send_and_say(out)


def cmd_sign_out(args, out):
    """Forget who is signed in, and share nothing any more."""
    account = shared.state()["account"]
    try:
        shared.sign_out(args.delete)
    except github.SignedOut as e:
        raise DriveError("GitHub does not know you any more, so it would not say whose results to delete. Sign in "
                         "again for that") from e
    out.event("sharing", **shared.state(), sent=0)
    out.hint(("You are signed out, and nothing is shared any more." if account else "Nobody was signed in.")
             + (" What you have shared is deleted within a few minutes." if args.delete else "")
             + (f"\nTo take the permission away as well: {github.WEB}/settings/apps/authorizations" if account else ""))
    return 0


def cmd_sharing(args, out):
    """Whether every result is shared by itself, and sending those that others do not have yet."""
    if args.what in ("on", "off"):
        shared.turn(args.what == "on")
    return _send_and_say(out, args.what in ("on", "now"))


def _send_and_say(out, is_wanted=True):
    sent = shared.send_all() if is_wanted else 0
    now = shared.state()
    out.event("sharing", **now, sent=sent)
    if now["on"]:
        out.hint("Every result is shared, and which settings your drive has, so that everyone's first disc of a kind "
                 "is a good one. What you burned is never in it. The app sends them by itself, and here it takes: "
                 "burnish sharing now\nTo stop that: burnish sharing off")
    else:
        out.hint("Nothing is shared by itself. To have every result shared" + (
            ": burnish sharing on" if now["account"] else ", sign in with GitHub: burnish sign-in"))
    if sent:
        out.say(f"Shared {times(sent, 'result')}.")
    return 0


def cmd_database(args, out):
    """What is in the shared database."""
    fetched = (args.update or args.update_if_old) and shared.update(args.update_if_old)
    if fetched and not args.json:
        out.say("Fetched what others have found.")
    data = shared.load()
    if data:
        data = {**data, "kinds": signs.translated(data["kinds"]), "burns": signs.translated(data["burns"])}
    out.event("database", database=data, page=shared.PAGE, fetched=bool(fetched))
    if args.json:
        print(json.dumps(data, indent=2))
        return 0
    if not data:
        out.hint("There is no copy of the database on this computer yet. To fetch it: burnish database --update")
        return 0

    def wanted(row):
        return all(word.lower() in " ".join(str(v) for v in row.values()).lower() for word in args.find)
    for title, rows, line in (
            ("The best way to burn", data["kinds"], lambda k: f"{k['disc']} {k['code']} in {k['drive']}: "
             f"{shared.in_short(k)}" + (f", from {times(k['tests'], 'test burn')}" if "options" not in k else
                                        "".join(f"\n    {o['name']}: {rank.in_words(o)}" for o in k["options"]))),
            ("How burns came out", data["burns"], lambda b: f"{b['disc']} {b['code']} in {b['drive']} at "
             f"{b['x'] or 0:g}x: error score {b['score']:g}, from {times(b['burns'], 'burn')}"),
            ("Drives", data["drives"], lambda d: f"{d['drive']}: error counts by {d['counts'] or 'no known command'}")):
        found = [line(row) for row in rows if wanted(row)]
        if found:
            out.hint(f"{title}\n  " + "\n  ".join(found))
    out.hint(f"All of it: {shared.PAGE}")
    return 0
