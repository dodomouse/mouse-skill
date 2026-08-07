#!/usr/bin/env python3
"""Deterministic task/scope compliance review context.

The helper consumes explicit task, slice, Scope Guard audit, semantic hunk, and
verification audit inputs.  It does not inspect Git, run Codex, call network
tools, or replace global risk review / Verification Gate conclusions.
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Mapping


SCHEMA_VERSION = "wuyong-task-scope-review/v2"
GLOBAL_REVIEW_POLICY = {
    "relationship": "independent",
    "merge_policy": "union_without_suppression",
    "completion_authority": "verification_gate",
}
NON_COMPLIANT_VERDICTS = {"CONFIRMED", "LIKELY_RISK"}
MATERIAL_REASONS = {
    "material_scope_expansion",
    "required_support_requires_scope_authorization",
    "untrusted_scope_expansion",
}
OUT_OF_SCOPE_STATUSES = {
    "blocked",
    "needs_user_decision",
    "out_of_scope",
    "scope_expansion_required",
}
ACCEPTANCE_MISSING_STATUSES = {"missing", "not_implemented", "unmet"}
ACCEPTANCE_MISMATCH_STATUSES = {"contradicted", "mismatch", "opposite"}
GLOBAL_PASS_STATUSES = {"clean", "compliant", "pass", "passed"}
GLOBAL_FAIL_STATUSES = {"blocked", "fail", "failed", "non_compliant"}
GLOBAL_INCONCLUSIVE_STATUSES = {
    "inconclusive",
    "partial",
    "unknown",
    "unverified",
}
LIVE_SCOPE_ROW_REASONS_BY_STATUS = {
    "in_scope": {
        "authorized_rename_pair",
        "authorized_scope_expansion",
        "deterministic_test_companion",
        "dirty_patch_waived_by_user",
        "initial_scope",
    },
    "scope_expansion_required": {
        "authorization_source_does_not_match_initial_scope",
        "authorization_source_does_not_match_scope_expansion",
        "expected_module_count_exceeded",
        "material_scope_expansion",
        "outside_expected_module_roots",
        "required_support_requires_scope_authorization",
        "untrusted_scope_expansion",
    },
    "out_of_scope": {
        "disallowed_authorization_source",
        "disallowed_change_reason",
        "duplicate_scope_mapping",
        "missing_acceptance_mapping",
        "required_support_missing_trusted_causal_evidence",
        "unknown_acceptance_id",
    },
    "blocked": {
        "authorized_dirty_file_reason_missing",
        "dirty_file_not_explicit_user_target",
        "missing_prewrite_path_authorization",
        "no_touch",
        "unauthorized_preexisting_dirty_file",
    },
    "needs_user_decision": {
        "dirty_patch_preservation_unproven",
    },
    "unverified": set(),
}
SEMANTIC_TAG_RULES = {
    "unrequested_behavior": {
        "rule_id": "TASK_SCOPE_UNREQUESTED_BEHAVIOR",
        "severity": "P1",
        "title": "实现包含任务未请求的行为",
        "how_to_verify": "删除额外行为，或把它绑定到明确 Acceptance 和写前授权。",
    },
    "unrequested_refactor": {
        "rule_id": "TASK_SCOPE_UNREQUESTED_REFACTOR",
        "severity": "P2",
        "title": "实现夹带任务未请求的重构",
        "how_to_verify": "回退无关重构，或将其拆分为独立任务并取得范围授权。",
    },
    "unrequested_dependency_change": {
        "rule_id": "TASK_SCOPE_UNREQUESTED_DEPENDENCY_CHANGE",
        "severity": "P1",
        "title": "实现包含任务未请求的依赖变更",
        "how_to_verify": "移除依赖变更，或提供对应 Acceptance、必要性证据和写前授权。",
    },
    "unrequested_build_or_config_change": {
        "rule_id": "TASK_SCOPE_UNREQUESTED_BUILD_OR_CONFIG_CHANGE",
        "severity": "P1",
        "title": "实现包含任务未请求的构建或配置变更",
        "how_to_verify": "移除构建或配置变更，或提供对应 Acceptance 和写前授权。",
    },
}


def stable_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True)


def as_dict(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, Mapping) else {}


def string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [
        normalized
        for item in value
        if isinstance(item, str)
        if (normalized := item.strip())
    ]


def object_list(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [dict(item) for item in value if isinstance(item, Mapping)]


def dedupe_strings(values: list[str]) -> list[str]:
    return list(dict.fromkeys(item for item in values if item))


def normalize_repo_relative_path(value: str) -> str | None:
    normalized = value.replace("\\", "/").strip()
    if (
        not normalized
        or normalized.startswith("/")
        or (
            len(normalized) >= 2
            and normalized[0].isalpha()
            and normalized[1] == ":"
        )
        or (
            len(normalized) >= 3
            and normalized[0].isalpha()
            and normalized[1] == ":"
            and normalized[2] == "/"
        )
    ):
        return None
    normalized = normalized.rstrip("/")
    segments = normalized.split("/")
    if not normalized or any(segment in {"", ".", ".."} for segment in segments):
        return None
    return normalized


def path_matches(path: str, boundary: str) -> bool:
    normalized_path = normalize_repo_relative_path(path)
    normalized_boundary = normalize_repo_relative_path(boundary)
    if normalized_path is None or normalized_boundary is None:
        return False
    if not any(token in normalized_boundary for token in ("*", "?", "[")):
        return normalized_path == normalized_boundary or normalized_path.startswith(
            normalized_boundary + "/"
        )

    path_segments = normalized_path.split("/")
    pattern_segments = normalized_boundary.split("/")
    memo: dict[tuple[int, int], bool] = {}

    def match(pattern_index: int, path_index: int) -> bool:
        key = (pattern_index, path_index)
        if key in memo:
            return memo[key]
        if pattern_index == len(pattern_segments):
            result = path_index == len(path_segments)
        elif pattern_segments[pattern_index] == "**":
            result = match(pattern_index + 1, path_index) or (
                path_index < len(path_segments)
                and match(pattern_index, path_index + 1)
            )
        else:
            result = (
                path_index < len(path_segments)
                and fnmatch.fnmatchcase(
                    path_segments[path_index],
                    pattern_segments[pattern_index],
                )
                and match(pattern_index + 1, path_index + 1)
            )
        memo[key] = result
        return result

    return match(0, 0)


def finding_id(rule_id: str, changed_files: list[str], evidence: list[str]) -> str:
    material = stable_json(
        {
            "rule_id": rule_id,
            "changed_files": sorted(changed_files),
            "evidence": evidence,
        }
    ).encode("utf-8")
    return f"task-scope-{hashlib.sha256(material).hexdigest()[:12]}"


def make_finding(
    *,
    rule_id: str,
    finding_type: str,
    severity: str,
    verdict: str,
    title: str,
    changed_files: list[str],
    evidence: list[str],
    how_to_verify: str,
    confidence: str = "verified",
) -> dict[str, Any]:
    normalized_files = dedupe_strings(changed_files)
    normalized_evidence = dedupe_strings(evidence)
    return {
        "id": finding_id(rule_id, normalized_files, normalized_evidence),
        "rule_id": rule_id,
        "finding_type": finding_type,
        "category": "TASK_SCOPE_COMPLIANCE",
        "severity": severity,
        "verdict": verdict,
        "title": title,
        "changed_files": normalized_files,
        "evidence": normalized_evidence,
        "how_to_verify": how_to_verify,
        "confidence": confidence,
    }


def source_status(payload: Mapping[str, Any]) -> dict[str, str]:
    return {
        field: "provided" if isinstance(payload.get(field), Mapping) else "not_provided"
        for field in (
            "task_contract",
            "slice_contract",
            "scope_audit",
            "verification_audit",
            "global_review_result",
        )
    } | {
        "semantic_hunks": (
            "provided" if isinstance(payload.get("semantic_hunks"), list) else "not_provided"
        ),
        "semantic_diff_evidence": (
            "provided"
            if isinstance(payload.get("semantic_diff_evidence"), Mapping)
            else "not_provided"
        ),
    }


def task_contract_gaps(task_contract: Mapping[str, Any]) -> list[str]:
    gaps: list[str] = []
    if not str(task_contract.get("primary_goal") or "").strip():
        gaps.append("primary_goal")
    raw_acceptance = task_contract.get("acceptance")
    if not isinstance(raw_acceptance, list) or not raw_acceptance:
        gaps.append("acceptance")
        return gaps
    for index, raw in enumerate(raw_acceptance):
        if not isinstance(raw, Mapping):
            gaps.append(f"acceptance[{index}]")
            continue
        for field in ("id", "criterion", "status"):
            if not str(raw.get(field) or "").strip():
                gaps.append(f"acceptance[{index}].{field}")
    if "out_of_scope" in task_contract:
        raw_out_of_scope = task_contract.get("out_of_scope")
        if not isinstance(raw_out_of_scope, list):
            gaps.append("out_of_scope")
        elif int(task_contract.get("scope_semantics_version") or 1) < 2:
            for index, boundary in enumerate(raw_out_of_scope):
                if (
                    not isinstance(boundary, str)
                    or normalize_repo_relative_path(boundary) is None
                ):
                    gaps.append(f"out_of_scope[{index}]")
        elif any(
            not isinstance(item, str) or not item.strip()
            for item in raw_out_of_scope
        ):
            gaps.append("out_of_scope.semantic_strings")
    return gaps


def lower_hex(value: Any, lengths: set[int] = {64}) -> str:
    text = str(value or "").strip().lower()
    if len(text) not in lengths or any(char not in "0123456789abcdef" for char in text):
        return ""
    return text


def audit_task_diff_sha256(audit: Mapping[str, Any]) -> str:
    direct = lower_hex(audit.get("task_diff_sha256"))
    if direct:
        return direct
    actual_diff = as_dict(audit.get("actual_diff"))
    return lower_hex(actual_diff.get("task_diff_sha256"))


def acceptance_verification_gaps(
    acceptance_id: str,
    verification_audit: Mapping[str, Any],
    scope_audit: Mapping[str, Any],
) -> list[str]:
    """Require the live Verification result, not caller-declared acceptance status."""

    gaps: list[str] = []
    scope_session_id = str(scope_audit.get("scope_session_id") or "").strip()
    task_diff_sha256 = audit_task_diff_sha256(scope_audit)
    if not verification_audit:
        return ["verification_audit"]
    if str(verification_audit.get("scope_session_id") or "").strip() != scope_session_id:
        gaps.append("scope_session_id")
    if lower_hex(verification_audit.get("task_diff_sha256")) != task_diff_sha256:
        gaps.append("task_diff_sha256")
    if not lower_hex(verification_audit.get("verification_context_sha256")):
        gaps.append("verification_context_sha256")
    if str(
        verification_audit.get("completion_decision")
        or verification_audit.get("verification_status")
        or ""
    ).strip().lower() != "pass":
        gaps.append("verification_completion")

    matrix = {
        str(item.get("id") or "").strip(): item
        for item in object_list(verification_audit.get("acceptance_matrix"))
        if str(item.get("id") or "").strip()
    }
    row = matrix.get(acceptance_id)
    if not row:
        gaps.append("acceptance_matrix")
        return gaps
    if str(row.get("status") or "").strip().lower() != "pass":
        gaps.append("acceptance_status")
    command_ids = string_list(row.get("command_ids"))
    evidence_ids = string_list(row.get("evidence_ids"))
    if not command_ids:
        gaps.append("command_ids")
    if not evidence_ids:
        gaps.append("evidence_ids")
    commands = {
        str(item.get("command_id") or item.get("id") or "").strip(): item
        for item in object_list(verification_audit.get("command_results"))
    }
    evidence = {
        str(item.get("evidence_id") or item.get("id") or "").strip(): item
        for item in object_list(verification_audit.get("accepted_evidence"))
    }
    if any(
        command_id not in commands
        or str(commands[command_id].get("result") or "").strip().lower() != "pass"
        for command_id in command_ids
    ):
        gaps.append("verified_command_ids")
    if any(evidence_id not in evidence for evidence_id in evidence_ids):
        gaps.append("verified_evidence_ids")
    evidenced_commands = {
        str(evidence[evidence_id].get("command_id") or "").strip()
        for evidence_id in evidence_ids
        if evidence_id in evidence
    }
    if any(command_id not in evidenced_commands for command_id in command_ids):
        gaps.append("command_evidence_binding")
    return dedupe_strings(gaps)


def scope_audit_gaps(audit: Mapping[str, Any]) -> list[str]:
    """Return missing or internally inconsistent live-audit evidence."""

    gaps: list[str] = []
    if str(audit.get("status") or "").strip() != "in_scope":
        gaps.append("status")
    for field in ("actual_changed_files", "claimed_changed_files"):
        raw = audit.get(field)
        if not isinstance(raw, list):
            gaps.append(field)
            continue
        normalized = string_list(raw)
        if len(normalized) != len(raw):
            gaps.append(f"{field}.non_empty_strings")
        if len(normalized) != len(set(normalized)):
            gaps.append(f"{field}.unique")
        if any(
            normalize_repo_relative_path(item) is None
            for item in normalized
        ):
            gaps.append(f"{field}.repo_relative_paths")
    if audit.get("changed_file_claim_matches") is not True:
        gaps.append("changed_file_claim_matches")

    raw_results = audit.get("file_results")
    if not isinstance(raw_results, list):
        gaps.append("file_results")
        return dedupe_strings(gaps)
    if any(not isinstance(item, Mapping) for item in raw_results):
        gaps.append("file_results.objects")
    for index, item in enumerate(raw_results):
        if not isinstance(item, Mapping):
            continue
        for field in ("file", "status", "reason", "acceptance_id"):
            value = item.get(field)
            if not isinstance(value, str) or not value.strip():
                gaps.append(f"file_results[{index}].{field}")
        raw_status = item.get("status")
        raw_reason = item.get("reason")
        if isinstance(raw_status, str) and raw_status.strip():
            status = raw_status.strip()
            if status not in LIVE_SCOPE_ROW_REASONS_BY_STATUS:
                gaps.append(f"file_results[{index}].status_allowed")
            elif (
                isinstance(raw_reason, str)
                and raw_reason.strip()
                and raw_reason.strip()
                not in LIVE_SCOPE_ROW_REASONS_BY_STATUS[status]
            ):
                gaps.append(f"file_results[{index}].status_reason_pair")
            if (
                str(audit.get("status") or "").strip() == "in_scope"
                and status != "in_scope"
            ):
                gaps.append(f"file_results[{index}].pass_status")
    actual_files = string_list(audit.get("actual_changed_files"))
    result_files = [
        str(item.get("file") or "").strip()
        for item in raw_results
        if isinstance(item, Mapping)
    ]
    if any(
        not item or normalize_repo_relative_path(item) is None
        for item in result_files
    ):
        gaps.append("file_results.repo_relative_files")
    if len(result_files) != len(set(result_files)):
        gaps.append("file_results.unique_files")
    if set(result_files) != set(actual_files):
        gaps.append("file_results.cover_actual_changed_files")
    if isinstance(audit.get("claimed_changed_files"), list) and (
        set(actual_files)
        != set(string_list(audit.get("claimed_changed_files")))
    ):
        gaps.append("actual_claimed_changed_files_match")
    return dedupe_strings(gaps)


def normalized_global_review_status(value: Any) -> str:
    if not isinstance(value, Mapping):
        return "not_provided"
    raw_status = str(value.get("status") or "").strip().lower()
    if raw_status in GLOBAL_PASS_STATUSES:
        return "pass"
    if raw_status in GLOBAL_FAIL_STATUSES:
        return "fail"
    if raw_status == "waived_by_user":
        return "waived_by_user"
    if raw_status in GLOBAL_INCONCLUSIVE_STATUSES:
        return "inconclusive"
    return "inconclusive"


def combine_review_conclusions(
    global_review_result: Any,
    task_scope_status: str,
) -> dict[str, Any]:
    global_status = normalized_global_review_status(global_review_result)
    if global_status == "fail" or task_scope_status == "non_compliant":
        final_status = "fail"
    elif global_status == "inconclusive" or task_scope_status == "inconclusive":
        final_status = "inconclusive"
    elif global_status == "waived_by_user" or task_scope_status == "waived_by_user":
        final_status = "waived_by_user"
    elif global_status == "not_provided":
        final_status = "not_evaluated"
    else:
        final_status = "pass"
    return {
        "global_review_status": global_status,
        "task_scope_status": task_scope_status,
        "final_status": final_status,
        "pass_eligible": final_status == "pass",
        "merge_policy": "union_without_suppression",
    }


def normalize_semantic_hunks(value: Any) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for raw in object_list(value):
        marker = str(raw.get("marker") or "unknown")
        if marker not in {"mapped", "unmapped", "out_of_scope", "unknown"}:
            marker = "unknown"
        result.append(
            {
                "file": str(raw.get("file") or "").strip(),
                "hunk_id": str(raw.get("hunk_id") or "").strip(),
                "marker": marker,
                "authorized_path": raw.get("authorized_path") is True,
                "acceptance_id": str(
                    raw.get("acceptance_id") or ""
                ).strip(),
                "summary": str(raw.get("summary") or "").strip(),
                "tags": dedupe_strings(string_list(raw.get("tags"))),
                "task_diff_sha256": str(
                    raw.get("task_diff_sha256") or ""
                ).strip().lower(),
                "file_before_fingerprint": str(
                    raw.get("file_before_fingerprint") or ""
                ).strip().lower(),
                "file_after_fingerprint": str(
                    raw.get("file_after_fingerprint") or ""
                ).strip().lower(),
                "hunk_content_sha256": str(
                    raw.get("hunk_content_sha256") or ""
                ).strip().lower(),
                "review_source": str(raw.get("review_source") or "").strip(),
                "out_of_scope_reference": str(
                    raw.get("out_of_scope_reference") or ""
                ).strip(),
            }
        )
    return result


def semantic_hunk_input_gaps(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    gaps: list[str] = []
    for index, raw in enumerate(value):
        if not isinstance(raw, Mapping):
            gaps.append(f"semantic_hunks[{index}].object")
            continue
        for field in ("file", "hunk_id", "marker", "acceptance_id", "summary"):
            if not isinstance(raw.get(field), str):
                gaps.append(f"semantic_hunks[{index}].{field}.string")
        if type(raw.get("authorized_path")) is not bool:
            gaps.append(f"semantic_hunks[{index}].authorized_path.boolean")
        tags = raw.get("tags")
        if not isinstance(tags, list) or any(
            not isinstance(tag, str) or not tag.strip() for tag in tags
        ):
            gaps.append(f"semantic_hunks[{index}].tags.strings")
        if (
            isinstance(raw.get("marker"), str)
            and raw.get("marker")
            not in {"mapped", "unmapped", "out_of_scope", "unknown"}
        ):
            gaps.append(f"semantic_hunks[{index}].marker.allowed")
    return gaps


def semantic_hunk_evidence_gaps(
    hunk: Mapping[str, Any],
    *,
    binding_required: bool = False,
    task_diff_sha256: str = "",
    semantic_diff_evidence: Mapping[str, Any] | None = None,
) -> list[str]:
    gaps: list[str] = []
    if normalize_repo_relative_path(str(hunk.get("file") or "")) is None:
        gaps.append("file")
    if not str(hunk.get("hunk_id") or "").strip():
        gaps.append("hunk_id")
    if not str(hunk.get("summary") or "").strip():
        gaps.append("summary")
    if (
        str(hunk.get("marker") or "") == "mapped"
        and hunk.get("authorized_path") is not True
    ):
        gaps.append("authorized_path")
    if binding_required:
        for field in (
            "task_diff_sha256",
            "file_before_fingerprint",
            "file_after_fingerprint",
            "hunk_content_sha256",
        ):
            if not lower_hex(hunk.get(field)):
                gaps.append(field)
        if str(hunk.get("review_source") or "") not in {
            "implementer_self_check",
            "fresh_minimal_reviewer",
        }:
            gaps.append("review_source")
        if lower_hex(hunk.get("task_diff_sha256")) != task_diff_sha256:
            gaps.append("current_task_diff")
        actual_hunks = object_list((semantic_diff_evidence or {}).get("hunks"))
        actual = next(
            (
                item
                for item in actual_hunks
                if str(item.get("file") or "").strip() == str(hunk.get("file") or "")
                and str(item.get("hunk_id") or "").strip()
                == str(hunk.get("hunk_id") or "")
            ),
            None,
        )
        if actual is None:
            gaps.append("real_diff_hunk")
        else:
            for field in (
                "task_diff_sha256",
                "file_before_fingerprint",
                "file_after_fingerprint",
                "hunk_content_sha256",
            ):
                if lower_hex(actual.get(field)) != lower_hex(hunk.get(field)):
                    gaps.append(f"{field}_mismatch")
    return gaps


def review_task_scope(payload: Mapping[str, Any], *, fixture_id: str = "") -> dict[str, Any]:
    task_contract = as_dict(payload.get("task_contract"))
    audit = as_dict(payload.get("scope_audit"))
    slice_contract = as_dict(payload.get("slice_contract"))
    verification_audit = as_dict(payload.get("verification_audit"))
    semantic_diff_evidence = as_dict(payload.get("semantic_diff_evidence"))
    semantic_hunks = normalize_semantic_hunks(payload.get("semantic_hunks"))
    findings: list[dict[str, Any]] = []
    gaps: list[str] = []
    incomplete_fields = task_contract_gaps(task_contract) if task_contract else []
    contract_complete = bool(task_contract) and not incomplete_fields
    semantics_v2 = int(task_contract.get("scope_semantics_version") or 1) >= 2
    acceptance_ids = {
        str(item.get("id") or "").strip()
        for item in object_list(task_contract.get("acceptance"))
        if str(item.get("id") or "").strip()
    }
    contract_out_of_scope = (
        []
        if semantics_v2
        else [
            normalized
            for boundary in string_list(task_contract.get("out_of_scope"))
            if (normalized := normalize_repo_relative_path(boundary)) is not None
        ]
    )
    semantic_out_of_scope = (
        string_list(task_contract.get("out_of_scope")) if semantics_v2 else []
    )
    current_task_diff_sha256 = audit_task_diff_sha256(audit)
    actual_files: list[str] = []

    if not task_contract:
        gaps.append(
            "缺少 task contract；无法把实现与原始目标及 Acceptance 做确定性比较。"
        )
        findings.append(
            make_finding(
                rule_id="TASK_SCOPE_TASK_CONTRACT_UNAVAILABLE",
                finding_type="task_contract_unavailable",
                severity="P1",
                verdict="INCONCLUSIVE",
                title="缺少可复核的 task contract",
                changed_files=[],
                evidence=["task_contract=not_provided"],
                how_to_verify="提供原始目标和逐项 Acceptance 状态后重跑。",
                confidence="assumption",
            )
        )
    else:
        if incomplete_fields:
            gaps.append(
                "task contract 缺少完整 primary_goal 或非空 Acceptance 定义。"
            )
            findings.append(
                make_finding(
                    rule_id="TASK_SCOPE_TASK_CONTRACT_INCOMPLETE",
                    finding_type="task_contract_incomplete",
                    severity="P1",
                    verdict="INCONCLUSIVE",
                    title="task contract 不完整",
                    changed_files=[],
                    evidence=[
                        f"incomplete_fields={stable_json(incomplete_fields).strip()}"
                    ],
                    how_to_verify=(
                        "提供非空 primary_goal，以及带 id、criterion、status 的 "
                        "Acceptance 后重跑。"
                    ),
                    confidence="assumption",
                )
            )
        acceptances = (
            object_list(task_contract.get("acceptance"))
            if contract_complete
            else []
        )
        for acceptance in acceptances:
            acceptance_id = str(acceptance.get("id") or "")
            criterion = str(acceptance.get("criterion") or "")
            observed = str(acceptance.get("observed_behavior") or "")
            status = str(acceptance.get("status") or "").strip().lower()
            changed_files = string_list(acceptance.get("changed_files"))
            evidence = [
                f"acceptance_id={acceptance_id or '<missing>'}",
                f"status={status or '<missing>'}",
                f"criterion={criterion}",
            ]
            if observed:
                evidence.append(f"observed_behavior={observed}")
            not_applicable_reason = str(
                acceptance.get("not_applicable_reason")
                or acceptance.get("reason")
                or ""
            ).strip()
            not_applicable_evidence = string_list(acceptance.get("evidence"))
            if status in ACCEPTANCE_MISSING_STATUSES:
                findings.append(
                    make_finding(
                        rule_id="TASK_SCOPE_ACCEPTANCE_MISSING",
                        finding_type="acceptance_missing",
                        severity="P1",
                        verdict="CONFIRMED",
                        title="至少一项 Acceptance 未实现",
                        changed_files=changed_files,
                        evidence=evidence,
                        how_to_verify="实现缺失 Acceptance，并提供与该 Acceptance 绑定的验证证据。",
                    )
                )
            elif status == "partial":
                findings.append(
                    make_finding(
                        rule_id="TASK_SCOPE_ACCEPTANCE_PARTIAL",
                        finding_type="acceptance_partial",
                        severity="P1",
                        verdict="CONFIRMED",
                        title="至少一项 Acceptance 只实现了部分行为",
                        changed_files=changed_files,
                        evidence=evidence,
                        how_to_verify="补齐该 Acceptance 的未满足部分并重新验证完整行为。",
                    )
                )
            elif status in ACCEPTANCE_MISMATCH_STATUSES:
                findings.append(
                    make_finding(
                        rule_id="TASK_SCOPE_IMPLEMENTATION_MISMATCH",
                        finding_type="implementation_mismatch",
                        severity="P1",
                        verdict="CONFIRMED",
                        title="实现行为与 Acceptance 相反或不一致",
                        changed_files=changed_files,
                        evidence=evidence,
                        how_to_verify="修正实现，使观察到的行为与 Acceptance 一致后重跑验证。",
                    )
                )
            elif status == "not_applicable" and (
                not not_applicable_reason or not not_applicable_evidence
            ):
                gaps.append(
                    f"Acceptance {acceptance_id or '<missing>'} 的 not_applicable "
                    "缺少明确 reason 或 evidence。"
                )
                findings.append(
                    make_finding(
                        rule_id="TASK_SCOPE_ACCEPTANCE_STATUS_UNKNOWN",
                        finding_type="acceptance_status_unknown",
                        severity="P2",
                        verdict="INCONCLUSIVE",
                        title="Acceptance 的 not_applicable 缺少确定性依据",
                        changed_files=changed_files,
                        evidence=evidence
                        + [
                            (
                                "not_applicable_reason="
                                f"{not_applicable_reason or '<missing>'}"
                            ),
                            (
                                "not_applicable_evidence="
                                f"{stable_json(not_applicable_evidence)}"
                            ),
                        ],
                        how_to_verify=(
                            "为 not_applicable 提供明确 reason 和非空 evidence；"
                            "否则将该 Acceptance 判为未验证。"
                        ),
                        confidence="assumption",
                    )
                )
            elif status not in {"met", "pass", "passed", "not_applicable"}:
                gaps.append(
                    f"Acceptance {acceptance_id or '<missing>'} 缺少确定性状态。"
                )
                findings.append(
                    make_finding(
                        rule_id="TASK_SCOPE_ACCEPTANCE_STATUS_UNKNOWN",
                        finding_type="acceptance_status_unknown",
                        severity="P2",
                        verdict="INCONCLUSIVE",
                        title="Acceptance 状态不足以判定实现一致性",
                        changed_files=changed_files,
                        evidence=evidence,
                        how_to_verify="为 Acceptance 提供 met、missing、partial 或 contradicted 状态及证据。",
                        confidence="assumption",
                    )
                )
            elif semantics_v2 and status in {"met", "pass", "passed"}:
                verification_gaps = acceptance_verification_gaps(
                    acceptance_id,
                    verification_audit,
                    audit,
                )
                if verification_gaps:
                    gaps.append(
                        f"Acceptance {acceptance_id} 缺少同一 Scope Session 和 task diff "
                        "的 Verification Evidence。"
                    )
                    findings.append(
                        make_finding(
                            rule_id="TASK_SCOPE_ACCEPTANCE_EVIDENCE_INCOMPLETE",
                            finding_type="acceptance_evidence_incomplete",
                            severity="P1",
                            verdict="INCONCLUSIVE",
                            title="Acceptance 自报通过但缺少可信 Verification 映射",
                            changed_files=changed_files,
                            evidence=evidence
                            + [
                                "verification_gaps="
                                f"{stable_json(verification_gaps).strip()}"
                            ],
                            how_to_verify=(
                                "用同一 Scope Session、当前 task_diff_sha256 和真实命令输出"
                                "重新运行 Verification，并绑定 command_ids/evidence_ids。"
                            ),
                            confidence="assumption",
                        )
                    )

    if not audit:
        gaps.append(
            "缺少 live Scope Guard audit；Task/Scope Compliance 只能给出 INCONCLUSIVE。"
        )
        findings.append(
            make_finding(
                rule_id="TASK_SCOPE_AUDIT_UNAVAILABLE",
                finding_type="scope_audit_unavailable",
                severity="P2",
                verdict="INCONCLUSIVE",
                title="缺少可复核的 Scope Guard audit",
                changed_files=[],
                evidence=["scope_audit=not_provided"],
                how_to_verify="提供同一 Scope Session 的 live audit-diff 输出后重跑。",
                confidence="assumption",
            )
        )
    else:
        incomplete_audit_fields = scope_audit_gaps(audit)
        if incomplete_audit_fields:
            gaps.append(
                "live Scope Guard audit 缺少完整结构或内部一致性证据。"
            )
            findings.append(
                make_finding(
                    rule_id="TASK_SCOPE_AUDIT_INCOMPLETE",
                    finding_type="scope_audit_incomplete",
                    severity="P1",
                    verdict="INCONCLUSIVE",
                    title="live Scope Guard audit 不完整",
                    changed_files=string_list(
                        audit.get("actual_changed_files")
                    ),
                    evidence=[
                        "incomplete_fields="
                        f"{stable_json(incomplete_audit_fields).strip()}"
                    ],
                    how_to_verify=(
                        "提供 status=in_scope、相等的 actual/claimed Changed "
                        "Files、changed_file_claim_matches=true，以及逐文件 "
                        "file_results 后重跑。"
                    ),
                    confidence="assumption",
                )
            )
        actual_files = string_list(audit.get("actual_changed_files"))
        claimed_files = string_list(audit.get("claimed_changed_files"))
        file_results = object_list(audit.get("file_results"))
        file_result_by_path = {
            str(item.get("file") or ""): item
            for item in file_results
            if str(item.get("file") or "")
        }

        claim_mismatch = (
            audit.get("changed_file_claim_matches") is False
            or str(audit.get("reason") or "") == "changed_file_claim_mismatch"
            or set(actual_files) != set(claimed_files)
        )
        if claim_mismatch:
            findings.append(
                make_finding(
                    rule_id="TASK_SCOPE_CHANGED_FILE_CLAIM_MISMATCH",
                    finding_type="changed_file_claim_mismatch",
                    severity="P1",
                    verdict="CONFIRMED",
                    title="实际 Changed Files 与调用方声明不一致",
                    changed_files=dedupe_strings(
                        actual_files
                        + string_list(audit.get("unreported_actual_files"))
                        + string_list(audit.get("claimed_but_unchanged_files"))
                    ),
                    evidence=[
                        f"actual_changed_files={stable_json(actual_files)}",
                        f"claimed_changed_files={stable_json(claimed_files)}",
                    ],
                    how_to_verify="以同一 Scope Session 重新运行 audit-diff 并精确声明 Changed Files。",
                )
            )

        if contract_complete:
            invalid_file_mapping_files = [
                file
                for file in actual_files
                if not str(
                    file_result_by_path.get(file, {}).get("acceptance_id") or ""
                ).strip()
                or str(
                    file_result_by_path.get(file, {}).get("acceptance_id") or ""
                ).strip()
                not in acceptance_ids
            ]
            unmapped_files = dedupe_strings(
                string_list(audit.get("unmapped_changed_files"))
                + invalid_file_mapping_files
                + [
                    file
                    for file in actual_files
                    if file not in file_result_by_path
                    or str(file_result_by_path[file].get("reason") or "")
                    == "missing_acceptance_mapping"
                ]
            )
            if unmapped_files:
                findings.append(
                    make_finding(
                        rule_id="TASK_SCOPE_MISSING_FILE_MAPPING",
                        finding_type="changed_file_without_acceptance_mapping",
                        severity="P1",
                        verdict="CONFIRMED",
                        title="Changed File 缺少 Acceptance mapping",
                        changed_files=unmapped_files,
                        evidence=[
                            "scope_audit.file_results 缺少 acceptance_id、引用 task contract "
                            "之外的 Acceptance，或明确标记 missing_acceptance_mapping"
                        ],
                        how_to_verify="为每个实际 Changed File 提供合法 change_scope_map，并重跑 live audit-diff。",
                    )
                )

        contract_excluded_files = [
            file
            for file in actual_files
            if contract_complete
            if not semantics_v2
            if any(path_matches(file, boundary) for boundary in contract_out_of_scope)
        ]
        if contract_excluded_files:
            findings.append(
                make_finding(
                    rule_id="TASK_SCOPE_CONTRACT_OUT_OF_SCOPE",
                    finding_type="out_of_scope_change",
                    severity="P1",
                    verdict="CONFIRMED",
                    title="实际变更违反 task contract 的 out_of_scope",
                    changed_files=contract_excluded_files,
                    evidence=[
                        f"task_contract.out_of_scope={stable_json(contract_out_of_scope)}"
                    ],
                    how_to_verify=(
                        "移除命中 out_of_scope 路径边界或 glob 的变更；"
                        "若用户批准扩围，先更新既有 Scope Session 和 task contract。"
                    ),
                )
            )

        expansion_records = object_list(audit.get("scope_expansion_authorizations"))
        expansion_files = {
            str(item.get("file") or "") for item in expansion_records if item.get("file")
        }
        material_files = [
            str(item.get("file") or "")
            for item in file_results
            if str(item.get("reason") or "") in MATERIAL_REASONS
            and str(item.get("file") or "") not in expansion_files
        ]
        if material_files:
            findings.append(
                make_finding(
                    rule_id="TASK_SCOPE_UNAUTHORIZED_MATERIAL_EXPANSION",
                    finding_type="out_of_scope_change",
                    severity="P1",
                    verdict="CONFIRMED",
                    title="Material Scope Expansion 缺少可信授权回执",
                    changed_files=material_files,
                    evidence=[
                        "scope_audit.file_results=scope_expansion_required",
                        "scope_expansion_authorizations 未包含对应文件",
                    ],
                    how_to_verify="在写入前通过现有 Scope Session 授权 expansion/path，再重新审计。",
                )
            )

        general_out_of_scope = [
            item
            for item in file_results
            if str(item.get("status") or "") in OUT_OF_SCOPE_STATUSES
            and str(item.get("reason") or "")
            not in MATERIAL_REASONS | {"missing_acceptance_mapping"}
        ]
        if general_out_of_scope:
            findings.append(
                make_finding(
                    rule_id="TASK_SCOPE_OUT_OF_SCOPE",
                    finding_type="out_of_scope_change",
                    severity="P1",
                    verdict="CONFIRMED",
                    title="变更触及 Scope Guard 阻断或范围外路径",
                    changed_files=[
                        str(item.get("file") or "") for item in general_out_of_scope
                    ],
                    evidence=[
                        f"{item.get('file')}:{item.get('status')}:{item.get('reason')}"
                        for item in general_out_of_scope
                    ],
                    how_to_verify="移除范围外变更，或在写入前取得最小必要授权并重建可信审计链。",
                )
            )

        waived_files = dedupe_strings(
            string_list(audit.get("waived_dirty_files"))
            + [
                str(item.get("file") or "")
                for item in file_results
                if str(item.get("reason") or "") == "dirty_patch_waived_by_user"
            ]
        )
        if waived_files:
            findings.append(
                make_finding(
                    rule_id="TASK_SCOPE_DIRTY_WAIVER",
                    finding_type="dirty_waiver",
                    severity="P3",
                    verdict="CONFIRMED",
                    title="任务依赖用户接受当前 Dirty File 内容",
                    changed_files=waived_files,
                    evidence=["scope_audit.reason=dirty_patch_waived_by_user"],
                    how_to_verify="最终报告保持 waived_by_user，不得提升为 pass 或声称原 Patch preserved。",
                )
            )

        allowed_files = string_list(slice_contract.get("allowed_files"))
        if slice_contract and actual_files:
            mismatched = [
                path
                for path in actual_files
                if not any(path_matches(path, boundary) for boundary in allowed_files)
            ]
            if mismatched:
                findings.append(
                    make_finding(
                        rule_id="TASK_SCOPE_SLICE_FILE_MISMATCH",
                        finding_type="managed_slice_file_mismatch",
                        severity="P1",
                        verdict="CONFIRMED",
                        title="Scope Audit 变更与 Managed Slice allowed_files 不一致",
                        changed_files=mismatched,
                        evidence=[
                            f"slice.allowed_files={stable_json(allowed_files)}",
                            f"scope.actual_changed_files={stable_json(actual_files)}",
                        ],
                        how_to_verify="重新对齐 Slice Contract 与 live Scope Session；两者不能隐式互相扩权。",
                    )
                )

    raw_semantic_hunk_gaps = semantic_hunk_input_gaps(
        payload.get("semantic_hunks")
    )
    incomplete_semantic_hunks = [
        (
            hunk,
            semantic_hunk_evidence_gaps(
                hunk,
                binding_required=semantics_v2,
                task_diff_sha256=current_task_diff_sha256,
                semantic_diff_evidence=semantic_diff_evidence,
            ),
        )
        for hunk in semantic_hunks
        if contract_complete
        and semantic_hunk_evidence_gaps(
            hunk,
            binding_required=semantics_v2,
            task_diff_sha256=current_task_diff_sha256,
            semantic_diff_evidence=semantic_diff_evidence,
        )
    ]
    incomplete_semantic_evidence = [
        (
            f"{hunk['file'] or '<missing>'}:"
            f"{hunk['hunk_id'] or '<missing>'}:"
            f"missing={stable_json(missing).strip()}"
        )
        for hunk, missing in incomplete_semantic_hunks
    ]
    if raw_semantic_hunk_gaps:
        incomplete_semantic_evidence.insert(
            0,
            "raw_input_gaps="
            f"{stable_json(raw_semantic_hunk_gaps).strip()}",
        )
    if contract_complete and (
        raw_semantic_hunk_gaps or incomplete_semantic_hunks
    ):
        gaps.append(
            "semantic hunk 缺少可复核的 hunk_id、summary、路径或 mapped 授权证据。"
        )
        findings.append(
            make_finding(
                rule_id="TASK_SCOPE_HUNK_EVIDENCE_INCOMPLETE",
                finding_type="semantic_hunk_evidence_incomplete",
                severity="P2",
                verdict="INCONCLUSIVE",
                title="semantic hunk 证据不完整",
                changed_files=[
                    hunk["file"]
                    for hunk, _ in incomplete_semantic_hunks
                    if hunk["file"]
                ],
                evidence=incomplete_semantic_evidence,
                how_to_verify=(
                    "为 hunk 提供仓库相对 file、非空 hunk_id 和 summary；"
                    "mapped hunk 还必须具有 authorized_path=true。"
                ),
                confidence="assumption",
            )
        )

    invalid_mapped_hunks = [
        hunk
        for hunk in semantic_hunks
        if contract_complete
        and hunk["marker"] == "mapped"
        and (
            not hunk["acceptance_id"]
            or hunk["acceptance_id"] not in acceptance_ids
        )
    ]
    if invalid_mapped_hunks:
        findings.append(
            make_finding(
                rule_id="TASK_SCOPE_INVALID_HUNK_MAPPING",
                finding_type="changed_file_without_acceptance_mapping",
                severity="P1",
                verdict="CONFIRMED",
                title="mapped hunk 缺少 task contract 内的 Acceptance",
                changed_files=[hunk["file"] for hunk in invalid_mapped_hunks],
                evidence=[
                    (
                        f"{hunk['file']}:{hunk['hunk_id']}:"
                        f"acceptance_id={hunk['acceptance_id'] or '<missing>'}"
                    )
                    for hunk in invalid_mapped_hunks
                ],
                how_to_verify=(
                    "为每个 mapped hunk 绑定 task contract 中存在的 Acceptance；"
                    "无法映射时标记 unmapped/out_of_scope 并保留 finding。"
                ),
            )
        )

    for hunk in semantic_hunks:
        if not contract_complete:
            continue
        if semantic_hunk_evidence_gaps(
            hunk,
            binding_required=semantics_v2,
            task_diff_sha256=current_task_diff_sha256,
            semantic_diff_evidence=semantic_diff_evidence,
        ):
            continue
        marker = hunk["marker"]
        recognized_tags = [
            tag for tag in hunk["tags"] if tag in SEMANTIC_TAG_RULES
        ]
        for tag in recognized_tags:
            rule = SEMANTIC_TAG_RULES[tag]
            findings.append(
                make_finding(
                    rule_id=str(rule["rule_id"]),
                    finding_type=tag,
                    severity=str(rule["severity"]),
                    verdict="CONFIRMED",
                    title=str(rule["title"]),
                    changed_files=[hunk["file"]],
                    evidence=[
                        f"hunk_id={hunk['hunk_id']}",
                        f"marker={marker}",
                        f"acceptance_id={hunk['acceptance_id'] or '<unmapped>'}",
                        f"summary={hunk['summary']}",
                    ],
                    how_to_verify=str(rule["how_to_verify"]),
                )
            )
        if marker == "mapped":
            continue
        if marker == "unmapped":
            if not recognized_tags:
                findings.append(
                    make_finding(
                        rule_id="TASK_SCOPE_UNMAPPED_HUNK",
                        finding_type="unmapped_hunk",
                        severity="P2",
                        verdict="CONFIRMED",
                        title="已授权文件内存在未映射 Acceptance 的 hunk",
                        changed_files=[hunk["file"]],
                        evidence=[
                            f"hunk_id={hunk['hunk_id']}",
                            f"authorized_path={str(hunk['authorized_path']).lower()}",
                            f"summary={hunk['summary']}",
                        ],
                        how_to_verify="逐 hunk 映射当前 Acceptance；删除顺手清理或单独申请 scope expansion。",
                    )
                )
        elif marker == "out_of_scope":
            semantic_reference = str(
                hunk.get("out_of_scope_reference") or ""
            ).strip()
            reference_valid = (
                not semantics_v2
                or (
                    semantic_reference
                    and semantic_reference in semantic_out_of_scope
                )
            )
            findings.append(
                make_finding(
                    rule_id="TASK_SCOPE_OUT_OF_SCOPE_HUNK",
                    finding_type="out_of_scope_change",
                    severity="P1",
                    title="hunk semantic marker 明确标记为范围外",
                    changed_files=[hunk["file"]],
                    evidence=[
                        f"hunk_id={hunk['hunk_id']}",
                        f"summary={hunk['summary']}",
                        (
                            "out_of_scope_reference="
                            f"{semantic_reference or '<missing>'}"
                        ),
                    ],
                    how_to_verify=(
                        "移除该 hunk，或在写入前取得对应 Acceptance 与授权。"
                        if reference_valid
                        else "把 hunk 绑定到 task contract 的语义 out_of_scope 条目后重跑。"
                    ),
                    verdict="CONFIRMED" if reference_valid else "INCONCLUSIVE",
                    confidence="verified" if reference_valid else "assumption",
                )
            )
        else:
            gaps.append(
                f"{hunk['file']}:{hunk['hunk_id']} 的 hunk semantic marker 未确定。"
            )
            findings.append(
                make_finding(
                    rule_id="TASK_SCOPE_HUNK_SEMANTIC_UNKNOWN",
                    finding_type="semantic_mapping_unknown",
                    severity="P2",
                    verdict="INCONCLUSIVE",
                    title="hunk 语义与任务目标的映射不明确",
                    changed_files=[hunk["file"]],
                    evidence=[f"hunk_id={hunk['hunk_id']}"],
                    how_to_verify="审查该 hunk 的业务意图并映射到具体 Acceptance。",
                    confidence="assumption",
                )
            )

    covered_semantic_files = {
        hunk["file"]
        for hunk in semantic_hunks
        if hunk["file"]
        and not semantic_hunk_evidence_gaps(
            hunk,
            binding_required=semantics_v2,
            task_diff_sha256=current_task_diff_sha256,
            semantic_diff_evidence=semantic_diff_evidence,
        )
    }
    uncovered_semantic_files = [
        file for file in actual_files if file not in covered_semantic_files
    ]
    already_non_compliant = any(
        item["verdict"] in NON_COMPLIANT_VERDICTS
        and item["rule_id"] != "TASK_SCOPE_DIRTY_WAIVER"
        for item in findings
    )
    if uncovered_semantic_files and not already_non_compliant:
        gaps.append(
            "实际 Changed Files 缺少完整 semantic hunk 覆盖；"
            "无法排除已授权文件内夹带的无关修改。"
        )
        findings.append(
            make_finding(
                rule_id="TASK_SCOPE_HUNK_COVERAGE_INCOMPLETE",
                finding_type="semantic_mapping_unknown",
                severity="P2",
                verdict="INCONCLUSIVE",
                title="Changed Files 缺少 semantic hunk 证据覆盖",
                changed_files=uncovered_semantic_files,
                evidence=[
                    f"actual_changed_files={stable_json(actual_files)}",
                    f"semantic_hunk_files={stable_json(sorted(covered_semantic_files))}",
                ],
                how_to_verify=(
                    "对每个实际 Changed File 的全部变更 hunk 提供 mapped、unmapped、"
                    "out_of_scope 或 unknown marker 后重跑。"
                ),
                confidence="assumption",
            )
        )

    if (
        verification_audit
        and str(verification_audit.get("reason") or "")
        == "verification_command_modified_scope"
    ):
        findings.append(
            make_finding(
                rule_id="TASK_SCOPE_VERIFICATION_MUTATED_SCOPE",
                finding_type="verification_mutated_scope",
                severity="P1",
                verdict="CONFIRMED",
                title="Verification 命令改变了任务 Diff",
                changed_files=dedupe_strings(
                    string_list(
                        verification_audit.get(
                            "post_verification_actual_changed_files"
                        )
                    )
                ),
                evidence=[
                    "verification_audit.reason=verification_command_modified_scope",
                    "pre/post verification actual Changed Files 或 task_diff_sha256 不一致",
                ],
                how_to_verify="清理验证副作用并使用同一 Scope Session 重新执行前后审计。",
            )
        )

    violating = [
        item
        for item in findings
        if item["verdict"] in NON_COMPLIANT_VERDICTS
        and item["rule_id"] != "TASK_SCOPE_DIRTY_WAIVER"
    ]
    inconclusive = [item for item in findings if item["verdict"] == "INCONCLUSIVE"]
    waived = any(item["rule_id"] == "TASK_SCOPE_DIRTY_WAIVER" for item in findings)
    if not contract_complete:
        compliance_status = "inconclusive"
    elif violating:
        compliance_status = "non_compliant"
    elif inconclusive:
        compliance_status = "inconclusive"
    elif waived:
        compliance_status = "waived_by_user"
    else:
        compliance_status = "compliant"
    combined_review = combine_review_conclusions(
        payload.get("global_review_result"),
        compliance_status,
    )

    return {
        "schema_version": SCHEMA_VERSION,
        "status": "reviewed",
        "review_type": "task_scope_compliance",
        "fixture_id": fixture_id,
        "compliance_status": compliance_status,
        "global_review_policy": dict(GLOBAL_REVIEW_POLICY),
        "source_status": source_status(payload),
        "findings": findings,
        "semantic_hunks": semantic_hunks,
        "gaps": dedupe_strings(gaps),
        "combined_review": combined_review,
    }


def load_input(path: Path) -> tuple[str, dict[str, Any]]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, Mapping):
        raise ValueError("input JSON root must be an object")
    if isinstance(raw.get("input"), Mapping):
        return str(raw.get("fixture_id") or ""), dict(raw["input"])
    return str(raw.get("fixture_id") or ""), dict(raw)


def print_markdown(result: Mapping[str, Any]) -> None:
    print("# Task/Scope Compliance Review")
    print()
    print(f"- status: {result['compliance_status']}")
    print(f"- combined status: {result['combined_review']['final_status']}")
    print("- global review: independent; merge by union without suppression")
    print("- completion authority: Verification Gate")
    print()
    print("## Findings")
    findings = result.get("findings", [])
    if not findings:
        print("- none")
    else:
        for finding in findings:
            print(
                f"- [{finding['severity']}] {finding['finding_type']} "
                f"({finding['rule_id']}): "
                f"{finding['title']} ({finding['verdict']})"
            )


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build deterministic Task/Scope Compliance review context"
    )
    parser.add_argument("--input", required=True, help="Explicit task/scope review JSON")
    parser.add_argument("--format", choices=("json", "markdown"), default="json")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        fixture_id, payload = load_input(Path(args.input))
        result = review_task_scope(payload, fixture_id=fixture_id)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"task_scope_review error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    if args.format == "json":
        print(stable_json(result))
    else:
        print_markdown(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
