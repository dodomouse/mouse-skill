#!/usr/bin/env python3
"""Selftest optional delegation and hard real-parallel decisions."""

from __future__ import annotations

import json

from habit_concurrency import plan_adaptive_concurrency


def unit(name: str) -> dict[str, object]:
    return {"work_unit_id": name, "state": "ready", "resource_class": "readonly", "depends_on": []}


def main() -> int:
    problems: list[str] = []
    fallback = plan_adaptive_concurrency(
        {
            "habit_mode": "full",
            "task_phase": "execution",
            "host_delegation_capability": "unavailable",
            "ready_work_units": [unit("a"), unit("b")],
        }
    )
    if not fallback["single_agent_fallback"] or fallback["execution_plan_status"] != "allowed":
        problems.append("optional delegation must fall back to single-agent execution")
    hard = plan_adaptive_concurrency(
        {
            "habit_mode": "full",
            "task_phase": "execution",
            "real_parallel_required": True,
            "host_delegation_capability": "unavailable",
            "ready_work_units": [unit("a"), unit("b")],
        }
    )
    if hard["execution_plan_status"] != "blocked":
        problems.append("explicit real_parallel_required must block without real host capability")
    ready = plan_adaptive_concurrency(
        {
            "habit_mode": "ultra",
            "task_phase": "execution",
            "real_parallel_required": True,
            "host_delegation_capability": "available",
            "ready_work_units": [unit("a"), unit("b"), unit("c")],
        }
    )
    if ready["spawn_decision"] != "spawn" or ready["spawn_batch_size"] != 3:
        problems.append("hard parallel may dispatch all independent units without a profile target")
    status = "PASS" if not problems else "FAIL"
    print(json.dumps({"status": status, "problems": problems}, ensure_ascii=False, indent=2))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
