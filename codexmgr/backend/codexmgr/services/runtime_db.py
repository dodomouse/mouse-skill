"""Runtime database operations for local Codex Manager."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import platform
import posixpath
import shutil
import subprocess
import sys
import uuid
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[4]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from codexmgr.config import ManagerSettings, database_path_for_root, resolve_task_context_root
from codexmgr.db import connection, immediate_transaction, init_database_path
from codexmgr.services.host_delegation_capability import (
    consume_assignment_capability,
    consume_result_capability,
)
from codexmgr.services.safety import (
    bounded_progress,
    scan_metadata,
    validate_completion_decision,
    validate_control_command_type,
    validate_process_status,
    validate_result_outcome,
    validate_task_status,
    validate_verification_status,
)
from habit_agent_cleanup_gate import STATUS_VALUES as CLEANUP_STATUS_VALUES


CANONICAL_HABIT_SKILL = "wuyong-habit"
HABIT_PROFILES = ("lite", "full", "ultra")
HABIT_MODE_ALIASES = {
    "wuyong-habit-lite": "lite",
    "wuyong-habit-full": "full",
    "wuyong-habit-ultra": "ultra",
    "wuyong-habit": "lite",
    "$wuyong-habit-lite": "lite",
    "$wuyong-habit-full": "full",
    "$wuyong-habit-ultra": "ultra",
    "$wuyong-habit": "lite",
}
RESOURCE_CLASS_VALUES = {
    "readonly",
    "write_candidate",
    "verification",
    "review",
    "integration",
    "control",
    "handoff",
    "release",
}


SOURCE_RANKS = {
    "user_direct": 0,
    "cli": 5,
    "codexmgr": 10,
    "sqlite": 10,
    "wizard_json": 20,
    "html": 20,
    "unknown": 50,
}
QUEUE_GATE_REQUIRED_ACTIONS = [
    "Resume Execution Gate",
    "Task Context Status",
    "Context Budget Status",
    "Context Compression Status",
    "Habit Re-Entry Gate",
    "Active Route Skills",
    "Policy Decision",
    "Verification Gate",
]
NEXT_BLOCKED_ACTIONS = [
    "execute queued task directly",
    "shell",
    "git",
    "browser",
    "tmux",
    "write files",
    "test",
    "typecheck",
    "build",
    "commit",
    "push",
    "claim completed",
    "claim PASS",
]
JSON_FIELDS = {
    "capabilities_json",
    "runtime_json",
    "env_redacted_json",
    "root_sources_json",
    "root_scopes_json",
    "current_run_agent_ids_json",
    "stale_managed_agent_ids_json",
    "remaining_current_run_agent_ids_json",
    "cleanup_blockers_json",
    "concurrency_plan_json",
    "concurrency_state_json",
    "evidence_json",
    "allowed_paths_json",
    "no_touch_paths_json",
    "acceptance_json",
    "payload_json",
    "details_json",
    "context_links_json",
    "artifact_links_json",
    "metrics_json",
    "command_json",
    "result_json",
    "body_json",
    "value_json",
}

HABIT_RUN_ADAPTIVE_COLUMNS = {
    "baseline_target_agent_count": "INTEGER NOT NULL DEFAULT 0",
    "desired_target_agent_count": "INTEGER NOT NULL DEFAULT 0",
    "effective_target_agent_count": "INTEGER NOT NULL DEFAULT 0",
    "task_agent_ceiling": "INTEGER",
    "adaptive_concurrency_enabled": "INTEGER NOT NULL DEFAULT 1",
    "concurrency_plan_json": "TEXT NOT NULL DEFAULT '{}'",
    "concurrency_state_json": "TEXT NOT NULL DEFAULT '{}'",
    "current_active_agent_count": "INTEGER NOT NULL DEFAULT 0",
    "peak_active_agent_count": "INTEGER NOT NULL DEFAULT 0",
    "scale_up_event_count": "INTEGER NOT NULL DEFAULT 0",
    "scale_down_event_count": "INTEGER NOT NULL DEFAULT 0",
    "count_floor_status": "TEXT NOT NULL DEFAULT 'pending'",
    "evidence_gate_status": "TEXT NOT NULL DEFAULT 'pending'",
    "real_parallel_required": "INTEGER NOT NULL DEFAULT 0",
    "delegation_mode": "TEXT NOT NULL DEFAULT 'single_agent_fallback'",
    "delegation_status": "TEXT NOT NULL DEFAULT 'allowed'",
}
HABIT_AGENT_METADATA_COLUMNS = {
    "work_unit_id": "TEXT",
    "scope": "TEXT",
    "scope_key": "TEXT",
    "parallel_group": "TEXT",
    "resource_class": "TEXT",
    "candidate_id": "TEXT",
    "worktree_id": "TEXT",
    "dedupe_key": "TEXT",
    "assignment_id": "TEXT",
    "owned_paths_json": "TEXT NOT NULL DEFAULT '[]'",
    "dependencies_json": "TEXT NOT NULL DEFAULT '[]'",
    "acceptance_json": "TEXT NOT NULL DEFAULT '[]'",
    "integration_owner": "TEXT",
    "result_reference": "TEXT",
}
HABIT_RESOURCE_CLASS_VALUES = set(RESOURCE_CLASS_VALUES)
ACTIVE_AGENT_STATUSES = {"spawned", "running", "waiting", "partial"}
PARALLEL_EVIDENCE_STATUSES = {"completed"}
WRITE_CONFLICT_AGENT_STATUSES = {"spawned", "running", "waiting", "blocked", "partial"}
COMPLETION_HABIT_RUN_STATUSES = {"completed", "closed"}
COMPLETION_ALLOWED_CLEANUP_STATUSES = {"satisfied", "not_needed"}
COMPLETION_ALLOWED_INVENTORY_STATUSES = {"provided", "checked", "satisfied", "not_needed"}
RAW_OUTPUT_OBSERVATION_KEYS = {
    "raw_log",
    "raw_logs",
    "raw_output",
    "raw_outputs",
    "raw_stderr",
    "raw_stdout",
    "screenshot_payload",
    "terminal_output",
    "terminal_transcript",
    "trace_payload",
}


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _now_precise_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def make_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex}"


def derive_title(title: str | None, fallback: str | None, *, default: str) -> str:
    title_value = str(title or "").strip()
    if title_value:
        return title_value
    for line in str(fallback or "").splitlines():
        line_value = line.strip()
        if line_value:
            return line_value[:80]
    return default


def json_dumps(value: Any, *, scan: bool = True) -> str:
    if value is None:
        value = {}
    if scan:
        scan_metadata(value)
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _decode(value: str) -> Any:
    try:
        return json.loads(value)
    except Exception:
        return value


def row_dict(row: Any | None) -> dict[str, Any] | None:
    if row is None:
        return None
    data = dict(row)
    for field in list(data):
        if field in JSON_FIELDS and isinstance(data[field], str):
            data[field] = _decode(data[field])
    return data


def rows_list(rows: list[Any]) -> list[dict[str, Any]]:
    return [row_dict(row) or {} for row in rows]


def database_for_task_context(task_context_root: str | None = None, database_path: str | None = None) -> tuple[Path, Path]:
    root = resolve_task_context_root(task_context_root)
    database = Path(database_path).expanduser() if database_path else database_path_for_root(root)
    return root, database


def _ensure_columns_tx(conn: Any, table: str, columns: dict[str, str]) -> None:
    existing = {str(row["name"]) for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    for name, definition in columns.items():
        if name not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")


def ensure_adaptive_schema_tx(conn: Any) -> None:
    _ensure_columns_tx(conn, "habit_runs", HABIT_RUN_ADAPTIVE_COLUMNS)
    _ensure_columns_tx(conn, "habit_agents", HABIT_AGENT_METADATA_COLUMNS)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_habit_agents_work_unit ON habit_agents(habit_run_id, work_unit_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_habit_agents_scope_key ON habit_agents(habit_run_id, scope_key, status)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_habit_agents_write_worktree ON habit_agents(habit_run_id, resource_class, worktree_id, status)")
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_habit_agents_assignment "
        "ON habit_agents(habit_run_id, assignment_id) WHERE assignment_id IS NOT NULL"
    )


def _canonical_habit_mode(value: str) -> str:
    raw = str(value or "").strip().lower()
    profile = HABIT_MODE_ALIASES.get(raw, raw)
    if profile not in HABIT_PROFILES:
        raise ValueError("mode must be lite, full, or ultra")
    return f"{CANONICAL_HABIT_SKILL}-{profile}"


def _db_habit_mode(value: str) -> str:
    return _canonical_habit_mode(value).removeprefix(f"{CANONICAL_HABIT_SKILL}-")


def _db_habit_mode_or_none(value: str | None) -> str | None:
    value = str(value or "").strip()
    if not value:
        return None
    return _db_habit_mode(value)


def _canonical_habit_mode_from_db(value: str | None) -> str:
    return _canonical_habit_mode(str(value or ""))


def _habit_identity(value: str | None, *, plan: dict[str, Any] | None = None) -> dict[str, Any]:
    raw = str(value or "").strip()
    try:
        canonical_mode = _canonical_habit_mode(raw)
        profile = _db_habit_mode(canonical_mode)
    except Exception:
        return {
            "canonical_habit_skill": "",
            "habit_profile": "",
            "requested_skill": raw,
            "legacy_alias_used": bool(raw),
            "habit_identity_status": "unknown_legacy" if raw else "none",
        }
    status = "canonical_skill_profile_v1"
    if not (isinstance(plan, dict) and plan.get("canonical_habit_skill") == CANONICAL_HABIT_SKILL):
        status = "legacy_short_mode" if raw in {"lite", "full", "ultra"} else "legacy_alias"
    return {
        "canonical_habit_skill": CANONICAL_HABIT_SKILL,
        "habit_profile": profile,
        "requested_skill": canonical_mode,
        "legacy_alias_used": status != "canonical_skill_profile_v1",
        "habit_identity_status": status,
    }


def _decorate_process_row(row: dict[str, Any]) -> dict[str, Any]:
    if row.get("habit_mode"):
        row.update(_habit_identity(str(row.get("habit_mode") or "")))
    return row


def _decorate_task_row(row: dict[str, Any]) -> dict[str, Any]:
    if row.get("target_habit_mode"):
        identity = _habit_identity(str(row.get("target_habit_mode") or ""))
        row["target_canonical_habit_skill"] = identity["canonical_habit_skill"]
        row["target_habit_profile"] = identity["habit_profile"]
        row["target_habit_identity_status"] = identity["habit_identity_status"]
    return row


def _decorate_habit_run_row(row: dict[str, Any]) -> dict[str, Any]:
    plan = row.get("concurrency_plan_json") if isinstance(row.get("concurrency_plan_json"), dict) else {}
    row.update(_habit_identity(str(row.get("mode") or ""), plan=plan))
    return row


def _normalize_resource_class(value: str | None) -> str:
    normalized = str(value or "readonly").strip().lower() or "readonly"
    if normalized not in HABIT_RESOURCE_CLASS_VALUES:
        allowed = ", ".join(sorted(HABIT_RESOURCE_CLASS_VALUES))
        raise ValueError(f"unknown resource_class: {normalized}; allowed values: {allowed}")
    return normalized


def _runtime_agent_identity(item: Any) -> str:
    if isinstance(item, dict):
        return str(
            item.get("runtime_agent_id")
            or item.get("spawn_call_id")
            or item.get("spawn_call_id_or_runtime_agent_id")
            or ""
        ).strip()
    return str(item["runtime_agent_id"] or item["spawn_call_id"] or "").strip()


def _normalize_metadata_key(key: Any) -> str:
    normalized = "".join(char.lower() if char.isalnum() else "_" for char in str(key))
    return "_".join(part for part in normalized.split("_") if part)


def _sanitize_observation_metadata(value: Any, *, path: str = "$") -> tuple[Any, list[str]]:
    if isinstance(value, dict):
        sanitized: dict[str, Any] = {}
        omitted: list[str] = []
        for key, item in value.items():
            item_path = f"{path}.{key}"
            if _normalize_metadata_key(key) in RAW_OUTPUT_OBSERVATION_KEYS:
                omitted.append(item_path)
                continue
            clean_item, clean_omitted = _sanitize_observation_metadata(item, path=item_path)
            sanitized[str(key)] = clean_item
            omitted.extend(clean_omitted)
        return sanitized, omitted
    if isinstance(value, list):
        sanitized_items: list[Any] = []
        omitted: list[str] = []
        for index, item in enumerate(value):
            clean_item, clean_omitted = _sanitize_observation_metadata(item, path=f"{path}[{index}]")
            sanitized_items.append(clean_item)
            omitted.extend(clean_omitted)
        return sanitized_items, omitted
    return value, []


def _caller_concurrency_observations(concurrency_plan: dict[str, Any] | None) -> tuple[dict[str, Any] | None, list[str]]:
    if concurrency_plan is None:
        return None, []
    if not isinstance(concurrency_plan, dict):
        raise ValueError("concurrency_plan must be a JSON object")
    sanitized, omitted = _sanitize_observation_metadata(concurrency_plan)
    scan_metadata(sanitized)
    return sanitized if isinstance(sanitized, dict) else {}, omitted


def _attach_caller_concurrency_observations(
    plan: dict[str, Any],
    concurrency_plan: dict[str, Any] | None,
) -> dict[str, Any]:
    observations, omitted = _caller_concurrency_observations(concurrency_plan)
    if observations is None and not omitted:
        return plan
    result = dict(plan)
    if observations:
        result["caller_concurrency_observations"] = observations
    if omitted:
        result["caller_concurrency_omitted_fields"] = omitted
    return result


def _json_object(value: Any) -> dict[str, Any]:
    decoded = _decode(value) if isinstance(value, str) else value
    return dict(decoded) if isinstance(decoded, dict) else {}


def _scope_path(value: str | None) -> str:
    text = str(value or "").strip().replace("\\", "/")
    if not text:
        return ""
    normalized = posixpath.normpath(text).replace("\\", "/").casefold()
    normalized = normalized.lstrip("/")
    if normalized in {"", ".", ".."} or normalized.startswith("../"):
        return "*"
    return normalized.rstrip("/")


def _scope_anchor(value: str) -> tuple[str, bool]:
    normalized = _scope_path(value)
    if not normalized or normalized == "*":
        return normalized, normalized == "*"
    segments = normalized.split("/")
    anchor: list[str] = []
    for segment in segments:
        if any(token in segment for token in ("*", "?", "[")):
            return "/".join(anchor) or "*", True
        anchor.append(segment)
    return normalized, False


def _scope_paths(*values: str | None) -> list[str]:
    paths: list[str] = []
    for value in values:
        path = _scope_path(value)
        if path and path not in paths:
            paths.append(path)
    return paths


def _paths_obviously_overlap(left: str, right: str) -> bool:
    left_anchor, left_glob = _scope_anchor(left)
    right_anchor, right_glob = _scope_anchor(right)
    if not left_anchor or not right_anchor:
        return False
    if left_anchor == "*" or right_anchor == "*":
        return True
    overlaps = (
        left_anchor == right_anchor
        or left_anchor.startswith(f"{right_anchor}/")
        or right_anchor.startswith(f"{left_anchor}/")
    )
    if overlaps:
        return True
    if left_glob and right_anchor.startswith(f"{left_anchor}/"):
        return True
    if right_glob and left_anchor.startswith(f"{right_anchor}/"):
        return True
    return False


def _as_clean_string_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, tuple):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, dict):
        items: list[str] = []
        for item in value.values():
            items.extend(_as_clean_string_list(item))
        return items
    if value in (None, ""):
        return []
    text = str(value).strip()
    return [text] if text else []


def _agent_evidence_links(evidence: Any) -> list[str]:
    decoded = _decode(evidence) if isinstance(evidence, str) else evidence
    if isinstance(decoded, dict):
        for key in ("evidence_links", "links", "artifact_links", "artifacts", "context_links"):
            links = _as_clean_string_list(decoded.get(key))
            if links:
                return links
    return _as_clean_string_list(decoded)


def _habit_agent_rows_tx(conn: Any, habit_run_id: str) -> list[Any]:
    return conn.execute(
        "SELECT * FROM habit_agents WHERE habit_run_id=? ORDER BY created_at, habit_agent_id",
        (habit_run_id,),
    ).fetchall()


_HOST_EVIDENCE_KEYS = frozenset(
    {
        "host_assignment_verified",
        "host_assignment",
        "host_result_verified",
        "host_result",
    }
)


def _sanitize_host_evidence(value: dict[str, Any] | None) -> dict[str, Any]:
    sanitized = dict(value or {})
    for key in _HOST_EVIDENCE_KEYS:
        sanitized.pop(key, None)
    return sanitized


def _host_delegation_records(row: Any) -> tuple[dict[str, Any], dict[str, Any] | None, dict[str, Any] | None]:
    raw = row["evidence_json"] if "evidence_json" in row.keys() else "{}"
    decoded = _decode(raw) if isinstance(raw, str) else raw
    evidence = dict(decoded) if isinstance(decoded, dict) else {}
    assignment = evidence.get("host_assignment")
    result = evidence.get("host_result")
    return (
        evidence,
        dict(assignment) if isinstance(assignment, dict) else None,
        dict(result) if isinstance(result, dict) else None,
    )


def _habit_agent_rows_to_evidence(rows: list[Any]) -> list[dict[str, Any]]:
    evidence: list[dict[str, Any]] = []
    for row in rows:
        evidence_json = row["evidence_json"] if "evidence_json" in row.keys() else "{}"
        evidence.append(
            {
                "role": row["role"],
                "status": row["status"],
                "runtime_agent_id": row["runtime_agent_id"],
                "spawn_call_id": row["spawn_call_id"],
                "work_unit_id": row["work_unit_id"],
                "scope": row["scope"],
                "scope_key": row["scope_key"] or row["scope"],
                "one_line_result": row["one_line_result"],
                "evidence_links": _agent_evidence_links(evidence_json),
                "resource_class": row["resource_class"],
                "assignment_id": row["assignment_id"],
                "owned_paths": _decode(row["owned_paths_json"]) or [],
                "dependencies": _decode(row["dependencies_json"]) or [],
                "acceptance": _decode(row["acceptance_json"]) or [],
                "integration_owner": row["integration_owner"],
                "result_reference": row["result_reference"],
                "host_assignment_verified": bool((_decode(evidence_json) or {}).get("host_assignment_verified")),
                "host_result_verified": bool((_decode(evidence_json) or {}).get("host_result_verified")),
            }
        )
    return evidence


def _habit_agent_rows_to_spawn_driver_results(rows: list[Any]) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for row in rows:
        evidence_json = row["evidence_json"] if "evidence_json" in row.keys() else "{}"
        decoded = _decode(evidence_json) if isinstance(evidence_json, str) else evidence_json
        result = decoded.get("spawn_driver_result") if isinstance(decoded, dict) else None
        if isinstance(result, dict):
            results.append(dict(result))
    return results


def _habit_agent_rows_runtime_inventory(rows: list[Any]) -> dict[str, Any]:
    agent_ids = [
        runtime_id
        for runtime_id in (_runtime_agent_identity(row) for row in rows)
        if runtime_id
    ]
    return {
        "status": "observed",
        "source": "codexmgr_runtime_inventory",
        "agent_ids": sorted(dict.fromkeys(agent_ids)),
    }


def _parse_agent_timestamp(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _execution_intervals_overlap(left: Any, right: Any) -> bool:
    if (
        str(left["status"] or "") not in PARALLEL_EVIDENCE_STATUSES
        or str(right["status"] or "") not in PARALLEL_EVIDENCE_STATUSES
    ):
        return False
    left_start = _parse_agent_timestamp(left["started_at"])
    right_start = _parse_agent_timestamp(right["started_at"])
    left_end = _parse_agent_timestamp(left["ended_at"])
    right_end = _parse_agent_timestamp(right["ended_at"])
    if None in {left_start, right_start, left_end, right_end}:
        return False
    assert left_start is not None and right_start is not None
    assert left_end is not None and right_end is not None
    if left_end <= left_start or right_end <= right_start:
        return False
    now = datetime.now(timezone.utc)
    if left_start > now or right_start > now or left_end > now or right_end > now:
        return False
    latest_start = max(left_start, right_start)
    return latest_start < min(left_end, right_end)


def _execution_intervals_provably_disjoint(left: Any, right: Any) -> bool:
    left_start = _parse_agent_timestamp(left["started_at"])
    right_start = _parse_agent_timestamp(right["started_at"])
    left_end = _parse_agent_timestamp(left["ended_at"])
    right_end = _parse_agent_timestamp(right["ended_at"])
    if left_end is not None and right_start is not None and left_end <= right_start:
        return True
    if right_end is not None and left_start is not None and right_end <= left_start:
        return True
    return False


def _work_units_are_independent(left: Any, right: Any, dependency_graph: dict[str, set[str]]) -> bool:
    left_id = str(left["work_unit_id"] or "").strip()
    right_id = str(right["work_unit_id"] or "").strip()
    if not left_id or not right_id or left_id == right_id:
        return False

    def depends_on(source: str, target: str) -> bool:
        pending = list(dependency_graph.get(source, set()))
        visited: set[str] = set()
        while pending:
            dependency = pending.pop()
            if dependency == target:
                return True
            if dependency in visited:
                continue
            visited.add(dependency)
            pending.extend(dependency_graph.get(dependency, set()))
        return False

    return not depends_on(left_id, right_id) and not depends_on(right_id, left_id)


def _owned_path_list(row: Any) -> list[str]:
    decoded = _decode(row["owned_paths_json"])
    if not isinstance(decoded, list) or not decoded:
        return []
    if not all(isinstance(item, str) and item.strip() for item in decoded):
        return []
    return [item.strip() for item in decoded]


def _owned_paths_are_disjoint(left: Any, right: Any) -> bool:
    left_paths = _owned_path_list(left)
    right_paths = _owned_path_list(right)
    if not left_paths or not right_paths:
        return False
    return not any(
        _paths_obviously_overlap(left_path, right_path)
        for left_path in left_paths
        for right_path in right_paths
    )


def _delegation_evidence_from_rows(run: Any, rows: list[Any]) -> dict[str, Any]:
    problems: list[str] = []
    inflight_runtime_ids: list[str] = []
    runtime_ids: list[str] = []
    assignment_ids: list[str] = []
    work_unit_ids: list[str] = []
    dependency_graph: dict[str, set[str]] = {}
    for row in rows:
        host_evidence, assignment_record, result_record = _host_delegation_records(row)
        runtime_id = _runtime_agent_identity(row)
        assignment_id = str(row["assignment_id"] or "").strip()
        if not runtime_id:
            problems.append(f"{row['habit_agent_id']}: missing runtime_agent_id or spawn_call_id")
        else:
            runtime_ids.append(runtime_id)
            if row["status"] in ACTIVE_AGENT_STATUSES:
                inflight_runtime_ids.append(runtime_id)
        if not assignment_id:
            problems.append(f"{row['habit_agent_id']}: missing assignment_id")
        else:
            assignment_ids.append(assignment_id)
        work_unit_id = str(row["work_unit_id"] or "").strip()
        if not work_unit_id:
            problems.append(f"{row['habit_agent_id']}: missing work_unit_id")
        else:
            work_unit_ids.append(work_unit_id)
            dependency_graph[work_unit_id] = set(_as_clean_string_list(_decode(row["dependencies_json"])))
        if not _owned_path_list(row):
            problems.append(f"{row['habit_agent_id']}: owned_paths must be a non-empty string list")
        if _parse_agent_timestamp(row["started_at"]) is None:
            problems.append(f"{row['habit_agent_id']}: missing or invalid started_at")
        if row["status"] not in ACTIVE_AGENT_STATUSES and _parse_agent_timestamp(row["ended_at"]) is None:
            problems.append(f"{row['habit_agent_id']}: terminal evidence missing or invalid ended_at")
        if row["status"] in {"completed", "closed"} and not str(row["result_reference"] or "").strip():
            problems.append(f"{row['habit_agent_id']}: missing result_reference")
        if not host_evidence.get("host_assignment_verified") or assignment_record is None:
            problems.append(f"{row['habit_agent_id']}: missing opaque host assignment provenance")
        else:
            assignment_expected = {
                "habit_run_id": str(row["habit_run_id"]),
                "assignment_id": str(row["assignment_id"] or "").strip(),
                "work_unit_id": str(row["work_unit_id"] or "").strip(),
                "runtime_agent_id": str(row["runtime_agent_id"] or "").strip() or None,
                "spawn_call_id": str(row["spawn_call_id"] or "").strip() or None,
                "owned_paths": _owned_path_list(row),
                "dependencies": _as_clean_string_list(_decode(row["dependencies_json"])),
                "started_at": str(row["started_at"] or "").strip(),
            }
            if assignment_record.get("host_provider") != "native:_codex_host_delegation:abi1":
                problems.append(
                    f"{row['habit_agent_id']}: missing verified native Host assignment provider"
                )
            if any(assignment_record.get(key) != value for key, value in assignment_expected.items()):
                problems.append(f"{row['habit_agent_id']}: host assignment provenance binding mismatch")
        if row["status"] in PARALLEL_EVIDENCE_STATUSES:
            if not host_evidence.get("host_result_verified") or result_record is None:
                problems.append(f"{row['habit_agent_id']}: missing opaque host worker result evidence")
            else:
                result_expected = {
                    "habit_agent_id": str(row["habit_agent_id"]),
                    "runtime_agent_id": str(row["runtime_agent_id"] or "").strip() or None,
                    "spawn_call_id": str(row["spawn_call_id"] or "").strip() or None,
                    "result_reference": str(row["result_reference"] or "").strip(),
                    "status": str(row["status"] or "").strip(),
                }
                if result_record.get("host_provider") != "native:_codex_host_delegation:abi1":
                    problems.append(
                        f"{row['habit_agent_id']}: missing verified native Host result provider"
                    )
                if any(result_record.get(key) != value for key, value in result_expected.items()):
                    problems.append(f"{row['habit_agent_id']}: host worker result binding mismatch")
                evidence_digest = str(result_record.get("evidence_digest") or "")
                if len(evidence_digest) != 64:
                    problems.append(f"{row['habit_agent_id']}: invalid host worker evidence digest")

    known_work_units = set(work_unit_ids)
    for work_unit_id, dependencies in dependency_graph.items():
        if work_unit_id in dependencies:
            problems.append(f"{work_unit_id}: self dependency is not independent")
        unknown = sorted(dependencies - known_work_units)
        if unknown:
            problems.append(f"{work_unit_id}: unknown dependencies: {unknown}")

    def dependency_cycle(source: str, current: str, visited: set[str]) -> bool:
        for dependency in dependency_graph.get(current, set()):
            if dependency == source:
                return True
            if dependency in visited:
                continue
            if dependency_cycle(source, dependency, visited | {dependency}):
                return True
        return False

    cyclic_work_units = sorted(
        work_unit_id
        for work_unit_id in known_work_units
        if dependency_cycle(work_unit_id, work_unit_id, {work_unit_id})
    )
    if cyclic_work_units:
        problems.append(f"dependency cycle: {cyclic_work_units}")

    duplicate_runtime_ids = sorted(
        runtime_id
        for runtime_id in set(inflight_runtime_ids)
        if inflight_runtime_ids.count(runtime_id) > 1
    )
    duplicate_assignment_ids = sorted(
        assignment_id for assignment_id in set(assignment_ids) if assignment_ids.count(assignment_id) > 1
    )
    if duplicate_runtime_ids:
        problems.append(f"duplicate runtime identities: {duplicate_runtime_ids}")
    if duplicate_assignment_ids:
        problems.append(f"duplicate assignment identities: {duplicate_assignment_ids}")
    duplicate_work_unit_ids = sorted(
        work_unit_id for work_unit_id in set(work_unit_ids) if work_unit_ids.count(work_unit_id) > 1
    )
    if duplicate_work_unit_ids:
        problems.append(f"duplicate work unit identities: {duplicate_work_unit_ids}")

    required = bool(run["real_parallel_required"])
    participants = [
        row
        for row in rows
        if str(row["assignment_id"] or "").strip()
        and (
            row["status"] in ACTIVE_AGENT_STATUSES
            or row["status"] in PARALLEL_EVIDENCE_STATUSES
        )
    ]
    global_owned_path_conflicts: list[list[str]] = []
    global_dependency_conflicts: list[list[str]] = []
    for index, left in enumerate(participants):
        for right in participants[index + 1 :]:
            if not _execution_intervals_provably_disjoint(left, right) and not _owned_paths_are_disjoint(left, right):
                global_owned_path_conflicts.append(
                    [
                        str(left["assignment_id"]).strip(),
                        str(right["assignment_id"]).strip(),
                    ]
                )
    if global_owned_path_conflicts:
        problems.append(
            f"owned_paths conflict across participating assignments: {global_owned_path_conflicts}"
        )
    participant_by_work_unit = {
        str(row["work_unit_id"] or "").strip(): row for row in participants
    }
    for row in participants:
        work_unit_id = str(row["work_unit_id"] or "").strip()
        row_start = _parse_agent_timestamp(row["started_at"])
        for dependency_id in dependency_graph.get(work_unit_id, set()):
            dependency_row = participant_by_work_unit.get(dependency_id)
            if dependency_row is None:
                continue
            dependency_end = _parse_agent_timestamp(dependency_row["ended_at"])
            dependency_satisfied_before_start = (
                dependency_row["status"] == "completed"
                and dependency_end is not None
                and row_start is not None
                and dependency_end <= row_start
            )
            if not dependency_satisfied_before_start:
                global_dependency_conflicts.append(
                    [
                        str(row["assignment_id"]).strip(),
                        str(dependency_row["assignment_id"]).strip(),
                    ]
                )
    if global_dependency_conflicts:
        problems.append(
            f"dependencies overlap participating assignments: {global_dependency_conflicts}"
        )
    base_problems = list(problems)
    has_real_delegation = bool(rows) and not base_problems
    qualifying_pairs: list[list[str]] = []
    if not base_problems:
        eligible_rows = [
            row for row in rows if row["status"] in PARALLEL_EVIDENCE_STATUSES
        ]
        for index, left in enumerate(eligible_rows):
            for right in eligible_rows[index + 1 :]:
                if _runtime_agent_identity(left) == _runtime_agent_identity(right):
                    continue
                if str(left["assignment_id"] or "").strip() == str(right["assignment_id"] or "").strip():
                    continue
                if not _owned_paths_are_disjoint(left, right):
                    continue
                if not _work_units_are_independent(left, right, dependency_graph):
                    continue
                if not _execution_intervals_overlap(left, right):
                    continue
                qualifying_pairs.append(
                    [
                        str(left["assignment_id"]).strip(),
                        str(right["assignment_id"]).strip(),
                    ]
                )
    has_real_parallel = bool(qualifying_pairs)
    if required:
        if len(set(assignment_ids)) < 2:
            problems.append("real_parallel_required needs at least two distinct assignments")
        if len(set(runtime_ids)) < 2:
            problems.append("real_parallel_required needs at least two distinct runtime identities")
        if not has_real_parallel:
            problems.append(
                "real_parallel_required needs two independent assignments with disjoint owned_paths "
                "and overlapping execution intervals"
            )
    blocked = required and (bool(problems) or not has_real_parallel)
    evidence_satisfied = has_real_parallel if required else has_real_delegation
    return {
        "delegation_mode": "parallel_independent" if has_real_delegation or required else "single_agent_fallback",
        "delegation_status": "blocked" if blocked else "allowed",
        "evidence_status": "blocked" if blocked else "satisfied" if evidence_satisfied else "not_required",
        "agent_evidence_count": len(rows),
        "agent_evidence_problems": problems,
        "assignment_identity_count": len(set(assignment_ids)),
        "runtime_identity_count": len(set(runtime_ids)),
        "qualifying_parallel_pairs": qualifying_pairs,
        "duplicate_runtime_ids": duplicate_runtime_ids,
        "duplicate_assignment_ids": duplicate_assignment_ids,
        "duplicate_work_unit_ids": duplicate_work_unit_ids,
        "global_owned_path_conflicts": global_owned_path_conflicts,
        "global_dependency_conflicts": global_dependency_conflicts,
        "single_agent_fallback": not has_real_delegation and not required,
        "real_parallel_required": required,
    }


def _active_habit_agent_runtime_ids(rows: list[Any]) -> tuple[list[str], list[str]]:
    active_ids: list[str] = []
    missing_ids: list[str] = []
    for row in rows:
        if row["status"] not in ACTIVE_AGENT_STATUSES:
            continue
        identity = _runtime_agent_identity(row)
        if identity:
            active_ids.append(identity)
        else:
            missing_ids.append(str(row["habit_agent_id"]))
    return sorted(dict.fromkeys(active_ids)), sorted(missing_ids)


def _completion_cleanup_gate(run: Any, active_agent_ids: list[str], missing_identity_agent_ids: list[str]) -> dict[str, Any]:
    cleanup_status = str(run["agent_cleanup_status"] or "").strip()
    inventory_status = str(run["agent_inventory_status"] or "").strip()
    inventory_source = str(run["inventory_source"] or "").strip()
    current_run_agent_ids = [str(item) for item in (_decode(run["current_run_agent_ids_json"]) or []) if str(item)]
    remaining_current_run_agent_ids = [
        str(item) for item in (_decode(run["remaining_current_run_agent_ids_json"]) or []) if str(item)
    ]
    stored_blockers = [str(item) for item in (_decode(run["cleanup_blockers_json"]) or []) if str(item)]
    blockers = list(stored_blockers)

    real_parallel_required = bool(run["real_parallel_required"])
    terminal_delegation_evidence_satisfied = (
        str(run["delegation_status"] or "").strip() == "allowed"
        and str(run["evidence_gate_status"] or "").strip() == "satisfied"
    )
    if (
        (not real_parallel_required or terminal_delegation_evidence_satisfied)
        and not active_agent_ids
        and not missing_identity_agent_ids
        and not remaining_current_run_agent_ids
        and not blockers
    ):
        return {
            "completion_allowed": True,
            "agent_cleanup_status": cleanup_status or "not_needed",
            "agent_inventory_status": inventory_status or "not_needed",
            "inventory_source": inventory_source
            or ("delegation_evidence" if terminal_delegation_evidence_satisfied else "single_agent_fallback"),
            "current_run_agent_ids": sorted(dict.fromkeys(current_run_agent_ids)),
            "remaining_current_run_agent_ids": [],
            "active_agent_runtime_ids": [],
            "missing_identity_agent_ids": [],
            "cleanup_blockers": [],
        }

    if real_parallel_required and not terminal_delegation_evidence_satisfied:
        blockers.append("real_parallel_required needs real delegated agent evidence before completion")
    if cleanup_status not in COMPLETION_ALLOWED_CLEANUP_STATUSES:
        allowed = ", ".join(sorted(COMPLETION_ALLOWED_CLEANUP_STATUSES))
        blockers.append(f"agent_cleanup_status must be one of {allowed} before completion")
    if cleanup_status and cleanup_status not in CLEANUP_STATUS_VALUES:
        blockers.append(f"agent_cleanup_status is not a cleanup gate status: {cleanup_status}")
    if inventory_status not in COMPLETION_ALLOWED_INVENTORY_STATUSES:
        blockers.append("agent_inventory_status must show checked runtime inventory before completion")
    if not inventory_source:
        blockers.append("inventory_source is required before completion")
    if remaining_current_run_agent_ids:
        blockers.append("remaining_current_run_agent_ids must be empty before completion")
    if missing_identity_agent_ids:
        blockers.append("active habit agent rows missing runtime_agent_id or spawn_call_id cannot be closed")
    uncovered_active_ids = sorted(set(active_agent_ids) - set(current_run_agent_ids))
    if uncovered_active_ids:
        blockers.append("current_run_agent_ids must cover active habit agent runtime ids before completion")
    if cleanup_status == "not_needed" and active_agent_ids:
        blockers.append("agent_cleanup_status not_needed is invalid while active habit agents remain")

    blockers = list(dict.fromkeys(blockers))
    return {
        "completion_allowed": not blockers,
        "agent_cleanup_status": cleanup_status or "missing",
        "agent_inventory_status": inventory_status or "missing",
        "inventory_source": inventory_source,
        "current_run_agent_ids": sorted(dict.fromkeys(current_run_agent_ids)),
        "remaining_current_run_agent_ids": sorted(dict.fromkeys(remaining_current_run_agent_ids)),
        "active_agent_runtime_ids": active_agent_ids,
        "missing_identity_agent_ids": missing_identity_agent_ids,
        "cleanup_blockers": blockers,
    }


def _canonical_plan_for_run(
    *,
    run: Any,
    desired_target_agent_count: int | None = None,
    task_agent_ceiling: int | None = None,
    concurrency_plan: dict[str, Any] | None = None,
    real_parallel_required: bool | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    canonical_mode = _canonical_habit_mode_from_db(run["mode"])
    required = bool(run["real_parallel_required"]) if real_parallel_required is None else bool(real_parallel_required)
    computed_plan = {
        "schema": "codexmgr.strong_model_delegation.v1",
        "habit_mode": canonical_mode,
        "real_parallel_required": required,
        "delegation_mode": "parallel_independent" if required else "single_agent_fallback",
        "delegation_status": "blocked" if required else "allowed",
        "single_agent_fallback": not required,
        "legacy_scheduling_fields": "compatibility_only_not_admission_or_completion",
        "agent_floor": 0,
        "baseline_target_agent_count": 0,
        "desired_target_agent_count": 0,
        "effective_target_agent_count": 0,
        "task_agent_ceiling": None,
        "adaptive_concurrency_enabled": False,
        "adaptive_concurrency_status": "retired",
        "target_attainment": "not_applicable",
    }
    observations: dict[str, Any] = {}
    if desired_target_agent_count is not None:
        observations["requested_desired_target_agent_count"] = int(desired_target_agent_count)
    if task_agent_ceiling is not None:
        observations["requested_task_agent_ceiling"] = int(task_agent_ceiling)
    if observations:
        computed_plan["legacy_caller_observations"] = observations
    computed_plan = _attach_caller_concurrency_observations(computed_plan, concurrency_plan)
    return computed_plan, {
        "baseline_target_agent_count": 0,
        "desired_target_agent_count": 0,
        "effective_target_agent_count": 0,
        "task_agent_ceiling": None,
        "adaptive_concurrency_enabled": 0,
        "real_parallel_required": 1 if required else 0,
        "delegation_mode": computed_plan["delegation_mode"],
        "delegation_status": computed_plan["delegation_status"],
    }


def init_db(*, task_context_root: str | None = None, database_path: str | None = None) -> dict[str, Any]:
    root, database = database_for_task_context(task_context_root, database_path)
    init_database_path(database)
    with connection(database, init=True) as conn:
        with immediate_transaction(conn):
            ensure_adaptive_schema_tx(conn)
    return {"status": "ok", "task_context_root": str(root), "database": str(database)}


def database_pragmas(*, task_context_root: str | None = None, database_path: str | None = None) -> dict[str, Any]:
    root, database = database_for_task_context(task_context_root, database_path)
    with connection(database, init=True) as conn:
        journal_mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        busy_timeout = conn.execute("PRAGMA busy_timeout").fetchone()[0]
        foreign_keys = conn.execute("PRAGMA foreign_keys").fetchone()[0]
    return {
        "status": "ok",
        "task_context_root": str(root),
        "database": str(database),
        "journal_mode": str(journal_mode).lower(),
        "busy_timeout": int(busy_timeout),
        "foreign_keys": int(foreign_keys),
    }


def _allocate_process_no(conn: Any) -> str:
    for _ in range(1000):
        value = f"{uuid.uuid4().int % 1_000_000:06d}"
        if conn.execute("SELECT 1 FROM codex_processes WHERE process_no=?", (value,)).fetchone() is None:
            return value
    raise RuntimeError("could not allocate unique process_no")


def _placeholders(values: list[str]) -> str:
    return ", ".join("?" for _ in values)


def _ids_from_rows(rows: list[Any], field: str) -> list[str]:
    return [str(row[field]) for row in rows if row[field]]


def _execute_for_ids(conn: Any, sql_template: str, ids: list[str]) -> int:
    if not ids:
        return 0
    cursor = conn.execute(sql_template.format(placeholders=_placeholders(ids)), ids)
    return int(cursor.rowcount if cursor.rowcount is not None else 0)


def _select_ids_for_ids(conn: Any, sql_template: str, ids: list[str], field: str) -> list[str]:
    if not ids:
        return []
    rows = conn.execute(sql_template.format(placeholders=_placeholders(ids)), ids).fetchall()
    return _ids_from_rows(rows, field)


def _git_value(cwd: str, args: list[str]) -> str:
    if not cwd or shutil.which("git") is None:
        return ""
    try:
        completed = subprocess.run(
            ["git", *args],
            cwd=cwd,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            check=False,
            timeout=5,
        )
    except Exception:
        return ""
    return completed.stdout.strip() if completed.returncode == 0 else ""


def _node_version() -> str:
    node = shutil.which("node")
    if not node:
        return ""
    try:
        completed = subprocess.run(
            [node, "--version"],
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            check=False,
            timeout=5,
        )
    except Exception:
        return ""
    return completed.stdout.strip() if completed.returncode == 0 else ""


def register_process(
    *,
    task_context_root: str | None = None,
    database_path: str | None = None,
    role: str = "worker",
    status: str = "registered",
    wizard_enabled: bool = False,
    habit_enabled: bool = False,
    habit_mode: str | None = None,
    supervisor_enabled: bool = False,
    cwd: str | None = None,
    implementation_root: str | None = None,
    context_root: str | None = None,
    artifact_root: str | None = None,
    knowledge_root: str | None = None,
    display_name: str | None = None,
    parent_process_id: str | None = None,
    capabilities: dict[str, Any] | None = None,
    runtime: dict[str, Any] | None = None,
    env_redacted: dict[str, Any] | None = None,
    root_sources: dict[str, Any] | None = None,
    root_scopes: dict[str, Any] | None = None,
    capture_git_env: bool = False,
) -> dict[str, Any]:
    validate_process_status(status)
    scan_metadata(capabilities or {})
    scan_metadata(runtime or {})
    scan_metadata(env_redacted or {})
    display_name_value = str(display_name or "").strip()
    habit_mode_value = _db_habit_mode_or_none(habit_mode)
    root, database = database_for_task_context(task_context_root, database_path)
    timestamp = now_iso()
    process_id = make_id("proc")
    snapshot_id = make_id("env")
    cwd_value = str(Path(cwd or os.getcwd()).expanduser())
    implementation_root = implementation_root or cwd_value
    with connection(database, init=True) as conn:
        with immediate_transaction(conn):
            process_no = _allocate_process_no(conn)
            conn.execute(
                """
                INSERT INTO codex_processes(
                    process_id, process_no, pid, parent_process_id, display_name, role, status,
                    wizard_enabled, habit_enabled, habit_mode, supervisor_enabled, cwd,
                    implementation_root, task_context_root, context_root, artifact_root, knowledge_root,
                    started_at, last_seen_at, capabilities_json, runtime_json, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    process_id,
                    process_no,
                    os.getpid(),
                    parent_process_id,
                    display_name_value or f"codex-{process_no}",
                    role,
                    status,
                    1 if wizard_enabled else 0,
                    1 if habit_enabled else 0,
                    habit_mode_value,
                    1 if supervisor_enabled else 0,
                    cwd_value,
                    implementation_root,
                    str(root),
                    context_root,
                    artifact_root,
                    knowledge_root,
                    timestamp,
                    timestamp,
                    json_dumps(capabilities or {}),
                    json_dumps(runtime or {}),
                    timestamp,
                    timestamp,
                ),
            )
            conn.execute(
                """
                INSERT INTO process_env_snapshots(
                    snapshot_id, process_id, task_context_root, implementation_root, context_root, artifact_root,
                    knowledge_root, codex_home, platform, python_version, node_version, git_branch, git_head,
                    env_redacted_json, root_sources_json, root_scopes_json, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    snapshot_id,
                    process_id,
                    str(root),
                    implementation_root,
                    context_root,
                    artifact_root,
                    knowledge_root,
                    os.environ.get("CODEX_HOME", ""),
                    platform.platform(),
                    sys.version.split()[0],
                    _node_version(),
                    _git_value(cwd_value, ["rev-parse", "--abbrev-ref", "HEAD"]) if capture_git_env else "",
                    _git_value(cwd_value, ["rev-parse", "HEAD"]) if capture_git_env else "",
                    json_dumps(env_redacted or {}),
                    json_dumps(root_sources or {}),
                    json_dumps(root_scopes or {}),
                    timestamp,
                ),
            )
            add_event_tx(conn, "process_registered", process_id=process_id, body={"role": role, "process_no": process_no})
    return {
        "status": "ok",
        "process_id": process_id,
        "process_no": process_no,
        "habit_mode": habit_mode_value,
        **(_habit_identity(habit_mode_value) if habit_mode_value else {}),
        "database": str(database),
    }


def cleanup_completed_processes(
    *,
    task_context_root: str | None = None,
    database_path: str | None = None,
    older_than_seconds: int = 3600,
) -> dict[str, Any]:
    """Delete completed process runtime metadata older than the retention window."""

    root, database = database_for_task_context(task_context_root, database_path)
    retention = max(0, int(older_than_seconds))
    cutoff = (datetime.now(timezone.utc) - timedelta(seconds=retention)).replace(microsecond=0).isoformat()
    counts = {
        "deleted_process_count": 0,
        "deleted_queue_count": 0,
        "deleted_result_count": 0,
        "deleted_progress_event_count": 0,
        "deleted_runtime_event_count": 0,
        "deleted_habit_run_count": 0,
        "deleted_habit_agent_count": 0,
        "deleted_env_snapshot_count": 0,
        "deleted_control_command_count": 0,
        "deleted_lease_count": 0,
    }
    with connection(database, init=True) as conn:
        with immediate_transaction(conn):
            process_rows = conn.execute(
                """
                SELECT process_id
                FROM codex_processes
                WHERE status='completed'
                  AND COALESCE(updated_at, last_seen_at, created_at) < ?
                ORDER BY updated_at, process_id
                """,
                (cutoff,),
            ).fetchall()
            process_ids = _ids_from_rows(process_rows, "process_id")
            if not process_ids:
                return {
                    "status": "ok",
                    "task_context_root": str(root),
                    "database": str(database),
                    "retention_seconds": retention,
                    "cutoff": cutoff,
                    **counts,
                }

            queue_rows = conn.execute(
                f"""
                SELECT queue_id
                FROM task_queue
                WHERE status IN ('done', 'blocked', 'skipped', 'cancelled')
                  AND COALESCE(completed_at, updated_at, created_at) < ?
                  AND (
                    created_by_process_id IN ({_placeholders(process_ids)})
                    OR target_process_id IN ({_placeholders(process_ids)})
                    OR reserved_by_process_id IN ({_placeholders(process_ids)})
                  )
                """,
                [cutoff, *process_ids, *process_ids, *process_ids],
            ).fetchall()
            queue_ids = _ids_from_rows(queue_rows, "queue_id")
            habit_run_ids = _select_ids_for_ids(
                conn,
                "SELECT habit_run_id FROM habit_runs WHERE process_id IN ({placeholders})",
                process_ids,
                "habit_run_id",
            )

            if queue_ids:
                conn.execute(
                    f"UPDATE task_queue SET parent_queue_id=NULL WHERE parent_queue_id IN ({_placeholders(queue_ids)})",
                    queue_ids,
                )
                counts["deleted_runtime_event_count"] += _execute_for_ids(
                    conn,
                    "DELETE FROM runtime_events WHERE queue_id IN ({placeholders})",
                    queue_ids,
                )
                counts["deleted_progress_event_count"] += _execute_for_ids(
                    conn,
                    "DELETE FROM task_progress_events WHERE queue_id IN ({placeholders})",
                    queue_ids,
                )
                counts["deleted_result_count"] += _execute_for_ids(
                    conn,
                    "DELETE FROM task_results WHERE queue_id IN ({placeholders})",
                    queue_ids,
                )
                counts["deleted_lease_count"] += _execute_for_ids(
                    conn,
                    "DELETE FROM task_leases WHERE queue_id IN ({placeholders})",
                    queue_ids,
                )

            if habit_run_ids:
                counts["deleted_progress_event_count"] += _execute_for_ids(
                    conn,
                    "DELETE FROM task_progress_events WHERE habit_run_id IN ({placeholders})",
                    habit_run_ids,
                )
                counts["deleted_habit_agent_count"] += _execute_for_ids(
                    conn,
                    "DELETE FROM habit_agents WHERE habit_run_id IN ({placeholders})",
                    habit_run_ids,
                )
                counts["deleted_habit_run_count"] += _execute_for_ids(
                    conn,
                    "DELETE FROM habit_runs WHERE habit_run_id IN ({placeholders})",
                    habit_run_ids,
                )

            counts["deleted_runtime_event_count"] += _execute_for_ids(
                conn,
                "DELETE FROM runtime_events WHERE process_id IN ({placeholders})",
                process_ids,
            )
            counts["deleted_progress_event_count"] += _execute_for_ids(
                conn,
                "DELETE FROM task_progress_events WHERE process_id IN ({placeholders})",
                process_ids,
            )
            counts["deleted_control_command_count"] += _execute_for_ids(
                conn,
                "DELETE FROM process_control_commands WHERE target_process_id IN ({placeholders})",
                process_ids,
            )
            counts["deleted_control_command_count"] += _execute_for_ids(
                conn,
                "DELETE FROM process_control_commands WHERE acked_by_process_id IN ({placeholders})",
                process_ids,
            )
            counts["deleted_result_count"] += _execute_for_ids(
                conn,
                "DELETE FROM task_results WHERE process_id IN ({placeholders})",
                process_ids,
            )
            counts["deleted_lease_count"] += _execute_for_ids(
                conn,
                "DELETE FROM task_leases WHERE process_id IN ({placeholders})",
                process_ids,
            )
            counts["deleted_habit_agent_count"] += _execute_for_ids(
                conn,
                "DELETE FROM habit_agents WHERE process_id IN ({placeholders})",
                process_ids,
            )
            counts["deleted_env_snapshot_count"] += _execute_for_ids(
                conn,
                "DELETE FROM process_env_snapshots WHERE process_id IN ({placeholders})",
                process_ids,
            )

            for field in ("created_by_process_id", "target_process_id", "reserved_by_process_id"):
                conn.execute(
                    f"UPDATE task_queue SET {field}=NULL WHERE {field} IN ({_placeholders(process_ids)})",
                    process_ids,
                )

            counts["deleted_queue_count"] += _execute_for_ids(
                conn,
                "DELETE FROM task_queue WHERE queue_id IN ({placeholders})",
                queue_ids,
            )
            counts["deleted_process_count"] += _execute_for_ids(
                conn,
                "DELETE FROM codex_processes WHERE process_id IN ({placeholders})",
                process_ids,
            )
            add_event_tx(
                conn,
                "completed_processes_cleaned",
                body={"deleted_process_count": counts["deleted_process_count"], "cutoff": cutoff},
            )
            foreign_key_problems = conn.execute("PRAGMA foreign_key_check").fetchall()
            if foreign_key_problems:
                raise RuntimeError(f"foreign key check failed after completed process cleanup: {len(foreign_key_problems)}")
    return {
        "status": "ok",
        "task_context_root": str(root),
        "database": str(database),
        "retention_seconds": retention,
        "cutoff": cutoff,
        **counts,
    }


def add_event_tx(
    conn: Any,
    event_type: str,
    *,
    process_id: str | None = None,
    queue_id: str | None = None,
    task_no: str | None = None,
    run_id: str | None = None,
    severity: str = "info",
    message: str | None = None,
    body: dict[str, Any] | None = None,
) -> None:
    conn.execute(
        """
        INSERT INTO runtime_events(event_type, process_id, queue_id, task_no, run_id, severity, message, body_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            event_type,
            process_id,
            queue_id,
            task_no,
            run_id,
            severity,
            message,
            json_dumps(body or {}),
            now_iso(),
        ),
    )


