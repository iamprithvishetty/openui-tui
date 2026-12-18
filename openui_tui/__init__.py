"""openui-tui: an OpenUI Lang renderer for the terminal.

A faithful implementation of the OpenUI Lang parser, evaluator and streaming
runtime that draws interfaces with terminal cells instead of DOM nodes.
"""

__version__ = "0.1.0"

from .lexer import tokenize
from .parser import parse, StreamingParser
from .library import Library, load_library
from .render import render_document
from .stream import StreamRenderer
from .merge import merge_statements

__all__ = [
    "tokenize",
    "parse",
    "StreamingParser",
    "Library",
    "load_library",
    "render_document",
    "StreamRenderer",
    "merge_statements",
]
