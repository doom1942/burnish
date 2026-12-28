// Copyright 2026 Lance D'Souza
// Licensed under the Apache License, Version 2.0. See LICENSE.
// SPDX-License-Identifier: Apache-2.0

import AppKit
import DiskArbitration
import SwiftUI
import UniformTypeIdentifiers

/// The screens of the advanced view.
enum Tab: String, CaseIterable, Identifiable {
    case auto = "Auto"
    case burn = "Burn"
    case copy = "Copy"
    case compare = "Compare"
    case quality = "Disc quality"
    case benchmark = "Benchmark"
    case surface = "Surface"
    case sectors = "Sectors"
    case info = "Disc info"
    case drive = "Your drive"
    case check = "Drive check"
    case tune = "Test burn"
    case warmth = "Warm-up test"
    case learned = "Best settings"
    case strategies = "AutoStrategy"
    case database = "Disc database"
    case saved = "Results"

    /// Those that write on a disc.
    static let burning: Set<Tab> = [.burn, .tune, .warmth]
    /// Those with buttons of their own, or with nothing to start.
    static let withoutStart: Set<Tab> = [.auto, .drive, .sectors, .learned, .database, .saved]

    var id: Self { self }

    /// What it is called next to the others of the same entry in the sidebar.
    var shortName: String {
        switch self {
        case .quality: return "Quality"
        case .benchmark: return "Speed"
        case .info: return "Info"
        case .drive: return "Settings"
        case .check: return "Check"
        case .warmth: return "Warm-up"
        default: return rawValue
        }
    }

    /// The tool's name for what this screen does.
    var command: String {
        switch self {
        case .auto: return "auto"
        case .burn: return "burn"
        case .copy: return "copy"
        case .compare: return "verify"
        case .quality: return "quality"
        case .benchmark: return "benchmark"
        case .surface: return "surface"
        case .sectors: return "sector"
        case .info: return "info"
        case .drive: return "settings"
        case .check: return "check"
        case .tune: return "tune"
        case .warmth: return "warmth"
        case .learned: return "learned"
        case .strategies: return "strategies"
        case .database: return "database"
        case .saved: return "show"
        }
    }

    /// Where a saved result belongs.
    init(test: String) {
        self = test == "blank" ? .quality : Tab.allCases.first { $0.command == test } ?? .benchmark
    }
}

/// The sidebar of the advanced view. An entry can have a few screens, to choose from at the top.
enum Entry: String, CaseIterable, Identifiable {
    case auto = "Auto"
    case drive = "Your drive"
    case burn = "Burn by hand"
    case copy = "Copy and compare"
    case disc = "Test a disc"
    case tune = "Tune"
    case database = "Disc database"
    case saved = "Results"

    /// Those below Auto and the drive.
    static let parts: [(name: String, entries: [Entry])] = [
        ("PitBurn", [.burn, .copy]), ("PitGlyph", [.disc]), ("PitForge", [.tune, .database]), ("Saved", [.saved])]

    var id: Self { self }

    var tabs: [Tab] {
        switch self {
        case .auto: return [.auto]
        case .burn: return [.burn]
        case .copy: return [.copy, .compare]
        case .disc: return [.quality, .surface, .benchmark, .sectors, .info]
        case .drive: return [.drive, .check]
        case .tune: return [.tune, .warmth, .learned, .strategies]
        case .database: return [.database]
        case .saved: return [.saved]
        }
    }

    var symbol: String {
        switch self {
        case .auto: return "scope"
        case .burn: return "flame"
        case .copy: return "doc.on.doc"
        case .disc: return "waveform.path.ecg"
        case .drive: return "externaldrive"
        case .tune: return "slider.horizontal.3"
        case .database: return "globe"
        case .saved: return "clock.arrow.circlepath"
        }
    }

    init(_ tab: Tab) { self = Entry.allCases.first { $0.tabs.contains(tab) } ?? .auto }
}

struct Drive: Identifiable, Hashable {
    let id: String
    let name: String
    let fullName: String                // with its firmware, as in results
    let connection: String
    let disc: String?
    let mountedAt: String?
    let sectors: Int?                   // that the disc has, if it is mounted
    let makesStrategies: Bool           // write strategies of its own

