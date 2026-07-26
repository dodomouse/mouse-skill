#!/usr/bin/env python3
"""Selftest that only conflict-free work units are parallel candidates."""

from __future__ import annotations

import json

from habit_concurrency import plan_adaptive_concurrency


def main() -> int:
    units = [
        {
            "work_unit_id": "a",
            "state": "ready",
            "resource_class": "write_candidate",
            "owned_paths": ["src/shared.py"],
            "depends_on": [],
        },
        {
            "work_unit_id": "b",
            "state": "ready",
            "resource_class": "write_candidate",
            "owned_paths": ["src/shared.py"],
            "depends_on": [],
        },
    ]
    optional = plan_adaptive_concurrency(
        {
            "habit_mode": "full",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "ready_work_units": units,
        }
    )
    required = plan_adaptive_concurrency(
        {
            "habit_mode": "full",
            "task_phase": "execution",
            "real_parallel_required": True,
            "host_delegation_capability": "available",
            "ready_work_units": units,
        }
    )
    problems: list[str] = []
    if optional["spawn_decision"] != "no_spawn" or not optional["single_agent_fallback"]:
        problems.append("conflicting units must use optional single-agent fallback")
    if required["execution_plan_status"] != "blocked":
        problems.append("conflicting units cannot satisfy hard real parallel")

    missing_ownership = plan_adaptive_concurrency(
        {
            "habit_mode": "full",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "ready_work_units": [
                {
                    "work_unit_id": "missing",
                    "state": "ready",
                    "resource_class": "write_candidate",
                    "depends_on": [],
                },
                units[0],
            ],
        }
    )
    if missing_ownership["spawn_decision"] == "spawn":
        problems.append("write_candidate without owned_paths must not be parallelized")

    broad_ownership = plan_adaptive_concurrency(
        {
            "habit_mode": "full",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "ready_work_units": [
                {**units[0], "work_unit_id": "broad", "owned_paths": ["."]},
                {**units[1], "work_unit_id": "specific", "owned_paths": ["src/x.py"]},
            ],
        }
    )
    if broad_ownership["spawn_decision"] == "spawn":
        problems.append("owned_paths '.' must conflict with every specific repository path")
    status = "PASS" if not problems else "FAIL"
    print(json.dumps({"status": status, "problems": problems}, ensure_ascii=False, indent=2))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
