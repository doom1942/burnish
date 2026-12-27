// Copyright 2026 Lance D'Souza
// Licensed under the Apache License, Version 2.0. See LICENSE.
// SPDX-License-Identifier: Apache-2.0

import AppKit
import SwiftUI

/// The window of the app, for what SwiftUI has no words for.
enum Windows {
    static weak var main: NSWindow?
}

/// Everything there is to see: the disc, or the advanced view with a screen for each thing. They share a toolbar, so that
/// nothing jumps when one gives way to the other.
struct MainWindow: View {
    @State private var isAdvanced = AppModel.shared.isAdvanced
    @State private var asksToSignIn = false

    var body: some View {
        Group {
            if isAdvanced { Workbench().environmentObject(AppModel.shared) } else { DiscView() }
        }
        .frame(minWidth: 1000, minHeight: 640)
        .toolbar {
            ToolbarItem(placement: .principal) { Choices() }
            ToolbarItemGroup(placement: .primaryAction) {
                MainButton()
                ViewSwitch()
            }
        }
        .toolbarBackground(.hidden, for: .windowToolbar)
        .onReceive(AppModel.shared.$isAdvanced) { isAdvanced = $0 }
        .onReceive(AppModel.shared.$signIn) { asksToSignIn = $0 != nil }
        .sheet(isPresented: $asksToSignIn) { SignInView().environmentObject(AppModel.shared).tint(Ink.accent) }
        .background(InWindow { window in
            window.titleVisibility = .hidden
            Windows.main = window
        })
    }
}

/// Tells which window a view is in.
struct InWindow: NSViewRepresentable {
    let found: (NSWindow) -> Void

    func makeNSView(context: Context) -> NSView { Finder(found) }
    func updateNSView(_ view: NSView, context: Context) {}

    private final class Finder: NSView {
        let found: (NSWindow) -> Void

        init(_ found: @escaping (NSWindow) -> Void) {
            self.found = found
            super.init(frame: .zero)
        }

        required init?(coder: NSCoder) { nil }

        override func viewDidMoveToWindow() {
            super.viewDidMoveToWindow()
            if let window { found(window) }
        }
    }
}

/// Moves the window by a place where there is nothing else to click on. The window's own setting for that must not be
/// changed while it is open: on macOS 26 that can crash the app.
private struct Handle: NSViewRepresentable {
    func makeNSView(context: Context) -> NSView { Mover() }
    func updateNSView(_ view: NSView, context: Context) {}

    private final class Mover: NSView {
        override func mouseDown(with event: NSEvent) { window?.performDrag(with: event) }
    }
}

/// The simple view: the disc in the drive, and what can be done with it. The window has the colours of the disc.
struct DiscView: View {
    private let model = AppModel.shared
    @StateObject private var stage = Stage(AppModel.shared)
    @Environment(\.colorScheme) private var scheme
    @Environment(\.accessibilityReduceMotion) private var isCalm
    @State private var isTarget = false

    /// Where things go. In a window of 1280 x 800 the disc has a radius of 470, and most of it can be seen.
    private struct Places {
        let radius: CGFloat, middle: CGPoint, left: CGFloat, top: CGFloat, width: CGFloat

        init(_ size: CGSize) {
            radius = max(200, min(0.5875 * size.height, (size.width - 446) / 1.638))
            middle = CGPoint(x: 0.638 * radius, y: 0.5375 * size.height)
            left = middle.x + radius + 56
            top = max(64, 0.16 * size.height)
            width = max(200, min(460, size.width - left - 50))
        }
    }

    var body: some View {
        let page = stage.page, look = Look(page.face.medium, isDark: scheme == .dark)
        GeometryReader { space in
            let places = Places(space.size)
            ZStack(alignment: .topLeading) {
                look.ground.animation(isCalm ? nil : .easeInOut(duration: 0.3), value: look)
                Handle()
                if stage.showsAll {
                    AllDiscs(discs: stage.discs, look: look)
                } else {
                    disc(page, look)
                        .frame(width: 2 * places.radius, height: 2 * places.radius)
                        .offset(x: places.middle.x - places.radius, y: places.middle.y - places.radius)
                        .allowsHitTesting(false)
                    ScrollView {
                        Words(page: page, look: look)
                            .padding(.top, places.top)
                            .padding(.bottom, 28)
                    }
                    .scrollIndicators(.never)
                    .frame(width: places.width)
                    .offset(x: places.left)
                }
            }
            .frame(width: space.size.width, height: space.size.height, alignment: .topLeading)
            .clipped()
        }
        .ignoresSafeArea()
        .foregroundColor(look.ink)
        .dropDestination(for: URL.self) { urls, _ in model.putOnDisc(urls) } isTargeted: { isTarget = $0 }
    }

