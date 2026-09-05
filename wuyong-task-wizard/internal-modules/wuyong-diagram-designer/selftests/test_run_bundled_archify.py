#!/usr/bin/env python3
"""Tests for the managed Archify runner compatibility surface."""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock


MODULE_ROOT = Path(__file__).resolve().parents[1]
RUNNER_PATH = MODULE_ROOT / "scripts" / "run_bundled_archify.py"
CURRENT_CONTRACT_PATH = MODULE_ROOT / "selftests" / "test_archify_provider_hub_contract.py"


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"could not load test module: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


RUNNER = load_module("run_bundled_archify_under_test", RUNNER_PATH)
CURRENT = load_module("archify_provider_hub_runner_helpers", CURRENT_CONTRACT_PATH)


class ArchifyRunnerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="archify-runner-test-")
        self.base = Path(self.temporary.name)
        RUNNER.__file__ = str(CURRENT._copy_runtime_code(self.base))

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def package_root(self, name: str = "package") -> Path:
        runtime_root, _ = CURRENT._write_development_override(self.base)
        if name != "package":
            renamed = runtime_root.parent / name
            runtime_root.rename(renamed)
            audit = self.base / "external-projects" / "development-overrides" / "archify.json"
            value = __import__("json").loads(audit.read_text(encoding="utf-8"))
            old_entry = Path(value["executable"])
            value["runtime_root"] = str(renamed.resolve(strict=True))
            value["executable"] = str((renamed / "bin" / old_entry.name).resolve(strict=True))
            audit.write_text(__import__("json").dumps(value, indent=2) + "\n", encoding="utf-8")
            return renamed
        return runtime_root

    def test_cli_location_is_consumed_and_overrides_environment(self) -> None:
        forwarded, archify_bin, archify_root = RUNNER._consume_location_options(
            ["doctor", "--archify-root", "cli-root"],
            {"ARCHIFY_BIN": "environment-bin"},
        )
        self.assertEqual(forwarded, ["doctor"])
        self.assertIsNone(archify_bin)
        self.assertEqual(archify_root, "cli-root")

    def test_bundled_root_runs_public_mjs_through_node(self) -> None:
        executable, _ = CURRENT._write_managed_runtime(self.base)
        version = SimpleNamespace(returncode=0, stdout=b"v24.0.0\n")
        completed = SimpleNamespace(returncode=7)
        with mock.patch.object(
            RUNNER.subprocess,
            "run",
            side_effect=[version, completed],
        ) as run:
            result = RUNNER.main(["doctor"])
        self.assertEqual(result, 7)
        self.assertEqual(
            run.call_args_list[-1].args[0],
            [str(Path(sys.executable).resolve()), str(executable.resolve()), "doctor"],
        )
        child_environment = run.call_args_list[-1].kwargs["env"]
        self.assertNotIn("NODE_OPTIONS", child_environment)
        self.assertNotIn("NODE_PATH", child_environment)
        self.assertEqual(child_environment["ARCHIFY_UPDATE_CHECK_DISABLED"], "1")

    def test_invalid_bundled_candidate_does_not_fall_back_to_path(self) -> None:
        _, manifest = CURRENT._write_managed_runtime(self.base)
        value = __import__("json").loads(manifest.read_text(encoding="utf-8"))
        value["providers"][0]["executable_sha256"] = "0" * 64
        manifest.write_text(__import__("json").dumps(value), encoding="utf-8")
        with mock.patch.object(
            RUNNER.shutil,
            "which",
            side_effect=AssertionError("PATH must not be searched"),
        ):
            self.assertEqual(RUNNER.main(["doctor"]), 2)

    def test_path_is_used_only_when_bundled_candidates_are_absent(self) -> None:
        with mock.patch.object(
            RUNNER.shutil,
            "which",
            side_effect=AssertionError("PATH must not be searched"),
        ):
            self.assertEqual(RUNNER.main(["doctor"]), 2)

    def test_explicit_root_skips_bundled_resolution(self) -> None:
        package = self.package_root("explicit")
        version = SimpleNamespace(returncode=0, stdout=b"v24.0.0\n")
        completed = SimpleNamespace(returncode=0)
        with mock.patch.object(
            RUNNER.subprocess,
            "run",
            side_effect=[version, completed],
        ) as run:
            result = RUNNER.main(["--archify-root", str(package), "doctor"])
        self.assertEqual(result, 0)
        self.assertEqual(Path(run.call_args_list[-1].args[0][1]).name, "archify.mjs")

    def test_environment_root_is_consumed_and_not_inherited(self) -> None:
        package = self.package_root("environment")
        version = SimpleNamespace(returncode=0, stdout=b"v24.0.0\n")
        completed = SimpleNamespace(returncode=0)
        with (
            mock.patch.object(RUNNER.subprocess, "run", side_effect=[version, completed]) as run,
            mock.patch.dict(
                os.environ,
                {"ARCHIFY_ROOT": str(package), "ARCHIFY_BIN": ""},
                clear=True,
            ),
        ):
            result = RUNNER.main(["doctor"])
        self.assertEqual(result, 0)
        child_environment = run.call_args_list[-1].kwargs["env"]
        self.assertNotIn("ARCHIFY_ROOT", child_environment)
        self.assertNotIn("ARCHIFY_BIN", child_environment)

    def test_all_public_top_level_commands_are_allowed_and_forwarded(self) -> None:
        expected = {
            "brands",
            "check",
            "compare",
            "deliver",
            "demo",
            "doctor",
            "examples",
            "guide",
            "inspect",
            "preview",
            "render",
            "validate",
            "visual-check",
        }
        self.assertEqual(RUNNER.ALLOWED_COMMANDS, expected)
        for command in sorted(expected):
            with (
                self.subTest(command=command),
                mock.patch.object(
                    RUNNER,
                    "_select_command",
                    side_effect=lambda forwarded, _bin, _root: ["managed-archify", *forwarded],
                ) as select,
                mock.patch.object(
                    RUNNER.subprocess,
                    "run",
                    return_value=SimpleNamespace(returncode=0),
                ) as run,
            ):
                self.assertEqual(RUNNER.main([command, "argument"]), 0)
                select.assert_called_once_with([command, "argument"], None, None)
                self.assertEqual(
                    run.call_args.args[0],
                    ["managed-archify", command, "argument"],
                )

    def test_unknown_command_is_rejected_before_resolution(self) -> None:
        with mock.patch.object(RUNNER, "_select_command") as select:
            self.assertEqual(RUNNER.main(["unknown-command"]), 2)
        select.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
