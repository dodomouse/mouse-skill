---
name: wuyong-habit
description: Wizard 内置 canonical habit 执行纪律：统一 lite/full/ultra profiles、兼容旧入口信号，并共享 adaptive concurrency / cleanup / evidence lifecycle。
---

# wuyong-habit

`wuyong-habit` 是 `wuyong-task-wizard` 的内置 canonical habit implementation。它不是公开菜单项，也不是独立任务入口；`wuyong-task-wizard` 仍是唯一公开任务入口。直接出现 `$wuyong-habit`、`$wuyong-habit-full` 或 `$wuyong-habit-ultra` 时，只作为 profile / delegation intent 信号进入 wizard 的 Instruction Analysis 和 Delegation Decision Gate。

三个旧 discoverable skill 继续可被解析，但只作为 compatibility entry / profile signal：

```yaml
wuyong-habit-lite:  wuyong-habit + profile=lite, compatibility signal
wuyong-habit-full:  wuyong-habit + profile=full, compatibility signal
wuyong-habit-ultra: wuyong-habit + profile=ultra, compatibility signal
```

## Canonical Identity

所有 profile 必须使用同一内部数据模型：

```yaml
canonical_habit_skill: wuyong-habit
habit_profile: lite | full | ultra
requested_skill: wuyong-habit | wuyong-habit-lite | wuyong-habit-full | wuyong-habit-ultra
activation_source: wizard-built-in | explicit-profile-signal | playdown-route | workflow-runtime | inherited
legacy_alias_used: true | false
```

`scripts/habit_concurrency.py` 是 canonical profile resolution、adaptive concurrency planning 和 alias equivalence 的执行源。旧 skill 文档不得复制独立 planner 规则。

## Profile Selection

- `lite`：默认单 slice、小任务、普通 bugfix、局部只读分析、健康检查。baseline target preference 为 2。
- `full`：正式 long/playdown execution、多顺序 slices、resume/checkpoint、跨 slice context、实现/验证/集成/closeout。baseline target preference 为 4。
- `ultra`：当前 active slice 可 semantic sharding 的大型 code-map、repository-wide analysis、多模块独立审计或显式 ultra。baseline target preference 为 8。

不执行阶段不启动 agent：blank startup、removed-menu compatibility input、clarification、question、plan、plan-only、planning、只生成 Playdown Pipeline、缺少 Slice Contract、缺少授权边界、`execution_plan_status=blocked`、`execution_plan_status=planning_required`。

此时必须输出：

```yaml
execution_plan_status: allowed | blocked | planning_required
spawn_decision: no_spawn
spawn_batch_size: 0
effective_target_agent_count: 0
```

## Concurrency Contract

2 / 4 / 8 是 baseline / initial target preference，不是无条件硬 floor。所有 profile：

```yaml
adaptive_concurrency: true
mode_hard_ceiling: null
static_agent_cap_enabled: false
```

实际并发由当前 wave 计算：

```text
effective_target_agent_count =
min(materialized_ready_work_unit_count, runtime_capacity, rate_limit_slots, cpu_slots, memory_slots, task_agent_ceiling, verification_capacity)
```

合法 downshift 不得仅因为低于 2 / 4 / 8 而 blocked。downshift 必须说明原因，例如 high-risk serial rule、dependency chain、path conflict、shared mutable DB、runtime capacity、verification bottleneck 或 task ceiling。

### Built-In Wizard Delegation Planning

profile full / ultra 的 baseline 仍是 preference，不是无条件 hard floor；但用户显式调用 `$wuyong-habit`、`$wuyong-habit-full` 或 `$wuyong-habit-ultra` 时，该调用必须作为 built-in habit profile signal 和 strong delegation intent 进入 wizard 的 Delegation Decision Gate。用户显式要求 full / ultra / workflow / dynamic workflow / verifier wave / auditor wave 时，也必须视为强 delegation / workflow 意图。

规则：

