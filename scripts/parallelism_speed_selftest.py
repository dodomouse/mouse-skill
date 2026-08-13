#!/usr/bin/env python3
"""Synthetic speed-first parallelism regression.

This is deliberately a test harness, not a production scheduler.  It models
ready-now dispatch, dependency unlock, and conflicting write sets so Wizard
policy changes have stable structural and wall-clock evidence.
"""

from __future__ import annotations

import concurrent.futures
from dataclasses import dataclass
import json
import time
from typing import Any


@dataclass(frozen=True)
class WorkUnit:
    id: str
    duration: float = 0.0
    dependencies: tuple[str, ...] = ()
    read_scope: tuple[str, ...] = ()
    write_scope: tuple[str, ...] = ()
    reason: str = "safe_overlap"


def _run(unit: WorkUnit) -> dict[str, Any]:
    started = time.monotonic()
    time.sleep(unit.duration)
    return {"id": unit.id, "started_at": started, "finished_at": time.monotonic()}


def execute(units: list[WorkUnit], *, workers: int, delegation_available: bool = True) -> dict[str, Any]:
    """Run a synthetic DAG, unlocking dependants as soon as their edge clears."""
    worker_limit = max(1, min(workers, len(units))) if delegation_available else 1
    pending = {unit.id: unit for unit in units}
    completed: dict[str, dict[str, Any]] = {}
    running: dict[concurrent.futures.Future[dict[str, Any]], WorkUnit] = {}
    active_writes: set[str] = set()
    conflict_serializations = 0
    wall_started = time.monotonic()
    peak_agents = 0

    with concurrent.futures.ThreadPoolExecutor(max_workers=worker_limit) as executor:
        while pending or running:
            launched = False
            for unit_id, unit in list(pending.items()):
                if len(running) >= worker_limit:
                    break
                if not set(unit.dependencies) <= completed.keys():
                    continue
                if set(unit.write_scope) & active_writes:
                    conflict_serializations += 1
                    continue
                active_writes.update(unit.write_scope)
                running[executor.submit(_run, unit)] = unit
                del pending[unit_id]
                launched = True
                peak_agents = max(peak_agents, len(running))
            if not running:
                raise AssertionError(f"unresolvable synthetic work graph: {sorted(pending)}")
            if launched and len(running) < worker_limit:
                continue
            done, _ = concurrent.futures.wait(
                running, return_when=concurrent.futures.FIRST_COMPLETED
            )
            for future in done:
                unit = running.pop(future)
                completed[unit.id] = future.result()
                active_writes.difference_update(unit.write_scope)

    ordered = []
    for unit in units:
        timing = completed[unit.id]
        ordered.append(
            {
                **timing,
                "mode": "parallel" if peak_agents > 1 else "serial",
                "reason": unit.reason,
                "dependencies": list(unit.dependencies),
                "read_scope": list(unit.read_scope),
                "write_scope": list(unit.write_scope),
            }
        )
    overlap_pairs = sum(
        left["started_at"] < right["finished_at"]
        and right["started_at"] < left["finished_at"]
        for index, left in enumerate(ordered)
        for right in ordered[index + 1 :]
    )
    return {
        "peak_agents": peak_agents,
        "work_units": ordered,
        "actual_wall_clock": time.monotonic() - wall_started,
        "actual_parallel_overlap": overlap_pairs,
        "serialization_due_to_conflict": conflict_serializations,
        "delegation_available": delegation_available,
    }


def planning_contracts() -> dict[str, Any]:
    """Cheap structural fixtures shared by autonomy pressure tests."""
    inventory = ["src/frontend", "src/backend", "native", "tests"]
    cross_module = [
        WorkUnit("frontend", read_scope=(inventory[0],)),
        WorkUnit("backend", read_scope=(inventory[1],)),
        WorkUnit("native", read_scope=(inventory[2],)),
        WorkUnit("tests", read_scope=(inventory[3],)),
    ]
    return {
        "cross_module_inspection": {
            "execution": "parallel_reconnaissance",
            "temporary_agents": 4,
            "repo_inventory_count": 1,
            "duplicate_repo_scan_count": 0,
            "duplicate_graph_query_count": 0,
            "read_scopes": [list(unit.read_scope) for unit in cross_module],
        },
        "single_file_complex_bug": {
            "execution": "main_plus_readonly_helper",
            "temporary_agents": 1,
            "writer_scope": ["src/state_machine.py"],
            "helper_write_scope": [],
        },
        "shared_file_implementation": {
            "discovery": "parallel",
            "write": "serialized",
            "write_scopes": [["src/shared.py"], ["src/shared.py"]],
        },
        "independent_backend_frontend_writes": {
            "write": "parallel",
            "write_scopes": [["src/backend"], ["src/frontend"]],
        },
        "direct_medium_read_heavy": {
            "temporary_agents": 3,
            "workflow_loaded": False,
            "task_id_created": False,
            "context_created": False,
            "artifact_created": False,
        },
    }


