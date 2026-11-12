#!/usr/bin/env python3
# Generated working copy: scripts/run_runtime_execution_selftest.py
"""Source of truth for the generated execution-adapter selftest wrapper."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
TEST = (
    ROOT
    / "wuyong-task-wizard"
    / "internal-runtime"
    / "execution-adapter"
    / "selftests"
    / "runtime_execution_boundary_cases.py.source"
)


def main() -> int:
    if not TEST.is_file():
        print(f"FAIL execution-adapter-selftest: missing {TEST}")
        return 1
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    completed = subprocess.run([sys.executable, str(TEST)], cwd=ROOT, env=env)
    if completed.returncode != 0:
        return int(completed.returncode)
    print("PASS execution-adapter-selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
