#!/usr/bin/env python3
"""Deterministic runtime observation contract."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any


ALLOWED_READONLY_OBSERVATIONS = {
    "tail_logs",
    "test_logs",
    "dev_server_healthcheck",
    "browser_screenshot",
    "browser_console",
    "network_trace",
    "container_logs",
    "otel_trace_query",
    "readonly_db_probe",
    "process_status",
    "port_check",
}
TRANSCRIPT_OVERLAY_OBSERVATIONS = {
    "transcript_overlay",
    "transcript-overlay",
    "overlay_transcript",
    "live_transcript_overlay",
    "terminal_transcript_overlay",
    "browser_transcript_overlay",
    "raw_transcript_overlay",
}
WRITE_OBSERVATION_HINTS = {"write", "mutate", "insert", "update", "delete", "exec", "shell", "browser_click", "restart"}
CREDENTIAL_SCOPES = {"none", "limited_readonly", "write"}
TRANSCRIPT_OVERLAY_DISABLED_REASON = "transcript overlay is disabled for wizard and habit modes"


def _as_str_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def _is_transcript_overlay_observation(observation: str) -> bool:
    lowered = observation.strip().lower()
    return (
        lowered in TRANSCRIPT_OVERLAY_OBSERVATIONS
        or "transcript overlay" in lowered
        or "transcript_overlay" in lowered
    )


def evaluate_runtime_observation_contract(payload: dict[str, object]) -> dict[str, object]:
    requested = _as_str_list(payload.get("requested_observations"))
    credentials_scope = str(payload.get("credentials_scope") or "none").strip()
    write_actions_allowed = bool(payload.get("write_actions_allowed"))
    policy_decision_present = bool(payload.get("policy_decision_present"))
    redaction_required = bool(payload.get("redaction_required", True))

    allowed: list[str] = []
    blocked: list[str] = []
    reasons: list[str] = []
    status = "pass"

    if credentials_scope not in CREDENTIAL_SCOPES:
        status = "blocked"
        reasons.append("credentials_scope is unsupported")
    if credentials_scope == "write":
        status = "blocked"
        reasons.append("write credential scope is blocked for observation")
    if write_actions_allowed and not policy_decision_present:
        status = "needs_policy_decision"
        reasons.append("write observation requires existing Policy Decision and user authorization")
    elif write_actions_allowed and policy_decision_present:
        status = "blocked"
        reasons.append("write observations remain outside this read-only observation contract")

    for observation in requested:
        lowered = observation.lower()
        if _is_transcript_overlay_observation(observation):
            status = "blocked"
            blocked.append(observation)
            if TRANSCRIPT_OVERLAY_DISABLED_REASON not in reasons:
                reasons.append(TRANSCRIPT_OVERLAY_DISABLED_REASON)
        elif lowered in ALLOWED_READONLY_OBSERVATIONS and not any(hint in lowered for hint in WRITE_OBSERVATION_HINTS):
            allowed.append(lowered)
        else:
            blocked.append(observation)
    if blocked and status == "pass":
        status = "blocked"
        reasons.append("requested observations include unsupported or mutating actions")
    if "readonly_db_probe" in allowed and not redaction_required:
        status = "blocked"
        reasons.append("readonly_db_probe requires redaction")
    if any(item in allowed for item in {"tail_logs", "test_logs", "browser_screenshot", "browser_console", "network_trace", "container_logs"}):
        reasons.append("raw observation payloads must remain artifact evidence, not Markdown context")
    if not requested:
        status = "blocked"
        reasons.append("requested_observations must not be empty")
    if not reasons:
        reasons.append("runtime observations are read-only and redaction-aware")

    return {
        "status": status,
        "allowed_readonly_observations": sorted(set(allowed)),
        "blocked_observations": blocked,
        "write_actions_allowed": False,
        "credentials_scope": credentials_scope,
        "redaction_required": redaction_required,
        "reasons": reasons,
    }


def _load_payload(args: argparse.Namespace) -> dict[str, object]:
    if args.payload_json:
        data = json.loads(args.payload_json)
    else:
        data = json.load(sys.stdin)
    if not isinstance(data, dict):
        raise ValueError("payload must be a JSON object")
    return data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate runtime observation contract JSON")
    parser.add_argument("--payload-json", default="")
    parser.add_argument("--request-json", dest="payload_json", default="")
    args = parser.parse_args(argv)
    print(json.dumps(evaluate_runtime_observation_contract(_load_payload(args)), ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
