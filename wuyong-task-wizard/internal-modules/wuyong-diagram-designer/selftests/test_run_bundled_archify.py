#!/usr/bin/env python3
"""Tests for the supported Archify runner surface."""

from __future__ import annotations

import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock


MODULE_ROOT = Path(__file__).resolve().parents[1]
RUNNER_PATH = MODULE_ROOT / "scripts" / "run_bundled_archify.py"


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"could not load test module: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


RUNNER = load_module("run_bundled_archify_under_test", RUNNER_PATH)


class ArchifyRunnerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="archify-runner-test-")
        self.base = Path(self.temporary.name)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def package_root(self, name: str = "package") -> Path:
        root = self.base / name
        entry = root / "bin" / "archify.mjs"
        entry.parent.mkdir(parents=True)
        entry.write_text("#!/usr/bin/env node\n", encoding="utf-8")
        (root / "package.json").write_text(
            json.dumps(
                {
                    "name": "archify",
                    "version": "2.15.0",
                    "bin": {"archify": "./bin/archify.mjs"},
                }
            ),
            encoding="utf-8",
        )
        return root

    def test_cli_location_is_consumed_and_overrides_environment(self) -> None:
        forwarded, archify_bin, archify_root = RUNNER._consume_location_options(
            ["doctor", "--archify-root", "cli-root"],
            {"ARCHIFY_BIN": "environment-bin"},
        )
        self.assertEqual(forwarded, ["doctor"])
        self.assertIsNone(archify_bin)
        self.assertEqual(archify_root, "cli-root")

    def test_bundled_root_runs_public_mjs_through_node(self) -> None:
        package = self.package_root()
        completed = mock.Mock(returncode=7)
        with (
            mock.patch.object(RUNNER.resolver, "resolve_bundled_archify_root", return_value=package),
            mock.patch.object(RUNNER.shutil, "which", side_effect=lambda name: "node-bin" if name == "node" else None),
            mock.patch.object(RUNNER.subprocess, "run", return_value=completed) as run,
            mock.patch.dict(
                os.environ,
                {
                    "NODE_OPTIONS": "--require injected.js",
                    "NODE_PATH": "untrusted",
                },
                clear=True,
            ),
        ):
            result = RUNNER.main(["doctor"])
        self.assertEqual(result, 7)
        args, kwargs = run.call_args
        self.assertEqual(
            args[0],
            ["node-bin", str((package / "bin" / "archify.mjs").resolve()), "doctor"],
        )
        self.assertFalse(kwargs["shell"])
        self.assertNotIn("NODE_OPTIONS", kwargs["env"])
        self.assertNotIn("NODE_PATH", kwargs["env"])

    def test_invalid_bundled_candidate_does_not_fall_back_to_path(self) -> None:
        with (
            mock.patch.object(
                RUNNER.resolver,
                "resolve_bundled_archify_root",
                side_effect=RUNNER.resolver.BundledArchifyError("changed"),
            ),
            mock.patch.object(RUNNER.shutil, "which") as which,
        ):
            self.assertEqual(RUNNER.main(["doctor"]), 2)
        which.assert_not_called()

    def test_path_is_used_only_when_bundled_candidates_are_absent(self) -> None:
        executable = self.base / "archify.exe"
        executable.write_bytes(b"executable")
        completed = mock.Mock(returncode=0)
        with (
            mock.patch.object(RUNNER.resolver, "resolve_bundled_archify_root", return_value=None),
            mock.patch.object(
                RUNNER.shutil,
                "which",
                side_effect=lambda name: str(executable) if name == "archify" else None,
            ),
            mock.patch.object(RUNNER.subprocess, "run", return_value=completed) as run,
        ):
            result = RUNNER.main(["doctor"])
        self.assertEqual(result, 0)
        self.assertEqual(run.call_args.args[0], [str(executable.resolve()), "doctor"])

    def test_explicit_root_skips_bundled_resolution(self) -> None:
        package = self.package_root("explicit")
        completed = mock.Mock(returncode=0)
        with (
            mock.patch.object(RUNNER.resolver, "resolve_bundled_archify_root") as resolve,
            mock.patch.object(RUNNER.shutil, "which", return_value="node-bin"),
            mock.patch.object(RUNNER.subprocess, "run", return_value=completed),
        ):
            result = RUNNER.main(["--archify-root", str(package), "doctor"])
        self.assertEqual(result, 0)
        resolve.assert_not_called()

    def test_environment_root_is_consumed_and_not_inherited(self) -> None:
        package = self.package_root("environment")
        completed = mock.Mock(returncode=0)
        with (
            mock.patch.object(RUNNER.resolver, "resolve_bundled_archify_root") as resolve,
            mock.patch.object(RUNNER.shutil, "which", return_value="node-bin"),
            mock.patch.object(RUNNER.subprocess, "run", return_value=completed) as run,
            mock.patch.dict(
                os.environ,
                {"ARCHIFY_ROOT": str(package), "ARCHIFY_BIN": ""},
                clear=True,
            ),
        ):
            result = RUNNER.main(["doctor"])
        self.assertEqual(result, 0)
        resolve.assert_not_called()
        self.assertNotIn("ARCHIFY_ROOT", run.call_args.kwargs["env"])
        self.assertNotIn("ARCHIFY_BIN", run.call_args.kwargs["env"])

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
                    side_effect=lambda forwarded, _bin, _root: ["archify", *forwarded],
                ) as select,
                mock.patch.object(
                    RUNNER.subprocess,
                    "run",
                    return_value=mock.Mock(returncode=0),
                ) as run,
            ):
                self.assertEqual(RUNNER.main([command, "argument"]), 0)
                select.assert_called_once_with([command, "argument"], None, None)
                self.assertEqual(run.call_args.args[0], ["archify", command, "argument"])

    def test_unknown_command_is_rejected_before_resolution(self) -> None:
        with mock.patch.object(
            RUNNER.resolver,
            "resolve_bundled_archify_root",
        ) as resolve:
            self.assertEqual(RUNNER.main(["unknown-command"]), 2)
            resolve.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
