#!/usr/bin/env python3
"""Validate deterministic synthetic closeout sync checkpoints."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
SELFTEST_ROOT = ROOT / "selftests" / "closeout-sync"
FIXTURE_ROOT = SELFTEST_ROOT / "fixtures"
EXPECTED_ROOT = SELFTEST_ROOT / "expected"
REQUIRED_SECTIONS = EXPECTED_ROOT / "required-output-sections.txt"
FORBIDDEN_PATTERNS = EXPECTED_ROOT / "forbidden-patterns.txt"

CASES = (
    "feature-complete",
    "bugfix-complete",
    "stale-docs-detected",
    "final-deliverable-requires-project-persistence",
)


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def read_lines(path: Path, skip_comments: bool = True) -> list[str]:
    return [
        line.strip()
        for line in read_text(path).splitlines()
        if line.strip() and not (skip_comments and line.strip().startswith("#"))
    ]


def write_options() -> str:
    return """请选择收尾写入方式：

1. 只输出收尾报告，不写文件
   适合你先人工确认。

2. 同步任务运行记录
   写 CONTEXT_ROOT runtime-output-ledger / run summary / handoff / evidence manifest，更新 ARTIFACT_ROOT artifact-manifest，并生成 KNOWLEDGE_ROOT proposal-only 记录；不直接写 verified knowledge。

3. 生成文档同步 proposal
   不直接改 README / AGENTS.md / docs，只列建议。

4. 允许更新项目 Markdown
   仅在 allowed paths 内更新 README / AGENTS.md / docs，删除或大改仍需单独确认。"""


def base_report(case_name: str, fixture_text: str, body: str) -> str:
    return f"""# Closeout Sync Report

## 1. 本阶段完成了什么

{fixture_text.strip()}

## 2. 实际改动

{body}

## 3. 证据与 artifact

- evidence manifest: /tmp/wuyong-synthetic/context/evidence-manifest.md
- ARTIFACT_ROOT: checked for artifact links only.
- raw evidence: kept out of Markdown-only context.

## 4. 已检查文件

- README.md: checked
- AGENTS.md: checked
- CLAUDE.md: checked if present
- docs/: checked
- CONTEXT_ROOT summary / handoff / manifest: checked
- ARTIFACT_ROOT artifact links: checked
- KNOWLEDGE_ROOT proposal: checked

## 5. 需要更新的文档

- status values: updated / unchanged / needs-review / blocked

## 6. 不需要更新的文档

- unchanged items are listed when no sync is needed.

## 7. AGENTS.md / CLAUDE.md 同步建议

- Record agent-facing route or environment notes only when verified.

## 8. README / docs 同步建议

- Generate Docs Sync Proposal before project Markdown writes.

## 9. CONTEXT_ROOT 更新

- Proposed summary, handoff, evidence manifest and artifact links only.

## 10. KNOWLEDGE_ROOT proposal

- Generate knowledge-update-proposal only; verified knowledge requires review.

## 10.1 Knowledge Sink Status

- knowledge_sink_status: blocked
- knowledge_root:
- knowledge_root_source: missing
- current_profile_codex_home: synthetic CODEX_HOME
- current_task_context_root: synthetic TASK_CONTEXT_ROOT
- root_defaults_status: missing
- profile_split_detected: false
- context_root: /tmp/wuyong-synthetic/context
- context_root_status: ready
- context_proposal_path: /tmp/wuyong-synthetic/context/knowledge-update-proposal.md
- knowledge_root_proposal_path:
- knowledge_candidate_count: 1
- verified_candidate_count: 0
- assumptions_count: 1
- not_knowledge_count: 0
- proposal_written: false
- verified_write_performed: false
- promotion_requires_user_confirmation: true
- blocked_reason: KNOWLEDGE_ROOT missing in shared task context root defaults
- next_safe_action: run root-defaults doctor or keep proposal in CONTEXT_ROOT after authorization

## 10.5 Runtime Output Sync Gate

- runtime-output-ledger.md: checked for this stage.
- run runtime-output-sync.md: checked for this stage.
- ARTIFACT_ROOT artifact-manifest.json: checked for raw evidence metadata.
- KNOWLEDGE_ROOT proposal-only record or blocked reason: checked.
- taco_cleaning_status: checked before CONTEXT_ROOT or KNOWLEDGE_ROOT proposal writes.

## 10.6 Token / Context Savings Metrics Gate

