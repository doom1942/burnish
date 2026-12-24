// Copyright 2026 Lance D'Souza
// Licensed under the Apache License, Version 2.0. See LICENSE.
// SPDX-License-Identifier: Apache-2.0

import AppKit
import SwiftUI

/// What a disc is made of. That decides its colours, and those of the window around it.
enum Medium: Equatable {
    case recordable, rewritable, recordableCD, pressed, none

    /// From what macOS or the tool calls it, such as DVD-RW.
    init(_ type: String?) {
        let type = type ?? ""
        if type.isEmpty {
            self = .none
        } else if type.contains("ROM") {
            self = .pressed
        } else if type.contains("RW") || type.contains("RAM") || type.contains("BD-RE") {
            self = .rewritable
        } else if type.hasPrefix("CD-R") {
            self = .recordableCD
        } else {
            self = type.contains("-R") || type.contains("+R") ? .recordable : .pressed
        }
    }
}

/// The colours of the window with the disc in it. They come from the disc.
struct Look: Equatable {
    let ground: Color, ink: Color, muted: Color, line: Color        // of the window
    let clear: Color, rim: Color                                    // of the plastic around what can be burned
    let base: Color, burned: Color, burnedToo: Color                // of what can be burned
    let strong: Color                                               // the disc again, where it has to stand out
    let warning: Color

    init(_ medium: Medium, isDark: Bool) {
        let disc: [UInt32], light: [UInt32], dark: [UInt32]
        switch medium {
        case .recordable, .none:
            disc = [0x6352B4, 0x33286E, 0x4A3D93]
            light = [0xE6E4EE, 0x1C1730, 0x575070, 0xC9C4DA, 0xD5D1E2, 0xBDB7D2]
            dark = [0x17142A, 0xF1EEFB, 0xACA6C6, 0x37315A, 0x2A2546, 0x4A4378, 0xC4B8FF]
        case .rewritable:
            disc = [0x7D7165, 0x3D362F, 0x5B5249]
            light = [0xE5E4E2, 0x211E1B, 0x5A5550, 0xCBC7C1, 0xD3CFC9, 0xBBB5AD]
            dark = [0x1D1A17, 0xF3F0EC, 0xB0A89F, 0x3D372F, 0x2E2924, 0x544C43, 0xD9C9B6]
        case .recordableCD:
            disc = [0x3F7D76, 0x1F4F48, 0x2F665F]
            light = [0xE1E9E8, 0x14211F, 0x4B5F5C, 0xC0CFCC, 0xCFDCDA, 0xB2C4C1]
            dark = [0x101B1A, 0xEAF3F1, 0x9DB2AE, 0x294039, 0x1D2C2A, 0x3A5650, 0x9ADDD3]
        case .pressed:
            disc = [0x7B8692, 0x56616C, 0x68737E]
            light = [0xE6E9ED, 0x171C22, 0x515B66, 0xC9CFD6, 0xD6DBE1, 0xBAC2CB]
            dark = [0x15191E, 0xEEF1F5, 0xA3ADB8, 0x303942, 0x232A32, 0x444F5A, 0xCFD9E3]
        }
        let window = (isDark ? dark : light).map { Color(hex: $0) }
        ground = window[0]
        ink = window[1]
        muted = window[2]
        line = window[3]
        clear = window[4]
        rim = window[5]
        base = Color(hex: disc[0])
        burned = Color(hex: disc[1])
        burnedToo = Color(hex: disc[2])
        strong = isDark ? window[6] : burned
        warning = Color(hex: isDark ? 0xFFB38F : 0x9C3510)
    }
}

/// Where things are on a disc, as shares of its radius. It is burned from the inside to the outside, and a ring
/// further out holds more.
enum Place {
    static let first = 0.40, last = 0.967

    static func radius(_ share: Double) -> Double {
        let inside = first * first, outside = last * last
        return (inside + min(max(share, 0), 1) * (outside - inside)).squareRoot()
    }
}

/// What there is to see on a disc. Places on it are shares of all that fits.
struct DiscFace: Equatable {
    enum Shade: Equatable {
        case score(Double)          // how many errors there are
        case way(Int)               // which of the speeds in a test it was burned at
        case lost                   // it could not be read
    }

