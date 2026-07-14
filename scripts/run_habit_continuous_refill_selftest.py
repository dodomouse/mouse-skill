#!/usr/bin/env python3
"""Selftest continuous agent refill planning for habit profiles."""

from __future__ import annotations

import json
from typing import Any

from habit_concurrency import plan_adaptive_concurrency


def expect(condition: bool, message: str, problems: list[str]) -> None:
    if not condition:
        problems.append(message)


def ready_unit(work_unit_id: str, resource_class: str = "readonly", *, scope: str = "", write_path: str = "") -> dict[str, Any]:
    unit: dict[str, Any] = {
        "work_unit_id": work_unit_id,
        "scope": scope or f"scope/{work_unit_id}",
        "scope_key": scope or f"scope:{work_unit_id}",
        "resource_class": resource_class,
        "state": "ready",
        "depends_on": [],
        "allowed_paths": ["."],
        "no_touch_paths": [".git"],
        "risk_level": "low",
        "verification_hint": "selftest",
    }
    if resource_class == "write_candidate":
        unit["worktree_id"] = f"wt-{work_unit_id}"
        unit["write_paths"] = [write_path or f"src/{work_unit_id}.py"]
        unit["allowed_paths"] = ["src"]
    return unit


def ready_units(count: int, prefix: str = "wu", resource_class: str = "readonly") -> list[dict[str, Any]]:
    return [ready_unit(f"{prefix}-{index}", resource_class, scope=f"{prefix}:{index}") for index in range(1, count + 1)]


def auditor_unit(work_unit_id: str, *, scope: str = "") -> dict[str, Any]:
    unit = ready_unit(work_unit_id, "readonly", scope=scope or f"audit:{work_unit_id}")
    unit["role"] = "independent-auditor"
    unit["verification_hint"] = "audit"
    return unit


def work_unit_ids(items: list[dict[str, Any]]) -> set[str]:
    return {str(item.get("work_unit_id") or "") for item in items if item.get("work_unit_id")}


def check_full_refill_after_agent_exit(problems: list[str]) -> None:
    plan = plan_adaptive_concurrency(
        {
            "requested_skill": "wuyong-habit-full",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "runtime_spawn_capacity": 4,
            "current_active_agent_count": 1,
            "closed_agent_count": 3,
            "continuous_refill": True,
            "ready_work_units": ready_units(4),
        }
    )
    refill = plan.get("continuous_refill", {})
    expect(plan.get("habit_profile") == "full", "full refill plan must normalize to full", problems)
    expect(refill.get("enabled") is True, "full refill must enable continuous_refill", problems)
    expect(refill.get("status") in {"refill_required", "refill_ready"}, "full refill must be required/ready", problems)
    expect(plan.get("spawn_decision") == "spawn", "full refill must spawn when host is available", problems)
    expect(plan.get("spawn_batch_size") == 3, f"full refill spawn_batch_size must be 3: {plan.get('spawn_batch_size')}", problems)
    expect(plan.get("current_active_agent_count") == 1, "full refill must preserve current active count", problems)
    expect(plan.get("effective_target_agent_count") == 4, "full refill target must be 4", problems)
    expect(plan.get("runnable_now_count") == 3, "full refill must schedule three runnable units", problems)
    expect(plan.get("scale_decision") == "scale_up", "full refill must scale up instead of hold", problems)


def check_ultra_refill_until_exhausted(problems: list[str]) -> None:
    plan = plan_adaptive_concurrency(
        {
            "requested_skill": "wuyong-habit-ultra",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "runtime_spawn_capacity": 8,
            "current_active_agent_count": 3,
            "closed_agent_count": 5,
            "continuous_refill": True,
            "ready_work_units": ready_units(12, prefix="ultra"),
        }
    )
    refill = plan.get("continuous_refill", {})
    expect(plan.get("habit_profile") == "ultra", "ultra refill plan must normalize to ultra", problems)
    expect(plan.get("desired_target_agent_count", 0) >= 8, "ultra desired target must be at least 8", problems)
    expect(plan.get("effective_target_agent_count") == 8, "ultra effective target must be runtime capacity 8", problems)
    expect(plan.get("spawn_batch_size") == 5, f"ultra refill spawn_batch_size must be 5: {plan.get('spawn_batch_size')}", problems)
    expect(refill.get("maintain_until_exhausted") is True, "ultra refill must maintain until exhausted", problems)
    expect(refill.get("remaining_ready_work_unit_count", 0) > 0, "ultra refill must report remaining ready units", problems)


