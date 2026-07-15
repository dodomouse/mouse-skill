#!/usr/bin/env python3
"""Contracts for provider-neutral Superpowers MethodInvocation decisions."""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
ADAPTER_PATH = (
    ROOT
    / "wuyong-task-wizard"
    / "internal-modules"
    / "wuyong-external-capability-adapter"
    / "scripts"
    / "adapter.py"
)
MANIFEST_PATH = ROOT / "external-projects" / "wuyong-external-capabilities.json"
SCHEMA_PATH = ROOT / "wuyong-task-wizard" / "schemas" / "wuyong-method-invocation.schema.json"


def load_module():
    spec = importlib.util.spec_from_file_location("wuyong_external_capability_adapter", ADAPTER_PATH)
    if spec is None or spec.loader is None:
        raise AssertionError(f"cannot import {ADAPTER_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


adapter = load_module()


class ExternalMethodAdapterTests(unittest.TestCase):
    def setUp(self):
        self.manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        self.available = {
            "provider_id": "superpowers",
            "identity_status": "verified",
            "provider_status": "present",
            "host_skill_catalog": list(adapter.METHOD_SKILLS.values()),
            "installed_version": "5.1.3",
            "version_status": "audited-equal",
            "install_kind": "codex-plugin",
            "evidence": ["codex-plugin-list"],
            "provider_observation_receipt_path": "C:/canonical/superpowers/.codex-plugin/plugin.json",
            "provider_observation_receipt_sha256": "a" * 64,
        }
        self.codex_home = Path("C:/canonical")
        self.home = Path("C:/Users/tester")
        self.policy = {
            "decision_id": "policy-test-001",
            "decision": "allow",
            "allowed_actions": ["read", "write-within-slice", "run-tests"],
            "forbidden_actions": ["commit", "push", "force-push", "write-outside-slice"],
        }

    def canonical_observation(self, observation):
        install_kind = str(observation.get("install_kind") or "codex-plugin")
        version = "5.1.3" if install_kind == "codex-plugin" else "6.1.1"
        return {
            "schema_version": "1.0",
            "provider_id": "superpowers",
            "install_kind": install_kind,
            "version": version,
            "commit": self.manifest["providers"][0]["source"]["git_commit"],
            "root": "C:/canonical/superpowers",
            "catalog_anchor_sha256": "b" * 64,
            "live_files": {"using-superpowers": "c" * 64},
            "identity_status": "verified",
            "receipt_path": str(observation.get("provider_observation_receipt_path") or ""),
            "receipt_sha256": str(observation.get("provider_observation_receipt_sha256") or ""),
        }

    def invoke(self, phase: str, observation=None, policy=None, trust_error=None):
        effective_observation = observation or self.available
        if trust_error is None:
            trust = mock.patch.object(
                adapter.PROVIDER_TRUST,
                "validate_superpowers_provider_observation",
                return_value=self.canonical_observation(effective_observation),
            )
        else:
            trust = mock.patch.object(
                adapter.PROVIDER_TRUST,
                "validate_superpowers_provider_observation",
                side_effect=trust_error,
            )
        with trust:
            return adapter.build_method_invocation(
                phase=phase,
                provider_observation=effective_observation,
                policy_decision=policy or self.policy,
                manifest=self.manifest,
                input_ref="slice:test",
                codex_home=self.codex_home,
                home=self.home,
            )

    def test_exact_phase_to_superpowers_skill_mapping(self):
        expected = {
            "brainstorming": "superpowers:brainstorming",
            "planning": "superpowers:writing-plans",
            "executing-plan": "superpowers:subagent-driven-development",
            "tdd": "superpowers:test-driven-development",
            "debugging": "superpowers:systematic-debugging",
            "requesting-review": "superpowers:requesting-code-review",
            "receiving-review": "superpowers:receiving-code-review",
            "verification": "superpowers:verification-before-completion",
            "branch-finishing": "superpowers:finishing-a-development-branch",
            "skill-authoring": "superpowers:writing-skills",
        }
        self.assertEqual(adapter.METHOD_SKILLS, expected)
        for phase, skill in expected.items():
            self.assertEqual(self.invoke(phase)["provider_skill"], skill)

    def test_available_provider_uses_external_primary_host_handoff_without_claiming_execution(self):
        result = self.invoke("debugging")
        self.assertEqual(result["decision"], "use-provider")
        self.assertEqual(result["invocation_mode"], "external_primary")
        self.assertEqual(result["invocation_status"], "ready_for_host")
        self.assertEqual(result["execution_claim"], "not_executed")
        self.assertEqual(result["fallback"]["module"], "wuyong-diagnose-loop")
        self.assertEqual(result["policy_decision_id"], "policy-test-001")
        self.assertRegex(result["host_catalog_digest"], r"^[0-9a-f]{64}$")
        self.assertEqual(result["provider_install_kind"], "codex-plugin")
        self.assertEqual(result["provider_receipt_path"], self.available["provider_observation_receipt_path"])
        self.assertEqual(result["provider_receipt_sha256"], "a" * 64)
        self.assertRegex(result["provider_observation_sha256"], r"^[0-9a-f]{64}$")

    def test_disk_presence_without_catalog_callability_uses_legacy_fallback(self):
        observation = dict(
            self.available,
            host_callable=True,
            host_skill_catalog=[],
            evidence=["filesystem-sentinel"],
        )
        result = self.invoke("tdd", observation=observation)
        self.assertEqual(result["decision"], "use-fallback")
        self.assertEqual(result["invocation_mode"], "legacy_fallback")
        self.assertEqual(result["fallback"]["module"], "wuyong-tdd-slice")
        self.assertIn("host-catalog-not-callable", result["fallback"]["reason"])

    def test_missing_or_identity_mismatched_provider_falls_back(self):
        for identity in ("not-found", "canonical-identity-mismatch"):
            observation = dict(
                self.available,
                identity_status=identity,
                provider_status="missing",
                host_skill_catalog=[],
            )
            with self.subTest(identity=identity):
                result = self.invoke("verification", observation=observation)
                self.assertEqual(result["decision"], "use-fallback")
                self.assertEqual(result["fallback"]["module"], "wuyong-verification-orchestrator")

    def test_unverified_provider_version_uses_legacy_fallback(self):
        for version_status in ("present-unverified", "present-outdated", "present-newer", "unknown"):
            observation = dict(
                self.available,
                installed_version="unapproved-version",
                version_status=version_status,
            )
            with self.subTest(version_status=version_status):
                result = self.invoke("debugging", observation=observation)
                self.assertEqual(result["decision"], "use-fallback")
                self.assertEqual(result["invocation_mode"], "legacy_fallback")
                self.assertEqual(result["compatibility_status"], "provider-version-not-audited")
                self.assertIn("provider-version-not-audited", result["fallback"]["reason"])

    def test_spoofed_audited_equal_status_cannot_select_provider(self):
        observations = (
            dict(
                self.available,
                install_kind="codex-plugin",
                installed_version="unapproved-version",
                version_status="audited-equal",
            ),
            dict(
                self.available,
                install_kind="legacy-official-clone",
                installed_version="0" * 40,
                version_status="audited-equal",
            ),
            dict(
                self.available,
                install_kind="unknown",
                installed_version="5.1.3",
                version_status="audited-equal",
            ),
        )
        for observation in observations:
            with self.subTest(observation=observation):
                result = self.invoke("debugging", observation=observation)
                self.assertEqual(result["decision"], "use-fallback")
                self.assertEqual(result["invocation_mode"], "legacy_fallback")
                self.assertEqual(result["compatibility_status"], "provider-version-not-audited")

    def test_exact_live_validated_legacy_commit_is_an_audited_provider(self):
        observation = dict(
            self.available,
            install_kind="legacy-official-copy",
            installed_version="6.1.1",
            provider_observation_receipt_path="C:/canonical/skills/superpowers/.wuyong-provider.json",
        )
        result = self.invoke("debugging", observation=observation)
        self.assertEqual(result["decision"], "use-provider")
        self.assertEqual(result["provider_install_kind"], "legacy-official-copy")

    def test_exact_caller_status_without_canonical_live_observation_cannot_select_provider(self):
        result = self.invoke(
            "debugging",
            trust_error=ValueError("Superpowers provider observation receipt digest changed"),
        )
        self.assertEqual(result["decision"], "use-fallback")
        self.assertEqual(result["invocation_mode"], "legacy_fallback")
        self.assertEqual(result["compatibility_status"], "provider-observation-unverified")
        self.assertIn("provider-observation-unverified", result["fallback"]["reason"])
        self.assertEqual(result["provider_observation_sha256"], "")
        self.assertEqual(result["provider_receipt_path"], "")

    def test_canonical_validator_receives_host_roots_not_caller_declared_roots(self):
        with mock.patch.object(
            adapter.PROVIDER_TRUST,
            "validate_superpowers_provider_observation",
            return_value=self.canonical_observation(self.available),
        ) as validate:
            result = adapter.build_method_invocation(
                phase="verification",
                provider_observation=self.available,
                policy_decision=self.policy,
                manifest=self.manifest,
                input_ref="slice:test",
                codex_home=self.codex_home,
                home=self.home,
            )
        self.assertEqual(result["decision"], "use-provider")
        validate.assert_called_once_with(
            self.available,
            codex_home=self.codex_home,
            home=self.home,
        )

    def test_adapter_loads_shared_trust_module_from_installable_task_wizard_tree(self):
        expected = ROOT / "wuyong-task-wizard" / "scripts" / "provider_trust.py"
        self.assertEqual(Path(adapter.PROVIDER_TRUST.__file__).resolve(), expected.resolve())

    def test_provider_trust_sys_modules_collision_is_rejected(self):
        module_name = "_wuyong_method_provider_trust"
        attacker = mock.Mock()
        attacker.__file__ = str(Path(tempfile.gettempdir()) / "attacker-provider-trust.py")
        with mock.patch.dict(sys.modules, {module_name: attacker}):
            with self.assertRaisesRegex(RuntimeError, "collision|canonical"):
                adapter._load_provider_trust()

    def test_installed_adapter_does_not_require_repo_only_external_manifest_at_runtime(self):
        policy = dict(self.policy, decision="block")
        result = adapter.build_method_invocation(
            phase="planning",
            provider_observation=self.available,
            policy_decision=policy,
            manifest=None,
            input_ref="slice:installed-copy",
            codex_home=self.codex_home,
            home=self.home,
        )
        self.assertEqual(result["decision"], "blocked")

    def test_installed_task_wizard_copy_can_run_method_adapter_selftest_without_repo_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            installed_skill = Path(tmp) / "skills" / "wuyong-task-wizard"
            shutil.copytree(ROOT / "wuyong-task-wizard", installed_skill)
            selftest = (
                installed_skill
                / "internal-modules"
                / "wuyong-external-capability-adapter"
                / "scripts"
                / "self-test.py"
            )
            completed = subprocess.run(
                [sys.executable, "-I", str(selftest)],
                cwd=installed_skill,
                capture_output=True,
                text=True,
                check=False,
            )
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)

    def test_supplied_audit_manifest_must_match_packaged_trust_anchors(self):
        changed = json.loads(json.dumps(self.manifest))
        changed["providers"][0]["audited_version"] = "99.0.0"
        with self.assertRaisesRegex(ValueError, "canonical provider trust anchors"):
            adapter.build_method_invocation(
                phase="planning",
                provider_observation=self.available,
                policy_decision=self.policy,
                manifest=changed,
                input_ref="slice:test",
                codex_home=self.codex_home,
                home=self.home,
            )

    def test_policy_block_precedes_provider_invocation(self):
        policy = dict(self.policy, decision="block")
        with mock.patch.object(
            adapter.PROVIDER_TRUST,
            "validate_superpowers_provider_observation",
        ) as validate:
            result = adapter.build_method_invocation(
                phase="debugging",
                provider_observation=self.available,
                policy_decision=policy,
                manifest=self.manifest,
                input_ref="slice:test",
                codex_home=self.codex_home,
                home=self.home,
            )
        self.assertEqual(result["decision"], "blocked")
        self.assertEqual(result["invocation_mode"], "blocked")
        self.assertEqual(result["invocation_status"], "not_started")
        self.assertEqual(result["fallback"]["status"], "not_started")
        validate.assert_not_called()

    def test_wuyong_envelope_and_permissions_cannot_be_expanded_by_provider(self):
        result = self.invoke("branch-finishing")
        envelope = result["wuyong_envelope"]
        self.assertTrue(envelope["policy_decision_required"])
        self.assertTrue(envelope["path_boundary_required"])
        self.assertTrue(envelope["verification_gate_is_completion_authority"])
        self.assertTrue(envelope["publish_package_gate_separate"])
        self.assertEqual(result["effective_permissions"], self.policy["allowed_actions"])
        self.assertIn("commit", result["forbidden_actions"])
        self.assertIn("push", result["forbidden_actions"])
        self.assertNotIn("commit", result["effective_permissions"])

    def test_invocation_is_deterministic_and_schema_valid(self):
        left = self.invoke("planning")
        right = self.invoke("planning")
        self.assertEqual(left, right)
        self.assertEqual(adapter.validate_method_invocation(left, SCHEMA_PATH), [])

    def test_invalid_provider_observation_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "provider_id"):
            self.invoke("debugging", observation={"provider_id": "lookalike-superpowers"})

    def test_default_host_roots_are_environment_derived(self):
        with mock.patch.dict(os.environ, {"CODEX_HOME": str(self.codex_home)}), mock.patch.object(
            adapter.PROVIDER_TRUST,
            "validate_superpowers_provider_observation",
            return_value=self.canonical_observation(self.available),
        ) as validate:
            result = adapter.build_method_invocation(
                phase="planning",
                provider_observation=self.available,
                policy_decision=self.policy,
                manifest=self.manifest,
                input_ref="slice:test",
            )
        self.assertEqual(result["decision"], "use-provider")
        validate.assert_called_once_with(
            self.available,
            codex_home=self.codex_home,
            home=Path.home(),
        )

    def test_policy_decision_requires_stable_id(self):
        policy = dict(self.policy)
        policy.pop("decision_id")
        with self.assertRaisesRegex(ValueError, "decision_id"):
            self.invoke("debugging", policy=policy)

    def test_unknown_phase_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "unknown method phase"):
            self.invoke("invent-a-method")


if __name__ == "__main__":
    unittest.main()
