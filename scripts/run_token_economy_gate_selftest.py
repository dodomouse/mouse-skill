#!/usr/bin/env python3
"""Selftest for token_economy_gate."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import token_economy_gate as gate


SCRIPT = Path(__file__).resolve().parent / "token_economy_gate.py"
SECRET = "fixture-secret-token-must-not-leak"


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def run_cli(command: str, *extra: str) -> dict:
    completed = subprocess.run(
        [sys.executable, str(SCRIPT), "--command", command, *extra],
        check=True,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    value = json.loads(completed.stdout)
    assert_true(isinstance(value, dict), "CLI output must be a JSON object")
    return value


def assert_no_runtime_side_effects(result: dict) -> None:
    assert_true(result["network"] == "not-used", "gate must not use network")
    assert_true(result["telemetry"] == "disabled", "gate must disable telemetry")
    assert_true(result["raw_artifact_body_read"] is False, "gate must not read raw artifacts")
    assert_true(result["no_hook_install"] is True, "gate must not install hooks")


def run_selftest() -> dict:
    cases: list[str] = []

    for command in (
        "pytest -q",
        "npm install",
        "git diff --stat",
        "find codex_artifact -type f",
    ):
        result = gate.evaluate_token_economy_gate(command=command, artifact_root="ARTIFACT_ROOT")
        assert_true(result["compression_required"] is True, f"{command} should require compression")
        assert_true(result["raw_artifact_required"] is True, f"{command} should require raw artifact")
        assert_true(result["preserve_error_output"] is True, "error fidelity must be default true")
        assert_no_runtime_side_effects(result)
    cases.append("noisy-command-compression-required")

    npm_result = gate.evaluate_token_economy_gate(command="npm install", artifact_root="ARTIFACT_ROOT")
    assert_true(
        npm_result["recommended_wrapper"] in {"manual-policy-required", "suggested"},
        "mutating command must not auto-enable wrapper",
    )
    cases.append("mutating-command-manual-policy")

    secret_result = run_cli(f"pytest --token {SECRET}", "--artifact-root", "ARTIFACT_ROOT")
    serialized = json.dumps(secret_result, ensure_ascii=False, sort_keys=True)
    assert_true(SECRET not in serialized, "secret-looking command leaked")
    assert_true("[REDACTED]" in serialized, "secret command was not redacted")
    cases.append("secret-command-redacted")

    small_result = run_cli("pwd")
    assert_true(small_result["compression_required"] is False, "small command should not require compression")
    assert_true(small_result["recommended_wrapper"] == "not_needed", "small command wrapper should be not_needed")
    cases.append("unknown-small-not-needed")

    stable_a = run_cli("git diff --stat", "--artifact-root", "ARTIFACT_ROOT")
    stable_b = run_cli("git diff --stat", "--artifact-root", "ARTIFACT_ROOT")
    assert_true(
        json.dumps(stable_a, ensure_ascii=False, sort_keys=True)
        == json.dumps(stable_b, ensure_ascii=False, sort_keys=True),
        "JSON output must be stable",
    )
    cases.append("stable-json")

    blocked = run_cli("git diff --stat")
    assert_true(blocked["blocked_reason"] == "artifact_root_missing_for_required_raw_output", "missing artifact root reason")
    cases.append("missing-artifact-root-reason")

    print(json.dumps({"status": "pass", "cases": cases}, ensure_ascii=False, indent=2, sort_keys=True))
    return {"status": "pass", "cases": cases}


if __name__ == "__main__":
    run_selftest()
