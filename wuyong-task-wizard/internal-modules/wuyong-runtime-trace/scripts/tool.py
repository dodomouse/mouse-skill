#!/usr/bin/env python3
"""Validate and update Wuyong runtime trace JSON files."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any


EVIDENCE_STATUSES = {"completed", "verified", "used", "satisfied"}
CONTEXT_EVENT_TYPES = {
    "context_compressed",
    "context_indexed_without_compression",
    "context_preserved_due_to_risk",
    "context_recall_requested",
    "context_recall_satisfied",
    "shared_memory_deduped",
    "agent_context_reused",
    "compression_rule_proposed",
    "compression_rule_rejected",
    "compression_feedback_need_full_output",
}
CONTEXT_EVENT_FIELDS = {
    "task_id",
    "run_id",
    "agent_id",
    "item_id",
    "event_type",
    "content_type",
    "risk_level",
    "source_reference",
    "artifact_link",
    "reason",
    "timestamp",
}
TRACE_TEMPLATE_FIELDS = (
    "schema_version",
    "global_task_no",
    "run_id",
    "turn_id",
    "started_at",
    "updated_at",
    "tools_used",
    "commands_run",
    "files_read",
    "files_written",
    "agent_evidence",
    "route_skill_evidence",
    "policy_decisions",
    "verification_evidence",
    "blocked_items",
    "raw_artifact_links",
    "context_written",
    "context_events",
    "claim_evidence_map",
)
TRACE_LIST_FIELDS = (
    "tools_used",
    "commands_run",
    "files_read",
    "files_written",
    "agent_evidence",
    "route_skill_evidence",
    "policy_decisions",
    "verification_evidence",
    "blocked_items",
    "raw_artifact_links",
    "context_written",
    "context_events",
    "claim_evidence_map",
)
RAW_KEYS = {"raw_payload", "payload", "raw_log", "terminal_transcript", "screenshot_payload", "trace_payload"}
RAW_MARKERS = (
    "BEGIN RAW LOG",
    "BEGIN RAW JSON",
    "BEGIN RAW SCREENSHOT",
    "SHOULD-NOT-LEAK",
)
SECRET_RE = re.compile(r"(token|cookie|password|private[_-]?key|secret)\s*[:=]\s*\S+", re.I)


def atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp-{os.getpid()}-{time.time_ns()}")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def fail(reason: str, **extra: Any) -> int:
    print(json.dumps({"status": "FAIL", "reason": reason, **extra}, ensure_ascii=False, indent=2))
    return 1


def ok(**payload: Any) -> int:
    print(json.dumps({"status": "PASS", **payload}, ensure_ascii=False, indent=2))
    return 0


def contains_forbidden_payload(value: Any, path: str = "$") -> list[str]:
    problems: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            key_text = str(key)
            child_path = f"{path}.{key_text}"
            if key_text in RAW_KEYS:
                problems.append(f"{child_path}: raw payload key is forbidden")
            problems.extend(contains_forbidden_payload(item, child_path))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            problems.extend(contains_forbidden_payload(item, f"{path}[{index}]"))
    elif isinstance(value, str):
        if SECRET_RE.search(value):
            problems.append(f"{path}: secret-like string is forbidden")
        for marker in RAW_MARKERS:
            if marker in value:
                problems.append(f"{path}: raw payload marker is forbidden: {marker}")
    return problems


def default_trace() -> dict[str, Any]:
    return {
        "schema_version": "0.1",
        "global_task_no": "",
        "run_id": "",
        "turn_id": "",
        "started_at": "",
        "updated_at": "",
        "tools_used": [],
        "commands_run": [],
        "files_read": [],
        "files_written": [],
        "agent_evidence": [],
        "route_skill_evidence": [],
        "policy_decisions": [],
        "verification_evidence": [],
        "blocked_items": [],
        "raw_artifact_links": [],
        "context_written": [],
        "context_events": [],
        "claim_evidence_map": [],
    }


def evidence_present(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, list):
        return any(evidence_present(item) for item in value)
    if isinstance(value, dict):
        return any(evidence_present(item) for item in value.values())
    return bool(str(value).strip())


def validate_trace(trace: dict[str, Any]) -> list[str]:
    problems = contains_forbidden_payload(trace)
    for key in TRACE_TEMPLATE_FIELDS:
        if key not in trace:
            problems.append(f"missing trace field: {key}")
    for key in TRACE_LIST_FIELDS:
        if key in trace and not isinstance(trace.get(key), list):
            problems.append(f"{key} must be a list")
    for claim in trace.get("claim_evidence_map", []):
        if not isinstance(claim, dict):
            problems.append("claim_evidence_map item must be an object")
            continue
        status = str(claim.get("status", ""))
        if status in EVIDENCE_STATUSES and not evidence_present(claim.get("evidence")):
            problems.append(f"claim {claim.get('claim', '<unknown>')} status {status} has no evidence")
    for agent in trace.get("agent_evidence", []):
        if isinstance(agent, dict) and str(agent.get("status", "")) in EVIDENCE_STATUSES:
            if not evidence_present(agent.get("one_line_result")):
                problems.append(f"agent {agent.get('role', '<unknown>')} status needs evidence")
    for route_skill in trace.get("route_skill_evidence", []):
        if isinstance(route_skill, dict) and str(route_skill.get("status", "")) == "used":
            if not evidence_present(route_skill.get("evidence")):
                problems.append(f"route skill {route_skill.get('skill', '<unknown>')} used without evidence")
    for event in trace.get("context_events", []):
        if not isinstance(event, dict):
            problems.append("context_events item must be an object")
            continue
        problems.extend(validate_context_event(event))
    return problems


def validate_context_event(event: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    extra_keys = set(event) - CONTEXT_EVENT_FIELDS
    if extra_keys:
        problems.append(f"context event has non-metadata fields: {sorted(extra_keys)}")
    for field in CONTEXT_EVENT_FIELDS:
        if field not in event:
            problems.append(f"context event missing field: {field}")
    event_type = str(event.get("event_type", ""))
    if event_type not in CONTEXT_EVENT_TYPES:
        problems.append(f"context event_type is not allowed: {event_type}")
    risk_level = str(event.get("risk_level", ""))
    if risk_level and risk_level not in {"low", "medium", "high", "critical"}:
        problems.append(f"context risk_level is not allowed: {risk_level}")
    return problems


def normalize_context_event(event: dict[str, Any]) -> dict[str, Any]:
    normalized = {field: str(event.get(field, "")) for field in CONTEXT_EVENT_FIELDS}
    return normalized


def cmd_init(args: argparse.Namespace) -> int:
    trace = default_trace()
    if args.global_task_no:
        trace["global_task_no"] = args.global_task_no
    if args.run_id:
        trace["run_id"] = args.run_id
    if args.turn_id:
        trace["turn_id"] = args.turn_id
    atomic_write_json(Path(args.trace), trace)
    return ok(trace=str(Path(args.trace)), trace_status="initialized")


def cmd_append_event(args: argparse.Namespace) -> int:
    trace_path = Path(args.trace)
    trace = read_json(trace_path) if trace_path.exists() else default_trace()
    event = read_json(Path(args.event))
    problems = contains_forbidden_payload(event)
    if problems:
        return fail("event contains forbidden raw payload or secret", problems=problems)
    kind = str(event.get("kind", "events"))
    if kind == "context_event" or str(event.get("event_type", "")) in CONTEXT_EVENT_TYPES:
        event = {key: value for key, value in event.items() if key != "kind"}
        event_problems = validate_context_event(event)
        if event_problems:
            return fail("context event validation failed", problems=event_problems)
        trace.setdefault("context_events", []).append(normalize_context_event(event))
        atomic_write_json(trace_path, trace)
        return ok(trace=str(trace_path), appended_to="context_events")
    target = {
        "tool": "tools_used",
        "command": "commands_run",
        "file_read": "files_read",
        "file_write": "files_written",
        "agent": "agent_evidence",
        "route_skill": "route_skill_evidence",
        "policy": "policy_decisions",
        "verification": "verification_evidence",
        "claim": "claim_evidence_map",
    }.get(kind, "events")
    if target == "events":
        trace.setdefault("events", []).append(event)
    else:
        trace.setdefault(target, []).append({key: value for key, value in event.items() if key != "kind"})
    atomic_write_json(trace_path, trace)
    return ok(trace=str(trace_path), appended_to=target)


def cmd_validate(args: argparse.Namespace) -> int:
    trace = read_json(Path(args.trace))
    problems = validate_trace(trace)
    if problems:
        return fail("trace validation failed", problems=problems)
    return ok(trace=str(Path(args.trace)), validation="passed")


def cmd_claim_check(args: argparse.Namespace) -> int:
    trace = read_json(Path(args.trace))
    claim = read_json(Path(args.claim))
    problems = contains_forbidden_payload(claim)
    status = str(claim.get("status", ""))
    claim_id = str(claim.get("claim", claim.get("id", "")))
    evidence = claim.get("evidence")
    if not evidence_present(evidence):
        for item in trace.get("claim_evidence_map", []):
            if isinstance(item, dict) and str(item.get("claim", item.get("id", ""))) == claim_id:
                evidence = item.get("evidence")
                break
    if status in EVIDENCE_STATUSES and not evidence_present(evidence):
        problems.append(f"claim {claim_id or '<unknown>'} status {status} has no evidence")
    if problems:
        return fail("claim check failed", problems=problems)
    return ok(claim=claim_id, claim_status=status or "unverified")


def main() -> int:
    parser = argparse.ArgumentParser(description="Runtime trace JSON tool")
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init")
    init.add_argument("--trace", required=True)
    init.add_argument("--global-task-no", default="")
    init.add_argument("--run-id", default="")
    init.add_argument("--turn-id", default="")
    init.set_defaults(func=cmd_init)
    append = sub.add_parser("append-event")
    append.add_argument("--trace", required=True)
    append.add_argument("--event", required=True)
    append.set_defaults(func=cmd_append_event)
    validate = sub.add_parser("validate")
    validate.add_argument("--trace", required=True)
    validate.set_defaults(func=cmd_validate)
    claim = sub.add_parser("claim-check")
    claim.add_argument("--trace", required=True)
    claim.add_argument("--claim", required=True)
    claim.set_defaults(func=cmd_claim_check)
    args = parser.parse_args()
    try:
        return int(args.func(args))
    except Exception as exc:  # noqa: BLE001 - CLI boundary.
        return fail(f"{type(exc).__name__}: {exc}")


if __name__ == "__main__":
    raise SystemExit(main())
