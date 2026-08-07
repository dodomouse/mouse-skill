#!/usr/bin/env python3
"""File-based CLI adapter for the canonical Policy Enforcer engine."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
import sys
from typing import Any

SCRIPT_ROOT = Path(__file__).resolve().parent
if str(SCRIPT_ROOT) not in sys.path:
    sys.path.insert(0, str(SCRIPT_ROOT))

from policy_engine import evaluate_policy_decision


DECISIONS = {"allow", "block", "needs_user_decision"}
CATEGORIES = {
    "path", "shell", "git", "browser", "knowledge_write", "context_write",
    "credential", "production", "irreversible_operation", "publish", "external_cost",
}
REQUEST_REQUIRED = {
    "category", "action", "target_paths", "roots", "allowed_paths",
    "no_touch_paths", "risk", "user_confirmation",
}
CONFIRMATION_STATUSES = {"confirmed", "allow", "approved"}
AUTHORIZATION_SOURCES = {
    "explicit_current_user_request", "explicit_user_request", "explicit_user_scope",
    "current_user_instruction", "authorized_scope_expansion",
}


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def emit(payload: dict[str, Any], code: int = 0) -> int:
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    return code


def _string_list_problems(name: str, value: Any) -> list[str]:
    if not isinstance(value, list):
        return [f"{name} must be an array"]
    problems = []
    if any(not isinstance(item, str) for item in value):
        problems.append(f"{name} items must be strings")
    if len({str(item) for item in value}) != len(value):
        problems.append(f"{name} items must be unique")
    return problems


def validate_request_payload(request: Any) -> list[str]:
    if not isinstance(request, dict):
        return ["request must be an object"]
    problems = [f"missing required field: {name}" for name in sorted(REQUEST_REQUIRED - set(request))]
    category = request.get("category")
    if not isinstance(category, str) or category not in CATEGORIES:
        problems.append("category must be a canonical policy category")
    action = request.get("action")
    if not isinstance(action, str) or not action.strip():
        problems.append("action must be a non-empty string")
    for name in ("target_paths", "allowed_paths", "no_touch_paths"):
        if name in request:
            problems.extend(_string_list_problems(name, request.get(name)))
    roots = request.get("roots")
    if not isinstance(roots, dict) or any(not isinstance(value, str) for value in roots.values()):
        problems.append("roots must be an object with string values")
    if not isinstance(request.get("risk"), dict):
        problems.append("risk must be an object")
    confirmation = request.get("user_confirmation")
    if not isinstance(confirmation, dict):
        problems.append("user_confirmation must be an object")
    else:
        status = confirmation.get("status")
        if status is not None and (not isinstance(status, str) or status not in CONFIRMATION_STATUSES):
            problems.append("user_confirmation.status is invalid")
        text = confirmation.get("confirmation_text")
        if text is not None and not isinstance(text, str):
            problems.append("user_confirmation.confirmation_text must be a string")
        source = confirmation.get("authorization_source")
        if source is not None and (not isinstance(source, str) or source not in AUTHORIZATION_SOURCES):
            problems.append("user_confirmation.authorization_source is invalid")
    actions = request.get("user_authorized_actions")
    if actions is not None:
        problems.append("user_authorized_actions is forbidden at the serialized request boundary")
    if "command" in request and not isinstance(request.get("command"), str):
        problems.append("command must be a string")
    if "parameters" in request and not isinstance(request.get("parameters"), dict):
        problems.append("parameters must be an object")
    return problems


def _invalid_request_decision(problems: list[str]) -> dict[str, Any]:
    return {
        "decision": "block",
        "reason": "; ".join(problems) or "invalid policy request",
        "required_user_confirmation": "",
        "safe_alternative": "submit a schema-valid request through the trusted host adapter",
        "evidence_required_after_action": [],
        "authorization_source": None,
        "authorization_scope": None,
        "details": {"schema_problems": problems, "fail_closed": True},
    }


def validate_decision_payload(decision: Any) -> list[str]:
    if not isinstance(decision, dict):
        return ["decision payload must be an object"]
    problems: list[str] = []
    required = {
        "decision", "reason", "required_user_confirmation", "safe_alternative",
        "evidence_required_after_action",
    }
    problems.extend(f"missing required field: {name}" for name in sorted(required - set(decision)))
    raw_decision = decision.get("decision")
    if not isinstance(raw_decision, str) or raw_decision not in DECISIONS:
        problems.append("decision must be allow, block, or needs_user_decision")
    if not isinstance(decision.get("reason"), str) or not decision.get("reason", "").strip():
        problems.append("reason is required")
    for name in ("required_user_confirmation", "safe_alternative"):
        if name in decision and not isinstance(decision.get(name), str):
            problems.append(f"{name} must be a string")
    evidence = decision.get("evidence_required_after_action")
    if not isinstance(evidence, list):
        problems.append("evidence_required_after_action must be a list")
    else:
        if any(not isinstance(item, str) for item in evidence):
            problems.append("evidence_required_after_action items must be strings")
        if len({str(item) for item in evidence}) != len(evidence):
            problems.append("evidence_required_after_action items must be unique")
    for name in ("authorization_source", "authorization_scope"):
        if name in decision and decision.get(name) is not None and not isinstance(decision.get(name), str):
            problems.append(f"{name} must be a string or null")
    digest = decision.get("authorization_instruction_sha256")
    if digest is not None and (not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)):
        problems.append("authorization_instruction_sha256 must be a lowercase SHA-256 digest or null")
    return problems


def decide(request: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(request, dict):
        return _invalid_request_decision(["request must be an object"])
    action = str(request.get("action") or "")
    command = str(request.get("command") or "")
    category = str(request.get("category") or "").strip().lower()
    if not category and action.strip().lower() in CATEGORIES:
        category = action.strip().lower()
    if not category and action.strip().lower().startswith(("git.", "github.", "gh.")):
        category = "git"
    if category not in CATEGORIES or (not action.strip() and not command.strip()):
        return _invalid_request_decision(["category and action or command are required"])
    risk = request.get("risk") if isinstance(request.get("risk"), dict) else {}
    confirmation = request.get("user_confirmation") if isinstance(request.get("user_confirmation"), dict) else {}
    confirmed = str(confirmation.get("status") or "").casefold() in {"confirmed", "allow", "approved"}
    mapped: dict[str, Any] = {
        "category": category,
        "action": action,
        "action_type": action,
        "command": command,
        "parameters": request.get("parameters") or request.get("tool_args") or {},
        "paths": [str(item) for item in request.get("target_paths") or []],
        "allowed_paths": [str(item) for item in request.get("allowed_paths") or []],
        "no_touch_paths": [str(item) for item in request.get("no_touch_paths") or []],
        "confirmed_policy": confirmed,
        "confirmation_text": str(confirmation.get("confirmation_text") or ""),
        "user_authorized_actions": [],
        "requires_confirmation": bool(
            risk.get("destructive")
            or risk.get("production")
            or risk.get("credential")
            or risk.get("external_cost")
            or risk.get("irreversible")
            or risk.get("unauthorized_write_risk") == "present"
        ),
        "engineering_request": str(request.get("engineering_request") or ""),
        "active_task_no": str(request.get("active_task_no") or ""),
        "resume_gate_passed": bool(request.get("resume_gate_passed")),
        "user_confirmation": confirmation,
    }
    if action == "lease_takeover" and str(risk.get("active_lease") or "").casefold() in {"true", "present", "active"}:
        mapped["requires_confirmation"] = True
    if action in {"production_mutation", "irreversible_migration", "paid_external_service", "system_configuration_write"}:
        mapped["action_type"] = action
    result = evaluate_policy_decision(mapped)
    reasons = [str(item) for item in result.get("reasons") or []]
    decision = str(result.get("decision") or "block")
    required_confirmation = ""
    if decision == "needs_user_decision":
        required_confirmation = "explicit-current-user-authorization"
    return {
        "decision": decision,
        "reason": "; ".join(reasons) or "policy decision",
        "required_user_confirmation": required_confirmation,
        "safe_alternative": "stop or use a read-only/current-repository action" if decision != "allow" else "",
        "evidence_required_after_action": ["Verification Gate"] if decision == "allow" else [],
        "authorization_source": result.get("authorization_source"),
        "authorization_instruction_sha256": result.get("authorization_instruction_sha256"),
        "authorization_scope": result.get("authorization_scope"),
        "details": result,
    }


def cmd_decide(args: argparse.Namespace) -> int:
    try:
        request = read_json(Path(args.request))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        return emit(_invalid_request_decision([f"request read failed: {type(exc).__name__}"]), 1)
    problems = validate_request_payload(request)
    if problems:
        return emit(_invalid_request_decision(problems), 1)
    return emit(decide(request))


def cmd_validate_decision(args: argparse.Namespace) -> int:
    try:
        decision = read_json(Path(args.decision))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        return emit({"status": "FAIL", "problems": [f"decision read failed: {type(exc).__name__}"]}, 1)
    problems = validate_decision_payload(decision)
    return emit({"status": "FAIL" if problems else "PASS", "problems": problems}, 1 if problems else 0)


def main() -> int:
    parser = argparse.ArgumentParser(description="Policy Enforcer JSON adapter")
    sub = parser.add_subparsers(dest="command", required=True)
    decide_parser = sub.add_parser("decide")
    decide_parser.add_argument("--request", required=True)
    decide_parser.set_defaults(func=cmd_decide)
    validate = sub.add_parser("validate-decision")
    validate.add_argument("--decision", required=True)
    validate.set_defaults(func=cmd_validate_decision)
    try:
        args = parser.parse_args()
        return int(args.func(args))
    except Exception as exc:
        return emit({"status": "FAIL", "reason": f"{type(exc).__name__}: {exc}"}, 1)


if __name__ == "__main__":
    raise SystemExit(main())
