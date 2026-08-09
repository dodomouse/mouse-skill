#!/usr/bin/env python3
"""Regression tests for Scope Drift autonomy and retained hard boundaries."""

from __future__ import annotations

import importlib.util
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parent.parent
SCOPE = ROOT / "wuyong-task-wizard" / "internal-runtime" / "scope-lock"


def load():
    spec = importlib.util.spec_from_file_location("scope_drift_test", SCOPE / "scope_guard.py")
    if spec is None or spec.loader is None:
        raise RuntimeError("Scope Guard unavailable")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def load_deployed():
    path = ROOT / "wuyong-task-wizard" / "internal-runtime" / "foundation" / "assets" / "runtime" / "scope_guard.py"
    spec = importlib.util.spec_from_file_location("scope_drift_deployed_test", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("deployed Scope Guard unavailable")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


guard = load()


def git(root: Path, *args: str) -> None:
    result = subprocess.run(
        ["git", "-C", str(root), *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        shell=False,
        check=False,
    )
    if result.returncode:
        raise AssertionError(result.stderr.decode("utf-8", "replace"))


def write(root: Path, relative: str, text: str) -> None:
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def init_repository(root: Path) -> None:
    root.mkdir(parents=True)
    git(root, "init", "-b", "main")
    git(root, "config", "user.name", "Scope Test")
    git(root, "config", "user.email", "scope-test@example.invalid")
    write(root, "src/a.py", "value = 1\n")
    git(root, "add", ".")
    git(root, "commit", "-m", "initial")


def contract(**extra):
    result = {
        "primary_goal": "repair feature",
        "acceptance": [{"id": "A1", "criterion": "feature works"}],
        "expected_write_paths": ["src/a.py"],
        "no_touch": ["vendor"],
    }
    result.update(extra)
    return result


def canonical_update(session: dict, **extra) -> dict:
    result = json.loads(json.dumps(session["scope_contract"]))
    result.update(extra)
    return result


def catalog_entry(repo: Path, target: str, *, kind: str = "test_failure") -> tuple[str, dict]:
    entry = {
        "kind": kind,
        "status": "current",
        "command": ["pytest", target],
        "source": "src/a.py",
        "target": target,
        "returncode": 1,
        "oracle": {"type": "exit_code", "status": "fail"},
    }
    digest = "sha256:" + hashlib.sha256(guard.stable_json(entry).encode("utf-8")).hexdigest()
    return digest, entry


def acceptance_pass(repo: Path) -> tuple[str, dict]:
    entry = {
        "status": "current",
        "command": ["pytest", "tests"],
        "source": "src/a.py",
        "returncode": 0,
        "oracle": {"type": "exit_code", "status": "pass"},
    }
    digest = "sha256:" + hashlib.sha256(guard.stable_json(entry).encode("utf-8")).hexdigest()
    return digest, entry


class ScopeDriftTests(unittest.TestCase):
    def _legacy_session_payload(self, session: dict) -> dict:
        repository = Path(session["repository_root"])
        baseline = {
            key: value
            for key, value in session["scope_baseline"].items()
            if key != "branch"
        }
        untracked = set(baseline.get("untracked_files") or [])
        ignored = set(baseline.get("ignored_files") or [])
        legacy_states: dict[str, dict] = {}
        for path in baseline.get("preexisting_dirty_files") or []:
            if path in untracked or path in ignored:
                target = repository / path
                content = hashlib.sha256(target.read_bytes()).hexdigest()
                kind = "ignored" if path in ignored else "untracked"
                identity = {
                    "entry_kind": "file",
                    "content_sha256": content,
                    "mode": target.lstat().st_mode & 0o7777,
                }
                legacy_states[path] = {
                    "kind": kind,
                    **identity,
                    "fingerprint": guard.git_scope.sha256_value(identity),
                    "patch_atoms": {},
                }
            else:
                patch = subprocess.run(
                    [
                        "git",
                        "-C",
                        str(repository),
                        "diff",
                        "--no-ext-diff",
                        "--binary",
                        session["baseline_head_sha"],
                        "--",
                        path,
                    ],
                    stdout=subprocess.PIPE,
                    check=True,
                ).stdout
                legacy_states[path] = {
                    "kind": "tracked",
                    "fingerprint": hashlib.sha256(patch).hexdigest(),
                    "patch_atoms": {},
                }
        baseline["file_states"] = legacy_states
        kernel = session["scope_contract"]["task_scope_kernel"]
        legacy_contract = {
            "scope_semantics_version": 2,
            "primary_goal": kernel["primary_goal"],
            "primary_output": kernel["primary_output"],
            "acceptance": kernel["user_acceptance"],
            "out_of_scope": kernel["non_goals"],
            "constraints": kernel["user_constraints"],
            "no_touch": kernel["explicit_no_touch"],
            "expected_write_paths": session["scope_contract"]["expected_write_paths"],
            "expected_write_roots": session["scope_contract"]["expected_write_roots"],
            "excluded_write_paths": session["scope_contract"]["excluded_write_paths"],
            "authorized_dirty_files": [],
            "authorized_dirty_file_reason": {},
            "authorized_scope_expansions": [],
            "resolved_decisions": [],
            "change_budget": {"expected_files": 1},
        }
        payload = {
            "session_id": session["scope_session_id"],
            "repository_root": session["repository_root"],
            "status": session["status"],
            "scope_contract": legacy_contract,
            "scope_contract_sha256": guard.git_scope.sha256_value(legacy_contract),
            "scope_baseline": baseline,
            "baseline_head_sha": session["baseline_head_sha"],
            "baseline_dirty_snapshot_hash": guard.git_scope.sha256_value(
                {
                    "dirty": baseline["preexisting_dirty_files"],
                    "states": legacy_states,
                }
            ),
            "baseline_patch_hashes": {
                path: state["fingerprint"] for path, state in legacy_states.items()
            },
            "created_at": session["created_at"],
            "created_by_pid": 1,
            "path_authorizations": {},
            "consumed_decision_receipt_sha256s": [],
        }
        return guard.git_scope._with_integrity(payload)

    def test_integrity_valid_legacy_session_migrates_without_retired_gates(self):
        with tempfile.TemporaryDirectory(prefix="scope-legacy-") as temp:
            root = Path(temp)
            repo, sessions = root / "repo", root / "sessions"
            init_repository(repo)
            current = guard.create_session(repo, contract(), session_root=sessions)
            legacy = self._legacy_session_payload(current)
            session_path = sessions / f"{current['scope_session_id']}.json"
            session_path.write_text(json.dumps(legacy), encoding="utf-8")

            migrated = guard.git_scope.load_scope_session(
                current["scope_session_id"], sessions
            )
            self.assertEqual(migrated["schema_version"], 5)
            self.assertEqual(
                migrated["scope_session_id"], current["scope_session_id"]
            )
            self.assertEqual(migrated["baseline_branch"], "")
            self.assertTrue(migrated["repository_identity_sha256"])
            self.assertEqual(migrated["active_write_leases"], [])
            for retired in (
                "session_id",
                "path_authorizations",
                "consumed_decision_receipt_sha256s",
            ):
                self.assertNotIn(retired, migrated)
            self.assertEqual(migrated["scope_contract"]["scope_semantics_version"], 3)
            for retired in (
                "authorized_dirty_files",
                "authorized_dirty_file_reason",
                "authorized_scope_expansions",
                "resolved_decisions",
                "change_budget",
            ):
                self.assertNotIn(retired, migrated["scope_contract"])

            before_rejected_update = session_path.read_bytes()
            with self.assertRaisesRegex(ValueError, "live Git branch"):
                guard.update_session(
                    current["scope_session_id"],
                    {
                        "updated_scope_contract": canonical_update(current),
                        "reconciled_baseline_branch": "other",
                    },
                    session_root=sessions,
                )
            self.assertEqual(session_path.read_bytes(), before_rejected_update)

            updated = guard.update_session(
                current["scope_session_id"],
                {
                    "updated_scope_contract": canonical_update(
                        current, expected_write_paths=["src/a.py", "src/support.py"]
                    ),
                    "reconciled_baseline_branch": "main",
                },
                session_root=sessions,
            )
            self.assertEqual(updated["status"], "scope_session_updated")
            self.assertTrue(updated["baseline_branch_reconciled"])
            persisted = json.loads(session_path.read_text(encoding="utf-8"))
            self.assertEqual(persisted["schema_version"], 5)
            self.assertNotIn("session_id", persisted)
            self.assertEqual(persisted["baseline_branch"], "main")
            with self.assertRaisesRegex(ValueError, "concurrent update"):
                guard.git_scope.update_scope_session(migrated, sessions)

            write(repo, "src/a.py", "value = 2\n")
            audit = guard.audit_diff(
                current["scope_session_id"],
                change_scope_map=[
                    {"file": "src/a.py", "reason": "requested_change"}
                ],
                session_root=sessions,
            )
            self.assertEqual(audit["status"], "in_scope")
            self.assertIn("src/a.py", audit["actual_changed_files"])

            registered = guard.register_active_writes(
                current["scope_session_id"],
                {"write_paths": ["src/a.py"]},
                session_root=sessions,
            )
            self.assertEqual(registered["status"], "write_set_registered")

    def test_legacy_session_migration_rejects_identity_or_integrity_mismatch(self):
        with tempfile.TemporaryDirectory(prefix="scope-legacy-invalid-") as temp:
            root = Path(temp)
            repo, sessions = root / "repo", root / "sessions"
            init_repository(repo)
            current = guard.create_session(repo, contract(), session_root=sessions)
            session_path = sessions / f"{current['scope_session_id']}.json"

            tampered = self._legacy_session_payload(current)
            tampered["status"] = "closed"
            session_path.write_text(json.dumps(tampered), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "integrity mismatch"):
                guard.git_scope.load_scope_session(
                    current["scope_session_id"], sessions
                )

            wrong_identity = self._legacy_session_payload(current)
            wrong_identity["session_id"] = "f" * 32
            wrong_identity = guard.git_scope._with_integrity(wrong_identity)
            session_path.write_text(json.dumps(wrong_identity), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "identity mismatch"):
                guard.git_scope.load_scope_session(
                    current["scope_session_id"], sessions
                )

            wrong_repository_identity = self._legacy_session_payload(current)
            wrong_repository_identity["repository_identity_sha256"] = "0" * 64
            wrong_repository_identity = guard.git_scope._with_integrity(
                wrong_repository_identity
            )
            session_path.write_text(
                json.dumps(wrong_repository_identity), encoding="utf-8"
            )
            with self.assertRaisesRegex(ValueError, "repository identity mismatch"):
                guard.git_scope.load_scope_session(
                    current["scope_session_id"], sessions
                )

            half_migrated = self._legacy_session_payload(current)
            half_migrated["scope_session_id"] = half_migrated.pop("session_id")
            half_migrated["schema_version"] = 4
            half_migrated = guard.git_scope._with_integrity(half_migrated)
            session_path.write_text(json.dumps(half_migrated), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "unsupported.*schema"):
                guard.git_scope.load_scope_session(
                    current["scope_session_id"], sessions
                )

            inconsistent_branch = dict(current)
            inconsistent_branch["baseline_branch"] = "other"
            inconsistent_branch = guard.git_scope._with_integrity(
                inconsistent_branch
            )
            session_path.write_text(
                json.dumps(inconsistent_branch), encoding="utf-8"
            )
            with self.assertRaisesRegex(ValueError, "baseline branch mismatch"):
                guard.git_scope.load_scope_session(
                    current["scope_session_id"], sessions
                )

    def test_legacy_migration_rejects_malformed_baseline_without_rewriting(self):
        with tempfile.TemporaryDirectory(prefix="scope-legacy-baseline-shape-") as temp:
            root = Path(temp)
            repo, sessions = root / "repo", root / "sessions"
            init_repository(repo)
            current = guard.create_session(repo, contract(), session_root=sessions)
            session_path = sessions / f"{current['scope_session_id']}.json"

            malformed_cases = (
                (
                    "scope baseline is unavailable",
                    lambda payload: payload["scope_baseline"].update(
                        {"scope_baseline_status": "unavailable"}
                    ),
                ),
                (
                    "scope baseline file_states must be an object",
                    lambda payload: payload["scope_baseline"].update(
                        {"file_states": []}
                    ),
                ),
            )
            for expected_error, mutate in malformed_cases:
                with self.subTest(expected_error=expected_error):
                    malformed = self._legacy_session_payload(current)
                    mutate(malformed)
                    malformed = guard.git_scope._with_integrity(malformed)
                    session_path.write_text(json.dumps(malformed), encoding="utf-8")
                    before_load = session_path.read_bytes()

                    with self.assertRaisesRegex(ValueError, expected_error):
                        guard.git_scope.load_scope_session(
                            current["scope_session_id"], sessions
                        )
                    self.assertEqual(session_path.read_bytes(), before_load)

    def test_legacy_migration_rejects_resigned_dirty_and_patch_hash_mismatch(self):
        with tempfile.TemporaryDirectory(prefix="scope-legacy-nested-hash-") as temp:
            root = Path(temp)
            repo, sessions = root / "repo", root / "sessions"
            init_repository(repo)
            write(repo, "src/a.py", "value = 2\n")
            current = guard.create_session(repo, contract(), session_root=sessions)
            session_path = sessions / f"{current['scope_session_id']}.json"

            mismatch_cases = (
                (
                    "legacy scope baseline state hash mismatch",
                    lambda payload: payload.update(
                        {"baseline_dirty_snapshot_hash": "0" * 64}
                    ),
                ),
                (
                    "legacy scope baseline patch hashes mismatch",
                    lambda payload: payload["baseline_patch_hashes"].update(
                        {"src/a.py": "0" * 64}
                    ),
                ),
            )
            for expected_error, mutate in mismatch_cases:
                with self.subTest(expected_error=expected_error):
                    mismatched = self._legacy_session_payload(current)
                    mutate(mismatched)
                    mismatched = guard.git_scope._with_integrity(mismatched)
                    session_path.write_text(json.dumps(mismatched), encoding="utf-8")
                    before_load = session_path.read_bytes()

                    with self.assertRaisesRegex(ValueError, expected_error):
                        guard.git_scope.load_scope_session(
                            current["scope_session_id"], sessions
                        )
                    self.assertEqual(session_path.read_bytes(), before_load)

    def test_legacy_migration_is_persisted_once_outside_current_hot_path(self):
        with tempfile.TemporaryDirectory(prefix="scope-legacy-load-only-") as temp:
            root = Path(temp)
            repo, sessions = root / "repo", root / "sessions"
            init_repository(repo)
            current = guard.create_session(repo, contract(), session_root=sessions)
            legacy = self._legacy_session_payload(current)
            session_path = sessions / f"{current['scope_session_id']}.json"
            session_path.write_text(json.dumps(legacy), encoding="utf-8")
            migrated = guard.git_scope.load_scope_session(
                current["scope_session_id"], sessions
            )

            self.assertEqual(migrated["schema_version"], 5)
            persisted = json.loads(session_path.read_text(encoding="utf-8"))
            self.assertEqual(persisted["schema_version"], 5)
            with guard.git_scope.runtime_profile() as profile:
                guard.git_scope.load_scope_session(
                    current["scope_session_id"], sessions
                )
            self.assertEqual(profile["git_process_count"], 0)
            self.assertNotIn("legacy_session_upgrade", profile["phase_ms"])

    def test_legacy_reconciliation_rejects_advanced_head_without_rewriting(self):
        with tempfile.TemporaryDirectory(prefix="scope-legacy-advanced-head-") as temp:
            root = Path(temp)
            repo, sessions = root / "repo", root / "sessions"
            init_repository(repo)
            current = guard.create_session(repo, contract(), session_root=sessions)
            legacy = self._legacy_session_payload(current)
            session_path = sessions / f"{current['scope_session_id']}.json"
            session_path.write_text(json.dumps(legacy), encoding="utf-8")

            write(repo, "src/advanced.py", "advanced = True\n")
            git(repo, "add", "src/advanced.py")
            git(repo, "commit", "-m", "advance head")
            with self.assertRaisesRegex(ValueError, "unchanged baseline HEAD"):
                guard.update_session(
                    current["scope_session_id"],
                    {
                        "updated_scope_contract": canonical_update(current),
                        "reconciled_baseline_branch": "main",
                    },
                    session_root=sessions,
                )
            persisted = json.loads(session_path.read_text(encoding="utf-8"))
            self.assertEqual(persisted["schema_version"], 5)
            self.assertEqual(persisted["baseline_head_sha"], current["baseline_head_sha"])

    def test_legacy_dirty_baseline_keeps_original_fingerprint_semantics(self):
        with tempfile.TemporaryDirectory(prefix="scope-legacy-dirty-") as temp:
            root = Path(temp)
            repo, sessions = root / "repo", root / "sessions"
            init_repository(repo)
            write(repo, ".gitignore", "*.ignored\n")
            git(repo, "add", ".gitignore")
            git(repo, "commit", "-m", "ignore fixture")
            write(repo, "src/a.py", "value = 2\n")
            write(repo, "src/staged.py", "staged = 1\n")
            git(repo, "add", "src/staged.py")
            write(repo, "notes.txt", "untracked\n")
            write(repo, "cache.ignored", "ignored\n")

            current = guard.create_session(repo, contract(), session_root=sessions)
            legacy = self._legacy_session_payload(current)
            session_path = sessions / f"{current['scope_session_id']}.json"
            session_path.write_text(json.dumps(legacy), encoding="utf-8")
            guard.update_session(
                current["scope_session_id"],
                {
                    "updated_scope_contract": canonical_update(current),
                    "reconciled_baseline_branch": "main",
                },
                session_root=sessions,
            )

            unchanged = guard.audit_diff(
                current["scope_session_id"], session_root=sessions
            )
            self.assertEqual(unchanged["status"], "in_scope")
            self.assertEqual(unchanged["actual_changed_files"], [])

            write(repo, "src/a.py", "value = 3\n")
            write(repo, "src/staged.py", "staged = 2\n")
            write(repo, "notes.txt", "untracked changed\n")
            write(repo, "cache.ignored", "ignored changed\n")
            staged_digest, staged_evidence = catalog_entry(repo, "src/staged.py")
            changed = guard.audit_diff(
                current["scope_session_id"],
                change_scope_map=[
                    {"file": "src/a.py", "reason": "requested_change"},
                    {
                        "file": "src/staged.py",
                        "reason": "required_support",
                        "rationale": "staged support fixture",
                        "support_evidence": {
                            "kind": "test_failure",
                            "source": "src/a.py",
                            "evidence_digest": staged_digest,
                        },
                    },
                    {
                        "file": "notes.txt",
                        "reason": "generated_or_tool_output",
                    },
                    {
                        "file": "cache.ignored",
                        "reason": "generated_or_tool_output",
                    },
                ],
                support_evidence_catalog={staged_digest: staged_evidence},
                session_root=sessions,
            )
            self.assertEqual(changed["status"], "in_scope")
            self.assertEqual(
                set(changed["actual_changed_files"]),
                {"src/a.py", "src/staged.py", "notes.txt", "cache.ignored"},
            )

    def test_necessary_supporting_files_need_no_prewrite_authorization(self):
        with tempfile.TemporaryDirectory(prefix="scope-support-") as temp:
            repo = Path(temp) / "repo"
            init_repository(repo)
            write(repo, "include/b.h", "declaration\n")
            write(repo, "src/c.py", "implementation\n")
            first_digest, first_entry = catalog_entry(repo, "include/b.h")
            second_digest, second_entry = catalog_entry(repo, "src/c.py")
            result = guard.evaluate_scope_lock(
                {
                    **contract(), "repository_root": str(repo),
                    "actual_changed_files": ["src/a.py", "include/b.h", "src/c.py", "tests/test_a.py"],
                    "support_evidence_catalog": {first_digest: first_entry, second_digest: second_entry},
                    "change_scope_map": [
                        {"file": "include/b.h", "reason": "required_support", "support_evidence": {"kind": "test_failure", "source": "src/a.py", "evidence_digest": first_digest}},
                        {"file": "src/c.py", "reason": "required_support", "support_evidence": {"kind": "test_failure", "source": "src/a.py", "evidence_digest": second_digest}},
                        {"file": "tests/test_a.py", "reason": "test_or_verification_support"},
                    ],
                }
            )
        self.assertEqual(result["status"], "in_scope")
        self.assertNotIn("prewrite_authorization_required", result)
        self.assertNotIn("scope_expansion_required_files", result)
        self.assertNotIn("needs_user_decision_files", result)

    def test_claim_mismatch_is_diagnostic_and_git_actual_is_authoritative(self):
        with tempfile.TemporaryDirectory(prefix="scope-claim-") as temp:
            repo = Path(temp) / "repo"
            init_repository(repo)
            write(repo, "src/b.py", "support\n")
            digest, entry = catalog_entry(repo, "src/b.py")
            result = guard.evaluate_scope_lock(
                {
                    **contract(), "repository_root": str(repo),
                    "actual_changed_files": ["src/a.py", "src/b.py"],
                    "claimed_changed_files": ["src/a.py", "missing.py"],
                    "support_evidence_catalog": {digest: entry},
                    "change_scope_map": [{"file": "src/b.py", "reason": "required_support", "support_evidence": {"kind": "test_failure", "source": "src/a.py", "evidence_digest": digest}}],
                }
            )
        self.assertEqual(result["status"], "in_scope")
        self.assertFalse(result["changed_file_claim_matches"])
        self.assertEqual(result["unreported_actual_files"], ["src/b.py"])
        self.assertEqual(result["claimed_but_unchanged_files"], ["missing.py"])
        self.assertTrue(result["claim_mismatch_is_diagnostic"])

    def test_unexplained_source_change_is_blocked_until_final_mapping_exists(self):
        result = guard.evaluate_scope_lock(
            {**contract(), "actual_changed_files": ["src/unexplained.py"]}
        )
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["reason"], "unrelated_change")
        self.assertEqual(result["unrelated_change_files"], ["src/unexplained.py"])

    def test_expected_root_is_advisory_not_an_automatic_requested_mapping(self):
        result = guard.evaluate_scope_lock(
            {
                **contract(expected_write_roots=[{"path": "src", "recursive": True}]),
                "actual_changed_files": ["src/unexplained.py"],
            }
        )
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["unrelated_change_files"], ["src/unexplained.py"])

    def test_no_touch_and_repository_boundary_remain_hard(self):
        result = guard.evaluate_scope_lock(
            {**contract(), "actual_changed_files": ["vendor/private.py"]}
        )
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["reason"], "no_touch_violation")
        for invalid in ("../outside", "/absolute", "C:/outside", "https://outside"):
            with self.assertRaises(ValueError):
                guard.normalize_path(invalid)

    def test_final_audit_closes_only_an_in_scope_session(self):
        with tempfile.TemporaryDirectory(prefix="scope-final-lifecycle-") as temp:
            root = Path(temp)
            blocked_repo, passed_repo = root / "blocked", root / "passed"
            blocked_sessions, passed_sessions = root / "blocked-sessions", root / "passed-sessions"
            init_repository(blocked_repo)
            init_repository(passed_repo)

            blocked_session = guard.create_session(
                blocked_repo, contract(), session_root=blocked_sessions
            )
            write(blocked_repo, "notes/unrelated.md", "not part of this task\n")
            blocked = guard.audit_diff(
                blocked_session["scope_session_id"],
                phase="final",
                session_root=blocked_sessions,
            )
            self.assertEqual(blocked["status"], "blocked")
            self.assertFalse(blocked["session_closed"])
            self.assertEqual(
                guard.git_scope.load_scope_session(
                    blocked_session["scope_session_id"], blocked_sessions
                )["status"],
                "active",
            )

            passed_session = guard.create_session(
                passed_repo, contract(), session_root=passed_sessions
            )
            write(passed_repo, "src/a.py", "value = 2\n")
            pass_digest, pass_entry = acceptance_pass(passed_repo)
            passed = guard.audit_diff(
                passed_session["scope_session_id"],
                support_evidence_catalog={pass_digest: pass_entry},
                acceptance_evidence=[{"acceptance_id": "A1", "evidence_digest": pass_digest}],
                verification_status="pass",
                completion_result="feature repaired",
                phase="final",
                session_root=passed_sessions,
            )
            self.assertEqual(passed["status"], "in_scope")
            self.assertTrue(passed["session_closed"])
            self.assertTrue(passed["completion_stop"]["stop_modifying"])
            with self.assertRaisesRegex(ValueError, "closed or invalid"):
                guard.git_scope.load_scope_session(
                    passed_session["scope_session_id"], passed_sessions
                )
            self.assertEqual(
                guard.git_scope.load_scope_session(
                    passed_session["scope_session_id"],
                    passed_sessions,
                    require_active=False,
                )["status"],
                "closed",
            )

    def test_managed_runtime_roots_are_volatile_scope_evidence(self):
        with tempfile.TemporaryDirectory(prefix="scope-managed-runtime-") as temp:
            root = Path(temp)
            repo, sessions = root / "repo", root / "sessions"
            init_repository(repo)
            write(repo, ".gitignore", "codex_artifact/\ncodex_context/\n")
            git(repo, "add", ".gitignore")
            git(repo, "commit", "-m", "ignore managed runtime roots")
            write(repo, "codex_artifact/old.log", "pre-task evidence\n")
            write(repo, "codex_context/old.json", "{}\n")

            session = guard.create_session(repo, contract(), session_root=sessions)
            excluded = set(
                session["scope_baseline"]["excluded_volatile_ignored_paths"]
            )
            self.assertIn("codex_artifact", excluded)
            self.assertIn("codex_context", excluded)
            self.assertNotIn("codex_artifact/old.log", excluded)

            write(repo, "codex_artifact/new.log", "task evidence\n")
            write(repo, "codex_context/new.json", "{}\n")
            result = guard.audit_diff(
                session["scope_session_id"], session_root=sessions
            )
            self.assertEqual(result["status"], "in_scope")
            self.assertEqual(result["actual_changed_files"], [])

            protected = guard.create_session(
                repo,
                contract(no_touch=["codex_artifact"]),
                session_root=sessions,
            )
            write(repo, "codex_artifact/blocked.log", "must be detected\n")
            blocked = guard.audit_diff(
                protected["scope_session_id"], session_root=sessions
            )
            self.assertEqual(blocked["status"], "blocked")
            self.assertEqual(blocked["reason"], "no_touch_violation")
            self.assertEqual(blocked["no_touch_files"], ["codex_artifact/blocked.log"])

    def test_legacy_pruned_hard_boundary_fails_closed_without_fingerprint(self):
        with tempfile.TemporaryDirectory(prefix="scope-legacy-volatile-") as temp:
            root = Path(temp)
            repo = root / "repo"
            init_repository(repo)
            write(repo, ".gitignore", "codex_artifact/\n")
            git(repo, "add", ".gitignore")
            git(repo, "commit", "-m", "ignore managed artifacts")
            write(repo, "codex_artifact/old.log", "pre-task evidence\n")
            scope_contract = contract(no_touch=["codex_artifact"])
            baseline = guard.git_scope.capture_git_snapshot(
                repo, scope_contract=scope_contract
            )
            session = {
                "repository_root": str(repo.resolve()),
                "baseline_head_sha": baseline["head_sha"],
                "baseline_branch": baseline["branch"],
                "scope_baseline": baseline,
                "scope_contract": scope_contract,
            }
            baseline["file_states"].pop("codex_artifact/old.log")
            baseline["ignored_files"].remove("codex_artifact/old.log")
            baseline["preexisting_dirty_files"].remove("codex_artifact/old.log")
            baseline["audit_coverage"] = {
                **baseline["audit_coverage"],
                "ignored_volatile": "excluded_by_policy",
                "volatile_ignored_segments": ["codex_artifact"],
            }

            changed = guard.git_scope.calculate_actual_diff(session)
            self.assertEqual(
                changed["actual_changed_files"], ["codex_artifact/old.log"]
            )
            boundary = guard.evaluate_scope_lock(
                {
                    **contract(no_touch=["codex_artifact"]),
                    "actual_changed_files": changed["actual_changed_files"],
                }
            )
            self.assertEqual(boundary["reason"], "no_touch_violation")

    def test_status_only_tracked_entry_is_not_an_actual_git_diff(self):
        with tempfile.TemporaryDirectory(prefix="scope-status-only-") as temp:
            root = Path(temp)
            repo, sessions = root / "repo", root / "sessions"
            init_repository(repo)
            session = guard.create_session(repo, contract(), session_root=sessions)
            for field, kind in (("unstaged_files", "unstaged"), ("staged_files", "staged")):
                live = guard.git_scope.capture_git_snapshot(repo)
                live[field] = ["src/a.py"]
                live["preexisting_dirty_files"] = ["src/a.py"]
                live["file_states"] = {
                    "src/a.py": guard.git_scope._file_state(
                        repo, "src/a.py", kind=kind
                    )
                }
                with mock.patch.object(
                    guard.git_scope, "capture_git_snapshot", return_value=live
                ):
                    result = guard.audit_diff(
                        session["scope_session_id"], session_root=sessions
                    )
                self.assertEqual(result["status"], "in_scope")
                self.assertEqual(result["actual_changed_files"], [])

            write(repo, "src/a.py", "value = 2\n")
            git(repo, "add", "src/a.py")
            persisted = guard.git_scope.load_scope_session(
                session["scope_session_id"], sessions
            )
            staged = guard.git_scope.calculate_actual_diff(persisted)
            self.assertEqual(staged["actual_changed_files"], ["src/a.py"])

            write(repo, "notes.txt", "untracked task file\n")
            untracked = guard.git_scope.calculate_actual_diff(persisted)
            self.assertEqual(
                set(untracked["actual_changed_files"]), {"src/a.py", "notes.txt"}
            )

    def test_unrelated_final_classification_blocks(self):
        result = guard.evaluate_scope_lock(
            {
                **contract(),
                "actual_changed_files": ["docs/unrelated.md"],
                "change_scope_map": [
                    {"file": "docs/unrelated.md", "reason": "unrelated_change"}
                ],
            }
        )
        self.assertEqual(result["reason"], "unrelated_change")

    def test_dirty_file_can_be_modified_repeatedly_without_waiver(self):
        with tempfile.TemporaryDirectory(prefix="scope-dirty-") as temp:
            root = Path(temp)
            repo, sessions = root / "repo", root / "sessions"
            init_repository(repo)
            write(repo, "src/a.py", "value = 2\n")
            session = guard.create_session(repo, contract(), session_root=sessions)
            for value in (3, 4, 5):
                write(repo, "src/a.py", f"value = {value}\n")
            result = guard.audit_diff(
                session["scope_session_id"],
                change_scope_map=[{"file": "src/a.py", "reason": "requested_change"}],
                session_root=sessions,
            )
            self.assertEqual(result["status"], "in_scope")
            self.assertNotIn("dirty_patch_user_confirmation_required", result)
            self.assertIn("src/a.py", result["preexisting_dirty_files"])
            self.assertIn("src/a.py", result["task_changed_files"])

    def test_current_hot_path_profile_and_pure_reclassification(self):
        with tempfile.TemporaryDirectory(prefix="scope-profile-") as temp:
            root = Path(temp)
            repo, sessions = root / "repo", root / "sessions"
            init_repository(repo)
            write(repo, "src/a.py", "value = 2\n")
            with guard.git_scope.runtime_profile() as create_profile:
                session = guard.create_session(repo, contract(), session_root=sessions)
            self.assertLessEqual(create_profile["git_process_count"], 6)
            self.assertEqual(create_profile["filesystem_walk_count"], 0)
            self.assertEqual(create_profile["full_observation_count"], 1)

            with guard.git_scope.runtime_profile() as load_profile:
                guard.git_scope.load_scope_session(session["scope_session_id"], sessions)
            self.assertEqual(load_profile["git_process_count"], 0)

            write(repo, "src/a.py", "value = 3\n")
            with guard.git_scope.runtime_profile() as audit_profile:
                audit = guard.audit_diff(
                    session["scope_session_id"], session_root=sessions
                )
            self.assertLessEqual(audit_profile["git_process_count"], 6)
            self.assertEqual(audit_profile["filesystem_walk_count"], 0)
            self.assertEqual(audit_profile["full_observation_count"], 1)
            with guard.git_scope.runtime_profile() as reclassify_profile:
                reclassified = guard.reclassify_audit(
                    session["scope_session_id"],
                    audit,
                    change_scope_map=[
                        {"file": "src/a.py", "reason": "requested_change"}
                    ],
                    session_root=sessions,
                )
            self.assertEqual(reclassify_profile["git_process_count"], 0)
            self.assertEqual(reclassified["status"], "in_scope")
            self.assertEqual(reclassified["task_diff_sha256"], audit["task_diff_sha256"])

    def test_same_repository_allows_independent_sessions(self):
        with tempfile.TemporaryDirectory(prefix="scope-parallel-") as temp:
            root = Path(temp)
            repo, sessions = root / "repo", root / "sessions"
            init_repository(repo)
            one = guard.create_session(repo, contract(), session_root=sessions)
            two = guard.create_session(repo, contract(), session_root=sessions)
            self.assertEqual(one["status"], "active")
            self.assertEqual(two["status"], "active")
            self.assertNotEqual(one["scope_session_id"], two["scope_session_id"])

    def test_active_index_skips_stale_legacy_sessions_from_other_repositories(self):
        with tempfile.TemporaryDirectory(prefix="scope-stale-index-") as temp:
            root = Path(temp)
            repo, sessions = root / "repo", root / "sessions"
            init_repository(repo)
            session = guard.create_session(repo, contract(), session_root=sessions)
            stale_id = "e" * 32
            sessions.mkdir(parents=True, exist_ok=True)
            (sessions / f"{stale_id}.json").write_text(
                json.dumps(
                    {
                        "session_id": stale_id,
                        "repository_root": str(root / "deleted-repository"),
                        "status": "active",
                    }
                ),
                encoding="utf-8",
            )
            registered = guard.register_active_writes(
                session["scope_session_id"],
                {"write_paths": ["src/a.py"], "owner_identity": "owner"},
                session_root=sessions,
            )
            self.assertEqual(registered["status"], "write_set_registered")

    def test_index_only_crash_lease_blocks_until_bounded_expiry(self):
        with tempfile.TemporaryDirectory(prefix="scope-index-crash-") as temp:
            root = Path(temp)
            repo, sessions = root / "repo", root / "sessions"
            init_repository(repo)
            one = guard.create_session(repo, contract(), session_root=sessions)
            two = guard.create_session(repo, contract(), session_root=sessions)
            with mock.patch.object(
                guard.git_scope,
                "update_scope_session",
                side_effect=RuntimeError("simulated crash after index save"),
            ):
                with self.assertRaisesRegex(RuntimeError, "simulated crash"):
                    guard.register_active_writes(
                        one["scope_session_id"],
                        {
                            "owner_identity": "crashed-owner",
                            "write_paths": ["src/a.py"],
                        },
                        session_root=sessions,
                    )

            conflict = guard.register_active_writes(
                two["scope_session_id"],
                {"owner_identity": "successor", "write_paths": ["src/a.py"]},
                session_root=sessions,
            )
            self.assertEqual(conflict["status"], "path_conflict")

            repository_id = one["repository_identity_sha256"]
            index_path = (
                sessions / "repository-write-index" / f"{repository_id}.json"
            )
            index = json.loads(index_path.read_text(encoding="utf-8"))
            index["leases"][0]["expires_at"] = "2000-01-01T00:00:00Z"
            guard.git_scope._write_active_write_index(index_path, index)
            released = guard.register_active_writes(
                two["scope_session_id"],
                {"owner_identity": "successor", "write_paths": ["src/a.py"]},
                session_root=sessions,
            )
            self.assertEqual(released["status"], "write_set_registered")

    def test_index_only_renewal_crash_preserves_expanded_paths(self):
        with tempfile.TemporaryDirectory(prefix="scope-index-renewal-crash-") as temp:
            root = Path(temp)
            repo, sessions = root / "repo", root / "sessions"
            init_repository(repo)
            owner = guard.create_session(repo, contract(), session_root=sessions)
            successor = guard.create_session(repo, contract(), session_root=sessions)
            first = guard.register_active_writes(
                owner["scope_session_id"],
                {
                    "owner_identity": "renewing-owner",
                    "write_paths": ["src/a.py"],
                    "lease_seconds": 60,
                },
                session_root=sessions,
            )
            self.assertEqual(first["status"], "write_set_registered")

            with mock.patch.object(
                guard.git_scope,
                "update_scope_session",
                side_effect=RuntimeError("simulated renewal projection crash"),
            ):
                with self.assertRaisesRegex(RuntimeError, "renewal projection"):
                    guard.register_active_writes(
                        owner["scope_session_id"],
                        {
                            "owner_identity": "renewing-owner",
                            "write_paths": ["src/expanded.py"],
                            "lease_seconds": 300,
                        },
                        session_root=sessions,
                    )

            conflict = guard.register_active_writes(
                successor["scope_session_id"],
                {
                    "owner_identity": "successor",
                    "write_paths": ["src/expanded.py"],
                },
                session_root=sessions,
            )
            self.assertEqual(conflict["status"], "path_conflict")

    def test_concrete_active_write_paths_serialize_only_on_overlap(self):
        with tempfile.TemporaryDirectory(prefix="scope-write-conflict-") as temp:
            root = Path(temp)
            repo, sessions = root / "repo", root / "sessions"
            init_repository(repo)
            one = guard.create_session(repo, contract(), session_root=sessions)
            two = guard.create_session(repo, contract(), session_root=sessions)

            first = guard.register_active_writes(
                one["scope_session_id"],
                {"write_paths": ["src/a.py"]},
                session_root=sessions,
            )
            disjoint = guard.register_active_writes(
                two["scope_session_id"],
                {"write_paths": ["src/support.py"]},
                session_root=sessions,
            )
            overlap = guard.register_active_writes(
                two["scope_session_id"],
                {"write_paths": ["src/a.py"]},
                session_root=sessions,
            )

            self.assertEqual(first["status"], "write_set_registered")
            self.assertEqual(disjoint["status"], "write_set_registered")
            self.assertEqual(overlap["status"], "path_conflict")
            self.assertEqual(overlap["action"], "serialize")
            self.assertNotIn("user_confirmation_required", overlap)
            self.assertNotIn("write_authorization", overlap)
            self.assertNotIn("expected_write_paths", overlap)

            released = guard.unregister_active_writes(
                one["scope_session_id"], {}, session_root=sessions
            )
            self.assertEqual(released["status"], "write_set_released")
            after_release = guard.register_active_writes(
                two["scope_session_id"],
                {"write_paths": ["src/a.py"]},
                session_root=sessions,
            )
            self.assertEqual(after_release["status"], "write_set_registered")

    def test_active_write_lease_expires_and_closed_session_releases(self):
        with tempfile.TemporaryDirectory(prefix="scope-write-lease-") as temp:
            root = Path(temp)
            repo, sessions = root / "repo", root / "sessions"
            init_repository(repo)
            expiring = guard.create_session(repo, contract(), session_root=sessions)
            successor = guard.create_session(repo, contract(), session_root=sessions)
            lease = guard.register_active_writes(
                expiring["scope_session_id"],
                {
                    "write_paths": ["src/leased.py"],
                    "owner_identity": "owner-expiring",
                    "lease_seconds": 300,
                },
                session_root=sessions,
            )
            self.assertEqual(lease["active_write_lease"]["owner_identity"], "owner-expiring")
            self.assertTrue(lease["active_write_lease"]["expires_at"])
            live_conflict = guard.register_active_writes(
                successor["scope_session_id"],
                {"write_paths": ["src/leased.py"], "owner_identity": "owner-successor"},
                session_root=sessions,
            )
            self.assertEqual(live_conflict["status"], "path_conflict")
            expiring_record = guard.git_scope.load_scope_session(
                expiring["scope_session_id"], sessions
            )
            expiring_record["active_write_leases"][0]["expires_at"] = (
                "2000-01-01T00:00:00Z"
            )
            index_path = (
                sessions
                / "repository-write-index"
                / f"{expiring['repository_identity_sha256']}.json"
            )
            index = json.loads(index_path.read_text(encoding="utf-8"))
            index["leases"][0]["expires_at"] = "2000-01-01T00:00:00Z"
            guard.git_scope._write_active_write_index(index_path, index)
            guard.git_scope.update_scope_session(expiring_record, sessions)
            reclaimed = guard.register_active_writes(
                successor["scope_session_id"],
                {"write_paths": ["src/leased.py"], "owner_identity": "owner-successor"},
                session_root=sessions,
            )
            self.assertEqual(reclaimed["status"], "write_set_registered")

            closing = guard.create_session(repo, contract(), session_root=sessions)
            after_close = guard.create_session(repo, contract(), session_root=sessions)
            guard.register_active_writes(
                closing["scope_session_id"],
                {"write_paths": ["src/closed.py"]},
                session_root=sessions,
            )
            record = guard.git_scope.load_scope_session(closing["scope_session_id"], sessions)
            guard.git_scope.close_scope_session(record, sessions)
            acquired = guard.register_active_writes(
                after_close["scope_session_id"],
                {"write_paths": ["src/closed.py"]},
                session_root=sessions,
            )
            self.assertEqual(acquired["status"], "write_set_registered")

    def test_close_index_cleanup_crash_leaves_safe_closed_session(self):
        with tempfile.TemporaryDirectory(prefix="scope-close-index-crash-") as temp:
            root = Path(temp)
            repo, sessions = root / "repo", root / "sessions"
            init_repository(repo)
            closing = guard.create_session(repo, contract(), session_root=sessions)
            successor = guard.create_session(repo, contract(), session_root=sessions)
            guard.register_active_writes(
                closing["scope_session_id"],
                {"write_paths": ["src/closed.py"], "owner_identity": "closing-owner"},
                session_root=sessions,
            )
            record = guard.git_scope.load_scope_session(
                closing["scope_session_id"], sessions
            )
            with mock.patch.object(
                guard.git_scope,
                "_write_active_write_index",
                side_effect=RuntimeError("simulated index cleanup crash"),
            ):
                with self.assertRaisesRegex(RuntimeError, "index cleanup crash"):
                    guard.git_scope.close_scope_session(record, sessions)

            closed = guard.git_scope.load_scope_session(
                closing["scope_session_id"], sessions, require_active=False
            )
            self.assertEqual(closed["status"], "closed")
            self.assertEqual(closed["active_write_leases"], [])
            repository_id = closing["repository_identity_sha256"]
            index_path = (
                sessions / "repository-write-index" / f"{repository_id}.json"
            )
            stale_index = json.loads(index_path.read_text(encoding="utf-8"))
            self.assertEqual(len(stale_index["leases"]), 1)

            acquired = guard.register_active_writes(
                successor["scope_session_id"],
                {"write_paths": ["src/closed.py"], "owner_identity": "successor"},
                session_root=sessions,
            )
            self.assertEqual(acquired["status"], "write_set_registered")

    def test_malformed_live_index_lease_fails_closed(self):
        with tempfile.TemporaryDirectory(prefix="scope-malformed-index-") as temp:
            root = Path(temp)
            repo, sessions = root / "repo", root / "sessions"
            init_repository(repo)
            owner = guard.create_session(repo, contract(), session_root=sessions)
            successor = guard.create_session(repo, contract(), session_root=sessions)
            guard.register_active_writes(
                owner["scope_session_id"],
                {"write_paths": ["src/a.py"], "owner_identity": "owner"},
                session_root=sessions,
            )
            repository_id = owner["repository_identity_sha256"]
            index_path = (
                sessions / "repository-write-index" / f"{repository_id}.json"
            )
            index = json.loads(index_path.read_text(encoding="utf-8"))
            index["leases"][0]["write_paths"] = "src/a.py"
            guard.git_scope._write_active_write_index(index_path, index)

            with self.assertRaisesRegex(
                guard.git_scope.GitScopeError, "active write index live lease is invalid"
            ):
                guard.register_active_writes(
                    successor["scope_session_id"],
                    {"write_paths": ["src/a.py"], "owner_identity": "successor"},
                    session_root=sessions,
                )

    def test_head_change_is_automatically_reconciled(self):
        with tempfile.TemporaryDirectory(prefix="scope-head-") as temp:
            root = Path(temp)
            repo, sessions = root / "repo", root / "sessions"
            init_repository(repo)
            session = guard.create_session(repo, contract(), session_root=sessions)
            write(repo, "src/support.py", "support = True\n")
            git(repo, "add", ".")
            git(repo, "commit", "-m", "support")
            support_digest, support_entry = catalog_entry(repo, "src/support.py")
            result = guard.audit_diff(
                session["scope_session_id"],
                change_scope_map=[
                    {
                        "file": "src/support.py",
                        "reason": "required_support",
                        "rationale": "same-task call-chain support",
                        "support_evidence": {
                            "kind": "test_failure",
                            "source": "src/a.py",
                            "evidence_digest": support_digest,
                        },
                    }
                ],
                support_evidence_catalog={support_digest: support_entry},
                session_root=sessions,
            )
            self.assertEqual(result["status"], "in_scope")
            self.assertTrue(result["head_reconciled"])
            self.assertEqual(result["head_reconciliation"], "fast_forward")
            self.assertIn("src/support.py", result["actual_changed_files"])

    def test_divergent_branch_drift_is_unverified_not_automatic_support(self):
        with tempfile.TemporaryDirectory(prefix="scope-divergent-") as temp:
            root = Path(temp)
            repo, sessions = root / "repo", root / "sessions"
            init_repository(repo)
            git(repo, "branch", "other")
            write(repo, "src/main.py", "main = True\n")
            git(repo, "add", ".")
            git(repo, "commit", "-m", "main work")
            session = guard.create_session(repo, contract(), session_root=sessions)

            git(repo, "switch", "other")
            write(repo, "src/other.py", "other = True\n")
            git(repo, "add", ".")
            git(repo, "commit", "-m", "other work")
            result = guard.audit_diff(
                session["scope_session_id"],
                phase="final",
                session_root=sessions,
            )

            self.assertEqual(result["status"], "unverified")
            self.assertFalse(result["session_closed"])
            self.assertEqual(result["head_reconciliation"], "branch_changed")
            self.assertFalse(result["head_reconciled"])
            self.assertFalse(result["automatic_support_classification_allowed"])
            self.assertEqual(
                guard.git_scope.load_scope_session(
                    session["scope_session_id"], sessions
                )["status"],
                "active",
            )
            self.assertIn("src/other.py", result["suspicious_changed_files"])
            self.assertNotIn(
                "src/other.py",
                [
                    item["file"]
                    for item in result["change_scope_map"]
                    if item.get("reason") == "required_support"
                ],
            )

    def test_same_commit_branch_switch_is_unverified(self):
        with tempfile.TemporaryDirectory(prefix="scope-same-head-branch-") as temp:
            root = Path(temp)
            repo, sessions = root / "repo", root / "sessions"
            init_repository(repo)
            git(repo, "branch", "other")
            session = guard.create_session(repo, contract(), session_root=sessions)
            git(repo, "switch", "other")
            result = guard.audit_diff(session["scope_session_id"], session_root=sessions)
            self.assertEqual(result["status"], "unverified")
            self.assertEqual(result["head_reconciliation"], "branch_changed")
            self.assertFalse(result["automatic_support_classification_allowed"])

    def test_contract_can_evolve_without_receipt_or_freeze(self):
        with tempfile.TemporaryDirectory(prefix="scope-update-") as temp:
            root = Path(temp)
            repo, sessions = root / "repo", root / "sessions"
            init_repository(repo)
            session = guard.create_session(repo, contract(), session_root=sessions)
            write(repo, "src/a.py", "value = 2\n")
            updated = guard.update_session(
                session["scope_session_id"],
                canonical_update(
                    session, expected_write_paths=["src/a.py", "src/support.py"]
                ),
                session_root=sessions,
            )
            self.assertEqual(updated["status"], "scope_session_updated")
            self.assertNotIn("user_confirmation_required", updated)

    def test_task_scope_kernel_is_immutable_and_derived_acceptance_is_append_only(self):
        with tempfile.TemporaryDirectory(prefix="scope-kernel-") as temp:
            root = Path(temp)
            repo, sessions = root / "repo", root / "sessions"
            init_repository(repo)
            session = guard.create_session(repo, contract(), session_root=sessions)
            kernel_fields = (
                ("primary_goal", "different goal"),
                ("non_goals", ["different non-goal"]),
                ("user_acceptance", [{"id": "A1", "criterion": "different result"}]),
            )
            for field, value in kernel_fields:
                changed = canonical_update(session)
                changed["task_scope_kernel"][field] = value
                payload = {key: changed["task_scope_kernel"][key] for key in (
                    "primary_goal", "primary_output", "user_acceptance", "non_goals",
                    "user_constraints", "explicit_no_touch",
                )}
                changed["task_scope_kernel"]["kernel_sha256"] = "sha256:" + hashlib.sha256(
                    guard.stable_json(payload).encode("utf-8")
                ).hexdigest()
                with self.assertRaisesRegex(ValueError, "immutable"):
                    guard.update_session(session["scope_session_id"], changed, session_root=sessions)

            appended = canonical_update(session)
            appended["derived_acceptance"] = [{
                "id": "D1", "criterion": "update the dependent fixture",
                "derived_from": "user_acceptance:A1",
            }]
            appended["verification_plan"] = ["run the targeted regression"]
            appended["supporting_change_hints"] = ["inspect the direct caller"]
            updated = guard.update_session(session["scope_session_id"], appended, session_root=sessions)
            self.assertEqual(updated["scope_contract"]["derived_acceptance"][0]["id"], "D1")
            self.assertEqual(updated["scope_contract"]["verification_plan"], ["run the targeted regression"])
            self.assertEqual(updated["scope_contract"]["supporting_change_hints"], ["inspect the direct caller"])
            rewritten = json.loads(json.dumps(updated["scope_contract"]))
            rewritten["derived_acceptance"][0]["criterion"] = "rewritten"
            with self.assertRaisesRegex(ValueError, "append-only"):
                guard.update_session(session["scope_session_id"], rewritten, session_root=sessions)

    def test_structured_support_evidence_rejects_fake_and_accepts_live_source_and_test(self):
        with tempfile.TemporaryDirectory(prefix="scope-evidence-") as temp:
            repo = Path(temp) / "repo"
            init_repository(repo)
            write(repo, "src/support.py", "def support():\n    return True\n")
            write(repo, "src/a.py", "from src import support  # src/support.py\n")
            base = {
                **contract(), "repository_root": str(repo),
                "actual_changed_files": ["src/support.py"],
            }
            fake = [{
                "file": "src/support.py", "reason": "required_support",
                "support_evidence": {"kind": "code_reference", "source": "src/support.py:1", "relation": "imports", "target": "src/support.py"},
            }]
            with self.assertRaisesRegex(ValueError, "own dependency"):
                guard.evaluate_scope_lock({**base, "change_scope_map": fake})
            with self.assertRaisesRegex(ValueError, "structured support_evidence"):
                guard.evaluate_scope_lock({
                    **base,
                    "change_scope_map": [{
                        "file": "src/support.py", "reason": "required_support",
                        "rationale": "caller-only rationale is not evidence",
                    }],
                })

            valid_source = [{
                "file": "src/support.py", "reason": "required_support",
                "support_evidence": {"kind": "code_reference", "source": "src/a.py:1", "relation": "imports", "target": "src/support.py"},
            }]
            self.assertEqual(
                guard.evaluate_scope_lock({**base, "change_scope_map": valid_source})["status"],
                "in_scope",
            )
            for locator in (
                "src/a.py#L1",
                "src/a.py#L1-L1",
                {"path": "src/a.py", "start_line": 1, "end_line": 1},
            ):
                structured = [{
                    "file": "src/support.py",
                    "reason": "required_support",
                    "support_evidence": {
                        "kind": "code_reference",
                        "source": locator,
                        "relation": "imports",
                        "target": {"file": "src/support.py", "symbol": "support"},
                    },
                }]
                self.assertEqual(
                    guard.evaluate_scope_lock({**base, "change_scope_map": structured})["status"],
                    "in_scope",
                )

            write(repo, "src/a.py", "unrelated = True\nfrom src import support\n")
            outside_span = [{
                "file": "src/support.py", "reason": "required_support",
                "support_evidence": {
                    "kind": "code_reference", "source": "src/a.py#L1",
                    "relation": "imports", "target": {"file": "src/support.py", "symbol": "support"},
                },
            }]
            with self.assertRaisesRegex(ValueError, "exact support evidence span"):
                guard.evaluate_scope_lock({**base, "change_scope_map": outside_span})
            with self.assertRaisesRegex(ValueError, "live reference requires relation"):
                invalid_relation = json.loads(json.dumps(outside_span))
                invalid_relation[0]["support_evidence"]["relation"] = "mentions"
                guard.evaluate_scope_lock({**base, "change_scope_map": invalid_relation})

            write(repo, "src/a.py", "support()\n")
            call_reference = [{
                "file": "src/support.py", "reason": "required_support",
                "support_evidence": {
                    "kind": "code_reference", "source": "src/a.py:1", "relation": "calls",
                    "target": {"file": "src/support.py", "symbol": "support"},
                },
            }]
            self.assertEqual(
                guard.evaluate_scope_lock({**base, "change_scope_map": call_reference})["status"],
                "in_scope",
            )
            write(repo, "src/helper.js", "// support() is only a comment\nsupport()\n")
            textual_call = [{
                "file": "src/support.py", "reason": "required_support",
                "support_evidence": {
                    "kind": "code_reference", "source": "src/helper.js#L1",
                    "relation": "calls", "target": {"file": "src/support.py", "symbol": "support"},
                },
            }]
            with self.assertRaisesRegex(ValueError, "exact support evidence span"):
                guard.evaluate_scope_lock({**base, "change_scope_map": textual_call})
            textual_call[0]["support_evidence"]["source"] = "src/helper.js#L2"
            self.assertEqual(
                guard.evaluate_scope_lock({**base, "change_scope_map": textual_call})["status"],
                "in_scope",
            )
            write(repo, "src/helper.sh", "# support() is only a comment\n<!-- support() -->\nsupport()\n")
            textual_call[0]["support_evidence"]["source"] = "src/helper.sh#L1"
            with self.assertRaisesRegex(ValueError, "exact support evidence span"):
                guard.evaluate_scope_lock({**base, "change_scope_map": textual_call})
            textual_call[0]["support_evidence"]["source"] = "src/helper.sh#L2"
            with self.assertRaisesRegex(ValueError, "exact support evidence span"):
                guard.evaluate_scope_lock({**base, "change_scope_map": textual_call})
            textual_call[0]["support_evidence"]["source"] = "src/helper.sh#L3"
            self.assertEqual(
                guard.evaluate_scope_lock({**base, "change_scope_map": textual_call})["status"],
                "in_scope",
            )

            digest, entry = catalog_entry(repo, "src/support.py")
            valid_test = [{
                "file": "src/support.py", "reason": "required_support",
                "support_evidence": {"kind": "test_failure", "source": "src/a.py", "evidence_digest": digest},
            }]
            self.assertEqual(
                guard.evaluate_scope_lock({
                    **base, "change_scope_map": valid_test,
                    "support_evidence_catalog": {digest: entry},
                })["status"],
                "in_scope",
            )
            forged = dict(entry)
            forged["target"] = "src/other.py"
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                guard.evaluate_scope_lock({
                    **base, "change_scope_map": valid_test,
                    "support_evidence_catalog": {digest: forged},
                })

    def test_graph_evidence_is_lazy_validated_and_stale_graph_needs_live_fallback(self):
        with tempfile.TemporaryDirectory(prefix="scope-graph-") as temp:
            repo = Path(temp) / "repo"
            init_repository(repo)
            write(repo, "src/support.py", "support = True\n")
            write(repo, "src/a.py", "from src import support  # src/support.py\n")
            graph = {
                "schema_version": "wuyong-graph-ir/v1", "graph_kind": "business",
                "graph_id": "login", "namespace": "fixture", "revision": 1,
                "parent_revision": None, "created_at": "", "updated_at": "",
                "evidence": [{"id": "E1", "kind": "source", "source_uri": "repo://src/a.py", "source_path": "src/a.py", "source_digest": "sha256:" + hashlib.sha256((repo / "src/a.py").read_bytes()).hexdigest(), "source_version": "1", "source_commit": "", "capture_method": "fixture", "captured_at": "", "extractor": "fixture", "extractor_version": "1", "summary": "login support"}],
                "nodes": [
                    {"schema_version": "wuyong-graph-ir/v1", "id": "N1", "namespace": "fixture", "type": "BusinessBehavior", "label": "repair feature", "graph_kind": "business", "aliases": [], "locator": "", "properties": {}, "verification_status": "verified", "confidence": "high", "freshness": "current", "evidence_refs": ["E1"], "source_refs": [], "claim_refs": [], "observed_at": "", "valid_from": "", "valid_to": "", "superseded_by": "", "revision": 1},
                    {"schema_version": "wuyong-graph-ir/v1", "id": "N2", "namespace": "fixture", "type": "CodeFile", "label": "support", "aliases": [], "locator": "src/support.py", "graph_kind": "business", "properties": {}, "verification_status": "verified", "confidence": "high", "freshness": "current", "evidence_refs": ["E1"], "source_refs": [], "claim_refs": [], "observed_at": "", "valid_from": "", "valid_to": "", "superseded_by": "", "revision": 1},
                ],
                "edges": [{"schema_version": "wuyong-graph-ir/v1", "id": "X1", "namespace": "fixture", "type": "depends_on", "source_id": "N1", "target_id": "N2", "label": "depends", "aliases": [], "locator": "", "graph_kind": "business", "properties": {}, "verification_status": "verified", "confidence": "high", "freshness": "current", "evidence_refs": ["E1"], "source_refs": [], "claim_refs": [], "observed_at": "", "valid_from": "", "valid_to": "", "superseded_by": "", "revision": 1}],
                "applied_changesets": {},
            }
            write(repo, "graph.json", json.dumps(graph))
            graph_ref = {"graph_id": "login", "edge_id": "X1", "graph_revision": 1, "source_id": "N1", "target_id": "N2", "evidence_refs": ["E1"], "artifact_path": "graph.json"}
            mapping = [{"file": "src/support.py", "reason": "required_support", "support_evidence": {"kind": "graph_edge", "source": "graph.json", "graph_ref": graph_ref}}]
            base = {**contract(), "repository_root": str(repo), "actual_changed_files": ["src/support.py"], "change_scope_map": mapping}
            self.assertEqual(guard.evaluate_scope_lock(base)["status"], "in_scope")
            deployed = load_deployed()
            self.assertEqual(deployed.evaluate_scope_lock(base)["status"], "in_scope")
            self.assertEqual(
                deployed._graph_ir_module_path().resolve(),
                (SCOPE.parent / "graph-ir" / "unified_graph_ir.py").resolve(),
            )

            graph["evidence"][0]["source_digest"] = "sha256:" + "0" * 64
            write(repo, "graph.json", json.dumps(graph))
            with self.assertRaisesRegex(ValueError, "no current authoritative"):
                guard.evaluate_scope_lock(base)
            graph["evidence"][0]["source_digest"] = "sha256:" + hashlib.sha256(
                (repo / "src/a.py").read_bytes()
            ).hexdigest()

            graph["edges"][0]["freshness"] = "stale"
            write(repo, "graph.json", json.dumps(graph))
            with self.assertRaisesRegex(ValueError, "no current authoritative"):
                guard.evaluate_scope_lock(base)
            mapping[0]["support_evidence"] = [
                mapping[0]["support_evidence"],
                {"kind": "code_reference", "source": "src/a.py:1", "relation": "imports", "target": "src/support.py"},
            ]
            self.assertEqual(guard.evaluate_scope_lock(base)["status"], "in_scope")

            with mock.patch.object(guard, "_validate_graph_evidence", side_effect=AssertionError("eager graph query")):
                ordinary = guard.evaluate_scope_lock({**contract(), "repository_root": str(repo), "actual_changed_files": ["src/a.py"]})
            self.assertEqual(ordinary["status"], "in_scope")

    def test_side_quest_advisory_and_completion_stop_require_real_pass_evidence(self):
        with tempfile.TemporaryDirectory(prefix="scope-completion-") as temp:
            root = Path(temp)
            repo, sessions = root / "repo", root / "sessions"
            init_repository(repo)
            created = guard.create_session(repo, contract(), session_root=sessions)
            expanded = canonical_update(created)
            expanded["derived_acceptance"] = [{"id": "D1", "criterion": "support fixture", "derived_from": "user_acceptance:A1"}]
            guard.update_session(created["scope_session_id"], expanded, session_root=sessions)
            write(repo, "tests/test_a.py", "def test_feature(): pass\n")
            advisory = guard.audit_diff(
                created["scope_session_id"],
                change_scope_map=[{"file": "tests/test_a.py", "reason": "test_or_verification_support", "acceptance_id": "D1"}],
                session_root=sessions,
            )
            self.assertTrue(advisory["side_quest_advisory"]["detected"])
            self.assertEqual(advisory["status"], "blocked")
            self.assertEqual(advisory["unrelated_change_files"], ["tests/test_a.py"])
            self.assertNotIn("user_confirmation_required", advisory["scope_pressure_advisory"])
            self.assertFalse(advisory["side_quest_advisory"]["advisory_only"])

            (repo / "tests/test_a.py").unlink()
            write(repo, "src/a.py", "value = 2\n")

            incomplete = guard.audit_diff(created["scope_session_id"], phase="final", session_root=sessions)
            self.assertEqual(incomplete["status"], "unverified")
            self.assertFalse(incomplete["session_closed"])
            self.assertTrue(incomplete["completion_stop"]["stop_modifying"])
            digest, entry = acceptance_pass(repo)
            completed = guard.audit_diff(
                created["scope_session_id"], phase="final", session_root=sessions,
                support_evidence_catalog={digest: entry},
                acceptance_evidence=[{"acceptance_id": "A1", "evidence_digest": digest}],
                verification_status="pass", completion_result="feature repaired",
            )
            self.assertTrue(completed["task_complete"])
            self.assertEqual(completed["completion_stop"]["action"], "stop")
            with self.assertRaisesRegex(ValueError, "closed or invalid"):
                guard.audit_diff(created["scope_session_id"], session_root=sessions)
            closed = guard.git_scope.load_scope_session(
                created["scope_session_id"], sessions, require_active=False
            )
            follow_up_contract = json.loads(json.dumps(closed["scope_contract"]))
            follow_up_contract["follow_up_findings"] = [{
                "id": "F1", "summary": "optional cleanup remains outside the completed task",
                "evidence_ref": "src/a.py:1",
            }]
            recorded = guard.update_session(
                created["scope_session_id"], follow_up_contract, session_root=sessions
            )
            self.assertEqual(recorded["status"], "follow_up_recorded")
            self.assertEqual(
                guard.git_scope.load_scope_session(
                    created["scope_session_id"], sessions, require_active=False
                )["status"],
                "closed",
            )
            with self.assertRaisesRegex(ValueError, "only accepts appended"):
                guard.update_session(
                    created["scope_session_id"], recorded["scope_contract"], session_root=sessions
                )

    def test_completion_state_distinguishes_missing_failed_blocked_and_timeout(self):
        with tempfile.TemporaryDirectory(prefix="scope-completion-state-") as temp:
            root = Path(temp)

            def final_for(
                name: str,
                verification_status: str,
                *,
                completion_result: str = "",
                support_evidence_catalog: dict | None = None,
            ) -> dict:
                repo, sessions = root / name / "repo", root / name / "sessions"
                init_repository(repo)
                created = guard.create_session(repo, contract(), session_root=sessions)
                write(repo, "src/a.py", "value = 2\n")
                return guard.audit_diff(
                    created["scope_session_id"],
                    phase="final",
                    verification_status=verification_status,
                    completion_result=completion_result,
                    support_evidence_catalog=support_evidence_catalog,
                    session_root=sessions,
                )

            missing = final_for("missing", "")
            self.assertEqual(missing["completion_stop"]["action"], "verify")
            self.assertTrue(missing["completion_stop"]["stop_modifying"])

            for verification_state in ("not_run", "unverified"):
                pending = final_for(verification_state, verification_state)
                self.assertEqual(pending["completion_stop"]["action"], "verify")
                self.assertTrue(pending["completion_stop"]["stop_modifying"])

            acceptance_missing = final_for(
                "acceptance-missing", "pass", completion_result="implementation done"
            )
            self.assertEqual(acceptance_missing["completion_stop"]["action"], "verify")
            self.assertEqual(
                acceptance_missing["completion_stop"]["missing_acceptance_ids"], ["A1"]
            )
            self.assertTrue(acceptance_missing["completion_stop"]["stop_modifying"])

            failed = final_for("failed", "failed")
            self.assertEqual(
                failed["completion_stop"]["action"], "fix_from_verification_evidence"
            )
            self.assertFalse(failed["completion_stop"]["stop_modifying"])

            partial = final_for("partial", "partial")
            self.assertEqual(partial["completion_stop"]["action"], "verify")
            self.assertTrue(partial["completion_stop"]["stop_modifying"])

            partial_repo = root / "partial-failure" / "repo"
            partial_sessions = root / "partial-failure" / "sessions"
            init_repository(partial_repo)
            partial_created = guard.create_session(
                partial_repo, contract(), session_root=partial_sessions
            )
            write(partial_repo, "src/a.py", "value = 2\n")
            partial_digest, partial_entry = catalog_entry(partial_repo, "src/a.py")
            partial_failure = guard.audit_diff(
                partial_created["scope_session_id"],
                phase="final",
                verification_status="partial",
                support_evidence_catalog={partial_digest: partial_entry},
                session_root=partial_sessions,
            )
            self.assertEqual(
                partial_failure["completion_stop"]["action"],
                "fix_from_verification_evidence",
            )
            self.assertFalse(partial_failure["completion_stop"]["stop_modifying"])

            blocked = final_for("blocked", "blocked")
            self.assertEqual(blocked["status"], "blocked")
            self.assertEqual(blocked["completion_stop"]["action"], "stop")
            self.assertTrue(blocked["completion_stop"]["stop_modifying"])

            timed_out = final_for("timeout", "timeout")
            self.assertEqual(timed_out["reason"], "verification_timeout")
            self.assertEqual(timed_out["completion_stop"]["action"], "stop")
            self.assertTrue(timed_out["completion_stop"]["stop_modifying"])

            repo, sessions = root / "acceptance-failed" / "repo", root / "acceptance-failed" / "sessions"
            init_repository(repo)
            created = guard.create_session(repo, contract(), session_root=sessions)
            write(repo, "src/a.py", "value = 2\n")
            _, failed_entry = acceptance_pass(repo)
            failed_entry["returncode"] = 1
            failed_entry["oracle"] = {"type": "exit_code", "status": "fail"}
            failed_digest = "sha256:" + hashlib.sha256(
                guard.stable_json(failed_entry).encode("utf-8")
            ).hexdigest()
            acceptance_failed = guard.audit_diff(
                created["scope_session_id"],
                phase="final",
                verification_status="pass",
                completion_result="not complete",
                support_evidence_catalog={failed_digest: failed_entry},
                acceptance_evidence=[{
                    "acceptance_id": "A1", "evidence_digest": failed_digest,
                }],
                session_root=sessions,
            )
            self.assertEqual(
                acceptance_failed["completion_stop"]["action"],
                "fix_from_verification_evidence",
            )
            self.assertEqual(acceptance_failed["reason"], "acceptance_failed")
            self.assertEqual(
                acceptance_failed["completion_stop"]["status"], "acceptance_failed"
            )
            self.assertFalse(acceptance_failed["completion_stop"]["stop_modifying"])
            self.assertEqual(
                acceptance_failed["completion_stop"]["failed_acceptance_evidence"][0]["acceptance_id"],
                "A1",
            )

            blocked_failed = guard.audit_diff(
                created["scope_session_id"],
                phase="final",
                verification_status="blocked",
                completion_result="not complete",
                support_evidence_catalog={failed_digest: failed_entry},
                acceptance_evidence=[{
                    "acceptance_id": "A1", "evidence_digest": failed_digest,
                }],
                session_root=sessions,
            )
            self.assertEqual(blocked_failed["status"], "blocked")
            self.assertEqual(blocked_failed["reason"], "verification_blocked")
            self.assertEqual(blocked_failed["completion_stop"]["action"], "stop")
            self.assertTrue(blocked_failed["completion_stop"]["stop_modifying"])

    def test_removed_authorization_apis_and_schema_fields_are_absent(self):
        for symbol in ("authorize_dirty_waiver", "authorize_expansion", "authorize_path"):
            self.assertFalse(hasattr(guard, symbol))
        schema = json.loads((SCOPE / "scope-contract.schema.json").read_text(encoding="utf-8"))
        properties = schema["properties"]
        for field in (
            "authorized_dirty_files",
            "authorized_dirty_file_reason",
            "authorized_scope_expansions",
            "resolved_decisions",
            "change_budget",
        ):
            self.assertNotIn(field, properties)


if __name__ == "__main__":
    unittest.main(verbosity=2)
