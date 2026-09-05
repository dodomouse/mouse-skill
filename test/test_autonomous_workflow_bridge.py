#!/usr/bin/env python3
# Generated working copy: test/test_autonomous_workflow_bridge.py
"""Source of truth for Wizard/runtime bounded-recovery integration tests."""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "wuyong-workflow-runtime" / "scripts" / "autonomous_workflow_bridge.py"
INTENT_SCHEMA_PATH = (
    ROOT / "wuyong-workflow-runtime" / "templates" / "wizard-workflow-intent.schema.json"
)


def load_module():
    spec = importlib.util.spec_from_file_location(
        "wuyong_autonomous_workflow_bridge", MODULE_PATH
    )
    if spec is None or spec.loader is None:
        raise AssertionError(f"cannot import {MODULE_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


AUTHORITY_KEY = "test-only-autonomous-authority-key-32-bytes"
os.environ["WUYONG_AUTONOMOUS_AUTHORITY_KEY"] = AUTHORITY_KEY
RUNNER_KEY_FIXTURE = json.loads(
    (ROOT / "test" / "fixtures" / "autonomous-runner-rsa-key.json").read_text(
        encoding="utf-8"
    )
)
os.environ["WUYONG_RUNNER_TELEMETRY_PUBLIC_KEY"] = (
    f"rsa-v1:{RUNNER_KEY_FIXTURE['n']}:{RUNNER_KEY_FIXTURE['e']}"
)
os.environ.pop("WUYONG_RUNNER_TELEMETRY_AUTHORITY_KEY", None)
bridge = load_module()


def trusted_recovery_base(
    admission_contract: dict,
    task_intent: dict,
    *,
    instruction_digest: str = "d" * 64,
) -> dict:
    """Register the exact canonical Wizard and Policy objects used by the test."""

    task_intent["workflow_state_present"] = True
    task_intent["route_modifier"] = "bounded-recovery"
    task_intent.setdefault(
        "readonly", not bool(admission_contract.get("allowed_writes"))
    )
    base_bridge = bridge._load_module(
        f"wuyong_test_workflow_wizard_{instruction_digest[0]}",
        bridge.BASE_BRIDGE_PATH,
    )
    canonical_decision = base_bridge.workflow_control_decision(
        admission_contract, task_intent
    )
    base = {
        "workflow_control_decision": canonical_decision,
        "work_units": [{"resource_class": "verification"}],
    }
    policy = bridge._policy_engine_module()
    authorization = policy.AuthorizationContext(
        authorized_actions=frozenset({"context_write"}),
        authorization_source="explicit_current_user_request",
        instruction_sha256=instruction_digest,
    )
    bridge.register_trusted_recovery_admission(
        base,
        task_intent,
        admission_contract,
        authorization,
    )
    return base


def contract() -> dict:
    return {
        "admission_id": "admission-1",
        "primary_goal": "deliver final goal",
        "primary_output": "patch",
        "allowed_reads": ["src/**", "test/**"],
        "allowed_writes": ["src/**", "test/**"],
        "allowed_files": ["src/a.py", "test/test_a.py"],
        "no_touch": [".git/**"],
        "max_change_budget": 10,
        "implementation_root": str(ROOT.resolve()),
        "execution_cwd": str(ROOT.resolve()),
        "verification_command": [str(Path(sys.executable).resolve()), "test/test_a.py"],
        "done_when": ["tests pass"],
        "stop_when": ["circuit opens"],
        "evidence_required": ["test output"],
        "policy_decision": {
            "decision": "allow",
            "decision_id": "policy-1",
            "allowed_actions": ["execute-work-unit", "bounded-recovery"],
        },
        "verifier_contract": {"status": "pass", "verifier_id": "verifier-1"},
        "test_oracle_contract": {"status": "pass", "oracle_id": "oracle-1"},
        "budget_envelope": {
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
        },
    }


def intent(**updates) -> dict:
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


class AutonomousWorkflowBridgeTests(unittest.TestCase):
    def test_missing_explicit_budget_gets_host_safety_default(self):
        without_budget = contract()
        without_budget.pop("budget_envelope")
        selected_intent = intent()
        base = trusted_recovery_base(without_budget, selected_intent)
        decision = bridge.enrich_route_decision(base, selected_intent, without_budget)
        self.assertEqual(decision["automatic_loop_decision"]["status"], "admitted")
        strategy = decision["recovery_strategy"]
        self.assertEqual(strategy["budget_origin"], "host_safety_default")
        self.assertEqual(strategy["budget_semantics"], "pause_replan")
        self.assertEqual(
            strategy["budget_envelope"]["budget_origin"],
            "host_safety_default",
        )
        self.assertTrue(
            strategy["budget_envelope"]["budget_binding_time_utc"].endswith("+00:00")
        )
        self.assertNotIn("budget_envelope", without_budget)

    def test_future_caller_clock_is_rejected(self):
        attack = contract()
        attack.pop("budget_envelope")
        attack["host_binding_time_utc"] = "2098-01-02T03:04:05+00:00"
        rejected = bridge.enrich_route_decision({}, intent(), attack)
        self.assertEqual(rejected["automatic_loop_decision"]["status"], "not-admitted")
        self.assertIn(
            "budget_materialization",
            rejected["automatic_loop_decision"]["missing_or_blocked"],
        )
        self.assertIn(
            "caller-supplied host_binding_time_utc is forbidden",
            rejected["automatic_loop_decision"]["budget_materialization_error"],
        )

    def test_missing_host_key_still_fails_closed_with_materialized_budget(self):
        without_budget = contract()
        without_budget.pop("budget_envelope")
        with mock.patch.dict(os.environ, {"WUYONG_AUTONOMOUS_AUTHORITY_KEY": ""}):
            decision = bridge.enrich_route_decision({}, intent(), without_budget)
        self.assertEqual(decision["automatic_loop_decision"]["status"], "not-admitted")
        self.assertIn(
            "host_authority_key",
            decision["automatic_loop_decision"]["missing_or_blocked"],
        )

    def test_unbound_explicit_envelope_gets_default_recovery_strategy(self):
        supplied = contract()
        selected_intent = intent()
        base = trusted_recovery_base(supplied, selected_intent)
        enriched = bridge.enrich_route_decision(
            base,
            selected_intent,
            supplied,
        )
        self.assertEqual(enriched["automatic_loop_decision"]["status"], "admitted")
        self.assertEqual(
            enriched["automatic_loop_decision"]["bundled_producer_status"],
            "host_capability_required",
        )
        self.assertEqual(
            enriched["automatic_loop_decision"]["runnable_scope"],
            "contract-state-machine-only",
        )
        strategy = enriched["recovery_strategy"]
        self.assertEqual(strategy["mode"], "managed-bounded-autonomous")
        self.assertEqual(strategy["max_iterations"], 10)
        self.assertEqual(strategy["threshold_semantics"], "advisory-recovery-signals")
        self.assertIsNone(strategy["user_iteration_budget"])
        self.assertIn(
            "unknown-non-idempotent-external-outcome",
            strategy["hard_stop_conditions"],
        )
        self.assertTrue(strategy["default_continue"])
        self.assertFalse(strategy["automatic_execution"])
        self.assertEqual(strategy["execution_authority"], "wuyong-workflow-runtime")
        self.assertEqual(strategy["completion_authority"], "Verification Gate")
        self.assertEqual(strategy["budget_origin"], "host_safety_default")
        self.assertEqual(strategy["budget_semantics"], "pause_replan")
        self.assertEqual(supplied["budget_envelope"]["budget_origin"], "user_explicit")

    def test_direct_execution_does_not_materialize_managed_recovery_budget(self):
        direct_contract = contract()
        direct_contract.pop("budget_envelope")
        enriched = bridge.enrich_route_decision(
            {"workflow_control_decision": "control-only"},
            intent(autonomous_execution_requested=False),
            direct_contract,
        )
        self.assertEqual(enriched["recovery_strategy"]["mode"], "disabled")
        self.assertNotIn("budget_envelope", enriched["recovery_strategy"])
        self.assertNotIn("budget_envelope", direct_contract)

    def test_bounded_recovery_modifier_uses_the_canonical_runtime(self):
        normalized = intent(route_modifier="bounded-recovery")
        selected_contract = contract()
        base = trusted_recovery_base(selected_contract, normalized)
        enriched = bridge.enrich_route_decision(base, normalized, selected_contract)
        strategy = enriched["recovery_strategy"]
        self.assertEqual(strategy["mode"], "managed-bounded-autonomous")
        self.assertEqual(strategy["max_iterations"], 10)
        self.assertNotIn("legacy_reader_unchanged", strategy)
        self.assertNotIn("legacy-explicit-loop-facade", json.dumps(enriched))

    def test_readonly_intent_is_normalized_from_existing_wizard_evidence(self):
        readonly_contract = contract()
        readonly_contract["allowed_writes"] = []
        readonly_contract["allowed_files"] = []
        readonly_contract.pop("test_oracle_contract")
        readonly_intent = {
            "task_kind": "code-analysis",
            "readonly": True,
            "user_requested_workflow": True,
        }
        base = trusted_recovery_base(readonly_contract, readonly_intent)
        enriched = bridge.enrich_route_decision(base, readonly_intent, readonly_contract)
        self.assertEqual(enriched["automatic_loop_decision"]["status"], "admitted")
        self.assertEqual(
            enriched["automatic_loop_decision"]["activation_source"],
            "final-goal-default-auto",
        )

    def test_v2_intent_fields_are_declared_in_existing_schema(self):
        schema = json.loads(INTENT_SCHEMA_PATH.read_text(encoding="utf-8"))
        properties = schema["properties"]
        for field in (
            "final_goal_provided",
            "autonomous_execution_requested",
            "independent_verifier_available",
            "loop_policy",
            "max_iterations",
            "no_progress_limit",
            "same_failure_limit",
            "user_iteration_budget",
            "loop_depth",
        ):
            self.assertIn(field, properties)

    def test_recoverable_failure_is_loop_input_not_completion(self):
        decision = bridge.classify_recovery_failure(
            {
                "attempt_outcome": "failed",
                "outcome_certainty": "known",
                "failure_class": "test-failure",
            }
        )
        self.assertEqual(decision["status"], "recoverable")
        self.assertEqual(decision["next_action"], "record-attempt-and-evaluate-circuit")
        self.assertFalse(decision["completion_claim_allowed"])

    def test_unknown_outcome_requires_reconciliation_before_replay(self):
        decision = bridge.classify_recovery_failure(
            {
                "attempt_outcome": "timeout",
                "outcome_certainty": "unknown",
                "failure_class": "transport",
            }
        )
        self.assertEqual(decision["status"], "reconciliation-required")
        self.assertFalse(decision["replay_allowed"])

    def test_policy_security_publish_and_user_decision_are_not_recoverable(self):
        for failure_class in (
            "policy-blocked",
            "path-boundary",
            "security-review",
            "needs-user-decision",
            "credential-mutation",
            "git-publish",
        ):
            with self.subTest(failure_class=failure_class):
                decision = bridge.classify_recovery_failure(
                    {
                        "attempt_outcome": "failed",
                        "outcome_certainty": "known",
                        "failure_class": failure_class,
                    }
                )
                self.assertEqual(decision["status"], "not-recoverable")
                self.assertFalse(decision["replay_allowed"])

    def test_unknown_failure_class_blocks_but_known_local_non_idempotent_replans(self):
        unknown = bridge.classify_recovery_failure(
            {
                "attempt_outcome": "failed",
                "outcome_certainty": "known",
                "failure_class": "typo-product-bgu",
                "side_effect_class": "idempotent",
            }
        )
        self.assertEqual(unknown["status"], "not-recoverable")
        self.assertFalse(unknown["replay_allowed"])
        non_idempotent = bridge.classify_recovery_failure(
            {
                "attempt_outcome": "failed",
                "outcome_certainty": "known",
                "failure_class": "test-failure",
                "side_effect_class": "non-idempotent",
            }
        )
        self.assertEqual(non_idempotent["status"], "recoverable")
        self.assertTrue(non_idempotent["replay_allowed"])
        self.assertEqual(
            non_idempotent["next_action"],
            "change-hypothesis-and-replan-known-local-failure",
        )

    def test_blocked_admission_does_not_rewrite_base_route(self):
        blocked_contract = contract()
        blocked_contract["policy_decision"] = {"decision": "block"}
        base = {"workflow_control_decision": "blocked", "reason": "policy"}
        enriched = bridge.enrich_route_decision(base, intent(), blocked_contract)
        self.assertEqual(enriched["workflow_control_decision"], "blocked")
        self.assertEqual(enriched["automatic_loop_decision"]["status"], "blocked")
        self.assertEqual(enriched["recovery_strategy"]["mode"], "disabled")


if __name__ == "__main__":
    unittest.main()
# Projection regression: admission JSON is untrusted; caller Host clocks are rejected, unbound explicit envelopes become Host defaults, Direct stays unmaterialized, and sealed-state resume reuse is covered by the loop runtime test.
