#!/usr/bin/env python3
"""Selftest habit adaptive agent pool continuity rules."""

from __future__ import annotations

import json
from typing import Any

from habit_concurrency import plan_adaptive_concurrency
from habit_gate import evaluate_habit_gate


def expect(condition: bool, message: str, problems: list[str]) -> None:
    if not condition:
        problems.append(message)


def ready_unit(work_unit_id: str, resource_class: str = "readonly", *, write_path: str = "") -> dict[str, Any]:
    unit: dict[str, Any] = {
        "work_unit_id": work_unit_id,
        "scope": f"scope/{work_unit_id}",
        "scope_key": f"scope:{work_unit_id}",
        "resource_class": resource_class,
        "state": "ready",
        "depends_on": [],
        "allowed_paths": ["."],
        "no_touch_paths": [],
        "risk_level": "low",
        "verification_hint": "selftest",
    }
    if resource_class == "write_candidate":
        unit["worktree_id"] = f"wt-{work_unit_id}"
        unit["write_paths"] = [write_path or f"src/{work_unit_id}.py"]
    return unit


def evidence(work_unit_id: str, runtime_agent_id: str) -> dict[str, Any]:
    return {
        "role": "Primary Specialist / Investigation",
        "runtime_agent_id": runtime_agent_id,
        "status": "completed",
        "one_line_result": "ok",
        "scope": f"scope/{work_unit_id}",
        "scope_key": f"scope:{work_unit_id}",
        "work_unit_id": work_unit_id,
        "evidence_links": [f"artifact://{work_unit_id}"],
    }


def cleanup_ok(**extra: Any) -> dict[str, Any]:
    result: dict[str, Any] = {
        "agent_cleanup_status": "satisfied",
        "agent_inventory_status": "provided",
        "inventory_source": "visible_runtime_scan",
        "cleanup_blockers": [],
    }
    result.update(extra)
    return result


def check_planner_pool_continuity(problems: list[str]) -> None:
    explicit_ready = [ready_unit("wu-a"), ready_unit("wu-b"), ready_unit("wu-c")]
    explicit = plan_adaptive_concurrency(
        {
            "requested_skill": "wuyong-habit-full",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "active_agent_count": 0,
            "runtime_spawn_capacity": 4,
            "ready_work_units": explicit_ready,
        }
    )
    for field in (
        "explicit_delegation_intent",
        "explicit_workflow_intent",
        "host_delegation_capability",
        "active_agent_pool_record",
        "serial_critical_section_status",
        "verifier_wave_required",
        "verifier_wave_recommendation",
        "pool_continuity_status",
        "next_wave_work_units",
        "downshift_record",
    ):
        expect(field in explicit, f"planner missing required field: {field}", problems)
    expect(explicit.get("explicit_delegation_intent") is True, "explicit habit-full must set explicit_delegation_intent", problems)
    expect(explicit.get("spawn_decision") != "no_spawn", "explicit full + ready>=2 + host available must not no_spawn", problems)
    expect(explicit.get("spawn_batch_size", 0) >= 2, "explicit full ready wave should spawn at least two agents", problems)

    explicit_ultra = plan_adaptive_concurrency(
        {
            "requested_skill": "wuyong-habit-ultra",
            "activation_text": "$wuyong-habit-ultra",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "active_agent_count": 0,
            "runtime_spawn_capacity": 8,
            "ready_work_units": [ready_unit("ultra-a"), ready_unit("ultra-b"), ready_unit("ultra-c"), ready_unit("ultra-d")],
        }
    )
    expect(explicit_ultra.get("explicit_delegation_intent") is True, "explicit ultra must set explicit_delegation_intent", problems)
    expect(explicit_ultra.get("explicit_workflow_intent") is False, "explicit ultra without workflow text must stay non-workflow", problems)
    expect(explicit_ultra.get("spawn_decision") == "spawn", "explicit ultra + host available + ready units must spawn without workflow intent", problems)
    expect(explicit_ultra.get("spawn_batch_size", 0) >= 2, "explicit ultra ready wave should spawn at least two agents", problems)

    unknown_host = plan_adaptive_concurrency(
        {
            "requested_skill": "wuyong-habit-ultra",
            "task_phase": "execution",
            "host_delegation_capability": "unknown",
            "active_agent_count": 0,
            "ready_work_units": [ready_unit("wu-1"), ready_unit("wu-2")],
        }
    )
    expect(unknown_host.get("host_delegation_capability") == "unknown", "host capability unknown must be explicit", problems)
    expect(unknown_host.get("spawn_decision") in {"planning_required", "blocked"}, "unknown host must not silently spawn or no_spawn", problems)
    expect(unknown_host.get("spawn_driver_status") == "host_capability_required", "unknown host must require host capability", problems)
    expect(unknown_host.get("downshift_record", {}).get("status") == "host_capability_required", "unknown host must emit downshift_record", problems)

    unavailable_host = plan_adaptive_concurrency(
        {
            "requested_skill": "wuyong-habit-full",
            "task_phase": "execution",
            "host_delegation_capability": "unavailable",
            "active_agent_count": 0,
            "runtime_spawn_capacity": 4,
            "ready_work_units": [ready_unit("wu-1"), ready_unit("wu-2")],
        }
    )
    expect(unavailable_host.get("spawn_driver_status") == "host_capability_required", "unavailable host must require host capability", problems)
    expect(unavailable_host.get("spawn_decision") in {"planning_required", "blocked"}, "unavailable host must downshift instead of no_spawn", problems)

    verifier_refill = plan_adaptive_concurrency(
        {
            "habit_mode": "wuyong-habit-full",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "active_agent_count": 1,
            "runtime_spawn_capacity": 4,
            "closed_agent_count": 2,
            "remaining_readonly_verifier_units": 2,
            "ready_work_units": [
                ready_unit("verify-a", "verification"),
                ready_unit("verify-b", "verification"),
            ],
        }
    )
    expect(verifier_refill.get("pool_continuity_status") == "refill_required", "closed agents + verifier backlog must require refill", problems)
    expect(verifier_refill.get("verifier_wave_required") is True, "verifier backlog must require verifier wave", problems)
    expect(
        [item.get("work_unit_id") for item in verifier_refill.get("verifier_wave_recommendation", {}).get("work_units", [])] == ["verify-a", "verify-b"],
        "verifier wave recommendation must preserve verifier work units",
        problems,
    )

    low_active_refill = plan_adaptive_concurrency(
        {
            "habit_mode": "wuyong-habit-lite",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "active_agent_count": 1,
            "runtime_spawn_capacity": 3,
            "remaining_readonly_verifier_units": 2,
            "ready_work_units": [ready_unit("verify-a", "verification"), ready_unit("verify-b", "verification")],
        }
    )
    expect(low_active_refill.get("pool_continuity_status") == "refill_required", "current_active<=1 + verifier backlog must require refill", problems)

    serial = plan_adaptive_concurrency(
        {
            "habit_mode": "wuyong-habit-full",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "active_agent_count": 0,
            "runtime_spawn_capacity": 4,
            "serial_critical_section_active": True,
            "ready_work_units": [
                ready_unit("writer", "write_candidate", write_path="src/shared.py"),
                ready_unit("verify-a", "verification"),
                ready_unit("audit-a", "readonly"),
            ],
        }
    )
    expect(serial.get("serial_critical_section_status") == "active", "serial critical section must be explicit", problems)
    runnable_classes = {item.get("resource_class") for item in serial.get("runnable_now", [])}
    expect("write_candidate" not in runnable_classes, "serial critical section must forbid writer wave", problems)
    expect(runnable_classes <= {"readonly", "verification"}, "serial critical section may only run readonly verifier/auditor work", problems)

    serial_completed = plan_adaptive_concurrency(
        {
            "habit_mode": "wuyong-habit-full",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "active_agent_count": 1,
            "runtime_spawn_capacity": 4,
            "serial_critical_section_status": "completed",
            "remaining_readonly_verifier_units": 2,
            "ready_work_units": [ready_unit("verify-after-a", "verification"), ready_unit("verify-after-b", "verification")],
        }
    )
    expect(serial_completed.get("serial_critical_section_status") == "completed", "serial critical section completed status must be preserved", problems)
    expect(serial_completed.get("verifier_wave_required") is True, "completed serial critical section + verifier backlog must require verifier wave", problems)
    expect(serial_completed.get("pool_continuity_status") == "refill_required", "completed serial critical section must refill verifier wave", problems)


