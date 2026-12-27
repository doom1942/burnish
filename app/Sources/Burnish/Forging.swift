// Copyright 2026 Lance D'Souza
// Licensed under the Apache License, Version 2.0. See LICENSE.
// SPDX-License-Identifier: Apache-2.0

import AppKit
import SwiftUI

/// What the next test burn should compare.
struct TestPlan {
    var skipped = Set<Double>()         // speeds that the drive offers, but that are left out
    var triesSwitches = false

    /// The speeds that the drive offers for this disc, with about how many minutes a test of only that would take.
    static func offered(_ disc: JSON?) -> [(x: Double, minutes: Double)] {
        (disc ?? JSON(nil)).test_burn.speeds.array.compactMap { item in
            item[0].double.map { (x: $0, minutes: item[1].double ?? 0) }
        }
    }
}

/// One of the ways that a test burn compares, and how it is drawn.
private struct Way: Identifiable {
    let id: Int
    let name: String
    let colour: Color
    let isPlain: Bool                   // a speed and nothing else that is new, which gets a line in the graph

    private static let colours = [Ink.first, Ink.second, Ink.speed, Ink.label]

    static func all(_ record: JSON) -> [Way] {
        let ways = record.ways.array
        let speeds = ways.filter { isPlain($0, in: record) }.compactMap { $0.x.double }
        return ways.enumerated().map { i, way in
            let speed = speeds.firstIndex(of: way.x.double ?? 0) ?? 0
            return Way(id: i, name: way.name.string ?? "", colour: colours[speed % colours.count], isPlain: isPlain(way, in: record))
        }
    }

    /// The first ways only differ in their speed. If the drive has a switch that helps, that can be on for all of them.
    static func isPlain(_ way: JSON, in record: JSON) -> Bool {
        way.switches.array.compactMap(\.string) == record.ways[0].switches.array.compactMap(\.string)
    }
}

extension AppModel {
    /// The speeds that will be compared.
    var speedsToTest: [(x: Double, minutes: Double)] {
        TestPlan.offered(plan.disc).filter { !testPlan.skipped.contains($0.x) }
    }

    /// Whether there is anything to compare, on a disc that it can be tried on.
    var canTest: Bool {
        guard let disc = plan.disc, disc.test_burn.exists, !disc.test_burn.problem.exists else { return false }
        return speedsToTest.count > 1 || (speedsToTest.count == 1 && testPlan.triesSwitches && hasSwitches)
    }

    var hasSwitches: Bool { !(plan.disc?.info.switches.array ?? []).isEmpty }

    /// About how long it takes, in minutes. Erasing comes on top of that.
    var minutesToTest: Int {
        let all = speedsToTest.map(\.minutes)
        let average = all.reduce(0, +) / Double(max(all.count, 1))
        let more: Double = testPlan.triesSwitches && hasSwitches ? plan.disc?.test_burn.try_minutes.double ?? 5 : 0
        return Int(((average + more) / 5).rounded()) * 5
    }

    func askToTest() {
        let about = plan.disc?.test_burn ?? JSON(nil), again = plan.target.erasable.bool || plan.kind == "DVD+RW"
        let alert = NSAlert()
        alert.messageText = again ? "Use this \(plan.kind) for a test burn?" : "Use up this \(plan.kind) for a test burn?"
        var advice: [String] = []
        if about.replaces.bool { advice.append("Everything on the disc will be lost.") }
        advice.append(again ? "You can burn it again afterwards." : "It cannot be used for anything else after that.")
        advice.append("The test takes about \(max(minutesToTest, 5)) minutes"
                      + (about.erases.bool ? ", after erasing all of the disc, which takes about as long." : "."))
        alert.informativeText = advice.joined(separator: " ")
        alert.addButton(withTitle: "Start Test Burn")
        alert.addButton(withTitle: "Cancel")
        makeDeliberate(alert.buttons[0])
        if alert.runModal() == .alertFirstButtonReturn { burnTest(erasing: about.replaces.bool || about.erases.bool) }
    }

    func burnTest(erasing: Bool) {
        var arguments = ["tune", driveID, "--yes", "--unmount", "--out-dir", Core.folder.path,
                         "--speeds", speedsToTest.map { String($0.x) }.joined(separator: ",")]
        if erasing { arguments.append("--erase") }
        if testPlan.triesSwitches, hasSwitches { arguments.append("--try-switches") }
        launch(.tune, arguments, saying: "Test burn started")
    }

