#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any


DRIVERS = {
    "dry-run",
    "auto-host-readonly",
    "command-template-gated",
    "external-agent-driver-gated",
}
SCHEMAS = {"worker-result", "verifier-result", "loop-iteration-result"}


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        repo_root = Path(__file__).resolve().parents[2]
        try:
            rel_path = path.resolve().relative_to(repo_root).as_posix()
        except ValueError:
            raise
        for ref in (f":{rel_path}", f"HEAD:{rel_path}"):
            proc = subprocess.run(
                ["git", "show", ref], cwd=repo_root,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                encoding="utf-8", errors="strict",
            )
            if proc.returncode == 0:
                return proc.stdout
        raise


def load_json(path: Path) -> Any:
    return json.loads(read_text(path))


def emit(payload: dict[str, Any], fmt: str) -> int:
    if fmt == "json":
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2))
    else:
        print(payload.get("status", "UNKNOWN"))
    ok = {
        "agent_execution_prepared",
        "agent_result_ready",
        "host_capability_required",
        "agent_execution_blocked",
        "dry_run",
        "would_spawn",
        "blocked_by_default",
    }
    return 0 if payload.get("status") in ok else 1


def fail(status: str, code: str, message: str, fmt: str, recoverability: str = "inspect-input") -> int:
    return emit(
        {
            "status": status,
            "error_code": code,
            "message": message,
            "recoverability": recoverability,
            "verified_completion": False,
        },
        fmt,
    )


def policy_path(runtime_root: Path) -> Path:
    return runtime_root / "host-agent-adapter" / "agent-driver-policy.json"


def load_policy(runtime_root: Path) -> dict[str, Any]:
    path = policy_path(runtime_root)
    if not path.exists():
        return {}
    payload = load_json(path)
    return payload if isinstance(payload, dict) else {}


def ensure_under(path: Path, root: Path) -> bool:
    resolved = path.resolve()
    root_resolved = root.resolve()
    return resolved == root_resolved or root_resolved in resolved.parents


def evidence_present(result: dict[str, Any]) -> bool:
    if result.get("evidence_links") or result.get("source_refs"):
        return True
    findings = result.get("findings")
    if isinstance(findings, list):
        for finding in findings:
            if isinstance(finding, dict) and (finding.get("evidence_links") or finding.get("source_refs")):
                return True
    return False


def validate_result(
    result_path: Path,
    schema: str,
    runtime_root: Path,
    expected_assignment_id: str = "",
    expected_binding: dict[str, str] | None = None,
) -> tuple[bool, str]:
    if not result_path.exists():
        return False, "expected_result_missing"
    try:
        result = load_json(result_path)
    except Exception:
        return False, "expected_result_not_json"
    if not isinstance(result, dict):
        return False, "expected_result_not_object"
    if result.get("verified_completion") is True:
        return False, "verified_completion_must_be_false"
    runtime_agent_id = str(result.get("runtime_agent_id") or "")
    spawn_call_id = str(result.get("spawn_call_id") or "")
    if not runtime_agent_id and not spawn_call_id:
        return False, "missing_runtime_agent_id_or_spawn_call_id"
    if runtime_agent_id and spawn_call_id:
        return False, "invalid_runtime_agent_id_and_spawn_call_id"
    if result.get("status") == "done" and not evidence_present(result):
        return False, "done_result_requires_evidence_links_or_source_refs"
    if schema == "worker-result":
        required = (
            "run_id",
            "spawn_request_id",
            "assignment_id",
            "work_unit_id",
            "result_reference",
            "scope",
            "role",
            "status",
            "one_line_result",
            "findings",
        )
        expected = dict(expected_binding or {})
        if expected_assignment_id and not expected.get("assignment_id"):
            expected["assignment_id"] = expected_assignment_id
        for field, value in expected.items():
            if value and str(result.get(field) or "") != str(value):
                return False, f"{field}_mismatch"
    elif schema == "verifier-result":
        required = ("verifier_id", "target_work_unit_id", "status", "challenge_summary", "evidence_review")
    else:
        required = ("iteration_id", "work_unit_id", "status", "one_line_result")
    missing = [field for field in required if result.get(field) in (None, "")]
    if missing:
        return False, "missing_" + "_".join(missing)
    for item in result.get("evidence_links", []):
        text = str(item)
        if text.startswith("ARTIFACT_ROOT/") or "://" in text:
            continue
        candidate = Path(text)
        if candidate.is_absolute() and not ensure_under(candidate, runtime_root):
            return False, "evidence_link_outside_runtime_root"
    return True, ""


