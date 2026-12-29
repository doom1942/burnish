// Copyright 2026 Lance D'Souza
// Licensed under the Apache License, Version 2.0. See LICENSE.
// SPDX-License-Identifier: Apache-2.0

import AppKit
import SwiftUI
import UniformTypeIdentifiers

/// What is about to be burned, on what, and how.
struct BurnPlan {
    enum Source { case image, files }

    enum Scan: String, CaseIterable, Identifiable, Codable {
        case quick, full, none

        var id: Self { self }
        var name: String {
            switch self {
            case .quick: return "Quick scan"
            case .full: return "Full scan"
            case .none: return "No scan"
            }
        }
    }

    enum BookType: String, CaseIterable, Identifiable, Codable {
        case drive, rom, own

        var id: Self { self }
        var name: String {
            switch self {
            case .drive: return "Up to the drive"
            case .rom: return "DVD-ROM"
            case .own: return "What it is"
            }
        }
    }

    /// The choices that are the same for most burns, so they are remembered.
    struct Habits: Codable, Equatable {
        var compares = true
        var scan = Scan.quick
        var ejects = false
        var checksItself = false
        var bookType = BookType.drive
        var calibrates = true
        var protects = true
        var showsAdvanced = false
        var warmsUp: Bool?          // nil is what a test of this drive says
        var recipe = ""             // of someone's own

        init() {}

        /// Anything that an older version did not know yet is as usual.
        init(from decoder: Decoder) throws {
            let saved = try decoder.container(keyedBy: CodingKeys.self)
            compares = try saved.decodeIfPresent(Bool.self, forKey: .compares) ?? compares
            scan = try saved.decodeIfPresent(Scan.self, forKey: .scan) ?? scan
            ejects = try saved.decodeIfPresent(Bool.self, forKey: .ejects) ?? ejects
            checksItself = try saved.decodeIfPresent(Bool.self, forKey: .checksItself) ?? checksItself
            bookType = try saved.decodeIfPresent(BookType.self, forKey: .bookType) ?? bookType
            calibrates = try saved.decodeIfPresent(Bool.self, forKey: .calibrates) ?? calibrates
            protects = try saved.decodeIfPresent(Bool.self, forKey: .protects) ?? protects
            showsAdvanced = try saved.decodeIfPresent(Bool.self, forKey: .showsAdvanced) ?? showsAdvanced
            warmsUp = try saved.decodeIfPresent(Bool.self, forKey: .warmsUp)
            recipe = try saved.decodeIfPresent(String.self, forKey: .recipe) ?? recipe
        }

        static func remembered() -> Habits {
            Core.defaults?.data(forKey: "burning").flatMap { try? JSONDecoder().decode(Habits.self, from: $0) } ?? Habits()
        }

        func remember() {
            Core.defaults?.set(try? JSONEncoder().encode(self), forKey: "burning")
        }
    }

    // What
    var source = Source.image
    var image: URL?
    var files: [URL] = []
    var name = ""                   // of a disc made of files. Empty means the usual one
    var about = JSON(nil)           // what would be on the disc
    var problem: String?            // why it cannot be burned
    var isReading = false           // it is being looked at
    var version = 0                 // to tell an answer about earlier files from one about these

    // On what
    var disc: JSON?                 // what the disc allows. Nil until the drive has been asked
    var silence: String?            // why the drive does not say
    var isLooking = false
    var discsSeen = 0               // to tell an answer about an earlier disc from one about this one

    // How
    var habits = Habits.remembered() { didSet { if habits != oldValue { habits.remember() } } }
    static let best = -1.0          // a speed: what test burns found
    static let slowest = -3.0       // always resolve against the disc about to be written
    static let own = -2.0           // and a recipe of someone's own
    var speed = 0.0                 // zero is the fastest there is
    var warmUp: Double?             // minutes, if not as usual. The self-check has little time
    var switches = Set<String>()    // of the drive, to have on
    var copies = 1
    var simulates = false
    var layerBreak = 0              // sectors on the first layer. Zero shares them out

    var target: JSON { disc?.target ?? JSON(nil) }
    /// What kind of disc it is, as people say it.
    var kind: String {
        let name = disc?.info.disc.type.string ?? "disc"
        return name.components(separatedBy: " sequential")[0].components(separatedBy: " restricted")[0]
    }
    var isTooBig: Bool {
        guard let size = about.sectors.int, let room = target.room.int else { return false }
        return size > room
    }
    /// Why it cannot go through a burn with the laser on low, if that is what was asked for.
    var noSimulation: String? {
        guard simulates, target.exists, !target.problem.exists else { return nil }
        if !target.simulates.bool { return "A \(kind) has no test mode, so it would really be burned." }
        return target.replaces.bool ? "A test run needs a blank disc. Erase this one first." : nil
    }
    var isReady: Bool {
        about.exists && problem == nil && !isReading && !isLooking && !target.problem.exists && !isTooBig && noSimulation == nil
            && (speed != BurnPlan.own || Recipe(habits.recipe) != nil)
    }
    /// Whether a test has shown that this drive burns better once it is warm.
    var isBetterWarm: Bool { disc?.warm_up.helps.bool ?? false }
    /// Whether to warm it up first.
    var warmsUp: Bool { !simulates && (habits.warmsUp ?? isBetterWarm) }
    var warmUpMinutes: Double { warmUp ?? (isBetterWarm ? disc?.warm_up.minutes.double : nil) ?? 10 }
    /// Whether to warn that there may be something on the disc that will be lost.
    var mayLose: Bool { !target.exists || target.replaces.bool }
    /// The name for a disc made of files, if one has been typed in.
    var ownName: String? {
        let name = name.trimmingCharacters(in: .whitespaces)
        return name.isEmpty ? nil : name
    }
    /// What it is called: the file, or the name of the disc.
    var title: String { source == .image ? image?.lastPathComponent ?? "" : ownName ?? about.label.string ?? "" }

