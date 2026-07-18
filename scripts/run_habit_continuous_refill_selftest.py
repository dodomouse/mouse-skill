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
    dispatch_contract = refill.get("host_dispatch_contract", {})
    expect(dispatch_contract.get("host_inventory_required") is True, "full-load refill must require host inventory", problems)
    expect(dispatch_contract.get("dispatch_ack_required") is True, "full-load refill must require dispatch acknowledgement", problems)
    expect(
        dispatch_contract.get("terminal_event_host_confirmation_required") is True,
        "full-load refill must require host-confirmed terminal events",
        problems,
    )
    expect(dispatch_contract.get("full_load_gate_required") is True, "full-load gate must be mandatory for an active target", problems)
    expect(
        dispatch_contract.get("full_load_scope") == "effective_target_agent_count",
        "full-load scope must be the bounded effective target",
        problems,
    )
    expect(dispatch_contract.get("physical_zero_gap_guarantee") is False, "planner must not claim impossible zero-gap physics", problems)
    expect(dispatch_contract.get("host_capacity_snapshot_required") is True, "full-load refill must require trusted host capacity", problems)
    expect(dispatch_contract.get("host_observer_in_repository") is False, "repository planner must not impersonate a Codex host observer", problems)
    expect(
        dispatch_contract.get("ownership_fields_required")
        == ["task_id", "run_id", "slice_id", "slice_contract_hash", "lease_epoch"],
        "full-load refill must bind current task/run/slice ownership",
        problems,
    )
    expect(
        dispatch_contract.get("full_load_enforced_phases")
        == ["execution", "resume", "resume-preflight", "re-entry", "takeover"],
        "full-load gate must cover resume and takeover paths",
        problems,
    )
    expect(dispatch_contract.get("post_dispatch_inventory_epoch_required") is True, "dispatch ACK must be followed by a fresh inventory epoch", problems)
    expect(dispatch_contract.get("checkpoint_nonce_required") is True, "full-load checkpoint must bind a request nonce", problems)
    expect(dispatch_contract.get("inventory_epoch_monotonic_required") is True, "full-load inventory must reject replayed epochs", problems)
    expect(dispatch_contract.get("dispatch_ack_epoch_nonnegative") is True, "dispatch ACK epoch must be nonnegative", problems)
    expect(dispatch_contract.get("dispatch_ack_identity_unique") is True, "dispatch ACK identity must be unique", problems)
    expect(dispatch_contract.get("invalid_inventory_blocks_dispatch") is True, "invalid inventory must block another dispatch", problems)
    expect(
        dispatch_contract.get("unresolved_stale_allowed_actions") == ["cleanup-or-reattach-stale", "refresh-host-inventory"],
        "unresolved stale may only cleanup/reattach and refresh inventory", problems)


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
            "active_work_unit_ids": ["active-reader"],
            "active_work_units": [{"work_unit_id": "active-reader", "resource_class": "readonly", "scope_key": "active:reader"}],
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

    for terminal_event in ("completed", "failed", "closed", "cancelled", "cleaned"):
        plan = plan_adaptive_concurrency(
            {
                "requested_skill": "wuyong-habit-ultra",
                "task_phase": "execution",
                "host_delegation_capability": "available",
                "runtime_spawn_capacity": 3,
                "current_active_agent_count": 2,
                "continuous_refill": True,
                "agent_terminal_events": [{"event_type": terminal_event}],
                "ready_work_units": [ready_unit(f"terminal-{terminal_event}")],
            }
        )
        refill = plan.get("continuous_refill", {})
        expect(refill.get("trigger") == "agent_exit", f"{terminal_event} must release one slot: {refill}", problems)
        expect(refill.get("status") == "refill_required", f"{terminal_event} must require immediate refill: {refill}", problems)
        expect(plan.get("spawn_batch_size") == 1, f"{terminal_event} must fill exactly one freed slot: {plan}", problems)

    stale = plan_adaptive_concurrency(
        {
            "requested_skill": "wuyong-habit-ultra",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "runtime_spawn_capacity": 3,
            "current_active_agent_count": 3,
            "agent_exit_events": [{"event_type": "stale"}],
            "continuous_refill": True,
            "agent_terminal_events": [{"event_type": "stale"}],
            "ready_work_units": [ready_unit("stale-must-not-release")],
        }
    )
    expect(stale.get("continuous_refill", {}).get("trigger") != "agent_exit", f"stale must require cleanup or reattach before slot release: {stale}", problems)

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


