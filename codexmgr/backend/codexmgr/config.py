"""Configuration and root resolution for the local Codex Manager."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path


ROOT_NAMES = {
    "wuyong-task-context",
    "wuyong-context-task",
    "task-context",
    ".wuyong-task-context",
    ".wuyong-context-task",
    ".task-context",
}
TASK_CONTEXT_CHILD = "wuyong-context-task"
CODEXMGR_DIRNAME = "codexmgr"
CODEXMGR_DB_NAME = "codexmgr.sqlite3"
LOCAL_BIND_HOST = "127.0.0.1"
LOCAL_BIND_PORT = 8766


class ConfigError(ValueError):
    """Raised when codexmgr configuration is unsafe or invalid."""


def is_task_context_root(path: Path) -> bool:
    return path.name in ROOT_NAMES or (path / "registry").exists() or (path / "tasks").exists()


def normalize_task_context_root(path: Path) -> Path:
    candidate = path.expanduser()
    if is_task_context_root(candidate):
        return candidate
    return candidate / TASK_CONTEXT_CHILD


def user_home_path() -> Path:
    if os.name == "nt":
        return Path(os.environ.get("HOME") or os.environ.get("USERPROFILE") or str(Path.home())).expanduser()
    return Path(os.environ.get("HOME") or str(Path.home())).expanduser()


def shared_task_context_root() -> Path:
    return user_home_path() / ".wuyong" / "task-context"


def resolve_task_context_root(explicit: str | None = None) -> Path:
    """Resolve TASK_CONTEXT_ROOT using codexmgr precedence rules."""

    if explicit:
        return normalize_task_context_root(Path(explicit))
    env_wuyong_root = os.environ.get("WUYONG_TASK_CONTEXT_ROOT")
    if env_wuyong_root:
        return normalize_task_context_root(Path(env_wuyong_root))
    env_task_context = os.environ.get("TASK_CONTEXT_ROOT")
    if env_task_context:
        return normalize_task_context_root(Path(env_task_context))
    return shared_task_context_root()


def database_path_for_root(task_context_root: Path) -> Path:
    return task_context_root / CODEXMGR_DIRNAME / CODEXMGR_DB_NAME


def validate_bind_host(host: str) -> str:
    if host in {"localhost", "127.0.0.1"}:
        return LOCAL_BIND_HOST
    raise ConfigError("codexmgr may only bind to 127.0.0.1")


def validate_port(port: int) -> int:
    value = int(port)
    if value < 1 or value > 65535:
        raise ConfigError(f"invalid codexmgr port: {port}")
    return value


@dataclass(frozen=True)
class ManagerSettings:
    task_context_root: Path
    database_path: Path
    host: str = LOCAL_BIND_HOST
    port: int = LOCAL_BIND_PORT
    stale_timeout_seconds: int = 120
    dev_frontend_port: int | None = None

    @classmethod
    def from_inputs(
        cls,
        *,
        task_context_root: str | None = None,
        database_path: str | None = None,
        host: str = LOCAL_BIND_HOST,
        port: int = LOCAL_BIND_PORT,
        stale_timeout_seconds: int = 120,
        dev_frontend_port: int | None = None,
    ) -> "ManagerSettings":
        resolved_root = resolve_task_context_root(task_context_root)
        db_path = Path(database_path).expanduser() if database_path else database_path_for_root(resolved_root)
        return cls(
            task_context_root=resolved_root,
            database_path=db_path,
            host=validate_bind_host(host),
            port=validate_port(port),
            stale_timeout_seconds=int(stale_timeout_seconds),
            dev_frontend_port=validate_port(dev_frontend_port) if dev_frontend_port is not None else None,
        )

    def as_dict(self) -> dict[str, object]:
        return {
            "task_context_root": str(self.task_context_root),
            "database_path": str(self.database_path),
            "host": self.host,
            "port": self.port,
            "stale_timeout_seconds": self.stale_timeout_seconds,
            "dev_frontend_port": self.dev_frontend_port,
        }
