#!/usr/bin/env python3
"""Pure helpers for Direct temporary-delegation activation evidence.

This module validates and aggregates observations supplied by a Host.  It does
not spawn workers, schedule work, execute commands, or persist task state.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
import hashlib
import importlib
import json
import posixpath
from typing import Any


HOST_DELEGATION_STATES = frozenset({"available", "unavailable", "unknown"})
MAX_CONCURRENT_AGENTS = 5
MAIN_AGENT_SLOTS = 1
MAX_CONCURRENT_HELPERS = MAX_CONCURRENT_AGENTS - MAIN_AGENT_SLOTS
MINIMUM_DECISION_OPPORTUNITIES = 1
DISCOVERY_OPERATIONS = frozenset(
    {"repo_inventory", "full_repo_search", "graph_query", "git_status", "git_diff"}
)
ASSIGNMENT_FIELDS = (
    "assignment_id",
    "goal",
    "scope_kernel_digest",
    "read_scope",
    "write_scope",
    "output_contract",
    "blocking_dependency",
)
FORBIDDEN_CONTEXT_FIELDS = frozenset(
    {"complete_graph", "complete_logs", "full_repo_summary", "full_task_history"}
)
FALLBACK_REASONS = frozenset(
    {
        "agent_concurrency_limit",
        "host_unavailable",
        "host_spawn_failed",
        "spawn_overhead_not_worth_it",
    }
)
PARALLEL_OPPORTUNITY_FIELDS = (
    "id",
    "goal",
    "read_scope",
    "write_scope",
    "blocking_dependency",
)


class ActivationContractError(ValueError):
    """An observed activation record does not satisfy the lightweight contract."""


def build_parallel_decision(
    *,
    scope_kernel_digest: str,
    parallel_opportunities: Sequence[Mapping[str, Any]],
    host_delegation: bool | str | Mapping[str, Any] | None,
    host_useful_capacity: int | None = None,
    active_agent_count: int = MAIN_AGENT_SLOTS,
    task_trivial: bool = False,
    resource_conflict_writer_ids: Sequence[str] = (),
    spawn_overhead_not_worth_it: bool = False,
) -> dict[str, Any]:
    """Evaluate ephemeral Direct fan-out opportunities without scheduling work.

    Every non-trivial Wizard activation must request at least one temporary
    helper when the Host can delegate; a trivial task is evaluated only for an
    observed opportunity and may stay single-agent when spawn overhead is not
    worth it. Read-only helpers remain non-blocking; writer conflicts serialize
    only the conflicting writers. Main plus helpers never exceeds 5.
    """

    scope_digest = _required_digest("scope_kernel_digest", scope_kernel_digest)
    host = project_host_delegation(host_delegation)
    if isinstance(active_agent_count, bool) or not isinstance(active_agent_count, int):
        raise ActivationContractError("active_agent_count must be an integer")
    if active_agent_count < MAIN_AGENT_SLOTS or active_agent_count > MAX_CONCURRENT_AGENTS:
        raise ActivationContractError(
            f"active_agent_count must be between {MAIN_AGENT_SLOTS} and {MAX_CONCURRENT_AGENTS}"
        )
    active_helper_count = active_agent_count - MAIN_AGENT_SLOTS
    available_helper_slots = MAX_CONCURRENT_HELPERS - active_helper_count
    normalized = [_parallel_opportunity(item) for item in parallel_opportunities]
    if len(normalized) < MINIMUM_DECISION_OPPORTUNITIES:
        raise ActivationContractError(
            "Wizard activation requires at least one materialized helper opportunity"
        )
    ids = [item["id"] for item in normalized]
    duplicates = sorted(value for value, count in Counter(ids).items() if count > 1)
    if duplicates:
        raise ActivationContractError(f"duplicate parallel opportunity id: {duplicates}")
    task_trivial = _required_boolean("task_trivial", task_trivial)
    # Inclusion is the strong model's judgment that the opportunity is useful.
    # Deterministic policy only enforces safety and Host capacity.
    meaningful = normalized
    meaningful_count = len(meaningful)
    assistive = [item for item in meaningful if not item["write_scope"]]
    writers = [item for item in meaningful if item["write_scope"]]
    blocking_ids = [item["id"] for item in meaningful if item["blocking_dependency"]]
    blocking_assistive_ids = [
        item["id"] for item in assistive if item["blocking_dependency"]
    ]
    writer_conflicts = _writer_conflict_groups(writers)
    serialized_writer_ids = sorted({item for group in writer_conflicts for item in group})
    blocking_writer_ids = [
        item["id"] for item in writers if item["blocking_dependency"]
    ]
    resource_conflict_ids = _string_list(
        "resource_conflict_writer_ids", resource_conflict_writer_ids
    )
    duplicate_resource_ids = sorted(
        value
        for value, count in Counter(resource_conflict_ids).items()
        if count > 1
    )
    if duplicate_resource_ids:
        raise ActivationContractError(
            f"duplicate resource conflict writer id: {duplicate_resource_ids}"
        )
    opportunity_by_id = {item["id"]: item for item in meaningful}
    unknown_resource_ids = sorted(set(resource_conflict_ids) - set(opportunity_by_id))
    if unknown_resource_ids:
        raise ActivationContractError(
            f"unknown resource conflict writer id: {unknown_resource_ids}"
        )
    readonly_resource_ids = sorted(
        item for item in resource_conflict_ids if not opportunity_by_id[item]["write_scope"]
    )
    if readonly_resource_ids:
        raise ActivationContractError(
            f"resource conflict id is not a writer: {readonly_resource_ids}"
        )
    held_writer_ids = sorted(
        set(serialized_writer_ids)
        | set(blocking_writer_ids)
        | set(resource_conflict_ids)
    )
    parallel_writer_ids = [
        item["id"]
        for item in writers
        if item["id"] not in held_writer_ids
    ]
    nonblocking_assistive_ids = [
        item["id"] for item in assistive if not item["blocking_dependency"]
    ]
    # Blocking read-only work is usually on the critical path: start it first,
    # continue independent Main work, and wait only at its consumer edge.
    spawn_candidate_ids = (
        blocking_assistive_ids + nonblocking_assistive_ids + parallel_writer_ids
    )
    if not spawn_candidate_ids:
        raise ActivationContractError(
            "Wizard activation requires at least one safe spawn candidate"
        )
    if isinstance(host_useful_capacity, bool) or (
        host_useful_capacity is not None and not isinstance(host_useful_capacity, int)
    ):
        raise ActivationContractError("host_useful_capacity must be a non-negative integer")
    if isinstance(host_useful_capacity, int) and host_useful_capacity < 0:
        raise ActivationContractError("host_useful_capacity must be a non-negative integer")
    if host["status"] == "unavailable":
        if host_useful_capacity not in {None, 0}:
            raise ActivationContractError("unavailable Host capacity must be zero")
        capacity: int | None = 0
    elif host["status"] == "unknown":
        if host_useful_capacity is not None:
            raise ActivationContractError("unknown Host capacity must remain unknown")
        capacity = None
    elif host_useful_capacity is None:
        capacity = min(meaningful_count, available_helper_slots)
    else:
        capacity = min(host_useful_capacity, available_helper_slots)
    host["useful_capacity"] = capacity

    spawn_overhead_not_worth_it = _required_boolean(
        "spawn_overhead_not_worth_it", spawn_overhead_not_worth_it
    )
    if spawn_overhead_not_worth_it and not task_trivial:
        raise ActivationContractError(
            "spawn overhead cannot suppress the default non-trivial Wizard helper"
        )
    spawn_requested = False
    lightweight_host_probe = False
    fallback_reason: str | None
    reason_detail: str | None = None
    if available_helper_slots == 0:
        fallback_reason = "agent_concurrency_limit"
    elif host["status"] == "unavailable":
        fallback_reason = "host_unavailable"
    elif spawn_overhead_not_worth_it:
        fallback_reason = "spawn_overhead_not_worth_it"
    elif host["status"] == "unknown":
        spawn_requested = True
        lightweight_host_probe = True
        fallback_reason = None
    elif capacity is None or capacity < 1:
        fallback_reason = "host_unavailable"
        reason_detail = "host-capacity-unavailable"
    else:
        spawn_requested = True
        fallback_reason = None

    requested_count = (
        1
        if lightweight_host_probe
        else min(len(spawn_candidate_ids), capacity or 0)
        if spawn_requested
        else 0
    )
    requested_ids = spawn_candidate_ids[:requested_count]
    requested_blocking_ids = [
        item for item in requested_ids if item in set(blocking_assistive_ids)
    ]
    reason = (
        "lightweight-host-spawn-probe"
        if lightweight_host_probe
        else "default-spawn-for-useful-safe-overlap"
        if spawn_requested
        else reason_detail or fallback_reason
    )
    if fallback_reason is not None and fallback_reason not in FALLBACK_REASONS:
        raise ActivationContractError(f"invalid fallback reason: {fallback_reason}")
    record = {
        "policy": "opportunistic-safe-fanout",
        "scope_kernel_digest": scope_digest,
        "parallel_opportunities": normalized,
        "parallel_opportunity_count": len(normalized),
        "useful_parallel_task_count": meaningful_count,
        "host": host,
        "assistive_fanout": {
            "enabled": True,
            "parallel_by_default": True,
            "spawn_ids": [
                item
                for item in requested_ids
                if item in {entry["id"] for entry in assistive}
            ],
            "nonblocking_ids": nonblocking_assistive_ids,
            "blocking_dependency_ids": blocking_assistive_ids,
            "requested_blocking_ids": requested_blocking_ids,
            "wait_at_consumer_ids": requested_blocking_ids,
        },
        "parallel_writers": {
            "enabled": True,
            "parallel_ids": parallel_writer_ids,
            "held_ids": held_writer_ids,
            "serialized_conflict_groups": writer_conflicts,
            "conflict_action": "serialize_conflicting_writer_only",
        },
        "decision": {
            "spawn_requested": spawn_requested,
            "requested_agent_count": requested_count,
            "requested_opportunity_ids": requested_ids,
            "lightweight_host_probe": lightweight_host_probe,
            "reason": reason,
            "fallback_reason": fallback_reason,
        },
        "agent_concurrency": {
            "max_concurrent_agents": MAX_CONCURRENT_AGENTS,
            "main_agent_slots": MAIN_AGENT_SLOTS,
            "max_concurrent_helpers": MAX_CONCURRENT_HELPERS,
            "includes_main_agent": True,
            "task_tree_live_agent_count": active_agent_count,
            "active_helper_count": active_helper_count,
            "available_helper_slots": available_helper_slots,
            "nested_spawn_counts_toward_limit": True,
            "host_must_enforce_before_spawn": True,
        },
        "serialization": {
            "blocking_dependency_ids": sorted(blocking_ids),
            "writer_conflict_groups": writer_conflicts,
            "held_writer_ids": held_writer_ids,
            "resource_conflict_writer_ids": (
                resource_conflict_ids
            ),
        },
        "managed_workflow_required": False,
        "task_trivial": task_trivial,
        "ephemeral": True,
    }
    record["decision_digest"] = _stable_digest(record)
    return record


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
        "assignment_id": _required_text("assignment_id", payload["assignment_id"]),
        "goal": goal,
        "scope_kernel_digest": digest,
        "read_scope": _string_list("read_scope", payload["read_scope"]),
        "write_scope": _string_list("write_scope", payload["write_scope"]),
        "output_contract": _output_contract(payload["output_contract"]),
        "blocking_dependency": _required_boolean(
            "blocking_dependency", payload["blocking_dependency"]
        ),
    }
    if not normalized["read_scope"] and not normalized["write_scope"]:
        raise ActivationContractError("assignment requires a bounded read_scope or write_scope")
    return normalized


def compose_delegation_outcome(
    *,
    implementation_status: str,
    verification_status: str,
    helper_results: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Compose helper degradation without making helpers completion authority."""

    implementation = _required_text("implementation_status", implementation_status)
    verification = _required_text("verification_status", verification_status)
    allowed_task_statuses = {"pass", "partial", "blocked", "unverified", "waived_by_user"}
    if implementation not in allowed_task_statuses or verification not in allowed_task_statuses:
        raise ActivationContractError("invalid implementation or verification status")
    normalized: list[dict[str, Any]] = []
    blocking_failures: list[str] = []
    degraded: list[str] = []
    for item in helper_results:
        if not isinstance(item, Mapping):
            raise ActivationContractError("helper result must be an object")
        identifier = _required_text("helper.id", item.get("id"))
        status = _required_text("helper.status", item.get("status"))
        if status not in {"completed", "failed", "timed_out", "unavailable", "stale"}:
            raise ActivationContractError(f"invalid helper status: {status}")
        completion_critical = _required_boolean(
            "helper.completion_critical", item.get("completion_critical", False)
        )
        replacement_evidence = _required_boolean(
            "helper.replacement_evidence", item.get("replacement_evidence", False)
        )
        failed = status in {"failed", "timed_out", "unavailable"}
        if failed:
            degraded.append(identifier)
            if completion_critical and not replacement_evidence:
                blocking_failures.append(identifier)
        normalized.append(
            {
                "id": identifier,
                "status": status,
                "completion_critical": completion_critical,
                "replacement_evidence": replacement_evidence,
            }
        )
    if implementation != "pass":
        overall = implementation
    elif verification != "pass":
        overall = verification
    elif blocking_failures:
        overall = "unverified"
    else:
        overall = "pass"
    return {
        "implementation_status": implementation,
        "verification_status": verification,
        "delegation_status": (
            "waiting_for_critical_result"
            if blocking_failures
            else "degraded"
            if degraded
            else "pass"
        ),
        "blocking_dependency_action": "wait" if blocking_failures else "continue",
        "blocking_helper_ids": blocking_failures,
        "degraded_helper_ids": degraded,
        "helper_results": normalized,
        "overall_status": overall,
    }


