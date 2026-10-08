#!/usr/bin/env python3
"""Check the installed STC CLI against real upstream findings and copy installation."""
from pathlib import Path
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest


SKILL = Path(__file__).resolve().parents[1]
VENDOR = SKILL / "scripts" / "vendor"
BAD = "对配置文件进行修改。\n"
CLEAN = "服务每 30 秒保存一次状态。\n"


class SimplifiedTechnicalChineseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="stc-selftest-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.cwd = self.root / "project with 中文"
        self.cwd.mkdir()
        self.cli = SKILL / "scripts" / "check.py"
        self.env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1"}

    def run_cli(self, *args, text=BAD, expected=0, cli=None):
        result = subprocess.run(
            [sys.executable, "-X", "utf8", "-B", str(cli or self.cli), *map(str, args)],
            input=text, text=True, encoding="utf-8", capture_output=True,
            cwd=self.cwd, env=self.env, timeout=30,
        )
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        return result

    def run_installer(self, source, install_root, mode):
        env = {**self.env, "AISKILL_SKILLS_ROOT": str(install_root)}
        if os.name == "nt":
            shell = shutil.which("pwsh") or shutil.which("powershell")
            if not shell:
                self.skipTest("PowerShell is unavailable; native Windows installer unverified")
            command = [shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(source / "scripts/install.ps1"), mode]
        else:
            shell = shutil.which("bash")
            if not shell:
                self.skipTest("bash is unavailable; native POSIX installer unverified")
            command = [shell, str(source / "scripts/install.sh"), mode]
        result = subprocess.run(command, env=env, cwd=self.cwd, text=True, encoding="utf-8", capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return install_root / SKILL.name

    @staticmethod
    def copy_source(target):
        shutil.copytree(SKILL, target, ignore=shutil.ignore_patterns("__pycache__", "_artifacts", ".pytest_cache", ".DS_Store"))

    @staticmethod
    def is_link(path):
        return path.is_symlink() or bool(getattr(path.lstat(), "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))

    def test_default_diagnostic_and_strict_exit(self):
        default = json.loads(self.run_cli("--json", "-").stdout)
        strict = json.loads(self.run_cli("--json", "--strict", "-", expected=1).stdout)
        self.assertEqual(default, strict)
        self.assertGreater(default["必须"], 0)
        self.assertTrue(any(f["rule"] == "1.4" for f in default["findings"]))
        self.assertEqual(default["findings"][0]["path"], "<stdin>")

    def test_should_only_is_not_a_strict_failure(self):
        report = json.loads(self.run_cli(
            "--strict", "--json", "--no-vocab", "-", text="缓存上限为 3MB。\n"
        ).stdout)
        self.assertEqual(report["必须"], 0)
        self.assertGreater(report["建议"], 0)
        self.assertEqual(report["findings"][0]["rule"], "5.1")

    def test_clean_text_passes(self):
        report = json.loads(self.run_cli("--strict", "--json", "-", text=CLEAN).stdout)
        self.assertEqual(report, {"findings": [], "必须": 0, "建议": 0})

    def test_relative_file_unicode_and_read_only(self):
        path = self.cwd / "技术 说明.md"
        original = ("保存文件。\n\n" + BAD).encode("utf-8")
        path.write_bytes(original)
        report = json.loads(self.run_cli("--json", path.name).stdout)
        self.assertTrue(any(f["rule"] == "1.4" and f["line"] == 3 for f in report["findings"]))
        self.assertEqual(report["findings"][0]["path"], path.name)
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(list(self.cwd.iterdir()), [path])

    def test_multiple_files_and_absolute_paths(self):
        paths = [self.cwd / "一.md", self.root / "二.md"]
        for path in paths:
            path.write_text(BAD, encoding="utf-8")
        report = json.loads(self.run_cli("--json", paths[0].name, paths[1]).stdout)
        self.assertEqual({f["path"] for f in report["findings"]}, {paths[0].name, str(paths[1])})

    def test_code_and_original_markup_are_preserved(self):
        protected = """---
description: 请进行安装。
---

```text
请进行安装。
```

`请进行安装。`

<!-- stc:off -->
请进行安装。
<!-- stc:on -->

<!-- stc:skip -->
请进行安装。

保存文件。
"""
        path = self.cwd / "protected.md"
        path.write_text(protected, encoding="utf-8")
        report = json.loads(self.run_cli("--json", "--strict", path.name).stdout)
        self.assertEqual(report["findings"], [])
        self.assertEqual(path.read_text(encoding="utf-8"), protected)

    def test_kind_forwarding(self):
        operation = json.loads(self.run_cli("--json", "--kind", "操作", "-", text="请保存文件。\n").stdout)
        description = json.loads(self.run_cli("--json", "--kind", "描述", "-", text="请保存文件。\n").stdout)
        self.assertGreater(operation["必须"], description["必须"])
        self.assertTrue(any(f["rule"] == "2.3" for f in operation["findings"]))

    def test_relative_custom_vocabulary_and_disable_flag(self):
        shutil.copyfile(VENDOR / "词表.md", self.cwd / "词表 副本.md")
        report = json.loads(self.run_cli("--json", "--vocab", "词表 副本.md", "-").stdout)
        self.assertTrue(any(f["rule"] == "1.4" for f in report["findings"]))
        disabled = json.loads(self.run_cli("--json", "--no-vocab", "-").stdout)
        self.assertEqual(disabled["findings"], [])

    def test_threshold_and_counterexample_flags(self):
        small_limit = json.loads(self.run_cli("--json", "--max-desc", "2", "-", text="保存文件。\n").stdout)
        self.assertTrue(any(f["rule"] == "2.1" for f in small_limit["findings"]))
        sample = "不批准：" + BAD
        skipped = json.loads(self.run_cli("--json", "-", text=sample).stdout)
        checked = json.loads(self.run_cli("--json", "--check-counterexamples", "-", text=sample).stdout)
        self.assertEqual(skipped["findings"], [])
        self.assertGreater(checked["必须"], 0)

    def test_text_output_and_quiet_summary(self):
        output = self.run_cli("-").stdout
        self.assertIn("<stdin>:1: [1.4][必须]", output)
        quiet = self.run_cli("--quiet", "-").stdout
        self.assertIn("必须", quiet)
        self.assertNotIn("<stdin>", quiet)

    def test_invalid_input_is_failure(self):
        self.run_cli(expected=2)
        missing = self.run_cli("不存在.md", expected=2)
        self.assertIn("STC input error:", missing.stderr)
        self.run_cli("--kind", "invalid", "-", expected=2)
        path = self.cwd / "invalid.md"
        path.write_bytes(b"\xff\xfe")
        invalid = self.run_cli(path.name, expected=2)
        self.assertIn("STC input error:", invalid.stderr)

    def test_help_lists_upstream_options(self):
        help_text = self.run_cli("--help").stdout
        for flag in ("--strict", "--json", "--kind", "--vocab", "--no-vocab", "--max-op", "--max-desc", "--check-counterexamples"):
            self.assertIn(flag, help_text)

    def test_upstream_examples(self):
        before = json.loads(self.run_cli("--json", "--strict", VENDOR / "examples/before.md", expected=1).stdout)
        after = json.loads(self.run_cli("--json", "--strict", VENDOR / "examples/after.md").stdout)
        self.assertGreater(before["必须"], 0)
        self.assertEqual(after["必须"], 0)

    def test_upstream_regression_suite(self):
        result = subprocess.run(
            [sys.executable, "-X", "utf8", "-B", "-m", "unittest", "discover", "-s", str(VENDOR / "tests")],
            cwd=self.cwd, env=self.env, text=True, encoding="utf-8", capture_output=True, timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertRegex(result.stderr, r"Ran [1-9][0-9]* tests")
        self.assertFalse(list(VENDOR.rglob("__pycache__")))

    def test_copy_install_is_self_contained(self):
        source = self.root / "source" / SKILL.name
        self.copy_source(source)
        install_root = self.root / "installed skills"
        installed = self.run_installer(source, install_root, "--copy")
        self.assertFalse(self.is_link(installed))
        marker = json.loads((installed / ".aiskill-managed.json").read_text(encoding="utf-8-sig"))
        self.assertEqual(marker["install_kind"], "copy")
        self.assertEqual(Path(marker["source_path"]), source)
        self.assertEqual(list(installed.rglob("SKILL.md")), [installed / "SKILL.md"])
        for name in ("规范.md", "词表.md", "LICENSE", "LICENSE-CC-BY-4.0", "tools/check.py", "tests/test_check.py"):
            self.assertEqual((installed / "scripts/vendor" / name).read_bytes(), (VENDOR / name).read_bytes())
        shutil.rmtree(source)
        report = json.loads(self.run_cli("--json", "--strict", "-", expected=1, cli=installed / "scripts/check.py").stdout)
        self.assertGreater(report["必须"], 0)
        self.assertFalse(list(installed.rglob("__pycache__")))

    def test_explicit_copy_converts_a_link_install(self):
        source = self.root / "source" / SKILL.name
        self.copy_source(source)
        install_root = self.root / "installed skills"
        installed = self.run_installer(source, install_root, "--link")
        if not self.is_link(installed):
            self.skipTest("Host cannot create symlink/junction; link-to-copy transition unverified")
        self.run_installer(source, install_root, "--copy")
        self.assertFalse(self.is_link(installed))
        marker = json.loads((installed / ".aiskill-managed.json").read_text(encoding="utf-8-sig"))
        self.assertEqual(marker["install_kind"], "copy")
        shutil.rmtree(source)
        self.run_cli("--strict", "--json", "-", text=CLEAN, cli=installed / "scripts/check.py")

    @unittest.skipIf(os.name == "nt", "double quotes are invalid in Windows filenames")
    def test_copy_marker_escapes_quoted_source_path(self):
        source = self.root / 'source "quoted" 中文' / SKILL.name
        self.copy_source(source)
        installed = self.run_installer(source, self.root / 'destination "quoted" 中文', "--copy")
        marker = json.loads((installed / ".aiskill-managed.json").read_text(encoding="utf-8"))
        self.assertEqual(marker["source_path"], str(source))
        self.assertEqual(marker["skill_name"], SKILL.name)
        self.run_cli("--json", "-", cli=installed / "scripts/check.py")


if __name__ == "__main__":
    unittest.main()
