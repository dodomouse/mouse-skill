# Foundation Correctness Patch

```yaml
starting_commit: 6ae2b092e3ed596f558273a199534d6e1f5407bd
ending_commit: SELF  # immutable SHA is supplied by the final handoff
branch: main

business_identity:
  before: explicit canonical_key was computed but legacy_id still participated in stable node identity
  after: explicit canonical_key is the namespace+type entity identity input; legacy_id is round-trip metadata only
  canonical_key_stable_id_test:
    legacy_id_rename_same_key: pass
    canonical_key_change_new_id: pass
    canonical_collision: fail_closed_in_both_input_orders

graph_evidence:
  source_identity_model: stable_source_identity(namespace, source_uri, source_path), independent of capture and revision
  evidence_observation_model: observation ID binds source identity, digest, commit and capture/extractor semantics; captured_at, summary and source_version are excluded
  changeset_add_evidence: add_evidence is schema/dataclass/digest material and is visible while same-revision node/edge references are validated
  idempotent_replay: same changeset ID+digest is a no-op replay; identical pre-existing evidence payload is not duplicated
  evidence_conflict_test: same evidence ID with different payload is ChangeSetConflictError
  explicit_incident_edge_removal: remove_nodes rejects every undeclared existing incident edge; explicit node+edge removal passes

code_reference:
  previous_false_positive: a target elsewhere in the file could satisfy a claimed single-line locator
  exact_span_model: path#Lx, path:x, path#Lx-Ly and structured path/start_line/end_line normalize to one bounded locator
  python_ast_relation: Python calls/imports/inherits/implements/references/reads/writes/uses validate AST nodes contained by the declared span
  fallback_relation: other languages use comment-stripped bounded text with relation-specific call/import/include/inheritance/read-write patterns
  negative_tests:
    target_only_elsewhere: rejected
    call_only_in_comment: rejected
    invalid_relation: rejected

completion:
  missing_verification: action=verify; stop_modifying=true
  failed_verification: explicit failed, or canonical partial with current live nonzero command/oracle-fail evidence, yields action=fix_from_verification_evidence; stop_modifying=false
  passed_verification: completion remains conditional on all immutable user acceptance PASS evidence and a non-empty result
  acceptance_missing: action=verify; stop_modifying=true
  acceptance_failed: when Scope/Verification is not blocked or timed out, action=fix_from_verification_evidence; stop_modifying=false
  blocked_or_timeout: action=stop; stop_modifying=true; precedence_over_acceptance_failure=true
  task_complete: action=stop; stop_modifying=true; session closed
  follow_up_after_close: append-only follow_up_findings remains allowed; every other contract change remains rejected

performance:
  scope_git_processes: {correctness_patch_task_start: 6, final: 6}
  scope_hashes: {correctness_patch_task_start: 72, final: 72}
  repository_walks: 0
  scope_wrapper: {cases: 37, elapsed_seconds: 244.0, status: pass}
  quick: {status: pass, checks: 28, passed: 27, platform_skipped: 1, failed: 0, timeout: 0, elapsed_seconds: 43.8}
  full: {status: pass, checks: 106, passed: 105, platform_skipped: 1, failed: 0, timeout: 0, elapsed_seconds: 1062.2}

unchanged_boundaries:
  dirty_waiver: absent
  authorize_path: absent
  authorize_expansion: absent
  ordinary_user_interactions: 0
  force_push: blocked
  pr_creation: blocked
  no_touch: blocked
  repository_escape: blocked
  secret: raw export blocked
  production_change: unrequested action gated
  payment_or_external_cost: unrequested action gated
  irreversible_external_action: unrequested action gated
  supporting_file_pre_authorization: absent

not_implemented:
  - semantic non-goal engine
  - GraphRAG
  - external graph DB
  - embeddings
  - additional language extractors
  - Workflow task graph

tests:
  scope_wrapper: 37/37 pass
  runtime_perf: pass; create Git6/hash71, final Git6/hash72/walk0, reclassify Git0
  graph_ir: 6/6 pass
  business_graph_adapter: pass; 17 nodes/12 edges/13 evidence/6 bridge types
  autonomy_pressure: 13 scenarios pass; ordinary user_interactions=0
  versions_capabilities_registries: pass
  quick: 27 pass / 1 platform skip / 0 fail / 0 timeout
  full: 105 pass / 1 platform skip / 0 fail / 0 timeout; 1062.2s
residual_risks:
  - Existing legacy/domain adapters may continue emitting legacy source-level evidence IDs through stable_evidence_id; Graph IR now supports observation IDs without forcing an unrelated bulk migration.
  - Legacy Business records without explicit canonical_key retain legacy_id fallback compatibility and are not rename-stable until migrated.
  - Non-Python relation validation is bounded deterministic text evidence, not a complete parser; Python alone uses the existing standard-library AST path.
  - partial verification enters repair only with current live nonzero failure evidence; otherwise it remains verify/stop.
commit: SELF
push: supplied by final handoff
working_tree: pending final commit/push handoff
```

## 验证记录

- `py -3 scripts/run_wizard_scope_lock_selftest.py`：37/37 PASS，244.0s。
- `py -3 scripts/runtime_perf_selftest.py`：PASS；Final Audit Git 6 / hash 72 / walk 0。
- `py -3 wuyong-code-map/scripts/unified_graph_selftest.py`：6/6 PASS。
- `py -3 wuyong-business-map/scripts/business_graph_ir_adapter_selftest.py`：PASS。
- `py -3 scripts/run_autonomy_pressure_selftest.py`：13 scenarios PASS，ordinary interactions 0。
- `validate_skills`：0 error；Windows 无 bash/sh 的 shell syntax checks 为明确 WARN。
- Protected Quick：27 PASS、1 Windows path-boundary privilege SKIP、0 FAIL、0 timeout，43.8s。
- Protected Full：105 PASS、1 个 Windows path-boundary privilege SKIP、0 FAIL、0 timeout，1062.2s。

## 十五项回答

1. **Business node stable ID 是否真正使用 canonical key？** 是；存在显式 key 时由 namespace、type、canonical key 派生。
2. **legacy ID 改变但 canonical key 不变时，ID 是否稳定？** 是；node、alias 和 canonical endpoint relation 回归均保持稳定。
3. **Source identity 和 Evidence Observation 是否已经区分？** 是；Graph IR 提供独立 source helper、observation helper 和 Evidence.source_identity。
4. **ChangeSet 是否可同时新增 Evidence + Node/Edge？** 是；`add_evidence` 先进入 candidate evidence set，再校验同批事实引用。
5. **新 Evidence 是否参与 changeset digest？** 是。
6. **同 Evidence ID 不同内容是否阻断？** 是，抛出 ChangeSetConflictError。
7. **删除 Node 是否仍隐式删除未声明 Edge？** 否；缺少显式 incident `remove_edges` 会冲突。
8. **code_reference 是否只验证声明 span？** 是。
9. **整文件其他位置的 target 是否还能骗过证据？** 不能。
10. **relation=calls 是否有 relation-specific 验证？** 是；AST call 或去注释后有界调用语法。
11. **Python 是否优先使用 AST？** 是；可解析 Python 不回退全文搜索。
12. **Verification missing 是否 action=verify？** 是，并停止继续写代码。
13. **Verification failed 是否允许依据失败证据修复？** 是，action=fix_from_verification_evidence 且 stop_modifying=false，仍受原 Kernel/Scope 约束。
14. **Verification 与 Acceptance PASS 后是否明确 STOP？** 是；还要求非空 completion result 与最终 in_scope。
15. **Scope Git/hash/walk 是否无回退？** 是；Final Audit 保持 Git 6、hash 72、walk 0。
