# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Results as self-contained HTML pages."""

import html
import json
import math

from . import VERSION, bench, files, learn, mmc, signs, switches
from .drive import DriveError
from .info import layer_break
from .output import sentence
from .picture import (
    CLASSES,
    COLUMNS,
    RINGS,
    SHAPES,
    STATES,
    BlankPicture,
    BurnPicture,
    ScanPicture,
    TransferPicture,
    column_of,
    jitter_lines,
    jitter_spread,
)
from .scan import KINDS, trouble_patches, worst_sector

# --------------------------------------------------------------------------
# page

STYLE = """
:root {
  color-scheme: light dark;
  --page: #fff; --ink: #191919; --soft: #666; --line: #e4e4e4; --track: #ececec;
  --first: #6a4ce2; --second: #f47230; --speed: #00b894; --jitter: #b03a86;
  --g1: #d9d1fa; --g2: #a08cf0; --g3: #4b32b5; --over: #dc3c3d; --lost: #191919;
}
@media (prefers-color-scheme: dark) {
  :root {
    --page: #191919; --ink: #efefef; --soft: #9c9c9c; --line: #333; --track: #2c2c2c;
    --first: #9887ef; --second: #e76624; --speed: #00a888; --jitter: #c03a94;
    --g1: #41376f; --g2: #7a68cf; --g3: #c9bffa; --over: #eb6263; --lost: #efefef;
  }
}
* { box-sizing: border-box }
body { margin: 0; background: var(--page); color: var(--ink); font: 15px/1.5 -apple-system, system-ui, sans-serif }
main { max-width: 1120px; margin: 0 auto; padding: 36px 28px 56px }
h1 { font-size: 30px; line-height: 1.2; margin: 0 0 6px; letter-spacing: -.01em }
h2 { font-size: 16px; margin: 0 }
p { margin: 0 }
section { margin-top: 34px }
section h2 { margin-bottom: 10px }
.soft { color: var(--soft) }
.lead { max-width: 62ch; margin: 0 0 28px }
.notice { border-left: 3px solid var(--second); padding: 2px 0 2px 12px; margin: 0 0 24px }
.cols { display: grid; grid-template-columns: minmax(0, 1fr) 260px; gap: 40px; align-items: start }
@media (max-width: 820px) { .cols { grid-template-columns: minmax(0, 1fr) } }
.chart { margin: 0 0 26px; position: relative }
.chart header { display: flex; justify-content: space-between; gap: 16px; align-items: baseline; margin-bottom: 6px }
svg { display: block; width: 100%; height: auto; overflow: visible }
svg text { fill: var(--soft); font-size: 11px; font-variant-numeric: tabular-nums }
.grid { stroke: var(--line) }
.limit { stroke: var(--soft); stroke-width: 1.5; stroke-dasharray: 6 4 }
.hair { stroke: var(--ink); opacity: 0 }
.tip {
  position: absolute; pointer-events: none; opacity: 0; white-space: nowrap; font-size: 13px; line-height: 1.35;
  background: var(--page); border: 1px solid var(--line); border-radius: 6px; padding: 6px 9px;
  box-shadow: 0 2px 10px rgba(0, 0, 0, .12);
}
.wide { overflow-x: auto }
table { border-collapse: collapse; width: 100%; font-variant-numeric: tabular-nums }
td, th {
  text-align: left; vertical-align: top; font-weight: 400;
  padding: 6px 14px 6px 0; border-bottom: 1px solid var(--line);
}
th { color: var(--soft) }
.pairs th { width: 230px }
.key { display: grid; grid-template-columns: 14px 1fr; gap: 5px 9px; align-items: center }
.key { font-size: 13px; margin-top: 16px }
.key i { width: 14px; height: 14px; border-radius: 3px }
.names { display: flex; flex-wrap: wrap; gap: 6px 22px; margin: 0 0 22px; font-size: 14px }
.names i { display: inline-block; vertical-align: middle; margin-right: 8px }
.names i { width: 18px; height: 3px; border-radius: 2px }
.recipe { display: flex; gap: 2px; margin: 0 1% 0 5.6%; font-size: 14px }
.recipe i { display: block; height: 14px; border-radius: 3px; margin-bottom: 6px }
"""

SCRIPT = """
for (const chart of document.querySelectorAll('.chart[data-at]')) {
  const at = JSON.parse(chart.dataset.at), text = JSON.parse(chart.dataset.text);
  const svg = chart.querySelector('svg'), hair = chart.querySelector('.hair'), tip = chart.querySelector('.tip');
  const left = +svg.dataset.x0, right = +svg.dataset.x1, width = svg.viewBox.baseVal.width;
  let shown = -1;
  const show = n => {
    shown = Math.max(0, Math.min(at.length - 1, n));
    const x = left + at[shown] * (right - left);
    hair.setAttribute('x1', x);
    hair.setAttribute('x2', x);
    hair.style.opacity = .5;
    tip.textContent = '';
    text[shown].forEach((line, i) => {
      const div = document.createElement('div');
      div.textContent = line;
      if (i) div.className = 'soft'; else div.style.fontWeight = 600;
      tip.append(div);
    });
    const px = x / width * svg.clientWidth;
    tip.style.left = (px > svg.clientWidth / 2 ? px - tip.offsetWidth - 12 : px + 12) + 'px';
    tip.style.top = '34px';
    tip.style.opacity = 1;
  };
  const hide = () => { hair.style.opacity = tip.style.opacity = 0 };
  svg.addEventListener('pointermove', e => {
    const box = svg.getBoundingClientRect();
    const share = ((e.clientX - box.left) / box.width * width - left) / (right - left);
    let near = 0;
    at.forEach((v, i) => { if (Math.abs(v - share) < Math.abs(at[near] - share)) near = i });
    show(near);
  });
  svg.addEventListener('pointerleave', hide);
  chart.tabIndex = 0;
  chart.addEventListener('blur', hide);
  chart.addEventListener('keydown', e => {
    if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
    e.preventDefault();
    show(shown + (e.key === 'ArrowRight' ? 1 : -1));
  });
}
"""


def _page(title, lead, body):
    e = html.escape
    return (f'<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(title)}</title>'
            f'<style>{STYLE}</style></head>\n<body><main><h1>{e(title)}</h1>'
            f'<p class="soft lead">{e(lead)}</p>\n{body}\n'
            f'<section class="soft">Made with Burnish {VERSION}</section></main>'
            f'<script>{SCRIPT}</script></body></html>\n')


