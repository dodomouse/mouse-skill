# Task Wizard Output

## Current Understanding

- user_request:
- selected_route_source: instruction-analysis / explicit-optional-route / task-context-resume
- route_template:
- selected_menu_branch: not_applicable_menu_removed
- primary_goal:
- primary_output:
- confirmed:
- missing:
- assumptions:
- blocked:

## Instruction Analysis

- route_template: healthcheck / bugfix / code-analysis / small-task / large-playdown / takeover / explicit-optional
- instruction_summary:
- inferred_risks:
- required_route_skills:
  - superpowers
  - wuyong-workflow-runtime
  - wuyong-task-playdown
  - wuyong-habit
  - wuyong-slice-contract
- policy_decision_status:
- workflow_runtime_control: required
- workflow_execution_mode: managed-auto-readonly
- workflow_auto_authorization_source: wizard-forced-workflow-runtime
- auto_background_runtime: false
- auto_agent_execution: false
- built_in_habit_status: required
- default_workflow_playdown_decomposition_gate: required
- default_decomposition_controller: wuyong-workflow-runtime
- default_playdown_controller: wuyong-task-playdown
- default_concurrency_controller: wuyong-habit
- default_multi_agent_rule: spawn_when_host_available_and_ready_independent_work_units_gte_2

## Task Decomposition

- parallel_work_units:
  - work_unit_id:
    scope_key:
    resource_class:
    depends_on:
    allowed_paths:
    no_touch_paths:
    risk_level:
    verification_hint:
- serial_playdown_tasks:
  - task_id:
    reason: dependency / path_conflict / critical_section / policy / verification_bottleneck / user_decision
    playdown_step:
- blocked_or_needs_user_decision:
- default_workflow_playdown_decomposition_gate:
  - status: required / satisfied / blocked / planning_required
  - workflow_runtime_used_for_decomposition: true / false
  - playdown_used_for_serialization: true / false
  - habit_concurrency_planner_required: true / false
  - ready_independent_work_unit_count:
  - multi_agent_activation_required: true / false
  - no_spawn_or_downshift_reason:

## Slice Contract

- slice_id:
- slice_type:
- primary_goal:
- primary_output:
- allowed_reads:
- allowed_writes:
- allowed_files:
- no_touch:
- max_change_budget:
- verification_command:
- done_when:
- stop_when:
- evidence_required:
- continuation_policy:
- status: pending / running / done / partial / blocked / unverified / out_of_scope

## Playdown Pipeline

Always include the lightweight `playdown_decomposition_decision`. Include the full pipeline rows only for large / long tasks or when serial dependencies exist.

- playdown_decomposition_decision:
  - pipeline_required: true / false
  - active_slice_only: true
  - parallel_work_units_count:
  - serial_playdown_task_count:
  - parallelization_decision: spawn / host-mediated-workflow / no_spawn / planning_required / blocked
  - serialization_reasons:
  - workflow_runtime_controller: wuyong-workflow-runtime
  - playdown_controller: wuyong-task-playdown
  - habit_concurrency_controller: wuyong-habit

- full_pipeline_required: true / false
- pipeline_mode: manual-step / auto-readonly / auto-within-contract / full-auto-playdown
- default_mode: auto-readonly
- active_slice:
- slices:
  - slice_id:
    slice_type:
    primary_goal:
    primary_output:
    status:
    auto_continue_allowed:

## Slice Progress Ledger

Required on every slice start, slice complete, resume, and checkpoint event. Include this block even when the task has only one slice.

- lifecycle_event: slice_start / slice_complete / resume / checkpoint
- pipeline_id:
- current_slice_index:
- total_slice_count:
- current_slice_id:
- current_slice_summary:
- previous_slice_id:
- next_slice_id:
- may_advance_to_next_slice: true / false
- slices:
  - slice_id:
    slice_type:
    primary_goal:
    primary_output:
    status: pending / running / done / partial / blocked / unverified / out_of_scope
    verification_summary:
    auto_continue_allowed:

## Execution Gate

