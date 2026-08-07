#!/usr/bin/env python3
"""Deterministic verification evidence and completion gate."""

from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path, PurePosixPath
import sys
from typing import Any, Mapping
import weakref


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
DIRTY_PATCH_WAIVER_DECISION = "accept_current_content_as_authoritative"
DIRTY_PATCH_WAIVER_FIELDS = (
    "file",
    "acceptance_id",
    "authorization_reference",
    "decision",
    "baseline_fingerprint",
    "current_fingerprint",
    "task_diff_sha256",
    "authorized_at",
)
_SCOPE_AUDIT_CAPABILITY_SENTINEL = object()
_INDEPENDENT_REVIEW_CAPABILITY_SENTINEL = object()
_ROUTE_REVIEW_ADMISSION_CAPABILITY_SENTINEL = object()


class _LiveScopeAuditCapability:
    __slots__ = ("__weakref__",)

    def __new__(cls, sentinel: object = None) -> "_LiveScopeAuditCapability":
        if sentinel is not _SCOPE_AUDIT_CAPABILITY_SENTINEL:
            raise TypeError(
                "live Scope audit capabilities are created only by Verification runtime"
            )
        return super().__new__(cls)

    def __reduce__(self) -> Any:
        raise TypeError("live Scope audit capabilities cannot be serialized")


_LIVE_SCOPE_AUDITS: weakref.WeakKeyDictionary[object, str] = (
    weakref.WeakKeyDictionary()
)


class _IndependentReviewCapability:
    __slots__ = ("__weakref__",)

    def __new__(cls, sentinel: object = None) -> "_IndependentReviewCapability":
        if sentinel is not _INDEPENDENT_REVIEW_CAPABILITY_SENTINEL:
            raise TypeError(
                "independent Review capabilities are created only by Verification runtime"
            )
        return super().__new__(cls)

    def __reduce__(self) -> Any:
        raise TypeError("independent Review capabilities cannot be serialized")


_INDEPENDENT_REVIEWS: weakref.WeakKeyDictionary[
    object, tuple[str, dict[str, Any]]
] = weakref.WeakKeyDictionary()


class _RouteReviewAdmissionCapability:
    __slots__ = ("__weakref__",)

    def __new__(cls, sentinel: object = None) -> "_RouteReviewAdmissionCapability":
        if sentinel is not _ROUTE_REVIEW_ADMISSION_CAPABILITY_SENTINEL:
            raise TypeError(
                "route Review admission capabilities are created only by Verification runtime"
            )
        return super().__new__(cls)

    def __reduce__(self) -> Any:
        raise TypeError("route Review admission capabilities cannot be serialized")


_ROUTE_REVIEW_ADMISSIONS: weakref.WeakKeyDictionary[
    object, tuple[str, dict[str, Any]]
] = weakref.WeakKeyDictionary()


def _inside(path: Path, base: Path) -> bool:
    try:
        path.resolve().relative_to(base.resolve())
        return True
    except ValueError:
        return False


def _path_violations(
    changed_files: list[str],
    allowed_paths: list[str],
    repository_root: str,
) -> list[str]:
    if not allowed_paths:
        return []
    root = Path(repository_root).resolve() if repository_root else Path.cwd().resolve()
    allowed = [
        path.resolve() if path.is_absolute() else (root / path).resolve()
        for path in (Path(raw) for raw in allowed_paths)
    ]
    violations: list[str] = []
    for raw in changed_files:
        candidate = (root / Path(*PurePosixPath(raw).parts)).resolve()
        if not any(candidate == base or _inside(candidate, base) for base in allowed):
            violations.append(raw)
    return violations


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


