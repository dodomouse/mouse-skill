"""Runtime registry for Supervisor worker processes."""

from __future__ import annotations

import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .models import Runtime, RuntimeStatus, utc_now_iso
from .paths import read_json, write_json
from .store import SupervisorStore


def _parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class RuntimeRegistry:
    def __init__(self, path: Path, store: SupervisorStore):
        self.path = path
        self.store = store
        self._runtimes: dict[str, Runtime] = {}
        self._lock = threading.RLock()

    def register_runtime(self, runtime: Runtime) -> Runtime:
        with self._lock:
            self._runtimes[runtime.runtime_id] = runtime
            self.store.upsert_runtime(runtime)
            self._checkpoint()
            return runtime

    def deregister_runtime(self, runtime_id: str) -> None:
        with self._lock:
            runtime = self._runtimes.get(runtime_id)
            if runtime:
                runtime.status = RuntimeStatus.OFFLINE
                runtime.current_task_id = None
                runtime.heartbeat_at = utc_now_iso()
                self.store.upsert_runtime(runtime)
            self._checkpoint()

    def mark_heartbeat(self, runtime_id: str, current_progress: str | None = None) -> Runtime:
        with self._lock:
            runtime = self._require(runtime_id)
            runtime.heartbeat_at = utc_now_iso()
            if current_progress:
                runtime.metadata["current_progress"] = current_progress
            if runtime.status in {RuntimeStatus.STALE, RuntimeStatus.OFFLINE}:
                if runtime.current_task_id and self.store.task_is_assigned_to_runtime(runtime.current_task_id, runtime.runtime_id):
                    runtime.status = RuntimeStatus.RUNNING
                else:
                    runtime.current_task_id = None
                    runtime.status = RuntimeStatus.IDLE
                    runtime.metadata["stale_heartbeat_detached_task"] = True
            self.store.upsert_runtime(runtime)
            self._checkpoint()
            return runtime

    def mark_running(self, runtime_id: str, task_id: str) -> Runtime:
        with self._lock:
            runtime = self._require(runtime_id)
            runtime.status = RuntimeStatus.RUNNING
            runtime.current_task_id = task_id
            runtime.heartbeat_at = utc_now_iso()
            self.store.upsert_runtime(runtime)
            self._checkpoint()
            return runtime

    def mark_idle(self, runtime_id: str) -> Runtime:
        with self._lock:
            runtime = self._require(runtime_id)
            runtime.status = RuntimeStatus.IDLE
            runtime.current_task_id = None
            runtime.heartbeat_at = utc_now_iso()
            self.store.upsert_runtime(runtime)
            self._checkpoint()
            return runtime

    def mark_stale(self, runtime_id: str) -> Runtime:
        with self._lock:
            runtime = self._require(runtime_id)
            runtime.status = RuntimeStatus.STALE
            self.store.upsert_runtime(runtime)
            self._checkpoint()
            return runtime

    def detach_current_task(self, runtime_id: str, status: RuntimeStatus = RuntimeStatus.STALE) -> Runtime:
        with self._lock:
            runtime = self._require(runtime_id)
            runtime.status = status
            runtime.current_task_id = None
            runtime.metadata["detached_current_task_at"] = utc_now_iso()
            self.store.upsert_runtime(runtime)
            self._checkpoint()
            return runtime

    def list_runtimes(self) -> list[Runtime]:
        with self._lock:
            return list(self._runtimes.values())

    def find_idle_runtime(self, role: str | None = None, capabilities: list[str] | None = None) -> Runtime | None:
        requested = set(capabilities or [])
        with self._lock:
            for runtime in sorted(self._runtimes.values(), key=lambda item: item.runtime_id):
                if runtime.status != RuntimeStatus.IDLE:
                    continue
                if role and runtime.role not in {role, "general", "worker", "implementation"}:
                    continue
                if requested and not requested.issubset(set(runtime.capabilities)):
                    continue
                return runtime
        return None

    def mark_stale_runtimes(self, stale_after_seconds: int) -> list[Runtime]:
        now = datetime.now(timezone.utc)
        stale: list[Runtime] = []
        with self._lock:
            for runtime in self._runtimes.values():
                if runtime.status in {RuntimeStatus.OFFLINE, RuntimeStatus.ERROR, RuntimeStatus.STALE}:
                    continue
                try:
                    heartbeat_at = _parse_time(runtime.heartbeat_at)
                except ValueError:
                    heartbeat_at = datetime.fromtimestamp(0, tz=timezone.utc)
                if heartbeat_at.tzinfo is None:
                    heartbeat_at = heartbeat_at.replace(tzinfo=timezone.utc)
                if (now - heartbeat_at).total_seconds() > stale_after_seconds:
                    runtime.status = RuntimeStatus.STALE
                    self.store.upsert_runtime(runtime)
                    stale.append(runtime)
            if stale:
                self._checkpoint()
        return stale

    def recover_from_checkpoint(self) -> list[Runtime]:
        with self._lock:
            self._runtimes = {}
            stored = self.store.list_runtimes()
            if stored:
                for runtime in stored:
                    self._runtimes[runtime.runtime_id] = runtime
                self._checkpoint()
            elif self.path.exists():
                payload = read_json(self.path)
                for item in payload.get("runtimes", []):
                    runtime = Runtime.from_dict(item)
                    self._runtimes[runtime.runtime_id] = runtime
                    self.store.upsert_runtime(runtime)
            else:
                self._checkpoint()
            return list(self._runtimes.values())

    def _require(self, runtime_id: str) -> Runtime:
        if runtime_id not in self._runtimes:
            raise KeyError(f"runtime not registered: {runtime_id}")
        return self._runtimes[runtime_id]

    def _checkpoint(self) -> None:
        write_json(
            self.path,
            {
                "schema_version": "1.0",
                "updated_at": utc_now_iso(),
                "runtimes": [runtime.to_dict() for runtime in sorted(self._runtimes.values(), key=lambda item: item.runtime_id)],
            },
        )


def runtime_from_worker(index: int, workspace_path: str, provider: str = "mock") -> Runtime:
    role_plan = ["planning", "investigation", "implementation", "verification", "docs"]
    role = role_plan[index - 1] if index <= len(role_plan) else ("recovery" if index % 3 == 0 else "implementation")
    capabilities_by_role = {
        "planning": ["planning", "repo-analysis", "docs"],
        "investigation": ["investigation", "repo-analysis"],
        "implementation": ["implementation", "code-edit", "pytest"],
        "verification": ["verification", "pytest", "test"],
        "docs": ["docs", "evidence"],
        "recovery": ["recovery", "implementation", "code-edit", "pytest"],
    }
    return Runtime(
        runtime_id=f"codex-worker-{index:03d}",
        provider=provider,
        role=role,
        status=RuntimeStatus.IDLE,
        workspace_path=workspace_path,
        current_task_id=None,
        heartbeat_at=utc_now_iso(),
        capabilities=capabilities_by_role.get(role, [role]),
        max_concurrent_tasks=1,
        metadata={"process_no": index, "task_progress": "0%", "current_progress": "idle"},
    )