    /// Sets the speed and the switches to one of the ways that others have burned such a disc.
    mutating func use(_ way: JSON) {
        speed = BurnPlan.own
        switches = Set(way.switches.array.compactMap(\.string))
        habits.recipe = recipe(of: way)
        if way.recipe.array.count < 2 { speed = way.x.double ?? 0 }
    }

    /// Whether these are set to that way.
    func uses(_ way: JSON) -> Bool {
        guard switches == Set(way.switches.array.compactMap(\.string)) else { return false }
        return way.recipe.array.count < 2 ? speed == way.x.double : speed == BurnPlan.own && habits.recipe == recipe(of: way)
    }

    /// "6, 4@3230", as someone would write it.
    private func recipe(of way: JSON) -> String {
        let room = target.room.double ?? 2_295_104
        var parts: [String] = []
        for part in way.recipe.array {
            let speed = String(format: "%g", part[1].double ?? 0), from = Int((part[0].double ?? 0) * room * 2048 / 1e6)
            parts.append(from > 0 ? "\(speed)@\(from)" : speed)
        }
        return parts.joined(separator: ", ")
    }

    mutating func forgetDisc() {
        disc = nil
        silence = nil
        discsSeen += 1
    }

    mutating func forgetContents() {
        about = JSON(nil)
        problem = nil
        isReading = false
        version += 1
    }
}

/// The speed for each part of a disc, as someone writes it: "6, 4@2300" is 6x, and 4x from 2,300 MB on.
struct Recipe {
    let argument: String            // as the tool wants it
    let meaning: String

    init?(_ text: String) {
        var parts: [(speed: Double, from: Double)] = []
        for part in text.lowercased().replacingOccurrences(of: "x", with: "").split(separator: ",", omittingEmptySubsequences: false) {
            let numbers = part.split(separator: "@", omittingEmptySubsequences: false)
                .map { Double($0.trimmingCharacters(in: .whitespaces)) }
            guard numbers.count == (parts.isEmpty ? 1 : 2), let speed = numbers[0], (0.5...30).contains(speed) else { return nil }
            var from = 0.0
            if let last = parts.last {
                guard let start = numbers[1], start > last.from, start < 10_000 else { return nil }
                from = start
            }
            parts.append((speed: speed, from: from))
        }
        guard let last = parts.last else { return nil }
        argument = parts.map { $0.from > 0 ? "\($0.speed)@\($0.from)" : "\($0.speed)" }.joined(separator: ",")
        let early = zip(parts, parts.dropFirst()).map { "\($0.speed.short)x up to \(Int($1.from).formatted()) MB" }
        meaning = (early + ["\(last.speed.short)x"]).joined(separator: ", then ")
    }
}

extension AppModel {
    // MARK: choosing

    private static let imageEndings: Set = ["iso", "cdr", "img", "bin", "cue", "dvd", "dmg", "toast", "udf"]

    static func isImage(_ url: URL) -> Bool { imageEndings.contains(url.pathExtension.lowercased()) }

    func chooseBurnImage() {
        let panel = NSOpenPanel()
        panel.message = "Choose a disc image, such as an .iso file"
        if panel.runModal() == .OK, let url = panel.url { useBurnImage(url) }
    }

    func chooseBurnFiles() {
        let panel = NSOpenPanel()
        panel.message = "Choose files and folders to burn"
        panel.canChooseDirectories = true
        panel.allowsMultipleSelection = true
        if panel.runModal() == .OK { addToBurn(panel.urls) }
    }

    func useBurnImage(_ url: URL) {
        plan.source = .image
        plan.image = url
        lookAtContents()
    }

    func addToBurn(_ urls: [URL]) {
        plan.source = .files
        let known = Set(plan.files.map(\.standardizedFileURL))
        plan.files += urls.filter { !known.contains($0.standardizedFileURL) }
        lookAtContents()
    }

    func removeFromBurn(_ urls: Set<URL>) {
        plan.files.removeAll { urls.contains($0) }
        lookAtContents()
    }

    /// Something was dropped on the window: an image, or files for a disc of their own.
    func dropToBurn(_ urls: [URL]) -> Bool {
        let urls = urls.filter(\.isFileURL)
        guard running == nil, !urls.isEmpty else { return false }
        if plan.source == .image, urls.count == 1, Self.isImage(urls[0]) {
            useBurnImage(urls[0])
        } else {
            addToBurn(urls)
        }
        return true
    }

    /// Asks the tool what would be on the disc. Going through big folders takes it a moment.
    func lookAtContents() {
        results[.burn] = nil
        plan.forgetContents()
        guard let arguments = contents() else { return }
        plan.isReading = true
        let which = plan.version
        quietly(["image"] + arguments, onEvent: { [weak self] event in
            guard let self, self.plan.version == which else { return }
            if event.event.string == "image" { self.plan.about = event.image }
            if event.event.string == "error" { self.plan.problem = event.message.string }
        }, onEnd: { [weak self] in
            guard let self, self.plan.version == which else { return }
            self.plan.isReading = false
        })
    }

    /// The tool's arguments for what is going to be burned. Nil if nothing has been chosen.
    func contents() -> [String]? {
        if plan.source == .image { return plan.image.map { [$0.path] } }
        guard !plan.files.isEmpty else { return nil }
        var arguments = ["--files"] + (plan.ownName.map { ["--name", $0] } ?? [])
        if plan.files.count < 100 { return plan.files.map(\.path) + arguments }
        // A command can only be so long, so these go in a file
        let list = FileManager.default.temporaryDirectory.appendingPathComponent("Burnish files to burn")
        do {
            try Data(plan.files.map { $0.path + "\0" }.joined(separator: "").utf8).write(to: list)
            arguments += ["--paths-from", list.path]
        } catch {
            say(error.localizedDescription)
        }
        return arguments
    }

