#!/usr/bin/env python3
"""Advisory graph review context for wuyong-code-map.

This script consumes an explicit code-map graph. It does not scan source and it
does not produce blocking review conclusions.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from code_map import (
    BEHAVIOR_TYPES,
    HIGH_RISK_EDGE_TYPES,
    HIGH_RISK_TYPES,
    K_CONFIDENCE,
    K_EDGES,
    K_EVIDENCE_ID,
    K_ID,
    K_NAME,
    K_NODES,
    K_TYPE,
    collect_evidence,
    confidence_summary,
    dedupe_by_id,
    dump_json,
    index_map,
    is_ai_evidence_type,
    item_evidence_id,
    load_json_map,
    review_safety_summary,
    traverse,
    validate_map,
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


def load_json_file(path: str | None) -> dict[str, Any]:
    if not path:
        return {}
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError(f"JSON must be object: {path}")
    return data


def important_item(item: dict[str, Any]) -> bool:
    item_type = str(item.get(K_TYPE, ""))
    return item_type in HIGH_RISK_TYPES or item_type in HIGH_RISK_EDGE_TYPES or item_type in BEHAVIOR_TYPES


def resolve_changed_nodes(values: list[str], nodes_by_id: dict[str, dict[str, Any]]) -> tuple[list[str], list[dict[str, Any]]]:
    matched: list[str] = []
    unmatched: list[dict[str, Any]] = []
    for value in values:
        if value in nodes_by_id:
            matched.append(value)
            continue
        by_name = [node_id for node_id, node in nodes_by_id.items() if value == str(node.get(K_NAME, "")) or value in str(node.get(K_NAME, ""))]
        if by_name:
            matched.extend(by_name)
        else:
            unmatched.append({"changed_node": value, "reason": "未匹配 code-map 节点；不能据此判断无风险。"})
    return sorted(set(matched)), unmatched


def changed_nodes_from_overlay(overlay: dict[str, Any]) -> list[str]:
    result: list[str] = []
    for item in overlay.get("overlay_candidates", []):
        if isinstance(item, dict) and item.get("node_id"):
            result.append(str(item.get("node_id")))
    return sorted(set(result))


def freshness_status(freshness: dict[str, Any]) -> str:
    return str(freshness.get("freshness_status") or "unknown")


def graph_is_stale_or_unknown(freshness: dict[str, Any]) -> bool:
    return freshness_status(freshness) != "fresh"


def item_finding(
    item: dict[str, Any],
    evidence_by_id: dict[str, dict[str, Any]],
    *,
    stale_or_unknown: bool,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    evidence_id = item_evidence_id(item)
    if not evidence_id:
        return None, {"item_id": item.get(K_ID, ""), "reason": "重要判断缺少 evidence_id / 证据编号。"}
    evidence = evidence_by_id.get(evidence_id)
    if evidence is None:
        return None, {"item_id": item.get(K_ID, ""), "evidence_id": evidence_id, "reason": "证据编号不存在。"}
    if is_ai_evidence_type(evidence.get(K_TYPE)):
        return None, {"item_id": item.get(K_ID, ""), "evidence_id": evidence_id, "reason": "AI-only 证据不能支撑已验证或阻断级判断。"}
    finding = {
        "finding_id": f"graph-review:{stable_hash(item.get(K_ID, ''), evidence_id)}",
        "item_id": item.get(K_ID, ""),
        "item_type": item.get(K_TYPE, ""),
        "item_name": item.get(K_NAME, ""),
        "source_confidence": item.get(K_CONFIDENCE, "未验证"),
        "evidence_id": evidence_id,
        "advisory_level": "candidate" if item.get(K_CONFIDENCE) != "已验证" or stale_or_unknown else "advisory",
        "blocking_allowed": False,
        "reason": "code-map graph review is advisory; current-source evidence is required for blocking review.",
    }
    if stale_or_unknown:
        finding["downgrade_reason"] = "stale_or_unknown_graph_cannot_support_blocking_review"
    return finding, None


def build_review(args: argparse.Namespace) -> dict[str, Any]:
    graph = load_json_map(args.code_map_json)
    validation = validate_map(graph)
    if validation.get("status") != "pass":
        return {
            "status": "failed",
            "review_decision": {
                "advisory_verdict": "INCONCLUSIVE",
                "blocking_level_review_allowed": False,
                "confirmed_allowed": False,
                "reasons": ["code-map schema invalid."],
            },
            "findings": [],
            "gaps": list(validation.get("problems", [])),
            "evidence": [],
            "confidence_summary": {"raw": {}, "effective": {}, "missing_evidence_id": 0},
        }

    evidence_by_id, nodes_by_id, edges = index_map(graph)
    freshness = load_json_file(args.freshness_json)
    overlay = load_json_file(args.diff_overlay_json)
    changed_values = list(args.changed_node)
    if overlay:
        changed_values.extend(changed_nodes_from_overlay(overlay))
    changed_node_ids, unmatched = resolve_changed_nodes(changed_values, nodes_by_id)

    entries: list[dict[str, Any]] = []
    for node_id in changed_node_ids:
        entries.extend(traverse(nodes_by_id, edges, node_id, "upstream", args.depth))
        entries.extend(traverse(nodes_by_id, edges, node_id, "downstream", args.depth))
    start_nodes = [nodes_by_id[node_id] for node_id in changed_node_ids if node_id in nodes_by_id]
    involved_items = start_nodes + [entry["边"] for entry in entries] + [entry["节点"] for entry in entries]
    involved_items = [item for item in involved_items if isinstance(item, dict)]
    involved_nodes = dedupe_by_id(start_nodes + [entry["节点"] for entry in entries])
    important_items = [item for item in involved_items if important_item(item)]

    stale_or_unknown = graph_is_stale_or_unknown(freshness)
    findings: list[dict[str, Any]] = []
    gaps: list[dict[str, Any] | str] = list(unmatched)
    for item in important_items:
        finding, gap = item_finding(item, evidence_by_id, stale_or_unknown=stale_or_unknown)
        if finding:
            findings.append(finding)
        if gap:
            gaps.append(gap)

    if not changed_node_ids:
        gaps.append("未提供或未匹配 changed-node；不能从图谱生成影响 review context。")
    if overlay:
        gaps.append("diff overlay 是 candidate-only 输入，不能单独产生 CONFIRMED、阻断或发布拦截结论。")
    if stale_or_unknown:
        gaps.append("code-map freshness 不是 fresh；stale/unknown graph 不能用于阻断级 review。")

    if findings and not stale_or_unknown and any(item.get("source_confidence") == "已验证" for item in findings):
        advisory_verdict = "LIKELY_RISK"
    elif findings:
        advisory_verdict = "INCONCLUSIVE"
    else:
        advisory_verdict = "NOT_APPLICABLE" if changed_node_ids else "INCONCLUSIVE"

    reasons = [
        "code-map 是评审输入，不是 finding 判定器。",
        "阻断级结论必须回到当前源码、调用链、状态链、数据链、保护机制和测试或运行证据。",
    ]
    if stale_or_unknown:
        reasons.append("stale or unknown graph cannot support blocking-level review.")
    if overlay:
        reasons.append("diff overlay candidates remain unverified.")

    return {
        "status": "partial" if gaps else "pass",
        "review_decision": {
            "advisory_verdict": advisory_verdict,
            "blocking_level_review_allowed": False,
            "confirmed_allowed": False,
            "freshness_status": freshness_status(freshness),
            "reasons": reasons,
        },
        "query": {"changed_nodes": args.changed_node, "resolved_changed_node_ids": changed_node_ids, "depth": args.depth},
        "matched_nodes": start_nodes,
        "related_edges": [entry["边"] for entry in entries],
        "affected_nodes": involved_nodes,
        "findings": findings,
        "gaps": gaps,
        "evidence": collect_evidence(evidence_by_id, involved_items),
        "confidence_summary": confidence_summary(involved_items),
        "review_safety": review_safety_summary(involved_items, evidence_by_id),
    }


def print_markdown(result: dict[str, Any]) -> None:
    print("# Graph Review Context\n")
    print("## Decision")
    print(f"```json\n{dump_json(result.get('review_decision', {}))}\n```")
    print("\n## Findings")
    print(f"```json\n{dump_json(result.get('findings', []))}\n```")
    print("\n## Gaps")
    gaps = result.get("gaps", [])
    if not gaps:
        print("无")
    else:
        print(f"```json\n{dump_json(gaps)}\n```")


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build advisory graph review context")
    parser.add_argument("--code-map-json", required=True)
    parser.add_argument("--changed-node", action="append", default=[])
    parser.add_argument("--diff-overlay-json")
    parser.add_argument("--freshness-json")
    parser.add_argument("--depth", type=int, default=2)
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--format", choices=["json", "markdown"], default="json")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        result = build_review(args)
    except Exception as exc:
        result = {
            "status": "failed",
            "review_decision": {
                "advisory_verdict": "INCONCLUSIVE",
                "blocking_level_review_allowed": False,
                "confirmed_allowed": False,
                "reasons": [f"{type(exc).__name__}: {exc}"],
            },
            "findings": [],
            "gaps": [f"{type(exc).__name__}: {exc}"],
            "evidence": [],
            "confidence_summary": {"raw": {}, "effective": {}, "missing_evidence_id": 0},
        }
    if args.format == "json":
        print(dump_json(result))
    else:
        print_markdown(result)
    if args.strict and result["status"] != "pass":
        return 1
    return 0 if result["status"] in {"pass", "partial"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
