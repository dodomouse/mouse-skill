# Careful / Freeze Checks

执行 shell、git、browser、tmux、REPL、TUI 或外部 agent session 操作前，必须检查当前任务是否处于 careful_mode 或 freeze_mode。

## Preflight

- mode: normal / careful / freeze
- source: user request / task contract / takeover / policy decision / no_touch
- allowed_paths:
- no_touch_paths:
- command_or_action:
- action_class: read-only / state-changing / destructive / data-exfiltration

## Decision Rules

- freeze_mode active 且 action 不是明确允许的只读观察：`block`。
- freeze_mode active 且写入范围外：`block`。
- careful_mode active 且 action 为 destructive、credential、external network/write、production config、database migration、git push/reset/clean：`needs_user_decision`。
- force push：始终 `block`。
- raw evidence 写入 Markdown-only context：始终 `block`。
- tmux / TUI 控制键、中断信号、审批确认：默认 `block` 或 `needs_user_decision`，不得自动执行。

## Evidence

Guardrail decision 必须记录 mode、action_class、decision、reason、scope、required confirmation 和 evidence link。
