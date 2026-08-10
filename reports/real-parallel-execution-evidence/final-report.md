# Real Parallel Execution Evidence & Spawn Decision Patch

```yaml
starting_commit: 14d7534fc4425926638df5cb50115cbcd9af56fa
ending_commit: "this report's final Git commit; exact SHA is reported after push"
branch: main

policy:
  adaptive_safe_overlap: preserved
  spawn_default: >-
    Host available and at least two meaningful ready-now work items can safely
    overlap without shared write/resource conflict => spawn requested by default.
  permitted_no_spawn_reasons:
    - trivial
    - one_ready_work
    - dependency_serialization
    - shared_write_conflict
    - resource_conflict
    - host_unavailable
    - host_unknown
    - spawn_overhead_not_worth_it
    - host_spawn_failed
  prohibited_no_spawn_reasons:
    - single_agent_can_also_do_it
    - simplicity_only
    - no_explicit_multi_agent_request

decision_observability:
  ready_now: observed-in-ephemeral-task-telemetry
  spawn_requested: observed-separately
  fallback_reason: closed-enum-observed
  persisted: false
  task_id_created: false
  codex_context_created: false
  codex_artifact_created: false

host:
  native_binding:
    status: unknown
    source: native-provider-not-installed
  spawn_attestation: >-
    Native verified activation requires evidence accepted by the existing
    codexmgr.services.host_delegation_capability boundary.

activation:
  requested: independently-observable
  observed: independently-observable
  verified: native-host-evidence-only
  caller_interval_evidence: contract_observed-only
  caller_interval_can_verify_native_spawn: false
  temporary_delegation_active_requires_native_evidence: true
  current_task_funnel:
    adaptive_tasks: 1
    ready_now_ge_2: 1
    spawn_requested: 1
    spawn_observed: 1
    requested_agents: 3
    observed_agents: 3
    spawn_verified: 0

telemetry:
  duplicate_discovery: attributable-to-assignment-and-runtime-or-spawn-identity
  peak_concurrency: computed-only-when-qualified-intervals-exist
  overlap: concurrency-metric-not-speedup
  decision_spawn_funnel:
    - adaptive_tasks
    - ready_now_ge_2
    - spawn_requested
    - spawn_observed
    - spawn_verified

synthetic:
  status: pass
  fixture_speedup: "3.99x"
  evidence_scope: scheduling-semantics-only
  treated_as_real_host_or_codex_speedup: false

real_host:
  status: observed-unattested
  reason: >-
    This Codex conversation spawned temporary agents through the Host tool, but
    the repository Python process had no native _codex_host_delegation provider
    or assignment/result attestations. Tool-level spawn was observed; native
    activation and native interval verification remain unverified.

real_codex_ab:
  status: observed-unattested
  tasks:
    - cross-module-architecture-inspection
    - graph-system-inspection
    - verification-impact-analysis
  runs:
    single_agent: 6
    adaptive_parallel: 6
    per_task_per_mode: 2
    candidate_worker_executions: 16
  raw_aggregate_telemetry:
    measurement_note: >-
      Parallel wall time is earliest reported worker start through latest reported
      worker finish. Worker intervals are self-reported and native unattested.
    common_zero_metrics_for_every_run:
      graph_queries: 0
      worker_git_status_calls: 0
      worker_git_diff_calls: 0
      verification_seconds: 0
    cross_module_architecture_inspection:
      - run: single-1
        wall_seconds: 61.781
        agent_count: 1
        peak_concurrency: 1
        repo_inventory_calls: 1
        full_repo_searches: 0
        files_opened: 10
      - run: single-2
        wall_seconds: 34.668
        agent_count: 1
        peak_concurrency: 1
        repo_inventory_calls: 1
        full_repo_searches: 0
        files_opened: 10
      - run: parallel-1
        wall_seconds: 47.945
        agent_count: 2
        peak_concurrency: 2
        repo_inventory_calls: 0
        full_repo_searches: 0
        files_opened: 11
      - run: parallel-2
        wall_seconds: 47.390
        agent_count: 2
        peak_concurrency: 2
        repo_inventory_calls: 0
        full_repo_searches: 0
        files_opened: 11
    graph_system_inspection:
      - run: single-1
        wall_seconds: 50.797
        agent_count: 1
        peak_concurrency: 1
        repo_inventory_calls: 1
        full_repo_searches: 1
        files_opened: 10
      - run: single-2
        wall_seconds: 34.208
        agent_count: 1
        peak_concurrency: 1
        repo_inventory_calls: 1
        full_repo_searches: 1
        files_opened: 10
      - run: parallel-1
        wall_seconds: 68.590
        agent_count: 3
        peak_concurrency: 3
        repo_inventory_calls: 0
        full_repo_searches: 0
        files_opened: 14
      - run: parallel-2
        wall_seconds: 21.867
        agent_count: 3
        peak_concurrency: 3
        repo_inventory_calls: 0
        full_repo_searches: 0
        files_opened: 10
    verification_impact_analysis:
      - run: single-1
        wall_seconds: 29.898
        agent_count: 1
        peak_concurrency: 1
        repo_inventory_calls: 1
        full_repo_searches: 1
        files_opened: 12
      - run: single-2
        wall_seconds: 22.000
        agent_count: 1
        peak_concurrency: 1
        repo_inventory_calls: 1
        full_repo_searches: 1
        files_opened: 12
      - run: parallel-1
        wall_seconds: 39.106
        agent_count: 3
        peak_concurrency: 3
        repo_inventory_calls: 0
        full_repo_searches: 0
        files_opened: 22
      - run: parallel-2
        wall_seconds: 38.360
        agent_count: 3
        peak_concurrency: 3
        repo_inventory_calls: 0
        full_repo_searches: 0
        files_opened: 22
  median_results:
    cross_module_architecture_inspection:
      single_seconds: 48.224
      parallel_seconds: 47.668
      observed_improvement_percent: 1.2
    graph_system_inspection:
      single_seconds: 42.502
      parallel_seconds: 45.228
      observed_improvement_percent: -6.4
    verification_impact_analysis:
      single_seconds: 25.949
      parallel_seconds: 38.733
      observed_improvement_percent: -49.3
  target_2_of_3_at_least_20_percent: false
  diagnosis:
    status: inference
    evidence: >-
      Parallel runs avoided repo inventory, and the graph/verification candidates
      also avoided baseline full-repo search, but used 2-3 agents. They opened more
      files in architecture runs (11 versus 10), verification-impact runs (22 versus
      12), and one graph run (14 versus 10) without consistent wall-clock gain.
      Graph inspection was highly variable: 68.590 seconds and 21.867 seconds.
    likely_causes:
      - delegation_or_context_transfer_overhead
      - broader_sharded_context_and_more_files_opened
      - work_units_too_fine_grained_for_consistent_gain
    not_observed:
      - duplicate_repo_inventory_in_parallel_runs
      - duplicate_full_repo_search_in_parallel_runs
      - duplicate_graph_query
  interpretation: >-
    These are real Codex read-only A/B observations on the same commit and task
    prompts, but their worker intervals are self-reported and lack native Host
    attestation. They are useful heuristic evidence, not native-verified speedup.
    Medians and percentages use the unrounded timestamps; raw display values are
    rounded to three decimals.
  execution_rule: same-commit-same-task-read-only
  synthetic_substitution_allowed: false

scope:
  scope_kernel: preserved
  side_quest_rule: preserved
  verification_authority: preserved
  ordinary_user_interactions: 0

performance:
  scope_final_audit_git_processes: 6
  scope_fixture_hashes: 72
  repository_walks: 0

tests:
  targeted: pass
  quick: "PASS: 30 passed, 0 skipped, 0 failed"
  full: "PASS: 104 passed, 4 platform/optional-dependency skips, 0 failed"

residual_risks:
  - Native Host activation remains unverified because the current Python process has no native provider or attestations.
  - Real Codex A/B was observed, but native-verified wall-clock speedup remains unverified.
  - The three read-only tasks did not meet the 2-of-3 >=20% target; fine-grained sharding was neutral or slower.
  - Concurrency efficiency can diagnose overlap but must not be interpreted as wall-clock speedup.

commit: "authorized; performed after final Scope audit"
push: "authorized; performed after commit"
working_tree: "clean after final push; exact observation reported in final response"
```

No scheduler, Agent runtime, public Skill, Workflow state machine, Graph infrastructure,
Scope redesign, or Verification redesign was added by this patch.
