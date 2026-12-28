// Copyright 2026 Lance D'Souza
// Licensed under the Apache License, Version 2.0. See LICENSE.
// SPDX-License-Identifier: Apache-2.0

import AppKit
import SwiftUI

/// The advanced view: a screen for everything, with what happens below it.
struct Workbench: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        HStack(spacing: 0) {
            Sidebar().frame(width: 206)
            Divider().ignoresSafeArea()
            VStack(spacing: 0) {
                screen.frame(maxWidth: .infinity, maxHeight: .infinity)
                if ![.auto, .drive].contains(model.tab) {
                    Divider()
                    LogView().frame(height: 96)
                }
            }
        }
    }

    @ViewBuilder private var screen: some View {
        switch model.tab {
        case .auto: AutoView()
        case .burn: BurnView()
        case .copy: CopyView()
        case .compare: CompareView()
        case .quality: QualityView()
        case .benchmark: BenchmarkView()
        case .surface: SurfaceView()
        case .sectors: SectorsView()
        case .info: InfoView()
        case .drive: DriveView()
        case .check: CheckView()
        case .tune: TestBurnView()
        case .warmth: WarmthView()
        case .learned: LearnedView()
        case .strategies: StrategiesView()
        case .database: DatabaseView()
        case .saved: SavedView()
        }
    }
}

/// The parts of the app, with how far a running test is next to its name, and the drive.
private struct Sidebar: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        VStack(spacing: 0) {
            List(selection: Binding<Entry?>(get: { Entry(model.tab) }, set: { if let entry = $0 { open(entry) } })) {
                row(.auto)
                row(.drive)
                ForEach(Entry.parts, id: \.name) { part in
                    Section(part.name) { ForEach(part.entries) { row($0) } }
                }
            }
            .listStyle(.sidebar)
            .scrollContentBackground(.hidden)
            Divider()
            DriveBox()
        }
        .background(Frosted().ignoresSafeArea())
    }

    /// Goes to the screen that is busy, or to the one that was open there last.
    private func open(_ entry: Entry) {
        guard entry != Entry(model.tab) else { return }
        model.tab = entry.tabs.first { $0 == model.running } ?? model.lastTabs[entry] ?? entry.tabs[0]
    }

    @ViewBuilder private func row(_ entry: Entry) -> some View {
        let label = Label(entry.rawValue, systemImage: entry.symbol)
        if let running = model.running, entry == (model.startedIn == .auto ? .auto : Entry(running)),
           let share = model.results[running]?.share {
            label.badge(Text(share, format: .percent.precision(.fractionLength(0))).monospacedDigit()).tag(entry)
        } else {
            label.tag(entry)
        }
    }
}

/// The drive that everything is done with, and what is in it.
private struct DriveBox: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        HStack(spacing: 6) {
            VStack(alignment: .leading, spacing: 2) {
                if model.drives.count > 1 {
                    Picker("Drive", selection: $model.driveID) { ForEach(model.drives) { Text($0.name).tag($0.id) } }
                        .labelsHidden()
                        .disabled(model.running != nil)
                } else {
                    Text(model.drive?.name ?? "No drive connected").font(.system(size: 12, weight: .medium)).lineLimit(1)
                        .minimumScaleFactor(0.85)
                }
                if let drive = model.drive {
                    Text(drive.disc.map { Medium.name($0) } ?? "No disc").font(.system(size: 11)).foregroundStyle(.secondary)
                }
            }
            Spacer(minLength: 0)
            Button { model.eject() } label: { Image(systemName: "eject.fill") }
                .buttonStyle(.borderless)
                .disabled(model.running != nil || model.drives.isEmpty || model.ejecting)
                .help("Open the drive")
                .accessibilityLabel("Eject")
        }
        .padding(EdgeInsets(top: 9, leading: 14, bottom: 10, trailing: 12))
    }
}

/// What sidebars are made of.
private struct Frosted: NSViewRepresentable {
    func makeNSView(context: Context) -> NSVisualEffectView {
        let view = NSVisualEffectView()
        view.material = .sidebar
        view.blendingMode = .behindWindow
        return view
    }

    func updateNSView(_ view: NSVisualEffectView, context: Context) {}
}

// MARK: - The toolbar

/// The screens of the open part of the advanced view, if there is more than one.
struct Choices: View {
    @ObservedObject private var model = AppModel.shared

    var body: some View {
        let tabs = Entry(model.tab).tabs.filter { $0 != .strategies || model.makesStrategies }
        if model.isAdvanced, tabs.count > 1 {
            Picker("Screen", selection: $model.tab) { ForEach(tabs) { Text($0.shortName).tag($0) } }
                .pickerStyle(.segmented)
                .labelsHidden()
                .fixedSize()
        } else {
            Spacer()                    // so that the buttons are at the far end
        }
    }
}

/// What can be done at the moment: all the discs in the simple view, and Start or Stop in the advanced one. For screens
/// that have their own buttons there is only Stop.
struct MainButton: View {
    @ObservedObject private var model = AppModel.shared

    var body: some View {
        if !model.isAdvanced {
            let isOpen = model.showsAll && model.old == nil
            Button { model.turnToAllDiscs(!isOpen) } label: {
                Label(isOpen ? "Back to the disc" : "All discs", systemImage: isOpen ? "chevron.left" : "clock")
                    .labelStyle(.titleAndIcon)
            }
            .help(isOpen ? "Show the disc in the drive" : "Every disc that you have burned, and how good it is")
        } else if model.running != nil || Tab.withoutStart.contains(model.tab) {
            Button { model.stop() } label: { Text(model.stopping ? "Stopping" : "Stop").frame(minWidth: 52) }
                .disabled(!model.canStop)
                .help(model.isWriting ? "Stop. The disc cannot be read after that"
                        : model.running == .copy ? "Stop, and leave no image behind" : "Stop, and keep what has been read so far")
        } else {
            Button { model.start() } label: { Text(name).frame(minWidth: 52) }
                .modifier(Prominent())
                .keyboardShortcut(.return)
                .disabled(!model.canStart)
                .help(hint)
        }
    }

