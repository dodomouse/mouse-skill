#!/usr/bin/env python3
"""Exercise the installed CLI with real rendering, without network or browser launches."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest

SKILL = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")
DRAFT = "---\ntitle: 路径验证\nlang: zh\ntemplate: doc\n---\n## 核心结论\n输出应保留用户选择。\n"


class AnswerHtmlTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not NODE:
            raise RuntimeError("Node.js 20+ is required; no render evidence collected")

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="answer-html-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.cwd = self.root / "project with 空格"
        self.cwd.mkdir()
        self.cli = SKILL / "scripts/am.mjs"

    def run_cli(self, *args, draft=DRAFT, expected=0):
        result = subprocess.run([NODE, str(self.cli), *map(str, args)], input=draft,
            text=True, capture_output=True, cwd=self.cwd, timeout=30,
            env={**os.environ, "AM_HOME": str(self.root / "ignored-home"), "CI": "1"})
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        self.assertFalse((self.root / "ignored-home").exists())
        return result

    def assert_page(self, path, content="输出应保留用户选择"):
        html = path.read_text(encoding="utf-8")
        self.assertIn("<html", html)
        self.assertIn(content, html)
        self.assertIn('id="am-source"', html)

    def test_default_cwd_and_unique_names(self):
        for _ in range(2):
            result = self.run_cli("render", "-")
            self.assertIn(str(self.cwd / "output"), result.stdout)
        pages = list((self.cwd / "output").glob("*.html"))
        self.assertEqual(len(pages), 2)
        for page in pages:
            self.assert_page(page)
        self.assertTrue((self.cwd / "output/.wuyong-answer-html/state.json").is_file())

    def test_explicit_files_and_aliases(self):
        for index, flag in enumerate(("--out", "-o", "--output")):
            path = self.cwd / f"reports/中文 空格-{index}.html"
            self.run_cli("render", "-", flag, path.relative_to(self.cwd))
            self.assert_page(path)
        self.assertFalse((self.cwd / "output").exists())

    def test_absolute_file_outside_cwd(self):
        path = self.root / "chosen/report.html"
        self.run_cli("render", "-", f"--out={path}")
        self.assert_page(path)
        self.assertFalse((self.cwd / "output").exists())

    def test_explicit_new_directory(self):
        for directory in (Path("relative results"), self.root / "absolute results"):
            self.run_cli("render", "-", "--output-dir", directory)
            target = directory if directory.is_absolute() else self.cwd / directory
            pages = list(target.glob("*.html"))
            self.assertEqual(len(pages), 1)
            self.assert_page(pages[0])

    def test_input_path_does_not_change_output_base(self):
        draft = self.cwd / "drafts/input.md"
        draft.parent.mkdir()
        draft.write_text(DRAFT, encoding="utf-8")
        self.run_cli("render", "drafts/input.md")
        self.assertEqual(len(list((self.cwd / "output").glob("*.html"))), 1)
        self.assertFalse((draft.parent / "output").exists())

    def test_option_looking_filename_after_terminator(self):
        (self.cwd / "--draft.md").write_text(DRAFT, encoding="utf-8")
        self.run_cli("render", "--", "--draft.md")
        self.assertEqual(len(list((self.cwd / "output").glob("*.html"))), 1)

    def test_patch_updates_chosen_file(self):
        self.run_cli("render", "-", "--out", "reports/page.html")
        page = self.cwd / "reports/page.html"
        self.run_cli("patch", "reports/page.html", "--panel", "核心结论", draft="## 核心结论\n更新后的结论。\n")
        self.assert_page(page, "更新后的结论")
        self.assertFalse((self.cwd / "output").exists())
        before = page.read_bytes()
        self.run_cli("patch", "reports/page.html", "--panel", "missing", expected=1)
        self.assertEqual(page.read_bytes(), before)

    def test_bad_paths_and_conflicts_fail_without_output(self):
        for args in (("--out=",), ("--output-dir=",), ("--out", "a", "--output-dir", "b"),
                     ("-o", "a", "--out", "b")):
            self.run_cli("render", "-", *args, expected=2)
        self.assertFalse((self.cwd / "output").exists())

    def test_upstream_errors_propagate(self):
        self.run_cli("render", "-", draft="", expected=2)
        self.run_cli("render", "missing.md", expected=2)
        self.assertFalse((self.cwd / "output").exists())

    def test_help_and_config_stay_local(self):
        self.assertIn("<cwd>/output", self.run_cli("--help").stdout)
        self.run_cli("help", "flow")
        self.run_cli("config", "set", "theme", "paper")
        self.assertTrue((self.cwd / "output/.wuyong-answer-html/config.json").is_file())
        self.run_cli("__update-check", expected=2)
        self.run_cli("clean", expected=2)
        self.run_cli("serve", expected=2)
        self.run_cli("theme", "add", "comic", expected=2)

    def test_copy_install_runs_without_source_repository(self):
        installed = self.root / "installed/wuyong-answer-html"
        if os.name == "nt":
            # Exercise the real Windows copy installer. Protected hosts can expose
            # a different file view to Python than to PowerShell and Node.
            subprocess.run(["powershell.exe", "-NoProfile", "-File",
                str(SKILL / "scripts/windows/install.ps1"), "--scope", "user", "--copy"],
                check=True, capture_output=True, timeout=30,
                env={**os.environ, "AISKILL_SKILLS_ROOT": str(installed.parent)})
        else:
            shutil.copytree(SKILL, installed, ignore=shutil.ignore_patterns("__pycache__"))
        self.cli = installed / "scripts/am.mjs"
        self.run_cli("render", "-", draft=DRAFT + "\n$x^2 + y^2 = z^2$\n")
        page = next((self.cwd / "output").glob("*.html"))
        self.assert_page(page)
        self.assertIn("<math", page.read_text(encoding="utf-8"))
        self.assertFalse(any((installed / "scripts/vendor").rglob("SKILL.md")))

    def test_video_defaults_to_captions_and_respects_output_directory(self):
        draft = "---\ntitle: Video test\nlang: en\n---\n## The answer\nA simple explanation.\n> This is the first scene.\n"
        result = self.run_cli("video", "-", "--output-dir", "video pages", draft=draft)
        page = next((self.cwd / "video pages").glob("*.html"))
        self.assertIn("data-video", page.read_text())
        self.assertIn("captions only", result.stdout)
        self.assertFalse((self.cwd / "output").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
