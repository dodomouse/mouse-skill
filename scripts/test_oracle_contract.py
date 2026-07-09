#!/usr/bin/env python3
"""Deterministic test oracle contract gate."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any


TASK_TYPES = {"bugfix", "feature", "refactor", "security", "migration", "analysis"}
NEGATIVE_REQUIRED_TASK_TYPES = {"security", "migration"}
NEGATIVE_REQUIRED_HINTS = {"auth", "authorization", "parser", "security"}


def _as_str_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def evaluate_test_oracle_contract(payload: dict[str, Any]) -> dict[str, Any]:
    task_type = str(payload.get("task_type") or "").strip().lower()
    acceptance_criteria = _as_str_list(payload.get("acceptance_criteria"))
    edge_cases = _as_str_list(payload.get("edge_cases"))
    negative_cases = _as_str_list(payload.get("negative_cases"))
    regression_cases = _as_str_list(payload.get("regression_cases"))
    no_test_reason = str(payload.get("no_test_reason") or "").strip()
    implementation_started = bool(payload.get("implementation_started"))

    missing: list[str] = []
    reasons: list[str] = []
    status = "pass"

    if task_type not in TASK_TYPES:
        status = "blocked"
        missing.append("task_type")
        reasons.append("task_type is missing or unsupported")

    if task_type in {"bugfix", "feature", "security", "migration"} and not acceptance_criteria:
        missing.append("acceptance_criteria")
        reasons.append("acceptance criteria are required")
    if task_type == "bugfix" and not regression_cases:
        missing.append("regression_cases")
        reasons.append("bugfix requires at least one regression case")
    hint_text = " ".join([task_type, *acceptance_criteria]).lower()
    negative_required = task_type in NEGATIVE_REQUIRED_TASK_TYPES or any(hint in hint_text for hint in NEGATIVE_REQUIRED_HINTS)
    if negative_required and not negative_cases:
        missing.append("negative_cases")
        reasons.append("security/auth/parser/migration work requires negative cases")

    if no_test_reason:
        status = "waived_by_user"
        reasons.append("test oracle is waived by user-provided no_test_reason; final completion must disclose waived scope")
    elif missing and implementation_started:
        status = "blocked"
        reasons.append("implementation started before oracle contract was complete")
    elif missing and status == "pass":
        status = "incomplete"
        reasons.append("oracle contract is incomplete")

    if not reasons:
        reasons.append("test oracle contract is defined before implementation")

    return {
        "status": status,
        "acceptance_criteria_defined_before_implementation": bool(acceptance_criteria) and not (implementation_started and missing),
        "edge_cases_count": len(edge_cases),
        "negative_cases_count": len(negative_cases),
        "regression_cases_count": len(regression_cases),
        "missing": sorted(set(missing)),
        "reasons": reasons,
    }


def _load_payload(args: argparse.Namespace) -> dict[str, Any]:
    if args.payload_json:
        data = json.loads(args.payload_json)
    else:
        data = json.load(sys.stdin)
    if not isinstance(data, dict):
        raise ValueError("payload must be a JSON object")
    return data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate test oracle contract JSON")
    parser.add_argument("--payload-json", default="")
    parser.add_argument("--request-json", dest="payload_json", default="")
    args = parser.parse_args(argv)
    print(json.dumps(evaluate_test_oracle_contract(_load_payload(args)), ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
