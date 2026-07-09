#!/usr/bin/env python3
"""Selftest for aiskill effectiveness metrics helper."""

from __future__ import annotations

import json
from typing import Any

from aiskill_effectiveness_metrics import evaluate_effectiveness_metrics


def stable(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def main() -> int:
    problems: list[str] = []

    empty = evaluate_effectiveness_metrics({})
    if empty["status"] != "ok" or empty["parallelism_utilization"] != 0.0 or empty["risk_flags"]:
        problems.append("empty metrics payload should return stable zero metrics")

    measured = evaluate_effectiveness_metrics(
        {
            "route_id": "large-playdown.parallel-agent-worktree",
            "started_at": "2026-05-15T00:00:00+00:00",
            "first_plan_at": "2026-05-15T00:01:00+00:00",
            "first_verified_result_at": "2026-05-15T00:05:00+00:00",
            "validation_failure_cycles": 2,
            "review_rejection_count": 1,
            "security_findings_count": 1,
            "manual_user_corrections_count": 3,
            "communication_artifact_words": 1500,
            "context_reload_count": 4,
            "worker_count_used": 2,
            "parallel_ready_task_count": 4,
        }
    )
    if measured["time_to_first_plan_seconds"] != 60.0:
        problems.append("time_to_first_plan_seconds must be computed")
    if measured["time_to_first_verified_result_seconds"] != 300.0:
        problems.append("time_to_first_verified_result_seconds must be computed")
    if measured["parallelism_utilization"] != 0.5:
        problems.append("parallelism utilization must compare worker_count_used to parallel_ready_task_count")
    for flag in (
        "repeated_validation_failures",
        "review_rework",
        "security_findings",
        "high_manual_correction_count",
        "high_review_cost_communication",
        "context_churn",
    ):
        if flag not in measured["risk_flags"]:
            problems.append(f"missing risk flag: {flag}")

    underused = evaluate_effectiveness_metrics({"worker_count_used": 1, "parallel_ready_task_count": 3})
    if "parallelism_underused" not in underused["risk_flags"]:
        problems.append("parallelism_underused risk flag should be emitted")

    if stable(empty) != stable(evaluate_effectiveness_metrics({})):
        problems.append("effectiveness metrics output must be stable")

    status = "PASS" if not problems else "FAIL"
    print(f"{status} aiskill effectiveness metrics selftest")
    print("problems:")
    print("\n".join(f"- {item}" for item in problems) if problems else "(none)")
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