    private var name: String {
        switch model.tab {
        case .burn: return model.plan.simulates ? "Test" : "Burn"
        case .copy: return "Copy"
        case .compare: return "Compare"
        case .quality: return "Scan"
        default: return "Start"
        }
    }

    private var hint: String {
        if model.drives.isEmpty { return "Connect a drive first" }
        if model.canStart {
            switch model.tab {
            case .burn: return model.plan.simulates ? "Go through the burn without writing" : "You are asked once more before it starts"
            case .copy: return "Choose where the image goes, and start"
            case .tune, .warmth: return "You are asked once more before the disc is used"
            case .strategies: return "Ask the drive for its strategies"
            default: return "Start"
            }
        }
        switch model.tab {
        case .burn: return "Choose what to burn, and put in a disc for it"
        case .compare: return "Choose an image to compare with first"
        case .tune: return "Put in a disc that you can spare"
        case .warmth: return "Put in a DVD-RW or a DVD+RW"
        default: return ""
        }
    }
}

/// Between the simple view and the advanced one.
struct ViewSwitch: View {
    @ObservedObject private var model = AppModel.shared

    var body: some View {
        Picker("View", selection: Binding(get: { model.isAdvanced }, set: { model.turn(toAdvanced: $0) })) {
            Text("Simple").tag(false)
            Text("Advanced").tag(true)
        }
        .pickerStyle(.segmented)
        .labelsHidden()
        .fixedSize()
        .help("The simple view is the disc. The advanced one has live graphs and every tool")
    }
}

/// The one button that matters. Toolbars before macOS 26 ignore the system's own
/// prominent style, so there it is drawn here.
struct Prominent: ViewModifier {
    private struct Filled: ButtonStyle {
        @Environment(\.isEnabled) private var enabled

        func makeBody(configuration: Configuration) -> some View {
            configuration.label
                .fontWeight(.medium)
                .foregroundColor(.white)
                .padding(.horizontal, 10)
                .padding(.vertical, 4)
                .background(Ink.accent.opacity(!enabled ? 0.35 : configuration.isPressed ? 0.8 : 1),
                            in: RoundedRectangle(cornerRadius: 6))
        }
    }

    func body(content: Content) -> some View {
        if #available(macOS 26, *) {
            content.buttonStyle(.borderedProminent)
        } else {
            content.buttonStyle(Filled())
        }
    }
}

/// Graphs on the left, numbers on the right.
struct Bench<Graphs: View, Side: View>: View {
    let about: JSON
    var sideWidth: CGFloat = 250
    @ViewBuilder let graphs: Graphs
    @ViewBuilder let side: Side

    var body: some View {
        HStack(alignment: .top, spacing: 18) {
            VStack(alignment: .leading, spacing: 10) {
                if about.exists { Caption(record: about) }
                graphs
            }
            ScrollView {
                VStack(alignment: .leading, spacing: 16) { side }
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
            .scrollIndicators(.never)
            .frame(width: sideWidth)
        }
        .padding(EdgeInsets(top: 14, leading: 14, bottom: 12, trailing: 18))
    }
}

/// Which disc and drive a result is about. A saved one may be from another drive.
struct Caption: View {
    let record: JSON

    var body: some View {
        let disc = record.disc
        // What was burned, or how big a blank disc is. Otherwise what the drive says is there
        let size = (["burn", "blank", "tune", "warmth"].contains(record.test.string) ? record.end : disc.blocks).double.map(Plot.size)
        HStack(spacing: 20) {
            Text([disc.type.string, disc.manufacturer_code.string, size].compactMap { $0 }.joined(separator: ", "))
                .foregroundColor(.primary)
            Text(record.drive.string ?? "")
            Text(record.date.string?.replacingOccurrences(of: "T", with: " ").dropLast(3) ?? "")
        }
        .font(.system(size: 12).monospacedDigit())
        .foregroundColor(.secondary)
        .lineLimit(1)
        .textSelection(.enabled)
    }
}

/// A label and a number. The number is blank until it is known.
struct Row: View {
    let name: String
    let value: String?

    init(_ name: String, _ value: String?) {
        self.name = name
        self.value = value
    }

    var body: some View {
        HStack(alignment: .firstTextBaseline) {
            Text(name).foregroundStyle(.secondary)
            Spacer(minLength: 8)
            Text(value ?? "").monospacedDigit().textSelection(.enabled)
        }
    }
}

struct Rows<Content: View>: View {
    let title: String
    @ViewBuilder let content: Content

    var body: some View {
        VStack(alignment: .leading, spacing: 5) {
            Text(title).font(.headline)
            content
        }
    }
}

/// The top of the numbers: how far a test is, then what it found.
struct Headline: View {
    @EnvironmentObject private var model: AppModel
    let tab: Tab
    let title: String?
    let detail: String?
    let hint: String
    var doing: String?                  // what it is busy with, for tests that say it in their own way

