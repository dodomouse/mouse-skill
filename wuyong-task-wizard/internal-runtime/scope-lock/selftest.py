#!/usr/bin/env python3
"""Fast deterministic self-tests for Scope Guard policy semantics."""

from __future__ import annotations

from copy import deepcopy

from scope_guard import (
    ALLOWED_AUTHORIZATION_SOURCES,
    ALLOWED_REASONS,
    FORBIDDEN_AUTHORIZATION_SOURCES,
    FORBIDDEN_REASONS,
    ScopeGuardError,
    evaluate_scope_lock,
)


def base() -> dict:
    return {
        "primary_goal": "fix requested behavior",
        "acceptance": [{"id": "A1"}],
        "expected_write_paths": ["src/login/button.py"],
        "no_touch": [],
        "actual_changed_files": ["src/login/button.py"],
        "claimed_changed_files": ["src/login/button.py"],
        "change_scope_map": [
            {
                "file": "src/login/button.py",
                "acceptance_id": "A1",
                "reason": "requested_change",
                "authorization_source": "initial_scope_lock",
            }
        ],
        "change_budget": {
            "expected_files": ["src/login/button.py"],
            "expected_module_roots": ["src/login"],
            "expected_module_count": 1,
            "material_expansion_signals": [],
        },
        "case_sensitive": True,
    }


