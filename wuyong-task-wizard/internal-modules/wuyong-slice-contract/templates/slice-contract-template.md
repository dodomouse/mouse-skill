# Slice Contract

- slice_id:
- slice_type:
- primary_goal:
- primary_output:
- business_value:
- vertical_path: []
- demo_or_verify:
- integration_owner:
- dependency_status: ready | blocked
- blocked_by: []
- allowed_reads:
- allowed_writes:
- allowed_files:
- no_touch:
- max_change_budget:
  - expected_files: []
  - expected_module_count:
  - material_expansion_signals: []
  - dependency_changes_allowed: false
  - database_changes_allowed: false
  - global_config_changes_allowed: false
  - lockfile_changes_allowed: false
- verification_command:
- done_when:
- stop_when:
- evidence_required:
- continuation_policy:
- status: pending

## Status Rules

- `done` means the slice met `done_when` and verification passed.
- Only `dependency_status=ready` may enter execution; `blocked` requires a non-empty `blocked_by`.
- `partial`, `blocked`, `unverified`, and `out_of_scope` stop the pipeline.
- Missing verification means the final status is at most `unverified`.
- Material expansion or unmapped Changed Files mean `out_of_scope` and a new slice proposal or explicit scope expansion request.
- File count is a risk signal, not a standalone overflow rule.
- Product or business judgment means `blocked` and a user question.
