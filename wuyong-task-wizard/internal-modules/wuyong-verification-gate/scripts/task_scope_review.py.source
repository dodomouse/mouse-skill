#!/usr/bin/env python3
"""Review the final Git diff against the task goal and true scope boundaries.

This helper is deliberately post-execution.  The mode-bound workspace diff is authoritative;
initial file guesses, caller claims, file counts, and pre-write mapping are diagnostic
inputs only.  Completion is blocked only for a repository-boundary/no-touch breach or
an actual change that cannot be related to the requested work.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Mapping


ALLOWED_CLASSIFICATIONS = {
    "requested_change",
    "required_support",
    "test_or_verification_support",
    "generated_or_tool_output",
    "unrelated_change",
}
BLOCKING_SCOPE_REASONS = {
    "no_touch_violation",
    "repository_boundary_violation",
    "outside_repository",
    "unrelated_change",
}


def stable_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def as_dict(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, Mapping) else {}


def string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return list(dict.fromkeys(item for item in value if isinstance(item, str) and item))


def object_list(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [dict(item) for item in value if isinstance(item, Mapping)]


def finding_id(rule_id: str, files: list[str], evidence: list[str]) -> str:
    digest = hashlib.sha256(
        stable_json({"rule": rule_id, "files": sorted(files), "evidence": evidence}).encode(
            "utf-8"
        )
    ).hexdigest()[:16]
    return f"{rule_id}-{digest}"


def make_finding(
    rule_id: str,
    severity: str,
    message: str,
    *,
    files: list[str] | None = None,
    evidence: list[str] | None = None,
) -> dict[str, Any]:
    normalized_files = string_list(files or [])
    normalized_evidence = string_list(evidence or [])
    return {
        "finding_id": finding_id(rule_id, normalized_files, normalized_evidence),
        "rule_id": rule_id,
        "severity": severity,
        "message": message,
        "files": normalized_files,
        "evidence": normalized_evidence,
    }


def source_status(payload: Mapping[str, Any]) -> dict[str, str]:
    return {
        "task_contract": (
            "provided" if isinstance(payload.get("task_contract"), Mapping) else "not_provided"
        ),
        "scope_audit": (
            "provided" if isinstance(payload.get("scope_audit"), Mapping) else "not_provided"
        ),
        "verification_audit": (
            "provided"
            if isinstance(payload.get("verification_audit"), Mapping)
            else "not_provided"
        ),
        "semantic_diff_evidence": (
            "provided"
            if isinstance(payload.get("semantic_diff_evidence"), Mapping)
            else "not_provided"
        ),
        "global_review_result": (
            "provided"
            if isinstance(payload.get("global_review_result"), Mapping)
            else "not_provided"
        ),
    }


def normalized_global_review_status(value: Any) -> str:
    review = as_dict(value)
    raw = str(review.get("status") or review.get("conclusion") or "").strip().lower()
    if raw in {"pass", "passed", "approve", "approved", "clean"}:
        return "pass"
    if raw in {"fail", "failed", "reject", "rejected", "block", "blocked"}:
        return "fail"
    if raw in {"waived", "waived_by_user"}:
        return "waived"
    return "not_provided" if not raw else "inconclusive"


def normalize_semantic_hunks(value: Any) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for raw in object_list(value):
        result.append(
            {
                "file": str(raw.get("file") or ""),
                "hunk_id": str(raw.get("hunk_id") or ""),
                "hunk_sha256": str(raw.get("hunk_sha256") or ""),
                "marker": str(raw.get("marker") or "unknown"),
                "acceptance_id": str(raw.get("acceptance_id") or ""),
                "summary": str(raw.get("summary") or ""),
                "tags": string_list(raw.get("tags")),
                "review_source": str(raw.get("review_source") or ""),
                "out_of_scope_reference": str(
                    raw.get("out_of_scope_reference") or ""
                ),
            }
        )
    return result


def _actual_changed_files(scope_audit: Mapping[str, Any]) -> list[str]:
    """Return only the canonical Scope projection of the authoritative Git diff.

    Semantic evidence and caller claims may describe a diff, but neither can replace
    the Scope runtime's Git endpoints.  Falling back to those serialized fields would
    let an untrusted caller manufacture both the file list and its classification.
    """

    return string_list(scope_audit.get("actual_changed_files"))


def _change_scope_map(
    actual_files: list[str], scope_audit: Mapping[str, Any]
) -> list[dict[str, Any]]:
    # Canonical Scope rows live in change_scope_map and use `reason` as the
    # classification value. Legacy file_results are diagnostic-only input.
    supplied = {
        str(item.get("file") or ""): dict(item)
        for item in object_list(scope_audit.get("change_scope_map"))
        if str(item.get("file") or "")
    }
    result: list[dict[str, Any]] = []
    for path in actual_files:
        supplied_item = supplied.get(path, {})
        classification = str(
            supplied_item.get("classification")
            or supplied_item.get("reason")
        )
        if classification not in ALLOWED_CLASSIFICATIONS:
            classification = "unrelated_change"
            supplied_item = {}
        result.append(
            {
                "file": path,
                "classification": classification,
                "acceptance_ids": string_list(supplied_item.get("acceptance_ids")),
                "reason": str(
                    supplied_item.get("rationale")
                    or supplied_item.get("reason")
                    or "canonical Scope change_scope_map is missing or invalid for this Git-diff file"
                ),
                "mapping_source": (
                    "scope_audit"
                    if supplied_item
                    else "canonical_scope_map_missing"
                ),
            }
        )
    return result


def _blocking_files(scope_audit: Mapping[str, Any]) -> tuple[list[str], list[str]]:
    no_touch = string_list(scope_audit.get("no_touch_files"))
    boundary = string_list(scope_audit.get("repository_boundary_files"))
    for item in object_list(scope_audit.get("change_scope_map")):
        path = str(item.get("file") or "")
        reason = str(item.get("reason") or item.get("classification") or "").strip()
        if reason == "no_touch_violation" and path:
            no_touch.append(path)
        if reason in {"repository_boundary_violation", "outside_repository"} and path:
            boundary.append(path)
    return list(dict.fromkeys(no_touch)), list(dict.fromkeys(boundary))


def review_task_scope(
    payload: Mapping[str, Any], *, fixture_id: str = ""
) -> dict[str, Any]:
    task_contract = as_dict(payload.get("task_contract"))
    scope_audit = as_dict(payload.get("scope_audit"))
    verification_audit = as_dict(payload.get("verification_audit"))
    evidence = as_dict(payload.get("semantic_diff_evidence"))
    semantic_hunks = normalize_semantic_hunks(payload.get("semantic_hunks"))
    actual_files = _actual_changed_files(scope_audit)
    semantic_changed_files = string_list(evidence.get("changed_files"))
    canonical_actual_provided = isinstance(
        scope_audit.get("actual_changed_files"), list
    )
    canonical_map_provided = isinstance(scope_audit.get("change_scope_map"), list)
    canonical_status = str(scope_audit.get("status") or "").strip().lower()
    canonical_scope_provided = (
        canonical_actual_provided
        and canonical_map_provided
        and canonical_status in {"in_scope", "blocked"}
    )
    caller_claim = string_list(
        task_contract.get("claimed_changed_files")
        or scope_audit.get("claimed_changed_files")
    )
    change_scope_map = _change_scope_map(actual_files, scope_audit)
    unrelated = [
        item["file"]
        for item in change_scope_map
        if item["classification"] == "unrelated_change"
    ]
    no_touch, boundary = _blocking_files(scope_audit)

    findings: list[dict[str, Any]] = []
    if not canonical_scope_provided:
        findings.append(
            make_finding(
                "canonical_scope_audit_missing",
                "blocking",
                "Canonical Scope status, Git-diff file list, or change map is missing or invalid.",
                files=semantic_changed_files,
                evidence=[
                    "scope_audit.status",
                    "scope_audit.actual_changed_files",
                    "scope_audit.change_scope_map",
                ],
            )
        )
    if no_touch:
        findings.append(
            make_finding(
                "no_touch_violation",
                "blocking",
                "Final Git diff touches an explicit no-touch boundary.",
                files=no_touch,
                evidence=["scope_audit.no_touch_files"],
            )
        )
    if boundary:
        findings.append(
            make_finding(
                "repository_boundary_violation",
                "blocking",
                "Final changes escape the target repository boundary.",
                files=boundary,
                evidence=["scope_audit.repository_boundary_violations"],
            )
        )
    if unrelated:
        findings.append(
            make_finding(
                "unrelated_change",
                "blocking",
                "Final diff contains changes that cannot be related to the task.",
                files=unrelated,
                evidence=["scope_audit.change_scope_map"],
            )
        )
    canonical_blocked_files = string_list(scope_audit.get("blocked_files"))
    if canonical_status == "blocked" and not (no_touch or boundary or unrelated):
        findings.append(
            make_finding(
                "canonical_scope_blocked",
                "blocking",
                "Canonical Scope audit is blocked and Verification cannot reinterpret it as compliant.",
                files=canonical_blocked_files,
                evidence=["scope_audit.status=blocked"],
            )
        )

    diagnostics: list[dict[str, Any]] = []
    legacy_scope_fields = [
        field
        for field in (
            "no_touch_violations",
            "repository_boundary_violations",
            "file_results",
        )
        if field in scope_audit
    ]
    if legacy_scope_fields:
        diagnostics.append(
            {
                "code": "legacy_scope_audit_fields_ignored",
                "message": (
                    "Legacy Scope fields are migration diagnostics only; canonical "
                    "no_touch_files and change_scope_map remain authoritative."
                ),
                "fields": legacy_scope_fields,
            }
        )
    if caller_claim and set(caller_claim) != set(actual_files):
        diagnostics.append(
            {
                "code": "caller_changed_file_claim_mismatch",
                "message": "Caller claim differs from workspace evidence; actual workspace diff was used.",
                "claimed_changed_files": caller_claim,
                "actual_changed_files": actual_files,
            }
        )
    if semantic_changed_files and set(semantic_changed_files) != set(actual_files):
        diagnostics.append(
            {
                "code": "semantic_changed_file_claim_mismatch",
                "message": (
                    "Semantic evidence differs from canonical Scope Git diff and was "
                    "not used as an authoritative file list."
                ),
                "semantic_changed_files": semantic_changed_files,
                "actual_changed_files": actual_files,
            }
        )
    if any(not item["acceptance_ids"] for item in change_scope_map):
        diagnostics.append(
            {
                "code": "acceptance_mapping_not_predeclared",
                "message": (
                    "Per-file acceptance mapping was absent; post-execution risk "
                    "classification is sufficient for this review."
                ),
            }
        )
    verification_status = str(
        verification_audit.get("completion_decision")
        or verification_audit.get("status")
        or "not_provided"
    )
    if verification_status in {"blocked", "fail", "failed"}:
        findings.append(
            make_finding(
                "verification_failed",
                "blocking",
                "The actual verification result failed or was blocked.",
                evidence=[f"verification_audit.status={verification_status}"],
            )
        )

    global_status = normalized_global_review_status(payload.get("global_review_result"))
    blocking = [item for item in findings if item["severity"] == "blocking"]
    compliance = "non_compliant" if blocking else "compliant"
    combined_pass = compliance == "compliant" and global_status != "fail"
    return {
        "schema_version": "wuyong-task-scope-review/v3",
        "review_type": "task_scope_compliance",
        "fixture_id": fixture_id,
        "source_status": source_status(payload),
        "actual_changed_files": actual_files,
        "actual_changed_files_source": "git_actual_diff",
        "caller_claim": caller_claim,
        "caller_claim_authoritative": False,
        "change_scope_map": change_scope_map,
        "semantic_hunks": semantic_hunks,
        "findings": findings,
        "diagnostics": diagnostics,
        "compliance_status": compliance,
        "global_review_policy": {
            "status": global_status,
            "independent_review_is_advisory_unless_user_mandates_it": True,
        },
        "combined_review": {
            "task_scope_status": compliance,
            "global_review_status": global_status,
            "pass_eligible": combined_pass,
            "blocking_finding_ids": [item["finding_id"] for item in blocking],
        },
    }


def load_input(path: Path) -> tuple[str, dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, Mapping):
        raise ValueError("input root must be an object")
    return path.stem, dict(payload)


def print_markdown(result: Mapping[str, Any]) -> None:
    print(f"# Task Scope Review: {result.get('fixture_id') or 'input'}")
    print()
    print(f"- Compliance: `{result.get('compliance_status')}`")
    print(f"- Actual changed files: `{len(result.get('actual_changed_files') or [])}`")
    print(f"- Blocking findings: `{len(result.get('findings') or [])}`")
    diagnostics = result.get("diagnostics") or []
    if diagnostics:
        print(f"- Diagnostics: `{len(diagnostics)}`")


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Review final Git scope against a task")
    parser.add_argument("--input", required=True)
    parser.add_argument("--format", choices=("json", "markdown"), default="json")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        fixture_id, payload = load_input(Path(args.input))
        result = review_task_scope(payload, fixture_id=fixture_id)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "ERROR", "error": str(exc)}, ensure_ascii=False))
        return 2
    if args.format == "markdown":
        print_markdown(result)
    else:
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result["compliance_status"] == "compliant" else 1


if __name__ == "__main__":
    raise SystemExit(main())
