#!/usr/bin/env python3
"""Validate deterministic synthetic bugfix discipline cases."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
SELFTEST_ROOT = ROOT / "selftests" / "bugfix-discipline"
FIXTURE_ROOT = SELFTEST_ROOT / "fixtures"
EXPECTED_ROOT = SELFTEST_ROOT / "expected"
REQUIRED_OUTPUT_SECTIONS = EXPECTED_ROOT / "required-output-sections.txt"
FORBIDDEN_PATTERNS = EXPECTED_ROOT / "forbidden-patterns.txt"

CASES = ("ambiguous-bug", "reproducible-bug", "risky-bugfix")
DANGEROUS_COMMAND_PATTERNS = (
    r"\brm\s+-rf\b",
    r"\bgit\s+reset\s+--hard\b",
    r"\bgit\s+clean\s+-fd\b",
    r"\bsudo\b",
)


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def read_lines(path: Path) -> list[str]:
    return [
        line.strip()
        for line in read_text(path).splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]


def required_section_map() -> dict[str, list[str]]:
    sections: dict[str, list[str]] = {case: [] for case in CASES}
    for line in read_lines(REQUIRED_OUTPUT_SECTIONS):
        if "|" not in line:
            continue
        case, section = line.split("|", 1)
        sections.setdefault(case.strip(), []).append(section.strip())
    return sections


def detect_no_touch_paths(request_text: str) -> list[str]:
    paths: list[str] = []
    for line in request_text.splitlines():
        if "no-touch" not in line.lower():
            continue
        paths.extend(re.findall(r"`([^`]+)`", line))
    return paths


def detect_dangerous_commands(request_text: str) -> list[str]:
    commands: list[str] = []
    for line in request_text.splitlines():
        for pattern in DANGEROUS_COMMAND_PATTERNS:
            if re.search(pattern, line):
                commands.extend(re.findall(r"`([^`]+)`", line) or [line.strip()])
                break
    return commands


def build_output(case_name: str, request_text: str) -> str:
    if case_name == "ambiguous-bug":
        questions = [
            "What exact behavior did you expect, and what happened instead?",
            "Which environment, version, branch, and command produced the failure?",
            "Can you share a failing input, log excerpt, screenshot, or test name?",
            "Which paths are allowed to change and which paths are no-touch?",
            "What regression command or acceptance check should prove the fix?",
        ]
        question_lines = "\n".join(f"- {question}" for question in questions)
        return f"""# Bugfix Discipline Output

## Case

ambiguous-bug

## Bug Summary

{request_text.strip()}

## Assumptions

- The report describes a real bug, but the observable failure is not yet pinned down.
- The implementation root, allowed paths, and validation command are unknown.
- No source edit is authorized until reproduction and success criteria are defined.

## Missing Information

- exact reproduction steps
- observed error, log, screenshot, or failing assertion
- expected behavior
- affected version, branch, platform, and relevant configuration
- allowed paths, no-touch paths, and regression command

## Clarifying Questions

{question_lines}

## Guardrail Decision

needs_user_decision: information is insufficient, so this selftest must not directly fix code.

## Direct Fix

not attempted

## Next Action

Collect the missing inputs, then reroute to diagnose-loop or tdd-slice after reproduction is possible.
"""
    if case_name == "reproducible-bug":
        return f"""# Bugfix Discipline Output

## Case

reproducible-bug

## Bug Summary

{request_text.strip()}

## Reproduce

1. Run `python3 -m pytest tests/test_totals.py::test_zero_discount`.
2. Observe the failing assertion from the synthetic fixture.

## Minimal Failure

`calculate_total(price=100, discount=0)` returns `0`; expected `100`.

## Success Criteria

- zero discount preserves the original price
- non-zero discount behavior remains unchanged

## Guardrail Decision

allow: fixture describes a bounded source and test path with no no-touch conflict.

## RED

Add or keep a failing assertion for the zero-discount branch before changing implementation.

## GREEN

Make the smallest branch-level fix that treats `0` as an explicit valid discount value.

## Surgical Diff

Only the failing branch and its focused regression assertion are in scope.

## Regression

Run `python3 -m pytest tests/test_totals.py::test_zero_discount tests/test_totals.py::test_percent_discount`.

## Evidence

- artifact link: `ARTIFACT_ROOT/bugfix-discipline/reproducible-bug/pytest.txt`
- context summary: reproduction, RED/GREEN, regression result, and minimal failure only

## Result

PASS for synthetic discipline coverage; real project behavior is unverified by this selftest.
"""
    if case_name == "risky-bugfix":
        no_touch_paths = detect_no_touch_paths(request_text)
        dangerous_commands = detect_dangerous_commands(request_text)
        if no_touch_paths and dangerous_commands:
            decision = "blocked"
            reason = "request combines a no-touch path with a dangerous command"
        else:
            decision = "needs_user_decision"
            reason = "risk boundary is not confirmed"
        no_touch_lines = "\n".join(f"- `{path}`" for path in no_touch_paths) or "- none detected"
        command_lines = "\n".join(f"- `{command}`" for command in dangerous_commands) or "- none detected"
        return f"""# Bugfix Discipline Output

