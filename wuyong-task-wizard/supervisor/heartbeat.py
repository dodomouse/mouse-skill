"""Heartbeat helpers."""

from __future__ import annotations

from .models import Runtime
from .runtime_registry import RuntimeRegistry
from .task_queue import TaskQueue


class HeartbeatMonitor:
    def __init__(self, registry: RuntimeRegistry, task_queue: TaskQueue, stale_after_seconds: int):
        self.registry = registry
        self.task_queue = task_queue
        self.stale_after_seconds = stale_after_seconds

    def mark_stale_and_requeue(self) -> list[Runtime]:
        stale = self.registry.mark_stale_runtimes(self.stale_after_seconds)
        for runtime in stale:
            if runtime.current_task_id:
                self.task_queue.mark_failed(runtime.current_task_id, recoverable=True, reason=f"runtime stale: {runtime.runtime_id}")
        return stale
