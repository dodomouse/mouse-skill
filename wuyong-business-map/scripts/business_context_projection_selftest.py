#!/usr/bin/env python3
"""Deterministic regression tests for Business Map CONTEXT projection."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import business_context_projection as projection


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _jsonl(rows: list[dict]) -> str:
    return "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows)


def _source(source_id: str) -> dict:
    return {
        "source_id": source_id,
        "title": f"Reviewed {source_id}",
        "source_type": "internal_doc",
        "source_scope": "internal",
        "usage_scope": "internal_only",
        "evidence_level": "business_verified",
        "review_status": "reviewed",
        "fetch_status": "local_read",
    }


def _sources_yaml(rows: list[dict]) -> str:
    lines = ["sources:"]
    for row in rows:
        first = True
        for key, value in row.items():
            prefix = "  - " if first else "    "
            lines.append(f"{prefix}{key}: {value}")
            first = False
    return "\n".join(lines) + "\n"


def _claim(claim_id: str, text: str) -> dict:
    return {
        "claim_id": claim_id,
        "claim_text": text,
        "claim_type": "concept",
        "source_ids": ["SRC-IDENTITY"],
        "review_status": "reviewed",
        "business_verified": True,
    }


def _base_files(root: Path, *, populated: bool) -> tuple[list[dict], list[dict], list[dict], list[dict]]:
    _write(
        root / "kb-config.yml",
        """target_kb:
  source_registry_path: sources/source-registry.yml
  claim_map_path: graph/claim-source-map.jsonl
  ontology_path: graph/ontology.yml
  nodes_path: graph/nodes.jsonl
  edges_path: graph/edges.jsonl
  graph_manifest_path: graph/graph-manifest.json
  context_projection_path: projections/CONTEXT.md
context_projection:
  core_entity_ids:
    - BUS-ACCOUNT-A
    - BUS-ACCOUNT-B
  max_entities: 8
  max_relationships: 8
"""
        if populated
        else """target_kb:
  source_registry_path: sources/source-registry.yml
  claim_map_path: graph/claim-source-map.jsonl
  ontology_path: graph/ontology.yml
  nodes_path: graph/nodes.jsonl
  edges_path: graph/edges.jsonl
  graph_manifest_path: graph/graph-manifest.json
  context_projection_path: projections/CONTEXT.md
""",
    )
    _write(
        root / "graph/ontology.yml",
        """node_types:
  - BusinessObject
  - Product
edge_types:
  - owns
  - same_as
  - identity_conflict
