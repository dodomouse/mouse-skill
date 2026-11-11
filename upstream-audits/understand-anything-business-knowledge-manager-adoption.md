# Upstream Audit: Understand-Anything Business Knowledge Manager Adoption

## Source Metadata

- source name: Understand-Anything
- source type: external reference project
- review mode: concept-level no-vendor intake requested by user
- review date: 2026-06-12
- local action: create new Wuyong skill, no source copy

## Short Summary

Understand-Anything is treated only as an external reference for graph-first understanding concepts. The local adoption is an original `wuyong-*` skill for generic business knowledge base governance.

## Claim Map

- claim: code, documents, and knowledge bases can be projected as graph structures.
  source: user-provided task requirement
  local status: adopted as generic idea
- claim: source, knowledge page, schema / ontology, index / log should be separated.
  source: user-provided task requirement
  local status: adopted as governance rule
- claim: graph must be referentially validated.
  source: user-provided task requirement
  local status: adopted as deterministic validation rule

## Adoption Matrix

| Idea | Decision | Local Mapping |
| --- | --- | --- |
| graph-first understanding | adopt | `graph-build-rules.md`, `business_graph_validate.py` |
| deterministic manifest before implicit relationships | adopt | graph manifest and validation rules |
| guided tour from graph/index | defer | future proposal only |
| dashboard / explorer | reject as fact source | explorer is projection only |
| private upstream directory as main format | reject | target KB config remains source of layout |

## Adopted Ideas

- graph-first understanding
- source / page / schema separation
- deterministic manifest
- graph validation
- domain graph and guided tour as derived projections

## Rejected Ideas

- installing external tool
- copying source, prompt, dashboard, plugin metadata, installer, or private data format
- creating `.understand-anything/` as primary local format
- adding external runtime dependency

## No-Vendor Decision

```yaml
decision: create-new-wuyong-skill
new_skill: wuyong-business-knowledge-manager
vendor_policy: no-vendor
install_external_tool: false
copy_external_source: false
```

## Local Implementation Mapping

- Skill source: `wuyong-business-knowledge-manager/`
- Registry: `wuyong-skill-versions.md`
- Validation scripts: `wuyong-business-knowledge-manager/scripts/`
- Fixture selftest: `wuyong-business-knowledge-manager/selftests/`

## Risks

- Concept-level adoption can drift if future work copies upstream implementation details.
- A target knowledge base may have a different native schema; adapters must remain proposal-first.
- Graph projections may be mistaken for facts unless source and claim rules stay enforced.

## Follow-up

- Re-audit upstream metadata before any future compatibility adapter.
- Keep source copy, dashboard copy, prompt copy and installer copy blocked by default.

## 2026-11-05 Re-review

Observed upstream revision: `4e6d3299017a7432da15957874992837a315c5b4` (2026-10-26).
The latest stable release remains `v2.9.0`; package version `2.9.8` on main is not a formal release.
[Fixed comparison](https://github.com/Egonex-AI/Understand-Anything/compare/f2d0164f72fe678805c34245a6df36acededfebd...4e6d3299017a7432da15957874992837a315c5b4).

Adopt only the applicable relative-import correctness idea as original Code Map code. The AST extractor now retains
relative level and imported names without reading the referenced package. The Makefile change does not apply because
there is no local Makefile parser. No Business Map governance, third-party runtime, private format or installation is added.

## 2026-11-11 Re-review

Observed upstream revision: `532a2e97dc007104f9a1b8d11b6cc16ae7c8cd3a`; latest formal release remains `v2.9.0`.
The [fixed README](https://github.com/Egonex-AI/Understand-Anything/blob/532a2e97dc007104f9a1b8d11b6cc16ae7c8cd3a/README.md)
describes knowledge-base parsing, semantic search, domain projections and the `.ua` data layout.
These remain reference concepts. No upstream prompt, plugin, dashboard, hook, runtime or private layout is copied;
Code Map, Business Map and Architecture keep their existing fact ownership and deterministic contracts.
