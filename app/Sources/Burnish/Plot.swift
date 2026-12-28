// Copyright 2026 Lance D'Souza
// Licensed under the Apache License, Version 2.0. See LICENSE.
// SPDX-License-Identifier: Apache-2.0

import SwiftUI

/// Colours. The graphs stay dark in both appearances, like an instrument's screen.
enum Ink {
    static let accent = Color(hex: 0x6A4CE2)
    static let screen = Color(hex: 0x15131D)
    static let grid = Color(hex: 0x2B2838)
    static let tick = Color(hex: 0x918CA3)
    static let label = Color(hex: 0xEBE8F5)
    // One colour for each kind of measurement
    static let first = Color(hex: 0x9887EF)
    static let second = Color(hex: 0xE76624)
    static let speed = Color(hex: 0x00A888)
    static let jitter = Color(hex: 0xC03A94)
    static let other = Color(hex: 0xF2EFFB)     // another scan, over any of these
    // The disc map, in the order of the tool's classes: three grades, poor, unreadable
    static let rings = [Color(hex: 0x41376F), Color(hex: 0x7A68CF), Color(hex: 0xC9BFFA), Color(hex: 0xEB6263), Color(hex: 0xEFEFEF)]
    static let good = Color(hex: 0x0C8F75)
    static let slow = Color(hex: 0xD9A927)
    static let bad = Color(hex: 0xF0525F)
}

extension Color {
    init(hex: UInt32) {
        self.init(red: Double(hex >> 16 & 0xFF) / 255, green: Double(hex >> 8 & 0xFF) / 255, blue: Double(hex & 0xFF) / 255)
    }
}

extension Double {
    /// Up to two decimals, and no more than it needs.
    var short: String { formatted(.number.precision(.fractionLength(0...2))) }
}

/// One graph. Across is the disc from start to end, in 720 columns.
struct Plot: View {
    enum Marks {
        case bars([Int: Double], Color)
        case line([Int: Double], Color)
        case dots([(share: Double, value: Double)], Color)
    }

    struct Name: Identifiable {
        let text: String
        let colour: Color
        var id: String { text }
    }

    static let columns = 720

    var names: [Name]
    var note = ""
    var marks: [Marks] = []
    /// The lowest the top of the scale can be.
    var floor = 4.0
    /// The top of the scale, if that is always the same.
    var ceiling: Double?
    var unit = ""
    /// What one unit on the left is worth on the right, if there is a right scale.
    var right: Double?
    /// Leaves the room of a right scale empty, to line up with a graph that has one.
    var linesUp = false
    var limit: Double?
    var limitName = ""
    /// How far a burn or a scan is, as a share of the graph.
    var now: Double?
    /// Columns to mark because something in them could not be read.
    var lost = Set<Int>()
    var ticks: [(share: Double, text: String)]
    /// What to say about a column when the pointer is on it.
    var readout: ((Int) -> [String])?

    @State private var pointer: CGPoint?

