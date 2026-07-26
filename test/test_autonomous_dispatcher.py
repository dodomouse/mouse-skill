#!/usr/bin/env python3
"""End-to-end contract for Wizard admission through Verification Gate."""

from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from datetime import datetime, timedelta, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "wuyong-workflow-runtime" / "scripts" / "autonomous_dispatcher.py"
BRIDGE_PATH = ROOT / "wuyong-workflow-runtime" / "scripts" / "autonomous_workflow_bridge.py"
VERIFICATION_GATE_PATH = ROOT / "scripts" / "verification_gate.py"
STATE_SCHEMA_PATH = ROOT / "wuyong-workflow-runtime" / "templates" / "autonomous-loop-state.schema.json"
RUNNER_PATH = ROOT / "wuyong-workflow-runtime" / "scripts" / "autonomous_host_runner.py"
RUNNER_FIXTURE_PATH = ROOT / "test" / "autonomous_runner_fixture.py"

def load_module():
    spec = importlib.util.spec_from_file_location("wuyong_autonomous_dispatcher_test", MODULE_PATH)
    if spec is None or spec.loader is None:
        raise AssertionError(f"cannot import {MODULE_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


dispatcher = load_module()
runner_spec = importlib.util.spec_from_file_location(
    "wuyong_autonomous_host_runner_dispatcher_test", RUNNER_PATH
)
if runner_spec is None or runner_spec.loader is None:
    raise AssertionError(f"cannot import {RUNNER_PATH}")
runner = importlib.util.module_from_spec(runner_spec)
sys.modules[runner_spec.name] = runner
runner_spec.loader.exec_module(runner)
fixture_spec = importlib.util.spec_from_file_location(
    "wuyong_autonomous_runner_fixture_dispatcher_test", RUNNER_FIXTURE_PATH
)
if fixture_spec is None or fixture_spec.loader is None:
    raise AssertionError(f"cannot import {RUNNER_FIXTURE_PATH}")
runner_fixture = importlib.util.module_from_spec(fixture_spec)
sys.modules[fixture_spec.name] = runner_fixture
fixture_spec.loader.exec_module(runner_fixture)
AUTHORITY_KEY = "test-only-autonomous-authority-key-32-bytes"
runner_fixture.configure_state_environment(dispatcher.loop_runtime, AUTHORITY_KEY)


def slice_contract() -> dict:
    return {
        "slice_id": "slice-e2e",
        "primary_goal": "repair the bounded behavior",
        "primary_output": "working patch",
        "allowed_reads": ["src/**", "test/**"],
        "allowed_writes": ["src/**", "test/**"],
        "allowed_files": ["src/a.py", "test/test_a.py"],
        "no_touch": [".git/**"],
        "max_change_budget": 8,
        "implementation_root": str(ROOT.resolve()),
        "execution_cwd": str(ROOT.resolve()),
        "verification_command": [str(Path(sys.executable).resolve()), "-c", "print('2 tests passed')"],
        "done_when": ["oracle and independent verifier pass"],
        "stop_when": ["circuit opens", "budget exhausted"],
        "evidence_required": ["test output", "independent review"],
        "policy_decision": {
            "decision": "allow",
            "decision_id": "policy-e2e",
            "allowed_actions": ["execute-slice", "bounded-recovery"],
        },
        "verifier_contract": {"status": "pass", "verifier_id": "verifier-e2e"},
        "test_oracle_contract": {
            "status": "pass",
            "oracle_id": "oracle-e2e",
            "type": "output_contains",
            "all": ["2 tests passed"],
            "none": ["FAILED", "Traceback"],
        },
        "budget_envelope": {
            "time_basis": "absolute-utc",
            "deadline_utc": "2099-01-01T00:00:00+00:00",
            "token_limit": 100,
            "cost_limit_microunits": 1000,
            "tool_call_limit": 10,
            "changed_file_limit": 10,
            "diff_byte_limit": 10000,
            "max_loop_depth": 1,
            "loop_depth": 1,
            "parent_loop_id": "",
            "ancestor_loop_ids": [],
        },
    }


def intent() -> dict:
    return {
        "task_kind": "bugfix",
        "task_type": "execution",
        "final_goal_provided": True,
        "autonomous_execution_requested": True,
        "independent_verifier_available": True,
        "loop_policy": "auto",
    }


BASE_DECISION = {
    "workflow_control_decision": {"status": "contract-required"},
    "workflow_auto_authorization_source": "explicit-workflow-skill",
    "suggested_work_units": [{"role": "independent-verification"}],
}


def write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def issue_usage(state: dict, attempt_result: dict, artifact_root: Path, **values: int) -> dict:
    return runner_fixture.issue_usage(
        dispatcher.loop_runtime,
        runner,
        state,
        attempt_result,
        artifact_root,
        **values,
    )


def run_cli(script: Path, *args: object, expected_codes: tuple[int, ...] = (0,)) -> subprocess.CompletedProcess[str]:
    completed = subprocess.run(
        [sys.executable, str(script), *(str(arg) for arg in args)],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    if completed.returncode not in expected_codes:
        raise AssertionError(
            f"unexpected exit {completed.returncode}: {script.name} {' '.join(map(str, args))}\n"
            f"stdout:\n{completed.stdout}\nstderr:\n{completed.stderr}"
        )
    return completed


class AutonomousDispatcherTests(unittest.TestCase):
    def test_legacy_forward_slash_command_is_canonicalized_to_one_argv_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            artifact_root = root / "artifact"
            contract = slice_contract()
            executable = Path(sys.executable).resolve().as_posix()
            contract["verification_command"] = (
                f"{shlex.quote(executable)} -3 test/test_a.py"
            )
            initialized = dispatcher.initialize_from_wizard(
                base_decision=BASE_DECISION,
                intent=intent(),
                slice_contract=contract,
                loop_id="loop-command-normalization",
                state_path=artifact_root / "loops" / "command-normalization.json",
                artifact_root=artifact_root,
            )
            self.assertEqual(
                initialized["admission_binding"]["verification_command"][1:],
                ["-3", "test/test_a.py"],
            )
            self.assertTrue(
                Path(initialized["admission_binding"]["verification_command"][0]).is_absolute()
            )
            binding = initialized["admission_binding"]
            executable = Path(binding["verification_executable_path"])
            self.assertEqual(binding["execution_cwd"], str(ROOT.resolve()))
            self.assertEqual(binding["implementation_root"], str(ROOT.resolve()))
            self.assertEqual(binding["verification_command"][0], str(executable))
            self.assertEqual(
                binding["verification_executable_sha256"], file_sha256(executable)
            )

    def test_missing_execution_context_is_rejected_before_state_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            artifact_root = Path(tmp) / "artifact"
            contract = slice_contract()
            contract.pop("execution_cwd")
            initialized = dispatcher.initialize_from_wizard(
                base_decision=BASE_DECISION,
                intent=intent(),
                slice_contract=contract,
                loop_id="loop-missing-cwd",
                state_path=artifact_root / "loops" / "missing-cwd.json",
                artifact_root=artifact_root,
            )
            self.assertEqual(initialized["status"], "not-admitted")
            self.assertFalse(initialized["state_written"])
            self.assertIn(
                "execution_context",
                initialized["route_decision"]["automatic_loop_decision"][
                    "missing_or_blocked"
                ],
            )

    @unittest.skipUnless(os.name == "nt", "Windows relative executable path contract")
    def test_windows_relative_executable_is_resolved_and_hash_bound_at_admission(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            artifact_root = root / "artifact"
            executable = root / "bin" / "verification-probe.exe"
            executable.parent.mkdir()
            executable.write_bytes(b"fixed verification probe fixture")
            contract = slice_contract()
            contract["implementation_root"] = str(root)
            contract["execution_cwd"] = str(root)
            contract["verification_command"] = [r"bin\verification-probe.exe", "--version"]
            initialized = dispatcher.initialize_from_wizard(
                base_decision=BASE_DECISION,
                intent=intent(),
                slice_contract=contract,
                loop_id="loop-relative-executable",
                state_path=artifact_root / "loops" / "relative-executable.json",
                artifact_root=artifact_root,
            )
            self.assertEqual(initialized["status"], "ready")
            binding = initialized["admission_binding"]
            self.assertEqual(
                binding["verification_executable_path"], str(executable.resolve(strict=True))
            )
            self.assertEqual(
                binding["verification_executable_sha256"], file_sha256(executable)
            )
            self.assertEqual(
                binding["verification_command"],
                [str(executable.resolve(strict=True)), "--version"],
            )

    def test_admission_receipt_is_external_hmac_root_of_trust(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            artifact_root = root / "artifact"
            state_path = artifact_root / "loops" / "authority.json"
            initialized = dispatcher.initialize_from_wizard(
                base_decision=BASE_DECISION,
                intent=intent(),
                slice_contract=slice_contract(),
                loop_id="loop-authority",
                state_path=state_path,
                artifact_root=artifact_root,
            )
            self.assertIn("admission_receipt", initialized)
            self.assertEqual(
                initialized["host_secret_environment_exclusions"],
                [
                    "WUYONG_AUTONOMOUS_AUTHORITY_KEY",
                    "WUYONG_RUNNER_TELEMETRY_AUTHORITY_KEY",
                ],
            )
            state = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertEqual(state["admission_receipt"]["signature_scheme"], "hmac-sha256")
            self.assertNotIn(AUTHORITY_KEY, state_path.read_text(encoding="utf-8"))
            state["admission_binding"]["done_when"] = ["attacker-defined done"]
            state["admission_binding"]["done_when_sha256"] = (
                dispatcher.loop_runtime.canonical_json_sha256(
                    state["admission_binding"]["done_when"]
                )
            )
            state["state_hash"] = dispatcher.loop_runtime._state_digest(state)
            write_json(state_path, state)
            with self.assertRaisesRegex(ValueError, "admission authority signature mismatch"):
                dispatcher.loop_runtime.load_loop_state(state_path, artifact_root)

    def test_missing_host_authority_key_fails_closed_without_writing_state(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(
            os.environ, {"WUYONG_AUTONOMOUS_AUTHORITY_KEY": ""}
        ):
            artifact_root = Path(tmp) / "artifact"
            state_path = artifact_root / "loops" / "missing-key.json"
            result = dispatcher.initialize_from_wizard(
                base_decision=BASE_DECISION,
                intent=intent(),
                slice_contract=slice_contract(),
                loop_id="loop-missing-key",
                state_path=state_path,
                artifact_root=artifact_root,
            )
            self.assertEqual(result["status"], "not-admitted")
            self.assertIn(
                "host_authority_key",
                result["route_decision"]["automatic_loop_decision"]["missing_or_blocked"],
            )
            self.assertFalse(state_path.exists())

    def test_attempt_handoff_carries_hard_remaining_deadline_timeout(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            artifact_root = root / "artifact"
            state_path = artifact_root / "loops" / "deadline.json"
            contract = slice_contract()
            deadline = datetime.now(timezone.utc) + timedelta(seconds=45)
            contract["budget_envelope"]["deadline_utc"] = deadline.isoformat()
            dispatcher.initialize_from_wizard(
                base_decision=BASE_DECISION,
                intent=intent(),
                slice_contract=contract,
                loop_id="loop-deadline",
                state_path=state_path,
                artifact_root=artifact_root,
            )
            handoff = dispatcher.start_bound_attempt(
                state_path=state_path,
                artifact_root=artifact_root,
                attempt_id="attempt-deadline",
                idempotency_key="key-deadline",
                side_effect_class="idempotent",
                action_kind="bounded-source-edit",
                action_digest="a" * 64,
            )
        self.assertEqual(handoff["execution_deadline_utc"], deadline.isoformat())
        self.assertGreaterEqual(handoff["execution_timeout_seconds"], 1)
        self.assertLessEqual(handoff["execution_timeout_seconds"], 45)
        self.assertEqual(handoff["timeout_enforcement"], "host-must-cancel-before-deadline")

    def _prepare_candidate(
        self,
        root: Path,
        *,
        contract_payload: dict | None = None,
        usage: dict | None = None,
        result_updates: dict | None = None,
        expected_status: str = "verification_candidate",
    ) -> dict:
        root = root.resolve()
        artifact_root = root / "artifact"
        state_path = artifact_root / "loops" / "e2e.json"
        contract_path = root / "slice-contract.json"
        intent_path = root / "intent.json"
        base_path = root / "base-decision.json"
        effective_contract = copy.deepcopy(contract_payload or slice_contract())
        write_json(contract_path, effective_contract)
        write_json(intent_path, intent())

        run_cli(
            BRIDGE_PATH,
            "classify-route",
            "--slice-contract",
            contract_path,
            "--intent",
            intent_path,
            "--output",
            base_path,
        )
        initialized = json.loads(
            run_cli(
                MODULE_PATH,
                "initialize-from-wizard",
                "--base-decision",
                base_path,
                "--intent",
                intent_path,
                "--slice-contract",
                contract_path,
                "--loop-id",
                "loop-e2e",
                "--state-path",
                state_path,
                "--artifact-root",
                artifact_root,
            ).stdout
        )
        self.assertEqual(initialized["status"], "ready")
        self.assertEqual(initialized["route_decision"]["automatic_loop_decision"]["status"], "admitted")

        action_digest = hashlib.sha256(b"bounded edit work unit v1").hexdigest()
        started = json.loads(
            run_cli(
                MODULE_PATH,
                "start-attempt",
                "--state-path",
                state_path,
                "--artifact-root",
                artifact_root,
                "--attempt-id",
                "attempt-e2e-1",
                "--idempotency-key",
                "idem-e2e-1",
                "--side-effect-class",
                "idempotent",
                "--action-kind",
                "bounded-source-edit",
                "--action-digest",
                action_digest,
            ).stdout
        )

        diff_path = artifact_root / "attempts" / "attempt-e2e-1.diff"
        diff_path.parent.mkdir(parents=True, exist_ok=True)
        diff_path.write_text(
            "--- a/src/a.py\n+++ b/src/a.py\n@@\n-old\n+new\n"
            "--- a/test/test_a.py\n+++ b/test/test_a.py\n@@\n-old-test\n+new-test\n",
            encoding="utf-8",
        )
        attempt_result = {
            "attempt_id": started["attempt_id"],
            "action_hash": started["action_hash"],
            "attempt_outcome": "success",
            "outcome_certainty": "known",
            "oracle_status": "pass",
            "oracle_id": "oracle-e2e",
            "verifier_status": "pass",
            "verifier_id": "verifier-e2e",
            "failure_class": "",
            "change_set": ["src/a.py", "test/test_a.py"],
            "diff_artifact_path": str(diff_path),
            "diff_sha256": file_sha256(diff_path),
            "evidence_links": [],
        }
        attempt_result.update(result_updates or {})
        usage_values = usage or {
            "tokens_used": 10,
            "cost_microunits": 100,
            "tool_calls_used": 2,
        }
        usage_receipt = issue_usage(
            dispatcher.loop_runtime.load_loop_state(state_path, artifact_root),
            attempt_result,
            artifact_root,
            **usage_values,
        )
        attempt_result["usage_receipt_path"] = usage_receipt["receipt_path"]
        result_path = root / "attempt-result.json"
        write_json(result_path, attempt_result)
        recorded = json.loads(
            run_cli(
                MODULE_PATH,
                "record-result",
                "--state-path",
                state_path,
                "--artifact-root",
                artifact_root,
                "--result",
                result_path,
                expected_codes=(0, 2) if expected_status == "budget_exhausted" else (0,),
            ).stdout
        )
        self.assertEqual(recorded["status"], expected_status)
        self.assertFalse(recorded["completion_claim"])
        return {
            "artifact_root": artifact_root,
            "state_path": state_path,
            "initialized": initialized,
            "started": started,
            "recorded": recorded,
            "attempt_result": attempt_result,
            "diff_path": diff_path,
            "usage_receipt": usage_receipt,
            "contract": effective_contract,
        }

    def test_budget_exact_limit_is_allowed_but_plus_one_is_terminal(self):
        dimensions = (
            ("token_limit", "tokens_used", 10),
            ("cost_limit_microunits", "cost_microunits", 100),
            ("tool_call_limit", "tool_calls_used", 2),
        )
        for limit_field, usage_field, limit in dimensions:
            for delta, expected_status in (
                (0, "verification_candidate"),
                (1, "budget_exhausted"),
            ):
                with self.subTest(
                    limit_field=limit_field, delta=delta
                ), tempfile.TemporaryDirectory() as tmp:
                    contract = slice_contract()
                    contract["budget_envelope"][limit_field] = limit
                    usage = {
                        "tokens_used": 1,
                        "cost_microunits": 1,
                        "tool_calls_used": 1,
                    }
                    usage[usage_field] = limit + delta
                    prepared = self._prepare_candidate(
                        Path(tmp),
                        contract_payload=contract,
                        usage=usage,
                        expected_status=expected_status,
                    )
                    state = dispatcher.loop_runtime.load_loop_state(
                        prepared["state_path"], prepared["artifact_root"]
                    )
                    self.assertEqual(
                        state["usage_totals"][usage_field], limit + delta
                    )
                    self.assertEqual(state["status"], expected_status)

    def test_changed_file_and_actual_diff_byte_budgets_enforce_exact_and_plus_one(self):
        diff_text = (
            "--- a/src/a.py\n+++ b/src/a.py\n@@\n-old\n+new\n"
            "--- a/test/test_a.py\n+++ b/test/test_a.py\n@@\n-old-test\n+new-test\n"
        )
        diff_bytes = len(diff_text.replace("\n", os.linesep).encode("utf-8"))
        cases = (
            ("changed_file_limit", 2, "verification_candidate"),
            ("changed_file_limit", 1, "budget_exhausted"),
            ("diff_byte_limit", diff_bytes, "verification_candidate"),
            ("diff_byte_limit", diff_bytes - 1, "budget_exhausted"),
        )
        for field, limit, expected_status in cases:
            with self.subTest(field=field, limit=limit), tempfile.TemporaryDirectory() as tmp:
                contract = slice_contract()
                contract["budget_envelope"][field] = limit
                prepared = self._prepare_candidate(
                    Path(tmp),
                    contract_payload=contract,
                    expected_status=expected_status,
                )
                state = dispatcher.loop_runtime.load_loop_state(
                    prepared["state_path"], prepared["artifact_root"]
                )
                self.assertEqual(state["status"], expected_status)
                self.assertEqual(state["usage_totals"]["changed_files"], 2)
                self.assertEqual(state["usage_totals"]["diff_bytes"], diff_bytes)

    def test_exact_limit_failure_cannot_start_another_attempt(self):
        with tempfile.TemporaryDirectory() as tmp:
            contract = slice_contract()
            contract["budget_envelope"]["tool_call_limit"] = 1
            prepared = self._prepare_candidate(
                Path(tmp),
                contract_payload=contract,
                usage={"tokens_used": 1, "cost_microunits": 1, "tool_calls_used": 1},
                result_updates={
                    "attempt_outcome": "failed",
                    "oracle_status": "fail",
                    "verifier_status": "not_run",
                    "failure_class": "product-bug",
                },
                expected_status="budget_exhausted",
            )
            stopped = dispatcher.start_bound_attempt(
                state_path=prepared["state_path"],
                artifact_root=prepared["artifact_root"],
                attempt_id="attempt-e2e-2",
                idempotency_key="idem-e2e-2",
                side_effect_class="idempotent",
                action_kind="bounded-source-edit",
                action_digest="b" * 64,
            )
            self.assertEqual(stopped["status"], "budget_exhausted")
            self.assertEqual(stopped["execution_claim"], "not_executed")

    def test_resume_recomputes_cumulative_usage_and_rejects_unsigned_usage_tamper(self):
        with tempfile.TemporaryDirectory() as tmp:
            prepared = self._prepare_candidate(Path(tmp))
            state = json.loads(prepared["state_path"].read_text(encoding="utf-8"))
            state["usage_totals"]["tokens_used"] = 0
            state = dispatcher.loop_runtime.seal_runtime_state(
                state, transition_kind="host-test-cumulative-audit"
            )
            state["state_hash"] = dispatcher.loop_runtime._state_digest(state)
            write_json(prepared["state_path"], state)
            with self.assertRaisesRegex(ValueError, "cumulative usage totals mismatch"):
                dispatcher.loop_runtime.load_loop_state(
                    prepared["state_path"], prepared["artifact_root"]
                )

    def test_runtime_state_seal_rejects_deleted_attempt_history_and_reset_usage(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            artifact_root = root / "artifact"
            state_path = artifact_root / "loops" / "history.json"
            dispatcher.initialize_from_wizard(
                base_decision=BASE_DECISION,
                intent=intent(),
                slice_contract=slice_contract(),
                loop_id="loop-history",
                state_path=state_path,
                artifact_root=artifact_root,
            )
            for index in (1, 2):
                started = dispatcher.start_bound_attempt(
                    state_path=state_path,
                    artifact_root=artifact_root,
                    attempt_id=f"attempt-history-{index}",
                    idempotency_key=f"idem-history-{index}",
                    side_effect_class="idempotent",
                    action_kind="bounded-source-edit",
                    action_digest=hashlib.sha256(f"history-{index}".encode()).hexdigest(),
                )
                diff_path = artifact_root / "attempts" / f"history-{index}.diff"
                diff_path.parent.mkdir(parents=True, exist_ok=True)
                diff_path.write_text(
                    f"--- a/src/a.py\n+++ b/src/a.py\n@@\n-old\n+new-{index}\n",
                    encoding="utf-8",
                )
                attempt_result = {
                    "attempt_id": started["attempt_id"],
                    "action_hash": started["action_hash"],
                    "attempt_outcome": "failed",
                    "outcome_certainty": "known",
                    "oracle_status": "fail",
                    "oracle_id": "oracle-e2e",
                    "verifier_status": "not_run",
                    "verifier_id": "verifier-e2e",
                    "failure_class": "product-bug",
                    "error_code": f"history-{index}",
                    "change_set": ["src/a.py"],
                    "diff_artifact_path": str(diff_path),
                    "diff_sha256": file_sha256(diff_path),
                    "evidence_links": [],
                }
                usage = issue_usage(
                    dispatcher.loop_runtime.load_loop_state(state_path, artifact_root),
                    attempt_result,
                    artifact_root,
                    tokens_used=5,
                    cost_microunits=10,
                    tool_calls_used=1,
                )
                attempt_result["usage_receipt_path"] = usage["receipt_path"]
                dispatcher.record_bound_result(
                    state_path=state_path,
                    artifact_root=artifact_root,
                    attempt_result=attempt_result,
                )
            state = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertEqual(len(state["attempts"]), 2)
            self.assertEqual(state["usage_totals"]["tokens_used"], 10)
            self.assertEqual(
                [entry["generation"] for entry in state["transition_chain"]],
                list(range(1, len(state["transition_chain"]) + 1)),
            )
            self.assertEqual(state["runtime_state_seal"], state["transition_chain"][-1])
            state["attempts"] = []
            state["usage_totals"] = {
                "tokens_used": 0,
                "cost_microunits": 0,
                "tool_calls_used": 0,
                "changed_files": 0,
                "diff_bytes": 0,
            }
            state["status"] = "ready"
            state["state_hash"] = dispatcher.loop_runtime._state_digest(state)
            write_json(state_path, state)
            with self.assertRaisesRegex(ValueError, "runtime state authority seal mismatch"):
                dispatcher.loop_runtime.load_loop_state(state_path, artifact_root)

        with tempfile.TemporaryDirectory() as tmp:
            prepared = self._prepare_candidate(Path(tmp))
            usage_path = Path(prepared["usage_receipt"]["receipt_path"])
            usage_receipt = json.loads(usage_path.read_text(encoding="utf-8"))
            usage_receipt["tokens_used"] = 0
            write_json(usage_path, usage_receipt)
            with self.assertRaisesRegex(ValueError, "usage authority.*mismatch"):
                dispatcher.loop_runtime.load_loop_state(
                    prepared["state_path"], prepared["artifact_root"]
                )

    def test_runtime_state_seal_binds_pending_attempt_action_after_crash(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            artifact_root = root / "artifact"
            state_path = artifact_root / "loops" / "pending.json"
            dispatcher.initialize_from_wizard(
                base_decision=BASE_DECISION,
                intent=intent(),
                slice_contract=slice_contract(),
                loop_id="loop-pending",
                state_path=state_path,
                artifact_root=artifact_root,
            )
            dispatcher.start_bound_attempt(
                state_path=state_path,
                artifact_root=artifact_root,
                attempt_id="attempt-pending",
                idempotency_key="idem-pending",
                side_effect_class="idempotent",
                action_kind="bounded-source-edit",
                action_digest="a" * 64,
            )
            state = json.loads(state_path.read_text(encoding="utf-8"))
            state["attempts"][-1]["action_digest"] = "b" * 64
            state["attempts"][-1]["action_hash"] = "c" * 64
            state["state_hash"] = dispatcher.loop_runtime._state_digest(state)
            write_json(state_path, state)
            with self.assertRaisesRegex(ValueError, "runtime state authority seal mismatch"):
                dispatcher.loop_runtime.load_loop_state(state_path, artifact_root)

    def test_budgeted_record_requires_host_usage_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            artifact_root = Path(tmp) / "artifact"
            state_path = artifact_root / "loops" / "missing-usage.json"
            dispatcher.initialize_from_wizard(
                base_decision=BASE_DECISION,
                intent=intent(),
                slice_contract=slice_contract(),
                loop_id="loop-missing-usage",
                state_path=state_path,
                artifact_root=artifact_root,
            )
            started = dispatcher.start_bound_attempt(
                state_path=state_path,
                artifact_root=artifact_root,
                attempt_id="attempt-missing-usage",
                idempotency_key="idem-missing-usage",
                side_effect_class="idempotent",
                action_kind="bounded-source-edit",
                action_digest="d" * 64,
            )
            diff_path = artifact_root / "attempts" / "missing-usage.diff"
            diff_path.parent.mkdir(parents=True, exist_ok=True)
            diff_path.write_text("--- a/src/a.py\n+++ b/src/a.py\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "host usage receipt"):
                dispatcher.record_bound_result(
                    state_path=state_path,
                    artifact_root=artifact_root,
                    attempt_result={
                        "attempt_id": started["attempt_id"],
                        "action_hash": started["action_hash"],
                        "attempt_outcome": "success",
                        "outcome_certainty": "known",
                        "oracle_status": "pass",
                        "oracle_id": "oracle-e2e",
                        "verifier_status": "pass",
                        "verifier_id": "verifier-e2e",
                        "change_set": ["src/a.py"],
                        "diff_artifact_path": str(diff_path),
                        "diff_sha256": file_sha256(diff_path),
                        "evidence_links": [],
                    },
                )

    def _gate_input(self, root: Path, prepared: dict) -> tuple[Path, dict]:
        artifact_root = prepared["artifact_root"]
        test_evidence = artifact_root / "evidence" / "tests.txt"
        review_evidence = artifact_root / "evidence" / "review.txt"
        test_evidence.parent.mkdir(parents=True, exist_ok=True)
        test_evidence.write_text("2 tests passed\n", encoding="utf-8")
        review_evidence.write_text("independent verifier: pass\n", encoding="utf-8")
        contract_payload = slice_contract()
        evidence_paths = [test_evidence, review_evidence]
        evidence_requirements = contract_payload["evidence_required"]
        self.assertEqual(
            len(evidence_paths),
            len(evidence_requirements),
            "each gate evidence path must map to exactly one Slice Contract evidence requirement",
        )
        manifest_path = artifact_root / "evidence" / "manifest.json"
        write_json(
            manifest_path,
            {
                "schema_version": "1.0",
                "artifacts": [
                    {
                        "artifact_path": str(path),
                        "sha256": file_sha256(path),
                        "evidence_requirement": requirement,
                    }
                    for path, requirement in zip(evidence_paths, evidence_requirements)
                ],
            },
        )
        binding = prepared["initialized"]["admission_binding"]
        persisted = dispatcher.loop_runtime.load_loop_state(
            prepared["state_path"], prepared["artifact_root"]
        )
        signed_test_result = persisted["attempts"][-1]["result"]["test_result"]
        gate_input = {
            "loop_id": "loop-e2e",
            **binding,
            "attempt_id": prepared["started"]["attempt_id"],
            "action_hash": prepared["started"]["action_hash"],
            "attempt_result_sha256": prepared["recorded"]["attempt_result_sha256"],
            "change_set": prepared["attempt_result"]["change_set"],
            "diff_sha256": prepared["attempt_result"]["diff_sha256"],
            "evidence_manifest_path": str(manifest_path),
            "verification_command": binding["verification_command"],
            "done_when": contract_payload["done_when"],
            "evidence_required": contract_payload["evidence_required"],
            "test_oracle_contract": contract_payload["test_oracle_contract"],
            "verifier_contract": contract_payload["verifier_contract"],
            "acceptance_criteria": [
                {
                    "id": "criterion-1",
                    "criterion": contract_payload["done_when"][0],
                    "status": "pass",
                    "command_ids": ["verification-command"],
                    "evidence_ids": ["verification-command-output"],
                },
            ],
            "command_results": [
                {
                    "id": "verification-command",
                    "command": binding["verification_command"],
                    "returncode": signed_test_result["returncode"],
                    "output_checked": True,
                    "timed_out": signed_test_result["timed_out"],
                    "status": signed_test_result["status"],
                    "test_result_receipt_sha256": signed_test_result[
                        "receipt_file_sha256"
                    ],
                    "implementation_root": signed_test_result[
                        "implementation_root"
                    ],
                    "execution_cwd": signed_test_result["execution_cwd"],
                    "verification_executable_path": signed_test_result[
                        "verification_executable_path"
                    ],
                    "verification_executable_sha256": signed_test_result[
                        "verification_executable_sha256"
                    ],
                }
            ],
            "evidence": [
                {
                    "id": evidence_id,
                    "source_type": "command_output",
                    "command_id": "verification-command",
                    "reference": str(path.resolve()),
                    "sha256": file_sha256(path),
                }
                for evidence_id, path in zip(
                    ("verification-test-output", "independent-review-output"),
                    evidence_paths,
                )
            ],
            "changed_files": prepared["attempt_result"]["change_set"],
            "allowed_paths": contract_payload["allowed_files"],
        }

        gate_path = root / "gate-input.json"
        write_json(gate_path, gate_input)
        return gate_path, gate_input

    def _apply_gate(self, prepared: dict, gate_path: Path, expected_codes: tuple[int, ...] = (0,)) -> subprocess.CompletedProcess[str]:
        return run_cli(
            MODULE_PATH,
            "apply-verification-gate",
            "--state-path",
            prepared["state_path"],
            "--artifact-root",
            prepared["artifact_root"],
            "--gate-input",
            gate_path,
            expected_codes=expected_codes,
        )

    def test_dispatcher_cli_consumes_canonical_gate_and_persists_bound_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prepared = self._prepare_candidate(root)
            gate_path, gate_input = self._gate_input(root, prepared)
            binding = prepared["initialized"]["admission_binding"]
            contract_payload = slice_contract()
            for field in (
                "done_when",
                "evidence_required",
                "test_oracle_contract",
                "verifier_contract",
            ):
                self.assertEqual(binding[field], contract_payload[field])
                self.assertEqual(
                    binding[f"{field}_sha256"],
                    dispatcher.loop_runtime.canonical_json_sha256(contract_payload[field]),
                )
            self.assertEqual(
                binding["verification_command"][1:], ["-c", "print('2 tests passed')"]
            )
            self.assertTrue(Path(binding["verification_command"][0]).is_absolute())
            self.assertEqual(
                binding["verification_command_sha256"],
                dispatcher.loop_runtime.canonical_json_sha256(
                    binding["verification_command"]
                ),
            )

            canonical = json.loads(
                run_cli(
                    VERIFICATION_GATE_PATH,
                    "--payload-json",
                    json.dumps(gate_input, ensure_ascii=False, separators=(",", ":")),
                ).stdout
            )
            self.assertEqual(canonical["completion_decision"], "unverified")
            self.assertTrue(canonical["acceptance_matrix"])
            self.assertTrue(
                all(item["status"] == "unverified" for item in canonical["acceptance_matrix"])
            )

            completed = json.loads(self._apply_gate(prepared, gate_path).stdout)
            self.assertEqual(completed["status"], "verified_done")
            self.assertTrue(completed["completion_claim"])
            receipt_ref = completed["verification_receipt"]
            receipt_path = Path(receipt_ref["receipt_path"])
            self.assertTrue(receipt_path.is_relative_to(prepared["artifact_root"]))
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            for field in (
                "receipt_id",
                "loop_id",
                "slice_id",
                "slice_contract_hash",
                "policy_decision_id",
                "attempt_id",
                "action_hash",
                "attempt_result_sha256",
                "change_set",
                "diff_sha256",
                "oracle_id",
                "verifier_id",
                "implementation_root",
                "execution_cwd",
                "verification_executable_path",
                "verification_executable_sha256",
                "gate_input_sha256",
                "acceptance_matrix_sha256",
                "evidence_manifest_sha256",
                "verification_gate_engine_sha256",
                "receipt_path",
                "gate_input",
                "gate_output",
            ):
                self.assertIn(field, receipt)
            self.assertRegex(receipt["receipt_id"], r"^vr-[0-9a-f]{32}$")
            self.assertEqual(receipt_ref["receipt_id"], receipt["receipt_id"])
            self.assertEqual(receipt_ref["receipt_sha256"], receipt["receipt_sha256"])
            self.assertEqual(receipt["receipt_sha256"], dispatcher.loop_runtime.receipt_sha256(receipt))

            with self.assertRaisesRegex(
                ValueError, "trusted host capability unavailable.*rerun verification"
            ):
                dispatcher.loop_runtime.load_loop_state(
                    prepared["state_path"], prepared["artifact_root"]
                )
            completed_state = json.loads(
                Path(prepared["state_path"]).read_text(encoding="utf-8")
            )
            for artifact in prepared["artifact_root"].rglob("*"):
                if artifact.is_file():
                    self.assertNotIn(
                        AUTHORITY_KEY,
                        artifact.read_text(encoding="utf-8", errors="ignore"),
                    )
                    self.assertNotIn(
                        runner_fixture.PRIVATE_KEY,
                        artifact.read_text(encoding="utf-8", errors="ignore"),
                    )

            self.assertEqual(
                dispatcher.loop_runtime.validate_loop_state(completed_state, STATE_SCHEMA_PATH),
                [],
            )
            self.assertEqual(
                completed_state["verification_gate"]["receipt_id"], receipt["receipt_id"]
            )

            receipt["gate_output"]["acceptance_matrix"][0]["status"] = "unverified"
            write_json(receipt_path, receipt)
            with self.assertRaisesRegex(ValueError, "verification receipt hash mismatch"):
                dispatcher.loop_runtime.load_loop_state(prepared["state_path"], prepared["artifact_root"])

    def test_argv_verification_command_is_one_gate_command_not_one_per_token(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prepared = self._prepare_candidate(root)
            gate_path, gate_input = self._gate_input(root, prepared)
            self.assertEqual(
                gate_input["command_results"],
                [
                    {
                        "id": "verification-command",
                        "command": gate_input["command_results"][0]["command"],
                        "returncode": 0,
                        "output_checked": True,

                        "timed_out": False,
                        "status": "pass",
                        "test_result_receipt_sha256": gate_input["command_results"][0][
                            "test_result_receipt_sha256"
                        ],
                        "implementation_root": gate_input["command_results"][0][
                            "implementation_root"
                        ],
                        "execution_cwd": gate_input["command_results"][0][
                            "execution_cwd"
                        ],
                        "verification_executable_path": gate_input[
                            "command_results"
                        ][0]["verification_executable_path"],
                        "verification_executable_sha256": gate_input[
                            "command_results"
                        ][0]["verification_executable_sha256"],
                    }
                ],
            )
            completed = json.loads(self._apply_gate(prepared, gate_path).stdout)
            self.assertEqual(completed["status"], "verified_done")

    def test_gate_input_cannot_weaken_admitted_acceptance_contract(self):
        mutations = {
            "criteria": lambda payload: payload.update(
                acceptance_criteria=[
                    {
                        "id": "criterion-1",
                        "criterion": "some test passes",
                        "status": "pass",
                        "command_ids": ["verification-command"],
                        "evidence_ids": ["verification-command-output"],
                    }
                ]
            ),
            "command": lambda payload: payload.update(
                command_results=[{"command": "py -3 harmless.py", "returncode": 0}]
            ),
            "signed-returncode": lambda payload: payload["command_results"][0].update(
                returncode=1
            ),
            "signed-timeout": lambda payload: payload["command_results"][0].update(
                timed_out=True
            ),
            "implementation-root": lambda payload: payload.update(
                implementation_root="C:/caller-controlled-root"
            ),
            "signed-implementation-root": lambda payload: payload[
                "command_results"
            ][0].update(implementation_root="C:/caller-controlled-root"),
            "evidence": lambda payload: payload.update(evidence_required=["some artifact"]),
            "oracle": lambda payload: payload.update(
                test_oracle_contract={"status": "pass", "oracle_id": "oracle-weakened"}
            ),
            "verifier": lambda payload: payload.update(
                verifier_contract={"status": "pass", "verifier_id": "verifier-weakened"}
            ),
        }
        for attack, mutate in mutations.items():
            with self.subTest(attack=attack), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                prepared = self._prepare_candidate(root)
                gate_path, gate_input = self._gate_input(root, prepared)
                weakened = copy.deepcopy(gate_input)
                mutate(weakened)
                write_json(gate_path, weakened)
                failed = self._apply_gate(prepared, gate_path, expected_codes=(1,))
                self.assertTrue(
                    "acceptance contract" in failed.stderr
                    or "signed test receipt" in failed.stderr
                    or "Verification Gate input" in failed.stderr,
                    failed.stderr,
                )

    def test_resume_reexecutes_canonical_gate_after_attacker_rehashes_receipt_and_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prepared = self._prepare_candidate(root)
            gate_path, _ = self._gate_input(root, prepared)
            completed = json.loads(self._apply_gate(prepared, gate_path).stdout)
            receipt_path = Path(completed["verification_receipt"]["receipt_path"])
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            receipt["gate_output"]["acceptance_matrix"][0]["status"] = "unverified"
            receipt["gate_output_sha256"] = dispatcher.loop_runtime.canonical_json_sha256(
                receipt["gate_output"]
            )
            receipt["acceptance_matrix_sha256"] = dispatcher.loop_runtime.canonical_json_sha256(
                receipt["gate_output"]["acceptance_matrix"]
            )
            receipt["receipt_id"] = dispatcher.loop_runtime.verification_receipt_id(receipt)
            receipt["receipt_sha256"] = dispatcher.loop_runtime.receipt_sha256(receipt)
            write_json(receipt_path, receipt)

            state = json.loads(prepared["state_path"].read_text(encoding="utf-8"))
            state["verification_gate"]["gate_output"] = copy.deepcopy(receipt["gate_output"])
            state["verification_gate"]["acceptance_matrix_sha256"] = receipt[
                "acceptance_matrix_sha256"
            ]
            state["verification_gate"]["receipt_id"] = receipt["receipt_id"]
            state["verification_gate"]["receipt_sha256"] = receipt["receipt_sha256"]
            state = dispatcher.loop_runtime.seal_runtime_state(
                state, transition_kind="host-test-gate-audit"
            )
            state["state_hash"] = dispatcher.loop_runtime._state_digest(state)
            write_json(prepared["state_path"], state)

            with self.assertRaisesRegex(ValueError, "canonical Verification Gate output mismatch"):
                dispatcher.loop_runtime.load_loop_state(
                    prepared["state_path"], prepared["artifact_root"]
                )

    def test_rehashing_binding_gate_receipt_and_state_cannot_bypass_admission_hmac(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prepared = self._prepare_candidate(root)
            gate_path, _ = self._gate_input(root, prepared)
            completed = json.loads(self._apply_gate(prepared, gate_path).stdout)
            receipt_path = Path(completed["verification_receipt"]["receipt_path"])
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            receipt["gate_input"]["done_when"] = ["attacker-defined completion"]
            receipt["gate_input"]["acceptance_criteria"] = [
                {
                    "id": "criterion-1",
                    "criterion": "attacker-defined completion",
                    "status": "pass",
                    "command_ids": ["verification-command"],
                    "evidence_ids": ["verification-command-output"],
                }
            ]
            receipt["gate_input_sha256"] = dispatcher.loop_runtime.canonical_json_sha256(
                receipt["gate_input"]
            )
            receipt["gate_output_sha256"] = dispatcher.loop_runtime.canonical_json_sha256(
                receipt["gate_output"]
            )
            receipt["acceptance_matrix_sha256"] = (
                dispatcher.loop_runtime.canonical_json_sha256(
                    receipt["gate_output"]["acceptance_matrix"]
                )
            )
            receipt["receipt_id"] = dispatcher.loop_runtime.verification_receipt_id(receipt)
            receipt["receipt_sha256"] = dispatcher.loop_runtime.receipt_sha256(receipt)
            write_json(receipt_path, receipt)

            state = json.loads(prepared["state_path"].read_text(encoding="utf-8"))
            state["admission_binding"]["done_when"] = ["attacker-defined completion"]
            state["admission_binding"]["done_when_sha256"] = (
                dispatcher.loop_runtime.canonical_json_sha256(
                    state["admission_binding"]["done_when"]
                )
            )
            state["verification_gate"]["receipt_id"] = receipt["receipt_id"]
            state["verification_gate"]["receipt_sha256"] = receipt["receipt_sha256"]
            state["verification_gate"]["gate_input_sha256"] = receipt[
                "gate_input_sha256"
            ]
            state["state_hash"] = dispatcher.loop_runtime._state_digest(state)
            write_json(prepared["state_path"], state)
            with self.assertRaisesRegex(ValueError, "admission authority signature mismatch"):
                dispatcher.loop_runtime.load_loop_state(
                    prepared["state_path"], prepared["artifact_root"]
                )

    def test_free_verified_decision_is_removed_from_dispatcher_cli(self):
        help_text = run_cli(MODULE_PATH, "apply-verification-gate", "--help").stdout
        self.assertIn("--gate-input", help_text)
        self.assertNotIn("--decision", help_text)

    def test_stale_attempt_action_and_diff_are_rejected_before_gate_closeout(self):
        for field, stale_value in (
            ("attempt_id", "attempt-stale"),
            ("action_hash", "0" * 64),
            ("diff_sha256", "f" * 64),
        ):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                prepared = self._prepare_candidate(root)
                gate_path, gate_input = self._gate_input(root, prepared)
                gate_input[field] = stale_value
                write_json(gate_path, gate_input)
                failed = self._apply_gate(prepared, gate_path, expected_codes=(1,))
                self.assertIn("mismatch", failed.stderr)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prepared = self._prepare_candidate(root)
            gate_path, _ = self._gate_input(root, prepared)
            prepared["diff_path"].write_text("tampered after attempt record\n", encoding="utf-8")
            failed = self._apply_gate(prepared, gate_path, expected_codes=(1,))
            self.assertIn("diff_sha256 mismatch", failed.stderr)

    def test_live_runner_replaces_empty_caller_evidence_but_rejects_blocked_or_fake(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prepared = self._prepare_candidate(root)
            gate_path, gate_input = self._gate_input(root, prepared)
            gate_input["acceptance_criteria"][0]["status"] = "blocked"
            write_json(gate_path, gate_input)
            blocked = json.loads(self._apply_gate(prepared, gate_path, expected_codes=(2,)).stdout)
            self.assertEqual(blocked["status"], "blocked")
            self.assertFalse(blocked["completion_claim"])

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prepared = self._prepare_candidate(root)
            gate_path, gate_input = self._gate_input(root, prepared)
            gate_input["evidence"] = []
            write_json(gate_path, gate_input)
            rerun = json.loads(self._apply_gate(prepared, gate_path).stdout)
            self.assertEqual(rerun["status"], "verified_done")
            self.assertTrue(rerun["completion_claim"])

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prepared = self._prepare_candidate(root)
            gate_path, gate_input = self._gate_input(root, prepared)
            gate_input["evidence"] = [str(prepared["artifact_root"] / "evidence" / "missing.txt")]
            write_json(gate_path, gate_input)
            fake = self._apply_gate(prepared, gate_path, expected_codes=(1,))
            self.assertIn("evidence", fake.stderr)

    def test_result_binding_tamper_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            artifact_root = Path(tmp) / "artifact"
            state_path = artifact_root / "loops" / "tamper.json"
            dispatcher.initialize_from_wizard(
                base_decision=BASE_DECISION,
                intent=intent(),
                slice_contract=slice_contract(),
                loop_id="loop-tamper",
                state_path=state_path,
                artifact_root=artifact_root,
            )
            dispatcher.start_bound_attempt(
                state_path=state_path,
                artifact_root=artifact_root,
                attempt_id="attempt-1",
                idempotency_key="idem-1",
                side_effect_class="idempotent",
                action_kind="bounded-source-edit",
                action_digest="a" * 64,
            )
            with self.assertRaisesRegex(ValueError, "action_hash mismatch"):
                dispatcher.record_bound_result(
                    state_path=state_path,
                    artifact_root=artifact_root,
                    attempt_result={"attempt_id": "attempt-1", "action_hash": "0" * 64},
                )

    def test_blocked_wizard_admission_writes_no_loop_state(self):
        blocked = slice_contract()
        blocked["policy_decision"] = {"decision": "block", "decision_id": "policy-blocked"}
        with tempfile.TemporaryDirectory() as tmp:
            artifact_root = Path(tmp) / "artifact"
            state_path = artifact_root / "loops" / "blocked.json"
            result = dispatcher.initialize_from_wizard(
                base_decision={"workflow_control_decision": "blocked"},
                intent=intent(),
                slice_contract=blocked,
                loop_id="loop-blocked",
                state_path=state_path,
                artifact_root=artifact_root,
            )
            self.assertEqual(result["status"], "blocked")
            self.assertFalse(result["state_written"])
            self.assertFalse(state_path.exists())


if __name__ == "__main__":
    unittest.main()
