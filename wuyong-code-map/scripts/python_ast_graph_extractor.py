#!/usr/bin/env python3
"""Explicit-file Python AST adapter for Unified Graph IR, with regex fallback."""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
from pathlib import Path
import re
from typing import Iterable

from unified_graph_adapter import IR

EXTRACTOR_VERSION = "2"


class _DefinitionCollector(ast.NodeVisitor):
    def __init__(self): self.stack: list[str] = []; self.items: list[tuple[str, ast.AST, str]] = []; self.calls: list[tuple[str,str,int]] = []
    def _visit_definition(self, node: ast.AST, type_name: str) -> None:
        name = str(getattr(node, "name")); qualified = ".".join((*self.stack, name)); self.items.append((type_name, node, qualified))
        self.stack.append(name); self.generic_visit(node); self.stack.pop()
    def visit_ClassDef(self, node: ast.ClassDef) -> None: self._visit_definition(node, "class")
    def visit_FunctionDef(self, node: ast.FunctionDef) -> None: self._visit_definition(node, "function")
    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None: self._visit_definition(node, "function")
    def visit_Call(self, node: ast.Call) -> None:
        def call_name(value: ast.AST) -> str:
            if isinstance(value,ast.Name): return value.id
            if isinstance(value,ast.Attribute):
                parent=call_name(value.value); return f"{parent}.{value.attr}" if parent else value.attr
            return ""
        name=call_name(node.func)
        if self.stack and name: self.calls.append((".".join(self.stack),name,getattr(node,"lineno",0)))
        self.generic_visit(node)


def _inside(path: Path, root: Path) -> bool:
    try: path.relative_to(root); return True
    except ValueError: return False


def _resolve_file(project_root: str | Path, file_path: str | Path, no_touch_paths: Iterable[str | Path]) -> tuple[Path, Path]:
    root = Path(project_root).resolve(strict=True); requested = Path(file_path)
    target = (root / requested).resolve(strict=True) if not requested.is_absolute() else requested.resolve(strict=True)
    if not _inside(target, root): raise ValueError("repository escape")
    for item in no_touch_paths:
        boundary = (root / item).resolve(strict=False) if not Path(item).is_absolute() else Path(item).resolve(strict=False)
        if target == boundary or _inside(target, boundary): raise ValueError("no_touch path")
    if not target.is_file(): raise ValueError("explicit Python source file is required")
    return root, target


def _node(IR, namespace: str, type_name: str, key: str, label: str, locator: str, evidence_id: str, *, confidence: str = "high", properties=None):
    return IR.Node(id=IR.stable_node_id(namespace, type_name, key), namespace=namespace, type=type_name,
        label=label, graph_kind="code", locator=locator, properties={"canonical_key": key, **(properties or {})},
        verification_status="candidate", confidence=confidence, freshness="current", evidence_refs=(evidence_id,))


