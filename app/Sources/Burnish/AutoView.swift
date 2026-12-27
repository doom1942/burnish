// Copyright 2026 Lance D'Souza
// Licensed under the Apache License, Version 2.0. See LICENSE.
// SPDX-License-Identifier: Apache-2.0

import SwiftUI

/// Auto in the advanced view. It says the same as the simple view, with every graph next to it.
struct AutoView: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.colorScheme) private var scheme
    @State private var isTarget = false

    var body: some View {
        let page = model.page
        HStack(alignment: .top, spacing: 18) {
            VStack(alignment: .leading, spacing: 10) { picture(page) }
                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            ScrollView { AutoWords(page: page).frame(maxWidth: .infinity, alignment: .leading) }
                .scrollIndicators(.never)
                .frame(width: 290)
        }
        .padding(EdgeInsets(top: 14, leading: 14, bottom: 14, trailing: 18))
        .dropDestination(for: URL.self) { urls, _ in model.putOnDisc(urls) } isTargeted: { isTarget = $0 }
    }

    /// What the last job has shown so far, if that is something to draw a graph of.
    private var shown: Results? {
        if model.old != nil { return nil }
        let shown: Results?
        switch model.job {
        case .burn: shown = model.results[.burn]
        case .setUp: shown = model.results[.tune].flatMap { $0.start.plan.exists ? $0 : nil }
        case .count: shown = model.results[.quality].flatMap { $0.unsupported == nil ? $0 : nil }
        case .compare: shown = model.results[.compare]
        case .copy, .copyOver: shown = model.results[.copy]
        default: shown = nil
        }
        return shown.flatMap { $0.record.exists ? $0 : nil }
    }

    /// The graphs of what it is doing or has done, or the disc as long as there are none.
    @ViewBuilder private func picture(_ page: Page) -> some View {
        if let shown {
            Caption(record: shown.record)
            switch model.job {
            case .burn: BurnGraphs(shown: shown, page: page)
            case .setUp: TestBurnGraphs(shown: shown)
            case .count: QualityGraphs(shown: shown)
            default: ReadingGraphs(shown: shown)
            }
        } else {
            if !tries.isEmpty { TriesPlot(tries: tries, names: model.switchNames) }
            if model.job == .setUp, let burns = model.results[.tune]?.burned, !burns.isEmpty {
                TrialsPlot(burns: burns, names: model.switchTitles)
            }
            disc(page)
        }
    }

    /// What the drive did with each of its hidden switches on, for a job that has nothing else to show yet.
    private var tries: [JSON] {
        switch model.job {
        case .burn: return model.results[.burn]?.tries ?? []
        case .switches: return model.results[.drive]?.tries ?? []
        default: return []
        }
    }

    private func disc(_ page: Page) -> some View {
        let look = Look(page.face.medium, isDark: scheme == .dark)
        return ZStack {
            RoundedRectangle(cornerRadius: 8).fill(look.ground)
            ZStack {
                DiscPicture(face: page.face, look: look).equatable()
                if page.face.medium != .none {
                    DiscReading(lines: page.lines, mark: page.mark, sectors: page.sectors, look: look).equatable()
                }
            }
            .aspectRatio(1, contentMode: .fit)
            .padding(26)
            if isTarget { RoundedRectangle(cornerRadius: 8).strokeBorder(Ink.accent, lineWidth: 3) }
        }
    }
}

/// A burn from start to end: how fast it went, how many errors there are, and whether the Mac kept up.
private struct BurnGraphs: View {
    @EnvironmentObject private var model: AppModel
    let shown: Results
    let page: Page

    private typealias Points = [(share: Double, value: Double)]

    var body: some View {
        speed(shown, name: "Write speed", asked: asked, note: wish, now: place(.burn, shown))
        errors
        if model.running == .compare, let comparing = model.results[.compare] {
            speed(comparing, name: "Read speed", now: place(.compare, comparing)).frame(maxHeight: 160)
        } else {
            buffer.frame(maxHeight: 160)
        }
    }

    /// How far it is, if it is doing this.
    private func place(_ test: Tab, _ shown: Results) -> Double? {
        guard model.running == test, let sector = shown.now.sector.double else { return nil }
        return sector / Double(max(shown.end, 1))
    }

    // MARK: how fast

    private func speed(_ shown: Results, name: String, asked: [Int: Double] = [:], note: String = "", now: Double?) -> some View {
        let oneX = shown.oneX
        var names = [Plot.Name(text: name, colour: Ink.speed)]
        if !asked.isEmpty { names.append(Plot.Name(text: "Asked for", colour: Ink.tick)) }
        return Plot(names: names, note: note, marks: [.line(asked, Ink.tick), .line(shown.rate.mapValues { $0 / oneX }, Ink.speed)],
                    floor: 7.9, unit: "x", now: now, ticks: Plot.sizes(sectors: shown.end)) { column in
            guard let rate = shown.rate[column] else { return [] }
            return ["\((rate / oneX).short)x, \(rate.short) MB/s", Plot.place(column, sectors: shown.end)]
        }
    }

