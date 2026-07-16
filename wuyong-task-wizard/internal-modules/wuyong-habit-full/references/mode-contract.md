# wuyong-habit-full Mode Contract

habit-full 是 long / playdown execution 的兼容入口；它必须 normalize 为 canonical `wuyong-habit` + `profile=full`。full profile 的 baseline target preference 为 4，不是无条件硬 floor。

## Required Before Execution

- 已进入 Managed Workflow，或用户显式调用兼容 full profile。
- repo-scoped write 已由用户原始工程请求授权；高风险边界另行通过 Policy Decision。
- 每个 active slice 都有完整 Slice Contract。
- 写 slice 有 `allowed_files` / `allowed_writes`、`no_touch`、`max_change_budget` 和 `verification_command`。

## Pipeline

- 默认按依赖组织 waves；跨 slice sequential，slice 内可并行。
- 一次只允许一个 active slice。
- 只有 `done` 可以继续到下一 slice。
- `partial` / `blocked` / `unverified` / `out_of_scope` 停止 pipeline。
- closeout 默认 proposal-only。
- 不自动 commit、push 或 knowledge write。

## Workers / Agents

full 必须使用真实独立 agents，并按 canonical planner 的当前 wave 通过 activation gate：

- `baseline_target_agents: 4` 是 baseline preference，不是无条件 hard floor。
- `baseline_is_preference_not_hard_floor: true`
- `mode_hard_ceiling: null`，`static_agent_cap_enabled: false`；不存在 mode 级固定最大值。
- 每轮必须计算有限的 desired target 与 effective target；effective target 受 ready work units、semantic shards、runtime / rate / CPU / memory capacity、冲突、worktree 隔离、verification 资源、task ceiling 和风险串行规则限制。
- 只有一个可运行 work unit、高风险串行、严格依赖链、唯一允许写入范围、verification 串行、runtime capacity 限制、task ceiling 或当前 slice 接近完成时，可以合法 downshift 到 4 以下。
- 当前 wave 的 `spawn_batch_size` 是真实 launch obligation；当 delegation 能力可用、work units 互不冲突且容量允许时，必须尽量并发启动该 batch，少于该 batch 必须记录 pending work unit ids 和 downshift reason。
- 每个 agent evidence 必须有唯一 `runtime_agent_id` 或 `spawn_call_id`、work_unit_id、scope、role、status、one-line result 和 evidence links。
- role-only checklist、单会话自述、空 evidence、重复 runtime id 或 partial spawn status 都不能满足 full activation。
- 默认职责覆盖：Planning / Scope / Boundary、Investigation / Implementation、Verification / Testing、Review / Evidence / Integration。
- 不把 agent evidence 当作完成证明。
- 每个 worker 必须绑定独立 Slice Contract。
- 一个 worker 不得同时承担产品判断、架构、开发、测试、文档和知识库维护所有角色。

缺少 delegation / launch 能力必须阻塞 full activation，或输出 manual launch prompt；不得退化为单会话执行。

## Lifecycle Cleanup / Respawn

- 每次 full task / slice / resume start 必须先完成 habit-managed 子 agent cleanup gate；分 slice 执行时必须清理上一 slice 遗留的无效 agents。
- cleanup gate 只处理当前对话任务内的 `habit_managed_runtime_subagents_current_conversation`，不得关闭 Supervisor Worker Cohort、独立 OS 级 Codex worker、手工 Codex 窗口、external worker 或 ownership 不明的 agent。
- cleanup gate 通过后，必须按当前 slice 重新 materialize work units，生成 dependency-aware waves，并按当前 wave 的 `spawn_batch_size` 尽可能多地并发启动 fresh agents；上一轮 agent evidence、role checklist 或单会话自述不能作为新任务 activation evidence。
- 任务完成前必须执行 `end_of_task` cleanup，并提供 current-run agent inventory；cleanup 未达到 `satisfied` 或 `not_needed` 时，不得 claim completed / PASS。