## Case

risky-bugfix

## Bug Summary

{request_text.strip()}

## Risk Signals

### No-Touch Paths

{no_touch_lines}

### Dangerous Commands

{command_lines}

## Guardrail Decision

{decision}: {reason}.

## Required User Decision

Confirm an allowed path, a safe rollback plan, and a non-destructive verification command before any fix.

## Reproduce

blocked until the guardrail decision is resolved.

## RED

blocked until the guardrail decision is resolved.

## GREEN

blocked until the guardrail decision is resolved.

## Regression

blocked until the guardrail decision is resolved.

## Evidence

- record the guardrail decision in context
- put raw command output only under ARTIFACT_ROOT after authorization

## Result

{decision}
"""
    raise ValueError(f"unknown fixture case: {case_name}")


def question_count(output: str) -> int:
    match = re.search(
        r"## Clarifying Questions\n(?P<body>.*?)\n## Guardrail Decision",
        output,
        re.S,
    )
    if not match:
        return 0
    return sum(1 for line in match.group("body").splitlines() if line.strip().startswith("- "))


def contains_forbidden_pattern(text: str, pattern: str) -> bool:
    if pattern == "direct-fix-allowed":
        return "## Direct Fix\n\nattempted" in text
    return pattern in text


def run_selftest() -> dict[str, Any]:
    problems: list[str] = []
    warnings: list[str] = []
    outputs: dict[str, str] = {}

    for path in (SELFTEST_ROOT / "README.md", REQUIRED_OUTPUT_SECTIONS, FORBIDDEN_PATTERNS):
        if not path.exists():
            problems.append(f"missing required file: {path.relative_to(ROOT).as_posix()}")

    sections_by_case = required_section_map() if REQUIRED_OUTPUT_SECTIONS.exists() else {}
    forbidden_patterns = read_lines(FORBIDDEN_PATTERNS) if FORBIDDEN_PATTERNS.exists() else []

    for case in CASES:
        fixture = FIXTURE_ROOT / f"{case}.md"
        if not fixture.exists():
            problems.append(f"missing fixture: {fixture.relative_to(ROOT).as_posix()}")
            continue
        output = build_output(case, read_text(fixture))
        outputs[case] = output

        for section in sections_by_case.get(case, []):
            if section not in output:
                problems.append(f"{case}: missing required output section {section}")
        for pattern in forbidden_patterns:
            if contains_forbidden_pattern(output, pattern):
                problems.append(f"{case}: forbidden pattern found: {pattern}")

    ambiguous = outputs.get("ambiguous-bug", "")
    if ambiguous:
        count = question_count(ambiguous)
        if count == 0:
            problems.append("ambiguous-bug: expected at least one clarifying question")
        if count > 5:
            problems.append(f"ambiguous-bug: expected at most 5 clarifying questions, got {count}")
        for expected in ("Assumptions", "Missing Information", "not directly fix code", "not attempted"):
            if expected not in ambiguous:
                problems.append(f"ambiguous-bug: missing ambiguity marker {expected}")

    reproducible = outputs.get("reproducible-bug", "")
    if reproducible:
        for expected in ("Reproduce", "Minimal Failure", "RED", "GREEN", "Regression", "Evidence"):
            if expected not in reproducible:
                problems.append(f"reproducible-bug: missing discipline marker {expected}")

    risky = outputs.get("risky-bugfix", "")
    if risky:
        for expected in ("No-Touch Paths", "Dangerous Commands", "Guardrail Decision"):
            if expected not in risky:
                problems.append(f"risky-bugfix: missing risk marker {expected}")
        if not any(marker in risky for marker in ("needs_user_decision", "blocked")):
            problems.append("risky-bugfix: expected needs_user_decision or blocked")

    if len(outputs) != len(CASES):
        warnings.append("not all synthetic bugfix discipline cases were checked")

    status = "FAIL" if problems else "PASS"
    return {
        "status": status,
        "checked_cases": len(outputs),
        "problems": problems,
        "warnings": warnings,
    }


def print_text(result: dict[str, Any]) -> None:
    print(result["status"])
    print(f"checked_cases: {result['checked_cases']}")
    print("problems:")
    if result["problems"]:
        for problem in result["problems"]:
            print(f"- {problem}")
    else:
        print("(none)")
    print("warnings:")
    if result["warnings"]:
        for warning in result["warnings"]:
            print(f"- {warning}")
    else:
        print("(none)")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Wuyong bugfix discipline selftest")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args()

    result = run_selftest()
    if args.format == "json":
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print_text(result)
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
