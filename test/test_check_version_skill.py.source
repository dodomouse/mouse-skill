#!/usr/bin/env python3
# Generated working copy: test/test_check_version_skill.py
"""Regression tests for the internal skill-maintenance version auditor."""

from __future__ import annotations

import json
import hashlib
import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = (
    ROOT
    / "wuyong-task-wizard"
    / "internal-modules"
    / "wuyong-skill-maintenance"
    / "scripts"
    / "check_versions.py"
)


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
        encoding="utf-8",
        errors="replace",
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


def digest_file(path: Path) -> str | None:
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def digest_tree(root: Path, *, exclude_git: bool = False) -> list[tuple[str, str]]:
    if not root.exists():
        return []
    result: list[tuple[str, str]] = []
    for path in sorted(root.rglob("*"), key=lambda item: item.as_posix()):
        relative = path.relative_to(root)
        if exclude_git and relative.parts and relative.parts[0] == ".git":
            continue
        if path.is_file():
            result.append((relative.as_posix(), hashlib.sha256(path.read_bytes()).hexdigest()))
    return result


def repository_snapshot(repo: Path) -> dict:
    git_dir = Path(git(repo, "rev-parse", "--absolute-git-dir"))
    return {
        "head": digest_file(git_dir / "HEAD"),
        "index": digest_file(git_dir / "index"),
        "config": digest_file(git_dir / "config"),
        "fetch_head": digest_file(git_dir / "FETCH_HEAD"),
        "packed_refs": digest_file(git_dir / "packed-refs"),
        "refs": digest_tree(git_dir / "refs"),
        "logs": digest_tree(git_dir / "logs"),
        "objects": digest_tree(git_dir / "objects"),
        "worktree": digest_tree(repo, exclude_git=True),
    }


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
        git(self.install, "config", "user.email", "check-version@example.invalid")
        git(self.install, "config", "user.name", "Check Version Test")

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

    def assert_check_does_not_mutate_local_repo(self, expected: dict | None = None) -> dict:
        before = repository_snapshot(self.install)
        result = self.run_custom_check(self.install)
        after = repository_snapshot(self.install)
        self.assertEqual(after, before)
        if expected:
            target = result["targets"][0]
            for key, value in expected.items():
                self.assertEqual(target.get(key), value, key)
        return result

    def test_custom_git_target_reports_up_to_date(self) -> None:
        result = self.assert_check_does_not_mutate_local_repo()
        self.assertEqual(result["status"], "up_to_date")
        target = result["targets"][0]
        self.assertEqual(target["name"], "fixture-skill")
        self.assertEqual(target["status"], "up_to_date")
        self.assertEqual(target["local_head"], self.initial_head)
        self.assertEqual(target["upstream_head"], self.initial_head)
        self.assertEqual(target["remote_head"], self.initial_head)
        self.assertEqual(target["relation"], "equal")
        self.assertEqual(target["ahead_count"], 0)
        self.assertEqual(target["behind_count"], 0)
        self.assertEqual(target["comparison_basis"], "git-ancestry")
        self.assertFalse(target["upgrade_available"])

    def test_custom_git_target_reports_behind(self) -> None:
        new_head = make_commit(self.source, "CHANGELOG.md", "new upstream\n")
        git(self.source, "push", "origin", "main")

        result = self.assert_check_does_not_mutate_local_repo()
        self.assertEqual(result["status"], "update_available")
        target = result["targets"][0]
        self.assertEqual(target["status"], "update_available")
        self.assertEqual(target["remote_head"], new_head)
        self.assertEqual(target["upstream_head"], new_head)
        self.assertEqual(target["relation"], "behind")
        self.assertEqual(target["ahead_count"], 0)
        self.assertEqual(target["behind_count"], 1)
        self.assertEqual(target["comparison_basis"], "git-ancestry")
        self.assertTrue(target["upgrade_available"])
        self.assertIn("upgrade_hint", target)

    def test_custom_git_target_reports_local_ahead_without_update(self) -> None:
        local_head = make_commit(self.install, "LOCAL.md", "local only\n")
        (self.install / "staged.txt").write_text("staged\n", encoding="utf-8")
        git(self.install, "add", "staged.txt")
        (self.install / "README.md").write_text("initial\nunstaged\n", encoding="utf-8")
        (self.install / "untracked.txt").write_text("untracked\n", encoding="utf-8")

        result = self.assert_check_does_not_mutate_local_repo()
        target = result["targets"][0]
        self.assertEqual(result["status"], "local_ahead")
        self.assertEqual(target["status"], "local_ahead")
        self.assertEqual(target["relation"], "ahead")
        self.assertEqual(target["local_head"], local_head)
        self.assertEqual(target["upstream_head"], self.initial_head)
        self.assertEqual(target["ahead_count"], 1)
        self.assertEqual(target["behind_count"], 0)
        self.assertFalse(target["upgrade_available"])

    def test_custom_git_target_reports_diverged_without_direct_upgrade_advice(self) -> None:
        local_head = make_commit(self.install, "LOCAL.md", "local only\n")
        upstream_head = make_commit(self.source, "UPSTREAM.md", "upstream only\n")
        git(self.source, "push", "origin", "main")

        result = self.assert_check_does_not_mutate_local_repo()
        target = result["targets"][0]
        self.assertEqual(result["status"], "diverged")
        self.assertEqual(target["status"], "diverged")
        self.assertEqual(target["relation"], "diverged")
        self.assertEqual(target["local_head"], local_head)
        self.assertEqual(target["upstream_head"], upstream_head)
        self.assertEqual(target["ahead_count"], 1)
        self.assertEqual(target["behind_count"], 1)
        self.assertTrue(target["upgrade_available"])
        rendered = load_check_versions_module().render_text(result)
        self.assertIn("manual", rendered.lower())
        self.assertNotIn("upgrade_hint:", rendered)

    def test_missing_local_target_reports_not_installed_without_update_claim(self) -> None:
        result = self.run_custom_check(self.root / "missing")
        self.assertEqual(result["status"], "not_installed")
        target = result["targets"][0]
        self.assertEqual(target["status"], "not_installed")
        self.assertEqual(target["relation"], "not_installed")
        self.assertIsNone(target["ahead_count"])
        self.assertIsNone(target["behind_count"])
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
        self.assertEqual(target["relation"], "upstream_unreachable")
        self.assertIsNone(target["ahead_count"])
        self.assertIsNone(target["behind_count"])
        self.assertEqual(target["comparison_basis"], "not-compared")
        self.assertFalse(target["upgrade_available"])
        self.assertEqual(target["reason"], "network_disabled")
        self.assertNotIn("No external skill updates found.", load_check_versions_module().render_text(result))

    def test_existing_non_git_path_preserves_legacy_status_and_adds_relation(self) -> None:
        non_git = self.root / "non-git"
        non_git.mkdir()
        (non_git / "SKILL.md").write_text("# fixture\n", encoding="utf-8")

        result = self.run_custom_check(non_git)
        target = result["targets"][0]
        self.assertEqual(target["status"], "unknown_local_version")
        self.assertEqual(target["relation"], "not_git")
        self.assertIsNone(target["ahead_count"])
        self.assertIsNone(target["behind_count"])
        self.assertEqual(target["comparison_basis"], "not-compared")

    def test_remote_symbolic_head_selects_exact_nonstandard_default_branch(self) -> None:
        git(self.source, "checkout", "-b", "develop")
        develop_head = make_commit(self.source, "DEVELOP.md", "develop\n")
        git(self.source, "push", "origin", "develop")
        git(self.remote, "symbolic-ref", "HEAD", "refs/heads/develop")
        develop_install = self.root / "develop install [] & 中文"
        git(self.root, "clone", str(self.remote), str(develop_install))

        result = self.run_custom_check(develop_install)
        target = result["targets"][0]
        self.assertEqual(target["relation"], "equal")
        self.assertEqual(target["upstream_branch"], "develop")
        self.assertEqual(target["remote_branch"], "develop")
        self.assertEqual(target["upstream_head"], develop_head)

    def test_dangerous_git_transport_and_option_like_upstream_are_rejected(self) -> None:
        module = load_check_versions_module()
        self.assertFalse(module.is_safe_upstream("ext::sh -c echo-danger"))
        self.assertFalse(module.is_safe_upstream("--upload-pack=malicious"))
        self.assertFalse(module.is_safe_upstream("evil://target"))
        self.assertFalse(module.is_safe_upstream("git@example.invalid:repo.git"))
        self.assertTrue(module.is_safe_upstream("https://example.invalid/repo.git"))
        self.assertTrue(module.is_safe_upstream(str(self.remote)))
        self.assertTrue(module.is_safe_upstream(self.remote.as_uri()))

    def test_credential_like_upstreams_are_rejected_and_redacted_from_all_outputs(self) -> None:
        module = load_check_versions_module()
        cases = (
            (
                "https://host.invalid/repo?access_token=TOP_SECRET_QUERY_123",
                "TOP_SECRET_QUERY_123",
            ),
            (
                "https://host.invalid/repo#token=TOP_SECRET_FRAGMENT_456",
                "TOP_SECRET_FRAGMENT_456",
            ),
            (
                "https://user:p@TOP_SECRET_TAIL@host.invalid/repo",
                "TOP_SECRET_TAIL",
            ),
        )
        for upstream, secret in cases:
            with self.subTest(upstream=upstream):
                self.assertFalse(module.is_safe_upstream(upstream))
                args = module.parse_args(
                    [
                        "--custom",
                        "credential-fixture",
                        "--local-path",
                        str(self.install),
                        "--upstream",
                        upstream,
                    ]
                )
                target = module.targets_from_args(args)[0]
                result = module.check_target(target, network_enabled=False)
                self.assertEqual(result["upstream"], "[redacted-invalid-upstream]")
                forced_behind = dict(result)
                forced_behind.update(
                    {"status": "update_available", "relation": "behind", "upgrade_available": True}
                )
                rendered_text = module.render_text(
                    {
                        "status": "update_available",
                        "checked_at": "fixture",
                        "updates_available": ["credential-fixture"],
                        "targets": [forced_behind],
                    }
                )
                surfaces = (json.dumps(result, ensure_ascii=False), result["upgrade_hint"], rendered_text)
                self.assertTrue(all(secret not in surface for surface in surfaces))

    def test_git_control_environment_cannot_redirect_object_writes(self) -> None:
        new_head = make_commit(self.source, "UPSTREAM.md", "upstream only\n")
        git(self.source, "push", "origin", "main")
        before = repository_snapshot(self.install)
        git_dir = Path(git(self.install, "rev-parse", "--absolute-git-dir"))
        key = "GIT_OBJECT_DIRECTORY"
        previous = os.environ.get(key)
        os.environ[key] = str(git_dir / "objects")
        try:
            result = self.run_custom_check(self.install)
        finally:
            if previous is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = previous
        target = result["targets"][0]
        self.assertEqual(target["relation"], "behind")
        self.assertEqual(target["upstream_head"], new_head)
        self.assertEqual(repository_snapshot(self.install), before)

        module = load_check_versions_module()
        poisoned = {
            "PATH": os.environ.get("PATH", ""),
            "GIT_OBJECT_DIRECTORY": "outside-objects",
            "GIT_ALTERNATE_OBJECT_DIRECTORIES": "outside-alternates",
            "GIT_DIR": "outside-git-dir",
            "GIT_COMMON_DIR": "outside-common-dir",
            "GIT_WORK_TREE": "outside-work-tree",
            "GIT_INDEX_FILE": "outside-index",
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "url.evil.insteadOf",
            "GIT_CONFIG_VALUE_0": "https://",
            "GIT_CONFIG_PARAMETERS": "'protocol.evil.allow=always'",
            "GIT_SSH_COMMAND": "malicious-ssh",
            "GIT_ASKPASS": "malicious-askpass",
        }
        sanitized = module.sanitized_git_environment(poisoned)
        for name in poisoned:
            if name != "PATH":
                self.assertNotEqual(sanitized.get(name), poisoned[name], name)
        self.assertEqual(sanitized["GIT_TERMINAL_PROMPT"], "0")
        self.assertEqual(sanitized["GCM_INTERACTIVE"], "Never")

    def test_detached_remote_head_compares_exact_advertised_head(self) -> None:
        git(self.source, "checkout", "-b", "develop")
        develop_head = make_commit(self.source, "DEVELOP.md", "develop\n")
        git(self.source, "push", "origin", "develop")
        git(self.remote, "symbolic-ref", "HEAD", "refs/heads/develop")
        develop_install = self.root / "detached-head-install"
        git(self.root, "clone", str(self.remote), str(develop_install))
        (self.remote / "HEAD").write_text(develop_head + "\n", encoding="ascii")

        before = repository_snapshot(develop_install)
        result = self.run_custom_check(develop_install)
        target = result["targets"][0]
        self.assertEqual(target["relation"], "equal")
        self.assertEqual(target["local_head"], develop_head)
        self.assertEqual(target["upstream_head"], develop_head)
        self.assertIsNone(target["upstream_branch"])
        self.assertIsNone(target["remote_branch"])
        self.assertEqual(repository_snapshot(develop_install), before)

    def test_relation_comparison_writes_only_to_temporary_object_store(self) -> None:
        module = load_check_versions_module()
        calls: list[tuple[list[str], Path | None]] = []

        def recording_runner(args, cwd=None, timeout=20):
            calls.append((list(args), Path(cwd).resolve() if cwd else None))
            return module.run_git(args, cwd=cwd, timeout=timeout)

        before = repository_snapshot(self.install)
        result = module.compare_git_relation(
            local_repo=self.install,
            upstream=str(self.remote),
            upstream_branch="main",
            git_runner=recording_runner,
        )
        self.assertEqual(result["relation"], "equal")
        self.assertEqual(repository_snapshot(self.install), before)
        forbidden = {"pull", "checkout", "reset", "merge", "rebase", "commit", "add", "update-ref"}
        self.assertFalse(any(forbidden.intersection(args) for args, _cwd in calls))
        mutable_calls = [(args, cwd) for args, cwd in calls if "init" in args or "fetch" in args]
        self.assertTrue(mutable_calls)
        for args, cwd in mutable_calls:
            rendered = " ".join(args)
            self.assertIsNotNone(cwd)
            self.assertNotIn(str(self.install.resolve()), rendered if "fetch" not in args else "")
            if cwd is not None:
                self.assertFalse(cwd == self.install.resolve() or self.install.resolve() in cwd.parents)
        temporary_roots = {
            cwd.parent
            for args, cwd in mutable_calls
            if cwd is not None and cwd.name == "relation.git"
        }
        self.assertTrue(temporary_roots)
        self.assertTrue(all(not path.exists() for path in temporary_roots))

    def test_timeout_is_upstream_unreachable_without_false_counts(self) -> None:
        module = load_check_versions_module()

        def timeout_runner(args, cwd=None, timeout=20):
            if "ls-remote" in args:
                raise subprocess.TimeoutExpired(cmd=list(args), timeout=timeout)
            return module.run_git(args, cwd=cwd, timeout=timeout)

        target = module.CheckTarget(
            name="timeout-fixture",
            local_paths=(str(self.install),),
            upstream=str(self.remote),
            upgrade_hint="never executed",
        )
        result = module.check_target(target, git_runner=timeout_runner)
        self.assertEqual(result["status"], "upstream_unreachable")
        self.assertEqual(result["relation"], "upstream_unreachable")
        self.assertIsNone(result["ahead_count"])
        self.assertIsNone(result["behind_count"])
        self.assertEqual(result["comparison_basis"], "not-compared")
        self.assertEqual(result["reason"], "git_timeout")

    def test_missing_branch_and_shallow_history_fail_closed(self) -> None:
        module = load_check_versions_module()
        missing = module.compare_git_relation(
            local_repo=self.install,
            upstream=str(self.remote),
            upstream_branch="missing-branch",
        )
        self.assertEqual(missing["relation"], "upstream_unreachable")
        self.assertIsNone(missing["ahead_count"])
        self.assertEqual(missing["reason"], "upstream_branch_fetch_failed")

        shallow = self.root / "shallow install"
        git(self.root, "clone", "--depth", "1", self.remote.as_uri(), str(shallow))
        shallow_result = module.compare_git_relation(
            local_repo=shallow,
            upstream=str(self.remote),
            upstream_branch="main",
        )
        self.assertEqual(shallow_result["relation"], "upstream_unreachable")
        self.assertEqual(shallow_result["reason"], "shallow_history_unverified")
        self.assertIsNone(shallow_result["ahead_count"])

        shallow_target = module.CheckTarget(
            name="shallow-fixture",
            local_paths=(str(shallow),),
            upstream=str(self.remote),
            upgrade_hint="never executed",
        )
        checked = module.check_target(shallow_target)
        self.assertEqual(checked["status"], "upstream_unreachable")
        self.assertEqual(checked["reason"], "shallow_history_unverified")
        self.assertEqual(checked["local_head"], git(shallow, "rev-parse", "HEAD"))

    def test_repo_subdirectory_and_credential_redaction_are_safe(self) -> None:
        module = load_check_versions_module()
        nested = self.install / "nested" / "skill"
        nested.mkdir(parents=True)
        result = self.run_custom_check(nested)
        self.assertEqual(result["targets"][0]["relation"], "equal")
        redacted = module.redact_upstream("https://user:secret@example.invalid/repo.git")
        self.assertNotIn("secret", redacted)
        self.assertEqual(redacted, "[redacted-invalid-upstream]")

    def test_mixed_target_status_aggregates_to_partial_without_update(self) -> None:
        module = load_check_versions_module()
        result = module.aggregate_status(
            [
                {"status": "up_to_date"},
                {"status": "not_installed"},
            ]
        )
        self.assertEqual(result, "partial")

    def test_aggregate_prefers_diverged_then_update_available(self) -> None:
        module = load_check_versions_module()
        self.assertEqual(module.aggregate_status([{"status": "diverged"}, {"status": "up_to_date"}]), "diverged")
        self.assertEqual(
            module.aggregate_status([{"status": "update_available"}, {"status": "local_ahead"}]),
            "update_available",
        )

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
        self.assertEqual(result["relation"], "not_git")
        self.assertEqual(Path(result["local_path"]), ralph_loop)
        self.assertIn(str(ralph_loop), result["candidate_paths"])

    def test_capability_declares_internal_read_only_audit(self) -> None:
        capability = json.loads(
            (
                ROOT
                / "wuyong-task-wizard"
                / "internal-modules"
                / "wuyong-skill-maintenance"
                / "module.capability.json"
            ).read_text(encoding="utf-8")
        )
        self.assertEqual(capability["module"]["role"], "audit")
        self.assertFalse(capability["module"]["public_discoverable"])
        scheduling = capability["scheduling"]
        self.assertEqual(scheduling["activation_priority"], "manual")
        self.assertEqual(scheduling["compatible_skills"], [])
        self.assertNotIn("habit_mode_requirement", scheduling)
        self.assertNotIn("wuyong-habit", json.dumps(capability, ensure_ascii=False))

if __name__ == "__main__":
    unittest.main(verbosity=2)
