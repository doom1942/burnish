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
        let image = ProcessInfo.processInfo.environment["PITGLYPH_TOUR_IMAGE"].map { URL(fileURLWithPath: $0) }
        if !given.isEmpty, let image { model.useBurnImage(image) }
        for result in given {
            model.open(result.id)
            let tab = Tab(test: result.test)
            _ = await wait(seconds: 20) { model.tab == tab && model.results[tab]?.report != nil }
            await picture("given \(result.test)", folder)
            model.results = [:]
        }
        model.plan = BurnPlan()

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

        model.scanMegabytes = AppModel.quick
        failures += await run("7 quick scan", folder) { $0.record.sampled.exists }
        model.scanMegabytes = 0
        if let image { failures += await burning(image, folder) }

        model.tab = .saved
        await picture("8 saved", folder)
        // What the Help menu would send, in the log for a person to look over
        print("Drive report: \(Help.driveReport()?.absoluteString ?? "nothing")")
        if Help.driveReport() == nil { failures.append("there was no drive report") }

        let made = model.saved.count - given.count
        if made != 9 { failures.append("\(made) results were saved instead of 9") }
        if let scan = model.saved.last(where: { $0.test == "quality" }) {
            model.open(scan.id)
            _ = await wait(seconds: 20) { model.tab == .quality && model.results[.quality]?.report != nil }
        }
        NSApp.appearance = NSAppearance(named: .darkAqua)
        pointAtGraph()
        await picture("9 opened again, dark", folder)
        if model.tab != .quality { failures.append("a saved scan did not open") }
        try? AppModel.picture()?.write(to: folder.appendingPathComponent("9 as a saved picture.png"))
        NSApp.appearance = nil
        model.tab = .burn
        if let window = NSApp.windows.first(where: { $0.isVisible && $0.canBecomeMain }) {
            let usual = window.frame
            window.setFrame(CGRect(origin: usual.origin, size: window.minSize), display: true)
            await picture("9 at its smallest", folder)
            window.setFrame(usual, display: true)
        }
        model.tab = .quality
        return failures
    }

    /// Runs what the open tab does, and makes sure that it gave what it should.
    private static func run(_ name: String, _ folder: URL, worked: (Results) -> Bool) async -> [String] {
        let model = AppModel.shared, tab = model.tab
        model.start()
        guard await wait(seconds: 180, until: { model.running == nil }) else {
            model.stop()
            return ["\(name): did not finish"]
        }
        await picture(name, folder)
        let shown = model.results[tab] ?? Results()
        return worked(shown) ? [] : ["\(name): \(shown.problem ?? shown.unsupported ?? "not as expected")"]
    }

    /// Erases the disc, checks it, burns an image on it and lets it be scanned.
    private static func burning(_ image: URL, _ folder: URL) async -> [String] {
        let model = AppModel.shared
        var failures: [String] = []
        model.tab = .burn
        if !(await wait(seconds: 30) { model.plan.disc != nil }) { failures.append("the drive was not asked about the disc") }
        if !model.plan.target.erases_first.bool { failures.append("the disc does not seem to need erasing") }
        await picture("7a burn, before anything", folder)
        model.erase(whole: false)
        _ = await wait(seconds: 60) { model.running == nil }
        if model.results[.burn]?.erased != true { failures.append("the disc was not erased") }

        model.tab = .quality
        failures += await run("7b blank disc", folder) { $0.isBlankCheck && $0.report != nil }

        model.tab = .burn
        model.useBurnImage(image)
        if !(await wait(seconds: 30) { model.plan.disc != nil && model.canStart }) {
            failures.append("the image could not be burned: \(model.plan.problem ?? model.plan.target.problem.string ?? "no reason")")
        }
        await picture("7c burn, ready", folder)
        model.burn(erasing: false)          // it has just been erased
        _ = await wait(seconds: 60) { (model.results[.burn]?.share ?? 0) > 0.5 || model.running == nil }
        await picture("7d burn, running", folder)
        if !(await wait(seconds: 180) { model.running == nil }) { failures.append("the burn did not finish") }
        await picture("7e burn, the scan after it", folder)
        if model.tab != .quality || model.results[.quality]?.report == nil { failures.append("the new disc was not scanned") }
        let burned = model.results[.burn] ?? Results()
        if burned.report == nil || burned.record.stopped.exists { failures.append("burn: \(burned.problem ?? "not finished")") }
        model.tab = .burn
        await picture("7f burned", folder)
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