def main() -> int:
    problems: list[str] = []
    if ALLOWED_REASONS & FORBIDDEN_REASONS:
        problems.append("forbidden reason is allowed")
    if ALLOWED_AUTHORIZATION_SOURCES & FORBIDDEN_AUTHORIZATION_SOURCES:
        problems.append("forbidden authorization source is allowed")
    if evaluate_scope_lock(base())["status"] != "in_scope":
        problems.append("initial expected path must be in_scope")

    support = deepcopy(base())
    support["actual_changed_files"] = ["src/auth/framework.py"]
    support["claimed_changed_files"] = ["src/auth/framework.py"]
    support["change_scope_map"] = [
        {
            "file": "src/auth/framework.py",
            "acceptance_id": "A1",
            "reason": "required_support",
            "authorization_source": "initial_scope_lock",
            "causal_evidence": {
                "type": "compiler_or_test_dependency",
                "reference": "src/login/button.py",
            },
        }
    ]
    if evaluate_scope_lock(support)["status"] != "scope_expansion_required":
        problems.append("ordinary required_support must not auto-expand")

    same_acceptance = deepcopy(support)
    same_acceptance["change_scope_map"][0]["acceptance_id"] = "A1"
    if evaluate_scope_lock(same_acceptance)["status"] != "scope_expansion_required":
        problems.append("same Acceptance must not authorize unrelated source")

    companion = deepcopy(base())
    companion["actual_changed_files"] = ["tests/login/test_button.py"]
    companion["claimed_changed_files"] = ["tests/login/test_button.py"]
    companion["path_authorizations"] = ["tests/login/test_button.py"]
    companion["change_scope_map"] = [
        {
            "file": "tests/login/test_button.py",
            "acceptance_id": "A1",
            "reason": "test_for_requested_behavior",
            "authorization_source": "deterministic_test_companion",
            "causal_evidence": {
                "type": "deterministic_test_companion",
                "reference": "src/login/button.py",
            },
        }
    ]
    if evaluate_scope_lock(companion)["status"] != "in_scope":
        problems.append("deterministic test companion must be allowed after prewrite auth")

    no_prewrite = deepcopy(companion)
    no_prewrite["path_authorizations"] = []
    result = evaluate_scope_lock(no_prewrite)
    if result["status"] != "blocked":
        problems.append("outside initial paths require prewrite authorize-path")

    no_touch = deepcopy(base())
    no_touch["no_touch"] = ["src/"]
    if evaluate_scope_lock(no_touch)["status"] != "blocked":
        problems.append("no_touch directory must block descendants")

    mismatch = deepcopy(base())
    mismatch["claimed_changed_files"] = []
    result = evaluate_scope_lock(mismatch)
    if (
        result["status"] != "blocked"
        or result.get("reason") != "changed_file_claim_mismatch"
    ):
        problems.append("Changed File claim mismatch must block")

    absolute = deepcopy(base())
    absolute["actual_changed_files"] = ["/tmp/repo/src/login/button.py"]
    try:
        evaluate_scope_lock(absolute)
    except ScopeGuardError:
        pass
    else:
        problems.append("absolute path must be rejected")

    windows_absolute = deepcopy(base())
    windows_absolute["actual_changed_files"] = [r"C:\repo\src\login\button.py"]
    try:
        evaluate_scope_lock(windows_absolute)
    except ScopeGuardError:
        pass
    else:
        problems.append("Windows absolute path must be rejected")

    traversal = deepcopy(base())
    traversal["actual_changed_files"] = ["../src/login/button.py"]
    try:
        evaluate_scope_lock(traversal)
    except ScopeGuardError:
        pass
    else:
        problems.append("parent traversal must be rejected")

    case_attack = deepcopy(base())
    case_attack["actual_changed_files"] = ["src/login/Button.py"]
    case_attack["claimed_changed_files"] = ["src/login/Button.py"]
    case_attack["change_scope_map"][0]["file"] = "src/login/Button.py"
    if evaluate_scope_lock(case_attack)["status"] == "in_scope":
        problems.append("case-sensitive repository must not merge path identities")

    budget = deepcopy(base())
    budget["change_budget"]["expected_files"] = ["src/other.py"]
    if evaluate_scope_lock(budget)["status"] != "blocked":
        problems.append("change_budget.expected_files mismatch must block")

    module = deepcopy(base())
    module["actual_changed_files"] = ["other/module.py"]
    module["claimed_changed_files"] = ["other/module.py"]
    module["authorized_scope_expansions"] = ["other/module.py"]
    module["path_authorizations"] = ["other/module.py"]
    module["change_scope_map"] = [
        {
            "file": "other/module.py",
            "acceptance_id": "A1",
            "reason": "required_support",
            "authorization_source": "authorized_scope_expansion",
            "causal_evidence": {
                "type": "authorized_scope_expansion",
                "reference": "user authorization",
            },
        }
    ]
    if evaluate_scope_lock(module)["status"] != "scope_expansion_required":
        problems.append("module root budget must execute")

    disguised_ci = deepcopy(base())
    disguised_ci["actual_changed_files"] = [".github/workflows/ci.yml"]
    disguised_ci["claimed_changed_files"] = [".github/workflows/ci.yml"]
    disguised_ci["path_authorizations"] = [".github/workflows/ci.yml"]
    disguised_ci["change_scope_map"] = [
        {
            "file": ".github/workflows/ci.yml",
            "acceptance_id": "A1",
            "reason": "test_for_requested_behavior",
            "authorization_source": "deterministic_test_companion",
            "causal_evidence": {
                "type": "test_companion",
                "reference": "src/login/button.py",
            },
        }
    ]
    if evaluate_scope_lock(disguised_ci)["status"] != "scope_expansion_required":
        problems.append("CI file disguised as test support must require expansion")

    dirty = deepcopy(base())
    dirty["preexisting_dirty_files"] = ["src/login/button.py"]
    dirty["authorized_dirty_files"] = ["src/login/button.py"]
    dirty["authorized_dirty_file_reason"] = {
        "src/login/button.py": "explicit user target"
    }
    dirty["change_scope_map"][0]["authorization_source"] = "explicit_user_scope"
    dirty["dirty_patch_preservation"] = {"src/login/button.py": False}
    if evaluate_scope_lock(dirty)["status"] != "needs_user_decision":
        problems.append("unproven Dirty Patch preservation needs user decision")

    if problems:
        print("Wizard Scope Lock internal selftest: FAIL")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("Wizard Scope Lock internal selftest: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
