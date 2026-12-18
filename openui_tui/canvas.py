"""A cell grid with styles, and the ANSI serialiser.

Every component ultimately writes characters into a Canvas. Keeping one
grid means layout, borders and colour are solved once, and a frame can be
dumped as text, as ANSI for a terminal, or as an image for a demo recording.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

RESET = "\x1b[0m"
BOLD = "\x1b[1m"
DIM = "\x1b[2m"
ITALIC = "\x1b[3m"
UNDERLINE = "\x1b[4m"
REVERSE = "\x1b[7m"


@dataclass(frozen=True)
class Style:
    fg: int | None = None
    bg: int | None = None
    bold: bool = False
    dim: bool = False
    reverse: bool = False
    underline: bool = False

    def with_(self, **kw) -> "Style":
        return replace(self, **kw)

    def ansi(self) -> str:
        parts = []
        if self.bold:
            parts.append(BOLD)
        if self.dim:
            parts.append(DIM)
        if self.italic if hasattr(self, "italic") else False:
            parts.append(ITALIC)
        if self.underline:
            parts.append(UNDERLINE)
        if self.reverse:
            parts.append(REVERSE)
        if self.fg is not None:
            parts.append(f"\x1b[38;5;{self.fg}m")
        if self.bg is not None:
            parts.append(f"\x1b[48;5;{self.bg}m")
        return "".join(parts)


BLANK = (" ", Style())


class Canvas:
    def __init__(self, width: int, height: int):
        self.width = max(1, width)
        self.height = max(1, height)
        self.cells = [[BLANK for _ in range(self.width)] for _ in range(self.height)]

    def put(self, x: int, y: int, ch: str, style: Style | None = None) -> None:
        if 0 <= x < self.width and 0 <= y < self.height:
            self.cells[y][x] = (ch[0], style or Style())

    def text(self, x: int, y: int, s: str, style: Style | None = None,
             max_width: int | None = None) -> int:
        limit = self.width - x if max_width is None else min(max_width, self.width - x)
        for i, ch in enumerate(s[:max(0, limit)]):
            self.put(x + i, y, ch, style)
        return min(len(s), max(0, limit))

    def fill(self, x: int, y: int, w: int, h: int, style: Style) -> None:
        for yy in range(y, y + h):
            for xx in range(x, x + w):
                self.put(xx, yy, " ", style)

    def hline(self, x: int, y: int, w: int, ch: str = "─", style: Style | None = None) -> None:
        for i in range(w):
            self.put(x + i, y, ch, style)

    def vline(self, x: int, y: int, h: int, ch: str = "│", style: Style | None = None) -> None:
        for i in range(h):
            self.put(x, y + i, ch, style)

    def box(self, x: int, y: int, w: int, h: int, style: Style | None = None,
            title: str = "", title_style: Style | None = None) -> None:
        if w < 2 or h < 2:
            return
        self.put(x, y, "╭", style)
        self.put(x + w - 1, y, "╮", style)
        self.put(x, y + h - 1, "╰", style)
        self.put(x + w - 1, y + h - 1, "╯", style)
        self.hline(x + 1, y, w - 2, "─", style)
        self.hline(x + 1, y + h - 1, w - 2, "─", style)
        self.vline(x, y + 1, h - 2, "│", style)
        self.vline(x + w - 1, y + 1, h - 2, "│", style)
        if title:
            self.text(x + 2, y, f" {title} ", title_style or style)

    # ---- output -------------------------------------------------------
    def to_text(self) -> str:
        return "\n".join("".join(c[0] for c in row).rstrip() for row in self.cells)

    def to_ansi(self) -> str:
        out = []
        for row in self.cells:
            cur = Style()
            buf = []
            for ch, st in row:
                if st != cur:
                    buf.append(RESET + st.ansi())
                    cur = st
                buf.append(ch)
            out.append("".join(buf) + RESET)
        return "\n".join(line.rstrip() for line in out)

    def to_frames(self):
        """Row-major (char, style) tuples, for the image exporter."""
        return self.cells
