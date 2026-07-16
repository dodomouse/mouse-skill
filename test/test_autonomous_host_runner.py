#!/usr/bin/env python3
"""Security contract tests for the foreground autonomous host runner."""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
LOOP_PATH = ROOT / "wuyong-workflow-runtime" / "scripts" / "autonomous_loop.py"
RUNNER_PATH = ROOT / "wuyong-workflow-runtime" / "scripts" / "autonomous_host_runner.py"
READY_RUNNER_FIXTURE_PATH = ROOT / "test" / "fixtures" / "ready_autonomous_host_runner.py"


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


loop = load_module("autonomous_loop_host_runner_test", LOOP_PATH)
runner = load_module("autonomous_host_runner_test", RUNNER_PATH)

STATE_KEY = "test-state-authority-key-separate-000001"
RUNNER_KEY_FIXTURE = json.loads(
    (ROOT / "test" / "fixtures" / "autonomous-runner-rsa-key.json").read_text(
        encoding="utf-8"
    )
)
RUNNER_PRIVATE_KEY = (
    f"rsa-v1:{RUNNER_KEY_FIXTURE['n']}:{RUNNER_KEY_FIXTURE['e']}:"
    f"{RUNNER_KEY_FIXTURE['d']}"
)
RUNNER_PUBLIC_KEY = runner.derive_runner_public_key(RUNNER_PRIVATE_KEY)


def executable_intent() -> dict:
    return {
        "task_kind": "small-task",
        "loop_policy": "auto",
        "final_goal_provided": True,
        "autonomous_execution_requested": True,
        "independent_verifier_available": True,
        "loop_depth": 1,
    }


def runnable_slice(
    command: list[str],
    deadline: datetime | None = None,
    *,
    behavior_write: bool = False,
    execution_cwd: Path = ROOT,
    implementation_root: Path | None = None,
) -> dict:
    deadline = deadline or datetime.now(timezone.utc) + timedelta(seconds=10)
    implementation_root = implementation_root or execution_cwd
    return {
        "slice_id": "slice-runner",
        "primary_goal": "execute the admitted verification command",
        "primary_output": "runner receipt",
        "allowed_reads": ["test/**"],
        "allowed_writes": ["src/**"] if behavior_write else [],
        "allowed_files": ["src/a.py"] if behavior_write else [],
        "no_touch": [".git/**"],
        "max_change_budget": "no behavior writes",
        "implementation_root": str(implementation_root.resolve()),
        "execution_cwd": str(execution_cwd.resolve()),
        "verification_command": command,
        "done_when": ["real command result is captured"],
        "stop_when": ["deadline reached"],
        "evidence_required": ["runner receipt"],
        "policy_decision": {
            "decision": "allow",
            "decision_id": "policy-runner",
            "allowed_actions": ["execute-slice", "bounded-recovery"],
        },
        "test_oracle_contract": {
            "status": "pass",
            "oracle_id": "oracle-runner",
            "required_cases": ["real command result is captured"],
        },
        "verifier_contract": {"status": "pass", "verifier_id": "verifier-runner"},
        "budget_envelope": {
            "time_basis": "absolute-utc",
            "deadline_utc": deadline.isoformat(),
            "token_limit": 100,
            "cost_limit_microunits": 100,
            "tool_call_limit": 10,
            "changed_file_limit": 1,
            "diff_byte_limit": 1,
            "max_loop_depth": 1,
            "loop_depth": 1,
            "parent_loop_id": "",
            "ancestor_loop_ids": [],
        },
    }


