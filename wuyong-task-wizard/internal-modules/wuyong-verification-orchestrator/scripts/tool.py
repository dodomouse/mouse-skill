#!/usr/bin/env python3
"""Plan and decide Wuyong verification gates from JSON."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


FINAL_STATUSES = {"pass", "partial", "blocked", "unverified", "fail"}


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def emit(payload: dict[str, Any], code: int = 0) -> int:
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return code


def criteria_items(data: Any) -> list[Any]:
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        return data.get("criteria") or data.get("acceptance_criteria") or []
    return []


def evidence_present(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, list):
        return any(evidence_present(item) for item in value)
    if isinstance(value, dict):
        return any(evidence_present(item) for item in value.values())
    return bool(str(value).strip())


def cmd_plan(args: argparse.Namespace) -> int:
    data = read_json(Path(args.criteria))
    matrix = []
    for index, criterion in enumerate(criteria_items(data), start=1):
        text = criterion.get("criterion", criterion.get("text", "")) if isinstance(criterion, dict) else str(criterion)
        matrix.append(
            {
                "id": f"criterion-{index}",
                "criterion": text,
                "verification_method": "static-review",
                "command": "",
                "evidence": [],
                "result": "unverified",
                "reason": "planned but not yet executed",
            }
        )
    return emit({"status": "PASS", "acceptance_matrix": matrix, "completion_decision": "unverified"})


def decide(matrix_doc: dict[str, Any]) -> dict[str, Any]:
    matrix = matrix_doc.get("acceptance_matrix") or matrix_doc.get("matrix") or []
    reasons: list[str] = []
    if not matrix:
        return {"completion_decision": "unverified", "cannot_claim_done_reasons": ["missing acceptance_matrix"]}
    for item in matrix:
        result = str(item.get("result", "unverified"))
        if result not in FINAL_STATUSES:
            reasons.append(f"{item.get('id', '<criterion>')}: invalid result {result}")
        if result in {"blocked", "unverified", "partial", "fail"}:
            reasons.append(f"{item.get('id', '<criterion>')}: result is {result}")
        if result == "pass" and not evidence_present(item.get("evidence")):
            reasons.append(f"{item.get('id', '<criterion>')}: pass missing evidence")
    methods = {str(item.get("verification_method", "")) for item in matrix}
    if methods and methods <= {"smoke"}:
        reasons.append("smoke test only supports partial completion")
    changed_files = matrix_doc.get("changed_files") or []
    if changed_files and not matrix_doc.get("change_impact_review"):
        reasons.append("changed_files require change-impact-reviewer evidence")
    trace = matrix_doc.get("runtime_trace") or {}
    if not evidence_present(trace.get("verification_evidence")):
        reasons.append("runtime trace has no verification evidence")
    decision = "completed" if not reasons else ("blocked" if any("blocked" in reason for reason in reasons) else "partial")
    return {"completion_decision": decision, "cannot_claim_done_reasons": reasons}


def validate_matrix(matrix_doc: dict[str, Any]) -> list[str]:
    decision = decide(matrix_doc)
    problems: list[str] = []
    claimed = matrix_doc.get("completion_decision")
    if claimed == "completed" and decision["completion_decision"] != "completed":
        problems.extend(decision["cannot_claim_done_reasons"])
    if not matrix_doc.get("acceptance_matrix") and claimed == "completed":
        problems.append("missing acceptance_matrix cannot be completed")
    return problems


def cmd_decide(args: argparse.Namespace) -> int:
    matrix_doc = read_json(Path(args.matrix))
    decision = decide(matrix_doc)
    return emit({"status": "PASS", **decision})


def cmd_validate(args: argparse.Namespace) -> int:
    matrix_doc = read_json(Path(args.matrix))
    problems = validate_matrix(matrix_doc)
    return emit({"status": "FAIL" if problems else "PASS", "problems": problems}, 1 if problems else 0)


def main() -> int:
    parser = argparse.ArgumentParser(description="Verification orchestrator JSON tool")
    sub = parser.add_subparsers(dest="command", required=True)
    plan = sub.add_parser("plan")
    plan.add_argument("--criteria", required=True)
    plan.set_defaults(func=cmd_plan)
    decide_parser = sub.add_parser("decide")
    decide_parser.add_argument("--matrix", required=True)
    decide_parser.set_defaults(func=cmd_decide)
    validate = sub.add_parser("validate")
    validate.add_argument("--matrix", required=True)
    validate.set_defaults(func=cmd_validate)
    try:
        args = parser.parse_args()
        return int(args.func(args))
    except Exception as exc:  # noqa: BLE001 - CLI boundary.
        return emit({"status": "FAIL", "reason": f"{type(exc).__name__}: {exc}"}, 1)


if __name__ == "__main__":
    raise SystemExit(main())
