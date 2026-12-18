"""Evaluation: OpenUI Lang expressions and a document become a render tree.

The renderer never sees raw AST nodes. It sees :class:`Node` objects with
props already evaluated against `$state`, references resolved (forward
references included) and children in document order. Everything the
reference runtime does at render time - state reads, ternaries, builtins,
actions - happens here.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Callable

from . import ast
from .library import Component, Library
from .parser import Document


class EvalError(Exception):
    pass


@dataclass
class Action:
    steps: list[dict] = field(default_factory=list)


@dataclass
class Node:
    id: str
    comp: Component | None
    props: dict[str, Any] = field(default_factory=dict)
    children: list["Node"] = field(default_factory=list)
    name: str = ""


def _truthy(v: Any) -> bool:
    if v is None or v is False:
        return False
    if isinstance(v, (int, float)) and not isinstance(v, bool) and v == 0:
        return False
    if isinstance(v, (str, list, dict)) and len(v) == 0:
        return False
    return True


def _num(v: Any) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def _contains(hay: Any, needle: Any) -> bool:
    if isinstance(hay, str):
        return str(needle).lower() in hay.lower()
    if isinstance(hay, list):
        return needle in hay
    if isinstance(hay, dict):
        return needle in hay
    return False


BUILTINS: dict[str, Callable[..., Any]] = {
    "Count": lambda xs: len(xs or []),
    "First": lambda xs: (xs or [None])[0] if xs else None,
    "Last": lambda xs: (xs or [None])[-1] if xs else None,
    "Sum": lambda xs: sum(_num(x) for x in (xs or [])),
    "Avg": lambda xs: (sum(_num(x) for x in (xs or [])) / len(xs)) if xs else 0,
    "Min": lambda xs: min((_num(x) for x in xs), default=0),
    "Max": lambda xs: max((_num(x) for x in xs), default=0),
    "Round": lambda v, digits=0: round(_num(v), int(_num(digits))),
    "Abs": lambda v: abs(_num(v)),
    "Floor": lambda v: math.floor(_num(v)),
    "Ceil": lambda v: math.ceil(_num(v)),
}


def _sort(xs: Any, key: Any = None, desc: Any = False) -> list:
    items = list(xs or [])

    def k(item):
        if key is None:
            return item
        if isinstance(item, dict):
            return item.get(str(key))
        return item

    try:
        return sorted(items, key=k, reverse=_truthy(desc))
    except TypeError:
        return items


def _filter(xs: Any, field_name: Any, op: Any, value: Any = None) -> list:
    out = []
    for item in (xs or []):
        cur = item.get(str(field_name)) if isinstance(item, dict) else item
        o = str(op)
        if o == "==":
            ok = cur == value
        elif o == "!=":
            ok = cur != value
        elif o == ">":
            ok = _num(cur) > _num(value)
        elif o == "<":
            ok = _num(cur) < _num(value)
        elif o == ">=":
            ok = _num(cur) >= _num(value)
        elif o == "<=":
            ok = _num(cur) <= _num(value)
        elif o == "contains":
            ok = _contains(cur, value)
        else:
            ok = False
        if ok:
            out.append(item)
    return out


BUILTINS["Sort"] = _sort
BUILTINS["Filter"] = _filter


class Evaluator:
    """Evaluates one document against one library and one state store."""

    def __init__(self, library: Library, state: dict | None = None,
                 max_depth: int = 64):
        self.library = library
        self.state: dict[str, Any] = dict(state or {})
        self.doc: Document | None = None
        self.max_depth = max_depth
        self.errors: list[str] = []
        self._visiting: set[str] = set()

    # ---- state --------------------------------------------------------
    def get_state(self, name: str) -> Any:
        key = name[1:] if name.startswith("$") else name
        return self.state.get(key)

    def set_state(self, name: str, value: Any) -> None:
        key = name[1:] if name.startswith("$") else name
        self.state[key] = value

    # ---- document -----------------------------------------------------
    def build(self, doc: Document) -> Node | None:
        self.doc = doc
        self.errors = list(doc.errors)
        # `$name = ...` statements are state writes, applied in document order
        # before the tree is built, so every component reads the final value.
        for sid in doc.order:
            if sid.startswith("$"):
                self.set_state(sid, self.value(doc.statements[sid]))
        if not doc.root or doc.root not in doc.statements:
            return None
        for missing in doc.unresolved:
            self.errors.append(f"unresolved reference: {missing}")
        return self._node_for(doc.root)

    def _node_for(self, stmt_id: str, depth: int = 0) -> Node | None:
        if depth > self.max_depth:
            self.errors.append(f"reference depth exceeded at {stmt_id}")
            return None
        if stmt_id in self._visiting:
            self.errors.append(f"cycle through {stmt_id}")
            return None
        node = self.doc.statements.get(stmt_id) if self.doc else None
        if node is None:
            return None
        if not isinstance(node, ast.Comp):
            # A statement that is not a component call is data, not UI.
            return None
        comp = self.library.component(node.name)
        if comp is None:
            self.errors.append(f"unknown component: {node.name}")
            return Node(id=stmt_id, comp=None, name=node.name)
        self._visiting.add(stmt_id)
        try:
            props: dict[str, Any] = {}
            # positional args map onto declared positional props
            for idx, arg in enumerate(node.args):
                if idx < len(comp.positional):
                    props[comp.positional[idx]] = self.value(arg, depth + 1)
            for key, arg in node.named.items():
                props[key] = self.value(arg, depth + 1)
            children: list[Node] = []
            if comp.children:
                raw = props.get(comp.children)
                if raw is None and node.args:
                    raw = self.value(node.args[0], depth + 1)
                    props[comp.children] = raw
                children = [c for c in (raw or []) if isinstance(c, Node)] \
                    if isinstance(raw, list) else []
                if not isinstance(raw, list):
                    children = []
            for p in comp.props:
                if p.name not in props and p.default is not None:
                    props[p.name] = p.default
            return Node(id=stmt_id, comp=comp, props=props,
                        children=children, name=comp.name)
        finally:
            self._visiting.discard(stmt_id)

    # ---- expressions --------------------------------------------------
    def value(self, node: Any, depth: int = 0) -> Any:
        if node is None:
            return None
        k = getattr(node, "k", None)
        if k in ("Str", "Num", "Bool"):
            return node.v
        if k == "Null":
            return None
        if k == "Arr":
            return [self.value(e, depth + 1) for e in node.els]
        if k == "Obj":
            return {key: self.value(v, depth + 1) for key, v in node.entries}
        if k == "StateRef":
            return self.get_state(node.n)
        if k == "Assign":
            val = self.value(node.value, depth + 1)
            self.set_state(node.target, val)
            return val
        if k == "Ref":
            name = node.n
            target = self.doc.statements.get(name) if self.doc else None
            if target is None:
                return None
            if isinstance(target, ast.Comp) and not target.name.startswith("@"):
                return self._node_for(name, depth + 1)
            return self.value(target, depth + 1)
        if k == "Comp" and node.name.startswith("@"):
            args = [self.value(a, depth + 1) for a in node.args]
            for key, arg in node.named.items():
                args.append(self.value(arg, depth + 1))
            try:
                return call_builtin(node.name[1:], args)
            except EvalError as exc:
                self.errors.append(str(exc))
                return None
        if k == "Comp":
            # Inline component call, e.g. Card(...) used directly in a list.
            comp = self.library.component(node.name)
            if comp is None:
                self.errors.append(f"unknown component: {node.name}")
                return None
            props = {}
            for idx, arg in enumerate(node.args):
                if idx < len(comp.positional):
                    props[comp.positional[idx]] = self.value(arg, depth + 1)
            for key, arg in node.named.items():
                props[key] = self.value(arg, depth + 1)
            raw = props.get(comp.children) if comp.children else None
            kids = [c for c in (raw or []) if isinstance(c, Node)] if isinstance(raw, list) else []
            return Node(id=f"inline:{node.name}", comp=comp, props=props,
                        children=kids, name=comp.name)
        if k == "UnaryOp":
            val = self.value(node.operand, depth + 1)
            if node.op == "Not":
                return not _truthy(val)
            return -_num(val)
        if k == "BinOp":
            return self._binop(node, depth)
        if k == "Ternary":
            return self.value(node.then if _truthy(self.value(node.cond, depth + 1))
                              else node.els, depth + 1)
        if k == "Member":
            obj = self.value(node.obj, depth + 1)
            if isinstance(obj, Node):
                return obj.props.get(node.field)
            if isinstance(obj, dict):
                return obj.get(node.field)
            if isinstance(obj, list):
                return [i.get(node.field) if isinstance(i, dict) else None for i in obj]
            return None
        if k == "Index":
            obj = self.value(node.obj, depth + 1)
            idx = self.value(node.index, depth + 1)
            try:
                return obj[int(idx)]  # type: ignore[index]
            except (TypeError, ValueError, IndexError, KeyError):
                return None
        return None

    def _binop(self, node: ast.BinOp, depth: int) -> Any:
        op = node.op
        left = self.value(node.left, depth + 1)
        right = self.value(node.right, depth + 1)
        if op == "And":
            return _truthy(left) and _truthy(right)
        if op == "Or":
            return _truthy(left) or _truthy(right)
        if op == "EqEq":
            return left == right
        if op == "NotEq":
            return left != right
        if op == "Greater":
            return _num(left) > _num(right)
        if op == "Less":
            return _num(left) < _num(right)
        if op == "GreaterEq":
            return _num(left) >= _num(right)
        if op == "LessEq":
            return _num(left) <= _num(right)
        if op == "Plus":
            if isinstance(left, str) or isinstance(right, str):
                return f"{_fmt(left)}{_fmt(right)}"
            return _num(left) + _num(right)
        if op == "Minus":
            return _num(left) - _num(right)
        if op == "Star":
            return _num(left) * _num(right)
        if op == "Slash":
            return _num(left) / _num(right) if _num(right) else 0
        if op == "Percent":
            return _num(left) % _num(right) if _num(right) else 0
        return None


def _fmt(v: Any) -> str:
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return "" if v is None else str(v)


def call_builtin(name: str, args: list[Any]) -> Any:
    fn = BUILTINS.get(name)
    if fn is None:
        raise EvalError(f"unknown function @{name}")
    return fn(*args)


def parse_action(node: Any) -> Action:
    """Turn `Action([Set($x, 1), Run("tool")])` into a list of steps."""
    steps: list[dict] = []
    if isinstance(node, ast.Comp) and node.name == "Action":
        for arg in node.args:
            if isinstance(arg, ast.Comp):
                step = {"step": arg.name}
                for k, v in arg.named.items():
                    step[k] = getattr(v, "v", None)
                for idx, a in enumerate(arg.args):
                    step[f"arg{idx}"] = getattr(a, "v", None)
                steps.append(step)
    return Action(steps)
