# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Auto: every disc is burned as well as Burnish knows how to, and shows it how to burn the next
one better.

A real disc can say as much as a test burn, if its parts are burned in different ways. So on a
DVD+R or a DVD+RW, which can pause and go on exactly where they paused, Auto burns a stretch,
counts the errors in it and then chooses the speed for the next one. It goes by all earlier
discs of the same kind and by this one so far, which learn.py takes apart. Mostly that is the
speed with the fewest errors to be expected there. Now and then it is another one that could
turn out to be better, because nobody knows yet. The more there is to go by, the less often
that happens. On made-up discs, the first one of a kind mostly came out about 15% above the
fewest errors that were possible, the second one 5% and the fourth one 2 to 3%.

Other discs are burned in one go, so each of them can only have one speed. One disc can be a third
better than the next whatever it was burned at, so it would take a lot of them to tell two speeds
apart. There it takes a test burn, or what others have found.

The switches of a drive only do something when a burn starts, so a whole disc has them on or not. With
a rewritable disc, trials.py finds out what each of them does. On any other kind of disc, one that has
shown some promise is tried on the second one: HyperTuning, and whatever helped with other discs.
Which of the hidden switches HyperTuning is comes out with the first blank disc (signs.py).

None of this needs anything but counting. What counts as better is what the drive says about
the errors on the disc.
"""

import contextlib
import json
import math
import os
import random
import re
import statistics
import time

from . import careful, crowd, forge, learn, mmc, signs, slower, switches, trials, warmth, writer
from .drive import DriveError

MB = 512                        # sectors
STRIPES = 16                    # that a full disc is burned in
SHORTEST = 192 * MB             # of one of them
EAGER = 0.7                     # how far to let luck decide, where 1 is as far as nobody knows better
SHARES = (1.0, 0.4, 0.25, 0.15, 0.1)    # of a disc that can go to such tries: the first of a kind, the second...
CHANGE = 0.03                   # what a change of speed costs, as the logarithm of the errors
NO_GOOD = 1.25                  # a try with this many times the errors to be expected is not repeated right away,
NOT_FOR = 0.3                   # but only this much of the disc further out
BELIEF = learn.Belief(speeds=0.7, switches=0.3, scatter=0.17, worth=10)
MOST = 10                       # earlier discs to go by
NEARLY = 0.15                   # how far a speed can be from what others have found, as the logarithm of the errors
ROUGHLY = 0.3                   # and from what they have found with another firmware, or what only one of them has
ENOUGH = 4                      # discs of others that save trying everything on the first one, if two people agree
TO_TELL_APART = 5                # minutes that it takes to find out which switch is which
AGAIN = 4                       # discs until something that seemed worse gets another chance
UNSURE = 0.4                    # standard errors within which it does
WARM_FOR = 20                   # minutes that a drive stays warm after a burn
COLD_FROM = 30                  # minutes of rest from which a drive counts as cold
USUAL_ROOM = 2295104            # sectors on a DVD, for a drive that only says so once the disc is erased
BETTER = 0.97                   # a disc has to have less than this share of the errors of another one
PLACES = 25                     # where to compare two discs
ENDING = re.compile(r"\.(iso|cdr|img|bin|cue|dvd|dmg|toast|udf)$", re.IGNORECASE)     # of an image


# --------------------------------------------------------------------------
# what is known already

def earlier(drive_name, disc, where=None):
    """The records of earlier burns of this kind of disc in this drive, oldest first."""
    if not disc.get("manufacturer_code"):
        return []
    return learn.all_tests(where).get(learn.kind_of(drive_name, disc), [])


class Others:
    """What others have found about the speeds for a kind of disc, as a first guess. Their drives are not quite like
    this one, so its own discs soon count for more."""

    def __init__(self, found=None):
        self.curves, self.discs, self.sure, self.switches = {}, 0, bool((found or {}).get("sure")), 0
        self.near = NEARLY if self.sure and found["same"] else ROUGHLY
        if not found:
            return
        with contextlib.suppress(LookupError, TypeError, ValueError, DriveError):
            best, by_switches = switches.named((found.get("best") or {}).get("switches") or ()), {}
            for way in found["ways"]:
                errors = [float(v) for v in way.get("curve") or [way["score"]] * 2]
                by_switches.setdefault(switches.named(way["switches"]), {})[float(way["x"])] = [
                    math.log(max(1.0, v)) for v in errors]
            # How the speeds compare is the same with any switches on. Most people have tried them without
            self.curves = by_switches.get(0) or by_switches.get(best) or {}
            self.discs = int(found["tests"]) + int(found.get("burns", 0)) if self.curves else 0
            self.switches = best

    @property
    def are_enough(self):
        """Whether they save trying everything on the first disc."""
        return self.sure and self.discs >= ENOUGH

    def __call__(self, x, at):
        """How much the errors at this speed differ from those at the others there, as a logarithm."""
        if x not in self.curves:
            return 0.0
        return self._at(x, at) - sum(self._at(y, at) for y in self.curves) / len(self.curves)

    def _at(self, x, at):
        curve = self.curves[x]
        return sum(share * v for share, v in zip(learn._between(at, len(curve)), curve))


def last_burn(drive_name, where=None):
    """Minutes since this drive last burned something for Burnish, or None."""
    newest = None
    for test in ("burn", "tune", "warmth"):
        for path in reversed(learn.saved(test, where or learn.folder())[-5:]):
            with contextlib.suppress(OSError, ValueError, LookupError, TypeError), open(path, encoding="utf-8") as f:
                if json.load(f)["drive"] == drive_name:
                    newest = max(newest or 0, os.path.getmtime(path))
                    break
    return None if newest is None else max(0.0, (time.time() - newest) / 60)


# --------------------------------------------------------------------------
# choosing how to burn

class Choice:
    """Chooses the speed for each stretch of a burn, or for all of it, and the switches. `tests` are
    the earlier burns of this kind of disc, and `others` is what other people have found. `counts` is
    whether the drive is known to count errors."""

    def __init__(self, disc, tests, others=None, counts=True):
        self.tests, self.room, self.counts = list(tests)[-MOST:], disc.get("room") or 0, counts
        self.others = others or Others()
        broke = learn.broke_down(tests)
        tested, extra = {w["x"] for t in self.tests for w in t["ways"]}, set(disc.get("unlisted_x", ()))
        # One that the drive does not even list has to have been good in a test burn first
        offered = [s for s in writer.offered_speeds(disc) if s[0] not in extra - tested - set(self.others.curves)]
        offered = offered[:forge.MOST_SPEEDS]
        self.speeds = [s for s in offered if s[0] not in broke] or offered[-1:]
        if not self.tests and self.others.are_enough:           # a speed that nobody has used can wait for the next one
            self.speeds = [s for s in self.speeds if s[0] in self.others.curves] or self.speeds
        self.known = learn.flatten(self.tests)
        self.number = len(self.tests)   # of this disc in the model
        self.mine = []                  # the stripes of this one so far
        self.no_good = {}               # speeds that were tried on this one and did badly, and where
        self.luck = random.Random(len(self.tests))      # always the same for the same disc, so that it can be explained
        done = max(len(self.tests), int(self.others.are_enough))
        self.tries = SHARES[min(done, len(SHARES) - 1)]
        self._first = None

    def _model(self, speeds, bits=()):
        """How this disc and the ones before it differ from what others have found."""
        stripes = [{**s, "score": s["score"] / math.exp(self.others(s["x"], s["at"]))} for s in self.known + self.mine]
        return learn.Model(stripes, BELIEF, speeds, bits, dict.fromkeys(self.others.curves, self.others.near))

    # -- switches

    def switches(self, hints, sure=0):
        """Which switches of the drive to have on, as (all of them, the one that this disc only tries or tries going
        without). `hints` are those that might help, the most promising one first, and `sure` those that are known to.
        No disc tries more than one thing."""
        on, new = sure, 0
        for bit in hints:
            if bit and not bit & sure:
                better, is_try = self._switch(bit)
                if is_try and new:
                    better, is_try = 0, False
                on, new = on | better, new or (bit if is_try else 0)
        return on, new

    def _switch(self, bit):
        """Whether to have this one on, and whether that is only a try."""
        if not self.tests or not self.speeds:
            return 0, False                 # the first disc is what the next one is compared with
        used = [self._had(test, bit) for test in self.tests]
        if not any(used):
            return bit, True
        x = self.speeds[0][0]
        model = self._model([x], [bit])
        gain, unsure = model.apart([model.row(0.5, x, bit)], [model.row(0.5, x, 0)])
        better, other = (bit, 0) if gain < 0 else (0, bit)
        since = next((n for n, had in enumerate(reversed(used)) if had is bool(other)), len(used))
        if since >= AGAIN and abs(gain) < UNSURE * unsure:
            return other, True
        return better, False

    @staticmethod
    def _had(test, bit):
        return any(switches.named(w["switches"]) & bit for w in test["ways"])

    # -- speeds

    def _ranked(self, places, last=None, bits=0):
        """The speeds for these places, the most promising one first, as [(x, whether it is the best one as
        far as anyone knows)].

        How the errors at each speed compare is only known so well. This draws one of the ways in which
        it could really be, and goes by that. So a speed is tried as often as it is likely to be the best
        one, which is often as long as nobody knows, and hardly ever once it is clear."""
        names = [x for x, _kbps in self.speeds]
        middle = (len(names) - 1) // 2
        model = self._model(names, [bits] if bits else [])
        rows = {x: [model.row(at, x, bits) for at in places] for x in names}
        expected, drawn = model.draw([rows[x] for x in names], rows[names[middle]], self.luck, EAGER)
        guess = [sum(self.others(x, at) - self.others(names[middle], at) for at in places) / len(places) for x in names]
        expected, drawn = ([a + b for a, b in zip(line, guess)] for line in (expected, drawn))
        order = sorted(range(len(names)), key=lambda n: drawn[n] + (CHANGE if last not in (None, names[n]) else 0))
        best = min(range(len(names)), key=lambda n: (round(expected[n], 2), abs(n - middle)))
        return [(names[n], n == best) for n in order]

    def next(self, start, sectors, last=None, may_try=True):
        """The speed for the stretch from this sector on, as (x, kB/s, whether that is only a try)."""
        at = (start + sectors / 2) / self.room
        x, is_best = next(entry for entry in self._ranked([at], last) if entry[1] or (
            may_try and at - self.no_good.get(entry[0], -1) >= NOT_FOR))
        return x, dict(self.speeds)[x], not is_best

    def first(self, sectors):
        """The same for the first stretch. It is announced before it is burned, so it is only chosen once.
        If the drive may not count errors at all, nothing would come of trying another speed."""
        if self._first is None:
            self._first = self.next(0, sectors, may_try=self.counts)
        return self._first

    def one(self, sectors, bits=0):
        """The same for a disc that is burned in one go. It would take many of those to tell two speeds
        apart, so it only tries another one if the last disc came out badly."""
        ranked = self._ranked([sectors * (n + 0.5) / 8 / self.room for n in range(8)], bits=bits)
        badly = bool(self.tests) and (self.tests[-1].get("score") or 0) > learn.LIMIT
        used = {w["x"] for w in self.tests[-1]["ways"]} if badly else ()
        x, is_best = next((entry for entry in ranked if badly and entry[0] not in used), None) or \
            next(entry for entry in ranked if entry[1])
        return x, dict(self.speeds)[x], not is_best

    def note(self, start, sectors, x, score):
        """Take in what a stretch of this disc was like. Without a score it counts as what was to be
        expected, so that the next one does not try the same thing again."""
        at = (start + sectors / 2) / self.room
        model = self._model([x for x, _kbps in self.speeds] + [x])
        usual = {y: model.expected(at, y, self.number) * math.exp(self.others(y, at)) for y in model.speeds}
        better = [score for y, score in usual.items() if y != x]
        if score and better and score > NO_GOOD * min(better):
            self.no_good[x] = at
        self.mine.append({"at": at, "x": x, "bits": 0, "disc": self.number, "score": score or usual[x]})

    def faster_is_no_use(self, x):
        """The Mac or the drive does not keep up at this speed."""
        self.speeds = [s for s in self.speeds if s[0] < x - 0.05] or self.speeds[-1:]


def can_vary(disc, sectors):
    """Whether the parts of this burn can have speeds of their own."""
    return disc["kind"] == "dvd" and disc["profile"] in writer.WITHOUT_GAPS and disc.get("layers", 1) < 2 \
        and len(writer.offered_speeds(disc)) > 1 and sectors >= 2 * SHORTEST


def stripes_for(disc, sectors):
    """Where a burn stops to choose again."""
    apart = max(SHORTEST, disc["room"] // STRIPES) // mmc.ECC * mmc.ECC
    return list(range(apart, sectors - apart // 2, apart))


class Explorer:
    """What happens at each stop of a burn whose parts have speeds of their own. It has what
    careful.Check has, so that the two can be shown and saved in the same way."""

    def __init__(self, session, disc, maker, choice, sectors, on_check=lambda what: None, say=lambda text: None):
        self.choice, self.on_check, self.say = choice, on_check, say
        self.counter = forge.Counter(session, maker)
        self.stops, self.sectors = stripes_for(disc, sectors), sectors
        self.found, self.notes, self.working = [], [], True
        self.left = round(choice.tries * (len(self.stops) + 1))         # stretches that can go to something new
        x, kbps, new = choice.first(self._until(0))
        self.left -= new
        self.parts = [(0, kbps, x)]
        self.now, self.new = x, new

    def _until(self, start):
        return next((stop for stop in self.stops if stop > start), self.sectors) - start

    def __call__(self, writing, burn):
        at = burn.written
        start = self.found[-1]["until"] if self.found else 0
        levels = [s[3] for s in burn.steps if s[0] >= start and s[3] is not None]
        what = {"start": start, "until": at, "x": self.now, "new": self.new}
        if self.working:
            self.on_check(None)
            try:
                with self.counter.on(at):
                    what.update(forge.figures(self.counter.count(at - forge.CLEAR - careful.SAMPLE, careful.SAMPLE)))
            except DriveError as e:
                self.working = False
                self.note(f"The drive cannot count errors on a disc that is not finished ({e}), so " + (
                    "this one only shows at the end which speeds were best." if self.choice.counts else
                    "the rest is burned at the speed that is most likely to be good."))
        self.found.append(what)
        self.choice.note(start, at - start, self.now, what.get("score"))
        if sum(level < careful.STARVED for level in levels) > len(levels) / 5:
            self.choice.faster_is_no_use(self.now)
            self.note(f"After {mmc.size_text(at)}: the Mac could not keep up at {self.now:g}x, so it goes on slower.")
        # If the drive may not count errors at all, there would be nothing to learn from other speeds
        x, kbps, self.new = self.choice.next(at, self._until(at), self.now,
                                             self.left > 0 and (self.working or self.choice.counts))
        self.left -= self.new
        if x != self.now:
            self.parts.append((at, kbps, x))
        self.now = x
        writing.set_speed(kbps)                     # in any case, because counting has its own speed
        self.on_check({**what, "next_x": x, "next_new": self.new})

    def note(self, text):
        self.notes.append(text)
        self.say(text)

    def summary(self):
        """How it went, as a sentence for the report."""
        seen = {x for _start, _kbps, x in self.parts}
        if len(seen) == 1:
            return f"All of it was burned at {self.now:g}x."
        words = learn.listed([f"{x:g}x" for x in sorted(seen, reverse=True)])
        return f"Its parts were burned at {words}, whichever was best or worth a try there."


# --------------------------------------------------------------------------
# what came of it

def curve_of(record):
    """The error score of a disc all over the part that was burned: [(share of the disc, score)]."""
    return sorted((s["at"], max(1.0, s["score"])) for s in record.get("stripes", ()) if s.get("score") is not None)


def _at(curve, place):
    """The score in a place, from the ones next to it."""
    after = next((n for n, (at, _score) in enumerate(curve) if at >= place), len(curve) - 1)
    (a, before), (b, score) = curve[max(0, after - 1)], curve[after]
    share = min(1.0, max(0.0, (place - a) / (b - a))) if b > a else 0.0
    return before + (score - before) * share


def ratio(record, other):
    """How many times the errors of the other disc this one has, in the places that both of them
    have something. None if there are none."""
    mine, theirs = curve_of(record), curve_of(other)
    if not mine or not theirs:
        return None
    start, end = max(mine[0][0], theirs[0][0]), min(mine[-1][0], theirs[-1][0])
    if end < start:
        return None
    places = [start + (end - start) * n / (PLACES - 1) for n in range(PLACES)]
    return sum(_at(mine, p) for p in places) / sum(_at(theirs, p) for p in places)


def verdict(record, before):
    """How a disc came out against the ones before it, or the first one against those of others: {"title", "reason",
    ...}. "short" is the reason for where the score can be seen anyway."""
    others = [(r, other) for other in before if other.get("test") == "burn" and (r := ratio(record, other)) is not None]
    score, against = record["score"], ""
    last = round(others[-1][0], 3) if others else None
    wrong = next((test["reason"] for test in record.get("after", ()) if test["title"] == "Not the same"), None)
    if wrong:
        text = f"{wrong} So burn it again on another disc, which goes by what this one showed."
        return {"title": "This disc is not right", "reason": text, "short": text, "last": last}
    if not others:
        title = "A good start" if score <= learn.LIMIT else "A start"
        beside = (record.get("others") or {}).get("text")
        against = f"It is your first one of its kind. {beside} " if beside else \
            "It is the first one of its kind, so there is nothing to compare it with yet. "
    else:
        best = max(r for r, _other in others)
        if best < BETTER:
            title = "Your best one yet"
        elif last < BETTER:
            title = "Better than the last one"
        elif best < 1 / BETTER:
            title = "As good as your best"
        else:
            title = "Not your best one"
        against = ("It has about as many errors as the last one like it. " if BETTER <= last <= 1 / BETTER else
                   f"It has {learn.percent(last)} than the last one like it. ")
        if best >= 1 / BETTER and last >= 1 / BETTER:
            against += "Discs differ, even in one pack, so that can happen. "
    limit = ("100 is about as much as a player should have to cope with." if score <= learn.LIMIT else
             "A player should not have to cope with more than about 100, so other discs may suit this drive better.")
    return {"title": title, "reason": f"{against}Its error score is {score:.0f}. {limit}", "short": against.strip(),
            "last": last}


def advice(stats, score):
    """What to do with a disc that was scanned: {"title", "reason"}."""
    if stats["unreadable"]:
        title, places = "Copy this one now", stats["unreadable"]
        reason = (f"The drive could not read it in {'one place' if places == 1 else f'{places:,} places'}. What it can "
                  "still read today may be gone tomorrow.")
    elif score > learn.LIMIT:
        title, more = "Copy this one soon", score / learn.LIMIT
        reason = ("It can still be read, but it has "
                  + (f"{more:.1f} times the errors that" if more >= 1.95 else f"{learn.percent(more)} than")
                  + " a player should have to cope with.")
    else:
        title = "This one is fine"
        reason = f"Its error score is {score:.0f}. 100 is about as much as a player should have to cope with."
    return {"title": title, "reason": reason}


def lesson(tests, room):
    """What the next disc of this kind goes by, in words, or None if that is still nothing."""
    found = learn.work_out(tests)
    if not found:
        return None
    best = found["best"]
    if found["verdict"]["title"] == learn.SAME_ANYWAY:
        return "The drive burns at the same speed whatever it is asked for, so there is nothing to choose."
    if best.get("recipe"):
        parts = [(share, x) for share, x in best["recipe"]]
        said = ", then ".join([f"{x:g}x up to {mmc.size_text(round(after[0] * room))}"
                               for (_share, x), after in zip(parts, parts[1:])] + [f"{parts[-1][1]:g}x"])
    else:
        said = f"{best['x']:g}x"
    sure = [a["x"] for a in found["against"] if a["sure"]]
    if len(found["against"]) == len(sure) and sure:
        return f"This kind of disc burns best at {said}. The next one starts from there."
    if best.get("recipe") or sure:
        return f"The best way so far is {said}. The next one starts from there."
    if not found["against"]:
        return f"So far there is only {said}. The next one tries another speed."
    return f"No speed is clearly better so far. {said} is slightly ahead, and the next one finds out more."


def name_of(test):
    """What people call a disc that was burned: the image without its ending, or the name of the disc."""
    return ENDING.sub("", (test.get("image") or {}).get("name") or mmc.short_name(test["disc"]["type"]))


def discs_of(tests):
    """Those of these burns that were real discs and were scanned."""
    return [test for test in tests if test.get("test") == "burn" and test.get("score") is not None]


def discs(where=None):
    """Every disc that was burned and scanned, or only scanned, oldest first, for a list of them."""
    out, scans = [], set()              # scans that belong to a burn
    for (drive, kind, code), tests in learn.all_tests(where).items():
        for test in discs_of(tests):
            scans.update(after.get("json") for after in test.get("after", ()))
            out.append({"file": test["file"], "date": test["date"], "drive": drive, "disc": kind, "code": code,
                        "name": name_of(test), "score": test["score"],
                        "end": test["end"], "room": test.get("room") or test["end"], "burned": True,
                        "speed": (test.get("speed") or {}).get("text"),
                        "curve": [[at, round(score, 1)] for at, score in curve_of(test)],
                        "verdict": (test.get("auto") or {}).get("verdict")})
    for path in learn.saved("quality", where or learn.folder()):
        if os.path.basename(path) in scans:
            continue
        with contextlib.suppress(OSError, ValueError, LookupError, TypeError), open(path, encoding="utf-8") as f:
            r = json.load(f)
            if r.get("score") is None or r.get("stopped"):
                continue
            kind, room = mmc.short_name(r["disc"]["type"]), mmc.size_of(r["disc"]["kind"], r["end"])
            out.append({"file": path, "date": r["date"], "drive": r["drive"], "disc": kind,
                        "code": r["disc"].get("manufacturer_code"), "name": r.get("label") or kind, "score": r["score"],
                        "end": r["end"], "room": room, "burned": False, "speed": None,
                        "curve": [[round((n + 0.5) / len(r["curve"]) * r["end"] / room, 4), score]
                                  for n, score in enumerate(r["curve"]) if score is not None],
                        "verdict": r.get("advice")})
    return sorted(out, key=lambda d: d["date"])


# --------------------------------------------------------------------------
# one burn

class Plan:
    """How Auto goes about a disc, before it starts."""

    def __init__(self, drive_name, disc, sectors, available=0, always=0, never=0):
        """`always` and `never` are switches that somebody wants on or off, whatever the discs have shown."""
        self.before, self.sectors = earlier(drive_name, disc), sectors
        self.counts = learn.reports_errors(drive_name)
        self.theirs = crowd.found(drive_name, disc)
        self.others = Others(self.theirs)
        self.look_at(disc)
        self.tuner = signs.tuner(drive_name, available)
        self.is_sure = "HyperTuning" in signs.names(drive_name).values()
        self.always, free = always, available & ~(always | never)
        # What this drive has shown with this kind of disc, or others with it, is known. The rest is worth a try
        mine = learn.work_out(self.before) if self.before else None
        theirs = 0 if mine and mine["switches"] else self.others.switches
        sure = switches.named(mine["best"]["switches"]) if mine else theirs if self.others.sure else 0
        free &= ~(trials.tried_with(self.before) & ~sure)
        hints = dict.fromkeys(bit for bits in (theirs, helped_elsewhere(drive_name, disc), self.tuner)
                              for bit in switches.single(bits & free))
        self.bits, self.new_switch = self.choice.switches(hints, sure & free)
        self.bits |= always
        self.to_find_out = signs.to_find_out(drive_name, disc, available)

    def look_at(self, disc):
        """Go by what the drive says about the disc now. That can change once it is erased, or with a
        switch on."""
        self.disc, self.varies = disc, can_vary(disc, self.sectors)
        self.choice = Choice(disc, self.before, self.others, self.counts)

    def parts(self):
        """The speed to start with, laid out as for any other burn."""
        if not self.choice.speeds:
            return [(0, 0xFFFF, None)]
        first = [*stripes_for(self.disc, self.sectors), self.sectors][0] if self.varies else self.sectors
        x, kbps, _new = self.choice.first(first) if self.varies else self.choice.one(self.sectors, self.bits)
        return [(0, kbps, x)]

    def in_words(self):
        """What is special about this disc, for people."""
        count, kind = len(self.before), mmc.short_name(self.disc["type"])
        said = []
        if not count:
            said.append(f"This is the first {kind} of its kind in this drive.")
            if self.others.sure:
                said.append(f"It starts from what {self.others.discs:,} discs of other people have shown.")
            elif self.others.discs:
                said.append("What others have shown is only a hint so far, because nobody has confirmed it.")
        else:
            said.append(f"This goes by {count} earlier disc{'' if count == 1 else 's'} of the same kind.")
        if self.varies:
            said.append("Every part of it gets the speed that is best there, or one that is worth a try. Its errors "
                        "are counted on the way.")
        elif self.choice.speeds:
            x, _kbps, new = self.choice.one(self.sectors, self.bits)
            said.append(f"It is burned at {x:g}x" + (", because the last one came out badly." if new else "."))
        found = self.bits & ~(self.always | self.new_switch)
        if found == self.tuner and found:
            name = self._name(found)
            said.append(f"{name[0].upper()}{name[1:]} is on, because that was better so far.")
        elif found:
            said.append(f"It has {switches.in_words(found)}, because that was better so far.")
        if self.new_switch:
            said.append(f"It also tries {self._name(self.new_switch)}." if self.bits & self.new_switch else
                        f"It also tries going without {self._name(self.new_switch)} again.")
        if self.always:
            said.append(f"It has {switches.in_words(self.always)}, because you chose that.")
        return " ".join(said)

    def _name(self, bit):
        """What to call one switch in a sentence."""
        if bit != self.tuner:
            return switches.in_words(bit)
        return "HyperTuning" if self.is_sure else "a hidden switch that is probably HyperTuning"


def helped_elsewhere(drive_name, disc):
    """The switches that make another kind of disc better in this drive. That is no proof for this kind, but worth a
    try."""
    bits = 0
    for kind, tests in learn.all_tests().items():
        if kind[0] == drive_name and kind != learn.kind_of(drive_name, disc) and any(
                test.get("trials") or any(way["switches"] for way in test["ways"]) for test in tests):
            found = learn.work_out(tests)
            bits |= switches.named(found["best"]["switches"]) if found else 0
    return bits


def warming(drive_name):
    """How many minutes to warm this drive up before a burn. Without a test it is worth the time, unless
    the drive is still warm."""
    known = crowd.warm_up(drive_name)
    rested = last_burn(drive_name)
    if (known and not known["helps"]) or (rested is not None and rested < WARM_FOR):
        return 0
    return known["minutes"] if known else warmth.MINUTES


def minutes_for(kind, sectors, x=None):
    """Roughly how long the steps of a burn take: {"write", "verify", "quality"}."""
    at_1x = sectors * mmc.SECTOR / 1000 / writer.one_x(kind) / 60
    fast = x or 6
    return {"write": round(at_1x / (fast if fast <= 4 else (fast + 4) / 2) * 1.05 + 2, 1),
            "verify": round(at_1x / (20 if kind == "cd" else 5.5) + 0.5, 1),
            "quality": round(min(4.0, 1 + at_1x / 20), 1)}


# --------------------------------------------------------------------------
# setting a drive up with a rewritable disc

def set_up_problem(disc):
    """Why a drive cannot be set up with this disc, or None."""
    name = mmc.short_name(disc["type"])
    if disc["profile"] in warmth.TESTABLE:
        return forge.problem_with(disc)
    if writer.target(disc)["problem"]:
        return f"a drive is set up with a DVD-RW or a DVD+RW, and this is a {name}"
    return f"say what to burn on this {name}: an image, or files and folders"


def is_cold(drive_name):
    """Whether this drive has rested for long enough, as far as Burnish knows."""
    rested = last_burn(drive_name)
    return rested is None or rested >= COLD_FROM


def minutes_for_one(disc):
    """Roughly how long one of the short burns takes, with everything around it: erasing the disc, setting the laser,
    closing the disc and counting the errors."""
    speeds, around = writer.offered_speeds(disc), 140 if disc["profile"] in writer.ERASABLE else 80
    x = min(speeds[0][0] if speeds else 4, 3.2)
    return round((trials.size_for(disc) / forge.KIND.sectors_1x / x + around) / 60, 1)


def minutes_to_try(disc, available):
    """How much longer a test burn takes with the switches of the drive, in minutes."""
    if not available:
        return 0
    return round(len(trials.order(available)) * minutes_for_one(disc)) if disc["profile"] in warmth.TESTABLE else \
        TO_TELL_APART


def set_up_steps(disc, cold=True, available=0, asks=False):
    """What setting a drive up consists of, as [(what, minutes)]. `available` are the switches that it has, and `asks`
    is whether to find out if it burns slower than it says."""
    speeds, room = writer.offered_speeds(disc)[:forge.MOST_SPEEDS], disc.get("room") or USUAL_ROOM
    x, once = speeds[0][0] if speeds else 4, minutes_for_one(disc)
    burned, counted = 25.0, 5.0
    with contextlib.suppress(DriveError, IndexError):       # it offers no speeds, or the disc is too small
        stripes = forge.plan(room, forge.ways_to_try(speeds))
        burned = round(sum(forge.seconds_to_burn(stripes)) / 60, 1)
        counted = round(len(stripes) * forge.seconds_to_count(stripes) / 60, 1)
    more = len(trials.order(available)[1:]) * once
    todo = [*([("cold", once)] if cold else []), ("warm", once), *([("trials", round(more, 1))] if more else [])]
    if disc["profile"] not in writer.ERASABLE:
        return [*todo, ("test", burned), ("count", counted)]
    return [*todo, *([("slower", slower.minutes(disc) + 1)] if asks else []),
            ("erase", round(room / forge.KIND.sectors_1x / min(x, 4) / 60 * 1.05 + 1, 1)), ("test", burned),
            ("count", counted), ("clear", 1.0)]


def cost_of_a_cold_start(cold, warm):
    """What two burns say about that, or None if there are not two. If the drive changed its speed on the way, what
    comes after that can differ a lot by itself (trials.py). Then only what comes before it counts, and it takes a
    bigger difference."""
    if not cold or not warm:
        return None
    until, usual = min((b["changed"]["at"] for b in (cold, warm) if b.get("changed")), default=1), warmth.USUAL
    scores = [[p["score"] for p in b["places"] if p["at"] < until] for b in (cold, warm)]
    cold, warm = cold["score"], warm["score"]
    if until < 1:
        usual *= 2
        if min(map(len, scores)) >= 3:
            cold, warm = (round(statistics.fmean(places), 1) for places in scores)
    margin = learn.sure_factor(1, warmth.USUAL_COUNTS) * usual * 2 ** 0.5
    more = cold / warm
    helps = more > math.exp(margin)
    text = (f"Right after it was started, this drive left {learn.percent(more)} than once it was warm. So from now on "
            "it is warmed up before a burn." if helps else
            "This drive burns as well from a cold start as when it is warm, so Burnish does not warm it up.")
    return {"cold": cold, "warm": warm, "ratio": round(more, 3), "helps": helps, "minutes": warmth.MINUTES,
            "text": text}


# --------------------------------------------------------------------------
# what Auto would do, before anyone starts it

def outlook(drive_name, disc, available=0):
    """What Auto can do with the disc in the drive. "does" is "set up", "burn" or None. "full" is how long the
    steps of a burn take if it fills the disc. "tells_apart" is whether this disc will do for finding out which hidden
    switch is which, and "will_tell_apart" whether the next burn does that by itself."""
    before = earlier(drive_name, disc)
    theirs = None if before else crowd.found(drive_name, disc)
    about = {"does": None, "lesson": lesson(before, disc["room"]) if before and disc.get("room") else
             theirs and crowd.in_words(theirs),
             "discs": [{"date": t["date"], "score": t["score"], "name": name_of(t)} for t in discs_of(before)],
             "tells_apart": bool(available & switches.UNNAMED) and signs.problem_with(disc) is None,
             "will_tell_apart": signs.to_find_out(drive_name, disc, available)}
    if writer.target(disc)["problem"]:
        return about
    speeds, room = writer.listed_speeds(disc), disc.get("room") or USUAL_ROOM
    about.update(does="burn", warm_up=warming(drive_name),
                 full=minutes_for(disc["kind"], room, speeds[(len(speeds) - 1) // 2][0] if speeds else None))
    if set_up_problem(disc) is None:
        todo = set_up_steps(disc, is_cold(drive_name), available, slower.is_open(drive_name, disc))
        about.update(does="set up", minutes=round(sum(m for _k, m in todo)), known=bool(before),
                     steps=[{"key": key, "minutes": minutes} for key, minutes in todo])
    return about
