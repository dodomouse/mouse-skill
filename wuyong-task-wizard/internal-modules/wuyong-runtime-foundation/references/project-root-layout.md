# Project Root Layout

Root layout:

```text
CONTEXT_ROOT = <IMPLEMENTATION_ROOT>/codex_context
ARTIFACT_ROOT = <IMPLEMENTATION_ROOT>/codex_artifact
RUNTIME_FOUNDATION_CODE_ROOT = <CONTEXT_ROOT>/wuyong-runtime-foundation
RUNTIME_FOUNDATION_ARTIFACT_ROOT = <ARTIFACT_ROOT>/aiskill-runtime
```

`codex_context/wuyong-runtime-foundation` is deterministic code and context-safe material only. `codex_artifact/aiskill-runtime` stores runtime.sqlite, runs, worktrees, cache, agent-results, spawn-logs, primitive-plans and validation artifacts.

Supervised mode authority precedence:

```text
yongcodex > project runtime foundation > legacy aiskill task-context compatibility
```

If `YONGCODEX_SUPERVISED=1` and authority is unclear, output `needs_user_decision` / `blocked` instead of guessing task/session ownership, artifact roots or spawn authority.
