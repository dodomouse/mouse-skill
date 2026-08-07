#!/usr/bin/env python3
"""Fast deterministic self-tests for Scope Guard policy semantics."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import subprocess
import tempfile

from scope_guard import (
    ALLOWED_AUTHORIZATION_SOURCES,
    ALLOWED_REASONS,
    FORBIDDEN_AUTHORIZATION_SOURCES,
    FORBIDDEN_REASONS,
    ScopeGuardError,
    audit_diff,
    authorize_dirty_waiver,
    authorize_expansion,
    authorize_path,
    create_session,
    decision_gate,
    evaluate_scope_lock,
    git_scope,
    update_existing_session,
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

    initial_roots = deepcopy(base())
    initial_roots["expected_write_paths"] = ["README.md"]
    initial_roots["expected_write_roots"] = [
        {"path": "codex_context/", "recursive": True}
    ]
    initial_roots["actual_changed_files"] = [
        "README.md",
        "codex_context/task/current.md",
    ]
    initial_roots["claimed_changed_files"] = list(
        initial_roots["actual_changed_files"]
    )
    initial_roots["change_scope_map"] = [
        {
            "file": file,
            "acceptance_id": "A1",
            "reason": "requested_change",
            "authorization_source": "initial_scope_lock",
        }
        for file in initial_roots["actual_changed_files"]
    ]
    initial_roots["change_budget"] = {
        "expected_files": ["README.md"],
        "expected_module_roots": ["src/login"],
        "expected_module_count": 1,
        "material_expansion_signals": [],
    }
    initial_root_result = evaluate_scope_lock(initial_roots)
    if initial_root_result["status"] != "in_scope":
        problems.append(
            "initial root-level paths and recursive write-root descendants "
            "must not consume business module budget"
        )
    explicit_root = deepcopy(initial_roots)
    explicit_root["change_scope_map"][1][
        "authorization_source"
    ] = "explicit_user_scope"
    if evaluate_scope_lock(explicit_root)["status"] != "in_scope":
        problems.append(
            "recursive write-root descendants must accept explicit_user_scope"
        )
    blocked_root = deepcopy(initial_roots)
    blocked_root["no_touch"] = ["codex_context/task/"]
    blocked_root_result = evaluate_scope_lock(blocked_root)
    blocked_root_rows = {
        row["file"]: row for row in blocked_root_result.get("file_results", [])
    }
    if (
        blocked_root_result["status"] != "blocked"
        or blocked_root_rows.get(
            "codex_context/task/current.md", {}
        ).get("reason")
        != "no_touch"
    ):
        problems.append("recursive expected_write_roots must not bypass no_touch")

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

    empty_budget_files = deepcopy(base())
    empty_budget_files["change_budget"]["expected_files"] = []
    if evaluate_scope_lock(empty_budget_files)["status"] != "blocked":
        problems.append("empty budget expected_files must not bypass initial paths")

    no_budget = deepcopy(base())
    no_budget.pop("change_budget")
    if evaluate_scope_lock(no_budget)["status"] != "in_scope":
        problems.append("omitted change_budget must retain legacy compatibility")

    module = deepcopy(base())
    module["actual_changed_files"] = ["other/module.py"]
    module["claimed_changed_files"] = ["other/module.py"]
    module["authorized_scope_expansions"] = ["other/module.py"]
    module["scope_expansion_authorizations"] = [
        {
            "file": "other/module.py",
            "acceptance_id": "A1",
            "authorization_reference": "user authorization",
        }
    ]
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
    if evaluate_scope_lock(module)["status"] != "in_scope":
        problems.append("authorized expansion must override the initial module budget")

    receipt_missing = deepcopy(module)
    receipt_missing.pop("scope_expansion_authorizations")
    if evaluate_scope_lock(receipt_missing)["status"] != "scope_expansion_required":
        problems.append("caller expansion path without Session receipt must not pass")

    wrong_receipt_acceptance = deepcopy(module)
    wrong_receipt_acceptance["scope_expansion_authorizations"][0][
        "acceptance_id"
    ] = "A2"
    if (
        evaluate_scope_lock(wrong_receipt_acceptance)["status"]
        != "scope_expansion_required"
    ):
        problems.append("Session receipt must bind the mapped Acceptance")

    wrong_receipt_reference = deepcopy(module)
    wrong_receipt_reference["scope_expansion_authorizations"][0][
        "authorization_reference"
    ] = "different user authorization"
    if (
        evaluate_scope_lock(wrong_receipt_reference)["status"]
        != "scope_expansion_required"
    ):
        problems.append("Session receipt must bind the causal evidence reference")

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
    valid_dirty_receipt = {
        "file": "src/login/button.py",
        "acceptance_id": "A1",
        "authorization_reference": "user-turn:direct-evaluate",
        "decision": "accept_current_content_as_authoritative",
        "baseline_fingerprint": "baseline-fingerprint",
        "current_fingerprint": "current-fingerprint",
        "task_diff_sha256": "task-diff",
        "authorized_at": "2026-07-27T00:00:00Z",
    }
    waived_dirty = deepcopy(dirty)
    waived_dirty["dirty_patch_waivers"] = [valid_dirty_receipt]
    waived_dirty["baseline_file_fingerprints"] = {
        "src/login/button.py": "baseline-fingerprint"
    }
    waived_dirty["current_file_fingerprints"] = {
        "src/login/button.py": "current-fingerprint"
    }
    waived_dirty["task_diff_sha256"] = "task-diff"
    waived_dirty_result = evaluate_scope_lock(waived_dirty)
    if (
        waived_dirty_result["status"] != "in_scope"
        or waived_dirty_result.get("waived_dirty_files")
        != ["src/login/button.py"]
    ):
        problems.append("valid dirty waiver receipt must be auditable")
    wrong_dirty_acceptance = deepcopy(waived_dirty)
    wrong_dirty_acceptance["dirty_patch_waivers"][0]["acceptance_id"] = "A2"
    if (
        evaluate_scope_lock(wrong_dirty_acceptance)["status"]
        != "needs_user_decision"
    ):
        problems.append("dirty waiver must bind the mapped Acceptance")
    wrong_dirty_fingerprint = deepcopy(waived_dirty)
    wrong_dirty_fingerprint["current_file_fingerprints"][
        "src/login/button.py"
    ] = "different-current-fingerprint"
    if (
        evaluate_scope_lock(wrong_dirty_fingerprint)["status"]
        != "needs_user_decision"
    ):
        problems.append("dirty waiver must bind the current content fingerprint")

    with tempfile.TemporaryDirectory(prefix="wizard-scope-expansion-") as raw_tmp:
        temp_root = Path(raw_tmp)
        repository = temp_root / "repository"
        session_root = temp_root / "sessions"
        repository.mkdir()
        subprocess.run(
            ["git", "init", "-q"],
            cwd=repository,
            check=True,
        )
        subprocess.run(
            ["git", "config", "user.email", "scope@example.invalid"],
            cwd=repository,
            check=True,
        )
        subprocess.run(
            ["git", "config", "user.name", "Scope Selftest"],
            cwd=repository,
            check=True,
        )
        source = repository / "src" / "login" / "button.py"
        source.parent.mkdir(parents=True)
        source.write_text("enabled = True\n", encoding="utf-8")
        late_tracked_file = repository / "late-tracked.py"
        late_tracked_file.write_text("baseline = True\n", encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=repository, check=True)
        subprocess.run(
            ["git", "commit", "-qm", "baseline"],
            cwd=repository,
            check=True,
        )
        contract = {
            key: deepcopy(value)
            for key, value in base().items()
            if key
            not in {
                "actual_changed_files",
                "claimed_changed_files",
                "change_scope_map",
                "case_sensitive",
            }
        }
        contract["no_touch"] = ["vendor/"]
        contract["scope_semantics_version"] = 2
        semantic_contract = deepcopy(contract)
        semantic_contract.update(
            {
                "primary_output": "updated login behavior",
                "in_scope": ["login button behavior"],
                "out_of_scope": ["unrelated module behavior"],
                "constraints": ["preserve the public API"],
                "assumptions": ["tests describe the baseline"],
            }
        )
        original_capture = git_scope.capture_git_snapshot
        capture_count = 0

        def counted_capture(*args, **kwargs):
            nonlocal capture_count
            capture_count += 1
            return original_capture(*args, **kwargs)

        git_scope.capture_git_snapshot = counted_capture
        try:
            try:
                semantic_created = create_session(
                    repository,
                    semantic_contract,
                    session_root=session_root,
                )
            except ScopeGuardError:
                problems.append(
                    "optional semantic Scope Contract fields were rejected"
                )
            else:
                git_scope.close_scope_session(
                    git_scope.load_scope_session(
                        semantic_created["scope_session_id"],
                        session_root,
                    ),
                    session_root,
                )
        finally:
            git_scope.capture_git_snapshot = original_capture
        if capture_count != 1:
            problems.append(
                "create-session must capture exactly one authoritative Git baseline; "
                f"got {capture_count}"
            )
        preloaded = deepcopy(contract)
        preloaded["authorized_scope_expansions"] = ["other/module.py"]
        try:
            create_session(repository, preloaded, session_root=session_root)
        except ScopeGuardError:
            pass
        else:
            problems.append("create-session must reject preloaded expansion claims")
        preloaded_decision = deepcopy(contract)
        preloaded_decision["resolved_decisions"] = [
            {
                "decision_id": "preloaded",
                "category": "scope_boundary",
                "selected_option": "expand",
                "dedupe_key": "scope:preloaded",
                "authorization_reference": "user-turn:preloaded",
                "scope_session_id": "caller-invented",
            }
        ]
        try:
            create_session(
                repository,
                preloaded_decision,
                session_root=session_root,
            )
        except ScopeGuardError:
            pass
        else:
            problems.append(
                "create-session must reject preloaded resolved decisions"
            )

        invalid_contracts = [
            (
                {
                    key: value
                    for key, value in contract.items()
                    if key != "primary_goal"
                },
                "missing required contract field",
            ),
            ({**contract, "acceptance": []}, "empty Acceptance"),
            (
                {**contract, "acceptance": [{"acceptance_id": "A1"}]},
                "legacy-only Acceptance object",
            ),
            ({**contract, "caller_claimed_trust": True}, "unknown contract field"),
            (
                {**contract, "change_budget": {"expected_files": []}},
                "partial change budget",
            ),
        ]
        for invalid_contract, label in invalid_contracts:
            try:
                create_session(
                    repository,
                    invalid_contract,
                    session_root=session_root,
                )
            except ScopeGuardError:
                pass
            else:
                problems.append(f"create-session accepted {label}")

        identity = decision_gate.create_task_identity(
            repository_root=repository,
            expires_in_seconds=3600,
        )
        task_id = identity["task_interaction_id"]
        created = create_session(
            repository,
            contract,
            session_root=session_root,
            task_interaction_id=task_id,
        )
        session_id = str(created["scope_session_id"])
        bypass_contract = deepcopy(contract)
        bypass_contract["expected_write_paths"].append("other/module.py")
        bypass_contract["change_budget"]["expected_files"].append(
            "other/module.py"
        )
        bypass_contract["change_budget"][
            "expected_module_roots"
        ].append("other")
        bypass_contract["change_budget"]["expected_module_count"] = 2
        bypass = create_session(
            repository,
            bypass_contract,
            session_root=session_root,
        )
        if (
            bypass.get("status") != "blocked"
            or bypass.get("reason")
            != "existing_scope_session_requires_update"
            or bypass.get("scope_session_id") != session_id
        ):
            problems.append(
                "same-root new Session bypassed update-existing-session"
            )
        session_case_sensitive = bool(
            git_scope.load_scope_session(
                session_id, session_root
            )["scope_baseline"].get("case_sensitive", True)
        )
        def receipt(
            decision_id: str,
            interaction_index: int,
        ) -> dict:
            request = {
                "decision_id": decision_id,
                "category": "scope_boundary",
                "question": "expand scope?",
                "blocking_reason": "changes write scope",
                "facts_checked": ["repository"],
                "alternatives": ["include", "exclude"],
                "recommended_option": "include",
                "dominant_safe_option": False,
                "impact_on": ["scope"],
                "interaction_index": interaction_index,
                "dedupe_key": f"scope:{decision_id}",
                "status": "pending",
                "evidence_insufficiency": "user scope is required",
                "model_cannot_decide_reason": "scope belongs to the user",
                "answer_impact": "changes expected paths",
                "recommended_option_not_automatic_reason": "changes task scope",
            }
            asked = decision_gate.evaluate_decision(
                request,
                repository_root=repository,
                task_interaction_id=task_id,
            )
            resolved = decision_gate.resolve_decision(
                asked["decision_session_id"],
                request["dedupe_key"],
                request["recommended_option"],
                repository_root=repository,
                task_interaction_id=task_id,
            )
            return dict(resolved["resolution_receipt"])

        trusted_receipt = receipt("scope-expansion-selftest", 1)
        reference = trusted_receipt["receipt_sha256"]
        unauthorized_contract = deepcopy(contract)
        unauthorized_contract["expected_write_paths"].append(
            "unapproved/module.py"
        )
        unauthorized_contract["change_budget"]["expected_files"].append(
            "unapproved/module.py"
        )
        unauthorized_contract["change_budget"][
            "expected_module_roots"
        ].append("unapproved")
        unauthorized_contract["change_budget"]["expected_module_count"] = 2
        unauthorized_update = update_existing_session(
            session_id,
            {
                "scope_contract_sha256": created[
                    "scope_contract_sha256"
                ],
                "updated_scope_contract": unauthorized_contract,
                "decision_receipt": {
                    **trusted_receipt,
                    "selected_option_sha256": "0" * 64,
                },
            },
            session_root=session_root,
        )
        unchanged_session = git_scope.load_scope_session(
            session_id,
            session_root,
        )
        if (
            unauthorized_update.get("status") != "blocked"
            or unauthorized_update.get("reason")
            != "invalid_decision_resolution_receipt"
            or unchanged_session.get("scope_contract_sha256")
            != created["scope_contract_sha256"]
        ):
            problems.append(
                "unapproved update-existing-session changed Scope Contract"
            )
        updated_contract = deepcopy(contract)
        updated_contract["expected_write_paths"].append("other/module.py")
        updated_contract["change_budget"]["expected_files"].append(
            "other/module.py"
        )
        updated_contract["change_budget"][
            "expected_module_roots"
        ].append("other")
        updated_contract["change_budget"]["expected_module_count"] = 2
        bound_update = update_existing_session(
            session_id,
            {
                "scope_contract_sha256": created[
                    "scope_contract_sha256"
                ],
                "updated_scope_contract": updated_contract,
                "decision_receipt": trusted_receipt,
            },
            session_root=session_root,
        )
        bound_session = git_scope.load_scope_session(
            session_id,
            session_root,
        )
        bound_decisions = (
            bound_session.get("scope_contract", {}).get(
                "resolved_decisions"
            )
            or []
        )
        if (
            bound_update.get("status") != "in_scope"
            or bound_update.get("scope_contract_sha256")
            == created["scope_contract_sha256"]
            or not bound_decisions
            or bound_decisions[0].get("scope_session_id") != session_id
        ):
            problems.append(
                "resolved decision was not bound to the existing Scope Session"
            )
        expansion = authorize_expansion(
            session_id,
            {
                "file": "other/module.py",
                "acceptance_id": "A1",
                "authorization_reference": reference,
            },
            session_root=session_root,
        )
        repeated_expansion = authorize_expansion(
            session_id,
            {
                "file": "other/module.py",
                "acceptance_id": "A1",
                "authorization_reference": reference,
            },
            session_root=session_root,
        )
        conflicting_expansion = authorize_expansion(
            session_id,
            {
                "file": "other/module.py",
                "acceptance_id": "A1",
                "authorization_reference": "user-turn:conflict",
            },
            session_root=session_root,
        )
        unknown_acceptance = authorize_expansion(
            session_id,
            {
                "file": "other/unknown.py",
                "acceptance_id": "unknown",
                "authorization_reference": "user-turn:unknown",
            },
            session_root=session_root,
        )
        no_touch_expansion = authorize_expansion(
            session_id,
            {
                "file": "vendor/generated.py",
                "acceptance_id": "A1",
                "authorization_reference": "user-turn:no-touch",
            },
            session_root=session_root,
        )
        mapping = {
            "file": "other/module.py",
            "acceptance_id": "A1",
            "reason": "required_support",
            "authorization_source": "authorized_scope_expansion",
            "causal_evidence": {
                "type": "authorized_scope_expansion",
                "reference": reference,
            },
        }
        mismatched_mapping = deepcopy(mapping)
        mismatched_mapping["causal_evidence"]["reference"] = "wrong-reference"
        mismatched_authorization = authorize_path(
            session_id,
            mismatched_mapping,
            session_root=session_root,
        )
        expanded_file = repository / "other" / "module.py"
        expanded_file.parent.mkdir(parents=True)
        expanded_file.write_text(
            "changed_before_path_authorization = True\n",
            encoding="utf-8",
        )
        postwrite_path_authorization = authorize_path(
            session_id,
            mapping,
            session_root=session_root,
        )
        expanded_file.unlink()
        authorization_capture_calls = 0
        authorization_git_calls = 0
        original_run_git = git_scope._run_git

        def counted_authorization_capture(*args, **kwargs):
            nonlocal authorization_capture_calls
            authorization_capture_calls += 1
            return original_capture(*args, **kwargs)

        def counted_authorization_git(*args, **kwargs):
            nonlocal authorization_git_calls
            authorization_git_calls += 1
            return original_run_git(*args, **kwargs)

        git_scope.capture_git_snapshot = counted_authorization_capture
        git_scope._run_git = counted_authorization_git
        try:
            path_authorization = authorize_path(
                session_id,
                mapping,
                session_root=session_root,
            )
        finally:
            git_scope.capture_git_snapshot = original_capture
            git_scope._run_git = original_run_git
        if expansion["status"] != "in_scope":
            problems.append("existing session must accept explicit expansion")
        if (
            repeated_expansion["status"] != "in_scope"
            or repeated_expansion.get("reason")
            != "scope_expansion_already_authorized"
        ):
            problems.append("identical repeated expansion must be idempotent")
        if (
            conflicting_expansion["status"] != "blocked"
            or conflicting_expansion.get("reason")
            != "conflicting_scope_expansion_authorization"
        ):
            problems.append("conflicting repeated expansion must be blocked")
        if (
            unknown_acceptance["status"] != "blocked"
            or unknown_acceptance.get("reason") != "unknown_acceptance_id"
        ):
            problems.append("expansion must bind a known Acceptance")
        if (
            no_touch_expansion["status"] != "blocked"
            or no_touch_expansion.get("reason") != "no_touch"
        ):
            problems.append("authorize-expansion must not bypass no_touch")
        if mismatched_authorization["status"] != "scope_expansion_required":
            problems.append("path authorization must match the Session reference")
        if (
            postwrite_path_authorization["status"] != "blocked"
            or postwrite_path_authorization.get("reason")
            != "path_already_changed_before_authorization"
        ):
            problems.append(
                "updated expanded path accepted post-write path authorization"
            )
        if path_authorization["status"] != "in_scope":
            problems.append("expanded path must pass prewrite path authorization")
        if authorization_capture_calls != 0 or authorization_git_calls > 3:
            problems.append(
                "expanded path authorization must use a bounded exact-target "
                "snapshot; got "
                f"{authorization_capture_calls} full captures and "
                f"{authorization_git_calls} Git calls"
            )
        serialized_session = git_scope.load_scope_session(
            session_id, session_root
        )
        serialized_expansion = serialized_session.get(
            "scope_expansion_authorizations", {}
        ).get("other/module.py")
        serialized_path = serialized_session.get(
            "path_authorizations", {}
        ).get("other/module.py")
        if (
            not isinstance(serialized_expansion, dict)
            or serialized_expansion.get("authorization_reference") != reference
            or not isinstance(serialized_path, dict)
            or serialized_path.get("authorization_source")
            != "authorized_scope_expansion"
            or len(
                str(serialized_session.get("session_integrity_sha256") or "")
            )
            != 64
        ):
            problems.append(
                "Session serialization lost expansion/path authorization evidence"
            )
        expanded_file.write_text("value = 1\n", encoding="utf-8")
        audit = audit_diff(
            session_id,
            claimed_changed_files=["other/module.py"],
            change_scope_map=[mapping],
            phase="final",
            session_root=session_root,
        )
        if audit["status"] != "in_scope":
            problems.append("session-authorized expansion must pass final audit")
        if audit.get("case_sensitive") is not session_case_sensitive:
            problems.append("audit must expose the trusted repository case semantics")

        late_created = create_session(
            repository, contract, session_root=session_root
        )
        late_session_id = str(late_created["scope_session_id"])
        late_file = repository / "late.py"
        late_file.write_text("too_late = True\n", encoding="utf-8")
        late_capture_calls = 0
        late_git_calls = 0

        def counted_late_capture(*args, **kwargs):
            nonlocal late_capture_calls
            late_capture_calls += 1
            return original_capture(*args, **kwargs)

        def counted_late_git(*args, **kwargs):
            nonlocal late_git_calls
            late_git_calls += 1
            return original_run_git(*args, **kwargs)

        git_scope.capture_git_snapshot = counted_late_capture
        git_scope._run_git = counted_late_git
        try:
            late = authorize_expansion(
                late_session_id,
                {
                    "file": "late.py",
                    "acceptance_id": "A1",
                    "authorization_reference": "user-turn:too-late",
                },
                session_root=session_root,
            )
        finally:
            git_scope.capture_git_snapshot = original_capture
            git_scope._run_git = original_run_git
        if (
            late["status"] != "blocked"
            or late.get("reason")
            != "path_already_changed_before_scope_expansion_authorization"
        ):
            problems.append("authorize-expansion must reject post-write authorization")
        if late_capture_calls != 0 or late_git_calls > 3:
            problems.append(
                "late expansion check must use a bounded exact-target snapshot; "
                f"got {late_capture_calls} full captures and "
                f"{late_git_calls} Git calls"
            )
        late_tracked_file.write_text("staged = True\n", encoding="utf-8")
        subprocess.run(
            ["git", "add", "--", "late-tracked.py"],
            cwd=repository,
            check=True,
        )
        late_tracked_file.write_text("baseline = True\n", encoding="utf-8")
        staged_only_late = authorize_expansion(
            late_session_id,
            {
                "file": "late-tracked.py",
                "acceptance_id": "A1",
                "authorization_reference": "user-turn:staged-only-too-late",
            },
            session_root=session_root,
        )
        if (
            staged_only_late.get("status") != "blocked"
            or staged_only_late.get("reason")
            != "path_already_changed_before_scope_expansion_authorization"
        ):
            problems.append(
                "exact-target authorization must detect index-only changes "
                "when the worktree matches HEAD"
            )
        subprocess.run(
            ["git", "reset", "--hard", "-q", "HEAD"],
            cwd=repository,
            check=True,
        )
        audit_diff(
            late_session_id,
            claimed_changed_files=["late.py"],
            change_scope_map=[],
            phase="final",
            session_root=session_root,
        )

        close_created = create_session(
            repository, contract, session_root=session_root
        )
        close_session_id = str(close_created["scope_session_id"])
        original_close = git_scope.close_scope_session

        def fail_concurrent_close(session, root=None) -> None:
            raise git_scope.GitScopeError("scope session concurrent close detected")

        git_scope.close_scope_session = fail_concurrent_close
        try:
            close_result = audit_diff(
                close_session_id,
                claimed_changed_files=[],
                change_scope_map=[],
                phase="final",
                session_root=session_root,
            )
        finally:
            git_scope.close_scope_session = original_close
        if (
            close_result["status"] != "blocked"
            or close_result.get("reason") != "scope_session_concurrent_close"
        ):
            problems.append("concurrent Session close must fail closed")
        original_close(
            git_scope.load_scope_session(close_session_id, session_root),
            session_root,
        )

        legacy_created = create_session(
            repository, contract, session_root=session_root
        )
        legacy_session_id = str(legacy_created["scope_session_id"])
        legacy_session = git_scope.load_scope_session(
            legacy_session_id, session_root
        )
        legacy_session["scope_baseline"].pop("ignored_files", None)
        git_scope.update_scope_session(legacy_session, session_root)
        legacy_expansion = authorize_expansion(
            legacy_session_id,
            {
                "file": "legacy-expanded.py",
                "acceptance_id": "A1",
                "authorization_reference": "user-turn:legacy",
            },
            session_root=session_root,
        )
        legacy_path = authorize_path(
            legacy_session_id,
            {
                "file": "src/login/button.py",
                "acceptance_id": "A1",
                "reason": "requested_change",
                "authorization_source": "initial_scope_lock",
            },
            session_root=session_root,
        )
        legacy_result = audit_diff(
            legacy_session_id,
            claimed_changed_files=[],
            change_scope_map=[],
            phase="final",
            session_root=session_root,
        )
        if (
            legacy_expansion["status"] != "blocked"
            or legacy_expansion.get("reason")
            != "ignored_baseline_unavailable"
            or legacy_path["status"] != "blocked"
            or legacy_path.get("reason") != "ignored_baseline_unavailable"
        ):
            problems.append("legacy ignored coverage must block write authorization")
        if (
            legacy_result["status"] != "blocked"
            or legacy_result.get("reason") != "ignored_baseline_unavailable"
        ):
            problems.append("legacy ignored coverage must fail closed")

        dirty_repository = temp_root / "dirty-repository"
        dirty_repository.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=dirty_repository, check=True)
        subprocess.run(
            ["git", "config", "user.email", "scope@example.invalid"],
            cwd=dirty_repository,
            check=True,
        )
        subprocess.run(
            ["git", "config", "user.name", "Scope Selftest"],
            cwd=dirty_repository,
            check=True,
        )
        dirty_file = dirty_repository / "src" / "dirty.py"
        dirty_file.parent.mkdir(parents=True)
        dirty_file.write_text("value = 'baseline'\n", encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=dirty_repository, check=True)
        subprocess.run(
            ["git", "commit", "-qm", "baseline"],
            cwd=dirty_repository,
            check=True,
        )
        dirty_file.write_text("value = 'user'\n", encoding="utf-8")
        dirty_contract = deepcopy(contract)
        dirty_contract["expected_write_paths"] = [
            "src/dirty.py",
            "src/checkpoint.py",
        ]
        dirty_contract["change_budget"]["expected_files"] = list(
            dirty_contract["expected_write_paths"]
        )
        dirty_contract["authorized_dirty_files"] = ["src/dirty.py"]
        dirty_contract["authorized_dirty_file_reason"] = {
            "src/dirty.py": "explicit user target"
        }
        dirty_created = create_session(
            dirty_repository,
            dirty_contract,
            session_root=session_root,
        )
        dirty_file.write_text("value = 'accepted current'\n", encoding="utf-8")
        dirty_request = {
            "file": "src/dirty.py",
            "acceptance_id": "A1",
            "authorization_reference": "user-turn:confirmed-current-content",
            "decision": "accept_current_content_as_authoritative",
        }
        wrong_decision = authorize_dirty_waiver(
            dirty_created["scope_session_id"],
            {**dirty_request, "decision": "accept"},
            session_root=session_root,
        )
        waiver = authorize_dirty_waiver(
            dirty_created["scope_session_id"],
            dirty_request,
            session_root=session_root,
        )
        repeated_waiver = authorize_dirty_waiver(
            dirty_created["scope_session_id"],
            dirty_request,
            session_root=session_root,
        )
        dirty_map = {
            "file": "src/dirty.py",
            "acceptance_id": "A1",
            "reason": "requested_change",
            "authorization_source": "explicit_user_scope",
        }
        waived_audit = audit_diff(
            dirty_created["scope_session_id"],
            claimed_changed_files=["src/dirty.py"],
            change_scope_map=[dirty_map],
            session_root=session_root,
        )
        if (
            wrong_decision.get("reason")
            != "invalid_dirty_patch_waiver_decision"
            or waiver.get("status") != "in_scope"
            or repeated_waiver.get("reason")
            != "dirty_patch_waiver_already_authorized"
            or waived_audit.get("status") != "in_scope"
            or waived_audit.get("waived_dirty_files") != ["src/dirty.py"]
            or (
                waived_audit.get("file_results", [{}])[0].get("reason")
                != "dirty_patch_waived_by_user"
            )
            or len(
                waived_audit.get("scope_audit_dirty_patch_waivers") or []
            )
            != 1
        ):
            problems.append(
                "explicit dirty content waiver did not bind decision and receipt"
            )
        checkpoint_file = dirty_repository / "src" / "checkpoint.py"
        checkpoint_file.write_text("revision = 1\n", encoding="utf-8")
        checkpoint_map = {
            "file": "src/checkpoint.py",
            "acceptance_id": "A1",
            "reason": "requested_change",
            "authorization_source": "initial_scope_lock",
        }
        unmapped_checkpoint_audit = audit_diff(
            dirty_created["scope_session_id"],
            claimed_changed_files=["src/checkpoint.py", "src/dirty.py"],
            change_scope_map=[dirty_map],
            session_root=session_root,
        )
        checkpoint_audit = audit_diff(
            dirty_created["scope_session_id"],
            claimed_changed_files=["src/checkpoint.py", "src/dirty.py"],
            change_scope_map=[checkpoint_map, dirty_map],
            session_root=session_root,
        )
        replay_after_checkpoint = authorize_dirty_waiver(
            dirty_created["scope_session_id"],
            dirty_request,
            session_root=session_root,
        )
        if (
            unmapped_checkpoint_audit.get("status") != "out_of_scope"
            or checkpoint_audit.get("status") != "in_scope"
            or checkpoint_audit.get("waived_dirty_files") != ["src/dirty.py"]
            or replay_after_checkpoint.get("reason")
            != "dirty_patch_waiver_already_authorized"
            or replay_after_checkpoint.get("task_diff_sha256")
            != waiver.get("task_diff_sha256")
        ):
            problems.append(
                "unrelated mapped checkpoint changes must not invalidate a "
                "file-bound waiver or escape their own mapping"
            )
        dirty_file.write_text("value = 'changed again'\n", encoding="utf-8")
        stale_audit = audit_diff(
            dirty_created["scope_session_id"],
            claimed_changed_files=["src/checkpoint.py", "src/dirty.py"],
            change_scope_map=[checkpoint_map, dirty_map],
            session_root=session_root,
        )
        stale_replay = authorize_dirty_waiver(
            dirty_created["scope_session_id"],
            dirty_request,
            session_root=session_root,
        )
        if (
            stale_audit.get("status") != "needs_user_decision"
            or stale_audit.get("waived_dirty_files") != []
            or stale_replay.get("reason") != "dirty_patch_waiver_stale"
        ):
            problems.append(
                "dirty content changes must invalidate an earlier waiver receipt"
            )

    if problems:
        print("Wizard Scope Lock internal selftest: FAIL")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("Wizard Scope Lock internal selftest: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