    /// Asks the drive about the disc in it. This leaves the disc mounted.
    func lookAtDisc() {
        guard running == nil, disc != nil, plan.disc == nil, plan.silence == nil, !plan.isLooking, !isAskingDrive else { return }
        plan.isLooking = true
        let which = plan.discsSeen
        quietly(["info", driveID, "--shared"], onEvent: { [weak self] event in
            guard let self, self.plan.discsSeen == which else { return }
            if event.event.string == "info" {
                self.plan.disc = event
                self.plan.speed = event.known.exists ? BurnPlan.best : 0
                self.plan.switches = self.switchesAlwaysOn.union(self.switchesThatHelp.filter { self.wish(for: $0) != false })
                self.plan.layerBreak = 0
                self.noticeBlankDisc()
            }
            if event.event.string == "error" { self.plan.silence = event.message.string }
        }, onEnd: { [weak self] in
            guard let self else { return }
            self.plan.isLooking = false
            if self.plan.discsSeen != which { return self.lookAtDisc() }
            if !self.isDriveUpToDate { self.lookAtDrive() }
        })
    }

    /// A blank disc cannot be the one that something was burned on or read from, so that is no longer shown.
    private func noticeBlankDisc() {
        let place: Tab? = job == .burn ? .burn : job == .count ? .quality : job == .compare ? .compare : job == .copy ? .copy : nil
        guard let place, results[place]?.report != nil, plan.target.exists, !plan.target.problem.exists,
              !plan.target.replaces.bool else { return }
        forgetJob()
    }

    /// For when a screen opens: a drive that did not answer may only have been busy.
    func lookAtDiscAgain() {
        if plan.silence != nil { plan.forgetDisc() }
        lookAtDisc()
    }

    // MARK: burning

    func askToBurn() {
        let erases = plan.target.erases_first.bool, replaces = plan.target.replaces.bool, name = plan.title
        if plan.simulates { return burn(erasing: false) }       // nothing can be lost
        let alert = NSAlert()
        alert.messageText = erases ? "Erase this \(plan.kind) and burn “\(name)” on it?" : "Burn “\(name)” on this \(plan.kind)?"
        var advice: [String] = []
        if replaces {
            advice.append("Everything on the disc will be lost.")
        } else if !plan.target.exists {
            advice.append("Burnish could not see what is on the disc. If it can be erased, everything on it will be lost.")
        } else if !plan.target.erasable.bool, plan.kind != "DVD+RW" {
            advice.append("This disc can only be burned once.")
        }
        if plan.copies > 1 { advice.append("After it come \(plan.copies - 1) more, each on a blank disc that you are asked for.") }
        if let note = plan.about.note.string { advice.append(note) }
        alert.informativeText = advice.joined(separator: " ")
        let warned = plan.mayLose
        alert.addButton(withTitle: erases ? "Erase and Burn" : "Burn")
        alert.addButton(withTitle: "Cancel")
        if warned { makeDeliberate(alert.buttons[0]) }
        if alert.runModal() == .alertFirstButtonReturn { burn(erasing: warned) }
    }

    /// The switches of the drive that are part of the best known way to burn this disc.
    private var switchesThatHelp: [String] { plan.disc?.known.best.switches.array.compactMap(\.string) ?? [] }

    /// Without `erasing`, the tool leaves a disc alone that turns out to have something on it.
    func burn(erasing: Bool) {
        guard let contents = contents() else { return }
        let habits = plan.habits
        var arguments = ["burn", driveID] + contents + ["--yes", "--unmount", "--after", habits.scan.rawValue,
                                                       "--out-dir", Core.folder.path]
        if erasing { arguments.append("--erase") }
        if plan.speed == BurnPlan.best { arguments += ["--speed", "best"] }
        if plan.speed == BurnPlan.slowest { arguments += ["--speed", "slowest"] }
        if plan.speed == BurnPlan.own, let recipe = Recipe(habits.recipe) { arguments += ["--speed", recipe.argument] }
        if plan.speed > 0 { arguments += ["--speed", String(plan.speed)] }
        arguments += plan.warmsUp ? ["--warm-up-minutes", String(plan.warmUpMinutes)] : ["--no-warm-up"]
        if habits.checksItself, plan.target.checks_itself.bool { arguments.append("--careful") }
        let switches = (plan.disc?.info.switches.array ?? []).compactMap { $0.key.string }.filter { plan.switches.contains($0) }
        if !switches.isEmpty { arguments += ["--switches", switches.joined(separator: ",")] }
        let unwanted = switchesThatHelp.filter { !plan.switches.contains($0) }
        if plan.speed == BurnPlan.best, !unwanted.isEmpty { arguments += ["--without", unwanted.joined(separator: ",")] }
        if habits.compares { arguments.append("--compare") }
        if habits.ejects { arguments.append("--eject") }
        if plan.copies > 1, !plan.simulates { arguments += ["--copies", String(plan.copies)] }
        if habits.bookType != .drive, plan.target.sets_book_type.bool { arguments += ["--book-type", habits.bookType.rawValue] }
        if !habits.calibrates { arguments.append("--no-calibrate") }
        if !habits.protects { arguments.append("--no-underrun-protection") }
        if plan.simulates { arguments.append("--simulate") }
        if plan.layerBreak > 0, plan.target.two_layers.bool { arguments += ["--layer-break", String(plan.layerBreak)] }
        launch(.burn, arguments, saying: plan.simulates ? "Test run started" : "Burn started")
    }

    /// Makes an image of the files instead of a disc.
    func askWhereToSaveImage() {
        guard let contents = contents() else { return }
        let panel = NSSavePanel()
        panel.message = "Where should the image go?"
        panel.allowedContentTypes = [UTType(filenameExtension: "iso") ?? .data]
        panel.nameFieldStringValue = plan.title + ".iso"
        if panel.runModal() == .OK, let url = panel.url { saveImage(of: contents, to: url) }
    }

    func saveImage(of contents: [String]? = nil, to url: URL) {
        guard let contents = contents ?? self.contents() else { return }
        launch(.burn, ["build"] + contents.filter { $0 != "--files" } + ["--out", url.path, "--force"], saying: "Image started")
    }