    init(_ json: JSON) {
        id = json.selector.string ?? ""
        let called = [json.vendor.string, json.product.string].compactMap { $0 }.joined(separator: " ")
        name = called.split(separator: " ").joined(separator: " ")
        fullName = json.name.string ?? name
        makesStrategies = json.makes_strategies.bool
        connection = json.connection.string ?? ""
        let hasDisc = !(json.bsd.string ?? "").isEmpty
        let type = json.disc_type.string ?? ""
        disc = hasDisc ? (type.isEmpty ? "disc" : type) : nil
        mountedAt = json.mounted_at.string
        let volume = mountedAt.map { URL(fileURLWithPath: $0) }
        sectors = (try? volume?.resourceValues(forKeys: [.volumeTotalCapacityKey]))?.volumeTotalCapacity.map { $0 / 2048 }
    }

    var label: String { "\(name), \(disc ?? "no disc")" }
}

/// Everything a test has shown so far. The tool sends it ready to draw: a chart
/// has 720 columns, and a dictionary here holds the value of each.
struct Results {
    struct Seek {
        let share: Double
        let milliseconds: Double
        let kind: String
    }

    var start = JSON(nil)
    var record = JSON(nil)
    var now = JSON(nil)
    var stage = ""
    var share = 0.0
    var first: [Int: Double] = [:]
    var second: [Int: Double] = [:]
    var speed: [Int: Double] = [:]
    var rate: [Int: Double] = [:]
    var state: [Int: Int] = [:]
    var rings: [Int: Int] = [:]
    var lost = Set<Int>()               // columns with a place that could not be read
    var counts = JSON(nil)
    var seeks: [Seek] = []
    var transfer = JSON(nil)
    var burst = JSON(nil)
    var spin = JSON(nil)
    var jitter: [Int: Double] = [:]
    var beta: [Int: Double] = [:]
    var spread: [Int: Double] = [:]     // how often each value of jitter came up, as bars
    var spreadTicks: [(share: Double, text: String)] = []
    var buffer: [Int: Double] = [:]     // how full the drive's own buffer was during a burn
    var tracking: [Int: Double] = [:]   // for a blank disc
    var focus: [Int: Double] = [:]
    var step = JSON(nil)                // the last event that said what it is doing
    var stripe = JSON(nil)              // of a test burn: the one that is being burned
    var counted: [JSON] = []            // and those that have been looked at
    var burned: [JSON] = []             // of a warm-up test, or of one of the switches: the burns so far
    var tries: [JSON] = []              // what the drive did with each of its hidden switches on
    var trial = JSON(nil)               // the burn that it is at while it tries what each switch does to the errors
    var trials = JSON(nil)              // and what came of all of those
    var signs = JSON(nil)               // and what came of that, if it was only the first step of something else
    var asked: [String] = []            // the slow speeds that a drive was asked for, and how fast it went then
    var asking: Double?                 // and the one that it is asked for now
    var slower = JSON(nil)              // and whether it goes along with any that it does not list
    var strategies = JSON(nil)          // those that a drive has made itself
    var scores: [Int: Double] = [:]     // what a burn that checks itself has found
    var stretches: [JSON] = []          // the same, as the tool said it
    var curve: [Int: Double] = [:]      // the error score in each of 48 equal parts of a scan
    var versus = JSON(nil)              // this scan next to another one, and which others there are
    var plan = JSON(nil)                // what Auto is going to do
    var todo = ""                       // the step that it is at when it gets to know a drive
    var tried: [String: Double] = [:]   // what the burns in the first of those steps came to
    var setUp = JSON(nil)               // and what came of all of it
    var checks: [JSON] = []             // [name, whether it works, details]
    var info = JSON(nil)
    var panel = JSON(nil)
    var report: String?
    var made: URL?                      // the image that came out of it
    var insert: String?                 // what to put in the drive before it goes on
    var isNextCopy = false              // and whether that is for one more copy
    var unsupported: String?
    var problem: String?
    var erased = false
    var closed = false

    /// Whether these are the focus and tracking errors of a blank disc.
    var isBlankCheck: Bool { record.test.string == "blank" }
    /// Sectors from one side of a chart to the other. A full DVD until known.
    var end: Int { record.end.int ?? 2_295_104 }
    /// MB/s at 1x for this kind of disc.
    var oneX: Double { start.mb_s_1x.double ?? 1.385 }
    /// "Asked for 2x, it went at 3.0x. Now it is asked for 1x."
    var askedSoFar: String {
        var said = asked.map { $0 + "." }
        if let x = asking { said.append((said.isEmpty ? "It is" : "Now it is") + " asked for \(x.short)x.") }
        return said.joined(separator: " ")
    }

