#!/usr/bin/env python3
"""Selftest for runtime observation contract."""

from __future__ import annotations

import json
from typing import Any

from runtime_observation_contract import evaluate_runtime_observation_contract


def stable(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def main() -> int:
    problems: list[str] = []

    readonly = evaluate_runtime_observation_contract(
        {
            "requested_observations": ["tail_logs", "dev_server_healthcheck", "readonly_db_probe"],
            "credentials_scope": "limited_readonly",
            "write_actions_allowed": False,
            "policy_decision_present": False,
            "redaction_required": True,
        }
    )
    if readonly["status"] != "pass" or "readonly_db_probe" not in readonly["allowed_readonly_observations"]:
        problems.append("allowed readonly observations with redaction should pass")

    write_scope = evaluate_runtime_observation_contract(
        {"requested_observations": ["tail_logs"], "credentials_scope": "write", "redaction_required": True}
    )
    if write_scope["status"] != "blocked":
        problems.append("write credential scope must block")

    write_action = evaluate_runtime_observation_contract(
        {
            "requested_observations": ["tail_logs"],
            "credentials_scope": "none",
            "write_actions_allowed": True,
            "policy_decision_present": False,
            "redaction_required": True,
        }
    )
    if write_action["status"] != "needs_policy_decision":
        problems.append("write action without policy decision must need policy decision")

    no_redaction_db = evaluate_runtime_observation_contract(
        {
            "requested_observations": ["readonly_db_probe"],
            "credentials_scope": "limited_readonly",
            "write_actions_allowed": False,
            "policy_decision_present": False,
            "redaction_required": False,
        }
    )
    if no_redaction_db["status"] != "blocked":
        problems.append("readonly DB probe without redaction must block")

    unsupported = evaluate_runtime_observation_contract(
        {"requested_observations": ["shell_exec"], "credentials_scope": "none", "redaction_required": True}
    )
    if unsupported["status"] != "blocked" or "shell_exec" not in unsupported["blocked_observations"]:
        problems.append("unsupported mutating observation must block")

    overlay_inputs = ["transcript_overlay", "browser_transcript_overlay", "terminal transcript overlay"]
    for overlay_input in overlay_inputs:
        overlay = evaluate_runtime_observation_contract(
            {"requested_observations": [overlay_input], "credentials_scope": "none", "redaction_required": True}
        )
        if overlay["status"] != "blocked":
            problems.append(f"transcript overlay observation must block: {overlay_input}")
        if overlay_input not in overlay["blocked_observations"]:
            problems.append(f"transcript overlay blocked_observations must preserve original input: {overlay_input}")
        if overlay_input in overlay["allowed_readonly_observations"]:
            problems.append(f"transcript overlay must not be allowed readonly observation: {overlay_input}")
        if "transcript overlay is disabled for wizard and habit modes" not in overlay["reasons"]:
            problems.append(f"transcript overlay disabled reason missing: {overlay_input}")

    if stable(readonly) != stable(
        evaluate_runtime_observation_contract(
            {
                "requested_observations": ["tail_logs", "dev_server_healthcheck", "readonly_db_probe"],
                "credentials_scope": "limited_readonly",
                "write_actions_allowed": False,
                "policy_decision_present": False,
                "redaction_required": True,
            }
        )
    ):
        problems.append("runtime observation contract output must be stable")

    status = "PASS" if not problems else "FAIL"
    print(f"{status} runtime observation contract selftest")
    print("problems:")
    print("\n".join(f"- {item}" for item in problems) if problems else "(none)")
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
