// Copyright 2026 Lance D'Souza
// Licensed under the Apache License, Version 2.0. See LICENSE.
// SPDX-License-Identifier: Apache-2.0

import AppKit

/// Runs every test once, takes a picture of each screen, and quits. This is how
/// the app is checked without a drive: see "make app-test".
@MainActor
enum Tour {
    static func beginIfAsked() {
        guard let folder = ProcessInfo.processInfo.environment["PITGLYPH_TOUR"] else { return }
        Task {
            let failures = await walk(URL(fileURLWithPath: folder, isDirectory: true))
            for failure in failures { print("FAILED: \(failure)") }
            print(failures.isEmpty ? "The tour finished without problems." : "The tour found problems.")
            fflush(stdout)
            if !failures.isEmpty { exit(1) }
            // Quitting has to save a running scan too. "make app-test" checks that it did
            AppModel.shared.start()
            _ = await wait(seconds: 60) { (AppModel.shared.results[.quality]?.share ?? 0) > 0.1 }
            // From the run loop, as the menu does it. Quitting waits for the main queue,
            // which this task is on
            NSApp.perform(#selector(NSApplication.terminate(_:)), with: nil, afterDelay: 0)
        }
    }

    private static func walk(_ folder: URL) async -> [String] {
        let model = AppModel.shared
        var failures: [String] = []
        try? FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        guard await wait(seconds: 30, until: { !model.drives.isEmpty }) else {
            return ["no drive was found. The log says: \(model.log.map(\.text))"]
        }
        await picture("0 before a test", folder)

        // Results that are already in the folder, if someone put any there
        let given = model.saved
        for result in given {
            model.open(result.id)
            let tab = Tab(test: result.test)
            _ = await wait(seconds: 20) { model.tab == tab && model.results[tab]?.report != nil }
            await picture("given \(tab.rawValue.lowercased())", folder)
            model.results = [:]
        }

        for (number, tab) in [Tab.info, .check, .quality, .benchmark, .surface].enumerated() {
            let name = "\(number + 1) \(tab.rawValue.lowercased())"
            model.tab = tab
            model.start()
            if tab != .info {
                let early = tab == .check ? 0.2 : 0.6
                _ = await wait(seconds: 60) { (model.results[tab]?.share ?? 0) > early || model.running == nil }
                await picture(name + ", running", folder)
            }
            guard await wait(seconds: 180, until: { model.running == nil }) else {
                failures.append("\(tab.rawValue) did not finish")
                model.stop()
                break
            }
            await picture(name, folder)
            let shown = model.results[tab] ?? Results()
            if let problem = shown.problem ?? shown.unsupported { failures.append("\(tab.rawValue): \(problem)") }
            if tab == .info, !shown.panel.exists { failures.append("Disc info: nothing to show") }
            if tab != .info, shown.report == nil { failures.append("\(tab.rawValue): no report was saved") }
        }

        // Stopping early has to keep what was read
        model.tab = .quality
        model.start()
        _ = await wait(seconds: 60) { (model.results[.quality]?.share ?? 0) > 0.1 }
        model.stop()
        _ = await wait(seconds: 30) { model.running == nil }
        if model.results[.quality]?.record.stopped.string == nil { failures.append("a stopped scan was not saved") }
        await picture("6 stopped early", folder)

        model.tab = .saved
        await picture("7 saved", folder)
        // What the Help menu would send, in the log for a person to look over
        print("Drive report: \(Help.driveReport()?.absoluteString ?? "nothing")")
        if Help.driveReport() == nil { failures.append("there was no drive report") }

        let made = model.saved.count - given.count
        if made != 5 { failures.append("\(made) results were saved instead of 5") }
        if let scan = model.saved.last(where: { $0.test == "quality" }) {
            model.open(scan.id)
            _ = await wait(seconds: 20) { model.tab == .quality && model.results[.quality]?.report != nil }
        }
        NSApp.appearance = NSAppearance(named: .darkAqua)
        pointAtGraph()
        await picture("8 opened again, dark", folder)
        if model.tab != .quality { failures.append("a saved scan did not open") }
        try? AppModel.picture()?.write(to: folder.appendingPathComponent("9 as a saved picture.png"))
        return failures
    }

    /// Moves the pointer onto the first graph, to show what it says there.
    private static func pointAtGraph() {
        guard let window = NSApp.windows.first(where: { $0.isVisible && $0.canBecomeMain }),
              let screen = NSScreen.screens.first else { return }
        let spot = CGPoint(x: window.frame.minX + 590, y: screen.frame.maxY - window.frame.maxY + 220)
        CGEvent(mouseEventSource: nil, mouseType: .mouseMoved, mouseCursorPosition: spot, mouseButton: .left)?
            .post(tap: .cghidEventTap)
    }

    private static func wait(seconds: Double, until done: @MainActor () -> Bool) async -> Bool {
        let deadline = Date().addingTimeInterval(seconds)
        while !done() {
            if Date() > deadline { return false }
            try? await Task.sleep(nanoseconds: 50_000_000)
        }
        return true
    }

    private static func picture(_ name: String, _ folder: URL) async {
        try? await Task.sleep(nanoseconds: 700_000_000)
        guard let window = NSApp.windows.first(where: { $0.isVisible && $0.canBecomeMain }) else { return }
        NSRunningApplication.current.activate(options: [.activateAllWindows, .activateIgnoringOtherApps])
        window.makeKeyAndOrderFront(nil)
        try? await Task.sleep(nanoseconds: 300_000_000)
        let file = folder.appendingPathComponent(name + ".png")
        let capture = Process()
        capture.executableURL = URL(fileURLWithPath: "/usr/sbin/screencapture")
        capture.arguments = ["-x", "-o", "-l", String(window.windowNumber), file.path]
        try? capture.run()
        capture.waitUntilExit()
        // Without permission to record the screen, draw the window again instead
        if !FileManager.default.fileExists(atPath: file.path) { try? AppModel.picture()?.write(to: file) }
    }
}