    /// Where on the disc each speed starts, as far as that is known.
    private var parts: [(from: Double, x: Double)] {
        let speed = shown.record.speed                          // only there once it is over
        var parts: [(from: Double, x: Double)] = []
        for part in (speed.exists ? speed.parts : shown.start.parts).array {
            if let from = part[0].double, let x = part[1].double { parts.append((from: from, x: x)) }
        }
        if parts.isEmpty, let x = speed.requested_x.double { parts = [(from: 0, x: x)] }
        for stretch in speed.exists ? [] : shown.stretches {    // it chooses on the way
            if let until = stretch.until.double, let x = stretch.next_x.double, x != parts.last?.x {
                parts.append((from: until, x: x))
            }
        }
        return parts
    }

    private var asked: [Int: Double] {
        let parts = self.parts, last = shown.record.speed.exists ? Plot.columns : (shown.rate.keys.max() ?? -1) + 1
        var speeds: [Int: Double] = [:]
        for column in 0..<last {
            let sector = Double(column) / Double(Plot.columns) * Double(shown.end)
            speeds[column] = parts.last { $0.from <= sector }?.x
        }
        return speeds
    }

    /// "6x, then 4x from 3.2 GB"
    private var wish: String {
        let parts = self.parts
        guard let first = parts.first else { return "" }
        if parts.count == 1 { return "\(first.x.short)x" }
        if parts.count == 2 { return "\(first.x.short)x, then \(parts[1].x.short)x from \(Plot.size(parts[1].from))" }
        let speeds = Set(parts.map(\.x)).sorted(by: >).map { "\($0.short)x" }
        return "\(speeds.listed), in \(parts.count) parts"
    }

    private var buffer: some View {
        let lowest = shown.record.burn.lowest_buffer_pct.int
        return Plot(names: [Plot.Name(text: "Drive buffer", colour: Ink.first)],
                    note: lowest.map { "never below \($0)%" } ?? "data waiting in the drive",
                    marks: [.line(shown.buffer, Ink.first)], ceiling: 100, unit: "%", ticks: Plot.sizes(sectors: shown.end)) { column in
            guard let level = shown.buffer[column] else { return [] }
            return ["\(level.short)% full", Plot.place(column, sectors: shown.end)]
        }
    }

    // MARK: how many errors

    /// This disc and the last one.
    private var errors: some View {
        let scan = model.results[.quality], isCounted = scan?.record.exists ?? false
        let found = isCounted ? counted : onTheWay, last = lastDisc
        var names = [Plot.Name(text: "Error score", colour: Ink.second)]
        if !last.isEmpty { names.append(Plot.Name(text: "Your last disc", colour: Ink.tick)) }
        let line = Plot.line(through: found), old = Plot.line(through: last)
        var marks: [Plot.Marks] = [.line(old, Ink.tick), .line(line, Ink.second)]
        if !isCounted { marks.append(.dots(found, Ink.second)) }
        return Plot(names: names, note: note(isCounted, onTheWay.isEmpty), marks: marks, floor: 101, limit: 100,
                    limitName: "about the limit", now: scan.flatMap { place(.quality, $0) },
                    ticks: Plot.sizes(sectors: shown.end)) { column in
            var lines: [String] = []
            if let score = line[column] { lines.append("error score \(Int(score.rounded()))") }
            if let score = old[column] { lines.append("your last disc \(Int(score.rounded()))") }
            return lines.isEmpty ? [] : lines + [Plot.place(column, sectors: shown.end)]
        }
    }

    private func note(_ isCounted: Bool, _ isEmpty: Bool) -> String {
        if let score = shown.record.score.double { return "\(Int(score.rounded())) for the whole disc" }
        if isCounted { return "counting them now" }
        return !isEmpty ? "counted on the way" : model.running == nil ? "" : "counted once it is burned"
    }

    /// Places on the page are shares of the disc, and here they are shares of what is burned.
    private var scale: Double { Double(max(page.sectors, 1)) / Double(max(shown.end, 1)) }

    private var counted: Points {
        let points = page.lines.first { $0.isMain }?.points ?? []
        return points.map { (share: $0.place * scale, value: $0.score) }
    }

    private var onTheWay: Points {
        var points: Points = []
        for stretch in shown.stretches {
            guard let start = stretch.start.double, let until = stretch.until.double, let score = stretch.score.double else { continue }
            points.append((share: (start + until) / 2 / Double(max(shown.end, 1)), value: score))
        }
        return points
    }

    private var lastDisc: Points {
        var points: Points = []
        for pair in shown.plan.last.array {
            guard let place = pair[0].double, let score = pair[1].double, place * scale <= 1 else { continue }
            points.append((share: place * scale, value: score))
        }
        return points
    }
}

