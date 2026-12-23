// Copyright 2026 Lance D'Souza
// Licensed under the Apache License, Version 2.0. See LICENSE.
// SPDX-License-Identifier: Apache-2.0

import Foundation

/// A JSON value that is safe to dig into. Anything missing is simply empty.
@dynamicMemberLookup
struct JSON {
    let raw: Any?

    init(_ raw: Any?) {
        self.raw = raw is NSNull ? nil : raw
    }

    subscript(key: String) -> JSON { JSON((raw as? [String: Any])?[key]) }
    subscript(dynamicMember key: String) -> JSON { self[key] }
    subscript(index: Int) -> JSON {
        guard let list = raw as? [Any], list.indices.contains(index) else { return JSON(nil) }
        return JSON(list[index])
    }

    var exists: Bool { raw != nil }
    var string: String? { raw as? String }
    var double: Double? { (raw as? NSNumber)?.doubleValue }
    var int: Int? { (raw as? NSNumber)?.intValue }
    var bool: Bool { (raw as? NSNumber)?.boolValue ?? false }
    var array: [JSON] { (raw as? [Any] ?? []).map { JSON($0) } }
}

/// The command line tool inside the app. All burning, reading and judging happens
/// there. docs/ARCHITECTURE.md describes the events it prints.
enum Core {
    static let script = Bundle.main.bundleURL.appendingPathComponent("Contents/Resources/core/burnish.py")
    static let helper = Bundle.main.bundleURL.appendingPathComponent("Contents/MacOS/macscsi")

    /// Where the self-check works. Nil unless it is running.
    static let tour = ProcessInfo.processInfo.environment["BURNISH_TOUR"].map { URL(fileURLWithPath: $0, isDirectory: true) }

    /// Where choices are kept. The self-check always starts with the usual ones.
    static let defaults: UserDefaults? = tour == nil ? .standard : nil

    /// Where results are saved. The self-check keeps its own away from real ones.
    static let folder: URL = {
        let support = tour ?? FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        let folder = support.appendingPathComponent(tour == nil ? "Burnish/Results" : "results", isDirectory: true)
        try? FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        for old in ["PitGlyph/Scans", "Pit Tools/Results"] {
            bring(from: support.appendingPathComponent(old, isDirectory: true), to: folder)
        }
        return folder
    }()

    /// The app was called PitGlyph until version 0.8.0, and Pit Tools until 0.10.0. Its results
    /// come along, and if a copy of it is still used, so do later ones. Nothing is ever replaced.
    static func bring(from old: URL, to folder: URL) {
        let files = FileManager.default
        for name in (try? files.contentsOfDirectory(atPath: old.path)) ?? [] {
            try? files.moveItem(at: old.appendingPathComponent(name), to: folder.appendingPathComponent(name))
        }
        rmdir(old.path)                                         // both of these only work on empty folders
        rmdir(old.deletingLastPathComponent().path)
    }

    /// The downloaded app carries its own Python. One built with "make app" uses
    /// whichever is on this Mac. /usr/bin/python3 is left out on purpose: without
    /// Apple's tools installed, running it only opens a dialogue.
    static let python: String? = [
        ProcessInfo.processInfo.environment["BURNISH_PYTHON"],
        Bundle.main.bundleURL.appendingPathComponent("Contents/Resources/python/bin/python3").path,
        "/Library/Developer/CommandLineTools/usr/bin/python3",
        "/Applications/Xcode.app/Contents/Developer/usr/bin/python3",
        "/opt/homebrew/bin/python3",
        "/usr/local/bin/python3",
        "/opt/local/bin/python3",
        "/Library/Frameworks/Python.framework/Versions/Current/bin/python3",
    ].compactMap { $0 }.first { FileManager.default.isExecutableFile(atPath: $0) }

    static let environment: [String: String] = {
        var all = ProcessInfo.processInfo.environment
        all["MACSCSI"] = all["MACSCSI"] ?? helper.path
        all["BURNISH_RESULTS"] = folder.path           // where burns look for what test burns have shown
        all["PATH"] = (all["PATH"] ?? "/usr/bin:/bin:/usr/sbin:/sbin")
            + ":/opt/homebrew/bin:/usr/local/bin:/opt/local/bin"
        return all
    }()

    struct NoPython: LocalizedError {
        var errorDescription: String? {
            "Burnish needs Python 3, which comes with Apple's Command Line Tools. "
                + "To install them, run this in Terminal: xcode-select --install"
        }
    }
}

/// One run of the tool. Everything is called back on the main queue.
final class Run {
    private let process = Process()

    init(_ arguments: [String], onEvent: @escaping (JSON) -> Void,
         onEnd: @escaping (_ code: Int32, _ errors: String) -> Void) throws {
        guard let python = Core.python else { throw Core.NoPython() }
        let output = Pipe(), errors = Pipe()
        process.executableURL = URL(fileURLWithPath: python)
        // Apart from other Pythons on this Mac (-E -s), and without writing into the signed app (-B)
        process.arguments = ["-E", "-s", "-B", Core.script.path] + arguments + ["--events"]
        process.environment = Core.environment
        process.currentDirectoryURL = Core.folder
        process.standardInput = FileHandle.nullDevice
        process.standardOutput = output
        process.standardError = errors
        try process.run()
        let process = self.process
        DispatchQueue.global(qos: .userInitiated).async {
            var pending = Data()
            while true {
                let chunk = output.fileHandleForReading.availableData
                if chunk.isEmpty { break }
                pending.append(chunk)
                var events: [JSON] = []
                while let end = pending.firstIndex(of: 10) {
                    let line = Data(pending[pending.startIndex..<end])
                    pending.removeSubrange(pending.startIndex...end)
                    if let value = try? JSONSerialization.jsonObject(with: line) {
                        events.append(JSON(value))
                    }
                }
                DispatchQueue.main.async { events.forEach(onEvent) }
            }
            let text = String(decoding: errors.fileHandleForReading.readDataToEndOfFile(), as: UTF8.self)
            process.waitUntilExit()
            DispatchQueue.main.async { onEnd(process.terminationStatus, text) }
        }
    }

    /// Ends a test early. The tool saves what it has and says so.
    func stop() {
        if process.isRunning { process.interrupt() }
    }
}
