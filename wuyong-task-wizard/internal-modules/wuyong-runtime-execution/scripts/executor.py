#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any


SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import aiskill.runtime_bridge  # noqa: E402


SUPPORTED_ACTIONS = set(aiskill.runtime_bridge.SUPPORTED_ACTIONS)
ACTION_PARAM_REQUIREMENTS: dict[str, list[tuple[str, ...]]] = {
    "execute_command": [("artifact_root",), ("command", "argv")],
    "start_process": [("artifact_root",), ("command", "argv")],
    "stop_process": [("pid", "pid_file")],
    "call_api": [("artifact_root",), ("url", "target_url"), ("allowed_domains",)],
    "trigger_workflow": [("artifact_root",), ("command", "argv", "url", "target_url")],
    "observe_ui": [("artifact_root",), ("url",), ("allowed_domains",)],
    "observe_backend": [("artifact_root",), ("pid", "pid_file", "url")],
    "collect_logs": [("artifact_root",), ("log_paths",), ("allowed_paths",)],
}
POLICY_GATED_FLAGS = (
    "allow_broad_domain",
    "allow_cwd_outside_boundary",
    "allow_redacted_preview",
    "allow_sensitive_env",
    "allow_sensitive_headers",
    "allow_localhost",
    "allow_private_network",
    "allow_shell",
)
VALID_INHERIT_ENV = {"safe", "none", "full"}
READONLY_EXECUTION_RISKS = {"", "unspecified", "readonly", "read_only", "test", "selftest"}
BROAD_ALLOWED_DOMAINS = set(getattr(aiskill.runtime_bridge, "BROAD_ALLOWED_DOMAINS", set()))


def iso(ts: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))


def has_error_code(payload: dict[str, Any], code: str) -> bool:
    return any(isinstance(item, dict) and item.get("code") == code for item in payload.get("errors", []))


def exit_code_for(payload: dict[str, Any], *, strict: bool = False, pipeline: bool = False) -> int:
    status = str(payload.get("status") or "")
    if strict:
        if status in {"OK", "valid"}:
            return 0
        if status == "executed" and payload.get("success") is True:
            return 0
        if status == "unsupported" or has_error_code(payload, "unsupported_action"):
            return 2
        if status in {"failed", "blocked", "FAIL"} or payload.get("success") is False:
            return 1
        return 1
    # Backward-compatible default is pipeline-style: non-zero means the CLI failed to emit a structured result.
    if pipeline:
        return 0 if status in {"OK", "valid", "executed", "failed", "blocked"} else 1
    return 0 if status in {"OK", "valid", "executed", "failed", "blocked"} else 1


def emit(payload: dict[str, Any], fmt: str, *, strict: bool = False, pipeline: bool = False) -> int:
    if fmt == "json":
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2))
    else:
        print(payload.get("status", "UNKNOWN"))
    return exit_code_for(payload, strict=strict, pipeline=pipeline)


def load_work_unit(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict):
        raise ValueError("work_unit must be a JSON object")
    return payload


def has_any(params: dict[str, Any], keys: tuple[str, ...]) -> bool:
    return any(key in params and params.get(key) not in (None, "", []) for key in keys)


def value_present(value: Any) -> bool:
    return value not in (None, "", [])


def work_unit_value(work_unit: dict[str, Any], params: dict[str, Any], key: str) -> Any:
    return params.get(key) if key in params else work_unit.get(key)


def string_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    return [str(value)] if str(value) else []


def normalize_policy_status(status: Any) -> str:
    return str(status or "").strip().lower().replace("-", "_")


def policy_status(work_unit: dict[str, Any], params: dict[str, Any]) -> str:
    candidates: list[str] = []
    for source in (params, work_unit):
        decision = source.get("policy_decision") if isinstance(source, dict) else None
        if isinstance(decision, dict):
            status = normalize_policy_status(decision.get("status"))
            if status:
                candidates.append(status)
        status = normalize_policy_status(source.get("policy_decision_status")) if isinstance(source, dict) else ""
        if status:
            candidates.append(status)
    for status in ("blocked", "needs_user_decision"):
        if status in candidates:
            return status
    for status in ("approved", "not_required"):
        if status in candidates:
            return status
    return ""


def policy_approved_for(work_unit: dict[str, Any], params: dict[str, Any], capability: str) -> bool:
    if policy_status(work_unit, params) != "approved":
        return False
    approved: list[str] = []
    for source in (params, work_unit):
        decision = source.get("policy_decision") if isinstance(source, dict) else None
        if isinstance(decision, dict):
            approved.extend(string_list(decision.get("approved_capabilities")))
            approved.extend(string_list(decision.get("capabilities")))
        if isinstance(source, dict):
            approved.extend(string_list(source.get("approved_capabilities")))
    if not approved:
        return False
    approved_set = set(approved)
    return capability in approved_set


