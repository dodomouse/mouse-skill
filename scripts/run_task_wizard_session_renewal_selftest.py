#!/usr/bin/env python3
"""Validate session renewal stays outside default slice execution."""

from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    wizard = (ROOT / "wuyong-task-wizard" / "SKILL.md").read_text(encoding="utf-8")
    problems: list[str] = []
    for needle in ("6 位任务编号", "Slice Contract", "active_slice_limit: 1"):
        if needle not in wizard:
            problems.append(f"missing resume marker {needle}")
    for forbidden in ("自动 /new", "自动启动新的 Codex", "tmux send-keys"):
        if forbidden in wizard:
            problems.append(f"default wizard should not contain legacy session action {forbidden}")
    if problems:
        print("FAIL task-wizard-session-renewal-selftest")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("PASS task-wizard-session-renewal-selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
