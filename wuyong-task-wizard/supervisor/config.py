"""Configuration for the local Supervisor Control Plane."""

from __future__ import annotations

import os
import shlex
import sys
from dataclasses import field
from pathlib import Path
from typing import Any

from .compat import dataclass


def _bool_env(value: str | None, default: bool) -> bool:
    if value is None or value == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "y", "on"}


def _split_env(value: str | None) -> list[str]:
    if not value:
        return []
    return [item.strip() for item in value.split(os.pathsep) if item.strip()]


@dataclass(slots=True)
class SupervisorConfig:
    supervisor_enabled: bool = False
    session_root: Path = Path(".wuyong/supervisor/sessions")
    max_workers: int = 5
    heartbeat_interval_seconds: int = 10
    stale_after_seconds: int = 30
    task_timeout_seconds: int = 60
    worker_result_poll_interval_seconds: float = 1.0
    worker_result_wait_timeout_seconds: float = 60.0
    max_recovery_depth: int = 2
    worker_adapter: str = "mock"
    codex_executable: str = "codex"
    codex_extra_args: list[str] = field(default_factory=list)
    default_allowed_paths: list[str] = field(default_factory=lambda: ["."])
    default_forbidden_paths: list[str] = field(
        default_factory=lambda: [
            ".git/**",
            "codex_context/**/*.json",
            "codex_context/**/*.jsonl",
            "codex_context/**/*.log",
            ".wuyong/supervisor/**",
            "**/.env",
            "**/.env.*",
        ]
    )
    codex_context_markdown_only: bool = True
    dry_run: bool = True
    allow_codex_subprocess: bool = False
    task_title: str = "Supervisor dry-run task"
    task_no: str | None = None
    task_file: Path | None = None
    playdown_file: Path | None = None
    initial_task_count: int = 5
    validation_commands: list[Any] = field(default_factory=lambda: [[sys.executable, "-c", "print('supervisor validation pass')"]])
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_env(cls) -> "SupervisorConfig":
        return cls(
            supervisor_enabled=_bool_env(os.environ.get("WUYONG_SUPERVISOR_ENABLED"), False),
            session_root=Path(os.environ.get("WUYONG_SUPERVISOR_SESSION_ROOT", ".wuyong/supervisor/sessions")),
            max_workers=int(os.environ.get("WUYONG_SUPERVISOR_MAX_WORKERS", "5")),
            heartbeat_interval_seconds=int(os.environ.get("WUYONG_SUPERVISOR_HEARTBEAT_INTERVAL", "10")),
            stale_after_seconds=int(os.environ.get("WUYONG_SUPERVISOR_STALE_AFTER", "30")),
            task_timeout_seconds=int(os.environ.get("WUYONG_SUPERVISOR_TASK_TIMEOUT", "60")),
            worker_result_poll_interval_seconds=float(os.environ.get("WUYONG_SUPERVISOR_WORKER_RESULT_POLL_INTERVAL", "1.0")),
            worker_result_wait_timeout_seconds=float(os.environ.get("WUYONG_SUPERVISOR_WORKER_RESULT_WAIT_TIMEOUT", "60.0")),
            max_recovery_depth=int(os.environ.get("WUYONG_SUPERVISOR_MAX_RECOVERY_DEPTH", "2")),
            worker_adapter=os.environ.get("WUYONG_SUPERVISOR_WORKER_ADAPTER", "mock"),
            codex_executable=os.environ.get("WUYONG_SUPERVISOR_CODEX_EXECUTABLE", "codex"),
            codex_extra_args=shlex.split(os.environ.get("WUYONG_SUPERVISOR_CODEX_EXTRA_ARGS", "")),
            default_allowed_paths=_split_env(os.environ.get("WUYONG_SUPERVISOR_ALLOWED_PATHS")) or ["."],
            default_forbidden_paths=_split_env(os.environ.get("WUYONG_SUPERVISOR_FORBIDDEN_PATHS"))
            or [
                ".git/**",
                "codex_context/**/*.json",
                "codex_context/**/*.jsonl",
                "codex_context/**/*.log",
                ".wuyong/supervisor/**",
                "**/.env",
                "**/.env.*",
            ],
            codex_context_markdown_only=_bool_env(os.environ.get("WUYONG_SUPERVISOR_CONTEXT_MD_ONLY"), True),
            dry_run=_bool_env(os.environ.get("WUYONG_SUPERVISOR_DRY_RUN"), True),
            allow_codex_subprocess=_bool_env(os.environ.get("WUYONG_SUPERVISOR_ALLOW_CODEX_SUBPROCESS"), False),
            task_title=os.environ.get("WUYONG_SUPERVISOR_TASK_TITLE", "Supervisor dry-run task"),
            task_no=os.environ.get("WUYONG_SUPERVISOR_TASK_NO") or None,
            task_file=Path(os.environ["WUYONG_SUPERVISOR_TASK_FILE"]) if os.environ.get("WUYONG_SUPERVISOR_TASK_FILE") else None,
            playdown_file=Path(os.environ["WUYONG_SUPERVISOR_PLAYDOWN_FILE"]) if os.environ.get("WUYONG_SUPERVISOR_PLAYDOWN_FILE") else None,
            initial_task_count=int(os.environ.get("WUYONG_SUPERVISOR_INITIAL_TASK_COUNT", "5")),
            validation_commands=_split_env(os.environ.get("WUYONG_SUPERVISOR_VALIDATION_COMMANDS"))
            or [[sys.executable, "-c", "print('supervisor validation pass')"]],
        )

    def with_overrides(self, **values: Any) -> "SupervisorConfig":
        data = {
            "supervisor_enabled": self.supervisor_enabled,
            "session_root": self.session_root,
            "max_workers": self.max_workers,
            "heartbeat_interval_seconds": self.heartbeat_interval_seconds,
            "stale_after_seconds": self.stale_after_seconds,
            "task_timeout_seconds": self.task_timeout_seconds,
            "worker_result_poll_interval_seconds": self.worker_result_poll_interval_seconds,
            "worker_result_wait_timeout_seconds": self.worker_result_wait_timeout_seconds,
            "max_recovery_depth": self.max_recovery_depth,
            "worker_adapter": self.worker_adapter,
            "codex_executable": self.codex_executable,
            "codex_extra_args": list(self.codex_extra_args),
            "default_allowed_paths": list(self.default_allowed_paths),
            "default_forbidden_paths": list(self.default_forbidden_paths),
            "codex_context_markdown_only": self.codex_context_markdown_only,
            "dry_run": self.dry_run,
            "allow_codex_subprocess": self.allow_codex_subprocess,
            "task_title": self.task_title,
            "task_no": self.task_no,
            "task_file": self.task_file,
            "playdown_file": self.playdown_file,
            "initial_task_count": self.initial_task_count,
            "validation_commands": list(self.validation_commands),
            "metadata": dict(self.metadata),
        }
        data.update({key: value for key, value in values.items() if value is not None})
        return SupervisorConfig(**data)

    def to_dict(self) -> dict[str, Any]:
        return {
            "supervisor_enabled": self.supervisor_enabled,
            "session_root": str(self.session_root),
            "max_workers": self.max_workers,
            "heartbeat_interval_seconds": self.heartbeat_interval_seconds,
            "stale_after_seconds": self.stale_after_seconds,
            "task_timeout_seconds": self.task_timeout_seconds,
            "worker_result_poll_interval_seconds": self.worker_result_poll_interval_seconds,
            "worker_result_wait_timeout_seconds": self.worker_result_wait_timeout_seconds,
            "max_recovery_depth": self.max_recovery_depth,
            "worker_adapter": self.worker_adapter,
            "codex_executable": self.codex_executable,
            "codex_extra_args": self.codex_extra_args,
            "default_allowed_paths": self.default_allowed_paths,
            "default_forbidden_paths": self.default_forbidden_paths,
            "codex_context_markdown_only": self.codex_context_markdown_only,
            "dry_run": self.dry_run,
            "allow_codex_subprocess": self.allow_codex_subprocess,
            "task_title": self.task_title,
            "task_no": self.task_no,
            "task_file": str(self.task_file) if self.task_file else None,
            "playdown_file": str(self.playdown_file) if self.playdown_file else None,
            "initial_task_count": self.initial_task_count,
            "validation_commands": self.validation_commands,
            "metadata": self.metadata,
        }
