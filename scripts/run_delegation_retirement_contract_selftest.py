#!/usr/bin/env python3
"""Run the compact Full suite for retired pool and real-delegation contracts."""

from __future__ import annotations

import concurrent.futures
from dataclasses import dataclass
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parent.parent
CASE_TIMEOUT_SECONDS = 120
CASES = (
    "codexmgr/scripts/codexmgr_delegation_contract_selftest.py",
    "codexmgr/scripts/codexmgr_host_delegation_capability_selftest.py",
    "scripts/run_habit_agent_pool_continuity_selftest.py",
    "scripts/run_habit_profile_resolution_selftest.py",
    "scripts/run_task_wizard_multi_agent_refill_selftest.py",
    "scripts/run_wizard_delegation_decision_selftest.py",
    "scripts/run_workflow_runtime_continuous_refill_selftest.py",
)


@dataclass(frozen=True)
class CaseResult:
    path: str
    returncode: int
    stdout: str
    stderr: str


def run_case(path: str) -> CaseResult:
    try:
        completed = subprocess.run(
            [sys.executable, path],
            cwd=ROOT,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            check=False,
            timeout=CASE_TIMEOUT_SECONDS,
        )
        return CaseResult(path, completed.returncode, completed.stdout, completed.stderr)
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        stderr = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        return CaseResult(path, 124, stdout, stderr + f"\ntimeout after {CASE_TIMEOUT_SECONDS}s")


def main() -> int:
    missing = [path for path in CASES if not (ROOT / path).is_file()]
    if missing:
        print("FAIL delegation retirement contract selftest")
        for path in missing:
            print(f"- missing: {path}")
        return 1

    with concurrent.futures.ThreadPoolExecutor(max_workers=min(4, len(CASES))) as executor:
        results = list(executor.map(run_case, CASES))

    failed = [result for result in results if result.returncode != 0]
    for result in results:
        status = "PASS" if result.returncode == 0 else "FAIL"
        print(f"[{status}] {result.path} (exit={result.returncode})")
        if result.stdout.strip():
            print(result.stdout.rstrip())
        if result.stderr.strip():
            print(result.stderr.rstrip(), file=sys.stderr)

    if failed:
        print(
            "FAIL delegation retirement contract selftest: "
            + ", ".join(result.path for result in failed)
        )
        return 1
    print(f"PASS delegation retirement contract selftest: cases={len(results)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
