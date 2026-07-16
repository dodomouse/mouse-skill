#!/usr/bin/env python3
"""Deterministic task-wizard route engine.

The engine is metadata-only. It does not start Codex, create worktrees, write
task state, commit, push, or expose lifecycle actions as public menu choices.
"""

from __future__ import annotations

import argparse
import json
from typing import Any


PUBLIC_MENU_BRANCHES: dict[int, tuple[str, str]] = {}
# Public task-wizard menus are removed; route templates are selected by instruction analysis.

ROUTE_TEMPLATE_BRANCHES: dict[str, str] = {
    "healthcheck": "healthcheck",
    "bugfix": "bugfix",
    "code-analysis": "code-analysis",
    "small-task": "small-task",
    "large-playdown": "large-playdown",
    "takeover": "takeover",
}

REMOVED_PUBLIC_MENU_ITEMS: dict[int, tuple[str, str]] = {
    1: ("\u5065\u5eb7\u68c0\u67e5", "healthcheck"),
    2: ("\u4fee bug", "bugfix"),
    3: ("\u5206\u6790\u4ee3\u7801", "code-analysis"),
    4: ("\u5f00\u53d1\u5c0f\u9879\u76ee / \u5c0f\u4efb\u52a1", "small-task"),
    5: ("\u5f00\u53d1\u5927\u9879\u76ee / \u957f\u4efb\u52a1", "large-playdown"),
    6: ("\u627f\u63a5\u5df2\u6709 Codex / \u65e0\u4e0a\u4e0b\u6587\u4efb\u52a1", "takeover"),
    7: ("\u521b\u5efa agent \u53cb\u597d\u7684\u65b0\u9879\u76ee", "new-project.agent-friendly"),
    8: ("\u63d0\u4ea4\u5e76 push \u5f53\u524d\u5de5\u7a0b\u4e0e\u77e5\u8bc6\u5e93", "publish.push"),
}
REMOVED_LEGACY_MENU_ITEMS: dict[int, tuple[str, str]] = {
    item: REMOVED_PUBLIC_MENU_ITEMS[item] for item in (7, 8)
}

BUILT_IN_EXECUTION_SKILLS = (
    "wuyong-habit",
    "wuyong-slice-contract",
)

COMMON_OPTIONAL_SKILLS = (
    "wuyong-task-context",
    "wuyong-context-budgeter",
    "wuyong-correction-memory",
)
BUILTIN_MODULES = (
    "wuyong-habit",
)
DISCOVERABLE_ROUTE_SKILLS = {
    "wuyong-business-map",
    "wuyong-check-version",
    "wuyong-code-map",
    "wuyong-habit-ultra",
    "wuyong-loop-task",
    "wuyong-optimize-test",
    "wuyong-task-wizard",
    "wuyong-workflow-runtime",
}

TASK_START_GATES = (
    "Context Budget Status",
    "Context Compression Status",
)

WIZARD_SESSION_LATCH = "codex-process-until-explicit-exit"

INTERNAL_QUALITY_GATES = (
    "Communication Artifact Gate",
    "Human Ownership Gate",
    "Security Review Trigger",
    "Test Oracle Contract",
    "Fresh Context Review",
    "Runtime Observation Contract",
)

OUTPUT_LANGUAGE_POLICY = {
    "default_language": "简体中文",
    "required": True,
    "proper_noun_exception": True,
    "applies_to": [
        "user-visible narration",
        "menus",
        "status sections",
        "progress updates",
        "reports",
        "final answers",
    ],
    "verbatim_exceptions": [
        "proper nouns",
        "code identifiers",
        "paths",
        "commands",
        "API names",
        "field names",
        "quoted user input",
        "raw evidence excerpts",
    ],
}

