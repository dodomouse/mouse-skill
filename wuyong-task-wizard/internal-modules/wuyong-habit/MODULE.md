---
name: wuyong-habit
description: Wizard 内部的真实委派兼容层：只维护独立工作单元、冲突边界、委派身份与结果证据。
---

# wuyong-habit

`wuyong-habit` 是 `wuyong-task-wizard` 的内部兼容模块，不是公开任务入口，也不定义模型的思考、计划、调试、测试或 Review 方法。

旧的 `lite`、`full`、`ultra` 名称只归一化为委派偏好，不代表固定 Agent 数、角色目录、强制波次或完成权限。

## 适用边界

只有当前任务存在两个或以上互不依赖、无共享写状态且无路径冲突的具体工作单元时，才考虑真实并行。普通任务、单一写入链、共享状态集成、无可分离工作单元或宿主不支持委派时，直接使用 `single_agent_fallback` 连续执行。

仅当用户明确声明真实并行是硬前提时设置：

```yaml
real_parallel_required: true
```

`real_parallel_required: true` 表示必须证明真实并行，而不只是发生过委派。满足条件至少需要
两个不同 `assignment_id`、两个不同真实 runtime identity、彼此无依赖且
`owned_paths` 不冲突的 work units，并由可信 `started_at` / `ended_at` 证明执行区间
实际重叠。单个 assignment、同一 runtime thread 串行复用或无时间重叠的两次委派均不满足。

此时缺少真实 Subagent 能力才允许阻断。其他情况不得因 Agent 数量、宿主 inventory、并发容量或委派工具缺失阻断任务。

## Work Unit

并行工作单元使用最小合同：

```yaml
work_unit_id:
owned_paths: []
dependencies: []
acceptance:
assignment_id:
runtime_agent_id_or_spawn_call_id:
status: ready | inflight | completed | failed | cancelled
result_reference:
```

- `owned_paths` 必须与其他 inflight 写工作单元不重叠；共享文件、共享可变状态和集成写入必须串行。
- `dependencies` 未满足时不得派发。
- Worktree 只在并发写、大型高风险改动或当前工作区状态需要隔离时按风险启用；普通只读或无冲突任务使用当前工作区。
- 同一 runtime thread 可以串行复用，但不得同时承载两个 inflight `assignment_id`。

## Real Delegation Evidence

真实委派必须同时记录唯一 `assignment_id` 与真实 `runtime_agent_id` 或 `spawn_call_id`，并绑定一个具体 `work_unit_id`。角色清单、同会话角色扮演、计划项、Agent 数量、自报完成或空结果不能作为真实委派证据。

Worker 结果只作为 Verification Gate 的证据输入。`result_reference` 必须指向可检查的结果或 evidence link；Worker 自报完成不能取得完成权限。

## Fallback 与恢复

- 宿主不支持真实委派：默认 `delegation_status: single_agent_fallback`，继续执行。
- `real_parallel_required: true` 且无法形成或证明上述至少两个并行 assignment：
  `delegation_status: blocked`，报告具体缺少的 identity、独立性、路径或时间区间证据。
- 已有 Managed Workflow 的 inflight assignment 在 resume 时先核对身份和结果；`stale` assignment 先 reattach、ingest 或 cleanup，避免重复派发。
- 不维护宿主满载、库存时序或物理持续占满证明。

## Runtime Foundation

真实 spawn、Worktree、Agent result cache 与运行时观察由 `wuyong-runtime-foundation` 提供；本模块只保留兼容归一化和最小合同。持久化 resume/recovery 只由 `wuyong-workflow-runtime` 在 Managed Workflow 中启用。

Worker 不 commit、不 push。发布、Git 写入与完成声明仍受 Wizard 的授权边界、Human Ownership Gate 和 Verification Gate 控制。