    mutating func take(_ event: JSON) {
        switch event.event.string {
        case "start":
            start = event
            record = event.record
            insert = nil
            share = 0
        case "insert":
            insert = event.message.string
            isNextCopy = event.copy.exists
        case "stage":
            stage = event.stage.string ?? ""
            step = event
            insert = nil
            let begins = ["erase", "prepare", "warm"].contains(stage) || (stage == "write" && !start.exists)
            if begins, record.test.string != "warmth" { share = 0 }
            if event.transfer.exists { transfer = event.transfer }
        case "progress":
            now = event
            share = event.share.double ?? share
            Self.merge(event["first"], into: &first)
            Self.merge(event["second"], into: &second)
            Self.merge(event["speed"], into: &speed)
            Self.merge(event["rate"], into: &rate)
            Self.merge(event["jitter"], into: &jitter)
            Self.merge(event["beta"], into: &beta)
            Self.merge(event["buffer"], into: &buffer)
            Self.merge(event["tracking"], into: &tracking)
            Self.merge(event["focus"], into: &focus)
            Self.merge(event["curve"], into: &curve)
            if event.spread.exists {
                spread = [:]
                Self.merge(event.spread.bars, into: &spread)
                spreadTicks = event.spread.ticks.array.map { ($0[0].double ?? 0, $0[1].string ?? "") }
            }
            for item in event.state.array { if let column = item[0].int { state[column] = item[1].int } }
            lost.formUnion(event.lost.array.compactMap(\.int))
            for item in event.rings.array { if let ring = item[0].int { rings[ring] = item[1].int } }
            if event.counts.exists { counts = event.counts }
            for item in event.seeks.array {
                seeks.append(Seek(share: item[0].double ?? 0, milliseconds: item[1].double ?? 0,
                                  kind: item[2].string ?? ""))
            }
        case "burst":
            burst = event.result
        case "spin":
            spin = event.result
        case "check":
            checks.append(event.row)
        case "stripe":
            stripe = event
        case "counted":
            counted.append(event.stripe)
        case "burned":
            burned.append(event.result)
        case "try":
            tries.append(event.made)
        case "trial":
            trial = event
            share = 0
        case "trials":
            trials = event
        case "signs":
            signs = event.record
        case "asking":
            asking = event.x.double
        case "asked":
            if let text = event.text.string { asked.append(text) }
            asking = nil
        case "slower":
            slower = event.record
        case "versus":
            versus = event
        case "strategies":
            strategies = event
        case "checked":
            stage = "write"                     // it goes on
            stretches.append(event.check)
            note(event.check)
        case "plan":
            plan = event
        case "step":
            todo = event.key.string ?? ""
            share = 0
            now = JSON(nil)
        case "tried":
            if let key = event.key.string { tried[key] = event.score.double }
        case "set_up":
            setUp = event
        case "info":
            info = event.info
            panel = event.panel
        case "unsupported":
            unsupported = event.message.string
        case "error":
            problem = event.message.string
        case "erased":
            erased = true
        case "closed":
            closed = true
        case "built":
            made = event.path.string.map { URL(fileURLWithPath: $0) }
        case "done":
            record = event.record
            report = event.paths.html.string
            made = event.paths.image.string.map { URL(fileURLWithPath: $0) }
            if record.transfer.exists { transfer = record.transfer }
            if record.burst.exists { burst = record.burst }
            if record.spin.exists { spin = record.spin }
            for check in record.careful.checks.array { note(check) }
        default:
            break
        }
    }

    /// A stretch of a burn that has checked itself, as a level piece of a line.
    private mutating func note(_ check: JSON) {
        guard let score = check.score.double, let from = check.start.int, let until = check.until.int, end > 0 else { return }
        for column in (from * 720 / end)..<max(until * 720 / end, from * 720 / end + 1) { scores[column] = score }
    }

    /// Reads the record again. The tests after a burn are added to it once they are over.
    mutating func reload() {
        guard let report, let data = try? Data(contentsOf: URL(fileURLWithPath: report.replacingOccurrences(
            of: ".html", with: ".json", options: [.anchored, .backwards]))),
              let value = try? JSONSerialization.jsonObject(with: data) else { return }
        record = JSON(value)
    }

    private static func merge(_ changes: JSON, into columns: inout [Int: Double]) {
        for item in changes.array {
            if let column = item[0].int, let value = item[1].double { columns[column] = value }
        }
    }
}

struct SavedResult: Identifiable {
    let id: String          // the path of its .json file
    let date: String
    let test: String
    let disc: String
    let drive: String
    let verdict: String
    let isQuick: Bool
    let isWorthSharing: Bool

