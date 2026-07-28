#!/usr/bin/env python3
"""Executable contract tests for the Direct Execution Decision Gate."""

from __future__ import annotations

from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

import task_bound_gate
from task_bound_gate import TaskBoundDecisionError, state_lock
from decision_gate import (
    close_decision_session,
    create_task_identity,
    evaluate_decision,
    get_interaction_state,
    resolve_decision,
    validate_resolution_receipt,
)


HERE = Path(__file__).resolve().parent
REQUEST_SCHEMA = HERE / "decision-request.schema.json"
SESSION_SCHEMA = HERE / "decision-session.schema.json"
REQUIRED_REQUEST_FIELDS = {
    "decision_id",
    "category",
    "question",
    "blocking_reason",
    "facts_checked",
    "alternatives",
    "recommended_option",
    "dominant_safe_option",
    "impact_on",
    "interaction_index",
    "dedupe_key",
    "status",
    "evidence_insufficiency",
    "model_cannot_decide_reason",
    "answer_impact",
    "recommended_option_not_automatic_reason",
}
REQUIRED_CATEGORIES = {
    "business_outcome",
    "goal_clarification",
    "acceptance_conflict",
    "scope_boundary",
    "workspace_conflict",
    "external_or_irreversible_risk",
    "authorization",
    "publish_target",
}


def request(
    *,
    decision_id: str,
    category: str = "business_outcome",
    interaction_index: int = 1,
    dedupe_key: str | None = None,
) -> dict:
    return {
        "decision_id": decision_id,
        "category": category,
        "question": f"question for {decision_id}",
        "blocking_reason": "the answer changes the user-visible result",
        "facts_checked": ["README.md", "relevant implementation and tests"],
        "alternatives": ["option-a", "option-b"],
        "recommended_option": "option-a",
        "dominant_safe_option": False,
        "impact_on": ["acceptance", "scope"],
        "interaction_index": interaction_index,
        "dedupe_key": dedupe_key or f"decision:{decision_id}",
        "status": "pending",
        "evidence_insufficiency": "repository facts do not determine user intent",
        "model_cannot_decide_reason": "the choice belongs to the user",
        "answer_impact": "the answer changes acceptance and write scope",
        "recommended_option_not_automatic_reason": (
            "the recommendation has a user-visible tradeoff"
        ),
    }


def expect(
    problems: list[str],
    condition: bool,
    message: str,
) -> None:
    if not condition:
        problems.append(message)


def schema_tests(problems: list[str]) -> None:
    for path in (REQUEST_SCHEMA, SESSION_SCHEMA):
        expect(problems, path.is_file(), f"missing schema: {path.name}")
    if not REQUEST_SCHEMA.is_file() or not SESSION_SCHEMA.is_file():
        return
    request_schema = json.loads(REQUEST_SCHEMA.read_text(encoding="utf-8"))
    session_schema = json.loads(SESSION_SCHEMA.read_text(encoding="utf-8"))
    expect(
        problems,
        REQUIRED_REQUEST_FIELDS <= set(request_schema.get("required") or []),
        "Decision Request schema lost required minimum fields",
    )
    category = (
        request_schema.get("properties", {})
        .get("category", {})
        .get("enum", [])
    )
    expect(
        problems,
        REQUIRED_CATEGORIES <= set(category),
        "Decision Request schema lost one of the eight canonical categories",
    )
    expect(
        problems,
        "max_iterations" not in request_schema.get("properties", {}),
        "workflow max_iterations leaked into Decision Request schema",
    )
    persisted_properties = session_schema.get("properties", {})
    expect(
        problems,
        "question" not in persisted_properties
        and "blocking_reason" not in persisted_properties
        and "alternatives" not in persisted_properties,
        "Decision Session schema permits sensitive request originals",
    )


