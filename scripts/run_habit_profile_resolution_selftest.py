#!/usr/bin/env python3
"""Selftest canonical wuyong-habit profile resolution and alias equivalence."""

from __future__ import annotations

import json
from typing import Any

from habit_concurrency import CANONICAL_HABIT_SKILL, plan_adaptive_concurrency, resolve_habit_request
from habit_gate import evaluate_habit_gate


ALLOWED_ALIAS_DIFFS = {
    "requested_skill",
    "activation_source",
    "legacy_alias_used",
    "compatibility_warning",
}


def ready(count: int) -> list[dict[str, object]]:
    return [
        {
            "work_unit_id": f"wu-{index}",
            "scope": f"scope-{index}",
            "scope_key": f"scope-{index}",
            "resource_class": "readonly",
            "state": "ready",
            "depends_on": [],
            "allowed_paths": ["."],
            "no_touch_paths": [],
            "risk_level": "low",
            "verification_hint": "selftest",
        }
        for index in range(count)
    ]


def normalized(data: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in data.items() if key not in ALLOWED_ALIAS_DIFFS}


def expect(condition: bool, message: str, problems: list[str]) -> None:
    if not condition:
        problems.append(message)


def assert_equivalent(profile: str, problems: list[str]) -> None:
    canonical = plan_adaptive_concurrency(
        {
            "habit_mode": CANONICAL_HABIT_SKILL,
            "habit_profile": profile,
            "task_phase": "execution",
            "runtime_spawn_capacity": 8,
            "ready_work_units": ready(5),
        }
    )
    legacy = plan_adaptive_concurrency(
        {
            "habit_mode": f"wuyong-habit-{profile}",
            "task_phase": "execution",
            "runtime_spawn_capacity": 8,
            "ready_work_units": ready(5),
        }
    )
    if normalized(canonical) != normalized(legacy):
        problems.append(f"canonical profile {profile} must equal legacy alias after normalizing allowed compatibility fields")


