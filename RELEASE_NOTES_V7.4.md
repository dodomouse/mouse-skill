# Release Notes V7.4

V7.4 继续优化 Habit Adaptive Concurrency，但边界保持明确：它是 adaptive concurrency contract、dependency-aware wave planner 和 metadata enforcement，不是真实 runtime scheduler。它不恢复旧 Supervisor / broker / bridge / worktree 控制面，不提供 spawn / kill / shell / git / tmux / browser / write / test / commit / push 入口，也不替代当前 Codex runtime 或外层系统对真实 agents / workers 生命周期的管理。

## Scope

- habit-lite / full / ultra 继续使用 2 / 4 / 8 作为真实 spawned sub-agent floor 和 baseline target。
- 三种 habit mode 都是 adaptive concurrency，`mode_hard_ceiling: null`，没有 mode 静态硬上限。
- no static cap 不等于无限 spawn；每轮计划仍必须给出有限 `desired_target_agent_count` 和 `effective_target_agent_count`。
- `effective_target_agent_count` 受 materialized work units、dependency-aware waves、runtime capacity、风险、冲突、验证资源和可选 `task_agent_ceiling` 约束。
- V7.4 只加强 planner contract、config metadata 和 capability metadata；真实 spawn / cleanup / execution 仍必须由运行时 evidence 证明。

## V7.3 -> V7.4 Migration

V7.3 已经把 adaptive concurrency 收口为 contract / gate / metadata planner 和 bounded wave plan。V7.4 在此基础上补齐发布身份和文档语义：

- release 文档从 `RELEASE_NOTES_V7.3.md` 扩展到 `RELEASE_NOTES_V7.4.md`。
- README、cluster 和 skill map 明确 V7.4 是 metadata enforcement release，不是 scheduler release。
- 三个 habit skill 的 `SKILL.md`、`config.yaml` 和 capability scheduling 手工字段都声明同一套 work unit / wave / execution plan metadata。
- 如 bump habit skill 版本，`VERSION` 和 `wuyong-skill-versions.md` 是版本 source of truth；capability deterministic fields 和 generated registry 必须由 sync 脚本刷新。

迁移时不要新增 task-wizard 菜单项。公开入口仍只有 `$wuyong-task-wizard`，主菜单仍固定 6 项。

## Execution Plan Status

V7.4 要求 habit metadata 明确 `execution_plan_status`，用于区分可执行、阻塞和仍需规划三种状态。状态：

- `allowed`：当前有限 wave 可执行，但仍需真实 delegation evidence 和外层 policy/verification gate。
- `blocked`：合同、依赖、容量、风险或 cleanup 条件阻塞，本轮不得发布 `runnable_now`。
- `planning_required`：菜单/澄清/plan-only 或 work units 尚未 materialize，本轮不得 spawn。

`execution_plan_status` 是 planner metadata，不是完成声明。`allowed` 仍不能替代 Verification Gate、Change Impact Review 或实际验证证据。legacy metadata 缺失时，展示层必须显示 `unknown`、`-` 或 explicit gap，不得回填伪造值。

## Work Unit Contract

V7.4 的 ready work 必须 materialize 成可审查 work unit。每个 work unit 至少包含：

- `work_unit_id`
- `scope`
- `allowed_paths` / `no_touch_paths`
- `depends_on`
- `risk_level`
- `resource_class`
- `verification_hint`
- `state`

可选但推荐字段：

- `owner_role`
- `estimated_effort`
- `conflict_keys`
- `evidence_requirements`
- `done_when`
- `stop_when`

角色清单、抽象愿望、未拆解 longform 计划和单会话口头分工都不能当作 ready work。

## Dependency-Aware Waves

Planner 必须把 work units 转换为 dependency-aware、conflict-free waves：

