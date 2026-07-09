#!/usr/bin/env python3
"""Map changed diff hints to code-map or scan-plan node candidates."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def dump_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True)


def load_json(path: str) -> dict[str, Any]:
    return json.loads(read_text_with_tracked_fallback(Path(path)))


def read_text_with_tracked_fallback(source: Path) -> str:
    try:
        return source.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        fallback = read_tracked_text(source)
        if fallback is not None:
            return fallback
        raise


def read_tracked_text(source: Path) -> str | None:
    git = shutil.which("git")
    if git is None:
        return None
    try:
        rel_path = source.resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return None
    for spec in (f":{rel_path}", f"HEAD:{rel_path}"):
        try:
            completed = subprocess.run(
                [git, "cat-file", "-p", spec],
                cwd=REPO_ROOT,
                text=True,
                encoding="utf-8-sig",
                errors="strict",
                capture_output=True,
                check=False,
            )
        except UnicodeDecodeError:
            continue
        if completed.returncode == 0:
            return completed.stdout
    return None


def node_id(node: dict[str, Any]) -> str:
    return str(node.get("编号") or node.get("id") or "")


def node_name(node: dict[str, Any]) -> str:
    return str(node.get("名称") or node.get("name") or "")


def node_path(node: dict[str, Any]) -> str:
    return str(node.get("路径或定位符") or node.get("文件") or node.get("path") or "")


def normalize_path(value: str) -> str:
    return value.replace("\\", "/").strip()


def load_nodes(args: argparse.Namespace) -> list[dict[str, Any]]:
    nodes: list[dict[str, Any]] = []
    if args.code_map_json:
        data = load_json(args.code_map_json)
        for node in data.get("节点", []):
            if isinstance(node, dict):
                copied = dict(node)
                copied["候选来源"] = "code-map-json"
                nodes.append(copied)
    if args.scan_plan_json:
        data = load_json(args.scan_plan_json)
        for group, items in data.get("candidates", {}).items():
            for item in items if isinstance(items, list) else []:
                if not isinstance(item, dict):
                    continue
                copied = {
                    "编号": f"候选:{item.get('类型', group)}:{item.get('名称', '')}:{item.get('文件', '')}:{item.get('行号', '')}",
                    "类型": item.get("类型", group),
                    "名称": item.get("名称", ""),
                    "路径或定位符": item.get("文件", ""),
                    "行号": item.get("行号", ""),
                    "片段": item.get("片段", ""),
                    "置信度": "未验证",
                    "候选来源": "scan-plan-json",
                }
                nodes.append(copied)
    return nodes


def all_inputs(args: argparse.Namespace) -> list[tuple[str, str]]:
    result: list[tuple[str, str]] = []
    result.extend(("changed_file", item) for item in args.changed_file)
    result.extend(("changed_symbol", item) for item in args.changed_symbol)
    result.extend(("changed_endpoint", item) for item in args.changed_endpoint)
    return result


def decorate(node: dict[str, Any], kind: str, value: str, match_type: str) -> dict[str, Any]:
    copied = dict(node)
    copied["匹配输入"] = {"类型": kind, "值": value}
    copied["匹配方式"] = match_type
    copied["映射置信度"] = "未验证"
    return copied


def exact_match(kind: str, value: str, node: dict[str, Any]) -> bool:
    value_norm = normalize_path(value)
    candidates = {node_id(node), node_name(node), normalize_path(node_path(node))}
    if kind == "changed_file":
        return value_norm in candidates or bool(node_path(node) and value_norm.endswith(normalize_path(node_path(node))))
    return value in candidates


def candidate_match(kind: str, value: str, node: dict[str, Any]) -> bool:
    value_norm = normalize_path(value).lower()
    name_norm = node_name(node).lower()
    path_norm = normalize_path(node_path(node)).lower()
    id_norm = node_id(node).lower()
    if not value_norm:
        return False
    if value_norm in name_norm or (name_norm and name_norm in value_norm):
        return True
    if value_norm in id_norm:
        return True
    if kind == "changed_file" and path_norm:
        return Path(value_norm).name == Path(path_norm).name or value_norm.endswith(path_norm)
    if kind == "changed_endpoint" and value_norm in name_norm:
        return True
    return False


def dedupe(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str, str]] = set()
    result: list[dict[str, Any]] = []
    for item in items:
        key = (node_id(item), str(item.get("匹配输入", {}).get("类型", "")), str(item.get("匹配输入", {}).get("值", "")))
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result


def build_candidates(args: argparse.Namespace) -> dict[str, Any]:
    if not args.code_map_json and not args.scan_plan_json:
        return {
            "status": "failed",
            "changed_files": args.changed_file,
            "changed_symbols": args.changed_symbol,
            "matched_nodes": [],
            "candidate_nodes": [],
            "unmatched": [],
            "confidence": {"verified": 0, "likely": 0, "unverified": 0},
            "gaps": ["必须提供 --code-map-json 或 --scan-plan-json。"],
            "next_actions": ["提供显式代码地图或只读扫描计划后重试。"],
        }
    nodes = load_nodes(args)
    matched: list[dict[str, Any]] = []
    candidates: list[dict[str, Any]] = []
    unmatched: list[dict[str, Any]] = []
    for kind, value in all_inputs(args):
        exact = [decorate(node, kind, value, "exact") for node in nodes if exact_match(kind, value, node)]
        fuzzy = [decorate(node, kind, value, "candidate") for node in nodes if not exact_match(kind, value, node) and candidate_match(kind, value, node)]
        if exact:
            matched.extend(exact)
        if fuzzy:
            candidates.extend(fuzzy)
        if not exact and not fuzzy:
            unmatched.append({"类型": kind, "值": value, "原因": "未匹配 code-map 节点或 scan-plan 候选；不能据此判断无风险。"})
    matched = dedupe(matched)
    candidates = dedupe(candidates)
    confidence_count = len(matched) + len(candidates)
    gaps = []
    if unmatched:
        gaps.append("存在未匹配 diff 输入，不能将未命中解释为无风险。")
    if matched or candidates:
        gaps.append("V0.4 仅输出候选映射，候选不能替代人工确认或当前源码证据。")
    return {
        "status": "partial" if unmatched else "pass",
        "changed_files": args.changed_file,
        "changed_symbols": args.changed_symbol,
        "matched_nodes": matched,
        "candidate_nodes": candidates,
        "unmatched": unmatched,
        "confidence": {"verified": 0, "likely": 0, "unverified": confidence_count},
        "gaps": gaps,
        "next_actions": ["把候选作为 wuyong-codereview changed-node 建议前，先人工确认节点和当前源码证据。"],
    }


def print_markdown(result: dict[str, Any]) -> None:
    print("# Diff 节点候选映射\n")
    sections = [
        ("Diff 输入", {"changed_files": result["changed_files"], "changed_symbols": result["changed_symbols"]}),
        ("变更文件", result["changed_files"]),
        ("变更符号候选", result["changed_symbols"]),
        ("匹配 code-map 节点", result["matched_nodes"]),
        ("未匹配项", result["unmatched"]),
        ("候选业务行为", []),
        ("候选高风险对象", result["candidate_nodes"]),
        ("证据", []),
        ("置信度", result["confidence"]),
        ("降级规则", result["gaps"]),
    ]
    for title, value in sections:
        print(f"## {title}")
        if isinstance(value, list):
            if not value:
                print("无")
            elif all(isinstance(item, str) for item in value):
                for item in value:
                    print(f"- {item}")
            else:
                print(f"```json\n{dump_json(value)}\n```")
        else:
            print(f"```json\n{dump_json(value)}\n```")
        print()


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Map diff hints to code-map node candidates")
    parser.add_argument("--code-map-json")
    parser.add_argument("--scan-plan-json")
    parser.add_argument("--changed-file", action="append", default=[])
    parser.add_argument("--changed-symbol", action="append", default=[])
    parser.add_argument("--changed-endpoint", action="append", default=[])
    parser.add_argument("--format", choices=["json", "markdown"], default="json")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        result = build_candidates(args)
    except Exception as exc:
        result = {
            "status": "failed",
            "changed_files": args.changed_file,
            "changed_symbols": args.changed_symbol,
            "matched_nodes": [],
            "candidate_nodes": [],
            "unmatched": [],
            "confidence": {"verified": 0, "likely": 0, "unverified": 0},
            "gaps": [f"{type(exc).__name__}: {exc}"],
            "next_actions": ["修正输入后重新生成候选映射。"],
        }
    if args.format == "json":
        print(dump_json(result))
    else:
        print_markdown(result)
    return 0 if result["status"] in {"pass", "partial"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
