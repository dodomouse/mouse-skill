#!/usr/bin/env python3
"""Repository entry for the independently installable Harness2 tool."""
from pathlib import Path
import runpy
import sys

RUNTIME = Path(__file__).resolve().parents[1] / "wuyong-task-wizard/internal-runtime/harness2-tool"
sys.path.insert(0, str(RUNTIME))
runpy.run_path(str(RUNTIME / "harness2_tool.py"), run_name="__main__")
