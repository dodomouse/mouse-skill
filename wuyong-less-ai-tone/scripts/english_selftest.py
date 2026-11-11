#!/usr/bin/env python3
"""Behavior checks for finite English candidates, protection and shared budgets."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
import natural_prose as prose


ROOT = Path(__file__).absolute().parent
WRAPPER = "I hope this helps."
PROMO = "It was a pivotal moment and a powerful testament to progress."
STAGING = "Let's explore the design.\n\nHere's what you need to know."
QUALIFIER = "The proposal could potentially possibly improve delivery."


class EnglishProseTests(unittest.TestCase):
    def codes(self, text, **kwargs):
        return {finding["code"] for finding in prose.check(text, **kwargs)["findings"]}

    def test_families_and_precise_unicode_crlf_positions(self):
        for code, sample in (
            ("english_assistant_wrapper", WRAPPER),
            ("english_significance_cluster", PROMO),
            ("english_repeated_scaffolding", STAGING),
            ("english_qualifier_stack", QUALIFIER),
        ):
            with self.subTest(code=code):
                text = "中文 😀\r\n\r\n" + sample
                result = prose.check(text)
                self.assertEqual({code}, {finding["code"] for finding in result["findings"]})
                for finding in result["findings"]:
                    self.assertEqual(finding["exact_text"], text[finding["start"]:finding["end"]])
                    line = text.splitlines()[finding["line"] - 1]
                    self.assertEqual(finding["exact_text"], line[finding["column"] - 1:][:len(finding["exact_text"])])
                self.assertTrue(result["diagnostic_only"])
                self.assertFalse(result["authorship_detection"])
                self.assertEqual(result["writing_quality"], "unverified")
                self.assertEqual(result["semantic_preservation"], "unverified")
        lone_cr = prose.check("Input 😀\r" + WRAPPER)["findings"][0]
        self.assertEqual(lone_cr["line"], 2)
        self.assertEqual(lone_cr["column"], 1)

    def test_normal_words_punctuation_hedges_and_single_weak_features_are_not_errors(self):
        for text in (
            "The robust parser applies the feature gate. Perhaps the migration needs another test.",
            "The result is preserved by the service, and the owner is recorded automatically.",
            "A high-quality tool is useful; cross-functional teams still need review—carefully.",
            "The event was a pivotal moment for the organization.",
            "Let's explore this design.",
            "That distinction matters.",
            "The treatment could potentially improve outcomes, but the sample is small.",
            "The service may perhaps improve availability under the tested load.",
            "This is an inference based on the supplied measurements; it is not a guarantee.",
        ):
            with self.subTest(text=text):
                self.assertEqual(self.codes(text), set())

    def test_scene_sensitive_wrappers_and_repeated_rhythm(self):
        self.assertTrue(self.codes(WRAPPER + "\n" + STAGING))
        self.assertEqual(self.codes(WRAPPER + "\n" + STAGING, scene="engineering"), set())
        self.assertEqual(self.codes(PROMO, scene="personal"), set())
        self.assertEqual(self.codes(STAGING, scene="personal"), set())
        evidence = "PASS " + PROMO + "\nreturncode=0 " + QUALIFIER
        self.assertEqual(self.codes(evidence, scene="engineering"), set())

    def test_quotes_code_links_and_explicit_facts_are_not_targets(self):
        sample = WRAPPER + " " + PROMO + " " + QUALIFIER
        for wrap in (
            lambda value: f'"{value}"',
            lambda value: f'“{value}”',
            lambda value: f"`{value}`",
            lambda value: f"```text\n{value}\n```\n",
            lambda value: f"~~~text\n{value}\n~~~\n",
            lambda value: f"> {value}\n{value}\n",
            lambda value: f"[{value}](https://example.test/info)",
            lambda value: f"<pre>{value}</pre>",
        ):
            with self.subTest(wrapper=wrap):
                self.assertEqual(self.codes(wrap(sample)), set())
        self.assertEqual(self.codes(sample, protected_text=(sample,)), set())
        before = 'Version v2.1 uses 25 ms and 4 MB. "I hope this helps."'
        after = 'The configuration uses v2.1, 25 ms and 4 MB. "I hope this helps."'
        self.assertEqual(prose.compare(before, after)["status"], "pass")
        self.assertEqual(prose.compare(before, after.replace("25 ms", "26 ms"))["status"], "blocked")

    def test_chinese_and_english_share_one_output_budget(self):
        text = ((WRAPPER + "\n") * 120
                + ("这项变化具有重要意义，也为后续工作奠定了坚实基础。\n" * 4))
        result = prose.check(text)
        self.assertEqual(result["shown"], prose.MAX_FINDINGS)
        self.assertGreater(result["total"], result["shown"])
        self.assertTrue(result["truncated"])
        self.assertEqual(len(result["findings"]), prose.MAX_FINDINGS)
        self.assertTrue(all(finding["start"] < len(text) for finding in result["findings"]))
        with self.assertRaises(ValueError):
            prose.check("a" * (prose.MAX_BYTES + 1))

    def test_copied_runtime_utf8_cli_is_read_only_without_original_path(self):
        env = {key: value for key, value in os.environ.items()
               if key.upper() not in {"PYTHONUTF8", "PYTHONIOENCODING"}}
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        with tempfile.TemporaryDirectory(prefix="english-prose-copy-") as raw:
            copied = Path(raw).resolve()
            for name in ("natural_prose.py", "naturalness_rules.py", "english_prose.py"):
                shutil.copyfile(ROOT / name, copied / name)
            article = copied / "article.md"
            source = ("😀\r\n" + WRAPPER + "\r\n" + PROMO).encode("utf-8")
            article.write_bytes(source)
            before = sorted(path.name for path in copied.iterdir())
            completed = subprocess.run(
                [sys.executable, "-X", "utf8=0", "-B", str(copied / "natural_prose.py"), "check", str(article)],
                capture_output=True, env=env, timeout=30,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            result = json.loads(completed.stdout.decode("utf-8"))
            self.assertIn("english_assistant_wrapper", {finding["code"] for finding in result["findings"]})
            self.assertEqual(article.read_bytes(), source)
            self.assertEqual(sorted(path.name for path in copied.iterdir()), before)
            self.assertFalse(list(copied.rglob("__pycache__")))
            self.assertEqual(result["writing_quality"], "unverified")
            stdin = subprocess.run(
                [sys.executable, "-X", "utf8=0", "-B", str(copied / "natural_prose.py"), "check", "-"],
                input=source, capture_output=True, env=env, timeout=30,
            )
            self.assertEqual(stdin.returncode, 0, stdin.stderr)
            self.assertEqual(json.loads(stdin.stdout.decode("utf-8")), result)


if __name__ == "__main__":
    unittest.main()
