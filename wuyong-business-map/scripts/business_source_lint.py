#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path
from typing import Any

from _business_kb_common import JsonArgumentParser, print_result, sources_from_registry, status_from_errors

SOURCE_TYPES = {
    "official_webpage", "datasheet", "manual", "whitepaper", "standard", "article",
    "internal_doc", "code_analysis", "runtime_log", "test_report", "meeting_note",
    "customer_feedback", "training_material", "user_input", "unknown",
}
SOURCE_SCOPES = {"public", "internal", "restricted"}
USAGE_SCOPES = {"public_output_allowed", "internal_only", "reference_only", "do_not_quote"}
EVIDENCE_LEVELS = {
    "official", "official_public_page", "official_public_marketing", "primary",
    "secondary", "internal_claim", "static_code_evidence", "runtime_verified",
    "business_verified", "hardware_verified", "unknown",
}
REVIEW_STATUSES = {"draft", "review_required", "reviewed", "deprecated", "conflict"}
FETCH_STATUSES = {"fetched", "partial", "failed", "local_read", "manual_input", "unknown"}
REQUIRED = ["source_id", "title", "source_type", "source_scope", "usage_scope", "evidence_level", "review_status", "fetch_status"]


def lint_sources(path: Path) -> dict[str, Any]:
    sources, parse_errors = sources_from_registry(path)
    errors = list(parse_errors)
    warnings: list[str] = []
    urls: dict[str, str] = {}
    local_paths: dict[str, str] = {}
    ids: set[str] = set()
    for source in sources:
        source_id = str(source.get("source_id") or "")
        if not source_id:
            errors.append("source missing source_id")
            continue
        if source_id in ids:
            errors.append(f"duplicate source_id: {source_id}")
        ids.add(source_id)
        for field in REQUIRED:
            if source.get(field) in (None, ""):
                errors.append(f"{source_id}: missing required field {field}")
        if source.get("source_type") not in SOURCE_TYPES:
            errors.append(f"{source_id}: invalid source_type {source.get('source_type')!r}")
        if source.get("source_scope") not in SOURCE_SCOPES:
            errors.append(f"{source_id}: invalid source_scope {source.get('source_scope')!r}")
        if source.get("usage_scope") not in USAGE_SCOPES:
            errors.append(f"{source_id}: invalid usage_scope {source.get('usage_scope')!r}")
        if source.get("evidence_level") not in EVIDENCE_LEVELS:
            errors.append(f"{source_id}: invalid evidence_level {source.get('evidence_level')!r}")
        if source.get("review_status") not in REVIEW_STATUSES:
            errors.append(f"{source_id}: invalid review_status {source.get('review_status')!r}")
        if source.get("fetch_status") not in FETCH_STATUSES:
            errors.append(f"{source_id}: invalid fetch_status {source.get('fetch_status')!r}")
        if source.get("fetch_status") in {"failed", "partial"}:
            warnings.append(f"{source_id}: fetch_status is {source.get('fetch_status')}")
        url = str(source.get("url") or "")
        if url:
            if url in urls:
                errors.append(f"duplicate source url: {url} ({urls[url]}, {source_id})")
            urls[url] = source_id
        local_path = str(source.get("local_path") or "")
        if local_path:
            if local_path in local_paths:
                errors.append(f"duplicate source local_path: {local_path} ({local_paths[local_path]}, {source_id})")
            local_paths[local_path] = source_id
        if source.get("source_type") == "code_analysis" and source.get("usage_scope") != "internal_only":
            errors.append(f"{source_id}: code_analysis source must be internal_only")
        if source.get("source_scope") == "restricted" and source.get("usage_scope") == "public_output_allowed":
            errors.append(f"{source_id}: restricted source cannot be public_output_allowed")
    return {
        "status": status_from_errors(errors, warnings),
        "errors": errors,
        "warnings": warnings,
        "source_count": len(sources),
        "source_ids": sorted(ids),
    }


def main() -> int:
    parser = JsonArgumentParser(description="Lint a business KB source registry")
    parser.add_argument("--source-registry", required=True)
    parser.add_argument("--format", choices=("json",), default="json")
    args = parser.parse_args()
    return print_result(lint_sources(Path(args.source_registry)))


if __name__ == "__main__":
    raise SystemExit(main())
