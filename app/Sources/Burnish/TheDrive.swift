// Copyright 2026 Lance D'Souza
// Licensed under the Apache License, Version 2.0. See LICENSE.
// SPDX-License-Identifier: Apache-2.0

import AppKit
import SwiftUI

extension AppModel {
    // MARK: what the drive says

    /// Asks the drive for all of its settings. Some of them it only tells if no other program is using it, and as long as
    /// a disc is in it macOS is.
    func lookAtDrive() {
        guard running == nil, !isAskingDrive, !plan.isLooking, let drive else { return }
        if about.drive.string != drive.fullName { about = JSON(nil) }
        isAskingDrive = true
        askDrive(drive.id, isShared: disc != nil)
    }

    private func askDrive(_ id: String, isShared: Bool) {
        var problem: String?
        quietly(["settings", id] + (isShared ? ["--shared"] : []), onEvent: { [weak self] event in
            if event.event.string == "settings" { self?.note(event.about) }
            if event.event.string == "error" { problem = event.message.string }
        }, onEnd: { [weak self] in
            guard let self else { return }
            if problem != nil, !isShared { return self.askDrive(id, isShared: true) }
            self.isAskingDrive = false
            self.driveProblem = problem
            self.lookAtDisc()                       // if one was put in meanwhile
        })
    }

    /// Takes in what the drive has said about itself.
    func note(_ said: JSON) {
        about = said
        isDriveUpToDate = true
        driveProblem = nil
        if said.settings.exists { wholeDrive = said }
    }

    /// The same with the settings that it only tells when no disc is in it, from the last time if there is one in it now.
    var aboutWhenFree: JSON {
        if about.settings.exists { return about }
        return wholeDrive.drive.string == about.drive.string ? wholeDrive : JSON(nil)
    }

    // MARK: its burn switches

    private func key(_ item: String) -> String { "\(drive?.name ?? "") \(item)" }

    /// Whether someone wants this switch on (true) or never on (false), whatever Burnish finds. Nil is as usual.
    func wish(for item: String) -> Bool? { wishes[key(item)] }

    func setWish(_ wanted: Bool?, for item: String) {
        wishes[key(item)] = wanted
        plan.switches = switchesAlwaysOn
    }

    /// The keys of all switches that this drive has.
    private var switchesOfDrive: [String] {
        let told = plan.disc?.info.switches.array ?? about.switches.array
        return told.compactMap { $0.key.string }
    }

    /// What to call them in a graph, by their keys: "HyperTuning", or "Switch A" as long as nobody knows.
    var switchNames: [String: String] { switchTitles.mapValues { $0.components(separatedBy: ",")[0] } }

    /// The same with what they probably are: "Switch A, probably HyperTuning".
    var switchTitles: [String: String] {
        var names: [String: String] = [:]
        for item in about.exists ? about.switches.array : plan.disc?.info.switches.array ?? [] {
            if let key = item.key.string, let name = item.name.string { names[key] = name }
        }
        return names
    }

    var switchesAlwaysOn: Set<String> { Set(switchesOfDrive.filter { wish(for: $0) == true }) }

    /// What Auto has to go by, as arguments for the tool.
    var wishesForAuto: [String] {
        let on = switchesOfDrive.filter { wish(for: $0) == true }, off = switchesOfDrive.filter { wish(for: $0) == false }
        var arguments: [String] = []
        if !on.isEmpty { arguments += ["--switches", on.joined(separator: ",")] }
        if !off.isEmpty { arguments += ["--without", off.joined(separator: ",")] }
        return arguments
    }

    /// Whether the drive has some, but nobody has shown yet which of them is HyperTuning.
    var hidesHyperTuning: Bool {
        let told = plan.disc?.info.switches.array ?? about.switches.array
        return told.contains { !$0.sure.bool } && !told.contains { $0["is"].string == "hypertuning" && $0.sure.bool }
    }

    /// Whether the disc in the drive will do for finding out which hidden switch is which.
    var canTellApart: Bool { running == nil && (plan.disc?.auto.tells_apart.bool ?? false) }

