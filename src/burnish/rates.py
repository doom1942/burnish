# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Find out which write speed a DVD drive has selected before sending it anything to burn.

A successful SET STREAMING only tells us that the drive took the command. Even with Exact set, the
speed it reports can be higher. GET PERFORMANCE type 0 gives us the plan for the whole disc. That can
guide a timed test, but cannot qualify a speed on its own.
"""

from . import mmc
from .drive import DriveError

DVD_X = 1385  # kB/s
TOLERANCE = 0.15  # do not count 2.4x as 2x or mistake a stalled transfer for 1x
USUAL = "normal"
TRACK = "track exact"
TEST_SECTORS = 400 * 512
METHODS = (USUAL, "matched exact", TRACK, "matched", "matched legacy")


def request(session, method, kbps, last):
    """Only standard speed requests. Also try matching the read rate to the requested write rate."""
    if method == "matched legacy":
        return session.insist(mmc.set_cd_speed(kbps, write_kbps=kbps), direction="none").ok
    if method not in METHODS:
        raise DriveError("unknown method for setting the write speed")
    read = max(kbps, 8 * DVD_X) if method == USUAL else kbps
    data = mmc.streaming_limits(read, last, kbps, exact=method in ("matched exact", TRACK))
    return session.insist(mmc.set_streaming(), direction="out", data=data).ok


def curve(session):
    """The planned speeds by sector. A drive need not provide this."""
    result = session.insist(mmc.get_write_performance(), alloc=1032)
    if result.ok:
        try:
            return mmc.parse_write_performance(result.data)
        except ValueError:
            pass
    return []


def matches(zones, kbps, sectors):
    """The reported rate must stay near the request across the recording, including the last zone."""
    return bool(zones and sectors and zones[-1][2] + 1 >= sectors
                and all(0.90 * kbps <= rate <= 1.10 * kbps for _, start, _, end in zones for rate in (start, end)))


def trial(session, method, kbps, room, sectors):
    last = min(sectors, room) - 1 if method == TRACK else room - 1
    accepted = request(session, method, kbps, last)
    zones = curve(session) if accepted else []
    return {"method": method, "accepted": accepted, "zones": zones, "matches": matches(zones, kbps, sectors)}


def try_rates(session, kbps, room, sectors, *, all_methods=False):
    """Stop at a promising way to ask, unless comparing methods. No writes, calibration or changes to the medium."""
    tried = []
    for method in METHODS:
        attempt = trial(session, method, kbps, room, sectors)
        tried.append(attempt)
        if not all_methods and (attempt["matches"] or (attempt["accepted"] and not attempt["zones"])):
            break  # no readback means only a timed test can tell
    return tried


def describe(trial):
    """The first location of each speed change in the proposed burn, including a ramp within a zone."""
    if not trial["accepted"]:
        return "request refused"
    if not trial["zones"]:
        return "no usable write plan"
    parts = []
    for first, start, _last, end in trial["zones"]:
        rate = f"{start / DVD_X:g}x"
        if end != start:
            rate += f" to {end / DVD_X:g}x"
        if first:
            rate += f" from {first * mmc.SECTOR / 1048576:g} MiB"
        parts.append(rate)
    return ", then ".join(parts)


def preview(session, disc):
    """Compare the advertised slowest and fastest speeds with 2x and 1x, without burning or saving a result."""
    if disc.get("kind") != "dvd" or disc.get("disc_status") != "blank":
        raise DriveError("a speed preview needs a blank writable DVD")
    room = disc.get("room")
    listed = disc.get("write_speeds_kbps")
    if not room or not listed:
        raise DriveError("the drive did not report both the capacity and write speeds for this DVD")
    report = []
    try:
        for kbps in sorted({max(listed), min(listed), 2 * DVD_X, DVD_X}, reverse=True):
            if kbps in listed:
                trials = [trial(session, USUAL, kbps, room, room)]
            else:
                trials = try_rates(session, kbps, room, min(TEST_SECTORS, room), all_methods=True)
            report.append({"asked_x": kbps / DVD_X, "listed": kbps in listed, "trials": trials})
    finally:
        restored = session.insist(mmc.set_streaming(), direction="out", data=mmc.RESTORE_SPEEDS).ok
    return {"speeds": report, "restored": restored}
