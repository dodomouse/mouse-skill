#!/usr/bin/env python3
"""Compare strong-model baseline/treatment observations without inventing measurements."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


REQUIRED_METRICS = (
    "success",
    "rework_count",
    "verification_quality",
    "false_positive_trigger",
    "missed_trigger",
    "tool_calls",
    "context_cost",
    "deterministic_risk_interceptions",
)


def stable_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def evaluate(payload: dict[str, Any]) -> dict[str, Any]:
    status = payload.get("measurement_status", "not_measured")
    if status in {"not_measured", "unknown"}:
        if "baseline" in payload or "treatment" in payload:
            return {"status": "failed", "errors": ["unmeasured evaluation must not include run metrics"]}
        return {"status": status, "capability": payload.get("capability", ""), "delta": None, "evidence": []}
    if status != "measured":
        return {"status": "failed", "errors": ["invalid measurement_status"]}
    baseline = payload.get("baseline")
    treatment = payload.get("treatment")
    if not isinstance(baseline, dict) or not isinstance(treatment, dict):
        return {"status": "failed", "errors": ["measured evaluation requires baseline and treatment"]}
    missing = [f"{side}.{key}" for side, run in (("baseline", baseline), ("treatment", treatment)) for key in REQUIRED_METRICS if key not in run]
    if missing:
        return {"status": "failed", "errors": ["missing metrics: " + ", ".join(missing)]}
    if baseline.get("model") != treatment.get("model") or not baseline.get("model"):
        return {"status": "failed", "errors": ["baseline and treatment must use the same named strong model"]}
    numeric = ("rework_count", "tool_calls", "context_cost", "deterministic_risk_interceptions")
    delta = {key: treatment[key] - baseline[key] for key in numeric}
    delta.update({
        "success_changed": treatment["success"] != baseline["success"],
        "verification_quality_changed": treatment["verification_quality"] != baseline["verification_quality"],
        "false_positive_trigger_changed": treatment["false_positive_trigger"] != baseline["false_positive_trigger"],
        "missed_trigger_changed": treatment["missed_trigger"] != baseline["missed_trigger"],
    })
    return {"status": "measured", "capability": payload.get("capability", ""), "model": baseline["model"], "delta": delta, "evidence": payload.get("evidence", [])}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True)
    args = parser.parse_args()
    result = evaluate(json.loads(Path(args.input).read_text(encoding="utf-8")))
    print(stable_json(result), end="")
    return 0 if result["status"] != "failed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
