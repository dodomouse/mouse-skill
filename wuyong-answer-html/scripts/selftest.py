#!/usr/bin/env python3
"""Exercise the installed CLI with real rendering, without network or browser launches."""
from pathlib import Path
import os
import re
import shutil
import subprocess
import tempfile
import unittest
import wave
import math
import struct

SKILL = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")
DRAFT = "---\ntitle: 路径验证\nlang: zh\ntemplate: doc\n---\n## 核心结论\n输出应保留用户选择。\n"


class AnswerHtmlTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not NODE:
            raise RuntimeError("Node.js 20+ is required; no render evidence collected")

    def setUp(self):
        artifacts = Path.cwd() / "codex_artifact/answer-html-selftest"
        artifacts.mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(prefix="answer-html-", dir=artifacts)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.cwd = self.root / "project with 空格"
        self.cwd.mkdir()
        self.cli = SKILL / "scripts/am.mjs"

    def run_cli(self, *args, draft=DRAFT, expected=0, extra_env=None):
        result = subprocess.run([NODE, str(self.cli), *map(str, args)], input=draft,
            text=True, encoding="utf-8", capture_output=True, cwd=self.cwd, timeout=30,
            env={**os.environ, "AM_HOME": str(self.root / "ignored-home"), "CI": "1", **(extra_env or {})})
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
        self.run_cli("serve", "--lan", expected=2)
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

    def test_updated_bundle_renders_state_class_and_api_components(self):
        draft = DRAFT + "\n```state\n[*] -> Idle\nIdle -> Ready: loaded\nReady -> [*]\n```\n\n```class\nUser\n  +id: string\n```\n\n```api\nGET /users\nresponse 200\n  id string required\n```\n"
        self.run_cli("render", "-", "--out", "contracts.html", draft=draft)
        html = (self.cwd / "contracts.html").read_text(encoding="utf-8")
        for marker in ('class="am-diagram am-state"', 'class="am-diagram am-class"', 'class="am-api am-md"'):
            self.assertIn(marker, html)
        self.assertIn('GET', html)
        for svg in re.findall(r'<svg\b.*?</svg>', html, re.S):
            self.assertNotRegex(svg, r'NaN|Infinity|undefined')

    def test_video_defaults_to_captions_and_respects_output_directory(self):
        draft = "---\ntitle: Video test\nlang: en\n---\n## The answer\nA simple explanation.\n> This is the first scene.\n"
        result = self.run_cli("video", "-", "--output-dir", "video pages", draft=draft)
        page = next((self.cwd / "video pages").glob("*.html"))
        self.assertIn("data-video", page.read_text(encoding="utf-8"))
        self.assertIn("captions only", result.stdout)
        self.assertFalse((self.cwd / "output").exists())

    def test_export_reaches_real_upstream_and_propagates_missing_browser(self):
        self.run_cli("render", "-", "--out", "reports/page.html")
        page = self.cwd / "reports/page.html"
        original = page.read_bytes()
        result = self.run_cli("export", page, "--pdf", "exports/report.pdf", "--png", "exports/slices",
                              expected=1, extra_env={"AM_CHROME": str(self.root / "missing-chrome.exe")})
        self.assertIn("No browser at", result.stderr)
        self.assertEqual(page.read_bytes(), original)
        self.assertFalse((self.cwd / "exports/report.pdf").exists())
        self.run_cli("export", page, expected=2)
        self.run_cli("export", page, "--pdf=", expected=2)
        self.run_cli("export", page, "--pdf", "one.pdf", "--pdf", "two.pdf", expected=2)

    def test_theme_check_runs_real_offline_specimens_and_error_exit(self):
        result = self.run_cli("theme", "check", "paper", "--output-dir", "theme review")
        self.assertIn("0 errors", result.stdout)
        pages = list((self.cwd / "theme review/.wuyong-answer-html/pages").glob("*.html"))
        self.assertEqual(len(pages), 2)
        for page in pages:
            self.assertIn("<html", page.read_text(encoding="utf-8"))
        invalid = self.cwd / "invalid.json"
        invalid.write_text('{"tokens":{"light":{"--bg":"invalid"}}}', encoding="utf-8")
        self.run_cli("theme", "check", invalid, expected=1)

    def test_video_audio_map_uses_real_local_wav_without_injected_voice(self):
        audio = self.cwd / "audio with space"
        audio.mkdir()
        with wave.open(str(audio / "line.wav"), "wb") as stream:
            stream.setnchannels(1)
            stream.setsampwidth(2)
            stream.setframerate(16000)
            # Deterministic local tone tests supplied audio transport, not TTS.
            stream.writeframes(b"".join(struct.pack("<h", int(2000 * math.sin(2 * math.pi * 440 * index / 16000)))
                                        for index in range(16000)))
        mapping = audio / "lines.json"
        mapping.write_text('{"This is the first scene.":"line.wav"}', encoding="utf-8")
        draft = "---\ntitle: Local audio map\nlang: en\n---\n## The answer\nA simple explanation.\n> This is the first scene.\n"
        self.run_cli("video", "-", "--audio-map", mapping, "--out", "audio video/page.html", draft=draft)
        page = self.cwd / "audio video/page.html"
        self.assertIn("data-video", page.read_text(encoding="utf-8"))
        self.run_cli("video", "-", "--audio-map", mapping, "--voice", "off", draft=draft, expected=2)
        self.run_cli("video", "-", "--audio-map", "missing.json", draft=draft, expected=1)

    def test_video_format_reaches_upstream_and_propagates_browser_failure(self):
        draft = "---\ntitle: Format test\nlang: en\n---\n## One scene\nA short explanation.\n> A caption.\n"
        result = self.run_cli("video", "-", "--webm", "--out", "webm/page.html", draft=draft, expected=1,
                              extra_env={"AM_CHROME": str(self.root / "missing-chrome.exe")})
        self.assertIn("Video export failed", result.stderr)
        self.assertIn("data-video", (self.cwd / "webm/page.html").read_text(encoding="utf-8"))

    def test_high_risk_flags_cannot_create_authorization_and_clean_is_task_local(self):
        for args in (("video", "-", "--voice", "auto"), ("video", "-", "--voice", "elevenlabs"),
                     ("video", "-", "--voice", "local"), ("theme", "list", "--remote"),
                     ("theme", "update"), ("theme", "remove", "custom"),
                     ("serve", "--public-url", "https://example.com"), ("serve", "--tailscale"),
                     ("serve", "--secret-file", "private-token.txt"), ("clean", "--all"),
                     ("video", "-", "--voice", "elevenlabs", "--allow-external-voice")):
            self.run_cli(*args, expected=2)
        global_temp = self.root / "external-temp"
        sentinel = global_temp / "answer-me-with-html/pages/untouched.html"
        sentinel.parent.mkdir(parents=True)
        sentinel.write_text("keep", encoding="utf-8")
        result = self.run_cli("clean", "--dry-run", "--all", "--output-dir", "clean review",
                              extra_env={"TMPDIR": str(global_temp), "TMP": str(global_temp), "TEMP": str(global_temp)})
        self.assertIn(str(self.cwd / "clean review/.wuyong-answer-html"), result.stdout)
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "keep")
        self.assertNotIn(str(global_temp), result.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
