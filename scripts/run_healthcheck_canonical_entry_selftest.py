#!/usr/bin/env python3
"""Run the official healthcheck entry contract regressions."""

from __future__ import annotations

import json
from pathlib import Path
import unittest

import healthcheck_canonical_entry


ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    suite = unittest.defaultTestLoader.discover(
        str(ROOT / "test"),
        pattern="test_healthcheck_canonical_entry.py",
    )
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    problems = healthcheck_canonical_entry.validate_repository_contract(ROOT)
    payload = {
        "posix_entry": healthcheck_canonical_entry.POSIX_ENTRY,
        "windows_entry": healthcheck_canonical_entry.WINDOWS_ENTRY,
        "regression_tests": result.testsRun,
        "problems": problems,
        "status": "pass" if result.wasSuccessful() and not problems else "fail",
    }
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    return 0 if result.wasSuccessful() and not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
