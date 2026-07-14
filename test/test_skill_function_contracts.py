#!/usr/bin/env python3
"""Contract matrix for all discoverable Wuyong skills."""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "wuyong-skill-versions.md"
INTERNAL_REGISTRY = ROOT / "wuyong-task-wizard" / "internal-modules" / "registry.json"


REQUIRED_SKILLS = (
    "wuyong-task-wizard",
    "wuyong-habit-ultra",
    "wuyong-code-map",
    "wuyong-business-map",
    "wuyong-workflow-runtime",
    "wuyong-optimize-test",
    "wuyong-loop-task",
    "wuyong-check-version",
)

REQUIRED_INTERNAL_MODULES = (
    "wuyong-habit",
    "wuyong-task-context",
    "wuyong-habit-lite",
    "wuyong-habit-full",
    "wuyong-chrome-access",
    "wuyong-runtime-execution",
)

SKILL_CONTRACTS = {
    "wuyong-task-wizard": {
        "intent_terms": ("任务入口", "Instruction Analysis", "Slice Contract"),
        "gate_terms": ("Execution Gate", "Verification Gate", "Policy Decision"),
        "forbidden_terms": ("force push", "自动 commit", "public menu removed"),
        "evidence_terms": ("verification_command", "evidence", "Result Status"),
    },
    "wuyong-habit-ultra": {
        "intent_terms": ("canonical", "profile=ultra", "strong delegation intent"),
        "gate_terms": ("Downshift Record", "Agent Pool Continuity Gate", "host_capability_required"),
        "forbidden_terms": ("role-only", "Supervisor"),
        "evidence_terms": ("runtime_agent_id", "spawn_call_id", "evidence"),
    },
    "wuyong-code-map": {
        "intent_terms": ("代码地图", "code-map", "graph"),
        "gate_terms": ("只读", "验证", "allowed"),
        "forbidden_terms": ("AI 推断", "raw evidence", "不得单独升级"),
        "evidence_terms": ("source", "evidence", "graph"),
    },
    "wuyong-business-map": {
        "intent_terms": ("业务地图", "source registry", "claim-source"),
        "gate_terms": ("Policy Decision", "explicit authorization", "verification"),
        "forbidden_terms": ("unsourced claims", "login-only", "write target knowledge base without explicit authorization"),
        "evidence_terms": ("source registry", "claim", "evidence"),
    },
    "wuyong-workflow-runtime": {
        "intent_terms": ("Workflow Runtime Contract", "work_units", "wuyong-runtime-foundation"),
        "gate_terms": ("Verification Gate", "Downshift", "host_capability_required"),
        "forbidden_terms": ("Supervisor", "role checklist", "force push"),
        "evidence_terms": ("runtime_agent_id", "spawn_call_id", "evidence"),
    },
    "wuyong-optimize-test": {
        "intent_terms": ("Test Co-change", "test-manifest", "regression"),
        "gate_terms": ("strict", "Verification Gate", "waiver"),
        "forbidden_terms": ("fabricated", "claim pass", "raw evidence"),
        "evidence_terms": ("test", "manifest", "evidence"),
    },
    "wuyong-loop-task": {
        "intent_terms": ("Loop Task", "maker/checker", "workflow-runtime"),
        "gate_terms": ("budget", "verification", "human checkpoint"),
        "forbidden_terms": ("automatic execution", "Supervisor", "force push"),
        "evidence_terms": ("worker result", "evidence", "state"),
    },
    "wuyong-check-version": {
        "intent_terms": ("superpowers", "cli-anything", "ralph-codex"),
        "gate_terms": ("upstream_unreachable", "not_installed", "upgrade_hint"),
        "forbidden_terms": ("automatic upgrade", "git pull", "vendor third-party"),
        "evidence_terms": ("local_head", "remote_head", "status"),
    },
}

INTERNAL_MODULE_CONTRACTS = {
    "wuyong-task-context": {
        "intent_terms": ("任务上下文", "task", "resume"),
        "gate_terms": ("lease", "runtime roots", "format json"),
        "forbidden_terms": ("raw evidence", "force push", "自动"),
        "evidence_terms": ("task", "run", "resume"),
    },
    "wuyong-habit": {
        "intent_terms": ("canonical", "profile", "adaptive concurrency"),
        "gate_terms": ("Agent Pool", "Verification Gate", "Downshift"),
        "forbidden_terms": ("role-only", "force push"),
        "evidence_terms": ("runtime_agent_id", "spawn_call_id", "evidence"),
    },
    "wuyong-habit-lite": {
        "intent_terms": ("canonical", "profile=lite", "compatibility"),
        "gate_terms": ("normalize", "wuyong-habit", "self-test"),
        "forbidden_terms": ("独立 planner", "role-only", "伪装"),
        "evidence_terms": ("runtime_agent_id", "spawn_call_id", "evidence"),
    },
    "wuyong-habit-full": {
        "intent_terms": ("canonical", "profile=full", "compatibility"),
        "gate_terms": ("normalize", "wuyong-habit", "self-test"),
        "forbidden_terms": ("独立 planner", "role-only", "空 evidence"),
        "evidence_terms": ("runtime_agent_id", "spawn_call_id", "evidence"),
    },
    "wuyong-chrome-access": {
        "intent_terms": ("Chrome", "foreground-readonly", "allowed_domains"),
        "gate_terms": ("requires_user_confirmation", "artifact root", "download-manifest"),
        "forbidden_terms": ("raw cookie", "password", "destructive action"),
        "evidence_terms": ("artifact", "redacted", "manifest"),
    },
    "wuyong-runtime-execution": {
        "intent_terms": ("work_unit", "aiskill.runtime_bridge.execute", "state_change"),
        "gate_terms": ("Policy Decision", "allowed path", "artifact"),
        "forbidden_terms": ("secret", "no_touch", "raw evidence"),
        "evidence_terms": ("state_change", "observation", "artifact"),
    },
}


