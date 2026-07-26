# Workflow Runtime Contract

Workflow Runtime Contract 是当前 active slice 内、经过 `Workflow Admission / Control` 后的动态工作流协议。它不是跨 slice scheduler，不替代 task-wizard、Slice Contract 或 Verification Gate；`control-only` admission 不创建本 contract。

## Required Fields

```yaml
workflow_id:
source_task_id:
source_run_id:
slice_id:
primary_goal:
primary_output:
allowed_reads: []
allowed_writes: []
allowed_files: []
no_touch: []
max_change_budget:
verification_command:
done_when:
stop_when:
runtime_mode: dynamic_workflow
workflow_control_decision: contract-required | full-runtime
admission_before_artifact: true
workflow_execution_mode: manual | managed-auto-readonly | managed-auto-within-contract | managed-auto-gated
workflow_auto_authorization_source: explicit-workflow-skill | legacy-direct-call-normalized-to-route-modifier | route_modifier-workflow-runtime | explicit-user-confirmation
auto_background_runtime: false
auto_agent_execution: false
auto_write_policy: blocked | within-contract-gated | explicit-confirmation-required
auto_commit_policy: forbidden
auto_push_policy: forbidden
foundation_skill: wuyong-runtime-foundation
foundation_components:
  - runtime-core
  - spawn-driver
  - agent-result-cache
  - runner-primitives
pattern:
workflow_pattern_status: planned | skeleton_planned | planning_required | blocked
pattern_plan:
  primitive_sequence: []
  skeleton_only: false
  automatic_loop_execution:
execution_plan_status: allowed | blocked | planning_required
delegation_decision: real_delegation | single_agent_fallback | blocked
real_parallel_required: false
materialized_ready_work_unit_count:
work_units: []
serialization_waves: []
verifier_waves: []
finding_verification_policy:
evidence_ledger_required: true
conflict_matrix_required: true
finding_dedupe_policy:
ref_matrix_analysis:
synthesis_strategy:
evidence_schema:
artifact_policy:
verification_gate:
completion_candidate: completed | partial | blocked | unverified | out_of_scope
completion_authority: Verification Gate
```

`real_parallel_required=true` 是真实并行证据合同，不是“至少委派一次”。满足时必须有：

- 至少两个不同 `assignment_id` 和两个不同 `runtime_agent_id|spawn_call_id`；
- 对应 work units 没有直接或传递依赖；
- `owned_paths` 无重叠且无共享可变写状态；
- 可信 `started_at` / `ended_at` 证明至少一对正时长执行区间重叠。

单个 assignment、同一 runtime thread 串行复用、只生成 delegation packet，或两次没有
时间重叠的委派均不能满足。

```yaml
minimum_assignment_count: 2
minimum_runtime_identity_count: 2
owned_paths_disjoint: true
dependency_independent: true
execution_time_overlap: true
single_agent_is_not_real_parallel: true
```

## Work Unit Fields

```yaml
work_unit_id:
role:
scope:
allowed_paths: []
no_touch: []
depends_on: []
risk_level:
expected_output:
verification_hint:
fresh_context_policy:
status:
```

## Evidence Schema

Agent evidence must include:

- runtime_agent_id or spawn_call_id
- work_unit_id
- role
- scope
- status
- one-line result
- evidence links or artifact links

Role-only plans, same-session role play, empty evidence, duplicate ids, raw transcripts, or unlinked claims are not valid evidence.

没有真实 subagent 能力时不伪造上述 Agent evidence；workflow 记录 `single_agent_fallback`，由当前 owner 串行执行 work units，并用真实命令与 artifact links 形成普通执行证据。只有 `real_parallel_required=true` 才因无法形成或证明至少两个独立、无冲突且区间重叠的真实 assignments 而阻断。

## Artifact Policy

- Markdown context may contain summaries, manifests and artifact links only.
- Raw logs, raw terminal output, raw worker transcript, JSON dump, screenshots and binary evidence must go to `<IMPLEMENTATION_ROOT>/codex_artifact/aiskill-runtime/`.
- Workflow-specific artifacts may go to `<IMPLEMENTATION_ROOT>/codex_artifact/aiskill-runtime/runs/<run_id>/workflows/<workflow_id>/`.
- v1.1 workflowd state, PID, lock and driver policy files go under `<IMPLEMENTATION_ROOT>/codex_artifact/aiskill-runtime/workflowd/`.
- Raw evidence must not be written into `<IMPLEMENTATION_ROOT>/codex_context/wuyong-runtime-foundation/` or any Markdown-only context.
- High-risk content must keep recall/artifact links and cannot be replaced by ordinary summaries.