    /// Turns each of them on and off, and watches what the drive does. Nothing is burned.
    func tellApart() {
        guard canTellApart else { return }
        launch(.drive, ["settings", driveID, "--identify", "--unmount", "--out-dir", Core.folder.path],
               saying: "Finding out what the hidden switches do", for: .switches)
    }

    // MARK: slower than it says

    /// Whether the disc in the drive will do for asking it for less than it lists, and nobody has yet with one like that.
    var canAskForLess: Bool {
        let about = plan.disc?.slower ?? JSON(nil)
        return running == nil && about.exists && !about.problem.exists && !about.known.bool
    }

    var isAskingForLess: Bool { running == .drive && job == .slower }

    func askForLess() {
        guard canAskForLess else { return }
        guard plan.disc?.slower.erases.bool ?? false else { return askForLess(erasing: false) }
        if mayReplace("Erase this DVD-RW to find out?", button: "Erase and Find Out") { askForLess(erasing: true) }
    }

    /// Asks it for one speed after the other that is slower than those on its list, with the laser on low.
    func askForLess(erasing: Bool) {
        launch(.drive, ["slower", driveID, "--unmount"] + (erasing ? ["--erase"] : []), saying: "Asking the drive for slower speeds",
               for: .slower)
    }

    // MARK: settings that it keeps

    func change(_ setting: String, to value: String) {
        changeDrive(["settings", driveID, "--unmount", "--set", "\(setting)=\(value)"])
    }

    /// A drive only lets this be changed five times in its life, so that is what this says first.
    func askToChangeRegion() {
        let told = aboutWhenFree, left = told.region.left.int ?? 0, places = told.regions.array
        guard running == nil, left > 0, !places.isEmpty else { return }
        let alert = NSAlert()
        alert.messageText = "Change the DVD region of this drive?"
        alert.informativeText = "The drive lets that be done \(left == 1 ? "once more" : "\(left) more times"), ever. After that it "
            + "stays the way it is, and nothing brings a change back. Some drives only take it with a DVD from that region in them."
        let menu = NSPopUpButton(frame: NSRect(x: 0, y: 0, width: 300, height: 26), pullsDown: false)
        for place in places { menu.addItem(withTitle: "\(place[0].int ?? 0): \(place[1].string ?? "")") }
        if let now = told.region.region.int { menu.selectItem(at: now - 1) }
        alert.accessoryView = menu
        alert.addButton(withTitle: "Change")
        alert.addButton(withTitle: "Cancel")
        makeDeliberate(alert.buttons[0])
        guard alert.runModal() == .alertFirstButtonReturn, let wanted = places[menu.indexOfSelectedItem][0].int else { return }
        changeDrive(["region", driveID, "--unmount", "--set", String(wanted), "--yes"])
    }

    /// Changes something in the drive, and then asks it for everything again. It has been taken from macOS for that.
    private func changeDrive(_ arguments: [String]) {
        guard running == nil, !isAskingDrive else { return }
        isAskingDrive = true
        var problem: String?
        quietly(arguments, onEvent: { event in
            if event.event.string == "error" { problem = event.message.string }
        }, onEnd: { [weak self] in
            guard let self else { return }
            self.askDrive(self.driveID, isShared: false)
            guard let problem else { return }
            let alert = NSAlert()
            alert.messageText = "The drive did not change that"
            alert.informativeText = problem.sentence
            alert.runModal()
        })
    }
}

// MARK: - The screen

