// Copyright 2026 Lance D'Souza
// Licensed under the Apache License, Version 2.0. See LICENSE.
// SPDX-License-Identifier: Apache-2.0

import AppKit
import SwiftUI

extension AppModel {
    /// Whether the disc in the drive will do for a warm-up test.
    var canTestWarmth: Bool {
        guard let test = plan.disc?.warmth else { return false }
        return test.exists && !test.problem.exists
    }

    func askToTestWarmth() {
        let minutes = plan.disc?.warmth.minutes.double ?? 180
        let alert = NSAlert()
        alert.messageText = "Use this \(plan.kind) for a warm-up test?"
        alert.informativeText = (plan.mayLose ? "Everything on the disc will be lost. " : "")
            + "It is burned six times, and you can go on using it afterwards. The test takes about "
            + "\(Int((minutes / 60).rounded())) hours. Leave the drive alone until then."
        alert.addButton(withTitle: "Start Test")
        alert.addButton(withTitle: "Cancel")
        makeDeliberate(alert.buttons[0])
        if alert.runModal() == .alertFirstButtonReturn { testWarmth() }
    }

    /// `more` is for the self-check, which cannot wait for a drive to get cold.
    func testWarmth(_ more: [String] = []) {
        launch(.warmth, ["warmth", driveID, "--yes", "--erase", "--unmount", "--out-dir", Core.folder.path] + more,
               saying: "Warm-up test started")
    }
}

/// The three ways that the test compares.
private struct Kind: Identifiable {
    let id: String
    let name: String
    let colour: Color

    static let all = [Kind(id: "rest", name: "After a rest", colour: Ink.second),
                      Kind(id: "work", name: "Right after other work", colour: Ink.speed),
                      Kind(id: "warm-up", name: "After warming up", colour: Ink.first)]

    static func named(_ id: String?) -> Kind? { all.first { $0.id == id } }
}

/// The same disc, burned again and again with the drive cold and warm.
struct WarmthView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        let shown = model.results[.warmth] ?? Results()
        let record = shown.record, isEmpty = record.test.string != "warmth"
        Bench(about: record.disc.exists ? record : JSON(nil), sideWidth: 280) {
            if isEmpty {
                WarmthIntroduction()
            } else {
                BurnsStrip(order: record.order.array.compactMap(\.string), done: shown.burned.count,
                           isRunning: model.running == .warmth).frame(height: 78)
                graph(shown)
            }
        } side: {
            Headline(tab: .warmth, title: record.verdict.title.string, detail: record.verdict.reason.string,
                     hint: "Finds out whether to warm this drive up before a burn that matters.", doing: progress(shown))
            if !shown.burned.isEmpty { figures(shown.burned) }
            if model.running == nil {
                if isEmpty { WarmthDisc() } else { Button("Test again") { model.results[.warmth] = nil } }
            }
            ReportButtons(path: shown.report, record: record)
        }
        .onAppear { model.lookAtDiscAgain() }
        .onChange(of: model.driveID) { _ in
            model.plan.forgetDisc()
            model.lookAtDisc()
        }
    }

    private func progress(_ shown: Results) -> String? {
        let steps = ["erase": "erasing", "rest": "resting", "warm": "warming up", "write": "burning", "count": "counting errors"]
        guard let n = shown.step.n.int, let step = steps[shown.stage] else { return "Getting ready" }
        var parts = ["Burn \(n + 1) of \(shown.step["count"].int ?? 0), \(step)"]
        if let left = shown.now.remaining_s.double { parts.append(duration(left)) }
        return parts.joined(separator: ", ")
    }

    private func duration(_ seconds: Double) -> String {
        let minutes = Int((seconds / 60).rounded())
        return minutes >= 100 ? "about \(((Double(minutes) / 60).formatted(.number.precision(.fractionLength(1))))) hours left"
            : "\(minutes) min left"
    }

    private func graph(_ shown: Results) -> some View {
        let burns = shown.burned.compactMap { burn in Kind.named(burn.after.string).map { (kind: $0, points: points(burn)) } }
        let lines = burns.map { (kind: $0.kind, line: Plot.line(through: $0.points)) }
        return Plot(names: Kind.all.map { .init(text: $0.name, colour: $0.colour) }, note: "error score. 100 is about the limit",
                    marks: lines.map { .line($0.line, $0.kind.colour) } + burns.map { .dots($0.points, $0.kind.colour) },
                    floor: 101, limit: 100, ticks: Plot.sizes(sectors: shown.end)) { column in
            var said: [String] = []
            for kind in Kind.all {
                let scores = lines.filter { $0.kind.id == kind.id }.compactMap { $0.line[column] }.map { "\(Int($0.rounded()))" }
                if !scores.isEmpty { said.append("\(kind.name): \(scores.joined(separator: " and "))") }
            }
            return said.isEmpty ? [] : said + [Plot.place(column, sectors: shown.end)]
        }
    }

    private func points(_ burn: JSON) -> [(share: Double, value: Double)] {
        burn.places.array.compactMap { place in
            guard let at = place.at.double, let score = place.score.double else { return nil }
            return (share: at, value: score)
        }
    }

    private func figures(_ burns: [JSON]) -> some View {
        Grid(alignment: .trailing, horizontalSpacing: 10, verticalSpacing: 5) {
            GridRow {
                Color.clear.gridCellUnsizedAxes([.horizontal, .vertical])
                Text("Each burn").foregroundStyle(.secondary).fixedSize()
                    .help("The error score: 0 is perfect. 100 is about as many errors as a player should have to cope with.")
            }
            ForEach(Kind.all) { kind in
                let scores = burns.filter { $0.after.string == kind.id }.compactMap { $0.score.double }
                GridRow {
                    HStack(spacing: 6) {
                        Dot(colour: kind.colour)
                        Text(kind.name)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    Text(scores.map { "\(Int($0.rounded()))" }.joined(separator: ", "))
                }
            }
        }
        .monospacedDigit()
    }
}

