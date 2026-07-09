#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path
from typing import Any

from _business_kb_common import JsonArgumentParser, load_jsonl, print_result, sources_from_registry, status_from_errors


def lint_claims(claims_path: Path, source_registry: Path) -> dict[str, Any]:
    claims, claim_errors = load_jsonl(claims_path)
    sources, source_errors = sources_from_registry(source_registry)
    errors = claim_errors + source_errors
    warnings: list[str] = []
    source_by_id = {str(source.get("source_id")): source for source in sources if source.get("source_id")}
    claim_ids: set[str] = set()
    for claim in claims:
        claim_id = str(claim.get("claim_id") or "")
        if not claim_id:
            errors.append("claim missing claim_id")
            continue
        if claim_id in claim_ids:
            errors.append(f"duplicate claim_id: {claim_id}")
        claim_ids.add(claim_id)
        source_ids = claim.get("source_ids")
        if not isinstance(source_ids, list) or not source_ids:
            errors.append(f"{claim_id}: source_ids must be non-empty")
            source_ids = []
        if claim.get("claim_type") in {"spec", "compatibility", "configuration"} and not source_ids:
            errors.append(f"{claim_id}: parameter/configuration claim must have source_id")
        for source_id in source_ids:
            source = source_by_id.get(str(source_id))
            if source is None:
                errors.append(f"{claim_id}: unknown source_id {source_id}")
                continue
            if source.get("fetch_status") == "failed":
                errors.append(f"{claim_id}: failed source {source_id} cannot support claim")
            if source.get("fetch_status") == "partial" and claim.get("review_status") != "review_required":
                errors.append(f"{claim_id}: partial source {source_id} requires review_required")
            if source.get("evidence_level") == "static_code_evidence" and claim.get("runtime_verified") is True:
                errors.append(f"{claim_id}: static_code_evidence cannot be runtime_verified")
            if source.get("usage_scope") == "internal_only" and claim.get("public_output_allowed") is True:
                errors.append(f"{claim_id}: internal_only source {source_id} cannot support public output")
            if source.get("source_scope") == "restricted" and claim.get("public_output_allowed") is True:
                errors.append(f"{claim_id}: restricted source {source_id} cannot support public output")
        if claim.get("review_status") == "review_required":
            warnings.append(f"{claim_id}: review_required")
    return {
        "status": status_from_errors(errors, warnings),
        "errors": errors,
        "warnings": warnings,
        "claim_count": len(claims),
        "claim_ids": sorted(claim_ids),
    }


def main() -> int:
    parser = JsonArgumentParser(description="Lint a business KB claim map")
    parser.add_argument("--claims", required=True)
    parser.add_argument("--source-registry", required=True)
    parser.add_argument("--format", choices=("json",), default="json")
    args = parser.parse_args()
    return print_result(lint_claims(Path(args.claims), Path(args.source_registry)))


if __name__ == "__main__":
    raise SystemExit(main())