def _dirty_patch_waiver_context(
    payload: Mapping[str, Any],
) -> tuple[list[dict[str, str]], dict[str, str], list[str]]:
    """Return a bounded, patch-free projection of runtime-injected audit data."""

    raw_injected_errors = payload.get("dirty_patch_waiver_receipt_errors")
    errors = [
        _text(item)
        for item in _list(raw_injected_errors)
        if _text(item)
    ]
    if raw_injected_errors is not None and not isinstance(
        raw_injected_errors, list
    ):
        errors.append("dirty_patch_waiver_receipt_errors must be an array")
    raw_fingerprints = payload.get("current_file_fingerprints")
    current_file_fingerprints: dict[str, str] = {}
    if raw_fingerprints is None:
        raw_fingerprints = {}
    if not isinstance(raw_fingerprints, Mapping):
        errors.append("current_file_fingerprints must be an object")
    else:
        for raw_file, raw_fingerprint in raw_fingerprints.items():
            file = _text(raw_file)
            fingerprint = _text(raw_fingerprint)
            if not file or not fingerprint:
                errors.append(
                    "current_file_fingerprints must contain non-empty string pairs"
                )
                continue
            if file in current_file_fingerprints:
                errors.append(f"duplicate current fingerprint for {file}")
                continue
            current_file_fingerprints[file] = fingerprint

    raw_receipts = payload.get("dirty_patch_waivers")
    if raw_receipts is None:
        raw_receipts = []
    if not isinstance(raw_receipts, list):
        return [], dict(sorted(current_file_fingerprints.items())), [
            *errors,
            "dirty_patch_waivers must be an array",
        ]
    receipts: list[dict[str, str]] = []
    receipt_files: set[str] = set()
    actual_changed_files = {
        str(item) for item in _list(payload.get("actual_changed_files"))
    }
    for index, raw in enumerate(raw_receipts, start=1):
        if not isinstance(raw, Mapping):
            errors.append(f"dirty_patch_waivers[{index}] must be an object")
            continue
        receipt = {
            field: _text(raw.get(field))
            for field in DIRTY_PATCH_WAIVER_FIELDS
        }
        missing = [field for field, value in receipt.items() if not value]
        if missing:
            errors.append(
                f"dirty_patch_waivers[{index}] missing fields: "
                + ", ".join(missing)
            )
            continue
        file = receipt["file"]
        if file in receipt_files:
            errors.append(f"duplicate dirty patch waiver for {file}")
            continue
        receipt_files.add(file)
        if receipt["decision"] != DIRTY_PATCH_WAIVER_DECISION:
            errors.append(f"dirty patch waiver for {file} has invalid decision")
        if file not in actual_changed_files:
            errors.append(
                f"dirty patch waiver for {file} is not an actual changed file"
            )
        current_fingerprint = current_file_fingerprints.get(file)
        if (
            not current_fingerprint
            or receipt["current_fingerprint"] != current_fingerprint
        ):
            errors.append(
                f"dirty patch waiver current fingerprint mismatch for {file}"
            )
        receipts.append(receipt)
    if receipts and set(current_file_fingerprints) != actual_changed_files:
        errors.append(
            "current_file_fingerprints must exactly cover actual_changed_files "
            "when dirty patch waivers are present"
        )
    receipts.sort(key=lambda item: item["file"])
    return receipts, dict(sorted(current_file_fingerprints.items())), errors


def _verification_context_sha256(payload: Mapping[str, Any]) -> str:
    """Bind trusted command capabilities to cleaned live Scope waiver receipts."""

    base_sha256 = trusted_runner.verification_context_sha256(payload)
    route_binding = {
        "independent_review_required": payload.get("independent_review_required")
        is True,
        "independent_review_admission": payload.get(
            "independent_review_admission"
        ),
        "route_review_admission_enforced": payload.get(
            "route_review_admission_enforced"
        )
        is True,
    }
    receipts, current_file_fingerprints, errors = _dirty_patch_waiver_context(
        payload
    )
    preexisting_ignored_files = sorted(
        {
            _text(item)
            for item in _list(payload.get("preexisting_ignored_files"))
            if _text(item)
        }
    )
    if (
        not receipts
        and not current_file_fingerprints
        and not errors
        and not preexisting_ignored_files
        and not any(
            key in payload
            for key in (
                "independent_review_required",
                "independent_review_admission",
                "route_review_admission_enforced",
            )
        )
    ):
        return base_sha256
    return trusted_runner.canonical_json_sha256(
        {
            "domain": "wuyong-verification-context-route-review-v3",
            "base_verification_context_sha256": base_sha256,
            "route_review_binding": route_binding,
            "dirty_patch_waivers": receipts,
            "current_file_fingerprints": current_file_fingerprints,
            "dirty_patch_waiver_receipt_errors": errors,
            "preexisting_ignored_files": preexisting_ignored_files,
        }
    )


