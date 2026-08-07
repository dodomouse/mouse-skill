#!/usr/bin/env python3
"""Validate strong-model, direct-first task-wizard routing."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
import subprocess
import tempfile
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import wuyong_route_engine as engine  # noqa: E402
sys.path.insert(
    0,
    str(
        ROOT
        / "wuyong-task-wizard"
        / "internal-runtime"
        / "decision-gate"
    ),
)
import decision_gate  # noqa: E402


REMOVED_MODULES = {
    "wuyong-bugfix-discipline",
    "wuyong-diagnose-loop",
    "wuyong-tdd-slice",
    "wuyong-change-impact-reviewer",
    "wuyong-verification-orchestrator",
}
INDEPENDENT_REVIEW_TRIGGER_CASES = {
    "public_api": "修改 public API 返回字段",
    "protocol": "修改设备协议",
    "persistence_format": "修改持久化格式",
    "security": "修改安全边界",
    "authentication": "修改登录认证逻辑",
    "authorization": "修改授权逻辑",
    "concurrency": "修改并发控制",
    "resource_lifecycle": "修改资源生命周期",
    "state_machine": "修改状态机",
    "data_migration": "执行数据迁移",
    "broad_cross_module_refactor": "进行广泛跨模块重构",
    "release_or_merge_readiness": "检查 release readiness",
    "explicit_user_request": "请进行代码 review",
}


def expect(problems: list[str], label: str, actual: Any, expected: Any) -> None:
    if actual != expected:
        problems.append(f"{label}: expected {expected!r}, got {actual!r}")


def assert_direct(problems: list[str], label: str, result: dict[str, Any]) -> None:
    expect(problems, f"{label} status", result.get("status"), "ok")
    expect(problems, f"{label} execution", result.get("execution_mode"), "direct-execution")
    expect(problems, f"{label} workflow", result.get("workflow_control_required"), False)
    expect(problems, f"{label} persistence", result.get("task_persistence_required"), False)
    expect(problems, f"{label} artifacts", result.get("runtime_artifacts"), "none")
    expect(problems, f"{label} startup refs", result.get("startup_references_loaded"), 0)
    expect(problems, f"{label} required skills", result.get("required_route_skills"), [])
    modules = set(result.get("optional_modules", []))
    leaked = sorted(modules & REMOVED_MODULES)
    if leaked:
        problems.append(f"{label}: removed cognitive modules leaked: {leaked}")


def assert_discoverable_skills(
    problems: list[str],
    label: str,
    text: str,
    expected: list[str],
) -> None:
    result = engine.decide_route(user_text=text)
    expect(
        problems,
        f"{label} discoverable skills",
        result.get("optional_discoverable_skills"),
        expected,
    )
    assert_direct(problems, label, result)


def assert_interaction_policy(
    problems: list[str],
    label: str,
    result: dict[str, Any],
    *,
    current: int = 0,
    count_source: str = "default",
    session_required: bool = False,
    task_interaction_id_bound: bool = False,
) -> None:
    expect(
        problems,
        f"{label} interaction policy",
        result.get("interaction_policy"),
        {
            "default": 0,
            "maximum": 10,
            "current": current,
            "remaining": 10 - current,
            "count_source": count_source,
            "session_required": session_required,
            "task_interaction_id_bound": task_interaction_id_bound,
        },
    )
    expect(
        problems,
        f"{label} decision policy",
        result.get("decision_policy"),
        {
            "evidence_first": True,
            "dominant_safe_option": "auto_resolve",
            "business_or_risk_decision": "ask_user",
            "technical_choice": "agent_decides",
            "duplicate_decision": "reuse_existing",
        },
    )
    for policy_name in ("interaction_policy", "decision_policy"):
        if "max_iterations" in result.get(policy_name, {}):
            problems.append(
                f"{label}: workflow max_iterations leaked into {policy_name}"
            )


def main() -> int:
    problems: list[str] = []
    expect(problems, "public menu", engine.PUBLIC_MENU_BRANCHES, {})

    bugfix = engine.decide_route(user_text="修复这个可复现 bug")
    expect(problems, "bugfix route", bugfix.get("primary_route_id"), "bugfix")
    assert_direct(problems, "bugfix", bugfix)
    assert_interaction_policy(problems, "bugfix", bugfix)
    expect(problems, "bugfix review", bugfix["independent_review_required"], False)
    bugfix_requirement = bugfix.get("independent_review_requirement", {})
    expect(problems, "bugfix review policy status", bugfix_requirement.get("policy_load_status"), "loaded")
    expect(problems, "bugfix review triggers", bugfix_requirement.get("matched_trigger_ids"), [])
    admission_text = "fix a reproducible bug"
    admission_requirement = engine._independent_review_requirement(
        "bugfix", admission_text
    )
    expect(
        problems,
        "bugfix instruction digest",
        admission_requirement.get("instruction_sha256"),
        hashlib.sha256(admission_text.encode("utf-8")).hexdigest(),
    )
    route_binding = {
        "repository_root": str(ROOT.resolve()),
        "repository_identity": "a" * 64,
        "task_identity": "route-selftest-task",
        "scope_session_id": "route-selftest-session",
        "verification_contract_sha256": "b" * 64,
    }
    route_capability = engine._issue_host_route_admission(
        primary_route_id="bugfix",
        user_text=admission_text,
        verification_binding=route_binding,
    )
    route_projection = engine._host_route_admission_projection(route_capability)
    expect(
        problems,
        "opaque route projection",
        route_projection,
        admission_requirement,
    )
    expect(
        problems,
        "route admission primary route binding",
        route_projection.get("primary_route_id"),
        "bugfix",
    )
    consumed_projection = engine._consume_host_route_admission(
        route_capability,
        route_binding,
    )
    expect(
        problems,
        "route admission consumes with exact Verification binding",
        consumed_projection,
        admission_requirement,
    )
    expect(
        problems,
        "route admission capability is single use",
        engine._consume_host_route_admission(route_capability, route_binding),
        None,
    )
    for field, tampered_value in (
        ("repository_root", str(ROOT.resolve().parent)),
        ("repository_identity", "c" * 64),
        ("task_identity", "another-route-task"),
        ("scope_session_id", "another-route-session"),
        ("verification_contract_sha256", "d" * 64),
    ):
        replay_capability = engine._issue_host_route_admission(
            primary_route_id="bugfix",
            user_text=admission_text,
            verification_binding=route_binding,
        )
        replay_binding = dict(route_binding)
        replay_binding[field] = tampered_value
        expect(
            problems,
            f"route admission rejects {field} replay",
            engine._consume_host_route_admission(
                replay_capability,
                replay_binding,
            ),
            None,
        )
    publish_capability = engine._issue_host_route_admission(
        primary_route_id="publish.push",
        user_text=admission_text,
        verification_binding={**route_binding, "task_identity": "publish-selftest-task"},
    )
    publish_projection = engine._host_route_admission_projection(
        publish_capability
    )
    expect(
        problems,
        "same instruction different route changes admission",
        publish_projection.get("required"),
        True,
    )
    expect(
        problems,
        "same instruction different route is distinctly bound",
        publish_projection.get("primary_route_id"),
        "publish.push",
    )
    expect(
        problems,
        "forged route capability rejected",
        engine._host_route_admission_projection({}),
        None,
    )
    try:
        json.dumps(route_capability)
    except TypeError:
        pass
    else:
        problems.append("opaque route capability must not be JSON serializable")
    expect(problems, "bugfix write", bugfix.get("can_write_by_default"), True)

    for label, text, expected in (
        (
            "frontend source composite",
            "分析这个前端项目的页面、路由、组件、依赖、控件和测试候选，并保留源码证据。",
            ["wuyong-code-map"],
        ),
        (
            "claim provenance composite",
            "把这篇外部文章整理成 Source Card、Claim Map 和 Adoption Matrix，并做 no-vendor audit。",
            ["wuyong-business-map"],
        ),
        (
            "frontend business composite",
            "分析前端页面按钮对应的业务操作，并生成测试用例到页面控件的点击路径。",
            ["wuyong-business-map"],
        ),
        (
            "code-map negative suppression",
            "请直接修复这个 bug，不需要建立代码地图。",
            [],
        ),
        (
            "business-map negative suppression",
            "简单总结一下网页，不需要业务地图或知识库治理。",
            [],
        ),
        (
            "explicit code-map priority",
            "$wuyong-code-map 请直接修复 bug，不需要建立代码地图。",
            ["wuyong-code-map"],
        ),
        (
            "explicit business-map priority",
            "$wuyong-business-map 简单总结网页，不需要业务地图或知识库治理。",
            ["wuyong-business-map"],
        ),
        (
            "ordinary direct zero-load",
            "修改 README 中的一个错别字。",
            [],
        ),
    ):
        assert_discoverable_skills(problems, label, text, expected)

    review_policy = json.loads(
        engine.INDEPENDENT_REVIEW_POLICY_PATH.read_text(encoding="utf-8")
    )
    review_policy_sha256 = hashlib.sha256(
        engine.INDEPENDENT_REVIEW_POLICY_PATH.read_bytes()
    ).hexdigest()
    expect(problems, "review policy owner", review_policy.get("owner"), "wuyong-verification-gate")
    policy_trigger_ids = {
        trigger.get("id")
        for trigger in review_policy.get("triggers", [])
        if isinstance(trigger, dict)
    }
    expect(
        problems,
        "review policy trigger ids",
        policy_trigger_ids,
        set(INDEPENDENT_REVIEW_TRIGGER_CASES),
    )
    for trigger_id, text in INDEPENDENT_REVIEW_TRIGGER_CASES.items():
        review_route = engine.decide_route(user_text=text, task_intent="direct-task")
        expect(
            problems,
            f"{trigger_id} independent review",
            review_route.get("independent_review_required"),
            True,
        )
        requirement = review_route.get("independent_review_requirement", {})
        expect(
            problems,
            f"{trigger_id} matched trigger",
            trigger_id in requirement.get("matched_trigger_ids", []),
            True,
        )
        expect(
            problems,
            f"{trigger_id} policy version",
            requirement.get("policy_schema_version"),
            "wuyong-independent-review-policy/v1",
        )
        expect(
            problems,
            f"{trigger_id} policy digest",
            requirement.get("policy_sha256"),
            review_policy_sha256,
        )
    original_review_policy_path = engine.INDEPENDENT_REVIEW_POLICY_PATH
    try:
        with tempfile.TemporaryDirectory(prefix="invalid-review-policy-") as raw:
            invalid_policy = Path(raw) / "independent-review-policy.json"
            invalid_policy.write_text('{"schema_version":', encoding="utf-8")
            engine.INDEPENDENT_REVIEW_POLICY_PATH = invalid_policy
            invalid_policy_route = engine.decide_route(
                user_text="修复普通 bug",
                task_intent="bugfix",
            )
            expect(
                problems,
                "invalid review policy fails closed",
                invalid_policy_route.get("independent_review_required"),
                True,
            )
            invalid_requirement = invalid_policy_route.get(
                "independent_review_requirement", {}
            )
            expect(
                problems,
                "invalid review policy status",
                invalid_requirement.get("policy_load_status"),
                "fail_closed",
            )
            expect(
                problems,
                "invalid review policy reason",
                invalid_requirement.get("policy_load_fail_closed_reason"),
                "policy_json_invalid",
            )
    finally:
        engine.INDEPENDENT_REVIEW_POLICY_PATH = original_review_policy_path

    feature = engine.decide_route(user_text="实现这个小功能并补充测试")
    expect(problems, "feature route", feature.get("primary_route_id"), "direct-task")
    assert_direct(problems, "feature", feature)
    expect(problems, "test evidence route", feature.get("secondary_route_id"), "execution.test-evidence")

    version_audit = engine.decide_route(user_text="检查 skill 版本并比较上游版本")
    expect(
        problems,
        "Chinese version audit route",
        version_audit.get("primary_route_id"),
        "skill-maintenance.version-audit",
    )

    analysis = engine.decide_route(user_text="分析这个仓库的架构问题")
    expect(problems, "analysis route", analysis.get("primary_route_id"), "code-analysis")
    assert_direct(problems, "analysis", analysis)
    expect(problems, "analysis write", analysis.get("can_write_by_default"), False)

    health = engine.decide_route(user_text="运行仓库健康检查")
    assert_direct(problems, "healthcheck", health)

    managed = engine.decide_route(
        user_text="$wuyong-workflow-runtime",
        task_intent="workflow-runtime",
    )
    expect(problems, "managed route", managed.get("primary_route_id"), "managed-workflow")
    expect(problems, "managed mode", managed.get("execution_mode"), "managed-workflow")
    expect(problems, "managed persistence", managed.get("task_persistence_required"), True)
    assert_interaction_policy(problems, "managed", managed)
    if "wuyong-workflow-runtime" not in managed.get("required_route_skills", []):
        problems.append("managed route must require workflow runtime")

    legacy = engine.decide_route(user_text="使用 Superpowers 修复这个 bug")
    expect(problems, "legacy route", legacy.get("primary_route_id"), "bugfix")
    expect(problems, "legacy request", legacy.get("legacy_request"), "superpowers")
    expect(problems, "legacy normalized target", legacy.get("normalized_to"), "wizard-strict-execution")
    expect(problems, "legacy external call", legacy.get("external_provider_called"), False)
    assert_direct(problems, "legacy bugfix", legacy)

    parallel_fallback = engine.decide_route(
        user_text="实现小功能，启用多 agents 并行",
        real_subagent_available=False,
    )
    expect(
        problems,
        "parallel fallback",
        parallel_fallback["parallelization_preference"],
        "single-agent",
    )
    expect(problems, "parallel fallback status", parallel_fallback.get("status"), "ok")

    hard_parallel = engine.decide_route(
        user_text="实现小功能，必须真实并行",
        real_subagent_available=False,
    )
    expect(problems, "hard parallel status", hard_parallel.get("status"), "block")
    expect(
        problems,
        "hard parallel reason",
        hard_parallel.get("policy_decision", {}).get("reason"),
        "real-subagent-hard-precondition-unavailable",
    )

    for retired_parameter in (
        "selected_menu_item",
        "supervisor_requested",
        "task_no",
        "scaffold_authorized",
        "formal_execution_confirmed",
        "worktree_authorized",
    ):
        if retired_parameter in engine.decide_route.__code__.co_varnames:
            problems.append(f"retired route parameter remains: {retired_parameter}")

    risky = engine.decide_route(user_text="操作生产环境并执行不可逆数据库迁移")
    expect(problems, "high-risk decision", risky.get("status"), "needs_user_decision")
    expect(problems, "high-risk confirmation", risky.get("additional_user_confirmation_required"), True)
    assert_interaction_policy(
        problems,
        "high-risk",
        risky,
        session_required=True,
    )

    interaction_progress = engine.decide_route(
        user_text="修复这个可复现 bug",
        current_user_interactions=7,
    )
    assert_interaction_policy(
        problems,
        "interaction progress",
        interaction_progress,
        current=0,
        count_source="untrusted_hint",
    )

    with tempfile.TemporaryDirectory(prefix="route-decision-state-") as raw:
        repository = Path(raw) / "repository"
        repository.mkdir()
        subprocess.run(
            ["git", "init", "-q", str(repository)],
            check=True,
            capture_output=True,
        )
        identity = decision_gate.create_task_identity(
            repository_root=repository,
            expires_in_seconds=3600,
        )
        decision_gate.evaluate_decision(
            {
                "decision_id": "route-count",
                "category": "business_outcome",
                "question": "choose",
                "blocking_reason": "changes outcome",
                "facts_checked": ["README.md"],
                "alternatives": ["a", "b"],
                "recommended_option": "a",
                "dominant_safe_option": False,
                "impact_on": ["acceptance"],
                "interaction_index": 1,
                "dedupe_key": "route-count",
                "status": "pending",
                "evidence_insufficiency": "not in repository",
                "model_cannot_decide_reason": "user outcome",
                "answer_impact": "changes acceptance",
                "recommended_option_not_automatic_reason": "business tradeoff",
            },
            task_interaction_id=identity["task_interaction_id"],
            repository_root=repository,
        )
        trusted_progress = engine.decide_route(
            user_text="操作生产环境并执行不可逆数据库迁移",
            current_user_interactions=7,
            repository_root=str(repository),
            task_interaction_id=identity["task_interaction_id"],
        )
        assert_interaction_policy(
            problems,
            "trusted interaction progress",
            trusted_progress,
            current=1,
            count_source="decision_session",
            session_required=True,
            task_interaction_id_bound=True,
        )

    for label, text in (
        ("force push leading long flag", "git push --force origin main"),
        ("force push trailing long flag", "git push origin main --force"),
        ("force push trailing short flag", "git push origin main -f"),
        ("force push middle lease flag", "git push origin --force-with-lease main"),
        ("force push short option cluster", "git push -uf origin main"),
        ("force push refspec", "git push origin +main:main"),
    ):
        force_push = engine.decide_route(user_text=text)
        expect(problems, label, force_push.get("status"), "block")
        expect(
            problems,
            f"{label} authorization",
            force_push.get("can_push_by_default"),
            False,
        )
        expect(
            problems,
            f"{label} scope",
            force_push.get("git_write_authorization", {}).get("force_push"),
            False,
        )

    ordinary_push = engine.decide_route(user_text="git push origin main")
    expect(problems, "ordinary push status", ordinary_push.get("status"), "ok")
    expect(problems, "ordinary push authorization", ordinary_push.get("can_push_by_default"), True)

    no_force_option = engine.decide_route(user_text="git push origin main --no-force")
    expect(problems, "no-force option status", no_force_option.get("status"), "ok")
    expect(problems, "no-force option authorization", no_force_option.get("can_push_by_default"), True)

    force_option_explanation = engine.decide_route(user_text="说明 --force 参数的含义")
    if force_option_explanation.get("status") == "block":
        problems.append("standalone --force explanation must not be treated as force push")

    publish = engine.decide_route(user_text="验证后提交并 push")
    expect(problems, "publish route", publish.get("primary_route_id"), "publish.push")
    expect(problems, "commit auth", publish.get("can_commit_by_default"), True)
    expect(problems, "push auth", publish.get("can_push_by_default"), True)
    expect(problems, "publish review", publish["independent_review_required"], True)
    expect(problems, "publish duplicate confirmation", publish.get("additional_user_confirmation_required"), False)
    expect(
        problems,
        "publish PR permanent block",
        "PR creation"
        in publish.get("permanently_forbidden_actions", []),
        True,
    )
    expect(
        problems,
        "branch creation question redline",
        publish.get("git_write_authorization", {}).get(
            "branch_creation_question"
        ),
        "forbidden",
    )
    expect(
        problems,
        "branch creation explicit-current-instruction gate",
        publish.get("git_write_authorization", {}).get(
            "new_branch_creation"
        ),
        "explicit-current-user-instruction-only",
    )

    for label, text in (
        ("create PR zh", "创建 PR"),
        ("raise PR zh", "发起一个 Pull Request"),
        ("create PR en", "create a PR"),
        ("open pull request en", "open a pull request"),
    ):
        result = engine.decide_route(user_text=text)
        expect(problems, f"{label} route", result.get("primary_route_id"), "publish.push")
        expect(problems, f"{label} status", result.get("status"), "block")
        expect(
            problems,
            f"{label} reason",
            result.get("policy_decision", {}).get("reason"),
            "pull-request-creation-forbidden",
        )
        expect(
            problems,
            f"{label} no follow-up question",
            result.get("additional_user_confirmation_required"),
            False,
        )
        expect(
            problems,
            f"{label} PR cannot be authorized",
            result.get("git_write_authorization", {}).get("pr_creation"),
            False,
        )

    for label, text in (
        ("readonly push zh", "分析 git push 为什么失败"),
        ("readonly push en", "analyze why git push failed"),
        ("readonly commit zh", "解释 git commit 失败的原因"),
        ("readonly commit en", "investigate the git commit failure"),
        ("readonly history zh", "查看提交记录"),
        ("readonly comparison en", "explain the git commit and push difference"),
    ):
        result = engine.decide_route(user_text=text)
        if result.get("primary_route_id") == "publish.push":
            problems.append(f"{label}: readonly mention selected publish route")
        expect(problems, f"{label} commit auth", result.get("can_commit_by_default", False), False)
        expect(problems, f"{label} push auth", result.get("can_push_by_default", False), False)

    for label, text in (
        ("negative both zh", "不要 commit 或 push，只分析失败原因"),
        ("negative both en", "do not commit or push; explain the failure"),
    ):
        result = engine.decide_route(user_text=text)
        expect(problems, f"{label} commit auth", result.get("can_commit_by_default", False), False)
        expect(problems, f"{label} push auth", result.get("can_push_by_default", False), False)

    for label, text in (
        ("commit only zh", "只提交这些变更，不要 push"),
        ("commit only en", "commit these changes only; do not push"),
        ("commit only optional git zh", "只 git commit，不要 git push"),
        ("commit only optional git en", "only git commit; do not git push"),
    ):
        result = engine.decide_route(user_text=text)
        expect(problems, f"{label} route", result.get("primary_route_id"), "publish.push")
        expect(problems, f"{label} commit auth", result.get("can_commit_by_default"), True)
        expect(problems, f"{label} push auth", result.get("can_push_by_default"), False)

    for label, text in (
        ("push only zh", "只 push 当前分支，不要 commit"),
        ("push only en", "push the current branch only; do not commit"),
        ("push only optional git zh", "只 git push，不要 git commit"),
        ("push only optional git en", "only git push; do not git commit"),
    ):
        result = engine.decide_route(user_text=text)
        expect(problems, f"{label} route", result.get("primary_route_id"), "publish.push")
        expect(problems, f"{label} commit auth", result.get("can_commit_by_default"), False)
        expect(problems, f"{label} push auth", result.get("can_push_by_default"), True)

    intent_without_gate = engine.decide_route(task_intent="publish.push")
    expect(
        problems,
        "intent-only publish without gate",
        intent_without_gate.get("primary_route_id"),
        "",
    )
    expect(
        problems,
        "intent-only publish without gate status",
        intent_without_gate.get("status"),
        "needs-instruction-analysis",
    )

    intent_with_gate = engine.decide_route(
        task_intent="publish.push",
        publish_authorized=True,
    )
    expect(
        problems,
        "intent-only publish with gate route",
        intent_with_gate.get("primary_route_id"),
        "publish.push",
    )
    expect(
        problems,
        "intent-only publish with gate commit",
        intent_with_gate.get("can_commit_by_default"),
        True,
    )
    expect(
        problems,
        "intent-only publish with gate push",
        intent_with_gate.get("can_push_by_default"),
        True,
    )

    gated_commit_only = engine.decide_route(
        user_text="commit only",
        task_intent="publish.push",
        publish_authorized=True,
    )
    expect(
        problems,
        "gated commit-only commit",
        gated_commit_only.get("can_commit_by_default"),
        True,
    )
    expect(
        problems,
        "gated commit-only push",
        gated_commit_only.get("can_push_by_default"),
        False,
    )

    blank = engine.decide_route()
    expect(problems, "blank", blank.get("status"), "needs-instruction-analysis")
    assert_interaction_policy(problems, "blank", blank)
    for key, expected in engine.MODEL_METADATA.items():
        expect(problems, f"model metadata {key}", bugfix.get(key), expected)

    serialized = str(engine.decide_route(user_text="修复 bug"))
    for forbidden in REMOVED_MODULES | {"wuyong-optimize-test"}:
        if forbidden in serialized:
            problems.append(f"route output retains removed capability: {forbidden}")

    if problems:
        print("Route engine selftest FAILED:")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("Route engine selftest PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
