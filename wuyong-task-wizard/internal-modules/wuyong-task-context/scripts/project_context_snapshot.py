#!/usr/bin/env python3
"""Store one resumable Wizard context snapshot per task inside a project.

This tool intentionally has no user-profile fallback.  Its complete storage
boundary is::

    <implementation_root>/codex_context/<project_slug>/tasks/<task_id>/snapshot/current-context.md

The Markdown document contains a compact human summary and one bounded,
machine-readable JSON control block.  A save is committed with an atomic
same-directory replacement after the temporary file has been flushed, fsynced,
read back, and fully validated.

Save API migration contract:

* CLI save is disabled; admitted checkpoint writes use the in-process Python
  API with a factory-issued trusted persistence binding;
* the admitted managed checkpoint driver performs the first save with
  ``save_snapshot(..., create=True)``;
* driver updates pass both the latest ``expected_revision`` and full Markdown
  ``expected_digest`` returned by save/resume;
* unbound v1/v2 envelopes are rejected.  Legacy v3 envelopes remain readable;
  v4 writes additionally require a trusted persistence binding derived from the
  canonical project, task, route, workflow, slice, runtime state, and root.

Secure storage mutations require either POSIX ``dir_fd`` + ``O_NOFOLLOW`` +
directory ``flock`` or the Windows handle-relative adapter built on
``NtCreateFile`` and handle-based rename/delete.  Unsupported platforms fail
closed; this module does not fall back to check-then-open path operations.
"""

from __future__ import annotations

import argparse
import errno
import hashlib
import hmac
import importlib.util
import json
import math
import os
import re
import secrets
import stat
import subprocess
import sys
import threading
import weakref
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from pathlib import PurePosixPath
from typing import Any, Generator, Iterable

try:
    import fcntl
except ImportError:  # pragma: no cover - POSIX uses fcntl for secure writes.
    fcntl = None  # type: ignore[assignment]

windows_storage: Any | None = None
if os.name == "nt":  # pragma: no branch - selected once at module import.
    _windows_storage_path = Path(__file__).with_name("windows_snapshot_storage.py")
    _windows_storage_spec = importlib.util.spec_from_file_location(
        "_wuyong_windows_snapshot_storage",
        _windows_storage_path,
    )
    if _windows_storage_spec is None or _windows_storage_spec.loader is None:
        raise ImportError("cannot load the Windows canonical snapshot storage adapter")
    windows_storage = importlib.util.module_from_spec(_windows_storage_spec)
    sys.modules[_windows_storage_spec.name] = windows_storage
    _windows_storage_spec.loader.exec_module(windows_storage)


SCHEMA_VERSION = "wuyong-project-task-context/v4"
LEGACY_SCHEMA_VERSION = "wuyong-project-task-context/v3"
CHECKPOINT_ADMISSION_SCHEMA_VERSION = "wuyong-checkpoint-admission/v1"
WORKFLOW_CHECKPOINT_BINDING_SCHEMA_VERSION = "wuyong-workflow-checkpoint-binding/v1"
CONTEXT_DIRNAME = "codex_context"
TASKS_DIRNAME = "tasks"
SNAPSHOT_DIRNAME = "snapshot"
SNAPSHOT_FILENAME = "current-context.md"
TEMP_PREFIX = ".current-context."
TEMP_SUFFIX = ".tmp"
CONTROL_BEGIN = "<!-- wuyong-task-context:json:begin -->"
CONTROL_END = "<!-- wuyong-task-context:json:end -->"
MAX_SNAPSHOT_BYTES = 2 * 1024 * 1024
MAX_WORKFLOW_STATE_BYTES = 16 * 1024 * 1024
MAX_STRING_BYTES = 256 * 1024
MAX_SUMMARY_STRING_BYTES = 16 * 1024
MAX_SUMMARY_LINES = 80
MAX_JSON_DEPTH = 24
MAX_JSON_NODES = 20_000
READ_CHUNK_BYTES = 64 * 1024
DIGEST_PATTERN = re.compile(r"[0-9a-f]{64}\Z")
TASK_ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}\Z")
PROJECT_SLUG_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}\Z")
WINDOWS_RESERVED_NAMES = {
    "con",
    "prn",
    "aux",
    "nul",
    *(f"com{number}" for number in range(1, 10)),
    *(f"lpt{number}" for number in range(1, 10)),
}

# Exact normalized field names are used so useful metadata such as
# ``token_budget`` or ``secret_redaction_status`` is not rejected.
FORBIDDEN_SECRET_FIELDS = {
    "access_token",
    "authorization_header",
    "api_key",
    "apikey",
    "auth_token",
    "client_secret",
    "cookie",
    "cookies",
    "credential",
    "credentials",
    "id_token",
    "password",
    "passwd",
    "private_key",
    "refresh_token",
    "secret",
    "session_token",
}
FORBIDDEN_RAW_FIELDS = {
    "chat",
    "chat_history",
    "command_output",
    "conversation",
    "conversation_history",
    "full_output",
    "full_chat_history",
    "full_text",
    "message_history",
    "messages",
    "raw",
    "raw_evidence",
    "raw_output",
    "raw_payload",
    "raw_stderr",
    "raw_stdout",
    "raw_transcript",
    "request_body",
    "response_body",
    "stderr",
    "stdout",
    "terminal_output",
    "tool_calls",
    "tool_output",
    "tool_payload",
    "tool_results",
    "trace",
    "transcript",
    "transcript_path",
    "turns",
}
RAW_TEXT_PATTERNS = (
    re.compile(r"(?im)^\s*(?:user|assistant|system|developer|tool)\s*:"),
    re.compile(r"(?im)^\s*(?:stdout|stderr|terminal output|tool output|raw output)\s*:"),
    re.compile(r"(?s)```(?:console|shell|bash|zsh|powershell|text|json)?\s*\n.{8192,}```"),
    re.compile(
        r"(?is)\b(?:(?:captured|full|raw)\s+)?"
        r"(?:command|terminal|tool)\s+output\b\s*:?.{4096,}"
    ),
)
SECRET_VALUE_PATTERNS = (
    re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE" r" KEY-----"),
    re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{16,}", re.IGNORECASE),
    re.compile(r"\bAuthorization\s*:\s*Basic\s+[A-Za-z0-9+/=]{8,}", re.IGNORECASE),
    re.compile(
        r"\b(?:password|passwd|pwd|client[_-]?secret|api[_-]?key|access[_-]?token|"
        r"refresh[_-]?token|session[_-]?token|cookie)\s*[:=]\s*"
        r"(?!(?:<?(?:redacted|removed|masked)>?)\b)\S{4,}",
        re.IGNORECASE,
    ),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\b(?:gh[pousr]|github_pat)_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b", re.IGNORECASE),
    re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"),
)
REQUIRED_SNAPSHOT_FIELDS = {
    "task_id",
    "goal",
    "status",
    "phase",
    "route",
    "scope",
    "done_conditions",
    "progress",
    "decisions",
    "assumptions",
    "authorization",
    "workspace_state",
    "changed_files",
    "validation",
    "blockers",
    "risks",
    "next_actions",
    "collaboration",
    "evidence_links",
}
OPTIONAL_SNAPSHOT_FIELDS = {"context", "managed_workflow"}
ALLOWED_SNAPSHOT_FIELDS = REQUIRED_SNAPSHOT_FIELDS | OPTIONAL_SNAPSHOT_FIELDS
STRING_SNAPSHOT_FIELDS = {"task_id", "goal", "status", "phase", "route"}
OBJECT_SNAPSHOT_FIELDS = {
    "scope",
    "progress",
    "authorization",
    "workspace_state",
    "validation",
    "collaboration",
}
OPTIONAL_OBJECT_SNAPSHOT_FIELDS = {"context", "managed_workflow"}
LIST_SNAPSHOT_FIELDS = {
    "done_conditions",
    "decisions",
    "assumptions",
    "changed_files",
    "blockers",
    "risks",
    "next_actions",
    "evidence_links",
}
NON_EMPTY_STRING_FIELDS = {"goal", "status", "phase", "route"}
STATUS_VALUES = {
    "planned",
    "in_progress",
    "waiting",
    "waiting_for_user",
    "paused",
    "blocked",
    "verification",
    "completed",
    "closed",
    "cancelled",
    "failed",
}
VALIDATION_STATUS_VALUES = {
    "pending",
    "pass",
    "fail",
    "blocked",
    "not_run",
    "partial",
    "unverified",
    "waived_by_user",
}
COMPLETED_STATUS_VALUES = {
    "cancelled",
    "closed",
    "completed",
}

OBJECT_SCHEMAS: dict[str, dict[str, Any]] = {
    "scope": {
        "allowed": {
            "allowed_root",
            "allowed_files",
            "forbidden_files",
            "original_request",
            "deliverables",
            "acceptance_criteria",
            "out_of_scope",
            "included",
            "excluded",
            "summary",
        },
        "required": {
            "allowed_root",
            "allowed_files",
            "forbidden_files",
            "original_request",
            "deliverables",
            "acceptance_criteria",
            "out_of_scope",
        },
        "types": {
            "allowed_root": str,
            "allowed_files": list,
            "forbidden_files": list,
            "original_request": str,
            "deliverables": list,
            "acceptance_criteria": list,
            "out_of_scope": list,
            "included": list,
            "excluded": list,
            "summary": str,
        },
    },
    "progress": {
        "allowed": {
            "completed_steps",
            "current_step",
            "pending_steps",
            "completed",
            "in_progress",
            "pending",
            "recent_success",
            "recent_incomplete",
        },
        "required": {
            "completed_steps",
            "current_step",
            "pending_steps",
            "recent_success",
            "recent_incomplete",
        },
        "types": {
            "completed_steps": list,
            "current_step": str,
            "pending_steps": list,
            "completed": list,
            "in_progress": list,
            "pending": list,
            "recent_success": str,
            "recent_incomplete": str,
        },
    },
    "authorization": {
        "allowed": {
            "writes",
            "commit",
            "push",
            "publish",
            "branch_creation",
            "repository_writes",
            "local_validation",
            "create_branch",
            "force_push",
            "commit_runtime_context",
            "source",
        },
        "required": {"writes", "commit", "push", "source"},
        "types": {
            "writes": str,
            "commit": bool,
            "push": bool,
            "publish": bool,
            "branch_creation": bool,
            "repository_writes": bool,
            "local_validation": bool,
            "create_branch": bool,
            "force_push": bool,
            "commit_runtime_context": bool,
            "source": str,
        },
    },
    "workspace_state": {
        "allowed": {
            "branch",
            "dirty",
            "cwd",
            "repo_root",
            "head",
            "status_summary",
            "untracked_files",
            "unrelated_dirty_changes",
            "generated_unreviewed",
            "rollback_notes",
            "worktree",
            "feature_files_present",
            "modified_groups",
            "note",
            "runtime_context_untracked",
        },
        "required": {
            "cwd",
            "repo_root",
            "branch",
            "head",
            "dirty",
            "status_summary",
            "unrelated_dirty_changes",
            "generated_unreviewed",
            "rollback_notes",
        },
        "types": {
            "branch": str,
            "dirty": bool,
            "cwd": str,
            "repo_root": str,
            "head": str,
            "status_summary": str,
            "untracked_files": list,
            "unrelated_dirty_changes": list,
            "generated_unreviewed": list,
            "rollback_notes": str,
            "worktree": str,
            "feature_files_present": bool,
            "modified_groups": list,
            "note": str,
            "runtime_context_untracked": bool,
        },
    },
    "validation": {
        "allowed": {
            "commands",
            "status",
            "results",
            "acceptance_matrix",
            "completion_decision",
            "passed",
            "pending",
        },
        "required": {
            "commands",
            "status",
            "results",
            "acceptance_matrix",
            "completion_decision",
            "pending",
        },
        "types": {
            "commands": list,
            "status": str,
            "results": list,
            "acceptance_matrix": list,
            "completion_decision": str,
            "passed": list,
            "pending": list,
        },
    },
    "collaboration": {
        "allowed": {
            "active_assignments",
            "completed_assignments",
            "failed_assignments",
            "coordination",
            "effective_agents",
        },
        "required": {"active_assignments", "completed_assignments"},
        "types": {
            "active_assignments": list,
            "completed_assignments": list,
            "failed_assignments": list,
            "coordination": str,
            "effective_agents": int,
        },
    },
    "context": {
        "allowed": {"product_boundary", "retention", "user_priority"},
        "required": {"product_boundary", "retention", "user_priority"},
        "types": {
            "product_boundary": str,
            "retention": str,
            "user_priority": str,
        },
    },
    "managed_workflow": {
        "allowed": {
            "workflow_id",
            "run_id",
            "slice_id",
            "workflow_control_status",
            "state_relative_path",
            "state_sha256",
            "checkpoint_event",
            "completion_authority",
            "binding_schema_version",
            "checkpoint_admission_sha256",
            "route_id",
            "route_sha256",
            "implementation_root_sha256",
        },
        "required": {
            "workflow_id",
            "run_id",
            "slice_id",
            "workflow_control_status",
            "state_relative_path",
            "state_sha256",
            "checkpoint_event",
            "completion_authority",
            "binding_schema_version",
            "checkpoint_admission_sha256",
            "route_id",
            "route_sha256",
            "implementation_root_sha256",
        },
        "types": {
            "workflow_id": str,
            "run_id": str,
            "slice_id": str,
            "workflow_control_status": str,
            "state_relative_path": str,
            "state_sha256": str,
            "checkpoint_event": str,
            "completion_authority": str,
            "binding_schema_version": str,
            "checkpoint_admission_sha256": str,
            "route_id": str,
            "route_sha256": str,
            "implementation_root_sha256": str,
        },
    },
}
LEGACY_MANAGED_WORKFLOW_SCHEMA = {
    "allowed": {
        "workflow_id",
        "run_id",
        "slice_id",
        "workflow_control_status",
        "state_relative_path",
        "state_sha256",
        "checkpoint_event",
        "completion_authority",
    },
    "required": {
        "workflow_id",
        "run_id",
        "slice_id",
        "workflow_control_status",
        "state_relative_path",
        "state_sha256",
        "checkpoint_event",
        "completion_authority",
    },
    "types": {
        key: OBJECT_SCHEMAS["managed_workflow"]["types"][key]
        for key in {
            "workflow_id",
            "run_id",
            "slice_id",
            "workflow_control_status",
            "state_relative_path",
            "state_sha256",
            "checkpoint_event",
            "completion_authority",
        }
    },
}
NA_REASON_FIELD = "na_reason"
STRUCTURED_LIST_ITEM_SCHEMAS: dict[str, tuple[set[str], set[str]]] = {
    "done_conditions": ({"summary", "status", "na_reason"}, {"summary", "status"}),
    "decisions": ({"summary", "reason", "status", "na_reason"}, {"summary", "reason"}),
    "assumptions": ({"summary", "validation", "na_reason"}, {"summary", "validation"}),
    "blockers": (
        {"summary", "status", "retry", "next_action", "na_reason"},
        {"summary", "status", "retry", "next_action"},
    ),
    "risks": ({"summary", "mitigation", "status", "na_reason"}, {"summary", "mitigation", "status"}),
    "next_actions": ({"summary", "owner", "status", "na_reason"}, {"summary", "owner", "status"}),
}
ASSIGNMENT_ITEM_ALLOWED = {
    "assignment_id",
    "task",
    "status",
    "agent_id",
    "runtime_agent_id",
    "spawn_call_id",
    "summary",
    "na_reason",
}
ASSIGNMENT_ITEM_REQUIRED = {"assignment_id", "task", "status", "summary"}
VALIDATION_RESULT_ALLOWED = {
    "command",
    "status",
    "exit_code",
    "summary",
    "evidence_link",
    "na_reason",
}
VALIDATION_RESULT_REQUIRED = {"command", "status", "exit_code", "summary"}
ACCEPTANCE_ITEM_ALLOWED = {
    "criterion",
    "status",
    "summary",
    "evidence_link",
    "na_reason",
}
ACCEPTANCE_ITEM_REQUIRED = {"criterion", "status", "summary"}
CHANGED_FILE_ITEM_ALLOWED = {
    "path",
    "summary",
    "ownership",
    "rollback_hint",
    "na_reason",
}
CHANGED_FILE_ITEM_REQUIRED = {"path", "summary", "ownership", "rollback_hint"}
EVIDENCE_LINK_ITEM_ALLOWED = {
    "path",
    "sha256",
    "source_command",
    "conclusion",
    "na_reason",
}
EVIDENCE_LINK_ITEM_REQUIRED = {"path", "sha256", "source_command", "conclusion"}


class SnapshotError(ValueError):
    """A safe, user-facing snapshot validation or storage error."""


