// Copyright 2026 Lance D'Souza
// Licensed under the Apache License, Version 2.0. See LICENSE.
// SPDX-License-Identifier: Apache-2.0

import DiscRecording

/// Asks macOS for the blank discs in every drive, for as long as Burnish is open. Otherwise the Finder takes them. It does not notice
/// what Burnish does with a disc after that, so each time that one is erased leaves another "Untitled DVD" in its sidebar.
final class BlankDiscs {
    private var drives: [DRDevice] = []         // that have been asked for

    /// Does that for drives that were not there before.
    func askFor() {
        drives.removeAll { !$0.isValid() }
        for case let drive as DRDevice in DRDevice.devices() ?? [] {
            let isNew = !drives.contains { $0.isEqual(to: drive) }
            guard isNew else { continue }
            drive.acquireMediaReservation()
            drives.append(drive)
        }
    }

    /// Leaves them to the Finder again.
    func letGo() {
        for drive in drives { drive.releaseMediaReservation() }
        drives = []
    }
}
