// Copyright 2026 Lance D'Souza
// Licensed under the Apache License, Version 2.0. See LICENSE.
// SPDX-License-Identifier: Apache-2.0

import AppKit
import SwiftUI

extension AppModel {
    /// Whether the chosen drive is one of the Plextors that make write strategies of their own.
    var makesStrategies: Bool { drive?.makesStrategies ?? false }

    /// Asks the drive for its strategies, after changing something about them if that is wanted.
    func askForStrategies(_ changes: [String] = [], saying what: String = "Asking the drive for its strategies") {
        guard running == nil, makesStrategies else { return }
        let before = results[.strategies]?.strategies ?? JSON(nil)
        launch(.strategies, ["strategies", driveID, "--unmount"] + changes, saying: what)
        results[.strategies]?.strategies = before           // so that the list stays where it is
    }

    func askToMakeStrategy() {
        let alert = NSAlert()
        alert.messageText = "Make a strategy for the disc in the drive?"
        alert.informativeText = "It has to be a blank DVD+R or DVD-R. The quick way only simulates writing, so the disc stays blank, "
            + "but it can come to a slow one. The full way writes on the disc and uses it up."
        alert.addButton(withTitle: "Quick")
        alert.addButton(withTitle: "Full")
        alert.addButton(withTitle: "Cancel")
        makeDeliberate(alert.buttons[1])
        let answer = alert.runModal()
        guard answer != .alertThirdButtonReturn else { return }
        askForStrategies(["--create", answer == .alertFirstButtonReturn ? "quick" : "full", "--yes"], saying: "Making a strategy")
    }

    func askToDeleteStrategy(_ strategy: JSON) {
        guard let number = strategy.number.int else { return }
        let alert = NSAlert()
        alert.messageText = "Delete the strategy for \(strategy.disc.string ?? "") \(strategy.code.string ?? "")?"
        alert.informativeText = "The drive then burns such discs as its firmware says, or makes a new one."
        alert.addButton(withTitle: "Delete")
        alert.addButton(withTitle: "Cancel")
        makeDeliberate(alert.buttons[0])
        if alert.runModal() == .alertFirstButtonReturn {
            askForStrategies(["--delete", String(number), "--yes"], saying: "Deleting a strategy")
        }
    }
}

/// What a Plextor calls AutoStrategy: the write strategies that it has worked out by itself.
struct StrategiesView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        let shown = model.results[.strategies] ?? Results()
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                Text("A write strategy is the shape of the laser’s pulses for one kind of disc. Your drive has many in its firmware. "
                     + "It can also work out its own by trying them on a disc, and keep up to 31 of those.")
                    .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                if let problem = shown.problem { Text(problem.sentence).foregroundColor(Ink.bad) }
                if model.running == .strategies {
                    HStack(spacing: 10) {
                        ProgressView().controlSize(.small)
                        Text(shown.stage == "strategy" ? "Making a strategy" : "Asking the drive").foregroundStyle(.secondary)
                    }
                }
                if shown.strategies.exists {
                    mode(shown.strategies)
                    list(shown.strategies.strategies.array)
                    if shown.strategies.on_request.bool {
                        Button("Make one for this disc…") { model.askToMakeStrategy() }
                    } else {
                        Text("This drive only makes them by itself, once it has burned a disc that it does not know a few times.")
                    }
                } else if model.running == nil {
                    Button("Show the drive’s strategies") { model.askForStrategies() }.disabled(!model.canStart)
                }
                Text("Nobody has tried this on a real drive with Burnish yet. The commands are the ones that QPxTool sends.")
                    .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            }
            .disabled(model.running != nil)
            .frame(maxWidth: 760, alignment: .leading)
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(24)
        }
    }

    private func mode(_ told: JSON) -> some View {
        let now = told.mode.string ?? "", known = told.modes.array.compactMap { $0[0].string }
        let mode = Binding(get: { now },
                           set: { model.askForStrategies(["--mode", $0], saying: "Changing how the drive uses its strategies") })
        return HStack(alignment: .firstTextBaseline, spacing: 12) {
            Picker("Mode", selection: mode) {
                ForEach(known, id: \.self) { Text($0.prefix(1).uppercased() + $0.dropFirst()).tag($0) }
            }
            .fixedSize()
            Text("The drive \(told.modes.array.first { $0[0].string == now }?[1].string ?? "").").foregroundStyle(.secondary)
        }
    }

    @ViewBuilder private func list(_ strategies: [JSON]) -> some View {
        if strategies.isEmpty {
            Text("It has made none so far.")
        } else {
            Grid(alignment: .leading, horizontalSpacing: 22, verticalSpacing: 9) {
                GridRow {
                    ForEach(["Use", "Disc", "Maker’s code", "Speed", "Used", ""], id: \.self) { Text($0).foregroundStyle(.secondary) }
                }
                ForEach(Array(strategies.enumerated()), id: \.offset) { _, strategy in
                    GridRow {
                        Toggle("Use", isOn: uses(strategy)).labelsHidden()
                        Text(strategy.disc.string ?? "")
                        Text(strategy.code.string ?? "").textSelection(.enabled)
                        Text(strategy.x.double.map { "\($0.short)x" } ?? "")
                        Text(strategy.used.int.map { $0 == 1 ? "once" : "\($0) times" } ?? "")
                        Button("Delete…") { model.askToDeleteStrategy(strategy) }
                    }
                }
            }
            .monospacedDigit()
        }
    }

    private func uses(_ strategy: JSON) -> Binding<Bool> {
        Binding(get: { strategy.on.bool }, set: { on in
            guard let number = strategy.number.int else { return }
            model.askForStrategies([on ? "--on" : "--off", String(number)], saying: "Turning a strategy \(on ? "on" : "off")")
        })
    }
}
