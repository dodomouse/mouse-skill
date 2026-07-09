# Wizard Integration

`wuyong-workflow-runtime` 是 optional_route_skill，不是 public menu item。

## Route Boundaries

- 只在当前 1-6 菜单选出的 active slice 内按需启用。
- Playdown 保持 active_slice_limit: 1，不允许不同 slices 无序并发。
- route_modifier 可以写 workflow-runtime 或 ultra-workflow。
- selected_menu_branch 仍只能是 1-6。
- optional_route_skills 可以包含 wuyong-workflow-runtime、wuyong-runtime-foundation 和 wuyong-habit-ultra。
- 当前工程 foundation code root 固定为 `<IMPLEMENTATION_ROOT>/codex_context/wuyong-runtime-foundation/`。
- raw workflow artifacts 固定为 `<IMPLEMENTATION_ROOT>/codex_artifact/aiskill-runtime/runs/<run_id>/workflows/<workflow_id>/`。
- 不存在 runtime code root 时：用户已授权初始化则创建；未授权写入 `codex_context` 则输出 planning_required / blocked，不得假装 runner 存在。
- host-mediated 模式下，foundation spawn driver 只生成 prompt packets 和维护 state；真实 subagent delegation 必须由当前 Codex host 执行并产生 agent evidence。
- v0.3 workflow route 使用 `wuyong-workflow-runtime/scripts/workflow_orchestrator.py`，但只能在 active Slice Contract 已存在后启用。
- v0.4 workflow route 可先调用 `wuyong-workflow-runtime/scripts/workflow_pattern_compiler.py`，从 active Slice Contract / generic refs / 外部 work_units 生成 Workflow Runtime Contract。
- v0.5 workflow route 在 worker result 摄取后生成 finding index、evidence ledger 和 conflict matrix；wizard closeout 应显示 `finding_summary`、evidence ledger link 和 conflict status。
- v0.6 workflow route 可调用 `export-host-delegation-packet`、`export-result-intake-manifest`、`status` 和 `next-action`，让当前 Codex host 明确 pending worker / verifier、result 放置路径、ingest 命令、finding gate 和 Verification Gate 等待状态。
- v0.6.1 workflow route 同时生成 `host_delegation_packet.md` 和 `result_intake_manifest.md`，供 wizard / human 审查；Markdown 只包含 paths、commands 和 policy，不粘贴 prompt 全文、raw worker output 或 raw evidence。
- v0.7 workflow route 可先调用 `compile-ref-matrix-analysis`，从 active Slice Contract 和 generic refs 生成 readonly ref matrix contract，再 `build-ref-matrix`、`run-dry` 或导出 host delegation packet。worktree adapter 只做 read-only plan；创建 worktree 仍需要单独 Policy Decision。
- v0.8 workflow route 可对 `loop-until-done-skeleton` contract 调用 `initialize-loop`、`plan-next-iteration`、`export-loop-delegation`、`ingest-loop-result`、`evaluate-loop-iteration`、`loop-status` 和 `synthesize-loop`。wizard 应显示 loop status、latest decision、pending result paths、loop summary link 和 Verification Gate 等待状态。
- v0.9 workflow route 可调用 `build-artifact-index`、`audit-workflow`、`export-resume-packet`、`repair-workflow-state` 和 `export-checkpoint-summary`，用于长任务、loop、多 worker / verifier 和多 artifact 场景的恢复与审计。wizard 应显示 artifact index link、audit status、resume readiness、recommended command 和 checkpoint summary link。
- v1.0 workflow route 可调用 `wuyong-workflow-runtime/scripts/workflow_wizard_bridge.py` 生成 wizard route UX：`classify-route`、`recommend-pattern`、`build-wizard-route-packet`、`compile-from-wizard` 和 `resume-from-wizard`。bridge 只推荐、编译、run-dry 或 resume，不执行 workflow，不启动 agents，不初始化 foundation，除非用户明确授权并通过单独 gate。
- v1.0.1 stabilization：`compile-from-wizard --run-dry` 先 preflight foundation code root；缺失时返回 `planning_required` 和 `foundation_code_root_missing`，不调用 run-dry、不自动初始化 foundation。`build-wizard-route-packet` 可记录 provided refs / work_units / max_iterations 路径摘要，生成更准确 compiler command，但不嵌入 refs 或 work_units 原文。`branch_inference_status` 说明 `selected_menu_branch` 是 explicit、由 task_kind 推断，还是 unknown fallback 到 6；fallback 到 6 不代表自动 takeover 执行。
- v1.0 final hardening：route packet / workflow contract 输出默认必须在 runtime artifact root 下；显式 override 仍不能写 `codex_context`、`.git`、skill source 或 repo source paths。route id 使用 slice、pattern、route、menu branch、branch inference、provided inputs 和 intent flags 的输入哈希，避免不同输入覆盖。`wizard_next_action_record` 是 wizard-facing 稳定字段，所有 bridge command 都应输出，且 `executes_workflow=false`、`spawns_agents=false`。compiler / orchestrator / bridge metadata 和 CLI 由 selftest 与 release readiness 一起检查。
- v1.1 forced wizard workflow mode：普通 task-wizard instruction-analysis route 默认进入 `managed-auto-readonly` 准备态，并记录 `workflow_auto_authorization_source=wizard-forced-workflow-runtime`、`auto_background_runtime=false`、`auto_agent_execution=false`。它强制生成 workflow control / route packet / compile 或 run-dry 准备建议，但不默认后台、不默认真实 agent、不默认越权写入。
- v1.1 `prepare-auto-workflow` 只负责 classify / recommend / compile / run-dry 并输出 auto workflow packet；`start-auto-workflow` 可调用 `auto-run` 或 `start-background-runtime`。没有真实 auto agent backend 时必须返回 `auto_agent_driver_required` / `host_capability_required`，不得返回 completed。
- v1.1 background runtime 只允许 project-local `workflowd.py`，状态写入 artifact root；它不是旧 Supervisor / broker / bridge，不提供 HTTP server、browser UI、tmux worker pool 或 OS-level uncontrolled worker control plane。
- v1.1 Delegation Decision integration：显式 `wuyong-workflow-runtime` 是 strong workflow route intent；显式 `wuyong-habit-full` / `wuyong-habit-ultra` 是 strong delegation intent。bridge 必须输出 `delegation_decision_hint`，并在多 deliverable 或 expected deliverables >= 2 时输出 `suggested_work_units` 和 `silent_no_spawn_allowed=false`。
- v1.2 Continuous Agent Refill integration：显式 `wuyong-workflow-runtime`、multi-agent、full / ultra 或自动补位 intent 必须输出 `continuous_refill.enabled=true`、`maintain_until_exhausted=true`、`baseline_refill_target=8` 和 `no_refill_requires_downshift_record=true`。host delegation packet 必须保留 remaining work units、next refill action 和 refill behavior；没有真实 host delegation 时输出 Downshift Record，不得静默 single-agent。
- wizard 不要求用户记住 compiler 名称；compiler 只是 optional route 内部工具。
- wizard 不要求用户记住 bridge 名称；bridge 只是 active slice 内的 optional route helper。
- compiler route 仍只能服务当前 active slice，不能跨 Playdown slices 并发。
- `run-dry` / `plan` 可以在 delegation 前运行；实际 worker 执行仍是 host-mediated 和 evidence-gated。
- 没有真实 delegation evidence 时，不能声称 workflow 已执行或 completed。

