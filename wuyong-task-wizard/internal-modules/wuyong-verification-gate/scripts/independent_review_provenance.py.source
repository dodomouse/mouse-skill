#!/usr/bin/env python3
"""Normalize structured independent-review evidence."""

from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import sys
from typing import Any, Callable, Mapping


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
VERIFICATION_GATE_RUNTIME = (
    Path(__file__).resolve().parents[3]
    / "internal-runtime"
    / "foundation"
    / "assets"
    / "runtime"
    / "verification_gate_runtime.py"
)


def _load_verification_gate() -> Any:
    name = "wuyong_verification_gate_runtime"
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(name, VERIFICATION_GATE_RUNTIME)
    if spec is None or spec.loader is None:
        raise RuntimeError(
            f"cannot load canonical Verification Gate: {VERIFICATION_GATE_RUNTIME}"
        )
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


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
    scope_session_id: str = "",
    trusted_review_receipt_resolver: Callable[[str], Any] | None = None,
    trusted_task_identity_ref: str = "",
    trusted_implementer_identity_ref: str = "",
) -> dict[str, Any]:
    """Delegate to the Verification Gate's single review evaluator.

    The default path has no trusted resolver, so serialized JSON can describe a
    review but can never satisfy a user-mandated independent review.
    """

    gate = _load_verification_gate()
    return gate.evaluate_independent_review(
        {
            "independent_review_recommended": required is True,
            "independent_review_mandatory": mandatory is True,
            "independent_review_evidence": (
                dict(evidence) if isinstance(evidence, Mapping) else None
            ),
            "task_diff_sha256": str(expected_task_diff_sha256 or ""),
            "scope_session_id": str(scope_session_id or ""),
        },
        trusted_review_receipt_resolver=trusted_review_receipt_resolver,
        trusted_task_identity_ref=trusted_task_identity_ref,
        trusted_implementer_identity_ref=trusted_implementer_identity_ref,
    )
