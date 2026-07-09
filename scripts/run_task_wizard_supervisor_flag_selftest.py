#!/usr/bin/env python3
"""Validate supervisor flags are not part of default slice-first wizard output."""

from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    wizard = (ROOT / "wuyong-task-wizard" / "SKILL.md").read_text(encoding="utf-8")
    template = (ROOT / "wuyong-task-wizard" / "templates" / "task-wizard-output-template.md").read_text(encoding="utf-8")
    problems: list[str] = []
    for needle in ("Slice Contract", "Execution Gate", "Verification Gate", "Result Status", "Next Action"):
        if needle not in wizard + template:
            problems.append(f"missing slice-first marker {needle}")
    for forbidden in ("Supervisor Mode Status", "Worker Cohort Status"):
        if forbidden in template:
            problems.append(f"default template should not expose {forbidden}")
    if problems:
        print("FAIL task-wizard-supervisor-flag-selftest")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("PASS task-wizard-supervisor-flag-selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
