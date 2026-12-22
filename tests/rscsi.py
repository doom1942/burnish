#!/usr/bin/env python3
# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Lets the real cdrecord use the simulated drive.

cdrecord can use a drive in another computer. It starts a program there, and the two
talk over stdin and stdout. This is such a program, for the drive macscsi opens:

    RSH=tests/rscsi.py MACSCSI=build/macscsi-fake cdrecord dev=REMOTE:here:0,0,0 -v ...

Requests are a letter and lines of numbers. Answers start with A and a number.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
from pitglyph.drive import NoAnswer, Session, pick_drive  # noqa: E402

RECEIVE = 0x01              # flag: the command returns data
BUFFER = 126 * 512          # the largest transfer, as on USB


def answer(*numbers, data=b""):
    sys.stdout.buffer.write("".join(["A", *(f"{n}\n" for n in numbers)]).encode() + data)
    sys.stdout.buffer.flush()


def send(session, line):
    """S: one command. The answer has the bytes moved, an error class, errno, the
    SCSI status, and the sense data."""
    size, flags, cdb_size, _sense_size, timeout = (int(float(line())) for _ in range(5))
    cdb = sys.stdin.buffer.read(cdb_size)
    receive = bool(flags & RECEIVE)
    data = b"" if receive else sys.stdin.buffer.read(size)
    try:
        r = session.execute(cdb, alloc=size, data=data, timeout_ms=timeout * 1000 or 30000,
                            direction="in" if receive and size else "out" if size else "none")
    except NoAnswer:
        return answer(0, 3, 5, 0, 0)
    sense = b"" if r.ok else r.sense[:18]
    if os.environ.get("RSCSI_LOG"):
        with open(os.environ["RSCSI_LOG"], "a", encoding="utf-8") as f:
            print(cdb.hex(), size if receive else -size, "" if r.ok else r.why, file=f)
    return answer(len(r.data) if receive else size if r.ok else 0, 0, 0, 0 if r.ok else 2, len(sense),
                  data=sense + (r.data if receive else b""))


def main():
    def line():
        return sys.stdin.buffer.readline().decode().strip()
    with Session(pick_drive(None).selector) as session:
        while letter := sys.stdin.buffer.read(1).decode():
            if letter == "S":
                send(session, line)
            elif letter == "V":             # version
                line()
                answer(9, data=b"PitGlyph\0")
            elif letter == "O":             # open: bus, channel, target, unit
                line()
                answer(0, 0, 0, 0, 0)
            elif letter in "DM":            # how much at once
                answer(min(int(line()), BUFFER))
            elif letter == "B":             # is there such a bus?
                bus, _channel = line(), line()
                answer(int(bus == "0"))
            elif letter == "T":             # choose a drive
                place = [line() for _ in range(4)]
                answer(0 if place[2:] == ["0", "0"] else -1)
            elif letter in "NAIRFC":        # buses, ATAPI, initiator, reset, free, close
                line()
                answer({"N": 1, "A": 1, "I": -1}.get(letter, 0))
            else:
                sys.exit(f"unknown request {letter}")


if __name__ == "__main__":
    main()