    var body: some View {
        let shown = model.results[tab] ?? Results()
        VStack(alignment: .leading, spacing: 5) {
            if model.running == tab, shown.insert != nil {
                Text("Waiting").font(.system(size: 30, weight: .semibold))
                Text(model.stopping ? "Stopping" : "It goes on by itself once the disc is in.").foregroundStyle(.secondary)
            } else if model.running == tab {
                Text(shown.share, format: .percent.precision(.fractionLength(0)))
                    .font(.system(size: 30, weight: .semibold).monospacedDigit())
                ProgressView(value: min(max(shown.share, 0), 1))
                Text(progress(shown)).foregroundStyle(.secondary).monospacedDigit()
            } else if let problem = shown.problem {
                Text("Could not finish").font(.system(size: 22, weight: .semibold))
                Text(problem.sentence).foregroundStyle(.secondary).textSelection(.enabled)
            } else if let title {
                Text(title).font(.system(size: 30, weight: .semibold))
                Text(detail ?? "").foregroundStyle(.secondary).textSelection(.enabled)
                if tab != .burn, let stopped = shown.record.stopped.string {
                    Text("Partial test: \(stopped).").foregroundStyle(.secondary)
                }
            } else {
                Text(hint).foregroundStyle(.secondary)
            }
        }
        .fixedSize(horizontal: false, vertical: true)
    }

    private func progress(_ shown: Results) -> String {
        if model.stopping { return "Stopping and saving" }
        if let doing { return doing }
        let stages = ["seek": "Seeking", "jitter": "Measuring jitter", "files": "Finding the files on the bad spots",
                      "erase": "Erasing", "prepare": "Getting the laser ready", "close": "Closing the disc",
                      "count": "Counting the errors so far", "warm": "Warming the drive up",
                      "switches": "Finding out what the hidden switches do"]
        let left = shown.now.remaining_s.double.map { $0 >= 90 ? "\(Int(($0 / 60).rounded())) min left" : "\(Int($0)) s left" }
        guard let sector = shown.now.sector.double, stages[shown.stage] == nil else {
            let doing = stages[shown.stage] ?? "Getting ready"
            return shown.stage == "warm" ? [doing, left].compactMap { $0 }.joined(separator: ", ") : doing
        }
        var parts = ["\((sector * 2048 / 1e9).formatted(.number.precision(.fractionLength(2)))) GB"]
        if let speed = shown.now.speed_x.double { parts.append("\(speed.formatted(.number.precision(.fractionLength(1))))x") }
        return (parts + [left].compactMap { $0 }).joined(separator: ", ")
    }
}

/// A spot of colour next to a name, to find it again in a graph.
struct Dot: View {
    let colour: Color

    var body: some View {
        Circle().fill(colour).overlay(Circle().stroke(Color.secondary.opacity(0.5), lineWidth: 0.5)).frame(width: 9, height: 9)
    }
}

struct ReportButtons: View {
    let path: String?
    var record = JSON(nil)              // of the result, if it is one that others can use