def heartbeat(
    *,
    task_context_root: str | None = None,
    database_path: str | None = None,
    process_id: str,
    status: str,
    progress_percent: int | None = None,
    task_progress: str = "",
    current_progress: str = "",
    queue_id: str | None = None,
    task_no: str | None = None,
    run_id: str | None = None,
    stage: str = "heartbeat",
) -> dict[str, Any]:
    validate_process_status(status)
    scan_metadata({"task_progress": task_progress, "current_progress": current_progress})
    progress = bounded_progress(progress_percent)
    root, database = database_for_task_context(task_context_root, database_path)
    timestamp = now_iso()
    with connection(database, init=True) as conn:
        with immediate_transaction(conn):
            row = conn.execute("SELECT * FROM codex_processes WHERE process_id=?", (process_id,)).fetchone()
            if row is None:
                raise ValueError(f"unknown process_id: {process_id}")
            queue_id = queue_id or row["current_queue_id"]
            task_no = task_no or row["current_task_no"]
            run_id = run_id or row["current_run_id"]
            conn.execute(
                """
                UPDATE codex_processes
                SET status=?, last_seen_at=?, progress_percent=COALESCE(?, progress_percent),
                    progress_text=COALESCE(NULLIF(?, ''), progress_text),
                    current_progress=COALESCE(NULLIF(?, ''), current_progress),
                    updated_at=?
                WHERE process_id=?
                """,
                (status, timestamp, progress, task_progress, current_progress, timestamp, process_id),
            )
            conn.execute(
                """
                INSERT INTO task_progress_events(
                    progress_id, process_id, queue_id, task_no, run_id, stage, progress_percent,
                    task_progress, current_progress, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (make_id("progress"), process_id, queue_id, task_no, run_id, stage, progress, task_progress, current_progress, timestamp),
            )
            add_event_tx(conn, "process_heartbeat", process_id=process_id, queue_id=queue_id, task_no=task_no, run_id=run_id)
    return {"status": "ok", "task_context_root": str(root), "database": str(database), "process_id": process_id, "last_seen_at": timestamp}


def append_task(
    *,
    task_context_root: str | None = None,
    database_path: str | None = None,
    description: str,
    title: str = "",
    priority: int = 50,
    source: str = "codexmgr",
    task_no: str | None = None,
    queue_scope: str = "global",
    target_process_id: str | None = None,
    target_role: str | None = None,
    target_habit_mode: str | None = None,
    created_by_process_id: str | None = None,
    created_by_user: str | None = None,
    allowed_paths: list[Any] | None = None,
    no_touch_paths: list[Any] | None = None,
    acceptance: list[Any] | None = None,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    description_value = str(description or "").strip()
    if not description_value:
        raise ValueError("description is required")
    title_value = derive_title(title, description_value, default="untitled task")
    target_habit_mode_value = _db_habit_mode_or_none(target_habit_mode)
    metadata = {
        "allowed_paths": allowed_paths or [],
        "no_touch_paths": no_touch_paths or [],
        "acceptance": acceptance or [],
        "payload": payload or {},
    }
    scan_metadata(metadata)
    root, database = database_for_task_context(task_context_root, database_path)
    timestamp = now_iso()
    queue_id = make_id("queue")
    source_rank = SOURCE_RANKS.get(source, SOURCE_RANKS["unknown"])
    with connection(database, init=True) as conn:
        with immediate_transaction(conn):
            conn.execute(
                """
                INSERT INTO task_queue(
                    queue_id, queue_scope, task_no, title, description, priority, source, source_rank,
                    created_by_process_id, created_by_user, target_process_id, target_role, target_habit_mode,
                    allowed_paths_json, no_touch_paths_json, acceptance_json, payload_json, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    queue_id,
                    queue_scope,
                    task_no,
                    title_value,
                    description_value,
                    int(priority),
                    source,
                    source_rank,
                    created_by_process_id,
                    created_by_user,
                    target_process_id,
                    target_role,
                    target_habit_mode_value,
                    json_dumps(allowed_paths or []),
                    json_dumps(no_touch_paths or []),
                    json_dumps(acceptance or []),
                    json_dumps(payload or {}),
                    timestamp,
                    timestamp,
                ),
            )
            add_event_tx(conn, "task_queued", queue_id=queue_id, task_no=task_no, body={"title": title_value, "source": source})
    return {
        "status": "ok",
        "queue_id": queue_id,
        "target_habit_mode": target_habit_mode_value,
        **(
            {
                "target_canonical_habit_skill": _habit_identity(target_habit_mode_value)["canonical_habit_skill"],
                "target_habit_profile": _habit_identity(target_habit_mode_value)["habit_profile"],
                "target_habit_identity_status": _habit_identity(target_habit_mode_value)["habit_identity_status"],
            }
            if target_habit_mode_value
            else {}
        ),
        "database": str(database),
        "task_context_root": str(root),
    }


