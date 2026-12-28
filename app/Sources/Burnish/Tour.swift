// Copyright 2026 Lance D'Souza
// Licensed under the Apache License, Version 2.0. See LICENSE.
// SPDX-License-Identifier: Apache-2.0

import AppKit

/// Does everything once, takes a picture of each screen, and quits. This is how the
/// app is checked without a drive: see "make app-test".
@MainActor
enum Tour {
    /// The window that pictures are taken of.
    private static var window: NSWindow? { Windows.main }

    static func beginIfAsked() {
        let asked = ProcessInfo.processInfo.environment
        guard let folder = asked["BURNISH_TOUR"].map({ URL(fileURLWithPath: $0, isDirectory: true) }) else { return }
        Task {
            // There are two of them: around the simple view with the disc, and past everything in the advanced one
            let isAboutDisc = asked["BURNISH_TOUR_OF"] == "disc"
            let failures = isAboutDisc ? await DiscTour.walk(folder) : await walk(folder)
            for failure in failures { print("FAILED: \(failure)") }
            print(failures.isEmpty ? "The tour finished without problems." : "The tour found problems.")
            fflush(stdout)
            if !failures.isEmpty { exit(1) }
            if isAboutDisc { exit(0) }
            // Quitting has to save a running scan too. "make app-test" checks that it did
            AppModel.shared.tab = .quality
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
        guard await wait(seconds: 20, until: { window?.isVisible ?? false }) else { return ["there is no window"] }
        failures += await welcome(folder)
        model.show(.burn)
        await picture("0 at first", folder)
        failures += await aboutDrive(folder)
        failures += blankDiscs()
        failures += await signingIn(folder)

        // Results that are already in the folder, if someone put any there
        let given = model.saved
        let image = ProcessInfo.processInfo.environment["BURNISH_TOUR_IMAGE"].map { URL(fileURLWithPath: $0) }
        if !given.isEmpty, let image { model.useBurnImage(image) }
        for result in given {
            model.open(result.id)
            let tab = Tab(test: result.test)
            _ = await wait(seconds: 20) { model.tab == tab && model.results[tab]?.report != nil }
            await picture("given \(result.test)", folder)
            model.results = [:]
        }
        model.plan = BurnPlan()
        if let files = ProcessInfo.processInfo.environment["BURNISH_TOUR_FILES"] {     // only for pictures of the app
            let chosen = try? FileManager.default.contentsOfDirectory(at: URL(fileURLWithPath: files),
                                                                      includingPropertiesForKeys: nil)
            model.tab = .burn
            model.addToBurn((chosen ?? []).sorted { $0.path < $1.path })
            model.lookAtDisc()
            _ = await wait(seconds: 30) { model.canStart && !(model.plan.disc?.ways.array.isEmpty ?? true) }
            await picture("given files", folder)
            model.plan.habits.showsAdvanced = true
            await picture("given files, more settings", folder)
            exit(0)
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

        model.scanMegabytes = AppModel.quick
        failures += await run("7 quick scan", folder) { $0.record.sampled.exists }
        model.scanMegabytes = 0
        if let image {
            failures += await burning(image, folder)
            failures += await copying(image, folder)
            failures += await sector(folder)
            failures += await testBurn(folder)
            failures += await warmthTest(folder)
            failures += await strategies(folder)
            failures += await closing(folder)
            failures += await slower(folder)
            failures += await burningFiles(folder)
        }
        failures += await sharing()

        model.tab = .saved
        await picture("9 results", folder)
        let made = model.saved.count - given.count
        if made != 18 { failures.append("\(made) results were saved instead of 18") }
        if let scan = model.saved.last(where: { $0.test == "quality" }) {
            model.open(scan.id)
            _ = await wait(seconds: 20) { model.tab == .quality && model.results[.quality]?.report != nil }
        }
        NSApp.appearance = NSAppearance(named: .darkAqua)
        pointAtGraph()
        await picture("9a opened again, dark", folder)
        if model.tab != .quality { failures.append("a saved scan did not open") }
        try? window.flatMap { AppModel.picture(of: $0) }?.write(to: folder.appendingPathComponent("9b as a saved picture.png"))
        NSApp.appearance = nil
        model.tab = .burn
        if let window {
            let usual = window.frame
            window.setFrame(CGRect(origin: usual.origin, size: window.minSize), display: true)
            await picture("9c at its smallest", folder)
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

    /// Waits for what is running to come to its end, whatever screens that goes through.
    private static func finish(_ what: String) async -> [String] {
        if await wait(seconds: 180, until: { AppModel.shared.running == nil }) { return [] }
        AppModel.shared.stop()
        return ["\(what) did not finish"]
    }

    /// What the drive says about itself. This one is a Plextor, which also keeps settings of its own.
    private static func aboutDrive(_ folder: URL) async -> [String] {
        let model = AppModel.shared
        model.tab = .drive
        guard await wait(seconds: 30, until: { model.about.exists && !model.isAskingDrive }) else {
            return ["the drive said nothing about itself: \(model.driveProblem ?? "no reason")"]
        }
        await picture("0a your drive", folder)
        guard model.about.keeps_some.bool else { return ["the drive does not seem to keep any settings"] }
        var failures = model.about.made_by.string == "Plextor" ? [] : ["it does not know who made the drive"]
        _ = await wait(seconds: 30) { !model.isAskingDrive && !model.plan.isLooking }
        model.change("powerec", to: "off")
        let isChanged = await wait(seconds: 90) {
            let kept = model.aboutWhenFree.settings.array.first { $0.key.string == "powerec" }
            return kept?.now.string == "off" && !model.isAskingDrive
        }
        if !isChanged {
            let kept = model.aboutWhenFree.settings.array.first { $0.key.string == "powerec" }
            let reason = model.isAskingDrive ? "it is still being asked" : model.driveProblem ?? "no reason"
            failures.append("PoweRec was not turned off, but is \(kept?.now.string ?? "not there"): \(reason)")
        }
        await picture("0b your drive, PoweRec off", folder)
        return failures
    }

    /// Looks into one of the sectors that were burned.
    private static func sector(_ folder: URL) async -> [String] {
        let model = AppModel.shared
        model.tab = .sectors
        _ = await wait(seconds: 30) { model.sectors.exists && !model.isReadingSector }
        model.readSector(100_000)
        _ = await wait(seconds: 30) { model.sectors.first.int == 100_000 }
        await picture("7h1 a sector", folder)
        let told = model.sectors
        if told.lines.array.count == 128, told.file.path.exists { return [] }
        return ["a sector could not be looked at: \(model.sectorProblem ?? "it says too little")"]
    }

    /// Closes a disc that was left open. The simulated drive takes it for one if there is a file with this name.
    private static func closing(_ folder: URL) async -> [String] {
        let model = AppModel.shared
        FileManager.default.createFile(atPath: folder.appendingPathComponent("disc.open").path, contents: nil)
        model.tab = .burn
        model.results[.burn] = nil
        model.plan.forgetDisc()
        model.lookAtDisc()
        guard await wait(seconds: 30, until: { model.plan.target.is_open.bool }) else { return ["the disc does not seem to be open"] }
        await picture("8j1 a disc that was left open", folder)
        model.closeDisc()
        let failures = await finish("closing the disc")
        await picture("8j2 closed", folder)
        return model.results[.burn]?.closed == true ? failures : failures + ["the disc was not closed"]
    }

    /// Asks the drive for less than it lists. This one goes along with that, and then has one more speed to choose from.
    private static func slower(_ folder: URL) async -> [String] {
        let model = AppModel.shared
        model.tab = .drive
        guard await wait(seconds: 60, until: { model.canAskForLess && model.about.exists && !model.isAskingDrive }) else {
            return ["the drive cannot be asked for less: \(model.plan.disc?.slower.problem.string ?? "no reason")"]
        }
        await picture("8k your drive, with a DVD-RW in it", folder)
        model.askForLess(erasing: true)
        _ = await wait(seconds: 60) { model.results[.drive]?.asking != nil || model.running == nil }
        await picture("8k1 asking for less", folder, wait: 2)
        var failures = model.results[.drive]?.askedSoFar == "It is asked for 1x." ? [] : ["it does not say which speed it asks for"]
        failures += await finish("asking for less")
        _ = await wait(seconds: 30) { model.plan.disc != nil && !model.plan.isLooking && !model.isAskingDrive }
        await picture("8k2 it goes along with that", folder)
        let shown = model.results[.drive] ?? Results()
        if shown.record.works[0].double != 1 { failures.append("the drive does not burn at 1x: \(shown.problem ?? "no reason")") }
        if model.plan.target.speeds_x.array.last?.double != 1 { failures.append("1x is not on offer") }
        if !model.about.so_far.array.contains(where: { $0.key.string == "slower" && $0.done.bool }) {
            failures.append("the page about the drive does not know what came of it")
        }
        model.tab = .auto
        await picture("8k3 what came of it", folder)
        if model.page.title != "It also does 1x" { failures.append("asking for less ends with “\(model.page.title)”") }
        model.forgetJob()
        return failures
    }

    /// Erases the disc, checks it, burns an image on it, and lets it be compared and scanned.
    private static func burning(_ image: URL, _ folder: URL) async -> [String] {
        let model = AppModel.shared
        var failures: [String] = []
        model.tab = .burn
        if !(await wait(seconds: 30) { model.plan.disc != nil }) { failures.append("the drive was not asked about the disc") }
        if !model.plan.target.erases_first.bool { failures.append("the disc does not seem to need erasing") }
        await picture("7a burn, before anything", folder)
        model.erase(whole: false)
        failures += await finish("erasing")
        if model.results[.burn]?.erased != true { failures.append("the disc was not erased") }

        model.tab = .quality
        failures += await run("7b blank disc", folder) { $0.isBlankCheck && $0.report != nil }

        model.tab = .burn
        model.useBurnImage(image)
        if !(await wait(seconds: 30) { model.plan.disc != nil && model.canStart }) {
            failures.append("the image could not be burned: \(model.plan.problem ?? model.plan.target.problem.string ?? "no reason")")
        }
        if model.plan.speed != BurnPlan.best { failures.append("Burn does not go by what others have shared") }
        await picture("7c burn, ready", folder)
        model.burn(erasing: false)          // it has just been erased
        _ = await wait(seconds: 60) { (model.results[.burn]?.share ?? 0) > 0.5 || model.running == nil }
        await picture("7d burn, running", folder)
        failures += await finish("the burn")
        await picture("7e burn, the scan after it", folder)
        if model.tab != .quality || model.results[.quality]?.report == nil { failures.append("the new disc was not scanned") }
        let scan = model.results[.quality] ?? Results()
        if !scan.record.burned.how.exists { failures.append("the scan does not say how the disc was burned") }
        if model.results[.compare]?.record.verdict.title.string != "Identical" { failures.append("the new disc is not the same") }
        let burned = model.results[.burn] ?? Results()
        if burned.report == nil || burned.record.stopped.exists { failures.append("burn: \(burned.problem ?? "not finished")") }
        if burned.record.after.array.count != 2 { failures.append("the burn does not say what came after it") }
        model.tab = .burn
        await picture("7f burned", folder)
        return failures
    }

    /// Copies the disc to an image, and compares it with the one that was burned.
    private static func copying(_ image: URL, _ folder: URL) async -> [String] {
        let model = AppModel.shared
        model.tab = .copy
        model.copy(to: folder.appendingPathComponent("copy.iso"))
        var failures = await finish("the copy")
        await picture("7g copied", folder)
        if model.results[.copy]?.made == nil { failures.append("copy: \(model.results[.copy]?.problem ?? "no image")") }
        model.tab = .compare
        model.image = image
        failures += await run("7h compared", folder) { $0.record.verdict.title.string == "Identical" }
        return failures
    }

    /// Burns files and folders on two discs, and makes an image of them.
    private static func burningFiles(_ folder: URL) async -> [String] {
        let model = AppModel.shared
        var failures: [String] = []
        model.tab = .burn
        model.addToBurn([folder.appendingPathComponent("files", isDirectory: true)])
        model.addToBurn([folder.appendingPathComponent("copy.iso")])
        model.plan.name = "Two things"
        model.plan.copies = 2
        model.plan.habits.scan = .none
        model.plan.habits.warmsUp = true
        model.plan.warmUp = 0.1
        if !(await wait(seconds: 30) { model.plan.disc != nil && model.canStart }) {
            failures.append("the files could not be burned: \(model.plan.problem ?? model.plan.target.problem.string ?? "no reason")")
        }
        await picture("7i burn files, ready", folder)
        model.burn(erasing: true)
        let warmed = await wait(seconds: 60) { model.results[.burn].map { $0.stage == "warm" && $0.share > 0.3 } ?? false }
        if !warmed { failures.append("the drive was not warmed up") }
        await picture("7i warming up", folder, wait: 0.1)
        if !(await wait(seconds: 180) { model.results[.burn]?.insert != nil || model.running == nil }) {
            failures.append("it did not ask for the second disc")
        }
        await picture("7j the next disc", folder, wait: 0.2)
        failures += await finish("the second disc")
        if model.results[.burn]?.record.copy[1].int != 2 { failures.append("there was no second disc") }
        if model.results[.compare]?.record.verdict.title.string != "Identical" { failures.append("the second disc is not the same") }

        model.tab = .burn
        model.saveImage(to: folder.appendingPathComponent("made.iso"))
        failures += await finish("the image")
        await picture("7k image made", folder)
        if model.results[.burn]?.made == nil { failures.append("image: \(model.results[.burn]?.problem ?? "not made")") }
        model.plan = BurnPlan()
        return failures
    }

    /// Burns stripes on the disc at each speed. After that, Burn has to know which one is best.
    private static func testBurn(_ folder: URL) async -> [String] {
        let model = AppModel.shared
        var failures: [String] = []
        model.tab = .tune
        if !(await wait(seconds: 30) { model.plan.disc != nil && model.canStart }) {
            failures.append("a test burn is not possible: \(model.plan.disc?.test_burn.problem.string ?? "no reason")")
        }
        await picture("8a test burn, ready", folder)
        model.burnTest(erasing: true)
        _ = await wait(seconds: 120) { (model.results[.tune]?.stripe.n.int ?? 0) > 8 || model.running == nil }
        await picture("8b test burn, burning", folder, wait: 0.2)
        _ = await wait(seconds: 120) { (model.results[.tune]?.counted.count ?? 0) > 8 || model.running == nil }
        await picture("8c test burn, counting", folder, wait: 0.2)
        failures += await finish("the test burn")
        await picture("8d test burn", folder)
        let shown = model.results[.tune] ?? Results()
        if shown.report == nil { failures.append("test burn: \(shown.problem ?? "no report was saved")") }
        if shown.record.learned.best.x.double != 4 { failures.append("the test burn did not find that 4x is best") }
        if !shown.record.others.holds.bool { failures.append("the test burn does not say whether others were right") }

        model.tab = .learned
        if !(await wait(seconds: 30) { !model.learned.isEmpty }) { failures.append("nothing was learned from the test burn") }
        await picture("8e best settings", folder)
        model.tab = .burn
        model.results[.burn] = nil
        if !(await wait(seconds: 30) { model.plan.speed == BurnPlan.best }) { failures.append("Burn does not know the best speed") }
        await picture("8f burn, best speed", folder)
        return failures
    }

    /// Burns the disc again and again with the drive cold and warm, as far as it gets in a few seconds.
    private static func warmthTest(_ folder: URL) async -> [String] {
        let model = AppModel.shared
        var failures: [String] = []
        model.tab = .warmth
        if !(await wait(seconds: 30) { model.canStart }) {
            failures.append("a warm-up test is not possible: \(model.plan.disc?.warmth.problem.string ?? "no reason")")
        }
        await picture("8g warm-up test, ready", folder)
        model.testWarmth(["--rest", "0.03", "--minutes", "0.03", "--mb", "100"])
        _ = await wait(seconds: 120) { (model.results[.warmth]?.burned.count ?? 0) > 3 || model.running == nil }
        await picture("8h warm-up test, running", folder, wait: 0.2)
        failures += await finish("the warm-up test")
        await picture("8i warm-up test", folder)
        let shown = model.results[.warmth] ?? Results()
        if shown.report == nil || shown.burned.count != 6 { failures.append("warm-up test: \(shown.problem ?? "not finished")") }
        return failures
    }

    /// Looks at the write strategies that a Plextor has made, and changes how it uses them.
    private static func strategies(_ folder: URL) async -> [String] {
        let model = AppModel.shared
        guard model.makesStrategies else { return ["this drive has no strategies of its own"] }
        model.tab = .strategies
        model.askForStrategies(["--mode", "off"])
        let failures = await finish("the list of strategies")
        await picture("8j strategies", folder)
        let told = model.results[.strategies]?.strategies ?? JSON(nil)
        return told.mode.string == "off" && told.strategies.array.count == 2 ? failures : failures + ["the strategies are not as expected"]
    }

    /// Makes the links that share a result, and counts what was shared by itself: what the drive says about itself, the drive check,
    /// the test burn, the burn that was scanned, and the first one again after the drive has burned slower than it says.
    private static func sharing() async -> [String] {
        let model = AppModel.shared
        var failures: [String] = []
        for (test, isGood) in [("check", true), ("warmth", false)] {        // a rest of two seconds says nothing to others
            var told: JSON?
            guard let result = model.saved.first(where: { $0.test == test && $0.isWorthSharing }) else { continue }
            model.prepareToShare(result.id) { told = $0 }
            _ = await wait(seconds: 30) { told != nil }
            // For a person to look over
            print("Shared \(test): \(told?.url.string ?? told?.message.string ?? "nothing")")
            if told?.url.exists != isGood { failures.append("sharing a \(test) did not go as it should") }
        }
        if !(await wait(seconds: 30) { model.sent == 5 }) { failures.append("\(model.sent) results were shared instead of 5") }
        return failures
    }

    /// When it opens for the first time, the app asks whether to sign in with GitHub. The answer is no for now.
    static func welcome(_ folder: URL) async -> [String] {
        let model = AppModel.shared
        guard await wait(seconds: 30, until: { window?.attachedSheet != nil }), let sheet = window?.attachedSheet else {
            return ["it did not ask whether to sign in"]
        }
        await picture("0 welcome", folder, of: sheet)
        model.useWithoutSigningIn()
        let isOver = await wait(seconds: 30) { window?.attachedSheet == nil && model.sharesResults == false }
        return isOver ? [] : ["it cannot be used without signing in"]
    }

    /// Has macOS leave blank discs alone, and then not any more.
    private static func blankDiscs() -> [String] {
        let model = AppModel.shared
        if model.keepsOffBlankDiscs { return [] }                // somebody wants it like that on this Mac
        model.keepMacOffBlankDiscs(true)
        let works = BlankDiscSetting.isIgnore
        model.keepMacOffBlankDiscs(false)
        return works && !BlankDiscSetting.isIgnore ? [] : ["macOS cannot be kept off blank discs"]
    }

    /// Signs in. Before that nothing is shared, and what others have found is not there. "make app-test" looks at what arrives.
    private static func signingIn(_ folder: URL) async -> [String] {
        let model = AppModel.shared
        model.tab = .database
        _ = await wait(seconds: 30) { model.plan.disc != nil }
        if model.account != nil || model.sent > 0 { return ["it shares results although nobody has signed in"] }
        if model.database.exists || model.plan.disc?.ways[0].exists ?? false { return ["anyone can see what others have found"] }
        await picture("0c database, signed out", folder)
        model.tab = .burn
        await picture("0d burn, signed out", folder)
        model.askToSignIn()
        guard await wait(seconds: 30, until: { window?.attachedSheet != nil }), let sheet = window?.attachedSheet else {
            return ["there is no way to sign in"]
        }
        await picture("0e sign in", folder, of: sheet)
        model.beginSignIn()
        guard await wait(seconds: 30, until: { if case .code? = model.signIn { return true } else { return false } }) else {
            return ["GitHub gave no code: \(String(describing: model.signIn))"]
        }
        await picture("0f the code", folder, of: sheet)
        guard await wait(seconds: 60, until: { if case .done? = model.signIn { return true } else { return false } }) else {
            return ["nobody could sign in: \(String(describing: model.signIn))"]
        }
        await picture("0g signed in", folder, of: sheet)
        model.leaveSignIn()
        guard await wait(seconds: 60, until: { model.sent > 0 }) else { return ["nothing was shared"] }
        guard await wait(seconds: 30, until: { window?.attachedSheet == nil }) else { return ["the window for signing in stays open"] }
        if model.sharesResults != true || model.account != "octocat" {
            return ["it does not remember who has signed in: \(model.account ?? "nobody")"]
        }
        guard await wait(seconds: 30, until: { model.plan.disc?.ways[0].exists ?? false }) else {
            return ["it does not go by what others have found"]
        }
        model.tab = .database
        await picture("0h database", folder)
        return model.database.kinds.array.isEmpty ? ["the database was not fetched"] : []
    }

    /// Moves the pointer onto the first graph, to show what it says there.
    private static func pointAtGraph() {
        guard let window, let screen = NSScreen.screens.first else { return }
        let spot = CGPoint(x: window.frame.minX + 520, y: screen.frame.maxY - window.frame.maxY + 220)
        CGEvent(mouseEventSource: nil, mouseType: .mouseMoved, mouseCursorPosition: spot, mouseButton: .left)?
            .post(tap: .cghidEventTap)
    }

    static func wait(seconds: Double, until done: @MainActor () -> Bool) async -> Bool {
        let deadline = Date().addingTimeInterval(seconds)
        while !done() {
            if Date() > deadline { return false }
            try? await Task.sleep(nanoseconds: 50_000_000)
        }
        return true
    }

    static func picture(_ name: String, _ folder: URL, wait seconds: Double = 0.7, of sheet: NSWindow? = nil) async {
        try? await Task.sleep(nanoseconds: UInt64(seconds * 1e9))
        guard let window = sheet ?? Self.window else { return }
        NSRunningApplication.current.activate(options: [.activateAllWindows, .activateIgnoringOtherApps])
        if sheet == nil { window.makeKeyAndOrderFront(nil) }
        try? await Task.sleep(nanoseconds: 300_000_000)
        let file = folder.appendingPathComponent(name + ".png")
        let capture = Process()
        capture.executableURL = URL(fileURLWithPath: "/usr/sbin/screencapture")
        capture.arguments = ["-x", "-o", "-l", String(window.windowNumber), file.path]
        try? capture.run()
        for _ in 0..<200 where capture.isRunning { try? await Task.sleep(nanoseconds: 50_000_000) }
        if capture.isRunning { capture.terminate() }        // a Mac in the cloud can get stuck there for good
        // Without permission to record the screen, draw the window again instead
        if !FileManager.default.fileExists(atPath: file.path) { try? AppModel.picture(of: window)?.write(to: file) }
    }
}
