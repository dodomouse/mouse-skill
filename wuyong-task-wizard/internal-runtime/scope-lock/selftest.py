#!/usr/bin/env python3
"""Self-tests for the deterministic Wizard Scope Guard."""

from __future__ import annotations

from copy import deepcopy

from scope_guard import ALLOWED_REASONS, FORBIDDEN_REASONS, evaluate_scope_lock


def base() -> dict:
    return {
        "primary_goal": "fix the requested behavior",
        "acceptance": [{"id": "A1", "criterion": "requested behavior works"}],
        "expected_write_paths": ["src/login/button.py", "test/test_login_button.py"],
        "no_touch": [],
        "preexisting_dirty_files": [],
        "changed_files": ["src/login/button.py"],
        "change_scope_map": [
            {
                "file": "src/login/button.py",
                "acceptance_id": "A1",
                "reason": "requested_change",
            }
        ],
        "change_budget": {
            "expected_files": ["src/login/button.py", "test/test_login_button.py"],
            "expected_module_count": 1,
            "material_expansion_signals": [],
        },
    }


def main() -> int:
    problems: list[str] = []
    if ALLOWED_REASONS != {
        "requested_change",
        "required_support",
        "test_for_requested_behavior",
    }:
        problems.append("allowed reason vocabulary drifted")
    if ALLOWED_REASONS & FORBIDDEN_REASONS:
        problems.append("forbidden reason is accidentally allowed")
    if evaluate_scope_lock(base())["status"] != "in_scope":
        problems.append("expected requested change must be in scope")

    unmapped = deepcopy(base())
    unmapped["change_scope_map"] = []
    result = evaluate_scope_lock(unmapped)
    if result["status"] != "out_of_scope" or result["unmapped_changed_files"] != [
        "src/login/button.py"
    ]:
        problems.append("unmapped Changed File must be out_of_scope")

    invalid_reason = deepcopy(base())
    invalid_reason["change_scope_map"][0]["reason"] = "cleanup"
    if evaluate_scope_lock(invalid_reason)["status"] != "out_of_scope":
        problems.append("cleanup reason must be out_of_scope")

    no_touch = deepcopy(base())
    no_touch["no_touch"] = ["src/login/button.py"]
    if evaluate_scope_lock(no_touch)["status"] != "blocked":
        problems.append("no_touch Changed File must be blocked")

    dirty = deepcopy(base())
    dirty["preexisting_dirty_files"] = ["src/login/button.py"]
    if evaluate_scope_lock(dirty)["status"] != "blocked":
        problems.append("preexisting Dirty File must be blocked")

    support = deepcopy(base())
    support["changed_files"] = ["src/login/callback.py"]
    support["change_scope_map"] = [
        {
            "file": "src/login/callback.py",
            "acceptance_id": "A1",
            "reason": "required_support",
        }
    ]
    support_result = evaluate_scope_lock(support)
    if (
        support_result["status"] != "in_scope"
        or not support_result["scope_expansions"]
    ):
        problems.append("small direct required_support expansion must be recorded and allowed")

    material = deepcopy(support)
    material["changed_files"] = ["package.json"]
    material["change_scope_map"][0]["file"] = "package.json"
    if evaluate_scope_lock(material)["status"] != "scope_expansion_required":
        problems.append("dependency/build manifest expansion must require authorization")

    requested_expansion = deepcopy(support)
    requested_expansion["change_scope_map"][0]["reason"] = "requested_change"
    if (
        evaluate_scope_lock(requested_expansion)["status"]
        != "scope_expansion_required"
    ):
        problems.append("unexpected requested path must require scope expansion")

    read_only = deepcopy(base())
    read_only["changed_files"] = []
    read_only["change_scope_map"] = []
    if evaluate_scope_lock(read_only)["status"] != "in_scope":
        problems.append("read-only task with no Changed File must be in scope")

    signaled = deepcopy(support)
    signaled["change_budget"]["material_expansion_signals"] = ["new_public_api"]
    if evaluate_scope_lock(signaled)["status"] != "scope_expansion_required":
        problems.append("explicit material expansion signal must require authorization")

    if problems:
        print("Wizard Scope Lock internal selftest: FAIL")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("Wizard Scope Lock internal selftest: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
