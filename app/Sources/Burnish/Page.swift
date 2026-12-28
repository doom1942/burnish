// Copyright 2026 Lance D'Souza
// Licensed under the Apache License, Version 2.0. See LICENSE.
// SPDX-License-Identifier: Apache-2.0

import AppKit
import Combine

/// What the drive was last asked to do for the window with the disc. It stays until its result has been seen.
enum Job: Equatable {
    case setUp, burn, count, compare, copy
    case copyOver               // to an image that goes on another disc
    case switches               // finding out what the hidden ones of the drive do
    case slower                 // and whether it burns slower than it says
    case tool(Tab)              // something with a window of its own
}

/// Something that can be done with the disc: a button.
struct Deed: Identifiable {
    let name: String
    var isOn = true
    let run: () -> Void
    var id: String { name }

    init(_ name: String, isOn: Bool = true, run: @escaping () -> Void) {
        self.name = name
        self.isOn = isOn
        self.run = run
    }
}

/// Everything that the window with the disc says at one moment, and what is on the disc in it.
struct Page {
    struct Step: Identifiable {
        enum State { case done, now, next }
        let id: String
        let name: String
        let minutes: Double
        var state = State.next
        var note = ""
    }

    struct Item: Identifiable {
        let id: Int
        let name: String
        let size: String
    }

    var about = ""
    var title = ""
    var text = ""
    var warning = ""
    var steps: [Step] = []
    var items: [Item] = []
    var scores: [Double] = []           // of the discs of this kind so far
    var lesson = (title: "", text: "")
    var main: Deed?
    var others: [Deed] = []
    var rows: [Deed] = []
    var note = ""

    var face = DiscFace()
    var lines: [DiscLine] = []
    var mark: DiscMark?
    var sectors = 0                     // that fit on the disc

    /// All of its buttons, for the self-check.
    var deeds: [Deed] { [main].compactMap { $0 } + others + rows }

    /// Has everything move in steps that can only just be seen, so that the disc is not drawn again for nothing.
    mutating func settle() {
        func near(_ place: Double) -> Double { (place * 400).rounded() / 400 }
        face.burnedFrom = near(face.burnedFrom)
        face.burned = near(face.burned)
        if let now = mark { mark = DiscMark(place: near(now.place), text: now.text, isPlan: now.isPlan) }
        face.rings = face.rings.map { ring in
            guard case .score(let score) = ring.shade else { return ring }
            return DiscFace.Ring(from: ring.from, to: ring.to, shade: .score((score / 2).rounded() * 2))
        }
        for n in lines.indices {
            lines[n].points = lines[n].points.map { DiscLine.Point(place: $0.place, score: $0.score.rounded()) }
        }
    }
}

/// What the window with the disc shows. Events come about ten times a second, and drawing a disc takes a moment, so this
/// changes at most five times a second.
final class Stage: ObservableObject {
    @Published private(set) var page: Page
    @Published private(set) var discs: [JSON] = []
    @Published private(set) var showsAll = false
    private var changes: AnyCancellable?

    init(_ model: AppModel) {
        page = model.page
        changes = model.objectWillChange
            .throttle(for: .milliseconds(200), scheduler: DispatchQueue.main, latest: true)
            .receive(on: DispatchQueue.main)            // it comes before the change
            .sink { [weak self, weak model] in
                guard let self, let model else { return }
                self.page = model.page
                self.discs = model.discs
                self.showsAll = model.showsAll && model.old == nil
            }
    }
}

extension Array where Element == String {
    /// "8x, 6x and 4x"
    var listed: String { count < 2 ? first ?? "" : dropLast().joined(separator: ", ") + " and " + self[count - 1] }
}

extension AppModel {
    /// What the window with the disc shows now.
    var page: Page {
        var page = currentPage
        page.settle()
        return page
    }

    private var currentPage: Page {
        if let old { return pageOfOld(old) }
        if let running { return pageWhileRunning(running) }
        if let job, let page = pageOfResult(job) { return page }
        return pageOfDisc
    }

    // MARK: - what is in the drive

    private var pageOfDisc: Page {
        guard let drive else {
            return Page(title: "Connect your drive", text: "Plug in a CD or DVD writer, and it shows up here by itself.")
        }
        guard let type = drive.disc else { return pageWithoutDisc(drive) }
        var page = Page(about: "\(type) in your \(drive.name)")
        page.face.medium = Medium(type)
        guard let found = plan.disc else {
            if let silence = plan.silence {
                page.title = "The drive does not answer"
                page.text = "\(silence.sentence) Take the disc out and put it back in, or unplug the drive and plug it in again."
                page.main = Deed("Try again") { self.lookAtDiscAgain() }
                page.others = [takingOut]
            } else {
                page.title = "Looking at the disc"
                page.text = "The drive needs a moment for that."
            }
            page.face.burned = 0
            return page
        }
        page.face.medium = Medium(plan.kind)
        page.sectors = roomOnDisc
        switch found.auto.does.string {
        case "set up" where !isSetUp && !hasContents: return pageOfSetUp(page, drive, found.auto)
        case nil: return hasContents ? pageForAnotherDisc(page) : pageOfFullDisc(page, drive)
        default: return hasContents ? pageBeforeBurn(page, found.auto) : pageOfEmptyDisc(page, drive, found.auto)
        }
    }

