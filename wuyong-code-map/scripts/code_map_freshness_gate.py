#!/usr/bin/env python3
"""Compare a code-map graph fingerprint with the current scan result."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def dump_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True)


def load_json(path: str | Path) -> dict:
    with Path(path).open("r", encoding="utf-8-sig") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError(f"JSON must be object: {path}")
    return data


def stable_hash(*parts: Any) -> str:
    digest = hashlib.sha256()
    for part in parts:
        digest.update(str(part).encode("utf-8", errors="replace"))
        digest.update(b"\0")
    return digest.hexdigest()[:16]


def build_result(
    code_map: dict,
    scan_result: dict | None,
    current_fingerprint: str | None,
    current_commit: str | None = None,
    current_source_digest: str | None = None,
) -> dict:
    metadata = code_map.get("元数据", {}) if isinstance(code_map.get("元数据"), dict) else {}
    if not metadata and isinstance(code_map.get("metadata"), dict):
        metadata = code_map["metadata"]
    graph_fp = str(metadata.get("source_fingerprint") or metadata.get("scan_fingerprint") or metadata.get("source_digest") or "")
    graph_commit = str(metadata.get("source_commit") or metadata.get("commit_sha") or metadata.get("commit") or "")
    current = current_fingerprint or current_source_digest or (str(scan_result.get("fingerprint", "")) if scan_result else "")
    evidence_id = f"证据:freshness:{stable_hash(graph_fp, graph_commit, current, current_commit)}"
    if not graph_fp or not current:
        if graph_commit and current_commit:
            if graph_commit == current_commit:
                status = "fresh"
                reason = "commit matched"
            else:
                status = "stale"
                reason = "commit mismatch"
        else:
            status = "unknown"
            reason = "缺少 graph/current fingerprint 或 commit，不能证明图谱新鲜。"
    elif graph_fp == current:
        status = "fresh"
        reason = "fingerprint matched"
    else:
        status = "stale"
        reason = "fingerprint mismatch"
    return {
        "status": status,
        "freshness_status": status,
        "graph_fingerprint": graph_fp,
        "graph_commit": graph_commit,
        "current_fingerprint": current,
        "current_commit": current_commit or "",
        "blocking_review_allowed": status == "fresh",
        "freshness_allows_blocking_review": status == "fresh",
        "code_map_only_blocking_allowed": False,
        "advisory_review_allowed": True,
        "advisory_use_allowed": True,
        "max_review_verdict_from_code_map": "ADVISORY_ONLY" if status == "fresh" else "INCONCLUSIVE",
        "evidence_id": evidence_id,
        "metadata": metadata,
        "reason": reason,
        "rule": "stale graph 不能用于阻断级 review；只能作为候选影响面输入。",
    }


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Code-map freshness gate")
    parser.add_argument("--code-map-json", required=True)
    parser.add_argument("--scan-result-json")
    parser.add_argument("--current-fingerprint")
    parser.add_argument("--current-commit")
    parser.add_argument("--current-source-digest")
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--format", choices=["json", "text"], default="json")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    graph = load_json(args.code_map_json)
    scan_result = load_json(args.scan_result_json) if args.scan_result_json else None
    result = build_result(graph, scan_result, args.current_fingerprint, args.current_commit, args.current_source_digest)
    if args.format == "json":
        print(dump_json(result))
    else:
        print(result["status"])
        print(result["reason"])
    return 0 if result["status"] == "fresh" or not args.strict else 1


if __name__ == "__main__":
    raise SystemExit(main())
