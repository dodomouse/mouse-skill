#!/usr/bin/env python3
"""Run the canonical conservative Verification Gate regression suite."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
CASES = (
    ROOT
    / "wuyong-task-wizard"
    / "internal-modules"
    / "wuyong-verification-gate"
    / "scripts"
    / "selftest.py"
)
DEPLOYED = ROOT / "scripts" / "verification_deployed_copy_check.py"
SUBTEST_TIMEOUT_SECONDS = 600


def _run(path: Path) -> tuple[bool, str]:
    completed = subprocess.run(
        [sys.executable, "-X", "utf8", str(path)],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="strict",
        # This is wrapper containment, not a product command deadline.  The
        # protected Windows suite includes real Git/Scope fixtures and can
        # legitimately exceed three minutes under SafeNet.
        timeout=SUBTEST_TIMEOUT_SECONDS,
    )
    output = (completed.stdout + completed.stderr).strip()
    return completed.returncode == 0, output


def main() -> int:
    results: list[dict[str, object]] = []
    for name, path in (
        ("verification-contracts", CASES),
        ("verification-deployed-copy", DEPLOYED),
    ):
        passed, output = _run(path)
        results.append({"name": name, "passed": passed, "output": output})
    failed = [item for item in results if item["passed"] is not True]
    print(
        json.dumps(
            {
                "status": "FAIL" if failed else "PASS",
                "passed": len(results) - len(failed),
                "failed": len(failed),
                "results": results,
            },
            ensure_ascii=False,
            sort_keys=True,
        )
    )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