    func askToErase() {
        let alert = NSAlert()
        alert.messageText = "Erase this \(plan.kind)?"
        alert.informativeText = "Everything on the disc will be lost. This takes about a minute."
        let whole = NSButton(checkboxWithTitle: "Erase every sector, which takes as long as filling the disc", target: nil, action: nil)
        alert.accessoryView = whole
        alert.addButton(withTitle: "Erase")
        alert.addButton(withTitle: "Cancel")
        makeDeliberate(alert.buttons[0])
        if alert.runModal() == .alertFirstButtonReturn { erase(whole: whole.state == .on) }
    }

    func erase(whole: Bool) {
        launch(.burn, ["erase", driveID, "--yes", "--unmount", "--type", whole ? "full" : "quick"], saying: "Erase started")
    }

    /// For a disc that some program burned something on and never finished.
    func askToClose() {
        let alert = NSAlert()
        alert.messageText = "Close this \(plan.kind)?"
        alert.informativeText = "Some program burned something on it and left it open, so other drives and players may not read it. "
            + "Closing takes a few minutes. Nothing can be added to the disc after that."
        alert.addButton(withTitle: "Close the Disc")
        alert.addButton(withTitle: "Cancel")
        makeDeliberate(alert.buttons[0])
        if alert.runModal() == .alertFirstButtonReturn { closeDisc() }
    }

    func closeDisc() {
        launch(.burn, ["close", driveID, "--yes", "--unmount"], saying: "Closing the disc")
    }

    /// For what cannot be undone, pressing Return is not enough.
    func makeDeliberate(_ button: NSButton) {
        button.hasDestructiveAction = true
        button.keyEquivalent = ""
    }

    // MARK: stopping

    /// A burn that is stopped cannot be read, so make sure.
    func confirmStoppingBurn() -> Bool {
        let once = !plan.target.erasable.bool && plan.kind != "DVD+RW", isTest = running != .burn
        let isEnough = (results[.warmth]?.burned.count ?? 0) > 2 && running == .warmth       // for a result
        let alert = NSAlert()
        alert.messageText = isTest ? "Stop the test?" : "Stop the burn?"
        let kept = isEnough ? "What it has found so far is kept. " : isTest ? "Nothing is learned from it if you stop now. " : ""
        alert.informativeText = kept + (once ? "This disc cannot be used any more after that."
                                        : "The disc has to be burned again after that.")
        alert.addButton(withTitle: "Keep Burning")
        alert.addButton(withTitle: "Stop")
        return alert.runModal() == .alertSecondButtonReturn && canStop
    }

    /// Whether to quit now. Only a burn is worth asking about.
    func mayQuit() -> Bool {
        guard isWriting else { return true }
        return canStop ? confirmStoppingBurn() : true      // if it is closing the disc, quitting waits for that
    }
}

// MARK: - The screen

/// Burning: what goes on the disc, and then how fast it goes and how full the drive's buffer is.
struct BurnView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        let shown = model.results[.burn] ?? Results()
        Bench(about: shown.record.disc.exists ? shown.record : JSON(nil), sideWidth: 280) {
            if let insert = shown.insert {
                NextDisc(text: insert, isCopy: shown.isNextCopy)
            } else if shown.record.test.string == "burn" {
                graphs(shown)
            } else {
                Contents()
            }
        } side: {
            Headline(tab: .burn, title: title(shown), detail: detail(shown),
                     hint: "Burns an image, or your own files and folders. Then it checks the disc and shows how good it is.")
            if shown.record.burn.exists { Afterwards(tests: shown.record.after.array) }
            BesideOthers(found: shown.record.others)
            if let made = shown.made { MadeImage(url: made) }
            if model.running == nil, shown.record.burn.exists {
                Button("Burn another disc") { model.results[.burn] = nil }
            }
            if shown.insert == nil { DiscBox() }
            BurnOptions()
            if shown.record.burn.exists { numbers(shown.record) }
            ReportButtons(path: shown.report, record: shown.record)
        }
        .dropDestination(for: URL.self) { urls, _ in model.dropToBurn(urls) }
        .onAppear { model.lookAtDiscAgain() }
        .onChange(of: model.driveID) { _ in
            model.plan.forgetDisc()
            model.lookAtDisc()
        }
    }

    private func title(_ shown: Results) -> String? {
        if shown.erased { return "Erased" }
        if shown.closed { return "Closed" }
        if shown.made != nil { return "Image made" }
        guard shown.record.burn.exists else { return nil }
        return shown.record.stopped.exists ? "Not finished" : shown.record.simulated.bool ? "Tested" : "Burned"
    }

    private func detail(_ shown: Results) -> String? {
        if shown.erased { return "The disc is blank." }
        if shown.closed { return "Other drives and players can read it now." }
        return shown.made != nil ? "You can burn it now or later." : shown.record.summary.string
    }

    @ViewBuilder private func graphs(_ shown: Results) -> some View {
        SpeedPlot(shown: shown, name: "Write speed", asked: asked(shown))
        Plot(names: [.init(text: "Drive buffer", colour: Ink.first)], note: bufferNote(shown),
             marks: [.line(shown.buffer, Ink.first)], ceiling: 100, unit: "%", linesUp: true,
             ticks: Plot.sizes(sectors: shown.end)) { column in
            guard let level = shown.buffer[column] else { return [] }
            return ["\(level.short)% full", Plot.place(column, sectors: shown.end)]
        }
        .frame(maxHeight: 200)
        if !shown.scores.isEmpty {
            Plot(names: [.init(text: "Checked on the way", colour: Ink.second)], note: "error score. 100 is about the limit",
                 marks: [.line(shown.scores, Ink.second)], floor: 101, linesUp: true, limit: 100,
                 ticks: Plot.sizes(sectors: shown.end)) { column in
                guard let score = shown.scores[column] else { return [] }
                return ["error score \(Int(score.rounded()))", Plot.place(column, sectors: shown.end)]
            }
            .frame(maxHeight: 170)
        }
    }

    /// The speeds that a recipe asks for. A burn at one speed has none.
    private func asked(_ shown: Results) -> [Int: Double] {
        let parts = (shown.record.speed.parts.exists ? shown.record.speed.parts : shown.start.parts).array
        guard parts.count > 1 else { return [:] }
        var speeds: [Int: Double] = [:]
        for column in 0..<Plot.columns {
            let sector = Double(column) / Double(Plot.columns) * Double(shown.end)
            speeds[column] = parts.last { ($0[0].double ?? 0) <= sector }?[1].double
        }
        return speeds
    }

    private func bufferNote(_ shown: Results) -> String {
        shown.record.burn.lowest_buffer_pct.int.map { "never below \($0)%" } ?? "data waiting in the drive"
    }

    private func numbers(_ record: JSON) -> some View {
        let burn = record.burn
        return Group {
            Rows(title: "Write speed") {
                Row("Average", burn.average.x.double.map { "\($0.short)x" })
                Row("Start", burn.start.x.double.map { "\($0.short)x" })
                Row("End", burn.end.x.double.map { "\($0.short)x" })
            }
            Rows(title: "Time") {
                if record.erase_s.exists { Row("Erasing", time(record.erase_s)) }
                Row("Getting the laser ready", time(burn.ready_s))
                Row("Writing", time(burn.write_s))
                Row("Closing the disc", time(burn.close_s))
            }
        }
    }

    private func time(_ seconds: JSON) -> String? {
        seconds.double.map { $0 >= 90 ? "\(($0 / 60).formatted(.number.precision(.fractionLength(1)))) min" : "\(Int($0.rounded())) s" }
    }
}

