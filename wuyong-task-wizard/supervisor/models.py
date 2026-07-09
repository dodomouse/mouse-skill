"""Data models for the local Codex Supervisor Control Plane."""

from __future__ import annotations

from dataclasses import field
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from .compat import dataclass


class StrEnum(str, Enum):
    def __str__(self) -> str:
        return self.value


class RuntimeStatus(StrEnum):
    IDLE = "idle"
    RUNNING = "running"
    STALE = "stale"
    OFFLINE = "offline"
    ERROR = "error"


class TaskStatus(StrEnum):
    PENDING = "pending"
    CLAIMED = "claimed"
    RUNNING = "running"
    BLOCKED = "blocked"
    WAITING_WORKER_RESULT = "waiting_worker_result"
    WAITING_REVIEW = "waiting_review"
    VERIFYING = "verifying"
    DONE = "done"
    FAILED_RECOVERABLE = "failed_recoverable"
    FAILED_FINAL = "failed_final"
    ABORTED = "aborted"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _enum_value(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, list):
        return [_enum_value(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _enum_value(item) for key, item in value.items()}
    return value


@dataclass(slots=True)
class Runtime:
    runtime_id: str
    provider: str
    role: str
    status: RuntimeStatus
    workspace_path: str
    current_task_id: str | None
    heartbeat_at: str
    capabilities: list[str] = field(default_factory=list)
    max_concurrent_tasks: int = 1
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return _enum_value(
            {
                "runtime_id": self.runtime_id,
                "provider": self.provider,
                "role": self.role,
                "status": self.status,
                "workspace_path": self.workspace_path,
                "current_task_id": self.current_task_id,
                "heartbeat_at": self.heartbeat_at,
                "capabilities": self.capabilities,
                "max_concurrent_tasks": self.max_concurrent_tasks,
                "metadata": self.metadata,
            }
        )

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Runtime":
        return cls(
            runtime_id=str(data["runtime_id"]),
            provider=str(data.get("provider") or "mock"),
            role=str(data.get("role") or "worker"),
            status=RuntimeStatus(str(data.get("status") or RuntimeStatus.IDLE.value)),
            workspace_path=str(data.get("workspace_path") or "."),
            current_task_id=data.get("current_task_id"),
            heartbeat_at=str(data.get("heartbeat_at") or utc_now_iso()),
            capabilities=list(data.get("capabilities") or []),
            max_concurrent_tasks=int(data.get("max_concurrent_tasks") or 1),
            metadata=dict(data.get("metadata") or {}),
        )


@dataclass(slots=True)
class Task:
    task_id: str
    parent_task_id: str | None
    title: str
    role: str
    status: TaskStatus
    priority: int
    allowed_paths: list[str]
    forbidden_paths: list[str]
    context_refs: list[str]
    success_criteria: list[str]
    assigned_runtime_id: str | None
    created_at: str
    updated_at: str
    attempt: int = 0
    max_attempts: int = 2
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return _enum_value(
            {
                "task_id": self.task_id,
                "parent_task_id": self.parent_task_id,
                "title": self.title,
                "role": self.role,
                "status": self.status,
                "priority": self.priority,
                "allowed_paths": self.allowed_paths,
                "forbidden_paths": self.forbidden_paths,
                "context_refs": self.context_refs,
                "success_criteria": self.success_criteria,
                "assigned_runtime_id": self.assigned_runtime_id,
                "created_at": self.created_at,
                "updated_at": self.updated_at,
                "attempt": self.attempt,
                "max_attempts": self.max_attempts,
                "metadata": self.metadata,
            }
        )

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Task":
        return cls(
            task_id=str(data["task_id"]),
            parent_task_id=data.get("parent_task_id"),
            title=str(data.get("title") or ""),
            role=str(data.get("role") or "implementation"),
            status=TaskStatus(str(data.get("status") or TaskStatus.PENDING.value)),
            priority=int(data.get("priority") or 100),
            allowed_paths=list(data.get("allowed_paths") or []),
            forbidden_paths=list(data.get("forbidden_paths") or []),
            context_refs=list(data.get("context_refs") or []),
            success_criteria=list(data.get("success_criteria") or []),
            assigned_runtime_id=data.get("assigned_runtime_id"),
            created_at=str(data.get("created_at") or utc_now_iso()),
            updated_at=str(data.get("updated_at") or utc_now_iso()),
            attempt=int(data.get("attempt") or 0),
            max_attempts=int(data.get("max_attempts") or 2),
            metadata=dict(data.get("metadata") or {}),
        )


@dataclass(slots=True)
class TaskResult:
    task_id: str
    runtime_id: str
    status: str
    summary: str
    changed_files: list[str]
    commands: list[dict[str, Any]]
    evidence: list[dict[str, Any]]
    errors: list[str]
    started_at: str
    finished_at: str
    duration_seconds: float
    metadata: dict[str, Any] = field(default_factory=dict)
    assignment_id: str | None = None
    session_id: str | None = None
    sub_agent_evidence: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "assignment_id": self.assignment_id,
            "session_id": self.session_id,
            "task_id": self.task_id,
            "runtime_id": self.runtime_id,
            "status": self.status,
            "summary": self.summary,
            "changed_files": self.changed_files,
            "commands": self.commands,
            "evidence": self.evidence,
            "errors": self.errors,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "duration_seconds": self.duration_seconds,
            "metadata": self.metadata,
            "sub_agent_evidence": self.sub_agent_evidence,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TaskResult":
        return cls(
            task_id=str(data["task_id"]),
            runtime_id=str(data["runtime_id"]),
            status=str(data.get("status") or "failed"),
            summary=str(data.get("summary") or ""),
            changed_files=list(data.get("changed_files") or []),
            commands=list(data.get("commands") or []),
            evidence=list(data.get("evidence") or []),
            errors=[str(item) for item in (data.get("errors") or [])],
            started_at=str(data.get("started_at") or utc_now_iso()),
            finished_at=str(data.get("finished_at") or utc_now_iso()),
            duration_seconds=float(data.get("duration_seconds") or 0),
            metadata=dict(data.get("metadata") or {}),
            assignment_id=data.get("assignment_id"),
            session_id=data.get("session_id"),
            sub_agent_evidence=list(data.get("sub_agent_evidence") or []),
        )


@dataclass(slots=True)
class EvidenceRecord:
    task_id: str
    kind: str
    path: str
    description: str
    status: str
    created_at: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "kind": self.kind,
            "path": self.path,
            "description": self.description,
            "status": self.status,
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "EvidenceRecord":
        return cls(
            task_id=str(data["task_id"]),
            kind=str(data.get("kind") or "artifact"),
            path=str(data.get("path") or ""),
            description=str(data.get("description") or ""),
            status=str(data.get("status") or "recorded"),
            created_at=str(data.get("created_at") or utc_now_iso()),
        )