    private func pageWithoutDisc(_ drive: Drive) -> Page {
        var page = Page(about: drive.name)
        if hasContents {
            page.title = "Put in a blank disc"
            page.text = wish
            page.main = Deed("Open the drive", isOn: !ejecting) { self.eject() }
            page.others = [Deed("Change…") { self.choose() }]
            return page
        }
        page.title = "Put in a disc"
        page.text = "A blank one to burn something on it, or any other one to see how good it is."
        if !isSetUp {
            page.text = "If you have a DVD-RW or a DVD+RW, start with that. Burnish gets to know your drive with it, and you can "
                + "use the disc again afterwards."
            page.note = "A blank disc to burn something on it will do as well, and so will any other one, to see how good it is."
        }
        page.others = [Deed("Open the drive", isOn: !ejecting) { self.eject() }]
        page.rows = [Deed("See what Burnish knows about your drive") { self.show(.drive) }]
        return page
    }

    /// A rewritable disc in a drive that Burnish does not know yet.
    private func pageOfSetUp(_ start: Page, _ drive: Drive, _ auto: JSON) -> Page {
        var page = start
        let minutes = Int(((auto.minutes.double ?? 50) / 5).rounded()) * 5
        page.about = "\(plan.kind) in your \(drive.name)"
        page.title = "Get to know your drive"
        let takes = inWords(minutes)
        page.text = "Which speed does your drive burn best at, and does it have to be warm first? "
            + (hasHyperTuning ? "Do SmartBurn, HyperTuning and the like do any good? " : "")
            + "Burnish burns this disc in every way and counts the errors. You only do this once, it takes about \(takes), and you can "
            + "walk away."
        if plan.target.replaces.bool {
            page.warning = "What is on the disc now will be lost. You can use the disc again afterwards."
            page.face.burned = shareInUse
            page.rows = rowsForFullDisc
        }
        page.main = Deed("Start") { self.askToSetUp() }
        page.others = [takingOut]
        page.note = hidesHyperTuning ? "Your drive also has hidden switches, and one of them is probably HyperTuning. The first blank "
            + "DVD+R or DVD-R that you put in shows which one, before anything is burned on it. " : ""
        page.note += "To burn something on this disc instead, drop it on the window."
        return page
    }

    /// Nothing has been chosen for this disc yet.
    private func pageOfEmptyDisc(_ start: Page, _ drive: Drive, _ auto: JSON) -> Page {
        var page = start
        let hasSomething = plan.target.replaces.bool
        page.about = (hasSomething ? "\(plan.kind) with something on it" : "Blank \(plan.kind)") + " in your \(drive.name)"
        page.title = "What goes on it?"
        page.text = "Drop a disc image, files or folders on the window. Burnish finds the best way to burn them by itself."
        page.main = Deed("Choose…") { self.choose() }
        page.others = [takingOut]
        page.face.burned = hasSomething ? shareInUse : 0
        history(&page, auto.discs.array.compactMap { $0.score.double }, auto.lesson.string)
        if page.lesson.text.isEmpty, !isSetUp {
            page.note = "Burnish does not know this drive yet, so the first disc also shows it how the drive burns. Setting it up "
                + "with a DVD-RW or a DVD+RW first makes that one better."
        }
        addOthers(&page)
        if auto.tells_apart.bool, hidesHyperTuning {
            page.rows.append(Deed("Find out what the drive’s hidden switches do") { self.tellApart() })
        }
        if auto.does.string == "set up" {
            let isNew = hasHyperTuning && about.so_far.array.contains { $0.key.string == "trials" && !$0.done.bool }
            page.rows.append(Deed(isNew ? "Find out whether SmartBurn and HyperTuning help" : "Get to know the drive again") {
                self.askToSetUp()
            })
        }
        if hasSomething {
            page.rows += rowsForFullDisc
            if plan.target.erasable.bool { page.rows.append(Deed("Erase it…") { self.askToErase() }) }
        }
        return page
    }

    /// What others have found about this kind of disc: a way to check it, or to see it at all.
    private func addOthers(_ page: inout Page) {
        guard let found = plan.disc else { return }
        if !found.ways.array.isEmpty, found.known.from.string == "others", canTest {
            page.rows.append(Deed("Check on your drive what others have found") { self.show(.tune) })
        }
        if isSignedOut, page.lesson.text.isEmpty, found.info.disc.manufacturer_code.exists, found.info.disc.kind.string == "dvd" {
            page.rows.append(Deed("Sign in to see what others have found") { self.askToSignIn() })
        }
    }

    /// This disc and what goes on it are both there.
    private func pageBeforeBurn(_ start: Page, _ auto: JSON) -> Page {
        var page = start
        let about = plan.about, replaces = plan.target.replaces.bool, size = about.sectors.double
        page.about = replaces ? "\(plan.kind) with something on it" : "Blank \(plan.kind)"
        page.title = whatToBurn
        page.face.burned = replaces ? shareInUse : 0
        if let size, page.sectors > 0, !plan.isTooBig {
            page.mark = DiscMark(place: size / Double(page.sectors), text: "this much goes on it", isPlan: true)
        }
        if plan.isReading { page.text = "Adding it up." }
        if let problem = plan.problem { page.warning = problem.sentence }
        if let size {
            var parts = [Plot.size(size)]
            if let count = about["count"].int { parts.append(count == 1 ? "1 file" : "\(count.formatted()) files") }
            if about.video.bool { parts.append("DVD-Video") }
            let said = parts.joined(separator: ", "), warm: Double = auto.warm_up.double ?? 0
            var does = auto.will_tell_apart.bool ? ["finds out what the hidden switches of your drive do"] : []
            if warm > 0 { does.append("warms the drive up") }
            does += ["burns it", "compares every byte", "counts the errors"]
            page.text = "\(said). Burnish \(does.listed). That takes about \(minutesToBurn(size, auto)) minutes."
            page.warning = replaces ? "What is on the disc now will be lost." : ""
            if plan.isTooBig {
                page.warning = "There is only room for \(Plot.size(Double(page.sectors))) on this disc."
            } else if let note = about.note.string {
                page.warning = [page.warning, note].filter { !$0.isEmpty }.joined(separator: " ")
            }
        }
        if plan.source == .files {
            page.items = plan.about.items.array.enumerated().map { n, item in
                Page.Item(id: n, name: ((item.path.string ?? "") as NSString).lastPathComponent,
                          size: Int64(item.size.int ?? 0).formatted(.byteCount(style: .file)))
            }
        }
        page.main = Deed(replaces ? "Erase and burn" : "Burn", isOn: canBurnByItself) { self.askToBurnByItself() }
        page.others = [Deed(plan.source == .files ? "Add more…" : "Change…") { self.choose() },
                       Deed("Clear") { self.clearContents() }]
        page.rows = [Deed("Choose how to burn it") { self.show(.burn) }]
        history(&page, auto.discs.array.compactMap { $0.score.double }, auto.lesson.string)
        return page
    }

