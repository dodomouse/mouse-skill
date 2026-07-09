#!/usr/bin/env python3
"""Lightweight effectiveness metrics helper for aiskill runs."""

from __future__ import annotations

import argparse
from datetime import datetime
import json
import sys
from typing import Any


def _parse_time(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def _seconds_between(start: datetime | None, end: datetime | None) -> float | None:
    if start is None or end is None:
        return None
    return max(0.0, (end - start).total_seconds())


def _int(payload: dict[str, Any], key: str) -> int:
    try:
        return int(payload.get(key) or 0)
    except (TypeError, ValueError):
        return 0


def evaluate_effectiveness_metrics(payload: dict[str, Any]) -> dict[str, Any]:
    started_at = _parse_time(payload.get("started_at"))
    first_plan_at = _parse_time(payload.get("first_plan_at"))
    first_verified_result_at = _parse_time(payload.get("first_verified_result_at"))
    worker_count = _int(payload, "worker_count_used")
    parallel_ready = _int(payload, "parallel_ready_task_count")
    validation_cycles = _int(payload, "validation_failure_cycles")
    review_rejections = _int(payload, "review_rejection_count")
    security_findings = _int(payload, "security_findings_count")
    manual_corrections = _int(payload, "manual_user_corrections_count")
    communication_words = _int(payload, "communication_artifact_words")
    context_reloads = _int(payload, "context_reload_count")

    parallelism = 0.0
    if parallel_ready > 0:
        parallelism = round(min(worker_count, parallel_ready) / parallel_ready, 3)

    risk_flags: list[str] = []
    if validation_cycles > 1:
        risk_flags.append("repeated_validation_failures")
    if review_rejections:
        risk_flags.append("review_rework")
    if security_findings:
        risk_flags.append("security_findings")
    if manual_corrections > 2:
        risk_flags.append("high_manual_correction_count")
    if communication_words > 1200:
        risk_flags.append("high_review_cost_communication")
    if context_reloads > 3:
        risk_flags.append("context_churn")
    if parallel_ready > 1 and worker_count <= 1:
        risk_flags.append("parallelism_underused")

    return {
        "status": "ok",
        "time_to_first_plan_seconds": _seconds_between(started_at, first_plan_at),
        "time_to_first_verified_result_seconds": _seconds_between(started_at, first_verified_result_at),
        "validation_failure_cycles": validation_cycles,
        "review_rejection_count": review_rejections,
        "security_findings_count": security_findings,
        "manual_user_corrections_count": manual_corrections,
        "communication_artifact_words": communication_words,
        "context_reload_count": context_reloads,
        "worker_count_used": worker_count,
        "parallelism_utilization": parallelism,
        "risk_flags": risk_flags,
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
    parser = argparse.ArgumentParser(description="Evaluate aiskill effectiveness metrics JSON")
    parser.add_argument("--payload-json", default="")
    parser.add_argument("--request-json", dest="payload_json", default="")
    args = parser.parse_args(argv)
    print(json.dumps(evaluate_effectiveness_metrics(_load_payload(args)), ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
