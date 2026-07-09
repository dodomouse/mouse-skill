# Scheduling, Budget And Stop Rules

v0.1 is explicit-call only.

## Scheduling

- Emit `next_action` and `manual_next_run`.
- Do not start background daemons.
- Do not create cron entries, OS scheduled tasks, HTTP servers, browser UIs or tmux sessions.
- Future workflowd integration must remain gated by workflow-runtime and runtime foundation policy.

## Budget

Minimum contract budget:

- `budget.max_iterations`
- `budget.max_worker_units_per_iteration`
- `budget.max_modified_files_per_iteration`
- `budget.token_budget_policy=explicit`

Stop when:

- The independent verifier reports a blocking issue.
- The human checkpoint requests stop.
- The max iteration budget is reached.
- The done criteria are met and Verification Gate evidence exists.

If budget is exhausted without verified completion, status is `max_iterations`, not `done`.