def aggregate_parallel_execution(assignments: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Aggregate Host-observed assignment intervals without executing anything."""

    normalized = [_assignment_interval(item) for item in assignments]
    if not normalized:
        return {
            "reported_assignment_interval_count": 0,
            "spawn_count": None,
            "peak_concurrent_agents": 0,
            "peak_concurrent_helpers": 0,
            "peak_concurrent_agents_including_main": MAIN_AGENT_SLOTS,
            "measurement_scope": "reported_assignment_batch_plus_main",
            "peak_agents": 0,
            "wall_clock_seconds": 0.0,
            "estimated_serial_work_seconds": 0.0,
            "agent_seconds_overlap": 0.0,
            "wall_time_with_concurrency_seconds": 0.0,
            "execution_concurrency": {
                "evidence": "contract_observed",
                "worker_total_seconds": 0.0,
                "wall_clock_seconds": 0.0,
                "overlap_seconds": 0.0,
                "peak_concurrency": 0,
                "concurrency_utilization": 0.0,
                "is_speedup_measurement": False,
            },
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
    if peak > MAX_CONCURRENT_HELPERS:
        raise ActivationContractError(
            "Host-observed helper concurrency exceeds the task-tree ceiling: "
            f"{peak} helpers plus Main > {MAX_CONCURRENT_AGENTS} agents"
        )
    public_assignments = [
        {key: value for key, value in item.items() if not key.startswith("_")}
        for item in normalized
    ]
    return {
        "reported_assignment_interval_count": len(normalized),
        "spawn_count": None,
        "peak_concurrent_agents": peak,
        "peak_concurrent_helpers": peak,
        "peak_concurrent_agents_including_main": peak + MAIN_AGENT_SLOTS,
        "measurement_scope": "reported_assignment_batch_plus_main",
        "peak_agents": peak,
        "wall_clock_seconds": round(wall_clock, 6),
        "estimated_serial_work_seconds": round(serial_work, 6),
        "agent_seconds_overlap": round(max(0.0, serial_work - union_duration), 6),
        "wall_time_with_concurrency_seconds": round(concurrent_wall_time, 6),
        "execution_concurrency": {
            "evidence": "contract_observed",
            "worker_total_seconds": round(serial_work, 6),
            "wall_clock_seconds": round(wall_clock, 6),
            "overlap_seconds": round(max(0.0, serial_work - union_duration), 6),
            "peak_concurrency": peak,
            "concurrency_utilization": round(
                serial_work / (wall_clock * peak) if wall_clock > 0 and peak > 0 else 0.0,
                6,
            ),
            "is_speedup_measurement": False,
        },
        "assignments": public_assignments,
    }


def aggregate_discovery_observations(
    observations: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Count actual discovery calls and repeated operation/scope observations."""

    normalized: list[dict[str, Any]] = []
    files_opened = 0
    for item in observations:
        if not isinstance(item, Mapping):
            raise ActivationContractError("discovery observation must be an object")
        actor = _required_text("actor", item.get("actor"))
        operation = _required_text("operation", item.get("operation"))
        if operation not in DISCOVERY_OPERATIONS:
            raise ActivationContractError(f"unsupported discovery operation: {operation}")
        scope = _normalize_scope(_required_text("scope", item.get("scope")))
        assignment_id = str(item.get("assignment_id") or "").strip() or None
        runtime_agent_id = str(item.get("runtime_agent_id") or "").strip() or None
        spawn_call_id = str(item.get("spawn_call_id") or "").strip() or None
        if runtime_agent_id and spawn_call_id:
            raise ActivationContractError(
                "discovery observation may bind runtime_agent_id or spawn_call_id, not both"
            )
        if not actor.startswith("worker:") and any(
            (assignment_id, runtime_agent_id, spawn_call_id)
        ):
            raise ActivationContractError(
                "only worker discovery observations may carry assignment/Host identity"
            )
        normalized.append(
            {
                "actor": actor,
                "operation": operation,
                "scope": scope,
                "assignment_id": assignment_id,
                "runtime_agent_id": runtime_agent_id,
                "spawn_call_id": spawn_call_id,
            }
        )
        raw_files_opened = item.get("files_opened", 0)
        if not isinstance(raw_files_opened, int) or raw_files_opened < 0:
            raise ActivationContractError("files_opened must be a non-negative integer")
        files_opened += raw_files_opened

    counts = Counter(item["operation"] for item in normalized)
    worker_counts = Counter(
        item["operation"]
        for item in normalized
        if item["actor"].startswith("worker:")
    )
    key_counts = Counter((item["operation"], item["scope"]) for item in normalized)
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
        (item["operation"], item["scope"])
        for item in normalized
        if item["actor"] == "main"
    }
    duplicate_worker_observations = [
        dict(item)
        for item in normalized
        if item["actor"].startswith("worker:")
        and (item["operation"], item["scope"]) in main_keys
    ]
    worker_duplicates_after_main = len(duplicate_worker_observations)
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
        "duplicate_discovery_by_worker": duplicate_worker_observations,
        "observations": normalized,
    }