def queue_gate(
    status: str,
    reason: str,
    item: dict[str, Any] | None = None,
    *,
    validation_status: str = "not_execution_authorization",
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    item = item or {}
    next_available = status == "next_available"
    gate = {
        "status": "ok",
        "task_queue_gate": {
            "status": status,
            "reason": reason,
            "next_queue_id": item.get("queue_id", "") if next_available else "",
            "next_title": item.get("title", "") if next_available else "",
            "next_description": item.get("description", "") if next_available else "",
            "next_source": item.get("source", "") if next_available else "",
            "reserved_by": item.get("reserved_by_process_id", ""),
            "lease_expires_at": item.get("lease_expires_at", ""),
            "queue_validation_status": validation_status,
            "sqlite_queue_has_priority": True,
            "required_gates_before_execution": list(QUEUE_GATE_REQUIRED_ACTIONS),
            "allowed_next_actions": ["enter resume/preflight for reserved queue item", "output queue status"]
            if next_available
            else ["output queue status"],
            "blocked_actions": list(NEXT_BLOCKED_ACTIONS) if status in {"next_available", "blocked"} else [],
            "no_browser_or_server_started": True,
            "raw_evidence_loaded": False,
            "completed_or_pass_claim": False,
        },
    }
    if extra:
        gate["task_queue_gate"].update(extra)
    return gate


def _lease_timestamp(value: datetime | str | None = None) -> str:
    if value is None:
        return now_iso()
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).replace(microsecond=0).isoformat()
    return str(value)


