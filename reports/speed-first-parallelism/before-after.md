# Speed-First Parallelism Before / After

```yaml
parallel_policy:
  before: parallelize_only_independent_work
  after: parallelize_safe_overlap; serialize_only_when_required

synthetic:
  fully_parallel:
    serial_baseline_seconds: 8.0
    parallel_actual_seconds: 2.012
    speedup: 3.98x
    peak_agents: 4
    actual_overlap_pairs: 6

  progressive_unlock:
    total_wall_clock_seconds: 0.704
    unnecessary_barrier_detected: false
    behavior: D started after A completed and before B/C completed

  write_conflict:
    serialization_correct: true
    serialization_due_to_conflict: 2

direct_multi_agent:
  workflow_loaded: false
  task_id_created: false
  context_created: false
  artifact_created: false
  temporary_agents: 3

token_efficiency:
  repo_inventory_count: 1
  duplicate_repo_scan_count: 0
  duplicate_graph_query_count: 0
  worker_git_calls: 0

safety:
  scope_kernel: retained
  side_quest: blocked
  shared_write_conflict: serialized
  trivial_task_single_agent: true
```

Wall-clock 是实测证据，不是唯一 oracle。结构性验收同时断言 critical path、实际重叠、冲突串行、
progressive unlock、Direct 零持久化、no-overkill 和 no-duplicate-scan。benchmark 是 selftest 内部
synthetic harness，不是生产 scheduler 或新 Runtime。
