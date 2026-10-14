#!/usr/bin/env python3
"""Compatibility tests for the managed Archify Provider transition."""

from __future__ import annotations

import importlib.util
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock


MODULE_ROOT = Path(__file__).resolve().parents[1]
REPOSITORY_ROOT = MODULE_ROOT.parents[2]
WIZARD_ROOT = MODULE_ROOT.parents[1]
ENTRYPOINT_PATH = MODULE_ROOT / "scripts" / "bundled_archify_entrypoint.py"
RUNNER_PATH = MODULE_ROOT / "scripts" / "run_bundled_archify.py"
INSTALLER_PATH = WIZARD_ROOT / "scripts" / "install_archify_companion.py"
UPDATER_PATH = REPOSITORY_ROOT / "scripts" / "update_archify_snapshot.py"
CURRENT_CONTRACT_PATH = MODULE_ROOT / "selftests" / "test_archify_provider_hub_contract.py"
SNAPSHOT_ROOT = REPOSITORY_ROOT / "3rd-project" / "archify"
SNAPSHOT_MANIFEST = REPOSITORY_ROOT / "3rd-project" / "archify.upstream.json"
ARCHIFY_STABLE_COMMIT = "1c2b42d660e4a7571813fb43839c79e3e9ca7720"
ARCHIFY_STABLE_TREE = "05a8194da98683b33b92e716fe4f34108cabd180"


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"could not load test module: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


ENTRYPOINT = load_module("bundled_archify_entrypoint_under_test", ENTRYPOINT_PATH)
RUNNER = load_module("bundled_archify_runner_transition_test", RUNNER_PATH)
INSTALLER = load_module("install_archify_companion_under_test", INSTALLER_PATH)
UPDATER = load_module("update_archify_snapshot_under_test", UPDATER_PATH)
CURRENT = load_module("archify_provider_hub_contract_helpers", CURRENT_CONTRACT_PATH)


def _bind_runner(install_root: Path) -> None:
    RUNNER.__file__ = str(CURRENT._copy_runtime_code(install_root))


def _copy_legacy_runtime(install_root: Path) -> Path:
    managed_root = install_root / ".wuyong-third-party"
    shutil.copytree(SNAPSHOT_ROOT, managed_root / "archify")
    shutil.copy2(SNAPSHOT_MANIFEST, managed_root / "archify.upstream.json")
    return managed_root


def _copy_repository_snapshot(base: Path) -> tuple[Path, Path, Path]:
    snapshot = base / "3rd-project" / "archify"
    manifest = base / "3rd-project" / "archify.upstream.json"
    snapshot.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(SNAPSHOT_ROOT, snapshot)
    shutil.copy2(SNAPSHOT_MANIFEST, manifest)
    pointer = base / "pointer.json"
    pointer.write_text(
        json.dumps(
            {
                "schema_version": ENTRYPOINT.POINTER_SCHEMA,
                "resolution_base": "wizard_parent",
                "candidates": [
                    {
                        "kind": "repository_snapshot",
                        "path": "3rd-project/archify",
                        "manifest": "3rd-project/archify.upstream.json",
                    }
                ],
                "package_subdirectory": "archify",
                "required_upstream": "tt-a1i/archify",
                "supported_version": ENTRYPOINT.SUPPORTED_VERSION,
            }
        ),
        encoding="utf-8",
    )
    return snapshot, manifest, pointer


def _fake_provider_group(
    install_root: Path,
    *,
    missing: str = "",
    mismatched_installation: str = "",
) -> SimpleNamespace:
    installation_id = "archify-legacy-facade-fixture"

    def resolve_provider(root: Path, provider_id: str):
        if Path(root) != install_root:
            raise RuntimeError("unexpected install root")
        if provider_id == missing:
            raise RuntimeError("fixture provider unavailable")
        current_id = (
            "different-installation"
            if provider_id == mismatched_installation
            else installation_id
        )
        return {
            "id": provider_id,
            "installation_id": current_id,
            "runtime_root": str(
                install_root / ".wuyong-third-party" / "providers" / provider_id / "fixture"
            ),
            "provider_source_revision": "fixture-revision",
            "active_version": "fixture-version",
        }

    return SimpleNamespace(resolve_provider=resolve_provider)


class BundledArchifyResolverTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="archify-resolver-test-")
        self.base = Path(self.temporary.name)
        _bind_runner(self.base)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_repository_snapshot_resolves_package_root(self) -> None:
        # The historical method name is retained. A repository snapshot is no
        # longer a runtime candidate for the public facade.
        (self.base / "3rd-project").mkdir()
        shutil.copytree(SNAPSHOT_ROOT, self.base / "3rd-project" / "archify")
        shutil.copy2(SNAPSHOT_MANIFEST, self.base / "3rd-project" / "archify.upstream.json")
        with mock.patch.object(
            RUNNER.shutil,
            "which",
            side_effect=AssertionError("PATH must not be searched"),
        ):
            with self.assertRaisesRegex(
                RUNNER.ArchifyRunnerError,
                "managed Archify Provider is unavailable",
            ):
                RUNNER._select_command(["doctor"], None, None)

    def test_missing_repository_uses_installed_copy(self) -> None:
        managed_root = _copy_legacy_runtime(self.base)
        version = SimpleNamespace(returncode=0, stdout=b"v24.0.0\n")
        with mock.patch.object(shutil, "which", return_value=sys.executable), mock.patch.object(
            subprocess, "run", return_value=version
        ):
            command = RUNNER._select_command(["doctor"], None, None)
        expected = managed_root / "archify" / "archify" / "bin" / "archify.mjs"
        self.assertEqual(Path(command[1]).resolve(), expected.resolve())

    def test_legacy_runtime_source_revision_uses_verified_manifest(self) -> None:
        managed_root = _copy_legacy_runtime(self.base)
        manifest_path = managed_root / "archify.upstream.json"
        manifest_bytes = manifest_path.read_bytes()
        manifest = json.loads(manifest_bytes)
        provider_resolver = load_module(
            "legacy_archify_revision_resolver",
            self.base / "wuyong-task-wizard/internal-runtime/provider-hub/provider_resolver.py",
        )
        version = SimpleNamespace(returncode=0, stdout=b"v24.0.0\n")
        with mock.patch.object(shutil, "which", return_value=sys.executable), mock.patch.object(
            subprocess, "run", return_value=version
        ):
            runtime = provider_resolver.resolve_provider(self.base, "archify")
        self.assertEqual(runtime["resolution"], "legacy-managed")
        self.assertEqual(runtime["active_version"], "3.1.0")
        self.assertEqual(manifest["upstream"]["commit"], ARCHIFY_STABLE_COMMIT)
        self.assertEqual(runtime["provider_source_revision"], manifest["upstream"]["commit"])
        self.assertEqual(runtime["source_revision"], manifest["upstream"]["commit"])
        expected_digest = "sha256:" + hashlib.sha256(manifest_bytes).hexdigest()
        self.assertEqual(runtime["catalog_digest"], expected_digest)
        self.assertEqual(runtime["lock_digest"], expected_digest)

    def test_legacy_runtime_rejects_invalid_manifest_revision_before_node_probe(self) -> None:
        managed_root = _copy_legacy_runtime(self.base)
        manifest_path = managed_root / "archify.upstream.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["upstream"]["commit"] = "not-a-commit"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        provider_resolver = load_module(
            "legacy_archify_invalid_revision_resolver",
            self.base / "wuyong-task-wizard/internal-runtime/provider-hub/provider_resolver.py",
        )
        with mock.patch.object(subprocess, "run", side_effect=AssertionError("invalid provenance must not probe Node")):
            with self.assertRaisesRegex(provider_resolver.ResolutionError, "integrity validation failed"):
                provider_resolver.resolve_provider(self.base, "archify")

    def test_legacy_runtime_rejects_manifest_replacement_after_validation(self) -> None:
        managed_root = _copy_legacy_runtime(self.base)
        manifest_path = managed_root / "archify.upstream.json"
        provider_resolver = load_module(
            "legacy_archify_replaced_revision_resolver",
            self.base / "wuyong-task-wizard/internal-runtime/provider-hub/provider_resolver.py",
        )

        def replace_manifest_during_node_probe(*args, **kwargs):
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["upstream"]["commit"] = "f" * 40
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            return SimpleNamespace(returncode=0, stdout=b"v24.0.0\n")

        with mock.patch.object(shutil, "which", return_value=sys.executable), mock.patch.object(
            subprocess, "run", side_effect=replace_manifest_during_node_probe
        ):
            with self.assertRaisesRegex(provider_resolver.ResolutionError, "manifest changed after validation"):
                provider_resolver.resolve_provider(self.base, "archify")

    def test_incomplete_candidate_pair_is_rejected(self) -> None:
        (self.base / ".wuyong-third-party" / "archify").mkdir(parents=True)
        with self.assertRaisesRegex(
            RUNNER.ArchifyRunnerError,
            "managed Archify Provider is unavailable",
        ):
            RUNNER._select_command(["doctor"], None, None)

    def test_non_entry_file_tamper_is_rejected(self) -> None:
        managed_root = _copy_legacy_runtime(self.base)
        (managed_root / "archify" / "README.md").write_text("tampered\n", encoding="utf-8")
        with self.assertRaisesRegex(RUNNER.ArchifyRunnerError, "unavailable"):
            RUNNER._select_command(["doctor"], None, None)

    def test_extra_file_is_rejected(self) -> None:
        managed_root = _copy_legacy_runtime(self.base)
        (managed_root / "archify" / "unexpected-user-file.txt").write_text(
            "must not be adopted\n", encoding="utf-8"
        )
        with self.assertRaisesRegex(RUNNER.ArchifyRunnerError, "unavailable"):
            RUNNER._select_command(["doctor"], None, None)

    def test_unsupported_version_is_rejected(self) -> None:
        managed_root = _copy_legacy_runtime(self.base)
        package = managed_root / "archify" / "archify" / "package.json"
        value = json.loads(package.read_text(encoding="utf-8"))
        value["version"] = "3.0.2"
        package.write_text(json.dumps(value), encoding="utf-8")
        with self.assertRaisesRegex(RUNNER.ArchifyRunnerError, "unavailable"):
            RUNNER._select_command(["doctor"], None, None)

    def test_unknown_candidate_kind_and_invalid_commit_are_rejected(self) -> None:
        managed_root = self.base / ".wuyong-third-party"
        managed_root.mkdir()
        (managed_root / "provider-runtime.json").write_text(
            json.dumps({"schema_version": "unknown/v1", "providers": []}),
            encoding="utf-8",
        )
        _copy_legacy_runtime(self.base)
        with self.assertRaisesRegex(RUNNER.ArchifyRunnerError, "unavailable"):
            RUNNER._select_command(["doctor"], None, None)

    def test_only_bin_or_root_counts_as_explicit_location(self) -> None:
        forwarded, configured_bin, configured_root = RUNNER._consume_location_options(
            ["doctor", "--archify-root", "x"], {}
        )
        self.assertEqual(forwarded, ["doctor"])
        self.assertIsNone(configured_bin)
        self.assertEqual(configured_root, "x")
        with self.assertRaisesRegex(RUNNER.ArchifyRunnerError, "select only one"):
            RUNNER._consume_location_options(
                ["doctor"], {"ARCHIFY_BIN": "x", "ARCHIFY_ROOT": "y"}
            )

    def test_checked_in_pointer_contract(self) -> None:
        pointer = json.loads(ENTRYPOINT.POINTER_PATH.read_text(encoding="utf-8"))
        self.assertEqual(pointer["schema_version"], ENTRYPOINT.POINTER_SCHEMA)
        self.assertIn(
            ("installed_companion", ".wuyong-third-party/archify"),
            [(row["kind"], row["path"]) for row in pointer["candidates"]],
        )
        self.assertIn("provider-hub", RUNNER._select_command.__code__.co_consts)

    def test_platform_installers_invoke_the_companion_after_repo_scope_exit(self) -> None:
        installers = (
            WIZARD_ROOT / "scripts" / "windows" / "install.ps1",
            WIZARD_ROOT / "scripts" / "linux" / "install.sh",
            WIZARD_ROOT / "scripts" / "macos" / "install.sh",
        )
        for path in installers:
            with self.subTest(platform=path.parent.name):
                text = path.read_text(encoding="utf-8")
                self.assertIn("install_archify_companion.py", text)
                self.assertIn("Repo-scope install is intentionally not automatic.", text)
        facade = INSTALLER_PATH.read_text(encoding="utf-8")
        self.assertIn("verification-only", facade)
        self.assertNotIn("copytree(", facade)
        self.assertNotIn("os.symlink(", facade)

    def test_blob_hash_uses_readable_stream_length(self) -> None:
        path = self.base / "protected.bin"
        data = b"original upstream bytes"
        path.write_bytes(data)
        with mock.patch.object(Path, "stat", return_value=SimpleNamespace(st_size=len(data) + 4096)):
            digest, size = UPDATER._git_blob_sha1_file(path, len(data))
        self.assertEqual((digest, size), (UPDATER._git_blob_sha1(data), len(data)))
        for expected in (len(data) - 1, len(data) + 1):
            with self.assertRaisesRegex(UPDATER.SnapshotError, "size changed"):
                UPDATER._git_blob_sha1_file(path, expected)

    def test_checked_in_snapshot_verifies_with_updater(self) -> None:
        result = UPDATER.verify_snapshot()
        self.assertEqual(result["status"], "pass")
        self.assertEqual(result["commit"], ARCHIFY_STABLE_COMMIT)
        self.assertEqual(result["tree"], ARCHIFY_STABLE_TREE)
        self.assertEqual(result["version"], "3.1.0")


class ArchifyCompanionInstallerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="archify-installer-test-")
        self.base = Path(self.temporary.name)
        self.skills_root = self.base / "skills"
        self.skills_root.mkdir()

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def install(self, mode: str = "copy"):
        resolver = _fake_provider_group(self.skills_root)
        with mock.patch.object(INSTALLER, "_load_provider_resolver", return_value=resolver):
            return INSTALLER.install_companion(self.skills_root, mode=mode)

    def test_copy_install_is_exact_and_idempotent(self) -> None:
        before = set(self.skills_root.rglob("*"))
        first = self.install("copy")
        second = self.install("copy")
        self.assertEqual(first["status"], "ready")
        self.assertEqual(second, first)
        self.assertEqual(first["writes"], [])
        self.assertEqual(set(self.skills_root.rglob("*")), before)

    def test_link_failure_uses_verified_copy_fallback(self) -> None:
        # Link remains a parsed legacy mode, but it cannot start a copy fallback.
        with mock.patch.object(
            INSTALLER.os,
            "symlink",
            side_effect=AssertionError("legacy facade must not create links"),
            create=True,
        ):
            result = self.install("link")
        self.assertEqual(result["install_kind"], "managed-provider")
        self.assertEqual(result["legacy_arguments"]["effect"], "verification-only")
        self.assertEqual(result["writes"], [])

    def test_invalid_upstream_identity_is_rejected_before_install(self) -> None:
        custom_source = self.base / "custom-source"
        custom_manifest = self.base / "custom-manifest.json"
        with mock.patch.object(
            INSTALLER,
            "_load_provider_resolver",
            side_effect=AssertionError("resolver must not run for custom snapshot inputs"),
        ):
            with self.assertRaisesRegex(INSTALLER.InstallError, "custom Archify snapshot"):
                INSTALLER.install_companion(
                    self.skills_root,
                    custom_source,
                    custom_manifest,
                )
        self.assertEqual(list(self.skills_root.iterdir()), [])

    def test_unsupported_or_mismatched_package_is_rejected_before_install(self) -> None:
        for mode in ("copy", "link"):
            with self.subTest(mode=mode):
                with self.assertRaisesRegex(INSTALLER.InstallError, "custom Archify snapshot"):
                    INSTALLER.install_companion(
                        self.skills_root,
                        self.base / f"unsupported-{mode}",
                        self.base / f"unsupported-{mode}.json",
                        mode=mode,
                    )
        self.assertEqual(list(self.skills_root.iterdir()), [])

    def test_real_symlink_install_is_idempotent_and_switches_modes(self) -> None:
        copy_result = self.install("copy")
        link_result = self.install("link")
        copy_again = self.install("copy")
        self.assertEqual(copy_result["installation_id"], link_result["installation_id"])
        self.assertEqual(copy_result["installation_id"], copy_again["installation_id"])
        self.assertEqual(copy_result["writes"], [])
        self.assertEqual(link_result["writes"], [])
        self.assertFalse((self.skills_root / ".wuyong-third-party" / "archify").exists())

    def test_installer_runtime_and_updater_share_strict_manifest_semantics(self) -> None:
        missing = _fake_provider_group(self.skills_root, missing="codegraph")
        with mock.patch.object(INSTALLER, "_load_provider_resolver", return_value=missing):
            with self.assertRaisesRegex(INSTALLER.InstallError, "complete managed Provider group"):
                INSTALLER.install_companion(self.skills_root)
        mismatched = _fake_provider_group(
            self.skills_root, mismatched_installation="archify"
        )
        with mock.patch.object(INSTALLER, "_load_provider_resolver", return_value=mismatched):
            with self.assertRaisesRegex(INSTALLER.InstallError, "one atomic installation"):
                INSTALLER.install_companion(self.skills_root)
        snapshot, manifest, pointer = _copy_repository_snapshot(self.base / "strict-manifest")
        value = json.loads(manifest.read_text(encoding="utf-8"))
        value["schema_version"] = "wrong/v1"
        manifest.write_text(json.dumps(value), encoding="utf-8")
        with mock.patch.object(
            ENTRYPOINT,
            "WIZARD_ROOT",
            self.base / "strict-manifest" / "wuyong-task-wizard",
        ):
            with self.assertRaises(ENTRYPOINT.BundledArchifyError):
                ENTRYPOINT.resolve_bundled_archify_root(pointer)
        with self.assertRaises(UPDATER.SnapshotError):
            UPDATER.verify_snapshot(snapshot, manifest)

    def test_all_consumers_reject_actual_entry_limit_overflow(self) -> None:
        custom, manifest, pointer = _copy_repository_snapshot(self.base / "entry-limit")
        with mock.patch.object(
            INSTALLER,
            "_load_provider_resolver",
            side_effect=AssertionError("custom tree must be rejected before traversal"),
        ):
            with self.assertRaisesRegex(INSTALLER.InstallError, "custom Archify snapshot"):
                INSTALLER.install_companion(
                    self.skills_root,
                    custom,
                    manifest,
                )
        with (
            mock.patch.object(ENTRYPOINT, "MAX_TREE_ENTRIES", 1),
            mock.patch.object(UPDATER, "MAX_TREE_ENTRIES", 1),
            mock.patch.object(
                ENTRYPOINT,
                "WIZARD_ROOT",
                self.base / "entry-limit" / "wuyong-task-wizard",
            ),
        ):
            with self.assertRaises(ENTRYPOINT.BundledArchifyError):
                ENTRYPOINT.resolve_bundled_archify_root(pointer)
            with self.assertRaises(UPDATER.SnapshotError):
                UPDATER.verify_snapshot(custom, manifest)

    def test_unmanaged_destination_is_preserved(self) -> None:
        destination = self.skills_root / ".wuyong-third-party" / "archify"
        destination.mkdir(parents=True)
        sentinel = destination / "sentinel.txt"
        sentinel.write_text("keep", encoding="utf-8")
        with self.assertRaisesRegex(INSTALLER.InstallError, "unavailable"):
            resolver = _fake_provider_group(self.skills_root, missing="archify")
            with mock.patch.object(INSTALLER, "_load_provider_resolver", return_value=resolver):
                INSTALLER.install_companion(self.skills_root)
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "keep")

    def test_existing_lock_blocks_without_removing_lock(self) -> None:
        managed = self.skills_root / ".wuyong-third-party"
        managed.mkdir()
        lock = managed / ".archify-install.lock"
        lock.write_text("historical-owner", encoding="utf-8")
        result = self.install("copy")
        self.assertEqual(result["status"], "ready")
        self.assertEqual(lock.read_text(encoding="utf-8"), "historical-owner")


if __name__ == "__main__":
    unittest.main(verbosity=2)
