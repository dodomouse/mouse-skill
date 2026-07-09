"""ESLint observation parser with JSON/text dual mode."""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from typing import Any

from observation_parsers import build_result, compact_lines


TEXT_FINDING_RE = re.compile(
    r"^\s*(?P<line>\d+):(?P<col>\d+)\s+"
    r"(?P<severity>error|warning)\s+(?P<message>.+?)\s+(?P<rule>[\w@/-]+)?\s*$",
    re.IGNORECASE,
)


def _parse_json(text: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    data = json.loads(text)
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    if not isinstance(data, list):
        return errors, warnings
    for file_result in data:
        if not isinstance(file_result, dict):
            continue
        file_path = str(file_result.get("filePath") or file_result.get("file") or "unknown")
        for message in file_result.get("messages") or []:
            if not isinstance(message, dict):
                continue
            severity_value = message.get("severity")
            severity = "error" if severity_value == 2 or str(severity_value).lower() == "error" else "warning"
            entry = {
                "file": file_path,
                "line": message.get("line") or 0,
                "column": message.get("column") or 0,
                "severity": severity,
                "ruleId": message.get("ruleId") or "",
                "message": message.get("message") or "",
            }
            if severity == "error":
                errors.append(entry)
            else:
                warnings.append(entry)
    return errors, warnings


def _parse_text(text: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    current_file = "unknown"
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if not stripped.startswith(("error", "warning")) and re.search(r"\.(js|jsx|ts|tsx|mjs|cjs)$", stripped):
            current_file = stripped
            continue
        match = TEXT_FINDING_RE.match(line)
        if not match:
            continue
        entry = {
            "file": current_file,
            "line": int(match.group("line")),
            "column": int(match.group("col")),
            "severity": match.group("severity").lower(),
            "ruleId": match.group("rule") or "",
            "message": match.group("message").strip(),
        }
        if entry["severity"] == "error":
            errors.append(entry)
        else:
            warnings.append(entry)
    return errors, warnings


def parse(text: str, command: str, artifact_link: str) -> dict[str, Any]:
    try:
        errors, warnings = _parse_json(text)
    except json.JSONDecodeError:
        errors, warnings = _parse_text(text)

    grouped: dict[str, Counter[str]] = defaultdict(Counter)
    for entry in errors + warnings:
        grouped[str(entry["file"])][str(entry.get("ruleId") or "no-rule")] += 1

    status = "preserved_due_to_error" if errors else "compressed" if warnings else "not_needed"
    summary = f"eslint: files={len(grouped)}, errors={len(errors)}, warnings={len(warnings)}"
    key_findings: list[Any] = [
        {"file": file_name, "rules": dict(counter), "total": sum(counter.values())}
        for file_name, counter in sorted(grouped.items())[:20]
    ]
    return build_result(
        status=status,
        strategy="json_text_dual_mode",
        command=command,
        original_text=text,
        summary=summary,
        key_findings=key_findings,
        failures=errors[:30],
        warnings=warnings[:30] or compact_lines([line for line in text.splitlines() if "warning" in line.lower()], 10),
        artifact_link=artifact_link,
        missing_full_output_warning=True,
    )
