#!/usr/bin/env python3
"""Self-test for the conservative-gate-free Scope Drift runtime."""

from __future__ import annotations

import importlib.util
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parent


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


guard = load("scope_guard_selftest", ROOT / "scope_guard.py")


def run_git(root: Path, *args: str) -> None:
    completed = subprocess.run(
        ["git", "-C", str(root), *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        shell=False,
        check=False,
    )
    if completed.returncode:
        raise RuntimeError(completed.stderr.decode("utf-8", "replace"))


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def repository(root: Path) -> None:
    root.mkdir(parents=True)
    run_git(root, "init", "-b", "main")
    run_git(root, "config", "user.name", "Scope Selftest")
    run_git(root, "config", "user.email", "scope@example.invalid")
    write(root / "src" / "a.py", "value = 1\n")
    run_git(root, "add", ".")
    run_git(root, "commit", "-m", "initial")


def contract() -> dict:
    return {
        "primary_goal": "fix behavior",
        "acceptance": [{"id": "A1", "criterion": "behavior works"}],
        "expected_write_paths": ["src/a.py"],
        "no_touch": ["vendor"],
    }


def canonical_update(session: dict, **extra) -> dict:
    result = json.loads(json.dumps(session["scope_contract"]))
    result.update(extra)
    return result


def catalog_entry(target: str) -> tuple[str, dict]:
    entry = {"kind": "test_failure", "status": "current", "command": ["pytest", target], "source": "src/a.py", "target": target, "returncode": 1, "oracle": {"type": "exit_code", "status": "fail"}}
    return "sha256:" + hashlib.sha256(guard.stable_json(entry).encode("utf-8")).hexdigest(), entry


def acceptance_pass() -> tuple[str, dict]:
    entry = {"status": "current", "command": ["pytest", "tests"], "source": "src/a.py", "returncode": 0, "oracle": {"type": "exit_code", "status": "pass"}}
    return "sha256:" + hashlib.sha256(guard.stable_json(entry).encode("utf-8")).hexdigest(), entry


def legacy_payload(session: dict) -> dict:
    repository_root = Path(session["repository_root"])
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
            target = repository_root / path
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
                    str(repository_root),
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
        "primary_goal": kernel["primary_goal"], "primary_output": kernel["primary_output"],
        "acceptance": kernel["user_acceptance"], "out_of_scope": kernel["non_goals"],
        "constraints": kernel["user_constraints"], "no_touch": kernel["explicit_no_touch"],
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
        "path_authorizations": {},
        "consumed_decision_receipt_sha256s": [],
    }
    return guard.git_scope._with_integrity(payload)


