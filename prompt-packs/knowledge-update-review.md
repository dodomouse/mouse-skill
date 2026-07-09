# Knowledge Update Review

## Purpose

审查 knowledge update proposal 是否可以写入长期知识库。

## Use When

- 准备把任务结论沉淀到 `KNOWLEDGE_ROOT` 前。
- 需要确认 verified、assumptions、not-knowledge 是否分开。
- 需要检查安全边界、secret 和证据支撑。

## Variables

- KNOWLEDGE_ROOT
- CONTEXT_ROOT
- PROPOSAL_FILE

## Prompt

使用 `$wuyong-habit-lite`、`wizard ???? `wuyong-knowledge-router``、`wizard ???? `wuyong-evidence-guardian``。

路径：

- `KNOWLEDGE_ROOT={{KNOWLEDGE_ROOT}}`
- `CONTEXT_ROOT={{CONTEXT_ROOT}}`
- `PROPOSAL_FILE={{PROPOSAL_FILE}}`

检查：

- verified、assumptions、not-knowledge 是否分开。
- 是否包含 secret、token、账号密码、cookie 或私钥。
- 是否包含敏感资料误写未授权路径。
- 是否有证据支撑。
- 是否允许写入 `KNOWLEDGE_ROOT`。

禁止做：

- 未获授权不直接写长期知识库。
- 不把 raw evidence 写进 Markdown-only context。
- 不自动 commit。
- 不自动 push。
- 不执行 force push 或任何强推操作。

输出产物：

- `knowledge-update-review.md`
- `approved-or-blocked-routing.md`
- `missing-evidence.md`

验证方式：

- 读取 `KNOWLEDGE_ROOT` 和 `CONTEXT_ROOT` 的治理文件。
- 每条可写入知识都必须有 evidence manifest 或可追踪路径。
- 不要把 assumptions 写成 verified。
- 不要把 partial 写成 pass。
