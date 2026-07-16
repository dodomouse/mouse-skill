#!/usr/bin/env python3
"""Validate supervisor protocol remains opt-in and not default wizard behavior."""

from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    wizard = (ROOT / "wuyong-task-wizard" / "SKILL.md").read_text(encoding="utf-8")
    if "Supervisor Mode Status" in (ROOT / "wuyong-task-wizard" / "templates" / "task-wizard-output-template.md").read_text(encoding="utf-8"):
        print("FAIL supervisor codex protocol selftest")
        print("- supervisor status must not be in default wizard template")
        return 1
    if "blocked-control-plane-removed" not in wizard:
        print("FAIL supervisor codex protocol selftest")
        print("- wizard missing removed Supervisor compatibility marker")
        return 1
    if "轻量内部 slice" not in wizard:
        print("FAIL supervisor codex protocol selftest")
        print("- wizard missing 轻量内部 slice boundary marker")
        return 1
    print("PASS supervisor codex protocol selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
