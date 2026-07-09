"""Recovery manager for stale workers, missing results and resume."""

from __future__ import annotations

from typing import Any

from .models import RuntimeStatus, TaskStatus
from .runtime_registry import RuntimeRegistry
from .task_queue import TaskQueue


class RecoveryManager:
    def __init__(self, registry: RuntimeRegistry, task_queue: TaskQueue):
        self.registry = registry
        self.task_queue = task_queue

    def recover_stale_runtimes(self, stale_after_seconds: int) -> list[str]:
        recovered: list[str] = []
        stale = self.registry.mark_stale_runtimes(stale_after_seconds)
        for runtime in stale:
            task_id = runtime.current_task_id
            if task_id:
                task = self.task_queue.mark_failed(task_id, recoverable=True, reason=f"stale runtime {runtime.runtime_id}")
                if task.status == TaskStatus.FAILED_RECOVERABLE:
                    self.task_queue.requeue_recoverable(task.task_id, reason=f"stale runtime {runtime.runtime_id}")
                self.registry.detach_current_task(runtime.runtime_id, RuntimeStatus.STALE)
                recovered.append(task_id)
        return recovered

    def recover_missing_result(self, task_id: str, runtime_id: str) -> None:
        task = self.task_queue.mark_failed(task_id, recoverable=True, reason=f"missing result from {runtime_id}")
        if task.status == TaskStatus.FAILED_RECOVERABLE:
            self.task_queue.create_recovery_task(task, reason=f"missing result from {runtime_id}")

    def recover_verification_failure(self, task_id: str, reason: str) -> None:
        task = self.task_queue.mark_failed(task_id, recoverable=True, reason=f"verification failed: {reason}")
        if task.status == TaskStatus.FAILED_RECOVERABLE:
            self.task_queue.create_recovery_task(task, reason=f"verification failed: {reason}")

    def recover_session(self, reattach_plan: dict[str, Any] | None = None) -> list[str]:
        self.registry.recover_from_checkpoint()
        tasks = self.task_queue.recover_from_store()
        runtimes = {runtime.runtime_id: runtime for runtime in self.registry.list_runtimes()}
        task_decisions = {
            str(item.get("task_id")): str(item.get("reattach_decision") or "")
            for item in (reattach_plan or {}).get("tasks", [])
            if item.get("task_id")
        }
        changed: list[str] = []
        for task in tasks:
            if task.status not in {TaskStatus.RUNNING, TaskStatus.CLAIMED}:
                continue
            decision = task_decisions.get(task.task_id)
            if decision in {
                "keep_assigned_and_wait",
                "ingest_result_now",
                "ask_worker_to_reheartbeat",
                "manual_attach_required",
                "mark_blocked",
                "reassign_after_user_confirmation",
            }:
                task.metadata.setdefault("reattach", {})["decision"] = decision
                continue
            runtime = runtimes.get(task.assigned_runtime_id or "")
            if runtime is None or runtime.status in {RuntimeStatus.STALE, RuntimeStatus.OFFLINE, RuntimeStatus.ERROR}:
                task.metadata.setdefault("reattach", {})["decision"] = "manual_attach_required"
                task.metadata.setdefault("reattach", {})["reason"] = "resume found running task without confirmed contact"
        return changed
