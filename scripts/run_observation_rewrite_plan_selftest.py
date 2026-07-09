#!/usr/bin/env python3
"""Selftest for suggest-only observation rewrite planner."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


SCRIPT = Path(__file__).resolve().parent / "observation_rewrite_plan.py"


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def plan(command: str) -> dict:
    completed = subprocess.run(
        [sys.executable, str(SCRIPT), "--command", command, "--format", "json"],
        check=True,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    return json.loads(completed.stdout)


def run_selftest() -> dict:
    cases: list[str] = []

    pytest_plan = plan("pytest -q")
    assert_true(pytest_plan["rewrite_plan_status"] == "suggested", "pytest should be suggested")
    assert_true(pytest_plan["segments"][0]["classification"] == "pytest", "pytest classification missing")
    assert_true(pytest_plan["segments"][0]["suggested_wrapper"].startswith("python3 scripts/wuyong_observe.py --"), "wrapper missing")
    assert_true(pytest_plan["auto_execute"] is False, "planner must not auto execute")
    cases.append("pytest")

    git_plan = plan("git diff -- src/app.py")
    assert_true(git_plan["segments"][0]["classification"] == "git-diff", "git diff classification missing")
    cases.append("git-diff")

    git_status_plan = plan("git status")
    assert_true(git_status_plan["segments"][0]["classification"] == "git-status", "git status classification missing")
    assert_true(
        "git status --porcelain=v1 -b" in git_status_plan["segments"][0]["suggested_wrapper"],
        "plain git status should prefer porcelain wrapper",
    )
    cases.append("git-status-porcelain-suggestion")

    porcelain_status_plan = plan("git status --porcelain=v1 -b")
    assert_true(
        porcelain_status_plan["segments"][0]["suggested_wrapper"].count("--porcelain") == 1,
        "porcelain flag should not be duplicated",
    )
    cases.append("git-status-porcelain-no-duplicate")

    pipe_plan = plan("pytest -q | tail -20")
    assert_true(pipe_plan["rewrite_plan_status"] == "suggested", "pipe left side should be suggested")
    assert_true(pipe_plan["segments"][0]["rewrite"] == "suggest", "pipe producer should be suggested")
    assert_true(pipe_plan["segments"][1]["rewrite"] == "skip", "pipe consumer should be skipped")
    assert_true("pipe consumer" in pipe_plan["segments"][1]["reason"], "pipe consumer reason missing")
    cases.append("pipe")

    find_pipe = plan("find . -type f | xargs wc -l")
    assert_true(find_pipe["segments"][0]["rewrite"] == "skip", "find before pipe should be skipped")
    assert_true("downstream consumers" in find_pipe["segments"][0]["reason"], "find pipe reason missing")
    cases.append("find-pipe-skip")

    redirect_plan = plan("pytest -q > out.txt")
    assert_true(redirect_plan["rewrite_plan_status"] == "suggested", "redirected pytest should still be classified")
    assert_true(redirect_plan["segments"][0]["classification"] == "pytest", "redirect classification missing")
    cases.append("redirect")

    cat_redirect = plan("cat input.txt > output.txt")
    assert_true(cat_redirect["rewrite_plan_status"] == "not_applicable", "cat redirect should be skipped")
    assert_true(cat_redirect["segments"][0]["classification"] == "read-command-with-output-redirect", "cat redirect guard missing")
    cases.append("cat-head-tail-redirect-skip")

    heredoc_plan = plan("cat <<EOF\nhello\nEOF")
    assert_true(heredoc_plan["rewrite_plan_status"] == "blocked", "heredoc should block planner")
    assert_true("heredoc" in heredoc_plan["blocked_reasons"][0], "heredoc blocked reason missing")
    cases.append("heredoc")

    gh_plan = plan("gh issue list --json number,title,state")
    assert_true(gh_plan["rewrite_plan_status"] == "not_applicable", "gh structured output should be skipped")
    assert_true(gh_plan["segments"][0]["classification"] == "structured-gh", "gh structured classification missing")
    cases.append("gh-json")

    disabled_plan = plan("RTK_DISABLED=1 pytest -q")
    assert_true(disabled_plan["rewrite_plan_status"] == "not_applicable", "disabled env should skip")
    assert_true("RTK_DISABLED=1" in disabled_plan["segments"][0]["reason"], "disabled env reason missing")
    cases.append("disabled-env")

    wuyong_disabled = plan("WUYONG_OBSERVE_DISABLED=1 pytest -q")
    assert_true(wuyong_disabled["rewrite_plan_status"] == "not_applicable", "wuyong disabled env should skip")
    cases.append("wuyong-disabled-env")

    wrapped_plan = plan("python3 scripts/wuyong_observe.py -- pytest -q")
    assert_true(wrapped_plan["rewrite_plan_status"] == "not_applicable", "already wrapped command should skip")
    assert_true(wrapped_plan["segments"][0]["classification"] == "already-wrapped", "already wrapped classification missing")
    cases.append("already-wrapped")

    rtk_plan = plan("rtk git status")
    assert_true(rtk_plan["rewrite_plan_status"] == "not_applicable", "rtk command should skip")
    cases.append("already-rtk")

    secret_plan = plan("pytest -q --token fake_fixture_token")
    assert_true("fake_fixture_token" not in json.dumps(secret_plan), "secret leaked in planner output")
    cases.append("secret-redacted-command")

    arithmetic_plan = plan("echo $((1 + 2))")
    assert_true(arithmetic_plan["rewrite_plan_status"] == "blocked", "arithmetic expansion should block planner")
    cases.append("arithmetic-expansion")

    return {"status": "PASS", "checked_cases": cases, "problems": []}


def main() -> int:
    result = run_selftest()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