def check_lite_refill_to_two(problems: list[str]) -> None:
    plan = plan_adaptive_concurrency(
        {
            "requested_skill": "wuyong-habit-lite",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "runtime_spawn_capacity": 2,
            "current_active_agent_count": 0,
            "closed_agent_count": 1,
            "continuous_refill": True,
            "ready_work_units": ready_units(2, prefix="lite"),
        }
    )
    refill = plan.get("continuous_refill", {})
    expect(plan.get("habit_profile") == "lite", "lite refill plan must normalize to lite", problems)
    expect(plan.get("spawn_batch_size") == 2, "lite refill must spawn two agents when two slots are open", problems)
    expect(refill.get("status") in {"refill_required", "refill_ready"}, "lite refill must be required/ready", problems)


def check_serial_critical_section_refill_rules(problems: list[str]) -> None:
    plan = plan_adaptive_concurrency(
        {
            "requested_skill": "wuyong-habit-full",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "runtime_spawn_capacity": 4,
            "current_active_agent_count": 1,
            "closed_agent_count": 3,
            "serial_critical_section_status": "active",
            "continuous_refill": True,
            "ready_work_units": [
                ready_unit("write-a", "write_candidate", write_path="src/shared.py"),
                ready_unit("write-b", "write_candidate", write_path="src/other.py"),
                ready_unit("verify-a", "verification"),
                ready_unit("audit-a", "readonly"),
            ],
        }
    )
    deferred_reasons = " ".join(str(item.get("deferred_reason", "")) for item in plan.get("deferred_work_units", []))
    runnable_classes = {item.get("resource_class") for item in plan.get("runnable_now", [])}
    refill_reasons = " ".join(plan.get("continuous_refill", {}).get("no_refill_reasons", []))
    expect("write_candidate" not in runnable_classes, "serial section must not refill write candidates", problems)
    expect(runnable_classes <= {"readonly", "verification"}, "serial section may only refill readonly/verifier work", problems)
    expect("serial_critical_section_active" in deferred_reasons, "serial-blocked write units must record deferred reason", problems)
    expect("serial_critical_section_active" in refill_reasons, "continuous_refill must record serial critical section reason", problems)


def check_host_unavailable_downshift(problems: list[str]) -> None:
    plan = plan_adaptive_concurrency(
        {
            "requested_skill": "wuyong-habit-full",
            "task_phase": "execution",
            "host_delegation_capability": "unavailable",
            "current_active_agent_count": 1,
            "ready_work_units": ready_units(4, prefix="host"),
            "continuous_refill": True,
        }
    )
    refill = plan.get("continuous_refill", {})
    downshift = plan.get("downshift_record", {})
    expect(plan.get("spawn_driver_status") == "host_capability_required", "host unavailable must require host capability", problems)
    expect(refill.get("status") == "host_capability_required", "continuous refill must report host_capability_required", problems)
    expect(downshift.get("required") is True, "host unavailable must require downshift record", problems)
    expect(downshift.get("status") == "host_capability_required", "downshift status must be host_capability_required", problems)
    expect(plan.get("spawn_decision") != "no_spawn", "host unavailable must not silently no_spawn as success", problems)


