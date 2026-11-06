#!/usr/bin/env python3
"""Behavior tests for semantic ledgers, actual rewrites and pinned report code."""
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
import lieflat_operations as operations

ROOT = Path(__file__).absolute().parent.parent
TEXT = (
    "说白了，这个方案把流程放在同一个入口处理，团队可以从这里查看进度和处理结果。\n\n"
    "这个方案提供稳定的写作环境，团队可以在编辑后检查原文和改稿的内容差异。\n\n"
    "这个系统的关键在于保留信息：编辑后仍然保留原文中的观点和限定条件。\n\n"
    "系统提供一套编辑入口，团队可以查看每次修改的具体内容。平台提供一套检查入口，团队可以查看每次检测的具体内容。工具提供一套报告入口，团队可以查看每次对照的具体内容。"
)


def valid_result(mode="rewrite"):
    request = {"text": TEXT, "operation": mode}
    operation = operations.build_operation("lieflat", request)
    inputs = operation["options"]["source_inputs"]
    judgments = [{"candidate_id": item["candidate_id"], "group": item["group"],
                  "label": "无法判断", "confidence": "低", "reason": "Needs contextual editorial review; no unsupported judgment."}
                 for item in inputs["semantic_candidates"]]
    selected = next(item["id"] for item in inputs["findings"] if item["rule"] == "起手式")
    items = [{"id": item["id"], "status": "proposed" if item["id"] == selected else "retained",
              "reason": "Remove only the staged opener." if item["id"] == selected else "Retain outside the one accepted edit."}
             for item in inputs["findings"]]
    items.extend({"id": item["candidate_id"], "status": "unresolved", "reason": "The judgment is explicitly uncertain."}
                 for item in inputs["semantic_candidates"])
    counts = {key: 0 for key in ("original", "effective", "proposed", "retained", "false_positive", "unresolved")}
    for item in items:
        counts["original"] += 1
        counts[item["status"]] += 1
        counts["effective"] += item["status"] in {"proposed", "retained"}
    result = {"source_identity": dict(operations.SOURCE), "semantic_preservation": "unverified", "writing_quality": "unverified",
              "phases": {"semantic_review": {"judgments": judgments}, "disposition": {"items": items, "counts": counts}}}
    if mode != "audit":
        final = TEXT.replace("说白了，", "", 1)
        result["final_text"] = final
        result["phases"]["draft"] = {"text": final, "edits": [{"before": "说白了，", "after": "", "item_id": selected, "rule_id": "lieflat.rule.3"}]}
        result["phases"]["after_check"] = operations.run_after_check(final)
    return request, result, operation