/// Everything about the drive: what Burnish has found out about it, and every setting that it has.
struct DriveView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        GeometryReader { space in
            ScrollView {
                VStack(alignment: .leading, spacing: 30) {
                    if model.about.exists { everything(isWide: space.size.width > 960) } else { waiting }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(EdgeInsets(top: 18, leading: 28, bottom: 30, trailing: 28))
            }
        }
        .onAppear { model.lookAtDrive() }
        .onChange(of: model.driveID) { _ in model.lookAtDrive() }
        .onChange(of: model.disc) { _ in model.lookAtDrive() }
        .onChange(of: model.plan.isLooking) { isLooking in if !isLooking { model.lookAtDrive() } }
    }

    /// With enough room, what is known about the drive is on the left, and what can be changed is on the right.
    @ViewBuilder private func everything(isWide: Bool) -> some View {
        if isWide {
            HStack(alignment: .top, spacing: 46) {
                VStack(alignment: .leading, spacing: 30) {
                    heading
                    KnownSoFar()
                    Unexplained()
                }
                .frame(width: 330, alignment: .leading)
                VStack(alignment: .leading, spacing: 30) {
                    facts.padding(.top, 5)
                    settings
                }
                .frame(maxWidth: 660, alignment: .leading)
            }
        } else {
            VStack(alignment: .leading, spacing: 30) {
                heading
                facts
                KnownSoFar()
                settings
                Unexplained()
            }
            .frame(maxWidth: 780, alignment: .leading)
        }
    }

    @ViewBuilder private var settings: some View {
        let switches = model.about.switches.array, kept = model.aboutWhenFree.settings.array
        if !switches.isEmpty { BurnSwitches(items: switches) }
        if !kept.isEmpty || model.about.keeps_some.bool { KeptByDrive(items: kept) }
        if switches.isEmpty, kept.isEmpty, !model.about.keeps_some.bool {
            Text("This drive has no burn switches, and nothing else that Burnish knows how to set.").foregroundStyle(.secondary)
        }
    }

    @ViewBuilder private var waiting: some View {
        if model.drives.isEmpty {
            Text("Connect a drive, and everything about it shows up here.").foregroundStyle(.secondary)
        } else if let problem = model.driveProblem {
            Text("The drive did not answer: \(problem.sentence)").textSelection(.enabled)
            Button("Ask again") { model.lookAtDrive() }.disabled(model.running != nil || model.isAskingDrive)
        } else {
            HStack(spacing: 10) {
                ProgressView().controlSize(.small)
                Text("Asking the drive for its settings").foregroundStyle(.secondary)
            }
        }
    }

    private var heading: some View {
        VStack(alignment: .leading, spacing: 3) {
            Text(model.drive?.name ?? model.about.drive.string ?? "").font(.system(size: 26, weight: .semibold))
                .accessibilityAddTraits(.isHeader)
            Text(origin(model.about)).foregroundStyle(.secondary)
        }
        .fixedSize(horizontal: false, vertical: true)
        .textSelection(.enabled)
    }

    private var facts: some View {
        let about = model.about
        return Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 20, verticalSpacing: 7) {
            fact("Burns", about.burns.array.compactMap(\.string).listed)
            if let buffer = about.buffer_kb.int { fact("Buffer", "\(buffer.formatted()) KB") }
            if let told = temperature { fact("Temperature", told) }
            region
        }
        .textSelection(.enabled)
    }

    /// "Firmware BA01, made by Lite-On, USB 1c6b:a223"
    private func origin(_ about: JSON) -> String {
        let firmware = (about.drive.string ?? "").split(separator: " ").last.map(String.init) ?? ""
        let maker = about.made_by.string.map { "made by \($0)" }
        return ["Firmware \(firmware)", maker, about.connection.string].compactMap { $0 }.joined(separator: ", ")
    }

    /// No DVD drive is known that says it. But people ask, so this says that theirs does not either.
    private var temperature: String? {
        let told = model.aboutWhenFree
        guard told.region.exists else { return nil }        // it was not asked everything
        return told.temperature.int.map { "\($0) °C" } ?? "It doesn’t say."
    }

    private func fact(_ name: String, _ text: String) -> some View {
        GridRow {
            Text(name).foregroundStyle(.secondary)
            Text(text).fixedSize(horizontal: false, vertical: true)
        }
    }

    @ViewBuilder private var region: some View {
        let told = model.aboutWhenFree.region
        if told.exists {
            GridRow {
                Text("DVD region").foregroundStyle(.secondary)
                HStack(alignment: .firstTextBaseline, spacing: 10) {
                    Text(told.text.string ?? "").fixedSize(horizontal: false, vertical: true)
                    if told.enforced.bool, (told.left.int ?? 0) > 0 {
                        Button("Change…") { model.askToChangeRegion() }.buttonStyle(.link)
                            .disabled(model.running != nil || model.isAskingDrive)
                    }
                }
            }
        } else if model.disc != nil, !model.aboutWhenFree.exists {
            fact("DVD region", "It only tells that without a disc in it.")
        }
    }
}

