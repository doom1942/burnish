# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Reading what goes onto a disc some way ahead.

A drive has a buffer of its own, but a small one can be empty after a tenth of a second. So
the data is read by a thread that keeps well ahead of the drive. A Mac that is busy with
something else for a while then does not make the drive pause.
"""

import collections
import threading

from . import mmc

STEP = 512                      # sectors to read at a time (1 MiB)
MOST = 128                      # of those to have ready
READY = 40                      # that have to be there before a burn starts


class ReadAhead:
    """Hands out the sectors of source(sector, count) in order, as that would. Close it afterwards."""

    def __init__(self, source, sectors, most=MOST):
        self.source, self.sectors, self.most = source, sectors, most
        self.ready = collections.deque()            # what has been read: bytes, or what went wrong
        self.changed = threading.Condition()
        self.closed = False
        self.now, self.at = b"", 0                  # what is being handed out, and how far that is
        self.thread = threading.Thread(target=self._read, daemon=True)
        self.thread.start()

    def _read(self):
        for sector in range(0, self.sectors, STEP):
            with self.changed:
                self.changed.wait_for(lambda: self.closed or len(self.ready) < self.most)
                if self.closed:
                    return
            try:
                found = self.source(sector, min(STEP, self.sectors - sector))
            except Exception as e:                  # it is raised where the data is wanted
                found = e
            with self.changed:
                self.ready.append(found)
                self.changed.notify_all()
            if isinstance(found, Exception):
                return

    def fill(self):
        """Wait until there is enough to start with."""
        enough = min(READY, self.most, -(-self.sectors // STEP))
        with self.changed:
            self.changed.wait_for(lambda: len(self.ready) >= enough or
                                  any(isinstance(found, Exception) for found in self.ready))

    def __call__(self, _sector, count):
        want, out = count * mmc.SECTOR, []
        while want:
            if self.at == len(self.now):
                with self.changed:
                    self.changed.wait_for(lambda: self.ready)
                    if isinstance(self.ready[0], Exception):
                        raise self.ready[0]
                    self.now, self.at = self.ready.popleft(), 0
                    self.changed.notify_all()
            part = self.now[self.at:self.at + want]
            self.at += len(part)
            want -= len(part)
            out.append(part)
        return out[0] if len(out) == 1 else b"".join(out)

    def close(self):
        with self.changed:
            self.closed = True
            self.changed.notify_all()
        self.thread.join()
