#!/usr/bin/env python3
"""Deterministic evaluator for habit runtime sub-agent reattach.

This module never closes, resumes, or starts agents. It only decides whether a
resumed habit/wizard run must reattach to visible habit-managed runtime
sub-agents before cleanup, respawn, or completion claims.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any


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
ACTIVE_AGENT_STATUSES = {
    "running",
    "waiting",
    "spawned",
    "started",
    "in_progress",
    "in-progress",
    "active",
}
LIVE_OBSERVATION_STATUSES = {"live", "fresh", "active", "running", "reachable"}
COMPLETED_AGENT_STATUSES = {"completed", "complete", "done", "accepted", "closed"}
RESULT_READY_STATUSES = {"ready", "result_ready", "done", "completed", "accepted"}
ABANDONED_TASK_STATUSES = {"abandoned", "closed", "cancelled", "canceled", "superseded", "finished"}
BLOCKED_ACTIONS_BEFORE_REATTACH = [
    "cleanup live same-task habit sub-agent",
    "cleanup result-ready same-task habit sub-agent",
    "respawn duplicate habit sub-agent",
    "reassign same-task habit sub-agent",
    "overwrite sub-agent result",
    "continue solo implementation",
    "claim completed",
    "claim PASS",
    "commit",
    "push",
]
ALLOWED_NEXT_ACTIONS = [
    "wait_agent or resume_agent for live same-task sub-agent",
    "ingest existing sub-agent result",
    "ask same-task sub-agent to reheartbeat",
    "manual attach same-task sub-agent",
    "cleanup only after abandonment or different-task confirmation",
]
MUST_NOT_CLOSE_CATEGORIES = [
    "live same-task habit sub-agent",
    "result-ready same-task habit sub-agent",
    "same-task agent with unknown contact until manual attach resolves it",
    "other-task live habit sub-agent without abandonment confirmation",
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


def _boolish(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    if isinstance(value, (int, float)):
        return value != 0
    return str(value).strip().lower() in {"1", "true", "yes", "y", "on", "live", "fresh", "ready"}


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
        str(agent.get("current_task_id") or ""),
    }
    agent_global_task_nos = {
        str(agent.get("global_task_no") or ""),
        str(agent.get("current_global_task_no") or ""),
        str(agent.get("task_no") or ""),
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


def _same_task(agent: dict[str, Any], *, current_task_id: str, current_global_task_no: str) -> bool:
    agent_task_ids = {
        str(agent.get("task_id") or ""),
        str(agent.get("task") or ""),
        str(agent.get("current_task_id") or ""),
    }
    agent_global_task_nos = {
        str(agent.get("global_task_no") or ""),
        str(agent.get("current_global_task_no") or ""),
        str(agent.get("task_no") or ""),
    }
    return (
        bool(current_task_id) and current_task_id in agent_task_ids
    ) or (
        bool(current_global_task_no) and current_global_task_no in agent_global_task_nos
    )


def _contact_status(agent: dict[str, Any]) -> str:
    status = str(agent.get("status") or agent.get("agent_status") or "").strip().lower()
    last_seen_status = str(agent.get("last_seen_status") or agent.get("contact_status") or "").strip().lower()
    result_status = str(agent.get("result_status") or agent.get("sub_agent_result_status") or "").strip().lower()

    if _boolish(agent.get("result_ready")) or result_status in RESULT_READY_STATUSES:
        return "result_ready_uningested"
    if agent.get("result_json_path") and _boolish(agent.get("result_path_exists")):
        return "result_ready_uningested"
    if status in COMPLETED_AGENT_STATUSES:
        return "completed"
    if _boolish(agent.get("heartbeat_fresh")) or last_seen_status in LIVE_OBSERVATION_STATUSES:
        return "live_runtime_observed"
    if status in ACTIVE_AGENT_STATUSES:
        return "live_runtime_status"
    if _boolish(agent.get("pid_alive")):
        return "live_pid_no_heartbeat"
    return "orphaned_needs_manual_attach"


def _task_abandoned(payload: dict[str, Any]) -> bool:
    status = str(
        payload.get("task_continuation_status")
        or payload.get("previous_task_status")
        or payload.get("task_status")
        or ""
    ).strip().lower()
    return _boolish(payload.get("abandonment_confirmed")) or status in ABANDONED_TASK_STATUSES


def _decision_for_agent(
    agent: dict[str, Any],
    *,
    same_task: bool,
    contact_status: str,
    abandoned: bool,
) -> str:
    if same_task:
        if contact_status == "result_ready_uningested":
            return "ingest_result_now"
        if contact_status in {"live_runtime_observed", "live_runtime_status"}:
            return "keep_assigned_and_wait"
        if contact_status == "live_pid_no_heartbeat":
            return "ask_agent_to_reheartbeat"
        if contact_status == "completed":
            return "record_completed_result"
        return "manual_attach_required"
    if abandoned:
        return "cleanup_after_abandonment"
    return "manual_decision_required"


def _dedupe_sorted(values: list[str]) -> list[str]:
    return sorted({value for value in values if value})


def evaluate_habit_subagent_reattach_gate(payload: dict[str, Any]) -> dict[str, Any]:
    current_task_id = str(payload.get("current_task_id") or "")
    current_global_task_no = str(payload.get("current_global_task_no") or payload.get("global_task_no") or "")
    parent_process_status = str(payload.get("parent_process_status") or payload.get("main_agent_status") or "unknown")
    inventory_source = str(payload.get("inventory_source") or "").strip()
    inventory_provided = "visible_agents" in payload
    reattach_blockers = [str(item) for item in _as_list(payload.get("reattach_blockers")) if str(item)]
    abandoned = _task_abandoned(payload)
    ownership_agent_ids = {
        str(item)
        for item in (
            _as_list(payload.get("task_record_agent_evidence_ids"))
            + _as_list(payload.get("resume_card_agent_evidence_ids"))
            + _as_list(payload.get("current_run_agent_ids"))
            + _as_list(payload.get("current_spawned_agent_ids"))
            + _as_list(payload.get("spawned_agent_ids"))
        )
        if str(item)
    }

    agents: list[dict[str, Any]] = []
    excluded_agent_ids: list[str] = []
    same_task_live_agent_ids: list[str] = []
    result_ingest_agent_ids: list[str] = []
    reheartbeat_agent_ids: list[str] = []
    completed_agent_ids: list[str] = []
    manual_attach_agent_ids: list[str] = []
    manual_decision_agent_ids: list[str] = []
    cleanup_allowed_agent_ids: list[str] = []

    if not inventory_provided:
        reattach_blockers.append("agent inventory required before reattach can be not_required")
        visible_agents: list[Any] = []
    else:
        visible_agents_value = payload.get("visible_agents")
        if not isinstance(visible_agents_value, list):
            reattach_blockers.append("visible_agents must be a list from a checked inventory")
            visible_agents = []
        else:
            visible_agents = visible_agents_value

    if inventory_provided and not inventory_source:
        reattach_blockers.append("inventory_source is required before reattach can be not_required")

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
            excluded_agent_ids.append(agent_id)
            continue

        same = _same_task(item, current_task_id=current_task_id, current_global_task_no=current_global_task_no)
        contact = _contact_status(item)
        decision = _decision_for_agent(item, same_task=same, contact_status=contact, abandoned=abandoned)
        cleanup_allowed = decision == "cleanup_after_abandonment"
        entry = {
            "id": agent_id,
            "task_id": str(item.get("task_id") or item.get("task") or ""),
            "global_task_no": str(item.get("global_task_no") or item.get("current_global_task_no") or item.get("task_no") or ""),
            "same_task": same,
            "contact_status": contact,
            "reattach_decision": decision,
            "cleanup_allowed": cleanup_allowed,
        }
        agents.append(entry)

        if decision == "keep_assigned_and_wait":
            same_task_live_agent_ids.append(agent_id)
        elif decision == "ingest_result_now":
            result_ingest_agent_ids.append(agent_id)
        elif decision == "ask_agent_to_reheartbeat":
            reheartbeat_agent_ids.append(agent_id)
        elif decision == "record_completed_result":
            completed_agent_ids.append(agent_id)
        elif decision == "manual_attach_required":
            manual_attach_agent_ids.append(agent_id)
        elif decision == "manual_decision_required":
            manual_decision_agent_ids.append(agent_id)
        elif decision == "cleanup_after_abandonment":
            cleanup_allowed_agent_ids.append(agent_id)

    reattach_required_before_cleanup = bool(
        same_task_live_agent_ids
        or result_ingest_agent_ids
        or reheartbeat_agent_ids
        or completed_agent_ids
        or manual_attach_agent_ids
    )
    if reattach_blockers or manual_attach_agent_ids:
        gate_status = "blocked"
    elif manual_decision_agent_ids:
        gate_status = "needs_user_decision"
    elif reattach_required_before_cleanup:
        gate_status = "required"
    else:
        gate_status = "not_required"

    cleanup_allowed = (
        gate_status == "not_required"
        and not manual_decision_agent_ids
        and not reattach_required_before_cleanup
    )
    continuation_allowed = gate_status == "not_required"

    return {
        "reattach_gate_status": gate_status,
        "parent_process_status": parent_process_status,
        "current_task_id": current_task_id,
        "current_global_task_no": current_global_task_no,
        "inventory_source": inventory_source,
        "agent_inventory_status": "provided" if inventory_provided and inventory_source else "missing",
        "agents": agents,
        "excluded_agent_ids": _dedupe_sorted(excluded_agent_ids),
        "same_task_live_agent_ids": _dedupe_sorted(same_task_live_agent_ids),
        "result_ingest_agent_ids": _dedupe_sorted(result_ingest_agent_ids),
        "reheartbeat_agent_ids": _dedupe_sorted(reheartbeat_agent_ids),
        "completed_agent_ids": _dedupe_sorted(completed_agent_ids),
        "manual_attach_agent_ids": _dedupe_sorted(manual_attach_agent_ids),
        "manual_decision_agent_ids": _dedupe_sorted(manual_decision_agent_ids),
        "cleanup_allowed_agent_ids": _dedupe_sorted(cleanup_allowed_agent_ids),
        "reattach_required_before_cleanup": reattach_required_before_cleanup,
        "cleanup_allowed": cleanup_allowed,
        "continuation_allowed": continuation_allowed,
        "allowed_next_actions": ALLOWED_NEXT_ACTIONS,
        "blocked_actions_before_reattach": BLOCKED_ACTIONS_BEFORE_REATTACH,
        "blocked_actions": BLOCKED_ACTIONS_BEFORE_REATTACH if gate_status != "not_required" else [],
        "must_not_close_categories": MUST_NOT_CLOSE_CATEGORIES,
        "reattach_blockers": _dedupe_sorted(reattach_blockers),
        "real_process_action_performed": False,
    }


def _read_payload(args: argparse.Namespace) -> dict[str, Any]:
    raw: str
    if args.input_file:
        with open(args.input_file, "r", encoding="utf-8") as handle:
            raw = handle.read()
    else:
        raw = sys.stdin.read()
    if not raw.strip():
        return {}
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("payload must be a JSON object")
    return data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate habit sub-agent reattach gate.")
    parser.add_argument("--input-file", help="Read JSON payload from file instead of stdin.")
    parser.add_argument("--format", choices=["json"], default="json")
    args = parser.parse_args(argv)
    try:
        payload = _read_payload(args)
        result = evaluate_habit_subagent_reattach_gate(payload)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False, sort_keys=True), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
