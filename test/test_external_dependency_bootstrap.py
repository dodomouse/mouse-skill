#!/usr/bin/env python3
"""Contracts for no-vendor external provider detection and missing-only install."""

from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "scripts" / "external_dependency_bootstrap.py"
MANIFEST_PATH = ROOT / "external-projects" / "wuyong-external-capabilities.json"


def load_module():
    spec = importlib.util.spec_from_file_location("external_dependency_bootstrap", MODULE_PATH)
    if spec is None or spec.loader is None:
        raise AssertionError(f"cannot import {MODULE_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


bootstrap = load_module()


class FakeRunner:
    def __init__(
        self,
        responses: dict[tuple[str, ...], list[tuple[int, str, str]]] | None = None,
        hooks: dict[tuple[str, ...], Any] | None = None,
    ):
        self.responses = {key: list(value) for key, value in (responses or {}).items()}
        self.hooks = dict(hooks or {})
        self.calls: list[dict[str, Any]] = []

    def run(self, argv, *, cwd=None, env=None, timeout=None):
        key = tuple(str(item) for item in argv)
        self.calls.append(
            {
                "argv": list(key),
                "cwd": str(cwd) if cwd else "",
                "env": dict(env or {}),
                "timeout": timeout,
            }
        )
        queue = self.responses.get(key, [])
        if not queue:
            return bootstrap.CommandResult(127, "", f"unexpected command: {key!r}")
        hook = self.hooks.get(key)
        if hook:
            hook()
        code, stdout, stderr = queue.pop(0)
        return bootstrap.CommandResult(code, stdout, stderr)


def ralph_private_command(plan, command, private_root: Path):
    """Project a fixed Ralph plan command into its private staged venv."""

    environment_root = str(Path(plan["environment_root"]))
    root_key = environment_root.casefold()
    projected = []
    for item in command:
        item_text = str(item)
        if item_text.startswith(bootstrap.LOCKED_WHEEL_TOKEN_PREFIX):
            item_text = str(
                Path(plan["wheel_directory"])
                / item_text[len(bootstrap.LOCKED_WHEEL_TOKEN_PREFIX) :]
            )
        item_key = item_text.casefold()
        if item_key == root_key or item_key.startswith(root_key + os.sep):
            suffix = item_text[len(environment_root) :].lstrip("\\/")
            item_text = str(private_root / Path(suffix)) if suffix else str(private_root)
        projected.append(item_text)
    return tuple(projected)




def pipx_payload(version: str | None) -> str:
    venvs: dict[str, Any] = {}
    if version:
        venvs["ralph-loop"] = {
            "metadata": {
                "main_package": {
                    "package": "ralph-loop",
                    "package_or_url": "ralph-loop",
                    "package_version": version,
                    "apps": ["ralph.exe"],
                    "app_paths": [{"__Path__": "C:/Users/test/pipx/venvs/ralph-loop/Scripts/ralph.exe"}],
                }
            }
        }
    return json.dumps({"pipx_spec_version": "0.1", "venvs": venvs})


class ExternalDependencyBootstrapTests(unittest.TestCase):
    def test_real_bootstrap_runner_success_terminates_lingering_descendants(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            marker = root / "descendant-survived-success.txt"
            child = (
                "import time; from pathlib import Path; "
                f"time.sleep(0.8); Path({str(marker)!r}).write_text('survived', encoding='utf-8')"
            )
            parent = (
                "import subprocess, sys; "
                f"subprocess.Popen([sys.executable, '-c', {child!r}], "
                "stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, "
                "stderr=subprocess.DEVNULL)"
            )
            result = bootstrap.SubprocessRunner().run(
                [sys.executable, "-c", parent], cwd=root, timeout=2.0
            )
            self.assertEqual(result.returncode, 0)
            time.sleep(1.0)
            self.assertFalse(
                marker.exists(),
                "bootstrap descendant survived after its successful leader returned",
            )

    def test_real_bootstrap_runner_preserves_nonzero_leader_result_while_cleaning_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            marker = root / "descendant-survived-failure.txt"
            child = (
                "import time; from pathlib import Path; "
                f"time.sleep(0.8); Path({str(marker)!r}).write_text('survived', encoding='utf-8')"
            )
            parent = (
                "import subprocess, sys; "
                f"subprocess.Popen([sys.executable, '-c', {child!r}], "
                "stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, "
                "stderr=subprocess.DEVNULL); raise SystemExit(7)"
            )
            result = bootstrap.SubprocessRunner().run(
                [sys.executable, "-c", parent], cwd=root, timeout=2.0
            )
            self.assertEqual(result.returncode, 7)
            time.sleep(1.0)
            self.assertFalse(
                marker.exists(),
                "bootstrap descendant survived after its failing leader returned",
            )

    def test_real_bootstrap_runner_timeout_terminates_the_entire_process_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            marker = root / "descendant-survived.txt"
            child = (
                "import time; from pathlib import Path; "
                f"time.sleep(0.8); Path({str(marker)!r}).write_text('survived', encoding='utf-8')"
            )
            parent = (
                "import subprocess, sys, time; "
                f"subprocess.Popen([sys.executable, '-c', {child!r}]); "
                "time.sleep(5)"
            )
            with self.assertRaises(subprocess.TimeoutExpired):
                bootstrap.SubprocessRunner().run(
                    [sys.executable, "-c", parent], cwd=root, timeout=0.2
                )
            time.sleep(1.0)
            self.assertFalse(marker.exists())

    @unittest.skipUnless(os.name == "nt", "fixed taskkill path is a Windows contract")
    def test_bootstrap_cancellation_uses_fixed_system_taskkill_without_path(self):
        process = mock.Mock(pid=43210)
        process.poll.side_effect = [None, 0]
        with mock.patch.object(bootstrap.subprocess, "run") as run:
            bootstrap._cancel_process_tree(process)
        argv = run.call_args.args[0]
        expected = (
            Path(os.environ.get("SYSTEMROOT") or os.environ["WINDIR"])
            / "System32"
            / "taskkill.exe"
        ).resolve(strict=True)
        self.assertEqual(Path(argv[0]).resolve(strict=True), expected)
        self.assertNotIn("PATH", run.call_args.kwargs["env"])

    def setUp(self):
        self.manifest = bootstrap.load_manifest(MANIFEST_PATH)


    def test_default_provider_set_matches_trusted_manifest_providers(self):
        self.assertEqual(
            bootstrap.DEFAULT_PROVIDER_IDS,
            ("cli-anything", "ralph-loop"),
        )
        self.assertEqual(
            tuple(item["id"] for item in self.manifest["providers"]),
            bootstrap.DEFAULT_PROVIDER_IDS,
        )

    def test_default_check_detects_only_manifest_providers(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager = bootstrap.ExternalDependencyManager(
                self.manifest,
                self.context(Path(tmp), FakeRunner()),
            )

            def detected(provider_id, *, offline=False):
                return {
                    "provider_id": provider_id,
                    "status": "present",
                    "identity_status": "verified",
                }

            with mock.patch.object(manager, "detect", side_effect=detected) as detect:
                report = manager.run(mode="check")

        self.assertEqual(report["status"], "ready")
        self.assertEqual(
            [call.args[0] for call in detect.call_args_list],
            ["cli-anything", "ralph-loop"],
        )

    def test_default_ensure_reports_missing_optional_without_installing_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager = bootstrap.ExternalDependencyManager(
                self.manifest,
                self.context(Path(tmp), FakeRunner()),
            )
            cli = manager._base_result("cli-anything")
            cli.update({"status": "present", "identity_status": "verified"})
            ralph = manager._base_result("ralph-loop")
            with mock.patch.object(
                manager,
                "detect",
                side_effect=[cli, ralph],
            ), mock.patch.object(manager, "_execute_plan") as execute:
                report = manager.run(mode="ensure")

        self.assertEqual(report["status"], "ready-with-optional-unavailable")
        self.assertEqual(report["exit_code"], 0)
        optional = report["providers"][1]
        self.assertEqual(optional["status"], "optional-unavailable")
        self.assertFalse(optional["required"])
        self.assertFalse(optional["install_attempted"])
        self.assertEqual(optional["reason"], "optional-provider-not-requested")
        execute.assert_not_called()

    def test_direct_ensure_uses_the_same_safe_optional_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manager = bootstrap.ExternalDependencyManager(
                self.manifest,
                self.context(root, FakeRunner()),
            )
            cli = manager._base_result("cli-anything")
            cli.update({"status": "present", "identity_status": "verified"})
            ralph = manager._base_result("ralph-loop")
            with mock.patch.object(
                manager,
                "detect",
                side_effect=[cli, ralph],
            ), mock.patch.object(manager, "_execute_plan") as execute:
                report = manager.ensure()
            lock_names = sorted(
                path.name
                for path in (
                    root
                    / "codex-home"
                    / bootstrap.INSTALL_LOCK_DIRECTORY
                ).glob("*")
            )

        self.assertEqual(report["status"], "ready-with-optional-unavailable")
        self.assertEqual(report["exit_code"], 0)
        self.assertEqual(lock_names, ["cli-anything.lock"])
        self.assertEqual(
            report["providers"][1]["status"],
            "optional-unavailable",
        )
        execute.assert_not_called()

    def test_default_ensure_reports_optional_present_without_runtime_smoke(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager = bootstrap.ExternalDependencyManager(
                self.manifest,
                self.context(Path(tmp), FakeRunner()),
            )
            cli = manager._base_result("cli-anything")
            cli.update({"status": "present", "identity_status": "verified"})
            ralph = manager._base_result("ralph-loop")
            ralph.update(
                {
                    "status": "present",
                    "identity_status": "verified",
                    "installed_version": "0.6.0",
                }
            )
            with mock.patch.object(
                manager,
                "detect",
                side_effect=[cli, ralph],
            ), mock.patch.object(
                manager,
                "_verify_existing_ralph_runtime",
                side_effect=AssertionError("optional runtime must not execute"),
            ):
                report = manager.run(mode="ensure")

        self.assertEqual(report["status"], "ready")
        self.assertEqual(report["exit_code"], 0)
        self.assertEqual(report["providers"][1]["status"], "optional-present")
        self.assertFalse(report["providers"][1]["install_attempted"])

    def test_default_optional_identity_conflict_still_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager = bootstrap.ExternalDependencyManager(
                self.manifest,
                self.context(Path(tmp), FakeRunner()),
            )
            cli = manager._base_result("cli-anything")
            cli.update({"status": "present", "identity_status": "verified"})
            ralph = manager._base_result("ralph-loop")
            ralph.update(
                {
                    "status": "identity-conflict",
                    "identity_status": "canonical-identity-mismatch",
                }
            )
            with mock.patch.object(
                manager,
                "detect",
                side_effect=[cli, ralph],
            ):
                report = manager.run(mode="ensure")

        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["exit_code"], 1)
        self.assertFalse(report["providers"][1]["install_attempted"])

    def test_default_check_softens_optional_query_unavailable(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager = bootstrap.ExternalDependencyManager(
                self.manifest,
                self.context(Path(tmp), FakeRunner()),
            )
            cli = manager._base_result("cli-anything")
            cli.update({"status": "present", "identity_status": "verified"})
            ralph = manager._base_result("ralph-loop")
            ralph.update(
                {
                    "status": "provider-query-failed",
                    "identity_status": "unverified-query-failure",
                }
            )
            with mock.patch.object(
                manager,
                "detect",
                side_effect=[cli, ralph],
            ):
                report = manager.run(mode="check")

        self.assertEqual(report["status"], "ready-with-optional-unavailable")
        self.assertEqual(report["exit_code"], 0)
        self.assertEqual(report["providers"][1]["status"], "optional-unavailable")

    def test_default_plan_does_not_plan_optional_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager = bootstrap.ExternalDependencyManager(
                self.manifest,
                self.context(Path(tmp), FakeRunner()),
            )
            cli = manager._base_result("cli-anything")
            cli.update({"status": "present", "identity_status": "verified"})
            ralph = manager._base_result("ralph-loop")
            with mock.patch.object(
                manager,
                "detect",
                side_effect=[cli, ralph],
            ), mock.patch.object(manager, "plan_install") as plan_install:
                report = manager.run(mode="plan")

        self.assertEqual(report["status"], "ready-with-optional-unavailable")
        self.assertEqual(report["exit_code"], 0)
        self.assertEqual(report["plans"], [])
        plan_install.assert_not_called()

    def test_default_optional_identity_and_policy_fail_check(self):
        for blocked_status in ("identity-conflict", "policy-blocked"):
            with self.subTest(status=blocked_status), tempfile.TemporaryDirectory() as tmp:
                manager = bootstrap.ExternalDependencyManager(
                    self.manifest,
                    self.context(Path(tmp), FakeRunner()),
                )
                cli = manager._base_result("cli-anything")
                cli.update({"status": "present", "identity_status": "verified"})
                ralph = manager._base_result("ralph-loop")
                ralph.update(
                    {
                        "status": blocked_status,
                        "identity_status": "canonical-identity-mismatch",
                    }
                )
                with mock.patch.object(
                    manager,
                    "detect",
                    side_effect=[cli, ralph],
                ):
                    report = manager.run(mode="check")

            self.assertEqual(report["status"], "blocked")
            self.assertEqual(report["exit_code"], 3)

    def test_explicit_optional_provider_remains_strict(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager = bootstrap.ExternalDependencyManager(
                self.manifest,
                self.context(Path(tmp), FakeRunner()),
            )
            missing = manager._base_result("ralph-loop")
            with mock.patch.object(
                manager,
                "detect",
                return_value=missing,
            ), mock.patch.object(
                manager,
                "plan_install",
                return_value={"commands": []},
            ), mock.patch.object(
                manager,
                "_execute_plan",
                return_value=(False, "synthetic unavailable provider"),
            ):
                report = manager.run(
                    mode="ensure",
                    provider_ids=["ralph-loop"],
                )

        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["exit_code"], 1)
        self.assertEqual(report["providers"][0]["status"], "install-failed")
        self.assertTrue(report["providers"][0]["install_attempted"])

    def test_optional_text_report_is_explicit(self):
        report = {
            "status": "ready-with-optional-unavailable",
            "providers": [
                {
                    "provider_id": "ralph-loop",
                    "status": "optional-unavailable",
                    "required": False,
                    "identity_status": "not-found",
                    "installed_version": "",
                    "reason": "optional-provider-not-requested",
                }
            ],
        }
        rendered = bootstrap.format_text_report(report)
        self.assertIn("required=false", rendered)
        self.assertIn("status=optional-unavailable", rendered)
        self.assertIn("reason=optional-provider-not-requested", rendered)


    def test_provider_install_lease_is_exclusive_and_releases(self):
        with tempfile.TemporaryDirectory() as tmp:
            codex_home = Path(tmp) / "codex-home"
            first = bootstrap._ProviderInstallLease(codex_home, "cli-anything", 1.0)
            first.acquire()
            try:
                with self.assertRaises(TimeoutError):
                    bootstrap._ProviderInstallLease(
                        codex_home, "cli-anything", 0.1
                    ).acquire()
            finally:
                first.release()
            second = bootstrap._ProviderInstallLease(codex_home, "cli-anything", 0.5)
            second.acquire()
            second.release()

    def test_owned_path_rollback_preserves_target_when_nonce_is_tampered(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manager = bootstrap.ExternalDependencyManager(
                self.manifest, self.context(root, FakeRunner())
            )
            parent = manager.context.codex_home / "skills"
            target = parent / "cli-anything"
            ownership = manager._claim_pending_path_install(
                "cli-anything", target=target, expected_parent=parent
            )
            marker = json.loads(ownership.marker.read_text(encoding="utf-8"))
            marker["transaction_nonce"] = "concurrent-owner"
            ownership.marker.write_text(json.dumps(marker), encoding="utf-8")
            (target / "owner-marker.txt").write_text("preserve", encoding="utf-8")

            rollback_status, rollback_error = manager._rollback_pending_install(
                "cli-anything"
            )
            owner_text = (target / "owner-marker.txt").read_text(encoding="utf-8")

        self.assertEqual(rollback_status, "ownership-unproven-preserved")
        self.assertIn("preserved", rollback_error)
        self.assertEqual(owner_text, "preserve")

    def test_failed_claim_revalidation_reports_preserved_nonempty_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp) / "codex-home" / "skills"
            target = parent / "cli-anything"
            with mock.patch.object(
                bootstrap, "_install_ownership_matches", return_value=False
            ):
                with self.assertRaisesRegex(ValueError, "ownership-unproven-preserved"):
                    bootstrap._claim_install_target(
                        "cli-anything", target=target, expected_parent=parent
                    )
            marker_exists = (target / bootstrap.INSTALL_TRANSACTION_MARKER).is_file()

        self.assertTrue(marker_exists)

    def context(self, root: Path, runner: FakeRunner, **overrides):
        values = {
            "codex_home": root / "codex-home",
            "home": root / "home",
            "platform": "windows",
            "scope": "codex-home",
            "runner": runner,
            "executables": {
                "codex": "codex",
                "git": "git",
                "pipx": "pipx",
                "python": "python",
                "powershell": "powershell",
                "bash": "bash",
            },
        }
        values.update(overrides)
        return bootstrap.BootstrapContext(**values)

    @staticmethod
    def _write_cli_fixture(skill: Path) -> tuple[dict[str, str], dict[str, Any]]:
        skill.mkdir(parents=True)
        skill_text = "---\nname: cli-anything\ndescription: builder\n---\n"
        harness_text = "harness\n"
        (skill / "SKILL.md").write_text(skill_text, encoding="utf-8")
        (skill / "references").mkdir()
        (skill / "references" / "HARNESS.md").write_text(harness_text, encoding="utf-8")
        anchors = {
            "SKILL.md": hashlib.sha256(skill_text.encode("utf-8")).hexdigest(),
            "references/HARNESS.md": hashlib.sha256(harness_text.encode("utf-8")).hexdigest(),
        }
        live_files = {
            path: bootstrap._sha256_file(skill / path)
            for path in anchors
        }
        receipt = {
            "schema_version": "1.0",
            "provider_id": "cli-anything",
            "source": "https://github.com/HKUDS/CLI-Anything.git",
            "commit": "dc7392489222dbcc520817609290755d6dd8b0bb",
            "version": "0.4.0",
            "install_kind": "codex-skill",
            "root": str(skill.resolve()),
            "catalog_anchor_sha256": bootstrap._catalog_sha256(anchors),
            "live_files": live_files,
            "identity_status": "verified",
            "skill_sha256": live_files["SKILL.md"],
            "harness_sha256": live_files["references/HARNESS.md"],
            "upgrade_policy": "never",
            "overwrite_policy": "never",
        }
        return anchors, receipt

    def test_manifest_has_exact_canonical_providers_and_no_upgrade_policy(self):
        self.assertEqual(bootstrap.validate_manifest(self.manifest), [])
        providers = {item["id"]: item for item in self.manifest["providers"]}
        self.assertEqual(set(providers), {"cli-anything", "ralph-loop"})
        self.assertEqual(providers["cli-anything"]["source"]["git_ref"], "v0.4.0")
        self.assertEqual(
            providers["cli-anything"]["source"]["git_commit"],
            "dc7392489222dbcc520817609290755d6dd8b0bb",
        )
        self.assertEqual(providers["ralph-loop"]["canonical_identity"]["distribution"], "ralph-loop")
        self.assertEqual(
            providers["cli-anything"]["canonical_identity"]["sentinel_sha256"],
            bootstrap.TRUSTED_CLI_SENTINEL_SHA256,
        )
        self.assertTrue(providers["cli-anything"]["required"])
        self.assertFalse(providers["ralph-loop"]["required"])
        for provider in providers.values():
            self.assertEqual(provider["upgrade_policy"], "never")
            self.assertEqual(provider["overwrite_policy"], "never")

    def test_manifest_cannot_replace_audited_commits_version_or_wheel_hash(self):
        mutations = (
            ("cli-anything", "git_commit", "1" * 40),
            ("cli-anything", "git_ref", "v9.9.9"),
            ("ralph-loop", "version", "9.9.9"),
            ("ralph-loop", "wheel_sha256", "2" * 64),
        )
        for provider_id, field, value in mutations:
            with self.subTest(provider_id=provider_id, field=field):
                manifest = copy.deepcopy(self.manifest)
                provider_record = next(item for item in manifest["providers"] if item["id"] == provider_id)
                provider_record["source"][field] = value
                self.assertTrue(bootstrap.validate_manifest(manifest))

    def test_manifest_required_flags_are_trust_anchored(self):
        for provider_id in ("cli-anything", "ralph-loop"):
            with self.subTest(provider_id=provider_id):
                manifest = copy.deepcopy(self.manifest)
                provider_record = next(
                    item
                    for item in manifest["providers"]
                    if item["id"] == provider_id
                )
                provider_record["required"] = not provider_record["required"]
                self.assertTrue(bootstrap.validate_manifest(manifest))









    def test_cli_anything_requires_commit_bound_receipt_and_file_hashes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            skill = root / "codex-home" / "skills" / "cli-anything"
            anchors, receipt = self._write_cli_fixture(skill)
            manager = bootstrap.ExternalDependencyManager(self.manifest, self.context(root, FakeRunner()))
            unreceipted = manager.detect("cli-anything")
            self.assertEqual(unreceipted["status"], "identity-conflict")
            (skill / ".wuyong-provider.json").write_text(json.dumps(receipt), encoding="utf-8")
            with mock.patch.object(bootstrap, "TRUSTED_CLI_SENTINEL_SHA256", anchors):
                result = manager.detect("cli-anything")
            receipt_path = skill / ".wuyong-provider.json"
            expected_receipt_sha256 = bootstrap._sha256_file(receipt_path)
            (skill / "references" / "HARNESS.md").write_text("tampered", encoding="utf-8")
            with mock.patch.object(bootstrap, "TRUSTED_CLI_SENTINEL_SHA256", anchors):
                tampered = manager.detect("cli-anything")
        self.assertEqual(result["status"], "present")
        self.assertEqual(result["identity_status"], "verified")
        self.assertEqual(result["installed_version"], "0.4.0")
        self.assertEqual(result["provider_receipt_path"], str(receipt_path.resolve()))
        self.assertEqual(result["provider_receipt_sha256"], expected_receipt_sha256)
        self.assertEqual(result["provider_observation_receipt_path"], str(receipt_path.resolve()))
        self.assertEqual(result["provider_observation_receipt_sha256"], expected_receipt_sha256)
        self.assertEqual(unreceipted["provider_receipt_path"], "")
        self.assertEqual(unreceipted["provider_receipt_sha256"], "")
        self.assertEqual(tampered["status"], "identity-conflict")
        self.assertEqual(tampered["provider_receipt_path"], "")
        self.assertEqual(tampered["provider_receipt_sha256"], "")

    def test_ralph_pipx_distribution_is_present_without_upgrade_even_if_old(self):
        responses = {
            ("pipx", "list", "--json"): [(0, pipx_payload("0.4.0"), "")],
            ("C:/Users/test/pipx/venvs/ralph-loop/Scripts/ralph.exe", "--version"): [
                (0, "ralph 0.4.0\n", "")
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            runner = FakeRunner(responses)
            manager = bootstrap.ExternalDependencyManager(self.manifest, self.context(Path(tmp), runner))
            report = manager.ensure(
                ["ralph-loop"],
                install_optional=True,
            )
        result = report["providers"][0]
        self.assertEqual(result["status"], "present")
        self.assertEqual(result["installed_version"], "0.4.0")
        self.assertEqual(result["version_status"], "present-outdated")
        self.assertFalse(result["install_attempted"])
        self.assertEqual(len(runner.calls), 2)

    def test_unrelated_ralph_command_is_not_accepted_as_ralph_loop(self):
        responses = {("pipx", "list", "--json"): [(0, pipx_payload(None), "")]}
        with tempfile.TemporaryDirectory() as tmp:
            context = self.context(Path(tmp), FakeRunner(responses), command_paths={"ralph": "C:/npm/ralph.cmd"})
            manager = bootstrap.ExternalDependencyManager(self.manifest, context)
            result = manager.detect("ralph-loop")
        self.assertEqual(result["status"], "missing")
        self.assertEqual(result["identity_status"], "command-name-collision")
        self.assertIn("C:/npm/ralph.cmd", result["warnings"][0])

    def test_missing_provider_plans_only_fixed_non_shell_commands(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manager = bootstrap.ExternalDependencyManager(self.manifest, self.context(root, FakeRunner()))
            cli = manager.plan_install("cli-anything", staging_root=root / "stage")
            ralph = manager.plan_install("ralph-loop")
        self.assertEqual(cli["commands"][0][:6], ["git", "clone", "--depth", "1", "--branch", "v0.4.0"])
        download_commands = [command for command in ralph["commands"] if "download" in command]
        self.assertEqual(len(download_commands), len(bootstrap.TRUSTED_RALPH_WHEELS))
        self.assertTrue(all("--no-deps" in command for command in download_commands))
        self.assertTrue(any("venv" in command for command in ralph["commands"]))
        self.assertTrue(any("--no-index" in command for command in ralph["commands"]))
        self.assertEqual(ralph["expected_wheels"], list(bootstrap.TRUSTED_RALPH_WHEELS))
        for plan in (cli, ralph):
            self.assertTrue(all(isinstance(command, list) for command in plan["commands"]))
            self.assertFalse(plan["shell"])




    def test_cli_anything_self_signed_receipt_with_arbitrary_live_hashes_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            skill = root / "codex-home" / "skills" / "cli-anything"
            _, receipt = self._write_cli_fixture(skill)
            (skill / ".wuyong-provider.json").write_text(json.dumps(receipt), encoding="utf-8")
            manager = bootstrap.ExternalDependencyManager(self.manifest, self.context(root, FakeRunner()))
            detected = manager.detect("cli-anything")
        self.assertEqual(detected["status"], "identity-conflict")
        self.assertEqual(detected["identity_status"], "canonical-identity-mismatch")

    def test_any_cli_target_root_footprint_blocks_install(self):
        variants = {
            "empty": lambda root: root.mkdir(parents=True),
            "receipt-only": lambda root: (
                root.mkdir(parents=True),
                (root / ".wuyong-provider.json").write_text("{}", encoding="utf-8"),
            ),
            "partial": lambda root: (
                root.mkdir(parents=True),
                (root / "SKILL.md").write_text("partial", encoding="utf-8"),
            ),
        }
        for name, materialize in variants.items():
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                target = root / "codex-home" / "skills" / "cli-anything"
                materialize(target)
                runner = FakeRunner()
                manager = bootstrap.ExternalDependencyManager(self.manifest, self.context(root, runner))
                report = manager.ensure(["cli-anything"])
                self.assertEqual(report["providers"][0]["status"], "identity-conflict")
                self.assertFalse(report["providers"][0]["install_attempted"])
                self.assertEqual(runner.calls, [])


    def test_check_and_plan_never_execute_ralph_provider_code(self):
        list_command = ("pipx", "list", "--json")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runner = FakeRunner(
                {list_command: [(0, pipx_payload("0.6.0"), ""), (0, pipx_payload("0.6.0"), "")]}
            )
            manager = bootstrap.ExternalDependencyManager(self.manifest, self.context(root, runner))
            manager.run(mode="check", provider_ids=["ralph-loop"])
            manager.run(mode="plan", provider_ids=["ralph-loop"])
        self.assertEqual([call["argv"] for call in runner.calls], [list(list_command), list(list_command)])

    def test_check_and_plan_modes_have_no_install_side_effects(self):
        responses = {
            ("pipx", "list", "--json"): [(0, pipx_payload(None), ""), (0, pipx_payload(None), "")],
        }
        with tempfile.TemporaryDirectory() as tmp:
            runner = FakeRunner(responses)
            manager = bootstrap.ExternalDependencyManager(self.manifest, self.context(Path(tmp), runner))
            checked = manager.run(mode="check")
            planned = manager.run(mode="plan")
        self.assertEqual(checked["status"], "missing")
        self.assertEqual(planned["status"], "planned")
        forbidden = {"add", "install", "clone"}
        self.assertFalse(any(forbidden.intersection(call["argv"]) for call in runner.calls))



    def test_post_install_detect_failure_rolls_back_only_each_new_path_footprint(self):
        cases = ("cli-anything", "ralph-loop")
        for provider_id in cases:
            with self.subTest(provider_id=provider_id), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                manager = bootstrap.ExternalDependencyManager(
                    self.manifest, self.context(root, FakeRunner())
                )
                if provider_id == "cli-anything":
                    parent = manager.context.codex_home / "skills"
                    target = parent / "cli-anything"
                else:
                    target, _, _, _ = bootstrap._ralph_environment_paths(
                        manager.context.codex_home, manager.context.platform
                    )
                    parent = manager.context.codex_home / "external-providers" / "ralph-loop"
                parent.mkdir(parents=True, exist_ok=True)
                neighbor = parent / "preexisting-neighbor.txt"
                neighbor.write_text("preserve", encoding="utf-8")

                missing = manager._base_result(provider_id)
                invalid = manager._base_result(provider_id)
                invalid.update(
                    {
                        "status": "identity-conflict",
                        "identity_status": "canonical-identity-mismatch",
                    }
                )

                def install_new_footprint(_provider_id, _plan):
                    prepared = (
                        manager.transaction_root
                        / "legacy-stage"
                        / provider_id
                        / "prepared-install"
                    )
                    prepared.mkdir()
                    (prepared / "new-install.txt").write_text("new", encoding="utf-8")
                    manager._claim_pending_path_install(
                        provider_id,
                        target=target,
                        expected_parent=parent,
                        prepared_source=prepared,
                    )
                    return True, ""

                plan_payload = {"commands": []}
                with mock.patch.object(manager, "detect", side_effect=[missing, invalid]), mock.patch.object(
                    manager, "plan_install", return_value=plan_payload
                ), mock.patch.object(manager, "_execute_plan", side_effect=install_new_footprint):
                    report = manager.ensure(
                        [provider_id],
                        install_optional=True,
                    )

                result = report["providers"][0]
                self.assertEqual(result["status"], "post-install-verification-failed")
                self.assertEqual(result["rollback_status"], "completed")
                self.assertEqual(report["transaction_cleanup"]["status"], "completed")
                self.assertFalse(os.path.lexists(target))
                self.assertFalse(os.path.lexists(manager.transaction_root))
                self.assertEqual(neighbor.read_text(encoding="utf-8"), "preserve")





    def test_plan_mode_fails_closed_for_identity_conflict(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            skill = root / "codex-home" / "skills" / "cli-anything"
            skill.mkdir(parents=True)
            (skill / "SKILL.md").write_text("---\nname: wrong\n---\n", encoding="utf-8")
            (skill / "references").mkdir()
            (skill / "references" / "HARNESS.md").write_text("fixture", encoding="utf-8")
            manager = bootstrap.ExternalDependencyManager(
                self.manifest, self.context(root, FakeRunner())
            )
            report = manager.run(mode="plan", provider_ids=["cli-anything"])
        self.assertEqual(report["status"], "blocked")
        self.assertNotEqual(report["exit_code"], 0)
        self.assertEqual(report["plans"], [])

    def test_cli_failed_installer_removes_only_new_partial_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runner = FakeRunner()
            manager = bootstrap.ExternalDependencyManager(self.manifest, self.context(root, runner))
            plan = manager.plan_install("cli-anything", staging_root=root / "stage")
            target = root / "codex-home" / "skills" / "cli-anything"
            installer = Path(plan["commands"][1][-1])
            installer_bytes = b"fixture installer"

            def leave_partial_private_target():
                private_target = (
                    Path(runner.calls[-1]["env"]["CODEX_HOME"])
                    / "skills"
                    / "cli-anything"
                )
                private_target.mkdir(parents=True)
                (private_target / "partial.txt").write_text("partial", encoding="utf-8")

            def materialize_checkout():
                installer.parent.mkdir(parents=True)
                installer.write_bytes(installer_bytes)

            runner.responses[tuple(plan["commands"][0])] = [(0, "cloned", "")]
            runner.hooks[tuple(plan["commands"][0])] = materialize_checkout
            runner.responses[("git", "-C", plan["checkout"], "rev-parse", "HEAD")] = [
                (0, bootstrap.TRUSTED_CLI_COMMIT + "\n", ""),
                (0, bootstrap.TRUSTED_CLI_COMMIT + "\n", ""),
            ]
            runner.responses[
                ("git", "-C", plan["checkout"], "status", "--porcelain", "--untracked-files=all")
            ] = [(0, "", ""), (0, "", "")]
            runner.responses[tuple(plan["commands"][1])] = [(1, "", "installer failed")]
            runner.hooks[tuple(plan["commands"][1])] = leave_partial_private_target
            anchors = {
                "codex-skill/scripts/install.ps1": hashlib.sha256(installer_bytes).hexdigest(),
                "codex-skill/scripts/install.sh": "0" * 64,
            }
            with mock.patch.object(bootstrap, "TRUSTED_CLI_INSTALLER_SHA256", anchors):
                ok, error = manager._execute_plan("cli-anything", plan)
            target_exists_after = os.path.lexists(target)
        self.assertFalse(ok)
        self.assertIn("installer failed", error)
        self.assertFalse(target_exists_after)

    def test_cli_failed_installer_never_deletes_concurrent_owner_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runner = FakeRunner()
            manager = bootstrap.ExternalDependencyManager(self.manifest, self.context(root, runner))
            plan = manager.plan_install("cli-anything", staging_root=root / "stage")
            target = root / "codex-home" / "skills" / "cli-anything"
            installer = Path(plan["commands"][1][-1])
            installer_bytes = b"fixture installer"
            owner_created = threading.Event()

            def materialize_checkout():
                installer.parent.mkdir(parents=True)
                installer.write_bytes(installer_bytes)

            def concurrent_owner():
                target.mkdir(parents=True)
                (target / "owner-marker.txt").write_text(
                    "concurrent-owner", encoding="utf-8"
                )
                owner_created.set()

            def race_during_installer():
                owner = threading.Thread(target=concurrent_owner)
                owner.start()
                self.assertTrue(owner_created.wait(2.0))
                owner.join(timeout=2.0)

            runner.responses[tuple(plan["commands"][0])] = [(0, "cloned", "")]
            runner.hooks[tuple(plan["commands"][0])] = materialize_checkout
            runner.responses[("git", "-C", plan["checkout"], "rev-parse", "HEAD")] = [
                (0, bootstrap.TRUSTED_CLI_COMMIT + "\n", ""),
                (0, bootstrap.TRUSTED_CLI_COMMIT + "\n", ""),
            ]
            runner.responses[
                ("git", "-C", plan["checkout"], "status", "--porcelain", "--untracked-files=all")
            ] = [(0, "", ""), (0, "", "")]
            runner.responses[tuple(plan["commands"][1])] = [(1, "", "installer failed")]
            runner.hooks[tuple(plan["commands"][1])] = race_during_installer
            anchors = {
                "codex-skill/scripts/install.ps1": hashlib.sha256(installer_bytes).hexdigest(),
                "codex-skill/scripts/install.sh": "0" * 64,
            }
            with mock.patch.object(bootstrap, "TRUSTED_CLI_INSTALLER_SHA256", anchors):
                ok, error = manager._execute_plan("cli-anything", plan)

            marker = target / "owner-marker.txt"
            marker_text = marker.read_text(encoding="utf-8") if marker.is_file() else ""

        self.assertFalse(ok)
        self.assertIn("installer failed", error)
        self.assertEqual(marker_text, "concurrent-owner")

    def test_cli_private_stage_publishes_and_finalizes_owned_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runner = FakeRunner()
            manager = bootstrap.ExternalDependencyManager(self.manifest, self.context(root, runner))
            plan = manager.plan_install("cli-anything", staging_root=root / "stage")
            installer = Path(plan["commands"][1][-1])
            installer_bytes = b"fixture installer"
            skill_text = "---\nname: cli-anything\ndescription: builder\n---\n"
            harness_text = "harness\n"
            sentinel_anchors = {
                "SKILL.md": hashlib.sha256(skill_text.encode("utf-8")).hexdigest(),
                "references/HARNESS.md": hashlib.sha256(
                    harness_text.encode("utf-8")
                ).hexdigest(),
            }

            def materialize_checkout():
                installer.parent.mkdir(parents=True)
                installer.write_bytes(installer_bytes)

            def materialize_private_skill():
                private_root = (
                    Path(runner.calls[-1]["env"]["CODEX_HOME"])
                    / "skills"
                    / "cli-anything"
                )
                (private_root / "references").mkdir(parents=True)
                (private_root / "SKILL.md").write_text(skill_text, encoding="utf-8")
                (private_root / "references" / "HARNESS.md").write_text(
                    harness_text, encoding="utf-8"
                )

            runner.responses[tuple(plan["commands"][0])] = [(0, "cloned", "")]
            runner.hooks[tuple(plan["commands"][0])] = materialize_checkout
            runner.responses[("git", "-C", plan["checkout"], "rev-parse", "HEAD")] = [
                (0, bootstrap.TRUSTED_CLI_COMMIT + "\n", ""),
                (0, bootstrap.TRUSTED_CLI_COMMIT + "\n", ""),
            ]
            runner.responses[
                ("git", "-C", plan["checkout"], "status", "--porcelain", "--untracked-files=all")
            ] = [(0, "", ""), (0, "", "")]
            runner.responses[tuple(plan["commands"][1])] = [(0, "installed", "")]
            runner.hooks[tuple(plan["commands"][1])] = materialize_private_skill
            installer_anchors = {
                "codex-skill/scripts/install.ps1": hashlib.sha256(installer_bytes).hexdigest(),
                "codex-skill/scripts/install.sh": "0" * 64,
            }
            with mock.patch.object(
                bootstrap, "TRUSTED_CLI_INSTALLER_SHA256", installer_anchors
            ), mock.patch.object(
                bootstrap, "TRUSTED_CLI_SENTINEL_SHA256", sentinel_anchors
            ):
                ok, error = manager._execute_plan("cli-anything", plan)
                target = manager.context.codex_home / "skills" / "cli-anything"
                marker_before = (target / bootstrap.INSTALL_TRANSACTION_MARKER).is_file()
                detected = manager.detect("cli-anything")
                finalized, finalization_error = manager._finalize_pending_install(
                    "cli-anything"
                )
                marker_after = (target / bootstrap.INSTALL_TRANSACTION_MARKER).exists()

        self.assertTrue(ok, error)
        self.assertTrue(marker_before)
        self.assertEqual(detected["status"], "present")
        self.assertTrue(finalized, finalization_error)
        self.assertFalse(marker_after)

    def test_cli_preexisting_target_is_never_deleted_by_failed_execute_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runner = FakeRunner()
            manager = bootstrap.ExternalDependencyManager(self.manifest, self.context(root, runner))
            plan = manager.plan_install("cli-anything", staging_root=root / "stage")
            target = root / "codex-home" / "skills" / "cli-anything"
            target.mkdir(parents=True)
            marker = target / "owner-marker.txt"
            marker.write_text("preserve", encoding="utf-8")
            ok, error = manager._execute_plan("cli-anything", plan)
            marker_text = marker.read_text(encoding="utf-8")
            calls = list(runner.calls)
        self.assertFalse(ok)
        self.assertIn("already exists", error)
        self.assertEqual(marker_text, "preserve")
        self.assertEqual(calls, [])

    def test_cli_unclean_checkout_stops_before_third_party_installer(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runner = FakeRunner()
            manager = bootstrap.ExternalDependencyManager(self.manifest, self.context(root, runner))
            plan = manager.plan_install("cli-anything", staging_root=root / "stage")
            installer = Path(plan["commands"][1][-1])

            def materialize_checkout():
                installer.parent.mkdir(parents=True)
                installer.write_bytes(b"fixture installer")

            runner.responses[tuple(plan["commands"][0])] = [(0, "cloned", "")]
            runner.hooks[tuple(plan["commands"][0])] = materialize_checkout
            runner.responses[("git", "-C", plan["checkout"], "rev-parse", "HEAD")] = [
                (0, bootstrap.TRUSTED_CLI_COMMIT + "\n", "")
            ]
            runner.responses[
                ("git", "-C", plan["checkout"], "status", "--porcelain", "--untracked-files=all")
            ] = [(0, "codex-skill/scripts/install.ps1\n", "")]
            ok, error = manager._execute_plan("cli-anything", plan)
        self.assertFalse(ok)
        self.assertIn("clean", error.lower())
        self.assertFalse(any(call["argv"] == plan["commands"][1] for call in runner.calls))

    def test_cli_tampered_installer_stops_before_execution(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runner = FakeRunner()
            manager = bootstrap.ExternalDependencyManager(self.manifest, self.context(root, runner))
            plan = manager.plan_install("cli-anything", staging_root=root / "stage")
            installer = Path(plan["commands"][1][-1])

            def materialize_checkout():
                installer.parent.mkdir(parents=True)
                installer.write_bytes(b"tampered installer")

            runner.responses[tuple(plan["commands"][0])] = [(0, "cloned", "")]
            runner.hooks[tuple(plan["commands"][0])] = materialize_checkout
            runner.responses[("git", "-C", plan["checkout"], "rev-parse", "HEAD")] = [
                (0, bootstrap.TRUSTED_CLI_COMMIT + "\n", "")
            ]
            runner.responses[
                ("git", "-C", plan["checkout"], "status", "--porcelain", "--untracked-files=all")
            ] = [(0, "", "")]
            ok, error = manager._execute_plan("cli-anything", plan)
        self.assertFalse(ok)
        self.assertIn("installer", error.lower())
        self.assertIn("sha256", error.lower())
        self.assertFalse(any(call["argv"] == plan["commands"][1] for call in runner.calls))

    @unittest.skipUnless(os.name == "nt", "Win32 installer pin coverage requires Windows")
    def test_cli_installer_swap_is_blocked_before_runner_executes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runner = FakeRunner()
            manager = bootstrap.ExternalDependencyManager(self.manifest, self.context(root, runner))
            plan = manager.plan_install("cli-anything", staging_root=root / "stage")
            installer = Path(plan["commands"][1][-1])
            replacement = root / "replacement-installer.ps1"
            installer_bytes = b"fixture installer"
            replacement.write_bytes(b"replacement")
            observed = {"swap_blocked": False}

            def materialize_checkout():
                installer.parent.mkdir(parents=True)
                installer.write_bytes(installer_bytes)

            def attempt_swap():
                try:
                    os.replace(replacement, installer)
                except OSError:
                    observed["swap_blocked"] = True

            runner.responses[tuple(plan["commands"][0])] = [(0, "cloned", "")]
            runner.hooks[tuple(plan["commands"][0])] = materialize_checkout
            runner.responses[("git", "-C", plan["checkout"], "rev-parse", "HEAD")] = [
                (0, bootstrap.TRUSTED_CLI_COMMIT + "\n", ""),
                (0, bootstrap.TRUSTED_CLI_COMMIT + "\n", ""),
            ]
            runner.responses[
                ("git", "-C", plan["checkout"], "status", "--porcelain", "--untracked-files=all")
            ] = [(0, "", ""), (0, "", "")]
            runner.responses[tuple(plan["commands"][1])] = [(1, "", "bounded failure")]
            runner.hooks[tuple(plan["commands"][1])] = attempt_swap
            anchors = {
                "codex-skill/scripts/install.ps1": hashlib.sha256(installer_bytes).hexdigest(),
                "codex-skill/scripts/install.sh": "0" * 64,
            }
            with mock.patch.object(bootstrap, "TRUSTED_CLI_INSTALLER_SHA256", anchors):
                ok, error = manager._execute_plan("cli-anything", plan)
            installer_after = installer.read_bytes()
        self.assertFalse(ok)
        self.assertIn("bounded failure", error)
        self.assertTrue(observed["swap_blocked"])
        self.assertEqual(installer_after, installer_bytes)


    def test_ralph_wheel_hash_mismatch_stops_before_install(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runner = FakeRunner()
            manager = bootstrap.ExternalDependencyManager(self.manifest, self.context(root, runner))
            plan = manager.plan_install("ralph-loop", staging_root=root / "stage")
            wheel_dir = Path(plan["wheel_directory"])
            wheel_dir.mkdir(parents=True)
            first_wheel = bootstrap.TRUSTED_RALPH_WHEELS[0]
            (wheel_dir / first_wheel["filename"]).write_bytes(b"tampered")
            runner.responses[tuple(plan["commands"][0])] = [(0, "downloaded", "")]
            ok, error = manager._execute_plan("ralph-loop", plan)
        self.assertFalse(ok)
        self.assertIn("SHA256", error)
        self.assertEqual(len(runner.calls), 1)

    def test_ralph_failed_environment_creation_removes_only_new_partial_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runner = FakeRunner()
            manager = bootstrap.ExternalDependencyManager(self.manifest, self.context(root, runner))
            final_root, _, _, _ = bootstrap._ralph_environment_paths(
                manager.context.codex_home, manager.context.platform
            )
            final_root.parent.mkdir(parents=True)
            neighbor = final_root.parent / "preexisting-neighbor.txt"
            neighbor.write_text("preserve", encoding="utf-8")
            wheel_bytes = b"audited fixture wheel"
            wheel = {
                "distribution": "fixture-dependency",
                "version": "1.0.0",
                "filename": "fixture_dependency-1.0.0-py3-none-any.whl",
                "sha256": hashlib.sha256(wheel_bytes).hexdigest(),
            }
            with mock.patch.object(bootstrap, "TRUSTED_RALPH_WHEELS", (wheel,)):
                private_nonce = "1" * 32
                observed = {}

                def configure_plan(provider_id, *, staging_root=None):
                    plan = manager.adapter.plan_install(provider_id, staging_root=staging_root)
                    wheel_path = Path(plan["wheel_directory"]) / wheel["filename"]
                    private_root = Path(plan["staging_root"]) / f".wuyong-ralph-install-{private_nonce}"
                    create_environment = ralph_private_command(
                        plan,
                        plan["commands"][plan["download_command_count"]],
                        private_root,
                    )

                    def materialize_wheel():
                        wheel_path.parent.mkdir(parents=True)
                        wheel_path.write_bytes(wheel_bytes)

                    def leave_partial_environment():
                        private_root.mkdir()
                        (private_root / "partial.txt").write_text("partial", encoding="utf-8")

                    download = tuple(plan["commands"][0])
                    runner.responses[download] = [(0, "downloaded", "")]
                    runner.hooks[download] = materialize_wheel
                    runner.responses[create_environment] = [(1, "", "venv creation failed")]
                    runner.hooks[create_environment] = leave_partial_environment
                    observed.update(
                        {
                            "final_root": Path(plan["environment_root"]),
                            "private_root": private_root,
                        }
                    )
                    return plan

                missing = manager._base_result("ralph-loop")
                with mock.patch.object(manager, "detect", return_value=missing), mock.patch.object(
                    manager, "plan_install", side_effect=configure_plan
                ), mock.patch.object(
                    bootstrap.uuid,
                    "uuid4",
                    return_value=mock.Mock(hex=private_nonce),
                ):
                    report = manager.ensure(["ralph-loop"], install_optional=True)

                result = report["providers"][0]
                self.assertEqual(result["status"], "install-failed")
                self.assertIn("venv creation failed", result["error"])
                self.assertEqual(report["transaction_cleanup"]["status"], "completed")
                self.assertFalse(os.path.lexists(observed["final_root"]))
                self.assertFalse(os.path.lexists(observed["private_root"]))
                self.assertFalse(os.path.lexists(manager.transaction_root))
                self.assertEqual(neighbor.read_text(encoding="utf-8"), "preserve")

    def test_ralph_environment_creation_timeout_removes_only_new_partial_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runner = FakeRunner()
            manager = bootstrap.ExternalDependencyManager(self.manifest, self.context(root, runner))
            final_root, _, _, _ = bootstrap._ralph_environment_paths(
                manager.context.codex_home, manager.context.platform
            )
            final_root.parent.mkdir(parents=True)
            neighbor = final_root.parent / "preexisting-neighbor.txt"
            neighbor.write_text("preserve", encoding="utf-8")
            wheel_bytes = b"audited timeout fixture wheel"
            wheel = {
                "distribution": "fixture-dependency",
                "version": "1.0.0",
                "filename": "fixture_dependency-1.0.0-py3-none-any.whl",
                "sha256": hashlib.sha256(wheel_bytes).hexdigest(),
            }
            with mock.patch.object(bootstrap, "TRUSTED_RALPH_WHEELS", (wheel,)):
                private_nonce = "2" * 32
                observed = {}

                def configure_plan(provider_id, *, staging_root=None):
                    plan = manager.adapter.plan_install(provider_id, staging_root=staging_root)
                    wheel_path = Path(plan["wheel_directory"]) / wheel["filename"]
                    private_root = Path(plan["staging_root"]) / f".wuyong-ralph-install-{private_nonce}"
                    create_environment = ralph_private_command(
                        plan,
                        plan["commands"][plan["download_command_count"]],
                        private_root,
                    )

                    def materialize_wheel():
                        wheel_path.parent.mkdir(parents=True)
                        wheel_path.write_bytes(wheel_bytes)

                    def timeout_after_partial_environment():
                        private_root.mkdir()
                        (private_root / "partial.txt").write_text("partial", encoding="utf-8")
                        raise subprocess.TimeoutExpired(create_environment, timeout=30)

                    download = tuple(plan["commands"][0])
                    runner.responses[download] = [(0, "downloaded", "")]
                    runner.hooks[download] = materialize_wheel
                    runner.responses[create_environment] = [(0, "", "")]
                    runner.hooks[create_environment] = timeout_after_partial_environment
                    observed.update(
                        {
                            "final_root": Path(plan["environment_root"]),
                            "private_root": private_root,
                        }
                    )
                    return plan

                missing = manager._base_result("ralph-loop")
                with mock.patch.object(manager, "detect", return_value=missing), mock.patch.object(
                    manager, "plan_install", side_effect=configure_plan
                ), mock.patch.object(
                    bootstrap.uuid,
                    "uuid4",
                    return_value=mock.Mock(hex=private_nonce),
                ):
                    report = manager.ensure(["ralph-loop"], install_optional=True)

                result = report["providers"][0]
                self.assertEqual(result["status"], "install-failed")
                self.assertIn("timed out", result["error"].lower())
                self.assertEqual(report["transaction_cleanup"]["status"], "completed")
                self.assertFalse(os.path.lexists(observed["final_root"]))
                self.assertFalse(os.path.lexists(observed["private_root"]))
                self.assertFalse(os.path.lexists(manager.transaction_root))
                self.assertEqual(neighbor.read_text(encoding="utf-8"), "preserve")


    def test_repo_scope_never_installs_external_dependencies(self):
        with tempfile.TemporaryDirectory() as tmp:
            runner = FakeRunner()
            manager = bootstrap.ExternalDependencyManager(
                self.manifest,
                self.context(Path(tmp), runner, scope="repo"),
            )
            report = manager.run(mode="ensure")
        self.assertEqual(report["status"], "skipped-repo-scope")
        self.assertEqual(runner.calls, [])

    def test_explicit_provider_ensure_is_blocked_in_repo_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            runner = FakeRunner()
            manager = bootstrap.ExternalDependencyManager(
                self.manifest,
                self.context(Path(tmp), runner, scope="repo"),
            )
            report = manager.run(
                mode="ensure",
                provider_ids=["ralph-loop"],
            )

        self.assertEqual(report["status"], "blocked")
        self.assertEqual(report["exit_code"], 3)
        self.assertEqual(
            [item["provider_id"] for item in report["providers"]],
            ["ralph-loop"],
        )
        self.assertEqual(report["providers"][0]["status"], "policy-blocked")
        self.assertFalse(report["providers"][0]["install_attempted"])
        self.assertEqual(runner.calls, [])

    def test_missing_pipx_uses_audited_isolated_environment_not_no_deps_user_install(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runner = FakeRunner()
            context = self.context(
                root,
                runner,
                executables={
                    "codex": None,
                    "git": "git",
                    "pipx": None,
                    "python": "python",
                    "powershell": "powershell",
                    "bash": "bash",
                },
                distribution_versions={},
                distribution_entry_points={},
            )
            manager = bootstrap.ExternalDependencyManager(self.manifest, context)
            plan = manager.plan_install("ralph-loop", staging_root=root / "ralph-stage")
            flattened = [item for command in plan["commands"] for item in command]
        self.assertNotIn("--user", flattened)
        self.assertIn("--no-index", flattened)
        self.assertIn("venv", flattened)

    def test_ralph_install_uses_sanitized_environment_and_writes_closure_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            context = self.context(root, FakeRunner())
            context.environment.update(
                {
                    "HTTPS_PROXY": "http://attacker.invalid",
                    "PIP_INDEX_URL": "https://attacker.invalid/simple",
                    "SSH_AUTH_SOCK": "secret-socket",
                    "AWS_PROFILE": "production",
                }
            )
            manager = bootstrap.ExternalDependencyManager(self.manifest, context)
            plan = manager.plan_install("ralph-loop", staging_root=root / "stage")
            wheel_dir = Path(plan["wheel_directory"])
            wheel_dir.mkdir(parents=True)
            for wheel in bootstrap.TRUSTED_RALPH_WHEELS:
                (wheel_dir / wheel["filename"]).write_bytes(wheel["filename"].encode("utf-8"))

            environment_root = Path(plan["environment_root"])
            private_nonce = "3" * 32
            private_root = Path(plan["staging_root"]) / f".wuyong-ralph-install-{private_nonce}"
            environment_python = private_root / Path(plan["environment_python"]).relative_to(
                environment_root
            )
            environment_executable = private_root / Path(plan["environment_executable"]).relative_to(
                environment_root
            )
            final_absent_before_claim = []

            def materialize_environment():
                final_absent_before_claim.append(not os.path.lexists(environment_root))
                environment_python.parent.mkdir(parents=True, exist_ok=True)
                environment_python.write_bytes(b"python-fixture")
                environment_executable.write_bytes(b"ralph-fixture")

            def observe_before_claim():
                final_absent_before_claim.append(not os.path.lexists(environment_root))

            responses: dict[tuple[str, ...], list[tuple[int, str, str]]] = {}
            for command in plan["commands"][: plan["download_command_count"]]:
                responses[tuple(command)] = [(0, "downloaded", "")]
            create_command = ralph_private_command(
                plan,
                plan["commands"][plan["download_command_count"]],
                private_root,
            )
            responses[create_command] = [(0, "created", "")]
            expanded_install = ralph_private_command(
                plan,
                plan["commands"][plan["download_command_count"] + 1],
                private_root,
            )
            responses[expanded_install] = [(0, "installed", "")]
            import_smoke = ralph_private_command(plan, plan["commands"][-2], private_root)
            version_smoke = ralph_private_command(plan, plan["commands"][-1], private_root)
            responses[import_smoke] = [(0, "0.6.0", "")]
            responses[version_smoke] = [(0, "ralph 0.6.0", "")]
            runner = FakeRunner(
                responses,
                hooks={
                    create_command: materialize_environment,
                    version_smoke: observe_before_claim,
                },
            )
            context.runner = runner

            expected_hashes = {
                wheel["filename"]: wheel["sha256"] for wheel in bootstrap.TRUSTED_RALPH_WHEELS
            }

            def audited_hash(path):
                return expected_hashes.get(Path(path).name, "e" * 64)

            with mock.patch.object(bootstrap, "_sha256_file", side_effect=audited_hash), mock.patch.object(
                bootstrap.uuid,
                "uuid4",
                return_value=mock.Mock(hex=private_nonce),
            ):
                ok, error = manager._execute_plan("ralph-loop", plan)
            receipt = json.loads(Path(plan["receipt_path"]).read_text(encoding="utf-8"))
            private_root_existed_after_claim = private_root.is_dir()
            rollback_status, rollback_error = manager._rollback_pending_install("ralph-loop")
            environment_exists_after_rollback = os.path.lexists(environment_root)

        self.assertTrue(ok, error)
        self.assertEqual(final_absent_before_claim, [True, True])
        self.assertTrue(private_root_existed_after_claim)
        self.assertEqual(receipt["provider_id"], "ralph-loop")
        self.assertEqual(receipt["environment_root"], str(environment_root))
        self.assertEqual(
            receipt["locked_wheel_closure_sha256"], bootstrap._locked_wheel_closure_sha256()
        )
        self.assertEqual(rollback_status, "completed", rollback_error)
        self.assertFalse(environment_exists_after_rollback)
        for call in runner.calls:
            environment = call["env"]
            self.assertNotIn("HTTPS_PROXY", environment)
            self.assertNotIn("PIP_INDEX_URL", environment)
            self.assertNotIn("SSH_AUTH_SOCK", environment)
            self.assertNotIn("AWS_PROFILE", environment)
            self.assertEqual(environment["PIP_CONFIG_FILE"], bootstrap.os.devnull)


if __name__ == "__main__":
    unittest.main()