def num(value, places=3):
    """1234567 as 1,234,567 and 0.250 as 0.25."""
    text = f"{value:,.{places}f}"
    return text.rstrip("0").rstrip(".") if places else text


def _table(rows):
    """rows: [(label, value), ...]. Empty values are left out."""
    return '<div class="wide"><table class="pairs">' + "".join(
        f"<tr><th>{html.escape(str(k))}</th><td>{html.escape(str(v))}</td></tr>"
        for k, v in rows if v not in (None, "", [])) + "</table></div>"


def _grid_table(header, rows):
    head = "".join(f"<th>{html.escape(str(h))}</th>" for h in header)
    return f'<div class="wide"><table><tr>{head}</tr>' + "".join(
        "<tr>" + "".join(f"<td>{html.escape(str(v))}</td>" for v in row) + "</tr>" for row in rows) + "</table></div>"


# --------------------------------------------------------------------------
# charts

LEFT, RIGHT, TOP, WIDTH = 44, 8, 8, 780


def axis_top(needed, whole=False):
    """Smallest round maximum that splits into four equal round steps. `whole`
    keeps those steps to whole numbers, for counts."""
    if needed <= 0:
        return 4
    scale = 10 ** math.floor(math.log10(needed / 4))
    for step in (s * scale for s in (1, 1.5, 2, 2.5, 3, 4, 5, 7.5, 10)):
        if 4 * step >= needed and (not whole or step == round(step)):
            return 4 * step
    return 40 * scale


def _gb_ticks(end):
    total = end * mmc.SECTOR / 1e9
    unit, size = ("GB", 1) if total >= 1 else ("MB", 1000)
    top = total * size
    scale = 10 ** math.floor(math.log10(top))
    step = next(s * scale for s in (0.1, 0.2, 0.25, 0.5, 1, 2) if top / (s * scale) <= 7)
    n, out = 0, []
    while n * step <= top * 1.0001:
        out.append((n * step / top, f"{n * step:g}"))
        n += 1
    out[-1] = (out[-1][0], out[-1][1] + " " + unit)
    return out


def chart(title, note, end, lines=(), bars=None, limit=None, floor=0, height=150, unit="",
          ticks=None, dots=(), tip=None, lost=()):
    """One plot. `bars` is (colour, {column: value}). `lines` is a list of the same.
    `dots` is [(colour, [(share across, value)])]. `tip` maps a column to lines
    of text for the readout. `lost` is columns to mark as unreadable."""
    base = TOP + height
    values = [v for _c, line in [*lines, *([bars] if bars else [])] for v in line.values()] + \
             [v for _c, pts in dots for _x, v in pts]
    top = axis_top(max([floor, *(v * 1.05 for v in values)]), whole=not unit)
    span = WIDTH - LEFT - RIGHT

    def y(v): return base - v / top * height
    def x(column): return LEFT + (column + 0.5) / COLUMNS * span
    out = [f'<svg viewBox="0 0 {WIDTH} {base + 22}" data-x0="{LEFT}" data-x1="{WIDTH - RIGHT}" role="img" '
           f'aria-label="{html.escape(title)}. {html.escape(note)}">']
    for i in range(5):
        v = top * i / 4
        out.append(f'<line class="grid" x1="{LEFT}" x2="{WIDTH - RIGHT}" y1="{y(v):.1f}" y2="{y(v):.1f}"/>'
                   f'<text x="{LEFT - 8}" y="{y(v) + 4:.1f}" text-anchor="end">{num(v)}</text>')
    if bars:
        path = "".join(f"M{x(c):.1f},{base}V{y(v):.1f}" for c, v in sorted(bars[1].items()) if v)
        out.append(f'<path d="{path}" stroke="{bars[0]}" stroke-width="{span / COLUMNS + .15:.2f}"/>')
    for colour, line in lines:
        path, last = "", None
        for c, v in sorted(line.items()):
            path += f"{'L' if last is not None and c - last < COLUMNS / 20 else 'M'}{x(c):.1f},{y(v):.1f}"
            last = c
        out.append(f'<path d="{path}" fill="none" stroke="{colour}" stroke-width="2" '
                   f'stroke-linejoin="round" stroke-linecap="round"/>')
    for colour, pts in dots:
        radius = 2.5 if len(pts) > 100 else 4
        out.append(f'<g fill="{colour}" fill-opacity=".55">' + "".join(
            f'<circle cx="{LEFT + share * span:.1f}" cy="{y(v):.1f}" r="{radius}"/>' for share, v in pts) + "</g>")
    if lost:
        path = "".join(f"M{x(c):.1f},{TOP}V{base}" for c in sorted(lost))
        out.append(f'<path d="{path}" stroke="var(--lost)" stroke-width="2"/>')
    if limit is not None and limit <= top:
        out.append(f'<line class="limit" x1="{LEFT}" x2="{WIDTH - RIGHT}" y1="{y(limit):.1f}" y2="{y(limit):.1f}"/>')
    for share, label in ticks or _gb_ticks(end):
        anchor = "end" if share > 0.97 else "middle" if share > 0.01 else "start"
        out.append(f'<text x="{LEFT + share * span:.1f}" y="{base + 17}" text-anchor="{anchor}">{label}</text>')
    out.append(f'<line class="hair" y1="{TOP}" y2="{base}"/></svg><div class="tip"></div>')
    data = ""
    if tip:
        keys = sorted(tip)
        at = json.dumps([round((c + 0.5) / COLUMNS, 5) for c in keys])
        data = f" data-at='{at}' data-text='{html.escape(json.dumps([tip[c] for c in keys]), quote=True)}'"
    return (f'<div class="chart"{data}><header><h2>{html.escape(title)}{html.escape(unit)}</h2>'
            f'<span class="soft">{html.escape(note)}</span></header>{"".join(out)}</div>')


def _where(column, end):
    sector = int((column + 0.5) / COLUMNS * end)
    return f"{sector * mmc.SECTOR / 1e6:,.0f} MB, sector {sector:,}"


# --------------------------------------------------------------------------
# the disc map

CLASS_COLOURS = dict(zip(CLASSES, ("--g1", "--g2", "--g3", "--over", "--lost")))