def check_ultra_tail_refill_with_separate_active_pool(problems: list[str]) -> None:
    tail = ready_unit("tail-last", scope="tail:last")
    plan = plan_adaptive_concurrency(
        {
            "requested_skill": "wuyong-habit-ultra",
            "requested_profile": "ultra",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "runtime_spawn_capacity": 3,
            "current_active_agent_count": 2,
            "completed_agent_count": 1,
            "agent_exit_events": [{"runtime_agent_id": "finished-agent"}],
            "continuous_refill": True,
            "ready_work_units": [tail],
        }
    )
    refill = plan.get("continuous_refill", {})
    dispatch = refill.get("host_dispatch_contract", {})
    expect(plan.get("effective_target_agent_count") == 3, f"2 active + 1 ready must retain capacity-three target: {plan}", problems)
    expect(plan.get("spawn_batch_size") == 1, f"freed slot must dispatch the tail unit immediately: {plan}", problems)
    expect(refill.get("status") == "refill_required", f"agent exit with a tail unit must require refill: {refill}", problems)
    expect(dispatch.get("completion_wait_mode") == "any-agent-terminal-event", f"refill must wait for any terminal event: {dispatch}", problems)
    expect(dispatch.get("wait_for_all_before_refill") is False, f"refill must not wait for the full wave: {dispatch}", problems)
    expect(dispatch.get("dispatch_preference") == ["followup_task", "spawn_agent"], f"refill must reuse the idle thread before spawning: {dispatch}", problems)
    expect(dispatch.get("terminal_events") == ["completed", "failed", "closed", "cancelled", "cleaned"], f"terminal events must use the canonical slot-release enum: {dispatch}", problems)
    expect(dispatch.get("stale_event_action") == "cleanup-or-reattach-before-slot-release", f"stale must not release a slot directly: {dispatch}", problems)
    expect(dispatch.get("assignment_identity_required") is True, f"thread reuse must require a unique assignment identity: {dispatch}", problems)
    expect(dispatch.get("required_slots") == 1, f"tail refill must request one slot: {dispatch}", problems)
    expect(dispatch.get("required_work_unit_ids") == ["tail-last"], f"tail refill must name the queued unit: {dispatch}", problems)
    expect(dispatch.get("host_action") == "dispatch-refill-now", f"tail refill must require immediate host dispatch: {dispatch}", problems)


