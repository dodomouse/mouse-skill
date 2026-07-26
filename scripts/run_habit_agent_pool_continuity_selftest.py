#!/usr/bin/env python3
"""Selftest the retired pool contract and real-parallel evidence gate."""

from __future__ import annotations

import json
from typing import Any

from habit_concurrency import plan_adaptive_concurrency
from habit_gate import evaluate_habit_gate


def unit(work_unit_id: str, path: str) -> dict[str, Any]:
    return {
        "work_unit_id": work_unit_id,
        "state": "ready",
        "resource_class": "write_candidate",
        "depends_on": [],
        "owned_paths": [path],
    }


def evidence(
    work_unit_id: str,
    runtime_id: str,
    path: str,
    started_at: int,
    ended_at: int,
) -> dict[str, Any]:
    return {
        "assignment_id": f"assignment-{work_unit_id}",
        "runtime_agent_id": runtime_id,
        "work_unit_id": work_unit_id,
        "owned_paths": [path],
        "dependencies": [],
        "started_at": started_at,
        "ended_at": ended_at,
        "status": "completed",
        "result_reference": f"artifact://{work_unit_id}",
    }


def gate(rows: list[dict[str, Any]], *, required: bool = True) -> dict[str, Any]:
    return evaluate_habit_gate(
        "wuyong-habit-ultra",
        len(rows),
        rows,
        "satisfied" if rows else "not-required",
        "execution",
        concurrency_inputs={
            "habit_mode": "ultra",
            "task_phase": "execution",
            "real_parallel_required": required,
            "host_delegation_capability": "available",
            "ready_work_units": [unit("a", "src/a.py"), unit("b", "src/b.py")],
        },
        provenance_verifier=lambda _request: {"status": "verified", "problems": []},
    )


def main() -> int:
    problems: list[str] = []
    plan = plan_adaptive_concurrency(
        {
            "habit_mode": "ultra",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "continuous_refill": True,
            "active_agent_count": 1,
            "closed_agent_count": 4,
            "ready_work_units": [unit("a", "src/a.py"), unit("b", "src/b.py")],
        }
    )
    if plan["pool_continuity_status"] != "retired":
        problems.append("pool continuity must be retired")
    if plan["continuous_refill"]["status"] != "retired" or plan["continuous_refill"]["spawn_count"] != 0:
        problems.append("legacy refill flags must not schedule agents")

    one = gate([evidence("a", "runtime-a", "src/a.py", 0, 10)])
    if one["activation_status"] != "blocked":
        problems.append("one agent must not satisfy real_parallel_required")

    serial = gate(
        [
            evidence("a", "runtime-a", "src/a.py", 0, 5),
            evidence("b", "runtime-b", "src/b.py", 5, 10),
        ]
    )
    if serial["activation_status"] != "blocked":
        problems.append("serial delegation must not satisfy real_parallel_required")

    conflicting = gate(
        [
            evidence("a", "runtime-a", "src/shared.py", 0, 10),
            evidence("b", "runtime-b", "src/shared.py", 1, 9),
        ]
    )
    if conflicting["activation_status"] != "blocked":
        problems.append("owned path conflict must not satisfy real_parallel_required")

    root_conflict_rows = [
        evidence("a", "runtime-a", ".", 0, 10),
        evidence("b", "runtime-b", "src/b.py", 1, 9),
    ]
    if gate(root_conflict_rows)["activation_status"] != "blocked":
        problems.append("repository-root ownership must conflict with a child path")

    dependent_rows = [
        evidence("a", "runtime-a", "src/a.py", 0, 10),
        evidence("b", "runtime-b", "src/b.py", 1, 9),
        evidence("c", "runtime-c", "src/c.py", 2, 8),
    ]
    dependent_rows[1]["dependencies"] = ["a"]
    dependent_rows[2]["dependencies"] = ["b"]
    if gate(dependent_rows)["activation_status"] != "blocked":
        problems.append("transitive dependency chains must not satisfy real parallel")

    incomplete_rows = [
        evidence("a", "runtime-a", "src/a.py", 0, 10),
        evidence("b", "runtime-b", "src/b.py", 1, 9),
    ]
    incomplete_rows[1]["status"] = "running"
    incomplete_rows[1]["result_reference"] = ""
    if gate(incomplete_rows)["activation_status"] != "blocked":
        problems.append("unfinished evidence without result_reference must not satisfy real parallel")

    malformed_rows = [
        evidence("a", "runtime-a", "src/a.py", 0, 10),
        evidence("b", "runtime-b", "src/b.py", 1, 9),
    ]
    malformed_rows[0]["owned_paths"] = [{"x": 1}]
    malformed_rows[1]["dependencies"] = [{"y": 2}]
    if gate(malformed_rows)["activation_status"] != "blocked":
        problems.append("non-string owned_paths or dependencies must fail closed")

    normalized_root_rows = [
        evidence("a", "runtime-a", "src/..", 0, 10),
        evidence("b", "runtime-b", "src/b.py", 1, 9),
    ]
    if gate(normalized_root_rows)["activation_status"] != "blocked":
        problems.append("normalized repository-root ownership must conflict with child paths")

    valid = gate(
        [
            evidence("a", "runtime-a", "src/a.py", 0, 10),
            evidence("b", "runtime-b", "src/b.py", 1, 9),
        ]
    )
    if valid["activation_status"] != "satisfied" or not valid["real_parallel_evidence_ok"]:
        problems.append("two independent overlapping assignments must satisfy real_parallel_required")

    missing_provenance = evaluate_habit_gate(
        "wuyong-habit-ultra",
        2,
        [
            evidence("a", "runtime-a", "src/a.py", 0, 10),
            evidence("b", "runtime-b", "src/b.py", 1, 9),
        ],
        "satisfied",
        "execution",
        concurrency_inputs={
            "habit_mode": "ultra",
            "task_phase": "execution",
            "real_parallel_required": True,
            "host_delegation_capability": "available",
            "ready_work_units": [unit("a", "src/a.py"), unit("b", "src/b.py")],
        },
    )
    if missing_provenance["activation_status"] != "blocked":
        problems.append("hard real parallel must require host provenance verification")

    optional = gate([], required=False)
    if optional["activation_status"] != "satisfied" or optional["count_status"] != "retired":
        problems.append("ordinary execution must not be blocked by retired pool counts")

    status = "PASS" if not problems else "FAIL"
    print(json.dumps({"status": status, "problems": problems}, ensure_ascii=False, indent=2))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