def disc_map(picture):
    inner, outer, _full = SHAPES[picture.kind.key]
    width = (outer - inner) / RINGS
    names = [None if r is None else CLASSES[r] for r in picture.rings]
    out = ['<svg viewBox="-60 -60 120 120" role="img" aria-label="Map of the disc, ring by ring">']
    start = 0
    for i in range(1, RINGS + 1):           # one circle for each run of rings of the same class
        if i == RINGS or names[i] != names[start]:
            out.append(f'<circle r="{inner + (start + i) / 2 * width:.2f}" fill="none" '
                       f'stroke="var({CLASS_COLOURS.get(names[start], "--track")})" '
                       f'stroke-width="{(i - start) * width:.2f}"/>')
            start = i
    out.append('<circle r="59.5" fill="none" stroke="var(--line)"/><circle r="7.5" fill="none" stroke="var(--line)"/>'
               '<circle r="17" fill="none" stroke="var(--line)"/></svg><div class="key">')
    for name in [c for c in CLASSES if c in names] + (["Not scanned"] if None in names else []):
        out.append(f'<i style="background:var({CLASS_COLOURS.get(name, "--track")})"></i><span>{name}</span>')
    return "".join(out) + "</div>"


# --------------------------------------------------------------------------
# pages

def _burned(made):
    return f"{made['date'].replace('T', ' ')}: {made['how']}" if made else None


def _about(record):
    disc, speed = record.get("disc") or {}, record.get("speed") or {}
    return [("Drive", record["drive"]), ("Disc", disc.get("type")),
            ("Manufacturer code", disc.get("manufacturer_code")), ("Book type", disc.get("book_type")),
            ("Size", f"{disc['blocks'] * mmc.SECTOR / 1e9:.2f} GB" if disc.get("blocks") else None),
            ("Speed", speed.get("text")), ("Burned", _burned(record.get("burned"))),
            ("Error counts from", record.get("driver")),
            ("Read with", record.get("reader")), ("Date", record["date"].replace("T", " "))]


def _about_image(record):
    """The image that was burned, made or compared with. Before 0.8.0 it was only a name."""
    image = record.get("image")
    if not isinstance(image, dict):
        return [("Image", image), ("Image check", record.get("image_check"))]
    label = image.get("label")
    return [("Image", image["name"]), ("Name of the disc", label if label != image["name"] else None),
            ("Image size", _size(image["size"])), ("SHA-256", image.get("sha256"))]


def quality_page(record, scan):
    kind, stats, end = scan.kind, record["stats"], record["end"]
    first, second = stats["first"], stats["second"]
    picture = ScanPicture(kind, end, layer_break(record["disc"]), bool(scan.places))
    picture.add(scan.samples, scan.unreadable)
    firsts, seconds, speeds = picture.first, picture.second, picture.speed
    tip = {c: [f"{kind.first} {num(firsts.get(c, 0))}, {kind.second} {num(seconds.get(c, 0))}",
               _where(c, end)] + ([f"read at {speeds[c]:.1f}x"] if c in speeds else [])
           for c in sorted(firsts)}
    tip.update((c, ["Unreadable", _where(c, end)]) for c in picture.lost)
    averaged = kind.first_uses == "avg"
    charts = (
        chart(kind.first, f"{'average' if averaged else 'worst'} {num(first['average' if averaged else 'max'])} "
                          f"{kind.first_unit}, limit {kind.first_limit:g}",
              end, bars=("var(--first)", firsts), limit=kind.first_limit, floor=10, tip=tip,
              lost=picture.lost) +
        chart(kind.second, f"worst {second['max']:,} {kind.second_unit}, limit {kind.second_limit:g}",
              end, bars=("var(--second)", seconds), limit=kind.second_limit or None,
              floor=kind.second_limit + 1, height=110, tip=tip, lost=picture.lost) +
        (chart("Read speed", f"{stats['speed_x']['start']:g}x to {stats['speed_x']['end']:g}x", end,
               lines=[("var(--speed)", speeds)], floor=2, height=90, unit=" (x)", tip=tip) if speeds else ""))
    notice = f'<p class="notice">Partial scan: {html.escape(scan.stopped)}.</p>' if scan.stopped else ""
    jitter_table = ""
    if scan.jitter:
        jitter, beta, places = (record["jitter"][k] for k in ("jitter", "beta", "places"))
        lines = {name: dict(line) for name, line in jitter_lines(scan.jitter, end).items()}
        tip = {c: [f"jitter {v:g}%, beta {lines['beta'][c]:g}%", _where(c, end)] for c, v in lines["jitter"].items()}
        bars, ticks = jitter_spread(record["jitter"]["histogram"])
        charts += (
            chart("Jitter", f"{jitter['min']:g}% to {jitter['max']:g}%, average {jitter['average']:g}%", end,
                  lines=[("var(--jitter)", lines["jitter"])], floor=12, height=110, unit=" (%)", tip=tip) +
            chart("Spread of jitter", f"{places:,} places on the disc", end,
                  bars=("var(--jitter)", bars), height=90, ticks=ticks))
        rows = _grid_table(["", "Average", "Lowest", "Highest"], (
            (name, *(f"{part[k]:g}%" for k in ("average", "min", "max")))
            for name, part in (("Jitter", jitter), ("Beta", beta))))
        jitter_table = (f'<section><h2>Jitter and beta</h2>{rows}<p class="soft" style="max-width:70ch;margin-top:8px">'
                        "These are estimates, worked out from a number of the drive's own. Compare discs on the same "
                        "drive.</p></section>")
    patches, spot_table = trouble_patches(scan), ""
    if patches:
        shown = patches[:50]
        rest = f" {len(patches) - 50:,} smaller ones are left out." if len(patches) > 50 else ""
        spot_table = (
            '<section><h2>Trouble spots</h2><p class="soft">Where readings broke a limit or failed, worst '
            f"first.{rest} The -spots.csv file lists every sector.</p>" +
            _grid_table(["From", "To", "Sectors", "Bad readings", f"Worst {kind.first}", f"Worst {kind.second}"],
                        ((f"{p['sector'] * mmc.SECTOR / 1e6:,.1f} MB", f"{p['until'] * mmc.SECTOR / 1e6:,.1f} MB",
                          f"{p['sector']:,} to {p['until'] - 1:,}",
                          "unreadable" if p["unreadable"] else f"{p['readings']:,}",
                          "" if p["unreadable"] else p["first"], "" if p["unreadable"] else p["second"])
                         for p in shown)) + "</section>")
    grade = record["grade"]
    side = f"<div>{disc_map(picture)}</div>"
    numbers = _grid_table(["", "Total", "Average", "Worst", "Limit", "Over the limit"], (
        (s["name"], "not counted" if s["total"] is None else num(s["total"]), num(s["average"]), num(s["max"]),
         f"{s['limit']:g} {s['unit']}", f"{s['over_limit']:,}") for s in (first, second)))
    body = (f'{notice}<div class="cols"><div>{charts}</div>{side}</div>'
            f'<section><h2>{"Figures" if scan.places else "Totals"}</h2>{numbers}</section>{jitter_table}{spot_table}'
            f'{_files_section(record)}'
            f'<section><h2>Details</h2>{_table(_about(record))}</section>'
            '<section class="soft"><p style="max-width:70ch">The counts come from the drive\'s own error correction. '
            'They vary with the drive and the read speed, so compare discs on the same drive at the same speed.'
            '</p></section>')
    pressed = record["disc"].get("profile") in (0x08, 0x10, 0x40)
    return _page("Damaged disc" if grade["grade"] == "Bad" else
                 f"{grade['grade']} {'disc' if pressed else 'burn'}",
                 grade["reason"] + (f" Covers {grade['covers']}." if grade.get("covers") else ""), body)


