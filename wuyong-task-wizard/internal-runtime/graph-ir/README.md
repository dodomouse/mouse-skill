# Unified Graph IR v1

This directory owns the cluster's single internal graph representation. It is
an internal library, not a public Skill or a registered lazy-load Module.

`unified_graph_ir.py` is the canonical implementation and
`unified-graph-ir-v1.schema.json` is its serialization contract. Code Map and
Business Map keep their domain semantics in adapters; they must not copy the
validator or dataclasses.

The core provides stable content-addressed identities, evidence and temporal
validation, atomic revision-bound changesets, idempotent replay, deterministic
keyword/traversal retrieval, provenance-preserving projections, JSON/JSONL and
SQLite indexing. SQLite publication is atomic and fails when the target exists
unless the caller explicitly passes `replace=True`. Projections and indexes are rebuildable and never become the
source of truth. It intentionally has no external database, embedding model,
or GraphRAG execution dependency.

Installed adapters resolve this directory from the installed sibling
`wuyong-task-wizard`; repository adapters use the same path anchored from their
own file location. Missing or invalid canonical core is an explicit error, not
a fallback copy.
