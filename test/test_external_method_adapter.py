#!/usr/bin/env python3
"""Contracts for the explicit-only external method provider adapter."""

from __future__ import annotations

import importlib.util
import json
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

    def invoke(self, phase: str, observation=None, policy=None, *, provider_required=False, trust_error=None):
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
                provider_required=provider_required,
            )

    def test_native_default_does_not_inspect_provider_or_generate_invocation(self):
        with mock.patch.object(
            adapter.PROVIDER_TRUST,
            "validate_superpowers_provider_observation",
        ) as validate:
            result = adapter.resolve_method_provider(
                phase="debugging",
                explicit_provider=None,
                superpowers_enabled=False,
            )

        self.assertEqual(result["selection_status"], "native-primary")
        self.assertEqual(result["provider_id"], "native-codex")
        self.assertFalse(result["adapter_required"])
        self.assertIsNone(result["method_invocation"])
        validate.assert_not_called()

    def test_explicit_available_provider_uses_external_selected_mode(self):
        result = self.invoke("debugging")

        self.assertEqual(result["schema_version"], "2.0")
        self.assertEqual(result["decision"], "external-selected")
        self.assertEqual(result["provider_selection_status"], "external-selected")
        self.assertEqual(result["invocation_mode"], "external_selected")
        self.assertEqual(result["invocation_status"], "ready_for_host")
        self.assertEqual(result["execution_claim"], "not_executed")
        self.assertEqual(result["native_fallback"]["module"], "wuyong-diagnose-loop")
        self.assertEqual(result["policy_decision_id"], "policy-test-001")
        self.assertEqual(result["provider_receipt_sha256"], "a" * 64)

    def test_explicit_unavailable_provider_falls_back_to_native_without_blocking(self):
        observation = dict(
            self.available,
            identity_status="not-found",
            provider_status="missing",
            host_skill_catalog=[],
        )
        result = self.invoke("verification", observation=observation)

        self.assertEqual(result["decision"], "external-unavailable-native-fallback")
        self.assertEqual(result["invocation_mode"], "native_fallback")
        self.assertEqual(result["invocation_status"], "not_started")
        self.assertEqual(result["native_fallback"]["module"], "wuyong-verification-orchestrator")
        self.assertEqual(result["native_fallback"]["status"], "ready")

    def test_strict_explicit_provider_request_blocks_when_unavailable(self):
        observation = dict(
            self.available,
            identity_status="not-found",
            provider_status="missing",
            host_skill_catalog=[],
        )
        result = self.invoke("debugging", observation=observation, provider_required=True)

        self.assertEqual(result["decision"], "blocked-by-risk-policy")
        self.assertEqual(result["invocation_mode"], "blocked_by_risk_policy")
        self.assertEqual(result["native_fallback"]["status"], "not_started")

    def test_disk_presence_without_host_callability_uses_native_fallback(self):
        observation = dict(self.available, host_skill_catalog=[])
        result = self.invoke("tdd", observation=observation)

        self.assertEqual(result["decision"], "external-unavailable-native-fallback")
        self.assertEqual(result["native_fallback"]["module"], "wuyong-tdd-slice")
        self.assertIn("host-catalog-not-callable", result["native_fallback"]["reason"])

    def test_unverified_provider_version_uses_native_fallback(self):
        observation = dict(
            self.available,
            installed_version="unapproved-version",
            version_status="present-unverified",
        )
        result = self.invoke("debugging", observation=observation)

        self.assertEqual(result["decision"], "external-unavailable-native-fallback")
        self.assertEqual(result["compatibility_status"], "provider-version-not-audited")

    def test_policy_block_precedes_provider_trust(self):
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

        self.assertEqual(result["decision"], "blocked-by-risk-policy")
        self.assertEqual(result["invocation_mode"], "blocked_by_risk_policy")
        validate.assert_not_called()

    def test_provider_cannot_expand_wuyong_authority(self):
        result = self.invoke("branch-finishing")

        self.assertTrue(result["wuyong_envelope"]["verification_gate_is_completion_authority"])
        self.assertTrue(result["wuyong_envelope"]["publish_package_gate_separate"])
        self.assertEqual(result["effective_permissions"], self.policy["allowed_actions"])
        self.assertIn("commit", result["forbidden_actions"])
        self.assertIn("push", result["forbidden_actions"])
        self.assertNotIn("commit", result["effective_permissions"])

    def test_new_invocation_is_deterministic_and_schema_valid(self):
        left = self.invoke("planning")
        right = self.invoke("planning")

        self.assertEqual(left, right)
        self.assertEqual(adapter.validate_method_invocation(left, SCHEMA_PATH), [])

    def test_legacy_v1_invocation_remains_readable(self):
        current = self.invoke("planning")
        legacy = {
            **current,
            "schema_version": "1.0",
            "decision": "use-provider",
            "invocation_mode": "external_primary",
            "fallback": current["native_fallback"],
        }
        legacy.pop("provider_selection_status")
        legacy.pop("native_fallback")

        normalized = adapter.read_method_invocation(legacy)

        self.assertEqual(normalized["schema_version"], "1.0")
        self.assertEqual(normalized["provider_selection_status"], "external-selected")
        self.assertEqual(adapter.validate_method_invocation(legacy, SCHEMA_PATH), [])

    def test_installed_adapter_selftest_does_not_require_repo_manifest(self):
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

    def test_unknown_phase_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "unknown method phase"):
            self.invoke("invent-a-method")


if __name__ == "__main__":
    unittest.main(verbosity=2)
