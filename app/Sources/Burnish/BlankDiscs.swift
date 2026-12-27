// Copyright 2026 Lance D'Souza
// Licensed under the Apache License, Version 2.0. See LICENSE.
// SPDX-License-Identifier: Apache-2.0

import DiscRecording
import Foundation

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

/// What macOS does when a blank disc goes in, as in System Settings > CDs & DVDs. It asks, or it opens the disc in the Finder. That
/// puts an "Untitled DVD" on the desktop and into the sidebar, which stays there when the disc is gone.
enum BlankDiscSetting {
    private static let domain = "com.apple.digihub" as CFString
    private static let discs = ["com.apple.digihub.blank.cd.appeared", "com.apple.digihub.blank.dvd.appeared"]
    private static let doNothing = 1
    private static let place = "blankDiscsBefore"
    private static var before = Core.defaults?.dictionary(forKey: place) ?? [:]         // to put it back

    /// Whether it does nothing.
    static var isIgnore: Bool {
        CFPreferencesAppSynchronize(domain)
        return discs.allSatisfy { (now($0) as? [String: Any])?["action"] as? Int == doNothing }
    }

    private static func now(_ disc: String) -> Any? { CFPreferencesCopyAppValue(disc as CFString, domain) }

    /// Has it do nothing, or what it did before. Without that, it asks.
    static func ignore(_ wanted: Bool) {
        if wanted, !isIgnore {
            before = [:]
            for disc in discs { before[disc] = now(disc) }
            Core.defaults?.set(before, forKey: place)
        }
        for disc in discs {
            var action = before[disc]
            if wanted { action = ["action": doNothing] }
            CFPreferencesSetAppValue(disc as CFString, action.map { $0 as AnyObject }, domain)
        }
        CFPreferencesAppSynchronize(domain)
    }
}
