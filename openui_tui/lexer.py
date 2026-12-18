"""Tokenizer for OpenUI Lang.

Ported from the reference lexer: same token set, same rules for strings
(double quoted with JSON escapes, single quoted with a small escape set),
negative-number literals versus subtraction, `$state` variables, PascalCase
component types, lowercase references and `@builtin` calls.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from enum import Enum


class T(str, Enum):
    NEWLINE = "Newline"
    LPAREN = "LParen"
    RPAREN = "RParen"
    LBRACK = "LBrack"
    RBRACK = "RBrack"
    LBRACE = "LBrace"
    RBRACE = "RBrace"
    COMMA = "Comma"
    COLON = "Colon"
    EQUALS = "Equals"
    EQEQ = "EqEq"
    NOTEQ = "NotEq"
    NOT = "Not"
    GREATER = "Greater"
    GREATEREQ = "GreaterEq"
    LESS = "Less"
    LESSEQ = "LessEq"
    AND = "And"
    OR = "Or"
    DOT = "Dot"
    QUESTION = "Question"
    PLUS = "Plus"
    MINUS = "Minus"
    STAR = "Star"
    SLASH = "Slash"
    PERCENT = "Percent"
    STR = "Str"
    NUM = "Num"
    TRUE = "True"
    FALSE = "False"
    NULL = "Null"
    STATEVAR = "StateVar"
    TYPE = "Type"
    IDENT = "Ident"
    BUILTIN = "BuiltinCall"
    EOF = "EOF"


@dataclass
class Token:
    t: T
    v: object = None
    start: int = 0


_SINGLE = {
    "(": T.LPAREN, ")": T.RPAREN, "[": T.LBRACK, "]": T.RBRACK,
    "{": T.LBRACE, "}": T.RBRACE, ",": T.COMMA, ":": T.COLON,
    ".": T.DOT, "?": T.QUESTION, "+": T.PLUS, "*": T.STAR,
    "/": T.SLASH, "%": T.PERCENT,
}


def _is_alpha(c: str) -> bool:
    return ("a" <= c <= "z") or ("A" <= c <= "Z") or c == "_"


def _is_digit(c: str) -> bool:
    return "0" <= c <= "9"


def _is_word(c: str) -> bool:
    return _is_alpha(c) or _is_digit(c)


_VALUE_END = {T.NUM, T.STR, T.IDENT, T.TYPE, T.RPAREN, T.RBRACK,
              T.TRUE, T.FALSE, T.NULL, T.STATEVAR, T.BUILTIN}


def tokenize(src: str) -> list[Token]:
    tokens: list[Token] = []
    i, n = 0, len(src)
    while i < n:
        c = src[i]
        if c in " \t\r":
            i += 1
            continue
        if c == "\n":
            tokens.append(Token(T.NEWLINE, start=i))
            i += 1
            continue
        if c in _SINGLE:
            tokens.append(Token(_SINGLE[c], start=i))
            i += 1
            continue
        if c == "=":
            if i + 1 < n and src[i + 1] == "=":
                tokens.append(Token(T.EQEQ, start=i)); i += 2
            else:
                tokens.append(Token(T.EQUALS, start=i)); i += 1
            continue
        if c == "!":
            if i + 1 < n and src[i + 1] == "=":
                tokens.append(Token(T.NOTEQ, start=i)); i += 2
            else:
                tokens.append(Token(T.NOT, start=i)); i += 1
            continue
        if c == ">":
            if i + 1 < n and src[i + 1] == "=":
                tokens.append(Token(T.GREATEREQ, start=i)); i += 2
            else:
                tokens.append(Token(T.GREATER, start=i)); i += 1
            continue
        if c == "<":
            if i + 1 < n and src[i + 1] == "=":
                tokens.append(Token(T.LESSEQ, start=i)); i += 2
            else:
                tokens.append(Token(T.LESS, start=i)); i += 1
            continue
        if c == "&":
            tokens.append(Token(T.AND, start=i)); i += 2 if src[i:i + 2] == "&&" else 1
            continue
        if c == "|":
            tokens.append(Token(T.OR, start=i)); i += 2 if src[i:i + 2] == "||" else 1
            continue
        if c == "#" or (c == "/" and src[i:i + 2] == "//"):
            while i < n and src[i] != "\n":
                i += 1
            continue
        if c == '"':
            start = i
            i += 1
            closed = False
            while i < n:
                if src[i] == "\\":
                    i += 2
                elif src[i] == '"':
                    i += 1
                    closed = True
                    break
                else:
                    i += 1
            raw = src[start:i]
            try:
                tokens.append(Token(T.STR, json.loads(raw if closed else raw + '"'), start))
            except Exception:
                tokens.append(Token(T.STR, raw.strip('"'), start))
            continue
        if c == "'":
            i += 1
            out = []
            while i < n:
                if src[i] == "\\":
                    i += 1
                    if i < n:
                        esc = src[i]
                        out.append({"n": "\n", "t": "\t", "'": "'", "\\": "\\"}.get(esc, esc))
                        i += 1
                elif src[i] == "'":
                    i += 1
                    break
                else:
                    out.append(src[i]); i += 1
            tokens.append(Token(T.STR, "".join(out), start))
            continue
        if c == "-":
            prev = tokens[-1] if tokens else None
            after_value = prev is not None and prev.t in _VALUE_END
            if after_value or not (i + 1 < n and _is_digit(src[i + 1])):
                tokens.append(Token(T.MINUS, start=i)); i += 1
                continue
        if _is_digit(c) or (c == "-" and i + 1 < n and _is_digit(src[i + 1])):
            start = i
            if src[i] == "-":
                i += 1
            while i < n and _is_digit(src[i]):
                i += 1
            if i + 1 < n and src[i] == "." and _is_digit(src[i + 1]):
                i += 1
                while i < n and _is_digit(src[i]):
                    i += 1
            if i < n and src[i] in "eE":
                i += 1
                if i < n and src[i] in "+-":
                    i += 1
                while i < n and _is_digit(src[i]):
                    i += 1
            lit = src[start:i]
            try:
                num = float(lit)
            except ValueError:
                num = 0.0
            tokens.append(Token(T.NUM, int(num) if num.is_integer() else num, start))
            continue
        if c == "$" and i + 1 < n and _is_alpha(src[i + 1]):
            start = i
            i += 1
            while i < n and _is_word(src[i]):
                i += 1
            tokens.append(Token(T.STATEVAR, src[start:i], start))
            continue
        if _is_alpha(c):
            start = i
            while i < n and _is_word(src[i]):
                i += 1
            word = src[start:i]
            if word == "true":
                tokens.append(Token(T.TRUE, start=start))
            elif word == "false":
                tokens.append(Token(T.FALSE, start=start))
            elif word == "null":
                tokens.append(Token(T.NULL, start=start))
            elif "A" <= c <= "Z":
                tokens.append(Token(T.TYPE, word, start))
            else:
                tokens.append(Token(T.IDENT, word, start))
            continue
        if c == "@" and i + 1 < n and _is_alpha(src[i + 1]):
            i += 1
            start = i
            while i < n and _is_word(src[i]):
                i += 1
            tokens.append(Token(T.BUILTIN, src[start:i], start))
            continue
        i += 1
    tokens.append(Token(T.EOF, start=n))
    return tokens