    var body: some View {
        if let path {
            VStack(alignment: .leading, spacing: 8) {
                HStack {
                    Button("Save picture…") { AppModel.shared.savePicture() }
                    if record.isWorthSharing {
                        Button("Share…") { AppModel.shared.share(path) }
                            .help("Adds this to the database that everyone’s Burnish goes by. You see it before it is sent.")
                    }
                }
                HStack {
                    Button("Open report") { NSWorkspace.shared.open(URL(fileURLWithPath: path)) }
                    Button("Show files") { AppModel.shared.reveal([path]) }
                }
            }
        }
    }
}

// MARK: - Disc quality

struct QualityView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        let shown = model.results[.quality] ?? Results()
        Bench(about: shown.record, sideWidth: 270) {
            if let reason = shown.unsupported {
                Unsupported(reason: reason, isBlank: shown.isBlankCheck)
            } else if shown.isBlankCheck {
                blankGraphs(shown)
            } else {
                QualityGraphs(shown: shown)
            }
        } side: {
            if shown.isBlankCheck {
                Headline(tab: .quality, title: shown.record.blank.exists ? "Blank disc" : nil, detail: shown.record.summary.string,
                         hint: "This disc is blank.")
                blankNumbers(shown.record)
            } else {
                Headline(tab: .quality, title: shown.record.grade.grade.string, detail: verdict(shown),
                         hint: "Counts the errors the drive has to correct while it reads. Fewer is better.")
                if !shown.rings.isEmpty, shown.curve.isEmpty, !shown.record.curve.exists {      // from before 0.11.0
                    DiscMap(rings: shown.rings, classes: shown.start.classes.array.compactMap(\.string))
                } else {
                    ScannedDisc(shown: shown)
                }
                numbers(shown)
                if let how = shown.record.burned.how.string {
                    Rows(title: "How it was burned") {
                        Text(how.sentence)
                        Text(day(shown.record.burned.date)).foregroundStyle(.secondary)
                    }
                }
                NextTo(versus: shown.versus)
            }
            FilesOnBadSpots(found: shown.record.files)
            if shown.record.jitter.exists {
                Rows(title: "Jitter") {
                    Row("Average", percent(shown.record.jitter.jitter.average))
                    Row("Worst", percent(shown.record.jitter.jitter.max))
                    Row("Average beta", percent(shown.record.jitter.beta.average))
                }
            }
            options
            ReportButtons(path: shown.report)
        }
    }

    private func verdict(_ shown: Results) -> String {
        let grade = shown.record.grade
        let covers = grade.covers.string.map { " Covers \($0)." } ?? ""
        return (grade.reason.string ?? "") + covers
    }

    /// How well the laser stays on a blank disc. These have no limits.
    @ViewBuilder private func blankGraphs(_ shown: Results) -> some View {
        let sizes = Plot.sizes(sectors: shown.end)
        let readout: (Int) -> [String] = { column in
            guard let tracking = shown.tracking[column], let focus = shown.focus[column] else { return [] }
            return ["tracking \(tracking.short), focus \(focus.short)", Plot.place(column, sectors: shown.end)]
        }
        Plot(names: [.init(text: "Tracking errors", colour: Ink.first)], note: "how far the laser strays from its groove",
             marks: [.line(shown.tracking, Ink.first)], floor: 40, ticks: sizes, readout: readout)
        Plot(names: [.init(text: "Focus errors", colour: Ink.second)], note: "how far it is from being sharp",
             marks: [.line(shown.focus, Ink.second)], floor: 40, ticks: sizes, readout: readout)
    }

    @ViewBuilder private func blankNumbers(_ record: JSON) -> some View {
        ForEach(["tracking", "focus"], id: \.self) { name in
            Rows(title: name == "tracking" ? "Tracking errors" : "Focus errors") {
                Row("Average", record.blank[name].average.double?.short)
                Row("Worst", record.blank[name].max.double?.short)
            }
        }
        let speeds = record.write_speeds_x.array.compactMap(\.double)
        if !speeds.isEmpty {
            Rows(title: "Can be burned at") { Text(speeds.map { "\($0.short)x" }.joined(separator: ", ")).monospacedDigit() }
        }
        Text("Compare blanks with each other in the same drive. There is no agreed limit for these figures.")
            .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
    }

    private func percent(_ value: JSON) -> String? { value.double.map { "\($0.short)%" } }

    private func numbers(_ shown: Results) -> some View {
        let first = shown.record.stats["first"], second = shown.record.stats["second"]
        let names = [shown.start["first"].name.string ?? "PI errors", shown.start["second"].name.string ?? "PI failures"]
        var rows: [(String, Double?, Double?)] = [
            ("Average", first.average.double, second.average.double),
            ("Worst", first.max.double ?? shown.now.first_max.double, second.max.double ?? shown.now.second_max.double),
            ("Limit", shown.start["first"].limit.double, shown.start["second"].limit.double),
        ]
        if !shown.record.sampled.exists {       // a quick scan does not count everything
            rows.insert(("Total", first.total.double ?? shown.now.first_total.double,
                         second.total.double ?? shown.now.second_total.double), at: 2)
        }
        return Grid(alignment: .trailing, horizontalSpacing: 14, verticalSpacing: 5) {
            GridRow {
                Color.clear.gridCellUnsizedAxes([.horizontal, .vertical])
                ForEach(names, id: \.self) { Text($0).foregroundStyle(.secondary) }
            }
            ForEach(rows, id: \.0) { row in
                GridRow {
                    Text(row.0).foregroundStyle(.secondary).frame(maxWidth: .infinity, alignment: .leading)
                    Text(row.1?.short ?? "").monospacedDigit()
                    Text(row.2?.short ?? "").monospacedDigit()
                }
            }
        }
    }

    /// Speeds that make sense for the disc in the drive.
    private var speeds: [Int] {
        let disc = model.disc ?? ""
        return disc.hasPrefix("CD") ? [8, 16, 24, 32, 40, 48] : disc.hasPrefix("BD") ? [2, 4, 6, 8] : [2, 4, 6, 8, 12, 16]
    }

    private var options: some View {
        Grid(alignment: .leading, horizontalSpacing: 12, verticalSpacing: 7) {
            GridRow {
                Text("Speed").foregroundStyle(.secondary)
                Picker("Speed", selection: $model.scanSpeed) {
                    Text("Recommended").tag(0)
                    ForEach(speeds, id: \.self) { Text("\($0)x").tag($0) }
                }
                .labelsHidden()
                .help("Counts can only be compared if both discs were read at the same speed. Most drives turn at a steady "
                      + "rate while they read, so they start slower than this and are faster at the edge")
            }
            GridRow {
                Text("Scan").foregroundStyle(.secondary)
                Picker("Scan", selection: $model.scanMegabytes) {
                    Text("Whole disc").tag(0)
                    Text("Quick scan").tag(AppModel.quick)
                    Text("First 100 MB").tag(100)
                    Text("First 500 MB").tag(500)
                    Text("First 1 GB").tag(1000)
                }
                .labelsHidden()
            }
        }
        .disabled(model.running != nil)
    }
}

/// "28 December 2026, 01:03"
private func day(_ date: JSON) -> String {
    let given = DateFormatter()
    given.locale = Locale(identifier: "en_US_POSIX")
    given.dateFormat = "yyyy-MM-dd'T'HH:mm:ss"
    guard let text = date.string, let when = given.date(from: text) else { return date.string ?? "" }
    return when.formatted(date: .long, time: .shortened)
}

/// Whether a disc came out better than another one, which can be picked.
private struct NextTo: View {
    @EnvironmentObject private var model: AppModel
    let versus: JSON

    var body: some View {
        if let title = versus.title.string {
            Rows(title: "Next to another scan") {
                Menu(name(versus["with"])) {
                    ForEach(Array(versus.others.array.enumerated()), id: \.offset) { _, other in
                        Button(name(other)) { if let file = other.file.string { model.compareScan(with: file) } }
                    }
                }
                .help(name(versus["with"]))
                Text(title).font(.system(size: 17, weight: .semibold)).padding(.top, 5)
                ForEach(Array(versus.rows.array.enumerated()), id: \.offset) { _, row in
                    Text(row.text.string ?? "").fixedSize(horizontal: false, vertical: true)
                }
                ForEach([versus.limit.string, versus.note.string].compactMap { $0 }, id: \.self) { text in
                    Text(text).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                }
            }
        }
    }

    /// What tells a scan apart from others of the same kind of disc: when it was, and how the disc was burned.
    private func name(_ scan: JSON) -> String {
        [day(scan.date), scan.how.string ?? scan.name.string].compactMap { $0 }.joined(separator: ": ")
    }
}