ROUTE_SHAPES: dict[str, dict[str, Any]] = {
    "healthcheck": {
        "route_slice_template": "healthcheck-slice",
        "required_contract_fields": ["healthcheck_mode", "target_platform", "verification_command"],
        "forbidden_by_default": ["write business code", "PASS without command evidence"],
        "optional_skills": ["wuyong-skill-auditor"],
        "conditional_pending_skills": ["wuyong-skill-auditor"],
        "not_applicable_skills": [],
        "execution_gate": "healthcheck-command-evidence-required",
        "verification_gate": "Healthcheck Result Matrix",
        "default_auto_continue_mode": "manual-step",
        "write_capable": False,
    },
    "bugfix": {
        "route_slice_template": "bugfix-slice",
        "required_contract_fields": ["failure_signal", "minimal_fix_scope", "verification_command"],
        "forbidden_by_default": ["broad refactor", "dependency update", "unrelated cleanup", "touch no_touch"],
        "optional_skills": ["wuyong-bugfix-discipline", "wuyong-diagnose-loop", "wuyong-tdd-slice", "wuyong-optimize-test", "wuyong-evidence-guardian"],
        "conditional_pending_skills": ["wuyong-bugfix-discipline", "wuyong-diagnose-loop", "wuyong-tdd-slice", "wuyong-optimize-test"],
        "not_applicable_skills": [],
        "execution_gate": "bugfix-slice-contract-required",
        "verification_gate": "regression-verification-required",
        "default_auto_continue_mode": "continuous-within-repository-scope",
        "write_capable": True,
    },
    "code-analysis": {
        "route_slice_template": "readonly-analysis-slice",
        "required_contract_fields": ["analysis_target", "allowed_reads", "primary_output"],
        "forbidden_by_default": ["code modification", "destructive command", "knowledge write"],
        "optional_skills": ["wuyong-code-map", "wuyong-interface-designer", "wuyong-testcase-normalizer", "wuyong-frontend-business-map"],
        "conditional_pending_skills": ["wuyong-code-map", "wuyong-interface-designer", "wuyong-testcase-normalizer", "wuyong-frontend-business-map"],
        "not_applicable_skills": [],
        "execution_gate": "readonly-analysis-boundary-required",
        "verification_gate": "static-review-or-report-completeness",
        "default_auto_continue_mode": "auto-readonly",
        "write_capable": False,
    },
    "small-task": {
        "route_slice_template": "vertical-slice",
        "required_contract_fields": ["primary_goal", "primary_output", "verification_command"],
        "forbidden_by_default": ["multi-goal slice", "cross-module implementation", "done without verification"],
        "optional_skills": ["wuyong-hmex-intake", "wuyong-interface-designer", "wuyong-tdd-slice", "wuyong-optimize-test", "wuyong-evidence-guardian"],
        "conditional_pending_skills": ["wuyong-hmex-intake", "wuyong-interface-designer", "wuyong-tdd-slice", "wuyong-optimize-test"],
        "not_applicable_skills": [],
        "execution_gate": "vertical-slice-contract-required",
        "verification_gate": "verification-command-required",
        "default_auto_continue_mode": "continuous-within-repository-scope",
        "write_capable": True,
    },
    "large-playdown": {
        "route_slice_template": "playdown-plan-slice",
        "required_contract_fields": ["playdown_pipeline", "slice_contracts", "verification_plan"],
        "forbidden_by_default": ["parallel without materialized independent work units", "worker auto-start without spawn-driver authorization", "commit", "push"],
        "optional_skills": ["wuyong-vertical-slice-planner", "wuyong-task-playdown", "wuyong-optimize-test", "wuyong-evidence-guardian"],
        "conditional_pending_skills": ["wuyong-vertical-slice-planner", "wuyong-task-playdown", "wuyong-optimize-test"],
        "not_applicable_skills": [],
        "execution_gate": "managed-workflow-internal-plan",
        "verification_gate": "playdown-verification",
        "default_auto_continue_mode": "continuous-within-repository-scope",
        "write_capable": True,
        "formal_execution_required": True,
        "full_auto_playdown_requires_explicit_confirmation": False,
    },
    "takeover": {
        "route_slice_template": "takeover-readonly-slice",
        "required_contract_fields": ["freeze_status", "allowed_reads", "takeover_report", "no_touch"],
        "forbidden_by_default": ["continue before facts", "delete", "reset", "clean", "commit", "push"],
        "optional_skills": ["wuyong-code-map", "wuyong-operation-guardrails", "wuyong-evidence-guardian"],
        "conditional_pending_skills": ["wuyong-code-map", "wuyong-operation-guardrails"],
        "not_applicable_skills": [],
        "execution_gate": "takeover-readonly-first",
        "verification_gate": "takeover-report-review",
        "default_auto_continue_mode": "manual-step",
        "write_capable": False,
    },
}

EXPLICIT_REQUEST_ROUTES: dict[str, dict[str, Any]] = {
    "new-project.agent-friendly": {
        "route_slice_template": "agent-friendly-project-slice",
        "required_contract_fields": [
            "target_directory",
            "allowed_files",
            "allowed_writes",
            "no_touch",
            "file_list",
            "max_change_budget",
            "validation_command",
        ],
        "forbidden_by_default": ["scaffold", "overwrite existing files", "git init", "commit", "push", "PR creation"],
        "optional_skills": ["wuyong-hmex-intake", "wuyong-interface-designer", "wuyong-vertical-slice-planner", "wuyong-operation-guardrails"],
        "conditional_pending_skills": ["wuyong-hmex-intake", "wuyong-interface-designer", "wuyong-vertical-slice-planner"],
        "not_applicable_skills": [],
        "execution_gate": "scaffold-explicit-authorization-gate",
        "verification_gate": "scaffold-validation-command",
        "default_auto_continue_mode": "manual-step",
        "write_capable": True,
        "explicit_request_required": True,
    },
    "publish.push": {
        "route_slice_template": "publish-package-slice",
        "required_contract_fields": [
            "commit_package",
            "files_to_stage",
            "verification_evidence",
            "change_impact_review",
            "human_ownership_review",
            "no_raw_artifact",
            "no_unauthorized_knowledge_write",
            "no_force_push",
        ],
        "forbidden_by_default": ["commit", "push", "force push", "PR creation", "raw ARTIFACT_ROOT", "unauthorized knowledge write"],
        "optional_skills": ["wuyong-policy-enforcer", "wuyong-verification-orchestrator", "wuyong-change-impact-reviewer", "wuyong-optimize-test", "wuyong-closeout-sync"],
        "conditional_pending_skills": ["wuyong-policy-enforcer", "wuyong-verification-orchestrator", "wuyong-change-impact-reviewer", "wuyong-optimize-test"],
        "not_applicable_skills": [],
        "execution_gate": "Publish Package Gate",
        "verification_gate": "Verification Gate + Human Ownership Gate",
        "default_auto_continue_mode": "manual-step",
        "write_capable": True,
        "formal_execution_required": True,
        "explicit_request_required": True,
    },
}

OPTIONAL_GATES = {
    "scaffold": {
        "route_id": "new-project.agent-friendly",
        "requires": ["target_directory", "allowed_files", "allowed_writes", "no_touch", "file_list", "max_change_budget", "validation_command"],
    },
    "publish": {
        "route_id": "publish.push",
        "requires": ["commit_package", "files_to_stage", "verification_evidence", "change_impact_review", "human_ownership_review", "no_raw_artifact", "no_unauthorized_knowledge_write", "no_force_push"],
    },
}
NON_MENU_ROUTES = {route_id: route for route_id, route in EXPLICIT_REQUEST_ROUTES.items()}

HEALTHCHECK_SECONDARY = {
    "quick": "healthcheck.quick",
    "current-install": "healthcheck.current-install",
    "full": "healthcheck.full",
    "full-install": "healthcheck.full-install",
}

SCAFFOLD_INTENT_TERMS = (
    "创建 agent-friendly 新项目",
    "创建 agent 友好的新项目",
    "agent-friendly 新项目",
    "agent-friendly project",
    "scaffold project",
    "初始化项目骨架",
)
PUBLISH_INTENT_TERMS = (
    "提交并 push",
    "提交并push",
    "git commit",
    "git push",
    "commit and push",
    "push 当前分支",
    "推送当前分支",
    "创建 pr",
    "创建PR",
    "publish package",
)

