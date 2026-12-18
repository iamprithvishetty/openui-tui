"""Edit mode: apply a patch of statements to an existing program.

A model that edits an interface does not resend the whole thing. It sends the
statements that change. The patch overrides statements by id, new ids are
appended, and anything no longer reachable from `root` is dropped so the
program does not grow stale fragments. `$state` statements are always kept:
they are read at runtime, not through a reference.
"""
from __future__ import annotations

from . import ast
from .lexer import tokenize
from .parser import parse_expression, split_statements


def strip_fences(text: str) -> str:
    """Remove a Markdown code fence a model wrapped its answer in."""
    out = []
    for line in text.splitlines():
        if line.strip().startswith("```"):
            continue
        out.append(line)
    return "\n".join(out)


def _statements(text: str):
    """Return [(id, source text, expression tokens)] for a program."""
    rows = []
    for stmt in split_statements(tokenize(text)):
        end = stmt.end if stmt.end else len(text)
        rows.append((stmt.id, text[stmt.start:end].strip(), stmt.tokens))
    return rows


def _refs(tokens) -> set[str]:
    out: set[str] = set()
    node = parse_expression(tokens)
    for sub in ast.walk(node):
        if isinstance(sub, ast.Ref):
            out.add(sub.n)
    return out


def merge_statements(existing: str, patch: str, root_id: str = "root") -> str:
    base = _statements(existing)
    if not base:
        return strip_fences(patch).strip()
    changes = _statements(strip_fences(patch))
    if not changes:
        return existing

    order = [sid for sid, _, _ in base]
    source = {sid: raw for sid, raw, _ in base}
    tokens = {sid: toks for sid, _, toks in base}
    for sid, raw, toks in changes:
        if sid not in source:
            order.append(sid)
        source[sid] = raw
        tokens[sid] = toks

    # Keep what root reaches, plus every $state statement.
    keep = {sid for sid in order if sid.startswith("$")}
    if root_id in source:
        keep.add(root_id)
        queue = [root_id]
        while queue:
            sid = queue.pop()
            if sid not in tokens:
                continue
            for ref in _refs(tokens[sid]):
                if ref in source and ref not in keep:
                    keep.add(ref)
                    queue.append(ref)
    return "\n".join(source[sid] for sid in order if sid in keep and source[sid])
