#!/usr/bin/env python3
"""Build deterministic Code Map input for the Verification Gate.

This helper consumes only an explicit wuyong-code-map JSON or SQLite artifact.
It does not scan source trees, call network tools, run Codex, or write project
.code-map directories.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any


def locate_skills_root() -> Path:
    current = Path(__file__).resolve()
    for parent in current.parents:
        if parent.name == "wuyong-task-wizard":
            return parent.parent
    return current.parents[2]


ROOT = locate_skills_root()
CODE_MAP = ROOT / "wuyong-code-map" / "scripts" / "code_map.py"
HIGH_RISK_TYPES = {"接口端点", "数据表", "数据列", "SQL 语句", "设备命令", "外部系统", "消息主题"}
TEST_TYPES = {"测试用例"}

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")


def dump_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True)


def default_context(status: str = "not_provided", kind: str = "none", path: str = "") -> dict[str, Any]:
    return {
        "code_map_status": status,
        "code_map_input": {"kind": kind, "path": path},
        "queries": [],
        "matched_nodes": [],
        "impact_summary": {
            "upstream": [],
            "downstream": [],
            "business_behaviors": [],
            "high_risk_objects": [],
            "tests": [],
            "confidence": {},
        },
        "behavior_summary": [],
        "evidence": [],
        "gaps": [],
        "review_downgrade_rules": [],
        "next_actions": [],
    }


def no_map_context() -> dict[str, Any]:
    context = default_context()
    context["gaps"].append("未提供代码地图，系统级业务风险不能直接 CONFIRMED。")
    context["review_downgrade_rules"].extend(
        [
            "没有 code-map 和源码链路证据时，系统级业务风险最高 LIKELY_RISK。",
            "下游路径不可见时，结论必须降级为 INCONCLUSIVE。",
        ]
    )
    context["next_actions"].append("如需系统影响面，请显式提供 code-map JSON 或 SQLite。")
    return context


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build Verification Gate Code Map Review Context")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--code-map-json", help="显式提供的代码地图 JSON")
    group.add_argument("--code-map-sqlite", help="显式提供的代码地图 SQLite")
    parser.add_argument("--changed-node", action="append", default=[], help="变更节点编号，可重复")
    parser.add_argument("--behavior", action="append", default=[], help="业务行为名称，可重复")
    parser.add_argument("--depth", type=int, default=2, help="impact 查询深度")
    parser.add_argument("--format", choices=("json", "markdown"), default="json")
    return parser.parse_args(argv)


def run_code_map(command: list[str]) -> tuple[bool, dict[str, Any], list[str]]:
    full_command = [sys.executable, str(CODE_MAP), *command, "--format", "json"]
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    try:
        completed = subprocess.run(
            full_command,
            cwd=str(ROOT),
            env=env,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            check=False,
        )
    except OSError as exc:
        return False, {}, [f"{type(exc).__name__}: {exc}"]
    output = (completed.stdout or "").strip()
    problems: list[str] = []
    if completed.returncode != 0:
        problems.append(f"code_map.py exited {completed.returncode}")
    if completed.stderr:
        problems.append(completed.stderr.strip())
    try:
        data = json.loads(output) if output else {}
    except json.JSONDecodeError as exc:
        data = {}
        problems.append(f"invalid JSON from code_map.py: {exc}")
    if isinstance(data, dict) and data.get("status") == "fail":
        problems.extend(str(item) for item in data.get("problems", []))
    if isinstance(data, dict):
        data = sanitize_review_context(data)
    return completed.returncode == 0 and not problems, data if isinstance(data, dict) else {}, problems


def sanitize_review_context(value: Any) -> Any:
    if isinstance(value, str):
        return (
            value.replace("阻断级代码评审结论", "发布拦截结论")
            .replace("阻断级结论", "发布拦截结论")
            .replace("阻断", "发布拦截")
        )
    if isinstance(value, list):
        return [sanitize_review_context(item) for item in value]
    if isinstance(value, dict):
        return {key: sanitize_review_context(item) for key, item in value.items()}
    return value


def map_input_args(args: argparse.Namespace) -> tuple[str, str, list[str]]:
    if args.code_map_json:
        path = str(Path(args.code_map_json).expanduser().resolve())
        return "json", path, ["--input", path]
    if args.code_map_sqlite:
        path = str(Path(args.code_map_sqlite).expanduser().resolve())
        return "sqlite", path, ["--sqlite", path]
    return "none", "", []


def append_query(context: dict[str, Any], kind: str, input_payload: dict[str, Any], ok: bool, result: dict[str, Any], problems: list[str]) -> None:
    context["queries"].append(
        {
            "kind": kind,
            "input": input_payload,
            "status": "pass" if ok else "fail",
            "result": result,
            "problems": problems,
        }
    )


def node_id(item: dict[str, Any]) -> str:
    return str(item.get("编号", ""))


def dedupe_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    result: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        key = node_id(item) or dump_json(item)
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result


def extend_unique(context: dict[str, Any], key: str, items: list[dict[str, Any]]) -> None:
    context[key] = dedupe_items([*context.get(key, []), *items])


def extend_impact(context: dict[str, Any], impact: dict[str, Any]) -> None:
    summary = context["impact_summary"]
    summary["upstream"] = dedupe_items([*summary["upstream"], *nodes_from_impact_entries(impact.get("上游影响", []))])
    summary["downstream"] = dedupe_items([*summary["downstream"], *nodes_from_impact_entries(impact.get("下游影响", []))])
    summary["business_behaviors"] = dedupe_items([*summary["business_behaviors"], *impact.get("业务行为影响", [])])
    summary["high_risk_objects"] = dedupe_items([*summary["high_risk_objects"], *impact.get("接口数据库设备外部系统影响", [])])
    summary["tests"] = dedupe_items([*summary["tests"], *impact.get("测试覆盖", [])])
    summary["confidence"] = merge_confidence(summary.get("confidence", {}), impact.get("置信度", {}))
    extend_unique(context, "evidence", impact.get("证据", []))
    for step in impact.get("下一步", []):
        if step not in context["next_actions"]:
            context["next_actions"].append(step)


def nodes_from_impact_entries(entries: list[Any]) -> list[dict[str, Any]]:
    nodes: list[dict[str, Any]] = []
    for entry in entries:
        if isinstance(entry, dict) and isinstance(entry.get("节点"), dict):
            nodes.append(entry["节点"])
    return nodes


def merge_confidence(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    if not left:
        return right if isinstance(right, dict) else {}
    if not isinstance(right, dict):
        return left
    merged = dict(left)
    for section in ("raw", "effective"):
        merged.setdefault(section, {})
        for key, value in right.get(section, {}).items():
            merged[section][key] = int(merged[section].get(key, 0)) + int(value or 0)
    merged["missing_evidence_id"] = int(merged.get("missing_evidence_id", 0)) + int(right.get("missing_evidence_id", 0) or 0)
    return merged


def extend_behavior(context: dict[str, Any], behavior: dict[str, Any]) -> None:
    context["behavior_summary"].append(
        {
            "行为": behavior.get("行为", []),
            "用户目标": behavior.get("用户目标", ""),
            "入口": behavior.get("入口", []),
            "界面控件": behavior.get("界面控件", []),
            "前端流程": behavior.get("前端流程", []),
            "接口流程": behavior.get("接口流程", []),
            "后端流程": behavior.get("后端流程", []),
            "数据库影响": behavior.get("数据库影响", []),
            "设备 / 外部系统影响": behavior.get("设备 / 外部系统影响", []),
            "权限 / 配置": behavior.get("权限 / 配置", []),
            "测试": behavior.get("测试", []),
            "运行证据": behavior.get("运行证据", ""),
            "缺口": behavior.get("缺口", []),
            "置信度": behavior.get("置信度", {}),
        }
    )
    extend_unique(context, "evidence", behavior.get("证据", []))
    for gap in behavior.get("缺口", []):
        if gap not in context["gaps"]:
            context["gaps"].append(gap)
    if behavior.get("运行证据") == "未提供运行证据" and "未提供运行证据。" not in context["gaps"]:
        context["gaps"].append("未提供运行证据。")


def add_default_downgrades(context: dict[str, Any]) -> None:
    rules = [
        "code-map 查询结果是事实源和影响面输入，不能单独产生 CONFIRMED 或发布拦截结论。",
        "使用 code-map 命中项时，仍需当前源码、调用链、状态链、数据链、保护机制或测试证据。",
        "synthetic code-map 只能用于 selftest，不能作为真实项目事实。",
    ]
    for rule in rules:
        if rule not in context["review_downgrade_rules"]:
            context["review_downgrade_rules"].append(rule)


def build_context(args: argparse.Namespace) -> dict[str, Any]:
    kind, path, input_args = map_input_args(args)
    if kind == "none":
        return no_map_context()
    context = default_context("used", kind, path)
    add_default_downgrades(context)
    input_path = Path(path)
    if not input_path.is_file():
        context["code_map_status"] = "unavailable"
        context["gaps"].append(f"代码地图文件不存在: {path}")
        context["queries"].append({"kind": "input", "input": {"path": path}, "status": "fail", "result": {}, "problems": ["file not found"]})
        return context
    if not CODE_MAP.is_file():
        context["code_map_status"] = "unavailable"
        context["gaps"].append(f"代码地图查询内核不存在: {CODE_MAP}")
        context["queries"].append({"kind": "input", "input": {"path": str(CODE_MAP)}, "status": "fail", "result": {}, "problems": ["code_map.py not found"]})
        return context

    any_failed = False
    for changed_node in args.changed_node:
        ok, query_result, problems = run_code_map(["query-node", *input_args, "--id", changed_node])
        append_query(context, "query-node", {"id": changed_node}, ok, query_result, problems)
        if ok:
            extend_unique(context, "matched_nodes", query_result.get("matched_nodes", []))
            extend_unique(context, "evidence", query_result.get("evidence", []))
        else:
            any_failed = True

        ok, impact_result, problems = run_code_map(["impact", *input_args, "--node-id", changed_node, "--direction", "both", "--depth", str(args.depth)])
        append_query(context, "impact", {"node_id": changed_node, "direction": "both", "depth": args.depth}, ok, impact_result, problems)
        if ok:
            extend_impact(context, impact_result)
        else:
            any_failed = True

    for behavior in args.behavior:
        ok, behavior_result, problems = run_code_map(["behavior", *input_args, "--name", behavior])
        append_query(context, "behavior", {"name": behavior}, ok, behavior_result, problems)
        if ok:
            extend_behavior(context, behavior_result)
        else:
            any_failed = True

    if any_failed:
        context["code_map_status"] = "failed"
        context["gaps"].append("部分 code-map 查询失败，不能将缺失链路视为无风险。")
    if not context["queries"]:
        context["gaps"].append("已提供代码地图，但未提供 changed-node 或 behavior 查询条件。")
        context["next_actions"].append("请提供 --changed-node 或 --behavior 以生成审查上下文。")
    if not context["gaps"]:
        context["gaps"].append("未提供运行证据。")
    return context


def print_markdown(context: dict[str, Any]) -> None:
    print("# Code Map Review Context\n")
    sections = [
        ("Code Map Status", {"status": context["code_map_status"], "input": context["code_map_input"]}),
        ("Changed Node Queries", context["queries"]),
        ("Impact Summary", context["impact_summary"]),
        ("Behavior Summary", context["behavior_summary"]),
        ("Evidence", context["evidence"]),
        ("Gaps", context["gaps"]),
        ("Review Downgrade Rules", context["review_downgrade_rules"]),
        ("Next Actions", context["next_actions"]),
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


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        context = build_context(args)
    except Exception as exc:  # defensive boundary for verification helper callers
        context = default_context("failed")
        context["gaps"].append("生成 Code Map Review Context 失败。")
        context["queries"].append(
            {
                "kind": "context",
                "input": {},
                "status": "fail",
                "result": {},
                "problems": [f"{type(exc).__name__}: {exc}"],
            }
        )
    if args.format == "json":
        print(dump_json(context))
    else:
        print_markdown(context)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