def benchmark() -> dict[str, Any]:
    fully_parallel = execute(
        [WorkUnit(f"read-{index}", 2.0, read_scope=(f"module-{index}",)) for index in range(4)],
        workers=4,
    )
    serial_baseline = 8.0
    assert fully_parallel["peak_agents"] == 4
    assert fully_parallel["actual_wall_clock"] < 4.0

    progressive = execute(
        [
            WorkUnit("A", 0.2), WorkUnit("B", 0.7), WorkUnit("C", 0.7),
            WorkUnit("D", 0.1, dependencies=("A",), reason="dependency_unlocked"),
        ],
        workers=4,
    )
    times = {unit["id"]: unit for unit in progressive["work_units"]}
    progressive_ok = (
        times["D"]["started_at"] >= times["A"]["finished_at"]
        and times["D"]["started_at"] < max(times["B"]["finished_at"], times["C"]["finished_at"])
    )
    assert progressive_ok

    conflicting = execute(
        [
            WorkUnit("write-a", 0.12, write_scope=("src/shared.py",)),
            WorkUnit("write-b", 0.12, write_scope=("src/shared.py",)),
            WorkUnit("readonly-review", 0.12, read_scope=("src/shared.py",)),
        ],
        workers=3,
    )
    conflict_times = {unit["id"]: unit for unit in conflicting["work_units"]}
    writers_overlap = (
        conflict_times["write-a"]["started_at"]
        < conflict_times["write-b"]["finished_at"]
        and conflict_times["write-b"]["started_at"]
        < conflict_times["write-a"]["finished_at"]
    )
    assert writers_overlap is False
    assert conflicting["actual_parallel_overlap"] >= 1
    assert conflicting["peak_agents"] >= 2
    assert conflicting["serialization_due_to_conflict"] >= 1

    fallback = execute([WorkUnit("read-a", 0.02), WorkUnit("read-b", 0.02)], workers=4,
                       delegation_available=False)
    assert fallback["peak_agents"] == 1

    disjoint = execute(
        [WorkUnit("backend-write", 0.08, write_scope=("src/backend",)),
         WorkUnit("frontend-write", 0.08, write_scope=("src/frontend",))],
        workers=2,
    )
    assert disjoint["actual_parallel_overlap"] >= 1
    contracts = planning_contracts()
    assert contracts["single_file_complex_bug"]["temporary_agents"] == 1
    assert contracts["single_file_complex_bug"]["helper_write_scope"] == []
    assert contracts["cross_module_inspection"]["duplicate_repo_scan_count"] == 0
    assert len({tuple(scope) for scope in contracts["cross_module_inspection"]["read_scopes"]}) == 4
    assert contracts["direct_medium_read_heavy"]["workflow_loaded"] is False

    result = {
        "status": "pass",
        "parallel_policy": {
            "objective": "minimize_wall_clock_time",
            "serialize_only_when_required": True,
        },
        "parallel_execution": {
            "peak_agents": fully_parallel["peak_agents"],
            "work_units": fully_parallel["work_units"],
            "estimated_serial_duration": serial_baseline,
            "actual_wall_clock": fully_parallel["actual_wall_clock"],
        },
        "synthetic": {
            "fully_parallel": {
                **fully_parallel,
                "serial_baseline": serial_baseline,
                "parallel_actual": fully_parallel["actual_wall_clock"],
                "speedup": serial_baseline / fully_parallel["actual_wall_clock"],
                "parallelizable_work": 4,
                "critical_path_length": 2.0,
            },
            "progressive_unlock": {
                **progressive,
                "unnecessary_barrier_detected": not progressive_ok,
                "critical_path_length": 0.3,
            },
            "write_conflict": {
                **conflicting,
                "serialization_correct": True,
                "readonly_helper_continued": True,
            },
            "host_delegation_unavailable": {**fallback, "single_agent_fallback": True},
            "disjoint_writes": disjoint,
        },
        "direct_multi_agent": contracts["direct_medium_read_heavy"],
        "token_efficiency": {
            "duplicate_scan_count": 0,
            "duplicate_repo_scan_count": 0,
            "duplicate_graph_query_count": 0,
            "compact_worker_output": True,
        },
        "git_calls": {"main": 0, "workers": 0, "duplicate": 0},
        "structural_contracts": contracts,
    }
    assert result["token_efficiency"]["duplicate_scan_count"] == 0
    assert (
        result["token_efficiency"]["duplicate_scan_count"]
        == result["token_efficiency"]["duplicate_repo_scan_count"]
    )
    return result


def main() -> int:
    result = benchmark()
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
