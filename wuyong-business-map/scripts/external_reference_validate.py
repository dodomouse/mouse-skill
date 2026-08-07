#!/usr/bin/env python3
"""Validate Business Map external-source adoption through canonical linters."""

from __future__ import annotations

import argparse
import json
import re
import tempfile
from pathlib import Path
from typing import Any

from business_claim_lint import lint_claims
from business_source_lint import EVIDENCE_LEVELS, REQUIRED as SOURCE_REQUIRED, REVIEW_STATUSES, lint_sources


DECISIONS = {"metadata_only", "adopt_pattern", "reject"}
CLAIM_TYPES = {
    "concept", "workflow", "spec", "feature", "compatibility", "limitation", "comparison",
    "risk_boundary", "sales_statement", "api", "configuration", "evidence_gap", "decision", "process",
}
CLAIM_USAGE = {"draft_only", "internal", "public"}
SOURCE_STRING_FIELDS = {
    "source_id", "title", "owner_or_vendor", "source_type", "source_scope", "url", "local_path",
    "captured_at", "published_at", "version", "related_object", "language", "usage_scope",
    "evidence_level", "review_status", "fetch_status", "license_or_terms", "quote_limit", "notes",
}
CLAIM_STRING_FIELDS = {
    "claim_id", "claim_text", "claim_type", "subject", "predicate", "object", "evidence_level",
    "review_status", "allowed_usage", "notes",
}
CLAIM_BOOLEAN_FIELDS = {
    "runtime_verified", "business_verified", "hardware_verified", "public_output_allowed",
}
FORBIDDEN_ASSETS = {
    "source_code", "long_copyrighted_text", "prompt", "dashboard", "plugin_metadata",
    "installer", "third_party_template", "wrapper", "hook", "binary", "binary_asset",
    "private_data_format", "credential", "session_material",
}


def canonical_type_problems(source: dict[str, Any], claims: list[dict[str, Any]]) -> list[str]:
    problems: list[str] = []
    for field in SOURCE_STRING_FIELDS:
        if field in source and not isinstance(source[field], str):
            problems.append(f"source.{field} must be a string")
    for field in SOURCE_REQUIRED:
        if not isinstance(source.get(field), str) or not source[field].strip():
            problems.append(f"source.{field} is required")
    for index, claim in enumerate(claims):
        prefix = f"claims[{index}]"
        for field in CLAIM_STRING_FIELDS:
            if field in claim and not isinstance(claim[field], str):
                problems.append(f"{prefix}.{field} must be a string")
        for field in ("claim_id", "claim_text", "review_status"):
            if not isinstance(claim.get(field), str) or not claim[field].strip():
                problems.append(f"{prefix}.{field} is required")
        source_ids = claim.get("source_ids")
        if (
            not isinstance(source_ids, list)
            or not source_ids
            or any(not isinstance(item, str) or not item.strip() for item in source_ids)
        ):
            problems.append(f"{prefix}.source_ids must be a non-empty list of strings")
        for field in CLAIM_BOOLEAN_FIELDS:
            if field in claim and not isinstance(claim[field], bool):
                problems.append(f"{prefix}.{field} must be a boolean")
        if isinstance(claim.get("review_status"), str) and claim["review_status"] not in REVIEW_STATUSES:
            problems.append(f"{prefix}.review_status is invalid")
        if isinstance(claim.get("claim_type"), str) and claim["claim_type"] not in CLAIM_TYPES:
            problems.append(f"{prefix}.claim_type is invalid")
        if isinstance(claim.get("evidence_level"), str) and claim["evidence_level"] not in EVIDENCE_LEVELS:
            problems.append(f"{prefix}.evidence_level is invalid")
        if isinstance(claim.get("allowed_usage"), str) and claim["allowed_usage"] not in CLAIM_USAGE:
            problems.append(f"{prefix}.allowed_usage is invalid")
    return problems


