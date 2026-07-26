#!/usr/bin/env python3
"""Compatibility entry for the Wizard internal Test Evidence selftest."""

from __future__ import annotations

import runpy
from pathlib import Path


SELFTEST = (
    Path(__file__).resolve().parents[1]
    / "wuyong-task-wizard"
    / "internal-runtime"
    / "test-evidence"
    / "selftest.py"
)


if __name__ == "__main__":
    runpy.run_path(str(SELFTEST), run_name="__main__")