/// The burns in the order in which they are made, with a block for each in the colour of its kind.
private struct BurnsStrip: View {
    let order: [String]
    let done: Int
    let isRunning: Bool

    var body: some View {
        Drawing { pen, size in
            pen.write("Burns", x: 14, y: 17.5, .left, Ink.label, size: 12, weight: .semibold)
            pen.write("the same disc again and again", x: Double(size.width) - 14, y: 17.5, .right, size: 12)
            let left = 48.0, width = (Double(size.width) - left - 16) / Double(max(order.count, 1))
            for (n, id) in order.enumerated() {
                let block = CGRect(x: left + Double(n) * width, y: 34, width: width - 3, height: Double(size.height) - 48)
                let strength = done > n ? 1 : done == n && isRunning ? 0.55 : 0.16
                pen.fill(Path(roundedRect: block, cornerRadius: 3), (Kind.named(id)?.colour ?? Ink.first).opacity(strength))
            }
        }
        .background(Ink.screen)
        .clipShape(RoundedRectangle(cornerRadius: 8))
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Burns")
        .accessibilityValue("\(done) of \(order.count) done")
    }
}

/// What it does, before there is anything to show.
private struct WarmthIntroduction: View {
    var body: some View {
        VStack(spacing: 14) {
            Image(systemName: "thermometer.medium").font(.system(size: 44, weight: .light)).foregroundColor(Ink.accent)
            Text("Does it burn better once it is warm?").font(.system(size: 22, weight: .semibold))
            Text("A laser changes as it warms up, so the first burn after a break can come out worse. This burns one disc six "
                 + "times: after 30 minutes of rest, right after other work, and after a rest and 10 minutes of warming up. "
                 + "Then it compares them.")
                .foregroundStyle(.secondary).multilineTextAlignment(.center).frame(maxWidth: 460)
            Text("If warming up helps, Burn does it by itself from then on.")
                .foregroundStyle(.secondary).multilineTextAlignment(.center).frame(maxWidth: 460)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}

/// The disc in the drive, and how long the test would take.
private struct WarmthDisc: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        let plan = model.plan, test = plan.disc?.warmth ?? JSON(nil)
        Rows(title: "Disc") {
            if model.disc == nil {
                Text("Put in a DVD-RW or a DVD+RW.").foregroundStyle(.secondary)
            } else if plan.disc == nil {
                Text(plan.silence?.sentence ?? "Asking the drive about the disc").foregroundStyle(.secondary)
            } else if let problem = test.problem.string {
                Text(problem.sentence).foregroundColor(Ink.bad).fixedSize(horizontal: false, vertical: true)
            } else {
                Text(plan.target.replaces.bool ? "\(plan.kind) with something on it" : "Blank \(plan.kind)")
                if let minutes = test.minutes.double {
                    Text("Takes about \((minutes / 60).formatted(.number.precision(.fractionLength(0...1)))) hours.")
                        .foregroundStyle(.secondary)
                }
            }
        }
        if let known = plan.disc?.warm_up, let title = known.verdict.title.string {
            Rows(title: known.from.string == "others" ? "Found by others" : "Last time") {
                Text(title).fontWeight(.medium)
                Text(known.verdict.reason.string ?? "").foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            }
        }
    }
}
