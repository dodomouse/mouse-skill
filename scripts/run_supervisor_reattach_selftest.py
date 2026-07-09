#!/usr/bin/env python3
"""Smoke test supervisor reattach support modules are present."""

from __future__ import annotations

import py_compile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    for relative in (
        "scripts/habit_subagent_reattach_gate.py",
        "wuyong-task-wizard/supervisor/session_summary.py",
    ):
        path = ROOT / relative
        if not path.exists():
            print("FAIL supervisor reattach selftest")
            print(f"- missing {relative}")
            return 1
        py_compile.compile(str(path), doraise=True)
    print("PASS supervisor reattach selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