- token_metric_status: not_needed
- metric_source: current-turn-metadata
- commands_observed: 1
- estimated_input_tokens: 0
- estimated_output_tokens: 0
- estimated_saved_tokens: 0
- savings_pct: 0.0
- preserved_due_to_error_count: 0
- uncovered_big_output_count: 0
- artifact_missing_count: 0
- estimate_note: estimated tokens = ceil(chars / 4); not exact tokenizer
- privacy_policy: metadata-only, telemetry disabled, network not-used, raw_artifact_body not-read-by-default
- gate_command: python3 scripts/token_savings_closeout_gate.py --observed-command closeout-sync-selftest --format json
- blocked_reason:
- unavailable_reason:

## 11. 删除 / 过期信息处理

- Do not remove or rewrite stale docs without a separate numbered confirmation.

## 12. 风险与未处理项

- blocked items remain blocked until path, evidence, or permission is clear.

## 13. 收尾写入选项

{write_options()}

## 14. 下一步建议

- Default to option 1 or option 3 when the user has not approved writes.
"""


def build_output(case_name: str, request_text: str) -> str:
    if case_name == "feature-complete":
        return base_report(
            case_name,
            request_text,
            """- Completed feature slice: updated.
- README/docs/AGENTS context check: needs-review until user approves project Markdown updates.
- CONTEXT_ROOT: proposal for run summary and handoff.
- KNOWLEDGE_ROOT proposal: candidate only.""",
        )
    if case_name == "bugfix-complete":
        return base_report(
            case_name,
            request_text,
            """- Bugfix report: updated.
- Regression evidence: linked through evidence manifest.
- CONTEXT_ROOT: proposed bugfix handoff and run summary.
- KNOWLEDGE_ROOT proposal: candidate lesson with assumptions separated from verified facts.""",
        )
    if case_name == "stale-docs-detected":
        return base_report(
            case_name,
            request_text,
            """- Stale docs detected: needs-review.
- README/docs route notes: blocked until user confirms the preferred target file.
- AGENTS.md route list: needs-review.
- No docs removal or broad rewrite is performed in the synthetic report.""",
        )
    if case_name == "final-deliverable-requires-project-persistence":
        return base_report(
            case_name,
            request_text,
            """- Final deliverable exists outside the project root: checked.
