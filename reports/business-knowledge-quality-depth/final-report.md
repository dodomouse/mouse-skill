# Business Knowledge Research Quality & HTML Depth Patch

```yaml
starting_commit: b9bfb3cdd9c3083cec7fa5fd64a98b7c2a66dfe0
ending_commit: SELF (this report is committed with the implementation)
branch: main

foundation_preserved:
  business_map_required: true
  business_map_access: read_only
  explicit_business_map_root_priority: true
  cwd_default_and_unique_nested_discovery: true
  missing_or_ambiguous_fail_closed: true
  default_output_root: <cwd>/business-knowledge
  structured_fact_layer_authoritative: true
  html_is_derived_primary_human_view: true
  graph_ir_core_changed: false

topic_model:
  standalone: review-relevant independent research and HTML lifecycle
  supporting: concepts, actors, inputs, outputs, states and substeps linked to a standalone topic
  excluded: source/claim/alias/generated and non-review-relevant helper nodes
  consolidation: stable namespace plus explicit conceptual identity or Business Map relationship; one Topic links to N Business Map nodes
  stable_identity: canonical topic key survives Business Map node-id rename when conceptual identity is stable

domain_taxonomy:
  business_map_driven: hierarchy/domain/category and belongs_to/part_of relations take priority
  derived_navigation: deterministic navigation metadata, never represented as an external verified claim
  general_fallback: Project Domain only when no meaningful type or hierarchy is available

research:
  gap_driven: coverage, critical gaps, conflicts, freshness, current-sensitive claims and support diversity
  concrete_question_tree: Business Map facts and relationships are combined with the missing dimensions
  real_query_families: typed, searchable query strings with normalized deduplication
  query_evolution: parent_query_id, derived_from_source_id and reason are retained
  multi_round: Host performs Web research; Python plans, ingests, recalculates and emits the next packet
  next_research_packet: compact topic context, gaps, questions, queries, preferred source types and duplicate guards
  stop_rule: target coverage + no critical gap/conflict + adequate critical support + no material review knowledge added

source_integrity:
  source_tiers: A/B/C/D retained
  strict_digest: new evidence requires sha256:<64 lowercase hex> or a verified excerpt digest
  excerpt_digest: SHA-256 is recomputed over the UTF-8 relevant excerpt
  legacy_digest: readable as legacy_unverified without silently claiming verified integrity
  temporal_validation: ISO-8601 Date or Datetime parsing, ordering and supersession closure
  freshness_classes: stable_standard, active_standard, regulation, active_software_docs, active_product_docs, academic_paper, engineering_reference, anecdotal
  current_sensitive: prioritized for refresh and blocked from current readiness when its source requires refresh

readiness:
  L3: deterministic >=80 percent gate with critical rules/failures/edges/testing, complete Review Pack, no critical conflict or stale support
  L4: Topic-specific Expert Depth gate with verified claim ids; ordinary complete L3 remains L3
  not_applicable: structured reason and optional evidence; excluded from denominator rather than scored zero or two

synthesis:
  fact_source: derived projection only; claims and sources remain authoritative
  supporting_claim_closure: every factual article section must close to same-topic claims
  overview: supported
  concepts: supported
  domain_model: supported
  flow: supported
  rationale: supported
  examples: supported and illustrative examples are labeled
  misunderstandings: supported

html:
  topic_article_depth: overview, review relevance, concepts, model, flow, rationale, rules, failures, edges, testing, examples, misunderstandings and evidence
  reading_mode: narrative-first navigation and section priority
  review_mode: rules/invariants/failures/edges/compatibility/acceptance/conflicts/gaps priority
  relationship_graph: inline SVG only from recorded relationships
  flow_diagram: inline SVG only from claim-bound normal_flow steps
  domain_pages: taxonomy overview, topics, relationships, coverage, standards, rules, failures and gaps
  search: article synthesis, aliases, rules, failures, standards and acceptance with section type/authority/snippet
  offline: plain HTML/CSS/vanilla JS with embedded search-data.js; no CDN or fetch dependency

review_pack:
  authority_classification: normative, authoritative_engineering, corroborated_practice, industry_reference, anecdotal/advisory
  advisory_vs_authoritative: per-category classified groups plus topic-wide authority groups
  normative_severity_separate_from_review_severity: true

update:
  true_incremental_update: plan changes, research packet, evidence ingest, render and validate are distinct phases
  stale_detection: version/digest changes, freshness class and current sensitivity
  research_required: returned when Host evidence is absent or remaining gaps/conflicts/staleness need another round
  update_research_alias: compatibility alias to update

tests:
  business_knowledge_selftest: PASS (30 deterministic checks, including 7 independent-review adversarial regressions)
  realistic_fixture: Device Discovery with Tier A RFC, Tier B engineering and Tier C industry sources
  independent_review: 7 high findings reproduced, fixed and converted to passing regression tests; no unresolved blocking/high finding
  targeted_route_registry_scope_workflow: PASS
  validation_warnings: PowerShell syntax checks skipped because PowerShell is unavailable on this macOS host
quick:
  command: python3 scripts/run_all_checks.py --mode quick --format json --summary-only
  result: PASS (30 passed, 0 skipped, 0 failed)
full:
  command: python3 scripts/run_all_checks.py --mode full --format json --summary-only
  result: PASS (105 passed, 4 skipped, 0 failed; 109 reported checks)
  skips: [codexmgr-web-localonly-selftest, codexmgr-api-test-helpers-selftest, codexmgr-api-security-selftest, install-scope-windows-selftest]

residual_risks:
  - This patch validates a realistic deterministic fixture but does not perform live external research against a user's real Business Map; that is the explicitly intended next product-quality stage.
  - Windows PowerShell/install behavior remains platform-skipped on this macOS host; shared deterministic validators and the macOS suite pass.
  - Derived navigation is intentionally conservative when a Business Map has neither hierarchy nor meaningful entity type.

commit: pending at report generation; see ending_commit/SELF in Git history
push: pending at report generation; final task response records origin/main verification
working_tree: expected clean after commit and push
```

## Architecture boundary

```text
Business Map (read only)
  -> Topic selection / consolidation / taxonomy
  -> Knowledge gaps / concrete questions / Host Web research rounds
  -> Source -> Claim -> Topic Synthesis
  -> L3 Review Ready / optional L4 Expert Depth
  -> structured facts -> HTML Knowledge Articles + authority-aware Review Pack
```

No Graph DB, embedding/vector database, GraphRAG, SaaS, Scheduler, Task Graph, new Agent Runtime,
second Business Map parser, second Source system or new Graph core was added.
