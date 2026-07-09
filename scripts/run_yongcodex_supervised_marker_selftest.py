#!/usr/bin/env python3
"""Validate Yongcodex supervised markers remain documented when needed."""

from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    text = (ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-habit-full" / "MODULE.md").read_text(encoding="utf-8")
    if "slice pipeline" not in text and "Slice Contract" not in text:
        print("FAIL yongcodex-supervised-marker-selftest")
        print("- habit-full missing slice pipeline marker")
        return 1
    print("PASS yongcodex-supervised-marker-selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
