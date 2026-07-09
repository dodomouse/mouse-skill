#!/usr/bin/env python3
"""Commit exactly the files named on the command line."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent


class SafeCommitError(RuntimeError):
    def __init__(self, message: str, code: int = 1) -> None:
        super().__init__(message)
        self.code = code


def run_git(args: list[str], cwd: Path, *, capture: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=capture,
        check=False,
    )


def repo_root(cwd: Path) -> Path:
    completed = run_git(["rev-parse", "--show-toplevel"], cwd)
    if completed.returncode != 0:
        raise SafeCommitError("not inside a git repository", 2)
    return Path((completed.stdout or "").strip()).resolve()


def normalize_file(repo: Path, raw: str) -> str:
    if raw == ".":
        raise SafeCommitError('"." is not allowed; list specific paths instead', 2)
    if not raw.strip():
        raise SafeCommitError("file paths must not be empty", 2)
    path = Path(raw)
    absolute = path if path.is_absolute() else repo / path
    try:
        relative = absolute.resolve().relative_to(repo)
    except ValueError as exc:
        raise SafeCommitError(f"file path is outside repository: {raw}", 2) from exc
    if not relative.parts:
        raise SafeCommitError("repository root is not an allowed file argument", 2)
    return relative.as_posix()


def validate_file_exists_or_tracked(repo: Path, relative: str) -> None:
    if (repo / relative).exists():
        return
    tracked = run_git(["ls-files", "--error-unmatch", "--", relative], repo)
    if tracked.returncode == 0:
        return
    in_head = run_git(["cat-file", "-e", f"HEAD:{relative}"], repo)
    if in_head.returncode == 0:
        return
    raise SafeCommitError(f"file not found or tracked for deletion: {relative}", 2)


def command_strings(message: str, files: list[str], skip_skill_validation: bool) -> list[str]:
    commands: list[str] = []
    if not skip_skill_validation:
        commands.append(f"{shlex_join([sys.executable, 'scripts/validate_skills.py'])}")
    commands.extend(
        [
            "git restore --staged :/",
            "git add -A -- " + " ".join(shlex_quote(path) for path in files),
            "git diff --cached --quiet --exit-code",
            "git commit -m " + shlex_quote(message),
        ]
    )
    return commands


def shlex_quote(value: str) -> str:
    import shlex

    return shlex.quote(value)


def shlex_join(values: list[str]) -> str:
    import shlex

    return shlex.join(values)


def clear_staged(repo: Path) -> None:
    completed = run_git(["restore", "--staged", ":/"], repo)
    if completed.returncode == 0:
        return
    fallback = run_git(["reset", "-q", "--"], repo)
    if fallback.returncode != 0:
        detail = (completed.stderr or fallback.stderr or "").strip()
        raise SafeCommitError(f"failed to clear staged files: {detail}")


def run_skill_validation(repo: Path) -> None:
    script = repo / "scripts" / "validate_skills.py"
    if not script.exists():
        raise SafeCommitError("scripts/validate_skills.py is missing; use --skip-skill-validation to bypass explicitly")
    completed = subprocess.run(
        [sys.executable, str(script)],
        cwd=repo,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    if completed.returncode != 0:
        detail = "\n".join(part for part in (completed.stdout, completed.stderr) if part).strip()
        raise SafeCommitError(f"skill validation failed before commit:\n{detail}")


def run_commit(
    message: str,
    raw_files: list[str],
    *,
    cwd: Path,
    skip_skill_validation: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    if not message or not message.strip():
        raise SafeCommitError("commit message must not be empty", 2)
    if not raw_files:
        raise SafeCommitError("at least one file path is required", 2)
    repo = repo_root(cwd)
    files = [normalize_file(repo, raw) for raw in raw_files]
    if len(set(files)) != len(files):
        raise SafeCommitError("duplicate file paths are not allowed", 2)
    for path in files:
        validate_file_exists_or_tracked(repo, path)
    planned = command_strings(message, files, skip_skill_validation)
    if dry_run:
        return {
            "status": "DRY_RUN",
            "repo": str(repo),
            "message": message,
            "files": files,
            "commands": planned,
        }
    if not skip_skill_validation:
        run_skill_validation(repo)
    clear_staged(repo)
    add = run_git(["add", "-A", "--", *files], repo)
    if add.returncode != 0:
        raise SafeCommitError(f"git add failed: {(add.stderr or add.stdout).strip()}")
    diff = run_git(["diff", "--cached", "--quiet", "--exit-code"], repo)
    if diff.returncode == 0:
        raise SafeCommitError("staged diff is empty for the specified files")
    if diff.returncode not in {0, 1}:
        raise SafeCommitError(f"git diff --cached failed: {(diff.stderr or diff.stdout).strip()}")
    commit = run_git(["commit", "-m", message], repo)
    if commit.returncode != 0:
        raise SafeCommitError(f"git commit failed: {(commit.stderr or commit.stdout).strip()}")
    short_sha = run_git(["rev-parse", "--short", "HEAD"], repo)
    return {
        "status": "COMMITTED",
        "repo": str(repo),
        "message": message,
        "files": files,
        "commit": (short_sha.stdout or "").strip(),
    }


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Safely commit exactly the listed files")
    parser.add_argument("--skip-skill-validation", action="store_true", help="Do not run scripts/validate_skills.py before commit")
    parser.add_argument("--dry-run", action="store_true", help="Show planned commands without staging or committing")
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    parser.add_argument("message", help="Commit message")
    parser.add_argument("files", nargs="+", help="Files to include in the commit")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        result = run_commit(
            args.message,
            args.files,
            cwd=Path.cwd(),
            skip_skill_validation=args.skip_skill_validation,
            dry_run=args.dry_run,
        )
    except SafeCommitError as exc:
        if args.json:
            print(json.dumps({"status": "FAIL", "error": str(exc)}, ensure_ascii=False, indent=2, sort_keys=True))
        print(f"Error: {exc}", file=sys.stderr)
        return exc.code
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    elif result["status"] == "DRY_RUN":
        print("safe_commit dry run")
        print(f"repo: {result['repo']}")
        print(f"message: {result['message']}")
        print("files:")
        for path in result["files"]:
            print(f"- {path}")
        print("commands:")
        for command in result["commands"]:
            print(f"- {command}")
    else:
        print(f"Committed {result['commit']} with {len(result['files'])} file(s): {result['message']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
