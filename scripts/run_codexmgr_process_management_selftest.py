#!/usr/bin/env python3
"""Selftest codexmgr process naming, filtering, and startup cleanup."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import sqlite3
from contextlib import closing
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
CLIENT = ROOT / "codexmgr" / "scripts" / "codexmgr_client.py"
HABIT_REGISTRY = ROOT / "scripts" / "habit_runtime_registry.py"
BACKEND = ROOT / "codexmgr" / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from codexmgr.services import runtime_db  # noqa: E402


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


def run_habit_registry(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(HABIT_REGISTRY), *args],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )


def count(conn: sqlite3.Connection, table: str, where: str, params: tuple[str, ...]) -> int:
    return int(conn.execute(f"SELECT COUNT(*) FROM {table} WHERE {where}", params).fetchone()[0])


def main() -> int:
    problems: list[str] = []
    with tempfile.TemporaryDirectory(prefix="codexmgr-process-") as raw:
        root = Path(raw) / "root"
        common = ["--task-context-root", str(root)]
        database = Path(run_cli(*common, "init-db")["database"])

        missing_name = run_habit_registry(*common, "--habit-mode", "lite", "--cwd", str(ROOT))
        missing_payload = json.loads(missing_name.stdout or "{}")
        if missing_name.returncode != 0 or missing_payload.get("codex_process_name_status") != "not_required":
            problems.append(f"habit runtime registration without process name should be allowed: {missing_payload}")

        named = run_habit_registry(*common, "--habit-mode", "lite", "--process-name", "named-codex", "--cwd", str(ROOT))
        named_payload = json.loads(named.stdout or "{}")
        if named.returncode != 0 or named_payload.get("codex_process_name") != "named-codex":
            problems.append(f"habit runtime registration with process name failed: {named_payload}")

        parent = run_cli(*common, "register-process", "--role", "parent", "--display-name", "parent-codex", "--cwd", str(ROOT))
        child = run_cli(
            *common,
            "register-process",
            "--role",
            "worker",
            "--status",
            "running",
            "--display-name",
            "child-codex",
            "--parent-process-id",
            parent["process_id"],
            "--cwd",
            str(ROOT),
        )
        other = run_cli(*common, "register-process", "--role", "worker", "--status", "idle", "--display-name", "other-codex", "--cwd", str(ROOT))
        by_status = run_cli(*common, "list-processes", "--status", "running")["processes"]
        if [item["process_id"] for item in by_status] != [child["process_id"]]:
            problems.append(f"status filter returned wrong processes: {by_status}")
        by_parent = run_cli(*common, "list-processes", "--parent-process-id", parent["process_id"])["processes"]
        if [item["process_id"] for item in by_parent] != [child["process_id"]]:
            problems.append(f"parent filter returned wrong processes: {by_parent}")
        root_processes = run_cli(*common, "list-processes", "--parent-process-id", "__root__")["processes"]
        root_ids = {item["process_id"] for item in root_processes}
        if child["process_id"] in root_ids or not {parent["process_id"], other["process_id"]}.issubset(root_ids):
            problems.append(f"root parent filter returned wrong processes: {root_processes}")

        stale = run_cli(*common, "register-process", "--role", "worker", "--status", "completed", "--display-name", "old-completed", "--cwd", str(ROOT))
        fresh = run_cli(*common, "register-process", "--role", "worker", "--status", "completed", "--display-name", "fresh-completed", "--cwd", str(ROOT))
        active = run_cli(*common, "register-process", "--role", "worker", "--status", "running", "--display-name", "active-running", "--cwd", str(ROOT))
        stale_id = stale["process_id"]
        fresh_id = fresh["process_id"]
        active_id = active["process_id"]
        old_at = (datetime.now(timezone.utc) - timedelta(hours=2)).replace(microsecond=0).isoformat()
        now_at = runtime_db.now_iso()
        with closing(sqlite3.connect(database)) as conn:
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("UPDATE codex_processes SET updated_at=?, last_seen_at=? WHERE process_id=?", (old_at, old_at, stale_id))
            conn.execute("UPDATE codex_processes SET updated_at=?, last_seen_at=? WHERE process_id=?", (now_at, now_at, fresh_id))
            conn.execute("UPDATE codex_processes SET updated_at=?, last_seen_at=? WHERE process_id=?", (old_at, old_at, active_id))
            conn.execute(
                """
                INSERT INTO process_env_snapshots(
                    snapshot_id, process_id, task_context_root, implementation_root, context_root, artifact_root,
                    knowledge_root, codex_home, platform, python_version, node_version, git_branch, git_head,
                    env_redacted_json, root_sources_json, root_scopes_json, created_at
                )
                VALUES ('env-old', ?, ?, ?, '', '', '', '', 'test', '3', '', '', '', '{}', '{}', '{}', ?)
                """,
                (stale_id, str(root), str(ROOT), old_at),
            )
            conn.execute(
                """
                INSERT INTO habit_runs(
                    habit_run_id, process_id, mode, status, agent_floor, spawned_agent_count,
                    agent_spawn_status, current_run_agent_ids_json, stale_managed_agent_ids_json,
                    remaining_current_run_agent_ids_json, cleanup_blockers_json, started_at, created_at, updated_at
                )
                VALUES ('habit-old', ?, 'lite', 'completed', 3, 1, 'partial', '[]', '[]', '[]', '[]', ?, ?, ?)
                """,
                (stale_id, old_at, old_at, old_at),
            )
            conn.execute(
                """
                INSERT INTO habit_agents(habit_agent_id, habit_run_id, process_id, role, status, evidence_json, created_at, updated_at)
                VALUES ('agent-old', 'habit-old', ?, 'agent', 'completed', '{}', ?, ?)
                """,
                (stale_id, old_at, old_at),
            )
            conn.execute(
                """
                INSERT INTO task_queue(
                    queue_id, title, description, priority, source, source_rank, created_by_process_id,
                    target_process_id, status, reserved_by_process_id, completed_at, allowed_paths_json,
                    no_touch_paths_json, acceptance_json, payload_json, created_at, updated_at
                )
                VALUES ('queue-old', 'old', 'old', 1, 'test', 10, ?, ?, 'done', ?, ?, '[]', '[]', '[]', '{}', ?, ?)
                """,
                (stale_id, stale_id, stale_id, old_at, old_at, old_at),
            )
            conn.execute(
                "INSERT INTO task_leases(lease_id, queue_id, process_id, lease_status, acquired_at, created_at, updated_at) VALUES ('lease-old', 'queue-old', ?, 'released', ?, ?, ?)",
                (stale_id, old_at, old_at, old_at),
            )
            conn.execute(
                "INSERT INTO task_progress_events(progress_id, process_id, queue_id, habit_run_id, task_progress, current_progress, details_json, created_at) VALUES ('progress-old', ?, 'queue-old', 'habit-old', 'done', 'done', '{}', ?)",
                (stale_id, old_at),
            )
            conn.execute(
                """
                INSERT INTO task_results(
                    result_id, queue_id, process_id, outcome, title, summary, completion_decision,
                    verification_status, context_links_json, artifact_links_json, evidence_json, metrics_json,
                    created_at, completed_at
                )
                VALUES ('result-old', 'queue-old', ?, 'done', 'old', 'old', 'completed', 'pass', '{}', '{}', '{}', '{}', ?, ?)
                """,
                (stale_id, old_at, old_at),
            )
            conn.execute(
                "INSERT INTO process_control_commands(command_id, target_process_id, command_type, status, created_by, acked_by_process_id, command_json, result_json, created_at, updated_at) VALUES ('cmd-old', ?, 'broadcast_note', 'done', 'test', ?, '{}', '{}', ?, ?)",
                (stale_id, stale_id, old_at, old_at),
            )
            conn.execute(
                "INSERT INTO runtime_events(event_type, process_id, queue_id, body_json, created_at) VALUES ('event-old', ?, 'queue-old', '{}', ?)",
                (stale_id, old_at),
            )
            conn.commit()
        cleanup = runtime_db.cleanup_completed_processes(task_context_root=str(root), older_than_seconds=3600)
        if cleanup.get("deleted_process_count") != 1 or cleanup.get("deleted_queue_count") != 1:
            problems.append(f"cleanup did not delete exactly one stale completed process and queue: {cleanup}")
        with closing(sqlite3.connect(database)) as conn:
            conn.execute("PRAGMA foreign_keys=ON")
            for table, where, params in (
                ("codex_processes", "process_id=?", (stale_id,)),
                ("process_env_snapshots", "process_id=?", (stale_id,)),
                ("habit_runs", "process_id=?", (stale_id,)),
                ("habit_agents", "process_id=?", (stale_id,)),
                ("task_queue", "queue_id='queue-old'", ()),
                ("task_leases", "process_id=?", (stale_id,)),
                ("task_progress_events", "process_id=?", (stale_id,)),
                ("task_results", "process_id=?", (stale_id,)),
                ("process_control_commands", "target_process_id=?", (stale_id,)),
                ("runtime_events", "process_id=?", (stale_id,)),
            ):
                if count(conn, table, where, tuple(params)) != 0:
                    problems.append(f"cleanup left stale rows in {table}")
            for process_id, label in ((fresh_id, "fresh completed"), (active_id, "active running")):
                if count(conn, "codex_processes", "process_id=?", (process_id,)) != 1:
                    problems.append(f"cleanup removed {label} process")
            fk_problems = conn.execute("PRAGMA foreign_key_check").fetchall()
            if fk_problems:
                problems.append(f"foreign_key_check failed after cleanup: {fk_problems}")

    status = "PASS" if not problems else "FAIL"
    print(json.dumps({"status": status, "problems": problems}, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
