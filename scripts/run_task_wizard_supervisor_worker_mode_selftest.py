#!/usr/bin/env python3
"""Validate managed workers use original repo authorization and evidence."""

from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    playdown = (ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-task-playdown" / "MODULE.md").read_text(encoding="utf-8")
    full = (ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-habit-full" / "MODULE.md").read_text(encoding="utf-8")
    problems = [
        needle
        for needle in (
            "每个 worker 必须有自己的 Slice Contract",
            "用户原始工程请求已经授权",
            "不要求先完成 plan-only 或再次确认",
            "verification_command",
        )
        if needle not in playdown + full
    ]
    if problems:
        print("FAIL task-wizard-supervisor-worker-mode-selftest")
        for needle in problems:
            print(f"- missing {needle}")
        return 1
    print("PASS task-wizard-supervisor-worker-mode-selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