def check_completed_units_not_refilled(problems: list[str]) -> None:
    plan = plan_adaptive_concurrency(
        {
            "requested_skill": "wuyong-habit-full",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "runtime_spawn_capacity": 4,
            "current_active_agent_count": 1,
            "closed_agent_count": 2,
            "continuous_refill": True,
            "completed_work_unit_ids": ["wu-done"],
            "ready_work_units": [
                ready_unit("wu-done"),
                ready_unit("wu-next-1"),
                ready_unit("wu-next-2"),
            ],
        }
    )
    runnable_ids = work_unit_ids(plan.get("runnable_now", []))
    deferred = plan.get("deferred_work_units", [])
    expect("wu-done" not in runnable_ids, "completed work unit must not be refilled", problems)
    expect(
        any(item.get("work_unit_id") == "wu-done" and item.get("deferred_reason") == "already_completed" for item in deferred),
        "completed work unit must be deferred with already_completed",
        problems,
    )
    expect(plan.get("spawn_batch_size", 0) <= 2, "completed unit must not inflate spawn batch", problems)


def check_failed_units_not_refilled(problems: list[str]) -> None:
    plan = plan_adaptive_concurrency(
        {
            "requested_skill": "wuyong-habit-full",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "runtime_spawn_capacity": 4,
            "current_active_agent_count": 1,
            "closed_agent_count": 2,
            "continuous_refill": True,
            "failed_work_unit_ids": ["wu-failed"],
            "ready_work_units": [
                ready_unit("wu-failed"),
                ready_unit("wu-next-1"),
                ready_unit("wu-next-2"),
            ],
        }
    )
    runnable_ids = work_unit_ids(plan.get("runnable_now", []))
    deferred = plan.get("deferred_work_units", [])
    expect("wu-failed" not in runnable_ids, "failed work unit must not be refilled", problems)
    expect(
        any(item.get("work_unit_id") == "wu-failed" and item.get("deferred_reason") == "already_failed" for item in deferred),
        "failed work unit must be deferred with already_failed",
        problems,
    )
    expect(plan.get("spawn_batch_size", 0) <= 2, "failed unit must not inflate spawn batch", problems)


def check_parallel_auditor_refill(problems: list[str]) -> None:
    plan = plan_adaptive_concurrency(
        {
            "requested_skill": "wuyong-habit-full",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "runtime_spawn_capacity": 4,
            "current_active_agent_count": 0,
            "closed_agent_count": 2,
            "continuous_refill": True,
            "remaining_readonly_auditor_units": 2,
            "ready_work_units": [
                auditor_unit("audit-a", scope="audit:a"),
                auditor_unit("audit-b", scope="audit:b"),
            ],
        }
    )
    refill = plan.get("continuous_refill", {})
    expect(refill.get("status") in {"refill_required", "refill_ready"}, "auditor-only wave must trigger refill", problems)
    expect(refill.get("refill_unit_kind") == "auditor", f"readonly auditor refill must report auditor kind: {refill}", problems)
    expect(plan.get("spawn_decision") == "spawn", "auditor-only refill must spawn when host is available", problems)
    expect(plan.get("spawn_batch_size") == 2, f"auditor-only refill must spawn two agents: {plan.get('spawn_batch_size')}", problems)
    expect(plan.get("runnable_now_count") == 2, f"auditor-only refill must run both auditor units: {plan.get('runnable_now_count')}", problems)
    expect(plan.get("verifier_or_auditor_units_remaining", 0) >= 2, "auditor hint must contribute to verifier/auditor remaining count", problems)
    expect(
        "verification_or_auditor_bottleneck" not in plan.get("downshift_record", {}).get("downshift_reasons", []),
        "successful auditor refill must not be marked as verifier/auditor bottleneck",
        problems,
    )


def check_successful_auditor_refill_not_downshifted(problems: list[str]) -> None:
    plan = plan_adaptive_concurrency(
        {
            "requested_skill": "wuyong-habit-full",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "runtime_spawn_capacity": 4,
            "current_active_agent_count": 0,
            "closed_agent_count": 2,
            "continuous_refill": True,
            "remaining_readonly_auditor_units": 4,
            "ready_work_units": [
                auditor_unit("audit-a", scope="audit:a"),
                auditor_unit("audit-b", scope="audit:b"),
                auditor_unit("audit-c", scope="audit:c"),
                auditor_unit("audit-d", scope="audit:d"),
            ],
        }
    )
    expect(plan.get("spawn_batch_size") == 4, f"full auditor refill should fill four slots: {plan.get('spawn_batch_size')}", problems)
    expect(plan.get("continuous_refill", {}).get("refill_unit_kind") == "auditor", "full auditor refill must remain auditor kind", problems)
    expect(plan.get("downshift_record", {}).get("required") is False, f"successful auditor refill must not require downshift: {plan.get('downshift_record')}", problems)


