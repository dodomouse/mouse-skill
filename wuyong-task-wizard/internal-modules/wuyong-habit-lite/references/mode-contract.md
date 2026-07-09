# wuyong-habit-lite Mode Contract

habit-lite 是轻量、slice-first 的默认执行纪律。

## Required

- 单一 `primary_goal`。
- 单一 `primary_output`。
- 写操作前必须有 `allowed_files` / `allowed_writes`、`no_touch`、`max_change_budget`。
- `done` 前必须有 `verification_command` 或等价验收标准。
- 需要业务判断时停止并询问用户。
- 超出 change budget 时停止并标记 `out_of_scope`。
- 真实执行阶段默认以 2 个真实独立 spawned sub-agents 作为 baseline target preference；低于 2 的合法 downshift 必须记录原因，但不得仅因低于 baseline blocked。
- 每个 agent 必须绑定唯一 work unit、scope 和 runtime identity。
- slice 分步执行时，每个 slice start 前必须先清理上一 slice 遗留的无效 habit-managed agents，再为当前 slice 启动 fresh parallel cohort。

## Defaults

- `default_agent_mode: adaptive_spawned_subagent_cohort`
- `baseline_target_agents: 2`
- `baseline_is_preference_not_hard_floor: true`
- `spawn_agent_required: true`
- `adaptive_concurrency: true`
- `mode_hard_ceiling: null`
- `static_agent_cap_enabled: false`
- `executor_must_attempt_spawn_batch_when_delegation_available: true`
- `spawn_batch_size_is_launch_obligation: true`
- `spawn_shortfall_requires_downshift_reason: true`
- `context_write_default: false`
- `knowledge_write_default: false`
- `commit_default: false`
- `push_default: false`

## Optional Agents

Readonly investigation 最适合自适应扩展。每个 agent 必须对应唯一 ready work unit；effective target 受 runtime capacity、rate limit、CPU / memory、文件冲突、worktree 隔离、verification 资源、任务级 ceiling 和风险串行规则约束。当前 wave 的 `spawn_batch_size` 是真实 launch obligation；少于该 batch 必须记录 pending work unit ids 和 downshift reason。

reviewer / verifier / specialist agents 仅在真实 delegation 可用时使用，且 agent 的读写范围不得超过当前 Slice Contract。

agent evidence 只能说明 activation 和辅助审查发生过，不能替代验证命令，也不能作为完成证明。