def bound_running_state(
    command: list[str],
    deadline: datetime | None = None,
    *,
    behavior_write: bool = False,
    execution_cwd: Path = ROOT,
    implementation_root: Path | None = None,
) -> dict:
    contract = runnable_slice(
        command,
        deadline,
        behavior_write=behavior_write,
        execution_cwd=execution_cwd,
        implementation_root=implementation_root,
    )
    contract["verification_command"] = loop.canonical_execution_context(contract)[
        "verification_command"
    ]
    state = loop.new_loop_state(
        "loop-runner", contract["primary_goal"], loop.build_loop_policy(executable_intent())
    )
    binding = {
        "slice_id": contract["slice_id"],
        "slice_contract_hash": loop.canonical_json_sha256(contract),
        "policy_decision_id": contract["policy_decision"]["decision_id"],
        "verifier_id": contract["verifier_contract"]["verifier_id"],
        "oracle_id": contract["test_oracle_contract"]["oracle_id"],
        "behavior_write": behavior_write,
        "allowed_paths": ["src/a.py"] if behavior_write else [],
        "implementation_root": contract["implementation_root"],
        "execution_cwd": contract["execution_cwd"],
        "verification_executable_path": str(Path(command[0]).resolve(strict=True)),
        "verification_executable_sha256": runner.file_sha256(
            Path(command[0]).resolve(strict=True)
        ),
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
        attempt_id="attempt-runner",
        idempotency_key="key-runner",
        side_effect_class="readonly",
        action_kind="test-execution",
        action_digest=loop.canonical_json_sha256(command),
    )


def invoke_runner_process(
    state: dict,
    artifact_root: Path,
    attempt_result: dict,
    *,
    timeout_seconds: float,
    max_output_bytes: int | None = None,
    cwd: Path = ROOT,
    extra_environment: dict[str, str] | None = None,
) -> tuple[subprocess.CompletedProcess[str], dict]:
    inputs = artifact_root / "runner-inputs"
    inputs.mkdir(parents=True, exist_ok=True)
    state_path = inputs / "state.json"
    result_path = inputs / "attempt-result.json"
    state_path.write_text(json.dumps(state), encoding="utf-8")
    result_path.write_text(json.dumps(attempt_result), encoding="utf-8")
    command = [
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
        str(cwd),
    ]
    if max_output_bytes is not None:
        command.extend(["--max-output-bytes", str(max_output_bytes)])
    environment = dict(os.environ)
    environment.pop(loop.AUTHORITY_KEY_ENV, None)
    environment[loop.RUNNER_AUTHORITY_KEY_ENV] = RUNNER_PRIVATE_KEY
    environment[loop.RUNNER_PUBLIC_KEY_ENV] = RUNNER_PUBLIC_KEY
    environment.update(extra_environment or {})
    completed = subprocess.run(
        command,
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        timeout=max(10.0, timeout_seconds + 5.0),
        check=False,
    )
    output = completed.stdout.strip() or completed.stderr.strip()
    if not output:
        raise AssertionError(
            f"runner process produced no JSON stdout: rc={completed.returncode} stderr={completed.stderr}"
        )
    return completed, json.loads(output.splitlines()[-1])


