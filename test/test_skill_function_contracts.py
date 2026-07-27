#!/usr/bin/env python3
"""Function contracts for discoverable Wuyong skills and runtime adapters."""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "wuyong-skill-versions.md"
INTERNAL_REGISTRY = ROOT / "wuyong-task-wizard" / "internal-modules" / "registry.json"

REQUIRED_SKILLS = {
    "wuyong-business-map",
    "wuyong-check-version",
    "wuyong-code-map",
    "wuyong-habit-ultra",
    "wuyong-loop-task",
    "wuyong-task-resume",
    "wuyong-task-wizard",
    "wuyong-workflow-runtime",
}
REMOVED_MODULES = {
    "wuyong-bugfix-discipline",
    "wuyong-change-impact-reviewer",
    "wuyong-diagnose-loop",
    "wuyong-external-capability-adapter",
    "wuyong-tdd-slice",
    "wuyong-verification-orchestrator",
}
SKILL_TERMS = {
    "wuyong-task-wizard": (
        "Instruction Analysis",
        "Risk Classification",
        "Authorization Boundary",
        "Optional Runtime Admission",
        "Verification Gate",
        "Final Reporting",
    ),
    "wuyong-task-resume": (
        "project-local-only",
        "single-snapshot",
        "no-global-fallback",
    ),
    "wuyong-habit-ultra": (
        "canonical_skill: wuyong-habit",
        "owned_paths",
        "assignment_id",
        "single_agent_fallback",
    ),
    "wuyong-code-map": ("code-map", "graph", "evidence"),
    "wuyong-business-map": ("source registry", "claim-source", "ontology"),
    "wuyong-workflow-runtime": (
        "Managed Workflow",
        "failure fingerprint",
        "unknown-outcome reconciliation",
        "evidence links",
    ),
    "wuyong-loop-task": ("bounded-loop", "maker/checker", "workflow runtime"),
    "wuyong-check-version": ("equal", "ahead", "behind", "diverged"),
}
INTERNAL_TERMS = {
    "wuyong-habit": (
        "owned_paths",
        "dependencies",
        "assignment_id",
        "runtime_agent_id_or_spawn_call_id",
        "result_reference",
        "single_agent_fallback",
    ),
    "wuyong-habit-lite": (
        "canonical_skill: wuyong-habit",
        "compatibility_entry: true",
        "single_agent_fallback",
    ),
    "wuyong-habit-full": (
        "canonical_skill: wuyong-habit",
        "compatibility_entry: true",
        "single_agent_fallback",
    ),
}


def load_registry() -> dict:
    text = REGISTRY.read_text(encoding="utf-8")
    match = re.search(r"```json\s*(\{.*?\})\s*```", text, re.DOTALL)
    if match is None:
        raise AssertionError("wuyong-skill-versions.md missing fenced JSON registry")
    return json.loads(match.group(1))


def load_json(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise AssertionError(f"{path.relative_to(ROOT).as_posix()} must contain an object")
    return value


class SkillFunctionContracts(unittest.TestCase):
    def test_discoverable_skill_set_and_public_entry(self) -> None:
        registry = load_registry()
        entries = registry.get("skills")
        self.assertIsInstance(entries, list)
        skills = {
            str(item.get("name") or "")
            for item in entries
            if isinstance(item, dict)
        }
        self.assertEqual(skills, REQUIRED_SKILLS)
        self.assertEqual(registry.get("discoverable_skill_count"), 8)
        self.assertEqual(registry.get("public_entry"), "wuyong-task-wizard")

    def test_each_discoverable_skill_has_live_contract_and_validation(self) -> None:
        registry = load_registry()
        entries = {
            str(item["name"]): item
            for item in registry["skills"]
            if isinstance(item, dict)
        }
        for name in sorted(REQUIRED_SKILLS):
            with self.subTest(skill=name):
                item = entries[name]
                skill_dir = ROOT / str(item["path"])
                skill_md = skill_dir / "SKILL.md"
                version_path = skill_dir / "VERSION"
                capability_path = skill_dir / "skill.capability.json"
                self.assertTrue(skill_md.is_file())
                self.assertTrue(version_path.is_file())
                self.assertTrue(capability_path.is_file())
                self.assertEqual(version_path.read_text(encoding="utf-8").strip(), item["version"])

                text = skill_md.read_text(encoding="utf-8")
                for term in SKILL_TERMS[name]:
                    self.assertIn(term, text)

                capability = load_json(capability_path)
                skill = capability.get("skill")
                self.assertIsInstance(skill, dict)
                self.assertEqual(skill.get("name"), name)
                self.assertEqual(skill.get("version"), item["version"])
                self.assertTrue(skill.get("discoverable"))
                routing = capability.get("routing")
                validation = capability.get("validation")
                self.assertIsInstance(routing, dict)
                self.assertIsInstance(validation, dict)
                self.assertTrue(validation.get("required_files"))
                self.assertTrue(validation.get("commands"))

    def test_internal_module_registry_is_reduced_and_paths_are_live(self) -> None:
        registry = load_json(INTERNAL_REGISTRY)
        modules = registry.get("modules")
        self.assertIsInstance(modules, list)
        self.assertEqual(registry.get("internal_module_count"), 30)
        self.assertEqual(len(modules), 30)
        module_ids = {
            str(item.get("module_id") or "")
            for item in modules
            if isinstance(item, dict)
        }
        self.assertFalse(module_ids & REMOVED_MODULES)
        for item in modules:
            with self.subTest(module=item.get("module_id")):
                self.assertFalse(item.get("public_discoverable"))
                self.assertTrue((ROOT / str(item.get("entry") or "")).is_file())
                self.assertTrue((ROOT / str(item.get("capability") or "")).is_file())

    def test_real_delegation_compatibility_modules_keep_minimum_evidence(self) -> None:
        for module_id, terms in INTERNAL_TERMS.items():
            path = (
                ROOT
                / "wuyong-task-wizard"
                / "internal-modules"
                / module_id
                / "MODULE.md"
            )
            text = path.read_text(encoding="utf-8")
            for term in terms:
                with self.subTest(module=module_id, term=term):
                    self.assertIn(term, text)
            self.assertIn("Verification Gate", text)

    def test_test_evidence_is_internal_runtime_tool(self) -> None:
        tool = (
            ROOT
            / "wuyong-task-wizard"
            / "internal-runtime"
            / "test-evidence"
            / "test_evidence.py"
        )
        selftest = tool.with_name("selftest.py")
        self.assertTrue(tool.is_file())
        self.assertTrue(selftest.is_file())
        self.assertFalse((ROOT / "wuyong-optimize-test").exists())
        wizard_capability = load_json(
            ROOT / "wuyong-task-wizard" / "skill.capability.json"
        )
        required_files = wizard_capability["validation"]["required_files"]
        self.assertIn(
            "wuyong-task-wizard/internal-runtime/test-evidence/test_evidence.py",
            required_files,
        )
        self.assertIn(
            "wuyong-task-wizard/internal-runtime/test-evidence/selftest.py",
            required_files,
        )

    def test_git_and_publish_authority_remains_human_owned(self) -> None:
        wizard = (
            ROOT / "wuyong-task-wizard" / "SKILL.md"
        ).read_text(encoding="utf-8")
        for term in (
            "force push 始终禁止",
            "Human Ownership Gate",
            "Worker 不 commit、不 push",
            "Git Write Authorization",
        ):
            self.assertIn(term, wizard)


if __name__ == "__main__":
    unittest.main(verbosity=2)
