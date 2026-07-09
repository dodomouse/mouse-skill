#!/usr/bin/env python3
"""Smoke-only supervisor control-plane import check after slice-first simplification.

This is smoke-only. It does not validate full runtime behavior; behavior
coverage is handled by separate supervisor tests when present.
"""

from __future__ import annotations

import py_compile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


MODULES = (
    "wuyong-task-wizard/supervisor/protocol.py",
    "wuyong-task-wizard/supervisor/session_summary.py",
    "wuyong-task-wizard/supervisor/safety.py",
)
PROTOCOL_MARKERS = (
    "real worker auto-start",
    "commit",
    "push",
    "blocked-control-plane-removed",
    "solo_execution_allowed",
)


def main() -> int:
    for relative in MODULES:
        py_compile.compile(str(ROOT / relative), doraise=True)
    protocol = (ROOT / "wuyong-task-wizard" / "supervisor" / "protocol.py").read_text(encoding="utf-8")
    problems = [needle for needle in PROTOCOL_MARKERS if needle not in protocol]
    if problems:
        print("FAIL supervisor control plane selftest")
        print("scope: smoke-only; full runtime behavior is covered by separate tests when present")
        for needle in problems:
            print(f"- missing protocol guard marker {needle}")
        return 1
    print("PASS supervisor control plane selftest (smoke-only; not full runtime behavior validation)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
