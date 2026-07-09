# Existing Context Readonly Audit

## Purpose

只读审计已有 context，避免重复建设目录、重复沉淀知识或破坏历史文档。

## Use When

- 已存在一个 context 根目录，需要先盘点再接入。
- 不确定历史任务、README、索引和附件计划是否已经存在。
- 需要输出 inventory、do-not-duplicate 和 attachment plan。

## Variables

- CONTEXT_ROOT
- PROJECT_NAMESPACE
- AUDIT_GOAL

## Prompt

使用 `$wuyong-habit-lite`、`$wuyong-code-map`、`wizard ???? `wuyong-knowledge-router``、`wizard ???? `wuyong-evidence-guardian``。

路径：

- `CONTEXT_ROOT={{CONTEXT_ROOT}}`
- `PROJECT_NAMESPACE={{PROJECT_NAMESPACE}}`

审计目标：

```text
{{AUDIT_GOAL}}
```

允许做：

- 只读扫描 `CONTEXT_ROOT` 下与 `PROJECT_NAMESPACE` 相关的 README、索引、任务目录和 manifest。
- 输出 inventory。
- 输出 do-not-duplicate 清单。
- 输出 attachment plan。

禁止做：

- 不创建重复目录。
- 不移动历史文档。
- 不写 raw evidence。
- 不修改业务代码。
- 默认不 commit。
- 默认不 push。
- 不执行 force push 或任何强推操作。

输出产物：

- `inventory.md`
- `do-not-duplicate.md`
- `attachment-plan.md`
- `unverified-items.md`

验证方式：

- 确认所有结论都有 context 路径来源。
- 确认没有把 partial、blocked、unverified 写成 pass。
- 确认 Markdown context 中没有 raw evidence。