    /// Something has been chosen, but this disc is full.
    private func pageForAnotherDisc(_ start: Page) -> Page {
        var page = start
        let reason = plan.target.problem.string?.sentence ?? "This disc cannot be burned."
        page.title = "Put in a blank disc"
        page.text = "\(wish) \(reason)"
        page.face.burned = shareInUse
        page.main = takingOut
        page.others = [Deed("Clear") { self.clearContents() }]
        return page
    }

    /// A disc that is already burned.
    private func pageOfFullDisc(_ start: Page, _ drive: Drive) -> Page {
        var page = start
        page.about = "\(plan.kind) in your \(drive.name)"
        if plan.disc?.info.disc.disc_status.string == "blank" {
            page.title = "Not a disc to burn here"
            page.text = plan.target.problem.string?.sentence ?? "Burnish cannot burn this kind of disc."
            page.main = takingOut
            return page
        }
        page.title = discName ?? "How good is it?"
        page.text = "Burnish can count the errors on this disc. That takes a few minutes, and the disc is only read."
        page.main = Deed("Count the errors") { self.countErrors() }
        page.others = [takingOut]
        page.rows = Array(rowsForFullDisc.dropFirst())
        page.face.burned = shareInUse
        return page
    }

    /// What can be done with any disc that has something on it.
    private var rowsForFullDisc: [Deed] {
        let closing = Deed("Close it, so that other players can read it…") { self.askToClose() }
        return [Deed("Count the errors") { self.countErrors() },
                Deed("Compare with an image…") { self.chooseToCompare() },
                Deed("Copy to an image on your Mac…") { self.askWhereToCopy() },
                Deed("Copy to a new disc") { self.copyToAnotherDisc() }] + (plan.target.is_open.bool ? [closing] : [])
    }

    private var takingOut: Deed { Deed("Eject", isOn: !ejecting) { self.takeOut() } }

    /// What still needs a disc.
    private var wish: String {
        guard let size = plan.about.sectors.double else { return "“\(whatToBurn)” goes on it." }
        return "“\(whatToBurn)” goes on it, and needs \(Plot.size(size))."
    }

    /// How the discs of this kind have come out so far, and what Burnish goes by now.
    private func history(_ page: inout Page, _ scores: [Double], _ lesson: String?) {
        if scores.count > 1 { page.scores = Array(scores.suffix(6)) }
        if let lesson { page.lesson = (title: "What Burnish knows about these discs", text: lesson) }
    }

    /// About how long it takes to burn this and to look at it, going by how long it takes to fill the disc.
    private func minutesToBurn(_ size: Double, _ auto: JSON) -> Int {
        let share = size / Double(max(roomOnDisc, 1)), full = auto.full
        let warm: Double = auto.warm_up.double ?? 0, write: Double = full.write.double ?? 15
        let compare: Double = full.verify.double ?? 10, count: Double = full.quality.double ?? 4
        let before: Double = auto.will_tell_apart.bool ? 5 : 0
        let all = before + warm + share * (write + compare) + count
        return max(5, Int((all / 5).rounded()) * 5)
    }

    // MARK: - what it is doing

    private func pageWhileRunning(_ running: Tab) -> Page {
        let shown = results[running] ?? Results()
        var page = Page(about: "\(plan.kind) in your \(drive?.name ?? "drive")")
        page.face.medium = Medium(plan.disc == nil ? disc : plan.kind)
        page.sectors = max(roomOnDisc, shown.record.exists ? shown.end : 0)
        page.others = [Deed(stopping ? "Stopping" : "Stop", isOn: canStop) { self.stop() }]
        if let insert = shown.insert {
            page.title = insert
            page.text = "It goes on by itself once the disc is in."
            page.face = DiscFace()
            page.sectors = 0
            return page
        }
        switch job {
        case .setUp?: progressOfSetUp(&page, shown)
        case .burn?: progressOfBurn(&page, running, shown)
        case .switches?:
            page.title = "Finding out what the switches do"
            page.text = "Burnish turns each of them on and off, and watches how the drive gets ready to burn. Nothing is burned, so "
                + "the disc stays blank. \(timeLeft(5 * (1 - shown.share)))"
            page.face.burned = 0
        case .slower?:
            let minutes: Double = plan.disc?.slower.minutes.double ?? 10
            let left: Double = shown.now.remaining_s.double.map { $0 / 60 } ?? minutes
            page.title = shown.stage == "erase" ? "Erasing the disc first" : "Asking for slower speeds"
            page.text = ["The drive goes through a burn with its laser on low, so nothing is burned.", shown.askedSoFar, timeLeft(left)]
                .filter { !$0.isEmpty }.joined(separator: " ")
            page.face.burned = 0
        case .tool(let tab)?:
            let names = ["erase": "Erasing the disc", "close": "Closing the disc"]
            page.title = (shown.record.exists ? nil : names[shown.stage]) ?? running.rawValue
            page.text = shown.share > 0 ? "\(percent(shown.share)) done." : "Getting ready."
            page.rows = [Deed("Show it") { self.show(self.running ?? tab) }]
            if running == .tune { rings(&page, shown) } else { progressOnDisc(&page, running, shown) }
        default:
            page.title = job == .count ? "Counting the errors" : job == .compare ? "Comparing every byte" : "Copying it to your Mac"
            let left = shown.now.remaining_s.double.map { timeLeft($0 / 60) } ?? "Getting ready."
            page.text = job == .compare ? "The disc is compared with “\(image?.lastPathComponent ?? "the image")”. \(left)"
                : "The disc is only read. \(left)"
            progressOnDisc(&page, running, shown)
        }
        if stopping { page.text = "Stopping, and saving what there is." }
        return page
    }

