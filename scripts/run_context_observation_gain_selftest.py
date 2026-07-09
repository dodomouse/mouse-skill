#!/usr/bin/env python3
"""Selftest for observation compression gain reporting."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import context_observation_gain as gain


SCRIPT = Path(__file__).resolve().parent / "context_observation_gain.py"


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def write_jsonl(path: Path, records: list[dict]) -> None:
    path.write_text(
        "".join(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n" for record in records),
        encoding="utf-8",
    )


def run_cli(args: list[str]) -> str:
    completed = subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        check=True,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    return completed.stdout


def sample_events(now: float) -> list[dict]:
    return [
        {
            "timestamp": now,
            "status": "compressed",
            "command": "git status --short",
            "command_family": "git",
            "compression_strategy": "stats_extraction",
            "original_length": 4000,
            "compressed_length": 400,
            "applied_rules": ["taxonomy:git-status"],
            "artifact_link": "ARTIFACT_ROOT/run-1/raw-output/git-status.txt",
            "context_write_allowed": True,
            "task": "123456",
            "project": "alpha",
        },
        {
            "timestamp": now,
            "status": "preserved_due_to_error",
            "command": "pytest -q --token secret-value",
            "compression_strategy": "failure_focus",
            "original_length": 1200,
            "compressed_length": 1100,
            "applied_rules": ["taxonomy:pytest"],
            "artifact_link": "ARTIFACT_ROOT/run-1/raw-output/pytest.txt",
            "context_write_allowed": True,
            "task_no": "123456",
            "project_slug": "alpha",
        },
        {
            "timestamp": now,
            "status": "blocked",
            "command": "custom-tool --dump",
            "compression_strategy": "unknown",
            "original_length": 8000,
            "compressed_length": 120,
            "applied_rules": [],
            "artifact_link": "ARTIFACT_ROOT/run-1/raw-output/custom.txt",
            "uncovered_big_output": True,
            "blocked_reason": "uncovered_big_output requires conservative rule proposal",
            "context_write_allowed": False,
            "task": "123456",
            "project": "alpha",
        },
        {
            "timestamp": now,
            "compression_status": "blocked",
            "command": "docker logs app",
            "compression_strategy": "deduplication",
            "original_length": 3000,
            "compressed_length": 300,
            "applied_rules": ["taxonomy:docker-logs"],
            "artifact_link": "",
            "blocked_reason": "artifact_link required before writing compressed observation to CONTEXT_ROOT",
            "context_write_allowed": False,
            "global_task_no": "999999",
            "project": "beta",
        },
        {
            "timestamp": now,
            "status": "compressed",
            "command": "eslint .",
            "compression_strategy": "group_by_pattern",
            "original_length": 1000,
            "compressed_length": 950,
            "applied_rules": ["low-eslint-rule"],
            "artifact_link": "ARTIFACT_ROOT/run-1/raw-output/eslint.txt",
            "context_write_allowed": True,
            "task": "123456",
            "project": "alpha",
        },
    ]


def run_selftest() -> dict:
    cases: list[str] = []
    with tempfile.TemporaryDirectory(prefix="context-observation-gain-") as tmp:
        root = Path(tmp)
        empty_log = root / "empty.jsonl"
        empty_log.write_text("", encoding="utf-8")
        empty_summary = json.loads(run_cli(["--event-log", str(empty_log), "--format", "json"]))
        assert_true(empty_summary["commands_observed"] == 0, "empty log should have zero commands")
        assert_true(empty_summary["estimated_saved_tokens"] == 0, "empty log should have zero saved tokens")
        cases.append("empty-event-log")

        now = time.time()
        event_log = root / "events.jsonl"
        write_jsonl(event_log, sample_events(now))
        summary = json.loads(run_cli(["--event-log", str(event_log), "--format", "json"]))
        assert_true(summary["commands_observed"] == 5, "json output should count all events")
        assert_true(summary["original_chars"] == 17200, "original char total mismatch")
        assert_true(summary["compressed_chars"] == 2870, "compressed char total mismatch")
        assert_true(summary["estimated_saved_tokens"] > 0, "compressed events should estimate savings")
        assert_true(summary["preserved_due_to_error_count"] == 1, "preserved_due_to_error count missing")
        assert_true(summary["uncovered_big_output_count"] == 1, "uncovered_big_output count missing")
        assert_true(summary["artifact_missing_count"] == 1, "artifact missing count missing")
        assert_true(any(item["rule"] == "low-eslint-rule" for item in summary["low_savings_rules"]), "low savings rule missing")
        assert_true("secret-value" not in json.dumps(summary), "secret leaked into gain report")
        cases.extend(
            [
                "compressed-event",
                "preserved-due-to-error-event",
                "uncovered-big-output-event",
                "artifact-missing-event",
                "low-savings-rule",
                "json-output",
                "secret-redaction",
            ]
        )

        markdown = run_cli(["--event-log", str(event_log), "--format", "markdown"])
        assert_true(markdown.startswith("# Observation Compression Gain"), "markdown title missing")
        assert_true("- commands_observed:" in markdown, "markdown commands_observed missing")
        assert_true("- estimated_saved_tokens:" in markdown, "markdown saved tokens missing")
        assert_true("- candidate_rule_proposals:" in markdown, "markdown proposals missing")
        cases.append("markdown-output")

        old_log = root / "old-and-new.jsonl"
        old_event = {
            "timestamp": now - 10 * 86400,
            "status": "compressed",
            "command": "git diff",
            "compression_strategy": "stats_extraction",
            "original_length": 4000,
            "compressed_length": 200,
            "applied_rules": ["old-rule"],
            "artifact_link": "ARTIFACT_ROOT/run-0/raw-output/git-diff.txt",
            "context_write_allowed": True,
            "task": "123456",
            "project": "alpha",
        }
        write_jsonl(old_log, [old_event, sample_events(now)[0]])
        since_summary = json.loads(run_cli(["--event-log", str(old_log), "--since", "1", "--format", "json"]))
        assert_true(since_summary["commands_observed"] == 1, "since filter should drop old events")
        assert_true("old-rule" not in json.dumps(since_summary), "old rule should not appear after since filter")
        cases.append("since-filter")

        task_summary = json.loads(run_cli(["--event-log", str(event_log), "--task", "123456", "--format", "json"]))
        assert_true(task_summary["commands_observed"] == 4, "task filter should include only task 123456")
        assert_true("docker logs app" not in json.dumps(task_summary), "non-target task command leaked into task filter")
        cases.append("task-filter")

        project_summary = json.loads(run_cli(["--event-log", str(event_log), "--project", "beta", "--format", "json"]))
        assert_true(project_summary["commands_observed"] == 1, "project filter should include only beta")
        cases.append("project-filter")

        raw_artifact = root / "raw-output.txt"
        raw_artifact.write_text("password=supersecret\n" + "raw line\n" * 20, encoding="utf-8")
        raw_event_log = root / "raw-event.jsonl"
        write_jsonl(
            raw_event_log,
            [
                {
                    "timestamp": now,
                    "status": "compressed",
                    "command": "cat raw-output.txt",
                    "compression_strategy": "text-filter",
                    "original_length": 0,
                    "compressed_length": 20,
                    "applied_rules": ["raw-read-check"],
                    "artifact_link": str(raw_artifact),
                    "context_write_allowed": True,
                }
            ],
        )
        metadata_only_summary = json.loads(run_cli(["--event-log", str(raw_event_log), "--format", "json"]))
        include_raw_summary = json.loads(run_cli(["--event-log", str(raw_event_log), "--include-raw", "--format", "json"]))
        assert_true(metadata_only_summary["original_chars"] == 0, "default path should not read raw artifact body")
        assert_true(include_raw_summary["original_chars"] > 0, "include-raw should read redacted local raw body for missing metadata")
        assert_true("supersecret" not in json.dumps(include_raw_summary), "include-raw leaked raw secret")
        cases.append("include-raw-explicit-redacted")

        context_root = root / "context"
        context_root.mkdir()
        (context_root / "runtime-output-ledger.md").write_text(
            "\n".join(
                [
                    "# Runtime Output Ledger",
                    "",
                    "- compression_status: compressed",
                    "- command: `git status --short`",
                    "- original_length: 400",
                    "- compressed_length: 40",
                    "- compression_strategy: stats_extraction",
                    "- applied_rules: taxonomy:git-status",
                    "- artifact_link: ARTIFACT_ROOT/run-2/raw-output/git-status.txt",
                    "- task: 654321",
                    "- project: gamma",
                ]
            ),
            encoding="utf-8",
        )
        ledger_summary = json.loads(run_cli(["--context-root", str(context_root), "--task", "654321", "--format", "json"]))
        assert_true(ledger_summary["commands_observed"] == 1, "runtime-output-ledger.md input was not parsed")
        assert_true(ledger_summary["estimated_saved_tokens"] > 0, "runtime ledger savings missing")
        cases.append("runtime-output-ledger-md")

    return {"status": "PASS", "checked_cases": cases, "problems": []}


def main() -> int:
    result = run_selftest()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
