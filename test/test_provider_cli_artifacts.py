#!/usr/bin/env python3
"""CLI artifact lifecycle fixtures; these do not claim real Provider execution."""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import errno
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("provider_cli_artifacts_test", ROOT / "wuyong-task-wizard/scripts/provider_cli.py")
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)
runner = cli._load("provider_runner.py", "_provider_cli_artifacts_real_runner")


class DoctorArtifactDirectoryTests(unittest.TestCase):
    def setUp(self) -> None:
        base = ROOT / "codex_artifact"
        base.mkdir(exist_ok=True)
        self.assertFalse(base.is_symlink())
        temporary = tempfile.TemporaryDirectory(prefix="provider-cli-artifacts-", dir=base)
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve(strict=True)
        self.workspace = self.root / "installed"
        self.workspace.mkdir()

    def context(self, path: Path | str | None):
        return cli._doctor_artifact_directory(None if path is None else str(path), self.workspace, runner)

    def link(self, path: Path, target: Path) -> None:
        try:
            path.symlink_to(target, target_is_directory=True)
        except OSError as exc:
            if exc.errno in {errno.EPERM, errno.EACCES, errno.ENOSYS, errno.ENOTSUP} or getattr(exc, "winerror", None) in {50, 1314}:
                self.skipTest(f"directory symlink unavailable on this host: {exc}")
            raise

    def test_explicit_directory_retains_original_file_bytes(self) -> None:
        destination = self.root / "doctor-artifacts"
        destination.mkdir()
        with self.context(destination) as path:
            self.assertEqual(path, destination)
            artifact = path / "provider-output.json"
            payload = b'{"fixture":"CLI lifecycle only"}\n'
            artifact.write_bytes(payload)
        self.assertEqual(artifact.read_bytes(), payload)
        self.assertEqual(list(destination.iterdir()), [artifact])

    def test_default_still_cleans_its_owned_temporary_directory(self) -> None:
        with mock.patch.object(cli.tempfile, "tempdir", str(self.root)):
            with self.context(None) as path:
                self.assertEqual(path.parent, self.root)
                (path / "fixture.json").write_bytes(b"{}\n")
            self.assertFalse(path.exists())
        self.assertTrue(self.workspace.is_dir())

    def test_explicit_directory_retains_failure_diagnostics(self) -> None:
        destination = self.root / "failed-doctor"
        destination.mkdir()
        artifact = destination / "diagnostic.json"
        with self.assertRaisesRegex(RuntimeError, "fixture failure"):
            with self.context(destination):
                artifact.write_bytes(b'{"status":"failed"}\n')
                raise RuntimeError("fixture failure")
        self.assertEqual(artifact.read_bytes(), b'{"status":"failed"}\n')

    def test_missing_file_and_nonempty_targets_are_preserved(self) -> None:
        missing = self.root / "missing"
        file = self.root / "file"
        file.write_bytes(b"preserve file\n")
        nonempty = self.root / "nonempty"
        nonempty.mkdir()
        sentinel = nonempty / "sentinel"
        sentinel.write_bytes(b"preserve directory\n")
        for destination in (missing, file, nonempty):
            with self.subTest(destination=destination.name), self.assertRaises((OSError, ValueError, RuntimeError)):
                with self.context(destination):
                    self.fail("unsafe target was accepted")
        self.assertFalse(missing.exists())
        self.assertEqual(file.read_bytes(), b"preserve file\n")
        self.assertEqual(sentinel.read_bytes(), b"preserve directory\n")
        self.assertEqual(list(nonempty.iterdir()), [sentinel])

    def test_relative_traversal_and_installation_overlap_are_rejected(self) -> None:
        child = self.workspace / "child"
        child.mkdir()
        for destination in ("relative", self.root / "missing/../escaped", self.workspace, child, self.root):
            with self.subTest(destination=str(destination)), self.assertRaises((ValueError, RuntimeError)):
                with self.context(destination):
                    self.fail("invalid artifact boundary was accepted")
        self.assertFalse((self.root / "escaped").exists())
        self.assertEqual(list(child.iterdir()), [])

    def test_link_and_link_ancestor_are_rejected_without_writing_target(self) -> None:
        target = self.root / "unknown"
        target.mkdir()
        child = target / "child"
        child.mkdir()
        link = self.root / "link"
        self.link(link, target)
        for destination in (link, link / "child"):
            with self.subTest(destination=str(destination)), self.assertRaises((ValueError, RuntimeError)):
                with self.context(destination):
                    self.fail("indirect artifact root was accepted")
        self.assertTrue(link.is_symlink())
        self.assertEqual(list(target.iterdir()), [child])
        self.assertEqual(list(child.iterdir()), [])

    def test_dangling_directory_link_is_preserved(self) -> None:
        target = self.root / "missing-target"
        link = self.root / "dangling"
        self.link(link, target)
        with self.assertRaises((OSError, ValueError, RuntimeError)):
            with self.context(link):
                self.fail("dangling artifact root was accepted")
        self.assertTrue(link.is_symlink())
        self.assertFalse(target.exists())

    def test_doctor_dispatch_preserves_receipt_paths_and_digests(self) -> None:
        destination = self.root / "doctor-artifacts"
        destination.mkdir()
        calls = []

        def fixture_run(request, resolved):
            # Only command plumbing is simulated. The path validation above
            # uses the actual installed-Hub helper and real filesystem objects.
            self.assertEqual(request["artifact_root"], str(destination))
            calls.append(request["provider_id"])
            path = destination / (request["provider_id"] + ".json")
            payload = json.dumps({"fixture": request["provider_id"]}).encode()
            path.write_bytes(payload)
            return {"receipt": {"status": "success", "artifacts": [
                {"path": str(path), "sha256": hashlib.sha256(payload).hexdigest(), "kind": "fixture-only"}
            ]}}

        components = {
            "provider_resolver.py": SimpleNamespace(resolve_provider=lambda *args: {"resolution": "managed"}),
            "provider_runner.py": SimpleNamespace(_assert_direct_path=runner._assert_direct_path, run_provider=fixture_run),
            "provider_health.py": SimpleNamespace(health_record=lambda *args: {"status": "healthy"}),
        }
        output = io.StringIO()
        with mock.patch.object(cli, "_load", side_effect=lambda filename, name: components[filename]), \
                mock.patch.object(sys, "argv", [str(cli.__file__), "--install-root", str(self.workspace), "doctor", "--artifact-root", str(destination)]), \
                redirect_stdout(output):
            self.assertEqual(cli.main(), 0)
        result = json.loads(output.getvalue())
        self.assertEqual(result["status"], "pass")
        self.assertEqual(calls, ["graphify", "code-review-graph", "codegraph", "archify"])
        for check in result["checks"]:
            for reference in check["receipt"]["artifacts"]:
                path = Path(reference["path"])
                self.assertEqual(path.parent, destination)
                self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), reference["sha256"])

    def test_artifact_option_is_doctor_only(self) -> None:
        for command in (["list"], ["resolve", "graphify"]):
            with self.subTest(command=command), mock.patch.object(sys, "argv", [str(cli.__file__), *command, "--artifact-root", str(self.root)]), \
                    mock.patch.object(cli, "_load") as load, redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as raised:
                cli.main()
            self.assertEqual(raised.exception.code, 2)
            load.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