def check_ultra_async_slot_refill_sequence(problems: list[str]) -> None:
    queued = ready_units(8, prefix="async")
    active: list[str] = []
    dispatched: list[str] = []

    initial = plan_adaptive_concurrency(
        {
            "requested_skill": "wuyong-habit-ultra",
            "requested_profile": "ultra",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "runtime_spawn_capacity": 3,
            "current_active_agent_count": 0,
            "continuous_refill": True,
            "ready_work_units": queued,
        }
    )
    first_ids = [str(unit.get("work_unit_id") or "") for unit in initial.get("runnable_now", [])]
    expect(initial.get("spawn_batch_size") == 3, f"capacity-three initial wave must dispatch three units: {initial}", problems)
    expect(initial.get("continuous_refill", {}).get("host_dispatch_contract", {}).get("required_slots") == 3, f"initial dispatch contract must fill three slots: {initial}", problems)
    active.extend(first_ids)
    dispatched.extend(first_ids)
    queued = [unit for unit in queued if str(unit.get("work_unit_id") or "") not in set(first_ids)]

    while queued:
        finished = active.pop(0)
        plan = plan_adaptive_concurrency(
            {
                "requested_skill": "wuyong-habit-ultra",
                "requested_profile": "ultra",
                "task_phase": "execution",
                "host_delegation_capability": "available",
                "runtime_spawn_capacity": 3,
                "current_active_agent_count": len(active),
                "completed_agent_count": 1,
                "completed_work_unit_ids": [finished],
                "agent_exit_events": [{"runtime_agent_id": f"agent-{finished}"}],
                "continuous_refill": True,
                "ready_work_units": queued,
            }
        )
        refill = plan.get("continuous_refill", {})
        dispatch = refill.get("host_dispatch_contract", {})
        next_ids = [str(unit.get("work_unit_id") or "") for unit in plan.get("runnable_now", [])]
        expected_target = min(3, len(active) + len(queued))
        expect(plan.get("effective_target_agent_count") == expected_target, f"rolling refill must count active + queued pool width: {plan}", problems)
        expect(plan.get("spawn_batch_size") == 1, f"each asynchronous completion must refill exactly one freed slot: {plan}", problems)
        expect(dispatch.get("completion_wait_mode") == "any-agent-terminal-event", f"rolling refill must consume any completion: {dispatch}", problems)
        expect(dispatch.get("wait_for_all_before_refill") is False, f"rolling refill must not introduce a wave barrier: {dispatch}", problems)
        expect(dispatch.get("required_slots") == 1 and dispatch.get("required_work_unit_ids") == next_ids, f"dispatch contract must bind the next unique unit: {dispatch}", problems)
        active.extend(next_ids)
        dispatched.extend(next_ids)
        next_id_set = set(next_ids)
        queued = [unit for unit in queued if str(unit.get("work_unit_id") or "") not in next_id_set]

    expect(len(dispatched) == 8 and len(set(dispatched)) == 8, f"rolling refill must dispatch all eight units exactly once: {dispatched}", problems)
    expect(len(active) == 3, f"pool must remain saturated until the ready queue is exhausted: {active}", problems)


