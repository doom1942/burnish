# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Which way to burn a kind of disc is best, going by what many people have found.

learn.py says how the errors at each speed compare, and how sure that is. This puts it together
with what really happened to discs that were burned in one way or another:

  - Discs that were burned in nearly the same way, or that should have as many errors, count as one
    way. What is kept of them is the one that should leave the fewest, and how often all of them were
    used.
  - The order goes by the errors to expect, by how unsure those are, and by how often a disc went
    wrong. So a way that did well once does not come before one that did well two hundred times.
  - What to expect is worked out from every part of every disc, because discs differ more than ways do.
    If the discs of one way still came out better or worse than that, it counts too. The more people
    found so, the more it does.
  - If two are as good as each other, the one that was used more often comes first.

Nobody can decide much alone. Only the latest few discs of each person count for what is best, and
the best way also has to be that without the discs of any one person.

Nobody has to believe a stranger either. For each way there is a count of how many people got
about the same with it. One person alone is a hint, and two are a result.
"""

import math
import statistics

from . import learn, mmc, switches

GRID = learn.SHOWN              # points from the middle of the disc to the edge
PIECES = 3                      # speeds in a way, at most
SHORT = 3                       # points that each of them takes up, at least
PRICE = 2                       # points that a change of speed has to explain
UNLIKE = 6                      # points where a disc can have had another speed than its way. Auto tries some on each
NEAR = 0.125                    # of the disc between two places to change speed that are as good as the same
ALIKE = 0.05                    # so are two others, if this is all that the errors differ by
RARE = 0.02                     # of the discs. A way that was used less often than that is only an accident
MINE = 12                       # discs of one person that count for what is best
MANY = 120                      # discs that do, of everyone
CAREFUL = 1.0                   # standard errors that a way has to be better by
WRONG = 1.5                     # what a disc that went wrong costs, as the logarithm of the errors
USUALLY = (0.5, 10)             # discs that went wrong of so many, as long as nobody knows
AS_GOOD = 0.03                  # a way with this much more errors is as good
MISJUDGED = 0.1                 # how far what is expected of a way is usually off, as the logarithm of the errors
AT_MOST = 0.3                   # and how far discs that came out otherwise can move it
DIFFER = (0.2, 4)               # how much discs of one way differ, as long as so many or fewer say something about it
MUCH = 0.1                      # of the discs that count, from one person
GOOD, PERFECT = 100, 50         # error scores
SHOWN = 8                       # ways of one kind of disc in the database, at most
PEOPLE, SCORES = 500, 9         # to remember of discs that are only counted, and scores of each of them
SAME = 2                        # times the errors is still about the same. Two discs of one pack can differ by a third
ENOUGH = 3                      # parts of discs that say what somebody got with a way
EACH = 10                       # people whose results are listed one by one, at most


# --------------------------------------------------------------------------
# how a disc was burned

def _speeds(parts):
    """The speed at each point of the grid. `parts` are [(share of the disc that it starts at, x)]."""
    return [[x for share, x in parts if share <= i / (GRID - 1)][-1] for i in range(GRID)]


def simple(parts):
    """What a disc was mostly burned like, as [(share, x)]. Auto tries another speed here and there, and that is left
    out. None if there were too many to say."""
    speeds = _speeds(parts)
    names = sorted(set(speeds), reverse=True)
    if len(parts) == 1 or len(names) == 1:
        return [(0.0, speeds[0])]
    unlike = {x: [0] for x in names}
    for x in names:
        for speed in speeds:
            unlike[x].append(unlike[x][-1] + (speed != x))
    done = {}

    def best(start, before, left):
        """(what the rest costs, its parts as [(point, x)])"""
        if start == GRID:
            return 0, []
        key = start, before, left
        if key not in done:
            options = []
            for x in names:
                if x == before:
                    continue
                ends = [*range(start + SHORT, GRID - SHORT + 1), GRID] if left else [GRID]
                for end in ends:
                    cost, rest = best(end, x, left - 1)
                    options.append((cost + unlike[x][end] - unlike[x][start] + (PRICE if before else 0),
                                    [(start, x), *rest]))
            done[key] = min(options, key=lambda option: (option[0], len(option[1])))
        return done[key]
    found = best(0, None, PIECES - 1)[1]
    ends = [start for start, _x in found[1:]] + [GRID]
    if sum(unlike[x][end] - unlike[x][start] for (start, x), end in zip(found, ends)) > UNLIKE:
        return None
    return [(_change(parts, start, found[n - 1][1], x) if n else 0.0, x) for n, (start, x) in enumerate(found)]


def _change(parts, point, before, after):
    """Where on the disc it went from one speed to the other. The grid only says so roughly."""
    near = (point - 0.5) / (GRID - 1)
    real = [share for (_s, x), (share, y) in zip(parts, parts[1:])
            if (x, y) == (before, after) and abs(share - near) < 0.06]
    return round(min(real, key=lambda share: abs(share - near)) if real else near, 4)


# --------------------------------------------------------------------------
# putting them together

class Way:
    """Discs that were burned in nearly the same way."""

    def __init__(self, parts, bits):
        self.parts, self.bits, self.tried, self.discs = list(parts), bits, [], []
        self.used = self.right = self.wrong = 0
        self.people, self.scores = set(), {}                # what the discs of each person came out like

    def is_like(self, parts, bits):
        return bits == self.bits and [x for _s, x in parts] == [x for _s, x in self.parts] and \
            all(abs(a - b) <= NEAR for (a, _x), (b, _y) in zip(parts, self.parts))

    def take(self, other):
        self.tried += other.tried
        self.discs += other.discs
        self.used += other.used
        self.right += other.right
        self.wrong += other.wrong
        self.people |= other.people
        for who, scores in other.scores.items():
            self.scores.setdefault(who, []).extend(scores)

    def every_score(self):
        return sorted(score for scores in self.scores.values() for score in scores)

    def usual(self):
        """The error score of a disc like this, or None. With three people or more, everyone counts once, however many
        discs they have burned."""
        if len(self.scores) > 2:
            return statistics.median(map(statistics.median, self.scores.values()))
        return statistics.median(self.every_score()) if self.scores else None


def ways_used(discs, older=()):
    """How these discs were burned, and how often each way was used. `older` is what counted() made of others."""
    ways = []

    def add(way):
        like = next((w for w in ways if w.is_like(way.parts, way.bits)), None)
        if like:
            like.take(way)
        else:
            ways.append(way)
    for old in older:
        way = Way([tuple(p) for p in old["parts"]], switches.named(old["switches"]))
        way.used, way.right, way.wrong = old["used"], old["right"], old["wrong"]
        way.people, way.tried = set(old["people"]), [tuple(way.parts)]
        way.scores = {who: list(scores) for who, scores in old["scores"].items()}
        add(way)
    for disc in discs:
        parts = simple(disc["parts"]) if disc["test"] == "burn" else None      # a test burn is no use of anything
        if parts is None:
            continue
        way = Way(parts, switches.named(disc["switches"]))
        way.used, way.wrong = 1, int(disc["failed"] is not None or disc["verified"] is False)
        way.right = int(disc["verified"] is True and not way.wrong)
        way.people, way.tried, way.discs = {disc["by"]}, [tuple(parts)], [disc]
        way.scores = {disc["by"]: [disc["score"]]} if disc["score"] is not None else {}
        add(way)
    return ways


def counted(ways):
    """The same as something to keep, once the discs themselves are too old for that."""
    return [{"parts": [list(p) for p in w.parts], "switches": switches.keys(w.bits), "used": w.used, "right": w.right,
             "wrong": w.wrong, "people": sorted(w.people)[:PEOPLE],
             "scores": {who: sorted(scores)[len(scores) // SCORES // 2::len(scores) // SCORES + 1]
                        for who, scores in sorted(w.scores.items())[:PEOPLE]}} for w in ways]


def _all_ways(ways, model, best):
    """Those that count, and those that nobody has used yet but that should be good."""
    known, speeds = {0, *model.extras}, set(model.speeds)
    ways = [w for w in ways if w.bits in known and {x for _s, x in w.parts} <= speeds]
    for way in ways:                            # the best one stands for all of them
        way.parts = list(min(_usual(way.tried), key=lambda parts: model.average(_speeds(parts), way.bits)[0]))
    merged = []
    for way in sorted(ways, key=lambda w: -w.used):
        like = next((w for w in merged if _are_as_good(way, w, model)), None)
        if like:
            like.take(way)
        else:
            merged.append(way)
    used = sum(w.used for w in merged)
    merged = [w for w in merged if w.used >= max(1 if used < 10 else 2, RARE * used)] or merged[:1]
    bits = switches.named(best["switches"])
    recipe = [tuple(p) for p in best.get("recipe", ())]
    for parts in (recipe or [(0.0, best["x"])], *([(0.0, x)] for x in model.speeds)):
        if not any(w.is_like(parts, bits) for w in merged):
            merged.append(Way(parts, bits))
    return merged


def _usual(tried):
    """Ways with the same speeds, without those that change them unusually early or late."""
    if len(tried) < 5:
        return tried
    ranges = [sorted(starts)[len(tried) // 5:-(len(tried) // 5)] for starts in
              zip(*([share for share, _x in parts] for parts in tried))]
    usual = [p for p in tried if all(r[0] <= share <= r[-1] for r, (share, _x) in zip(ranges, p))]
    return list(dict.fromkeys(usual or tried))[:40]


def _are_as_good(one, other, model):
    """Whether these are the same speeds one after the other, with as many errors to expect."""
    if one.bits != other.bits or [x for _s, x in one.parts] != [x for _s, x in other.parts]:
        return False
    a, b = (model.average(_speeds(w.parts), w.bits)[0] for w in (one, other))
    return abs(math.log(a / b)) <= ALIKE


def _fair(discs):
    """The discs that count for what is best: the latest few of each person, and of as many people as possible."""
    turns, seen = [], {}
    for disc in sorted(discs, key=lambda d: d["date"], reverse=True):
        turn = seen[disc["by"]] = seen.get(disc["by"], 0) + 1
        if turn <= MINE and disc["stripes"]:
            turns.append((turn, disc))
    return [disc for _turn, disc in sorted(turns, key=lambda t: t[0])[:MANY]]


def work_out(discs, room, older=()):
    """What is known about a kind of disc: (the ways to burn it, the best one first; what learn.work_out() says about
    the speeds), or None if there is nothing to go by. `discs` are laid out like test burns, with "test", "by",
    "date", "switches" and "parts", and "score" and "verified" of real burns."""
    known = _fair(discs)
    found = learn.work_out(known) if known else None
    if not found:
        return None
    model = learn.Model(learn.flatten(known))
    ways = _all_ways(ways_used(discs, older), model, found["best"])
    views, people = [_seen_by(model, known, ways)], [d["by"] for d in known]
    if len(set(people)) > 2:                    # what is best also has to be that without any one person
        for person in sorted(set(people)):
            if people.count(person) > MUCH * len(people):
                rest = [d for d in known if d["by"] != person]
                views.append(_seen_by(learn.Model(learn.flatten(rest)), rest, ways))
    # How far each way is from the best one, where it is furthest
    ranks = [max(view[n][0] - min(rank for rank, _level in view) for view in views) for n in range(len(ways))]
    order = sorted(zip(ranks, ways), key=lambda pair: pair[0])
    lowest = order[0][0]
    good = [way for rank, way in order if rank <= lowest + (AS_GOOD if way.used else 0)]
    first = max(good, key=lambda w: (w.used, -len(w.parts), w.parts[0][1]))
    if not first.used:                          # there are only test burns, and those speak for themselves
        best = [tuple(p) for p in found["best"].get("recipe", ())] or [(0.0, found["best"]["x"])]
        first = next((w for w in ways if w.is_like(best, switches.named(found["best"]["switches"]))), first)
    rest = [way for _rank, way in order if way is not first]
    best = ways.index(first)
    usual = first.usual() or math.exp(views[0][best][1])

    def in_short(way):
        levels = [(view[ways.index(way)][1], view[best][1]) for view in views]
        more = max(math.exp(a - b) for a, b in levels if a is not None and b is not None)
        return {**_in_short(way, usual * more, max(0, round(100 * (more - 1))), room),
                **_backing(_each(model, discs, way))}
    # A recipe that nobody has used says nothing next to one that people have. Single speeds are still good to know
    unused = [w for w in rest if not w.used and (len(w.parts) == 1 or not first.used)]
    return [in_short(way) for way in [first, *(w for w in rest if w.used), *unused][:SHOWN]], found


def _seen_by(model, discs, ways):
    """How good each way is, as (what it ranks by, the errors to expect), both as logarithms. What is unsure or went
    wrong adds to the rank. Ways that this model of some discs knows nothing about come last."""
    known = [w for w in ways if {x for _s, x in w.parts} <= set(model.speeds) and w.bits in {0, *model.extras}]
    if not known:
        return [(0.0, None)] * len(ways)
    averages = [model.average(_speeds(way.parts), way.bits) for way in known]
    # Each is compared with all of them together, as much as they were used. Compared with one of them, that one
    # would seem to be sure
    weights = [1 + way.used for way in known]
    middle = _middle([slope for _score, slope in averages], weights)
    out = {}
    for way, (score, slope), (moved, still) in zip(known, averages, _came_out(model, discs, known)):
        unsure = math.hypot(model.unsure([a - b for a, b in zip(slope, middle)]), still)
        chance = (way.wrong + USUALLY[0]) / (way.used + USUALLY[1])
        level = math.log(score) + moved
        out[id(way)] = level + CAREFUL * unsure + WRONG * chance, level
    return [out.get(id(way), (math.inf, None)) for way in ways]


def _came_out(model, discs, ways):
    """How the discs of each way came out next to what the model says about them, as (how much more errors they had, how
    unsure the way still is), both as logarithms."""
    levels = {id(disc): model.level(n) for n, disc in enumerate(discs) if n in model.discs}
    found = []                                  # for each way, what each person's discs were like
    for way in ways:
        people = {}
        for disc in way.discs:
            if id(disc) in levels:
                people.setdefault(disc["by"], []).append(levels[id(disc)])
        found.append([statistics.mean(mine) for mine in people.values()])
    everyone = [level for mine in found for level in mine]
    if len(everyone) < 2:
        return [(0.0, MISJUDGED)] * len(ways)
    middle, (differ, count) = statistics.median(everyone), DIFFER
    total = sum((level - statistics.mean(mine)) ** 2 for mine in found for level in mine)
    differ = (total + count * differ ** 2) / (len(everyone) - sum(map(bool, found)) + count)
    out = []
    for mine in found:
        share = MISJUDGED ** 2 / (MISJUDGED ** 2 + differ / len(mine)) if mine else 0.0
        moved = min(AT_MOST, max(-AT_MOST, statistics.mean(mine) - middle)) if mine else 0.0
        out.append((share * moved, MISJUDGED * math.sqrt(1 - share)))
    return out


def _each(model, discs, way):
    """What everyone got who has burned like this or tried it with a test burn, as {person: the error score that all of
    a disc would have}. A disc can be half empty, so each part is taken next to what is usual in its place."""
    speeds, curves, found = _speeds(way.parts), {}, {}
    burned = set(map(id, way.discs))
    for disc in discs:
        for stripe in disc["stripes"] if disc["test"] == "tune" or id(disc) in burned else ():
            made = disc["ways"][stripe["way"]]
            if made["x"] == speeds[round(stripe["at"] * (GRID - 1))] and switches.named(made["switches"]) == way.bits:
                if made["x"] not in curves:
                    curves[made["x"]] = model.curve(made["x"], way.bits)
                usual = sum(share * v for share, v in zip(learn._between(stripe["at"], GRID), curves[made["x"]]))
                found.setdefault(disc["by"], []).append(math.log(max(stripe["score"], 1.0) / usual))
    whole = model.average(speeds, way.bits)[0] if found else 0
    return {who: whole * math.exp(statistics.fmean(misses)) for who, misses in found.items() if len(misses) >= ENOUGH}


def alike(score, other):
    """Whether two people got about the same. All scores that are very good count as the same."""
    return max(score, other) <= SAME * max(min(score, other), PERFECT)


def agreeing(scores):
    """How many of these people got about the same as each other. If nobody did, that is 1."""
    return max((sum(alike(score, other) for other in scores) for score in scores), default=0)


def _backing(each):
    """How many people have tried a way, how many of them got about the same, and what everyone got if they are few."""
    found = {"tried": len(each), "agree": agreeing(list(each.values()))}
    if len(each) <= EACH:
        found["each"] = [[who, round(score)] for who, score in sorted(each.items(), key=lambda item: item[1])]
    return found


def _middle(rows, weights):
    total = sum(weights)
    return [sum(w * v for w, v in zip(weights, column)) / total for column in zip(*rows)]


def _in_short(way, expected, more, room):
    """One way as it is in the database."""
    scores = way.every_score()
    made = {"x": way.parts[0][1], "switches": switches.keys(way.bits)}
    if len(way.parts) > 1:
        made["recipe"] = [[share, x] for share, x in way.parts]
    made["name"] = name_of(way.parts, way.bits, room)
    made.update(used=way.used, people=len(way.people), right=way.right, wrong=way.wrong,
                score=round(way.usual() or expected), more=more)
    if len(scores) > 2:
        made["usually"] = [round(scores[len(scores) // 10]), round(scores[-1 - len(scores) // 10])]
    return made


def name_of(parts, bits, room):
    """How to burn a disc, in words: "6x, then 4x from 3.2 GB with switch A on"."""
    said = [f"{parts[0][1]:g}x", *(f"then {x:g}x from {mmc.size_text(share * room)}" for share, x in parts[1:])]
    return ", ".join(said) + (f" with {switches.in_words(bits)}" if bits else "")


def results(score):
    """What an error score is worth, in a word."""
    return "very good" if score <= PERFECT else "good" if score <= GOOD else "poor" if score <= 2.8 * GOOD else "bad"


def verdict(ways):
    """What the best one has going for it, as a title and the reason, or None if nobody has used it."""
    first = ways[0]
    if not first["used"]:
        return None
    text = f"{in_words(first)}."
    other = next((w for w in ways[1:] if w["more"] or w["wrong"]), None)
    if other and other["more"]:
        text += f" {other['name']} comes next, with {other['more']}% more errors to expect."
    elif other:
        text += f" {other['name']} leaves as few errors, but {other['wrong']} of {other['used']} discs went wrong."
    return {"title": f"Burns best at {first['name']}", "reason": text}


def in_brief(way):
    """The same as in_words() in a narrow list: "Used 200 times by 40 people: very good, score 47, 198 of 200 right"."""
    used, checked = way["used"], way["right"] + way["wrong"]
    if not used:
        return f"{_unused(way)}. Its score should be about {way['score']}"
    text = f"Used {_times(used)}" + (f" by {way['people']:,} people" if way["people"] > 1 else "")
    text += f": {results(way['score'])}, score {way['score']}"
    if way["wrong"]:
        return f"{text}, {way['right']:,} of {checked:,} right"
    return text + ("" if not checked else ", right" if used == 1 else ", all right")


def backing(way):
    """Whether several people got the same with a way, for people. Nothing if nobody has tried it."""
    tried, agree = way.get("tried", 0), way.get("agree", 0)
    if tried < 2:
        return "Only one person has found this so far" if tried else ""
    if agree < 2:
        return f"The {tried:,} people who tried it got very different results"
    if agree == tried:
        who = "Everyone" if tried > EACH else "Both people" if tried == 2 else f"All {tried} people"
    else:                                       # not of everybody, because old results are only counted
        who = f"{share(way)} of the people" if tried > EACH else f"{agree} of the {tried} people"
    return f"{who} who tried it got about the same"


def share(way):
    """How many of a large crowd got the same: "95%"."""
    return f"{100 * way['agree'] // way['tried']}%"


def _unused(way):
    return "Only tried in test burns so far" if way.get("tried") else "Nobody has used it yet"


def _times(count):
    return {1: "once", 2: "twice"}.get(count, f"{count:,} times")


def in_words(way):
    """How often a way was used and what came of it: "Used 200 times by 40 people, with very good results: error score
    47, and 198 of 200 discs were right"."""
    used, checked, word = way["used"], way["right"] + way["wrong"], results(way["score"])
    if not used:
        return f"{_unused(way)}. The error score should be about {way['score']}"
    text = f"Used {_times(used)}" + (f" by {way['people']:,} people" if way["people"] > 1 else "") + (
        f", with a {word} result" if used == 1 else f", with {word} results")
    text += f": error score {way['score']}"
    if not checked:
        return text
    if used == 1:
        return text + (", but the disc was not right" if way["wrong"] else ", and the disc was right")
    return text + (f", and {way['right']:,} of {checked:,} discs were right" if way["wrong"] else
                   ", and every disc was right")
