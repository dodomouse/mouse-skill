#!/usr/bin/env python3
"""Installed-copy regression for the public task-wizard self-test."""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class TaskWizardInstalledSelftestTests(unittest.TestCase):
    def test_documented_discovery_from_isolated_install_is_not_verification(self):
        with tempfile.TemporaryDirectory() as tmp:
            installed = Path(tmp) / "skill only" / "wuyong-task-wizard"
            shutil.copytree(ROOT / "wuyong-task-wizard", installed)
            relative = "references/evidence-checks.md"
            entry = (installed / "SKILL.md").read_text(encoding="utf-8")
            self.assertIn(f"]({relative})", entry)
            guide = (installed / relative).read_text(encoding="utf-8")
            examples = [line for line in guide.splitlines()
                        if line.startswith("python3 ") and "test_evidence.py" in line]
            self.assertEqual(len(examples), 1)
            # Parse the published example but never execute arbitrary Markdown.
            argv = shlex.split(examples[0])
            self.assertEqual(argv, [
                "python3", "-B", "$W/internal-runtime/test-evidence/test_evidence.py",
                "discover", "--implementation-root", ".", "--format", "json",
            ])
            argv[0] = sys.executable
            argv[2] = str(installed / argv[2].removeprefix("$W/"))
            project = Path(tmp) / "example project"
            (project / "tests").mkdir(parents=True)
            test_file = project / "tests" / "test_export.py"
            test_file.write_text("from pathlib import Path\nPath('executed').touch()\n", encoding="utf-8")

            def run(*args):
                return subprocess.run(args, cwd=project, stdin=subprocess.DEVNULL,
                                      capture_output=True, timeout=15, check=False)

            found = run(*argv)
            self.assertEqual(found.returncode, 0, found.stderr)
            report = json.loads(found.stdout)
            self.assertEqual(report["status"], "discovered")
            self.assertIn("tests/test_export.py", [r["path"] for r in report["test_references"]])
            self.assertEqual(report["result"], "unverified")
            self.assertFalse(report["task_completed"])
            self.assertFalse(report["scan"]["truncated"])
            (project / "README.md").touch()
            limited = run(*argv, "--scan-limit", "1")
            self.assertEqual(limited.returncode, 0, limited.stderr)
            partial = json.loads(limited.stdout)
            self.assertTrue(partial["scan"]["truncated"])
            self.assertEqual(partial["result"], "unverified")
            missing = run(*argv[:4])
            self.assertNotEqual(missing.returncode, 0)
            self.assertIn(b"--implementation-root", missing.stderr)
            self.assertFalse((project / "executed").exists())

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
                command = ["bash", str(installed / "scripts" / "self-test.sh")]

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