    struct Ring: Equatable {
        let from: Double
        let to: Double
        let shade: Shade
    }

    var medium = Medium.none
    var burnedFrom = 0.0
    var burned = 0.0
    var rings: [Ring] = []

    /// Adds what a scan has found: an error score for each of so many equal parts, and the columns of a graph that
    /// have something unreadable in them. `share` is how much of the disc was scanned.
    mutating func show(_ scores: [Double?], lost: Set<Int>, on share: Double) {
        let part = share / Double(max(scores.count, 1)), column = share / Double(Plot.columns)
        for (n, score) in scores.enumerated() {
            if let score { rings.append(Ring(from: Double(n) * part, to: Double(n + 1) * part, shade: .score(score))) }
        }
        for n in lost.sorted() {
            rings.append(Ring(from: Double(n) * column, to: Double(n + 1) * column, shade: .lost))
        }
    }
}

/// A disc from below, as large as its view.
struct DiscPicture: View, Equatable {
    let face: DiscFace
    let look: Look
    var hole: Color?                // what is behind it, if that should not show through

    var body: some View {
        Drawing { pen, size in Self.draw(face, look, hole, pen, size) }
            .accessibilityHidden(true)
    }

    private static func draw(_ face: DiscFace, _ look: Look, _ hole: Color?, _ pen: Pen, _ size: CGSize) {
        let radius = Double(min(size.width, size.height)) / 2
        let x = Double(size.width) / 2, y = Double(size.height) / 2
        func circle(_ share: Double) -> Path {
            let r = share * radius
            return Path(ellipseIn: CGRect(x: x - r, y: y - r, width: 2 * r, height: 2 * r))
        }
        func ring(_ from: Double, _ to: Double, _ colour: Color) {
            if to > from { pen.stroke(circle((from + to) / 2), colour, width: (to - from) * radius) }
        }
        var round = Path(CGRect(origin: .zero, size: size))
        round.addPath(circle(0.127))
        pen.context.saveGState()
        pen.context.addPath(round.cgPath)
        pen.context.clip(using: .evenOdd)
        defer {
            pen.context.restoreGState()
            if let hole { pen.fill(circle(0.127), hole) }
            if face.medium == .none { pen.stroke(circle(0.127), look.rim, width: 1.5) }
        }
        if face.medium == .none {               // only where a disc would be
            pen.fill(circle(1), look.clear.opacity(0.45))
            pen.stroke(circle(Place.last), look.rim, width: 1.5, dash: [5, 6])
            pen.stroke(circle(Place.first), look.rim, width: 1.5, dash: [5, 6])
            return
        }
        var band = circle(Place.last)
        band.addPath(circle(Place.first - 0.014))
        pen.fill(circle(1), look.rim)
        pen.fill(band, look.base, evenOdd: true)
        ring(Place.radius(face.burnedFrom), Place.radius(face.burned), look.burned)
        for part in face.rings {                // each a little wider, so that no line shows between them
            let from = Place.radius(part.from), to = Place.radius(part.to) + 0.4 / radius
            ring(from, part.shade == .lost ? max(to, from + 2 / radius) : to, colour(part.shade, look))
        }
        if radius > 100 {
            for n in 1..<12 {
                let share = Place.first + (Place.last - Place.first) * Double(n) / 12
                pen.stroke(circle(share), Color.white.opacity(0.05), width: 1)
            }
        }
        if let light {
            var data = circle(Place.last)
            data.addPath(circle(Place.first))
            pen.context.saveGState()
            pen.context.addPath(data.cgPath)
            pen.context.clip(using: .evenOdd)
            pen.context.draw(light, in: CGRect(x: x - radius, y: y - radius, width: 2 * radius, height: 2 * radius))
            pen.context.restoreGState()
        }
        pen.fill(circle(Place.first - 0.012), look.clear)
        pen.stroke(circle(0.27), look.rim, width: max(1, 0.008 * radius))
    }

