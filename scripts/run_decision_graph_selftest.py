#!/usr/bin/env python3
"""Run the deterministic Decision / Execution Graph self-test."""

from __future__ import annotations

import io
import json
from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
SELFTESTS = (
    ROOT
    / "wuyong-task-wizard"
    / "internal-runtime"
    / "decision-graph"
    / "selftests"
)


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    suite = unittest.defaultTestLoader.discover(
        str(SELFTESTS), pattern="test_*.py"
    )
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    payload = {
        "status": "pass" if result.wasSuccessful() else "fail",
        "tests": result.testsRun,
        "failures": len(result.failures),
        "errors": len(result.errors),
        "skipped": len(result.skipped),
    }
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    if not result.wasSuccessful():
        print(stream.getvalue(), file=sys.stderr)
    raise SystemExit(0 if result.wasSuccessful() else 1)