def _live_audit_waiver_projection(
    audit: Mapping[str, Any],
) -> tuple[list[dict[str, str]], dict[str, str]]:
    raw_receipts = audit.get("scope_audit_dirty_patch_waivers")
    if not isinstance(raw_receipts, list):
        raw_receipts = []
    receipts = [
        {
            field: _text(raw.get(field))
            for field in DIRTY_PATCH_WAIVER_FIELDS
        }
        for raw in raw_receipts
        if isinstance(raw, Mapping)
    ]
    receipts.sort(key=lambda item: item["file"])
    actual_files = {
        str(item) for item in _list(audit.get("actual_changed_files"))
    }
    actual_diff = audit.get("actual_diff")
    current_states = (
        (
            actual_diff.get("task_changed_file_states")
            or actual_diff.get("current_file_states")
        )
        if isinstance(actual_diff, Mapping)
        else {}
    )
    if not isinstance(current_states, Mapping):
        current_states = {}
    fingerprints = {
        file: _text(current_states.get(file, {}).get("fingerprint"))
        for file in actual_files
        if isinstance(current_states.get(file), Mapping)
        and _text(current_states.get(file, {}).get("fingerprint"))
    }
    return receipts, dict(sorted(fingerprints.items()))


def _issue_live_scope_audit_capability(
    audit: Mapping[str, Any],
    payload: Mapping[str, Any],
) -> object:
    """Mint a same-process capability only for the live audit projection."""

    if audit.get("status") != "in_scope":
        raise ValueError("live Scope audit must be in_scope")
    if _text(audit.get("scope_session_id")) != _text(
        payload.get("scope_session_id")
    ):
        raise ValueError("live Scope audit session mismatch")
    if _text(audit.get("scope_contract_sha256")) != _text(
        payload.get("scope_contract_sha256")
    ):
        raise ValueError("live Scope audit contract mismatch")
    receipts, fingerprints, errors = _dirty_patch_waiver_context(payload)
    audit_receipts, audit_fingerprints = _live_audit_waiver_projection(audit)
    payload_ignored = sorted(
        {
            _text(item)
            for item in _list(payload.get("preexisting_ignored_files"))
            if _text(item)
        }
    )
    audit_ignored = sorted(
        {
            _text(item)
            for item in _list(audit.get("preexisting_ignored_files"))
            if _text(item)
        }
    )
    if (
        errors
        or receipts != audit_receipts
        or fingerprints != audit_fingerprints
        or payload_ignored != audit_ignored
    ):
        raise ValueError("live Scope audit waiver projection mismatch")
    capability = _LiveScopeAuditCapability(_SCOPE_AUDIT_CAPABILITY_SENTINEL)
    _LIVE_SCOPE_AUDITS[capability] = _verification_context_sha256(payload)
    return capability


def _live_scope_audit_capability_valid(
    capability: object | None,
    payload: Mapping[str, Any],
) -> bool:
    return bool(
        capability is not None
        and _LIVE_SCOPE_AUDITS.get(capability)
        == _verification_context_sha256(payload)
    )


def _issue_independent_review_capability(
    payload: Mapping[str, Any],
    validation: Mapping[str, Any],
) -> object:
    """Mint a same-process capability after host provenance validation."""

    if payload.get("independent_review_required") is not True:
        raise ValueError("independent Review is not required by this contract")
    if (
        validation.get("pass_eligible") is not True
        or validation.get("status") != "pass"
        or validation.get("authority") != "trusted_in_process_host_factory"
    ):
        raise ValueError("trusted independent Review validation did not pass")
    reviewer = validation.get("reviewer_identity")
    implementer = validation.get("implementer_identity")
    if not isinstance(reviewer, Mapping) or not isinstance(implementer, Mapping):
        raise ValueError("independent Review identities are missing")
    metadata = {
        "status": "pass",
        "authority": "trusted_in_process_host_factory",
        "receipt_digest": _text(validation.get("receipt_digest")),
        "artifact_sha256": _text(validation.get("artifact_sha256")),
        "reviewer_identity": dict(reviewer),
        "implementer_identity": dict(implementer),
    }
    if not metadata["receipt_digest"] or not metadata["artifact_sha256"]:
        raise ValueError("independent Review evidence binding is incomplete")
    capability = _IndependentReviewCapability(
        _INDEPENDENT_REVIEW_CAPABILITY_SENTINEL
    )
    _INDEPENDENT_REVIEWS[capability] = (
        _verification_context_sha256(payload),
        metadata,
    )
    return capability