/// A part of the screen about the drive.
private struct Part<Content: View>: View {
    let title: String
    var text = ""
    @ViewBuilder let content: Content

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            VStack(alignment: .leading, spacing: 5) {
                Text(title).font(.title2.weight(.semibold)).accessibilityAddTraits(.isHeader)
                if !text.isEmpty { Text(text).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true) }
            }
            content
        }
    }
}

/// What Burnish has found out about the drive until now, and how to find out the rest.
private struct KnownSoFar: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        let steps = model.about.so_far.array, done = steps.filter { $0.done.bool }.count
        Part(title: done == steps.count ? "Burnish knows this drive" : "What Burnish knows about it: \(done) of \(steps.count)") {
            VStack(alignment: .leading, spacing: 13) {
                ForEach(Array(steps.enumerated()), id: \.offset) { _, step in row(step) }
            }
        }
    }

    private func row(_ step: JSON) -> some View {
        let isDone = step.done.bool, key = step.key.string ?? ""
        return HStack(alignment: .firstTextBaseline, spacing: 11) {
            Image(systemName: isDone ? "checkmark.circle.fill" : "circle").foregroundColor(isDone ? Ink.good : .secondary)
                .accessibilityLabel(isDone ? "Known" : "Not known yet")
            VStack(alignment: .leading, spacing: 2) {
                Text(step.title.string ?? "").fontWeight(.medium)
                Text(step.text.string ?? "").foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                if key == "slower" { slower } else if !isDone { action(key).padding(.top, 3) }
            }
        }
        .textSelection(.enabled)
    }

    /// What can be done about it with the disc that is in the drive now.
    @ViewBuilder private func action(_ key: String) -> some View {
        let knowsSpeeds = model.about.so_far[0].done.bool               // one button is enough
        if key == (knowsSpeeds ? "trials" : "speeds"), model.plan.disc?.auto.does.string == "set up" {
            Button("Get to know the drive…") {
                model.tab = .auto
                model.askToSetUp()
            }
            .disabled(model.running != nil)
        } else if key == "helps", model.canTellApart {
            Button("Compare on this disc…") {
                model.testPlan.triesSwitches = true
                model.tab = .tune
            }
            .disabled(model.running != nil)
        }
    }

    /// How far asking for less than the drive lists is, or a button for it if the disc in the drive will do.
    @ViewBuilder private var slower: some View {
        let shown = model.results[.drive] ?? Results()
        if model.isAskingForLess {
            HStack(spacing: 12) {
                ProgressView(value: min(max(shown.share, 0), 1)).frame(maxWidth: 120)
                Text(model.stopping ? "Stopping" : wentAt(shown)).foregroundStyle(.secondary)
            }
            .padding(.top, 3)
        } else {
            if model.job == .slower, let problem = shown.problem { Text(problem.sentence).foregroundColor(Ink.bad) }
            if model.canAskForLess {
                let erases = model.plan.disc?.slower.erases.bool ?? false
                Button(erases ? "Erase the disc and find out…" : "Find out with this disc") { model.askForLess() }.padding(.top, 3)
            }
        }
    }

    private func wentAt(_ shown: Results) -> String {
        if shown.stage == "erase" { return "Erasing the disc first" }
        guard let last = shown.asked.last, let asked = last.asked_x.double, let real = last.real_x.double else {
            return "With the laser on low"
        }
        return "Asked for \(asked.short)x, it went at \(((real * 10).rounded() / 10).short)x"
    }
}

/// The burn switches of the drive, with what each of them does, and when to have it on.
private struct BurnSwitches: View {
    @EnvironmentObject private var model: AppModel
    let items: [JSON]

    var body: some View {
        let last = model.results[.drive] ?? Results()
        let shown = model.job == .slower || last.record.test.string == "slower" ? Results() : last      // that is not about them
        Part(title: "For burning", text: "What you choose here goes for every disc. The drive forgets it when it loses power, so "
             + "Burnish sets it before each burn, and puts it back afterwards.") {
            VStack(alignment: .leading, spacing: 16) {
                ForEach(Array(items.enumerated()), id: \.offset) { _, item in SwitchRow(item: item) }
            }
            if items.contains(where: { !$0.sure.bool }) || !shown.tries.isEmpty { finding(shown) }
        }
    }