## Workflow State

v0.3 workflow state 至少包含：

- workflow_id
- run_id
- slice_id
- runtime_root
- workflow_root
- contract_path
- status
- work_units
- worker_prompts
- worker_results
- verifier_prompts
- verifier_results
- verifier_targets_path
- finding_index_path
- evidence_ledger_path
- conflict_matrix_path
- host_delegation_packet_path
- host_delegation_packet_md_path
- result_intake_manifest_path
- result_intake_manifest_md_path
- ref_matrix_path
- ref_matrix_md_path
- ref_matrix_analysis_status
- ref_worktree_plan_path
- ref_worktree_plan_md_path
- worktree_plan_status
- ref_cache_manifest_path
- ref_cache_manifest_md_path
- ref_history_synthesis_path
- ref_history_synthesis_md_path
- loop_policy
- loop_state_path
- loop_status
- loop_current_iteration
- loop_next_action
- loop_summary_path
- loop_summary_md_path
- artifact_index_path
- artifact_index_md_path
- workflow_audit_path
- workflow_audit_md_path
- resume_packet_path
- resume_packet_md_path
- checkpoint_summary_path
- checkpoint_summary_md_path
- audit_status
- resume_readiness
- finding_gate_path
- finding_gate_status
- primitive_plans
- synthesis_path
- closeout_path
- completion_decision
- evidence_summary
- unresolved_conflicts
- created_at
- updated_at
- pattern
- workflow_pattern_status
- skeleton_only
- automatic_loop_execution
- primitive_sequence
- pattern_plan_path

状态包括 `validated`、`planned`、`worker_wave_ready`、`worker_results_partial`、`worker_results_collected`、`verifier_wave_ready`、`verifier_results_partial`、`verifier_results_collected`、`synthesized`、`closed_done`、`closed_partial`、`closed_blocked`、`closed_unverified` 和 `closed_out_of_scope`。

## Finding-Level Artifacts

v0.5 / v0.6 workflow state 可生成以下 context-safe artifact：

- `finding_index.json`：按 `finding_id` 建索引，包含 normalized finding、dedupe groups、out_of_scope findings 和 insufficient_evidence findings。
- `evidence_ledger.json`：登记 worker / verifier / verification 的 artifact link 或 source ref，所有 item 固定 `raw_payload_in_context=false`，raw evidence policy 固定 `artifact-root-only`。
- `conflict_matrix.json`：登记 verifier 对 finding 的 `conflict`、`false_positive`、`insufficient_evidence`、`blocked` 和 `out_of_scope` 结果。
- `host_delegation_packet.json` / `host_delegation_packet.md`：登记 pending worker / verifier prompt path、result schema、ingest command、next_action 和 host policy。Markdown 是 context-safe summary，不粘贴 prompt 全文或 raw output。它不代表 workflow 已执行。
- `result_intake_manifest.json` / `result_intake_manifest.md`：登记 worker / verifier result incoming 目录、必填字段、允许 status 和 ingest 命令。Markdown 只列 path、fields、commands 和 policy。
- `finding_gate.json`：登记 `finding_gate_status`、是否 `ready_for_verification` 和阻塞原因。
- `ref_matrix.json` / `ref_matrix.md`：登记 ref_id、ref、label、work_unit_id、expected result path 和 cache key；Markdown 不粘贴 raw git output 或 raw worker output。
- `ref_worktree_plan.json` / `ref_worktree_plan.md`：登记 foundation read-only worktree plan；只做 plan，不创建 worktree。
- `ref_cache_manifest.json` / `ref_cache_manifest.md`：登记 ref cache key、lookup status 和 next action；cache result 只是 evidence input。
- `ref_history_synthesis.json` / `ref_history_synthesis.md`：登记 ref timeline、risk / coverage gap counts、evidence ledger link 和 conflict status；不粘贴 raw worker result 或 raw git output。

confirmed finding 只代表 finding-level confirmed，不代表 workflow done。workflow done 仍需要 finding gate ready 和 Verification Gate evidence。

## Pattern Compiler Fields

v0.4 contract 可以由 `scripts/workflow_pattern_compiler.py` 生成。compiler 只生成 contract，不执行 workflow、不 spawn agent、不读取 raw evidence。

