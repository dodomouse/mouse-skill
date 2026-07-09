#!/usr/bin/env python3
"""Render DiagramSpec to deterministic SVG, HTML, Mermaid, and DOT."""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import math
import shutil
import sys
import tempfile
import textwrap
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from validate_diagram import read_spec, stable_json, validate_spec  # noqa: E402


DEFAULT_THEME = {
    "background": "#ffffff",
    "text": "#111827",
    "node_fill": "#ffffff",
    "node_stroke": "#2f3a45",
    "edge": "#2f3a45",
    "primary": "#2563eb",
    "success": "#15803d",
    "failure": "#b91c1c",
    "warning": "#b45309",
    "font_family": '"Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", "Source Han Sans SC", sans-serif',
}


def canvas_size(spec: dict[str, Any]) -> tuple[int, int]:
    canvas = spec.get("canvas") if isinstance(spec.get("canvas"), dict) else {}
    return int(canvas.get("width", 1200)), int(canvas.get("height", 800))


def layout_spec(spec: dict[str, Any]) -> dict[str, Any]:
    data = json.loads(json.dumps(spec, ensure_ascii=False))
    layout = data.get("layout") if isinstance(data.get("layout"), dict) else {}
    mode = layout.get("mode", "auto-layered")
    if mode == "manual":
        return data
    nodes = data.get("nodes") or []
    lanes = {lane.get("id"): idx for idx, lane in enumerate(data.get("lanes") or []) if isinstance(lane, dict)}
    node_gap = int(layout.get("node_gap", 48))
    layer_gap = int(layout.get("layer_gap", 96))
    margin_x = int(layout.get("margin_x", 80))
    margin_y = int(layout.get("margin_y", 90))
    direction = layout.get("direction", "TB")
    buckets: dict[tuple[int, int], list[dict[str, Any]]] = {}
    for node in nodes:
        if not isinstance(node, dict):
            continue
        rank = int(node.get("rank", 0))
        lane_index = lanes.get(node.get("lane"), 0)
        buckets.setdefault((lane_index, rank), []).append(node)
    for (lane_index, rank), bucket in sorted(buckets.items()):
        bucket.sort(key=lambda item: (int(item.get("order", 0)), str(item.get("id", ""))))
        for order, node in enumerate(bucket):
            w = int(node.get("width", 160))
            h = int(node.get("height", 72))
            if mode == "grid":
                cols = max(1, int(layout.get("columns", 3)))
                row = order // cols
                col = order % cols
                node["x"] = margin_x + col * (w + node_gap)
                node["y"] = margin_y + rank * (h + layer_gap) + row * (h + node_gap)
            elif direction == "LR":
                node["x"] = margin_x + rank * (w + layer_gap)
                node["y"] = margin_y + lane_index * 150 + order * (h + node_gap)
            else:
                node["x"] = margin_x + lane_index * 260 + order * (w + node_gap)
                node["y"] = margin_y + rank * (h + layer_gap)
    return data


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
    for custom in node.get("ports") or []:
        if isinstance(custom, dict) and custom.get("name") == port:
            return (x1 + float(custom.get("x", 0.5)) * (x2 - x1), y1 + float(custom.get("y", 0.5)) * (y2 - y1))
    return ((x1 + x2) / 2, (y1 + y2) / 2)


def edge_points(edge: dict[str, Any], nodes: dict[str, dict[str, Any]]) -> list[tuple[float, float]]:
    src = nodes[edge["source"]]
    dst = nodes[edge["target"]]
    start = point_for_port(src, edge.get("source_port") or "bottom")
    end = point_for_port(dst, edge.get("target_port") or "top")
    points = [start]
    waypoints = edge.get("waypoints") or []
    if waypoints:
        points.extend((float(item.get("x", 0)), float(item.get("y", 0))) for item in waypoints if isinstance(item, dict))
    else:
        if abs(start[0] - end[0]) > 1 and abs(start[1] - end[1]) > 1:
            points.extend([(start[0], (start[1] + end[1]) / 2), (end[0], (start[1] + end[1]) / 2)])
    points.append(end)
    return points


def path_data(points: list[tuple[float, float]]) -> str:
    first, *rest = points
    parts = [f"M {first[0]:.1f} {first[1]:.1f}"]
    parts.extend(f"L {x:.1f} {y:.1f}" for x, y in rest)
    return " ".join(parts)


def label_point(points: list[tuple[float, float]]) -> tuple[float, float]:
    if len(points) < 2:
        return points[0]
    seg_lengths = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(points, points[1:])]
    total = sum(seg_lengths)
    target = total / 2
    walked = 0.0
    for length, a, b in zip(seg_lengths, points, points[1:]):
        if walked + length >= target:
            ratio = 0 if length == 0 else (target - walked) / length
            return (a[0] + (b[0] - a[0]) * ratio, a[1] + (b[1] - a[1]) * ratio)
        walked += length
    return points[-1]