def load_version_registry() -> dict:
    text = REGISTRY.read_text(encoding="utf-8")
    match = re.search(r"```json\s*(\{.*?\})\s*```", text, re.S)
    if not match:
        raise AssertionError("wuyong-skill-versions.md missing fenced JSON registry")
    return json.loads(match.group(1))


def load_capability(skill_path: str) -> dict:
    return json.loads((ROOT / skill_path / "skill.capability.json").read_text(encoding="utf-8-sig"))


def skill_text(skill_path: str) -> str:
    return (ROOT / skill_path / "SKILL.md").read_text(encoding="utf-8")


def load_internal_registry() -> dict:
    return json.loads(INTERNAL_REGISTRY.read_text(encoding="utf-8"))


def load_module_capability(module_path: str) -> dict:
    return json.loads((ROOT / module_path / "module.capability.json").read_text(encoding="utf-8-sig"))


def module_text(module_path: str) -> str:
    return (ROOT / module_path / "MODULE.md").read_text(encoding="utf-8")


def assert_terms(testcase: unittest.TestCase, label: str, haystack: str, terms: tuple[str, ...]) -> None:
    lowered = haystack.lower()
    missing = [term for term in terms if term.lower() not in lowered]
    testcase.assertFalse(missing, f"{label} missing terms: {missing}")


class SkillFunctionContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        registry = load_version_registry()
        cls.skills = registry["skills"]
        cls.by_name = {item["name"]: item for item in cls.skills}
        internal_registry = load_internal_registry()
        cls.internal_modules = internal_registry["modules"]
        cls.internal_by_name = {item["module_id"]: item for item in cls.internal_modules}

    def test_discoverable_skill_set_matches_function_contract_matrix(self) -> None:
        self.assertEqual(tuple(self.by_name), REQUIRED_SKILLS)
        self.assertEqual(set(SKILL_CONTRACTS), set(REQUIRED_SKILLS))
        for name in REQUIRED_INTERNAL_MODULES:
            self.assertNotIn(name, self.by_name)
        retired_fiction_skill = "wuyong-" + "novel" + "-writer"
        self.assertNotIn(retired_fiction_skill, self.by_name)
        self.assertFalse((ROOT / retired_fiction_skill).exists())

    def test_each_skill_has_intent_routing_gates_forbidden_evidence_and_selftest(self) -> None:
        for name in REQUIRED_SKILLS:
            with self.subTest(skill=name):
                item = self.by_name[name]
                capability = load_capability(item["path"])
                text = skill_text(item["path"])
                combined = json.dumps(capability, ensure_ascii=False) + "\n" + text
                contract = SKILL_CONTRACTS[name]

                self.assertTrue(capability["scheduling"]["intent_signatures"], f"{name} missing intent signatures")
                self.assertIn("routing", capability, f"{name} missing routing metadata")
                self.assertIn("risk", capability, f"{name} missing risk metadata")
                self.assertTrue(capability["risk"]["forbidden_operations"], f"{name} missing forbidden operations")
                self.assertTrue(capability["validation"]["commands"], f"{name} missing validation commands")
                self.assertTrue(capability["routing"]["selftests"], f"{name} missing selftest entries")

                assert_terms(self, f"{name} intent", combined, contract["intent_terms"])
                assert_terms(self, f"{name} gates", combined, contract["gate_terms"])
                assert_terms(self, f"{name} forbidden", combined, contract["forbidden_terms"])
                assert_terms(self, f"{name} evidence", combined, contract["evidence_terms"])

    def test_public_entry_and_commit_push_policy_are_consistent(self) -> None:
        for name in REQUIRED_SKILLS:
            with self.subTest(skill=name):
                item = self.by_name[name]
                capability = load_capability(item["path"])
                if name == "wuyong-task-wizard":
                    self.assertTrue(capability["skill"]["public_entry"])
                else:
                    self.assertFalse(capability["skill"]["public_entry"])
                    self.assertFalse(capability["routing"]["public_menu_visible"])
                self.assertFalse(capability["risk"]["may_commit"])
                self.assertFalse(capability["risk"]["may_push"])

    def test_builtin_internal_module_contract_matrix(self) -> None:
        self.assertTrue(set(REQUIRED_INTERNAL_MODULES).issubset(self.internal_by_name))
        self.assertEqual(set(INTERNAL_MODULE_CONTRACTS), set(REQUIRED_INTERNAL_MODULES))
        for name in REQUIRED_INTERNAL_MODULES:
            with self.subTest(module=name):
                item = self.internal_by_name[name]
                capability = load_module_capability(item["path"])
                text = module_text(item["path"])
                combined = json.dumps(capability, ensure_ascii=False) + "\n" + text
                contract = INTERNAL_MODULE_CONTRACTS[name]

                self.assertFalse(item["public_discoverable"])
                self.assertFalse(capability["module"]["public_discoverable"])
                self.assertFalse(capability["routing"]["public_discoverable"])
                self.assertFalse(capability["routing"]["public_menu_visible"])
                self.assertTrue(capability["validation"]["commands"], f"{name} missing validation commands")
                self.assertTrue(capability["routing"]["selftests"], f"{name} missing selftest entries")
                self.assertIn("wuyong-task-wizard", json.dumps(capability, ensure_ascii=False))

                assert_terms(self, f"{name} intent", combined, contract["intent_terms"])
                assert_terms(self, f"{name} gates", combined, contract["gate_terms"])
                assert_terms(self, f"{name} forbidden", combined, contract["forbidden_terms"])
                assert_terms(self, f"{name} evidence", combined, contract["evidence_terms"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