- `pattern` 必须是支持的 workflow pattern。
- `foundation_components` 至少包含 `runtime-core`、`spawn-driver`、`agent-result-cache`、`runner-primitives`；commit / branch scan pattern 可额外包含 `worktree-adapter`。
- `pattern_plan.primitive_sequence` 必须只使用 `wuyong-runtime-foundation` 的固定 runner primitives。
- `loop-until-done-skeleton` 必须带 `skeleton_only=true`、`automatic_loop_execution=false`，并在 v0.8 输出 `loop_policy` 供 host-mediated loop planner 使用；它仍不自动执行 shell / test / fix。
- `diagnose-fix-verify-skeleton` 必须带 `skeleton_only=true`、`automatic_loop_execution=false`，只表示 planning skeleton。
- `completion_decision` 初始必须是 `unverified`；没有真实 delegation evidence 和 Verification Gate 证据时不得声明 workflow executed / completed。

## v0.5 / v0.6 Contract Fields

- `finding_verification_policy`：例如 `all-findings`、`high-risk-only` 或 `medium-risk-low-confidence-or-missing-evidence`。
- `evidence_ledger_required=true`：要求 orchestrator 生成 evidence ledger。
- `conflict_matrix_required=true`：要求 orchestrator 生成 conflict matrix。
- `finding_dedupe_policy`：声明 dedupe key 生成策略；worker 可提供 key，缺失时由 orchestrator 生成。v0.6 默认 `mode=cross-work-unit`、`include_work_unit_id=false`、`normalize_title=true`、`normalize_summary=true`；只有 contract 显式设置 `include_work_unit_id=true` 时才把 `work_unit_id` 纳入 key 材料。
- `worktree_decision_deferred=true`：commit / branch scan contract 只表达 readonly analysis intent，是否使用 worktree adapter 由后续 route/gate 决定。

## v0.7 Ref Matrix Contract Fields

`compile-ref-matrix-analysis` 生成的 contract 包含：

```json
"ref_matrix_analysis": {
  "enabled": true,
  "repo_identity": "generic-project",
  "refs": [],
  "ref_matrix_required": true,
  "history_synthesis_required": true,
  "readonly": true,
  "creates_worktree": false,
  "worktree_decision_deferred": true
}
```

每个 readonly ref work_unit 还包含 `source_ref`、`ref_id`、`ref_label`、`commit_sha`、`parent_ref`、`path_filters` 和 `cache_key_material`。workflow-runtime 只编译和编排 artifacts；git/worktree 行为仍通过 foundation CLI 和 policy gate 处理。

## v0.8 Loop Policy / State Fields

loop contract 可包含：

```json
"loop_policy": {
  "enabled": true,
  "pattern": "loop-until-done-skeleton",
  "max_iterations": 3,
  "current_iteration": 0,
  "stop_when": "",
  "done_when": "",
  "required_verification": "",
  "automatic_execution": false,
  "host_mediated_only": true,
  "requires_human_review_between_iterations": true,
  "verification_gate_required_for_done": true
}
```

workflow state 可记录：

- `loop_policy`
- `loop_state_path`
- `loop_status`
- `loop_summary_path`
- `loop_summary_md_path`

orchestrator 可生成：

- `loop_state.json` / `loop_state.md`
- `loop/<iteration_id>/iteration_plan.json` / `.md`
- `loop/<iteration_id>/loop_delegation_packet.json` / `.md`
- `loop/<iteration_id>/results/<work_unit_id>.json`
- `loop/<iteration_id>/iteration_finding_index.json`
- `loop/<iteration_id>/iteration_evidence_ledger.json`
- `loop/<iteration_id>/iteration_conflict_matrix.json`
- `loop/<iteration_id>/iteration_evaluation.json` / `.md`
- `loop_summary.json` / `loop_summary.md`

所有 Markdown 都必须是 context-safe summary，只列 paths、counts、decisions、commands 和 policy，不粘贴 raw loop result、raw shell/test output 或 raw evidence。loop stop 不等于 workflow done；done 仍必须由 finding gate 和 Verification Gate evidence 决定。

## v0.9 State Integrity / Resume Artifacts

v0.9 orchestrator 可生成：

