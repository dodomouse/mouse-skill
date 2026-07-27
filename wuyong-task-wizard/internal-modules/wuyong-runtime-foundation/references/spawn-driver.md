# Spawn Driver

spawn driver translates materialized work units into spawn requests. It supports dry-run, host-mediated, auto-host-readonly, host-mediated-gated and external-agent-driver-gated.

`auto-host-readonly` 只接受只读 work unit。无真实宿主委派能力时默认返回 `single_agent_fallback`；只有显式 `real_parallel_required` 才 blocked。

`host-mediated-gated` is required for write work units and needs Slice Contract, allowed/no-touch boundaries, Policy Decision and verification command.

最小 work unit 字段为 `work_unit_id`、`owned_paths`、`dependencies`、`acceptance`、`integration_owner`。只有依赖已满足且路径不冲突的 work units 才能并行。

`runtime init-run` 生成 `run_id`；持久化非 dry-run plan 生成
`spawn_request_id` / `assignment_id`，调用方在 bind 前登记
`result_reference`。这五个字段是 authoritative binding；dry-run identity 不可 bind，
上层必须原样复用。每次真实派发先通过 `spawn bind` 将 request/run/work-unit/assignment
与严格二选一的 `runtime_agent_id|spawn_call_id` 绑定，成功后上层才可执行并镜像
assignment ledger。同一线程不得同时持有两个 inflight assignments；线程释放后仅
`runtime_agent_id` 可串行复用，`spawn_call_id` 全局唯一、不可复用。

`spawn ingest-result` 必须匹配 `run_id`、`spawn_request_id`、`assignment_id`、
`work_unit_id`、`result_reference` 和已绑定的唯一 runtime identity。Foundation CAS
成功后，上层才可写 completion/cache。bind 失败时上层零执行、零镜像；ingest 失败保留
既有 inflight assignment 供 reconciliation，但 completion/cache 零写。完全相同的
bind replay 只在 inflight 期间幂等；result replay 必须重放原始 incoming JSON bytes，
不能使用上层规范化后的最终存档。任一 mismatch 或 legacy unbound inflight/result 都
fail closed。role play、空证据、未绑定结果和 cache 都不是完成证据。

`real_parallel_required=true` 只有在至少两个不同 assignment 与 runtime identity 对应独立、
路径无冲突的 work units，且可信 `started_at` / `ended_at` 证明执行区间重叠时才满足。
单个 assignment 只能证明 real delegation；同一 thread 的串行复用也不能证明 real parallel。

调用结果不明时使用 `spawn reconcile-unknown`。只有确认未开始才可安全重试；确认完成仍需接收结果并经过 Verification Gate；仍未知时阻断重复执行。