def _release_expired_leases_tx(conn: Any, timestamp: str) -> dict[str, int]:
    rows = conn.execute(
        """
        SELECT l.lease_id, l.queue_id, l.process_id, l.expires_at,
               q.status AS queue_status, q.task_no, q.run_id
        FROM task_leases l
        JOIN task_queue q ON q.queue_id = l.queue_id
        WHERE l.lease_status='active'
          AND l.expires_at IS NOT NULL
          AND l.expires_at <= ?
        ORDER BY l.expires_at ASC, l.lease_id ASC
        """,
        (timestamp,),
    ).fetchall()
    counts = {"expired_lease_count": 0, "requeued_reserved_count": 0, "blocked_running_count": 0}
    for row in rows:
        released = conn.execute(
            """
            UPDATE task_leases
            SET lease_status='released', released_at=?, release_reason='expired', updated_at=?
            WHERE lease_id=? AND lease_status='active'
            """,
            (timestamp, timestamp, row["lease_id"]),
        )
        if released.rowcount != 1:
            continue
        counts["expired_lease_count"] += 1
        if row["queue_status"] == "reserved":
            updated = conn.execute(
                """
                UPDATE task_queue
                SET status='queued', reserved_by_process_id=NULL, reserved_at=NULL,
                    lease_expires_at=NULL, started_at=NULL, run_id=NULL,
                    status_reason='lease-expired', updated_at=?
                WHERE queue_id=? AND status='reserved'
                """,
                (timestamp, row["queue_id"]),
            )
            if updated.rowcount == 1:
                counts["requeued_reserved_count"] += 1
        elif row["queue_status"] == "running":
            updated = conn.execute(
                """
                UPDATE task_queue
                SET status='blocked', reserved_by_process_id=NULL, reserved_at=NULL,
                    lease_expires_at=NULL, completed_at=COALESCE(completed_at, ?),
                    status_reason='lease-expired-running-stale', updated_at=?
                WHERE queue_id=? AND status='running'
                """,
                (timestamp, timestamp, row["queue_id"]),
            )
            if updated.rowcount == 1:
                counts["blocked_running_count"] += 1
        conn.execute(
            """
            UPDATE codex_processes
            SET status='stale', current_queue_id=NULL, current_task_no=NULL, current_run_id=NULL,
                progress_text='lease expired', current_progress='lease expired', updated_at=?
            WHERE process_id=? AND current_queue_id=?
            """,
            (timestamp, row["process_id"], row["queue_id"]),
        )
        add_event_tx(
            conn,
            "task_lease_expired",
            process_id=row["process_id"],
            queue_id=row["queue_id"],
            task_no=row["task_no"],
            run_id=row["run_id"],
            severity="warning",
            body={"queue_status": row["queue_status"], "lease_id": row["lease_id"], "expires_at": row["expires_at"]},
        )
    return counts


def expire_leases(
    *,
    task_context_root: str | None = None,
    database_path: str | None = None,
    now: datetime | str | None = None,
) -> dict[str, Any]:
    root, database = database_for_task_context(task_context_root, database_path)
    timestamp = _lease_timestamp(now)
    with connection(database, init=True) as conn:
        with immediate_transaction(conn):
            counts = _release_expired_leases_tx(conn, timestamp)
    return {"status": "ok", "task_context_root": str(root), "database": str(database), "now": timestamp, **counts}


def _active_reservation_for_process(conn: Any, process: Any) -> dict[str, Any] | None:
    process_id = process["process_id"]
    row = conn.execute(
        """
        SELECT q.*, l.lease_id, l.lease_status, l.acquired_at AS lease_acquired_at
        FROM task_leases l
        JOIN task_queue q ON q.queue_id = l.queue_id
        WHERE l.process_id=? AND l.lease_status='active'
        ORDER BY l.acquired_at ASC, l.lease_id ASC
        LIMIT 1
        """,
        (process_id,),
    ).fetchone()
    if row is not None:
        return row_dict(row)
    row = conn.execute(
        """
        SELECT *
        FROM task_queue
        WHERE reserved_by_process_id=? AND status IN ('reserved', 'running')
        ORDER BY COALESCE(reserved_at, created_at) ASC, queue_id ASC
        LIMIT 1
        """,
        (process_id,),
    ).fetchone()
    if row is not None:
        return row_dict(row)
    current_queue_id = process["current_queue_id"]
    if current_queue_id:
        row = conn.execute(
            "SELECT * FROM task_queue WHERE queue_id=? AND status IN ('reserved', 'running')",
            (current_queue_id,),
        ).fetchone()
        if row is not None:
            return row_dict(row)
    return None


def _command_matches_process(command: Any, process: Any, role: str | None = None) -> bool:
    process_id = process["process_id"]
    process_role = role or process["role"] or ""
    target_process_id = command["target_process_id"] or ""
    target_role = command["target_role"] or ""
    if target_process_id:
        return target_process_id == process_id
    if target_role:
        return target_role == process_role
    return True


