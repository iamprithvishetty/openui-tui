"""The terminal layout engine.

Two passes: ``_height`` measures a node for a given width, then ``_draw``
paints it into a Canvas. Every primitive is a small function, and every
component in a library maps onto one of them, so a new library needs no new
renderer code.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from .canvas import Canvas, Style
from .evaluator import Evaluator, Node
from .library import Library
from .parser import Document

TONES = {
    "ok": 42, "good": 42, "success": 42,
    "warn": 214, "warning": 214,
    "bad": 203, "error": 203, "danger": 203,
    "info": 45, "accent": 45,
    "muted": 244, "neutral": 250,
}


@dataclass
class Theme:
    fg: Style = field(default_factory=lambda: Style(fg=252))
    dim: Style = field(default_factory=lambda: Style(fg=245))
    title: Style = field(default_factory=lambda: Style(fg=255, bold=True))
    border: Style = field(default_factory=lambda: Style(fg=240))
    accent: Style = field(default_factory=lambda: Style(fg=45))
    focus: Style = field(default_factory=lambda: Style(fg=232, bg=45, bold=True))
    header: Style = field(default_factory=lambda: Style(fg=250, bold=True))
    rule: Style = field(default_factory=lambda: Style(fg=238))

    def tone(self, name: str | None, bold: bool = False) -> Style:
        if not name:
            return self.fg.with_(bold=bold) if bold else self.fg
        return Style(fg=TONES.get(str(name).lower(), 252), bold=bold)


def wrap(text: str, width: int) -> list[str]:
    if width <= 0:
        return []
    out: list[str] = []
    for para in str(text).split("\n"):
        words = para.split()
        if not words:
            out.append("")
            continue
        line = ""
        for w in words:
            cand = w if not line else line + " " + w
            if len(cand) <= width:
                line = cand
            else:
                if line:
                    out.append(line)
                while len(w) > width:
                    out.append(w[:width])
                    w = w[width:]
                line = w
        out.append(line)
    return out


def fmt_num(v: Any) -> str:
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, (int, float)):
        f = float(v)
        if f.is_integer():
            return f"{int(f):,}"
        return f"{f:,.2f}".rstrip("0").rstrip(".")
    if v is None:
        return ""
    return str(v)


@dataclass
class Focusable:
    node_id: str
    kind: str
    label: str
    action: Any = None
    index: int = 0


class Renderer:
    def __init__(self, library: Library, theme: Theme | None = None):
        self.library = library
        self.theme = theme or Theme()
        self.focusables: list[Focusable] = []
        self.focus_index = 0
        self.selected_row: dict[str, int] = {}
        self.values: dict[str, str] = {}
        self.width = 80

    # ---- public -------------------------------------------------------
    def render(self, doc: Document, width: int = 80, height: int | None = None,
               evaluator: Evaluator | None = None) -> Canvas:
        ev = evaluator or Evaluator(self.library)
        root = ev.build(doc)
        self.focusables = []
        self.width = width
        if root is None:
            canvas = Canvas(width, height or 3)
            canvas.text(0, 0, "waiting for the first statement…", self.theme.dim)
            return canvas
        h = self._height(root, width)
        total = max(h, height or 0)
        canvas = Canvas(width, total)
        self._draw(root, canvas, 0, 0, width, ev)
        if self.focusables:
            self.focus_index = min(self.focus_index, len(self.focusables) - 1)
        return canvas

    # ---- measurement --------------------------------------------------
    def _height(self, node: Node | None, width: int) -> int:
        if node is None or node.comp is None:
            return 1
        p = node.comp.primitive
        props = node.props
        w = max(1, width)
        if p == "stack":
            gap = int(props.get("gap") or 0)
            if str(props.get("direction", "vertical")) == "horizontal":
                inner = self._columns(width, len(node.children), gap)
                return max([self._height(c, cw) for c, cw in zip(node.children, inner)] or [0])
            return sum(self._height(c, w) for c in node.children) + gap * max(0, len(node.children) - 1)
        if p == "grid":
            cols = max(1, int(props.get("columns") or 2))
            gap = int(props.get("gap") or 1)
            inner = self._columns(width, cols, gap)
            rows = [node.children[i:i + cols] for i in range(0, len(node.children), cols)]
            total = 0
            for row in rows:
                total += max([self._height(c, inner[j]) for j, c in enumerate(row)] or [0])
            return total + gap * max(0, len(rows) - 1)
        if p == "card":
            body = sum(self._height(c, w - 4) for c in node.children)
            body += max(0, len(node.children) - 1) * int(props.get("gap") or 0)
            return body + 2
        if p == "heading":
            return 2 if props.get("subtitle") else 1
        if p == "text":
            return len(wrap(props.get("value", props.get("text", "")), w))
        if p in ("badge", "divider", "progress", "sparkline", "tabs"):
            return 1
        if p == "stat":
            return 3
        if p == "table":
            rows = props.get("rows") or []
            cap = len(wrap(str(props.get("caption", "")), w)) if props.get("caption") else 0
            return 2 + len(rows) + cap
        if p == "barchart":
            data = props.get("data") or []
            cap = len(wrap(str(props.get("caption", "")), w)) if props.get("caption") else 0
            return len(data) + cap
        if p == "button":
            return 1
        if p == "input":
            return 4
        if p == "callout":
            title = 1 if props.get("title") else 0
            return title + len(wrap(props.get("value", ""), max(1, w - 4))) + (1 if props.get("title") else 0)
        if p == "kv":
            rows = props.get("rows") or []
            return len(rows)
        if p == "list":
            items = props.get("items") or []
            total = 0
            for it in items:
                total += len(wrap(it, max(1, w - 2)))
            return total
        return 1

    def _columns(self, width: int, count: int, gap: int) -> list[int]:
        if count <= 0:
            return []
        total_gap = gap * (count - 1)
        each = max(1, (width - total_gap) // count)
        cols = [each] * count
        cols[-1] = max(1, width - total_gap - each * (count - 1))
        return cols

    # ---- drawing ------------------------------------------------------
    def _draw(self, node: Node | None, canvas: Canvas, x: int, y: int,
              width: int, ev: Evaluator) -> int:
        if node is None or node.comp is None:
            return 1
        p = node.comp.primitive
        props = node.props
        th = self.theme
        w = max(1, width)

        if p == "stack":
            gap = int(props.get("gap") or 0)
            if str(props.get("direction", "vertical")) == "horizontal":
                weights = props.get("weights")
                if isinstance(weights, list) and len(weights) == len(node.children):
                    total = float(sum(weights)) or 1.0
                    usable = w - gap * (len(node.children) - 1)
                    cols = [max(1, int(usable * float(wt) / total)) for wt in weights]
                    cols[-1] = max(1, usable - sum(cols[:-1]))
                else:
                    cols = self._columns(w, len(node.children), gap)
                cx = x
                tallest = 0
                for child, cw in zip(node.children, cols):
                    h = self._draw(child, canvas, cx, y, cw, ev)
                    tallest = max(tallest, h)
                    cx += cw + gap
                return tallest
            cy = y
            for child in node.children:
                cy += self._draw(child, canvas, x, cy, w, ev) + gap
            return cy - y - gap if node.children else 0

        if p == "grid":
            cols = max(1, int(props.get("columns") or 2))
            gap = int(props.get("gap") or 1)
            widths = self._columns(w, cols, gap)
            cy = y
            for i in range(0, len(node.children), cols):
                row = node.children[i:i + cols]
                tallest = 0
                cx = x
                for j, child in enumerate(row):
                    h = self._draw(child, canvas, cx, cy, widths[j], ev)
                    tallest = max(tallest, h)
                    cx += widths[j] + gap
                cy += tallest + gap
            return cy - y - gap if node.children else 0

        if p == "card":
            title = props.get("title")
            gap = int(props.get("gap") or 0)
            inner_w = w - 4
            body_h = 0
            for c in node.children:
                body_h += self._height(c, inner_w) + gap
            body_h = max(0, body_h - gap)
            h = body_h + 2
            tone = props.get("tone")
            border = th.tone(tone) if tone else th.border
            canvas.box(x, y, w, h, border,
                       title=str(title) if title else "",
                       title_style=th.tone(tone, bold=True) if title else th.title)
            cy = y + 1
            for c in node.children:
                cy += self._draw(c, canvas, x + 2, cy, inner_w, ev) + gap
            return h

        if p == "heading":
            canvas.text(x, y, str(props.get("title", "")), th.title, w)
            if props.get("subtitle"):
                canvas.text(x, y + 1, str(props["subtitle"]), th.dim, w)
            return 2 if props.get("subtitle") else 1

        if p == "text":
            lines = wrap(props.get("value", props.get("text", "")), w)
            style = th.tone(props.get("tone")) if props.get("tone") else th.fg
            if props.get("muted"):
                style = th.dim
            for i, line in enumerate(lines):
                canvas.text(x, y + i, line, style, w)
            return len(lines)

        if p == "badge":
            label = f" {props.get('label', '')} "
            style = Style(fg=232, bg=TONES.get(str(props.get("tone", "info")).lower(), 45), bold=True)
            canvas.text(x, y, label, style, w)
            return 1

        if p == "stat":
            label = str(props.get("label", ""))
            value = fmt_num(props.get("value"))
            delta = props.get("delta")
            canvas.text(x, y, label.upper(), th.dim, w)
            canvas.text(x, y + 1, value, Style(fg=255, bold=True), w)
            if delta is not None:
                tone = "ok" if str(delta).strip().startswith("+") else "bad" if str(delta).strip().startswith("-") else None
                canvas.text(x + len(value) + 1, y + 1, str(delta), th.tone(tone), max(0, w - len(value) - 1))
            return 3

        if p == "table":
            cols = [str(c) for c in (props.get("columns") or [])]
            rows = props.get("rows") or []
            align = props.get("align") or []
            cap_lines = wrap(str(props.get("caption", "")), w) if props.get("caption") else []
            for i, line in enumerate(cap_lines):
                canvas.text(x, y + i, line, th.dim, w)
            y += len(cap_lines)
            widths = self._table_widths(cols, rows, w)
            cx = x
            for i, col in enumerate(cols):
                canvas.text(cx, y, col.upper()[:widths[i]], th.header, widths[i])
                cx += widths[i] + 1
            canvas.hline(x, y + 1, w, "─", th.rule)
            selected = self.selected_row.get(node.id, int(props.get("selected") or -1))
            focusable = bool(props.get("selectable"))
            if focusable:
                self.focusables.append(Focusable(node.id, "table", str(props.get("caption", "table")),
                                                 props.get("onSelect"), len(self.focusables)))
            for r, row in enumerate(rows):
                cy = y + 2 + r
                is_sel = focusable and selected == r
                style = th.focus if is_sel else th.fg
                cx = x
                for i, cell in enumerate(row[:len(cols)]):
                    text = fmt_num(cell)
                    right = str(align[i]) == "right" if i < len(align) else False
                    text = text[:widths[i]]
                    text = text.rjust(widths[i]) if right else text.ljust(widths[i])
                    canvas.text(cx, cy, text, style, widths[i])
                    cx += widths[i] + 1
            return 2 + len(rows) + len(cap_lines)

        if p == "barchart":
            data = props.get("data") or []
            cap_lines = wrap(str(props.get("caption", "")), w) if props.get("caption") else []
            for i, line in enumerate(cap_lines):
                canvas.text(x, y + i, line, th.dim, w)
            y += len(cap_lines)
            label_w = max([len(str(d.get("label", ""))) for d in data] or [0])
            label_w = min(label_w, max(6, w // 3))
            values = [abs(float(d.get("value") or 0)) for d in data] or [1]
            peak = max(values) or 1
            bar_w = max(4, w - label_w - 8)
            for i, d in enumerate(data):
                label = str(d.get("label", ""))[:label_w]
                val = float(d.get("value") or 0)
                n = int(round(abs(val) / peak * bar_w))
                tone = d.get("tone")
                style = th.tone(tone) if tone else th.accent
                canvas.text(x, y + i, label.ljust(label_w), th.fg, label_w)
                canvas.text(x + label_w + 1, y + i, "█" * n, style, bar_w)
                canvas.text(x + label_w + 1 + bar_w, y + i, f"{fmt_num(val):>5}", th.dim, 6)
            return len(data) + len(cap_lines)

        if p == "sparkline":
            raw = props.get("data") or []
            data = []
            for v in raw:
                try:
                    data.append(float(v))
                except (TypeError, ValueError):
                    continue  # a half-streamed array can hold None or text
            blocks = " ▁▂▃▄▅▆▇█"
            if not data:
                return 1
            lo, hi = min(data), max(data)
            span = (hi - lo) or 1
            s = "".join(blocks[min(8, int((v - lo) / span * 8))] for v in data)
            canvas.text(x, y, s, th.tone(props.get("tone")) if props.get("tone") else th.accent, w)
            return 1

        if p == "progress":
            frac = max(0.0, min(1.0, float(props.get("value") or 0)))
            label = str(props.get("label", ""))
            bar_w = max(4, w - len(label) - 8)
            filled = int(round(frac * bar_w))
            canvas.text(x, y, label, th.dim, w)
            bx = x + len(label) + (1 if label else 0)
            canvas.text(bx, y, "█" * filled, th.tone(props.get("tone")) if props.get("tone") else th.accent, bar_w)
            canvas.text(bx + filled, y, "░" * (bar_w - filled), th.rule, bar_w - filled)
            canvas.text(bx + bar_w + 1, y, f"{int(frac*100)}%", th.dim, 5)
            return 1

        if p == "divider":
            canvas.hline(x, y, w, "─", th.rule)
            return 1

        if p == "tabs":
            items = props.get("items") or []
            active = props.get("active")
            cx = x
            for item in items:
                label = f" {item} "
                style = th.focus if str(item) == str(active) else th.dim
                canvas.text(cx, y, label, style, w - (cx - x))
                cx += len(label) + 1
            return 1

        if p == "button":
            label = str(props.get("label", "Button"))
            idx = len(self.focusables)
            self.focusables.append(Focusable(node.id, "button", label, props.get("onClick"), idx))
            focused = self.focusables and idx == self.focus_index
            style = th.focus if focused else Style(fg=255, bg=238)
            if props.get("tone") and not focused:
                style = Style(fg=TONES.get(str(props["tone"]).lower(), 45), bg=236, bold=True)
            canvas.text(x, y, f" {label} ", style, w)
            return 1

        if p == "input":
            label = str(props.get("label", ""))
            value = self.values.get(node.id, str(props.get("value", "")))
            idx = len(self.focusables)
            self.focusables.append(Focusable(node.id, "input", label, None, idx))
            focused = self.focusables and idx == self.focus_index
            canvas.text(x, y, label, th.dim, w)
            border = th.accent if focused else th.border
            canvas.box(x, y + 1, min(w, max(12, len(value) + 6)), 3, border)
            canvas.text(x + 2, y + 2, value or str(props.get("placeholder", "")),
                        th.fg if value else th.dim, w - 4)
            if focused:
                canvas.text(x + 2 + len(value), y + 2, "▏", th.accent, 1)
            return 4

        if p == "callout":
            tone = props.get("tone") or "info"
            style = th.tone(tone)
            body = wrap(props.get("value", ""), max(1, w - 4))
            canvas.vline(x, y, len(body) + (1 if props.get("title") else 0), "▌", style)
            cy = y
            if props.get("title"):
                canvas.text(x + 2, cy, str(props["title"]), style.with_(bold=True), w - 2)
                cy += 1
            for line in body:
                canvas.text(x + 2, cy, line, th.fg, w - 2)
                cy += 1
            return cy - y

        if p == "kv":
            rows = props.get("rows") or []
            key_w = min(max([len(str(r.get("key", ""))) for r in rows] or [0]), max(8, w // 2))
            for i, row in enumerate(rows):
                canvas.text(x, y + i, str(row.get("key", ""))[:key_w], th.dim, key_w)
                canvas.text(x + key_w + 2, y + i, fmt_num(row.get("value")), th.fg, w - key_w - 2)
            return len(rows)

        if p == "list":
            items = props.get("items") or []
            cy = y
            for item in items:
                lines = wrap(item, max(1, w - 2))
                canvas.text(x, cy, "•", th.accent, 1)
                for i, line in enumerate(lines):
                    canvas.text(x + 2, cy + i, line, th.fg, w - 2)
                cy += len(lines)
            return cy - y

        canvas.text(x, y, f"[{node.name}]", th.dim, w)
        return 1

    def _table_widths(self, cols: list[str], rows: list, width: int) -> list[int]:
        if not cols:
            return []
        natural = []
        for i, col in enumerate(cols):
            widest = len(col)
            for row in rows:
                if i < len(row):
                    widest = max(widest, len(fmt_num(row[i])))
            natural.append(widest)
        total = sum(natural) + len(cols) - 1
        if total <= width:
            return natural
        # Shrink the widest columns first until it fits.
        widths = natural[:]
        while sum(widths) + len(widths) - 1 > width:
            i = widths.index(max(widths))
            if widths[i] <= 4:
                break
            widths[i] -= 1
        return widths


def render_document(doc: Document, library: Library, width: int = 80,
                    state: dict | None = None, focus: int = 0) -> str:
    r = Renderer(library)
    r.focus_index = focus
    ev = Evaluator(library, state)
    return r.render(doc, width, evaluator=ev).to_ansi()
