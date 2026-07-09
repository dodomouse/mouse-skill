#!/usr/bin/env python3
"""Selftest for command observation taxonomy and parser modules."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import context_observation_taxonomy as taxonomy


ROOT = Path(__file__).resolve().parent.parent
FIXTURE_ROOT = ROOT / "selftests" / "context-observation-fixtures" / "parser-taxonomy"
ARTIFACT_LINK = "ARTIFACT_ROOT/run-1/raw-output/parser-fixture.txt"
FORBIDDEN_SECRETS = (
    "fake_fixture_token",
    "fake_fixture_password",
    "fake_fixture_private_key",
)


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def load(name: str) -> str:
    return (FIXTURE_ROOT / name).read_text(encoding="utf-8")


def as_text(result: dict[str, Any]) -> str:
    return json.dumps(result, ensure_ascii=False, sort_keys=True)


def assert_no_secret(result: dict[str, Any], label: str) -> None:
    rendered = as_text(result)
    for secret in FORBIDDEN_SECRETS:
        assert_true(secret not in rendered, f"{label}: secret leaked: {secret}")


def assert_artifact_link(result: dict[str, Any], label: str) -> None:
    assert_true(result["artifact_link"] == ARTIFACT_LINK, f"{label}: artifact link missing")
    assert_true(result["missing_full_output_warning"] is True, f"{label}: full output warning missing")


def assert_result_shape(result: dict[str, Any], label: str) -> None:
    for key in (
        "status",
        "strategy",
        "command",
        "original_length",
        "compressed_length",
        "savings_pct",
        "summary",
        "key_findings",
        "failures",
        "warnings",
        "artifact_link",
        "missing_full_output_warning",
    ):
        assert_true(key in result, f"{label}: missing parser output key {key}")


def run_selftest() -> dict[str, Any]:
    cases: list[str] = []

    strategies = set(taxonomy.STRATEGIES)
    for strategy in (
        "stats_extraction",
        "error_only",
        "group_by_pattern",
        "deduplication",
        "structure_only",
        "code_filtering",
        "failure_focus",
        "tree_compression",
        "progress_filtering",
        "json_text_dual_mode",
        "state_machine",
        "ndjson_streaming",
    ):
        assert_true(strategy in strategies, f"missing strategy: {strategy}")
    cases.append("taxonomy-strategy-list")

    status_result = taxonomy.parse_observation("git status --short --branch", load("git-status.txt"), ARTIFACT_LINK)
    assert_result_shape(status_result, "git status")
    status_text = as_text(status_result)
    assert_true(status_result["status"] == "compressed", "git status should compress")
    assert_true(status_result["strategy"] == "stats_extraction", "git status strategy mismatch")
    assert_true("release/V6.0" in status_text, "git branch lost")
    assert_true('"staged": 2' in status_text, "git staged count lost")
    assert_true('"unstaged": 1' in status_text, "git unstaged count lost")
    assert_true('"untracked": 1' in status_text, "git untracked count lost")
    assert_true('"conflicts": 1' in status_text, "git conflict count lost")
    assert_artifact_link(status_result, "git status")
    cases.append("git-status-parser")

    human_status = taxonomy.parse_observation("git status", load("git-status-human.txt"), ARTIFACT_LINK)
    assert_result_shape(human_status, "git status human")
    human_text = as_text(human_status)
    assert_true(human_status["status"] == "compressed", "human git status should compress")
    assert_true("release/V6.0" in human_text, "human git branch lost")
    assert_true('"staged": 2' in human_text, "human git staged count lost")
    assert_true('"unstaged": 1' in human_text, "human git unstaged count lost")
    assert_true('"untracked": 1' in human_text, "human git untracked count lost")
    assert_true('"conflicts": 1' in human_text, "human git conflict count lost")
    assert_true("Changes to be committed" not in human_text, "human git heading leaked as file")
    assert_true("use \"git add" not in human_text, "human git hint leaked as file")
    cases.append("git-status-human-parser")

    diff_result = taxonomy.parse_observation("git diff --stat", load("git-diff.txt"), ARTIFACT_LINK)
    assert_result_shape(diff_result, "git diff")
    diff_text = as_text(diff_result)
    assert_true(diff_result["status"] == "compressed", "git diff should compress")
    assert_true("changed_file_count" in diff_text, "diff changed file count missing")
    assert_true("insertions" in diff_text and "deletions" in diff_text, "diff stats missing")
    assert_true("console.log" not in diff_text, "raw diff body leaked")
    assert_true(diff_result["savings_pct"] > 20, "git diff savings too low")
    assert_artifact_link(diff_result, "git diff")
    cases.append("git-diff-parser")

    pytest_pass = taxonomy.parse_observation("python -m pytest -q", load("pytest-pass.txt"), ARTIFACT_LINK)
    assert_result_shape(pytest_pass, "pytest pass")
    assert_true(pytest_pass["status"] == "compressed", "pytest pass should compact")
    assert_true("28 passed" in as_text(pytest_pass), "pytest pass summary lost")
    assert_artifact_link(pytest_pass, "pytest pass")
    cases.append("pytest-pass-parser")

    pytest_fail = taxonomy.parse_observation("pytest tests/test_orders.py -q", load("pytest-fail.txt"), ARTIFACT_LINK)
    assert_result_shape(pytest_fail, "pytest fail")
    pytest_fail_text = as_text(pytest_fail)
    assert_true(pytest_fail["status"] == "preserved_due_to_error", "pytest failure status mismatch")
    assert_true("tests/test_orders.py::test_total_includes_tax" in pytest_fail_text, "failed test name lost")
    assert_true("AssertionError" in pytest_fail_text, "pytest assertion line lost")
    assert_no_secret(pytest_fail, "pytest fail")
    assert_artifact_link(pytest_fail, "pytest fail")
    cases.append("pytest-failure-parser")

    tsc_result = taxonomy.parse_observation("pnpm exec tsc --noEmit", load("tsc.txt"), ARTIFACT_LINK)
    assert_result_shape(tsc_result, "tsc")
    tsc_text = as_text(tsc_result)
    assert_true(tsc_result["status"] == "preserved_due_to_error", "tsc errors should be preserved as failures")
    assert_true("TS2322" in tsc_text and "src/app.ts" in tsc_text, "tsc code/file lost")
    assert_true("Type 'string' is not assignable" in tsc_text, "tsc message lost")
    assert_artifact_link(tsc_result, "tsc")
    cases.append("tsc-parser")

    eslint_result = taxonomy.parse_observation("pnpm exec eslint . --format json", load("eslint.json"), ARTIFACT_LINK)
    assert_result_shape(eslint_result, "eslint")
    eslint_text = as_text(eslint_result)
    assert_true(eslint_result["status"] == "preserved_due_to_error", "eslint errors should be failures")
    assert_true("@typescript-eslint/no-unused-vars" in eslint_text, "eslint rule lost")
    assert_true("no-console" in eslint_text, "eslint warning rule lost")
    assert_no_secret(eslint_result, "eslint")
    assert_artifact_link(eslint_result, "eslint")
    cases.append("eslint-parser")

    playwright_result = taxonomy.parse_observation("npx playwright test", load("playwright.txt"), ARTIFACT_LINK)
    assert_result_shape(playwright_result, "playwright")
    playwright_text = as_text(playwright_result)
    assert_true(playwright_result["status"] == "preserved_due_to_error", "playwright failure should be preserved")
    assert_true("tests/login.spec.ts" in playwright_text, "playwright failed test lost")
    assert_true("data-testid" in playwright_text and "login-error" in playwright_text, "playwright locator lost")
    assert_true("trace.zip" in playwright_text and ".png" in playwright_text, "playwright artifact refs lost")
    assert_artifact_link(playwright_result, "playwright")
    cases.append("playwright-parser")

    playwright_timeout = taxonomy.parse_observation(
        "npx playwright test",
        "  1) tests/cart.spec.ts:12:1 › cart › updates quantity\n"
        "    Error: Timed out 5000ms waiting for expect(locator('[data-testid=\"quantity\"]')).toHaveText()\n"
        "    locator('[data-testid=\"quantity\"]')\n",
        ARTIFACT_LINK,
    )
    playwright_timeout_text = as_text(playwright_timeout)
    assert_true(playwright_timeout["status"] == "preserved_due_to_error", "playwright timeout should preserve failure")
    assert_true("tests/cart.spec.ts" in playwright_timeout_text, "playwright timeout test title lost")
    assert_true("data-testid" in playwright_timeout_text and "quantity" in playwright_timeout_text, "playwright locator lost")
    cases.append("playwright-timeout-preserved")

    docker_result = taxonomy.parse_observation("docker logs api", load("docker-logs.txt"), ARTIFACT_LINK)
    assert_result_shape(docker_result, "docker")
    docker_text = as_text(docker_result)
    assert_true(docker_result["status"] == "preserved_due_to_error", "docker errors should be preserved")
    assert_true("deduplicated_patterns" in docker_text, "docker dedup summary missing")
    assert_true("failed to connect" in docker_text, "docker error line lost")
    assert_no_secret(docker_result, "docker")
    assert_artifact_link(docker_result, "docker")
    cases.append("docker-log-parser")

    docker_panic = taxonomy.parse_observation(
        "docker logs api",
        "2026-05-13T09:00:00Z api INFO start\n"
        "2026-05-13T09:00:01Z api panic: runtime error: invalid memory address\n"
        "2026-05-13T09:00:02Z api goroutine 1 [running]\n",
        ARTIFACT_LINK,
    )
    docker_panic_text = as_text(docker_panic)
    assert_true(docker_panic["status"] == "preserved_due_to_error", "docker panic should be failure")
    assert_true("panic: runtime error" in docker_panic_text, "docker panic line lost")
    cases.append("docker-panic-preserved")

    json_result = taxonomy.parse_observation("gh api /example --json items", load("large.json"), ARTIFACT_LINK)
    assert_result_shape(json_result, "large json")
    json_text = as_text(json_result)
    assert_true(json_result["status"] == "preserved_due_to_error", "large JSON error-like fields should preserve")
    assert_true(json_result["strategy"] == "structure_only", "large JSON strategy mismatch")
    assert_true("structure" in json_text, "JSON structure missing")
    assert_true("E_VALIDATION" in json_text, "error-like field lost")
    assert_true("aaaaaaaaaaaaaaaa" not in json_text, "large JSON value leaked")
    assert_no_secret(json_result, "large json")
    assert_artifact_link(json_result, "large json")
    cases.append("large-json-parser")

    ndjson_result = taxonomy.parse_observation("tail events.ndjson", load("events.ndjson"), ARTIFACT_LINK)
    assert_result_shape(ndjson_result, "ndjson")
    ndjson_text = as_text(ndjson_result)
    assert_true(ndjson_result["status"] == "preserved_due_to_error", "NDJSON error-like fields should preserve")
    assert_true(ndjson_result["strategy"] == "ndjson_streaming", "NDJSON strategy mismatch")
    assert_true("record_count" in ndjson_text and "E_BUILD" in ndjson_text, "NDJSON aggregation lost")
    assert_no_secret(ndjson_result, "ndjson")
    assert_artifact_link(ndjson_result, "ndjson")
    cases.append("ndjson-parser")

    missing_link = taxonomy.parse_observation("git status --short", load("git-status.txt"), "")
    assert_true(missing_link["status"] == "blocked", "missing artifact link should block parser result")
    assert_true(
        missing_link.get("blocked_reason") == "artifact_link required before compressed observation can be trusted",
        "missing artifact link blocked_reason mismatch",
    )
    assert_true(missing_link["artifact_link"] == "", "missing link should stay empty")
    assert_true(missing_link["missing_full_output_warning"] is True, "missing link warning missing")
    cases.append("artifact-link-required")

    cli = subprocess.run(
        [
            sys.executable,
            "scripts/context_observation_taxonomy.py",
            "--command",
            "git status --short --branch",
            "--input-file",
            str(FIXTURE_ROOT / "git-status.txt"),
            "--artifact-link",
            ARTIFACT_LINK,
            "--format",
            "json",
        ],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert_true(cli.returncode == 0, f"taxonomy CLI failed: {cli.stderr}")
    cli_json = json.loads(cli.stdout)
    assert_true(cli_json["status"] == "compressed", "taxonomy CLI status mismatch")
    cases.append("taxonomy-cli-json")

    return {"status": "PASS", "checked_cases": cases, "problems": []}


def main() -> int:
    result = run_selftest()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
