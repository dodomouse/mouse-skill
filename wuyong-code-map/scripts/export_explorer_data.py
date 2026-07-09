#!/usr/bin/env python3
"""Export a static explorer projection from an explicit code-map JSON.

This tool does not scan source trees, run project commands, access the network,
or copy any third-party dashboard implementation. It preserves confidence and
evidence identifiers from the input graph.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any


SCHEMA = "wuyong-code-map-explorer-data/v0.1"
K_DESC = "说明"
K_EVIDENCE = "证据"
K_NODES = "节点"
K_EDGES = "边"
K_ID = "编号"
K_TYPE = "类型"
K_NAME = "名称"
K_LOCATOR = "路径或定位符"
K_ATTRS = "属性"
K_CONFIDENCE = "置信度"
K_EVIDENCE_ID = "证据编号"
K_FROM = "起点节点"
K_TO = "终点节点"
K_SOURCE = "来源"
K_SUMMARY = "摘要"
RAW_KEY_MARKERS = (
    "raw",
    "body",
    "source_body",
    "source_text",
    "源码全文",
    "全文",
    "trace",
    "日志全文",
    "screenshot",
    "binary",
)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


class ExplorerExportError(Exception):
    pass


def dump_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True)


def write_text_lf(path: Path, text: str, force: bool = False) -> None:
    if path.exists() and not force:
        raise ExplorerExportError(f"输出文件已存在，需传入 --force 才能覆盖: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def load_json_object(path: str | Path) -> dict[str, Any]:
    source = Path(path)
    try:
        with source.open("r", encoding="utf-8-sig") as handle:
            data = json.load(handle)
    except json.JSONDecodeError as exc:
        raise ExplorerExportError(f"invalid JSON: {source}: {exc}") from exc
    except OSError as exc:
        raise ExplorerExportError(f"cannot read JSON: {source}: {exc}") from exc
    if not isinstance(data, dict):
        raise ExplorerExportError("top-level JSON must be an object")
    return data


def load_code_map(path: str | Path) -> dict[str, Any]:
    data = load_json_object(path)
    for key in (K_EVIDENCE, K_NODES, K_EDGES):
        if key not in data:
            raise ExplorerExportError(f"code-map JSON missing top-level key: {key}")
        if not isinstance(data[key], list):
            raise ExplorerExportError(f"code-map JSON key must be list: {key}")
    return data


def load_explorer_data(path: str | Path) -> dict[str, Any]:
    data = load_json_object(path)
    if data.get("schema") != SCHEMA:
        raise ExplorerExportError(f"unsupported explorer schema: {data.get('schema', '')}")
    for key in ("nodes", "edges", "evidence"):
        if not isinstance(data.get(key), list):
            raise ExplorerExportError(f"explorer data key must be list: {key}")
    return data


def compact_text(value: Any, max_chars: int = 240) -> str:
    text = str(value or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    text = " ".join(part.strip() for part in text.splitlines() if part.strip())
    if len(text) > max_chars:
        return text[: max_chars - 1].rstrip() + "…"
    return text


def raw_like_key(key: str) -> bool:
    lowered = key.lower()
    return any(marker in lowered for marker in RAW_KEY_MARKERS)


def sanitize_value(value: Any, max_chars: int = 240) -> Any:
    if isinstance(value, dict):
        return {
            str(key): sanitize_value(item, max_chars=max_chars)
            for key, item in value.items()
            if not raw_like_key(str(key))
        }
    if isinstance(value, list):
        return [sanitize_value(item, max_chars=max_chars) for item in value[:50]]
    if isinstance(value, str):
        return compact_text(value, max_chars=max_chars)
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return compact_text(value, max_chars=max_chars)


def evidence_projection(item: dict[str, Any], max_summary_chars: int) -> dict[str, Any]:
    return {
        "id": str(item.get(K_ID, "")),
        "type": str(item.get(K_TYPE, "")),
        "source": compact_text(item.get(K_SOURCE, ""), max_chars=max_summary_chars),
        "summary": compact_text(item.get(K_SUMMARY, ""), max_chars=max_summary_chars),
    }


def node_projection(item: dict[str, Any]) -> dict[str, Any]:
    node_id = str(item.get(K_ID, ""))
    return {
        "id": node_id,
        "label": str(item.get(K_NAME, "") or node_id),
        "type": str(item.get(K_TYPE, "")),
        "locator": compact_text(item.get(K_LOCATOR, ""), max_chars=240),
        "confidence": str(item.get(K_CONFIDENCE, "")),
        "evidence_id": str(item.get(K_EVIDENCE_ID, "")),
        "attributes": sanitize_value(item.get(K_ATTRS, {}), max_chars=240),
    }


def edge_projection(item: dict[str, Any]) -> dict[str, Any]:
    edge_id = str(item.get(K_ID, ""))
    return {
        "id": edge_id,
        "from": str(item.get(K_FROM, "")),
        "to": str(item.get(K_TO, "")),
        "type": str(item.get(K_TYPE, "")),
        "confidence": str(item.get(K_CONFIDENCE, "")),
        "evidence_id": str(item.get(K_EVIDENCE_ID, "")),
        "attributes": sanitize_value(item.get(K_ATTRS, {}), max_chars=240),
    }


def sorted_values(values: set[str]) -> list[str]:
    return sorted(value for value in values if value)


def build_warnings(nodes: list[dict[str, Any]], edges: list[dict[str, Any]], evidence: list[dict[str, Any]]) -> list[dict[str, Any]]:
    warnings: list[dict[str, Any]] = []
    node_ids = {node["id"] for node in nodes if node.get("id")}
    evidence_ids = {item["id"] for item in evidence if item.get("id")}

    missing_evidence_nodes = [node["id"] for node in nodes if node.get("confidence") == "已验证" and not node.get("evidence_id")]
    missing_evidence_edges = [edge["id"] for edge in edges if edge.get("confidence") == "已验证" and not edge.get("evidence_id")]
    unknown_evidence = [
        item.get("id", "")
        for item in nodes + edges
        if item.get("evidence_id") and item.get("evidence_id") not in evidence_ids
    ]
    dangling_edges = [
        edge["id"]
        for edge in edges
        if edge.get("from") not in node_ids or edge.get("to") not in node_ids
    ]
    unverified_counts = {
        "nodes": sum(1 for node in nodes if node.get("confidence") == "未验证"),
        "edges": sum(1 for edge in edges if edge.get("confidence") == "未验证"),
    }

    if missing_evidence_nodes or missing_evidence_edges:
        warnings.append(
            {
                "type": "verified_without_evidence_id",
                "count": len(missing_evidence_nodes) + len(missing_evidence_edges),
                "sample": (missing_evidence_nodes + missing_evidence_edges)[:20],
            }
        )
    if unknown_evidence:
        warnings.append({"type": "unknown_evidence_id", "count": len(unknown_evidence), "sample": unknown_evidence[:20]})
    if dangling_edges:
        warnings.append({"type": "dangling_edge", "count": len(dangling_edges), "sample": dangling_edges[:20]})
    if unverified_counts["nodes"] or unverified_counts["edges"]:
        warnings.append({"type": "unverified_items", "count": unverified_counts})
    return warnings


def build_explorer_data(code_map: dict[str, Any], source_path: str, max_summary_chars: int = 240) -> dict[str, Any]:
    evidence = [
        evidence_projection(item, max_summary_chars)
        for item in code_map.get(K_EVIDENCE, [])
        if isinstance(item, dict)
    ]
    nodes = [node_projection(item) for item in code_map.get(K_NODES, []) if isinstance(item, dict)]
    edges = [edge_projection(item) for item in code_map.get(K_EDGES, []) if isinstance(item, dict)]

    confidence_counts = Counter([item.get("confidence", "") for item in nodes + edges])
    payload = {
        "schema": SCHEMA,
        "source": {
            "code_map_json": source_path,
            "description": compact_text(code_map.get(K_DESC, ""), max_chars=max_summary_chars),
        },
        "counts": {"evidence": len(evidence), "nodes": len(nodes), "edges": len(edges)},
        "filters": {
            "node_types": sorted_values({node.get("type", "") for node in nodes}),
            "edge_types": sorted_values({edge.get("type", "") for edge in edges}),
            "confidence": sorted_values(set(confidence_counts)),
            "evidence_types": sorted_values({item.get("type", "") for item in evidence}),
        },
        "nodes": nodes,
        "edges": edges,
        "evidence": evidence,
        "warnings": build_warnings(nodes, edges, evidence),
        "policy": {
            "confidence_preserved": True,
            "raw_evidence_included": False,
            "no_vendor": True,
            "projection_is_fact_source": False,
        },
    }
    return payload


def markdown_summary(data: dict[str, Any]) -> str:
    counts = data.get("counts", {})
    lines = [
        "# Explorer Data 导出摘要",
        "",
        f"- schema: `{data.get('schema', '')}`",
        f"- code-map JSON: `{data.get('source', {}).get('code_map_json', '')}`",
        f"- 证据: {counts.get('evidence', 0)}",
        f"- 节点: {counts.get('nodes', 0)}",
        f"- 边: {counts.get('edges', 0)}",
        f"- warning: {len(data.get('warnings', []))}",
        "",
        "## 边界",
        "",
        "- 保留输入置信度。",
        "- 不包含 raw evidence。",
        "- 不复制外部 dashboard 实现。",
    ]
    return "\n".join(lines) + "\n"


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Export static explorer data from an explicit code-map JSON")
    parser.add_argument("--code-map-json", required=True)
    parser.add_argument("--output")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--max-summary-chars", type=int, default=240)
    parser.add_argument("--format", choices=["json", "markdown"], default="json")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        code_map = load_code_map(args.code_map_json)
        data = build_explorer_data(code_map, args.code_map_json, max_summary_chars=args.max_summary_chars)
        text = dump_json(data) + "\n" if args.format == "json" else markdown_summary(data)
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
