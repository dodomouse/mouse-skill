#!/usr/bin/env python3
"""Repository entrypoint for the Wizard Agent Context selftest."""

from __future__ import annotations

import runpy
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
SELFTEST = (
    ROOT
    / "wuyong-task-wizard"
    / "internal-runtime"
    / "agent-context"
    / "selftest.py"
)


if __name__ == "__main__":
    runpy.run_path(str(SELFTEST), run_name="__main__")
