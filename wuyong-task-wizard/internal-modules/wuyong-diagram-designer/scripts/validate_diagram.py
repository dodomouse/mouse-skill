#!/usr/bin/env python3
"""Validate DiagramSpec JSON and optional rendered SVG."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any


SUPPORTED_SCHEMA = {"1.0"}
KINDS = {
    "flowchart",
    "architecture",
    "component",
    "deployment",
    "topology",
    "data-flow",
    "state-machine",
    "sequence",
    "swimlane",
    "dependency",
    "decision-tree",
    "organization",
    "entity-relationship",
    "lifecycle",
    "infographic",
}
NODE_TYPES = {
    "start",
    "end",
    "process",
    "decision",
    "state",
    "actor",
    "component",
    "service",
    "database",
    "queue",
    "storage",
    "device",
    "network",
    "note",
    "warning",
    "success",
    "failure",
    "group",
    "lane",
    "panel",
    "summary",
    "custom",
}
BRANCH_ROLES = {
    "yes",
    "no",
    "true",
    "false",
    "success",
    "failure",
    "default",
    "condition",
    "transition",
    "dependency",
    "data",
    "control",
    "async",
    "sync",
}
PORTS = {"top", "right", "bottom", "left", "center"}
YES_LABELS = {"yes", "y", "true", "是", "成功"}
NO_LABELS = {"no", "n", "false", "否", "失败"}
FLOATING_BRANCH_RE = re.compile(r"^(yes|no|true|false|是|否|成功|失败)$", re.I)


def read_spec(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError("DiagramSpec root must be an object")
    return data


def stable_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def canvas_size(spec: dict[str, Any]) -> tuple[float, float]:
    canvas = spec.get("canvas") if isinstance(spec.get("canvas"), dict) else {}
    return float(canvas.get("width", 1200)), float(canvas.get("height", 800))


def node_rect(node: dict[str, Any]) -> tuple[float, float, float, float]:
    x = float(node.get("x", 0))
    y = float(node.get("y", 0))
    w = float(node.get("width", 160))
    h = float(node.get("height", 72))
    return x, y, x + w, y + h


def point_for_port(node: dict[str, Any], port: str) -> tuple[float, float]:
    x1, y1, x2, y2 = node_rect(node)
    if port == "top":
        return ((x1 + x2) / 2, y1)
    if port == "right":
        return (x2, (y1 + y2) / 2)
    if port == "bottom":
        return ((x1 + x2) / 2, y2)
    if port == "left":
        return (x1, (y1 + y2) / 2)
    return ((x1 + x2) / 2, (y1 + y2) / 2)


def custom_port_names(node: dict[str, Any]) -> set[str]:
    ports = node.get("ports", [])
    if not isinstance(ports, list):
        return set()
    names = set()
    for port in ports:
        if isinstance(port, dict) and isinstance(port.get("name"), str):
            names.add(port["name"])
    return names


def valid_port(node: dict[str, Any], port: str | None) -> bool:
    if not port:
        return True
    return port in PORTS or port in custom_port_names(node)


def branch_label_matches(role: str, label: str) -> bool:
    norm = label.strip().lower()
    if role in {"yes", "true"}:
        return norm in YES_LABELS
    if role in {"no", "false"}:
        return norm in NO_LABELS
    if role in {"success"}:
        return norm in {"success", "成功", "pass", "ok"}
    if role in {"failure"}:
        return norm in {"failure", "失败", "fail", "error", "拒绝"}
    return True


def segments(points: list[tuple[float, float]]) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    return list(zip(points, points[1:]))


def path_points(edge: dict[str, Any], nodes: dict[str, dict[str, Any]]) -> list[tuple[float, float]]:
    source = nodes[edge["source"]]
    target = nodes[edge["target"]]
    pts = [point_for_port(source, edge.get("source_port") or "bottom")]
    for waypoint in edge.get("waypoints") or []:
        if isinstance(waypoint, dict):
            pts.append((float(waypoint.get("x", 0)), float(waypoint.get("y", 0))))
    pts.append(point_for_port(target, edge.get("target_port") or "top"))
    return pts


def rects_overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])


def point_in_rect(point: tuple[float, float], rect: tuple[float, float, float, float], pad: float = 0) -> bool:
    x, y = point
    return rect[0] - pad <= x <= rect[2] + pad and rect[1] - pad <= y <= rect[3] + pad


def segment_intersects_rect(p1: tuple[float, float], p2: tuple[float, float], rect: tuple[float, float, float, float]) -> bool:
    if point_in_rect(p1, rect) or point_in_rect(p2, rect):
        return True
    x1, y1 = p1
    x2, y2 = p2
    rx1, ry1, rx2, ry2 = rect
    if x1 == x2:
        return rx1 <= x1 <= rx2 and max(min(y1, y2), ry1) <= min(max(y1, y2), ry2)
    if y1 == y2:
        return ry1 <= y1 <= ry2 and max(min(x1, x2), rx1) <= min(max(x1, x2), rx2)
    return False


def segment_cross(a1: tuple[float, float], a2: tuple[float, float], b1: tuple[float, float], b2: tuple[float, float]) -> bool:
    if a1 in (b1, b2) or a2 in (b1, b2):
        return False
    ax1, ay1 = a1
    ax2, ay2 = a2
    bx1, by1 = b1
    bx2, by2 = b2
    if ax1 == ax2 and by1 == by2:
        return min(bx1, bx2) < ax1 < max(bx1, bx2) and min(ay1, ay2) < by1 < max(ay1, ay2)
    if ay1 == ay2 and bx1 == bx2:
        return min(ax1, ax2) < bx1 < max(ax1, ax2) and min(by1, by2) < ay1 < max(by1, by2)
    return False


def estimate_text_overflow(node: dict[str, Any]) -> bool:
    text = str(node.get("text", ""))
    width = float(node.get("width", 160))
    height = float(node.get("height", 72))
    if not text:
        return False
    max_chars = max(4, int(width / 8))
    line_count = sum(max(1, math.ceil(len(line) / max_chars)) for line in text.splitlines() or [text])
    return line_count * 18 + 20 > height


def base_report() -> dict[str, Any]:
    return {
        "schema_status": "pass",
        "node_count": 0,
        "edge_count": 0,
        "decision_count": 0,
        "branch_validation_status": "pass",
        "dangling_edge_count": 0,
        "duplicate_edge_count": 0,
        "node_overlap_count": 0,
        "edge_node_intersection_count": 0,
        "overflow_warning_count": 0,
        "bounds_violation_count": 0,
        "svg_xml_status": "not_checked",
        "deterministic_render_status": "not_checked",
        "warnings": [],
        "errors": [],
        "final_decision": "pass",
    }


def validate_spec(spec: dict[str, Any], *, svg_path: Path | None = None) -> dict[str, Any]:
    report = base_report()
    errors: list[str] = report["errors"]
    warnings: list[str] = report["warnings"]
    width, height = canvas_size(spec)

    for field in ("schema_version", "diagram_id", "kind", "title", "nodes", "edges"):
        if field not in spec:
            errors.append(f"missing required field: {field}")
    if spec.get("schema_version") not in SUPPORTED_SCHEMA:
        errors.append(f"unsupported schema_version: {spec.get('schema_version')}")
    if spec.get("kind") not in KINDS:
        errors.append(f"unsupported kind: {spec.get('kind')}")
    nodes_list = spec.get("nodes")
    edges_list = spec.get("edges")
    if not isinstance(nodes_list, list):
        errors.append("nodes must be a list")
        nodes_list = []
    if not isinstance(edges_list, list):
        errors.append("edges must be a list")
        edges_list = []

    node_ids: set[str] = set()
    nodes: dict[str, dict[str, Any]] = {}
    for index, node in enumerate(nodes_list):
        if not isinstance(node, dict):
            errors.append(f"node[{index}] must be an object")
            continue
        node_id = str(node.get("id", ""))
        if not node_id:
            errors.append(f"node[{index}] missing id")
            continue
        if node_id in node_ids:
            errors.append(f"duplicate node id: {node_id}")
        node_ids.add(node_id)
        nodes[node_id] = node
        if node.get("type") not in NODE_TYPES:
            errors.append(f"{node_id}: unsupported node type {node.get('type')}")
        x1, y1, x2, y2 = node_rect(node)
        if x2 <= x1 or y2 <= y1:
            errors.append(f"{node_id}: width and height must be positive")
        if x1 < 0 or y1 < 0 or x2 > width or y2 > height:
            report["bounds_violation_count"] += 1
            errors.append(f"{node_id}: node outside canvas")
        seen_ports: set[str] = set()
        for port in node.get("ports") or []:
            if not isinstance(port, dict):
                errors.append(f"{node_id}: port must be object")
                continue
            name = str(port.get("name", ""))
            if not name:
                errors.append(f"{node_id}: port missing name")
            if name in seen_ports:
                errors.append(f"{node_id}: duplicate port name {name}")
            seen_ports.add(name)
            px = float(port.get("x", -1))
            py = float(port.get("y", -1))
            on_boundary = px in (0.0, 1.0) or py in (0.0, 1.0)
            if not (0 <= px <= 1 and 0 <= py <= 1 and on_boundary):
                errors.append(f"{node_id}: port {name} must be on node boundary")
        if estimate_text_overflow(node):
            report["overflow_warning_count"] += 1
            warnings.append(f"{node_id}: text may overflow node bounds")
        if node.get("type") not in {"decision"} and FLOATING_BRANCH_RE.match(str(node.get("text", "")).strip()):
            report["branch_validation_status"] = "fail"
            errors.append(f"{node_id}: floating branch label must be bound to an edge")

    edge_ids: set[str] = set()
    edge_keys: set[tuple[str, str, str, str, str]] = set()
    for index, edge in enumerate(edges_list):
        if not isinstance(edge, dict):
            errors.append(f"edge[{index}] must be an object")
            continue
        edge_id = str(edge.get("id", ""))
        if not edge_id:
            errors.append(f"edge[{index}] missing id")
            continue
        if edge_id in edge_ids:
            report["duplicate_edge_count"] += 1
            errors.append(f"duplicate edge id: {edge_id}")
        edge_ids.add(edge_id)
        source = str(edge.get("source", ""))
        target = str(edge.get("target", ""))
        if source not in nodes or target not in nodes:
            report["dangling_edge_count"] += 1
            errors.append(f"{edge_id}: dangling edge source={source} target={target}")
            continue
        source_port = str(edge.get("source_port") or "")
        target_port = str(edge.get("target_port") or "")
        if not valid_port(nodes[source], source_port):
            errors.append(f"{edge_id}: source_port does not exist: {source_port}")
        if not valid_port(nodes[target], target_port):
            errors.append(f"{edge_id}: target_port does not exist: {target_port}")
        if source == target and source_port == target_port and not edge.get("waypoints"):
            errors.append(f"{edge_id}: zero-length edge")
        role = str(edge.get("branch_role") or "default")
        label = str(edge.get("label") or "")
        if role not in BRANCH_ROLES:
            errors.append(f"{edge_id}: unsupported branch_role {role}")
        if label and role in {"yes", "no", "true", "false", "success", "failure"} and not branch_label_matches(role, label):
            report["branch_validation_status"] = "fail"
            errors.append(f"{edge_id}: branch_role {role} does not match label {label!r}")
        key = (source, target, source_port, target_port, role)
        if key in edge_keys:
            report["duplicate_edge_count"] += 1
            errors.append(f"{edge_id}: duplicate edge relationship")
        edge_keys.add(key)
        for waypoint in edge.get("waypoints") or []:
            if not isinstance(waypoint, dict):
                errors.append(f"{edge_id}: waypoint must be object")
                continue
            wx = float(waypoint.get("x", -1))
            wy = float(waypoint.get("y", -1))
            if wx < 0 or wy < 0 or wx > width or wy > height:
                report["bounds_violation_count"] += 1
                errors.append(f"{edge_id}: waypoint outside canvas")
        if edge.get("direction") not in (None, "", "forward", "backward", "both", "none"):
            errors.append(f"{edge_id}: invalid direction {edge.get('direction')}")

    decisions = [node for node in nodes.values() if node.get("type") == "decision"]
    report["decision_count"] = len(decisions)
    for node in decisions:
        metadata = node.get("metadata") if isinstance(node.get("metadata"), dict) else {}
        outgoing = [edge for edge in edges_list if isinstance(edge, dict) and edge.get("source") == node.get("id")]
        if metadata.get("decision_type", "binary") == "binary":
            yes_edges = [edge for edge in outgoing if edge.get("branch_role") in ("yes", "true")]
            no_edges = [edge for edge in outgoing if edge.get("branch_role") in ("no", "false")]
            if len(yes_edges) != 1:
                report["branch_validation_status"] = "fail"
                errors.append(f"{node['id']}: binary decision must have exactly one YES/TRUE edge")
            if len(no_edges) != 1:
                report["branch_validation_status"] = "fail"
                errors.append(f"{node['id']}: binary decision must have exactly one NO/FALSE edge")
            if yes_edges and no_edges:
                if yes_edges[0].get("id") == no_edges[0].get("id"):
                    errors.append(f"{node['id']}: YES and NO cannot share edge id")
                if yes_edges[0] is no_edges[0]:
                    errors.append(f"{node['id']}: YES and NO cannot be the same edge")
        else:
            allowed = metadata.get("allowed_branch_roles")
            if not isinstance(allowed, list) or not allowed:
                errors.append(f"{node['id']}: non-binary decision must declare allowed_branch_roles")
            labels = [str(edge.get("label") or edge.get("branch_role") or "") for edge in outgoing]
            if not metadata.get("allow_duplicate_branch_labels") and len(labels) != len(set(labels)):
                errors.append(f"{node['id']}: non-binary branch labels must be unique")

    node_items = list(nodes.values())
    for i, left in enumerate(node_items):
        for right in node_items[i + 1 :]:
            if rects_overlap(node_rect(left), node_rect(right)):
                report["node_overlap_count"] += 1
                warnings.append(f"nodes overlap: {left['id']} / {right['id']}")

    all_segments: list[tuple[str, tuple[float, float], tuple[float, float]]] = []
    for edge in edges_list:
        if not isinstance(edge, dict) or edge.get("source") not in nodes or edge.get("target") not in nodes:
            continue
        pts = path_points(edge, nodes)
        for p1, p2 in segments(pts):
            all_segments.append((str(edge.get("id")), p1, p2))
            for node_id, node in nodes.items():
                if node_id in {edge.get("source"), edge.get("target")}:
                    continue
                if segment_intersects_rect(p1, p2, node_rect(node)):
                    report["edge_node_intersection_count"] += 1
                    warnings.append(f"{edge.get('id')}: edge segment intersects node {node_id}")
    for i, (edge_a, a1, a2) in enumerate(all_segments):
        for edge_b, b1, b2 in all_segments[i + 1 :]:
            if edge_a != edge_b and segment_cross(a1, a2, b1, b2):
                warnings.append(f"edge segments cross: {edge_a} / {edge_b}")

    if svg_path:
        validate_svg(svg_path, nodes, edge_ids, report)

    report["node_count"] = len(nodes_list)
    report["edge_count"] = len(edges_list)
    if errors:
        report["schema_status"] = "fail"
        report["final_decision"] = "fail"
    return report


def validate_svg(svg_path: Path, nodes: dict[str, dict[str, Any]], edge_ids: set[str], report: dict[str, Any]) -> None:
    errors: list[str] = report["errors"]
    try:
        tree = ET.parse(svg_path)
    except Exception as exc:  # noqa: BLE001
        report["svg_xml_status"] = "fail"
        errors.append(f"svg xml parse failed: {exc}")
        return
    root = tree.getroot()
    report["svg_xml_status"] = "pass"
    text = svg_path.read_text(encoding="utf-8")
    external_refs = ("href=\"http://", "href='http://", "href=\"https://", "href='https://", "url(http://", "url(https://")
    if any(ref in text for ref in external_refs):
        errors.append("svg must not contain external network resources")
    if "<script" in text.lower():
        errors.append("svg must not contain script")
    if "base64" in text.lower() and "font" in text.lower():
        errors.append("svg must not embed font binaries")
    if "viewBox" not in root.attrib:
        errors.append("svg missing viewBox")
    ids = {elem.attrib.get("id") for elem in root.iter() if elem.attrib.get("id")}
    if "diagram-title" not in ids:
        errors.append("svg missing title")
    if "diagram-desc" not in ids:
        errors.append("svg missing desc")
    for node_id in nodes:
        if f"node-{node_id}" not in ids:
            errors.append(f"svg missing node DOM id: node-{node_id}")
    for edge_id in edge_ids:
        if f"edge-{edge_id}" not in ids:
            errors.append(f"svg missing edge DOM id: edge-{edge_id}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate DiagramSpec JSON")
    parser.add_argument("--spec", required=True)
    parser.add_argument("--svg")
    parser.add_argument("--output")
    args = parser.parse_args()
    try:
        report = validate_spec(read_spec(Path(args.spec)), svg_path=Path(args.svg) if args.svg else None)
    except Exception as exc:  # noqa: BLE001
        report = base_report()
        report["schema_status"] = "fail"
        report["final_decision"] = "fail"
        report["errors"].append(str(exc))
    rendered = stable_json(report)
    if args.output:
        Path(args.output).write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")
    return 0 if report["final_decision"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