    var body: some View {
        GeometryReader { space in
            Drawing { pen, size in draw(pen, size) }
                .overlay(alignment: .topLeading) { bubble(space.size) }
        }
        .background(Ink.screen)
        .clipShape(RoundedRectangle(cornerRadius: 8))
        .onContinuousHover { phase in
            if case .active(let point) = phase { pointer = point } else { pointer = nil }
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(names.map(\.text).joined(separator: ", "))
        .accessibilityValue(note)
    }

    // MARK: scales

    /// The smallest round number above `value` that splits into four round steps.
    static func roundTop(_ value: Double, whole: Bool) -> Double {
        guard value > 0 else { return 4 }
        let scale = pow(10, log10(value / 4).rounded(.down))
        for step in [1, 1.5, 2, 2.5, 3, 4, 5, 7.5, 10].map({ $0 * scale }) where 4 * step >= value {
            if !whole || step == step.rounded() { return 4 * step }
        }
        return 40 * scale
    }

    /// Sizes along the bottom, in GB or MB.
    static func sizes(sectors: Int) -> [(share: Double, text: String)] {
        let bytes = Double(max(sectors, 1)) * 2048
        let total = bytes >= 1e9 ? bytes / 1e9 : bytes / 1e6
        let scale = pow(10, log10(total).rounded(.down))
        let step = [0.1, 0.2, 0.25, 0.5, 1, 2].map { $0 * scale }.first { total / $0 <= 7 } ?? scale
        let last = Int(total / step + 0.0001)
        return (0...last).map { n in
            let value = Double(n) * step
            return (value / total, value.short + (n == last ? (bytes >= 1e9 ? " GB" : " MB") : ""))
        }
    }

    static func size(_ sectors: Double) -> String {
        let bytes = sectors * 2048
        return bytes >= 1e9 ? "\((bytes / 1e9).short) GB" : "\(Int((bytes / 1e6).rounded())) MB"
    }

    /// Where a column is on the disc, in words.
    static func place(_ column: Int, sectors: Int) -> String {
        let sector = Int((Double(column) + 0.5) / Double(columns) * Double(sectors))
        let megabytes = Double(sector) * 2048 / 1e6
        return "\(megabytes.formatted(.number.precision(.fractionLength(0)))) MB, sector \(sector.formatted())"
    }

    /// A line through these points, with a value for every column from the first to the last.
    static func line(through points: [(share: Double, value: Double)]) -> [Int: Double] {
        let points = points.sorted { $0.share < $1.share }
        var line: [Int: Double] = [:]
        for (one, next) in zip(points, points.dropFirst()) where next.share > one.share {
            for column in Int(one.share * Double(columns))...Int(next.share * Double(columns)) {
                let share = ((Double(column) + 0.5) / Double(columns) - one.share) / (next.share - one.share)
                line[column] = one.value + (next.value - one.value) * min(max(share, 0), 1)
            }
        }
        return line
    }

    private var top: Double {
        if let ceiling { return ceiling }
        var highest = floor
        for mark in marks {
            switch mark {
            case .bars(let values, _), .line(let values, _): highest = max(highest, (values.values.max() ?? 0) * 1.05)
            case .dots(let points, _): highest = max(highest, (points.map(\.value).max() ?? 0) * 1.05)
            }
        }
        return Self.roundTop(highest, whole: unit.isEmpty)
    }

    /// The part of the view that the marks are drawn in.
    private struct Area {
        let minX: Double, maxX: Double, minY: Double, maxY: Double
        var width: Double { maxX - minX }
        var height: Double { maxY - minY }

        func across(_ column: Int) -> Double { minX + (Double(column) + 0.5) / Double(Plot.columns) * width }
    }

    private func area(_ size: CGSize) -> Area {
        let beside = right == nil && !linesUp ? 16.0 : 50.0
        return Area(minX: 48, maxX: max(Double(size.width) - beside, 49), minY: 34, maxY: max(Double(size.height) - 24, 35))
    }

    // MARK: drawing

    private func draw(_ pen: Pen, _ size: CGSize) {
        let box = area(size), top = self.top
        func height(_ value: Double) -> Double { box.maxY - value / top * box.height }

        var grid = Path()
        for i in 0...4 {
            let value = top * Double(i) / 4, y = height(value).rounded() + 0.5
            grid.move(to: CGPoint(x: box.minX, y: y))
            grid.addLine(to: CGPoint(x: box.maxX, y: y))
            pen.write(value.short + unit, x: box.minX - 8, y: y, .right)
            if let right { pen.write((value * right).formatted(.number.precision(.fractionLength(1))), x: box.maxX + 8, y: y) }
        }
        var free = Double(size.width)                   // up to where there is room below the graph
        for tick in ticks.reversed() {
            let x = (box.minX + tick.share * box.width).rounded() + 0.5, wide = pen.width(of: tick.text, size: 11, weight: .regular)
            grid.move(to: CGPoint(x: x, y: box.minY))
            grid.addLine(to: CGPoint(x: x, y: box.maxY))
            let left = tick.share > 0.97 ? x - wide : tick.share < 0.01 ? x : x - wide / 2
            if left + wide > free { continue }
            pen.write(tick.text, x: left, y: box.maxY + 13)
            free = left - 6
        }
        pen.stroke(grid, Ink.grid, width: 1)

        for mark in marks {
            var path = Path()
            switch mark {
            case .bars(let values, let colour):
                for (column, value) in values where value > 0 {
                    path.move(to: CGPoint(x: box.across(column), y: box.maxY))
                    path.addLine(to: CGPoint(x: box.across(column), y: height(value)))
                }
                pen.bars(path, colour, width: box.width / Double(Self.columns) + 0.3)
            case .line(let values, let colour):
                var last: Int?
                for column in values.keys.sorted() {
                    let point = CGPoint(x: box.across(column), y: height(values[column] ?? 0))
                    if let last, column - last < Self.columns / 20 { path.addLine(to: point) } else { path.move(to: point) }
                    last = column
                }
                pen.stroke(path, colour, width: 2)
            case .dots(let points, let colour):
                let radius = points.count > 100 ? 2.2 : 3.8
                for point in points {
                    let x = box.minX + point.share * box.width, y = height(point.value)
                    path.addEllipse(in: CGRect(x: x - radius, y: y - radius, width: 2 * radius, height: 2 * radius))
                }
                pen.fill(path, colour.opacity(0.7))
            }
        }

        if !lost.isEmpty {
            var path = Path()
            for column in lost {
                path.move(to: CGPoint(x: box.across(column), y: box.minY))
                path.addLine(to: CGPoint(x: box.across(column), y: box.maxY))
            }
            pen.bars(path, Ink.rings[4], width: 2)
        }
        if let limit, limit <= top {
            var line = Path()
            line.move(to: CGPoint(x: box.minX, y: height(limit)))
            line.addLine(to: CGPoint(x: box.maxX, y: height(limit)))
            pen.stroke(line, Ink.tick, width: 1.5, dash: [6, 4])
            pen.write(limitName, x: box.maxX - 4, y: height(limit) - 9, .right)
        }
        if let now, (0...1).contains(now) {
            let x = box.minX + now * box.width, isLeft = now > 0.15
            var line = Path()
            line.move(to: CGPoint(x: x, y: box.minY))
            line.addLine(to: CGPoint(x: x, y: box.maxY))
            pen.stroke(line, Ink.label, width: 1.5, dash: [3, 4])
            pen.write("here now", x: isLeft ? x - 8 : x + 8, y: box.minY + 10, isLeft ? .right : .left, Ink.label, weight: .semibold)
        }
        if let column = hovered(pointer, box) {
            var line = Path()
            line.move(to: CGPoint(x: box.across(column), y: box.minY))
            line.addLine(to: CGPoint(x: box.across(column), y: box.maxY))
            pen.stroke(line, Ink.label.opacity(0.5), width: 1)
        }

        var x = 14.0
        for name in names {
            pen.fill(Path(roundedRect: CGRect(x: x, y: 13, width: 9, height: 9), cornerRadius: 2), name.colour)
            x += pen.write(name.text, x: x + 15, y: 17.5, .left, Ink.label, size: 12, weight: .semibold) + 34
        }
        let end = Double(size.width) - 14
        if end - pen.width(of: note, size: 12, weight: .regular) > x - 8 { pen.write(note, x: end, y: 17.5, .right, size: 12) }
    }

    // MARK: the readout under the pointer

    /// The column under the pointer, if there is anything to say about it.
    private func hovered(_ point: CGPoint?, _ box: Area) -> Int? {
        guard let point, let readout, Double(point.x) >= box.minX, Double(point.x) <= box.maxX else { return nil }
        let column = min(Self.columns - 1, Int((Double(point.x) - box.minX) / box.width * Double(Self.columns)))
        return (0...4).lazy.flatMap { [column - $0, column + $0] }.first { !readout($0).isEmpty }
    }

    @ViewBuilder private func bubble(_ size: CGSize) -> some View {
        let box = area(size)
        if let readout, let column = hovered(pointer, box) {
            let x = CGFloat(box.across(column)), after = x <= size.width / 2
            let lines = readout(column)
            VStack(alignment: .leading, spacing: 2) {
                ForEach(Array(lines.enumerated()), id: \.offset) { i, line in
                    Text(line)
                        .font(.system(size: 12, weight: i == 0 ? .semibold : .regular).monospacedDigit())
                        .foregroundColor(i == 0 ? Ink.label : Ink.tick)
                }
            }
            .fixedSize()
            .padding(.horizontal, 9)
            .padding(.vertical, 6)
            .background(Ink.grid, in: RoundedRectangle(cornerRadius: 6))
            // To the right of the line in the left half, and the other way round
            .frame(width: after ? nil : max(x - 12, 0), alignment: .trailing)
            .padding(.leading, after ? x + 12 : 0)
            .padding(.top, 40)
            .allowsHitTesting(false)
        }
    }
}

/// The disc from above, one ring for each stretch, in the colour of its worst reading.
struct DiscMap: View {
    let rings: [Int: Int]
    let classes: [String]