def check_active_inflight_conflict_safety(problems: list[str]) -> None:
    active = ready_unit("active-write", "write_candidate", scope="shared:write", write_path="src/shared.py")
    active["state"] = "inflight"
    queued = ready_unit("queued-write", "write_candidate", scope="queued:write", write_path="src/shared.py")
    plan = plan_adaptive_concurrency(
        {
            "requested_skill": "wuyong-habit-ultra",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "runtime_spawn_capacity": 3,
            "current_active_agent_count": 1,
            "active_work_units": [active],
            "active_work_unit_ids": ["active-write"],
            "continuous_refill": True,
            "ready_work_units": [queued],
        }
    )
    expect(plan.get("spawn_batch_size") == 0, f"overlapping active write must block refill: {plan}", problems)
    expect(
        any(item.get("work_unit_id") == "queued-write" and item.get("deferred_reason") == "active_or_inflight_conflict" for item in plan.get("deferred_work_units", [])),
        f"overlapping write must record active_or_inflight_conflict: {plan}",
        problems,
    )

    stale_ready_copy = ready_unit("active-authoritative", "readonly", scope="stale:readonly")
    authoritative_active = ready_unit("active-authoritative", "write_candidate", scope="active:write", write_path="src/authoritative.py")
    queued_authoritative_conflict = ready_unit("queued-authoritative-conflict", "write_candidate", scope="queued:write", write_path="src/authoritative.py")
    authoritative = plan_adaptive_concurrency(
        {
            "requested_skill": "wuyong-habit-ultra",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "runtime_spawn_capacity": 3,
            "current_active_agent_count": 1,
            "active_work_units": [authoritative_active],
            "active_work_unit_ids": ["active-authoritative"],
            "continuous_refill": True,
            "ready_work_units": [stale_ready_copy, queued_authoritative_conflict],
        }
    )
    expect(authoritative.get("spawn_batch_size") == 0, f"authoritative active descriptor must override a stale ready copy: {authoritative}", problems)
    expect(
        any(item.get("work_unit_id") == "queued-authoritative-conflict" and item.get("deferred_reason") == "active_or_inflight_conflict" for item in authoritative.get("deferred_work_units", [])),
        f"authoritative active writes must block overlapping queued writes: {authoritative}",
        problems,
    )

    explicit = plan_adaptive_concurrency(
        {
            "requested_skill": "wuyong-habit-ultra",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "runtime_spawn_capacity": 3,
            "current_active_agent_count": 1,
            "active_work_unit_ids": ["active-a"],
            "conflict_edges": [["active-a", "queued-b"]],
            "continuous_refill": True,
            "ready_work_units": [ready_unit("queued-b")],
        }
    )
    expect(explicit.get("spawn_batch_size") == 0, f"identity-only active conflict edge must block refill: {explicit}", problems)

    unknown_boundary = plan_adaptive_concurrency(
        {
            "requested_skill": "wuyong-habit-ultra",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "runtime_spawn_capacity": 3,
            "current_active_agent_count": 1,
            "continuous_refill": True,
            "ready_work_units": [ready_unit("unsafe-write", "write_candidate", write_path="src/unsafe.py")],
        }
    )
    expect(unknown_boundary.get("spawn_batch_size") == 0, f"write refill must fail closed when the active boundary is unknown: {unknown_boundary}", problems)
    expect(
        any(item.get("deferred_reason") == "active_boundary_unknown" for item in unknown_boundary.get("deferred_work_units", [])),
        f"unknown active boundary must be auditable: {unknown_boundary}",
        problems,
    )

    expect(work_unit_ids(unknown_boundary.get("remaining_ready_work_units", [])) == {"unsafe-write"}, f"blocked boundary work must remain queued: {unknown_boundary}", problems)
    expect(unknown_boundary.get("continuous_refill", {}).get("status") == "blocked", f"unknown active boundary must not report exhausted: {unknown_boundary}", problems)
    expect(unknown_boundary.get("pool_continuity_status") == "blocked", f"pool continuity must expose the boundary blocker: {unknown_boundary}", problems)

    boundary_cleared = plan_adaptive_concurrency(
        {
            "requested_skill": "wuyong-habit-ultra",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "runtime_spawn_capacity": 3,
            "current_active_agent_count": 0,
            "continuous_refill": True,
            "ready_work_units": [ready_unit("unsafe-write", "write_candidate", write_path="src/unsafe.py")],
        }
    )
    expect(boundary_cleared.get("spawn_batch_size") == 1, f"queued work must become runnable after the unknown boundary clears: {boundary_cleared}", problems)

    for unsafe_unit in (
        ready_unit("unknown-review", "review", scope="review:serial"),
        {
            **ready_unit("unknown-shared-verification", "verification", scope="verification:shared"),
            "shared_mutable_db": True,
            "mutable_db_id": "db-shared",
        },
    ):
        unsafe_plan = plan_adaptive_concurrency(
            {
                "requested_skill": "wuyong-habit-ultra",
                "task_phase": "execution",
                "host_delegation_capability": "available",
                "runtime_spawn_capacity": 3,
                "current_active_agent_count": 1,
                "continuous_refill": True,
                "ready_work_units": [unsafe_unit],
            }
        )
        expect(unsafe_plan.get("spawn_batch_size") == 0, f"unknown active boundary must fail closed for serial/shared resources: {unsafe_plan}", problems)
        expect(
            any(item.get("work_unit_id") == unsafe_unit.get("work_unit_id") and item.get("deferred_reason") == "active_boundary_unknown" for item in unsafe_plan.get("deferred_work_units", [])),
            f"unsafe unknown-boundary deferral must remain auditable: {unsafe_plan}",
            problems,
        )


