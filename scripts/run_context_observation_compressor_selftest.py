#!/usr/bin/env python3
"""Selftest for deterministic observational context compressor."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import context_observation_compressor as compressor


FIXTURE_ROOT = Path(__file__).resolve().parent.parent / "selftests" / "context-observation-fixtures"
ARTIFACT_LINK = "ARTIFACT_ROOT/run-1/raw-output/observation.txt"


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def run_selftest() -> dict:
    cases: list[str] = []
    with tempfile.TemporaryDirectory(prefix="context-compressor-") as tmp:
        root = Path(tmp)

        error_text = "\x1b[31mTraceback (most recent call last):\x1b[0m\nValueError: boom\nsecret line marker\n"
        error_result = compressor.compress_observation(error_text, "python test.py", artifact_link=ARTIFACT_LINK)
        assert_true(error_result.status == "preserved_due_to_error", "error output must be preserved")
        assert_true("ValueError: boom" in error_result.output, "error detail was lost")
        assert_true(error_result.compression_strategy == "failure_focus", "error output should use failure_focus")
        assert_true(error_result.missing_full_output_warning is False, "small preserved error should not require warning")
        cases.append("error-preserved")

        traceback_text = "\n".join(
            [
                "Traceback (most recent call last):",
                '  File "app/main.py", line 14, in main',
                "    run(password=fake_fixture_password)",
                '  File "app/service.py", line 8, in run',
                "    raise RuntimeError('boom')",
                "RuntimeError: boom token=fake_fixture_token",
            ]
        )
        traceback_result = compressor.compress_observation(
            traceback_text,
            "python app/main.py --token fake_fixture_token",
            artifact_link=ARTIFACT_LINK,
        )
        assert_true(traceback_result.status == "preserved_due_to_error", "traceback should be preserved")
        assert_true('File "app/main.py", line 14, in main' in traceback_result.output, "traceback key frame lost")
        assert_true("RuntimeError: boom" in traceback_result.output, "exception line lost")
        assert_true("fake_fixture_password" not in traceback_result.output, "traceback password leaked")
        assert_true("fake_fixture_token" not in traceback_result.output, "traceback token leaked")
        cases.append("traceback-key-frame-redacted")

        git_noise = (FIXTURE_ROOT / "git-transfer-output.txt").read_text(encoding="utf-8")
        git_result = compressor.compress_observation(
            git_noise,
            "git clone https://example.test/repo",
            artifact_link=ARTIFACT_LINK,
        )
        assert_true(git_result.status == "compressed", "git progress should be compressed")
        assert_true("seed_git_transfer_noise" in git_result.applied_rules, "git rule did not apply")
        assert_true("HEAD is now at abc123 ready" in git_result.output, "git final state missing")
        assert_true(git_result.command_family == "git", "git command taxonomy missing")
        assert_true(git_result.compression_strategy in {"state-machine", "text-filter"}, "git strategy missing")
        cases.append("git-compressed")

        missing_link_result = compressor.compress_observation(git_noise, "git clone https://example.test/repo")
        assert_true(missing_link_result.status == "blocked", "missing artifact link must block context sync")
        assert_true("artifact_link required" in missing_link_result.blocked_reason, "missing link reason absent")
        assert_true("Receiving objects: 50%" not in missing_link_result.output, "blocked output leaked raw body")
        assert_true(missing_link_result.context_write_allowed is False, "missing artifact link must block context write")
        missing_markdown = compressor.result_to_markdown(missing_link_result)
        assert_true("completion_evidence_allowed: false" in missing_markdown, "missing artifact link cannot be completion evidence")
        cases.append("artifact-link-required")

        pip_text = "\n".join(
            ["Collecting demo"]
            + [f"Downloading demo-{i}.whl" for i in range(60)]
            + ["Installing collected packages: demo", "Successfully installed demo-1.0.0"]
        )
        pip_result = compressor.compress_observation(
            pip_text,
            "python -m pip install demo",
            artifact_link=ARTIFACT_LINK,
        )
        assert_true(pip_result.status == "compressed", "pip install should be compressed")
        assert_true(pip_result.risk_level == "low", "pip success should be low risk")
        assert_true(pip_result.content_type == "terminal_output", "pip content type missing")
        assert_true("Successfully installed demo-1.0.0" in pip_result.output, "pip success line missing")
        cases.append("pip-success-kept")

        npm_text = "\n".join(
            ["added 141 packages, and audited 142 packages in 5s"]
            + [f"npm timing idealTree:{idx} Completed in {idx}ms" for idx in range(80)]
            + ["found 0 vulnerabilities"]
        )
        npm_result = compressor.compress_observation(
            npm_text,
            "npm install",
            artifact_link=ARTIFACT_LINK,
        )
        assert_true(npm_result.status == "compressed", "npm install output should be compressed")
        assert_true(npm_result.risk_level == "low", "npm success should be low risk")
        assert_true("found 0 vulnerabilities" in npm_result.output, "npm final state missing")
        cases.append("npm-install-compressible")

        pytest_pass = "\n".join(
            ["============================= test session starts ============================="]
            + [f"tests/test_demo.py::{idx:03d} PASSED" for idx in range(80)]
            + ["80 passed in 2.31s"]
        )
        pytest_pass_result = compressor.compress_observation(
            pytest_pass,
            "pytest -q",
            artifact_link=ARTIFACT_LINK,
        )
        assert_true(pytest_pass_result.status == "compressed", "pytest pass output should be compressed")
        assert_true(pytest_pass_result.content_type == "test_output", "pytest pass content type missing")
        assert_true(pytest_pass_result.risk_level == "low", "pytest pass should be low risk")
        cases.append("pytest-pass-compressible")

        pytest_fail = (FIXTURE_ROOT / "pytest-failure-output.txt").read_text(encoding="utf-8")
        pytest_result = compressor.compress_observation(pytest_fail, "pytest -q", artifact_link=ARTIFACT_LINK)
        assert_true(pytest_result.status == "preserved_due_to_error", "pytest failure must be preserved")
        assert_true("AssertionError" in pytest_result.output, "pytest assertion was lost")
        assert_true("tests/test_demo.py::test_demo" in pytest_result.output, "pytest failed test name lost")
        assert_true("fake_fixture_secret" not in pytest_result.output, "pytest secret was not redacted")
        cases.append("pytest-failure-preserved")

        success_and_error = "\n".join(
            [
                "Successfully installed demo-1.0.0",
                "ERROR: failed to build wheel for demo",
                "ModuleNotFoundError: No module named 'demo'",
            ]
        )
        success_error_result = compressor.compress_observation(
            success_and_error,
            "python -m pip install demo",
            artifact_link=ARTIFACT_LINK,
        )
        assert_true(success_error_result.status == "preserved_due_to_error", "success marker must not mask error")
        assert_true("failed to build wheel" in success_error_result.output, "pip error was masked")
        assert_true("ModuleNotFoundError" in success_error_result.output, "module error was masked")
        cases.append("match-output-unless-error")

        noisy_error = "\n".join(
            ["build start"]
            + [f"progress line {idx:03d} {'x' * 60}" for idx in range(90)]
            + [
                "src/app.ts(12,7): error TS2322: Type 'string' is not assignable to type 'number'.",
                "AssertionError: expected ready state",
            ]
            + [f"tail noise {idx:03d}" for idx in range(80)]
        )
        noisy_error_result = compressor.compress_observation(
            noisy_error,
            "custom-build",
            threshold=1200,
            artifact_link=ARTIFACT_LINK,
        )
        assert_true(noisy_error_result.status == "preserved_due_to_error", "huge error should preserve failure")
        assert_true(noisy_error_result.compression_strategy == "failure_focus", "huge error should use failure_focus")
        assert_true(noisy_error_result.missing_full_output_warning is True, "huge error should warn about full output")
        assert_true("TS2322" in noisy_error_result.output, "TS error code lost in failure_focus")
        assert_true("AssertionError" in noisy_error_result.output, "assertion lost in failure_focus")
        assert_true("progress line 040" not in noisy_error_result.output, "failure_focus retained too much noise")
        cases.append("huge-error-failure-focus")

        secret_text = (FIXTURE_ROOT / "secret-output.txt").read_text(encoding="utf-8")
        secret_result = compressor.compress_observation(
            secret_text,
            "curl --token fake_fixture_token",
            artifact_link=ARTIFACT_LINK,
        )
        assert_true("fake_fixture_token" not in secret_result.output, "authorization token leaked")
        assert_true("fake_fixture_password@db" not in secret_result.output, "database password leaked")
        assert_true("fake_fixture_api_key" not in secret_result.output, "api key leaked")
        assert_true("fake_fixture_private_key" not in secret_result.output, "private key leaked")
        assert_true("fake_fixture_token" not in secret_result.command, "command token leaked")
        cases.append("sensitive-output-redacted")

        diff_payload = "\n".join(
            [
                "diff --git a/app.py b/app.py",
                "index 1111111..2222222 100644",
                "--- a/app.py",
                "+++ b/app.py",
                "@@ -1,3 +1,3 @@",
                "-password = 'do-not-copy-this-raw-diff-secret'",
                "+password = 'redacted'",
            ]
        )
        diff_result = compressor.compress_observation(
            diff_payload,
            "git diff",
            artifact_link=ARTIFACT_LINK,
        )
        assert_true(diff_result.content_type == "diff_patch", "diff content type missing")
        assert_true(diff_result.status == "indexed_without_compression", "diff must be indexed only")
        assert_true(diff_result.recall_required is True, "diff must require recall")
        assert_true("forbidden" in diff_result.forbidden_compression_reason, "diff forbidden reason missing")
        diff_json = compressor.result_to_json(diff_result)
        assert_true("do-not-copy-this-raw-diff-secret" not in diff_json, "high risk JSON leaked raw diff")
        assert_true("output_policy" in diff_json, "high risk JSON output policy missing")
        cases.append("diff-patch-index-only")

        interface_payload = "\n".join(
            [
                "export interface PaymentRequest {",
                "  accountId: string;",
                "  amountCents: number;",
                "  settlementPolicy: string;",
                "}",
            ]
        )
        interface_result = compressor.compress_observation(
            interface_payload,
            "sed -n '1,80p' src/contracts.ts",
            artifact_link=ARTIFACT_LINK,
        )
        assert_true(interface_result.content_type == "interface_definition", "interface content type missing")
        assert_true(interface_result.status == "indexed_without_compression", "interface must be indexed")
        cases.append("interface-definition-index-only")

        business_rule = "\n".join(
            [
                "Business rule:",
                "Settlement evidence must retain the raw source chain.",
                "Do not replace this rule with a short summary.",
            ]
        )
        business_result = compressor.compress_observation(
            business_rule,
            "cat docs/rules.md",
            artifact_link=ARTIFACT_LINK,
        )
        assert_true(business_result.content_type == "business_rule", "business rule content type missing")
        assert_true(business_result.status == "indexed_without_compression", "business rule must be indexed")
        assert_true(business_result.recall_required is True, "business rule must require recall")
        cases.append("business-rule-index-only")

        huge_unknown = "\n".join(f"line-{i:04d} {'x' * 80}" for i in range(80))
        uncovered = compressor.compress_observation(
            huge_unknown,
            "custom-tool --dump",
            threshold=3000,
            artifact_link=ARTIFACT_LINK,
        )
        assert_true(uncovered.uncovered_big_output is not None, "uncovered big output signal missing")
        assert_true(uncovered.status == "blocked", "unmatched big output should block context sync")
        assert_true(uncovered.risk_level == "medium", "uncovered big output should be at least medium risk")
        assert_true("line-0040" not in uncovered.output, "uncovered big output leaked raw body")
        cases.append("uncovered-big-output")

        event_path = root / "events.jsonl"
        compressor.record_compression_event(event_path, git_result.to_event())
        lines = event_path.read_text(encoding="utf-8").splitlines()
        assert_true(len(lines) == 1, "event log should contain one JSONL record")
        event = json.loads(lines[0])
        assert_true(event["status"] == "compressed", "event status should be compressed")
        assert_true("Receiving objects" not in lines[0], "event log must not include raw output body")
        assert_true("token_savings_ledger" in event, "token savings ledger missing from event")
        cases.append("event-log-jsonl")

        input_path = root / "git-output.txt"
        output_path = root / "compressed.md"
        input_path.write_text(git_noise, encoding="utf-8")
        exit_code = compressor.main(
            [
                "--command",
                "git clone https://example.test/repo",
                "--input-file",
                str(input_path),
                "--output-file",
                str(output_path),
                "--format",
                "markdown",
            ]
        )
        assert_true(exit_code == 0, "CLI returned non-zero")
        markdown = output_path.read_text(encoding="utf-8")
        assert_true("# Context Observation" in markdown, "markdown header missing")
        assert_true("## Header" in markdown, "markdown header section missing")
        assert_true("content_type:" in markdown, "markdown content type missing")
        assert_true("risk_level:" in markdown, "markdown risk level missing")
        assert_true("## Recall Instruction" in markdown, "recall instruction missing")
        assert_true("artifact_link:" in markdown, "artifact link placeholder missing")
        assert_true("compression_status: blocked" in markdown, "missing artifact link should block CLI output")
        assert_true("Receiving objects: 50%" not in markdown, "raw giant body leaked into markdown")
        cases.append("cli-missing-artifact-link-blocked")

        linked_output_path = root / "compressed-linked.md"
        exit_code = compressor.main(
            [
                "--command",
                "git clone https://example.test/repo",
                "--input-file",
                str(input_path),
                "--artifact-link",
                ARTIFACT_LINK,
                "--output-file",
                str(linked_output_path),
                "--format",
                "markdown",
            ]
        )
        assert_true(exit_code == 0, "linked CLI returned non-zero")
        linked_markdown = linked_output_path.read_text(encoding="utf-8")
        assert_true("compression_status: compressed" in linked_markdown, "linked CLI should compress")
        assert_true("artifact_link: ARTIFACT_ROOT/run-1/raw-output/observation.txt" in linked_markdown, "artifact link missing")
        assert_true("recall_required: true" in linked_markdown, "linked compressed output should require recall")
        assert_true("Receiving objects: 50%" not in linked_markdown, "linked markdown leaked raw giant body")
        cases.append("markdown-no-raw-giant-body")

        taxonomy_cases = {
            "git status --short": "git",
            "python -m pytest -q": "pytest",
            "npx tsc --noEmit": "typescript",
            "pnpm exec eslint .": "eslint",
            "npx playwright test": "playwright",
            "docker compose ps": "docker",
            "jq . package.json": "json",
        }
        for command, family in taxonomy_cases.items():
            classified = compressor.classify_command(command)
            assert_true(classified["family"] == family, f"taxonomy failed for {command}")
        cases.append("rtk-inspired-command-taxonomy")

        json_payload = json.dumps(
            {
                "items": [
                    {"id": item, "name": f"item-{item}", "token": "secret-value"}
                    for item in range(50)
                ],
                "next": None,
            }
        )
        json_result = compressor.compress_observation(
            json_payload,
            "gh api repos/demo --json items",
            artifact_link=ARTIFACT_LINK,
        )
        assert_true(json_result.status == "compressed", "json payload should be shape-compressed")
        assert_true(json_result.content_type == "json_payload", "json content type missing")
        assert_true(json_result.compression_strategy in {"json-summary", "structure_only"}, "json strategy missing")
        assert_true("secret-value" not in json_result.output, "json values leaked into context")
        assert_true(
            "item_count" in json_result.output
            or "key_count" in json_result.output
            or '"structure"' in json_result.output,
            "json shape missing",
        )
        cases.append("rtk-inspired-json-decision-tree")

        ndjson_payload = "\n".join(
            json.dumps({"event": "case", "idx": idx, "password": "secret-value"}) for idx in range(20)
        )
        ndjson_result = compressor.compress_observation(
            ndjson_payload,
            "tail events.ndjson",
            artifact_link=ARTIFACT_LINK,
        )
        assert_true(ndjson_result.status == "compressed", "ndjson payload should be shape-compressed")
        assert_true(ndjson_result.content_type == "ndjson_payload", "ndjson content type missing")
        assert_true(ndjson_result.compression_strategy in {"ndjson-summary", "ndjson_streaming"}, "ndjson strategy missing")
        assert_true("secret-value" not in ndjson_result.output, "ndjson values leaked into context")
        cases.append("rtk-inspired-ndjson-decision-tree")

        grep_payload = "\n".join(
            [
                "app/a.py:10:def target():",
                "app/a.py:10:def target():",
                "app/b.py:20:def target():",
                "app/b.py:20:def target():",
                "app/c.py:30:def other():",
            ]
        )
        grep_result = compressor.compress_observation(
            grep_payload,
            "rg target app",
            artifact_link=ARTIFACT_LINK,
        )
        assert_true(grep_result.content_type == "grep_result", "grep result content type missing")
        assert_true(grep_result.status == "compressed", "grep duplicate output should be compressed")
        assert_true("grep_result_dedupe" in grep_result.applied_rules, "grep dedupe rule missing")
        assert_true(grep_result.output.count("app/a.py:10") == 1, "grep duplicate not removed")
        cases.append("grep-result-dedupe")

        ledger = git_result.token_savings_ledger
        assert_true(ledger["ledger_scope"] == "metadata-only", "ledger must be metadata-only")
        assert_true(ledger["saved_tokens_estimate"] > 0, "ledger should estimate saved tokens")
        assert_true(ledger["economics_dashboard"] == "not-adopted", "economics dashboard must not be adopted")
        cases.append("rtk-inspired-savings-ledger")

        recovery = git_result.full_output_recovery
        assert_true(recovery["status"] == "linked_complete", "compressed output must link complete artifact")
        assert_true(recovery["full_output_hint"] == f"[full output: {ARTIFACT_LINK}]", "full output hint missing")
        linked_result = compressor.compress_observation(
            git_noise,
            "git clone https://example.test/repo",
            artifact_link="ARTIFACT_ROOT/run-1/raw-output/git-clone.txt",
        )
        assert_true(linked_result.full_output_recovery["status"] == "linked_complete", "artifact link recovery missing")
        truncated_result = compressor.compress_observation(
            git_noise,
            "git clone https://example.test/repo",
            artifact_link="ARTIFACT_ROOT/run-1/raw-output/git-clone-capped.txt",
            artifact_integrity="truncated",
        )
        assert_true(
            truncated_result.full_output_recovery["status"] == "linked_truncated",
            "truncated artifact recovery status missing",
        )
        assert_true(
            truncated_result.full_output_recovery["full_output_hint"]
            == "[captured output: ARTIFACT_ROOT/run-1/raw-output/git-clone-capped.txt]",
            "truncated artifact must not be labeled full output",
        )
        truncated_markdown = compressor.result_to_markdown(truncated_result)
        assert_true("[full output:" not in truncated_markdown, "truncated markdown mislabeled full output")
        assert_true("[captured output:" in truncated_markdown, "truncated markdown should use captured output label")
        redacted_result = compressor.compress_observation(
            git_noise,
            "git clone https://example.test/repo",
            artifact_link="ARTIFACT_ROOT/run-1/raw-output/git-clone-redacted.txt",
            event_metadata={"raw_artifact_integrity": "redacted"},
        )
        assert_true(
            redacted_result.full_output_recovery["status"] == "linked_redacted",
            "redacted event metadata must drive recovery status",
        )
        assert_true(
            redacted_result.full_output_recovery["full_output_hint_label"] == "redacted captured output",
            "redacted hint label missing",
        )
        cases.append("rtk-inspired-full-output-recovery")

        suggestion = git_result.rewrite_suggestion or {}
        assert_true(suggestion["mode"] == "suggest-only", "rewrite guard must be suggest-only")
        assert_true(suggestion["auto_rewrite_enabled"] is False, "auto rewrite must stay disabled")
        assert_true(suggestion["hook_install_allowed"] is False, "hook install must stay disabled")
        redirected = compressor.compress_observation("ok", "git status > status.txt", artifact_link=ARTIFACT_LINK)
        redirected_suggestion = redirected.rewrite_suggestion or {}
        assert_true(redirected_suggestion["suggestion_status"] == "blocked", "redirection guard missing")
        cases.append("rtk-inspired-suggest-mode-guard")

        dsl_rule_path = root / "rtk-dsl-rule.json"
        dsl_rule_path.write_text(
            json.dumps(
                {
                    "rule_id": "rtk_inspired_dsl_pipeline",
                    "match_command": ["custom-dsl"],
                    "strip_ansi": True,
                    "replace": [{"pattern": "duration=\\d+ms", "with": "duration=[N]ms"}],
                    "match_output": ["progress:"],
                    "match_output_unless_error": ["summary"],
                    "strip_lines_matching": ["^progress:"],
                    "keep_lines_matching": ["^(start|summary|final)"],
                    "truncate_lines_at": 72,
                    "head_lines": 1,
                    "tail_lines": 1,
                    "on_empty": "summary",
                    "expected_savings_floor_pct": 10,
                    "artifact_link_required": True,
                    "inline_tests": [{"name": "progress-summary-fixture"}],
                    "preserve_errors": True,
                    "summary_header": "[rtk-inspired DSL pipeline compressed]",
                    "priority": 1,
                    "confidence": 0.95,
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        dsl_rules = compressor.load_rules(dsl_rule_path)
        dsl_rule = next(rule for rule in dsl_rules if rule.rule_id == "rtk_inspired_dsl_pipeline")
        assert_true(dsl_rule.inline_tests[0]["name"] == "progress-summary-fixture", "inline tests not loaded")
        dsl_text = "\n".join(
            ["\x1b[32mstart\x1b[0m"]
            + [f"progress: step={idx:03d} {'x' * 40}" for idx in range(18)]
            + ["summary duration=12345ms " + "y" * 120, "final ready"]
        )
        dsl_result = compressor.compress_observation(
            dsl_text,
            "custom-dsl run",
            rules=dsl_rules,
            artifact_link=ARTIFACT_LINK,
        )
        assert_true(dsl_result.status == "compressed", "DSL pipeline should compress")
        assert_true("rtk_inspired_dsl_pipeline" in dsl_result.applied_rules, "DSL rule did not apply")
        assert_true("duration=[N]ms" in dsl_result.output, "DSL replace step failed")
        assert_true("progress: step=009" not in dsl_result.output, "DSL strip_lines_matching failed")
        assert_true("[truncated]" in dsl_result.output, "DSL truncate_lines_at failed")
        dsl_error = compressor.compress_observation(
            "progress: step=001\nsummary duration=123ms\nERROR: failed badly\n",
            "custom-dsl run",
            rules=dsl_rules,
            artifact_link=ARTIFACT_LINK,
        )
        assert_true(dsl_error.status == "preserved_due_to_error", "DSL must preserve errors")
        cases.append("rtk-inspired-dsl-pipeline")

        boundary = git_result.context_artifact_boundary
        assert_true(boundary["raw_evidence_policy"] == "artifact-root-only", "raw boundary policy missing")
        assert_true("compressed Markdown" in boundary["context_root_allowed"], "context root boundary missing")
        cases.append("context-artifact-boundary")

    return {"status": "PASS", "checked_cases": cases, "problems": []}


def main() -> int:
    result = run_selftest()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
