// Copyright 2026 Lance D'Souza
// Licensed under the Apache License, Version 2.0. See LICENSE.
// SPDX-License-Identifier: Apache-2.0

import AppKit
import SwiftUI

@main
struct BurnishApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var delegate
    @StateObject private var model = AppModel.shared

    var body: some Scene {
        Window("Burnish", id: "disc") {
            DiscWindow()
                .environmentObject(model)
                .tint(Ink.accent)
                .frame(minWidth: 1000, minHeight: 640)
        }
        .defaultSize(width: 1280, height: 800)
        .windowStyle(.hiddenTitleBar)
        .commands { Menus(model: model) }

        Window("Tools", id: "tools") {
            ToolWindow()
                .environmentObject(model)
                .tint(Ink.accent)
                .frame(minWidth: 940, minHeight: 660)
        }
        .defaultSize(width: 1120, height: 780)
        .commandsRemoved()
    }
}

/// The menu bar. What is not about the disc in the window is only here.
struct Menus: Commands {
    @ObservedObject var model: AppModel
    @Environment(\.openWindow) private var openWindow

    var body: some Commands {
        CommandGroup(replacing: .appInfo) {
            Button("About Burnish") { Help.about() }
            Button("Check for Updates…") { Updates.check() }
        }
        CommandGroup(replacing: .newItem) {
            Button("Choose What to Burn…") { onDisc { model.choose() } }
                .keyboardShortcut("o")
                .disabled(isBusy)
            Button("Open Result…") { model.chooseFile() }
                .keyboardShortcut("o", modifiers: [.command, .shift])
                .disabled(isBusy)
            Button("Save Picture…") { model.savePicture() }
        }
        CommandMenu("Disc") {
            Group {
                Button("Count the Errors") { onDisc { model.countErrors() } }.keyboardShortcut("r")
                Button("Compare with an Image…") { onDisc { model.chooseToCompare() } }
                Button("Copy to an Image…") { onDisc { model.askWhereToCopy() } }
                Button("Copy to a New Disc") { onDisc { model.copyToAnotherDisc() } }
            }
            .disabled(isBusy || model.disc == nil)
            Section("PitGlyph") {
                tool("Disc Quality", .quality)
                tool("Surface", .surface)
                tool("Read Speed", .benchmark)
                tool("Disc Info", .info)
            }
            Section("PitBurn") {
                tool("Burn by Hand", .burn)
                Button("Erase…") { onDisc { model.askToErase() } }
                    .disabled(isBusy || !model.plan.target.erasable.bool)
            }
            Divider()
            Button("Stop") { model.stop() }
                .keyboardShortcut(".")
                .disabled(!model.canStop)
            Button("Eject") { model.takeOut() }
                .keyboardShortcut("e")
                .disabled(isBusy || model.drives.isEmpty || model.ejecting)
        }
        CommandMenu("Drive") {
            Picker("Drive", selection: $model.driveID) {
                if model.drives.isEmpty { Text("No Drive Connected").tag("") }
                ForEach(model.drives) { Text($0.name).tag($0.id) }
            }
            .pickerStyle(.inline)
            .labelsHidden()
            .disabled(isBusy || model.drives.isEmpty)
            Button("Look for Drives") { model.refresh() }.disabled(isBusy)
            Divider()
            Button("Get to Know It…") { onDisc { model.askToSetUp() } }
                .disabled(isBusy || model.plan.disc?.auto.does.string != "set up")
            tool("Drive Check", .check)
            Section("PitForge") {
                tool("Test Burn", .tune)
                tool("Warm-up Test", .warmth)
                tool("Best Settings", .learned)
                if model.makesStrategies { tool("AutoStrategy", .strategies) }
                tool("Disc Database", .database)
            }
        }
        CommandGroup(before: .windowList) {
            Button("All Discs") {
                onDisc {
                    model.old = nil
                    model.showsAll = true
                    model.reloadDiscs()
                }
            }
            .keyboardShortcut("0")
            tool("Results", .saved)
            Divider()
        }
        CommandGroup(replacing: .help) {
            Button("Burnish Help") { NSWorkspace.shared.open(Help.home) }
            Button("Report This Drive…") { Help.reportDrive() }
            Button("Report a Problem…") { Help.reportProblem() }
        }
    }

    private var isBusy: Bool { model.running != nil }

    /// Something that happens in the window with the disc.
    private func onDisc(_ what: () -> Void) {
        openWindow(id: "disc")
        what()
    }

    /// One that has the other window.
    private func tool(_ name: String, _ tab: Tab) -> some View {
        Button(name) {
            model.tab = tab
            openWindow(id: "tools")
        }
    }
}

final class AppDelegate: NSObject, NSApplicationDelegate {
    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.activate(ignoringOtherApps: true)
        AppModel.shared.begin()
        Tour.beginIfAsked()
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    /// A running test is stopped first, so that it is saved and lets go of the drive.
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        guard AppModel.shared.mayQuit() else { return .terminateCancel }
        return AppModel.shared.stop { sender.reply(toApplicationShouldTerminate: true) } ? .terminateLater : .terminateNow
    }
}
