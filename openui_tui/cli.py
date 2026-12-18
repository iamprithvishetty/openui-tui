"""Command line entry point."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .app import run_interactive
from .library import Library, load_library
from .parser import parse
from .render import Renderer, Theme
from .stream import StreamRenderer, chunk_text
from .evaluator import Evaluator

HERE = Path(__file__).resolve().parent
DEMOS = HERE.parent / "demos"


def _lib(args) -> Library:
    path = args.library or (DEMOS / "pulse.json")
    return load_library(path)


def cmd_render(args) -> int:
    lib = _lib(args)
    text = Path(args.file).read_text() if args.file else sys.stdin.read()
    doc = parse(text)
    r = Renderer(lib)
    canvas = r.render(doc, args.width)
    print(canvas.to_text() if args.plain else canvas.to_ansi())
    if args.stats:
        print(f"\n{doc.statement_count} statements · "
              f"incomplete={doc.incomplete} · unresolved={doc.unresolved} · "
              f"orphans={doc.orphaned} · errors={doc.errors}", file=sys.stderr)
    return 0


def cmd_stream(args) -> int:
    lib = _lib(args)
    text = Path(args.file).read_text() if args.file else sys.stdin.read()
    sr = StreamRenderer(lib, width=args.width, height=args.height)
    sr.play(chunk_text(text, args.chunk), delay=args.delay)
    return 0


def cmd_demo(args) -> int:
    lib = _lib(args)
    text = (DEMOS / args.name).read_text() if not args.name.endswith(".oui") else Path(args.name).read_text()
    if args.interactive:
        run_interactive(lib, text, width=args.width, height=args.height)
        return 0
    sr = StreamRenderer(lib, width=args.width, height=args.height)
    sr.play(chunk_text(text, args.chunk), delay=args.delay, final_pause=args.pause)
    return 0


def cmd_prompt(args) -> int:
    lib = _lib(args)
    print(lib.system_prompt(preamble=args.preamble or "", max_lines=args.max_lines))
    return 0


def cmd_library(args) -> int:
    lib = _lib(args)
    print(json.dumps(lib.to_dict(), indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="openui-tui",
                                description="Render OpenUI Lang in a terminal.")
    p.add_argument("--library", help="path to a library JSON file")
    p.add_argument("--width", type=int, default=92)
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("render", help="render a .oui file once")
    r.add_argument("file", nargs="?")
    r.add_argument("--plain", action="store_true", help="strip ANSI colour")
    r.add_argument("--stats", action="store_true", help="print parse stats to stderr")
    r.set_defaults(func=cmd_render)

    s = sub.add_parser("stream", help="stream a .oui file into the terminal")
    s.add_argument("file", nargs="?")
    s.add_argument("--chunk", type=int, default=4)
    s.add_argument("--delay", type=float, default=0.012)
    s.add_argument("--height", type=int, default=34)
    s.set_defaults(func=cmd_stream)

    d = sub.add_parser("demo", help="play a bundled demo")
    d.add_argument("name", nargs="?", default="patch-plan.oui")
    d.add_argument("--chunk", type=int, default=4)
    d.add_argument("--delay", type=float, default=0.012)
    d.add_argument("--pause", type=float, default=1.5)
    d.add_argument("--height", type=int, default=34)
    d.add_argument("--interactive", action="store_true")
    d.set_defaults(func=cmd_demo)

    pr = sub.add_parser("prompt", help="print the system prompt for a library")
    pr.add_argument("--preamble")
    pr.add_argument("--max-lines", type=int, default=0)
    pr.set_defaults(func=cmd_prompt)

    li = sub.add_parser("library", help="print a library as JSON")
    li.set_defaults(func=cmd_library)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
