// Copyright 2026 Lance D'Souza
// Licensed under the Apache License, Version 2.0. See LICENSE.
// SPDX-License-Identifier: Apache-2.0

import AppKit

/// The Help menu. Reports open a form on GitHub, already filled in, and nothing
/// is sent until the person sends it there.
enum Help {
    static let home = URL(string: "https://github.com/doom1942/pitglyph")!
    static let version = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "unknown"

    static var mac: String {
        var system = utsname()
        uname(&system)
        let machine = withUnsafeBytes(of: &system.machine) { String(decoding: $0.prefix { $0 != 0 }, as: UTF8.self) }
        let version = ProcessInfo.processInfo.operatingSystemVersion
        return "macOS \(version.majorVersion).\(version.minorVersion).\(version.patchVersion), "
            + (machine == "x86_64" ? "Intel" : "Apple Silicon")
    }

    static func about() {
        let credits = NSMutableAttributedString(
            string: "Tests optical drives and discs.\n",
            attributes: [.font: NSFont.systemFont(ofSize: 11), .foregroundColor: NSColor.labelColor])
        credits.append(NSAttributedString(
            string: "github.com/doom1942/pitglyph",
            attributes: [.font: NSFont.systemFont(ofSize: 11), .link: home]))
        credits.setAlignment(.center, range: NSRange(location: 0, length: credits.length))
        NSApp.activate(ignoringOtherApps: true)
        NSApp.orderFrontStandardAboutPanel(options: [.credits: credits, .version: ""])
    }

    static func reportProblem() {
        open(form("bug.yml", ["version": version, "mac": mac, "log": log()]))
    }

    static func reportDrive() {
        guard let report = driveReport() else {
            let alert = NSAlert()
            alert.messageText = "Read a disc first"
            alert.informativeText = "Press Start on Disc info, and on Disc quality if you can. "
                + "The report is then filled in with what your drive said."
            alert.runModal()
            return
        }
        open(report)
    }

    /// The drive report form, filled in with what the tests found. Nil before Disc info has run.
    static func driveReport() -> URL? {
        let model = AppModel.shared
        guard let info = model.results[.info]?.info, info.drive.exists else { return nil }
        let drive = info.drive
        var lines = ["Disc: " + [info.disc.type.string, info.disc.manufacturer_code.string].compactMap { $0 }.joined(separator: ", ")]
        for tab in [Tab.quality, .benchmark, .surface] {
            guard let shown = model.results[tab] else { continue }
            let record = shown.record
            let result = shown.unsupported ?? shown.problem
                ?? [record.grade.grade.string, record.grade.reason.string, record.verdict.title.string,
                    record.verdict.reason.string, record.summary.string, record.speed.text.string]
                    .compactMap { $0 }.joined(separator: ". ").replacingOccurrences(of: "..", with: ".")
            if !result.isEmpty { lines.append("\(tab.rawValue): \(result)") }
        }
        let driver = model.results[.quality]?.record.driver.string
        return form("drive.yml", [
            "title": "Drive report: " + [drive.vendor.string, drive.product.string].compactMap { $0 }.joined(separator: " "),
            "drive": [drive.vendor.string, drive.product.string].compactMap { $0 }.joined(separator: " "),
            "firmware": drive.revision.string ?? "",
            "connection": model.drives.first { $0.id == model.driveID }?.connection ?? "",
            "version": version,
            "mac": mac,
            "counts": driver.map { "Yes (\($0))" } ?? (model.results[.quality]?.unsupported == nil ? "Not tried" : "No"),
            "results": lines.joined(separator: "\n"),
        ])
    }

    /// The last lines of the log, without the names of discs or folders in them.
    private static func log() -> String {
        AppModel.shared.log.suffix(25).map(\.text).filter { !$0.contains("/") }.joined(separator: "\n")
    }

    private static func form(_ template: String, _ fields: [String: String]) -> URL {
        var address = URLComponents(url: home.appendingPathComponent("issues/new"), resolvingAgainstBaseURL: false)!
        address.queryItems = [URLQueryItem(name: "template", value: template)]
            + fields.sorted { $0.key < $1.key }.map { URLQueryItem(name: $0.key, value: $0.value) }
        return address.url ?? home
    }

    private static func open(_ url: URL) {
        NSWorkspace.shared.open(url)
    }
}

/// Looks for a newer release. Only when asked: the app never goes online by itself.
@MainActor
enum Updates {
    static func check() {
        Task {
            let alert = NSAlert()
            do {
                let address = URL(string: "https://api.github.com/repos/doom1942/pitglyph/releases/latest")!
                let (data, _) = try await URLSession.shared.data(from: address)
                let release = JSON(try JSONSerialization.jsonObject(with: data))
                guard let tag = release.tag_name.string else { throw URLError(.badServerResponse) }
                let newest = tag.hasPrefix("v") ? String(tag.dropFirst()) : tag
                if newest.compare(Help.version, options: .numeric) == .orderedDescending {
                    alert.messageText = "PitGlyph \(newest) is available"
                    alert.informativeText = "You have \(Help.version)."
                    alert.addButton(withTitle: "Show the Download")
                    alert.addButton(withTitle: "Not Now")
                    if alert.runModal() == .alertFirstButtonReturn {
                        NSWorkspace.shared.open(Help.home.appendingPathComponent("releases/latest"))
                    }
                    return
                }
                alert.messageText = "PitGlyph is up to date"
                alert.informativeText = "\(Help.version) is the newest version."
            } catch {
                alert.messageText = "Could not check for updates"
                alert.informativeText = error.localizedDescription
            }
            alert.runModal()
        }
    }
}
