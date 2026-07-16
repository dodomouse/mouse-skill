#!/usr/bin/env python3
"""Route contracts for native Codex with an optional Superpowers provider."""

from __future__ import annotations

import importlib.util
import json
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ROUTE_ENGINE = ROOT / "scripts" / "wuyong_method_route_bridge.py"


def load_module():
    spec = importlib.util.spec_from_file_location("wuyong_route_engine_provider_test", ROUTE_ENGINE)
    if spec is None or spec.loader is None:
        raise AssertionError("cannot load route engine")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


engine = load_module()


class OptionalProviderRouteContractTests(unittest.TestCase):
    def test_external_adapter_version_is_consistent_across_all_registries(self):
        module_id = "wuyong-external-capability-adapter"
        module_root = ROOT / "wuyong-task-wizard" / "internal-modules" / module_id
        expected = (module_root / "VERSION").read_text(encoding="utf-8").strip()
        capability = json.loads((module_root / "module.capability.json").read_text(encoding="utf-8"))
        source_registry = json.loads(
            (ROOT / "wuyong-task-wizard" / "internal-modules" / "registry.json").read_text(
                encoding="utf-8"
            )
        )
        generated_registry = json.loads(
            (ROOT / "registry" / "wuyong-internal-module-capabilities.json").read_text(
                encoding="utf-8"
            )
        )
        source_entry = next(item for item in source_registry["modules"] if item["module_id"] == module_id)
        generated_entry = next(
            item for item in generated_registry["modules"] if item["module_id"] == module_id
        )
        skill_map_line = next(
            line
            for line in (ROOT / "skill-map.md").read_text(encoding="utf-8").splitlines()
            if line.startswith(f"| {module_id} |")
        )

        self.assertEqual(capability["module"]["version"], expected)
        self.assertEqual(source_entry["version"], expected)
        self.assertEqual(generated_entry["version"], expected)
        self.assertIn(f"| {module_id} | {expected} |", skill_map_line)

    def test_default_bugfix_uses_native_codex_without_external_adapter(self):
        result = engine.decide_route(user_text="修复这个可复现 bug", task_intent="bugfix")
        plan = result["method_plan"]

        self.assertEqual(plan["schema_version"], "2.0")
        self.assertEqual(plan["selection_status"], "native-primary")
        self.assertEqual(plan["default_method_provider"], "native-codex")
        self.assertFalse(plan["external_provider_selected"])
        self.assertEqual(
            [item["native_module"] for item in plan["chain"]],
            ["wuyong-diagnose-loop", "wuyong-bugfix-discipline", "wuyong-verification-orchestrator"],
        )
        self.assertNotIn("wuyong-external-capability-adapter", result["optional_modules"])
        self.assertNotIn("superpowers", result["required_route_skills"])
        self.assertFalse(result["superpowers_required"])
        self.assertTrue(result["can_write_by_default"])
        self.assertEqual(result["authorization_source"], "explicit-user-engineering-request")
        self.assertFalse(result["workflow_control_required"])
        self.assertEqual(result["execution_mode"], "direct-execution")
        self.assertFalse(result["task_persistence_required"])

    def test_default_small_feature_is_direct_and_does_not_require_secondary_confirmation(self):
        result = engine.decide_route(
            user_text="实现这个小功能并补充测试",
            task_intent="small-task",
        )

        self.assertTrue(result["can_write_by_default"])
        self.assertEqual(result["authorization_scope"], "current-repository-only")
        self.assertFalse(result["additional_user_confirmation_required"])
        self.assertFalse(result["workflow_control_required"])
        self.assertFalse(result["task_persistence_required"])
        self.assertNotIn("wuyong-workflow-runtime", result["required_route_skills"])

    def test_readonly_analysis_is_direct_and_artifact_free(self):
        result = engine.decide_route(
            user_text="分析这个仓库的架构问题",
            task_intent="code-analysis",
        )

        self.assertEqual(result["execution_mode"], "direct-execution")
        self.assertFalse(result["workflow_control_required"])
        self.assertFalse(result["task_persistence_required"])
        self.assertEqual(result["policy_decision"], {
            "decision": "allow",
            "authorization_source": "explicit-user-engineering-request",
            "scope": "current-repository-only",
        })
        self.assertEqual(result["method_plan"]["selection_status"], "native-primary")

    def test_explicit_superpowers_request_selects_optional_adapter(self):
        result = engine.decide_route(
            user_text="使用 Superpowers 修复这个 bug",
            task_intent="bugfix",
        )
        plan = result["method_plan"]

        self.assertEqual(plan["selection_status"], "external-selected")
        self.assertEqual(plan["provider_id"], "superpowers")
        self.assertTrue(plan["external_provider_selected"])
        self.assertEqual(plan["unavailable_policy"], "native-fallback")
        self.assertIn("wuyong-external-capability-adapter", result["optional_modules"])
        self.assertNotIn("superpowers", result["required_route_skills"])
        self.assertFalse(result["superpowers_required"])

    def test_strict_superpowers_request_can_block_if_provider_is_unavailable(self):
        result = engine.decide_route(
            user_text="必须使用 Superpowers，否则不要继续修复这个 bug",
            task_intent="bugfix",
        )

        self.assertEqual(result["method_plan"]["selection_status"], "external-selected")
        self.assertEqual(result["method_plan"]["unavailable_policy"], "block")

    def test_explicit_commit_and_push_are_authorized_once_by_original_request(self):
        result = engine.decide_route(user_text="验证后提交并 push")

        self.assertEqual(result["primary_route_id"], "publish.push")
        self.assertEqual(result["status"], "ok")
        self.assertTrue(result["can_commit_by_default"])
        self.assertTrue(result["can_push_by_default"])
        self.assertFalse(result["additional_user_confirmation_required"])
        self.assertIn("Verification Gate", result["approval_gates"])
        self.assertIn("force push", result["blocked_actions"])

    def test_method_plan_retains_native_governance_and_verification_authority(self):
        result = engine.decide_route(user_text="修复 bug", task_intent="bugfix")
        overrides = result["method_plan"]["wuyong_overrides"]
        self.assertIn("risk-driven Policy Decision", overrides)
        self.assertIn("Path Boundary", overrides)
        self.assertIn("lightweight Test Oracle", overrides)
        self.assertIn("Verification Gate completion authority", overrides)
        self.assertIn("no implicit commit/push/branch/worktree", overrides)


if __name__ == "__main__":
    unittest.main(verbosity=2)
