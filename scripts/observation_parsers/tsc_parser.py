"""TypeScript compiler/typecheck observation parser."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Any

from observation_parsers import build_result, compact_lines


TS_ERROR_RE = re.compile(
    r"^(?P<file>[^(\n]+)\((?P<line>\d+),(?P<col>\d+)\):\s+"
    r"(?P<severity>error|warning)\s+(?P<code>TS\d+):\s+(?P<message>.+)$"
)
TS_COLON_RE = re.compile(
    r"^(?P<file>[^:\n]+):(?P<line>\d+):(?P<col>\d+)\s+-\s+"
    r"(?P<severity>error|warning)\s+(?P<code>TS\d+):\s+(?P<message>.+)$"
)


def parse(text: str, command: str, artifact_link: str) -> dict[str, Any]:
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    by_file: dict[str, Counter[str]] = defaultdict(Counter)
    for line in text.splitlines():
        match = TS_ERROR_RE.match(line.strip()) or TS_COLON_RE.match(line.strip())
        if not match:
            continue
        entry = {
            "file": match.group("file").strip(),
            "line": int(match.group("line")),
            "column": int(match.group("col")),
            "code": match.group("code"),
            "message": match.group("message").strip(),
        }
        by_file[entry["file"]][entry["code"]] += 1
        if match.group("severity").lower() == "warning":
            warnings.append(entry)
        else:
            errors.append(entry)

    status = "preserved_due_to_error" if errors else "compressed" if warnings else "not_needed"
    summary = f"tsc/typecheck: files={len(by_file)}, errors={len(errors)}, warnings={len(warnings)}"
    key_findings: list[Any] = [
        {
            "file": file_name,
            "error_codes": dict(counter),
            "total": sum(counter.values()),
        }
        for file_name, counter in sorted(by_file.items())[:20]
    ]
    return build_result(
        status=status,
        strategy="group_by_pattern",
        command=command,
        original_text=text,
        summary=summary,
        key_findings=key_findings,
        failures=errors[:30],
        warnings=warnings[:30] or compact_lines([line for line in text.splitlines() if "warning" in line.lower()], 10),
        artifact_link=artifact_link,
        missing_full_output_warning=True,
    )
