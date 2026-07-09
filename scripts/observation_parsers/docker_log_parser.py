"""Docker log observation parser."""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

from observation_parsers import build_result, compact_lines, redact_sensitive


ERROR_RE = re.compile(
    r"\b(error|exception|traceback|panic|fatal|failed|failure|permission denied|"
    r"no such file|command not found|segmentation fault)\b|npm ERR!?\b|\bFAIL\b",
    re.IGNORECASE,
)
WARNING_RE = re.compile(r"\b(warn|warning|deprecated)\b", re.IGNORECASE)
TIMESTAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z?\s*")


def _normalize_for_count(line: str) -> str:
    line = TIMESTAMP_RE.sub("", line.strip())
    line = re.sub(r"\b\d{2}:\d{2}:\d{2}\b", "<time>", line)
    line = re.sub(r"\b\d+\b", "<n>", line)
    return line


def parse(text: str, command: str, artifact_link: str) -> dict[str, Any]:
    normalized_counter: Counter[str] = Counter()
    errors: list[str] = []
    warnings: list[str] = []
    for line in text.splitlines():
        stripped = redact_sensitive(line.strip())
        if not stripped:
            continue
        normalized_counter[_normalize_for_count(stripped)] += 1
        if ERROR_RE.search(stripped):
            errors.append(stripped)
        elif WARNING_RE.search(stripped):
            warnings.append(stripped)

    repeated = [
        {"line": line, "count": count}
        for line, count in normalized_counter.most_common(20)
        if count > 1
    ]
    status = "preserved_due_to_error" if errors else "compressed" if repeated or warnings else "not_needed"
    summary = (
        f"docker logs: lines={sum(normalized_counter.values())}, "
        f"unique_patterns={len(normalized_counter)}, errors={len(errors)}, warnings={len(warnings)}"
    )
    key_findings: list[Any] = [
        {"deduplicated_patterns": repeated[:12]},
        {"unique_pattern_count": len(normalized_counter)},
    ]
    return build_result(
        status=status,
        strategy="deduplication",
        command=command,
        original_text=text,
        summary=summary,
        key_findings=key_findings,
        failures=compact_lines(errors, 20),
        warnings=compact_lines(warnings, 20),
        artifact_link=artifact_link,
        missing_full_output_warning=True,
    )