    private static let setUpNames = [
        "cold": "Burn it with the drive cold", "warm": "Burn it again with the drive warm", "trials": "Try its burn settings",
        "erase": "Erase all of it", "slower": "Ask it for slower speeds", "count": "Count the errors in every ring",
        "clear": "Erase it again, ready to use"]
    private static let burnNames = [
        "switches": "Find out what the hidden switches do", "warm": "Warm the drive up", "write": "Burn it",
        "verify": "Compare every byte", "quality": "Count the errors"]

    /// The steps that the tool has announced, with the one that it is at.
    private func steps(_ shown: Results, at now: String, share: Double, _ names: [String: String]) -> [Page.Step] {
        let all = shown.plan.steps.array.map { $0.key.string ?? "" }, current = all.firstIndex(of: now) ?? -1
        return shown.plan.steps.array.enumerated().map { n, step in
            var made = Page.Step(id: all[n], name: names[all[n]] ?? all[n], minutes: step.minutes.double ?? 0)
            if n < current {
                made.state = .done
                if let score = shown.tried[all[n]] { made.note = "error score \(Int(score.rounded()))" }
                if all[n] == "trials" { made.note = whatHelps(shown.trials) }
                if all[n] == "slower" { made.note = howSlow(shown.slower) }
            } else if n == current {
                made.state = .now
                made.note = percent(share)
            } else {
                made.note = "\(max(1, Int(made.minutes.rounded()))) min"
            }
            return made
        }
    }

    /// What came of trying the switches of the drive, in a few words.
    private func whatHelps(_ trials: JSON) -> String {
        guard trials.exists else { return "" }
        let names = switchNames, helps = trials.on.array.compactMap(\.string).map { names[$0] ?? $0 }
        return helps.isEmpty ? "none of them helps" : "\(helps.listed) \(helps.count == 1 ? "helps" : "help")"
    }

    /// The same for asking it for less than it lists.
    private func howSlow(_ found: JSON) -> String {
        guard let slowest = found.slowest_x.double else { return "" }
        let works = found.works.array.compactMap(\.double).map { "\($0.short)x" }
        return works.isEmpty ? "\(slowest.short)x is the slowest" : "it also does \(works.listed)"
    }

    /// "50 minutes", "an hour and 20 minutes" or "2 hours"
    private func inWords(_ minutes: Int) -> String {
        if minutes < 75 { return "\(minutes) minutes" }
        let hours = minutes / 60, rest = minutes % 60, whole = hours == 1 ? "an hour" : "\(hours) hours"
        return rest == 0 ? whole : "\(whole) and \(rest) minutes"
    }

    /// Whether this is one of the drives with SmartBurn, HyperTuning and so on.
    private var hasHyperTuning: Bool { (plan.disc?.info.switches.array ?? []).contains { $0.key.string == "a" } }

    private func percent(_ share: Double) -> String { "\(Int((100 * min(max(share, 0), 1)).rounded(.down)))%" }

    private func timeLeft(_ minutes: Double) -> String {
        if minutes < 1 { return "Less than a minute left." }
        let whole = Int(minutes > 17 ? (minutes / 5).rounded() * 5 : minutes.rounded())
        return whole == 1 ? "About a minute left." : "About \(whole) minutes left."
    }

    private func progressOfBurn(_ page: inout Page, _ running: Tab, _ shown: Results) {
        let burn = results[.burn] ?? Results()
        let isBefore = ["switches", "warm"].contains(shown.stage)
        let now = running == .compare ? "verify" : running == .quality ? "quality" : isBefore ? shown.stage : "write"
        page.about = "\(whatToBurn) on a \(plan.kind)"
        page.title = ["switches": "Finding out what the switches do", "warm": "Warming the drive up", "write": "Burning",
                      "verify": "Comparing every byte", "quality": "Counting the errors"][now] ?? ""
        guard burn.plan.exists else {
            page.title = "Getting ready"
            page.text = "The disc is taken from macOS first."
            return
        }
        page.steps = steps(burn, at: now, share: shown.share, Self.burnNames)
        var left = page.steps.filter { $0.state == .next }.map(\.minutes).reduce(0, +)
        if let step = page.steps.first(where: { $0.state == .now }) {
            let rest = step.minutes * (1 - shown.share)
            left += shown.now.remaining_s.double.map { $0 / 60 } ?? rest
        }
        page.text = "You can walk away. \(timeLeft(left))"
        page.note = burn.plan.text.string ?? ""
        if shown.stage == "erase", running == .burn { page.title = "Erasing the disc first" }
        progressOnDisc(&page, running, shown)
        let last = burn.plan.last.array.compactMap(point)
        if !last.isEmpty, running == .quality { page.lines.append(DiscLine(name: "the last disc", points: last, isMain: false)) }
    }

