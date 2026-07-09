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