def build_activation_telemetry(
    *,
    host_delegation: bool | str | Mapping[str, Any] | None,
    assignments: Sequence[Mapping[str, Any]],
    discovery_observations: Sequence[Mapping[str, Any]],
    files_opened: int | None = None,
    verification_duration_seconds: float | None = None,
    comparison_key: str | None = None,
    parallel_decision: Mapping[str, Any] | None = None,
    native_activation_capabilities: Sequence[object] = (),
    spawn_observation_terminal: bool = False,
    host_spawn_failed: bool = False,
) -> dict[str, Any]:
    """Build a non-persistent telemetry document for a Host final report."""

    host = project_host_delegation(host_delegation)
    parallel_execution = aggregate_parallel_execution(assignments)
    discovery = aggregate_discovery_observations(discovery_observations)
    decision = _validated_parallel_decision(parallel_decision)
    if decision is not None:
        _validate_observed_assignments(parallel_execution["assignments"], decision)
    spawn_observation_terminal = _required_boolean(
        "spawn_observation_terminal", spawn_observation_terminal
    )
    host_spawn_failed = _required_boolean("host_spawn_failed", host_spawn_failed)
    if host_spawn_failed and not spawn_observation_terminal:
        raise ActivationContractError(
            "host_spawn_failed requires a terminal spawn observation"
        )
    if decision is not None and decision["host"]["status"] != host["status"]:
        raise ActivationContractError(
            "parallel decision Host status does not match activation telemetry"
        )
    # Validate task-local inputs before consuming any single-use Host evidence.
    consumed_native, native_failures = _consume_native_activations(
        native_activation_capabilities
    )
    native_activations, native_failures = _bind_native_activations(
        consumed_native,
        native_failures,
        decision,
    )
    native_execution = aggregate_parallel_execution(native_activations)
    if decision is not None:
        initial_helpers = decision["agent_concurrency"]["active_helper_count"]
        observed_peak_helpers = max(
            parallel_execution["peak_concurrent_helpers"],
            native_execution["peak_concurrent_helpers"],
        )
        task_tree_peak_upper_bound = (
            MAIN_AGENT_SLOTS + initial_helpers + observed_peak_helpers
        )
        if task_tree_peak_upper_bound > MAX_CONCURRENT_AGENTS:
            raise ActivationContractError(
                "reported assignments plus pre-existing helpers exceed the task-tree ceiling"
            )
        parallel_execution["preexisting_active_helpers"] = initial_helpers
        parallel_execution["observed_peak_helpers_including_native"] = (
            observed_peak_helpers
        )
        parallel_execution["task_tree_peak_agents_upper_bound"] = (
            task_tree_peak_upper_bound
        )
    else:
        parallel_execution["preexisting_active_helpers"] = None
        parallel_execution["observed_peak_helpers_including_native"] = None
        parallel_execution["task_tree_peak_agents_upper_bound"] = None
    activation_verified = bool(native_activations)
    if files_opened is not None:
        if not isinstance(files_opened, int) or files_opened < 0:
            raise ActivationContractError("files_opened must be a non-negative integer")
        discovery["files_opened"] = files_opened
    result: dict[str, Any] = {
        "schema_version": 1,
        "evidence_level": {
            "policy": "verified",
            "parallel_opportunity_decision": "observed" if decision is not None else "unverified",
            "spawn_request": "observed" if decision is not None else "unverified",
            "native_host_spawn": "verified" if activation_verified else "unverified",
            "real_parallel_overlap": (
                "verified"
                if activation_verified
                and native_execution["peak_concurrent_agents"] >= 2
                else "unverified"
            ),
            "host_delegation_contract": "verified",
            "real_codex_wall_clock_speedup": "unverified",
        },
        "host_delegation": host,
        "execution": {
            "temporary_delegation_observed": bool(
                parallel_execution["reported_assignment_interval_count"] > 0
                or activation_verified
            ),
            "temporary_delegation_active": True if activation_verified else None,
            "activation_verification": "verified" if activation_verified else "unverified",
            "observation_limit": (
                "native Host assignment and result attestations verified"
                if activation_verified
                else "caller-supplied identity intervals are not native Host attestation"
            ),
        },
        "parallel_execution": parallel_execution,
        "parallel_efficiency": {
            "status": (
                "verified"
                if activation_verified and native_execution["peak_concurrent_agents"] >= 2
                else "unverified"
            ),
            "reason": (
                "native Host verified assignment/result intervals"
                if activation_verified and native_execution["peak_concurrent_agents"] >= 2
                else "caller-supplied intervals are contract observations, not native Host evidence"
            ),
            "metrics": (
                native_execution["execution_concurrency"]
                if activation_verified and native_execution["peak_concurrent_agents"] >= 2
                else None
            ),
            "is_speedup_measurement": False,
        },
        "native_parallel_execution": native_execution if activation_verified else None,
        "shared_discovery": discovery,
    }
    requested_count = (
        int(decision["decision"]["requested_agent_count"])
        if decision is not None
        else 0
    )
    observed_count = max(
        parallel_execution["reported_assignment_interval_count"],
        native_execution["reported_assignment_interval_count"],
    )
    result["blocking_helpers"] = _blocking_helper_state(
        decision,
        observed_assignments=parallel_execution["assignments"],
        native_assignments=native_execution["assignments"],
    )
    result["spawn"] = {
        "requested_count": requested_count,
        "observed_count": observed_count,
        "activation_verified": activation_verified,
        "status": (
            "spawn-requested-but-not-observed"
            if requested_count > 0 and observed_count == 0
            else "native-verified"
            if activation_verified
            else "contract-observed-not-native-verified"
            if observed_count > 0
            else "not-requested"
        ),
        "fallback_reason": (
            "host_spawn_failed"
            if requested_count > 0
            and observed_count == 0
            and spawn_observation_terminal
            and host_spawn_failed
            else decision["decision"]["fallback_reason"]
            if decision is not None
            else None
        ),
    }
    if requested_count > 0 and observed_count == 0:
        result["spawn"]["status"] = (
            "host-spawn-failed"
            if spawn_observation_terminal and host_spawn_failed
            else "requested-not-yet-observed"
        )
    result["native_activation"] = {
        "valid_count": len(native_activations),
        "failure_count": len(native_failures),
        "failures": native_failures,
        "partial": bool(native_activations and native_failures),
    }
    result["parallel_funnel"] = {
        "opportunistic_tasks": 1 if decision is not None else 0,
        "useful_parallel_task_ge_1": (
            1 if decision is not None and decision["useful_parallel_task_count"] >= 1 else 0
        ),
        "spawn_requested": 1 if requested_count > 0 else 0,
        "spawn_observed": 1 if observed_count > 0 else 0,
        "spawn_verified": 1 if activation_verified else 0,
    }
    if decision is not None:
        result["parallel_decision"] = decision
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