    init?(_ url: URL) {
        guard let data = try? Data(contentsOf: url),
              let value = try? JSONSerialization.jsonObject(with: data) else { return nil }
        let record = JSON(value)
        guard let kind = record.test.string else { return nil }
        id = url.path
        test = kind
        isQuick = record.sampled.exists
        isWorthSharing = record.isWorthSharing
        date = (record.date.string ?? "").replacingOccurrences(of: "T", with: " ")
        drive = record.drive.string ?? ""
        let type = record.disc.type.string ?? ""
        disc = [record.disc.manufacturer_code.string, type].compactMap { $0 }.joined(separator: ", ")
        let burned = record.stopped.exists ? "Not finished" : record.simulated.bool ? "Tested" : "Burned"
        verdict = kind == "burn" ? record.auto.verdict.title.string ?? burned
            : record.grade.grade.string ?? record.verdict.title.string ?? record.summary.string ?? ""
    }

    var testName: String {
        isQuick ? "Quick scan" :
            ["quality": "Disc quality", "surface": "Surface", "benchmark": "Benchmark", "burn": "Burn", "blank": "Blank disc",
             "transfer": "Read speed", "seek": "Seek time", "check": "Drive check", "verify": "Comparison", "tune": "Test burn",
             "copy": "Copy", "warmth": "Warm-up test", "settings": "Hidden switches"][test] ?? test
    }
}

extension String {
    /// The tool writes its messages to follow "error:". This makes one stand alone.
    var sentence: String {
        let start = hasPrefix("macOS") ? self : prefix(1).uppercased() + dropFirst()
        return start.hasSuffix(".") || start.hasSuffix(")") ? start : start + "."
    }
}

struct LogLine: Identifiable {
    let id: Int
    let time: String
    let text: String
}

final class AppModel: ObservableObject {
    static let shared = AppModel()

    /// The simple view is the disc, and the advanced one has every screen.
    @Published var isAdvanced = Core.defaults?.bool(forKey: "advanced") ?? false {
        didSet { Core.defaults?.set(isAdvanced, forKey: "advanced") }
    }

    // The simple view, and Auto in the advanced one
    @Published var job: Job?                // what it was asked to do last, until the result has been seen
    @Published var discs: [JSON] = []       // every one that was burned or scanned
    @Published var showsAll = false         // whether they are on the screen
    @Published var old: JSON?               // or one of them

    // The advanced view
    @Published var tab = Tab.auto { didSet { lastTabs[Entry(tab)] = tab } }
    private(set) var lastTabs: [Entry: Tab] = [:]       // the screen that was open last in each part of it
    private(set) var startedIn = Entry.auto             // where the last job was started

    @Published var drives: [Drive] = []
    @Published var driveID = "" {
        didSet {
            if driveID == oldValue { return }
            scanSpeed = 0
            isDriveUpToDate = false
        }
    }
    @Published var results: [Tab: Results] = [:]
    @Published var log: [LogLine] = []
    @Published var running: Tab?
    @Published var stopping = false
    @Published var saved: [SavedResult] = []
    @Published var chosen = Set<String>()

    // What the next test should do. Zero means the usual.
    @Published var scanSpeed = 0
    @Published var scanMegabytes = 0        // or AppModel.quick
    @Published var image: URL?              // to compare a disc with
    @Published var plan = BurnPlan()
    @Published var testPlan = TestPlan()
    @Published var sector = 16              // to look at. The first one that says what is on the disc
    @Published var sectors = JSON(nil)      // what was in it
    @Published var isReadingSector = false
    @Published var sectorProblem: String?

    @Published var about = JSON(nil)        // everything that the drive says about itself and its settings
    @Published var wholeDrive = JSON(nil)   // the same from when there was no disc in it, which is when it tells more
    var isDriveUpToDate = false             // whether nothing has happened since that could change it
    @Published var isAskingDrive = false
    @Published var driveProblem: String?    // why it did not answer
    /// The switches of a drive that someone wants always on or never on, by the names of both.
    @Published var wishes = Core.defaults?.dictionary(forKey: "switches") as? [String: Bool] ?? [:] {
        didSet { Core.defaults?.set(wishes, forKey: "switches") }
    }

