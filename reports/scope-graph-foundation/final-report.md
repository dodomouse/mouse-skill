# Scope Containment + Graph Engineering Foundation

```yaml
starting_commit: cac93dd87b63dc2150af786757745c1e6f6bee35
ending_commit: SELF  # immutable SHA is supplied by the final handoff
branch: main

scope_creep:
  vulnerabilities_before:
    - update-session could replace primary_goal and user acceptance semantics
    - out_of_scope was not an immutable non-goal boundary
    - free-text rationale could be the only required-support justification
  task_scope_kernel: implemented; semantics v4 with SHA-256 integrity
  immutable_fields:
    - primary_goal
    - primary_output
    - user_acceptance
    - non_goals
    - user_constraints
    - explicit_no_touch
  mutable_fields:
    - expected_write_paths
    - expected_write_roots
    - derived_acceptance  # append-only and source-bound
    - assumptions
    - verification_plan
    - supporting_change_hints
    - advisory_metrics
    - follow_up_findings  # append-only, including after close
  fake_support_evidence_result: invalid_scope_lock / blocked; never admitted as required_support
  stop_rule: all immutable user acceptance evidence pass + verification pass + non-empty completion_result + final Scope in_scope => close and stop modifying
  user_interactions: 0 for ordinary local reversible scenarios

graph:
  graph_ir_version: wuyong-graph-ir/v1
  shared_schema: wuyong-task-wizard/internal-runtime/graph-ir/unified-graph-ir-v1.schema.json
  code_map_adapter: legacy bilingual projection + deterministic query + Python AST / regex candidate extractor
  business_map_adapter: legacy payload round-trip + identity/alias/same_as/conflict/temporal projection
  identity_model: namespace + type + canonical key; commit and line number are observations, not entity identity
  provenance_model: multiple evidence_refs/source_refs/claim_refs; verified facts require evidence closure
  temporal_model: observed_at/valid_from/valid_to/superseded_by with verified/candidate/unverified/contradicted/superseded state
  changeset_model: explicit add/update/supersede/remove buckets, stale-base detection, sequential revision, idempotent replay
  serialization: canonical JSON/JSONL; SQLite is a rebuildable derived index
  retriever: stable GraphRetriever interface with keyword + deterministic traversal implementation
  projections: community/community-summary/context bundles are non-authoritative and retain node/edge/evidence IDs
  quality_metrics: [node_count, edge_count, orphan_rate, dangling_edge_count, unknown_type_count, evidence_coverage, verified_ratio, candidate_ratio, duplicate_entity_candidates, unresolved_same_as, stale_ratio, superseded_fact_count, temporal_conflict_count, cross_map_bridge_count, bridge_evidence_coverage]
  cross_domain_edges:
    - BusinessBehavior implements CodeSymbol
    - Feature exposed_by API
    - BusinessObject persisted_in DatabaseTable
    - BusinessBehavior verified_by TestCase
    - UIControl triggers BusinessBehavior
    - DeviceCapability implemented_by DeviceCommand
  queries: [get-node, keyword, neighbors, path, shortest-path, subgraph, impact, provenance, temporal, cross-domain]
  legacy_compatibility: current Code Map and Business Map formats remain supported through versioned adapters and round-trip tests

not_implemented:
  - full GraphRAG
  - external graph DB
  - embeddings
  - Workflow task graph

performance:
  scope_selftest_reference_seconds: 187.760
  scope_selftest_final_seconds: 218.3
  scope_cases_reference: 32
  scope_cases_final: 36
  scope_per_case_change_percent: 3.35
  scope_final_audit_git_processes: {before: 6, after: 6}
  scope_fixture_hashes: {before: 72, after: 72}
  repository_walks: 0
  quick_reference_seconds: 41.449
  quick_final_seconds: 49.8
  quick_repeat_range_seconds: 44.8-49.8
  quick_change_percent_latest_run: 20.15
  full_reference_seconds: 1046.962
  full_final_seconds: 1082.0
  full_change_percent: 3.35
  ordinary_graph_loads: 0
  ordinary_graph_queries: 0

scope_security:
  dirty_waiver: absent
  authorize_path: absent
  authorize_expansion: absent
  material_expansion_confirmation: absent
  no_touch: block preserved
  repository_escape: block preserved
  force_push: block preserved
  pr_creation: block preserved
  raw_secret_export: block preserved
  unrequested_production_payment_irreversible: gated preserved

tests:
  scope_wrapper: PASS (36 cases, 218.3s)
  runtime_perf: PASS (Git 6, hashes 72, walks 0)
  autonomy_pressure: PASS (13 scenarios, ordinary interactions 0)
  verification_gate: PASS (23 contracts + deployed copy, 131.7s)
  graph_ir_code_map: PASS (6 graph contracts; Code Map runner PASS)
  business_map: PASS (30 existing checks + 17-node/12-edge Graph IR fixture; one platform symlink SKIP)
  quick: PASS (27 PASS, 1 platform SKIP, 0 failures/timeouts, latest 49.8s; repeat range 44.8-49.8s)
  full: PASS (105 PASS, 1 platform SKIP, 0 failures/timeouts, 1082.0s)

residual_risks:
  - Scope wrapper wall time rose 16.3% because cases increased from 32 to 36; per-case time rose 3.35% and hot-path Git/hash/walk counts did not increase.
  - Quick repeated wall time ranged from 44.8s to 49.8s versus the 41.449s reference while the 28-check plan and operation contracts stayed unchanged; Full moved only 3.35%.
  - A graph edge is eligible as structured required-support evidence only when it is verified/current and referenced repository evidence matches live SHA-256 and optional HEAD; otherwise it is a candidate and live investigation is required. Final Scope truth remains the actual Git diff.
  - Community summaries are deterministic connected-component projections, not semantic community detection or fact sources.
  - Python has an AST extractor; syntax errors and other languages remain candidate-grade fallback/legacy extractors.
  - SQLite is a local rebuildable index. Existing targets fail closed by default; explicit replace performs an atomic rebuild.

commit: SELF
push: supplied by final handoff after origin/main verification
working_tree: supplied by final handoff after push
```

## Behavioral answers

1. **Agent 还能否自己修改 `primary_goal`？** 不能。它属于带摘要校验的 immutable Task Scope Kernel，普通 `update-session` 会被拒绝。
2. **Agent 还能否删除 user non-goals？** 不能。canonical `non_goals` 不可变；旧 `out_of_scope` 仅兼容读取，不能覆盖 canonical 值。
3. **Agent 还能否仅凭一句 rationale 把文件写成 `required_support`？** 不能。必须提供至少一条可验证的结构化 `support_evidence`；伪造 digest、失效命令证据、缺失/陈旧 graph edge 都不能通过。
4. **Acceptance 完成后是否有明确 Stop Rule？** 有。全部 immutable user acceptance 有真实 PASS evidence、verification 为 PASS、`completion_result` 非空且 final Scope 为 `in_scope` 时，关闭 Session 并返回 `stop_modifying=true`；derived acceptance 不能替代用户标准。
5. **Side Quest 如何处理？** 只绑定 derived acceptance、缺少用户目标因果链的修改降为 `unrelated_change` 并阻断；新发现写入 append-only `follow_up_findings`，不重开任务。
6. **Code Map 与 Business Map 是否已有统一 Graph IR？** 有，二者共享内部 `wuyong-graph-ir/v1` 单实现与 schema，没有新增公开 Skill。
7. **两个 Map 是否可以建立 cross-domain edge？** 可以。六类原始关系类型均保留；Business bridge 合同要求 source + claim 和至少两条 `evidence_refs` 的闭包，不会压成无语义的泛化边。
8. **Graph entity 是否拥有稳定 ID？** 有。ID 由 namespace/type/canonical key 决定，不含 commit 或源码行号；AST 测试验证插入空行后 symbol ID 不变。
9. **是否支持多 evidence refs？** 支持，Node/Edge 可保存多个 `evidence_refs`、`source_refs`、`claim_refs`，provenance 查询可回溯闭包。Core 对 verified fact 至少要求一条存在的 evidence；更强的 source+claim/多 evidence 约束由 Business bridge adapter 承担。
10. **是否支持 temporal validity / supersession？** 支持 point-in-time `observed_at`、`valid_from`、`valid_to`、`superseded_by` 校验与查询；悬空或自指 supersession 被拒绝，但这不是完整 bitemporal engine。
11. **是否支持增量 Graph ChangeSet？** 支持 revision-bound 纯 apply：显式 add/update/supersede/remove buckets、stale revision 检测、顺序 revision、幂等 replay，且不覆盖未列出的图状态；它不是持久数据库事务。
12. **旧 Code Map / Business Map 项目是否仍兼容？** 当前 adapter 支持的 Code/Business legacy payload 与 fixtures 可双向无损 round-trip，旧实现继续读取原格式；不承诺任意未知历史格式自动迁移。
13. **普通任务是否仍不强制加载 Map？** 是。普通 Scope audit 的 Graph load/query 均为 0；显式 `graph_edge` evidence 才在 Scope 中按需加载最小 Graph artifact/core，Map adapter 只在对应 domain intent 使用。
14. **是否没有引入 Neo4j/GraphRAG/embedding 等额外依赖？** 是。实现只使用 Python 标准库、JSON/JSONL 和本地 SQLite；没有外部图数据库、向量服务或 embedding API。
15. **Scope Runtime 性能是否没有明显回退？** 热路径没有：final audit 仍为 6 个 Git subprocess、72 次 fixture hash、0 次 repository walk。Wrapper 因新增 4 个安全用例从 187.760s 到 218.3s；按用例归一仅约 +3.35%。

## Verification provenance

- `py -3 scripts/run_wizard_scope_lock_selftest.py` — PASS, 36 cases, 218.3s.
- `py -3 scripts/runtime_perf_selftest.py --format json` — PASS; final audit Git 6 / hash 72 / walk 0.
- `py -3 scripts/run_autonomy_pressure_selftest.py` — PASS, 13 scenarios, ordinary user interactions 0.
- `py -3 scripts/run_verification_gate_selftest.py` — PASS, 23 contracts + deployed copy, 131.7s.
- `powershell -NoProfile -ExecutionPolicy Bypass -File wuyong-code-map/scripts/self-test.ps1` — PASS.
- `powershell -NoProfile -ExecutionPolicy Bypass -File wuyong-business-map/selftests/run-selftest.ps1` — PASS; symlink boundary SKIP because platform privilege is unavailable.
- `py -3 scripts/run_all_checks_protected.py --mode quick --format json --summary-only --progress never` — PASS, 27 PASS / 1 platform SKIP / 0 failures or timeouts, latest 49.8s (repeat 44.8s).
- `py -3 scripts/run_all_checks_protected.py --mode full --format json --summary-only --progress never` — PASS, 105 PASS / 1 platform SKIP / 0 failures or timeouts, 1082.0s.
- `validate_skills.py` — no errors; Windows host reported expected warnings because bash/sh is unavailable.

The final Scope Audit, commit SHA, push verification and clean-tree evidence are supplied by the final handoff.