def check_target_reached_not_blocked(problems: list[str]) -> None:
    plan = plan_adaptive_concurrency(
        {
            "requested_skill": "wuyong-habit-full",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "runtime_spawn_capacity": 4,
            "current_active_agent_count": 4,
            "continuous_refill": True,
            "ready_work_units": ready_units(4, prefix="target"),
        }
    )
    refill = plan.get("continuous_refill", {})
    expect(plan.get("spawn_batch_size") == 0, f"target reached must not spawn extra agents: {plan.get('spawn_batch_size')}", problems)
    expect(refill.get("status") in {"not_required", "holding_target"}, f"target reached must not be blocked: {refill}", problems)
    expect(refill.get("status") != "blocked", f"target reached must not report blocked: {refill}", problems)
    expect("target" in str(refill.get("refill_reason", "")).lower(), f"target reached reason must mention target: {refill}", problems)


def check_workflow_generated_units_compatibility(problems: list[str]) -> None:
    units = [
        ready_unit("facts-worker", "readonly", scope="facts"),
        ready_unit("artifact-worker", "readonly", scope="artifact"),
        ready_unit("implementation-worker", "write_candidate", scope="implementation", write_path="src/example.py"),
        ready_unit("integration-worker", "integration", scope="integration"),
        ready_unit("verifier-worker", "verification", scope="verification"),
    ]
    units[2]["depends_on"] = ["facts-worker"]
    units[3]["depends_on"] = ["facts-worker", "artifact-worker", "implementation-worker"]
    units[4]["depends_on"] = ["integration-worker", "implementation-worker"]
    plan = plan_adaptive_concurrency(
        {
            "requested_skill": "wuyong-habit-ultra",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "runtime_spawn_capacity": 8,
            "current_active_agent_count": 0,
            "continuous_refill": True,
            "ready_work_units": units,
        }
    )
    expect(plan.get("work_unit_contract_status") == "ok", f"workflow-like units must satisfy contract: {plan.get('work_unit_contract_violations')}", problems)
    expect(plan.get("spawn_decision") == "spawn", "workflow-like units must be spawnable", problems)
    expect(plan.get("continuous_refill", {}).get("enabled") is True, "workflow-like units must keep refill enabled", problems)


def check_ultra_single_unit_downshift_reason(problems: list[str]) -> None:
    plan = plan_adaptive_concurrency(
        {
            "requested_skill": "wuyong-habit-ultra",
            "activation_text": "$wuyong-habit-ultra",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "runtime_spawn_capacity": 8,
            "current_active_agent_count": 0,
            "continuous_refill": True,
            "ready_work_units": [ready_unit("ultra-single", scope="ultra:single")],
        }
    )
    downshift = plan.get("downshift_record", {})
    expect(plan.get("habit_profile") == "ultra", "single-unit downshift must remain ultra profile", problems)
    expect(plan.get("effective_target_agent_count") == 1, f"single ready unit should cap effective target to one: {plan.get('effective_target_agent_count')}", problems)
    expect(plan.get("spawn_batch_size") == 1, f"single ready unit should spawn exactly one if host is available: {plan.get('spawn_batch_size')}", problems)
    expect(downshift.get("required") is True, "ultra single-unit execution must require downshift record", problems)
    expect(bool(downshift.get("downshift_reasons")), "ultra downshift record must include reasons", problems)
    expect(downshift.get("host_delegation_capability") == "available", "ultra downshift must preserve host capability", problems)
    expect(downshift.get("effective_target_agent_count") == 1, "ultra downshift must preserve effective target count", problems)
    expect(len(downshift.get("materialized_ready_work_units", [])) == 1, "ultra downshift must record materialized ready work units", problems)


