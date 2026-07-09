# Workflow Runtime Contract Template

```yaml
workflow_id: ""
source_task_id: ""
source_run_id: ""
slice_id: ""
primary_goal: ""
primary_output: ""
allowed_reads: []
allowed_writes: []
allowed_files: []
no_touch: []
max_change_budget: ""
verification_command: ""
done_when: ""
stop_when: ""
runtime_mode: dynamic_workflow
foundation_skill: wuyong-runtime-foundation
foundation_components:
  - runtime-core
  - spawn-driver
  - agent-result-cache
  - runner-primitives
pattern: ""
workflow_pattern_status: planning_required
pattern_plan:
  primitive_sequence: []
  skeleton_only: false
  automatic_loop_execution:
canonical_habit_skill: wuyong-habit
habit_profile: ultra
requested_skill: wuyong-habit-ultra
activation_source: workflow-runtime
legacy_alias_used: true
adaptive_concurrency: true
baseline_target_preference: 8
mode_hard_ceiling: null
static_agent_cap_enabled: false
active_slice_limit: 1
execution_plan_status: planning_required
spawn_decision: no_spawn
desired_target_agent_count: 0
effective_target_agent_count: 0
downshift_reasons: []
materialized_ready_work_unit_count: 0
work_units: []
serialization_waves: []
verifier_waves: []
synthesis_strategy: ""
evidence_schema:
  required_agent_fields:
    - runtime_agent_id_or_spawn_call_id
    - work_unit_id
    - role
    - scope
    - status
    - one_line_result
    - evidence_links
artifact_policy: artifact-root-only
verification_gate:
  command: ""
  status: unverified
completion_decision: unverified
```