def check_closed_worker_evidence_rejected(problems: list[str]) -> None:
    closed_evidence = [
        evidence("wu-a", "closed-agent-1"),
        evidence("wu-b", "active-agent-2"),
    ]
    result = evaluate_habit_gate(
        "wuyong-habit-lite",
        2,
        closed_evidence,
        "satisfied",
        "execution",
        cleanup_result=cleanup_ok(closed_agent_ids=["closed-agent-1"], closed_agent_count=1),
        concurrency_inputs={
            "habit_mode": "wuyong-habit-lite",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "active_agent_count": 2,
            "runtime_spawn_capacity": 2,
            "ready_work_units": [ready_unit("wu-a"), ready_unit("wu-b")],
        },
    )
    expect(result.get("activation_status") != "satisfied", "closed worker evidence must not satisfy active gate", problems)
    expect("closed-agent-1" in result.get("closed_worker_evidence_runtime_ids", []), "closed worker evidence id must be reported", problems)
    expect(result.get("evidence_status") == "blocked", "closed worker evidence must block evidence_status", problems)


def check_downshift_record_validation(problems: list[str]) -> None:
    result = evaluate_habit_gate(
        "wuyong-habit-ultra",
        0,
        [],
        "not_required",
        "execution",
        cleanup_result=cleanup_ok(),
        concurrency_inputs={
            "requested_skill": "wuyong-habit-ultra",
            "activation_text": "$wuyong-habit-ultra",
            "task_phase": "execution",
            "host_delegation_capability": "unknown",
            "active_agent_count": 0,
            "ready_work_units": [ready_unit("wu-a"), ready_unit("wu-b")],
        },
    )
    expect(result.get("downshift_record_required") is True, "explicit ultra host unknown must require downshift_record", problems)
    expect(result.get("downshift_record_ok") is True, "planner-produced downshift_record must satisfy gate schema", problems)
    expect(result.get("activation_status") != "satisfied", "host unknown downshift cannot satisfy execution", problems)


def main() -> int:
    problems: list[str] = []
    check_planner_pool_continuity(problems)
    check_closed_worker_evidence_rejected(problems)
    check_downshift_record_validation(problems)
    status = "PASS" if not problems else "FAIL"
    print(json.dumps({"status": status, "problems": problems}, ensure_ascii=False, indent=2))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
