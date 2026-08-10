# Real-World Parallel Activation — Final Report

```yaml
starting_commit: 05c2e915c1474e1be7c7dd51299e688c8cb36e1c
ending_commit: "本报告所在最终提交；精确 SHA 见 Git history 与最终答复"
branch: main

route_policy:
  previous: "关键词命中且 Host 非 unavailable 时 speed-first-safe-overlap，否则 single-agent"
  final: adaptive-safe-overlap

activation:
  trivial_override: "仅高置信单行 typo、简单文档/配置值替换和明确机械修改"
  adaptive_default: "所有普通非 trivial 工程任务"
  keyword_dependency_removed: true
  ready_now_native_reasoning: "Scope Kernel 后由强模型原生询问 What work can safely start now?"

host:
  capability_source: "已安装 native Host 的只读 capability probe；显式 bool 仅作兼容 override；不从自然语言伪造"
  available_state: "adaptive policy + ready-now analysis + temporary delegation allowed"
  unavailable_state: "adaptive policy + single-agent-fallback"
  unknown_state: "adaptive policy + host-dependent"
  current_native_binding_verified: false

direct:
  temporary_delegation: true
  workflow_loaded: false
  task_id_created: false
  context_created: false
  artifact_created: false

metadata:
  execution_defaults: adaptive-safe-overlap
  scheduling_policy: adaptive-safe-overlap
  contradictions_removed: true

managed:
  work_unit_independence_required: false
  inflight_assignment_semantics: "one inflight assignment per worker identity"
  multi_ready_dispatch: preserved

telemetry:
  persistence: false
  contract_shaped_assignment_intervals: observable
  native_spawn_attestation: unverified
  peak_concurrency: "observable from supplied intervals; not native attestation"
  duplicate_repo_scan_observable: true
  duplicate_graph_query_observable: true
  worker_git_status_diff_observable: true

evidence:
  synthetic_scheduler:
    verified: true
    meaning: "synthetic DAG scheduling/wall-clock only"
  route_activation:
    verified: true
  host_spawn_binding:
    verified: false
    contract_verified: true
    meaning: "native probe/Host event shape 已验证；当前环境没有 native spawn attestation"
  real_codex_wall_clock_speedup:
    verified: false
    status: unverified
    reason: "本任务未运行两个可比的大型外部仓库 Codex executions"

synthetic_benchmark:
  source: scripts/parallelism_speed_selftest.py
  status: pass
  fixture_speedup: "3.98x (4 x 2s synthetic work; non-Codex evidence)"
  caveat: "不得解释为真实 Codex speedup"
real_host_benchmark:
  source: scripts/parallelism_activation_selftest.py
  status: unverified
  contract_status: pass
  reason: "仅验证 route/native probe/identity interval contract；未执行 native Host spawn"
real_codex_ab:
  source: scripts/parallelism_ab_report.py
  status: unverified
  behavior: "只读比较已有 telemetry；不改变执行"

scope:
  task_scope_kernel: preserved
  required_support: structured_evidence
  side_quest: blocked
  ordinary_user_interactions: 0
  final_scope_authority: "one canonical Git observation + FinalScopeAudit"

performance:
  scope_final_audit_git_processes: 6
  scope_fixture_hashes: 72
  repository_walks: 0

tests:
  targeted: pass
  quick: "PASS: 30 passed, 0 skipped, 0 failed"
  full: "PASS: 104 passed, 4 platform/optional-dependency skips, 0 failed"

residual_risks:
  - "仓库无法直接观测会话层 collaboration primitive；缺少真实 Codex A/B，因此真实 wall-clock speedup 保持 unverified。"
  - "Host unknown 只保留 adaptive policy，不宣称 temporary delegation 已实际启动。"

commit: "authorized; performed after final Scope audit"
push: "authorized; performed after commit"
working_tree: "clean after final push (verified in final response)"
```

## 验收问题

1. 是；用户不说“中型任务/跨模块/多 Agent”，普通非 trivial 工程任务仍进入 adaptive policy。
2. 是；关键词只作 positive hint，不再是 eligibility 的 source of truth。
3. 是；默认 delegation 为 `adaptive-safe-overlap`，只有窄 trivial override 强制单 Agent。
4. 是；`execution_defaults` 与 `scheduling.delegation.policy` 统一。
5. 是；parallel preference 与 Host `available|unavailable|unknown` 分开建模。
6. 是；已安装 probe 验证 Host available 时自动允许 ready-now delegation；当前环境没有 native spawn，因此真实 active 仍为 unverified。
7. 是；Host unavailable 时回退单 Agent，但 policy 仍是 adaptive。
8. 是；Host unknown 时 execution 为 host-dependent，不提前降级 policy。
9. 是；只要求能安全重叠，不要求 completely independent。
10. 是；错误的 runtime-wide inflight metadata 已改为 per-worker-identity 语义。
11. 是；`prepare_worker_dispatch()` 仍可产生多个无冲突 ready assignments。
12. 是；repo inventory/full search/worker Git 操作由事件计数，不再固定填零。
13. 是；Graph query duplication 可观测。
14. 是；synthetic speed、Host activation contract 与 real Codex A/B 分级报告，真实 A/B 未执行即为 unverified。
15. 是；Scope Kernel、Side Quest、Verification Gate、共享写串行和永久安全边界未回退。
