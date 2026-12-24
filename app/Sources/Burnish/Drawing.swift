// Copyright 2026 Lance D'Souza
// Licensed under the Apache License, Version 2.0. See LICENSE.
// SPDX-License-Identifier: Apache-2.0

import AppKit
import SwiftUI

/// A view that draws itself. SwiftUI's Canvas does the same, but it needs a Metal
/// graphics card, which many virtual machines lack.
struct Drawing: NSViewRepresentable {
    let paint: (Pen, CGSize) -> Void

    func makeNSView(context: Context) -> Surface { Surface() }

    func updateNSView(_ view: Surface, context: Context) {
        view.paint = paint
        view.needsDisplay = true
    }

    final class Surface: NSView {
        var paint: ((Pen, CGSize) -> Void)?

        override var isFlipped: Bool { true }
        override func hitTest(_ point: NSPoint) -> NSView? { nil }     // leave the pointer to SwiftUI

        override func draw(_ dirtyRect: NSRect) {
            guard let context = NSGraphicsContext.current?.cgContext else { return }
            context.clip(to: bounds)                                    // from macOS 14 on, that is up to each view
            paint?(Pen(context: context), bounds.size)
        }
    }
}

/// The few things the graphs have to draw.
struct Pen {
    let context: CGContext

    func fill(_ path: Path, _ colour: Color, evenOdd: Bool = false) {
        context.setFillColor(NSColor(colour).cgColor)
        context.addPath(path.cgPath)
        context.fillPath(using: evenOdd ? .evenOdd : .winding)
    }

    func stroke(_ path: Path, _ colour: Color, width: Double, dash: [CGFloat] = []) {
        context.saveGState()
        context.setStrokeColor(NSColor(colour).cgColor)
        context.setLineWidth(CGFloat(width))
        context.setLineCap(dash.isEmpty ? .round : .butt)
        context.setLineJoin(.round)
        if !dash.isEmpty { context.setLineDash(phase: 0, lengths: dash) }
        context.addPath(path.cgPath)
        context.strokePath()
        context.restoreGState()
    }

    /// Upright strokes with square ends, for bars that stand on a line.
    func bars(_ path: Path, _ colour: Color, width: Double) {
        context.saveGState()
        context.setStrokeColor(NSColor(colour).cgColor)
        context.setLineWidth(CGFloat(width))
        context.addPath(path.cgPath)
        context.strokePath()
        context.restoreGState()
    }

    enum Side { case left, middle, right }

    /// How wide a text would be.
    func width(of text: String, size: CGFloat, weight: NSFont.Weight) -> Double {
        let font = NSFont.monospacedDigitSystemFont(ofSize: size, weight: weight)
        return Double(NSAttributedString(string: text, attributes: [.font: font]).size().width)
    }

    /// Writes with its left, middle or right at x, and centred on y. Returns the width.
    @discardableResult
    func write(_ text: String, x: Double, y: Double, _ side: Side = .left, _ colour: Color = Ink.tick,
               size: CGFloat = 11, weight: NSFont.Weight = .regular) -> Double {
        let words = NSAttributedString(string: text, attributes: [
            .font: NSFont.monospacedDigitSystemFont(ofSize: size, weight: weight),
            .foregroundColor: NSColor(colour),
        ])
        let room = words.size(), width = Double(room.width)
        let left = side == .left ? x : side == .middle ? x - width / 2 : x - width
        words.draw(at: NSPoint(x: left, y: y - Double(room.height) / 2))
        return width
    }
}
