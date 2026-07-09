#!/usr/bin/env python3
"""Selftest for test oracle contract."""

from __future__ import annotations

import json
from typing import Any

from test_oracle_contract import evaluate_test_oracle_contract


def stable(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def main() -> int:
    problems: list[str] = []

    feature = evaluate_test_oracle_contract(
        {
            "task_type": "feature",
            "acceptance_criteria": ["user can append queued task"],
            "edge_cases": ["empty description"],
            "negative_cases": [],
            "regression_cases": [],
            "no_test_reason": "",
            "implementation_started": False,
        }
    )
    if feature["status"] != "pass" or not feature["acceptance_criteria_defined_before_implementation"]:
        problems.append("feature with acceptance criteria should pass")

    missing_feature = evaluate_test_oracle_contract(
        {"task_type": "feature", "acceptance_criteria": [], "implementation_started": False}
    )
    if missing_feature["status"] != "incomplete" or "acceptance_criteria" not in missing_feature["missing"]:
        problems.append("feature without acceptance criteria must be incomplete")

    bug_started = evaluate_test_oracle_contract(
        {
            "task_type": "bugfix",
            "acceptance_criteria": ["old failure no longer occurs"],
            "regression_cases": [],
            "implementation_started": True,
        }
    )
    if bug_started["status"] != "blocked" or "regression_cases" not in bug_started["missing"]:
        problems.append("bugfix implementation started without regression case must block")

    security = evaluate_test_oracle_contract(
        {
            "task_type": "security",
            "acceptance_criteria": ["auth rejects expired token"],
            "negative_cases": [],
            "implementation_started": False,
        }
    )
    if security["status"] != "incomplete" or "negative_cases" not in security["missing"]:
        problems.append("security task must require negative cases")

    waived = evaluate_test_oracle_contract(
        {
            "task_type": "analysis",
            "acceptance_criteria": [],
            "no_test_reason": "user waived executable tests for read-only analysis",
            "implementation_started": False,
        }
    )
    if waived["status"] != "waived_by_user":
        problems.append("explicit no_test_reason must mark waived_by_user")

    if stable(feature) != stable(
        evaluate_test_oracle_contract(
            {
                "task_type": "feature",
                "acceptance_criteria": ["user can append queued task"],
                "edge_cases": ["empty description"],
                "negative_cases": [],
                "regression_cases": [],
                "no_test_reason": "",
                "implementation_started": False,
            }
        )
    ):
        problems.append("test oracle output must be stable")

    status = "PASS" if not problems else "FAIL"
    print(f"{status} test oracle contract selftest")
    print("problems:")
    print("\n".join(f"- {item}" for item in problems) if problems else "(none)")
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
