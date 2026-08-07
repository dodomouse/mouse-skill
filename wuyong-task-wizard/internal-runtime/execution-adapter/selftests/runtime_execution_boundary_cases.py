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


def local_http_response_socket(body: bytes = b"ok") -> tuple[socket.socket, threading.Thread, int]:
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = int(server.getsockname()[1])

    def serve_once() -> None:
        try:
            conn, _addr = server.accept()
        except OSError:
            return
        with conn:
            conn.recv(4096)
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

    thread = threading.Thread(target=serve_once, daemon=True)
    thread.start()
    return server, thread, port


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


def assert_schema_validator_alignment() -> None:
    schema = json.loads((MODULE_DIR / "templates" / "work-unit.schema.json").read_text(encoding="utf-8"))
    assert set(schema["properties"]["action"]["enum"]) == executor.SUPPORTED_ACTIONS, schema["properties"]["action"]["enum"]
    top_level_properties = schema["properties"]
    params_properties = schema["properties"]["params"]["properties"]
    for flag in executor.POLICY_GATED_FLAGS:
        assert flag in params_properties, flag
        assert flag in top_level_properties, flag
    for field in ("inherit_env", "execution_risk", "policy_decision", "policy_decision_status", "approved_capabilities", "resolve_host_for_network_policy"):
        assert field in params_properties, field
        assert field in top_level_properties, field
    assert "max_response_bytes" in params_properties
    assert "pid_file_source" in params_properties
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
                    "policy_decision": {
                        "status": "approved",
                        "approved_capabilities": ["allow_redacted_preview"],
                    },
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
        assert write_risk_without_policy["status"] == "blocked", write_risk_without_policy
        assert_error(write_risk_without_policy, "policy_decision_required")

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
        assert shell_validate.returncode != 0, shell_validate.stdout + shell_validate.stderr
        shell_payload = json.loads(shell_validate.stdout)
        assert "params.command string requires allow_shell=true" in shell_payload["problems"], shell_payload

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
        assert shell_policy_blocked["status"] == "blocked", shell_policy_blocked
        assert_error(shell_policy_blocked, "policy_decision_required")

        approved_without_capability = execute(
            {
                "id": "approved-without-capability",
                "action": "execute_command",
                "target": "command",
                "params": {
                    "artifact_root": str(artifact_root / "approved-without-capability"),
                    "command": "echo no",
                    "allow_shell": True,
                    "policy_decision_status": "approved",
                },
            }
        )
        assert approved_without_capability["status"] == "blocked", approved_without_capability
        assert_error(approved_without_capability, "policy_decision_required")

        wildcard_shell_policy = execute(
            {
                "id": "wildcard-shell-policy",
                "action": "execute_command",
                "target": "command",
                "params": {
                    "artifact_root": str(artifact_root / "wildcard-shell-policy"),
                    "command": "echo no",
                    "allow_shell": True,
                    "policy_decision": {
                        "status": "approved",
                        "approved_capabilities": ["*"],
                    },
                },
            }
        )
        assert wildcard_shell_policy["status"] == "blocked", wildcard_shell_policy
        assert_error(wildcard_shell_policy, "policy_decision_required")

        bypass_shell_policy = execute(
            {
                "id": "bypass-shell-policy",
                "action": "execute_command",
                "target": "command",
                "params": {
                    "artifact_root": str(artifact_root / "bypass-shell-policy"),
                    "command": "echo no",
                    "allow_shell": True,
                    "policy_decision": {
                        "status": "approved",
                        "approved_capabilities": ["runtime_execution_bypass"],
                    },
                },
            }
        )
        assert bypass_shell_policy["status"] == "blocked", bypass_shell_policy
        assert_error(bypass_shell_policy, "policy_decision_required")

        wildcard_shell = tmp_dir / "wildcard-shell.json"
        wildcard_shell.write_text(
            json.dumps(
                {
                    "id": "wildcard-shell",
                    "action": "execute_command",
                    "target": "command",
                    "params": {
                        "artifact_root": str(artifact_root / "wildcard-shell"),
                        "command": "echo no",
                        "allow_shell": True,
                        "policy_decision": {"status": "approved", "approved_capabilities": ["*"]},
                    },
                }
            ),
            encoding="utf-8",
        )
        wildcard_validate = subprocess.run(
            [
                sys.executable,
                str(MODULE_DIR / "scripts" / "executor.py"),
                "validate-work-unit",
                "--work-unit",
                str(wildcard_shell),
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
        assert wildcard_validate.returncode != 0, wildcard_validate.stdout + wildcard_validate.stderr
        wildcard_payload = json.loads(wildcard_validate.stdout)
        assert "allow_shell=true requires approved policy decision" in wildcard_payload["problems"], wildcard_payload

        blocked_policy_overrides_top_level_approval = execute(
            {
                "id": "blocked-policy-overrides-top-level-approval",
                "action": "execute_command",
                "target": "command",
                "policy_decision": {
                    "status": "approved",
                    "approved_capabilities": ["allow_shell"],
                },
                "params": {
                    "artifact_root": str(artifact_root / "blocked-policy-overrides-top-level-approval"),
                    "command": "echo no",
                    "allow_shell": True,
                    "policy_decision_status": "blocked",
                },
            }
        )
        assert blocked_policy_overrides_top_level_approval["status"] == "blocked", blocked_policy_overrides_top_level_approval
        assert_error(blocked_policy_overrides_top_level_approval, "policy_decision_required")

        start_process_without_policy = execute(
            {
                "id": "start-process-without-policy",
                "action": "start_process",
                "target": "test process",
                "params": {
                    "artifact_root": str(artifact_root / "start-process-without-policy"),
                    "command": [sys.executable, "-c", "print('no')"],
                },
            }
        )
        assert start_process_without_policy["status"] == "blocked", start_process_without_policy
        assert_error(start_process_without_policy, "policy_decision_required")

        approved_start_root = artifact_root / "start-process-approved"
        approved_pid_file = approved_start_root / "child.pid"
        start_process_approved = execute(
            {
                "id": "start-process-approved",
                "action": "start_process",
                "target": "test process",
                "params": {
                    "artifact_root": str(approved_start_root),
                    "command": [sys.executable, "-c", "import time; time.sleep(30)"],
                    "pid_file": str(approved_pid_file),
                    "policy_decision": {
                        "status": "approved",
                        "approved_capabilities": ["start_process"],
                    },
                },
            }
        )
        assert start_process_approved["status"] == "executed", start_process_approved
        started_pid = int(start_process_approved["observation"]["process_state"]["pid"])
        try:
            stop_process_approved = execute(
                {
                    "id": "stop-process-approved",
                    "action": "stop_process",
                    "target": "test process",
                    "allowed_paths": [str(approved_start_root)],
                    "params": {
                        "pid_file": str(approved_pid_file),
                        "policy_decision": {
                            "status": "approved",
                            "approved_capabilities": ["stop_process"],
                        },
                    },
                }
            )
            assert stop_process_approved["status"] == "executed", stop_process_approved
        finally:
            try:
                os.kill(started_pid, getattr(signal, "SIGKILL", signal.SIGTERM))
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
        assert_error(stop_pid_without_policy, "policy_decision_required")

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

        backend_pid_file = allowed / "backend.pid"
        backend_pid_file.write_text(str(os.getpid()), encoding="utf-8")
        observe_pid_file_without_source = execute(
            {
                "id": "observe-pid-file-without-source",
                "action": "observe_backend",
                "target": "backend",
                "allowed_paths": [str(allowed)],
                "params": {
                    "artifact_root": str(artifact_root / "observe-pid-file-without-source"),
                    "allowed_paths": [str(allowed)],
                    "pid_file": str(backend_pid_file),
                },
            }
        )
        assert observe_pid_file_without_source["status"] == "blocked", observe_pid_file_without_source
        assert_error(observe_pid_file_without_source, "pid_file_source_required")

        observe_pid_file = execute(
            {
                "id": "observe-pid-file",
                "action": "observe_backend",
                "target": "backend",
                "allowed_paths": [str(allowed)],
                "params": {
                    "artifact_root": str(artifact_root / "observe-pid-file"),
                    "allowed_paths": [str(allowed)],
                    "pid_file": str(backend_pid_file),
                    "pid_file_source": "runtime_execution_start_process",
                },
            }
        )
        assert observe_pid_file["status"] == "executed", observe_pid_file
        assert observe_pid_file["observation"]["backend_state"]["process"]["alive"] is True, observe_pid_file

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
                "policy_decision_status": "approved",
                "approved_capabilities": ["allow_localhost"],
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

        server, thread, port = local_http_response_socket()
        try:
            api = execute(
                {
                    "id": "api-redaction",
                    "action": "call_api",
                    "target": "api",
                    "params": {
                        "artifact_root": str(artifact_root / "api"),
                        "url": f"http://127.0.0.1:{port}/?token=ghp_1234567890abcdef&ok=1&code=abc",
                        "allowed_domains": ["127.0.0.1"],
                        "allow_localhost": True,
                        "policy_decision_status": "approved",
                        "approved_capabilities": ["allow_localhost"],
                    },
                }
            )
        finally:
            server.close()
            thread.join(timeout=2)
        headers = api["observation"]["api_response"]["headers"]
        assert headers["Set-Cookie"] == "[REDACTED]", api
        assert headers["X-Api-Key"] == "[REDACTED]", api
        assert headers["X-Trace"] == "visible", api
        api_metadata = Path(api["evidence"]["artifacts"][0]).read_text(encoding="utf-8")
        api_result_text = json.dumps(api, ensure_ascii=False)
        assert "ghp_1234567890abcdef" not in api_metadata, api_metadata
        assert "ghp_1234567890abcdef" not in api_result_text, api_result_text
        assert "code=abc" not in api_metadata, api_metadata
        assert "code=abc" not in api_result_text, api_result_text
        assert api["observation"]["api_response"]["url_redacted"] is True, api
        assert "ok=1" in api["observation"]["api_response"]["url"], api
        assert api["observation"]["api_response"]["transport_attempted"] is True, api
        assert api["observation"]["api_response"]["http_response_received"] is True, api

        unused = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        unused.bind(("127.0.0.1", 0))
        unused_port = int(unused.getsockname()[1])
        unused.close()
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
                    "policy_decision_status": "approved",
                    "approved_capabilities": ["allow_localhost"],
                },
            }
        )
        assert api_transport_failed["status"] == "failed", api_transport_failed
        assert_error(api_transport_failed, "api_request_failed")
        failed_api_observation = api_transport_failed["observation"]["api_response"]
        assert failed_api_observation["transport_attempted"] is True, api_transport_failed
        assert failed_api_observation["http_response_received"] is False, api_transport_failed
        assert api_transport_failed["execution_claim"] == "not_executed", api_transport_failed

        large_server, large_thread, large_port = local_http_response_socket(body=b"x" * 32)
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
                        "policy_decision_status": "approved",
                        "approved_capabilities": ["allow_localhost"],
                    },
                }
            )
        finally:
            large_server.close()
            large_thread.join(timeout=2)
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
