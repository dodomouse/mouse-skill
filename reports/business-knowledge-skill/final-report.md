# Business Knowledge Skill Final Report

> `SELF` 表示“包含本报告的最终提交”。不可预先写入自引用的提交 SHA；最终交付会提供
> `git rev-parse HEAD`、`origin/main` 与 clean working tree 的实际结果。

```yaml
starting_commit: 19c8d04b5e619002ef99cf58e0ff840c28a25bb5
ending_commit: SELF
branch: main

skill:
  name: wuyong-business-knowledge
  version: 1.0.0
  discoverable: true
  public_menu_visible: false

dependency:
  business_map_required: true
  explicit_path: "--business-map-root has highest priority; invalid explicit roots fail without fallback"
  cwd_auto_discovery: "Path.cwd(); prefer <cwd>/.business-map, otherwise require one unique nested canonical root"
  missing_behavior: "blocked/business_map_required; zero Knowledge writes; no bootstrap or web research"
  ambiguous_behavior: "blocked/business_map_ambiguous with deterministic sorted candidates"

output:
  default_root: "<cwd>/business-knowledge/"
  explicit_root: "--output-root; repository-external only when explicitly named"
  html_primary_view: true
  structured_fact_layer: "JSON / JSONL / wuyong-graph-ir/v1"

research:
  web_required: "research/update-research fail with blocked/web_research_unavailable without Host-opened evidence"
  research_matrix: "10 dimensions scored 0 missing / 1 basic / 2 review-usable evidence-backed"
  question_tree: "Business Entity -> Knowledge Dimension -> Research Question -> Query Family"
  source_tiers: "A primary/normative; B authoritative engineering; C strong secondary; D anecdotal/lead only"
  claim_model: "Source -> Claim -> Knowledge Entity -> HTML, with source and topic closure validation"
  conflict_model: "explicit conflicts.jsonl; critical unresolved conflicts block L3"
  temporal_model: "observed_at, valid_from, valid_to, superseded_by, conflicts_with"
  stop_rule: "target coverage and readiness, no critical gap/conflict, adequate support, diminishing return"

knowledge_levels:
  L0: Unknown
  L1: Glossary
  L2: Engineering Context
  L3: Review Ready
  L4: Domain Expert Reference

review_ready:
  critical_dimensions: [business_rules, failure_modes, edge_cases, testing]
  coverage_gate: ">= 80%, all critical dimensions=2, no critical gaps/conflicts, no refresh_required evidence"

html:
  index: "Business Knowledge Dashboard projected from coverage.json"
  domains: true
  topics: true
  review_mode: "Reading/Review toggle and ?mode=review"
  search: "offline search-index.json plus parity-validated assets/search-data.js"
  coverage: "dashboard and reports/coverage.html"
  evidence: "source/claim anchors, tier, publisher, retrieval date and URL"
  offline_readable: "plain HTML/CSS/vanilla JS; file://; no CDN/npm/server dependency"

review_pack:
  business_rules: true
  invariants: true
  failure_modes: true
  edge_cases: true
  acceptance_rules: true

graph:
  graph_ir_reused: wuyong-graph-ir/v1
  graph_core_changed: false

business_map:
  read_only: true
  adoption_proposal: "reports/business-map-adoption-proposals.jsonl only; no direct Business Map mutation"

routing:
  explicit_invocation: "$wuyong-business-knowledge normalizes into the Wizard business-knowledge route"
  automatic_intents: "only explicit domain-research/knowledge-library intents; ordinary README/bug/refactor/path mentions are negative cases"

tests:
  business_knowledge_selftest: "18/18 PASS"
  independent_negative_review: "PASS: search-data parity, no_touch child overlap, Tier D, claim/topic closure, atomic publish and dangling links"
  route_routing_autonomy: PASS
  validate_skills: "PASS with PowerShell-unavailable warnings on macOS"
  versions_capabilities_registries: PASS
  wizard_scope_lock: PASS
  verification_gate: PASS
  workflow_runtime: PASS
  quick: "30 PASS / 0 SKIP / 0 FAIL"
  full: "105 PASS / 4 platform-or-optional SKIP / 0 FAIL; 109 reported top-level checks"

performance:
  business_map_discovery: "bounded to cwd, pruned generated/volatile roots, no symlink traversal; reports directories_scanned and candidate_count"
  html_generation: "static stdlib renderer, staged tree validation and atomic directory publish; no npm/frontend framework"
  research_parallelism: "Wizard adaptive-safe-overlap only; no scheduler or new runtime"

residual_risks:
  - "Windows install-scope syntax execution was platform-SKIP on macOS; static Windows boundary tests passed."
  - "Real research quality depends on the Host supplying opened public sources; the deterministic gate refuses snippets/model memory but does not create a browser runtime."
  - "L4 remains optional and coverage-driven; unresolved primary-source or version conflicts correctly leave topics below Review Ready."

forbidden_infrastructure:
  graph_database: false
  embedding: false
  vector_database: false
  graphrag: false
  scheduler: false
  new_agent_runtime: false
  second_graph_infrastructure: false

ordinary_user_interactions: 0
commit: SELF
push: "origin/main; verified in final handoff"
working_tree: "post-push clean check recorded in final handoff"
```

## Architecture boundary

```text
Business Map (Project Business Truth, read-only)
    -> Business Knowledge (External Domain Knowledge)
       Source -> Claim -> Review Knowledge
       -> JSON/JSONL/Graph IR fact layer
       -> offline HTML projection
       -> Review Pack
    -> Code Map (Implementation Truth)
    -> Business-Correctness Review
```

The Skill deliberately does not create an encyclopedia, mutate Business Map, or introduce Graph DB,
embedding/vector storage, GraphRAG, SaaS, Scheduler, a second Graph core, or a new Agent Runtime.
