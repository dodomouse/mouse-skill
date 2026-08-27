#!/usr/bin/env python3
"""Regression tests for the bundled Archify resolver and companion installer."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import errno
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock


MODULE_ROOT = Path(__file__).resolve().parents[1]
WIZARD_ROOT = MODULE_ROOT.parents[1]
ENTRYPOINT_PATH = MODULE_ROOT / "scripts" / "bundled_archify_entrypoint.py"
INSTALLER_PATH = WIZARD_ROOT / "scripts" / "install_archify_companion.py"
UPDATER_PATH = WIZARD_ROOT.parent / "scripts" / "update_archify_snapshot.py"


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"could not load test module: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ENTRYPOINT = load_module("bundled_archify_entrypoint_under_test", ENTRYPOINT_PATH)
INSTALLER = load_module("install_archify_companion_under_test", INSTALLER_PATH)
UPDATER = load_module("update_archify_snapshot_under_test", UPDATER_PATH)


def git_blob_sha1(data: bytes) -> str:
    return hashlib.sha1(
        f"blob {len(data)}\0".encode("ascii") + data,
        usedforsecurity=False,
    ).hexdigest()


class TinyArchifyFixture:
    def __init__(self, base: Path, *, installed: bool = False) -> None:
        self.base = base
        parent = base / (".wuyong-third-party" if installed else "3rd-project")
        self.root = parent / "archify"
        self.manifest_path = parent / "archify.upstream.json"
        self.pointer_path = base / "pointer.json"
        self.files = {
            "LICENSE": b"MIT\n",
            "archify/LICENSE": b"MIT\n",
            "archify/package.json": json.dumps(
                {
                    "name": "archify",
                    "version": "2.15.0",
                    "bin": {"archify": "./bin/archify.mjs"},
                },
                sort_keys=True,
            ).encode("utf-8"),
            "archify/bin/archify.mjs": b"#!/usr/bin/env node\n",
            "archify/src/renderer.mjs": b"export const render = true;\n",
        }
        self.write_tree()
        self.manifest = self.build_manifest()
        self.write_manifest()
        self.write_pointer()

    def write_tree(self) -> None:
        for relative, content in self.files.items():
            path = self.root.joinpath(*relative.split("/"))
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)

    def build_manifest(self) -> dict:
        records = []
        for relative, content in sorted(self.files.items()):
            records.append(
                {
                    "path": relative,
                    "mode": "100755" if relative.endswith("archify.mjs") else "100644",
                    "sha1": git_blob_sha1(content),
                    "bytes": len(content),
                }
            )
        return {
            "schema_version": "mouse-skill-third-project-snapshot/v1",
            "project": "archify",
            "upstream": {
                "repository": "tt-a1i/archify",
                "commit": "a" * 40,
                "tree": "b" * 40,
            },
            "package": {
                "path": "archify/package.json",
                "name": "archify",
                "version": "2.15.0",
                "bin": "./bin/archify.mjs",
            },
            "snapshot": {
                "file_count": len(records),
                "total_bytes": sum(item["bytes"] for item in records),
                "files": records,
            },
        }

    def write_manifest(self) -> bytes:
        raw = (json.dumps(self.manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
        self.manifest_path.parent.mkdir(parents=True, exist_ok=True)
        self.manifest_path.write_bytes(raw)
        return raw

    def update_package(self, **updates) -> None:
        relative = "archify/package.json"
        package = json.loads(self.files[relative].decode("utf-8"))
        package.update(updates)
        raw = json.dumps(package, sort_keys=True).encode("utf-8")
        self.files[relative] = raw
        (self.root / "archify" / "package.json").write_bytes(raw)
        self.manifest["package"]["name"] = package.get("name")
        self.manifest["package"]["version"] = package.get("version")
        bin_map = package.get("bin") if isinstance(package.get("bin"), dict) else {}
        self.manifest["package"]["bin"] = bin_map.get("archify")
        for item in self.manifest["snapshot"]["files"]:
            if item["path"] == relative:
                item["bytes"] = len(raw)
                item["sha1"] = git_blob_sha1(raw)
        self.manifest["snapshot"]["total_bytes"] = sum(
            item["bytes"] for item in self.manifest["snapshot"]["files"]
        )
        self.write_manifest()

    def write_pointer(self) -> None:
        pointer = {
            "schema_version": "mouse-skill-archify-runtime-link/v1",
            "resolution_base": "wizard_parent",
            "candidates": [
                {
                    "kind": "repository_snapshot",
                    "path": "3rd-project/archify",
                    "manifest": "3rd-project/archify.upstream.json",
                },
                {
                    "kind": "installed_companion",
                    "path": ".wuyong-third-party/archify",
                    "manifest": ".wuyong-third-party/archify.upstream.json",
                },
            ],
            "package_subdirectory": "archify",
            "required_upstream": "tt-a1i/archify",
            "supported_version": ">=2.15.0,<3.0.0",
        }
        self.pointer_path.write_text(json.dumps(pointer), encoding="utf-8")


class BundledArchifyResolverTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="archify-resolver-test-")
        self.base = Path(self.temporary.name)
        self.old_wizard_root = ENTRYPOINT.WIZARD_ROOT
        ENTRYPOINT.WIZARD_ROOT = self.base / "wuyong-task-wizard"

    def tearDown(self) -> None:
        ENTRYPOINT.WIZARD_ROOT = self.old_wizard_root
        self.temporary.cleanup()

    def test_repository_snapshot_resolves_package_root(self) -> None:
        fixture = TinyArchifyFixture(self.base)
        resolved = ENTRYPOINT.resolve_bundled_archify_root(fixture.pointer_path)
        self.assertEqual(resolved, (fixture.root / "archify").resolve())

    def test_missing_repository_uses_installed_copy(self) -> None:
        fixture = TinyArchifyFixture(self.base, installed=True)
        resolved = ENTRYPOINT.resolve_bundled_archify_root(fixture.pointer_path)
        self.assertEqual(resolved, (fixture.root / "archify").resolve())

    def test_incomplete_candidate_pair_is_rejected(self) -> None:
        for installed, missing in (
            (False, "manifest"),
            (False, "snapshot directory"),
            (True, "manifest"),
            (True, "snapshot directory"),
        ):
            kind = "installed_companion" if installed else "repository_snapshot"
            with self.subTest(kind=kind, missing=missing):
                case_base = self.base / f"{kind}-{missing.replace(' ', '-')}"
                fixture = TinyArchifyFixture(case_base, installed=installed)
                if not installed:
                    TinyArchifyFixture(case_base, installed=True)
                if missing == "manifest":
                    fixture.manifest_path.unlink()
                else:
                    shutil.rmtree(fixture.root)
                with mock.patch.object(
                    ENTRYPOINT,
                    "WIZARD_ROOT",
                    case_base / "wuyong-task-wizard",
                ):
                    with self.assertRaisesRegex(
                        ENTRYPOINT.BundledArchifyError,
                        rf"{kind} candidate is incomplete: {missing} is missing",
                    ):
                        ENTRYPOINT.resolve_bundled_archify_root(fixture.pointer_path)

    def test_non_entry_file_tamper_is_rejected(self) -> None:
        fixture = TinyArchifyFixture(self.base)
        (fixture.root / "archify" / "src" / "renderer.mjs").write_text("tampered", encoding="utf-8")
        with self.assertRaises(ENTRYPOINT.BundledArchifyError):
            ENTRYPOINT.resolve_bundled_archify_root(fixture.pointer_path)

    def test_extra_file_is_rejected(self) -> None:
        fixture = TinyArchifyFixture(self.base)
        (fixture.root / "extra.txt").write_text("extra", encoding="utf-8")
        with self.assertRaises(ENTRYPOINT.BundledArchifyError):
            ENTRYPOINT.resolve_bundled_archify_root(fixture.pointer_path)

    def test_unsupported_version_is_rejected(self) -> None:
        fixture = TinyArchifyFixture(self.base)
        fixture.update_package(version="3.0.0")
        with self.assertRaises(ENTRYPOINT.BundledArchifyError):
            ENTRYPOINT.resolve_bundled_archify_root(fixture.pointer_path)

    def test_unknown_candidate_kind_and_invalid_commit_are_rejected(self) -> None:
        fixture = TinyArchifyFixture(self.base)
        pointer = json.loads(fixture.pointer_path.read_text(encoding="utf-8"))
        pointer["candidates"][0]["kind"] = "unknown"
        fixture.pointer_path.write_text(json.dumps(pointer), encoding="utf-8")
        with self.assertRaises(ENTRYPOINT.BundledArchifyError):
            ENTRYPOINT.resolve_bundled_archify_root(fixture.pointer_path)
        fixture.write_pointer()
        fixture.manifest["upstream"]["commit"] = "z" * 40
        fixture.write_manifest()
        with self.assertRaises(ENTRYPOINT.BundledArchifyError):
            ENTRYPOINT.resolve_bundled_archify_root(fixture.pointer_path)

    def test_only_bin_or_root_counts_as_explicit_location(self) -> None:
        self.assertFalse(ENTRYPOINT.explicit_configuration_present(["--archify-version", "2.15.0"], {}))
        self.assertTrue(ENTRYPOINT.explicit_configuration_present(["--archify-root", "x"], {}))
        self.assertTrue(ENTRYPOINT.explicit_configuration_present([], {"ARCHIFY_BIN": "x"}))

    def test_checked_in_pointer_contract(self) -> None:
        pointer = json.loads(ENTRYPOINT.POINTER_PATH.read_text(encoding="utf-8"))
        self.assertEqual(pointer["schema_version"], ENTRYPOINT.POINTER_SCHEMA)
        self.assertEqual(pointer["resolution_base"], "wizard_parent")
        self.assertEqual(pointer["required_upstream"], "tt-a1i/archify")
        self.assertEqual(pointer["supported_version"], ENTRYPOINT.SUPPORTED_VERSION)
        self.assertEqual(
            [(item["kind"], item["path"], item["manifest"]) for item in pointer["candidates"]],
            [
                ("repository_snapshot", "3rd-project/archify", "3rd-project/archify.upstream.json"),
                (
                    "installed_companion",
                    ".wuyong-third-party/archify",
                    ".wuyong-third-party/archify.upstream.json",
                ),
            ],
        )

    def test_platform_installers_invoke_the_companion_after_repo_scope_exit(self) -> None:
        installers = (
            (WIZARD_ROOT / "scripts" / "windows" / "install.ps1", "Install-ArchifyCompanion"),
            (WIZARD_ROOT / "scripts" / "linux" / "install.sh", "install_archify_companion"),
            (WIZARD_ROOT / "scripts" / "macos" / "install.sh", "install_archify_companion"),
        )
        for path, call_name in installers:
            with self.subTest(path=path.name, platform=path.parent.name):
                text = path.read_text(encoding="utf-8")
                self.assertIn("Repo-scope install is intentionally not automatic.", text)
                self.assertLess(text.index("Repo-scope install"), text.rfind(call_name))
                self.assertIn("install_archify_companion.py", text)
                self.assertIn("3rd-project", text)
                self.assertIn("archify.upstream.json", text)
                self.assertIn("--mode", text)
                if path.suffix == ".ps1":
                    self.assertIn("$existing -eq $source", text)
                    self.assertIn("-not $isReparsePoint", text)
                    self.assertIn("function Resolve-Python3Command", text)
                    self.assertIn("sys.version_info.major >= 3", text)
                    self.assertIn("$python.PrefixArgs", text)
                else:
                    self.assertIn('[[ "$existing" == "$source" ]]', text)
                    self.assertIn('! -L "$dest_dir"', text)

    def test_checked_in_snapshot_verifies_with_updater(self) -> None:
        result = UPDATER.verify_snapshot()
        self.assertEqual(result["status"], "pass")
        self.assertEqual(result["commit"], "98648ce928d2bda5516ec85b699e0b1ae8530885")
        self.assertEqual(result["version"], "2.15.0")
        self.assertEqual(result["file_count"], 432)


class ArchifyCompanionInstallerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="archify-installer-test-")
        self.base = Path(self.temporary.name)
        self.source_fixture = TinyArchifyFixture(self.base / "source")
        self.skills_root = self.base / "skills"

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def install(self, mode: str = "copy"):
        return INSTALLER.install_companion(
            self.skills_root,
            self.source_fixture.root,
            self.source_fixture.manifest_path,
            mode=mode,
        )

    def test_copy_install_is_exact_and_idempotent(self) -> None:
        expected_manifest = self.source_fixture.manifest_path.read_bytes()
        first = self.install("copy")
        with mock.patch.object(
            INSTALLER,
            "_copy_manifest_tree",
            wraps=INSTALLER._copy_manifest_tree,
        ) as copy_tree:
            second = self.install("copy")
        copy_tree.assert_not_called()
        self.assertEqual(first["status"], "installed")
        self.assertEqual(second["status"], "current")
        destination_manifest = self.skills_root / ".wuyong-third-party" / "archify.upstream.json"
        self.assertEqual(destination_manifest.read_bytes(), expected_manifest)

    def test_link_failure_uses_verified_copy_fallback(self) -> None:
        with mock.patch.object(INSTALLER.os, "symlink", side_effect=OSError("not permitted")):
            first = self.install("link")
            with mock.patch.object(
                INSTALLER,
                "_copy_manifest_tree",
                wraps=INSTALLER._copy_manifest_tree,
            ) as copy_tree:
                second = self.install("link")
        copy_tree.assert_not_called()
        self.assertEqual(first["status"], "installed")
        self.assertEqual(second["status"], "current")
        result = second
        self.assertEqual(result["install_kind"], "copy-fallback")
        destination = self.skills_root / ".wuyong-third-party" / "archify"
        self.assertTrue(destination.is_dir())
        INSTALLER.verify_tree(destination, self.source_fixture.manifest)

    def test_invalid_upstream_identity_is_rejected_before_install(self) -> None:
        for field in ("commit", "tree"):
            with self.subTest(field=field):
                fixture = TinyArchifyFixture(self.base / field)
                fixture.manifest["upstream"][field] = "z" * 40
                fixture.write_manifest()
                manifest_before = fixture.manifest_path.read_bytes()
                package_before = (fixture.root / "archify" / "package.json").read_bytes()
                with self.assertRaisesRegex(INSTALLER.InstallError, "invalid upstream identity"):
                    INSTALLER.install_companion(
                        self.base / f"skills-{field}",
                        fixture.root,
                        fixture.manifest_path,
                    )
                self.assertFalse((self.base / f"skills-{field}" / ".wuyong-third-party").exists())
                self.assertEqual(fixture.manifest_path.read_bytes(), manifest_before)
                self.assertEqual((fixture.root / "archify" / "package.json").read_bytes(), package_before)
                with mock.patch.object(
                    ENTRYPOINT,
                    "WIZARD_ROOT",
                    fixture.base / "wuyong-task-wizard",
                ):
                    with self.assertRaisesRegex(
                        ENTRYPOINT.BundledArchifyError,
                        "provenance does not match",
                    ):
                        ENTRYPOINT.resolve_bundled_archify_root(fixture.pointer_path)

    def test_unsupported_or_mismatched_package_is_rejected_before_install(self) -> None:
        cases = (
            (
                "unsupported-version",
                {"version": "3.0.0"},
                "outside the supported range",
                "outside the supported range",
            ),
            (
                "wrong-name",
                {"name": "not-archify"},
                "invalid package metadata",
                "package record is invalid",
            ),
            (
                "unsafe-bin",
                {"bin": {"archify": "../outside.mjs"}},
                "package metadata differs",
                "package metadata differs",
            ),
            (
                "wrong-safe-bin",
                {"bin": {"archify": "./src/renderer.mjs"}},
                "package metadata differs",
                "package metadata differs",
            ),
        )
        for name, updates, installer_message, runtime_message in cases:
            with self.subTest(name=name):
                fixture = TinyArchifyFixture(self.base / name)
                fixture.update_package(**updates)
                manifest_before = fixture.manifest_path.read_bytes()
                package_before = (fixture.root / "archify" / "package.json").read_bytes()
                with self.assertRaisesRegex(INSTALLER.InstallError, installer_message):
                    INSTALLER.install_companion(
                        self.base / f"skills-{name}",
                        fixture.root,
                        fixture.manifest_path,
                    )
                self.assertFalse((self.base / f"skills-{name}" / ".wuyong-third-party").exists())
                self.assertEqual(fixture.manifest_path.read_bytes(), manifest_before)
                self.assertEqual((fixture.root / "archify" / "package.json").read_bytes(), package_before)
                with mock.patch.object(
                    ENTRYPOINT,
                    "WIZARD_ROOT",
                    fixture.base / "wuyong-task-wizard",
                ):
                    with self.assertRaisesRegex(
                        ENTRYPOINT.BundledArchifyError,
                        runtime_message,
                    ):
                        ENTRYPOINT.resolve_bundled_archify_root(fixture.pointer_path)

    def test_real_symlink_install_is_idempotent_and_switches_modes(self) -> None:
        probe = self.base / "symlink-probe"
        try:
            os.symlink(self.source_fixture.root, probe, target_is_directory=True)
        except OSError as exc:
            if getattr(exc, "winerror", None) == 1314 or exc.errno in {
                errno.EACCES,
                errno.EPERM,
                errno.ENOSYS,
                getattr(errno, "ENOTSUP", -1),
                getattr(errno, "EOPNOTSUPP", -1),
            }:
                self.skipTest(f"directory symlink is unavailable: {exc}")
            raise
        else:
            probe.unlink()

        first_link = self.install("link")
        with mock.patch.object(
            INSTALLER.os,
            "symlink",
            wraps=INSTALLER.os.symlink,
        ) as create_link:
            second_link = self.install("link")
        create_link.assert_not_called()
        destination = self.skills_root / ".wuyong-third-party" / "archify"
        self.assertEqual(first_link["install_kind"], "symlink")
        self.assertEqual(first_link["status"], "installed")
        self.assertEqual(second_link["status"], "current")
        self.assertTrue(destination.is_symlink())
        self.assertEqual(destination.resolve(), self.source_fixture.root.resolve())

        copied = self.install("copy")
        self.assertEqual(copied["install_kind"], "copy")
        self.assertEqual(copied["status"], "installed")
        self.assertTrue(destination.is_dir())
        self.assertFalse(destination.is_symlink())

        linked_again = self.install("link")
        self.assertEqual(linked_again["install_kind"], "symlink")
        self.assertEqual(linked_again["status"], "installed")
        self.assertTrue(destination.is_symlink())
        self.assertEqual(destination.resolve(), self.source_fixture.root.resolve())

        installed_pointer = self.skills_root / "pointer.json"
        installed_pointer.write_bytes(self.source_fixture.pointer_path.read_bytes())
        with mock.patch.object(
            ENTRYPOINT,
            "WIZARD_ROOT",
            self.skills_root / "wuyong-task-wizard",
        ):
            resolved = ENTRYPOINT.resolve_bundled_archify_root(installed_pointer)
        self.assertEqual(resolved, (self.source_fixture.root / "archify").resolve())

    def test_installer_runtime_and_updater_share_strict_manifest_semantics(self) -> None:
        def uppercase_file_hash(fixture: TinyArchifyFixture) -> None:
            fixture.manifest["snapshot"]["files"][0]["sha1"] = (
                fixture.manifest["snapshot"]["files"][0]["sha1"].upper()
            )
            fixture.write_manifest()

        def numeric_commit(fixture: TinyArchifyFixture) -> None:
            fixture.manifest["upstream"]["commit"] = int("1" * 40)
            fixture.write_manifest()

        def wrong_schema(fixture: TinyArchifyFixture) -> None:
            fixture.manifest["schema_version"] = "wrong/v1"
            fixture.write_manifest()

        def numeric_path(fixture: TinyArchifyFixture) -> None:
            fixture.manifest["snapshot"]["files"][0]["path"] = 123
            fixture.write_manifest()

        def float_count(fixture: TinyArchifyFixture) -> None:
            fixture.manifest["snapshot"]["file_count"] = float(
                fixture.manifest["snapshot"]["file_count"]
            )
            fixture.write_manifest()

        cases = (
            ("version-suffix", lambda item: item.update_package(version="2.15.0+build")),
            ("unicode-version", lambda item: item.update_package(version="２.15.0")),
            ("leading-zero-version", lambda item: item.update_package(version="02.15.0")),
            ("uppercase-file-hash", uppercase_file_hash),
            ("numeric-commit", numeric_commit),
            ("wrong-schema", wrong_schema),
            ("numeric-path", numeric_path),
            ("float-count", float_count),
        )
        for name, mutate in cases:
            with self.subTest(name=name):
                fixture = TinyArchifyFixture(self.base / f"parity-{name}")
                mutate(fixture)
                manifest_before = fixture.manifest_path.read_bytes()
                with self.assertRaises(INSTALLER.InstallError):
                    INSTALLER.install_companion(
                        self.base / f"parity-skills-{name}",
                        fixture.root,
                        fixture.manifest_path,
                    )
                with mock.patch.object(
                    ENTRYPOINT,
                    "WIZARD_ROOT",
                    fixture.base / "wuyong-task-wizard",
                ):
                    with self.assertRaises(ENTRYPOINT.BundledArchifyError):
                        ENTRYPOINT.resolve_bundled_archify_root(fixture.pointer_path)
                with self.assertRaises(UPDATER.SnapshotError):
                    UPDATER.verify_snapshot(fixture.root, fixture.manifest_path)
                self.assertEqual(fixture.manifest_path.read_bytes(), manifest_before)

    def test_all_consumers_reject_actual_entry_limit_overflow(self) -> None:
        fixture = TinyArchifyFixture(self.base / "entry-limit")
        with (
            mock.patch.object(INSTALLER, "MAX_TREE_ENTRIES", 1),
            mock.patch.object(ENTRYPOINT, "MAX_TREE_ENTRIES", 1),
            mock.patch.object(UPDATER, "MAX_TREE_ENTRIES", 1),
            mock.patch.object(
                ENTRYPOINT,
                "WIZARD_ROOT",
                fixture.base / "wuyong-task-wizard",
            ),
        ):
            with self.assertRaises(INSTALLER.InstallError):
                INSTALLER.install_companion(
                    self.base / "entry-limit-skills",
                    fixture.root,
                    fixture.manifest_path,
                )
            with self.assertRaises(ENTRYPOINT.BundledArchifyError):
                ENTRYPOINT.resolve_bundled_archify_root(fixture.pointer_path)
            with self.assertRaises(UPDATER.SnapshotError):
                UPDATER.verify_snapshot(fixture.root, fixture.manifest_path)

    def test_unmanaged_destination_is_preserved(self) -> None:
        destination = self.skills_root / ".wuyong-third-party" / "archify"
        destination.mkdir(parents=True)
        sentinel = destination / "sentinel.txt"
        sentinel.write_text("keep", encoding="utf-8")
        with self.assertRaises(INSTALLER.InstallError):
            self.install("copy")
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "keep")

    def test_existing_lock_blocks_without_removing_lock(self) -> None:
        companion = self.skills_root / ".wuyong-third-party"
        companion.mkdir(parents=True)
        lock = companion / ".archify-install.lock"
        lock.write_text("occupied", encoding="utf-8")
        with self.assertRaises(INSTALLER.InstallError):
            self.install("copy")
        self.assertEqual(lock.read_text(encoding="utf-8"), "occupied")


if __name__ == "__main__":
    unittest.main(verbosity=2)
