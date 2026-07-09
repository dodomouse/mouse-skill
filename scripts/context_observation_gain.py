#!/usr/bin/env python3
"""Metadata-only gain report for observation compression events.

This is RTK-inspired but aiskill-native: it reads local compression metadata,
estimates token savings with ceil(chars / 4), and never uploads telemetry or
reads raw artifact bodies unless --include-raw is explicitly provided.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


RAW_ARTIFACT_PLACEHOLDER = "ARTIFACT_ROOT raw artifact link required"
LOW_SAVINGS_PCT = 20.0
TOP_LIMIT = 10

SENSITIVE_ASSIGNMENT_RE = re.compile(
    r"(?i)\b(password|passwd|pwd|token|secret|api_key|apikey|private_key|"
    r"access_key|refresh_token|cookie)\b\s*([:=])\s*([^\s]+)"
)
BEARER_RE = re.compile(r"(?i)(Authorization\s*:\s*Bearer\s+)([^\s]+)")
SECRET_HEADER_RE = re.compile(r"(?im)^(Authorization|Cookie|Set-Cookie)\s*:\s*.*$")
URI_PASSWORD_RE = re.compile(r"\b(mysql|postgresql|postgres|redis)://([^:\s/@]+):([^@\s]+)@", re.IGNORECASE)
CLI_SECRET_FLAG_RE = re.compile(
    r"(?i)(--(?:password|passwd|pwd|token|secret|api-key|api_key|apikey|"
    r"access-key|access_key|refresh-token|refresh_token|cookie)\s+)([^\s]+)"
)


def redact_sensitive(text: str) -> str:
    text = SECRET_HEADER_RE.sub(r"\1: [REDACTED]", text)
    text = BEARER_RE.sub(r"\1[REDACTED]", text)
    text = SENSITIVE_ASSIGNMENT_RE.sub(r"\1\2[REDACTED]", text)
    text = URI_PASSWORD_RE.sub(r"\1://\2:[REDACTED]@", text)
    text = CLI_SECRET_FLAG_RE.sub(r"\1[REDACTED]", text)
    return text


def estimate_tokens(chars: int) -> int:
    return int(math.ceil(max(0, chars) / 4.0))


def coerce_int(value: Any, default: int = 0) -> int:
    try:
        if value is None or value == "":
            return default
        return max(0, int(float(value)))
    except (TypeError, ValueError):
        return default


def coerce_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "y"}
    return bool(value)


def split_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, tuple):
        return [str(item).strip() for item in value if str(item).strip()]
    text = str(value).strip()
    if not text or text.lower() == "none":
        return []
    return [part.strip() for part in re.split(r"[,;]", text) if part.strip()]


def parse_timestamp(value: Any) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        pass
    normalized = text.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.timestamp()


def artifact_link_missing(artifact_link: str) -> bool:
    link = artifact_link.strip()
    return (
        not link
        or link == RAW_ARTIFACT_PLACEHOLDER
        or link.lower() in {"missing", "none", "null", "artifact_link_required"}
    )


def sanitize_command(command: str) -> str:
    command = redact_sensitive(command.strip())
    command = re.sub(r"\s+", " ", command)
    return command


def command_bucket(command: str) -> str:
    clean = sanitize_command(command)
    if not clean:
        return "unknown"
    parts = clean.split()
    if len(parts) <= 4:
        return clean
    return " ".join(parts[:4])


def normalize_event(record: dict[str, Any], *, include_raw: bool = False) -> dict[str, Any]:
    ledger = record.get("token_savings_ledger") or {}
    if not isinstance(ledger, dict):
        ledger = {}

    status = str(
        record.get("compression_status")
        or record.get("status")
        or ledger.get("compression_status")
        or "unknown"
    )
    command = sanitize_command(str(record.get("command") or record.get("cmd") or ""))
    artifact_link = str(
        record.get("artifact_link")
        or (record.get("full_output_recovery") or {}).get("artifact_link", "")
    )
    rules = split_list(record.get("applied_rules") or record.get("rules") or ledger.get("applied_rules"))
    strategy = str(
        record.get("compression_strategy")
        or ledger.get("compression_strategy")
        or record.get("strategy")
        or "unknown"
    )

    original_chars = coerce_int(
        record.get("original_length")
        if record.get("original_length") is not None
        else record.get("original_chars", ledger.get("input_chars"))
    )
    compressed_chars = coerce_int(
        record.get("compressed_length")
        if record.get("compressed_length") is not None
        else record.get("compressed_chars", ledger.get("output_chars"))
    )

    raw_read = False
    if include_raw and original_chars == 0 and artifact_link and not artifact_link_missing(artifact_link):
        artifact_path = Path(artifact_link)
        if artifact_path.is_file():
            raw_text = redact_sensitive(artifact_path.read_text(encoding="utf-8", errors="replace"))
            original_chars = len(raw_text)
            raw_read = True

    original_tokens = estimate_tokens(original_chars)
    compressed_tokens = estimate_tokens(compressed_chars)
    saved_tokens = max(0, original_tokens - compressed_tokens)
    event_savings_pct = round((saved_tokens / original_tokens) * 100, 2) if original_tokens else 0.0

    blocked_reason = str(record.get("blocked_reason") or "")
    missing_artifact = artifact_link_missing(artifact_link)
    uncovered_big_output = coerce_bool(record.get("uncovered_big_output")) or status == "uncovered_big_output"
    if "uncovered_big_output" in blocked_reason:
        uncovered_big_output = True

    task_value = (
        record.get("task")
        or record.get("task_no")
        or record.get("global_task_no")
        or record.get("global_task_number")
        or record.get("task_id")
        or ""
    )
    project_value = record.get("project") or record.get("project_slug") or record.get("project_id") or ""

    return {
        "timestamp": parse_timestamp(record.get("timestamp") or record.get("created_at")),
        "status": status,
        "command": command,
        "command_bucket": command_bucket(command),
        "strategy": strategy,
        "applied_rules": rules,
        "original_chars": original_chars,
        "compressed_chars": compressed_chars,
        "estimated_input_tokens": original_tokens,
        "estimated_output_tokens": compressed_tokens,
        "estimated_saved_tokens": saved_tokens,
        "savings_pct": event_savings_pct,
        "artifact_link": artifact_link,
        "artifact_missing": missing_artifact,
        "missing_full_output_warning": coerce_bool(record.get("missing_full_output_warning")) or missing_artifact,
        "uncovered_big_output": uncovered_big_output,
        "blocked_reason": blocked_reason,
        "context_write_allowed": coerce_bool(record.get("context_write_allowed", True)),
        "task": str(task_value),
        "project": str(project_value),
        "raw_body_read": raw_read,
    }


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    if not path.exists():
        return events
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        try:
            value = json.loads(stripped)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            events.append(value)
    return events


def parse_markdown_value(value: str) -> Any:
    cleaned = value.strip().strip("`").strip()
    if cleaned.lower() in {"true", "false"}:
        return cleaned.lower() == "true"
    if re.fullmatch(r"-?\d+(\.\d+)?", cleaned):
        return cleaned
    if "," in cleaned:
        return [part.strip() for part in cleaned.split(",") if part.strip()]
    return cleaned


def load_runtime_ledger_markdown(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    events: list[dict[str, Any]] = []
    current: dict[str, Any] = {}
    for raw_line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("{"):
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(value, dict):
                events.append(value)
            continue
        if line.startswith("#") and current:
            events.append(current)
            current = {}
            continue
        match = re.match(r"^(?:[-*]\s*)?([A-Za-z0-9_ -]+):\s*(.*)$", line)
        if not match:
            continue
        key = match.group(1).strip().lower().replace("-", "_").replace(" ", "_")
        current[key] = parse_markdown_value(match.group(2))
    if current:
        events.append(current)
    return events


def discover_event_sources(
    *,
    event_logs: list[str] | None,
    runtime_ledgers: list[str] | None,
    context_root: str | None,
) -> list[tuple[str, Path]]:
    sources: list[tuple[str, Path]] = []
    for event_log in event_logs or []:
        sources.append(("event-log", Path(event_log)))
    for ledger in runtime_ledgers or []:
        sources.append(("runtime-ledger", Path(ledger)))
    root = context_root or ""
    if not sources and root:
        context_path = Path(root)
        sources.append(("runtime-ledger", context_path / "runtime-output-ledger.jsonl"))
        sources.append(("runtime-ledger", context_path / "runtime-output-ledger.md"))
    return sources


def load_events(
    *,
    event_logs: list[str] | None = None,
    runtime_ledgers: list[str] | None = None,
    context_root: str | None = None,
    include_raw: bool = False,
) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for source_type, path in discover_event_sources(
        event_logs=event_logs,
        runtime_ledgers=runtime_ledgers,
        context_root=context_root,
    ):
        raw_events = load_jsonl(path) if path.suffix == ".jsonl" or source_type == "event-log" else load_runtime_ledger_markdown(path)
        for raw_event in raw_events:
            normalized = normalize_event(raw_event, include_raw=include_raw)
            normalized["source"] = path.as_posix()
            events.append(normalized)
    return events


def event_matches(event: dict[str, Any], task: str = "", project: str = "", since_days: float | None = None) -> bool:
    if task:
        target = str(task)
        candidates = {event.get("task", ""), str(event.get("task", "")).replace("task-", "")}
        if target not in candidates and f"task-{target}" not in candidates:
            return False
    if project and str(event.get("project", "")) != project:
        return False
    if since_days is not None:
        timestamp = event.get("timestamp")
        if timestamp is not None:
            cutoff = time.time() - float(since_days) * 86400
            if float(timestamp) < cutoff:
                return False
    return True


def top_items(counter: Counter[str], saved: dict[str, int], key_name: str) -> list[dict[str, Any]]:
    rows = [
        {
            key_name: key,
            "count": count,
            "estimated_saved_tokens": int(saved.get(key, 0)),
        }
        for key, count in counter.items()
        if key
    ]
    return sorted(rows, key=lambda item: (-item["estimated_saved_tokens"], -item["count"], item[key_name]))[:TOP_LIMIT]


def summarize_events(
    events: list[dict[str, Any]],
    *,
    task: str = "",
    project: str = "",
    since_days: float | None = None,
) -> dict[str, Any]:
    filtered = [event for event in events if event_matches(event, task=task, project=project, since_days=since_days)]

    top_rules: Counter[str] = Counter()
    top_strategies: Counter[str] = Counter()
    top_commands: Counter[str] = Counter()
    saved_by_rule: dict[str, int] = defaultdict(int)
    saved_by_strategy: dict[str, int] = defaultdict(int)
    saved_by_command: dict[str, int] = defaultdict(int)
    low_rule_totals: dict[str, list[float]] = defaultdict(list)
    candidate_rule_proposals: list[dict[str, Any]] = []

    original_chars = 0
    compressed_chars = 0
    input_tokens = 0
    output_tokens = 0
    saved_tokens = 0
    preserved_due_to_error_count = 0
    uncovered_big_output_count = 0
    artifact_missing_count = 0

    for event in filtered:
        status = str(event.get("status", ""))
        artifact_missing = bool(event.get("artifact_missing"))
        eligible_for_gain = status == "compressed" and not artifact_missing and bool(event.get("context_write_allowed", True))

        original_chars += int(event.get("original_chars", 0))
        compressed_chars += int(event.get("compressed_chars", 0))
        input_tokens += int(event.get("estimated_input_tokens", 0))
        output_tokens += int(event.get("estimated_output_tokens", 0))
        event_saved = int(event.get("estimated_saved_tokens", 0)) if eligible_for_gain else 0
        saved_tokens += event_saved

        if status == "preserved_due_to_error":
            preserved_due_to_error_count += 1
        if bool(event.get("uncovered_big_output")) or status == "uncovered_big_output":
            uncovered_big_output_count += 1
            candidate_rule_proposals.append(
                {
                    "reason": "uncovered_big_output",
                    "command": event.get("command_bucket", "unknown"),
                    "proposal": "add conservative parser or DSL rule before syncing this command output to CONTEXT_ROOT",
                }
            )
        if artifact_missing:
            artifact_missing_count += 1

        strategy = str(event.get("strategy") or "unknown")
        top_strategies[strategy] += 1
        saved_by_strategy[strategy] += event_saved

        command = str(event.get("command_bucket") or "unknown")
        top_commands[command] += 1
        saved_by_command[command] += event_saved

        rules = event.get("applied_rules") or []
        if not rules:
            rules = ["none"]
        for rule in rules:
            top_rules[rule] += 1
            saved_by_rule[rule] += event_saved
            if rule != "none" and status == "compressed" and float(event.get("savings_pct", 0.0)) < LOW_SAVINGS_PCT:
                low_rule_totals[rule].append(float(event.get("savings_pct", 0.0)))

    low_savings_rules = [
        {
            "rule": rule,
            "count": len(values),
            "avg_savings_pct": round(sum(values) / len(values), 2) if values else 0.0,
            "threshold_pct": LOW_SAVINGS_PCT,
        }
        for rule, values in sorted(low_rule_totals.items())
    ]
    for item in low_savings_rules:
        candidate_rule_proposals.append(
            {
                "reason": "low_savings_rule",
                "rule": item["rule"],
                "proposal": "review or tighten this rule; current estimated savings is below threshold",
            }
        )

    savings_pct = round((saved_tokens / input_tokens) * 100, 2) if input_tokens else 0.0
    return {
        "commands_observed": len(filtered),
        "original_chars": original_chars,
        "compressed_chars": compressed_chars,
        "estimated_input_tokens": input_tokens,
        "estimated_output_tokens": output_tokens,
        "estimated_saved_tokens": saved_tokens,
        "savings_pct": savings_pct,
        "top_rules": top_items(top_rules, saved_by_rule, "rule"),
        "top_strategies": top_items(top_strategies, saved_by_strategy, "strategy"),
        "top_commands": top_items(top_commands, saved_by_command, "command"),
        "preserved_due_to_error_count": preserved_due_to_error_count,
        "uncovered_big_output_count": uncovered_big_output_count,
        "artifact_missing_count": artifact_missing_count,
        "low_savings_rules": low_savings_rules,
        "candidate_rule_proposals": candidate_rule_proposals,
        "filters": {
            "task": task,
            "project": project,
            "since_days": since_days,
        },
        "estimate_note": "estimated tokens = ceil(chars / 4); this is not an exact tokenizer",
        "privacy_policy": {
            "telemetry": "disabled",
            "network": "not-used",
            "machine_id": "not-collected",
            "user_id": "not-collected",
            "repo_remote": "not-collected",
            "host": "not-collected",
            "raw_artifact_body": "not-read-by-default",
            "knowledge_root_write": "not-performed",
            "economics_dashboard": "not-adopted",
        },
    }


def render_markdown(summary: dict[str, Any]) -> str:
    top_rules = ", ".join(item["rule"] for item in summary["top_rules"]) or "none"
    top_strategies = ", ".join(item["strategy"] for item in summary["top_strategies"]) or "none"
    proposals = "; ".join(
        item.get("reason", "proposal") for item in summary["candidate_rule_proposals"]
    ) or "none"
    return "\n".join(
        [
            "# Observation Compression Gain",
            "",
            "- commands_observed: " + str(summary["commands_observed"]),
            "- original_chars: " + str(summary["original_chars"]),
            "- compressed_chars: " + str(summary["compressed_chars"]),
            "- estimated_input_tokens: " + str(summary["estimated_input_tokens"]),
            "- estimated_output_tokens: " + str(summary["estimated_output_tokens"]),
            "- estimated_saved_tokens: " + str(summary["estimated_saved_tokens"]),
            "- savings_pct: " + str(summary["savings_pct"]),
            "- top_rules: " + top_rules,
            "- top_strategies: " + top_strategies,
            "- preserved_due_to_error: " + str(summary["preserved_due_to_error_count"]),
            "- uncovered_big_output: " + str(summary["uncovered_big_output_count"]),
            "- artifact_missing: " + str(summary["artifact_missing_count"]),
            "- candidate_rule_proposals: " + proposals,
            "",
            "> estimated tokens = ceil(chars / 4); this is not an exact tokenizer.",
        ]
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Summarize observation compression gain from local metadata.")
    parser.add_argument("--event-log", action="append", help="Metadata-only JSONL event log from context_observation_compressor.py")
    parser.add_argument("--runtime-ledger", action="append", help="Runtime output ledger JSONL or Markdown file")
    parser.add_argument("--context-root", default="", help="CONTEXT_ROOT containing runtime-output-ledger.jsonl or .md")
    parser.add_argument("--format", choices=("json", "markdown"), default="json")
    parser.add_argument("--task", default="", help="Filter by 6-digit task number or task-id")
    parser.add_argument("--project", default="", help="Filter by project slug")
    parser.add_argument("--since", type=float, help="Filter events newer than this many days")
    parser.add_argument("--include-raw", action="store_true", help="Explicitly allow reading local raw artifact bodies for missing length metadata after redaction")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    events = load_events(
        event_logs=args.event_log,
        runtime_ledgers=args.runtime_ledger,
        context_root=args.context_root,
        include_raw=args.include_raw,
    )
    summary = summarize_events(events, task=args.task, project=args.project, since_days=args.since)
    if args.format == "markdown":
        print(render_markdown(summary))
    else:
        print(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
