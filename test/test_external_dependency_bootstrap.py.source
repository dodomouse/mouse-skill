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


    def test_default_present_cli_does_not_execute_or_install_provider_code(self):
        for mode in ("check", "plan", "ensure"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as tmp:
                runner = FakeRunner()
                manager = bootstrap.ExternalDependencyManager(self.manifest, self.context(Path(tmp), runner))
                cli = manager._base_result("cli-anything")
                cli.update(status="present", identity_status="verified")
                with mock.patch.object(manager, "detect", return_value=cli) as detect, mock.patch.object(manager, "_execute_plan") as execute:
                    report = manager.run(mode=mode)
                self.assertEqual(report["status"], "ready")
                self.assertEqual([row["provider_id"] for row in report["providers"]], ["cli-anything"])
                self.assertEqual([call.args[0] for call in detect.call_args_list], ["cli-anything"])
                execute.assert_not_called()
                self.assertEqual(runner.calls, [])

    def test_retired_provider_rejected_before_side_effects(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runner = FakeRunner()
            manager = bootstrap.ExternalDependencyManager(self.manifest, self.context(root, runner))
            for mode in ("check", "plan", "ensure"):
                with self.subTest(mode=mode), self.assertRaises(ValueError):
                    manager.run(mode=mode, provider_ids=["unsupported-provider-fixture"])
            self.assertEqual(runner.calls, [])
            self.assertFalse((root / "codex-home").exists())

    def test_default_provider_set_matches_trusted_manifest_providers(self):
        self.assertEqual(
            bootstrap.DEFAULT_PROVIDER_IDS,
            ("cli-anything",),
        )
        self.assertEqual(
            tuple(item["id"] for item in self.manifest["providers"]),
            bootstrap.DEFAULT_PROVIDER_IDS,
        )

    def test_retired_selection_preserves_published_legacy_installation(self):
        canonical = bootstrap._provider_manager

        class Interrupted(BaseException):
            pass

        for pause in ("legacy-receipt-published", "legacy-marker-released", "lock-released"):
            with self.subTest(pause=pause), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp).resolve()
                manager = bootstrap.ExternalDependencyManager(self.manifest, self.context(root, FakeRunner()))
                # Model an older default selection without restoring a retired adapter.
                manager.providers["unsupported-provider-fixture"] = {"required": False}
                target = manager.context.codex_home / "skills" / "cli-anything"

                def detected(provider_id, *, offline=False):
                    result = manager._base_result(provider_id)
                    if provider_id == "cli-anything" and (target / "payload.txt").is_file():
                        result.update(status="present", identity_status="verified", installed_version="test-fixed")
                    return result

                def installed(provider_id, plan):
                    prepared = Path(plan["staging_root"]) / "prepared"
                    prepared.mkdir()
                    (prepared / "payload.txt").write_text("committed CLI payload", encoding="utf-8")
                    manager._claim_pending_path_install(
                        provider_id, target=target, expected_parent=target.parent, prepared_source=prepared
                    )
                    return True, ""

                def interrupt(state):
                    if state == pause:
                        raise Interrupted()

                with mock.patch.object(bootstrap, "DEFAULT_PROVIDER_IDS", ("cli-anything", "unsupported-provider-fixture")), \
                     mock.patch.object(manager, "detect", side_effect=detected), \
                     mock.patch.object(manager, "plan_install", side_effect=lambda provider_id, staging_root=None: {"staging_root": str(staging_root)}), \
                     mock.patch.object(manager, "_execute_plan", side_effect=installed), \
                     mock.patch.object(manager, "_test_pause", side_effect=interrupt), \
                     self.assertRaises(Interrupted):
                    manager.ensure()

                def snapshot():
                    return {p.relative_to(root).as_posix(): p.read_bytes() if p.is_file() else None
                            for p in root.rglob("*")}

                before = snapshot()
                self.assertEqual((target / "payload.txt").read_text(), "committed CLI payload")
                with mock.patch.object(canonical, "_inspect_process_start_identity", return_value=("missing", "")), \
                     self.assertRaisesRegex(canonical.ProviderError, "unsupported legacy Provider selection; transaction preserved"):
                    canonical._restore_interrupted_installation(
                        manager.target_root, catalog={}, lock={}, compatibility={}, specs=[], skills=[]
                    )
                self.assertEqual(snapshot(), before)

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
            ["cli-anything"],
        )


    def test_optional_text_report_is_explicit(self):
        report = {
            "status": "ready-with-optional-unavailable",
            "providers": [
                {
                    "provider_id": "optional-fixture",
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
        self.assertEqual(set(providers), {"cli-anything"})
        self.assertEqual(providers["cli-anything"]["source"]["git_ref"], "v0.4.0")
        self.assertEqual(
            providers["cli-anything"]["source"]["git_commit"],
            "dc7392489222dbcc520817609290755d6dd8b0bb",
        )
        self.assertEqual(
            providers["cli-anything"]["canonical_identity"]["sentinel_sha256"],
            bootstrap.TRUSTED_CLI_SENTINEL_SHA256,
        )
        self.assertTrue(providers["cli-anything"]["required"])
        for provider in providers.values():
            self.assertEqual(provider["upgrade_policy"], "never")
            self.assertEqual(provider["overwrite_policy"], "never")

    def test_manifest_cannot_replace_audited_commit_or_ref(self):
        mutations = (
            ("cli-anything", "git_commit", "1" * 40),
            ("cli-anything", "git_ref", "v9.9.9"),
        )
        for provider_id, field, value in mutations:
            with self.subTest(provider_id=provider_id, field=field):
                manifest = copy.deepcopy(self.manifest)
                provider_record = next(item for item in manifest["providers"] if item["id"] == provider_id)
                provider_record["source"][field] = value
                self.assertTrue(bootstrap.validate_manifest(manifest))

    def test_manifest_required_flags_are_trust_anchored(self):
        for provider_id in ("cli-anything",):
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


    def test_missing_provider_plans_only_fixed_non_shell_commands(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manager = bootstrap.ExternalDependencyManager(self.manifest, self.context(root, FakeRunner()))
            cli = manager.plan_install("cli-anything", staging_root=root / "stage")
        self.assertEqual(cli["commands"][0][:8], ["git", "-c", "core.longpaths=true", "clone", "--depth", "1", "--branch", "v0.4.0"])
        for plan in (cli,):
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


    def test_check_and_plan_modes_have_no_install_side_effects(self):
        responses = {}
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
        cases = ("cli-anything",)
        for provider_id in cases:
            with self.subTest(provider_id=provider_id), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                manager = bootstrap.ExternalDependencyManager(
                    self.manifest, self.context(root, FakeRunner())
                )
                if provider_id == "cli-anything":
                    parent = manager.context.codex_home / "skills"
                    target = parent / "cli-anything"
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

    def _local_cli_fixture(self, root, runner):
        manager = bootstrap.ExternalDependencyManager(self.manifest, self.context(root, runner))
        plan = manager.plan_install("cli-anything", staging_root=root / "stage")
        checkout = Path(plan["checkout"])
        payload = {source: ("fixture " + source + "\n").encode() for source in bootstrap._CLI_PAYLOAD_SOURCES.values()}
        payload["codex-skill/SKILL.md"] = b"---\nname: cli-anything\ndescription: fixture\n---\n"
        payload["cli-anything-plugin/HARNESS.md"] = b"fixture harness\n"
        installer_anchors = {name: hashlib.sha256(payload[name]).hexdigest() for name in bootstrap.TRUSTED_CLI_INSTALLER_SHA256}
        sentinel_anchors = {name: hashlib.sha256(payload[bootstrap._CLI_PAYLOAD_SOURCES[name]]).hexdigest() for name in bootstrap.TRUSTED_CLI_SENTINEL_SHA256}

        def create_checkout():
            for name, data in payload.items():
                path = checkout / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)

        runner.responses[tuple(plan["commands"][0])] = [(0, "cloned", "")]
        runner.hooks[tuple(plan["commands"][0])] = create_checkout
        prefix = ("git", "-c", "core.longpaths=true", "-C", plan["checkout"])
        runner.responses[(*prefix, "rev-parse", "HEAD")] = [(0, bootstrap.TRUSTED_CLI_COMMIT + "\n", "")] * 3
        status = (*prefix, "status", "--porcelain", "--untracked-files=all")
        runner.responses[status] = [(0, "", "")] * 3
        return manager, plan, payload, installer_anchors, sentinel_anchors, status

    def _assert_cli_git_only(self, runner):
        self.assertTrue(runner.calls)
        self.assertTrue(all(call["argv"][:3] == ["git", "-c", "core.longpaths=true"] for call in runner.calls))
        self.assertFalse(any("-File" in call["argv"] or call["argv"][0] in {"powershell", "bash"} for call in runner.calls))

    def test_cli_failed_installer_removes_only_new_partial_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, runner = Path(tmp), FakeRunner()
            manager, plan, payload, installers, sentinels, _status = self._local_cli_fixture(root, runner)
            target = manager.context.codex_home / "skills/cli-anything"
            def partial(checkout, destination):
                destination.mkdir(parents=True)
                (destination / "partial.txt").write_text("private partial", encoding="utf-8")
                raise OSError("local copy failed")
            with mock.patch.object(bootstrap, "TRUSTED_CLI_INSTALLER_SHA256", installers), mock.patch.object(bootstrap, "_copy_verified_cli_payload", side_effect=partial):
                ok, error = manager._execute_plan("cli-anything", plan)
            self.assertFalse(ok)
            self.assertIn("local copy failed", error)
            self.assertFalse(os.path.lexists(target))
            self.assertEqual(len(list((root / "stage").glob(".wuyong-cli-install-*/skills/cli-anything/partial.txt"))), 1)
            self._assert_cli_git_only(runner)

    def test_cli_failed_installer_never_deletes_concurrent_owner_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, runner = Path(tmp), FakeRunner()
            manager, plan, _payload, installers, _sentinels, _status = self._local_cli_fixture(root, runner)
            target = manager.context.codex_home / "skills/cli-anything"
            def concurrent_owner(checkout, destination):
                target.mkdir(parents=True)
                (target / "owner-marker.txt").write_text("concurrent-owner", encoding="utf-8")
                raise OSError("local copy failed")
            with mock.patch.object(bootstrap, "TRUSTED_CLI_INSTALLER_SHA256", installers), mock.patch.object(bootstrap, "_copy_verified_cli_payload", side_effect=concurrent_owner):
                ok, error = manager._execute_plan("cli-anything", plan)
            self.assertFalse(ok)
            self.assertIn("local copy failed", error)
            self.assertEqual((target / "owner-marker.txt").read_text(encoding="utf-8"), "concurrent-owner")
            self._assert_cli_git_only(runner)

    def test_cli_private_stage_publishes_and_finalizes_owned_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, runner = Path(tmp), FakeRunner()
            manager, plan, payload, installers, sentinels, _status = self._local_cli_fixture(root, runner)
            with mock.patch.object(bootstrap, "TRUSTED_CLI_INSTALLER_SHA256", installers), mock.patch.object(bootstrap, "TRUSTED_CLI_SENTINEL_SHA256", sentinels):
                ok, error = manager._execute_plan("cli-anything", plan)
                self.assertTrue(ok, error)
                target = manager.context.codex_home / "skills/cli-anything"
                self.assertTrue((target / bootstrap.INSTALL_TRANSACTION_MARKER).is_file())
                for name, source in bootstrap._CLI_PAYLOAD_SOURCES.items():
                    self.assertEqual((target / name).read_bytes(), payload[source], name)
                self.assertEqual(manager.detect("cli-anything")["status"], "present")
                finalized, reason = manager._finalize_pending_install("cli-anything")
                self.assertTrue(finalized, reason)
                self.assertFalse((target / bootstrap.INSTALL_TRANSACTION_MARKER).exists())
                receipt = json.loads((target / ".wuyong-provider.json").read_text())
                self.assertEqual(receipt["commit"], bootstrap.TRUSTED_CLI_COMMIT)
                self.assertEqual(receipt["live_files"], sentinels)
            self.assertEqual(len(plan["commands"]), 1)
            self.assertEqual(plan["materialization"], "verified-local-cli-copy")
            self.assertIs(plan["upstream_installer_execution"], False)
            self._assert_cli_git_only(runner)

    def test_cli_preexisting_target_is_never_deleted_by_failed_execute_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, runner = Path(tmp), FakeRunner()
            manager = bootstrap.ExternalDependencyManager(self.manifest, self.context(root, runner))
            plan = manager.plan_install("cli-anything", staging_root=root / "stage")
            target = manager.context.codex_home / "skills/cli-anything"
            target.mkdir(parents=True)
            marker = target / "owner-marker.txt"
            marker.write_text("preserve", encoding="utf-8")
            ok, error = manager._execute_plan("cli-anything", plan)
            self.assertFalse(ok)
            self.assertIn("already exists", error)
            self.assertEqual(marker.read_text(encoding="utf-8"), "preserve")
            self.assertEqual(runner.calls, [])

    def test_cli_unclean_checkout_stops_before_third_party_installer(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, runner = Path(tmp), FakeRunner()
            manager, plan, _payload, _installers, _sentinels, status = self._local_cli_fixture(root, runner)
            runner.responses[status] = [(0, " M cli-anything-plugin/repl_skin.py\n", "")]
            with mock.patch.object(bootstrap, "_copy_verified_cli_payload") as copier:
                ok, error = manager._execute_plan("cli-anything", plan)
            self.assertFalse(ok)
            self.assertIn("clean", error.lower())
            copier.assert_not_called()
            self._assert_cli_git_only(runner)

    def test_cli_tampered_installer_stops_before_execution(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, runner = Path(tmp), FakeRunner()
            manager, plan, _payload, _installers, _sentinels, _status = self._local_cli_fixture(root, runner)
            with mock.patch.object(bootstrap, "_copy_verified_cli_payload") as copier:
                ok, error = manager._execute_plan("cli-anything", plan)
            self.assertFalse(ok)
            self.assertIn("installer SHA256", error)
            copier.assert_not_called()
            self._assert_cli_git_only(runner)

    @unittest.skipUnless(os.name == "nt", "Win32 installer pin coverage requires Windows")
    def test_cli_installer_swap_is_blocked_before_runner_executes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, runner = Path(tmp), FakeRunner()
            manager, plan, payload, installers, sentinels, _status = self._local_cli_fixture(root, runner)
            installer = Path(plan["checkout"]) / "codex-skill/scripts/install.ps1"
            replacement = root / "replacement-installer.ps1"
            replacement.write_text("replacement", encoding="utf-8")
            observed = {"swap_blocked": False}
            original_copy = bootstrap._copy_verified_cli_payload
            def attempt_swap(checkout, destination):
                try:
                    os.replace(replacement, installer)
                except OSError:
                    observed["swap_blocked"] = True
                original_copy(checkout, destination)
            with mock.patch.object(bootstrap, "TRUSTED_CLI_INSTALLER_SHA256", installers), mock.patch.object(bootstrap, "TRUSTED_CLI_SENTINEL_SHA256", sentinels), mock.patch.object(bootstrap, "_copy_verified_cli_payload", side_effect=attempt_swap):
                ok, error = manager._execute_plan("cli-anything", plan)
                self.assertTrue(ok, error)
                finalized, reason = manager._finalize_pending_install("cli-anything")
                self.assertTrue(finalized, reason)
            self.assertTrue(observed["swap_blocked"])
            self.assertEqual(installer.read_bytes(), payload["codex-skill/scripts/install.ps1"])
            self._assert_cli_git_only(runner)

    def test_cli_indirect_payload_is_rejected_without_executing_upstream_script(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, runner = Path(tmp), FakeRunner()
            manager, plan, _payload, installers, _sentinels, _status = self._local_cli_fixture(root, runner)
            blocked = Path(plan["checkout"]) / "cli-anything-plugin/repl_skin.py"
            real_indirect = bootstrap._is_indirect
            with mock.patch.object(bootstrap, "TRUSTED_CLI_INSTALLER_SHA256", installers), mock.patch.object(bootstrap, "_is_indirect", side_effect=lambda path: Path(path) == blocked or real_indirect(Path(path))):
                ok, error = manager._execute_plan("cli-anything", plan)
            self.assertFalse(ok)
            self.assertIn("indirect", error)
            self.assertFalse((manager.context.codex_home / "skills/cli-anything").exists())
            self._assert_cli_git_only(runner)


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
                provider_ids=["cli-anything"],
            )

        self.assertEqual(report["status"], "blocked")
        self.assertEqual(report["exit_code"], 3)
        self.assertEqual(
            [item["provider_id"] for item in report["providers"]],
            ["cli-anything"],
        )
        self.assertEqual(report["providers"][0]["status"], "policy-blocked")
        self.assertFalse(report["providers"][0]["install_attempted"])
        self.assertEqual(runner.calls, [])


if __name__ == "__main__":
    unittest.main()