def main() -> int:
    problems: list[str] = []

    single = resolve_habit_request("wuyong-habit", task_context={"route_id": "small-task"})
    expect(single["habit_profile"] == "lite", "canonical habit single slice should auto-select lite", problems)

    playdown = resolve_habit_request("wuyong-habit", task_context={"route_id": "large-playdown", "formal_execution_confirmed": True})
    expect(playdown["habit_profile"] == "full", "canonical habit formal playdown should auto-select full", problems)

    codemap = resolve_habit_request("wuyong-habit", task_context={"task_type": "repository-wide code-map", "semantic_shard_count": 12})
    expect(codemap["habit_profile"] == "ultra", "canonical habit repository-wide code-map should auto-select ultra", problems)

    explicit_legacy = resolve_habit_request("wuyong-habit-lite", "ultra", task_context={"semantic_shard_count": 12})
    expect(explicit_legacy["habit_profile"] == "lite" and explicit_legacy["legacy_alias_used"] is True, "explicit legacy skill must override profile and auto route", problems)

    plan_only = plan_adaptive_concurrency({"habit_mode": "wuyong-habit", "habit_profile": "full", "task_phase": "plan-only"})
    expect(plan_only["execution_plan_status"] == "allowed" and plan_only["spawn_decision"] == "no_spawn" and plan_only["spawn_batch_size"] == 0, "plan-only must be allowed no_spawn with zero agents", problems)
    ultra_plan_only = plan_adaptive_concurrency(
        {
            "requested_skill": "wuyong-habit-ultra",
            "requested_profile": "ultra",
            "task_phase": "plan-only",
        }
    )
    expect(ultra_plan_only.get("declared_target_agent_count") == 8, f"plan-only Ultra must still declare target 8: {ultra_plan_only}", problems)
    expect(ultra_plan_only.get("effective_target_agent_count") == 0, f"plan-only Ultra effective target must be zero: {ultra_plan_only}", problems)
    expect(ultra_plan_only.get("spawn_decision") == "no_spawn", f"plan-only Ultra must not spawn: {ultra_plan_only}", problems)
    expect(ultra_plan_only.get("continuous_refill", {}).get("status") == "not_required", f"plan-only Ultra refill must be not_required: {ultra_plan_only}", problems)
    expect(ultra_plan_only.get("downshift_record", {}).get("status") == "not-applicable-non-executable", f"plan-only Ultra downshift must be not applicable: {ultra_plan_only}", problems)

    ultra_plan_only_gate = evaluate_habit_gate(
        "wuyong-habit-ultra",
        0,
        [],
        "not_required",
        "plan-only",
        cleanup_result={
            "agent_cleanup_status": "not_needed",
            "agent_inventory_status": "provided",
            "inventory_source": "visible_runtime_scan",
            "cleanup_blockers": [],
        },
        concurrency_inputs={
            "requested_skill": "wuyong-habit-ultra",
            "requested_profile": "ultra",
            "task_phase": "plan-only",
        },
    )
    expect(
        ultra_plan_only_gate.get("downshift_record_required") is False,
        f"non-executable not-applicable downshift must remain not required at the gate: {ultra_plan_only_gate}",
        problems,
    )
    expect(
        ultra_plan_only_gate.get("downshift_record_ok") is True,
        f"non-executable not-applicable downshift must satisfy the gate without fabricated reasons: {ultra_plan_only_gate}",
        problems,
    )

    execution_no_spawn_override = evaluate_habit_gate(
        "wuyong-habit-ultra",
        0,
        [],
        "blocked",
        "execution",
        cleanup_result={
            "agent_cleanup_status": "not_needed",
            "agent_inventory_status": "provided",
            "inventory_source": "visible_runtime_scan",
            "cleanup_blockers": [],
        },
        concurrency_inputs={
            "requested_skill": "wuyong-habit-ultra",
            "requested_profile": "ultra",
            "task_phase": "execution",
            "spawn_decision": "no_spawn",
            "host_delegation_capability": "available",
            "runtime_spawn_capacity": 8,
            "ready_work_units": ready(1),
        },
    )
    expect(
        execution_no_spawn_override.get("activation_status") != "satisfied",
        f"execution input spawn_decision=no_spawn must not satisfy Ultra without evidence: {execution_no_spawn_override}",
        problems,
    )
    expect(
        execution_no_spawn_override.get("concurrency_plan", {}).get("spawn_decision") != "no_spawn",
        f"execution input spawn_decision=no_spawn must not override the canonical runnable plan: {execution_no_spawn_override}",
        problems,
    )
    expect(
        execution_no_spawn_override.get("downshift_record", {}).get("status") != "not-applicable-non-executable",
        f"execution input spawn_decision=no_spawn must not masquerade as a non-executable phase: {execution_no_spawn_override}",
        problems,
    )



    lite_five = plan_adaptive_concurrency({"habit_mode": "wuyong-habit", "habit_profile": "lite", "task_phase": "execution", "runtime_spawn_capacity": 5, "ready_work_units": ready(5)})
    expect(lite_five["effective_target_agent_count"] == 5 and lite_five["spawn_batch_size"] == 5, "lite with five ready units and capacity five must scale to five", problems)

    full_serial = plan_adaptive_concurrency({"habit_mode": "wuyong-habit", "habit_profile": "full", "task_phase": "execution", "runtime_spawn_capacity": 4, "ready_work_units": ready(1), "task_type": "auth token migration"})
    expect(full_serial["effective_target_agent_count"] == 1 and full_serial["spawn_batch_size"] == 1 and "high-risk task serial rule" in full_serial["downshift_reasons"], "full serial high-risk unit must downshift to one without blocking", problems)

    publish = plan_adaptive_concurrency({"habit_mode": "wuyong-habit", "habit_profile": "full", "task_phase": "publish"})
    expect(publish["execution_plan_status"] == "planning_required" and publish["spawn_batch_size"] == 0, "publish phase must not invent an implementation cohort without ready work", problems)

    for profile in ("lite", "full", "ultra"):
        assert_equivalent(profile, problems)

    status = "PASS" if not problems else "FAIL"
    print(json.dumps({"status": status, "problems": problems}, ensure_ascii=False, indent=2))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