class LieflatOperationTests(unittest.TestCase):
    def test_full_source_closed_criteria_and_actual_phases(self):
        operation = operations.build_operation("lieflat-zh", {"text": TEXT, "include_report": True})
        self.assertEqual(operation["profile_id"], "lieflat")
        self.assertEqual([item["id"] for item in operation["phases"]], ["semantic_review", "disposition", "draft", "after_check", "report"])
        self.assertIn("## 最终验收", operation["instructions"])
        self.assertIn("## 4. 高度同构三连", operation["instructions"])
        self.assertEqual({item["group"] for item in operation["options"]["source_inputs"]["semantic_candidates"]}, set(operations.LABELS))
        self.assertEqual(operation["output_contract"]["semantic_preservation"], "unverified")

    def test_actual_minimum_rewrite_and_retest_are_accepted(self):
        request, result, _operation = valid_result()
        self.assertEqual(operations.validate_operation_result("lieflat", request, result), [])
        self.assertNotEqual(request["text"], result["final_text"])
        self.assertTrue(result["phases"]["after_check"]["diagnostic_only"])

    def test_missing_duplicate_and_invented_semantic_labels_fail(self):
        request, result, _operation = valid_result()
        mutations = (
            lambda data: data["phases"]["semantic_review"]["judgments"].pop(),
            lambda data: data["phases"]["semantic_review"]["judgments"].append(copy.deepcopy(data["phases"]["semantic_review"]["judgments"][0])),
            lambda data: data["phases"]["semantic_review"]["judgments"][0].update(label="AI generated"),
        )
        for mutate in mutations:
            changed = copy.deepcopy(result)
            mutate(changed)
            self.assertTrue(operations.validate_operation_result("lieflat", request, changed))

    def test_raw_ledger_counts_and_uncertain_dispositions_cannot_be_hidden(self):
        request, result, _operation = valid_result()
        mutations = (
            lambda data: data["phases"]["disposition"]["items"].pop(),
            lambda data: data["phases"]["disposition"]["counts"].update(original=0),
            lambda data: data["phases"]["disposition"]["items"][-1].update(status="proposed"),
        )
        for mutate in mutations:
            changed = copy.deepcopy(result)
            mutate(changed)
            self.assertTrue(operations.validate_operation_result("lieflat", request, changed))

    def test_unrecorded_rewrite_and_forged_after_metrics_fail(self):
        request, result, _operation = valid_result()
        changed = copy.deepcopy(result)
        changed["phases"]["draft"]["edits"] = []
        self.assertTrue(any("ledger" in error for error in operations.validate_operation_result("lieflat", request, changed)))
        result["phases"]["after_check"]["masked_statistics"]["rule_counts"]["起手式"] = 999
        self.assertTrue(any("actual rewritten" in error for error in operations.validate_operation_result("lieflat", request, result)))

    def test_real_native_md_and_html_reports_run_without_import_or_file_side_effects(self):
        request, result, _operation = valid_result()
        old_path, old_detect = list(sys.path), sys.modules.get("detect")
        judgments = result["phases"]["semantic_review"]["judgments"]
        markdown = operations.render_report(request["text"], result["final_text"], judgments,
                                            disposition=result["phases"]["disposition"])
        self.assertIn("<del>", markdown["content"])
        self.assertIn("前后对照", markdown["content"])
        self.assertIn("原始 | 有效 | 拟改 | 保留 | 误报 | 待定", markdown["content"])
        self.assertEqual(markdown["disposition_accounting"]["totals"], result["phases"]["disposition"]["counts"])
        self.assertIn("少于500汉字", markdown["content"])
        self.assertNotIn("相对人类参考的改善/恶化", markdown["content"])
        self.assertNotIn("人类≈0.54", markdown["content"])
        ledger = copy.deepcopy(result["phases"]["disposition"])
        ledger["counts"]["original"] = 999
        with self.assertRaisesRegex(ValueError, "invalid disposition ledger"):
            operations.render_report(request["text"], result["final_text"], judgments, disposition=ledger)
        full_html = operations.render_report(request["text"], result["final_text"], judgments, "html",
                                             disposition=result["phases"]["disposition"])
        self.assertIn("<th>原始</th>", full_html["content"])
        html = operations.render_report("<script>alert(1)</script> before", "after", output_format="html")
        self.assertIn("<!DOCTYPE html>", html["content"])
        self.assertNotIn("<script>alert(1)</script>", html["content"])
        self.assertIn("&lt;", html["content"])
        self.assertEqual(sys.path, old_path)
        self.assertIs(sys.modules.get("detect"), old_detect)
        self.assertFalse(markdown["writes_files"])

    def test_all_three_research_utilities_execute_only_on_explicit_texts(self):
        for kind in ("rules", "translationese", "structure"):
            result = operations.analyze_corpus(kind, [TEXT], [TEXT.replace("说白了，", "")])
            self.assertTrue(result["metrics"])
            self.assertTrue(result["diagnostic_only"])
            self.assertFalse(result["authorship_detection"])
        with self.assertRaises(ValueError):
            operations.analyze_corpus("rules", [], [])

    def test_report_and_input_budgets_and_unknown_formats_are_rejected(self):
        for request in ({"text": "x\x00"}, {"text": "x", "output_format": "pdf"}, {"text": "x" * (512 * 1024 + 1)}):
            with self.assertRaises(ValueError):
                operations.build_operation("lieflat", request)
        with self.assertRaisesRegex(ValueError, "64 KiB"):
            operations.render_report("x" * (64 * 1024 + 1), "after")

    def test_audit_only_preserves_full_ledger_without_rewriting(self):
        request, result, operation = valid_result("audit")
        self.assertEqual([item["id"] for item in operation["phases"]], ["semantic_review", "disposition"])
        self.assertEqual(operations.validate_operation_result("lieflat", request, result), [])
        result["final_text"] = result["text"] = request["text"]
        self.assertEqual(operations.validate_operation_result("lieflat", {**request, "operation": "audit-only"}, result), [])
        result["final_text"] = "Changed."
        self.assertTrue(operations.validate_operation_result("lieflat", request, result))

    def test_digest_tamper_and_escaping_manifest_are_rejected(self):
        artifact = Path.cwd() / "codex_artifact/less-ai-capabilities-20261106"
        artifact.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="lieflat-integrity-", dir=artifact) as directory:
            vendor = Path(directory) / "lieflat"
            shutil.copytree(operations.VENDOR, vendor)
            with mock.patch.object(operations, "VENDOR", vendor):
                path = vendor / "report.py"
                original = operations.common._read_regular(path, python_source=True)
                path.write_text(original + "\nraise RuntimeError('must not execute')\n", encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "digest mismatch"):
                    operations.render_report("before", "after")
                path.write_text(original, encoding="utf-8")
                manifest = json.loads((vendor / "source.bundle.json").read_text(encoding="utf-8"))
                manifest["files"][0]["path"] = "../outside.md"
                (vendor / "source.bundle.json").write_text(json.dumps(manifest), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "mapping mismatch"):
                    operations.verify_bundle()

    def test_copied_skill_runs_reports_offline_without_repository_files(self):
        artifact = Path.cwd() / "codex_artifact/less-ai-capabilities-20261106"
        artifact.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="lieflat-copy-", dir=artifact) as directory:
            skill = Path(directory) / "standalone"
            shutil.copytree(ROOT, skill, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            code = "import sys,json;sys.path.insert(0,sys.argv[1]);import lieflat_operations as l;print(json.dumps(l.render_report('before','after')['source_identity']))"
            run = subprocess.run([sys.executable, "-X", "utf8", "-B", "-c", code, str(skill / "scripts")],
                                 cwd=directory, capture_output=True, encoding="utf-8", timeout=30)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(json.loads(run.stdout)["commit"], operations.SOURCE["commit"])
            self.assertFalse(any(skill.rglob("__pycache__")))


if __name__ == "__main__":
    unittest.main()
