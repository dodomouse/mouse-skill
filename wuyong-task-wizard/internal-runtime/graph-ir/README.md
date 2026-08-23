# Unified Graph IR v1

This directory owns the cluster's single internal graph representation. It is
an internal library, not a public Skill or a registered lazy-load Module.

`unified_graph_ir.py` is the canonical implementation and
`unified-graph-ir-v1.schema.json` is its serialization contract. Code Map and
Business Map keep their domain semantics in adapters; they must not copy the
validator or dataclasses.

The core separates a stable evidence `source_identity` from content-addressed
Evidence Observation IDs. New producers use `stable_source_identity(...)`, which
excludes capture semantics. `stable_evidence_id(...)` remains byte-compatible
for legacy callers only. `stable_evidence_observation_id(...)` binds source
identity, digest, commit, capture method and extractor/version while excluding
capture time, summary and display-oriented source version. Legacy v1 evidence
without `source_identity` is read as `source_identity=id`.

The core provides stable content-addressed identities, evidence and temporal
validation, atomic revision-bound changesets, idempotent replay, deterministic
keyword/traversal retrieval, provenance-preserving projections, JSON/JSONL and
SQLite indexing. SQLite publication is atomic and fails when the target exists
unless the caller explicitly passes `replace=True`. Projections and indexes are rebuildable and never become the
source of truth. It intentionally has no external database, embedding model,
or GraphRAG execution dependency.

`GraphChangeSet.add_evidence` can publish a new observation in the same revision
as nodes or edges that reference it. Evidence participates in the changeset
digest and replay/conflict rules: the same ID and payload is a no-op, while the
same ID with different content conflicts. Removing a node never hides an
implicit cascade: every existing incident edge must be listed in `remove_edges`.

`confirmed_absence` requires a structured query assurance receipt whose graph
identity, revision, canonical digest, coverage/freshness checks, evidence
digests and receipt digest all validate. The deprecated `assurance_verified`
boolean is diagnostic-only and cannot authorize an absence claim; public CLI
queries remain conservative because they cannot inject an assurance receipt.

Installed adapters resolve this directory from the installed sibling
`wuyong-task-wizard`; repository adapters use the same path anchored from their
own file location. Missing or invalid canonical core is an explicit error, not
a fallback copy.
