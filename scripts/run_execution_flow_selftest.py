#!/usr/bin/env python3
"""Run the synthetic execution-skill document flow selftest."""

from __future__ import annotations

import argparse
import json
import shutil
import tempfile
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
SELFTEST_ROOT = ROOT / "selftests" / "execution-flow"
FIXTURE_ROOT = SELFTEST_ROOT / "fixture"
EXPECTED_ROOT = SELFTEST_ROOT / "expected"
REQUIRED_OUTPUTS_PATH = EXPECTED_ROOT / "required-outputs.txt"
FORBIDDEN_PATTERNS_PATH = EXPECTED_ROOT / "forbidden-patterns.txt"

RAW_EMBED_MARKERS = (
    "BEGIN RAW LOG",
    "BEGIN RAW JSON",
    "BEGIN RAW SCREENSHOT",
    "TRACE_DUMP",
    "BINARY_BLOB",
    "```json",
    "```log",
    "```trace",
)


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def read_lines(path: Path) -> list[str]:
    return [
        line.strip()
        for line in read_text(path).splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]


def ensure_fixture() -> list[str]:
    problems: list[str] = []
    required = [
        FIXTURE_ROOT / "task-card.md",
        FIXTURE_ROOT / "vertical-slice.md",
        FIXTURE_ROOT / "failing-test.md",
        FIXTURE_ROOT / "safe-action.md",
        FIXTURE_ROOT / "run-summary.md",
        FIXTURE_ROOT / "evidence-manifest.md",
        REQUIRED_OUTPUTS_PATH,
        FORBIDDEN_PATTERNS_PATH,
    ]
    for path in required:
        if not path.exists():
            problems.append(f"missing fixture file: {path.relative_to(ROOT).as_posix()}")
    return problems


def write_output(output_dir: Path, relative_path: str, content: str) -> None:
    path = output_dir / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content.strip() + "\n", encoding="utf-8")