    private func disc(_ page: Page, _ look: Look) -> some View {
        ZStack {
            if page.face.medium == .none {
                DiscPicture(face: DiscFace(), look: look).equatable()
            } else {
                ZStack {
                    DiscPicture(face: page.face, look: look).equatable()
                    DiscReading(lines: page.lines, mark: page.mark, sectors: page.sectors, look: look).equatable()
                }
                .transition(.move(edge: .leading))
            }
            if isTarget {
                Circle().strokeBorder(look.ink.opacity(0.8), lineWidth: 5).padding(-3)
            }
        }
        .animation(isCalm ? nil : .easeOut(duration: 0.45), value: page.face.medium == .none)
    }
}

// MARK: - What it says

/// The words next to the disc, and the buttons.
private struct Words: View {
    let page: Page
    let look: Look

    var body: some View {
        VStack(alignment: .leading, spacing: 24) {
            VStack(alignment: .leading, spacing: 12) {
                if !page.about.isEmpty { Text(page.about).font(.system(size: 14)).foregroundColor(look.muted) }
                Text(page.title)
                    .font(.system(size: 38, weight: .semibold))
                    .tracking(-0.8)
                    .lineLimit(4)
                    .accessibilityAddTraits(.isHeader)
                if !page.text.isEmpty { small(page.text, 16) }
                if !page.warning.isEmpty {
                    Label(page.warning, systemImage: "exclamationmark.triangle.fill")
                        .font(.system(size: 15, weight: .medium))
                        .foregroundColor(look.warning)
                }
            }
            if !page.steps.isEmpty { steps }
            if !page.items.isEmpty { items }
            if !page.scores.isEmpty { ScoreStrip(scores: page.scores, look: look).equatable() }
            if !page.lesson.text.isEmpty {
                line
                VStack(alignment: .leading, spacing: 6) {
                    Text(page.lesson.title).font(.system(size: 15, weight: .semibold))
                    small(page.lesson.text, 15)
                }
            }
            if !page.steps.isEmpty { note }
            buttons
            if !page.rows.isEmpty { rows }
            if page.steps.isEmpty { note }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .fixedSize(horizontal: false, vertical: true)
    }

    private var line: some View { look.line.frame(height: 1).accessibilityHidden(true) }

    private func small(_ text: String, _ size: CGFloat) -> some View {
        Text(text).font(.system(size: size)).foregroundColor(look.muted).lineSpacing(3).textSelection(.enabled)
    }

    @ViewBuilder private var note: some View {
        if !page.note.isEmpty {
            if !page.steps.isEmpty || page.rows.isEmpty { line }
            small(page.note, 15)
        }
    }

    private var steps: some View {
        VStack(alignment: .leading, spacing: 15) {
            ForEach(page.steps) { step in
                HStack(spacing: 12) {
                    mark(step.state).frame(width: 22, height: 22)
                    Text(step.name)
                        .fontWeight(step.state == .now ? .semibold : .regular)
                        .foregroundColor(step.state == .next ? look.muted : look.ink)
                    Spacer(minLength: 8)
                    Text(step.note).foregroundColor(look.muted).monospacedDigit()
                }
                .font(.system(size: 15))
                .accessibilityElement(children: .combine)
                .accessibilityValue(step.state == .done ? "done" : step.state == .now ? "now" : "")
            }
        }
    }

    @ViewBuilder private func mark(_ state: Page.Step.State) -> some View {
        switch state {
        case .done:
            Circle().fill(look.ink)
                .overlay(Image(systemName: "checkmark").font(.system(size: 10, weight: .bold)).foregroundColor(look.ground))
        case .now: Circle().strokeBorder(look.ink, lineWidth: 6)
        case .next: Circle().strokeBorder(look.muted, lineWidth: 1.5)
        }
    }

    /// What goes on the disc, as far as there is room to say it.
    private var items: some View {
        VStack(alignment: .leading, spacing: 9) {
            ForEach(page.items.prefix(6)) { item in
                HStack(spacing: 12) {
                    Text(item.name).lineLimit(1).truncationMode(.middle)
                    Spacer(minLength: 8)
                    Text(item.size).foregroundColor(look.muted).monospacedDigit()
                }
            }
            if page.items.count > 6 { Text("and \((page.items.count - 6).formatted()) more").foregroundColor(look.muted) }
        }
        .font(.system(size: 15))
    }

    private var buttons: some View {
        Flow(spacing: 10) {
            if let main = page.main {
                Button(main.name, action: main.run).buttonStyle(WideButton(look: look, isMain: true)).disabled(!main.isOn)
            }
            ForEach(page.others) { deed in
                Button(deed.name, action: deed.run).buttonStyle(WideButton(look: look, isMain: false)).disabled(!deed.isOn)
            }
        }
    }

    private var rows: some View {
        VStack(spacing: 0) {
            ForEach(page.rows) { deed in
                line
                Button(action: deed.run) {
                    HStack {
                        Text(deed.name).font(.system(size: 16, weight: .medium))
                        Spacer()
                        Image(systemName: "chevron.right").font(.system(size: 12, weight: .semibold)).foregroundColor(look.muted)
                    }
                    .frame(height: 45)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .disabled(!deed.isOn)
            }
            line
        }
    }
}

/// The buttons under the words. The main one is filled.
private struct WideButton: ButtonStyle {
    let look: Look
    let isMain: Bool
    @Environment(\.isEnabled) private var isEnabled

    func makeBody(configuration: Configuration) -> some View {
        let shape = RoundedRectangle(cornerRadius: 10)
        return configuration.label
            .font(.system(size: 16, weight: isMain ? .semibold : .medium))
            .foregroundColor(isMain ? look.ground : look.ink)
            .lineLimit(1)
            .padding(.horizontal, isMain ? 26 : 22)
            .frame(height: 46)
            .background(isMain ? look.ink : look.ink.opacity(configuration.isPressed ? 0.08 : 0), in: shape)
            .overlay(shape.strokeBorder(look.muted, lineWidth: isMain ? 0 : 1.5))
            .opacity(!isEnabled ? 0.4 : configuration.isPressed && isMain ? 0.8 : 1)
            .contentShape(shape)
    }
}

/// Puts views next to each other, and goes on below when there is no more room.
private struct Flow: Layout {
    let spacing: CGFloat

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let places = arrange(subviews, in: proposal.width ?? .infinity)
        let width = zip(places, subviews).map { $0.x + $1.sizeThatFits(.unspecified).width }.max() ?? 0
        let height = zip(places, subviews).map { $0.y + $1.sizeThatFits(.unspecified).height }.max() ?? 0
        return CGSize(width: width, height: height)
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        for (place, view) in zip(arrange(subviews, in: bounds.width), subviews) {
            view.place(at: CGPoint(x: bounds.minX + place.x, y: bounds.minY + place.y), proposal: .unspecified)
        }
    }

    private func arrange(_ subviews: Subviews, in width: CGFloat) -> [CGPoint] {
        var x: CGFloat = 0, y: CGFloat = 0, tallest: CGFloat = 0
        return subviews.map { view in
            let size = view.sizeThatFits(.unspecified)
            if x > 0, x + size.width > width {
                x = 0
                y += tallest + spacing
                tallest = 0
            }
            defer {
                x += size.width + spacing
                tallest = max(tallest, size.height)
            }
            return CGPoint(x: x, y: y)
        }
    }
}

// MARK: - All discs

/// Every disc that was burned or scanned, the latest on the right, each at the height of its error score.
private struct AllDiscs: View {
    @Environment(\.colorScheme) private var scheme
    let discs: [JSON]
    let look: Look

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("All discs").font(.system(size: 38, weight: .semibold)).tracking(-0.8).accessibilityAddTraits(.isHeader)
            Text(discs.isEmpty ? "Every disc that you burn or check ends up here, so that you can see them get better."
                 : "The lower a disc is, the fewer errors it has. Click on one to look at it.")
                .font(.system(size: 16)).foregroundColor(look.muted)
            GeometryReader { space in
                // With only a few of them they are larger
                shelf(Double(space.size.height), apart: min(230, max(148, space.size.width / CGFloat(max(discs.count, 5)))))
            }
        }
        .padding(EdgeInsets(top: 72, leading: 44, bottom: 24, trailing: 0))
    }

    /// How far down a disc with this error score is.
    private func height(_ score: Double, in height: Double) -> Double {
        let top = max(130, (discs.compactMap { $0.score.double }.max() ?? 0) * 1.03)
        return 60 + (1 - score / top) * (height - 160)
    }

    private func shelf(_ tall: Double, apart: CGFloat) -> some View {
        let all = Array(discs.enumerated()), limit = height(100, in: tall), size = 0.57 * apart
        return ScrollViewReader { scroller in
            ScrollView(.horizontal) {
                LazyHStack(spacing: 0) {
                    ForEach(all, id: \.offset) { n, disc in
                        ZStack(alignment: .topLeading) {
                            Drawing { pen, room in lines(n, tall, pen, room) }
                            Button { AppModel.shared.old = disc } label: { cell(disc, size, apart) }
                                .buttonStyle(.plain)
                                .offset(y: height(disc.score.double ?? 0, in: tall) - size / 2)
                        }
                        .frame(width: apart, height: tall)
                    }
                }
            }
            .onAppear { scroller.scrollTo(discs.count - 1, anchor: .trailing) }
        }
        .background(alignment: .top) {
            if !discs.isEmpty {
                Drawing { pen, room in
                    var line = Path()
                    line.move(to: CGPoint(x: 0, y: 1))
                    line.addLine(to: CGPoint(x: room.width, y: 1))
                    pen.stroke(line, look.muted.opacity(0.7), width: 1, dash: [4, 4])
                }
                .frame(height: 2)
                .offset(y: limit - 1)
            }
        }
        .overlay(alignment: .topTrailing) {
            if !discs.isEmpty {
                Text("100, about the limit for a player").font(.system(size: 13)).foregroundColor(look.muted)
                    .padding(.trailing, 24)
                    .offset(y: limit - 22)
                    .allowsHitTesting(false)
            }
        }
    }

    private func cell(_ disc: JSON, _ size: CGFloat, _ apart: CGFloat) -> some View {
        let colours = Look(Medium(disc.disc.string), isDark: scheme == .dark), name = disc.name.string ?? ""
        let score = Int((disc.score.double ?? 0).rounded())
        return VStack(spacing: 3) {
            DiscPicture(face: face(disc), look: colours, hole: look.ground).equatable().frame(width: size, height: size)
            Text("\(score)").font(.system(size: 17, weight: .semibold)).monospacedDigit().padding(.top, 5)
            Text(name).font(.system(size: 13)).foregroundColor(look.muted).lineLimit(1).truncationMode(.middle)
                .frame(width: apart - 14)
        }
        .frame(width: apart)
        .contentShape(Rectangle())
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("\(name), error score \(score)")
    }

    private func face(_ disc: JSON) -> DiscFace {
        var face = DiscFace(medium: Medium(disc.disc.string))
        face.burned = (disc.end.double ?? 0) / max(disc.room.double ?? 1, 1)
        let places = disc.curve.array.compactMap { $0[0].double }, scores = disc.curve.array.compactMap { $0[1].double }
        for (n, (place, score)) in zip(places, scores).enumerated() {
            let from = n == 0 ? 0 : (places[n - 1] + place) / 2, to = n == places.count - 1 ? face.burned : (place + places[n + 1]) / 2
            face.rings.append(DiscFace.Ring(from: from, to: to, shade: .score(score)))
        }
        return face
    }

    /// The way from the disc before it and to the one after it, if they are of the same kind.
    private func lines(_ n: Int, _ tall: Double, _ pen: Pen, _ room: CGSize) {
        let width = Double(room.width), half = width / 2
        func place(_ n: Int, _ x: Double) -> CGPoint {
            CGPoint(x: x, y: height(discs[n].score.double ?? 0, in: tall))
        }
        var way = Path()
        for (one, next, x) in [(n - 1, n, -half), (n, n + 1, half)] where areAlike(one, next) {
            let from = place(one, x), to = place(next, x + width)
            way.move(to: from)
            way.addCurve(to: to, control1: CGPoint(x: x + half, y: Double(from.y)), control2: CGPoint(x: x + half, y: Double(to.y)))
        }
        pen.stroke(way, look.base.opacity(0.55), width: 2)
    }

    private func areAlike(_ one: Int, _ other: Int) -> Bool {
        guard discs.indices.contains(one), discs.indices.contains(other) else { return false }
        let a = discs[one], b = discs[other]
        return a.burned.bool && b.burned.bool && a.code.string == b.code.string && a.disc.string == b.disc.string
            && a.drive.string == b.drive.string
    }
}
