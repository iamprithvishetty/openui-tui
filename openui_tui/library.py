"""Component libraries.

A renderer is only useful if the model knows what it may draw. A library
here is the same idea as a component library in the React runtime: named
components with typed props, plus the primitive this renderer draws each one
with. ``Library.system_prompt()`` turns the library into the instructions a
model needs, so any model can be pointed at the terminal.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# Primitives the terminal renderer knows how to draw.
PRIMITIVES = {
    "stack", "grid", "card", "heading", "text", "badge", "stat", "table",
    "barchart", "sparkline", "progress", "divider", "button", "input",
    "tabs", "callout", "kv", "list",
}


@dataclass
class Prop:
    name: str
    type: str = "string"
    required: bool = False
    default: Any = None
    doc: str = ""
    items: str | None = None
    enum: list[str] | None = None

    def signature(self) -> str:
        suffix = "" if self.required else "?"
        return f"{self.name}{suffix}: {self.type}"


@dataclass
class Component:
    name: str
    primitive: str
    props: list[Prop] = field(default_factory=list)
    children: str | None = None
    doc: str = ""
    positional: list[str] = field(default_factory=list)

    def prop(self, name: str) -> Prop | None:
        for p in self.props:
            if p.name == name:
                return p
        return None

    def signature(self) -> str:
        args = [self.positional[0]] if self.positional else []
        named = [p.signature() for p in self.props
                 if p.name not in self.positional and p.name != self.children]
        if self.children and self.children not in self.positional:
            named.append(f"{self.children}: [node]")
        return f"{self.name}({', '.join(args + named)})"


@dataclass
class Library:
    name: str
    version: str = "1.0"
    components: dict[str, Component] = field(default_factory=dict)
    notes: str = ""

    # ---- construction -------------------------------------------------
    @classmethod
    def from_dict(cls, data: dict) -> "Library":
        comps: dict[str, Component] = {}
        for name, spec in (data.get("components") or {}).items():
            primitive = spec.get("primitive", "text")
            if primitive not in PRIMITIVES:
                raise ValueError(f"{name}: unknown primitive {primitive!r}")
            props = []
            for pname, pspec in (spec.get("props") or {}).items():
                if isinstance(pspec, str):
                    pspec = {"type": pspec}
                props.append(Prop(
                    name=pname,
                    type=pspec.get("type", "string"),
                    required=bool(pspec.get("required", False)),
                    default=pspec.get("default"),
                    doc=pspec.get("doc", ""),
                    items=pspec.get("items"),
                    enum=pspec.get("enum"),
                ))
            comps[name] = Component(
                name=name,
                primitive=primitive,
                props=props,
                children=spec.get("children"),
                doc=spec.get("doc", ""),
                positional=spec.get("positional", []),
            )
        return cls(name=data.get("name", "library"),
                   version=data.get("version", "1.0"),
                   components=comps, notes=data.get("notes", ""))

    def to_dict(self) -> dict:
        out: dict[str, Any] = {"name": self.name, "version": self.version,
                               "components": {}}
        if self.notes:
            out["notes"] = self.notes
        for name, c in self.components.items():
            out["components"][name] = {
                "primitive": c.primitive,
                "doc": c.doc,
                "children": c.children,
                "positional": c.positional,
                "props": {p.name: {"type": p.type, "required": p.required,
                                   "default": p.default, "doc": p.doc,
                                   **({"items": p.items} if p.items else {}),
                                   **({"enum": p.enum} if p.enum else {})}
                          for p in c.props},
            }
        return out

    # ---- lookups ------------------------------------------------------
    def component(self, name: str) -> Component | None:
        return self.components.get(name)

    def to_json_schema(self) -> dict:
        """A JSON Schema for the library, the same shape a runtime passes to
        its parser so unknown components and bad props can be rejected."""
        return {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "title": f"{self.name} library",
            "type": "object",
            "components": {
                name: {
                    "type": "object",
                    "properties": {p.name: {"type": p.type} for p in c.props},
                    "required": [p.name for p in c.props if p.required],
                    "additionalProperties": False,
                }
                for name, c in self.components.items()
            },
        }

    # ---- prompt -------------------------------------------------------
    def system_prompt(self, preamble: str = "", max_lines: int = 0) -> str:
        lines: list[str] = []
        if preamble:
            lines.append(preamble.strip())
            lines.append("")
        lines.append("You answer in OpenUI Lang. One statement per line, "
                     "`id = Component(...)`. The last line is `root`.")
        lines.append("")
        lines.append("Components:")
        for c in self.components.values():
            doc = f"  # {c.doc}" if c.doc else ""
            lines.append(f"- {c.signature()}{doc}")
        lines.append("")
        lines.append("Rules:")
        lines.append("- Reference another statement by its id; forward references are allowed.")
        lines.append("- Props are positional first, then named: Card(title, tone: \"warn\").")
        lines.append("- `$state` holds values that change; actions use Set($state.name, value).")
        lines.append("- Never invent a component that is not listed above.")
        if max_lines:
            lines.append(f"- Keep the answer under {max_lines} lines.")
        return "\n".join(lines)


def load_library(path: str | Path) -> Library:
    return Library.from_dict(json.loads(Path(path).read_text()))
