#!/usr/bin/env python3
"""Deterministic gate for human ownership before publish actions."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any


MIN_OWNER_EXPLANATION_BULLETS = 3
MAX_OWNER_EXPLANATION_BULLETS = 5
EXPECTED_TOPICS = ["改了什么", "为什么", "如何验证", "风险", "回滚/下一步"]


def _as_str_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def evaluate_human_ownership(payload: dict[str, Any]) -> dict[str, Any]:
    changed_files = _as_str_list(payload.get("changed_files"))
    diff_summary = str(payload.get("diff_summary") or "").strip()
    bullets = _as_str_list(payload.get("owner_explanation_bullets"))
    owner_reviewed_diff = bool(payload.get("owner_reviewed_diff"))
    owner_reviewed_tests = bool(payload.get("owner_reviewed_tests"))
    cannot_explain_files = _as_str_list(payload.get("cannot_explain_files"))
    publish_requested = bool(payload.get("publish_requested"))

    reasons: list[str] = []
    status = "pass"

    explanation_count_ok = MIN_OWNER_EXPLANATION_BULLETS <= len(bullets) <= MAX_OWNER_EXPLANATION_BULLETS
    owner_can_explain_change = bool(diff_summary) and explanation_count_ok and not cannot_explain_files
    unknown_ai_generated_code = bool(cannot_explain_files) or not owner_can_explain_change

    if not changed_files:
        status = "needs_user_decision"
        reasons.append("changed_files is empty; publish package cannot be owned")
    if not diff_summary:
        status = "needs_user_decision" if status == "pass" else status
        reasons.append("diff_summary is required for ownership")
    if not explanation_count_ok:
        status = "blocked" if publish_requested else "needs_user_decision"
        reasons.append(
            "owner_explanation_bullets must contain 3 to 5 bullets covering: "
            + ", ".join(EXPECTED_TOPICS)
        )
    if not owner_reviewed_diff:
        status = "blocked" if publish_requested else "needs_user_decision"
        reasons.append("owner_reviewed_diff must be true before commit/push/publish")
    if not owner_reviewed_tests:
        status = "blocked" if publish_requested else "needs_user_decision"
        reasons.append("owner_reviewed_tests must be true before commit/push/publish")
    if cannot_explain_files:
        status = "blocked"
        reasons.append("cannot_explain_files is non-empty")

    if not reasons:
        reasons.append("human owner can explain change, validation, risk, and rollback/next step")

    return {
        "status": status,
        "owner_can_explain_change": owner_can_explain_change,
        "owner_reviewed_diff": owner_reviewed_diff,
        "owner_reviewed_tests": owner_reviewed_tests,
        "unknown_ai_generated_code": unknown_ai_generated_code,
        "cannot_explain_files": cannot_explain_files,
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
    parser = argparse.ArgumentParser(description="Evaluate human ownership gate JSON")
    parser.add_argument("--payload-json", default="")
    parser.add_argument("--request-json", dest="payload_json", default="")
    args = parser.parse_args(argv)
    print(json.dumps(evaluate_human_ownership(_load_payload(args)), ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