def safe_command(
    template: Any,
    dispatch_input: Path,
    expected_result: Path,
    result_schema: str,
    expected_binding: dict[str, str] | None = None,
) -> list[str] | None:
    if not isinstance(template, dict):
        return None
    command = template.get("command")
    if not isinstance(command, list) or not command:
        return None
    values = {
        "dispatch_input": str(dispatch_input),
        "expected_result": str(expected_result),
        "result_schema": result_schema,
    }
    values.update(
        {
            str(key): str(value or "")
            for key, value in dict(expected_binding or {}).items()
        }
    )
    rendered: list[str] = []
    for part in command:
        if not isinstance(part, str):
            return None
        if any(token in part for token in (";", "&&", "||", "`", "$(", "\n")):
            return None
        try:
            rendered.append(part.format(**values))
        except (KeyError, ValueError):
            return None
    return rendered


def prepare_template(
    policy: dict[str, Any],
    dispatch_input: Path,
    expected_result: Path,
    result_schema: str,
    expected_binding: dict[str, str] | None = None,
    runtime_agent_id: str = "",
    spawn_call_id: str = "",
) -> dict[str, Any]:
    if policy.get("allow_command_template_driver") is not True:
        return {
            "status": "agent_execution_blocked",
            "error_code": "command_template_driver_disabled",
            "message": "command-template-gated requires allow_command_template_driver=true in agent-driver-policy.json",
            "recoverability": "configure-agent-driver-policy",
            "verified_completion": False,
        }
    templates = policy.get("agent_command_templates", [])
    if not isinstance(templates, list) or not templates:
        return {
            "status": "agent_execution_blocked",
            "error_code": "agent_command_template_missing",
            "message": "agent_command_templates must contain at least one allowlisted argv template",
            "recoverability": "configure-agent-driver-policy",
            "verified_completion": False,
        }
    runtime_agent_id = str(runtime_agent_id or "").strip()
    spawn_call_id = str(spawn_call_id or "").strip()
    if runtime_agent_id and spawn_call_id:
        return {
            "status": "agent_execution_blocked",
            "error_code": "invalid_prepared_agent_identity",
            "message": "exactly one of runtime_agent_id or spawn_call_id is required",
            "recoverability": "prepare-one-real-agent-identity",
            "verified_completion": False,
        }
    if not runtime_agent_id and not spawn_call_id:
        spawn_call_id = f"auto-command-{uuid.uuid4().hex}"
    binding = dict(expected_binding or {})
    binding["runtime_agent_id"] = runtime_agent_id
    binding["spawn_call_id"] = spawn_call_id
    command = safe_command(
        templates[0],
        dispatch_input,
        expected_result,
        result_schema,
        binding,
    )
    if not command:
        return {
            "status": "agent_execution_blocked",
            "error_code": "agent_command_template_invalid",
            "message": "agent command template must be an argv array without shell metacharacters",
            "recoverability": "fix-agent-driver-policy",
            "verified_completion": False,
        }
    return {
        "status": "agent_execution_prepared",
        "runtime_agent_id": runtime_agent_id,
        "spawn_call_id": spawn_call_id,
        "identity_source": "auto-driver-command-invocation",
        "command": command,
        "verified_completion": False,
    }


def run_template(
    policy: dict[str, Any],
    dispatch_input: Path,
    expected_result: Path,
    result_schema: str,
    runtime_root: Path,
    expected_assignment_id: str = "",
    expected_binding: dict[str, str] | None = None,
    runtime_agent_id: str = "",
    spawn_call_id: str = "",
) -> dict[str, Any]:
    prepared = prepare_template(
        policy,
        dispatch_input,
        expected_result,
        result_schema,
        expected_binding,
        runtime_agent_id,
        spawn_call_id,
    )
    if prepared.get("status") != "agent_execution_prepared":
        return prepared
    command = prepared["command"]
    binding = dict(expected_binding or {})
    binding["runtime_agent_id"] = str(prepared.get("runtime_agent_id") or "")
    binding["spawn_call_id"] = str(prepared.get("spawn_call_id") or "")
    timeout = int(policy.get("timeout_seconds") or 300)
    started = time.time()
    environment = os.environ.copy()
    for field, value in binding.items():
        environment[f"WUYONG_{field.upper()}"] = str(value or "")
    proc = subprocess.run(
        command,
        cwd=runtime_root,
        env=environment,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=timeout,
        check=False,
    )
    log_path = runtime_root / "host-agent-adapter" / "agent-driver-last-run.json"
    write_json(
        log_path,
        {
            "command": command,
            "runtime_agent_id": binding["runtime_agent_id"],
            "spawn_call_id": binding["spawn_call_id"],
            "returncode": proc.returncode,
            "stdout_tail": proc.stdout[-4000:],
            "stderr_tail": proc.stderr[-4000:],
            "started_at": started,
            "finished_at": time.time(),
            "raw_evidence_policy": "artifact-root-only",
        },
    )
    if proc.returncode != 0:
        return {
            "status": "agent_execution_failed",
            "error_code": "agent_command_failed",
            "message": f"agent command returned {proc.returncode}",
            "agent_driver_log": str(log_path),
            "verified_completion": False,
        }
    ok, reason = validate_result(
        expected_result,
        result_schema,
        runtime_root,
        expected_assignment_id,
        binding,
    )
    if not ok:
        return {
            "status": "result_schema_invalid",
            "error_code": reason,
            "message": "agent command completed but result JSON did not satisfy schema",
            "expected_result": str(expected_result),
            "agent_driver_log": str(log_path),
            "verified_completion": False,
        }
    return {
        "status": "agent_result_ready",
        "expected_result": str(expected_result),
        "result_schema": result_schema,
        "agent_driver_log": str(log_path),
        "runtime_agent_id": binding["runtime_agent_id"],
        "spawn_call_id": binding["spawn_call_id"],
        "verified_completion": False,
    }