def start_ready_runner_process() -> subprocess.Popen[str]:
    environment = dict(os.environ)
    environment.pop(loop.AUTHORITY_KEY_ENV, None)
    environment[loop.RUNNER_AUTHORITY_KEY_ENV] = RUNNER_PRIVATE_KEY
    environment[loop.RUNNER_PUBLIC_KEY_ENV] = RUNNER_PUBLIC_KEY
    process = subprocess.Popen(
        [sys.executable, str(READY_RUNNER_FIXTURE_PATH)],
        cwd=ROOT,
        env=environment,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    if process.stdout is None:
        process.kill()
        raise AssertionError("ready runner stdout pipe was not created")
    ready = process.stdout.readline().strip()
    if ready != "READY":
        process.kill()
        _, stderr = process.communicate(timeout=5.0)
        raise AssertionError(f"ready runner handshake failed: {ready!r} {stderr!r}")
    return process


class AutonomousHostRunnerTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "fixed taskkill path is a Windows contract")
    def test_windows_cancellation_uses_fixed_system_taskkill_not_path_lookup(self):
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

    def setUp(self) -> None:
        os.environ[loop.AUTHORITY_KEY_ENV] = STATE_KEY
        os.environ[loop.RUNNER_PUBLIC_KEY_ENV] = RUNNER_PUBLIC_KEY
        os.environ.pop(loop.RUNNER_AUTHORITY_KEY_ENV, None)

    def test_same_state_and_runner_key_is_rejected_before_state_start(self):
        with mock.patch.dict(
            os.environ,
            {
                loop.AUTHORITY_KEY_ENV: STATE_KEY,
                loop.RUNNER_AUTHORITY_KEY_ENV: STATE_KEY,
                loop.RUNNER_PUBLIC_KEY_ENV: RUNNER_PUBLIC_KEY,
            },
            clear=False,
        ):
            decision = loop.admit_autonomous_loop(
                executable_intent(), runnable_slice([sys.executable, "-c", "pass"])
            )
        self.assertEqual(decision["status"], "not-admitted")
        self.assertIn("authority_keys_not_distinct", decision["missing_or_blocked"])

    def test_runner_rejects_noncanonical_string_command_before_execution(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "artifact"
            marker = root / "must-not-exist.txt"
            command = [
                sys.executable,
                "-c",
                f"from pathlib import Path; Path({str(marker)!r}).write_text('ran')",
            ]
            state = bound_running_state(command)
            state["admission_binding"]["verification_command"] = (
                rf'"{sys.executable}" -c "pass" C:\Program Files\unsafe.py'
            )
            state["admission_binding"]["verification_command_sha256"] = (
                loop.canonical_json_sha256(
                    state["admission_binding"]["verification_command"]
                )
            )
            state = loop.attach_admission_authority(state)
            attempt = state["attempts"][-1]
            completed, produced = invoke_runner_process(
                state,
                root,
                {
                    "attempt_id": attempt["attempt_id"],
                    "action_hash": attempt["action_hash"],
                    "change_set": [],
                },
                timeout_seconds=2.0,
            )
            self.assertEqual(completed.returncode, 2)
            self.assertEqual(produced["status"], "blocked")
            self.assertIn("argv array", produced["error"])
            self.assertFalse(marker.exists())

    def test_runner_rejects_caller_cwd_that_differs_from_admission(self):
        with tempfile.TemporaryDirectory() as tmp:
            temp = Path(tmp)
            admitted_cwd = temp / "admitted"
            caller_cwd = temp / "caller-controlled"
            admitted_cwd.mkdir()
            caller_cwd.mkdir()
            marker = caller_cwd / "must-not-exist.txt"
            command = [
                sys.executable,
                "-c",
                "from pathlib import Path; Path('must-not-exist.txt').write_text('ran')",
            ]
            state = bound_running_state(command, execution_cwd=admitted_cwd)
            attempt = state["attempts"][-1]
            completed, produced = invoke_runner_process(
                state,
                temp / "artifact",
                {
                    "attempt_id": attempt["attempt_id"],
                    "action_hash": attempt["action_hash"],
                    "change_set": [],
                },
                timeout_seconds=2.0,
                cwd=caller_cwd,
            )
            self.assertEqual(completed.returncode, 2)
            self.assertEqual(produced["status"], "blocked")
            self.assertIn("execution_cwd", produced["error"])
            self.assertFalse(marker.exists())

    def test_runner_rejects_tampered_executable_identity_before_execution(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "artifact"
            marker = Path(tmp) / "must-not-exist.txt"
            command = [
                sys.executable,
                "-c",
                f"from pathlib import Path; Path({str(marker)!r}).write_text('ran')",
            ]
            state = bound_running_state(command)
            state["admission_binding"]["verification_executable_sha256"] = "0" * 64
            state = loop.attach_admission_authority(state)
            attempt = state["attempts"][-1]
            completed, produced = invoke_runner_process(
                state,
                root,
                {
                    "attempt_id": attempt["attempt_id"],
                    "action_hash": attempt["action_hash"],
                    "change_set": [],
                },
                timeout_seconds=2.0,
            )
            self.assertEqual(completed.returncode, 2)
            self.assertEqual(produced["status"], "blocked")
            self.assertIn("executable", produced["error"])
            self.assertFalse(marker.exists())

    def test_behavior_write_is_blocked_without_trusted_workspace_diff_provider(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "artifact"
            marker = root / "must-not-exist.txt"
            command = [
                sys.executable,
                "-c",
                f"from pathlib import Path; Path({str(marker)!r}).write_text('ran')",
            ]
            state = bound_running_state(command, behavior_write=True)
            attempt = state["attempts"][-1]
            completed, produced = invoke_runner_process(
                state,
                root,
                {
                    "attempt_id": attempt["attempt_id"],
                    "action_hash": attempt["action_hash"],
                    "change_set": ["src/a.py"],
                },
                timeout_seconds=2.0,
            )
            self.assertEqual(completed.returncode, 2)
            self.assertEqual(produced["status"], "blocked")
            self.assertIn("trusted workspace diff provider", produced["error"])
            self.assertFalse(marker.exists())

    def test_loop_refuses_to_sign_caller_declared_test_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "artifact"
            command = [sys.executable, "-c", "print('caller controlled')"]
            state = bound_running_state(command)
            claimed = root / "caller-result.json"
            claimed.parent.mkdir(parents=True)
            claimed.write_text(
                json.dumps(
                    {
                        "returncode": 0,
                        "failed_count": 0,
                        "passed_count": 999999,
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "runner producer.*required"):
                loop.issue_test_result_receipt(
                    state,
                    claimed,
                    root,
                    returncode=0,
                    failed_count=0,
                    passed_count=999999,
                )

    def test_same_process_environment_toggle_cannot_activate_runner_authority(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "artifact"
            command = [sys.executable, "-c", "pass"]
            state = bound_running_state(command)
            attempt = state["attempts"][-1]
            attempt_result = {
                "attempt_id": attempt["attempt_id"],
                "action_hash": attempt["action_hash"],
                "oracle_id": "oracle-runner",
                "verifier_id": "verifier-runner",
                "change_set": [],
            }
            with mock.patch.dict(
                os.environ,
                {loop.RUNNER_AUTHORITY_KEY_ENV: RUNNER_PRIVATE_KEY},
                clear=False,
            ):
                os.environ.pop(loop.AUTHORITY_KEY_ENV, None)
                with self.assertRaisesRegex(ValueError, "dedicated runner process"):
                    runner.execute_bound_verification(
                        state,
                        root,
                        timeout_seconds=2.0,
                        cwd=ROOT,
                        attempt_result=attempt_result,
                    )

    def test_real_command_result_is_signed_by_runner_and_secrets_are_scrubbed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "artifact"
            code = (
                "import os; "
                "print('runner-ok'); "
                "print(os.getenv('WUYONG_AUTONOMOUS_AUTHORITY_KEY')); "
                "print(os.getenv('WUYONG_RUNNER_TELEMETRY_AUTHORITY_KEY')); "
                "print(os.getenv('WUYONG_DUMMY_CREDENTIAL'))"
            )
            command = [sys.executable, "-c", code]
            state = bound_running_state(command)
            attempt = state["attempts"][-1]
            attempt_result = {
                "attempt_id": attempt["attempt_id"],
                "action_hash": attempt["action_hash"],
                "oracle_id": "oracle-runner",
                "verifier_id": "verifier-runner",
                "change_set": [],
            }
            completed, produced = invoke_runner_process(
                state,
                root,
                attempt_result,
                timeout_seconds=2.0,
                extra_environment={"WUYONG_DUMMY_CREDENTIAL": "must-not-leak"},
            )
            self.assertEqual(completed.returncode, 0)
            self.assertNotEqual(produced["producer_pid"], os.getpid())
            self.assertEqual(produced["process_role"], "runner-only")
            self.assertEqual(produced["status"], "pass")
            self.assertEqual(produced["returncode"], 0)
            receipt = loop.validate_test_result_receipt(
                state, attempt, produced["test_result_receipt_path"], root
            )
            self.assertEqual(receipt["failed_count"], 0)
            self.assertEqual(receipt["passed_count"], 1)
            self.assertEqual(receipt["count_semantics"], "command-exit-status")
            output = Path(receipt["raw_output_artifact_path"]).read_text(encoding="utf-8")
            self.assertIn("runner-ok", output)
            self.assertEqual(output.count("None"), 3)
            self.assertNotIn("must-not-leak", output)

            telemetry = loop.validate_runner_usage_telemetry(
                state,
                attempt,
                attempt_result,
                produced["usage_telemetry_receipt_path"],
                root,
            )
            self.assertEqual(telemetry["tokens_measurement_status"], "unavailable")
            self.assertIsNone(telemetry["tokens_used"])
            self.assertEqual(telemetry["cost_measurement_status"], "unavailable")
            self.assertIsNone(telemetry["cost_microunits"])
            self.assertEqual(telemetry["tool_calls_measurement_status"], "available")
            self.assertEqual(telemetry["tool_calls_used"], 1)
            with self.assertRaisesRegex(ValueError, "required budget telemetry unavailable"):
                loop.issue_usage_receipt(
                    state,
                    attempt_result,
                    root,
                    runner_telemetry_artifact_path=produced[
                        "usage_telemetry_receipt_path"
                    ],
                )

    def test_runner_cancels_actual_process_at_relative_timeout(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "artifact"
            command = [sys.executable, "-c", "import time; time.sleep(5)"]
            state = bound_running_state(
                command, datetime.now(timezone.utc) + timedelta(seconds=5)
            )
            attempt = state["attempts"][-1]
            attempt_result = {
                "attempt_id": attempt["attempt_id"],
                "action_hash": attempt["action_hash"],
                "oracle_id": "oracle-runner",
                "verifier_id": "verifier-runner",
                "change_set": [],
            }
            started = time.monotonic()
            completed, produced = invoke_runner_process(
                state, root, attempt_result, timeout_seconds=0.15
            )
            elapsed = time.monotonic() - started
            self.assertEqual(completed.returncode, 124)
            self.assertEqual(produced["status"], "timeout")
            self.assertTrue(produced["timed_out"])
            self.assertLess(elapsed, 2.0)
            receipt = loop.validate_test_result_receipt(
                state, attempt, produced["test_result_receipt_path"], root
            )
            self.assertEqual(receipt["status"], "timeout")
            self.assertTrue(receipt["timed_out"])
            self.assertNotEqual(receipt["returncode"], 0)
            recorded_input = {
                **attempt_result,
                "attempt_outcome": "success",
                "outcome_certainty": "known",
                "oracle_status": "pass",
                "verifier_status": "pass",
                "evidence_links": [],
                "test_result_receipt_path": produced["test_result_receipt_path"],
                "runner_telemetry_receipt_path": produced[
                    "usage_telemetry_receipt_path"
                ],
            }
            recorded = loop.record_attempt_result(state, recorded_input, artifact_root=root)
            self.assertEqual(recorded["status"], "unknown_outcome")
            self.assertEqual(recorded["attempts"][-1]["status"], "unknown_outcome")

    def test_near_deadline_timeout_receipt_survives_cancellation_and_persistence_grace(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "artifact"
            # Import and authenticate the dedicated runner before starting the
            # absolute budget.  This isolates the contract under test from
            # unrelated process-launch contention in the root healthcheck.
            process = start_ready_runner_process()
            self.addCleanup(lambda: process.kill() if process.poll() is None else None)
            deadline = datetime.now(timezone.utc) + timedelta(seconds=4.0)
            command = [sys.executable, "-c", "import time; time.sleep(20)"]
            state = bound_running_state(command, deadline)
            attempt = state["attempts"][-1]
            result = {
                "attempt_id": attempt["attempt_id"],
                "action_hash": attempt["action_hash"],
                "oracle_id": "oracle-runner",
                "verifier_id": "verifier-runner",
                "change_set": [],
            }
            payload = {
                "state": state,
                "artifact_root": str(root),
                "timeout_seconds": 20.0,
                "cwd": str(ROOT),
                "attempt_result": result,
            }
            stdout, stderr = process.communicate(
                json.dumps(payload) + "\n", timeout=15.0
            )
            output = stdout.strip() or stderr.strip()
            produced = json.loads(output.splitlines()[-1])
            self.assertEqual(process.returncode, 124, stderr)
            receipt = loop.validate_test_result_receipt(
                state, attempt, produced["test_result_receipt_path"], root
            )
            self.assertTrue(receipt["timed_out"])
            self.assertEqual(
                receipt["command_finished_at"], receipt["process_terminated_at"]
            )
            terminated = datetime.fromisoformat(receipt["process_terminated_at"])
            persisted = datetime.fromisoformat(receipt["evidence_completed_at"])
            self.assertGreaterEqual(persisted, terminated)
            self.assertEqual(receipt["deadline_overrun"], terminated > deadline)

    def test_runner_timeout_terminates_spawned_process_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "artifact"
            marker = Path(tmp) / "child-survived.txt"
            child_code = (
                "import time; from pathlib import Path; "
                f"time.sleep(0.8); Path({str(marker)!r}).write_text('survived', encoding='utf-8')"
            )
            parent_code = (
                "import subprocess, sys, time; "
                f"subprocess.Popen([sys.executable, '-c', {child_code!r}]); "
                "time.sleep(5)"
            )
            command = [sys.executable, "-c", parent_code]
            state = bound_running_state(
                command, datetime.now(timezone.utc) + timedelta(seconds=5)
            )
            attempt = state["attempts"][-1]
            result = {
                "attempt_id": attempt["attempt_id"],
                "action_hash": attempt["action_hash"],
                "oracle_id": "oracle-runner",
                "verifier_id": "verifier-runner",
                "change_set": [],
            }
            completed, produced = invoke_runner_process(
                state, root, result, timeout_seconds=0.15
            )
            self.assertEqual(completed.returncode, 124)
            self.assertEqual(produced["status"], "timeout")
            time.sleep(1.0)
            self.assertFalse(
                marker.exists(),
                "spawned child survived the runner deadline cancellation",
            )

    def test_runner_success_terminates_lingering_spawned_process_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "artifact"
            marker = Path(tmp) / "child-survived-success.txt"
            child_code = (
                "import time; from pathlib import Path; "
                f"time.sleep(0.8); Path({str(marker)!r}).write_text('survived', encoding='utf-8')"
            )
            parent_code = (
                "import subprocess, sys; "
                f"subprocess.Popen([sys.executable, '-c', {child_code!r}], "
                "stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, "
                "stderr=subprocess.DEVNULL)"
            )
            command = [sys.executable, "-c", parent_code]
            state = bound_running_state(command)
            attempt = state["attempts"][-1]
            result = {
                "attempt_id": attempt["attempt_id"],
                "action_hash": attempt["action_hash"],
                "oracle_id": "oracle-runner",
                "verifier_id": "verifier-runner",
                "change_set": [],
            }
            completed, produced = invoke_runner_process(
                state, root, result, timeout_seconds=2.0
            )
            self.assertEqual(completed.returncode, 0)
            self.assertEqual(produced["status"], "pass")
            time.sleep(1.0)
            self.assertFalse(
                marker.exists(),
                "spawned child survived after the successful runner leader returned",
            )

    def test_unmeasurable_producer_usage_records_a_terminal_block_not_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "artifact"
            command = [sys.executable, "-c", "print('verification passed')"]
            state = bound_running_state(command)
            attempt = state["attempts"][-1]
            result = {
                "attempt_id": attempt["attempt_id"],
                "action_hash": attempt["action_hash"],
                "attempt_outcome": "passed",
                "outcome_certainty": "known",
                "oracle_status": "pass",
                "oracle_id": "oracle-runner",
                "verifier_status": "pass",
                "verifier_id": "verifier-runner",
                "change_set": [],
                "evidence_links": [],
            }
            completed, produced = invoke_runner_process(
                state, root, result, timeout_seconds=2.0
            )
            self.assertEqual(completed.returncode, 0)
            result["test_result_receipt_path"] = produced[
                "test_result_receipt_path"
            ]
            result["runner_telemetry_receipt_path"] = produced[
                "usage_telemetry_receipt_path"
            ]
            recorded = loop.record_attempt_result(state, result, artifact_root=root)
            self.assertEqual(recorded["status"], "blocked")
            self.assertFalse(recorded["status"] == "verification_candidate")
            stored = recorded["attempts"][-1]["result"]
            self.assertEqual(stored["budget_telemetry_status"], "unavailable")
            self.assertEqual(
                stored["budget_telemetry_unavailable_fields"],
                ["tokens_used", "cost_microunits"],
            )
            self.assertIsNone(stored["runner_telemetry"]["tokens_used"])
            self.assertIsNone(stored["runner_telemetry"]["cost_microunits"])
            self.assertIn("budget telemetry unavailable", recorded["blocking_reasons"][0])

    def test_large_command_output_is_streamed_to_a_bounded_truncated_artifact(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "artifact"
            command = [
                sys.executable,
                "-c",
                "import sys; sys.stdout.buffer.write(b'x' * 1048576)",
            ]
            state = bound_running_state(command)
            attempt = state["attempts"][-1]
            result = {
                "attempt_id": attempt["attempt_id"],
                "action_hash": attempt["action_hash"],
                "oracle_id": "oracle-runner",
                "verifier_id": "verifier-runner",
                "change_set": [],
            }
            completed, produced = invoke_runner_process(
                state,
                root,
                result,
                timeout_seconds=2.0,
                max_output_bytes=4096,
            )
            self.assertEqual(completed.returncode, 0)
            receipt = loop.validate_test_result_receipt(
                state, attempt, produced["test_result_receipt_path"], root
            )
            self.assertTrue(receipt["raw_output_truncated"])
            self.assertEqual(receipt["raw_output_limit_bytes"], 4096)
            self.assertEqual(receipt["raw_output_bytes"], 4096)
            self.assertEqual(
                Path(receipt["raw_output_artifact_path"]).stat().st_size, 4096
            )
            self.assertEqual(receipt["raw_output_total_bytes"], 1048576)

    def test_installed_copy_imports_when_cryptography_is_unavailable(self):
        with tempfile.TemporaryDirectory() as tmp:
            installed_scripts = Path(tmp) / "wuyong-workflow-runtime" / "scripts"
            installed_wizard_scripts = Path(tmp) / "wuyong-task-wizard" / "scripts"
            installed_scripts.mkdir(parents=True)
            installed_wizard_scripts.mkdir(parents=True)
            installed_loop = installed_scripts / "autonomous_loop.py"
            installed_runner = installed_scripts / "autonomous_host_runner.py"
            shutil.copy2(LOOP_PATH, installed_loop)
            shutil.copy2(RUNNER_PATH, installed_runner)
            shutil.copy2(
                ROOT
                / "wuyong-task-wizard"
                / "scripts"
                / "wuyong_process_containment.py",
                installed_wizard_scripts / "wuyong_process_containment.py",
            )
            previous_containment = sys.modules.pop("_wuyong_process_containment", None)
            try:
                with mock.patch.dict(sys.modules, {"cryptography": None}, clear=False):
                    installed_loop_module = load_module(
                        "installed_autonomous_loop_without_crypto", installed_loop
                    )
                    installed_runner_module = load_module(
                        "installed_autonomous_runner_without_crypto", installed_runner
                    )
            finally:
                sys.modules.pop("_wuyong_process_containment", None)
                if previous_containment is not None:
                    sys.modules["_wuyong_process_containment"] = previous_containment
            self.assertTrue(callable(installed_loop_module.validate_test_result_receipt))
            self.assertTrue(callable(installed_runner_module.execute_bound_verification))
            self.assertNotIn("cryptography", installed_loop.read_text(encoding="utf-8"))
            self.assertNotIn("cryptography", installed_runner.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
