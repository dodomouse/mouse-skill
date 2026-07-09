#!/usr/bin/env python3
"""Selftest for wuyong-codereview target selection and command building."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
MODULE_PATH = ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-codereview" / "scripts" / "codex_review.py"


def load_module():
    spec = importlib.util.spec_from_file_location("codex_review", MODULE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {MODULE_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def assert_true(condition: bool, message: str, problems: list[str]) -> None:
    if not condition:
        problems.append(message)


def run_selftest() -> list[str]:
    problems: list[str] = []
    mod = load_module()
    target = mod.select_target(mode="auto", branch="feature/x", dirty=True, base_ref=None, commit_ref="HEAD")
    assert_true(target.kind == "local", "dirty auto target should be local", problems)
    target = mod.select_target(
        mode="auto",
        branch="feature/x",
        dirty=False,
        base_ref=None,
        commit_ref="HEAD",
        pr_base_ref="origin/release",
        pr_url="https://example.invalid/pr/1",
    )
    assert_true(target.kind == "branch" and target.base_ref == "origin/release", "PR base should win in auto branch mode", problems)
    target = mod.select_target(mode="commit", branch="main", dirty=False, base_ref=None, commit_ref="abc123")
    assert_true(target.kind == "commit" and target.commit_ref == "abc123", "commit mode should use commit ref", problems)
    try:
        mod.select_target(mode="auto", branch="main", dirty=False, base_ref=None, commit_ref="HEAD")
    except mod.ReviewError:
        pass
    else:
        problems.append("clean main auto target should fail")
    command = mod.build_review_command("codex", mod.ReviewTarget(kind="branch", base_ref="origin/main"), yolo=False)
    assert_true(command == ["codex", "review", "--base", "origin/main"], f"safe branch command mismatch: {command}", problems)
    command = mod.build_review_command("codex", mod.ReviewTarget(kind="local"), yolo=True)
    assert_true(
        "--dangerously-bypass-approvals-and-sandbox" in command and "--uncommitted" in command,
        f"yolo local command mismatch: {command}",
        problems,
    )
    assert_true(mod.output_has_findings("Found [P1] issue"), "P1 finding should be classified", problems)
    assert_true(not mod.output_has_findings("no findings here"), "clean output should not be classified", problems)
    return problems


def main() -> int:
    problems = run_selftest()
    if problems:
        print("FAIL codereview selftest")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("PASS codereview selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