/// The disc with the errors that were found on it so far.
private struct ScannedDisc: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.colorScheme) private var scheme
    let shown: Results

    var body: some View {
        let type = shown.record.disc.type.string ?? model.disc
        DiscPicture(face: face(type), look: Look(Medium(type), isDark: scheme == .dark)).equatable()
            .frame(width: 214, height: 214)
            .frame(maxWidth: .infinity)
            .help("The lighter a ring is, the more errors it has. Orange has more than a player should have to cope with, "
                  + "and red could not be read")
    }

    private func face(_ type: String?) -> DiscFace {
        var face = DiscFace(medium: Medium(type))
        guard shown.record.exists else { return face }
        face.burned = Double(shown.end) / Double(max(model.room(for: shown.end, on: type), 1))
        let curve = shown.record.curve
        face.show(curve.exists ? curve.array.map(\.double) : (0..<48).map { shown.curve[$0] }, lost: shown.lost, on: face.burned)
        return face
    }
}

/// The errors on a disc, and how fast it was read.
struct QualityGraphs: View {
    let shown: Results

    var body: some View {
        let first = shown.start["first"], second = shown.start["second"]
        let firstName = first.name.string ?? "PI errors", secondName = second.name.string ?? "PI failures"
        let sizes = Plot.sizes(sectors: shown.end)
        let readout: (Int) -> [String] = { column in
            if shown.lost.contains(column) { return ["Unreadable", Plot.place(column, sectors: shown.end)] }
            guard let errors = shown.first[column] ?? shown.second[column].map({ _ in 0 }) else { return [] }
            var lines = ["\(firstName) \(errors.short), \(secondName) \((shown.second[column] ?? 0).short)",
                         Plot.place(column, sectors: shown.end)]
            if let speed = shown.speed[column] { lines.append("read at \(speed.short)x") }
            return lines
        }
        Plot(names: names(firstName, Ink.first), note: note(first, shown.now.first_max, shown.record.stats["first"]),
             marks: [.bars(shown.first, Ink.first), .line(other("first"), Ink.other)], floor: 40,
             limit: first.uses.string == "avg" ? nil : first.limit.double ?? 280,
             lost: shown.lost, ticks: sizes, readout: readout)
        Plot(names: names(secondName, Ink.second), note: note(second, shown.now.second_max, shown.record.stats["second"]),
             marks: [.bars(shown.second, Ink.second), .line(other("second"), Ink.other)], floor: (second.limit.double ?? 4) + 1,
             limit: second.limit.double ?? 4, lost: shown.lost, ticks: sizes, readout: readout)
            .frame(maxHeight: 190)
        Plot(names: [.init(text: "Read speed", colour: Ink.speed)], note: speedNote(shown),
             marks: [.line(shown.speed, Ink.speed)], floor: 8, unit: "x", ticks: sizes, readout: readout)
            .frame(maxHeight: 140)
        if !shown.jitter.isEmpty {          // few drives can measure it
            HStack(spacing: 10) {
                Plot(names: [.init(text: "Jitter", colour: Ink.jitter)], marks: [.line(shown.jitter, Ink.jitter)],
                     floor: 12, unit: "%", ticks: sizes) { column in
                    guard let jitter = shown.jitter[column] else { return [] }
                    return ["\(jitter.short)%, beta \((shown.beta[column] ?? 0).short)%", Plot.place(column, sectors: shown.end)]
                }
                Plot(names: [.init(text: "Spread of jitter", colour: Ink.jitter)], note: "places on the disc",
                     marks: [.bars(shown.spread, Ink.jitter)], ticks: shown.spreadTicks)
                    .frame(maxWidth: 330)
            }
            .frame(maxHeight: 140)
        }
    }

    private func names(_ name: String, _ colour: Color) -> [Plot.Name] {
        [.init(text: name, colour: colour)] + (shown.versus.exists ? [.init(text: "the other scan", colour: Ink.other)] : [])
    }

    /// The scan that this one is compared with, as a line.
    private func other(_ measure: String) -> [Int: Double] {
        Plot.line(through: shown.versus[measure].array.compactMap { point in
            guard let column = point[0].double, let value = point[1].double else { return nil }
            return (share: (column + 0.5) / Double(Plot.columns), value: value)
        })
    }

    private func note(_ measure: JSON, _ live: JSON, _ final: JSON) -> String {
        guard let limit = measure.limit.double else { return "" }
        guard let worst = final.max.double ?? live.double else { return "limit \(limit.short)" }
        return "worst \(worst.short) \(measure.unit.string ?? ""), limit \(limit.short)"
    }

    private func speedNote(_ shown: Results) -> String {
        let speed = shown.record.stats.speed_x
        guard let start = speed.start.double, let end = speed.end.double else { return "" }
        return "\(start.short)x to \(end.short)x"
    }
}

/// The files that have bad spots, worst first.
struct FilesOnBadSpots: View {
    let found: JSON

    private static let most = 6

    var body: some View {
        if found.exists {
            let affected = found.affected.array, count = found.affected_count.int ?? affected.count
            Rows(title: "Files on bad spots") {
                if affected.isEmpty { Text("None. The bad spots are not in a file.").foregroundStyle(.secondary) }
                ForEach(Array(affected.prefix(Self.most).enumerated()), id: \.offset) { _, file in
                    let path = file.path.string ?? ""
                    VStack(alignment: .leading, spacing: 0) {
                        Text(path.split(separator: "/").last.map(String.init) ?? path).lineLimit(1).truncationMode(.middle)
                        Text(file.problem.string ?? "").font(.system(size: 11)).foregroundStyle(.secondary)
                    }
                    .help(path)
                }
                if count > Self.most {
                    Text("and \((count - Self.most).formatted()) more in the report").foregroundStyle(.secondary)
                }
                if found.complete.exists, !found.complete.bool {
                    Text("Not every folder could be read.").foregroundStyle(.secondary)
                }
            }
        }
    }
}

