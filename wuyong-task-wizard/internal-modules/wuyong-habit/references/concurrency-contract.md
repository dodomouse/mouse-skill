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

角色名、计划项、同会话角色扮演、数量声明和未核验摘要不是委派证据。Worker 返回的 `result_reference` 只是 Verification Gate 的输入。

## Fallback

宿主无真实 Subagent 能力时，默认：

```yaml
delegation_status: single_agent_fallback
```

任务继续由当前 Agent 连续执行。只有 `real_parallel_required: true` 才因能力缺失阻断。

已有 Managed Workflow 恢复时，stale assignment 必须先 reattach、ingest 或 cleanup，避免重复派发；这不是满载门禁。
