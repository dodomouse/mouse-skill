#!/usr/bin/env python3
"""Actual operation loading and deterministic boundaries, not model quality tests."""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import shutil
import socket
import sys
import tempfile
import unittest
from unittest import mock

sys.dont_write_bytecode = True
import zh_operations as operations


def report(profile, request, text=None):
    contract = operations.build_operation(profile, request)
    audit = {
        "checks": [{"id": identity, "status": "unverified", "reason": "Fixture validates the result contract, not semantic quality."}
                   for identity in contract["capabilities"]],
        "preservation": {name: "unverified" for name in operations.PRESERVATION},
        "semantic_preservation": "unverified", "scope": contract["options"]["scope"],
        "source_policy": contract["options"]["source_policy"],
    }
    return {"text": request["text"] if text is None else text, "audit": audit}


class ChineseOperationsTests(unittest.TestCase):
    def test_complete_pinned_resources_and_all_native_capabilities_load_offline(self):
        with mock.patch.object(socket, "create_connection", side_effect=AssertionError("network forbidden")):
            for profile, count in (("shuorenhua", 14), ("humanizer-zh", 31)):
                contract = operations.build_operation(profile, {"text": "保留事实，润色这段文字。"})
                self.assertEqual(len(contract["capabilities"]), count)
                self.assertEqual([phase["id"] for phase in contract["phases"]], ["draft", "audit", "final"])
                self.assertGreater(len(contract["instructions"]), 7000)
                self.assertEqual(contract["source_identity"]["commit"], operations.SOURCES[profile]["commit"])
                self.assertIn("audit", contract["phases"][-1]["required_result_fields"])
            shu = operations.build_operation("shuorenhua", {"text": "原文。"})
            for marker in ("rewrite-safe", "rewrite-with-placeholder", "annotation mode", "# 改写对照", "## 引号里是什么"):
                self.assertIn(marker, shu["instructions"])
            zh = operations.build_operation("humanizer-zh", {"text": "原文。"})
            self.assertIn("### 31. 套话收尾", zh["instructions"])

    def test_explicit_revision_loads_the_new_full_resource_and_reproduces_changes(self):
        request = {"text": "把用户心智焊死在平台上。\n\n团队每周开会。", "operation": "revision"}
        operation = operations.build_operation("shuorenhua", request)
        self.assertIn("# 修订模式", operation["instructions"])
        self.assertEqual(operation["output_contract"]["render"], "revision-list-and-complete-manuscript")
        self.assertNotIn("# 修订模式", operations.build_operation("shuorenhua", {"text": request["text"]})["instructions"])
        change = {"id": 1, "start": 0, "end": 11, "before": "把用户心智焊死在平台上", "after": "让用户牢记这个平台",
                  "category": "猜的", "reason": "上下文取了记住这种读法", "paragraph": 1}
        final = operations.apply_revision_changes(request["text"], [change])
        result = report("shuorenhua", request, final)
        result["revision"] = {"judgment": "黑话较多", "protected_terms": ["团队每周开会"], "changes": [change]}
        self.assertEqual(operations.validate_operation_result("shuorenhua", request, result), [])
        self.assertEqual(operations.apply_revision_changes(request["text"], [change], revoked_ids=[1]), request["text"])
        self.assertEqual(operations.apply_revision_changes(request["text"], [change], revoke_guesses=True), request["text"])
        candidate = copy.deepcopy(result); candidate["text"] += "改动之外的内容"
        self.assertTrue(any("ledger" in e for e in operations.validate_operation_result("shuorenhua", request, candidate)))
        request["allow_interpretation_guesses"] = False
        self.assertTrue(any("disabled" in e for e in operations.validate_operation_result("shuorenhua", request, result)))

    def test_revision_rejects_unknown_revocations_bad_offsets_and_protected_terms(self):
        change = {"id": 1, "start": 0, "end": 2, "before": "原词", "after": "新词",
                  "category": "等义", "reason": "示例", "paragraph": 1}
        for mutated in ({**change, "start": 1}, {**change, "paragraph": 2}, {**change, "after": "跨\n行"},
                        {**change, "category": "删除"}):
            with self.subTest(mutated=mutated), self.assertRaises(ValueError):
                operations.apply_revision_changes("原词。", [mutated])
        with self.assertRaisesRegex(ValueError, "unknown"):
            operations.apply_revision_changes("原词。", [change], revoked_ids=[2])
        request = {"text": "原词。", "revision_mode": True}
        result = report("shuorenhua", request, "新词。")
        result["revision"] = {"judgment": "黑话较多", "protected_terms": ["原词"], "changes": [change]}
        self.assertTrue(any("protected" in e for e in operations.validate_operation_result("shuorenhua", request, result)))
        annotation = operations.build_operation("shuorenhua", {"text": "原文。", "operation": "annotation", "revision_mode": True})
        self.assertFalse(annotation["options"]["revision_mode"])

    def test_request_modes_source_policies_and_long_chinese_default(self):
        for scope in ("structural", "bounded", "in-place"):
            for policy in ("retain", "rewrite-safe", "audit-only", "rewrite-with-placeholder"):
                request = {"text": "原文。", "scope": scope, "source_policy": policy,
                           "intensity": "aggressive", "plain_tone": True}
                options = operations.build_operation("shuorenhua", request)["options"]
                self.assertEqual((options["scope"], options["source_policy"]), (scope, policy))
                self.assertTrue(options["plain_tone"])
        contract = operations.build_operation("shuorenhua", {"text": "公开长文。" * 250})
        self.assertEqual(contract["options"]["scope"], "bounded")
        for bad in ({"text": "原文", "scope": []}, {"text": "原文", "operation": {}},
                    {"text": "原文", "plain_tone": "yes"}, {"text": "原文", "protected_text": None}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                operations.build_operation("shuorenhua", bad)

    def test_annotation_only_uses_original_quotes_without_rewriting(self):
        request = {"text": "原文里的具体问题。", "operation": "annotation"}
        result = report("shuorenhua", request)
        result["annotations"] = [{"quote": "具体问题", "reason": "需要进一步说明对象", "suggestion": "补充已有材料中的对象"}]
        self.assertEqual(operations.validate_operation_result("shuorenhua", request, result), [])
        self.assertEqual(operations.build_operation("shuorenhua", request)["output_contract"]["render"], "annotations_only")
        changed = copy.deepcopy(result); changed["text"] = "替换后的正文。"
        self.assertTrue(operations.validate_operation_result("shuorenhua", request, changed))
        changed = copy.deepcopy(result); changed["annotations"][0]["quote"] = "不在原文"
        self.assertTrue(operations.validate_operation_result("shuorenhua", request, changed))

    def test_final_aliases_phase_audit_and_resolved_audit_are_accepted(self):
        request = {"text": "原文。"}
        result = report("humanizer-zh", request)
        for packaged in ({"final_text": result["text"], "audit": result["audit"]},
                         {"final": result}, {"phases": {"final": result}},
                         {"text": result["text"], "audit": {"audit": result["audit"]}},
                         {"text": result["text"], "phases": {"audit": {"audit": result["audit"]}}}):
            with self.subTest(packaged=packaged.keys()):
                self.assertEqual(operations.validate_operation_result("humanizer-zh", request, packaged), [])
        unresolved = copy.deepcopy(result["audit"])
        unresolved["checks"][0]["status"] = "issue"
        packaged = {"audit": {"audit": unresolved}, "phases": {"audit": {"audit": unresolved}, "final": result}}
        self.assertEqual(operations.validate_operation_result("humanizer-zh", request, packaged), [])

    def test_missing_real_output_missing_coverage_and_false_semantic_proof_fail(self):
        request = {"text": "原文。"}
        result = report("humanizer-zh", request)
        self.assertTrue(operations.validate_operation_result("humanizer-zh", request, {"plan": "ready"}))
        for mutate in (lambda r: r["audit"]["checks"].pop(),
                       lambda r: r["audit"].update(semantic_preservation="pass"),
                       lambda r: r["audit"]["preservation"].update(actors="issue"),
                       lambda r: r.update(final_text="另一个终稿。")):
            changed = copy.deepcopy(result); mutate(changed)
            self.assertTrue(operations.validate_operation_result("humanizer-zh", request, changed))

    def test_bounded_in_place_and_explicit_editable_ranges_stay_literal(self):
        request = {"text": "正文甲。\n\n正文乙。", "scope": "bounded"}
        result = report("shuorenhua", request, "正文甲和乙。")
        self.assertTrue(operations.validate_operation_result("shuorenhua", request, result))
        request = {"text": "前缀：口头语：后缀", "editable_ranges": [{"start": 3, "end": 6}]}
        self.assertEqual(operations.validate_operation_result("shuorenhua", request, report("shuorenhua", request, "前缀：表达：后缀")), [])
        self.assertTrue(operations.validate_operation_result("shuorenhua", request, report("shuorenhua", request, "新前缀：表达：后缀")))

    def test_actual_upstream_markdown_checker_runs_for_file_mode(self):
        original = (operations.ROOT / "vendor/humanizer-zh/tests/fixtures/structure.md").read_text(encoding="utf-8")
        request = {"text": original, "input_format": "markdown"}
        for old, new in (("# 导出说明", "# 新标题"), ("10 MB", "11 MB"),
                         ("id=\"limits\"", "id=\"new-limit\""), ("max_mb: 10", "max_mb: 11")):
            result = report("humanizer-zh", request, original.replace(old, new))
            issues = operations.validate_operation_result("humanizer-zh", request, result)
            self.assertTrue(any("protected Markdown structure" in issue for issue in issues))
        changed = original.replace("接下来让我们深入看看导出功能。", "")
        self.assertEqual(operations.validate_operation_result("humanizer-zh", request, report("humanizer-zh", request, changed)), [])

    def test_copied_bundle_needs_no_source_checkout_and_rejects_joint_tampering(self):
        with tempfile.TemporaryDirectory(prefix="zh-native-bundle-") as raw:
            root = Path(raw).resolve()
            shutil.copytree(operations.ROOT / "vendor/shuorenhua", root / "vendor/shuorenhua")
            shutil.copytree(operations.ROOT / "vendor/humanizer-zh", root / "vendor/humanizer-zh")
            with mock.patch.object(operations, "ROOT", root):
                self.assertEqual(operations.build_operation("shuorenhua", {"text": "原文。"})["source_identity"]["version"], "2.7.0")
                path = root / "vendor/shuorenhua/upstream-skill.md"
                path.write_text(path.read_text(encoding="utf-8") + "\nTampered\n", encoding="utf-8")
                with self.assertRaises(ValueError):
                    operations.build_operation("shuorenhua", {"text": "原文。"})
                lock = root / "vendor/shuorenhua/source.bundle.json"
                value = json.loads(lock.read_text(encoding="utf-8"))
                value["files"][1]["lf_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
                lock.write_text(json.dumps(value), encoding="utf-8")
                with self.assertRaises(ValueError):
                    operations.build_operation("shuorenhua", {"text": "原文。"})


if __name__ == "__main__":
    unittest.main()
