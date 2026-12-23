// Copyright 2026 Lance D'Souza
// Licensed under the Apache License, Version 2.0. See LICENSE.
// SPDX-License-Identifier: Apache-2.0

import AppKit
import SwiftUI

@main
struct PitToolsApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var delegate
    @StateObject private var model = AppModel.shared

    var body: some Scene {
        Window("Pit Tools", id: "main") {
            RootView()
                .environmentObject(model)
                .tint(Ink.accent)
                .frame(minWidth: 1120, minHeight: 660)
        }
        .defaultSize(width: 1180, height: 780)
        .windowToolbarStyle(.unified(showsTitle: false))
        .commands {
            CommandGroup(replacing: .appInfo) {
                Button("About Pit Tools") { Help.about() }
                Button("Check for Updates…") { Updates.check() }
            }
            CommandGroup(replacing: .help) {
                Button("Pit Tools Help") { NSWorkspace.shared.open(Help.home) }
                Button("Report This Drive…") { Help.reportDrive() }
                Button("Report a Problem…") { Help.reportProblem() }
            }
            CommandGroup(replacing: .newItem) {
                Button("Open Result…") { model.chooseFile() }
                    .keyboardShortcut("o")
                    .disabled(model.running != nil)
            }
            CommandMenu("Test") {
                Button(model.tab == .burn ? "Burn…" : "Start") { model.start() }
                    .keyboardShortcut("r")
                    .disabled(!model.canStart)
                Button("Stop") { model.stop() }
                    .keyboardShortcut(".")
                    .disabled(!model.canStop)
                Button("Look for Drives") { model.refresh() }
                    .disabled(model.running != nil)
                Divider()
                ForEach(Array(Tab.allCases.enumerated()), id: \.element) { i, tab in
                    Button(tab.rawValue) { model.tab = tab }
                        .keyboardShortcut(KeyEquivalent(Character(String(i + 1))))
                }
            }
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
