#!/usr/bin/env python3
"""Lightweight orchestration facade for Business Map knowledge lifecycle operations."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from _business_kb_common import JsonArgumentParser, print_result, stable_json
from business_context_projection import ProjectionError, check as check_context, generate as generate_context
from business_kb_bootstrap import bootstrap_business_kb, mark_explicit_full_build
from business_kb_validate import validate_kb
from business_knowledge_lifecycle import (
    PACK_SCHEMA,
    LifecycleError,
    _admission_writer_lock,
    _load_state,
    coverage,
    digest,
    maintain,
    project_pages,
    promote,
    validate_lifecycle,
)


def load_pack(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise LifecycleError("candidate pack must be a JSON object")
    return data


def compose_accumulation_status(
    implementation_status: str,
    verification_status: str,
    code_map_sync_status: str,
    business_map_sync_status: str,
) -> dict[str, str]:
    """Compose the Wizard report status without hiding map-sync failures."""
    implementation = str(implementation_status)
    verification = str(verification_status)
    code_map = str(code_map_sync_status)
    business_map = str(business_map_sync_status)
    if implementation != "pass":
        overall = implementation
    elif verification != "pass":
        overall = verification
    elif code_map in {"failed", "blocked", "partial"} or business_map in {"failed", "blocked", "partial"}:
        overall = "partial"
    else:
        overall = "pass"
    return {
        "implementation_status": implementation,
        "verification_status": verification,
        "code_map_sync_status": code_map,
        "business_map_sync_status": business_map,
        "overall_status": overall,
    }


def finalize_explicit_build_if_successful(
    kb_root: Path,
    bootstrap: dict[str, Any],
    admission: dict[str, Any],
    projection: dict[str, Any],
    validation: dict[str, Any],
) -> bool:
    """Set the historical BUILD marker only after the full lifecycle succeeds."""
    successful = (
        admission.get("execution_status") == "passed"
        and projection.get("status") == "passed"
        and validation.get("status") in {"passed", "partial"}
    )
    if not successful:
        return False
    mark_explicit_full_build(kb_root)
    bootstrap["explicit_full_build"] = True
    bootstrap["explicit_full_build_completed"] = True
    bootstrap["initialization_mode"] = "explicit_build"
    return True


def business_knowledge_candidate(root: Path, *, pack_id: str | None = None) -> dict[str, Any]:
    proposals_path = root / "reports/business-map-adoption-proposals.jsonl"
    sources_path = root / "data/sources.jsonl"
    if not proposals_path.is_file() or not sources_path.is_file():
        raise LifecycleError("Business Knowledge output lacks proposals or source data")
    proposals = [json.loads(line) for line in proposals_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    source_rows = [json.loads(line) for line in sources_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    used = sorted({str(item) for row in proposals for item in row.get("source_refs", [])})
    source_by = {str(row.get("source_id")): row for row in source_rows}
    sources = []
    for source_id in used:
        source = source_by.get(source_id)
        if source is None:
            raise LifecycleError(f"Business Knowledge proposal references unknown source {source_id}")
        source_record = {
            "source_id": source_id,
            "title": source.get("title") or source_id,
            "source_type": source.get("source_type") or "article",
            "source_scope": source.get("source_scope") or "public",
            "usage_scope": source.get("usage_scope") or "reference_only",
            "evidence_level": source.get("evidence_level") or "secondary",
            "review_status": source.get("review_status") or "review_required",
            "fetch_status": source.get("fetch_status") or "fetched",
        }
        if source.get("url"):
            source_record["url"] = source["url"]
        if source.get("content_digest"):
            source_record["content_digest"] = source["content_digest"]
        sources.append(source_record)
    claims = []
    for proposal in sorted(proposals, key=lambda row: str(row.get("proposal_id"))):
        claims.append({
            "claim_id": str(proposal.get("proposal_id")),
            "claim_text": str(proposal.get("proposed_claim") or ""),
            "claim_type": str(proposal.get("proposal_type") or "concept"),
            "subject": str(proposal.get("business_map_node_id") or ""),
            "predicate": "external_research_candidate",
            "object": str(proposal.get("proposed_claim") or ""),
            "source_ids": sorted(str(item) for item in proposal.get("source_refs", [])),
            "review_status": "review_required",
            "business_verified": False,
            "proposal_reason": proposal.get("reason"),
        })
    material = {"proposals": proposals, "sources": [source_by[item] for item in used]}
    source_identities = {str(row.get("source_business_map_identity") or "").strip() for row in proposals}
    source_identities.discard("")
    if len(source_identities) != 1:
        raise LifecycleError("Business Knowledge proposals require one consistent source Business Map identity")
    source_identity = next(iter(source_identities))
    return {
        "candidate_pack_id": pack_id or "BKC-" + digest(material).split(":", 1)[1][:16],
        "schema_version": PACK_SCHEMA,
        "producer": "wuyong-business-knowledge/adoption-proposals",
        "created_at": next((str(row.get("created_at")) for row in [*proposals, *source_rows] if row.get("created_at")), "1970-01-01T00:00:00Z"),
        "scope": {"business_knowledge_root": str(root)},
        "target_binding": {"target_mode": "bound", "target_kb_identity": source_identity},
        "source_business_map_identity": source_identity,
        "source_digest": digest(sources),
        "origin": "business_knowledge",
        "sources": sources,
        "claims": claims,
        "entity_candidates": [],
        "relationship_candidates": [],
        "verification_gap_candidates": [],
        "conflict_candidates": [],
        "proposed_actions": [{"record_type": "claim", "action": "defer", "target": row.get("proposal_id")} for row in proposals],
    }


def project(kb_root: Path) -> dict[str, Any]:
    state = _load_state(kb_root)
    with _admission_writer_lock(state, "PROJECT", operation="PROJECT"):
        pages = project_pages(kb_root)
        cov = coverage(kb_root)
        context = generate_context(kb_root)
        checked = check_context(kb_root)
    projection_statuses = {pages.get("status"), context.get("status"), checked.get("status")}
    return {
        "status": "passed" if projection_statuses == {"passed"} else "failed",
        "operation": "PROJECT",
        "context": context,
        "coverage_projection": str(kb_root / "index/knowledge-coverage.json"),
        "coverage": cov,
        "knowledge_pages": pages,
        "projection_check": checked,
    }


def validate(kb_root: Path) -> dict[str, Any]:
    canonical = validate_kb(kb_root)
    lifecycle = validate_lifecycle(kb_root)
    try:
        context = check_context(kb_root)
    except ProjectionError as exc:
        context = {"status": "failed", "errors": [str(exc)], "reason": "projection_source_invalid"}
    statuses = {canonical.get("status"), lifecycle.get("status"), context.get("status")}
    status = "failed" if "failed" in statuses or "blocked" in statuses else ("partial" if "partial" in statuses else "passed")
    return {"status": status, "operation": "VALIDATE", "canonical": canonical, "lifecycle": lifecycle, "projection": context}


def status(kb_root: Path) -> dict[str, Any]:
    state = _load_state(kb_root)
    conflict_rows = []
    if state["paths"]["conflicts"].exists():
        from _business_kb_common import extract_json_from_markdown
        conflict_rows, conflict_errors = extract_json_from_markdown(state["paths"]["conflicts"])
        if conflict_errors:
            raise LifecycleError("invalid canonical Conflict Registry: " + "; ".join(conflict_errors))
    stale = sum(1 for group in (state["sources"], state["claims"], state["nodes"], state["edges"]) for row in group if row.get("knowledge_freshness") in {"changed", "stale", "unavailable", "superseded"} or row.get("knowledge_status") == "stale")
    try:
        projection = check_context(kb_root)
    except ProjectionError as exc:
        projection = {"status": "failed", "reason": "canonical_source_stale", "errors": [str(exc)]}
    cov = coverage(kb_root, write=False)
    return {
        "status": "passed",
        "operation": "STATUS",
        "knowledge_root": str(kb_root.resolve()),
        "source_count": len(state["sources"]),
        "claim_count": len(state["claims"]),
        "entity_count": len(state["nodes"]),
        "relationship_count": len(state["edges"]),
        "gap_count": sum(1 for row in state["gaps"] if row.get("status") != "closed"),
        "conflict_count": sum(1 for row in conflict_rows if row.get("status") != "closed"),
        "stale_count": stale,
        "projection_freshness": "current" if projection.get("status") == "passed" else "stale",
        "projection": projection,
        "coverage": cov,
    }


def _parser() -> argparse.ArgumentParser:
    parser = JsonArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="operation", required=True)
    for name in ("status", "project", "validate"):
        current = sub.add_parser(name)
        current.add_argument("--kb-root", required=True, type=Path)
        current.add_argument("--format", choices=("json",), default="json")
    promote_parser = sub.add_parser("promote")
    promote_parser.add_argument("--kb-root", required=True, type=Path)
    promote_input = promote_parser.add_mutually_exclusive_group(required=True)
    promote_input.add_argument("--candidate-pack", type=Path)
    promote_input.add_argument("--business-knowledge-root", type=Path)
    promote_parser.add_argument("--write-candidate-pack", type=Path)
    promote_parser.add_argument("--format", choices=("json",), default="json")
    maintain_parser = sub.add_parser("maintain")
    maintain_parser.add_argument("--kb-root", required=True, type=Path)
    maintain_parser.add_argument("--source-state", required=True, type=Path)
    maintain_parser.add_argument("--format", choices=("json",), default="json")
    build = sub.add_parser("build")
    build.add_argument("--repository-root", required=True, type=Path)
    build.add_argument("--kb-root", type=Path)
    build.add_argument("--candidate-pack", required=True, type=Path)
    build.add_argument("--format", choices=("json",), default="json")
    return parser


def main(argv: Iterable[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.operation == "build":
            boot = bootstrap_business_kb(args.repository_root, args.kb_root)
            root = Path(str(boot["target_kb_root"]))
            admitted = promote(root, load_pack(args.candidate_pack))
            projected = project(root)
            checked = validate(root)
            finalize_explicit_build_if_successful(root, boot, admitted, projected, checked)
            cov = projected["coverage"]
            partial = admitted.get("knowledge_status") != "current" or cov.get("aggregate", {}).get("missing_dimension_count", 0) > 0 or bool(cov.get("scope_gaps"))
            result = {"status": checked["status"], "execution_status": "passed" if checked["status"] in {"passed", "partial"} else "failed", "knowledge_status": "partial" if partial else "current", "operation": "BUILD", "structure_built": True, "canonical_admitted": admitted.get("execution_status") == "passed", "candidate_schema_version": admitted.get("candidate_schema_version"), "admitted_schema_version": admitted.get("admitted_schema_version"), "legacy_migration_applied": admitted.get("legacy_migration_applied", False), "coverage_state": cov.get("aggregate", {}), "review_required_count": admitted.get("decision_counts", {}).get("REVIEW_REQUIRED", 0), "conflict_count": admitted.get("decision_counts", {}).get("CONFLICT", 0), "gap_count": checked.get("lifecycle", {}).get("counts", {}).get("gaps", 0), "bootstrap": boot, "admission": admitted, "projection": projected, "validation": checked}
        elif args.operation == "promote":
            pack = load_pack(args.candidate_pack) if args.candidate_pack else business_knowledge_candidate(args.business_knowledge_root)
            if args.write_candidate_pack:
                args.write_candidate_pack.parent.mkdir(parents=True, exist_ok=True)
                args.write_candidate_pack.write_text(stable_json(pack), encoding="utf-8")
            result = promote(args.kb_root, pack)
        elif args.operation == "maintain":
            result = maintain(args.kb_root, json.loads(args.source_state.read_text(encoding="utf-8")))
        elif args.operation == "project":
            result = project(args.kb_root)
        elif args.operation == "validate":
            result = validate(args.kb_root)
        else:
            result = status(args.kb_root)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        result = {"status": "blocked", "operation": args.operation.upper(), "errors": [str(exc)]}
    return print_result(result)


if __name__ == "__main__":
    raise SystemExit(main())
