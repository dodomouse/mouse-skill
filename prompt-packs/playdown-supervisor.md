# Playdown Supervisor

## Purpose

正式进入 playdown Supervisor 执行，维护串行状态、gate、blocker、recovery wave 和 final summary。

## Use When

- 已有 `PLAN_ROOT` 和 task plan。
- 已授权正式执行 playdown。
- 需要 Supervisor 按 5.4 协议推进任务链。

## Variables

- IMPLEMENTATION_ROOT
- CONTEXT_ROOT
- ARTIFACT_ROOT
- KNOWLEDGE_ROOT
- PLAN_ROOT

## Prompt

使用 `$wuyong-habit-full`、`wizard ???? `wuyong-task-playdown``、`wizard ???? `wuyong-evidence-guardian``。

路径：

- `IMPLEMENTATION_ROOT={{IMPLEMENTATION_ROOT}}`
- `CONTEXT_ROOT={{CONTEXT_ROOT}}`
- `ARTIFACT_ROOT={{ARTIFACT_ROOT}}`
- `KNOWLEDGE_ROOT={{KNOWLEDGE_ROOT}}`
- `PLAN_ROOT={{PLAN_ROOT}}`

允许做：

- 按 playdown 5.4 Supervisor 协议推进任务。
- 下发一个当前可执行任务给 one-shot Worker。
- 读取 Worker result、evidence manifest、artifact links 和 blockers。
- 运行 gate、recovery wave、final-blocker-audit 和 final_summary。

硬规则：

- Supervisor 是 `serial_state.json` 唯一写入者。
- Worker DONE 不等于 PASS。
- gate 通过后才能 pass-task。
- recovery blocker 必须进入 recovery wave。
- final_blocked 前必须 final-blocker-audit。
- raw evidence 写 `ARTIFACT_ROOT`。
- Markdown context 只写 summary、handoff、manifest、artifact links。
- 不执行 force push 或任何强推操作。

输出产物：

- 更新后的 `serial_state.json`
- gate 判定
- recovery wave 或 pass-task 记录
- final_summary 或 next action

验证方式：

- 检查 lock、state、task_index、result 和 gate 一致。
- 检查 pass、partial、blocked、unverified 是否分开。
- 检查 raw evidence 未写入 Markdown-only context。
