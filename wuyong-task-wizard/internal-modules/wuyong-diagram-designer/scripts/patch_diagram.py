#!/usr/bin/env python3
"""Apply stable-ID DiagramSpec patch operations."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from validate_diagram import read_spec, stable_json, validate_spec  # noqa: E402


NODE_OPS = {"add_node", "update_node", "move_node", "resize_node", "remove_node"}
EDGE_OPS = {"add_edge", "update_edge", "reroute_edge", "remove_edge", "update_label", "update_branch_role", "update_style"}
PANEL_OPS = {"add_panel", "update_panel", "update_footer"}
ALLOWED_OPS = NODE_OPS | EDGE_OPS | PANEL_OPS


def write_atomic(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=str(path.parent), delete=False) as handle:
        handle.write(content)
        tmp = Path(handle.name)
    tmp.replace(path)


def by_id(items: list[dict[str, Any]], item_id: str, kind: str) -> dict[str, Any]:
    for item in items:
        if item.get("id") == item_id:
            return item
    raise KeyError(f"{kind} not found: {item_id}")


def allowed_payload(operation: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in operation.items() if key not in {"op", "id"}}


def apply_patch(spec: dict[str, Any], patch: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    data = json.loads(json.dumps(spec, ensure_ascii=False))
    operations = patch.get("operations")
    if not isinstance(operations, list):
        raise ValueError("patch operations must be a list")
    summary: list[dict[str, Any]] = []
    nodes = data.setdefault("nodes", [])
    edges = data.setdefault("edges", [])
    panels = data.setdefault("panels", [])
    for index, operation in enumerate(operations):
        if not isinstance(operation, dict):
            raise ValueError(f"operation[{index}] must be an object")
        op = operation.get("op")
        item_id = operation.get("id")
        if op not in ALLOWED_OPS:
            raise ValueError(f"unsupported op: {op}")
        before_hash = json.dumps(data, ensure_ascii=False, sort_keys=True)
        if op == "add_node":
            if any(item.get("id") == item_id for item in nodes):
                raise ValueError(f"node already exists: {item_id}")
            node = allowed_payload(operation)
            node["id"] = item_id
            nodes.append(node)
        elif op == "update_node":
            by_id(nodes, item_id, "node").update(allowed_payload(operation))
        elif op == "move_node":
            node = by_id(nodes, item_id, "node")
            node["x"] = operation["x"]
            node["y"] = operation["y"]
        elif op == "resize_node":
            node = by_id(nodes, item_id, "node")
            node["width"] = operation["width"]
            node["height"] = operation["height"]
        elif op == "remove_node":
            if any(edge.get("source") == item_id or edge.get("target") == item_id for edge in edges):
                raise ValueError(f"cannot remove node with connected edges: {item_id}")
            nodes[:] = [node for node in nodes if node.get("id") != item_id]
        elif op == "add_edge":
            if any(item.get("id") == item_id for item in edges):
                raise ValueError(f"edge already exists: {item_id}")
            edge = allowed_payload(operation)
            edge["id"] = item_id
            edges.append(edge)
        elif op == "update_edge":
            by_id(edges, item_id, "edge").update(allowed_payload(operation))
        elif op == "reroute_edge":
            edge = by_id(edges, item_id, "edge")
            edge["routing"] = operation.get("routing", edge.get("routing", "orthogonal"))
            edge["waypoints"] = operation.get("waypoints", [])
            for key in ("source_port", "target_port", "target", "source"):
                if key in operation:
                    edge[key] = operation[key]
        elif op == "remove_edge":
            edges[:] = [edge for edge in edges if edge.get("id") != item_id]
        elif op == "update_label":
            by_id(edges, item_id, "edge")["label"] = operation.get("label", "")
        elif op == "update_branch_role":
            by_id(edges, item_id, "edge")["branch_role"] = operation.get("branch_role", "default")
        elif op == "update_style":
            target = None
            for collection, kind in ((nodes, "node"), (edges, "edge")):
                try:
                    target = by_id(collection, item_id, kind)
                    break
                except KeyError:
                    continue
            if target is None:
                raise KeyError(f"style target not found: {item_id}")
            target["style"] = operation.get("style", {})
        elif op == "add_panel":
            if any(item.get("id") == item_id for item in panels):
                raise ValueError(f"panel already exists: {item_id}")
            panel = allowed_payload(operation)
            panel["id"] = item_id
            panels.append(panel)
        elif op == "update_panel":
            by_id(panels, item_id, "panel").update(allowed_payload(operation))
        elif op == "update_footer":
            footer = data.setdefault("footer", {})
            footer.update(allowed_payload(operation))
        after_hash = json.dumps(data, ensure_ascii=False, sort_keys=True)
        summary.append({"op": op, "id": item_id, "changed": before_hash != after_hash})
    return data, summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Patch DiagramSpec by stable ID")
    parser.add_argument("--spec", required=True)
    parser.add_argument("--patch", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--summary-output")
    parser.add_argument("--validate", action="store_true")
    args = parser.parse_args()
    try:
        spec = read_spec(Path(args.spec))
        patch = read_spec(Path(args.patch))
        result, summary = apply_patch(spec, patch)
        report = validate_spec(result)
        if args.validate and report["final_decision"] != "pass":
            raise ValueError(f"patched DiagramSpec validation failed: {report['errors']}")
        write_atomic(Path(args.output), stable_json(result))
        payload = {"status": "pass", "operations": summary, "validation": report}
        if args.summary_output:
            write_atomic(Path(args.summary_output), stable_json(payload))
        else:
            print(stable_json(payload), end="")
    except Exception as exc:  # noqa: BLE001
        payload = {"status": "fail", "errors": [str(exc)]}
        if args.summary_output:
            write_atomic(Path(args.summary_output), stable_json(payload))
        else:
            print(stable_json(payload), end="")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
