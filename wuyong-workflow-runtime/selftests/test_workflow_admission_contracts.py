#!/usr/bin/env python3
"""Regression tests for wizard workflow admission and intent schema."""

from __future__ import annotations

import importlib.util
import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
BRIDGE_PATH = ROOT / "wuyong-workflow-runtime" / "scripts" / "workflow_wizard_bridge.py"
SCHEMA_PATH = ROOT / "wuyong-workflow-runtime" / "templates" / "wizard-workflow-intent.schema.json"
SCHEMA_SOURCE_PATH = SCHEMA_PATH.with_suffix(SCHEMA_PATH.suffix + ".source")


def load_bridge():
    spec = importlib.util.spec_from_file_location("workflow_wizard_bridge", BRIDGE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {BRIDGE_PATH}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


BRIDGE = load_bridge()


def policy_allow() -> dict[str, str]:
    return {"decision": "allow"}


def oracle_pass() -> dict[str, str]:
    return {"status": "pass"}


def readonly_slice() -> dict[str, object]:
    return {
        "slice_id": "slice-readonly",
        "primary_goal": "inspect one scope",
        "primary_output": "report",
        "allowed_reads": ["src/a.py"],
        "allowed_writes": [],
        "allowed_files": [],
        "no_touch": [".git"],
        "max_change_budget": "readonly",
        "verification_command": "py -3 -m compileall src",
        "done_when": "the bounded inspection report is complete",
        "stop_when": "the path boundary is exceeded",
        "evidence_required": ["inspection findings"],
    }


def write_slice() -> dict[str, object]:
    return {
        "slice_id": "slice-write",
        "primary_goal": "change one bounded behavior",
        "primary_output": "patch",
        "allowed_reads": ["src/a.py", "test/a_test.py"],
        "allowed_writes": ["src/a.py", "test/a_test.py"],
        "allowed_files": ["src/a.py", "test/a_test.py"],
        "no_touch": [".git", "codex_artifact"],
        "max_change_budget": "two files",
        "verification_command": "py -3 test/a_test.py",
        "done_when": "the regression test passes",
        "stop_when": "scope or verification fails",
        "evidence_required": ["RED output", "GREEN output"],
    }


class WorkflowAdmissionContractTests(unittest.TestCase):
    def test_readonly_code_analysis_requires_allowed_reads(self) -> None:
        slice_contract = readonly_slice()
        slice_contract.pop("allowed_reads")

        decision = BRIDGE.workflow_control_decision(
            slice_contract,
            {"task_kind": "code-analysis", "readonly": True, "policy_decision": policy_allow()},
        )

        self.assertIsNotNone(decision)
        self.assertEqual(decision["status"], "blocked")
        self.assertIn("allowed_reads", decision["missing_boundaries"])
        self.assertFalse(decision["workflow_control_execution_ready"])

    def test_small_task_requires_complete_write_boundary(self) -> None:
        slice_contract = write_slice()
        for field in ("allowed_writes", "max_change_budget", "done_when", "stop_when", "evidence_required"):
            slice_contract.pop(field)

        decision = BRIDGE.workflow_control_decision(
            slice_contract,
            {
                "task_kind": "small-task",
                "policy_decision": policy_allow(),
                "test_oracle_contract": oracle_pass(),
            },
        )

        self.assertIsNotNone(decision)
        self.assertEqual(decision["status"], "blocked")
        self.assertTrue(
            {"allowed_writes", "max_change_budget", "done_when", "stop_when", "evidence_required"}
            <= set(decision["missing_boundaries"])
        )
        self.assertFalse(decision["workflow_control_execution_ready"])

    def test_policy_decision_is_required_for_executable_routes(self) -> None:
        decision = BRIDGE.workflow_control_decision(
            readonly_slice(),
            {"task_kind": "code-analysis", "readonly": True},
        )

        self.assertIsNotNone(decision)
        self.assertEqual(decision["status"], "blocked")
        self.assertIn("policy_decision", decision["missing_boundaries"])
        self.assertFalse(decision["workflow_control_execution_ready"])

    def test_test_oracle_is_required_for_behavior_writes(self) -> None:
        decision = BRIDGE.workflow_control_decision(
            write_slice(),
            {"task_kind": "small-task", "policy_decision": policy_allow()},
        )

        self.assertIsNotNone(decision)
        self.assertEqual(decision["status"], "blocked")
        self.assertIn("test_oracle_contract", decision["missing_boundaries"])
        self.assertFalse(decision["workflow_control_execution_ready"])

    def test_non_allow_policy_decisions_block_execution(self) -> None:
        for policy_status in ("block", "needs_user_decision", "needs-confirmation"):
            with self.subTest(policy_status=policy_status):
                decision = BRIDGE.workflow_control_decision(
                    readonly_slice(),
                    {
                        "task_kind": "code-analysis",
                        "readonly": True,
                        "policy_decision": {"decision": policy_status},
                    },
                )

                self.assertIsNotNone(decision)
                self.assertEqual(decision["status"], "blocked")
                self.assertIn("policy_decision", decision["missing_boundaries"])
                self.assertFalse(decision["workflow_control_execution_ready"])

    def test_incomplete_test_oracle_blocks_behavior_write(self) -> None:
        decision = BRIDGE.workflow_control_decision(
            write_slice(),
            {
                "task_kind": "small-task",
                "policy_decision": policy_allow(),
                "test_oracle_contract": {"status": "incomplete"},
            },
        )

        self.assertIsNotNone(decision)
        self.assertEqual(decision["status"], "blocked")
        self.assertIn("test_oracle_contract", decision["missing_boundaries"])
        self.assertFalse(decision["workflow_control_execution_ready"])

    def test_complete_behavior_write_contract_is_execution_ready(self) -> None:
        decision = BRIDGE.workflow_control_decision(
            write_slice(),
            {
                "task_kind": "small-task",
                "policy_decision": policy_allow(),
                "test_oracle_contract": oracle_pass(),
            },
        )

        self.assertIsNotNone(decision)
        self.assertEqual(decision["status"], "control-only")
        self.assertEqual(decision["boundary_status"], "satisfied")
        self.assertTrue(decision["workflow_control_execution_ready"])

    def test_blank_startup_and_menu_are_non_executable(self) -> None:
        for task_kind in ("blank-startup", "menu"):
            with self.subTest(task_kind=task_kind):
                self.assertIsNone(BRIDGE.workflow_control_decision({}, {"task_kind": task_kind}))

    def test_intent_schema_covers_current_routes_without_requiring_menu_branch(self) -> None:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        task_kinds = set(schema["properties"]["task_kind"]["enum"])

        self.assertTrue(
            {
                "publish",
                "task-context-resume",
                "workflow-state-resume",
                "bounded-loop",
                "artifact-repair",
                "multi-wave",
                "finding-verification",
            }
            <= task_kinds
        )
        self.assertNotIn("selected_menu_branch", schema["required"])
        self.assertIn("policy_decision", schema["properties"])
        self.assertIn("test_oracle_contract", schema["properties"])
        self.assertEqual(SCHEMA_PATH.read_bytes(), SCHEMA_SOURCE_PATH.read_bytes())


if __name__ == "__main__":
    unittest.main(verbosity=2)
