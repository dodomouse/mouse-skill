#!/usr/bin/env python3
"""Additive route contract for Superpowers as the primary method provider."""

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


class SuperpowersRouteContractTests(unittest.TestCase):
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

    def test_bugfix_route_has_exact_external_primary_method_chain_and_adapter(self):
        result = engine.decide_route(user_text="修复这个可复现 bug", task_intent="bugfix")
        plan = result["method_plan"]
        self.assertEqual(plan["schema_version"], "1.0")
        self.assertEqual(plan["mode"], "external-primary")
        self.assertTrue(all(item["invocation_status"] == "host-resolution-required" for item in plan["chain"]))
        self.assertEqual(
            [item["provider_skill"] for item in plan["chain"]],
            [
                "superpowers:systematic-debugging",
                "superpowers:test-driven-development",
                "superpowers:verification-before-completion",
            ],
        )
        self.assertEqual(
            [item["fallback_module"] for item in plan["chain"]],
            ["wuyong-diagnose-loop", "wuyong-tdd-slice", "wuyong-verification-orchestrator"],
        )
        self.assertIn("wuyong-external-capability-adapter", result["optional_modules"])
        self.assertIn("superpowers", result["required_route_skills"])

    def test_method_plan_retains_wuyong_policy_and_publish_overrides(self):
        result = engine.decide_route(user_text="修复 bug", task_intent="bugfix")
        overrides = result["method_plan"]["wuyong_overrides"]
        self.assertIn("Policy Decision", overrides)
        self.assertIn("Path Boundary", overrides)
        self.assertIn("Test Oracle Contract", overrides)
        self.assertIn("Verification Gate completion authority", overrides)
        self.assertIn("no implicit commit/push/branch/worktree", overrides)

    def test_non_executable_healthcheck_does_not_fabricate_provider_use(self):
        result = engine.decide_route(user_text="做健康检查", task_intent="healthcheck")
        plan = result["method_plan"]
        self.assertEqual(plan["mode"], "not-required")
        self.assertEqual(plan["chain"], [])
        self.assertEqual(plan["execution_claim"], "not_executed")


if __name__ == "__main__":
    unittest.main()
