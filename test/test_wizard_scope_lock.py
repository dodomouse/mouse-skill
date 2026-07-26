#!/usr/bin/env python3
"""Executable and adversarial tests for Git-backed Wizard Scope Lock."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
SCOPE_DIR = ROOT / "wuyong-task-wizard" / "internal-runtime" / "scope-lock"
SCOPE_GUARD = SCOPE_DIR / "scope_guard.py"
RUNTIME_SCOPE_DIR = (
    ROOT
    / "wuyong-task-wizard"
    / "internal-modules"
    / "wuyong-runtime-foundation"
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


def git_session_tests(guard: Any, root: Path, problems: list[str]) -> None:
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
    ):
        problems.append("rename hid its deletion/addition pair from actual Git Diff")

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


def main() -> int:
    problems: list[str] = []
    guard = load(SCOPE_GUARD, "scope_guard_contract_test")
    scenario_tests(guard, problems)
    with tempfile.TemporaryDirectory(prefix="scope-lock-contract-") as temporary:
        git_session_tests(guard, Path(temporary), problems)

    for name in ("scope_guard.py", "git_scope.py"):
        canonical = SCOPE_DIR / name
        deployed = RUNTIME_SCOPE_DIR / name
        if not deployed.is_file() or hashlib.sha256(canonical.read_bytes()).digest() != (
            hashlib.sha256(deployed.read_bytes()).digest()
        ):
            problems.append(f"{name}: canonical/runtime hash mismatch")

    loader = load(LOADER, "scope_lock_loader_test")
    for route in ("healthcheck", "bugfix", "code-analysis", "small-task"):
        if "wuyong-slice-contract" in loader.ROUTE_MODULES[route]:
            problems.append(f"{route}: Direct Execution loaded full Slice Contract")
    for route in ("managed-workflow", "large-playdown", "takeover", "execution.runtime"):
        if "wuyong-slice-contract" not in loader.ROUTE_MODULES[route]:
            problems.append(f"{route}: Managed route lost full Slice Contract")

    if problems:
        print("Wizard Scope Lock contract test: FAIL")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("Wizard Scope Lock contract test: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
