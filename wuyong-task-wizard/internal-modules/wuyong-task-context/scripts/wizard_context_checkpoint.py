#!/usr/bin/env python3
"""Persist an admitted managed-workflow checkpoint into project context.

The driver consumes both the current Wizard managed route packet and the
``workflow_wizard_bridge admit-route`` result.  Direct execution and a valid
control-only decision are the only successful no-ops; they do not inspect
snapshot/state inputs or create context directories.  A blocked route or any
non-admitted managed-route inconsistency fails closed with exit code 3 and
zero writes.  An admitted managed route receives an exclusive first save or
an exact compare-and-swap update through ``project_context_snapshot``.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import re
import stat
import sys
from pathlib import Path, PurePosixPath
from typing import Any

import project_context_snapshot as snapshot_engine
import secure_control_file


DRIVER_SCHEMA_VERSION = "wuyong-wizard-context-checkpoint/v3"
CHECKPOINT_ADMISSION_SCHEMA_VERSION = "wuyong-checkpoint-admission/v1"
WORKFLOW_BINDING_SCHEMA_VERSION = "wuyong-workflow-checkpoint-binding/v1"
MAX_CONTROL_PACKET_BYTES = 2 * 1024 * 1024
MAX_WORKFLOW_STATE_BYTES = 16 * 1024 * 1024
MAX_WORKFLOW_STATE_JSON_NODES = 100_000
MAX_WORKFLOW_STATE_JSON_DEPTH = 64
SAFE_IDENTIFIER_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z")
DIGEST_PATTERN = re.compile(r"[0-9a-f]{64}\Z")
MANAGED_WORKFLOW_STATUSES = {"contract-required", "full-runtime"}
BASE_REQUIRED_BOUNDARIES = frozenset(
    {
        "slice_id",
        "primary_goal",
        "primary_output",
        "allowed_reads",
        "allowed_writes",
        "allowed_files",
        "no_touch",
        "max_change_budget",
        "verification_command",
        "done_when",
        "stop_when",
        "evidence_required",
        "policy_decision",
    }
)
BEHAVIOR_WRITE_BOUNDARY = "test_oracle_contract"
WORKFLOW_ADMISSION_FIELDS = {
    "status",
    "executes_workflow",
    "spawns_agents",
    "writes_artifacts",
    "workflow_control_decision",
}
CHECKPOINT_ADMISSION_FIELDS = {
    "schema_version",
    "project_slug",
    "implementation_root_sha256",
    "task_id",
    "route_id",
    "route_sha256",
    "slice_id",
    "slice_contract_sha256",
    "intent_sha256",
    "decision_sha256",
    "binding_sha256",
}
CHECKPOINT_ADMISSION_CORE_FIELDS = CHECKPOINT_ADMISSION_FIELDS - {"binding_sha256"}
CHECKPOINT_HASH_DOMAINS = {
    "implementation_root_sha256": (
        "wuyong-checkpoint-admission/v1:implementation-root"
    ),
    "route_sha256": "wuyong-checkpoint-admission/v1:route",
    "decision_sha256": "wuyong-checkpoint-admission/v1:decision",
    "binding_sha256": "wuyong-checkpoint-admission/v1:binding",
}
WORKFLOW_DECISION_FIELDS = {
    "status",
    "reason",
    "boundary_status",
    "required_boundaries",
    "missing_boundaries",
    "materialized_work_unit_count",
    "compile_required",
    "foundation_required",
    "artifact_persistence_required",
    "workflow_control_execution_ready",
    "serial_critical_section",
    "workflow_admission_version",
}
WORKFLOW_BINDING_FIELDS = {
    "binding_schema_version",
    "workflow_id",
    "run_id",
    "slice_id",
    "workflow_control_status",
    "checkpoint_admission_sha256",
}


class CheckpointDriverError(Exception):
    """A fail-closed route, admission, or checkpoint contract failure."""


class CheckpointBlockedError(CheckpointDriverError):
    """A valid control packet which blocks checkpoint execution."""


def _strict_json_object(raw: str, label: str) -> dict[str, Any]:
    def reject_duplicate_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise CheckpointDriverError(f"{label} contains duplicate JSON key: {key}")
            result[key] = value
        return result

    try:
        parsed = json.loads(
            raw,
            object_pairs_hook=reject_duplicate_pairs,
            parse_constant=lambda value: (_ for _ in ()).throw(
                CheckpointDriverError(f"{label} contains non-finite JSON value: {value}")
            ),
        )
    except CheckpointDriverError:
        raise
    except (json.JSONDecodeError, RecursionError, TypeError, ValueError) as exc:
        raise CheckpointDriverError(f"{label} is not valid JSON") from exc
    if not isinstance(parsed, dict):
        raise CheckpointDriverError(f"{label} must contain a JSON object")
    return parsed


def _canonical_json(value: Any, label: str) -> str:
    try:
        return json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError, RecursionError) as exc:
        raise CheckpointBlockedError(
            f"{label} must contain only finite JSON-compatible values"
        ) from exc


def _domain_digest(domain: str, value: Any, label: str) -> str:
    encoded = (
        domain.encode("utf-8")
        + b"\0"
        + _canonical_json(value, label).encode("utf-8")
    )
    return hashlib.sha256(encoded).hexdigest()


def _require_secure_regular_file_read_platform(subject: str) -> None:
    if os.name == "nt":
        return
    missing: list[str] = []
    for name in ("O_DIRECTORY", "O_NOFOLLOW", "O_NONBLOCK"):
        if not hasattr(os, name):
            missing.append(name)
    supports_dir_fd = getattr(os, "supports_dir_fd", set())
    supports_follow_symlinks = getattr(os, "supports_follow_symlinks", set())
    if os.open not in supports_dir_fd:
        missing.append("open(dir_fd)")
    if os.stat not in supports_dir_fd:
        missing.append("stat(dir_fd)")
    if os.stat not in supports_follow_symlinks:
        missing.append("stat(follow_symlinks)")
    if missing:
        raise CheckpointDriverError(
            f"secure {subject} reads are unsupported on this platform: "
            + ", ".join(missing)
        )


def _canonical_absolute_file_parts(
    path_value: str,
    label: str,
) -> tuple[str, ...]:
    if not isinstance(path_value, str) or not path_value or "\x00" in path_value:
        raise CheckpointDriverError(f"{label} input path must be non-empty")
    expanded = os.path.expanduser(path_value)
    absolute = (
        expanded
        if os.path.isabs(expanded)
        else os.path.join(os.getcwd(), expanded)
    )
    canonical = os.path.normpath(absolute)
    if absolute != canonical:
        raise CheckpointDriverError(
            f"{label} input path must use canonical absolute path syntax"
        )
    path = Path(canonical)
    if not path.is_absolute() or len(path.parts) < 2:
        raise CheckpointDriverError(f"{label} input path must name a file")
    if any(part in {"", ".", ".."} for part in path.parts[1:]):
        raise CheckpointDriverError(
            f"{label} input path cannot contain empty, '.' or '..' segments"
        )
    return tuple(path.parts[1:])


def _directory_identity(item: os.stat_result) -> tuple[int, int]:
    return item.st_dev, item.st_ino


def _read_bounded_regular_file(path_value: str, label: str) -> str:
    _require_secure_regular_file_read_platform("control packet")
    if os.name == "nt":
        try:
            return secure_control_file.read_secure_text(
                path_value,
                limit=MAX_CONTROL_PACKET_BYTES,
                label=f"{label} input",
            )
        except secure_control_file.SecureControlFileError as exc:
            raise CheckpointDriverError(str(exc)) from exc
    parts = _canonical_absolute_file_parts(path_value, label)
    directory_descriptors: list[int] = []
    directory_links: list[tuple[int, str, int, tuple[int, int]]] = []
    file_descriptor: int | None = None
    try:
        root_descriptor = os.open(os.sep, _directory_open_flags())
        directory_descriptors.append(root_descriptor)
        parent_descriptor = root_descriptor
        for part in parts[:-1]:
            path_before = os.stat(
                part,
                dir_fd=parent_descriptor,
                follow_symlinks=False,
            )
            child_descriptor = os.open(
                part,
                _directory_open_flags(),
                dir_fd=parent_descriptor,
            )
            directory_descriptors.append(child_descriptor)
            opened = os.fstat(child_descriptor)
            if (
                not stat.S_ISDIR(path_before.st_mode)
                or not stat.S_ISDIR(opened.st_mode)
                or _directory_identity(path_before) != _directory_identity(opened)
            ):
                raise CheckpointDriverError(
                    f"{label} input parent changed during secure open"
                )
            directory_links.append(
                (
                    parent_descriptor,
                    part,
                    child_descriptor,
                    _directory_identity(opened),
                )
            )
            parent_descriptor = child_descriptor

        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        if hasattr(os, "O_CLOEXEC"):
            flags |= os.O_CLOEXEC
        file_descriptor = os.open(parts[-1], flags, dir_fd=parent_descriptor)
        opened_before = os.fstat(file_descriptor)
        path_before = os.stat(
            parts[-1],
            dir_fd=parent_descriptor,
            follow_symlinks=False,
        )
        if (
            not stat.S_ISREG(opened_before.st_mode)
            or not stat.S_ISREG(path_before.st_mode)
        ):
            raise CheckpointDriverError(f"{label} input must be a regular file")
        if _file_identity(opened_before) != _file_identity(path_before):
            raise CheckpointDriverError(
                f"{label} input changed or was replaced during secure open"
            )
        if opened_before.st_size > MAX_CONTROL_PACKET_BYTES:
            raise CheckpointDriverError(
                f"{label} input exceeds {MAX_CONTROL_PACKET_BYTES} bytes"
            )
        chunks: list[bytes] = []
        remaining = MAX_CONTROL_PACKET_BYTES + 1
        while remaining > 0:
            chunk = os.read(file_descriptor, min(64 * 1024, remaining))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        encoded = b"".join(chunks)
        if len(encoded) > MAX_CONTROL_PACKET_BYTES:
            raise CheckpointDriverError(
                f"{label} input exceeds {MAX_CONTROL_PACKET_BYTES} bytes"
            )
        opened_after = os.fstat(file_descriptor)
        path_after = os.stat(
            parts[-1],
            dir_fd=parent_descriptor,
            follow_symlinks=False,
        )
        if (
            _file_identity(opened_before) != _file_identity(opened_after)
            or _file_identity(opened_after) != _file_identity(path_after)
        ):
            raise CheckpointDriverError(
                f"{label} input changed or was replaced during secure read"
            )
        for (
            ancestor_descriptor,
            part,
            child_descriptor,
            identity_before,
        ) in reversed(directory_links):
            child_after = os.fstat(child_descriptor)
            path_after = os.stat(
                part,
                dir_fd=ancestor_descriptor,
                follow_symlinks=False,
            )
            if (
                not stat.S_ISDIR(child_after.st_mode)
                or not stat.S_ISDIR(path_after.st_mode)
                or identity_before != _directory_identity(child_after)
                or identity_before != _directory_identity(path_after)
            ):
                raise CheckpointDriverError(
                    f"{label} input parent changed or was replaced during secure read"
                )
        try:
            return encoded.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise CheckpointDriverError(f"{label} input is not valid UTF-8") from exc
    except CheckpointDriverError:
        raise
    except OSError as exc:
        raise CheckpointDriverError(f"cannot securely read {label} input") from exc
    finally:
        if file_descriptor is not None:
            os.close(file_descriptor)
        for descriptor in reversed(directory_descriptors):
            os.close(descriptor)


def _read_json_source(
    inline: str | None,
    file_path: str | None,
    *,
    label: str,
) -> dict[str, Any]:
    if (inline is None) == (file_path is None):
        raise CheckpointDriverError(
            f"provide exactly one inline or file source for {label}"
        )
    raw = inline if inline is not None else _read_bounded_regular_file(str(file_path), label)
    if len(raw.encode("utf-8")) > MAX_CONTROL_PACKET_BYTES:
        raise CheckpointDriverError(
            f"{label} input exceeds {MAX_CONTROL_PACKET_BYTES} bytes"
        )
    return _strict_json_object(raw, label)


def _validate_event(event: str) -> str:
    if not isinstance(event, str) or not SAFE_IDENTIFIER_PATTERN.fullmatch(event):
        raise CheckpointDriverError(
            "checkpoint event must be a safe 1-128 character identifier"
        )
    return event


def _route_id(route: dict[str, Any]) -> str | None:
    route_id = route.get("primary_route_id")
    return (
        route_id
        if isinstance(route_id, str) and SAFE_IDENTIFIER_PATTERN.fullmatch(route_id)
        else None
    )


def _validate_satisfied_admission_v2(
    decision: dict[str, Any],
    *,
    decision_status: str,
) -> None:
    if decision.get("workflow_admission_version") != "v2":
        raise CheckpointBlockedError("workflow-admission-version-not-v2")
    if decision.get("boundary_status") != "satisfied":
        raise CheckpointBlockedError("workflow-boundary-not-satisfied")
    if decision.get("missing_boundaries") != []:
        raise CheckpointBlockedError("workflow-boundaries-missing-or-inconsistent")

    required = decision.get("required_boundaries")
    if (
        not isinstance(required, list)
        or not required
        or any(not isinstance(item, str) or not item for item in required)
        or len(required) != len(set(required))
        or required != sorted(required)
    ):
        raise CheckpointBlockedError("workflow-required-boundaries-not-canonical")
    required_set = frozenset(required)
    if required_set not in {
        BASE_REQUIRED_BOUNDARIES,
        BASE_REQUIRED_BOUNDARIES | {BEHAVIOR_WRITE_BOUNDARY},
    }:
        raise CheckpointBlockedError("workflow-required-boundaries-not-canonical")

    materialized_count = decision.get("materialized_work_unit_count")
    if (
        isinstance(materialized_count, bool)
        or not isinstance(materialized_count, int)
        or materialized_count < 0
    ):
        raise CheckpointBlockedError("workflow-materialized-work-unit-count-invalid")
    if decision_status == "control-only" and materialized_count >= 2:
        raise CheckpointBlockedError(
            "workflow-control-status-inconsistent-with-work-unit-count"
        )
    if not isinstance(decision.get("serial_critical_section"), bool):
        raise CheckpointBlockedError("workflow-serial-critical-section-invalid")


def _checkpoint_authorization(
    route: dict[str, Any],
    admission: dict[str, Any],
) -> tuple[str | None, str | None, str, dict[str, Any] | None]:
    """Return route id, managed status, reason, and a bound admission envelope."""

    route_id = _route_id(route)
    if route.get("status") != "ok":
        raise CheckpointBlockedError("route-not-ok")
    if route_id is None:
        raise CheckpointBlockedError("route-primary-id-missing")

    managed_route = (
        route.get("execution_mode") == "managed-workflow"
        and route.get("workflow_control_required") is True
        and route.get("task_persistence_required") is True
        and route.get("runtime_artifacts") == "project-local-on-admission"
    )
    direct_route = (
        route.get("execution_mode") == "direct-execution"
        and route.get("workflow_control_required") is False
        and route.get("task_persistence_required") is False
        and route.get("runtime_artifacts") == "none"
    )
    if direct_route:
        return route_id, None, "direct-execution", None
    if not managed_route:
        raise CheckpointBlockedError("route-execution-contract-inconsistent")
    policy_decision = route.get("policy_decision")
    if (
        not isinstance(policy_decision, dict)
        or policy_decision.get("decision") != "allow"
        or policy_decision.get("authorization_source")
        != "explicit-user-engineering-request"
        or policy_decision.get("scope") != "current-repository-only"
    ):
        raise CheckpointBlockedError("route-policy-decision-not-allow")
    required_route_skills = route.get("required_route_skills")
    if (
        not isinstance(required_route_skills, list)
        or any(not isinstance(item, str) for item in required_route_skills)
        or "wuyong-workflow-runtime" not in required_route_skills
    ):
        raise CheckpointBlockedError("route-workflow-runtime-skill-not-required")
    can_write_by_default = route.get("can_write_by_default")
    if not isinstance(can_write_by_default, bool):
        raise CheckpointBlockedError("route-write-capability-invalid")

    admission_fields = set(admission)
    if (
        admission_fields != WORKFLOW_ADMISSION_FIELDS
        and admission_fields
        != WORKFLOW_ADMISSION_FIELDS | {"checkpoint_admission"}
    ):
        raise CheckpointBlockedError(
            "workflow-admission-wrapper-fields-incomplete-or-unknown"
        )
    if admission.get("status") != "workflow_control_decided":
        raise CheckpointBlockedError("workflow-control-not-decided")
    for field in ("executes_workflow", "spawns_agents", "writes_artifacts"):
        if admission.get(field) is not False:
            raise CheckpointBlockedError(f"workflow-admission-wrapper-{field}-not-false")
    decision = admission.get("workflow_control_decision")
    if not isinstance(decision, dict):
        raise CheckpointBlockedError("workflow-control-decision-missing")
    if set(decision) != WORKFLOW_DECISION_FIELDS:
        raise CheckpointBlockedError(
            "workflow-control-decision-fields-incomplete-or-unknown"
        )
    if (
        not isinstance(decision.get("reason"), str)
        or not decision["reason"].strip()
    ):
        raise CheckpointBlockedError("workflow-control-decision-reason-invalid")

    decision_status = decision.get("status")
    if decision_status == "blocked":
        raise CheckpointBlockedError("workflow-control-blocked")
    if decision_status not in MANAGED_WORKFLOW_STATUSES | {"control-only"}:
        raise CheckpointBlockedError("workflow-control-status-not-supported")
    _validate_satisfied_admission_v2(
        decision,
        decision_status=str(decision_status),
    )
    if (
        can_write_by_default
        and BEHAVIOR_WRITE_BOUNDARY
        not in set(decision["required_boundaries"])
    ):
        raise CheckpointBlockedError(
            "behavior-write-route-test-oracle-contract-missing"
        )

    if decision_status == "control-only":
        if decision.get("compile_required") is not False:
            raise CheckpointBlockedError("control-only-compile-gate-invalid")
        if decision.get("foundation_required") is not False:
            raise CheckpointBlockedError("control-only-foundation-gate-invalid")
        if decision.get("artifact_persistence_required") is not False:
            raise CheckpointBlockedError("control-only-persistence-gate-invalid")
        if decision.get("workflow_control_execution_ready") is not True:
            raise CheckpointBlockedError("workflow-control-not-ready")
        return route_id, None, "workflow-control-only", None

    if decision.get("compile_required") is not True:
        raise CheckpointBlockedError("workflow-compile-gate-not-satisfied")
    expected_foundation = decision_status == "full-runtime"
    if decision.get("foundation_required") is not expected_foundation:
        raise CheckpointBlockedError(
            "workflow-foundation-gate-inconsistent-with-status"
        )
    if decision.get("artifact_persistence_required") is not True:
        raise CheckpointBlockedError("artifact-persistence-gate-not-satisfied")
    if decision.get("workflow_control_execution_ready") is not True:
        raise CheckpointBlockedError("workflow-control-not-ready")
    checkpoint_admission = admission.get("checkpoint_admission")
    if not isinstance(checkpoint_admission, dict):
        raise CheckpointBlockedError(
            "managed-workflow-checkpoint-admission-missing-or-invalid"
        )
    return (
        route_id,
        str(decision_status),
        "managed-workflow-admitted",
        checkpoint_admission,
    )


def _no_op_result(
    *,
    route_id: str | None,
    reason: str,
    event: str,
    project_slug: str,
    task_id: str,
) -> dict[str, Any]:
    return {
        "status": "not_required",
        "checkpoint_driver_schema": DRIVER_SCHEMA_VERSION,
        "checkpoint_status": "not-required",
        "checkpoint_event": event,
        "project_slug": project_slug,
        "task_id": task_id,
        "route_id": route_id,
        "reason": reason,
        "write_performed": False,
    }


def _validate_checkpoint_admission(
    checkpoint_admission: dict[str, Any],
    *,
    route: dict[str, Any],
    route_id: str,
    decision: dict[str, Any],
    project_slug: str,
    task_id: str,
    implementation_root: Path,
) -> dict[str, str]:
    if set(checkpoint_admission) != CHECKPOINT_ADMISSION_FIELDS:
        raise CheckpointBlockedError(
            "checkpoint-admission-fields-incomplete-or-unknown"
        )
    if (
        checkpoint_admission.get("schema_version")
        != CHECKPOINT_ADMISSION_SCHEMA_VERSION
    ):
        raise CheckpointBlockedError("checkpoint-admission-schema-version-invalid")

    normalized: dict[str, str] = {
        "schema_version": CHECKPOINT_ADMISSION_SCHEMA_VERSION,
    }
    for field in ("project_slug", "task_id", "route_id", "slice_id"):
        value = checkpoint_admission.get(field)
        if not isinstance(value, str) or not SAFE_IDENTIFIER_PATTERN.fullmatch(value):
            raise CheckpointBlockedError(
                f"checkpoint-admission-{field.replace('_', '-')}-invalid"
            )
        normalized[field] = value
    for field in (
        "implementation_root_sha256",
        "route_sha256",
        "slice_contract_sha256",
        "intent_sha256",
        "decision_sha256",
        "binding_sha256",
    ):
        value = checkpoint_admission.get(field)
        if not isinstance(value, str) or not DIGEST_PATTERN.fullmatch(value):
            raise CheckpointBlockedError(
                f"checkpoint-admission-{field.replace('_', '-')}-invalid"
            )
        normalized[field] = value

    if normalized["project_slug"] != project_slug:
        raise CheckpointBlockedError("checkpoint-admission-project-slug-mismatch")
    if normalized["task_id"] != task_id:
        raise CheckpointBlockedError("checkpoint-admission-task-id-mismatch")
    if normalized["route_id"] != route_id:
        raise CheckpointBlockedError("checkpoint-admission-route-id-mismatch")

    expected_root_digest = _domain_digest(
        CHECKPOINT_HASH_DOMAINS["implementation_root_sha256"],
        str(implementation_root),
        "canonical implementation root",
    )
    if normalized["implementation_root_sha256"] != expected_root_digest:
        raise CheckpointBlockedError(
            "checkpoint-admission-implementation-root-digest-mismatch"
        )
    expected_route_digest = _domain_digest(
        CHECKPOINT_HASH_DOMAINS["route_sha256"],
        route,
        "route packet",
    )
    if normalized["route_sha256"] != expected_route_digest:
        raise CheckpointBlockedError("checkpoint-admission-route-digest-mismatch")
    expected_decision_digest = _domain_digest(
        CHECKPOINT_HASH_DOMAINS["decision_sha256"],
        decision,
        "workflow control decision",
    )
    if normalized["decision_sha256"] != expected_decision_digest:
        raise CheckpointBlockedError("checkpoint-admission-decision-digest-mismatch")

    binding_core = {
        field: normalized[field]
        for field in CHECKPOINT_ADMISSION_CORE_FIELDS
    }
    expected_binding_digest = _domain_digest(
        CHECKPOINT_HASH_DOMAINS["binding_sha256"],
        binding_core,
        "checkpoint admission binding core",
    )
    if normalized["binding_sha256"] != expected_binding_digest:
        raise CheckpointBlockedError("checkpoint-admission-binding-digest-mismatch")
    return normalized


def _derive_workflow_binding(
    state_relative_path: str,
    *,
    workflow_control_status: str,
    checkpoint_admission: dict[str, str],
) -> tuple[str, tuple[str, ...], dict[str, str]]:
    value = state_relative_path
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise CheckpointBlockedError(
            "state_relative_path must be a non-empty project-relative path"
        )
    if "\x00" in value or "\\" in value or "//" in value:
        raise CheckpointBlockedError(
            "state_relative_path must use safe project-relative POSIX syntax"
        )
    if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", value):
        raise CheckpointBlockedError(
            "state_relative_path cannot contain a URI scheme or drive prefix"
        )
    path = PurePosixPath(value)
    if path.is_absolute() or value in {".", ".."}:
        raise CheckpointBlockedError(
            "state_relative_path cannot be absolute or a traversal path"
        )
    if any(part in {"", ".", ".."} for part in path.parts):
        raise CheckpointBlockedError(
            "state_relative_path cannot contain empty, '.' or '..' segments"
        )
    if value != path.as_posix():
        raise CheckpointBlockedError(
            "state_relative_path must use canonical project-relative POSIX syntax"
        )
    if (
        len(path.parts) != 7
        or path.parts[:3] != ("codex_artifact", "aiskill-runtime", "runs")
        or path.parts[4] != "workflows"
        or path.parts[6] != "workflow-state.json"
    ):
        raise CheckpointBlockedError(
            "state_relative_path must use the canonical workflow namespace: "
            "codex_artifact/aiskill-runtime/runs/<run_id>/workflows/"
            "<workflow_id>/workflow-state.json"
        )
    run_id = path.parts[3]
    workflow_id = path.parts[5]
    for field, identifier in (
        ("run_id", run_id),
        ("workflow_id", workflow_id),
    ):
        if not SAFE_IDENTIFIER_PATTERN.fullmatch(identifier):
            raise CheckpointBlockedError(
                f"state_relative_path {field} must be a safe 1-128 character identifier"
            )
    binding = {
        "binding_schema_version": WORKFLOW_BINDING_SCHEMA_VERSION,
        "workflow_id": workflow_id,
        "run_id": run_id,
        "slice_id": checkpoint_admission["slice_id"],
        "workflow_control_status": workflow_control_status,
        "checkpoint_admission_sha256": checkpoint_admission["binding_sha256"],
    }
    return value, path.parts, binding


def _validate_supplied_workflow_binding(
    supplied: dict[str, Any] | None,
    derived: dict[str, str],
) -> None:
    if supplied is None:
        return
    keys = set(supplied)
    missing = sorted(WORKFLOW_BINDING_FIELDS - keys)
    unexpected = sorted(keys - WORKFLOW_BINDING_FIELDS)
    if missing:
        raise CheckpointBlockedError(
            "supplied workflow binding is missing required fields: "
            + ", ".join(missing)
        )
    if unexpected:
        raise CheckpointBlockedError(
            "supplied workflow binding contains forbidden fields: "
            + ", ".join(unexpected)
        )
    mismatched = sorted(
        field
        for field in WORKFLOW_BINDING_FIELDS
        if supplied.get(field) != derived[field]
    )
    if mismatched:
        raise CheckpointBlockedError(
            "supplied workflow binding conflicts with derived binding: "
            + ", ".join(mismatched)
        )


def _require_secure_state_read_platform() -> None:
    if os.name == "nt":
        return
    missing: list[str] = []
    for name in ("O_DIRECTORY", "O_NOFOLLOW", "O_NONBLOCK"):
        if not hasattr(os, name):
            missing.append(name)
    supports_dir_fd = getattr(os, "supports_dir_fd", set())
    supports_follow_symlinks = getattr(os, "supports_follow_symlinks", set())
    if os.open not in supports_dir_fd:
        missing.append("open(dir_fd)")
    if os.stat not in supports_dir_fd:
        missing.append("stat(dir_fd)")
    if os.stat not in supports_follow_symlinks:
        missing.append("stat(follow_symlinks)")
    if missing:
        raise CheckpointDriverError(
            "secure workflow state reads are unsupported on this platform: "
            + ", ".join(missing)
        )


def _directory_open_flags() -> int:
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    if hasattr(os, "O_CLOEXEC"):
        flags |= os.O_CLOEXEC
    return flags


def _validate_workflow_state_json_shape(value: Any) -> None:
    stack: list[tuple[Any, int]] = [(value, 0)]
    visited = 0
    while stack:
        current, depth = stack.pop()
        visited += 1
        if visited > MAX_WORKFLOW_STATE_JSON_NODES:
            raise CheckpointDriverError(
                "workflow state exceeds the bounded JSON node limit"
            )
        if depth > MAX_WORKFLOW_STATE_JSON_DEPTH:
            raise CheckpointDriverError(
                "workflow state exceeds the bounded JSON depth limit"
            )
        if isinstance(current, dict):
            stack.extend((item, depth + 1) for item in current.values())
        elif isinstance(current, list):
            stack.extend((item, depth + 1) for item in current)


def _state_identity(
    payload: dict[str, Any],
    binding: dict[str, str],
) -> None:
    for field in ("workflow_id", "run_id"):
        value = payload.get(field)
        if not isinstance(value, str) or not SAFE_IDENTIFIER_PATTERN.fullmatch(value):
            raise CheckpointBlockedError(
                f"workflow state {field} must be a safe 1-128 character identifier"
            )
        if value != binding[field]:
            raise CheckpointBlockedError(
                f"workflow state {field} conflicts with workflow binding"
            )
    if payload.get("schema_version") != "gpt56-runtime-v1":
        value = payload.get("slice_id")
        if not isinstance(value, str) or not SAFE_IDENTIFIER_PATTERN.fullmatch(value):
            raise CheckpointBlockedError(
                "legacy workflow state slice_id must be a safe 1-128 character identifier"
            )
        if value != binding["slice_id"]:
            raise CheckpointBlockedError(
                "legacy workflow state slice_id conflicts with workflow binding"
            )
        return

    admission_id = payload.get("admission_id")
    if admission_id != binding["slice_id"]:
        raise CheckpointBlockedError(
            "canonical workflow state admission_id conflicts with workflow binding slice_id"
        )
    snapshot_binding = payload.get("snapshot_binding")
    if not isinstance(snapshot_binding, dict):
        raise CheckpointBlockedError(
            "canonical workflow state snapshot_binding must be an object"
        )
    if "slice_id" in snapshot_binding and snapshot_binding.get("slice_id") != binding["slice_id"]:
        raise CheckpointBlockedError(
            "canonical workflow state snapshot_binding.slice_id conflicts with workflow binding"
        )
    units = payload.get("work_units")
    if not isinstance(units, list) or not units:
        raise CheckpointBlockedError("canonical workflow state work_units must be non-empty")
    work_unit_ids = {
        str(unit.get("work_unit_id"))
        for unit in units
        if isinstance(unit, dict) and isinstance(unit.get("work_unit_id"), str)
    }
    if len(work_unit_ids) != len(units) or any(
        not SAFE_IDENTIFIER_PATTERN.fullmatch(identifier)
        for identifier in work_unit_ids
    ):
        raise CheckpointBlockedError(
            "canonical workflow state work-unit identities are invalid"
        )
    for field in ("work_unit_id", "active_work_unit_id"):
        if field in snapshot_binding and snapshot_binding.get(field) not in work_unit_ids:
            raise CheckpointBlockedError(
                f"canonical workflow state snapshot_binding.{field} is not a bound work unit"
            )
    if "work_unit_ids" in snapshot_binding:
        bound_units = snapshot_binding.get("work_unit_ids")
        if (
            not isinstance(bound_units, list)
            or not bound_units
            or any(not isinstance(item, str) or item not in work_unit_ids for item in bound_units)
        ):
            raise CheckpointBlockedError(
                "canonical workflow state snapshot_binding.work_unit_ids are not bound work units"
            )


def _file_identity(item: os.stat_result) -> tuple[int, int, int, int, int]:
    return (
        item.st_dev,
        item.st_ino,
        item.st_size,
        item.st_mtime_ns,
        item.st_ctime_ns,
    )


def _verify_workflow_state(
    implementation_root: str,
    state_parts: tuple[str, ...],
    state_sha256: str,
    binding: dict[str, str],
) -> dict[str, Any]:
    if not isinstance(state_sha256, str) or not DIGEST_PATTERN.fullmatch(state_sha256):
        raise CheckpointDriverError("state_sha256 must be a lowercase SHA-256 digest")
    _require_secure_state_read_platform()
    root = snapshot_engine.resolve_implementation_root(implementation_root)
    if os.name == "nt":
        state_path = root.joinpath(*state_parts)
        try:
            raw = secure_control_file.read_secure_text(
                state_path,
                limit=MAX_WORKFLOW_STATE_BYTES,
                label="workflow state",
            )
        except secure_control_file.SecureControlFileError as exc:
            raise CheckpointDriverError(str(exc)) from exc
        if hashlib.sha256(raw.encode("utf-8")).hexdigest() != state_sha256:
            raise CheckpointDriverError(
                "workflow state SHA-256 does not match state_sha256"
            )
        payload = _strict_json_object(raw, "workflow state")
        _validate_workflow_state_json_shape(payload)
        _state_identity(payload, binding)
        return payload
    descriptor: int | None = None
    state_descriptor: int | None = None
    try:
        descriptor = os.open(root, _directory_open_flags())
        for part in state_parts[:-1]:
            child = os.open(part, _directory_open_flags(), dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        if hasattr(os, "O_CLOEXEC"):
            flags |= os.O_CLOEXEC
        state_descriptor = os.open(state_parts[-1], flags, dir_fd=descriptor)
        opened_before = os.fstat(state_descriptor)
        if not stat.S_ISREG(opened_before.st_mode):
            raise CheckpointDriverError("workflow state must be a regular file")
        if opened_before.st_size > MAX_WORKFLOW_STATE_BYTES:
            raise CheckpointDriverError(
                f"workflow state exceeds {MAX_WORKFLOW_STATE_BYTES} bytes"
            )
        digest = hashlib.sha256()
        chunks: list[bytes] = []
        read_bytes = 0
        while True:
            chunk = os.read(state_descriptor, 64 * 1024)
            if not chunk:
                break
            read_bytes += len(chunk)
            if read_bytes > MAX_WORKFLOW_STATE_BYTES:
                raise CheckpointDriverError(
                    f"workflow state exceeds {MAX_WORKFLOW_STATE_BYTES} bytes"
                )
            digest.update(chunk)
            chunks.append(chunk)
        if digest.hexdigest() != state_sha256:
            raise CheckpointDriverError(
                "workflow state SHA-256 does not match state_sha256"
            )
        opened_after = os.fstat(state_descriptor)
        path_after = os.stat(
            state_parts[-1],
            dir_fd=descriptor,
            follow_symlinks=False,
        )
        if (
            _file_identity(opened_before) != _file_identity(opened_after)
            or _file_identity(opened_after) != _file_identity(path_after)
        ):
            raise CheckpointDriverError(
                "workflow state changed or was replaced during secure read"
            )
        try:
            raw = b"".join(chunks).decode("utf-8")
        except UnicodeDecodeError as exc:
            raise CheckpointDriverError(
                "workflow state is not valid UTF-8 JSON"
            ) from exc
        payload = _strict_json_object(raw, "workflow state")
        _validate_workflow_state_json_shape(payload)
        _state_identity(payload, binding)
        return payload
    except CheckpointDriverError:
        raise
    except (FileNotFoundError, NotADirectoryError) as exc:
        raise CheckpointDriverError(
            "workflow state path does not resolve to an existing regular file"
        ) from exc
    except OSError as exc:
        raise CheckpointDriverError(
            "cannot securely read workflow state without crossing symlinks"
        ) from exc
    finally:
        if state_descriptor is not None:
            os.close(state_descriptor)
        if descriptor is not None:
            os.close(descriptor)


def _snapshot_exists(
    implementation_root: str,
    project_slug: str,
    task_id: str,
) -> bool:
    listing = snapshot_engine.list_snapshots(implementation_root, project_slug)
    for invalid in listing.get("invalid_entries", []):
        if isinstance(invalid, dict) and invalid.get("entry") == task_id:
            raise CheckpointDriverError(
                "target task snapshot is invalid; checkpoint refused"
            )
    matching = [
        item
        for item in listing.get("tasks", [])
        if isinstance(item, dict) and item.get("task_id") == task_id
    ]
    if not matching:
        return False
    if len(matching) != 1:
        raise CheckpointDriverError("target task snapshot inventory is ambiguous")
    return True


def checkpoint(
    *,
    implementation_root: str,
    project_slug: str,
    route: dict[str, Any],
    admission: dict[str, Any],
    event: str,
    task_id: str,
    workflow_binding: dict[str, Any] | None = None,
    state_relative_path: str | None = None,
    state_sha256: str | None = None,
    snapshot_json: str | None = None,
    snapshot_file: str | None = None,
    expected_revision: int | None = None,
    expected_digest: str | None = None,
) -> dict[str, Any]:
    safe_event = _validate_event(event)
    safe_project_slug = snapshot_engine.validate_project_slug(project_slug)
    safe_task_id = snapshot_engine.validate_task_id(task_id)
    (
        route_id,
        workflow_status,
        reason,
        raw_checkpoint_admission,
    ) = _checkpoint_authorization(route, admission)
    if workflow_status is None:
        return _no_op_result(
            route_id=route_id,
            reason=reason,
            event=safe_event,
            project_slug=safe_project_slug,
            task_id=safe_task_id,
        )

    if (expected_revision is None) != (expected_digest is None):
        raise CheckpointDriverError(
            "--expected-revision and --expected-digest must be provided together"
        )
    if state_relative_path is None or state_sha256 is None:
        raise CheckpointDriverError(
            "admitted managed workflow requires --state-relative-path and --state-sha256"
        )
    if snapshot_json is None and snapshot_file is None:
        raise CheckpointDriverError(
            "admitted managed workflow requires --snapshot-json or --snapshot-file"
        )

    if route_id is None or raw_checkpoint_admission is None:
        raise CheckpointBlockedError(
            "managed-workflow-checkpoint-admission-missing-or-invalid"
        )
    canonical_root = snapshot_engine.resolve_implementation_root(
        implementation_root
    )
    decision = admission.get("workflow_control_decision")
    if not isinstance(decision, dict):
        raise CheckpointBlockedError("workflow-control-decision-missing")
    safe_checkpoint_admission = _validate_checkpoint_admission(
        raw_checkpoint_admission,
        route=route,
        route_id=route_id,
        decision=decision,
        project_slug=safe_project_slug,
        task_id=safe_task_id,
        implementation_root=canonical_root,
    )
    safe_state_path, state_parts, safe_binding = _derive_workflow_binding(
        state_relative_path,
        workflow_control_status=workflow_status,
        checkpoint_admission=safe_checkpoint_admission,
    )
    try:
        state_payload = _verify_workflow_state(
            str(canonical_root),
            state_parts,
            state_sha256,
            safe_binding,
        )
    except CheckpointBlockedError:
        raise
    except CheckpointDriverError as exc:
        raise CheckpointBlockedError(str(exc)) from exc
    _validate_supplied_workflow_binding(workflow_binding, safe_binding)

    candidate = snapshot_engine.read_snapshot_argument(snapshot_json, snapshot_file)
    candidate = copy.deepcopy(candidate)
    if candidate.get("status") in {"completed", "closed"} and not (
        state_payload.get("status") == "closed_done"
        and state_payload.get("completion_decision") == "done"
    ):
        raise CheckpointBlockedError(
            "completed or closed snapshot requires workflow state "
            "status=closed_done and completion_decision=done"
        )
    candidate["managed_workflow"] = {
        **safe_binding,
        "route_id": route_id,
        "route_sha256": safe_checkpoint_admission["route_sha256"],
        "implementation_root_sha256": (
            safe_checkpoint_admission["implementation_root_sha256"]
        ),
        "state_relative_path": safe_state_path,
        "state_sha256": state_sha256,
        "checkpoint_event": safe_event,
        "completion_authority": "Verification Gate",
    }
    snapshot_exists = _snapshot_exists(
        str(canonical_root),
        safe_project_slug,
        safe_task_id,
    )
    persistence_binding = snapshot_engine.bind_managed_checkpoint(
        route,
        admission,
        project_slug=safe_project_slug,
        task_id=safe_task_id,
        workflow_binding=safe_binding,
        state_sha256=state_sha256,
        implementation_root_sha256=(
            safe_checkpoint_admission["implementation_root_sha256"]
        ),
    )

    if not snapshot_exists:
        if expected_revision is not None:
            raise CheckpointDriverError(
                "checkpoint CAS conflict: the expected base snapshot does not exist"
            )
        mode = "exclusive-create"
        saved = snapshot_engine.save_snapshot(
            str(canonical_root),
            safe_project_slug,
            safe_task_id,
            candidate,
            authorization=persistence_binding,
            create=True,
        )
    else:
        if expected_revision is None or expected_digest is None:
            raise CheckpointDriverError(
                "checkpoint update requires the candidate base "
                "--expected-revision and --expected-digest"
            )
        mode = "cas-update"
        saved = snapshot_engine.save_snapshot(
            str(canonical_root),
            safe_project_slug,
            safe_task_id,
            candidate,
            authorization=persistence_binding,
            expected_revision=expected_revision,
            expected_digest=expected_digest,
        )

    return {
        **saved,
        "checkpoint_driver_schema": DRIVER_SCHEMA_VERSION,
        "checkpoint_status": "saved",
        "checkpoint_event": safe_event,
        "checkpoint_mode": mode,
        "project_slug": safe_project_slug,
        "task_id": safe_task_id,
        "route_id": route_id,
        "workflow_binding": safe_binding,
        "workflow_binding_source": "derived-from-state-and-admission",
        "supplied_workflow_binding_verified": workflow_binding is not None,
        "managed_workflow": candidate["managed_workflow"],
        "write_performed": True,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--implementation-root",
        required=True,
        help="Absolute current project root; no environment or user-profile fallback is used.",
    )
    parser.add_argument("--project-slug", required=True, help="Safe project namespace slug.")
    route_source = parser.add_mutually_exclusive_group(required=True)
    route_source.add_argument(
        "--route-json",
        help="Complete current Wizard managed route packet JSON.",
    )
    route_source.add_argument(
        "--route-file",
        help="UTF-8 file containing the current managed route packet.",
    )
    admission_source = parser.add_mutually_exclusive_group(required=True)
    admission_source.add_argument(
        "--admission-json",
        help="workflow_wizard_bridge admit-route JSON output.",
    )
    admission_source.add_argument(
        "--admission-file",
        help="UTF-8 file containing admit-route JSON output.",
    )
    parser.add_argument("--event", required=True, help="Safe lifecycle checkpoint identifier.")
    parser.add_argument("--task-id", required=True, help="Project task identifier.")
    workflow_binding_source = parser.add_mutually_exclusive_group()
    workflow_binding_source.add_argument(
        "--workflow-binding",
        "--workflow-binding-json",
        dest="workflow_binding_json",
        help=(
            "Optional exact workflow binding audit object; the driver derives the "
            "production binding from state path, state payload, and checkpoint admission."
        ),
    )
    workflow_binding_source.add_argument(
        "--workflow-binding-file",
        help="UTF-8 file containing an optional exact workflow binding audit object.",
    )
    parser.add_argument(
        "--state-relative-path",
        help="Project-relative path to the admitted workflow state file.",
    )
    parser.add_argument(
        "--state-sha256",
        help="Expected lowercase SHA-256 digest of the workflow state file.",
    )
    snapshot_source = parser.add_mutually_exclusive_group()
    snapshot_source.add_argument("--snapshot-json", help="Complete snapshot JSON object.")
    snapshot_source.add_argument(
        "--snapshot-file",
        help="UTF-8 complete snapshot JSON file, or '-' for bounded stdin.",
    )
    parser.add_argument(
        "--expected-revision",
        type=int,
        help="Candidate base revision; required with --expected-digest for every update.",
    )
    parser.add_argument(
        "--expected-digest",
        help="Candidate base digest; required with --expected-revision for every update.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        route = _read_json_source(
            args.route_json,
            args.route_file,
            label="route packet",
        )
        admission = _read_json_source(
            args.admission_json,
            args.admission_file,
            label="workflow admission",
        )
        workflow_binding = None
        _, workflow_status, _, _ = _checkpoint_authorization(route, admission)
        if workflow_status is not None and (
            args.workflow_binding_json is not None
            or args.workflow_binding_file is not None
        ):
            workflow_binding = _read_json_source(
                args.workflow_binding_json,
                args.workflow_binding_file,
                label="workflow binding",
            )
        result = checkpoint(
            implementation_root=args.implementation_root,
            project_slug=args.project_slug,
            route=route,
            admission=admission,
            event=args.event,
            task_id=args.task_id,
            workflow_binding=workflow_binding,
            state_relative_path=args.state_relative_path,
            state_sha256=args.state_sha256,
            snapshot_json=args.snapshot_json,
            snapshot_file=args.snapshot_file,
            expected_revision=args.expected_revision,
            expected_digest=args.expected_digest,
        )
    except CheckpointBlockedError as exc:
        print(
            json.dumps(
                {
                    "status": "blocked",
                    "reason": str(exc),
                    "write_performed": False,
                },
                ensure_ascii=False,
                sort_keys=True,
            ),
            file=sys.stderr,
        )
        return 3
    except (CheckpointDriverError, snapshot_engine.SnapshotError) as exc:
        print(
            json.dumps(
                {"status": "error", "error": str(exc)},
                ensure_ascii=False,
                sort_keys=True,
            ),
            file=sys.stderr,
        )
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
