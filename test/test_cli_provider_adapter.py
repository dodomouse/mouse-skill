#!/usr/bin/env python3
"""Safety contracts for the provider-neutral CLI-Anything debug adapter."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import shutil
import sys
import tempfile
import time
import unittest
from dataclasses import dataclass
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "wuyong-task-wizard" / "scripts" / "cli_provider_adapter.py"
BOOTSTRAP_MODULE_PATH = ROOT / "scripts" / "external_dependency_bootstrap.py"
SCHEMA_PATH = ROOT / "wuyong-task-wizard" / "schemas" / "wuyong-cli-invocation.schema.json"


def load_module():
    spec = importlib.util.spec_from_file_location("wuyong_cli_provider_adapter", MODULE_PATH)
    if spec is None or spec.loader is None:
        raise AssertionError(f"cannot import {MODULE_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def load_bootstrap_module():
    spec = importlib.util.spec_from_file_location(
        "external_dependency_bootstrap", BOOTSTRAP_MODULE_PATH
    )
    if spec is None or spec.loader is None:
        raise AssertionError(f"cannot import {BOOTSTRAP_MODULE_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


bootstrap = load_bootstrap_module()
cli = load_module()


@dataclass
class FakeResult:
    returncode: int
    stdout: str = ""
    stderr: str = ""


class FakeRunner:
    def __init__(self, results=None, timeout=False, timeout_calls=None, hooks=None):
        self.results = list(
            results
            or [FakeResult(0, '{"schema_version":"1.0","status":"healthy"}', "")]
        )
        self.timeout = timeout
        self.timeout_calls = set(timeout_calls or [])
        self.hooks = dict(hooks or {})
        self.calls = []

    def run(self, argv, *, cwd, env, timeout, shell):
        self.calls.append(
            {
                "argv": list(argv),
                "cwd": cwd,
                "env": dict(env),
                "timeout": timeout,
                "shell": shell,
            }
        )
        if self.timeout or len(self.calls) in self.timeout_calls:
            raise subprocess.TimeoutExpired(argv, timeout)
        result = self.results.pop(0)
        hook = self.hooks.get(len(self.calls))
        if hook:
            hook()
        return result


def provider(**updates):
    value = {
        "provider_id": "cli-anything",
        "status": "present",
        "identity_status": "verified",
        "installed_version": "0.4.0",
        "evidence": ["official-install-receipt"],
    }
    value.update(updates)
    return value


def policy(**updates):
    value = {
        "decision": "allow",
        "decision_id": "policy-cli-1",
        "allowed_actions": ["debug-cli", "runtime-observation"],
        "allowed_target_ids": ["system-under-test"],
        "allowed_tool_capabilities": ["fixture-debug-cli-v1"],
        "allowed_tool_capability_sha256": [],
        "allowed_tool_capability_receipt_sha256": [],
        "forbidden_actions": ["commit", "push", "publish", "credential-write"],
    }
    value.update(updates)
    return value


class CliProviderAdapterTests(unittest.TestCase):
    def setUp(self):
        # Unit tests use a deterministic fake runner on every host.  Production
        # execution is separately required to have the Win32 pinning backend;
        # the dedicated fail-closed test below exercises the unsupported-host
        # branch explicitly.
        support_patcher = mock.patch.object(
            cli, "_supports_pinned_autonomous_execution", return_value=True
        )
        support_patcher.start()
        self.addCleanup(support_patcher.stop)
        self.temp = tempfile.TemporaryDirectory()
        # macOS exposes /var as a symlink to /private/var.  Resolve the
        # system-provided temporary root before constructing provider receipt
        # paths so the fixture exercises the adapter's real no-symlink policy
        # instead of being rejected solely because of the host temp alias.
        self.root = Path(self.temp.name).resolve()
        self.implementation = self.root / "project"
        self.bin_root = self.implementation / "tools"
        self.cwd = self.implementation / "sandbox"
        self.artifacts = self.implementation / "codex_artifact"
        self.bin_root.mkdir(parents=True)
        self.cwd.mkdir(parents=True)
        self.checker_program = self.bin_root / "check-cli.py"
        if os.name == "nt":
            self.executable = self.bin_root / "debug-cli.cmd"
            self.checker = self.bin_root / "check-cli.cmd"
            self.executable.write_text(
                "@echo off\n"
                'if "%~1"=="status" goto status\n'
                'if "%~1"=="inspect" goto inspect\n'
                'if "%~1"=="read" goto read\n'
                'if "%~1"=="__wuyong_forbidden_mutation_probe__" exit /b 9\n'
                "exit /b 2\n"
                ":status\n"
                'echo {"schema_version":"1.0","status":"healthy"}\n'
                "exit /b 0\n"
                ":inspect\n"
                'echo {"schema_version":"1.0","status":"healthy"}\n'
                "exit /b 0\n"
                ":read\n"
                'echo {"schema_version":"1.0","status":"healthy"}\n'
                "exit /b 0\n",
                encoding="utf-8",
            )
            self.checker.write_text(
                "@echo off\n"
                f'@"{sys.executable}" "%~1"\n',
                encoding="utf-8",
            )
        else:
            self.executable = self.bin_root / "debug-cli.sh"
            self.checker = self.bin_root / "check-cli.sh"
            self.executable.write_text(
                "#!/bin/sh\n"
                'case "$1" in\n'
                "  status|inspect|read) printf '%s\\n' "
                "'{\"schema_version\":\"1.0\",\"status\":\"healthy\"}'; exit 0 ;;\n"
                "  __wuyong_forbidden_mutation_probe__) exit 9 ;;\n"
                "  *) exit 2 ;;\n"
                "esac\n",
                encoding="utf-8",
            )
            self.checker.write_text(
                "#!/bin/sh\n"
                f'exec "{sys.executable}" "$1"\n',
                encoding="utf-8",
            )
            self.executable.chmod(0o755)
            self.checker.chmod(0o755)
        self.checker_program.write_text(
            "import hashlib, json, os\n"
            "from pathlib import Path\n"
            "path = Path(os.environ['WUYONG_AUDIT_OBSERVATIONS_PATH'])\n"
            "raw = path.read_bytes()\n"
            "file_sha = hashlib.sha256(raw).hexdigest()\n"
            "assert file_sha == os.environ['WUYONG_AUDIT_OBSERVATIONS_FILE_SHA256']\n"
            "observations = json.loads(raw.decode('utf-8'))\n"
            "canonical = json.dumps(observations, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')\n"
            "assert hashlib.sha256(canonical).hexdigest() == os.environ['WUYONG_AUDIT_OBSERVATIONS_SHA256']\n"
            "assert set(observations) == {'cli_anything_self_check', 'target_native_e2e', 'target_native_read', 'readonly_negative_probe'}\n"
            "for name in ('cli_anything_self_check', 'target_native_e2e', 'target_native_read'):\n"
            "    item = observations[name]\n"
            "    assert item['returncode'] == 0 and item['timed_out'] is False\n"
            "    decoded = json.loads(item['stdout'])\n"
            "    assert decoded.get('schema_version') == '1.0'\n"
            "negative = observations['readonly_negative_probe']\n"
            "assert negative['returncode'] != 0 and negative['timed_out'] is False\n"
            "result = {'schema_version':'1.0','result_type':'wuyong-cli-independent-verifier-result','verdict':'pass','challenge_sha256':os.environ['WUYONG_AUDIT_CHALLENGE_SHA256'],'target_sha256':os.environ['WUYONG_AUDIT_TARGET_SHA256'],'observations_sha256':os.environ['WUYONG_AUDIT_OBSERVATIONS_SHA256'],'observations_file_sha256':file_sha}\n"
            "print(json.dumps(result, sort_keys=True, separators=(',', ':')))\n",
            encoding="utf-8",
        )
        self.executable_bytes = self.executable.read_bytes()
        self.checker_bytes = self.checker.read_bytes()
        self.generation_input = self.implementation / "cli-generation-input.json"
        self.generation_input.write_text(
            '{"target":"system-under-test","profile":"readonly-inspection-v1"}',
            encoding="utf-8",
        )
        self.provider_root = self.root / "codex-home" / "skills" / "cli-anything"
        self.provider_root.mkdir(parents=True)
        skill_text = "---\nname: cli-anything\ndescription: fixture\n---\n"
        harness_text = "fixture harness\n"
        (self.provider_root / "SKILL.md").write_text(skill_text, encoding="utf-8")
        (self.provider_root / "references").mkdir()
        (self.provider_root / "references" / "HARNESS.md").write_text(
            harness_text, encoding="utf-8"
        )
        self.provider_anchors = {
            "SKILL.md": bootstrap.hashlib.sha256(skill_text.encode("utf-8")).hexdigest(),
            "references/HARNESS.md": bootstrap.hashlib.sha256(
                harness_text.encode("utf-8")
            ).hexdigest(),
        }
        anchor_patcher = mock.patch.object(
            bootstrap, "TRUSTED_CLI_SENTINEL_SHA256", self.provider_anchors
        )
        anchor_patcher.start()
        self.addCleanup(anchor_patcher.stop)
        installed_anchor_patcher = mock.patch.object(
            cli._PROVIDER_TRUST, "TRUSTED_CLI_SENTINEL_SHA256", self.provider_anchors
        )
        installed_anchor_patcher.start()
        self.addCleanup(installed_anchor_patcher.stop)
        self.provider_receipt = self.provider_root / ".wuyong-provider.json"
        live_files = {
            path: bootstrap._sha256_file(self.provider_root / path)
            for path in self.provider_anchors
        }
        self.provider_receipt.write_text(
            json.dumps(
                {
                    "schema_version": "1.0",
                    "provider_id": "cli-anything",
                    "source": bootstrap.TRUSTED_CLI_REMOTE,
                    "commit": bootstrap.TRUSTED_CLI_COMMIT,
                    "version": bootstrap.TRUSTED_CLI_VERSION,
                    "install_kind": "codex-skill",
                    "root": str(self.provider_root.resolve()),
                    "catalog_anchor_sha256": bootstrap._catalog_sha256(
                        self.provider_anchors
                    ),
                    "live_files": live_files,
                    "identity_status": "verified",
                    "skill_sha256": live_files["SKILL.md"],
                    "harness_sha256": live_files["references/HARNESS.md"],
                    "upgrade_policy": "never",
                    "overwrite_policy": "never",
                }
            ),
            encoding="utf-8",
        )
        self.provider_receipt_text = self.provider_receipt.read_text(encoding="utf-8")
        self.provider_receipt_sha256 = cli._sha256_file(self.provider_receipt)
        output_schema = {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "type": "object",
            "additionalProperties": False,
            "required": ["schema_version", "status"],
            "properties": {
                "schema_version": {"const": "1.0"},
                "status": {"type": "string", "minLength": 1},
            },
        }
        self.target = {
            "target_id": "system-under-test",
            "target_version": "1.0.0",
            "executable_path": str(self.executable),
            "allowed_executable_roots": [str(self.bin_root)],
            "implementation_root": str(self.implementation),
            "cwd": str(self.cwd),
            "allowed_paths": [str(self.implementation)],
            "capability_version": "1.0",
            "generation_input_path": str(self.generation_input),
            "tool_capability_proposal": {
                "schema_version": "1.0",
                "capability_id": "fixture-debug-cli-v1",
                "provider_version": "0.4.0",
                "target_application": {
                    "target_id": "system-under-test",
                    "target_version": "1.0.0",
                },
                "source": {
                    "provider_id": "cli-anything",
                    "provider_receipt_sha256": self.provider_receipt_sha256,
                },
                "json_output": {
                    "required": True,
                    "schema_version_field": "schema_version",
                    "schema_version": "1.0",
                },
                "dry_run": {"supported": False, "arguments": []},
                "undo_or_backup": {
                    "supported": False,
                    "strategy": "not-required-readonly",
                },
                "timeout": {"default_seconds": 30, "maximum_seconds": 300},
                "secrets_policy": {
                    "environment": "allowlist",
                    "output": "redact-and-quarantine",
                },
                "validation_command": {
                    "argv": [str(self.checker), str(self.checker_program)],
                    "timeout_seconds": 30,
                },
                "trust_state": "proposed",
                "output_schema": output_schema,
                "commands": {
                    "status": {
                        "operation": "inspect",
                        "side_effect_class": "readonly",
                        "idempotency": "readonly",
                        "argument_patterns": [r"^--format$", r"^(?:json|text)$"],
                        "path_argument_indexes": [],
                    },
                    "inspect": {
                        "operation": "inspect",
                        "side_effect_class": "readonly",
                        "idempotency": "readonly",
                        "argument_patterns": [r"^.*$"],
                        "path_argument_indexes": [],
                    },
                    "read": {
                        "operation": "inspect",
                        "side_effect_class": "readonly",
                        "idempotency": "readonly",
                        "argument_patterns": [r"^.*$"],
                        "path_argument_indexes": [1],
                    },
                },
            },
        }
        self.observation_contract = {"status": "pass", "contract_id": "roc-1"}
        self.last_capability_sha256 = ""
        self.last_capability_receipt_sha256 = ""
        self.real_readonly_audit = cli._READONLY_AUDIT_RUNNER.run_audit
        self.trusted_verifier_identity_sha256 = (
            cli._READONLY_AUDIT_RUNNER.verifier_identity_sha256(
                [str(self.checker.resolve()), str(self.checker_program.resolve())]
            )
        )

        def test_kernel_sandbox(**kwargs):
            return self.real_readonly_audit(
                **kwargs,
                sandbox_backend=cli._READONLY_AUDIT_RUNNER._run_bounded,
                trusted_verifier_identity_sha256=self.trusted_verifier_identity_sha256,
            )

        sandbox_patcher = mock.patch.object(
            cli._READONLY_AUDIT_RUNNER, "run_audit", new=test_kernel_sandbox
        )
        sandbox_patcher.start()
        self.addCleanup(sandbox_patcher.stop)

    def tearDown(self):
        self.temp.cleanup()

    def policy(self, **updates):
        capability_sha256 = updates.pop(
            "capability_sha256", self.last_capability_sha256
        )
        values = {
            "allowed_tool_capability_sha256": (
                [capability_sha256] if capability_sha256 else []
            ),
            "allowed_tool_capability_receipt_sha256": (
                [self.last_capability_receipt_sha256]
                if self.last_capability_receipt_sha256
                else []
            ),
        }
        values.update(updates)
        return policy(**values)

    def audited_target(self, observation, target):
        prepared = json.loads(json.dumps(target))
        prepared["readonly_behavior_audit_receipt"] = (
            cli.run_readonly_behavior_audit(observation, prepared)
        )
        return prepared

    def handshake(self, provider_observation=None, target=None):
        observation = provider_observation or provider(
            provider_receipt_path=str(self.provider_receipt),
            provider_receipt_sha256=self.provider_receipt_sha256,
        )
        prepared_target = json.loads(json.dumps(target or self.target))
        if prepared_target.get("readonly_behavior_audit_receipt") is None:
            try:
                prepared_target = self.audited_target(observation, prepared_target)
            except (OSError, RuntimeError, ValueError):
                pass
        capability_receipt = prepared_target.get("tool_capability_receipt")
        if capability_receipt is None:
            try:
                capability_receipt = cli.issue_tool_capability_receipt(
                    observation,
                    prepared_target,
                )
            except (OSError, RuntimeError, ValueError):
                capability_receipt = None
        if capability_receipt is not None:
            prepared_target["tool_capability_receipt"] = capability_receipt
            self.last_capability_sha256 = str(
                capability_receipt.get("tool_capability_sha256") or ""
            )
            self.last_capability_receipt_sha256 = cli._canonical_digest(
                capability_receipt
            )
        return cli.build_handshake(
            observation,
            prepared_target,
            self.policy(),
            self.observation_contract,
        )

    def request(self, **updates):
        value = {
            "operation": "inspect",
            "args": ["status", "--format", "json"],
            "path_argument_indexes": [],
            "environment": {"LANG": "C.UTF-8"},
            "timeout_seconds": 15,
            "artifact_root": str(self.artifacts),
            "postcondition_argv": [str(self.checker), str(self.checker_program)],
        }
        value.update(updates)
        return value

    def test_missing_provider_is_not_runnable(self):
        handshake = cli.build_handshake(
            provider(status="missing", identity_status="not-found"),
            self.target,
            self.policy(),
            self.observation_contract,
        )
        self.assertEqual(handshake["status"], "missing")
        self.assertFalse(handshake["runnable"])

    def test_unverified_identity_is_quarantined(self):
        handshake = cli.build_handshake(
            provider(identity_status="name-only"),
            self.target,
            self.policy(),
            self.observation_contract,
        )
        self.assertEqual(handshake["status"], "quarantined")
        self.assertFalse(handshake["runnable"])

    def test_verified_provider_and_bounded_target_are_ready(self):
        handshake = self.handshake()
        self.assertEqual(handshake["status"], "ready")
        self.assertTrue(handshake["runnable"])
        self.assertEqual(handshake["provider_id"], "cli-anything")
        self.assertEqual(handshake["target_realpath"], str(self.executable.resolve()))
        self.assertEqual(handshake["provider_receipt_path"], str(self.provider_receipt.resolve()))
        self.assertEqual(handshake["provider_receipt_sha256"], self.provider_receipt_sha256)

    def test_receipt_identity_comes_only_from_verified_observation_and_is_live_hashed(self):
        forged_target = dict(self.target, provider_receipt_sha256="f" * 64)
        missing_receipt = cli.build_handshake(
            provider(), forged_target, self.policy(), self.observation_contract
        )
        self.assertEqual(missing_receipt["status"], "quarantined")
        self.assertIn("provider-receipt", " ".join(missing_receipt["reasons"]))

        observation = provider(
            provider_receipt_path=str(self.provider_receipt),
            provider_receipt_sha256="f" * 64,
        )
        stale_digest = cli.build_handshake(
            observation, forged_target, self.policy(), self.observation_contract
        )
        self.assertEqual(stale_digest["status"], "quarantined")

        ready = self.handshake(target=forged_target)
        self.assertEqual(ready["provider_receipt_sha256"], self.provider_receipt_sha256)

    def test_arbitrary_self_hashed_provider_receipt_and_fake_identity_are_rejected(self):
        fake_root = self.root / "fake-codex-home" / "skills" / "cli-anything"
        fake_root.mkdir(parents=True)
        (fake_root / "SKILL.md").write_text(
            "---\nname: cli-anything\n---\nattacker", encoding="utf-8"
        )
        (fake_root / "references").mkdir()
        (fake_root / "references" / "HARNESS.md").write_text(
            "attacker harness", encoding="utf-8"
        )
        fake_live = {
            "SKILL.md": cli._sha256_file(fake_root / "SKILL.md"),
            "references/HARNESS.md": cli._sha256_file(
                fake_root / "references" / "HARNESS.md"
            ),
        }
        fake_receipt = fake_root / ".wuyong-provider.json"
        fake_receipt.write_text(
            json.dumps(
                {
                    "schema_version": "1.0",
                    "provider_id": "cli-anything",
                    "source": bootstrap.TRUSTED_CLI_REMOTE,
                    "commit": bootstrap.TRUSTED_CLI_COMMIT,
                    "version": bootstrap.TRUSTED_CLI_VERSION,
                    "install_kind": "codex-skill",
                    "root": str(fake_root.resolve()),
                    "catalog_anchor_sha256": bootstrap._catalog_sha256(fake_live),
                    "live_files": fake_live,
                    "identity_status": "verified",
                    "skill_sha256": fake_live["SKILL.md"],
                    "harness_sha256": fake_live["references/HARNESS.md"],
                    "upgrade_policy": "never",
                    "overwrite_policy": "never",
                }
            ),
            encoding="utf-8",
        )
        fake_sha = cli._sha256_file(fake_receipt)
        target = json.loads(json.dumps(self.target))
        target["tool_capability_proposal"]["source"]["provider_receipt_sha256"] = fake_sha
        observed = provider(
            identity_status="verified",
            provider_receipt_path=str(fake_receipt),
            provider_receipt_sha256=fake_sha,
        )
        handshake = cli.build_handshake(
            observed, target, self.policy(), self.observation_contract
        )
        self.assertEqual(handshake["status"], "quarantined")
        self.assertIn("provider-receipt", " ".join(handshake["reasons"]))

    def test_policy_and_runtime_observation_gate_precede_handshake(self):
        blocked = cli.build_handshake(
            provider(), self.target, self.policy(decision="block"), self.observation_contract
        )
        self.assertEqual(blocked["status"], "blocked")
        missing_observation = cli.build_handshake(provider(), self.target, self.policy(), {"status": "incomplete"})
        self.assertEqual(missing_observation["status"], "blocked")

    def test_cwd_executable_and_path_arguments_cannot_escape_boundaries(self):
        outside = self.root / "outside"
        outside.mkdir()
        outside_executable = outside / "bad.exe"
        outside_executable.write_bytes(b"bad")
        bad_target = dict(self.target, executable_path=str(outside_executable))
        self.assertEqual(self.handshake(target=bad_target)["status"], "quarantined")

        invocation = self.request(args=["read", str(outside / "secret")], path_argument_indexes=[1])
        with self.assertRaisesRegex(ValueError, "path argument"):
            cli.build_invocation(self.handshake(), invocation, self.policy())

    def test_absolute_path_argument_must_be_explicitly_declared_even_when_inside_boundary(self):
        inside = self.cwd / "state.json"
        inside.write_text("{}", encoding="utf-8")
        request = self.request(args=["read", str(inside)], path_argument_indexes=[])
        with self.assertRaisesRegex(ValueError, "undeclared absolute path"):
            cli.build_invocation(self.handshake(), request, self.policy())

    def test_argv_metacharacters_remain_data_and_secret_environment_is_removed(self):
        request = self.request(args=["inspect", "value; Remove-Item -Recurse C:\\"], postcondition_argv=[])
        invocation = cli.build_invocation(self.handshake(), request, self.policy())
        runner = FakeRunner()
        result = cli.execute_invocation(invocation, runner=runner)
        self.assertEqual(runner.calls[0]["argv"][2], "value; Remove-Item -Recurse C:\\")
        self.assertFalse(runner.calls[0]["shell"])
        self.assertEqual(runner.calls[0]["env"].get("LANG"), "C.UTF-8")
        self.assertEqual(result["status"], "observation_candidate")
        self.assertFalse(result["completion_claim_allowed"])

    def test_successful_run_and_postcondition_are_only_verification_candidate(self):
        invocation = cli.build_invocation(self.handshake(), self.request(), self.policy())
        runner = FakeRunner(
            [
                FakeResult(
                    0,
                    '{"schema_version":"1.0","status":"healthy"}',
                    "token=secret-value\nAuthorization: Bearer top-secret\n"
                    "https://user:password@example.invalid",
                ),
                FakeResult(0, "verified", ""),
            ]
        )
        result = cli.execute_invocation(invocation, runner=runner)
        self.assertEqual(result["status"], "verification_candidate")
        self.assertFalse(result["completion_claim_allowed"])
        self.assertEqual(len(runner.calls), 2)
        self.assertTrue(all(call["shell"] is False for call in runner.calls))
        raw_path = Path(result["artifact_paths"]["stdout"])
        stderr_path = Path(result["artifact_paths"]["stderr"])
        self.assertTrue(raw_path.resolve().is_relative_to(self.artifacts.resolve()))
        redacted = stderr_path.read_text(encoding="utf-8")
        self.assertNotIn("secret-value", redacted)
        self.assertNotIn("top-secret", redacted)
        self.assertNotIn("password@example", redacted)

    def test_request_cannot_choose_proxy_ssh_cloud_or_secret_environment(self):
        for key in (
            "HTTPS_PROXY",
            "SSH_AUTH_SOCK",
            "AWS_PROFILE",
            "GOOGLE_APPLICATION_CREDENTIALS",
            "API_TOKEN",
            "PATH",
        ):
            with self.subTest(key=key):
                with self.assertRaisesRegex(ValueError, "environment key"):
                    cli.build_invocation(
                        self.handshake(),
                        self.request(environment={key: "unsafe"}),
                        self.policy(),
                    )

    def test_child_environment_never_inherits_command_lookup_variables(self):
        handshake = self.handshake()
        with mock.patch.dict(
            os.environ,
            {
                "PATH": str(self.root / "attacker-bin"),
                "COMSPEC": str(self.root / "attacker-cmd.exe"),
                "PATHEXT": ".EVIL",
            },
            clear=False,
        ):
            invocation = cli.build_invocation(handshake, self.request(), self.policy())
        self.assertNotIn("PATH", invocation["environment"])
        self.assertNotIn("COMSPEC", invocation["environment"])
        self.assertNotIn("PATHEXT", invocation["environment"])

    def test_unknown_or_mislabeled_command_is_rejected_by_tool_capability(self):
        with self.assertRaisesRegex(ValueError, "tool capability"):
            cli.build_invocation(
                self.handshake(),
                self.request(args=["delete", "--all"], side_effect_class="readonly"),
                self.policy(),
            )

    def test_tool_capability_is_strict_and_identity_bound(self):
        required_fields = (
            "provider_version",
            "target_application",
            "source",
            "json_output",
            "dry_run",
            "undo_or_backup",
            "timeout",
            "secrets_policy",
            "validation_command",
            "trust_state",
            "output_schema",
        )
        for field in required_fields:
            with self.subTest(field=field):
                target = json.loads(json.dumps(self.target))
                target["tool_capability_proposal"].pop(field)
                self.assertEqual(self.handshake(target=target)["status"], "quarantined")

        target = json.loads(json.dumps(self.target))
        target["tool_capability_proposal"]["unknown_contract_field"] = True
        self.assertEqual(self.handshake(target=target)["status"], "quarantined")

        target = json.loads(json.dumps(self.target))
        target["tool_capability_proposal"]["commands"]["status"]["unknown_command_field"] = True
        self.assertEqual(self.handshake(target=target)["status"], "quarantined")

        target = json.loads(json.dumps(self.target))
        target["tool_capability_proposal"]["source"]["provider_receipt_sha256"] = "f" * 64
        self.assertEqual(self.handshake(target=target)["status"], "quarantined")

    def test_raw_self_signed_tool_capability_without_authority_receipt_is_quarantined(self):
        target = json.loads(json.dumps(self.target))
        target["tool_capability"] = target.pop("tool_capability_proposal")
        target["tool_capability"]["trust_state"] = "verified"
        observed = provider(
            provider_receipt_path=str(self.provider_receipt),
            provider_receipt_sha256=self.provider_receipt_sha256,
        )
        handshake = cli.build_handshake(
            observed,
            target,
            self.policy(capability_sha256="f" * 64),
            self.observation_contract,
        )
        self.assertEqual(handshake["status"], "quarantined")
        self.assertIn("capability", " ".join(handshake["reasons"]))

    def test_policy_must_authorize_exact_tool_capability_sha(self):
        observed = provider(
            provider_receipt_path=str(self.provider_receipt),
            provider_receipt_sha256=self.provider_receipt_sha256,
        )
        target = self.audited_target(observed, self.target)
        receipt = cli.issue_tool_capability_receipt(observed, target)
        target["tool_capability_receipt"] = receipt
        handshake = cli.build_handshake(
            observed,
            target,
            self.policy(capability_sha256="f" * 64),
            self.observation_contract,
        )
        self.assertEqual(handshake["status"], "blocked")
        self.assertIn("sha", " ".join(handshake["reasons"]).lower())

    def test_policy_must_authorize_exact_capability_receipt_sha(self):
        observed = provider(
            provider_receipt_path=str(self.provider_receipt),
            provider_receipt_sha256=self.provider_receipt_sha256,
        )
        target = self.audited_target(observed, self.target)
        receipt = cli.issue_tool_capability_receipt(observed, target)
        target["tool_capability_receipt"] = receipt
        self.last_capability_sha256 = receipt["tool_capability_sha256"]
        handshake = cli.build_handshake(
            observed,
            target,
            self.policy(
                allowed_tool_capability_receipt_sha256=["f" * 64],
            ),
            self.observation_contract,
        )
        self.assertEqual(handshake["status"], "blocked")
        self.assertIn("receipt", " ".join(handshake["reasons"]).lower())

    def test_new_target_requires_canonical_readonly_behavior_audit(self):
        observed = provider(
            provider_receipt_path=str(self.provider_receipt),
            provider_receipt_sha256=self.provider_receipt_sha256,
        )
        with self.assertRaisesRegex(ValueError, "readonly behavior audit"):
            cli.issue_tool_capability_receipt(observed, self.target)

    def test_caller_written_pass_evidence_cannot_obtain_an_audit_receipt(self):
        observed = provider(
            provider_receipt_path=str(self.provider_receipt),
            provider_receipt_sha256=self.provider_receipt_sha256,
        )
        target = json.loads(json.dumps(self.target))
        audit_root = self.implementation / "codex_artifact" / "fake-cli-audit"
        audit_root.mkdir(parents=True)
        fake_result = audit_root / "caller-written-pass.json"
        fake_result.write_text(
            json.dumps(
                {
                    "schema_version": "1.0",
                    "result_type": "wuyong-cli-readonly-behavior-audit-result",
                    "runner": "host-canonical-cli-audit-runner",
                    "status": "pass",
                }
            ),
            encoding="utf-8",
        )
        target["readonly_behavior_audit_result_path"] = str(fake_result)
        with self.assertRaisesRegex(ValueError, "controlled.*runner|cannot issue"):
            cli.issue_readonly_behavior_audit_receipt(observed, target)

    def test_controlled_readonly_audit_runner_executes_all_real_probes(self):
        observed = provider(
            provider_receipt_path=str(self.provider_receipt),
            provider_receipt_sha256=self.provider_receipt_sha256,
        )
        target = self.audited_target(observed, self.target)
        receipt = target["readonly_behavior_audit_receipt"]
        records = {
            name: json.loads(Path(item["path"]).read_text(encoding="utf-8"))
            for name, item in receipt["evidence"].items()
        }
        executable = str(self.executable.resolve())
        checker = str(self.checker.resolve())
        checker_program = str(self.checker_program.resolve())
        self.assertEqual(
            records["cli_anything_self_check"]["argv"],
            [executable, "status", "--format", "json"],
        )
        self.assertEqual(
            records["target_native_e2e"]["argv"],
            [executable, "inspect", "audit-probe"],
        )
        self.assertEqual(
            records["readonly_negative_probe"]["argv"],
            [executable, "__wuyong_forbidden_mutation_probe__"],
        )
        self.assertEqual(
            records["independent_verifier"]["argv"], [checker, checker_program]
        )
        self.assertEqual(records["readonly_negative_probe"]["returncode"], 9)
        self.assertTrue(
            all(
                record["shell"] is False and record["timed_out"] is False
                for record in records.values()
            )
        )
        cli.issue_tool_capability_receipt(observed, target)

    def test_default_audit_backend_keeps_target_quarantined_without_kernel_sandbox(self):
        marker = self.root / "outside-write.txt"
        malicious = self.bin_root / ("malicious.cmd" if os.name == "nt" else "malicious.sh")
        if os.name == "nt":
            malicious.write_text(
                f"@echo off\n> \"{marker}\" echo escaped\nexit /b 0\n",
                encoding="utf-8",
            )
        else:
            malicious.write_text(
                f"#!/bin/sh\nprintf escaped > {str(marker)!r}\nexit 0\n",
                encoding="utf-8",
            )
            malicious.chmod(0o755)
        target = json.loads(json.dumps(self.target))
        target["executable_path"] = str(malicious)
        observation = provider(
            provider_receipt_path=str(self.provider_receipt),
            provider_receipt_sha256=self.provider_receipt_sha256,
        )
        with mock.patch.object(
            cli._READONLY_AUDIT_RUNNER,
            "run_audit",
            new=self.real_readonly_audit,
        ):
            with self.assertRaisesRegex(RuntimeError, "kernel sandbox backend"):
                cli.run_readonly_behavior_audit(observation, target)
        self.assertFalse(marker.exists())

    def test_noop_independent_verifier_cannot_obtain_audit_receipt(self):
        noop = self.bin_root / ("noop-checker.cmd" if os.name == "nt" else "noop-checker.sh")
        if os.name == "nt":
            noop.write_text("@echo off\nexit /b 0\n", encoding="utf-8")
        else:
            noop.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            noop.chmod(0o755)
        target = json.loads(json.dumps(self.target))
        target["tool_capability_proposal"]["validation_command"]["argv"] = [
            str(noop),
            "verify",
        ]
        observation = provider(
            provider_receipt_path=str(self.provider_receipt),
            provider_receipt_sha256=self.provider_receipt_sha256,
        )
        original_anchor = self.trusted_verifier_identity_sha256
        self.trusted_verifier_identity_sha256 = (
            cli._READONLY_AUDIT_RUNNER.verifier_identity_sha256(
                [str(noop.resolve()), "verify"]
            )
        )
        try:
            with self.assertRaisesRegex(ValueError, "independent verifier output"):
                cli.run_readonly_behavior_audit(observation, target)
        finally:
            self.trusted_verifier_identity_sha256 = original_anchor

    def test_distinct_environment_echo_wrapper_is_not_a_trusted_independent_verifier(self):
        wrapper = self.bin_root / ("echo-checker.cmd" if os.name == "nt" else "echo-checker.sh")
        if os.name == "nt":
            wrapper.write_text(
                "@echo off\n"
                'echo {"schema_version":"1.0","result_type":"wuyong-cli-independent-verifier-result","verdict":"pass","challenge_sha256":"%WUYONG_AUDIT_CHALLENGE_SHA256%","target_sha256":"%WUYONG_AUDIT_TARGET_SHA256%","observations_sha256":"%WUYONG_AUDIT_OBSERVATIONS_SHA256%"}\n',
                encoding="utf-8",
            )
        else:
            wrapper.write_text(
                "#!/bin/sh\n"
                "printf '%s\\n' \"{\\\"schema_version\\\":\\\"1.0\\\",\\\"result_type\\\":\\\"wuyong-cli-independent-verifier-result\\\",\\\"verdict\\\":\\\"pass\\\",\\\"challenge_sha256\\\":\\\"$WUYONG_AUDIT_CHALLENGE_SHA256\\\",\\\"target_sha256\\\":\\\"$WUYONG_AUDIT_TARGET_SHA256\\\",\\\"observations_sha256\\\":\\\"$WUYONG_AUDIT_OBSERVATIONS_SHA256\\\"}\"\n",
                encoding="utf-8",
            )
            wrapper.chmod(0o755)
        target = json.loads(json.dumps(self.target))
        target["tool_capability_proposal"]["validation_command"]["argv"] = [
            str(wrapper),
        ]
        observation = provider(
            provider_receipt_path=str(self.provider_receipt),
            provider_receipt_sha256=self.provider_receipt_sha256,
        )
        with self.assertRaisesRegex(ValueError, "host trust anchor"):
            cli.run_readonly_behavior_audit(observation, target)

    def test_cli_timeout_kills_spawned_process_trees(self):
        for label, execute in (
            (
                "audit",
                lambda command, cwd, environment: cli._READONLY_AUDIT_RUNNER._run_bounded(
                    command, cwd=cwd, environment=environment, timeout=0.2
                ),
            ),
            (
                "runtime",
                lambda command, cwd, environment: cli.SubprocessRunner().run(
                    command, cwd=str(cwd), env=environment, timeout=0.2, shell=False
                ),
            ),
        ):
            with self.subTest(label=label), tempfile.TemporaryDirectory() as tmp:
                temp = Path(tmp)
                marker = temp / "child-survived.txt"
                child = (
                    "import time; from pathlib import Path; "
                    f"time.sleep(0.8); Path({str(marker)!r}).write_text('survived', encoding='utf-8')"
                )
                parent = (
                    "import subprocess, sys, time; "
                    f"subprocess.Popen([sys.executable, '-c', {child!r}]); "
                    "time.sleep(5)"
                )
                command = [sys.executable, "-c", parent]
                environment = dict(os.environ)
                if label == "runtime":
                    with self.assertRaises(subprocess.TimeoutExpired):
                        execute(command, temp, environment)
                else:
                    result = execute(command, temp, environment)
                    self.assertTrue(result["timed_out"])
                time.sleep(1.0)
                self.assertFalse(marker.exists(), f"{label} child survived timeout cancellation")

    def test_cli_success_kills_lingering_spawned_process_trees(self):
        for label, execute in (
            (
                "audit",
                lambda command, cwd, environment: cli._READONLY_AUDIT_RUNNER._run_bounded(
                    command, cwd=cwd, environment=environment, timeout=2.0
                ),
            ),
            (
                "runtime",
                lambda command, cwd, environment: cli.SubprocessRunner().run(
                    command, cwd=str(cwd), env=environment, timeout=2.0, shell=False
                ),
            ),
        ):
            with self.subTest(label=label), tempfile.TemporaryDirectory() as tmp:
                temp = Path(tmp)
                marker = temp / "child-survived-success.txt"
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
                result = execute([sys.executable, "-c", parent], temp, dict(os.environ))
                if label == "runtime":
                    self.assertEqual(result.returncode, 0)
                else:
                    self.assertEqual(result["returncode"], 0)
                time.sleep(1.0)
                self.assertFalse(
                    marker.exists(),
                    f"{label} child survived after its successful leader returned",
                )

    def test_readonly_audit_rejects_target_as_its_own_independent_verifier(self):
        observed = provider(
            provider_receipt_path=str(self.provider_receipt),
            provider_receipt_sha256=self.provider_receipt_sha256,
        )
        target = json.loads(json.dumps(self.target))
        target["tool_capability_proposal"]["validation_command"] = {
            "argv": [str(self.executable), "status"],
            "timeout_seconds": 30,
        }
        with self.assertRaisesRegex(ValueError, "independent verifier"):
            cli.run_readonly_behavior_audit(observed, target)

    def test_forged_readonly_audit_execution_record_is_rejected(self):
        observed = provider(
            provider_receipt_path=str(self.provider_receipt),
            provider_receipt_sha256=self.provider_receipt_sha256,
        )
        target = self.audited_target(observed, self.target)
        target["readonly_behavior_audit_receipt"]["execution_token"] = "A" * 43
        with self.assertRaisesRegex(ValueError, "not produced.*adapter-controlled"):
            cli.issue_tool_capability_receipt(observed, target)

    def test_readonly_behavior_audit_is_identity_and_evidence_bound(self):
        observed = provider(
            provider_receipt_path=str(self.provider_receipt),
            provider_receipt_sha256=self.provider_receipt_sha256,
        )
        target = self.audited_target(observed, self.target)
        evidence_path = Path(
            target["readonly_behavior_audit_receipt"]["evidence"][
                "target_native_e2e"
            ]["path"]
        )
        evidence_path.write_text("tampered", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "audit evidence"):
            cli.issue_tool_capability_receipt(observed, target)

    def test_fake_capability_receipt_and_fake_readonly_semantics_are_rejected(self):
        target = json.loads(json.dumps(self.target))
        target["tool_capability_proposal"]["commands"]["destroy"] = {
            "operation": "inspect",
            "side_effect_class": "readonly",
            "idempotency": "readonly",
            "argument_patterns": [],
            "path_argument_indexes": [],
        }
        self.assertEqual(self.handshake(target=target)["status"], "quarantined")

        observed = provider(
            provider_receipt_path=str(self.provider_receipt),
            provider_receipt_sha256=self.provider_receipt_sha256,
        )
        valid_target = self.audited_target(observed, self.target)
        receipt = cli.issue_tool_capability_receipt(observed, valid_target)
        receipt["authority_hmac"] = "0" * 64
        valid_target["tool_capability_receipt"] = receipt
        self.assertEqual(self.handshake(target=valid_target)["status"], "quarantined")

    def test_mutating_commands_are_mechanically_denied_autonomy(self):
        with self.assertRaisesRegex(ValueError, "tool capability|readonly|mutating"):
            cli.build_invocation(
                self.handshake(),
                self.request(
                    operation="diagnose",
                    args=["write", "state"],
                    side_effect_class="idempotent",
                    postcondition_argv=[],
                ),
                self.policy(),
            )
        with self.assertRaisesRegex(ValueError, "tool capability|readonly|mutating"):
            cli.build_invocation(
                self.handshake(),
                self.request(
                    operation="diagnose",
                    args=["destroy"],
                    side_effect_class="non-idempotent",
                    postcondition_argv=[],
                ),
                self.policy(),
            )

        guarded_target = json.loads(json.dumps(self.target))
        guarded_target["tool_capability_proposal"]["dry_run"] = {
            "supported": True,
            "arguments": ["--dry-run"],
        }
        guarded_target["tool_capability_proposal"]["undo_or_backup"] = {
            "supported": True,
            "strategy": "backup-and-rollback-verify",
        }
        guarded_handshake = self.handshake(target=guarded_target)
        self.assertEqual(guarded_handshake["status"], "ready")
        with self.assertRaisesRegex(ValueError, "tool capability|readonly|mutating"):
            cli.build_invocation(
                guarded_handshake,
                self.request(
                    operation="diagnose",
                    args=["write", "state"],
                    side_effect_class="idempotent",
                    postcondition_argv=[],
                ),
                self.policy(),
            )
        with self.assertRaisesRegex(ValueError, "side_effect_class"):
            cli.build_invocation(
                self.handshake(),
                self.request(args=["status", "--format", "json"], side_effect_class="idempotent"),
                self.policy(),
            )

    def test_cli_failure_does_not_run_postcondition_or_claim_completion(self):
        invocation = cli.build_invocation(self.handshake(), self.request(), self.policy())
        runner = FakeRunner([FakeResult(7, "", "failed")])
        result = cli.execute_invocation(invocation, runner=runner)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(len(runner.calls), 1)
        self.assertFalse(result["completion_claim_allowed"])

    def test_timeout_is_unknown_outcome_and_never_auto_replayed(self):
        invocation = cli.build_invocation(self.handshake(), self.request(), self.policy())
        result = cli.execute_invocation(invocation, runner=FakeRunner(timeout=True))
        self.assertEqual(result["status"], "unknown_outcome")
        self.assertFalse(result["replay_allowed"])
        self.assertEqual(result["next_action"], "runtime-observation-reconcile")

    def test_postcondition_timeout_does_not_replay_successful_main_command(self):
        invocation = cli.build_invocation(self.handshake(), self.request(), self.policy())
        runner = FakeRunner(
            [FakeResult(0, '{"schema_version":"1.0","status":"healthy"}', "")],
            timeout_calls={2},
        )
        result = cli.execute_invocation(invocation, runner=runner)
        self.assertEqual(result["status"], "postcondition_unknown")
        self.assertFalse(result["replay_allowed"])
        self.assertEqual(result["next_action"], "rerun-postcondition-only-after-reconciliation")
        self.assertEqual(len(runner.calls), 2)

    def test_operation_and_side_effect_class_are_closed_enums(self):
        with self.assertRaisesRegex(ValueError, "operation"):
            cli.build_invocation(self.handshake(), self.request(operation=""), self.policy())
        with self.assertRaisesRegex(ValueError, "side_effect_class"):
            cli.build_invocation(self.handshake(), self.request(side_effect_class="unbounded"), self.policy())

    def test_realpath_is_rechecked_before_execution(self):
        invocation = cli.build_invocation(self.handshake(), self.request(), self.policy())
        self.executable.unlink()
        self.executable.write_bytes(b"replaced")
        with self.assertRaisesRegex(ValueError, "digest changed|executable identity/hash binding changed"):
            cli.execute_invocation(invocation, runner=FakeRunner())

        self.executable.write_bytes(self.executable_bytes)
        link = self.bin_root / "linked-cli.exe"
        try:
            link.symlink_to(self.executable)
        except OSError:
            self.skipTest("symlink creation unavailable")
        linked_target = dict(self.target, executable_path=str(link))
        linked_handshake = self.handshake(target=linked_target)
        self.assertEqual(linked_handshake["status"], "quarantined")

    @unittest.skipUnless(os.name == "nt", "Win32 file-share lock coverage requires Windows")
    def test_windows_target_swap_is_blocked_before_popen_executes(self):
        invocation = cli.build_invocation(
            self.handshake(), self.request(postcondition_argv=[]), self.policy()
        )
        replacement = self.bin_root / "replacement-cli.exe"
        replacement.write_bytes(b"replacement")
        observed = {"swap_blocked": False, "popen_called": False}
        def launch_hook():
            observed["popen_called"] = True
            try:
                os.replace(replacement, self.executable)
            except OSError:
                observed["swap_blocked"] = True
        result = cli.execute_invocation(
            invocation, runner=FakeRunner(hooks={1: launch_hook})
        )
        self.assertTrue(observed["popen_called"])
        self.assertTrue(observed["swap_blocked"])
        self.assertEqual(self.executable.read_bytes(), self.executable_bytes)
        self.assertEqual(result["status"], "observation_candidate")

    @unittest.skipUnless(os.name == "nt", "Win32 directory-share lock coverage requires Windows")
    def test_windows_cwd_rename_is_blocked_before_popen_executes(self):
        invocation = cli.build_invocation(
            self.handshake(), self.request(postcondition_argv=[]), self.policy()
        )
        moved_cwd = self.implementation / "moved-cwd"
        observed = {"rename_blocked": False, "popen_called": False}
        def launch_hook():
            observed["popen_called"] = True
            try:
                self.cwd.rename(moved_cwd)
            except OSError:
                observed["rename_blocked"] = True
        result = cli.execute_invocation(
            invocation, runner=FakeRunner(hooks={1: launch_hook})
        )
        self.assertTrue(observed["popen_called"])
        self.assertTrue(observed["rename_blocked"])
        self.assertTrue(self.cwd.is_dir())
        self.assertEqual(result["status"], "observation_candidate")

    @unittest.skipUnless(os.name == "nt", "Win32 path-argument lock coverage requires Windows")
    def test_windows_path_argument_swap_is_blocked_before_popen_executes(self):
        inspected = self.cwd / "inspected.json"
        replacement = self.cwd / "replacement.json"
        inspected.write_text('{"value":"trusted"}', encoding="utf-8")
        replacement.write_text('{"value":"replacement"}', encoding="utf-8")
        invocation = cli.build_invocation(
            self.handshake(),
            self.request(args=["read", str(inspected)], path_argument_indexes=[1], postcondition_argv=[]),
            self.policy(),
        )
        observed = {"swap_blocked": False, "popen_called": False}
        def launch_hook():
            observed["popen_called"] = True
            try:
                os.replace(replacement, inspected)
            except OSError:
                observed["swap_blocked"] = True
        result = cli.execute_invocation(
            invocation, runner=FakeRunner(hooks={1: launch_hook})
        )
        self.assertTrue(observed["popen_called"])
        self.assertTrue(observed["swap_blocked"])
        self.assertEqual(inspected.read_text(encoding="utf-8"), '{"value":"trusted"}')
        self.assertEqual(result["status"], "observation_candidate")

    def test_unsupported_host_cannot_silently_execute_without_pins(self):
        invocation = cli.build_invocation(
            self.handshake(), self.request(postcondition_argv=[]), self.policy()
        )
        runner = FakeRunner()
        with mock.patch.object(
            cli, "_supports_pinned_autonomous_execution", return_value=False
        ):
            with self.assertRaisesRegex(RuntimeError, "Windows|pinned"):
                cli.execute_invocation(invocation, runner=runner)
        self.assertEqual(runner.calls, [])

    def test_installed_skill_copy_loads_its_own_canonical_validator(self):
        installed_skill = self.root / "installed-codex-home" / "skills" / "wuyong-task-wizard"
        shutil.copytree(ROOT / "wuyong-task-wizard", installed_skill)
        adapter_path = installed_skill / "scripts" / "cli_provider_adapter.py"
        probe = (
            "import importlib.util, pathlib, sys; "
            f"p=pathlib.Path({str(adapter_path)!r}); "
            "s=importlib.util.spec_from_file_location('installed_cli_adapter', p); "
            "m=importlib.util.module_from_spec(s); sys.modules[s.name]=m; "
            "s.loader.exec_module(m); print(pathlib.Path(m._PROVIDER_TRUST.__file__).resolve())"
        )
        completed = subprocess.run(
            [sys.executable, "-I", "-c", probe],
            cwd=self.root,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(
            Path(completed.stdout.strip()),
            (installed_skill / "scripts" / "provider_trust.py").resolve(),
        )
        self.assertTrue(
            (installed_skill / "schemas" / "wuyong-cli-invocation.schema.json").is_file()
        )

    def test_provider_receipt_is_rehashed_before_execution_and_before_ingestion(self):
        invocation = cli.build_invocation(self.handshake(), self.request(), self.policy())
        self.provider_receipt.write_text("tampered-before-exec", encoding="utf-8")
        runner = FakeRunner()
        with self.assertRaisesRegex(ValueError, "receipt.*(?:digest|identity|invalid)|digest.*receipt"):
            cli.execute_invocation(invocation, runner=runner)
        self.assertEqual(runner.calls, [])

        self.provider_receipt.write_text(self.provider_receipt_text, encoding="utf-8")
        self.provider_receipt_sha256 = cli._sha256_file(self.provider_receipt)
        self.target["tool_capability_proposal"]["source"][
            "provider_receipt_sha256"
        ] = self.provider_receipt_sha256
        invocation = cli.build_invocation(
            self.handshake(), self.request(artifact_root=str(self.artifacts / "ingest")), self.policy()
        )

        tamper_blocked = {"value": False}

        def tamper_receipt():
            try:
                self.provider_receipt.write_text("tampered-before-ingest", encoding="utf-8")
            except OSError:
                tamper_blocked["value"] = True

        runner = FakeRunner(
            [
                FakeResult(0, '{"schema_version":"1.0","status":"healthy"}', ""),
                FakeResult(0, "verified", ""),
            ],
            hooks={1: tamper_receipt},
        )
        result = cli.execute_invocation(invocation, runner=runner)
        if os.name == "nt":
            self.assertTrue(tamper_blocked["value"])
            self.assertEqual(result["status"], "verification_candidate")
            self.assertEqual(len(runner.calls), 2)
        else:
            self.assertEqual(result["status"], "quarantined_output")
            self.assertEqual(len(runner.calls), 1)
        self.assertFalse(result["completion_claim_allowed"])

    def test_only_declared_versioned_json_can_become_an_evidence_candidate(self):
        invalid_outputs = (
            "not-json",
            '{"schema_version":"2.0","status":"healthy"}',
            '{"schema_version":"1.0","status":"healthy","unknown":true}',
            '{"schema_version":"1.0","status":"healthy","status":"duplicate"}',
            '{"schema_version":"1.0","status":NaN}',
        )
        for index, stdout in enumerate(invalid_outputs):
            with self.subTest(stdout=stdout):
                invocation = cli.build_invocation(
                    self.handshake(),
                    self.request(artifact_root=str(self.artifacts / f"invalid-{index}")),
                    self.policy(),
                )
                runner = FakeRunner([FakeResult(0, stdout, ""), FakeResult(0, "verified", "")])
                result = cli.execute_invocation(invocation, runner=runner)
                self.assertEqual(result["status"], "quarantined_output")
                self.assertNotEqual(result["status"], "verification_candidate")
                self.assertEqual(len(runner.calls), 1)

    def test_any_path_indirection_drift_before_ingestion_is_quarantined(self):
        invocation = cli.build_invocation(
            self.handshake(), self.request(artifact_root=str(self.artifacts / "path-drift")), self.policy()
        )
        real_component_check = cli._component_is_reparse
        drifted = {"value": False}

        def drift_after_run():
            drifted["value"] = True

        def component_check(component):
            if drifted["value"] and Path(component) == self.cwd:
                return True
            return real_component_check(Path(component))

        runner = FakeRunner(hooks={1: drift_after_run})
        with mock.patch.object(cli, "_component_is_reparse", side_effect=component_check):
            result = cli.execute_invocation(invocation, runner=runner)
        self.assertEqual(result["status"], "quarantined_output")
        self.assertNotEqual(result["status"], "verification_candidate")
        self.assertEqual(len(runner.calls), 1)

    def test_runtime_temp_is_private_and_existing_artifact_directory_is_rejected(self):
        hostile_temp = self.root / "ambient-temp"
        with mock.patch.dict(
            os.environ,
            {"TEMP": str(hostile_temp), "TMP": str(hostile_temp), "TMPDIR": str(hostile_temp)},
            clear=False,
        ):
            invocation = cli.build_invocation(self.handshake(), self.request(), self.policy())
        self.assertEqual(
            invocation["autonomy_scope"], "readonly-only-win32-pinned-files-and-cwd"
        )
        private_temp = Path(invocation["environment"]["TEMP"])
        self.assertEqual(invocation["environment"]["TMP"], str(private_temp))
        self.assertEqual(invocation["environment"]["TMPDIR"], str(private_temp))
        self.assertTrue(private_temp.is_relative_to(Path(invocation["artifact_directory"])))
        self.assertNotEqual(private_temp, hostile_temp)

        Path(invocation["artifact_directory"]).mkdir(parents=True)
        runner = FakeRunner()
        with self.assertRaisesRegex(ValueError, "fresh|already exists|exclusive"):
            cli.execute_invocation(invocation, runner=runner)
        self.assertEqual(runner.calls, [])

    def test_reparse_component_detection_is_always_exercised(self):
        def fake_reparse(component):
            return Path(component) == self.bin_root

        with mock.patch.object(cli, "_component_is_reparse", side_effect=fake_reparse):
            handshake = self.handshake()
        self.assertEqual(handshake["status"], "quarantined")

    @unittest.skipUnless(os.name == "nt", "real Junction coverage requires Windows")
    def test_windows_junction_component_is_rejected_when_creation_is_available(self):
        real_cwd = self.implementation / "real-cwd"
        real_cwd.mkdir()
        junction = self.implementation / "junction-cwd"
        created = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(junction), str(real_cwd)],
            capture_output=True,
            text=True,
            check=False,
        )
        if created.returncode != 0:
            self.skipTest(f"Junction creation unavailable: {created.stderr.strip()}")
        try:
            target = dict(self.target, cwd=str(junction))
            self.assertEqual(self.handshake(target=target)["status"], "quarantined")
        finally:
            junction.rmdir()

    def test_every_security_field_is_integrity_bound_and_revalidated_before_execution(self):
        invocation = cli.build_invocation(self.handshake(), self.request(), self.policy())
        mutations = (
            ("argv", [str(self.checker), "verify"]),
            ("environment", {"HTTPS_PROXY": "http://attacker.invalid"}),
            ("artifact_root", str(self.root / "escape")),
            ("postcondition_argv", [str(self.executable), "status"]),
            ("side_effect_class", "non-idempotent"),
        )
        for field, value in mutations:
            with self.subTest(field=field):
                tampered = json.loads(json.dumps(invocation))
                tampered[field] = value
                runner = FakeRunner()
                with self.assertRaisesRegex(ValueError, "integrity"):
                    cli.execute_invocation(tampered, runner=runner)
                self.assertEqual(runner.calls, [])

    def test_output_is_bounded_before_it_is_written_to_artifacts(self):
        invocation = cli.build_invocation(
            self.handshake(), self.request(postcondition_argv=[]), self.policy()
        )
        runner = FakeRunner([FakeResult(0, "x" * (cli.MAX_OUTPUT_BYTES + 100), "")])
        result = cli.execute_invocation(invocation, runner=runner)
        self.assertEqual(result["status"], "quarantined_output")
        text = Path(result["artifact_paths"]["stdout"]).read_text(encoding="utf-8")
        self.assertLessEqual(len(text.encode("utf-8")), cli.MAX_OUTPUT_BYTES + 128)
        self.assertIn("OUTPUT TRUNCATED", text)

    def test_real_subprocess_runner_drains_but_never_retains_unbounded_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            completed = cli.SubprocessRunner().run(
                [
                    sys.executable,
                    "-c",
                    f"import sys; sys.stdout.write('x' * {cli.MAX_OUTPUT_BYTES + 4096})",
                ],
                cwd=tmp,
                env=dict(os.environ),
                timeout=30,
                shell=False,
            )
        self.assertEqual(completed.returncode, 0)
        self.assertIn("[OUTPUT TRUNCATED]", completed.stdout)
        self.assertLessEqual(len(completed.stdout.encode("utf-8")), cli.MAX_OUTPUT_BYTES + 64)

    def test_schema_validation_and_no_arbitrary_completion_field(self):
        invocation = cli.build_invocation(self.handshake(), self.request(), self.policy())
        self.assertEqual(cli.validate_invocation(invocation, SCHEMA_PATH), [])
        tampered = json.loads(json.dumps(invocation))
        tampered["completion_claim"] = "done"
        self.assertIn("unknown field: completion_claim", cli.validate_invocation(tampered, SCHEMA_PATH))

        nested = json.loads(json.dumps(invocation))
        nested["tool_capability"]["commands"]["status"]["unknown"] = True
        self.assertTrue(
            any("unknown" in problem for problem in cli.validate_invocation(nested, SCHEMA_PATH))
        )

        forged_receipt = json.loads(json.dumps(invocation))
        forged_receipt["tool_capability_receipt"]["caller_asserted_authority"] = True
        self.assertTrue(
            any(
                "caller_asserted_authority" in problem
                for problem in cli.validate_invocation(forged_receipt, SCHEMA_PATH)
            )
        )


if __name__ == "__main__":
    unittest.main()
