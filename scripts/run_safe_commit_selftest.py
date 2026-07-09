#!/usr/bin/env python3
"""Selftest for scripts/safe_commit.py."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
SAFE_COMMIT = ROOT / "scripts" / "safe_commit.py"


def run(command: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=cwd,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )


def git(command: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return run(["git", *command], cwd)


def invoke(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return run([sys.executable, str(SAFE_COMMIT), *args], repo)


def assert_true(condition: bool, message: str, problems: list[str]) -> None:
    if not condition:
        problems.append(message)


def make_repo() -> Path:
    repo = Path(tempfile.mkdtemp(prefix="safe-commit-selftest-"))
    git(["init"], repo)
    git(["config", "user.email", "codex@example.invalid"], repo)
    git(["config", "user.name", "Codex Selftest"], repo)
    (repo / "keep.txt").write_text("keep\n", encoding="utf-8")
    git(["add", "keep.txt"], repo)
    git(["commit", "-m", "initial"], repo)
    return repo


def run_selftest() -> list[str]:
    problems: list[str] = []
    repo = make_repo()
    try:
        (repo / "one.txt").write_text("one\n", encoding="utf-8")
        (repo / "two.txt").write_text("two\n", encoding="utf-8")
        dry = invoke(repo, "--skip-skill-validation", "--dry-run", "add one", "one.txt")
        assert_true(dry.returncode == 0 and "one.txt" in dry.stdout, "dry run should list one.txt", problems)

        dot = invoke(repo, "--skip-skill-validation", "bad", ".")
        assert_true(dot.returncode == 2 and '"."' in dot.stderr, "dot argument should be rejected", problems)

        empty = invoke(repo, "--skip-skill-validation", "", "one.txt")
        assert_true(empty.returncode == 2 and "commit message" in empty.stderr, "empty message should fail", problems)

        commit = invoke(repo, "--skip-skill-validation", "add one", "one.txt")
        assert_true(commit.returncode == 0, f"commit one failed: {commit.stdout} {commit.stderr}", problems)
        tracked = git(["show", "--name-only", "--format=", "HEAD"], repo).stdout.splitlines()
        assert_true(tracked == ["one.txt"], f"expected only one.txt in commit, got {tracked}", problems)
        assert_true((repo / "two.txt").exists(), "two.txt should remain uncommitted in worktree", problems)

        (repo / "one.txt").unlink()
        delete = invoke(repo, "--skip-skill-validation", "delete one", "one.txt")
        assert_true(delete.returncode == 0, f"delete commit failed: {delete.stdout} {delete.stderr}", problems)
        deleted = git(["show", "--name-status", "--format=", "HEAD"], repo).stdout.strip()
        assert_true(deleted.startswith("D\tone.txt"), f"expected deletion commit, got {deleted}", problems)
    finally:
        shutil.rmtree(repo, ignore_errors=True)
    return problems


def main() -> int:
    problems = run_selftest()
    if problems:
        print("FAIL safe-commit selftest")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("PASS safe-commit selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