""",
    )
    manifest = {
        "schema_version": "wuyong-business-map-graph-manifest/v1",
        "nodes": "nodes.jsonl",
        "edges": "edges.jsonl",
        "ontology": "ontology.yml",
        "source_registry": "../sources/source-registry.yml",
    }
    _write(root / "graph/graph-manifest.json", json.dumps(manifest, sort_keys=True))
    if not populated:
        _write(root / "sources/source-registry.yml", "sources: []\n")
        _write(root / "graph/claim-source-map.jsonl", "")
        _write(root / "graph/nodes.jsonl", "")
        _write(root / "graph/edges.jsonl", "")
        _write(root / "index/conflicts.md", "# Conflicts\n")
        return [], [], [], []

    sources = [_source("SRC-IDENTITY"), _source("SRC-SECONDARY")]
    claims = [
        _claim("CLM-ACCOUNT-A", "UNSUPPORTED CLAIM SENTINEL MUST NOT APPEAR"),
        _claim("CLM-ACCOUNT-B", "Second reviewed identity"),
        _claim("CLM-ALIAS", "Client is an evidence-backed alias"),
        _claim("CLM-REL", "Account A owns Account B"),
        _claim("CLM-CONFLICT", "Client has an explicit identity conflict"),
    ]
    claims[-1]["review_status"] = "conflict"
    common = {
        "type": "BusinessObject",
        "review_status": "reviewed",
        "evidence_status": "business_verified",
        "source_ids": ["SRC-IDENTITY"],
    }
    nodes = [
        {
            **common,
            "id": "BUS-ACCOUNT-A",
            "label": "Customer Account",
            "summary": "UNSUPPORTED SUMMARY SENTINEL MUST NOT APPEAR",
            "claim_ids": ["CLM-ACCOUNT-A"],
            "context_glossary": {
                "preferred_term": "Customer Account",
                "short_definition": "The canonical customer-facing account.",
                "claim_id": "CLM-ACCOUNT-A",
            },
            "business_identity": {
                "canonical_key": "customer-account",
                "aliases": [
                    {
                        "value": "Client",
                        "kind": "business_term",
                        "review_status": "reviewed",
                        "source_ids": ["SRC-IDENTITY"],
                        "claim_ids": ["CLM-ALIAS"],
                    },
                    {
                        "value": "Legacy Client",
                        "kind": "business_term",
                        "review_status": "deprecated",
                        "source_ids": ["SRC-IDENTITY"],
                        "claim_ids": ["CLM-ALIAS"],
                    },
                    {
                        "value": "Historical Client",
                        "kind": "business_term",
                        "review_status": "reviewed",
                        "valid_to": "2024-01-01",
                        "source_ids": ["SRC-IDENTITY"],
                        "claim_ids": ["CLM-ALIAS"],
                    },
                    {
                        "value": "UNSUPPORTED ALIAS SENTINEL MUST NOT APPEAR",
                        "kind": "business_term",
                        "review_status": "reviewed",
                        "source_ids": ["SRC-MISSING"],
                        "claim_ids": ["CLM-ALIAS"],
                    },
                ],
            },
        },
        {
            **common,
            "id": "BUS-ACCOUNT-B",
            "label": "Billing Account",
            "claim_ids": ["CLM-ACCOUNT-B"],
            "business_identity": {
                "canonical_key": "billing-account",
                "aliases": [
                    {
                        "value": "Client",
                        "kind": "business_term",
                        "review_status": "conflict",
                        "source_ids": ["SRC-IDENTITY"],
                        "claim_ids": ["CLM-ALIAS"],
                    },
                    {
                        "value": "Historical Client",
                        "kind": "business_term",
                        "review_status": "reviewed",
                        "valid_from": "2024-01-01",
                        "source_ids": ["SRC-IDENTITY"],
                        "claim_ids": ["CLM-ALIAS"],
                    }
                ],
            },
        },
    ]
    edges = [
        {
            "id": "EDGE-OWNS",
            "source": "BUS-ACCOUNT-A",
            "target": "BUS-ACCOUNT-B",
            "type": "owns",
            "review_status": "reviewed",
            "source_ids": ["SRC-IDENTITY"],
            "claim_ids": ["CLM-REL"],
        },
        {
            "id": "EDGE-CONFLICT-CANNOT-SUPPORT-FACT",
            "source": "BUS-ACCOUNT-B",
            "target": "BUS-ACCOUNT-A",
            "type": "owns",
            "review_status": "reviewed",
            "source_ids": ["SRC-IDENTITY"],
            "claim_ids": ["CLM-CONFLICT"],
        },
        {
            "id": "EDGE-CONFLICT",
            "source": "BUS-ACCOUNT-A",
            "target": "BUS-ACCOUNT-B",
            "type": "identity_conflict",
            "review_status": "conflict",
            "source_ids": ["SRC-IDENTITY"],
            "claim_ids": ["CLM-CONFLICT"],
        },
    ]
    _write(root / "sources/source-registry.yml", _sources_yaml(sources))
    _write(root / "graph/claim-source-map.jsonl", _jsonl(claims))
    _write(root / "graph/nodes.jsonl", _jsonl(nodes))
    _write(root / "graph/edges.jsonl", _jsonl(edges))
    _write(
        root / "index/conflicts.md",
        "# Conflicts\n\n```json\n"
        + json.dumps([
            {
                "conflict_id": "CONFLICT-KNOWLEDGE", "conflict_type": "claim_value",
                "entity_ids": ["BUS-ACCOUNT-A", "BUS-ACCOUNT-B"],
                "candidate_claim_id": "CLM-CONFLICT", "status": "open",
            },
            {
                "conflict_id": "CONFLICT-ALIAS", "conflict_type": "alias",
                "subject": "Client", "values": ["Client"],
                "entity_ids": ["BUS-ACCOUNT-A", "BUS-ACCOUNT-B"],
                "source_ids": ["SRC-IDENTITY"], "claim_ids": ["CLM-CONFLICT"], "status": "open",
            },
            {
                "conflict_id": "CONFLICT-IDENTITY", "conflict_type": "entity_identity",
                "subject": "Account identity", "predicate": "canonical_identity",
                "entity_ids": ["BUS-ACCOUNT-A", "BUS-ACCOUNT-B"],
                "source_ids": ["SRC-IDENTITY"], "claim_ids": ["CLM-CONFLICT"], "status": "open",
            },
        ], ensure_ascii=False, indent=2, sort_keys=True)
        + "\n```\n",
    )
    return sources, claims, nodes, edges


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="business-context-projection-") as temporary:
        parent = Path(temporary)

        missing = parent / "missing"
        try:
            projection.generate(missing)
        except projection.ProjectionError:
            pass
        else:
            raise AssertionError("missing Business Map must be blocked")
        assert not (missing / "projections/CONTEXT.md").exists()

        empty = parent / "empty"
        empty.mkdir()
        _base_files(empty, populated=False)
        empty_result = projection.generate(empty)
        assert empty_result["status"] == "passed"
        assert empty_result["projection_written"] is False
        assert not (empty / "projections/CONTEXT.md").exists()
        assert projection.check(empty)["status"] == "passed"

        business_map = parent / "valid"
        business_map.mkdir()
        sources, claims, nodes, edges = _base_files(business_map, populated=True)
        generated = projection.generate(business_map)
        assert generated["status"] == "passed" and generated["projection_written"] is True
        output = business_map / "projections/CONTEXT.md"
        original = output.read_text(encoding="utf-8")
        assert "GENERATED PROJECTION" in original
        assert "SOURCE OF TRUTH: Business Map" in original
        assert "`Client` → `Billing Account`" not in original
        assert "`Client` → `Customer Account`" in original
        assert "Avoid `Legacy Client`; use `Customer Account`" in original
        assert "maps to multiple canonical entities" in original
        assert "`Historical Client` maps to multiple" not in original
        assert "Identity conflict:" in original
        assert "has unresolved conflicting knowledge" in original
        assert "The canonical customer-facing account." in original
        assert "EDGE-CONFLICT-CANNOT-SUPPORT-FACT" not in original
        assert "UNSUPPORTED CLAIM SENTINEL" not in original
        assert "UNSUPPORTED SUMMARY SENTINEL" not in original
        assert "UNSUPPORTED ALIAS SENTINEL" not in original
        assert projection.check(business_map)["status"] == "passed"

        conflict_only_nodes = [dict(item) for item in nodes]
        conflict_only_nodes[0] = {**conflict_only_nodes[0], "claim_ids": ["CLM-CONFLICT"]}
        _write(business_map / "graph/nodes.jsonl", _jsonl(conflict_only_nodes))
        try:
            projection.generate(business_map)
        except projection.ProjectionError as exc:
            assert "lacks closed source/claim refs" in str(exc)
        else:
            raise AssertionError("conflict claim must not support a Core Entity fact")
        _write(business_map / "graph/nodes.jsonl", _jsonl(nodes))

        long_definition_nodes = [dict(item) for item in nodes]
        long_definition_nodes[0] = {**long_definition_nodes[0], "context_glossary": {**long_definition_nodes[0]["context_glossary"], "short_definition": "x" * 161}}
        _write(business_map / "graph/nodes.jsonl", _jsonl(long_definition_nodes))
        try:
            projection.generate(business_map)
        except projection.ProjectionError as exc:
            assert "short_definition exceeds" in str(exc)
        else:
            raise AssertionError("unbounded context short definition must be blocked")
        conflict_definition_nodes = [dict(item) for item in nodes]
        conflict_definition_nodes[0] = {**conflict_definition_nodes[0], "context_glossary": {**conflict_definition_nodes[0]["context_glossary"], "claim_id": "CLM-CONFLICT"}}
        _write(business_map / "graph/nodes.jsonl", _jsonl(conflict_definition_nodes))
        try:
            projection.generate(business_map)
        except projection.ProjectionError as exc:
            assert "short_definition lacks reviewed closed claim" in str(exc)
        else:
            raise AssertionError("conflict claim must not support a short definition")
        _write(business_map / "graph/nodes.jsonl", _jsonl(nodes))

        _write(business_map / "sources/source-registry.yml", _sources_yaml(list(reversed(sources))))
        _write(business_map / "graph/claim-source-map.jsonl", _jsonl(list(reversed(claims))))
        _write(business_map / "graph/nodes.jsonl", _jsonl(list(reversed(nodes))))
        _write(business_map / "graph/edges.jsonl", _jsonl(list(reversed(edges))))
        _write(
            business_map / "graph/ontology.yml",
            """edge_types:
  - identity_conflict
  - same_as
  - owns
