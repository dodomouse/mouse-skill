#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from tempfile import TemporaryDirectory


MODULE_DIR = Path(__file__).resolve().parents[1]
ROOT = next(
    (parent for parent in MODULE_DIR.parents if (parent / "wuyong-skill-versions.md").exists()),
    list(MODULE_DIR.parents)[-1],
)
RUNTIME_SCRIPTS = MODULE_DIR / "scripts"
if str(RUNTIME_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(RUNTIME_SCRIPTS))

from aiskill import runtime_bridge  # noqa: E402
import executor  # noqa: E402


def execute(payload: dict) -> dict:
    params = payload.setdefault("params", {})
    if payload.get("action") in {"execute_command", "start_process"} and "cwd" not in params:
        allowed_paths = params.get("allowed_paths") or payload.get("allowed_paths") or []
        if not allowed_paths and params.get("artifact_root"):
            allowed_paths = [str(Path(params["artifact_root"]).expanduser().resolve().parent)]
            params["allowed_paths"] = allowed_paths
            payload["allowed_paths"] = allowed_paths
        if allowed_paths:
            params["cwd"] = str(allowed_paths[0])
    result = runtime_bridge.execute(payload)
    assert_standard(result)
    return result


def assert_standard(result: dict) -> None:
    for field in ("work_unit_id", "success", "status", "execution_claim", "state_change", "observation", "evidence", "errors"):
        assert field in result, result
    assert result["evidence"]["raw_payload_in_context"] is False, result


def assert_error(result: dict, code: str) -> None:
    errors = result.get("errors") or []
    assert any(isinstance(item, dict) and item.get("code") == code for item in errors), result


def native_delete_command(target: Path) -> list[str]:
    if os.name == "nt":
        return [
            os.environ.get("COMSPEC", "cmd.exe"),
            "/d",
            "/c",
            "del",
            "/f",
            "/q",
            str(target),
        ]
    return ["/bin/rm", "-f", "--", str(target)]


def _receive_complete_http_request(conn: socket.socket) -> None:
    """Drain one bounded HTTP request so Windows closes the socket with FIN, not RST."""

    conn.settimeout(5)
    request = bytearray()
    header_end = -1
    while header_end < 0:
        chunk = conn.recv(4096)
        if not chunk:
            raise ConnectionError("client closed before completing HTTP request headers")
        request.extend(chunk)
        if len(request) > 64 * 1024:
            raise ValueError("HTTP request headers exceed the selftest limit")
        header_end = request.find(b"\r\n\r\n")

    header_bytes = bytes(request[:header_end])
    body_bytes = request[header_end + 4 :]
    content_length = 0
    for line in header_bytes.split(b"\r\n")[1:]:
        name, separator, value = line.partition(b":")
        if separator and name.strip().lower() == b"content-length":
            content_length = int(value.strip())
            if content_length < 0 or content_length > 1024 * 1024:
                raise ValueError("HTTP request body exceeds the selftest limit")
            break

    while len(body_bytes) < content_length:
        chunk = conn.recv(min(4096, content_length - len(body_bytes)))
        if not chunk:
            raise ConnectionError("client closed before completing HTTP request body")
        body_bytes.extend(chunk)


def local_http_response_socket(
    body: bytes = b"ok",
) -> tuple[
    socket.socket,
    threading.Thread,
    int,
    threading.Event,
    list[str],
]:
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = int(server.getsockname()[1])
    request_complete = threading.Event()
    server_errors: list[str] = []

    def serve_once() -> None:
        try:
            conn, _addr = server.accept()
        except OSError as exc:
            server_errors.append(f"{type(exc).__name__}: {exc}")
            return
        try:
            with conn:
                _receive_complete_http_request(conn)
                request_complete.set()
                conn.sendall(
                    b"HTTP/1.1 200 OK\r\n"
                    b"Set-Cookie: session=secret\r\n"
                    b"X-Api-Key: secret-key\r\n"
                    b"X-Trace: visible\r\n"
                    + f"Content-Length: {len(body)}\r\n".encode("ascii")
                    + b"Connection: close\r\n"
                    + b"\r\n"
                    + body
                )
        except (ConnectionError, OSError, ValueError) as exc:
            server_errors.append(f"{type(exc).__name__}: {exc}")

    thread = threading.Thread(target=serve_once, daemon=True)
    thread.start()
    return server, thread, port, request_complete, server_errors


def params_schema_for_action(schema: dict, action: str) -> dict:
    for rule in schema.get("allOf", []):
        rule_action = rule.get("if", {}).get("properties", {}).get("action", {}).get("const")
        if rule_action == action:
            return rule.get("then", {}).get("properties", {}).get("params", {})
    return {}


def collected_required_sets(node: object) -> list[set[str]]:
    sets: list[set[str]] = []
    if isinstance(node, dict):
        required = node.get("required")
        if isinstance(required, list):
            sets.append({str(item) for item in required})
        for value in node.values():
            sets.extend(collected_required_sets(value))
    elif isinstance(node, list):
        for item in node:
            sets.extend(collected_required_sets(item))
    return sets


def requirement_group_present(params_schema: dict, alternatives: tuple[str, ...]) -> bool:
    required_sets = collected_required_sets(params_schema)
    return all(any(field in required_set for required_set in required_sets) for field in alternatives)


def policy_evaluation(capability: str, action_type: str = "shell") -> dict:
    return {
        "adapter_capability": capability,
        "request": {
            "category": action_type,
            "action": action_type,
            "action_type": action_type,
        },
    }


def register_policy(work_unit: dict, capability: str, action_type: str) -> None:
    engine = runtime_bridge._policy_engine_module()  # noqa: SLF001 - same-process host boundary selftest
    context = engine.AuthorizationContext(
        authorized_actions=frozenset({action_type}),
        authorization_source="explicit_current_user_request",
        instruction_sha256="0" * 64,
    )
    runtime_bridge.register_trusted_policy_authorization(
        work_unit,
        capability,
        policy_evaluation(capability, action_type)["request"],
        context,
    )


def register_execution_policy(
    work_unit: dict,
    *authorized_actions: str,
) -> dict:
    engine = runtime_bridge._policy_engine_module()  # noqa: SLF001 - same-process host boundary selftest
    context = engine.AuthorizationContext(
        authorized_actions=frozenset(authorized_actions),
        authorization_source="explicit_current_user_request",
        instruction_sha256="1" * 64,
    )
    return runtime_bridge.register_trusted_execution_authorization(
        work_unit,
        context,
    )


def register_destructive_execution_policy(
    work_unit: dict,
    *,
    targets: list[Path],
    scopes: list[Path],
) -> dict:
    engine = runtime_bridge._policy_engine_module()  # noqa: SLF001
    context = engine.AuthorizationContext(
        authorized_actions=frozenset({"shell"}),
        authorization_source="explicit_current_user_request",
        instruction_sha256="2" * 64,
        destructive_target_paths=frozenset(str(path) for path in targets),
        destructive_scope_paths=frozenset(str(path) for path in scopes),
    )
    return runtime_bridge.register_trusted_execution_authorization(work_unit, context)


