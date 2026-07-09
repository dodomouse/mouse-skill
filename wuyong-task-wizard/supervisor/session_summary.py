"""Deterministic session summary helpers shared by supervisor surfaces."""

from __future__ import annotations

from collections import Counter
from typing import Any


DONE = "done"
PENDING = "pending"
RUNNING = "running"
BLOCKED = "blocked"
WAITING = "waiting_worker_result"
FAILED_RECOVERABLE = "failed_recoverable"
FAILED_FINAL = "failed_final"


def _tasks(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    return [task for task in snapshot.get("tasks", []) if isinstance(task, dict)]


def task_counts(snapshot: dict[str, Any]) -> dict[str, int]:
    tasks = _tasks(snapshot)
    counts = Counter(str(task.get("status") or "") for task in tasks)
    return {
        "task_count": len(tasks),
        "done_count": counts.get(DONE, 0),
        "blocked_count": counts.get(BLOCKED, 0),
        "waiting_count": counts.get(WAITING, 0),
        "pending_count": counts.get(PENDING, 0),
        "running_count": counts.get(RUNNING, 0),
        "failed_recoverable_count": counts.get(FAILED_RECOVERABLE, 0),
        "failed_final_count": counts.get(FAILED_FINAL, 0),
    }


def completion_percent(snapshot: dict[str, Any], final: bool = False) -> int:
    counts = task_counts(snapshot)
    task_count = counts["task_count"]
    if not task_count:
        return 0
    percent = int(counts["done_count"] * 100 / task_count)
    if not final and percent >= 100:
        return 99
    return percent


def session_status(snapshot: dict[str, Any]) -> str:
    sessions = [item for item in snapshot.get("sessions", []) if isinstance(item, dict)]
    if sessions and sessions[-1].get("status"):
        return str(sessions[-1]["status"])
    return final_status_from(snapshot, [])


def final_status_from(snapshot: dict[str, Any], validation_commands: list[dict[str, Any]]) -> str:
    tasks = _tasks(snapshot)
    statuses = {str(task.get("status") or "") for task in tasks}
    if tasks and statuses == {DONE}:
        if validation_commands and all(item.get("status") == "pass" for item in validation_commands) and snapshot.get("evidence"):
            return "success"
        return "incomplete"
    if WAITING in statuses:
        return WAITING
    if BLOCKED in statuses:
        return BLOCKED
    if FAILED_FINAL in statuses:
        return FAILED_FINAL
    if FAILED_RECOVERABLE in statuses:
        return FAILED_RECOVERABLE
    return "incomplete"


def ready_tasks_from(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    tasks = _tasks(snapshot)
    done = {str(task.get("task_id")) for task in tasks if task.get("status") == DONE}
    ready: list[dict[str, Any]] = []
    for task in tasks:
        if task.get("status") != PENDING:
            continue
        metadata = task.get("metadata") or {}
        depends_on = metadata.get("depends_on") or []
        if isinstance(depends_on, str):
            depends_on = [depends_on] if depends_on else []
        deps = [str(item) for item in depends_on]
        if any(dep not in done for dep in deps):
            continue
        ready.append(
            {
                "task_id": task.get("task_id"),
                "title": task.get("title"),
                "role": task.get("role"),
                "status": task.get("status"),
                "priority": task.get("priority"),
                "depends_on": deps,
                "wave": metadata.get("wave"),
                "ready_reason": "dependencies_done" if deps else "no_dependencies",
            }
        )
    return ready
