# Business Knowledge HTML data contract

## Authority and direction

```text
Business Map (read only)
        ↓
JSON / JSONL facts (authoritative)
        ↓
Source → Claim → Knowledge Entity
        ↓
HTML, search index, review pack, Graph IR (rebuildable projections)
```

Contract version: `wuyong-business-knowledge-html/v1`.

HTML is the primary human view, but is never a fact source. `render` must not
read, scrape, merge, or recover content from existing HTML. Deleting every HTML
page and rendering again from `data/` must reproduce a complete usable site.
Manual additions belong in `data/manual-notes.jsonl` and are displayed as Human
Notes; users do not edit generated pages to establish facts.

## Renderer API

```python
from site_renderer import (
    knowledge_status_envelope,
    load_fact_model,
    render_site,
    validate_staged_site,
)

result = render_site(
    output_root,
    model=None,                       # load output_root/data when omitted
    project_name=None,
    business_map_source=None,
)
```

An in-memory `model` is a mapping whose collection keys match the basenames in
the table below (without `.jsonl`). Missing collections are empty. This keeps
research, validation, CLI orchestration, and rendering decoupled. The return
object contains `status`, `html_contract`, `output_root`, `generated_files`,
`generated_file_count`, and `metrics`.

The renderer first creates a complete private staged snapshot, checks required
projections, internal links and fragments, search-index/search-data parity,
review-pack/coverage closure, Graph IR version, and the semantic HTML shell,
then swaps the whole owned snapshot with rollback on failure. Per-file atomic
replacement is insufficient because it can expose new Graph/search/pages with
an old manifest. A previous `manifest.site_owned_files` list grants
replacement/removal ownership only for those generated paths. Any colliding
file not listed by that manifest causes a hard failure; unrelated user files
are preserved.

## Fact inputs

| Model key | Default fact file | Purpose |
|---|---|---|
| `topics` | `data/research-topics.jsonl` | Topic, priority, knowledge level, coverage and Business Map refs |
| `sources` | `data/sources.jsonl` | External source metadata, tier, version, retrieval and freshness |
| `claims` | `data/claims.jsonl` | Provenance-preserving claims and review relevance |
| `entities` | `data/entities.jsonl` | Knowledge entities and extension types |
| `relationships` | `data/relationships.jsonl` | Knowledge relationships projected into Graph IR/SVG |
| `business_rules` | `data/business-rules.jsonl` | Typed rule registry; merged by ID with claims |
| `invariants` | `data/invariants.jsonl` | Typed invariant registry; merged by ID with claims |
| `failure_modes` | `data/failure-modes.jsonl` | Typed failure registry; merged by ID with claims |
| `edge_cases` | `data/edge-cases.jsonl` | Typed edge-case registry; merged by ID with claims |
| `acceptance_rules` | `data/acceptance-rules.jsonl` | Typed acceptance registry; merged by ID with claims |
| `conflicts` | `data/conflicts.jsonl` | Version/vendor/source conflicts and resolution state |
| `business_map_links` | `data/business-map-links.jsonl` | Topic ↔ Business Map node linkage |
| `manual_notes` | `data/manual-notes.jsonl` | Explicit non-fact Human Notes |
| `coverage` | `data/coverage.json` | Dashboard/report metrics and dimension scores |

`config.json` supplies project and Business Map display metadata;
`manifest.json` supplies incremental ownership and prior generation metadata.
The renderer tolerates extension fields and recognizes stable aliases such as
`topic_id|id`, `title|name|label`, and `source_ids|source_refs`. Producers should
still emit the canonical names below.

### Topic minimum

```json
{
  "topic_id": "device-discovery",
  "canonical_topic_key": "networking/device-discovery",
  "topic_role": "review_subject",
  "title": "Device Discovery",
  "domain": "networking",
  "priority": "critical",
  "target_level": "L3",
  "knowledge_level": "L2",
  "review_ready": false,
  "coverage": {
    "definition": 2,
    "domain_model": 2,
    "business_rules": 2,
    "standards": 2,
    "inputs_outputs": 2,
    "failure_modes": 1,
    "edge_cases": 1,
    "compatibility": 2,
    "testing": 0,
    "industry_reference": 1
  },
  "business_map_node_refs": ["BM-NODE-17"],
  "entity_digest": "sha256:…",
  "why_it_matters_to_code_review": {
    "statement": "A single-interface scan can be code-correct and business-wrong.",
    "claim_refs": ["EDGE-DISCOVERY-004"]
  },
  "gaps": ["Multi-interface acceptance behavior is not verified."],
  "next_research": {
    "trigger": "coverage_gap",
    "remaining_dimensions": ["testing"],
    "critical_questions": ["How is multi-interface discovery accepted?"],
    "required_source_tiers": ["A", "B"]
  },
  "last_researched_at": "2026-08-11T00:00:00Z",
  "source_latest_checked_at": "2026-08-11T00:00:00Z",
  "knowledge_freshness": "current"
}
```

