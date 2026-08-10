#!/usr/bin/env python3
"""Canonical contracts for the bounded-recovery Host verification runner."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from unittest import mock


ROOT = Path(__file__).resolve().parents[2]
LOOP_PATH = ROOT / "wuyong-workflow-runtime" / "scripts" / "autonomous_loop.py"
RUNNER_PATH = (
    ROOT / "wuyong-workflow-runtime" / "scripts" / "autonomous_host_runner.py"
)
STATE_KEY = "test-state-authority-key-separate-000001"

# Test-only RSA key already used by the repository's runner fixtures.  Keeping
# it in this canonical selftest makes the installed runtime test independent
# from the retired root dispatcher suite.
RUNNER_MODULUS = (
    "d0b8b8f16d52d468c8a9f292e965751cb1e23028625269b6387c3eb7fe447a4961e14b7c85221dfa46d4e1e9d3507f1c"
    "b5c3a49c86c1b02c0aad9510e068665f4a6a3e082e942fdf9afa37a5b51590b2787c06b6fbf605568fac433fab7a36dee"
    "e5b824b2a9469a99a08f5485efe73044fd4f84194bbde5edee44aa3bdc220e54c53bca058951a0247d9901fac560533344"
    "71b629d3197ce596b9be7e29495068424899ac35bbb55ebd4605e477e605c89ec2eab3579223f8de43d89ba16e812c572e"
    "69db193eb54e30cd88288ebabb772bf25f4dc2f5523e616d323858b15a34100dadd4e6b8fdbc216eeddb6827adbc88f252"
    "857d2db919be3fa60249cbc75"
)
RUNNER_PRIVATE_EXPONENT = (
    "150b22be589edac28bc4b2abc43351f8e8285d619cf4212b598b91493cae0bc43d4599363f37fedcbe6a75327d7726b1a"
    "ed3c05375b4ae7dea3fb1014816ce8779f9b7325cfbdccdc712c62c8352dec957a36d8be2605e0e69a2dd0edccb901fae"
    "d9740bff098293b26f87c759a87ed126f95a64464a20b3e0f6145e68e1db2e04791733c09780b2efe0dd85a652fda379b"
    "9278ceb5026403cc5c54c1946def78d4fb288d389d67c42e9c11128a2354e184197a4f48af4404a3cef42fda13f348065"
    "934bfe40daa32239efd56c049c3941212b9f992fea1827b4d45c48f7dad758b679e351b5f9decb0b2c99236a42da28d0c"
    "8c09805116f78ae93f722422b0b"
)
RUNNER_PRIVATE_KEY = (
    f"rsa-v1:{RUNNER_MODULUS}:10001:{RUNNER_PRIVATE_EXPONENT}"
)


def load_module(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


loop = load_module("workflow_runtime_host_runner_loop_test", LOOP_PATH)
runner = load_module("workflow_runtime_host_runner_contract_test", RUNNER_PATH)
RUNNER_PUBLIC_KEY = runner.derive_runner_public_key(RUNNER_PRIVATE_KEY)


def executable_intent() -> dict[str, Any]:
    return {
        "task_kind": "small-task",
        "task_type": "execution",
        "loop_policy": "auto",
        "final_goal_provided": True,
        "autonomous_execution_requested": True,
        "independent_verifier_available": True,
    }


def admission_contract(
    command: list[str],
    *,
    deadline: datetime | None = None,
    behavior_write: bool = False,
    execution_cwd: Path = ROOT,
) -> dict[str, Any]:
    deadline = deadline or datetime.now(timezone.utc) + timedelta(seconds=10)
    return {
        "admission_id": "admission-host-runner",
        "primary_goal": "execute exactly one admitted verification command",
        "primary_output": "signed runner evidence",
        "allowed_reads": ["**"],
        "allowed_writes": ["src/**"] if behavior_write else [],
        "allowed_files": ["src/a.py"] if behavior_write else [],
        "no_touch": [".git/**"],
        "max_change_budget": 1,
        "implementation_root": str(execution_cwd.resolve(strict=True)),
        "execution_cwd": str(execution_cwd.resolve(strict=True)),
        "verification_command": command,
        "done_when": ["the admitted command result is captured"],
        "stop_when": ["the absolute deadline is reached"],
        "evidence_required": ["signed raw command output"],
        "policy_decision": {
            "decision": "allow",
            "decision_id": "policy-host-runner",
            "allowed_actions": ["bounded-recovery", "verification-probe"],
        },
        "test_oracle_contract": {
            "status": "pass",
            "oracle_id": "oracle-host-runner",
        },
        "verifier_contract": {
            "status": "pass",
            "verifier_id": "verifier-host-runner",
        },
        "budget_envelope": {
            "time_basis": "absolute-utc",
            "deadline_utc": deadline.isoformat(),
            "token_limit": 100,
            "cost_limit_microunits": 100,
            "tool_call_limit": 10,
            "changed_file_limit": 1,
            "diff_byte_limit": 4096,
            "max_loop_depth": 1,
            "loop_depth": 1,
            "parent_loop_id": "",
            "ancestor_loop_ids": [],
        },
    }


def bound_running_state(
    command: list[str],
    *,
    deadline: datetime | None = None,
    behavior_write: bool = False,
    execution_cwd: Path = ROOT,
) -> dict[str, Any]:
    contract = admission_contract(
        command,
        deadline=deadline,
        behavior_write=behavior_write,
        execution_cwd=execution_cwd,
    )
    execution = loop.canonical_execution_context(contract)
    contract.update(execution)
    state = loop.new_loop_state(
        "loop-host-runner",
        contract["primary_goal"],
        loop.build_loop_policy(executable_intent()),
    )
    binding = {
        "admission_id": contract["admission_id"],
        "admission_contract_hash": loop.canonical_json_sha256(contract),
        "policy_decision_id": contract["policy_decision"]["decision_id"],
        "verifier_id": contract["verifier_contract"]["verifier_id"],
        "oracle_id": contract["test_oracle_contract"]["oracle_id"],
        "behavior_write": behavior_write,
        "allowed_paths": ["src/a.py"] if behavior_write else [],
        **execution,
    }
    for field in loop.ACCEPTANCE_CONTRACT_FIELDS:
        binding[field] = contract[field]
        binding[f"{field}_sha256"] = loop.canonical_json_sha256(contract[field])
    binding["budget_envelope"] = contract["budget_envelope"]
    binding["budget_envelope_sha256"] = loop.canonical_json_sha256(
        contract["budget_envelope"]
    )
    state["admission_binding"] = binding
    state = loop.attach_admission_authority(state)
    return loop.start_attempt(
        state,
        attempt_id="attempt-host-runner",
        idempotency_key="idempotency-host-runner",
        side_effect_class="readonly" if not behavior_write else "idempotent",
        action_kind="verification-probe" if not behavior_write else "bounded-source-edit",
        action_digest=loop.canonical_json_sha256(command),
    )


def attempt_result(state: dict[str, Any], **updates: Any) -> dict[str, Any]:
    attempt = state["attempts"][-1]
    result = {
        "attempt_id": attempt["attempt_id"],
        "action_hash": attempt["action_hash"],
        "oracle_id": "oracle-host-runner",
        "verifier_id": "verifier-host-runner",
        "change_set": [],
    }
    result.update(updates)
    return result


def runner_environment() -> dict[str, str]:
    environment = dict(os.environ)
    environment.pop(loop.AUTHORITY_KEY_ENV, None)
    environment[loop.RUNNER_AUTHORITY_KEY_ENV] = RUNNER_PRIVATE_KEY
    environment[loop.RUNNER_PUBLIC_KEY_ENV] = RUNNER_PUBLIC_KEY
    return environment


def invoke_runner(
    state: dict[str, Any],
    artifact_root: Path,
    result: dict[str, Any],
    *,
    timeout_seconds: float,
) -> tuple[subprocess.CompletedProcess[str], dict[str, Any]]:
    inputs = artifact_root / "runner-inputs"
    inputs.mkdir(parents=True, exist_ok=True)
    state_path = inputs / "state.json"
    result_path = inputs / "attempt-result.json"
    state_path.write_text(json.dumps(state), encoding="utf-8")
    result_path.write_text(json.dumps(result), encoding="utf-8")
    completed = subprocess.run(
        [
            sys.executable,
            str(RUNNER_PATH),
            "--state",
            str(state_path),
            "--artifact-root",
            str(artifact_root),
            "--attempt-result",
            str(result_path),
            "--timeout-seconds",
            str(timeout_seconds),
            "--cwd",
            str(ROOT),
        ],
        cwd=ROOT,
        env=runner_environment(),
        capture_output=True,
        text=True,
        timeout=max(10.0, timeout_seconds + 5.0),
        check=False,
    )
    output = completed.stdout.strip() or completed.stderr.strip()
    if not output:
        raise AssertionError(
            f"runner emitted no JSON: rc={completed.returncode} stderr={completed.stderr}"
        )
    return completed, json.loads(output.splitlines()[-1])


def stop_process(process: subprocess.Popen[str]) -> None:
    """Bounded cleanup that reaps the wrapper before its temp tree is removed."""

    if process.poll() is None:
        process.kill()
    try:
        process.communicate(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate(timeout=5)


def wait_for_ready(
    process: subprocess.Popen[str], ready_path: Path, *, timeout_seconds: float
) -> None:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        if ready_path.is_file():
            if ready_path.read_text(encoding="utf-8") != "READY\n":
                raise AssertionError("runner ready handshake was malformed")
            return
        if process.poll() is not None:
            stdout, stderr = process.communicate(timeout=5)
            raise AssertionError(
                "runner exited before READY handshake: "
                f"rc={process.returncode} stdout={stdout!r} stderr={stderr!r}"
            )
        time.sleep(0.02)
    raise AssertionError(
        f"runner did not become READY within {timeout_seconds:.1f} seconds"
    )


def ready_runner_main(ready_path: Path) -> int:
    ready_path.write_text("READY\n", encoding="utf-8")
    print("READY", flush=True)
    try:
        payload = json.loads(sys.stdin.readline())
        produced = runner.execute_bound_verification(
            payload["state"],
            payload["artifact_root"],
            timeout_seconds=payload["timeout_seconds"],
            cwd=payload["cwd"],
            attempt_result=payload["attempt_result"],
        )
    except (OSError, RuntimeError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "blocked", "error": str(exc)}), flush=True)
        return 2
    print(json.dumps(produced, sort_keys=True), flush=True)
    return 0 if produced["status"] == "pass" else 124 if produced["status"] == "timeout" else 1


class HostRunnerContractTests(unittest.TestCase):
    def setUp(self) -> None:
        environment = mock.patch.dict(
            os.environ,
            {
                loop.AUTHORITY_KEY_ENV: STATE_KEY,
                loop.RUNNER_PUBLIC_KEY_ENV: RUNNER_PUBLIC_KEY,
            },
            clear=False,
        )
        environment.start()
        self.addCleanup(environment.stop)
        os.environ.pop(loop.RUNNER_AUTHORITY_KEY_ENV, None)

    @unittest.skipUnless(os.name == "nt", "fixed taskkill path is a Windows contract")
    def test_windows_cancellation_uses_fixed_system_taskkill_not_path_lookup(self) -> None:
        process = mock.Mock(pid=43210)
        process.poll.side_effect = [None, 0]
        with mock.patch.object(runner.subprocess, "run") as run:
            runner._cancel_process(process)
        argv = run.call_args.args[0]
        expected = (
            Path(os.environ.get("SYSTEMROOT") or os.environ["WINDIR"])
            / "System32"
            / "taskkill.exe"
        ).resolve(strict=True)
        self.assertEqual(Path(argv[0]).resolve(strict=True), expected)
        self.assertNotEqual(argv[0].lower(), "taskkill")
        self.assertNotIn("PATH", run.call_args.kwargs["env"])

    def test_canonical_argv_executes_once_and_emits_live_signed_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            artifact_root = Path(tmp) / "artifact"
            marker = Path(tmp) / "execution-count.txt"
            code = (
                "import json,sys; from pathlib import Path; "
                f"p=Path({str(marker)!r}); "
                "p.write_text(str(int(p.read_text())+1) if p.exists() else '1'); "
                "print(json.dumps(sys.argv[1:]))"
            )
            command = [sys.executable, "-c", code, "one argument", "--literal-token"]
            state = bound_running_state(command)
            result = attempt_result(state)
            completed, produced = invoke_runner(
                state, artifact_root, result, timeout_seconds=3.0
            )

            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertEqual(produced["status"], "pass")
            self.assertEqual(marker.read_text(encoding="utf-8"), "1")
            attempt = state["attempts"][-1]
            receipt = loop.validate_test_result_receipt(
                state, attempt, produced["test_result_receipt_path"], artifact_root
            )
            canonical_command = [receipt["verification_executable_path"], *command[1:]]
            self.assertEqual(
                receipt["command_argv_sha256"],
                loop.canonical_json_sha256(canonical_command),
            )
            output = Path(receipt["raw_output_artifact_path"]).read_text(encoding="utf-8")
            self.assertIn('["one argument", "--literal-token"]', output)
            telemetry = loop.validate_runner_usage_telemetry(
                state,
                attempt,
                result,
                produced["usage_telemetry_receipt_path"],
                artifact_root,
            )
            self.assertEqual(telemetry["test_result_authority_signature"], receipt["authority_signature"])
            self.assertEqual(telemetry["tool_calls_used"], 1)

    def test_absolute_deadline_clamps_timeout_and_cancels_before_deadline(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            artifact_root = Path(tmp) / "artifact"
            ready_path = Path(tmp) / "runner.ready"
            process = subprocess.Popen(
                [
                    sys.executable,
                    str(Path(__file__).resolve()),
                    "--ready-runner",
                    str(ready_path),
                ],
                cwd=ROOT,
                env=runner_environment(),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            try:
                wait_for_ready(process, ready_path, timeout_seconds=10.0)
                deadline_window_seconds = 8.0
                requested_timeout_seconds = 30.0
                deadline = datetime.now(timezone.utc) + timedelta(
                    seconds=deadline_window_seconds
                )
                state = bound_running_state(
                    [sys.executable, "-c", "import time; time.sleep(30)"],
                    deadline=deadline,
                )
                payload = {
                    "state": state,
                    "artifact_root": str(artifact_root),
                    "timeout_seconds": requested_timeout_seconds,
                    "cwd": str(ROOT),
                    "attempt_result": attempt_result(state),
                }
                started = time.monotonic()
                stdout, stderr = process.communicate(
                    json.dumps(payload) + "\n", timeout=25
                )
                elapsed = time.monotonic() - started
                produced = json.loads(
                    (stdout.strip() or stderr.strip()).splitlines()[-1]
                )

                self.assertEqual(process.returncode, 124, stderr)
                self.assertLess(elapsed, 15.0)
                attempt = state["attempts"][-1]
                receipt = loop.validate_test_result_receipt(
                    state,
                    attempt,
                    produced["test_result_receipt_path"],
                    artifact_root,
                )
                self.assertTrue(receipt["timed_out"])
                self.assertGreater(receipt["execution_timeout_seconds"], 0)
                self.assertLess(
                    receipt["execution_timeout_seconds"],
                    deadline_window_seconds,
                )
                self.assertLess(
                    receipt["execution_timeout_seconds"],
                    requested_timeout_seconds,
                )
                self.assertTrue(receipt["cancellation_requested_at"])
                self.assertLessEqual(
                    datetime.fromisoformat(receipt["cancellation_requested_at"]),
                    deadline,
                )
                self.assertEqual(
                    receipt["command_finished_at"], receipt["process_terminated_at"]
                )
            finally:
                stop_process(process)

    def test_attempt_action_diff_and_result_binding_tamper_fail_closed(self) -> None:
        for field, value, expected in (
            ("attempt_id", "stale-attempt", "attempt_id mismatch"),
            ("action_hash", "0" * 64, "action_hash mismatch"),
        ):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as tmp:
                marker = Path(tmp) / "must-not-execute.txt"
                command = [
                    sys.executable,
                    "-c",
                    f"from pathlib import Path; Path({str(marker)!r}).write_text('ran')",
                ]
                state = bound_running_state(command)
                result = attempt_result(state, **{field: value})
                completed, produced = invoke_runner(
                    state, Path(tmp) / "artifact", result, timeout_seconds=2.0
                )
                self.assertEqual(completed.returncode, 2)
                self.assertEqual(produced["status"], "blocked")
                self.assertIn(expected, produced["error"])
                self.assertFalse(marker.exists())

        with tempfile.TemporaryDirectory() as tmp:
            artifact_root = Path(tmp) / "artifact"
            diff_path = artifact_root / "attempts" / "attempt.diff"
            diff_path.parent.mkdir(parents=True)
            diff_path.write_text(
                "--- a/src/a.py\n+++ b/src/a.py\n@@ -1 +1 @@\n-old\n+new\n",
                encoding="utf-8",
            )
            state = bound_running_state(
                [sys.executable, "-c", "pass"], behavior_write=True
            )
            valid = attempt_result(
                state,
                change_set=["src/a.py"],
                diff_artifact_path=str(diff_path),
                diff_sha256=hashlib.sha256(diff_path.read_bytes()).hexdigest(),
            )
            self.assertEqual(
                loop.validate_attempt_artifacts(state, valid, artifact_root)["change_set"],
                ["src/a.py"],
            )
            for label, mutation, expected in (
                ("diff", {"diff_sha256": "0" * 64}, "diff_sha256 mismatch"),
                ("change_set", {"change_set": ["src/other.py"]}, "outside admitted paths"),
                ("oracle", {"oracle_id": "attacker-oracle"}, "oracle_id mismatch"),
                ("verifier", {"verifier_id": "attacker-verifier"}, "verifier_id mismatch"),
            ):
                with self.subTest(binding=label):
                    tampered = {**valid, **mutation}
                    with self.assertRaisesRegex(ValueError, expected):
                        loop.validate_attempt_artifacts(state, tampered, artifact_root)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--ready-runner":
        raise SystemExit(ready_runner_main(Path(sys.argv[2])))
    unittest.main()
