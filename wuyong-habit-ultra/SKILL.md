---
name: wuyong-habit-ultra
description: 公开可发现的 ultra modifier：归一化到 canonical wuyong-habit + profile=ultra，并显式保持 8-agent 声明目标、降档记录与持续补位。
---

# wuyong-habit-ultra

`wuyong-habit-ultra` 是公开可发现的执行强度 modifier，不是降级别名，也不创建独立 lifecycle。唯一任务生命周期仍由 `wuyong-task-wizard` 管理；推荐调用：

```text
$wuyong-task-wizard $wuyong-habit-ultra <task>
```

直接调用 `$wuyong-habit-ultra` 仅做兼容归一化：

```yaml
canonical_skill: wuyong-habit
forced_profile: ultra
compatibility_entry: true
canonical_normalization: wuyong-habit + profile=ultra
habit_profile_authority: wuyong-habit
```

## 固定 8-agent 合同

```yaml
declared_target_agent_count: 8
baseline_target_agents: 8
concurrent_target_agent_count: 8
refill_target_agent_count: 8
effective_target_agent_count: 0..8
adaptive_concurrency: true
static_agent_cap_enabled: false
mode_hard_ceiling: 8
baseline_is_preference_not_hard_floor: true
cleanup_previous_slice_agents_before_spawn: true
```

8 是必须显式表达的 declared / concurrent / refill target，也是 baseline target preference。实际 effective 数量只能由当前 active slice 已物化的独立 work units、宿主容量、依赖、路径冲突、风险与验证容量收窄；不得为了凑数制造无意义 agent。

## 执行硬规则

- 显式 ultra 是 strong delegation intent。完成 Context Budget、Context Compression、Slice Contract、Policy Decision 与授权边界后，必须按 semantic sharding 物化 worker / verifier / auditor units，并请求真实 delegation。
- 真实启动统一交给 `wuyong-runtime-foundation.spawn-driver`；本 modifier 不维护 planner、runner 或 profile authority。
- Continuous Agent Refill / continuous refill 按 slot 事件驱动：任一 agent 完成、关闭、失败或 cleanup 进入终态时立即重算并补位，不等待其余 cohort 或 wave 结束。
- 只要仍有 ready independent work units、active 数低于 effective target 且不存在允许降档原因，就必须把 active pool 补回 effective target；优先 `followup_task` 复用已结束的 idle agent thread，复用不可用时 fallback 到 `spawn_agent`。
- 每次 refill 派发必须有唯一 `assignment_id`；`runtime_agent_id` 可串行复用，但同一线程不得同时承载两个 inflight assignments，active/inflight work units 必须继续参与 conflict/dependency gate。
- 宿主支持模型路由时，复杂协调、集成和验证优先 `gpt-5.6`，轻量只读扫描可用 `gpt-5.6-terra`；模型路由不可用或延迟不得成为 refill barrier。
- ultra 只增强当前 active slice 内并发，不让不同 Playdown slices 无序并发，不恢复 Supervisor、broker、bridge、tmux、browser UI 或旧 worktree scheduler。
- role-only checklist、同会话角色扮演、重复 id、空 evidence 或 partial spawn 不是 `agent_evidence`。真实 evidence 必须含唯一 `runtime_agent_id` 或 `spawn_call_id`。
- 缺失 floor agents 的运行不得写成 satisfied；同时不得把 declared target 误写成无条件物理硬 floor。应报告实际 effective 数量与证据。
- execution、resume、resume-preflight、re-entry 与 takeover 阶段启用 fail-closed Full Load Gate：受信宿主 capacity snapshot 必须与 planner runtime capacity 完全一致，live assignments 必须绑定当前 task/run/slice/Slice Contract/lease、唯一 assignment/runtime/work unit、唯一 dispatch ACK、checkpoint nonce 和单调递增 inventory watermark。普通有效 deficit 才允许补位；identity/inventory 无效时禁止继续派发，未解析 `stale` 只允许 cleanup/reattach。低于 `effective_target_agent_count`、checkpoint 重放或 terminal→replacement ACK→更新后 inventory 链未闭合时，状态只能是 `refill_pending|stale_checkpoint|host_capacity_mismatch|ownership_unverified|refill_chain_unverified|host_capability_required|live_pool_unverified`，并阻断非允许动作。
- “端到端满载”只允许表述为 `host-observable scheduling checkpoints within effective target`。本仓库不包含真实 Codex host observer；宿主 connector 缺失时必须 fail closed。没有宿主原子 terminal→dispatch 或 hot standby 证明时，`physical_always_full_guaranteed=false`；不得承诺物理时间上绝无瞬时空槽。

## 允许降级原因与补位

只允许因 host capability、policy、dependency chain、path conflict、runtime / rate-limit / CPU / memory capacity、Serial Critical Section、verification bottleneck、contract violation 或 ready independent work units 不足而降档。任何低于 8、`no_spawn` 或补位失败都必须输出 Downshift Record：

```yaml
downshift_record:
  from_target: 8
  to_target:
  reasons:
  host_delegation_capability:
  materialized_ready_work_units:
  refill_attempted:
  refill_decision:
  evidence_requirement: runtime_agent_id | spawn_call_id
```

宿主不能真实 delegation 时标记 `host_capability_required` 与 partial / blocked，不得用角色扮演补齐数量。完成权仍属于 Verification Gate。

## 按需读取与验证

详细 profile、并发、cleanup、Agent Pool Continuity Gate 与 Spawn Driver Integration 只读取 canonical `wuyong-task-wizard/internal-modules/wuyong-habit/MODULE.md`。版本历史与架构叙事统一见 `../README.md` 与 `../WUYONG_SKILL_CLUSTER.md`，不在活跃指令中重复。

最低自检：

```bash
bash wuyong-habit-ultra/scripts/self-test.sh
```
