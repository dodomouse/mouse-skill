#!/usr/bin/env python3
"""Selftest for wuyong-code-map V0.4 project scan plan protocol."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
PROJECT_SCAN_PLAN = ROOT / "wuyong-code-map" / "scripts" / "project_scan_plan.py"
DIFF_NODE_CANDIDATES = ROOT / "wuyong-code-map" / "scripts" / "diff_node_candidates.py"
SYNTHETIC_PROJECT = ROOT / "wuyong-code-map" / "selftests" / "fixtures" / "synthetic-project"
SYNTHETIC_CODE_MAP = ROOT / "wuyong-code-map" / "selftests" / "合成代码地图示例.json"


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
        return json.loads(stdout)
    except json.JSONDecodeError as exc:
        raise AssertionError(f"invalid JSON output: {' '.join(args)}\nstdout={stdout}") from exc


def assert_contains(data: Any, needle: str, label: str) -> None:
    text = json.dumps(data, ensure_ascii=False, sort_keys=True)
    if needle not in text:
        raise AssertionError(f"{label} missing {needle}; got {text}")


def candidate_groups(plan: dict[str, Any]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for items in plan.get("candidates", {}).values():
        if isinstance(items, list):
            result.extend(item for item in items if isinstance(item, dict))
    return result


def assert_all_candidates_unverified(plan: dict[str, Any]) -> None:
    for item in candidate_groups(plan):
        if item.get("置信度") != "未验证":
            raise AssertionError(f"candidate confidence must be 未验证: {item}")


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


def run_selftest() -> dict[str, Any]:
    problems: list[str] = []
    try:
        for path in (PROJECT_SCAN_PLAN, DIFF_NODE_CANDIDATES, SYNTHETIC_PROJECT, SYNTHETIC_CODE_MAP):
            if not path.exists():
                raise AssertionError(f"missing required path: {path}")

        with tempfile.TemporaryDirectory(prefix="wuyong-code-map-v04-") as tmp:
            tmp_path = Path(tmp)
            auth_path = tmp_path / "授权.yaml"
            scan_plan_path = tmp_path / "scan-plan.json"
            write_auth(auth_path)

            plan = run_json(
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
            if plan.get("status") not in {"read_only_ready", "planned"}:
                raise AssertionError(f"unexpected scan plan status: {plan.get('status')}")
            inventory = plan.get("inventory", {})
            if not inventory.get("files"):
                raise AssertionError("inventory.files must be non-empty")
            assert_contains(inventory.get("governance_files", []), "README.md", "governance files")
            assert_contains(inventory.get("governance_files", []), "AGENTS.md", "governance files")
            assert_contains(plan.get("candidates", {}).get("api_endpoints", []), "/api/jobs", "api endpoint candidates")
            assert_contains(plan.get("candidates", {}).get("service_methods", []), "JobExecutionService", "service method candidates")
            assert_contains(plan.get("candidates", {}).get("db_tables", []), "job_run", "db table candidates")
            assert_contains(plan.get("candidates", {}).get("device_commands", []), "START_JOB", "device command candidates")
            assert_contains(plan.get("candidates", {}).get("tests", []), "job-execute.e2e", "test candidates")
            assert_contains(plan.get("candidates", {}).get("test_coverage", []), "JobExecutionService.ts -> tests/job-execute.e2e.ts", "test coverage candidates")
            assert_all_candidates_unverified(plan)
            scan_plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")

            mapped = run_json(
                [
                    sys.executable,
                    str(DIFF_NODE_CANDIDATES),
                    "--code-map-json",
                    str(SYNTHETIC_CODE_MAP),
                    "--changed-file",
                    "src/services/JobExecutionService.ts",
                    "--changed-symbol",
                    "JobExecutionService.execute",
                    "--format",
                    "json",
                ]
            )
            if mapped.get("status") not in {"pass", "partial"}:
                raise AssertionError(f"unexpected diff candidate status: {mapped.get('status')}")
            assert_contains(mapped.get("matched_nodes", []) + mapped.get("candidate_nodes", []), "JobExecutionService.execute", "diff candidate mapping")
            if mapped.get("confidence", {}).get("unverified", 0) <= 0:
                raise AssertionError(f"diff candidate mapping must remain unverified: {mapped.get('confidence')}")

            scan_mapped = run_json(
                [
                    sys.executable,
                    str(DIFF_NODE_CANDIDATES),
                    "--scan-plan-json",
                    str(scan_plan_path),
                    "--changed-symbol",
                    "JobExecutionService.execute",
                    "--format",
                    "json",
                ]
            )
            assert_contains(scan_mapped.get("matched_nodes", []) + scan_mapped.get("candidate_nodes", []), "JobExecutionService", "scan plan diff candidate mapping")

            missing = run_json(
                [
                    sys.executable,
                    str(DIFF_NODE_CANDIDATES),
                    "--scan-plan-json",
                    str(scan_plan_path),
                    "--changed-symbol",
                    "Missing.run",
                    "--format",
                    "json",
                ]
            )
            if missing.get("status") != "partial" or not missing.get("unmatched"):
                raise AssertionError(f"unmatched diff input should be partial with unmatched items: {missing}")
            assert_contains(missing.get("gaps", []), "不能将未命中解释为无风险", "unmatched gap")

            if (SYNTHETIC_PROJECT / ".code-map").exists():
                raise AssertionError("selftest must not write synthetic-project/.code-map")
    except AssertionError as exc:
        problems.append(str(exc))
    return {"status": "fail" if problems else "pass", "problems": problems}


def main() -> int:
    result = run_selftest()
    if result["status"] == "pass":
        print("PASS code-map project scan plan selftest")
        return 0
    print("FAIL code-map project scan plan selftest")
    for problem in result["problems"]:
        print(f"- {problem}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
