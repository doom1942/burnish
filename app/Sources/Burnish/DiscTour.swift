// Copyright 2026 Lance D'Souza
// Licensed under the Apache License, Version 2.0. See LICENSE.
// SPDX-License-Identifier: Apache-2.0

import AppKit

/// The part of the self-check that is about the window with the disc. It gets to know the drive with a DVD-RW, burns two
/// DVD+R discs with Auto, and presses the buttons that a person would press.
@MainActor
enum DiscTour {
    private static var model: AppModel { AppModel.shared }

    static func walk(_ folder: URL) async -> [String] {
        try? FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        guard let image = ProcessInfo.processInfo.environment["BURNISH_TOUR_IMAGE"].map({ URL(fileURLWithPath: $0) }) else {
            return ["there is no image to burn"]
        }
        var failures = await see("Get to know your drive")
        await Tour.picture("1 a drive that Burnish does not know", folder)
        failures += press("Start")
        _ = await Tour.wait(seconds: 180) { (model.results[.tune]?.stripe.n.int ?? 0) > 8 || model.running == nil }
        await Tour.picture("2 getting to know it", folder, wait: 0.2)
        failures += await see("Getting to know your drive", seconds: 1)
        _ = await Tour.wait(seconds: 180) { (model.results[.tune]?.counted.count ?? 0) > 8 || model.running == nil }
        await Tour.picture("3 counting the errors", folder, wait: 0.2)
        failures += await see("Your drive is ready", seconds: 180)
        await Tour.picture("4 the drive is ready", folder)
        failures += press("Eject")

        failures += await see("What goes on it?")
        await Tour.picture("5 a blank disc", folder)
        let name = image.deletingPathExtension().lastPathComponent
        for number in 1...3 {
            failures += await burn(image, name, number, folder)
            if number < 3 { failures += press("Burn another copy") }
        }
        failures += await look(at: image, folder)
        failures += await list(folder)
        await others(folder)
        return failures
    }

    /// Burns the next disc, and looks at how it came out.
    private static func burn(_ image: URL, _ name: String, _ number: Int, _ folder: URL) async -> [String] {
        if number == 1, !model.putOnDisc([image]) { return ["the image was not taken"] }
        var failures = await see(name)
        _ = await Tour.wait(seconds: 30) { model.canBurnByItself }
        if number == 1 { await Tour.picture("6 what goes on it", folder) }
        failures += press("Burn")
        _ = await Tour.wait(seconds: 180) { (model.results[.burn]?.share ?? 0) > 0.6 || model.running == nil }
        await Tour.picture("7 burning disc \(number)", folder, wait: 0.1)
        if model.results[.burn]?.plan.number.int != number { failures.append("disc \(number) goes by the wrong number of others") }
        _ = await Tour.wait(seconds: 180) { model.running != .burn }
        if number == 2 { await Tour.picture("8 comparing", folder, wait: 0.1) }
        _ = await Tour.wait(seconds: 180) {
            model.running == nil || (model.running == .quality && (model.results[.quality]?.share ?? 0) > 0.6)
        }
        if number == 2 { await Tour.picture("8a counting the errors", folder, wait: 0) }
        if !(await Tour.wait(seconds: 180) { model.running == nil }) { return failures + ["disc \(number) did not get finished"] }
        _ = await Tour.wait(seconds: 20) { model.plan.disc != nil }
        await Tour.picture("9 disc \(number)", folder)
        let shown = model.results[.burn] ?? Results(), verdict = shown.record.auto.verdict
        if verdict.title.string == nil || model.page.title != verdict.title.string {
            failures.append("disc \(number): “\(model.page.title)” \(shown.problem ?? "")")
        }
        if shown.record.after[0].title.string != "Identical" { failures.append("disc \(number) is not the same") }
        if number > 1, model.page.scores.count != number { failures.append("disc \(number) is not compared with the ones before it") }
        return failures
    }

    /// Looks at the last disc as if it had come from somewhere else.
    private static func look(at image: URL, _ folder: URL) async -> [String] {
        model.forgetJob()
        var failures = await see("How good is it?")
        await Tour.picture("a a disc that is burned", folder)
        failures += press("Count the errors")
        _ = await Tour.wait(seconds: 60) { (model.results[.quality]?.share ?? 0) > 0.5 || model.running == nil }
        await Tour.picture("a1 counting its errors", folder, wait: 0)
        _ = await Tour.wait(seconds: 180) { model.running == nil }
        failures += await see("This one is fine")
        await Tour.picture("a2 its errors", folder)
        model.compare(with: image)
        _ = await Tour.wait(seconds: 180) { model.running == nil }
        failures += await see("It is the same")
        await Tour.picture("a3 compared", folder)
        failures += press("Done")
        failures += await see("How good is it?")
        failures += press("Copy to a new disc")
        _ = await Tour.wait(seconds: 180) { model.running == nil }
        failures += await see("Copy of a disc")             // the next one is blank, and the copy can go on it
        await Tour.picture("a4 copied, for a new disc", folder)
        failures += press("Clear")
        failures += await see("What goes on it?")
        if FileManager.default.fileExists(atPath: AppModel.copies.path) { failures.append("the copy was left behind") }
        await Tour.picture("a5 the next disc", folder)
        return failures
    }

    private static func list(_ folder: URL) async -> [String] {
        model.showsAll = true
        _ = await Tour.wait(seconds: 20) { model.discs.count > 3 }
        await Tour.picture("b all discs", folder)
        guard model.discs.count == 4 else { return ["\(model.discs.count) discs are listed instead of 4"] }
        model.old = model.discs[0]
        await Tour.picture("b1 an earlier disc", folder)
        let failures = press("Back")
        model.showsAll = false
        return failures
    }

    /// What there is no disc or drive for here, in both appearances and at the smallest size.
    private static func others(_ folder: URL) async {
        let drives = model.drives
        model.drives = drives.map { Drive(JSON(["selector": $0.id, "vendor": "ASUS", "product": "SDRW-08D2S-U"])) }
        await Tour.picture("c no disc", folder)
        model.drives = []
        await Tour.picture("c1 no drive", folder)
        model.drives = drives
        NSApp.appearance = NSAppearance(named: .darkAqua)
        await Tour.picture("c2 dark", folder)
        model.old = model.discs.last
        await Tour.picture("c3 a disc, dark", folder)
        model.old = nil
        NSApp.appearance = nil
        if let window = Windows.disc {
            window.setFrame(CGRect(origin: window.frame.origin, size: window.minSize), display: true)
            model.old = model.discs.last
            await Tour.picture("c4 at its smallest", folder)
            model.old = nil
        }
    }

    // MARK: pressing buttons

    /// Presses a button in the window with the disc.
    private static func press(_ name: String) -> [String] {
        let page = model.page
        guard let deed = page.deeds.first(where: { $0.name == name }), deed.isOn else {
            return ["there is no button “\(name)” to press on “\(page.title)”"]
        }
        deed.run()
        return []
    }

    /// Waits until the window has this title.
    private static func see(_ title: String, seconds: Double = 30) async -> [String] {
        if await Tour.wait(seconds: seconds, until: { model.page.title == title }) { return [] }
        return ["it says “\(model.page.title)” and not “\(title)”: \(model.page.text)"]
    }
}
