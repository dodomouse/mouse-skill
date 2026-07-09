"""Shared local safety checks for Supervisor result ingest."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


SECRET_TEXT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("openai_key", re.compile(r"(?<![A-Za-z0-9])sk-[A-Za-z0-9_-]{8,}", re.IGNORECASE)),
    ("github_token", re.compile(r"(?<![A-Za-z0-9])ghp_[A-Za-z0-9_]{8,}", re.IGNORECASE)),
    ("private_key", re.compile(r"PRIVATE KEY", re.IGNORECASE)),
    ("authorization_bearer", re.compile(r"Authorization\s*:\s*Bearer\s+\S+", re.IGNORECASE)),
    ("access_token", re.compile(r"access_token\s*[:=]", re.IGNORECASE)),
    ("refresh_token", re.compile(r"refresh_token\s*[:=]", re.IGNORECASE)),
    ("api_key", re.compile(r"api[_-]key\s*[:=]", re.IGNORECASE)),
    ("client_secret", re.compile(r"client[-_]secret\s*[:=]", re.IGNORECASE)),
    ("password", re.compile(r"password\s*[:=]", re.IGNORECASE)),
    ("token", re.compile(r"token\s*[:=]", re.IGNORECASE)),
    ("secret", re.compile(r"secret\s*[:=]", re.IGNORECASE)),
    ("cookie", re.compile(r"cookie\s*[:=]", re.IGNORECASE)),
)
SENSITIVE_TEXT_RE = re.compile("|".join(f"(?:{pattern.pattern})" for _, pattern in SECRET_TEXT_PATTERNS), re.IGNORECASE)
SENSITIVE_FIELD_NAMES = {
    "access_token",
    "refresh_token",
    "api_key",
    "api-key",
    "client_secret",
    "client-secret",
    "password",
    "token",
    "secret",
    "cookie",
}
SENSITIVE_PATH_PARTS = {
    ".env",
    "secret",
    "secrets",
    "token",
    "tokens",
    "private_key",
    "private-key",
    "credential",
    "credentials",
}
REDACTED_PREVIEW = "[redacted sensitive preview]"


def _json_path(parent: str, key: str) -> str:
    if re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", key):
        return f"{parent}.{key}" if parent else f"$.{key}"
    return f"{parent}[{json.dumps(key, ensure_ascii=False)}]" if parent else f"$[{json.dumps(key, ensure_ascii=False)}]"


def result_contains_sensitive_path(value: str) -> bool:
    text = value.strip().lower()
    if not text:
        return False
    parts = [part for part in re.split(r"[\\/]+", text) if part]
    if not parts:
        parts = [text]
    if any(part in SENSITIVE_PATH_PARTS or part.startswith(".env") or Path(part).stem in SENSITIVE_PATH_PARTS for part in parts):
        return True
    return (
        "private_key" in text
        or "private-key" in text
        or "credential" in text
        or "credentials" in text
    )


def is_sensitive_path(path: Path | str) -> bool:
    value = Path(str(path))
    parts = {part.lower() for part in value.parts}
    if parts.intersection(SENSITIVE_PATH_PARTS):
        return True
    if {Path(part).stem.lower() for part in value.parts}.intersection(SENSITIVE_PATH_PARTS):
        return True
    name = value.name.lower()
    return (
        name.startswith(".env")
        or "private_key" in name
        or "private-key" in name
        or "credential" in name
        or "credentials" in name
    )


def ensure_inside(base: Path, path: Path) -> Path:
    base_resolved = base.expanduser().resolve()
    resolved = path.expanduser().resolve()
    try:
        resolved.relative_to(base_resolved)
    except ValueError as exc:
        raise ValueError(f"path must stay inside base: {path}") from exc
    return resolved


def blocked_codex_context_non_markdown(path: Path | str) -> bool:
    value = Path(str(path))
    parts = {part.lower() for part in value.parts}
    return "codex_context" in parts and value.suffix.lower() != ".md"


def scan_secrets(value: Any, raw_text: str | None = None) -> list[dict[str, str]]:
    """Return high-confidence secret markers without echoing sensitive values."""

    violations: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()

    def add(path: str, kind: str, message: str = "high-confidence secret marker") -> None:
        key = (path, kind)
        if key in seen:
            return
        seen.add(key)
        violations.append({"code": "secret-detected", "path": path, "kind": kind, "severity": "error", "message": message})

    def scan_text(text: str, path: str) -> None:
        for kind, pattern in SECRET_TEXT_PATTERNS:
            if pattern.search(text):
                add(path, kind)

    def walk(item: Any, path: str, *, path_context: bool = False) -> None:
        if isinstance(item, dict):
            for key, child in item.items():
                key_text = str(key)
                key_lower = key_text.lower()
                next_path = _json_path(path, key_text)
                next_path_context = path_context or key_lower in {"path", "paths", "changed_files", "changed_file"}
                if key_lower in SENSITIVE_FIELD_NAMES:
                    add(next_path, key_lower.replace("-", "_"))
                walk(child, next_path, path_context=next_path_context)
            return
        if isinstance(item, list):
            for index, child in enumerate(item):
                walk(child, f"{path}[{index}]", path_context=path_context)
            return
        if isinstance(item, str):
            scan_text(item, path)
            if (path_context or "/" in item or "\\" in item or item.strip().startswith(".")) and result_contains_sensitive_path(item):
                add(path, "sensitive_path", "sensitive path marker")

    if raw_text:
        scan_text(raw_text, "$")
    walk(value, "$")
    return violations


def redact_if_sensitive_preview(text: str) -> dict[str, Any]:
    if SENSITIVE_TEXT_RE.search(text):
        return {"text": REDACTED_PREVIEW, "redacted": True, "blocked_reason": "sensitive_text"}
    return {"text": text, "redacted": False, "blocked_reason": ""}


def redact_value(value: Any) -> Any:
    if isinstance(value, str):
        return REDACTED_PREVIEW if SENSITIVE_TEXT_RE.search(value) or result_contains_sensitive_path(value) else value
    if isinstance(value, list):
        return [redact_value(item) for item in value]
    if isinstance(value, dict):
        redacted: dict[str, Any] = {}
        for key, item in value.items():
            key_text = str(key)
            if key_text.lower() in SENSITIVE_FIELD_NAMES:
                redacted[key_text] = REDACTED_PREVIEW
            else:
                redacted[key_text] = redact_value(item)
        return redacted
    return value
