#!/usr/bin/env python3
"""Smoke test wizard task queue helper exists without adding an extra public menu item."""

from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    helper = ROOT / "wuyong-task-wizard" / "scripts" / "wizard_task_queue.py"
    wizard = (ROOT / "wuyong-task-wizard" / "SKILL.md").read_text(encoding="utf-8")
    if not helper.exists():
        print("FAIL wizard-task-queue-selftest")
        print("- missing wizard_task_queue.py")
        return 1
    if "9. " in wizard:
        print("FAIL wizard-task-queue-selftest")
        print("- wizard task queue must not add public menu item 9")
        return 1
    print("PASS wizard-task-queue-selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
