# Careful / Freeze Modes

`careful_mode` 和 `freeze_mode` 是 aiskill-native policy states。它们吸收 `/careful`、`/freeze` 的思想，但不依赖外部 hook、slash command 或全局安装。

## careful_mode

适用场景：

- destructive shell
- `git reset` / `git clean` / `git push` / force push
- database migration
- production config
- credential / session access
- external network or write actions
- auth、permission、token、crypto、parser、regex、webhook、OAuth、JWT、RBAC、admin 相关变更

规则：

- 高风险动作默认 `needs_user_decision`。
- force push 与 PR creation 缺少各自当前用户明确授权时 `block`；授权绑定见 `git-policy.md`。
- 需要列出 command/action、scope、allowed paths、no-touch、risk、rollback 和 evidence。
- 不得把用户的概括性授权扩大成 destructive / external / credential 授权。

## freeze_mode

适用场景：

- 用户要求只读。
- takeover readonly。
- only add logs。
- only inspect。
- 不允许触碰 no_touch_paths。
- 只允许某目录或某文件范围。

规则：

- 范围外写入必须 `block`。
- 范围内写入也必须与 freeze exception 精确匹配，例如 only add logs 只允许指定日志位置。
- shell/git/browser/tmux 动作必须先分类为 read-only、state-changing、destructive 或 data-exfiltration。
- 读取到 raw evidence 时仍需走 Evidence Guardian，不进入 Markdown-only context。

## Policy Decision Fields

- mode: normal / careful / freeze
- trigger:
- action:
- scope:
- allowed_paths:
- no_touch_paths:
- decision: allow / block / needs_user_decision
- reason:
- user_action_required:
- evidence_required:
