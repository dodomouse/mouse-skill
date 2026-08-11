# Business Knowledge Correctness Hardening Final Report

```yaml
starting_commit: e24c174ecd285b806482507bf6c15a6b81f4c4a6
ending_commit: SELF
branch: main

fixes:
  topic_identity:
    same_label_merge_removed: true
    explicit_identity_merge: true
    explicit_relation_merge: true
    rename_semantics: "Explicit conceptual identity remains stable across node rename; fallback identity is bound to the stable Business Map node identity."
    relation_matching: "Exact equivalence relation allowlist; substring matches do not merge topics."
    representative_selection: "Explicit conceptual identity wins, followed by deterministic canonical-key/entity-id ordering."

  cli_status:
    research_required_exit_code: 0
    partial_exit_code: 0
    blocked_exit_code: 2

  normative:
    english: preserved
    chinese: "必须、应当、不得、禁止、严禁、不允许、不可 and conservative 应/不应 forms"
    false_positive_guards: "对应、响应、适应 do not match merely because they contain 应."
    tier_a_gate: preserved
    industry_reference_guard: preserved_non_normative

  url:
    ref_preserved: true
    ref_src_removed: true
    utm_removed: true
    semantic_query_preserved: true

foundation:
  business_map_dependency: preserved
  business_map_read_only: true
  default_output: "<cwd>/business-knowledge"
  research_loop: preserved
  L3: preserved
  L4: preserved
  synthesis: preserved
  html: preserved
  review_pack: preserved
  graph_ir: reused_unchanged

tests:
  business_knowledge_selftest: "PASS (47/47)"
  independent_review: "PASS; no blocking/high findings after two review-driven fixes"
  route_engine: PASS
  routing_consistency: PASS
  trigger_eval: PASS
  validate_skills: PASS
  validate_skill_capabilities: PASS
  version_verify: PASS
  internal_module_registry: PASS
  skill_capability_registry: PASS
  wizard_scope_lock: PASS
  verification_gate: PASS
  workflow_runtime: PASS
quick:
  status: PASS
  passed: 30
  skipped: 0
  failed: 0
full:
  status: PASS
  passed: 105
  skipped: 4
  failed: 0
  legal_skips:
    - codexmgr-web-localonly-selftest
    - codexmgr-api-test-helpers-selftest
    - codexmgr-api-security-selftest
    - install-scope-windows-selftest

residual_risks:
  - "The existing strict SHA-256 evidence contract is unchanged; digest field naming precision remains a possible future clarification, outside this patch."
  - "Real-product knowledge quality must be evaluated against an actual Business Map and Web research run; no foundation expansion was added here."

commit: "SELF (the commit containing this report)"
push: "origin/main; verified during final handoff"
working_tree: "clean after commit and push"
```

No project map was updated because this patch changes local correctness guards only; the frozen Business Knowledge architecture, capability topology, and user-visible workflow remain unchanged.
