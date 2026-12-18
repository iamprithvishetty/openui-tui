# openui-tui

An OpenUI Lang renderer for the terminal.

OpenUI answers arrive as interfaces, not walls of text. Every renderer so far
draws them in a browser, a phone, or a chat platform. This one draws them in a
terminal: a real parser, a real evaluator, and a layout engine that turns
OpenUI Lang into cells, borders and colour, streaming as the answer arrives.

```
root = Screen([head, kpis, table])
head = Header("Patch plan", subtitle: "1,204 deployments")
kpis = Grid(columns: 2, children: [a, b])
```

```
┌──────────────────────────────────────────────────────────────┐
│ Patch plan                                                   │
│ 1,204 deployments                                            │
│                                                              │
│ OPEN EXPOSURES            CRITICAL                           │
│ 37 -12 today              4 +2                               │
└──────────────────────────────────────────────────────────────┘
```

## Why a terminal

Ops work happens in terminals: SSH sessions, CI logs, incident shells,
air-gapped machines, tmux on a jump host. Those are exactly the places where a
browser renderer cannot go, and exactly the places where a wall of text is
most expensive to read. A terminal renderer puts generated UI where the
operator already is, with no browser, no JS runtime and no network.

It is also the strictest possible test of the language: no DOM, no CSS, no
component library to hide behind. If the language is well designed, it should
describe an interface that fits in 80 columns.

## Install

```bash
pip install openui-tui            # from a wheel, once published
# or, from source
git clone <repo> && cd openui-tui && pip install -e .
```

Python 3.10+. No runtime dependencies outside the standard library.

## Use

```bash
openui-tui demo patch-plan.oui            # stream a bundled demo
openui-tui demo patch-plan.oui --interactive   # keys: tab/arrows, enter, q
openui-tui render answer.oui --plain      # render once, no colour
echo 'root = Header("hello")' | openui-tui render
openui-tui prompt --library demos/pulse.json   # system prompt for a model
```

From Python:

```python
from openui_tui import load_library, StreamRenderer

lib = load_library("demos/pulse.json")
stream = StreamRenderer(lib, width=100)
for chunk in model_stream():
    frame = stream.feed(chunk)      # a Canvas you can print or diff
    print(frame.canvas.to_ansi())
```

## What is implemented

| Area | Status |
| --- | --- |
| Statements `id = expr`, `$state = expr` | yes |
| Strings (JSON escapes, single quotes), numbers, booleans, null | yes |
| Arrays, objects, nested calls | yes |
| Forward references, orphans, cycles | yes, with errors surfaced |
| Member access, index, ternary, arithmetic, comparison, `&&`/`\|\|` | yes |
| Builtins: Count, First, Last, Sum, Avg, Min, Max, Sort, Filter, Round, Abs, Floor, Ceil | yes |
| `$state` reads and writes, reactive re-render | yes |
| Actions: `Action([Set(...), Run(...), OpenUrl(...)])` | yes (Set, Run; OpenUrl opens via the host) |
| Streaming: partial strings and brackets auto-close, incomplete flag | yes |
| Library-driven components, unknown components reported not crashed | yes |
| Prompt generation from a library | yes |
| Query / Mutation reserved calls | parsed, not executed (no host runtime) |
| Edit mode (`merge`): patch by id, GC unreachable, keep `$state` | yes |

## How it works

```
text ──▶ lexer ──▶ statements ──▶ Pratt parser ──▶ AST
                                                    │
                              evaluator ($state, builtins, refs)
                                                    │
                                    render tree ──▶ layout ──▶ Canvas ──▶ ANSI
```

* **`lexer.py`** - tokens, including the reference language's quirks: `-3` is a
  literal but `a - 3` is subtraction, `$name` is a state token, `PascalCase` is
  a component type and `lowercase` is a reference.
* **`parser.py`** - `auto_close` repairs a half-streamed string or bracket,
  `split_statements` cuts at depth-0 newlines while letting ternaries wrap, and
  a Pratt parser handles precedence from ternary (1) to member access (9).
* **`evaluator.py`** - resolves references into a tree of `Node`s, evaluates
  props against `$state`, runs builtins and actions.
* **`render.py`** - two passes (measure, then draw) over 18 primitives. A
  component library maps names onto primitives, so a new library needs no
  renderer code.
* **`stream.py`** - feed chunks, get a frame. A chunk boundary can land
  anywhere; the parser closes what it has and the renderer draws what is valid.

## Other surfaces

The same parser and layout engine drive a physical box: a Raspberry Pi CM5 with
a round 3.4-inch DSI panel, a microphone and a speaker, where the answer is
spoken and the screen is drawn as it arrives. See
[openui-panel](https://github.com/iamprithvishetty/openui-panel) for the
framebuffer backend and the voice loop.

## Libraries

A library is JSON: components, typed props, and which primitive draws them.

```json
{
  "name": "pulse",
  "components": {
    "Table": {
      "primitive": "table",
      "props": {
        "columns": {"type": "array", "items": "string", "required": true},
        "rows": {"type": "array", "items": "array", "required": true}
      }
    }
  }
}
```

`openui-tui prompt` turns that into the instructions a model needs, so the same
renderer serves any product's component vocabulary.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

## Licence

MIT.