    private func progressOfSetUp(_ page: inout Page, _ shown: Results) {
        page.title = "Getting to know your drive"
        guard shown.plan.exists else {
            page.text = "The disc is taken from macOS first."
            return
        }
        // The rings are burned and counted by one clock
        let minutes = Dictionary(shown.plan.steps.array.map { ($0.key.string ?? "", $0.minutes.double ?? 0) }, uniquingKeysWith: { $1 })
        let burned: Double = minutes["test"] ?? 0, counted: Double = minutes["count"] ?? 0
        let burning = max(0.1, min(0.9, burned / max(burned + counted, 0.1)))
        var share = shown.share
        if shown.todo == "test" { share = share / burning }
        if shown.todo == "count" { share = (share - burning) / (1 - burning) }
        let isTrying = shown.todo == "trials", trial = shown.trial.n.int ?? 0, all = shown.trial["count"].int ?? 0
        if isTrying {
            let done: Double = shown.stage == "erase" ? 0 : share
            share = (Double(trial) + done) / Double(max(all, 1))
        }
        var names = Self.setUpNames
        if hasHyperTuning { names["trials"] = "Try SmartBurn, HyperTuning and the like" }
        let speeds = shown.plan.speeds.array.compactMap(\.double).map { "\($0.short)x" }
        names["test"] = speeds.isEmpty ? "Burn rings at every speed" : "Burn rings at \(speeds.listed)"
        if minutes["cold"] == nil { names["warm"] = "Burn a part of it" }
        page.steps = steps(shown, at: shown.todo, share: share, names)
        var left = page.steps.filter { $0.state == .next }.map(\.minutes).reduce(0, +)
        if let step = page.steps.first(where: { $0.state == .now }) {
            if let seconds = shown.now.remaining_s.double, step.id == "test" || step.id == "count" {
                left += seconds / 60 - (step.id == "test" ? counted : 0)
            } else {
                left += step.minutes * (1 - share)
            }
        }
        page.text = "You only do this once, and you can walk away. \(timeLeft(left))"
        page.note = "Next, put in a blank DVD+R or DVD-R, and drop a file, a folder or a disc image on this window."
        if isTrying, all > 0 {
            let names = shown.trial.about.string.map { " \($0)" } ?? ""
            page.note = "Burn \(trial + 1) of \(all), with \(shown.trial.text.string ?? "").\(names) They go on and off to show which of "
                + "them leave fewer errors."
        }

        if shown.todo == "slower" {
            page.note = "The drive is asked for less than the slowest speed on its list, to see whether it goes along with that. The "
                + "laser stays on low, so nothing is burned. \(shown.askedSoFar)"
        }

        if shown.todo == "test" || shown.todo == "count" {
            rings(&page, shown)
        } else if shown.stage == "erase" {
            page.face.burned = shareInUse
            if shown.todo == "erase", shown.share > 0 {
                page.face.burnedFrom = shown.share
                page.mark = DiscMark(place: shown.share, text: "erasing here")
            }
        } else if let sector = shown.now.sector.double {
            page.face.burned = sector / Double(page.sectors)
            page.mark = DiscMark(place: page.face.burned, text: shown.stage == "count" ? "counting the errors" : "burning here")
        }
    }

    /// The rings of a test burn: those that are on the disc, and the errors in those that were counted.
    private func rings(_ page: inout Page, _ shown: Results) {
        let rings = shown.start.plan.array, scale = Double(shown.end) / Double(max(page.sectors, 1))
        let counting = shown.stage == "count" || shown.record.stripes.exists
        let now = counting ? rings.count - 1 : shown.stripe.n.int ?? -1
        page.face.rings = rings.prefix(now + 1).compactMap { ring -> DiscFace.Ring? in
            guard let from = ring[0].double, let to = ring[1].double, let way = ring[2].int else { return nil }
            return DiscFace.Ring(from: from * scale, to: to * scale, shade: .way(way))
        }
        let counted = shown.record.stripes.exists ? shown.record.stripes.array : shown.counted
        let ways = shown.record.ways.array, always = ways.first?.switches.array.count ?? 0     // the others try one more
        for (n, way) in ways.enumerated() where way.switches.array.count == always {
            let points = counted.filter { $0.way.int == n }.compactMap { stripe -> DiscLine.Point? in
                guard let at = stripe.at.double, let score = stripe.score.double else { return nil }
                return DiscLine.Point(place: at * scale, score: score)
            }
            let speed = way.x.double.map { "\($0.short)x" } ?? ""
            if !points.isEmpty { page.lines.append(DiscLine(name: speed, points: points, isMain: n == 0)) }
        }
        if running == nil { return }
        if counting {
            if counted.count < rings.count, let from = rings[counted.count][0].double {
                page.mark = DiscMark(place: from * scale, text: "counting here")
            }
        } else if rings.indices.contains(now), let to = rings[now][1].double {
            page.mark = DiscMark(place: to * scale, text: "burning here")
        }
    }

