// Copyright 2026 Lance D'Souza
// Licensed under the Apache License, Version 2.0. See LICENSE.
// SPDX-License-Identifier: Apache-2.0

import AppKit
import SwiftUI

extension AppModel {
    /// Shows what is in a sector of the disc. A mounted disc stays mounted, if macOS lets others read it.
    func readSector(_ number: Int) {
        guard running == nil, disc != nil, !isReadingSector else { return }
        sector = max(0, number)
        isReadingSector = true
        readSectors(["sector", driveID, String(sector), "--files"], isMounted: drive?.mountedAt != nil)
    }

    private func readSectors(_ arguments: [String], isMounted: Bool) {
        var problem: String?
        quietly(arguments + (isMounted ? ["--via", "raw"] : ["--unmount"]), onEvent: { [weak self] event in
            if event.event.string == "sectors" { self?.sectors = event }
            if event.event.string == "error" { problem = event.message.string }
        }, onEnd: { [weak self] in
            guard let self else { return }
            if problem != nil, isMounted { return self.readSectors(arguments, isMounted: false) }
            self.isReadingSector = false
            self.sectorProblem = problem
        })
    }

    /// Keeps the bytes of some sectors in a file, from the one that is shown on.
    func askWhereToSaveSectors() {
        guard running == nil, sectors.exists else { return }
        let first = sectors.first.int ?? 0, panel = NSSavePanel()
        let count = NSTextField(string: "1"), label = NSTextField(labelWithString: "How many sectors:")
        count.frame.size.width = 70
        let row = NSStackView(views: [label, count])
        row.edgeInsets = NSEdgeInsets(top: 10, left: 20, bottom: 10, right: 20)
        row.frame.size = row.fittingSize
        panel.accessoryView = row
        panel.message = "Where should the bytes from sector \(first.formatted()) on go?"
        panel.nameFieldStringValue = "Sector \(first).bin"
        guard panel.runModal() == .OK, let url = panel.url else { return }
        let wanted = min(max(count.integerValue, 1), 1024)
        quietly(["sector", driveID, String(first), "--count", String(wanted), "--out", url.path]
                + (drive?.mountedAt == nil ? ["--unmount"] : ["--via", "raw"])) { [weak self] event in
            if event.event.string == "log" { self?.say(event.text.string ?? "") }
            if event.event.string == "error" { self?.say((event.message.string ?? "").sentence) }
        }
    }
}

/// What is in a sector, byte by byte, and which file it belongs to.
struct SectorsView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        VStack(spacing: 0) {
            bar.padding(12)
            Divider()
            ScrollView {
                VStack(alignment: .leading, spacing: 14) { content }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(EdgeInsets(top: 16, leading: 24, bottom: 24, trailing: 24))
            }
        }
        .onAppear { if !model.sectors.exists { model.readSector(model.sector) } }
        .onChange(of: model.sectors.exists) { exists in if !exists { model.readSector(model.sector) } }     // another disc
    }

    private var bar: some View {
        HStack(spacing: 8) {
            Button { model.readSector(model.sector - 1) } label: { Image(systemName: "chevron.left") }
                .disabled(isBusy || model.sector <= 0)
                .accessibilityLabel("The sector before it")
            TextField("Sector", value: $model.sector, format: .number)
                .textFieldStyle(.roundedBorder)
                .monospacedDigit()
                .multilineTextAlignment(.trailing)
                .frame(width: 110)
                .onSubmit { model.readSector(model.sector) }
            Button { model.readSector(model.sector + 1) } label: { Image(systemName: "chevron.right") }
                .disabled(isBusy || model.sector >= last)
                .accessibilityLabel("The sector after it")
            Button("Show") { model.readSector(model.sector) }.disabled(isBusy)
            if model.sectors.exists { Text("of 0 to \(last.formatted())").foregroundStyle(.secondary).monospacedDigit() }
            Spacer()
            Button("Save…") { model.askWhereToSaveSectors() }.disabled(isBusy || !model.sectors.exists)
                .help("Saves the bytes of this sector, or of up to 1,024 from here on, in a file")
        }
    }

    private var isBusy: Bool { model.running != nil || model.disc == nil || model.isReadingSector }
    private var last: Int { model.sectors.last.int ?? Int.max }

    @ViewBuilder private var content: some View {
        if model.disc == nil {
            Text("Put in a disc with something on it.").foregroundStyle(.secondary)
        } else if let problem = model.sectorProblem {
            Text(problem.sentence).foregroundColor(Ink.bad).textSelection(.enabled)
        } else if model.sectors.exists {
            Text(place).fixedSize(horizontal: false, vertical: true)
            Text(model.sectors.lines.array.compactMap(\.string).joined(separator: "\n"))
                .font(.system(size: 12, design: .monospaced))
                .lineSpacing(2)
                .textSelection(.enabled)
                .fixedSize()
        } else {
            Text(model.isReadingSector ? "Reading it" : "Press Show to look at this sector.").foregroundStyle(.secondary)
        }
    }

    /// "Sector 16, 2,048 bytes. It belongs to /VIDEO_TS/VTS_01_1.VOB, 12 MB from the start of that file."
    private var place: String {
        let told = model.sectors, file = told.file, size = told.size.int ?? 2048
        let name = "Sector \((told.first.int ?? 0).formatted()), \(size.formatted()) bytes."
        guard let path = file.path.string, let from = file["at"].double else { return "\(name) It does not belong to a file." }
        let far = from < 1e6 ? "\(Int(from).formatted()) bytes" : "\((from / 1e6).formatted(.number.precision(.fractionLength(1)))) MB"
        return from == 0 ? "\(name) The file \(path) starts here." : "\(name) It belongs to \(path), \(far) from the start of that file."
    }
}
