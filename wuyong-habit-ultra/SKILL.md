---
name: wuyong-habit-ultra
description: 兼容入口：严格映射到 canonical wuyong-habit + profile=ultra，保留显式旧 skill 调用。
---

# wuyong-habit-ultra

```yaml
canonical_skill: wuyong-habit
forced_profile: ultra
compatibility_entry: true
```

`wuyong-habit-ultra` 是兼容入口，不维护独立 planner。显式调用 `$wuyong-habit-ultra` 必须先 normalize 为：

```yaml
canonical_habit_skill: wuyong-habit
habit_profile: ultra
requested_skill: wuyong-habit-ultra
activation_source: explicit-skill
legacy_alias_used: true
```

ultra profile 只用于当前 active slice 可进行大型 semantic sharding 的场景，例如全仓 code-map、repository-wide analysis、大型接口/数据流分析、多模块独立审计、大规模测试目录分析或显式 ultra / 超并行 / adaptive agents。baseline target preference 为 8。8 不是无条件硬 floor；缺少足够独立 ready work units 时必须合法 downshift，而不是人为制造无意义 agents。

显式调用 `$wuyong-habit-ultra` 是 strong delegation intent 和 high parallelism planning signal。进入执行前必须先完成 Context Intelligence Preflight、Slice Contract 和授权边界，再 materialize semantic shard / verifier / auditor work units；如果 `no_spawn`、低于 baseline、host 不支持真实 delegation 或不能 refill verifier / auditor units，必须输出 Downshift Record。

执行硬规则：只要当前 active slice 是 executable 且 `$wuyong-habit-ultra` 已被请求，就必须尝试启用真实多 agents。流程是：materialize semantic shard / worker / verifier / auditor work units，计算 dependency-aware waves，调用 canonical `wuyong-habit` planner，并在 host delegation capability 可用时请求 spawn / host-mediated delegation。不能以“任务简单”作为静默单 agent 理由；若无法启动多 agents、低于 baseline、`spawn_decision=no_spawn|planning_required|blocked`、或 agent 退出后不能 refill，必须输出 Downshift Record。

允许降级原因只限于：host capability 不可用或未知、policy gate、dependency chain、path conflict、runtime / rate-limit / CPU / memory capacity、Serial Critical Section、verification bottleneck、contract violation、ready independent work units 不足。降级记录必须包含 host capability、materialized work units、effective target agent count、refill attempt / decision 和 evidence requirement。

进入 execution 后，ultra profile 应尽量维持 8 个或 adaptive target 内的 active agents，直到当前 active slice 的 semantic shard、worker、verifier 和 auditor units 耗尽。agent 完成、关闭、失败或 cleanup 后必须自动计算 refill；如果不能补位，必须输出 host capability、capacity、dependency、conflict 或 serial critical section 的 Downshift Record。

ultra 只能增强当前 active slice 内部并发，不得让不同 Playdown slices 无序并发，不得恢复旧 Supervisor、broker、bridge 或 worktree runtime scheduler。

worker wave、worker close / cleanup、Serial Critical Section entry / exit 和 resume 后必须重新执行 Agent Pool Continuity Gate，并更新 Active Agent Pool Record。Serial Critical Section 退出后若仍有 `>=2` 个 readonly verifier / auditor units，必须 refill 真实 agent pool 或记录 Downshift Record。

Verifier / Auditor Wave 是 ultra profile 的只读复核 wave；串行写入阶段只能短暂存在，退出后不得长期降回单 agent。host 能力未知或不可用时必须输出 `host_capability_required` 和 Downshift Record。

role-only checklist、同会话角色扮演、reviewer persona、空 evidence、重复 id 或 partial spawn status 不能算真实 agent evidence；真实 delegation evidence 需要 `runtime_agent_id` 或 `spawn_call_id`。host 不支持真实 delegation 时输出 `host_capability_required`，不得伪装成 ultra agent evidence。

旧入口必须与 `wuyong-habit + profile=ultra` 在 normalized planner JSON 上等价；允许不同的字段只有 `requested_skill`、`activation_source`、`legacy_alias_used` 和 compatibility warning。

最低自检：

```bash
bash wuyong-habit-ultra/scripts/self-test.sh
```