    /// The more errors, the lighter. Above what a player should have to cope with it is orange.
    private static func colour(_ shade: DiscFace.Shade, _ look: Look) -> Color {
        switch shade {
        case .score(let score):
            if score > 100 { return Color(hex: 0xFFAA78).opacity(min(0.8, 0.32 + (score - 100) / 320)) }
            return Color(hex: 0xE4DEFF).opacity(min(0.36, max(0, (score - 35) / 180)))
        case .way(let n):
            return n % 3 == 0 ? look.burned : n % 3 == 1 ? look.burnedToo : look.burned.opacity(0.6)
        case .lost: return Ink.bad
        }
    }

    /// The light that falls on a disc: two soft beams, opposite each other. It is worked out once, dot by dot.
    private static let light: CGImage? = {
        let size = 400, beam = 34.0, wide = 25.0                    // degrees
        var dots = [UInt8](repeating: 0, count: 4 * size * size)
        for row in 0..<size {
            for column in 0..<size {
                let x = Double(column) + 0.5 - Double(size) / 2, y = Double(row) + 0.5 - Double(size) / 2
                let turn = (atan2(x, y) * 180 / Double.pi - beam + 540).truncatingRemainder(dividingBy: 180)
                let near = max(0, 1 - min(turn, 180 - turn) / wide)
                let value = UInt8(255 * 0.15 * near * near * (3 - 2 * near))
                for n in 0..<4 { dots[4 * (row * size + column) + n] = value }      // white, and as clear as it is dark
            }
        }
        guard let data = CGDataProvider(data: Data(dots) as CFData) else { return nil }
        return CGImage(width: size, height: size, bitsPerComponent: 8, bitsPerPixel: 32, bytesPerRow: 4 * size,
                       space: CGColorSpaceCreateDeviceRGB(),
                       bitmapInfo: CGBitmapInfo(rawValue: CGImageAlphaInfo.premultipliedLast.rawValue),
                       provider: data, decode: nil, shouldInterpolate: true, intent: .defaultIntent)
    }()
}

/// The errors of one disc, from the inside to the outside.
struct DiscLine: Equatable {
    struct Point: Equatable {
        let place: Double
        let score: Double
    }

    var name = ""
    var points: [Point] = []
    var isMain = true
}

/// A place on the disc that there is something to say about.
struct DiscMark: Equatable {
    let place: Double
    let text: String
    var isPlan = false          // nothing has happened there yet
}

/// What is written on the large disc: how much fits where, and how many errors there are. It goes to the right
/// from the middle, as if the disc were cut open there.
struct DiscReading: View, Equatable {
    var lines: [DiscLine] = []
    var mark: DiscMark?
    var sectors = 0             // that fit on the disc, or none to leave out the sizes
    let look: Look

    var body: some View {
        Drawing { pen, size in Sketch(self, pen, size).draw() }
            .accessibilityElement(children: .ignore)
            .accessibilityLabel("Errors from the middle of the disc to its edge")
            .accessibilityValue(spoken)
    }

    /// The same for those who cannot see it.
    private var spoken: String {
        let said = lines.compactMap { line -> String? in
            let scores = line.points.map(\.score)
            guard let least = scores.min(), let most = scores.max() else { return nil }
            return "\(line.name.isEmpty ? "" : line.name + ": ")error score from \(Int(least)) to \(Int(most))"
        }
        return said.isEmpty ? mark?.text ?? "" : said.joined(separator: ", ")
    }

    /// One drawing of it.
    private struct Sketch {
        let reading: DiscReading
        let pen: Pen
        let radius: Double, x0: Double, y0: Double
        let unit: Double                // how high one point of the error score is
        let curves: [[CGPoint]]         // the lines, in the order of `reading.lines`
        let inked: [CGPoint]            // where they go between those points too, to keep words clear of them

