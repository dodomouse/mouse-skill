#!/usr/bin/env python3
"""Smoke test supervisor daemon source is present."""

from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    path = ROOT / "wuyong-task-wizard" / "supervisor" / "daemon.py"
    if not path.exists():
        print("FAIL supervisor daemon-lite selftest")
        print("- missing daemon.py")
        return 1
    print("PASS supervisor daemon-lite selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