node_types:
  - Product
  - BusinessObject
""",
        )
        assert projection.check(business_map)["status"] == "passed", "source ordering changed output"
        assert output.read_text(encoding="utf-8") == original

        changed_nodes = list(reversed(nodes))
        changed_nodes[1] = {**changed_nodes[1], "label": "Customer Record"}
        _write(business_map / "graph/nodes.jsonl", _jsonl(changed_nodes))
        stale = projection.check(business_map)
        assert stale["status"] == "failed" and stale["reason"] == "stale_source"
        projection.generate(business_map)
        assert projection.check(business_map)["status"] == "passed"

        with output.open("a", encoding="utf-8") as handle:
            handle.write("\n- invented claim\n")
        drift = projection.check(business_map)
        assert drift["status"] == "failed"
        assert drift["reason"] == "manual_or_generator_drift"
        projection.generate(business_map)
        assert "invented claim" not in output.read_text(encoding="utf-8")
        assert projection.check(business_map)["status"] == "passed"

    print(json.dumps({
        "status": "passed",
        "checks": [
            "missing-map", "empty-map", "valid-map", "aliases", "ambiguity",
            "conflict-entity-guard", "conflict-relationship-guard", "conflict-ambiguity",
            "short-definition-reviewed-closed-bounded",
            "unsupported-claim", "deterministic-order", "stale", "regenerate", "manual-drift",
        ],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
