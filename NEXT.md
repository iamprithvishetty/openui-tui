# Where this stands

Done:
- parser, evaluator, layout engine, streaming runtime, edit mode, CLI, 41 tests
- demo library (19 components) and a 69-second demo video built from a real stream
- public repo: https://github.com/iamprithvishetty/openui-tui

Remaining for the Burn The Chat entry:
1. Demo video on YouTube or Loom (unlisted is fine), link pasted into the entry.
2. Entry filed on burnthechat.com: Renderer track, repo link, video link.
3. Public post on X or LinkedIn tagging @openuidev. The words are in SUBMISSION.md.

Ideas after that, in rough order of value:
- `Each` as a render-time loop, the last builtin the reference has and this does not.
- A second demo showing recovery: an unknown component, an unresolved reference,
  and a mid-stream patch, so the failure behaviour is visible rather than claimed.
- `Query` / `Mutation` hooks behind a host callback, for data-driven apps.