def _files_section(record):
    """The files that have bad spots."""
    found = record.get("files")
    if not found:
        return ""
    rows = [(f["path"], f["problem"], f"{f['sectors']:,}", _size(f["size"]), f"{f['sector']:,}")
            for f in found["affected"]]
    more = f" The first {len(rows):,} are listed." if found["affected_count"] > len(rows) else ""
    table = _grid_table(["File", "Problem", "Bad sectors", "Size", "Starts at sector"], rows) if rows else ""
    return (f'<section><h2>Files on the bad spots</h2><p class="soft">{html.escape(files.summary(found))}{more}</p>'
            f"{table}</section>")


def _size(size):
    for unit, name in ((1e9, "GB"), (1e6, "MB"), (1e3, "KB")):
        if size >= unit:
            return f"{size / unit:,.1f} {name}"
    return f"{size:,} bytes"


STATE_STYLE = {"good": ("Read normally", "--g1"), "slow": ("Slow", "--g3"),
               "recovered": ("Needed a retry", "--second"), "bad": ("Unreadable", "--over"),
               "different": ("Not the same", "--lost")}


def surface_strip(picture):
    """The disc from start to end, one cell per stretch, coloured by its worst state."""
    width = (WIDTH - LEFT - RIGHT) / COLUMNS
    out = [f'<div class="chart"><header><h2>Surface</h2></header><svg viewBox="0 0 {WIDTH} 26" role="img" '
           'aria-label="Readability from the start of the disc to the end">']
    columns = sorted(picture.state.items())
    start = 0
    for i in range(1, len(columns) + 1):    # one block for each run of the same state
        if i == len(columns) or columns[i][1] != columns[start][1]:
            at, until = columns[start][0], columns[i - 1][0] + 1
            out.append(f'<rect x="{LEFT + at * width:.2f}" y="0" width="{(until - at) * width:.2f}" height="26" '
                       f'fill="var({STATE_STYLE[STATES[columns[start][1]]][1]})"/>')
            start = i
    out.append('</svg><div class="names" style="margin:10px 0 0">')
    for name, n in picture.counts.items():
        if n:
            label, colour = STATE_STYLE[name]
            out.append(f'<span><i style="background:var({colour});height:12px;width:12px;border-radius:3px"></i>'
                       f'{label}: {n:,} MB</span>')
    return "".join(out) + "</div></div>"


def benchmark_page(record, steps, seeks):
    end, parts, tables = record["end"], [], []
    transfer = record.get("transfer")
    if steps and transfer:
        picture = TransferPicture(end)
        picture.add(steps)
        line = picture.rate
        x1 = KINDS.get((record.get("disc") or {}).get("kind") or "dvd", KINDS["dvd"]).sectors_1x * mmc.SECTOR / 1e6
        average = transfer["average"]
        parts.append(chart("Transfer rate", f"average {average['mb_s']:g} MB/s ({average['x']:g}x)",
                           end, lines=[("var(--speed)", line)], unit=" (MB/s)", height=200,
                           tip={c: [f"{v:.2f} MB/s ({v / x1:.1f}x)", _where(c, end)] for c, v in line.items()}))
        if record["test"] in ("surface", "verify", "copy") or any(s[3] != "good" for s in steps):
            parts.append(surface_strip(picture))
        tables.append(("Transfer rate", _table([
            *((name.capitalize(), f"{transfer[name]['mb_s']:g} MB/s ({transfer[name]['x']:g}x)")
              for name in ("average", "start", "end", "min", "max")),
            ("CPU load", f"{transfer['cpu_pct']:g}%" if transfer["cpu_pct"] is not None else None),
            ("Unreadable blocks", f"{transfer['unreadable_blocks']:,}"),
            ("Blocks that needed a retry",
             f"{transfer['recovered_blocks']:,}" if transfer["recovered_blocks"] else None),
            ("Sectors that are not the same",
             f"{transfer['different_sectors']:,}" if transfer.get("different_sectors") else None)])))
    if seeks:
        colours = ("var(--first)", "var(--second)", "var(--speed)")
        dot = "height:8px;width:8px;border-radius:50%"
        names = "".join(f'<span><i style="background:{c};{dot}"></i>{bench.SEEKS[n]}</span>'
                        for n, c in zip(bench.SEEKS, colours) if seeks.get(n))
        dots = [(c, [(abs(b - a) / end, ms) for a, b, ms in seeks.get(n, ())]) for n, c in zip(bench.SEEKS, colours)]
        parts.append(chart("Seek time", "each dot is one seek", end, dots=dots, height=200, unit=" (ms)",
                           ticks=[(0, "no distance"), (.25, "a quarter"), (.5, "half"), (.75, "three quarters"),
                                  (1, "whole disc")]) +
                     f'<div class="names">{names}</div>')
        tables.append(("Seek time", _grid_table(["Distance", "Average", "Median", "Longest", "Seeks"], (
            (bench.SEEKS[n], f"{v['average_ms']:g} ms", f"{v['median_ms']:g} ms", f"{v['max_ms']:g} ms", v["samples"])
            for n, v in record["seek"].items()))))
    burst, spin = record.get("burst"), record.get("spin")
    if burst:
        size = f"{burst['cache_repeats_kb']:,} KB" if burst["cache_repeats_kb"] else None
        tables.append(("Burst rate", _table([("From the drive's cache", f"{burst['burst_mb_s']:g} MB/s"),
                                             ("Largest repeat served from cache", size)])))
    if spin:
        tables.append(("Spindle", _table([("Spin up and read", f"{spin['spin_up_s']:g} s"),
                                          ("Spin down", f"{spin['spin_down_s']:g} s")])))
    notice = f'<p class="notice">Partial test: {html.escape(record["stopped"])}.</p>' if record.get("stopped") else ""
    body = notice + "".join(parts) + "".join(f"<section><h2>{t}</h2>{b}</section>" for t, b in tables) + \
        f"{_files_section(record)}<section><h2>Details</h2>{_table(_about_image(record) + _about(record))}</section>"
    title = {"surface": "Surface scan", "transfer": "Transfer rate", "seek": "Seek time", "burst": "Burst rate",
             "benchmark": "Drive benchmark", "verify": "Comparison", "copy": "Disc copy"}[record["test"]]
    verdict = record.get("verdict")
    return _page(title, f"{verdict['title']}. {verdict['reason']}" if verdict else record["summary"], body)


