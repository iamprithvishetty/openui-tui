"""Parser for OpenUI Lang.

Three layers, mirroring the reference implementation:

1. ``auto_close`` closes strings and brackets left open mid-stream so a
   partial answer still parses.
2. ``split_statements`` cuts the token stream into ``id = expression``
   statements at depth-0 newlines (ternaries may wrap lines).
3. ``parse_expression`` is a Pratt parser over the expression tokens.

``parse`` builds a :class:`Document` and reports what the reference calls
``meta``: incomplete, unresolved references, orphans and errors.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from . import ast
from .lexer import T, Token, tokenize

PREC_TERNARY = 1
PREC_OR = 2
PREC_AND = 3
PREC_EQ = 4
PREC_CMP = 5
PREC_ADD = 6
PREC_MUL = 7
PREC_UNARY = 8
PREC_MEMBER = 9

_INFIX = {
    T.QUESTION: PREC_TERNARY,
    T.OR: PREC_OR,
    T.AND: PREC_AND,
    T.EQEQ: PREC_EQ,
    T.NOTEQ: PREC_EQ,
    T.GREATER: PREC_CMP,
    T.LESS: PREC_CMP,
    T.GREATEREQ: PREC_CMP,
    T.LESSEQ: PREC_CMP,
    T.PLUS: PREC_ADD,
    T.MINUS: PREC_ADD,
    T.STAR: PREC_MUL,
    T.SLASH: PREC_MUL,
    T.PERCENT: PREC_MUL,
    T.DOT: PREC_MEMBER,
    T.LBRACK: PREC_MEMBER,
}


def auto_close(src: str) -> tuple[str, bool]:
    """Close an unfinished string/bracket run. Returns (text, was_incomplete)."""
    stack: list[str] = []
    in_str = ""
    esc = False
    for ch in src:
        if esc:
            esc = False
            continue
        if in_str and ch == "\\":
            esc = True
            continue
        if in_str:
            if ch == in_str:
                in_str = ""
            continue
        if ch in "\"'":
            in_str = ch
            continue
        if ch in "([{":
            stack.append(ch)
        elif ch == ")" and stack and stack[-1] == "(":
            stack.pop()
        elif ch == "]" and stack and stack[-1] == "[":
            stack.pop()
        elif ch == "}" and stack and stack[-1] == "{":
            stack.pop()
    incomplete = bool(in_str) or bool(stack)
    if not incomplete:
        return src, False
    out = src
    if in_str:
        if esc:
            out += "\\"
        out += in_str
    for opener in reversed(stack):
        out += {"(": ")", "[": "]", "{": "}"}[opener]
    return out, True


@dataclass
class RawStatement:
    id: str
    kind: T
    tokens: list[Token]
    start: int = 0
    end: int = 0


def split_statements(tokens: list[Token]) -> list[RawStatement]:
    out: list[RawStatement] = []
    pos = 0
    n = len(tokens)
    while pos < n:
        while pos < n and tokens[pos].t == T.NEWLINE:
            pos += 1
        if pos >= n or tokens[pos].t == T.EOF:
            break
        tok = tokens[pos]
        if tok.t not in (T.IDENT, T.TYPE, T.STATEVAR):
            while pos < n and tokens[pos].t not in (T.NEWLINE, T.EOF):
                pos += 1
            continue
        stmt_id = str(tok.v)
        kind = tok.t
        pos += 1
        if pos >= n or tokens[pos].t != T.EQUALS:
            while pos < n and tokens[pos].t not in (T.NEWLINE, T.EOF):
                pos += 1
            continue
        pos += 1
        expr: list[Token] = []
        depth = 0
        ternary = 0
        while pos < n and tokens[pos].t != T.EOF:
            tt = tokens[pos].t
            if tt == T.NEWLINE and depth <= 0 and ternary <= 0:
                peek = pos + 1
                while peek < n and tokens[peek].t == T.NEWLINE:
                    peek += 1
                nxt = tokens[peek].t if peek < n else T.EOF
                if nxt == T.QUESTION or (nxt == T.COLON and ternary > 0):
                    pos += 1
                    continue
                break
            if tt == T.NEWLINE:
                pos += 1
                continue
            if tt in (T.LPAREN, T.LBRACK, T.LBRACE):
                depth += 1
            elif tt in (T.RPAREN, T.RBRACK, T.RBRACE) and depth > 0:
                depth -= 1
            elif tt == T.QUESTION and depth == 0:
                ternary += 1
            elif tt == T.COLON and depth == 0 and ternary > 0:
                ternary -= 1
            expr.append(tokens[pos])
            pos += 1
        if expr:
            out.append(RawStatement(stmt_id, kind, expr, tok.start,
                                    tokens[pos].start if pos < n else tok.start))
    return out


class _ExprParser:
    def __init__(self, tokens: list[Token]):
        self.tokens = tokens
        self.pos = 0

    def cur(self) -> Token:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else Token(T.EOF)

    def adv(self) -> Token:
        tok = self.cur()
        self.pos += 1
        return tok

    def eat(self, kind: T) -> bool:
        if self.cur().t == kind:
            self.pos += 1
            return True
        return False

    def parse(self, min_prec: int = 0):
        left = self.prefix()
        while _INFIX.get(self.cur().t, 0) > min_prec:
            left = self.infix(left)
        return left

    # ---- atoms -------------------------------------------------------
    def prefix(self):
        tok = self.cur()
        if tok.t == T.STR:
            self.adv(); return ast.Str(tok.v)  # type: ignore[arg-type]
        if tok.t == T.NUM:
            self.adv(); return ast.Num(tok.v)  # type: ignore[arg-type]
        if tok.t == T.TRUE:
            self.adv(); return ast.Bool(True)
        if tok.t == T.FALSE:
            self.adv(); return ast.Bool(False)
        if tok.t == T.NULL:
            self.adv(); return ast.Null()
        if tok.t == T.LBRACK:
            return self.parse_array()
        if tok.t == T.LBRACE:
            return self.parse_object()
        if tok.t == T.STATEVAR:
            name = str(tok.v); self.adv()
            if self.cur().t == T.EQUALS:
                self.adv()
                return ast.Assign(name, self.parse(PREC_TERNARY - 1))
            return ast.StateRef(name)
        if tok.t in (T.NOT, T.MINUS):
            self.adv()
            return ast.UnaryOp(tok.t.value, self.parse(PREC_UNARY))
        if tok.t == T.LPAREN:
            self.adv()
            inner = self.parse(0)
            self.eat(T.RPAREN)
            return inner
        if tok.t in (T.TYPE, T.IDENT, T.BUILTIN):
            name = ("@" + str(tok.v)) if tok.t == T.BUILTIN else str(tok.v)
            self.adv()
            if self.cur().t == T.LPAREN:
                return self.parse_call(name)
            return ast.Ref(name)
        # Unknown token: consume so we cannot loop forever.
        self.adv()
        return ast.Null()

    def parse_array(self) -> ast.Arr:
        self.eat(T.LBRACK)
        els = []
        while self.cur().t not in (T.RBRACK, T.EOF):
            els.append(self.parse(0))
            if not self.eat(T.COMMA):
                break
        self.eat(T.RBRACK)
        return ast.Arr(els)

    def parse_object(self) -> ast.Obj:
        self.eat(T.LBRACE)
        entries: list[tuple[str, Any]] = []
        while self.cur().t not in (T.RBRACE, T.EOF):
            key_tok = self.adv()
            key = str(key_tok.v) if key_tok.v is not None else ""
            if not self.eat(T.COLON):
                break
            entries.append((key, self.parse(0)))
            if not self.eat(T.COMMA):
                break
        self.eat(T.RBRACE)
        return ast.Obj(entries)

    def parse_call(self, name: str) -> ast.Comp:
        self.eat(T.LPAREN)
        comp = ast.Comp(name)
        while self.cur().t not in (T.RPAREN, T.EOF):
            tok = self.cur()
            if tok.t in (T.IDENT, T.TYPE) and self.tokens[self.pos + 1:self.pos + 2] and \
                    self.tokens[self.pos + 1].t == T.COLON:
                key = str(self.adv().v)
                self.adv()  # colon
                comp.named[key] = self.parse(0)
            else:
                comp.args.append(self.parse(0))
            if not self.eat(T.COMMA):
                break
        self.eat(T.RPAREN)
        return comp

    # ---- infix -------------------------------------------------------
    def infix(self, left):
        tok = self.adv()
        if tok.t == T.QUESTION:
            then = self.parse(PREC_TERNARY)
            self.eat(T.COLON)
            els = self.parse(PREC_TERNARY - 1)
            return ast.Ternary(left, then, els)
        if tok.t == T.DOT:
            field_tok = self.adv()
            return ast.Member(left, str(field_tok.v))
        if tok.t == T.LBRACK:
            index = self.parse(0)
            self.eat(T.RBRACK)
            return ast.Index(left, index)
        right = self.parse(_INFIX[tok.t])
        return ast.BinOp(tok.t.value, left, right)


def parse_expression(tokens: list[Token]):
    return _ExprParser(tokens).parse(0)


@dataclass
class Document:
    statements: dict[str, Any] = field(default_factory=dict)
    order: list[str] = field(default_factory=list)
    root: str | None = None
    incomplete: bool = False
    errors: list[str] = field(default_factory=list)

    @property
    def unresolved(self) -> list[str]:
        defined = set(self.statements)
        missing: list[str] = []
        for node in self.statements.values():
            for sub in ast.walk(node):
                if isinstance(sub, ast.Ref) and sub.n not in defined and sub.n not in missing:
                    missing.append(sub.n)
        return missing

    @property
    def orphaned(self) -> list[str]:
        if not self.root or self.root not in self.statements:
            return []
        seen: set[str] = set()
        stack = [self.root]
        while stack:
            cur = stack.pop()
            if cur in seen or cur not in self.statements:
                continue
            seen.add(cur)
            for sub in ast.walk(self.statements[cur]):
                if isinstance(sub, ast.Ref):
                    stack.append(sub.n)
        return [sid for sid in self.statements if sid not in seen]

    @property
    def statement_count(self) -> int:
        return len(self.statements)


def parse(src: str, root_name: str = "root") -> Document:
    text, incomplete = auto_close(src)
    tokens = tokenize(text)
    doc = Document(incomplete=incomplete)
    for raw in split_statements(tokens):
        try:
            doc.statements[raw.id] = parse_expression(raw.tokens)
            doc.order.append(raw.id)
        except Exception as exc:  # never let one bad line kill the document
            doc.errors.append(f"{raw.id}: {exc}")
    if root_name in doc.statements:
        doc.root = root_name
    elif doc.order:
        doc.root = doc.order[0]
    return doc


class StreamingParser:
    """Feed cumulative text; get a Document that never has half a token."""

    def __init__(self, root_name: str = "root"):
        self.root_name = root_name
        self.text = ""
        self.last: Document | None = None

    def set(self, text: str, done: bool = False) -> Document:
        self.text = text
        doc = parse(text, self.root_name)
        doc.incomplete = doc.incomplete and not done
        self.last = doc
        return doc