    /// How far it is, as a place on the disc.
    private func progressOnDisc(_ page: inout Page, _ running: Tab, _ shown: Results) {
        let sector = shown.now.sector.double, whole = Double(max(page.sectors, 1))
        guard running == .burn else {
            page.face.burned = shown.record.exists ? Double(shown.end) / whole : shareInUse
            let words: [Tab: String] = [.compare: "comparing here", .quality: "counting here", .copy: "copying here"]
            if let sector { page.mark = DiscMark(place: sector / whole, text: words[running] ?? "reading here") }
            if running == .quality {
                errors(&page, (0..<48).map { shown.curve[$0] }, lost: shown.lost, sectors: shown.end, name: "this disc")
            }
            return
        }
        if shown.stage == "erase" { page.face.burned = shareInUse }
        guard shown.record.exists, ["write", "count", "close"].contains(shown.stage) else { return }
        page.face.burned = shown.stage == "close" ? Double(shown.end) / whole : (sector ?? 0) / whole
        var points: [DiscLine.Point] = []           // what was found on the way
        for stretch in shown.stretches {
            guard let start = stretch.start.double, let until = stretch.until.double, let score = stretch.score.double else { continue }
            points.append(DiscLine.Point(place: (start + until) / 2 / whole, score: score))
            page.face.rings.append(DiscFace.Ring(from: start / whole, to: until / whole, shade: .score(score)))
        }
        if !points.isEmpty { page.lines = [DiscLine(name: "", points: points)] }
        let speed = shown.stretches.last?.next_x.double ?? shown.start.requested_x.double
        let burning = speed.map { "burning here at \($0.short)x" } ?? "burning here"
        let text = shown.stage == "close" ? "closing the disc" : shown.stage == "count" ? "counting the errors" : burning
        page.mark = DiscMark(place: page.face.burned, text: text)
    }

    /// Draws the errors that a scan found on the disc. It has a score for each of so many equal parts.
    private func errors(_ page: inout Page, _ parts: [Double?], lost: Set<Int>, sectors: Int, name: String) {
        let scanned = Double(sectors) / Double(max(page.sectors, 1)), share = scanned / Double(max(parts.count, 1))
        page.face.show(parts, lost: lost, on: scanned)
        // As a line it is a little smoother than it was measured. With little on the disc, all of it would be a scribble
        let whole = max(share * Double(parts.count), 0.01), step = min(8, max(1, Int((0.6 / whole).rounded(.up))))
        var means: [DiscLine.Point] = []
        for start in stride(from: 0, to: parts.count, by: step) {
            let found = parts[start..<min(start + step, parts.count)].compactMap { $0 }
            if found.isEmpty { continue }
            let middle = Double(start) + Double(step) / 2, sum = found.reduce(0, +)
            means.append(DiscLine.Point(place: middle * share, score: sum / Double(found.count)))
        }
        var points: [DiscLine.Point] = []
        for (n, mean) in means.enumerated() {
            let around = means[max(0, n - 1)...min(means.count - 1, n + 1)].map(\.score), sum = around.reduce(mean.score, +)
            points.append(DiscLine.Point(place: mean.place, score: sum / Double(around.count + 1)))
        }
        if !points.isEmpty { page.lines.append(DiscLine(name: name, points: points)) }
    }

    private func point(_ pair: JSON) -> DiscLine.Point? {
        guard let place = pair[0].double, let score = pair[1].double else { return nil }
        return DiscLine.Point(place: place, score: score)
    }

    // MARK: - what came of it

    private func pageOfResult(_ job: Job) -> Page? {
        switch job {
        case .burn: return pageAfterBurn()
        case .setUp: return pageAfterSetUp()
        case .count: return pageAfterCount()
        case .compare: return pageAfterReading(.compare)
        case .copy, .copyOver: return pageAfterReading(.copy)
        case .switches: return pageAfterTellingApart()
        case .slower: return pageAfterAskingForLess()
        case .tool: return nil
        }
    }

    /// A page about what was done with a disc, whether that is still in the drive or not.
    private func pageAfter(_ shown: Results) -> Page {
        var page = Page()
        let type = shown.record.disc.type.string ?? disc
        page.face.medium = Medium(type)
        page.sectors = shown.record.room.int ?? room(for: shown.record.exists ? shown.end : 0, on: type)
        page.face.burned = shown.record.exists ? Double(shown.end) / Double(page.sectors) : shareInUse
        page.others = [takingOut]
        return page
    }

    private func failure(_ problem: String, _ shown: Results) -> Page {
        var page = pageAfter(shown)
        page.about = drive?.name ?? ""
        page.title = problem == "stopped" ? "Stopped" : "That did not work"
        page.text = problem == "stopped" ? "Nothing came of it yet." : problem.sentence
        page.main = Deed("OK") { self.forgetJob(keepingContents: true) }
        return page
    }

