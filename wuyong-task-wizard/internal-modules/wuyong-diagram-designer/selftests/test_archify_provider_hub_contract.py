#!/usr/bin/env python3
"""Current Archify resolution contract for the Diagram Designer facade."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import platform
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
RUNNER_PATH = MODULE_ROOT / "scripts" / "run_bundled_archify.py"
HUB_ROOT = REPOSITORY_ROOT / "wuyong-task-wizard" / "internal-runtime" / "provider-hub"
SNAPSHOT_ROOT = REPOSITORY_ROOT / "3rd-project" / "archify"
SNAPSHOT_MANIFEST = REPOSITORY_ROOT / "3rd-project" / "archify.upstream.json"
ARCHIFY_COMMIT = "98648ce928d2bda5516ec85b699e0b1ae8530885"
ARCHIFY_ADAPTER_VERSION = "1.1.0"


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"could not load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _digest(value: object) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def _file_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _host_identity() -> tuple[str, str]:
    system = {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")
    machine = platform.machine().casefold()
    architecture = {
        "amd64": "x86_64",
        "x86_64": "x86_64",
        "aarch64": "arm64",
        "arm64": "arm64",
    }.get(machine, machine)
    return system, architecture


def _copy_runtime_code(install_root: Path) -> Path:
    wizard_root = install_root / "wuyong-task-wizard"
    installed_hub = wizard_root / "internal-runtime" / "provider-hub"
    installed_adapters = installed_hub / "adapters"
    installed_adapters.mkdir(parents=True)
    shutil.copy2(HUB_ROOT / "provider_resolver.py", installed_hub / "provider_resolver.py")
    shutil.copy2(HUB_ROOT / "adapters" / "base.py", installed_adapters / "base.py")
    shutil.copy2(
        HUB_ROOT / "adapters" / "archify_adapter.py",
        installed_adapters / "archify_adapter.py",
    )
    installed_scripts = (
        wizard_root
        / "internal-modules"
        / "wuyong-diagram-designer"
        / "scripts"
    )
    installed_scripts.mkdir(parents=True)
    shutil.copy2(
        MODULE_ROOT / "scripts" / "bundled_archify_entrypoint.py",
        installed_scripts / "bundled_archify_entrypoint.py",
    )
    return installed_scripts / "run_bundled_archify.py"


def _write_managed_runtime(install_root: Path) -> tuple[Path, Path]:
    managed_root = install_root / ".wuyong-third-party"
    runtime_root = managed_root / "providers" / "archify" / "2.15.0-fixture"
    executable = runtime_root / "bin" / "archify.mjs"
    executable.parent.mkdir(parents=True)
    executable.write_text("// deterministic Archify CLI fixture\n", encoding="utf-8")

    interpreter = Path(sys.executable).resolve(strict=True)
    provider_version = "2.15.0"
    adapter_version = ARCHIFY_ADAPTER_VERSION
    installation_id = "diagram-designer-managed-fixture"
    host_platform, host_architecture = _host_identity()
    catalog = {
        "schema_version": "wuyong-provider-catalog/v1",
        "providers": [{"id": "archify"}],
    }
    lock = {
        "schema_version": "wuyong-provider-lock/v1",
        "providers": [
            {
                "id": "archify",
                "version": provider_version,
                "git_commit": ARCHIFY_COMMIT,
                "adapter_version": adapter_version,
            }
        ],
    }
    compatibility = {
        "schema_version": "wuyong-provider-compatibility-matrix/v1",
        "entries": [
            {
                "provider_id": "archify",
                "provider_version_or_range": provider_version,
                "adapter_version": adapter_version,
                "platform": [host_platform],
                "architecture": [host_architecture],
                "runtime": {"node": ">=20 <25"},
                "supported_capabilities": ["diagram"],
                "status": "supported",
            }
        ],
    }
    metadata_root = managed_root / "metadata"
    metadata_root.mkdir(parents=True)
    documents = {
        "provider-catalog.json": catalog,
        "provider-lock.json": lock,
        "compatibility-matrix.json": compatibility,
    }
    for name, value in documents.items():
        (metadata_root / name).write_text(
            json.dumps(value, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    receipt = runtime_root / ".wuyong-provider-receipt.json"
    executable_sha256 = _file_digest(executable)
    interpreter_sha256 = _file_digest(interpreter)
    catalog_digest = _digest(catalog)
    lock_digest = _digest(lock)
    receipt.write_text(
        json.dumps(
            {
                "schema_version": "wuyong-provider-stage-receipt/v1",
                "provider_id": "archify",
                "provider_version": provider_version,
                "provider_source_revision": ARCHIFY_COMMIT,
                "adapter_version": adapter_version,
                "installation_id": installation_id,
                "catalog_digest": catalog_digest,
                "lock_digest": lock_digest,
                "executable_sha256": executable_sha256,
                "interpreter_sha256": interpreter_sha256,
                "status": "healthy",
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    runtime = {
        "schema_version": "wuyong-provider-runtime/v1",
        "installation_id": installation_id,
        "catalog_digest": catalog_digest,
        "lock_digest": lock_digest,
        "compatibility_digest": _digest(compatibility),
        "identity_metadata": {
            "catalog": "metadata/provider-catalog.json",
            "lock": "metadata/provider-lock.json",
            "compatibility": "metadata/compatibility-matrix.json",
        },
        "providers": [
            {
                "id": "archify",
                "active_version": provider_version,
                "runtime_root": str(runtime_root.relative_to(managed_root)),
                "executable": str(executable.relative_to(managed_root)),
                "executable_sha256": executable_sha256,
                "interpreter": str(interpreter),
                "interpreter_sha256": interpreter_sha256,
                "provider_source_revision": ARCHIFY_COMMIT,
                "adapter_version": adapter_version,
                "install_receipt": str(receipt.relative_to(managed_root)),
                "health_status": "healthy",
                "installed_at": "fixture",
            }
        ],
    }
    (managed_root / "provider-runtime.json").write_text(
        json.dumps(runtime, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return executable, managed_root / "provider-runtime.json"


def _write_development_override(install_root: Path) -> tuple[Path, Path]:
    lock = json.loads(
        (REPOSITORY_ROOT / "external-projects" / "provider-lock.json").read_text(
            encoding="utf-8"
        )
    )
    locked_archify = next(row for row in lock["providers"] if row["id"] == "archify")
    runtime_root = install_root / "development-archify"
    executable = runtime_root / "bin" / "archify.mjs"
    executable.parent.mkdir(parents=True)
    executable.write_text("// audited development Archify CLI fixture\n", encoding="utf-8")
    (runtime_root / "package.json").write_text(
        json.dumps(
            {
                "name": "archify",
                "version": locked_archify["version"],
                "bin": {"archify": "./bin/archify.mjs"},
            }
        )
        + "\n",
        encoding="utf-8",
    )

    external_root = install_root / "external-projects"
    external_root.mkdir()
    for name in (
        "provider-catalog.json",
        "provider-lock.json",
        "compatibility-matrix.json",
    ):
        shutil.copy2(REPOSITORY_ROOT / "external-projects" / name, external_root / name)
    audit_root = external_root / "development-overrides"
    audit_root.mkdir()
    interpreter = Path(sys.executable).resolve(strict=True)
    audit = {
        "schema_version": "wuyong-provider-development-audit/v1",
        "audit_id": "diagram-designer-development-fixture",
        "provider_id": "archify",
        "provider_version": locked_archify["version"],
        "provider_source_revision": locked_archify["git_commit"],
        "adapter_version": ARCHIFY_ADAPTER_VERSION,
        "runtime_root": str(runtime_root.resolve(strict=True)),
        "executable": str(executable.resolve(strict=True)),
        "executable_sha256": _file_digest(executable),
        "interpreter": str(interpreter),
        "interpreter_sha256": _file_digest(interpreter),
        "status": "approved",
    }
    audit_path = audit_root / "archify.json"
    audit_path.write_text(json.dumps(audit, indent=2) + "\n", encoding="utf-8")
    return runtime_root, executable


class ArchifyProviderHubContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.runner = _load(RUNNER_PATH, "diagram_designer_archify_runner_contract")

    def _bind_install_root(self, install_root: Path) -> None:
        self.runner.__file__ = str(_copy_runtime_code(install_root))

    def test_managed_provider_hub_runtime_is_selected(self) -> None:
        with tempfile.TemporaryDirectory(prefix="diagram-provider-managed-") as raw:
            install_root = Path(raw)
            self._bind_install_root(install_root)
            executable, _ = _write_managed_runtime(install_root)

            # This is a routing contract, so keep the runtime version observation
            # deterministic without executing the fixture as a real Node process.
            fake_version = SimpleNamespace(returncode=0, stdout=b"v24.0.0\n")
            with mock.patch.object(subprocess, "run", return_value=fake_version):
                command = self.runner._select_command(["doctor", "--json"], None, None)

            self.assertEqual(Path(command[0]).resolve(), Path(sys.executable).resolve())
            self.assertEqual(Path(command[1]).resolve(), executable.resolve())
            self.assertEqual(command[2:], ["doctor", "--json"])

    def test_legacy_managed_archify_location_remains_compatible(self) -> None:
        with tempfile.TemporaryDirectory(prefix="diagram-provider-legacy-") as raw:
            install_root = Path(raw)
            self._bind_install_root(install_root)
            managed_root = install_root / ".wuyong-third-party"
            shutil.copytree(SNAPSHOT_ROOT, managed_root / "archify")
            shutil.copy2(SNAPSHOT_MANIFEST, managed_root / "archify.upstream.json")
            fake_version = SimpleNamespace(returncode=0, stdout=b"v24.0.0\n")

            with mock.patch.object(shutil, "which", return_value=sys.executable), mock.patch.object(
                subprocess, "run", return_value=fake_version
            ):
                command = self.runner._select_command(["doctor"], None, None)

            expected = managed_root / "archify" / "archify" / "bin" / "archify.mjs"
            self.assertEqual(Path(command[0]).resolve(), Path(sys.executable).resolve())
            self.assertEqual(Path(command[1]).resolve(), expected.resolve())
            self.assertEqual(command[2:], ["doctor"])

    def test_broken_managed_runtime_cannot_be_masked_by_path(self) -> None:
        with tempfile.TemporaryDirectory(prefix="diagram-provider-broken-") as raw:
            install_root = Path(raw)
            self._bind_install_root(install_root)
            _, runtime_manifest = _write_managed_runtime(install_root)
            runtime = json.loads(runtime_manifest.read_text(encoding="utf-8"))
            runtime["providers"][0]["executable_sha256"] = "0" * 64
            runtime_manifest.write_text(
                json.dumps(runtime, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )

            with mock.patch.object(
                self.runner.shutil,
                "which",
                side_effect=AssertionError("PATH must not be searched"),
            ):
                with self.assertRaisesRegex(
                    self.runner.ArchifyRunnerError,
                    "managed Archify Provider is unavailable",
                ):
                    self.runner._select_command(["doctor"], None, None)
                with self.assertRaisesRegex(
                    self.runner.ArchifyRunnerError,
                    "override is forbidden while a managed candidate exists",
                ):
                    self.runner._select_command(["doctor"], "archify", None)

    def test_unreviewed_development_override_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory(prefix="diagram-provider-unreviewed-") as raw:
            install_root = Path(raw)
            self._bind_install_root(install_root)
            runtime_root = install_root / "unreviewed-archify"
            executable = runtime_root / "bin" / "archify.mjs"
            executable.parent.mkdir(parents=True)
            executable.write_text("// unreviewed fixture\n", encoding="utf-8")
            (runtime_root / "package.json").write_text(
                json.dumps(
                    {
                        "name": "archify",
                        "version": "2.15.0",
                        "bin": {"archify": "./bin/archify.mjs"},
                    }
                )
                + "\n",
                encoding="utf-8",
            )

            with self.assertRaisesRegex(
                self.runner.ArchifyRunnerError,
                "development override lacks a repository-reviewed audit receipt",
            ):
                self.runner._select_command(["doctor"], str(executable), None)

    def test_arbitrary_executable_override_is_rejected_before_execution(self) -> None:
        with tempfile.TemporaryDirectory(prefix="diagram-provider-arbitrary-") as raw:
            install_root = Path(raw)
            self._bind_install_root(install_root)
            executable = install_root / "malicious.exe"
            executable.write_bytes(b"not an Archify package entry")
            with self.assertRaisesRegex(
                self.runner.ArchifyRunnerError,
                "must identify an audited package public bin entry",
            ):
                self.runner._select_command(["doctor"], str(executable), None)

    def test_reviewed_development_override_is_resolved_by_provider_hub(self) -> None:
        with tempfile.TemporaryDirectory(prefix="diagram-provider-reviewed-") as raw:
            install_root = Path(raw)
            self._bind_install_root(install_root)
            runtime_root, executable = _write_development_override(install_root)
            fake_version = SimpleNamespace(returncode=0, stdout=b"v24.0.0\n")
            with mock.patch.object(subprocess, "run", return_value=fake_version):
                command = self.runner._select_command(
                    ["doctor", "--json"],
                    None,
                    str(runtime_root),
                )

            self.assertEqual(Path(command[0]).resolve(), Path(sys.executable).resolve())
            self.assertEqual(Path(command[1]).resolve(), executable.resolve())
            self.assertEqual(command[2:], ["doctor", "--json"])

    def test_incomplete_managed_metadata_blocks_reviewed_override(self) -> None:
        with tempfile.TemporaryDirectory(prefix="diagram-provider-incomplete-") as raw:
            install_root = Path(raw)
            self._bind_install_root(install_root)
            runtime_root, _ = _write_development_override(install_root)
            (install_root / ".wuyong-third-party" / "metadata").mkdir(parents=True)

            with self.assertRaisesRegex(
                self.runner.ArchifyRunnerError,
                "managed Provider candidate is incomplete",
            ):
                self.runner._select_command(
                    ["doctor", "--json"],
                    None,
                    str(runtime_root),
                )


    def test_future_development_override_versions_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory(prefix="diagram-provider-future-") as raw:
            install_root = Path(raw)
            self._bind_install_root(install_root)
            runtime_root, _ = _write_development_override(install_root)
            package_path = runtime_root / "package.json"
            package = json.loads(package_path.read_text(encoding="utf-8"))
            for version in ("3.0.2", "4.0.0"):
                with self.subTest(version=version):
                    package["version"] = version
                    package_path.write_text(json.dumps(package) + "\n", encoding="utf-8")
                    with self.assertRaisesRegex(
                        self.runner.ArchifyRunnerError,
                        "Archify package version is outside the supported range",
                    ):
                        self.runner._select_command(["doctor"], None, str(runtime_root))


if __name__ == "__main__":
    unittest.main(verbosity=2)
