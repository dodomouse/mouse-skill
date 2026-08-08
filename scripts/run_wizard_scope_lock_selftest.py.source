#!/usr/bin/env python3
"""Run the Scope Guard detector, regression, and mirror parity checks."""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parent.parent
COMMANDS = (
    [sys.executable, "-X", "utf8", "wuyong-task-wizard/internal-runtime/scope-lock/selftest.py"],
    [sys.executable, "-X", "utf8", "test/test_wizard_scope_lock.py"],
    [sys.executable, "-X", "utf8", "scripts/sync_scope_guard_runtime.py", "--check"],
)


def main() -> int:
    for command in COMMANDS:
        completed = subprocess.run(command, cwd=ROOT, check=False)
        if completed.returncode:
            return completed.returncode
    print("Wizard Scope Lock selftest: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
