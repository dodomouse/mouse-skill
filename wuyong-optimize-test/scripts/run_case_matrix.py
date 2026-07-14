#!/usr/bin/env python3
"""Run JSON selftest fixtures for wuyong-optimize-test."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
OPTIMIZE_TEST = ROOT / "wuyong-optimize-test" / "scripts" / "optimize_test.py"
SELFTEST_ROOT = ROOT / "wuyong-optimize-test" / "selftests"
DELEGATED_OPERATION_CASES = {
    "valid-confirmed-tests-location.json",
    "valid-confirmed-src-test-location.json",
    "valid-confirmed-colocated-go-test.json",
    "invalid-detected-only-tests-location.json",
    "invalid-confirmed-location-outside-root.json",
    "invalid-confirmed-location-junction-outside-root.json",
    "invalid-test-change-contract-link-outside-root.json",
    "invalid-pass-without-command-or-evidence.json",
}


def stable_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def json_arg(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def run_cli(args: list[str]) -> subprocess.CompletedProcess[str]:
    full_args = [sys.executable, str(OPTIMIZE_TEST), *args]
    if "--format" not in full_args:
        full_args.extend(["--format", "json"])
    return subprocess.run(full_args, cwd=ROOT, text=True, capture_output=True, check=False)


def read_payload(completed: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise AssertionError(f"stdout was not JSON: {completed.stdout}\nstderr: {completed.stderr}") from exc
    if not isinstance(payload, dict):
        raise AssertionError("expected JSON object output")
    return payload


def read_case_json(case_path: Path) -> dict[str, Any]:
    try:
        value = json.loads(case_path.read_text(encoding="utf-8"))
    except UnicodeDecodeError:
        rel_path = case_path.relative_to(ROOT).as_posix()
        completed = subprocess.run(
            ["git", "show", f"HEAD:{rel_path}"],
            cwd=ROOT,
            text=True,
            capture_output=True,
            check=False,
        )
        if completed.returncode != 0:
            raise
        value = json.loads(completed.stdout)
    if not isinstance(value, dict):
        raise AssertionError(f"expected JSON object fixture: {case_path}")
    return value


def materialize_preexisting(project_root: Path, paths: list[str]) -> None:
    for raw_path in paths:
        path = project_root / raw_path
        if raw_path.endswith("/"):
            path.mkdir(parents=True, exist_ok=True)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("# fixture\n", encoding="utf-8")


def run_init_case(case_path: Path, case: dict[str, Any], tmp_root: Path) -> dict[str, Any]:
    project_root = tmp_root / str(case.get("implementation_root") or case_path.stem)
    materialize_preexisting(project_root, list(case.get("preexisting") or []))
    completed = run_cli(
        [
            "init",
            "--implementation-root",
            str(project_root),
            "--project-slug",
            str(case.get("project_slug") or project_root.name),
            "--initialize-test-root",
            "--policy-decision",
            "allow",
            "--slice-type",
            "test-complement",
        ]
    )
    payload = read_payload(completed)
    expected_status = case.get("expected_status")
    if completed.returncode != 0:
        raise AssertionError(f"init case returned {completed.returncode}: {payload}")
    expected_status = {"created": "initialized", "exists": "existing"}.get(str(expected_status), expected_status)
    if expected_status and payload.get("test_root_status") != expected_status:
        raise AssertionError(f"expected test_root_status {expected_status!r}, got {payload.get('test_root_status')!r}")
    for expected_file in case.get("expected_files") or []:
        if not (project_root / expected_file).exists():
            raise AssertionError(f"expected file missing: {expected_file}")
    return payload


def run_check_case(case_path: Path, case: dict[str, Any], tmp_root: Path) -> dict[str, Any]:
    project_root = tmp_root / case_path.stem
    materialize_preexisting(project_root, ["README.md", "test/"])
    candidate_test_files = []
    if case.get("materialize_test_files", True):
        candidate_test_files.extend(list(case.get("test_files") or []))
    candidate_test_files.extend(
        [
            changed_file
            for changed_file in case.get("changed_files") or []
            if str(changed_file).replace("\\", "/").startswith("test/")
        ]
    )
    for test_file in candidate_test_files:
        if str(test_file).replace("\\", "/").startswith("test/"):
            materialize_preexisting(project_root, [str(test_file)])
    args = [
        "check",
        "--implementation-root",
        str(project_root),
        "--changed-files-json",
        json_arg(case.get("changed_files") or []),
        "--test-files-json",
        json_arg(case.get("test_files") or []),
    ]
    if "test_mapping" in case:
        args.extend(["--test-mapping-json", json_arg(case["test_mapping"])])
    if case.get("strict"):
        args.append("--strict")
    if case.get("require_test_file_exists"):
        args.append("--require-test-file-exists")
    if case.get("require_regression_case"):
        args.append("--require-regression-case")
    if case.get("slice_type"):
        args.extend(["--slice-type", str(case["slice_type"])])
    completed = run_cli(args)
    payload = read_payload(completed)
    expected_status = case.get("expected_status")
    if expected_status and payload.get("status") != expected_status:
        raise AssertionError(f"expected status {expected_status!r}, got {payload.get('status')!r}: {payload}")
    expected_gap = case.get("expected_gap")
    if expected_gap and expected_gap not in payload.get("gaps", []):
        raise AssertionError(f"expected gap {expected_gap!r}, got {payload.get('gaps')!r}")
    for expected_gap_item in case.get("expected_gaps") or []:
        if expected_gap_item not in payload.get("gaps", []):
            raise AssertionError(f"expected gap {expected_gap_item!r}, got {payload.get('gaps')!r}")
    expected_verification = case.get("expected_verification_status")
    if expected_verification and payload.get("verification_status") != expected_verification:
        raise AssertionError(f"expected verification {expected_verification!r}, got {payload.get('verification_status')!r}")
    expected_exit = case.get("expected_exit")
    if expected_exit is None:
        expected_exit = 0 if expected_status in {"cochange_present", "not-applicable", "conditional-pending"} else 1
        if expected_status in {"blocked", "partial"}:
            expected_exit = 2
        if case.get("strict") and expected_status == "conditional-pending":
            expected_exit = 2
    if completed.returncode != expected_exit:
        raise AssertionError(f"expected exit {expected_exit}, got {completed.returncode}: {payload}")
    return payload


def run_case(case_path: Path, tmp_root: Path) -> dict[str, Any]:
    case = read_case_json(case_path)
    if case.get("operation"):
        if case_path.name not in DELEGATED_OPERATION_CASES:
            raise AssertionError(f"operation fixture is not registered by the gate-table selftest: {case_path.name}")
        return {
            "case": case_path.name,
            "status": "DELEGATED",
            "payload_status": "scripts/run_optimize_test_gate_selftest.py",
        }
    if "project_slug" in case or "preexisting" in case:
        payload = run_init_case(case_path, case, tmp_root)
    else:
        payload = run_check_case(case_path, case, tmp_root)
    return {"case": case_path.name, "status": "PASS", "payload_status": payload.get("status") or payload.get("test_root_status")}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run wuyong-optimize-test JSON selftest fixtures")
    parser.add_argument("--format", choices=("json", "text"), default="text")
    args = parser.parse_args(argv)

    results: list[dict[str, Any]] = []
    failures: list[str] = []
    with tempfile.TemporaryDirectory(prefix="wuyong-optimize-test-matrix.") as tmp_dir:
        tmp_root = Path(tmp_dir)
        for case_path in sorted(SELFTEST_ROOT.glob("*.json")):
            try:
                results.append(run_case(case_path, tmp_root))
            except Exception as exc:  # noqa: BLE001 - selftest boundary.
                failures.append(f"{case_path.name}: {exc}")
    passed = sum(item.get("status") == "PASS" for item in results)
    delegated = sum(item.get("status") == "DELEGATED" for item in results)
    payload = {
        "status": "FAIL" if failures else "PASS",
        "case_count": len(results) + len(failures),
        "passed": passed,
        "delegated": delegated,
        "failed": len(failures),
        "failures": failures,
        "results": results,
    }
    if args.format == "json":
        print(stable_json(payload), end="")
    else:
        print(
            f"{payload['status']} wuyong-optimize-test case matrix "
            f"({payload['passed']} executed, {payload['delegated']} delegated / {payload['case_count']})"
        )
        for failure in failures:
            print(f"- {failure}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
