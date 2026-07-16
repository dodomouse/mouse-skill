#!/usr/bin/env python3
"""Validate agent-friendly project starter remains an explicit optional gate."""

from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    wizard = (ROOT / "wuyong-task-wizard" / "SKILL.md").read_text(encoding="utf-8")
    scaffold = (ROOT / "prompt-packs" / "agent-friendly-project.md").read_text(encoding="utf-8")
    combined = wizard + "\n" + scaffold
    if "7. " + "创建 agent 友好的新项目" in wizard:
        print("FAIL agent-friendly project starter selftest")
        print("- agent-friendly scaffold must not be a public menu item")
        return 1
    for marker in ("explicit optional gate", "scaffold-authorized", "写入授权", "不自动 git init", "不自动 commit / push", "不创建 PR"):
        if marker not in combined:
            print("FAIL agent-friendly project starter selftest")
            print(f"- gated starter marker missing: {marker}")
            return 1
    print("PASS agent-friendly project starter selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