- `artifact_index.json` / `artifact_index.md`：扫描 workflow root 下已知 artifacts，记录 kind、path、relative_path、size、sha256、context_safe 和 raw_payload。Markdown 只列 metadata，不粘贴 raw JSON、raw result、raw evidence 或 logs。
- `workflow_audit.json` / `workflow_audit.md`：检查 workflow state 引用、missing artifacts、raw context violations、`verified_completion=true`、external-agent-driver、worker commit / push、closeout without Verification Gate evidence 和 resume readiness。
- `resume_packet.json` / `resume_packet.md`：给 wizard / Codex host / human 的 context-safe 继续执行包，只列 next action、recommended command、pending result paths 和 artifact links；它不执行 workflow、不恢复 evidence、不代表 done。
- `workflow_repair_plan`：`repair-workflow-state --mode dry-run|apply` 的输出，只修复已有 artifact 对应的 state path refs；不得伪造 worker / verifier result、runtime_agent_id、spawn_call_id、evidence link、Verification Gate evidence 或 closeout decision。
- `checkpoint_summary.json` / `checkpoint_summary.md`：长任务交接摘要，只列 status、pattern、counts、finding summary、conflict count、loop/ref status、next action、artifact index link 和 resume packet link。

recovered state 不等于 verified state。resume packet、safe repair、checkpoint summary 和 cache result 都不能替代 Verification Gate。

## v1.0 Wizard Route UX Artifacts

v1.0 bridge 生成 wizard-facing route artifacts：

- `wizard_workflow_route_packet.json` / `wizard_workflow_route_packet.md`：记录 route decision、pattern recommendation、foundation status、safe_to_compile、safe_to_delegate、recommended commands 和 artifact paths。
- `compile-from-wizard` 输出的 Workflow Runtime Contract：与 pattern compiler 生成的 contract 一致，可交给 `validate-contract` / `plan` / `run-dry`。
- `resume-from-wizard` 输出的 wizard resume summary：引用 `workflow_audit`、`resume_packet` 和 `next-action`，只用于继续执行提示。

route packet 至少包含：

```json
{
  "status": "wizard_workflow_route_packet_ready",
  "route_id": "...",
  "slice_id": "...",
  "route_template": "code-analysis",
  "route_modifier": "workflow-runtime",
  "requested_modifiers": ["wuyong-workflow-runtime"],
  "normalized_call": "$wuyong-task-wizard $wuyong-workflow-runtime <task>",
  "workflow_control_decision": "contract-required",
  "route_recommendation": "use-workflow",
  "recommended_pattern": "...",
  "foundation_status": "available",
  "workflow_contract_status": "compile_ready",
  "safe_to_compile": true,
  "safe_to_delegate": false,
  "next_action": "...",
  "execution_claim": "not_executed",
  "raw_evidence_policy": "artifact-root-only"
}
```

route template 来自 Instruction Analysis，不使用公开数字菜单。wizard route packet、resume packet、checkpoint summary、cache result 和 loop stop 都不替代 Verification Gate；没有真实 delegation evidence 时不得声明 workflow executed / completed。Markdown 版本只列 paths、commands 和 policy，不粘贴 prompt、raw result 或 raw evidence。

## v1.1 Auto Workflow Fields

只有 admission 为 `contract-required|full-runtime` 并实际生成 contract 时，`workflow_execution_mode` 才可默认 `managed-auto-readonly`；普通 control-only route 保持 `no-runtime-artifact`。写任务仍必须停在 policy / boundary gate；只有用户额外明确允许 within-contract 自动写时，contract 才能进入 `managed-auto-within-contract`。

`managed-auto-readonly` 只允许自动推进 read-only work_units、verifier prompts、ref matrix workers 和 loop iteration workers。没有真实 host auto agent driver 时，必须返回 `auto_agent_driver_required` / `host_capability_required`，不得伪造 `runtime_agent_id`、`spawn_call_id`、result JSON 或 evidence links。

`managed-auto-within-contract` 只表示用户授权在 contract 内尝试自动写；每个写任务仍必须同时满足 `allowed_files`、`no_touch`、`verification_command`、Policy Decision、allowed path package review 和 Verification Gate。`auto_commit_policy` 与 `auto_push_policy` 始终必须是 `forbidden`。

`external-agent-driver-gated` 默认 blocked_by_default。启用外部 agent driver 需要单独 explicit policy decision 和用户确认；workflow auto mode 本身不能默认打开 external-agent-driver、网络、HTTP server、browser UI、tmux worker pool 或旧 Supervisor / broker / bridge。

route packet、resume packet、checkpoint summary、cache result、confirmed finding 和 loop stop 都不能替代 Verification Gate。workflow done 仍需要 Verification Gate pass、非空 evidence links 和 unresolved conflict 清零。