def _blocking_helper_state(
    decision: Mapping[str, Any] | None,
    *,
    observed_assignments: Sequence[Mapping[str, Any]],
    native_assignments: Sequence[Mapping[str, Any]],
) -> dict[str, list[str]]:
    """Project request, observation and native activation without conflating them."""

    if decision is None:
        dependency_ids: list[str] = []
        requested_ids: list[str] = []
    else:
        dependency_ids = list(
            decision["assistive_fanout"]["blocking_dependency_ids"]
        )
        requested_ids = list(
            decision["assistive_fanout"]["requested_blocking_ids"]
        )
    observed_ids = {
        str(item.get("assignment_id") or "")
        for item in [*observed_assignments, *native_assignments]
    }
    native_ids = {
        str(item.get("assignment_id") or "") for item in native_assignments
    }
    observed_blocking_ids = [item for item in requested_ids if item in observed_ids]
    active_blocking_ids = [item for item in requested_ids if item in native_ids]
    return {
        "blocking_dependency_ids": dependency_ids,
        "requested_blocking_ids": requested_ids,
        "observed_blocking_ids": observed_blocking_ids,
        "active_blocking_ids": active_blocking_ids,
        "wait_at_consumer_ids": observed_blocking_ids,
    }


def _validate_observed_assignments(
    assignments: Sequence[Mapping[str, Any]],
    decision: Mapping[str, Any],
) -> None:
    """Reject caller observations that were not requested by this decision."""

    requested = set(decision["decision"]["requested_opportunity_ids"])
    opportunity_by_id = {
        item["id"]: item for item in decision["parallel_opportunities"]
    }
    for assignment in assignments:
        assignment_id = str(assignment.get("assignment_id") or "")
        if assignment_id not in requested:
            raise ActivationContractError(
                f"observed assignment was not requested: {assignment_id}"
            )
        opportunity = opportunity_by_id[assignment_id]
        if assignment["read_scope"] != opportunity["read_scope"]:
            raise ActivationContractError(
                f"observed assignment read_scope mismatch: {assignment_id}"
            )
        if assignment["write_scope"] != opportunity["write_scope"]:
            raise ActivationContractError(
                f"observed assignment write_scope mismatch: {assignment_id}"
            )


