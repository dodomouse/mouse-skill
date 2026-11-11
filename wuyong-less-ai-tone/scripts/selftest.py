#!/usr/bin/env python3
"""Behavior tests, runnable unchanged from an independent skill installation."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import natural_prose as prose


ROOT = Path(__file__).resolve().parent
RESIDUE = "如果你愿意，我还可以继续帮你改写。"
PROMO = "这项变化具有重要意义，也为后续工作奠定了坚实基础。"


class NaturalProseTests(unittest.TestCase):
    def codes(self, text, **kwargs):
        return {item["code"] for item in prose.check(text, **kwargs)["findings"]}

    def test_five_observation_families_and_exact_unicode_locations(self):
        samples = {
            "assistant_residue": RESIDUE,
            "inflated_promotional_cluster": PROMO,
            "formulaic_structure_cluster": "首先，核对输入。其次，比较差异。最后，记录结论。",
            "repetitive_opening_rhythm": "值得注意的是，甲需要复核。值得注意的是，乙需要复核。值得注意的是，丙需要复核。",
            "translationese_cluster": "当谈到可靠性时，需要核对输入。这就是为什么需要保存原始记录。",
        }
        for code, sample in samples.items():
            with self.subTest(code=code):
                text = "文稿 🐭\r\n\r\n" + sample
                result = prose.check(text)
                self.assertEqual({code}, {item["code"] for item in result["findings"]})
                for item in result["findings"]:
                    self.assertEqual(text[item["start"]:item["end"]], item["exact_text"])
                    self.assertEqual(item["line"], 3)
                    self.assertEqual(text.splitlines()[2][item["column"]-1:][:len(item["exact_text"])], item["exact_text"])
                self.assertFalse(result["authorship_detection"])
                self.assertEqual(result["writing_quality"], "unverified")

    def test_common_words_are_not_banned(self):
        for text in (
            "这项调整具有重要意义，但结论仍取决于后续数据。",
            "首先，核对输入。其次，比较结果。",
            "值得注意的是，甲需要复核。值得注意的是，乙需要复核。",
            "当谈到可靠性时，需要先说明测量条件。",
            "结论仍需要后续验证；当前资料不足以证明支持这一功能。",
            "我无法提供没有依据的认证结论。",
        ):
            with self.subTest(text=text):
                self.assertEqual(self.codes(text), set())

    def test_same_promotional_phrase_requires_repetition_threshold(self):
        text = "这项变化具有重要意义。"
        self.assertEqual(self.codes(text * 2), set())
        self.assertEqual(self.codes(text * 3), {"inflated_promotional_cluster"})

    def test_personal_scene_allows_deliberate_rhythm(self):
        self.assertEqual(self.codes(PROMO, scene="personal"), set())
        text = "值得注意的是，这里需要复核。"
        self.assertEqual(self.codes(text * 3, scene="personal"), set())
        self.assertEqual(self.codes(text * 4, scene="personal"), {"repetitive_opening_rhythm"})

    def test_repeated_contrast_is_observed_without_global_ban(self):
        text = "这不是一个故障，而是一个边界。"
        self.assertEqual(self.codes(text), set())
        self.assertEqual(self.codes(text * 3), {"repetitive_opening_rhythm"})

    def test_numbered_instructions_and_engineering_reporting_are_preserved(self):
        steps = "1. 首先，核对输入。\n2. 其次，比较差异。\n3. 最后，记录结论。"
        self.assertEqual(self.codes(steps), set())
        report = RESIDUE + "首先，核对输入。其次，比较差异。最后，记录结论。"
        self.assertEqual(self.codes(report, scene="engineering"), set())

    def test_quotes_code_and_links_are_not_editorial_targets(self):
        wrappers = (
            lambda value: f"他说：“{value}”",
            lambda value: f"`{value}`",
            lambda value: f"``示例 `{value}` ``",
            lambda value: f"```text\n{value}\n```\n",
            lambda value: f"~~~~text\r\n{value}\r\n~~~~\r\n",
            lambda value: f"> {value}\n{value}\n",
            lambda value: f"[{value}](https://example.test/a_(b))",
            lambda value: f"[{value}][ref]\n\n[ref]: https://example.test\n",
            lambda value: f"<pre>{value}</pre>",
        )
        for wrap in wrappers:
            with self.subTest(text=wrap(RESIDUE)):
                self.assertEqual(self.codes(wrap(RESIDUE)), set())

    def test_code_protection_does_not_swallow_following_prose(self):
        text = f"````text\n{RESIDUE}\n```\n````\n\n{RESIDUE}"
        result = prose.check(text)
        self.assertEqual(len(result["findings"]), 1)
        self.assertEqual(result["findings"][0]["start"], text.rfind(RESIDUE))

    def test_unclosed_fence_reports_coverage_limit_and_preserves_bytes(self):
        before = "```text\n" + RESIDUE
        self.assertEqual(prose.check(before)["format_warnings"][0]["code"], "unclosed_code_fence")
        self.assertEqual(prose.compare(before, "```text\n已改写")["status"], "blocked")

    def test_explicit_facts_skip_findings_and_survive_edits(self):
        self.assertEqual(self.codes(PROMO, protected_text=(PROMO,)), set())
        before = "值得注意的是，仅 Linux 支持导出。"
        result = prose.compare(before, "Linux 支持导出。", protected_text=("仅 Linux 支持导出。",))
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(prose.compare(before, "仅 Linux 支持导出。", protected_text=("仅 Linux 支持导出。",))["status"], "pass")

    def test_bad_protection_contract_is_rejected(self):
        for value in (("missing",), ("",), (False,)):
            with self.subTest(value=value), self.assertRaises(ValueError):
                prose.check("原文", protected_text=value)

    def test_natural_rewrite_preserves_supported_content(self):
        before = "值得注意的是，导出任务失败后不会自动重试。综上所述，用户需要手动重新提交。"
        after = "导出任务失败后不会自动重试，需要手动重新提交。"
        result = prose.compare(before, after)
        self.assertEqual(result["status"], "pass")
        self.assertEqual(result["semantic_preservation"], "unverified")

    def test_number_unit_date_version_identifier_and_quote_changes_block(self):
        before = 'ScopeOne 使用 APIClient，在 2026-08-29 的 v2.1.3 中达到 1 MSPS，限制为 -12.5%。重量 10 kg。引用“原话”。'
        for old, new in (("ScopeOne", "ScopeTwo"), ("APIClient", "OtherClient"), ("2026-08-29", "2026-08-30"),
                         ("v2.1.3", "v2.1.4"), ("1 MSPS", "2 MSPS"), ("-12.5%", "12.5%"),
                         ("10 kg", "10 lb"), ("原话", "新话")):
            with self.subTest(old=old):
                self.assertEqual(prose.compare(before, before.replace(old, new))["status"], "blocked")

    def test_code_citations_and_urls_remain_byte_stable(self):
        before = "运行 `x = 1`，见 [说明](https://example.test/a) 和 [1]。"
        for old, new in (("x = 1", "x = 2"), ("/a", "/b"), ("[1]", "[2]"), ("说明", "指南")):
            with self.subTest(old=old):
                self.assertEqual(prose.compare(before, before.replace(old, new))["status"], "blocked")

    def test_numbers_are_ordered_not_a_bag(self):
        self.assertEqual(prose.compare("甲 10 ms，乙 20 ms。", "甲 20 ms，乙 10 ms。")["status"], "blocked")

    def test_chinese_units_are_bound_to_quantities(self):
        for old, new in (("10 毫秒", "10 秒"), ("2 千米", "2 米"), ("3万元", "3元"), ("10公斤", "10克"),
                         ("10 千米/小时", "10 千米/秒"), ("10 km/h", "10 km/s")):
            with self.subTest(old=old):
                self.assertEqual(prose.compare(f"限值为 {old}。", f"限值为 {new}。")["status"], "blocked")

    def test_numeric_comparison_operators_are_literal_bounds(self):
        for before, after in (("> 10 ms", "≥ 10 ms"), ("<10", "≤10"),
                              (">= -12.5%", "> -12.5%"), ("<= 2 kg", "< 2 kg"),
                              ("约 ≥ 40 人次", "约 > 40 人次"),
                              ("10 < x", "10 <= x"), ("10 < x", "10 ≤ x"),
                              ("10 < 20", "10 < 30"), ("10<20", "11<20"),
                              ("10 ms <= 20 ms", "10 ms <= 21 ms")):
            with self.subTest(before=before):
                self.assertEqual(prose.compare(f"限值 {before}。", f"限值 {after}。")["status"], "blocked")

    def test_numeric_qualifiers_and_person_visits_cannot_silently_change(self):
        for before, after in (("约 30 人", "30 人"), ("至少 40 人次", "至多 40 人次"),
                              ("不超过 5 个", "超过 5 个"), ("超过 3 MB", "3 MB"),
                              ("大约 1.5 小时", "1.5 小时"), ("不足 8 次", "至少 8 次"),
                              ("40 人次", "40 人"), ("40 人次/小时", "40 人/小时")):
            with self.subTest(before=before):
                self.assertEqual(prose.compare(f"记录为{before}。", f"记录为{after}。")["status"], "blocked")
        self.assertEqual(prose.compare("值得注意的是，限值至少 40 人次。", "限值至少 40 人次。")["status"], "pass")

    def test_closed_yaml_frontmatter_is_literal_with_bom_and_line_endings(self):
        for newline in ("\n", "\r\n", "\r"):
            for bom in ("", "\ufeff"):
                with self.subTest(newline=repr(newline), bom=bool(bom)):
                    header = bom + newline.join(("---", "title: 原题", "enabled: false", "---", ""))
                    before = header + "值得注意的是，正文需要核对。"
                    self.assertEqual(prose.compare(before, before.replace("原题", "新题"))["status"], "blocked")
                    self.assertEqual(prose.compare(before, before.replace("false", "true"))["status"], "blocked")
                    after = header + "正文需要核对。"
                    self.assertEqual(prose.compare(before, after)["status"], "pass")
                    finding = prose.check(header + RESIDUE)["findings"][0]
                    self.assertEqual(finding["start"], len(header))
                    self.assertEqual((header + RESIDUE)[finding["start"]:finding["end"]], finding["exact_text"])
                    self.assertEqual(finding["line"], 5)
        before = '---\n"page:title": 原题\n...\n正文。'
        self.assertEqual(prose.compare(before, before.replace("原题", "新题"))["status"], "blocked")
        for body in ("summary: |\n  第一行。\n  第二行。", "tags:\n- alpha\n- beta", "tags: # preserved\n  - alpha\n  - beta"):
            before = "---\n# Metadata\n" + body + "\n---\n正文。"
            after = before.replace("第一行", "改变行").replace("alpha", "gamma")
            with self.subTest(metadata=body):
                self.assertEqual(prose.compare(before, after)["status"], "blocked")

    def test_frontmatter_detection_does_not_freeze_horizontal_rules_or_unclosed_blocks(self):
        cases = (
            ("正文。\n\n---\n\n值得注意的是，后文需要核对。", "正文。\n\n---\n\n后文需要核对。"),
            ("---\n\n正文需要核对。\n\n---\n\n结束。", "---\n\n正文需要复核。\n\n---\n\n结束。"),
            ("---\ntitle: 原题\n正文需要核对。", "---\ntitle: 新题\n正文需要复核。"),
            ("---\nNote: review this point.\n\nThis paragraph is prose.\n\n---\nDone.",
             "---\nNote: review this point.\n\nThis paragraph is ordinary prose.\n\n---\nDone."),
        )
        for before, after in cases:
            with self.subTest(before=before):
                self.assertEqual(prose.compare(before, after)["status"], "pass")

    def test_numeric_guards_preserve_code_quotes_and_allow_normal_punctuation_edits(self):
        before = '引用“至少 40 人次”，运行 `x >= 10`。\r\n限值至少 40 人次，建议核对。'
        after = '引用“至少 40 人次”，运行 `x >= 10`。\r\n限值至少 40 人次；请核对。'
        self.assertEqual(prose.compare(before, after)["status"], "pass")
        for old, new in (("“至少 40 人次”", "“至少 40 人”"), ("`x >= 10`", "`x > 10`")):
            with self.subTest(old=old):
                self.assertEqual(prose.compare(before, before.replace(old, new))["status"], "blocked")

    def test_nonliteral_negation_responsibility_and_commitment_remain_semantically_unverified(self):
        before = "乙组尚未承诺负责审核，甲组正在测试，完成后才可能发布。"
        after = "乙组承诺负责审核，甲组已经测试，马上发布。"
        result = prose.compare(before, after)
        self.assertEqual(result["semantic_preservation"], "unverified")
        self.assertEqual(result["oracle_scope"], "ordered_protected_literals_and_lexical_anchors_only")

    def test_shortcut_reference_at_eof_cannot_be_deleted_or_retargeted(self):
        before = "[guide]: https://example.test/manual\n\n[guide]"
        self.assertEqual(prose.compare(before, before.replace("\n\n[guide]", "\n\n[other]"))["status"], "blocked")

    def test_lowercase_verification_result_is_protected(self):
        for status in ("pass", "fail", "skip"):
            with self.subTest(status=status):
                self.assertEqual(prose.compare(f"验证结果：{status}。\n工作已完成。", "工作已完成。")["status"], "blocked")

    def test_bare_url_parentheses_and_multiline_ascii_quotes_are_protected(self):
        before = '链接 https://example.test/a_(b)/source。\n引用："first\nsecond"。'
        for old, new in (("/source", "/other"), ("second", "changed")):
            with self.subTest(old=old):
                self.assertEqual(prose.compare(before, before.replace(old, new))["status"], "blocked")
        self.assertEqual(self.codes('"引语\n' + RESIDUE + '"'), set())

    def test_markdown_link_does_not_freeze_adjacent_prose_or_emphasis(self):
        link = "[手册](https://example.invalid/manual)"
        for before, after in ((f"详见{link}中的说明。", f"详见{link}中的介绍。"),
                              (f"详见{link}中的**说明**。", f"详见{link}中的说明。")):
            with self.subTest(before=before):
                self.assertEqual(prose.compare(before, after)["status"], "pass")
        self.assertEqual(prose.compare(f"详见{link}中的说明。",
                                       f"详见{link.replace('/manual', '/other')}中的说明。")["status"], "blocked")

    def test_lone_cr_is_a_line_break_without_changing_source_offsets(self):
        text = "> 引用。\r\r" + RESIDUE
        findings = prose.check(text)["findings"]
        self.assertEqual(len(findings), 1)
        self.assertEqual((findings[0]["line"], findings[0]["column"]), (3, 1))
        self.assertEqual(findings[0]["start"], len("> 引用。\r\r"))

    def test_semantic_blind_spots_never_claim_truth(self):
        result = prose.compare("仅 Linux 支持导出。", "Linux 支持导出。")
        self.assertEqual(result["semantic_preservation"], "unverified")
        self.assertEqual(result["oracle_scope"], "ordered_protected_literals_and_lexical_anchors_only")

    def test_engineering_status_lines_and_system_time_cannot_disappear(self):
        before = "验证：FAIL，exit code 1\n风险：unverified\n系统时间：2026-09-19 17:00:00 +08:00"
        self.assertEqual(prose.compare(before, "验证完成。")["status"], "blocked")

    def test_findings_are_bounded_but_not_silently_lost(self):
        result = prose.check((RESIDUE + "\n") * 105)
        self.assertEqual((result["shown"], result["total"], result["truncated"]), (100, 105, True))

    def test_input_budget_and_unknown_scene_fail_explicitly(self):
        with self.assertRaises(ValueError):
            prose.check("x" * (prose.MAX_BYTES + 1))
        with self.assertRaises(ValueError):
            prose.check("text", scene="unknown")
        with self.assertRaises(ValueError):
            prose.check("text\x00")

    def test_copied_runtime_cli_needs_no_original_repository(self):
        with tempfile.TemporaryDirectory(prefix="natural-prose-") as raw:
            directory = Path(raw).resolve()
            for name in ("natural_prose.py", "naturalness_rules.py", "english_prose.py"):
                shutil.copyfile(ROOT / name, directory / name)
            tool = directory / "natural_prose.py"
            env = dict(os.environ)
            env.pop("PYTHONDONTWRITEBYTECODE", None)
            env.pop("PYTHONPATH", None)
            completed = subprocess.run([sys.executable, "-X", "utf8", str(tool), "check", "-"],
                                       input=RESIDUE, encoding="utf-8", capture_output=True, cwd=directory, env=env)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            result = json.loads(completed.stdout)
            self.assertEqual(result["style_status"], "review_suggested")
            self.assertEqual(sorted(path.name for path in directory.iterdir()), ["english_prose.py", "natural_prose.py", "naturalness_rules.py"])

    def test_cli_preserves_crlf_and_enforces_protection_exit_codes(self):
        with tempfile.TemporaryDirectory(prefix="natural-prose-cli-") as raw:
            directory = Path(raw).resolve()
            before, after, protected = (directory / name for name in ("before.md", "after.md", "facts.json"))
            before.write_bytes(("正文\r\n" + RESIDUE).encode())
            scanned = subprocess.run([sys.executable, "-X", "utf8", "-B", str(ROOT / "natural_prose.py"), "check", str(before)], capture_output=True, encoding="utf-8")
            self.assertEqual(json.loads(scanned.stdout)["findings"][0]["start"], len("正文\r\n"))
            before.write_text("仅 Linux 支持导出。", encoding="utf-8")
            after.write_text("Linux 支持导出。", encoding="utf-8")
            protected.write_text(json.dumps(["仅 Linux 支持导出。"]), encoding="utf-8")
            argv = [sys.executable, "-X", "utf8", "-B", str(ROOT / "natural_prose.py"), "compare", str(before), str(after), "--protect-file", str(protected)]
            result = subprocess.run(argv, capture_output=True, encoding="utf-8")
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertEqual(json.loads(result.stdout)["status"], "blocked")
            protected.write_text('{"not":"an array"}', encoding="utf-8")
            self.assertEqual(subprocess.run(argv, capture_output=True).returncode, 2)

    def test_copied_skill_scans_and_compares_without_mutating_documents(self):
        with tempfile.TemporaryDirectory(prefix="less-ai-tone-skill-") as raw:
            directory = Path(raw).resolve()
            installed = directory / "wuyong-less-ai-tone"
            shutil.copytree(ROOT.parent, installed, ignore=shutil.ignore_patterns("__pycache__"))
            before, after = directory / "before.md", directory / "after.md"
            original = "值得注意的是，接口超时为 10 ms，版本 v2.1.3。\r\n"
            candidate = "接口超时为 10 ms，版本 v2.1.3。\r\n"
            before.write_bytes(original.encode("utf-8"))
            after.write_bytes(candidate.encode("utf-8"))
            tool = installed / "scripts" / "natural_prose.py"
            env = dict(os.environ)
            env.pop("PYTHONPATH", None)
            for args in (("check", str(before)), ("compare", str(before), str(after))):
                result = subprocess.run([sys.executable, "-X", "utf8", str(tool), *args],
                                        cwd=directory, env=env, capture_output=True, encoding="utf-8")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout)["status"], "ok" if args[0] == "check" else "pass")
            self.assertEqual(before.read_bytes(), original.encode("utf-8"))
            self.assertEqual(after.read_bytes(), candidate.encode("utf-8"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
