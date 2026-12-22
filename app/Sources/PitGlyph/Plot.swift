// Copyright 2026 Lance D'Souza
// Licensed under the Apache License, Version 2.0. See LICENSE.
// SPDX-License-Identifier: Apache-2.0

import SwiftUI

/// Colours. The graphs stay dark in both appearances, like an instrument's screen.
enum Ink {
    static let accent = colour(0x6A4CE2)
    static let screen = colour(0x15131D)
    static let grid = colour(0x2B2838)
    static let tick = colour(0x918CA3)
    static let label = colour(0xEBE8F5)
    // One colour for each kind of measurement
    static let first = colour(0x9887EF)
    static let second = colour(0xE76624)
    static let speed = colour(0x00A888)
    // The disc map, in the order of the tool's classes: three grades, poor, unreadable
    static let rings = [colour(0x41376F), colour(0x7A68CF), colour(0xC9BFFA), colour(0xEB6263), colour(0xEFEFEF)]
    static let good = colour(0x0C8F75)
    static let slow = colour(0xD9A927)
    static let bad = colour(0xF0525F)

    private static func colour(_ hex: UInt32) -> Color {
        Color(red: Double(hex >> 16 & 0xFF) / 255, green: Double(hex >> 8 & 0xFF) / 255, blue: Double(hex & 0xFF) / 255)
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
    var unit = ""
    /// What one unit on the left is worth on the right, if there is a right scale.
    var right: Double?
    var limit: Double?
    var ticks: [(share: Double, text: String)]
    /// What to say about a column when the pointer is on it.
    var readout: ((Int) -> [String])?

    @State private var pointer: CGPoint?

    var body: some View {
        GeometryReader { space in
            Canvas { context, size in draw(context, size) }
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
    static func roundTop(_ value: Double) -> Double {
        guard value > 0 else { return 4 }
        let scale = pow(10, log10(value / 4).rounded(.down))
        for step in [1, 1.5, 2, 2.5, 3, 4, 5, 7.5, 10] where 4 * step * scale >= value {
            if step * scale >= 1 || scale < 1 { return 4 * step * scale }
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

    /// Where a column is on the disc, in words.
    static func place(_ column: Int, sectors: Int) -> String {
        let sector = Int((Double(column) + 0.5) / Double(columns) * Double(sectors))
        let megabytes = Double(sector) * 2048 / 1e6
        return "\(megabytes.formatted(.number.precision(.fractionLength(0)))) MB, sector \(sector.formatted())"
    }

    private var top: Double {
        var highest = floor
        for mark in marks {
            switch mark {
            case .bars(let values, _), .line(let values, _): highest = max(highest, (values.values.max() ?? 0) * 1.05)
            case .dots(let points, _): highest = max(highest, (points.map(\.value).max() ?? 0) * 1.05)
            }
        }
        return Self.roundTop(highest)
    }

    /// The part of the view that the marks are drawn in.
    private struct Area {
        let minX: Double, maxX: Double, minY: Double, maxY: Double
        var width: Double { maxX - minX }
        var height: Double { maxY - minY }

        func across(_ column: Int) -> Double { minX + (Double(column) + 0.5) / Double(Plot.columns) * width }
    }

    private func area(_ size: CGSize) -> Area {
        let beside = right == nil ? 16.0 : 50.0
        return Area(minX: 48, maxX: max(Double(size.width) - beside, 49), minY: 34, maxY: max(Double(size.height) - 24, 35))
    }

    // MARK: drawing

    private func draw(_ context: GraphicsContext, _ size: CGSize) {
        let box = area(size), top = self.top
        func height(_ value: Double) -> Double { box.maxY - value / top * box.height }
        func write(_ text: String, _ point: CGPoint, _ anchor: UnitPoint) {
            context.draw(Text(text).font(.system(size: 11).monospacedDigit()).foregroundColor(Ink.tick), at: point, anchor: anchor)
        }

        var grid = Path()
        for i in 0...4 {
            let value = top * Double(i) / 4, y = height(value).rounded() + 0.5
            grid.move(to: CGPoint(x: box.minX, y: y))
            grid.addLine(to: CGPoint(x: box.maxX, y: y))
            write(value.short + unit, CGPoint(x: box.minX - 8, y: y), .trailing)
            if let right { write((value * right).formatted(.number.precision(.fractionLength(1))), CGPoint(x: box.maxX + 8, y: y), .leading) }
        }
        for tick in ticks {
            let x = (box.minX + tick.share * box.width).rounded() + 0.5
            grid.move(to: CGPoint(x: x, y: box.minY))
            grid.addLine(to: CGPoint(x: x, y: box.maxY))
            write(tick.text, CGPoint(x: x, y: box.maxY + 13), tick.share > 0.97 ? .trailing : tick.share < 0.01 ? .leading : .center)
        }
        context.stroke(grid, with: .color(Ink.grid), lineWidth: 1)

        for mark in marks {
            switch mark {
            case .bars(let values, let colour):
                var path = Path()
                for (column, value) in values where value > 0 {
                    path.move(to: CGPoint(x: box.across(column), y: box.maxY))
                    path.addLine(to: CGPoint(x: box.across(column), y: height(value)))
                }
                context.stroke(path, with: .color(colour), lineWidth: CGFloat(box.width / Double(Self.columns) + 0.3))
            case .line(let values, let colour):
                var path = Path(), last: Int?
                for column in values.keys.sorted() {
                    let point = CGPoint(x: box.across(column), y: height(values[column] ?? 0))
                    if let last, column - last < Self.columns / 20 { path.addLine(to: point) } else { path.move(to: point) }
                    last = column
                }
                context.stroke(path, with: .color(colour), style: StrokeStyle(lineWidth: 2, lineCap: .round, lineJoin: .round))
            case .dots(let points, let colour):
                var path = Path()
                for point in points {
                    let x = box.minX + point.share * box.width, y = height(point.value)
                    path.addEllipse(in: CGRect(x: x - 2.2, y: y - 2.2, width: 4.4, height: 4.4))
                }
                context.fill(path, with: .color(colour.opacity(0.7)))
            }
        }

        if let limit, limit <= top {
            var line = Path()
            line.move(to: CGPoint(x: box.minX, y: height(limit)))
            line.addLine(to: CGPoint(x: box.maxX, y: height(limit)))
            context.stroke(line, with: .color(Ink.tick), style: StrokeStyle(lineWidth: 1.5, dash: [6, 4]))
        }
        if let column = hovered(pointer, box) {
            var line = Path()
            line.move(to: CGPoint(x: box.across(column), y: box.minY))
            line.addLine(to: CGPoint(x: box.across(column), y: box.maxY))
            context.stroke(line, with: .color(Ink.label.opacity(0.5)), lineWidth: 1)
        }

        var x = 14.0
        for name in names {
            let title = context.resolve(Text(name.text).font(.system(size: 12, weight: .semibold)).foregroundColor(Ink.label))
            context.fill(Path(roundedRect: CGRect(x: x, y: 13, width: 9, height: 9), cornerRadius: 2), with: .color(name.colour))
            context.draw(title, at: CGPoint(x: x + 15, y: 17.5), anchor: .leading)
            x += Double(title.measure(in: size).width) + 34
        }
        context.draw(Text(note).font(.system(size: 12)).foregroundColor(Ink.tick), at: CGPoint(x: Double(size.width) - 14, y: 17.5), anchor: .trailing)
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
            let x = CGFloat(box.across(column))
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
            .alignmentGuide(.leading) { bubble in x > size.width / 2 ? bubble.width + 12 - x : -x - 12 }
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
            Canvas { context, size in
                let scale = min(size.width, size.height) / 122
                let middle = CGPoint(x: size.width / 2, y: size.height / 2)
                func circle(_ radius: CGFloat) -> Path {
                    Path(ellipseIn: CGRect(x: middle.x - radius * scale, y: middle.y - radius * scale,
                                           width: 2 * radius * scale, height: 2 * radius * scale))
                }
                var disc = circle(60)
                disc.addPath(circle(7.5))
                context.fill(disc, with: .color(Ink.screen), style: FillStyle(eoFill: true))
                let width = (Self.edge - Self.hub) / CGFloat(Self.count)
                for ring in 0..<Self.count {
                    let colour = rings[ring].map { Ink.rings[min($0, Ink.rings.count - 1)] } ?? Ink.grid
                    context.stroke(circle(Self.hub + (CGFloat(ring) + 0.5) * width), with: .color(colour), lineWidth: width * scale + 0.5)
                }
                context.stroke(circle(17), with: .color(Ink.grid), lineWidth: 1)
            }
            .frame(width: 204, height: 204)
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
            Canvas { context, size in
                let box = area(size)
                let width = box.width / CGFloat(Self.across), height = box.height / CGFloat(Self.down)
                for i in 0..<(Self.across * Self.down) {
                    let x = box.minX + CGFloat(i % Self.across) * width, y = box.minY + CGFloat(i / Self.across) * height
                    let cell = CGRect(x: x + 1, y: y + 1, width: width - 2, height: height - 2)
                    Self.draw(state[i], in: cell, context)
                }
                context.draw(Text("Surface").font(.system(size: 12, weight: .semibold)).foregroundColor(Ink.label),
                             at: CGPoint(x: 14, y: 17.5), anchor: .leading)
                context.draw(Text(note(size)).font(.system(size: 12).monospacedDigit()).foregroundColor(Ink.tick),
                             at: CGPoint(x: size.width - 14, y: 17.5), anchor: .trailing)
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
    static func draw(_ level: Int?, in cell: CGRect, _ context: GraphicsContext) {
        let shape = Path(roundedRect: cell, cornerRadius: 2)
        switch level {
        case 0: context.fill(shape, with: .color(Ink.good))
        case 1: context.fill(shape, with: .color(Ink.slow))
        case 2: context.stroke(Path(roundedRect: cell.insetBy(dx: 1.25, dy: 1.25), cornerRadius: 2), with: .color(Ink.slow), lineWidth: 2.5)
        case 3:
            context.fill(shape, with: .color(Ink.bad))
            let arm = min(cell.width, cell.height) * 0.28
            var cross = Path()
            cross.move(to: CGPoint(x: cell.midX - arm, y: cell.midY - arm))
            cross.addLine(to: CGPoint(x: cell.midX + arm, y: cell.midY + arm))
            cross.move(to: CGPoint(x: cell.midX + arm, y: cell.midY - arm))
            cross.addLine(to: CGPoint(x: cell.midX - arm, y: cell.midY + arm))
            context.stroke(cross, with: .color(Ink.screen), lineWidth: 2)
        default: context.fill(shape, with: .color(Ink.grid))
        }
    }
}