def burn_page(record, steps):
    """How a burn went. How good the disc is, only a scan can tell."""
    end, stats, charts = record["end"], record["burn"], ""
    if steps:
        picture = BurnPicture(end)
        picture.add(steps)
        x1 = stats["average"]["mb_s"] / stats["average"]["x"] if stats["average"]["x"] else 1
        tip = {c: [f"{v:.2f} MB/s ({v / x1:.1f}x)", _where(c, end),
                   *([f"drive buffer {picture.buffer[c]:.0f}% full"] if c in picture.buffer else [])]
               for c, v in picture.rate.items()}
        charts = chart("Write speed", f"average {stats['average']['mb_s']:g} MB/s ({stats['average']['x']:g}x)", end,
                       lines=[("var(--speed)", picture.rate)], unit=" (MB/s)", height=200, tip=tip)
        if picture.buffer:
            charts += chart("Drive buffer", f"never below {stats['lowest_buffer_pct']}%", end,
                            lines=[("var(--first)", picture.buffer)], floor=95, unit=" (%)", height=110, tip=tip)
    charts += _checked_on_the_way(record.get("careful"), end) + _parts_bar(record, end)

    def seconds(value):
        return None if value is None else f"{value / 60:.1f} minutes" if value >= 90 else f"{value:g} seconds"
    paused = f"{stats['pauses']:,} times, {stats['paused_s']:g} seconds in all" if stats["pauses"] else None
    then = "".join(f'<p><b>{html.escape(a["title"])}.</b> {html.escape(a["reason"])}'
                   + (f' <a href="{html.escape(a["html"], quote=True)}">Open the page</a>' if a.get("html") else "")
                   + "</p>" for a in record.get("after") or ())
    then = f"<section><h2>Afterwards</h2>{then}</section>" if then else ""
    then = _how_good(record.get("auto"), record.get("others")) + then
    notice = f'<p class="notice">Not finished: {html.escape(record["stopped"])}.</p>' if record.get("stopped") else ""
    times = _table([("Erasing first", seconds(record.get("erase_s"))),
                    ("Getting the laser ready", seconds(stats["ready_s"])), ("Writing", seconds(stats["write_s"])),
                    ("Closing the disc", seconds(stats["close_s"])), ("Paused while writing", paused)])
    copy = record.get("copy")
    about = [*_about_image(record), ("Copy", f"{copy[0]} of {copy[1]}" if copy else None),
             ("Settings", sentence(", ".join(record["settings"])) if record.get("settings") else None),
             *_about({**record, "disc": {**record["disc"], "blocks": end}})]
    soft = ('<section class="soft"><p style="max-width:70ch">This shows how the burn went, and not how good the disc '
            "is. Only a scan can tell that.</p></section>") if record.get("score") is None else ""
    body = (f"{notice}{charts}{then}<section><h2>Time</h2>{times}</section>"
            f"<section><h2>Details</h2>{_table(about)}</section>{soft}")
    title = "Failed burn" if record.get("stopped") else "Simulated burn" if record.get("simulated") else "Burned disc"
    return _page(title, record["summary"], body)


COLOURS = ("var(--first)", "var(--second)", "var(--speed)", "var(--ink)")


def _parts_bar(record, end):
    """Which speed each part of a disc was burned at, if there were several."""
    parts = record["speed"].get("parts") or ()
    colours = dict(zip(sorted({x for _start, x in parts}, reverse=True), COLOURS))
    if len(parts) < 2 or len(colours) < len({x for _start, x in parts}):
        return ""
    return _recipe_bar([[start / end, x] for start, x in parts], colours, end)


def _how_good(auto, others):
    """What Auto made of a disc, and how it came out next to those of others."""
    found = (auto or {}).get("verdict")
    if not found:
        return _beside(others)
    lesson = f"<p>{html.escape(auto['lesson'])}</p>" if auto.get("lesson") else ""
    return (f"<section><h2>{html.escape(found['title'])}</h2><p>{html.escape(found['reason'])}</p>{lesson}"
            f'<p class="soft">{html.escape(auto["text"])}</p></section>'
            + _beside(others if others and others["text"] not in found["reason"] else None))


def _beside(others):
    return f"<section><h2>{html.escape(others['title'])}</h2><p>{html.escape(others['text'])}</p></section>" \
        if others else ""


def _checked_on_the_way(careful, end):
    """What a burn that checked itself has found: a level piece of line for each stretch."""
    line, tip = {}, {}
    for c in (careful or {}).get("checks", ()):
        if "score" in c:
            said = [f"error score {c['score']:.0f}, burned at {c['x']:g}x",
                    *(f"{name} {num(c[key]['average'], 2)} on average, worst {c[key]['max']:,}"
                      for key, name in (("pi_errors", "PI errors"), ("pi_failures", "PI failures")) if key in c)]
            for column in range(column_of(c["start"], end), column_of(c["until"] - 1, end) + 1):
                line[column], tip[column] = c["score"], [*said, _where(column, end)]
    notes = "".join(f"<p>{html.escape(text)}</p>" for text in (careful or {}).get("notes", ()))
    if not line:
        return notes
    return chart("Checked on the way", "error score of each stretch. 100 is about the limit", end,
                 lines=[("var(--second)", line)], limit=100, floor=101, height=110, tip=tip) + notes