def broad_allowed_domains(params: dict[str, Any], work_unit: dict[str, Any]) -> list[str]:
    values = string_list(params.get("allowed_domains")) + string_list(work_unit.get("allowed_domains"))
    broad: list[str] = []
    seen: set[str] = set()
    for raw_domain in values:
        domain = raw_domain.lower().strip().rstrip(".")
        if not domain:
            continue
        if domain in BROAD_ALLOWED_DOMAINS:
            if domain not in seen:
                seen.add(domain)
                broad.append(domain)
    return broad


def positive_int_problem(params: dict[str, Any], key: str) -> str:
    if key not in params:
        return ""
    try:
        value = int(params.get(key))
    except (TypeError, ValueError):
        return f"params.{key} must be a positive integer"
    if value <= 0:
        return f"params.{key} must be a positive integer"
    return ""


def mutating_api_requested(params: dict[str, Any]) -> bool:
    method = str(params.get("method") or "GET").strip().upper()
    return method not in {"GET", "HEAD"} or ("body" in params and params.get("body") is not None)


def validate_work_unit_payload(work_unit: dict[str, Any]) -> dict[str, Any]:
    problems: list[str] = []
    def add_problem(problem: str) -> None:
        if problem not in problems:
            problems.append(problem)

    if not (work_unit.get("id") or work_unit.get("work_unit_id")):
        add_problem("id or work_unit_id is required")
    action = str(work_unit.get("action") or "")
    if action not in SUPPORTED_ACTIONS:
        add_problem(f"unsupported action: {action}")
    if "target" not in work_unit:
        add_problem("target is required")
    params = work_unit.get("params")
    if not isinstance(params, dict):
        add_problem("params object is required")
        params = {}
    if action in ACTION_PARAM_REQUIREMENTS:
        for alternatives in ACTION_PARAM_REQUIREMENTS[action]:
            if not has_any(params, alternatives):
                if len(alternatives) == 1:
                    add_problem(f"params.{alternatives[0]} is required for {action}")
                else:
                    add_problem(f"one of {', '.join(f'params.{key}' for key in alternatives)} is required for {action}")
    if action in {"execute_command", "start_process", "trigger_workflow"} and isinstance(params.get("command"), str) and not params.get("allow_shell"):
        add_problem("params.command string requires allow_shell=true")
    if action in {"call_api", "observe_ui", "trigger_workflow"} and has_any(params, ("url", "target_url")) and not has_any(params, ("allowed_domains",)):
        add_problem("params.allowed_domains is required for URL-based execution")
    if action == "observe_backend" and has_any(params, ("url",)) and not has_any(params, ("allowed_domains",)):
        add_problem("params.allowed_domains is required for URL-based execution")
    if action in {"call_api", "observe_ui", "observe_backend", "trigger_workflow"} and has_any(params, ("url", "target_url")):
        broad_domains = broad_allowed_domains(params, work_unit)
        if broad_domains and not (params.get("allow_broad_domain") or work_unit.get("allow_broad_domain")):
            add_problem(f"params.allowed_domains is too broad: {', '.join(broad_domains)}")
        if broad_domains and (params.get("allow_broad_domain") or work_unit.get("allow_broad_domain")):
            if not policy_approved_for(work_unit, params, "allow_broad_domain"):
                add_problem("allow_broad_domain=true requires approved policy decision")
        response_bytes_problem = positive_int_problem(params, "max_response_bytes")
        if response_bytes_problem:
            add_problem(response_bytes_problem)
        if mutating_api_requested(params) and not policy_approved_for(work_unit, params, "call_api_mutating"):
            add_problem("mutating API calls require approved policy decision for call_api_mutating")
    if action == "trigger_workflow" and has_any(params, ("command", "argv")) and has_any(params, ("url", "target_url")):
        add_problem("trigger_workflow cannot include both command/argv and url/target_url")
    if action == "observe_backend" and value_present(params.get("pid")) and not value_present(params.get("pid_file")):
        if not policy_approved_for(work_unit, params, "observe_backend_by_pid"):
            add_problem("observe_backend_by_pid requires approved policy decision")
    if action == "observe_backend" and value_present(params.get("pid_file")):
        if str(params.get("pid_file_source") or "").strip() != "runtime_execution_start_process":
            add_problem("params.pid_file_source=runtime_execution_start_process is required for observe_backend pid_file")
    if action == "collect_logs":
        max_bytes_problem = positive_int_problem(params, "max_bytes")
        if max_bytes_problem:
            add_problem(max_bytes_problem)
    for flag in POLICY_GATED_FLAGS:
        if params.get(flag) or work_unit.get(flag):
            if not policy_approved_for(work_unit, params, flag):
                add_problem(f"{flag}=true requires approved policy decision")
    inherit_env = str(params.get("inherit_env") or work_unit.get("inherit_env") or "safe").strip().lower()
    if inherit_env not in VALID_INHERIT_ENV:
        add_problem("inherit_env must be one of safe, none, full")
    if inherit_env == "full" and not policy_approved_for(work_unit, params, "inherit_env_full"):
        add_problem("inherit_env=full requires approved policy decision")
    execution_risk = str(work_unit_value(work_unit, params, "execution_risk") or "unspecified").strip().lower()
    if action == "execute_command" and execution_risk not in READONLY_EXECUTION_RISKS:
        if not (
            policy_approved_for(work_unit, params, f"execute_command_{execution_risk}")
            or policy_approved_for(work_unit, params, "execute_command_non_readonly")
        ):
            add_problem(f"execution_risk={execution_risk} requires approved policy decision for execute_command")
    if action == "start_process" and not policy_approved_for(work_unit, params, "start_process"):
        add_problem("start_process requires approved policy decision")
    if action == "stop_process":
        stop_capability = "stop_process_by_pid" if value_present(params.get("pid")) else "stop_process"
        if not policy_approved_for(work_unit, params, stop_capability):
            add_problem(f"{stop_capability} requires approved policy decision")
    return {
        "status": "valid" if not problems else "FAIL",
        "validation_engine": "manual-action-contract",
        "supported_actions": sorted(SUPPORTED_ACTIONS),
        "problems": problems,
    }