- execution_gate_status: allowed / blocked / needs_user_decision
- reason:
- allowed_next_actions:
- blocked_actions:
- policy_decision_required_before:
- required_route_skills:
- builtin_modules:
- optional_modules:
- conditional_pending_modules:
- optional_discoverable_skills:
- optional_route_skills: compatibility field; prefer module/discoverable split above
- explicit_optional_route:
- optional_gate:
- route_authorization_status:
- lifecycle_action:
- public_menu_count: 0
- menu_status: removed
- habit_status: not_required / built_in_required_before_execution / confirmed-full
- workflow_runtime_control: required / blocked / planning_required
- workflow_execution_mode: managed-auto-readonly / managed-auto-within-contract / managed-auto-gated / blocked / planning_required
- workflow_auto_authorization_source: wizard-forced-workflow-runtime / explicit-workflow-skill / route_modifier-workflow-runtime / explicit-user-confirmation
- auto_background_runtime: false
- auto_agent_execution: false
- runtime_execution_layer:
  - status: disabled / planning_required / ready / executed / blocked
  - skill: wuyong-runtime-execution
  - hook: workflow-runtime.after_decompose
  - bridge_call: aiskill.runtime_bridge.execute(work_unit)
  - execution_claim: not_executed / executed
  - observation_required: backend_state / frontend_state / electron_state / logs / api_response / process_state
  - evidence_required: ARTIFACT_ROOT artifacts + state_change + independent Verification Gate
- runtime_trace_status: not_needed / required_during_execution
- project_context_root_contract:
  - implementation_root:
  - current_project_context_root_required: <IMPLEMENTATION_ROOT>/codex_context
  - context_root_resolved:
  - context_root_source:
  - task_context_root_scope: global-lightweight-index-only
  - context_write_status: ready / planned / not_persisted_readonly / blocked
  - blocked_reason:

## Test Co-change Gate

Only include when writing code, adding tests, fixing bugs, running a formal vertical-slice / test-complement slice, or checking a publish package with behavior-related code changes.

- test_cochange_gate:
  - status: required / conditional-pending / not-applicable / pass / partial / blocked / waived_by_user
  - implementation_root:
  - test_root:
  - test_root_status: exists / created / blocked
  - behavior_change_detected: true / false
  - changed_code_files:
  - expected_test_updates:
  - actual_test_updates:
  - test_manifest:
  - verification_command:
  - evidence:
  - gaps:

## Diagram Artifact

Only include when a diagram secondary route is active.

- diagram_kind:
- diagram_spec_path:
- svg_artifact:
- html_artifact:
- optional_exports:
- validation_status:
- warnings:
- known_limitations:

## Habit Mode Status

- habit_mode_required:
- requested_habit_profile:
- normalized_habit_profile:
- adaptive_concurrency_enabled:
- agent_floor: compatibility_field_baseline_preference_not_hard_gate
- baseline_target_agent_count:
- desired_target_agent_count:
- effective_target_agent_count:
- spawned_agent_count:
- current_active_agent_count:
- mode_hard_ceiling: null
- task_agent_ceiling:
- no_static_agent_ceiling: true / false / unknown
- materialized_ready_work_units:
- serialization_waves:
- runnable_now:
- deferred_work_units:
- runnable_width:
- target_attainment:
- scale_decision:
- spawn_decision:
- spawn_batch_size:
- multi_agent_launch_obligation: true / false
- silent_no_spawn_allowed: true / false
- downshift_record_required: true / false
- upshift_reasons:
- downshift_reasons:
- resource_capacity:
- conflict_summary:
- estimated_bottleneck:
- agent_spawn_status:
- agent_cleanup_status:
- Host Delegation Capability:
- Pool Continuity Status:
- Active Agent Pool Record:
- continuous_refill:
  - enabled:
  - status: not_required / refill_required / refill_ready / blocked / host_capability_required / exhausted
  - trigger: agent_exit / post_wave / post_cleanup / post_critical_section / resume / explicit_multi_agent / workflow_runtime / not_required
  - target_agent_count:
  - current_active_agent_count:
  - available_agent_slots:
  - remaining_ready_work_unit_count:
  - remaining_parallel_work_unit_count:
  - refill_batch_size:
  - refill_work_units:
  - refill_unit_kind: worker / verifier / auditor / mixed
  - maintain_until_exhausted:
- agent_pool_continuity_gate:
  - continuity_gate_status: satisfied / partial / blocked / host_capability_required / not_required
  - trigger: pre_wave / post_wave / post_cleanup / pre_critical_section / post_critical_section / resume / closeout
  - runtime_agent_ids:
  - spawn_call_ids:
  - active_work_unit_ids:
  - completed_work_unit_ids:
  - closed_agent_ids:
  - stale_agent_ids:
  - verifier_units_available:
  - auditor_units_available:
  - invalid_evidence_reasons:
- serial_critical_section:
  - active:
  - owner_role:
  - protected_paths:
  - blocked_parallel_work_units:
  - entry_reason:
  - exit_condition:
  - post_exit_continuity_gate_required:
- Verifier / Auditor Wave:
- verifier_auditor_wave:
  - wave_status: not_required / planned / spawned / partial / blocked / host_capability_required
  - readonly_work_units:
  - independent_findings_required:
  - verification_gate_required:
- downshift_record:
  - downshift_status: none / applied / blocked / host_capability_required
  - from_target:
  - to_target:
  - reasons:
  - host_delegation_capability:
  - materialized_ready_work_units:
  - refill_attempted:
  - refill_decision: refill / no_refill / blocked
  - verifier_or_auditor_units_remaining:
  - evidence_requirement:
- habit_ultra_activation_contract:
  - ultra_requested: true / false
  - executable_active_slice: true / false
  - multi_agent_activation_required: true / false
  - materialization_attempted: true / false
  - spawn_or_host_mediated_delegation_attempted: true / false
  - downshift_required_when_not_spawned: true / false
  - allowed_downshift_reasons: host capability / policy / dependency / conflict / capacity / serial critical section / verification bottleneck / contract violation / insufficient ready work units

## Verification Gate

- verification_gate_status: pending / passed / failed / blocked / not_applicable
- verification_command:
- equivalent_acceptance:
- evidence_required:
- evidence_collected:
- completion_decision: done / partial / blocked / unverified / out_of_scope
- Healthcheck Result Matrix:
- healthcheck.current-install:
- selected_healthcheck_mode:
- final_healthcheck_decision:
- installed_skill_count:
- partial_or_unverified_items:

## Closeout Sync

- closeout_sync_gate_status: pending / passed / partial / blocked
- runtime_output_sync_status: ready / updated / partial / blocked
- final_response_allowed: true / false
- Final Output Persistence Gate:
  - gate_status: pending / passed / partial / blocked
  - trigger: final_deliverable / checkpoint / closeout / no_final_artifact
  - required_context_files:
    - 02-run-summary.md or runs/<run_id>/run-summary.md
    - runs/<run_id>/resume-packet.md
    - artifact-links.md
    - evidence-manifest.md
    - runtime-output-ledger.md or runtime-output-ledger.jsonl
    - runs/<run_id>/runtime-output-sync.md
    - closeout-sync-report.md
  - required_artifact_files:
    - final deliverable artifact copy or audited artifact link
    - artifact-manifest.json or readable Markdown manifest
  - final_output_artifact_copies:
    - path:
      sha256:
      source_path:
      manifest_status:
  - missing_context_files:
  - missing_artifact_files:
  - no_task_number_persistence_status: task_id/run_id-required
  - blocked_reason:
- saved_paths:
  - context_task_root:
  - context_run_root:
  - artifact_run_root:
- closeout_report_path:

## Result Status

- status:
- status_reason:
- changed_files:
- validation_run:
- validation_result:
- change_budget_used:
- change_budget_exceeded:
- current_system_time: YYYY-MM-DD HH:MM:SS <timezone-or-UTC-offset>

## Next Action

- may_continue_to_next_slice: true / false
- next_slice:
- user_decision_required:
- question:

## Routing Decision Record

- selected_route_source: instruction-analysis / explicit-optional-route / task-context-resume / removed-public-menu
- selected_menu_branch: not_applicable_menu_removed
- menu_status: removed
- public_menu_count: 0
- matched_intent:
- route_template:
- route_slice_template:
- route_modifier:
- required_route_skills:
- builtin_modules:
- optional_modules:
- conditional_pending_modules:
- optional_discoverable_skills:
- optional_route_skills: compatibility field; prefer module/discoverable split above
- explicit_skill_calls:
- active_slice_id:
- slice_status:
- slice_progress_ledger:
  - lifecycle_event:
  - current_slice_index:
  - total_slice_count:
  - current_slice_id:
  - previous_slice_id:
  - next_slice_id:
  - may_advance_to_next_slice:
  - slices:
- workflow_route:
  - route_recommendation:
  - recommended_pattern:
  - safe_to_compile:
  - safe_to_delegate:
  - wizard_next_action_record:
- delegation_decision:
  - explicit_delegation_intent:
  - explicit_workflow_intent:
  - requested_habit_profile:
  - canonical_habit_skill: wuyong-habit
  - normalized_habit_profile:
  - workflow_route_requested:
  - continuous_refill:
  - silent_no_spawn_allowed:
  - no_refill_requires_downshift_record:
  - materializable_work_unit_count:
  - materialized_ready_work_units:
    - work_unit_id:
      role:
      scope:
      allowed_reads:
      allowed_writes:
      expected_output:
      verification_hint:
      dependency:
      can_run_parallel:
      conflict_boundary:
  - independent_write_targets:
  - conflict_risk:
  - host_delegation_capability:
  - spawn_decision:
  - effective_target_agent_count:
  - downshift_reasons:
  - evidence_requirement:
- active_agent_pool:
  - continuity_gate_status:
  - trigger:
  - runtime_agent_ids:
  - spawn_call_ids:
  - active_work_unit_ids:
  - completed_work_unit_ids:
  - closed_agent_ids:
  - stale_agent_ids:
  - verifier_units_available:
  - auditor_units_available:
  - evidence_links:
  - invalid_evidence_reasons:
- serial_critical_section:
  - active:
  - owner_role:
  - protected_paths:
  - blocked_parallel_work_units:
  - entry_reason:
  - exit_condition:
  - post_exit_continuity_gate_required:
- verifier_auditor_wave:
  - wave_status:
  - readonly_work_units:
  - independent_findings_required:
  - verification_gate_required:
- downshift_record:
  - downshift_status:
  - from_target:
  - to_target:
  - reasons:
  - host_delegation_capability:
  - materialized_ready_work_units:
  - refill_attempted:
  - refill_decision:
  - verifier_or_auditor_units_remaining:
  - evidence_requirement:
- slice_id:
- execution_gate:
- verification_gate:
- explicit_optional_route:
- optional_gate:
- route_authorization_status:
- public_menu_count: 0

Routing rules:

- public menu removed; do not add task-wizard public menu items.
- Every executable route must record `workflow_runtime_control=required`, `workflow_execution_mode=managed-auto-readonly`, `workflow_auto_authorization_source=wizard-forced-workflow-runtime`, built-in `wuyong-habit`, and required route skills.
- Analyze the full instruction first, then split into independent `parallel_work_units` and dependent `serial_playdown_tasks`.
- On every `slice_start`, `slice_complete`, `resume`, and `checkpoint`, print a `Slice Progress Ledger` with the complete `slices` list and the current slice index / total count.
- Prefer parallel execution for independent work units; use playdown serialization only for dependency, conflict, policy, critical-section or verification reasons.
- Explicit full / ultra is strong delegation intent; explicit workflow / dynamic workflow is strong workflow route intent.
- Do not restore Supervisor / broker / bridge, tmux worker pool, OS worker control plane, or legacy worktree scheduler.
- Supervisor / broker / bridge 禁止恢复.
- role-only checklist evidence rejection.
- If `explicit_delegation_intent=true` and `spawn_decision=no_spawn`, `downshift_reasons` must be non-empty.
- If `explicit_workflow_intent=true` and workflow route did not compile / run-dry, record the missing boundary, policy, capability, or budget reason.
- If `materializable_work_unit_count >= 2` and `spawn_decision=no_spawn`, record conflict, capability, policy, dependency, verification, or budget reason.
- If `host_delegation_capability=unknown`, do not claim no_spawn is optimal; record `host_capability_required` or `unknown`.
- Re-run Agent Pool Continuity Gate after every worker wave, cleanup / close, Serial Critical Section entry / exit, and resume.
- Explicit full / ultra / workflow / multi-agent intent must set `continuous_refill=true`; no refill after agent exit / cleanup requires a Downshift Record.
- After a Serial Critical Section, if `readonly verifier/auditor work units >= 2`, record either `refill_decision=refill` or a non-empty Downshift Record.
- Role-only checklist is not agent evidence.
- Role-only checklist evidence, same-session role play, reviewer persona, empty evidence, duplicate ids, and partial spawn status are not real agent evidence; real delegation evidence requires `runtime_agent_id` or `spawn_call_id`.