def blank_page(record, samples):
    """How well the laser stayed on a blank disc."""
    end, stats, picture = record["end"], record["blank"], BlankPicture(record["end"])
    picture.add(samples)
    tip = {c: [f"tracking {tracking:g}, focus {picture.focus[c]:g}", _where(c, end)]
           for c, tracking in picture.tracking.items()}
    charts = "".join(
        chart(title, f"average {stats[key]['average']:g}, worst {stats[key]['max']:g}", end, lines=[(colour, line)],
              floor=10, height=150, tip=tip)
        for title, key, colour, line in (("Tracking errors", "tracking", "var(--first)", picture.tracking),
                                         ("Focus errors", "focus", "var(--second)", picture.focus)))
    rows = _grid_table(["", "Average", "Worst", "Inner third", "Middle", "Outer third"], (
        (key.capitalize(), f"{s['average']:g}", f"{s['max']:g} at sector {s['worst_sector']:,}",
         *("" if t is None else f"{t:g}" for t in s["thirds"]))
        for key, s in ((k, stats[k]) for k in ("tracking", "focus"))))
    notice = f'<p class="notice">Partial check: {html.escape(record["stopped"])}.</p>' if record.get("stopped") else ""
    about = [*_about({**record, "disc": {**record["disc"], "blocks": end}, "driver": None}),
             ("Can be burned at", ", ".join(f"{x:g}x" for x in record.get("write_speeds_x", ()))),
             ("Figures from", record.get("driver"))]
    body = (f'{notice}{charts}<section><h2>Figures</h2>{rows}</section>'
            f"<section><h2>Details</h2>{_table(about)}</section>"
            '<section class="soft"><p style="max-width:70ch">Tracking errors show how far the laser strays from the '
            "groove it follows, and focus errors how far it is from being sharp. A disc that is off-centre, warped or "
            "badly made has more of them. The figures are the drive's own. They have no unit and no agreed limit, so "
            "compare blanks in the same drive.</p></section>")
    return _page("Blank disc", record["summary"], body)


def tune_page(record):
    """What a test burn has shown."""
    learned, end = record["learned"], record["end"]
    lines, dots, names, tip = [], [], "", {}
    always = record["ways"][0]["switches"]                  # those that were on for all of the speeds
    speeds = [w for w in learned["ways"] if w["switches"] == always]
    for way, colour in zip(speeds, COLOURS):
        steps = COLUMNS // (len(way["curve"]) - 1)
        line = {min(COLUMNS - 1, i * steps): v for i, v in enumerate(way["curve"])}
        mine = [s for s in record["stripes"] if record["ways"][s["way"]]["name"] == way["name"]]
        lines.append((colour, line))
        dots.append((colour, [(s["at"], s["score"]) for s in mine]))
        names += f'<span><i style="background:{colour}"></i>{html.escape(way["name"])}</span>'
        for column, value in line.items():
            tip.setdefault(column, [_where(column, end)]).append(f"{way['name']}: {value:.0f}")
    drawn = chart("Error score", "each dot is a stripe that was burned at that speed. 100 is about the limit", end,
                  lines=lines, dots=dots, limit=100, floor=101, height=240, tip=tip)
    drawn += f'<div class="names">{names}</div>'
    if learned["best"].get("recipe"):
        colours = {way["x"]: colour for way, (colour, _line) in zip(speeds, lines)}
        drawn += _recipe_bar(learned["best"]["recipe"], colours, end)

    def counted(way, key, places):
        found = way[key]
        return f"{num(found['average'], places)} on average, worst {found['max']:,}" if found else ""
    rows = _grid_table(["", "Error score", "PI errors", "PI failures", "Really burned at", "A full disc takes"], (
        (w["name"], f"{w['score']:.0f}", counted(w, "pi_errors", 0), counted(w, "pi_failures", 2),
         " to ".join(dict.fromkeys(f"{x:.1f}x" for x in w["real_x"] or ())),
         f"{w['minutes']:.0f} minutes" if w["minutes"] else "") for w in learned["ways"]))
    notice = f'<p class="notice">Partial test: {html.escape(record["stopped"])}.</p>' if record.get("stopped") else ""
    tried = record.get("trials")
    said = [s["text"] for s in learned["switches"] if not tried] + record.get("notes", [])
    if record.get("cold_start"):
        said.append(record["cold_start"]["text"])
    more = "".join(f"<p>{html.escape(text)}</p>" for text in said)
    together = record.get("together")
    if together:
        more += (f"<p><b>Together with earlier ones, that is {learn.made_from(together)}: "
                 f"{html.escape(together['verdict']['title'])}.</b> {html.escape(together['verdict']['reason'])}</p>")
    more = _beside(record.get("others")) + (_trials(tried, record.get("names", {})) if tried else "") + (
        f"<section><h2>Also</h2>{more}</section>" if more else "")
    if record.get("signs"):
        told = signs.verdict(record["signs"])
        more += (f"<section><h2>The drive's hidden switches</h2><p><b>{html.escape(told['title'])}.</b> "
                 f"{html.escape(told['reason'])}</p></section>")
    about = _about({**record, "disc": {**record["disc"], "blocks": end}})
    body = (f"{notice}{drawn}<section><h2>How each came out</h2>{rows}</section>{more}"
            f'<section><h2>Details</h2>{_table([*about, ("Stripes", len(record["stripes"]))])}</section>'
            '<section class="soft"><p style="max-width:70ch">The error score puts PI errors and PI failures together. '
            "0 is perfect. 100 is about as much as a player should have to cope with: PI errors at their limit on "
            "average, or one PI failure in every block. The lines allow for where on the disc each stripe was, which "
            "makes as much of a difference as the speed. A difference only counts if the chance that there is none is "
            "below 5%, for all comparisons together.</p></section>")
    return _page(record["verdict"]["title"], record["verdict"]["reason"], body)


def _trials(tried, names):
    """What came of the burns that tried the switches of the drive. `names` are what the hidden ones turned out to
    be."""
    lines = [e["text"] for e in tried["effects"]] + tried["notes"] + [switches.probably(names)]
    said = "".join(f"<p>{html.escape(text)}</p>" for text in lines if text)
    return (f"<section>{_trials_plot(tried['burns'])}</section><section><h2>What the drive's switches do</h2>"
            f"<p><b>{html.escape(tried['text'])}</b></p>{said}"
            f'<p class="soft" style="max-width:70ch">For this, the first {mmc.size_text(tried["sectors"])} of the disc '
            f"were burned {len(tried['burns'])} times at {tried['x']:g}x, each time with other switches on. Every "
            "switch was on in half of the first burns, and every other one was then on as often as it was off. If "
            "something seemed to help, there was another burn with just that.</p></section>")


