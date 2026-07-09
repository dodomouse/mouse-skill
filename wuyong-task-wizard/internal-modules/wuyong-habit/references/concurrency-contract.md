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

- before and after every worker wave
- after worker close / cleanup
- before entering and after exiting a Serial Critical Section
- on resume / re-entry
- before closeout claims that mention active agents

Active Agent Pool Record must include runtime ids or spawn call ids, active / completed / closed / stale work units, verifier / auditor availability, evidence links and invalid evidence reasons. Missing host support is `host_capability_required`, not silent single-agent success.

## Critical Section And Downshift

Serial Critical Section protects single-writer integration, shared files, state updates, publish preparation and synthesis. During the section, conflicting parallel work remains blocked. After exit, re-run continuity gate.

If at least two readonly verifier / auditor units remain materializable after a critical section, refill the pool or record Downshift Record. Downshift Record must include from/to target, reasons, host capability, materialized work units, refill attempt, refill decision and remaining verifier / auditor units.

Verifier / Auditor Wave is readonly and evidence-gathering only. It never replaces Verification Gate.
