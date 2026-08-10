#!/usr/bin/env python3
"""Pure helpers for Direct temporary-delegation activation evidence.

This module validates and aggregates observations supplied by a Host.  It does
not spawn workers, schedule work, execute commands, or persist task state.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
import posixpath
from typing import Any


HOST_DELEGATION_STATES = frozenset({"available", "unavailable", "unknown"})
DISCOVERY_OPERATIONS = frozenset(
    {"repo_inventory", "full_repo_search", "graph_query", "git_status", "git_diff"}
)
ASSIGNMENT_FIELDS = (
    "goal",
    "scope_kernel_digest",
    "read_scope",
    "write_scope",
    "relevant_nodes",
    "relevant_files",
    "output_contract",
)
FORBIDDEN_CONTEXT_FIELDS = frozenset(
    {"complete_graph", "complete_logs", "full_repo_summary", "full_task_history"}
)


class ActivationContractError(ValueError):
    """An observed activation record does not satisfy the lightweight contract."""


def project_host_delegation(value: bool | str | Mapping[str, Any] | None) -> dict[str, Any]:
    """Project an actual Host observation to available/unavailable/unknown.

    A caller may supply the historical bool, a canonical state, or an adapter
    observation containing either ``status`` or ``available``.  Absence remains
    unknown; policy must not interpret it as unavailable.
    """

    source = "not-observed"
    if value is None:
        status = "unknown"
    elif isinstance(value, bool):
        status = "available" if value else "unavailable"
        source = "host-capability-boolean"
    elif isinstance(value, str):
        status = value.strip().lower()
        source = "host-capability-state"
    elif isinstance(value, Mapping):
        source = str(value.get("source") or "host-adapter-observation")
        raw_status = value.get("status")
        if isinstance(raw_status, str) and raw_status.strip().lower() in HOST_DELEGATION_STATES:
            status = raw_status.strip().lower()
        elif isinstance(value.get("available"), bool):
            status = "available" if value["available"] else "unavailable"
        else:
            status = "unknown"
    else:
        raise ActivationContractError("host delegation observation has unsupported type")
    if status not in HOST_DELEGATION_STATES:
        raise ActivationContractError(f"invalid host delegation status: {status!r}")
    return {"status": status, "source": source}


def validate_assignment_context(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Validate a compact, scope-sharded temporary-agent assignment."""

    if not isinstance(payload, Mapping):
        raise ActivationContractError("assignment must be an object")
    forbidden = sorted(FORBIDDEN_CONTEXT_FIELDS.intersection(payload))
    if forbidden:
        raise ActivationContractError(
            "assignment contains unsharded context fields: " + ", ".join(forbidden)
        )
    missing = [field for field in ASSIGNMENT_FIELDS if field not in payload]
    if missing:
        raise ActivationContractError("assignment missing fields: " + ", ".join(missing))
    unexpected = sorted(set(payload) - set(ASSIGNMENT_FIELDS))
    if unexpected:
        raise ActivationContractError(
            "assignment contains unexpected fields: " + ", ".join(unexpected)
        )

    goal = _required_text("goal", payload["goal"])
    digest = _required_text("scope_kernel_digest", payload["scope_kernel_digest"])
    normalized = {
        "goal": goal,
        "scope_kernel_digest": digest,
        "read_scope": _string_list("read_scope", payload["read_scope"]),
        "write_scope": _string_list("write_scope", payload["write_scope"]),
        "relevant_nodes": _string_list("relevant_nodes", payload["relevant_nodes"]),
        "relevant_files": _string_list("relevant_files", payload["relevant_files"]),
        "output_contract": _output_contract(payload["output_contract"]),
    }
    if not normalized["read_scope"] and not normalized["write_scope"]:
        raise ActivationContractError("assignment requires a bounded read_scope or write_scope")
    return normalized


