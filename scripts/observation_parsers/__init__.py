"""Shared helpers for aiskill-native observation parser modules."""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any


SENSITIVE_ASSIGNMENT_RE = re.compile(
    r"(?i)\b(password|passwd|pwd|token|secret|api_key|apikey|private_key|"
    r"access_key|refresh_token|cookie)\b\s*([:=])\s*([^\s,;]+)"
)
BEARER_RE = re.compile(r"(?i)(Authorization\s*:\s*Bearer\s+)([^\s]+)")
SECRET_HEADER_RE = re.compile(r"(?im)^(Authorization|Cookie|Set-Cookie)\s*:\s*.*$")
URI_PASSWORD_RE = re.compile(r"\b(mysql|postgresql|postgres|redis)://([^:\s/@]+):([^@\s]+)@", re.IGNORECASE)
CLI_SECRET_FLAG_RE = re.compile(
    r"(?i)(--(?:password|passwd|pwd|token|secret|api-key|api_key|apikey|"
    r"access-key|access_key|refresh-token|refresh_token|cookie)\s+)([^\s]+)"
)


def redact_sensitive(text: str) -> str:
    """Redact common secret forms before parser output can enter CONTEXT_ROOT."""
    text = BEARER_RE.sub(r"\1[REDACTED]", text)
    text = SECRET_HEADER_RE.sub(lambda match: f"{match.group(1)}: [REDACTED]", text)
    text = URI_PASSWORD_RE.sub(lambda match: f"{match.group(1)}://{match.group(2)}:[REDACTED]@", text)
    text = CLI_SECRET_FLAG_RE.sub(r"\1[REDACTED]", text)
    return SENSITIVE_ASSIGNMENT_RE.sub(lambda match: f"{match.group(1)}{match.group(2)}[REDACTED]", text)


def redact_value(value: Any) -> Any:
    if isinstance(value, str):
        return redact_sensitive(value)
    if isinstance(value, list):
        return [redact_value(item) for item in value]
    if isinstance(value, dict):
        return {str(key): redact_value(item) for key, item in value.items()}
    return value


def compact_lines(lines: Iterable[str], limit: int) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for raw_line in lines:
        line = redact_sensitive(raw_line.strip())
        if not line or line in seen:
            continue
        seen.add(line)
        result.append(line)
        if len(result) >= limit:
            break
    return result


def savings_pct(original_length: int, compressed_length: int) -> float:
    if original_length <= 0:
        return 0.0
    saved = max(0, original_length - compressed_length)
    return round((saved / original_length) * 100, 2)


def build_result(
    *,
    status: str,
    strategy: str,
    command: str,
    original_text: str,
    summary: str,
    key_findings: list[Any] | None = None,
    failures: list[Any] | None = None,
    warnings: list[Any] | None = None,
    artifact_link: str = "",
    missing_full_output_warning: bool = True,
) -> dict[str, Any]:
    """Return the required unified parser output shape."""
    key_findings = redact_value(key_findings or [])
    failures = redact_value(failures or [])
    warnings = redact_value(warnings or [])
    summary = redact_sensitive(summary)
    compressed_probe = "\n".join(
        [
            summary,
            repr(key_findings),
            repr(failures),
            repr(warnings),
        ]
    )
    return {
        "status": status,
        "strategy": strategy,
        "command": redact_sensitive(command),
        "original_length": len(original_text),
        "compressed_length": len(compressed_probe),
        "savings_pct": savings_pct(len(original_text), len(compressed_probe)),
        "summary": summary,
        "key_findings": key_findings,
        "failures": failures,
        "warnings": warnings,
        "artifact_link": artifact_link,
        "missing_full_output_warning": missing_full_output_warning,
    }