    private func pageAfterBurn() -> Page? {
        guard let shown = results[.burn] else { return nil }
        let record = shown.record, burn = record.burn
        guard burn.exists else { return shown.problem.map { failure($0, shown) } }
        var page = pageAfter(shown)
        let kind = Medium.name(record.disc.type.string ?? "disc")
        let seconds = ["ready_s", "write_s", "close_s"].compactMap { burn[$0].double }.reduce(0, +)
        page.about = "\(whatToBurn) on a \(kind)" + (seconds >= 90 ? ", \(Int((seconds / 60).rounded())) minutes" : "")
        if record.stopped.exists {
            page.title = "Not finished"
            page.text = record.summary.string ?? ""
            page.face.burned = (record.disc.blocks.double ?? 0) / Double(max(page.sectors, 1))
            page.main = Deed("Try again on another disc") { self.burnAnother() }
            return page
        }
        let after = record.after.array, compared = after.first { $0.test.string == "verify" }
        let counted = after.first { $0.test.string == "quality" }, verdict = record.auto.verdict
        let isRight = compared?.title.string == "Identical"
        page.title = verdict.title.string ?? (isRight ? "Every byte is right" : compared?.title.string ?? "Burned")
        if verdict.exists {
            page.text = (isRight ? "Every byte is right. " : "") + (verdict.short.string ?? verdict.reason.string ?? "")
        } else {
            var said: [String] = []
            if !isRight, let reason = compared?.reason.string { said.append(reason) }
            if let counted { said.append("\(counted.title.string ?? ""). \(counted.reason.string ?? "")") }
            if let theirs = record.others.text.string { said.append(theirs) }
            page.text = said.isEmpty ? record.summary.string ?? "" : said.joined(separator: " ")
        }
        if let score = record.score.double {
            let before = shown.plan.before.array.compactMap(\.double)
            if !before.isEmpty { page.scores = Array((before + [score]).suffix(6)) }
        }
        let lessons = [record.auto.lesson.string, shown.signs.verdict.title.string?.sentence].compactMap { $0 }
        if !lessons.isEmpty { page.lesson = (title: "What this disc taught it", text: lessons.joined(separator: " ")) }
        page.main = Deed("Burn another copy") { self.burnAnother() }
        page.rows = rowsAboutResult(.quality, results[.quality]?.report == nil ? nil : shown)
        if let text = record.speed.sped_up.text.string { page.note = text.sentence }

        let last = shown.plan.last.array.compactMap(point)
        if !last.isEmpty { page.lines.append(DiscLine(name: "the last disc", points: last, isMain: false)) }
        if let scan = results[.quality], scan.record.curve.exists {
            errors(&page, scan.record.curve.array.map(\.double), lost: scan.lost, sectors: scan.end, name: "this disc")
        }
        return page
    }

    /// Where to see more of it, and how to share it.
    private func rowsAboutResult(_ tab: Tab, _ shown: Results?) -> [Deed] {
        guard let shown, let report = shown.report else { return [] }
        var rows = [Deed("See every graph") { self.show(tab) }]
        if shown.record.isWorthSharing, sharesResults != true { rows.append(Deed("Share what it found…") { self.share(report) }) }
        return rows
    }

    private func pageAfterSetUp() -> Page? {
        guard let shown = results[.tune] else { return nil }
        let learned = shown.setUp.record.learned
        guard learned.exists else { return shown.problem.map { failure($0, shown) } }
        var page = pageAfter(shown)
        page.about = "\(shown.record.disc.type.string.map { Medium.name($0) } ?? "Disc") in your \(drive?.name ?? "drive")"
        page.title = "Your drive is ready"
        page.text = shown.setUp.cold_start.text.string ?? "Burnish has seen how this drive burns."
        let theirs = shown.setUp.record.others.text.string.map { " " + $0 } ?? ""
        let trials = shown.setUp.record.trials, titles = switchTitles
        var more = trials.exists && trials.on.array.isEmpty ? " \(trials.text.string ?? "")" : ""
        for key in trials.on.array.compactMap(\.string) {
            guard let title = titles[key], title.contains(", probably ") else { continue }
            more += " \(title.replacingOccurrences(of: ", probably ", with: " is probably "))."
        }
        page.lesson = (title: "What this disc taught it",
                       text: "\(learned.verdict.title.string ?? ""). \(learned.verdict.reason.string ?? "")\(more)\(theirs)")
        page.note = "Next, put in a blank DVD+R or DVD-R, and drop a file, a folder or a disc image on this window."
        if hidesHyperTuning {
            page.note += " That disc also shows which of the drive’s hidden switches is HyperTuning, before anything is burned on it."
        }
        page.main = takingOut
        page.others = [Deed("Use this disc") { self.forgetJob() }]
        page.rows = rowsAboutResult(.tune, shown)
        page.sectors = max(shown.end, 1)            // the test fills the disc
        page.face.burned = 0
        rings(&page, shown)
        return page
    }

    private func pageAfterTellingApart() -> Page? {
        guard let shown = results[.drive] else { return nil }
        let verdict = shown.record.verdict
        guard verdict.exists else { return shown.problem.map { failure($0, shown) } }
        var page = pageAfter(shown)
        page.face.burned = 0
        page.about = "Blank \(Medium.name(shown.record.disc.type.string ?? "disc")) in your \(drive?.name ?? "drive")"
        page.title = verdict.title.string ?? ""
        page.text = verdict.lines.array.compactMap(\.string).joined(separator: "\n")
        if !hidesHyperTuning {
            page.note = "From now on Burnish calls them by these names. Auto burns your second disc of each kind with HyperTuning, and "
                + "keeps it on if that leaves fewer errors."
        }
        page.main = Deed("Use this disc") { self.forgetJob() }
        page.rows = [Deed("See what the drive did") { self.show(.drive) }]
        return page
    }

    private func pageAfterAskingForLess() -> Page? {
        guard let shown = results[.drive] else { return nil }
        let verdict = shown.record.verdict
        guard verdict.exists else { return shown.problem.map { failure($0, shown) } }
        var page = pageAfter(shown)
        page.face.burned = 0
        page.about = "Blank \(Medium.name(shown.record.disc.type.string ?? "disc")) in your \(drive?.name ?? "drive")"
        page.title = verdict.title.string ?? ""
        page.text = verdict.reason.string ?? ""
        page.main = Deed("OK") { self.forgetJob() }
        if !shown.record.works.array.isEmpty {
            page.rows = [Deed("Compare its speeds on this disc") {
                self.forgetJob()
                self.show(.tune)
            }]
        }
        return page
    }

