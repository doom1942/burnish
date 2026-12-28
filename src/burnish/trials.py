# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Trying every burn switch of a drive, to see which of them leave fewer errors.

A switch only does something from the start of a burn, so stripes on one disc would say little about
it. Instead, the start of a rewritable disc is burned again and again, always in the same place and at
the same speed, with the switches in another combination each time. pitforge.py does that.

Every switch is on in half of these burns, and every other one is then on as often as it is off. So
each burn says something about all of them, and with four of them eight burns are as good as sixteen
that try them one at a time. It also shows if two of them only do something together. learn.py works
out what each of them did. If something seems to help, there is another burn with just that, to make
sure.

All of them have to be alike in everything else. Many drives start a fast burn slowly and go on faster
from some place on. The ASUS that this was tried with does so at 4x: it is 3x up to 270 MB, then it
stops for three seconds and goes on at 4x. In eight burns with it, the errors before that place were
much the same. After it, some had twice as many as others, all the way to the end, and no switch
explained that. So a drive that does this gets the fastest speed below, where it does not.
"""

from . import learn, mmc, switches, warmth, writer

SIZE = warmth.SIZE              # sectors of each burn, and of those that show what a cold start costs
SURE = 2                        # more burns to make sure of something, at most
ENOUGH = 4                      # burns that say something, if the rest went wrong
# Which switches are on in each burn, by their number. If the drive or the disc changes on the way, that makes as
# little difference as possible. The first burn has nothing on, so any other one like that can stand in for it
ORDERS = {1: ((), (0,), (0,), ()),
          2: ((), (0, 1), (0,), (1,)),
          3: ((), (0, 1, 2), (0, 1), (2,), (0, 2), (1,), (1, 2), (0,)),
          4: ((), (0, 1, 2, 3), (0, 1), (2, 3), (0, 2), (1, 3), (0, 3), (1, 2))}


def order(available):
    """Which of these switches to have on in each burn, as bits. Empty if the drive has none."""
    single = switches.single(available)[:max(ORDERS)]
    return [sum(single[n] for n in on) for on in ORDERS[len(single)]] if single else []


def tried_with(tests):
    """The switches that these test burns have tried like this, as bits. More than that is not to be had from a disc."""
    bits = 0
    for test in tests:
        for burned in (test.get("trials") or {}).get("burns", ()):
            bits |= switches.named(burned["switches"])
    return bits


def size_for(disc, size=None):
    """How many sectors each burn has on this disc."""
    return min(size or SIZE, disc.get("room") or SIZE) // mmc.ECC * mmc.ECC


def steadier(disc, burned, asked):
    """If the drive changed its speed on the way in this burn: the fastest one on offer that is no faster than it was
    before that, in x. 0 if it did not do that, or if there is none. `asked` is the speed that it was asked for."""
    before = burned["changed"]["from"] if burned.get("changed") else 0
    return next((x for x, _kbps in writer.offered_speeds(disc) if x <= 1.1 * before and x < asked), 0)


def why_slower(burned, x):
    """What to tell people about that."""
    return ("This drive goes from {from:.0f}x to {to:.0f}x on the way. From there on, burns can differ a lot by "
            "themselves. ".format(**burned["changed"])
            + f"So the switches are compared at {x:g}x, where it does not do that.")


def found(tried, disc):
    """What such burns say: ([what each switch does], the ones to have on, as bits)."""
    about = learn.work_out([{"end": tried["sectors"], "room": disc.get("room"), "disc": disc, "trials": tried}])
    return (about["switches"], switches.named(about["best"]["switches"])) if about else ([], 0)


def to_make_sure(tried, disc):
    """If something seems to help and there was no burn with just that yet, that is worth one more."""
    on = found(tried, disc)[1]
    return [on] if on and all(switches.named(b["switches"]) != on for b in tried["burns"]) else []


def in_words(effects, on):
    """What came of it, for people."""
    if on:
        ratio = 1.0
        for effect in effects:
            if switches.named(effect["keys"]) & on:
                ratio *= effect["ratio"]
        return f"These discs come out better with {switches.in_words(on)}: {learn.percent(ratio)}."
    worse = [switches.in_words(switches.named(e["keys"])) for e in effects if e["sure"] and e["ratio"] > 1]
    if worse:
        return f"None of the drive's switches makes these discs better, and {learn.listed(worse)} makes them worse."
    return "None of the drive's switches makes a clear difference to these discs, so they stay as they are."
