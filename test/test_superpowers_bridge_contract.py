#!/usr/bin/env python3
"""Ensure overlapping Wuyong modules are thin governance/fallback bridges."""

from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MODULE_ROOT = ROOT / "wuyong-task-wizard" / "internal-modules"

EXPECTED = {
    "wuyong-bugfix-discipline": "superpowers:systematic-debugging",
    "wuyong-diagnose-loop": "superpowers:systematic-debugging",
    "wuyong-tdd-slice": "superpowers:test-driven-development",
    "wuyong-codereview": "superpowers:requesting-code-review",
    "wuyong-verification-orchestrator": "superpowers:verification-before-completion",
}


class SuperpowersBridgeContractTests(unittest.TestCase):
    def test_overlapping_modules_are_thin_bridges(self):
        for module_id, provider_skill in EXPECTED.items():
            with self.subTest(module_id=module_id):
                text = (MODULE_ROOT / module_id / "MODULE.md").read_text(encoding="utf-8")
                lines = text.splitlines()
                self.assertLessEqual(len(lines), 58, f"{module_id} still embeds too much generic method prose")
                self.assertIn(provider_skill, text)
                self.assertIn("wuyong-external-capability-adapter", text)
                self.assertIn("legacy fallback", text.lower())
                self.assertIn("Verification Gate", text)
                self.assertIn("ARTIFACT_ROOT", text)

    def test_bridges_state_that_provider_cannot_expand_authority(self):
        for module_id in EXPECTED:
            with self.subTest(module_id=module_id):
                text = (MODULE_ROOT / module_id / "MODULE.md").read_text(encoding="utf-8")
                self.assertIn("不得扩大", text)
                self.assertIn("commit", text)
                self.assertIn("push", text)


if __name__ == "__main__":
    unittest.main()
