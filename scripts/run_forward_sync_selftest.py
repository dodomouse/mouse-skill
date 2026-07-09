#!/usr/bin/env python3
"""Deterministic selftest for release forward-sync planning and confirmation gates."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "scripts" / "wuyong_forward_sync.py"
BRANCHES = [
    "release/V2.1",
    "release/V2.2",
    "release/V2.3",
    "release/V2.4",
    "release/V3.0",
    "remotes/origin/release/V3.3",
    "release/V4.0",
    "feature/not-a-release",
]


def run_tool(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(TOOL), *args],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )


def parse_json(result: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    if result.returncode not in {0, 2}:
        raise AssertionError(f"unexpected returncode {result.returncode}\nstdout={result.stdout}\nstderr={result.stderr}")
    return json.loads(result.stdout)


def main() -> int:
    problems: list[str] = []
    try:
        plan = parse_json(
            run_tool("plan", "--base", "V2.2", "--format", "json", "--branches", *BRANCHES)
        )
        assert plan["status"] == "planned"
        assert plan["base_release"] == "V2.2"
        assert plan["confirmation_required"] is True
        targets = [item["branch"] for item in plan["targets"]]
        assert targets == [
            "release/V2.3",
            "release/V2.4",
            "release/V3.0",
            "release/V3.3",
            "release/V4.0",
        ], targets
        assert all(item["status"] == "pending-user-confirmation" for item in plan["targets"])

        blocked_result = run_tool(
            "apply",
            "--base",
            "release/V2.2",
            "--commit",
            "abc1234",
            "--format",
            "json",
            "--branches",
            *BRANCHES,
        )
        assert blocked_result.returncode == 2
        blocked = parse_json(blocked_result)
        assert blocked["status"] == "BLOCKED"
        assert blocked["required_confirmation_flag"] == "--confirmed"
        assert "confirmation required" in blocked["reason"]

        include_current = parse_json(
            run_tool(
                "plan",
                "--base",
                "2.2",
                "--include-current",
                "--format",
                "json",
                "--branches",
                *BRANCHES,
            )
        )
        include_targets = [item["branch"] for item in include_current["targets"]]
        assert include_targets[0] == "release/V2.2"
    except Exception as exc:  # noqa: BLE001 - deterministic selftest boundary.
        problems.append(f"{type(exc).__name__}: {exc}")

    result = {
        "status": "FAIL" if problems else "PASS",
        "checked_cases": [
            "select release branches greater than base",
            "sort V2.3/V2.4/V3.0/V3.3/V4.0 semantically",
            "exclude lower and non-release branches",
            "block apply before explicit confirmation",
            "support include-current planning",
        ],
        "problems": problems,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
