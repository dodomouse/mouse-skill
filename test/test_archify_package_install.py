#!/usr/bin/env python3
"""Exercise Archify archive layout selection with real worktree validation."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import provider_manager as manager


class ArchifyPackageInstallTests(unittest.TestCase):
    def setUp(self) -> None:
        artifacts = ROOT / "codex_artifact"
        artifacts.mkdir(exist_ok=True)
        self.assertFalse(artifacts.is_symlink(), "test artifact root must be direct")
        temporary = tempfile.TemporaryDirectory(prefix="archify-package-", dir=artifacts)
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.payload = self.root / "payload"
        self.work = self.root / "work"
        self.node = self.root / "node.exe"

    def make_archive(
        self, *, root_manifest: bool = True, nested: bool = True,
        package_override: dict | None = None,
    ) -> tuple[manager.ProviderSpec, Path, dict[str, bytes]]:
        package = {"name": "archify", "version": "3.1.0", "bin": {"archify": "./bin/archify.mjs"}}
        package.update(package_override or {})
        prefix = "archify/" if nested else ""
        contents = {
            prefix + "package.json": json.dumps(package).encode(),
            prefix + "package-lock.json": b'{"lockfileVersion":3}',
            prefix + "bin/archify.mjs": b"console.log('3.1.0');\n",
            "README.md": b"Complete repository snapshot\n",
        }
        if nested and root_manifest:
            contents["package.json"] = b'{"name":"archify-repository","private":true}'
        rows = []
        directories: set[str] = set()
        for relative, content in sorted(contents.items()):
            rows.append({"path": relative, "bytes": len(content), "sha1": hashlib.sha1(
                f"blob {len(content)}\0".encode("ascii") + content
            ).hexdigest()})
            directories.update(parent.as_posix() for parent in Path(relative).parents if parent != Path("."))
        manifest = self.root / "snapshot.json"
        manifest.write_text(json.dumps({"snapshot": {"files": rows}}), encoding="utf-8")
        lock_path = prefix + "package-lock.json"
        spec = manager.ProviderSpec("archify", {}, {
            "version": "3.1.0",
            "worktree_identity": {
                "snapshot_manifest": "snapshot.json", "file_count": len(contents),
                "total_bytes": sum(map(len, contents.values())), "directory_count": len(directories),
            },
            "dependency_lock": {
                "upstream_repository_path": lock_path,
                "sha256": hashlib.sha256(contents[lock_path]).hexdigest(),
            },
        }, {})
        archive = self.root / "archify.zip"
        self.write_archive(archive, contents)
        return spec, archive, contents

    @staticmethod
    def write_archive(archive: Path, contents: dict[str, bytes]) -> None:
        with zipfile.ZipFile(archive, "w") as bundle:
            for relative, content in contents.items():
                bundle.writestr("repository/" + relative, content)

    def install(self, spec: manager.ProviderSpec, archive: Path):
        with mock.patch.object(manager, "ROOT", self.root):
            return manager._archive_provider(spec, archive, self.work, self.payload, self.node, None)

    def assert_install(self, **options) -> None:
        spec, archive, contents = self.make_archive(**options)
        executable, interpreter, metadata = self.install(spec, archive)
        self.assertEqual(executable, self.payload / "bin/archify.mjs")
        self.assertEqual(executable.read_bytes(), b"console.log('3.1.0');\n")
        self.assertEqual(interpreter, self.node)
        self.assertEqual(json.loads((self.payload / "package.json").read_text())["name"], "archify")
        self.assertEqual(metadata["archive_files"], len(contents))
        self.assertEqual(metadata["archive_bytes"], sum(map(len, contents.values())))

    def test_nested_package_with_repository_manifest(self) -> None:
        self.assert_install(root_manifest=True)

    def test_nested_package_without_repository_manifest(self) -> None:
        self.assert_install(root_manifest=False)

    def test_package_at_archive_root_remains_supported(self) -> None:
        self.assert_install(nested=False)

    def test_invalid_nested_package_name_is_rejected(self) -> None:
        self.assert_bad_package({"name": "other-package"})

    def test_invalid_nested_package_version_is_rejected(self) -> None:
        self.assert_bad_package({"version": "3.0.0"})

    def test_invalid_nested_package_entrypoint_is_rejected(self) -> None:
        self.assert_bad_package({"bin": {"archify": "bin/other.mjs"}})

    def assert_bad_package(self, override: dict) -> None:
        spec, archive, _ = self.make_archive(package_override=override)
        with self.assertRaisesRegex(manager.ProviderError, "package identity mismatch"):
            self.install(spec, archive)
        self.assertFalse(self.payload.exists())

    def test_repository_file_outside_package_is_still_validated(self) -> None:
        spec, archive, contents = self.make_archive()
        contents["README.md"] = b"Changed repository content\n"
        self.write_archive(archive, contents)
        with self.assertRaisesRegex(manager.ProviderError, "worktree file digest mismatch: README.md"):
            self.install(spec, archive)
        self.assertFalse(self.payload.exists())

    def test_dependency_lock_identity_is_still_validated(self) -> None:
        spec, archive, _ = self.make_archive()
        spec.lock["dependency_lock"]["sha256"] = "0" * 64
        with self.assertRaisesRegex(manager.ProviderError, "dependency lock digest mismatch"):
            self.install(spec, archive)
        self.assertFalse(self.payload.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
