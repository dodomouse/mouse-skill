#!/usr/bin/env python3
"""Contracts for foreground host-mediated autonomous bounded loop v2."""

from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from unittest import mock
from datetime import datetime, timedelta, timezone
from pathlib import Path
from jsonschema import Draft202012Validator


ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "wuyong-workflow-runtime" / "scripts" / "autonomous_loop.py"
BRIDGE_MODULE_PATH = (
    ROOT / "wuyong-workflow-runtime" / "scripts" / "autonomous_workflow_bridge.py"
)
RUNNER_MODULE_PATH = ROOT / "wuyong-workflow-runtime" / "scripts" / "autonomous_host_runner.py"
SCHEMA_PATH = ROOT / "wuyong-workflow-runtime" / "templates" / "autonomous-loop-state.schema.json"


def load_module():
    spec = importlib.util.spec_from_file_location("wuyong_autonomous_loop", MODULE_PATH)
    if spec is None or spec.loader is None:
        raise AssertionError(f"cannot import {MODULE_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


loop = load_module()
bridge_spec = importlib.util.spec_from_file_location(
    "wuyong_autonomous_bridge_loop_test", BRIDGE_MODULE_PATH
)
if bridge_spec is None or bridge_spec.loader is None:
    raise AssertionError(f"cannot import {BRIDGE_MODULE_PATH}")
bridge = importlib.util.module_from_spec(bridge_spec)
sys.modules[bridge_spec.name] = bridge
bridge_spec.loader.exec_module(bridge)
runner_spec = importlib.util.spec_from_file_location(
    "wuyong_autonomous_host_runner_loop_test", RUNNER_MODULE_PATH
)
if runner_spec is None or runner_spec.loader is None:
    raise AssertionError(f"cannot import {RUNNER_MODULE_PATH}")
runner = importlib.util.module_from_spec(runner_spec)
sys.modules[runner_spec.name] = runner
runner_spec.loader.exec_module(runner)
AUTHORITY_KEY = "test-only-autonomous-authority-key-32-bytes"
os.environ["WUYONG_AUTONOMOUS_AUTHORITY_KEY"] = AUTHORITY_KEY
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
os.environ["WUYONG_RUNNER_TELEMETRY_PUBLIC_KEY"] = RUNNER_PUBLIC_KEY
os.environ.pop("WUYONG_RUNNER_TELEMETRY_AUTHORITY_KEY", None)


def explicit_budget_envelope() -> dict:
    return {
        "budget_origin": "user_explicit",
        "budget_semantics": "hard_stop",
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
    }


def runnable_slice() -> dict:
    return {
        "admission_id": "admission-1",
        "primary_goal": "deliver final goal",
        "primary_output": "working change",
        "allowed_reads": ["src/**", "test/**"],
        "allowed_writes": ["src/**", "test/**"],
        "allowed_files": ["src/a.py", "test/test_a.py"],
        "no_touch": [".git/**"],
        "max_change_budget": 10,
        "implementation_root": str(ROOT.resolve()),
        "execution_cwd": str(ROOT.resolve()),
        "verification_command": [str(Path(sys.executable).resolve()), "-m", "unittest"],
        "done_when": ["oracle passes", "independent verifier passes"],
        "stop_when": ["circuit opens", "budget exhausted"],
        "evidence_required": ["test output"],
        "policy_decision": {
            "decision": "allow",
            "decision_id": "policy-1",
            "allowed_actions": ["execute-work-unit", "bounded-recovery"],
        },
        "verifier_contract": {"status": "pass", "verifier_id": "verifier-1"},
        "test_oracle_contract": {"status": "pass", "oracle_id": "oracle-1"},
        "budget_envelope": loop.materialize_budget_envelope(None),
    }


def executable_intent(**updates) -> dict:
    value = {
        "task_kind": "small-task",
        "task_type": "execution",
        "final_goal_provided": True,
        "autonomous_execution_requested": True,
        "independent_verifier_available": True,
        "loop_policy": "auto",
    }
    value.update(updates)
    return value


def trusted_authority(admission_contract: dict):
    return loop._mint_managed_admission_authority(
        admission_contract,
        wizard_decision_sha256="a" * 64,
        policy_request_sha256="b" * 64,
        policy_authorization_instruction_sha256="c" * 64,
    )


def trusted_admit(task_intent: dict, admission_contract: dict) -> dict:
    return loop.admit_autonomous_loop(
        task_intent,
        admission_contract,
        managed_authority=trusted_authority(admission_contract),
    )


def trusted_bridge_enrich(task_intent: dict, admission_contract: dict) -> dict:
    effective_intent = dict(task_intent)
    effective_intent["workflow_state_present"] = True
    effective_intent["route_modifier"] = "bounded-recovery"
    base_bridge = bridge._load_module(
        "wuyong_bridge_loop_test_wizard", bridge.BASE_BRIDGE_PATH
    )
    canonical_decision = base_bridge.workflow_control_decision(
        admission_contract, effective_intent
    )
    base = {
        "workflow_control_decision": canonical_decision,
        "work_units": [{"resource_class": "verification"}],
    }
    policy = bridge._policy_engine_module()
    authorization = policy.AuthorizationContext(
        authorized_actions=frozenset({"context_write"}),
        authorization_source="explicit_current_user_request",
        instruction_sha256="d" * 64,
    )
    bridge.register_trusted_recovery_admission(
        base, effective_intent, admission_contract, authorization
    )
    return bridge.enrich_route_decision(
        base, effective_intent, admission_contract
    )


def failed_result(fingerprint="same-bug", progress_delta=None, **updates) -> dict:
    value = {
        "attempt_outcome": "failed",
        "outcome_certainty": "known",
        "oracle_status": "fail",
        "verifier_status": "not_run",
        "failure_class": "product-bug",
        "error_code": fingerprint,
        "oracle_id": "oracle-1",
        "verifier_id": "verifier-1",
        "diff_hash": "d" * 64,
        "progress_delta": progress_delta or {},
        "progress_verified": bool(progress_delta),
        "evidence_links": ["artifact://failure"],
    }
    value.update(updates)
    return value


def bind_state(state: dict, *, behavior_write: bool = False) -> dict:
    admission_contract = runnable_slice()
    if not behavior_write:
        admission_contract["allowed_writes"] = []
        admission_contract["allowed_files"] = []
    state["admission_binding"] = loop.build_managed_admission_binding(
        admission_contract, trusted_authority(admission_contract)
    )
    return loop.attach_admission_authority(state)


def bind_budget(
    state: dict,
    *,
    behavior_write: bool = False,
    budget_updates: dict[str, object] | None = None,
) -> dict:
    state = bind_state(state, behavior_write=behavior_write)
    envelope = explicit_budget_envelope()
    envelope.update(budget_updates or {})
    if (
        envelope.get("budget_origin") == "host_safety_default"
        and "budget_binding_time_utc" in (budget_updates or {})
        and "deadline_utc" not in (budget_updates or {})
    ):
        binding_time = datetime.fromisoformat(
            str(envelope["budget_binding_time_utc"])
        )
        envelope["deadline_utc"] = (
            binding_time
            + timedelta(seconds=loop.HOST_SAFETY_DEFAULT_WINDOW_SECONDS)
        ).isoformat()
    state["admission_binding"]["budget_envelope"] = envelope
    state["admission_binding"]["budget_envelope_sha256"] = loop.canonical_json_sha256(
        envelope
    )
    return loop.attach_admission_authority(state)


def new_bound_state(loop_id: str, goal: str, policy: dict) -> dict:
    return bind_state(loop.new_loop_state(loop_id, goal, policy))


def write_progress_receipt(artifact_root: Path, state: dict, index: int) -> Path:
    attempt = state["attempts"][-1]
    before_artifact = artifact_root / "progress" / f"attempt-{index}.before.txt"
    progress_artifact = artifact_root / "progress" / f"attempt-{index}.txt"
    progress_artifact.parent.mkdir(parents=True, exist_ok=True)
    before_artifact.write_text(f"state before progress {index}\n", encoding="utf-8")
    progress_artifact.write_text(f"verified progress {index}\n", encoding="utf-8")
    before_digest = hashlib.sha256(before_artifact.read_bytes()).hexdigest()
    after_digest = hashlib.sha256(progress_artifact.read_bytes()).hexdigest()
    receipt_path = artifact_root / "progress" / f"attempt-{index}.receipt.json"
    receipt = {
        "schema_version": "1.0",
        "attempt_id": attempt["attempt_id"],
        "action_hash": attempt["action_hash"],
        "verifier_id": "verifier-1",
        "artifact_path": str(progress_artifact),
        "artifact_sha256": after_digest,
        "before_artifact_path": str(before_artifact),
        "after_artifact_path": str(progress_artifact),
        "before_digest": before_digest,
        "after_digest": after_digest,
    }
    receipt["receipt_sha256"] = loop.receipt_sha256(receipt)
    receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
    return receipt_path


def write_test_result(
    artifact_root: Path,
    state: dict,
    name: str,
    *,
    failed_count: int,
    passed_count: int,
    timed_out: bool = False,
) -> dict:
    artifact_root = artifact_root.resolve()
    if (failed_count, passed_count) not in {(1, 0), (0, 1)}:
        raise AssertionError("runner fixture uses mechanical command-exit counts only")
    attempt = state["attempts"][-1]
    binding = state["admission_binding"]
    deadline = binding["budget_envelope"]["deadline_utc"]
    raw_path = artifact_root / "tests" / f"{name}.txt"
    receipt_path = artifact_root / "tests" / f"{name}.receipt.json"
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    raw_path.write_text(
        "trusted runner fixture: pass\n" if failed_count == 0 else "trusted runner fixture: fail\n",
        encoding="utf-8",
    )
    now = datetime.now(timezone.utc).isoformat()
    returncode = 0 if failed_count == 0 else 1
    status = "timeout" if timed_out else ("pass" if returncode == 0 else "fail")
    receipt = {
        "schema_version": "1.0",
        "signature_scheme": loop.RUNNER_SIGNATURE_SCHEME,
        "authority_key_id": hashlib.sha256(RUNNER_PUBLIC_KEY.encode("ascii")).hexdigest()[:24],
        "admission_authority_signature": state["admission_receipt"]["authority_signature"],
        "producer": "wuyong-autonomous-host-runner",
        "producer_engine_sha256": loop.file_sha256(loop.RUNNER_PRODUCER_PATH),
        "loop_id": state["loop_id"],
        "attempt_id": attempt["attempt_id"],
        "action_hash": attempt["action_hash"],
        "oracle_id": binding["oracle_id"],
        "verification_command_sha256": loop.canonical_json_sha256(
            binding["verification_command"]
        ),
        "command_argv_sha256": loop.canonical_json_sha256(
            loop._verification_argv(binding["verification_command"])
        ),
        "implementation_root": binding["implementation_root"],
        "execution_cwd": binding["execution_cwd"],
        "verification_executable_path": binding["verification_executable_path"],
        "verification_executable_sha256": binding[
            "verification_executable_sha256"
        ],
        "command_started_at": now,
        "cancellation_requested_at": now if timed_out else "",
        "process_terminated_at": now,
        "command_finished_at": now,
        "evidence_completed_at": now,
        "execution_deadline_utc": deadline,
        "execution_timeout_seconds": 1.0,
        "deadline_overrun": False,
        "timed_out": timed_out,
        "returncode": returncode,
        "status": status,
        "raw_output_artifact_path": str(raw_path),
        "raw_output_artifact_sha256": loop.file_sha256(raw_path),
        "raw_output_bytes": raw_path.stat().st_size,
        "raw_output_total_bytes": raw_path.stat().st_size,
        "raw_output_truncated": False,
        "raw_output_limit_bytes": loop.HARD_MAX_RAW_OUTPUT_BYTES,
        "receipt_type": "autonomous-test-result",
        "count_semantics": "command-exit-status",
        "failed_count": failed_count,
        "passed_count": passed_count,
    }
    receipt["authority_signature"] = runner._signature(
        receipt, RUNNER_PRIVATE_KEY
    )
    receipt_path.write_text(json.dumps(receipt, sort_keys=True), encoding="utf-8")
    return {
        "receipt_path": str(receipt_path),
        "receipt_file_sha256": loop.file_sha256(receipt_path),
        **receipt,
    }


def write_usage_receipt(
    artifact_root: Path,
    state: dict,
    attempt_result: dict,
    *,
    tokens_used: int,
    cost_microunits: int,
    tool_calls_used: int,
) -> dict:
    attempt = state["attempts"][-1]
    test_path = str(attempt_result.get("test_result_receipt_path") or "")
    if test_path:
        test_result = loop.validate_test_result_receipt(
            state, attempt, test_path, artifact_root
        )
    else:
        test_result = write_test_result(
            artifact_root,
            state,
            f"{attempt['attempt_id']}-usage",
            failed_count=1,
            passed_count=0,
        )
    normalized = loop.validate_attempt_artifacts(state, attempt_result, artifact_root)
    binding = state["admission_binding"]
    change_set = list(normalized.get("change_set") or [])
    if binding.get("behavior_write") is True:
        diff_path = Path(normalized["diff_artifact_path"])
        diff_artifact_path = str(diff_path)
        diff_sha256 = loop.file_sha256(diff_path)
        diff_bytes = diff_path.stat().st_size
    else:
        diff_artifact_path = ""
        diff_sha256 = ""
        diff_bytes = 0
    telemetry_path = artifact_root / "telemetry" / f"{attempt['attempt_id']}.json"
    telemetry_path.parent.mkdir(parents=True, exist_ok=True)
    telemetry = {
        "schema_version": "1.0",
        "signature_scheme": loop.RUNNER_SIGNATURE_SCHEME,
        "authority_key_id": hashlib.sha256(RUNNER_PUBLIC_KEY.encode("ascii")).hexdigest()[:24],
        "admission_authority_signature": state["admission_receipt"]["authority_signature"],
        "producer": "wuyong-autonomous-host-runner",
        "producer_engine_sha256": loop.file_sha256(loop.RUNNER_PRODUCER_PATH),
        "loop_id": state["loop_id"],
        "attempt_id": attempt["attempt_id"],
        "action_hash": attempt["action_hash"],
        "oracle_id": binding["oracle_id"],
        "verification_command_sha256": loop.canonical_json_sha256(
            binding["verification_command"]
        ),
        "command_argv_sha256": loop.canonical_json_sha256(
            loop._verification_argv(binding["verification_command"])
        ),
        "implementation_root": binding["implementation_root"],
        "execution_cwd": binding["execution_cwd"],
        "verification_executable_path": binding["verification_executable_path"],
        "verification_executable_sha256": binding[
            "verification_executable_sha256"
        ],
        "command_started_at": test_result["command_started_at"],
        "cancellation_requested_at": test_result["cancellation_requested_at"],
        "process_terminated_at": test_result["process_terminated_at"],
        "command_finished_at": test_result["command_finished_at"],
        "evidence_completed_at": test_result["evidence_completed_at"],
        "execution_deadline_utc": binding["budget_envelope"]["deadline_utc"],
        "execution_timeout_seconds": test_result["execution_timeout_seconds"],
        "deadline_overrun": test_result["deadline_overrun"],
        "timed_out": test_result["timed_out"],
        "returncode": test_result["returncode"],
        "status": test_result["status"],
        "raw_output_artifact_path": test_result["raw_output_artifact_path"],
        "raw_output_artifact_sha256": test_result["raw_output_artifact_sha256"],
        "raw_output_bytes": test_result["raw_output_bytes"],
        "raw_output_total_bytes": test_result["raw_output_total_bytes"],
        "raw_output_truncated": test_result["raw_output_truncated"],
        "raw_output_limit_bytes": test_result["raw_output_limit_bytes"],
        "receipt_type": "autonomous-runner-usage-telemetry",
        "telemetry_source": "wuyong-autonomous-host-runner",
        "test_result_receipt_path": test_result["receipt_path"],
        "test_result_receipt_sha256": test_result["receipt_file_sha256"],
        "test_result_authority_signature": test_result["authority_signature"],
        "tokens_measurement_status": "available",
        "tokens_used": tokens_used,
        "tokens_measurement_reason": "trusted provider fixture counter",
        "cost_measurement_status": "available",
        "cost_microunits": cost_microunits,
        "cost_measurement_reason": "trusted provider fixture counter",
        "tool_calls_measurement_status": "available",
        "tool_calls_used": tool_calls_used,
        "tool_calls_measurement_reason": "trusted provider fixture counter",
        "changed_files": change_set,
        "changed_file_count": len(change_set),
        "diff_artifact_path": diff_artifact_path,
        "diff_sha256": diff_sha256,
        "diff_bytes": diff_bytes,
    }
    telemetry["authority_signature"] = runner._signature(
        telemetry, RUNNER_PRIVATE_KEY
    )
    telemetry_path.write_text(json.dumps(telemetry, sort_keys=True), encoding="utf-8")
    return loop.issue_usage_receipt(
        state,
        attempt_result,
        artifact_root,
        runner_telemetry_artifact_path=telemetry_path,
        tokens_used=tokens_used,
        cost_microunits=cost_microunits,
        tool_calls_used=tool_calls_used,
    )


def record_with_usage(state: dict, attempt_result: dict) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        artifact_root = Path(tmp) / "artifact"
        result = copy.deepcopy(attempt_result)
        attempt = state["attempts"][-1]
        result.setdefault("attempt_id", attempt["attempt_id"])
        result.setdefault("action_hash", attempt["action_hash"])
        result.setdefault("oracle_id", state["admission_binding"]["oracle_id"])
        result.setdefault("verifier_id", state["admission_binding"]["verifier_id"])
        passed = result.get("oracle_status") == "pass"
        test_result = write_test_result(
            artifact_root,
            state,
            f"{attempt['attempt_id']}-generic",
            failed_count=0 if passed else 1,
            passed_count=1 if passed else 0,
            timed_out=result.get("outcome_certainty") == "unknown",
        )
        result["test_result_receipt_path"] = test_result["receipt_path"]
        usage = write_usage_receipt(
            artifact_root,
            state,
            result,
            tokens_used=0,
            cost_microunits=0,
            tool_calls_used=0,
        )
        result["usage_receipt_path"] = usage["receipt_path"]
        return loop.record_attempt_result(
            state, result, artifact_root=artifact_root
        )


class AutonomousLoopRuntimeTests(unittest.TestCase):
    def _start_budgeted_attempt(
        self,
        artifact_root: Path,
        *,
        loop_id: str,
        budget_updates: dict[str, int] | None = None,
        behavior_write: bool = False,
        attempt_number: int = 1,
        state: dict | None = None,
    ) -> dict:
        if state is None:
            state = bind_budget(
                loop.new_loop_state(
                    loop_id,
                    "goal",
                    loop.build_loop_policy(
                        executable_intent(no_progress_limit=5, same_failure_limit=5)
                    ),
                ),
                behavior_write=behavior_write,
                budget_updates=budget_updates,
            )
        return loop.start_attempt(
            state,
            attempt_id=f"{loop_id}-attempt-{attempt_number}",
            idempotency_key=f"{loop_id}-key-{attempt_number}",
            side_effect_class="idempotent",
            action_kind="bounded-source-edit",
            action_digest=hashlib.sha256(
                f"{loop_id}-action-{attempt_number}".encode("utf-8")
            ).hexdigest(),
        )

    def _signed_attempt_result(
        self,
        state: dict,
        artifact_root: Path,
        *,
        passed: bool,
        usage: dict[str, int],
        behavior_write: bool = False,
        diff_text: str = "--- a/src/a.py\n+++ b/src/a.py\n@@\n-old\n+new\n",
    ) -> tuple[dict, int]:
        attempt = state["attempts"][-1]
        if passed:
            result = {
                "attempt_id": attempt["attempt_id"],
                "action_hash": attempt["action_hash"],
                "attempt_outcome": "success",
                "outcome_certainty": "known",
                "oracle_status": "pass",
                "oracle_id": "oracle-1",
                "verifier_status": "pass",
                "verifier_id": "verifier-1",
                "failure_class": "",
                "evidence_links": [],
            }
            test_result = write_test_result(
                artifact_root,
                state,
                attempt["attempt_id"],
                failed_count=0,
                passed_count=1,
            )
            result["test_result_receipt_path"] = test_result["receipt_path"]
        else:
            result = failed_result(
                fingerprint=attempt["attempt_id"],
                attempt_id=attempt["attempt_id"],
                action_hash=attempt["action_hash"],
            )
        diff_bytes = 0
        if behavior_write:
            diff_path = artifact_root / "attempts" / f"{attempt['attempt_id']}.diff"
            diff_path.parent.mkdir(parents=True, exist_ok=True)
            diff_path.write_text(diff_text, encoding="utf-8")
            result.update(
                change_set=loop._unified_diff_changed_files(diff_path),
                diff_artifact_path=str(diff_path),
                diff_sha256=loop.file_sha256(diff_path),
            )
            diff_bytes = diff_path.stat().st_size
        usage_receipt = write_usage_receipt(
            artifact_root,
            state,
            result,
            tokens_used=usage["tokens_used"],
            cost_microunits=usage["cost_microunits"],
            tool_calls_used=usage["tool_calls_used"],
        )
        result["usage_receipt_path"] = usage_receipt["receipt_path"]
        return result, diff_bytes

    def test_default_policy_uses_soft_recovery_signals(self):
        policy = loop.build_loop_policy(executable_intent())
        self.assertEqual(policy["schema_version"], "2.0")
        self.assertEqual(policy["max_iterations"], 10)
        self.assertEqual(policy["no_progress_limit"], 2)
        self.assertEqual(policy["same_failure_limit"], 3)
        self.assertEqual(policy["threshold_semantics"], "advisory-recovery-signals")
        self.assertIsNone(policy["user_iteration_budget"])
        self.assertTrue(policy["default_continue"])
        self.assertEqual(policy["checkpoint_policy"], "on_exception")
        self.assertFalse(policy["automatic_execution"])
        self.assertEqual(policy["max_loop_depth"], 1)
        self.assertEqual(policy["execution_model"], "foreground-host-mediated")

    def test_fresh_state_has_schema_valid_nonpassing_gate_output(self):
        policy = loop.build_loop_policy(executable_intent())
        state = loop.new_loop_state("fresh-schema", "goal", policy)
        second = loop.new_loop_state("fresh-schema-2", "goal", policy)
        gate = state["verification_gate"]
        output = gate["gate_output"]

        self.assertEqual(gate["completion_decision"], "not_run")
        self.assertEqual(output["completion_decision"], "unverified")
        self.assertEqual(output["verification_status"], "unverified")
        self.assertIn("verification_not_run", output["missing_evidence"])
        self.assertIn(
            "verification_not_run", output["cannot_claim_done_reasons"]
        )
        self.assertFalse(loop.gate_output_allows_completion(output))
        self.assertEqual(
            output["verification_context_sha256"],
            second["verification_gate"]["gate_output"][
                "verification_context_sha256"
            ],
        )

        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        gate_schema = schema["properties"]["verification_gate"]
        self.assertEqual(
            list(Draft202012Validator(gate_schema).iter_errors(gate)),
            [],
        )

        sealed = loop.seal_runtime_state(
            bind_budget(state), transition_kind="fresh-schema-regression"
        )
        self.assertEqual(
            list(Draft202012Validator(schema).iter_errors(sealed)),
            [],
        )

    def test_budget_materializer_downgrades_unbound_caller_envelope(self):
        now = datetime(2030, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
        explicit_input = explicit_budget_envelope()
        with mock.patch.object(loop, "_runtime_utc_now", return_value=now):
            explicit = loop.materialize_budget_envelope(explicit_input)
            host_default = loop.materialize_budget_envelope(
                None, max_change_budget=3
            )
        self.assertEqual(explicit["budget_origin"], "host_safety_default")
        self.assertEqual(explicit["budget_semantics"], "pause_replan")
        self.assertEqual(explicit_input["budget_origin"], "user_explicit")
        self.assertEqual(host_default["budget_origin"], "host_safety_default")
        self.assertEqual(host_default["budget_semantics"], "pause_replan")
        self.assertEqual(host_default["budget_binding_time_utc"], now.isoformat())
        self.assertEqual(host_default["changed_file_limit"], 3)
        self.assertEqual(
            host_default["deadline_utc"],
            (now + timedelta(seconds=loop.HOST_SAFETY_DEFAULT_WINDOW_SECONDS)).isoformat(),
        )
        self.assertEqual(loop.budget_envelope_errors(host_default, now=now), [])

    def test_budget_origin_and_semantics_must_match(self):
        envelope = explicit_budget_envelope()
        envelope["budget_origin"] = "host_safety_default"
        self.assertIn(
            "budget_origin_semantics",
            loop.budget_envelope_errors(envelope),
        )

    def test_serialized_policy_decision_cannot_self_authorize_managed_recovery(self):
        admission_contract = runnable_slice()
        decision = loop.admit_autonomous_loop(
            executable_intent(), admission_contract
        )
        self.assertEqual(decision["status"], "not-admitted")
        self.assertFalse(decision["runnable"])
        self.assertIn(
            "trusted_wizard_policy_admission", decision["missing_or_blocked"]
        )

    def test_managed_state_requires_binding_while_draft_remains_nonrunnable(self):
        policy = loop.build_loop_policy(executable_intent())
        draft = loop.new_loop_state("draft", "goal", policy)
        self.assertNotIn("admission_receipt", draft)
        with self.assertRaisesRegex(ValueError, "admission_binding"):
            loop.new_loop_state(
                "managed", "goal", policy, managed_runtime=True
            )
        with self.assertRaisesRegex(ValueError, "admission_binding"):
            loop.start_attempt(
                draft,
                attempt_id="a1",
                idempotency_key="k1",
                side_effect_class="readonly",
            )
        with tempfile.TemporaryDirectory() as tmp:
            artifact_root = Path(tmp) / "must-not-exist"
            with self.assertRaisesRegex(ValueError, "admission_binding"):
                loop.save_loop_state(
                    artifact_root / "draft.json", draft, artifact_root
                )
            self.assertFalse(artifact_root.exists())

    def test_bridge_rejects_control_only_and_forged_full_runtime_json(self):
        admission_contract = runnable_slice()
        task_intent = executable_intent(autonomous_execution_requested=True)
        for base in (
            {"workflow_control_decision": "control-only"},
            {
                "workflow_control_decision": {
                    "status": "full-runtime",
                    "boundary_status": "satisfied",
                    "missing_boundaries": [],
                    "workflow_control_execution_ready": True,
                    "workflow_admission_version": "v2",
                }
            },
        ):
            with self.subTest(base=base):
                decision = bridge.enrich_route_decision(
                    base, task_intent, admission_contract
                )
                self.assertEqual(decision["recovery_strategy"]["mode"], "disabled")
                self.assertEqual(
                    decision["automatic_loop_decision"]["status"], "not-admitted"
                )
                self.assertNotIn("budget_envelope", decision["recovery_strategy"])

    def test_trusted_bridge_materializes_bound_host_budget(self):
        admission_contract = runnable_slice()
        admission_contract["budget_envelope"] = explicit_budget_envelope()
        decision = trusted_bridge_enrich(
            executable_intent(autonomous_execution_requested=False),
            admission_contract,
        )
        self.assertEqual(decision["automatic_loop_decision"]["status"], "admitted")
        strategy = decision["recovery_strategy"]
        self.assertEqual(strategy["budget_origin"], "host_safety_default")
        self.assertEqual(strategy["budget_semantics"], "pause_replan")
        self.assertEqual(
            strategy["initial_loop_state"]["admission_binding"]["budget_envelope"],
            strategy["budget_envelope"],
        )
        self.assertIn("admission_receipt", strategy["initial_loop_state"])

    def test_trusted_bridge_rejects_zero_change_budget_and_caller_host_clock(self):
        zero = runnable_slice()
        zero["max_change_budget"] = 0
        rejected = trusted_bridge_enrich(executable_intent(), zero)
        self.assertEqual(rejected["automatic_loop_decision"]["status"], "not-admitted")
        self.assertIn(
            "max_change_budget must be a positive integer",
            rejected["automatic_loop_decision"]["budget_materialization_error"],
        )

        future = runnable_slice()
        future["host_binding_time_utc"] = "2098-01-02T03:04:05+00:00"
        rejected = trusted_bridge_enrich(executable_intent(), future)
        self.assertEqual(rejected["automatic_loop_decision"]["status"], "not-admitted")
        self.assertIn(
            "caller-supplied host_binding_time_utc is forbidden",
            rejected["automatic_loop_decision"]["budget_materialization_error"],
        )

    def test_budget_schema_locks_origin_semantics_pairs(self):
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        envelope_schema = schema["properties"]["admission_binding"]["properties"][
            "budget_envelope"
        ]
        mismatched = explicit_budget_envelope()
        mismatched["budget_origin"] = "host_safety_default"
        mismatched["budget_binding_time_utc"] = "2030-01-02T03:04:05+00:00"
        self.assertTrue(
            list(Draft202012Validator(envelope_schema).iter_errors(mismatched))
        )
        now = datetime(2030, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
        with mock.patch.object(loop, "_runtime_utc_now", return_value=now):
            host_default = loop.materialize_budget_envelope(
                None, max_change_budget=3
            )
        self.assertEqual(
            list(Draft202012Validator(envelope_schema).iter_errors(host_default)),
            [],
        )

    def test_advisory_threshold_may_exceed_ten_and_user_budget_is_explicit(self):
        self.assertEqual(loop.build_loop_policy(executable_intent(max_iterations=4))["max_iterations"], 4)
        policy = loop.build_loop_policy(
            executable_intent(max_iterations=11, user_iteration_budget=12)
        )
        self.assertEqual(policy["max_iterations"], 11)
        self.assertEqual(policy["user_iteration_budget"], 12)

    def test_final_goal_auto_admits_only_when_all_gates_are_satisfied(self):
        admission_contract = runnable_slice()
        decision = trusted_admit(executable_intent(), admission_contract)
        self.assertEqual(decision["status"], "admitted")
        self.assertEqual(decision["activation_source"], "final-goal-default-auto")
        self.assertEqual(decision["ralph_provider_role"], "compatibility-only-not-execution-backend")
        self.assertTrue(decision["runnable"])

    def test_legacy_command_string_rejects_backslashes_but_argv_preserves_them(self):
        ambiguous = runnable_slice()
        ambiguous["verification_command"] = r"py -3 test\foo.py"
        decision = loop.admit_autonomous_loop(executable_intent(), ambiguous)
        self.assertEqual(decision["status"], "not-admitted")
        self.assertIn(
            "verification_command_requires_argv_for_backslash_paths",
            decision["missing_or_blocked"],
        )

        canonical = runnable_slice()
        executable = str(Path(sys.executable).resolve())
        canonical["verification_command"] = [executable, r"test\foo.py"]
        decision = trusted_admit(executable_intent(), canonical)
        self.assertEqual(decision["status"], "admitted")
        self.assertEqual(
            loop.canonical_verification_command(canonical["verification_command"]),
            [executable, r"test\foo.py"],
        )

    def test_missing_execution_cwd_rejects_admission_without_persistence(self):
        with tempfile.TemporaryDirectory() as tmp:
            artifact_root = Path(tmp) / "artifact"
            contract = runnable_slice()
            contract.pop("execution_cwd")
            decision = loop.admit_autonomous_loop(executable_intent(), contract)
            self.assertEqual(decision["status"], "not-admitted")
            self.assertIn("execution_cwd", decision["missing_or_blocked"])
            self.assertIn("execution_context", decision["missing_or_blocked"])
            self.assertFalse(artifact_root.exists())

    @unittest.skipUnless(os.name == "nt", "Windows relative executable path contract")
    def test_windows_relative_executable_is_resolved_and_hash_bound(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            executable = root / "bin" / "verification-probe.exe"
            executable.parent.mkdir()
            executable.write_bytes(b"fixed Windows verification probe")
            contract = runnable_slice()
            contract.update(
                implementation_root=str(root),
                execution_cwd=str(root),
                verification_command=[r"bin\verification-probe.exe", "--version"],
            )
            context = loop.canonical_execution_context(contract)
            expected = executable.resolve(strict=True)
            self.assertEqual(context["verification_command"], [str(expected), "--version"])
            self.assertEqual(context["verification_executable_path"], str(expected))
            self.assertEqual(
                context["verification_executable_sha256"], loop.file_sha256(expected)
            )

    @unittest.skipUnless(os.name == "posix", "POSIX relative executable path contract")
    def test_posix_relative_executable_is_resolved_and_hash_bound(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            executable = root / "bin" / "verification-probe"
            executable.parent.mkdir()
            executable.write_bytes(b"fixed POSIX verification probe")
            executable.chmod(0o700)
            contract = runnable_slice()
            contract.update(
                implementation_root=str(root),
                execution_cwd=str(root),
                verification_command=["bin/verification-probe", "--version"],
            )
            context = loop.canonical_execution_context(contract)
            expected = executable.resolve(strict=True)
            self.assertEqual(context["verification_command"], [str(expected), "--version"])
            self.assertEqual(context["verification_executable_path"], str(expected))
            self.assertEqual(
                context["verification_executable_sha256"], loop.file_sha256(expected)
            )

    def test_admission_hmac_rejects_rehash_and_never_persists_host_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            artifact_root = Path(tmp) / "artifact"
            state_path = artifact_root / "loops" / "authority.json"
            state = bind_budget(
                loop.new_loop_state(
                    "loop-authority",
                    "goal",
                    loop.build_loop_policy(executable_intent()),
                )
            )
            loop.save_loop_state(state_path, state, artifact_root)
            persisted = state_path.read_text(encoding="utf-8")
            self.assertNotIn(AUTHORITY_KEY, persisted)
            raw = json.loads(persisted)
            self.assertEqual(
                raw["admission_receipt"]["signature_scheme"], "hmac-sha256"
            )
            raw["admission_binding"]["done_when"] = ["attacker-defined done"]
            raw["admission_binding"]["done_when_sha256"] = loop.canonical_json_sha256(
                raw["admission_binding"]["done_when"]
            )
            raw["state_hash"] = loop._state_digest(raw)
            state_path.write_text(json.dumps(raw), encoding="utf-8")
            with self.assertRaisesRegex(
                ValueError, "admission authority signature mismatch"
            ):
                loop.load_loop_state(state_path, artifact_root)

    def test_resume_reuses_the_sealed_materialized_envelope(self):
        with tempfile.TemporaryDirectory() as tmp:
            artifact_root = Path(tmp) / "artifact"
            state_path = artifact_root / "loops" / "resume-budget.json"
            state = bind_state(
                loop.new_loop_state(
                    "loop-resume-budget",
                    "goal",
                    loop.build_loop_policy(executable_intent()),
                )
            )
            envelope = loop.materialize_budget_envelope(None)
            state["admission_binding"]["budget_envelope"] = envelope
            state["admission_binding"]["budget_envelope_sha256"] = (
                loop.canonical_json_sha256(envelope)
            )
            state = loop.attach_admission_authority(state)
            loop.save_loop_state(state_path, state, artifact_root)
            resumed = loop.load_loop_state(state_path, artifact_root)
            self.assertEqual(resumed["admission_binding"]["budget_envelope"], envelope)

    def test_missing_host_authority_key_fails_closed_without_state_write(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(
            os.environ, {loop.AUTHORITY_KEY_ENV: ""}
        ):
            artifact_root = Path(tmp) / "artifact"
            decision = loop.admit_autonomous_loop(
                executable_intent(), runnable_slice()
            )
            self.assertEqual(decision["status"], "not-admitted")
            self.assertIn("host_authority_key", decision["missing_or_blocked"])
            self.assertFalse(artifact_root.exists())

    def test_admission_rejects_missing_or_nested_budget_envelope(self):
        for mutation, marker in (
            (lambda payload: payload.pop("budget_envelope"), "budget_envelope"),
            (
                lambda payload: payload["budget_envelope"].pop("token_limit"),
                "budget_token_limit",
            ),
            (
                lambda payload: payload["budget_envelope"].pop("time_basis"),
                "budget_time_basis",
            ),
            (
                lambda payload: payload["budget_envelope"].update(loop_depth=2),
                "budget_loop_depth",
            ),
            (
                lambda payload: payload["budget_envelope"].pop("parent_loop_id"),
                "budget_parent_loop_id",
            ),
            (
                lambda payload: payload["budget_envelope"].pop("ancestor_loop_ids"),
                "budget_ancestor_loop_ids",
            ),
            (
                lambda payload: payload["budget_envelope"].pop("max_loop_depth"),
                "budget_max_loop_depth",
            ),
        ):
            with self.subTest(marker=marker):
                contract = runnable_slice()
                mutation(contract)
                decision = loop.admit_autonomous_loop(executable_intent(), contract)
                self.assertNotEqual(decision["status"], "admitted")
                self.assertIn(marker, decision["missing_or_blocked"])

    def test_missing_oracle_policy_path_or_verifier_blocks_auto_admission(self):
        cases = []
        missing_policy = runnable_slice()
        missing_policy["policy_decision"] = {"decision": "block"}
        cases.append((executable_intent(), missing_policy, "policy_decision"))
        missing_oracle = runnable_slice()
        missing_oracle["test_oracle_contract"] = {"status": "incomplete"}
        cases.append((executable_intent(), missing_oracle, "test_oracle_contract"))
        missing_path = runnable_slice()
        del missing_path["allowed_files"]
        cases.append((executable_intent(), missing_path, "allowed_files"))
        for intent, contract, marker in cases:
            with self.subTest(marker=marker):
                decision = loop.admit_autonomous_loop(intent, contract)
                self.assertNotEqual(decision["status"], "admitted")
                self.assertIn(marker, decision["missing_or_blocked"])

    def test_admission_rejects_unbound_explicit_and_future_host_budgets(self):
        explicit = runnable_slice()
        explicit["budget_envelope"] = explicit_budget_envelope()
        rejected = loop.admit_autonomous_loop(executable_intent(), explicit)
        self.assertIn(
            "budget_user_explicit_authorization", rejected["missing_or_blocked"]
        )

        future = runnable_slice()
        future["budget_envelope"].update(
            budget_binding_time_utc="2098-01-02T03:04:05+00:00",
            deadline_utc="2098-01-02T03:34:05+00:00",
        )
        rejected = loop.admit_autonomous_loop(executable_intent(), future)
        self.assertIn("budget_binding_time_future", rejected["missing_or_blocked"])

    def test_missing_independent_verifier_uses_self_review_and_targeted_tests(self):
        contract = runnable_slice()
        contract.pop("verifier_contract", None)
        decision = trusted_admit(
            executable_intent(independent_verifier_available=False), contract
        )
        self.assertEqual(decision["status"], "admitted")
        self.assertEqual(decision["review_mode"], "self-review-with-targeted-tests")
        self.assertNotIn("independent_verifier", decision["missing_or_blocked"])
        self.assertNotIn("verifier_contract", decision["missing_or_blocked"])

    def test_readonly_admission_allows_empty_write_lists_without_test_oracle(self):
        readonly = runnable_slice()
        readonly["allowed_writes"] = []
        readonly["allowed_files"] = []
        readonly.pop("test_oracle_contract")
        decision = trusted_admit(
            executable_intent(task_kind="code-analysis", readonly=True), readonly
        )
        self.assertEqual(decision["status"], "admitted")

    def test_publish_git_credentials_and_nested_loop_never_auto_admit(self):
        for updates in (
            {"task_kind": "commit"},
            {"task_kind": "push"},
            {"task_kind": "publish"},
            {"mutates_credentials": True},
            {"production_mutation": True},
            {"paid_external_action": True},
            {"irreversible_external_action": True},
            {"unknown_non_idempotent_external_outcome": True},
            {"loop_depth": 2},
        ):
            with self.subTest(updates=updates):
                decision = loop.admit_autonomous_loop(executable_intent(**updates), runnable_slice())
                self.assertIn(decision["status"], {"not-admitted", "needs_user_decision", "blocked"})

    def test_success_requires_oracle_and_verifier_before_becoming_gate_candidate(self):
        state = new_bound_state("loop-1", "goal", loop.build_loop_policy(executable_intent()))
        state = loop.start_attempt(state, attempt_id="attempt-1", idempotency_key="key-1", side_effect_class="idempotent")
        state = record_with_usage(
            state,
            {
                "attempt_outcome": "success",
                "outcome_certainty": "known",
                "oracle_status": "pass",
                "verifier_status": "pass",
                "evidence_links": ["artifact://pass"],
            },
        )
        self.assertEqual(state["status"], "verification_candidate")
        self.assertNotEqual(state["status"], "verified_done")

    def test_maker_done_without_oracle_and_independent_verifier_retries(self):
        state = new_bound_state("loop-1", "goal", loop.build_loop_policy(executable_intent()))
        state = loop.start_attempt(state, attempt_id="a1", idempotency_key="k1", side_effect_class="idempotent")
        state = record_with_usage(
            state,
            failed_result(
                fingerprint="premature-done",
                attempt_outcome="success",
                oracle_status="not_run",
                verifier_status="not_run",
            ),
        )
        self.assertEqual(state["status"], "retry_scheduled")

    def test_same_failure_three_times_requests_new_hypothesis_without_stopping(self):
        state = new_bound_state(
            "loop-1", "goal", loop.build_loop_policy(executable_intent(no_progress_limit=5))
        )
        for index in range(1, 4):
            state = loop.start_attempt(state, attempt_id=f"a{index}", idempotency_key=f"k{index}", side_effect_class="idempotent")
            state = record_with_usage(state, failed_result())
        self.assertEqual(state["status"], "retry_scheduled")
        self.assertEqual(state["same_failure_count"], 3)
        self.assertIn(
            "change_hypothesis_and_inspect_deeper",
            [item["action"] for item in state["recovery_signals"]],
        )

    def test_two_rounds_without_progress_requests_replan_without_stopping(self):
        state = new_bound_state("loop-1", "goal", loop.build_loop_policy(executable_intent()))
        for index in range(1, 3):
            state = loop.start_attempt(state, attempt_id=f"a{index}", idempotency_key=f"k{index}", side_effect_class="idempotent")
            state = record_with_usage(
                state,
                failed_result(fingerprint=f"failure-{index}", progress_delta={}),
            )
        self.assertEqual(state["status"], "retry_scheduled")
        self.assertEqual(state["no_progress_count"], 2)
        self.assertIn(
            "replan_or_gather_new_evidence",
            [item["action"] for item in state["recovery_signals"]],
        )

    def test_iteration_threshold_is_advisory_but_user_budget_is_hard(self):
        policy = loop.build_loop_policy(
            executable_intent(
                max_iterations=2,
                no_progress_limit=5,
                same_failure_limit=5,
                user_iteration_budget=3,
            )
        )
        state = new_bound_state("loop-1", "goal", policy)
        for index in range(1, 3):
            state = loop.start_attempt(state, attempt_id=f"a{index}", idempotency_key=f"k{index}", side_effect_class="idempotent")
            state = record_with_usage(
                state,
                failed_result(fingerprint=f"f-{index}"),
            )
        self.assertEqual(state["status"], "retry_scheduled")
        self.assertIn(
            "iteration_review_interval_reached",
            [item["signal"] for item in state["recovery_signals"]],
        )
        state = loop.start_attempt(
            state,
            attempt_id="a3",
            idempotency_key="k3",
            side_effect_class="idempotent",
        )
        state = record_with_usage(state, failed_result(fingerprint="f-3"))
        self.assertEqual(state["status"], "budget_exhausted")
        with self.assertRaisesRegex(ValueError, "not eligible"):
            loop.start_attempt(state, attempt_id="a4", idempotency_key="k4", side_effect_class="idempotent")

    def test_host_safety_budget_pauses_for_replan_instead_of_hard_stopping(self):
        state = loop.new_loop_state(
            "loop-host-safety",
            "goal",
            loop.build_loop_policy(executable_intent()),
        )
        state = bind_budget(
            state,
            budget_updates={
                "budget_origin": "host_safety_default",
                "budget_semantics": "pause_replan",
                "budget_binding_time_utc": "2030-01-02T03:04:05+00:00",
                "token_limit": 1,
            },
        )
        state["usage_totals"]["tokens_used"] = 1
        state = loop.mark_budget_exhausted(state, ["token_limit"])
        self.assertEqual(state["status"], "replan_required")
        self.assertIn(
            "pause_replan",
            [item["action"] for item in state["recovery_signals"]],
        )
        self.assertIn("host safety recovery budget reached", state["blocking_reasons"][0])

    def test_explicit_iteration_budget_overrides_host_pause_semantics(self):
        state = loop.new_loop_state(
            "loop-explicit-iteration",
            "goal",
            loop.build_loop_policy(executable_intent(user_iteration_budget=1)),
        )
        state = bind_budget(
            state,
            budget_updates={
                "budget_origin": "host_safety_default",
                "budget_semantics": "pause_replan",
                "budget_binding_time_utc": "2030-01-02T03:04:05+00:00",
            },
        )
        state["attempts"] = [{}]
        state = loop.mark_budget_exhausted(state, ["token_limit"])
        self.assertEqual(state["status"], "budget_exhausted")
        self.assertNotIn(
            "pause_replan",
            [item["action"] for item in state["recovery_signals"]],
        )

    def test_progressing_local_recovery_can_continue_past_ten_iterations(self):
        state = new_bound_state(
            "loop-soft-threshold",
            "goal",
            loop.build_loop_policy(executable_intent()),
        )
        for index in range(1, 12):
            state = loop.start_attempt(
                state,
                attempt_id=f"soft-{index}",
                idempotency_key=f"soft-key-{index}",
                side_effect_class="idempotent",
            )
            state = record_with_usage(
                state,
                failed_result(fingerprint=f"new-hypothesis-{index}"),
            )
        self.assertEqual(state["status"], "retry_scheduled")
        self.assertEqual(len(state["attempts"]), 11)
        self.assertIn(
            "iteration_review_interval_reached",
            [item["signal"] for item in state["recovery_signals"]],
        )

    def test_budget_counters_allow_exact_limit_and_block_plus_one(self):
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
                    artifact_root = Path(tmp) / "artifact"
                    loop_id = f"loop-{limit_field}-{delta}"
                    state = self._start_budgeted_attempt(
                        artifact_root,
                        loop_id=loop_id,
                        budget_updates={limit_field: limit},
                    )
                    usage = {
                        "tokens_used": 1,
                        "cost_microunits": 1,
                        "tool_calls_used": 1,
                    }
                    usage[usage_field] = limit + delta
                    result, _ = self._signed_attempt_result(
                        state,
                        artifact_root,
                        passed=True,
                        usage=usage,
                    )
                    recorded = loop.record_attempt_result(
                        state, result, artifact_root=artifact_root
                    )
                    self.assertEqual(recorded["status"], expected_status)
                    self.assertEqual(
                        recorded["usage_totals"][usage_field], limit + delta
                    )

    def test_changed_file_and_diff_byte_budgets_allow_exact_and_block_plus_one(self):
        diff_text = (
            "--- a/src/a.py\n+++ b/src/a.py\n@@\n-old\n+new\n"
            "--- a/test/test_a.py\n+++ b/test/test_a.py\n@@\n-old-test\n+new-test\n"
        )
        expected_diff_bytes = len(
            diff_text.replace("\n", os.linesep).encode("utf-8")
        )
        cases = (
            ("changed_file_limit", 2, "verification_candidate"),
            ("changed_file_limit", 1, "budget_exhausted"),
            ("diff_byte_limit", expected_diff_bytes, "verification_candidate"),
            ("diff_byte_limit", expected_diff_bytes - 1, "budget_exhausted"),
        )
        for field, limit, expected_status in cases:
            with self.subTest(
                field=field, limit=limit
            ), tempfile.TemporaryDirectory() as tmp:
                artifact_root = Path(tmp) / "artifact"
                state = self._start_budgeted_attempt(
                    artifact_root,
                    loop_id=f"loop-{field}-{limit}",
                    budget_updates={field: limit},
                    behavior_write=True,
                )
                result, actual_diff_bytes = self._signed_attempt_result(
                    state,
                    artifact_root,
                    passed=True,
                    usage={
                        "tokens_used": 1,
                        "cost_microunits": 1,
                        "tool_calls_used": 1,
                    },
                    behavior_write=True,
                    diff_text=diff_text,
                )
                recorded = loop.record_attempt_result(
                    state, result, artifact_root=artifact_root
                )
                self.assertEqual(recorded["status"], expected_status)
                self.assertEqual(recorded["usage_totals"]["changed_files"], 2)
                self.assertEqual(
                    recorded["usage_totals"]["diff_bytes"], actual_diff_bytes
                )

    def test_exact_budget_failure_blocks_the_next_attempt(self):
        with tempfile.TemporaryDirectory() as tmp:
            artifact_root = Path(tmp) / "artifact"
            state = self._start_budgeted_attempt(
                artifact_root,
                loop_id="loop-exact-tool-limit",
                budget_updates={"tool_call_limit": 1},
            )
            result, _ = self._signed_attempt_result(
                state,
                artifact_root,
                passed=False,
                usage={
                    "tokens_used": 1,
                    "cost_microunits": 1,
                    "tool_calls_used": 1,
                },
            )
            recorded = loop.record_attempt_result(
                state, result, artifact_root=artifact_root
            )
            self.assertEqual(recorded["status"], "budget_exhausted")
            with self.assertRaisesRegex(ValueError, "budget exhausted"):
                loop.start_attempt(
                    recorded,
                    attempt_id="loop-exact-tool-limit-attempt-2",
                    idempotency_key="loop-exact-tool-limit-key-2",
                    side_effect_class="idempotent",
                )

    def test_resume_recomputes_cumulative_usage_after_validly_resealed_tamper(self):
        with tempfile.TemporaryDirectory() as tmp:
            artifact_root = Path(tmp) / "artifact"
            state_path = artifact_root / "loops" / "cumulative.json"
            state = self._start_budgeted_attempt(
                artifact_root, loop_id="loop-cumulative"
            )
            result, _ = self._signed_attempt_result(
                state,
                artifact_root,
                passed=True,
                usage={
                    "tokens_used": 10,
                    "cost_microunits": 20,
                    "tool_calls_used": 1,
                },
            )
            state = loop.record_attempt_result(
                state, result, artifact_root=artifact_root
            )
            loop.save_loop_state(state_path, state, artifact_root)
            raw = json.loads(state_path.read_text(encoding="utf-8"))
            raw["usage_totals"]["tokens_used"] = 0
            raw = loop.seal_runtime_state(
                raw, transition_kind="host-test-cumulative-audit"
            )
            raw["state_hash"] = loop._state_digest(raw)
            state_path.write_text(json.dumps(raw), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "cumulative usage totals mismatch"):
                loop.load_loop_state(state_path, artifact_root)

    def test_resume_rejects_direct_host_usage_receipt_field_tamper(self):
        with tempfile.TemporaryDirectory() as tmp:
            artifact_root = Path(tmp) / "artifact"
            state_path = artifact_root / "loops" / "usage-receipt-tamper.json"
            state = self._start_budgeted_attempt(
                artifact_root, loop_id="loop-usage-receipt-tamper"
            )
            result, _ = self._signed_attempt_result(
                state,
                artifact_root,
                passed=True,
                usage={
                    "tokens_used": 10,
                    "cost_microunits": 20,
                    "tool_calls_used": 1,
                },
            )
            usage_path = Path(result["usage_receipt_path"])
            state = loop.record_attempt_result(
                state, result, artifact_root=artifact_root
            )
            loop.save_loop_state(state_path, state, artifact_root)
            receipt = json.loads(usage_path.read_text(encoding="utf-8"))
            receipt["tokens_used"] = 0
            usage_path.write_text(json.dumps(receipt), encoding="utf-8")
            with self.assertRaisesRegex(
                ValueError, "usage authority (?:receipt binding|signature) mismatch"
            ):
                loop.load_loop_state(state_path, artifact_root)

    def test_transition_seal_rejects_deleted_history_and_reset_usage(self):
        with tempfile.TemporaryDirectory() as tmp:
            artifact_root = Path(tmp) / "artifact"
            state_path = artifact_root / "loops" / "history.json"
            state = None
            for attempt_number in (1, 2):
                state = self._start_budgeted_attempt(
                    artifact_root,
                    loop_id="loop-history",
                    attempt_number=attempt_number,
                    state=state,
                )
                if attempt_number > 1:
                    state = loop.seal_runtime_state(
                        state, transition_kind="start-attempt"
                    )
                result, _ = self._signed_attempt_result(
                    state,
                    artifact_root,
                    passed=False,
                    usage={
                        "tokens_used": 5,
                        "cost_microunits": 10,
                        "tool_calls_used": 1,
                    },
                )
                state = loop.record_attempt_result(
                    state, result, artifact_root=artifact_root
                )
                loop.save_loop_state(state_path, state, artifact_root)
                state = loop.load_loop_state(state_path, artifact_root)
            self.assertEqual(len(state["attempts"]), 2)
            self.assertEqual(state["usage_totals"]["tokens_used"], 10)
            raw = json.loads(state_path.read_text(encoding="utf-8"))
            raw["attempts"] = []
            raw["usage_totals"] = {
                "tokens_used": 0,
                "cost_microunits": 0,
                "tool_calls_used": 0,
                "changed_files": 0,
                "diff_bytes": 0,
            }
            raw["status"] = "ready"
            raw["state_hash"] = loop._state_digest(raw)
            state_path.write_text(json.dumps(raw), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "runtime state authority seal mismatch"):
                loop.load_loop_state(state_path, artifact_root)

    def test_transition_seal_binds_pending_attempt_action(self):
        with tempfile.TemporaryDirectory() as tmp:
            artifact_root = Path(tmp) / "artifact"
            state_path = artifact_root / "loops" / "pending.json"
            state = self._start_budgeted_attempt(
                artifact_root, loop_id="loop-pending"
            )
            loop.save_loop_state(state_path, state, artifact_root)
            raw = json.loads(state_path.read_text(encoding="utf-8"))
            raw["attempts"][-1]["action_digest"] = "b" * 64
            raw["attempts"][-1]["action_hash"] = "c" * 64
            raw["state_hash"] = loop._state_digest(raw)
            state_path.write_text(json.dumps(raw), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "runtime state authority seal mismatch"):
                loop.load_loop_state(state_path, artifact_root)

    def test_budgeted_record_requires_host_usage_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            artifact_root = Path(tmp) / "artifact"
            state = self._start_budgeted_attempt(
                artifact_root, loop_id="loop-missing-usage"
            )
            attempt = state["attempts"][-1]
            with self.assertRaisesRegex(ValueError, "host usage receipt"):
                loop.record_attempt_result(
                    state,
                    {
                        "attempt_id": attempt["attempt_id"],
                        "action_hash": attempt["action_hash"],
                        "attempt_outcome": "success",
                        "outcome_certainty": "known",
                        "oracle_status": "pass",
                        "oracle_id": "oracle-1",
                        "verifier_status": "pass",
                        "verifier_id": "verifier-1",
                        "evidence_links": [],
                    },
                    artifact_root=artifact_root,
                )

    def test_deadline_is_enforced_at_start_record_reconcile_and_resume(self):
        class AfterDeadline(datetime):
            @classmethod
            def now(cls, tz=None):
                return cls(2100, 1, 1, tzinfo=tz or timezone.utc)

        state = bind_budget(
            loop.new_loop_state("deadline-start", "goal", loop.build_loop_policy(executable_intent()))
        )
        with mock.patch.object(loop, "datetime", AfterDeadline):
            with self.assertRaisesRegex(ValueError, "budget exhausted"):
                loop.start_attempt(
                    state,
                    attempt_id="a1",
                    idempotency_key="k1",
                    side_effect_class="idempotent",
                )

        with tempfile.TemporaryDirectory() as tmp:
            artifact_root = Path(tmp) / "artifact"
            state = bind_budget(
                loop.new_loop_state(
                    "deadline-record", "goal", loop.build_loop_policy(executable_intent())
                )
            )
            state = loop.start_attempt(
                state, attempt_id="a1", idempotency_key="k1", side_effect_class="idempotent"
            )
            attempt = state["attempts"][-1]
            failed = failed_result(
                attempt_id=attempt["attempt_id"], action_hash=attempt["action_hash"]
            )
            usage = write_usage_receipt(
                artifact_root,
                state,
                failed,
                tokens_used=0,
                cost_microunits=0,
                tool_calls_used=1,
            )
            failed["usage_receipt_path"] = usage["receipt_path"]
            with mock.patch.object(loop, "datetime", AfterDeadline):
                recorded = loop.record_attempt_result(
                    state, failed, artifact_root=artifact_root
                )
            self.assertEqual(recorded["status"], "budget_exhausted")

        with tempfile.TemporaryDirectory() as tmp:
            artifact_root = Path(tmp) / "artifact"
            state = bind_budget(
                loop.new_loop_state(
                    "deadline-reconcile", "goal", loop.build_loop_policy(executable_intent())
                )
            )
            state = loop.start_attempt(
                state, attempt_id="a1", idempotency_key="k1", side_effect_class="idempotent"
            )
            attempt = state["attempts"][-1]
            unknown = {
                "attempt_id": attempt["attempt_id"],
                "action_hash": attempt["action_hash"],
                "attempt_outcome": "timeout",
                "outcome_certainty": "unknown",
                "oracle_status": "not_run",
                "oracle_id": "oracle-1",
                "verifier_status": "not_run",
                "verifier_id": "verifier-1",
                "evidence_links": [],
            }
            usage = write_usage_receipt(
                artifact_root,
                state,
                unknown,
                tokens_used=0,
                cost_microunits=0,
                tool_calls_used=1,
            )
            unknown["usage_receipt_path"] = usage["receipt_path"]
            state = loop.record_attempt_result(state, unknown, artifact_root=artifact_root)
            evidence = [
                {
                    "attempt_id": attempt["attempt_id"],
                    "action_hash": attempt["action_hash"],
                    "evidence_uri": "artifact://probe",
                    "postcondition_status": "no-effect",
                }
            ]
            with mock.patch.object(loop, "datetime", AfterDeadline):
                reconciled = loop.reconcile_unknown_outcome(
                    state, "confirmed-no-effect", evidence
                )
            self.assertEqual(reconciled["status"], "budget_exhausted")

            resume_state = bind_budget(
                loop.new_loop_state(
                    "deadline-resume", "goal", loop.build_loop_policy(executable_intent())
                )
            )
            state_path = artifact_root / "loops" / "deadline.json"
            loop.save_loop_state(state_path, resume_state, artifact_root)
            with mock.patch.object(loop, "datetime", AfterDeadline):
                resumed = loop.load_loop_state(state_path, artifact_root)
            self.assertEqual(resumed["status"], "budget_exhausted")

    def test_non_idempotent_timeout_becomes_unknown_and_is_not_replayed(self):
        state = new_bound_state("loop-1", "goal", loop.build_loop_policy(executable_intent()))
        state = loop.start_attempt(state, attempt_id="a1", idempotency_key="k1", side_effect_class="non-idempotent")
        state = record_with_usage(
            state,
            {
                "attempt_outcome": "timeout",
                "outcome_certainty": "unknown",
                "oracle_status": "not_run",
                "verifier_status": "not_run",
                "progress_delta": {},
                "evidence_links": ["artifact://timeout"],
            },
        )
        self.assertEqual(state["status"], "unknown_outcome")
        attempt = state["attempts"][-1]
        reconciled = loop.reconcile_unknown_outcome(
            state,
            "still-unknown",
            [
                {
                    "attempt_id": attempt["attempt_id"],
                    "action_hash": attempt["action_hash"],
                    "evidence_uri": "artifact://probe",
                    "postcondition_status": "unknown",
                }
            ],
        )
        self.assertEqual(reconciled["status"], "needs_user_decision")

    def test_known_local_failure_of_non_idempotent_action_replans(self):
        state = new_bound_state("loop-1", "goal", loop.build_loop_policy(executable_intent()))
        state = loop.start_attempt(
            state,
            attempt_id="a1",
            idempotency_key="k1",
            side_effect_class="non-idempotent",
        )
        state = record_with_usage(state, failed_result())
        self.assertEqual(state["status"], "retry_scheduled")
        self.assertNotEqual(state["status"], "needs_user_decision")

    def test_idempotent_unknown_can_retry_only_after_reconciliation(self):
        state = new_bound_state("loop-1", "goal", loop.build_loop_policy(executable_intent()))
        state = loop.start_attempt(state, attempt_id="a1", idempotency_key="k1", side_effect_class="idempotent")
        state = record_with_usage(
            state,
            {
                "attempt_outcome": "connection-lost",
                "outcome_certainty": "unknown",
                "oracle_status": "not_run",
                "verifier_status": "not_run",
                "progress_delta": {},
                "evidence_links": [],
            },
        )
        with self.assertRaisesRegex(ValueError, "not eligible"):
            loop.start_attempt(state, attempt_id="a2", idempotency_key="k2", side_effect_class="idempotent")
        attempt = state["attempts"][-1]
        evidence = [
            {
                "attempt_id": attempt["attempt_id"],
                "action_hash": attempt["action_hash"],
                "evidence_uri": "artifact://probe",
                "postcondition_status": "no-effect",
            }
        ]
        state = loop.reconcile_unknown_outcome(state, "confirmed-no-effect", evidence)
        self.assertEqual(state["status"], "retry_scheduled")

    def test_reconciliation_requires_nonempty_evidence_bound_to_attempt_and_action(self):
        state = new_bound_state("loop-1", "goal", loop.build_loop_policy(executable_intent()))
        state = loop.start_attempt(
            state, attempt_id="a1", idempotency_key="k1", side_effect_class="idempotent"
        )
        state = record_with_usage(
            state,
            {
                "attempt_outcome": "timeout",
                "outcome_certainty": "unknown",
                "oracle_status": "not_run",
                "verifier_status": "not_run",
                "progress_delta": {},
                "evidence_links": [],
            },
        )
        with self.assertRaisesRegex(ValueError, "reconciliation evidence"):
            loop.reconcile_unknown_outcome(state, "confirmed-no-effect", [])
        with self.assertRaisesRegex(ValueError, "action_hash"):
            loop.reconcile_unknown_outcome(
                state,
                "confirmed-no-effect",
                [
                    {
                        "attempt_id": "a1",
                        "action_hash": "0" * 64,
                        "evidence_uri": "artifact://wrong",
                        "postcondition_status": "no-effect",
                    }
                ],
            )

    def test_boolean_plus_arbitrary_hex_progress_is_rejected(self):
        state = new_bound_state("loop-1", "goal", loop.build_loop_policy(executable_intent()))
        state = loop.start_attempt(
            state,
            attempt_id="a1",
            idempotency_key="k1",
            side_effect_class="idempotent",
        )
        with self.assertRaisesRegex(ValueError, "progress.*receipt"):
            loop.record_attempt_result(
                state,
                failed_result(
                    progress_delta={
                        "kind": "diff",
                        "attempt_id": "a1",
                        "action_hash": state["attempts"][-1]["action_hash"],
                        "evidence_hash": "f" * 64,
                    },
                    progress_verified=True,
                ),
            )

    def test_test_result_counts_must_be_parsed_from_canonical_runner_artifact(self):
        with tempfile.TemporaryDirectory() as tmp:
            artifact_root = Path(tmp) / "artifact"
            state = bind_state(
                loop.new_loop_state("loop-1", "goal", loop.build_loop_policy(executable_intent()))
            )
            state = loop.start_attempt(
                state, attempt_id="a1", idempotency_key="k1", side_effect_class="idempotent"
            )
            arbitrary = artifact_root / "tests" / "arbitrary.txt"
            arbitrary.parent.mkdir(parents=True)
            arbitrary.write_text("not a canonical test runner result\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "runner producer.*required"):
                loop.issue_test_result_receipt(
                    state,
                    arbitrary,
                    artifact_root,
                    returncode=0,
                    failed_count=0,
                    passed_count=999,
                )

    def test_usage_receipt_requires_signed_runner_telemetry_artifact(self):
        with tempfile.TemporaryDirectory() as tmp:
            artifact_root = Path(tmp) / "artifact"
            state = bind_budget(
                loop.new_loop_state("loop-1", "goal", loop.build_loop_policy(executable_intent()))
            )
            state = loop.start_attempt(
                state, attempt_id="a1", idempotency_key="k1", side_effect_class="idempotent"
            )
            attempt = state["attempts"][-1]
            result = failed_result(
                attempt_id=attempt["attempt_id"], action_hash=attempt["action_hash"]
            )
            with self.assertRaisesRegex(ValueError, "runner.*usage.*telemetry"):
                loop.issue_usage_receipt(
                    state,
                    result,
                    artifact_root,
                    tokens_used=0,
                    cost_microunits=0,
                    tool_calls_used=0,
                )

    def test_runner_telemetry_uses_a_separate_host_authority_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            artifact_root = Path(tmp) / "artifact"
            state = bind_budget(
                loop.new_loop_state("loop-1", "goal", loop.build_loop_policy(executable_intent()))
            )
            state = loop.start_attempt(
                state, attempt_id="a1", idempotency_key="k1", side_effect_class="idempotent"
            )
            attempt = state["attempts"][-1]
            result = failed_result(
                attempt_id=attempt["attempt_id"], action_hash=attempt["action_hash"]
            )
            usage = write_usage_receipt(
                artifact_root,
                state,
                result,
                tokens_used=1,
                cost_microunits=2,
                tool_calls_used=3,
            )
            with mock.patch.dict(
                os.environ,
                {"WUYONG_RUNNER_TELEMETRY_AUTHORITY_KEY": AUTHORITY_KEY},
                clear=False,
            ):
                with self.assertRaisesRegex(
                    ValueError, "distinct|runner.*(?:binding|signature|exposed)"
                ):
                    loop.validate_runner_usage_telemetry(
                        state,
                        attempt,
                        result,
                        usage["runner_telemetry_path"],
                        artifact_root,
                    )

    def test_signed_failing_test_cannot_be_upgraded_by_caller_success_claims(self):
        with tempfile.TemporaryDirectory() as tmp:
            artifact_root = Path(tmp) / "artifact"
            state = bind_budget(
                loop.new_loop_state(
                    "loop-signed-fail",
                    "goal",
                    loop.build_loop_policy(executable_intent()),
                )
            )
            state = loop.start_attempt(
                state,
                attempt_id="attempt-signed-fail",
                idempotency_key="key-signed-fail",
                side_effect_class="idempotent",
            )
            attempt = state["attempts"][-1]
            signed_failure = write_test_result(
                artifact_root,
                state,
                "signed-failure",
                failed_count=1,
                passed_count=0,
            )
            caller_claim = failed_result(
                attempt_id=attempt["attempt_id"],
                action_hash=attempt["action_hash"],
                attempt_outcome="success",
                oracle_status="pass",
                verifier_status="pass",
                test_result_receipt_path=signed_failure["receipt_path"],
            )
            usage = write_usage_receipt(
                artifact_root,
                state,
                caller_claim,
                tokens_used=1,
                cost_microunits=1,
                tool_calls_used=1,
            )
            # The caller omits the direct test receipt reference.  The signed
            # runner telemetry embedded behind the usage receipt remains the
            # completion authority for the real command outcome.
            caller_claim.pop("test_result_receipt_path")
            caller_claim["usage_receipt_path"] = usage["receipt_path"]

            recorded = loop.record_attempt_result(
                state, caller_claim, artifact_root=artifact_root
            )
            self.assertNotEqual(recorded["status"], "verification_candidate")
            stored = recorded["attempts"][-1]["result"]
            self.assertEqual(stored["test_result"]["status"], "fail")
            self.assertEqual(stored["test_result"]["returncode"], 1)
            self.assertEqual(stored["attempt_outcome"], "failed")
            self.assertEqual(stored["oracle_status"], "fail")
            self.assertNotEqual(stored["verifier_status"], "pass")

    def test_authority_issues_progress_only_for_mechanical_test_improvement(self):
        with tempfile.TemporaryDirectory() as tmp:
            artifact_root = Path(tmp) / "artifact"
            state = bind_budget(
                loop.new_loop_state(
                    "loop-1", "goal", loop.build_loop_policy(executable_intent(no_progress_limit=5))
                )
            )
            state = loop.start_attempt(
                state, attempt_id="a1", idempotency_key="k1", side_effect_class="idempotent"
            )
            before = write_test_result(
                artifact_root, state, "attempt-1", failed_count=1, passed_count=0
            )
            before_result = failed_result(
                fingerprint="failure-1",
                test_result_receipt_path=before["receipt_path"],
            )
            before_result["attempt_id"] = state["attempts"][-1]["attempt_id"]
            before_result["action_hash"] = state["attempts"][-1]["action_hash"]
            before_usage = write_usage_receipt(
                artifact_root,
                state,
                before_result,
                tokens_used=1,
                cost_microunits=1,
                tool_calls_used=1,
            )
            before_result["usage_receipt_path"] = before_usage["receipt_path"]
            state = loop.record_attempt_result(
                state,
                before_result,
                artifact_root=artifact_root,
            )
            self.assertEqual(state["no_progress_count"], 1)
            state = loop.start_attempt(
                state, attempt_id="a2", idempotency_key="k2", side_effect_class="idempotent"
            )
            after = write_test_result(
                artifact_root, state, "attempt-2", failed_count=0, passed_count=1
            )
            after_result = failed_result(
                fingerprint="failure-2",
                progress_kind="test",
                test_result_receipt_path=after["receipt_path"],
            )
            after_result["attempt_id"] = state["attempts"][-1]["attempt_id"]
            after_result["action_hash"] = state["attempts"][-1]["action_hash"]
            after_usage = write_usage_receipt(
                artifact_root,
                state,
                after_result,
                tokens_used=1,
                cost_microunits=1,
                tool_calls_used=1,
            )
            after_result["usage_receipt_path"] = after_usage["receipt_path"]
            state = loop.record_attempt_result(
                state,
                after_result,
                artifact_root=artifact_root,
            )
            self.assertEqual(state["no_progress_count"], 0)
            progress = state["attempts"][-1]["result"]["progress_receipt"]
            self.assertEqual(progress["attempt_id"], "a2")
            self.assertEqual(progress["verifier_id"], "verifier-1")
            self.assertEqual(progress["progress_kind"], "test")
            self.assertEqual(progress["before_failed_count"], 1)
            self.assertEqual(progress["after_failed_count"], 0)
            self.assertEqual(progress["signature_scheme"], "hmac-sha256")

    def test_caller_signed_random_churn_cannot_reset_no_progress(self):
        with tempfile.TemporaryDirectory() as tmp:
            artifact_root = Path(tmp) / "artifact"
            state = bind_state(
                loop.new_loop_state("loop-1", "goal", loop.build_loop_policy(executable_intent()))
            )
            state = loop.start_attempt(
                state, attempt_id="a1", idempotency_key="k1", side_effect_class="idempotent"
            )
            receipt_path = write_progress_receipt(artifact_root, state, 1)
            with self.assertRaisesRegex(ValueError, "caller-supplied progress receipt"):
                loop.record_attempt_result(
                    state,
                    failed_result(progress_receipt_path=str(receipt_path)),
                    artifact_root=artifact_root,
                )

    def test_worker_forged_test_json_and_self_hash_cannot_create_progress(self):
        with tempfile.TemporaryDirectory() as tmp:
            artifact_root = Path(tmp) / "artifact"
            state = bind_state(
                loop.new_loop_state(
                    "loop-1", "goal", loop.build_loop_policy(executable_intent(no_progress_limit=5))
                )
            )
            forged_paths = []
            for name, failed_count, passed_count in (("forged-before", 3, 7), ("forged-after", 1, 9)):
                path = artifact_root / "tests" / f"{name}.json"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(
                    json.dumps(
                        {
                            "oracle_id": "oracle-1",
                            "verification_command": "python -m unittest",
                            "status": "fail",
                            "failed_count": failed_count,
                            "passed_count": passed_count,
                        }
                    ),
                    encoding="utf-8",
                )
                forged_paths.append(path)
            state = loop.start_attempt(
                state, attempt_id="a1", idempotency_key="k1", side_effect_class="idempotent"
            )
            with self.assertRaisesRegex(
                ValueError,
                "host.*test result receipt|self-authenticated|host usage receipt",
            ):
                loop.record_attempt_result(
                    state,
                    failed_result(
                        fingerprint="forged-before",
                        progress_kind="test",
                        test_result_artifact_path=str(forged_paths[0]),
                        test_result_sha256=hashlib.sha256(
                            forged_paths[0].read_bytes()
                        ).hexdigest(),
                    ),
                    artifact_root=artifact_root,
                )

    def test_nonallowlisted_or_nonimproving_progress_fails_closed(self):
        for progress_kind, after_failures, after_passes in (
            ("artifact", 0, 1),
            ("test", 1, 0),
        ):
            with self.subTest(progress_kind=progress_kind), tempfile.TemporaryDirectory() as tmp:
                artifact_root = Path(tmp) / "artifact"
                state = bind_budget(
                    loop.new_loop_state(
                        "loop-1", "goal", loop.build_loop_policy(executable_intent(no_progress_limit=5))
                    )
                )
                state = loop.start_attempt(
                    state, attempt_id="a1", idempotency_key="k1", side_effect_class="idempotent"
                )
                before = write_test_result(
                    artifact_root, state, "before", failed_count=1, passed_count=0
                )
                before_result = failed_result(
                    fingerprint="one", test_result_receipt_path=before["receipt_path"]
                )
                before_result["attempt_id"] = state["attempts"][-1]["attempt_id"]
                before_result["action_hash"] = state["attempts"][-1]["action_hash"]
                before_usage = write_usage_receipt(
                    artifact_root,
                    state,
                    before_result,
                    tokens_used=1,
                    cost_microunits=1,
                    tool_calls_used=1,
                )
                before_result["usage_receipt_path"] = before_usage["receipt_path"]
                state = loop.record_attempt_result(
                    state,
                    before_result,
                    artifact_root=artifact_root,
                )
                state = loop.start_attempt(
                    state, attempt_id="a2", idempotency_key="k2", side_effect_class="idempotent"
                )
                after = write_test_result(
                    artifact_root,
                    state,
                    "after",
                    failed_count=after_failures,
                    passed_count=after_passes,
                )
                after_result = failed_result(
                    fingerprint="two",
                    progress_kind=progress_kind,
                    test_result_receipt_path=after["receipt_path"],
                )
                after_result["attempt_id"] = state["attempts"][-1]["attempt_id"]
                after_result["action_hash"] = state["attempts"][-1]["action_hash"]
                after_usage = write_usage_receipt(
                    artifact_root,
                    state,
                    after_result,
                    tokens_used=1,
                    cost_microunits=1,
                    tool_calls_used=1,
                )
                after_result["usage_receipt_path"] = after_usage["receipt_path"]
                with self.assertRaisesRegex(ValueError, "progress kind|mechanical test improvement"):
                    loop.record_attempt_result(
                        state,
                        after_result,
                        artifact_root=artifact_root,
                    )

    def test_resume_revalidates_progress_hmac_and_canonical_test_artifacts(self):
        with tempfile.TemporaryDirectory() as tmp:
            artifact_root = Path(tmp) / "artifact"
            state_path = artifact_root / "loops" / "progress.json"
            state = bind_budget(
                loop.new_loop_state(
                    "loop-1", "goal", loop.build_loop_policy(executable_intent(no_progress_limit=5))
                )
            )
            state = loop.start_attempt(
                state, attempt_id="a1", idempotency_key="k1", side_effect_class="idempotent"
            )
            before = write_test_result(
                artifact_root, state, "resume-before", failed_count=1, passed_count=0
            )
            before_result = failed_result(
                fingerprint="before", test_result_receipt_path=before["receipt_path"]
            )
            before_result["attempt_id"] = state["attempts"][-1]["attempt_id"]
            before_result["action_hash"] = state["attempts"][-1]["action_hash"]
            before_usage = write_usage_receipt(
                artifact_root,
                state,
                before_result,
                tokens_used=1,
                cost_microunits=1,
                tool_calls_used=1,
            )
            before_result["usage_receipt_path"] = before_usage["receipt_path"]
            state = loop.record_attempt_result(
                state,
                before_result,
                artifact_root=artifact_root,
            )
            state = loop.start_attempt(
                state, attempt_id="a2", idempotency_key="k2", side_effect_class="idempotent"
            )
            after = write_test_result(
                artifact_root, state, "resume-after", failed_count=0, passed_count=1
            )
            after_result = failed_result(
                fingerprint="after",
                progress_kind="test",
                test_result_receipt_path=after["receipt_path"],
            )
            after_result["attempt_id"] = state["attempts"][-1]["attempt_id"]
            after_result["action_hash"] = state["attempts"][-1]["action_hash"]
            after_usage = write_usage_receipt(
                artifact_root,
                state,
                after_result,
                tokens_used=1,
                cost_microunits=1,
                tool_calls_used=1,
            )
            after_result["usage_receipt_path"] = after_usage["receipt_path"]
            state = loop.record_attempt_result(
                state,
                after_result,
                artifact_root=artifact_root,
            )
            loop.save_loop_state(state_path, state, artifact_root)
            progress_path = Path(
                state["attempts"][-1]["result"]["progress_receipt_path"]
            )
            progress = json.loads(progress_path.read_text(encoding="utf-8"))
            progress["after_failed_count"] = 0
            progress_path.write_text(json.dumps(progress), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "progress (?:authority )?receipt binding mismatch"):
                loop.load_loop_state(state_path, artifact_root)

    def test_behavior_write_missing_change_set_or_diff_binding_fails_closed(self):
        for missing_field in ("change_set", "diff_artifact_path", "diff_sha256"):
            with self.subTest(missing_field=missing_field), tempfile.TemporaryDirectory() as tmp:
                artifact_root = Path(tmp) / "artifact"
                diff_path = artifact_root / "attempts" / "a1.diff"
                diff_path.parent.mkdir(parents=True, exist_ok=True)
                diff_path.write_text("--- a/src/a.py\n+++ b/src/a.py\n", encoding="utf-8")
                state = bind_state(
                    loop.new_loop_state("loop-1", "goal", loop.build_loop_policy(executable_intent())),
                    behavior_write=True,
                )
                state = loop.start_attempt(
                    state, attempt_id="a1", idempotency_key="k1", side_effect_class="idempotent"
                )
                attempt_result = {
                    "attempt_outcome": "success",
                    "outcome_certainty": "known",
                    "oracle_status": "pass",
                    "oracle_id": "oracle-1",
                    "verifier_status": "pass",
                    "verifier_id": "verifier-1",
                    "change_set": ["src/a.py"],
                    "diff_artifact_path": str(diff_path),
                    "diff_sha256": hashlib.sha256(diff_path.read_bytes()).hexdigest(),
                    "evidence_links": [],
                }
                attempt_result.pop(missing_field)
                with self.assertRaisesRegex(ValueError, "change_set|diff"):
                    loop.record_attempt_result(
                        state, attempt_result, artifact_root=artifact_root
                    )

    def test_unknown_failure_class_fails_closed_inside_state_machine(self):
        state = new_bound_state("loop-1", "goal", loop.build_loop_policy(executable_intent()))
        state = loop.start_attempt(
            state,
            attempt_id="a1",
            idempotency_key="k1",
            side_effect_class="idempotent",
        )
        state = record_with_usage(
            state,
            failed_result(failure_class="typo-product-bgu"),
        )
        self.assertEqual(state["status"], "needs_user_decision")

    def test_failure_fingerprint_ignores_timestamps_and_artifact_paths(self):
        left = {
            "failure_class": "test-failure",
            "error_code": "ASSERT_X",
            "oracle_id": "oracle-1",
            "diff_hash": "abc",
            "timestamp": "2026-01-01T00:00:00Z",
            "evidence_links": ["artifact://one"],
        }
        right = dict(left, timestamp="2027-01-01T00:00:00Z", evidence_links=["artifact://two"])
        self.assertEqual(loop.stable_failure_fingerprint(left), loop.stable_failure_fingerprint(right))

    def test_progress_due_after_thirty_seconds(self):
        state = new_bound_state("loop-1", "goal", loop.build_loop_policy(executable_intent()))
        started = datetime.now(timezone.utc) - timedelta(seconds=31)
        state = loop.start_attempt(
            state,
            attempt_id="a1",
            idempotency_key="k1",
            side_effect_class="readonly",
            started_at=started.isoformat(),
        )
        self.assertTrue(loop.progress_update_due(state, datetime.now(timezone.utc).isoformat()))

    def test_state_persistence_is_artifact_bounded_atomic_and_hash_checked(self):
        with tempfile.TemporaryDirectory() as tmp:
            artifact_root = Path(tmp) / "artifacts"
            state_path = artifact_root / "loops" / "loop-1.json"
            state = new_bound_state("loop-1", "goal", loop.build_loop_policy(executable_intent()))
            loop.save_loop_state(state_path, state, artifact_root)
            loaded = loop.load_loop_state(state_path, artifact_root)
            self.assertEqual(loaded["loop_id"], "loop-1")
            self.assertEqual(loop.validate_loop_state(loaded, SCHEMA_PATH), [])
            with self.assertRaisesRegex(ValueError, "outside artifact root"):
                loop.save_loop_state(Path(tmp) / "escape.json", state, artifact_root)
            raw = json.loads(state_path.read_text(encoding="utf-8"))
            raw["goal"] = "tampered"
            state_path.write_text(json.dumps(raw), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                loop.load_loop_state(state_path, artifact_root)


if __name__ == "__main__":
    unittest.main()
