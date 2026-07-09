#!/usr/bin/env python3
"""Selftest for habit closeout output contract validation."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from habit_closeout_contract import validate_habit_closeout_text


ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "habit_closeout_contract.py"


GOOD_FULL_CLOSEOUT = """
Habit Mode Status
habit_mode: wuyong-habit-full
agent_spawn_status: satisfied
spawned_agent_count: 5
agent_evidence:
- role: Planner / Orchestrator
  runtime_agent_id: a1
  status: completed
  one_line_result: ok

Progress Status
progress_percent: 100
progress_update_max_interval_seconds: 30
progress-cadence: every about 30 seconds; post-tool-return update emitted before analysis or closeout
first_progress_update: emitted
recurring_progress_update: emitted
long_wait_after_tool_return: emitted-before-analysis
blocked_or_partial_progress: reported-when-applicable
final_time_report: total elapsed time and Beijing time in YYYY-MM-DD HH:mm:ss CST

Context Budget Status
mode: compact

Context Compression Status
status: metadata-only

Transcript Overlay Status
transcript_overlay_enabled=false
transcript_overlay_allowed=false
transcript_overlay_policy=disabled_no_override

Agent Cleanup Gate
cleanup_phase: end_of_task
agent_cleanup_status: satisfied
agent_inventory_status: provided
inventory_source: task_record_agent_evidence
current_run_agent_ids: [a1, a2, a3, a4, a5]
closed_agent_ids: [a1, a2, a3, a4, a5]
remaining_current_run_agent_ids: []
completion_allowed: true
cleanup_blockers: []
closed_agent_count: 5
remaining_agent_count: 0

Token / Context Savings Metrics
token_metric_status: unavailable
metric_source:
  - codex_context/runtime-output-ledger.jsonl
  - codex_context/runtime-output-ledger.md
commands_observed: 0
estimated_input_tokens: 0
estimated_output_tokens: 0
estimated_saved_tokens: 0
savings_pct: 0.0
preserved_due_to_error_count: 0
uncovered_big_output_count: 0
artifact_missing_count: 0
estimate_note: estimated tokens = ceil(chars / 4); this is not an exact tokenizer
privacy_policy: metadata-only, telemetry disabled, network not-used, raw_artifact_body not-read-by-default
blocked_reason:
unavailable_reason: no readable metadata source found

总耗时: 3 分钟
北京时间: 2026-05-18 16:18:01 CST
"""


BAD_FINAL_ONLY_CLOSEOUT = """
Summary
已完成修复。

