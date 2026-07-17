#!/usr/bin/env python3
"""Selftest canonical habit adaptive concurrency policy."""

from __future__ import annotations

import json

from habit_concurrency import habit_policy, normalize_habit_mode, plan_adaptive_concurrency


def ready(count: int, resource_class: str = "readonly") -> list[dict[str, object]]:
    return [
        {
            "work_unit_id": f"wu-{index}",
            "scope": f"scope-{index}",
            "scope_key": f"scope-{index}",
            "resource_class": resource_class,
            "state": "ready",
            "depends_on": [],
            "allowed_paths": ["."],
            "no_touch_paths": [],
            "risk_level": "low",
            "verification_hint": "selftest",
            "dedupe_key": f"dedupe-{index}",
        }
        for index in range(count)
    ]


def with_contract(unit: dict[str, object]) -> dict[str, object]:
    result = {
        "state": "ready",
        "depends_on": [],
        "allowed_paths": ["."],
        "no_touch_paths": [],
        "risk_level": "low",
        "verification_hint": "selftest",
    }
    result.update(unit)
    return result


def ids(items: list[dict[str, object]]) -> list[str]:
    return [str(item.get("work_unit_id")) for item in items]


def wave_ids(plan: dict[str, object]) -> list[list[str]]:
    waves: list[list[str]] = []
    for wave in plan.get("serialization_waves", []):
        if isinstance(wave, dict):
            waves.append([str(item) for item in wave.get("work_unit_ids", [])])
    return waves


def plan_text(plan: dict[str, object]) -> str:
    return json.dumps(plan, ensure_ascii=False, sort_keys=True)


