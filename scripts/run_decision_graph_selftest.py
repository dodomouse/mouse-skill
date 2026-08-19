#!/usr/bin/env python3
"""Run the deterministic Decision / Execution Graph self-test."""

from __future__ import annotations

from pathlib import Path
import runpy
import sys


ROOT = Path(__file__).resolve().parents[1]
TEST = (
    ROOT
    / "wuyong-task-wizard"
    / "internal-runtime"
    / "decision-graph"
    / "selftests"
    / "test_decision_graph.py"
)


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    runpy.run_path(str(TEST), run_name="__main__")