/// Shown when a drive has no command for error counts, or none for a blank disc.
struct Unsupported: View {
    @EnvironmentObject private var model: AppModel
    let reason: String
    let isBlank: Bool

    var body: some View {
        VStack(spacing: 14) {
            Text(isBlank ? "This disc is blank" : "No error counts from this drive")
                .font(.system(size: 22, weight: .semibold)).foregroundColor(Ink.label)
            Text(reason).foregroundColor(Ink.tick).multilineTextAlignment(.center).frame(maxWidth: 420)
            if !isBlank { Button("Check the surface instead") { model.tab = .surface } }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(Ink.screen)
        .clipShape(RoundedRectangle(cornerRadius: 8))
    }
}

// MARK: - Benchmark and surface

/// Speed across the disc, in x on the left and MB/s on the right.
struct SpeedPlot: View {
    let shown: Results
    var name = "Read speed"
    var asked: [Int: Double] = [:]      // the speed in x that was asked for, where that changes

    var body: some View {
        let oneX = shown.oneX
        let wish = Plot.Name(text: "Asked for", colour: Ink.tick)
        Plot(names: [Plot.Name(text: name, colour: Ink.speed)] + (asked.isEmpty ? [] : [wish]), note: "MB/s on the right",
             marks: [.line(asked, Ink.tick), .line(shown.rate.mapValues { $0 / oneX }, Ink.speed)], floor: 8, unit: "x", right: oneX,
             ticks: Plot.sizes(sectors: shown.end)) { column in
            guard let rate = shown.rate[column] else { return [] }
            return ["\((rate / oneX).short)x, \(rate.short) MB/s", Plot.place(column, sectors: shown.end)]
        }
    }
}

private func speedText(_ speed: JSON) -> String? { speed.x.double.map { "\($0.short)x" } }

struct BenchmarkView: View {
    @EnvironmentObject private var model: AppModel

    private static let seeks: [(kind: String, name: String, colour: Color)] = [
        ("random", "Random", Ink.first), ("third", "One third", Ink.second), ("full", "Full disc", Ink.speed),
    ]

    var body: some View {
        let shown = model.results[.benchmark] ?? Results()
        Bench(about: shown.record) {
            SpeedPlot(shown: shown)
            seekPlot(shown).frame(maxHeight: 220)
        } side: {
            Headline(tab: .benchmark, title: speedText(shown.transfer.average), detail: "average read speed",
                     hint: "Times a read of the whole disc, then 1,400 seeks. A full DVD takes 10 to 20 minutes.")
            Rows(title: "Read speed") {
                Row("Average", rate(shown.transfer.average))
                Row("Start", speedText(shown.transfer.start))
                Row("End", speedText(shown.transfer.end))
                Row("Slowest", speedText(shown.transfer.min))
                Row("Fastest", speedText(shown.transfer.max))
            }
            Rows(title: "Seek time") {
                ForEach(Self.seeks, id: \.kind) { seek in
                    Row(seek.name, shown.record.seek[seek.kind].average_ms.double.map { "\($0.short) ms" })
                }
            }
            Rows(title: "Drive") {
                Row("Burst rate", shown.burst.burst_mb_s.double.map { "\($0.short) MB/s" })
                Row("Cache", shown.burst.cache_repeats_kb.int.flatMap { $0 > 0 ? "\($0.formatted()) KB" : nil })
                Row("CPU load", (shown.transfer.cpu_pct.double ?? shown.now.cpu_pct.double).map { "\($0.short)%" })
                Row("Spin up", shown.spin.spin_up_s.double.map { "\($0.short) s" })
                Row("Spin down", shown.spin.spin_down_s.double.map { "\($0.short) s" })
            }
            ReportButtons(path: shown.report)
        }
    }

    private func rate(_ speed: JSON) -> String? { speed.mb_s.double.map { "\($0.short) MB/s" } }

    private func seekPlot(_ shown: Results) -> some View {
        let marks: [Plot.Marks] = Self.seeks.map { seek in
            .dots(shown.seeks.filter { $0.kind == seek.kind }.map { (share: $0.share, value: $0.milliseconds) }, seek.colour)
        }
        return Plot(names: Self.seeks.map { .init(text: $0.name, colour: $0.colour) }, note: "seek time in ms, by distance",
                    marks: marks, floor: 200,
                    ticks: [(0, "no distance"), (0.25, "a quarter"), (0.5, "half"), (0.75, "three quarters"), (1, "whole disc")])
    }
}

/// How well each place could be read, in the order of the tool's states.
private let states: [(key: String, name: String)] = [
    ("good", "Read normally"), ("slow", "Slow"), ("recovered", "Needed a retry"), ("bad", "Unreadable"), ("different", "Not the same"),
]

/// The disc as blocks, and how fast it could be read. For everything that reads a disc from start to end.
struct ReadingGraphs: View {
    let shown: Results

    var body: some View {
        BlockMap(state: shown.state, sectors: shown.end, names: states.map(\.name))
        SpeedPlot(shown: shown).frame(maxHeight: 210)
    }
}

private struct Areas: View {
    let shown: Results
    var isComparison = false

    var body: some View {
        Rows(title: "Areas") {
            ForEach(Array(states.enumerated()), id: \.element.key) { level, state in
                if isComparison || state.key != "different" {
                    HStack(spacing: 8) {
                        Drawing { pen, size in BlockMap.draw(level, in: CGRect(origin: .zero, size: size), pen) }
                            .frame(width: 13, height: 13)
                        Row(state.name, (shown.transfer.regions[state.key].int ?? shown.counts[state.key].int)
                            .map { "\($0.formatted()) MB" })
                    }
                }
            }
        }
    }
}

private struct ReadSpeed: View {
    let transfer: JSON

