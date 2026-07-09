#!/usr/bin/env python3
"""Selftest codexmgr control command metadata lifecycle."""

from __future__ import annotations

import json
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


def run_cli_fail(*args: str) -> dict:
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
    if completed.returncode == 0:
        raise AssertionError(f"command unexpectedly succeeded: {args}\nstdout={completed.stdout}")
    return data


def main() -> int:
    problems: list[str] = []
    with tempfile.TemporaryDirectory(prefix="codexmgr-command-") as raw:
        root = Path(raw) / "root"
        common = ["--task-context-root", str(root)]
        run_cli(*common, "init-db")
        worker = run_cli(*common, "register-process", "--role", "worker", "--cwd", str(ROOT))
        reviewer = run_cli(*common, "register-process", "--role", "reviewer", "--cwd", str(ROOT))

        for command_type in ("shell", "git", "tmux", "browser", "write_file", "test", "commit", "push", "run_test"):
            failed = run_cli_fail(*common, "add-command", "--command-type", command_type)
            if failed.get("status") != "FAIL":
                problems.append(f"forbidden command_type did not fail: {command_type}")

        reviewer_command = run_cli(*common, "add-command", "--command-type", "request_status", "--target-role", "reviewer")
        worker_poll = run_cli(*common, "poll-command", "--process-id", worker["process_id"], "--role", "worker")
        if worker_poll.get("command"):
            problems.append("worker saw reviewer-targeted command")
        reviewer_poll = run_cli(*common, "poll-command", "--process-id", reviewer["process_id"], "--role", "reviewer")
        if reviewer_poll.get("command", {}).get("command_id") != reviewer_command["command_id"]:
            problems.append("reviewer did not see reviewer-targeted command")
        wrong_ack = run_cli_fail(*common, "ack-command", "--process-id", worker["process_id"], "--command-id", reviewer_command["command_id"])
        if wrong_ack.get("status") != "FAIL":
            problems.append("wrong process was allowed to ack reviewer command")
        acked = run_cli(*common, "ack-command", "--process-id", reviewer["process_id"], "--command-id", reviewer_command["command_id"])
        if acked.get("command_status") != "acked":
            problems.append("ack did not mark command acked")
        wrong_complete = run_cli_fail(*common, "complete-command", "--process-id", worker["process_id"], "--command-id", reviewer_command["command_id"], "--result-json", "{}")
        if wrong_complete.get("status") != "FAIL":
            problems.append("wrong process was allowed to complete command")
        completed = run_cli(*common, "complete-command", "--process-id", reviewer["process_id"], "--command-id", reviewer_command["command_id"], "--result-json", '{"ok": true}')
        if completed.get("command_status") != "done":
            problems.append("complete did not mark command done")
        after_done = run_cli(*common, "poll-command", "--process-id", reviewer["process_id"], "--role", "reviewer")
        if after_done.get("command"):
            problems.append("done command was still returned by poll")

        broadcast = run_cli(*common, "add-command", "--command-type", "broadcast_note", "--command-json", '{"message":"metadata only; do not execute shell/git/tmux/browser"}')
        worker_broadcast = run_cli(*common, "poll-command", "--process-id", worker["process_id"], "--role", "worker")
        if worker_broadcast.get("command", {}).get("command_id") != broadcast["command_id"]:
            problems.append("worker did not see safe broadcast_note")
        failed_broadcast = run_cli(*common, "fail-command", "--process-id", worker["process_id"], "--command-id", broadcast["command_id"], "--result-json", '{"error":"not actionable"}')
        if failed_broadcast.get("command_status") != "blocked":
            problems.append("fail-command did not mark command blocked")
    status = "PASS" if not problems else "FAIL"
    print(json.dumps({"status": status, "problems": problems}, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