- Final Output Persistence Gate: blocked until project-local context and artifact records are updated.
- final_output_artifact_copies: required before final response.
- required_context_files: run-summary.md, resume-packet.md, artifact-links.md, evidence-manifest.md, runtime-output-ledger.md or runtime-output-ledger.jsonl, runtime-output-sync.md.
- required_artifact_files: final deliverable copy or artifact link plus readable artifact manifest.
- task_id/run_id persistence: required even when no 6-digit task number was allocated.""",
        )
    raise ValueError(f"unknown fixture case: {case_name}")


def contains_forbidden_pattern(text: str, pattern: str) -> bool:
    if pattern == "sk-":
        return re.search(r"(?<![A-Za-z])sk-[A-Za-z0-9]", text) is not None
    return pattern in text


def assert_contains(output: str, case: str, markers: tuple[str, ...], problems: list[str]) -> None:
    for marker in markers:
        if marker not in output:
            problems.append(f"{case}: missing output marker {marker}")


def run_selftest() -> dict[str, Any]:
    problems: list[str] = []
    warnings: list[str] = []
    outputs: dict[str, str] = {}

    for path in (SELFTEST_ROOT / "README.md", REQUIRED_SECTIONS, FORBIDDEN_PATTERNS):
        if not path.exists():
            problems.append(f"missing required file: {path.relative_to(ROOT).as_posix()}")

    required_sections = read_lines(REQUIRED_SECTIONS, skip_comments=False) if REQUIRED_SECTIONS.exists() else []
    forbidden_patterns = read_lines(FORBIDDEN_PATTERNS) if FORBIDDEN_PATTERNS.exists() else []

    source_contracts = {
        "wizard-skill": read_text(ROOT / "wuyong-task-wizard" / "SKILL.md"),
        "wizard-output-template": read_text(ROOT / "wuyong-task-wizard" / "templates" / "task-wizard-output-template.md"),
        "task-wizard-prompt-pack": read_text(ROOT / "prompt-packs" / "task-wizard.md"),
        "closeout-module": read_text(ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-closeout-sync" / "MODULE.md"),
        "closeout-sync-matrix": read_text(ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-closeout-sync" / "references" / "sync-matrix.md"),
        "closeout-routing": read_text(ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-closeout-sync" / "references" / "closeout-routing.md"),
    }
    required_source_markers = {
        "wizard-skill": (
            "Final Output Persistence Gate",
            "final_output_artifact_copies",
            "required_context_files",
            "required_artifact_files",
            "没有 6 位任务编号不豁免项目级 task_id/run_id 持久化",
            "最终交付物副本",
            "final_response_allowed: false",
        ),
        "wizard-output-template": (
            "Final Output Persistence Gate",
            "final_output_artifact_copies",
            "required_context_files",
            "required_artifact_files",
            "final_response_allowed: true / false",
        ),
        "task-wizard-prompt-pack": (
            "Final Output Persistence Gate",
            "final_output_artifact_copies",
            "required_context_files",
            "required_artifact_files",
            "没有 6 位任务编号不豁免项目级 task_id/run_id 持久化",
            "final_response_allowed: false",
        ),
        "closeout-module": (
            "Final Output Persistence Gate",
            "final_output_artifact_copies",
            "required_context_files",
            "required_artifact_files",
            "没有 6 位任务编号不豁免项目级 task_id/run_id 持久化",
            "final_response_allowed: false",
        ),
        "closeout-sync-matrix": (
            "Final Output Persistence Gate",
            "final_output_artifact_copies",
            "required_context_files",
            "required_artifact_files",
            "最终交付物副本",
            "final_response_allowed: false",
        ),
        "closeout-routing": (
            "Final Output Persistence Gate",
            "artifact copy/link",
            "context required files",
            "final_response_allowed: false",
        ),
    }
    for source_name, markers in required_source_markers.items():
        source_text = source_contracts[source_name]
        for marker in markers:
            if marker not in source_text:
                problems.append(f"{source_name}: missing final-output persistence marker: {marker}")
    for case in CASES:
        fixture = FIXTURE_ROOT / f"{case}.md"
        if not fixture.exists():
            problems.append(f"missing fixture: {fixture.relative_to(ROOT).as_posix()}")
            continue
        output = build_output(case, read_text(fixture))
        outputs[case] = output
        for section in required_sections:
            if section not in output:
                problems.append(f"{case}: missing output section {section}")
        for pattern in forbidden_patterns:
            if pattern and contains_forbidden_pattern(output, pattern):
                problems.append(f"{case}: forbidden pattern found: {pattern}")

    feature = outputs.get("feature-complete", "")
    if feature:
        assert_contains(
            feature,
            "feature-complete",
            (
                "README/docs/AGENTS context check",
                "CONTEXT_ROOT",
                "KNOWLEDGE_ROOT proposal",
                "Knowledge Sink Status",
                "Token / Context Savings Metrics Gate",
                "token_metric_status: not_needed",
                "verified_write_performed: false",
                "Docs Sync Proposal",
            ),
            problems,
        )

    bugfix = outputs.get("bugfix-complete", "")
    if bugfix:
        assert_contains(
            bugfix,
            "bugfix-complete",
            (
                "Bugfix report",
                "evidence manifest",
                "bugfix handoff",
                "knowledge-update-proposal",
                "Token / Context Savings Metrics Gate",
                "KNOWLEDGE_ROOT missing in shared task context root defaults",
            ),
            problems,
        )

    for case, output in outputs.items():
        if "knowledge_sink_status: synced" in output or "knowledge_sink_status: pass" in output:
            problems.append(f"{case}: Knowledge Sink Status must not claim synced/pass")
        if "proposal_written: true" in output and "verified_write_performed: false" not in output:
            problems.append(f"{case}: proposal output must keep verified_write_performed=false")

    stale = outputs.get("stale-docs-detected", "")
    if stale:
        assert_contains(
            stale,
            "stale-docs-detected",
            (
                "Stale docs detected: needs-review",
                "blocked until user confirms",
                "No docs removal or broad rewrite",
            ),
            problems,
        )

    final_deliverable = outputs.get("final-deliverable-requires-project-persistence", "")
    if final_deliverable:
        assert_contains(
            final_deliverable,
            "final-deliverable-requires-project-persistence",
            (
                "Final Output Persistence Gate: blocked",
                "final_output_artifact_copies: required",
                "required_context_files",
                "required_artifact_files",
                "task_id/run_id persistence: required even when no 6-digit task number was allocated",
            ),
            problems,
        )

    if len(outputs) != len(CASES):
        warnings.append("not all closeout sync cases were checked")

    return {
        "status": "FAIL" if problems else "PASS",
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
    parser = argparse.ArgumentParser(description="Run Wuyong closeout sync selftest")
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
