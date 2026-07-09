"""Base worker adapter interface."""

from __future__ import annotations

from abc import ABC, abstractmethod

from ..config import SupervisorConfig
from ..models import Runtime, Task, TaskResult
from ..paths import SupervisorPaths


class WorkerAdapter(ABC):
    @abstractmethod
    def run_task(
        self,
        task: Task,
        runtime: Runtime,
        prompt: str,
        paths: SupervisorPaths,
        config: SupervisorConfig,
    ) -> TaskResult:
        raise NotImplementedError

    def cancel(self, task_id: str, runtime_id: str) -> None:
        return None
