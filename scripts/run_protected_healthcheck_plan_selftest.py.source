#!/usr/bin/env python3
"""Validate protected healthcheck plan parity and its regression contract."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

import protected_healthcheck_plan
import run_all_checks


ROOT = Path(__file__).resolve().parent.parent
TEST_ROOT = ROOT / "test"


def main() -> int:
    suite = unittest.defaultTestLoader.discover(
        str(TEST_ROOT),
        pattern="test_protected_healthcheck_plan.py",
    )
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    projections = protected_healthcheck_plan.load_source_plan_projections(ROOT)
    reports = protected_healthcheck_plan.current_plan_reports(ROOT, run_all_checks)
    report_payload = [report.to_dict() for report in reports]
    current_pass = all(report.status == "pass" for report in reports)
    payload = {
        "check": protected_healthcheck_plan.DECISION_GRAPH_CHECK_NAME,
        "source_sha256": protected_healthcheck_plan.canonical_source_digest(ROOT),
        "signed_plan_variants": len(projections),
        "source_quick": current_pass and report_payload[0]["status"] == "pass",
        "source_full": current_pass and report_payload[1]["status"] == "pass",
        "protected_quick": current_pass and report_payload[0]["status"] == "pass",
        "protected_full": current_pass and report_payload[1]["status"] == "pass",
        "plans": report_payload,
        "regression_tests": result.testsRun,
        "status": "pass" if result.wasSuccessful() and current_pass else "fail",
    }
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    return 0 if result.wasSuccessful() and current_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())