    /// Asks the tool what all test burns together say.
    func reloadLearned() {
        quietly(["learned", "--dir", Core.folder.path]) { [weak self] event in
            if event.event.string == "learned" { self?.learned = event.kinds.array }
        }
    }
}

// MARK: - Test burn

/// One disc, burned at different speeds in turns, to see which of them suits it.
struct TestBurnView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        let shown = model.results[.tune] ?? Results()
        let record = shown.record, ways = Way.all(record)
        Bench(about: record.disc.exists ? record : JSON(nil), sideWidth: 280) {
            if !ways.isEmpty {
                TestBurnGraphs(shown: shown)
            } else if !shown.burned.isEmpty {
                TrialsPlot(burns: shown.burned, names: model.switchTitles)
                Spacer(minLength: 0)
            } else if shown.tries.isEmpty {
                Introduction()
            } else {
                TriesPlot(tries: shown.tries, names: model.switchNames)
                Spacer(minLength: 0)
            }
        } side: {
            Headline(tab: .tune, title: record.verdict.title.string, detail: record.verdict.reason.string,
                     hint: "Finds out how your drive burns one kind of disc best.", doing: progress(shown, ways))
            if let together = record.together.verdict.title.string {
                Rows(title: "With \(max(1, (record.together.tests.int ?? 2) + (record.together["burns"].int ?? 0) - 1)) earlier") {
                    Text(together).fontWeight(.medium)
                    Text(record.together.verdict.reason.string ?? "").foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            if record.learned.exists { figures(record, ways) }
            BesideOthers(found: record.others)
            if let found = record.signs_verdict.title.string {
                Rows(title: found) {
                    Text(record.signs_verdict.reason.string ?? "").foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                }
            }
            if model.running == nil {
                if ways.isEmpty { TestOptions() } else { Button("Test another disc") { model.results[.tune] = nil } }
            }
            ReportButtons(path: shown.report, record: record)
        }
        .onAppear { model.lookAtDiscAgain() }
        .onChange(of: model.driveID) { _ in
            model.plan.forgetDisc()
            model.lookAtDisc()
        }
    }

    private func progress(_ shown: Results, _ ways: [Way]) -> String? {
        guard !ways.isEmpty else {
            if shown.stage == "switches" { return "Finding out what the hidden switches do, before anything is burned" }
            if let n = shown.trial.n.int, shown.trials.on.exists == false {
                let what = ["erase": "erasing", "write": "burning", "count": "counting errors"][shown.stage] ?? "burning"
                return "Burn \(n + 1) of \(shown.trial["count"].int ?? 0), \(what), with \(shown.trial.text.string ?? "")"
            }
            return shown.stage == "erase" ? "Erasing all of the disc" : "Getting ready"
        }
        var parts: [String] = []
        if shown.stage == "count" {
            parts.append("Counting the errors in each stripe")
        } else if let n = shown.stripe.n.int, let way = shown.stripe.way.int, ways.indices.contains(way) {
            parts.append("Stripe \(n + 1) of \(shown.stripe["count"].int ?? 0), \(ways[way].name)")
        } else {
            parts.append("Getting the laser ready")
        }
        if let left = shown.now.remaining_s.double {
            parts.append(left >= 90 ? "\(Int((left / 60).rounded())) min left" : "\(Int(left)) s left")
        }
        return parts.joined(separator: ", ")
    }

    private func heading(_ name: String, _ meaning: String) -> some View {
        Text(name).foregroundStyle(.secondary).fixedSize().help(meaning)
    }

    private func name(_ name: String, _ ways: [Way]) -> some View {
        let colour = ways.first { $0.name == name }?.colour ?? Ink.first
        return HStack(spacing: 6) {
            Dot(colour: colour)
            Text(name)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func whole(_ value: JSON) -> String { value.double.map { "\(Int($0.rounded()))" } ?? "" }

    @ViewBuilder private func figures(_ record: JSON, _ ways: [Way]) -> some View {
        Grid(alignment: .trailing, horizontalSpacing: 10, verticalSpacing: 5) {
            GridRow {
                Color.clear.gridCellUnsizedAxes([.horizontal, .vertical])
                heading("Score", "0 is perfect. 100 is about as many errors as a player should have to cope with.")
                heading("PI errors", "In 8 blocks, on average. The limit is 280.")
                heading("Failures", "PI failures in a block, on average")
                heading("Minutes", "What a full disc takes")
            }
            ForEach(Array(record.learned.ways.array.enumerated()), id: \.offset) { _, way in
                if Way.isPlain(way, in: record) {
                    GridRow {
                        name(way.name.string ?? "", ways)
                        Text(whole(way.score))
                        Text(whole(way.pi_errors.average))
                        Text(way.pi_failures.average.double.map { $0.formatted(.number.precision(.fractionLength(2))) } ?? "")
                        Text(whole(way.minutes))
                    }
                }
            }
        }
        .monospacedDigit()
        let said = record.learned.switches.array.compactMap { $0.text.string } + record.notes.array.compactMap { $0.string }
        ForEach(Array(said.enumerated()), id: \.offset) { _, text in
            Text(text).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
        }
    }
}

/// How a disc came out next to what others got with one like it.
struct BesideOthers: View {
    let found: JSON

    var body: some View {
        if let title = found.title.string {
            Rows(title: title) {
                Text(found.text.string ?? "").foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            }
        }
    }
}

/// The stripes on the disc, how many errors each has, and what follows from that.
struct TestBurnGraphs: View {
    @EnvironmentObject private var model: AppModel
    let shown: Results

    var body: some View {
        let ways = Way.all(shown.record)
        StripeStrip(plan: shown.start.plan.array, ways: ways, burned: burned(shown)).frame(height: 92)
        let plain = ways.filter(\.isPlain), curves = smoothed(shown.record)
        let stripes = shown.record.stripes.exists ? shown.record.stripes.array : shown.counted
        Plot(names: plain.map { .init(text: $0.name, colour: $0.colour) }, note: "error score of each stripe. 100 is about the limit",
             marks: plain.map { .line(curves[$0.name] ?? [:], $0.colour) } + plain.map { .dots(dots(stripes, $0), $0.colour) },
             floor: 101, limit: 100, ticks: Plot.sizes(sectors: shown.end)) { column in
            var lines: [String] = []
            for way in plain {
                if let score = curves[way.name]?[column] { lines.append("\(way.name): \(Int(score.rounded()))") }
            }
            return lines.isEmpty ? [] : lines + [Plot.place(column, sectors: shown.end)]
        }
        if shown.record.learned.best.recipe.exists {
            RecipeStrip(parts: shown.record.learned.best.recipe.array, ways: plain, sectors: shown.end).frame(height: 82)
        }
        if shown.record.trials.exists { TrialsPlot(burns: shown.record.trials.burns.array, names: model.switchTitles) }
    }

    /// The stripes that were burned in one way.
    private func dots(_ stripes: [JSON], _ way: Way) -> [(share: Double, value: Double)] {
        var points: [(share: Double, value: Double)] = []
        for stripe in stripes where stripe.way.int == way.id {
            if let at = stripe.at.double, let score = stripe.score.double { points.append((share: at, value: score)) }
        }
        return points
    }

    /// How many stripes are on the disc. A saved result has them all.
    private func burned(_ shown: Results) -> Double {
        if shown.record.stripes.exists || shown.stage == "count" { return .infinity }
        guard let n = shown.stripe.n.double else { return 0 }
        return n + 0.5
    }

    /// The smooth lines, by the name of the way. They come as evenly spaced points, and get a value for every column.
    private func smoothed(_ record: JSON) -> [String: [Int: Double]] {
        var all: [String: [Int: Double]] = [:]
        for way in record.learned.ways.array {
            let points = way.curve.array.compactMap(\.double)
            guard let name = way.name.string, points.count > 1 else { continue }
            var line: [Int: Double] = [:]
            for column in 0..<Plot.columns {
                let place = (Double(column) + 0.5) / Double(Plot.columns) * Double(points.count - 1)
                let left = min(Int(place), points.count - 2), share = place - Double(left)
                line[column] = points[left] * (1 - share) + points[left + 1] * share
            }
            all[name] = line
        }
        return all
    }
}

/// What it does, before there is anything to show.
private struct Introduction: View {
    var body: some View {
        VStack(spacing: 14) {
            Image(systemName: "hammer").font(.system(size: 44, weight: .light)).foregroundColor(Ink.accent)
            Text("Which speed suits these discs?").font(.system(size: 22, weight: .semibold))
            Text("Every drive burns every kind of disc a little differently. This fills one disc with stripes, each at another "
                 + "speed, and counts the errors in all of them. If one speed suits the middle of the disc and another one the "
                 + "edge, it makes a recipe of both. After that, Burn knows what is best for discs like it.")
                .foregroundStyle(.secondary).multilineTextAlignment(.center).frame(maxWidth: 460)
            Text("Use the kind of disc that you want to know about: a DVD+R, DVD-R, DVD+RW or DVD-RW.")
                .foregroundStyle(.secondary).multilineTextAlignment(.center).frame(maxWidth: 460)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}

/// The disc in the drive, and what to compare on it.
private struct TestOptions: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        let plan = model.plan, test = plan.disc?.test_burn ?? JSON(nil)
        Rows(title: "Disc") {
            if model.disc == nil {
                Text("Put in a disc that you can spare.").foregroundStyle(.secondary)
            } else if plan.disc == nil {
                Text(plan.silence?.sentence ?? "Asking the drive about the disc").foregroundStyle(.secondary)
            } else if let problem = test.problem.string {
                Text(problem.sentence).foregroundColor(Ink.bad).fixedSize(horizontal: false, vertical: true)
            } else {
                Text(plan.target.replaces.bool ? "\(plan.kind) with something on it" : "Blank \(plan.kind)")
                if let code = plan.disc?.info.disc.manufacturer_code.string {
                    Text("Maker’s code \(code)").foregroundStyle(.secondary).textSelection(.enabled)
                } else {
                    Text("It has no maker’s code, so Burn cannot tell later which discs are like it.").foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                if let known = plan.disc?.known, known.from.string == "own", let title = known.verdict.title.string {
                    Text("From earlier test burns: \(title).").foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        }
        if let theirs = plan.disc?.ways[0], let name = theirs.name.string {
            Rows(title: "What others have found") {
                Text("\(name) is best, with an error score of about \(theirs.score.int ?? 0). \(theirs.backing.string ?? "").")
                    .foregroundStyle(.secondary)
                Text("This test shows whether that is right for your drive too. Everyone gets to know what comes of it.")
                    .foregroundStyle(.secondary)
            }
            .fixedSize(horizontal: false, vertical: true)
        }
        let offered = TestPlan.offered(plan.disc)
        if !offered.isEmpty {
            Rows(title: "Compare") {
                HStack(spacing: 14) {
                    ForEach(offered, id: \.x) { speed in Toggle("\(speed.x.short)x", isOn: compares(speed.x)) }
                }
                if model.hasSwitches {
                    Toggle("With HyperTuning and the like", isOn: $model.testPlan.triesSwitches)
                        .help("Also burns it with each of the drive’s burn switches on, to see which of them help. A DVD-RW or DVD+RW is "
                              + "burned again and again for that, which takes longer but says more. Your drive has a list of them.")
                }
            }
            Text(model.canTest ? "Takes about \(max(model.minutesToTest, 5)) minutes"
                 + (test.erases.bool ? ", and about as long to erase it first." : ".") : "Choose at least two speeds.")
                .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
        }
    }

    private func compares(_ x: Double) -> Binding<Bool> {
        Binding(get: { !model.testPlan.skipped.contains(x) },
                set: { if $0 { model.testPlan.skipped.remove(x) } else { model.testPlan.skipped.insert(x) } })
    }
}

/// The disc from start to end, with a block for each stripe in the colour of its speed.
private struct StripeStrip: View {
    let plan: [JSON]
    let ways: [Way]
    let burned: Double          // how many of them are on the disc

    var body: some View {
        Drawing { pen, size in
            pen.write("Stripes", x: 14, y: 17.5, .left, Ink.label, size: 12, weight: .semibold)
            pen.write("one speed after the other, from the start of the disc to the end", x: Double(size.width) - 14, y: 17.5,
                      .right, size: 12)
            let left = 48.0, width = Double(size.width) - left - 16, top = 34.0, height = Double(size.height) - top - 14
            for (n, stripe) in plan.enumerated() {
                guard let from = stripe[0].double, let to = stripe[1].double, let way = stripe[2].int, ways.indices.contains(way)
                else { continue }
                let block = Path(CGRect(x: left + from * width, y: top, width: max((to - from) * width - 1, 1), height: height))
                pen.fill(block, Double(n) < burned.rounded(.down) ? ways[way].colour
                         : Double(n) < burned ? ways[way].colour.opacity(0.6) : ways[way].colour.opacity(0.16))
            }
        }
        .background(Ink.screen)
        .clipShape(RoundedRectangle(cornerRadius: 8))
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Stripes on the disc")
    }
}

/// The disc from start to end, with the speed that each part of it is best burned at.
private struct RecipeStrip: View {
    let parts: [JSON]           // [share of the disc that it starts at, x]
    let ways: [Way]
    let sectors: Int

    var body: some View {
        Drawing { pen, size in
            pen.write("Recipe", x: 14, y: 17.5, .left, Ink.label, size: 12, weight: .semibold)
            pen.write("how Burn goes about the next disc of this kind", x: Double(size.width) - 14, y: 17.5, .right, size: 12)
            let left = 48.0, width = Double(size.width) - left - 16, top = 34.0, height = Double(size.height) - top - 14
            for (n, part) in parts.enumerated() {
                let isLast = n + 1 == parts.count, name = "\((part[1].double ?? 0).short)x"
                let from = part[0].double ?? 0, to = isLast ? 1 : parts[n + 1][0].double ?? 1
                let block = CGRect(x: left + from * width, y: top, width: max((to - from) * width - 2, 1), height: height)
                pen.fill(Path(roundedRect: block, cornerRadius: 3), ways.first { $0.name == name }?.colour ?? Ink.first)
                let text = isLast || block.width < 130 ? name : "\(name) up to \(Plot.size(to * Double(sectors)))"
                pen.write(text, x: Double(block.minX) + 10, y: Double(block.midY), .left, Ink.screen, size: 12, weight: .semibold)
            }
        }
        .background(Ink.screen)
        .clipShape(RoundedRectangle(cornerRadius: 8))
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Recipe")
        .accessibilityValue(parts.map { "\(($0[1].double ?? 0).short)x" }.joined(separator: ", then "))
    }
}

// MARK: - Best settings

/// What test burns have shown so far, for each kind of disc.
struct LearnedView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        Group {
            if model.learned.isEmpty {
                VStack(spacing: 14) {
                    Image(systemName: "checkmark.seal").font(.system(size: 44, weight: .light)).foregroundColor(Ink.accent)
                    Text("Nothing learned yet").font(.system(size: 22, weight: .semibold))
                    Text("After a test burn, the best way to burn that kind of disc is kept here, and Burn uses it. "
                         + (model.isSignedOut ? "" : "Until then, it goes by what others have shared."))
                        .foregroundStyle(.secondary).multilineTextAlignment(.center).frame(maxWidth: 420)
                    Button("Go to Test burn") { model.tab = .tune }
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else {
                ScrollView {
                    VStack(alignment: .leading, spacing: 18) {
                        Text("Burn uses these when Speed is set to the best known one. They come from the saved test burns, so "
                             + "moving one of those to the Trash makes Burnish forget it.")
                            .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                        ForEach(Array(model.learned.enumerated()), id: \.offset) { _, kind in
                            Divider()
                            row(kind)
                        }
                    }
                    .frame(maxWidth: 760, alignment: .leading)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(24)
                }
            }
        }
        .onAppear { model.reloadLearned() }
    }

    private func row(_ kind: JSON) -> some View {
        let tests = kind.tests.int ?? 1, burns = kind["burns"].int ?? 0, day = String((kind.date.string ?? "").prefix(10))
        var origin = [kind.drive.string ?? ""]
        if tests > 0 { origin.append(tests == 1 ? "1 test burn" : "\(tests) test burns") }
        if burns > 0 { origin.append(burns == 1 ? "1 burn" : "\(burns) burns") }
        origin.append("last on \(day)")
        return HStack(alignment: .top, spacing: 24) {
            Text(speeds(kind.best)).font(.system(size: 26, weight: .semibold)).monospacedDigit()
                .fixedSize(horizontal: false, vertical: true)
                .frame(width: 150, alignment: .leading)
            VStack(alignment: .leading, spacing: 4) {
                Text([kind.disc.string, kind.manufacturer_code.string].compactMap { $0 }.joined(separator: ", ")).font(.headline)
                Text("\(kind.verdict.title.string ?? ""). \(kind.verdict.reason.string ?? "")")
                    .fixedSize(horizontal: false, vertical: true)
                Text(origin.joined(separator: ", ")).foregroundStyle(.secondary)
            }
        }
        .textSelection(.enabled)
    }

    /// "6x", or "6x, then 4x" for a recipe.
    private func speeds(_ best: JSON) -> String {
        let all = best.recipe.exists ? best.recipe.array.map { $0[1] } : [best.x]
        return all.compactMap { $0.double.map { "\($0.short)x" } }.joined(separator: ", then ")
    }
}
