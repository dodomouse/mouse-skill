# Deterministic Runtime Performance & Complexity Reduction — Final Report

```yaml
starting_commit: 981f76f8d88f617b98227216168f738a3ae9d7c5
ending_commit: SELF
branch: main

semantic_changes:
  expected: frozen Scope/Policy/Verification/Workflow safety semantics unchanged; Resume latest-incomplete risk corrected within the requested contract
  actual: no frozen boundary weakened; same-repository/same-branch distinct goals without dominance now return ambiguity instead of recency-only selection

scope:
  main_bottlenecks_found:
    - repeated Session/Git identity and workspace observations
    - unbounded ignored enumeration followed by volatile file SHA
    - duplicate embedded/root Scope fixtures
  optimizations:
    - current-v5 zero-Git fast load; legacy migrate-once slow path
    - one request-local WorkspaceObservation per audit phase and zero-scan reclassification
    - known volatile ignored Git pathspec pruning plus bounded no_touch query
    - repository active-write index with canonical Session revalidation and crash-safe index/Session ordering
  git_calls_before: 13
  git_calls_after: 6
  scans_before: one full observation per final audit plus duplicated wrapper observations
  scans_after: one full observation per final audit; duplicate wrapper/reclassification observations removed
  hash_operations_before: 622
  hash_operations_after: 72
  elapsed_before: 794.799s
  elapsed_after: 187.760s

verification:
  duplicated_layers_removed:
    - deployed Gate full mirror replaced by thin loader
    - trusted Gate no longer reinterprets canonical FinalScopeAudit
    - generated reclassification no longer performs a full Git observation
    - runner no longer rereads evidence immediately after writing it
  elapsed_before: 272.898s
  elapsed_after: 126.790s

workflow:
  simplifications:
    - one authoritative integrity validation per mutation transaction
    - export resume packet state load reduced from two to one
    - next-action consumes already validated state
    - recovery thresholds remain advisory and are interpreted at the recovery decision point
  elapsed_before: 26.725s
  elapsed_after: 23.109s

resume:
  candidate_selection_changes: secure metadata inventory -> evidence shortlist -> canonical validation; no persistent index
  latest_incomplete_risk_fixed: true
  workspace_observations_before: 2
  workspace_observations_after: 1
  elapsed_before: 30.626s
  elapsed_after: 23.038s

legacy:
  moved_out_of_hot_path:
    - pre-v5 Scope migration, persisted once as v5
  removed:
    - obsolete Workflow skill.capability.json.source with no generator or production consumer
    - large deployed Verification Gate logic mirror
  retained_and_reason:
    - legacy Scope reader for real old Sessions
    - Workflow 10/3/2 schema projections for persisted-state compatibility
    - independent review provenance for explicit reviewer != implementer and fixed-diff binding

tests:
  duplicate_checks_removed: 10 leaf invocations; Quick 72 -> 28
  quick_before: wall clock not retained at reference commit
  quick_after: 41.449s; 27 PASS, 1 expected Windows SKIP
  full_before: 2107.2s
  full_first_attempt: 972.150s; FAIL (101 pass, 1 skip, 4 stale contract/measurement projections), no timeout; four targeted reruns now PASS
  full_after: 1046.962s; PASS (105 pass, 1 expected Windows skip, 0 fail, 0 timeout); improvement 50.32%

behavior_regression:
  ordinary_local_confirmations: 0
  dirty_waiver: absent
  support_file_pre_authorization: absent
  verification_host_capability: not required for ordinary PASS
  force_push: block preserved
  pr_creation: block preserved
  repository_escape: block preserved
  no_touch: block preserved
  secret_boundary: block preserved
  production_payment_irreversible: needs_user_decision/block preserved

residual_performance_bottlenecks:
  - ordinary Verification still needs distinct pre/post observations; generated stability needs a third
  - unknown nonvolatile ignored roots still use one repository-level Git enumeration and are content-hashed; known volatile roots are pruned early
  - explicit independent review still uses O(N) git show for changed files
  - all-unfinished Resume candidates still need N+1 secure state validations
  - suite resource locks are process-local and do not coordinate separately launched suites
  - Windows check-version leaf remained a 376-431s long tail in Full and is the largest residual test bottleneck
residual_complexity:
  - Scope canonical LOC grew for profiler, bounded ignored handling, secure active index and crash reconciliation
  - Task Context LOC grew for shortlist validation, ambiguity and workspace observation reuse
  - SafeNet .source/deployed pairs still add static hash/install/maintenance cost
  - a complete per-field schema consumer inventory remains future work
commit: SELF
push_status: immutable evidence supplied by final handoff after this report-containing commit
working_tree_status: immutable evidence supplied by final handoff after push
```

## 必须回答的 15 个问题

1. **Scope 为什么曾达到约 599 秒、且本轮基线达到 794.799 秒？** 每次 Session load/audit 重复启动高延迟 Git（单进程约 0.65–0.85s），ignored tree 全量枚举后对 volatile 内容 hash，并且 wrapper 重放两套大型 fixture；三者乘法放大。
2. **最大三个瓶颈是什么？** 重复 Git/Session 事实采集；ignored volatile enumeration+SHA；wrapper/suite 重复 fixture。
3. **普通 Scope Final Audit 现在多少 Git subprocess？** 6。
4. **会 walk 多少次仓库？** Python filesystem repository walk 为 0；一次 final audit 有 1 次 full Git observation和2个 ignored Git queries。
5. **Clean tracked files 还全量 hash 吗？** 不；Git HEAD 是 clean tracked baseline。
6. **ignored tree 还无界扫描吗？** 已知 build/cache/context/tmp 等 volatile root 在 Git pathspec 枚举前剪枝，`no_touch` 另做定向查询；但未知 nonvolatile ignored 仍由一次 repository-level Git query 枚举并 hash，这是为任务前 ignored hard-boundary evidence 保留的残余瓶颈。
7. **legacy Session migration 离开 current hot path 吗？** 是；current v5 load 为 0 Git，legacy 只迁移一次并 atomic persist 为 v5。
8. **Verification 还重复计算 Scope/Diff 吗？** trusted Gate 不再 reinterpret canonical audit；普通 pre/post 和 generated stability 是不同一致性时点的必要 observation，不是重复真相。
9. **Workflow 还有多层 normalize/save/reconcile 吗？** canonical save/reconcile truth 已单一；bridge/loop 仍保留少量旧 schema normalization，但没有第二套保存或对账 authority。
10. **Resume 为每个历史任务完整加载 workflow state 吗？** 有 unfinished shortlist 时不会为 completed history 全载；每个 snapshot envelope 仍安全读，shortlist与最终选中项完整验证。全 unfinished/全 completed 的安全选择仍需验证必要 state。
11. **`.source` 造成明显重复成本吗？** 会造成明确的静态 source-hash、安装体积和 parity 维护成本，但不造成生产 Runtime 双 import或逻辑双跑。无消费者 capability sidecar 已删除；135 对字节 parity，2 对 Scope protected materialization 由正式 sync 验证。
12. **Quick / Full 重复测试减少多少？** 删除 10 次重复 leaf invocation；Quick check `72 → 28`。静态 Full base DAG `106 → 105`；Windows protected Full 附加动态 all-skill aggregate 后实际汇总 106 checks。主要减少嵌套执行内容；最终 wall clock见上表。
13. **普通本地任务用户交互仍为 0 吗？** 是。
14. **Force push、PR、no_touch、secret、生产/支付边界保留吗？** 全部保留；Policy 生产实现未修改，冻结边界回归通过。
15. **哪些复杂性暂不能删？** 真实旧 Session reader、no_touch ignored 定向查询、安全 descriptor/reparse/CAS/lease/atomic replace、显式独立 review provenance、全 unfinished Resume state 验证和 SafeNet protected mirrors；删除它们会损失兼容或 fail-closed 安全。

## Verification evidence

- Scope wrapper：32 tests PASS，187.760s；覆盖 first-register、renewal、close-cleanup 崩溃窗口及 malformed live index fail-closed。
- Verification：23 contract cases + deployed loader PASS，126.790s。
- Workflow：7 groups PASS，Windows bounded-recovery 1 项合法 SKIP，23.109s。
- Task Context：77 tests completed，其中 69 PASS / 8 项平台 SKIP，57.066s。
- Autonomy pressure：13 scenarios PASS，113.888s。
- `runtime_perf_selftest.py` 与 `runtime_complexity_guard.py`：PASS。
- Skill/version/capability/internal registry/skill registry：PASS；Windows 无 bash/sh 的 Unix syntax checks 为明确 warning，不伪报 PASS。
- Quick：27 PASS / 1 Windows path-boundary SKIP / 0 FAIL，41.449s。
- Full 首次最终树尝试：972.150s，101 PASS / 1 SKIP / 4 FAIL；失败均为 stale suite/measurement contract，最小修复后四项定向 PASS。冻结树 protected Full 随后 1046.962s PASS（105 PASS / 1 Windows path-boundary SKIP / 0 FAIL / 0 timeout），较 2107.2s 降低 50.32%。
