# Release Notes V7.3

V7.3 优化 adaptive concurrency 的 contract、gate 和 metadata planner 语义。它不是恢复旧 Supervisor / broker 控制平面，也不是实际 runtime scheduler；它只定义在 wizard / habit / codexmgr 中如何描述、校验和展示有限并发计划。

## Scope

- habit-lite / full / ultra 继续使用 2 / 4 / 8 作为真实 spawned sub-agent floor 和 baseline target。
- 三种 habit mode 都是 adaptive concurrency，`mode_hard_ceiling: null`，没有 mode 静态硬上限。
- no static cap 不等于无限 spawn：每次计划必须有有限 `effective_target_agent_count`，并受 task ceiling、runtime capacity、风险、冲突和 ready work 限制。
- V7.3 只维护 contract / gate / metadata planner / bounded wave plan；不会启动、杀死、替换或调度真实 Codex worker。

## Adaptive Concurrency Contract

V7.3 的 ready work 必须是 materialized ready work unit，而不是抽象角色名、愿望列表或未拆解的 longform 计划。每个 work unit 至少需要：

- `work_unit_id`
- `scope`
- `allowed_paths` / `no_touch_paths`
- `depends_on`
- `risk_level`
- `verification_hint`
- `state`

planner 必须把 ready work 转换成 conflict-free bounded wave plan：

- `serialization_waves`: 按依赖、路径冲突、资源冲突和风险串行化后的 wave 列表。
- `runnable_now`: 当前 wave 中可立即运行且彼此无冲突的 materialized work units。
- `deferred_work_units`: 因依赖、冲突、容量、风险或 task ceiling 推迟的 units。
- `runnable_width`: `runnable_now` 的宽度，是本轮可用并发宽度。
- `desired_target_agent_count`: 基于 ready work、semantic shards、runtime capacity 和风险计算出的期望目标。
- `effective_target_agent_count`: 当前 cohort 的实际目标，必须是有限数值，并受 materialized work units、runtime capacity、risk、conflict 和 `task_agent_ceiling` 限制。
- 当前可立即分配的 batch 由 `runnable_now` / `runnable_width` / `spawn_batch_size` 约束；高风险或冲突场景可以保留 cohort target，但 `runnable_width=1`。
- `task_agent_ceiling`: 任务级显式上限；没有任务级上限时为 `null`，但仍受 bounded wave 约束。
- `no_static_agent_ceiling`: 只有 metadata 明确给出时才显示为 true / false；legacy run 缺失该字段时显示 `unknown`。

## Bounded Wave Scaling

bounded wave scaling 的判定顺序：

1. 先 materialize ready work units。
2. 计算依赖和路径 / 资源 / 风险冲突。
3. 生成 `serialization_waves`。
4. 取当前无冲突 wave 作为 `runnable_now`。
5. 计算 `runnable_width`。
6. 结合 2 / 4 / 8 floor、baseline、runtime capacity、task ceiling、风险和验证压力，得到有限 `effective_target_agent_count`。
7. 把不能本轮执行的 units 记录到 `deferred_work_units`，不得用超量 spawn 绕过。

## codexmgr Schema

codexmgr 是 V7.3 adaptive concurrency metadata 的 canonical local UI / SQLite authority。它只展示本机 metadata，不承担执行授权，也不提供 spawn / kill / shell / git / tmux / browser / commit / push 控制入口。

前端展示规则：

- `habit_runs.concurrency_plan_json.no_static_agent_ceiling` 缺失时显示 `unknown`，不得默认 true。
- `serialization_waves`、`runnable_now`、`deferred_work_units`、`runnable_width` 和 `effective_target_agent_count` 只作为 planner metadata 展示。
- legacy run 可以缺少 V7.3 字段；缺失字段显示 `-` 或 `unknown`，不得回填伪造值。

## Known Limits

- V7.3 不恢复旧 Supervisor Web UI、broker browser facade、公开 HTTP server 或 worker cohort 启动面。
- V7.3 不实现真实 runtime scheduler；真实 spawned sub-agent / Codex worker 的生命周期仍由当前 Codex runtime 或外层运行时负责。
- planner metadata 不能替代 Slice Contract、Policy Decision、Verification Gate、Change Impact Review 或实际验证证据。
- `agent_evidence` 仍只是 activation evidence，不能作为 slice 完成证据。
- 生成的 capability registry 不手工改 source hash；如 metadata 改动需要重新生成，必须通过脚本完成。

## Validation

验证命令与结果待主控汇总；本文件仅登记 V7.3 release note 目标和验收占位。

- `python3 scripts/run_all_checks.py --mode quick`: pending-main-control-summary
- `python3 scripts/run_task_wizard_selftest.py`: pending-main-control-summary
- `cd codexmgr/frontend && npm run build`: pending-main-control-summary