    private func pageAfterCount() -> Page? {
        guard let shown = results[.quality] else { return nil }
        if let reason = shown.unsupported {
            var page = failure(reason, shown)
            page.title = "This drive does not count errors"
            page.rows = [Deed("Check the surface instead") { self.show(.surface) }]
            return page
        }
        let record = shown.record
        guard record.grade.exists else { return shown.problem.map { failure($0, shown) } }
        var page = pageAfter(shown)
        let name = record.label.string ?? discName, kind = Medium.name(record.disc.type.string ?? "disc")
        let holds = "\(kind) with \(Plot.size(Double(shown.end))) on it"
        page.about = name.map { "\($0), a \(holds)" } ?? holds
        page.title = record.advice.title.string ?? "Not finished"
        page.text = record.advice.reason.string ?? "The errors were only counted on a part of the disc."
        errors(&page, record.curve.array.map(\.double), lost: shown.lost, sectors: shown.end, name: "")
        let copy = Deed("Copy to a new disc") { self.copyToAnotherDisc() }
        let isFine = !record.advice.exists || record.advice.title.string == "This one is fine"
        page.main = isFine ? takingOut : copy
        page.others = isFine ? [] : [takingOut]
        page.rows = [Deed("Compare with an image…") { self.chooseToCompare() },
                     Deed("Copy to an image on your Mac…") { self.askWhereToCopy() }]
        if isFine { page.rows.append(copy) }
        page.rows.append(Deed("Count the errors again") { self.countErrors() })
        page.rows += rowsAboutResult(.quality, shown)
        return page
    }

    /// After comparing it with an image, or copying it to one.
    private func pageAfterReading(_ tab: Tab) -> Page? {
        guard let shown = results[tab] else { return nil }
        let verdict = shown.record.verdict
        guard verdict.exists else { return shown.problem.map { failure($0, shown) } }
        var page = pageAfter(shown)
        page.about = "\(Medium.name(shown.record.disc.type.string ?? "disc")) in your \(drive?.name ?? "drive")"
        page.text = verdict.reason.string ?? ""
        page.main = takingOut
        page.others = [Deed("Done") { self.forgetJob() }]
        if tab == .compare {
            page.title = verdict.title.string == "Identical" ? "It is the same" : verdict.title.string ?? ""
        } else {
            page.title = verdict.title.string == "Complete" ? "It is on your Mac" : "It could not all be read"
            if let made = shown.made {
                page.rows = [Deed("Show it in Finder") { self.reveal([made.path]) },
                             Deed("Burn it on a new disc") { self.goOnWithCopy(made) }]
            }
        }
        page.rows += rowsAboutResult(tab, shown)
        return page
    }

    // MARK: - a disc from the list

    private func pageOfOld(_ disc: JSON) -> Page {
        var page = Page()
        let end = disc.end.double ?? 0, date = String((disc.date.string ?? "").prefix(10))
        page.face.medium = Medium(disc.disc.string)
        page.sectors = max(disc.room.int ?? 0, 1)
        page.face.burned = end / Double(page.sectors)
        page.about = [disc.disc.string, disc.code.string, Self.day(date)].compactMap { $0 }.joined(separator: ", ")
        page.title = disc.name.string ?? ""
        page.text = disc.verdict.title.exists ? "\(disc.verdict.title.string ?? ""). \(disc.verdict.reason.string ?? "")"
            : "Its error score is \(Int((disc.score.double ?? 0).rounded())). 100 is about as much as a player should have to cope with."
        if let speed = disc.speed.string { page.lesson = (title: "How it was burned", text: speed.sentence) }
        let points = disc.curve.array.compactMap(point)
        page.lines = [DiscLine(name: "", points: points)]
        for (n, point) in points.enumerated() {         // each up to half-way to the next one
            let from = n == 0 ? 0 : (points[n - 1].place + point.place) / 2
            let to = n == points.count - 1 ? page.face.burned : (point.place + points[n + 1].place) / 2
            page.face.rings.append(DiscFace.Ring(from: from, to: to, shade: .score(point.score)))
        }
        page.main = Deed("Back") { self.old = nil }
        if let file = disc.file.string {
            page.rows = [Deed("Open the report") {
                NSWorkspace.shared.open(URL(fileURLWithPath: file.replacingOccurrences(of: ".json", with: ".html",
                                                                                      options: [.anchored, .backwards])))
            }, Deed("Show it in Finder") { self.reveal([file]) }]
        }
        return page
    }

    /// "24 December 2026" for 2026-12-24.
    static func day(_ date: String) -> String {
        let parts = date.split(separator: "-").compactMap { Int($0) }
        guard parts.count == 3, let day = Calendar(identifier: .gregorian).date(
            from: DateComponents(year: parts[0], month: parts[1], day: parts[2])) else { return date }
        return day.formatted(date: .long, time: .omitted)
    }

    // MARK: - sizes

    /// About how many sectors fit on a disc like this. A finished one only says how many it has.
    func room(for sectors: Int, on type: String? = nil) -> Int {
        let type = type ?? (plan.disc == nil ? disc : plan.kind) ?? ""
        let sizes = type.hasPrefix("CD") ? [359_844] : type.hasPrefix("BD") ? [12_219_392, 24_438_784] : [2_295_104, 4_173_824]
        return max(sectors, sizes.first { Double(sectors) <= 1.01 * Double($0) } ?? 0)
    }

    private var roomOnDisc: Int {
        if !plan.target.problem.exists, let room = plan.target.room.int, room > 0 { return room }
        return room(for: drive?.sectors ?? 0)
    }

    /// How much of the disc is in use, as far as macOS knows.
    private var shareInUse: Double { drive?.sectors.map { Double($0) / Double(max(roomOnDisc, 1)) } ?? 1 }
}

extension Medium {
    /// A disc as people say it: a DVD-RW, and not a DVD-RW sequential.
    static func name(_ type: String) -> String {
        let parts = type.split(separator: " ")
        return parts.prefix(parts.dropFirst().first == "DL" ? 2 : 1).joined(separator: " ")
    }
}