def _issue_route_review_admission_capability(
    payload: Mapping[str, Any],
    projection: Mapping[str, Any],
) -> object:
    required_fields = {
        "required",
        "primary_route_id",
        "policy_schema_version",
        "policy_sha256",
        "matched_trigger_ids",
        "policy_load_status",
        "policy_load_fail_closed_reason",
        "normalization_sources",
        "instruction_sha256",
    }
    if set(projection) != required_fields:
        raise ValueError("route Review admission projection shape is invalid")
    if payload.get("independent_review_admission") != dict(projection):
        raise ValueError("route Review admission projection is not bound to payload")
    if type(projection.get("required")) is not bool:
        raise ValueError("route Review admission required flag is invalid")
    if not _text(projection.get("primary_route_id")):
        raise ValueError("route Review admission primary route is invalid")
    for field in ("policy_sha256", "instruction_sha256"):
        if not _lower_hex(projection.get(field), {64}):
            raise ValueError(f"route Review admission {field} is invalid")
    if projection.get("policy_schema_version") != "wuyong-independent-review-policy/v1":
        raise ValueError("route Review admission policy version is invalid")
    if projection.get("policy_load_status") not in {"loaded", "fail_closed"}:
        raise ValueError("route Review admission policy status is invalid")
    for field in ("matched_trigger_ids", "normalization_sources"):
        value = projection.get(field)
        if not isinstance(value, list) or any(
            not isinstance(item, str) or not item for item in value
        ):
            raise ValueError(f"route Review admission {field} is invalid")
    capability = _RouteReviewAdmissionCapability(
        _ROUTE_REVIEW_ADMISSION_CAPABILITY_SENTINEL
    )
    _ROUTE_REVIEW_ADMISSIONS[capability] = (
        _verification_context_sha256(payload),
        dict(projection),
    )
    return capability


def _route_review_admission_capability_metadata(
    capability: object | None,
    payload: Mapping[str, Any],
) -> dict[str, Any] | None:
    if capability is None:
        return None
    bound = _ROUTE_REVIEW_ADMISSIONS.get(capability)
    if not bound or bound[0] != _verification_context_sha256(payload):
        return None
    return dict(bound[1])


def _independent_review_capability_metadata(
    capability: object | None,
    payload: Mapping[str, Any],
) -> dict[str, Any] | None:
    if capability is None:
        return None
    bound = _INDEPENDENT_REVIEWS.get(capability)
    if not bound or bound[0] != _verification_context_sha256(payload):
        return None
    return dict(bound[1])