def check_ultra_lifecycle_refill_events(problems: list[str]) -> None:
    event_inputs: list[tuple[str, dict[str, Any]]] = [
        ("agent_exit", {"agent_exit_events": [{"runtime_agent_id": "closed-ultra-agent"}]}),
        ("post_wave", {"post_wave": True, "continuity_gate_trigger": "post_wave"}),
        ("post_cleanup", {"post_cleanup": True, "continuity_gate_trigger": "post_cleanup"}),
        ("post_critical_section", {"serial_critical_section_status": "completed"}),
        ("resume", {"task_phase": "resume"}),
    ]
    for event, overrides in event_inputs:
        inputs: dict[str, Any] = {
            "requested_skill": "wuyong-habit-ultra",
            "requested_profile": "ultra",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "runtime_spawn_capacity": 8,
            "current_active_agent_count": 3,
            "continuous_refill": True,
            "ready_work_units": ready_units(8, prefix=f"lifecycle-{event}"),
        }
        inputs.update(overrides)
        plan = plan_adaptive_concurrency(inputs)
        refill = plan.get("continuous_refill", {})
        expect(
            plan.get("effective_target_agent_count") == 8,
            f"{event} must retain Ultra effective target 8 when capacity and ready width are 8: {plan}",
            problems,
        )
        expect(
            refill.get("trigger") == event,
            f"{event} must be preserved as the refill trigger: {refill}",
            problems,
        )
        expect(
            refill.get("status") == "refill_required",
            f"{event} must require refill while active agents are below target and ready work remains: {refill}",
            problems,
        )

    exhausted = plan_adaptive_concurrency(
        {
            "requested_skill": "wuyong-habit-ultra",
            "requested_profile": "ultra",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "runtime_spawn_capacity": 8,
            "current_active_agent_count": 0,
            "closed_agent_count": 8,
            "continuous_refill": True,
            "ready_work_units": [],
        }
    )
    expect(
        exhausted.get("continuous_refill", {}).get("status") == "exhausted",
        f"Ultra refill must report exhausted when no ready work remains: {exhausted}",
        problems,
    )


def check_ultra_refill_counts_active_pool_once(problems: list[str]) -> None:
    units = ready_units(8, prefix="active-refill")
    active_ids = [unit["work_unit_id"] for unit in units[:3]]
    plan = plan_adaptive_concurrency(
        {
            "requested_skill": "wuyong-habit-ultra",
            "requested_profile": "ultra",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "runtime_spawn_capacity": 8,
            "current_active_agent_count": 3,
            "active_work_unit_ids": active_ids,
            "continuous_refill": True,
            "post_cleanup": True,
            "ready_work_units": units,
        }
    )
    runnable_ids = work_unit_ids(plan.get("runnable_now", []))
    expect(
        plan.get("effective_target_agent_count") == 8,
        f"three active plus five independent ready units must retain Ultra target 8: {plan}",
        problems,
    )
    expect(
        plan.get("spawn_batch_size") == 5,
        f"three active agents must leave five refill slots, not subtract active agents twice: {plan}",
        problems,
    )
    expect(
        plan.get("runnable_now_count") == 5,
        f"all five remaining independent units must be runnable in the refill batch: {plan}",
        problems,
    )
    expect(runnable_ids.isdisjoint(active_ids), f"active work units must not be scheduled again: {plan}", problems)


def main() -> int:
    problems: list[str] = []
    check_full_refill_after_agent_exit(problems)
    check_ultra_refill_until_exhausted(problems)
    check_lite_refill_to_two(problems)
    check_serial_critical_section_refill_rules(problems)
    check_host_unavailable_downshift(problems)
    check_completed_units_not_refilled(problems)
    check_failed_units_not_refilled(problems)
    check_parallel_auditor_refill(problems)
    check_successful_auditor_refill_not_downshifted(problems)
    check_target_reached_not_blocked(problems)
    check_workflow_generated_units_compatibility(problems)
    check_ultra_single_unit_downshift_reason(problems)
    check_ultra_lifecycle_refill_events(problems)
    check_ultra_refill_counts_active_pool_once(problems)
    status = "PASS" if not problems else "FAIL"
    print(json.dumps({"status": status, "problems": problems}, ensure_ascii=False, indent=2))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
