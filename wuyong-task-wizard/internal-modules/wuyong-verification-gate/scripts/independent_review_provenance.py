#!/usr/bin/env python3
"""Normalize structured independent-review evidence."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Mapping


INDEPENDENT_REVIEW_TRIGGER_FIELDS = (
    "public_api",
    "protocol",
    "persistence_format",
    "security",
    "authentication",
    "authorization",
    "concurrency",
    "resource_lifecycle",
    "state_machine",
    "data_migration",
    "broad_cross_module_refactor",
    "release_or_merge_readiness",
    "explicit_user_request",
)


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def review_result_sha256(review_result: Mapping[str, Any]) -> str:
    return hashlib.sha256(_canonical_json(dict(review_result)).encode("utf-8")).hexdigest()


def normalize_independent_review_recommendation(
    package: Mapping[str, Any],
) -> dict[str, Any]:
    sources: list[str] = []
    if package.get("independent_review_recommended") is True:
        sources.append("independent_review_recommended")
    risk = package.get("risk_classification")
    if isinstance(risk, Mapping):
        for trigger in INDEPENDENT_REVIEW_TRIGGER_FIELDS:
            if risk.get(trigger) is True:
                sources.append(f"risk_classification.{trigger}")
    return {
        "recommended": bool(sources),
        "normalization_sources": sorted(set(sources)),
    }


def independent_review_recommended(package: Mapping[str, Any]) -> bool:
    return bool(normalize_independent_review_recommendation(package)["recommended"])


def normalize_structured_review_evidence(
    evidence: Any,
    *,
    required: bool,
    mandatory: bool,
    expected_task_diff_sha256: str = "",
) -> dict[str, Any]:
    """Validate plain structured evidence against the final task diff.

    A recommended review may fall back to self-review and targeted verification.
    A user-mandated review passes only with a fresh independent structured result.
    """

    raw = dict(evidence) if isinstance(evidence, Mapping) else {}
    status = str(raw.get("status") or "").strip().lower()
    review_mode = str(raw.get("review_mode") or raw.get("mode") or "").strip().lower()
    actual_diff = str(raw.get("task_diff_sha256") or "").strip().lower()
    expected_diff = str(expected_task_diff_sha256 or "").strip().lower()
    diff_matches = not actual_diff or not expected_diff or actual_diff == expected_diff
    fresh_pass = bool(
        status == "pass"
        and review_mode in {"fresh_independent", "independent"}
        and diff_matches
    )
    if fresh_pass:
        normalized_status = "pass"
        authority = "structured_fresh_independent_review"
    elif required and not mandatory:
        normalized_status = "self_review_fallback"
        authority = "implementer_review_and_targeted_verification"
    elif not required:
        normalized_status = "not_required"
        authority = "not_required"
    else:
        normalized_status = "inconclusive" if status else "missing"
        authority = "structured_review_evidence" if status else "missing"
    return {
        "status": normalized_status,
        "authority": authority,
        "pass_eligible": fresh_pass or not mandatory,
        "review_mode": review_mode or (
            "self_review" if normalized_status == "self_review_fallback" else ""
        ),
        "task_diff_sha256": actual_diff,
        "diff_matches": diff_matches,
        "findings": list(raw.get("findings") or [])
        if isinstance(raw.get("findings"), list)
        else [],
        "risk_note": str(raw.get("risk_note") or ""),
        "residual_risk": (
            "independent reviewer unavailable; used self-review and targeted verification"
            if normalized_status == "self_review_fallback"
            else ""
        ),
    }