def validation_blocked_result(work_unit: dict[str, Any], validation: dict[str, Any]) -> dict[str, Any]:
    started = time.time()
    problems = validation.get("problems") if isinstance(validation.get("problems"), list) else []
    message = "; ".join(str(problem) for problem in problems) or "work_unit validation failed"
    return {
        "schema_version": "1.0",
        "bridge_version": aiskill.runtime_bridge.BRIDGE_VERSION,
        "work_unit_id": str(work_unit.get("id") or work_unit.get("work_unit_id") or ""),
        "action": str(work_unit.get("action") or ""),
        "target": str(work_unit.get("target") or ""),
        "success": False,
        "status": "blocked",
        "execution_claim": "not_executed",
        "state_change": "work_unit validation failed before execution",
        "observation": {
            "backend_state": {},
            "frontend_state": {},
            "electron_state": {},
            "logs": {},
            "api_response": {},
            "process_state": {},
        },
        "evidence": {
            "artifacts": [],
            "state_delta": [],
            "raw_payload_in_context": False,
        },
        "started_at": iso(started),
        "ended_at": iso(started),
        "duration_seconds": 0,
        "validation": {
            "preflight": "failed",
            "skip_validation": False,
            "problems": problems,
        },
        "errors": [{"code": "work_unit_validation_failed", "message": message, "problems": problems}],
    }


def execute_work_unit(args: argparse.Namespace) -> dict[str, Any]:
    work_unit = load_work_unit(Path(args.work_unit))
    if args.artifact_root:
        params = work_unit.setdefault("params", {})
        if not isinstance(params, dict):
            params = {}
            work_unit["params"] = params
        params.setdefault("artifact_root", args.artifact_root)
    if not args.skip_validation:
        validation = validate_work_unit_payload(work_unit)
        if validation.get("status") != "valid":
            return validation_blocked_result(work_unit, validation)
    # Required bridge call: workflow-runtime -> runtime-execution -> aiskill.runtime_bridge.execute(work_unit)
    result = aiskill.runtime_bridge.execute(work_unit)
    result["validation"] = {
        "preflight": "skipped" if args.skip_validation else "passed",
        "skip_validation": bool(args.skip_validation),
    }
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Execute workflow-runtime work_units through aiskill.runtime_bridge")
    sub = parser.add_subparsers(dest="cmd", required=True)

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--format", choices=("json", "text"), default="text")
    common.add_argument("--strict-exit", action="store_true", help="Return non-zero for failed or blocked execution results")
    common.add_argument("--pipeline-exit", action="store_true", help="Return zero when a structured result was emitted, even if execution failed or blocked")

    p_validate = sub.add_parser("validate-work-unit", parents=[common])
    p_validate.add_argument("--work-unit", required=True)

    p_execute = sub.add_parser("execute-work-unit", parents=[common])
    p_execute.add_argument("--work-unit", required=True)
    p_execute.add_argument("--artifact-root", default="")
    p_execute.add_argument("--output", default="")
    p_execute.add_argument("--skip-validation", action="store_true", help="Execute without CLI preflight validation")

    p_actions = sub.add_parser("list-actions", parents=[common])

    args = parser.parse_args()
    try:
        if args.cmd == "validate-work-unit":
            return emit(validate_work_unit_payload(load_work_unit(Path(args.work_unit))), args.format, strict=args.strict_exit, pipeline=args.pipeline_exit)
        if args.cmd == "execute-work-unit":
            return emit(execute_work_unit(args), args.format, strict=args.strict_exit, pipeline=args.pipeline_exit)
        if args.cmd == "list-actions":
            return emit({"status": "OK", "supported_actions": sorted(SUPPORTED_ACTIONS)}, args.format, strict=args.strict_exit, pipeline=args.pipeline_exit)
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        return emit({"status": "FAIL", "error": str(exc)}, getattr(args, "format", "text"), strict=getattr(args, "strict_exit", False), pipeline=getattr(args, "pipeline_exit", False))
    return emit({"status": "FAIL", "error": "unknown command"}, getattr(args, "format", "text"), strict=getattr(args, "strict_exit", False), pipeline=getattr(args, "pipeline_exit", False))


if __name__ == "__main__":
    raise SystemExit(main())
