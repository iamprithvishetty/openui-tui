"""Render a streaming session straight into an mp4.

Left panel: the OpenUI Lang text as it arrives.
Right panel: the terminal UI the renderer draws from it, live.

Frames are piped to ffmpeg as raw RGB; nothing touches disk.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image, ImageDraw, ImageFont

from openui_tui.library import load_library
from openui_tui.stream import StreamRenderer

ROOT = Path(__file__).resolve().parents[1]
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
FONT_B = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"

BG = (11, 14, 20)
PANEL = (15, 19, 27)
EDGE = (38, 45, 58)
FG = (214, 220, 232)
DIM = (120, 130, 148)
ACCENT = (86, 200, 220)

PALETTE = {
    232: (20, 24, 30), 236: (34, 40, 50), 238: (48, 55, 68), 240: (70, 78, 92),
    244: (140, 148, 165), 245: (160, 168, 185), 250: (196, 202, 214),
    252: (214, 220, 232), 255: (240, 244, 250),
    42: (110, 210, 140), 45: (86, 200, 220), 203: (240, 110, 120),
    214: (240, 180, 90),
}

CW, CH = 9, 19
PAD = 18
ROWS = 40
LANG_COLS, UI_COLS = 46, 100
W = PAD * 2 + (LANG_COLS + UI_COLS) * CW + 20
H = PAD * 2 + ROWS * CH + 46

_F = {}


def font(bold: bool, size: int = 15):
    key = (bold, size)
    if key not in _F:
        _F[key] = ImageFont.truetype(FONT_B if bold else FONT, size)
    return _F[key]


def _rgb(style):
    if style is None:
        return FG
    if style.bg is not None and style.reverse:
        return PALETTE.get(style.bg, FG)
    if style.fg is not None:
        return PALETTE.get(style.fg, FG)
    return FG


def _draw_runs(d, x, y, cells, font_plain, font_bold, limit):
    """Draw a row of styled cells as runs of equal style, not per character."""
    i = 0
    n = min(len(cells), limit)
    while i < n:
        ch, st = cells[i]
        j = i + 1
        while j < n and cells[j][1] == st:
            j += 1
        text = "".join(c[0] for c in cells[i:j]).rstrip()
        if text:
            d.text((x + i * CW, y), text, font=font_bold if st.bold else font_plain,
                   fill=_rgb(st))
        i = j


def frame(lang_text, canvas, title="", subtitle=""):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    fb, fr = font(True), font(False)

    d.text((PAD, PAD - 6), title, font=fb, fill=FG)
    if subtitle:
        w = d.textlength(title, font=fb)
        d.text((PAD + w + 12, PAD - 6), subtitle, font=fr, fill=DIM)

    top = PAD + 26
    left = (PAD, top, PAD + LANG_COLS * CW + 10, top + ROWS * CH + 10)
    right_x = left[2] + 14
    right = (right_x, top, right_x + UI_COLS * CW + 10, top + ROWS * CH + 10)
    for box in (left, right):
        d.rectangle(box, fill=PANEL, outline=EDGE)

    wrapped = []
    for line in lang_text.split("\n"):
        while len(line) > LANG_COLS:
            wrapped.append(line[:LANG_COLS])
            line = "  " + line[LANG_COLS:]
        wrapped.append(line)
    shown = wrapped[-(ROWS - 2):]
    y = top + 6
    for i, line in enumerate(shown):
        d.text((PAD + 6, y), line, font=fr,
               fill=ACCENT if i == len(shown) - 1 else DIM)
        y += CH

    for ry in range(min(ROWS, canvas.height)):
        row = canvas.cells[ry][:UI_COLS]
        yy = top + 6 + ry * CH
        # backgrounds first, so a filled control never paints over its label
        run_start = None
        for rx, (ch, st) in enumerate(row + [(" ", None)]):
            if st is not None and st.bg is not None:
                if run_start is None:
                    run_start = rx
            elif run_start is not None:
                x0 = right_x + 5 + run_start * CW
                x1 = right_x + 5 + rx * CW
                d.rectangle((x0 - 1, yy - 2, x1 - 1, yy + CH - 4),
                            fill=PALETTE.get(row[run_start][1].bg, (40, 46, 58)))
                run_start = None
        _draw_runs(d, right_x + 5, yy, row, fr, fb, UI_COLS)
    return img


def title_card(title, lines, note=""):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    fb, fr = font(True, 34), font(False, 19)
    y = H // 2 - 90
    d.text((PAD + 6, y), title, font=fb, fill=FG)
    y += 56
    for line in lines:
        d.text((PAD + 6, y), line, font=fr, fill=DIM)
        y += 30
    if note:
        d.text((PAD + 6, H - 70), note, font=fr, fill=ACCENT)
    return img


def record(demo, out_path, fps=12, chars_per_frame=3, hold_seconds=3.0,
           title="OpenUI Lang -> terminal", subtitle="openui-tui streaming renderer",
           intro=None, outro=None):
    lib = load_library(ROOT / "demos" / "pulse.json")
    text = (ROOT / "demos" / demo).read_text()
    sr = StreamRenderer(lib, width=UI_COLS, height=ROWS)

    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo",
           "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
           "-c:v", "libx264", "-preset", "medium", "-crf", "19",
           "-pix_fmt", "yuv420p", str(out_path)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)

    def emit(img):
        proc.stdin.write(img.tobytes())

    if intro:
        for _ in range(int(fps * 2.5)):
            emit(title_card(*intro))

    buf = ""
    for i in range(0, len(text), chars_per_frame):
        piece = text[i:i + chars_per_frame]
        buf += piece
        emit(frame(buf, sr.feed(piece).canvas, title, subtitle))

    last = frame(buf, sr.frame().canvas, title, subtitle)
    for _ in range(int(fps * hold_seconds)):
        emit(last)

    if outro:
        for _ in range(int(fps * 2.5)):
            emit(title_card(*outro))

    proc.stdin.close()
    proc.wait()
    return out_path


INTRO = (
    "OpenUI, in a terminal",
    [
        "The model answers in OpenUI Lang. The renderer draws it as cells.",
        "No browser, no JavaScript, no network. 80 columns is the viewport.",
        "",
        "Left: the language arriving.   Right: the interface it builds, live.",
    ],
    "openui-tui  -  Renderer track  -  Burn The Chat",
)

OUTRO = (
    "openui-tui",
    [
        "Parser, evaluator, layout engine, streaming runtime.",
        "35 tests. Any component library, described in JSON.",
        "",
        "github.com/prithvishetty/openui-tui",
    ],
    "Renderer track  -  Burn The Chat  -  December 2026",
)

if __name__ == "__main__":
    demo = sys.argv[1] if len(sys.argv) > 1 else "patch-plan.oui"
    out = sys.argv[2] if len(sys.argv) > 2 else str(ROOT / "build" / "demo.mp4")
    record(demo, out, intro=INTRO, outro=OUTRO)
    print("wrote", out)
