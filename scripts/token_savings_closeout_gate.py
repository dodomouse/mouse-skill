#!/usr/bin/env python3
"""Closeout gate for metadata-only token/context savings metrics."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import context_observation_gain as gain


ESTIMATE_NOTE = "estimated tokens = ceil(chars / 4); this is not an exact tokenizer"
PRIVACY_POLICY = {
    "telemetry": "disabled",
    "network": "not-used",
    "raw_artifact_body": "not-read-by-default",
}
METADATA_STATUSES = {
    "blocked",
    "compressed",
    "needs_full_output",
    "preserved_due_to_error",
    "uncovered_big_output",
}


def observed_command_count(observed_commands: list[str] | None) -> int:
    return sum(1 for command in observed_commands or [] if str(command).strip())


def dedupe_text(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        text = str(value).strip()
        if not text or text in seen:
            continue
        seen.add(text)
        result.append(text)
    return result


def base_result(
    status: str,
    *,
    metric_source: list[str] | None = None,
    blocked_reason: str = "",
    unavailable_reason: str = "",
) -> dict[str, Any]:
    return {
        "token_metric_status": status,
        "metric_source": metric_source or [],
        "commands_observed": 0,
        "estimated_input_tokens": 0,
        "estimated_output_tokens": 0,
        "estimated_saved_tokens": 0,
        "savings_pct": 0.0,
        "preserved_due_to_error_count": 0,
        "uncovered_big_output_count": 0,
        "artifact_missing_count": 0,
        "estimate_note": ESTIMATE_NOTE,
        "privacy_policy": PRIVACY_POLICY,
        "blocked_reason": blocked_reason,
        "unavailable_reason": unavailable_reason,
    }


def observed_command_fallback_result(
    *,
    observed_commands: list[str] | None,
    fallback_source: str,
    planned_sources: list[str] | None = None,
) -> dict[str, Any]:
    result = base_result(
        "not_needed",
        metric_source=dedupe_text([fallback_source, *(planned_sources or [])]),
    )
    result["commands_observed"] = observed_command_count(observed_commands)
    return result


def source_specs(
    *,
    event_logs: list[str] | None,
    runtime_ledgers: list[str] | None,
    context_root: str,
) -> list[tuple[str, Path, bool]]:
    specs: list[tuple[str, Path, bool]] = []
    for event_log in event_logs or []:
        specs.append(("event-log", Path(event_log), True))
    for runtime_ledger in runtime_ledgers or []:
        specs.append(("runtime-ledger", Path(runtime_ledger), True))
    if not specs and context_root:
        root = Path(context_root)
        specs.extend(
            [
                ("runtime-ledger", root / "runtime-output-ledger.jsonl", False),
                ("runtime-ledger", root / "runtime-output-ledger.md", False),
            ]
        )
    return specs


def assert_jsonl_parseable(path: Path) -> None:
    for line_no, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        try:
            value = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}: invalid JSONL at line {line_no}: {exc.msg}") from exc
        if not isinstance(value, dict):
            raise ValueError(f"{path}: JSONL line {line_no} must be an object")


def readable_sources(specs: list[tuple[str, Path, bool]]) -> list[tuple[str, Path]]:
    present: list[tuple[str, Path]] = []
    for source_type, path, required in specs:
        if not path.exists():
            if required:
                raise FileNotFoundError(f"{path}: metadata source not found")
            continue
        if not path.is_file():
            raise ValueError(f"{path}: metadata source is not a file")
        if path.suffix == ".jsonl" or source_type == "event-log":
            assert_jsonl_parseable(path)
        else:
            path.read_text(encoding="utf-8", errors="replace")
        present.append((source_type, path))
    return present


def has_metric_metadata(event: dict[str, Any]) -> bool:
    if str(event.get("status") or "") in METADATA_STATUSES:
        return True
    return any(
        int(event.get(field, 0) or 0) > 0
        for field in (
            "original_chars",
            "compressed_chars",
            "estimated_input_tokens",
            "estimated_output_tokens",
            "estimated_saved_tokens",
        )
    )


def evaluate_token_savings_closeout_gate(
    *,
    event_logs: list[str] | None = None,
    runtime_ledgers: list[str] | None = None,
    observed_commands: list[str] | None = None,
    fallback_source: str = "current-turn-metadata",
    context_root: str = "",
    task: str = "",
    project: str = "",
) -> dict[str, Any]:
    specs = source_specs(event_logs=event_logs, runtime_ledgers=runtime_ledgers, context_root=context_root)
    if not specs:
        if observed_command_count(observed_commands) > 0:
            return observed_command_fallback_result(
                observed_commands=observed_commands,
                fallback_source=fallback_source,
            )
        return base_result(
            "unavailable",
            unavailable_reason="no metadata source configured: provide context root, event log, or runtime ledger",
        )

    planned_sources = [path.as_posix() for _, path, _ in specs]
    try:
        present = readable_sources(specs)
    except (OSError, ValueError) as exc:
        return base_result("blocked", metric_source=planned_sources, blocked_reason=str(exc))

    if not present:
        if observed_command_count(observed_commands) > 0:
            return observed_command_fallback_result(
                observed_commands=observed_commands,
                fallback_source=fallback_source,
                planned_sources=planned_sources,
            )
        return base_result(
            "unavailable",
            metric_source=planned_sources,
            unavailable_reason="no readable metadata source found",
        )

    event_log_paths = [path.as_posix() for source_type, path in present if source_type == "event-log"]
    runtime_ledger_paths = [path.as_posix() for source_type, path in present if source_type == "runtime-ledger"]
    metric_source = [path.as_posix() for _, path in present]
    try:
        events = gain.load_events(
            event_logs=event_log_paths,
            runtime_ledgers=runtime_ledger_paths,
            context_root="",
            include_raw=False,
        )
        filtered_events = [event for event in events if gain.event_matches(event, task=task, project=project)]
        if not any(has_metric_metadata(event) for event in filtered_events):
            result = base_result("not_needed", metric_source=metric_source)
            result["commands_observed"] = observed_command_count(observed_commands)
            return result
        summary = gain.summarize_events(events, task=task, project=project)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return base_result("blocked", metric_source=metric_source, blocked_reason=str(exc))

    return {
        "token_metric_status": "metadata-only",
        "metric_source": metric_source,
        "commands_observed": int(summary.get("commands_observed", 0)),
        "estimated_input_tokens": int(summary.get("estimated_input_tokens", 0)),
        "estimated_output_tokens": int(summary.get("estimated_output_tokens", 0)),
        "estimated_saved_tokens": int(summary.get("estimated_saved_tokens", 0)),
        "savings_pct": float(summary.get("savings_pct", 0.0)),
        "preserved_due_to_error_count": int(summary.get("preserved_due_to_error_count", 0)),
        "uncovered_big_output_count": int(summary.get("uncovered_big_output_count", 0)),
        "artifact_missing_count": int(summary.get("artifact_missing_count", 0)),
        "estimate_note": ESTIMATE_NOTE,
        "privacy_policy": PRIVACY_POLICY,
        "blocked_reason": "",
        "unavailable_reason": "",
    }


def render_markdown(result: dict[str, Any]) -> str:
    metric_source = ", ".join(result.get("metric_source") or []) or "none"
    privacy = result.get("privacy_policy") or PRIVACY_POLICY
    privacy_text = (
        "metadata-only, telemetry "
        + str(privacy.get("telemetry", "disabled"))
        + ", network "
        + str(privacy.get("network", "not-used"))
        + ", raw artifact body "
        + str(privacy.get("raw_artifact_body", "not-read-by-default"))
    )
    return "\n".join(
        [
            "## Token / Context Savings Metrics",
            "",
            "- token_metric_status: " + str(result.get("token_metric_status", "")),
            "- metric_source: " + metric_source,
            "- commands_observed: " + str(result.get("commands_observed", 0)),
            "- estimated_input_tokens: " + str(result.get("estimated_input_tokens", 0)),
            "- estimated_output_tokens: " + str(result.get("estimated_output_tokens", 0)),
            "- estimated_saved_tokens: " + str(result.get("estimated_saved_tokens", 0)),
            "- savings_pct: " + str(result.get("savings_pct", 0.0)),
            "- preserved_due_to_error_count: " + str(result.get("preserved_due_to_error_count", 0)),
            "- uncovered_big_output_count: " + str(result.get("uncovered_big_output_count", 0)),
            "- artifact_missing_count: " + str(result.get("artifact_missing_count", 0)),
            "- estimate_note: " + str(result.get("estimate_note", ESTIMATE_NOTE)),
            "- privacy_policy: " + privacy_text,
            "- blocked_reason: " + str(result.get("blocked_reason", "")),
            "- unavailable_reason: " + str(result.get("unavailable_reason", "")),
        ]
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Render closeout token/context savings metrics from local metadata.")
    parser.add_argument("--context-root", default="", help="CONTEXT_ROOT containing runtime-output-ledger.jsonl or .md")
    parser.add_argument("--task", default="", help="Filter by 6-digit task number or task-id")
    parser.add_argument("--project", default="", help="Filter by project slug")
    parser.add_argument("--event-log", action="append", help="Metadata-only JSONL compression event log")
    parser.add_argument("--runtime-ledger", action="append", help="Runtime output ledger JSONL or Markdown file")
    parser.add_argument(
        "--observed-command",
        action="append",
        help="Metadata-only command label for short turns without a runtime ledger; command text is only counted",
    )
    parser.add_argument(
        "--fallback-source",
        default="current-turn-metadata",
        help="Metric source label used with --observed-command when no ledger/event log is readable",
    )
    parser.add_argument("--format", choices=("json", "markdown"), default="json")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = evaluate_token_savings_closeout_gate(
        event_logs=args.event_log,
        runtime_ledgers=args.runtime_ledger,
        observed_commands=args.observed_command,
        fallback_source=args.fallback_source,
        context_root=args.context_root,
        task=args.task,
        project=args.project,
    )
    if args.format == "markdown":
        print(render_markdown(result))
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