def execution_policy_error(work_unit: dict) -> tuple[str, str]:
    params = work_unit.get("params") if isinstance(work_unit.get("params"), dict) else {}
    risk = runtime_bridge._execution_risk(work_unit, params)  # noqa: SLF001
    request = runtime_bridge.execution_policy_request(work_unit, params)
    return runtime_bridge._execution_policy_error(  # noqa: SLF001
        work_unit,
        params,
        request,
        risk,
    )


def assert_schema_validator_alignment() -> None:
    schema = json.loads((MODULE_DIR / "templates" / "work-unit.schema.json").read_text(encoding="utf-8"))
    assert set(schema["properties"]["action"]["enum"]) == executor.SUPPORTED_ACTIONS, schema["properties"]["action"]["enum"]
    top_level_properties = schema["properties"]
    params_properties = schema["properties"]["params"]["properties"]
    for flag in executor.POLICY_GATED_FLAGS:
        assert flag in params_properties, flag
        assert flag in top_level_properties, flag
    for field in ("inherit_env", "execution_risk", "policy_evaluation", "resolve_host_for_network_policy", "task_identity"):
        assert field in params_properties, field
        assert field in top_level_properties, field
    assert "max_response_bytes" in params_properties
    assert "process_record" in params_properties
    assert "process_started_by_current_task" not in params_properties
    assert "policy_decision_status" not in params_properties
    action_rules = {
        rule["if"]["properties"]["action"]["const"]
        for rule in schema.get("allOf", [])
        if isinstance(rule, dict) and rule.get("if", {}).get("properties", {}).get("action", {}).get("const")
    }
    assert set(executor.ACTION_PARAM_REQUIREMENTS) <= action_rules, action_rules
    for action, requirements in executor.ACTION_PARAM_REQUIREMENTS.items():
        params_schema = params_schema_for_action(schema, action)
        assert params_schema, action
        for alternatives in requirements:
            assert requirement_group_present(params_schema, alternatives), (action, alternatives, params_schema)