def generate_outputs(output_dir: Path) -> None:
    task_card = read_text(FIXTURE_ROOT / "task-card.md").strip()
    vertical_slice = read_text(FIXTURE_ROOT / "vertical-slice.md").strip()
    failing_test = read_text(FIXTURE_ROOT / "failing-test.md").strip()
    safe_action = read_text(FIXTURE_ROOT / "safe-action.md").strip()
    run_summary = read_text(FIXTURE_ROOT / "run-summary.md").strip()
    evidence_manifest = read_text(FIXTURE_ROOT / "evidence-manifest.md").strip()

    write_output(
        output_dir,
        "00-guardrails/guardrail-decision.md",
        f"""
        # Guardrail Decision

        ## Command Or Action

        {safe_action}

        ## Scope

        Synthetic documentation output only.

        ## Allowed Paths

        - /tmp/wuyong-execution-synthetic/output

        ## No-Touch Paths

        - /tmp/wuyong-execution-synthetic/forbidden

        ## Risk Classification

        low: deterministic dry-run writes only to a temporary synthetic output directory.

        ## Decision

        allow

        ## Required User Confirmation

        none

        ## Evidence

        Guardrail decision is based on fixture path boundaries and symbolic artifact links.
        """,
    )

    write_output(
        output_dir,
        "10-test-evidence/regression-report.md",
        f"""
        # Regression Test Report

        ## Slice

        {vertical_slice}

        ## Failure Signal

        {failing_test}

        ## Minimal Fix

        The synthetic runner contract is changed from `missing_result` to `passed_or_failed`.

        ## Scope Check

        Names are normalized to synthetic check runner and no scope is expanded.

        ## Verification Commands

        - `python3 scripts/run_execution_flow_selftest.py`

        ## Evidence

        - `ARTIFACT_ROOT/SYN-EXEC/report.txt`
        - `CONTEXT_ROOT/synthetic-execution-flow/30-evidence/evidence-review.md`

        ## Result

        pass for deterministic document generation; unverified for real project behavior.

        ## Blockers

        none for synthetic flow.

        ## Next Minimal Action

        Attach a real runner only in an authorized project-specific task.
        """,
    )

    write_output(
        output_dir,
        "20-diagnose/diagnosis-report.md",
        f"""
        # Diagnosis Report

        ## Failure Summary

        The synthetic failing test starts with `missing_result`.

        ## Reproduction

        Reproduction is represented by fixture input, not by real project execution.

        ## Minimal Case

        A single target name should return passed or failed and link evidence.

        ## Classification

        test-fixture for the synthetic failure signal; unknown for any real project behavior.

        ## Hypotheses

        1. The expected result status is missing from the synthetic runner contract.
        2. The evidence manifest link shape is absent.

        ## Observations

        {evidence_manifest}

        ## Fix

        Document the expected `passed_or_failed` status and symbolic manifest link.

        ## Regression

        `python3 scripts/run_execution_flow_selftest.py` regenerates and checks all required documents.

        ## Evidence

        Symbolic artifact path: `ARTIFACT_ROOT/SYN-EXEC/report.txt`.

        ## Result

        pass for the dry-run document contract; unverified for real code.

        ## Remaining Risk

        Real implementation behavior is outside this synthetic selftest.
        """,
    )

    write_output(
        output_dir,
        "30-evidence/evidence-review.md",
        """
        # Evidence Review

        ## ARTIFACT_ROOT

        - `ARTIFACT_ROOT/SYN-EXEC/report.txt`
        - `ARTIFACT_ROOT/SYN-EXEC/diagnosis.txt`

        ## CONTEXT_ROOT

        - `CONTEXT_ROOT/synthetic-execution-flow/10-test-evidence/regression-report.md`
        - `CONTEXT_ROOT/synthetic-execution-flow/20-diagnose/diagnosis-report.md`

        ## Status Split

        - pass: required Markdown outputs exist.
        - partial: real project behavior is intentionally outside scope.
        - blocked: missing fixture files would block this selftest.
        - unverified: external runtime behavior is not verified.

        ## Review

        Markdown context contains summary, manifest links, commands, hashes, and conclusions only.
        """,
    )

    write_output(
        output_dir,
        "40-knowledge/knowledge-distillation.md",
        f"""
        # Knowledge Distillation

        ## Sources

        {run_summary}

        ## verified

        - The synthetic execution flow can generate guardrail, regression, root-cause, evidence, knowledge, and audit documents.
        - Required output validation is deterministic.

        ## assumptions

        - Real Worker execution can map the same document sequence onto project-specific tasks after authorization.

        ## not-knowledge

        - Fixture wording.
        - Temporary output directory.
        - Synthetic status labels that do not prove real project behavior.

        ## evidence links

        - `30-evidence/evidence-review.md`
        - `50-audit/execution-flow-audit.md`

        ## Safety Notes

        synthetic

        ## Proposed Knowledge Root

        none; this selftest only produces a proposal-style document.

        ## Blockers

        none

        ## review required

        Review with `wuyong-knowledge-router` before any real knowledge write.
        """,
    )

    write_output(
        output_dir,
        "50-audit/execution-flow-audit.md",
        f"""
        # Execution Flow Audit

        ## Flow

        operation-guardrails -> native-test-rule -> native-debug-rule -> evidence-guardian -> knowledge-distiller -> skill-auditor

        ## Task Card

        {task_card}

        ## Checks

        - required outputs exist
        - forbidden patterns absent
        - guardrail decision has allowed paths, no-touch paths, and risk classification
        - regression report has failure signal, minimal fix, scope check, verification, evidence, and result
        - diagnosis report has reproduction, minimal case, classification, hypotheses, observations, and regression
        - evidence review separates pass, partial, blocked, and unverified
        - knowledge distillation separates verified, assumptions, and not-knowledge

        ## Result

        pass for synthetic execution flow document generation.
        """,
    )


def check_required_outputs(output_dir: Path, required_outputs: list[str], problems: list[str]) -> list[str]:
    checked: list[str] = []
    for relative in required_outputs:
        path = output_dir / relative
        checked.append(relative)
        if not path.exists():
            problems.append(f"missing required output: {relative}")
    return checked


