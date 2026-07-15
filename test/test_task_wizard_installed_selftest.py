#!/usr/bin/env python3
"""Installed-copy regression for the public task-wizard self-test."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class TaskWizardInstalledSelftestTests(unittest.TestCase):
    def test_selftest_runs_from_skill_only_install_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            installed = Path(tmp) / "skills" / "wuyong-task-wizard"
            shutil.copytree(ROOT / "wuyong-task-wizard", installed)

            if os.name == "nt":
                shell = shutil.which("pwsh") or shutil.which("powershell")
                if not shell:
                    self.skipTest("PowerShell is unavailable")
                command = [
                    shell,
                    "-NoProfile",
                    "-NonInteractive",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(installed / "scripts" / "windows" / "self-test.ps1"),
                ]
            else:
                command = ["bash", str(installed / "scripts" / "linux" / "self-test.sh")]

            completed = subprocess.run(
                command,
                cwd=installed,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
                timeout=120,
            )
            self.assertEqual(
                completed.returncode,
                0,
                completed.stdout + "\n" + completed.stderr,
            )
            self.assertIn("wuyong-task-wizard self-test passed", completed.stdout)


if __name__ == "__main__":
    unittest.main()
