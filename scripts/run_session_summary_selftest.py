#!/usr/bin/env python3
"""Selftest for deterministic Supervisor session summary helpers."""

from __future__ import annotations

import importlib.util
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
MODULE_PATH = ROOT / "wuyong-task-wizard" / "supervisor" / "session_summary.py"


def load_module():
    spec = importlib.util.spec_from_file_location("session_summary", MODULE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("could not load session_summary")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def task(task_id: str, status: str, depends_on: list[str] | None = None) -> dict[str, object]:
    return {
        "task_id": task_id,
        "title": task_id,
        "role": "implementation",
        "status": status,
        "priority": 1,
        "metadata": {"depends_on": depends_on or []},
    }


def main() -> int:
    summary = load_module()
    problems: list[str] = []
    done_snapshot = {"tasks": [task("T001", "done")], "evidence": [{"kind": "worker-output"}], "sessions": []}
    if summary.final_status_from(done_snapshot, [{"status": "pass"}]) != "success":
        problems.append("done + validation pass + evidence should be success")
    if summary.final_status_from({"tasks": [task("T001", "done")], "evidence": []}, [{"status": "pass"}]) != "incomplete":
        problems.append("done without evidence should be incomplete")
    if summary.final_status_from({"tasks": [task("T001", "waiting_worker_result")]}, []) != "waiting_worker_result":
        problems.append("waiting task should produce waiting_worker_result")
    if summary.final_status_from({"tasks": [task("T001", "blocked")]}, []) != "blocked":
        problems.append("blocked task should produce blocked")
    ready_snapshot = {
        "tasks": [
            task("T001", "done"),
            task("T002", "pending", ["T001"]),
            task("T003", "pending", ["T999"]),
        ]
    }
    ready = summary.ready_tasks_from(ready_snapshot)
    if [item["task_id"] for item in ready] != ["T002"]:
        problems.append(f"ready tasks mismatch: {ready}")
    counts = summary.task_counts(ready_snapshot)
    if counts["done_count"] != 1 or counts["pending_count"] != 2:
        problems.append(f"task counts mismatch: {counts}")
    status = "PASS" if not problems else "FAIL"
    print(f"{status} session summary selftest")
    print("problems:")
    print("\n".join(f"- {item}" for item in problems) if problems else "(none)")
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
