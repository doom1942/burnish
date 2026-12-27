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
        Window("Burnish", id: "main") { MainWindow().tint(Ink.accent) }
            .defaultSize(width: 1280, height: 800)
            .windowStyle(.hiddenTitleBar)
            .commands { Menus(model: model) }
    }
}

/// The menu bar. It has everything that both views have.
struct Menus: Commands {
    @ObservedObject var model: AppModel
    @Environment(\.openWindow) private var openWindow

    var body: some Commands {
        CommandGroup(replacing: .appInfo) {
            Button("About Burnish") { Help.about() }
            Button("Check for Updates…") { Updates.check() }
            Divider()
            if let account = model.account {
                Text("Signed In as \(account)")
                Toggle("Share Results Automatically", isOn: Binding(get: { model.sharesResults ?? false },
                                                                    set: { model.shareResults($0) }))
                Button("Sign Out…") { model.askToSignOut() }
            } else {
                Button("Sign In with GitHub…") {
                    openWindow(id: "main")
                    model.askToSignIn()
                }
            }
            Divider()
            Toggle("Keep Blank Discs Off the Desktop", isOn: Binding(get: { model.keepsOffBlankDiscs },
                                                                     set: { model.keepMacOffBlankDiscs($0) }))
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
        CommandGroup(before: .sidebar) {
            Toggle("Simple", isOn: Binding(get: { !model.isAdvanced }, set: { _ in model.turn(toAdvanced: false) }))
                .keyboardShortcut("1")
            Toggle("Advanced", isOn: Binding(get: { model.isAdvanced }, set: { _ in model.turn(toAdvanced: true) }))
                .keyboardShortcut("2")
            Divider()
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
                tool("Sectors", .sectors)
                tool("Disc Info", .info)
            }
            Section("PitBurn") {
                tool("Burn by Hand", .burn)
                Button("Erase…") { onDisc { model.askToErase() } }
                    .disabled(isBusy || !model.plan.target.erasable.bool)
                Button("Close…") { onDisc { model.askToClose() } }
                    .disabled(isBusy || !model.plan.target.is_open.bool)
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
            tool("Settings", .drive)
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
            Button("All Discs") { onDisc { model.turnToAllDiscs(true) } }.keyboardShortcut("0")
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

    /// Something with the disc in the drive, which the simple view shows, and Auto in the advanced one.
    private func onDisc(_ what: () -> Void) {
        openWindow(id: "main")
        model.tab = .auto
        what()
    }

    /// A screen of the advanced view.
    private func tool(_ name: String, _ tab: Tab) -> some View {
        Button(name) {
            openWindow(id: "main")
            model.show(tab)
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

    func applicationWillTerminate(_ notification: Notification) { AppModel.shared.end() }

    /// A running test is stopped first, so that it is saved and lets go of the drive.
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        guard AppModel.shared.mayQuit() else { return .terminateCancel }
        return AppModel.shared.stop { sender.reply(toApplicationShouldTerminate: true) } ? .terminateLater : .terminateNow
    }
}