    /// Finding out which is which, and what that has shown.
    @ViewBuilder private func finding(_ shown: Results) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            if !shown.tries.isEmpty { TriesPlot(tries: shown.tries, names: model.switchNames) }
            if model.running == .drive, !model.isAskingForLess {
                HStack(spacing: 12) {
                    ProgressView(value: min(max(shown.share, 0), 1)).frame(maxWidth: 260)
                    Text(model.stopping ? "Stopping" : "Try \(shown.tries.count + 1), nothing is burned").foregroundStyle(.secondary)
                }
            } else {
                if let problem = shown.problem { Text(problem.sentence).foregroundColor(Ink.bad) }
                if let verdict = shown.record.verdict.title.string { Text(verdict + ".").fontWeight(.medium) }
                HStack(alignment: .firstTextBaseline, spacing: 12) {
                    Button(shown.record.verdict.exists ? "Find out again" : "Find out which is which") { model.tellApart() }
                        .disabled(!model.canTellApart)
                    Text(advice).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                }
            }
        }
        .padding(.top, 4)
    }

    private var advice: String {
        if model.canTellApart { return "Takes about five minutes. Nothing is burned, so this \(model.plan.kind) stays blank." }
        if model.disc != nil, model.plan.disc == nil {
            return model.plan.silence?.sentence ?? "Asking the drive about the disc"
        }
        return "Put in a blank DVD+R or DVD-R for this. It takes about five minutes, and the disc stays blank."
    }
}

/// One switch: its name, how sure that is, what it does, and when it is on.
private struct SwitchRow: View {
    @EnvironmentObject private var model: AppModel
    let item: JSON

    private struct Choice: Identifiable {
        let id: Int
        let name: String
        let wish: Bool?
    }

    var body: some View {
        HStack(alignment: .top, spacing: 24) {
            VStack(alignment: .leading, spacing: 3) {
                HStack(spacing: 6) {
                    Text(item.turns_off.string ?? item.name.string ?? "").fontWeight(.medium)
                    if item["is"].exists, item.sure.bool {
                        Image(systemName: "checkmark.seal.fill").foregroundColor(Ink.good).help("Burnish has seen that it is this one")
                            .accessibilityLabel("Confirmed")
                    }
                }
                Text(item.text.string ?? "").foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            }
            .textSelection(.enabled)
            Spacer(minLength: 0)
            Picker("When", selection: choice) { ForEach(choices) { Text($0.name).tag($0.id) } }
                .labelsHidden()
                .frame(width: 130)
                .disabled(model.running != nil)
        }
    }

    /// A switch that turns something off reads better the other way round.
    private var choices: [Choice] {
        let turnsOff = item.turns_off.exists
        return [Choice(id: 0, name: "Up to Auto", wish: nil), Choice(id: 1, name: "Always on", wish: !turnsOff),
                Choice(id: 2, name: turnsOff ? "Always off" : "Never on", wish: turnsOff)]
    }

    private var choice: Binding<Int> {
        let key = item.key.string ?? "", all = choices
        return Binding(get: { all.first { $0.wish == model.wish(for: key) }?.id ?? 0 },
                       set: { model.setWish(all[$0].wish, for: key) })
    }
}

/// The error score of each burn that tried the switches of the drive. Every switch has a line with those that had it on, and one
/// with those that did not. If the dots of the two are apart, it makes a difference.
struct TrialsPlot: View {
    let burns: [JSON]
    let names: [String: String]         // of the switches, by their keys

    var body: some View {
        let keys = self.keys
        Drawing { pen, size in draw(keys, pen, size) }
            .frame(height: 62 + 36 * CGFloat(keys.count))
            .background(Ink.screen)
            .clipShape(RoundedRectangle(cornerRadius: 8))
            .accessibilityElement(children: .ignore)
            .accessibilityLabel("Error score with each switch on and off")
            .accessibilityValue(keys.map { "\(name($0)): \(said($0, true)) with it, \(said($0, false)) without" }.joined(separator: ". "))
    }

    private var keys: [String] {
        var found: [String] = []
        for key in burns.flatMap({ on($0) }) where !found.contains(key) { found.append(key) }
        return found
    }

