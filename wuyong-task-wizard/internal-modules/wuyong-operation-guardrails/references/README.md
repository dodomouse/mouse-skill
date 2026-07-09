# wuyong-operation-guardrails References

Guardrail decisions:

- `allow`: action stays inside allowed_paths and has no destructive or data-routing risk.
- `block`: action violates no_touch_paths, safety notes, raw evidence rules, or dangerous operation rules.
- `needs_user_decision`: action may be valid but is destructive, broad, or unclear and requires explicit confirmation.

Blocked examples:

- 禁止 `git reset --hard` without explicit user authorization and an allowed repository.
- 禁止 `git clean -fdx` without explicit user authorization and an impact list.
- 禁止 force push.
- 禁止 dangerous deletion of root or user data directories.

All raw evidence belongs in `ARTIFACT_ROOT`. Markdown-only context stores only manifest, summary, command, hash, path, and conclusion.

Additional references:

- `interactive-session-control.md`: tmux, external Codex/Claude sessions, REPL, TUI, approval prompts, control keys, and long-running worker session guardrails.
- `careful-freeze-checks.md`: careful/freeze mode checks before shell, git, browser, tmux, REPL, TUI or external agent session actions.