def main() -> int:
    problems: list[str] = []

    alias_cases = {
        "wuyong-habit": 2,
        "$wuyong-habit": 2,
        "lite": 2,
        "$wuyong-habit-lite": 2,
        "full": 4,
        "$wuyong-habit-full": 4,
        "ultra": 8,
        "$wuyong-habit-ultra": 8,
    }
    for alias, floor in alias_cases.items():
        policy = habit_policy(alias)
        expected_ceiling = 8 if floor == 8 else None
        if not policy:
            problems.append(f"alias failed: {alias}")
        elif policy["agent_floor"] != floor or policy["baseline_target"] != floor or policy["mode_hard_ceiling"] != expected_ceiling:
            problems.append(f"bad canonical policy for {alias}")

    plan_phase = plan_adaptive_concurrency({"habit_mode": "full", "task_phase": "plan-only", "active_agent_count": 0})
    if plan_phase["desired_target_agent_count"] != 0 or plan_phase["scale_decision"] != "no_spawn" or plan_phase["execution_plan_status"] != "allowed" or plan_phase["spawn_decision"] != "no_spawn":
        problems.append("plan-only phase must not spawn")
    for key in ("runnable_now", "deferred_work_units", "serialization_waves", "runnable_width", "spawn_wave_limit", "execution_plan_status"):
        if key not in plan_phase:
            problems.append(f"missing execution planner field: {key}")

    full_capacity_block = plan_adaptive_concurrency({"habit_mode": "full", "task_phase": "execution", "active_agent_count": 0, "runtime_spawn_capacity": 3})
    if full_capacity_block["target_attainment"] != "planning_required":
        problems.append("runtime capacity below full baseline without ready work must require planning, not block")

    partial_target = plan_adaptive_concurrency(
        {
            "habit_mode": "full",
            "task_phase": "execution",
            "active_agent_count": 4,
            "runtime_spawn_capacity": 6,
            "ready_work_units": ready(10),
        }
    )
    if partial_target["effective_target_agent_count"] != 6 or partial_target["target_attainment"] != "partial":
        problems.append("capacity above floor but below desired must produce target partial")
    if partial_target["spawn_wave_limit"] != 6 or partial_target["spawn_batch_size"] != 2 or len(partial_target["runnable_now"]) != 2:
        problems.append("full active=4 must expose full effective wave limit while runtime free slots bound next spawn")
    if partial_target["runnable_width"] != len(partial_target["runnable_now"]) or partial_target["runnable_now_count"] != 2:
        problems.append("runnable_width and runnable_now_count must reflect concrete runnable_now size")
    if partial_target["conflict_free_wave_width"] != 6:
        problems.append("conflict_free_wave_width must preserve the conflict-free materialized cohort width")

    unknown_capacity = plan_adaptive_concurrency(
        {
            "habit_mode": "lite",
            "task_phase": "execution",
            "active_agent_count": 0,
            "ready_work_units": ready(5),
        }
    )
    if unknown_capacity["effective_target_agent_count"] != 2 or "runtime capacity unknown; start baseline then wave-expand" not in unknown_capacity["downshift_reasons"]:
        problems.append("unknown capacity must start at baseline and record downshift")
    if ids(unknown_capacity["runnable_now"]) != ["wu-0", "wu-1"]:
        problems.append("runnable_now must map bounded spawns to concrete unique work_unit_id values")

    depends_on = plan_adaptive_concurrency(
        {
            "habit_mode": "lite",
            "task_phase": "execution",
            "active_agent_count": 0,
            "runtime_spawn_capacity": 6,
            "ready_work_units": [
                with_contract({"work_unit_id": "wu-setup", "scope": "setup", "scope_key": "setup", "resource_class": "readonly"}),
                with_contract({
                    "work_unit_id": "wu-impl",
                    "scope": "impl",
                    "scope_key": "impl",
                    "resource_class": "readonly",
                    "depends_on": ["wu-setup"],
                }),
                with_contract({
                    "work_unit_id": "wu-verify",
                    "scope": "verify",
                    "scope_key": "verify",
                    "resource_class": "verification",
                    "depends_on": ["wu-impl"],
                }),
            ],
        }
    )
    if wave_ids(depends_on)[:3] != [["wu-setup"], ["wu-impl"], ["wu-verify"]] or ids(depends_on["runnable_now"]) != ["wu-setup"]:
        problems.append("depends_on topology must expose only prerequisite-ready work in wave order")

    dependency_cycle = plan_adaptive_concurrency(
        {
            "habit_mode": "lite",
            "task_phase": "execution",
            "active_agent_count": 0,
            "runtime_spawn_capacity": 6,
            "ready_work_units": [
                with_contract({"work_unit_id": "wu-a", "scope": "a", "scope_key": "a", "resource_class": "readonly", "depends_on": ["wu-b"]}),
                with_contract({"work_unit_id": "wu-b", "scope": "b", "scope_key": "b", "resource_class": "readonly", "depends_on": ["wu-a"]}),
            ],
        }
    )
    if (
        dependency_cycle["adaptive_concurrency_status"] != "blocked"
        or dependency_cycle["target_attainment"] != "blocked"
        or dependency_cycle["runnable_now"]
        or "cycle" not in plan_text(dependency_cycle).lower()
    ):
        problems.append("depends_on cycle must block the plan and expose no runnable_now")

    state_filtered = plan_adaptive_concurrency(
        {
            "habit_mode": "lite",
            "task_phase": "execution",
            "active_agent_count": 0,
            "runtime_spawn_capacity": 4,
            "ready_work_units": [
                with_contract({"work_unit_id": "wu-blocked", "scope": "blocked", "scope_key": "blocked", "resource_class": "readonly", "state": "blocked"}),
                with_contract({"work_unit_id": "wu-ready-a", "scope": "ready-a", "scope_key": "ready-a", "resource_class": "readonly", "state": "ready"}),
                with_contract({"work_unit_id": "wu-ready-b", "scope": "ready-b", "scope_key": "ready-b", "resource_class": "readonly", "state": "ready"}),
            ],
        }
    )
    if state_filtered["execution_plan_status"] != "blocked" or state_filtered["runnable_now"] or state_filtered["spawn_batch_size"] != 0 or "state" not in plan_text(state_filtered).lower():
        problems.append("state!=ready work units must block and fail closed")

    missing_dependency = plan_adaptive_concurrency(
        {
            "habit_mode": "lite",
            "task_phase": "execution",
            "active_agent_count": 0,
            "runtime_spawn_capacity": 4,
            "ready_work_units": [
                with_contract({
                    "work_unit_id": "wu-needs-missing",
                    "scope": "needs-missing",
                    "scope_key": "needs-missing",
                    "resource_class": "readonly",
                    "depends_on": ["wu-missing"],
                })
            ],
        }
    )
    if missing_dependency["execution_plan_status"] != "blocked" or missing_dependency["runnable_now"] or "missing dependency" not in plan_text(missing_dependency).lower():
        problems.append("missing dependency must block and fail closed")

    failed_dependency = plan_adaptive_concurrency(
        {
            "habit_mode": "lite",
            "task_phase": "execution",
            "active_agent_count": 0,
            "runtime_spawn_capacity": 4,
            "failed_work_unit_ids": ["wu-dep"],
            "ready_work_units": [
                with_contract({
                    "work_unit_id": "wu-needs-failed",
                    "scope": "needs-failed",
                    "scope_key": "needs-failed",
                    "resource_class": "readonly",
                    "depends_on": ["wu-dep"],
                })
            ],
        }
    )
    if failed_dependency["execution_plan_status"] != "blocked" or failed_dependency["runnable_now"] or "failed dependency" not in plan_text(failed_dependency).lower():
        problems.append("failed dependency must block and fail closed")

    blocked_capacity_with_units = plan_adaptive_concurrency(
        {
            "habit_mode": "full",
            "task_phase": "execution",
            "active_agent_count": 0,
            "runtime_spawn_capacity": 3,
            "ready_work_units": ready(5),
        }
    )
    if blocked_capacity_with_units["target_attainment"] == "blocked" or blocked_capacity_with_units["spawn_batch_size"] != 3:
        problems.append("capacity below baseline with ready units must downshift to available runtime slots")

    unknown_resource = plan_adaptive_concurrency(
        {
            "habit_mode": "lite",
            "task_phase": "execution",
            "active_agent_count": 0,
            "runtime_spawn_capacity": 4,
            "ready_work_units": [
                with_contract({"work_unit_id": "wu-gpu", "scope": "gpu", "scope_key": "gpu", "resource_class": "gpu"}),
                with_contract({"work_unit_id": "wu-ready", "scope": "ready", "scope_key": "ready", "resource_class": "readonly"}),
            ],
        }
    )
    if unknown_resource["adaptive_concurrency_status"] != "blocked" or unknown_resource["runnable_now"] or "unknown resource_class" not in plan_text(unknown_resource).lower():
        problems.append("unknown resource_class must block instead of silently normalizing to readonly")

    wave_order = plan_adaptive_concurrency(
        {
            "habit_mode": "lite",
            "task_phase": "execution",
            "active_agent_count": 0,
            "runtime_spawn_capacity": 2,
            "ready_work_units": [
                with_contract({
                    "work_unit_id": "wu-a",
                    "scope": "a",
                    "scope_key": "a",
                    "resource_class": "write_candidate",
                    "worktree_id": "wt-a",
                    "write_paths": ["src/a.py"],
                }),
                with_contract({
                    "work_unit_id": "wu-b",
                    "scope": "b",
                    "scope_key": "b",
                    "resource_class": "write_candidate",
                    "worktree_id": "wt-b",
                    "write_paths": ["src/a.py"],
                }),
                with_contract({"work_unit_id": "wu-c", "scope": "c", "scope_key": "c", "resource_class": "readonly"}),
            ],
        }
    )
    if ids(wave_order["runnable_now"]) != ["wu-a", "wu-c"] or wave_order["conflict_free_wave_width"] != 2:
        problems.append("effective runnable selection must follow wave order instead of input prefix truncation")

    ultra = plan_adaptive_concurrency(
        {
            "habit_mode": "ultra",
            "task_phase": "execution",
            "active_agent_count": 8,
            "runtime_spawn_capacity": 40,
            "semantic_shard_count": 24,
            "additional_specialist_count": 2,
        }
    )
    if (
        ultra.get("declared_target_agent_count") != 8
        or ultra.get("concurrent_pool_target") != 8
        or ultra.get("continuous_refill_target") != 8
    ):
        problems.append("Ultra v2 declared, concurrent and refill targets must all equal 8")
    if (
        ultra.get("mode_hard_ceiling") != 8
        or ultra.get("no_static_agent_ceiling") is not False
        or ultra.get("static_agent_cap_enabled") is not False
    ):
        problems.append("Ultra v2 must expose adaptive pool semantics with a mode safety ceiling of 8")
    if ultra["spawn_delta"] != 0 or ultra["runnable_now"] or ultra["planning_required"] is not True:
        problems.append("semantic shards without materialized work units must require planning and must not spawn")
    ultra_concurrent_pool = plan_adaptive_concurrency(
        {
            "requested_skill": "wuyong-habit-ultra",
            "requested_profile": "ultra",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "runtime_spawn_capacity": 40,
            "continuous_refill": True,
            "ready_work_units": ready(24),
        }
    )
    if ultra_concurrent_pool.get("declared_target_agent_count") != 8:
        problems.append("Ultra must always declare target agent count 8")
    if ultra_concurrent_pool.get("concurrent_pool_target") != 8 or ultra_concurrent_pool.get("continuous_refill_target") != 8:
        problems.append("Ultra concurrent and refill pool targets must be exactly 8")
    if ultra_concurrent_pool.get("effective_target_agent_count") != 8:
        problems.append("Ultra effective simultaneous target must not exceed 8 even when capacity and work exceed 8")
    if ultra_concurrent_pool.get("spawn_batch_size") != 8 or len(ultra_concurrent_pool.get("runnable_now", [])) != 8:
        problems.append("Ultra first spawn wave must contain exactly 8 agents")
    if len(ultra_concurrent_pool.get("remaining_ready_work_units", [])) != 16:
        problems.append("Ultra work beyond the first 8 agents must remain available to later refill waves")


    ceiling = plan_adaptive_concurrency({"habit_mode": "lite", "task_phase": "execution", "active_agent_count": 2, "ready_work_units": ready(12), "runtime_spawn_capacity": 12, "task_agent_ceiling": 8})
    if ceiling["effective_target_agent_count"] > 8:
        problems.append("task ceiling must cap effective target")
    if ceiling["spawn_wave_limit"] != 8 or ceiling["spawn_batch_size"] != 6:
        problems.append("task ceiling and runtime free slots must bound next spawn batch")

    below_floor_ceiling = plan_adaptive_concurrency({"habit_mode": "ultra", "task_phase": "execution", "task_agent_ceiling": 6})
    if below_floor_ceiling["task_ceiling_status"] != "set" or below_floor_ceiling["adaptive_concurrency_status"] != "planning_required":
        problems.append("task ceiling below baseline must downshift and require materialized work, not block")
    if below_floor_ceiling["runnable_now"] or below_floor_ceiling["runnable_width"] != 0:
        problems.append("planning-required activation must not expose runnable agents")

    status = "PASS" if not problems else "FAIL"
    print(json.dumps({"status": status, "problems": problems}, ensure_ascii=False, indent=2))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