def main() -> int:
    problems: list[str] = []

    # Ordinary directories use a recursive filesystem baseline without Git.
    with tempfile.TemporaryDirectory(prefix="scope-filesystem-selftest-") as temp:
        temporary = Path(temp)
        workspace = temporary / "workspace"
        sessions = temporary / "sessions"
        workspace.mkdir()
        write(workspace / "src" / "a.py", "value = 1\n")
        write(workspace / "src" / "codex_context" / "ordinary.txt", "ordinary\n")
        write(workspace / "codex_context" / "runtime.json", "runtime\n")
        write(workspace / "vendor" / "locked.py", "locked = True\n")
        protected_empty = workspace / "protected-empty"
        protected_empty.mkdir()
        filesystem_contract = contract()
        filesystem_contract["no_touch"] = ["vendor", "protected-empty"]
        filesystem_session = guard.create_session(
            workspace, filesystem_contract, session_root=sessions
        )
        if filesystem_session.get("status") != "active":
            problems.append("ordinary filesystem workspace did not create a Scope Session")
        if filesystem_session.get("workspace_mode") != "filesystem":
            problems.append("ordinary directory did not select filesystem workspace mode")
        if filesystem_session.get("baseline_head_sha") or filesystem_session.get("baseline_branch"):
            problems.append("filesystem workspace fabricated Git identity evidence")
        coverage = filesystem_session.get("scope_baseline", {}).get("audit_coverage", {})
        if (
            coverage.get("filesystem_snapshot") is not True
            or coverage.get("directory_state") is not True
            or coverage.get("all_non_runtime_files") is not True
            or coverage.get("runtime_metadata_excluded") is not True
            or coverage.get("volatile_ignored_excluded") is not False
            or coverage.get("git_status") is not False
        ):
            problems.append("filesystem baseline did not report its deterministic coverage")
        workspace_files = set(
            filesystem_session.get("scope_baseline", {}).get("workspace_files", [])
        )
        if "src/codex_context/ordinary.txt" not in workspace_files:
            problems.append("filesystem baseline excluded a nested ordinary codex_context directory")
        if "codex_context/runtime.json" in workspace_files:
            problems.append("filesystem baseline included the top-level runtime context root")

        write(workspace / "src" / "a.py", "value = 2\n")
        filesystem_audit = guard.audit_diff(
            filesystem_session["scope_session_id"],
            change_scope_map=[
                {"file": "src/a.py", "reason": "requested_change"}
            ],
            session_root=sessions,
        )
        if filesystem_audit.get("status") != "in_scope":
            problems.append("filesystem workspace change was not audited in scope")
        if filesystem_audit.get("workspace_mode") != "filesystem":
            problems.append("filesystem audit lost the workspace evidence mode")
        if filesystem_audit.get("actual_changed_files") != ["src/a.py"]:
            problems.append("filesystem audit did not derive the changed file from snapshots")
        if filesystem_audit.get("head_reconciliation") != "not_applicable":
            problems.append("filesystem audit incorrectly attempted Git HEAD reconciliation")

        protected_empty.rmdir()
        filesystem_blocked = guard.audit_diff(
            filesystem_session["scope_session_id"],
            change_scope_map=[
                {"file": "src/a.py", "reason": "requested_change"}
            ],
            session_root=sessions,
        )
        if filesystem_blocked.get("reason") != "no_touch_violation":
            problems.append("filesystem audit did not preserve an empty no_touch directory")
        if "protected-empty" not in filesystem_blocked.get("actual_changed_files", []):
            problems.append("filesystem audit suppressed an empty-directory deletion")

    with tempfile.TemporaryDirectory(prefix="scope-legacy-selftest-") as temp:
        temporary = Path(temp)
        repo = temporary / "repo"
        sessions = temporary / "sessions"
        repository(repo)
        current = guard.create_session(repo, contract(), session_root=sessions)
        legacy = legacy_payload(current)
        session_path = sessions / f"{current['scope_session_id']}.json"
        session_path.write_text(json.dumps(legacy), encoding="utf-8")
        migrated = guard.git_scope.load_scope_session(
            current["scope_session_id"], sessions
        )
        if migrated.get("schema_version") != 5:
            problems.append("legacy Scope Session did not migrate to schema v5")
        if migrated.get("baseline_branch"):
            problems.append("legacy baseline branch was guessed without recorded evidence")
        if not migrated.get("repository_identity_sha256"):
            problems.append("legacy repository identity was not deterministically rebuilt")
        if any(
            key in migrated
            for key in (
                "session_id",
                "path_authorizations",
                "consumed_decision_receipt_sha256s",
            )
        ):
            problems.append("legacy migration restored retired authorization fields")
        if migrated.get("scope_contract", {}).get("scope_semantics_version") != 3:
            problems.append("legacy contract was not normalized to semantics v3")
        for retired in (
            "authorized_dirty_files",
            "authorized_dirty_file_reason",
            "authorized_scope_expansions",
            "resolved_decisions",
            "change_budget",
        ):
            if retired in migrated.get("scope_contract", {}):
                problems.append(f"legacy contract retained retired field {retired}")
        updated = guard.update_session(
            current["scope_session_id"],
            {
                "updated_scope_contract": canonical_update(current),
                "reconciled_baseline_branch": "main",
            },
            session_root=sessions,
        )
        if updated.get("status") != "scope_session_updated":
            problems.append("migrated Scope Session could not be persisted by CAS update")
        persisted = json.loads(session_path.read_text(encoding="utf-8"))
        if persisted.get("scope_session_id") != current["scope_session_id"]:
            problems.append("migrated Scope Session was not persisted canonically")
        if persisted.get("baseline_branch") != "main":
            problems.append("legacy baseline branch reconciliation was not persisted")

        invalid = legacy_payload(current)
        invalid["status"] = "closed"
        session_path.write_text(json.dumps(invalid), encoding="utf-8")
        try:
            guard.git_scope.load_scope_session(current["scope_session_id"], sessions)
        except ValueError as exc:
            if "integrity mismatch" not in str(exc):
                problems.append("legacy integrity failure returned the wrong diagnostic")
        else:
            problems.append("tampered legacy Scope Session was accepted")

    # Case B: necessary supporting files are final evidence, not pre-write ACL.
    with tempfile.TemporaryDirectory(prefix="scope-support-selftest-") as temp:
        support_repo = Path(temp) / "repo"
        repository(support_repo)
        write(support_repo / "src" / "b.py", "support = True\n")
        write(support_repo / "include" / "c.h", "declaration\n")
        first_digest, first_entry = catalog_entry("src/b.py")
        second_digest, second_entry = catalog_entry("include/c.h")
        expanded = guard.evaluate_scope_lock(
            {
                **contract(), "repository_root": str(support_repo),
                "actual_changed_files": ["src/a.py", "src/b.py", "include/c.h", "tests/test_a.py"],
                "claimed_changed_files": ["src/a.py"],
                "support_evidence_catalog": {first_digest: first_entry, second_digest: second_entry},
                "change_scope_map": [
                    {"file": "src/b.py", "reason": "required_support", "support_evidence": {"kind": "test_failure", "source": "src/a.py", "evidence_digest": first_digest}},
                    {"file": "include/c.h", "reason": "required_support", "support_evidence": {"kind": "test_failure", "source": "src/a.py", "evidence_digest": second_digest}},
                    {"file": "tests/test_a.py", "reason": "test_or_verification_support"},
                ],
            }
        )
    if expanded.get("status") != "in_scope":
        problems.append("necessary supporting files were treated as authorization expansion")
    if expanded.get("changed_file_claim_matches") is not False:
        problems.append("claim mismatch was not retained as a diagnostic")

    blocked = guard.evaluate_scope_lock(
        {**contract(), "actual_changed_files": ["vendor/locked.py"]}
    )
    if blocked.get("reason") != "no_touch_violation":
        problems.append("explicit no_touch did not remain a hard boundary")

    unrelated = guard.evaluate_scope_lock(
        {
            **contract(),
            "actual_changed_files": ["notes/unrelated.md"],
            "change_scope_map": [
                {"file": "notes/unrelated.md", "reason": "unrelated_change"}
            ],
        }
    )
    if unrelated.get("reason") != "unrelated_change":
        problems.append("explicit unrelated change was not blocked")

    unexplained = guard.evaluate_scope_lock(
        {**contract(), "actual_changed_files": ["src/unexplained.py"]}
    )
    if unexplained.get("reason") != "unrelated_change":
        problems.append("unexplained source change was automatically treated as support")

    try:
        guard.normalize_path("../outside")
        problems.append("repository traversal was accepted")
    except ValueError:
        pass

    with tempfile.TemporaryDirectory(prefix="scope-drift-selftest-") as temp:
        temporary = Path(temp)
        repo = temporary / "repo"
        sessions = temporary / "sessions"
        repository(repo)

        # Case A: the current dirty workspace is authoritative, with no waiver.
        write(repo / "src" / "a.py", "value = 2\n")
        first = guard.create_session(repo, contract(), session_root=sessions)
        second = guard.create_session(repo, contract(), session_root=sessions)
        if first.get("scope_session_id") == second.get("scope_session_id"):
            problems.append("independent sessions reused an identity")
        if first.get("status") != "active" or second.get("status") != "active":
            problems.append("same-repository independent sessions were blocked")

        first_writes = guard.register_active_writes(
            first["scope_session_id"],
            {"write_paths": ["src/a.py"]},
            session_root=sessions,
        )
        second_writes = guard.register_active_writes(
            second["scope_session_id"],
            {"write_paths": ["src/support.py"]},
            session_root=sessions,
        )
        overlapping = guard.register_active_writes(
            second["scope_session_id"],
            {"write_paths": ["src/a.py"]},
            session_root=sessions,
        )
        if first_writes.get("status") != "write_set_registered" or second_writes.get("status") != "write_set_registered":
            problems.append("different concrete write paths were not allowed concurrently")
        if overlapping.get("status") != "path_conflict" or overlapping.get("action") != "serialize":
            problems.append("same concrete write path did not trigger serialization")
        for retired in ("user_confirmation_required", "write_authorization"):
            if retired in overlapping:
                problems.append(f"path serialization still projects retired field {retired}")

        released = guard.unregister_active_writes(
            first["scope_session_id"],
            {},
            session_root=sessions,
        )
        after_release = guard.register_active_writes(
            second["scope_session_id"],
            {"write_paths": ["src/a.py"]},
            session_root=sessions,
        )
        if released.get("status") != "write_set_released" or after_release.get("status") != "write_set_registered":
            problems.append("released active-write lease continued to block the path")

        expiring = guard.create_session(repo, contract(), session_root=sessions)
        successor = guard.create_session(repo, contract(), session_root=sessions)
        expiring_lease = guard.register_active_writes(
            expiring["scope_session_id"],
            {"write_paths": ["src/expiring.py"], "owner_identity": "expiring-owner", "lease_seconds": 300},
            session_root=sessions,
        )
        if expiring_lease.get("active_write_lease", {}).get("owner_identity") != "expiring-owner":
            problems.append("active-write lease did not bind the owner identity")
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
        for indexed_lease in index["leases"]:
            if indexed_lease.get("scope_session_id") == expiring["scope_session_id"]:
                indexed_lease["expires_at"] = "2000-01-01T00:00:00Z"
        guard.git_scope._write_active_write_index(index_path, index)
        guard.git_scope.update_scope_session(expiring_record, sessions)
        after_expiry = guard.register_active_writes(
            successor["scope_session_id"],
            {"write_paths": ["src/expiring.py"], "owner_identity": "successor-owner"},
            session_root=sessions,
        )
        if after_expiry.get("status") != "write_set_registered":
            problems.append("expired active-write lease was not automatically reclaimed")

        closing = guard.create_session(repo, contract(), session_root=sessions)
        after_close = guard.create_session(repo, contract(), session_root=sessions)
        guard.register_active_writes(
            closing["scope_session_id"],
            {"write_paths": ["src/closed.py"]},
            session_root=sessions,
        )
        closing_record = guard.git_scope.load_scope_session(closing["scope_session_id"], sessions)
        guard.git_scope.close_scope_session(closing_record, sessions)
        closed_reclaimed = guard.register_active_writes(
            after_close["scope_session_id"],
            {"write_paths": ["src/closed.py"]},
            session_root=sessions,
        )
        if closed_reclaimed.get("status") != "write_set_registered":
            problems.append("closing a Scope Session did not release its active-write lease")

        write(repo / "src" / "a.py", "value = 3\n")
        write(repo / "src" / "a.py", "value = 4\n")
        write(repo / "src" / "a.py", "value = 5\n")
        dirty_audit = guard.audit_diff(
            first["scope_session_id"],
            claimed_changed_files=[],
            change_scope_map=[
                {"file": "src/a.py", "reason": "requested_change"}
            ],
            session_root=sessions,
        )
        if dirty_audit.get("status") != "in_scope":
            problems.append("repeated dirty-file modification was blocked")
        if "dirty_patch_user_confirmation_required" in dirty_audit:
            problems.append("dirty-file flow still projects the retired confirmation field")
        if "src/a.py" not in dirty_audit.get("preexisting_dirty_files", []):
            problems.append("preexisting dirty evidence was not recorded")
        if "src/a.py" not in dirty_audit.get("task_changed_files", []):
            problems.append("task delta for dirty file was not recorded")

        # A same-task commit is reconciled rather than treated as fatal HEAD drift.
        write(repo / "src" / "support.py", "support = True\n")
        run_git(repo, "add", ".")
        run_git(repo, "commit", "-m", "task commit")
        support_digest, support_entry = catalog_entry("src/support.py")
        head_audit = guard.audit_diff(
            second["scope_session_id"],
            change_scope_map=[
                {"file": "src/a.py", "reason": "requested_change"},
                {
                    "file": "src/support.py",
                    "reason": "required_support",
                    "rationale": "same-task call-chain support committed on the baseline branch",
                    "support_evidence": {"kind": "test_failure", "source": "src/a.py", "evidence_digest": support_digest},
                },
            ],
            support_evidence_catalog={support_digest: support_entry},
            session_root=sessions,
        )
        if head_audit.get("status") != "in_scope" or head_audit.get("head_reconciled") is not True:
            problems.append("determinable HEAD drift was not auto-reconciled")
        if "src/support.py" not in head_audit.get("actual_changed_files", []):
            problems.append("committed supporting file was absent from actual diff")

        mutable = guard.create_session(repo, contract(), session_root=sessions)
        updated_contract = canonical_update(
            mutable, expected_write_paths=["src/a.py", "src/support.py"]
        )
        updated = guard.update_session(
            mutable["scope_session_id"],
            updated_contract,
            session_root=sessions,
        )
        if updated.get("status") != "scope_session_updated":
            problems.append("scope expectation update failed")
        if "user_confirmation_required" in updated:
            problems.append("scope expectation update still projects a retired confirmation field")

        final_lifecycle = guard.create_session(repo, contract(), session_root=sessions)
        write(repo / "src" / "final-lifecycle.py", "support = True\n")
        blocked_final = guard.audit_diff(
            final_lifecycle["scope_session_id"],
            phase="final",
            session_root=sessions,
        )
        if blocked_final.get("status") != "blocked" or blocked_final.get("session_closed") is not False:
            problems.append("blocked final audit closed the Scope Session")
        try:
            active_after_block = guard.git_scope.load_scope_session(
                final_lifecycle["scope_session_id"], sessions
            )
        except ValueError:
            problems.append("blocked final audit did not preserve the active Session")
        else:
            if active_after_block.get("baseline_head_sha") != final_lifecycle.get("baseline_head_sha"):
                problems.append("blocked final audit replaced the task-start baseline")
        final_support_digest, final_support_entry = catalog_entry("src/final-lifecycle.py")
        final_pass_digest, final_pass_entry = acceptance_pass()
        passed_final = guard.audit_diff(
            final_lifecycle["scope_session_id"],
            change_scope_map=[
                {
                    "file": "src/final-lifecycle.py",
                    "reason": "required_support",
                    "rationale": "final lifecycle regression support",
                    "support_evidence": {"kind": "test_failure", "source": "src/a.py", "evidence_digest": final_support_digest},
                }
            ],
            support_evidence_catalog={
                final_support_digest: final_support_entry,
                final_pass_digest: final_pass_entry,
            },
            acceptance_evidence=[{"acceptance_id": "A1", "evidence_digest": final_pass_digest}],
            verification_status="pass",
            completion_result="behavior fixed",
            phase="final",
            session_root=sessions,
        )
        if (
            passed_final.get("status") != "unverified"
            or passed_final.get("session_closed") is not False
            or passed_final.get("reason") != "trusted_verification_result_required"
        ):
            problems.append("serialized final PASS closed the Scope Session")
        active_after_serialized_pass = guard.git_scope.load_scope_session(
            final_lifecycle["scope_session_id"], sessions
        )
        if active_after_serialized_pass.get("status") != "active":
            problems.append("serialized final PASS did not preserve the active Session")

    with tempfile.TemporaryDirectory(prefix="scope-divergent-selftest-") as temp:
        temporary = Path(temp)
        repo = temporary / "repo"
        sessions = temporary / "sessions"
        repository(repo)
        run_git(repo, "branch", "other")
        write(repo / "src" / "main.py", "main = True\n")
        run_git(repo, "add", ".")
        run_git(repo, "commit", "-m", "main branch work")
        divergent = guard.create_session(repo, contract(), session_root=sessions)
        run_git(repo, "switch", "other")
        write(repo / "src" / "other.py", "other = True\n")
        run_git(repo, "add", ".")
        run_git(repo, "commit", "-m", "other branch work")
        divergent_audit = guard.audit_diff(
            divergent["scope_session_id"],
            session_root=sessions,
        )
        if divergent_audit.get("status") != "unverified":
            problems.append("divergent branch drift was treated as in-scope")
        if divergent_audit.get("head_reconciliation") != "branch_changed":
            problems.append("branch change diagnostic was not stable")
        if divergent_audit.get("automatic_support_classification_allowed") is not False:
            problems.append("divergent files were eligible for automatic support classification")
        if "src/other.py" not in divergent_audit.get("suspicious_changed_files", []):
            problems.append("divergent branch file was not reported as suspicious")

    forbidden = {
        "authorize_dirty_waiver",
        "authorize_expansion",
        "authorize_path",
    }
    if forbidden & set(dir(guard)):
        problems.append("retired pre-write authorization API remains callable")

    if problems:
        print("Scope Drift selftest: FAIL")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("Scope Drift selftest: PASS (filesystem baseline, dirty baseline, support expansion, write serialization, safe HEAD reconciliation, final lifecycle)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
