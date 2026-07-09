#!/usr/bin/env python3
"""Validate task-context root defaults helper remains present."""

from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    tool = ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-task-context" / "scripts" / "tool.py"
    text = tool.read_text(encoding="utf-8")
    for needle in ("set-root-defaults", "resolve-runtime-roots", "init-project-runtime-roots"):
        if needle not in text:
            print("FAIL task-context-root-defaults-profile-split-selftest")
            print(f"- missing {needle}")
            return 1
    print("PASS task-context-root-defaults-profile-split-selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