def _command_records(
    items: list[Any],
    verification_context_sha256: str,
    evidence_items: list[Any],
    trusted_capabilities: Mapping[str, object],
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
        if output_captured is not True:
            reasons.append("output_captured must be true")
        if output_truncated is not False:
            reasons.append("output_truncated must be false")
        if not output_encoding:
            reasons.append("output_encoding missing")
        if oracle_status not in {"pass", "fail", "unverified"}:
            reasons.append("oracle_status must be pass, fail, or unverified")
        if not oracle_type:
            reasons.append("oracle_type missing")
        if "trusted_receipt" in raw:
            security.append(
                f"{command_id or f'<command-{index}>'}: serialized trusted receipts are not accepted"
            )
        capability = trusted_capabilities.get(command_id) if command_id else None
        verified_run: dict[str, Any] | None = None
        if capability is None:
            reasons.append("trusted host capability is unavailable; rerun verification")
        else:
            command_evidence = [
                item
                for item in evidence_items
                if isinstance(item, Mapping)
                and _text(item.get("command_id")) == command_id
            ]
            try:
                verified_run = trusted_runner.verify_trusted_run_capability(
                    capability,
                    expected_verification_context_sha256=verification_context_sha256,
                    command_id=command_id,
                    command=command,
                    returncode=returncode,
                    output_captured=output_captured,
                    output_truncated=output_truncated,
                    output_encoding=output_encoding,
                    oracle_status=oracle_status,
                    oracle_type=oracle_type,
                    evidence_items=command_evidence,
                )
            except trusted_runner.CapabilityUnavailableError as exc:
                reasons.append(str(exc))
            except trusted_runner.CapabilitySecurityError as exc:
                security.append(f"{command_id or f'<command-{index}>'}: {exc}")
            except trusted_runner.TrustedRunnerError as exc:
                reasons.append(str(exc))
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
        if reasons:
            record["reasons"] = reasons
            invalid.extend(f"{record['command_id']}: {reason}" for reason in reasons)
        if not reasons and not command_security and verified_run is not None:
            trusted_evidence[command_id] = {
                item["evidence_id"]: dict(item)
                for item in verified_run["evidence"]
            }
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


def evaluate_verification_gate(
    payload: dict[str, Any],
    *,
    trusted_capabilities: Mapping[str, object] | None = None,
    live_scope_audit_capability: object | None = None,
    independent_review_capability: object | None = None,
    route_review_admission_capability: object | None = None,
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
    allowed_paths = [str(item) for item in _list(payload.get("allowed_paths"))]
    (
        dirty_patch_waivers,
        current_file_fingerprints,
        dirty_patch_waiver_errors,
    ) = _dirty_patch_waiver_context(payload)
    live_scope_audit = _live_scope_audit_capability_valid(
        live_scope_audit_capability,
        payload,
    )
    live_dirty_patch_waivers = bool(dirty_patch_waivers and live_scope_audit)
    independent_review = _independent_review_capability_metadata(
        independent_review_capability,
        payload,
    )
    route_review_admission = _route_review_admission_capability_metadata(
        route_review_admission_capability,
        payload,
    )
    independent_review_required = bool(
        payload.get("independent_review_required") is True
        or (
            isinstance(route_review_admission, Mapping)
            and route_review_admission.get("required") is True
        )
    )
    # Completion always requires the Host router's same-process authority.
    # The serialized flag remains context-bound diagnostic data, not a switch.
    route_review_admission_enforced = True
    scope_payload = {
        "primary_goal": _text(payload.get("primary_goal")) or "verification scope audit",
        "acceptance": criteria,
        "expected_write_paths": _list(payload.get("expected_write_paths")),
        "expected_write_roots": _list(payload.get("expected_write_roots")),
        "no_touch": _list(payload.get("no_touch")),
        "preexisting_dirty_files": _list(payload.get("preexisting_dirty_files")),
        "authorized_dirty_files": _list(payload.get("authorized_dirty_files")),
        "authorized_dirty_file_reason": payload.get("authorized_dirty_file_reason") or {},
        "authorized_scope_expansions": _list(
            payload.get("authorized_scope_expansions")
        ),
        "scope_expansion_authorizations": _list(
            payload.get("scope_expansion_authorizations")
        ),
        "actual_changed_files": actual_changed_files,
        "claimed_changed_files": claimed_changed_files,
        "change_scope_map": _list(payload.get("change_scope_map")),
        "dirty_patch_preservation": payload.get("dirty_patch_preservation") or {},
        "dirty_patch_waivers": (
            dirty_patch_waivers if live_dirty_patch_waivers else []
        ),
        "baseline_file_fingerprints": {
            item["file"]: item["baseline_fingerprint"]
            for item in (
                dirty_patch_waivers if live_dirty_patch_waivers else []
            )
        },
        "current_file_fingerprints": current_file_fingerprints,
        "task_diff_sha256": _text(payload.get("task_diff_sha256")),
        "renamed_files": _list(payload.get("renamed_files")),
        "path_authorizations": _list(payload.get("path_authorizations")),
        "case_sensitive": payload.get("case_sensitive", True),
    }
    if "change_budget" in payload:
        scope_payload["change_budget"] = payload.get("change_budget")
    try:
        scope_audit = scope_guard.evaluate_scope_lock(
            scope_payload,
            trusted_preexisting_ignored_files=(
                _list(payload.get("preexisting_ignored_files"))
                if live_scope_audit
                else []
            ),
        )
    except (TypeError, ValueError) as exc:
        scope_audit = {
            "status": "blocked",
            "reason": "invalid_scope_lock",
            "detail": str(exc),
            "unmapped_changed_files": [],
            "blocked_files": actual_changed_files,
            "scope_expansion_required_files": [],
            "out_of_scope_files": [],
            "unreported_actual_files": [],
            "claimed_but_unchanged_files": [],
        }
    if dirty_patch_waiver_errors:
        scope_audit = {
            **scope_audit,
            "status": "blocked",
            "reason": "dirty_patch_waiver_receipt_mismatch",
            "detail": list(dirty_patch_waiver_errors),
            "blocked_files": actual_changed_files,
        }
    if dirty_patch_waivers and not live_dirty_patch_waivers:
        scope_audit = {
            **scope_audit,
            "status": "blocked",
            "reason": "dirty_patch_waiver_live_audit_required",
            "blocked_files": actual_changed_files,
        }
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
        context_sha256,
        evidence_items,
        trusted_capabilities or {},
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
    path_violations = _path_violations(
        actual_changed_files,
        allowed_paths,
        _text(payload.get("repository_root")),
    )
    if path_violations:
        cannot_claim.append("actual_changed_files outside allowed_paths")
    if scope_audit.get("status") != "in_scope":
        cannot_claim.append(
            f"Scope Guard returned {scope_audit.get('status', 'blocked')}"
        )
    if dirty_patch_waivers:
        cannot_claim.append(
            "dirty patch waiver accepts current content but does not prove "
            "the original patch was preserved"
        )
    if independent_review_required and independent_review is None:
        cannot_claim.append(
            "required independent high-risk Review lacks a trusted host capability"
        )
    if route_review_admission_enforced and route_review_admission is None:
        cannot_claim.append(
            "low/high-risk Review admission lacks a trusted Host route capability"
        )
    statuses = {item["status"] for item in matrix}
    all_waived = bool(statuses) and statuses == {"waived_by_user"}
    if (
        path_violations
        or security
        or "blocked" in statuses
        or scope_audit.get("status") != "in_scope"
    ):
        decision = "blocked"
    elif not command_items and not all_waived:
        decision = "unverified"
    elif failed or "partial" in statuses:
        decision = "partial"
    elif route_review_admission_enforced and route_review_admission is None:
        decision = "unverified"
    elif independent_review_required and independent_review is None:
        decision = "unverified"
    elif not criteria or invalid_commands or invalid_evidence or "unverified" in statuses:
        decision = "unverified"
    elif "waived_by_user" in statuses or dirty_patch_waivers:
        decision = "waived_by_user"
    elif statuses == {"pass"}:
        decision = "pass"
    else:
        decision = "unverified"
    if scope_audit.get("reason") == "changed_file_claim_mismatch":
        reason = "changed_file_claim_mismatch"
    elif scope_audit.get("unmapped_changed_files"):
        reason = "unmapped_changed_files"
    elif scope_audit.get("blocked_files"):
        reason = scope_audit.get("reason") or "scope_guard_blocked"
    elif scope_audit.get("scope_expansion_required_files"):
        reason = "material_scope_expansion_requires_authorization"
    elif scope_audit.get("out_of_scope_files"):
        reason = "out_of_scope_changed_files"
    elif path_violations:
        reason = "actual_changed_files_outside_allowed_paths"
    elif security:
        reason = "invalid_or_untrusted_verification_evidence"
    elif route_review_admission_enforced and route_review_admission is None:
        reason = "route_review_admission_missing"
    elif independent_review_required and independent_review is None:
        reason = "independent_review_required"
    else:
        reason = ""
    result = {
        "completion_decision": decision,
        "verification_status": decision,
        "verification_context_sha256": context_sha256,
        "scope_session_id": _text(payload.get("scope_session_id")),
        "baseline_head_sha": _text(payload.get("baseline_head_sha")),
        "acceptance_matrix": matrix,
        "command_results": list(commands.values()),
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
        "path_violations": path_violations,
        "actual_changed_files": actual_changed_files,
        "claimed_changed_files": claimed_changed_files,
        "dirty_patch_waivers": (
            dirty_patch_waivers if live_dirty_patch_waivers else []
        ),
        "waived_dirty_files": [
            item["file"]
            for item in (
                dirty_patch_waivers if live_dirty_patch_waivers else []
            )
        ],
        "current_file_fingerprints": current_file_fingerprints,
        "scope_audit": scope_audit,
        "independent_review": (
            independent_review
            if independent_review is not None
            else {
                "status": "missing" if independent_review_required else "not_required",
                "authority": "missing" if independent_review_required else "not_required",
            }
        ),
        "independent_review_required": independent_review_required,
        "route_review_admission": (
            route_review_admission
            if route_review_admission is not None
            else (
                {"status": "missing", "authority": "missing"}
                if route_review_admission_enforced
                else {"status": "not_enforced", "authority": "direct_gate_test"}
            )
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
