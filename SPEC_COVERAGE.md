# OpenUI Lang coverage

Measured against `@openuidev/lang-core` 1.3.1 (lexer, statements, Pratt
expression parser, evaluator). Each row says where the reference defines the
behaviour and how openui-tui implements it.

| Feature | Reference | Here | Notes |
| --- | --- | --- | --- |
| Token set | `parser/lexer.ts` | `lexer.py` | Same tokens, same `-` disambiguation |
| Double-quoted strings | JSON escapes | `json.loads` with streaming repair | Unclosed strings still tokenize |
| Single-quoted strings | small escape set | same set | `\n`, `\t`, `\'`, `\\` |
| Numbers | int, decimal, exponent | same | Integers stay ints so ids do not print `1.0` |
| `$state` | `StateVar` | `STATEVAR` token + store | Read, assign, reactive |
| Statement split | depth-0 newlines, ternary continuation | `split_statements` | Same lookahead rule |
| Auto-close | `autoClose` | `auto_close` | Strings and brackets |
| Precedence | 1..9 Pratt table | identical table | Ternary wraps across lines |
| Objects | `{key: value}` | same | |
| Index / member | `a.b`, `a[0]` | same | Member on a node returns a prop |
| Builtins | Count, First, Last, Sum, Avg, Min, Max, Sort, Filter, Round, Abs, Floor, Ceil | all implemented | `Each` is not: it is a render-time loop in the reference, and this renderer expands children directly |
| Actions | `Action([...])`, steps Run/ToAssistant/OpenUrl/Set/Reset | `Set` and `Run` execute; `OpenUrl` is passed to the host | |
| Reserved calls | `Query`, `Mutation` | parsed | No host runtime to call |
| Validation | unknown component, bad prop | unknown component becomes an error node and is reported, not drawn | |
| Meta | incomplete, unresolved, orphaned, statementCount, errors | all four exposed on `Document` | |
| Edit mode | `merge` patches | `merge.py`: override by id, append new ids, GC unreachable from root, keep `$state` | |
| Prompt generation | `generateSystemPrompt` | `Library.system_prompt` | Smaller, same purpose |

## Deliberate differences

* **Layout.** The reference leaves layout to the host framework. Here layout is
  part of the renderer: measure then draw, with wrapping, column allocation and
  box drawing.
* **Interaction.** Focus is a flat list of controls in document order, which is
  what a keyboard needs. The reference leaves focus to the platform.
* **No DOM safety model.** There is no HTML to sanitise; a component name that
  is not in the library is dropped and reported.