    var body: some View {
        Rows(title: "Read speed") {
            Row("Average", speedText(transfer.average))
            Row("Start", speedText(transfer.start))
            Row("End", speedText(transfer.end))
        }
    }
}

struct SurfaceView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        let shown = model.results[.surface] ?? Results()
        Bench(about: shown.record) {
            ReadingGraphs(shown: shown)
        } side: {
            Headline(tab: .surface, title: shown.record.verdict.title.string, detail: shown.record.verdict.reason.string,
                     hint: "Reads the whole disc to find slow and unreadable areas. Bad ones are read again slowly.")
            Areas(shown: shown)
            FilesOnBadSpots(found: shown.record.files)
            ReadSpeed(transfer: shown.transfer)
            ReportButtons(path: shown.report)
        }
    }
}

// MARK: - Copy and compare

/// A disc image that has just been made.
struct MadeImage: View {
    @EnvironmentObject private var model: AppModel
    let url: URL

    var body: some View {
        Rows(title: "Image") {
            Text(url.lastPathComponent).lineLimit(1).truncationMode(.middle).help(url.path)
            HStack {
                Button("Burn it…") {
                    model.useBurnImage(url)
                    model.tab = .burn
                }
                .disabled(model.running != nil)
                Button("Show in Finder") { model.reveal([url.path]) }
            }
        }
    }
}

struct CopyView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        let shown = model.results[.copy] ?? Results()
        Bench(about: shown.record) {
            ReadingGraphs(shown: shown)
        } side: {
            Headline(tab: .copy, title: shown.record.verdict.title.string, detail: shown.record.verdict.reason.string,
                     hint: "Copies a data disc to an image on this Mac, byte for byte. Bad places are read again slowly.")
            if let made = shown.made { MadeImage(url: made) }
            Areas(shown: shown)
            FilesOnBadSpots(found: shown.record.files)
            ReadSpeed(transfer: shown.transfer)
            if let sum = shown.record.image.sha256.string {
                Rows(title: "SHA-256") {
                    Text(sum).font(.system(size: 11).monospaced()).foregroundStyle(.secondary).textSelection(.enabled)
                        .help("Someone else with the same image gets the same number")
                }
            }
            ReportButtons(path: shown.report)
        }
    }
}

struct CompareView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        let shown = model.results[.compare] ?? Results()
        Bench(about: shown.record) {
            ReadingGraphs(shown: shown)
        } side: {
            Headline(tab: .compare, title: shown.record.verdict.title.string, detail: shown.record.verdict.reason.string,
                     hint: "Reads the disc and compares every byte with an image.")
            Rows(title: "Image") {
                if let image = model.image {
                    Text(image.lastPathComponent).lineLimit(1).truncationMode(.middle).help(image.path)
                } else {
                    Text("Drop the image here that should be on the disc.").foregroundStyle(.secondary)
                }
                Button(model.image == nil ? "Choose image…" : "Choose another…") { model.chooseImage() }
                    .disabled(model.running != nil)
            }
            .fixedSize(horizontal: false, vertical: true)
            Areas(shown: shown, isComparison: true)
            FilesOnBadSpots(found: shown.record.files)
            ReadSpeed(transfer: shown.transfer)
            ReportButtons(path: shown.report)
        }
        .dropDestination(for: URL.self) { urls, _ in
            guard model.running == nil, let url = urls.first(where: \.isFileURL) else { return false }
            model.image = url
            return true
        }
    }
}

// MARK: - Disc info

struct InfoView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        let shown = model.results[.info] ?? Results()
        if shown.panel.exists {
            ScrollView {
                HStack(alignment: .top, spacing: 44) {
                    VStack(alignment: .leading, spacing: 26) {
                        table("Disc", shown.panel.disc)
                        table("Drive", shown.panel.drive)
                    }
                    .frame(maxWidth: 460, alignment: .leading)
                    list("Discs it can use", shown.info.profiles)
                    list("Features", shown.info.features)
                    Spacer(minLength: 0)
                }
                .padding(24)
            }
        } else {
            VStack(spacing: 8) {
                if model.running == .info {
                    ProgressView()
                    Text("Reading the disc").foregroundStyle(.secondary)
                } else {
                    Text(shown.problem?.sentence ?? "Press Start to read what the disc and the drive say about themselves.")
                        .foregroundStyle(.secondary)
                        .multilineTextAlignment(.center)
                        .frame(maxWidth: 420)
                }
            }
        }
    }

    private func table(_ title: String, _ rows: JSON) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(title).font(.title2.weight(.semibold))
            Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 18, verticalSpacing: 6) {
                ForEach(Array(rows.array.enumerated()), id: \.offset) { _, row in
                    GridRow {
                        Text(row[0].string ?? "").foregroundStyle(.secondary)
                        Text(row[1].string ?? "").monospacedDigit().textSelection(.enabled)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
            }
        }
    }

    /// What the drive can do. Anything in use with this disc is marked.
    private func list(_ title: String, _ items: JSON) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(title).font(.title2.weight(.semibold))
            VStack(alignment: .leading, spacing: 5) {
                ForEach(Array(items.array.enumerated()), id: \.offset) { _, item in
                    HStack(spacing: 7) {
                        Image(systemName: item.current.bool ? "circle.inset.filled" : "circle")
                            .font(.system(size: 9))
                            .foregroundColor(item.current.bool ? Ink.accent : .secondary)
                        Text(item.name.string ?? "").foregroundColor(item.current.bool ? .primary : .secondary)
                    }
                    .accessibilityElement(children: .combine)
                    .accessibilityValue(item.current.bool ? "in use now" : "")
                }
            }
        }
    }
}

// MARK: - Drive check

