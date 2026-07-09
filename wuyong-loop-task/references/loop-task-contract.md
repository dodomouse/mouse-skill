# Loop Task Contract

The contract is the stable handoff between explicit user intent and workflow-runtime loop planning.

Required top-level fields:

- `loop_id`
- `project_slug`
- `implementation_root`
- `goal`
- `discovery_sources`
- `triage_policy`
- `next_slice_selector`
- `state_policy`
- `iteration_policy`
- `budget`
- `maker_checker`
- `verification`
- `work_units`
- `stop_when`
- `done_when`

Hard validation rules:

- `iteration_policy.automatic_execution` must be `false`.
- `iteration_policy.host_mediated_only` must be `true`.
- `iteration_policy.requires_human_review_between_iterations` must be `true` unless a human waiver is explicitly recorded.
- `maker_checker.same_agent_self_grade_allowed` must be `false`.
- `maker_checker.evaluator_role` and `verification.verifier.role` must be present.
- `state_policy.raw_evidence_policy` must be `artifact-root-only`.
- `budget.max_iterations` and `budget.max_worker_units_per_iteration` must be positive.
- `verification.verification_gate_required_for_done` must be `true`.
- `stop_when` and `done_when` must be non-empty.

The contract may include `workflow_runtime.compile_pattern=loop-until-done-skeleton` to show the downstream compiler path. It must not contain instructions to run shell commands, create worktrees, commit, push or start workers automatically.
