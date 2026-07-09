#!/usr/bin/env python3
"""Build a single-file static dashboard from code-map explorer data.

The dashboard is an offline report. It does not load remote assets, start a
server, scan a project, or provide any control-plane actions.
"""

from __future__ import annotations

import argparse
import html
import json
import sys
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


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def embedded_json(data: dict[str, Any]) -> str:
    return (
        json.dumps(data, ensure_ascii=False, sort_keys=True)
        .replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
    )


def options(values: list[str]) -> str:
    lines = ['<option value="">全部</option>']
    for value in values:
        escaped = html.escape(value, quote=True)
        lines.append(f'<option value="{escaped}">{escaped}</option>')
    return "\n".join(lines)


def build_dashboard_html(data: dict[str, Any], title: str = "Code Map Dashboard") -> str:
    counts = data.get("counts", {})
    filters = data.get("filters", {})
    warnings = data.get("warnings", [])
    safe_title = html.escape(title)
    payload = embedded_json(data)
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{safe_title}</title>
  <style>
    :root {{
      color-scheme: light;
      --bg: #f7f7f5;
      --panel: #ffffff;
      --ink: #222222;
      --muted: #666666;
      --line: #d9d9d4;
      --accent: #0f766e;
      --warn: #a16207;
      --bad: #b42318;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      background: var(--bg);
      color: var(--ink);
      font: 14px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    }}
    header {{
      padding: 24px 28px 14px;
      border-bottom: 1px solid var(--line);
      background: var(--panel);
    }}
    h1 {{ margin: 0 0 8px; font-size: 24px; }}
    h2 {{ margin: 28px 0 12px; font-size: 18px; }}
    main {{ max-width: 1280px; margin: 0 auto; padding: 20px 24px 40px; }}
    .meta {{ color: var(--muted); margin: 0; }}
    .stats {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
      gap: 12px;
      margin: 16px 0 20px;
    }}
    .stat {{
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 12px 14px;
    }}
    .stat strong {{ display: block; font-size: 24px; }}
    .toolbar {{
      display: grid;
      grid-template-columns: minmax(220px, 1fr) repeat(3, minmax(150px, 210px));
      gap: 10px;
      align-items: end;
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 12px;
      margin: 14px 0;
    }}
    label {{ display: grid; gap: 4px; color: var(--muted); font-size: 12px; }}
    input, select {{
      width: 100%;
      border: 1px solid var(--line);
      border-radius: 6px;
      padding: 8px 9px;
      background: #fff;
      color: var(--ink);
      font: inherit;
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      overflow: hidden;
    }}
    th, td {{
      border-bottom: 1px solid var(--line);
      padding: 9px 10px;
      text-align: left;
      vertical-align: top;
    }}
    th {{ background: #ededeb; font-size: 12px; color: #444; }}
    tr:last-child td {{ border-bottom: 0; }}
    code {{
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 12px;
      word-break: break-word;
    }}
    .confidence {{ font-weight: 600; }}
    .confidence[data-value="未验证"] {{ color: var(--warn); }}
    .confidence[data-value="已验证"] {{ color: var(--accent); }}
    .warnings {{
      background: #fff7ed;
      border: 1px solid #fed7aa;
      border-radius: 8px;
      padding: 12px 14px;
    }}
    .empty {{ color: var(--muted); padding: 14px; }}
    @media (max-width: 820px) {{
      .toolbar {{ grid-template-columns: 1fr; }}
      main {{ padding: 14px; }}
      header {{ padding: 18px 16px 12px; }}
      table {{ font-size: 12px; }}
    }}
  </style>
</head>
<body>
  <header>
    <h1>{safe_title}</h1>
    <p class="meta">静态 code-map dashboard。只展示显式输入图谱的投影，不扫描项目，不包含 raw evidence。</p>
  </header>
  <main>
    <section class="stats" aria-label="counts">
      <div class="stat"><span>证据</span><strong>{int(counts.get("evidence", 0))}</strong></div>
      <div class="stat"><span>节点</span><strong>{int(counts.get("nodes", 0))}</strong></div>
      <div class="stat"><span>边</span><strong>{int(counts.get("edges", 0))}</strong></div>
      <div class="stat"><span>Warning</span><strong>{len(warnings)}</strong></div>
    </section>

    <section class="toolbar" aria-label="filters">
      <label>搜索
        <input id="search" type="search" placeholder="节点、边、证据编号或路径">
      </label>
      <label>节点类型
        <select id="nodeType">{options(filters.get("node_types", []))}</select>
      </label>
      <label>边类型
        <select id="edgeType">{options(filters.get("edge_types", []))}</select>
      </label>
      <label>置信度
        <select id="confidence">{options(filters.get("confidence", []))}</select>
      </label>
    </section>

    <section>
      <h2>节点</h2>
      <div id="nodes"></div>
    </section>

    <section>
      <h2>边</h2>
      <div id="edges"></div>
    </section>

    <section>
      <h2>证据摘要</h2>
      <div id="evidence"></div>
    </section>

    <section>
      <h2>Warnings</h2>
      <div id="warnings" class="warnings"></div>
    </section>
  </main>

  <script id="explorer-data" type="application/json">{payload}</script>
  <script>
    const data = JSON.parse(document.getElementById('explorer-data').textContent);
    const state = {{
      search: document.getElementById('search'),
      nodeType: document.getElementById('nodeType'),
      edgeType: document.getElementById('edgeType'),
      confidence: document.getElementById('confidence')
    }};
    function cell(value) {{
      return `<td>${{String(value ?? '').replace(/[&<>"']/g, char => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[char]))}}</td>`;
    }}
    function code(value) {{
      return `<code>${{String(value ?? '').replace(/[&<>"']/g, char => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[char]))}}</code>`;
    }}
    function matchesSearch(item) {{
      const query = state.search.value.trim().toLowerCase();
      if (!query) return true;
      return JSON.stringify(item).toLowerCase().includes(query);
    }}
    function renderTable(targetId, headers, rows, rowFn) {{
      const target = document.getElementById(targetId);
      if (!rows.length) {{
        target.innerHTML = '<div class="empty">无匹配项</div>';
        return;
      }}
      target.innerHTML = `<table><thead><tr>${{headers.map(h => `<th>${{h}}</th>`).join('')}}</tr></thead><tbody>${{rows.map(rowFn).join('')}}</tbody></table>`;
    }}
    function render() {{
      const confidence = state.confidence.value;
      const nodeRows = data.nodes.filter(item =>
        matchesSearch(item) &&
        (!state.nodeType.value || item.type === state.nodeType.value) &&
        (!confidence || item.confidence === confidence)
      );
      const edgeRows = data.edges.filter(item =>
        matchesSearch(item) &&
        (!state.edgeType.value || item.type === state.edgeType.value) &&
        (!confidence || item.confidence === confidence)
      );
      const evidenceRows = data.evidence.filter(matchesSearch);
      renderTable('nodes', ['编号', '类型', '名称', '定位符', '置信度', '证据'], nodeRows, item =>
        `<tr>${{cell(code(item.id))}}${{cell(item.type)}}${{cell(item.label)}}${{cell(code(item.locator))}}<td class="confidence" data-value="${{item.confidence}}">${{item.confidence}}</td>${{cell(code(item.evidence_id))}}</tr>`
      );
      renderTable('edges', ['编号', '类型', '起点', '终点', '置信度', '证据'], edgeRows, item =>
        `<tr>${{cell(code(item.id))}}${{cell(item.type)}}${{cell(code(item.from))}}${{cell(code(item.to))}}<td class="confidence" data-value="${{item.confidence}}">${{item.confidence}}</td>${{cell(code(item.evidence_id))}}</tr>`
      );
      renderTable('evidence', ['编号', '类型', '来源', '摘要'], evidenceRows, item =>
        `<tr>${{cell(code(item.id))}}${{cell(item.type)}}${{cell(code(item.source))}}${{cell(item.summary)}}</tr>`
      );
      const warningsTarget = document.getElementById('warnings');
      if (data.warnings.length) {{
        const pre = document.createElement('pre');
        pre.textContent = JSON.stringify(data.warnings, null, 2);
        warningsTarget.replaceChildren(pre);
      }} else {{
        warningsTarget.innerHTML = '<div class="empty">无 warning</div>';
      }}
    }}
    Object.values(state).forEach(input => input.addEventListener('input', render));
    render();
  </script>
</body>
</html>
"""


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Export a static HTML dashboard from code-map JSON or explorer data")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--code-map-json")
    group.add_argument("--explorer-data-json")
    parser.add_argument("--output")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--title", default="Code Map Dashboard")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        if args.explorer_data_json:
            data = load_explorer_data(args.explorer_data_json)
        else:
            code_map = load_code_map(args.code_map_json)
            data = build_explorer_data(code_map, args.code_map_json)
        text = build_dashboard_html(data, title=args.title)
        if args.output:
            write_text_lf(Path(args.output), text, force=args.force)
        else:
            print(text, end="")
        return 0
    except ExplorerExportError as exc:
        print(dump_json({"status": "fail", "problems": [str(exc)]}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
