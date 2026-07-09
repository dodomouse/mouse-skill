# Evidence Review

## Purpose

审查证据是否足够支撑 claim 或 task 结论。

## Use When

- 准备把 task 标成 pass 前。
- 需要确认 manifest、artifact links、hash、命令和结论是否完整。
- 怀疑有人用 smoke 结果冒充完整验收。

## Variables

- CONTEXT_ROOT
- ARTIFACT_ROOT
- CLAIM_OR_TASK

## Prompt

使用 `$wuyong-habit-lite`、`wizard ???? `wuyong-evidence-guardian``。

路径：

- `CONTEXT_ROOT={{CONTEXT_ROOT}}`
- `ARTIFACT_ROOT={{ARTIFACT_ROOT}}`

审查对象：

```text
{{CLAIM_OR_TASK}}
```

检查：

- pass、partial、blocked、unverified 是否分开。
- 是否有命令。
- 是否有 artifact links。
- 是否有 hash 或可追踪路径。
- 是否误把 raw evidence 写进 Markdown context。
- 是否用 API smoke 冒充 UI 或 E2E 验收。

禁止做：

- 不修改业务代码。
- 不移动 raw evidence。
- 不写 raw evidence 到 Markdown-only context。
- 不自动 commit。
- 不自动 push。
- 不执行 force push 或任何强推操作。

输出产物：

- `evidence-review.md`
- `missing-evidence.md`
- `pass-partial-blocked-unverified-table.md`

验证方式：

- 每条 claim 至少绑定一个命令或 artifact link。
- 无证据的结论必须标记 partial、blocked 或 unverified。
- 不要把 partial 写成 pass。
