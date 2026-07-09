#!/usr/bin/env python3
"""Selftest for wuyong-codereview consuming wuyong-code-map context."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
HELPER = ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-codereview" / "scripts" / "code_map_review_context.py"
CODEX_REVIEW = ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-codereview" / "scripts" / "codex_review.py"
SYNTHETIC = ROOT / "wuyong-code-map" / "selftests" / "合成代码地图示例.json"


def run_cmd(args: list[str]) -> subprocess.CompletedProcess[bytes]:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return subprocess.run(
        args,
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def decode(data: bytes) -> str:
    return data.decode("utf-8", errors="replace")


def run_json(args: list[str]) -> dict[str, Any]:
    result = run_cmd(args)
    stdout = decode(result.stdout)
    stderr = decode(result.stderr)
    if result.returncode != 0:
        raise AssertionError(f"command failed ({result.returncode}): {' '.join(args)}\nstdout={stdout}\nstderr={stderr}")
    try:
        return json.loads(stdout)
    except json.JSONDecodeError as exc:
        raise AssertionError(f"invalid JSON: {' '.join(args)}\nstdout={stdout}") from exc


def serialized(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True)


def assert_contains(data: Any, needle: str, label: str) -> None:
    text = serialized(data)
    if needle not in text:
        raise AssertionError(f"{label} missing {needle}; got {text}")


def assert_no_blocking_conclusion(data: Any) -> None:
    text = serialized(data)
    forbidden = ["阻断级结论", "阻断级代码评审结论", "blocking finding", "BLOCKING"]
    for item in forbidden:
        if item in text:
            raise AssertionError(f"unexpected blocking conclusion marker: {item}")


def run_selftest() -> dict[str, Any]:
    problems: list[str] = []
    try:
        if not HELPER.is_file():
            raise AssertionError(f"missing helper: {HELPER}")
        if not CODEX_REVIEW.is_file():
            raise AssertionError(f"missing codex_review.py: {CODEX_REVIEW}")
        if not SYNTHETIC.is_file():
            raise AssertionError(f"missing synthetic map: {SYNTHETIC}")

        used = run_json(
            [
                sys.executable,
                str(HELPER),
                "--code-map-json",
                str(SYNTHETIC),
                "--changed-node",
                "服务方法:JobExecutionService.execute",
                "--behavior",
                "执行作业",
                "--format",
                "json",
            ]
        )
        if used.get("code_map_status") != "used":
            raise AssertionError(f"expected code_map_status=used, got {used.get('code_map_status')}")
        query_kinds = {query.get("kind") for query in used.get("queries", [])}
        for expected in ("query-node", "impact", "behavior"):
            if expected not in query_kinds:
                raise AssertionError(f"missing query kind: {expected}; got {query_kinds}")
        assert_contains(used.get("matched_nodes", []), "JobExecutionService.execute", "matched_nodes")
        assert_contains(used.get("impact_summary", {}).get("downstream", []), "数据表:job_run", "impact downstream")
        assert_contains(used.get("impact_summary", {}).get("downstream", []), "设备命令:START_JOB", "impact downstream")
        assert_contains(used.get("behavior_summary", []), "执行按钮", "behavior_summary")
        assert_contains(used.get("gaps", []), "未提供运行证据", "gaps")
        assert_no_blocking_conclusion(used)

        missing = run_json(
            [
                sys.executable,
                str(HELPER),
                "--changed-node",
                "服务方法:JobExecutionService.execute",
                "--format",
                "json",
            ]
        )
        if missing.get("code_map_status") != "not_provided":
            raise AssertionError(f"expected code_map_status=not_provided, got {missing.get('code_map_status')}")
        if not missing.get("review_downgrade_rules"):
            raise AssertionError("missing review downgrade rules for not_provided code map")
        assert_contains(missing.get("gaps", []), "未提供代码地图", "not_provided gaps")

        dry_run = run_json(
            [
                sys.executable,
                str(CODEX_REVIEW),
                "--mode",
                "local",
                "--dry-run",
                "--json",
                "--code-map-json",
                str(SYNTHETIC),
                "--changed-node",
                "服务方法:JobExecutionService.execute",
                "--behavior",
                "执行作业",
            ]
        )
        if dry_run.get("status") != "DRY_RUN":
            raise AssertionError(f"expected DRY_RUN, got {dry_run.get('status')}")
        if not dry_run.get("code_map_context_command"):
            raise AssertionError(f"dry-run missing code_map_context_command: {dry_run}")
        if dry_run.get("code_map_status") not in {"dry_run", "not_requested"}:
            raise AssertionError(f"unexpected dry-run code_map_status: {dry_run.get('code_map_status')}")
        assert_contains(dry_run, "code_map_review_context.py", "dry-run command")
    except AssertionError as exc:
        problems.append(str(exc))
    return {"status": "fail" if problems else "pass", "problems": problems}


def main() -> int:
    result = run_selftest()
    if result["status"] == "pass":
        print("PASS codereview code-map integration selftest")
        return 0
    print("FAIL codereview code-map integration selftest")
    for problem in result["problems"]:
        print(f"- {problem}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
