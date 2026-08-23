#!/usr/bin/env python3
"""Code Map legacy JSON <-> Unified Graph IR v1 adapter and query CLI."""

from __future__ import annotations

import argparse
import base64
import importlib.util
import json
from pathlib import Path
import sys
from typing import Any, Mapping


def load_graph_ir():
    roots = [Path(__file__).resolve().parents[2], Path(__file__).resolve().parents[3]]
    candidates = [root / "wuyong-task-wizard" / "internal-runtime" / "graph-ir" / "unified_graph_ir.py" for root in roots]
    for candidate in candidates:
        if candidate.is_file():
            name = "wuyong_unified_graph_ir"
            if name in sys.modules:
                return sys.modules[name]
            spec = importlib.util.spec_from_file_location(name, candidate)
            if spec is None or spec.loader is None:
                break
            module = importlib.util.module_from_spec(spec); sys.modules[name] = module; spec.loader.exec_module(module)
            return module
    raise RuntimeError("canonical Unified Graph IR is unavailable; install wuyong-task-wizard beside wuyong-code-map")


IR = load_graph_ir()
_LEGACY_TO_STATUS = {"已验证": ("verified", "high"), "可能": ("candidate", "medium"), "未验证": ("unverified", "low")}
_STATUS_TO_LEGACY = {"verified": "已验证", "candidate": "可能", "unverified": "未验证", "contradicted": "未验证", "superseded": "未验证"}