/// Shown when it needs another disc: for the next copy, or to warm the drive up.
private struct NextDisc: View {
    let text: String
    let isCopy: Bool

    var body: some View {
        VStack(spacing: 14) {
            Image(systemName: "opticaldisc").font(.system(size: 54, weight: .light)).foregroundColor(Ink.accent)
            Text(text).font(.system(size: 22, weight: .semibold)).multilineTextAlignment(.center)
            Text(isCopy ? "It starts by itself. Press Stop if you do not want any more." : "It goes on by itself.")
                .foregroundStyle(.secondary)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}

/// What the tests after a burn said, with a way to look at each.
private struct Afterwards: View {
    @EnvironmentObject private var model: AppModel
    let tests: [JSON]

    var body: some View {
        if !tests.isEmpty {
            Rows(title: "Afterwards") {
                ForEach(Array(tests.enumerated()), id: \.offset) { _, test in
                    let tab = Tab(test: test.test.string ?? "")
                    VStack(alignment: .leading, spacing: 2) {
                        Text(test.title.string ?? "").fontWeight(.medium)
                        Text(test.reason.string ?? "").foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                        if test.json.exists, model.results[tab]?.report != nil {
                            Button("Show \(tab == .compare ? "comparison" : "scan")") { model.tab = tab }.buttonStyle(.link)
                        }
                    }
                }
            }
        }
    }
}

/// The disc in the drive, and whether it can be burned.
private struct DiscBox: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        let plan = model.plan
        Rows(title: "Disc") {
            if model.disc == nil {
                Text("Put in a disc to burn.").foregroundStyle(.secondary)
            } else if plan.disc == nil {
                Text(plan.silence?.sentence ?? "Asking the drive about the disc").foregroundStyle(.secondary)
            } else if let problem = plan.target.problem.string {
                Text(problem.sentence).foregroundColor(Ink.bad)
            } else {
                Text(plan.target.replaces.bool ? "\(plan.kind) with something on it" : "Blank \(plan.kind)")
                if let code = plan.disc?.info.disc.manufacturer_code.string {
                    Text("Maker’s code \(code)").foregroundStyle(.secondary).textSelection(.enabled)
                        .help("Shows who really made the disc, which can be another company than the one on the box")
                }
                if plan.target.erasable.bool, plan.target.replaces.bool { Button("Erase…") { model.askToErase() } }
            }
            if model.disc != nil, plan.target.is_open.bool {
                Text("It was never closed, so other players may not read it.").foregroundStyle(.secondary)
                Button("Close it…") { model.askToClose() }
            }
        }
        .fixedSize(horizontal: false, vertical: true)
        .disabled(model.running != nil)
    }
}

/// How to burn it, and what to do afterwards.
private struct BurnOptions: View {
    @EnvironmentObject private var model: AppModel

    /// Of what is next to the names. A menu would only be as wide as the first thing that was in it.
    private static let width: CGFloat = 198