def reserve_next(
    *,
    task_context_root: str | None = None,
    database_path: str | None = None,
    process_id: str,
    role: str,
    run_id: str,
    lease_ttl_seconds: int = 1800,
) -> dict[str, Any]:
    root, database = database_for_task_context(task_context_root, database_path)
    timestamp = now_iso()
    lease_expires = (datetime.now(timezone.utc) + timedelta(seconds=max(60, int(lease_ttl_seconds)))).replace(microsecond=0).isoformat()
    with connection(database, init=True) as conn:
        with immediate_transaction(conn):
            process = conn.execute("SELECT * FROM codex_processes WHERE process_id=?", (process_id,)).fetchone()
            if process is None:
                raise ValueError(f"unknown process_id: {process_id}")
            _release_expired_leases_tx(conn, timestamp)
            active = _active_reservation_for_process(conn, process)
            if active is not None:
                return {
                    **queue_gate(
                        "blocked",
                        "active-reservation",
                        extra={"active_queue_id": active.get("queue_id", "")},
                    ),
                    "database": str(database),
                    "task_context_root": str(root),
                }
            process_role = process["role"] or role
            process_habit_mode = _db_habit_mode_or_none(process["habit_mode"]) or ""
            process_habit_mode_canonical = f"wuyong-habit-{process_habit_mode}" if process_habit_mode else ""
            row = conn.execute(
                """
                SELECT *,
                  CASE
                    WHEN target_process_id = ? THEN 0
                    WHEN (target_process_id IS NULL OR target_process_id = '') AND target_role = ? THEN 1
                    WHEN (target_process_id IS NULL OR target_process_id = '') AND (target_role IS NULL OR target_role = '') THEN 2
                    ELSE 9
                  END AS target_rank
                FROM task_queue
                WHERE status='queued'
                  AND (
                    target_process_id = ?
                    OR ((target_process_id IS NULL OR target_process_id = '') AND target_role = ?)
                    OR ((target_process_id IS NULL OR target_process_id = '') AND (target_role IS NULL OR target_role = ''))
                  )
                  AND (target_role IS NULL OR target_role = '' OR target_role = ?)
                  AND (
                    target_habit_mode IS NULL
                    OR target_habit_mode = ''
                    OR (? <> '' AND target_habit_mode IN (?, ?))
                  )
                ORDER BY target_rank ASC, source_rank ASC, priority DESC, created_at ASC, queue_id ASC
                LIMIT 1
                """,
                (
                    process_id,
                    process_role,
                    process_id,
                    process_role,
                    process_role,
                    process_habit_mode,
                    process_habit_mode,
                    process_habit_mode_canonical,
                ),
            ).fetchone()
            if row is None:
                return {**queue_gate("empty", "no-queued-items"), "database": str(database), "task_context_root": str(root)}
            queue_id = row["queue_id"]
            lease_id = make_id("lease")
            updated = conn.execute(
                """
                UPDATE task_queue
                SET status='reserved', reserved_by_process_id=?, reserved_at=?, lease_expires_at=?,
                    run_id=?, updated_at=?
                WHERE queue_id=? AND status='queued'
                """,
                (process_id, timestamp, lease_expires, run_id, timestamp, queue_id),
            )
            if updated.rowcount != 1:
                return {**queue_gate("empty", "reservation-contended"), "database": str(database), "task_context_root": str(root)}
            conn.execute(
                """
                INSERT INTO task_leases(lease_id, queue_id, process_id, acquired_at, expires_at, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (lease_id, queue_id, process_id, timestamp, lease_expires, timestamp, timestamp),
            )
            conn.execute(
                """
                UPDATE codex_processes
                SET current_queue_id=?, current_task_no=?, current_run_id=?, status='waiting',
                    progress_percent=0, progress_text='reserved queued task', current_progress=?, updated_at=?
                WHERE process_id=?
                """,
                (queue_id, row["task_no"], run_id, row["title"], timestamp, process_id),
            )
            add_event_tx(conn, "task_reserved", process_id=process_id, queue_id=queue_id, task_no=row["task_no"], run_id=run_id)
            item = row_dict(conn.execute("SELECT * FROM task_queue WHERE queue_id=?", (queue_id,)).fetchone()) or {}
    return {**queue_gate("next_available", "reserved-next-task", item), "database": str(database), "task_context_root": str(root)}


def mark_running(
    *,
    task_context_root: str | None = None,
    database_path: str | None = None,
    process_id: str,
    queue_id: str,
    run_id: str,
) -> dict[str, Any]:
    _root, database = database_for_task_context(task_context_root, database_path)
    timestamp = now_iso()
    with connection(database, init=True) as conn:
        with immediate_transaction(conn):
            validate_task_status("running")
            _release_expired_leases_tx(conn, timestamp)
            queue = conn.execute("SELECT * FROM task_queue WHERE queue_id=?", (queue_id,)).fetchone()
            if queue is None:
                raise ValueError(f"unknown queue_id: {queue_id}")
            if queue["status"] != "reserved":
                raise ValueError(f"queue must be reserved before mark-running: {queue_id}")
            if queue["reserved_by_process_id"] != process_id:
                raise ValueError(f"queue is not reserved by process_id: {process_id}")
            conn.execute(
                "UPDATE task_queue SET status='running', started_at=COALESCE(started_at, ?), run_id=?, updated_at=? WHERE queue_id=?",
                (timestamp, run_id, timestamp, queue_id),
            )
            conn.execute(
                """
                UPDATE codex_processes
                SET status='running', current_queue_id=?, current_task_no=?, current_run_id=?, updated_at=?
                WHERE process_id=?
                """,
                (queue_id, queue["task_no"], run_id, timestamp, process_id),
            )
            add_event_tx(conn, "task_running", process_id=process_id, queue_id=queue_id, task_no=queue["task_no"], run_id=run_id)
    return {"status": "ok", "queue_id": queue_id, "run_id": run_id}


def write_progress(
    *,
    task_context_root: str | None = None,
    database_path: str | None = None,
    process_id: str,
    queue_id: str | None = None,
    task_progress: str,
    current_progress: str,
    progress_percent: int | None = None,
    task_no: str | None = None,
    run_id: str | None = None,
    habit_run_id: str | None = None,
    stage: str = "progress",
    blocker_text: str | None = None,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    scan_metadata({"task_progress": task_progress, "current_progress": current_progress, "details": details or {}})
    _root, database = database_for_task_context(task_context_root, database_path)
    progress = bounded_progress(progress_percent)
    timestamp = now_iso()
    with connection(database, init=True) as conn:
        with immediate_transaction(conn):
            process = conn.execute("SELECT * FROM codex_processes WHERE process_id=?", (process_id,)).fetchone()
            if process is None:
                raise ValueError(f"unknown process_id: {process_id}")
            queue_id = queue_id or process["current_queue_id"]
            task_no = task_no or process["current_task_no"]
            run_id = run_id or process["current_run_id"]
            conn.execute(
                """
                UPDATE codex_processes
                SET progress_percent=COALESCE(?, progress_percent), progress_text=?,
                    current_progress=?, last_seen_at=?, updated_at=?
                WHERE process_id=?
                """,
                (progress, task_progress, current_progress, timestamp, timestamp, process_id),
            )
            conn.execute(
                """
                INSERT INTO task_progress_events(
                    progress_id, process_id, queue_id, task_no, run_id, habit_run_id, stage, progress_percent,
                    task_progress, current_progress, blocker_text, details_json, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    make_id("progress"),
                    process_id,
                    queue_id,
                    task_no,
                    run_id,
                    habit_run_id,
                    stage,
                    progress,
                    task_progress,
                    current_progress,
                    blocker_text,
                    json_dumps(details or {}),
                    timestamp,
                ),
            )
            add_event_tx(conn, "task_progress", process_id=process_id, queue_id=queue_id, task_no=task_no, run_id=run_id)
    return {"status": "ok", "process_id": process_id, "queue_id": queue_id, "progress_percent": progress}


