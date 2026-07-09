#!/usr/bin/env python3
"""Validate user-visible habit closeout output contracts."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any


TOKEN_METRIC_FIELDS = [
    "token_metric_status",
    "metric_source",
    "commands_observed",
    "estimated_input_tokens",
    "estimated_output_tokens",
    "estimated_saved_tokens",
    "savings_pct",
    "preserved_due_to_error_count",
    "uncovered_big_output_count",
    "artifact_missing_count",
    "estimate_note",
    "privacy_policy",
    "blocked_reason",
    "unavailable_reason",
]
FULL_CLOSEOUT_FIELDS = [
    "Habit Mode Status",
    "Progress Status",
    "progress-cadence",
    "progress_update_max_interval_seconds",
    "long_wait_after_tool_return",
    "final_time_report",
    "Context Budget Status",
    "Context Compression Status",
    "Transcript Overlay Status",
    "Agent Cleanup Gate",
    "Token / Context Savings Metrics",
    "agent_evidence",
    "agent_spawn_status",
    "spawned_agent_count",
    "cleanup_phase",
    "agent_cleanup_status",
    "agent_inventory_status",
    "current_run_agent_ids",
    "closed_agent_ids",
    "remaining_current_run_agent_ids",
    "completion_allowed",
    "cleanup_blockers",
    "closed_agent_count",
    "remaining_agent_count",
    "北京时间",
    "总耗时",
]
BEIJING_TIME_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}\s+CST\b")
TOKEN_STATUS_RE = re.compile(r"\btoken_metric_status\s*[:=]\s*(?P<status>[a-zA-Z_-]+)\b")
VALID_TOKEN_STATUSES = {"unavailable", "not_needed", "metadata-only", "metadata_only", "blocked"}


def _contains(text: str, needle: str) -> bool:
    return needle.lower() in text.lower()


def _token_status(text: str) -> str:
    match = TOKEN_STATUS_RE.search(text)
    return match.group("status").strip().lower().replace("_", "-") if match else ""


def _field_value(text: str, key: str) -> str:
    pattern = re.compile(rf"^\s*{re.escape(key)}\s*[:=]\s*(.*?)\s*$", re.IGNORECASE | re.MULTILINE)
    match = pattern.search(text)
    return match.group(1).strip() if match else ""


def _parse_bool(value: str) -> bool | None:
    normalized = value.strip().lower()
    if normalized == "true":
        return True
    if normalized == "false":
        return False
    return None


def _parse_int(value: str) -> int | None:
    try:
        return int(value.strip())
    except (TypeError, ValueError):
        return None


def _parse_float(value: str) -> float | None:
    try:
        return float(value.strip())
    except (TypeError, ValueError):
        return None


def _parse_listish(value: str) -> list[str] | None:
    normalized = value.strip()
    if normalized.lower() in {"", "none", "(none)"}:
        return []
    if normalized == "[]":
        return []
    if normalized.startswith("[") and normalized.endswith("]"):
        inner = normalized[1:-1].strip()
        if not inner:
            return []
        return [item.strip().strip("'\"") for item in inner.split(",") if item.strip()]
    return None


def _has_nonempty_value(text: str, key: str) -> bool:
    return bool(_field_value(text, key))


def _validate_full_progress_gate(text: str, problems: list[str]) -> dict[str, Any]:
    interval = _parse_int(_field_value(text, "progress_update_max_interval_seconds"))
    cadence = _field_value(text, "progress-cadence")
    long_wait = _field_value(text, "long_wait_after_tool_return").strip().lower()
    final_time = _field_value(text, "final_time_report")

    if interval is None or interval < 1 or interval > 30:
        problems.append("progress_update_max_interval_seconds must be an integer from 1 to 30")
    if not cadence:
        problems.append("progress-cadence must be present and non-empty")
    if long_wait in {"", "missing", "false", "unknown", "not_emitted", "not-emitted"}:
        problems.append("long_wait_after_tool_return must show the post-wait progress update was emitted")
    if not final_time:
        problems.append("final_time_report must be present and non-empty")

    return {
        "progress_update_max_interval_seconds": interval,
        "progress_cadence_present": bool(cadence),
        "long_wait_after_tool_return": long_wait,
        "final_time_report_present": bool(final_time),
    }


def _validate_full_cleanup_gate(text: str, problems: list[str]) -> dict[str, Any]:
    cleanup_phase = _field_value(text, "cleanup_phase").strip().lower()
    cleanup_status = _field_value(text, "agent_cleanup_status").strip().lower()
    inventory_status = _field_value(text, "agent_inventory_status").strip().lower()
    current_run_agent_ids = _parse_listish(_field_value(text, "current_run_agent_ids"))
    closed_agent_ids = _parse_listish(_field_value(text, "closed_agent_ids"))
    remaining_current_run_agent_ids = _parse_listish(_field_value(text, "remaining_current_run_agent_ids"))
    cleanup_blockers = _parse_listish(_field_value(text, "cleanup_blockers"))
    completion_allowed = _parse_bool(_field_value(text, "completion_allowed"))
    closed_agent_count = _parse_int(_field_value(text, "closed_agent_count"))
    remaining_agent_count = _parse_int(_field_value(text, "remaining_agent_count"))

    if cleanup_phase != "end_of_task":
        problems.append("cleanup_phase must be end_of_task for full closeout")
    if inventory_status != "provided":
        problems.append("agent_inventory_status must be provided for full closeout")
    if cleanup_status not in {"satisfied", "not_needed"}:
        problems.append("agent_cleanup_status must be satisfied or not_needed for full closeout")
    if completion_allowed is not True:
        problems.append("completion_allowed must be true for full closeout")
    if current_run_agent_ids is None or not current_run_agent_ids:
        problems.append("current_run_agent_ids must be a non-empty list for full closeout")
    if closed_agent_ids is None:
        problems.append("closed_agent_ids must be a list")
    if remaining_current_run_agent_ids is None or remaining_current_run_agent_ids:
        problems.append("remaining_current_run_agent_ids must be an empty list")
    if cleanup_blockers is None or cleanup_blockers:
        problems.append("cleanup_blockers must be an empty list")
    if remaining_agent_count != 0:
        problems.append("remaining_agent_count must be integer 0 for full closeout")
    if closed_agent_count is None:
        problems.append("closed_agent_count must be an integer")
    if current_run_agent_ids and closed_agent_ids is not None:
        missing_closed = sorted(set(current_run_agent_ids) - set(closed_agent_ids))
        if missing_closed:
            problems.append(f"closed_agent_ids must cover current_run_agent_ids: missing {', '.join(missing_closed)}")
        if closed_agent_count is not None and closed_agent_count < len(current_run_agent_ids):
            problems.append("closed_agent_count must be at least the current_run_agent_ids count")

    return {
        "cleanup_phase": cleanup_phase,
        "agent_cleanup_status": cleanup_status,
        "agent_inventory_status": inventory_status,
        "current_run_agent_ids": current_run_agent_ids,
        "closed_agent_ids": closed_agent_ids,
        "remaining_current_run_agent_ids": remaining_current_run_agent_ids,
        "completion_allowed": completion_allowed,
        "cleanup_blockers": cleanup_blockers,
        "closed_agent_count": closed_agent_count,
        "remaining_agent_count": remaining_agent_count,
    }


def _validate_token_metric_values(text: str, token_status: str, problems: list[str]) -> dict[str, Any]:
    commands_observed = _parse_int(_field_value(text, "commands_observed"))
    estimated_input_tokens = _parse_int(_field_value(text, "estimated_input_tokens"))
    estimated_output_tokens = _parse_int(_field_value(text, "estimated_output_tokens"))
    estimated_saved_tokens = _parse_int(_field_value(text, "estimated_saved_tokens"))
    savings_pct = _parse_float(_field_value(text, "savings_pct"))
    privacy_policy = _field_value(text, "privacy_policy").lower()

    int_fields = {
        "commands_observed": commands_observed,
        "estimated_input_tokens": estimated_input_tokens,
        "estimated_output_tokens": estimated_output_tokens,
        "estimated_saved_tokens": estimated_saved_tokens,
    }
    for field, value in int_fields.items():
        if value is None or value < 0:
            problems.append(f"{field} must be a non-negative integer")
    if savings_pct is None or savings_pct < 0 or savings_pct > 100:
        problems.append("savings_pct must be a number from 0 to 100")
    for required in ("metadata-only", "telemetry disabled"):
        if required not in privacy_policy:
            problems.append(f"privacy_policy must include {required}")
    if "network not-used" not in privacy_policy and "network not used" not in privacy_policy:
        problems.append("privacy_policy must state network not-used")
    if "raw_artifact_body not-read-by-default" not in privacy_policy and "raw artifact body not read by default" not in privacy_policy:
        problems.append("privacy_policy must state raw artifact body not read by default")
    if token_status == "blocked" and not _has_nonempty_value(text, "blocked_reason"):
        problems.append("blocked token metric status must include non-empty blocked_reason")
    if token_status == "unavailable" and not _has_nonempty_value(text, "unavailable_reason"):
        problems.append("unavailable token metric status must include non-empty unavailable_reason")

    return {
        "commands_observed": commands_observed,
        "estimated_input_tokens": estimated_input_tokens,
        "estimated_output_tokens": estimated_output_tokens,
        "estimated_saved_tokens": estimated_saved_tokens,
        "savings_pct": savings_pct,
    }


def validate_habit_closeout_text(text: str, *, habit_mode: str = "wuyong-habit-full") -> dict[str, Any]:
    """Return a deterministic contract verdict for a closeout report."""

    mode = str(habit_mode or "").strip().lower()
    is_full = mode in {"full", "wuyong-habit-full", "$wuyong-habit-full"}
    required_fields = list(TOKEN_METRIC_FIELDS)
    if is_full:
        required_fields = list(FULL_CLOSEOUT_FIELDS) + required_fields

    missing_fields = [field for field in required_fields if not _contains(text, field)]
    problems: list[str] = []
    if missing_fields:
        problems.append("missing required closeout fields")

    token_status = _token_status(text)
    if token_status and token_status not in VALID_TOKEN_STATUSES:
        problems.append(f"invalid token_metric_status: {token_status}")
    if not token_status:
        problems.append("token_metric_status value is missing")
    token_values = _validate_token_metric_values(text, token_status, problems)
    progress_gate: dict[str, Any] = {}
    cleanup_gate: dict[str, Any] = {}
    if is_full:
        progress_gate = _validate_full_progress_gate(text, problems)
        cleanup_gate = _validate_full_cleanup_gate(text, problems)
    if is_full and BEIJING_TIME_RE.search(text) is None:
        problems.append("closeout must include Beijing time in YYYY-MM-DD HH:mm:ss CST format")

    return {
        "status": "PASS" if not problems else "FAIL",
        "habit_mode": mode,
        "missing_fields": missing_fields,
        "token_metric_status": token_status,
        "beijing_time_format_ok": BEIJING_TIME_RE.search(text) is not None,
        "progress_gate": progress_gate,
        "cleanup_gate": cleanup_gate,
        "token_metric_values": token_values,
        "problems": problems,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Validate habit closeout user-visible output contract.")
    parser.add_argument("--input", type=Path, help="Closeout Markdown/text file to validate")
    parser.add_argument("--text", default="", help="Closeout text to validate directly")
    parser.add_argument("--habit-mode", default="wuyong-habit-full")
    parser.add_argument("--format", choices=("json", "text"), default="json")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.input:
        text = args.input.read_text(encoding="utf-8", errors="replace")
    else:
        text = args.text or sys.stdin.read()
    result = validate_habit_closeout_text(text, habit_mode=args.habit_mode)
    if args.format == "json":
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(f"{result['status']} habit closeout contract")
        print("missing_fields:")
        print("\n".join(f"- {item}" for item in result["missing_fields"]) if result["missing_fields"] else "(none)")
        print("problems:")
        print("\n".join(f"- {item}" for item in result["problems"]) if result["problems"] else "(none)")
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
