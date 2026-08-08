# Managed Workflow Contract

This template is the human-readable projection of `workflow-runtime-contract.json`.

- `workflow_id` and `admission_id` bind the project-local state.
- `allowed_reads`, `allowed_writes`, `allowed_files`, and `no_touch` are the path boundary.
- `work_units` are supplied by the model and validated for dependencies, allowed paths, acceptance, verification, ownership, budget, and resource class.
- `max_iterations=10`, `same_failure_limit=3`, and `no_progress_limit=2` are advisory recovery-signal thresholds, not hard stops for ordinary local reversible work.
- `user_iteration_budget`, when explicitly supplied by the user, is a hard budget; unknown non-idempotent external outcomes and production/payment/credential/irreversible actions also remain hard boundaries.
- Commit and push remain forbidden unless a separate authorized publish action occurs.