def write_result(
    *,
    task_context_root: str | None = None,
    database_path: str | None = None,
    process_id: str,
    queue_id: str | None,
    outcome: str,
    summary: str,
    title: str = "",
    verification_status: str = "",
    completion_decision: str = "",
    review_status: str = "",
    task_no: str | None = None,
    run_id: str | None = None,
    context_links: dict[str, Any] | None = None,
    artifact_links: dict[str, Any] | None = None,
    evidence: dict[str, Any] | None = None,
    metrics: dict[str, Any] | None = None,
) -> dict[str, Any]:
    validate_result_outcome(outcome)
    validate_verification_status(verification_status)
    validate_completion_decision(completion_decision)
    metadata = {
        "context_links": context_links or {},
        "artifact_links": artifact_links or {},
        "evidence": evidence or {},
        "metrics": metrics or {},
        "summary": summary,
    }
    scan_metadata(metadata)
    _root, database = database_for_task_context(task_context_root, database_path)
    result_id = make_id("result")
    timestamp = now_iso()
    title_value = derive_title(title, summary or outcome, default=outcome)
    status_map = {"done": "done", "cancelled": "cancelled", "blocked": "blocked", "failed": "blocked", "partial": "blocked", "unverified": "blocked"}
    queue_status = status_map[outcome]
    with connection(database, init=True) as conn:
        with immediate_transaction(conn):
            process = conn.execute("SELECT * FROM codex_processes WHERE process_id=?", (process_id,)).fetchone()
            if process is None:
                raise ValueError(f"unknown process_id: {process_id}")
            _release_expired_leases_tx(conn, timestamp)
            if queue_id:
                queue = conn.execute("SELECT * FROM task_queue WHERE queue_id=?", (queue_id,)).fetchone()
                if queue is None:
                    raise ValueError(f"unknown queue_id: {queue_id}")
                if queue["reserved_by_process_id"] != process_id:
                    raise ValueError(f"queue is not reserved by process_id: {process_id}")
                if queue["status"] not in {"reserved", "running"}:
                    raise ValueError(f"queue status does not accept results: {queue['status']}")
                lease = conn.execute(
                    """
                    SELECT *
                    FROM task_leases
                    WHERE queue_id=? AND process_id=?
                    ORDER BY created_at DESC, lease_id DESC
                    LIMIT 1
                    """,
                    (queue_id, process_id),
                ).fetchone()
                if lease is None or lease["lease_status"] != "active":
                    raise ValueError(f"queue has no active lease for process_id: {process_id}")
                task_no = task_no or queue["task_no"]
                run_id = run_id or queue["run_id"]
            else:
                task_no = task_no or process["current_task_no"]
                run_id = run_id or process["current_run_id"]
            if completion_decision == "completed" and (outcome != "done" or verification_status != "pass"):
                raise ValueError("completion_decision=completed requires outcome=done and verification_status=pass")
            conn.execute(
                """
                INSERT INTO task_results(
                    result_id, queue_id, process_id, task_no, run_id, outcome, title, summary,
                    completion_decision, verification_status, review_status, context_links_json,
                    artifact_links_json, evidence_json, metrics_json, created_at, completed_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    result_id,
                    queue_id,
                    process_id,
                    task_no,
                    run_id,
                    outcome,
                    title_value,
                    summary,
                    completion_decision,
                    verification_status,
                    review_status,
                    json_dumps(context_links or {}),
                    json_dumps(artifact_links or {}),
                    json_dumps(evidence or {}),
                    json_dumps(metrics or {}),
                    timestamp,
                    timestamp,
                ),
            )
            if queue_id:
                conn.execute(
                    "UPDATE task_queue SET status=?, completed_at=?, result_id=?, status_reason=?, updated_at=? WHERE queue_id=?",
                    (queue_status, timestamp, result_id, outcome if queue_status != "done" else None, timestamp, queue_id),
                )
                conn.execute(
                    "UPDATE task_leases SET lease_status='released', released_at=?, release_reason='result-written', updated_at=? WHERE queue_id=? AND process_id=? AND lease_status='active'",
                    (timestamp, timestamp, queue_id, process_id),
                )
            if outcome == "done" and completion_decision == "completed":
                final_progress = 100
            else:
                current_progress_percent = process["progress_percent"]
                final_progress = min(int(current_progress_percent), 99) if current_progress_percent is not None else 99
            conn.execute(
                """
                UPDATE codex_processes
                SET status='available', current_queue_id=NULL, current_task_no=NULL, current_run_id=NULL,
                    progress_percent=?, progress_text=?, current_progress=?,
                    last_seen_at=?, updated_at=?
                WHERE process_id=?
                """,
                (final_progress, outcome, summary[:240], timestamp, timestamp, process_id),
            )
            add_event_tx(conn, "task_result_written", process_id=process_id, queue_id=queue_id, task_no=task_no, run_id=run_id, body={"outcome": outcome})
    return {"status": "ok", "result_id": result_id, "queue_status": queue_status}


def list_processes(
    *,
    task_context_root: str | None = None,
    database_path: str | None = None,
    status: str | None = None,
    parent_process_id: str | None = None,
) -> dict[str, Any]:
    _root, database = database_for_task_context(task_context_root, database_path)
    clauses: list[str] = []
    values: list[Any] = []
    if status:
        validate_process_status(status)
        clauses.append("status=?")
        values.append(status)
    if parent_process_id:
        if parent_process_id == "__root__":
            clauses.append("(parent_process_id IS NULL OR parent_process_id='')")
        else:
            clauses.append("parent_process_id=?")
            values.append(parent_process_id)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with connection(database, init=True) as conn:
        rows = conn.execute(f"SELECT * FROM codex_processes {where} ORDER BY created_at, process_no", values).fetchall()
    return {"status": "ok", "processes": [_decorate_process_row(row) for row in rows_list(rows)], "database": str(database)}


def get_process(process_id: str, *, task_context_root: str | None = None, database_path: str | None = None) -> dict[str, Any]:
    _root, database = database_for_task_context(task_context_root, database_path)
    with connection(database, init=True) as conn:
        row = row_dict(conn.execute("SELECT * FROM codex_processes WHERE process_id=?", (process_id,)).fetchone())
    if row is None:
        raise ValueError(f"unknown process_id: {process_id}")
    row = _decorate_process_row(row)
    return {"status": "ok", "process": row}


def list_tasks(*, task_context_root: str | None = None, database_path: str | None = None, status: str | None = None) -> dict[str, Any]:
    _root, database = database_for_task_context(task_context_root, database_path)
    with connection(database, init=True) as conn:
        if status:
            validate_task_status(status)
            rows = conn.execute("SELECT * FROM task_queue WHERE status=? ORDER BY source_rank, priority DESC, created_at, queue_id", (status,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM task_queue ORDER BY created_at, queue_id").fetchall()
    return {"status": "ok", "tasks": [_decorate_task_row(row) for row in rows_list(rows)], "database": str(database)}


def get_task(queue_id: str, *, task_context_root: str | None = None, database_path: str | None = None) -> dict[str, Any]:
    _root, database = database_for_task_context(task_context_root, database_path)
    with connection(database, init=True) as conn:
        row = row_dict(conn.execute("SELECT * FROM task_queue WHERE queue_id=?", (queue_id,)).fetchone())
    if row is None:
        raise ValueError(f"unknown queue_id: {queue_id}")
    return {"status": "ok", "task": row}


def patch_task(
    queue_id: str,
    patch: dict[str, Any],
    *,
    task_context_root: str | None = None,
    database_path: str | None = None,
) -> dict[str, Any]:
    scan_metadata(patch)
    allowed = {"title", "description", "priority", "status", "target_process_id", "target_role", "target_habit_mode", "status_reason"}
    updates: dict[str, Any] = {key: value for key, value in patch.items() if key in allowed}
    if "target_habit_mode" in updates:
        updates["target_habit_mode"] = _db_habit_mode_or_none(updates["target_habit_mode"])
    if "status" in updates:
        status = validate_task_status(str(updates["status"]))
        if status == "done":
            raise ValueError("status=done requires write_result")
    if not updates:
        return get_task(queue_id, task_context_root=task_context_root, database_path=database_path)
    _root, database = database_for_task_context(task_context_root, database_path)
    timestamp = now_iso()
    assignments = ", ".join(f"{key}=?" for key in updates)
    values = list(updates.values())
    with connection(database, init=True) as conn:
        with immediate_transaction(conn):
            conn.execute(f"UPDATE task_queue SET {assignments}, updated_at=? WHERE queue_id=?", [*values, timestamp, queue_id])
            add_event_tx(conn, "task_patched", queue_id=queue_id, body={"fields": sorted(updates)})
    return get_task(queue_id, task_context_root=task_context_root, database_path=database_path)


def cancel_task(queue_id: str, *, task_context_root: str | None = None, database_path: str | None = None, reason: str = "cancelled") -> dict[str, Any]:
    _root, database = database_for_task_context(task_context_root, database_path)
    timestamp = now_iso()
    with connection(database, init=True) as conn:
        with immediate_transaction(conn):
            conn.execute(
                "UPDATE task_queue SET status='cancelled', status_reason=?, completed_at=?, updated_at=? WHERE queue_id=?",
                (reason, timestamp, timestamp, queue_id),
            )
            conn.execute(
                "UPDATE task_leases SET lease_status='released', released_at=?, release_reason='cancelled', updated_at=? WHERE queue_id=? AND lease_status='active'",
                (timestamp, timestamp, queue_id),
            )
            add_event_tx(conn, "task_cancelled", queue_id=queue_id, body={"reason": reason})
    return get_task(queue_id, task_context_root=task_context_root, database_path=database_path)


def requeue_task(queue_id: str, *, task_context_root: str | None = None, database_path: str | None = None, reason: str = "requeued") -> dict[str, Any]:
    _root, database = database_for_task_context(task_context_root, database_path)
    timestamp = now_iso()
    with connection(database, init=True) as conn:
        with immediate_transaction(conn):
            existing = conn.execute("SELECT reserved_by_process_id FROM task_queue WHERE queue_id=?", (queue_id,)).fetchone()
            reserved_by_process_id = existing["reserved_by_process_id"] if existing is not None else None
            conn.execute(
                """
                UPDATE task_queue
                SET status='queued', reserved_by_process_id=NULL, reserved_at=NULL, lease_expires_at=NULL,
                    started_at=NULL, completed_at=NULL, run_id=NULL, result_id=NULL,
                    status_reason=?, updated_at=?
                WHERE queue_id=?
                """,
                (reason, timestamp, queue_id),
            )
            conn.execute(
                "UPDATE task_leases SET lease_status='released', released_at=?, release_reason='requeued', updated_at=? WHERE queue_id=? AND lease_status='active'",
                (timestamp, timestamp, queue_id),
            )
            detached = conn.execute("UPDATE task_results SET queue_id=NULL WHERE queue_id=?", (queue_id,))
            conn.execute(
                """
                UPDATE codex_processes
                SET status='available', current_queue_id=NULL, current_task_no=NULL, current_run_id=NULL,
                    progress_percent=NULL, progress_text='task requeued',
                    current_progress='task requeued', updated_at=?
                WHERE current_queue_id=? OR (? IS NOT NULL AND process_id=?)
                """,
                (timestamp, queue_id, reserved_by_process_id, reserved_by_process_id),
            )
            add_event_tx(conn, "task_requeued", queue_id=queue_id, body={"reason": reason, "detached_result_count": detached.rowcount})
    return get_task(queue_id, task_context_root=task_context_root, database_path=database_path)


def assign_task(
    queue_id: str,
    *,
    task_context_root: str | None = None,
    database_path: str | None = None,
    target_process_id: str | None = None,
    target_role: str | None = None,
    target_habit_mode: str | None = None,
) -> dict[str, Any]:
    target_habit_mode_value = _db_habit_mode_or_none(target_habit_mode)
    _root, database = database_for_task_context(task_context_root, database_path)
    timestamp = now_iso()
    with connection(database, init=True) as conn:
        with immediate_transaction(conn):
            conn.execute(
                """
                UPDATE task_queue
                SET target_process_id=?, target_role=?, target_habit_mode=?, updated_at=?
                WHERE queue_id=?
                """,
                (target_process_id, target_role, target_habit_mode_value, timestamp, queue_id),
            )
            add_event_tx(conn, "task_assigned_metadata", queue_id=queue_id, body={"target_process_id": target_process_id, "target_role": target_role})
    return get_task(queue_id, task_context_root=task_context_root, database_path=database_path)


def list_results(*, task_context_root: str | None = None, database_path: str | None = None) -> dict[str, Any]:
    _root, database = database_for_task_context(task_context_root, database_path)
    with connection(database, init=True) as conn:
        rows = conn.execute("SELECT * FROM task_results ORDER BY completed_at DESC, result_id").fetchall()
    return {"status": "ok", "results": rows_list(rows), "database": str(database)}


def get_result(result_id: str, *, task_context_root: str | None = None, database_path: str | None = None) -> dict[str, Any]:
    _root, database = database_for_task_context(task_context_root, database_path)
    with connection(database, init=True) as conn:
        row = row_dict(conn.execute("SELECT * FROM task_results WHERE result_id=?", (result_id,)).fetchone())
    if row is None:
        raise ValueError(f"unknown result_id: {result_id}")
    return {"status": "ok", "result": row}


def get_task_result(queue_id: str, *, task_context_root: str | None = None, database_path: str | None = None) -> dict[str, Any]:
    _root, database = database_for_task_context(task_context_root, database_path)
    with connection(database, init=True) as conn:
        row = row_dict(conn.execute("SELECT * FROM task_results WHERE queue_id=? ORDER BY completed_at DESC LIMIT 1", (queue_id,)).fetchone())
    if row is None:
        raise ValueError(f"no result for queue_id: {queue_id}")
    return {"status": "ok", "result": row}


def get_process_env(process_id: str, *, task_context_root: str | None = None, database_path: str | None = None) -> dict[str, Any]:
    _root, database = database_for_task_context(task_context_root, database_path)
    with connection(database, init=True) as conn:
        rows = conn.execute(
            "SELECT * FROM process_env_snapshots WHERE process_id=? ORDER BY created_at DESC",
            (process_id,),
        ).fetchall()
    return {"status": "ok", "env_snapshots": rows_list(rows)}


def list_events(*, task_context_root: str | None = None, database_path: str | None = None, since_id: int = 0) -> dict[str, Any]:
    _root, database = database_for_task_context(task_context_root, database_path)
    with connection(database, init=True) as conn:
        rows = conn.execute("SELECT * FROM runtime_events WHERE event_id > ? ORDER BY event_id", (int(since_id),)).fetchall()
    return {"status": "ok", "events": rows_list(rows), "database": str(database)}


def create_habit_run(
    *,
    task_context_root: str | None = None,
    database_path: str | None = None,
    process_id: str,
    mode: str,
    agent_floor: int | None = None,
    task_no: str | None = None,
    run_id: str | None = None,
    status: str = "activating",
    agent_spawn_status: str = "pending",
    spawned_agent_count: int = 0,
    target_agents: int | None = None,
    task_agent_ceiling: int | None = None,
    adaptive_concurrency: bool = True,
    concurrency_plan: dict[str, Any] | None = None,
    concurrency_state: dict[str, Any] | None = None,
    real_parallel_required: bool = False,
) -> dict[str, Any]:
    canonical_mode = _canonical_habit_mode(mode)
    db_mode = _db_habit_mode(mode)
    if int(spawned_agent_count or 0) != 0:
        raise ValueError("spawned_agent_count is derived from habit_agents rows; use add-habit-agent")
    if str(agent_spawn_status or "pending").strip() not in {"", "pending"}:
        raise ValueError("agent_spawn_status is derived from canonical habit_agents evidence")
    required = bool(real_parallel_required)
    legacy_observations = {
        key: value
        for key, value in {
            "requested_agent_floor": agent_floor,
            "requested_target_agents": target_agents,
            "requested_task_agent_ceiling": task_agent_ceiling,
            "requested_adaptive_concurrency": bool(adaptive_concurrency),
        }.items()
        if value is not None
    }
    computed_plan = {
        "schema": "codexmgr.strong_model_delegation.v1",
        "habit_mode": canonical_mode,
        "real_parallel_required": required,
        "delegation_mode": "parallel_independent" if required else "single_agent_fallback",
        "delegation_status": "blocked" if required else "allowed",
        "single_agent_fallback": not required,
        "legacy_scheduling_fields": "compatibility_only_not_admission_or_completion",
        "agent_floor": 0,
        "baseline_target_agent_count": 0,
        "desired_target_agent_count": 0,
        "effective_target_agent_count": 0,
        "task_agent_ceiling": None,
        "adaptive_concurrency_enabled": False,
        "adaptive_concurrency_status": "retired",
        "target_attainment": "not_applicable",
    }
    if legacy_observations:
        computed_plan["legacy_caller_observations"] = legacy_observations
    computed_plan = _attach_caller_concurrency_observations(computed_plan, concurrency_plan)
    state = concurrency_state or {}
    scan_metadata({"concurrency_plan": computed_plan, "concurrency_state": state})
    _root, database = database_for_task_context(task_context_root, database_path)
    timestamp = now_iso()
    habit_run_id = make_id("habit")
    with connection(database, init=True) as conn:
        with immediate_transaction(conn):
            ensure_adaptive_schema_tx(conn)
            conn.execute(
                """
                INSERT INTO habit_runs(
                    habit_run_id, process_id, task_no, run_id, mode, status, agent_floor,
                    baseline_target_agent_count, desired_target_agent_count, effective_target_agent_count,
                    task_agent_ceiling, adaptive_concurrency_enabled, concurrency_plan_json, concurrency_state_json,
                    current_active_agent_count, peak_active_agent_count, spawned_agent_count, agent_spawn_status,
                    started_at, created_at, updated_at,
                    real_parallel_required, delegation_mode, delegation_status
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    habit_run_id,
                    process_id,
                    task_no,
                    run_id,
                    db_mode,
                    status,
                    0,
                    0,
                    0,
                    0,
                    None,
                    0,
                    json_dumps(computed_plan),
                    json_dumps(state),
                    0,
                    0,
                    0,
                    "blocked" if required else "single_agent_fallback",
                    timestamp,
                    timestamp,
                    timestamp,
                    1 if required else 0,
                    computed_plan["delegation_mode"],
                    computed_plan["delegation_status"],
                ),
            )
            event_body = {
                "habit_run_id": habit_run_id,
                "mode": db_mode,
                "canonical_mode": canonical_mode,
                "agent_floor": 0,
                "baseline_target_agent_count": 0,
                "desired_target_agent_count": 0,
                "effective_target_agent_count": 0,
                "task_agent_ceiling": None,
                "delegation_mode": computed_plan["delegation_mode"],
                "delegation_status": computed_plan["delegation_status"],
                "target_attainment": computed_plan.get("target_attainment"),
            }
            add_event_tx(conn, "habit_run_created", process_id=process_id, task_no=task_no, run_id=run_id, body=event_body)
            add_event_tx(conn, "habit_delegation_policy_created", process_id=process_id, task_no=task_no, run_id=run_id, body=event_body)
    return {
        "status": "ok",
        "habit_run_id": habit_run_id,
        "mode": db_mode,
        **_habit_identity(db_mode, plan=computed_plan),
        "agent_floor": 0,
        "baseline_target_agent_count": 0,
        "desired_target_agent_count": 0,
        "effective_target_agent_count": 0,
        "task_agent_ceiling": None,
        "adaptive_concurrency_enabled": False,
        "real_parallel_required": required,
        "delegation_mode": computed_plan["delegation_mode"],
        "delegation_status": computed_plan["delegation_status"],
        "concurrency_plan": computed_plan,
    }


def _refresh_habit_run_agent_summary_tx(conn: Any, habit_run_id: str, timestamp: str) -> dict[str, Any]:
    ensure_adaptive_schema_tx(conn)
    run = conn.execute("SELECT * FROM habit_runs WHERE habit_run_id=?", (habit_run_id,)).fetchone()
    if run is None:
        raise ValueError(f"unknown habit_run_id: {habit_run_id}")
    previous_active_count = int(run["current_active_agent_count"] or 0)
    rows = _habit_agent_rows_tx(conn, habit_run_id)
    total_spawned_count = len(rows)
    active_count = len([row for row in rows if row["status"] in ACTIVE_AGENT_STATUSES])
    blocked_count = len([row for row in rows if row["status"] in {"blocked", "failed"}])
    evidence_ready_count = int(
        conn.execute(
            """
            SELECT COUNT(*) FROM habit_agents
            WHERE habit_run_id=?
              AND (
                NULLIF(TRIM(COALESCE(runtime_agent_id, '')), '') IS NOT NULL
                OR NULLIF(TRIM(COALESCE(spawn_call_id, '')), '') IS NOT NULL
              )
              AND NULLIF(TRIM(COALESCE(work_unit_id, '')), '') IS NOT NULL
              AND NULLIF(TRIM(COALESCE(scope, '')), '') IS NOT NULL
              AND NULLIF(TRIM(COALESCE(scope_key, '')), '') IS NOT NULL
              AND NULLIF(TRIM(COALESCE(one_line_result, '')), '') IS NOT NULL
            """,
            (habit_run_id,),
        ).fetchone()[0]
    )
    count_floor_status = "not_applicable"
    gate = _delegation_evidence_from_rows(run, rows)
    evidence_gate_status = gate.get("evidence_status", "blocked")
    if blocked_count:
        agent_spawn_status = "partial"
    elif gate["delegation_status"] == "blocked":
        agent_spawn_status = "blocked"
    elif gate["single_agent_fallback"]:
        agent_spawn_status = "single_agent_fallback"
    elif evidence_gate_status == "satisfied":
        agent_spawn_status = "satisfied"
    else:
        agent_spawn_status = "pending"
    previous_peak = int(run["peak_active_agent_count"] or 0)
    peak_count = max(previous_peak, active_count)
    scale_up_events = int(run["scale_up_event_count"] or 0)
    scale_down_events = int(run["scale_down_event_count"] or 0)
    if active_count > previous_active_count:
        scale_up_events += 1
        add_event_tx(
            conn,
            "habit_concurrency_scaled_up",
            process_id=run["process_id"],
            task_no=run["task_no"],
            run_id=run["run_id"],
            body={
                "habit_run_id": habit_run_id,
                "previous_active_agent_count": previous_active_count,
                "current_active_agent_count": active_count,
                "delegation_mode": gate["delegation_mode"],
            },
        )
    elif active_count < previous_active_count:
        scale_down_events += 1
        add_event_tx(
            conn,
            "habit_concurrency_scaled_down",
            process_id=run["process_id"],
            task_no=run["task_no"],
            run_id=run["run_id"],
            body={
                "habit_run_id": habit_run_id,
                "previous_active_agent_count": previous_active_count,
                "current_active_agent_count": active_count,
                "delegation_mode": gate["delegation_mode"],
            },
        )
    conn.execute(
        """
        UPDATE habit_runs
        SET spawned_agent_count=?, current_active_agent_count=?, agent_spawn_status=?, peak_active_agent_count=?,
            scale_up_event_count=?, scale_down_event_count=?, count_floor_status=?, evidence_gate_status=?,
            delegation_mode=?, delegation_status=?, updated_at=?
        WHERE habit_run_id=?
        """,
        (
            total_spawned_count,
            active_count,
            agent_spawn_status,
            peak_count,
            scale_up_events,
            scale_down_events,
            count_floor_status,
            evidence_gate_status,
            gate["delegation_mode"],
            gate["delegation_status"],
            timestamp,
            habit_run_id,
        ),
    )
    return {
        "spawned_agent_count": total_spawned_count,
        "evidence_ready_agent_count": evidence_ready_count,
        "count_floor_status": count_floor_status,
        "evidence_gate_status": evidence_gate_status,
        "current_active_agent_count": active_count,
        "agent_spawn_status": agent_spawn_status,
        "peak_active_agent_count": peak_count,
        "scale_up_event_count": scale_up_events,
        "scale_down_event_count": scale_down_events,
        "agent_evidence_count": gate.get("agent_evidence_count", total_spawned_count),
        "agent_evidence_problems": gate.get("agent_evidence_problems", []),
        "assignment_identity_count": gate.get("assignment_identity_count", 0),
        "runtime_identity_count": gate.get("runtime_identity_count", 0),
        "qualifying_parallel_pairs": gate.get("qualifying_parallel_pairs", []),
        "duplicate_runtime_ids": gate.get("duplicate_runtime_ids", []),
        "duplicate_assignment_ids": gate.get("duplicate_assignment_ids", []),
        "duplicate_work_unit_ids": gate.get("duplicate_work_unit_ids", []),
        "delegation_mode": gate["delegation_mode"],
        "delegation_status": gate["delegation_status"],
        "single_agent_fallback": gate["single_agent_fallback"],
    }