def check_awaiting_result_ledger_and_dependency_barrier(problems: list[str]) -> None:
    awaiting = ready_unit("awaiting-described", scope="awaiting:described")
    awaiting["state"] = "awaiting-result"
    awaiting["assignment_id"] = "assignment-awaiting-described"
    awaiting["runtime_agent_id"] = "runtime-awaiting-described"
    dependent = ready_unit("depends-on-described", scope="depends:described")
    dependent["depends_on"] = ["awaiting-described"]
    transitive = ready_unit("depends-transitively", scope="depends:transitive")
    transitive["depends_on"] = ["depends-on-described"]
    id_only_dependent = ready_unit("depends-on-id-only", scope="depends:id-only")
    id_only_dependent["depends_on"] = ["awaiting-id-only"]
    independent = ready_unit("independent-ready", scope="independent:ready")
    plan = plan_adaptive_concurrency(
        {
            "requested_skill": "wuyong-habit-ultra",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "runtime_spawn_capacity": 4,
            "current_active_agent_count": 0,
            "continuous_refill": True,
            "awaiting_result_work_units": [awaiting],
            "awaiting_result_work_unit_ids": ["awaiting-id-only"],
            "ready_work_units": [
                ready_unit("awaiting-described", scope="awaiting:described"),
                ready_unit("awaiting-id-only", scope="awaiting:id-only"),
                dependent,
                transitive,
                id_only_dependent,
                independent,
            ],
        }
    )
    runnable_ids = work_unit_ids(plan.get("runnable_now", []))
    refill_ids = work_unit_ids(plan.get("continuous_refill", {}).get("refill_work_units", []))
    deferred_reasons = {
        str(item.get("work_unit_id") or ""): str(item.get("deferred_reason") or "")
        for item in plan.get("deferred_work_units", [])
        if isinstance(item, dict)
    }
    expected_awaiting_ids = ["awaiting-described", "awaiting-id-only"]
    expect(runnable_ids == {"independent-ready"}, f"awaiting-result work and its dependency closure must not be runnable: {plan}", problems)
    expect(refill_ids == {"independent-ready"}, f"awaiting-result work and dependents must not enter refill dispatch: {plan}", problems)
    expect(deferred_reasons.get("awaiting-described") == "awaiting_result", f"described awaiting-result unit must be auditable: {plan}", problems)
    expect(deferred_reasons.get("awaiting-id-only") == "awaiting_result", f"id-only awaiting-result unit must be auditable: {plan}", problems)
    expect(deferred_reasons.get("depends-on-described") == "awaiting_result_dependency", f"direct awaiting-result dependency must remain blocked: {plan}", problems)
    expect(deferred_reasons.get("depends-transitively") == "awaiting_result_dependency", f"transitive awaiting-result dependency must remain blocked: {plan}", problems)
    expect(deferred_reasons.get("depends-on-id-only") == "awaiting_result_dependency", f"id-only awaiting-result dependency must remain blocked: {plan}", problems)
    expect(plan.get("awaiting_result_work_unit_ids") == expected_awaiting_ids, f"top-level awaiting-result ids must be stable and auditable: {plan}", problems)
    expect(plan.get("awaiting_result_work_unit_count") == 2, f"top-level awaiting-result count must include both input forms: {plan}", problems)
    expect(
        [item.get("work_unit_id") for item in plan.get("awaiting_result_work_units", [])] == expected_awaiting_ids,
        f"top-level awaiting-result ledger must preserve both input forms: {plan}",
        problems,
    )
    pool = plan.get("active_agent_pool_record", {})
    expect(pool.get("awaiting_result_work_unit_ids") == expected_awaiting_ids, f"pool record must expose awaiting-result ids: {pool}", problems)
    expect(pool.get("awaiting_result_work_unit_count") == 2, f"pool record must expose awaiting-result count: {pool}", problems)
    expect(
        [item.get("work_unit_id") for item in pool.get("awaiting_result_work_units", [])] == expected_awaiting_ids,
        f"pool record must expose the awaiting-result ledger: {pool}",
        problems,
    )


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
    check_ultra_tail_refill_with_separate_active_pool(problems)
    check_ultra_async_slot_refill_sequence(problems)
    check_active_inflight_conflict_safety(problems)
    check_awaiting_result_ledger_and_dependency_barrier(problems)
    status = "PASS" if not problems else "FAIL"
    print(json.dumps({"status": status, "problems": problems}, ensure_ascii=False, indent=2))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
