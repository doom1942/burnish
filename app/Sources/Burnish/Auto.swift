// Copyright 2026 Lance D'Souza
// Licensed under the Apache License, Version 2.0. See LICENSE.
// SPDX-License-Identifier: Apache-2.0

import AppKit

/// What the window with the disc has Burnish do. The tool decides how.
extension AppModel {
    // MARK: what goes on the disc

    /// Whether anything has been chosen to burn.
    var hasContents: Bool { plan.source == .image ? plan.image != nil : !plan.files.isEmpty }

    /// What people call it: the image without its ending, or the name of the disc.
    var whatToBurn: String {
        if plan.source == .image { return plan.image?.deletingPathExtension().lastPathComponent ?? "" }
        return plan.ownName ?? plan.about.label.string ?? plan.files.first?.lastPathComponent ?? ""
    }

    /// Whether this drive has been set up with a rewritable disc, or tested in another way that says as much.
    var isSetUp: Bool { saved.contains { ["tune", "warmth"].contains($0.test) && $0.drive == drive?.fullName } }

    var canBurnByItself: Bool {
        plan.about.exists && plan.problem == nil && !plan.isReading && !plan.isLooking && !plan.target.problem.exists && !plan.isTooBig
    }

    /// An image on its own is burned as it is. Everything else becomes a disc of files.
    func putOnDisc(_ urls: [URL]) -> Bool {
        let urls = urls.filter(\.isFileURL)
        guard running == nil, !urls.isEmpty else { return false }
        old = nil
        showsAll = false
        if job != nil { forgetJob() }
        if urls.count == 1, plan.source == .image || plan.files.isEmpty, Self.isImage(urls[0]) {
            useBurnImage(urls[0])
        } else {
            addToBurn(urls)
        }
        return true
    }

    func choose() {
        let panel = NSOpenPanel()
        panel.message = "Choose a disc image, or files and folders"
        panel.canChooseDirectories = true
        panel.allowsMultipleSelection = true
        if panel.runModal() == .OK { _ = putOnDisc(panel.urls) }
    }

    func clearContents() {
        if let image = plan.image, image.path.hasPrefix(Self.copies.path) { try? FileManager.default.removeItem(at: Self.copies) }
        plan.source = .image
        plan.image = nil
        plan.files = []
        plan.name = ""
        plan.forgetContents()
    }

    // MARK: burning

    /// Asks first if there is something on the disc. A blank one is there to be burned.
    func askToBurnByItself() {
        guard canBurnByItself else { return }
        guard plan.mayLose else { return burnByItself(erasing: false) }
        if mayReplace("Burn “\(whatToBurn)” over it?", button: plan.target.erases_first.bool ? "Erase and Burn" : "Burn") {
            burnByItself(erasing: true)
        }
    }

    func burnByItself(erasing: Bool, _ more: [String] = []) {
        guard let contents = contents() else { return }
        launch(.burn, ["auto", driveID] + contents + ["--yes", "--unmount", "--out-dir", Core.folder.path]
               + (erasing ? ["--erase"] : []) + wishesForAuto + more, saying: "Burn started", for: .burn)
    }

    /// The same again on another disc.
    func burnAnother() {
        forgetJob(keepingContents: true)
        eject()
    }

    func askToSetUp() {
        guard plan.mayLose else { return setUp(erasing: false) }
        if mayReplace("Use this \(plan.kind) to get to know your drive?", button: "Start") { setUp(erasing: true) }
    }

    /// The self-check has little time, so there each of the short burns is even shorter.
    func setUp(erasing: Bool) {
        let more = (erasing ? ["--erase"] : []) + (Core.tour == nil ? [] : ["--mb", "150"])
        launch(.tune, ["auto", driveID, "--yes", "--unmount", "--out-dir", Core.folder.path] + more,
               saying: "Burnish gets to know the drive", for: .setUp)
    }

    private func mayReplace(_ question: String, button: String) -> Bool {
        let alert = NSAlert()
        alert.messageText = question
        alert.informativeText = plan.target.exists ? "Everything on the disc will be lost."
            : "Burnish could not see what is on the disc. If it can be erased, everything on it will be lost."
        alert.addButton(withTitle: button)
        alert.addButton(withTitle: "Cancel")
        makeDeliberate(alert.buttons[0])
        return alert.runModal() == .alertFirstButtonReturn
    }

    // MARK: a disc that is already burned

    func countErrors() {
        launch(.quality, ["quality", driveID, "--quick", "--unmount", "--out-dir", Core.folder.path],
               saying: "Counting the errors", for: .count)
    }

    func chooseToCompare() {
        let panel = NSOpenPanel()
        panel.message = "Choose the image that should be on this disc"
        if panel.runModal() == .OK, let url = panel.url { compare(with: url) }
    }

    func compare(with image: URL) {
        self.image = image
        launch(.compare, ["verify", driveID, image.path, "--unmount", "--out-dir", Core.folder.path], saying: "Comparison started",
               for: .compare)
    }

    /// Where a disc goes on its way to another one.
    static let copies = FileManager.default.temporaryDirectory.appendingPathComponent("Burnish copies", isDirectory: true)

    /// Copies the disc to the Mac, and then asks for a blank one.
    func copyToAnotherDisc() {
        try? FileManager.default.removeItem(at: Self.copies)
        try? FileManager.default.createDirectory(at: Self.copies, withIntermediateDirectories: true)
        let name = (discName ?? "Copy of a disc").replacingOccurrences(of: "/", with: "-")
        copy(to: Self.copies.appendingPathComponent(name + ".iso"), for: .copyOver)
    }

    /// The copy is on the Mac, so the next disc can come.
    func goOnWithCopy(_ image: URL) {
        forgetJob(keepingContents: true)
        useBurnImage(image)
        eject()
    }

    // MARK: the result

    /// Back to what can be done with the disc in the drive.
    func forgetJob(keepingContents keeps: Bool = false) {
        if !keeps, job == .burn { clearContents() }
        job = nil
    }

    func takeOut() {
        forgetJob()
        eject()
    }

    /// Asks the tool for every disc that was burned or scanned.
    func reloadDiscs() {
        quietly(["discs", "--dir", Core.folder.path]) { [weak self] event in
            if event.event.string == "discs" { self?.discs = event.discs.array }
        }
    }

    /// Goes to a screen of the advanced view.
    func show(_ tab: Tab) {
        self.tab = tab
        isAdvanced = true
    }

    /// Between the disc in the drive and all of them, in the simple view.
    func turnToAllDiscs(_ all: Bool) {
        turn(toAdvanced: false)
        old = nil
        showsAll = all
        if all { reloadDiscs() }
    }

    /// Between the two views. What was started in the simple one goes on in Auto.
    func turn(toAdvanced advanced: Bool) {
        if advanced, !isAdvanced, job != nil, startedIn == .auto { tab = .auto }
        isAdvanced = advanced
    }
}
