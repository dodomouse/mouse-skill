#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path

from _business_kb_common import JsonArgumentParser, config_path, load_config, print_result
from business_claim_lint import lint_claims
from business_gap_lint import lint_gaps
from business_graph_validate import validate_graph
from business_kb_inventory import inventory
from business_source_lint import lint_sources


def consolidate_status(results: dict[str, dict]) -> str:
    statuses = {result.get("status") for result in results.values()}
    if "failed" in statuses:
        return "failed"
    if "blocked" in statuses:
        return "blocked"
    if "partial" in statuses:
        return "partial"
    return "passed"


def validate_kb(kb_root: Path, config_file: Path | None = None) -> dict:
    config = load_config(kb_root, config_file)
    source_registry = config_path(kb_root, config, "source_registry_path", "sources/source-registry.yml")
    claim_map = config_path(kb_root, config, "claim_map_path", "graph/claim-source-map.jsonl")
    ontology = config_path(kb_root, config, "ontology_path", "graph/ontology.yml")
    nodes = config_path(kb_root, config, "nodes_path", "graph/nodes.jsonl")
    edges = config_path(kb_root, config, "edges_path", "graph/edges.jsonl")
    results = {
        "inventory": inventory(kb_root, config_file),
        "source_lint": lint_sources(source_registry),
        "claim_lint": lint_claims(claim_map, source_registry),
        "graph_validate": validate_graph(ontology, nodes, edges),
        "gap_lint": lint_gaps(kb_root, config_file),
    }
    errors: list[str] = []
    warnings: list[str] = []
    for name, result in results.items():
        errors.extend(f"{name}: {item}" for item in result.get("errors", []))
        warnings.extend(f"{name}: {item}" for item in result.get("warnings", []))
    return {
        "status": consolidate_status(results),
        "errors": errors,
        "warnings": warnings,
        "results": results,
    }


def main() -> int:
    parser = JsonArgumentParser(description="Validate a business KB")
    parser.add_argument("--kb-root", required=True)
    parser.add_argument("--config")
    parser.add_argument("--format", choices=("json",), default="json")
    args = parser.parse_args()
    return print_result(validate_kb(Path(args.kb_root), Path(args.config) if args.config else None))


if __name__ == "__main__":
    raise SystemExit(main())
