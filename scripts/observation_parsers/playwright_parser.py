"""Playwright observation parser."""

from __future__ import annotations

import re
from typing import Any

from observation_parsers import build_result, compact_lines


FAILED_TEST_RE = re.compile(r"(?:^\s*\d+\)\s+|✘\s+)(?P<test>.+?)(?:\s+\(\d+\.?\d*s\))?$")
ARTIFACT_RE = re.compile(r"(?P<path>\S+(?:trace\.zip|\.png|\.webm|\.har))")


def parse(text: str, command: str, artifact_link: str) -> dict[str, Any]:
    failed_tests: list[str] = []
    error_lines: list[str] = []
    artifact_refs: list[str] = []
    locator_lines: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        match = FAILED_TEST_RE.search(stripped)
        if match and ("›" in stripped or ".spec." in stripped or ".test." in stripped):
            failed_tests.append(match.group("test").strip())
        if (
            stripped.startswith("Error:")
            or "TimeoutError" in stripped
            or "timeout" in stripped.lower()
            or "expect(" in stripped
        ):
            error_lines.append(stripped)
        if "locator(" in stripped or "getBy" in stripped:
            locator_lines.append(stripped)
        artifact_match = ARTIFACT_RE.search(stripped)
        if artifact_match:
            artifact_refs.append(artifact_match.group("path"))

    status = "preserved_due_to_error" if failed_tests or error_lines else "compressed"
    summary = (
        f"playwright: failed_tests={len(set(failed_tests))}, "
        f"errors={len(error_lines)}, artifacts={len(set(artifact_refs))}"
    )
    key_findings: list[Any] = [
        {"failed_tests": list(dict.fromkeys(failed_tests))[:12]},
        {"locators": compact_lines(locator_lines, 10)},
        {"trace_or_screenshot_refs": compact_lines(artifact_refs, 12)},
    ]
    failures: list[Any] = [{"test": test} for test in list(dict.fromkeys(failed_tests))[:12]]
    failures.extend({"error": line} for line in compact_lines(error_lines, 12))
    return build_result(
        status=status,
        strategy="failure_focus",
        command=command,
        original_text=text,
        summary=summary,
        key_findings=key_findings,
        failures=failures,
        warnings=[],
        artifact_link=artifact_link,
        missing_full_output_warning=True,
    )