def wrap_lines(text: str, width: int) -> list[str]:
    if not text:
        return []
    lines: list[str] = []
    max_chars = max(4, int(width / 8))
    for raw in str(text).splitlines():
        wrapped = textwrap.wrap(raw, width=max_chars, break_long_words=True) or [""]
        lines.extend(wrapped)
    return lines


def node_shape(node_type: str) -> str:
    if node_type == "decision":
        return "diamond"
    if node_type in {"database", "storage"}:
        return "database"
    if node_type in {"start", "end", "state"}:
        return "round"
    return "rect"


def node_colors(node: dict[str, Any], theme: dict[str, str]) -> tuple[str, str]:
    style = node.get("style") if isinstance(node.get("style"), dict) else {}
    fill = style.get("fill") or theme["node_fill"]
    stroke = style.get("stroke") or theme["node_stroke"]
    if node.get("type") == "success":
        stroke = theme.get("success", stroke)
    if node.get("type") == "failure":
        stroke = theme.get("failure", stroke)
    if node.get("type") == "warning":
        stroke = theme.get("warning", stroke)
    return fill, stroke


def render_svg(spec: dict[str, Any]) -> str:
    spec = layout_spec(spec)
    width, height = canvas_size(spec)
    theme = dict(DEFAULT_THEME)
    if isinstance(spec.get("theme"), dict):
        theme.update({str(k): str(v) for k, v in spec["theme"].items()})
    nodes = {node["id"]: node for node in spec.get("nodes", []) if isinstance(node, dict) and node.get("id")}
    svg: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="diagram-title diagram-desc">',
        f'<title id="diagram-title">{html.escape(str(spec.get("title", "")))}</title>',
        f'<desc id="diagram-desc">{html.escape(str(spec.get("description", "")))}</desc>',
        "<defs>",
        '<marker id="arrow-forward" markerWidth="10" markerHeight="10" refX="9" refY="3" orient="auto" markerUnits="strokeWidth"><path d="M0,0 L0,6 L9,3 z" fill="#2f3a45"/></marker>',
        "</defs>",
        f'<rect id="canvas-background" x="0" y="0" width="{width}" height="{height}" fill="{theme["background"]}"/>',
        f'<style>text{{font-family:{theme["font_family"]};fill:{theme["text"]};font-size:14px}} .edge-label{{font-size:12px;font-weight:600}} .node-title{{font-weight:600}}</style>',
    ]
    for lane in spec.get("lanes") or []:
        if not isinstance(lane, dict):
            continue
        x = float(lane.get("x", 20))
        y = float(lane.get("y", 70))
        w = float(lane.get("width", width - 40))
        h = float(lane.get("height", 120))
        svg.append(f'<g id="lane-{html.escape(str(lane.get("id", "")))}">')
        svg.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" fill="none" stroke="#cbd5e1" stroke-dasharray="6 4"/>')
        svg.append(f'<text x="{x + 12:.1f}" y="{y + 22:.1f}" class="node-title">{html.escape(str(lane.get("title", lane.get("id", ""))))}</text>')
        svg.append("</g>")
    svg.append('<g id="edges">')
    for edge in spec.get("edges") or []:
        if not isinstance(edge, dict) or edge.get("source") not in nodes or edge.get("target") not in nodes:
            continue
        pts = edge_points(edge, nodes)
        style = edge.get("style") if isinstance(edge.get("style"), dict) else {}
        stroke = style.get("stroke") or theme["edge"]
        dash = ' stroke-dasharray="7 5"' if style.get("line") == "dashed" or edge.get("branch_role") in {"async", "dependency"} else ""
        marker = "" if edge.get("direction") == "none" else ' marker-end="url(#arrow-forward)"'
        if edge.get("direction") == "both":
            marker = ' marker-start="url(#arrow-forward)" marker-end="url(#arrow-forward)"'
        svg.append(f'<path id="edge-{html.escape(str(edge["id"]))}" d="{path_data(pts)}" fill="none" stroke="{html.escape(str(stroke))}" stroke-width="2"{dash}{marker}/>')
        label = str(edge.get("label") or "")
        if label:
            lx, ly = label_point(pts)
            svg.append(f'<text id="edge-label-{html.escape(str(edge["id"]))}" class="edge-label" x="{lx:.1f}" y="{ly - 6:.1f}" text-anchor="middle">{html.escape(label)}</text>')
    svg.append("</g>")
    svg.append('<g id="nodes">')
    for node in sorted(nodes.values(), key=lambda item: str(item.get("id"))):
        x1, y1, x2, y2 = node_rect(node)
        w = x2 - x1
        h = y2 - y1
        fill, stroke = node_colors(node, theme)
        node_id = html.escape(str(node["id"]))
        svg.append(f'<g id="node-{node_id}">')
        shape = node_shape(str(node.get("type", "process")))
        if shape == "diamond":
            points = f"{(x1+x2)/2:.1f},{y1:.1f} {x2:.1f},{(y1+y2)/2:.1f} {(x1+x2)/2:.1f},{y2:.1f} {x1:.1f},{(y1+y2)/2:.1f}"
            svg.append(f'<polygon points="{points}" fill="{html.escape(str(fill))}" stroke="{html.escape(str(stroke))}" stroke-width="2"/>')
        elif shape == "database":
            svg.append(f'<rect x="{x1:.1f}" y="{y1:.1f}" width="{w:.1f}" height="{h:.1f}" rx="8" fill="{html.escape(str(fill))}" stroke="{html.escape(str(stroke))}" stroke-width="2"/>')
            svg.append(f'<path d="M{x1:.1f},{y1+16:.1f} C{x1+40:.1f},{y1+30:.1f} {x2-40:.1f},{y1+30:.1f} {x2:.1f},{y1+16:.1f}" fill="none" stroke="{html.escape(str(stroke))}" stroke-width="1.5"/>')
        else:
            rx = 24 if shape == "round" else 6
            svg.append(f'<rect x="{x1:.1f}" y="{y1:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" fill="{html.escape(str(fill))}" stroke="{html.escape(str(stroke))}" stroke-width="2"/>')
        lines = wrap_lines(str(node.get("text", "")), int(w - 24))
        start_y = y1 + h / 2 - (len(lines) - 1) * 9
        for idx, line in enumerate(lines[:5]):
            svg.append(f'<text x="{(x1+x2)/2:.1f}" y="{start_y + idx * 18:.1f}" text-anchor="middle" dominant-baseline="middle">{html.escape(line)}</text>')
        svg.append("</g>")
    svg.append("</g>")
    for panel in spec.get("panels") or []:
        if not isinstance(panel, dict):
            continue
        x = float(panel.get("x", width - 260))
        y = float(panel.get("y", 80))
        w = float(panel.get("width", 220))
        h = float(panel.get("height", 160))
        svg.append(f'<g id="panel-{html.escape(str(panel.get("id", "panel")))}"><rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="6" fill="#f8fafc" stroke="#cbd5e1"/>')
        for idx, line in enumerate(wrap_lines(str(panel.get("text", panel.get("title", ""))), int(w - 24))[:8]):
            svg.append(f'<text x="{x+12:.1f}" y="{y+26+idx*18:.1f}">{html.escape(line)}</text>')
        svg.append("</g>")
    footer = spec.get("footer") if isinstance(spec.get("footer"), dict) else {}
    if footer.get("text"):
        svg.append(f'<g id="footer"><rect x="24" y="{height-54}" width="{width-48}" height="34" rx="6" fill="#f1f5f9" stroke="#cbd5e1"/><text x="{width/2:.1f}" y="{height-32}" text-anchor="middle">{html.escape(str(footer["text"]))}</text></g>')
    svg.append("</svg>")
    return "\n".join(svg) + "\n"


