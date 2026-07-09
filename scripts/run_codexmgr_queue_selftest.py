#!/usr/bin/env python3
"""Selftest codexmgr queue reservation ownership and results."""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
CLIENT = ROOT / "codexmgr" / "scripts" / "codexmgr_client.py"
BACKEND = ROOT / "codexmgr" / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from codexmgr.services import runtime_db  # noqa: E402
from codexmgr.services.safety import SafetyError, scan_metadata  # noqa: E402


def run_cli(*args: str, env: dict[str, str] | None = None) -> dict:
    completed = subprocess.run(
        [sys.executable, str(CLIENT), *args],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
        env=env,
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


def process_by_id(root_args: list[str], process_id: str) -> dict:
    return next(item for item in run_cli(*root_args, "list-processes")["processes"] if item["process_id"] == process_id)


def expect_safety_error(problems: list[str], label: str, value: object) -> None:
    try:
        scan_metadata(value)
        problems.append(f"secret metadata was accepted: {label}")
    except SafetyError:
        pass


def main() -> int:
    problems: list[str] = []
    with tempfile.TemporaryDirectory(prefix="codexmgr-queue-") as raw:
        root = Path(raw) / "root"
        common = ["--task-context-root", str(root)]
        database = Path(run_cli(*common, "init-db")["database"])
        try:
            scan_metadata(
                {
                    "metrics": {
                        "token_savings": 10,
                        "estimated_tokens": 20,
                        "token_budget": 30,
                        "tokens_used": 40,
                        "estimated_input_tokens": 50,
                        "inputToken": 60,
                        "outputToken": 70,
                        "promptToken": 80,
                        "completionToken": 90,
                        "cachedInputToken": 100,
                    }
                }
            )
        except SafetyError as exc:
            problems.append(f"token metric metadata was rejected: {exc}")
        for label, value in (
            ("access_token", {"access_token": "not-a-real-token"}),
            ("refresh_token", {"refresh_token": "not-a-real-token"}),
            ("secret_token", {"secret_token": "not-a-real-token"}),
            ("bare-token", {"token": "not-a-real-token"}),
            ("ambiguous-input-token", {"inputToken": "not-a-real-token"}),
            ("private_key", {"private_key": "not-a-real-key"}),
            ("sk-value", {"note": "sk-abcdefghijklmnop"}),
            ("ghp-value", {"note": "ghp_abcdefghijklmnop"}),
        ):
            expect_safety_error(problems, label, value)

        no_git_env = os.environ.copy()
        no_git_env["PATH"] = ""
        no_git = run_cli(*common, "register-process", "--role", "worker", "--cwd", str(ROOT), env=no_git_env)
        lite = run_cli(*common, "register-process", "--role", "worker", "--habit-enabled", "1", "--habit-mode", "lite", "--display-name", "lite-main", "--cwd", str(ROOT))
        full = run_cli(*common, "register-process", "--role", "worker", "--habit-enabled", "1", "--habit-mode", "full", "--display-name", "full-main", "--cwd", str(ROOT))
        reviewer = run_cli(*common, "register-process", "--role", "reviewer", "--cwd", str(ROOT))

        target_task = run_cli(
            *common,
            "append-task",
            "--title",
            "target",
            "--description",
            "target task",
            "--priority",
            "1",
            "--target-process-id",
            lite["process_id"],
        )
        global_task = run_cli(*common, "append-task", "--title", "global-high", "--description", "global task", "--priority", "100")
        reserved = run_cli(*common, "reserve-next", "--process-id", lite["process_id"], "--role", "worker", "--run-id", "run-lite")
        if reserved["task_queue_gate"]["next_queue_id"] != target_task["queue_id"]:
            problems.append("target_process_id task was not reserved before global")
        active = run_cli(*common, "reserve-next", "--process-id", lite["process_id"], "--role", "worker", "--run-id", "run-lite-2")
        if active["task_queue_gate"]["status"] != "blocked" or active["task_queue_gate"]["reason"] != "active-reservation":
            problems.append("second reserve did not return blocked active-reservation")
        failed_mark = run_cli_fail(*common, "mark-running", "--process-id", full["process_id"], "--queue-id", target_task["queue_id"], "--run-id", "run-wrong")
        if failed_mark.get("status") != "FAIL":
            problems.append("wrong process mark-running did not fail")
        failed_result = run_cli_fail(
            *common,
            "write-result",
            "--process-id",
            full["process_id"],
            "--queue-id",
            target_task["queue_id"],
            "--outcome",
            "done",
            "--title",
            "wrong",
            "--summary",
            "wrong",
            "--verification-status",
            "pass",
            "--completion-decision",
            "completed",
        )
        if failed_result.get("status") != "FAIL":
            problems.append("wrong process write-result did not fail")

        run_cli(*common, "mark-running", "--process-id", lite["process_id"], "--queue-id", target_task["queue_id"], "--run-id", "run-lite")
        run_cli(
            *common,
            "write-progress",
            "--process-id",
            lite["process_id"],
            "--queue-id",
            target_task["queue_id"],
            "--task-progress",
            "99%: not complete",
            "--current-progress",
            "waiting for result",
            "--progress-percent",
            "100",
        )
        result = run_cli(
            *common,
            "write-result",
            "--process-id",
            lite["process_id"],
            "--queue-id",
            target_task["queue_id"],
            "--outcome",
            "done",
            "--title",
            "target result",
            "--summary",
            "target completed",
            "--verification-status",
            "pass",
            "--completion-decision",
            "completed",
            "--metrics-json",
            '{"token_savings": 10, "estimated_tokens": 20, "tokens_used": 30}',
        )
        if result.get("queue_status") != "done":
            problems.append("done outcome did not mark queue done")
        cleared = process_by_id(common, lite["process_id"])
        if cleared.get("current_queue_id") or cleared.get("current_task_no") or cleared.get("current_run_id"):
            problems.append("process current task fields were not cleared after result")
        patch_done_task = run_cli(*common, "append-task", "--title", "patch-done", "--description", "patch done must not bypass result")
        try:
            runtime_db.patch_task(patch_done_task["queue_id"], {"status": "done"}, task_context_root=str(root))
            problems.append("patch_task accepted status=done without write_result")
        except ValueError:
            patched_after_reject = runtime_db.get_task(patch_done_task["queue_id"], task_context_root=str(root))["task"]
            if patched_after_reject.get("status") != "queued":
                problems.append("rejected status=done patch still changed task status")
            if patched_after_reject.get("result_id") or patched_after_reject.get("completed_at"):
                problems.append("rejected status=done patch wrote completion metadata")
        runtime_db.cancel_task(patch_done_task["queue_id"], task_context_root=str(root), reason="selftest-cleanup")
        run_cli(*common, "reserve-next", "--process-id", full["process_id"], "--role", "worker", "--run-id", "run-global")
        run_cli(*common, "write-result", "--process-id", full["process_id"], "--queue-id", global_task["queue_id"], "--outcome", "done", "--title", "global", "--summary", "global done", "--verification-status", "pass", "--completion-decision", "completed")

        cli_task = run_cli(*common, "append-task", "--title", "cli", "--description", "cli source", "--priority", "1", "--source", "cli")
        codexmgr_task = run_cli(*common, "append-task", "--title", "codexmgr", "--description", "codexmgr source", "--priority", "100", "--source", "codexmgr")
        reserved2 = run_cli(*common, "reserve-next", "--process-id", no_git["process_id"], "--role", "worker", "--run-id", "run-source")
        if reserved2["task_queue_gate"]["next_queue_id"] != cli_task["queue_id"]:
            problems.append("source_rank ordering did not prefer cli before codexmgr")
        run_cli(*common, "write-result", "--process-id", no_git["process_id"], "--queue-id", cli_task["queue_id"], "--outcome", "cancelled", "--title", "cancel", "--summary", "cancelled", "--verification-status", "not_run", "--completion-decision", "blocked")
        run_cli(*common, "reserve-next", "--process-id", no_git["process_id"], "--role", "worker", "--run-id", "run-codexmgr")
        run_cli(*common, "write-result", "--process-id", no_git["process_id"], "--queue-id", codexmgr_task["queue_id"], "--outcome", "cancelled", "--title", "cancel", "--summary", "cancelled", "--verification-status", "not_run", "--completion-decision", "blocked")

        full_only = run_cli(*common, "append-task", "--title", "full-only", "--description", "full only", "--target-habit-mode", "full", "--priority", "90")
        lite_only = run_cli(*common, "append-task", "--title", "lite-only", "--description", "lite only", "--target-habit-mode", "lite", "--priority", "80")
        lite2 = run_cli(*common, "register-process", "--role", "worker", "--habit-enabled", "1", "--habit-mode", "lite", "--display-name", "lite-secondary", "--cwd", str(ROOT))
        full2 = run_cli(*common, "register-process", "--role", "worker", "--habit-enabled", "1", "--habit-mode", "full", "--display-name", "full-secondary", "--cwd", str(ROOT))
        lite_reserve = run_cli(*common, "reserve-next", "--process-id", lite2["process_id"], "--role", "worker", "--run-id", "run-lite-mode")
        full_reserve = run_cli(*common, "reserve-next", "--process-id", full2["process_id"], "--role", "worker", "--run-id", "run-full-mode")
        if lite_reserve["task_queue_gate"]["next_queue_id"] != lite_only["queue_id"]:
            problems.append("lite process reserved a non-lite habit task")
        if full_reserve["task_queue_gate"]["next_queue_id"] != full_only["queue_id"]:
            problems.append("full process reserved a non-full habit task")

        reviewer_task = run_cli(*common, "append-task", "--title", "reviewer", "--description", "reviewer only", "--target-role", "reviewer")
        reviewer_reserve = run_cli(*common, "reserve-next", "--process-id", reviewer["process_id"], "--role", "reviewer", "--run-id", "run-reviewer")
        if reviewer_reserve["task_queue_gate"]["next_queue_id"] != reviewer_task["queue_id"]:
            problems.append("target_role reviewer task was not reserved by reviewer")

        for outcome, verification, decision in (
            ("failed", "partial", "blocked"),
            ("partial", "partial", "partial"),
            ("unverified", "not_run", "unverified"),
        ):
            proc = run_cli(*common, "register-process", "--role", "worker", "--cwd", str(ROOT))
            task = run_cli(*common, "append-task", "--title", outcome, "--description", outcome)
            run_cli(*common, "reserve-next", "--process-id", proc["process_id"], "--role", "worker", "--run-id", f"run-{outcome}")
            run_cli(*common, "write-result", "--process-id", proc["process_id"], "--queue-id", task["queue_id"], "--outcome", outcome, "--title", outcome, "--summary", outcome, "--verification-status", verification, "--completion-decision", decision)
            progress = process_by_id(common, proc["process_id"]).get("progress_percent")
            if progress == 100:
                problems.append(f"{outcome} outcome wrote progress_percent=100")

        requeue_proc = run_cli(*common, "register-process", "--role", "worker", "--cwd", str(ROOT))
        requeue_task = run_cli(*common, "append-task", "--title", "requeue", "--description", "requeue clears current result")
        run_cli(*common, "reserve-next", "--process-id", requeue_proc["process_id"], "--role", "worker", "--run-id", "run-requeue")
        partial_result = run_cli(
            *common,
            "write-result",
            "--process-id",
            requeue_proc["process_id"],
            "--queue-id",
            requeue_task["queue_id"],
            "--outcome",
            "partial",
            "--title",
            "partial",
            "--summary",
            "needs requeue",
            "--verification-status",
            "partial",
            "--completion-decision",
            "partial",
        )
        requeued = runtime_db.requeue_task(task_context_root=str(root), queue_id=requeue_task["queue_id"])
        task_after_requeue = requeued["task"]
        if task_after_requeue.get("status") != "queued":
            problems.append("requeue did not return task to queued")
        if task_after_requeue.get("run_id") or task_after_requeue.get("result_id"):
            problems.append("requeue did not clear run_id/result_id")
        process_after_requeue = process_by_id(common, requeue_proc["process_id"])
        if process_after_requeue.get("status") in {"waiting", "running"}:
            problems.append("requeue left original process in waiting/running status")
        if process_after_requeue.get("current_queue_id") or process_after_requeue.get("current_run_id"):
            problems.append("requeue did not clear original process current task fields")
        if process_after_requeue.get("current_progress") != "task requeued":
            problems.append("requeue did not clear original process progress text")
        try:
            runtime_db.get_task_result(requeue_task["queue_id"], task_context_root=str(root))
            problems.append("requeued task still returned old current result")
        except ValueError:
            pass
        historical_results = runtime_db.list_results(task_context_root=str(root))["results"]
        historical = next((item for item in historical_results if item["result_id"] == partial_result["result_id"]), None)
        if historical is None:
            problems.append("requeue removed historical task result")
        elif historical.get("queue_id"):
            problems.append("requeue did not detach historical result from current queue_id")
        runtime_db.cancel_task(requeue_task["queue_id"], task_context_root=str(root), reason="selftest-cleanup")

        expired_reserved_proc = run_cli(*common, "register-process", "--role", "worker", "--cwd", str(ROOT))
        expired_reserved_task = run_cli(*common, "append-task", "--title", "expired-reserved", "--description", "reserved lease expires")
        run_cli(*common, "reserve-next", "--process-id", expired_reserved_proc["process_id"], "--role", "worker", "--run-id", "run-expired-reserved")
        past = (datetime.now(timezone.utc) - timedelta(seconds=5)).replace(microsecond=0).isoformat()
        conn = sqlite3.connect(database)
        try:
            conn.execute("UPDATE task_leases SET expires_at=? WHERE queue_id=? AND lease_status='active'", (past, expired_reserved_task["queue_id"]))
            conn.execute("UPDATE task_queue SET lease_expires_at=? WHERE queue_id=?", (past, expired_reserved_task["queue_id"]))
            conn.commit()
        finally:
            conn.close()
        reclaimer = run_cli(*common, "register-process", "--role", "worker", "--cwd", str(ROOT))
        reclaimed = run_cli(*common, "reserve-next", "--process-id", reclaimer["process_id"], "--role", "worker", "--run-id", "run-reclaimed")
        if reclaimed["task_queue_gate"].get("next_queue_id") != expired_reserved_task["queue_id"]:
            problems.append("expired reserved task was not requeued and claimed")

        expired_running_proc = run_cli(*common, "register-process", "--role", "worker", "--cwd", str(ROOT))
        expired_running_task = run_cli(*common, "append-task", "--title", "expired-running", "--description", "running lease expires")
        run_cli(*common, "reserve-next", "--process-id", expired_running_proc["process_id"], "--role", "worker", "--run-id", "run-expired-running")
        run_cli(*common, "mark-running", "--process-id", expired_running_proc["process_id"], "--queue-id", expired_running_task["queue_id"], "--run-id", "run-expired-running")
        conn = sqlite3.connect(database)
        try:
            conn.execute("UPDATE task_leases SET expires_at=? WHERE queue_id=? AND lease_status='active'", (past, expired_running_task["queue_id"]))
            conn.execute("UPDATE task_queue SET lease_expires_at=? WHERE queue_id=?", (past, expired_running_task["queue_id"]))
            conn.commit()
        finally:
            conn.close()
        expired = runtime_db.expire_leases(task_context_root=str(root), now=datetime.now(timezone.utc))
        if expired.get("blocked_running_count") < 1:
            problems.append("expired running lease was not marked blocked/stale")
        expired_running_after = runtime_db.get_task(expired_running_task["queue_id"], task_context_root=str(root))["task"]
        if expired_running_after.get("status") != "blocked":
            problems.append(f"expired running task status was not blocked: {expired_running_after.get('status')}")
        if expired_running_after.get("result_id"):
            problems.append("expired running task claimed a result_id")
        run_cli(*common, "write-result", "--process-id", reclaimer["process_id"], "--queue-id", expired_reserved_task["queue_id"], "--outcome", "cancelled", "--title", "cleanup", "--summary", "cleanup", "--verification-status", "not_run", "--completion-decision", "blocked")

        optional_title_task = run_cli(*common, "append-task", "--description", "derived queue title\nbody")
        optional_title_loaded = runtime_db.get_task(optional_title_task["queue_id"], task_context_root=str(root))["task"]
        if optional_title_loaded.get("title") != "derived queue title":
            problems.append(f"append-task without title did not derive title: {optional_title_loaded}")
        optional_result_proc = run_cli(*common, "register-process", "--role", "worker", "--cwd", str(ROOT))
        optional_result = run_cli(
            *common,
            "write-result",
            "--process-id",
            optional_result_proc["process_id"],
            "--outcome",
            "cancelled",
            "--summary",
            "derived result title",
            "--verification-status",
            "not_run",
            "--completion-decision",
            "blocked",
        )
        optional_result_loaded = next(
            (item for item in runtime_db.list_results(task_context_root=str(root))["results"] if item["result_id"] == optional_result["result_id"]),
            None,
        )
        if optional_result_loaded is None or optional_result_loaded.get("title") != "derived result title":
            problems.append(f"write-result without title did not derive title: {optional_result_loaded}")

        conn = sqlite3.connect(database)
        try:
            git_snapshot = conn.execute(
                "SELECT git_branch, git_head FROM process_env_snapshots WHERE process_id=?",
                (no_git["process_id"],),
            ).fetchone()
        finally:
            conn.close()
        if git_snapshot != ("", ""):
            problems.append(f"default register-process captured git env: {git_snapshot}")
        if not run_cli(*common, "list-results")["results"]:
            problems.append("list-results returned no rows")
    status = "PASS" if not problems else "FAIL"
    print(json.dumps({"status": status, "problems": problems}, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