## Main Scenarios

- 3. 分析代码：全仓 code-map、接口 / 数据流全局分析、多模块独立审计。
- Commit / branch / ref analysis 仍从第 3 项“分析代码”进入；没有真实 worker evidence 时只能显示 planned / host_delegation_required / unverified。
- 5. 开发大项目 / 长任务：当前 active slice 已经被拆出且用户明确要求 workflow / ultra / 动态工作流。
- 6. 承接已有任务：只读接管和事实重建阶段可以使用 workflow runtime 做多源核验，但不得自动继续写代码。

## Evidence Rule

没有真实 delegation evidence 时，不得声称 workflow 已执行。此时 workflow activation status 必须是 partial 或 blocked。

显式 auto workflow mode 不降低 evidence 要求。没有可用真实 auto agent driver 时，状态必须是 `auto_agent_driver_required` 或 `host_capability_required`；同会话 role-play、清单输出、route packet、resume packet、checkpoint summary 或 cache result 都不能作为 worker / verifier evidence。

confirmed finding 不等于 workflow done。workflow done 仍需要 finding gate `ready_for_verification`、Verification Gate pass 且 evidence_links 非空，并且没有 unresolved conflict、out_of_scope finding 或 high/critical insufficient evidence。

loop stop 不等于 workflow done。loop planner 只生成 iteration ledger、host delegation packet、result intake、evaluation 和 loop summary；它不自动执行 shell / test / fix、不启动 agents、不创建 worktree、不启用 external-agent-driver。