        init(_ reading: DiscReading, _ pen: Pen, _ size: CGSize) {
            self.reading = reading
            self.pen = pen
            let radius = Double(min(size.width, size.height)) / 2
            let x0 = Double(size.width) / 2, y0 = Double(size.height) / 2
            let highest = reading.lines.flatMap(\.points).map(\.score).max() ?? 0
            let unit = min(1.4 * radius / 470, 0.6 * radius / max(highest, 1))
            let curves = reading.lines.map { line in
                line.points.map { CGPoint(x: x0 + Place.radius($0.place) * radius, y: y0 - $0.score * unit) }
            }
            var inked: [CGPoint] = []
            for curve in curves {
                for (one, next) in zip(curve, curve.dropFirst()) {
                    let wide = Double(next.x - one.x), high = Double(next.y - one.y)
                    let count = max(4, Int(hypot(wide, high) / 3))
                    for n in 0...count {
                        let t = Double(n) / Double(count), rise = t * t * (3 - 2 * t)
                        inked.append(CGPoint(x: Double(one.x) + t * wide, y: Double(one.y) + rise * high))
                    }
                }
            }
            if reading.sectors > 0 {
                let from = x0 + Place.radius(0) * radius, to = x0 + Place.radius(1) * radius
                for x in stride(from: from, through: to, by: 6) { inked.append(CGPoint(x: x, y: y0)) }
            }
            if let mark = reading.mark {            // and the line that goes up to what the mark says
                let x = x0 + Place.radius(mark.place) * radius, tall = 160 * radius / 470
                for up in stride(from: 6, through: tall, by: 6) { inked.append(CGPoint(x: x, y: y0 - up)) }
            }
            self.inked = inked
            self.curves = curves
            self.radius = radius
            self.x0 = x0
            self.y0 = y0
            self.unit = unit
        }

        func draw() {
            var written: [CGRect] = []
            if reading.sectors > 0 { axis(&written) }
            if curves.contains(where: { !$0.isEmpty }) { limit(&written) }
            for (line, curve) in zip(reading.lines, curves) where !line.isMain { trace(curve, Color(hex: 0xB9ACF7), 2) }
            for (line, curve) in zip(reading.lines, curves) where line.isMain { trace(curve, .white, 3) }
            for (n, line) in reading.lines.enumerated() where !line.name.isEmpty { name(n, &written) }
            if let mark = reading.mark { point(at: mark, &written) }
        }

        private func across(_ place: Double) -> Double { x0 + Place.radius(place) * radius }

        /// A small disc has less room for words.
        private var isSmall: Bool { radius < 280 }

        /// How much fits up to where. From the edge inwards, because a number that has no room is left out, and the
        /// last one says in what.
        private func axis(_ written: inout [CGRect]) {
            var line = Path(), ticks = Path(), free = Place.last * radius + x0 - 4
            line.move(to: CGPoint(x: across(0), y: y0))
            line.addLine(to: CGPoint(x: across(1), y: y0))
            pen.stroke(line, .white.opacity(0.55), width: 1)
            for tick in Plot.sizes(sectors: reading.sectors).reversed() {
                let x = across(tick.share), size: CGFloat = isSmall ? 11 : 12.5
                let width = pen.width(of: tick.text, size: size, weight: .medium)
                ticks.move(to: CGPoint(x: x, y: y0))
                ticks.addLine(to: CGPoint(x: x, y: y0 + 7))
                let left = max(across(0), (written.isEmpty ? min(x + width / 2, free) : x + width / 2) - width)
                if left + width > free { continue }
                pen.write(tick.text, x: left, y: y0 + 19, .left, .white, size: size, weight: .medium)
                written.append(CGRect(x: left, y: y0 + 10, width: width, height: 18))
                free = left - 7
            }
            pen.stroke(ticks, .white.opacity(0.7), width: 1)
        }

        /// The error score that a player should be able to cope with.
        private func limit(_ written: inout [CGRect]) {
            let height = 100 * unit, edge = Place.last * radius
            let end = x0 + (edge * edge - height * height).squareRoot()
            var line = Path()
            line.move(to: CGPoint(x: across(0), y: y0 - height))
            line.addLine(to: CGPoint(x: end, y: y0 - height))
            pen.stroke(line, .white.opacity(0.65), width: 1, dash: [4, 5])
            write(isSmall ? "limit" : "100, about the limit",
                  [(end - 14, y0 - height - 12, .right), (end - 14, y0 - height + 12, .right),
                   (across(0) + 8, y0 - height - 12, .left), (across(0) + 8, y0 - height + 12, .left)],
                  size: isSmall ? 11 : 12.5, weight: .medium, .white, &written)
        }