    private func on(_ burn: JSON) -> [String] { burn.switches.array.compactMap(\.string) }
    private func name(_ key: String) -> String { names[key] ?? key }

    private func scores(_ key: String, _ isOn: Bool) -> [Double] {
        burns.filter { on($0).contains(key) == isOn }.compactMap { $0.score.double }
    }

    private func said(_ key: String, _ isOn: Bool) -> String {
        scores(key, isOn).map { "\(Int($0.rounded()))" }.joined(separator: ", ")
    }

    private func draw(_ keys: [String], _ pen: Pen, _ size: CGSize) {
        let width = Double(size.width), left = 246.0, right = width - 26
        pen.write("Error score with each of them on and off", x: 14, y: 17.5, .left, Ink.label, size: 12, weight: .semibold)
        pen.write("full: on, empty: off", x: width - 14, y: 17.5, .right, size: 12)
        let highest = burns.compactMap { $0.score.double }.max() ?? 0, end = max(highest * 1.12, 1)
        let steps: [Double] = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000], step = steps.first { end / $0 <= 7 } ?? 1000
        let bottom = 36 + 36 * Double(keys.count)
        for n in 0...Int(end / step) {
            let x = left + Double(n) * step / end * (right - left)
            var line = Path()
            line.move(to: CGPoint(x: x, y: 34))
            line.addLine(to: CGPoint(x: x, y: bottom))
            pen.stroke(line, Ink.grid, width: 1)
            pen.write("\((Double(n) * step).short)", x: x, y: bottom + 12, .middle)
        }
        for (n, key) in keys.enumerated() {
            let y = 54 + 36 * Double(n)
            pen.write(name(key), x: 14, y: y, .left, Ink.label, size: 12)
            for isOn in [true, false] {
                for score in scores(key, isOn) {
                    let middle = y + (isOn ? -6.5 : 6.5)
                    let spot = Path(ellipseIn: CGRect(x: left + score / end * (right - left) - 4.5, y: middle - 4.5, width: 9, height: 9))
                    if isOn { pen.fill(spot, Ink.first) } else { pen.stroke(spot, Ink.tick, width: 1.5) }
                }
            }
        }
    }
}

/// How long the drive took to set its laser each time, with a line for each switch, and the fastest speed that it offered.
struct TriesPlot: View {
    let tries: [JSON]
    let names: [String: String]         // of the switches, by their keys

    private struct Line {
        let name: String
        let key: String?
    }

    var body: some View {
        let lines = self.lines
        Drawing { pen, size in draw(lines, pen, size) }
            .frame(height: 62 + 25 * CGFloat(lines.count))
            .background(Ink.screen)
            .clipShape(RoundedRectangle(cornerRadius: 8))
            .accessibilityElement(children: .ignore)
            .accessibilityLabel("How long the drive took to set its laser")
            .accessibilityValue(lines.map { "\($0.name): \(seconds(of: $0.key).map(\.short).joined(separator: ", "))" }
                .joined(separator: ". "))
    }

    private var lines: [Line] {
        let keys = Set(tries.compactMap { $0.switches[0].string }).sorted()
        return [Line(name: "Nothing on", key: nil)] + keys.map { Line(name: names[$0] ?? "Switch \($0.uppercased())", key: $0) }
    }

    private func tries(of key: String?) -> [JSON] { tries.filter { $0.switches[0].string == key } }
    private func seconds(of key: String?) -> [Double] { tries(of: key).compactMap { $0.laser_s.double } }

