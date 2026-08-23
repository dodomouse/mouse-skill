# code-review-graph Reference

## Identity

- upstream: `https://github.com/tirth8205/code-review-graph`
- reviewed revision: `2c6dae32643572ee528eb9b77dbcc17f58f3a8c9`
- license: MIT at the reviewed revision
- vendor policy: no-vendor
- local owner: `wuyong-code-map`

## Adopted Scope

Mouse Skill absorbs four general graph-maintenance ideas: content-hash no-op, bounded reverse-dependent reparse,
explicit incident-edge deletion receipts, and strict external-provider candidate intake. The implementation is
local and provider-neutral; no upstream source or private data format becomes a fact source.

## Excluded Scope

- no upstream package installation or execution;
- no MCP configuration, repository Hook, editor integration or prompt injection;
- no copied parser, SQLite schema, dashboard, Skill, installer or package metadata;
- no community/risk heuristic promoted to business boundary or Verification truth;
- no automatic network access.

## Local Mapping

- incremental update: `wuyong-code-map/scripts/code_map_update.py`
- provider intake: `wuyong-code-map/scripts/external_graph_provider_intake.py`
- provider manifest schema: `wuyong-code-map/templates/external-graph-provider-intake.schema.json`
- provenance and rationale: `upstream-audits/code-review-graph-adoption.md`

SQLite and other query projections remain reconstructible indexes. Canonical Code Map/Unified Graph IR evidence,
freshness and confidence rules remain authoritative.