_MANAGED_WORKFLOW_STATUSES = {"contract-required", "full-runtime"}
_MANAGED_IDENTIFIER_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z")
_MANAGED_BASE_REQUIRED_BOUNDARIES = frozenset(
    {
        "allowed_files",
        "allowed_reads",
        "allowed_writes",
        "done_when",
        "evidence_required",
        "max_change_budget",
        "no_touch",
        "policy_decision",
        "primary_goal",
        "primary_output",
        "admission_id",
        "stop_when",
        "verification_command",
    }
)
_MANAGED_LEGACY_CHECKPOINT_BOUNDARIES = frozenset(
    "slice_id" if item == "admission_id" else item
    for item in _MANAGED_BASE_REQUIRED_BOUNDARIES
)
_MANAGED_BEHAVIOR_WRITE_BOUNDARY = "test_oracle_contract"
_CHECKPOINT_ADMISSION_FIELDS = {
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
_CHECKPOINT_ADMISSION_CORE_FIELDS = _CHECKPOINT_ADMISSION_FIELDS - {"binding_sha256"}
_WORKFLOW_CHECKPOINT_BINDING_FIELDS = {
    "binding_schema_version",
    "workflow_id",
    "run_id",
    "slice_id",
    "workflow_control_status",
    "checkpoint_admission_sha256",
}


class TrustedPersistenceBinding:
    """Factory-issued, immutable binding for an admitted managed checkpoint.

    This guards the Python API against ordinary construction, copying, and
    post-issue mutation.  It is not a sandbox against arbitrary same-process
    introspection or native memory modification.
    """

    __slots__ = (
        "_project_slug",
        "_task_id",
        "_route_id",
        "_route_sha256",
        "_implementation_root_sha256",
        "_checkpoint_admission_sha256",
        "_workflow_id",
        "_run_id",
        "_slice_id",
        "_workflow_control_status",
        "_state_sha256",
        "__weakref__",
    )

    def __new__(cls, *_: Any, **__: Any) -> TrustedPersistenceBinding:
        raise SnapshotError("trusted persistence binding cannot be constructed directly")

    def __init__(self, *_: Any, **__: Any) -> None:
        raise SnapshotError("trusted persistence binding cannot be constructed directly")

    def __setattr__(self, _name: str, _value: Any) -> None:
        raise AttributeError("trusted persistence binding is immutable")

    def __reduce__(self) -> Any:
        raise TypeError("trusted persistence binding is non-persistable")

    def __reduce_ex__(self, _protocol: int) -> Any:
        raise TypeError("trusted persistence binding is non-persistable")

    def __copy__(self) -> Any:
        raise TypeError("trusted persistence binding cannot be copied")

    def __deepcopy__(self, _memo: dict[int, Any]) -> Any:
        raise TypeError("trusted persistence binding cannot be copied")

    @property
    def route_id(self) -> str:
        return self._route_id

    @property
    def workflow_control_status(self) -> str:
        return self._workflow_control_status


def _validated_managed_checkpoint_bindings(
    route: dict[str, Any],
    admission: dict[str, Any],
    *,
    project_slug: str,
    task_id: str,
    workflow_binding: dict[str, Any],
    state_sha256: str,
    implementation_root_sha256: str | None = None,
) -> dict[str, str]:
    """Validate managed route/state facts and seal trusted persistence fields."""

    if not isinstance(route, dict) or not isinstance(admission, dict):
        raise SnapshotError("trusted persistence binding requires route and admission objects")
    safe_project_slug = validate_project_slug(project_slug)
    safe_task_id = validate_task_id(task_id)
    if not isinstance(workflow_binding, dict) or set(workflow_binding) != (
        _WORKFLOW_CHECKPOINT_BINDING_FIELDS
    ):
        raise SnapshotError(
            "trusted persistence binding fields are incomplete or unknown"
        )
    if (
        workflow_binding.get("binding_schema_version")
        != WORKFLOW_CHECKPOINT_BINDING_SCHEMA_VERSION
    ):
        raise SnapshotError("trusted persistence binding schema is invalid")
    for field in ("workflow_id", "run_id", "slice_id"):
        value = workflow_binding.get(field)
        if not isinstance(value, str) or not _MANAGED_IDENTIFIER_PATTERN.fullmatch(value):
            raise SnapshotError(
                f"trusted persistence binding {field} is invalid"
            )
    bound_workflow_status = workflow_binding.get("workflow_control_status")
    if bound_workflow_status not in _MANAGED_WORKFLOW_STATUSES:
        raise SnapshotError("trusted persistence binding status is invalid")
    bound_admission_sha256 = workflow_binding.get("checkpoint_admission_sha256")
    if (
        not isinstance(bound_admission_sha256, str)
        or not DIGEST_PATTERN.fullmatch(bound_admission_sha256)
    ):
        raise SnapshotError(
            "trusted persistence binding admission digest is invalid"
        )
    if not isinstance(state_sha256, str) or not DIGEST_PATTERN.fullmatch(state_sha256):
        raise SnapshotError("trusted persistence binding state digest is invalid")
    if implementation_root_sha256 is not None and (
        not isinstance(implementation_root_sha256, str)
        or not DIGEST_PATTERN.fullmatch(implementation_root_sha256)
    ):
        raise SnapshotError("trusted persistence binding implementation root digest is invalid")
    route_id = route.get("primary_route_id")
    if not isinstance(route_id, str) or not _MANAGED_IDENTIFIER_PATTERN.fullmatch(route_id):
        raise SnapshotError("trusted persistence binding route primary_route_id is invalid")
    route_contract = {
        "status": "ok",
        "execution_mode": "managed-workflow",
        "workflow_control_required": True,
        "task_persistence_required": True,
        "runtime_artifacts": "project-local-on-admission",
    }
    for field, expected in route_contract.items():
        if route.get(field) != expected:
            raise SnapshotError(
                f"trusted persistence binding route field {field} is inconsistent"
            )
    policy = route.get("policy_decision")
    if (
        not isinstance(policy, dict)
        or policy.get("decision") != "allow"
        or policy.get("authorization_source") != "explicit-user-engineering-request"
        or policy.get("scope") != "current-repository-only"
    ):
        raise SnapshotError("trusted persistence binding route policy is not allowed")
    can_write_by_default = route.get("can_write_by_default")
    if not isinstance(can_write_by_default, bool):
        raise SnapshotError(
            "trusted persistence binding route write capability is invalid"
        )
    required_route_skills = route.get("required_route_skills")
    if (
        not isinstance(required_route_skills, list)
        or any(not isinstance(item, str) for item in required_route_skills)
        or "wuyong-workflow-runtime" not in required_route_skills
    ):
        raise SnapshotError("trusted persistence binding route does not require workflow runtime")

    if admission.get("status") != "workflow_control_decided":
        raise SnapshotError("trusted persistence binding admission is not decided")
    for field in ("executes_workflow", "spawns_agents", "writes_artifacts"):
        if admission.get(field) is not False:
            raise SnapshotError(
                f"trusted persistence binding admission field {field} must be false"
            )
    decision = admission.get("workflow_control_decision")
    if not isinstance(decision, dict):
        raise SnapshotError("trusted persistence binding decision is missing")
    required_decision_fields = {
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
    if set(decision) != required_decision_fields:
        raise SnapshotError("trusted persistence binding decision fields are incomplete or unknown")
    workflow_status = decision.get("status")
    if workflow_status not in _MANAGED_WORKFLOW_STATUSES:
        raise SnapshotError("trusted persistence binding status is not managed")
    if (
        decision.get("workflow_admission_version") != "v2"
        or decision.get("boundary_status") != "satisfied"
        or decision.get("missing_boundaries") != []
        or decision.get("compile_required") is not True
        or decision.get("foundation_required") is not (workflow_status == "full-runtime")
        or decision.get("artifact_persistence_required") is not True
        or decision.get("workflow_control_execution_ready") is not True
        or not isinstance(decision.get("serial_critical_section"), bool)
    ):
        raise SnapshotError("trusted persistence binding admission gates are inconsistent")
    required_boundaries = decision.get("required_boundaries")
    if (
        not isinstance(required_boundaries, list)
        or not required_boundaries
        or any(not isinstance(item, str) or not item for item in required_boundaries)
        or len(required_boundaries) != len(set(required_boundaries))
        or required_boundaries != sorted(required_boundaries)
    ):
        raise SnapshotError("trusted persistence binding boundaries are not canonical")
    required_boundary_set = frozenset(required_boundaries)
    behavior_write_boundaries = _MANAGED_BASE_REQUIRED_BOUNDARIES | {
        _MANAGED_BEHAVIOR_WRITE_BOUNDARY
    }
    legacy_behavior_write_boundaries = _MANAGED_LEGACY_CHECKPOINT_BOUNDARIES | {
        _MANAGED_BEHAVIOR_WRITE_BOUNDARY
    }
    if required_boundary_set not in {
        _MANAGED_BASE_REQUIRED_BOUNDARIES,
        behavior_write_boundaries,
        _MANAGED_LEGACY_CHECKPOINT_BOUNDARIES,
        legacy_behavior_write_boundaries,
    }:
        raise SnapshotError("trusted persistence binding boundaries are not canonical")
    if (
        can_write_by_default
        and _MANAGED_BEHAVIOR_WRITE_BOUNDARY not in required_boundary_set
    ):
        raise SnapshotError(
            "trusted persistence binding behavior-write route requires "
            "test_oracle_contract"
        )
    unit_count = decision.get("materialized_work_unit_count")
    if isinstance(unit_count, bool) or not isinstance(unit_count, int) or unit_count < 0:
        raise SnapshotError("trusted persistence binding work unit count is invalid")

    checkpoint_admission = admission.get("checkpoint_admission")
    if not isinstance(checkpoint_admission, dict) or set(checkpoint_admission) != (
        _CHECKPOINT_ADMISSION_FIELDS
    ):
        raise SnapshotError(
            "trusted persistence binding checkpoint fields are incomplete or unknown"
        )
    if checkpoint_admission.get("schema_version") != CHECKPOINT_ADMISSION_SCHEMA_VERSION:
        raise SnapshotError("trusted persistence binding checkpoint schema is invalid")
    checkpoint_project_slug = validate_project_slug(
        checkpoint_admission.get("project_slug", "")
    )
    checkpoint_task_id = validate_task_id(checkpoint_admission.get("task_id", ""))
    if checkpoint_project_slug != safe_project_slug or checkpoint_task_id != safe_task_id:
        raise SnapshotError(
            "trusted persistence binding project or task conflicts"
        )
    for field in ("route_id", "slice_id"):
        value = checkpoint_admission.get(field)
        if not isinstance(value, str) or not _MANAGED_IDENTIFIER_PATTERN.fullmatch(value):
            raise SnapshotError(
                f"trusted persistence binding checkpoint {field} is invalid"
            )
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
            raise SnapshotError(
                f"trusted persistence binding checkpoint {field} is invalid"
            )
    if checkpoint_admission["route_id"] != route_id:
        raise SnapshotError("trusted persistence binding route conflicts")
    if checkpoint_admission["slice_id"] != workflow_binding["slice_id"]:
        raise SnapshotError("trusted persistence binding slice conflicts")
    if workflow_status != bound_workflow_status:
        raise SnapshotError("trusted persistence binding workflow status conflicts")
    if checkpoint_admission["binding_sha256"] != bound_admission_sha256:
        raise SnapshotError("trusted persistence binding admission digest conflicts")
    if (
        implementation_root_sha256 is not None
        and checkpoint_admission["implementation_root_sha256"]
        != implementation_root_sha256
    ):
        raise SnapshotError(
            "trusted persistence binding implementation root digest conflicts"
        )
    if checkpoint_admission["route_sha256"] != _checkpoint_digest("route", route):
        raise SnapshotError("trusted persistence binding route digest is invalid")
    if checkpoint_admission["decision_sha256"] != _checkpoint_digest("decision", decision):
        raise SnapshotError("trusted persistence binding decision digest is invalid")
    checkpoint_core = {
        field: checkpoint_admission[field]
        for field in _CHECKPOINT_ADMISSION_CORE_FIELDS
    }
    if checkpoint_admission["binding_sha256"] != _checkpoint_digest(
        "binding", checkpoint_core
    ):
        raise SnapshotError("trusted persistence binding digest is invalid")
    return {
        "_project_slug": safe_project_slug,
        "_task_id": safe_task_id,
        "_route_id": route_id,
        "_route_sha256": checkpoint_admission["route_sha256"],
        "_implementation_root_sha256": checkpoint_admission[
            "implementation_root_sha256"
        ],
        "_checkpoint_admission_sha256": checkpoint_admission["binding_sha256"],
        "_workflow_id": workflow_binding["workflow_id"],
        "_run_id": workflow_binding["run_id"],
        "_slice_id": workflow_binding["slice_id"],
        "_workflow_control_status": str(workflow_status),
        "_state_sha256": state_sha256,
    }


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _strict_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise SnapshotError(f"duplicate JSON field is not allowed: {key}")
        result[key] = value
    return result


def strict_json_loads(value: str) -> Any:
    try:
        return json.loads(
            value,
            object_pairs_hook=_strict_object,
            parse_constant=lambda constant: (_ for _ in ()).throw(
                SnapshotError(f"non-finite JSON number is not allowed: {constant}")
            ),
        )
    except SnapshotError:
        raise
    except json.JSONDecodeError as exc:
        raise SnapshotError(f"invalid JSON snapshot: line {exc.lineno}, column {exc.colno}") from exc
    except ValueError as exc:
        raise SnapshotError("invalid JSON snapshot") from exc
    except RecursionError as exc:
        raise SnapshotError("invalid JSON snapshot: nesting is too deep") from exc


def canonical_json(value: Any) -> str:
    try:
        return json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError, RecursionError) as exc:
        raise SnapshotError("snapshot must contain only finite JSON-compatible values") from exc


def _checkpoint_digest(domain_suffix: str, value: Any) -> str:
    domain = f"{CHECKPOINT_ADMISSION_SCHEMA_VERSION}:{domain_suffix}"
    payload = domain.encode("utf-8") + b"\0" + canonical_json(value).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _build_trusted_persistence_binding_factory() -> tuple[Any, Any]:
    seal_key = secrets.token_bytes(32)
    issued_bindings: weakref.WeakKeyDictionary[
        TrustedPersistenceBinding, str
    ] = weakref.WeakKeyDictionary()
    registry_lock = threading.RLock()
    binding_fields = tuple(
        field
        for field in TrustedPersistenceBinding.__slots__
        if field != "__weakref__"
    )

    def binding_seal(binding: TrustedPersistenceBinding) -> str:
        material = {
            field: object.__getattribute__(binding, field)
            for field in binding_fields
        }
        return hmac.new(
            seal_key,
            canonical_json(material).encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

    def authorize(
        route: dict[str, Any],
        admission: dict[str, Any],
        *,
        project_slug: str,
        task_id: str,
        workflow_binding: dict[str, Any],
        state_sha256: str,
        implementation_root_sha256: str | None = None,
    ) -> TrustedPersistenceBinding:
        bindings = _validated_managed_checkpoint_bindings(
            route,
            admission,
            project_slug=project_slug,
            task_id=task_id,
            workflow_binding=workflow_binding,
            state_sha256=state_sha256,
            implementation_root_sha256=implementation_root_sha256,
        )
        binding = object.__new__(TrustedPersistenceBinding)
        for field in binding_fields:
            object.__setattr__(binding, field, bindings[field])
        with registry_lock:
            issued_bindings[binding] = binding_seal(binding)
        return binding

    def require_valid(binding: Any) -> TrustedPersistenceBinding:
        if type(binding) is not TrustedPersistenceBinding:
            raise SnapshotError("trusted persistence binding is required")
        with registry_lock:
            expected_seal = issued_bindings.get(binding)
        if expected_seal is None:
            raise SnapshotError(
                "trusted persistence binding is not factory-issued"
            )
        try:
            actual_seal = binding_seal(binding)
        except (AttributeError, SnapshotError, TypeError, ValueError) as exc:
            raise SnapshotError(
                "trusted persistence binding integrity seal is invalid"
            ) from exc
        if not hmac.compare_digest(expected_seal, actual_seal):
            raise SnapshotError(
                "trusted persistence binding integrity seal is invalid"
            )
        return binding

    return authorize, require_valid


(
    bind_managed_checkpoint,
    _require_valid_trusted_persistence_binding,
) = _build_trusted_persistence_binding_factory()
del _build_trusted_persistence_binding_factory


def implementation_root_checkpoint_sha256(implementation_root: Path) -> str:
    if not implementation_root.is_absolute():
        raise SnapshotError("checkpoint implementation_root must be canonical and absolute")
    return _checkpoint_digest("implementation-root", str(implementation_root))


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def validate_task_id(task_id: str) -> str:
    if not isinstance(task_id, str) or not TASK_ID_PATTERN.fullmatch(task_id):
        raise SnapshotError(
            "task_id must be a 1-80 character safe slug containing only letters, "
            "digits, '.', '_' and '-'"
        )
    if task_id in {".", ".."} or task_id.endswith("."):
        raise SnapshotError("task_id cannot be a traversal segment or end with '.'")
    if task_id.casefold() in WINDOWS_RESERVED_NAMES:
        raise SnapshotError("task_id is a reserved filesystem name")
    return task_id


def validate_project_slug(project_slug: str) -> str:
    if not isinstance(project_slug, str) or not PROJECT_SLUG_PATTERN.fullmatch(project_slug):
        raise SnapshotError(
            "project_slug must be a 1-80 character safe slug containing only letters, "
            "digits, '.', '_' and '-'"
        )
    if project_slug in {".", ".."} or project_slug.endswith("."):
        raise SnapshotError("project_slug cannot be a traversal segment or end with '.'")
    if project_slug.casefold() in WINDOWS_RESERVED_NAMES:
        raise SnapshotError("project_slug is a reserved filesystem name")
    return project_slug


def _normalized_field_name(value: str) -> str:
    with_camel_boundaries = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", value)
    return re.sub(r"[^a-z0-9]+", "_", with_camel_boundaries.casefold()).strip("_")


def _walk_json(
    value: Any,
    path: tuple[str, ...] = (),
    *,
    label: str = "snapshot",
) -> Iterable[tuple[tuple[str, ...], Any]]:
    stack: list[tuple[tuple[str, ...], Any]] = [(path, value)]
    visited = 0
    while stack:
        current_path, current = stack.pop()
        visited += 1
        if visited > MAX_JSON_NODES:
            raise SnapshotError(f"{label} exceeds the {MAX_JSON_NODES}-node JSON limit")
        if len(current_path) > MAX_JSON_DEPTH:
            raise SnapshotError(f"{label} exceeds the {MAX_JSON_DEPTH}-level JSON depth limit")
        yield current_path, current
        if isinstance(current, dict):
            children: list[tuple[tuple[str, ...], Any]] = []
            for key, child in current.items():
                if not isinstance(key, str):
                    raise SnapshotError("snapshot object field names must be strings")
                children.append(((*current_path, key), child))
            stack.extend(reversed(children))
        elif isinstance(current, list):
            stack.extend(
                ((*current_path, str(index)), child)
                for index, child in reversed(list(enumerate(current)))
            )


def _validate_snapshot_safety(snapshot: Any) -> dict[str, Any]:
    if not isinstance(snapshot, dict):
        raise SnapshotError("JSON snapshot must be an object")

    for path, value in _walk_json(snapshot):
        if path:
            field = _normalized_field_name(path[-1])
            if field in FORBIDDEN_SECRET_FIELDS:
                raise SnapshotError(
                    f"secret-bearing field is forbidden in project context: {'.'.join(path)}"
                )
            if field in FORBIDDEN_RAW_FIELDS:
                raise SnapshotError(
                    f"raw transcript/tool payload field is forbidden in project context: {'.'.join(path)}"
                )
        if isinstance(value, float) and not math.isfinite(value):
            raise SnapshotError("snapshot contains a non-finite number")
        if isinstance(value, str):
            if len(value.encode("utf-8")) > MAX_STRING_BYTES:
                raise SnapshotError(
                    "individual context fields must be summarized; raw transcript/tool payloads "
                    f"larger than {MAX_STRING_BYTES} bytes are forbidden"
                )
            if any(pattern.search(value) for pattern in SECRET_VALUE_PATTERNS):
                raise SnapshotError(
                    "snapshot contains a value that resembles a credential "
                    "or private-key material"
                )
    canonical = canonical_json(snapshot)
    encoded_size = len(canonical.encode("utf-8"))
    if encoded_size > MAX_SNAPSHOT_BYTES:
        raise SnapshotError(
            f"snapshot exceeds the {MAX_SNAPSHOT_BYTES}-byte project-context limit; "
            "store raw evidence in codex_artifact and keep only summaries and links"
        )
    return snapshot


def _validate_clean_summary(value: Any, field: str, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str):
        raise SnapshotError(f"snapshot field {field} must be a string")
    if not value.strip() and not allow_empty:
        raise SnapshotError(f"snapshot field {field} must be non-empty")
    if value != value.strip():
        raise SnapshotError(f"snapshot field {field} cannot have leading or trailing whitespace")
    encoded = value.encode("utf-8")
    if len(encoded) > MAX_SUMMARY_STRING_BYTES:
        raise SnapshotError(
            f"snapshot field {field} is too large for a cleaned summary; raw output belongs in codex_artifact"
        )
    if value.count("\n") + 1 > MAX_SUMMARY_LINES:
        raise SnapshotError(
            f"snapshot field {field} has too many lines for a cleaned summary; raw output is forbidden"
        )
    if any(pattern.search(value) for pattern in RAW_TEXT_PATTERNS):
        raise SnapshotError(f"snapshot field {field} resembles a raw transcript or terminal/tool output")
    return value


def _validate_project_relative_reference(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SnapshotError(f"{field} entries must be non-empty project-relative path strings")
    if value != value.strip():
        raise SnapshotError(f"{field} entries cannot have leading or trailing whitespace")
    if "\x00" in value or "\\" in value or "//" in value:
        raise SnapshotError(f"{field} entries must use safe project-relative POSIX paths")
    if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", value):
        raise SnapshotError(f"{field} entries cannot contain a URI scheme or drive prefix")
    path = PurePosixPath(value)
    if path.is_absolute() or value.startswith("//"):
        raise SnapshotError(f"{field} entries cannot be absolute paths")
    if value in {".", ".."} or any(part in {"", ".", ".."} for part in path.parts):
        raise SnapshotError(f"{field} entries cannot contain '.' or '..' traversal segments")
    return value


def _canonical_managed_workflow_state_path(managed_workflow: dict[str, Any]) -> str:
    return (
        "codex_artifact/aiskill-runtime/runs/"
        f"{managed_workflow['run_id']}/workflows/"
        f"{managed_workflow['workflow_id']}/workflow-state.json"
    )


def _validate_string_list(
    value: Any,
    field: str,
    *,
    allow_empty: bool = True,
    project_paths: bool = False,
) -> list[str]:
    if not isinstance(value, list):
        raise SnapshotError(f"snapshot field {field} must be a list")
    if not value and not allow_empty:
        raise SnapshotError(f"snapshot field {field} must be non-empty or use an explicit N/A reason")
    validated: list[str] = []
    for index, item in enumerate(value):
        item_field = f"{field}[{index}]"
        if project_paths:
            validated.append(_validate_project_relative_reference(item, field))
        else:
            validated.append(_validate_clean_summary(item, item_field))
    return validated


def _validate_structured_item(
    item: Any,
    field: str,
    index: int,
    *,
    allowed: set[str],
    required: set[str],
    allow_string: bool = True,
    required_any: tuple[set[str], ...] = (),
) -> str | dict[str, Any]:
    item_field = f"{field}[{index}]"
    if isinstance(item, str):
        if not allow_string:
            raise SnapshotError(
                f"snapshot field {item_field} must be a structured recovery object; "
                "summary-only entries are incomplete"
            )
        return _validate_clean_summary(item, item_field)
    if not isinstance(item, dict):
        raise SnapshotError(f"snapshot field {item_field} must be a summary string or object")
    keys = set(item)
    if keys == {NA_REASON_FIELD}:
        return {NA_REASON_FIELD: _validate_clean_summary(item[NA_REASON_FIELD], f"{item_field}.na_reason")}
    if NA_REASON_FIELD in keys:
        raise SnapshotError(f"snapshot field {item_field}.na_reason must be the sole N/A field")
    unknown = sorted(keys - allowed)
    if unknown:
        raise SnapshotError(f"snapshot field {item_field} contains unknown fields: {', '.join(unknown)}")
    missing = sorted(required - keys)
    if missing:
        raise SnapshotError(f"snapshot field {item_field} is missing required fields: {', '.join(missing)}")
    if required_any and not any(option <= keys for option in required_any):
        rendered_options = " or ".join(
            "{" + ", ".join(sorted(option)) + "}"
            for option in required_any
        )
        raise SnapshotError(
            f"snapshot field {item_field} is incomplete; require one of {rendered_options}"
        )
    normalized: dict[str, Any] = {}
    for key, child in item.items():
        child_field = f"{item_field}.{key}"
        if key == "exit_code":
            if isinstance(child, bool) or not isinstance(child, int):
                raise SnapshotError(f"snapshot field {child_field} must be an integer")
            normalized[key] = child
        elif key in {"path", "evidence_link"}:
            normalized[key] = _validate_project_relative_reference(child, child_field)
        elif key == "sha256":
            if not isinstance(child, str) or not DIGEST_PATTERN.fullmatch(child):
                raise SnapshotError(f"snapshot field {child_field} must be a lowercase SHA-256 digest")
            normalized[key] = child
        else:
            normalized[key] = _validate_clean_summary(child, child_field)
    return normalized


def _validate_structured_list(value: Any, field: str, *, allow_empty: bool = True) -> list[Any]:
    if not isinstance(value, list):
        raise SnapshotError(f"snapshot field {field} must be a list")
    if not value and not allow_empty:
        raise SnapshotError(f"snapshot field {field} must be non-empty or use an explicit N/A reason")
    allowed, required = STRUCTURED_LIST_ITEM_SCHEMAS[field]
    return [
        _validate_structured_item(
            item,
            field,
            index,
            allowed=allowed,
            required=required,
            allow_string=False,
        )
        for index, item in enumerate(value)
    ]


def _validate_recovery_item_list(
    value: Any,
    field: str,
    *,
    allowed: set[str],
    required: set[str],
    allow_empty: bool = True,
) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        raise SnapshotError(f"snapshot field {field} must be a list")
    if not value and not allow_empty:
        raise SnapshotError(
            f"snapshot field {field} must be non-empty or contain an explicit N/A recovery object"
        )
    return [
        _validate_structured_item(
            item,
            field,
            index,
            allowed=allowed,
            required=required,
            allow_string=False,
        )
        for index, item in enumerate(value)
    ]


def _validate_object_field(
    value: Any,
    field: str,
    *,
    allow_legacy_managed_workflow: bool = False,
) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise SnapshotError(f"snapshot field {field} must be an object")
    if set(value) == {NA_REASON_FIELD}:
        if field == "managed_workflow":
            raise SnapshotError("snapshot field managed_workflow cannot use na_reason")
        return {NA_REASON_FIELD: _validate_clean_summary(value[NA_REASON_FIELD], f"{field}.na_reason")}
    schema = (
        LEGACY_MANAGED_WORKFLOW_SCHEMA
        if field == "managed_workflow" and allow_legacy_managed_workflow
        else OBJECT_SCHEMAS[field]
    )
    keys = set(value)
    if NA_REASON_FIELD in keys:
        raise SnapshotError(f"snapshot field {field}.na_reason must be the sole N/A field")
    unknown = sorted(keys - schema["allowed"])
    if unknown:
        raise SnapshotError(f"snapshot field {field} contains unknown fields: {', '.join(unknown)}")
    missing = sorted(schema["required"] - keys)
    if missing:
        raise SnapshotError(
            f"snapshot field {field} is incomplete; missing {', '.join(missing)} "
            "or provide a sole na_reason"
        )
    required_any = schema.get("required_any", ())
    if required_any and not any(option <= keys for option in required_any):
        rendered_options = " or ".join(
            "{" + ", ".join(sorted(option)) + "}"
            for option in required_any
        )
        raise SnapshotError(
            f"snapshot field {field} is incomplete; require one of {rendered_options} "
            "or provide a sole na_reason"
        )

    normalized: dict[str, Any] = {}
    for key, child in value.items():
        expected_type = schema["types"][key]
        child_field = f"{field}.{key}"
        if expected_type is bool:
            if not isinstance(child, bool):
                raise SnapshotError(f"snapshot field {child_field} must be a boolean")
            normalized[key] = child
        elif expected_type is int:
            if isinstance(child, bool) or not isinstance(child, int) or child < 0:
                raise SnapshotError(f"snapshot field {child_field} must be a non-negative integer")
            normalized[key] = child
        elif expected_type is str:
            if field == "managed_workflow" and key == "state_relative_path":
                normalized[key] = _validate_project_relative_reference(child, child_field)
            elif (field, key) in {
                ("scope", "allowed_root"),
                ("workspace_state", "cwd"),
                ("workspace_state", "repo_root"),
            }:
                if child == ".":
                    normalized[key] = child
                else:
                    normalized[key] = _validate_project_relative_reference(child, child_field)
            else:
                normalized[key] = _validate_clean_summary(child, child_field)
        elif expected_type is list:
            if key in {
                "allowed_files",
                "forbidden_files",
                "untracked_files",
                "unrelated_dirty_changes",
                "generated_unreviewed",
            }:
                normalized[key] = _validate_string_list(
                    child,
                    child_field,
                    allow_empty=key != "allowed_files",
                    project_paths=True,
                )
            elif field == "collaboration":
                if not isinstance(child, list):
                    raise SnapshotError(f"snapshot field {child_field} must be a list")
                normalized[key] = [
                    _validate_structured_item(
                        item,
                        child_field,
                        index,
                        allowed=ASSIGNMENT_ITEM_ALLOWED,
                        required=ASSIGNMENT_ITEM_REQUIRED,
                        allow_string=False,
                        required_any=({"runtime_agent_id"}, {"spawn_call_id"}),
                    )
                    for index, item in enumerate(child)
                ]
            elif field == "validation" and key == "results":
                normalized[key] = _validate_recovery_item_list(
                    child,
                    child_field,
                    allowed=VALIDATION_RESULT_ALLOWED,
                    required=VALIDATION_RESULT_REQUIRED,
                    allow_empty=False,
                )
            elif field == "validation" and key == "acceptance_matrix":
                normalized[key] = _validate_recovery_item_list(
                    child,
                    child_field,
                    allowed=ACCEPTANCE_ITEM_ALLOWED,
                    required=ACCEPTANCE_ITEM_REQUIRED,
                    allow_empty=False,
                )
            else:
                require_non_empty = (
                    (field == "validation" and key == "commands")
                    or (field == "progress" and key == "completed_steps")
                    or (
                        field == "scope"
                        and key in {"deliverables", "acceptance_criteria", "out_of_scope"}
                    )
                )
                normalized[key] = _validate_string_list(
                    child,
                    child_field,
                    allow_empty=not require_non_empty,
                )
        else:  # pragma: no cover - schemas above are static.
            raise SnapshotError(f"unsupported nested schema type for {child_field}")

    if field == "validation" and "status" in normalized:
        validation_status = normalized.get("status")
        if validation_status not in VALIDATION_STATUS_VALUES:
            raise SnapshotError(
                "snapshot field validation.status must be one of: "
                + ", ".join(sorted(VALIDATION_STATUS_VALUES))
            )
    if field == "managed_workflow":
        for key in ("workflow_id", "run_id", "slice_id", "checkpoint_event"):
            if not _MANAGED_IDENTIFIER_PATTERN.fullmatch(normalized[key]):
                raise SnapshotError(
                    f"snapshot field managed_workflow.{key} must be a safe 1-128 character identifier"
                )
        if normalized["workflow_control_status"] not in {"contract-required", "full-runtime"}:
            raise SnapshotError(
                "snapshot field managed_workflow.workflow_control_status must be "
                "contract-required or full-runtime"
            )
        if not DIGEST_PATTERN.fullmatch(normalized["state_sha256"]):
            raise SnapshotError(
                "snapshot field managed_workflow.state_sha256 must be a lowercase SHA-256 digest"
            )
        if not allow_legacy_managed_workflow:
            if (
                normalized["binding_schema_version"]
                != WORKFLOW_CHECKPOINT_BINDING_SCHEMA_VERSION
            ):
                raise SnapshotError(
                    "snapshot field managed_workflow.binding_schema_version is invalid"
                )
            if not _MANAGED_IDENTIFIER_PATTERN.fullmatch(normalized["route_id"]):
                raise SnapshotError(
                    "snapshot field managed_workflow.route_id must be a safe 1-128 "
                    "character identifier"
                )
            for key in (
                "checkpoint_admission_sha256",
                "route_sha256",
                "implementation_root_sha256",
            ):
                if not DIGEST_PATTERN.fullmatch(normalized[key]):
                    raise SnapshotError(
                        f"snapshot field managed_workflow.{key} must be a lowercase "
                        "SHA-256 digest"
                    )
        if normalized["completion_authority"] != "Verification Gate":
            raise SnapshotError(
                "snapshot field managed_workflow.completion_authority must be Verification Gate"
            )
        canonical_state_path = _canonical_managed_workflow_state_path(normalized)
        if normalized["state_relative_path"] != canonical_state_path:
            raise SnapshotError(
                "snapshot field managed_workflow.state_relative_path must equal the canonical path "
                f"{canonical_state_path}"
            )
    return normalized


def validate_snapshot_payload(
    snapshot: Any,
    task_id: str | None = None,
    *,
    schema_version: str = SCHEMA_VERSION,
) -> dict[str, Any]:
    if schema_version not in {SCHEMA_VERSION, LEGACY_SCHEMA_VERSION}:
        raise SnapshotError("snapshot payload uses an unsupported schema_version")
    _validate_snapshot_safety(snapshot)
    normalized = dict(snapshot)
    embedded_task_id = normalized.get("task_id")
    if task_id is not None:
        if embedded_task_id in (None, ""):
            normalized["task_id"] = task_id
        elif embedded_task_id != task_id:
            raise SnapshotError("snapshot task_id does not match the requested task_id")

    unknown = sorted(set(normalized) - ALLOWED_SNAPSHOT_FIELDS)
    if unknown:
        raise SnapshotError(f"snapshot contains unknown recovery fields: {', '.join(unknown)}")
    missing = sorted(REQUIRED_SNAPSHOT_FIELDS - set(normalized))
    if missing:
        raise SnapshotError(f"snapshot is missing required recovery fields: {', '.join(missing)}")
    for field in sorted(STRING_SNAPSHOT_FIELDS):
        if not isinstance(normalized[field], str):
            raise SnapshotError(f"snapshot field {field} must be a string")
    for field in sorted(NON_EMPTY_STRING_FIELDS):
        normalized[field] = _validate_clean_summary(normalized[field], field)
    for field in sorted(OBJECT_SNAPSHOT_FIELDS):
        normalized[field] = _validate_object_field(normalized[field], field)
    for field in sorted(OPTIONAL_OBJECT_SNAPSHOT_FIELDS & set(normalized)):
        normalized[field] = _validate_object_field(
            normalized[field],
            field,
            allow_legacy_managed_workflow=(
                field == "managed_workflow" and schema_version == LEGACY_SCHEMA_VERSION
            ),
        )
    managed_workflow = normalized.get("managed_workflow")
    if (
        schema_version == SCHEMA_VERSION
        and isinstance(managed_workflow, dict)
        and normalized["route"] != managed_workflow.get("route_id")
    ):
        raise SnapshotError(
            "snapshot field route must equal managed_workflow.route_id"
        )
    for field in sorted(LIST_SNAPSHOT_FIELDS):
        if not isinstance(normalized[field], list):
            raise SnapshotError(f"snapshot field {field} must be a list")
    validate_task_id(normalized["task_id"])
    normalized["status"] = _validate_clean_summary(normalized["status"], "status")
    if normalized["status"] not in STATUS_VALUES:
        raise SnapshotError("snapshot field status must be one of: " + ", ".join(sorted(STATUS_VALUES)))

    normalized["changed_files"] = _validate_recovery_item_list(
        normalized["changed_files"],
        "changed_files",
        allowed=CHANGED_FILE_ITEM_ALLOWED,
        required=CHANGED_FILE_ITEM_REQUIRED,
    )
    normalized["evidence_links"] = _validate_recovery_item_list(
        normalized["evidence_links"],
        "evidence_links",
        allowed=EVIDENCE_LINK_ITEM_ALLOWED,
        required=EVIDENCE_LINK_ITEM_REQUIRED,
    )
    for field in ("done_conditions", "decisions", "assumptions", "blockers", "risks", "next_actions"):
        allow_empty = field in {"blockers", "risks"} or (
            field == "next_actions" and normalized["status"] in COMPLETED_STATUS_VALUES
        )
        normalized[field] = _validate_structured_list(
            normalized[field],
            field,
            allow_empty=allow_empty,
        )
    if normalized["status"] in {"completed", "closed"}:
        validation = normalized["validation"]
        if validation.get("status") != "pass":
            raise SnapshotError(
                "completed or closed snapshots require validation.status=pass"
            )
        if validation.get("completion_decision") != "completed":
            raise SnapshotError(
                "completed or closed snapshots require validation.completion_decision=completed"
            )
        if validation.get("pending") != []:
            raise SnapshotError(
                "completed or closed snapshots require validation.pending=[]"
            )
        if normalized["blockers"] != []:
            raise SnapshotError("completed or closed snapshots require blockers=[]")
        acceptance_matrix = validation.get("acceptance_matrix")
        if not isinstance(acceptance_matrix, list) or not acceptance_matrix or any(
            not isinstance(item, dict) or item.get("status") != "pass"
            for item in acceptance_matrix
        ):
            raise SnapshotError(
                "completed or closed snapshots require every acceptance_matrix item to pass"
            )
    _validate_snapshot_safety(normalized)
    return normalized


def resolve_implementation_root(value: str | os.PathLike[str]) -> Path:
    candidate = Path(value)
    if not candidate.is_absolute():
        raise SnapshotError("implementation_root must be an explicit absolute path")
    try:
        resolved = candidate.resolve(strict=True)
    except FileNotFoundError as exc:
        raise SnapshotError("implementation_root must already exist") from exc
    if not resolved.is_dir():
        raise SnapshotError("implementation_root must be a directory")
    return resolved


def _using_windows_storage() -> bool:
    return os.name == "nt" and windows_storage is not None


def _close_directory_descriptor(descriptor: Any) -> None:
    if _using_windows_storage():
        windows_storage.close_directory(descriptor)
    else:
        os.close(descriptor)


def _duplicate_directory_descriptor(descriptor: Any) -> Any:
    if _using_windows_storage():
        return windows_storage.duplicate_directory(descriptor)
    return os.dup(descriptor)


def _stat_open_descriptor(descriptor: Any) -> Any:
    if _using_windows_storage():
        if isinstance(descriptor, windows_storage.DirectoryHandle):
            return windows_storage.stat_directory(descriptor)
        return windows_storage.stat_fd(descriptor)
    return os.fstat(descriptor)


def _stat_child(parent: Any, name: str) -> Any:
    if _using_windows_storage():
        return windows_storage.stat_child(parent, name)
    return os.stat(name, dir_fd=parent, follow_symlinks=False)


def _list_directory(descriptor: Any) -> list[str]:
    if _using_windows_storage():
        return windows_storage.list_directory(descriptor)
    return os.listdir(descriptor)


def _open_regular_read(parent: Any, name: str) -> int:
    if _using_windows_storage():
        return windows_storage.open_regular_read(parent, name)
    return os.open(name, _regular_read_flags(), dir_fd=parent)


def _unlink_child(parent: Any, name: str) -> None:
    if _using_windows_storage():
        windows_storage.unlink_child(parent, name)
    else:
        os.unlink(name, dir_fd=parent)


def _replace_child(parent: Any, source: str, target: str) -> None:
    if _using_windows_storage():
        windows_storage.replace_child(parent, source, target)
    else:
        os.replace(source, target, src_dir_fd=parent, dst_dir_fd=parent)


def _acquire_storage_lock(*parts: object) -> Any:
    if _using_windows_storage():
        return windows_storage.acquire_mutex(parts)
    return None


def _release_storage_lock(lock: Any) -> None:
    if _using_windows_storage() and lock is not None:
        windows_storage.release_mutex(lock)


def _require_secure_storage_platform() -> None:
    if _using_windows_storage():
        return
    if (
        os.name != "posix"
        or fcntl is None
        or not hasattr(os, "O_DIRECTORY")
        or not hasattr(os, "O_NOFOLLOW")
        or not hasattr(os, "O_NONBLOCK")
    ):
        raise SnapshotError(
            "unsupported secure snapshot platform: POSIX dir_fd, O_NOFOLLOW, O_NONBLOCK, "
            "directory flock and inode revalidation, or Windows handle-relative storage "
            "with reparse rejection are required; no unsafe fallback is permitted"
        )


def _directory_open_flags(*, traverse_only: bool = False) -> int:
    access = getattr(os, "O_SEARCH", os.O_RDONLY) if traverse_only else os.O_RDONLY
    flags = access | os.O_DIRECTORY | os.O_NOFOLLOW
    if hasattr(os, "O_CLOEXEC"):
        flags |= os.O_CLOEXEC
    return flags


def _regular_read_flags() -> int:
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    if hasattr(os, "O_CLOEXEC"):
        flags |= os.O_CLOEXEC
    return flags


def _identity(stat_result: os.stat_result) -> tuple[int, int]:
    return stat_result.st_dev, stat_result.st_ino


def _root_identity(root: Path, root_stat: os.stat_result) -> str:
    payload = f"{root}\0{root_stat.st_dev}\0{root_stat.st_ino}"
    return sha256_text(payload)


def _fsync_directory_fd(descriptor: Any, label: str) -> None:
    if _using_windows_storage():
        try:
            windows_storage.flush_directory(descriptor)
        except OSError as exc:
            raise SnapshotError(
                f"{label} directory flush failed; durability is indeterminate"
            ) from exc
        return
    try:
        os.fsync(descriptor)
    except OSError as exc:
        unsupported = {
            getattr(errno, "EINVAL", -1),
            getattr(errno, "ENOTSUP", -1),
            getattr(errno, "EOPNOTSUPP", -1),
        }
        if exc.errno in unsupported:
            return
        raise SnapshotError(f"{label} directory fsync failed; durability is indeterminate") from exc


def _open_root_fd(
    root: Path,
    *,
    create_children: bool = False,
    create_files: bool = False,
    traverse_only: bool = False,
) -> tuple[Any, Any]:
    _require_secure_storage_platform()
    if _using_windows_storage():
        descriptor = None
        comparison = None
        try:
            descriptor, root_stat = windows_storage.open_root(
                root,
                create_children=create_children,
                create_files=create_files,
            )
            comparison, path_stat = windows_storage.open_root(root)
            if (
                not stat.S_ISDIR(root_stat.st_mode)
                or not stat.S_ISDIR(path_stat.st_mode)
                or _identity(root_stat) != _identity(path_stat)
            ):
                raise SnapshotError("implementation_root identity changed while opening secure storage")
            result = descriptor
            descriptor = None
            return result, root_stat
        except OSError as exc:
            raise SnapshotError(
                "cannot securely open implementation_root without following reparse points"
            ) from exc
        finally:
            if comparison is not None:
                _close_directory_descriptor(comparison)
            if descriptor is not None:
                _close_directory_descriptor(descriptor)
    try:
        descriptor = os.open(root, _directory_open_flags(traverse_only=traverse_only))
    except OSError as exc:
        raise SnapshotError("cannot securely open implementation_root without following links") from exc
    try:
        root_stat = os.fstat(descriptor)
        path_stat = os.stat(root, follow_symlinks=False)
        if not stat.S_ISDIR(root_stat.st_mode) or not stat.S_ISDIR(path_stat.st_mode):
            raise SnapshotError("implementation_root identity is not a real directory")
        if _identity(root_stat) != _identity(path_stat):
            raise SnapshotError("implementation_root identity changed while opening secure storage")
        return descriptor, root_stat
    except BaseException:
        os.close(descriptor)
        raise


def _open_child_directory(
    parent_fd: Any,
    name: str,
    *,
    create: bool,
    label: str,
    child_create_dirs: bool = False,
    child_create_files: bool = False,
    traverse_only: bool = False,
) -> tuple[Any | None, bool]:
    if _using_windows_storage():
        try:
            descriptor, created = windows_storage.open_child_directory(
                parent_fd,
                name,
                create=create,
                create_children=child_create_dirs,
                create_files=child_create_files,
            )
        except OSError as exc:
            raise SnapshotError(
                f"cannot securely open {label}; reparse paths are forbidden"
            ) from exc
        if descriptor is not None and created:
            try:
                _fsync_directory_fd(parent_fd, f"parent of {label}")
            except BaseException:
                _close_directory_descriptor(descriptor)
                raise
        return descriptor, created

    created = False
    open_flags = _directory_open_flags(traverse_only=traverse_only and not create)
    try:
        descriptor = os.open(name, open_flags, dir_fd=parent_fd)
    except FileNotFoundError:
        if not create:
            return None, False
        try:
            os.mkdir(name, mode=0o700, dir_fd=parent_fd)
            created = True
            _fsync_directory_fd(parent_fd, f"parent of {label}")
        except FileExistsError:
            pass
        except OSError as exc:
            raise SnapshotError(f"cannot create secure project-context directory: {label}") from exc
        try:
            descriptor = os.open(name, open_flags, dir_fd=parent_fd)
        except OSError as exc:
            raise SnapshotError(f"cannot securely open newly created directory: {label}") from exc
    except OSError as exc:
        raise SnapshotError(f"cannot securely open {label}; symlink/reparse paths are forbidden") from exc

    opened_stat = os.fstat(descriptor)
    if not stat.S_ISDIR(opened_stat.st_mode):
        os.close(descriptor)
        raise SnapshotError(f"project-context path is not a real directory: {label}")
    return descriptor, created


def _revalidate_open_directory(parent_fd: Any, name: str, descriptor: Any, label: str) -> None:
    try:
        path_stat = _stat_child(parent_fd, name)
        opened_stat = _stat_open_descriptor(descriptor)
    except OSError as exc:
        raise SnapshotError(f"{label} identity changed or disappeared") from exc
    if (
        not stat.S_ISDIR(path_stat.st_mode)
        or not stat.S_ISDIR(opened_stat.st_mode)
        or _identity(path_stat) != _identity(opened_stat)
    ):
        raise SnapshotError(f"{label} identity changed or was swapped")


def _revalidate_root(root: Path, descriptor: Any) -> None:
    if _using_windows_storage():
        comparison = None
        try:
            comparison, path_stat = windows_storage.open_root(root)
            opened_stat = _stat_open_descriptor(descriptor)
        except OSError as exc:
            raise SnapshotError("implementation_root identity changed or disappeared") from exc
        finally:
            if comparison is not None:
                _close_directory_descriptor(comparison)
    else:
        try:
            path_stat = os.stat(root, follow_symlinks=False)
            opened_stat = os.fstat(descriptor)
        except OSError as exc:
            raise SnapshotError("implementation_root identity changed or disappeared") from exc
    if (
        not stat.S_ISDIR(path_stat.st_mode)
        or not stat.S_ISDIR(opened_stat.st_mode)
        or _identity(path_stat) != _identity(opened_stat)
    ):
        raise SnapshotError("implementation_root identity changed or was swapped")


@contextmanager
def _secure_tasks_storage(
    implementation_root: str | os.PathLike[str],
    project_slug: str,
    *,
    create: bool,
    exclusive: bool,
) -> Generator[dict[str, Any] | None, None, None]:
    safe_project_slug = validate_project_slug(project_slug)
    root = resolve_implementation_root(implementation_root)
    root_fd, root_stat = _open_root_fd(root, create_children=create)
    opened: list[Any] = [root_fd]
    lock_handle: Any | None = None
    locked = False
    try:
        context_fd, _ = _open_child_directory(
            root_fd,
            CONTEXT_DIRNAME,
            create=create,
            label=CONTEXT_DIRNAME,
            child_create_dirs=create,
        )
        if context_fd is None:
            yield None
            return
        opened.append(context_fd)
        project_fd, _ = _open_child_directory(
            context_fd,
            safe_project_slug,
            create=create,
            label=f"{CONTEXT_DIRNAME}/{safe_project_slug}",
            child_create_dirs=create,
        )
        if project_fd is None:
            yield None
            return
        opened.append(project_fd)
        tasks_fd, _ = _open_child_directory(
            project_fd,
            TASKS_DIRNAME,
            create=create,
            label=f"{CONTEXT_DIRNAME}/{safe_project_slug}/{TASKS_DIRNAME}",
            child_create_dirs=create,
        )
        if tasks_fd is None:
            yield None
            return
        opened.append(tasks_fd)

        try:
            if _using_windows_storage():
                lock_handle = _acquire_storage_lock(
                    "inventory", _root_identity(root, root_stat), safe_project_slug
                )
            else:
                assert fcntl is not None
                fcntl.flock(tasks_fd, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
            locked = True
        except OSError as exc:
            raise SnapshotError("cannot acquire the cross-process task inventory lock") from exc

        _revalidate_root(root, root_fd)
        _revalidate_open_directory(root_fd, CONTEXT_DIRNAME, context_fd, CONTEXT_DIRNAME)
        _revalidate_open_directory(
            context_fd,
            safe_project_slug,
            project_fd,
            f"project directory {safe_project_slug}",
        )
        _revalidate_open_directory(project_fd, TASKS_DIRNAME, tasks_fd, TASKS_DIRNAME)
        yield {
            "root": root,
            "root_fd": root_fd,
            "root_stat": root_stat,
            "root_identity": _root_identity(root, root_stat),
            "context_fd": context_fd,
            "project_fd": project_fd,
            "project_slug": safe_project_slug,
            "tasks_fd": tasks_fd,
            "tasks_path": root / CONTEXT_DIRNAME / safe_project_slug / TASKS_DIRNAME,
        }
    finally:
        if locked:
            try:
                if _using_windows_storage():
                    _release_storage_lock(lock_handle)
                else:
                    assert fcntl is not None
                    fcntl.flock(opened[-1], fcntl.LOCK_UN)
            except OSError:
                pass
        for descriptor in reversed(opened):
            try:
                _close_directory_descriptor(descriptor)
            except OSError:
                pass


def _revalidate_tasks_storage(handle: dict[str, Any]) -> None:
    _revalidate_root(handle["root"], handle["root_fd"])
    _revalidate_open_directory(
        handle["root_fd"],
        CONTEXT_DIRNAME,
        handle["context_fd"],
        CONTEXT_DIRNAME,
    )
    _revalidate_open_directory(
        handle["context_fd"],
        handle["project_slug"],
        handle["project_fd"],
        f"project directory {handle['project_slug']}",
    )
    _revalidate_open_directory(
        handle["project_fd"],
        TASKS_DIRNAME,
        handle["tasks_fd"],
        TASKS_DIRNAME,
    )


@contextmanager
def _secure_task_from_tasks_storage(
    tasks_handle: dict[str, Any],
    task_id: str,
    *,
    create: bool,
    write: bool,
) -> Generator[dict[str, Any], None, None]:
    safe_task_id = validate_task_id(task_id)
    task_fd, _ = _open_child_directory(
        tasks_handle["tasks_fd"],
        safe_task_id,
        create=create,
        label=(
            f"{CONTEXT_DIRNAME}/{tasks_handle['project_slug']}/"
            f"{TASKS_DIRNAME}/{safe_task_id}"
        ),
        child_create_dirs=write,
    )
    if task_fd is None:
        raise SnapshotError(f"no current snapshot exists for task {safe_task_id}")
    snapshot_fd: Any | None = None
    lock_handle: Any | None = None
    locked = False
    try:
        snapshot_fd, _ = _open_child_directory(
            task_fd,
            SNAPSHOT_DIRNAME,
            create=create,
            label=(
                f"{CONTEXT_DIRNAME}/{tasks_handle['project_slug']}/{TASKS_DIRNAME}/"
                f"{safe_task_id}/{SNAPSHOT_DIRNAME}"
            ),
            child_create_files=write,
        )
        if snapshot_fd is None:
            raise SnapshotError(f"no current snapshot exists for task {safe_task_id}")
        try:
            if _using_windows_storage():
                lock_handle = _acquire_storage_lock(
                    "task", tasks_handle["root_identity"],
                    tasks_handle["project_slug"], safe_task_id
                )
            else:
                assert fcntl is not None
                fcntl.flock(snapshot_fd, fcntl.LOCK_EX if write else fcntl.LOCK_SH)
            locked = True
        except OSError as exc:
            raise SnapshotError("cannot acquire the cross-process task snapshot lock") from exc
        _revalidate_tasks_storage(tasks_handle)
        _revalidate_open_directory(
            tasks_handle["tasks_fd"],
            safe_task_id,
            task_fd,
            f"task directory {safe_task_id}",
        )
        _revalidate_open_directory(
            task_fd,
            SNAPSHOT_DIRNAME,
            snapshot_fd,
            f"snapshot directory for task {safe_task_id}",
        )
        task_path = tasks_handle["tasks_path"] / safe_task_id
        yield {
            **tasks_handle,
            "task_fd": task_fd,
            "snapshot_fd": snapshot_fd,
            "task_id": safe_task_id,
            "task_path": task_path,
            "snapshot_path": task_path / SNAPSHOT_DIRNAME,
        }
    finally:
        if locked:
            try:
                if _using_windows_storage():
                    _release_storage_lock(lock_handle)
                else:
                    assert fcntl is not None
                    assert snapshot_fd is not None
                    fcntl.flock(snapshot_fd, fcntl.LOCK_UN)
            except OSError:
                pass
        if snapshot_fd is not None:
            _close_directory_descriptor(snapshot_fd)
        _close_directory_descriptor(task_fd)


@contextmanager
def _secure_task_storage(
    implementation_root: str | os.PathLike[str],
    project_slug: str,
    task_id: str,
    *,
    create: bool,
    write: bool = False,
) -> Generator[dict[str, Any], None, None]:
    safe_task_id = validate_task_id(task_id)
    # Every save takes the exclusive inventory lock because it may create a task
    # or change whether that task is an unfinished resume candidate.
    with _secure_tasks_storage(
        implementation_root,
        project_slug,
        create=create,
        exclusive=write,
    ) as tasks_handle:
        if tasks_handle is None:
            raise SnapshotError(f"no current snapshot exists for task {safe_task_id}")
        with _secure_task_from_tasks_storage(
            tasks_handle,
            safe_task_id,
            create=create,
            write=write,
        ) as handle:
            yield handle


def _revalidate_storage(handle: dict[str, Any]) -> None:
    _revalidate_tasks_storage(handle)
    _revalidate_open_directory(
        handle["tasks_fd"],
        handle["task_id"],
        handle["task_fd"],
        f"task directory {handle['task_id']}",
    )
    _revalidate_open_directory(
        handle["task_fd"],
        SNAPSHOT_DIRNAME,
        handle["snapshot_fd"],
        f"snapshot directory for task {handle['task_id']}",
    )


def _read_fd_bounded(descriptor: int, label: str, *, limit: int = MAX_SNAPSHOT_BYTES) -> str:
    chunks: list[bytes] = []
    remaining = limit + 1
    while remaining > 0:
        chunk = os.read(descriptor, min(READ_CHUNK_BYTES, remaining))
        if not chunk:
            break
        chunks.append(chunk)
        remaining -= len(chunk)
    raw = b"".join(chunks)
    if len(raw) > limit:
        raise SnapshotError(f"{label} exceeds the {limit}-byte limit")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise SnapshotError(f"{label} is not valid UTF-8") from exc


def _is_owned_temp_name(name: str) -> bool:
    return (
        name.startswith(TEMP_PREFIX)
        and name.endswith(TEMP_SUFFIX)
        and len(name) > len(TEMP_PREFIX) + len(TEMP_SUFFIX)
    )


def _inspect_task_entries(
    handle: dict[str, Any],
    *,
    clean_orphans: bool,
    allowed_temp: str | None = None,
) -> int:
    try:
        entries = _list_directory(handle["snapshot_fd"])
    except OSError as exc:
        raise SnapshotError("cannot list the locked task snapshot directory") from exc
    removed = False
    unexpected: list[str] = []
    for name in entries:
        if name == SNAPSHOT_FILENAME:
            continue
        if allowed_temp is not None and name == allowed_temp:
            continue
        if _is_owned_temp_name(name):
            try:
                item_stat = _stat_child(handle["snapshot_fd"], name)
                if not stat.S_ISREG(item_stat.st_mode):
                    raise SnapshotError(f"owned orphan temp is not a regular file: {name}")
                if clean_orphans:
                    _unlink_child(handle["snapshot_fd"], name)
                    removed = True
            except SnapshotError:
                raise
            except OSError as exc:
                action = "clean" if clean_orphans else "inspect"
                raise SnapshotError(f"cannot {action} owned orphan temp: {name}") from exc
            continue
        unexpected.append(name)
    if removed:
        _fsync_directory_fd(handle["snapshot_fd"], "task snapshot cleanup")
    if unexpected:
        raise SnapshotError(
            "unexpected extra/history files are forbidden in a single-snapshot task directory: "
            + ", ".join(sorted(unexpected))
        )

    try:
        current_stat = _stat_child(handle["snapshot_fd"], SNAPSHOT_FILENAME)
    except FileNotFoundError:
        return 0
    except OSError as exc:
        raise SnapshotError("cannot inspect current-context.md") from exc
    if not stat.S_ISREG(current_stat.st_mode):
        raise SnapshotError("current-context.md must be a real regular file")
    return 1


def _validate_reference_ancestry(root_fd: int, value: str, field: str) -> None:
    parts = PurePosixPath(value).parts
    descriptor = _duplicate_directory_descriptor(root_fd)
    try:
        for index, part in enumerate(parts):
            last = index == len(parts) - 1
            if last:
                try:
                    item_stat = _stat_child(descriptor, part)
                except FileNotFoundError:
                    return
                except OSError as exc:
                    raise SnapshotError(f"cannot safely inspect {field} reference: {value}") from exc
                if stat.S_ISLNK(item_stat.st_mode):
                    raise SnapshotError(f"{field} reference crosses a symlink: {value}")
                return
            try:
                child, _ = _open_child_directory(
                    descriptor, part, create=False, label=f"{field} reference ancestor"
                )
                if child is None:
                    return
            except FileNotFoundError:
                return
            except OSError as exc:
                raise SnapshotError(f"{field} reference crosses a symlink or non-directory: {value}") from exc
            _close_directory_descriptor(descriptor)
            descriptor = child
    finally:
        _close_directory_descriptor(descriptor)


def _verify_managed_workflow_state(
    root_fd: Any,
    managed_workflow: dict[str, Any],
) -> dict[str, Any]:
    state_relative_path = managed_workflow["state_relative_path"]
    expected_digest = managed_workflow["state_sha256"]
    canonical_state_path = _canonical_managed_workflow_state_path(managed_workflow)
    if state_relative_path != canonical_state_path:
        raise SnapshotError(
            "managed workflow state path must equal the canonical path "
            f"{canonical_state_path}"
        )
    parts = PurePosixPath(state_relative_path).parts
    directory_fds: list[Any] = [_duplicate_directory_descriptor(root_fd)]
    state_fd: int | None = None
    try:
        for index, part in enumerate(parts[:-1]):
            try:
                child_fd, _ = _open_child_directory(
                    directory_fds[-1],
                    part,
                    create=False,
                    label=f"managed workflow state directory {index}",
                )
                if child_fd is None:
                    raise FileNotFoundError(part)
            except FileNotFoundError as exc:
                raise SnapshotError(
                    "managed workflow state path does not exist: "
                    f"{state_relative_path}"
                ) from exc
            except SnapshotError:
                raise
            except OSError as exc:
                raise SnapshotError(
                    "managed workflow state path crosses a symlink, reparse point, "
                    f"or non-directory: {state_relative_path}"
                ) from exc
            directory_fds.append(child_fd)
            _revalidate_open_directory(
                directory_fds[-2],
                part,
                child_fd,
                f"managed workflow state directory {index}",
            )

        try:
            state_fd = _open_regular_read(directory_fds[-1], parts[-1])
        except FileNotFoundError as exc:
            raise SnapshotError(
                "managed workflow state path does not exist: "
                f"{state_relative_path}"
            ) from exc
        except OSError as exc:
            raise SnapshotError(
                "managed workflow state cannot be opened without following links/reparse points: "
                f"{state_relative_path}"
            ) from exc

        opened_stat = _stat_open_descriptor(state_fd)
        if not stat.S_ISREG(opened_stat.st_mode):
            raise SnapshotError("managed workflow state must be a regular file")
        if opened_stat.st_size > MAX_WORKFLOW_STATE_BYTES:
            raise SnapshotError(
                f"managed workflow state exceeds {MAX_WORKFLOW_STATE_BYTES} bytes"
            )
        try:
            path_stat = _stat_child(directory_fds[-1], parts[-1])
        except OSError as exc:
            raise SnapshotError(
                "managed workflow state identity changed during validation"
            ) from exc
        if (
            not stat.S_ISREG(path_stat.st_mode)
            or _identity(path_stat) != _identity(opened_stat)
        ):
            raise SnapshotError(
                "managed workflow state identity changed or was swapped"
            )

        digest = hashlib.sha256()
        chunks: list[bytes] = []
        read_bytes = 0
        while True:
            try:
                chunk = os.read(state_fd, READ_CHUNK_BYTES)
            except OSError as exc:
                raise SnapshotError("cannot read managed workflow state safely") from exc
            if not chunk:
                break
            read_bytes += len(chunk)
            if read_bytes > MAX_WORKFLOW_STATE_BYTES:
                raise SnapshotError(
                    f"managed workflow state exceeds {MAX_WORKFLOW_STATE_BYTES} bytes"
                )
            digest.update(chunk)
            chunks.append(chunk)

        for index in range(len(directory_fds) - 1, 0, -1):
            _revalidate_open_directory(
                directory_fds[index - 1],
                parts[index - 1],
                directory_fds[index],
                f"managed workflow state directory {index - 1}",
            )
        try:
            current_stat = _stat_child(directory_fds[-1], parts[-1])
            final_opened_stat = _stat_open_descriptor(state_fd)
        except OSError as exc:
            raise SnapshotError(
                "managed workflow state identity changed during validation"
            ) from exc
        if (
            not stat.S_ISREG(current_stat.st_mode)
            or _identity(current_stat) != _identity(opened_stat)
        ):
            raise SnapshotError(
                "managed workflow state identity changed or was swapped"
            )
        if (
            _identity(final_opened_stat) != _identity(opened_stat)
            or final_opened_stat.st_size != opened_stat.st_size
            or final_opened_stat.st_mtime_ns != opened_stat.st_mtime_ns
            or final_opened_stat.st_ctime_ns != opened_stat.st_ctime_ns
        ):
            raise SnapshotError(
                "managed workflow state changed while its SHA-256 was being verified"
            )
        if digest.hexdigest() != expected_digest:
            raise SnapshotError(
                "managed workflow state SHA-256 does not match state_sha256"
            )
        raw_state = b"".join(chunks)
        try:
            state_text = raw_state.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise SnapshotError("managed workflow state is not valid UTF-8") from exc
        state = strict_json_loads(state_text)
        if not isinstance(state, dict):
            raise SnapshotError("managed workflow state JSON must be an object")
        for _, value in _walk_json(state, label="managed workflow state"):
            if isinstance(value, float) and not math.isfinite(value):
                raise SnapshotError("managed workflow state contains a non-finite JSON number")
        _validate_managed_workflow_state_identity(state, managed_workflow)
        return state
    finally:
        if state_fd is not None:
            os.close(state_fd)
        for descriptor in reversed(directory_fds):
            _close_directory_descriptor(descriptor)


def _validate_snapshot_references(
    snapshot: dict[str, Any], root_fd: int
) -> dict[str, Any] | None:
    references: list[tuple[str, str]] = []
    references.extend(
        ("changed_files", item["path"])
        for item in snapshot["changed_files"]
        if "path" in item
    )
    references.extend(
        ("evidence_links", item["path"])
        for item in snapshot["evidence_links"]
        if "path" in item
    )
    managed_workflow = snapshot.get("managed_workflow")
    verified_workflow_state: dict[str, Any] | None = None
    if isinstance(managed_workflow, dict) and "state_relative_path" in managed_workflow:
        workflow_state = _verify_managed_workflow_state(root_fd, managed_workflow)
        verified_workflow_state = workflow_state
        if snapshot["status"] in {"completed", "closed"} and (
            workflow_state.get("status") != "closed_done"
            or workflow_state.get("completion_decision") != "done"
        ):
            raise SnapshotError(
                "completed or closed managed snapshots require workflow state "
                "status=closed_done and completion_decision=done"
            )
    for object_field, list_fields in (
        ("scope", ("allowed_files", "forbidden_files")),
        (
            "workspace_state",
            (
                "untracked_files",
                "unrelated_dirty_changes",
                "generated_unreviewed",
            ),
        ),
    ):
        nested = snapshot[object_field]
        if set(nested) == {NA_REASON_FIELD}:
            continue
        for list_field in list_fields:
            references.extend(
                (f"{object_field}.{list_field}", item)
                for item in nested.get(list_field, [])
            )
    for field, value in references:
        _validate_reference_ancestry(root_fd, value, field)
    return verified_workflow_state


def context_root(
    implementation_root: str | os.PathLike[str],
    *,
    create: bool,
) -> tuple[Path, Path]:
    root = resolve_implementation_root(implementation_root)
    root_fd, _ = _open_root_fd(root, create_children=create)
    context_fd: int | None = None
    try:
        context_fd, _ = _open_child_directory(
            root_fd,
            CONTEXT_DIRNAME,
            create=create,
            label=CONTEXT_DIRNAME,
        )
        if context_fd is not None:
            _revalidate_root(root, root_fd)
            _revalidate_open_directory(root_fd, CONTEXT_DIRNAME, context_fd, CONTEXT_DIRNAME)
        return root, root / CONTEXT_DIRNAME
    finally:
        if context_fd is not None:
            _close_directory_descriptor(context_fd)
        _close_directory_descriptor(root_fd)


def task_directory(
    implementation_root: str | os.PathLike[str],
    project_slug: str,
    task_id: str,
    *,
    create: bool,
) -> Path:
    safe_task_id = validate_task_id(task_id)
    root = resolve_implementation_root(implementation_root)
    with _secure_task_storage(
        root,
        project_slug,
        safe_task_id,
        create=create,
        write=create,
    ) as handle:
        _revalidate_storage(handle)
        return handle["task_path"]


def snapshot_path(
    implementation_root: str | os.PathLike[str],
    project_slug: str,
    task_id: str,
    *,
    create: bool,
) -> Path:
    safe_task_id = validate_task_id(task_id)
    root = resolve_implementation_root(implementation_root)
    with _secure_task_storage(
        root,
        project_slug,
        safe_task_id,
        create=create,
        write=create,
    ) as handle:
        retained = _inspect_task_entries(handle, clean_orphans=False)
        if retained not in {0, 1}:  # pragma: no cover - helper enforces this invariant.
            raise SnapshotError("invalid current snapshot retention state")
        return handle["snapshot_path"] / SNAPSHOT_FILENAME


def _short_summary(value: Any, *, limit: int = 600) -> str:
    if value in (None, "", [], {}):
        return "未记录"
    if isinstance(value, str):
        rendered = " ".join(value.split())
    else:
        rendered = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    rendered = rendered.replace("|", "\\|")
    if len(rendered) > limit:
        return rendered[: limit - 1] + "…"
    return rendered


def build_envelope(
    project_slug: str,
    task_id: str,
    snapshot: dict[str, Any],
    *,
    revision: int,
    implementation_root: Path,
    implementation_root_identity: str,
    saved_at: str | None = None,
) -> dict[str, Any]:
    safe_project_slug = validate_project_slug(project_slug)
    safe_task_id = validate_task_id(task_id)
    validated = validate_snapshot_payload(snapshot, safe_task_id)
    if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
        raise SnapshotError("snapshot revision must be a positive integer")
    snapshot_json = canonical_json(validated)
    canonical_root = str(implementation_root)
    if not implementation_root.is_absolute():
        raise SnapshotError("envelope implementation_root must be canonical and absolute")
    if not DIGEST_PATTERN.fullmatch(implementation_root_identity):
        raise SnapshotError("implementation_root_identity must be a SHA-256 digest")
    return {
        "schema_version": SCHEMA_VERSION,
        "project_slug": safe_project_slug,
        "task_id": safe_task_id,
        "revision": revision,
        "saved_at": saved_at or now_iso(),
        "implementation_root": canonical_root,
        "implementation_root_identity": implementation_root_identity,
        "snapshot_sha256": sha256_text(snapshot_json),
        "snapshot": validated,
    }


def render_markdown(envelope: dict[str, Any]) -> str:
    snapshot = envelope["snapshot"]
    goal = snapshot.get("goal", snapshot.get("objective"))
    status = snapshot.get("status", snapshot.get("phase", snapshot.get("current_phase")))
    progress = snapshot.get("progress", snapshot.get("current_step"))
    next_action = snapshot.get("next_actions", snapshot.get("next_action"))
    dimensions = ", ".join(sorted(str(key) for key in snapshot)) or "无"
    control_json = json.dumps(envelope, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False)
    return (
        "# Wizard 当前任务上下文\n\n"
        "> 这是该任务唯一的当前恢复快照。旧快照已由原子替换移除；"
        "原始日志、工具输出和会话 transcript 不得写入本文件。\n\n"
        "## 快速恢复摘要\n\n"
        f"- 项目标识：`{envelope['project_slug']}`\n"
        f"- 任务编号：`{envelope['task_id']}`\n"
        f"- 工程根：`{envelope['implementation_root']}`\n"
        f"- 工程身份：`{envelope['implementation_root_identity']}`\n"
        f"- 快照修订号：`{envelope['revision']}`\n"
        f"- 保存时间：`{envelope['saved_at']}`\n"
        f"- 任务目标：{_short_summary(goal)}\n"
        f"- 当前状态：{_short_summary(status)}\n"
        f"- 当前进度：{_short_summary(progress)}\n"
        f"- 下一步：{_short_summary(next_action)}\n"
        f"- 已保存上下文维度：{dimensions}\n"
        f"- Snapshot SHA-256：`{envelope['snapshot_sha256']}`\n\n"
        "## 机器可读恢复上下文\n\n"
        f"{CONTROL_BEGIN}\n"
        "```json\n"
        f"{control_json}\n"
        "```\n"
        f"{CONTROL_END}\n"
    )


def parse_markdown(
    content: str,
    *,
    expected_project_slug: str | None = None,
    expected_task_id: str | None = None,
    expected_implementation_root: Path | None = None,
    expected_implementation_root_identity: str | None = None,
) -> dict[str, Any]:
    if len(content.encode("utf-8")) > MAX_SNAPSHOT_BYTES:
        raise SnapshotError(f"current-context.md exceeds the {MAX_SNAPSHOT_BYTES}-byte limit")
    begin = content.find(CONTROL_BEGIN)
    end = content.rfind(CONTROL_END)
    if begin < 0 or end < 0 or end <= begin:
        raise SnapshotError("current-context.md is missing its bounded JSON control block")
    if content.find(CONTROL_BEGIN, begin + len(CONTROL_BEGIN)) >= 0:
        raise SnapshotError("current-context.md contains more than one JSON control block")
    control = content[begin + len(CONTROL_BEGIN) : end].strip()
    control = control.replace("\r\n", "\n").replace("\r", "\n")
    if not control.startswith("```json\n") or not control.endswith("\n```"):
        raise SnapshotError("current-context.md JSON control block has invalid boundaries")
    envelope = strict_json_loads(control[len("```json\n") : -len("\n```")])
    if not isinstance(envelope, dict):
        raise SnapshotError("current-context.md control block must contain a JSON object")
    if set(envelope) != {
        "schema_version",
        "project_slug",
        "task_id",
        "revision",
        "saved_at",
        "implementation_root",
        "implementation_root_identity",
        "snapshot_sha256",
        "snapshot",
    }:
        raise SnapshotError("current-context.md control block fields do not match the snapshot schema")
    envelope_schema_version = envelope.get("schema_version")
    if envelope_schema_version not in {SCHEMA_VERSION, LEGACY_SCHEMA_VERSION}:
        raise SnapshotError("current-context.md uses an unsupported schema_version")

    project_slug = validate_project_slug(envelope.get("project_slug", ""))
    if expected_project_slug is not None and project_slug != expected_project_slug:
        raise SnapshotError("current-context.md project_slug does not match its project directory")
    task_id = validate_task_id(envelope.get("task_id", ""))
    if expected_task_id is not None and task_id != expected_task_id:
        raise SnapshotError("current-context.md task_id does not match its task directory")
    revision = envelope.get("revision")
    if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
        raise SnapshotError("current-context.md revision must be a positive integer")
    root_text = envelope.get("implementation_root")
    root_identity = envelope.get("implementation_root_identity")
    if (
        not isinstance(root_text, str)
        or not Path(root_text).is_absolute()
        or os.path.normpath(root_text) != root_text
        or str(Path(root_text)) != root_text
    ):
        raise SnapshotError("current-context.md implementation_root must be an absolute canonical path")
    if not isinstance(root_identity, str) or not DIGEST_PATTERN.fullmatch(root_identity):
        raise SnapshotError("current-context.md project identity must be a SHA-256 digest")
    if expected_implementation_root is not None and root_text != str(expected_implementation_root):
        raise SnapshotError("current-context.md implementation_root does not match the current project")
    if (
        expected_implementation_root_identity is not None
        and root_identity != expected_implementation_root_identity
    ):
        raise SnapshotError("current-context.md project identity does not match the current project")
    snapshot = validate_snapshot_payload(
        envelope.get("snapshot"),
        task_id,
        schema_version=str(envelope_schema_version),
    )
    digest = sha256_text(canonical_json(snapshot))
    if envelope.get("snapshot_sha256") != digest:
        raise SnapshotError("current-context.md snapshot digest does not match its JSON payload")
    try:
        saved_at_text = str(envelope.get("saved_at", ""))
        saved_at = datetime.fromisoformat(saved_at_text.replace("Z", "+00:00"))
        if not saved_at_text.endswith("Z") or saved_at.utcoffset() != timezone.utc.utcoffset(saved_at):
            raise ValueError("timestamp must be UTC and end in Z")
    except ValueError as exc:
        raise SnapshotError("current-context.md saved_at is not a valid UTC ISO-8601 timestamp") from exc
    normalized_content = content.replace("\r\n", "\n").replace("\r", "\n")
    if render_markdown(envelope) != normalized_content:
        raise SnapshotError("current-context.md differs from its deterministic snapshot rendering")
    return envelope


def _read_valid_snapshot(
    handle: dict[str, Any],
    task_id: str,
    *,
    clean_orphans: bool = False,
    allowed_temp: str | None = None,
    validate_references: bool = True,
    reference_evidence: dict[str, Any] | None = None,
) -> tuple[str, dict[str, Any]]:
    retained = _inspect_task_entries(
        handle,
        clean_orphans=clean_orphans,
        allowed_temp=allowed_temp,
    )
    if retained != 1:
        raise SnapshotError(f"no current snapshot exists for task {task_id}")
    try:
        descriptor = _open_regular_read(handle["snapshot_fd"], SNAPSHOT_FILENAME)
    except OSError as exc:
        raise SnapshotError("cannot securely open current-context.md without following links") from exc
    try:
        try:
            opened_before = _stat_open_descriptor(descriptor)
            path_before = _stat_child(handle["snapshot_fd"], SNAPSHOT_FILENAME)
        except OSError as exc:
            raise SnapshotError("current-context.md identity changed during secure open") from exc
        if (
            not stat.S_ISREG(opened_before.st_mode)
            or not stat.S_ISREG(path_before.st_mode)
        ):
            raise SnapshotError("current-context.md must be a real regular file")
        if (
            _snapshot_input_file_identity(opened_before)
            != _snapshot_input_file_identity(path_before)
        ):
            raise SnapshotError("current-context.md identity changed during secure open")
        content = _read_fd_bounded(descriptor, "current-context.md")
        try:
            opened_after = _stat_open_descriptor(descriptor)
            path_after = _stat_child(handle["snapshot_fd"], SNAPSHOT_FILENAME)
        except OSError as exc:
            raise SnapshotError("current-context.md identity changed during read") from exc
        if (
            not stat.S_ISREG(opened_after.st_mode)
            or not stat.S_ISREG(path_after.st_mode)
            or _snapshot_input_file_identity(opened_before)
            != _snapshot_input_file_identity(opened_after)
            or _snapshot_input_file_identity(opened_after)
            != _snapshot_input_file_identity(path_after)
        ):
            raise SnapshotError("current-context.md changed or was replaced during read")
    finally:
        os.close(descriptor)
    _revalidate_storage(handle)
    envelope = parse_markdown(
        content,
        expected_project_slug=handle["project_slug"],
        expected_task_id=task_id,
        expected_implementation_root=handle["root"],
        expected_implementation_root_identity=handle["root_identity"],
    )
    if validate_references:
        workflow_state = _validate_snapshot_references(
            envelope["snapshot"], handle["root_fd"]
        )
        if reference_evidence is not None:
            reference_evidence["workflow_state"] = workflow_state
    _revalidate_storage(handle)
    return content, envelope


def _create_temp_fd(task_fd: Any) -> tuple[int, str]:
    for _ in range(32):
        name = f"{TEMP_PREFIX}{secrets.token_hex(16)}{TEMP_SUFFIX}"
        try:
            if _using_windows_storage():
                return windows_storage.create_regular_temp(task_fd, name), name
            flags = os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
            if hasattr(os, "O_CLOEXEC"):
                flags |= os.O_CLOEXEC
            return os.open(name, flags, 0o600, dir_fd=task_fd), name
        except FileExistsError:
            continue
        except OSError as exc:
            raise SnapshotError("cannot create an anchored snapshot temporary file") from exc
    raise SnapshotError("cannot allocate a unique anchored snapshot temporary file")


def _write_all(descriptor: int, content: bytes) -> None:
    offset = 0
    while offset < len(content):
        try:
            written = os.write(descriptor, content[offset:])
        except OSError as exc:
            raise SnapshotError("cannot write the snapshot temporary file") from exc
        if written <= 0:
            raise SnapshotError("snapshot temporary file write made no progress")
        offset += written


def _validate_save_cas(
    *,
    create: bool,
    expected_revision: int | None,
    expected_digest: str | None,
) -> None:
    if not isinstance(create, bool):
        raise SnapshotError("create must be a boolean")
    if create:
        if expected_revision is not None or expected_digest is not None:
            raise SnapshotError("exclusive create cannot be combined with update CAS arguments")
        return
    if expected_revision is None or expected_digest is None:
        raise SnapshotError(
            "update requires both expected_revision and expected_digest; "
            "use create=True only for an exclusive first save"
        )
    if (
        isinstance(expected_revision, bool)
        or not isinstance(expected_revision, int)
        or expected_revision < 1
    ):
        raise SnapshotError("expected_revision must be a positive integer for update")
    if not isinstance(expected_digest, str) or not DIGEST_PATTERN.fullmatch(expected_digest):
        raise SnapshotError("expected_digest must be a lowercase SHA-256 digest")


def save_snapshot(
    implementation_root: str | os.PathLike[str],
    project_slug: str,
    task_id: str,
    snapshot: dict[str, Any],
    *,
    authorization: TrustedPersistenceBinding | None = None,
    create: bool = False,
    expected_revision: int | None = None,
    expected_digest: str | None = None,
) -> dict[str, Any]:
    persistence_binding = _require_valid_trusted_persistence_binding(authorization)
    _validate_save_cas(
        create=create,
        expected_revision=expected_revision,
        expected_digest=expected_digest,
    )
    safe_project_slug = validate_project_slug(project_slug)
    safe_task_id = validate_task_id(task_id)
    if (
        safe_project_slug != persistence_binding._project_slug
        or safe_task_id != persistence_binding._task_id
    ):
        raise SnapshotError(
            "trusted persistence binding project or task conflicts with snapshot"
        )
    # Fully validate and deep-normalize before creating any project-context path.
    validated_snapshot = validate_snapshot_payload(snapshot, safe_task_id)
    managed_workflow = validated_snapshot.get("managed_workflow")
    if not isinstance(managed_workflow, dict):
        raise SnapshotError("trusted persistence binding requires snapshot managed_workflow")
    if managed_workflow.get("workflow_control_status") != persistence_binding.workflow_control_status:
        raise SnapshotError(
            "trusted persistence binding workflow status conflicts with snapshot"
        )
    root = resolve_implementation_root(implementation_root)
    root_checkpoint_sha256 = implementation_root_checkpoint_sha256(root)
    persistence_bindings = {
        "binding_schema_version": WORKFLOW_CHECKPOINT_BINDING_SCHEMA_VERSION,
        "checkpoint_admission_sha256": persistence_binding._checkpoint_admission_sha256,
        "route_id": persistence_binding._route_id,
        "route_sha256": persistence_binding._route_sha256,
        "implementation_root_sha256": persistence_binding._implementation_root_sha256,
        "workflow_id": persistence_binding._workflow_id,
        "run_id": persistence_binding._run_id,
        "slice_id": persistence_binding._slice_id,
        "workflow_control_status": persistence_binding._workflow_control_status,
        "state_sha256": persistence_binding._state_sha256,
    }
    for field, expected in persistence_bindings.items():
        if managed_workflow.get(field) != expected:
            raise SnapshotError(
                f"trusted persistence binding {field} conflicts with snapshot"
            )
    if (
        root_checkpoint_sha256 != persistence_binding._implementation_root_sha256
        or managed_workflow["implementation_root_sha256"] != root_checkpoint_sha256
    ):
        raise SnapshotError(
            "trusted persistence binding implementation root digest conflicts with snapshot"
        )
    preflight_root_fd, _ = _open_root_fd(root)
    try:
        _validate_snapshot_references(validated_snapshot, preflight_root_fd)
        _revalidate_root(root, preflight_root_fd)
    finally:
        _close_directory_descriptor(preflight_root_fd)
    committed = False
    temporary_name: str | None = None

    with _secure_task_storage(
        root,
        safe_project_slug,
        safe_task_id,
        create=create,
        write=True,
    ) as handle:
        _validate_snapshot_references(validated_snapshot, handle["root_fd"])
        retained_before = _inspect_task_entries(handle, clean_orphans=True)
        replaced_previous = retained_before == 1
        previous_content: str | None = None
        previous_envelope: dict[str, Any] | None = None

        if create:
            if retained_before:
                raise SnapshotError("exclusive create failed: a current snapshot already exists")
            revision = 1
        else:
            if retained_before != 1:
                raise SnapshotError("update CAS failed: no current snapshot exists")
            # The CAS base is historical: a canonical workflow state may have
            # advanced before its replacement checkpoint is persisted.  Keep
            # full envelope/digest validation, but bind live references only
            # for the new candidate and the committed current snapshot.
            previous_content, previous_envelope = _read_valid_snapshot(
                handle,
                safe_task_id,
                validate_references=False,
            )
            current_digest = sha256_text(previous_content)
            if (
                previous_envelope["revision"] != expected_revision
                or current_digest != expected_digest
            ):
                raise SnapshotError(
                    "snapshot CAS conflict: current revision or digest changed; "
                    "resume the latest snapshot and retry"
                )
            revision = previous_envelope["revision"] + 1

        envelope = build_envelope(
            safe_project_slug,
            safe_task_id,
            validated_snapshot,
            revision=revision,
            implementation_root=handle["root"],
            implementation_root_identity=handle["root_identity"],
        )
        content = render_markdown(envelope)
        encoded = content.encode("utf-8")
        if len(encoded) > MAX_SNAPSHOT_BYTES:
            raise SnapshotError(
                f"rendered current-context.md exceeds the {MAX_SNAPSHOT_BYTES}-byte limit"
            )

        descriptor: int | None = None
        try:
            descriptor, temporary_name = _create_temp_fd(handle["snapshot_fd"])
            _write_all(descriptor, encoded)
            try:
                os.fsync(descriptor)
            except OSError as exc:
                raise SnapshotError("snapshot data fsync failed; previous snapshot was retained") from exc
            os.lseek(descriptor, 0, os.SEEK_SET)
            reread = _read_fd_bounded(descriptor, "temporary snapshot")
            if reread != content:
                raise SnapshotError("temporary snapshot readback differs from the bytes written")
            parse_markdown(
                reread,
                expected_project_slug=safe_project_slug,
                expected_task_id=safe_task_id,
                expected_implementation_root=handle["root"],
                expected_implementation_root_identity=handle["root_identity"],
            )
            os.close(descriptor)
            descriptor = None

            _revalidate_storage(handle)
            retained_now = _inspect_task_entries(
                handle,
                clean_orphans=False,
                allowed_temp=temporary_name,
            )
            if create:
                if retained_now:
                    raise SnapshotError("exclusive create CAS conflict: a current snapshot appeared")
            else:
                assert previous_content is not None
                # Re-read the same historical CAS base without requiring its
                # superseded workflow-state digest to remain live.
                current_content, current_envelope = _read_valid_snapshot(
                    handle,
                    safe_task_id,
                    clean_orphans=False,
                    allowed_temp=temporary_name,
                    validate_references=False,
                )
                if (
                    current_envelope["revision"] != expected_revision
                    or sha256_text(current_content) != expected_digest
                ):
                    raise SnapshotError(
                        "snapshot CAS conflict: current revision or digest changed during save"
                    )

            try:
                _replace_child(
                    handle["snapshot_fd"], temporary_name, SNAPSHOT_FILENAME
                )
            except OSError as exc:
                raise SnapshotError(
                    "atomic project-context replacement failed; previous snapshot was retained"
                ) from exc
            committed = True
            temporary_name = None
            _revalidate_storage(handle)
            _fsync_directory_fd(handle["snapshot_fd"], "task snapshot commit")
            current_content, current_envelope = _read_valid_snapshot(handle, safe_task_id)
            if current_content != content or current_envelope != envelope:
                raise SnapshotError(
                    "committed snapshot verification failed; durability/state is indeterminate"
                )
            retained_after = _inspect_task_entries(handle, clean_orphans=False)
            if retained_after != 1:
                raise SnapshotError(
                    "committed snapshot retention invariant failed; state is indeterminate"
                )
        except SnapshotError:
            raise
        except OSError as exc:
            if committed:
                raise SnapshotError(
                    "snapshot commit may have occurred but final durability is indeterminate"
                ) from exc
            raise SnapshotError(
                "atomic project-context replacement failed; previous snapshot was retained"
            ) from exc
        finally:
            if descriptor is not None:
                try:
                    os.close(descriptor)
                except OSError:
                    pass
            if temporary_name is not None:
                try:
                    _unlink_child(handle["snapshot_fd"], temporary_name)
                    _fsync_directory_fd(handle["snapshot_fd"], "snapshot temporary cleanup")
                except FileNotFoundError:
                    pass
                except OSError as exc:
                    if not committed:
                        raise SnapshotError(
                            "failed to clean snapshot temporary file; save did not complete"
                        ) from exc

        return {
            "status": "saved",
            "project_slug": envelope["project_slug"],
            "task_id": envelope["task_id"],
            "revision": envelope["revision"],
            "saved_at": envelope["saved_at"],
            "path": str(handle["snapshot_path"] / SNAPSHOT_FILENAME),
            "digest": sha256_text(content),
            "snapshot_sha256": envelope["snapshot_sha256"],
            "implementation_root": envelope["implementation_root"],
            "implementation_root_identity": envelope["implementation_root_identity"],
            "replaced_previous": replaced_previous,
            "retained_snapshot_count": retained_after,
        }


def _task_has_snapshot_directory(tasks_handle: dict[str, Any], task_id: str) -> bool:
    try:
        item_stat = _stat_child(tasks_handle["tasks_fd"], task_id)
    except FileNotFoundError:
        return False
    except OSError as exc:
        raise SnapshotError(f"cannot safely inspect task entry {task_id}") from exc
    if not stat.S_ISDIR(item_stat.st_mode):
        return False

    task_fd: int | None = None
    snapshot_fd: int | None = None
    try:
        task_fd, _ = _open_child_directory(
            tasks_handle["tasks_fd"],
            task_id,
            create=False,
            label=f"task directory {task_id}",
        )
        if task_fd is None:
            return False
        _revalidate_tasks_storage(tasks_handle)
        _revalidate_open_directory(
            tasks_handle["tasks_fd"],
            task_id,
            task_fd,
            f"task directory {task_id}",
        )
        snapshot_fd, _ = _open_child_directory(
            task_fd,
            SNAPSHOT_DIRNAME,
            create=False,
            label=f"snapshot directory for task {task_id}",
        )
        if snapshot_fd is None:
            return False
        _revalidate_open_directory(
            task_fd,
            SNAPSHOT_DIRNAME,
            snapshot_fd,
            f"snapshot directory for task {task_id}",
        )
        return True
    except SnapshotError:
        raise
    except OSError as exc:
        raise SnapshotError(f"cannot securely inspect task snapshot directory {task_id}") from exc
    finally:
        if snapshot_fd is not None:
            _close_directory_descriptor(snapshot_fd)
        if task_fd is not None:
            _close_directory_descriptor(task_fd)


def _parse_lease_time(value: Any, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise SnapshotError(f"managed workflow lease {field} must be a date-time string")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise SnapshotError(f"managed workflow lease {field} is not a valid date-time") from exc
    if parsed.tzinfo is None:
        raise SnapshotError(f"managed workflow lease {field} must include a timezone")
    return parsed.astimezone(timezone.utc)


def _validate_managed_workflow_state_identity(
    workflow_state: dict[str, Any],
    managed_workflow: dict[str, Any],
) -> None:
    """Bind Task Context to either canonical runtime state or legacy state.

    Canonical ``gpt56-runtime-v1`` state deliberately has no top-level
    ``slice_id``.  Its checkpoint slice is the admission identity and optional
    ``snapshot_binding`` work-unit projection.  Legacy state remains readable
    only through its historical top-level ``slice_id`` binding.
    """

    for identity_field in ("workflow_id", "run_id"):
        if workflow_state.get(identity_field) != managed_workflow[identity_field]:
            raise SnapshotError(
                "managed workflow state top-level identity does not match "
                f"managed_workflow.{identity_field}"
            )

    if workflow_state.get("schema_version") != "gpt56-runtime-v1":
        if workflow_state.get("slice_id") != managed_workflow["slice_id"]:
            raise SnapshotError(
                "legacy managed workflow state top-level identity does not match "
                "managed_workflow.slice_id"
            )
        return

    admission_id = workflow_state.get("admission_id")
    if admission_id != managed_workflow["slice_id"]:
        raise SnapshotError(
            "canonical managed workflow state admission_id does not match "
            "managed_workflow.slice_id"
        )
    snapshot_binding = workflow_state.get("snapshot_binding")
    if not isinstance(snapshot_binding, dict):
        raise SnapshotError("canonical managed workflow snapshot_binding must be an object")
    if (
        "slice_id" in snapshot_binding
        and snapshot_binding.get("slice_id") != managed_workflow["slice_id"]
    ):
        raise SnapshotError(
            "canonical managed workflow snapshot_binding.slice_id does not match "
            "managed_workflow.slice_id"
        )

    units = workflow_state.get("work_units")
    if not isinstance(units, list) or not units:
        raise SnapshotError("canonical managed workflow work_units must be non-empty")
    work_unit_ids = {
        str(unit.get("work_unit_id"))
        for unit in units
        if isinstance(unit, dict) and isinstance(unit.get("work_unit_id"), str)
    }
    if len(work_unit_ids) != len(units) or any(
        _MANAGED_IDENTIFIER_PATTERN.fullmatch(identifier) is None
        for identifier in work_unit_ids
    ):
        raise SnapshotError("canonical managed workflow work-unit identities are invalid")
    for field in ("work_unit_id", "active_work_unit_id"):
        if field in snapshot_binding and snapshot_binding.get(field) not in work_unit_ids:
            raise SnapshotError(
                f"canonical managed workflow snapshot_binding.{field} is not a bound work unit"
            )
    if "work_unit_ids" in snapshot_binding:
        bound_units = snapshot_binding.get("work_unit_ids")
        if (
            not isinstance(bound_units, list)
            or not bound_units
            or any(not isinstance(item, str) or item not in work_unit_ids for item in bound_units)
        ):
            raise SnapshotError(
                "canonical managed workflow snapshot_binding.work_unit_ids are not bound work units"
            )


def _managed_lease_projection(
    workflow_state: dict[str, Any],
    managed_workflow: dict[str, Any],
    implementation_root: Path,
) -> dict[str, Any]:
    lease = workflow_state.get("lease")
    if lease is None:
        if workflow_state.get("schema_version") == "gpt56-runtime-v1":
            raise SnapshotError("canonical managed workflow lease is required")
        return {"present": False, "active": False, "status": "absent"}
    if not isinstance(lease, dict):
        raise SnapshotError("managed workflow lease must be an object")
    required = {
        "lease_id", "holder_identity", "workflow_id", "run_id",
        "implementation_root", "status", "acquired_at", "updated_at", "expires_at",
    }
    missing = sorted(required - set(lease))
    if missing:
        raise SnapshotError("managed workflow lease is incomplete: " + ", ".join(missing))
    unknown = sorted(set(lease) - required)
    if unknown:
        raise SnapshotError("managed workflow lease contains unknown fields: " + ", ".join(unknown))
    lease_id = str(lease.get("lease_id") or "")
    holder_identity = str(lease.get("holder_identity") or "")
    if re.fullmatch(r"[0-9a-f]{64}", lease_id) is None:
        raise SnapshotError("managed workflow lease_id must be a lowercase SHA-256 digest")
    if not holder_identity or len(holder_identity) > 128:
        raise SnapshotError("managed workflow lease holder_identity is invalid")
    if (
        lease.get("workflow_id") != managed_workflow.get("workflow_id")
        or lease.get("run_id") != managed_workflow.get("run_id")
        or holder_identity != managed_workflow.get("run_id")
    ):
        raise SnapshotError("managed workflow lease identity does not match snapshot binding")
    try:
        lease_root = Path(str(lease.get("implementation_root") or "")).resolve(strict=True)
    except (FileNotFoundError, OSError) as exc:
        raise SnapshotError("managed workflow lease implementation_root is unavailable") from exc
    if lease_root != implementation_root.resolve(strict=True):
        raise SnapshotError("managed workflow lease implementation_root does not match current project")
    acquired = _parse_lease_time(lease.get("acquired_at"), "acquired_at")
    updated = _parse_lease_time(lease.get("updated_at"), "updated_at")
    expires = _parse_lease_time(lease.get("expires_at"), "expires_at")
    if not (acquired <= updated <= expires):
        raise SnapshotError("managed workflow lease timestamps are not monotonic")
    if workflow_state.get("schema_version") == "gpt56-runtime-v1":
        expected_lease_id = hashlib.sha256(
            json.dumps(
                [
                    managed_workflow["workflow_id"],
                    managed_workflow["run_id"],
                    str(implementation_root.resolve(strict=True)),
                    lease["acquired_at"],
                ],
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
        if lease_id != expected_lease_id:
            raise SnapshotError("canonical managed workflow lease_id is not identity-bound")
    status = str(lease.get("status") or "").casefold()
    if status not in {"active", "released"}:
        raise SnapshotError("managed workflow lease status must be active or released")
    current = datetime.now(timezone.utc)
    active = status == "active" and expires > current
    return {
        "present": True,
        "active": active,
        "status": "active" if active else ("expired" if status == "active" else "released"),
        "lease_id": lease_id,
        "holder_identity": holder_identity,
        "implementation_root": str(lease_root),
        "expires_at": lease["expires_at"],
    }


def _list_snapshots_locked(
    tasks_handle: dict[str, Any],
    *,
    shortlist_workflow_leases: bool = False,
) -> dict[str, Any]:
    try:
        entries = _list_directory(tasks_handle["tasks_fd"])
    except OSError as exc:
        raise SnapshotError("cannot list project task snapshots") from exc
    _revalidate_tasks_storage(tasks_handle)

    valid: list[dict[str, Any]] = []
    invalid: list[dict[str, str]] = []
    for task_id in entries:
        try:
            if not _task_has_snapshot_directory(tasks_handle, task_id):
                continue
            validate_task_id(task_id)
            with _secure_task_from_tasks_storage(
                tasks_handle,
                task_id,
                create=False,
                write=False,
            ) as handle:
                # Resume discovery validates the secure envelope/digest first
                # and defers workflow references to its shortlist. The public
                # inventory path keeps full reference validation here.
                reference_evidence: dict[str, Any] = {}
                content, envelope = _read_valid_snapshot(
                    handle,
                    task_id,
                    validate_references=not shortlist_workflow_leases,
                    reference_evidence=reference_evidence,
                )
                snapshot = envelope["snapshot"]
                managed = snapshot.get("managed_workflow") if isinstance(snapshot.get("managed_workflow"), dict) else {}
                workspace = snapshot.get("workspace_state") if isinstance(snapshot.get("workspace_state"), dict) else {}
                workflow_state = reference_evidence.get("workflow_state")
                if not isinstance(workflow_state, dict):
                    workflow_state = {}
                lease = _managed_lease_projection(workflow_state, managed, handle["root"])
                valid.append(
                    {
                        "task_id": task_id,
                        "saved_at": envelope["saved_at"],
                        "revision": envelope["revision"],
                        "path": str(handle["snapshot_path"] / SNAPSHOT_FILENAME),
                        "digest": sha256_text(content),
                        "snapshot_sha256": envelope["snapshot_sha256"],
                        "implementation_root_identity": envelope["implementation_root_identity"],
                        "unfinished": snapshot_is_unfinished(snapshot),
                        "workflow_id": managed.get("workflow_id"),
                        "run_id": managed.get("run_id"),
                        "workspace_branch": workspace.get("branch"),
                        "workspace_worktree": workspace.get("worktree") or workspace.get("repo_root"),
                        "active_lease": lease["active"],
                        "lease_status": lease["status"],
                        "lease_id": lease.get("lease_id"),
                        "lease_workspace": lease.get("implementation_root"),
                        "lease_expires_at": lease.get("expires_at"),
                        "goal": snapshot.get("goal", snapshot.get("objective", "")),
                    }
                )
        except SnapshotError as exc:
            invalid.append({"entry": task_id, "error": str(exc)})
        except OSError:
            invalid.append({"entry": task_id, "error": "cannot safely inspect task entry"})

    lease_candidates: list[dict[str, Any]] = []
    if shortlist_workflow_leases:
        unfinished = [item for item in valid if item["unfinished"]]
        lease_candidates = unfinished or valid
    for item in list(lease_candidates):
        try:
            with _secure_task_from_tasks_storage(
                tasks_handle,
                item["task_id"],
                create=False,
                write=False,
            ) as handle:
                reference_evidence: dict[str, Any] = {}
                _, envelope = _read_valid_snapshot(
                    handle,
                    item["task_id"],
                    reference_evidence=reference_evidence,
                )
                snapshot = envelope["snapshot"]
                managed = snapshot.get("managed_workflow") if isinstance(snapshot.get("managed_workflow"), dict) else {}
                workflow_state = reference_evidence.get("workflow_state")
                if not isinstance(workflow_state, dict):
                    workflow_state = {}
                lease = _managed_lease_projection(workflow_state, managed, handle["root"])
                item.update(
                    {
                        "active_lease": lease["active"],
                        "lease_status": lease["status"],
                        "lease_id": lease.get("lease_id"),
                        "lease_workspace": lease.get("implementation_root"),
                        "lease_expires_at": lease.get("expires_at"),
                    }
                )
        except SnapshotError as exc:
            valid.remove(item)
            invalid.append({"entry": item["task_id"], "error": str(exc)})
        except OSError:
            valid.remove(item)
            invalid.append({"entry": item["task_id"], "error": "cannot safely inspect task entry"})

    _revalidate_tasks_storage(tasks_handle)
    valid.sort(key=lambda item: (item["saved_at"], item["task_id"]), reverse=True)
    return {
        "status": "ready" if not invalid else "partial",
        "project_slug": tasks_handle["project_slug"],
        "storage_root": str(tasks_handle["tasks_path"]),
        "task_count": len(valid),
        "latest_task_id": valid[0]["task_id"] if valid else None,
        "tasks": valid,
        "invalid_entries": invalid,
    }


def snapshot_is_unfinished(snapshot: dict[str, Any]) -> bool:
    status = re.sub(r"[^a-z0-9]+", "_", str(snapshot.get("status", "")).casefold()).strip("_")
    return status not in COMPLETED_STATUS_VALUES


def list_snapshots(
    implementation_root: str | os.PathLike[str],
    project_slug: str,
) -> dict[str, Any]:
    safe_project_slug = validate_project_slug(project_slug)
    root = resolve_implementation_root(implementation_root)
    tasks_path = root / CONTEXT_DIRNAME / safe_project_slug / TASKS_DIRNAME
    with _secure_tasks_storage(
        root,
        safe_project_slug,
        create=False,
        exclusive=False,
    ) as tasks_handle:
        if tasks_handle is None:
            return {
                "status": "ready",
                "project_slug": safe_project_slug,
                "storage_root": str(tasks_path),
                "task_count": 0,
                "latest_task_id": None,
                "tasks": [],
                "invalid_entries": [],
            }
        return _list_snapshots_locked(tasks_handle)


def _current_git_workspace(root: Path) -> dict[str, Any]:
    def git(*args: str) -> tuple[bool, str]:
        try:
            result = subprocess.run(
                ["git", *args],
                cwd=str(root),
                text=True,
                encoding="utf-8",
                errors="replace",
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=10,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return False, ""
        return result.returncode == 0, result.stdout.strip()

    ok_root, repo_root = git("rev-parse", "--show-toplevel")
    ok_head, head = git("rev-parse", "HEAD")
    ok_branch, branch = git("branch", "--show-current")
    ok_status, status_summary = git("status", "--short")
    if not (ok_root and ok_head and ok_branch and ok_status):
        return {
            "available": False,
            "repo_root": str(root),
            "worktree": str(root),
        }
    canonical_repo = str(Path(repo_root).resolve())
    return {
        "available": True,
        "repo_root": canonical_repo,
        "worktree": canonical_repo,
        "head": head,
        "branch": branch,
        "status_summary": status_summary,
        "dirty": bool(status_summary),
    }


def _workspace_changed_paths(status_summary: str) -> list[str]:
    changed: list[str] = []
    for raw_line in status_summary.splitlines():
        item = raw_line[3:].strip() if len(raw_line) >= 4 else raw_line.strip()
        if " -> " in item:
            item = item.split(" -> ", 1)[1]
        item = item.strip('"')
        if item and item not in changed:
            changed.append(item)
    return changed


def _snapshot_verification_commands(snapshot: dict[str, Any]) -> list[str]:
    validation = snapshot.get("validation") if isinstance(snapshot.get("validation"), dict) else {}
    commands: list[str] = []
    for command in validation.get("commands") or []:
        if isinstance(command, str) and command.strip() and command not in commands:
            commands.append(command)
    for result in validation.get("results") or []:
        if isinstance(result, dict):
            command = result.get("command")
            if isinstance(command, str) and command.strip() and command not in commands:
                commands.append(command)
    return commands


def reconcile_workspace(
    root: Path,
    snapshot: dict[str, Any],
    *,
    current_workspace: dict[str, Any] | None = None,
) -> dict[str, Any]:
    recorded = snapshot.get("workspace_state") if isinstance(snapshot.get("workspace_state"), dict) else {}
    current = (
        dict(current_workspace)
        if current_workspace is not None
        else _current_git_workspace(root)
    )
    if not current.get("available"):
        return {
            "status": "not_applicable",
            "automatic": True,
            "requires_user_decision": False,
            "reason": "current implementation root is not a readable Git worktree",
            "refreshed_workspace_baseline": current,
            "verification_plan": {
                "status": "pending_discovery",
                "commands": _snapshot_verification_commands(snapshot),
                "execution_status": "not_run",
                "must_complete_before_completion": True,
            },
        }
    differences = [
        field
        for field in ("repo_root", "worktree", "branch", "head", "dirty", "status_summary")
        if recorded.get(field) not in (None, "") and recorded.get(field) != current.get(field)
    ]
    if not differences:
        return {
            "status": "aligned",
            "automatic": True,
            "requires_user_decision": False,
            "differences": [],
            "current": current,
            "refreshed_workspace_baseline": current,
            "verification_plan": {
                "status": "not_required_for_workspace_drift",
                "commands": [],
                "execution_status": "not_run",
                "must_complete_before_completion": False,
            },
        }
    commands = _snapshot_verification_commands(snapshot)
    classifications: list[str] = []
    if "head" in differences:
        classifications.append("commit_changed")
    if "branch" in differences:
        classifications.append("branch_changed")
    if any(item in differences for item in ("dirty", "status_summary")):
        classifications.append("working_tree_changed")
    if any(item in differences for item in ("repo_root", "worktree")):
        classifications.append("workspace_identity_changed")
    return {
        "status": "reconciled",
        "automatic": True,
        "requires_user_decision": False,
        "differences": differences,
        "current": current,
        "classifications": classifications,
        "changed_paths": _workspace_changed_paths(str(current.get("status_summary") or "")),
        "refreshed_workspace_baseline": current,
        "requires_revalidation": True,
        "verification_plan": {
            "status": "pending",
            "commands": commands,
            "execution_status": "not_run",
            "must_complete_before_completion": True,
            "discovery_required": not commands,
            "reason": "workspace drift invalidates historical completion evidence",
        },
        "next_action": "run the pending verification plan against the refreshed workspace baseline",
    }


def _wizard_resume_preflight(
    snapshot: dict[str, Any],
    reconciliation: dict[str, Any],
) -> dict[str, Any]:
    plan = reconciliation["verification_plan"]
    return {
        "status": "ready_for_execution" if plan["status"] != "pending_discovery" else "verification_discovery_required",
        "workspace_baseline": reconciliation["refreshed_workspace_baseline"],
        "workspace_baseline_status": "refreshed_in_memory",
        "historical_validation_status": (
            "requires_revalidation" if reconciliation.get("requires_revalidation") else "workspace_aligned"
        ),
        "affected_verification_plan": plan,
        "verification_execution_status": "not_run",
        "snapshot_update_required_after_verification": bool(reconciliation.get("requires_revalidation")),
        "task_goal": snapshot.get("goal", snapshot.get("objective", "")),
    }


def _resume_locked(
    handle: dict[str, Any],
    selected: str,
    *,
    selection_reason: str = "explicit_task_id",
    inventory_diagnostics: list[dict[str, str]] | None = None,
    identity_diagnostic: str = "",
    current_workspace: dict[str, Any] | None = None,
) -> dict[str, Any]:
    # One canonical read performs both envelope/reference validation and the
    # final workflow-state binding. Candidate discovery never substitutes for
    # this selected-candidate validation.
    reference_evidence: dict[str, Any] = {}
    content, envelope = _read_valid_snapshot(
        handle, selected, reference_evidence=reference_evidence
    )
    managed = envelope["snapshot"].get("managed_workflow")
    lease_projection = {"present": False, "active": False, "status": "absent"}
    if isinstance(managed, dict) and managed.get("state_relative_path"):
        workflow_state = reference_evidence.get("workflow_state")
        if not isinstance(workflow_state, dict):
            raise SnapshotError("selected managed workflow state evidence is unavailable")
        lease_projection = _managed_lease_projection(workflow_state, managed, handle["root"])
    reconciliation = reconcile_workspace(
        handle["root"],
        envelope["snapshot"],
        current_workspace=current_workspace,
    )
    return {
        "status": "ready",
        "project_slug": envelope["project_slug"],
        "task_id": selected,
        "revision": envelope["revision"],
        "saved_at": envelope["saved_at"],
        "path": str(handle["snapshot_path"] / SNAPSHOT_FILENAME),
        "digest": sha256_text(content),
        "snapshot_sha256": envelope["snapshot_sha256"],
        "implementation_root": envelope["implementation_root"],
        "implementation_root_identity": envelope["implementation_root_identity"],
        "snapshot": envelope["snapshot"],
        "resume_source": "implementation_root/codex_context/project_slug/tasks",
        "selection_reason": selection_reason,
        "inventory_diagnostics": {
            "ignored_invalid_count": len(inventory_diagnostics or []),
            "invalid_entries": list(inventory_diagnostics or []),
        },
        "identity_diagnostic": identity_diagnostic,
        "lease": lease_projection,
        "workspace_reconciliation": reconciliation,
        "wizard_preflight": _wizard_resume_preflight(envelope["snapshot"], reconciliation),
    }


def _select_resume_candidate(
    candidates: list[dict[str, Any]],
    current_workspace: dict[str, Any],
    *,
    current_workflow_id: str | None = None,
    current_run_id: str | None = None,
) -> dict[str, Any]:
    """Select from already-validated lightweight snapshot metadata without I/O."""

    unfinished = [item for item in candidates if item["unfinished"]]
    pool = unfinished or candidates

    def evidence_rank(item: dict[str, Any]) -> tuple[int, int, int, int]:
        lease_match = bool(
            item.get("active_lease")
            and item.get("lease_workspace")
            in {current_workspace.get("worktree"), current_workspace.get("repo_root")}
        )
        identity_match = bool(
            current_workflow_id
            and current_run_id
            and item.get("workflow_id") == current_workflow_id
            and item.get("run_id") == current_run_id
        )
        worktree_match = bool(
            current_workspace.get("available")
            and item.get("workspace_worktree")
            in {current_workspace.get("worktree"), current_workspace.get("repo_root")}
        )
        branch_match = bool(
            current_workspace.get("available")
            and item.get("workspace_branch") == current_workspace.get("branch")
        )
        return (
            int(lease_match),
            int(identity_match),
            int(worktree_match),
            int(branch_match),
        )

    selected_rank = max(evidence_rank(item) for item in pool)
    dominant = [item for item in pool if evidence_rank(item) == selected_rank]
    distinct_goals = {
        re.sub(r"\s+", " ", str(item.get("goal") or "")).strip().casefold()
        for item in dominant
    }
    if len(dominant) > 1 and len(distinct_goals) > 1:
        return {"status": "ambiguous", "dominant": dominant, "rank": selected_rank}

    selected = max(
        dominant,
        key=lambda item: (
            str(item.get("saved_at") or ""),
            str(item.get("task_id") or ""),
        ),
    )
    if selected_rank[0]:
        reason = "active_valid_lease_matching_workspace"
    elif selected_rank[1]:
        reason = "current_workflow_run_identity"
    elif selected_rank[2] or selected_rank[3]:
        reason = "current_branch_or_worktree_match"
    elif unfinished:
        reason = "latest_valid_incomplete_snapshot"
    else:
        reason = "latest_valid_snapshot"
    return {
        "status": "selected",
        "selected": selected,
        "selection_reason": reason,
        "rank": selected_rank,
    }


def resume_snapshot(
    implementation_root: str | os.PathLike[str],
    project_slug: str,
    task_id: str | None = None,
    *,
    current_workflow_id: str | None = None,
    current_run_id: str | None = None,
) -> dict[str, Any]:
    safe_project_slug = validate_project_slug(project_slug)
    if task_id is not None:
        selected = validate_task_id(task_id)
        with _secure_task_storage(
            implementation_root,
            safe_project_slug,
            selected,
            create=False,
        ) as handle:
            return _resume_locked(handle, selected, selection_reason="explicit_task_id")

    root = resolve_implementation_root(implementation_root)
    with _secure_tasks_storage(
        root,
        safe_project_slug,
        create=False,
        exclusive=False,
    ) as tasks_handle:
        if tasks_handle is None:
            raise SnapshotError("no project-local task snapshot is available to resume")
        listing = _list_snapshots_locked(tasks_handle, shortlist_workflow_leases=True)
        candidates = listing["tasks"]
        if not candidates:
            if listing["invalid_entries"]:
                raise SnapshotError(
                    "no valid project-local task snapshot is available; invalid inventory entries "
                    "were isolated"
                )
            raise SnapshotError("no project-local task snapshot is available to resume")
        current = _current_git_workspace(root)
        current_workflow_id = current_workflow_id or os.environ.get("WUYONG_CURRENT_WORKFLOW_ID")
        current_run_id = current_run_id or os.environ.get("WUYONG_CURRENT_RUN_ID")
        identity_diagnostic = ""
        if bool(current_workflow_id) != bool(current_run_id):
            current_workflow_id = None
            current_run_id = None
            identity_diagnostic = "partial_workflow_run_identity_ignored"

        selection = _select_resume_candidate(
            candidates,
            current,
            current_workflow_id=current_workflow_id,
            current_run_id=current_run_id,
        )
        if selection["status"] == "ambiguous":
            dominant = selection["dominant"]
            return {
                "status": "needs_user_decision",
                "reason": "equally_trusted_resume_candidates_have_distinct_business_outcomes",
                "project_slug": safe_project_slug,
                "requires_user_decision": True,
                "identity_diagnostic": identity_diagnostic,
                "inventory_diagnostics": {
                    "ignored_invalid_count": len(listing["invalid_entries"]),
                    "invalid_entries": listing["invalid_entries"],
                },
                "candidates": [
                    {
                        "task_id": item["task_id"],
                        "goal": item.get("goal", ""),
                        "saved_at": item.get("saved_at"),
                        "workflow_id": item.get("workflow_id"),
                        "run_id": item.get("run_id"),
                    }
                    for item in sorted(dominant, key=lambda candidate: candidate["task_id"])
                ],
            }
        selected_item = selection["selected"]
        selected = selected_item["task_id"]
        selection_reason = selection["selection_reason"]
        selected = validate_task_id(selected)
        with _secure_task_from_tasks_storage(
            tasks_handle,
            selected,
            create=False,
            write=False,
        ) as handle:
            return _resume_locked(
                handle,
                selected,
                selection_reason=selection_reason,
                inventory_diagnostics=listing["invalid_entries"],
                identity_diagnostic=identity_diagnostic,
                current_workspace=current,
            )


def validate_snapshots(
    implementation_root: str | os.PathLike[str],
    project_slug: str,
    task_id: str | None = None,
) -> dict[str, Any]:
    if task_id is not None:
        resumed = resume_snapshot(implementation_root, project_slug, task_id)
        return {
            "status": "valid",
            "valid": True,
            "task_count": 1,
            "task_id": resumed["task_id"],
            "path": resumed["path"],
            "digest": resumed["digest"],
        }

    listing = list_snapshots(implementation_root, project_slug)
    valid = not listing["invalid_entries"]
    return {
        "status": "valid" if valid else "invalid",
        "valid": valid,
        "task_count": listing["task_count"],
        "latest_task_id": listing["latest_task_id"],
        "tasks": listing["tasks"],
        "invalid_entries": listing["invalid_entries"],
    }


def _snapshot_input_file_identity(item: os.stat_result) -> tuple[int, int, int, int, int]:
    return (
        item.st_dev,
        item.st_ino,
        item.st_size,
        item.st_mtime_ns,
        item.st_ctime_ns,
    )


def _read_bounded_snapshot_file(path_value: str) -> str:
    _require_secure_storage_platform()
    if not isinstance(path_value, str) or not path_value or "\x00" in path_value:
        raise SnapshotError("snapshot input path must be non-empty")
    expanded = os.path.expanduser(path_value)
    absolute = expanded if os.path.isabs(expanded) else os.path.join(os.getcwd(), expanded)
    canonical = os.path.abspath(absolute)
    path = Path(canonical)
    if not path.is_absolute() or len(path.parts) < 2:
        raise SnapshotError("snapshot input path must name a file")
    anchor = Path(path.anchor)
    parts = path.parts[1:]
    directory_fds: list[Any] = []
    directory_links: list[tuple[Any, str, Any, tuple[int, int]]] = []
    file_fd: int | None = None
    try:
        root_fd, _ = _open_root_fd(anchor, traverse_only=True)
        directory_fds.append(root_fd)
        parent_fd = root_fd
        for index, part in enumerate(parts[:-1]):
            path_before = _stat_child(parent_fd, part)
            child_fd, _ = _open_child_directory(
                parent_fd,
                part,
                create=False,
                label=f"snapshot input parent {index}",
                traverse_only=True,
            )
            if child_fd is None:
                raise FileNotFoundError(part)
            directory_fds.append(child_fd)
            opened = _stat_open_descriptor(child_fd)
            if (
                not stat.S_ISDIR(path_before.st_mode)
                or not stat.S_ISDIR(opened.st_mode)
                or _identity(path_before) != _identity(opened)
            ):
                raise SnapshotError(
                    f"snapshot input parent {index} changed during secure open"
                )
            directory_links.append(
                (parent_fd, part, child_fd, _identity(opened))
            )
            parent_fd = child_fd

        file_fd = _open_regular_read(parent_fd, parts[-1])
        opened_before = _stat_open_descriptor(file_fd)
        path_before = _stat_child(parent_fd, parts[-1])
        if (
            not stat.S_ISREG(opened_before.st_mode)
            or not stat.S_ISREG(path_before.st_mode)
        ):
            raise SnapshotError("snapshot input must be a regular file")
        if _snapshot_input_file_identity(opened_before) != (
            _snapshot_input_file_identity(path_before)
        ):
            raise SnapshotError("snapshot input identity changed during secure open")
        if opened_before.st_size > MAX_SNAPSHOT_BYTES:
            raise SnapshotError(f"snapshot input exceeds {MAX_SNAPSHOT_BYTES} bytes")

        raw = _read_fd_bounded(file_fd, "snapshot input")
        opened_after = _stat_open_descriptor(file_fd)
        path_after = _stat_child(parent_fd, parts[-1])
        if (
            not stat.S_ISREG(path_after.st_mode)
            or _snapshot_input_file_identity(opened_before)
            != _snapshot_input_file_identity(opened_after)
            or _snapshot_input_file_identity(opened_after)
            != _snapshot_input_file_identity(path_after)
        ):
            raise SnapshotError("snapshot input changed or was replaced during read")
        for ancestor_fd, part, child_fd, identity_before in reversed(directory_links):
            child_after = _stat_open_descriptor(child_fd)
            path_after = _stat_child(ancestor_fd, part)
            if (
                not stat.S_ISDIR(child_after.st_mode)
                or not stat.S_ISDIR(path_after.st_mode)
                or identity_before != _identity(child_after)
                or identity_before != _identity(path_after)
            ):
                raise SnapshotError(
                    "snapshot input parent changed or was replaced during read"
                )
        return raw
    except SnapshotError:
        raise
    except OSError as exc:
        raise SnapshotError(
            "cannot securely open snapshot input without following symlinks/reparse points"
        ) from exc
    finally:
        if file_fd is not None:
            os.close(file_fd)
        for descriptor in reversed(directory_fds):
            _close_directory_descriptor(descriptor)


def read_snapshot_argument(snapshot_json: str | None, snapshot_file: str | None) -> dict[str, Any]:
    if (snapshot_json is None) == (snapshot_file is None):
        raise SnapshotError("provide exactly one of --snapshot-json or --snapshot-file")
    if snapshot_json is not None:
        raw = snapshot_json
    elif snapshot_file == "-":
        raw_bytes = sys.stdin.buffer.read(MAX_SNAPSHOT_BYTES + 1)
        if len(raw_bytes) > MAX_SNAPSHOT_BYTES:
            raise SnapshotError(f"snapshot input exceeds {MAX_SNAPSHOT_BYTES} bytes")
        try:
            raw = raw_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise SnapshotError("snapshot stdin is not valid UTF-8") from exc
    else:
        raw = _read_bounded_snapshot_file(str(snapshot_file))
    if len(raw.encode("utf-8")) > MAX_SNAPSHOT_BYTES:
        raise SnapshotError(f"snapshot input exceeds {MAX_SNAPSHOT_BYTES} bytes")
    parsed = strict_json_loads(raw)
    return _validate_snapshot_safety(parsed)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--implementation-root",
        required=True,
        help="Current project root; storage is always ROOT/codex_context and never a user profile.",
    )
    parser.add_argument(
        "--project-slug",
        required=True,
        help="Safe project namespace under ROOT/codex_context.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    save = subparsers.add_parser(
        "save",
        help="Disabled: checkpoint writes require the managed checkpoint driver.",
        description=(
            "CLI save is disabled. The managed checkpoint driver derives a trusted "
            "persistence binding from canonical workflow state and performs bound CAS."
        ),
    )
    save.add_argument("--task-id", required=True)
    save_mode = save.add_mutually_exclusive_group(required=True)
    save_mode.add_argument(
        "--create",
        action="store_true",
        help=(
            "Disabled CLI compatibility flag. The admitted managed checkpoint driver "
            "performs exclusive create through the Python API."
        ),
    )
    save_mode.add_argument(
        "--expected-revision",
        type=int,
        help=(
            "Disabled CLI compatibility value. The admitted driver supplies the latest "
            "revision to the Python API for bound CAS."
        ),
    )
    save.add_argument(
        "--expected-digest",
        help=(
            "Disabled CLI compatibility value. The admitted driver supplies the full "
            "Markdown SHA-256 digest to the Python API for bound CAS."
        ),
    )
    source = save.add_mutually_exclusive_group(required=True)
    source.add_argument("--snapshot-json", help="Snapshot JSON object.")
    source.add_argument("--snapshot-file", help="UTF-8 snapshot JSON file, or '-' for stdin.")

    resume = subparsers.add_parser(
        "resume",
        help="Load a task snapshot; omission uses canonical deterministic dominance selection.",
    )
    resume.add_argument("--task-id")
    resume.add_argument("--current-workflow-id")
    resume.add_argument("--current-run-id")

    subparsers.add_parser("list", help="List project-local current task snapshots.")

    validate = subparsers.add_parser("validate", help="Validate one or every current snapshot.")
    validate.add_argument("--task-id")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "save":
            raise SnapshotError(
                "CLI save is disabled; use the admitted managed checkpoint driver"
            )
        elif args.command == "resume":
            result = resume_snapshot(
                args.implementation_root,
                args.project_slug,
                args.task_id,
                current_workflow_id=args.current_workflow_id,
                current_run_id=args.current_run_id,
            )
        elif args.command == "list":
            result = list_snapshots(args.implementation_root, args.project_slug)
        elif args.command == "validate":
            result = validate_snapshots(
                args.implementation_root,
                args.project_slug,
                args.task_id,
            )
        else:  # pragma: no cover - argparse enforces the command set.
            raise SnapshotError("unsupported command")
    except SnapshotError as exc:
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
    return 0 if result.get("valid", True) else 2


if __name__ == "__main__":
    raise SystemExit(main())
