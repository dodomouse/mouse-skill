#!/usr/bin/env python3
"""Selftest adaptive scale-up and capacity downshift decisions."""

from __future__ import annotations

import json

from habit_concurrency import plan_adaptive_concurrency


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


def main() -> int:
    problems: list[str] = []

    lite = plan_adaptive_concurrency({"habit_mode": "lite", "task_phase": "execution", "active_agent_count": 2, "runtime_spawn_capacity": 5, "ready_work_units": ready(5)})
    if lite["desired_target_agent_count"] != 5 or lite["spawn_delta"] != 3 or lite["scale_decision"] != "scale_up":
        problems.append("lite readonly ready work units must scale above floor")
    if lite["spawn_wave_limit"] != 5 or lite["spawn_batch_size"] != 3 or len(lite["runnable_now"]) != 3:
        problems.append("lite active=2 must use runtime free slots within the conflict-free wave")

    full = plan_adaptive_concurrency({"habit_mode": "full", "task_phase": "execution", "active_agent_count": 4, "runtime_spawn_capacity": 9, "semantic_shard_count": 7})
    if full["desired_target_agent_count"] != 7 or full["spawn_delta"] != 0 or full["planning_required"] is not True or full["runnable_now"]:
        problems.append("full semantic shards without ready work units must require planning instead of spawning")

    ultra = plan_adaptive_concurrency({"habit_mode": "ultra", "task_phase": "execution", "active_agent_count": 8, "runtime_spawn_capacity": 32, "semantic_shard_count": 24})
    if (
        ultra.get("declared_target_agent_count") != 8
        or ultra.get("desired_target_agent_count") != 8
        or ultra.get("effective_target_agent_count") != 8
        or ultra["spawn_delta"] != 0
        or ultra["planning_required"] is not True
    ):
        problems.append("ultra active pool must count toward effective target while unmaterialized shards remain planning-required")

    no_ready = plan_adaptive_concurrency({"habit_mode": "full", "task_phase": "execution", "active_agent_count": 4, "runtime_spawn_capacity": 10})
    if no_ready["desired_target_agent_count"] != 4 or no_ready["effective_target_agent_count"] != 4 or no_ready["spawn_delta"] != 0 or no_ready["scale_decision"] != "hold":
        problems.append("an already-full active pool with no queued work must hold instead of disappearing from target accounting")

    rate_limited = plan_adaptive_concurrency({"habit_mode": "full", "task_phase": "execution", "active_agent_count": 4, "runtime_spawn_capacity": 10, "ready_work_units": ready(8), "runtime_metrics": {"rate_limit_signal": True}})
    if "rate-limit signal" not in rate_limited["downshift_reasons"] or rate_limited["scale_decision"] not in {"hold", "scale_down"} or rate_limited["spawn_batch_size"] != 0:
        problems.append("rate limit must stop additional spawn")

    memory_pressure = plan_adaptive_concurrency({"habit_mode": "full", "task_phase": "execution", "active_agent_count": 4, "runtime_spawn_capacity": 10, "ready_work_units": ready(8), "runtime_metrics": {"memory_pressure": True}})
    if "memory pressure" not in memory_pressure["downshift_reasons"]:
        problems.append("memory pressure must downshift")

    blocked_capacity = plan_adaptive_concurrency({"habit_mode": "full", "task_phase": "execution", "active_agent_count": 0, "runtime_spawn_capacity": 3, "ready_work_units": ready(8)})
    if blocked_capacity["target_attainment"] == "blocked":
        problems.append("runtime capacity below baseline must downshift instead of blocking")
    if blocked_capacity["spawn_delta"] != 3 or blocked_capacity["spawn_batch_size"] != 3 or len(blocked_capacity["runnable_now"]) != 3:
        problems.append("downshifted scale plan must publish runnable work up to available capacity")

    lite_bounded = plan_adaptive_concurrency({"habit_mode": "lite", "task_phase": "execution", "active_agent_count": 5, "runtime_spawn_capacity": 20, "ready_work_units": ready(20)})
    if lite_bounded["spawn_wave_limit"] != 20 or lite_bounded["spawn_batch_size"] != 15:
        problems.append("lite active=5 must use conflict-free wave and runtime capacity, not ceil(active*0.5)")

    full_bounded = plan_adaptive_concurrency({"habit_mode": "full", "task_phase": "execution", "active_agent_count": 10, "runtime_spawn_capacity": 30, "ready_work_units": ready(30)})
    if full_bounded["spawn_wave_limit"] != 30 or full_bounded["spawn_batch_size"] != 20:
        problems.append("full active=10 must use conflict-free wave and runtime capacity, not bounded wave limit 5")

    ultra_bounded = plan_adaptive_concurrency({"habit_mode": "ultra", "task_phase": "execution", "active_agent_count": 20, "runtime_spawn_capacity": 40, "ready_work_units": ready(40)})
    if (
        ultra_bounded.get("declared_target_agent_count") != 8
        or ultra_bounded.get("effective_target_agent_count") != 8
        or ultra_bounded.get("spawn_wave_limit") != 8
        or ultra_bounded.get("spawn_batch_size") != 0
        or ultra_bounded.get("mode_hard_ceiling") != 8
    ):
        problems.append("ultra active=20 must not request a simultaneous pool above the fixed ceiling 8")

    status = "PASS" if not problems else "FAIL"
    print(json.dumps({"status": status, "problems": problems}, ensure_ascii=False, indent=2))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
