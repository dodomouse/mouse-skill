#!/usr/bin/env python3
"""Selftest for wuyong-code-map V0.5 minimal static graph builder."""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
PROJECT_SCAN_PLAN = ROOT / "wuyong-code-map" / "scripts" / "project_scan_plan.py"
STATIC_GRAPH_BUILDER = ROOT / "wuyong-code-map" / "scripts" / "static_graph_builder.py"
CODE_MAP = ROOT / "wuyong-code-map" / "scripts" / "code_map.py"
CODE_MAP_REVIEW_CONTEXT = ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-verification-gate" / "scripts" / "code_map_review_context.py"
SYNTHETIC_PROJECT = ROOT / "wuyong-code-map" / "selftests" / "fixtures" / "synthetic-project"


def run_cmd(args: list[str]) -> subprocess.CompletedProcess[bytes]:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return subprocess.run(args, cwd=str(ROOT), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)


def decode(data: bytes) -> str:
    return data.decode("utf-8", errors="replace")


def run_json(args: list[str]) -> dict[str, Any]:
    completed = run_cmd(args)
    stdout = decode(completed.stdout)
    stderr = decode(completed.stderr)
    if completed.returncode != 0:
        raise AssertionError(f"command failed ({completed.returncode}): {' '.join(args)}\nstdout={stdout}\nstderr={stderr}")
    try:
        data = json.loads(stdout)
    except json.JSONDecodeError as exc:
        raise AssertionError(f"invalid JSON output: {' '.join(args)}\nstdout={stdout}") from exc
    if not isinstance(data, dict):
        raise AssertionError(f"JSON output must be object: {' '.join(args)}")
    return data


def write_auth(path: Path) -> None:
    path.write_text(
        "\n".join(
            [
                '项目: "synthetic-project"',
                f'项目根目录: "{SYNTHETIC_PROJECT.as_posix()}"',
                '授权级别: "read_only_authorized"',
                "允许读取路径:",
                f"  - {SYNTHETIC_PROJECT.as_posix()}",
                "禁止触碰路径: []",
                "排除路径:",
                "  - node_modules",
                "  - dist",
                "  - build",
                "  - target",
                "  - .git",
                "  - .venv",
                "  - __pycache__",
                "允许写入代码地图: false",
                '代码地图输出目录: ".code-map"',
                '证据输出目录: ""',
            ]
        )
        + "\n",
        encoding="utf-8",
    )


def assert_contains(data: Any, needle: str, label: str) -> None:
    text = json.dumps(data, ensure_ascii=False, sort_keys=True)
    if needle not in text:
        raise AssertionError(f"{label} missing {needle}; got {text}")


def assert_top_level(graph: dict[str, Any]) -> None:
    for key in ("说明", "证据", "节点", "边"):
        if key not in graph:
            raise AssertionError(f"code-map JSON missing top-level key: {key}")
        if key != "说明" and not isinstance(graph[key], list):
            raise AssertionError(f"code-map JSON key must be list: {key}")


def assert_all_unverified(graph: dict[str, Any]) -> None:
    for section in ("节点", "边"):
        for item in graph.get(section, []):
            if item.get("置信度") != "未验证":
                raise AssertionError(f"{section} item must remain 未验证: {item}")


def assert_edge(graph: dict[str, Any], from_id: str, to_id: str, edge_type: str) -> None:
    for edge in graph.get("边", []):
        if edge.get("起点节点") == from_id and edge.get("终点节点") == to_id and edge.get("类型") == edge_type:
            return
    raise AssertionError(f"missing edge {from_id} -> {to_id} ({edge_type})")


def assert_sqlite_tables(sqlite_path: Path) -> None:
    if not sqlite_path.is_file():
        raise AssertionError(f"SQLite file missing: {sqlite_path}")
    conn = sqlite3.connect(str(sqlite_path))
    try:
        tables = {row[0] for row in conn.execute("select name from sqlite_master where type='table'")}
    finally:
        conn.close()
    for table in ("evidence", "nodes", "edges"):
        if table not in tables:
            raise AssertionError(f"SQLite table missing: {table}")


def assert_jsonl_outputs(out_dir: Path) -> None:
    for relative in ("evidence.jsonl", "nodes.jsonl", "edges.jsonl"):
        path = out_dir / relative
        if not path.is_file():
            raise AssertionError(f"JSONL output missing: {path}")
        if not path.read_text(encoding="utf-8").strip():
            raise AssertionError(f"JSONL output empty: {path}")


