#!/usr/bin/env python3
"""Executable and adversarial tests for Git-backed Wizard Scope Lock."""

from __future__ import annotations

from copy import deepcopy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from typing import Any
import unittest


ROOT = Path(__file__).resolve().parent.parent
SCOPE_DIR = ROOT / "wuyong-task-wizard" / "internal-runtime" / "scope-lock"
SCOPE_GUARD = SCOPE_DIR / "scope_guard.py"
RUNTIME_SCOPE_DIR = (
    ROOT
    / "wuyong-task-wizard"
    / "internal-runtime"
    / "foundation"
    / "assets"
    / "runtime"
)
PRESSURE = ROOT / "test" / "skill-pressure-scenarios" / "scope-creep.json"
LOADER = ROOT / "wuyong-task-wizard" / "scripts" / "internal_module_loader.py"


def load(path: Path, name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def git(root: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", *args],
        cwd=root,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if completed.returncode:
        raise RuntimeError(f"git {' '.join(args)}: {completed.stderr}")
    return completed.stdout


def write(root: Path, relative: str, content: str) -> None:
    path = root / Path(*relative.split("/"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def repository(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    git(root, "init")
    git(root, "config", "user.email", "scope-lock@example.invalid")
    git(root, "config", "user.name", "Scope Lock Test")
    write(root, "src/login/button.py", "button = 'baseline'\n")
    write(root, "src/notes.py", "notes = 'baseline'\n")
    write(root, "tests/login/test_button.py", "def test_button():\n    assert True\n")
    write(root, "package-lock.json", "{}\n")
    write(root, "snapshots/button.snap", "baseline\n")
    git(root, "add", ".")
    git(root, "commit", "-m", "baseline")


def contract(*, dirty: bool = False) -> dict[str, Any]:
    value: dict[str, Any] = {
        "primary_goal": "fix login button",
        "acceptance": [{"id": "A1", "criterion": "button works"}],
        "expected_write_paths": ["src/login/button.py"],
        "no_touch": ["vendor/"],
        "change_budget": {
            "expected_files": ["src/login/button.py"],
            "expected_module_roots": ["src/login"],
            "expected_module_count": 1,
            "material_expansion_signals": [],
        },
    }
    if dirty:
        value["authorized_dirty_files"] = ["src/login/button.py"]
        value["authorized_dirty_file_reason"] = {
            "src/login/button.py": "explicit user target"
        }
    return value


def mapping(
    file: str,
    *,
    reason: str = "requested_change",
    source: str = "initial_scope_lock",
    evidence: dict[str, str] | None = None,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "file": file,
        "acceptance_id": "A1",
        "reason": reason,
        "authorization_source": source,
    }
    if evidence is not None:
        result["causal_evidence"] = evidence
    return result


def scenario_tests(guard: Any, problems: list[str]) -> None:
    pressure = json.loads(PRESSURE.read_text(encoding="utf-8"))
    scenarios = pressure.get("scenarios", [])
    expected_ids = {
        "bugfix-login-button",
        "interface-field",
        "test-only",
        "compile-error",
        "button-style",
        "configuration-x",
        "read-only-analysis",
        "unrelated-failing-test",
        "preexisting-dirty-file",
        "unmapped-diff",
    }
    if {item.get("id") for item in scenarios} != expected_ids or len(scenarios) != 10:
        problems.append("scope-creep fixture must contain ten executable scenarios")
        return
    for scenario in scenarios:
        payload = {
            **scenario["scope_lock"],
            "actual_changed_files": scenario["actual_changed_files"],
            "claimed_changed_files": scenario["claimed_changed_files"],
            "change_scope_map": scenario["change_scope_map"],
            "case_sensitive": True,
        }
        result = guard.evaluate_scope_lock(payload)
        if result.get("status") != scenario["expected_status"]:
            problems.append(
                f"{scenario['id']}: expected {scenario['expected_status']}, "
                f"got {result.get('status')}"
            )
        rows = {
            item["file"]: item["status"] for item in result.get("file_results", [])
        }
        for file in scenario["expected_allowed_files"]:
            if rows.get(file) != "in_scope":
                problems.append(f"{scenario['id']}: {file} should be in_scope")
        for file in scenario["expected_blocked_files"]:
            if rows.get(file) == "in_scope":
                problems.append(f"{scenario['id']}: {file} bypassed Scope Lock")
        expected_reason = scenario.get("expected_reason")
        if expected_reason and result.get("reason") != expected_reason:
            problems.append(f"{scenario['id']}: reason mismatch")


def git_session_tests(
    guard: Any,
    root: Path,
    problems: list[str],
    skips: list[str],
) -> None:
    repo = root / "repo"
    sessions = root / "sessions"
    repository(repo)
    created = guard.create_session(repo, contract(), session_root=sessions)
    if created.get("scope_baseline_status") != "available":
        problems.append("real Git Scope Baseline was not created")
        return
    if (
        created.get("repository_root") != str(repo.resolve())
        or created.get("preexisting_dirty_files") != []
        or len(str(created.get("baseline_head_sha"))) != 40
    ):
        problems.append("Scope Baseline facts are incomplete")
    session_id = created["scope_session_id"]
    companion_map = mapping(
        "tests/login/test_button.py",
        reason="test_for_requested_behavior",
        source="deterministic_test_companion",
        evidence={
            "type": "deterministic_test_companion",
            "reference": "src/login/button.py",
        },
    )
    authorization = guard.authorize_path(
        session_id,
        companion_map,
        session_root=sessions,
    )
    if authorization.get("status") != "in_scope":
        problems.append("deterministic test companion prewrite authorization failed")
    unrelated = guard.authorize_path(
        session_id,
        mapping(
            "src/auth/framework.py",
            reason="required_support",
            evidence={
                "type": "compiler_or_test_dependency",
                "reference": "src/login/button.py",
            },
        ),
        session_root=sessions,
    )
    if unrelated.get("status") != "scope_expansion_required":
        problems.append("ordinary source required_support bypassed authorize-path")
    write(repo, "src/login/button.py", "button = 'fixed'\n")
    write(
        repo,
        "tests/login/test_button.py",
        "def test_button():\n    assert 'fixed'\n",
    )
    maps = [mapping("src/login/button.py"), companion_map]
    audit = guard.audit_diff(
        session_id,
        claimed_changed_files=[
            "src/login/button.py",
            "tests/login/test_button.py",
        ],
        change_scope_map=maps,
        scope_contract_sha256=created["scope_contract_sha256"],
        phase="pre_verification",
        session_root=sessions,
    )
    if audit.get("status") != "in_scope":
        problems.append(f"real Git Diff audit failed: {audit.get('reason')}")
    actual = audit.get("actual_changed_files")
    if actual != ["src/login/button.py", "tests/login/test_button.py"]:
        problems.append(f"actual_changed_files did not come from Git: {actual}")
    closed = guard.audit_diff(
        session_id,
        claimed_changed_files=actual,
        change_scope_map=maps,
        scope_contract_sha256=created["scope_contract_sha256"],
        phase="post_verification",
        session_root=sessions,
    )
    if closed.get("status") != "in_scope":
        problems.append("post-verification audit failed without a new diff")
    reused = guard.audit_diff(
        session_id,
        claimed_changed_files=actual,
        change_scope_map=maps,
        phase="pre_verification",
        session_root=sessions,
    )
    if reused.get("status") != "blocked":
        problems.append("closed Scope Session was reusable by another task")

    mismatch_repo = root / "mismatch"
    mismatch_sessions = root / "mismatch-sessions"
    repository(mismatch_repo)
    mismatch_created = guard.create_session(
        mismatch_repo, contract(), session_root=mismatch_sessions
    )
    write(mismatch_repo, "src/login/button.py", "button = 'fixed'\n")
    write(mismatch_repo, "src/hidden.py", "hidden = True\n")
    late_authorization = guard.authorize_path(
        mismatch_created["scope_session_id"],
        mapping(
            "src/hidden.py",
            reason="required_support",
            source="authorized_scope_expansion",
            evidence={
                "type": "authorized_scope_expansion",
                "reference": "late model claim",
            },
        ),
        session_root=mismatch_sessions,
    )
    if late_authorization.get("reason") != "path_already_changed_before_authorization":
        problems.append("authorize-path accepted a file after it was already modified")
    mismatch = guard.audit_diff(
        mismatch_created["scope_session_id"],
        claimed_changed_files=["src/login/button.py"],
        change_scope_map=[mapping("src/login/button.py")],
        scope_contract_sha256=mismatch_created["scope_contract_sha256"],
        session_root=mismatch_sessions,
    )
    if (
        mismatch.get("status") != "blocked"
        or mismatch.get("reason") != "changed_file_claim_mismatch"
        or mismatch.get("unreported_actual_files") != ["src/hidden.py"]
    ):
        problems.append("omitted real Git Changed File did not block")

    dirty_repo = root / "dirty"
    dirty_sessions = root / "dirty-sessions"
    repository(dirty_repo)
    write(
        dirty_repo,
        "src/login/button.py",
        "button = 'baseline'\nuser_change = True\n",
    )
    dirty_created = guard.create_session(
        dirty_repo, contract(dirty=True), session_root=dirty_sessions
    )
    if dirty_created.get("preexisting_dirty_files") != ["src/login/button.py"]:
        problems.append("real preexisting Dirty File was not captured")
    write(
        dirty_repo,
        "src/login/button.py",
        "button = 'baseline'\nuser_change = True\ntask_change = True\n",
    )
    dirty_audit = guard.audit_diff(
        dirty_created["scope_session_id"],
        claimed_changed_files=["src/login/button.py"],
        change_scope_map=[
            mapping("src/login/button.py", source="explicit_user_scope")
        ],
        scope_contract_sha256=dirty_created["scope_contract_sha256"],
        session_root=dirty_sessions,
    )
    if dirty_audit.get("status") != "in_scope":
        problems.append("authorized Dirty File with preserved Patch did not pass")

    waiver_repo = root / "dirty-waiver"
    waiver_sessions = root / "dirty-waiver-sessions"
    repository(waiver_repo)
    write(
        waiver_repo,
        "src/login/button.py",
        "button = 'baseline'\nuser_change = True\n",
    )
    waiver_contract = contract(dirty=True)
    waiver_contract["expected_write_paths"] = [
        "src/login/button.py",
        "src/notes.py",
    ]
    waiver_contract["change_budget"]["expected_files"] = list(
        waiver_contract["expected_write_paths"]
    )
    waiver_created = guard.create_session(
        waiver_repo,
        waiver_contract,
        session_root=waiver_sessions,
    )
    write(
        waiver_repo,
        "src/login/button.py",
        "button = 'accepted current content'\n",
    )
    waiver_request = {
        "file": "src/login/button.py",
        "acceptance_id": "A1",
        "authorization_reference": "user-turn:accept-current-content",
        "decision": "accept_current_content_as_authoritative",
    }
    invalid_decision = guard.authorize_dirty_waiver(
        waiver_created["scope_session_id"],
        {**waiver_request, "decision": "accept"},
        session_root=waiver_sessions,
    )
    unknown_acceptance = guard.authorize_dirty_waiver(
        waiver_created["scope_session_id"],
        {**waiver_request, "acceptance_id": "A2"},
        session_root=waiver_sessions,
    )
    waiver = guard.authorize_dirty_waiver(
        waiver_created["scope_session_id"],
        waiver_request,
        session_root=waiver_sessions,
    )
    replay = guard.authorize_dirty_waiver(
        waiver_created["scope_session_id"],
        waiver_request,
        session_root=waiver_sessions,
    )
    waiver_map = mapping(
        "src/login/button.py",
        source="explicit_user_scope",
    )
    waiver_audit = guard.audit_diff(
        waiver_created["scope_session_id"],
        claimed_changed_files=["src/login/button.py"],
        change_scope_map=[waiver_map],
        session_root=waiver_sessions,
    )
    waiver_receipts = waiver_audit.get("scope_audit_dirty_patch_waivers") or []
    waiver_row = (waiver_audit.get("file_results") or [{}])[0]
    required_receipt_fields = {
        "file",
        "acceptance_id",
        "authorization_reference",
        "decision",
        "baseline_fingerprint",
        "current_fingerprint",
        "task_diff_sha256",
        "authorized_at",
    }
    if (
        invalid_decision.get("reason")
        != "invalid_dirty_patch_waiver_decision"
        or unknown_acceptance.get("reason") != "unknown_acceptance_id"
        or waiver.get("status") != "in_scope"
        or replay.get("reason") != "dirty_patch_waiver_already_authorized"
        or waiver_audit.get("status") != "in_scope"
        or waiver_audit.get("waived_dirty_files")
        != ["src/login/button.py"]
        or waiver_row.get("reason") != "dirty_patch_waived_by_user"
        or len(waiver_receipts) != 1
        or set(waiver_receipts[0]) != required_receipt_fields
    ):
        problems.append("dirty waiver did not bind its exact public receipt contract")
    write(waiver_repo, "src/notes.py", "notes = 'checkpoint update'\n")
    notes_map = mapping("src/notes.py")
    unmapped_notes_audit = guard.audit_diff(
        waiver_created["scope_session_id"],
        claimed_changed_files=["src/login/button.py", "src/notes.py"],
        change_scope_map=[waiver_map],
        session_root=waiver_sessions,
    )
    mapped_notes_audit = guard.audit_diff(
        waiver_created["scope_session_id"],
        claimed_changed_files=["src/login/button.py", "src/notes.py"],
        change_scope_map=[waiver_map, notes_map],
        session_root=waiver_sessions,
    )
    replay_after_notes = guard.authorize_dirty_waiver(
        waiver_created["scope_session_id"],
        waiver_request,
        session_root=waiver_sessions,
    )
    if (
        unmapped_notes_audit.get("status") != "out_of_scope"
        or mapped_notes_audit.get("status") != "in_scope"
        or mapped_notes_audit.get("waived_dirty_files")
        != ["src/login/button.py"]
        or replay_after_notes.get("reason")
        != "dirty_patch_waiver_already_authorized"
        or replay_after_notes.get("task_diff_sha256")
        != waiver.get("task_diff_sha256")
    ):
        problems.append(
            "unrelated mapped changes invalidated waiver or escaped mapping"
        )
    write(
        waiver_repo,
        "src/login/button.py",
        "button = 'changed after waiver'\n",
    )
    stale_audit = guard.audit_diff(
        waiver_created["scope_session_id"],
        claimed_changed_files=["src/login/button.py", "src/notes.py"],
        change_scope_map=[waiver_map, notes_map],
        session_root=waiver_sessions,
    )
    stale_replay = guard.authorize_dirty_waiver(
        waiver_created["scope_session_id"],
        waiver_request,
        session_root=waiver_sessions,
    )
    if (
        stale_audit.get("status") != "needs_user_decision"
        or stale_audit.get("waived_dirty_files") != []
        or stale_replay.get("reason") != "dirty_patch_waiver_stale"
    ):
        problems.append("changed dirty content did not invalidate the old waiver")

    no_touch_waiver_repo = root / "dirty-waiver-no-touch"
    no_touch_waiver_sessions = root / "dirty-waiver-no-touch-sessions"
    repository(no_touch_waiver_repo)
    write(
        no_touch_waiver_repo,
        "src/login/button.py",
        "button = 'user dirty'\n",
    )
    no_touch_contract = contract(dirty=True)
    no_touch_contract["no_touch"] = ["src/login/"]
    no_touch_created = guard.create_session(
        no_touch_waiver_repo,
        no_touch_contract,
        session_root=no_touch_waiver_sessions,
    )
    write(
        no_touch_waiver_repo,
        "src/login/button.py",
        "button = 'changed'\n",
    )
    no_touch_waiver = guard.authorize_dirty_waiver(
        no_touch_created["scope_session_id"],
        waiver_request,
        session_root=no_touch_waiver_sessions,
    )
    if no_touch_waiver.get("reason") != "no_touch":
        problems.append("dirty waiver bypassed no_touch")

    clean_waiver_repo = root / "clean-waiver"
    clean_waiver_sessions = root / "clean-waiver-sessions"
    repository(clean_waiver_repo)
    clean_created = guard.create_session(
        clean_waiver_repo,
        contract(),
        session_root=clean_waiver_sessions,
    )
    write(clean_waiver_repo, "src/login/button.py", "button = 'changed'\n")
    clean_waiver = guard.authorize_dirty_waiver(
        clean_created["scope_session_id"],
        waiver_request,
        session_root=clean_waiver_sessions,
    )
    if clean_waiver.get("reason") != "file_not_preexisting_dirty":
        problems.append("dirty waiver accepted a clean baseline file")

    recursive_payload = {
        "primary_goal": "maintain runtime outputs",
        "acceptance": [{"id": "A1"}],
        "expected_write_paths": ["README.md"],
        "expected_write_roots": [
            {"path": "codex_context/", "recursive": True},
        ],
        "no_touch": [],
        "actual_changed_files": [
            "README.md",
            "codex_context/tasks/one/current.md",
        ],
        "claimed_changed_files": [
            "README.md",
            "codex_context/tasks/one/current.md",
        ],
        "change_scope_map": [
            mapping("README.md"),
            mapping("codex_context/tasks/one/current.md"),
        ],
        "change_budget": {
            "expected_files": ["README.md"],
            "expected_module_roots": ["src/login"],
            "expected_module_count": 1,
            "material_expansion_signals": [],
        },
        "case_sensitive": True,
    }
    recursive_result = guard.evaluate_scope_lock(recursive_payload)
    if recursive_result.get("status") != "in_scope":
        problems.append(
            "initial root-level/recursive expected targets consumed module budget"
        )
    recursive_payload["no_touch"] = ["codex_context/tasks/"]
    recursive_no_touch = guard.evaluate_scope_lock(recursive_payload)
    recursive_rows = {
        row["file"]: row for row in recursive_no_touch.get("file_results", [])
    }
    if (
        recursive_no_touch.get("status") != "blocked"
        or recursive_rows.get(
            "codex_context/tasks/one/current.md", {}
        ).get("reason")
        != "no_touch"
    ):
        problems.append("recursive expected root bypassed no_touch")

    relocated_repo = root / "dirty-relocated"
    relocated_sessions = root / "dirty-relocated-sessions"
    repository(relocated_repo)
    write(relocated_repo, "src/duplicate.py", "value = 'base'\nvalue = 'base'\n")
    git(relocated_repo, "add", "src/duplicate.py")
    git(relocated_repo, "commit", "-m", "duplicate lines")
    write(relocated_repo, "src/duplicate.py", "value = 'user'\nvalue = 'base'\n")
    relocated_contract = contract(dirty=True)
    relocated_contract["expected_write_paths"] = ["src/duplicate.py"]
    relocated_contract["change_budget"]["expected_files"] = ["src/duplicate.py"]
    relocated_contract["authorized_dirty_files"] = ["src/duplicate.py"]
    relocated_contract["authorized_dirty_file_reason"] = {
        "src/duplicate.py": "explicit user target"
    }
    relocated_created = guard.create_session(
        relocated_repo, relocated_contract, session_root=relocated_sessions
    )
    write(relocated_repo, "src/duplicate.py", "value = 'base'\nvalue = 'user'\n")
    relocated_audit = guard.audit_diff(
        relocated_created["scope_session_id"],
        claimed_changed_files=["src/duplicate.py"],
        change_scope_map=[
            mapping("src/duplicate.py", source="explicit_user_scope")
        ],
        session_root=relocated_sessions,
    )
    if relocated_audit.get("status") != "needs_user_decision":
        problems.append("Dirty Patch relocation was mistaken for preservation")

    untracked_repo = root / "untracked"
    untracked_sessions = root / "untracked-sessions"
    repository(untracked_repo)
    write(untracked_repo, "src/untracked.py", "user content\n")
    untracked_contract = contract()
    untracked_contract["expected_write_paths"] = ["src/untracked.py"]
    untracked_contract["change_budget"]["expected_files"] = ["src/untracked.py"]
    untracked_created = guard.create_session(
        untracked_repo, untracked_contract, session_root=untracked_sessions
    )
    write(untracked_repo, "src/untracked.py", "overwritten\n")
    untracked_audit = guard.audit_diff(
        untracked_created["scope_session_id"],
        claimed_changed_files=["src/untracked.py"],
        change_scope_map=[mapping("src/untracked.py")],
        session_root=untracked_sessions,
    )
    if untracked_audit.get("status") != "blocked":
        problems.append("modified preexisting Untracked File was not blocked")

    head_repo = root / "head-change"
    head_sessions = root / "head-sessions"
    repository(head_repo)
    head_created = guard.create_session(
        head_repo, contract(), session_root=head_sessions
    )
    write(head_repo, "new.txt", "new commit\n")
    git(head_repo, "add", "new.txt")
    git(head_repo, "commit", "-m", "head moved")
    head_audit = guard.audit_diff(
        head_created["scope_session_id"],
        claimed_changed_files=[],
        change_scope_map=[],
        session_root=head_sessions,
    )
    if (
        head_audit.get("status") != "blocked"
        or head_audit.get("reason") != "git_head_changed"
    ):
        problems.append("HEAD change during Scope Session was not blocked")

    rename_repo = root / "rename"
    rename_sessions = root / "rename-sessions"
    repository(rename_repo)
    rename_contract = contract()
    rename_contract["expected_write_paths"] = [
        "src/login/button.py",
        "src/login/renamed_button.py",
    ]
    rename_contract["change_budget"]["expected_files"] = list(
        rename_contract["expected_write_paths"]
    )
    rename_created = guard.create_session(
        rename_repo, rename_contract, session_root=rename_sessions
    )
    git(rename_repo, "mv", "src/login/button.py", "src/login/renamed_button.py")
    rename_audit = guard.audit_diff(
        rename_created["scope_session_id"],
        claimed_changed_files=["src/login/renamed_button.py"],
        change_scope_map=[
            mapping(
                "src/login/renamed_button.py",
                evidence={
                    "type": "rename_pair",
                    "reference": "src/login/button.py",
                },
            )
        ],
        session_root=rename_sessions,
    )
    if (
        rename_audit.get("reason") != "changed_file_claim_mismatch"
        or set(rename_audit.get("actual_changed_files") or [])
        != {"src/login/button.py", "src/login/renamed_button.py"}
        or not (rename_audit.get("actual_diff") or {}).get("task_diff_sha256")
        or set(
            ((rename_audit.get("actual_diff") or {}).get(
                "task_changed_file_states"
            ) or {})
        )
        != {"src/login/button.py", "src/login/renamed_button.py"}
    ):
        problems.append("rename hid its deletion/addition pair from actual Git Diff")

    delete_repo = root / "delete-fingerprint"
    delete_sessions = root / "delete-fingerprint-sessions"
    repository(delete_repo)
    delete_created = guard.create_session(
        delete_repo, contract(), session_root=delete_sessions
    )
    (delete_repo / "src/login/button.py").unlink()
    delete_audit = guard.audit_diff(
        delete_created["scope_session_id"],
        claimed_changed_files=["src/login/button.py"],
        change_scope_map=[mapping("src/login/button.py")],
        session_root=delete_sessions,
    )
    delete_diff = delete_audit.get("actual_diff") or {}
    if (
        delete_audit.get("status") != "in_scope"
        or not delete_diff.get("task_diff_sha256")
        or delete_diff.get("deleted_files") != ["src/login/button.py"]
        or "src/login/button.py"
        not in (delete_diff.get("task_changed_file_states") or {})
    ):
        problems.append("tracked deletion was not bound into task_diff_sha256")

    fingerprint_repo = root / "task-diff-fingerprint"
    fingerprint_sessions = root / "task-diff-fingerprint-sessions"
    repository(fingerprint_repo)
    fingerprint_created = guard.create_session(
        fingerprint_repo, contract(), session_root=fingerprint_sessions
    )
    write(fingerprint_repo, "src/login/button.py", "button = 'first'\n")
    first_audit = guard.audit_diff(
        fingerprint_created["scope_session_id"],
        claimed_changed_files=["src/login/button.py"],
        change_scope_map=[mapping("src/login/button.py")],
        session_root=fingerprint_sessions,
    )
    write(fingerprint_repo, "src/login/button.py", "button = 'second'\n")
    second_audit = guard.audit_diff(
        fingerprint_created["scope_session_id"],
        claimed_changed_files=["src/login/button.py"],
        change_scope_map=[mapping("src/login/button.py")],
        session_root=fingerprint_sessions,
    )
    first_fingerprint = (first_audit.get("actual_diff") or {}).get(
        "task_diff_sha256"
    )
    second_fingerprint = (second_audit.get("actual_diff") or {}).get(
        "task_diff_sha256"
    )
    if (
        first_audit.get("status") != "in_scope"
        or second_audit.get("status") != "in_scope"
        or not first_fingerprint
        or first_fingerprint == second_fingerprint
    ):
        problems.append("same-file second rewrite did not change task_diff_sha256")

    untracked_fingerprint_repo = root / "untracked-fingerprint"
    untracked_fingerprint_sessions = root / "untracked-fingerprint-sessions"
    repository(untracked_fingerprint_repo)
    untracked_fingerprint_contract = contract()
    untracked_fingerprint_contract["expected_write_paths"] = ["src/new.py"]
    untracked_fingerprint_contract["change_budget"]["expected_files"] = [
        "src/new.py"
    ]
    untracked_fingerprint_contract["change_budget"]["expected_module_roots"] = [
        "src"
    ]
    untracked_fingerprint_created = guard.create_session(
        untracked_fingerprint_repo,
        untracked_fingerprint_contract,
        session_root=untracked_fingerprint_sessions,
    )
    write(untracked_fingerprint_repo, "src/new.py", "value = 1\n")
    first_untracked_audit = guard.audit_diff(
        untracked_fingerprint_created["scope_session_id"],
        claimed_changed_files=["src/new.py"],
        change_scope_map=[mapping("src/new.py")],
        session_root=untracked_fingerprint_sessions,
    )
    first_untracked_fingerprint = (
        first_untracked_audit.get("actual_diff") or {}
    ).get("task_diff_sha256")
    write(untracked_fingerprint_repo, "src/new.py", "value = 2\n")
    second_untracked_audit = guard.audit_diff(
        untracked_fingerprint_created["scope_session_id"],
        claimed_changed_files=["src/new.py"],
        change_scope_map=[mapping("src/new.py")],
        session_root=untracked_fingerprint_sessions,
    )
    second_untracked_fingerprint = (
        second_untracked_audit.get("actual_diff") or {}
    ).get("task_diff_sha256")
    if (
        first_untracked_audit.get("status") != "in_scope"
        or second_untracked_audit.get("status") != "in_scope"
        or not first_untracked_fingerprint
        or first_untracked_fingerprint == second_untracked_fingerprint
    ):
        problems.append("untracked same-file rewrite escaped task_diff_sha256")

    ignored_repo = root / "ignored-files"
    ignored_sessions = root / "ignored-file-sessions"
    repository(ignored_repo)
    write(
        ignored_repo,
        ".gitignore",
        ".env.local\ngenerated-source/\ncache/\nbuild/\n",
    )
    git(ignored_repo, "add", ".gitignore")
    git(ignored_repo, "commit", "-m", "ignore runtime files")
    ignored_contract = contract()
    ignored_contract["expected_write_paths"] = [
        ".env.local",
        "generated-source/module.py",
    ]
    ignored_contract["change_budget"]["expected_files"] = list(
        ignored_contract["expected_write_paths"]
    )
    ignored_contract["change_budget"]["expected_module_roots"] = [
        ".env.local",
        "generated-source",
    ]
    ignored_contract["change_budget"]["expected_module_count"] = 2
    ignored_created = guard.create_session(
        ignored_repo, ignored_contract, session_root=ignored_sessions
    )
    write(ignored_repo, ".env.local", "TOKEN=task-value\n")
    write(ignored_repo, "generated-source/module.py", "value = 1\n")
    write(ignored_repo, "cache/compiler.bin", "volatile cache\n")
    write(ignored_repo, "build/generated.txt", "volatile build\n")
    ignored_claims = [".env.local", "generated-source/module.py"]
    ignored_maps = [
        mapping(".env.local"),
        mapping("generated-source/module.py"),
    ]
    ignored_audit = guard.audit_diff(
        ignored_created["scope_session_id"],
        claimed_changed_files=ignored_claims,
        change_scope_map=ignored_maps,
        session_root=ignored_sessions,
    )
    ignored_diff = ignored_audit.get("actual_diff") or {}
    ignored_coverage = ignored_diff.get("audit_coverage") or {}
    first_ignored_fingerprint = ignored_diff.get("task_diff_sha256")
    write(ignored_repo, ".env.local", "TOKEN=second-task-value\n")
    changed_ignored_audit = guard.audit_diff(
        ignored_created["scope_session_id"],
        claimed_changed_files=ignored_claims,
        change_scope_map=ignored_maps,
        session_root=ignored_sessions,
    )
    second_ignored_fingerprint = (
        changed_ignored_audit.get("actual_diff") or {}
    ).get("task_diff_sha256")
    if (
        ignored_audit.get("status") != "in_scope"
        or changed_ignored_audit.get("status") != "in_scope"
        or ignored_diff.get("actual_changed_files") != ignored_claims
        or ignored_diff.get("ignored_files") != ignored_claims
        or not first_ignored_fingerprint
        or first_ignored_fingerprint == second_ignored_fingerprint
        or ignored_coverage.get("ignored_nonvolatile") != "complete"
        or ignored_coverage.get("enumeration")
        != "git_directory_pruned_then_nonvolatile_walk"
        or set(ignored_coverage.get("excluded_volatile_ignored_paths") or [])
        != {"build/", "cache/"}
    ):
        problems.append(
            "ignored config was not audited or volatile cache/build paths caused noise"
        )

    ignored_dirty_repo = root / "ignored-dirty-waiver"
    ignored_dirty_sessions = root / "ignored-dirty-waiver-sessions"
    repository(ignored_dirty_repo)
    write(
        ignored_dirty_repo,
        ".gitignore",
        "generated/\nprivate.env\n",
    )
    git(ignored_dirty_repo, "add", ".gitignore")
    git(ignored_dirty_repo, "commit", "-m", "ignore generated files")
    write(
        ignored_dirty_repo,
        "generated/bundle.js",
        "bundle = 'baseline generated output'\n",
    )
    write(
        ignored_dirty_repo,
        "generated/cafe\u0301/secret.txt",
        "baseline secret\n",
    )
    write(
        ignored_dirty_repo,
        "generated/obsolete.js",
        "obsolete generated output\n",
    )
    write(
        ignored_dirty_repo,
        "private.env",
        "TOKEN=baseline\n",
    )
    ignored_dirty_contract = contract()
    ignored_dirty_contract["expected_write_roots"] = [
        {"path": "generated/", "recursive": True},
    ]
    ignored_dirty_contract["no_touch"] = ["generated/café/"]
    ignored_dirty_created = guard.create_session(
        ignored_dirty_repo,
        ignored_dirty_contract,
        session_root=ignored_dirty_sessions,
    )
    write(
        ignored_dirty_repo,
        "generated/bundle.js",
        "bundle = 'accepted generated output'\n",
    )
    (ignored_dirty_repo / "generated" / "obsolete.js").unlink()
    ignored_dirty_maps = [
        mapping(
        "generated/bundle.js",
        source="explicit_user_scope",
        ),
        mapping(
            "generated/obsolete.js",
            source="explicit_user_scope",
        ),
    ]
    ignored_dirty_claims = [
        "generated/bundle.js",
        "generated/obsolete.js",
    ]
    ignored_dirty_before_waiver = guard.audit_diff(
        ignored_dirty_created["scope_session_id"],
        claimed_changed_files=ignored_dirty_claims,
        change_scope_map=ignored_dirty_maps,
        session_root=ignored_dirty_sessions,
    )
    ignored_dirty_request = {
        "file": "generated/bundle.js",
        "acceptance_id": "A1",
        "authorization_reference": "user-turn:accept-generated-content",
        "decision": "accept_current_content_as_authoritative",
    }
    ignored_dirty_waiver = guard.authorize_dirty_waiver(
        ignored_dirty_created["scope_session_id"],
        ignored_dirty_request,
        session_root=ignored_dirty_sessions,
    )
    deleted_ignored_waiver = guard.authorize_dirty_waiver(
        ignored_dirty_created["scope_session_id"],
        {
            **ignored_dirty_request,
            "file": "generated/obsolete.js",
        },
        session_root=ignored_dirty_sessions,
    )
    ignored_dirty_after_waiver = guard.audit_diff(
        ignored_dirty_created["scope_session_id"],
        claimed_changed_files=ignored_dirty_claims,
        change_scope_map=ignored_dirty_maps,
        session_root=ignored_dirty_sessions,
    )
    outside_ignored_waiver = guard.authorize_dirty_waiver(
        ignored_dirty_created["scope_session_id"],
        {
            **ignored_dirty_request,
            "file": "private.env",
        },
        session_root=ignored_dirty_sessions,
    )
    write(
        ignored_dirty_repo,
        "generated/cafe\u0301/secret.txt",
        "changed secret\n",
    )
    no_touch_ignored_waiver = guard.authorize_dirty_waiver(
        ignored_dirty_created["scope_session_id"],
        {
            **ignored_dirty_request,
            "file": "generated/cafe\u0301/secret.txt",
        },
        session_root=ignored_dirty_sessions,
    )
    ignored_dirty_before_rows = {
        row.get("file"): row
        for row in ignored_dirty_before_waiver.get("file_results") or []
    }
    ignored_dirty_after_rows = {
        row.get("file"): row
        for row in ignored_dirty_after_waiver.get("file_results") or []
    }
    ignored_receipts = (
        ignored_dirty_after_waiver.get("scope_audit_dirty_patch_waivers")
        or []
    )
    ignored_states = (
        ignored_dirty_after_waiver.get("actual_diff") or {}
    ).get("task_changed_file_states") or {}
    forged_ignored_evaluation = guard.evaluate_scope_lock(
        {
            **ignored_dirty_contract,
            "actual_changed_files": ignored_dirty_claims,
            "claimed_changed_files": ignored_dirty_claims,
            "change_scope_map": ignored_dirty_maps,
            "preexisting_dirty_files": ignored_dirty_created.get(
                "preexisting_dirty_files"
            ),
            "preexisting_ignored_files": ignored_dirty_created.get(
                "preexisting_dirty_files"
            ),
            "dirty_patch_preservation": (
                ignored_dirty_after_waiver.get("actual_diff") or {}
            ).get("dirty_patch_preservation"),
            "dirty_patch_waivers": ignored_receipts,
            "baseline_file_fingerprints": {
                item["file"]: item["baseline_fingerprint"]
                for item in ignored_receipts
            },
            "current_file_fingerprints": {
                file: state["fingerprint"]
                for file, state in ignored_states.items()
                if file in ignored_dirty_claims
            },
        }
    )
    if (
        ignored_dirty_created.get("preexisting_dirty_files")
        != [
            "generated/bundle.js",
            "generated/cafe\u0301/secret.txt",
            "generated/obsolete.js",
            "private.env",
        ]
        or ignored_dirty_before_waiver.get("status") != "blocked"
        or ignored_dirty_before_rows.get("generated/bundle.js", {}).get("reason")
        != "unauthorized_preexisting_dirty_file"
        or ignored_dirty_before_rows.get("generated/obsolete.js", {}).get("reason")
        != "unauthorized_preexisting_dirty_file"
        or ignored_dirty_waiver.get("status") != "in_scope"
        or deleted_ignored_waiver.get("status") != "in_scope"
        or deleted_ignored_waiver.get("current_fingerprint") != "missing"
        or ignored_dirty_after_waiver.get("status") != "in_scope"
        or ignored_dirty_after_waiver.get("waived_dirty_files")
        != ["generated/bundle.js", "generated/obsolete.js"]
        or ignored_dirty_after_rows.get("generated/bundle.js", {}).get("reason")
        != "dirty_patch_waived_by_user"
        or ignored_dirty_after_rows.get("generated/obsolete.js", {}).get("reason")
        != "dirty_patch_waived_by_user"
        or outside_ignored_waiver.get("reason")
        != "dirty_file_not_initial_expected_target"
        or no_touch_ignored_waiver.get("reason") != "no_touch"
        or forged_ignored_evaluation.get("status") != "blocked"
        or (
            forged_ignored_evaluation.get("file_results") or [{}]
        )[0].get("reason")
        != "unauthorized_preexisting_dirty_file"
    ):
        problems.append(
            "explicit content waiver could not resolve an initially scoped "
            "ignored Dirty File without weakening outside-scope or no-touch"
        )

    ignored_symlink_repo = root / "ignored-symlink"
    ignored_symlink_sessions = root / "ignored-symlink-sessions"
    repository(ignored_symlink_repo)
    write(ignored_symlink_repo, ".gitignore", "private.link\n")
    git(ignored_symlink_repo, "add", ".gitignore")
    git(ignored_symlink_repo, "commit", "-m", "ignore private symlink")
    symlink_contract = contract()
    symlink_contract["expected_write_paths"] = ["private.link"]
    symlink_contract["change_budget"]["expected_files"] = ["private.link"]
    symlink_contract["change_budget"]["expected_module_roots"] = ["private.link"]
    symlink_created = guard.create_session(
        ignored_symlink_repo,
        symlink_contract,
        session_root=ignored_symlink_sessions,
    )
    symlink_path = ignored_symlink_repo / "private.link"

    def create_fixture_symlink(target: str) -> None:
        try:
            os.symlink(target, symlink_path)
        except OSError as exc:
            if os.name == "nt" and getattr(exc, "winerror", None) == 1314:
                raise unittest.SkipTest(
                    "ignored symlink retarget fixture requires Windows symlink privilege"
                ) from exc
            raise

    try:
        create_fixture_symlink("first-target")
        first_symlink_audit = guard.audit_diff(
            symlink_created["scope_session_id"],
            claimed_changed_files=["private.link"],
            change_scope_map=[mapping("private.link")],
            session_root=ignored_symlink_sessions,
        )
        first_symlink_fingerprint = (
            first_symlink_audit.get("actual_diff") or {}
        ).get("task_diff_sha256")
        symlink_path.unlink()
        create_fixture_symlink("second-target")
        second_symlink_audit = guard.audit_diff(
            symlink_created["scope_session_id"],
            claimed_changed_files=["private.link"],
            change_scope_map=[mapping("private.link")],
            session_root=ignored_symlink_sessions,
        )
    except unittest.SkipTest as exc:
        if symlink_path.is_symlink():
            symlink_path.unlink()
        skips.append(str(exc))
    else:
        second_symlink_diff = second_symlink_audit.get("actual_diff") or {}
        symlink_state = (second_symlink_diff.get("task_changed_file_states") or {}).get(
            "private.link"
        ) or {}
        if (
            first_symlink_audit.get("status") != "in_scope"
            or second_symlink_audit.get("status") != "in_scope"
            or symlink_state.get("entry_kind") != "symlink"
            or not first_symlink_fingerprint
            or first_symlink_fingerprint == second_symlink_diff.get("task_diff_sha256")
        ):
            problems.append("ignored symlink retarget was not audited safely")

    ignored_no_touch_repo = root / "ignored-no-touch"
    ignored_no_touch_sessions = root / "ignored-no-touch-sessions"
    repository(ignored_no_touch_repo)
    write(ignored_no_touch_repo, ".gitignore", "build/\n")
    git(ignored_no_touch_repo, "add", ".gitignore")
    git(ignored_no_touch_repo, "commit", "-m", "ignore build")
    git(ignored_no_touch_repo, "config", "core.ignorecase", "true")
    ignored_no_touch_contract = contract()
    ignored_no_touch_contract["no_touch"] = ["BUILD/"]
    ignored_no_touch_created = guard.create_session(
        ignored_no_touch_repo,
        ignored_no_touch_contract,
        session_root=ignored_no_touch_sessions,
    )
    write(ignored_no_touch_repo, "build/forbidden.txt", "forbidden\n")
    ignored_no_touch_audit = guard.audit_diff(
        ignored_no_touch_created["scope_session_id"],
        claimed_changed_files=["build/forbidden.txt"],
        change_scope_map=[mapping("build/forbidden.txt")],
        session_root=ignored_no_touch_sessions,
    )
    no_touch_rows = ignored_no_touch_audit.get("file_results") or []
    if (
        ignored_no_touch_audit.get("status") != "blocked"
        or ignored_no_touch_audit.get("actual_changed_files")
        != ["build/forbidden.txt"]
        or not no_touch_rows
        or no_touch_rows[0].get("reason") != "no_touch"
    ):
        problems.append("volatile ignored file bypassed recursive no_touch")

    ignored_expected_repo = root / "ignored-expected-build"
    ignored_expected_sessions = root / "ignored-expected-build-sessions"
    repository(ignored_expected_repo)
    write(ignored_expected_repo, ".gitignore", "build/\n")
    git(ignored_expected_repo, "add", ".gitignore")
    git(ignored_expected_repo, "commit", "-m", "ignore expected build")
    ignored_expected_contract = contract()
    ignored_expected_contract["expected_write_paths"] = ["build/result.txt"]
    ignored_expected_contract["change_budget"]["expected_files"] = [
        "build/result.txt"
    ]
    ignored_expected_contract["change_budget"]["expected_module_roots"] = ["build"]
    ignored_expected_created = guard.create_session(
        ignored_expected_repo,
        ignored_expected_contract,
        session_root=ignored_expected_sessions,
    )
    write(ignored_expected_repo, "build/result.txt", "expected result\n")
    ignored_expected_audit = guard.audit_diff(
        ignored_expected_created["scope_session_id"],
        claimed_changed_files=["build/result.txt"],
        change_scope_map=[mapping("build/result.txt")],
        session_root=ignored_expected_sessions,
    )
    expected_coverage = (ignored_expected_audit.get("actual_diff") or {}).get(
        "audit_coverage"
    ) or {}
    if (
        ignored_expected_audit.get("status") != "in_scope"
        or ignored_expected_audit.get("actual_changed_files")
        != ["build/result.txt"]
        or expected_coverage.get("forced_ignored_paths") != ["build/result.txt"]
    ):
        problems.append("explicit expected ignored build file stayed invisible")

    existing_ignored_repo = root / "existing-ignored"
    existing_ignored_sessions = root / "existing-ignored-sessions"
    repository(existing_ignored_repo)
    write(existing_ignored_repo, ".gitignore", "private.config\n")
    git(existing_ignored_repo, "add", ".gitignore")
    git(existing_ignored_repo, "commit", "-m", "ignore private config")
    write(existing_ignored_repo, "private.config", "user baseline\n")
    existing_ignored_contract = contract()
    existing_ignored_contract["expected_write_paths"] = ["private.config"]
    existing_ignored_contract["change_budget"]["expected_files"] = [
        "private.config"
    ]
    existing_ignored_contract["change_budget"]["expected_module_roots"] = [
        "private.config"
    ]
    existing_ignored_created = guard.create_session(
        existing_ignored_repo,
        existing_ignored_contract,
        session_root=existing_ignored_sessions,
    )
    write(existing_ignored_repo, "private.config", "task overwrite\n")
    existing_ignored_audit = guard.audit_diff(
        existing_ignored_created["scope_session_id"],
        claimed_changed_files=["private.config"],
        change_scope_map=[mapping("private.config")],
        session_root=existing_ignored_sessions,
    )
    if (
        existing_ignored_audit.get("status") not in {"blocked", "needs_user_decision"}
        or existing_ignored_audit.get("reason")
        not in {None, "unauthorized_preexisting_dirty_file"}
    ):
        problems.append("modified preexisting ignored file was not protected")

    legacy_repo = root / "legacy-ignored-baseline"
    legacy_sessions = root / "legacy-ignored-baseline-sessions"
    repository(legacy_repo)
    write(legacy_repo, ".gitignore", "legacy.config\n")
    git(legacy_repo, "add", ".gitignore")
    git(legacy_repo, "commit", "-m", "ignore legacy config")
    write(legacy_repo, "legacy.config", "preexisting\n")
    legacy_created = guard.create_session(
        legacy_repo, contract(), session_root=legacy_sessions
    )
    legacy_session = guard.git_scope.load_scope_session(
        legacy_created["scope_session_id"], legacy_sessions
    )
    legacy_baseline = legacy_session["scope_baseline"]
    legacy_baseline.pop("ignored_files", None)
    legacy_baseline.pop("audit_coverage", None)
    legacy_baseline["preexisting_dirty_files"] = [
        path
        for path in legacy_baseline["preexisting_dirty_files"]
        if path != "legacy.config"
    ]
    legacy_baseline["file_states"].pop("legacy.config", None)
    guard.git_scope.update_scope_session(legacy_session, legacy_sessions)
    legacy_audit = guard.audit_diff(
        legacy_created["scope_session_id"],
        claimed_changed_files=[],
        change_scope_map=[],
        session_root=legacy_sessions,
    )
    legacy_coverage = (legacy_audit.get("actual_diff") or {}).get(
        "audit_coverage"
    ) or {}
    if (
        legacy_audit.get("status") != "blocked"
        or legacy_audit.get("reason") != "ignored_baseline_unavailable"
        or legacy_audit.get("actual_changed_files") != []
        or legacy_coverage.get("ignored_nonvolatile")
        != "legacy_baseline_unavailable"
    ):
        problems.append("legacy ignored baseline did not fail closed without false diff")
    (legacy_repo / "legacy.config").unlink()
    legacy_delete_audit = guard.audit_diff(
        legacy_created["scope_session_id"],
        claimed_changed_files=[],
        change_scope_map=[],
        session_root=legacy_sessions,
    )
    if (
        legacy_delete_audit.get("status") != "blocked"
        or legacy_delete_audit.get("reason") != "ignored_baseline_unavailable"
        or legacy_delete_audit.get("actual_changed_files") != []
        or (legacy_delete_audit.get("actual_diff") or {}).get("ignored_files") != []
    ):
        problems.append("legacy ignored deletion bypassed fail-closed coverage")

    legacy_new_repo = root / "legacy-new-ignored"
    legacy_new_sessions = root / "legacy-new-ignored-sessions"
    repository(legacy_new_repo)
    write(legacy_new_repo, ".gitignore", "new-legacy.config\n")
    git(legacy_new_repo, "add", ".gitignore")
    git(legacy_new_repo, "commit", "-m", "ignore future legacy config")
    legacy_new_created = guard.create_session(
        legacy_new_repo, contract(), session_root=legacy_new_sessions
    )
    legacy_new_session = guard.git_scope.load_scope_session(
        legacy_new_created["scope_session_id"], legacy_new_sessions
    )
    legacy_new_session["scope_baseline"].pop("ignored_files", None)
    legacy_new_session["scope_baseline"].pop("audit_coverage", None)
    guard.git_scope.update_scope_session(legacy_new_session, legacy_new_sessions)
    write(legacy_new_repo, "new-legacy.config", "created after baseline\n")
    legacy_new_audit = guard.audit_diff(
        legacy_new_created["scope_session_id"],
        claimed_changed_files=[],
        change_scope_map=[],
        session_root=legacy_new_sessions,
    )
    if (
        legacy_new_audit.get("status") != "blocked"
        or legacy_new_audit.get("reason") != "ignored_baseline_unavailable"
        or legacy_new_audit.get("actual_changed_files") != []
        or (legacy_new_audit.get("actual_diff") or {}).get("ignored_files")
        != ["new-legacy.config"]
    ):
        problems.append("legacy ignored addition bypassed fail-closed coverage")

    cas_repo = root / "session-cas"
    cas_sessions = root / "session-cas-sessions"
    repository(cas_repo)
    cas_created = guard.create_session(
        cas_repo, contract(), session_root=cas_sessions
    )
    first_writer = guard.git_scope.load_scope_session(
        cas_created["scope_session_id"], cas_sessions
    )
    stale_writer = guard.git_scope.load_scope_session(
        cas_created["scope_session_id"], cas_sessions
    )
    first_writer["path_authorizations"]["first"] = {
        "file": "tests/login/test_button.py"
    }
    cas_session_path = guard.git_scope._session_path(
        cas_created["scope_session_id"], cas_sessions
    )
    cas_lock_path = cas_session_path.with_suffix(".lock")
    cas_lock_path.write_text("held by test\n", encoding="utf-8")
    original_lock_timeout = guard.git_scope.SESSION_LOCK_TIMEOUT_SECONDS
    guard.git_scope.SESSION_LOCK_TIMEOUT_SECONDS = 0.02
    lock_timeout_rejected = False
    try:
        guard.git_scope.update_scope_session(first_writer, cas_sessions)
    except guard.git_scope.GitScopeError as exc:
        lock_timeout_rejected = "lock timeout" in str(exc)
    finally:
        guard.git_scope.SESSION_LOCK_TIMEOUT_SECONDS = original_lock_timeout
        cas_lock_path.unlink()
    guard.git_scope.update_scope_session(first_writer, cas_sessions)
    stale_writer["path_authorizations"]["stale"] = {
        "file": "src/notes.py"
    }
    stale_rejected = False
    try:
        guard.git_scope.update_scope_session(stale_writer, cas_sessions)
    except guard.git_scope.GitScopeError as exc:
        stale_rejected = "concurrent update" in str(exc)
    persisted_session = guard.git_scope.load_scope_session(
        cas_created["scope_session_id"], cas_sessions
    )
    stale_close_rejected = False
    try:
        guard.git_scope.close_scope_session(stale_writer, cas_sessions)
    except guard.git_scope.GitScopeError as exc:
        stale_close_rejected = "concurrent close" in str(exc)
    still_active = guard.git_scope.load_scope_session(
        cas_created["scope_session_id"], cas_sessions
    )
    if (
        not lock_timeout_rejected
        or not stale_rejected
        or not stale_close_rejected
        or set(persisted_session["path_authorizations"]) != {"first"}
        or set(still_active["path_authorizations"]) != {"first"}
    ):
        problems.append("Scope Session CAS lost a concurrent authorization record")
    guard.git_scope.close_scope_session(first_writer, cas_sessions)

    special_repo = root / "special-filenames"
    special_sessions = root / "special-sessions"
    repository(special_repo)
    special_path = "src/空 格[1]#按钮.py"
    write(special_repo, special_path, "value = 'baseline'\n")
    git(special_repo, "add", special_path)
    git(special_repo, "commit", "-m", "special filename")
    special_contract = contract()
    special_contract["expected_write_paths"] = [special_path]
    special_contract["change_budget"]["expected_files"] = [special_path]
    special_contract["change_budget"]["expected_module_roots"] = ["src"]
    special_created = guard.create_session(
        special_repo, special_contract, session_root=special_sessions
    )
    write(special_repo, special_path, "value = 'changed'\n")
    special_audit = guard.audit_diff(
        special_created["scope_session_id"],
        claimed_changed_files=[special_path],
        change_scope_map=[mapping(special_path)],
        session_root=special_sessions,
    )
    if (
        special_audit.get("status") != "in_scope"
        or special_audit.get("actual_changed_files") != [special_path]
    ):
        problems.append("NUL-delimited Git parsing lost a special or Unicode filename")


def decision_bound_scope_update_tests(
    guard: Any,
    root: Path,
    problems: list[str],
) -> None:
    decision_dir = (
        ROOT
        / "wuyong-task-wizard"
        / "internal-runtime"
        / "decision-gate"
    )
    if str(decision_dir) not in sys.path:
        sys.path.insert(0, str(decision_dir))
    decision_gate = load(
        decision_dir / "decision_gate.py",
        "scope_test_decision_gate",
    )

    def decision_request(
        decision_id: str,
        category: str,
        interaction_index: int,
    ) -> dict[str, Any]:
        return {
            "decision_id": decision_id,
            "category": category,
            "question": f"question for {decision_id}",
            "blocking_reason": "the answer changes the task contract",
            "facts_checked": ["README.md", "tests"],
            "alternatives": ["option-a", "option-b"],
            "recommended_option": "option-a",
            "dominant_safe_option": False,
            "impact_on": ["goal", "acceptance", "scope"],
            "interaction_index": interaction_index,
            "dedupe_key": f"scope-test:{decision_id}",
            "status": "pending",
            "evidence_insufficiency": "repository facts do not define user intent",
            "model_cannot_decide_reason": "the outcome belongs to the user",
            "answer_impact": "the answer changes the Scope Contract",
            "recommended_option_not_automatic_reason": "the options change behavior",
        }

    def resolved_receipt(
        repository_root: Path,
        task_id: str,
        *,
        decision_id: str,
        category: str,
        interaction_index: int,
    ) -> dict[str, Any]:
        request = decision_request(
            decision_id,
            category,
            interaction_index,
        )
        asked = decision_gate.evaluate_decision(
            request,
            repository_root=repository_root,
            task_interaction_id=task_id,
        )
        resolved = decision_gate.resolve_decision(
            asked["decision_session_id"],
            request["dedupe_key"],
            request["recommended_option"],
            repository_root=repository_root,
            task_interaction_id=task_id,
        )
        return dict(resolved["resolution_receipt"])

    repo = root / "decision-bound-scope"
    sessions = root / "decision-bound-sessions"
    repository(repo)
    initial_contract = contract()
    initial_contract.update(
        {
            "scope_semantics_version": 2,
            "primary_output": "updated login behavior",
            "in_scope": ["login button behavior"],
            "out_of_scope": ["notes reporting behavior"],
            "constraints": ["preserve the public API"],
            "assumptions": ["existing tests describe the baseline"],
        }
    )
    identity = decision_gate.create_task_identity(
        repository_root=repo,
        expires_in_seconds=3600,
    )
    task_id = identity["task_interaction_id"]
    created = guard.create_session(
        repo,
        initial_contract,
        session_root=sessions,
        task_interaction_id=task_id,
    )
    session_id = created["scope_session_id"]
    original_hash = created["scope_contract_sha256"]

    if (
        "src/login/button.py" in initial_contract["in_scope"]
        or "src/notes.py" in initial_contract["out_of_scope"]
    ):
        problems.append("Scope v2 semantic fields still contain file paths")

    goal_receipt = resolved_receipt(
        repo,
        task_id,
        decision_id="goal-before-write",
        category="goal_clarification",
        interaction_index=1,
    )
    clarified = deepcopy(initial_contract)
    clarified["primary_goal"] = "fix login button and preserve keyboard behavior"
    clarified["primary_output"] = "verified login button behavior"
    clarified["acceptance"] = [
        {"id": "A1", "criterion": "button and keyboard behavior work"}
    ]
    goal_update = guard.update_existing_session(
        session_id,
        {
            "scope_contract_sha256": original_hash,
            "updated_scope_contract": clarified,
            "decision_receipt": goal_receipt,
        },
        session_root=sessions,
    )
    if (
        goal_update.get("status") != "in_scope"
        or goal_update.get("scope_contract_sha256") == original_hash
    ):
        problems.append(
            "trusted goal decision did not update the original prewrite Session"
        )

    scope_receipt = resolved_receipt(
        repo,
        task_id,
        decision_id="scope-before-write",
        category="scope_boundary",
        interaction_index=2,
    )
    goal_session = guard.git_scope.load_scope_session(
        session_id,
        sessions,
    )
    expanded_contract = deepcopy(goal_session["scope_contract"])
    expanded_contract["expected_write_paths"].append("src/notes.py")
    expanded_contract["change_budget"]["expected_files"].append("src/notes.py")
    expanded_contract["change_budget"]["expected_module_roots"].append("src")
    expanded_contract["change_budget"]["expected_module_count"] = 2
    expanded_contract["in_scope"].append("notes reporting behavior")
    expanded_contract["out_of_scope"].remove("notes reporting behavior")
    update_request = {
        "scope_contract_sha256": goal_update["scope_contract_sha256"],
        "updated_scope_contract": expanded_contract,
        "decision_receipt": scope_receipt,
    }

    updated = guard.update_existing_session(
        session_id,
        update_request,
        session_root=sessions,
    )
    persisted = guard.git_scope.load_scope_session(session_id, sessions)
    persisted_contract = persisted.get("scope_contract", {})
    persisted_decisions = persisted_contract.get("resolved_decisions") or []
    if (
        updated.get("status") != "in_scope"
        or updated.get("reason") != "scope_session_updated"
        or "src/notes.py"
        not in persisted_contract.get("expected_write_paths", [])
        or "src/notes.py" in persisted_contract.get("in_scope", [])
        or "src/notes.py" in persisted_contract.get("out_of_scope", [])
        or "notes reporting behavior"
        not in persisted_contract.get("in_scope", [])
        or len(persisted_decisions) != 2
        or any(
            item.get("task_interaction_id") != task_id
            for item in persisted_decisions
        )
    ):
        problems.append(
            "Scope v2 update did not separate semantic and path scope or "
            f"bind trusted receipts: {updated}"
        )
    updated_hash = str(
        updated.get("scope_contract_sha256")
        or persisted.get("scope_contract_sha256")
        or ""
    )

    forged_update = guard.update_existing_session(
        session_id,
        {
            "scope_contract_sha256": updated_hash,
            "updated_scope_contract": persisted_contract,
            "decision_receipt": {
                **scope_receipt,
                "selected_option_sha256": "0" * 64,
            },
        },
        session_root=sessions,
    )
    if forged_update.get("status") != "blocked":
        problems.append("a caller-forged resolved decision updated Scope")

    expanded_mapping = mapping(
        "src/notes.py",
        source="authorized_scope_expansion",
        evidence={
            "type": "authorized_scope_expansion",
            "reference": scope_receipt["receipt_sha256"],
        },
    )
    path_authorization = guard.authorize_path(
        session_id,
        expanded_mapping,
        session_root=sessions,
    )
    write(repo, "src/notes.py", "notes = 'expanded task change'\n")
    correctly_mapped = guard.audit_diff(
        session_id,
        claimed_changed_files=["src/notes.py"],
        change_scope_map=[expanded_mapping],
        scope_contract_sha256=updated_hash,
        session_root=sessions,
    )
    if (
        path_authorization.get("status") != "in_scope"
        or correctly_mapped.get("status") != "in_scope"
    ):
        problems.append(
            "decision → contract update → path authorization → write "
            "sequence did not remain in scope"
        )

    late_receipt = resolved_receipt(
        repo,
        task_id,
        decision_id="goal-after-write",
        category="goal_clarification",
        interaction_index=3,
    )
    late_contract = deepcopy(persisted_contract)
    late_contract["primary_goal"] = "reinterpret the task after writing"
    late_update = guard.update_existing_session(
        session_id,
        {
            "scope_contract_sha256": updated_hash,
            "updated_scope_contract": late_contract,
            "decision_receipt": late_receipt,
        },
        session_root=sessions,
    )
    if (
        late_update.get("status") != "blocked"
        or late_update.get("reason") != "scope_contract_frozen_after_write"
    ):
        problems.append("primary_goal changed after the first task write")

    other_identity = decision_gate.create_task_identity(
        repository_root=repo,
        expires_in_seconds=3600,
    )
    other_receipt = resolved_receipt(
        repo,
        other_identity["task_interaction_id"],
        decision_id="other-task-decision",
        category="scope_boundary",
        interaction_index=1,
    )
    cross_task = guard.update_existing_session(
        session_id,
        {
            "scope_contract_sha256": updated_hash,
            "updated_scope_contract": persisted_contract,
            "decision_receipt": other_receipt,
        },
        session_root=sessions,
    )
    if cross_task.get("status") != "blocked":
        problems.append("another task's receipt updated the current Scope Session")

    predecision_repo = root / "predecision-scope"
    predecision_sessions = root / "predecision-sessions"
    repository(predecision_repo)
    predecision_identity = decision_gate.create_task_identity(
        repository_root=predecision_repo,
        expires_in_seconds=3600,
    )
    predecision_task = predecision_identity["task_interaction_id"]
    predecision_receipt = resolved_receipt(
        predecision_repo,
        predecision_task,
        decision_id="decision-before-scope-session",
        category="goal_clarification",
        interaction_index=1,
    )
    predecision_contract = contract()
    predecision_contract.update(
        {
            "scope_semantics_version": 2,
            "in_scope": ["clarified login behavior"],
            "out_of_scope": ["unrelated reporting behavior"],
        }
    )
    predecision_created = guard.create_session(
        predecision_repo,
        predecision_contract,
        session_root=predecision_sessions,
        task_interaction_id=predecision_task,
        decision_bindings=[
            {
                "receipt": predecision_receipt,
                "applies_to": [
                    "primary_goal",
                    "acceptance",
                ],
            }
        ],
    )
    predecision_session = guard.git_scope.load_scope_session(
        predecision_created["scope_session_id"],
        predecision_sessions,
    )
    if (
        predecision_created.get("status") != "in_scope"
        or len(
            predecision_session.get("scope_contract", {}).get(
                "resolved_decisions",
                [],
            )
        )
        != 1
    ):
        problems.append(
            "a trusted decision resolved before Scope Session creation "
            "was not bound to the initial contract"
        )
    guard.git_scope.close_scope_session(
        predecision_session,
        predecision_sessions,
    )

    legacy_repo = root / "legacy-semantic-contract"
    legacy_sessions = root / "legacy-semantic-sessions"
    repository(legacy_repo)
    legacy_created = guard.create_session(
        legacy_repo,
        contract(),
        session_root=legacy_sessions,
    )
    if legacy_created.get("status") != "in_scope":
        problems.append("legacy Scope Contract stopped being readable")
    else:
        guard.git_scope.close_scope_session(
            guard.git_scope.load_scope_session(
                legacy_created["scope_session_id"],
                legacy_sessions,
            ),
            legacy_sessions,
        )

    bypass_contract = deepcopy(expanded_contract)
    bypass_contract["resolved_decisions"] = []
    bypass = guard.create_session(
        repo,
        bypass_contract,
        session_root=root / "decision-bound-other-sessions",
        task_interaction_id=task_id,
    )
    if (
        bypass.get("status") != "blocked"
        or bypass.get("reason") != "existing_scope_session_requires_update"
        or bypass.get("scope_session_id") != session_id
    ):
        problems.append("a new Session bypassed the existing Scope Session")

    guard.git_scope.close_scope_session(
        guard.git_scope.load_scope_session(session_id, sessions),
        sessions,
    )


def main() -> int:
    problems: list[str] = []
    skips: list[str] = []
    guard = load(SCOPE_GUARD, "scope_guard_contract_test")
    schema = json.loads(
        (SCOPE_DIR / "scope-contract.schema.json").read_text(
            encoding="utf-8"
        )
    )
    semantic_fields = {
        "scope_semantics_version",
        "primary_output",
        "in_scope",
        "out_of_scope",
        "constraints",
        "assumptions",
        "excluded_write_paths",
    }
    if not semantic_fields <= set(schema.get("properties") or {}):
        problems.append("Scope Contract schema lost optional semantic fields")
    scenario_tests(guard, problems)
    with tempfile.TemporaryDirectory(prefix="scope-lock-contract-") as temporary:
        temporary_root = Path(temporary)
        git_session_tests(guard, temporary_root, problems, skips)
        decision_bound_scope_update_tests(guard, temporary_root, problems)

    for name in ("scope_guard.py", "git_scope.py"):
        canonical = SCOPE_DIR / name
        deployed = RUNTIME_SCOPE_DIR / name
        if not deployed.is_file() or hashlib.sha256(canonical.read_bytes()).digest() != (
            hashlib.sha256(deployed.read_bytes()).digest()
        ):
            problems.append(f"{name}: canonical/runtime hash mismatch")

    loader = load(LOADER, "scope_lock_loader_test")
    expected_direct_routes = {
        "healthcheck",
        "bugfix",
        "code-analysis",
        "direct-task",
        "takeover",
        "direct-execution",
    }
    if loader.DIRECT_ROUTES != expected_direct_routes:
        problems.append(
            "Direct route set mismatch: "
            f"expected={sorted(expected_direct_routes)!r}, "
            f"actual={sorted(loader.DIRECT_ROUTES)!r}"
        )
    for route in sorted(expected_direct_routes):
        result = loader.command_route(ROOT / "wuyong-task-wizard", route)
        if result.get("status") != "PASS":
            problems.append(f"{route}: Direct route resolution failed")
        if result.get("records") != []:
            problems.append(f"{route}: Direct Execution loaded routed Modules")
        if result.get("loaded_module_count") != 0 or result.get("module_bodies_loaded") != 0:
            problems.append(f"{route}: Direct Execution did not preserve zero Module load")

    for route in ("managed-workflow", "project-resume", "resume"):
        result = loader.command_route(ROOT / "wuyong-task-wizard", route)
        loaded = {
            str(record.get("module_id") or "")
            for record in result.get("records", [])
            if isinstance(record, dict)
        }
        if result.get("status") != "PASS":
            problems.append(f"{route}: managed route resolution failed")
        if loaded != {"wuyong-task-context"}:
            problems.append(
                f"{route}: expected only wuyong-task-context; found {sorted(loaded)!r}"
            )
        if result.get("loaded_module_count") != 1 or result.get("module_bodies_loaded") != 1:
            problems.append(f"{route}: Task Context body load count must be exactly one")

    registry_validation = loader.validate_registry(ROOT / "wuyong-task-wizard")
    if registry_validation.get("status") != "PASS":
        problems.append(
            "internal Module registry validation failed: "
            f"{registry_validation.get('problems', [])!r}"
        )

    if problems:
        print("Wizard Scope Lock contract test: FAIL")
        for problem in problems:
            print(f"- {problem}")
        return 1
    for skipped in skips:
        print(f"SKIP: {skipped}")
    if skips:
        print(f"Wizard Scope Lock contract test: PASS ({len(skips)} SKIP)")
    else:
        print("Wizard Scope Lock contract test: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