/// What the simple view says too, laid out like the other screens.
private struct AutoWords: View {
    @EnvironmentObject private var model: AppModel
    let page: Page

    private struct Score: Identifiable {
        let id: Int
        let name: String
        let score: Double
    }

    var body: some View {
        let isBusy = !page.steps.isEmpty, scores = self.scores
        VStack(alignment: .leading, spacing: 18) {
            VStack(alignment: .leading, spacing: 5) {
                Text(title).font(.system(size: 28, weight: .semibold)).accessibilityAddTraits(.isHeader)
                if !page.about.isEmpty { small(page.about) }
                if !page.text.isEmpty { small(page.text).padding(.top, 3) }
                if !page.warning.isEmpty {
                    Label(page.warning, systemImage: "exclamationmark.triangle.fill").foregroundColor(Ink.bad).padding(.top, 3)
                }
            }
            if isBusy { Rows(title: "The plan") { ForEach(page.steps) { step($0) } } }
            if isBusy, !page.note.isEmpty, model.job == .burn { Rows(title: "Why this way") { small(page.note) } }
            if !page.items.isEmpty { Rows(title: "On the disc") { items } }
            if !page.lesson.text.isEmpty { Rows(title: page.lesson.title) { small(page.lesson.text) } }
            if !scores.isEmpty {
                Rows(title: "Discs like this one") { ForEach(scores) { Row($0.name, "\(Int($0.score.rounded()))") } }
            }
            buttons
            if !page.note.isEmpty, !isBusy || model.job == .setUp { small(page.note) }
        }
        .fixedSize(horizontal: false, vertical: true)
    }

    /// With how far it is, such as "Burning, 62%".
    private var title: String {
        guard let now = page.steps.first(where: { $0.state == .now }), now.note.hasSuffix("%") else { return page.title }
        return "\(page.title), \(now.note)"
    }

    private func small(_ text: String) -> some View {
        Text(text).foregroundStyle(.secondary).textSelection(.enabled)
    }

    /// Each with how long it takes, or what came of it.
    private func step(_ step: Page.Step) -> some View {
        let symbols: [Page.Step.State: String] = [.done: "checkmark.circle.fill", .now: "smallcircle.filled.circle.fill"]
        let minutes = "\(max(1, Int(step.minutes.rounded()))) min"
        return HStack(spacing: 8) {
            Image(systemName: symbols[step.state] ?? "circle")
                .foregroundColor(step.state == .next ? Color.secondary : Ink.accent)
            Text(step.name).fontWeight(step.state == .now ? .semibold : .regular)
            Spacer(minLength: 6)
            Text(step.note.isEmpty || step.state == .now ? minutes : step.note).foregroundStyle(.secondary).monospacedDigit()
        }
        .accessibilityElement(children: .combine)
        .accessibilityValue(step.state == .done ? "done" : step.state == .now ? "now" : "")
    }

    @ViewBuilder private var items: some View {
        ForEach(page.items.prefix(8)) { Row($0.name, $0.size).lineLimit(1).truncationMode(.middle) }
        if page.items.count > 8 { small("and \((page.items.count - 8).formatted()) more") }
    }

    /// Those before it, and this one as far as its errors have been counted.
    private var scores: [Score] {
        guard model.old == nil else { return [] }
        var all: [Score] = []
        if model.job == .burn, let shown = model.results[.burn], shown.plan.exists {
            let before = shown.plan.before.array.compactMap(\.double), first = (shown.plan.number.int ?? 1) - before.count
            for (n, score) in before.enumerated() { all.append(Score(id: n, name: "Disc \(first + n)", score: score)) }
            if let score = shown.record.score.double {
                all.append(Score(id: all.count, name: "This one", score: score))
            } else {
                let found = shown.stretches.compactMap { $0.score.double }, sum = found.reduce(0, +)
                if !found.isEmpty { all.append(Score(id: all.count, name: "This one so far", score: sum / Double(found.count))) }
            }
        } else if model.job == nil, model.running == nil {
            for disc in model.plan.disc?.auto.discs.array ?? [] {
                if let score = disc.score.double { all.append(Score(id: all.count, name: disc.name.string ?? "", score: score)) }
            }
        }
        return Array(all.suffix(7))
    }

    private var buttons: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 8) {
                if let main = page.main {
                    Button(action: main.run) { Text(main.name).frame(minWidth: 52) }.modifier(Prominent()).disabled(!main.isOn)
                }
                ForEach(page.others.filter { !$0.name.hasPrefix("Stop") }) { deed in      // that one is at the top
                    Button(deed.name, action: deed.run).disabled(!deed.isOn)
                }
            }
            ForEach(page.rows) { deed in Button(deed.name, action: deed.run).buttonStyle(.link).disabled(!deed.isOn) }
            if model.running == nil, model.job == nil, model.hasContents {
                Button("Choose speed and settings yourself…") { model.tab = .burn }.buttonStyle(.link)
            }
        }
    }
}