    /// The speeds the drive offers for this disc, or common ones if it has not said.
    private var speeds: [Double] {
        let offered = model.plan.target.speeds_x.array.compactMap(\.double)
        if !offered.isEmpty { return offered }
        return (model.disc ?? "").hasPrefix("CD") ? [48, 32, 24, 16, 10, 4] : [16, 12, 8, 6, 4, 2]
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 9) {
            WaysToBurn(ways: model.plan.disc?.ways.array ?? [], isKnown: isKnown)
            Grid(alignment: .leading, horizontalSpacing: 12, verticalSpacing: 7) {
                GridRow {
                    Text("Speed").foregroundStyle(.secondary)
                    Picker("Speed", selection: $model.plan.speed) {
                        if let best = known.best.name.string { Text("Best known: \(best)").tag(BurnPlan.best) }
                        Text("Fastest").tag(0.0)
                        if let least = model.plan.target.slowest_x.double {
                            Text("Slowest (\(least.short)x)").tag(BurnPlan.slowest)
                        }
                        ForEach(speeds, id: \.self) { Text("\($0.short)x").tag($0) }
                        if model.plan.target.checks_itself.bool { Text("My own recipe").tag(BurnPlan.own) }
                    }
                    .labelsHidden()
                    .frame(width: Self.width)
                    .help(known.verdict.reason.string ?? "Slower is not always better. A test burn finds out what suits this kind of disc.")
                }
                if model.plan.speed == BurnPlan.best || model.plan.speed == BurnPlan.own {
                    GridRow {
                        Color.clear.gridCellUnsizedAxes([.horizontal, .vertical])
                        aboutSpeed.frame(width: Self.width, alignment: .leading)
                    }
                }
                GridRow {
                    Text("Copies").foregroundStyle(.secondary)
                    Stepper(value: $model.plan.copies, in: 1...50) { Text("\(model.plan.copies)").monospacedDigit() }
                }
                GridRow {
                    Text("Afterwards").foregroundStyle(.secondary)
                    Picker("Afterwards", selection: $model.plan.habits.scan) {
                        ForEach(BurnPlan.Scan.allCases) { Text($0.name).tag($0) }
                    }
                    .labelsHidden()
                    .frame(width: Self.width)
                    .help("Counts the errors on the new disc: in 360 places, or all of them")
                }
            }
            Toggle("Warm the drive up first", isOn: warmsUp)
                .disabled(model.plan.simulates)
                .help("Keeps the drive busy for \(model.plan.warmUpMinutes.short) minutes before it burns, without writing anything. "
                    + (model.plan.disc?.warm_up.verdict.reason.string
                       ?? "Some drives leave fewer errors that way. A warm-up test shows whether yours does."))
            Toggle("Check itself on the way", isOn: $model.plan.habits.checksItself)
                .disabled(model.plan.target.exists && !model.plan.target.checks_itself.bool)
                .help("Stops every 400 MB, counts the errors in what it has just burned, and goes on slower if there are too many. "
                    + "Takes a few minutes longer. DVD+R and DVD+RW can do this, because they go on exactly where they stopped.")
            Toggle("Compare every byte", isOn: $model.plan.habits.compares)
                .help("Reads the new disc and compares it with what was burned")
            Toggle("Eject when it is done", isOn: $model.plan.habits.ejects)
            DisclosureGroup("More settings", isExpanded: $model.plan.habits.showsAdvanced) { advanced.padding(.top, 8) }
        }
        .disabled(model.running != nil)
    }

    private var known: JSON { model.plan.disc?.known ?? JSON(nil) }

    /// Whether others can have burned this kind of disc, which takes a DVD that says who made it.
    private var isKnown: Bool {
        let disc = model.plan.disc?.info.disc ?? JSON(nil)
        return disc.manufacturer_code.exists && disc.kind.string == "dvd"
    }

    /// What burns of someone's own say, next to those of others.
    private var fromYourOwn: String {
        let theirs = model.plan.disc?.ways[0].name.string
        return "From your own discs." + (theirs == nil || theirs == known.best.name.string ? ""
                                         : " They count for more than what others have found.")
    }

    /// Where the best speed comes from, or a place to write a recipe.
    @ViewBuilder private var aboutSpeed: some View {
        VStack(alignment: .leading, spacing: 5) {
            if model.plan.speed == BurnPlan.own {
                TextField("Recipe", text: $model.plan.habits.recipe, prompt: Text("6, 4@2300"))
                Text(Recipe(model.plan.habits.recipe)?.meaning ?? "6, 4@2300 is 6x, and 4x from 2,300 MB on.")
            } else if known.exists {
                if let recipe = bestRecipe { Text(recipe) }
                Text(known.from.string != "others" ? fromYourOwn
                     : known.same.bool ? "From what others have shared."
                     : "From what others have shared, with another firmware in the same drive.")
            }
        }
        .foregroundStyle(.secondary)
        .fixedSize(horizontal: false, vertical: true)
    }

    /// The best known recipe with sizes in it, such as "6x up to 2.3 GB, then 4x".
    private var bestRecipe: String? {
        let parts = known.best.recipe.array
        guard parts.count > 1, let room = model.plan.target.room.double else { return nil }
        let speeds = parts.map { "\(($0[1].double ?? 0).short)x" }
        let ends = parts.dropFirst().map { " up to \(Plot.size(($0[0].double ?? 0) * room))" } + [""]
        return zip(speeds, ends).map { $0 + $1 }.joined(separator: ", then ")
    }

    /// Goes by the test of this drive until someone wants it otherwise.
    private var warmsUp: Binding<Bool> {
        Binding(get: { model.plan.warmsUp },
                set: { model.plan.habits.warmsUp = $0 == model.plan.isBetterWarm ? nil : $0 })
    }

    /// Whether to burn with this switch of the drive on.
    private func has(_ key: String) -> Binding<Bool> {
        Binding(get: { model.plan.switches.contains(key) },
                set: { if $0 { model.plan.switches.insert(key) } else { model.plan.switches.remove(key) } })
    }

    private var advanced: some View {
        let target = model.plan.target
        return VStack(alignment: .leading, spacing: 9) {
            Toggle("Set the laser first", isOn: $model.plan.habits.calibrates)
                .help("The drive tries out its laser on a spare part of this very disc before it starts. Leave this on, "
                    + "unless you want to see what difference it makes.")
            Toggle("Underrun protection", isOn: $model.plan.habits.protects)
                .help("If the Mac is too slow for a moment, the drive pauses and goes on where it was. Without it, the disc is lost. "
                    + "A pause can leave a weak spot, so keep an eye on the buffer.")
            Toggle("Test run, with the laser on low", isOn: $model.plan.simulates)
                .disabled(target.exists && !target.simulates.bool)
                .help("Goes through everything without writing. CD-R, CD-RW, DVD-R and DVD-RW can do this.")
            if let problem = model.plan.noSimulation {
                Text(problem).foregroundColor(Ink.bad).fixedSize(horizontal: false, vertical: true)
            }
            Grid(alignment: .leading, horizontalSpacing: 12, verticalSpacing: 7) {
                GridRow {
                    Text("Book type").foregroundStyle(.secondary)
                    Picker("Book type", selection: $model.plan.habits.bookType) {
                        ForEach(BurnPlan.BookType.allCases) { Text($0.name).tag($0) }
                    }
                    .labelsHidden()
                    .disabled(target.exists && !target.sets_book_type.bool)
                    .help("What a DVD+R calls itself. Some old players only take a DVD-ROM. Not every drive can be told, "
                        + "and many do this by themselves. The result says what the disc has become.")
                }
                if target.two_layers.bool {
                    GridRow {
                        Text("Layer 1").foregroundStyle(.secondary)
                        TextField("sectors", value: $model.plan.layerBreak, format: .number.grouping(.never))
                            .frame(width: 90)
                            .help("How many sectors go on the first layer, as a multiple of 16. With 0 it is half of them.")
                    }
                }
            }
            if model.hasSwitches {
                HStack {
                    Text("Of this drive").foregroundStyle(.secondary)
                    Spacer()
                    Button("What are these?") { model.tab = .drive }.buttonStyle(.link)
                }
                .padding(.top, 4)
                ForEach(Array((model.plan.disc?.info.switches.array ?? []).enumerated()), id: \.offset) { _, item in
                    Toggle(item.name.string ?? "", isOn: has(item.key.string ?? "")).help(item.text.string ?? "")
                }
            }
        }
    }
}