- `serialization_waves`：按依赖、路径冲突、资源冲突、风险和验证压力串行化后的 wave 列表。
- `runnable_now`：当前 wave 内依赖满足、互不冲突、容量允许的 work units。
- `deferred_work_units`：因依赖、冲突、容量、风险、验证压力或 `task_agent_ceiling` 推迟的 units。
- `runnable_width`：当前 `runnable_now` 的可并发宽度。
- `spawn_batch_size`：本轮真实 delegation batch，不能超过 `runnable_width`、capacity 或 task ceiling。
- `blocked_work_units`：缺少授权、路径边界、policy、spawn capability 或 verification oracle 的 units。

高风险或冲突场景可以保留有限 cohort target，但当前 wave 的 `runnable_width` 可以是 1。不得通过超量 spawn 绕过依赖或冲突。

## Floors And No Static Cap

| Mode | Floor | Baseline Target | Static Mode Cap |
| --- | ---: | ---: | --- |
| `wuyong-habit-lite` | 2 | 2 | none / `mode_hard_ceiling: null` |
| `wuyong-habit-full` | 4 | 4 | none / `mode_hard_ceiling: null` |
| `wuyong-habit-ultra` | 8 | 8 | none / `mode_hard_ceiling: null` |

Floor 是真实执行前必须满足的最低独立 spawned sub-agent 数量，不是目标上限。Baseline target 是默认起点，不是永久固定值。超过 baseline 的 target 只能由 materialized work units、semantic shards、runtime capacity、风险、冲突和 task ceiling 支撑。

## Metadata Enforcement

V7.4 要求 habit 输出和 capability scheduling metadata 至少能表达：

- `adaptive_concurrency_enabled`
- `agent_floor`
- `baseline_target_agent_count`
- `mode_hard_ceiling: null`
- `no_static_agent_ceiling`
- `task_agent_ceiling`
- `execution_plan_status`
- `work_units`
- `serialization_waves`
- `runnable_now`
- `deferred_work_units`
- `runnable_width`
- `spawn_batch_size`
- `desired_target_agent_count`
- `effective_target_agent_count`
- `downshift_reason`

这些字段只能作为计划、展示、审查和 gate 输入。它们不能伪造 runtime evidence，也不能把 `agent_evidence` 变成 slice 完成证据。

## Known Limits

- V7.4 不实现真实 runtime scheduler。
- V7.4 不恢复旧 Supervisor Web UI、broker browser facade、公开 HTTP server、worker cohort 启动面、bridge 或 worktree 控制面。
- V7.4 不新增 task-wizard 菜单项，不改变 `$wuyong-task-wizard` 的唯一公开入口。
- `execution_plan_status` 和 wave metadata 不能替代 Slice Contract、Policy Decision、Verification Gate、Change Impact Review 或实际验证命令。
- legacy metadata 缺失字段时必须显示 `unknown`、`-` 或 explicit gap，不得回填伪造值。
- generated capability registry 和 `metadata_sync.source_hashes` 不能手工伪造；修改 skill source 或 capability source 后必须用 sync 工具刷新。

## Sync And Validation

本 release/docs worker 不手工修改 generated registry 或伪造 source hash。主线程在合并 capability source 变更后应运行：

```bash
python3 scripts/sync_skill_capabilities.py --skill wuyong-habit-lite --write
python3 scripts/sync_skill_capabilities.py --skill wuyong-habit-full --write
python3 scripts/sync_skill_capabilities.py --skill wuyong-habit-ultra --write
python3 scripts/build_skill_capability_registry.py
python3 scripts/validate_skill_capabilities.py
python3 scripts/sync_skill_capabilities.py --check
python3 scripts/build_skill_capability_registry.py --check
python3 scripts/wuyong_skill_versions.py verify
python3 scripts/run_all_checks.py --mode quick
```

如果主线程决定一次性同步全部 capability metadata，可以用：

```bash
python3 scripts/sync_skill_capabilities.py --write
python3 scripts/build_skill_capability_registry.py
```
