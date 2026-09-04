#!/usr/bin/env python3
"""构造可重建的 Code Map + Business Map 联合查询投影。"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any, Iterable, Mapping

IR_PATH = Path(__file__).resolve().parents[1] / "graph-ir" / "unified_graph_ir.py"


def _load_ir() -> Any:
    spec = importlib.util.spec_from_file_location("_wuyong_composite_graph_ir", IR_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("canonical Unified Graph IR is unavailable")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _digest(payload: Mapping[str, Any]) -> str:
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def build_projection(code_graph_payload: Mapping[str, Any], business_graph_payload: Mapping[str, Any], admitted_links: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    ir = _load_ir()
    code = ir.GraphDocument.from_dict(code_graph_payload)
    business = ir.GraphDocument.from_dict(business_graph_payload)
    ir.validate_graph(code)
    ir.validate_graph(business)
    code_ids = {str(item.get("id")) for item in code_graph_payload.get("nodes", []) if isinstance(item, Mapping)}
    business_ids = {str(item.get("id")) for item in business_graph_payload.get("nodes", []) if isinstance(item, Mapping)}
    allowed_relations = {"implemented_by", "exposed_by", "orchestrated_by", "persists_to", "validated_by", "tested_by", "documented_by", "configured_by", "depends_on"}
    links: list[dict[str, Any]] = []
    for source in admitted_links:
        if source.get("status") not in {"admitted", "superseded", "review_required", "stale"}:
            continue
        item = dict(source)
        if item.get("type") not in allowed_relations:
            item["status"] = "review_required"
            item["freshness"] = "stale"
            item["unresolved_reason"] = "unsupported relationship type"
        if str((item.get("from") or {}).get("id") or "") not in business_ids or str((item.get("to") or {}).get("id") or "") not in code_ids:
            item["status"] = "review_required"
            item["freshness"] = "stale"
            item["unresolved_reason"] = "relationship endpoint is absent from the projected maps"
        if str(item.get("code_observation_revision") or "") != str(code.revision):
            item["freshness"] = "stale"
            item["status"] = "review_required"
            item["stale_reason"] = "code-map revision changed; identity must be resolved again"
        if str(item.get("business_observation_revision") or "") != str(business.revision):
            item["freshness"] = "stale"
            item["status"] = "review_required"
            item["stale_reason"] = "business-map revision changed; relationship must be reviewed again"
        links.append(item)
    links.sort(key=lambda item: (str(item.get("relationship_id") or ""), json.dumps(item, ensure_ascii=False, sort_keys=True, separators=(",", ":"))))
    return {
        "schema_version": "wuyong-composite-projection/v1", "non_authoritative": True,
        "sources": [
            {"map": "code-map", "graph_id": code.graph_id, "revision": code.revision, "digest": _digest(code.to_dict())},
            {"map": "business-map", "graph_id": business.graph_id, "revision": business.revision, "digest": _digest(business.to_dict())},
        ],
        "links": links,
        "projection_digest": _digest({"code": _digest(code.to_dict()), "business": _digest(business.to_dict()), "links": links}),
    }