def _trials_plot(burns):
    """A row for each switch, with a dot for each burn: a full one if the switch was on, and an empty one if not."""
    keys = [s.key for s in switches.SWITCHES if any(s.key in b["switches"] for b in burns)]
    top, apart, left = axis_top(1.05 * max(b["score"] for b in burns)), 38, 190
    base, span = TOP + apart * len(keys), WIDTH - left - RIGHT
    out = [f'<svg viewBox="0 0 {WIDTH} {base + 22}" role="img" aria-label="The error score of every burn">']
    for n in range(5):
        x = left + span * n / 4
        out.append(f'<line class="grid" x1="{x:.1f}" x2="{x:.1f}" y1="{TOP}" y2="{base}"/>'
                   f'<text x="{x:.1f}" y="{base + 17}" text-anchor="{"end" if n == 4 else "middle"}">'
                   f'{num(top * n / 4)}</text>')
    for n, key in enumerate(keys):
        y, name = TOP + apart * (n + 0.5), switches.in_words(switches.named([key]))
        out.append(f'<text x="{left - 14}" y="{y + 4:.1f}" text-anchor="end" style="font-size:13px">'
                   f'{html.escape(name[0].upper() + name[1:])}</text>')
        for burned in burns:
            on = key in burned["switches"]
            out.append(f'<circle cx="{left + burned["score"] / top * span:.1f}" cy="{y + (-6 if on else 6):.1f}" r="5" '
                       + ('fill="var(--first)" fill-opacity=".8"/>' if on else 'fill="none" stroke="var(--soft)"/>'))
    return ('<div class="chart"><header><h2>Error score with each switch on and off</h2>'
            '<span class="soft">a full dot is a burn with it on, an empty one a burn without</span></header>'
            f'{"".join(out)}</svg></div>')


def _recipe_bar(recipe, colours, end):
    """The disc from start to end, with the speed that each part of it is best burned at."""
    parts = ""
    for (start, x), (until, _x) in zip(recipe, [*recipe[1:], (1, 0)]):
        text = f"{x:g}x" + (f" up to {mmc.size_text(until * end)}" if until < 1 else "")
        parts += f'<div style="flex:{until - start:.4f}"><i style="background:{colours[x]}"></i>{text}</div>'
    return f'<section><h2>Recipe</h2><div class="recipe">{parts}</div></section>'


WARMTH = (("rest", "After a rest", "var(--second)"), ("work", "Right after other work", "var(--speed)"),
          ("warm-up", "After warming up", "var(--first)"))


def warmth_page(record):
    """Whether a drive burns better once it is warm."""
    end, learned, colours = record["end"], record["learned"], {key: colour for key, _name, colour in WARMTH}
    lines, dots, tip = [], [], {}
    for burn in record["burns"]:
        points = [(p["at"], p["score"]) for p in burn["places"]]
        lines.append((colours[burn["after"]], between(points)))
        dots.append((colours[burn["after"]], points))
    for column in {c for _colour, line in lines for c in line}:
        tip[column] = [_where(column, end)] + [f"{name.lower()}: " + " and ".join(
            f"{line[column]:.0f}" for colour, line in lines if colour == colours[key] and column in line)
            for key, name, _colour in WARMTH]
    names = "".join(f'<span><i style="background:{colour}"></i>{name}</span>' for _key, name, colour in WARMTH)
    drawn = chart("Error score", "one line for each burn, always on the same part of the disc. 100 is about the limit",
                  end, lines=lines, dots=dots, limit=100, floor=101, height=240, tip=tip)
    scores = learned["scores"]
    rows = _grid_table(["", "Error score", "Each burn", "Against a cold drive"], (
        (name, f"{scores[key]:.0f}", " and ".join(f"{b['score']:.0f}" for b in record["burns"] if b["after"] == key),
         "" if key == "rest" else f"{100 * scores[key] / scores['rest']:.0f}%")
        for key, name, _colour in WARMTH if key in scores))
    notice = f'<p class="notice">Partial test: {html.escape(record["stopped"])}.</p>' if record.get("stopped") else ""
    about = [*_about({**record, "disc": {**record["disc"], "blocks": end}}), ("Burned at", f"{record['x']:g}x"),
             ("Rest", f"{record['rest']:g} minutes"), ("Warming up", f"{record['minutes']:g} minutes, {record['how']}"
                                                                     if record.get("how") else None)]
    body = (f'{notice}{drawn}<div class="names">{names}</div><section><h2>How each came out</h2>{rows}</section>'
            f"<section><h2>Details</h2>{_table(about)}</section>"
            '<section class="soft"><p style="max-width:70ch">A difference only counts if the chance that there is none '
            "is below 5%. Two burns of the same kind differ too, by about 6% on the drive that this was worked out "
            "with.</p></section>")
    return _page(record["verdict"]["title"], record["verdict"]["reason"], body)


