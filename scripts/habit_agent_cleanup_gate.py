#!/usr/bin/env python3
"""Deterministic evaluator for habit-managed runtime sub-agent cleanup.

This module never closes processes or agents. It only evaluates whether visible
agent state satisfies the cleanup gate before the next habit slice can spawn a
fresh cohort or before a task can claim completion.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any


STATUS_VALUES = {"satisfied", "partial", "blocked", "not_needed"}
PROTECTED_RESOURCE_TYPES = {
    "supervisor-worker-cohort",
    "supervisor_worker_cohort",
    "independent-codex-window",
    "independent_codex_window",
    "external-worker",
    "external_worker",
}
PROTECTED_LAUNCH_METHODS = {
    "codex-exec-background",
    "manual-codex-window",
    "bridge-room",
    "external-worker",
}
HABIT_CREATORS = {"wuyong-habit", "wuyong-habit-lite", "wuyong-habit-full", "wuyong-habit-ultra"}
COMPLETION_CLEANUP_PHASES = {"end_of_task", "postflight", "closeout", "final_cleanup"}
SLICE_START_CLEANUP_PHASES = {
    "before_spawn",
    "before_slice",
    "slice_start",
    "task_start",
    "resume_start",
    "reentry",
}
CLEANUP_BLOCKED_ACTIONS = [
    "spawn next habit cohort",
    "continue implementation",
    "source search for implementation",
    "shell execution",
    "test execution",
    "typecheck execution",
    "build execution",
    "browser execution",
    "tmux execution",
    "file writes",
    "commit",
    "push",
    "claim completed",
    "claim PASS",
]
MUST_NOT_CLOSE_CATEGORIES = [
    "Supervisor Worker Cohort",
    "independent Codex window",
    "external worker",
    "agent without habit ownership evidence",
]


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _agent_id(agent: dict[str, Any]) -> str:
    return str(agent.get("id") or agent.get("agent_id") or agent.get("runtime_agent_id") or agent.get("spawn_call_id") or "")


def _is_protected(agent: dict[str, Any]) -> bool:
    resource_type = str(agent.get("resource_type") or agent.get("category") or "").lower()
    launch_method = str(agent.get("launch_method") or "").lower()
    return (
        bool(agent.get("supervisor_worker_cohort"))
        or bool(agent.get("independent_codex_window"))
        or bool(agent.get("external_worker"))
        or resource_type in PROTECTED_RESOURCE_TYPES
        or launch_method in PROTECTED_LAUNCH_METHODS
    )


def _has_habit_ownership(
    agent: dict[str, Any],
    *,
    ownership_agent_ids: set[str] | None = None,
    current_task_id: str = "",
    current_global_task_no: str = "",
) -> bool:
    ownership_agent_ids = ownership_agent_ids or set()
    agent_id = _agent_id(agent)
    ownership = str(agent.get("ownership") or "").lower()
    created_by = str(agent.get("created_by") or agent.get("owner") or "")
    habit_mode = str(agent.get("habit_mode") or "")
    habit_profile = str(agent.get("habit_profile") or "").strip().lower()
    agent_task_ids = {
        str(agent.get("task_id") or ""),
        str(agent.get("task") or ""),
        str(agent.get("task_no") or ""),
    }
    agent_global_task_nos = {
        str(agent.get("global_task_no") or ""),
        str(agent.get("current_global_task_no") or ""),
    }
    return (
        agent_id in ownership_agent_ids
        or (bool(current_task_id) and current_task_id in agent_task_ids)
        or (bool(current_global_task_no) and current_global_task_no in agent_global_task_nos)
        or agent.get("habit_managed") is True
        or ownership in {"habit", "wuyong-habit", "wuyong-habit-lite", "wuyong-habit-full", "wuyong-habit-ultra"}
        or created_by in HABIT_CREATORS
        or (habit_mode == "wuyong-habit" and habit_profile in {"lite", "full", "ultra"})
        or habit_mode.startswith("wuyong-habit-")
        or bool(agent.get("ownership_evidence") and created_by in HABIT_CREATORS)
    )


def _visible_agent_scope(
    visible_agents: list[Any],
    *,
    ownership_agent_ids: set[str] | None = None,
    current_task_id: str = "",
    current_global_task_no: str = "",
) -> tuple[list[str], list[str]]:
    managed_ids: list[str] = []
    excluded_ids: list[str] = []
    for item in visible_agents:
        if not isinstance(item, dict):
            continue
        agent_id = _agent_id(item)
        if not agent_id:
            continue
        if _is_protected(item) or not _has_habit_ownership(
            item,
            ownership_agent_ids=ownership_agent_ids,
            current_task_id=current_task_id,
            current_global_task_no=current_global_task_no,
        ):
            excluded_ids.append(agent_id)
            continue
        managed_ids.append(agent_id)
    return managed_ids, excluded_ids


def evaluate_cleanup_gate(payload: dict[str, Any]) -> dict[str, Any]:
    cleanup_phase = str(payload.get("cleanup_phase") or "before_spawn")
    end_of_task_cleanup_required = cleanup_phase in COMPLETION_CLEANUP_PHASES
    slice_start_cleanup_required = cleanup_phase in SLICE_START_CLEANUP_PHASES
    close_api_available = bool(payload.get("close_api_available", payload.get("close_agent_available", True)))
    closed_ids = {str(item) for item in _as_list(payload.get("closed_agent_ids")) if str(item)}
    cleanup_blockers = [str(item) for item in _as_list(payload.get("cleanup_blockers")) if str(item)]
    reattach_result = (
        payload.get("subagent_reattach_result")
        or payload.get("habit_subagent_reattach_result")
        or payload.get("reattach_result")
    )
    reattach_gate_status = ""
    reattach_required_before_cleanup = False
    if reattach_result is not None:
        if not isinstance(reattach_result, dict):
            cleanup_blockers.append("subagent_reattach_result must be a JSON object")
        else:
            reattach_gate_status = str(reattach_result.get("reattach_gate_status") or "").strip()
            if reattach_gate_status and reattach_gate_status != "not_required":
                reattach_required_before_cleanup = True
                cleanup_blockers.append("reattach required before cleanup")
    explicit_excluded_ids = {
        str(item) for item in _as_list(payload.get("excluded_agent_ids")) if str(item)
    }
    ownership_agent_ids = {
        str(item)
        for item in (
            _as_list(payload.get("task_record_agent_evidence_ids"))
            + _as_list(payload.get("resume_card_agent_evidence_ids"))
        )
        if str(item)
    }
    current_run_agent_ids = {
        str(item)
        for item in (
            _as_list(payload.get("current_run_agent_ids"))
            + _as_list(payload.get("current_spawned_agent_ids"))
            + _as_list(payload.get("spawned_agent_ids"))
        )
        if str(item)
    }
    ownership_agent_ids |= current_run_agent_ids
    current_task_id = str(payload.get("current_task_id") or "")
    current_global_task_no = str(payload.get("current_global_task_no") or "")
    excluded_agent_ids: list[str] = sorted(explicit_excluded_ids)
    inventory_source = str(payload.get("inventory_source") or "").strip()
    inventory_provided = "visible_agents" in payload or "stale_managed_agent_ids" in payload
    inventory_status = "provided" if inventory_provided and inventory_source else "missing"
    inventory_errors: list[str] = []
    enumerated_agent_count = 0

    if "visible_agents" in payload:
        visible_agents = payload.get("visible_agents")
        if not isinstance(visible_agents, list):
            stale_ids = []
            remaining_ids = []
            closed_agent_count = 0
            remaining_agent_count: int | str = 0
            inventory_errors.append("visible_agents must be a list from a checked inventory")
        else:
            enumerated_agent_count = len(visible_agents)
            stale_ids, visible_excluded_ids = _visible_agent_scope(
                visible_agents,
                ownership_agent_ids=ownership_agent_ids,
                current_task_id=current_task_id,
                current_global_task_no=current_global_task_no,
            )
            excluded_agent_ids = sorted(explicit_excluded_ids | set(visible_excluded_ids))
            remaining_ids = [agent_id for agent_id in stale_ids if agent_id not in closed_ids]
            closed_agent_count = len(stale_ids) - len(remaining_ids)
            remaining_agent_count = len(remaining_ids)
    elif "stale_managed_agent_ids" in payload:
        stale_ids = [str(item) for item in _as_list(payload.get("stale_managed_agent_ids")) if str(item)]
        enumerated_agent_count = int(payload.get("enumerated_agent_count") or len(stale_ids))
        closed_agent_count = int(payload.get("closed_agent_count") or len(closed_ids & set(stale_ids)))
        remaining_agent_count = payload.get("remaining_agent_count")
        if remaining_agent_count is None:
            remaining_agent_count = max(0, len(stale_ids) - closed_agent_count)
    else:
        stale_ids = []
        closed_agent_count = 0
        remaining_agent_count = 0
        cleanup_blockers.append("agent inventory required before cleanup can be not_needed")

    stale_id_set = set(stale_ids)
    missing_current_run_ids = sorted(current_run_agent_ids - stale_id_set - closed_ids - explicit_excluded_ids)
    if missing_current_run_ids:
        stale_ids = sorted(stale_id_set | set(missing_current_run_ids))
        if isinstance(remaining_agent_count, int) and not isinstance(remaining_agent_count, bool):
            remaining_agent_count += len(missing_current_run_ids)
    remaining_current_run_agent_ids = sorted(current_run_agent_ids - closed_ids - explicit_excluded_ids)
    if end_of_task_cleanup_required and (
        "current_run_agent_ids" not in payload
        and "current_spawned_agent_ids" not in payload
        and "spawned_agent_ids" not in payload
    ):
        cleanup_blockers.append("end_of_task cleanup requires current_run_agent_ids inventory")

    protected_close_attempts = sorted(closed_ids & set(excluded_agent_ids))
    if protected_close_attempts:
        cleanup_blockers.append("attempted to close protected agent")
    known_closeable_ids = set(stale_ids) | ownership_agent_ids
    unobserved_closed_ids = sorted(closed_ids - known_closeable_ids - explicit_excluded_ids - set(excluded_agent_ids))
    if unobserved_closed_ids:
        cleanup_blockers.append("closed_agent_ids must come from visible or owned inventory")

    status: str
    cleanup_blockers.extend(inventory_errors)
    if not inventory_provided or not inventory_source:
        status = "blocked"
        if inventory_provided and not inventory_source:
            cleanup_blockers.append("inventory_source is required before cleanup can be not_needed")
        remaining_count_value = 0
    elif isinstance(remaining_agent_count, bool) or not isinstance(remaining_agent_count, int):
        status = "blocked"
        cleanup_blockers.append("remaining_agent_count must be an integer")
        remaining_count_value = 0
    else:
        remaining_count_value = remaining_agent_count
        if cleanup_blockers:
            status = "blocked"
        elif not stale_ids and remaining_count_value == 0 and inventory_source not in {"visible_runtime_scan", "manual_confirmed_visible_scan"}:
            status = "blocked"
            cleanup_blockers.append("not_needed requires visible runtime scan inventory")
        elif not stale_ids and remaining_count_value == 0:
            status = "not_needed"
        elif not close_api_available and remaining_count_value > 0:
            status = "blocked"
            cleanup_blockers.append("close_agent capability unavailable for habit-managed runtime sub-agents")
        elif remaining_count_value == 0:
            status = "satisfied"
        else:
            status = "partial"

    spawn_allowed = status in {"satisfied", "not_needed"}
    completion_allowed = spawn_allowed and not remaining_current_run_agent_ids and not cleanup_blockers
    blocked_actions = [] if spawn_allowed and completion_allowed else list(CLEANUP_BLOCKED_ACTIONS)
    return {
        "cleanup_phase": cleanup_phase,
        "cleanup_scope": "habit_managed_runtime_subagents_current_conversation",
        "agent_inventory_status": inventory_status,
        "inventory_source": inventory_source,
        "enumerated_agent_count": enumerated_agent_count,
        "inventory_errors": inventory_errors,
        "not_needed_requires_checked_inventory": True,
        "agent_cleanup_status": status,
        "stale_managed_agent_ids": stale_ids,
        "current_run_agent_ids": sorted(current_run_agent_ids),
        "remaining_current_run_agent_ids": remaining_current_run_agent_ids,
        "closed_agent_count": closed_agent_count,
        "remaining_agent_count": remaining_count_value,
        "cleanup_blockers": cleanup_blockers,
        "reattach_gate_status": reattach_gate_status,
        "reattach_required_before_cleanup": reattach_required_before_cleanup,
        "excluded_agent_ids": excluded_agent_ids,
        "protected_close_attempts": protected_close_attempts,
        "unobserved_closed_agent_ids": unobserved_closed_ids,
        "task_record_agent_evidence_ids": sorted(
            str(item) for item in _as_list(payload.get("task_record_agent_evidence_ids")) if str(item)
        ),
        "resume_card_agent_evidence_ids": sorted(
            str(item) for item in _as_list(payload.get("resume_card_agent_evidence_ids")) if str(item)
        ),
        "current_task_id": current_task_id,
        "current_global_task_no": current_global_task_no,
        "must_not_close_categories": MUST_NOT_CLOSE_CATEGORIES,
        "end_of_task_cleanup_required": end_of_task_cleanup_required,
        "slice_start_cleanup_required": slice_start_cleanup_required,
        "cleanup_previous_slice_agents_before_spawn": slice_start_cleanup_required,
        "real_process_action_performed": False,
        "spawn_allowed_after_cleanup": spawn_allowed,
        "continuation_allowed": spawn_allowed,
        "completion_allowed": completion_allowed,
        "respawn_required_before_next_slice": slice_start_cleanup_required,
        "fresh_agent_cohort_required_after_cleanup": slice_start_cleanup_required,
        "spawn_max_parallel_after_cleanup_required": slice_start_cleanup_required,
        "blocked_actions": blocked_actions,
        "allowed_next_actions": ["spawn fresh habit cohort"] if spawn_allowed else ["report cleanup gate status"],
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Evaluate habit agent cleanup status from JSON input.")
    parser.add_argument("--input-file", default="", help="JSON input file; stdin is used when omitted")
    parser.add_argument("--format", choices=("json",), default="json")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.input_file:
            raw = open(args.input_file, encoding="utf-8").read()
        else:
            raw = sys.stdin.read()
        payload = json.loads(raw or "{}")
        if not isinstance(payload, dict):
            raise ValueError("input must be a JSON object")
    except Exception as exc:
        print(json.dumps({"status": "invalid", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    result = evaluate_cleanup_gate(payload)
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
