#!/usr/bin/env python3
"""Ensure Wuyong engineering modules are concise native method rules."""

from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MODULE_ROOT = ROOT / "wuyong-task-wizard" / "internal-modules"

EXPECTED_NATIVE_MARKERS = {
    "wuyong-bugfix-discipline": ("稳定复现", "最小安全修复", "回归测试"),
    "wuyong-diagnose-loop": ("收集证据", "根因", "failure classification"),
    "wuyong-tdd-slice": ("适合 TDD", "不强制严格 TDD", "有效验证"),
    "wuyong-codereview": ("强制独立 review", "普通小修改", "fresh-minimal"),
    "wuyong-verification-orchestrator": ("实际运行", "退出码", "unverified"),
}


class NativeMethodModuleContractTests(unittest.TestCase):
    def test_modules_are_concise_and_executable_without_superpowers(self):
        for module_id, markers in EXPECTED_NATIVE_MARKERS.items():
            with self.subTest(module_id=module_id):
                text = (MODULE_ROOT / module_id / "MODULE.md").read_text(encoding="utf-8")
                self.assertLessEqual(len(text.splitlines()), 80)
                for marker in markers:
                    self.assertIn(marker, text)
                self.assertIn("native", text.lower())
                self.assertIn("Verification Gate", text)
                self.assertIn("ARTIFACT_ROOT", text)
                self.assertNotIn("legacy fallback", text.lower())

    def test_optional_provider_cannot_expand_authority(self):
        for module_id in EXPECTED_NATIVE_MARKERS:
            with self.subTest(module_id=module_id):
                text = (MODULE_ROOT / module_id / "MODULE.md").read_text(encoding="utf-8")
                self.assertIn("显式", text)
                self.assertIn("不得扩大", text)
                self.assertIn("commit", text)
                self.assertIn("push", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