    @Published var learned: [JSON] = []     // what test burns have shown, for each kind of disc
    @Published var database = JSON(nil)     // and what those of others have
    @Published var isFetching = false
    @Published var sharing = JSON(nil) {    // whether results are shared by themselves, and who is signed in
        didSet { if oldValue.account.string != nil, account == nil { endWithOthers() } }
    }
    var sent = 0                            // results so far
    @Published var signIn: SignIn?          // where someone is on the way to that
    var hasAskedToSignIn = false            // since the app was opened
    var signInRun: Run?
    @Published var keepsUpToDate = Core.defaults?.object(forKey: "database") as? Bool ?? true {
        didSet {
            Core.defaults?.set(keepsUpToDate, forKey: "database")
            if keepsUpToDate { reloadDatabase(.ifOld) }
        }
    }
    @Published var ejecting = false

    static let quick = -1

    private var run: Run?
    private var side: [Run] = []            // short runs that are not tests
    private var watcher: DiscWatcher?
    private let blankDiscs = BlankDiscs()
    @Published private(set) var keepsOffBlankDiscs = BlankDiscSetting.isIgnore       // macOS, that is
    private var refreshing = false
    private var awake: NSObjectProtocol?
    private var began = Date()
    private var endedAt = Date.distantPast
    private var wasEmpty = false            // the drive, the last time that it was looked at
    private var startedWith = Tab.burn
    private var whenIdle: (() -> Void)?
    private let clock: DateFormatter = {
        let f = DateFormatter()
        f.dateFormat = "HH:mm:ss"
        return f
    }()

    func begin() {
        try? FileManager.default.removeItem(at: Self.copies)        // left over from another time
        lookAtSharing()
        refresh()
        reloadSaved()
        reloadDiscs()
        reloadDatabase(keepsUpToDate ? .ifOld : .no)
        watcher = DiscWatcher { [weak self] in
            if self?.running == nil { self?.plan.forgetDisc() }      // it may be another one of the same kind
            self?.refreshSoon()
            self?.keepDatabaseUpToDate()
        }
    }

    /// Just before it quits.
    func end() { blankDiscs.letGo() }

    /// Has macOS do nothing when a blank disc goes in, or whatever it did before.
    func keepMacOffBlankDiscs(_ wanted: Bool) {
        BlankDiscSetting.ignore(wanted)
        keepsOffBlankDiscs = BlankDiscSetting.isIgnore
        say(wanted ? "macOS now leaves blank discs alone. If one still turns up on the desktop, log out and back in once."
            : "macOS does the same with blank discs again as before.")
    }

    // MARK: drives

    private func refreshSoon() {
        guard !refreshing else { return }
        refreshing = true
        DispatchQueue.main.asyncAfter(deadline: .now() + 1) { [weak self] in
            self?.refreshing = false
            self?.refresh()
        }
    }

    func refresh() {
        guard running == nil else { return }
        quietly(["list"]) { [weak self] event in
            guard let self, event.event.string == "drives" else { return }
            let found = event.drives.array.map { Drive($0) }
            if found.isEmpty, self.log.isEmpty || !self.drives.isEmpty {
                self.say("No drive is connected. Plug one in and it appears here.")
            }
            let known = Set(self.drives.map(\.label))
            for drive in found where !known.contains(drive.label) { self.say("Found \(drive.label)") }
            let before = self.disc
            self.drives = found
            self.blankDiscs.askFor()
            if self.disc != before {                            // the choices were for another disc
                self.scanSpeed = 0
                self.sectors = JSON(nil)
                self.sectorProblem = nil
                self.plan.forgetDisc()
            }
            if !self.drives.contains(where: { $0.id == self.driveID }) {
                self.driveID = self.drives.first?.id ?? ""
            }
            if self.tab == .strategies, !self.makesStrategies { self.tab = .learned }
            self.noticeAnotherDisc()
            self.lookAtDisc()
            if !self.isDriveUpToDate { self.lookAtDrive() }
        }
    }

    /// The result of a job stays on the screen when the disc is taken out, until another one goes in. For a while after
    /// a job macOS may not see the disc, although it is still there.
    private func noticeAnotherDisc() {
        if disc != nil, wasEmpty, Date().timeIntervalSince(endedAt) > 40 { forgetJob() }
        wasEmpty = disc == nil
    }

    /// The chosen one.
    var drive: Drive? { drives.first { $0.id == driveID } }
    /// What macOS calls the disc in it, such as DVD-RW.
    var disc: String? { drive?.disc }
    /// The name of the disc, if it is mounted.
    var discName: String? { drive?.mountedAt.map { ($0 as NSString).lastPathComponent } }