ENGINEERING_WRITE_INTENT_TERMS = (
    "修改",
    "修复",
    "实现",
    "开发",
    "重构",
    "优化",
    "更新",
    "删除冗余代码",
    "补充测试",
    "补测试",
    "改造",
    "fix",
    "implement",
    "develop",
    "refactor",
    "optimize",
    "update",
)
SUPERPOWERS_EXPLICIT_TERMS = (
    "使用 superpowers",
    "use superpowers",
    "$superpowers:",
    "superpowers_enabled=true",
)
SUPERPOWERS_NEGATIVE_TERMS = (
    "不要使用 superpowers",
    "不使用 superpowers",
    "do not use superpowers",
    "without superpowers",
)
SUPERPOWERS_STRICT_TERMS = (
    "必须使用 superpowers",
    "superpowers，否则不要继续",
    "superpowers, otherwise stop",
    "must use superpowers",
)
HIGH_RISK_DECISION_TERMS = (
    "仓库外",
    "仓库根目录之外",
    "生产环境",
    "production",
    "不可逆",
    "irreversible",
    "删除用户数据",
    "delete user data",
    "凭据",
    "token",
    "密码",
    "系统级配置",
    "system configuration",
    "付费服务",
    "paid service",
)
FORCE_PUSH_TERMS = (
    "force push",
    "force-push",
    "git push -f",
    "git push --" + "force",
    "强制 push",
    "强推",
)
WORKFLOW_EXPLICIT_TERMS = (
    "$wuyong-workflow-runtime",
    "$wuyong-loop-task",
    "workflow runtime",
    "bounded loop",
)
PERSISTENCE_INTENT_TERMS = (
    "保存任务上下文",
    "保存上下文",
    "持久化任务",
    "跨会话恢复",
    "persist task context",
    "save task context",
)
NEGATIVE_PUBLISH_INTENT_TERMS = (
    "不要 push",
    "不要push",
    "不要 commit",
    "不要commit",
    "禁止 push",
    "禁止push",
    "禁止 commit",
    "禁止commit",
    "no push",
    "do not push",
    "don't push",
    "do not commit",
    "don't commit",
    "不要创建 PR",
    "不要创建pr",
    "禁止创建 PR",
    "禁止创建pr",
    "不要 PR",
    "不要pr",
    "no PR",
    "no pr",
    "do not create PR",
    "do not create pr",
    "don't create PR",
    "don't create pr",
    "review only, no PR",
    "review only, no pr",
    "只检查不要提交",
    "不要提交",
    "不要发布",
    "禁止发布",
)
NEGATIVE_SCAFFOLD_INTENT_TERMS = (
    "不要 scaffold",
    "不要scaffold",
    "不要创建 agent 友好的新项目",
    "不要创建 agent-friendly 新项目",
    "不要创建项目骨架",
    "不要初始化项目",
    "不要初始化项目骨架",
    "no scaffold",
    "do not scaffold",
    "don't scaffold",
)
DIAGRAM_INTENT_TERMS = (
    "画流程图",
    "把这个逻辑画出来",
    "绘制架构图",
    "生成架构图",
    "生成系统图",
    "生成技术图",
    "画状态机",
    "画时序图",
    "画网络拓扑",
    "生成数据流图",
    "生成依赖图",
    "生成泳道图",
    "生成可编辑 svg",
    "把 mermaid 精修为工程图",
    "修改这张流程图",
    "修正箭头",
    "修正连线",
    "yes 和 no 画反了",
    "这个分支指向错了",
    "删除多余的线",
    "调整节点布局",
    "把这个流程画成图",
    "依赖画成图",
    "draw a flowchart",
    "create a technical diagram",
    "architecture diagram",
    "sequence diagram",
    "state machine diagram",
    "data flow diagram",
    "network topology",
    "dependency graph",
    "editable svg",
    "fix the connector",
    "correct the branch",
    "update the diagram",
)
NEGATIVE_DIAGRAM_INTENT_TERMS = (
    "不要画图",
    "只要文字说明",
    "不需要流程图",
    "不生成图片",
    "只分析代码",
    "只解释 mermaid",
    "解释流程图是什么",
    "流程图是什么",
    "no diagram",
    "text only",
    "explain only",
    "do not draw",
)
DIAGRAM_SECONDARY_ROUTES = {
    "code-analysis": "code-analysis.diagram",
    "small-task": "small-task.diagram",
    "large-playdown": "large-playdown.diagram",
    "takeover": "takeover.diagram",
    "closeout": "closeout.diagram",
}
TEST_COCHANGE_INTENT_TERMS = (
    "补测试",
    "优化测试",
    "测试共变更",
    "代码改动同步测试",
    "测试同步",
    "回归测试",
    "发布前检查",
    "wuyong-optimize-test",
    "test co-change",
    "test cochange",
    "regression test",
    "test complement",
    "behavior code",
    "source/test mapping",
)
NEGATIVE_TEST_COCHANGE_INTENT_TERMS = (
    "docs-only",
    "docs only",
    "文档-only",
    "纯文档",
    "只改 README",
    "只改 readme",
    "不改行为代码",
    "没有行为代码",
    "不要补测试",
    "不用补测试",
)
TEST_COCHANGE_SECONDARY_ROUTES = {
    "bugfix": "execution.test-cochange",
    "small-task": "execution.test-cochange",
    "publish.push": "execution.test-cochange",
}


