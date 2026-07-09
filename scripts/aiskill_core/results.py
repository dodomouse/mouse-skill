from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping


PASS_STATUSES = frozenset({"PASS", "OK", "SKIP"})
TERMINAL_STATUSES = frozenset(
    {
        "PASS",
        "OK",
        "SKIP",
        "FAIL",
        "TIMEOUT",
        "BLOCKED",
        "PARTIAL",
        "UNVERIFIED",
        "WARN",
    }
)


def tail_text(text: str | bytes | None, limit: int = 4000) -> str:
    if text is None:
        return ""
    if isinstance(text, bytes):
        text = text.decode("utf-8", errors="replace")
    if len(text) <= limit:
        return text
    return text[-limit:]


@dataclass(frozen=True)
class ResultRecord:
    """Small structured result schema for deterministic repository tooling."""

    status: str
    name: str = ""
    command: str = ""
    returncode: int = 0
    stdout_tail: str = ""
    stderr_tail: str = ""
    timeout_seconds: float | None = None
    errors: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    artifacts: tuple[str, ...] = ()
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self, *, include_timeout: bool = True) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "name": self.name,
            "command": self.command,
            "status": self.status,
            "returncode": self.returncode,
            "stdout_tail": self.stdout_tail,
            "stderr_tail": self.stderr_tail,
        }
        if include_timeout:
            payload["timeout_seconds"] = self.timeout_seconds
        if self.errors:
            payload["errors"] = list(self.errors)
        if self.warnings:
            payload["warnings"] = list(self.warnings)
        if self.artifacts:
            payload["artifacts"] = list(self.artifacts)
        if self.metadata:
            payload["metadata"] = dict(self.metadata)
        return payload

    @classmethod
    def blocked(cls, name: str, command: str, reason: str) -> "ResultRecord":
        return cls(
            name=name,
            command=command,
            status="BLOCKED",
            returncode=2,
            stderr_tail=tail_text(reason),
            errors=(reason,),
        )

    @classmethod
    def failed_exception(cls, name: str, command: str, exc: BaseException) -> "ResultRecord":
        message = f"{type(exc).__name__}: {exc}"
        return cls(
            name=name,
            command=command,
            status="FAIL",
            returncode=1,
            stderr_tail=tail_text(message),
            errors=(message,),
        )