def main() -> int:
    assert_schema_validator_alignment()
    with TemporaryDirectory(prefix="wuyong-runtime-execution-boundary-") as tmp:
        tmp_dir = Path(tmp)
        artifact_root = tmp_dir / "artifacts"
        allowed = tmp_dir / "allowed"
        no_touch = allowed / "no-touch"
        outside = tmp_dir / "outside"
        for path in (artifact_root, allowed, no_touch, outside):
            path.mkdir(parents=True, exist_ok=True)

        state_file = allowed / "state.txt"
        success = execute(
            {
                "id": "boundary-success",
                "action": "execute_command",
                "target": "command",
                "allowed_paths": [str(allowed)],
                "no_touch_paths": [str(no_touch)],
                "params": {
                    "artifact_root": str(artifact_root / "success"),
                    "allowed_paths": [str(allowed)],
                    "no_touch_paths": [str(no_touch)],
                    "command": [
                        sys.executable,
                        "-c",
                        "from pathlib import Path; import sys; print('ghp_1234567890abcdef sk-1234567890abcdef eyJhbGciOiJIUzI1NiJ9.e30.sig'); Path(sys.argv[1]).write_text('changed', encoding='utf-8')",
                        str(state_file),
                    ],
                    "state_files": [str(state_file)],
                    "allow_redacted_preview": True,
                    "policy_evaluation": policy_evaluation("allow_redacted_preview"),
                    "timeout_seconds": 10,
                },
            }
        )
        assert success["success"] is True, success
        logs_json = json.dumps(success["observation"]["logs"], ensure_ascii=False)
        assert success["observation"]["logs"]["stdio"]["stdout_bytes"] > 0, success
        assert "ghp_1234567890abcdef" not in logs_json, success
        assert "sk-1234567890abcdef" not in logs_json, success
        assert "eyJhbGciOiJIUzI1NiJ9.e30.sig" not in logs_json, success
        command_metadata = Path(success["evidence"]["artifacts"][0]).read_text(encoding="utf-8")
        assert "ghp_1234567890abcdef" not in command_metadata, command_metadata
        assert "sk-1234567890abcdef" not in command_metadata, command_metadata
        assert "eyJhbGciOiJIUzI1NiJ9.e30.sig" not in command_metadata, command_metadata
        assert '"raw_command_in_artifact": false' in command_metadata, command_metadata

        preview_without_policy = execute(
            {
                "id": "preview-without-policy",
                "action": "execute_command",
                "target": "command",
                "params": {
                    "artifact_root": str(artifact_root / "preview-without-policy"),
                    "command": [sys.executable, "-c", "print('no')"],
                    "allow_redacted_preview": True,
                },
            }
        )
        assert preview_without_policy["status"] == "blocked", preview_without_policy
        assert_error(preview_without_policy, "policy_decision_required")

        write_risk_without_policy = execute(
            {
                "id": "write-risk-without-policy",
                "action": "execute_command",
                "target": "command",
                "params": {
                    "artifact_root": str(artifact_root / "write-risk-without-policy"),
                    "command": [sys.executable, "-c", "print('no')"],
                    "execution_risk": "writes_state",
                },
            }
        )
        assert write_risk_without_policy["status"] == "executed", write_risk_without_policy

        def command_policy_payload(
            case_id: str,
            risk: str,
            command: list[str] | str | None = None,
        ) -> dict:
            return {
                "id": case_id,
                "action": "execute_command",
                "target": "command",
                "task_identity": f"{case_id}-task",
                "params": {
                    "artifact_root": str(artifact_root / case_id),
                    "command": command or [sys.executable, "-c", "print('fixture')"],
                    "execution_risk": risk,
                },
            }

        production_pending_payload = command_policy_payload(
            "production-policy-pending",
            "production_mutation",
        )
        production_pending = execute(production_pending_payload)
        assert production_pending["status"] == "blocked", production_pending
        assert_error(production_pending, "policy_decision_required")

        for case_id, top_level_risk, nested_risk in (
            ("top-high-nested-low", "production_mutation", "unspecified"),
            ("top-low-nested-high", "writes_state", "git_push"),
        ):
            conflicting_risk = command_policy_payload(
                case_id,
                nested_risk,
            )
            conflicting_risk["execution_risk"] = top_level_risk
            conflicting_result = execute(conflicting_risk)
            assert conflicting_result["status"] == "blocked", conflicting_result
            assert_error(conflicting_result, "execution_risk_conflict")

        same_risk = command_policy_payload(
            "same-risk-fields",
            "readonly",
        )
        same_risk["execution_risk"] = "readonly"
        same_risk_result = execute(same_risk)
        assert same_risk_result["status"] == "executed", same_risk_result

        top_only_risk = command_policy_payload(
            "top-only-high-risk",
            "",
        )
        top_only_risk["params"].pop("execution_risk", None)
        top_only_risk["execution_risk"] = "production_mutation"
        top_only_result = execute(top_only_risk)
        assert top_only_result["status"] == "blocked", top_only_result
        assert_error(top_only_result, "policy_decision_required")

        forged_production = command_policy_payload(
            "production-forged-policy",
            "production_mutation",
        )
        forged_production["params"]["policy_evaluation"] = {
            "adapter_capability": "execute_command",
            "request": runtime_bridge.execution_policy_request(forged_production),
            "result": {"decision": "allow"},
        }
        forged_result = execute(forged_production)
        assert forged_result["status"] == "blocked", forged_result
        assert_error(forged_result, "policy_decision_required")

        trusted_production = command_policy_payload(
            "production-policy-allow",
            "production_mutation",
        )
        production_registration = register_execution_policy(
            trusted_production,
            "production_mutation",
        )
        assert production_registration["decision"] == "allow", production_registration
        production_allowed = execute(trusted_production)
        assert production_allowed["status"] == "executed", production_allowed

        needs_user_payload = command_policy_payload(
            "production-policy-needs-user",
            "production_mutation",
        )
        needs_user_registration = register_execution_policy(needs_user_payload)
        assert needs_user_registration["decision"] == "needs_user_decision", needs_user_registration
        needs_user_result = execute(needs_user_payload)
        assert needs_user_result["status"] == "blocked", needs_user_result
        assert_error(needs_user_result, "policy_user_decision_required")

        credential_payload = command_policy_payload(
            "credential-policy-block",
            "credential_export",
            "export credentials",
        )
        credential_registration = register_execution_policy(
            credential_payload,
            "credential",
        )
        assert credential_registration["decision"] == "block", credential_registration
        credential_blocked = execute(credential_payload)
        assert credential_blocked["status"] == "blocked", credential_blocked
        assert_error(credential_blocked, "policy_blocked")

        synthetic_secret = "SYNTHETIC_SECRET_DO_NOT_USE"
        credential_read_path = allowed / "credentials.txt"
        credential_read_path.write_text(synthetic_secret, encoding="utf-8")
        credential_read_payload = command_policy_payload(
            "credential-read-path-block",
            "unspecified",
            ["cmd", "/c", "type", str(credential_read_path)],
        )
        credential_read_payload["allowed_paths"] = [str(allowed)]
        credential_read_payload["params"].update(
            {
                "allowed_paths": [str(allowed)],
                "cwd": str(allowed),
                "implementation_root": str(allowed),
            }
        )
        credential_read_result = execute(credential_read_payload)
        assert credential_read_result["status"] == "blocked", credential_read_result
        assert_error(credential_read_result, "policy_decision_required")
        credential_artifact = Path(
            credential_read_payload["params"]["artifact_root"]
        ) / "stdout.log"
        if credential_artifact.exists():
            assert synthetic_secret not in credential_artifact.read_text(
                encoding="utf-8",
                errors="replace",
            )

        delete_target = allowed / "policy-delete-me.txt"
        delete_target.write_text("delete", encoding="utf-8")
        destructive_payload = command_policy_payload(
            "scoped-destructive-policy",
            "writes_state",
            native_delete_command(delete_target),
        )
        destructive_payload["allowed_paths"] = [str(allowed)]
        destructive_payload["params"].update(
            {
                "allowed_paths": [str(allowed)],
                "cwd": str(allowed),
                "implementation_root": str(allowed),
                "state_files": [str(delete_target)],
            }
        )
        destructive_pending = execute(json.loads(json.dumps(destructive_payload)))
        assert destructive_pending["status"] == "blocked", destructive_pending
        assert_error(destructive_pending, "policy_decision_required")
        destructive_registration = register_destructive_execution_policy(
            destructive_payload,
            targets=[delete_target],
            scopes=[allowed],
        )
        assert destructive_registration["decision"] == "allow", destructive_registration
        destructive_result = execute(destructive_payload)
        assert destructive_result["status"] == "executed", destructive_result
        assert not delete_target.exists(), destructive_result

        mismatch_target = allowed / "policy-mismatch.txt"
        mismatch_target.write_text("keep", encoding="utf-8")
        mismatch_payload = command_policy_payload(
            "scoped-destructive-mismatch",
            "writes_state",
            native_delete_command(mismatch_target),
        )
        mismatch_payload["params"]["implementation_root"] = str(allowed)
        mismatch_registration = register_destructive_execution_policy(
            mismatch_payload,
            targets=[delete_target],
            scopes=[allowed],
        )
        assert mismatch_registration["decision"] == "block", mismatch_registration
        assert mismatch_target.read_text(encoding="utf-8") == "keep"

        no_touch_target = no_touch / "policy-no-touch.txt"
        no_touch_target.write_text("keep", encoding="utf-8")
        no_touch_payload = command_policy_payload(
            "scoped-destructive-no-touch",
            "writes_state",
            native_delete_command(no_touch_target),
        )
        no_touch_payload["no_touch_paths"] = [str(no_touch)]
        no_touch_payload["params"].update(
            {
                "implementation_root": str(allowed),
                "no_touch_paths": [str(no_touch)],
            }
        )
        no_touch_registration = register_destructive_execution_policy(
            no_touch_payload,
            targets=[no_touch_target],
            scopes=[allowed],
        )
        assert no_touch_registration["decision"] == "block", no_touch_registration
        assert no_touch_target.read_text(encoding="utf-8") == "keep"

        changed_after_policy = command_policy_payload(
            "production-policy-command-changed",
            "production_mutation",
        )
        register_execution_policy(changed_after_policy, "production_mutation")
        changed_after_policy["params"]["command"] = [
            sys.executable,
            "-c",
            "print('different final command')",
        ]
        changed_result = execute(changed_after_policy)
        assert changed_result["status"] == "blocked", changed_result
        assert_error(changed_result, "policy_decision_required")

        one_time_payload = command_policy_payload(
            "production-policy-one-time",
            "production_mutation",
        )
        register_execution_policy(one_time_payload, "production_mutation")
        wrong_task_payload = json.loads(json.dumps(one_time_payload))
        wrong_task_payload["id"] = "production-policy-wrong-task"
        wrong_task_payload["task_identity"] = "different-task-identity"
        wrong_task_payload["params"]["artifact_root"] = str(
            artifact_root / "production-policy-wrong-task"
        )
        wrong_task_result = execute(wrong_task_payload)
        assert wrong_task_result["status"] == "blocked", wrong_task_result
        assert_error(wrong_task_result, "policy_decision_required")
        same_task_clone = json.loads(json.dumps(one_time_payload))
        same_task_clone["id"] = "production-policy-same-task-clone"
        same_task_clone["params"]["artifact_root"] = str(
            artifact_root / "production-policy-same-task-clone"
        )
        same_task_clone_result = execute(same_task_clone)
        assert same_task_clone_result["status"] == "blocked", same_task_clone_result
        assert_error(same_task_clone_result, "policy_decision_required")

        ambiguous_task_payload = command_policy_payload(
            "production-policy-ambiguous-task",
            "production_mutation",
        )
        ambiguous_task_payload["params"]["task_identity"] = "different-nested-task"
        try:
            register_execution_policy(ambiguous_task_payload, "production_mutation")
        except ValueError as exc:
            assert "task identity is required" in str(exc), exc
        else:
            raise AssertionError("conflicting task identity aliases were accepted")
        ambiguous_task_result = execute(ambiguous_task_payload)
        assert ambiguous_task_result["status"] == "blocked", ambiguous_task_result
        assert_error(ambiguous_task_result, "policy_decision_required")

        first_use = execute(one_time_payload)
        assert first_use["status"] == "executed", first_use
        second_use = execute(one_time_payload)
        assert second_use["status"] == "blocked", second_use
        assert_error(second_use, "policy_decision_required")

        omission_payload = command_policy_payload(
            "production-risk-omission",
            "unspecified",
            "deploy production",
        )
        omission_result = execute(omission_payload)
        assert omission_result["status"] == "blocked", omission_result
        assert_error(omission_result, "policy_decision_required")

        # These commands are classified, not executed. Keep the supported
        # command names independent of the interpreter that runs this test
        # (for example, python3 versus its python3.14 real path).
        for readonly_command in (
            ["rg", "purchase paid service", "docs"],
            ["python3", "-c", "print('deploy production')"],
        ):
            readonly_payload = command_policy_payload(
                "readonly-risk-language",
                "unspecified",
                readonly_command,
            )
            readonly_code, readonly_message = execution_policy_error(readonly_payload)
            assert readonly_code == "", (readonly_code, readonly_message)

        for git_risk, git_command, authorizations, expected_decision in (
            ("git_commit", ["git", "commit", "--allow-empty", "-m", "fixture"], ("commit",), "allow"),
            ("git_push", ["git", "push", "origin", "main"], ("push",), "allow"),
            ("git_force_push", ["git", "push", "--force", "origin", "main"], ("push",), "block"),
        ):
            git_payload = command_policy_payload(
                f"{git_risk}-policy",
                git_risk,
                git_command,
            )
            pending_code, _ = execution_policy_error(git_payload)
            assert pending_code == "policy_decision_required", (git_risk, pending_code)
            registration = register_execution_policy(git_payload, *authorizations)
            assert registration["decision"] == expected_decision, registration
            final_code, _ = execution_policy_error(git_payload)
            assert final_code == (
                "" if expected_decision == "allow" else "policy_blocked"
            ), (git_risk, final_code)

        cwd_blocked = execute(
            {
                "id": "cwd-outside",
                "action": "execute_command",
                "target": "command",
                "params": {
                    "artifact_root": str(artifact_root / "cwd"),
                    "cwd": str(outside),
                    "command": [sys.executable, "-c", "print('no')"],
                },
            }
        )
        assert cwd_blocked["status"] == "blocked", cwd_blocked
        assert_error(cwd_blocked, "path_outside_allowed_boundary")

        state_blocked = execute(
            {
                "id": "state-outside",
                "action": "execute_command",
                "target": "command",
                "allowed_paths": [str(allowed)],
                "params": {
                    "artifact_root": str(artifact_root / "state"),
                    "allowed_paths": [str(allowed)],
                    "command": [sys.executable, "-c", "print('no')"],
                    "state_files": [str(outside / "state.txt")],
                },
            }
        )
        assert state_blocked["status"] == "blocked", state_blocked
        assert_error(state_blocked, "path_outside_allowed_boundary")

        no_touch_log = no_touch / "secret.log"
        no_touch_log.write_text("secret", encoding="utf-8")
        no_touch_blocked = execute(
            {
                "id": "log-no-touch",
                "action": "collect_logs",
                "target": "logs",
                "allowed_paths": [str(allowed)],
                "no_touch_paths": [str(no_touch)],
                "params": {
                    "artifact_root": str(artifact_root / "logs"),
                    "allowed_paths": [str(allowed)],
                    "no_touch_paths": [str(no_touch)],
                    "log_paths": [str(no_touch_log)],
                },
            }
        )
        assert no_touch_blocked["status"] == "blocked", no_touch_blocked
        assert_error(no_touch_blocked, "path_inside_no_touch_boundary")

        missing_logs = execute(
            {
                "id": "missing-logs",
                "action": "collect_logs",
                "target": "logs",
                "allowed_paths": [str(allowed)],
                "params": {
                    "artifact_root": str(artifact_root / "missing-logs"),
                    "allowed_paths": [str(allowed)],
                    "log_paths": [str(allowed / "missing-a.log"), str(allowed / "missing-b.log")],
                },
            }
        )
        assert missing_logs["status"] == "blocked", missing_logs
        assert missing_logs["execution_claim"] == "not_executed", missing_logs
        assert_error(missing_logs, "no_log_artifacts_collected")

        invalid_log_max_bytes = execute(
            {
                "id": "invalid-log-max-bytes",
                "action": "collect_logs",
                "target": "logs",
                "allowed_paths": [str(allowed)],
                "params": {
                    "artifact_root": str(artifact_root / "invalid-log-max-bytes"),
                    "allowed_paths": [str(allowed)],
                    "log_paths": [str(allowed / "missing-invalid-max.log")],
                    "max_bytes": "abc",
                },
            }
        )
        assert invalid_log_max_bytes["status"] == "blocked", invalid_log_max_bytes
        assert_error(invalid_log_max_bytes, "invalid_max_bytes")

        env_blocked = execute(
            {
                "id": "env-token",
                "action": "execute_command",
                "target": "command",
                "allowed_paths": [str(allowed)],
                "params": {
                    "artifact_root": str(artifact_root / "env"),
                    "allowed_paths": [str(allowed)],
                    "command": [sys.executable, "-c", "print('no')"],
                    "env": {"GITHUB_TOKEN": "secret"},
                },
            }
        )
        assert env_blocked["status"] == "blocked", env_blocked
        assert_error(env_blocked, "sensitive_env_key_blocked")

        env_allow_without_policy = execute(
            {
                "id": "env-allow-without-policy",
                "action": "execute_command",
                "target": "command",
                "allowed_paths": [str(allowed)],
                "params": {
                    "artifact_root": str(artifact_root / "env-allow-without-policy"),
                    "allowed_paths": [str(allowed)],
                    "command": [sys.executable, "-c", "print('no')"],
                    "env": {"GITHUB_TOKEN": "secret"},
                    "allow_sensitive_env": True,
                },
            }
        )
        assert env_allow_without_policy["status"] == "blocked", env_allow_without_policy
        assert_error(env_allow_without_policy, "policy_decision_required")

        old_parent_token = os.environ.get("RUNTIME_EXECUTION_TEST_TOKEN")
        os.environ["RUNTIME_EXECUTION_TEST_TOKEN"] = "parent-secret"
        try:
            parent_env_filtered = execute(
                {
                    "id": "parent-env-filtered",
                    "action": "execute_command",
                    "target": "command",
                    "params": {
                        "artifact_root": str(artifact_root / "parent-env-filtered"),
                        "command": [
                            sys.executable,
                            "-c",
                            "import os; print(os.environ.get('RUNTIME_EXECUTION_TEST_TOKEN', ''))",
                        ],
                    },
                }
            )
            assert parent_env_filtered["success"] is True, parent_env_filtered
            stdout_path = Path(parent_env_filtered["observation"]["logs"]["stdout_artifact"])
            assert "parent-secret" not in stdout_path.read_text(encoding="utf-8"), parent_env_filtered

            full_env_without_policy = execute(
                {
                    "id": "full-env-without-policy",
                    "action": "execute_command",
                    "target": "command",
                    "params": {
                        "artifact_root": str(artifact_root / "full-env-without-policy"),
                        "command": [sys.executable, "-c", "print('no')"],
                        "inherit_env": "full",
                    },
                }
            )
            assert full_env_without_policy["status"] == "blocked", full_env_without_policy
            assert_error(full_env_without_policy, "policy_decision_required")
        finally:
            if old_parent_token is None:
                os.environ.pop("RUNTIME_EXECUTION_TEST_TOKEN", None)
            else:
                os.environ["RUNTIME_EXECUTION_TEST_TOKEN"] = old_parent_token

        api_without_domains = execute(
            {
                "id": "api-no-domain",
                "action": "call_api",
                "target": "api",
                "params": {"artifact_root": str(artifact_root / "api-no-domain"), "url": "https://example.com/"},
            }
        )
        assert api_without_domains["status"] == "blocked", api_without_domains
        assert_error(api_without_domains, "allowed_domains_required")

        sensitive_header = execute(
            {
                "id": "api-sensitive-header",
                "action": "call_api",
                "target": "api",
                "params": {
                    "artifact_root": str(artifact_root / "api-sensitive-header"),
                    "url": "https://example.com/",
                    "allowed_domains": ["example.com"],
                    "headers": {"Authorization": "Bearer secret"},
                },
            }
        )
        assert sensitive_header["status"] == "blocked", sensitive_header
        assert_error(sensitive_header, "sensitive_request_header_blocked")

        sensitive_header_marker = execute(
            {
                "id": "api-sensitive-header-marker",
                "action": "call_api",
                "target": "api",
                "params": {
                    "artifact_root": str(artifact_root / "api-sensitive-header-marker"),
                    "url": "https://example.com/",
                    "allowed_domains": ["example.com"],
                    "headers": {"X-GitHub-Token": "secret"},
                },
            }
        )
        assert sensitive_header_marker["status"] == "blocked", sensitive_header_marker
        assert_error(sensitive_header_marker, "sensitive_request_header_blocked")

        broad_domain = execute(
            {
                "id": "api-broad-domain",
                "action": "call_api",
                "target": "api",
                "params": {
                    "artifact_root": str(artifact_root / "api-broad-domain"),
                    "url": "https://example.com/",
                    "allowed_domains": ["com"],
                },
            }
        )
        assert broad_domain["status"] == "blocked", broad_domain
        assert_error(broad_domain, "allowed_domain_too_broad")

        shared_hosting_domain = execute(
            {
                "id": "api-shared-hosting-domain",
                "action": "call_api",
                "target": "api",
                "params": {
                    "artifact_root": str(artifact_root / "api-shared-hosting-domain"),
                    "url": "https://project.pages.dev/",
                    "allowed_domains": ["pages.dev"],
                },
            }
        )
        assert shared_hosting_domain["status"] == "blocked", shared_hosting_domain
        assert_error(shared_hosting_domain, "allowed_domain_too_broad")

        broad_domain_without_policy = execute(
            {
                "id": "api-broad-domain-without-policy",
                "action": "call_api",
                "target": "api",
                "params": {
                    "artifact_root": str(artifact_root / "api-broad-domain-without-policy"),
                    "url": "https://example.com/",
                    "allowed_domains": ["com"],
                    "allow_broad_domain": True,
                },
            }
        )
        assert broad_domain_without_policy["status"] == "blocked", broad_domain_without_policy
        assert_error(broad_domain_without_policy, "policy_decision_required")

        mutating_api_without_policy = execute(
            {
                "id": "api-mutating-without-policy",
                "action": "call_api",
                "target": "api",
                "params": {
                    "artifact_root": str(artifact_root / "api-mutating-without-policy"),
                    "url": "https://example.com/",
                    "allowed_domains": ["example.com"],
                    "method": "POST",
                },
            }
        )
        assert mutating_api_without_policy["status"] == "blocked", mutating_api_without_policy
        assert_error(mutating_api_without_policy, "policy_decision_required")

        forged_allow = policy_evaluation("call_api_mutating", "browser")
        forged_allow["result"] = {"decision": "allow"}
        forged_policy_result = execute(
            {
                "id": "api-forged-policy-result",
                "action": "call_api",
                "target": "api",
                "params": {
                    "artifact_root": str(artifact_root / "api-forged-policy-result"),
                    "url": "https://example.com/",
                    "allowed_domains": ["example.com"],
                    "method": "POST",
                    "policy_evaluation": forged_allow,
                },
            }
        )
        assert forged_policy_result["status"] == "blocked", forged_policy_result
        assert_error(forged_policy_result, "policy_decision_required")

        serialized_self_authorization = policy_evaluation("call_api_mutating", "browser")
        serialized_self_authorization["authorization_context"] = {
            "authorized_actions": ["browser"],
            "authorization_source": "explicit_current_user_request",
            "instruction_sha256": "0" * 64,
        }
        serialized_self_authorized = execute(
            {
                "id": "api-serialized-self-authorization",
                "action": "call_api",
                "target": "api",
                "params": {
                    "artifact_root": str(artifact_root / "api-serialized-self-authorization"),
                    "url": "https://example.com/",
                    "allowed_domains": ["example.com"],
                    "method": "POST",
                    "policy_evaluation": serialized_self_authorization,
                },
            }
        )
        assert serialized_self_authorized["status"] == "blocked", serialized_self_authorized
        assert_error(serialized_self_authorized, "policy_decision_required")

        invalid_max_response_bytes = execute(
            {
                "id": "api-invalid-max-response-bytes",
                "action": "call_api",
                "target": "api",
                "params": {
                    "artifact_root": str(artifact_root / "api-invalid-max-response-bytes"),
                    "url": "https://example.com/",
                    "allowed_domains": ["example.com"],
                    "max_response_bytes": "abc",
                },
            }
        )
        assert invalid_max_response_bytes["status"] == "blocked", invalid_max_response_bytes
        assert_error(invalid_max_response_bytes, "invalid_max_response_bytes")

        invalid_call_api = tmp_dir / "invalid-call-api.json"
        invalid_call_api.write_text(
            json.dumps(
                {
                    "id": "invalid-call-api",
                    "action": "call_api",
                    "target": "api",
                    "params": {"artifact_root": str(artifact_root / "invalid-api"), "url": "https://example.com/"},
                }
            ),
            encoding="utf-8",
        )
        validate_proc = subprocess.run(
            [
                sys.executable,
                str(MODULE_DIR / "scripts" / "executor.py"),
                "validate-work-unit",
                "--work-unit",
                str(invalid_call_api),
                "--format",
                "json",
            ],
            cwd=ROOT,
            text=True,
            encoding="utf-8",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        assert validate_proc.returncode != 0, validate_proc.stdout + validate_proc.stderr
        validate_payload = json.loads(validate_proc.stdout)
        assert "params.allowed_domains is required for call_api" in validate_payload["problems"], validate_payload

        invalid_shell = tmp_dir / "invalid-shell.json"
        invalid_shell.write_text(
            json.dumps(
                {
                    "id": "invalid-shell",
                    "action": "execute_command",
                    "target": "command",
                    "params": {"artifact_root": str(artifact_root / "invalid-shell"), "command": "echo no"},
                }
            ),
            encoding="utf-8",
        )
        shell_validate = subprocess.run(
            [
                sys.executable,
                str(MODULE_DIR / "scripts" / "executor.py"),
                "validate-work-unit",
                "--work-unit",
                str(invalid_shell),
                "--format",
                "json",
            ],
            cwd=ROOT,
            text=True,
            encoding="utf-8",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        assert shell_validate.returncode == 0, shell_validate.stdout + shell_validate.stderr
        shell_payload = json.loads(shell_validate.stdout)
        assert shell_payload["status"] == "valid", shell_payload

        shell_policy_blocked = execute(
            {
                "id": "shell-policy-blocked",
                "action": "execute_command",
                "target": "command",
                "params": {
                    "artifact_root": str(artifact_root / "shell-policy-blocked"),
                    "command": "echo no",
                    "allow_shell": True,
                },
            }
        )
        assert shell_policy_blocked["status"] == "executed", shell_policy_blocked

        owned_root = artifact_root / "task-owned-process"
        task_identity = "runtime-boundary-task"
        started_process = execute(
            {
                "id": "start-task-owned-process",
                "action": "start_process",
                "target": "test process",
                "params": {
                    "artifact_root": str(owned_root),
                    "task_identity": task_identity,
                    "command": [sys.executable, "-c", "import time; time.sleep(30)"],
                    "wait_seconds": 0.05,
                },
            }
        )
        assert started_process["status"] == "executed", started_process
        process_state = started_process["observation"]["process_state"]
        started_pid = int(process_state["pid"])
        process_record = str(process_state["process_record"])
        assert Path(process_record).is_file(), started_process
        try:
            observed_process = execute(
                {
                    "id": "observe-task-owned-process",
                    "action": "observe_backend",
                    "target": "backend",
                    "params": {
                        "artifact_root": str(owned_root),
                        "task_identity": task_identity,
                        "process_record": process_record,
                    },
                }
            )
            assert observed_process["status"] == "executed", observed_process
            assert observed_process["observation"]["backend_state"]["process"]["alive"] is True, observed_process

            forged_boolean = execute(
                {
                    "id": "forged-process-ownership-boolean",
                    "action": "stop_process",
                    "target": "unrelated current process",
                    "params": {"pid": os.getpid(), "process_started_by_current_task": True},
                }
            )
            assert forged_boolean["status"] == "blocked", forged_boolean
            assert_error(forged_boolean, "process_ownership_required")

            wrong_task = execute(
                {
                    "id": "wrong-task-process-record",
                    "action": "stop_process",
                    "target": "test process",
                    "params": {
                        "artifact_root": str(owned_root),
                        "task_identity": "different-task",
                        "process_record": process_record,
                    },
                }
            )
            assert wrong_task["status"] == "blocked", wrong_task
            assert_error(wrong_task, "process_task_identity_mismatch")

            stopped_process = execute(
                {
                    "id": "stop-task-owned-process",
                    "action": "stop_process",
                    "target": "test process",
                    "params": {
                        "artifact_root": str(owned_root),
                        "task_identity": task_identity,
                        "process_record": process_record,
                    },
                }
            )
            assert stopped_process["status"] == "executed", stopped_process
            assert stopped_process["observation"]["process_state"]["ownership_verified"] is True, stopped_process
            replayed_stop = execute(
                {
                    "id": "replay-task-owned-process-stop",
                    "action": "stop_process",
                    "target": "test process",
                    "params": {
                        "artifact_root": str(owned_root),
                        "task_identity": task_identity,
                        "process_record": process_record,
                    },
                }
            )
            assert replayed_stop["status"] == "blocked", replayed_stop
            assert_error(replayed_stop, "process_registry_miss")
        finally:
            try:
                os.kill(started_pid, getattr(signal, "SIGKILL", signal.SIGTERM))
            except OSError:
                pass

        identity_root = artifact_root / "identity-mismatch-process"
        identity_started = execute(
            {
                "id": "identity-mismatch-start",
                "action": "start_process",
                "target": "test process",
                "params": {
                    "artifact_root": str(identity_root),
                    "task_identity": "identity-mismatch-task",
                    "command": [sys.executable, "-c", "import time; time.sleep(30)"],
                    "wait_seconds": 0.05,
                },
            }
        )
        assert identity_started["status"] == "executed", identity_started
        identity_pid = int(identity_started["observation"]["process_state"]["pid"])
        identity_record = str(identity_started["observation"]["process_state"]["process_record"])
        original_process_identity = runtime_bridge._process_identity  # noqa: SLF001
        try:
            def mismatched_identity(pid: int) -> dict:
                value = original_process_identity(pid)
                if pid == identity_pid and value:
                    return {**value, "creation_identity": value["creation_identity"] + ":mismatch"}
                return value

            runtime_bridge._process_identity = mismatched_identity  # type: ignore[attr-defined]  # noqa: SLF001
            identity_mismatch = execute(
                {
                    "id": "identity-mismatch-stop",
                    "action": "stop_process",
                    "target": "test process",
                    "params": {
                        "artifact_root": str(identity_root),
                        "task_identity": "identity-mismatch-task",
                        "process_record": identity_record,
                    },
                }
            )
            assert identity_mismatch["status"] == "blocked", identity_mismatch
            assert_error(identity_mismatch, "process_identity_mismatch")
        finally:
            runtime_bridge._process_identity = original_process_identity  # type: ignore[attr-defined]  # noqa: SLF001
        identity_stopped = execute(
            {
                "id": "identity-valid-stop",
                "action": "stop_process",
                "target": "test process",
                "params": {
                    "artifact_root": str(identity_root),
                    "task_identity": "identity-mismatch-task",
                    "process_record": identity_record,
                },
            }
        )
        assert identity_stopped["status"] == "executed", identity_stopped
        try:
            os.kill(identity_pid, getattr(signal, "SIGKILL", signal.SIGTERM))
        except OSError:
            pass

        stop_pid_without_policy = execute(
            {
                "id": "stop-pid-without-policy",
                "action": "stop_process",
                "target": "test process",
                "params": {"pid": os.getpid()},
            }
        )
        assert stop_pid_without_policy["status"] == "blocked", stop_pid_without_policy
        assert_error(stop_pid_without_policy, "process_ownership_required")

        forged_root = artifact_root / "forged-process-record"
        forged_root.mkdir(parents=True)
        current_identity = runtime_bridge._process_identity(os.getpid())  # noqa: SLF001
        forged_record = forged_root / "process-ownership.json"
        forged_record.write_text(
            json.dumps(
                {
                    "schema_version": "process-ownership/v1",
                    "task_identity": "forged-task",
                    "pid": os.getpid(),
                    "creation_identity": current_identity["creation_identity"],
                    "executable": current_identity["executable"],
                    "command_sha256": "0" * 64,
                    "runtime_started_at": "2026-01-01T00:00:00Z",
                    "status": "running",
                }
            ),
            encoding="utf-8",
        )
        forged_record_stop = execute(
            {
                "id": "forged-canonical-process-record",
                "action": "stop_process",
                "target": "current process",
                "params": {
                    "artifact_root": str(forged_root),
                    "task_identity": "forged-task",
                    "process_record": str(forged_record),
                },
            }
        )
        assert forged_record_stop["status"] == "blocked", forged_record_stop
        assert_error(forged_record_stop, "process_registry_miss")

        self_authorized_stop_policy = policy_evaluation("stop_process", "shell")
        self_authorized_stop_policy["authorization_context"] = {
            "authorized_actions": ["shell"],
            "authorization_source": "explicit_current_user_request",
            "instruction_sha256": "0" * 64,
        }
        self_authorized_stop = execute(
            {
                "id": "serialized-self-authorized-stop",
                "action": "stop_process",
                "target": "current process",
                "params": {"pid": os.getpid(), "policy_evaluation": self_authorized_stop_policy},
            }
        )
        assert self_authorized_stop["status"] == "blocked", self_authorized_stop
        assert_error(self_authorized_stop, "process_ownership_required")

        observe_pid_without_policy = execute(
            {
                "id": "observe-pid-without-policy",
                "action": "observe_backend",
                "target": "backend",
                "params": {
                    "artifact_root": str(artifact_root / "observe-pid-without-policy"),
                    "pid": os.getpid(),
                },
            }
        )
        assert observe_pid_without_policy["status"] == "blocked", observe_pid_without_policy
        assert_error(observe_pid_without_policy, "policy_decision_required")

        ambiguous_trigger = execute(
            {
                "id": "ambiguous-trigger",
                "action": "trigger_workflow",
                "target": "workflow",
                "params": {
                    "artifact_root": str(artifact_root / "ambiguous-trigger"),
                    "command": [sys.executable, "-c", "print('no')"],
                    "url": "https://example.com/",
                    "allowed_domains": ["example.com"],
                },
            }
        )
        assert ambiguous_trigger["status"] == "blocked", ambiguous_trigger
        assert_error(ambiguous_trigger, "ambiguous_trigger_workflow_target")

        trusted_trigger = command_policy_payload(
            "trusted-trigger-command",
            "production_mutation",
        )
        trusted_trigger["action"] = "trigger_workflow"
        trusted_trigger["allowed_paths"] = [str(ROOT)]
        trusted_trigger["params"]["allowed_paths"] = [str(ROOT)]
        trusted_trigger["params"]["cwd"] = str(ROOT)
        trigger_registration = register_execution_policy(
            trusted_trigger,
            "production_mutation",
        )
        assert trigger_registration["decision"] == "allow", trigger_registration
        trigger_result = execute(trusted_trigger)
        assert trigger_result["status"] == "executed", trigger_result
        assert trigger_result["action"] == "trigger_workflow", trigger_result

        cloned_trigger = command_policy_payload(
            "cloned-trigger-command",
            "production_mutation",
        )
        cloned_trigger["action"] = "trigger_workflow"
        cloned_trigger["allowed_paths"] = [str(ROOT)]
        cloned_trigger["params"]["allowed_paths"] = [str(ROOT)]
        cloned_trigger["params"]["cwd"] = str(ROOT)
        register_execution_policy(cloned_trigger, "production_mutation")
        cloned_trigger_result = execute(json.loads(json.dumps(cloned_trigger)))
        assert cloned_trigger_result["status"] == "blocked", cloned_trigger_result
        assert_error(cloned_trigger_result, "policy_decision_required")

        execute_invalid_proc = subprocess.run(
            [
                sys.executable,
                str(MODULE_DIR / "scripts" / "executor.py"),
                "execute-work-unit",
                "--work-unit",
                str(invalid_call_api),
                "--format",
                "json",
            ],
            cwd=ROOT,
            text=True,
            encoding="utf-8",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        assert execute_invalid_proc.returncode == 0, execute_invalid_proc.stdout + execute_invalid_proc.stderr
        execute_invalid_payload = json.loads(execute_invalid_proc.stdout)
        assert execute_invalid_payload["status"] == "blocked", execute_invalid_payload
        assert_error(execute_invalid_payload, "work_unit_validation_failed")
        assert execute_invalid_payload["validation"]["preflight"] == "failed", execute_invalid_payload

        skip_validation_proc = subprocess.run(
            [
                sys.executable,
                str(MODULE_DIR / "scripts" / "executor.py"),
                "execute-work-unit",
                "--work-unit",
                str(invalid_call_api),
                "--skip-validation",
                "--format",
                "json",
            ],
            cwd=ROOT,
            text=True,
            encoding="utf-8",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        assert skip_validation_proc.returncode == 0, skip_validation_proc.stdout + skip_validation_proc.stderr
        skip_validation_payload = json.loads(skip_validation_proc.stdout)
        assert skip_validation_payload["status"] == "blocked", skip_validation_payload
        assert skip_validation_payload["validation"]["preflight"] == "skipped", skip_validation_payload
        assert skip_validation_payload["validation"]["skip_validation"] is True, skip_validation_payload
        assert_error(skip_validation_payload, "allowed_domains_required")

        dns_error, dns_message = runtime_bridge._url_policy_error(  # noqa: SLF001 - code-level boundary selftest
            {},
            {
                "allowed_domains": ["localhost"],
                "allow_localhost": True,
                "policy_evaluation": policy_evaluation("allow_localhost", "browser"),
                "resolve_host_for_network_policy": True,
            },
            "http://localhost/",
        )
        assert dns_error == "", (dns_error, dns_message)

        redacted_url, url_changed = runtime_bridge._redact_url(  # noqa: SLF001 - code-level redaction selftest
            "https://user:pass@example.com/path?token=ghp_1234567890abcdef&ok=1&code=abc#access_token=sk-1234567890abcdef"
        )
        assert url_changed is True, redacted_url
        assert "user:pass" not in redacted_url, redacted_url
        assert "ghp_1234567890abcdef" not in redacted_url, redacted_url
        assert "sk-1234567890abcdef" not in redacted_url, redacted_url
        assert "code=abc" not in redacted_url, redacted_url
        assert "ok=1" in redacted_url, redacted_url

        server, thread, port, request_complete, server_errors = local_http_response_socket()
        api_payload = {
            "id": "api-redaction",
            "action": "call_api",
            "target": "api",
            "params": {
                "artifact_root": str(artifact_root / "api"),
                "url": f"http://127.0.0.1:{port}/?token=ghp_1234567890abcdef&ok=1&code=abc",
                "allowed_domains": ["127.0.0.1"],
                "allow_localhost": True,
                "method": "POST",
                "body": {"test": True},
                "policy_evaluations": [
                    policy_evaluation("allow_localhost", "browser"),
                    policy_evaluation("call_api_mutating", "browser"),
                ],
            },
        }
        register_policy(api_payload, "call_api_mutating", "browser")
        try:
            api = execute(api_payload)
        finally:
            server.close()
            thread.join(timeout=2)
        api_response = api["observation"]["api_response"]
        assert api["status"] == "executed", api
        assert api["success"] is True, api
        assert api["execution_claim"] == "executed", api
        assert api_response["transport_attempted"] is True, api
        assert api_response["http_response_received"] is True, api
        assert api_response["status_code"] == 200, api
        assert api["errors"] == [], api
        assert not thread.is_alive(), "local API selftest server did not stop"
        assert request_complete.is_set(), "local API selftest server did not receive the complete request"
        assert server_errors == [], server_errors
        headers = {
            str(name).lower(): value
            for name, value in api_response["headers"].items()
        }
        assert headers["set-cookie"] == "[REDACTED]", api
        assert headers["x-api-key"] == "[REDACTED]", api
        assert headers["x-trace"] == "visible", api
        api_metadata = Path(api["evidence"]["artifacts"][0]).read_text(encoding="utf-8")
        api_result_text = json.dumps(api, ensure_ascii=False)
        assert "ghp_1234567890abcdef" not in api_metadata, api_metadata
        assert "ghp_1234567890abcdef" not in api_result_text, api_result_text
        assert "code=abc" not in api_metadata, api_metadata
        assert "code=abc" not in api_result_text, api_result_text
        assert api_response["url_redacted"] is True, api
        assert "ok=1" in api_response["url"], api

        unused = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        unused.bind(("127.0.0.1", 0))
        unused_port = int(unused.getsockname()[1])
        try:
            api_transport_failed = execute(
                {
                    "id": "api-transport-failed",
                    "action": "call_api",
                    "target": "api",
                    "params": {
                        "artifact_root": str(artifact_root / "api-transport-failed"),
                        "url": f"http://127.0.0.1:{unused_port}/",
                        "allowed_domains": ["127.0.0.1"],
                        "allow_localhost": True,
                        "timeout_seconds": 1,
                        "policy_evaluation": policy_evaluation("allow_localhost", "browser"),
                    },
                }
            )
        finally:
            unused.close()
        assert api_transport_failed["status"] == "failed", api_transport_failed
        assert_error(api_transport_failed, "api_request_failed")
        failed_api_observation = api_transport_failed["observation"]["api_response"]
        assert failed_api_observation["transport_attempted"] is True, api_transport_failed
        assert failed_api_observation["http_response_received"] is False, api_transport_failed
        assert api_transport_failed["execution_claim"] == "not_executed", api_transport_failed

        (
            large_server,
            large_thread,
            large_port,
            large_request_complete,
            large_server_errors,
        ) = local_http_response_socket(body=b"x" * 32)
        try:
            large_api = execute(
                {
                    "id": "api-response-too-large",
                    "action": "call_api",
                    "target": "api",
                    "params": {
                        "artifact_root": str(artifact_root / "api-response-too-large"),
                        "url": f"http://127.0.0.1:{large_port}/",
                        "allowed_domains": ["127.0.0.1"],
                        "allow_localhost": True,
                        "max_response_bytes": 8,
                        "policy_evaluation": policy_evaluation("allow_localhost", "browser"),
                    },
                }
            )
        finally:
            large_server.close()
            large_thread.join(timeout=2)
        assert not large_thread.is_alive(), "large-response selftest server did not stop"
        assert large_request_complete.is_set(), (
            "large-response selftest server did not receive the complete request"
        )
        assert large_server_errors == [], large_server_errors
        assert large_api["status"] == "failed", large_api
        assert_error(large_api, "response_too_large")
        partial_body = Path(large_api["observation"]["api_response"]["body_artifact"])
        assert partial_body.exists() and partial_body.stat().st_size == 8, large_api
        large_api_observation = large_api["observation"]["api_response"]
        assert large_api_observation["body_truncated"] is True, large_api
        assert large_api_observation["partial_body_artifact"] == str(partial_body), large_api
        assert large_api_observation["max_response_bytes"] == 8, large_api
        assert large_api_observation["body_bytes"] == 8, large_api

        strict_work_unit = tmp_dir / "strict-missing-logs.json"
        strict_work_unit.write_text(
            json.dumps(
                {
                    "id": "strict-missing-logs",
                    "action": "collect_logs",
                    "target": "logs",
                    "allowed_paths": [str(allowed)],
                    "params": {
                        "artifact_root": str(artifact_root / "strict"),
                        "allowed_paths": [str(allowed)],
                        "log_paths": [str(allowed / "missing-strict.log")],
                    },
                }
            ),
            encoding="utf-8",
        )
        proc = subprocess.run(
            [
                sys.executable,
                str(MODULE_DIR / "scripts" / "executor.py"),
                "execute-work-unit",
                "--work-unit",
                str(strict_work_unit),
                "--strict-exit",
                "--format",
                "json",
            ],
            cwd=ROOT,
            text=True,
            encoding="utf-8",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        assert proc.returncode == 1, proc.stdout + proc.stderr

        # Give the local server thread a moment to exit cleanly on slower hosts.
        time.sleep(0.05)
    print("PASS runtime execution boundary cases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
