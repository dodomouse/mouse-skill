#!/usr/bin/env python3
"""Validate CodexMgr's strong-model delegation evidence metadata."""

from __future__ import annotations

import ast
import json
import sqlite3
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "codexmgr" / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from codexmgr.db import connection  # noqa: E402
from codexmgr.services import runtime_db  # noqa: E402


LEGACY_UI_EXPRESSIONS = (
    "run.agent_floor",
    "run.baseline_target_agent_count",
    "run.desired_target_agent_count",
    "run.effective_target_agent_count",
)


def table_columns(conn: sqlite3.Connection, table: str) -> dict[str, sqlite3.Row]:
    return {str(row["name"]): row for row in conn.execute(f"PRAGMA table_info({table})")}


def main() -> int:
    problems: list[str] = []
    with tempfile.TemporaryDirectory(prefix="codexmgr-delegation-contract-") as raw:
        database = Path(raw) / "codexmgr.sqlite3"
        with connection(database, init=True) as conn:
            run_columns = table_columns(conn, "habit_runs")
            agent_columns = table_columns(conn, "habit_agents")
            for name in ("real_parallel_required", "delegation_mode", "delegation_status"):
                if name not in run_columns:
                    problems.append(f"habit_runs missing {name}")
            for name in (
                "assignment_id",
                "work_unit_id",
                "owned_paths_json",
                "dependencies_json",
                "acceptance_json",
                "integration_owner",
                "result_reference",
                "runtime_agent_id",
                "spawn_call_id",
            ):
                if name not in agent_columns:
                    problems.append(f"habit_agents missing {name}")
            delegation_mode = run_columns.get("delegation_mode")
            delegation_status = run_columns.get("delegation_status")
            if delegation_mode is None or delegation_mode["dflt_value"] != "'single_agent_fallback'":
                problems.append("delegation_mode must default to single_agent_fallback")
            if delegation_status is None or delegation_status["dflt_value"] != "'allowed'":
                problems.append("delegation_status must default to allowed")
            indexes = {
                str(row["name"])
                for row in conn.execute("PRAGMA index_list(habit_agents)")
            }
            if "idx_habit_agents_assignment" not in indexes:
                problems.append("habit_agents assignment uniqueness index missing")

        process = runtime_db.register_process(
            database_path=str(database),
            role="worker",
            habit_enabled=True,
            habit_mode="lite",
            cwd=str(ROOT),
        )
        fallback = runtime_db.create_habit_run(
            database_path=str(database),
            process_id=process["process_id"],
            mode="lite",
        )
        if (
            fallback.get("delegation_mode") != "single_agent_fallback"
            or fallback.get("delegation_status") != "allowed"
            or fallback.get("effective_target_agent_count") != 0
        ):
            problems.append(f"default run must be allowed single_agent_fallback: {fallback}")
        completed = runtime_db.complete_habit_run(
            database_path=str(database),
            habit_run_id=fallback["habit_run_id"],
        )
        if completed.get("completion_status") != "completed":
            problems.append(f"single_agent_fallback must complete without fixed floor: {completed}")

        required = runtime_db.create_habit_run(
            database_path=str(database),
            process_id=process["process_id"],
            mode="ultra",
            agent_floor=99,
            target_agents=99,
            real_parallel_required=True,
        )
        if required.get("delegation_status") != "blocked":
            problems.append(f"real_parallel_required without real evidence must block: {required}")
        delegated = runtime_db.add_habit_agent(
            database_path=str(database),
            habit_run_id=required["habit_run_id"],
            role="worker",
            runtime_agent_id="runtime-real-1",
            assignment_id="assignment-real-1",
            work_unit_id="work-real-1",
            owned_paths=["codexmgr/backend"],
            scope="codexmgr/backend",
            scope_key="codexmgr/backend",
            dependencies=[],
            acceptance=["delegation evidence"],
            integration_owner="root",
            status="running",
        )
        if delegated.get("delegation_status") != "blocked":
            problems.append(f"one delegated assignment must not satisfy real parallel: {delegated}")
        parallel = runtime_db.add_habit_agent(
            database_path=str(database),
            habit_run_id=required["habit_run_id"],
            role="worker",
            runtime_agent_id="runtime-real-2",
            assignment_id="assignment-real-2",
            work_unit_id="work-real-2",
            owned_paths=["codexmgr/frontend"],
            scope="codexmgr/frontend",
            scope_key="codexmgr/frontend",
            dependencies=[],
            acceptance=["parallel delegation evidence"],
            integration_owner="root",
            status="running",
        )
        if parallel.get("delegation_status") != "blocked":
            problems.append(f"open execution intervals must not satisfy real parallel: {parallel}")
        runtime_db.complete_habit_agent(
            database_path=str(database),
            habit_agent_id=delegated["habit_agent_id"],
            result_reference="evidence://real-1",
        )
        parallel_completed = runtime_db.complete_habit_agent(
            database_path=str(database),
            habit_agent_id=parallel["habit_agent_id"],
            result_reference="evidence://real-2",
        )
        if parallel_completed.get("delegation_status") != "blocked":
            problems.append(f"caller-supplied identifiers must not satisfy real parallel: {parallel_completed}")

        terminal_required = runtime_db.create_habit_run(
            database_path=str(database),
            process_id=process["process_id"],
            mode="full",
            real_parallel_required=True,
        )
        terminal_first = runtime_db.add_habit_agent(
            database_path=str(database),
            habit_run_id=terminal_required["habit_run_id"],
            role="worker",
            runtime_agent_id="runtime-terminal-1",
            assignment_id="assignment-terminal-1",
            work_unit_id="work-terminal-1",
            owned_paths=["codexmgr/terminal"],
            scope="codexmgr/terminal",
            scope_key="codexmgr/terminal",
            dependencies=[],
            acceptance=["terminal evidence"],
            integration_owner="root",
            result_reference="evidence://terminal-1",
            status="running",
        )
        terminal_second = runtime_db.add_habit_agent(
            database_path=str(database),
            habit_run_id=terminal_required["habit_run_id"],
            role="worker",
            runtime_agent_id="runtime-terminal-2",
            assignment_id="assignment-terminal-2",
            work_unit_id="work-terminal-2",
            owned_paths=["codexmgr/terminal-2"],
            scope="codexmgr/terminal-2",
            scope_key="codexmgr/terminal-2",
            dependencies=[],
            acceptance=["second terminal evidence"],
            integration_owner="root",
            result_reference="evidence://terminal-2",
            status="running",
        )
        if terminal_second.get("delegation_status") != "blocked":
            problems.append(f"open terminal assignments must remain blocked: {terminal_second}")
        runtime_db.complete_habit_agent(
            database_path=str(database),
            habit_agent_id=terminal_first["habit_agent_id"],
            result_reference="evidence://terminal-1",
        )
        terminal_parallel = runtime_db.complete_habit_agent(
            database_path=str(database),
            habit_agent_id=terminal_second["habit_agent_id"],
            result_reference="evidence://terminal-2",
        )
        if terminal_parallel.get("delegation_status") != "blocked":
            problems.append(
                f"untrusted terminal records must remain blocked: {terminal_parallel}"
            )
        runtime_db.update_habit_run(
            database_path=str(database),
            habit_run_id=terminal_required["habit_run_id"],
            agent_cleanup_status="satisfied",
            agent_inventory_status="checked",
            inventory_source="host-runtime",
        )
        terminal_completion = runtime_db.complete_habit_run(
            database_path=str(database),
            habit_run_id=terminal_required["habit_run_id"],
        )
        if terminal_completion.get("completion_status") != "cleanup_required":
            problems.append(
                "real_parallel_required must reject caller-supplied terminal evidence: "
                f"{terminal_completion}"
            )

        serial_reuse = runtime_db.create_habit_run(
            database_path=str(database),
            process_id=process["process_id"],
            mode="full",
            real_parallel_required=True,
        )
        runtime_db.add_habit_agent(
            database_path=str(database),
            habit_run_id=serial_reuse["habit_run_id"],
            role="worker",
            runtime_agent_id="runtime-reused-1",
            assignment_id="assignment-reused-1",
            work_unit_id="work-reused-1",
            owned_paths=["codexmgr/serial/one"],
            scope="codexmgr/serial/one",
            scope_key="codexmgr/serial/one",
            dependencies=[],
            acceptance=["first serial assignment"],
            integration_owner="root",
            result_reference="evidence://serial-1",
            status="completed",
        )
        second_serial_assignment = runtime_db.add_habit_agent(
            database_path=str(database),
            habit_run_id=serial_reuse["habit_run_id"],
            role="worker",
            runtime_agent_id="runtime-reused-1",
            assignment_id="assignment-reused-2",
            work_unit_id="work-reused-2",
            owned_paths=["codexmgr/serial/two"],
            scope="codexmgr/serial/two",
            scope_key="codexmgr/serial/two",
            dependencies=["work-reused-1"],
            acceptance=["second serial assignment"],
            integration_owner="root",
            status="running",
        )
        if second_serial_assignment.get("delegation_status") != "blocked":
            problems.append(
                "serial reuse may be recorded but must not satisfy real parallel: "
                f"{second_serial_assignment}"
            )
        try:
            runtime_db.add_habit_agent(
                database_path=str(database),
                habit_run_id=serial_reuse["habit_run_id"],
                role="worker",
                runtime_agent_id="runtime-reused-1",
                assignment_id="assignment-reused-3",
                work_unit_id="work-reused-3",
                owned_paths=["codexmgr/serial/three"],
                scope="codexmgr/serial/three",
                scope_key="codexmgr/serial/three",
                dependencies=[],
                acceptance=["must not overlap inflight identity"],
                integration_owner="root",
                status="running",
            )
        except ValueError as exc:
            if "inflight assignment" not in str(exc):
                problems.append(f"active runtime identity conflict raised wrong error: {exc}")
        else:
            problems.append("one runtime identity must not hold two inflight assignments")

        dependent = runtime_db.create_habit_run(
            database_path=str(database),
            process_id=process["process_id"],
            mode="full",
            real_parallel_required=True,
        )
        runtime_db.add_habit_agent(
            database_path=str(database),
            habit_run_id=dependent["habit_run_id"],
            role="worker",
            runtime_agent_id="runtime-dependent-1",
            assignment_id="assignment-dependent-1",
            work_unit_id="work-dependent-1",
            owned_paths=["codexmgr/dependent/one"],
            dependencies=[],
            acceptance=["first"],
            integration_owner="root",
            status="running",
        )
        dependent_second = runtime_db.add_habit_agent(
            database_path=str(database),
            habit_run_id=dependent["habit_run_id"],
            role="worker",
            runtime_agent_id="runtime-dependent-2",
            assignment_id="assignment-dependent-2",
            work_unit_id="work-dependent-2",
            owned_paths=["codexmgr/dependent/two"],
            dependencies=["work-dependent-1"],
            acceptance=["second"],
            integration_owner="root",
            status="running",
        )
        if dependent_second.get("delegation_status") != "blocked":
            problems.append(f"dependent work units must not satisfy real parallel: {dependent_second}")

        conflicting = runtime_db.create_habit_run(
            database_path=str(database),
            process_id=process["process_id"],
            mode="full",
            real_parallel_required=True,
        )
        runtime_db.add_habit_agent(
            database_path=str(database),
            habit_run_id=conflicting["habit_run_id"],
            role="worker",
            runtime_agent_id="runtime-conflict-1",
            assignment_id="assignment-conflict-1",
            work_unit_id="work-conflict-1",
            owned_paths=["codexmgr/shared"],
            dependencies=[],
            acceptance=["first"],
            integration_owner="root",
            status="running",
        )
        conflict_second = runtime_db.add_habit_agent(
            database_path=str(database),
            habit_run_id=conflicting["habit_run_id"],
            role="worker",
            runtime_agent_id="runtime-conflict-2",
            assignment_id="assignment-conflict-2",
            work_unit_id="work-conflict-2",
            owned_paths=["codexmgr/shared/nested"],
            dependencies=[],
            acceptance=["second"],
            integration_owner="root",
            status="running",
        )
        if conflict_second.get("delegation_status") != "blocked":
            problems.append(f"overlapping owned_paths must not satisfy real parallel: {conflict_second}")

        nonoverlap = runtime_db.create_habit_run(
            database_path=str(database),
            process_id=process["process_id"],
            mode="full",
            real_parallel_required=True,
        )
        nonoverlap_agent_ids: list[str] = []
        for suffix in ("1", "2"):
            added = runtime_db.add_habit_agent(
                database_path=str(database),
                habit_run_id=nonoverlap["habit_run_id"],
                role="worker",
                runtime_agent_id=f"runtime-nonoverlap-{suffix}",
                assignment_id=f"assignment-nonoverlap-{suffix}",
                work_unit_id=f"work-nonoverlap-{suffix}",
                owned_paths=[f"codexmgr/nonoverlap/{suffix}"],
                dependencies=[],
                acceptance=[f"nonoverlap {suffix}"],
                integration_owner="root",
                result_reference=f"evidence://nonoverlap-{suffix}",
                status="running",
            )
            nonoverlap_agent_ids.append(added["habit_agent_id"])
        with connection(database, init=True) as conn:
            conn.execute(
                """
                UPDATE habit_agents
                SET status='closed', started_at=?, ended_at=?, updated_at=?
                WHERE habit_agent_id=?
                """,
                ("2026-01-01T00:00:00+00:00", "2026-01-01T00:01:00+00:00", "2026-01-01T00:01:00+00:00", nonoverlap_agent_ids[0]),
            )
            conn.execute(
                """
                UPDATE habit_agents
                SET status='closed', started_at=?, ended_at=?, updated_at=?
                WHERE habit_agent_id=?
                """,
                ("2026-01-01T00:02:00+00:00", "2026-01-01T00:03:00+00:00", "2026-01-01T00:03:00+00:00", nonoverlap_agent_ids[1]),
            )
        runtime_db.update_habit_run(
            database_path=str(database),
            habit_run_id=nonoverlap["habit_run_id"],
            status="running",
        )
        refreshed = next(
            run
            for run in runtime_db.list_habit_runs(database_path=str(database))["habit_runs"]
            if run["habit_run_id"] == nonoverlap["habit_run_id"]
        )
        if refreshed.get("delegation_status") != "blocked":
            problems.append(f"non-overlapping execution intervals must not satisfy real parallel: {refreshed}")

    runtime_source_path = ROOT / "codexmgr" / "backend" / "codexmgr" / "services" / "runtime_db.py"
    runtime_source = runtime_source_path.read_text(encoding="utf-8-sig")
    runtime_tree = ast.parse(runtime_source)
    imported_modules = {
        node.module
        for node in ast.walk(runtime_tree)
        if isinstance(node, ast.ImportFrom) and node.module
    }
    for forbidden_module in ("habit_concurrency", "habit_gate"):
        if forbidden_module in imported_modules:
            problems.append(f"runtime_db still imports retired fixed-agent module: {forbidden_module}")
    for forbidden_call in ("plan_adaptive_concurrency", "evaluate_habit_gate", "habit_policy"):
        if any(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == forbidden_call
            for node in ast.walk(runtime_tree)
        ):
            problems.append(f"runtime_db still reaches retired fixed-agent planner: {forbidden_call}")
    if "below canonical" in runtime_source or "habit_concurrency_target_reached" in runtime_source:
        problems.append("runtime_db still exposes fixed floor/target admission semantics")

    run_all = (ROOT / "scripts" / "run_all_checks.py").read_text(encoding="utf-8-sig")
    if "run_codexmgr_habit_connection_selftest.py" in run_all:
        problems.append("run_all still reaches legacy CodexMgr habit fixed-target selftest")
    if "codexmgr/scripts/codexmgr_delegation_contract_selftest.py" not in run_all:
        problems.append("run_all is missing the CodexMgr delegation contract")
    for relative in (
        "test/test_behavior_suites.py",
        "test/test-manifest.json",
        "test/test-manifest.json.source",
    ):
        active_wiring = (ROOT / relative).read_text(encoding="utf-8-sig")
        for retired in (
            "run_codexmgr_habit_connection_selftest.py",
            "run_codexmgr_adaptive_habit_selftest.py",
            "codexmgr-habit-connection-selftest",
            "codexmgr-adaptive-habit-selftest",
        ):
            if retired in active_wiring:
                problems.append(f"{relative} still reaches retired fixed-agent check: {retired}")
        if "codexmgr/scripts/codexmgr_delegation_contract_selftest.py" not in active_wiring:
            problems.append(f"{relative} is missing the CodexMgr delegation contract")
    for relative in ("scripts/command_guard_engine.py", "scripts/habit_runtime_registry.py"):
        source = (ROOT / relative).read_text(encoding="utf-8-sig")
        if "from habit_concurrency import" in source:
            problems.append(f"{relative} still imports fixed-agent planner")

    overview = (ROOT / "codexmgr" / "frontend" / "src" / "components" / "Overview.tsx").read_text(
        encoding="utf-8"
    )
    for expression in LEGACY_UI_EXPRESSIONS:
        if expression in overview:
            problems.append(f"frontend still presents legacy scheduling field: {expression}")
    for marker in ("Delegation Mode", "Delegation Status", "Assignment Evidence"):
        if marker not in overview:
            problems.append(f"frontend missing delegation evidence marker: {marker}")

    readme = (ROOT / "codexmgr" / "README.md").read_text(encoding="utf-8")
    for marker in (
        "single_agent_fallback",
        "real_parallel_required=true",
        "assignment_id",
        "runtime_agent_id_or_spawn_call_id",
        "result_reference",
    ):
        if marker not in readme:
            problems.append(f"README missing delegation contract marker: {marker}")
    if "--target-agents" in readme:
        problems.append("README still advertises fixed target agent input")

    status = "PASS" if not problems else "FAIL"
    print(json.dumps({"status": status, "problems": problems}, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
