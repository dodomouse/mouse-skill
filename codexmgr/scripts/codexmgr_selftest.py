#!/usr/bin/env python3
"""Top-level codexmgr smoke selftest."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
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
    payload = json.loads(completed.stdout or "{}")
    if completed.returncode != 0:
        raise AssertionError(f"command failed: {args}\nstdout={completed.stdout}\nstderr={completed.stderr}")
    return payload


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="codexmgr-selftest-") as raw:
        root = Path(raw) / "runtime-root"
        init = run_cli("--task-context-root", str(root), "init-db")
        process = run_cli(
            "--task-context-root",
            str(root),
            "register-process",
            "--role",
            "worker",
            "--wizard-enabled",
            "1",
            "--habit-enabled",
            "1",
            "--habit-mode",
            "lite",
            "--display-name",
            "selftest-codex",
            "--cwd",
            str(ROOT),
        )
        task = run_cli(
            "--task-context-root",
            str(root),
            "append-task",
            "--description",
            "verify codexmgr queue",
            "--priority",
            "80",
        )
        reserve = run_cli(
            "--task-context-root",
            str(root),
            "reserve-next",
            "--process-id",
            process["process_id"],
            "--role",
            "worker",
            "--run-id",
            "run-selftest",
        )
        if reserve["task_queue_gate"]["status"] != "next_available":
            raise AssertionError(f"unexpected reserve status: {reserve}")
        run_cli(
            "--task-context-root",
            str(root),
            "mark-running",
            "--process-id",
            process["process_id"],
            "--queue-id",
            task["queue_id"],
            "--run-id",
            "run-selftest",
        )
        run_cli(
            "--task-context-root",
            str(root),
            "write-progress",
            "--process-id",
            process["process_id"],
            "--queue-id",
            task["queue_id"],
            "--task-progress",
            "60%: smoke",
            "--current-progress",
            "writing result",
            "--progress-percent",
            "60",
        )
        result = run_cli(
            "--task-context-root",
            str(root),
            "write-result",
            "--process-id",
            process["process_id"],
            "--queue-id",
            task["queue_id"],
            "--outcome",
            "done",
            "--summary",
            "codexmgr smoke selftest finished",
            "--verification-status",
            "pass",
            "--completion-decision",
            "completed",
        )
        listed = run_cli("--task-context-root", str(root), "list-results")
        if not listed["results"] or listed["results"][0]["result_id"] != result["result_id"]:
            raise AssertionError(f"result not listed: {listed}")
        print(
            json.dumps(
                {
                    "status": "PASS",
                    "database": init["database"],
                    "process_id": process["process_id"],
                    "queue_id": task["queue_id"],
                    "result_id": result["result_id"],
                },
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
