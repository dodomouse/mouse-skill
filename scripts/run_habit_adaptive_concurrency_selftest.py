#!/usr/bin/env python3
"""Selftest retirement of fixed habit concurrency targets."""

from __future__ import annotations

import json
from typing import Any

from habit_concurrency import habit_policy, plan_adaptive_concurrency


def unit(work_unit_id: str, path: str = "") -> dict[str, Any]:
    row: dict[str, Any] = {
        "work_unit_id": work_unit_id,
        "state": "ready",
        "resource_class": "readonly" if not path else "write_candidate",
        "depends_on": [],
    }
    if path:
        row["owned_paths"] = [path]
    return row


def main() -> int:
    problems: list[str] = []
    for alias in ("wuyong-habit", "lite", "full", "ultra", "wuyong-habit-ultra"):
        policy = habit_policy(alias)
        if not policy or policy["agent_floor"] != 0 or policy["baseline_target"] != 0:
            problems.append(f"{alias} must not define an agent floor or target")
        elif policy["adaptive_concurrency"] is not False or policy["legacy_pool_policy"] != "retired":
            problems.append(f"{alias} must expose the retired pool policy")

    plan = plan_adaptive_concurrency(
        {
            "habit_mode": "ultra",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "runtime_spawn_capacity": 10,
            "ready_work_units": [unit("a"), unit("b"), unit("c")],
        }
    )
    if plan["spawn_decision"] != "spawn" or plan["spawn_batch_size"] != 3:
        problems.append("all available independent work units should be delegated without a profile target")
    for field in ("declared_target_agent_count", "concurrent_pool_target", "continuous_refill_target"):
        if plan[field] is not None:
            problems.append(f"{field} must be retired")
    if plan["adaptive_concurrency_status"] != "retired" or plan["target_attainment"] != "retired":
        problems.append("adaptive target attainment must be retired")
    if plan["continuous_refill"]["status"] != "retired" or plan["continuous_refill"]["enabled"]:
        problems.append("continuous refill must be a non-executing tombstone")
    if plan["full_load_gate_required"] or plan["full_load_gate_status"] != "not-required":
        problems.append("full-load must not participate in admission")

    conflict = plan_adaptive_concurrency(
        {
            "habit_mode": "full",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "ready_work_units": [unit("a", "src/shared.py"), unit("b", "src/shared.py")],
        }
    )
    if conflict["spawn_decision"] != "no_spawn" or not conflict["single_agent_fallback"]:
        problems.append("conflicting work units must fall back to single-agent execution")

    no_host = plan_adaptive_concurrency(
        {
            "habit_mode": "full",
            "task_phase": "execution",
            "host_delegation_capability": "unavailable",
            "ready_work_units": [unit("a"), unit("b")],
        }
    )
    if no_host["execution_plan_status"] != "allowed" or not no_host["single_agent_fallback"]:
        problems.append("missing delegation capability must not block ordinary execution")

    required = plan_adaptive_concurrency(
        {
            "habit_mode": "full",
            "task_phase": "execution",
            "real_parallel_required": True,
            "host_delegation_capability": "available",
            "ready_work_units": [unit("only")],
        }
    )
    if required["execution_plan_status"] != "blocked":
        problems.append("hard real_parallel_required must need at least two independent units")

    status = "PASS" if not problems else "FAIL"
    print(json.dumps({"status": status, "problems": problems}, ensure_ascii=False, indent=2))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