        /// A line through these points.
        private func trace(_ curve: [CGPoint], _ colour: Color, _ width: Double) {
            guard let first = curve.first else { return }
            var path = Path()
            if curve.count == 1 { path.addEllipse(in: CGRect(x: first.x - 2, y: first.y - 2, width: 4, height: 4)) }
            path.move(to: first)
            for (one, next) in zip(curve, curve.dropFirst()) {
                let half = (one.x + next.x) / 2
                path.addCurve(to: next, control1: CGPoint(x: half, y: one.y), control2: CGPoint(x: half, y: next.y))
            }
            stroke(path, colour, width)
        }

        /// Past the edge of the disc a line is as dark as the text, because the window is as light as the line.
        private func stroke(_ path: Path, _ colour: Color, _ width: Double, dash: [CGFloat] = []) {
            let r = Place.last * radius
            let disc = Path(ellipseIn: CGRect(x: x0 - r, y: y0 - r, width: 2 * r, height: 2 * r))
            pen.context.saveGState()
            pen.context.addPath(disc.cgPath)
            pen.context.clip()
            pen.stroke(path, colour, width: width, dash: dash)
            pen.context.restoreGState()
            var outside = Path(CGRect(x: 0, y: 0, width: 2 * x0, height: 2 * y0))
            outside.addPath(disc)
            pen.context.saveGState()
            pen.context.addPath(outside.cgPath)
            pen.context.clip(using: .evenOdd)
            pen.stroke(path, reading.look.ink, width: width, dash: dash)
            pen.context.restoreGState()
        }

        /// Writes the name of a line next to it: above the one with more errors, and below the other one.
        private func name(_ n: Int, _ written: inout [CGRect]) {
            let curve = curves[n], line = reading.lines[n]
            guard curve.count > 1 else { return }
            func average(_ n: Int) -> Double {
                let heights = curves[n].map { Double($0.y) }
                return heights.isEmpty ? 0 : heights.reduce(0, +) / Double(heights.count)
            }
            let isHighest = curves.indices.allSatisfy { average(n) <= average($0) }         // y grows downwards
            var spots: [(Double, Double, Pen.Side)] = []
            for isAbove in [isHighest, !isHighest] {
                for share in [0.62, 0.45, 0.3, 0.75, 0.15] {
                    let near = Int(share * Double(curve.count - 1)), around = max(0, near - 3)...min(curve.count - 1, near + 3)
                    let heights = around.map { Double(curve[$0].y) }
                    let y = isAbove ? (heights.min() ?? 0) - 15 : (heights.max() ?? 0) + 16
                    spots.append((Double(curve[near].x), y, .middle))
                }
            }
            write(line.name, spots, size: isSmall ? 11.5 : 13, weight: .semibold, line.isMain ? .white : Color(hex: 0xD3CAFF),
                  &written)
        }

        private func point(at mark: DiscMark, _ written: inout [CGRect]) {
            let x = across(mark.place), isRight = mark.place < 0.25
            let side: Pen.Side = isRight ? .left : .right, start = isRight ? x + 10 : x - 10
            let spots = [74.0, 112, 150, 188, 226, 264].map { (start, y0 - $0 * radius / 470, side) }
            let y = write(mark.text, spots, size: isSmall ? 11.5 : 13, weight: .semibold, .white, &written)
            var line = Path()
            line.move(to: CGPoint(x: x, y: y0))
            line.addLine(to: CGPoint(x: x, y: y - 8))
            stroke(line, .white, 2, dash: mark.isPlan ? [5, 5] : [])
            if mark.isPlan {
                let r = Place.radius(mark.place) * radius
                let ring = Path(ellipseIn: CGRect(x: x0 - r, y: y0 - r, width: 2 * r, height: 2 * r))
                pen.stroke(ring, .white.opacity(0.5), width: 1.5, dash: [5, 6])
            }
        }