def run_selftest() -> dict[str, Any]:
    problems: list[str] = []
    try:
        for path in (PROJECT_SCAN_PLAN, STATIC_GRAPH_BUILDER, CODE_MAP, CODE_MAP_REVIEW_CONTEXT, SYNTHETIC_PROJECT):
            if not path.exists():
                raise AssertionError(f"missing required path: {path}")

        with tempfile.TemporaryDirectory(prefix="wuyong-code-map-v05-") as tmp:
            tmp_path = Path(tmp)
            auth_path = tmp_path / "授权.yaml"
            scan_plan_path = tmp_path / "scan-plan.json"
            code_map_json = tmp_path / "code-map.json"
            builder_out_dir = tmp_path / "builder-output"
            code_map_jsonl_dir = tmp_path / "code-map-jsonl"
            code_map_sqlite = tmp_path / "code-map.sqlite"
            write_auth(auth_path)

            scan_plan = run_json(
                [
                    sys.executable,
                    str(PROJECT_SCAN_PLAN),
                    "--project-root",
                    str(SYNTHETIC_PROJECT),
                    "--authorization",
                    str(auth_path),
                    "--format",
                    "json",
                ]
            )
            assert_contains(scan_plan.get("candidates", {}).get("test_coverage", []), "JobExecutionService.ts -> tests/job-execute.e2e.ts", "scan-plan test coverage candidates")
            scan_plan_path.write_text(json.dumps(scan_plan, ensure_ascii=False, indent=2), encoding="utf-8")

            graph = run_json(
                [
                    sys.executable,
                    str(STATIC_GRAPH_BUILDER),
                    "--scan-plan-json",
                    str(scan_plan_path),
                    "--out-json",
                    str(code_map_json),
                    "--out-dir",
                    str(builder_out_dir),
                    "--format",
                    "json",
                ]
            )
            assert_top_level(graph)
            assert_contains(graph.get("节点", []), "仓库", "nodes")
            assert_contains(graph.get("节点", []), "文件", "nodes")
            assert_contains(graph.get("节点", []), "接口端点", "nodes")
            assert_contains(graph.get("节点", []), "服务方法:JobExecutionService.execute", "nodes")
            assert_contains(graph.get("节点", []), "数据表:job_run", "nodes")
            assert_contains(graph.get("节点", []), "设备命令:START_JOB", "nodes")
            assert_contains(graph.get("节点", []), "测试用例:job-execute.e2e", "nodes")
            assert_contains(graph.get("节点", []), "业务行为:执行作业", "nodes")
            assert_contains(graph.get("边", []), "调用接口", "edges")
            assert_contains(graph.get("边", []), "调用服务", "edges")
            assert_contains(graph.get("边", []), "写入数据表", "edges")
            assert_contains(graph.get("边", []), "发送设备命令", "edges")
            assert_contains(graph.get("边", []), "被测试覆盖", "edges")
            assert_edge(graph, "服务方法:JobExecutionService.execute", "测试用例:job-execute.e2e", "被测试覆盖")
            assert_all_unverified(graph)

            for relative in (
                "code-map.json",
                "index/files.jsonl",
                "index/api_endpoints.jsonl",
                "index/db_schema.jsonl",
                "index/tests.jsonl",
                "index/test_coverage.jsonl",
                "graph/nodes.jsonl",
                "graph/edges.jsonl",
                "graph/evidence.jsonl",
                "graph/code-map.sqlite",
                "reports/最小静态扫描报告.md",
            ):
                if not (builder_out_dir / relative).exists():
                    raise AssertionError(f"builder out-dir missing: {relative}")

            validate = run_json([sys.executable, str(CODE_MAP), "validate", "--input", str(code_map_json), "--format", "json"])
            if validate.get("status") != "pass":
                raise AssertionError(f"code_map.py validate failed: {validate}")

            export_result = run_json(
                [
                    sys.executable,
                    str(CODE_MAP),
                    "export-jsonl",
                    "--input",
                    str(code_map_json),
                    "--out-dir",
                    str(code_map_jsonl_dir),
                ]
            )
            if export_result.get("status") != "pass":
                raise AssertionError(f"code_map.py export-jsonl failed: {export_result}")
            assert_jsonl_outputs(code_map_jsonl_dir)

            sqlite_result = run_json(
                [
                    sys.executable,
                    str(CODE_MAP),
                    "build-sqlite",
                    "--input",
                    str(code_map_json),
                    "--sqlite",
                    str(code_map_sqlite),
                ]
            )
            if sqlite_result.get("status") != "pass":
                raise AssertionError(f"code_map.py build-sqlite failed: {sqlite_result}")
            assert_sqlite_tables(code_map_sqlite)

            impact = run_json(
                [
                    sys.executable,
                    str(CODE_MAP),
                    "impact",
                    "--input",
                    str(code_map_json),
                    "--node-id",
                    "服务方法:JobExecutionService.execute",
                    "--direction",
                    "both",
                    "--depth",
                    "3",
                    "--format",
                    "json",
                ]
            )
            assert_contains(impact.get("下游影响", []), "job_run", "impact downstream")
            assert_contains(impact.get("下游影响", []), "START_JOB", "impact downstream")
            assert_contains(impact.get("测试覆盖", []), "tests/job-execute.e2e.ts", "impact test coverage")

            behavior = run_json(
                [
                    sys.executable,
                    str(CODE_MAP),
                    "behavior",
                    "--input",
                    str(code_map_json),
                    "--name",
                    "执行作业",
                    "--format",
                    "json",
                ]
            )
            assert_contains(behavior, "执行作业", "behavior")
            assert_contains(behavior, "JobExecutionService.execute", "behavior")
            assert_contains(behavior, "job_run", "behavior")
            assert_contains(behavior, "START_JOB", "behavior")

            review_context = run_json(
                [
                    sys.executable,
                    str(CODE_MAP_REVIEW_CONTEXT),
                    "--code-map-json",
                    str(code_map_json),
                    "--changed-node",
                    "服务方法:JobExecutionService.execute",
                    "--behavior",
                    "执行作业",
                    "--format",
                    "json",
                ]
            )
            if review_context.get("code_map_status") != "used":
                raise AssertionError(f"codereview context did not use generated code-map: {review_context}")

            if (SYNTHETIC_PROJECT / ".code-map").exists():
                raise AssertionError("selftest must not write synthetic-project/.code-map")
    except AssertionError as exc:
        problems.append(str(exc))
    return {"status": "fail" if problems else "pass", "problems": problems}


def main() -> int:
    result = run_selftest()
    if result["status"] == "pass":
        print("PASS code-map static graph builder selftest")
        return 0
    print("FAIL code-map static graph builder selftest")
    for problem in result["problems"]:
        print(f"- {problem}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