Validation
python3 scripts/run_all_checks.py --mode quick --format json --summary-only PASS
"""


def main() -> int:
    problems: list[str] = []
    cases: list[str] = []

    good = validate_habit_closeout_text(GOOD_FULL_CLOSEOUT, habit_mode="wuyong-habit-full")
    if good["status"] != "PASS":
        problems.append(f"valid full closeout must pass: {good}")
    cases.append("valid-full-closeout")

    bad = validate_habit_closeout_text(BAD_FINAL_ONLY_CLOSEOUT, habit_mode="wuyong-habit-full")
    if bad["status"] != "FAIL":
        problems.append("final-only closeout without habit/token fields must fail")
    for field in ("Habit Mode Status", "token_metric_status", "总耗时", "北京时间"):
        if field not in bad["missing_fields"]:
            problems.append(f"missing field not reported: {field}")
    cases.append("final-only-closeout-fails")

    negative_replacements = [
        (
            "progress-cadence-required",
            "progress-cadence: every about 30 seconds; post-tool-return update emitted before analysis or closeout",
            "",
            "progress-cadence",
        ),
        (
            "progress-interval-max-30",
            "progress_update_max_interval_seconds: 30",
            "progress_update_max_interval_seconds: 31",
            "progress_update_max_interval_seconds",
        ),
        (
            "long-wait-progress-required",
            "long_wait_after_tool_return: emitted-before-analysis",
            "long_wait_after_tool_return: missing",
            "long_wait_after_tool_return",
        ),
        (
            "current-run-agent-inventory-required",
            "current_run_agent_ids: [a1, a2, a3, a4, a5]",
            "",
            "current_run_agent_ids",
        ),
        (
            "remaining-current-run-agents-empty",
            "remaining_current_run_agent_ids: []",
            "remaining_current_run_agent_ids: [a2]",
            "remaining_current_run_agent_ids",
        ),
        (
            "remaining-agent-count-zero",
            "remaining_agent_count: 0",
            "remaining_agent_count: 1",
            "remaining_agent_count",
        ),
        (
            "remaining-agent-count-not-unknown",
            "remaining_agent_count: 0",
            "remaining_agent_count: unknown",
            "remaining_agent_count",
        ),
        (
            "cleanup-blockers-empty",
            "cleanup_blockers: []",
            "cleanup_blockers: [close_agent unavailable]",
            "cleanup_blockers",
        ),
        (
            "completion-allowed-required",
            "completion_allowed: true",
            "completion_allowed: false",
            "completion_allowed",
        ),
        (
            "cleanup-phase-end-of-task",
            "cleanup_phase: end_of_task",
            "cleanup_phase: preflight",
            "cleanup_phase",
        ),
        (
            "agent-inventory-provided",
            "agent_inventory_status: provided",
            "agent_inventory_status: missing",
            "agent_inventory_status",
        ),
        (
            "partial-cleanup-fails",
            "agent_cleanup_status: satisfied",
            "agent_cleanup_status: partial",
            "agent_cleanup_status",
        ),
        (
            "closed-agents-cover-current",
            "closed_agent_ids: [a1, a2, a3, a4, a5]",
            "closed_agent_ids: [a1, a2, a3, a4]",
            "closed_agent_ids",
        ),
    ]
    for case_name, old, new, expected_problem_fragment in negative_replacements:
        mutated = GOOD_FULL_CLOSEOUT.replace(old, new)
        result = validate_habit_closeout_text(mutated, habit_mode="wuyong-habit-full")
        if result["status"] != "FAIL" or not any(expected_problem_fragment in item for item in result["problems"] + result["missing_fields"]):
            problems.append(f"{case_name} must fail with {expected_problem_fragment}: {result}")
        cases.append(case_name)

    missing_unavailable_reason = GOOD_FULL_CLOSEOUT.replace("unavailable_reason: no readable metadata source found", "")
    unavailable = validate_habit_closeout_text(missing_unavailable_reason, habit_mode="wuyong-habit-full")
    if unavailable["status"] != "FAIL" or "unavailable_reason" not in unavailable["missing_fields"]:
        problems.append("unavailable token metric status must require unavailable_reason")
    cases.append("unavailable-reason-required")

    bad_time = GOOD_FULL_CLOSEOUT.replace("2026-05-18 16:18:01 CST", "2026/05/18 16:18")
    time_result = validate_habit_closeout_text(bad_time, habit_mode="wuyong-habit-full")
    if time_result["status"] != "FAIL" or time_result["beijing_time_format_ok"] is not False:
        problems.append("full closeout must require YYYY-MM-DD HH:mm:ss CST time")
    cases.append("beijing-time-format-required")

    with tempfile.TemporaryDirectory(prefix="habit-closeout-contract-bad-") as tmp:
        path = Path(tmp) / "bad-closeout.md"
        path.write_text(GOOD_FULL_CLOSEOUT.replace("completion_allowed: true", "completion_allowed: false"), encoding="utf-8")
        completed = subprocess.run(
            [sys.executable, str(SCRIPT), "--input", str(path), "--habit-mode", "wuyong-habit-full", "--format", "json"],
            cwd=ROOT,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            check=False,
        )
        if completed.returncode == 0:
            problems.append("CLI invalid full closeout must fail")
        cases.append("cli-input-fail")

    with tempfile.TemporaryDirectory(prefix="habit-closeout-contract-") as tmp:
        path = Path(tmp) / "closeout.md"
        path.write_text(GOOD_FULL_CLOSEOUT, encoding="utf-8")
        completed = subprocess.run(
            [sys.executable, str(SCRIPT), "--input", str(path), "--habit-mode", "wuyong-habit-full", "--format", "json"],
            cwd=ROOT,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            check=False,
        )
        if completed.returncode != 0:
            problems.append(f"CLI valid full closeout failed: rc={completed.returncode} stderr={completed.stderr}")
        else:
            payload = json.loads(completed.stdout)
            if payload.get("status") != "PASS":
                problems.append(f"CLI valid full closeout status was not PASS: {payload}")
        cases.append("cli-input-pass")

    result = {"status": "PASS" if not problems else "FAIL", "checked_cases": cases, "problems": problems}
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
