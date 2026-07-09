# Sample Workflow Runtime Contract

```yaml
workflow_id: sample-workflow-runtime-001
slice_id: sample-code-analysis
primary_goal: "review two independent modules"
primary_output: "deduplicated findings with verifier notes"
allowed_reads:
  - module-a/
  - module-b/
allowed_writes: []
allowed_files: []
no_touch:
  - secrets/
verification_command: "python3 scripts/run_routing_consistency_selftest.py"
done_when: "findings are deduplicated and verified"
stop_when: "conflict, missing evidence, or path boundary issue"
runtime_mode: dynamic_workflow
canonical_habit_skill: wuyong-habit
habit_profile: ultra
requested_skill: wuyong-habit-ultra
execution_plan_status: planning_required
spawn_decision: no_spawn
desired_target_agent_count: 2
effective_target_agent_count: 0
downshift_reasons:
  - "sample contract only; no real runtime delegation"
materialized_ready_work_unit_count: 2
work_units:
  - work_unit_id: sample-module-a
    role: analyzer
    scope: module-a
    allowed_paths: [module-a/]
    no_touch: [secrets/]
    depends_on: []
    risk_level: low
    expected_output: scoped findings
    verification_hint: check file references
    fresh_context_policy: fresh-minimal
    status: pending
serialization_waves:
  - wave: 1
    units: [sample-module-a]
verifier_waves:
  - wave: verifier-1
    units: [sample-verifier]
synthesis_strategy: dedupe-and-filter
artifact_policy: artifact-root-only
verification_gate:
  status: unverified
completion_decision: unverified
```
