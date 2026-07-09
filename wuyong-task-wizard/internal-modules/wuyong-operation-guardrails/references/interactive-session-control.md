# Interactive Session Control Guardrails

This reference absorbs useful tmux and interactive-session patterns without copying any third-party skill source.

Use it before controlling tmux panes, external Codex/Claude sessions, REPLs, TUIs, installers, approval prompts, or long-running worker windows.

## Risk Classes

- `read-only`: list sessions, list windows, list panes, capture pane output, inspect process status.
- `state-changing`: send text, Enter, Escape, Ctrl+C, Ctrl+D, Ctrl+Z, paste commands, select menu options, focus panes.
- `hard-blocked-interrupt`: agent-injected Ctrl+C / Ctrl+D / Ctrl+Z, `SIGINT`, `CTRL_BREAK_EVENT`, `tmux send-keys` control keys, `kill`, `taskkill`, `Stop-Process`, and `GenerateConsoleCtrlEvent` against unknown or external sessions. Use a user-performed stop or a bounded project-owned shutdown command instead.
- `destructive`: approve deletion, reset, clean, install with broad privileges, kill sessions, terminate workers, submit forms with side effects, commit, push.
- `sensitive-content`: capture scrollback, logs, screenshots, tokens, cookies, API keys, customer data, or other restricted material.

## Decision Rules

- Allow read-only capture only when the target session and purpose are clear.
- Use `needs_user_decision` before any `tmux send-keys` that presses Enter, sends control keys, approves a prompt, or submits an option.
- Use `needs_user_decision` before killing, renaming, or detaching sessions if work may be running.
- Block actions that target unknown panes, ambiguous sessions, no-touch paths, sensitive material data sinks, or unapproved destructive operations.
- Treat scrollback and pane captures as raw evidence when they contain logs, secrets, tokens, cookies, account data, or sensitive material.

## Safe Capture Pattern

1. List sessions or panes.
2. Confirm the intended target, such as `session:window.pane`.
3. Capture a small tail first.
4. Route large scrollback captures to `ARTIFACT_ROOT`, not Markdown-only context.
5. Summarize only relevant status, blocker, command, and evidence path in Markdown.

## Send-Keys Pattern

Before sending keys, record:

- target session/window/pane
- exact keys or text
- whether Enter or control keys are included
- expected effect
- rollback or stop condition
- evidence destination

If any field is unknown, output `needs_user_decision` or `block`.
