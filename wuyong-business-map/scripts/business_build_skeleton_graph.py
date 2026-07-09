#!/usr/bin/env python3
from __future__ import annotations

import json
from pathlib import Path

from _business_kb_common import JsonArgumentParser, config_path, load_config, load_jsonl, print_result, sources_from_registry


def build_skeleton(kb_root: Path, config_file: Path | None, output_dir: Path | None) -> dict:
    if not kb_root.exists():
        return {"status": "blocked", "errors": [f"{kb_root}: kb root is missing"], "warnings": []}
    config = load_config(kb_root, config_file)
    source_registry = config_path(kb_root, config, "source_registry_path", "sources/source-registry.yml")
    claim_map = config_path(kb_root, config, "claim_map_path", "graph/claim-source-map.jsonl")
    sources, source_errors = sources_from_registry(source_registry) if source_registry.exists() else ([], [])
    claims, claim_errors = load_jsonl(claim_map) if claim_map.exists() else ([], [])
    errors = source_errors + claim_errors
    nodes = []
    edges = []
    for source in sources:
        sid = str(source.get("source_id") or "")
        if sid:
            nodes.append({"id": sid, "label": source.get("title") or sid, "type": "Source", "source_ids": [sid], "review_status": source.get("review_status") or "review_required"})
    for claim in claims:
        cid = str(claim.get("claim_id") or "")
        if cid:
            nodes.append({"id": cid, "label": claim.get("subject") or cid, "type": "Claim", "claim_ids": [cid], "source_ids": claim.get("source_ids") or [], "review_status": claim.get("review_status") or "review_required"})
            for sid in claim.get("source_ids") or []:
                edges.append({"source": cid, "target": str(sid), "type": "cites", "source_ids": [str(sid)], "claim_ids": [cid], "confidence": "medium", "review_status": "draft"})
    written: list[str] = []
    if output_dir:
        output_dir.mkdir(parents=True, exist_ok=True)
        nodes_path = output_dir / "nodes.skeleton.jsonl"
        edges_path = output_dir / "edges.skeleton.jsonl"
        nodes_path.write_text("".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in nodes), encoding="utf-8")
        edges_path.write_text("".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in edges), encoding="utf-8")
        written = [str(nodes_path), str(edges_path)]
    return {
        "status": "failed" if errors else "passed",
        "errors": errors,
        "warnings": [],
        "mode": "write-draft" if output_dir else "plan-only",
        "draft_node_count": len(nodes),
        "draft_edge_count": len(edges),
        "written_files": written,
    }


def main() -> int:
    parser = JsonArgumentParser(description="Build a skeleton business graph draft")
    parser.add_argument("--kb-root", required=True)
    parser.add_argument("--config")
    parser.add_argument("--output-dir")
    parser.add_argument("--format", choices=("json",), default="json")
    args = parser.parse_args()
    return print_result(build_skeleton(Path(args.kb_root), Path(args.config) if args.config else None, Path(args.output_dir) if args.output_dir else None))


if __name__ == "__main__":
    raise SystemExit(main())
