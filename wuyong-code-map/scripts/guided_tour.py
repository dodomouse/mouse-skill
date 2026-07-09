#!/usr/bin/env python3
"""Generate a deterministic guided tour from existing code-map edges."""

from __future__ import annotations

import argparse
import sys
from collections import deque
from pathlib import Path
from typing import Any

from export_explorer_data import (
    ExplorerExportError,
    build_explorer_data,
    dump_json,
    load_code_map,
    load_explorer_data,
    write_text_lf,
)


PREFERRED_ENTRY_TYPES = ["业务行为", "接口端点", "服务方法", "仓库", "文件"]

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def load_input(args: argparse.Namespace) -> dict[str, Any]:
    if args.explorer_data_json:
        return load_explorer_data(args.explorer_data_json)
    code_map = load_code_map(args.code_map_json)
    return build_explorer_data(code_map, args.code_map_json)


def node_by_id(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {str(node.get("id", "")): node for node in data.get("nodes", []) if node.get("id")}


def choose_start(data: dict[str, Any], start_node: str | None, entry_type: str | None) -> tuple[dict[str, Any] | None, str]:
    nodes = data.get("nodes", [])
    nodes_by_id = node_by_id(data)
    if start_node:
        if start_node in nodes_by_id:
            return nodes_by_id[start_node], "user-start-node"
        for node in nodes:
            if start_node in str(node.get("label", "")):
                return node, "user-start-node-label"
        return None, "start-node-not-found"
    if entry_type:
        for node in nodes:
            if node.get("type") == entry_type:
                return node, "entry-type"
        return None, "entry-type-not-found"
    for preferred in PREFERRED_ENTRY_TYPES:
        for node in nodes:
            if node.get("type") == preferred:
                return node, f"default-entry-type:{preferred}"
    return None, "no-node"


def edge_indexes(data: dict[str, Any]) -> tuple[dict[str, list[dict[str, Any]]], dict[str, list[dict[str, Any]]]]:
    by_from: dict[str, list[dict[str, Any]]] = {}
    by_to: dict[str, list[dict[str, Any]]] = {}
    for edge in data.get("edges", []):
        by_from.setdefault(str(edge.get("from", "")), []).append(edge)
        by_to.setdefault(str(edge.get("to", "")), []).append(edge)
    return by_from, by_to


def node_step(step_no: int, node: dict[str, Any], via_edge: dict[str, Any] | None, depth: int) -> dict[str, Any]:
    return {
        "step": step_no,
        "depth": depth,
        "node_id": node.get("id", ""),
        "node_type": node.get("type", ""),
        "node_label": node.get("label", ""),
        "locator": node.get("locator", ""),
        "confidence": node.get("confidence", ""),
        "evidence_id": node.get("evidence_id", ""),
        "via_edge": {
            "id": via_edge.get("id", ""),
            "type": via_edge.get("type", ""),
            "from": via_edge.get("from", ""),
            "to": via_edge.get("to", ""),
            "confidence": via_edge.get("confidence", ""),
            "evidence_id": via_edge.get("evidence_id", ""),
        }
        if via_edge
        else None,
    }


def traverse_tour(data: dict[str, Any], start: dict[str, Any], direction: str, max_steps: int) -> list[dict[str, Any]]:
    nodes = node_by_id(data)
    by_from, by_to = edge_indexes(data)
    start_id = str(start.get("id", ""))
    queue: deque[tuple[str, int, dict[str, Any] | None]] = deque([(start_id, 0, None)])
    seen_nodes: set[str] = set()
    steps: list[dict[str, Any]] = []

    while queue and len(steps) < max_steps:
        node_id, depth, via_edge = queue.popleft()
        if node_id in seen_nodes:
            continue
        node = nodes.get(node_id)
        if not node:
            continue
        seen_nodes.add(node_id)
        steps.append(node_step(len(steps) + 1, node, via_edge, depth))
        if len(steps) >= max_steps:
            break

        candidate_edges: list[dict[str, Any]] = []
        if direction in {"downstream", "both"}:
            candidate_edges.extend(by_from.get(node_id, []))
        if direction in {"upstream", "both"}:
            candidate_edges.extend(by_to.get(node_id, []))

        for edge in sorted(candidate_edges, key=lambda item: (str(item.get("type", "")), str(item.get("id", "")))):
            next_id = str(edge.get("to" if edge.get("from") == node_id else "from", ""))
            if next_id and next_id not in seen_nodes:
                queue.append((next_id, depth + 1, edge))
    return steps


def build_tour(data: dict[str, Any], start_node: str | None, entry_type: str | None, direction: str, max_steps: int) -> dict[str, Any]:
    start, reason = choose_start(data, start_node=start_node, entry_type=entry_type)
    if start is None:
        return {
            "schema": "wuyong-code-map-guided-tour/v0.1",
            "status": "blocked",
            "reason": reason,
            "steps": [],
            "gaps": ["未找到可用入口节点；请提供 --start-node 或 --entry-type。"],
            "policy": {"deterministic_graph_traversal": True, "new_facts_generated": False, "confidence_preserved": True},
        }
    steps = traverse_tour(data, start, direction=direction, max_steps=max_steps)
    gaps: list[str] = []
    if any(step.get("confidence") == "未验证" for step in steps):
        gaps.append("导览包含未验证节点，需要人工或运行证据确认。")
    if any((step.get("via_edge") or {}).get("confidence") == "未验证" for step in steps):
        gaps.append("导览包含未验证边，需要人工或运行证据确认。")
    if len(steps) >= max_steps:
        gaps.append("导览达到最大步数，可能只覆盖部分路径。")
    return {
        "schema": "wuyong-code-map-guided-tour/v0.1",
        "status": "pass",
        "source": data.get("source", {}),
        "start_reason": reason,
        "direction": direction,
        "max_steps": max_steps,
        "steps": steps,
        "gaps": gaps,
        "policy": {"deterministic_graph_traversal": True, "new_facts_generated": False, "confidence_preserved": True},
    }


def markdown_tour(tour: dict[str, Any]) -> str:
    lines = [
        "# Guided Tour",
        "",
        f"- status: `{tour.get('status', '')}`",
        f"- direction: `{tour.get('direction', '')}`",
        f"- max_steps: {tour.get('max_steps', '')}",
        "",
        "## Steps",
        "",
    ]
    if not tour.get("steps"):
        lines.append("无可用步骤。")
    else:
        lines.append("| step | depth | node | type | via edge | confidence | evidence |")
        lines.append("| --- | --- | --- | --- | --- | --- | --- |")
        for step in tour.get("steps", []):
            via_edge = step.get("via_edge") or {}
            edge_label = "起点" if not via_edge else f"{via_edge.get('type', '')}: {via_edge.get('id', '')}"
            lines.append(
                "| {step} | {depth} | `{node_id}` {label} | {node_type} | {edge} | {confidence} | `{evidence}` |".format(
                    step=step.get("step", ""),
                    depth=step.get("depth", ""),
                    node_id=step.get("node_id", ""),
                    label=step.get("node_label", ""),
                    node_type=step.get("node_type", ""),
                    edge=edge_label,
                    confidence=step.get("confidence", ""),
                    evidence=step.get("evidence_id", ""),
                )
            )
    lines.extend(["", "## 缺口", ""])
    gaps = tour.get("gaps", [])
    if gaps:
        lines.extend(f"- {gap}" for gap in gaps)
    else:
        lines.append("- 未发现导览级缺口。")
    lines.extend(
        [
            "",
            "## 边界",
            "",
            "- 本导览只沿现有图谱边遍历。",
            "- 不生成新事实，不提升置信度。",
            "- 未验证节点和边仍需人工或运行证据确认。",
        ]
    )
    return "\n".join(lines) + "\n"


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate a deterministic guided tour from code-map JSON or explorer data")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--code-map-json")
    group.add_argument("--explorer-data-json")
    parser.add_argument("--start-node")
    parser.add_argument("--entry-type")
    parser.add_argument("--direction", choices=["downstream", "upstream", "both"], default="downstream")
    parser.add_argument("--max-steps", type=int, default=12)
    parser.add_argument("--output")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--format", choices=["json", "markdown"], default="markdown")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        if args.max_steps < 1:
            raise ExplorerExportError("--max-steps must be >= 1")
        data = load_input(args)
        tour = build_tour(data, args.start_node, args.entry_type, args.direction, args.max_steps)
        text = dump_json(tour) + "\n" if args.format == "json" else markdown_tour(tour)
        if args.output:
            write_text_lf(Path(args.output), text, force=args.force)
        else:
            print(text, end="")
        return 0
    except ExplorerExportError as exc:
        result = {"status": "fail", "problems": [str(exc)]}
        if args.format == "json":
            print(dump_json(result))
        else:
            print("fail")
            print(f"- {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