### Claim minimum

```json
{
  "claim_id": "BR-DISCOVERY-001",
  "topic_id": "device-discovery",
  "claim_type": "business_rule",
  "statement": "Discovery and connection are separate states.",
  "source_ids": ["RFC-6762"],
  "verification_status": "verified",
  "confidence": "high",
  "normative": false,
  "observed_at": "2026-08-11T00:00:00Z",
  "valid_from": "",
  "valid_to": "",
  "superseded_by": "",
  "review_impact": "A discovery API must not silently establish a durable session."
}
```

A citation shown in HTML is derived from `claim.source_ids`. A verified claim
with an unknown source is a source-closure error upstream and cannot be made
valid by adding prose to a page. Search-result snippets are discovery material,
not sources, and therefore cannot enter this chain as verified evidence.

### Synthesis and article blocks

Knowledge prose is stored/projected as typed article blocks, not as an
untraceable LLM summary. Every factual block has `block_id`, `topic_id`,
`section`, `claim_refs` and optional presentation text. `claim_refs` must close
to the Claim registry; every referenced Claim must close to opened Sources.
Definition/domain-model prose, normal-flow steps and `why_it_matters` follow the
same rule as rule cards. `manual-notes` are the sole exception and render with a
visible Human Note label; they do not affect coverage or readiness.

A dimension assessed `not_applicable` renders its evidence-backed rationale and
reopen condition. Missing/unknown renders as a Knowledge Gap. The renderer must
never silently omit a required section or turn plan `known/unknown` placeholders
into synthesized knowledge when Claim-backed blocks exist.

## Owned projections

The renderer produces:

- `index.html`: the default Reader View directory and freshness summary;
- `domains/*.html`: Reader View domain summaries, relationship overviews,
  business rules, limitations and readable Sources;
- `topics/*.html`: Reader View Knowledge Articles containing conclusions,
  business explanations, limitations, readable Source titles/links and the
  freshness needed to interpret them, without governance identifiers or review
  fields;
- `review/topics/*.html`: Reviewer/Agent Topic pages with complete Claim/Source
  identifiers, verification status, evidence mapping, gaps, conflicts,
  freshness and Source quality;
- `review/index.html` and the five typed Reviewer/Agent pages;
- `reports/{coverage,gaps,conflicts,freshness,sources}.html`;
- `assets/{site.css,app.js,search.js,search-data.js}`;
- `reader-search-index.json` and embedded `assets/search-data.js` for Reader
  search;
- `search-index.json`, `review/search-index.json` and embedded
  `review/search-data.js` for the complete machine/Reviewer search projection;
- `review/review-pack.json`;
- `graph/graph-ir.json`;
- site ownership fields in `manifest.json`.

`assets/search-data.js` embeds the same sanitized array as
`reader-search-index.json`. `review/search-data.js` embeds the same complete
array as `review/search-index.json`, which also remains equal to the established
root machine `search-index.json`. Browsers often deny `fetch()` between local
`file://` resources, so these small derived scripts make full-text search work
offline without a server. They are projections of one normalized fact model,
not additional fact layers.

The layout uses semantic headings, a keyboard-accessible skip link and search,
table captions, readable contrast, responsive single-column fallback, and a
print stylesheet. Reader View is the default; an explicit link opens the
separate Reviewer/Agent View, and Reviewer pages link back to Reader View. No
page needs a CDN, npm, JavaScript framework, backend, cookie, login, form
submission, or network fetch.

## Knowledge Article contract

