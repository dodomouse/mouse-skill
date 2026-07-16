---
name: wuyong-habit-full
description: 兼容入口：严格映射到 canonical wuyong-habit + profile=full，保留显式旧 skill 调用。
---

# wuyong-habit-full

```yaml
canonical_skill: wuyong-habit
forced_profile: full
compatibility_entry: true
```

`wuyong-habit-full` 是兼容入口，不维护独立 planner。显式调用 `$wuyong-habit-full` 必须先 normalize 为：

```yaml
canonical_habit_skill: wuyong-habit
habit_profile: full
requested_skill: wuyong-habit-full
activation_source: explicit-skill
legacy_alias_used: true
```

full profile 用于已进入 Managed Workflow 的 long/playdown execution。用户原始工程请求已经授权的 repo-scoped write slice 可直接进入 execution，不要求先完成 plan-only 或再次确认。它适用于多个顺序 slices、resume/checkpoint、跨 slice context、实现/验证/集成和最终 closeout。baseline target preference 为 4。4 不是无条件硬 floor；只有当前 active slice 内部可并行，Playdown 仍保持 `active_slice_limit: 1`。

显式调用 `$wuyong-habit-full` 是 strong delegation intent，不只是纪律标签。进入执行前必须先完成 Context Intelligence Preflight、Slice Contract 和授权边界，再 materialize candidate work units；如果 `no_spawn`、低于 baseline、host 不支持真实 delegation 或不能 refill verifier / auditor units，必须输出 Downshift Record。

进入 execution 后，full profile 应尽量维持 4 个 active agents，直到当前 active slice 的 materialized ready worker / verifier / auditor units 耗尽。agent 完成、关闭、失败或 cleanup 后必须自动计算 refill；若低于 target 且还有可运行 work units，不能静默退回单 agent 串行执行。

每个 worker 必须有自己的 Slice Contract，包含 primary goal、primary output、allowed files / no-touch、verification_command 和 stop_when；full profile 不能绕过 slice pipeline 或 verification gate。

full profile 的真实 agent evidence 必须包含每个 agent 的 unique `runtime_agent_id` 或 `spawn_call_id`、work_unit_id、scope、role、status、one-line result 和 evidence links；role-only checklist、空 evidence 或重复 id 不能满足 activation。

每个 slice 开始前必须先通过 cleanup gate，清理上一 slice 的 habit-managed agents；cleanup 为 `satisfied` 或 `not_needed` 后，才 materialize 当前 slice work units 并启动 fresh cohort。上一 slice evidence 不能满足下一 slice activation。

worker wave、worker close / cleanup、Serial Critical Section entry / exit 和 resume 后必须重新执行 Agent Pool Continuity Gate，并更新 Active Agent Pool Record。Serial Critical Section 退出后若仍有 `>=2` 个 readonly verifier / auditor units，必须 refill 真实 agent pool 或记录 Downshift Record。role-only checklist、同会话角色扮演、reviewer persona、空 evidence、重复 id 或 partial spawn status 都不能作为真实 agent evidence。

Verifier / Auditor Wave 是 full profile 的只读复核 wave；不能替代 Verification Gate，但在 worker wave 后、cleanup 后或临界区后仍有独立复核点时必须 refill 或 downshift。host 能力未知时状态为 `host_capability_required`。

旧入口必须与 `wuyong-habit + profile=full` 在 normalized planner JSON 上等价；允许不同的字段只有 `requested_skill`、`activation_source`、`legacy_alias_used` 和 compatibility warning。

最低自检：

```bash
bash wuyong-task-wizard/internal-modules/wuyong-habit-full/scripts/self-test.sh
```