def extract_python_graph(project_root: str | Path, file_path: str | Path, *, namespace: str = "code-map", graph_id: str = "python-ast", no_touch_paths: Iterable[str | Path] = ()):
    root, target = _resolve_file(project_root, file_path, no_touch_paths); relative = target.relative_to(root).as_posix()
    raw = target.read_bytes(); digest = "sha256:" + hashlib.sha256(raw).hexdigest(); text = raw.decode("utf-8")
    evidence_id = IR.stable_evidence_id(namespace, f"file://{relative}", relative, "python-ast")
    evidence = IR.Evidence(id=evidence_id, kind="source_file", source_uri=f"file://{relative}", source_path=relative,
        source_digest=digest, capture_method="python-ast", extractor="wuyong-code-map.python-ast",
        extractor_version=EXTRACTOR_VERSION, summary="Python structure only; source content is not embedded")
    file_node = _node(IR, namespace, "file", relative, relative, relative, evidence_id)
    nodes = {file_node.id: file_node}; edges = {}; extraction_mode = "ast"; diagnostics = []
    try:
        tree = ast.parse(text, filename=relative)
        collector = _DefinitionCollector(); collector.visit(tree)
        for type_name, item, qualified_name in sorted(collector.items, key=lambda value: (getattr(value[1], "lineno", 0), value[0], value[2])):
            key = f"{relative}:{qualified_name}"; locator = f"{relative}:{getattr(item, 'lineno', 0)}"
            node = _node(IR, namespace, type_name, key, qualified_name, locator, evidence_id); nodes[node.id] = node
            edge_id = IR.stable_edge_id(namespace, "contains", file_node.id, node.id, key)
            edges[edge_id] = IR.Edge(id=edge_id, namespace=namespace, type="contains", source_id=file_node.id,
                target_id=node.id, label="contains", graph_kind="code", properties={"canonical_key": key},
                verification_status="candidate", confidence="high", freshness="current", evidence_refs=(evidence_id,))
        for item in ast.walk(tree):
            names = []; level = 0; imported_names = []
            if isinstance(item, ast.Import):
                names = [alias.name for alias in item.names]
            elif isinstance(item, ast.ImportFrom):
                level = item.level
                names = ["." * level + (item.module or "")]
                imported_names = [alias.name for alias in item.names]
            for name in names:
                if not name: continue
                module_key = name; module_properties = {}
                if level:
                    # Preserve the source spelling and package context without reading import targets.
                    relative_to = target.parent.relative_to(root).as_posix()
                    module_key = f"{relative_to}:{name}"
                    module_properties = {"relative_to": relative_to, "resolution": "unresolved"}
                target_node = _node(IR, namespace, "module", module_key, name, name, evidence_id,
                                    confidence="medium", properties=module_properties)
                nodes[target_node.id] = target_node; key = f"{relative}:{name}"
                edge_id = IR.stable_edge_id(namespace, "imports", file_node.id, target_node.id, key)
                previous_names = edges[edge_id].properties.get("imported_names", ()) if edge_id in edges else ()
                edges[edge_id] = IR.Edge(id=edge_id, namespace=namespace, type="imports", source_id=file_node.id,
                    target_id=target_node.id, label="imports", graph_kind="code", properties={
                        "canonical_key": key, "import_level": level,
                        "imported_names": sorted(set(previous_names) | set(imported_names)),
                    },
                    verification_status="candidate", confidence="medium", freshness="current", evidence_refs=(evidence_id,))
        for owner, callee, line in sorted(collector.calls):
            owner_id=IR.stable_node_id(namespace,"function",f"{relative}:{owner}")
            if owner_id not in nodes: continue
            target_key=f"symbol:{callee}"; target_node=_node(IR,namespace,"symbol",target_key,callee,f"{relative}:{line}",evidence_id,confidence="low")
            nodes[target_node.id]=target_node; key=f"{relative}:{owner}->{callee}"
            edge_id=IR.stable_edge_id(namespace,"calls",owner_id,target_node.id,key)
            edges[edge_id]=IR.Edge(id=edge_id,namespace=namespace,type="calls",source_id=owner_id,target_id=target_node.id,
                label="calls",graph_kind="code",locator=f"{relative}:{line}",properties={"canonical_key":key},
                verification_status="candidate",confidence="low",freshness="current",evidence_refs=(evidence_id,))
    except SyntaxError as error:
        extraction_mode = "regex-fallback"; diagnostics.append({"code": "python_syntax_error", "line": error.lineno or 0})
        pattern = re.compile(r"^\s*(async\s+def|def|class)\s+([A-Za-z_]\w*)", re.MULTILINE)
        for match in pattern.finditer(text):
            line = text.count("\n", 0, match.start()) + 1; type_name = "class" if match.group(1) == "class" else "function"
            key = f"{relative}:{match.group(2)}"; node = _node(IR, namespace, type_name, key, match.group(2), f"{relative}:{line}", evidence_id, confidence="low", properties={"fallback": True})
            nodes[node.id] = node; edge_id = IR.stable_edge_id(namespace, "contains", file_node.id, node.id, key)
            edges[edge_id] = IR.Edge(id=edge_id, namespace=namespace, type="contains", source_id=file_node.id,
                target_id=node.id, label="contains", graph_kind="code", properties={"canonical_key": key, "fallback": True},
                verification_status="candidate", confidence="low", freshness="current", evidence_refs=(evidence_id,))
    graph = IR.GraphDocument(graph_id=graph_id, namespace=namespace, graph_kind="code", evidence=(evidence,), nodes=tuple(nodes.values()), edges=tuple(edges.values()))
    IR.validate_graph(graph)
    return {"graph": graph, "extraction_mode": extraction_mode, "diagnostics": diagnostics, "quality_metrics": IR.quality_metrics(graph)}


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract explicit Python files to Unified Graph IR v1")
    parser.add_argument("--project-root", required=True); parser.add_argument("--file", required=True)
    parser.add_argument("--no-touch-path", action="append", default=[]); parser.add_argument("--namespace", default="code-map")
    args = parser.parse_args(); result = extract_python_graph(args.project_root, args.file, namespace=args.namespace, no_touch_paths=args.no_touch_path)
    print(json.dumps({"graph": result["graph"].to_dict(), "extraction_mode": result["extraction_mode"], "diagnostics": result["diagnostics"], "quality_metrics": result["quality_metrics"]}, ensure_ascii=False, sort_keys=True)); return 0


if __name__ == "__main__": raise SystemExit(main())
