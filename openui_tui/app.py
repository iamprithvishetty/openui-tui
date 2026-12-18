"""Interactive loop: keys move focus, Enter fires the action on a control.

The renderer is stateless between frames; all interactivity lives in the
evaluator's state store, which is exactly how `$state` and `Set(...)` are
meant to work.
"""
from __future__ import annotations

import os
import select
import sys

from .evaluator import Evaluator
from .library import Library
from .parser import parse
from .render import Renderer
from .stream import CLEAR, HIDE, SHOW


def _read_key(fd: int) -> str:
    data = os.read(fd, 8).decode("utf-8", "ignore")
    if data.startswith("\x1b["):
        return {"\x1b[A": "up", "\x1b[B": "down", "\x1b[C": "right", "\x1b[D": "left"}.get(data, "")
    if data in ("\r", "\n"):
        return "enter"
    if data == " ":
        return "space"
    if data == "\t":
        return "tab"
    if data == "q":
        return "quit"
    return data


def run_interactive(library: Library, text: str, width: int = 92, height: int = 34,
                    state: dict | None = None) -> None:
    doc = parse(text)
    ev = Evaluator(library, state)
    renderer = Renderer(library)
    fd = sys.stdin.fileno()
    old = None
    try:
        import termios
        import tty
        old = termios.tcgetattr(fd)
        tty.setcbreak(fd)
        sys.stdout.write(HIDE)
        while True:
            canvas = renderer.render(doc, width, height, evaluator=ev)
            sys.stdout.write(CLEAR + canvas.to_ansi() + "\n")
            sys.stdout.flush()
            key = _read_key(fd)
            if key == "quit":
                break
            if key in ("down", "tab"):
                if renderer.focusables:
                    renderer.focus_index = (renderer.focus_index + 1) % len(renderer.focusables)
            elif key == "up":
                if renderer.focusables:
                    renderer.focus_index = (renderer.focus_index - 1) % len(renderer.focusables)
            elif key in ("enter", "space"):
                if renderer.focusables:
                    f = renderer.focusables[renderer.focus_index]
                    if f.kind == "table":
                        cur = renderer.selected_row.get(f.node_id, 0)
                        renderer.selected_row[f.node_id] = (cur + 1) % max(1, 99)
                    _fire(f.action, ev)
    finally:
        if old is not None:
            import termios
            termios.tcsetattr(fd, termios.TCSADRAIN, old)
        sys.stdout.write(SHOW)


def _fire(action, ev: Evaluator) -> None:
    if action is None:
        return
    steps = getattr(action, "steps", action)
    if not isinstance(steps, list):
        return
    for step in steps:
        if step.get("step") == "Set":
            target = step.get("arg0") or step.get("target")
            value = step.get("arg1") or step.get("value")
            if target:
                ev.set_state(str(target), value)
