#!/usr/bin/env python3
"""Managed admission regression tests; no task-planning methodology."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
BRIDGE_PATH = ROOT / "wuyong-workflow-runtime" / "scripts" / "workflow_wizard_bridge.py"
SCHEMA_PATH = ROOT / "wuyong-workflow-runtime" / "templates" / "wizard-workflow-intent.schema.json"


def load_bridge():
    spec = importlib.util.spec_from_file_location("workflow_wizard_bridge_test", BRIDGE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {BRIDGE_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


BRIDGE = load_bridge()


def admission(*, write: bool = False) -> dict[str, object]:
    value: dict[str, object] = {
        "admission_id": "admission-selftest",
        "primary_goal": "validate managed workflow admission",
        "primary_output": "validated runtime state",
        "allowed_reads": ["src", "tests"],
        "allowed_writes": ["src", "tests"] if write else [],
        "allowed_files": ["src", "tests"] if write else [],
        "no_touch": [".git", "codex_context"],
        "max_change_budget": "two files" if write else "readonly",
        "verification_command": "py -3 -m unittest",
        "done_when": "Verification Gate accepts",
        "stop_when": "scope or verification fails",
        "evidence_required": ["exit code", "artifact links"],
        "policy_decision": {"decision": "allow"},
        "status": "pending",
    }
    if write:
        value["test_oracle_contract"] = {"status": "pass"}
    return value


def work_unit(unit_id: str = "wu-one", *, depends_on: list[str] | None = None) -> dict[str, object]:
    return {
        "work_unit_id": unit_id,
        "depends_on": list(depends_on or []),
        "allowed_paths": ["src"],
        "acceptance": ["behavior is verified"],
        "verification": ["test command passes"],
        "ownership": f"owner-{unit_id}",
        "budget": {"max_files": 1},
        "resource_class": "readonly",
    }


def route_packet() -> dict[str, object]:
    return {
        "status": "ok",
        "primary_route_id": "managed-workflow",
        "execution_mode": "managed-workflow",
        "workflow_control_required": True,
        "task_persistence_required": True,
        "runtime_artifacts": "project-local-on-admission",
        "policy_decision": {
            "decision": "allow",
            "authorization_source": "explicit-user-engineering-request",
            "scope": "current-repository-only",
        },
        "required_route_skills": ["wuyong-workflow-runtime"],
        "can_write_by_default": False,
    }


class WorkflowAdmissionContractTests(unittest.TestCase):
    def test_direct_execution_is_control_only_and_zero_persistence(self) -> None:
        decision = BRIDGE.workflow_control_decision(
            admission(write=True),
            {
                "task_kind": "small-task",
                "readonly": False,
                "policy_decision": {"decision": "allow"},
                "test_oracle_contract": {"status": "pass"},
            },
        )
        self.assertEqual(decision["status"], "control-only")
        self.assertFalse(decision["artifact_persistence_required"])
        self.assertEqual(decision["materialized_work_units"], [])

    def test_explicit_workflow_without_model_units_fails_closed(self) -> None:
        decision = BRIDGE.workflow_control_decision(
            admission(),
            {
                "task_kind": "code-analysis",
                "readonly": True,
                "user_requested_workflow": True,
                "policy_decision": {"decision": "allow"},
            },
        )
        self.assertEqual(decision["status"], "blocked")
        self.assertIn("materialized_work_units", decision["missing_boundaries"])
        self.assertFalse(decision["artifact_persistence_required"])

    def test_bounded_recovery_without_model_units_fails_closed(self) -> None:
        decision = BRIDGE.workflow_control_decision(
            admission(write=True),
            {
                "task_kind": "bounded-loop",
                "readonly": False,
                "route_modifier": "bounded-recovery",
                "policy_decision": {"decision": "allow"},
                "test_oracle_contract": {"status": "pass"},
            },
        )
        self.assertEqual(decision["status"], "blocked")
        self.assertIn("materialized_work_units", decision["missing_boundaries"])

    def test_model_units_are_validated_not_generated(self) -> None:
        supplied = [work_unit("wu-a"), work_unit("wu-b", depends_on=["wu-a"])]
        decision = BRIDGE.workflow_control_decision(
            admission(),
            {
                "task_kind": "code-analysis",
                "readonly": True,
                "user_requested_workflow": True,
                "policy_decision": {"decision": "allow"},
                "materialized_work_units": supplied,
            },
        )
        self.assertEqual(decision["status"], "contract-required")
        self.assertEqual(decision["materialized_work_units"], supplied)
        self.assertTrue(decision["artifact_persistence_required"])

    def test_bounded_recovery_with_units_enters_full_runtime(self) -> None:
        decision = BRIDGE.workflow_control_decision(
            admission(write=True),
            {
                "task_kind": "bounded-loop",
                "readonly": False,
                "route_modifier": "bounded-recovery",
                "policy_decision": {"decision": "allow"},
                "test_oracle_contract": {"status": "pass"},
                "materialized_work_units": [work_unit()],
            },
        )
        self.assertEqual(decision["status"], "full-runtime")
        self.assertTrue(decision["foundation_required"])

    def test_resume_bound_to_canonical_state_may_restore_units(self) -> None:
        decision = BRIDGE.workflow_control_decision(
            admission(),
            {
                "task_kind": "workflow-state-resume",
                "readonly": True,
                "workflow_state_present": True,
                "policy_decision": {"decision": "allow"},
            },
        )
        self.assertEqual(decision["status"], "full-runtime")
        self.assertNotIn("materialized_work_units", decision["missing_boundaries"])

    def test_invalid_dependency_is_blocked(self) -> None:
        decision = BRIDGE.workflow_control_decision(
            admission(),
            {
                "task_kind": "code-analysis",
                "readonly": True,
                "user_requested_workflow": True,
                "policy_decision": {"decision": "allow"},
                "materialized_work_units": [work_unit(depends_on=["missing"])],
            },
        )
        self.assertEqual(decision["status"], "blocked")
        self.assertIn("materialized_work_units", decision["missing_boundaries"])
        self.assertIn("dependencies are invalid", decision["work_unit_validation_error"])

    def test_policy_and_write_oracle_fail_closed(self) -> None:
        write_admission = admission(write=True)
        write_admission.pop("test_oracle_contract")
        blocked = BRIDGE.workflow_control_decision(
            write_admission,
            {
                "task_kind": "small-task",
                "readonly": False,
                "user_requested_workflow": True,
                "policy_decision": {"decision": "block"},
                "materialized_work_units": [work_unit()],
            },
        )
        self.assertEqual(blocked["status"], "blocked")
        self.assertIn("policy_decision", blocked["missing_boundaries"])
        self.assertIn("test_oracle_contract", blocked["missing_boundaries"])

    def test_checkpoint_binding_is_secure_and_legacy_fields_are_isolated(self) -> None:
        with tempfile.TemporaryDirectory() as temp_root:
            root = Path(temp_root).resolve()
            admission_path = root / "admission.json"
            intent_path = root / "intent.json"
            route_path = root / "route.json"
            admission_path.write_text(json.dumps(admission()), encoding="utf-8")
            intent_path.write_text(
                json.dumps({
                    "task_kind": "code-analysis",
                    "readonly": True,
                    "user_requested_workflow": True,
                    "policy_decision": {"decision": "allow"},
                    "materialized_work_units": [work_unit()],
                }),
                encoding="utf-8",
            )
            route_path.write_text(json.dumps(route_packet()), encoding="utf-8")
            proc = subprocess.run(
                [
                    sys.executable, "-X", "utf8", str(BRIDGE_PATH), "--format", "json", "admit-route",
                    "--admission-contract", str(admission_path),
                    "--intent", str(intent_path),
                    "--route-packet", str(route_path),
                    "--implementation-root", str(root),
                    "--project-slug", "mouse-skill",
                    "--task-id", "task-secure",
                ],
                cwd=ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                encoding="utf-8", errors="strict",
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            payload = json.loads(proc.stdout)
            binding = payload["checkpoint_admission"]
            self.assertEqual(binding["slice_id"], "admission-selftest")
            self.assertEqual(len(binding["slice_contract_sha256"]), 64)
            self.assertNotIn("slice_id", payload["workflow_control_decision"])

    def test_checkpoint_route_uses_current_managed_policy_contract(self) -> None:
        current = route_packet()
        self.assertEqual(
            BRIDGE._validate_checkpoint_route_packet(current),
            "managed-workflow",
        )
        for retired in (
            "execution_decision",
            "required_contract_fields",
            "workflow_control_gate_status",
            "authorization_source",
            "authorization_scope",
        ):
            self.assertNotIn(retired, current)

        invalid_cases: dict[str, dict[str, object]] = {}
        blocked_policy = json.loads(json.dumps(current))
        blocked_policy["policy_decision"]["decision"] = "block"
        invalid_cases["blocked-policy"] = blocked_policy
        wrong_policy_source = json.loads(json.dumps(current))
        wrong_policy_source["policy_decision"]["authorization_source"] = "caller-claim"
        invalid_cases["wrong-policy-source"] = wrong_policy_source
        missing_runtime = json.loads(json.dumps(current))
        missing_runtime["required_route_skills"] = []
        invalid_cases["missing-runtime"] = missing_runtime
        invalid_write_flag = json.loads(json.dumps(current))
        invalid_write_flag["can_write_by_default"] = "false"
        invalid_cases["invalid-write-flag"] = invalid_write_flag
        direct_mode = json.loads(json.dumps(current))
        direct_mode["execution_mode"] = "direct-execution"
        invalid_cases["direct-mode"] = direct_mode

        for label, invalid in invalid_cases.items():
            with self.subTest(label=label):
                with self.assertRaises(ValueError):
                    BRIDGE._validate_checkpoint_route_packet(invalid)

    def test_schema_and_cli_have_no_retired_methodology(self) -> None:
        schema_text = SCHEMA_PATH.read_text(encoding="utf-8")
        for retired in (
            "selected_menu_branch", "user_requested_tournament", "preferred_pattern",
            "user_requested_ref_analysis",
        ):
            self.assertNotIn(retired, schema_text)
        help_result = subprocess.run(
            [sys.executable, "-X", "utf8", str(BRIDGE_PATH), "--help"],
            cwd=ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            encoding="utf-8", errors="strict",
            check=False,
        )
        self.assertEqual(help_result.returncode, 0)
        self.assertIn("admit-route", help_result.stdout)
        self.assertIn("classify-route", help_result.stdout)
        self.assertNotIn("compile", help_result.stdout)
        self.assertNotIn("pattern", help_result.stdout)


if __name__ == "__main__":
    unittest.main()
