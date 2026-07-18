---
name: wuyong-habit
description: Wizard 内置的唯一 profile authority：统一 lite/full/ultra、真实 delegation、adaptive concurrency、cleanup、refill 与 agent evidence。
---

# wuyong-habit

`wuyong-habit` 是 `wuyong-task-wizard` 内置执行纪律，不是公开菜单或独立任务入口。它是唯一 profile authority / sole profile authority；任何 compatibility skill 只能提交 profile signal，不能复制 planner 或另立 authority。

## Canonical Identity

```yaml
canonical_habit_skill: wuyong-habit
habit_profile_authority: wuyong-habit
habit_profile: lite | full | ultra
requested_skill: wuyong-habit | wuyong-habit-lite | wuyong-habit-full | wuyong-habit-ultra
activation_source: wizard-built-in | explicit-profile-signal | workflow-runtime | inherited
legacy_alias_used: true | false
```

`scripts/habit_concurrency.py` 是 profile resolution、adaptive planning 与 alias equivalence 的确定性执行源：

```yaml
wuyong-habit-lite:  wuyong-habit + profile=lite
wuyong-habit-full:  wuyong-habit + profile=full
wuyong-habit-ultra: wuyong-habit + profile=ultra
```

## Profile Selection

- `lite`：单 slice、小任务、普通 bugfix、局部只读分析；declared / refill baseline target preference = 2。
- `full`：long/playdown、多 slices、实现/验证/集成/closeout；declared / refill baseline target preference = 4。
- `ultra`：显式 ultra 或可 semantic sharding 的仓库级分析、多模块审计；固定表达 declared / concurrent / refill target = 8。

不执行阶段（blank、question、clarification、plan-only、缺 Slice Contract、缺授权、blocked）不得 spawn：

```yaml
execution_plan_status: blocked | planning_required
spawn_decision: no_spawn
spawn_batch_size: 0
effective_target_agent_count: 0
```

## Concurrency Contract

所有 profile 都是 adaptive，2 / 4 / 8 是必须表达的 declared baseline，不是无条件物理硬 floor：

```yaml
adaptive_concurrency: true
static_agent_cap_enabled: false
mode_hard_ceiling_by_profile:
  lite: null
  full: null
  ultra: 8
baseline_is_preference_not_hard_floor: true
cleanup_previous_slice_agents_before_spawn: true
```

```text
effective_target_agent_count =
min(declared_target, materialized_ready_work_units, host_runtime_capacity,
    risk_and_path_capacity, task_ceiling, verification_capacity)
```

显式 full / ultra / workflow 是 strong delegation intent。完成 Context Budget、Context Compression、Slice Contract、Policy Decision 后，必须物化 independent work units；若至少 2 个 ready units 且宿主支持真实 delegation，则必须请求 spawn。不能 spawn、低于 declared target 或使用 `no_spawn` 时必须输出 Downshift Record，不能 silent no_spawn。

### Explicit Full / Ultra Delegation Planning

显式 full/ultra 必须尝试物化 candidate work units并提交真实 delegation；无法物化或启动时保留 downshift 与 host-capability evidence，不能回退为无记录的单 agent。

## Continuous Agent Refill

wizard executable route、显式 full / ultra / workflow 或用户要求尽可能并发时，启用 Continuous Agent Refill：

- active agent 少于 effective target 且仍有 ready independent worker / verifier / auditor units 时，必须 refill。
- refill 以 slot 为单位事件驱动；任一 worker / verifier / auditor 完成、关闭、失败或 cleanup 后立即释放 slot、重扫 ready queue 并补位，不等待同批其他 agent 或 wave barrier。
- ready queue 未空且不存在允许降档原因时，active pool 必须恢复并维持 effective target。优先 `followup_task` 复用已终态且 idle 的 agent thread；线程不可复用时再用 `spawn_agent`，不得向仍在运行的 thread 追加新 work unit。
- 每次 dispatch 使用唯一、宿主可核验的 `assignment_id`；`runtime_agent_id` 只表示可复用线程。ready 与 inflight 分开记账，同一线程不得同时持有两个 inflight assignments。
- resume、wave 边界或 Serial Critical Section 退出后也必须重新计算；模型选择和模型启动延迟不能推迟已可运行的 refill。
- 终态 unit 不得再次入队；冲突写入、依赖未满足与高风险 critical section 必须串行。
- 无法 refill 必须记录 host capability、dependency、conflict、capacity、policy、contract 或 verification bottleneck。
- profile 只在当前 active slice 内并发，不跨 Playdown slices 乱序执行。

