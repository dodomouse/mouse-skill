#!/usr/bin/env python3
"""Offline XERJ archive, platform selection and installation contract tests."""
from __future__ import annotations

import argparse
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tarfile
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import provider_manager as manager
import provider_manager_selftest as fixtures

RELEASE_CACHE: Path | None = None


class XerjInstallTests(unittest.TestCase):
    def setUp(self) -> None:
        self.catalog, self.lock, self.compatibility, specs = manager.load_contracts()
        self.spec = next(spec for spec in specs if spec.provider_id == "xerj")

    def test_default_install_includes_xerj_after_existing_providers(self) -> None:
        self.assertEqual(manager.PROVIDER_IDS, (*manager.LEGACY_PROVIDER_IDS, "xerj", "moli"))
        self.assertEqual(self.spec.catalog["runtime_kind"], "verified-native-binary")

    def test_each_host_selects_exact_locked_archive(self) -> None:
        for row in self.spec.lock["platform_artifacts"]:
            platform_name = {"windows": "win32", "macos": "darwin", "linux": "linux"}[row["platform"]]
            with self.subTest(platform=row["platform"], architecture=row["architecture"]), mock.patch.object(sys, "platform", platform_name), mock.patch.object(manager.platform, "machine", return_value=row["architecture"]):
                selected = manager._artifact_identity(self.spec)
                for field in row:
                    self.assertEqual(selected[field], row[field])
                self.assertEqual(self.spec.lock, next(item for item in self.lock["providers"] if item["id"] == "xerj"))

    def test_unsupported_host_does_not_fall_back_to_default_archive(self) -> None:
        with mock.patch.object(manager.platform, "machine", return_value="riscv64"):
            with self.assertRaisesRegex(manager.ProviderError, "no locked artifact"):
                manager._artifact_identity(self.spec)

    def test_upstream_check_reads_release_tag_without_changing_active_lock(self) -> None:
        before = manager.LOCK_PATH.read_bytes()
        requested: list[str] = []

        def response(request, **_kwargs):
            url = request.full_url
            requested.append(url)
            if "pypi.org" in url:
                payload = {"info": {"version": "0.0.0"}}
            elif "registry.npmjs.org" in url:
                payload = {"dist-tags": {"latest": "0.0.0"}}
            elif "xerj-org/xerj" in url:
                payload = {"tag_name": self.spec.lock["git_ref"]}
            elif "lexmount/moli" in url:
                payload = {"tag_name": next(row["git_ref"] for row in self.lock["providers"] if row["id"] == "moli")}
            else:
                payload = {"sha": "0" * 40}
            return io.BytesIO(json.dumps(payload).encode())

        with mock.patch.object(manager.urllib.request, "urlopen", side_effect=response):
            report = manager.lifecycle_action(manager.build_parser().parse_args(["check-upstream"]))
        xerj = next(row for row in report["providers"] if row["id"] == "xerj")
        self.assertIn("https://api.github.com/repos/xerj-org/xerj/releases/latest", requested)
        self.assertEqual(xerj["upstream_candidate"], self.spec.lock["git_ref"])
        self.assertFalse(xerj["candidate_changed"])
        self.assertTrue(report["active_lock_unchanged"])
        self.assertEqual(manager.LOCK_PATH.read_bytes(), before)

    def test_rejects_duplicate_platform_missing_host_and_foreign_url(self) -> None:
        mutations = (
            lambda rows: rows.__setitem__(1, copy.deepcopy(rows[0])),
            lambda rows: rows.pop(),
            lambda rows: rows[0].__setitem__("artifact_url_or_registry_identity", "https://example.com/xerj.tar.gz"),
            lambda rows: rows[0].__setitem__("executable_relative_path", "../../xerj"),
            lambda rows: rows[0].__setitem__("executable_sha256", ""),
        )
        for mutate in mutations:
            row = copy.deepcopy(self.spec.lock)
            mutate(row["platform_artifacts"])
            with self.assertRaises(manager.ProviderError):
                manager._validate_xerj_artifacts(row)

    def test_cache_uses_selected_platform_and_validates_bytes(self) -> None:
        locked = copy.deepcopy(self.spec.lock)
        selected = manager._artifact_identity(self.spec)
        data = b"current-host-locked-archive"
        for row in locked["platform_artifacts"]:
            if row["target"] == selected["target"]:
                row["artifact_sha256_or_registry_integrity"] = "sha256:" + hashlib.sha256(data).hexdigest()
                row["artifact_size_bytes"] = len(data)
        spec = manager.ProviderSpec("xerj", self.spec.catalog, locked, self.spec.compatibility)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            artifact = root / selected["artifact_filename"]
            artifact.write_bytes(data)
            self.assertEqual(manager._obtain_artifact(spec, root / "download", root), artifact.resolve())
            sources = manager._provider_cache._source_files(root, {"providers": [locked]})
            self.assertEqual(sources[0][0].resolve(), artifact.resolve())
            self.assertEqual(sources[0][1], "artifacts/" + selected["artifact_filename"])
            artifact.write_bytes(data + b"changed")
            with self.assertRaisesRegex(manager.ProviderError, "size mismatch"):
                manager._obtain_artifact(spec, root / "download", root)

    def test_controlled_cache_extends_its_proven_four_provider_generation(self) -> None:
        cache = manager._provider_cache
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            source = root / "source"
            source.mkdir()
            old_lock = {"providers": []}
            for provider_id in ("fixture-a", "fixture-b", "fixture-c", "fixture-d"):
                content = provider_id.encode()
                filename = provider_id + ".zip"
                (source / filename).write_bytes(content)
                old_lock["providers"].append({"id": provider_id, "artifact_filename": filename, "artifact_size_bytes": len(content), "artifact_sha256_or_registry_integrity": "sha256:" + hashlib.sha256(content).hexdigest()})
            controlled = root / "controlled"
            cache.prepare_from_flat(controlled, source, old_lock)
            previous = cache.load_and_verify(controlled, old_lock)
            old_objects = set(previous["owned_objects"])
            new_lock = copy.deepcopy(old_lock)
            data = b"new-xerj-release"
            (source / "xerj.zip").write_bytes(data)
            new_lock["providers"].append({"id": "xerj", "artifact_filename": "xerj.zip", "artifact_size_bytes": len(data), "artifact_sha256_or_registry_integrity": "sha256:" + hashlib.sha256(data).hexdigest()})
            result = cache.prepare_from_flat(controlled, source, new_lock)
            self.assertEqual(result["status"], "prepared")
            current = cache.load_and_verify(controlled, new_lock)
            self.assertEqual(len(current["references"]), 5)
            self.assertTrue(old_objects.issubset(current["owned_objects"]))
            self.assertEqual(current["cache_id"], previous["cache_id"])
            self.assertNotEqual(current["lock_digest"], previous["lock_digest"])

    def test_cache_inventory_migration_requires_its_prior_generation_proof(self) -> None:
        cache = manager._provider_cache
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            source = root / "source"
            source.mkdir()
            data = b"old-release"
            (source / "old.zip").write_bytes(data)
            old_lock = {"providers": [{"id": "fixture-old", "artifact_filename": "old.zip", "artifact_size_bytes": len(data), "artifact_sha256_or_registry_integrity": "sha256:" + hashlib.sha256(data).hexdigest()}]}
            controlled = root / "controlled"
            cache.prepare_from_flat(controlled, source, old_lock)
            new_lock = copy.deepcopy(old_lock)
            new_lock["providers"].append({"id": "xerj"})
            original_owner = cache._cache_owner(controlled, create=False)
            unproven_owner = {**original_owner, "manifest_generations": []}
            before = manager._tree_identity(controlled)
            with mock.patch.object(cache, "_cache_owner", return_value=unproven_owner):
                with self.assertRaisesRegex(cache.CacheError, "no proven prior generation"):
                    cache._load_verified_previous(controlled, new_lock, controlled / cache.MANIFEST_NAME)
            self.assertEqual(manager._tree_identity(controlled), before)

    def test_archive_installs_only_managed_binary_license_and_readme(self) -> None:
        selected = manager._artifact_identity(self.spec)
        binary_bytes = b"native-release-fixture"
        locked = copy.deepcopy(self.spec.lock)
        for row in locked["platform_artifacts"]:
            if row["target"] == selected["target"]:
                row["executable_sha256"] = hashlib.sha256(binary_bytes).hexdigest()
                row["executable_size_bytes"] = len(binary_bytes)
        spec = manager.ProviderSpec("xerj", self.spec.catalog, locked, self.spec.compatibility)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            artifact = root / "fixture.tar.gz"
            prefix = Path(selected["executable_relative_path"]).parent.as_posix()
            with tarfile.open(artifact, "w:gz") as archive:
                for name, data in ((selected["executable_relative_path"], binary_bytes), (prefix + "/LICENSE", b"Apache-2.0"), (prefix + "/README.md", b"upstream release")):
                    info = tarfile.TarInfo(name)
                    info.size = len(data)
                    archive.addfile(info, io.BytesIO(data))
            payload = root / "payload"
            executable, interpreter, detail = manager._archive_provider(spec, artifact, root, payload, Path(sys.executable), None)
            self.assertIsNone(interpreter)
            self.assertEqual(executable.read_bytes(), binary_bytes)
            self.assertEqual(detail["release_target"], selected["target"])
            self.assertEqual({path.relative_to(payload).as_posix() for path in payload.rglob("*") if path.is_file()}, {"bin/" + executable.name, "LICENSE", "README.md"})
            if os.name != "nt":
                self.assertTrue(os.access(executable, os.X_OK))

    def test_legacy_complete_generation_is_accepted_but_partial_is_not(self) -> None:
        for ids in (manager.PROVIDER_IDS, (*manager.LEGACY_PROVIDER_IDS, "xerj"), manager.LEGACY_PROVIDER_IDS):
            self.assertEqual(manager._generation_provider_ids({"providers": [{"id": item} for item in ids]}), ids)
        for ids in (("xerj",), manager.PROVIDER_IDS[:3], (*manager.PROVIDER_IDS, "xerj")):
            with self.assertRaises(manager.ProviderError):
                manager._generation_provider_ids({"providers": [{"id": item} for item in ids]})

    def test_previous_four_provider_contract_is_explicitly_scoped(self) -> None:
        catalog, lock, compatibility = copy.deepcopy((self.catalog, self.lock, self.compatibility))
        catalog["providers"] = [row for row in catalog["providers"] if row["id"] in manager.LEGACY_PROVIDER_IDS]
        lock["providers"] = [row for row in lock["providers"] if row["id"] in manager.LEGACY_PROVIDER_IDS]
        compatibility["entries"] = [row for row in compatibility["entries"] if row["provider_id"] in manager.LEGACY_PROVIDER_IDS]
        with self.assertRaisesRegex(manager.ProviderError, "required providers missing"):
            manager.validate_contracts(catalog, lock, compatibility)
        specs = manager.validate_contracts(catalog, lock, compatibility, required_provider_ids=manager.LEGACY_PROVIDER_IDS)
        self.assertEqual(tuple(spec.provider_id for spec in specs), manager.LEGACY_PROVIDER_IDS)

    def test_legacy_install_upgrades_and_retains_its_actual_provider_snapshot(self) -> None:
        for previous_ids in (manager.LEGACY_PROVIDER_IDS, (*manager.LEGACY_PROVIDER_IDS, "xerj")):
            with self.subTest(previous_ids=previous_ids):
                catalog, lock, compatibility = copy.deepcopy((self.catalog, self.lock, self.compatibility))
                catalog["providers"] = [row for row in catalog["providers"] if row["id"] in previous_ids]
                catalog["required_profiles"][manager.PROVIDER_GROUP] = list(previous_ids)
                lock["providers"] = [row for row in lock["providers"] if row["id"] in previous_ids]
                compatibility["entries"] = [row for row in compatibility["entries"] if row["provider_id"] in previous_ids]
                old_specs = manager.validate_contracts(catalog, lock, compatibility, required_provider_ids=previous_ids)
                with tempfile.TemporaryDirectory() as directory, fixtures.test_environment():
                    root = Path(directory).resolve()
                    prepared = root / "prepared"
                    fixtures.make_prepared(prepared)
                    target = root / "installed"
                    repository = root / "repository"
                    repository.mkdir()
                    for skill in manager._parse_public_skills():
                        shutil.copytree(ROOT / skill["path"], repository / skill["path"], ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", "_artifacts", ".DS_Store"))
                    for relative in ("scripts/migrate_visible_skills.py", "3rd-project/archify/archify/examples/web-app.architecture.json"):
                        destination = repository / relative
                        destination.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(ROOT / relative, destination)
                    shutil.copytree(ROOT / "external-projects/fixtures", repository / "external-projects/fixtures")
                    cli = repository / "wuyong-task-wizard/scripts/provider_cli.py"
                    current_cli = cli.read_text(encoding="utf-8")
                    cli.write_text(current_cli.replace(', \"moli\"):', '):') if 'xerj' in previous_ids else current_cli.replace(', \"xerj\", \"moli\"):', '):'), encoding="utf-8")
                    with mock.patch.object(manager, "ROOT", repository):
                        with mock.patch.object(manager, "PROVIDER_IDS", previous_ids):
                            original = manager.install(fixtures.install_args(target, prepared), contracts=(catalog, lock, compatibility, old_specs))
                        original_runtime = (target / manager.MANAGED_DIRECTORY / manager.RUNTIME_MANIFEST).read_bytes()
                        cli.write_text(current_cli, encoding="utf-8")
                        with self.assertRaises(manager.ProviderError) as failure:
                            manager.install(fixtures.install_args(target, prepared, fail_at="cross"))
                        self.assertEqual(json.loads(str(failure.exception))["status"], "rolled-back")
                        self.assertEqual((target / manager.MANAGED_DIRECTORY / manager.RUNTIME_MANIFEST).read_bytes(), original_runtime)
                        restored = manager._active_installation(target, manager._parse_public_skills())
                        self.assertEqual(restored["installation_id"], original["installation_id"])
                        self.assertEqual(tuple(row["id"] for row in restored["providers"]), previous_ids)
                        upgraded = manager.install(fixtures.install_args(target, prepared))
                        self.assertEqual(upgraded["status"], "success")
                        snapshot = manager._load_previous_snapshot(target / manager.MANAGED_DIRECTORY / manager.PREVIOUS_INSTALL, target, upgraded["installation_id"], manager._parse_public_skills())
                        self.assertEqual(snapshot["previous_installation_id"], original["installation_id"])
                        self.assertEqual(tuple(row["id"] for row in snapshot["providers"]), previous_ids)
                        before_unsupported_rollback = manager._tree_identity(target)
                        rollback_args = manager.build_parser().parse_args(["rollback", "--target-root", str(target)])
                        with self.assertRaisesRegex(manager.ProviderError, "unsupported_provider_set_migration"):
                            manager.historical_rollback(rollback_args)
                        self.assertEqual(manager._tree_identity(target), before_unsupported_rollback)

    def test_real_host_release_stage_and_native_cli_handshakes(self) -> None:
        if RELEASE_CACHE is None:
            self.skipTest("pass --release-cache to verify the actual downloaded host binary")
        with tempfile.TemporaryDirectory() as directory:
            staged = manager._stage_provider(self.spec, Path(directory).resolve(), prepared_root=None, offline_cache=RELEASE_CACHE, node=Path(sys.executable), fail_at="")
            self.assertIsNone(staged.interpreter)
            receipt = manager._verify_provider(staged, fail_at="")
            self.assertEqual(receipt["status"], "verified")
            self.assertEqual([row["action"] for row in receipt["verification"]], ["version", "smoke", "fixture-autoindex-cli-contract"])
            self.assertFalse(receipt["background_processes_started"])
            self.assertFalse(receipt["capability_fixture"]["search_execution_verified"])
            self.assertEqual(receipt["detail"]["payload_identity"], manager._provider_payload_identity(staged.payload_root))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--release-cache", type=Path)
    options, remaining = parser.parse_known_args()
    RELEASE_CACHE = options.release_cache.resolve() if options.release_cache else None
    unittest.main(argv=[sys.argv[0], *remaining])
