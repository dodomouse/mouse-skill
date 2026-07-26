# Spawn Driver

spawn driver translates materialized work units into spawn requests. It supports dry-run, host-mediated, auto-host-readonly, host-mediated-gated and external-agent-driver-gated.

`auto-host-readonly` 只接受只读 work unit。无真实宿主委派能力时默认返回 `single_agent_fallback`；只有显式 `real_parallel_required` 才 blocked。

`host-mediated-gated` is required for write work units and needs Slice Contract, allowed/no-touch boundaries, Policy Decision and verification command.

最小 work unit 字段为 `work_unit_id`、`owned_paths`、`dependencies`、`acceptance`、`integration_owner`。只有依赖已满足且路径不冲突的 work units 才能并行。

每次真实派发必须先登记唯一 `assignment_id`，再通过 `spawn bind` 绑定 request/run/work-unit 和真实 `runtime_agent_id|spawn_call_id`。同一线程不得同时持有两个 inflight assignments；线程释放后可串行复用。`spawn ingest-result` 必须匹配完整绑定和 `result_reference`。role play、空证据、未绑定结果和 cache 都不是完成证据。

调用结果不明时使用 `spawn reconcile-unknown`。只有确认未开始才可安全重试；确认完成仍需接收结果并经过 Verification Gate；仍未知时阻断重复执行。
