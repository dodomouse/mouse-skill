#!/usr/bin/env python3
# Generated working copy: test/test_skill_function_contracts.py
"""Source of truth for consolidated public-skill and internal-capability contracts."""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
WIZARD_ROOT = ROOT / "wuyong-task-wizard"
PUBLIC_TERMS = {
    "wuyong-vedio": ("HyperFrames", "Remotion", "scripts/media.py", "route_modifier=video"),
    "wuyong-voice": ("VoiceStudio", "scripts/voice.py", "route_modifier=voice"),
    "wuyong-image": ("image_gen__imagegen", "prepare", "receive", "route_modifier=image", "Verification Gate"),
    "wuyong-less-ai-tone": ("只读", "compare", "route_modifier=less-ai-tone", "Verification Gate"),
    "wuyong-simplified-technical-chinese": ("简明技术中文", "词表", "只读", "route_modifier=simplified-technical-chinese", "Verification Gate"),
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
        "Windows",
        "POSIX",
    ),
    "wuyong-code-map": ("code-map", "graph", "evidence", "frontend"),
    "wuyong-architecture": ("Architecture Map", "Business Map", "Code Map", "Verification Gate"),
    "wuyong-business-map": (
        "source registry",
        "claim-source",
        "ontology",
        "frontend",
    ),
    "wuyong-business-knowledge": (
        "Business Map",
        "Source → Claim",
        "L3 Review Ready",
        "static offline HTML",
        "Review Pack",
    ),
    "wuyong-code-review": (
        "Review Run",
        "DELTA",
        "FULL",
        "TARGETED",
        "route_modifier=code-review",
    ),
    "wuyong-workflow-runtime": (
        "Managed Workflow",
        "failure fingerprint",
        "unknown-outcome reconciliation",
        "artifact links",
    ),
}
INTERNAL_TERMS = {
    "wuyong-policy-enforcer": (
        "allow",
        "block",
        "needs_user_decision",
        "force push",
    ),
    "wuyong-verification-gate": (
        "exit code",
        "output truncation",
        "oracle",
        "Acceptance",
        "Changed Files",
    ),
    "wuyong-task-context": (
        "CAS",
        "project-local",
        "Windows",
        "POSIX",
    ),
    "wuyong-artifact-provenance": (
        "ARTIFACT_ROOT",
        "CONTEXT_ROOT",
        "manifest",
        "verified|assumption|not_knowledge",
    ),
    "wuyong-skill-maintenance": ("equal", "ahead", "behind", "diverged"),
    "wuyong-task-init": ("project-init", "validate"),
    "wuyong-diagram-designer": ("renderer", "validator", "patcher"),
}


def registry_names() -> set[str]:
    text = (ROOT / "wuyong-skill-versions.md").read_text(encoding="utf-8")
    match = re.search(r"```json\s*(\{.*?\})\s*```", text, re.DOTALL)
    if match is None:
        raise AssertionError("missing fenced public registry")
    payload = json.loads(match.group(1))
    return {str(item["name"]) for item in payload["skills"]}


class SkillFunctionContractTests(unittest.TestCase):
    def test_public_skills_are_the_exact_minimal_set(self) -> None:
        self.assertEqual(registry_names(), set(PUBLIC_TERMS))
        for name, markers in PUBLIC_TERMS.items():
            with self.subTest(skill=name):
                root = ROOT / name
                text = "\n".join(
                    path.read_text(encoding="utf-8", errors="replace")
                    for path in (root / "SKILL.md", root / "skill.capability.json")
                )
                for marker in markers:
                    self.assertIn(marker.casefold(), text.casefold())
                capability = json.loads(
                    (root / "skill.capability.json").read_text(encoding="utf-8")
                )
                invocation = capability["invocation"]
                self.assertTrue(invocation["user_entry"])
                self.assertFalse(invocation["internal_only"])
                self.assertEqual(
                    capability["skill"].get("discoverable"),
                    invocation["model_discoverable"],
                )
                self.assertFalse(capability["routing"].get("public_menu_visible"))

    def test_registered_internal_capabilities_have_function_contracts(self) -> None:
        registry = json.loads(
            (WIZARD_ROOT / "internal-modules" / "registry.json").read_text(
                encoding="utf-8"
            )
        )
        records = {
            str(item["module_id"]): item
            for item in registry["modules"]
            if isinstance(item, dict)
        }
        self.assertEqual(set(records), set(INTERNAL_TERMS))
        for name, markers in INTERNAL_TERMS.items():
            with self.subTest(module=name):
                module_root = WIZARD_ROOT / "internal-modules" / name
                text = "\n".join(
                    path.read_text(encoding="utf-8", errors="replace")
                    for path in (
                        module_root / "MODULE.md",
                        module_root / "module.capability.json",
                    )
                )
                for marker in markers:
                    self.assertIn(marker.casefold(), text.casefold())
                self.assertFalse(records[name].get("public_discoverable"))

    def test_legacy_names_are_normalization_data_not_components(self) -> None:
        legacy = json.loads(
            (
                WIZARD_ROOT / "internal-modules" / "legacy-invocation-map.json"
            ).read_text(encoding="utf-8")
        )
        aliases = legacy["legacy_aliases"]
        for name in (
            "wuyong-habit-ultra",
            "wuyong-habit-full",
            "wuyong-habit-lite",
            "wuyong-loop-task",
        ):
            with self.subTest(alias=name):
                self.assertIn(name, aliases)
                self.assertEqual(aliases[name]["load_components"], [])
                self.assertFalse(aliases[name]["create_runtime_artifact"])
                self.assertFalse((ROOT / name / "SKILL.md").exists())
                self.assertFalse(
                    (WIZARD_ROOT / "internal-modules" / name / "MODULE.md").exists()
                )


if __name__ == "__main__":
    unittest.main()
