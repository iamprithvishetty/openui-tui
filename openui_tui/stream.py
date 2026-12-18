"""Streaming runtime: text arrives in chunks, the frame redraws in place.

This is the part the OpenUI docs call the renderer's job: "structure renders
first, then data fills in". A chunk boundary can land anywhere - mid-string,
mid-bracket - so the parser auto-closes what it has and the renderer draws
whatever is already valid.
"""
from __future__ import annotations

import os
import select
import sys
import time
from dataclasses import dataclass
from typing import Iterable, Iterator

from .canvas import Canvas
from .evaluator import Evaluator
from .library import Library
from .parser import Document, StreamingParser
from .render import Renderer, Theme

CLEAR = "\x1b[2J\x1b[H"
HIDE = "\x1b[?25l"
SHOW = "\x1b[?25h"


@dataclass
class Frame:
    canvas: Canvas
    doc: Document
    focusables: list


class StreamRenderer:
    def __init__(self, library: Library, width: int = 92, height: int = 34,
                 state: dict | None = None, theme: Theme | None = None):
        self.library = library
        self.parser = StreamingParser()
        self.renderer = Renderer(library, theme)
        self.state = dict(state or {})
        self.width = width
        self.height = height
        self.text = ""
        self.doc: Document | None = None

    def feed(self, chunk: str) -> Frame:
        self.text += chunk
        self.doc = self.parser.set(self.text)
        ev = Evaluator(self.library, self.state)
        canvas = self.renderer.render(self.doc, self.width, self.height, evaluator=ev)
        return Frame(canvas, self.doc, list(self.renderer.focusables))

    def frame(self) -> Frame:
        return self.feed("")

    # ---- terminal playback -------------------------------------------
    def play(self, chunks: Iterable[str], delay: float = 0.02,
             stream=sys.stdout, final_pause: float = 0.0) -> Frame:
        stream.write(HIDE)
        last = None
        for chunk in chunks:
            last = self.feed(chunk)
            stream.write(CLEAR + last.canvas.to_ansi() + "\n")
            stream.flush()
            if delay:
                time.sleep(delay)
        if final_pause:
            time.sleep(final_pause)
        stream.write(SHOW)
        return last  # type: ignore[return-value]


def chunk_text(text: str, size: int = 6) -> Iterator[str]:
    """Split text into model-like chunks: a few characters at a time."""
    for i in range(0, len(text), size):
        yield text[i:i + size]


def chunks_by_line(text: str, chars_per_second: float = 220.0) -> Iterator[str]:
    """Emit line-sized chunks with sub-chunking, closer to a real token stream."""
    step = max(1, int(chars_per_second / 60))
    for line in text.splitlines(keepends=True):
        for i in range(0, len(line), step):
            yield line[i:i + step]