    private static let count = 40
    private static let hub: CGFloat = 24, edge: CGFloat = 58      // millimetres

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Drawing { pen, size in
                let scale = min(size.width, size.height) / 122
                let middle = CGPoint(x: size.width / 2, y: size.height / 2)
                func circle(_ radius: CGFloat) -> Path {
                    Path(ellipseIn: CGRect(x: middle.x - radius * scale, y: middle.y - radius * scale,
                                           width: 2 * radius * scale, height: 2 * radius * scale))
                }
                var disc = circle(60)
                disc.addPath(circle(7.5))
                pen.fill(disc, Ink.screen, evenOdd: true)
                let width = (Self.edge - Self.hub) / CGFloat(Self.count)
                for ring in 0..<Self.count {
                    let colour = rings[ring].map { Ink.rings[min($0, Ink.rings.count - 1)] } ?? Ink.grid
                    pen.stroke(circle(Self.hub + (CGFloat(ring) + 0.5) * width), colour, width: Double(width * scale) + 0.5)
                }
                pen.stroke(circle(17), Ink.grid, width: 1)
            }
            .frame(width: 184, height: 184)
            .frame(maxWidth: .infinity)
            .accessibilityLabel("Map of the disc, ring by ring")

            let found = Set(rings.values)
            if !found.isEmpty {
                HStack(spacing: 14) {
                    ForEach(classes.indices.filter { found.contains($0) }, id: \.self) { i in
                        HStack(spacing: 6) {
                            Circle().fill(Ink.rings[min(i, Ink.rings.count - 1)])
                                .overlay(Circle().stroke(Color.secondary.opacity(0.5), lineWidth: 0.5))
                                .frame(width: 9, height: 9)
                            Text(classes[i]).font(.system(size: 11)).foregroundStyle(.secondary)
                        }
                    }
                }
                .frame(maxWidth: .infinity)
            }
        }
    }
}