def main() -> int:
    problems: list[str] = []
    schema_tests(problems)

    with tempfile.TemporaryDirectory(prefix="decision-gate-selftest-") as raw:
        temp_root = Path(raw)
        repository = temp_root / "repository"
        repository.mkdir()
        subprocess.run(
            ["git", "init", "-q", str(repository)],
            check=True,
            capture_output=True,
        )

        auto_root = temp_root / "auto-sessions"
        ordinary_bugfix = request(
            decision_id="ordinary-bugfix",
            category="technical_choice",
            interaction_index=0,
        )
        ordinary_bugfix["dominant_safe_option"] = True
        ordinary_bugfix["impact_on"] = ["implementation"]
        ordinary_result = evaluate_decision(
            ordinary_bugfix,
            session_root=auto_root,
            repository_root=repository,
        )
        expect(
            problems,
            ordinary_result.get("status") == "auto_resolved"
            and ordinary_result.get("interaction_count") == 0,
            "ordinary Bugfix must require zero user interactions",
        )
        expect(
            problems,
            not auto_root.exists(),
            "an auto-resolved decision must not create a Decision Session",
        )

        forbidden_prompt_root = temp_root / "forbidden-prompt-sessions"
        forbidden_branch = request(
            decision_id="forbidden-branch-question",
            category="authorization",
        )
        forbidden_branch["question"] = "是否创建新分支来继续？"
        forbidden_branch["alternatives"] = ["创建新分支", "留在当前分支"]
        forbidden_branch["recommended_option"] = "创建新分支"
        forbidden_branch_result = evaluate_decision(
            forbidden_branch,
            session_root=forbidden_prompt_root,
            repository_root=repository,
        )
        expect(
            problems,
            forbidden_branch_result.get("status") == "blocked"
            and forbidden_branch_result.get("reason")
            == "invalid_decision_request"
            and not forbidden_prompt_root.exists(),
            "Decision Gate must reject branch-creation questions before "
            "creating a Session",
        )

        forbidden_branch_hint = request(
            decision_id="forbidden-branch-hint",
            category="authorization",
        )
        forbidden_branch_hint["alternatives"] = [
            "留在当前分支",
            "建议新建 feature 分支",
        ]
        forbidden_branch_hint["recommended_option"] = "留在当前分支"
        forbidden_branch_hint_result = evaluate_decision(
            forbidden_branch_hint,
            session_root=forbidden_prompt_root,
            repository_root=repository,
        )
        expect(
            problems,
            forbidden_branch_hint_result.get("status") == "blocked"
            and forbidden_branch_hint_result.get("reason")
            == "invalid_decision_request"
            and not forbidden_prompt_root.exists(),
            "Decision Gate must reject indirect branch-creation suggestions",
        )

        forbidden_pr = request(
            decision_id="forbidden-pr-question",
            category="publish_target",
        )
        forbidden_pr["question"] = "是否创建 PR？"
        forbidden_pr["alternatives"] = ["创建 PR", "不发布"]
        forbidden_pr["recommended_option"] = "不发布"
        forbidden_pr_result = evaluate_decision(
            forbidden_pr,
            session_root=forbidden_prompt_root,
            repository_root=repository,
        )
        expect(
            problems,
            forbidden_pr_result.get("status") == "blocked"
            and forbidden_pr_result.get("reason")
            == "invalid_decision_request"
            and not forbidden_prompt_root.exists(),
            "Decision Gate must reject PR-creation questions",
        )

        auto_without_repository_root = repository / "auto-without-repository"
        auto_without_repository_result = evaluate_decision(
            ordinary_bugfix,
            session_root=auto_without_repository_root,
        )
        expect(
            problems,
            auto_without_repository_result.get("status") == "auto_resolved"
            and not auto_without_repository_root.exists(),
            "pure auto-resolution without Session access should not require "
            "repository_root",
        )

        technical = request(
            decision_id="two-technical-options",
            category="technical_choice",
            interaction_index=0,
        )
        technical["blocking_reason"] = "two technically valid implementations"
        technical_result = evaluate_decision(
            technical,
            session_root=auto_root,
            repository_root=repository,
        )
        expect(
            problems,
            technical_result.get("status") == "auto_resolved",
            "two reasonable technical choices must be decided automatically",
        )

        repository_answer = request(
            decision_id="repository-answer",
            category="goal_clarification",
            interaction_index=0,
        )
        repository_answer["answer_available_in_repository"] = True
        repository_result = evaluate_decision(
            repository_answer,
            session_root=auto_root,
            repository_root=repository,
        )
        expect(
            problems,
            repository_result.get("status") == "auto_resolved",
            "a repository-answerable question must not reach the user",
        )

        dominant = request(
            decision_id="dominant-safe-option",
            category="business_outcome",
            interaction_index=0,
        )
        dominant["dominant_safe_option"] = True
        dominant_result = evaluate_decision(
            dominant,
            session_root=auto_root,
            repository_root=repository,
        )
        expect(
            problems,
            dominant_result.get("status") == "auto_resolved",
            "dominant_safe_option=true must force automatic resolution",
        )

        incomplete_fields = {
            "facts_checked": [],
            "blocking_reason": "",
            "evidence_insufficiency": "",
            "model_cannot_decide_reason": "",
            "answer_impact": "",
            "recommended_option_not_automatic_reason": "",
            "impact_on": [],
        }
        for field, empty_value in incomplete_fields.items():
            incomplete = request(
                decision_id=f"missing-{field}",
                category="business_outcome",
            )
            incomplete[field] = empty_value
            incomplete_result = evaluate_decision(
                incomplete,
                session_root=auto_root,
                repository_root=repository,
            )
            expect(
                problems,
                incomplete_result.get("status") == "blocked"
                and incomplete_result.get("reason")
                == "decision_evidence_incomplete",
                f"missing {field} must refuse the question",
            )

        invalid_mix = request(
            decision_id="workflow-budget-mix",
            category="business_outcome",
        )
        invalid_mix["max_iterations"] = 10
        mixed_result = evaluate_decision(
            invalid_mix,
            session_root=auto_root,
            repository_root=repository,
        )
        expect(
            problems,
            mixed_result.get("status") == "blocked"
            and mixed_result.get("reason") == "invalid_decision_request"
            and "max_iterations" not in mixed_result,
            "Decision Gate must reject workflow max_iterations mixing",
        )

        inside_repository = repository / "decision-sessions"
        path_task_identity = create_task_identity(
            repository_root=repository,
            expires_in_seconds=3600,
        )
        missing_repository_root = evaluate_decision(
            request(decision_id="missing-repository-root"),
            task_interaction_id=path_task_identity[
                "task_interaction_id"
            ],
            session_root=inside_repository,
        )
        expect(
            problems,
            missing_repository_root.get("status") == "blocked"
            and missing_repository_root.get("reason")
            == "trusted_task_interaction_identity_required"
            and not inside_repository.exists(),
            "a question must not create a Session without repository_root",
        )
        inside_result = evaluate_decision(
            request(decision_id="inside-repository-session"),
            task_interaction_id=path_task_identity[
                "task_interaction_id"
            ],
            session_root=inside_repository,
            repository_root=repository,
        )
        expect(
            problems,
            inside_result.get("status") == "blocked"
            and inside_result.get("reason")
            == "decision_session_root_inside_repository"
            and not inside_repository.exists(),
            "Direct Decision Session must not write inside the project",
        )
        repository_subdirectory = repository / "src"
        repository_subdirectory.mkdir()
        canonical_inside_result = evaluate_decision(
            request(decision_id="canonical-inside-repository-session"),
            task_interaction_id=path_task_identity[
                "task_interaction_id"
            ],
            session_root=inside_repository,
            repository_root=repository_subdirectory,
        )
        expect(
            problems,
            canonical_inside_result.get("status") == "blocked"
            and canonical_inside_result.get("reason")
            == "decision_session_root_inside_repository"
            and not inside_repository.exists(),
            "a repository subdirectory did not canonicalize to Git top-level",
        )

        sessions = temp_root / "outside-sessions"
        task_identity = create_task_identity(
            repository_root=repository,
            expires_in_seconds=3600,
        )
        task_interaction_id = task_identity.get("task_interaction_id")
        expect(
            problems,
            task_identity.get("status") == "active"
            and isinstance(task_interaction_id, str)
            and len(task_interaction_id) == 32
            and len(str(task_identity.get("wizard_invocation_id") or "")) == 32
            and len(
                str(task_identity.get("repository_identity_sha256") or "")
            )
            == 64
            and task_identity.get("created_by") == "wizard-host-wrapper",
            "Wizard wrapper did not mint a trusted task interaction identity",
        )
        secret = "token=super-sensitive-plaintext"
        business = request(
            decision_id="business-choice",
            category="business_outcome",
            interaction_index=1,
        )
        business["question"] = f"Choose outcome while considering {secret}"
        business["blocking_reason"] = f"business impact contains {secret}"
        business["alternatives"] = [f"keep-{secret}", "replace"]
        business["recommended_option"] = business["alternatives"][0]
        business_result = evaluate_decision(
            business,
            task_interaction_id=task_interaction_id,
            session_root=sessions,
            repository_root=repository,
        )
        session_id = business_result.get("decision_session_id")
        expect(
            problems,
            business_result.get("status") == "needs_user_decision"
            and business_result.get("interaction_count") == 1
            and isinstance(session_id, str),
            "different business outcomes must be allowed to ask the user",
        )
        session_path = sessions / f"{session_id}.json"
        persisted = session_path.read_text(encoding="utf-8") if session_path.is_file() else ""
        expect(
            problems,
            bool(persisted)
            and secret not in persisted
            and business["question"] not in persisted
            and business["blocking_reason"] not in persisted,
            "sensitive Decision Request originals entered the Session",
        )

        duplicate = deepcopy(business)
        duplicate["question"] = "same decision, differently worded"
        duplicate_result = evaluate_decision(
            duplicate,
            decision_session_id=session_id,
            task_interaction_id=task_interaction_id,
            session_root=sessions,
            repository_root=repository,
        )
        expect(
            problems,
            duplicate_result.get("status") == "needs_user_decision"
            and duplicate_result.get("deduped") is True
            and duplicate_result.get("interaction_count") == 1,
            "the same dedupe_key must not increment interaction count",
        )

        missing_root_reuse = deepcopy(business)
        missing_root_reuse["dominant_safe_option"] = True
        missing_root_reuse_result = evaluate_decision(
            missing_root_reuse,
            decision_session_id=session_id,
            task_interaction_id=task_interaction_id,
            session_root=sessions,
        )
        expect(
            problems,
            missing_root_reuse_result.get("status") == "blocked"
            and missing_root_reuse_result.get("reason")
            == "trusted_task_interaction_identity_required",
            "existing Decision Session access must require repository_root",
        )

        resolution_secret = f"use option-b because {secret}"
        persisted_before_missing_root_resolve = session_path.read_text(
            encoding="utf-8"
        )
        missing_root_resolve = resolve_decision(
            session_id,
            business["dedupe_key"],
            resolution_secret,
            task_interaction_id=task_interaction_id,
            session_root=sessions,
        )
        expect(
            problems,
            missing_root_resolve.get("status") == "blocked"
            and missing_root_resolve.get("reason")
            == "trusted_task_interaction_identity_required"
            and session_path.read_text(encoding="utf-8")
            == persisted_before_missing_root_resolve,
            "resolve must not read or write a Session without repository_root",
        )
        resolved = resolve_decision(
            session_id,
            business["dedupe_key"],
            resolution_secret,
            task_interaction_id=task_interaction_id,
            session_root=sessions,
            repository_root=repository,
        )
        resolved_persisted = session_path.read_text(encoding="utf-8")
        expect(
            problems,
            resolved.get("status") == "resolved"
            and resolved.get("interaction_count") == 1
            and validate_resolution_receipt(
                resolved.get("resolution_receipt"),
                repository_root=repository,
                task_interaction_id=task_interaction_id,
            ).get("status")
            == "valid"
            and resolution_secret not in resolved_persisted,
            "resolved decision must emit a task/repository-bound receipt without "
            "sensitive raw text",
        )
        reuse_resolved = deepcopy(business)
        reuse_resolved["question"] = "rephrased resolved question"
        reuse_resolved_result = evaluate_decision(
            reuse_resolved,
            decision_session_id=session_id,
            task_interaction_id=task_interaction_id,
            session_root=sessions,
            repository_root=repository,
        )
        expect(
            problems,
            reuse_resolved_result.get("status") == "auto_resolved"
            and reuse_resolved_result.get("reason") == "reuse_resolved"
            and reuse_resolved_result.get("interaction_count") == 1,
            "a resolved dedupe_key must not be rephrased and asked again",
        )
        inside_repository.mkdir()
        shutil.copy2(
            session_path,
            inside_repository / session_path.name,
        )
        inside_auto_request = deepcopy(reuse_resolved)
        inside_auto_request["dominant_safe_option"] = True
        inside_reuse = evaluate_decision(
            inside_auto_request,
            decision_session_id=session_id,
            task_interaction_id=task_interaction_id,
            session_root=inside_repository,
            repository_root=repository,
        )
        expect(
            problems,
            inside_reuse.get("status") == "blocked"
            and inside_reuse.get("reason")
            == "decision_session_root_inside_repository",
            "auto/reuse must not read a Decision Session inside the project",
        )

        ask_categories = [
            "scope_boundary",
            "external_or_irreversible_risk",
            "goal_clarification",
            "acceptance_conflict",
            "workspace_conflict",
            "authorization",
            "publish_target",
            "business_outcome",
            "scope_boundary",
        ]
        latest_result = business_result
        for index, category in enumerate(ask_categories, start=2):
            latest_result = evaluate_decision(
                request(
                    decision_id=f"question-{index}",
                    category=category,
                    interaction_index=index,
                ),
                decision_session_id=session_id,
                task_interaction_id=task_interaction_id,
                session_root=sessions,
                repository_root=repository,
            )
            expect(
                problems,
                latest_result.get("status") == "needs_user_decision"
                and latest_result.get("interaction_count") == index,
                f"Decision interaction {index} should be allowed",
            )
        expect(
            problems,
            latest_result.get("interaction_count") == 10,
            "the first ten unique questions must be allowed",
        )

        eleventh = evaluate_decision(
            request(
                decision_id="question-11",
                category="external_or_irreversible_risk",
                interaction_index=11,
            ),
            task_interaction_id=task_interaction_id,
            session_root=temp_root / "changed-session-root",
            repository_root=repository,
        )
        expect(
            problems,
            eleventh.get("status") == "blocked"
            and eleventh.get("reason") == "user_interaction_limit_reached"
            and eleventh.get("interaction_count") == 10,
            "the eleventh unique question must return user_interaction_limit_reached",
        )

        authorized = request(
            decision_id="already-authorized",
            category="external_or_irreversible_risk",
            interaction_index=10,
        )
        authorized["user_authorized"] = True
        authorized_result = evaluate_decision(
            authorized,
            task_interaction_id=task_interaction_id,
            session_root=temp_root / "another-session-root",
            repository_root=repository,
        )
        expect(
            problems,
            authorized_result.get("status") == "auto_resolved"
            and authorized_result.get("interaction_count") == 10,
            "explicit user authorization must not cause repeat confirmation",
        )

        final_session = session_path.read_text(encoding="utf-8")
        expect(
            problems,
            "max_iterations" not in final_session,
            "workflow max_iterations leaked into Decision Session",
        )

        trusted_state = get_interaction_state(
            repository_root=repository,
            task_interaction_id=task_interaction_id,
        )
        expect(
            problems,
            trusted_state.get("status") == "active"
            and trusted_state.get("interaction_count") == 10
            and trusted_state.get("remaining_user_interactions") == 0
            and trusted_state.get("count_source") == "decision_session",
            "trusted interaction state did not recover the active Session count",
        )

        forged_identity = evaluate_decision(
            request(decision_id="forged-task"),
            task_interaction_id="f" * 32,
            session_root=temp_root / "forged-session-root",
            repository_root=repository,
        )
        expect(
            problems,
            forged_identity.get("status") == "blocked"
            and forged_identity.get("reason")
            == "trusted_task_interaction_identity_required",
            "an arbitrary caller string impersonated a trusted task identity",
        )

        second_task = create_task_identity(
            repository_root=repository,
            expires_in_seconds=3600,
        )
        second_task_result = evaluate_decision(
            request(decision_id="second-task-question"),
            task_interaction_id=second_task["task_interaction_id"],
            session_root=temp_root / "second-task-sessions",
            repository_root=repository,
        )
        expect(
            problems,
            second_task_result.get("status") == "needs_user_decision"
            and second_task_result.get("interaction_count") == 1,
            "different tasks in the same repository did not receive independent budgets",
        )

        other_repository = temp_root / "other-repository"
        other_repository.mkdir()
        subprocess.run(
            ["git", "init", "-q", str(other_repository)],
            check=True,
            capture_output=True,
        )
        cross_repository = evaluate_decision(
            request(decision_id="cross-repository-task"),
            task_interaction_id=task_interaction_id,
            session_root=temp_root / "cross-repository-sessions",
            repository_root=other_repository,
        )
        expect(
            problems,
            cross_repository.get("status") == "blocked"
            and cross_repository.get("reason")
            == "trusted_task_interaction_identity_required",
            "a trusted task identity was reused by another repository",
        )
        cross_receipt = validate_resolution_receipt(
            resolved.get("resolution_receipt"),
            repository_root=other_repository,
            task_interaction_id=task_interaction_id,
        )
        expect(
            problems,
            cross_receipt.get("status") == "blocked",
            "a resolved decision receipt was reused by another repository",
        )
        other_task_receipt = validate_resolution_receipt(
            resolved.get("resolution_receipt"),
            repository_root=repository,
            task_interaction_id=second_task["task_interaction_id"],
        )
        expect(
            problems,
            other_task_receipt.get("status") == "blocked",
            "a resolved decision receipt was reused by another task",
        )

        closed = close_decision_session(
            repository_root=repository,
            task_interaction_id=second_task["task_interaction_id"],
            lifecycle_status="closed",
        )
        after_close = evaluate_decision(
            request(
                decision_id="question-after-close",
                interaction_index=2,
            ),
            task_interaction_id=second_task["task_interaction_id"],
            repository_root=repository,
        )
        expect(
            problems,
            closed.get("status") == "closed"
            and after_close.get("status") == "blocked"
            and after_close.get("reason") == "decision_task_closed",
            "closed Decision Session accepted a new question",
        )

        expired_task = create_task_identity(
            repository_root=repository,
            expires_in_seconds=0.01,
        )
        time.sleep(0.02)
        after_expiry = evaluate_decision(
            request(decision_id="question-after-expiry"),
            task_interaction_id=expired_task["task_interaction_id"],
            repository_root=repository,
        )
        expect(
            problems,
            after_expiry.get("status") == "blocked"
            and after_expiry.get("reason") == "decision_task_expired",
            "expired Decision task accepted a new question",
        )

        previous_timeout = task_bound_gate.LOCK_TIMEOUT_SECONDS
        task_bound_gate.LOCK_TIMEOUT_SECONDS = 0.03
        try:
            stale_target = temp_root / "stale-lock-target.json"
            stale_lock = stale_target.with_suffix(".json.lock")
            stale_lock.write_text(
                json.dumps(
                    {
                        "owner_id": "stale-owner",
                        "pid": 2_147_483_647,
                        "created_at_epoch": time.time() - 60,
                        "expires_at_epoch": time.time() - 30,
                    }
                ),
                encoding="utf-8",
            )
            with state_lock(stale_target):
                expect(
                    problems,
                    stale_lock.is_file(),
                    "recovered stale lock was not atomically reacquired",
                )
            expect(
                problems,
                not stale_lock.exists(),
                "recovered stale lock was not released",
            )

            live_target = temp_root / "live-lock-target.json"
            live_lock = live_target.with_suffix(".json.lock")
            live_payload = {
                "owner_id": "live-owner",
                "pid": os.getpid(),
                "created_at_epoch": time.time(),
                "expires_at_epoch": time.time() + 60,
            }
            live_lock.write_text(
                json.dumps(live_payload),
                encoding="utf-8",
            )
            live_blocked = False
            try:
                with state_lock(live_target):
                    pass
            except TaskBoundDecisionError:
                live_blocked = True
            expect(
                problems,
                live_blocked
                and live_lock.is_file()
                and json.loads(live_lock.read_text(encoding="utf-8"))
                == live_payload,
                "a live process lock was deleted or stolen after timeout",
            )
            live_lock.unlink()
        finally:
            task_bound_gate.LOCK_TIMEOUT_SECONDS = previous_timeout

    if problems:
        print("Decision Gate selftest: FAIL")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("Decision Gate selftest: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
