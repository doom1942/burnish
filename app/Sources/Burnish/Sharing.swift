// Copyright 2026 Lance D'Souza
// Licensed under the Apache License, Version 2.0. See LICENSE.
// SPDX-License-Identifier: Apache-2.0

import AppKit
import SwiftUI

extension JSON {
    /// Whether this saved result says something to others. The tool has the last word on it.
    var isWorthSharing: Bool {
        switch self.test.string {
        case "tune", "warmth", "check": return true
        case "burn":
            return self.disc.kind.string == "dvd" && !self.simulated.bool && !self.stopped.exists
                && self.after.array.contains { $0.test.string == "quality" && $0.json.exists }
        default: return false
        }
    }
}

extension AppModel {
    enum Fetching { case no, ifOld, now }

    // MARK: sharing

    /// What would be shared of a saved result, and the link to a form with that in it. Or why it cannot be.
    func prepareToShare(_ path: String, then: @escaping (JSON) -> Void) {
        let json = path.replacingOccurrences(of: ".html", with: ".json", options: [.anchored, .backwards])
        quietly(["share", json]) { event in
            if ["share", "error"].contains(event.event.string) { then(event) }
        }
    }

    /// Shows what would be shared, and opens the form. It is only sent when someone submits it there.
    func share(_ path: String) {
        prepareToShare(path) { event in
            let alert = NSAlert()
            guard let link = event.url.string.flatMap({ URL(string: $0) }) else {
                alert.messageText = "This cannot be shared"
                alert.informativeText = (event.message.string ?? "").sentence
                alert.runModal()
                return
            }
            alert.messageText = "Share this with everyone?"
            alert.informativeText = (event.text.string ?? "") + "\n\nA form on GitHub opens with this in it. Submit it there, and "
                + "a program adds it to the database. It takes a GitHub account, and everyone can see the form, with your name on it."
            alert.addButton(withTitle: "Open the Form")
            alert.addButton(withTitle: "Cancel")
            if alert.runModal() == .alertFirstButtonReturn { NSWorkspace.shared.open(link) }
        }
    }

    // MARK: what others have found

    /// When the copy of the database on this Mac was fetched.
    var databaseDate: Date? {
        let path = Core.folder.appendingPathComponent("database.json").path
        return (try? FileManager.default.attributesOfItem(atPath: path))?[.modificationDate] as? Date
    }

    /// Reads the copy of the database on this Mac, after fetching it again if that is wanted.
    func reloadDatabase(_ fetching: Fetching = .no) {
        guard !isFetching else { return }
        isFetching = fetching != .no
        let wish = fetching == .now ? ["--update"] : fetching == .ifOld ? ["--update-if-old"] : []
        quietly(["database"] + wish, onEvent: { [weak self] event in
            guard let self else { return }
            if event.event.string == "database" {
                self.database = event.database
                if event.fetched.bool { self.goByDatabase() }
            }
            if event.event.string == "error" {
                if fetching == .now { self.say((event.message.string ?? "").sentence) }
                if !self.database.exists {
                    self.isFetching = false
                    self.reloadDatabase()
                }
            }
        }, onEnd: { [weak self] in self?.isFetching = false })
    }

    /// Fetches it again if the copy is from another day, and if that is wanted.
    func keepDatabaseUpToDate() {
        guard keepsUpToDate, databaseDate.map({ Date().timeIntervalSince($0) > 72_000 }) ?? true else { return }
        reloadDatabase(.ifOld)
    }

    /// There may now be a best speed for the disc in the drive. A speed that someone has chosen stays.
    private func goByDatabase() {
        guard running == nil, plan.disc != nil, [0, BurnPlan.best].contains(plan.speed) else { return }
        plan.forgetDisc()
        if [.burn, .tune, .warmth].contains(tab) { lookAtDisc() }
    }
}

// MARK: - The database

/// What everyone has found and shared: the best way to burn a kind of disc, how burns came out, and what works with drives.
struct DatabaseView: View {
    @EnvironmentObject private var model: AppModel
    @State private var page = Page.best
    @State private var words = ""
    @State private var onlyMine = false

    private enum Page: String, CaseIterable, Identifiable {
        case best = "Best settings", burns = "Burns", drives = "Drives"
        var id: Self { self }
    }

