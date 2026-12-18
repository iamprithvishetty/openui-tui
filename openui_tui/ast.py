"""AST node types for OpenUI Lang.

Mirrors the node kinds in the reference implementation's ast.ts so that a
document parsed here has the same shape a React/Vue/Svelte renderer sees.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Str:
    v: str
    k: str = "Str"


@dataclass
class Num:
    v: float
    k: str = "Num"


@dataclass
class Bool:
    v: bool
    k: str = "Bool"


@dataclass
class Null:
    k: str = "Null"


@dataclass
class Arr:
    els: list[Any]
    k: str = "Arr"


@dataclass
class Obj:
    entries: list[tuple[str, Any]]
    k: str = "Obj"


@dataclass
class Ref:
    """A reference to another statement id."""
    n: str
    k: str = "Ref"


@dataclass
class StateRef:
    n: str
    k: str = "StateRef"


@dataclass
class RuntimeRef:
    n: str
    ref_type: str = "query"
    k: str = "RuntimeRef"


@dataclass
class BinOp:
    op: str
    left: Any
    right: Any
    k: str = "BinOp"


@dataclass
class UnaryOp:
    op: str
    operand: Any
    k: str = "UnaryOp"


@dataclass
class Ternary:
    cond: Any
    then: Any
    els: Any
    k: str = "Ternary"


@dataclass
class Member:
    obj: Any
    field: str
    k: str = "Member"


@dataclass
class Index:
    obj: Any
    index: Any
    k: str = "Index"


@dataclass
class Assign:
    target: str
    value: Any
    k: str = "Assign"


@dataclass
class Comp:
    """A component call: Name(positional..., named...)."""
    name: str
    args: list[Any] = field(default_factory=list)
    named: dict[str, Any] = field(default_factory=dict)
    k: str = "Comp"


def walk(node: Any):
    """Yield every node in an expression tree."""
    yield node
    if node is None:
        return
    k = getattr(node, "k", None)
    if k == "Arr":
        for el in node.els:
            yield from walk(el)
    elif k == "Obj":
        for _, v in node.entries:
            yield from walk(v)
    elif k == "BinOp":
        yield from walk(node.left)
        yield from walk(node.right)
    elif k == "UnaryOp":
        yield from walk(node.operand)
    elif k == "Ternary":
        yield from walk(node.cond)
        yield from walk(node.then)
        yield from walk(node.els)
    elif k == "Member":
        yield from walk(node.obj)
    elif k == "Index":
        yield from walk(node.obj)
        yield from walk(node.index)
    elif k == "Assign":
        yield from walk(node.value)
    elif k == "Comp":
        for a in node.args:
            yield from walk(a)
        for v in node.named.values():
            yield from walk(v)