        /// Writes in the first of these places where nothing is in the way, or else where the least is. Returns
        /// how far down that is.
        @discardableResult
        private func write(_ text: String, _ spots: [(Double, Double, Pen.Side)], size: CGFloat, weight: NSFont.Weight,
                           _ colour: Color, _ written: inout [CGRect]) -> Double {
            let width = pen.width(of: text, size: size, weight: weight), edge = Place.last * radius - 6
            var best: (cost: Int, box: CGRect, spot: (Double, Double, Pen.Side))?
            for (n, spot) in spots.enumerated() {
                let left = spot.2 == .left ? spot.0 : spot.2 == .middle ? spot.0 - width / 2 : spot.0 - width
                let box = CGRect(x: left - 3, y: spot.1 - 9, width: width + 6, height: 18)
                var cost = n
                cost += min(90, 5 * inked.filter { box.insetBy(dx: 0, dy: -3).contains($0) }.count)
                cost += 100 * written.filter { $0.intersects(box) }.count
                let corners = [box.minX, box.maxX].flatMap { x in [box.minY, box.maxY].map { CGPoint(x: x, y: $0) } }
                cost += 50 * corners.filter { hypot(Double($0.x) - x0, Double($0.y) - y0) > edge }.count
                if cost < best?.cost ?? .max { best = (cost, box, spot) }
            }
            guard let best else { return y0 }
            pen.write(text, x: best.spot.0, y: best.spot.1, best.spot.2, colour, size: size, weight: weight)
            written.append(best.box)
            return best.spot.1
        }
    }
}

/// How the discs of one kind have come out, one after the other.
struct ScoreStrip: View, Equatable {
    let scores: [Double]
    let look: Look

    var body: some View {
        Drawing { pen, size in draw(pen, size) }
            .frame(height: 142)
            .accessibilityElement(children: .ignore)
            .accessibilityLabel("Error scores of your discs of this kind")
            .accessibilityValue(scores.map { "\(Int($0.rounded()))" }.joined(separator: ", "))
    }

    private func draw(_ pen: Pen, _ size: CGSize) {
        let width = Double(size.width), room = Double(size.height) - 60
        let top = max(130, (scores.max() ?? 0) * 1.05), apart = (width - 44) / Double(max(scores.count, 1))
        func height(_ score: Double) -> Double { 18 + (1 - score / top) * room }
        let points = scores.enumerated().map { CGPoint(x: 22 + apart * (Double($0.offset) + 0.5), y: height($0.element)) }

        var limit = Path()
        limit.move(to: CGPoint(x: 0, y: height(100)))
        limit.addLine(to: CGPoint(x: width, y: height(100)))
        pen.stroke(limit, look.muted, width: 1, dash: [3, 4])
        let isCrowded = (points.last.map { Double($0.y) < height(100) + 6 && Double($0.y) > height(100) - 40 }) ?? false
        pen.write("players cope up to here", x: isCrowded ? 0 : width, y: height(100) - 11, isCrowded ? .left : .right,
                  look.muted, size: 12)

        var path = Path()
        if let first = points.first { path.move(to: first) }
        for (one, next) in zip(points, points.dropFirst()) {
            let half = (one.x + next.x) / 2
            path.addCurve(to: next, control1: CGPoint(x: half, y: one.y), control2: CGPoint(x: half, y: next.y))
        }
        pen.stroke(path, look.base, width: 2)
        for (n, point) in points.enumerated() {
            let isLast = n == points.count - 1, r = isLast ? 15.0 : 11.0
            func dot(_ r: Double) -> Path {
                Path(ellipseIn: CGRect(x: Double(point.x) - r, y: Double(point.y) - r, width: 2 * r, height: 2 * r))
            }
            pen.fill(dot(r + 2), look.ground)
            pen.fill(dot(r), isLast ? look.strong : look.base)
            pen.fill(dot(r * 0.3), look.ground)
            pen.write("\(Int(scores[n].rounded()))", x: Double(point.x), y: Double(point.y) + r + 13, .middle, look.ink,
                      size: isLast ? 15 : 14, weight: isLast ? .semibold : .medium)
        }
    }
}
