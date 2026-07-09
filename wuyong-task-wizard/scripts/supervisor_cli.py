#!/usr/bin/env python3
"""Skill-local entry point for the Supervisor Control Plane CLI."""

from __future__ import annotations

import sys
from pathlib import Path


SKILL_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_DIR))

from supervisor.cli import main  # noqa: E402


if __name__ == "__main__":
    raise SystemExit(main())