    /// Opens the drive, which takes the disc away from macOS first.
    func eject() {
        guard running == nil, !ejecting, !driveID.isEmpty else { return }
        ejecting = true
        quietly(["eject", driveID, "--unmount"], onEvent: { [weak self] event in
            if ["error", "log"].contains(event.event.string) {
                self?.say((event.message.string ?? event.text.string ?? "").sentence)
            }
        }, onEnd: { [weak self] in
            self?.ejecting = false
            self?.plan.forgetDisc()
            self?.refreshSoon()
        })
    }

    // MARK: tests

    var canStart: Bool {
        guard running == nil, !drives.isEmpty, !ejecting, !Tab.withoutStart.contains(tab) else { return false }
        switch tab {
        case .burn: return plan.isReady
        case .tune: return canTest && results[.tune]?.record.ways.exists != true
        case .warmth: return canTestWarmth && results[.warmth]?.record.test.exists != true
        case .strategies: return makesStrategies
        case .compare: return image != nil
        default: return true
        }
    }

    func start() {
        guard canStart else { return }
        old = nil
        if tab == .burn { return askToBurn() }
        if tab == .tune { return askToTest() }
        if tab == .warmth { return askToTestWarmth() }
        if tab == .strategies { return askForStrategies() }
        if tab == .copy { return askWhereToCopy() }
        var arguments = [tab.command, driveID]
        if tab == .compare, let image { arguments.append(image.path) }
        arguments.append("--unmount")
        if tab != .info { arguments += ["--out-dir", Core.folder.path] }
        if tab == .quality {
            if scanSpeed > 0 { arguments += ["--speed", String(scanSpeed)] }
            if scanMegabytes > 0 { arguments += ["--mb", String(scanMegabytes)] }
            if scanMegabytes == Self.quick { arguments += ["--quick"] }
        }
        launch(tab, arguments, saying: "\(tab.rawValue) started", for: tab == .quality ? .count : tab == .compare ? .compare : nil)
    }

    /// Runs a test of the tool behind one of the tabs. `job` is what the window with the disc makes of it.
    func launch(_ test: Tab, _ arguments: [String], saying what: String, for job: Job? = nil) {
        self.job = job ?? .tool(test)
        startedIn = isAdvanced ? Entry(tab) : .auto
        old = nil
        showsAll = false
        if test == .burn { results[.compare] = nil; results[.quality] = nil }       // those of the last disc
        results[test] = Results()
        running = test
        stopping = false
        began = Date()
        startedWith = test
        say(what)
        awake = ProcessInfo.processInfo.beginActivity(options: [.userInitiated, .idleSystemSleepDisabled], reason: what)
        do {
            run = try Run(arguments, onEvent: { [weak self] event in
                guard let self, let test = self.running else { return }
                self.take(event, in: test)
            }, onEnd: { [weak self] code, errors in
                self?.ended(self?.running ?? test, code: code, errors: errors)
            })
        } catch {
            ended(test, code: 1, errors: error.localizedDescription)
        }
    }

    /// Nothing stops a drive that is erasing, and stopping while it closes a disc would only spoil it.
    var canStop: Bool {
        guard let running, !stopping else { return false }
        return !Tab.burning.contains(running) || !["erase", "close"].contains(results[running]?.stage ?? "")
    }

    /// Whether a disc is being written right now, and would be lost.
    var isWriting: Bool {
        guard let running, let shown = results[running] else { return false }
        if running == .tune || running == .warmth { return shown.stage == "write" }
        return running == .burn && shown.record.test.string == "burn" && !shown.record.simulated.bool && shown.insert == nil
    }

    func stop() {
        guard canStop, !isWriting || confirmStoppingBurn() else { return }
        stopping = true
        run?.stop()
    }

    private func take(_ event: JSON, in tab: Tab) {
        if event.event.string == "next" {           // a burn goes on with a test of the new disc, or with another copy
            let next = Tab(test: event.test.string ?? "")
            results[next] = Results()
            running = next
            if self.tab == tab { self.tab = next }
            reloadSaved()
            if whenIdle != nil {                    // the app is quitting, and the burn was all it waited for
                stopping = true
                run?.stop()
            }
            return
        }
        if event.event.string == "verdict" {        // the scan is over, and this is about the burn before it
            results[.burn]?.record = event.record
            return
        }
        var shown = results[tab] ?? Results()
        shown.take(event)
        results[tab] = shown
        switch event.event.string {
        case "insert": callBack(urgently: true)
        case "settings": note(event.about)
        case "log": say(event.text.string ?? "")
        case "error": say(event.message.string?.sentence ?? "")
        case "unsupported": say((event.message.string ?? "") + (event.detail.string.map { " (\($0))" } ?? ""))
        default: break
        }
    }

