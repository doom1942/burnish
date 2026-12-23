// Copyright 2026 Lance D'Souza
// Licensed under the Apache License, Version 2.0. See LICENSE.
// SPDX-License-Identifier: Apache-2.0

import AppKit
import SwiftUI

/// What is about to be burned, and on what.
struct BurnPlan {
    enum After: String, CaseIterable, Identifiable {
        case quick, full, compare, none

        var id: Self { self }
        var name: String {
            switch self {
            case .quick: return "Quick scan"
            case .full: return "Full scan"
            case .compare: return "Compare with image"
            case .none: return "Nothing"
            }
        }
    }

    var image: URL?
    var about = JSON(nil)           // what is in the image
    var problem: String?            // why it cannot be burned
    var disc: JSON?                 // what the disc allows. Nil until the drive has been asked
    var silence: String?            // why the drive does not say
    var isLooking = false
    var discsSeen = 0               // to tell an answer about an earlier disc from one about this one
    var speed = 0.0                 // zero is the fastest there is
    var after = After.quick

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
    var isReady: Bool { about.exists && problem == nil && !isLooking && !target.problem.exists && !isTooBig }
    /// Whether to warn that there may be something on the disc that will be lost.
    var mayLose: Bool { !target.exists || target.replaces.bool }

    mutating func forgetDisc() {
        disc = nil
        silence = nil
        discsSeen += 1
    }
}

extension AppModel {
    // MARK: choosing

    func chooseBurnImage() {
        let panel = NSOpenPanel()
        panel.message = "Choose a disc image, such as an .iso file"
        if panel.runModal() == .OK, let url = panel.url { useBurnImage(url) }
    }

    func useBurnImage(_ url: URL) {
        plan.image = url
        plan.about = JSON(nil)
        plan.problem = nil
        quietly(["image", url.path], onEvent: { [weak self] event in
            guard let self, self.plan.image == url else { return }
            if event.event.string == "image" { self.plan.about = event.image }
            if event.event.string == "error" { self.plan.problem = event.message.string }
        })
    }

    /// Asks the drive about the disc in it. This leaves the disc mounted.
    func lookAtDisc() {
        guard running == nil, disc != nil, plan.disc == nil, plan.silence == nil, !plan.isLooking else { return }
        plan.isLooking = true
        let which = plan.discsSeen
        quietly(["info", driveID, "--shared"], onEvent: { [weak self] event in
            guard let self, self.plan.discsSeen == which else { return }
            if event.event.string == "info" {
                self.plan.disc = event
                self.plan.speed = 0
            }
            if event.event.string == "error" { self.plan.silence = event.message.string }
        }, onEnd: { [weak self] in
            guard let self else { return }
            self.plan.isLooking = false
            if self.plan.discsSeen != which, self.tab == .burn { self.lookAtDisc() }
        })
    }

    // MARK: burning

    func askToBurn() {
        guard let image = plan.image else { return }
        let erases = plan.target.erases_first.bool, replaces = plan.target.replaces.bool, name = image.lastPathComponent
        let alert = NSAlert()
        alert.messageText = erases ? "Erase this \(plan.kind) and burn “\(name)” on it?" : "Burn “\(name)” on this \(plan.kind)?"
        var advice: [String] = []
        if replaces {
            advice.append("Everything on the disc will be lost.")
        } else if !plan.target.exists {
            advice.append("Pit Tools could not see what is on the disc. If it can be erased, everything on it will be lost.")
        } else if !plan.target.erasable.bool, plan.kind != "DVD+RW" {
            advice.append("This disc can only be burned once.")
        }
        if let note = plan.about.note.string { advice.append(note) }
        alert.informativeText = advice.joined(separator: " ")
        let warned = plan.mayLose
        alert.addButton(withTitle: erases ? "Erase and Burn" : "Burn")
        alert.addButton(withTitle: "Cancel")
        if warned { makeDeliberate(alert.buttons[0]) }
        if alert.runModal() == .alertFirstButtonReturn { burn(erasing: warned) }
    }