def add_habit_agent(
    *,
    task_context_root: str | None = None,
    database_path: str | None = None,
    habit_run_id: str,
    role: str,
    process_id: str | None = None,
    runtime_agent_id: str | None = None,
    spawn_call_id: str | None = None,
    assignment_id: str | None = None,
    work_unit_id: str | None = None,
    owned_paths: list[Any] | None = None,
    dependencies: list[Any] | None = None,
    acceptance: list[Any] | None = None,
    integration_owner: str | None = None,
    result_reference: str | None = None,
    scope: str | None = None,
    scope_key: str | None = None,
    parallel_group: str | None = None,
    resource_class: str | None = None,
    candidate_id: str | None = None,
    worktree_id: str | None = None,
    dedupe_key: str | None = None,
    status: str = "spawned",
    one_line_result: str | None = None,
    evidence: dict[str, Any] | None = None,
    assignment_capability: object | None = None,
) -> dict[str, Any]:
    resource_class_value = _normalize_resource_class(resource_class)
    if resource_class_value == "write_candidate" and not str(worktree_id or "").strip():
        raise ValueError("write_candidate habit agent metadata requires worktree_id")
    runtime_identity = _runtime_agent_identity({"runtime_agent_id": runtime_agent_id, "spawn_call_id": spawn_call_id})
    metadata = {
        "evidence": _sanitize_host_evidence(evidence),
        "role": role,
        "runtime_agent_id": runtime_agent_id,
        "spawn_call_id": spawn_call_id,
        "assignment_id": assignment_id,
        "status": status,
        "one_line_result": one_line_result,
        "work_unit_id": work_unit_id,
        "owned_paths": owned_paths or [],
        "dependencies": dependencies or [],
        "acceptance": acceptance or [],
        "integration_owner": integration_owner,
        "result_reference": result_reference,
        "scope": scope,
        "scope_key": scope_key,
        "parallel_group": parallel_group,
        "resource_class": resource_class_value,
        "candidate_id": candidate_id,
        "worktree_id": worktree_id,
        "dedupe_key": dedupe_key,
    }
    if owned_paths is not None and (
        not isinstance(owned_paths, list)
        or not all(isinstance(item, str) and item.strip() for item in owned_paths)
    ):
        raise ValueError("owned_paths must be a list of non-empty strings")
    scan_metadata(metadata)
    _root, database = database_for_task_context(task_context_root, database_path)
    timestamp = _now_precise_iso()
    habit_agent_id = make_id("agent")
    caller_evidence = _sanitize_host_evidence(evidence)
    with connection(database, init=True) as conn:
        with immediate_transaction(conn):
            ensure_adaptive_schema_tx(conn)
            run = conn.execute("SELECT * FROM habit_runs WHERE habit_run_id=?", (habit_run_id,)).fetchone()
            if run is None:
                raise ValueError(f"unknown habit_run_id: {habit_run_id}")
            if run["ended_at"]:
                raise ValueError(f"habit_run is already completed: {habit_run_id}")
            if runtime_identity:
                for existing in conn.execute(
                    f"""
                    SELECT runtime_agent_id, spawn_call_id FROM habit_agents
                    WHERE habit_run_id=? AND status IN ({",".join("?" for _ in ACTIVE_AGENT_STATUSES)})
                    """,
                    (habit_run_id, *sorted(ACTIVE_AGENT_STATUSES)),
                ).fetchall():
                    if _runtime_agent_identity(existing) == runtime_identity:
                        raise ValueError(
                            f"runtime_agent_id or spawn_call_id already has an inflight assignment: {runtime_identity}"
                        )
            if work_unit_id:
                duplicate = conn.execute(
                    "SELECT habit_agent_id FROM habit_agents WHERE habit_run_id=? AND work_unit_id=? LIMIT 1",
                    (habit_run_id, work_unit_id),
                ).fetchone()
                if duplicate is not None:
                    raise ValueError(f"duplicate work_unit_id for active habit run: {work_unit_id}")
            if scope_key:
                active_duplicate = conn.execute(
                    f"""
                    SELECT habit_agent_id FROM habit_agents
                    WHERE habit_run_id=? AND scope_key=? AND status IN ({",".join("?" for _ in ACTIVE_AGENT_STATUSES)})
                    LIMIT 1
                    """,
                    (habit_run_id, scope_key, *sorted(ACTIVE_AGENT_STATUSES)),
                ).fetchone()
                if active_duplicate is not None:
                    raise ValueError(f"duplicate active scope_key for habit run: {scope_key}")
            if resource_class_value == "write_candidate":
                write_conflicts = conn.execute(
                    f"""
                    SELECT habit_agent_id, worktree_id, scope, scope_key FROM habit_agents
                    WHERE habit_run_id=? AND resource_class='write_candidate'
                      AND status IN ({",".join("?" for _ in WRITE_CONFLICT_AGENT_STATUSES)})
                    """,
                    (habit_run_id, *sorted(WRITE_CONFLICT_AGENT_STATUSES)),
                ).fetchall()
                new_worktree_id = str(worktree_id or "").strip()
                new_paths = _scope_paths(scope, scope_key)
                for conflict in write_conflicts:
                    existing_worktree_id = str(conflict["worktree_id"] or "").strip()
                    if new_worktree_id and existing_worktree_id == new_worktree_id:
                        raise ValueError(f"same worktree writer is already active: {new_worktree_id}")
                    for new_path in new_paths:
                        for existing_path in _scope_paths(conflict["scope"], conflict["scope_key"]):
                            if _paths_obviously_overlap(new_path, existing_path):
                                raise ValueError(f"overlapping write scope is already active: {new_path}")
            assignment_record = None
            if assignment_capability is not None:
                assignment_record = consume_assignment_capability(
                    assignment_capability,
                    habit_run_id=habit_run_id,
                    assignment_id=str(assignment_id or ""),
                    work_unit_id=str(work_unit_id or ""),
                    runtime_agent_id=runtime_agent_id,
                    spawn_call_id=spawn_call_id,
                    owned_paths=owned_paths or _scope_paths(scope, scope_key),
                    dependencies=dependencies or [],
                )
                timestamp = str(assignment_record["started_at"])
            stored_evidence = {
                **caller_evidence,
                "host_assignment_verified": assignment_record is not None,
                "host_assignment": assignment_record,
                "host_result_verified": False,
                "host_result": None,
            }
            conn.execute(
                """
                INSERT INTO habit_agents(
                    habit_agent_id, habit_run_id, process_id, runtime_agent_id, spawn_call_id,
                    assignment_id, work_unit_id, owned_paths_json, dependencies_json, acceptance_json,
                    integration_owner, result_reference,
                    scope, scope_key, parallel_group, resource_class, candidate_id, worktree_id, dedupe_key,
                    role, status, one_line_result, started_at, evidence_json, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    habit_agent_id,
                    habit_run_id,
                    process_id,
                    runtime_agent_id,
                    spawn_call_id,
                    assignment_id,
                    work_unit_id,
                    json_dumps(owned_paths or _scope_paths(scope, scope_key)),
                    json_dumps(dependencies or []),
                    json_dumps(acceptance or []),
                    integration_owner,
                    result_reference,
                    scope,
                    scope_key,
                    parallel_group,
                    resource_class_value,
                    candidate_id,
                    worktree_id,
                    dedupe_key,
                    role,
                    status,
                    one_line_result,
                    timestamp,
                    json_dumps(stored_evidence),
                    timestamp,
                    timestamp,
                ),
            )
            summary = _refresh_habit_run_agent_summary_tx(conn, habit_run_id, timestamp)
            add_event_tx(
                conn,
                "habit_agent_added",
                process_id=process_id,
                body={
                    "habit_run_id": habit_run_id,
                    "role": role,
                    "agent_status": status,
                    "work_unit_id": work_unit_id,
                    "scope_key": scope_key,
                    "resource_class": resource_class_value,
                    "candidate_id": candidate_id,
                    "worktree_id": worktree_id,
                },
            )
    return {
        "status": "ok",
        "habit_agent_id": habit_agent_id,
        "work_unit_id": work_unit_id,
        "scope_key": scope_key,
        "resource_class": resource_class_value,
        **summary,
    }


def complete_habit_agent(
    *,
    task_context_root: str | None = None,
    database_path: str | None = None,
    habit_agent_id: str,
    result_reference: str,
    one_line_result: str | None = None,
    evidence: dict[str, Any] | None = None,
    result_capability: object | None = None,
) -> dict[str, Any]:
    normalized_result_reference = str(result_reference or "").strip()
    if not normalized_result_reference:
        raise ValueError("complete_habit_agent requires result_reference")
    metadata = {
        "result_reference": normalized_result_reference,
        "one_line_result": one_line_result,
        "evidence": _sanitize_host_evidence(evidence),
    }
    scan_metadata(metadata)
    _root, database = database_for_task_context(task_context_root, database_path)
    timestamp = _now_precise_iso()
    with connection(database, init=True) as conn:
        with immediate_transaction(conn):
            ensure_adaptive_schema_tx(conn)
            row = conn.execute(
                "SELECT * FROM habit_agents WHERE habit_agent_id=?",
                (habit_agent_id,),
            ).fetchone()
            if row is None:
                raise ValueError(f"unknown habit_agent_id: {habit_agent_id}")
            if row["status"] not in {"running", "partial"}:
                raise ValueError(
                    "complete_habit_agent requires a running or partial assignment"
                )
            prior_evidence, assignment_record, _prior_result = _host_delegation_records(row)
            result_record = None
            if result_capability is not None:
                result_record = consume_result_capability(
                    result_capability,
                    habit_agent_id=habit_agent_id,
                    runtime_agent_id=row["runtime_agent_id"],
                    spawn_call_id=row["spawn_call_id"],
                    result_reference=normalized_result_reference,
                    status="completed",
                )
            stored_evidence = {
                **_sanitize_host_evidence(prior_evidence),
                **_sanitize_host_evidence(evidence),
                "host_assignment_verified": bool(prior_evidence.get("host_assignment_verified")),
                "host_assignment": assignment_record,
                "host_result_verified": result_record is not None,
                "host_result": result_record,
            }
            updated = conn.execute(
                """
                UPDATE habit_agents
                SET status='completed', result_reference=?, one_line_result=?,
                    evidence_json=?, ended_at=?, updated_at=?
                WHERE habit_agent_id=? AND status IN ('running', 'partial')
                """,
                (
                    normalized_result_reference,
                    one_line_result,
                    json_dumps(stored_evidence),
                    timestamp,
                    timestamp,
                    habit_agent_id,
                ),
            )
            if updated.rowcount != 1:
                raise ValueError(f"habit agent transition failed: {habit_agent_id}")
            summary = _refresh_habit_run_agent_summary_tx(
                conn, row["habit_run_id"], timestamp
            )
            add_event_tx(
                conn,
                "habit_agent_completed",
                process_id=row["process_id"],
                body={
                    "habit_run_id": row["habit_run_id"],
                    "habit_agent_id": habit_agent_id,
                    "result_reference": normalized_result_reference,
                },
            )
    return {"status": "ok", "habit_agent_id": habit_agent_id, **summary}


def update_habit_run(
    *,
    task_context_root: str | None = None,
    database_path: str | None = None,
    habit_run_id: str,
    status: str | None = None,
    agent_spawn_status: str | None = None,
    agent_cleanup_status: str | None = None,
    agent_inventory_status: str | None = None,
    inventory_source: str | None = None,
    current_run_agent_ids: list[Any] | None = None,
    stale_managed_agent_ids: list[Any] | None = None,
    remaining_current_run_agent_ids: list[Any] | None = None,
    cleanup_blockers: list[Any] | None = None,
    desired_target_agent_count: int | None = None,
    effective_target_agent_count: int | None = None,
    task_agent_ceiling: int | None = None,
    concurrency_plan: dict[str, Any] | None = None,
    concurrency_state: dict[str, Any] | None = None,
    real_parallel_required: bool | None = None,
) -> dict[str, Any]:
    metadata = {
        "current_run_agent_ids": current_run_agent_ids or [],
        "stale_managed_agent_ids": stale_managed_agent_ids or [],
        "remaining_current_run_agent_ids": remaining_current_run_agent_ids or [],
        "cleanup_blockers": cleanup_blockers or [],
        "concurrency_plan": concurrency_plan or {},
        "concurrency_state": concurrency_state or {},
    }
    scan_metadata(metadata)
    _root, database = database_for_task_context(task_context_root, database_path)
    timestamp = now_iso()
    updates: dict[str, Any] = {}
    if status is not None:
        updates["status"] = status
    if agent_spawn_status is not None:
        updates["agent_spawn_status"] = agent_spawn_status
    if agent_cleanup_status is not None:
        updates["agent_cleanup_status"] = agent_cleanup_status
    if agent_inventory_status is not None:
        updates["agent_inventory_status"] = agent_inventory_status
    if inventory_source is not None:
        updates["inventory_source"] = inventory_source
    if current_run_agent_ids is not None:
        updates["current_run_agent_ids_json"] = json_dumps(current_run_agent_ids)
    if stale_managed_agent_ids is not None:
        updates["stale_managed_agent_ids_json"] = json_dumps(stale_managed_agent_ids)
    if remaining_current_run_agent_ids is not None:
        updates["remaining_current_run_agent_ids_json"] = json_dumps(remaining_current_run_agent_ids)
    if cleanup_blockers is not None:
        updates["cleanup_blockers_json"] = json_dumps(cleanup_blockers)
    if effective_target_agent_count is not None:
        concurrency_plan = {
            **(concurrency_plan or {}),
            "requested_effective_target_agent_count": int(effective_target_agent_count),
        }
    if concurrency_state is not None:
        updates["concurrency_state_json"] = json_dumps(concurrency_state)
    with connection(database, init=True) as conn:
        with immediate_transaction(conn):
            ensure_adaptive_schema_tx(conn)
            run = conn.execute("SELECT * FROM habit_runs WHERE habit_run_id=?", (habit_run_id,)).fetchone()
            if run is None:
                raise ValueError(f"unknown habit_run_id: {habit_run_id}")
            plan_updated = (
                concurrency_plan is not None
                or desired_target_agent_count is not None
                or effective_target_agent_count is not None
                or task_agent_ceiling is not None
                or real_parallel_required is not None
            )
            stored_plan: dict[str, Any] | None = None
            if plan_updated:
                stored_plan, canonical_fields = _canonical_plan_for_run(
                    run=run,
                    desired_target_agent_count=desired_target_agent_count,
                    task_agent_ceiling=task_agent_ceiling,
                    concurrency_plan=concurrency_plan,
                    real_parallel_required=real_parallel_required,
                )
                updates.update(canonical_fields)
                updates["concurrency_plan_json"] = json_dumps(stored_plan)
            if not updates:
                raise ValueError("no habit run fields to update")
            assignments = ", ".join(f"{key}=?" for key in updates)
            updated = conn.execute(
                f"UPDATE habit_runs SET {assignments}, updated_at=? WHERE habit_run_id=?",
                [*updates.values(), timestamp, habit_run_id],
            )
            if updated.rowcount != 1:
                raise ValueError(f"unknown habit_run_id: {habit_run_id}")
            _refresh_habit_run_agent_summary_tx(conn, habit_run_id, timestamp)
            run = conn.execute("SELECT * FROM habit_runs WHERE habit_run_id=?", (habit_run_id,)).fetchone()
            add_event_tx(conn, "habit_run_updated", process_id=run["process_id"], task_no=run["task_no"], run_id=run["run_id"], body={"habit_run_id": habit_run_id, "fields": sorted(updates)})
            if stored_plan is not None:
                add_event_tx(
                    conn,
                    "habit_delegation_policy_updated",
                    process_id=run["process_id"],
                    task_no=run["task_no"],
                    run_id=run["run_id"],
                    body={
                        "habit_run_id": habit_run_id,
                        "delegation_mode": stored_plan.get("delegation_mode"),
                        "delegation_status": stored_plan.get("delegation_status"),
                        "target_attainment": stored_plan.get("target_attainment"),
                        "desired_target_agent_count": stored_plan.get("desired_target_agent_count"),
                        "effective_target_agent_count": stored_plan.get("effective_target_agent_count"),
                    },
                )
    return {"status": "ok", "habit_run_id": habit_run_id}


def complete_habit_run(
    *,
    task_context_root: str | None = None,
    database_path: str | None = None,
    habit_run_id: str,
    status: str = "completed",
) -> dict[str, Any]:
    _root, database = database_for_task_context(task_context_root, database_path)
    timestamp = _now_precise_iso()
    with connection(database, init=True) as conn:
        with immediate_transaction(conn):
            ensure_adaptive_schema_tx(conn)
            before_cleanup = _refresh_habit_run_agent_summary_tx(conn, habit_run_id, timestamp)
            run = conn.execute("SELECT * FROM habit_runs WHERE habit_run_id=?", (habit_run_id,)).fetchone()
            if run is None:
                raise ValueError(f"unknown habit_run_id: {habit_run_id}")
            rows = _habit_agent_rows_tx(conn, habit_run_id)
            active_agent_ids, missing_identity_agent_ids = _active_habit_agent_runtime_ids(rows)
            cleanup_gate = _completion_cleanup_gate(run, active_agent_ids, missing_identity_agent_ids)
            requested_status = str(status or "").strip() or "completed"
            missing_worker_results = [
                str(row["habit_agent_id"])
                for row in rows
                if row["status"] in ACTIVE_AGENT_STATUSES
                and not str(row["result_reference"] or "").strip()
            ]
            if requested_status in COMPLETION_HABIT_RUN_STATUSES and missing_worker_results:
                cleanup_gate = dict(cleanup_gate)
                cleanup_gate["completion_allowed"] = False
                cleanup_gate["cleanup_blockers"] = list(cleanup_gate["cleanup_blockers"]) + [
                    f"worker result evidence missing: {missing_worker_results}"
                ]
            if requested_status in COMPLETION_HABIT_RUN_STATUSES and not cleanup_gate["completion_allowed"]:
                conn.execute(
                    "UPDATE habit_runs SET status=?, updated_at=? WHERE habit_run_id=?",
                    ("cleanup_required", timestamp, habit_run_id),
                )
                add_event_tx(
                    conn,
                    "habit_run_cleanup_required",
                    process_id=run["process_id"],
                    task_no=run["task_no"],
                    run_id=run["run_id"],
                    body={
                        "habit_run_id": habit_run_id,
                        "requested_status": requested_status,
                        "cleanup_blockers": cleanup_gate["cleanup_blockers"],
                        "active_agent_runtime_ids": cleanup_gate["active_agent_runtime_ids"],
                    },
                )
                return {
                    "status": "ok",
                    "habit_run_id": habit_run_id,
                    "habit_run_status": "cleanup_required",
                    "completion_status": "cleanup_required",
                    "cleanup_required": True,
                    "ended_at": None,
                    "peak_agent_count": run["peak_active_agent_count"],
                    "total_spawned_agent_count": run["spawned_agent_count"],
                    "closed_agent_count": 0,
                    "remaining_agent_count": before_cleanup.get("current_active_agent_count", 0),
                    "cleanup_status": cleanup_gate["agent_cleanup_status"],
                    "cleanup_blockers": cleanup_gate["cleanup_blockers"],
                    "current_run_agent_ids": cleanup_gate["current_run_agent_ids"],
                    "remaining_current_run_agent_ids": cleanup_gate["remaining_current_run_agent_ids"],
                    "scale_up_event_count": run["scale_up_event_count"],
                    "scale_down_event_count": run["scale_down_event_count"],
                }
            closed_agent_count = 0
            if requested_status in COMPLETION_HABIT_RUN_STATUSES:
                closed = conn.execute(
                    f"""
                    UPDATE habit_agents
                    SET status=CASE
                        WHEN status IN ('running', 'partial') THEN 'completed'
                        ELSE 'closed'
                    END,
                        ended_at=?,
                        updated_at=?
                    WHERE habit_run_id=? AND status IN ({",".join("?" for _ in ACTIVE_AGENT_STATUSES)})
                    """,
                    (timestamp, timestamp, habit_run_id, *sorted(ACTIVE_AGENT_STATUSES)),
                )
                closed_agent_count = int(closed.rowcount if closed.rowcount is not None else 0)
            after_cleanup = _refresh_habit_run_agent_summary_tx(conn, habit_run_id, timestamp)
            refreshed_run = conn.execute("SELECT * FROM habit_runs WHERE habit_run_id=?", (habit_run_id,)).fetchone()
            refreshed_rows = _habit_agent_rows_tx(conn, habit_run_id)
            post_delegation_gate = _delegation_evidence_from_rows(refreshed_run, refreshed_rows)
            if requested_status in COMPLETION_HABIT_RUN_STATUSES and post_delegation_gate["delegation_status"] == "blocked":
                requested_status = "cleanup_required"
            updated = conn.execute(
                "UPDATE habit_runs SET status=?, ended_at=?, updated_at=? WHERE habit_run_id=?",
                (requested_status, timestamp, timestamp, habit_run_id),
            )
            if updated.rowcount != 1:
                raise ValueError(f"unknown habit_run_id: {habit_run_id}")
            run = conn.execute("SELECT * FROM habit_runs WHERE habit_run_id=?", (habit_run_id,)).fetchone()
            add_event_tx(conn, "habit_run_completed", process_id=run["process_id"], task_no=run["task_no"], run_id=run["run_id"], body={"habit_run_id": habit_run_id, "status": requested_status})
            result = row_dict(run) or {}
    return {
        "status": "ok",
        "habit_run_id": habit_run_id,
        "habit_run_status": requested_status,
        "completion_status": requested_status,
        "cleanup_required": False,
        "ended_at": timestamp,
        "peak_agent_count": result.get("peak_active_agent_count"),
        "total_spawned_agent_count": result.get("spawned_agent_count"),
        "closed_agent_count": closed_agent_count,
        "remaining_agent_count": after_cleanup.get("current_active_agent_count", before_cleanup.get("current_active_agent_count", 0)),
        "cleanup_status": result.get("agent_cleanup_status"),
        "scale_up_event_count": result.get("scale_up_event_count"),
        "scale_down_event_count": result.get("scale_down_event_count"),
    }


def list_habit_runs(
    *,
    task_context_root: str | None = None,
    database_path: str | None = None,
    process_id: str | None = None,
    task_no: str | None = None,
) -> dict[str, Any]:
    _root, database = database_for_task_context(task_context_root, database_path)
    clauses: list[str] = []
    params: list[Any] = []
    if process_id:
        clauses.append("process_id=?")
        params.append(process_id)
    if task_no:
        clauses.append("task_no=?")
        params.append(task_no)
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    with connection(database, init=True) as conn:
        with immediate_transaction(conn):
            ensure_adaptive_schema_tx(conn)
        rows = conn.execute(f"SELECT * FROM habit_runs{where} ORDER BY started_at DESC", params).fetchall()
    return {"status": "ok", "habit_runs": [_decorate_habit_run_row(row) for row in rows_list(rows)], "database": str(database)}


def list_habit_agents(
    *,
    task_context_root: str | None = None,
    database_path: str | None = None,
    habit_run_id: str | None = None,
    process_id: str | None = None,
) -> dict[str, Any]:
    _root, database = database_for_task_context(task_context_root, database_path)
    clauses: list[str] = []
    params: list[Any] = []
    if habit_run_id:
        clauses.append("habit_run_id=?")
        params.append(habit_run_id)
    if process_id:
        clauses.append("process_id=?")
        params.append(process_id)
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    with connection(database, init=True) as conn:
        with immediate_transaction(conn):
            ensure_adaptive_schema_tx(conn)
        rows = conn.execute(f"SELECT * FROM habit_agents{where} ORDER BY created_at, habit_agent_id", params).fetchall()
    return {"status": "ok", "habit_agents": rows_list(rows), "database": str(database)}


def list_progress(*, task_context_root: str | None = None, database_path: str | None = None, process_id: str | None = None, queue_id: str | None = None) -> dict[str, Any]:
    _root, database = database_for_task_context(task_context_root, database_path)
    clauses: list[str] = []
    params: list[Any] = []
    if process_id:
        clauses.append("process_id=?")
        params.append(process_id)
    if queue_id:
        clauses.append("queue_id=?")
        params.append(queue_id)
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    with connection(database, init=True) as conn:
        rows = conn.execute(f"SELECT * FROM task_progress_events{where} ORDER BY created_at, progress_id", params).fetchall()
    return {"status": "ok", "progress_events": rows_list(rows)}


def add_control_command(
    *,
    task_context_root: str | None = None,
    database_path: str | None = None,
    command_type: str,
    command: dict[str, Any] | None = None,
    target_process_id: str | None = None,
    target_role: str | None = None,
    created_by: str = "codexmgr",
) -> dict[str, Any]:
    validate_control_command_type(command_type)
    scan_metadata(command or {})
    _root, database = database_for_task_context(task_context_root, database_path)
    timestamp = now_iso()
    command_id = make_id("cmd")
    with connection(database, init=True) as conn:
        with immediate_transaction(conn):
            conn.execute(
                """
                INSERT INTO process_control_commands(
                    command_id, target_process_id, target_role, command_type, command_json,
                    created_by, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (command_id, target_process_id, target_role, command_type, json_dumps(command or {}), created_by, timestamp, timestamp),
            )
            add_event_tx(conn, "control_command_queued", process_id=target_process_id, body={"command_type": command_type, "target_role": target_role})
    return {"status": "ok", "command_id": command_id}


def list_commands(
    *,
    task_context_root: str | None = None,
    database_path: str | None = None,
    process_id: str | None = None,
) -> dict[str, Any]:
    _root, database = database_for_task_context(task_context_root, database_path)
    with connection(database, init=True) as conn:
        if process_id:
            rows = conn.execute(
                """
                SELECT * FROM process_control_commands
                WHERE target_process_id=? OR target_process_id IS NULL
                ORDER BY created_at, command_id
                """,
                (process_id,),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM process_control_commands ORDER BY created_at, command_id").fetchall()
    return {"status": "ok", "commands": rows_list(rows)}


def poll_command(
    *,
    task_context_root: str | None = None,
    database_path: str | None = None,
    process_id: str,
    role: str | None = None,
) -> dict[str, Any]:
    _root, database = database_for_task_context(task_context_root, database_path)
    with connection(database, init=True) as conn:
        process = conn.execute("SELECT * FROM codex_processes WHERE process_id=?", (process_id,)).fetchone()
        if process is None:
            raise ValueError(f"unknown process_id: {process_id}")
        process_role = role or process["role"] or ""
        row = conn.execute(
            """
            SELECT *,
              CASE
                WHEN target_process_id = ? THEN 0
                WHEN (target_process_id IS NULL OR target_process_id = '') AND target_role = ? THEN 1
                WHEN (target_process_id IS NULL OR target_process_id = '') AND (target_role IS NULL OR target_role = '') THEN 2
                ELSE 9
              END AS target_rank
            FROM process_control_commands
            WHERE status='queued'
              AND (
                target_process_id = ?
                OR ((target_process_id IS NULL OR target_process_id = '') AND target_role = ?)
                OR ((target_process_id IS NULL OR target_process_id = '') AND (target_role IS NULL OR target_role = ''))
              )
            ORDER BY target_rank ASC, created_at ASC, command_id ASC
            LIMIT 1
            """,
            (process_id, process_role, process_id, process_role),
        ).fetchone()
    return {"status": "ok", "command": row_dict(row)}


def ack_command(
    *,
    task_context_root: str | None = None,
    database_path: str | None = None,
    process_id: str,
    command_id: str,
) -> dict[str, Any]:
    _root, database = database_for_task_context(task_context_root, database_path)
    timestamp = now_iso()
    with connection(database, init=True) as conn:
        with immediate_transaction(conn):
            process = conn.execute("SELECT * FROM codex_processes WHERE process_id=?", (process_id,)).fetchone()
            if process is None:
                raise ValueError(f"unknown process_id: {process_id}")
            command = conn.execute("SELECT * FROM process_control_commands WHERE command_id=?", (command_id,)).fetchone()
            if command is None:
                raise ValueError(f"unknown command_id: {command_id}")
            if command["status"] != "queued":
                raise ValueError(f"command is not queued: {command['status']}")
            if not _command_matches_process(command, process):
                raise ValueError(f"command does not target process_id: {process_id}")
            conn.execute(
                """
                UPDATE process_control_commands
                SET status='acked', acked_by_process_id=?, acked_at=?, updated_at=?
                WHERE command_id=? AND status='queued'
                """,
                (process_id, timestamp, timestamp, command_id),
            )
            add_event_tx(conn, "control_command_acked", process_id=process_id, body={"command_id": command_id, "command_type": command["command_type"]})
    return {"status": "ok", "command_id": command_id, "command_status": "acked"}


def complete_command(
    *,
    task_context_root: str | None = None,
    database_path: str | None = None,
    process_id: str,
    command_id: str,
    result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    scan_metadata(result or {})
    _root, database = database_for_task_context(task_context_root, database_path)
    timestamp = now_iso()
    with connection(database, init=True) as conn:
        with immediate_transaction(conn):
            command = conn.execute("SELECT * FROM process_control_commands WHERE command_id=?", (command_id,)).fetchone()
            if command is None:
                raise ValueError(f"unknown command_id: {command_id}")
            if command["status"] != "acked" or command["acked_by_process_id"] != process_id:
                raise ValueError("command must be acked by this process before complete")
            conn.execute(
                """
                UPDATE process_control_commands
                SET status='done', completed_at=?, result_json=?, updated_at=?
                WHERE command_id=? AND status='acked' AND acked_by_process_id=?
                """,
                (timestamp, json_dumps(result or {}), timestamp, command_id, process_id),
            )
            add_event_tx(conn, "control_command_completed", process_id=process_id, body={"command_id": command_id, "command_type": command["command_type"]})
    return {"status": "ok", "command_id": command_id, "command_status": "done"}


def fail_command(
    *,
    task_context_root: str | None = None,
    database_path: str | None = None,
    process_id: str,
    command_id: str,
    result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    scan_metadata(result or {})
    _root, database = database_for_task_context(task_context_root, database_path)
    timestamp = now_iso()
    with connection(database, init=True) as conn:
        with immediate_transaction(conn):
            process = conn.execute("SELECT * FROM codex_processes WHERE process_id=?", (process_id,)).fetchone()
            if process is None:
                raise ValueError(f"unknown process_id: {process_id}")
            command = conn.execute("SELECT * FROM process_control_commands WHERE command_id=?", (command_id,)).fetchone()
            if command is None:
                raise ValueError(f"unknown command_id: {command_id}")
            if command["status"] == "acked" and command["acked_by_process_id"] != process_id:
                raise ValueError("command was acked by another process")
            if command["status"] == "queued" and not _command_matches_process(command, process):
                raise ValueError(f"command does not target process_id: {process_id}")
            if command["status"] not in {"queued", "acked"}:
                raise ValueError(f"command cannot fail from status: {command['status']}")
            conn.execute(
                """
                UPDATE process_control_commands
                SET status='blocked',
                    acked_by_process_id=COALESCE(acked_by_process_id, ?),
                    acked_at=COALESCE(acked_at, ?),
                    completed_at=?,
                    result_json=?,
                    updated_at=?
                WHERE command_id=? AND status IN ('queued', 'acked')
                """,
                (process_id, timestamp, timestamp, json_dumps(result or {}), timestamp, command_id),
            )
            add_event_tx(conn, "control_command_failed", process_id=process_id, body={"command_id": command_id, "command_type": command["command_type"]})
    return {"status": "ok", "command_id": command_id, "command_status": "blocked"}


def cancel_command(
    *,
    task_context_root: str | None = None,
    database_path: str | None = None,
    command_id: str,
) -> dict[str, Any]:
    _root, database = database_for_task_context(task_context_root, database_path)
    timestamp = now_iso()
    with connection(database, init=True) as conn:
        with immediate_transaction(conn):
            conn.execute(
                "UPDATE process_control_commands SET status='cancelled', completed_at=?, updated_at=? WHERE command_id=? AND status='queued'",
                (timestamp, timestamp, command_id),
            )
    return {"status": "ok", "command_id": command_id}


def settings_summary(settings: ManagerSettings) -> dict[str, Any]:
    pragmas = database_pragmas(task_context_root=str(settings.task_context_root), database_path=str(settings.database_path))
    return {
        "status": "ok",
        "settings": {
            **settings.as_dict(),
            "wal_status": pragmas["journal_mode"],
            "busy_timeout": pragmas["busy_timeout"],
            "foreign_keys": pragmas["foreign_keys"],
        },
    }