    private func ended(_ tab: Tab, code: Int32, errors: String) {
        let shown = results[tab] ?? Results()
        if code != 0, shown.report == nil, shown.problem == nil, shown.unsupported == nil {
            let reason = errors.split(separator: "\n").last.map(String.init) ?? "no reason was given"
            results[tab, default: Results()].problem = "The test ended unexpectedly: \(reason)"
            say("The test ended unexpectedly: \(errors)")
        }
        results[tab]?.insert = nil
        run = nil
        running = nil
        stopping = false
        if let awake { ProcessInfo.processInfo.endActivity(awake) }
        awake = nil
        if shown.record.test.string != "build" { plan.forgetDisc() }        // it may have something else on it now
        if startedWith != .drive { isDriveUpToDate = false }                // and Burnish may know more about the drive
        results[.burn]?.reload()
        // After a burn, this says nothing that the summary of the burn does not say too
        if startedWith == .burn, self.tab == tab, shown.unsupported != nil { self.tab = .burn }
        if Date().timeIntervalSince(began) > 30 { callBack(urgently: false) }
        endedAt = Date()
        if case .tool? = job { job = nil }
        reloadSaved()
        reloadDiscs()
        refreshSoon()
        if let whenIdle { return whenIdle() }
        shareResults()
        if job == .copyOver, shown.record.verdict.title.string == "Complete", let made = shown.made { goOnWithCopy(made) }
    }

    /// Burning takes long enough to go and do something else. This says that it is over, or
    /// that it needs someone.
    private func callBack(urgently: Bool) {
        guard Core.tour == nil else { return }
        NSSound(named: "Glass")?.play()
        if !NSApp.isActive { NSApp.requestUserAttention(urgently ? .criticalRequest : .informationalRequest) }
    }

    /// Stops a running test and calls back once it has saved. False if nothing runs.
    func stop(then done: @escaping () -> Void) -> Bool {
        guard running != nil else { return false }
        whenIdle = done
        if canStop || (running.map { results[$0]?.stage == "erase" } ?? false) {   // the drive goes on erasing by itself
            stopping = true
            run?.stop()
        }
        return true
    }

    func say(_ text: String) {
        for line in text.split(separator: "\n") {
            log.append(LogLine(id: (log.last?.id ?? 0) + 1, time: clock.string(from: Date()),
                               text: line.split(separator: " ").joined(separator: " ")))
        }
        if log.count > 500 { log.removeFirst(log.count - 500) }
    }

    /// Runs a command that is not a test, such as listing drives.
    @discardableResult
    func quietly(_ arguments: [String], onEvent: @escaping (JSON) -> Void, onEnd: @escaping () -> Void = {}) -> Run? {
        var mine: Run?
        do {
            mine = try Run(arguments, onEvent: onEvent) { [weak self] code, errors in
                if code != 0, !errors.isEmpty { self?.say(errors) }
                self?.side.removeAll { $0 === mine }
                onEnd()
            }
            if let mine { side.append(mine) }
        } catch {
            say(error.localizedDescription)
        }
        return mine
    }

    // MARK: saved results

    func reloadSaved() {
        let files = (try? FileManager.default.contentsOfDirectory(at: Core.folder, includingPropertiesForKeys: nil)) ?? []
        saved = files.filter { $0.pathExtension == "json" }.compactMap { SavedResult($0) }.sorted { $0.date > $1.date }
        chosen.formIntersection(saved.map(\.id))
    }

    func open(_ path: String) {
        guard running == nil else { return }
        var target: Tab?
        quietly(["show", path]) { [weak self] event in
            guard let self else { return }
            if event.event.string == "start" {
                let tab = Tab(test: event.record.test.string ?? "")
                target = tab
                self.results[tab] = Results()
                self.show(tab)
            }
            if let target {
                self.take(event, in: target)
            } else if event.event.string == "error" {
                self.say(event.message.string?.sentence ?? "")
            }
            if event.event.string == "done" { self.reloadSaved() }      // its grade may have been corrected
        }
    }

    /// Puts the scan that is shown next to another one.
    func compareScan(with other: String) {
        guard let mine = results[.quality]?.versus.file.string else { return }
        quietly(["compare", "--no-page", other, mine]) { [weak self] event in
            guard event.event.string == "versus", self?.results[.quality]?.versus.file.string == mine else { return }
            self?.results[.quality]?.versus = event
        }
    }