ROUTE_INFERENCE_TERMS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "takeover",
        (
            "\u627f\u63a5",
            "\u65e0\u4e0a\u4e0b\u6587",
            "\u63a5\u7ba1",
            "\u4e0a\u4e2a codex",
            "\u4e4b\u524d\u7684 codex",
            "\u6062\u590d\u4efb\u52a1",
            "resume",
            "takeover",
        ),
    ),
    (
        "large-playdown",
        (
            "\u5927\u9879\u76ee",
            "\u957f\u4efb\u52a1",
            "\u957f\u671f",
            "\u591a\u9636\u6bb5",
            "\u8fc1\u79fb",
            "\u5206\u9636\u6bb5",
            "playdown",
            "large project",
            "multi-stage",
        ),
    ),
    (
        "bugfix",
        (
            "\u4fee bug",
            "bug",
            "\u62a5\u9519",
            "\u590d\u73b0",
            "\u5931\u8d25",
            "\u4fee\u590d",
            "\u5f02\u5e38",
            "regression",
            "failure",
        ),
    ),
    (
        "code-analysis",
        (
            "分析这个仓库",
            "架构问题",
            "\u5206\u6790\u4ee3\u7801",
            "\u8bfb\u61c2",
            "\u4ee3\u7801\u4f9d\u8d56",
            "\u63a5\u53e3",
            "\u6570\u636e\u6d41",
            "\u6d4b\u8bd5\u8986\u76d6",
            "code map",
            "code-map",
            "architecture",
        ),
    ),
    (
        "healthcheck",
        (
            "\u5065\u5eb7\u68c0\u67e5",
            "\u81ea\u68c0",
            "healthcheck",
            "run_all_checks",
        ),
    ),
    (
        "small-task",
        (
            "\u5c0f\u4efb\u52a1",
            "\u5c0f\u529f\u80fd",
            "\u52a0\u4e00\u4e2a",
            "\u5f00\u53d1\u4e00\u4e2a",
            "\u5b9e\u73b0",
            "\u8865\u6d4b\u8bd5",
            "\u6d4b\u8bd5\u5171\u53d8\u66f4",
            "\u6539\u4e00\u4e2a",
            "small task",
            "small feature",
            "wuyong-optimize-test",
            "test co-change",
            "test cochange",
        ),
    ),
)

ROUTE_INFERENCE_LABELS = {
    route_id: f"instruction-analysis:{route_id}" for route_id in ROUTE_TEMPLATE_BRANCHES
}

