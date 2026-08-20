#!/usr/bin/env python3
# Generated working copy: scripts/run_runtime_foundation_selftest.py
"""Source of truth for the generated internal foundation selftest wrapper."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
FOUNDATION = ROOT / "wuyong-task-wizard" / "internal-runtime" / "foundation"
TESTS = (
    FOUNDATION / "selftests" / "test_runtime_contract.py",
    FOUNDATION / "selftests" / "test_project_runtime_init.py",
    FOUNDATION / "selftests" / "test_bounded_subprocess.py",
)


def main() -> int:
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    for test in TESTS:
        if not test.is_file():
            print(f"FAIL runtime-foundation-selftest: missing {test}")
            return 1
        completed = subprocess.run([sys.executable, str(test)], cwd=ROOT, env=env)
        if completed.returncode != 0:
            return int(completed.returncode)
    print("PASS runtime-foundation-selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