/// How others have burned this kind of disc in the same drive, the best way first. A click sets the speed to it.
private struct WaysToBurn: View {
    @EnvironmentObject private var model: AppModel
    let ways: [JSON]
    let isKnown: Bool

    var body: some View {
        if ways.isEmpty, isKnown, model.isSignedOut {
            VStack(alignment: .leading, spacing: 5) {
                Text("What has worked for others").font(.headline)
                Text("Somebody with a drive like yours may have burned this kind of disc already.").foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
                Button("Sign in to see it…") { model.askToSignIn() }.buttonStyle(.link)
            }
            .padding(.bottom, 6)
        }
        if !ways.isEmpty {
            VStack(alignment: .leading, spacing: 8) {
                Text("What has worked for others").font(.headline)
                if !ways[0].same.bool {
                    Text("Their drives are like yours, but have another firmware.").foregroundStyle(.secondary)
                }
                ForEach(Array(ways.prefix(5).enumerated()), id: \.offset) { n, way in
                    Button { choose(way, isBest: n == 0) } label: { row(way, isBest: n == 0) }.buttonStyle(.plain)
                }
                Button("Check on my drive…") { model.tab = .tune }.buttonStyle(.link)
                    .help("Opens the test burn, which shows whether this is right for your drive too. Every disc that you burn and scan "
                          + "checks it as well.")
            }
            .padding(.bottom, 6)
        }
    }

    /// Whether the best known way is one of these, and not one that someone's own discs have shown.
    private var isBestKnown: Bool { model.plan.disc?.known.from.string == "others" }

    private func choose(_ way: JSON, isBest: Bool) {
        if isBest, isBestKnown { model.plan.speed = BurnPlan.best } else { model.plan.use(way) }
    }

    private func row(_ way: JSON, isBest: Bool) -> some View {
        let isChosen = model.plan.speed == BurnPlan.best ? isBest && isBestKnown : model.plan.uses(way)
        let extra = way.more.int ?? 0, backing = way.backing.string ?? ""
        let note = isBest ? (isBestKnown ? "best" : "their best") : extra > 0 ? "+\(extra)% errors" : ""
        return HStack(alignment: .firstTextBaseline, spacing: 7) {
            Image(systemName: isChosen ? "smallcircle.filled.circle.fill" : "circle")
                .foregroundColor(isChosen ? Ink.accent : .secondary)
            VStack(alignment: .leading, spacing: 1) {
                HStack {
                    Text(way.name.string ?? "").fontWeight(isBest ? .semibold : .regular)
                    Spacer(minLength: 4)
                    Text(note).foregroundColor(isBest ? Ink.good : .secondary)
                }
                Text(way.said.string ?? "").font(.system(size: 11)).foregroundStyle(.secondary)
                if !backing.isEmpty {
                    Label(backing, systemImage: (way.agree.int ?? 0) > 1 ? "checkmark" : "questionmark")
                        .font(.system(size: 11)).foregroundStyle(.secondary).labelStyle(Close())
                }
            }
        }
        .fixedSize(horizontal: false, vertical: true)
        .contentShape(Rectangle())
        .accessibilityElement(children: .combine)
        .accessibilityAddTraits(isChosen ? .isSelected : [])
    }
}

/// A small symbol right next to the text.
private struct Close: LabelStyle {
    func makeBody(configuration: Configuration) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 4) {
            configuration.icon.imageScale(.small)
            configuration.title
        }
    }
}

// MARK: - What goes on the disc

/// An image, or a list of files and folders, and whether it fits.
private struct Contents: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Picker("What to burn", selection: $model.plan.source) {
                Text("A disc image").tag(BurnPlan.Source.image)
                Text("Files and folders").tag(BurnPlan.Source.files)
            }
            .pickerStyle(.segmented)
            .labelsHidden()
            .frame(maxWidth: 320)
            .onChange(of: model.plan.source) { _ in model.lookAtContents() }
            if model.plan.source == .image { ChosenImage() } else { ChosenFiles() }
            RoomBar()
        }
        .disabled(model.running != nil)
    }
}

/// Where something can be dropped.
private struct DropZone<Inside: View>: View {
    @ViewBuilder let inside: Inside

    var body: some View {
        VStack(spacing: 10) { inside }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .background(Color.primary.opacity(0.035), in: RoundedRectangle(cornerRadius: 10))
            .overlay(RoundedRectangle(cornerRadius: 10)
                .strokeBorder(Color.primary.opacity(0.18), style: StrokeStyle(lineWidth: 1, dash: [5, 4])))
    }
}

