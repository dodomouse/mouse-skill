#!/usr/bin/env python3
"""Selftest canonical habit profile normalization after pool retirement."""

from __future__ import annotations

import json

from habit_concurrency import CANONICAL_HABIT_SKILL, plan_adaptive_concurrency, resolve_habit_request
from habit_gate import evaluate_habit_gate


def ready(count: int) -> list[dict[str, object]]:
    return [
        {
            "work_unit_id": f"wu-{index}",
            "state": "ready",
            "resource_class": "readonly",
            "depends_on": [],
        }
        for index in range(count)
    ]


def main() -> int:
    problems: list[str] = []
    cases = (
        (resolve_habit_request("wuyong-habit", task_context={"route_id": "small-task"}), "lite"),
        (
            resolve_habit_request(
                "wuyong-habit",
                task_context={"route_id": "large-playdown", "formal_execution_confirmed": True},
            ),
            "full",
        ),
        (
            resolve_habit_request(
                "wuyong-habit",
                task_context={"task_type": "repository-wide code-map", "semantic_shard_count": 12},
            ),
            "ultra",
        ),
        (resolve_habit_request("wuyong-habit-lite", "ultra"), "lite"),
    )
    for result, expected in cases:
        if result["habit_profile"] != expected:
            problems.append(f"profile resolution expected {expected}: {result}")

    for profile in ("lite", "full", "ultra"):
        canonical = plan_adaptive_concurrency(
            {
                "habit_mode": CANONICAL_HABIT_SKILL,
                "habit_profile": profile,
                "task_phase": "execution",
                "host_delegation_capability": "available",
                "ready_work_units": ready(3),
            }
        )
        legacy = plan_adaptive_concurrency(
            {
                "habit_mode": f"wuyong-habit-{profile}",
                "task_phase": "execution",
                "host_delegation_capability": "available",
                "ready_work_units": ready(3),
            }
        )
        for field in (
            "habit_profile",
            "parallel_policy",
            "spawn_decision",
            "spawn_batch_size",
            "adaptive_concurrency_status",
            "pool_continuity_status",
        ):
            if canonical[field] != legacy[field]:
                problems.append(f"{profile} canonical/legacy mismatch for {field}")
        if canonical["declared_target_agent_count"] is not None:
            problems.append(f"{profile} must not declare a target")

    plan_only = plan_adaptive_concurrency(
        {
            "habit_mode": "wuyong-habit-ultra",
            "task_phase": "plan-only",
            "host_delegation_capability": "available",
            "ready_work_units": ready(4),
        }
    )
    if plan_only["spawn_decision"] != "no_spawn" or plan_only["continuous_refill"]["status"] != "retired":
        problems.append("plan-only must not spawn and must keep refill retired")

    fallback = evaluate_habit_gate(
        "wuyong-habit-full",
        0,
        [],
        "not-required",
        "execution",
        concurrency_inputs={
            "habit_mode": "full",
            "task_phase": "execution",
            "host_delegation_capability": "unavailable",
            "ready_work_units": ready(3),
        },
    )
    if fallback["activation_status"] != "satisfied" or not fallback["single_agent_fallback"]:
        problems.append("ordinary habit execution must fall back to one agent when host delegation is unavailable")

    status = "PASS" if not problems else "FAIL"
    print(json.dumps({"status": status, "problems": problems}, ensure_ascii=False, indent=2))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
