#!/usr/bin/env python3
"""检查 Windows 批处理入口的参数、退出码和只读帮助行为。"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(os.name == "nt", "需要 Windows 命令解释器和 PowerShell")
class WindowsInstallEntrypointTests(unittest.TestCase):
    def setUp(self) -> None:
        artifact_root = ROOT / "codex_artifact"
        artifact_root.mkdir(exist_ok=True)
        temporary = tempfile.TemporaryDirectory(prefix="entrypoints-", dir=artifact_root)
        self.addCleanup(temporary.cleanup)
        self.repository = Path(temporary.name) / "repo with spaces & bang!"
        self.repository.mkdir()
        self.environment = os.environ.copy()
        self.environment["PYTHONDONTWRITEBYTECODE"] = "1"
        self.environment["PYTHONUTF8"] = "1"
        self.home = Path(temporary.name) / "isolated home"
        self.home.mkdir()
        self.environment.update(
            HOME=str(self.home),
            USERPROFILE=str(self.home),
            APPDATA=str(self.home / "AppData" / "Roaming"),
            LOCALAPPDATA=str(self.home / "AppData" / "Local"),
            CODEX_HOME=str(self.home / ".codex"),
            AISKILL_SKILLS_ROOT=str(self.home / "skills"),
        )

    def copy_entry(self, name: str) -> Path:
        target = self.repository / name
        target.write_bytes((ROOT / name).read_bytes())
        return target

    def assert_no_installation(self) -> None:
        for target in (self.home / "skills", self.home / ".codex", self.home / ".agents"):
            self.assertFalse(target.exists(), str(target))

    def run_bat(self, name: str, *arguments: str) -> subprocess.CompletedProcess[str]:
        command = subprocess.list2cmdline([str(self.repository / name), *arguments])
        comspec = os.environ.get("COMSPEC", r"C:\Windows\System32\cmd.exe")
        return subprocess.run(
            f'"{comspec}" /d /s /c "{command}"',
            cwd=self.home,
            env=self.environment,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            check=False,
        )

    def test_batch_arguments_and_nonzero_exit(self) -> None:
        for name in ("install", "uninstall"):
            with self.subTest(entry=name):
                self.copy_entry(name + ".bat")
                (self.repository / (name + ".ps1")).write_text(
                    "[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)\n"
                    "$args | ConvertTo-Json -Compress\n"
                    "exit 37\n",
                    encoding="utf-8-sig",
                )
                arguments = ["--scope", "codex-home", "--target-root", "path with spaces & bang!"]
                result = self.run_bat(name + ".bat", *arguments)
                self.assertEqual(result.returncode, 37, result.stdout + result.stderr)
                self.assertEqual(json.loads(result.stdout), arguments)

    def test_help_does_not_require_installer_or_write_installation(self) -> None:
        self.copy_entry("install.bat")
        self.copy_entry("install.ps1")
        for option in ("--help", "-h"):
            with self.subTest(option=option):
                result = self.run_bat("install.bat", option)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("用法", result.stdout)
                self.assertIn("--scope", result.stdout)
                self.assertIn("--copy", result.stdout)
                self.assertFalse((self.repository / "platform").exists())
                self.assert_no_installation()

    def test_invalid_install_scope_exits_nonzero_without_installation(self) -> None:
        self.copy_entry("install.bat")
        self.copy_entry("install.ps1")
        result = self.run_bat("install.bat", "--scope", "invalid-scope")
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Unsupported --scope", result.stdout + result.stderr)
        self.assert_no_installation()

    @unittest.skipUnless(shutil.which("py") or shutil.which("python3") or shutil.which("python"), "需要 Python 3")
    def test_uninstall_forwards_to_shared_python_script(self) -> None:
        self.copy_entry("uninstall.bat")
        self.copy_entry("uninstall.ps1")
        scripts = self.repository / "scripts"
        scripts.mkdir()
        (scripts / "uninstall.py").write_text(
            "import json, sys\n"
            "print(json.dumps({'arguments': sys.argv[1:], 'utf8': sys.flags.utf8_mode, "
            "'no_bytecode': sys.dont_write_bytecode}))\n"
            "raise SystemExit(29)\n",
            encoding="utf-8",
        )
        arguments = ["--scope", "all", "--dry-run", "--target-root", "skills root with spaces & bang!"]
        result = self.run_bat("uninstall.bat", *arguments)
        self.assertEqual(result.returncode, 29, result.stdout + result.stderr)
        output = json.loads(result.stdout)
        self.assertEqual(output["arguments"], arguments)
        self.assertEqual(output["utf8"], 1)
        self.assertTrue(output["no_bytecode"])
        self.assert_no_installation()

    def test_missing_uninstaller_exits_nonzero(self) -> None:
        self.copy_entry("uninstall.bat")
        self.copy_entry("uninstall.ps1")
        result = self.run_bat("uninstall.bat", "--dry-run")
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("uninstall.py", result.stdout + result.stderr)
        self.assert_no_installation()


if __name__ == "__main__":
    unittest.main()
