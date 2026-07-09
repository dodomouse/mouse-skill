#!/usr/bin/env python3
"""Selftest for scripts/sync_codex_prompts.py."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

import sync_codex_prompts


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def assert_true(condition: bool, message: str, problems: list[str]) -> None:
    if not condition:
        problems.append(message)


def run_selftest() -> list[str]:
    problems: list[str] = []
    root = Path(tempfile.mkdtemp(prefix="sync-prompts-selftest-"))
    try:
        source = root / "source"
        target = root / "target"
        write(source / "README.md", "# ignore\n")
        write(source / "pickup.md", "pickup v1\n")
        write(source / "handoff.md", "handoff v1\n")
        result = sync_codex_prompts.run(source, target, install=False)
        assert_true(result["summary"]["copy"] == 2, f"expected two copies in dry-run: {result}", problems)
        assert_true(not target.exists(), "dry-run should not create target", problems)
        result = sync_codex_prompts.run(source, target, install=True)
        assert_true((target / "pickup.md").read_text(encoding="utf-8") == "pickup v1\n", "install should copy pickup", problems)
        write(target / "pickup.md", "user edit\n")
        result = sync_codex_prompts.run(source, target, install=False)
        assert_true(any(item["action"] == "skip" for item in result["items"]), "changed target should be skipped", problems)
        result = sync_codex_prompts.run(source, target, install=True, force=True)
        assert_true((target / "pickup.md").read_text(encoding="utf-8") == "pickup v1\n", "force should overwrite pickup", problems)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    return problems


def main() -> int:
    problems = run_selftest()
    if problems:
        print("FAIL sync-codex-prompts selftest")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("PASS sync-codex-prompts selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