resume packet 不等于 workflow executed，也不等于 workflow done。safe repair 只能恢复已有 artifact 的 state path reference，不得伪造 evidence、worker / verifier result、runtime_agent_id、spawn_call_id 或 Verification Gate evidence。checkpoint summary 只是 context-safe 交接摘要，不替代 Verification Gate。recovered state 不等于 verified state。

wizard route packet 不等于 evidence，也不等于 workflow executed。`wizard_workflow_route_packet.md` 只能列 route recommendation、pattern、next action、commands 和 artifact paths，不得粘贴 Slice Contract 长文、prompt、raw result 或 raw evidence。

## v1.0 Wizard Route Record

wizard-facing route record 可包含：

```yaml
workflow_route:
  route_recommendation:
  route_modifier:
  optional_route_skills:
  recommended_pattern:
  branch_inference_status:
  foundation_status:
  workflow_contract_status:
  safe_to_compile:
  safe_to_delegate:
  provided_inputs:
  wizard_next_action_record:
  route_packet_path:
  route_packet_md_path:
  resume_packet_path:
  next_action:
  execution_claim: not_executed
```

`selected_menu_branch` 仍只能是 1-6。`workflow-runtime` 和 `ultra-workflow` 只是 route_modifier，不是 public menu item。

## v1.1 Delegation Decision Hint

当 intent 中包含 `explicit_skill_calls`、`user_requested_habit_full`、`user_requested_habit_ultra`、`user_requested_workflow_runtime`、`multi_deliverable_task`、`expected_deliverables` 或 `materialized_work_units` 时，bridge 输出必须包含：

```yaml
delegation_decision_hint:
  explicit_delegation_intent:
  explicit_workflow_intent:
  continuous_refill_required:
  requested_habit_profile:
  should_materialize_work_units:
  silent_no_spawn_allowed:
  no_refill_requires_downshift_record:
suggested_work_units:
continuous_refill:
no_spawn_requires_downshift_record:
```

规则：

- `explicit_skill_calls` 包含 `wuyong-workflow-runtime` 时，`explicit_workflow_intent=true`。
- `explicit_skill_calls` 包含 `wuyong-habit-full` / `wuyong-habit-ultra` 时，`explicit_delegation_intent=true`，profile 分别 normalize 为 full / ultra。
- `multi_deliverable_task=true` 或 `expected_deliverables` 至少 2 个时，route recommendation 应倾向 `use-workflow`，并设置 `should_materialize_work_units=true`。
- 文档 + 图 + verification 类型任务推荐 `fan-out-and-synthesize`；显式 verification / verifier intent 可推荐 `adversarial-verification`。
- 如果没有传入 `materialized_work_units`，bridge 应生成 facts worker、artifact worker、integration worker、verifier worker 等 generic suggested work units。
- explicit delegation / workflow intent 下若没有真实 delegation，wizard 必须输出 Delegation Downshift Record；role-only checklist 不能算 evidence，真实 worker evidence 需要 `runtime_agent_id` 或 `spawn_call_id`。

## Non-Goals

- 不新增第 7 个菜单项。
- 不恢复 Supervisor / broker / bridge / worktree runtime scheduler。
- 不提供 tmux、browser、HTTP server 或 OS worker control plane。
- 不默认启用 external-agent-driver。
- 不让 workflow-runtime 或 runtime-foundation 变成 public menu item。
- 不让 worker commit / push；写任务即使在 `managed-auto-within-contract` 也必须经过 allowed_files、no_touch、verification_command、Policy Decision 和 Verification Gate。