def _consume_native_activations(
    capabilities: Sequence[object],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Consume opaque, single-use activation capabilities from Host authority."""

    if not capabilities:
        return [], []
    failures: list[dict[str, Any]] = []
    opaque_capabilities: list[tuple[int, object]] = []
    for index, capability in enumerate(capabilities):
        if isinstance(capability, Mapping):
            failures.append({"index": index, "reason": "capability-consumption-rejected"})
        else:
            opaque_capabilities.append((index, capability))
    if not opaque_capabilities:
        return [], failures
    try:
        module = importlib.import_module("codexmgr.services.host_delegation_capability")
        consume = getattr(module, "consume_direct_activation_capability")
    except (ImportError, AttributeError) as exc:
        raise ActivationContractError(
            "native Host activation verifier is unavailable"
        ) from exc
    verified: list[dict[str, Any]] = []
    for index, capability in opaque_capabilities:
        try:
            evidence = consume(capability)
        except Exception as exc:
            failures.append({"index": index, "reason": "capability-consumption-rejected"})
            continue
        if (
            not isinstance(evidence, Mapping)
            or evidence.get("status") != "verified"
            or evidence.get("source") != "native:_codex_host_delegation:abi1"
            or evidence.get("activation_verified") is not True
            or evidence.get("interval_verified") is not True
        ):
            failures.append({"index": index, "reason": "invalid-native-projection"})
            continue
        projection = dict(evidence)
        projection["_capability_index"] = index
        verified.append(projection)
    return verified, failures


def _bind_native_activations(
    records: Sequence[Mapping[str, Any]],
    failures: Sequence[Mapping[str, Any]],
    decision: Mapping[str, Any] | None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Bind consumed native evidence to this task's ephemeral decision."""

    valid: list[dict[str, Any]] = []
    rejected = [dict(item) for item in failures]
    ready_by_id = (
        {
            item["id"]: item
            for item in decision["parallel_opportunities"]
            if item["id"] in decision["decision"]["requested_opportunity_ids"]
        }
        if decision is not None
        else {}
    )
    for evidence in records:
        index = evidence.get("_capability_index")
        if isinstance(index, bool) or not isinstance(index, int) or index < 0:
            rejected.append({"index": None, "reason": "missing-capability-index"})
            continue
        assignment_id = str(evidence.get("assignment_id") or "").strip()
        ready = ready_by_id.get(assignment_id)
        reason: str | None = None
        if decision is None:
            reason = "missing-parallel-decision"
        elif decision["decision"]["spawn_requested"] is not True:
            reason = "spawn-not-requested-by-decision"
        elif evidence.get("scope_kernel_digest") != decision["scope_kernel_digest"]:
            reason = "scope-kernel-digest-mismatch"
        elif evidence.get("decision_digest") != decision["decision_digest"]:
            reason = "decision-digest-mismatch"
        elif ready is None:
            reason = "assignment-not-requested-by-parallel-decision"
        elif list(evidence.get("read_scope") or []) != ready["read_scope"]:
            reason = "assignment-read-scope-mismatch"
        elif list(evidence.get("write_scope") or []) != ready["write_scope"]:
            reason = "assignment-write-scope-mismatch"
        if reason is not None:
            rejected.append(
                {"index": index, "assignment_id": assignment_id or None, "reason": reason}
            )
            continue
        valid.append(
            {
                "assignment_id": assignment_id,
                "runtime_agent_id": evidence.get("runtime_agent_id"),
                "spawn_call_id": evidence.get("spawn_call_id"),
                "started_at": evidence.get("started_at"),
                "finished_at": evidence.get("finished_at"),
                "read_scope": ready["read_scope"],
                "write_scope": ready["write_scope"],
            }
        )
    return valid, rejected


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


def _parallel_opportunity(item: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(item, Mapping):
        raise ActivationContractError("parallel opportunity must be an object")
    missing = [field for field in PARALLEL_OPPORTUNITY_FIELDS if field not in item]
    if missing:
        raise ActivationContractError(
            "parallel opportunity missing fields: " + ", ".join(missing)
        )
    unexpected = sorted(set(item) - set(PARALLEL_OPPORTUNITY_FIELDS))
    if unexpected:
        raise ActivationContractError(
            "parallel opportunity contains unexpected fields: " + ", ".join(unexpected)
        )
    return {
        "id": _required_text("id", item["id"]),
        "goal": _required_text("goal", item["goal"]),
        "read_scope": _string_list("read_scope", item["read_scope"]),
        "write_scope": _string_list("write_scope", item["write_scope"]),
        "blocking_dependency": _required_boolean(
            "blocking_dependency", item["blocking_dependency"]
        ),
    }


def _writer_conflict_groups(writers: Sequence[Mapping[str, Any]]) -> list[list[str]]:
    adjacency: dict[str, set[str]] = {str(item["id"]): set() for item in writers}
    for index, left in enumerate(writers):
        for right in writers[index + 1 :]:
            if any(
                _scopes_overlap(left_path, right_path)
                for left_path in left["write_scope"]
                for right_path in right["write_scope"]
            ):
                left_id = str(left["id"])
                right_id = str(right["id"])
                adjacency[left_id].add(right_id)
                adjacency[right_id].add(left_id)
    groups: list[list[str]] = []
    seen: set[str] = set()
    for identifier in sorted(adjacency):
        if identifier in seen or not adjacency[identifier]:
            continue
        pending = [identifier]
        group: set[str] = set()
        while pending:
            current = pending.pop()
            if current in group:
                continue
            group.add(current)
            pending.extend(adjacency[current] - group)
        seen.update(group)
        groups.append(sorted(group))
    return groups


def _scopes_overlap(left: str, right: str) -> bool:
    left_path = _normalize_scope(left).strip("/")
    right_path = _normalize_scope(right).strip("/")
    if left_path == "." or right_path == ".":
        return True
    return (
        left_path == right_path
        or left_path.startswith(right_path + "/")
        or right_path.startswith(left_path + "/")
    )


def _validated_parallel_decision(
    value: Mapping[str, Any] | None,
) -> dict[str, Any] | None:
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise ActivationContractError("parallel_decision must be an object")
    # Rebuild from the observations rather than trusting claimed outcome fields.
    serialization = value.get("serialization")
    if not isinstance(serialization, Mapping):
        raise ActivationContractError("parallel_decision.serialization must be an object")
    host = value.get("host")
    if not isinstance(host, Mapping):
        raise ActivationContractError("parallel_decision.host must be an object")
    decision = value.get("decision")
    if not isinstance(decision, Mapping):
        raise ActivationContractError("parallel_decision.decision must be an object")
    agent_concurrency = value.get("agent_concurrency")
    if not isinstance(agent_concurrency, Mapping):
        raise ActivationContractError(
            "parallel_decision.agent_concurrency must be an object"
        )
    resource_conflict_writer_ids = serialization.get(
        "resource_conflict_writer_ids", []
    )
    capacity = host.get("useful_capacity")
    if host.get("status") == "unknown":
        if capacity is not None:
            raise ActivationContractError(
                "parallel_decision unknown Host capacity must remain unknown"
            )
    elif isinstance(capacity, bool) or not isinstance(capacity, int) or capacity < 0:
        raise ActivationContractError(
            "parallel_decision.host.useful_capacity must be a non-negative integer"
        )
    rebuilt = build_parallel_decision(
        scope_kernel_digest=value.get("scope_kernel_digest", ""),
        parallel_opportunities=value.get("parallel_opportunities", []),
        host_delegation=host,
        host_useful_capacity=capacity,
        active_agent_count=agent_concurrency.get(
            "task_tree_live_agent_count", MAIN_AGENT_SLOTS
        ),
        task_trivial=value.get("task_trivial", False),
        resource_conflict_writer_ids=resource_conflict_writer_ids,
        spawn_overhead_not_worth_it=(
            decision.get("fallback_reason") == "spawn_overhead_not_worth_it"
        ),
    )
    claimed_body = dict(value)
    claimed_digest = claimed_body.pop("decision_digest", None)
    if claimed_digest != _stable_digest(claimed_body):
        raise ActivationContractError("parallel_decision digest does not match claimed body")
    if dict(value) != rebuilt:
        raise ActivationContractError(
            "parallel_decision outcome does not match opportunity evidence"
        )
    return rebuilt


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


def _required_digest(name: str, value: Any) -> str:
    text = _required_text(name, value).lower()
    if not text.startswith("sha256:") or len(text) != 71:
        raise ActivationContractError(f"{name} must be a sha256 digest")
    try:
        int(text.removeprefix("sha256:"), 16)
    except ValueError as exc:
        raise ActivationContractError(f"{name} must be a sha256 digest") from exc
    return text


def _stable_digest(value: Mapping[str, Any]) -> str:
    payload = json.dumps(
        dict(value), ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(payload).hexdigest()


def _required_boolean(name: str, value: Any) -> bool:
    if not isinstance(value, bool):
        raise ActivationContractError(f"{name} must be a boolean")
    return value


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
    "build_parallel_decision",
    "build_activation_telemetry",
    "compose_delegation_outcome",
    "project_host_delegation",
    "validate_assignment_context",
]
