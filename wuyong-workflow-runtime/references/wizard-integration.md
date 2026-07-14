# Wizard Integration

`wuyong-workflow-runtime` 是每个 executable wizard route 的 required admission/control engine，也是显式公开 modifier；它不是 public entry 或 menu item，不创建独立 lifecycle。

## Canonical Calls

```text
$wuyong-task-wizard <task>
$wuyong-task-wizard $wuyong-workflow-runtime <task>
$wuyong-task-wizard $wuyong-habit-ultra <task>
$wuyong-task-wizard $wuyong-loop-task <task>
```

direct workflow call 只规范化到 `task-wizard+route_modifier=workflow-runtime`。route template 来自 Instruction Analysis，不使用公开数字菜单。

## Workflow Admission / Control

blank/question/clarification/plan-only 不进入 admission。其余 executable route 在任何 runtime artifact 之前得到：

- `control-only`：healthcheck、单 scope readonly、单文件 bugfix、单源 takeover、publish、普通 task resume；`no-runtime-artifact`。
- `contract-required`：显式 workflow modifier、多来源 takeover、多 deliverable orchestration。
- `full-runtime`：workflow-state resume、bounded loop、需 state/waves/evidence 的 active slice。
- `blocked`：Slice Contract、Path Boundary、Policy Decision、Test Oracle 或 project-local root 缺失。

`workflow_wizard_bridge.py admit-route` 是 deterministic admission source。control-only 不 build route packet、不 compile、不 run-dry；后两种状态只有边界满足才允许 artifact。

## Route Boundaries

- `active_slice_limit: 1`；不同 Playdown slices 不并发。
- foundation code root：`<IMPLEMENTATION_ROOT>/codex_context/wuyong-runtime-foundation/`。
- raw workflow root：`<IMPLEMENTATION_ROOT>/codex_artifact/aiskill-runtime/runs/<run_id>/workflows/<workflow_id>/`。
- foundation 缺失且未授权初始化时返回 `planning_required|blocked`。
- spawn driver 只生成/提交真实 delegation request；host 必须返回可核验 agent evidence。
- worktree adapter 默认 readonly/feature-gated；创建隔离需另行 Policy Decision。
- 只有 active Slice Contract 可用后才启用 route skills；bridge/compiler/orchestrator 都只服务当前 active slice。

## Wizard Route Record

只有 contract-required/full-runtime route packet 可包含：

```yaml
workflow_route:
  route_template:
  route_modifier:
  requested_modifiers:
  normalized_call:
  workflow_control_decision:
  recommended_pattern:
  foundation_status:
  workflow_contract_status:
  safe_to_compile:
  safe_to_delegate:
  provided_inputs:
  branch_inference_status:
  wizard_next_action_record:
  route_packet_path:
  resume_packet_path:
  next_action:
  execution_claim: not_executed
```

route packet 只列路径、命令、policy 和摘要，不嵌入 Slice Contract 长文、prompt、raw result 或 raw evidence；它不是执行/完成证据。

## Habit Handoff

workflow 只能提交 `requested_habit_profile: lite|full|ultra|auto`，`habit_profile_authority: wuyong-habit`。未显式请求 profile 时保持 `auto`，由 canonical habit 依据 materialized work units、风险、容量和验证能力解析；不能默认 full/4，也不能固定 Ultra。

显式 Ultra 由 `$wuyong-habit-ultra` modifier 表达：declared/concurrent/refill target 8，effective 0..8，低于 8 或补位失败必须 Downshift Record。

## v1.1 Delegation Decision Hint

为兼容现有 bridge contract，heading 保留此名称；语义以当前 canonical habit 为准。intent 包含 explicit workflow/profile、多 deliverable 或 materialized units 时输出：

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

- 显式 workflow → `explicit_workflow_intent=true`。
- 显式 full/ultra → strong delegation intent；profile仍由 canonical habit resolve。
- 多 deliverable 倾向 materialize independent units，而非预设 agent 数。
- 无传入 units 时可建议 facts/artifact/integration/verifier 等 generic units，但建议不算 ready。
- 没有真实 delegation 时必须 Downshift；real evidence 需要 `runtime_agent_id` 或 `spawn_call_id`。

## Continuous Agent Refill

explicit workflow/multi-agent/profile/refill intent 应设置 `continuous_refill.enabled=true`、`maintain_until_exhausted=true`、`no_refill_requires_downshift_record=true`。refill target 由 resolved profile 得到 2/4/8；只有 Ultra 的 declared/effective 上界固定为 8/0..8。

worker 完成、cleanup、resume、wave 或 Serial Critical Section 退出后重算。没有 backend 时返回 `host_capability_required`，不 silent single-agent，不用 role-play 补 evidence。

## Main Scenarios

- code-analysis：全仓 map、接口/数据流、多模块独立审计，可 contract-required。
- multi-source takeover：多源事实核验可 contract-required；单源只读 takeover 为 control-only。
- bounded loop / workflow-state resume：full-runtime。
- small bugfix/healthcheck/publish/普通 resume：control-only，不写 runtime artifact。
- explicit workflow modifier：至少 contract-required；缺边界则 blocked。

## Evidence And Completion

confirmed finding、cache、route/resume/checkpoint packet、repair、loop stop 都不是 done。worker/verifier result 必须关联 work unit、finding/evidence id 与 artifact link；冲突必须显式解决。

workflow 最多输出 completion candidate。最终 done 要求 Verification Gate pass、非空 evidence links、无 unresolved conflict/out-of-scope blocker。没有真实 delegation evidence时，不得称 workflow executed。

## Non-Goals

- 不新增菜单、公开 entry 或独立 lifecycle。
- 不恢复 Supervisor/broker/bridge/worktree scheduler、tmux、browser UI、HTTP server。
- 不默认后台、external-agent-driver、网络、自动 agent、自动写入。
- 不让 worker commit/push；write unit仍需 allowed files/no-touch/verification/Policy Gate。