def aggregate_parallel_execution(assignments: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Aggregate Host-observed assignment intervals without executing anything."""

    normalized = [_assignment_interval(item) for item in assignments]
    if not normalized:
        return {
            "reported_assignment_interval_count": 0,
            "spawn_count": None,
            "peak_concurrent_agents": 0,
            "peak_agents": 0,
            "wall_clock_seconds": 0.0,
            "estimated_serial_work_seconds": 0.0,
            "agent_seconds_overlap": 0.0,
            "wall_time_with_concurrency_seconds": 0.0,
            "assignments": [],
        }

    assignment_ids = [item["assignment_id"] for item in normalized]
    runtime_identities = [
        item["runtime_agent_id"] or item["spawn_call_id"] for item in normalized
    ]
    duplicate_assignment_ids = sorted(
        value for value, count in Counter(assignment_ids).items() if count > 1
    )
    duplicate_runtime_identities = sorted(
        value for value, count in Counter(runtime_identities).items() if count > 1
    )
    if duplicate_assignment_ids:
        raise ActivationContractError(
            f"duplicate assignment_id: {duplicate_assignment_ids}"
        )
    if duplicate_runtime_identities:
        raise ActivationContractError(
            f"duplicate runtime identity: {duplicate_runtime_identities}"
        )

    starts = [item["_start"] for item in normalized]
    finishes = [item["_finish"] for item in normalized]
    wall_clock = max(finishes) - min(starts)
    serial_work = sum(item["_finish"] - item["_start"] for item in normalized)
    union_duration = _interval_union_duration(
        [(item["_start"], item["_finish"]) for item in normalized]
    )
    peak, concurrent_wall_time = _concurrency_metrics(normalized)
    public_assignments = [
        {key: value for key, value in item.items() if not key.startswith("_")}
        for item in normalized
    ]
    return {
        "reported_assignment_interval_count": len(normalized),
        "spawn_count": None,
        "peak_concurrent_agents": peak,
        "peak_agents": peak,
        "wall_clock_seconds": round(wall_clock, 6),
        "estimated_serial_work_seconds": round(serial_work, 6),
        "agent_seconds_overlap": round(max(0.0, serial_work - union_duration), 6),
        "wall_time_with_concurrency_seconds": round(concurrent_wall_time, 6),
        "assignments": public_assignments,
    }


def aggregate_discovery_observations(
    observations: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Count actual discovery calls and repeated operation/scope observations."""

    normalized: list[tuple[str, str, str]] = []
    files_opened = 0
    for item in observations:
        if not isinstance(item, Mapping):
            raise ActivationContractError("discovery observation must be an object")
        actor = _required_text("actor", item.get("actor"))
        operation = _required_text("operation", item.get("operation"))
        if operation not in DISCOVERY_OPERATIONS:
            raise ActivationContractError(f"unsupported discovery operation: {operation}")
        scope = _normalize_scope(_required_text("scope", item.get("scope")))
        normalized.append((actor, operation, scope))
        raw_files_opened = item.get("files_opened", 0)
        if not isinstance(raw_files_opened, int) or raw_files_opened < 0:
            raise ActivationContractError("files_opened must be a non-negative integer")
        files_opened += raw_files_opened

    counts = Counter(operation for _, operation, _ in normalized)
    worker_counts = Counter(
        operation for actor, operation, _ in normalized if actor.startswith("worker:")
    )
    key_counts = Counter((operation, scope) for _, operation, scope in normalized)
    duplicate_calls = sum(count - 1 for count in key_counts.values() if count > 1)
    duplicate_repo_scans = sum(
        count - 1
        for (operation, _), count in key_counts.items()
        if operation in {"repo_inventory", "full_repo_search"} and count > 1
    )
    duplicate_graph_queries = sum(
        count - 1
        for (operation, _), count in key_counts.items()
        if operation == "graph_query" and count > 1
    )
    main_keys = {
        (operation, scope)
        for actor, operation, scope in normalized
        if actor == "main"
    }
    worker_duplicates_after_main = sum(
        1
        for actor, operation, scope in normalized
        if actor.startswith("worker:") and (operation, scope) in main_keys
    )
    return {
        "repo_inventory_calls": counts["repo_inventory"],
        "full_repo_searches": counts["full_repo_search"],
        "graph_queries": counts["graph_query"],
        "worker_git_status_calls": worker_counts["git_status"],
        "worker_git_diff_calls": worker_counts["git_diff"],
        "files_opened": files_opened,
        "duplicate_calls": duplicate_calls,
        "duplicate_repo_scan_count": duplicate_repo_scans,
        "duplicate_graph_query_count": duplicate_graph_queries,
        "worker_duplicate_after_main_count": worker_duplicates_after_main,
        "observations": [
            {"actor": actor, "operation": operation, "scope": scope}
            for actor, operation, scope in normalized
        ],
    }


def build_activation_telemetry(
    *,
    host_delegation: bool | str | Mapping[str, Any] | None,
    assignments: Sequence[Mapping[str, Any]],
    discovery_observations: Sequence[Mapping[str, Any]],
    files_opened: int | None = None,
    verification_duration_seconds: float | None = None,
    comparison_key: str | None = None,
) -> dict[str, Any]:
    """Build a non-persistent telemetry document for a Host final report."""

    host = project_host_delegation(host_delegation)
    parallel_execution = aggregate_parallel_execution(assignments)
    discovery = aggregate_discovery_observations(discovery_observations)
    if files_opened is not None:
        if not isinstance(files_opened, int) or files_opened < 0:
            raise ActivationContractError("files_opened must be a non-negative integer")
        discovery["files_opened"] = files_opened
    result: dict[str, Any] = {
        "schema_version": 1,
        "evidence_level": {
            "host_delegation_contract": "verified",
            "real_codex_wall_clock_speedup": "unverified",
        },
        "host_delegation": host,
        "execution": {
            "temporary_delegation_observed": bool(
                parallel_execution["reported_assignment_interval_count"] > 0
            ),
            "temporary_delegation_active": None,
            "activation_verification": "unverified",
            "observation_limit": (
                "caller-supplied identity intervals are not native Host attestation"
            ),
        },
        "parallel_execution": parallel_execution,
        "shared_discovery": discovery,
    }
    if verification_duration_seconds is not None:
        duration = float(verification_duration_seconds)
        if duration < 0:
            raise ActivationContractError(
                "verification_duration_seconds must be non-negative"
            )
        result["verification_duration_seconds"] = duration
    if comparison_key is not None:
        result["comparison_key"] = _required_text("comparison_key", comparison_key)
    return result


def _assignment_interval(item: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(item, Mapping):
        raise ActivationContractError("assignment interval must be an object")
    assignment_id = _required_text("assignment_id", item.get("assignment_id"))
    runtime_agent_id = str(item.get("runtime_agent_id") or "").strip()
    spawn_call_id = str(item.get("spawn_call_id") or "").strip()
    if bool(runtime_agent_id) == bool(spawn_call_id):
        raise ActivationContractError(
            "assignment requires exactly one runtime_agent_id or spawn_call_id"
        )
    started_raw = item.get("started_at")
    finished_raw = item.get("finished_at")
    started = _timestamp(started_raw, "started_at")
    finished = _timestamp(finished_raw, "finished_at")
    if finished <= started:
        raise ActivationContractError("finished_at must be later than started_at")
    return {
        "assignment_id": assignment_id,
        "runtime_agent_id": runtime_agent_id or None,
        "spawn_call_id": spawn_call_id or None,
        "started_at": started_raw,
        "finished_at": finished_raw,
        "read_scope": _string_list("read_scope", item.get("read_scope", [])),
        "write_scope": _string_list("write_scope", item.get("write_scope", [])),
        "_start": started,
        "_finish": finished,
    }


def _timestamp(value: Any, name: str) -> float:
    if isinstance(value, bool):
        raise ActivationContractError(f"{name} must be an ISO timestamp or number")
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value or "").strip()
    if not text:
        raise ActivationContractError(f"{name} is required")
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ActivationContractError(f"{name} must be an ISO timestamp") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.timestamp()


def _concurrency_metrics(
    assignments: Sequence[Mapping[str, Any]],
) -> tuple[int, float]:
    events: list[tuple[float, int]] = []
    for item in assignments:
        events.append((float(item["_start"]), 1))
        events.append((float(item["_finish"]), -1))
    active = peak = 0
    concurrent_wall_time = 0.0
    previous_time: float | None = None
    for event_time, delta in sorted(events, key=lambda event: (event[0], event[1])):
        if previous_time is not None and active >= 2:
            concurrent_wall_time += event_time - previous_time
        active += delta
        peak = max(peak, active)
        previous_time = event_time
    return peak, concurrent_wall_time


def _interval_union_duration(intervals: Sequence[tuple[float, float]]) -> float:
    ordered = sorted(intervals)
    start, finish = ordered[0]
    total = 0.0
    for next_start, next_finish in ordered[1:]:
        if next_start > finish:
            total += finish - start
            start, finish = next_start, next_finish
        else:
            finish = max(finish, next_finish)
    return total + finish - start


def _output_contract(value: Any) -> dict[str, Any]:
    if not isinstance(value, Mapping) or not value:
        raise ActivationContractError("output_contract must be a non-empty object")
    return {str(key): item for key, item in value.items()}


def _required_text(name: str, value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        raise ActivationContractError(f"{name} must be a non-empty string")
    return text


def _string_list(name: str, value: Any) -> list[str]:
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise ActivationContractError(f"{name} must be a string list")
    normalized = [str(item).strip() for item in value]
    if any(not item for item in normalized):
        raise ActivationContractError(f"{name} must contain non-empty strings")
    return normalized


def _normalize_scope(value: str) -> str:
    normalized = posixpath.normpath(value.replace("\\", "/"))
    return "." if normalized in {"", "."} else normalized


__all__ = [
    "ActivationContractError",
    "aggregate_discovery_observations",
    "aggregate_parallel_execution",
    "build_activation_telemetry",
    "project_host_delegation",
    "validate_assignment_context",
]