Full Load Gate 在 execution、resume、resume-preflight、re-entry 与 takeover 阶段 fail closed：受信 host observer 必须提供与 planner 完全一致的 capacity snapshot，并精确核验当前 task/run/slice/Slice Contract/lease ownership、live assignment/runtime/work unit、唯一 dispatch ACK、checkpoint nonce、单调 inventory watermark 和 terminal→replacement ACK→post-dispatch inventory 链。identity/inventory 无效时禁止继续派发；未解析 `stale` 只允许 cleanup/reattach 与库存刷新。任何 deficit 或证据缺口都禁止非允许动作；已完成 evidence、调用方容量/计数和 driver request 不能代替 live assignment。runtime foundation 不承担真实 Codex host observer；connector 缺失时输出 `host_capability_required`。该保证仅覆盖宿主可观察的调度检查点，物理零空窗需要宿主原子 handoff 或 hot standby，缺失时必须明确不可证明。

宿主暴露模型路由时，复杂协调、integration、synthesis 与 independent verification 优先 `gpt-5.6`；低风险、轻量、只读扫描可选择 `gpt-5.6-terra`。该选择是可用时的 scheduling hint，不改变 work-unit 边界、Verification Gate 或 refill 时序。

## Lifecycle 与 Agent Pool Continuity Gate

每个 task / slice / resume start 必须清理上一段 habit-managed runtime subagents；cleanup gate 为 `satisfied|not_needed` 后才物化新 cohort。上一阶段状态不可复用为本阶段 active evidence。

每个 wave、cleanup、resume 与 Serial Critical Section 前后更新：

```yaml
active_agent_pool:
  continuity_gate_status: satisfied | partial | blocked | host_capability_required | not_required
  runtime_agent_ids:
  spawn_call_ids:
  active_work_unit_ids:
  completed_work_unit_ids:
  stale_agent_ids:
  evidence_links:
```

只有当前 active slice 中唯一 `runtime_agent_id` 或 `spawn_call_id` 且绑定 materialized work unit，才能计入真实 agent evidence。role-only checklist、同会话角色扮演、重复 id、空 evidence、partial spawn 或未核验 summary 都不能增加 agent count。

## Spawn Driver Integration

- canonical habit 负责 profile、work-unit planning、cleanup、refill 与 evidence lifecycle。
- 真实启动只通过 `wuyong-runtime-foundation.spawn-driver`；habit 不实现外部 agent runner。
- event-driven refill 先请求宿主对终态 agent 执行 `followup_task`；只有宿主不支持复用或没有可复用 thread 时才请求新的 `spawn_agent`。
- spawn request 必须携带 Slice Contract 的 allowed paths、no-touch、risk 与 verification hint。
- 写 work unit 需要 host-mediated gate；readonly unit 可按 policy 进入 readonly delegation。
- 宿主不能真实 delegation 时：`spawn_driver_status=host_capability_required`，activation 为 partial / blocked，不得角色扮演。
- worker result 与 agent-result-cache 只是 evidence input；完成权仍属于 Verification Gate。

## Publish Boundary

worker agents 不 commit、不 push。publish 由单一 owner 在 Publish Package Gate、Human Ownership Gate、Change Impact Review 与 Verification Gate 通过后执行；push 需明确授权，force push 禁止。

## 按需读取与验证

详细 route / output contract 由 wizard 与 workflow-runtime 维护。本文件不承载版本历史与架构叙事；统一见 `../../../../README.md` 与 `../../../../WUYONG_SKILL_CLUSTER.md`。

```bash
bash wuyong-task-wizard/internal-modules/wuyong-habit/scripts/self-test.sh
```
