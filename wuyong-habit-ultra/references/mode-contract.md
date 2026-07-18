# wuyong-habit-ultra Mode Contract

`wuyong-habit-ultra` 是 explicit ultra / large code-map compatibility entry。它必须 normalize 为 canonical `wuyong-habit` + `profile=ultra`，继承 full 的安全、证据、进度、授权和 verification gate，并使用 adaptive concurrency 计算有限 target。8 是 baseline target preference，不是无条件硬 floor。

## Activation

必须满足以下之一：

- 用户明确要求 ultra / 超并行。
- 用户要求全仓 code-map。
- 用户要求接口 / 数据流全局分析且范围较大。
- playdown Worker 当前任务明确指定 `execution_mode: ultra` 或 adaptive code-map parallelism profile。

不得因为普通任务较大就自动替代 `wuyong-habit-full`。

## Required Before Execution

- Slice Contract 已明确 primary goal、primary output、allowed reads/writes、no_touch、verification 和 stop_when。
- 有真实 `spawn_agent` 或等价 delegation 能力。
- 已完成 cheap inventory 和 semantic shard plan。
- 每个 slice start 前已通过 cleanup gate 清理上一 slice 遗留的无效 habit-managed agents。
- 已输出首条 progress update。

## Agent Gate

- `baseline_target_agents: 8`
- `baseline_is_preference_not_hard_floor: true`
- `mode_hard_ceiling: 8`
- `no_static_agent_ceiling: false`
- `static_agent_cap_enabled: false`
- `target_agents_code_map: adaptive`
- `target_agents_playdown_worker_code_map: adaptive`
- `synthetic_outputs_may_satisfy: false`
- `executor_must_attempt_spawn_batch_when_delegation_available: true`
- `spawn_batch_size_is_launch_obligation: true`
- `spawn_shortfall_requires_downshift_reason: true`

Ultra 使用 adaptive pool，而不是 fixed static pool。`static_agent_cap_enabled: false` 表示 effective target 必须继续按当前已物化 work units、宿主容量、冲突、风险和 verification capacity 收窄；`mode_hard_ceiling: 8` 只是一条同时运行的安全上限，不把 effective target 固定成 8。因为该 safety ceiling 客观存在，`no_static_agent_ceiling` 为 `false`。

`agent_spawn_status=satisfied` 需要当前 wave 所需的真实 `agent_evidence`。缺失真实 spawn evidence 时必须写 partial / blocked。

desired target 建议按 `reserved_control_agents + semantic_shard_count + additional_specialist_count` 计算；effective target 再受 runtime capacity、rate limit、CPU / memory、冲突、worktree 隔离、verification capacity、task ceiling 和风险串行规则限制。角色目录可以在不同 shard 复用，但 scope 必须不同。

当前 wave 的 `spawn_batch_size` 是真实 launch obligation；当 delegation 能力可用、work units 互不冲突且容量允许时，必须尽量并发启动该 batch。少于该 batch 时必须输出 pending work unit ids、`real_spawn_batch_start_status` 和 downshift reason，且不得把单会话执行写成 ultra satisfied execution。

Full Load Gate 是比 batch start 更严格的宿主证据门禁：`real_spawn_batch_start_status=satisfied` 只说明批次有真实派发，不能单独允许继续。execution、resume、re-entry 与 takeover 都必须使用同一宿主 checkpoint 核验 capacity、当前 ownership、live identity、dispatch ACK、inventory epoch 和 terminal→replacement→post-dispatch inventory 链；只有 `full_load_gate_status=satisfied` 后才允许非补位工作。仓库内没有真实 Codex host observer，宿主 connector 缺失时必须 `host_capability_required`。若宿主无法证明原子 handoff/hot standby，只能证明宿主可观察检查点满载，必须输出 `physical_always_full_guaranteed=false`。

## Evidence / Verification

Agent evidence 是 activation 和 coverage evidence，不是完成证明。完成仍必须通过 Verification Gate。raw evidence 只进入显式 `ARTIFACT_ROOT`；缺失时 blocked。

## Closeout

closeout 必须包含总耗时、北京时间 `YYYY-MM-DD HH:mm:ss CST`、agent summary、shard summary、integration summary、verification summary、evidence manifest 和 self-improving postflight。