def expected_binding_from_args(args: argparse.Namespace) -> dict[str, str]:
    return {
        "run_id": str(getattr(args, "expected_run_id", "") or ""),
        "spawn_request_id": str(
            getattr(args, "expected_spawn_request_id", "") or ""
        ),
        "assignment_id": str(getattr(args, "expected_assignment_id", "") or ""),
        "work_unit_id": str(getattr(args, "expected_work_unit_id", "") or ""),
        "result_reference": str(
            getattr(args, "expected_result_reference", "") or ""
        ),
    }


def prepare_dispatch(args: argparse.Namespace) -> dict[str, Any]:
    dispatch_input = Path(args.dispatch_input).resolve()
    expected_result = Path(args.expected_result).resolve()
    runtime_root = Path(args.runtime_root).resolve()
    runtime_root.mkdir(parents=True, exist_ok=True)
    if args.driver not in DRIVERS:
        return {
            "status": "agent_execution_blocked",
            "error_code": "unsupported_driver",
            "message": args.driver,
            "recoverability": "choose-supported-driver",
            "verified_completion": False,
        }
    if args.result_schema not in SCHEMAS:
        return {
            "status": "result_schema_invalid",
            "error_code": "unsupported_result_schema",
            "message": args.result_schema,
            "recoverability": "choose-supported-schema",
            "verified_completion": False,
        }
    if not dispatch_input.exists():
        return {
            "status": "agent_execution_blocked",
            "error_code": "dispatch_input_missing",
            "message": str(dispatch_input),
            "recoverability": "prepare-dispatch-input-first",
            "verified_completion": False,
        }
    if args.driver == "dry-run":
        return {
            "status": "dry_run",
            "would_spawn": True,
            "dispatch_input": str(dispatch_input),
            "expected_result": str(expected_result),
            "result_schema": args.result_schema,
            "driver": args.driver,
            "creates_result": False,
            "verified_completion": False,
            "raw_evidence_policy": "artifact-root-only",
        }
    if args.driver == "external-agent-driver-gated":
        return {
            "status": "agent_execution_blocked",
            "error_code": "external_agent_driver_blocked_by_default",
            "message": "external-agent-driver-gated requires explicit policy decision and user confirmation",
            "recoverability": "request-policy-decision",
            "verified_completion": False,
        }
    if args.driver == "auto-host-readonly":
        return {
            "status": "host_capability_required",
            "error_code": "auto_host_backend_missing",
            "message": "No real host agent execution backend is configured; same-session role play is not evidence.",
            "recoverability": "configure-auto-agent-driver-or-use-host-delegation",
            "dispatch_input": str(dispatch_input),
            "expected_result": str(expected_result),
            "result_schema": args.result_schema,
            "driver": args.driver,
            "verified_completion": False,
            "raw_evidence_policy": "artifact-root-only",
        }
    return prepare_template(
        load_policy(runtime_root),
        dispatch_input,
        expected_result,
        args.result_schema,
        expected_binding_from_args(args),
    )


