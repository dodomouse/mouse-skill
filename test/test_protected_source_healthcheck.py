#!/usr/bin/env python3
"""Regression tests for the protected-source healthcheck launcher."""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import py_compile
import re
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parent.parent
MODULE_PATH = ROOT / "scripts" / "run_all_checks_protected.py"


def load_module():
    spec = importlib.util.spec_from_file_location("run_all_checks_protected", MODULE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load module: {MODULE_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class ProtectedSourceHealthcheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.module = load_module()

    def test_environment_uses_owned_external_prefix_and_disables_implicit_bytecode(self) -> None:
        base = {"KEEP_ME": "yes", "PYTHONPYCACHEPREFIX": "unsafe"}
        with tempfile.TemporaryDirectory() as temp_dir:
            with self.module.protected_source_env(
                base,
                temp_root=Path(temp_dir),
                nonce="contract",
            ) as (env, prefix):
                self.assertEqual(base["PYTHONPYCACHEPREFIX"], "unsafe")
                self.assertEqual(env["KEEP_ME"], "yes")
                self.assertEqual(env["PYTHONDONTWRITEBYTECODE"], "1")
                self.assertEqual(Path(env["PYTHONPYCACHEPREFIX"]), prefix)
                self.assertEqual(prefix.parent.parent, Path(temp_dir).resolve())
                self.assertTrue(prefix.parent.name.startswith(self.module.PREFIX_STEM))
                self.assertTrue(prefix.is_dir())
                self.assertTrue(self.module._directory_suitable(prefix.parent))
                if os.name != "nt":
                    observed = prefix.parent.stat(follow_symlinks=False)
                    self.assertEqual(observed.st_uid, os.geteuid())
                    self.assertEqual(stat.S_IMODE(observed.st_mode) & 0o077, 0)
                self.assertNotEqual(prefix, ROOT)
                self.assertNotIn(ROOT, prefix.parents)
            self.assertFalse(prefix.parent.exists())

    def test_environment_default_nonce_is_random_and_unique(self) -> None:
        names: list[str] = []
        with tempfile.TemporaryDirectory() as temp_dir:
            for _ in range(2):
                with self.module.protected_source_env({}, temp_root=Path(temp_dir)) as (_env, prefix):
                    names.append(prefix.parent.name)
            self.assertEqual(list(Path(temp_dir).iterdir()), [])

        self.assertEqual(len(set(names)), 2)
        for name in names:
            self.assertRegex(name, rf"^{re.escape(self.module.PREFIX_STEM)}[0-9]+-[0-9a-f]{{24}}$")

    def test_environment_rejects_temp_root_inside_repository(self) -> None:
        with self.assertRaises(ValueError):
            with self.module.protected_source_env(
                {},
                temp_root=ROOT / "codex_artifact",
                nonce="inside-repository",
            ):
                pass

    def test_environment_fails_closed_when_prefix_already_exists(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            prefix = Path(temp_dir) / "wuyong-tracked-pycache-collision"
            prefix.mkdir()
            with self.assertRaises(FileExistsError):
                with self.module.protected_source_env(
                    {},
                    temp_root=Path(temp_dir),
                    nonce="collision",
                ):
                    pass

    def test_owner_verification_failure_removes_only_created_empty_directory(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir, mock.patch.object(
            self.module,
            "_directory_suitable",
            return_value=False,
        ):
            with self.assertRaises(PermissionError):
                with self.module.protected_source_env(
                    {},
                    temp_root=Path(temp_dir),
                    nonce="verification-failure",
                ):
                    pass
            self.assertEqual(list(Path(temp_dir).iterdir()), [])

    def test_initial_identity_capture_failure_does_not_leave_created_owner(self) -> None:
        original_identity = self.module._path_identity
        failed_once = False

        def flaky_identity(path: Path):
            nonlocal failed_once
            if not failed_once:
                failed_once = True
                raise OSError("injected identity capture failure")
            return original_identity(path)

        with tempfile.TemporaryDirectory() as temp_dir, mock.patch.object(
            self.module,
            "_path_identity",
            side_effect=flaky_identity,
        ):
            with self.assertRaisesRegex(OSError, "injected identity capture failure"):
                with self.module.protected_source_env(
                    {},
                    temp_root=Path(temp_dir),
                    nonce="identity-capture-failure",
                ):
                    pass
            self.assertEqual(list(Path(temp_dir).iterdir()), [])

    def test_runner_exception_cleans_claimed_owner(self) -> None:
        def failing_runner(command, **kwargs):
            raise OSError("injected runner failure")

        with tempfile.TemporaryDirectory() as temp_dir:
            with self.assertRaisesRegex(OSError, "injected runner failure"):
                self.module.run(
                    ["--mode", "quick"],
                    base_env={},
                    temp_root=Path(temp_dir),
                    nonce="runner-failure",
                    runner=failing_runner,
                )
            self.assertEqual(list(Path(temp_dir).iterdir()), [])

    def test_prefix_setup_replacement_cleans_owned_root_and_preserves_replacement(self) -> None:
        original_create = self.module._make_directory
        observed: dict[str, Path] = {}
        call_count = 0

        def replacing_create(path: Path):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                return original_create(path)
            owner = path.parent
            moved = owner.with_name(f"{owner.name}-setup-owned")
            owner.rename(moved)
            owner.mkdir()
            observed.update(owner=owner, moved=moved)
            raise PermissionError("injected prefix setup failure")

        with tempfile.TemporaryDirectory() as temp_dir, mock.patch.object(
            self.module,
            "_make_directory",
            side_effect=replacing_create,
        ):
            with self.assertRaisesRegex(PermissionError, "injected prefix setup failure"):
                with self.module.protected_source_env(
                    {},
                    temp_root=Path(temp_dir),
                    nonce="setup-replacement",
                ):
                    pass
            self.assertTrue(observed["owner"].is_dir())
            self.assertFalse(observed["moved"].exists())

    def test_run_fails_closed_and_cleans_owned_root_when_prefix_is_renamed(self) -> None:
        observed: dict[str, Path] = {}

        def fake_runner(command, **kwargs):
            prefix = Path(kwargs["env"]["PYTHONPYCACHEPREFIX"])
            renamed = prefix.parent / "renamed-cache"
            prefix.rename(renamed)
            observed.update(prefix=prefix, owner=prefix.parent, renamed=renamed)
            return subprocess.CompletedProcess(command, 0)

        with tempfile.TemporaryDirectory() as temp_dir:
            with self.assertRaisesRegex(RuntimeError, "tampered"):
                self.module.run(
                    ["--mode", "quick"],
                    base_env={},
                    temp_root=Path(temp_dir),
                    nonce="rename-prefix",
                    runner=fake_runner,
                )
            self.assertEqual(list(Path(temp_dir).iterdir()), [])

        self.assertFalse(observed["owner"].exists())
        self.assertFalse(observed["renamed"].exists())

    def test_run_fails_closed_and_cleans_owned_root_when_prefix_identity_changes(self) -> None:
        def fake_runner(command, **kwargs):
            prefix = Path(kwargs["env"]["PYTHONPYCACHEPREFIX"])
            prefix.rename(prefix.parent / "original-cache")
            prefix.mkdir()
            return subprocess.CompletedProcess(command, 0)

        with tempfile.TemporaryDirectory() as temp_dir:
            with self.assertRaisesRegex(RuntimeError, "tampered"):
                self.module.run(
                    ["--mode", "quick"],
                    base_env={},
                    temp_root=Path(temp_dir),
                    nonce="replace-prefix",
                    runner=fake_runner,
                )
            self.assertEqual(list(Path(temp_dir).iterdir()), [])

    def test_outer_identity_replacement_cleans_owned_root_and_preserves_replacement(self) -> None:
        observed: dict[str, Path] = {}

        def fake_runner(command, **kwargs):
            prefix = Path(kwargs["env"]["PYTHONPYCACHEPREFIX"])
            owner = prefix.parent
            moved = owner.with_name(f"{owner.name}-moved")
            owner.rename(moved)
            owner.mkdir()
            observed.update(owner=owner, moved=moved)
            return subprocess.CompletedProcess(command, 0)

        with tempfile.TemporaryDirectory() as temp_dir:
            with self.assertRaisesRegex(RuntimeError, "identity changed"):
                self.module.run(
                    ["--mode", "quick"],
                    base_env={},
                    temp_root=Path(temp_dir),
                    nonce="replace-owner",
                    runner=fake_runner,
                )
            self.assertTrue(observed["owner"].is_dir())
            self.assertFalse(observed["moved"].exists())

    def test_nested_owner_relocation_fails_closed_and_preserves_ambiguous_paths(self) -> None:
        observed: dict[str, Path] = {}

        def fake_runner(command, **kwargs):
            prefix = Path(kwargs["env"]["PYTHONPYCACHEPREFIX"])
            owner = prefix.parent
            holding = owner.parent / "holding"
            holding.mkdir()
            nested = holding / owner.name
            owner.rename(nested)
            owner.mkdir()
            (owner / "unowned.txt").write_text("preserve", encoding="utf-8")
            observed.update(owner=owner, nested=nested)
            return subprocess.CompletedProcess(command, 0)

        with tempfile.TemporaryDirectory() as temp_dir:
            with self.assertRaisesRegex(RuntimeError, "owner identity changed"):
                self.module.run(
                    ["--mode", "quick"],
                    base_env={},
                    temp_root=Path(temp_dir),
                    nonce="nested-relocation",
                    runner=fake_runner,
                )
            self.assertEqual((observed["owner"] / "unowned.txt").read_text(encoding="utf-8"), "preserve")
            self.assertTrue(observed["nested"].is_dir())

    def test_run_delegates_to_canonical_healthcheck_with_fixed_argv(self) -> None:
        observed: dict[str, object] = {}

        def fake_runner(command, **kwargs):
            observed["command"] = command
            observed.update(kwargs)
            prefix = Path(kwargs["env"]["PYTHONPYCACHEPREFIX"])
            self.assertTrue(prefix.is_dir())
            (prefix / "explicit-compile.pyc").write_bytes(b"\0pyc")
            return subprocess.CompletedProcess(command, 7)

        with tempfile.TemporaryDirectory() as temp_dir:
            returncode = self.module.run(
                ["--mode", "quick"],
                base_env={"KEEP_ME": "yes"},
                temp_root=Path(temp_dir),
                nonce="delegate",
                runner=fake_runner,
            )

        self.assertEqual(returncode, 7)
        self.assertEqual(
            observed["command"],
            [
                sys.executable,
                "-E",
                "-X",
                "utf8",
                "-B",
                str(ROOT / "scripts" / "run_all_checks.py"),
                "--mode",
                "quick",
            ],
        )
        self.assertEqual(observed["cwd"], ROOT)
        self.assertFalse(observed["shell"])
        self.assertFalse(observed["check"])
        self.assertEqual(observed["env"]["KEEP_ME"], "yes")
        self.assertEqual(observed["env"]["PYTHONDONTWRITEBYTECODE"], "1")
        self.assertFalse(Path(observed["env"]["PYTHONPYCACHEPREFIX"]).exists())

    def test_explicit_outer_timeout_budget_is_not_overridden(self) -> None:
        observed: dict[str, object] = {}

        def fake_runner(command, **kwargs):
            observed["command"] = command
            return subprocess.CompletedProcess(command, 0)

        with tempfile.TemporaryDirectory() as temp_dir:
            returncode = self.module.run(
                ["--mode", "quick", "--check-timeout-seconds", "45"],
                base_env={},
                temp_root=Path(temp_dir),
                nonce="explicit-timeout",
                runner=fake_runner,
            )

        self.assertEqual(returncode, 0)
        self.assertEqual(observed["command"].count("--check-timeout-seconds"), 1)
        self.assertEqual(observed["command"][-2:], ["--check-timeout-seconds", "45"])

    def test_valid_abbreviated_outer_timeout_budget_is_not_overridden(self) -> None:
        observed: dict[str, object] = {}

        def fake_runner(command, **kwargs):
            observed["command"] = command
            return subprocess.CompletedProcess(command, 0)

        with tempfile.TemporaryDirectory() as temp_dir:
            returncode = self.module.run(
                ["--mode", "quick", "--check-timeout", "45"],
                base_env={},
                temp_root=Path(temp_dir),
                nonce="abbreviated-timeout",
                runner=fake_runner,
            )

        self.assertEqual(returncode, 0)
        self.assertNotIn("--check-timeout-seconds", observed["command"])
        self.assertEqual(observed["command"][-2:], ["--check-timeout", "45"])

    def test_ci_uses_single_strict_full_install_gate(self) -> None:
        workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        validate_job = workflow.split("  frontend-build:", 1)[0]
        full_command = "python scripts/run_all_checks_protected.py --mode full --format json --summary-only"
        full_install_command = "python scripts/run_all_checks_protected.py --mode full-install --format json --summary-only"
        self.assertEqual(validate_job.count(full_command), 0)
        self.assertEqual(validate_job.count(full_install_command), 1)
        self.assertIn('CODEXMGR_REQUIRE_API_TEST_DEPS: "1"', validate_job)
        self.assertIn('CODEXMGR_REQUIRE_PACKAGE_WHEEL: "1"', validate_job)
        self.assertIn("python -m pip install --upgrade pip setuptools wheel", validate_job)
        self.assertIn("git diff --check", validate_job)
        self.assertIn("git diff --exit-code", validate_job)
        timeout_match = re.search(r"(?m)^    timeout-minutes: (\d+)$", validate_job)
        self.assertIsNotNone(timeout_match)
        self.assertEqual(int(timeout_match.group(1)), 60)

    def test_environment_outer_timeout_budget_is_not_overridden(self) -> None:
        observed: dict[str, object] = {}

        def fake_runner(command, **kwargs):
            observed["command"] = command
            return subprocess.CompletedProcess(command, 0)

        with tempfile.TemporaryDirectory() as temp_dir:
            returncode = self.module.run(
                ["--mode", "quick"],
                base_env={"WUYONG_HEALTHCHECK_CHECK_TIMEOUT_SECONDS": "450"},
                temp_root=Path(temp_dir),
                nonce="environment-timeout",
                runner=fake_runner,
            )

        self.assertEqual(returncode, 0)
        self.assertNotIn("--check-timeout-seconds", observed["command"])

    def test_clean_environment_prevents_repo_pyc_git_fallback(self) -> None:
        with tempfile.TemporaryDirectory(dir=ROOT) as fixture_dir, tempfile.TemporaryDirectory() as temp_dir:
            fixture_root = Path(fixture_dir)
            module_path = fixture_root / "fixture_module.py"
            target_path = fixture_root / "fixture_target.py"
            module_path.write_text("VALUE = 42\n", encoding="utf-8")
            target_path.write_text(
                "from fixture_module import VALUE\n"
                "raise SystemExit(0 if VALUE == 42 else 1)\n",
                encoding="utf-8",
            )
            py_compile.compile(str(module_path), doraise=True)
            with self.module.protected_source_env(
                os.environ,
                temp_root=Path(temp_dir),
                nonce="no-pyc-fallback",
            ) as (env, _prefix):
                # Any Git fallback would invoke Python as if it were git and fail.
                env["WUYONG_TRACKED_PYTHON_GIT"] = sys.executable
                completed = subprocess.run(
                    [
                        sys.executable,
                        str(ROOT / "scripts" / "run_tracked_python.py"),
                        str(target_path.relative_to(ROOT)),
                    ],
                    cwd=ROOT,
                    env=env,
                    text=True,
                    capture_output=True,
                    check=False,
                    timeout=15,
                )

        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
