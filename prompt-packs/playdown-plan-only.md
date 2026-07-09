# Playdown Plan Only

## Purpose

启动 playdown 但只做 plan-only，生成任务图和第一条 Worker prompt，不执行 Worker。

## Use When

- 大任务需要先拆解为 serial task graph。
- 还没有授权修改业务代码或运行长任务。
- 需要先审查 TASK_PLAN 和 evidence 分流。

## Variables

- PROJECT
- IMPLEMENTATION_ROOT
- CONTEXT_ROOT
- ARTIFACT_ROOT
- KNOWLEDGE_ROOT
- BIG_TASK

## Prompt

使用 `$wuyong-habit-lite`、`wizard ???? `wuyong-task-playdown``、`wizard ???? `wuyong-evidence-guardian``。

项目：`{{PROJECT}}`

路径：

- `IMPLEMENTATION_ROOT={{IMPLEMENTATION_ROOT}}`
- `CONTEXT_ROOT={{CONTEXT_ROOT}}`
- `ARTIFACT_ROOT={{ARTIFACT_ROOT}}`
- `KNOWLEDGE_ROOT={{KNOWLEDGE_ROOT}}`

大任务：

```text
{{BIG_TASK}}
```

硬规则：

- `execution_allowed=false`
- 只生成 task graph、task_index、TASK_PLAN、first worker prompt。
- 不修改业务代码。
- 不运行长任务。
- 不 push。
- 不写 raw evidence 到 Markdown-only context。
- 不执行 force push 或任何强推操作。

输出产物：

- `TASK_PLAN.md`
- `task_index.csv`
- `serial_state.json`，必须保持 `execution_allowed=false`
- `prompts/<worker>-current-task.md`
- evidence manifest 或 artifact links 的计划，不包含 raw evidence

验证方式：

- 检查 plan-only 状态。
- 检查每个 task 有 acceptance、evidence、rollback。
- 检查 Worker prompt 默认使用 `$wuyong-habit-lite`；任务量大、多阶段、高风险或需要广泛验证时才升级 `$wuyong-habit-full`。当前阶段只做 plan-only。
- 明确 pass、partial、blocked、unverified；不要把 partial 写成 pass。
