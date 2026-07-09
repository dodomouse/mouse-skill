#!/usr/bin/env python3
"""Selftest for communication artifact gate."""

from __future__ import annotations

import json
from typing import Any

from communication_artifact_gate import evaluate_communication_artifact


def stable(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def good_payload() -> dict[str, Any]:
    return {
        "artifact_type": "closeout",
        "content": "结论：完成 schema gate。证据：见 artifact manifest。风险：none known。待决定：是否发布。",
        "claim_evidence_links": ["artifacts/manifest.json"],
        "known_risks": ["none known"],
        "open_questions": ["none"],
        "next_user_decision": "是否允许发布",
        "raw_ai_generated_longform_attached": False,
    }


def main() -> int:
    problems: list[str] = []

    good = evaluate_communication_artifact(good_payload())
    if good["status"] != "pass" or good["reviewer_cost_estimate"] != "low":
        problems.append("well-shaped closeout should pass with low review cost")

    no_evidence = good_payload()
    no_evidence["claim_evidence_links"] = []
    if evaluate_communication_artifact(no_evidence)["status"] != "blocked":
        problems.append("closeout without evidence links must be blocked")

    raw_longform = good_payload()
    raw_longform["raw_ai_generated_longform_attached"] = True
    result = evaluate_communication_artifact(raw_longform)
    if result["status"] != "blocked" or "raw AI-generated longform" not in " ".join(result["reasons"]):
        problems.append("raw AI longform attached to Markdown context must be blocked")

    long_report = good_payload()
    long_report["content"] = " ".join(["summary"] * 800)
    if evaluate_communication_artifact(long_report)["status"] != "needs_compression":
        problems.append("long report should need compression rather than hard block")

    many_bullets = good_payload()
    many_bullets["content"] = "\n".join(f"- item {index}" for index in range(10))
    if evaluate_communication_artifact(many_bullets)["status"] != "needs_compression":
        problems.append("too many bullets should need compression")

    if stable(good) != stable(evaluate_communication_artifact(good_payload())):
        problems.append("communication gate output must be stable")

    status = "PASS" if not problems else "FAIL"
    print(f"{status} communication artifact gate selftest")
    print("problems:")
    print("\n".join(f"- {item}" for item in problems) if problems else "(none)")
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
