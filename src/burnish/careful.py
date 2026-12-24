# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""A burn that checks itself on the way.

Every few hundred megabytes, the drive finishes what it is writing and counts the errors in
the last stretch. If there are too many, or the drive's buffer ran low, the burn goes on at
the next slower speed. It stays there, because errors mostly get worse towards the edge, and
trying again would cost another bad stretch. It never goes below half of the speed that it
started with: many discs are not made for very slow burns either. Lite-On's SmartBurn and
Plextor's PoweRec do something like it inside the drive.

Only a DVD+R and a DVD+RW can do this, because they can go on exactly where they paused.
"""

from . import mmc, writer
from .drive import DriveError
from .forge import CLEAR, MB, Counter, figures

LEG = 384 * MB              # how much to burn between two checks
SAMPLE = 16 * MB            # how much of it to look at
TOO_MANY = 70               # a score that always means to slow down
RISING = 30                 # or this, if it is also twice what the stretch before had
STARVED = 30                # percent of the drive's buffer. If it has less for a fifth of the time, the Mac
                            # does not keep up. A moment does not count: a real drive with a small buffer
                            # had less than that now and then in good burns too


def problem_with(disc):
    """Why a burn of this disc cannot check itself, or None."""
    if disc["profile"] not in writer.WITHOUT_GAPS:
        return f"a {mmc.short_name(disc['type'])} is burned in one go, so it cannot be checked on the way"
    if not writer.offered_speeds(disc):
        return "the drive does not list its write speeds for this disc, so the burn could not slow down"
    return None


def stops_for(sectors):
    """Where to pause. The last stretch is never a tiny one."""
    return list(range(LEG, sectors - LEG // 4, LEG))


class Guard:
    """Decides how fast the next stretch may go. `speeds` is [(x, kB/s)] from fast to slow, and
    `parts` the speed that each part of the burn should have: [(first sector, kB/s, x)]."""

    def __init__(self, speeds, parts):
        fastest = max(x for _start, _kbps, x in parts)
        self.speeds = [s for s in speeds if fastest / 2 - 0.05 <= s[0] <= fastest + 0.05] or speeds[-1:]
        self.parts = parts
        self.limit = None           # no faster than this, as (x, kB/s)
        self.x = parts[0][2]        # what the last stretch was burned at
        self.last = None            # the score of the stretch before

    def at(self, sector):
        """What to burn at from here: (x, kB/s)."""
        _start, kbps, x = next(p for p in reversed(self.parts) if p[0] <= sector)
        return min((x, kbps), self.limit or (x, kbps))

    def judge(self, score, levels=()):
        """Take in how the last stretch went: its score, or None, and how full the drive's buffer
        was from time to time. Returns what changes because of it, in words, or None."""
        starved = sum(level < STARVED for level in levels) > len(levels) / 5
        bad = score is not None and (score > TOO_MANY or (score > RISING and self.last is not None
                                                          and score > 2 * self.last))
        self.last = score
        if not starved and not bad:
            return None
        why = "the Mac could not keep up" if starved else f"the error score reached {score:.0f}"
        slower = next((s for s in self.speeds if s[0] < self.x - 0.05), None)
        if not slower:
            return f"{why}, and {self.x:g}x is as slow as it should go"
        self.limit = slower
        return f"{why}, so it goes on at no more than {slower[0]:g}x" if len(self.parts) > 1 else \
            f"{why}, so it goes on at {slower[0]:g}x"


class Check:
    """What happens at each stop. `found` is what every stretch was like."""

    def __init__(self, session, disc, maker, parts, on_check=lambda what: None, say=lambda text: None):
        self.guard = Guard(writer.offered_speeds(disc), parts)
        self.counter = Counter(session, maker)
        self.on_check, self.say = on_check, say
        self.found = []
        self.notes = []
        self.parts = parts[:1]      # what speed it really had from where on
        self.working = True         # whether the drive counts errors on this disc

    def __call__(self, writing, burn):
        at = burn.written
        start = self.found[-1]["until"] if self.found else 0
        levels = [s[3] for s in burn.steps if s[0] >= start and s[3] is not None]
        what = {"start": start, "until": at, "x": self.guard.x}
        if self.working:
            self.on_check(None)
            try:
                with self.counter.on(at):
                    what.update(figures(self.counter.count(at - CLEAR - SAMPLE, SAMPLE)))
            except DriveError as e:
                self.working = False
                self.note(f"The drive cannot count errors on a disc that is not finished ({e}), so the rest is "
                          "burned without checking.")
        self.found.append(what)
        change = self.guard.judge(what.get("score"), levels)
        if change:
            self.note(f"After {mmc.size_text(at)}: {change}.")
        self.go_on(writing, at)
        self.on_check(what)

    def go_on(self, writing, at):
        """Set the speed for what comes next. That is needed in any case, because counting has its own."""
        x, kbps = self.guard.at(at)
        if x != self.guard.x:
            self.parts.append((at, kbps, x))
        self.guard.x = x
        writing.set_speed(kbps)

    def note(self, text):
        self.notes.append(text)
        self.say(text)

    def summary(self):
        """How it went, as a sentence for the report."""
        scores = [f["score"] for f in self.found if f.get("score") is not None]
        if not scores:
            return "The burn could not check itself."
        slowed = f"slowed down to {self.guard.limit[0]:g}x" if self.guard.limit else "never had to slow down"
        times = f"{len(scores)} times" if len(scores) > 1 else "once"
        return (f"It checked itself {times} on the way and {slowed}. Its error score was {min(scores):.0f} to "
                f"{max(scores):.0f}, and 100 is about the limit.")

