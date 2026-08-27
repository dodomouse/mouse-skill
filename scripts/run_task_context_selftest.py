#!/usr/bin/env python3
"""Compatibility entry that executes the canonical Task Context selftest source."""

from __future__ import annotations

from pathlib import Path
import runpy


SOURCE = Path(f"{Path(__file__).resolve()}.source")


if __name__ == "__main__":
    runpy.run_path(str(SOURCE), run_name="__main__")
