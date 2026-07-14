#!/usr/bin/env python3
"""Selftest codexmgr habit connection and run summary metadata."""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
CLIENT = ROOT / "codexmgr" / "scripts" / "codexmgr_client.py"


def run_cli(*args: str) -> dict:
    completed = subprocess.run(
        [sys.executable, str(CLIENT), *args],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    data = json.loads(completed.stdout or "{}")
    if completed.returncode != 0:
        raise AssertionError(f"command failed: {args}\nstdout={completed.stdout}\nstderr={completed.stderr}")
    return data


def habit_run(database: Path, habit_run_id: str) -> dict:
    conn = sqlite3.connect(database)
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute("SELECT * FROM habit_runs WHERE habit_run_id=?", (habit_run_id,)).fetchone()
        return dict(row)
    finally:
        conn.close()


def main() -> int:
    problems: list[str] = []
    with tempfile.TemporaryDirectory(prefix="codexmgr-habit-") as raw:
        root = Path(raw) / "root"
        common = ["--task-context-root", str(root)]
        unnamed = run_cli(*common, "register-process", "--role", "worker", "--habit-enabled", "1", "--habit-mode", "lite", "--cwd", str(ROOT))
        if unnamed.get("process_id") == "":
            problems.append(f"habit-enabled register-process without display-name should be allowed: {unnamed}")
        lite = run_cli(*common, "register-process", "--role", "worker", "--habit-enabled", "1", "--habit-mode", "lite", "--display-name", "lite-main", "--cwd", str(ROOT))
        full = run_cli(*common, "register-process", "--role", "worker", "--habit-enabled", "1", "--habit-mode", "full", "--display-name", "full-main", "--cwd", str(ROOT))
        ultra = run_cli(*common, "register-process", "--role", "worker", "--habit-enabled", "1", "--habit-mode", "ultra", "--display-name", "ultra-main", "--cwd", str(ROOT))
        blocked_proc = run_cli(*common, "register-process", "--role", "worker", "--habit-enabled", "1", "--habit-mode", "lite", "--display-name", "blocked-main", "--cwd", str(ROOT))
        lite_run = run_cli(*common, "create-habit-run", "--process-id", lite["process_id"], "--mode", "lite")
        full_run = run_cli(*common, "create-habit-run", "--process-id", full["process_id"], "--mode", "full", "--target-agents", "6")
        ultra_run = run_cli(*common, "create-habit-run", "--process-id", ultra["process_id"], "--mode", "ultra", "--target-agents", "24", "--task-agent-ceiling", "32")
        blocked_run = run_cli(*common, "create-habit-run", "--process-id", blocked_proc["process_id"], "--mode", "lite")
        if lite_run.get("agent_floor") != 2 or full_run.get("agent_floor") != 4 or ultra_run.get("agent_floor") != 8:
            problems.append(f"create-habit-run did not resolve canonical floors: {lite_run}, {full_run}, {ultra_run}")
        ultra_plan = ultra_run.get("concurrency_plan") or {}
        if (
            ultra_run.get("desired_target_agent_count") != 8
            or ultra_run.get("effective_target_agent_count") != 0
            or ultra_plan.get("declared_target_agent_count") != 8
            or ultra_plan.get("concurrent_pool_target") != 8
            or ultra_plan.get("continuous_refill_target") != 8
            or ultra_plan.get("mode_hard_ceiling") != 8
        ):
            problems.append(f"ultra run did not enforce the target-8 planning contract: {ultra_run}")

        lite_roles = ["Primary Implementation Specialist", "Independent Verification Reviewer"]
        for index, role in enumerate(lite_roles):
            added = run_cli(
                *common,
                "add-habit-agent",
                "--habit-run-id",
                lite_run["habit_run_id"],
                "--role",
                role,
                "--runtime-agent-id",
                f"lite-runtime-{index}",
                "--spawn-call-id",
                f"lite-spawn-{index}",
                "--work-unit-id",
                f"lite-work-{index}",
                "--scope",
                f"lite-scope-{index}",
                "--scope-key",
                f"lite-scope-{index}",
                "--dedupe-key",
                f"lite-dedupe-{index}",
                "--one-line-result",
                "ready",
            )
        if (
            added.get("spawned_agent_count") != 2
            or added.get("count_floor_status") != "satisfied"
            or added.get("evidence_gate_status") != "blocked"
            or added.get("agent_spawn_status") not in {"partial", "blocked"}
        ):
            problems.append(f"lite ordinary CodexMgr input did not fail closed without host provenance: {added}")

        full_roles = [
            "Planning Scope Boundary Agent",
            "Investigation Implementation Agent",
            "Verification Testing Agent",
            "Review Evidence Integration Agent",
        ]
        for index, role in enumerate(full_roles):
            full_added = run_cli(
                *common,
                "add-habit-agent",
                "--habit-run-id",
                full_run["habit_run_id"],
                "--role",
                role,
                "--runtime-agent-id",
                f"full-runtime-{index}",
                "--spawn-call-id",
                f"full-spawn-{index}",
                "--work-unit-id",
                f"full-work-{index}",
                "--scope",
                f"full-scope-{index}",
                "--scope-key",
                f"full-scope-{index}",
                "--evidence-json",
                '{"links":["artifact://full"]}',
                "--one-line-result",
                "ready",
            )
        if (
            full_added.get("spawned_agent_count") != 4
            or full_added.get("count_floor_status") != "satisfied"
            or full_added.get("evidence_gate_status") != "blocked"
            or full_added.get("agent_spawn_status") not in {"partial", "blocked"}
        ):
            problems.append(f"full ordinary CodexMgr input did not fail closed without host provenance: {full_added}")

        blocked_added = run_cli(
            *common,
            "add-habit-agent",
            "--habit-run-id",
            blocked_run["habit_run_id"],
            "--role",
            "blocked-agent",
            "--status",
            "blocked",
            "--work-unit-id",
            "blocked-work",
            "--scope",
            "blocked-scope",
            "--scope-key",
            "blocked-scope",
            "--one-line-result",
            "blocked",
        )
        if blocked_added.get("agent_spawn_status") not in {"partial", "blocked"}:
            problems.append(f"blocked agent did not make run partial/blocked: {blocked_added}")

        run_cli(
            *common,
            "update-habit-run",
            "--habit-run-id",
            lite_run["habit_run_id"],
            "--status",
            "running",
            "--agent-spawn-status",
            "satisfied",
            "--agent-cleanup-status",
            "partial",
            "--agent-inventory-status",
            "provided",
            "--inventory-source",
            "visible_runtime_scan",
            "--current-run-agent-ids-json",
            '["lite-runtime-0","lite-runtime-1"]',
            "--remaining-current-run-agent-ids-json",
            '["lite-runtime-1"]',
            "--cleanup-blockers-json",
            '["manual cleanup pending"]',
        )
        run_cli(
            *common,
            "write-progress",
            "--process-id",
            lite["process_id"],
            "--task-progress",
            "30%: habit lite connected",
            "--current-progress",
            "recording progress",
            "--progress-percent",
            "30",
            "--habit-run-id",
            lite_run["habit_run_id"],
        )
        cleanup_required = run_cli(*common, "complete-habit-run", "--habit-run-id", lite_run["habit_run_id"], "--status", "completed")
        if cleanup_required.get("completion_status") != "cleanup_required" or cleanup_required.get("ended_at") is not None:
            problems.append(f"complete-habit-run must request cleanup before ending: {cleanup_required}")
        run_cli(
            *common,
            "update-habit-run",
            "--habit-run-id",
            lite_run["habit_run_id"],
            "--agent-cleanup-status",
            "satisfied",
            "--agent-inventory-status",
            "provided",
            "--inventory-source",
            "visible_runtime_scan",
            "--current-run-agent-ids-json",
            '["lite-runtime-0","lite-runtime-1"]',
            "--remaining-current-run-agent-ids-json",
            "[]",
            "--cleanup-blockers-json",
            "[]",
        )
        completed = run_cli(*common, "complete-habit-run", "--habit-run-id", lite_run["habit_run_id"], "--status", "completed")
        if not completed.get("ended_at") or completed.get("completion_status") != "completed":
            problems.append(f"complete-habit-run did not return completed ended_at after cleanup evidence: {completed}")

        database = Path(run_cli(*common, "init-db")["database"])
        lite_row = habit_run(database, lite_run["habit_run_id"])
        full_row = habit_run(database, full_run["habit_run_id"])
        ultra_row = habit_run(database, ultra_run["habit_run_id"])
        blocked_row = habit_run(database, blocked_run["habit_run_id"])
        if (
            lite_row.get("spawned_agent_count") != 2
            or lite_row.get("count_floor_status") != "satisfied"
            or lite_row.get("evidence_gate_status") != "blocked"
            or lite_row.get("agent_spawn_status") not in {"partial", "blocked"}
        ):
            problems.append(f"unexpected lite run summary: {lite_row}")
        if (
            full_row.get("spawned_agent_count") != 4
            or full_row.get("count_floor_status") != "satisfied"
            or full_row.get("evidence_gate_status") != "blocked"
            or full_row.get("agent_spawn_status") not in {"partial", "blocked"}
        ):
            problems.append(f"unexpected full run summary: {full_row}")
        ultra_row_plan = json.loads(ultra_row.get("concurrency_plan_json") or "{}")
        if (
            ultra_row.get("agent_floor") != 8
            or ultra_row.get("desired_target_agent_count") != 8
            or ultra_row.get("effective_target_agent_count") != 0
            or ultra_row.get("task_agent_ceiling") != 32
            or ultra_row_plan.get("declared_target_agent_count") != 8
            or ultra_row_plan.get("concurrent_pool_target") != 8
            or ultra_row_plan.get("continuous_refill_target") != 8
            or ultra_row_plan.get("mode_hard_ceiling") != 8
        ):
            problems.append(f"unexpected ultra adaptive run summary: {ultra_row}")
        if blocked_row.get("agent_spawn_status") not in {"partial", "blocked"}:
            problems.append(f"unexpected blocked run summary: {blocked_row}")
        if lite_row.get("agent_cleanup_status") != "satisfied" or lite_row.get("agent_inventory_status") != "provided":
            problems.append("cleanup metadata was not updated")

        conn = sqlite3.connect(database)
        try:
            progress_count = conn.execute(
                "SELECT COUNT(*) FROM task_progress_events WHERE habit_run_id=?",
                (lite_run["habit_run_id"],),
            ).fetchone()[0]
            event_count = conn.execute(
                "SELECT COUNT(*) FROM runtime_events WHERE event_type IN ('habit_agent_added', 'habit_run_updated', 'habit_run_completed', 'habit_concurrency_planned')",
            ).fetchone()[0]
        finally:
            conn.close()
        if progress_count < 1:
            problems.append("progress event with habit_run_id was not recorded")
        if event_count < 3:
            problems.append("habit runtime events were not recorded")
    status = "PASS" if not problems else "FAIL"
    print(json.dumps({"status": status, "problems": problems}, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
