#!/usr/bin/env python3
"""Build a candidate-only diff overlay for a code-map graph.

The overlay never upgrades matches to facts. Exact path or symbol matches are
still changed-node candidates and cannot produce blocking review conclusions.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
from pathlib import Path
from typing import Any

from code_map import (
    K_CONFIDENCE,
    K_EVIDENCE_ID,
    K_ID,
    K_LOCATOR,
    K_NAME,
    K_NODES,
    K_TYPE,
    dump_json,
    item_evidence_id,
    load_json_map,
)


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def stable_hash(*parts: Any) -> str:
    digest = hashlib.sha256()
    for part in parts:
        digest.update(str(part).encode("utf-8", errors="replace"))
        digest.update(b"\0")
    return digest.hexdigest()[:16]


def normalize_path(value: str) -> str:
    return value.replace("\\", "/").strip()


def node_id(node: dict[str, Any]) -> str:
    return str(node.get(K_ID, "") or node.get("id", ""))


def node_name(node: dict[str, Any]) -> str:
    return str(node.get(K_NAME, "") or node.get("name", ""))


def node_locator(node: dict[str, Any]) -> str:
    return str(node.get(K_LOCATOR, "") or node.get("path", "") or node.get("文件", ""))


def read_diff_inputs(path: str | None) -> tuple[list[str], list[str]]:
    if not path:
        return [], []
    text = Path(path).read_text(encoding="utf-8-sig", errors="replace")
    files: list[str] = []
    symbols: list[str] = []
    for line in text.splitlines():
        match = re.match(r"diff --git a/(.+?) b/(.+)$", line)
        if match:
            files.append(match.group(2))
            continue
        if line.startswith("+++ b/"):
            files.append(line[6:])
            continue
        hunk = re.match(r"@@.*@@\s*(.*)$", line)
        if hunk and hunk.group(1).strip():
            symbols.append(hunk.group(1).strip()[:160])
    return dedupe_text(files), dedupe_text(symbols)


def dedupe_text(items: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        value = str(item).strip()
        if value and value not in seen:
            seen.add(value)
            result.append(value)
    return result


def load_nodes(args: argparse.Namespace) -> list[dict[str, Any]]:
    nodes: list[dict[str, Any]] = []
    if args.code_map_json:
        graph = load_json_map(args.code_map_json)
        for node in graph.get(K_NODES, []):
            if isinstance(node, dict):
                copied = dict(node)
                copied["overlay_source"] = "code-map-json"
                nodes.append(copied)
    if args.scan_plan_json:
        plan = load_json_map(args.scan_plan_json)
        for group, items in plan.get("candidates", {}).items():
            if not isinstance(items, list):
                continue
            for item in items:
                if not isinstance(item, dict):
                    continue
                copied = {
                    K_ID: f"候选:{group}:{item.get('名称', '')}:{item.get('文件', '')}:{item.get('行号', '')}",
                    K_TYPE: item.get("类型", group),
                    K_NAME: item.get("名称", ""),
                    K_LOCATOR: item.get("文件", ""),
                    K_CONFIDENCE: "未验证",
                    K_EVIDENCE_ID: "",
                    "overlay_source": "scan-plan-json",
                }
                nodes.append(copied)
    return nodes


def exact_match(kind: str, value: str, node: dict[str, Any]) -> bool:
    value_norm = normalize_path(value)
    locator_norm = normalize_path(node_locator(node))
    if not value_norm:
        return False
    if kind == "changed_file":
        return value_norm == locator_norm or bool(locator_norm and value_norm.endswith(locator_norm))
    return value_norm in {node_id(node), node_name(node), locator_norm}


def candidate_match(kind: str, value: str, node: dict[str, Any]) -> bool:
    value_norm = normalize_path(value).lower()
    if not value_norm:
        return False
    name_norm = node_name(node).lower()
    id_norm = node_id(node).lower()
    locator_norm = normalize_path(node_locator(node)).lower()
    if value_norm in name_norm or value_norm in id_norm:
        return True
    if kind == "changed_file" and locator_norm:
        return Path(value_norm).name == Path(locator_norm).name or value_norm.endswith(locator_norm)
    if kind == "changed_endpoint" and value_norm in name_norm:
        return True
    return False


def overlay_candidate(node: dict[str, Any], kind: str, value: str, match_type: str) -> dict[str, Any]:
    evidence_id = f"证据:diff-overlay:{stable_hash(kind, value, node_id(node), match_type)}"
    return {
        "node_id": node_id(node),
        "node_type": node.get(K_TYPE, ""),
        "node_name": node_name(node),
        "locator": node_locator(node),
        "match_input": {"type": kind, "value": value},
        "match_type": match_type,
        "candidate_only": True,
        "confidence": "未验证",
        "evidence_id": evidence_id,
        "source_evidence_id": item_evidence_id(node),
        "review_blocking_allowed": False,
    }


def build_overlay(args: argparse.Namespace) -> dict[str, Any]:
    if not args.code_map_json and not args.scan_plan_json:
        return {
            "status": "failed",
            "overlay_status": "unavailable",
            "candidate_only": True,
            "review_blocking_allowed": False,
            "diff_inputs": {"changed_files": [], "changed_symbols": [], "changed_endpoints": []},
            "overlay_candidates": [],
            "unmatched": [],
            "evidence": [],
            "gaps": ["必须提供 --code-map-json 或 --scan-plan-json。"],
        }
    diff_files, diff_symbols = read_diff_inputs(args.diff_file)
    changed_files = dedupe_text(list(args.changed_file) + diff_files)
    changed_symbols = dedupe_text(list(args.changed_symbol) + diff_symbols)
    changed_endpoints = dedupe_text(list(args.changed_endpoint))
    inputs = (
        [("changed_file", value) for value in changed_files]
        + [("changed_symbol", value) for value in changed_symbols]
        + [("changed_endpoint", value) for value in changed_endpoints]
    )
    nodes = load_nodes(args)
    candidates: list[dict[str, Any]] = []
    unmatched: list[dict[str, Any]] = []
    for kind, value in inputs:
        exact = [overlay_candidate(node, kind, value, "exact-candidate") for node in nodes if exact_match(kind, value, node)]
        fuzzy = [
            overlay_candidate(node, kind, value, "fuzzy-candidate")
            for node in nodes
            if not exact_match(kind, value, node) and candidate_match(kind, value, node)
        ]
        if exact or fuzzy:
            candidates.extend(exact + fuzzy)
        else:
            unmatched.append({"type": kind, "value": value, "reason": "未匹配 code-map 节点或 scan-plan 候选；不能据此判断无风险。"})
    candidates = dedupe_candidates(candidates)
    evidence = [
        {
            "evidence_id": item["evidence_id"],
            "type": "diff_overlay_candidate",
            "source": f"{item['match_input']['type']}:{item['match_input']['value']}",
            "summary": f"Diff overlay candidate for {item['node_id']}; candidate_only=true.",
        }
        for item in candidates
    ]
    gaps = [
        "diff overlay 只提供 changed-node 候选，不能替代人工确认、当前源码证据或测试证据。",
        "diff overlay 不能单独产生 CONFIRMED、阻断或发布拦截结论。",
    ]
    if unmatched:
        gaps.append("存在未匹配 diff 输入，不能将未命中解释为无风险。")
    return {
        "status": "partial" if unmatched else "pass",
        "overlay_status": "candidate_only",
        "candidate_only": True,
        "review_blocking_allowed": False,
        "diff_inputs": {
            "changed_files": changed_files,
            "changed_symbols": changed_symbols,
            "changed_endpoints": changed_endpoints,
        },
        "overlay_candidates": candidates,
        "unmatched": unmatched,
        "evidence": evidence,
        "gaps": gaps,
    }


def dedupe_candidates(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str, str, str]] = set()
    result: list[dict[str, Any]] = []
    for item in items:
        match = item.get("match_input", {})
        key = (str(item.get("node_id", "")), str(match.get("type", "")), str(match.get("value", "")), str(item.get("match_type", "")))
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result


def print_markdown(result: dict[str, Any]) -> None:
    print("# Diff Overlay\n")
    print(f"- status: {result.get('status')}")
    print(f"- overlay_status: {result.get('overlay_status')}")
    print(f"- review_blocking_allowed: {result.get('review_blocking_allowed')}")
    print("\n## Candidates")
    print(f"```json\n{dump_json(result.get('overlay_candidates', []))}\n```")
    print("\n## Gaps")
    for gap in result.get("gaps", []):
        print(f"- {gap}")


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build a candidate-only diff overlay")
    parser.add_argument("--code-map-json")
    parser.add_argument("--scan-plan-json")
    parser.add_argument("--diff-file")
    parser.add_argument("--changed-file", action="append", default=[])
    parser.add_argument("--changed-symbol", action="append", default=[])
    parser.add_argument("--changed-endpoint", action="append", default=[])
    parser.add_argument("--format", choices=["json", "markdown"], default="json")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        result = build_overlay(args)
    except Exception as exc:
        result = {
            "status": "failed",
            "overlay_status": "unavailable",
            "candidate_only": True,
            "review_blocking_allowed": False,
            "diff_inputs": {"changed_files": args.changed_file, "changed_symbols": args.changed_symbol, "changed_endpoints": args.changed_endpoint},
            "overlay_candidates": [],
            "unmatched": [],
            "evidence": [],
            "gaps": [f"{type(exc).__name__}: {exc}"],
        }
    if args.format == "json":
        print(dump_json(result))
    else:
        print_markdown(result)
    return 0 if result["status"] in {"pass", "partial"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