def check_forbidden_patterns(output_dir: Path, forbidden_patterns: list[str], problems: list[str]) -> None:
    for path in sorted(output_dir.rglob("*.md")):
        text = read_text(path)
        for pattern in forbidden_patterns:
            if pattern in text:
                problems.append(f"{path.relative_to(output_dir).as_posix()}: forbidden pattern found: {pattern}")


def require_contains(
    output_dir: Path,
    relative: str,
    needles: list[str],
    problems: list[str],
    case_sensitive: bool = False,
) -> None:
    path = output_dir / relative
    if not path.exists():
        return
    text = read_text(path)
    haystack = text if case_sensitive else text.lower()
    for needle in needles:
        target = needle if case_sensitive else needle.lower()
        if target not in haystack:
            problems.append(f"{relative}: missing required text: {needle}")


def check_raw_payloads(output_dir: Path, problems: list[str]) -> None:
    for path in sorted(output_dir.rglob("*.md")):
        text = read_text(path)
        for marker in RAW_EMBED_MARKERS:
            if marker in text:
                problems.append(f"{path.relative_to(output_dir).as_posix()}: raw payload marker found: {marker}")


def validate_outputs(output_dir: Path) -> tuple[list[str], list[str], list[str]]:
    problems: list[str] = []
    warnings: list[str] = []
    required_outputs = read_lines(REQUIRED_OUTPUTS_PATH)
    forbidden_patterns = read_lines(FORBIDDEN_PATTERNS_PATH)
    checked_files = check_required_outputs(output_dir, required_outputs, problems)

    check_forbidden_patterns(output_dir, forbidden_patterns, problems)
    check_raw_payloads(output_dir, problems)
    require_contains(
        output_dir,
        "00-guardrails/guardrail-decision.md",
        ["allow", "allowed paths", "no-touch paths", "risk classification"],
        problems,
    )
    require_contains(
        output_dir,
        "10-test-evidence/regression-report.md",
        ["Failure Signal", "Minimal Fix", "Scope Check", "Verification Commands", "Evidence", "Result"],
        problems,
    )
    require_contains(
        output_dir,
        "20-diagnose/diagnosis-report.md",
        ["Reproduction", "Minimal Case", "Classification", "Hypotheses", "Observations", "Regression"],
        problems,
    )
    require_contains(
        output_dir,
        "30-evidence/evidence-review.md",
        ["pass", "partial", "blocked", "unverified", "ARTIFACT_ROOT", "CONTEXT_ROOT"],
        problems,
    )
    require_contains(
        output_dir,
        "40-knowledge/knowledge-distillation.md",
        ["verified", "assumptions", "not-knowledge", "evidence links", "review required"],
        problems,
    )
    return checked_files, problems, warnings


def run_selftest(keep_output: bool = False) -> dict[str, Any]:
    fixture_problems = ensure_fixture()
    output_dir = Path(tempfile.mkdtemp(prefix="wuyong-execution-flow-"))
    checked_files: list[str] = []
    problems: list[str] = list(fixture_problems)
    warnings: list[str] = []

    try:
        if not problems:
            generate_outputs(output_dir)
            checked_files, output_problems, output_warnings = validate_outputs(output_dir)
            problems.extend(output_problems)
            warnings.extend(output_warnings)
        status = "FAIL" if problems else "PASS"
        if not keep_output:
            shutil.rmtree(output_dir, ignore_errors=True)
            warnings.append("temporary output directory was removed; rerun with --keep-output to inspect files")
        return {
            "status": status,
            "output_dir": str(output_dir) + ("" if keep_output else " (cleaned)"),
            "checked_files": checked_files,
            "problems": problems,
            "warnings": warnings,
        }
    except Exception:
        if not keep_output:
            shutil.rmtree(output_dir, ignore_errors=True)
        raise


def print_text(result: dict[str, Any]) -> None:
    print(result["status"])
    print(f"output_dir: {result['output_dir']}")
    print(f"checked_files: {len(result['checked_files'])}")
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
    parser = argparse.ArgumentParser(description="Run Wuyong synthetic execution flow selftest")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--keep-output", action="store_true")
    args = parser.parse_args()

    result = run_selftest(keep_output=args.keep_output)
    if args.format == "json":
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print_text(result)
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
