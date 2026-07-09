#!/usr/bin/env python3
"""Selftest for wuyong-code-map V0.2 synthetic query core."""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


def repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def synthetic_json_path(root: Path) -> Path:
    filename = "\u5408\u6210\u4ee3\u7801\u5730\u56fe\u793a\u4f8b.json"
    return root / "wuyong-code-map" / "selftests" / filename


def run_cmd(args: list[str], cwd: Path) -> subprocess.CompletedProcess[bytes]:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return subprocess.run(args, cwd=str(cwd), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)


def decode_output(data: bytes) -> str:
    return data.decode("utf-8", errors="replace")


def run_json(args: list[str], cwd: Path) -> dict[str, Any]:
    result = run_cmd(args, cwd)
    stdout = decode_output(result.stdout)
    stderr = decode_output(result.stderr)
    if result.returncode != 0:
        raise AssertionError(f"command failed ({result.returncode}): {' '.join(args)}\nstdout={stdout}\nstderr={stderr}")
    try:
        return json.loads(stdout)
    except json.JSONDecodeError as exc:
        raise AssertionError(f"invalid JSON output: {' '.join(args)}\nstdout={stdout}") from exc


def assert_contains(items: list[Any], needle: str, label: str) -> None:
    haystack = json.dumps(items, ensure_ascii=False)
    if needle not in haystack:
        raise AssertionError(f"{label} missing {needle}; got {haystack}")


def run_selftest() -> dict[str, Any]:
    root = repo_root()
    code_map = root / "wuyong-code-map" / "scripts" / "code_map.py"
    synthetic = synthetic_json_path(root)
    problems: list[str] = []

    try:
        if not code_map.is_file():
            raise AssertionError(f"missing {code_map}")
        if not synthetic.is_file():
            raise AssertionError(f"missing {synthetic}")

        validate = run_json(
            [
                sys.executable,
                str(code_map),
                "validate",
                "--input",
                str(synthetic),
                "--format",
                "json",
            ],
            root,
        )
        if validate.get("status") != "pass":
            raise AssertionError(f"validate did not pass: {validate}")

        with tempfile.TemporaryDirectory(prefix="wuyong-code-map-") as tmp:
            tmp_path = Path(tmp)
            jsonl_dir = tmp_path / "jsonl"
            sqlite_path = tmp_path / "code-map.sqlite"

            export_result = run_json(
                [
                    sys.executable,
                    str(code_map),
                    "export-jsonl",
                    "--input",
                    str(synthetic),
                    "--out-dir",
                    str(jsonl_dir),
                ],
                root,
            )
            if export_result.get("status") != "pass":
                raise AssertionError(f"export-jsonl did not pass: {export_result}")
            for name in ("evidence.jsonl", "nodes.jsonl", "edges.jsonl"):
                if not (jsonl_dir / name).is_file():
                    raise AssertionError(f"missing JSONL output: {name}")

            sqlite_result = run_json(
                [
                    sys.executable,
                    str(code_map),
                    "build-sqlite",
                    "--input",
                    str(synthetic),
                    "--sqlite",
                    str(sqlite_path),
                ],
                root,
            )
            if sqlite_result.get("status") != "pass":
                raise AssertionError(f"build-sqlite did not pass: {sqlite_result}")
            if not sqlite_path.is_file():
                raise AssertionError("SQLite output missing")
            conn = sqlite3.connect(str(sqlite_path))
            try:
                tables = {row[0] for row in conn.execute("select name from sqlite_master where type='table'")}
            finally:
                conn.close()
            for table in ("evidence", "nodes", "edges"):
                if table not in tables:
                    raise AssertionError(f"missing SQLite table: {table}")

            query = run_json(
                [
                    sys.executable,
                    str(code_map),
                    "query-node",
                    "--input",
                    str(synthetic),
                    "--id",
                    "\u670d\u52a1\u65b9\u6cd5:JobExecutionService.execute",
                    "--format",
                    "json",
                ],
                root,
            )
            assert_contains(query.get("matched_nodes", []), "JobExecutionService.execute", "query-node")

            impact = run_json(
                [
                    sys.executable,
                    str(code_map),
                    "impact",
                    "--input",
                    str(synthetic),
                    "--node-id",
                    "\u670d\u52a1\u65b9\u6cd5:JobExecutionService.execute",
                    "--direction",
                    "both",
                    "--depth",
                    "2",
                    "--format",
                    "json",
                ],
                root,
            )
            assert_contains(impact.get("\u4e0b\u6e38\u5f71\u54cd", []), "\u6570\u636e\u8868:job_run", "impact downstream")
            assert_contains(impact.get("\u4e0b\u6e38\u5f71\u54cd", []), "\u8bbe\u5907\u547d\u4ee4:START_JOB", "impact downstream")
            assert_contains(impact.get("\u4e0a\u6e38\u5f71\u54cd", []), "\u63a5\u53e3\u7aef\u70b9:POST:/api/jobs/{id}/execute", "impact upstream")

            behavior = run_json(
                [
                    sys.executable,
                    str(code_map),
                    "behavior",
                    "--input",
                    str(synthetic),
                    "--name",
                    "\u6267\u884c\u4f5c\u4e1a",
                    "--format",
                    "json",
                ],
                root,
            )
            for expected in (
                "\u6267\u884c\u6309\u94ae",
                "POST /api/jobs/{id}/execute",
                "JobExecutionService.execute",
                "job_run",
                "START_JOB",
                "job-execute.e2e",
            ):
                assert_contains(list(behavior.values()), expected, "behavior")

            markdown_impact = run_cmd(
                [
                    sys.executable,
                    str(code_map),
                    "impact",
                    "--input",
                    str(synthetic),
                    "--node-id",
                    "\u670d\u52a1\u65b9\u6cd5:JobExecutionService.execute",
                    "--direction",
                    "both",
                    "--depth",
                    "2",
                    "--format",
                    "markdown",
                ],
                root,
            )
            impact_text = decode_output(markdown_impact.stdout)
            if markdown_impact.returncode != 0 or "# \u5f71\u54cd\u67e5\u8be2\u62a5\u544a" not in impact_text:
                raise AssertionError(f"markdown impact failed: {impact_text}")

            markdown_behavior = run_cmd(
                [
                    sys.executable,
                    str(code_map),
                    "behavior",
                    "--input",
                    str(synthetic),
                    "--name",
                    "\u6267\u884c\u4f5c\u4e1a",
                    "--format",
                    "markdown",
                ],
                root,
            )
            behavior_text = decode_output(markdown_behavior.stdout)
            if markdown_behavior.returncode != 0 or "# \u4e1a\u52a1\u884c\u4e3a\u5730\u56fe" not in behavior_text:
                raise AssertionError(f"markdown behavior failed: {behavior_text}")

    except AssertionError as exc:
        problems.append(str(exc))

    return {
        "status": "fail" if problems else "pass",
        "problems": problems,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run wuyong-code-map V0.2 synthetic selftest")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    args = parser.parse_args()
    result = run_selftest()
    if args.format == "json":
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(result["status"])
        for problem in result["problems"]:
            print(f"- {problem}")
    return 0 if result["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