    /// Without `erasing`, the tool leaves a disc alone that turns out to have something on it.
    func burn(erasing: Bool) {
        guard let image = plan.image else { return }
        var arguments = ["burn", driveID, image.path, "--yes", "--unmount", "--after", plan.after.rawValue,
                         "--out-dir", Core.folder.path]
        if erasing { arguments.append("--erase") }
        if plan.speed > 0 { arguments += ["--speed", String(plan.speed)] }
        launch(.burn, arguments, saying: "Burn started")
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

    /// For what cannot be undone, pressing Return is not enough.
    private func makeDeliberate(_ button: NSButton) {
        button.hasDestructiveAction = true
        button.keyEquivalent = ""
    }

    // MARK: stopping

    /// A burn that is stopped cannot be read, so make sure.
    func confirmStoppingBurn() -> Bool {
        let once = !plan.target.erasable.bool && plan.kind != "DVD+RW"
        let alert = NSAlert()
        alert.messageText = "Stop the burn?"
        alert.informativeText = once ? "This disc cannot be used any more after that." : "The disc has to be burned again after that."
        alert.addButton(withTitle: "Keep Burning")
        alert.addButton(withTitle: "Stop")
        return alert.runModal() == .alertSecondButtonReturn && canStop
    }

    /// Whether to quit now. Only a burn is worth asking about.
    func mayQuit() -> Bool {
        guard running == .burn else { return true }
        return canStop ? confirmStoppingBurn() : true      // if it is closing the disc, quitting waits for that
    }
}

/// Burning an image, with how fast it goes and how full the drive's buffer is.
struct BurnView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        let shown = model.results[.burn] ?? Results()
        Bench(about: shown.record) {
            SpeedPlot(shown: shown, name: "Write speed")
            Plot(names: [.init(text: "Drive buffer", colour: Ink.first)], note: bufferNote(shown),
                 marks: [.line(shown.buffer, Ink.first)], ceiling: 100, unit: "%", linesUp: true,
                 ticks: Plot.sizes(sectors: shown.end)) { column in
                guard let level = shown.buffer[column] else { return [] }
                return ["\(level.short)% full", Plot.place(column, sectors: shown.end)]
            }
            .frame(maxHeight: 200)
        } side: {
            Headline(tab: .burn, title: title(shown), detail: shown.erased ? "The disc is blank." : shown.record.summary.string,
                     hint: "Burns a disc image, then scans the disc to see how good it is.")
            image
            disc
            options
            if shown.record.burn.exists { numbers(shown.record) }
            ReportButtons(path: shown.report)
        }
        .dropDestination(for: URL.self) { urls, _ in
            guard model.running == nil, let url = urls.first(where: \.isFileURL) else { return false }
            model.useBurnImage(url)
            return true
        }
        .onAppear {
            if model.plan.silence != nil { model.plan.forgetDisc() }        // it may have been busy
            model.lookAtDisc()
        }
        .onChange(of: model.driveID) { _ in
            model.plan.forgetDisc()
            model.lookAtDisc()
        }
    }

    private func title(_ shown: Results) -> String? {
        if shown.erased { return "Erased" }
        guard shown.record.burn.exists else { return nil }
        return shown.record.stopped.exists ? "Not finished" : "Burned"
    }

    private func bufferNote(_ shown: Results) -> String {
        shown.record.burn.lowest_buffer_pct.int.map { "never below \($0)%" } ?? "data waiting in the drive"
    }

    // MARK: what to burn, and on what

    private var image: some View {
        Rows(title: "Image") {
            if let url = model.plan.image {
                Text(url.lastPathComponent).lineLimit(1).truncationMode(.middle).help(url.path)
                if let problem = model.plan.problem {
                    Text(problem.sentence).foregroundColor(Ink.bad)
                } else if model.plan.about.exists {
                    Text(details(model.plan.about)).foregroundStyle(.secondary)
                    if let note = model.plan.about.note.string { Text(note).foregroundColor(Ink.bad) }
                }
                Button("Change…") { model.chooseBurnImage() }
            } else {
                Text("Drop a disc image here, such as an .iso file.").foregroundStyle(.secondary)
                Button("Choose image…") { model.chooseBurnImage() }
            }
        }
        .fixedSize(horizontal: false, vertical: true)
        .disabled(model.running != nil)
    }

    private func details(_ about: JSON) -> String {
        [about.sectors.double.map(Plot.size), about.label.string.flatMap { $0.isEmpty ? nil : $0 },
         about.count.int.map { $0 == 1 ? "1 file" : "\($0.formatted()) files" }].compactMap { $0 }.joined(separator: ", ")
    }

    private var disc: some View {
        let plan = model.plan
        return Rows(title: "Disc") {
            if model.disc == nil {
                Text("Put in a disc to burn.").foregroundStyle(.secondary)
            } else if plan.disc == nil {
                Text(plan.isLooking ? "Asking the drive about the disc"
                     : plan.silence?.sentence ?? "The drive has not said what is in it.")
                    .foregroundStyle(.secondary)
            } else if let problem = plan.target.problem.string {
                Text(problem.sentence).foregroundColor(Ink.bad)
            } else {
                Text(plan.target.replaces.bool ? "\(plan.kind) with something on it" : "Blank \(plan.kind)")
                if let room = plan.target.room.double {
                    Text(plan.isTooBig ? "The image does not fit. There is room for \(Plot.size(room))." : "Room for \(Plot.size(room))")
                        .foregroundColor(plan.isTooBig ? Ink.bad : .secondary)
                }
                if plan.target.erasable.bool, plan.target.replaces.bool { Button("Erase…") { model.askToErase() } }
            }
        }
        .fixedSize(horizontal: false, vertical: true)
        .disabled(model.running != nil)
    }

    /// The speeds the drive offers for this disc, or common ones if it has not said.
    private var speeds: [Double] {
        let offered = model.plan.target.speeds_x.array.compactMap(\.double)
        if !offered.isEmpty { return offered }
        return (model.disc ?? "").hasPrefix("CD") ? [48, 32, 24, 16, 10, 4] : [16, 12, 8, 6, 4, 2]
    }

    private var options: some View {
        Grid(alignment: .leading, horizontalSpacing: 12, verticalSpacing: 7) {
            GridRow {
                Text("Speed").foregroundStyle(.secondary)
                Picker("Speed", selection: $model.plan.speed) {
                    Text("Fastest").tag(0.0)
                    ForEach(speeds, id: \.self) { Text("\($0.short)x").tag($0) }
                }
                .labelsHidden()
            }
            GridRow {
                Text("Afterwards").foregroundStyle(.secondary)
                Picker("Afterwards", selection: $model.plan.after) {
                    ForEach(BurnPlan.After.allCases) { Text($0.name).tag($0) }
                }
                .labelsHidden()
            }
        }
        .disabled(model.running != nil)
    }

    // MARK: how it went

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
