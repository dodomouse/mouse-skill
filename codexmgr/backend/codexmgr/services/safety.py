"""Safety checks for local Codex Manager metadata."""

from __future__ import annotations

import re
from typing import Any


PROCESS_STATUSES = {
    "registered",
    "idle",
    "available",
    "running",
    "waiting",
    "blocked",
    "paused",
    "completed",
    "stale",
    "offline",
    "exiting",
}
TASK_STATUSES = {"queued", "reserved", "running", "done", "blocked", "skipped", "cancelled"}
RESULT_OUTCOMES = {"done", "partial", "blocked", "failed", "cancelled", "unverified"}
VERIFICATION_STATUSES = {"pass", "partial", "not_run", "blocked", ""}
COMPLETION_DECISIONS = {"completed", "partial", "blocked", "unverified", ""}
CONTROL_COMMAND_STATUSES = {"queued", "acked", "done", "blocked", "cancelled"}
ALLOWED_COMMAND_TYPES = {
    "request_status",
    "pause_after_checkpoint",
    "resume_queue_polling",
    "cancel_queue_item",
    "mark_blocked",
    "mark_unblocked",
    "broadcast_note",
    "shutdown_after_task",
}
FORBIDDEN_COMMAND_TYPES = {
    "shell",
    "git",
    "tmux",
    "browser",
    "write_file",
    "test",
    "commit",
    "push",
    "run_test",
}
SENSITIVE_FIELD_NAMES = {
    "access_token",
    "api_key",
    "api_token",
    "auth_token",
    "authorization",
    "cookie",
    "password",
    "private_key",
    "refresh_token",
    "secret",
    "secret_key",
    "secret_token",
    "session_cookie",
    "set_cookie",
    "token",
}
SAFE_TOKEN_METRIC_KEYS = {
    "cached_input_tokens",
    "cached_output_tokens",
    "completion_tokens",
    "estimated_input_tokens",
    "estimated_output_tokens",
    "estimated_saved_tokens",
    "estimated_tokens",
    "input_tokens",
    "output_tokens",
    "prompt_tokens",
    "token_budget",
    "token_count",
    "token_economy",
    "token_metric_status",
    "token_savings",
    "tokens_used",
    "total_tokens",
}
CONTEXTUAL_TOKEN_METRIC_KEYS = {
    "cached_input_token",
    "cached_output_token",
    "completion_token",
    "estimated_token",
    "input_token",
    "output_token",
    "prompt_token",
}
TOKEN_METRIC_CONTEXT_KEYS = {"metrics", "token_metrics", "usage", "token_savings_ledger"}
RAW_PAYLOAD_KEYS = {"raw_log", "raw_logs", "terminal_transcript", "trace_payload", "screenshot_payload"}
HIGH_CONFIDENCE_SECRET_PATTERNS = (
    re.compile(r"\bsk-[A-Za-z0-9_-]{12,}\b"),
    re.compile(r"\bghp_[A-Za-z0-9_]{12,}\b"),
    re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"),
)
SENSITIVE_KEY_SUFFIXES = ("_token", "_password", "_private_key", "_secret", "_cookie")


class SafetyError(ValueError):
    """Raised when metadata would store forbidden raw or secret material."""


def _normalize_key(key: Any) -> str:
    value = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", str(key))
    value = re.sub(r"[^A-Za-z0-9]+", "_", value).strip("_").lower()
    return value


def _has_token_metric_context(path: str) -> bool:
    normalized_path = _normalize_key(path)
    return any(context in normalized_path for context in TOKEN_METRIC_CONTEXT_KEYS)


def _is_sensitive_key(key: Any, path: str = "$") -> bool:
    normalized = _normalize_key(key)
    if normalized in SENSITIVE_FIELD_NAMES:
        return True
    if normalized in SAFE_TOKEN_METRIC_KEYS:
        return False
    if normalized in CONTEXTUAL_TOKEN_METRIC_KEYS and _has_token_metric_context(path):
        return False
    if normalized.endswith(SENSITIVE_KEY_SUFFIXES):
        return True
    if normalized.startswith(("password_", "private_key_", "secret_", "cookie_")):
        return True
    return False


def scan_metadata(value: Any, path: str = "$") -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            lowered = _normalize_key(key)
            if lowered in RAW_PAYLOAD_KEYS:
                raise SafetyError(f"raw payload field is not allowed: {path}.{key}")
            if _is_sensitive_key(key, path):
                raise SafetyError(f"sensitive field name is not allowed: {path}.{key}")
            scan_metadata(item, f"{path}.{key}")
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            scan_metadata(item, f"{path}[{index}]")
        return
    if isinstance(value, str):
        for pattern in HIGH_CONFIDENCE_SECRET_PATTERNS:
            if pattern.search(value):
                raise SafetyError(f"high-confidence secret value is not allowed: {path}")


def validate_process_status(status: str) -> str:
    if status not in PROCESS_STATUSES:
        raise SafetyError(f"invalid process status: {status}")
    return status


def validate_task_status(status: str) -> str:
    if status not in TASK_STATUSES:
        raise SafetyError(f"invalid task status: {status}")
    return status


def validate_result_outcome(outcome: str) -> str:
    if outcome not in RESULT_OUTCOMES:
        raise SafetyError(f"invalid result outcome: {outcome}")
    return outcome


def validate_verification_status(status: str) -> str:
    if status not in VERIFICATION_STATUSES:
        raise SafetyError(f"invalid verification_status: {status}")
    return status


def validate_completion_decision(decision: str) -> str:
    if decision not in COMPLETION_DECISIONS:
        raise SafetyError(f"invalid completion_decision: {decision}")
    return decision


def validate_control_command_status(status: str) -> str:
    if status not in CONTROL_COMMAND_STATUSES:
        raise SafetyError(f"invalid control command status: {status}")
    return status


def validate_control_command_type(command_type: str) -> str:
    if command_type in FORBIDDEN_COMMAND_TYPES or command_type not in ALLOWED_COMMAND_TYPES:
        raise SafetyError(f"blocked command_type: {command_type}")
    return command_type


def bounded_progress(value: int | None, *, completed: bool = False) -> int | None:
    if value is None:
        return None
    progress = max(0, min(100, int(value)))
    if not completed:
        progress = min(progress, 99)
    return progress