/// The disc from start to end as blocks, one for each column of a chart.
struct BlockMap: View {
    let state: [Int: Int]
    let sectors: Int
    let names: [String]

    private static let across = 40, down = 18
    @State private var pointer: CGPoint?

    private func area(_ size: CGSize) -> CGRect {
        CGRect(x: 14, y: 34, width: max(size.width - 28, 1), height: max(size.height - 48, 1))
    }

    private func hovered(_ point: CGPoint?, _ size: CGSize) -> Int? {
        let box = area(size)
        guard let point, box.contains(point) else { return nil }
        let column = min(Self.across - 1, Int((point.x - box.minX) / box.width * CGFloat(Self.across)))
        let row = min(Self.down - 1, Int((point.y - box.minY) / box.height * CGFloat(Self.down)))
        return row * Self.across + column
    }

    var body: some View {
        GeometryReader { space in
            Drawing { pen, size in
                let box = area(size)
                let width = box.width / CGFloat(Self.across), height = box.height / CGFloat(Self.down)
                for i in 0..<(Self.across * Self.down) {
                    let x = box.minX + CGFloat(i % Self.across) * width, y = box.minY + CGFloat(i / Self.across) * height
                    let cell = CGRect(x: x + 1, y: y + 1, width: width - 2, height: height - 2)
                    Self.draw(state[i], in: cell, pen)
                }
                pen.write("Surface", x: 14, y: 17.5, .left, Ink.label, size: 12, weight: .semibold)
                pen.write(note(size), x: Double(size.width) - 14, y: 17.5, .right, size: 12)
            }
            .onContinuousHover { phase in
                if case .active(let point) = phase { pointer = point } else { pointer = nil }
            }
            .frame(width: space.size.width, height: space.size.height)
        }
        .background(Ink.screen)
        .clipShape(RoundedRectangle(cornerRadius: 8))
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Surface map")
    }

    private func note(_ size: CGSize) -> String {
        if let block = hovered(pointer, size), let level = state[block], names.indices.contains(level) {
            return "\(Plot.place(block, sectors: sectors)): \(names[level])"
        }
        let megabytes = Double(sectors) * 2048 / 1e6 / Double(Plot.columns)
        return "each block is \(megabytes.formatted(.number.precision(.fractionLength(1)))) MB, from the start of the disc to the end"
    }

    /// Shape as well as colour, so the states can be told apart without colour.
    static func draw(_ level: Int?, in cell: CGRect, _ pen: Pen) {
        let shape = Path(roundedRect: cell, cornerRadius: 2)
        switch level {
        case 0: pen.fill(shape, Ink.good)
        case 1: pen.fill(shape, Ink.slow)
        case 2: pen.stroke(Path(roundedRect: cell.insetBy(dx: 1.25, dy: 1.25), cornerRadius: 2), Ink.slow, width: 2.5)
        case 3:
            pen.fill(shape, Ink.bad)
            let arm = min(cell.width, cell.height) * 0.28
            var cross = Path()
            cross.move(to: CGPoint(x: cell.midX - arm, y: cell.midY - arm))
            cross.addLine(to: CGPoint(x: cell.midX + arm, y: cell.midY + arm))
            cross.move(to: CGPoint(x: cell.midX + arm, y: cell.midY - arm))
            cross.addLine(to: CGPoint(x: cell.midX - arm, y: cell.midY + arm))
            pen.stroke(cross, Ink.screen, width: 2)
        case 4:
            pen.fill(shape, Ink.label)
            var slash = Path()
            slash.move(to: CGPoint(x: cell.minX + cell.width * 0.28, y: cell.maxY - cell.height * 0.22))
            slash.addLine(to: CGPoint(x: cell.maxX - cell.width * 0.28, y: cell.minY + cell.height * 0.22))
            pen.stroke(slash, Ink.screen, width: 2)
        default: pen.fill(shape, Ink.grid)
        }
    }
}
