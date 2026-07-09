"""Recoverable task queue for Supervisor scheduling."""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

from .models import Runtime, Task, TaskStatus, utc_now_iso
from .store import SupervisorStore
from .task_graph import task_is_ready


def can_runtime_run_task(task: Task, runtime: Runtime) -> bool:
    if runtime.role in {"general", "worker"}:
        return True
    if task.role == runtime.role:
        return True
    return task.role in set(runtime.capabilities)


class TaskQueue:
    def __init__(self, jsonl_path: Path, store: SupervisorStore):
        self.jsonl_path = jsonl_path
        self.store = store
        self._tasks: dict[str, Task] = {}
        self._lock = threading.RLock()

    def add_task(self, task: Task) -> Task:
        with self._lock:
            self._tasks[task.task_id] = task
            self.store.create_task(task)
            self._append_event("add_task", task.to_dict())
            return task

    def completed_task_ids(self) -> set[str]:
        with self._lock:
            return {task.task_id for task in self._tasks.values() if task.status == TaskStatus.DONE}

    def ready_tasks(self, completed_task_ids: set[str], runtime: Runtime) -> list[Task]:
        with self._lock:
            return sorted(
                [
                    task
                    for task in self._tasks.values()
                    if task.status == TaskStatus.PENDING
                    and task_is_ready(task, completed_task_ids)
                    and can_runtime_run_task(task, runtime)
                ],
                key=lambda item: (item.priority, item.created_at, item.task_id),
            )

    def claim_next(self, runtime: Runtime, completed_task_ids: set[str] | None = None) -> Task | None:
        with self._lock:
            completed = completed_task_ids if completed_task_ids is not None else self.completed_task_ids()
            candidates = self.ready_tasks(completed, runtime)
            for task in candidates:
                if self.store.claim_task(task.task_id, runtime.runtime_id):
                    task.status = TaskStatus.CLAIMED
                    task.assigned_runtime_id = runtime.runtime_id
                    task.attempt += 1
                    task.updated_at = utc_now_iso()
                    self._append_event("claim_task", task.to_dict())
                    return task
        return None

    def mark_running(self, task_id: str, runtime_id: str) -> Task:
        return self._set_status(task_id, TaskStatus.RUNNING, assigned_runtime_id=runtime_id, event="mark_running")

    def mark_done(self, task_id: str) -> Task:
        with self._lock:
            task = self._require(task_id)
            task.status = TaskStatus.DONE
            task.assigned_runtime_id = None
            task.updated_at = utc_now_iso()
            self.store.complete_task(task.task_id)
            self._append_event("mark_done", task.to_dict())
            return task

    def mark_verifying(self, task_id: str) -> Task:
        return self._set_status(task_id, TaskStatus.VERIFYING, event="mark_verifying")

    def mark_blocked(self, task_id: str, reason: str, metadata_update: dict[str, Any] | None = None) -> Task:
        with self._lock:
            task = self._require(task_id)
            task.status = TaskStatus.BLOCKED
            task.assigned_runtime_id = None
            task.updated_at = utc_now_iso()
            task.metadata.setdefault("blockers", []).append({"reason": reason, "at": task.updated_at, "attempt": task.attempt})
            if metadata_update:
                task.metadata.update(metadata_update)
            self.store.update_task_status(
                task.task_id,
                TaskStatus.BLOCKED,
                assigned_runtime_id=None,
                metadata_update={"blockers": task.metadata["blockers"], **(metadata_update or {})},
            )
            self._append_event("mark_blocked", task.to_dict())
            return task

    def mark_waiting_worker_result(self, task_id: str, reason: str, metadata_update: dict[str, Any] | None = None) -> Task:
        with self._lock:
            task = self._require(task_id)
            task.status = TaskStatus.WAITING_WORKER_RESULT
            task.assigned_runtime_id = None
            task.updated_at = utc_now_iso()
            task.metadata.setdefault("waiting_worker", []).append({"reason": reason, "at": task.updated_at, "attempt": task.attempt})
            if metadata_update:
                task.metadata.update(metadata_update)
            self.store.update_task_status(
                task.task_id,
                TaskStatus.WAITING_WORKER_RESULT,
                assigned_runtime_id=None,
                metadata_update={"waiting_worker": task.metadata["waiting_worker"], **(metadata_update or {})},
            )
            self._append_event("mark_waiting_worker_result", task.to_dict())
            return task

    def mark_failed(self, task_id: str, recoverable: bool, reason: str) -> Task:
        with self._lock:
            task = self._require(task_id)
            if recoverable and task.attempt < task.max_attempts:
                next_status = TaskStatus.FAILED_RECOVERABLE
            else:
                next_status = TaskStatus.FAILED_FINAL
            task.status = next_status
            task.assigned_runtime_id = None
            task.updated_at = utc_now_iso()
            task.metadata.setdefault("failures", []).append({"reason": reason, "at": task.updated_at, "attempt": task.attempt})
            self.store.update_task_status(task.task_id, next_status, assigned_runtime_id=None, metadata_update={"failures": task.metadata["failures"]})
            self._append_event("mark_failed", task.to_dict())
            return task

    def requeue_recoverable(self, task_id: str, reason: str) -> Task:
        with self._lock:
            task = self._require(task_id)
            if task.status != TaskStatus.FAILED_RECOVERABLE:
                raise ValueError(f"task must be failed_recoverable before requeue: {task_id} is {task.status.value}")
            if task.attempt >= task.max_attempts:
                return self.mark_failed(task_id, recoverable=False, reason=reason)
            task.status = TaskStatus.PENDING
            task.assigned_runtime_id = None
            task.updated_at = utc_now_iso()
            task.metadata.setdefault("requeues", []).append({"reason": reason, "at": task.updated_at, "attempt": task.attempt})
            self.store.update_task_status(task.task_id, TaskStatus.PENDING, assigned_runtime_id=None, metadata_update={"requeues": task.metadata["requeues"]})
            self._append_event("requeue_recoverable", task.to_dict())
            return task

    def create_recovery_task(self, failed_task: Task, reason: str, max_recovery_depth: int = 2) -> Task | None:
        recovery_depth = int(failed_task.metadata.get("recovery_depth") or 0) + 1
        if recovery_depth > max_recovery_depth:
            self.mark_failed(failed_task.task_id, recoverable=False, reason=f"recovery depth capped: {reason}")
            return None
        recovery = Task(
            task_id=f"{failed_task.task_id}-recovery-{recovery_depth}",
            parent_task_id=failed_task.task_id,
            title=f"Recover {failed_task.title}",
            role=failed_task.role,
            status=TaskStatus.PENDING,
            priority=failed_task.priority + 10,
            allowed_paths=list(failed_task.allowed_paths),
            forbidden_paths=list(failed_task.forbidden_paths),
            context_refs=list(failed_task.context_refs),
            success_criteria=[f"Recover from failure: {reason}", *failed_task.success_criteria],
            assigned_runtime_id=None,
            created_at=utc_now_iso(),
            updated_at=utc_now_iso(),
            attempt=0,
            max_attempts=1,
            metadata={
                "recovery_for": failed_task.task_id,
                "root_task_id": failed_task.metadata.get("root_task_id") or failed_task.task_id,
                "recovery_depth": recovery_depth,
                "reason": reason,
                "synthetic": failed_task.metadata.get("synthetic", False),
            },
        )
        return self.add_task(recovery)

    def list_by_status(self, status: TaskStatus) -> list[Task]:
        with self._lock:
            return [task for task in self._tasks.values() if task.status == status]

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            tasks = [task.to_dict() for task in sorted(self._tasks.values(), key=lambda item: (item.priority, item.task_id))]
        counts: dict[str, int] = {status.value: 0 for status in TaskStatus}
        for task in tasks:
            counts[str(task["status"])] = counts.get(str(task["status"]), 0) + 1
        return {"tasks": tasks, "counts": counts}

    def recover_from_store(self) -> list[Task]:
        with self._lock:
            self._tasks = {task.task_id: task for task in self.store.list_tasks()}
            self._append_event("recover_from_store", {"task_count": len(self._tasks)})
            return list(self._tasks.values())

    def _set_status(
        self,
        task_id: str,
        status: TaskStatus,
        assigned_runtime_id: str | None = None,
        event: str = "set_status",
    ) -> Task:
        with self._lock:
            task = self._require(task_id)
            task.status = status
            if assigned_runtime_id is not None or status in {
                TaskStatus.DONE,
                TaskStatus.FAILED_FINAL,
                TaskStatus.FAILED_RECOVERABLE,
                TaskStatus.BLOCKED,
                TaskStatus.WAITING_WORKER_RESULT,
            }:
                task.assigned_runtime_id = assigned_runtime_id
            task.updated_at = utc_now_iso()
            self.store.update_task_status(task.task_id, status, assigned_runtime_id=task.assigned_runtime_id)
            self._append_event(event, task.to_dict())
            return task

    def _require(self, task_id: str) -> Task:
        if task_id not in self._tasks:
            raise KeyError(f"task not found: {task_id}")
        return self._tasks[task_id]

    def _append_event(self, event_type: str, body: dict[str, Any]) -> None:
        self.jsonl_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"event_type": event_type, "created_at": utc_now_iso(), "body": body}
        with self.jsonl_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")
