#!/usr/bin/env python3
"""Moli's fixed release installation, resource preservation and browser smoke."""
from __future__ import annotations

import argparse
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import provider_manager as manager

RELEASE_CACHE: Path | None = None


class MoliInstallTests(unittest.TestCase):
    def setUp(self) -> None:
        self.catalog, self.lock, self.compatibility, specs = manager.load_contracts()
        self.spec = next(row for row in specs if row.provider_id == "moli")

    def test_required_browser_uses_fixed_native_release(self) -> None:
        self.assertEqual(manager.PROVIDER_IDS[-1], "moli")
        self.assertEqual(self.spec.lock["git_ref"], "v" + self.spec.version)
        self.assertEqual(self.spec.catalog["capabilities"], ["browser-fetch", "browser-cdp"])
        self.assertEqual(self.spec.catalog["license"], "Apache-2.0 OR MIT")

    def test_each_host_selects_exact_locked_archive_without_mutation(self) -> None:
        before = copy.deepcopy(self.spec.lock)
        for variant in before["platform_artifacts"]:
            host = {"windows": "win32", "macos": "darwin", "linux": "linux"}[variant["platform"]]
            with self.subTest(target=variant["target"]), mock.patch.object(sys, "platform", host), mock.patch.object(manager.platform, "machine", return_value=variant["architecture"]):
                selected = manager._artifact_identity(self.spec)
                for key, value in variant.items():
                    self.assertEqual(selected[key], value)
        self.assertEqual(self.spec.lock, before)

    def test_unsupported_host_is_rejected(self) -> None:
        with mock.patch.object(manager.platform, "machine", return_value="riscv64"):
            with self.assertRaisesRegex(manager.ProviderError, "no locked artifact"):
                manager._artifact_identity(self.spec)

    def test_release_contract_rejects_tampering_and_incomplete_platforms(self) -> None:
        mutations = (
            lambda row: row["platform_artifacts"].pop(),
            lambda row: row["platform_artifacts"].__setitem__(1, copy.deepcopy(row["platform_artifacts"][0])),
            lambda row: row["platform_artifacts"][0].__setitem__("artifact_url_or_registry_identity", "https://example.invalid/moli.tar.gz"),
            lambda row: row["platform_artifacts"][0].__setitem__("executable_relative_path", "../moli"),
            lambda row: row["platform_artifacts"][0].__setitem__("executable_sha256", ""),
            lambda row: row.__setitem__("git_ref", "main"),
            lambda row: row.__setitem__("artifact_sha256_or_registry_integrity", "sha256:" + "0" * 64),
        )
        for index, mutate in enumerate(mutations):
            row = copy.deepcopy(self.spec.lock)
            mutate(row)
            with self.subTest(case=index), self.assertRaises(manager.ProviderError):
                manager._validate_moli_artifacts(row)

    def fixture_spec(self, binary: bytes) -> tuple[manager.ProviderSpec, dict]:
        locked = copy.deepcopy(self.spec.lock)
        selected = manager._artifact_identity(self.spec)
        for variant in locked["platform_artifacts"]:
            if variant["target"] == selected["target"]:
                variant["executable_sha256"] = hashlib.sha256(binary).hexdigest()
                variant["executable_size_bytes"] = len(binary)
        return manager.ProviderSpec("moli", self.spec.catalog, locked, self.spec.compatibility), selected

    def test_archive_preserves_complete_resources_and_notices(self) -> None:
        binary = b"reviewed-native-browser"
        spec, selected = self.fixture_spec(binary)
        prefix = Path(selected["executable_relative_path"]).parent.as_posix()
        files = {selected["executable_relative_path"]: binary}
        for name in ("LICENSE-APACHE", "LICENSE-MIT", "README.md", "license-metadata.json", "RELEASING.md", "licenses/component.txt", "resources/browser.dat"):
            files[prefix + "/" + name] = name.encode()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            artifact = root / "fixture.tar.gz"
            with tarfile.open(artifact, "w:gz") as archive:
                for name, data in files.items():
                    entry = tarfile.TarInfo(name)
                    entry.size = len(data)
                    archive.addfile(entry, io.BytesIO(data))
            payload = root / "payload"
            executable, interpreter, detail = manager._archive_provider(spec, artifact, root, payload, Path(sys.executable), None)
            self.assertIsNone(interpreter)
            self.assertEqual(executable.read_bytes(), binary)
            self.assertEqual((payload / "resources/browser.dat").read_bytes(), b"resources/browser.dat")
            self.assertEqual((payload / "licenses/component.txt").read_bytes(), b"licenses/component.txt")
            self.assertEqual(len([path for path in payload.rglob("*") if path.is_file()]), len(files))
            self.assertEqual(detail["distribution_resources"], "complete-reviewed-release-tree")
            if os.name != "nt":
                self.assertTrue(os.access(executable, os.X_OK))

    def test_archive_rejects_wrong_native_binary(self) -> None:
        spec, selected = self.fixture_spec(b"expected-binary")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            artifact = root / "fixture.tar.gz"
            with tarfile.open(artifact, "w:gz") as archive:
                entry = tarfile.TarInfo(selected["executable_relative_path"])
                entry.size = 5
                archive.addfile(entry, io.BytesIO(b"wrong"))
            with self.assertRaisesRegex(manager.ProviderError, "executable identity mismatch"):
                manager._archive_provider(spec, artifact, root, root / "payload", Path(sys.executable), None)

    def test_complete_historical_generations_remain_recognized(self) -> None:
        for ids in (manager.LEGACY_PROVIDER_IDS, manager.PREVIOUS_PROVIDER_IDS, manager.PROVIDER_IDS):
            self.assertEqual(manager._generation_provider_ids({"providers": [{"id": item} for item in ids]}), ids)
        with self.assertRaises(manager.ProviderError):
            manager._generation_provider_ids({"providers": [{"id": "moli"}]})

    def test_upstream_check_does_not_change_lock_or_install(self) -> None:
        before = manager.LOCK_PATH.read_bytes()
        requested = []

        def response(request, **_kwargs):
            requested.append(request.full_url)
            if "pypi.org" in request.full_url:
                payload = {"info": {"version": "0.0.0"}}
            elif "registry.npmjs.org" in request.full_url:
                payload = {"dist-tags": {"latest": "0.0.0"}}
            elif "/releases/" in request.full_url:
                payload = {"tag_name": "v" + self.spec.version}
            else:
                payload = {"sha": "0" * 40}
            return io.BytesIO(json.dumps(payload).encode())

        with mock.patch.object(manager.urllib.request, "urlopen", side_effect=response):
            report = manager.lifecycle_action(manager.build_parser().parse_args(["check-upstream"]))
        row = next(row for row in report["providers"] if row["id"] == "moli")
        self.assertIn("https://api.github.com/repos/lexmount/moli/releases/latest", requested)
        self.assertFalse(row["candidate_changed"])
        self.assertEqual(manager.LOCK_PATH.read_bytes(), before)

    def test_real_release_identity_version_and_page_authored_javascript(self) -> None:
        if RELEASE_CACHE is None:
            self.skipTest("pass --release-cache for the reviewed host binary")
        selected = manager._artifact_identity(self.spec)
        assert RELEASE_CACHE is not None
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            artifact = manager._obtain_artifact(self.spec, root / "download", RELEASE_CACHE)
            executable, interpreter, detail = manager._archive_provider(self.spec, artifact, root, root / "payload", Path(sys.executable), None)
            self.assertIsNone(interpreter)
            self.assertEqual(detail["executable_sha256"], selected["executable_sha256"])
            staged = manager.StagedProvider(self.spec, root / "payload", executable, None, {"detail": detail})
            receipt = manager._verify_provider(staged, fail_at="", publish_provisional=False)
            self.assertEqual(receipt["status"], "verified")
            self.assertTrue(receipt["capability_fixture"]["javascript_execution_verified"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--release-cache", type=Path)
    args, rest = parser.parse_known_args()
    RELEASE_CACHE = args.release_cache.resolve() if args.release_cache else None
    unittest.main(argv=[sys.argv[0], *rest])
