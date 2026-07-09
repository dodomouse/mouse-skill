#!/usr/bin/env python3
"""Draft selftest for code-map project_scan_result.py and extract_structure.py."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
PROJECT_SCAN_RESULT = ROOT / "wuyong-code-map" / "scripts" / "project_scan_result.py"
EXTRACT_STRUCTURE = ROOT / "wuyong-code-map" / "scripts" / "extract_structure.py"
SYNTHETIC_PROJECT = ROOT / "wuyong-code-map" / "selftests" / "fixtures" / "synthetic-project"


def run_cmd(args: list[str]) -> subprocess.CompletedProcess[bytes]:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return subprocess.run(args, cwd=str(ROOT), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)


def decode(data: bytes) -> str:
    return data.decode("utf-8", errors="replace")


def run_json(args: list[str], allowed_codes: set[int] | None = None) -> dict[str, Any]:
    allowed = allowed_codes or {0}
    completed = run_cmd(args)
    stdout = decode(completed.stdout)
    stderr = decode(completed.stderr)
    if completed.returncode not in allowed:
        raise AssertionError(f"command failed ({completed.returncode}): {' '.join(args)}\nstdout={stdout}\nstderr={stderr}")
    try:
        data = json.loads(stdout)
    except json.JSONDecodeError as exc:
        raise AssertionError(f"invalid JSON output: {' '.join(args)}\nstdout={stdout}") from exc
    if not isinstance(data, dict):
        raise AssertionError(f"JSON output must be object: {' '.join(args)}")
    return data


def assert_contains(data: Any, needle: str, label: str) -> None:
    text = json.dumps(data, ensure_ascii=False, sort_keys=True)
    if needle not in text:
        raise AssertionError(f"{label} missing {needle}; got {text}")


def assert_not_contains(data: Any, needle: str, label: str) -> None:
    text = json.dumps(data, ensure_ascii=False, sort_keys=True)
    if needle in text:
        raise AssertionError(f"{label} unexpectedly contains {needle}; got {text}")


def candidate_groups(result: dict[str, Any]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for values in result.get("candidates", {}).values():
        if isinstance(values, list):
            items.extend(item for item in values if isinstance(item, dict))
    for file_result in result.get("files", []):
        if isinstance(file_result, dict):
            for values in file_result.get("candidates", {}).values():
                if isinstance(values, list):
                    items.extend(item for item in values if isinstance(item, dict))
    return items


def assert_all_candidates_unverified(result: dict[str, Any]) -> None:
    for item in candidate_groups(result):
        if item.get("置信度") != "未验证":
            raise AssertionError(f"candidate confidence must be 未验证: {item}")


def write_auth(path: Path, no_touch: list[str] | None = None) -> None:
    lines = [
        '项目: "synthetic-project"',
        f'项目根目录: "{SYNTHETIC_PROJECT.as_posix()}"',
        '授权级别: "read_only_authorized"',
        "允许读取路径:",
        f"  - {SYNTHETIC_PROJECT.as_posix()}",
    ]
    if no_touch:
        lines.append("禁止触碰路径:")
        for value in no_touch:
            lines.append(f"  - {value}")
    else:
        lines.append("禁止触碰路径: []")
    lines.extend(
        [
            "排除路径:",
            "  - node_modules",
            "  - dist",
            "  - build",
            "  - target",
            "  - .git",
            "  - .venv",
            "  - __pycache__",
            "允许写入代码地图: false",
        ]
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_selftest() -> dict[str, Any]:
    problems: list[str] = []
    try:
        for path in (PROJECT_SCAN_RESULT, EXTRACT_STRUCTURE, SYNTHETIC_PROJECT):
            if not path.exists():
                raise AssertionError(f"missing required path: {path}")

        with tempfile.TemporaryDirectory(prefix="wuyong-code-map-scan-result-") as tmp:
            tmp_path = Path(tmp)
            auth_path = tmp_path / "授权.yaml"
            no_touch_auth = tmp_path / "授权-no-touch.yaml"
            write_auth(auth_path)
            write_auth(no_touch_auth, no_touch=["src/db"])

            blocked = run_json(
                [
                    sys.executable,
                    str(PROJECT_SCAN_RESULT),
                    "--project-root",
                    str(SYNTHETIC_PROJECT),
                    "--format",
                    "json",
                ],
                allowed_codes={1},
            )
            if blocked.get("status") != "blocked":
                raise AssertionError(f"unauthorized scan must be blocked: {blocked}")
            if blocked.get("files_read"):
                raise AssertionError(f"unauthorized scan must not read files: {blocked.get('files_read')}")

            service_structure = run_json(
                [
                    sys.executable,
                    str(EXTRACT_STRUCTURE),
                    "--project-root",
                    str(SYNTHETIC_PROJECT),
                    "--file",
                    "src/services/JobExecutionService.ts",
                    "--format",
                    "json",
                ]
            )
            if service_structure.get("status") != "pass":
                raise AssertionError(f"service extraction should pass: {service_structure}")
            assert_contains(service_structure, "JobExecutionService.execute", "service structure")
            assert_all_candidates_unverified(service_structure)

            blocked_no_touch = run_json(
                [
                    sys.executable,
                    str(EXTRACT_STRUCTURE),
                    "--project-root",
                    str(SYNTHETIC_PROJECT),
                    "--file",
                    "src/db/schema.sql",
                    "--no-touch-path",
                    "src/db/schema.sql",
                    "--format",
                    "json",
                ],
                allowed_codes={1},
            )
            if blocked_no_touch.get("status") != "blocked":
                raise AssertionError(f"no-touch extraction must be blocked: {blocked_no_touch}")
            assert_not_contains(blocked_no_touch, "job_run", "no-touch extraction")

            result = run_json(
                [
                    sys.executable,
                    str(PROJECT_SCAN_RESULT),
                    "--project-root",
                    str(SYNTHETIC_PROJECT),
                    "--authorization",
                    str(auth_path),
                    "--format",
                    "json",
                ]
            )
            if result.get("status") != "read_only_ready":
                raise AssertionError(f"authorized scan result should be read_only_ready: {result}")
            assert_contains(result.get("candidates", {}).get("api_endpoints", []), "/api/jobs", "api endpoint candidates")
            assert_contains(result.get("candidates", {}).get("service_methods", []), "JobExecutionService.execute", "service candidates")
            assert_contains(result.get("candidates", {}).get("db_tables", []), "job_run", "db candidates")
            assert_contains(result.get("candidates", {}).get("test_coverage", []), "JobExecutionService.ts -> tests/job-execute.e2e.ts", "test coverage candidates")
            assert_all_candidates_unverified(result)

            no_touch_result = run_json(
                [
                    sys.executable,
                    str(PROJECT_SCAN_RESULT),
                    "--project-root",
                    str(SYNTHETIC_PROJECT),
                    "--authorization",
                    str(no_touch_auth),
                    "--format",
                    "json",
                ]
            )
            if no_touch_result.get("status") != "read_only_ready":
                raise AssertionError(f"no-touch scan result should still be read_only_ready for allowed files: {no_touch_result}")
            assert_not_contains(no_touch_result.get("files_read", []), "src/db/schema.sql", "files_read")
            assert_not_contains(no_touch_result.get("candidates", {}).get("db_tables", []), "job_run", "no-touch db candidates")

            if (SYNTHETIC_PROJECT / ".code-map").exists():
                raise AssertionError("selftest must not write synthetic-project/.code-map")
    except AssertionError as exc:
        problems.append(str(exc))
    return {"status": "fail" if problems else "pass", "problems": problems}


def main() -> int:
    result = run_selftest()
    if result["status"] == "pass":
        print("PASS code-map project scan result selftest")
        return 0
    print("FAIL code-map project scan result selftest")
    for problem in result["problems"]:
        print(f"- {problem}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
