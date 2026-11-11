#!/usr/bin/env python3
"""Behavior checks for the pinned, bounded, read-only lieflat adapter."""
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
import lieflat_check as adapter


ROOT = Path(__file__).absolute().parent.parent
SAMPLE = "这不是一个格式问题，而是需要核对来源。关键是：资料需要保留。"


class LieflatTests(unittest.TestCase):
    def run_cli(self, operation, path="-", *, payload=None, tool=None):
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1"}
        completed = subprocess.run(
            [sys.executable, "-B", str(tool or ROOT / "scripts/lieflat_check.py"), operation, str(path)],
            input=payload, capture_output=True, env=env, timeout=30,
        )
        return completed.returncode, json.loads(completed.stdout.decode("utf-8"))

    def test_stdin_file_and_input_unchanged(self):
        text = (SAMPLE + "\r\n") * 25
        code, stdin = self.run_cli("check", payload=text.encode("utf-8"))
        self.assertEqual(code, 0)
        self.assertFalse(stdin["authorship_detection"])
        self.assertEqual(stdin["writing_quality"], "unverified")
        self.assertTrue(stdin["observations"])
        self.assertNotIn("advice", json.dumps(stdin))
        with tempfile.TemporaryDirectory(prefix="lieflat-input-") as raw:
            path = Path(raw).resolve() / "article.md"
            path.write_bytes(text.encode("utf-8"))
            before = path.read_bytes()
            code, result = self.run_cli("check", path)
            self.assertEqual(code, 0)
            self.assertEqual(result, stdin)
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual([entry.name for entry in Path(raw).resolve().iterdir()], ["article.md"])

    def test_literals_facts_and_machine_evidence_are_masked(self):
        text = (f'“{SAMPLE}”\n\n```text\n{SAMPLE}\n```\n\n'
                f'> {SAMPLE}\n\n`{SAMPLE}`\n\nPASS {SAMPLE}\n')
        result = adapter.check(text)
        self.assertGreater(sum(result["raw_statistics"]["rule_counts"].values()), 0)
        self.assertEqual(sum(result["masked_statistics"]["rule_counts"].values()), 0)
        self.assertEqual(result["observations"], [])
        original = "版本 v2.1.0 为 25 ms。\r\n" + SAMPLE
        masked, _ = adapter._masked(original)
        self.assertEqual(len(masked), len(original))
        self.assertEqual([i for i, c in enumerate(masked) if c in "\r\n"],
                         [i for i, c in enumerate(original) if c in "\r\n"])
        self.assertNotIn("25 ms", masked)
        self.assertTrue(masked.endswith(SAMPLE))

    def test_candidates_keep_counts_caps_and_semantic_unknown(self):
        paragraph = "这是需要核对资料并保持说明事实完整的一段文字，包含具体工作背景和可复核的处理动作。"
        text = "\n\n".join([paragraph] * 180)
        result = adapter.candidates(text)
        self.assertLessEqual(result["shown"], 100)
        self.assertGreater(result["total"], result["shown"])
        self.assertTrue(result["truncated"])
        self.assertTrue(result["upstream_meta"]["truncated"])
        self.assertEqual(result["total"], sum(group["total"] for group in result["groups"].values()))
        self.assertEqual(result["shown"], sum(group["shown"] for group in result["groups"].values()))
        for group in result["groups"].values():
            self.assertEqual(group["truncated"], group["shown"] < group["total"])
            for item in group["items"]:
                self.assertEqual(item["semantic_judgment"], "unverified")
        code, cli = self.run_cli("candidates", payload=text.encode("utf-8"))
        self.assertEqual(code, 0)
        self.assertEqual(cli, result)
        self.assertIn("structure", adapter.check(text)["masked_statistics"]["metrics"])
        repeated = "这一段需要核对输入资料，保留具体来源与说明中的事实。" * 3
        candidate = adapter.candidates(repeated)
        self.assertGreater(candidate["groups"]["iso3"]["shown"], 0)
        checked = adapter.check(repeated)
        self.assertGreater(checked["masked_statistics"]["metrics"]["structure"]["三句同构/百段"], 0)

    def test_small_and_english_inputs_do_not_become_failed_gates(self):
        for text, expected in ((SAMPLE, "partial"), ("A plain English paragraph.", "not_applicable")):
            code, result = self.run_cli("check", payload=text.encode("utf-8"))
            self.assertEqual(code, 0)
            self.assertEqual(result["applicability"]["status"], expected)
            self.assertEqual(result["semantic_judgment"], "unverified")

    def test_budgets_encoding_directories_and_links(self):
        for payload in (b"a" * (adapter.MAX_BYTES + 1), b"\xff", b"bad\x00text"):
            code, result = self.run_cli("check", payload=payload)
            self.assertEqual(code, 2)
            self.assertEqual(result["status"], "error")
        with tempfile.TemporaryDirectory(prefix="lieflat-invalid-") as raw:
            directory = Path(raw).resolve()
            code, _ = self.run_cli("check", directory)
            self.assertEqual(code, 2)
            target = directory / "input.md"
            target.write_text(SAMPLE, encoding="utf-8")
            link = directory / "link.md"
            try:
                link.symlink_to(target)
            except (OSError, NotImplementedError):
                self.skipTest("host does not permit filesystem symlinks")
            code, _ = self.run_cli("check", link)
            self.assertEqual(code, 2)

    def test_installed_copy_digest_and_no_bytecode_or_source_dependency(self):
        with tempfile.TemporaryDirectory(prefix="lieflat-install-") as raw:
            destination = Path(raw).resolve() / "skill"
            (destination / "scripts/vendor/lieflat-less-ai-tone").mkdir(parents=True)
            for name in ("lieflat_check.py", "natural_prose.py", "naturalness_rules.py", "english_prose.py"):
                shutil.copyfile(ROOT / "scripts" / name, destination / "scripts" / name)
            shutil.copyfile(ROOT / "upstream.lock.json", destination / "upstream.lock.json")
            detector = destination / adapter.VENDOR_RELATIVE
            shutil.copyfile(ROOT / adapter.VENDOR_RELATIVE, detector)
            tool = destination / "scripts/lieflat_check.py"
            before_paths = sorted(path.relative_to(destination).as_posix() for path in destination.rglob("*"))
            code, result = self.run_cli("check", payload=SAMPLE.encode("utf-8"), tool=tool)
            self.assertEqual(code, 0)
            self.assertTrue(result["source"]["license"])
            detector.write_bytes(detector.read_bytes().replace(b"\n", b"\r\n"))
            code, _ = self.run_cli("check", payload=SAMPLE.encode("utf-8"), tool=tool)
            self.assertEqual(code, 0, "LF-normalized source digest accepts CRLF installs")
            with detector.open("ab") as stream:
                stream.write(b"\nraise RuntimeError('must never execute')\n")
            code, failure = self.run_cli("check", payload=SAMPLE.encode("utf-8"), tool=tool)
            self.assertEqual(code, 2)
            self.assertIn("digest mismatch", failure["detail"])
            self.assertEqual(before_paths, sorted(path.relative_to(destination).as_posix() for path in destination.rglob("*")))
            self.assertFalse(list(destination.rglob("__pycache__")))

    def test_candidate_excerpt_clipping_is_reported(self):
        text = "资料需要核对具体来源并完整保留说明事实。" * 40
        result = adapter.candidates(text)
        item = result["groups"]["rename"]["items"][0]
        self.assertIn("para", item["text_truncated"])
        self.assertEqual(len(item["para"]), adapter.MAX_EXCERPT)
        self.assertEqual(item["semantic_judgment"], "unverified")

    def test_unicode_json_stdout_without_utf8_mode_or_encoding_environment(self):
        env = {key: value for key, value in os.environ.items()
               if key.upper() not in {"PYTHONUTF8", "PYTHONIOENCODING"}}
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        text = (SAMPLE * 3 + "😀\n\n") * 2
        for name, operation, payload in (
            ("lieflat_check.py", "candidates", text),
            ("natural_prose.py", "check", "当谈到😀可靠性时，需要先核对来源。这就是为什么需要原始记录。"),
        ):
            with self.subTest(tool=name):
                completed = subprocess.run(
                    [sys.executable, "-X", "utf8=0", "-B", str(ROOT / "scripts" / name), operation, "-"],
                    input=payload.encode("utf-8"), capture_output=True, env=env, timeout=30,
                )
                self.assertEqual(completed.returncode, 0, completed.stderr)
                result = json.loads(completed.stdout.decode("utf-8"))
                self.assertEqual(result["status"], "ok")
                self.assertIn("😀".encode("utf-8"), completed.stdout)


if __name__ == "__main__":
    unittest.main()