def _pack_legacy(value: Mapping[str, Any]) -> str:
    raw = json.dumps(dict(value), ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return "legacy-json:" + base64.urlsafe_b64encode(raw).decode("ascii")


def _unpack_legacy(value: str) -> dict[str, Any]:
    if not value.startswith("legacy-json:"): return {}
    try: return json.loads(base64.urlsafe_b64decode(value.removeprefix("legacy-json:")).decode("utf-8"))
    except (ValueError, json.JSONDecodeError): return {}


def _refs(value: Any) -> tuple[str, ...]:
    if not value: return ()
    if isinstance(value, str): return (value,)
    return tuple(str(item) for item in value)


def legacy_to_graph(payload: Mapping[str, Any], *, namespace: str = "code-map", graph_id: str = "code-map", revision: int = 0):
    metadata = {key: value for key, value in payload.items() if key not in {"证据", "节点", "边"}}
    metadata_id = IR.stable_evidence_id(namespace, "legacy-document://metadata", graph_id, "legacy-document-metadata")
    evidence = [IR.Evidence(id=metadata_id, kind="adapter_metadata", source_uri="legacy-document://metadata",
        source_path=graph_id, source_version=_pack_legacy(metadata), capture_method="legacy-document-metadata",
        extractor="wuyong-code-map", extractor_version="1", summary="Legacy Code Map top-level metadata")]
    evidence_map: dict[str, str] = {}
    for legacy in payload.get("证据", ()):
        legacy_id = str(legacy.get("编号", "")); source = str(legacy.get("来源", ""))
        evidence_id = IR.stable_evidence_id(namespace, source or "legacy-code-map", legacy_id, "legacy-adapter")
        evidence_map[legacy_id] = evidence_id
        evidence.append(IR.Evidence(
            id=evidence_id, kind=str(legacy.get("类型", "legacy")), source_uri=source or "legacy-code-map",
            source_path=source, source_version=_pack_legacy(legacy), source_commit=str(legacy.get("commit编号", "")), capture_method="legacy-adapter",
            captured_at=str(legacy.get("更新时间", "")), extractor="wuyong-code-map", extractor_version="1",
            summary=str(legacy.get("摘要", "")),
        ))
    nodes = []; node_map: dict[str, str] = {}
    for legacy in payload.get("节点", ()):
        legacy_id = str(legacy.get("编号", "")); type_name = str(legacy.get("类型", "unknown"))
        node_id = IR.stable_node_id(namespace, type_name, legacy_id); node_map[legacy_id] = node_id
        status, confidence = _LEGACY_TO_STATUS.get(str(legacy.get("置信度", "未验证")), ("unverified", "low"))
        refs = tuple(evidence_map.get(item, item) for item in _refs(legacy.get("证据编号")))
        known = {"编号", "类型", "名称", "路径或定位符", "属性", "置信度", "证据编号", "commit编号", "更新时间"}
        properties = dict(legacy.get("属性") or {}); properties.update({"canonical_key": legacy_id, "legacy_id": legacy_id})
        if legacy.get("commit编号"): properties["legacy_commit"] = legacy["commit编号"]
        extra = {key: value for key, value in legacy.items() if key not in known}
        if extra: properties["legacy_extra"] = extra
        nodes.append(IR.Node(
            id=node_id, namespace=namespace, type=type_name, label=str(legacy.get("名称", legacy_id)),
            graph_kind="code", locator=str(legacy.get("路径或定位符", "")), properties=properties,
            verification_status=status, confidence=confidence, freshness="current", evidence_refs=refs,
            observed_at=str(legacy.get("更新时间", "")), revision=revision,
        ))
    edges = []
    for legacy in payload.get("边", ()):
        legacy_id = str(legacy.get("编号", "")); type_name = str(legacy.get("类型", "unknown"))
        source = node_map.get(str(legacy.get("起点节点", "")), str(legacy.get("起点节点", "")))
        target = node_map.get(str(legacy.get("终点节点", "")), str(legacy.get("终点节点", "")))
        edge_id = IR.stable_edge_id(namespace, type_name, source, target, legacy_id)
        status, confidence = _LEGACY_TO_STATUS.get(str(legacy.get("置信度", "未验证")), ("unverified", "low"))
        refs = tuple(evidence_map.get(item, item) for item in _refs(legacy.get("证据编号")))
        known = {"编号", "起点节点", "终点节点", "类型", "属性", "置信度", "证据编号", "commit编号", "更新时间"}
        properties = dict(legacy.get("属性") or {}); properties.update({"canonical_key": legacy_id, "legacy_id": legacy_id})
        if legacy.get("commit编号"): properties["legacy_commit"] = legacy["commit编号"]
        extra = {key: value for key, value in legacy.items() if key not in known}
        if extra: properties["legacy_extra"] = extra
        edges.append(IR.Edge(
            id=edge_id, namespace=namespace, type=type_name, source_id=source, target_id=target,
            label=type_name, graph_kind="code", properties=properties, verification_status=status,
            confidence=confidence, freshness="current", evidence_refs=refs,
            observed_at=str(legacy.get("更新时间", "")), revision=revision,
        ))
    graph = IR.GraphDocument(graph_id=graph_id, namespace=namespace, graph_kind="code", revision=revision,
                             evidence=tuple(evidence), nodes=tuple(nodes), edges=tuple(edges))
    IR.validate_graph(graph); return graph


def graph_to_legacy(graph: Any) -> dict[str, Any]:
    document = graph if isinstance(graph, IR.GraphDocument) else IR.GraphDocument.from_dict(graph); IR.validate_graph(document)
    metadata_items = [item for item in document.evidence if item.capture_method == "legacy-document-metadata"]
    top_level = _unpack_legacy(metadata_items[0].source_version) if metadata_items else {"说明": "Unified Graph IR v1 的 Code Map legacy projection"}
    evidence_ids = {item.id: str(_unpack_legacy(item.source_version).get("编号", item.id)) for item in document.evidence}
    node_ids = {item.id: str(item.properties.get("legacy_id", item.id)) for item in document.nodes}
    evidence = []
    for item in sorted(document.evidence, key=lambda x: x.id):
        if item.capture_method == "legacy-document-metadata": continue
        original = _unpack_legacy(item.source_version)
        value = dict(original) if original else {"编号": evidence_ids[item.id], "类型": item.kind, "来源": item.source_path or item.source_uri, "摘要": item.summary}
        value.update({"编号": evidence_ids[item.id], "类型": item.kind, "来源": item.source_path or item.source_uri, "摘要": item.summary})
        evidence.append(value)
    nodes = []
    for item in sorted(document.nodes, key=lambda x: x.id):
        properties = {key: value for key, value in item.properties.items() if key not in {"canonical_key", "legacy_id", "legacy_extra", "legacy_commit"}}
        value = {"编号": node_ids[item.id], "类型": item.type, "名称": item.label,
                 "置信度": _STATUS_TO_LEGACY[item.verification_status]}
        if item.locator: value["路径或定位符"] = item.locator
        if properties: value["属性"] = properties
        if item.evidence_refs:
            refs = [evidence_ids.get(ref, ref) for ref in item.evidence_refs]; value["证据编号"] = refs[0] if len(refs) == 1 else refs
        if item.properties.get("legacy_commit"): value["commit编号"] = item.properties["legacy_commit"]
        if item.observed_at: value["更新时间"] = item.observed_at
        value.update(item.properties.get("legacy_extra", {})); nodes.append(value)
    edges = []
    for item in sorted(document.edges, key=lambda x: x.id):
        properties = {key: value for key, value in item.properties.items() if key not in {"canonical_key", "legacy_id", "legacy_extra", "legacy_commit"}}
        value = {"编号": str(item.properties.get("legacy_id", item.id)), "起点节点": node_ids.get(item.source_id, item.source_id),
                 "终点节点": node_ids.get(item.target_id, item.target_id), "类型": item.type,
                 "置信度": _STATUS_TO_LEGACY[item.verification_status]}
        if properties: value["属性"] = properties
        if item.evidence_refs:
            refs = [evidence_ids.get(ref, ref) for ref in item.evidence_refs]; value["证据编号"] = refs[0] if len(refs) == 1 else refs
        if item.properties.get("legacy_commit"): value["commit编号"] = item.properties["legacy_commit"]
        if item.observed_at: value["更新时间"] = item.observed_at
        value.update(item.properties.get("legacy_extra", {})); edges.append(value)
    return {**top_level, "证据": evidence, "节点": nodes, "边": edges}


def query_graph(graph: Any, query: str, **options: Any) -> dict[str, Any]:
    index = IR.GraphIndex(graph)
    assurance_receipt = options.get("assurance_receipt")
    if not isinstance(assurance_receipt, Mapping):
        assurance_receipt = {}
    common = {
        "limit": int(options.get("limit", 100)),
        "edge_limit": int(options.get("edge_limit", 0)),
        "evidence_limit": int(options.get("evidence_limit", 0)),
        "token_budget": int(options.get("token_budget", 0)),
        "coverage_status": str(options.get("coverage_status", "unknown")),
        "graph_freshness": str(options.get("graph_freshness", "unknown")),
        "blind_spots": _refs(options.get("blind_spots")),
        # Only an in-process caller can supply the graph-bound structured
        # receipt.  The public CLI exposes neither this value nor the legacy
        # boolean, so full/current strings alone remain advisory.
        "assurance_receipt": dict(assurance_receipt),
        "assurance_verified": bool(options.get("assurance_verified", False)),
    }
    if query == "get-node":
        result = index.retrieve(IR.QuerySpec(start_ids=(str(options["node_id"]),), **common))
        node = index.get_node(result.node_ids[0]) if result.node_ids else None
        return {"node": node.to_dict() if node else None, **result.to_dict()}
    if query == "neighbors": result = index.retrieve(IR.QuerySpec(start_ids=(str(options["node_id"]),), direction=str(options.get("direction", "both")), max_depth=1, **common))
    elif query == "shortest-path": return {"path": list(index.shortest_path(str(options["source_id"]), str(options["target_id"]), direction=str(options.get("direction", "both"))))}
    elif query == "path": return {"paths": [list(path) for path in index.paths(str(options["source_id"]), str(options["target_id"]), direction=str(options.get("direction", "both")))]}
    elif query == "impact": result = index.retrieve(IR.QuerySpec(start_ids=_refs(options.get("node_ids")), direction=str(options.get("direction", "downstream")), max_depth=int(options.get("max_depth", 3)), **common))
    elif query == "provenance": return {"evidence": [item.to_dict() for item in index.provenance(node_ids=_refs(options.get("node_ids")), edge_ids=_refs(options.get("edge_ids")))]}
    elif query == "temporal": result = index.retrieve(IR.QuerySpec(as_of=str(options["as_of"]), **common))
    elif query == "cross-domain": result = index.cross_domain(_refs(options.get("node_ids")), **common)
    elif query == "subgraph": return index.subgraph(_refs(options.get("node_ids"))).to_dict()
    else: result = index.retrieve(IR.QuerySpec(text=str(options.get("text", "")), max_depth=int(options.get("max_depth", 0)), as_of=str(options.get("as_of", "")), **common))
    return result.to_dict()


def main() -> int:
    parser = argparse.ArgumentParser(description="Code Map adapter for Unified Graph IR v1")
    parser.add_argument("action", choices=("legacy-to-ir", "ir-to-legacy", "query", "metrics")); parser.add_argument("--input", required=True)
    parser.add_argument("--query", default="search"); parser.add_argument("--text", default=""); parser.add_argument("--node-id", action="append", default=[])
    parser.add_argument("--edge-id", action="append", default=[]); parser.add_argument("--as-of", default="")
    parser.add_argument("--source-id", default=""); parser.add_argument("--target-id", default=""); parser.add_argument("--direction", default="both"); parser.add_argument("--max-depth", type=int, default=3)
    parser.add_argument("--limit", type=int, default=100); parser.add_argument("--edge-limit", type=int, default=0)
    parser.add_argument("--evidence-limit", type=int, default=0); parser.add_argument("--token-budget", type=int, default=0)
    parser.add_argument("--coverage-status", choices=("full", "partial", "unknown"), default="unknown")
    parser.add_argument("--graph-freshness", choices=("current", "stale", "unknown"), default="unknown")
    parser.add_argument("--blind-spot", action="append", default=[])
    args = parser.parse_args(); payload = json.loads(Path(args.input).read_text(encoding="utf-8"))
    if args.action == "legacy-to-ir": output = legacy_to_graph(payload).to_dict()
    elif args.action == "ir-to-legacy": output = graph_to_legacy(payload)
    elif args.action == "metrics": output = IR.quality_metrics(payload)
    else: output = query_graph(payload, args.query, text=args.text, node_ids=args.node_id, edge_ids=args.edge_id, node_id=(args.node_id[0] if args.node_id else ""), source_id=args.source_id, target_id=args.target_id, as_of=args.as_of, direction=args.direction, max_depth=args.max_depth, limit=args.limit, edge_limit=args.edge_limit, evidence_limit=args.evidence_limit, token_budget=args.token_budget, coverage_status=args.coverage_status, graph_freshness=args.graph_freshness, blind_spots=args.blind_spot)
    print(json.dumps(output, ensure_ascii=False, sort_keys=True)); return 0


if __name__ == "__main__": raise SystemExit(main())