The Reader Topic page is the primary human knowledge artifact, not a dashboard
card collection. It presents the business conclusion and explanation, relevant
conditions and expected behavior, known limitations, readable Source titles and
links, and necessary freshness. It must not render Claim/Source internal IDs,
evidence mappings, verification/readiness status, review impact, conflict audit
fields or Business Map governance metadata.

The corresponding Reviewer/Agent Topic page is generated from the same
normalized Topic, Claim, Source, synthesis, gap and conflict records. It retains
stable Claim/Source anchors, verification status, evidence mappings, review
impact, gaps, conflicts, freshness and Source quality. Every Reviewer citation
target exists on that page. Reviewer search URLs, including `#fragment`, must
resolve to generated files and anchors.

Reader search may contain the same factual statements but excludes review
impact, authority and Claim fragments. Reviewer search retains those fields.
The two views may differ only in presentation and governance detail; they must
not invent, drop or alter the underlying business facts. Offline `file://`
navigation, search, citations and cross-view links must work without network
dependencies.

## Review pack

`review/review-pack.json` uses the Skill fact-layer contract
`wuyong-business-knowledge/v1`. Each `entries[]` item is keyed by `topic_id` and
its linked Business Map `entity` refs, and contains:

```text
business_rules
invariants
failure_modes
edge_cases
compatibility
acceptance_rules
critical_gaps
source_refs
```

This is the authoritative machine-consumption interface for a future Business
Map → Business Knowledge → Code Map business-correctness review. It is bound to
the fact/coverage manifest digest; `critical_gaps` comes only from the matching
coverage row, never plan `unknown`. The pack never upgrades topic readiness or
claim verification and is invalid if any topic/entity/claim/source ref fails
closure or its snapshot differs from the fact layer.

## Unified Graph IR

`graph/graph-ir.json` is a validated `wuyong-graph-ir/v1` document with:

```yaml
graph_kind: business
namespace: business-knowledge
```

The renderer dynamically loads the single canonical implementation from the
installed sibling `wuyong-task-wizard/internal-runtime/graph-ir/`. Missing or
wrong-version core is a hard failure. It does not copy the Graph IR validator,
change the core schema, add a graph database, or introduce a second graph
contract. Topic, Source, Claim/BusinessRule/Invariant/FailureMode/EdgeCase/
AcceptanceRule nodes use existing `Node.type`; `supports`, `applies_to`, and
input relationship values use existing `Edge.type`.

The graph is a rebuildable projection. Its evidence observations preserve
source URI, digest, version, capture time, and source identity; Source → Claim →
Topic edges preserve the provenance chain used by the HTML citation UI.

## Validation boundary

`validate_staged_site(stage)` checks projection completeness and integrity only.
The Business Knowledge validation gate remains responsible for semantic facts:

- Business Map dependency and read-only access;
- source and claim closure;
- Tier D normative prohibition and normative Tier A policy;
- coverage matrix and L3 critical-dimension gates;
- unresolved critical conflict gates;
- temporal and freshness rules;
- manifest, graph, search, review-pack and full HTML link integrity.

Validation additionally checks Topic ↔ coverage ↔ Review Pack one-to-one
closure, article claim/source anchors, all search URL/fragment targets,
search-index/search-data parity, projection snapshot digests, evidence-backed
N/A, and L4 expert-gate evidence. Missing coverage is blocked; valid knowledge
below its target is `partial`.

`partial` and `research_required` are successful CLI continuations (exit code
0), while `blocked`, `invalid`, `failed`, and unknown hard errors are non-zero.
This execution contract does not relax projection validation or upgrade any
Topic's knowledge level.

Source links use conservative canonical URLs: remove only known marketing
tracking parameters such as `utm_*`, `fbclid`, `gclid`, and `ref_src`; preserve
semantic parameters such as `ref`, version, revision, branch, language, locale,
profile, document, and id. Topic navigation likewise reflects only explicit
conceptual identity/equivalence consolidation, never same-label inference.

Chinese normative wording is validated under the same Tier A policy as English.
The renderer must not infer normative authority from article prose or promote an
`industry_reference`, even when it quotes vendor-specific words such as “必须”.

Rendering a polished page cannot turn an unverified claim into verified
knowledge or an incomplete topic into L3 Review Ready.

The HTML renderer consumes existing fact/Graph foundations only. It does not
modify Business Map, add a database, vector index, GraphRAG, SaaS, scheduler or
Agent runtime.
