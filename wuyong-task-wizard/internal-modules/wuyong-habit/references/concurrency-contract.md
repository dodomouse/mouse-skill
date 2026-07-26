# Concurrency Contract

并发由实际独立工作单元决定，不由 profile、固定数量或角色目录决定。

## 最小 Work Unit

每个可委派单元必须包含：

```yaml
work_unit_id:
owned_paths: []
dependencies: []
acceptance:
assignment_id:
runtime_agent_id_or_spawn_call_id:
status:
result_reference:
```

只有满足以下条件的单元才可并行：

- `dependencies` 已满足；
- `owned_paths` 与其他 inflight 写单元不重叠；
- 不共享可变数据库、浏览器会话、硬件设备或单写者状态；
- Acceptance 可独立验证；
- 集成 owner 明确。

共享写入、公共状态更新、最终集成、发布准备和不可分割的验证资源必须串行。需要隔离时按风险启用 Worktree，不把 Worktree 作为普通任务默认值。

## 委派身份

每次派发使用唯一 `assignment_id`，并记录真实 `runtime_agent_id` 或 `spawn_call_id`。一个 runtime thread 可以串行复用，但同一时刻只能有一个 inflight assignment。

## `real_parallel_required` 的证据语义

该字段不是“至少调用过一次 subagent”。它至少要求：

- `assignment_count >= 2`，且 `assignment_id` 两两不同；
- `runtime_identity_count >= 2`，不能用同一 thread 的串行复用充数；
- 对应 work units 没有直接或传递依赖；
- `owned_paths` 不重叠，且没有共享可变写状态；
- 每个 assignment 有可信 `started_at` 和 `ended_at`，至少一对正时长执行区间实际重叠。

任一条件缺失时，`real_parallel_required` 保持未满足；一个合法 Agent 记录只能证明
real delegation，不能证明 real parallel。

```yaml
minimum_assignment_count: 2
minimum_runtime_identity_count: 2
owned_paths_disjoint: true
dependency_independent: true
execution_time_overlap: true
single_agent_is_not_real_parallel: true
```

角色名、计划项、同会话角色扮演、数量声明和未核验摘要不是委派证据。Worker 返回的 `result_reference` 只是 Verification Gate 的输入。

## Fallback

宿主无真实 Subagent 能力时，默认：

```yaml
delegation_status: single_agent_fallback
```

任务继续由当前 Agent 连续执行。只有 `real_parallel_required: true` 才因无法形成或证明
至少两个独立且执行区间重叠的真实 assignments 而阻断。

已有 Managed Workflow 恢复时，stale assignment 必须先 reattach、ingest 或 cleanup，避免重复派发；这不是满载门禁。
