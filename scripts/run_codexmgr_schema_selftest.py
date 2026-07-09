#!/usr/bin/env python3
"""Selftest codexmgr SQLite schema and pragmas."""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
CLIENT = ROOT / "codexmgr" / "scripts" / "codexmgr_client.py"
BACKEND = ROOT / "codexmgr" / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from codexmgr.db import connection  # noqa: E402
REQUIRED_TABLES = {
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


def run_cli(*args: str, env_overrides: dict[str, str | None] | None = None) -> dict:
    env = os.environ.copy()
    for name, value in (env_overrides or {}).items():
        if value is None:
            env.pop(name, None)
        else:
            env[name] = str(value)
    completed = subprocess.run(
        [sys.executable, str(CLIENT), *args],
        cwd=ROOT,
        env=env,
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


def main() -> int:
    problems: list[str] = []
    with tempfile.TemporaryDirectory(prefix="codexmgr-schema-") as raw:
        tmpdir = Path(raw)
        shared_home = tmpdir / "home"
        shared_default = run_cli(
            "init-db",
            env_overrides={
                "WUYONG_TASK_CONTEXT_ROOT": None,
                "TASK_CONTEXT_ROOT": None,
                "CODEX_HOME": str(tmpdir / "profile-codex-home"),
                "HOME": str(shared_home),
                "USERPROFILE": str(shared_home),
            },
        )
        if shared_default["task_context_root"] != str(shared_home / ".wuyong" / "task-context"):
            problems.append(f"shared default root mismatch: {shared_default['task_context_root']}")

        priority_parent = tmpdir / "wuyong-parent"
        lower_priority_parent = tmpdir / "task-parent"
        priority = run_cli(
            "init-db",
            env_overrides={
                "WUYONG_TASK_CONTEXT_ROOT": str(priority_parent),
                "TASK_CONTEXT_ROOT": str(lower_priority_parent),
            },
        )
        if priority["task_context_root"] != str(priority_parent / "wuyong-context-task"):
            problems.append(f"WUYONG_TASK_CONTEXT_ROOT priority mismatch: {priority['task_context_root']}")
        if (lower_priority_parent / "wuyong-context-task" / "codexmgr" / "codexmgr.sqlite3").exists():
            problems.append("TASK_CONTEXT_ROOT was used despite WUYONG_TASK_CONTEXT_ROOT being set")

        direct_root = tmpdir / "task-context"
        direct = run_cli("--task-context-root", str(direct_root), "init-db")
        if direct["task_context_root"] != str(direct_root):
            problems.append(f"task-context dirname must be treated as root: {direct['task_context_root']}")

        root = tmpdir / "task-context-parent"
        result = run_cli("--task-context-root", str(root), "init-db")
        if result["task_context_root"] != str(root / "wuyong-context-task"):
            problems.append(f"explicit parent root normalization mismatch: {result['task_context_root']}")
        database = Path(result["database"])
        raw_conn = sqlite3.connect(database)
        try:
            tables = {row[0] for row in raw_conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        finally:
            raw_conn.close()
        with connection(database, init=False) as conn:
            missing = sorted(REQUIRED_TABLES - tables)
            if missing:
                problems.append(f"missing tables: {missing}")
            journal = str(conn.execute("PRAGMA journal_mode").fetchone()[0]).lower()
            busy_timeout = int(conn.execute("PRAGMA busy_timeout").fetchone()[0])
            schema_meta = conn.execute("SELECT value FROM schema_meta WHERE key='schema_version'").fetchone()
            if journal != "wal":
                problems.append(f"journal_mode={journal}")
            if busy_timeout != 30000:
                problems.append(f"busy_timeout={busy_timeout}")
            if schema_meta is None:
                problems.append("schema_meta schema_version missing")
    status = "PASS" if not problems else "FAIL"
    print(json.dumps({"status": status, "problems": problems}, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
