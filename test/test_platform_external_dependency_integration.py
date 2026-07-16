#!/usr/bin/env python3
"""Static contracts for platform installers invoking the external bootstrap safely."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class PlatformExternalDependencyIntegrationTests(unittest.TestCase):
    def text(self, relative: str) -> str:
        return (ROOT / relative).read_text(encoding="utf-8")

    def test_root_wrappers_skip_migration_for_repo_scope_before_delegating(self):
        powershell = self.text("install.ps1")
        posix = self.text("install.sh")
        for text in (powershell, posix):
            self.assertIn("migrate_visible_skills.py", text)
            self.assertIn("repo", text)
        self.assertIn("platform", powershell)
        self.assertIn("exec bash", posix)
        self.assertLess(
            powershell.index("migrate_visible_skills.py"),
            powershell.index('"windows") "install.ps1"'),
        )
        self.assertLess(
            posix.index("migrate_visible_skills.py"),
            posix.index('case "$(uname -s)"'),
        )
        self.assertRegex(
            powershell,
            r'\$installScope -ne "repo"[^\n]*\) \{\s+\$guard',
        )
        self.assertRegex(
            posix,
            r'\[\[ "\$external_dependency_mode" == "ensure" && "\$install_scope" != "repo" \]\]',
        )

    def test_root_wrappers_validate_scope_before_migration(self):
        powershell = self.text("install.ps1")
        posix = self.text("install.sh")
        self.assertLess(
            powershell.index("Unsupported --scope"),
            powershell.index("migrate_visible_skills.py"),
        )
        self.assertLess(
            posix.index("Unsupported --scope"),
            posix.index("migrate_visible_skills.py"),
        )

    @unittest.skipUnless(os.name == "nt", "PowerShell wrapper regression requires Windows")
    def test_invalid_windows_scope_invokes_no_python_or_migration(self):
        powershell = shutil.which("pwsh") or shutil.which("powershell")
        if not powershell:
            self.skipTest("PowerShell is unavailable")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            marker = tmp_path / "python-invoked.txt"
            (tmp_path / "py.cmd").write_text(
                "@echo off\r\n"
                "> \"%FAKE_PY_MARKER%\" echo invoked\r\n"
                "exit /b 91\r\n",
                encoding="utf-8",
            )
            env = os.environ.copy()
            env["FAKE_PY_MARKER"] = str(marker)
            env["PATH"] = str(tmp_path) + os.pathsep + env.get("PATH", "")
            completed = subprocess.run(
                [
                    powershell,
                    "-NoProfile",
                    "-NonInteractive",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(ROOT / "install.ps1"),
                    "--scope",
                    "bogus",
                ],
                cwd=ROOT,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
                timeout=30,
            )
            self.assertNotEqual(completed.returncode, 0)
            self.assertIn("Unsupported --scope: bogus", completed.stdout + completed.stderr)
            self.assertFalse(marker.exists(), "invalid scope must fail before Python migration")

    def test_windows_installer_parses_external_flags_and_strips_them_from_skill_args(self):
        text = self.text("platform/windows/install.ps1")
        for marker in (
            "--skip-external-dependencies",
            "--check-external-dependencies",
            "--plan-external-dependencies",
            "--offline-external-dependencies",
            "--with-superpowers",
            "--check-superpowers",
            "--plan-superpowers-install",
            "external_dependency_bootstrap.py",
        ):
            self.assertIn(marker, text)
        bootstrap = text.index("external_dependency_bootstrap.py")
        migration = text.index("migrate_visible_skills.py")
        skill_loop = text.index("foreach ($skillName")
        self.assertLess(bootstrap, migration)
        self.assertLess(migration, skill_loop)
        self.assertIn("& $install @installerArgs", text)

    def test_platform_installers_honor_explicit_environment_skip(self):
        windows = self.text("platform/windows/install.ps1")
        self.assertIn("$env:WUYONG_SKIP_EXTERNAL_DEPENDENCIES", windows)
        for relative in ("platform/linux/install.sh", "platform/macos/install.sh"):
            text = self.text(relative)
            self.assertIn("WUYONG_SKIP_EXTERNAL_DEPENDENCIES", text, relative)

    def test_direct_platform_installers_validate_scope_before_python_or_migration(self):
        windows = self.text("platform/windows/install.ps1")
        self.assertLess(windows.index("Unsupported --scope"), windows.index("Resolve-Python3Command"))
        self.assertLess(windows.index("Unsupported --scope"), windows.index("migrate_visible_skills.py"))
        for relative in ("platform/linux/install.sh", "platform/macos/install.sh"):
            text = self.text(relative)
            self.assertLess(text.index("Unsupported --scope"), text.index("resolve_python3"), relative)
            self.assertLess(text.index("Unsupported --scope"), text.index("migrate_visible_skills.py"), relative)

    @unittest.skipUnless(os.name == "nt", "PowerShell platform regression requires Windows")
    def test_invalid_direct_windows_scope_with_skip_invokes_no_python_or_migration(self):
        powershell = shutil.which("pwsh") or shutil.which("powershell")
        if not powershell:
            self.skipTest("PowerShell is unavailable")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            marker = tmp_path / "python-invoked.txt"
            (tmp_path / "py.cmd").write_text(
                "@echo off\r\n"
                "> \"%FAKE_PY_MARKER%\" echo invoked\r\n"
                "exit /b 91\r\n",
                encoding="utf-8",
            )
            env = os.environ.copy()
            env["FAKE_PY_MARKER"] = str(marker)
            env["PATH"] = str(tmp_path) + os.pathsep + env.get("PATH", "")
            completed = subprocess.run(
                [
                    powershell,
                    "-NoProfile",
                    "-NonInteractive",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(ROOT / "platform" / "windows" / "install.ps1"),
                    "--scope",
                    "bogus",
                    "--skip-external-dependencies",
                ],
                cwd=ROOT,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
                timeout=30,
            )
            self.assertNotEqual(completed.returncode, 0)
            self.assertIn("Unsupported --scope: bogus", completed.stdout + completed.stderr)
            self.assertFalse(marker.exists(), "invalid direct scope must fail before Python migration")

    @unittest.skipIf(os.name == "nt", "POSIX dynamic installer regression runs on POSIX hosts")
    def test_invalid_direct_posix_scope_with_skip_invokes_no_python_or_migration(self):
        bash = shutil.which("bash")
        if not bash:
            self.skipTest("bash is unavailable")
        for relative in ("platform/linux/install.sh", "platform/macos/install.sh"):
            with self.subTest(relative=relative), tempfile.TemporaryDirectory() as tmp:
                tmp_path = Path(tmp)
                marker = tmp_path / "python-invoked.txt"
                fake_python = tmp_path / "python3"
                fake_python.write_text(
                    "#!/usr/bin/env bash\nprintf invoked > \"$FAKE_PY_MARKER\"\nexit 91\n",
                    encoding="utf-8",
                )
                fake_python.chmod(0o755)
                env = os.environ.copy()
                env["FAKE_PY_MARKER"] = str(marker)
                env["PATH"] = str(tmp_path) + os.pathsep + env.get("PATH", "")
                completed = subprocess.run(
                    [
                        bash,
                        str(ROOT / relative),
                        "--scope",
                        "bogus",
                        "--skip-external-dependencies",
                    ],
                    cwd=ROOT,
                    env=env,
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=30,
                )
                self.assertNotEqual(completed.returncode, 0)
                self.assertIn("Unsupported --scope: bogus", completed.stdout + completed.stderr)
                self.assertFalse(marker.exists())

    def test_posix_installers_parse_external_flags_and_use_filtered_args(self):
        for relative in ("platform/linux/install.sh", "platform/macos/install.sh"):
            text = self.text(relative)
            for marker in (
                "--skip-external-dependencies",
                "--check-external-dependencies",
                "--plan-external-dependencies",
                "--offline-external-dependencies",
                "--with-superpowers",
                "--check-superpowers",
                "--plan-superpowers-install",
                "external_dependency_bootstrap.py",
                '"${installer_args[@]}"',
            ):
                self.assertIn(marker, text, relative)
            bootstrap = text.index("external_dependency_bootstrap.py")
            migration = text.index("migrate_visible_skills.py")
            self.assertLess(bootstrap, migration, relative)

    def test_default_platform_installers_do_not_select_superpowers(self):
        windows = self.text("platform/windows/install.ps1")
        self.assertIn('$withSuperpowers = $false', windows)
        self.assertIn('elseif ($withSuperpowers) {', windows)
        self.assertIn('$bootstrapArgs += @("--provider", "superpowers")', windows)
        for relative in ("platform/linux/install.sh", "platform/macos/install.sh"):
            text = self.text(relative)
            self.assertIn("with_superpowers=false", text, relative)
            self.assertRegex(
                text,
                r'(?:if|elif) \[\[ "\$with_superpowers" == true \]\]; then[\s\S]{0,200}bootstrap_args\+=\(--provider superpowers\)',
                relative,
            )

    def test_repo_scope_is_forwarded_to_bootstrap_instead_of_installing_user_tools(self):
        windows = self.text("platform/windows/install.ps1")
        self.assertIn('"--scope", $installScope', windows)
        self.assertRegex(
            windows,
            r'if \(\$installScope -ne "repo"\) \{\s*Invoke-Python3[^\n]+migrate_visible_skills\.py',
        )
        for relative in ("platform/linux/install.sh", "platform/macos/install.sh"):
            text = self.text(relative)
            self.assertIn('--scope "$install_scope"', text)
            self.assertRegex(
                text,
                r'if \[\[ "\$install_scope" != "repo" \]\]; then\s+"\$python_cmd" "\$repo_dir/scripts/migrate_visible_skills\.py" --apply',
            )


if __name__ == "__main__":
    unittest.main()