/// The icon that Finder shows for a file.
private struct FinderIcon: View {
    let url: URL
    let size: CGFloat

    var body: some View {
        Image(nsImage: NSWorkspace.shared.icon(forFile: url.path)).resizable().frame(width: size, height: size)
            .accessibilityHidden(true)
    }
}

private func howMany(_ files: Int) -> String { files == 1 ? "1 file" : "\(files.formatted()) files" }

private struct ChosenImage: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        let plan = model.plan
        DropZone {
            if let url = plan.image {
                FinderIcon(url: url, size: 72)
                Text(url.lastPathComponent).font(.title3.weight(.semibold)).lineLimit(1).truncationMode(.middle).help(url.path)
                if let problem = plan.problem {
                    Text(problem.sentence).foregroundColor(Ink.bad).multilineTextAlignment(.center).frame(maxWidth: 460)
                } else if plan.about.exists {
                    Text(details(plan.about)).foregroundStyle(.secondary)
                    if let note = plan.about.note.string {
                        Text(note).foregroundColor(Ink.bad).multilineTextAlignment(.center).frame(maxWidth: 460)
                    }
                } else {
                    Text("Looking at it").foregroundStyle(.secondary)
                }
                Button("Choose another…") { model.chooseBurnImage() }.padding(.top, 4)
            } else {
                Image(systemName: "opticaldisc").font(.system(size: 46, weight: .light)).foregroundColor(Ink.accent)
                Text("Drop a disc image here").font(.title3.weight(.semibold))
                Text("An .iso, .cdr, .img, .cue or .dmg file").foregroundStyle(.secondary)
                Button("Choose image…") { model.chooseBurnImage() }.padding(.top, 4)
            }
        }
    }

    private func details(_ about: JSON) -> String {
        [about.sectors.double.map(Plot.size), about.label.string.flatMap { $0.isEmpty ? nil : $0 },
         about.count.int.map(howMany), about.video.bool ? "DVD-Video" : nil].compactMap { $0 }.joined(separator: ", ")
    }
}

private struct ChosenFiles: View {
    @EnvironmentObject private var model: AppModel
    @State private var selected = Set<URL>()

    var body: some View {
        let plan = model.plan
        if plan.files.isEmpty {
            DropZone {
                Image(systemName: "folder").font(.system(size: 42, weight: .light)).foregroundColor(Ink.accent)
                Text("Drop files and folders here").font(.title3.weight(.semibold))
                Text("One folder on its own becomes the disc. A folder with a VIDEO_TS in it becomes a DVD that players can play.")
                    .foregroundStyle(.secondary).multilineTextAlignment(.center).frame(maxWidth: 420)
                Button("Choose files…") { model.chooseBurnFiles() }.padding(.top, 4)
            }
        } else {
            VStack(alignment: .leading, spacing: 10) {
                list(plan)
                if let problem = plan.problem { Text(problem.sentence).foregroundColor(Ink.bad) }
                if let note = plan.about.note.string { Text(note).foregroundColor(Ink.bad) }
                HStack(spacing: 10) {
                    Button("Add…") { model.chooseBurnFiles() }
                    Button("Remove") { remove() }.disabled(selected.isEmpty)
                    Spacer(minLength: 20)
                    Text("Name of the disc").foregroundStyle(.secondary)
                    TextField(plan.about.label.string ?? "", text: $model.plan.name).frame(maxWidth: 200)
                    Button("Save as image…") { model.askWhereToSaveImage() }
                        .disabled(!plan.about.exists || plan.isReading)
                        .help("Makes a disc image of these files instead of a disc")
                }
            }
        }
    }

    private func list(_ plan: BurnPlan) -> some View {
        let sizes = Dictionary(plan.about.items.array.map { ($0.path.string ?? "", $0) }, uniquingKeysWith: { first, _ in first })
        return List(plan.files, id: \.self, selection: $selected) { url in
            let item = sizes[url.path]
            HStack(spacing: 8) {
                FinderIcon(url: url, size: 18)
                Text(url.lastPathComponent).lineLimit(1).truncationMode(.middle).help(url.path)
                Spacer(minLength: 12)
                if let item {
                    if url.hasDirectoryPath { Text(howMany(item.count.int ?? 0)).foregroundStyle(.secondary) }
                    Text(Int64(item.size.int ?? 0).formatted(.byteCount(style: .file)))
                        .monospacedDigit().foregroundStyle(.secondary).frame(minWidth: 70, alignment: .trailing)
                }
            }
        }
        .listStyle(.bordered(alternatesRowBackgrounds: true))
        .onDeleteCommand(perform: remove)
    }

    private func remove() {
        model.removeFromBurn(selected)
        selected = []
    }
}

/// How much of the disc this takes.
private struct RoomBar: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        let plan = model.plan, size = plan.about.sectors.double, room = plan.target.room.double
        let share = size.flatMap { size in room.map { size / max($0, 1) } } ?? 0
        VStack(alignment: .leading, spacing: 6) {
            GeometryReader { space in
                ZStack(alignment: .leading) {
                    Capsule().fill(Color.primary.opacity(0.09))
                    Capsule().fill(plan.isTooBig ? Ink.bad : Ink.accent)
                        .frame(width: max(share > 0 ? 8 : 0, space.size.width * min(share, 1)))
                }
            }
            .frame(height: 8)
            HStack {
                Text(left(plan, size)).foregroundColor(plan.isTooBig ? Ink.bad : .primary)
                Spacer()
                Text(room.map { "Room for \(Plot.size($0))" } ?? "").foregroundStyle(.secondary)
            }
            .monospacedDigit()
        }
        .accessibilityElement(children: .combine)
    }

    private func left(_ plan: BurnPlan, _ size: Double?) -> String {
        if plan.isReading { return "Adding it up" }
        guard let size else { return "" }
        return plan.isTooBig ? "\(Plot.size(size)), which does not fit on this disc" : "\(Plot.size(size)) to burn"
    }
}
