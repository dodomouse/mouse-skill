#!/usr/bin/env python3
"""Selftest for the Observation Intake Layer."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import context_observation_intake as intake


FIXTURE_ROOT = Path(__file__).resolve().parent.parent / "selftests" / "context-observation-fixtures"


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def all_text(root: Path) -> str:
    chunks: list[str] = []
    if not root.exists():
        return ""
    for path in sorted(root.rglob("*")):
        if path.is_file():
            chunks.append(path.read_text(encoding="utf-8", errors="replace"))
    return "\n".join(chunks)


def run_selftest() -> dict:
    cases: list[str] = []
    with tempfile.TemporaryDirectory(prefix="context-intake-") as tmp:
        root = Path(tmp)
        artifact_root = root / "artifact"
        context_root = root / "context"
        source_root = root / "source"
        source_root.mkdir()

        git_raw = source_root / "git-output.txt"
        git_raw.write_text((FIXTURE_ROOT / "git-transfer-output.txt").read_text(encoding="utf-8"), encoding="utf-8")
        git_result = intake.intake_observation(
            command="git clone https://example.test/repo",
            artifact_root=artifact_root,
            context_root=context_root,
            raw_output_file=str(git_raw),
            observation_id="git-clone",
        )
        assert_true(git_result["status"] == "compressed", "git intake should compress")
        assert_true(Path(git_result["artifact_link"]).exists(), "raw output artifact missing")
        assert_true(Path(git_result["compressed_observation"]).exists(), "compressed observation missing")
        assert_true(Path(git_result["runtime_output_ledger"]).exists(), "runtime output ledger missing")
        artifact_text = all_text(artifact_root)
        context_text = all_text(context_root)
        assert_true("Receiving objects: 50%" in artifact_text, "raw output did not land in artifact root")
        assert_true("Receiving objects: 50%" not in context_text, "raw output leaked into context root")
        assert_true("artifact_link" in context_text, "compressed context is missing artifact link")
        cases.append("raw-artifact-compressed-context-routing")

        ledger_line = Path(git_result["runtime_output_ledger"]).read_text(encoding="utf-8").splitlines()[-1]
        ledger = json.loads(ledger_line)
        assert_true(ledger["command"] == "git clone https://example.test/repo", "ledger command missing")
        assert_true(ledger["original_length"] > ledger["compressed_length"], "ledger length compression missing")
        assert_true(ledger["compression_status"] == "compressed", "ledger compression status missing")
        assert_true("seed_git_transfer_noise" in ledger["applied_rules"], "ledger applied rule missing")
        assert_true(ledger["artifact_link"] == git_result["artifact_link"], "ledger artifact link mismatch")
        assert_true(ledger["missing_full_output_warning"] is True, "ledger warning missing")
        cases.append("runtime-output-ledger-fields")

        secret_raw = source_root / "secret-output.txt"
        secret_raw.write_text((FIXTURE_ROOT / "secret-output.txt").read_text(encoding="utf-8"), encoding="utf-8")
        secret_result = intake.intake_observation(
            command="curl --token fake_fixture_token",
            artifact_root=artifact_root,
            context_root=context_root,
            raw_output_file=str(secret_raw),
            observation_id="secret-output",
        )
        assert_true(secret_result["status"] == "not_needed", "small secret fixture should be sanitized and recorded")
        combined_after_secret = all_text(artifact_root) + "\n" + all_text(context_root)
        assert_true("fake_fixture_token" not in combined_after_secret, "token leaked")
        assert_true("fake_fixture_cookie" not in combined_after_secret, "cookie leaked")
        assert_true("fake_fixture_password" not in combined_after_secret, "password leaked")
        assert_true("fake_fixture_private_key" not in combined_after_secret, "private key leaked")
        cases.append("secret-redaction-artifact-and-context")

        pytest_raw = source_root / "pytest-failure-output.txt"
        pytest_raw.write_text((FIXTURE_ROOT / "pytest-failure-output.txt").read_text(encoding="utf-8"), encoding="utf-8")
        pytest_result = intake.intake_observation(
            command="pytest -q",
            artifact_root=artifact_root,
            context_root=context_root,
            raw_output_file=str(pytest_raw),
            observation_id="pytest-failure",
        )
        pytest_context = Path(pytest_result["compressed_observation"]).read_text(encoding="utf-8")
        assert_true(pytest_result["status"] == "preserved_due_to_error", "error signal should be preserved")
        assert_true("AssertionError" in pytest_context, "error detail missing from compressed observation")
        assert_true("fake_fixture_secret" not in pytest_context, "error context leaked secret")
        cases.append("preserve-error-signal")

        huge_raw = source_root / "huge-unknown-output.txt"
        huge_raw.write_text("\n".join(f"line-{idx:04d} {'x' * 80}" for idx in range(100)), encoding="utf-8")
        huge_result = intake.intake_observation(
            command="custom-tool --dump",
            artifact_root=artifact_root,
            context_root=context_root,
            raw_output_file=str(huge_raw),
            observation_id="huge-unknown",
            threshold=3000,
        )
        assert_true(huge_result["status"] == "blocked", "uncovered big output should block context write")
        assert_true(huge_result["uncovered_big_output"] is True, "uncovered signal missing")
        assert_true(huge_result["compressed_observation"] == "", "blocked huge output should not write context")
        assert_true((artifact_root / "raw-output" / "huge-unknown.txt").exists(), "blocked raw artifact missing")
        assert_true("line-0050" not in all_text(context_root), "blocked huge raw output leaked into context")
        cases.append("uncovered-big-output-blocks-context")

        blocked = intake.intake_observation(
            command="git status",
            artifact_root="",
            context_root=context_root,
            raw_output_file=str(git_raw),
            observation_id="missing-artifact-root",
        )
        assert_true(blocked["status"] == "blocked", "missing artifact root should block")
        assert_true("--artifact-root" in blocked["blocked_reason"], "missing artifact root reason absent")
        cases.append("artifact-root-required")

    return {"status": "PASS", "checked_cases": cases, "problems": []}


def main() -> int:
    result = run_selftest()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
