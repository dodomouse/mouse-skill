---
name: wuyong-habit-lite
description: 兼容入口：严格映射到 canonical wuyong-habit + profile=lite，保留显式旧 skill 调用。
---

# wuyong-habit-lite

```yaml
canonical_skill: wuyong-habit
forced_profile: lite
compatibility_entry: true
```

`wuyong-habit-lite` 是兼容入口，不维护独立 planner。显式调用 `$wuyong-habit-lite` 必须先 normalize 为：

```yaml
canonical_habit_skill: wuyong-habit
habit_profile: lite
requested_skill: wuyong-habit-lite
activation_source: explicit-skill
legacy_alias_used: true
```

lite profile 的 baseline target preference 为 2。2 不是无条件硬 floor；实际 `effective_target_agent_count` 与 `spawn_batch_size` 必须由 `scripts/habit_concurrency.py` 的 canonical adaptive concurrency planner 根据当前 work units、runtime capacity、依赖、冲突、风险、验证瓶颈和 task ceiling 计算。

显式 `$wuyong-habit-lite` 是小规模并行 planning signal。进入执行后如果当前 active slice 仍有可运行 work units，planner 应尽量保持 2 个 active agents；agent 完成、关闭、cleanup 或 resume 后必须重新计算 refill。不能补位时必须输出 Downshift Record，不得 silent single-agent。

plan-only、菜单、澄清、question、只生成 Playdown Pipeline、缺少 Slice Contract 或缺少授权边界时不启动 agent，并输出 `spawn_decision: no_spawn`。

进入执行前必须先完成 Context Intelligence Preflight、Slice Contract 和授权边界，再 materialize ready work units。worker wave、worker close / cleanup、Serial Critical Section 前后和 resume 后，必须按 canonical `wuyong-habit` 重新执行 Agent Pool Continuity Gate。

兼容入口也必须输出 Active Agent Pool Record；`no_spawn`、host 不可用或临界区后不 refill 时必须输出 Downshift Record。Serial Critical Section 退出后若仍有 `>=2` 个 readonly verifier / auditor units，必须启动 Verifier / Auditor Wave 或记录 downshift。

role-only checklist、同会话角色扮演、reviewer persona、空 evidence、重复 id 或 partial spawn status 不能算真实 agent evidence；真实 delegation evidence 需要 `runtime_agent_id` 或 `spawn_call_id`。host 不支持真实 delegation 时输出 `host_capability_required`，不得伪装成 lite agent evidence。

旧入口必须与 `wuyong-habit + profile=lite` 在 normalized planner JSON 上等价；允许不同的字段只有 `requested_skill`、`activation_source`、`legacy_alias_used` 和 compatibility warning。

最低自检：

```bash
bash wuyong-task-wizard/internal-modules/wuyong-habit-lite/scripts/self-test.sh
```