def render_html(spec: dict[str, Any], svg_name: str) -> str:
    title = html.escape(str(spec.get("title", "Diagram")))
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title}</title>
  <style>body{{margin:0;background:#f8fafc;font-family:"Microsoft YaHei","PingFang SC","Noto Sans CJK SC","Source Han Sans SC",sans-serif}} main{{padding:24px}} object{{width:100%;height:calc(100vh - 48px);border:0;background:white}}</style>
</head>
<body><main><object data="{html.escape(svg_name)}" type="image/svg+xml" aria-label="{title}"></object></main></body>
</html>
"""


def render_mermaid(spec: dict[str, Any]) -> str:
    kind = "stateDiagram-v2" if spec.get("kind") == "state-machine" else "flowchart TD"
    lines = [kind]
    if kind.startswith("flowchart"):
        for node in spec.get("nodes") or []:
            lines.append(f'  {node["id"]}["{str(node.get("text", "")).replace(chr(34), chr(39))}"]')
        for edge in spec.get("edges") or []:
            label = f'|{edge.get("label")}|' if edge.get("label") else ""
            lines.append(f'  {edge["source"]} -->{label} {edge["target"]}')
    else:
        for edge in spec.get("edges") or []:
            label = f' : {edge.get("label")}' if edge.get("label") else ""
            lines.append(f'  {edge["source"]} --> {edge["target"]}{label}')
    return "\n".join(lines) + "\n"


def render_dot(spec: dict[str, Any]) -> str:
    lines = ["digraph diagram {", "  rankdir=TB;"]
    for node in spec.get("nodes") or []:
        label = str(node.get("text", "")).replace('"', "'")
        lines.append(f'  "{node["id"]}" [label="{label}"];')
    for edge in spec.get("edges") or []:
        label = str(edge.get("label", "")).replace('"', "'")
        attrs = f' [label="{label}"]' if label else ""
        lines.append(f'  "{edge["source"]}" -> "{edge["target"]}"{attrs};')
    lines.append("}")
    return "\n".join(lines) + "\n"


def write_atomic(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=str(path.parent), delete=False) as handle:
        handle.write(content)
        tmp = Path(handle.name)
    tmp.replace(path)


def output_stem(spec_path: Path, spec: dict[str, Any]) -> str:
    return str(spec.get("diagram_id") or spec_path.stem.replace(".diagram", ""))


def render_outputs(spec_path: Path, output_dir: Path, formats: set[str], *, validate: bool) -> dict[str, Any]:
    spec = read_spec(spec_path)
    stem = output_stem(spec_path, spec)
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, Any] = {"diagram_id": stem, "outputs": {}, "png_status": "not_requested"}
    spec_copy = output_dir / f"{stem}.diagram.json"
    write_atomic(spec_copy, stable_json(layout_spec(spec)))
    manifest["outputs"]["diagram_spec"] = spec_copy.name
    report = validate_spec(layout_spec(spec))
    if validate and report["final_decision"] != "pass":
        validation_path = output_dir / f"{stem}.validation.json"
        write_atomic(validation_path, stable_json(report))
        manifest["outputs"]["validation"] = validation_path.name
        raise ValueError(f"DiagramSpec validation failed: {report['errors']}")
    if "svg" in formats:
        svg_path = output_dir / f"{stem}.svg"
        svg_text = render_svg(spec)
        write_atomic(svg_path, svg_text)
        report = validate_spec(layout_spec(spec), svg_path=svg_path)
        manifest["outputs"]["svg"] = svg_path.name
    if "html" in formats:
        html_path = output_dir / f"{stem}.html"
        svg_name = f"{stem}.svg"
        if "svg" not in formats:
            write_atomic(output_dir / svg_name, render_svg(spec))
            manifest["outputs"]["svg"] = svg_name
        write_atomic(html_path, render_html(spec, svg_name))
        manifest["outputs"]["html"] = html_path.name
    if "mmd" in formats:
        mmd_path = output_dir / f"{stem}.mmd"
        write_atomic(mmd_path, render_mermaid(spec))
        manifest["outputs"]["mmd"] = mmd_path.name
    if "dot" in formats:
        dot_path = output_dir / f"{stem}.dot"
        write_atomic(dot_path, render_dot(spec))
        manifest["outputs"]["dot"] = dot_path.name
    if "png" in formats:
        manifest["png_status"] = "blocked"
        manifest["png_reason"] = "PNG adapter is not available and dependencies are not installed automatically."
    report["deterministic_render_status"] = deterministic_status(spec)
    validation_path = output_dir / f"{stem}.validation.json"
    write_atomic(validation_path, stable_json(report))
    manifest["outputs"]["validation"] = validation_path.name
    manifest["validation_status"] = report["final_decision"]
    manifest["spec_sha256"] = hashlib.sha256(stable_json(layout_spec(spec)).encode("utf-8")).hexdigest()
    manifest_path = output_dir / f"{stem}.manifest.json"
    write_atomic(manifest_path, stable_json(manifest))
    manifest["outputs"]["manifest"] = manifest_path.name
    return manifest


def deterministic_status(spec: dict[str, Any]) -> str:
    return "pass" if render_svg(spec) == render_svg(spec) else "fail"


def main() -> int:
    parser = argparse.ArgumentParser(description="Render DiagramSpec")
    parser.add_argument("--spec", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--formats", default="svg,html")
    parser.add_argument("--validate", action="store_true")
    args = parser.parse_args()
    formats = {item.strip().lower() for item in args.formats.split(",") if item.strip()}
    allowed = {"svg", "html", "mmd", "dot", "png"}
    unknown = formats - allowed
    if unknown:
        print(f"unknown formats: {sorted(unknown)}", file=sys.stderr)
        return 2
    try:
        manifest = render_outputs(Path(args.spec), Path(args.output_dir), formats, validate=args.validate)
    except Exception as exc:  # noqa: BLE001
        print(str(exc), file=sys.stderr)
        return 1
    print(stable_json(manifest), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