- Context Intelligence Preflight、Slice Contract、Policy Decision 和授权边界完成后，才 materialize candidate work units。
- 显式 full / ultra 必须 materialize candidate work units，或输出无法 materialize 的 downshift reasons。
- `no_spawn` 不是默认成功路径；它必须包含 `host_delegation_capability`、`materialized_ready_work_units`、`effective_target_agent_count` 和 `downshift_reasons`。
- 如果 `materialized_ready_work_units >= 2` 且 host 支持真实 delegation，应进入 spawn / host-mediated delegation。
- 如果不能 spawn，状态必须是 partial / blocked / downshift，不能 silent single-agent。
- role-only checklist、同会话角色扮演、空 evidence、重复 id 或 partial spawn status 不能算真实 agent evidence。
- 没有 `runtime_agent_id` 或 `spawn_call_id` 时，不得声称真实 delegation executed。

### Continuous Agent Refill

wizard executable route、显式 `$wuyong-habit-full`、`$wuyong-habit-ultra`、`$wuyong-workflow-runtime`、用户明确要求多 agents / 尽可能并发 / 自动并发执行 / agent 完成后继续启动，或 planner 输入 `continuous_refill=true` 时，当前 active slice 必须启用 Continuous Agent Refill。

规则：

- lite / full / ultra 的 baseline refill target 分别是 2 / 4 / 8；这是当前 active slice 内的 pool target，不跨 Playdown slices 并发。
- wizard 使用 habit 时必须保持 parallel-first：只要仍有 ready independent work units 且 active agent 数低于 effective target，就必须 refill，不能在单个子任务结束后静默退化为单 agent。
- worker wave、worker 完成 / 关闭、cleanup、Serial Critical Section 退出和 resume 后，必须重新计算 refill。
- refill 只消费 canonical ready work unit contract：`work_unit_id`、`scope_key`、`resource_class`、`state=ready`、`depends_on`、`allowed_paths`、`no_touch_paths`、`risk_level` 和 `verification_hint` 必须齐全。
- `completed_work_unit_ids` / `failed_work_unit_ids` 中的终态 units 只能进入 deferred 记录，不能再次进入 refill candidate。
- refill 覆盖 worker、verifier 和 auditor units；`remaining_readonly_verifier_units` 和 `remaining_readonly_auditor_units` 都可触发 refill，不能只补 verifier。
- 只读 auditor / reviewer units 应使用 `resource_class=readonly` 并在 `role` 中保留 `auditor` / `reviewer` 语义，以便并发 refill；`resource_class=review` 保留给 final review / handoff review / release review 等需要串行的审查。
- 若 active agent 数低于 effective target 且仍有可运行 work units，planner 必须输出 `continuous_refill.status=refill_required|refill_ready`、`spawn_decision=spawn` 和 `refill_work_units`。
- 若 active agent 数已经达到 effective target，`target_agent_count_reached` 是正常 hold / not_required 状态，不得误报为 blocked。
- verifier / auditor refill 成功时不得写入 `verification_or_auditor_bottleneck` downshift；只有 host、capacity、dependency、contract 或 critical-section 阻止 refill 时才写 Downshift Record。
- 若无法 refill，必须输出 Downshift Record，说明 host capability、policy、conflict、dependency、capacity、serial critical section 或 contract violation。
- host 不支持真实 delegation 时，状态必须是 `host_capability_required`；不得用同会话 role-play、reviewer persona 或 checklist 冒充 agent evidence。
- 真实 delegation evidence 仍必须包含 `runtime_agent_id` 或 `spawn_call_id`。

## Lifecycle

每个 task / slice / resume start 必须先检查上一段 habit-managed runtime sub-agents，并通过 cleanup gate；cleanup 为 `satisfied` 或 `not_needed` 后，才能 materialize 当前 slice work units、生成 dependency-aware waves，并启动 fresh cohort。

上一 slice 的 agent evidence 不能满足下一 slice activation。只保留 compressed findings、evidence links、artifact links、shared-memory records、integration summary 和 verification summary。

### Agent Pool Continuity Gate

每个 worker wave 前后、worker close / cleanup 后、Serial Critical Section 进入前 / 退出后、resume / re-entry 后，都必须重新执行 Agent Pool Continuity Gate。该 gate 必须生成 Active Agent Pool Record：

```yaml
active_agent_pool:
  continuity_gate_status: satisfied | partial | blocked | host_capability_required | not_required
  trigger: pre_wave | post_wave | post_cleanup | pre_critical_section | post_critical_section | resume | closeout
  runtime_agent_ids:
  spawn_call_ids:
  active_work_unit_ids:
  completed_work_unit_ids:
  closed_agent_ids:
  stale_agent_ids:
  verifier_units_available:
  auditor_units_available:
  evidence_links:
  invalid_evidence_reasons:
```

