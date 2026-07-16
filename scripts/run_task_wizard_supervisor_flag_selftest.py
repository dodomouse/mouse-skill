#!/usr/bin/env python3
"""Validate removed Supervisor flags are absent from native-first output."""

from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    wizard = (ROOT / "wuyong-task-wizard" / "SKILL.md").read_text(encoding="utf-8")
    template = (ROOT / "wuyong-task-wizard" / "templates" / "task-wizard-output-template.md").read_text(encoding="utf-8")
    problems: list[str] = []
    for needle in ("Direct Execution：默认路径", "Verification Gate", "结果", "主要修改", "验证结果"):
        if needle not in wizard + template:
            problems.append(f"missing native-first marker {needle}")
    if "blocked-control-plane-removed" not in wizard:
        problems.append("missing removed Supervisor compatibility marker")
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
