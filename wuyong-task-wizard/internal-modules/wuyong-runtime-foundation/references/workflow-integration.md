# Workflow Runtime Integration

wuyong-workflow-runtime is an advanced orchestration facade.

It consumes runtime core, spawn driver, agent result cache, runner primitives and optionally worktree adapter from wuyong-runtime-foundation.

It still owns Workflow Runtime Contract, work units, verifier waves, synthesis and closeout policy, but no longer owns the bottom runner.

Foundation `runtime init-run` creates `run_id`; a persisted non-dry-run plan creates
`spawn_request_id` / `assignment_id`, and Workflow registers `result_reference` before
bind. These five stored fields are the authoritative binding; dry-run identities cannot
be bound. Workflow performs Foundation bind before execution or mirroring its assignment
ledger, and performs Foundation result CAS before writing completion or cache.

Worker results bind `run_id`, `spawn_request_id`, `assignment_id`, `work_unit_id`,
`result_reference`, plus exactly one of `runtime_agent_id` or `spawn_call_id`. An exact
bind replay is idempotent only while inflight. An exact result replay must use the
original incoming JSON bytes, not Workflow's normalized stored result. Bind failure
causes zero execution and zero mirror; ingest failure preserves the existing inflight
assignment but adds no completion/cache. Any mismatch and every legacy unbound
inflight/result fail closed. Only `runtime_agent_id` may be reused serially after a
terminal event; `spawn_call_id` remains globally unique.