/// What works with a drive, with a line for each thing that was tried.
struct CheckView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        let shown = model.results[.check] ?? Results()
        if shown.checks.isEmpty {
            VStack(spacing: 8) {
                if model.running == .check {
                    ProgressView()
                    Text("Opening the drive").foregroundStyle(.secondary)
                } else {
                    Text(shown.problem?.sentence ?? "Press Start to find out what works with your drive. Put in a disc with "
                         + "something on it first. It is only read, and it takes one to two minutes.")
                        .foregroundStyle(.secondary)
                        .multilineTextAlignment(.center)
                        .frame(maxWidth: 420)
                }
            }
        } else {
            ScrollView {
                VStack(alignment: .leading, spacing: 20) {
                    heading(shown)
                    Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 12, verticalSpacing: 12) {
                        ForEach(Array(shown.checks.enumerated()), id: \.offset) { _, row in line(row) }
                    }
                    if let report = shown.report {
                        VStack(alignment: .leading, spacing: 10) {
                            Text("Your report tells others whether their drive will work. You see it before it is sent.")
                                .foregroundStyle(.secondary)
                            HStack {
                                Button("Report this drive…") { model.share(report) }
                                Button("Open as a page") { NSWorkspace.shared.open(URL(fileURLWithPath: report)) }
                                Button("Show files") { model.reveal([report]) }
                            }
                        }
                    }
                }
                .frame(maxWidth: 760, alignment: .leading)
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(24)
            }
        }
    }

    @ViewBuilder private func heading(_ shown: Results) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            if model.running == .check {
                Text(model.stopping ? "Stopping and saving" : "Trying: \(shown.stage)").font(.system(size: 22, weight: .semibold))
                ProgressView(value: min(max(shown.share, 0), 1)).frame(maxWidth: 420)
            } else {
                Text(shown.record.summary.string ?? shown.problem?.sentence ?? "Could not finish")
                    .font(.system(size: 22, weight: .semibold))
                Text(shown.record.drive.string ?? "").foregroundStyle(.secondary).textSelection(.enabled)
            }
        }
        .frame(minHeight: 50, alignment: .top)
    }

    private func line(_ row: JSON) -> some View {
        let works = row[1].exists ? row[1].bool : nil
        return GridRow {
            Image(systemName: works == nil ? "minus.circle" : works == true ? "checkmark.circle.fill" : "xmark.circle.fill")
                .foregroundColor(works == nil ? .secondary : works == true ? Ink.good : Ink.bad)
                .accessibilityLabel(works == nil ? "Not tried" : works == true ? "Works" : "Does not work")
            Text(row[0].string ?? "").fontWeight(.medium)
            Text(row[2].string ?? "").foregroundStyle(.secondary).textSelection(.enabled)
                .fixedSize(horizontal: false, vertical: true)
        }
    }
}

// MARK: - Saved results

struct SavedView: View {
    @EnvironmentObject private var model: AppModel

    /// The one that was chosen, if it says something to others.
    private func toShare(_ paths: Set<String>) -> String? {
        paths.count == 1 ? model.saved.first { paths.contains($0.id) && $0.isWorthSharing }?.id : nil
    }

    var body: some View {
        VStack(spacing: 0) {
            Table(model.saved, selection: $model.chosen) {
                TableColumn("Date") { Text($0.date).monospacedDigit() }.width(150)
                TableColumn("Test") { Text($0.testName) }.width(90)
                TableColumn("Disc") { Text($0.disc) }.width(min: 120, ideal: 210)
                TableColumn("Drive") { Text($0.drive) }.width(min: 120, ideal: 210)
                TableColumn("Result") { Text($0.verdict).help($0.verdict) }
            }
            .contextMenu(forSelectionType: String.self) { paths in
                if let path = paths.first, paths.count == 1 { Button("Open") { model.open(path) } }
                if let path = toShare(paths) { Button("Share…") { model.share(path) } }
                if !paths.isEmpty {
                    Button("Show in Finder") { model.reveal(paths) }
                    Button("Move to Trash") { model.trash(paths) }
                }
            } primaryAction: { paths in
                if let path = paths.first { model.open(path) }
            }
            HStack {
                Text(model.saved.isEmpty ? "Results are kept here after each burn and test."
                     : "Choose two to four disc quality scans to put them on one graph.")
                    .foregroundStyle(.secondary)
                Spacer()
                Button("Share…") { if let path = toShare(model.chosen) { model.share(path) } }
                    .disabled(toShare(model.chosen) == nil)
                    .help("Test burns, warm-up tests, drive checks, and burns of a DVD that was scanned afterwards")
                Button("Show in Finder") { model.reveal(model.chosen) }.disabled(model.chosen.isEmpty)
                Button("Compare") { model.compare() }.disabled(model.comparable.isEmpty)
                Button("Open") { if let path = model.chosen.first { model.open(path) } }
                    .disabled(model.chosen.count != 1 || model.running != nil)
            }
            .padding(12)
        }
    }
}

// MARK: - Log

struct LogView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        ScrollViewReader { scroller in
            ScrollView {
                VStack(alignment: .leading, spacing: 3) {
                    ForEach(model.log) { line in
                        HStack(alignment: .firstTextBaseline, spacing: 12) {
                            Text(line.time).foregroundStyle(.secondary)
                            Text(line.text).textSelection(.enabled)
                        }
                        .id(line.id)
                    }
                }
                .font(.system(size: 12).monospacedDigit())
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.horizontal, 16)
                .padding(.vertical, 8)
            }
            .background(Color(nsColor: .textBackgroundColor))
            .onChange(of: model.log.last?.id) { id in
                if let id { scroller.scrollTo(id, anchor: .bottom) }
            }
        }
    }
}