def run_dispatch(args: argparse.Namespace) -> dict[str, Any]:
    dispatch_input = Path(args.dispatch_input).resolve()
    expected_result = Path(args.expected_result).resolve()
    runtime_root = Path(args.runtime_root).resolve()
    runtime_root.mkdir(parents=True, exist_ok=True)
    if args.driver not in DRIVERS:
        return {
            "status": "agent_execution_blocked",
            "error_code": "unsupported_driver",
            "message": args.driver,
            "recoverability": "choose-supported-driver",
            "verified_completion": False,
        }
    if args.result_schema not in SCHEMAS:
        return {
            "status": "result_schema_invalid",
            "error_code": "unsupported_result_schema",
            "message": args.result_schema,
            "recoverability": "choose-supported-schema",
            "verified_completion": False,
        }
    if not dispatch_input.exists():
        return {
            "status": "agent_execution_blocked",
            "error_code": "dispatch_input_missing",
            "message": str(dispatch_input),
            "recoverability": "prepare-dispatch-input-first",
            "verified_completion": False,
        }
    if args.driver == "dry-run":
        return {
            "status": "dry_run",
            "would_spawn": True,
            "dispatch_input": str(dispatch_input),
            "expected_result": str(expected_result),
            "result_schema": args.result_schema,
            "driver": args.driver,
            "creates_result": False,
            "verified_completion": False,
            "raw_evidence_policy": "artifact-root-only",
        }
    if args.driver == "external-agent-driver-gated":
        return {
            "status": "agent_execution_blocked",
            "error_code": "external_agent_driver_blocked_by_default",
            "message": "external-agent-driver-gated requires explicit policy decision and user confirmation",
            "recoverability": "request-policy-decision",
            "verified_completion": False,
        }
    if args.driver == "auto-host-readonly":
        return {
            "status": "host_capability_required",
            "error_code": "auto_host_backend_missing",
            "message": "No real host agent execution backend is configured; same-session role play is not evidence.",
            "recoverability": "configure-auto-agent-driver-or-use-host-delegation",
            "dispatch_input": str(dispatch_input),
            "expected_result": str(expected_result),
            "result_schema": args.result_schema,
            "driver": args.driver,
            "verified_completion": False,
            "raw_evidence_policy": "artifact-root-only",
        }
    runtime_agent_id = str(
        getattr(args, "expected_runtime_agent_id", "") or ""
    ).strip()
    spawn_call_id = str(
        getattr(args, "expected_spawn_call_id", "") or ""
    ).strip()
    if bool(runtime_agent_id) == bool(spawn_call_id):
        return {
            "status": "agent_execution_blocked",
            "error_code": (
                "invalid_prepared_agent_identity"
                if runtime_agent_id and spawn_call_id
                else "prepared_agent_identity_required"
            ),
            "message": "run-dispatch requires exactly one prepared runtime_agent_id or spawn_call_id",
            "recoverability": "prepare-dispatch-before-run-dispatch",
            "verified_completion": False,
        }
    expected_binding = expected_binding_from_args(args)
    return run_template(
        load_policy(runtime_root),
        dispatch_input,
        expected_result,
        args.result_schema,
        runtime_root,
        str(args.expected_assignment_id or ""),
        expected_binding,
        runtime_agent_id,
        spawn_call_id,
    )


def main() -> int:
    argv = sys.argv[1:]
    if "--format" in argv:
        idx = argv.index("--format")
        if idx + 1 < len(argv):
            value = argv[idx + 1]
            del argv[idx : idx + 2]
            argv = ["--format", value, *argv]
    parser = argparse.ArgumentParser(prog="auto_agent_driver.py")
    parser.add_argument("--format", choices=("json", "text"), default="json")
    sub = parser.add_subparsers(dest="cmd")
    for command in ("prepare-dispatch", "run-dispatch"):
        dispatch_command = sub.add_parser(command)
        dispatch_command.add_argument("--dispatch-input", required=True)
        dispatch_command.add_argument("--expected-result", required=True)
        dispatch_command.add_argument(
            "--result-schema",
            choices=sorted(SCHEMAS),
            required=True,
        )
        dispatch_command.add_argument("--driver", choices=sorted(DRIVERS), required=True)
        dispatch_command.add_argument("--runtime-root", required=True)
        dispatch_command.add_argument("--expected-run-id", default="")
        dispatch_command.add_argument("--expected-spawn-request-id", default="")
        dispatch_command.add_argument("--expected-assignment-id", default="")
        dispatch_command.add_argument("--expected-work-unit-id", default="")
        dispatch_command.add_argument("--expected-result-reference", default="")
        dispatch_command.add_argument("--expected-runtime-agent-id", default="")
        dispatch_command.add_argument("--expected-spawn-call-id", default="")
    args = parser.parse_args(argv)
    try:
        if args.cmd == "prepare-dispatch":
            return emit(prepare_dispatch(args), args.format)
        if args.cmd == "run-dispatch":
            return emit(run_dispatch(args), args.format)
    except subprocess.TimeoutExpired:
        return fail("agent_execution_failed", "agent_command_timeout", "agent command timed out", args.format, "increase-timeout-or-fix-driver")
    except Exception as exc:  # noqa: BLE001 - CLI boundary.
        return fail("agent_execution_failed", "auto_agent_driver_exception", str(exc), args.format)
    return fail("agent_execution_blocked", "unknown_command", "Unsupported auto_agent_driver command", args.format)


if __name__ == "__main__":
    raise SystemExit(main())
