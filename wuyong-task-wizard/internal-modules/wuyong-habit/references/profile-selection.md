# Profile Selection

Resolution priority:

1. Explicit legacy skill name.
2. Explicit `wuyong-habit` profile.
3. Explicit user semantics such as lite/full/ultra/workflow/dynamic workflow/verifier wave/auditor wave.
4. Playdown or wizard route.
5. Default lite.

Non-execution phases use zero agents and `spawn_decision: no_spawn`.

`lite` is the default single-slice profile. `full` is for formal long/playdown execution. `ultra` is only for a current active slice that can be semantically sharded.

Explicit `$wuyong-habit-full` and `$wuyong-habit-ultra` are strong delegation intent. Explicit `$wuyong-workflow-runtime`, workflow, dynamic workflow, verifier wave or auditor wave wording is strong workflow route intent. Strong intent requires materialization attempt after preflight; `no_spawn` requires Downshift Record.

Profile baselines are preferences only:

- lite: 2
- full: 4
- ultra: 8

Below-baseline execution is legal only when bounded by materialized work units, dependency, conflict, risk, verification capacity, task ceiling, runtime capacity or `host_capability_required`, and the reason is recorded.

role-only checklist, same-session role play, reviewer persona, empty evidence, duplicate ids or partial spawn status cannot satisfy activation. Real delegation evidence requires `runtime_agent_id` or `spawn_call_id`.
