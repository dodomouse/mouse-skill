#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path

from _business_kb_common import JsonArgumentParser, config_path, load_config, load_jsonl, print_result, sources_from_registry


def count_jsonl(path: Path) -> int:
    if not path.exists():
        return 0
    rows, _ = load_jsonl(path)
    return len(rows)


def inventory(kb_root: Path, config_file: Path | None = None) -> dict:
    warnings: list[str] = []
    errors: list[str] = []
    if not kb_root.exists() or not kb_root.is_dir():
        return {"status": "blocked", "errors": [f"{kb_root}: kb root is missing"], "warnings": []}
    config = load_config(kb_root, config_file)
    source_registry = config_path(kb_root, config, "source_registry_path", "sources/source-registry.yml")
    claim_map = config_path(kb_root, config, "claim_map_path", "graph/claim-source-map.jsonl")
    nodes = config_path(kb_root, config, "nodes_path", "graph/nodes.jsonl")
    edges = config_path(kb_root, config, "edges_path", "graph/edges.jsonl")
    manifest = config_path(kb_root, config, "graph_manifest_path", "graph/graph-manifest.json")
    claim_index = config_path(kb_root, config, "claim_index_path", "index/claims.md")
    source_index = config_path(kb_root, config, "source_index_path", "index/sources.md")
    gap_index = config_path(kb_root, config, "verification_gap_index_path", "index/verification-gaps.md")
    sources, source_errors = sources_from_registry(source_registry) if source_registry.exists() else ([], [])
    errors.extend(source_errors)
    narrative_count = sum(1 for path in kb_root.rglob("*") if path.suffix.lower() in {".md", ".html", ".htm"})
    result = {
        "status": "failed" if errors else "passed",
        "errors": errors,
        "warnings": warnings,
        "kb_root": str(kb_root),
        "narrative_file_count": narrative_count,
        "source_count": len(sources),
        "claim_count": count_jsonl(claim_map),
        "node_count": count_jsonl(nodes),
        "edge_count": count_jsonl(edges),
        "graph_manifest_exists": manifest.exists(),
        "source_registry_exists": source_registry.exists(),
        "claim_map_exists": claim_map.exists(),
        "index_exists": claim_index.exists() or source_index.exists(),
        "verification_gap_exists": gap_index.exists(),
    }
    return result


def main() -> int:
    parser = JsonArgumentParser(description="Inventory a business KB")
    parser.add_argument("--kb-root", required=True)
    parser.add_argument("--config")
    parser.add_argument("--format", choices=("json",), default="json")
    args = parser.parse_args()
    return print_result(inventory(Path(args.kb_root), Path(args.config) if args.config else None))


if __name__ == "__main__":
    raise SystemExit(main())
