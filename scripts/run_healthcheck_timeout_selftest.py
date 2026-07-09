#!/usr/bin/env python3
"""Selftest structured per-check timeout handling for run_all_checks.py."""

from __future__ import annotations

import os
import subprocess
import sys

import run_all_checks


def main() -> int:
    problems: list[str] = []

    timed_out = run_all_checks.run_subprocess(
        "timeout-fixture",
        [sys.executable, "-c", "import time; time.sleep(2)"],
        timeout_seconds=0.05,
    )
    if timed_out.get("status") != "TIMEOUT":
        problems.append(f"expected TIMEOUT status, got {timed_out.get('status')}")
    if timed_out.get("returncode") != 124:
        problems.append(f"expected timeout returncode 124, got {timed_out.get('returncode')}")
    if "timed out after" not in str(timed_out.get("stderr_tail", "")):
        problems.append("timeout result must include a structured timeout reason")

    passed = run_all_checks.run_subprocess(
        "pass-fixture",
        [sys.executable, "-c", "print('ok')"],
        timeout_seconds=5,
    )
    if passed.get("status") != "PASS":
        problems.append(f"expected PASS status, got {passed.get('status')}")

    original_quick_checks = run_all_checks.quick_checks
    try:
        run_all_checks.quick_checks = lambda: [
            ("timeout-fixture", [sys.executable, "-c", "import time; time.sleep(2)"])
        ]
        result = run_all_checks.run_checks(mode="quick", check_timeout_seconds=0.05)
    finally:
        run_all_checks.quick_checks = original_quick_checks

    if result.get("status") != "FAIL":
        problems.append(f"timeout healthcheck must fail overall, got {result.get('status')}")
    if result.get("summary", {}).get("timeout") != 1:
        problems.append(f"expected summary.timeout=1, got {result.get('summary')}")
    checks = result.get("checks", [])
    if not checks or checks[0].get("status") != "TIMEOUT":
        problems.append("run_checks must preserve TIMEOUT check status")

    original_run_subprocess = run_all_checks.run_subprocess
    try:
        def interrupting_run_subprocess(name, command, env=None, timeout_seconds=None):  # noqa: ANN001
            if name == "interrupt-fixture":
                raise KeyboardInterrupt()
            return {
                "name": name,
                "command": run_all_checks.command_to_string(command),
                "status": "PASS",
                "returncode": 0,
                "stdout_tail": "",
                "stderr_tail": "",
                "timeout_seconds": timeout_seconds,
            }

        run_all_checks.run_subprocess = interrupting_run_subprocess
        interrupted = run_all_checks.run_named_checks(
            [
                ("interrupt-fixture", [sys.executable, "-c", "print('interrupt')"]),
                ("after-interrupt", [sys.executable, "-c", "print('after')"]),
            ],
            timeout_seconds=5,
            workers=2,
        )
    finally:
        run_all_checks.run_subprocess = original_run_subprocess
    interrupted_by_name = {item.get("name"): item for item in interrupted}
    if interrupted_by_name.get("interrupt-fixture", {}).get("status") != "FAIL":
        problems.append(f"KeyboardInterrupt must be converted to a structured FAIL result, got {interrupted}")
    if "KeyboardInterrupt" not in str(interrupted_by_name.get("interrupt-fixture", {}).get("stderr_tail", "")):
        problems.append("KeyboardInterrupt structured result must preserve the interrupt reason")

    original_as_completed = run_all_checks.concurrent.futures.as_completed
    try:
        def interrupting_as_completed(_futures):  # noqa: ANN001
            raise KeyboardInterrupt()
            yield  # pragma: no cover

        run_all_checks.concurrent.futures.as_completed = interrupting_as_completed
        interrupted_wait = run_all_checks.run_named_checks(
            [
                ("wait-interrupt-one", [sys.executable, "-c", "print('one')"]),
                ("wait-interrupt-two", [sys.executable, "-c", "print('two')"]),
            ],
            timeout_seconds=5,
            workers=2,
        )
    finally:
        run_all_checks.concurrent.futures.as_completed = original_as_completed
    if len(interrupted_wait) != 2 or any(item.get("status") != "FAIL" for item in interrupted_wait):
        problems.append(f"KeyboardInterrupt while waiting must return structured FAIL results for pending checks, got {interrupted_wait}")
    if not all("KeyboardInterrupt" in str(item.get("stderr_tail", "")) for item in interrupted_wait):
        problems.append("waiting KeyboardInterrupt results must preserve the interrupt reason")

    invalid_env = subprocess.run(
        [sys.executable, "scripts/run_all_checks.py", "--mode", "quick", "--format", "json"],
        cwd=run_all_checks.ROOT,
        env={**os.environ, "WUYONG_HEALTHCHECK_CHECK_TIMEOUT_SECONDS": "not-a-number"},
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    invalid_output = f"{invalid_env.stdout}\n{invalid_env.stderr}"
    if invalid_env.returncode != 2:
        problems.append(f"invalid timeout env must exit 2, got {invalid_env.returncode}")
    if "invalid WUYONG_HEALTHCHECK_CHECK_TIMEOUT_SECONDS" not in invalid_output:
        problems.append("invalid timeout env must produce an argparse error")
    if "Traceback" in invalid_output:
        problems.append("invalid timeout env must not emit a traceback")

    if problems:
        print("FAIL healthcheck timeout selftest")
        for problem in problems:
            print(f"- {problem}")
        return 1

    print("PASS healthcheck timeout selftest")
    print("checked: run_subprocess timeout result, run_checks summary timeout count, invalid env parsing")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
