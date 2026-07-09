#!/usr/bin/env python3
"""Deterministic gate for human-reviewable communication artifacts."""

from __future__ import annotations

import argparse
import json
import re
import sys
from typing import Any


ARTIFACT_TYPES = {"status", "decision", "review-request", "handoff", "prd", "report", "closeout"}
REQUIRED_SHAPE = [
    "decision_or_status",
    "claim_evidence_links",
    "known_risks",
    "open_questions",
    "next_user_decision",
]
DEFAULT_REQUIRED_TYPES = {"status", "review-request", "handoff", "report", "closeout"}
MAX_SUMMARY_BULLETS = 7
MEDIUM_REVIEW_WORDS = 250
HIGH_REVIEW_WORDS = 700
VERY_LONG_WORDS = 1500


def _word_count(text: str) -> int:
    ascii_words = re.findall(r"[A-Za-z0-9_]+(?:[-'][A-Za-z0-9_]+)?", text)
    cjk_chars = re.findall(r"[\u4e00-\u9fff]", text)
    return len(ascii_words) + len(cjk_chars)


def _bullet_count(text: str) -> int:
    count = 0
    for line in text.splitlines():
        if re.match(r"^\s*(?:[-*+]\s+|\d+[.)]\s+)", line):
            count += 1
    return count


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def evaluate_communication_artifact(payload: dict[str, Any]) -> dict[str, Any]:
    artifact_type = str(payload.get("artifact_type") or "").strip()
    content = str(payload.get("content") or "")
    claim_evidence_links = _as_list(payload.get("claim_evidence_links"))
    known_risks = _as_list(payload.get("known_risks"))
    open_questions = _as_list(payload.get("open_questions"))
    next_user_decision = str(payload.get("next_user_decision") or "").strip()
    raw_longform = bool(payload.get("raw_ai_generated_longform_attached"))

    reasons: list[str] = []
    missing: list[str] = []
    status = "pass"
    summary_words = _word_count(content)
    bullet_count = _bullet_count(content)

    if artifact_type not in ARTIFACT_TYPES:
        status = "blocked"
        reasons.append("artifact_type is missing or unsupported")
    if not content.strip():
        status = "blocked"
        reasons.append("content is empty")
        missing.append("decision_or_status")

    requires_shape = artifact_type in DEFAULT_REQUIRED_TYPES
    if requires_shape and not claim_evidence_links:
        missing.append("claim_evidence_links")
        reasons.append("claim evidence links are required for this artifact type")
        if artifact_type in {"closeout", "report", "review-request"}:
            status = "blocked"
        elif status == "pass":
            status = "needs_compression"
    if requires_shape and not known_risks:
        missing.append("known_risks")
        reasons.append("known risks must be explicit, even when the value is 'none known'")
        if status == "pass":
            status = "needs_compression"
    if requires_shape and not open_questions:
        missing.append("open_questions")
        reasons.append("open questions must be explicit, even when the value is 'none'")
        if status == "pass":
            status = "needs_compression"
    if requires_shape and not next_user_decision:
        missing.append("next_user_decision")
        reasons.append("next user decision must be explicit")
        if status == "pass":
            status = "needs_compression"

    if summary_words > HIGH_REVIEW_WORDS and status == "pass":
        status = "needs_compression"
        reasons.append("content is too long for low-cost review")
    if summary_words > VERY_LONG_WORDS:
        if status == "pass":
            status = "needs_compression"
        reasons.append("content should be compressed before entering Markdown context")
    if bullet_count > MAX_SUMMARY_BULLETS:
        if status == "pass":
            status = "needs_compression"
        reasons.append("summary has too many bullets for quick review")
    if raw_longform:
        status = "blocked"
        reasons.append("raw AI-generated longform must not be attached to Markdown context by default")

    if summary_words > HIGH_REVIEW_WORDS or bullet_count > MAX_SUMMARY_BULLETS:
        reviewer_cost = "high"
    elif summary_words > MEDIUM_REVIEW_WORDS:
        reviewer_cost = "medium"
    else:
        reviewer_cost = "low"

    if not reasons:
        reasons.append("communication artifact shape is reviewable")

    return {
        "status": status,
        "artifact_type": artifact_type,
        "summary_word_count": summary_words,
        "max_summary_bullets": MAX_SUMMARY_BULLETS,
        "missing_required_sections": sorted(set(missing), key=REQUIRED_SHAPE.index if set(missing).issubset(REQUIRED_SHAPE) else None),
        "reviewer_cost_estimate": reviewer_cost,
        "required_shape": list(REQUIRED_SHAPE),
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
    parser = argparse.ArgumentParser(description="Evaluate communication artifact gate JSON")
    parser.add_argument("--payload-json", default="")
    parser.add_argument("--request-json", dest="payload_json", default="")
    args = parser.parse_args(argv)
    print(json.dumps(evaluate_communication_artifact(_load_payload(args)), ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
