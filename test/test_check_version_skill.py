#!/usr/bin/env python3
"""Regression tests for the wuyong-check-version skill."""

from __future__ import annotations

import json
import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "wuyong-check-version" / "scripts" / "check_versions.py"


def load_check_versions_module():
    spec = importlib.util.spec_from_file_location("check_versions", SCRIPT)
    if spec is None or spec.loader is None:
        raise AssertionError(f"cannot import {SCRIPT}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def run(argv: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    completed = subprocess.run(
        argv,
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        raise AssertionError(
            f"command failed: {' '.join(argv)}\n"
            f"returncode: {completed.returncode}\n"
            f"stdout:\n{completed.stdout}\n"
            f"stderr:\n{completed.stderr}"
        )
    return completed


def git(cwd: Path, *args: str) -> str:
    return run(["git", *args], cwd=cwd).stdout.strip()


def make_commit(repo: Path, filename: str, content: str) -> str:
    (repo / filename).write_text(content, encoding="utf-8")
    git(repo, "add", filename)
    git(repo, "commit", "-m", f"update {filename}")
    return git(repo, "rev-parse", "HEAD")


class CheckVersionSkillTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.remote = self.root / "remote.git"
        self.source = self.root / "source"
        self.install = self.root / "install"

        git(self.root, "init", "--bare", str(self.remote))
        git(self.root, "init", str(self.source))
        git(self.source, "config", "user.email", "check-version@example.invalid")
        git(self.source, "config", "user.name", "Check Version Test")
        self.initial_head = make_commit(self.source, "README.md", "initial\n")
        git(self.source, "branch", "-M", "main")
        git(self.source, "remote", "add", "origin", str(self.remote))
        git(self.source, "push", "-u", "origin", "main")
        git(self.remote, "symbolic-ref", "HEAD", "refs/heads/main")
        git(self.root, "clone", str(self.remote), str(self.install))

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def run_custom_check(self, local_path: Path | None = None) -> dict:
        argv = [
            sys.executable,
            str(SCRIPT),
            "--format",
            "json",
            "--custom",
            "fixture-skill",
            "--upstream",
            str(self.remote),
        ]
        if local_path is not None:
            argv.extend(["--local-path", str(local_path)])
        completed = run(argv, cwd=ROOT)
        return json.loads(completed.stdout)

    def test_custom_git_target_reports_up_to_date(self) -> None:
        result = self.run_custom_check(self.install)
        self.assertEqual(result["status"], "up_to_date")
        target = result["targets"][0]
        self.assertEqual(target["name"], "fixture-skill")
        self.assertEqual(target["status"], "up_to_date")
        self.assertEqual(target["local_head"], self.initial_head)
        self.assertFalse(target["upgrade_available"])

    def test_custom_git_target_reports_update_available(self) -> None:
        new_head = make_commit(self.source, "CHANGELOG.md", "new upstream\n")
        git(self.source, "push", "origin", "main")

        result = self.run_custom_check(self.install)
        self.assertEqual(result["status"], "update_available")
        target = result["targets"][0]
        self.assertEqual(target["status"], "update_available")
        self.assertEqual(target["remote_head"], new_head)
        self.assertTrue(target["upgrade_available"])
        self.assertIn("upgrade_hint", target)

    def test_missing_local_target_reports_not_installed_without_update_claim(self) -> None:
        result = self.run_custom_check(self.root / "missing")
        self.assertEqual(result["status"], "not_installed")
        target = result["targets"][0]
        self.assertEqual(target["status"], "not_installed")
        self.assertFalse(target["upgrade_available"])

    def test_no_network_does_not_claim_available_update(self) -> None:
        argv = [
            sys.executable,
            str(SCRIPT),
            "--format",
            "json",
            "--custom",
            "fixture-skill",
            "--local-path",
            str(self.install),
            "--upstream",
            str(self.remote),
            "--no-network",
        ]
        result = json.loads(run(argv, cwd=ROOT).stdout)
        target = result["targets"][0]
        self.assertEqual(target["status"], "upstream_unreachable")
        self.assertFalse(target["upgrade_available"])
        self.assertEqual(target["reason"], "network_disabled")

    def test_mixed_target_status_aggregates_to_partial_without_update(self) -> None:
        module = load_check_versions_module()
        result = module.aggregate_status(
            [
                {"status": "up_to_date"},
                {"status": "not_installed"},
            ]
        )
        self.assertEqual(result, "partial")

    def test_default_ralph_target_discovers_installed_ralph_loop_skill(self) -> None:
        module = load_check_versions_module()
        ralph_loop = self.root / ".codex" / "skills" / "ralph-loop"
        ralph_loop.mkdir(parents=True)
        (ralph_loop / "SKILL.md").write_text(
            "---\nname: ralph-loop\n---\n# Ralph Loop\n",
            encoding="utf-8",
        )

        targets = module.default_targets(self.root)
        ralph_target = next(target for target in targets if target.name == "ralph-codex")
        result = module.check_target(ralph_target, network_enabled=False)

        self.assertEqual(result["status"], "unknown_local_version")
        self.assertEqual(Path(result["local_path"]), ralph_loop)
        self.assertIn(str(ralph_loop), result["candidate_paths"])

if __name__ == "__main__":
    unittest.main(verbosity=2)
