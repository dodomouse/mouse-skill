#!/usr/bin/env python3
"""Repository-local wrapper for wuyong-task-wizard supervisor dry-runs."""

from __future__ import annotations

import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "wuyong-task-wizard"))

from supervisor.cli import main  # noqa: E402


if __name__ == "__main__":
    raise SystemExit(main())
