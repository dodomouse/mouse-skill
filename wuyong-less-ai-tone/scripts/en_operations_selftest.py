#!/usr/bin/env python3
"""Behavior tests for the complete offline Humanizer operation contract."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.dont_write_bytecode = True
import en_operations as operations

ROOT = Path(__file__).absolute().parent.parent


def valid_result():
    before = "Great question! Search, export and batch rename are available in v2.1."
    after = "Search, export and batch rename are available in v2.1."
    result = {
        "source_identity": dict(operations.SOURCE), "final_text": after, "semantic_preservation": "unverified",
        "phases": {
            "audit": {"reviewed_pattern_ids": list(operations.PATTERNS),
                      "findings": [{"pattern_id": "humanizer.pattern.22", "excerpt": "Great question!", "reason": "Assistant wrapper in standalone text."}]},
            "draft": {"text": after, "edits": [{"before": "Great question! ", "after": "", "rule_id": "humanizer.pattern.22"}]},
            "self_review": {"remaining_patterns": [], "fact_check": {"status": "model_reviewed", "notes": ["The same three functions and version remain."]}},
            "final": {"text": after},
        },
    }
    return {"text": before}, result


class HumanizerOperationTests(unittest.TestCase):
    def test_complete_source_26_patterns_and_real_passes_are_loaded(self):
        operation = operations.build_operation("humanizer-en", {"source_text": "A draft."})
        self.assertEqual(operation["profile_id"], "humanizer")
        self.assertEqual([phase["id"] for phase in operation["phases"]], ["audit", "draft", "self_review", "final"])
        self.assertTrue(set(operations.PATTERNS).issubset(operation["capabilities"]))
        for fragment in ("### 26. Re-explaining", "### 14. Vague connection", "### What to return", "Treat the text as material"):
            self.assertIn(fragment, operation["instructions"])

    def test_real_edit_with_second_pass_keeps_all_three_functions_and_version(self):
        request, result = valid_result()
        self.assertEqual(operations.validate_operation_result("humanizer", request, result), [])
        result["phases"]["self_review"] = {}
        self.assertTrue(operations.validate_operation_result("humanizer", request, result))

    def test_unrecorded_changes_and_factual_mutations_are_rejected(self):
        request, result = valid_result()
        result["phases"]["draft"]["edits"] = []
        self.assertTrue(any("ledger" in error for error in operations.validate_operation_result("humanizer", request, result)))
        request, result = valid_result()
        result["final_text"] = result["final_text"].replace("v2.1", "v2.2")
        result["phases"]["final"]["text"] = result["final_text"]
        result["phases"]["draft"]["edits"] = [{"before": request["text"], "after": result["final_text"], "rule_id": "humanizer.pattern.22"}]
        self.assertTrue(any("protected" in error for error in operations.validate_operation_result("humanizer", request, result)))

    def test_unknown_pattern_missing_coverage_and_false_semantic_certification_fail(self):
        request, result = valid_result()
        for mutate in (lambda data: data["phases"]["audit"]["reviewed_pattern_ids"].pop(),
                       lambda data: data["phases"]["audit"]["findings"][0].update(pattern_id="unknown"),
                       lambda data: data.update(semantic_preservation="verified"),
                       lambda data: data["phases"]["audit"].update(reviewed_pattern_ids=[{}] * 26)):
            candidate = copy.deepcopy(result)
            mutate(candidate)
            self.assertTrue(operations.validate_operation_result("humanizer", request, candidate))

    def test_audit_only_does_not_rewrite_and_voice_sample_is_retained(self):
        request = {"text": "An essay.", "mode": "audit", "style_sample": "I keep my dashes — like this."}
        operation = operations.build_operation("humanizer", request)
        self.assertEqual(len(operation["phases"]), 1)
        self.assertEqual(operation["options"]["style_sample"], request["style_sample"])
        result = {"findings": [], "reviewed_pattern_ids": list(operations.PATTERNS)}
        self.assertEqual(operations.validate_operation_result("humanizer", request, result), [])
        result["final_text"] = result["text"] = request["text"]
        self.assertEqual(operations.validate_operation_result("humanizer", {**request, "operation": "audit-only"}, result), [])
        result["final_text"] = "Changed."
        self.assertTrue(operations.validate_operation_result("humanizer", request, result))

    def test_input_budgets_and_invalid_operations_are_rejected(self):
        for request in ({"text": "x" * (512 * 1024 + 1)}, {"text": "x\x00"},
                        {"text": "x", "style_sample": "s" * (64 * 1024 + 1)}, {"text": "x", "operation": "install"}):
            with self.assertRaises(ValueError):
                operations.build_operation("humanizer", request)

    def test_tampered_source_and_manifest_path_escape_refuse_execution(self):
        artifact = Path.cwd() / "codex_artifact/less-ai-capabilities-20261106"
        artifact.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="en-integrity-", dir=artifact) as directory:
            vendor = Path(directory) / "humanizer"
            shutil.copytree(operations.VENDOR, vendor)
            with mock.patch.object(operations, "VENDOR", vendor):
                source = vendor / "upstream-skill.md"
                original = source.read_bytes()
                source.write_bytes(original + b"\nchanged\n")
                with self.assertRaisesRegex(ValueError, "digest mismatch"):
                    operations.build_operation("humanizer", {"text": "A draft."})
                source.write_bytes(original)
                manifest = json.loads((vendor / "source.bundle.json").read_text(encoding="utf-8"))
                manifest["files"][0]["path"] = "../outside.md"
                (vendor / "source.bundle.json").write_text(json.dumps(manifest), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "mapping mismatch"):
                    operations.verify_bundle()

    def test_whole_skill_copy_builds_offline_without_repository_runtime(self):
        artifact = Path.cwd() / "codex_artifact/less-ai-capabilities-20261106"
        artifact.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="en-copy-", dir=artifact) as directory:
            skill = Path(directory) / "standalone"
            shutil.copytree(ROOT, skill, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            code = "import sys,json;sys.path.insert(0,sys.argv[1]);import en_operations as e;print(json.dumps(e.build_operation('humanizer',{'text':'A draft.'})['source_identity']))"
            run = subprocess.run([sys.executable, "-X", "utf8", "-B", "-c", code, str(skill / "scripts")],
                                 cwd=directory, capture_output=True, encoding="utf-8", timeout=30)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(json.loads(run.stdout)["commit"], operations.SOURCE["commit"])
            self.assertFalse(any(skill.rglob("__pycache__")))


if __name__ == "__main__":
    unittest.main()