    func chooseFile() {
        let panel = NSOpenPanel()
        panel.message = "Choose a saved Burnish result"
        panel.directoryURL = Core.folder
        if panel.runModal() == .OK, let url = panel.url { open(url.path) }
    }

    func chooseImage() {
        let panel = NSOpenPanel()
        panel.message = "Choose the image that should be on this disc"
        if panel.runModal() == .OK { image = panel.url }
    }

    func askWhereToCopy() {
        let panel = NSSavePanel()
        panel.message = "Where should the image of this disc go?"
        panel.allowedContentTypes = [UTType(filenameExtension: "iso") ?? .data]
        panel.nameFieldStringValue = (discName ?? "Disc") + ".iso"
        if panel.runModal() == .OK, let url = panel.url { copy(to: url) }
    }

    /// The panel has asked already whether to replace a file.
    func copy(to url: URL, for job: Job = .copy) {
        launch(.copy, ["copy", driveID, url.path, "--force", "--unmount", "--out-dir", Core.folder.path], saying: "Copy started",
               for: job)
    }

    /// The window as a picture, to post or to send to someone.
    func savePicture() {
        let name = isAdvanced && tab != .auto ? tab.rawValue.lowercased() : page.title.lowercased()
        let picture = Windows.main.flatMap { Self.picture(of: $0) }     // before the panel covers it
        let panel = NSSavePanel()
        panel.allowedContentTypes = [.png]
        panel.nameFieldStringValue = "Burnish \(name.filter { $0.isLetter || $0.isNumber || $0 == " " }).png"
        if panel.runModal() == .OK, let url = panel.url { try? picture?.write(to: url) }
    }

    /// Draws a window again, which needs no permission to record the screen.
    static func picture(of window: NSWindow) -> Data? {
        guard let view = window.contentView?.superview,
              let image = view.bitmapImageRepForCachingDisplay(in: view.bounds) else { return nil }
        view.cacheDisplay(in: view.bounds, to: image)
        return image.representation(using: .png, properties: [:])
    }

    /// The scans that can be put on one graph: two to four of the chosen ones.
    var comparable: [String] {
        let scans = saved.filter { chosen.contains($0.id) && $0.test == "quality" }
        return scans.count == chosen.count && (2...4).contains(scans.count) ? scans.reversed().map(\.id) : []
    }

    func compare() {
        quietly(["compare"] + comparable + ["--out-dir", FileManager.default.temporaryDirectory.path]) { [weak self] event in
            if let page = event.paths.html.string { NSWorkspace.shared.open(URL(fileURLWithPath: page)) }
            if event.event.string == "error" { self?.say(event.message.string?.sentence ?? "") }
        }
    }

    func reveal(_ paths: some Sequence<String>) {
        NSWorkspace.shared.activateFileViewerSelecting(paths.map { URL(fileURLWithPath: $0) })
    }

    /// Moves a result and the files that belong to it to the Trash.
    func trash(_ paths: some Sequence<String>) {
        for path in paths {
            let base = String(path.dropLast(".json".count))
            for ending in [".json", ".html", ".csv", "-spots.csv", "-seeks.csv", "-jitter.csv"] {
                let url = URL(fileURLWithPath: base + ending)
                if FileManager.default.fileExists(atPath: url.path) {
                    try? FileManager.default.trashItem(at: url, resultingItemURL: nil)
                }
            }
        }
        reloadSaved()
    }
}

/// Calls back when a disc or drive comes or goes.
final class DiscWatcher {
    private let session = DASessionCreate(kCFAllocatorDefault)
    private let changed: () -> Void

    init(_ changed: @escaping () -> Void) {
        self.changed = changed
        guard let session else { return }
        let me = Unmanaged.passUnretained(self).toOpaque()
        DARegisterDiskAppearedCallback(session, nil, { _, context in DiscWatcher.notify(context) }, me)
        DARegisterDiskDisappearedCallback(session, nil, { _, context in DiscWatcher.notify(context) }, me)
        DASessionSetDispatchQueue(session, DispatchQueue.main)
    }

    private static func notify(_ context: UnsafeMutableRawPointer?) {
        guard let context else { return }
        Unmanaged<DiscWatcher>.fromOpaque(context).takeUnretainedValue().changed()
    }

    deinit {
        if let session { DASessionSetDispatchQueue(session, nil) }
    }
}
