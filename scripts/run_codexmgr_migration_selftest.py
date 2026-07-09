#!/usr/bin/env python3
"""Selftest codexmgr database migrations as the initialization source."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "codexmgr" / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from codexmgr.db import SCHEMA_VERSION, connection, migration_files, migration_key  # noqa: E402


CORE_TABLES = {
    "schema_meta",
    "codex_processes",
    "process_env_snapshots",
    "habit_runs",
    "habit_agents",
    "task_queue",
    "task_leases",
    "task_progress_events",
    "task_results",
    "process_control_commands",
    "runtime_events",
    "manager_settings",
}


def main() -> int:
    problems: list[str] = []
    filenames = [path.name for path in migration_files()]
    if not filenames:
        problems.append("no codexmgr migration files found")
    if filenames != sorted(filenames):
        problems.append(f"migration order is not stable filename order: {filenames}")

    with tempfile.TemporaryDirectory(prefix="codexmgr-migration-") as raw:
        database = Path(raw) / "codexmgr.sqlite3"
        with connection(database, init=True) as conn:
            tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            missing = sorted(CORE_TABLES - tables)
            if missing:
                problems.append(f"missing core tables after empty init: {missing}")

            indexes = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()}
            if "idx_task_leases_expiry" not in indexes:
                problems.append("migration init did not create idx_task_leases_expiry")

            journal = str(conn.execute("PRAGMA journal_mode").fetchone()[0]).lower()
            busy_timeout = int(conn.execute("PRAGMA busy_timeout").fetchone()[0])
            foreign_keys = int(conn.execute("PRAGMA foreign_keys").fetchone()[0])
            if journal != "wal":
                problems.append(f"journal_mode={journal}")
            if busy_timeout != 30000:
                problems.append(f"busy_timeout={busy_timeout}")
            if foreign_keys != 1:
                problems.append(f"foreign_keys={foreign_keys}")

            meta = {row["key"]: row["value"] for row in conn.execute("SELECT key, value FROM schema_meta").fetchall()}
            for key in ("schema_version", "version"):
                if meta.get(key) != SCHEMA_VERSION:
                    problems.append(f"schema_meta {key} mismatch: {meta.get(key)!r}")
            migration_keys = [migration_key(name) for name in filenames]
            missing_migrations = [key for key in migration_keys if key not in meta]
            if missing_migrations:
                problems.append(f"missing schema_meta migration records: {missing_migrations}")
            before_migration_records = [
                tuple(row)
                for row in conn.execute(
                    "SELECT key, value FROM schema_meta WHERE key LIKE 'migration:%' ORDER BY key"
                ).fetchall()
            ]

        with connection(database, init=True) as conn:
            after_migration_records = [
                tuple(row)
                for row in conn.execute(
                    "SELECT key, value FROM schema_meta WHERE key LIKE 'migration:%' ORDER BY key"
                ).fetchall()
            ]
            if after_migration_records != before_migration_records:
                problems.append("second init changed migration records")
            second_tables = {
                row[0]
                for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            if second_tables != tables:
                problems.append("second init changed table set")

    status = "PASS" if not problems else "FAIL"
    print(json.dumps({"status": status, "problems": problems}, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
