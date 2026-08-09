#!/usr/bin/env python3
"""Deterministic verification evidence and completion gate."""

from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
import sys
from typing import Any, Mapping


TRUSTED_RUNNER_MODULE_PATH = (
    Path(__file__).resolve().parent
    / "trusted_command_runner.py"
)
SCOPE_GUARD_MODULE_PATH = Path(__file__).resolve().with_name("scope_guard.py")


def _load_trusted_runner_module() -> Any:
    name = "wuyong_trusted_command_runner"
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(name, TRUSTED_RUNNER_MODULE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load trusted command runner: {TRUSTED_RUNNER_MODULE_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


trusted_runner = _load_trusted_runner_module()


def _load_scope_guard_module() -> Any:
    name = "wuyong_scope_guard"
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    module_path = SCOPE_GUARD_MODULE_PATH
    spec = importlib.util.spec_from_file_location(name, module_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load colocated Scope Guard: {module_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


scope_guard = _load_scope_guard_module()
FINAL_STATUSES = {"pass", "partial", "blocked", "unverified", "waived_by_user"}
COMMAND_EVIDENCE_SOURCE = "command_output"
REJECTED_EVIDENCE_SOURCES = {
    "agent_report",
    "cache",
    "model_report",
    "self_report",
    "worker",
    "worker_report",
}
def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _lower_hex(value: Any, lengths: set[int]) -> bool:
    text = _text(value)
    return (
        len(text) in lengths
        and text == text.lower()
        and all(character in "0123456789abcdef" for character in text)
    )


def _command(value: Any) -> str | list[str]:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list) and value and all(
        isinstance(item, str) and item.strip() for item in value
    ):
        return [item.strip() for item in value]
    return ""


def _string_ids(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value.strip()] if value.strip() else []
    return [
        item.strip()
        for item in value
        if isinstance(item, str) and item.strip()
    ] if isinstance(value, list) else []


def _verification_context_sha256(payload: Mapping[str, Any]) -> str:
    """Bind command evidence to the final live Git context."""

    base_sha256 = trusted_runner.verification_context_sha256(payload)
    preexisting_ignored_files = sorted(
        {
            _text(item)
            for item in _list(payload.get("preexisting_ignored_files"))
            if _text(item)
        }
    )
    if not preexisting_ignored_files:
        return base_sha256
    return trusted_runner.canonical_json_sha256(
        {
            "domain": "wuyong-verification-context-v4",
            "base_verification_context_sha256": base_sha256,
            "preexisting_ignored_files": preexisting_ignored_files,
        }
    )


def _command_records(
    items: list[Any],
    evidence_items: list[Any],
) -> tuple[
    dict[str, dict[str, Any]],
    list[dict[str, Any]],
    list[str],
    list[str],
    dict[str, dict[str, dict[str, str]]],
]:
    records: dict[str, dict[str, Any]] = {}
    failed: list[dict[str, Any]] = []
    invalid: list[str] = []
    security: list[str] = []
    trusted_evidence: dict[str, dict[str, dict[str, str]]] = {}
    for index, raw in enumerate(items, start=1):
        if not isinstance(raw, dict):
            invalid.append(f"command_results[{index}] must be an object")
            continue
        command_id = _text(raw.get("id") or raw.get("command_id"))
        command = _command(raw.get("command") or raw.get("cmd"))
        returncode = raw.get("returncode")
        output_captured = raw.get("output_captured")
        output_truncated = raw.get("output_truncated")
        output_encoding = _text(raw.get("output_encoding"))
        oracle_status = _text(raw.get("oracle_status"))
        oracle_type = _text(raw.get("oracle_type"))
        reasons: list[str] = []
        if not command_id:
            reasons.append("command_id missing")
        elif command_id in records:
            reasons.append("duplicate command_id")
        if not command:
            reasons.append("command missing")
        if type(returncode) is not int:
            reasons.append("returncode must be an integer and not a boolean")
        exit_code_oracle = oracle_type == "exit_code"
        if output_captured is not True and not (
            exit_code_oracle and output_truncated is True
        ):
            reasons.append("output_captured must be true")
        if output_truncated is not False and not exit_code_oracle:
            reasons.append(
                "output_truncated requires an output-independent exit_code oracle"
            )
        if not output_encoding:
            reasons.append("output_encoding missing")
        if oracle_status not in {"pass", "fail", "unverified"}:
            reasons.append("oracle_status must be pass, fail, or unverified")
        if not oracle_type:
            reasons.append("oracle_type missing")
        command_evidence = [
            item
            for item in evidence_items
            if isinstance(item, Mapping)
            and _text(item.get("command_id")) == command_id
        ]
        verified_evidence: dict[str, dict[str, str]] = {}
        for item in command_evidence:
            evidence_id = _text(item.get("id") or item.get("evidence_id"))
            reference = _text(
                item.get("reference")
                or item.get("output_ref")
                or item.get("path")
                or item.get("artifact_path")
            )
            sha256 = _text(item.get("sha256")).lower()
            try:
                actual_sha256 = trusted_runner.file_sha256(Path(reference))
            except (OSError, ValueError):
                actual_sha256 = ""
            if not evidence_id or not reference or actual_sha256 != sha256:
                reasons.append("runner evidence is missing or failed digest verification")
                continue
            verified_evidence[evidence_id] = {
                "evidence_id": evidence_id,
                "reference": reference,
                "sha256": sha256,
            }
        if verified_evidence:
            trusted_evidence[command_id] = verified_evidence
        command_security = [
            item
            for item in security
            if item.startswith(f"{command_id or f'<command-{index}>'}:")
        ]
        if reasons or command_security:
            result = "unverified"
        elif returncode != 0 or oracle_status == "fail":
            result = "partial"
        elif oracle_status == "pass":
            result = "pass"
        else:
            result = "unverified"
        record = {
            "command_id": command_id or f"<command-{index}>",
            "command": command,
            "returncode": returncode,
            "output_captured": output_captured is True,
            "output_truncated": output_truncated is True,
            "output_encoding": output_encoding,
            "oracle_status": oracle_status,
            "oracle_type": oracle_type,
            "result": result,
        }
        if exit_code_oracle and output_truncated is True:
            record["warnings"] = [
                "output was truncated; exit_code remained the authoritative oracle"
            ]
        if reasons:
            record["reasons"] = reasons
            invalid.extend(f"{record['command_id']}: {reason}" for reason in reasons)
        if result == "partial":
            failed.append(record)
        if command_id and command_id not in records:
            records[command_id] = record
    return records, failed, invalid, security, trusted_evidence


def _evidence_records(
    items: list[Any],
    commands: dict[str, dict[str, Any]],
    trusted_evidence: dict[str, dict[str, dict[str, str]]],
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]], list[str]]:
    records: dict[str, dict[str, Any]] = {}
    rejected: list[dict[str, Any]] = []
    invalid: list[str] = []
    for index, raw in enumerate(items, start=1):
        if not isinstance(raw, dict):
            invalid.append(f"evidence[{index}] must be an object")
            continue
        evidence_id = _text(raw.get("id") or raw.get("evidence_id"))
        source_type = _text(raw.get("source_type") or raw.get("provenance")).lower().replace("-", "_")
        command_id = _text(raw.get("command_id"))
        reference = _text(
            raw.get("reference")
            or raw.get("output_ref")
            or raw.get("path")
            or raw.get("artifact_path")
            or raw.get("uri")
        )
        sha256 = _text(raw.get("sha256")).lower()
        reasons: list[str] = []
        if not evidence_id:
            reasons.append("evidence_id missing")
        elif evidence_id in records:
            reasons.append("duplicate evidence_id")
        if source_type in REJECTED_EVIDENCE_SOURCES:
            reasons.append(f"{source_type} is not verification evidence")
        elif source_type != COMMAND_EVIDENCE_SOURCE:
            reasons.append(f"source_type must be {COMMAND_EVIDENCE_SOURCE}")
        if not command_id:
            reasons.append("command_id missing")
        elif command_id not in commands:
            reasons.append("command_id does not reference command_results")
        if not reference:
            reasons.append("evidence reference missing")
        if not sha256:
            reasons.append("evidence sha256 missing")
        expected = trusted_evidence.get(command_id, {}).get(evidence_id)
        if expected is None:
            reasons.append("evidence is not bound by a live trusted command run")
        else:
            if reference != expected["reference"]:
                reasons.append("evidence reference does not match trusted run")
            if sha256 != expected["sha256"]:
                reasons.append("evidence sha256 does not match trusted run")
        record = {
            "evidence_id": evidence_id or f"<evidence-{index}>",
            "source_type": source_type,
            "command_id": command_id,
            "reference": reference,
            "sha256": sha256,
            "valid": not reasons,
        }
        if reasons:
            record["reasons"] = reasons
            rejected.append(record)
            invalid.extend(f"{record['evidence_id']}: {reason}" for reason in reasons)
        elif evidence_id:
            records[evidence_id] = record
    return records, rejected, invalid


def _waiver_valid(criterion: dict[str, Any]) -> tuple[bool, str]:
    waiver = criterion.get("waiver")
    if not isinstance(waiver, dict):
        return False, "waiver object missing"
    if not _text(waiver.get("scope")):
        return False, "waiver scope missing"
    if not _text(waiver.get("reason")):
        return False, "waiver reason missing"
    if _text(waiver.get("authorized_by")).lower() != "user":
        return False, "waiver must be explicitly authorized_by=user"
    return True, ""


def _criterion_row(
    raw: Any,
    index: int,
    commands: dict[str, dict[str, Any]],
    evidence: dict[str, dict[str, Any]],
) -> tuple[dict[str, Any], list[str]]:
    if not isinstance(raw, dict):
        return {
            "id": f"criterion-{index}",
            "criterion": str(raw),
            "status": "unverified",
            "command_ids": [],
            "evidence_ids": [],
        }, [f"criterion-{index}: criterion must be an object"]
    criterion_id = _text(raw.get("id")) or f"criterion-{index}"
    text = _text(raw.get("criterion") or raw.get("text")) or criterion_id
    declared = _text(raw.get("status") or raw.get("result"))
    command_ids = _string_ids(raw.get("command_ids") or raw.get("command_id"))
    evidence_ids = _string_ids(raw.get("evidence_ids") or raw.get("evidence_id"))
    reasons: list[str] = []
    if declared not in FINAL_STATUSES:
        status = "unverified"
        reasons.append(f"status must be one of {sorted(FINAL_STATUSES)}")
    elif declared == "waived_by_user":
        valid, reason = _waiver_valid(raw)
        status = "waived_by_user" if valid else "unverified"
        if reason:
            reasons.append(reason)
    elif declared in {"blocked", "partial", "unverified"}:
        status = declared
        reasons.append(f"criterion declared {declared}")
    else:
        if not command_ids:
            reasons.append("pass criterion has no command_ids")
        if not evidence_ids:
            reasons.append("pass criterion has no evidence_ids")
        missing_commands = [item for item in command_ids if item not in commands]
        missing_evidence = [item for item in evidence_ids if item not in evidence]
        if missing_commands:
            reasons.append(f"unknown command_ids: {', '.join(missing_commands)}")
        if missing_evidence:
            reasons.append(f"unknown or rejected evidence_ids: {', '.join(missing_evidence)}")
        evidenced = {
            evidence[item]["command_id"] for item in evidence_ids if item in evidence
        }
        without_evidence = [item for item in command_ids if item not in evidenced]
        if without_evidence:
            reasons.append(
                f"command_ids without bound command_output evidence: {', '.join(without_evidence)}"
            )
        bound_commands = [commands[item] for item in command_ids if item in commands]
        if any(item["result"] == "partial" for item in bound_commands):
            status = "partial"
            reasons.append("bound verification command or oracle failed")
        elif any(item["result"] != "pass" for item in bound_commands):
            status = "unverified"
            reasons.append("bound verification command is not verified")
        elif reasons:
            status = "unverified"
        else:
            status = "pass"
    row = {
        "id": criterion_id,
        "criterion": text,
        "status": status,
        "command_ids": command_ids,
        "evidence_ids": evidence_ids,
    }
    if declared == "waived_by_user" and isinstance(raw.get("waiver"), dict):
        row["waiver"] = raw["waiver"]
    return row, [f"{criterion_id}: {reason}" for reason in reasons]


def _independent_review_result(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Normalize ordinary structured review evidence without Host ceremonies."""

    recommended = payload.get("independent_review_recommended") is True
    mandatory = payload.get("independent_review_mandatory") is True
    raw = payload.get("independent_review_evidence")
    review = dict(raw) if isinstance(raw, Mapping) else {}
    status = _text(review.get("status")).lower()
    review_mode = _text(review.get("review_mode") or review.get("mode")).lower()
    findings = _list(review.get("findings"))
    diff_sha256 = _text(review.get("task_diff_sha256")).lower()
    expected_diff = _text(payload.get("task_diff_sha256")).lower()
    diff_matches = not diff_sha256 or not expected_diff or diff_sha256 == expected_diff

    fresh_pass = bool(
        status == "pass"
        and review_mode in {"fresh_independent", "independent"}
        and diff_matches
    )
    if fresh_pass:
        normalized_status = "pass"
        authority = "structured_fresh_independent_review"
    elif recommended and not mandatory:
        normalized_status = "self_review_fallback"
        authority = "implementer_review_and_targeted_verification"
    elif not recommended:
        normalized_status = "not_required"
        authority = "not_required"
    elif status:
        normalized_status = "inconclusive"
        authority = "structured_review_evidence"
    else:
        normalized_status = "missing"
        authority = "missing"
    return {
        "status": normalized_status,
        "authority": authority,
        "pass_eligible": fresh_pass or not mandatory,
        "review_mode": review_mode or (
            "self_review" if normalized_status == "self_review_fallback" else ""
        ),
        "findings": findings,
        "task_diff_sha256": diff_sha256,
        "diff_matches": diff_matches,
        "residual_risk": (
            "independent reviewer unavailable; used self-review and targeted verification"
            if normalized_status == "self_review_fallback"
            else ""
        ),
    }


def _trusted_final_scope_audit(
    payload: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Accept the canonical Scope audit emitted in this trusted process.

    Scope owns file classification.  Verification validates the small binding
    surface it consumes instead of projecting the same diff into a second Scope
    evaluator.  Standalone/untrusted Gate callers still use evaluate_scope_lock.
    """

    raw = payload.get("final_scope_audit")
    if not isinstance(raw, Mapping):
        return None
    audit = dict(raw)
    actual_changed_files = [
        str(item) for item in _list(payload.get("actual_changed_files"))
    ]
    if audit.get("status") != "in_scope":
        return None
    if list(audit.get("actual_changed_files") or []) != actual_changed_files:
        return None
    if _text(audit.get("scope_session_id")) != _text(
        payload.get("scope_session_id")
    ):
        return None
    if _text(audit.get("scope_contract_sha256")) != _text(
        payload.get("scope_contract_sha256")
    ):
        return None
    actual_diff = audit.get("actual_diff")
    if not isinstance(actual_diff, Mapping):
        return None
    if _text(actual_diff.get("task_diff_sha256")) != _text(
        payload.get("task_diff_sha256")
    ):
        return None
    audit.setdefault("change_scope_map", _list(payload.get("change_scope_map")))
    audit.setdefault("change_scope_mapping_source", "final_audit")
    return audit


def evaluate_verification_gate(
    payload: dict[str, Any],
    *,
    execution_trusted: bool = False,
) -> dict[str, Any]:
    criteria = _list(payload.get("acceptance_criteria"))
    command_items = _list(payload.get("command_results"))
    evidence_items = _list(payload.get("evidence"))
    actual_changed_files = [
        str(item) for item in _list(payload.get("actual_changed_files"))
    ]
    claimed_changed_files = [
        str(item) for item in _list(payload.get("claimed_changed_files"))
    ]
    independent_review_recommended = (
        payload.get("independent_review_recommended") is True
    )
    independent_review_mandatory = (
        payload.get("independent_review_mandatory") is True
    )
    independent_review = _independent_review_result(payload)
    scope_audit = _trusted_final_scope_audit(payload) if execution_trusted else None
    if scope_audit is None:
        # Standalone Gate evaluation has no canonical runtime audit, so retain
        # the pure Scope fallback without adding another Git observation.
        scope_payload = {
            "primary_goal": _text(payload.get("primary_goal")) or "verification scope audit",
            "acceptance": criteria,
            "expected_write_paths": _list(payload.get("expected_write_paths")),
            "expected_write_roots": _list(payload.get("expected_write_roots")),
            "no_touch": _list(payload.get("no_touch")),
            "preexisting_dirty_files": _list(payload.get("preexisting_dirty_files")),
            "actual_changed_files": actual_changed_files,
            "claimed_changed_files": claimed_changed_files,
            "change_scope_map": _list(payload.get("change_scope_map")),
            "task_diff_sha256": _text(payload.get("task_diff_sha256")),
            "renamed_files": _list(payload.get("renamed_files")),
            "case_sensitive": payload.get("case_sensitive", True),
        }
        try:
            scope_audit = scope_guard.evaluate_scope_lock(
                scope_payload,
                trusted_preexisting_ignored_files=_list(
                    payload.get("preexisting_ignored_files")
                ) if execution_trusted else [],
            )
        except (TypeError, ValueError) as exc:
            scope_audit = {
                "status": "blocked",
                "reason": "invalid_scope_lock",
                "detail": str(exc),
                "unmapped_changed_files": [],
                "blocked_files": actual_changed_files,
                "out_of_scope_files": [],
                "unreported_actual_files": [],
                "claimed_but_unchanged_files": [],
            }
    # The caller's claims are diagnostic, but the final map used for this
    # deterministic audit is evidence and must remain visible in the result.
    # In particular, Verification Runtime may add a narrowly classified
    # generated/snapshot mapping after a command changes the authoritative
    # Git diff, then rerun Scope and verification to stability.
    scope_audit = dict(scope_audit)
    scope_audit.setdefault("change_scope_map", _list(payload.get("change_scope_map")))
    scope_audit.setdefault(
        "change_scope_mapping_source",
        _text(payload.get("change_scope_mapping_source")) or "final_audit",
    )
    if (
        actual_changed_files
        and payload.get("actual_diff_source") != "git_scope_session"
    ):
        scope_audit = {
            **scope_audit,
            "status": "blocked",
            "reason": "untrusted_actual_diff_source",
            "blocked_files": actual_changed_files,
        }
    if actual_changed_files:
        binding_reason = ""
        if not _lower_hex(payload.get("scope_session_id"), {32}):
            binding_reason = "scope_session_required"
        elif not _lower_hex(payload.get("scope_contract_sha256"), {64}):
            binding_reason = "scope_contract_hash_required"
        elif not _lower_hex(payload.get("task_diff_sha256"), {64}):
            binding_reason = "task_diff_fingerprint_required"
        elif not _lower_hex(payload.get("baseline_head_sha"), {40, 64}):
            binding_reason = "baseline_head_required"
        if binding_reason:
            scope_audit = {
                **scope_audit,
                "status": "blocked",
                "reason": binding_reason,
                "blocked_files": actual_changed_files,
            }
    context_sha256 = _verification_context_sha256(payload)
    commands, failed, invalid_commands, security, trusted_evidence = _command_records(
        command_items,
        evidence_items,
    )
    evidence, rejected, invalid_evidence = _evidence_records(
        evidence_items, commands, trusted_evidence
    )
    matrix: list[dict[str, Any]] = []
    cannot_claim: list[str] = []
    for index, criterion in enumerate(criteria, start=1):
        row, reasons = _criterion_row(criterion, index, commands, evidence)
        matrix.append(row)
        cannot_claim.extend(reasons)
    if not criteria:
        cannot_claim.append("acceptance_matrix missing")
    if not command_items and any(item["status"] != "waived_by_user" for item in matrix):
        cannot_claim.append("command_results missing")
    cannot_claim.extend(f"invalid command evidence: {item}" for item in invalid_commands)
    cannot_claim.extend(f"invalid evidence: {item}" for item in invalid_evidence)
    if scope_audit.get("status") != "in_scope":
        cannot_claim.append(
            f"Scope Guard returned {scope_audit.get('status', 'blocked')}"
        )
    if independent_review_recommended and independent_review["status"] == "self_review_fallback":
        cannot_claim.append(
            "independent review recommended but unavailable; self-review and "
            "targeted verification were used"
        )
    if independent_review_mandatory and not independent_review["pass_eligible"]:
        cannot_claim.append(
            "the user explicitly required independent review evidence"
        )
    statuses = {item["status"] for item in matrix}
    all_waived = bool(statuses) and statuses == {"waived_by_user"}
    if (
        security
        or "blocked" in statuses
        or scope_audit.get("status") != "in_scope"
    ):
        decision = "blocked"
    elif not command_items and not all_waived:
        decision = "unverified"
    elif failed or "partial" in statuses:
        decision = "partial"
    elif independent_review_mandatory and not independent_review["pass_eligible"]:
        decision = "unverified"
    elif not criteria or invalid_commands or invalid_evidence or "unverified" in statuses:
        decision = "unverified"
    elif "waived_by_user" in statuses:
        decision = "waived_by_user"
    elif statuses == {"pass"}:
        decision = "pass"
    else:
        decision = "unverified"
    if scope_audit.get("blocked_files"):
        reason = scope_audit.get("reason") or "scope_guard_blocked"
    elif scope_audit.get("out_of_scope_files"):
        reason = "out_of_scope_changed_files"
    elif security:
        reason = "invalid_or_untrusted_verification_evidence"
    elif independent_review_mandatory and not independent_review["pass_eligible"]:
        reason = "user_required_independent_review_missing"
    else:
        reason = ""
    result = {
        "completion_decision": decision,
        "verification_status": decision,
        "verification_context_sha256": context_sha256,
        "scope_session_id": _text(payload.get("scope_session_id")),
        "baseline_head_sha": _text(payload.get("baseline_head_sha")),
        "acceptance_matrix": matrix,
        "acceptance_mapping_source": _text(
            payload.get("acceptance_mapping_source")
        ),
        "command_results": list(commands.values()),
        "diagnostic_warnings": [
            warning
            for command in commands.values()
            for warning in command.get("warnings", [])
        ],
        "failed_commands": failed,
        "invalid_commands": invalid_commands,
        "security_violations": security,
        "accepted_evidence": list(evidence.values()),
        "rejected_evidence": rejected,
        "missing_evidence": [
            item
            for item in cannot_claim
            if "missing" in item or "no command_ids" in item or "no evidence_ids" in item
        ],
        "cannot_claim_done_reasons": cannot_claim,
        "path_violations": [],
        "actual_changed_files": actual_changed_files,
        "claimed_changed_files": claimed_changed_files,
        "scope_audit": scope_audit,
        "independent_review": independent_review,
        "independent_review_recommended": independent_review_recommended,
        "independent_review_mandatory": independent_review_mandatory,
        "independent_review_advisory": bool(
            independent_review_recommended
            and independent_review["status"] == "self_review_fallback"
        ),
    }
    if reason:
        result["reason"] = reason
    return result

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate verification gate JSON")
    parser.add_argument("--payload-json", required=True)
    args = parser.parse_args(argv)
    print(json.dumps(
        evaluate_verification_gate(json.loads(args.payload_json)),
        ensure_ascii=False,
        indent=2,
        sort_keys=True,
    ))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
