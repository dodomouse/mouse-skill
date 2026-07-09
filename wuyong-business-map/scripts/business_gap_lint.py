#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path
from typing import Any

from _business_kb_common import JsonArgumentParser, config_path, extract_json_from_markdown, load_config, load_jsonl, print_result, status_from_errors

PRIORITIES = {"P0", "P1", "P2", "P3"}


def load_gaps(path: Path) -> tuple[list[dict[str, Any]], list[str]]:
    if not path.exists():
        return [], [f"{path}: verification gap index is missing"]
    if path.suffix == ".jsonl":
        return load_jsonl(path)
    if path.suffix == ".json":
        import json

        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [item for item in data if isinstance(item, dict)], []
        if isinstance(data, dict):
            return [data], []
    return extract_json_from_markdown(path)


def lint_gaps(kb_root: Path, config_file: Path | None = None) -> dict[str, Any]:
    config = load_config(kb_root, config_file)
    gap_path = config_path(kb_root, config, "verification_gap_index_path", "index/verification-gaps.md")
    claim_path = config_path(kb_root, config, "claim_map_path", "graph/claim-source-map.jsonl")
    claims, claim_errors = load_jsonl(claim_path) if claim_path.exists() else ([], [])
    claim_ids = {str(claim.get("claim_id")) for claim in claims if claim.get("claim_id")}
    gaps, gap_errors = load_gaps(gap_path)
    errors = claim_errors + gap_errors
    warnings: list[str] = []
    gap_ids: set[str] = set()
    for gap in gaps:
        gap_id = str(gap.get("gap_id") or "")
        if not gap_id:
            errors.append("gap missing gap_id")
            continue
        if gap_id in gap_ids:
            errors.append(f"duplicate gap_id: {gap_id}")
        gap_ids.add(gap_id)
        for claim_id in gap.get("related_claim_ids") or []:
            if str(claim_id) not in claim_ids:
                errors.append(f"{gap_id}: unknown related_claim_id {claim_id}")
        if gap.get("priority") not in PRIORITIES:
            errors.append(f"{gap_id}: invalid priority {gap.get('priority')!r}")
        if not gap.get("required_evidence"):
            errors.append(f"{gap_id}: required_evidence is required")
        if gap.get("priority") in {"P0", "P1"} and not gap.get("suggested_validation"):
            errors.append(f"{gap_id}: P0/P1 gap requires suggested_validation")
    return {
        "status": status_from_errors(errors, warnings),
        "errors": errors,
        "warnings": warnings,
        "gap_count": len(gaps),
        "gap_ids": sorted(gap_ids),
        "review_required_gap_ids": sorted(str(gap.get("gap_id")) for gap in gaps if gap.get("review_status") == "review_required"),
        "gap_path": str(gap_path),
    }


def main() -> int:
    parser = JsonArgumentParser(description="Lint business KB verification gaps")
    parser.add_argument("--kb-root", required=True)
    parser.add_argument("--config")
    parser.add_argument("--format", choices=("json",), default="json")
    args = parser.parse_args()
    return print_result(lint_gaps(Path(args.kb_root), Path(args.config) if args.config else None))


if __name__ == "__main__":
    raise SystemExit(main())
