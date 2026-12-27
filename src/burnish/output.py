# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""What a command shows: text for people, or events for programs. And what every test does."""

import json
import os
import time

from . import VERSION, mmc, signs, switches
from .drive import DriveError, open_drive, pick_drive


class Output:
    """Text for people, or events for programs."""

    def __init__(self, events):
        self.events = events
        self.saving = False         # the test is over, so it is too late to stop it
        self.burning = False        # a disc is lost if this ends, even if nobody listens any more
        self.names = {}             # of the burn switches of the drive that this is about, once they are known
        self._progress = False
        self._printing = self._pending = False
        self._stopped_at = None

    @property
    def stopped(self):
        """Whether someone has asked for a stop, so that nothing new should start."""
        return self._stopped_at is not None

    def interrupt(self, *_signal):
        """Ctrl-C or Stop. The first one ends the test, which then saves what it
        has. More of them are ignored for a while, so they cannot cut that short."""
        now = time.monotonic()
        if self.saving or (self._stopped_at and now - self._stopped_at < 10):
            return
        self._stopped_at = now
        if self._printing:          # half an event would be no use to anyone
            self._pending = True
        else:
            raise KeyboardInterrupt

    def say(self, text):
        self.event("log", text=text)
        self.hint(text)

    def hint(self, text):
        """Something only a person at a terminal needs to know."""
        if not self.events:
            self.end_progress()
            print(switches.translate(text, self.names), flush=True)

    def event(self, name, **data):
        if self.events:
            line = switches.translate(json.dumps({"event": name, **data}, separators=(",", ":")), self.names)
            self._printing = True
            try:
                print(line, flush=True)
            except BrokenPipeError:
                if not self.burning:
                    raise
            self._printing = False
            if self._pending:
                self._pending = False
                raise KeyboardInterrupt

    def progress(self, share, text, **data):
        if self.events:
            self.event("progress", share=round(share, 4), **data)
        else:
            print(f"\r{100 * share:5.1f}%  {text:60}", end="", flush=True)
            self._progress = True

    def end_progress(self):
        if self._progress:
            print()
            self._progress = False


# --------------------------------------------------------------------------
# in words

gb = mmc.size_text


def minutes(seconds):
    return f"{seconds / 60:.0f} min left" if seconds >= 90 else f"{seconds:.0f} s left"


def duration(seconds):
    if seconds >= 100 * 60:
        return f"{seconds / 3600:.1f} hours".replace(".0", "")
    return f"{seconds / 60:.0f} minutes" if seconds >= 90 else f"{seconds:.0f} seconds"


def sentence(text):
    return text[0].upper() + text[1:] + "."


def times(count, what):
    return f"{count} {what}{'' if count == 1 else 's'}"


def disc_line(disc):
    return f"{disc['type']}, {disc['manufacturer_code'] or 'no manufacturer code'}"


# --------------------------------------------------------------------------
# steps that many commands share

def take(args, out):
    """Find the drive, take the disc from macOS and open the drive. Returns both."""
    drive = pick_drive(args.device)
    out.names = signs.names(drive.name)
    return drive, open_drive(drive, args.unmount, out.say)


def readable_disc(details):
    disc = details["disc"]
    if not disc:
        raise DriveError(details["state"])
    if disc.get("disc_status") == "blank" or not disc.get("blocks"):
        raise DriveError("this disc is blank, so there is nothing to read")
    return disc


def new_record(test, drive_name, disc, end, **extra):
    keep = ("type", "kind", "profile", "manufacturer_code", "blocks", "layers", "book_type",
            "disc_status", "data_start_sector", "layer_0_end_sector")
    names = signs.names(drive_name)
    return {"format": 2, "test": test, "version": VERSION,
            "date": time.strftime("%Y-%m-%dT%H:%M:%S"), "drive": drive_name,
            "disc": {k: disc[k] for k in keep if k in disc}, "end": end, **({"names": names} if names else {}), **extra}


def finish(out, record, paths):
    out.end_progress()
    out.event("done", record=record, paths={k: os.path.abspath(p) for k, p in paths.items()})
    out.hint(f"Report: {paths['html']}")