def _unique(values: list[str] | tuple[str, ...]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value and value not in seen:
            seen.add(value)
            result.append(value)
    return result


def _route_module_fields(optional_skills: list[str], conditional_pending_skills: list[str]) -> dict[str, list[str]]:
    optional_modules = [skill for skill in optional_skills if skill not in DISCOVERABLE_ROUTE_SKILLS]
    conditional_modules = [skill for skill in conditional_pending_skills if skill not in DISCOVERABLE_ROUTE_SKILLS]
    optional_discoverable = [skill for skill in optional_skills if skill in DISCOVERABLE_ROUTE_SKILLS]
    return {
        "builtin_modules": list(BUILTIN_MODULES),
        "optional_modules": _unique(optional_modules),
        "conditional_pending_modules": _unique(conditional_modules),
        "optional_discoverable_skills": _unique(optional_discoverable),
    }


def _refresh_route_module_fields(result: dict[str, Any]) -> None:
    result.update(
        _route_module_fields(
            list(result.get("optional_skills", [])),
            list(result.get("conditional_pending_skills", [])),
        )
    )


def _contains_any(text: str, terms: tuple[str, ...]) -> bool:
    lowered = text.lower()
    return any(term.lower() in lowered for term in terms)


def _engineering_request_authorizes_write(
    user_text: str,
    task_intent: str | None,
    *,
    write_capable: bool,
) -> bool:
    if not write_capable:
        return False
    if task_intent in {"bugfix", "small-task", "large-playdown", "feature", "refactor"}:
        return True
    return _contains_any(user_text, ENGINEERING_WRITE_INTENT_TERMS)


def _superpowers_selection(user_text: str) -> tuple[bool, bool]:
    lowered = user_text.lower()
    if _contains_any(lowered, SUPERPOWERS_NEGATIVE_TERMS):
        return False, False
    selected = _contains_any(lowered, SUPERPOWERS_EXPLICIT_TERMS)
    strict = selected and _contains_any(lowered, SUPERPOWERS_STRICT_TERMS)
    return selected, strict


def _explicit_workflow_requested(user_text: str, task_intent: str | None) -> bool:
    return bool(
        task_intent in {"workflow-runtime", "bounded-loop", "workflow-state-resume"}
        or _contains_any(user_text, WORKFLOW_EXPLICIT_TERMS)
    )


def _managed_workflow_required(primary: str, user_text: str, task_intent: str | None) -> bool:
    return bool(
        primary in {"large-playdown", "task-context.resume"}
        or _explicit_workflow_requested(user_text, task_intent)
        or _contains_any(user_text, PERSISTENCE_INTENT_TERMS)
    )


def _publish_authorization(user_text: str) -> tuple[bool, bool]:
    lowered = user_text.lower()
    commit = any(term in lowered for term in ("提交", "commit"))
    push = "push" in lowered or "推送" in lowered
    return commit, push


def _risk_policy(user_text: str) -> tuple[str, str | None]:
    if _contains_any(user_text, FORCE_PUSH_TERMS):
        return "block", "force-push-forbidden"
    if _contains_any(user_text, HIGH_RISK_DECISION_TERMS):
        return "needs_user_decision", "high-risk-boundary"
    return "allow", None


def _wizard_lifecycle_fields() -> dict[str, Any]:
    return {
        "wizard_session_latch": WIZARD_SESSION_LATCH,
        "wizard_exit_requires_explicit_user_request": True,
        "public_menu_removed": True,
        "menu_status": "removed",
        "instruction_analysis_required": True,
        "workflow_runtime_control": "optional-explicit-or-managed",
        "workflow_runtime_controller": "wuyong-workflow-runtime",
        "workflow_runtime_contract_required": False,
        "built_in_habit_status": "required",
        "habit_builtin_to_wizard": True,
        "minimum_habit_mode": "built-in-wuyong-habit-before-execution",
        "minimum_habit_profile": "lite",
        "habit_activation_required": "execution-only-after-runnable-slice-contract",
        "habit_agent_floors": {},
        "default_method_provider": "native-codex",
        "external_method_provider_policy": "explicit-or-opt-in",
        "superpowers_default_enabled": False,
        "superpowers_required": False,
        "playdown_serialization_required": True,
        "continuous_refill_required": True,
        "agent_pool_continuity_gate": "required",
        "agent_pool_continuity_check": {
            "on_agent_completion": "refill-ready-independent-work-or-downshift-with-evidence",
            "on_cleanup": "recompute-ready-parallel-work",
            "on_resume": "reattach-or-rematerialize-agent-pool",
            "single_agent_mode_allowed": "only-when-no-independent-ready-work-or-host-capability-blocked",
        },
        "task_start_gates": list(TASK_START_GATES),
        "task_start_context_budget_required": True,
        "task_start_context_compression_required": True,
        "runtime_output_sync_required": False,
        "task_context_default": "not-required-for-direct-execution",
        "artifact_root_default": "not-required-for-direct-execution",
        "output_language_required": True,
        "output_language_policy": dict(OUTPUT_LANGUAGE_POLICY),
        "internal_quality_gates": list(INTERNAL_QUALITY_GATES),
    }


def _habit_profile_hint(primary: str, secondary_route_id: str | None = None) -> tuple[str, str]:
    if primary == "large-playdown" and secondary_route_id != "large-playdown.plan-only":
        return "full", "formal playdown execution"
    if primary == "code-analysis":
        return "lite", "readonly analysis defaults to lite; repository-wide semantic shard may temporarily upgrade ultra"
    if primary in {"healthcheck", "bugfix", "small-task", "takeover", "task-context.resume"}:
        return "lite", "ordinary single active slice"
    if primary == "publish.push":
        return "none", "publish gate is single Integration/Publish Owner and does not spawn a new cohort"
    return "lite", "default profile"


def _supervisor_gate(supervisor_requested: bool) -> dict[str, Any]:
    if not supervisor_requested:
        return {}
    return {
        "supervisor_worker_gate": {
            "worker_mode_required": True,
            "solo_execution_allowed": False,
            "supervisor_worker_gate_status": "manual-launch-required",
            "worker_spawn_status": "manual-launch-required",
            "blocked_actions": ["direct solo implementation", "real worker auto-start", "worktree creation", "commit", "push"],
        }
    }


def _shape(route_id: str) -> dict[str, Any]:
    if route_id in ROUTE_SHAPES:
        return ROUTE_SHAPES[route_id]
    return EXPLICIT_REQUEST_ROUTES[route_id]


def _decomposition_plan(primary: str, route_shape: dict[str, Any] | None, secondary_route_id: str | None = None) -> dict[str, Any]:
    return {
        "instruction_analysis": "complete-before-execution",
        "route_template": primary,
        "secondary_route": secondary_route_id,
        "parallel_work_units": "materialize-independent-work-before-habit-spawn",
        "serial_playdown_tasks": "use-playdown-for-dependent-conflicting-or-ordered-work",
        "agent_pool_continuity_check": "continuous-refill-until-no-ready-independent-work-remains",
        "workflow_runtime_control": "on-demand-for-managed-workflow",
        "spawn_driver_gate": "real-delegation-only-after-policy-and-runnable-work",
        "single_agent_downshift_rule": "allowed-only-with-no-parallel-ready-work-or-host-capability-blocked-evidence",
        "route_slice_template": route_shape.get("route_slice_template") if route_shape else None,
    }


def _legacy_menu_result(item: int, supervisor_requested: bool) -> dict[str, Any]:
    label, route_id = REMOVED_PUBLIC_MENU_ITEMS[item]
    result = {
        "status": "menu-removed",
        "selected_menu_branch": label,
        "selected_route_source": "removed-public-menu",
        "primary_route_id": "",
        "removed_primary_route_id": route_id,
        "secondary_route_id": None,
        "route_slice_template": None,
        "required_contract_fields": [],
        "forbidden_by_default": ["public menu item"],
        "optional_skills": [],
        "conditional_pending_skills": [],
        "not_applicable_skills": [],
        "required_route_skills": list(BUILT_IN_EXECUTION_SKILLS),
        "execution_gate": "instruction-analysis-required",
        "verification_gate": "not_applicable",
        "default_auto_continue_mode": "manual-step",
        "can_write_by_default": False,
        "can_commit_by_default": False,
        "can_push_by_default": False,
        "write_capable": False,
        "explicit_request_required": True,
        "supervisor_requested": bool(supervisor_requested),
        "worker_mode_required": bool(supervisor_requested),
        "worker_cohort_required": bool(supervisor_requested),
        "solo_execution_allowed": not bool(supervisor_requested),
        "supervisor_worker_gate_status": "manual-launch-required" if supervisor_requested else "not-required",
        "evidence_requirements": [],
        "approval_gates": ["instruction analysis required"],
        "blocked_actions": ["public-menu-removed", "execution before instruction analysis", "commit", "push"],
        "public_menu_count": 0,
        "habit_profile_hint": "none",
        "habit_profile_reason": "menu removed; instruction analysis required before executable slice",
        "decomposition_plan": _decomposition_plan("", None),
        **_wizard_lifecycle_fields(),
    }
    result.update(_supervisor_gate(bool(supervisor_requested)))
    _refresh_route_module_fields(result)
    return result


def _branch_from_selection(selected_menu_item: str | int | None, user_text: str = "") -> tuple[str | None, str | None, int | None]:
    if selected_menu_item is not None and str(selected_menu_item).strip():
        value = str(selected_menu_item).strip()
        if value.isdigit():
            index = int(value)
            if index in REMOVED_PUBLIC_MENU_ITEMS:
                return None, None, index
        for item, (label, route_id) in REMOVED_PUBLIC_MENU_ITEMS.items():
            if value == label or value == route_id:
                return None, None, item
    text = user_text.strip()
    if text.isdigit():
        index = int(text)
        if index in REMOVED_PUBLIC_MENU_ITEMS:
            return None, None, index
    return None, None, None


def _infer_primary_from_instruction(user_text: str, task_intent: str | None) -> tuple[str | None, str | None]:
    if task_intent in ROUTE_TEMPLATE_BRANCHES:
        route_id = str(task_intent)
        return ROUTE_INFERENCE_LABELS[route_id], route_id
    text = " ".join(part for part in (user_text, task_intent or "") if part)
    for route_id, terms in ROUTE_INFERENCE_TERMS:
        if _contains_any(text, terms):
            return ROUTE_INFERENCE_LABELS[route_id], route_id
    if _has_diagram_intent(user_text, task_intent):
        return ROUTE_INFERENCE_LABELS["code-analysis"], "code-analysis"
    if _has_test_cochange_intent(user_text, task_intent):
        return ROUTE_INFERENCE_LABELS["small-task"], "small-task"
    return None, None


def _explicit_request_route(user_text: str, task_intent: str | None) -> str | None:
    text = " ".join(part for part in (user_text, task_intent or "") if part)
    user_text_only = user_text.lower()
    negative_scaffold = _contains_any(user_text_only, NEGATIVE_SCAFFOLD_INTENT_TERMS)
    negative_publish = _contains_any(user_text_only, NEGATIVE_PUBLISH_INTENT_TERMS)
    if not negative_scaffold and task_intent in (
        "new-project.agent-friendly",
        "new-project.agent-friendly-plan",
        "new-project.agent-friendly-scaffold",
        "scaffold",
    ):
        return "new-project.agent-friendly"
    if not negative_publish and task_intent in ("publish.push", "publish.package-push", "push", "commit-and-push", "pr"):
        return "publish.push"
    if not negative_scaffold and _contains_any(text, SCAFFOLD_INTENT_TERMS):
        return "new-project.agent-friendly"
    if not negative_publish and _contains_any(text, PUBLISH_INTENT_TERMS):
        return "publish.push"
    return None


def _has_diagram_intent(user_text: str, task_intent: str | None) -> bool:
    text = " ".join(part for part in (user_text, task_intent or "") if part).lower()
    user_text_only = user_text.lower()
    if _contains_any(user_text_only, NEGATIVE_DIAGRAM_INTENT_TERMS):
        return False
    if task_intent and str(task_intent).endswith(".diagram"):
        return True
    return _contains_any(text, DIAGRAM_INTENT_TERMS)


def _diagram_secondary_route(primary: str, user_text: str, task_intent: str | None) -> str | None:
    if not _has_diagram_intent(user_text, task_intent):
        return None
    return DIAGRAM_SECONDARY_ROUTES.get(primary)


def _has_test_cochange_intent(user_text: str, task_intent: str | None) -> bool:
    text = " ".join(part for part in (user_text, task_intent or "") if part).lower()
    user_text_only = user_text.lower()
    if _contains_any(user_text_only, NEGATIVE_TEST_COCHANGE_INTENT_TERMS):
        return False
    if task_intent in {"execution.test-cochange", "test-cochange", "wuyong-optimize-test"}:
        return True
    return _contains_any(text, TEST_COCHANGE_INTENT_TERMS)


def _test_cochange_secondary_route(primary: str, user_text: str, task_intent: str | None) -> str | None:
    if not _has_test_cochange_intent(user_text, task_intent):
        return None
    return TEST_COCHANGE_SECONDARY_ROUTES.get(primary)


def _base_result(
    *,
    status: str,
    label: str,
    primary: str,
    supervisor_requested: bool,
    route_shape: dict[str, Any],
    secondary_route_id: str | None = None,
    user_text: str = "",
    task_intent: str | None = None,
) -> dict[str, Any]:
    approval_gates = [route_shape["execution_gate"], route_shape["verification_gate"]]
    blocked_actions = list(route_shape.get("forbidden_by_default", []))
    if primary in EXPLICIT_REQUEST_ROUTES:
        approval_gates.append("explicit optional route request required")
        blocked_actions.append("public menu route unavailable")
    commit_authorized, push_authorized = _publish_authorization(user_text)
    if primary == "publish.push":
        approval_gates.extend(
            [
                "Publish Package Gate",
                "Verification Gate",
                "Human Ownership Gate",
                "Change Impact Review",
                "no raw artifact",
                "no unauthorized knowledge write",
                "no force push",
            ]
        )
        if not commit_authorized:
            blocked_actions.append("commit without explicit user request")
        if not push_authorized:
            blocked_actions.append("push without explicit user request")
        if commit_authorized:
            blocked_actions = [item for item in blocked_actions if item != "commit"]
        if push_authorized:
            blocked_actions = [item for item in blocked_actions if item != "push"]
        blocked_actions.extend(["force push", "PR creation by default"])
    if primary == "new-project.agent-friendly":
        approval_gates.extend(["scaffold explicit optional gate", "target directory confirmation", "file list confirmation"])
        blocked_actions.extend(["scaffold by default", "git init", "commit", "push", "PR creation"])
    if supervisor_requested:
        approval_gates.append("Supervisor Worker Gate")
        blocked_actions.extend(["direct solo implementation", "real worker auto-start", "worktree creation"])
    managed_workflow = _managed_workflow_required(primary, user_text, task_intent)
    engineering_write_authorized = _engineering_request_authorizes_write(
        user_text,
        task_intent,
        write_capable=bool(route_shape.get("write_capable", False)),
    )
    risk_decision, risk_reason = _risk_policy(user_text)
    if risk_decision != "allow":
        engineering_write_authorized = False
        if risk_reason:
            blocked_actions.append(risk_reason)
    required_route_skills = list(BUILT_IN_EXECUTION_SKILLS)
    if managed_workflow:
        required_route_skills.append("wuyong-workflow-runtime")
        if primary == "large-playdown":
            required_route_skills.append("wuyong-task-playdown")
    result = {
        "status": risk_decision if status == "ok" and risk_decision != "allow" else status,
        "workflow_control_required": managed_workflow,
        "workflow_control_gate_status": "pending-admission" if managed_workflow else "not-required-direct-execution",
        "workflow_control_command": "py -3 wuyong-workflow-runtime/scripts/workflow_wizard_bridge.py admit-route",
        "workflow_control_gate_effect": "blocks-managed-workflow-only" if managed_workflow else "not-applicable",
        "execution_mode": "managed-workflow" if managed_workflow else "direct-execution",
        "selected_menu_branch": label,
        "primary_route_id": primary,
        "selected_route_source": "explicit-optional-route" if primary in EXPLICIT_REQUEST_ROUTES else "instruction-analysis",
        "secondary_route_id": secondary_route_id,
        "route_slice_template": route_shape["route_slice_template"],
        "required_contract_fields": list(route_shape["required_contract_fields"]),
        "forbidden_by_default": list(route_shape["forbidden_by_default"]),
        "optional_skills": list(route_shape.get("optional_skills", [])),
        "conditional_pending_skills": list(route_shape.get("conditional_pending_skills", [])),
        "not_applicable_skills": list(route_shape.get("not_applicable_skills", [])),
        "required_route_skills": _unique(required_route_skills),
        "execution_gate": route_shape["execution_gate"],
        "verification_gate": route_shape["verification_gate"],
        "default_auto_continue_mode": route_shape["default_auto_continue_mode"],
        "formal_execution_required": bool(route_shape.get("formal_execution_required", False)),
        "full_auto_playdown_requires_explicit_confirmation": bool(
            route_shape.get("full_auto_playdown_requires_explicit_confirmation", False)
        ),
        "can_write_by_default": engineering_write_authorized,
        "can_commit_by_default": primary == "publish.push" and commit_authorized,
        "can_push_by_default": primary == "publish.push" and push_authorized,
        "additional_user_confirmation_required": risk_decision == "needs_user_decision",
        "authorization_source": "explicit-user-engineering-request",
        "authorization_scope": "current-repository-only",
        "policy_decision": {
            "decision": risk_decision,
            "authorization_source": "explicit-user-engineering-request",
            "scope": "current-repository-only",
            **({"reason": risk_reason} if risk_reason else {}),
        },
        "task_persistence_required": managed_workflow,
        "write_capable": bool(route_shape.get("write_capable", False)),
        "explicit_request_required": bool(route_shape.get("explicit_request_required", False)),
        "supervisor_requested": bool(supervisor_requested),
        "worker_mode_required": bool(supervisor_requested),
        "worker_cohort_required": bool(supervisor_requested),
        "solo_execution_allowed": not bool(supervisor_requested),
        "supervisor_worker_gate_status": "manual-launch-required" if supervisor_requested else "not-required",
        "evidence_requirements": _unique(list(TASK_START_GATES) + [route_shape["verification_gate"]]),
        "approval_gates": _unique(approval_gates),
        "blocked_actions": _unique(blocked_actions),
        "public_menu_count": 0,
        "decomposition_plan": _decomposition_plan(primary, route_shape, secondary_route_id),
        **_wizard_lifecycle_fields(),
    }
    if not managed_workflow:
        result.update(
            {
                "built_in_habit_status": "not-required-direct-execution",
                "minimum_habit_mode": "not-required-direct-execution",
                "minimum_habit_profile": "none",
                "habit_activation_required": "not-required-direct-execution",
                "continuous_refill_required": False,
                "agent_pool_continuity_gate": "not-required-direct-execution",
                "task_start_gates": [],
                "task_start_context_budget_required": False,
                "task_start_context_compression_required": False,
                "evidence_requirements": [route_shape["verification_gate"]],
            }
        )
    habit_profile_hint, habit_profile_reason = _habit_profile_hint(primary, secondary_route_id)
    result["habit_profile_hint"] = habit_profile_hint
    result["habit_profile_reason"] = habit_profile_reason
    if secondary_route_id and secondary_route_id.endswith(".diagram"):
        result["optional_skills"] = _unique(result["optional_skills"] + ["wuyong-diagram-designer"])
        result["conditional_pending_skills"] = _unique(result["conditional_pending_skills"] + ["wuyong-diagram-designer"])
        result["evidence_requirements"] = _unique(result["evidence_requirements"] + ["Diagram Artifact", "diagram validation report"])
        result["approval_gates"] = _unique(result["approval_gates"] + ["diagram secondary route lazy load", "diagram validation gate"])
        if primary in {"small-task", "large-playdown"}:
            result["approval_gates"] = _unique(result["approval_gates"] + ["write contract required for diagram file output"])
    if secondary_route_id == "execution.test-cochange":
        result["optional_skills"] = _unique(
            result["optional_skills"]
            + [
                "wuyong-optimize-test",
                "wuyong-testcase-normalizer",
                "wuyong-tdd-slice",
                "wuyong-ci-adapter",
                "wuyong-verification-orchestrator",
            ]
        )
        result["conditional_pending_skills"] = _unique(result["conditional_pending_skills"] + ["wuyong-optimize-test"])
        result["evidence_requirements"] = _unique(
            result["evidence_requirements"]
            + [
                "Test Co-change Gate",
                "test/ root status",
                "test/test-manifest.json mapping",
                "source/test file mapping",
                "verification command evidence or waived_by_user",
            ]
        )
        result["approval_gates"] = _unique(result["approval_gates"] + ["Test Co-change Gate", "Verification Gate evidence or waiver"])
        result["blocked_actions"] = _unique(
            result["blocked_actions"]
            + [
                "done without test evidence",
                "pass without verification evidence",
                "docs-only forced test",
            ]
        )
    result.update(_supervisor_gate(bool(supervisor_requested)))
    _refresh_route_module_fields(result)
    return result


def decide_route(
    *,
    user_text: str = "",
    selected_menu_item: str | int | None = None,
    supervisor_requested: bool = False,
    task_no: str | None = None,
    healthcheck_mode: str | None = None,
    task_intent: str | None = None,
    scaffold_authorized: bool = False,
    formal_execution_confirmed: bool = False,
    worktree_authorized: bool = False,
    publish_authorized: bool = False,
) -> dict[str, Any]:
    del worktree_authorized
    label, primary, legacy_item = _branch_from_selection(selected_menu_item, user_text)
    if legacy_item is not None:
        return _legacy_menu_result(legacy_item, supervisor_requested)

    explicit_primary = _explicit_request_route(user_text, task_intent)
    if explicit_primary and not primary:
        shape = _shape(explicit_primary)
        status = "blocked"
        if explicit_primary == "new-project.agent-friendly" and scaffold_authorized:
            status = "ok"
        explicit_commit, explicit_push = _publish_authorization(user_text)
        if explicit_primary == "publish.push" and (
            (publish_authorized and formal_execution_confirmed)
            or explicit_commit
            or explicit_push
        ):
            status = "ok"
        explicit_secondary_route = _test_cochange_secondary_route(explicit_primary, user_text, task_intent)
        result = _base_result(
            status=status,
            label="explicit optional route",
            primary=explicit_primary,
            supervisor_requested=supervisor_requested,
            route_shape=shape,
            secondary_route_id=explicit_secondary_route or explicit_primary,
            user_text=user_text,
            task_intent=task_intent,
        )
        return result

    if task_no and not primary:
        shape = {
            "route_slice_template": "resume-slice",
            "required_contract_fields": ["task_no", "resume_load_plan", "lease_status"],
            "forbidden_by_default": ["direct implementation before resume gate", "commit", "push", "worktree creation"],
            "optional_skills": list(COMMON_OPTIONAL_SKILLS),
            "conditional_pending_skills": [],
            "not_applicable_skills": [],
            "execution_gate": "Resume Execution Gate",
            "verification_gate": "Habit Re-Entry Gate",
            "default_auto_continue_mode": "manual-step",
            "write_capable": False,
        }
        return _base_result(
            status="ok",
            label="task-context.resume",
            primary="task-context.resume",
            supervisor_requested=supervisor_requested,
            route_shape=shape,
            user_text=user_text,
            task_intent=task_intent,
        )

    if not primary:
        label, primary = _infer_primary_from_instruction(user_text, task_intent)

    if not primary or not label:
        result = {
            "status": "needs-instruction-analysis",
            "workflow_control_required": False,
            "workflow_control_gate_status": "not-applicable-non-executable",
            "workflow_control_command": "py -3 wuyong-workflow-runtime/scripts/workflow_wizard_bridge.py admit-route",
            "workflow_control_gate_effect": "blocks-execution-not-route-classification",
            "selected_menu_branch": "",
            "selected_route_source": "instruction-analysis",
            "primary_route_id": "",
            "secondary_route_id": None,
            "route_slice_template": None,
            "required_contract_fields": ["task_instruction", "instruction_analysis"],
            "forbidden_by_default": ["execution before instruction analysis"],
            "optional_skills": list(COMMON_OPTIONAL_SKILLS),
            "conditional_pending_skills": [],
            "not_applicable_skills": [],
            "required_route_skills": list(BUILT_IN_EXECUTION_SKILLS),
            "execution_gate": "instruction-analysis-required",
            "verification_gate": "not_applicable",
            "default_auto_continue_mode": "manual-step",
            "can_write_by_default": False,
            "can_commit_by_default": False,
            "can_push_by_default": False,
            "write_capable": False,
            "supervisor_requested": bool(supervisor_requested),
            "worker_mode_required": bool(supervisor_requested),
            "worker_cohort_required": bool(supervisor_requested),
            "solo_execution_allowed": not bool(supervisor_requested),
            "supervisor_worker_gate_status": "manual-launch-required" if supervisor_requested else "not-required",
            "evidence_requirements": [],
            "approval_gates": ["instruction analysis required"],
            "blocked_actions": ["execution before instruction analysis", "commit", "push"],
            "public_menu_count": 0,
            "habit_profile_hint": "none",
            "habit_profile_reason": "instruction analysis phase does not spawn agents",
            "decomposition_plan": _decomposition_plan("", None),
            **_wizard_lifecycle_fields(),
        }
        result.update(_supervisor_gate(bool(supervisor_requested)))
        _refresh_route_module_fields(result)
        return result

    shape = _shape(primary)
    secondary_route_id = None
    if primary == "healthcheck" and healthcheck_mode:
        secondary_route_id = HEALTHCHECK_SECONDARY.get(healthcheck_mode)
        if secondary_route_id is None:
            return _base_result(
                status="invalid",
                label=label,
                primary=primary,
                supervisor_requested=supervisor_requested,
                route_shape=shape,
                user_text=user_text,
                task_intent=task_intent,
            )
    elif primary == "large-playdown":
        secondary_route_id = "large-playdown.managed"
    test_cochange_secondary = _test_cochange_secondary_route(primary, user_text, task_intent)
    if test_cochange_secondary and secondary_route_id != "large-playdown.plan-only":
        secondary_route_id = test_cochange_secondary
    diagram_secondary = _diagram_secondary_route(primary, user_text, task_intent)
    if diagram_secondary:
        secondary_route_id = diagram_secondary
    return _base_result(
        status="ok",
        label=label,
        primary=primary,
        supervisor_requested=supervisor_requested,
        route_shape=shape,
        secondary_route_id=secondary_route_id,
        user_text=user_text,
        task_intent=task_intent,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Resolve deterministic wuyong-task-wizard routing")
    parser.add_argument("--user-text", default="")
    parser.add_argument("--selected-menu-item", default=None)
    parser.add_argument("--supervisor-requested", action="store_true")
    parser.add_argument("--task-no", default=None)
    parser.add_argument("--healthcheck-mode", choices=tuple(HEALTHCHECK_SECONDARY), default=None)
    parser.add_argument("--task-intent", default=None)
    parser.add_argument("--scaffold-authorized", action="store_true")
    parser.add_argument("--formal-execution-confirmed", action="store_true")
    parser.add_argument("--worktree-authorized", action="store_true")
    parser.add_argument("--publish-authorized", action="store_true")
    args = parser.parse_args()
    print(json.dumps(decide_route(**vars(args)), ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
