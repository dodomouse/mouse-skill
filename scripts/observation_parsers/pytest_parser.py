"""Pytest observation parser."""

from __future__ import annotations

import re
from typing import Any

from observation_parsers import build_result, compact_lines


FAIL_TEST_RE = re.compile(r"((?:[\w./-]+\.py)::[^\s]+)")
SUMMARY_RE = re.compile(r"=+\s*([^=\n]*(?:passed|failed|error|skipped|warning)[^=\n]*)\s*=+", re.IGNORECASE)


def parse(text: str, command: str, artifact_link: str) -> dict[str, Any]:
    lines = text.splitlines()
    summary_line = ""
    for line in reversed(lines):
        if SUMMARY_RE.search(line):
            summary_line = SUMMARY_RE.search(line).group(1).strip()  # type: ignore[union-attr]
            break

    failed_tests: list[str] = []
    assertion_lines: list[str] = []
    traceback_frames: list[str] = []
    warnings: list[str] = []
    for line in lines:
        stripped = line.strip()
        if " FAILED" in line or stripped.startswith("FAILED "):
            failed_tests.extend(FAIL_TEST_RE.findall(line))
        if stripped.startswith("E   ") or "AssertionError" in stripped:
            assertion_lines.append(stripped)
        if stripped.startswith("File ") or re.match(r"[\w./-]+\.py:\d+:", stripped):
            traceback_frames.append(stripped)
        if "warning" in stripped.lower() and len(warnings) < 10:
            warnings.append(stripped)

    failed_tests = list(dict.fromkeys(failed_tests))
    has_failure = bool(failed_tests or assertion_lines or " failed" in summary_line.lower() or " error" in summary_line.lower())
    status = "preserved_due_to_error" if has_failure else "compressed"
    summary = f"pytest: {summary_line or 'summary unavailable'}"
    findings: list[Any] = [
        {"failed_tests": failed_tests[:12], "summary": summary_line},
        {"traceback_key_frames": compact_lines(traceback_frames, 12)},
    ]
    failures: list[Any] = [
        {"test": test, "kind": "failed_test"} for test in failed_tests[:12]
    ] + [{"assertion": line} for line in compact_lines(assertion_lines, 12)]
    return build_result(
        status=status,
        strategy="failure_focus" if has_failure else "stats_extraction",
        command=command,
        original_text=text,
        summary=summary,
        key_findings=findings,
        failures=failures,
        warnings=compact_lines(warnings, 10),
        artifact_link=artifact_link,
        missing_full_output_warning=True,
    )