    private struct Line: Identifiable {
        let id: Int
        let cells: [String]
        let help: String
    }

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 14) {
                Picker("Show", selection: $page) { ForEach(Page.allCases) { Text($0.rawValue).tag($0) } }
                    .pickerStyle(.segmented)
                    .labelsHidden()
                    .fixedSize()
                Toggle("Only this drive", isOn: $onlyMine).disabled(model.drives.isEmpty)
                Spacer()
                TextField("Search", text: $words, prompt: Text("Search for a drive or a maker’s code"))
                    .textFieldStyle(.roundedBorder)
                    .frame(maxWidth: 270)
            }
            .padding(12)
            let lines = self.lines
            table(lines).overlay { if lines.isEmpty { empty } }
            HStack(spacing: 12) {
                Text(status).foregroundStyle(.secondary)
                Spacer()
                Toggle("Keep it up to date", isOn: $model.keepsUpToDate)
                    .help("Fetches the latest from GitHub once a day while Burnish is open. Nothing is sent.")
                Button("Update now") { model.reloadDatabase(.now) }.disabled(model.isFetching)
                Button("Show on GitHub") { NSWorkspace.shared.open(Help.home.appendingPathComponent("tree/database")) }
            }
            .padding(12)
        }
        .onAppear { model.reloadDatabase() }
    }

    private var status: String {
        guard model.database.exists, let date = model.databaseDate else { return model.isFetching ? "Fetching it" : "Not fetched yet." }
        let count = model.database.results.int ?? 0
        return "\(count.formatted()) \(count == 1 ? "result" : "results"), fetched \(date.formatted(date: .abbreviated, time: .shortened))"
    }

    private var empty: some View {
        let what = page == .best ? "a test burn of a disc like that" : page == .burns ? "a burn like that" : "a check of a drive like that"
        return VStack(spacing: 10) {
            Text(model.database.exists ? "Nobody has shared \(what) yet" : "There is nothing here yet").font(.title3.weight(.semibold))
            Text("Results have a Share button. It opens a form that is filled in already, and a program does the rest.")
                .foregroundStyle(.secondary).multilineTextAlignment(.center).frame(maxWidth: 420)
        }
    }

    // MARK: the rows

    private var lines: [Line] {
        let rows = page == .best ? model.database.kinds.array : page == .burns ? model.database.burns.array
            : model.database.drives.array
        let mine = model.drive?.fullName
        let wanted = words.split(separator: " ").map { $0.lowercased() }
        return rows.enumerated().compactMap { number, row in
            if onlyMine, row.drive.string != mine { return nil }
            let line = Line(id: number, cells: cells(row), help: help(row))
            let text = line.cells.joined(separator: " ").lowercased()
            return wanted.allSatisfy { text.contains($0) } ? line : nil
        }
    }

    private func cells(_ row: JSON) -> [String] {
        let drive = row.drive.string ?? "", score = row.score.double.map { "\(Int($0.rounded()))" } ?? ""
        let disc = [row.disc.string ?? "", row.code.string ?? "", drive]
        switch page {
        case .best:
            let best = row.ways.array.first { $0.x.double == row.best.x.double && $0.switches.array.isEmpty }
            let title = row.verdict.title.string ?? "", name = row.best.name.string ?? ""
            return disc + [title.hasPrefix("Burns best") ? name : "\(name) (\(title.prefix(1).lowercased())\(title.dropFirst()))",
                           best?.score.double.map { "\(Int($0.rounded()))" } ?? "", number(row.tests)]
        case .burns:
            let speed = row.recipe.bool ? "a recipe" : row.x.double.map { "\($0.short)x" } ?? "not known"
            return disc + [speed, score, number(row["burns"])]
        case .drives:
            let warm = row.warm_up.exists ? (row.warm_up.helps.bool ? "helps" : "does not help") : "not tested"
            return [drive, row["counts"].string ?? "no known command", works(row.works["Jitter"]), warm, number(row.checks)]
        }
    }

    private func help(_ row: JSON) -> String {
        [row.verdict.title.string, row.verdict.reason.string].compactMap { $0 }.joined(separator: ". ")
    }

    private func number(_ value: JSON) -> String { value.int.map { $0.formatted() } ?? "" }

    /// [how many checks found that it works, how many that it does not]
    private func works(_ count: JSON) -> String {
        guard let yes = count[0].int, let no = count[1].int, yes + no > 0 else { return "not tried" }
        return no == 0 ? "works" : yes == 0 ? "does not work" : "works for \(yes) of \(yes + no)"
    }

    private func cell(_ line: Line, _ n: Int) -> some View {
        Text(line.cells.indices.contains(n) ? line.cells[n] : "").monospacedDigit().help(line.help)
    }

    @ViewBuilder private func table(_ lines: [Line]) -> some View {
        if page == .drives {
            Table(lines) {
                TableColumn("Drive") { cell($0, 0) }.width(min: 180, ideal: 260)
                TableColumn("Error counts by") { cell($0, 1) }.width(min: 100, ideal: 160)
                TableColumn("Jitter") { cell($0, 2) }.width(min: 80, ideal: 120)
                TableColumn("Warming up") { cell($0, 3) }.width(min: 80, ideal: 120)
                TableColumn("Checks") { cell($0, 4) }.width(60)
            }
        } else {
            Table(lines) {
                TableColumn("Disc") { cell($0, 0) }.width(min: 60, ideal: 70)
                TableColumn("Maker’s code") { cell($0, 1) }.width(min: 100, ideal: 150)
                TableColumn("Drive") { cell($0, 2) }.width(min: 140, ideal: 220)
                TableColumn(page == .best ? "Burns best at" : "Speed") { cell($0, 3) }.width(min: 90, ideal: 170)
                TableColumn("Error score") { cell($0, 4) }.width(80)
                TableColumn(page == .best ? "Test burns" : "Burns") { cell($0, 5) }.width(70)
            }
        }
    }
}