    private func draw(_ lines: [Line], _ pen: Pen, _ size: CGSize) {
        let width = Double(size.width), left = 158.0, right = width - 96
        pen.write("Time to set the laser", x: 14, y: 17.5, .left, Ink.label, size: 12, weight: .semibold)
        pen.write("fastest speed offered", x: width - 14, y: 17.5, .right, size: 12)
        let longest = tries.compactMap { $0.laser_s.double }.max() ?? 0, end = max(longest * 1.12, 1)
        let steps: [Double] = [0.2, 0.5, 1, 2, 5, 10, 20, 30, 60], step = steps.first { end / $0 <= 6 } ?? 60
        let bottom = 36 + 25 * Double(lines.count)
        for n in 0...Int(end / step) {
            let x = left + Double(n) * step / end * (right - left)
            var line = Path()
            line.move(to: CGPoint(x: x, y: 34))
            line.addLine(to: CGPoint(x: x, y: bottom))
            pen.stroke(line, Ink.grid, width: 1)
            pen.write("\((Double(n) * step).short) s", x: x, y: bottom + 12, .middle)
        }
        for (n, line) in lines.enumerated() {
            let y = 47 + 25 * Double(n), mine = tries(of: line.key), colour = line.key == nil ? Ink.tick : Ink.first
            pen.write(line.name, x: 14, y: y, .left, Ink.label, size: 12)
            for made in mine {
                guard let seconds = made.laser_s.double else { continue }
                let spot = CGRect(x: left + seconds / end * (right - left) - 4.5, y: y - 4.5, width: 9, height: 9)
                // The first one also gets the drive going, so it does not count
                if made.first.bool {
                    pen.stroke(Path(ellipseIn: spot), colour, width: 1.5)
                } else {
                    pen.fill(Path(ellipseIn: spot), colour)
                }
            }
            if let x = mine.last?.speeds.array.compactMap(\.double).max() {
                pen.write("\(x.short)x", x: width - 14, y: y, .right, Ink.label, size: 12)
            }
        }
    }
}

/// Settings that the drive itself keeps, which only some makers have.
private struct KeptByDrive: View {
    @EnvironmentObject private var model: AppModel
    let items: [JSON]

    var body: some View {
        Part(title: "Kept by the drive", text: "The drive remembers these itself, also for other programs and computers. Nobody has "
             + "tried them with Burnish on a real drive yet, so each change is read back to make sure.") {
            if items.isEmpty {
                Button("Eject to see them") { model.eject() }.disabled(model.running != nil || model.ejecting)
                    .help("The drive only tells these when no disc is in it")
            }
            VStack(alignment: .leading, spacing: 16) {
                ForEach(Array(items.enumerated()), id: \.offset) { _, item in row(item) }
            }
        }
    }

    private func row(_ item: JSON) -> some View {
        let key = item.key.string ?? "", now = item.now.string ?? ""
        let choice = Binding(get: { now }, set: { if $0 != now { model.change(key, to: $0) } })
        return HStack(alignment: .top, spacing: 24) {
            VStack(alignment: .leading, spacing: 3) {
                Text(item.name.string ?? "").fontWeight(.medium)
                Text(item.text.string ?? "").foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            }
            Spacer(minLength: 0)
            Picker(item.name.string ?? "", selection: choice) {
                ForEach(Array(item.choices.array.enumerated()), id: \.offset) { _, option in
                    Text(option[1].string ?? "").tag(option[0].string ?? "")
                }
            }
            .labelsHidden()
            .frame(width: 170)
            .disabled(model.running != nil || model.isAskingDrive)
        }
    }
}

/// What nobody can explain, and what its maker never published. This is where a new discovery would come from.
private struct Unexplained: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        let about = model.about, unknown = about.not_known.array.compactMap { $0.text.string }
        Part(title: "Not explained yet", text: said(unknown.count)) {
            if !unknown.isEmpty {
                VStack(alignment: .leading, spacing: 4) {
                    ForEach(Array(unknown.enumerated()), id: \.offset) { _, text in Text(text.sentence).monospacedDigit() }
                }
                .textSelection(.enabled)
            }
            if let features = about.not_published.string, let maker = about.made_by.string {
                Text("\(maker) drives also have \(features). Nobody has published how a program sets those, so Burnish cannot.")
                    .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            }
            if model.sharesResults != true, let file = about.file.string {
                Button("Share what this drive can do…") { model.share(file) }
                    .help("Adds it to the database, so that everyone with a drive like this knows it too. You see it before it is sent.")
            }
        }
    }

    private func said(_ count: Int) -> String {
        if count == 0 { return "Burnish has looked at every setting that the drive has, and knows what each of them is." }
        let what = count == 1 ? "this one is" : "these are", them = count == 1 ? "it" : "them"
        let they = count == 1 ? "it is" : "they are"
        return "Burnish has looked at every setting that the drive has. Its maker never said what \(what) for, so Burnish does "
            + "not touch \(them). Once \(they) in the shared database, somebody may work it out."
    }
}
