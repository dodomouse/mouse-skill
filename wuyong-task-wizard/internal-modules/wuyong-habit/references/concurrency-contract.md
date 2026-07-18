# Concurrency Contract

Profile baselines are preferences:

```yaml
lite: 2
full: 4
ultra: 8
```

They are not unconditional hard floors. Effective and spawn counts are bounded by materialized ready work, runtime capacity, rate limit slots, CPU, memory, task ceiling, verification capacity, dependencies, path conflicts, shared mutable resources, risk and failure signals.

Legal downshift below baseline must be explained and must not itself block execution.

## Materialization Order

Run Context Intelligence Preflight, Slice Contract boundary checks, Policy Decision and authorization checks before materializing work units. Only concrete work units with `work_unit_id`, scope, allowed/no-touch boundaries, dependency, conflict boundary, role, expected output and verification hint can enter `materialized_ready_work_units`.

Role names, unassigned shards, planning notes, same-session personas and checklist rows are not ready work and cannot count as agent evidence.

## Agent Pool Continuity

Re-run Agent Pool Continuity Gate:

- on every agent terminal event (`completed|failed|closed|cancelled|cleaned`), immediately after the slot is released; `stale` requires cleanup or reattach confirmation before it can release a slot
- before and after every worker wave, without using the wave boundary as a refill barrier
- before entering and after exiting a Serial Critical Section
- on resume / re-entry
- before closeout claims that mention active agents

Active Agent Pool Record must include runtime ids, a unique host-verified `assignment_id` for every dispatch, active / completed / closed / stale work units, verifier / auditor availability, evidence links and invalid evidence reasons. A reused runtime thread may execute serial assignments, but the same runtime id cannot hold two inflight assignments. Missing host support is `host_capability_required`, not silent single-agent success.

Refill is per-slot and event-driven. When `ready_independent_work_units > 0` and `active_agent_count < effective_target_agent_count`, the next ready unit must be delegated immediately instead of waiting for sibling agents or a wave barrier. Prefer `followup_task` on the just-finished idle agent thread; if reuse is unsupported or unavailable, use `spawn_agent`. Never append a second work unit to a still-running thread. Continue until the ready queue is exhausted or an allowed dependency, conflict, policy, capacity, host-capability or verification downshift reason applies.

During execution, resume, re-entry and takeover, Full Load Gate is fail closed. A trusted host observer must prove a capacity snapshot equal to planner capacity, current task/run/slice/Slice Contract/lease ownership, the exact live assignment/runtime/work-unit set, unique dispatch ACKs, a request nonce, a monotonic inventory watermark, and a resolved terminal→replacement ACK→strictly newer inventory chain. Invalid identity/inventory evidence cannot dispatch again; unresolved stale permits only cleanup/reattach and inventory refresh. A dispatch request, caller-supplied capacity/count, completed evidence or stale inventory does not occupy a live slot. Runtime foundation is not a real Codex host observer; a missing host connector yields `host_capability_required`. Satisfaction covers host-observable scheduling checkpoints, not a physical zero-gap interval unless the host proves atomic handoff or hot standby.

If the host supports model routing, use `gpt-5.6` for complex coordination, synthesis and verification; `gpt-5.6-terra` may handle low-risk lightweight read-only scans. Model routing is a scheduling hint only and its availability or latency cannot defer an otherwise runnable refill.

## Critical Section And Downshift

Serial Critical Section protects single-writer integration, shared files, state updates, publish preparation and synthesis. During the section, conflicting parallel work remains blocked. After exit, re-run continuity gate.

If at least two readonly verifier / auditor units remain materializable after a critical section, refill the pool or record Downshift Record. Downshift Record must include from/to target, reasons, host capability, materialized work units, refill attempt, refill decision and remaining verifier / auditor units.

Verifier / Auditor Wave is readonly and evidence-gathering only. It never replaces Verification Gate.