def between(points, apart=10):
    """A line through these points, [(share across, value)], as a value for every so many columns."""
    line, points = {}, sorted(points)
    for (a, one), (b, other) in zip(points, points[1:]):
        for column in range(-(-round(a * COLUMNS) // apart) * apart, round(b * COLUMNS), apart):
            line[column] = one + (other - one) * min(1, max(0, (column / COLUMNS - a) / (b - a)))
    return line


def check_page(record):
    """What works with a drive."""
    marks = {True: "Works", False: "Does not work", None: "Not tried"}
    rows = [(name, marks[works], detail) for name, works, detail in record["rows"]]
    notice = f'<p class="notice">Partial check: {html.escape(record["stopped"])}.</p>' if record.get("stopped") else ""
    about = [*_about(record), ("Connection", record["connection"]), ("Mac", record["computer"]),
             ("Burnish", record["version"])]
    body = (f'{notice}<section>{_grid_table(["", "", ""], rows)}</section>'
            f"<section><h2>Details</h2>{_table(about)}</section>"
            '<section class="soft"><p style="max-width:70ch">The .json file next to this page also holds what the '
            "drive answered, without its serial number or anything from the disc.</p></section>")
    return _page("Drive check", record["summary"], body)


def signs_page(record):
    """What each burn switch made the drive do."""
    rows = _by_switch(record["tries"])
    times = [(name, [t["laser_s"] for t in tries if t["laser_s"] is not None and not t.get("first")])
             for name, tries in rows]
    drawn = _seconds_plot(times) if any(seconds for _name, seconds in times) else ""
    table = _grid_table(["Switched on", "Time to set the laser", "Fastest speed offered"], (
        (name, ", ".join(f"{s:.1f}" for s in seconds) + " s" if seconds else "Not measured",
         ", ".join(dict.fromkeys(f"{max(t['speeds']):g}x" for t in tries if t["speeds"])) or "None")
        for (name, tries), (_name, seconds) in zip(rows, times)))
    notes = "".join(f"<p>{html.escape(text)}</p>" for text in record.get("notes", ()))
    body = (f"{drawn}<section><h2>What the drive did</h2>{table}</section>"
            + (f"<section><h2>Also</h2>{notes}</section>" if notes else "")
            + f"<section><h2>Details</h2>{_table(_about(record))}</section>"
            '<section class="soft"><p style="max-width:70ch">Nothing was burned for this. A drive sets its laser in an '
            "area next to the data that is there for that, so the disc is still blank. HyperTuning works out how to "
            "burn the disc first, which takes longer. OverSpeed offers a faster speed. Online HyperTuning only shows "
            "during a burn. The first try is left out, because it also gets the drive going. A difference only counts "
            "if the chance that it is luck is below 2%.</p></section>")
    return _page(record["verdict"]["title"], record["verdict"]["reason"], body)


def _by_switch(tries):
    """The tries in rows: nothing on first, and then each switch."""
    found = {}
    for made in tries:
        found.setdefault(switches.in_words(switches.named(made["switches"])), []).append(made)
    return [(name[0].upper() + name[1:], found[name]) for name in found]


def _seconds_plot(rows):
    """A dot for each try, in a row for each switch."""
    top, apart, left = axis_top(1.05 * max(s for _name, seconds in rows for s in seconds)), 38, 190
    base, span = TOP + apart * len(rows), WIDTH - left - RIGHT
    out = [f'<svg viewBox="0 0 {WIDTH} {base + 22}" role="img" aria-label="How long the drive took to set its laser">']
    for n in range(5):
        x = left + span * n / 4
        out.append(f'<line class="grid" x1="{x:.1f}" x2="{x:.1f}" y1="{TOP}" y2="{base}"/>'
                   f'<text x="{x:.1f}" y="{base + 17}" text-anchor="{"end" if n == 4 else "middle"}">'
                   f'{num(top * n / 4)}{" seconds" if n == 4 else ""}</text>')
    for n, (name, seconds) in enumerate(rows):
        y, colour = TOP + apart * (n + 0.5), "var(--first)" if n else "var(--soft)"
        out.append(f'<text x="{left - 14}" y="{y + 4:.1f}" text-anchor="end" style="font-size:13px">'
                   f'{html.escape(name)}</text><g fill="{colour}" fill-opacity=".7">'
                   + "".join(f'<circle cx="{left + s / top * span:.1f}" cy="{y:.1f}" r="5"/>' for s in seconds)
                   + "</g>")
    return ('<div class="chart"><header><h2>How long the drive took to set its laser</h2>'
            f'<span class="soft">each dot is one try</span></header>{"".join(out)}</svg></div>')


def compare_page(loaded, outcome=""):
    """Overlay two to four quality scans. loaded: [(name, record, scan), ...]. `outcome` is whether the
    second one is any better than the first, in words."""
    kinds = {scan.kind.key for _n, _r, scan in loaded}
    if len(kinds) > 1:
        raise DriveError("these scans are of different kinds of disc, so their counts cannot be compared")
    kind = loaded[0][2].kind
    colours = ("var(--first)", "var(--second)", "var(--speed)", "var(--ink)")
    end = max(r["end"] for _n, r, _s in loaded)
    names = "".join(f'<span><i style="background:{c}"></i>{html.escape(n)}</span>'
                    for (n, _r, _s), c in zip(loaded, colours))

    pictures = []
    for _name, record, scan in loaded:
        pictures.append(ScanPicture(kind, end, layer_break(record["disc"]), bool(scan.places)))
        pictures[-1].add(scan.samples, scan.unreadable)

    def coarse(columns):        # fewer points, so overlaid lines stay readable
        out = {}
        for c, v in columns.items():
            at = c // 8 * 8 + 4
            out[at] = max(out.get(at, 0), v)
        return out
    plots = {kind.first: [coarse(p.first) for p in pictures],
             kind.second: [coarse(p.second) for p in pictures],
             "Read speed": [coarse(p.speed) for p in pictures]}
    limits = {kind.first: kind.first_limit if kind.first_uses == "max" else None,
              kind.second: kind.second_limit or None}
    charts = ""
    for title, series in plots.items():
        columns = sorted(set().union(*series))
        tip = {c: [_where(c, end)] + [f"{n}: {num(line[c])}" for (n, _r, _s), line in zip(loaded, series) if c in line]
               for c in columns}
        speed = title == "Read speed"
        charts += chart(title, "" if speed else "highest value in each stretch", end, unit=" (x)" if speed else "",
                        lines=list(zip(colours, series)), limit=limits.get(title), floor=2, tip=tip)
    rows = [("Grade", *(r["grade"]["grade"] for _n, r, _s in loaded))]
    for part in ("first", "second"):
        s0 = loaded[0][1]["stats"][part]
        for key, label in (("total", "total"), ("average", "average"), ("max", "worst"),
                           ("over_limit", "over the limit")):
            values = [r["stats"][part][key] for _n, r, _s in loaded]
            if None in values or (key == "over_limit" and any(s.places for _n, _r, s in loaded)):
                continue                        # a quick scan does not count everything
            rows.append((f"{s0['name']}, {label}", num(values[0]),
                         *(num(v) + (f" ({'+' if v > values[0] else ''}{num(v - values[0])})" if v != values[0] else "")
                           for v in values[1:])))
    rows += [("Unreadable places", *(len(s.unreadable) for _n, _r, s in loaded)),
             ("Worst place", *(f"sector {worst_sector(s):,}" for _n, _r, s in loaded)),
             ("Disc", *(f"{r['disc']['type']}, {r['disc'].get('manufacturer_code') or 'no code'}"
                        for _n, r, _s in loaded)),
             ("Burned", *(_burned(r.get("burned")) or "" for _n, r, _s in loaded)),
             ("Drive", *(r["drive"] for _n, r, _s in loaded)),
             ("Speed", *(r["speed"]["text"] for _n, r, _s in loaded)),
             ("Date", *(r["date"].replace("T", " ") for _n, r, _s in loaded))]
    same = len({(r["drive"], r["speed"]["requested_x"], r["speed"]["mode"]) for _n, r, _s in loaded}) == 1
    lead = outcome or "Differences are measured from the first scan." + (
        "" if same else " These scans used different drives or speeds, which changes the counts on its own.")
    return _page("Scan comparison", lead, f'<div class="names">{names}</div>{charts}<section><h2>Side by side</h2>'
                 f'{_grid_table(["", *(n for n, _r, _s in loaded)], rows)}</section>')
