#!/usr/bin/env python3
"""Run the deterministic Decision / Execution Graph self-test."""

from __future__ import annotations

import io
import json
import os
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
WINDOWS_CASE_ALIAS_TEST = (
    "test_decision_graph.PersistenceAndSecurityTests."
    "test_windows_case_aliases_share_one_cross_process_cas_mutex"
)
WINDOWS_CASE_ALIAS_CHECK = "decision-graph-windows-case-alias-cas-contract"
WINDOWS_DYNAMIC_SKIP_REASONS = {
    "temporary root has no drive-letter case alias",
    "temporary root has no distinct drive-letter case alias",
    "filesystem does not resolve case aliases to one directory",
}


def platform_coverage_result(
    result: unittest.TestResult,
    platform_name: str | None = None,
) -> dict[str, object]:
    """Bind every nested skip to the one optional native Windows contract."""

    selected = platform_name or os.name
    if selected not in {"nt", "posix"}:
        raise RuntimeError(
            f"unsupported platform for Decision Graph coverage: {selected}"
        )
    observed: list[tuple[str, str]] = []
    for test, reason in result.skipped:
        identifier = test.id() if callable(getattr(test, "id", None)) else str(test)
        observed.append((identifier, str(reason)))
    if selected == "posix":
        expected = [
            (WINDOWS_CASE_ALIAS_TEST, "Windows case-alias CAS regression")
        ]
        if observed != expected:
            raise RuntimeError(
                "Decision Graph nested skip coverage drifted: "
                f"expected {expected}, observed {observed}"
            )
    elif observed:
        if len(observed) != 1 or observed[0][0] != WINDOWS_CASE_ALIAS_TEST:
            raise RuntimeError(
                "Decision Graph nested skip coverage drifted: "
                f"unexpected Windows skips {observed}"
            )
        reason = observed[0][1]
        if (
            reason not in WINDOWS_DYNAMIC_SKIP_REASONS
            and not reason.startswith("filesystem cannot verify case aliases:")
        ):
            raise RuntimeError(
                "Decision Graph Windows optional skip reason drifted: " + reason
            )
    skipped_checks = [WINDOWS_CASE_ALIAS_CHECK] if observed else []
    required_complete = result.wasSuccessful()
    coverage_complete = required_complete and not skipped_checks
    return {
        "coverage_complete": coverage_complete,
        "required_checks_complete": required_complete,
        "skipped_checks": skipped_checks,
        "coverage": {
            "complete": coverage_complete,
            "required": {"complete": required_complete, "skipped": []},
            "optional": {
                "complete": not skipped_checks,
                "skipped": skipped_checks,
            },
        },
        "diagnostic_warnings": [
            f"optional platform check not run on {selected}: {check}"
            for check in skipped_checks
        ],
    }


def main() -> int:
    sys.dont_write_bytecode = True
    suite = unittest.defaultTestLoader.discover(
        str(SELFTESTS), pattern="test_*.py"
    )
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    payload: dict[str, object] = {
        "status": "pass" if result.wasSuccessful() else "fail",
        "tests": result.testsRun,
        "failures": len(result.failures),
        "errors": len(result.errors),
        "skipped": len(result.skipped),
    }
    try:
        payload.update(platform_coverage_result(result))
    except RuntimeError as exc:
        payload.update(
            {
                "status": "fail",
                "coverage_complete": False,
                "required_checks_complete": False,
                "skipped_checks": [],
                "diagnostic_warnings": [str(exc)],
            }
        )
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    if payload["status"] != "pass":
        print(stream.getvalue(), file=sys.stderr)
    return 0 if payload["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
