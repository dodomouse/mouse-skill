#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path
from typing import Any

from _business_kb_common import JsonArgumentParser, load_jsonl, load_structured, print_result, status_from_errors


def values(data: Any, key: str) -> set[str]:
    if isinstance(data, dict) and isinstance(data.get(key), list):
        return {str(item) for item in data[key]}
    return set()


def validate_graph(ontology_path: Path, nodes_path: Path, edges_path: Path) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    try:
        ontology = load_structured(ontology_path)
    except Exception as exc:  # noqa: BLE001
        ontology = {}
        errors.append(f"{ontology_path}: ontology parse failed: {exc}")
    node_types = values(ontology, "node_types")
    edge_types = values(ontology, "edge_types")
    claim_predicates = ontology.get("claim_predicates", {}) if isinstance(ontology, dict) else {}
    if not isinstance(claim_predicates, dict):
        errors.append(f"{ontology_path}: claim_predicates must be an object")
    else:
        for predicate, semantics in claim_predicates.items():
            if not predicate or not isinstance(semantics, dict) or semantics.get("cardinality") not in {"single", "multi"} or set(semantics) - {"cardinality", "value_semantics"} or semantics.get("value_semantics", "unknown") not in {"exclusive", "set", "range", "ordered", "unknown"}:
                errors.append(f"{ontology_path}: invalid claim predicate cardinality for {predicate!r}")
    if not node_types:
        errors.append(f"{ontology_path}: node_types is empty or missing")
    if not edge_types:
        errors.append(f"{ontology_path}: edge_types is empty or missing")
    nodes, node_errors = load_jsonl(nodes_path)
    edges, edge_errors = load_jsonl(edges_path)
    errors.extend(node_errors)
    errors.extend(edge_errors)
    node_ids: set[str] = set()
    for node in nodes:
        node_id = str(node.get("id") or "")
        if not node_id:
            errors.append("node missing id")
            continue
        if node_id in node_ids:
            errors.append(f"duplicate node id: {node_id}")
        node_ids.add(node_id)
        node_type = str(node.get("type") or "")
        if node_type not in node_types:
            errors.append(f"{node_id}: unknown node.type {node_type!r}")
        if node_type == "Source" and not node.get("source_ids") and not node_id.startswith("SRC-"):
            warnings.append(f"{node_id}: Source node has no source_ids trace")
        if node_type == "Claim" and not node.get("claim_ids") and not node_id.startswith("CLM-"):
            warnings.append(f"{node_id}: Claim node has no claim_ids trace")
    for index, edge in enumerate(edges, 1):
        source = str(edge.get("source") or "")
        target = str(edge.get("target") or "")
        edge_type = str(edge.get("type") or "")
        if source not in node_ids:
            errors.append(f"edge {index}: missing source node {source!r}")
        if target not in node_ids:
            errors.append(f"edge {index}: missing target node {target!r}")
        if edge_type not in edge_types:
            errors.append(f"edge {index}: unknown edge.type {edge_type!r}")
    manifest_path = nodes_path.parent / "graph-manifest.json"
    if not manifest_path.exists():
        warnings.append(f"{manifest_path}: graph manifest is missing")
    return {
        "status": status_from_errors(errors, warnings),
        "errors": errors,
        "warnings": warnings,
        "node_count": len(nodes),
        "edge_count": len(edges),
        "graph_manifest_exists": manifest_path.exists(),
    }


def main() -> int:
    parser = JsonArgumentParser(description="Validate business KB graph files")
    parser.add_argument("--ontology", required=True)
    parser.add_argument("--nodes", required=True)
    parser.add_argument("--edges", required=True)
    parser.add_argument("--format", choices=("json",), default="json")
    args = parser.parse_args()
    return print_result(validate_graph(Path(args.ontology), Path(args.nodes), Path(args.edges)))


if __name__ == "__main__":
    raise SystemExit(main())