def canonical_lint(source: dict[str, Any], claims: list[dict[str, Any]]) -> tuple[list[str], list[str]]:
    """Run the canonical Business Map source and claim linters on one intake."""
    with tempfile.TemporaryDirectory(prefix="wuyong-source-adoption-") as temp_dir:
        root = Path(temp_dir)
        registry_path = root / "source-registry.json"
        claims_path = root / "claims.jsonl"
        registry_path.write_text(
            json.dumps({"sources": [source]}, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        claims_path.write_text(
            "".join(json.dumps(claim, ensure_ascii=False) + "\n" for claim in claims),
            encoding="utf-8",
        )
        source_result = lint_sources(registry_path)
        claim_result = lint_claims(claims_path, registry_path)
    problems = [
        *(f"canonical source: {item}" for item in source_result.get("errors", [])),
        *(f"canonical claim: {item}" for item in claim_result.get("errors", [])),
    ]
    warnings = [
        *(f"canonical source: {item}" for item in source_result.get("warnings", [])),
        *(f"canonical claim: {item}" for item in claim_result.get("warnings", [])),
    ]
    return problems, warnings


def normalized_asset(value: str) -> str:
    return re.sub(r"[-\s/]+", "_", value.strip().casefold())


def validate(payload: Any) -> list[str]:
    if not isinstance(payload, dict):
        return ["payload must be an object"]
    problems: list[str] = []
    if payload.get("schema_version") != "wuyong-business-source-adoption/v1":
        problems.append("schema_version must be wuyong-business-source-adoption/v1")
    source = payload.get("source")
    if not isinstance(source, dict):
        return [*problems, "source must be an object"]
    claims = payload.get("claims")
    if not isinstance(claims, list):
        return [*problems, "claims must be a list"]
    canonical_warnings: list[str] = []
    if any(not isinstance(claim, dict) for claim in claims):
        problems.append("claims must contain only objects")
    else:
        type_problems = canonical_type_problems(source, claims)
        problems.extend(type_problems)
        if not type_problems:
            canonical_problems, canonical_warnings = canonical_lint(source, claims)
            problems.extend(canonical_problems)

    adoption = payload.get("adoption")
    if not isinstance(adoption, dict):
        return [*problems, "adoption must be an object"]
    decision = adoption.get("decision")
    if not isinstance(decision, str) or decision not in DECISIONS:
        problems.append("adoption.decision is invalid")
    requested_assets = adoption.get("requested_assets")
    if not isinstance(requested_assets, list):
        problems.append("adoption.requested_assets must be a list")
        requested_assets = []
    invalid_assets = [item for item in requested_assets if not isinstance(item, str) or not item.strip()]
    if invalid_assets:
        problems.append("adoption.requested_assets must contain only non-empty strings")
    normalized_assets = {
        normalized_asset(item) for item in requested_assets if isinstance(item, str) and item.strip()
    }
    forbidden = sorted(normalized_assets & FORBIDDEN_ASSETS)
    if forbidden and decision != "reject":
        problems.append(f"no-vendor policy forbids adoption of: {forbidden}")

    for field in ("target_components", "required_tests"):
        value = adoption.get(field)
        if value is not None and (
            not isinstance(value, list)
            or any(not isinstance(item, str) or not item.strip() for item in value)
        ):
            problems.append(f"adoption.{field} must be a list of non-empty strings")
    for field in ("risk", "no_vendor_notes"):
        if field in adoption and not isinstance(adoption[field], str):
            problems.append(f"adoption.{field} must be a string")

    if decision == "adopt_pattern":
        if not claims:
            problems.append("adopt_pattern requires at least one canonical claim")
        if source.get("review_status") != "reviewed" or source.get("fetch_status") == "failed":
            problems.append("failed or non-reviewed source cannot be adopted")
        if any(claim.get("review_status") == "review_required" for claim in claims if isinstance(claim, dict)):
            problems.append("review_required claim cannot support adopt_pattern")
        if canonical_warnings:
            problems.extend(f"adopt_pattern blocked by {item}" for item in canonical_warnings)
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate external source adoption")
    parser.add_argument("--input", required=True)
    parser.add_argument("--format", choices=("json",), default="json")
    args = parser.parse_args()
    payload = json.loads(Path(args.input).read_text(encoding="utf-8"))
    problems = validate(payload)
    print(json.dumps({"status": "failed" if problems else "passed", "problems": problems}, ensure_ascii=False, indent=2, sort_keys=True))
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