Continuity Gate 判定：

- `satisfied`：当前 active slice 的每个 active agent 都有唯一 `runtime_agent_id` 或 `spawn_call_id`，并绑定一个 materialized work unit。
- `partial`：有 work units 或 host-mediated packet，但真实 delegation evidence 不完整。
- `host_capability_required`：当前 host 不能提供或不能确认真实 subagent delegation。
- `blocked`：存在 stale agent、重复 id、越界 work unit、冲突写入、未关闭上一 wave agent 或 evidence 缺失。
- `not_required`：plan-only、removed-menu compatibility input、澄清、无 runnable work units 或单 agent 串行执行已由 Downshift Record 解释。

role-only checklist、同会话角色扮演、reviewer persona、空 evidence、重复 id、partial spawn status、未核验 worker summary 都不能增加 `spawned_agent_count`、`current_active_agent_count`，也不能满足 `agent_spawn_status`。

### Serial Critical Section And Refill

Serial Critical Section 是必须由单一 owner 执行的临界阶段，例如集成多个 worker 输出、写共享文件、更新 task state、生成 publish package、准备 commit / push 或最终 synthesis。进入临界区时必须阻断冲突 parallel write units，并记录：

```yaml
serial_critical_section:
  active: true | false
  owner_role:
  protected_paths:
  blocked_parallel_work_units:
  entry_reason:
  exit_condition:
  post_exit_continuity_gate_required: true
```

退出临界区后必须重新执行 Agent Pool Continuity Gate。如果仍有 `>=2` 个 readonly verifier / auditor work units 可物化，必须 refill 真实 agent pool；不能 refill 时必须写 Downshift Record，说明 host capability、policy、conflict、dependency、budget 或 verification bottleneck。

Verifier / Auditor Wave 只能是当前 active slice 内的 readonly wave。它可以收集 independent findings、evidence gaps 和 artifact review，但不能替代 Verification Gate。

Downshift Record：

```yaml
downshift_record:
  downshift_status: none | applied | blocked | host_capability_required
  from_target:
  to_target:
  reasons:
  host_delegation_capability:
  materialized_ready_work_units:
  refill_attempted:
  refill_decision: refill | no_refill | blocked
  verifier_or_auditor_units_remaining:
  evidence_requirement:
```

### Spawn Driver Integration

- wuyong-habit 仍负责 canonical profile resolution、adaptive concurrency planning、cleanup、agent evidence lifecycle。
- wuyong-habit 不直接实现外部 agent 启动。
- 真实 delegation 由 `wuyong-runtime-foundation` 的 spawn driver 负责。
- lite / full / ultra 分别输出 materialized work units、serialization_waves、runnable_now、spawn_batch_size、effective_target_agent_count。
- spawn driver 负责将可运行 work units 转成 spawn requests。
- spawn result 必须包含 runtime_agent_id 或 spawn_call_id。
- agent result cache 负责保存 worker result。
- role-only checklist、空 evidence、重复 id、partial spawn status 不能算 active evidence。
- plan-only、removed-menu compatibility input、澄清问题、blank startup 不 spawn。
- 如果 host 不支持真实 subagent delegation：
  - `spawn_driver_status = host_capability_required`
  - activation status = partial / blocked
  - 不得回退成同会话角色扮演。
- worker wave 启动 / 结束、worker close / cleanup、Serial Critical Section 前后都必须重新检查 Active Agent Pool Record。
- read-only work units 可进入 `auto-host-readonly`。
- write work units 必须进入 `host-mediated-gated`，并有 Policy Decision、allowed_files、no_touch、verification_command。

## Publish Boundary

commit、push、PR 不参与 lite/full/ultra 判定。publish 阶段不得启动新的多 agent implementation cohort。真实 commit/push 必须通过 Publish Gate，由单一 Integration/Publish Owner 执行；worker agents 不 commit、不 push，push 需要独立授权，永远禁止 force push。

## Validation

```bash
bash wuyong-task-wizard/internal-modules/wuyong-habit/scripts/self-test.sh
```
