#!/usr/bin/env python3
"""Deterministic metadata-only routing for the strong-model task wizard."""

from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
import re
import sys
from typing import Any


PUBLIC_MENU_BRANCHES: dict[int, tuple[str, str]] = {}
DEFAULT_USER_INTERACTIONS = 0
MAX_USER_INTERACTIONS_PER_TASK = 10
DECISION_POLICY = {
    "evidence_first": True,
    "dominant_safe_option": "auto_resolve",
    "business_or_risk_decision": "ask_user",
    "technical_choice": "agent_decides",
    "duplicate_decision": "reuse_existing",
}
ROUTE_TEMPLATE_BRANCHES = {
    "healthcheck": "healthcheck",
    "bugfix": "bugfix",
    "code-analysis": "code-analysis",
    "small-task": "small-task",
    "large-playdown": "large-playdown",
    "takeover": "takeover",
}
REMOVED_PUBLIC_MENU_ITEMS = {
    1: ("健康检查", "healthcheck"),
    2: ("修 bug", "bugfix"),
    3: ("分析代码", "code-analysis"),
    4: ("开发小项目 / 小任务", "small-task"),
    5: ("开发大项目 / 长任务", "large-playdown"),
    6: ("承接已有 Codex / 无上下文任务", "takeover"),
    7: ("创建 agent 友好的新项目", "new-project.agent-friendly"),
    8: ("提交并 push 当前工程与知识库", "publish.push"),
}

MODEL_METADATA = {
    "minimum_model_class": "strong-agentic-coding-model",
    "optimized_for": ["gpt-5.6-sol", "stronger-successor-models"],
    "weak_model_compatibility": "best-effort",
}
RETIRED_PROVIDER_WORD = "super" + "powers"
RETIRED_PROVIDER_DISPLAY = "Super" + "powers"
LEGACY_PROVIDER_NOTICE = (
    f"{RETIRED_PROVIDER_DISPLAY} 支持已移除，本任务使用 Wizard 内建的严格工程规则执行。"
)

ROUTE_SHAPES: dict[str, dict[str, Any]] = {
    "healthcheck": {
        "route_slice_template": "healthcheck-slice",
        "required_contract_fields": ["healthcheck_mode", "target_platform", "verification_command"],
        "forbidden_by_default": ["write business code", "PASS without command evidence"],
        "optional_modules": ["wuyong-skill-auditor"],
        "verification_gate": "Healthcheck Result Matrix",
        "write_capable": False,
    },
    "bugfix": {
        "route_slice_template": "bugfix-slice",
        "required_contract_fields": ["failure_signal", "minimal_fix_scope", "verification_command"],
        "forbidden_by_default": [
            "broad refactor",
            "dependency update",
            "unrelated cleanup",
            "done without regression evidence",
        ],
        "optional_modules": [],
        "verification_gate": "regression-verification-required",
        "write_capable": True,
    },
    "code-analysis": {
        "route_slice_template": "readonly-analysis-slice",
        "required_contract_fields": ["analysis_target", "allowed_reads", "primary_output"],
        "forbidden_by_default": ["code modification", "destructive command", "knowledge write"],
        "optional_modules": [],
        "verification_gate": "static-review-or-report-completeness",
        "write_capable": False,
    },
    "small-task": {
        "route_slice_template": "vertical-slice",
        "required_contract_fields": ["primary_goal", "primary_output", "verification_command"],
        "forbidden_by_default": ["unrelated change", "done without verification"],
        "optional_modules": [],
        "verification_gate": "verification-command-required",
        "write_capable": True,
    },
    "large-playdown": {
        "route_slice_template": "playdown-plan-slice",
        "required_contract_fields": ["goal", "affected_areas", "verification", "risks"],
        "forbidden_by_default": [
            "parallel writes without path ownership",
            "worker result treated as verification",
            "commit",
            "push",
        ],
        "optional_modules": ["wuyong-runtime-foundation"],
        "verification_gate": "managed-workflow-verification",
        "write_capable": True,
    },
    "takeover": {
        "route_slice_template": "takeover-readonly-slice",
        "required_contract_fields": ["freeze_status", "allowed_reads", "takeover_report"],
        "forbidden_by_default": ["continue before facts", "delete", "reset", "clean", "commit", "push"],
        "optional_modules": [],
        "verification_gate": "takeover-report-review",
        "write_capable": False,
    },
}
EXPLICIT_REQUEST_ROUTES: dict[str, dict[str, Any]] = {
    "project-init": {
        "route_slice_template": "project-init-slice",
        "required_contract_fields": [
            "project_root",
            "project_mode",
            "task_init_action",
            "write_authorizations",
            "validation_command",
        ],
        "forbidden_by_default": [
            "product source modification",
            "dependency installation",
            "git init",
            "branch creation",
            "commit",
            "push",
        ],
        "optional_modules": ["wuyong-task-init"],
        "verification_gate": "project-init-validation-command",
        "write_capable": True,
        "explicit_request_required": True,
    },
    "new-project.agent-friendly": {
        "route_slice_template": "agent-friendly-project-slice",
        "required_contract_fields": ["target_directory", "file_scope", "validation_command"],
        "forbidden_by_default": ["overwrite existing files", "git init", "commit", "push", "PR creation"],
        "optional_modules": [],
        "verification_gate": "scaffold-validation-command",
        "write_capable": True,
        "explicit_request_required": True,
    },
    "publish.push": {
        "route_slice_template": "publish-package-slice",
        "required_contract_fields": [
            "commit_package",
            "files_to_stage",
            "verification_evidence",
            "human_ownership_review",
            "no_force_push",
        ],
        "forbidden_by_default": [
            "commit",
            "push",
            "force push",
            "PR creation",
            "raw ARTIFACT_ROOT",
        ],
        "optional_modules": ["wuyong-codereview"],
        "verification_gate": "Verification Gate + Human Ownership Gate",
        "write_capable": True,
        "explicit_request_required": True,
    },
}
NON_MENU_ROUTES = dict(EXPLICIT_REQUEST_ROUTES)

HEALTHCHECK_SECONDARY = {
    "quick": "healthcheck.quick",
    "current-install": "healthcheck.current-install",
    "full": "healthcheck.full",
    "full-install": "healthcheck.full-install",
}
WORKFLOW_EXPLICIT_TERMS = (
    "$wuyong-workflow-runtime",
    "$wuyong-loop-task",
    "workflow runtime",
    "bounded loop",
)
PERSISTENCE_TERMS = (
    "保存任务上下文",
    "保存上下文",
    "持久化任务",
    "跨会话恢复",
    "persist task context",
    "save task context",
)
ENGINEERING_WRITE_TERMS = (
    "修改",
    "修复",
    "实现",
    "开发",
    "重构",
    "优化",
    "更新",
    "删除冗余代码",
    "补充测试",
    "改造",
    "fix",
    "implement",
    "develop",
    "refactor",
    "optimize",
    "update",
)
HIGH_RISK_TERMS = (
    "仓库外",
    "生产环境",
    "production",
    "不可逆",
    "irreversible",
    "删除用户数据",
    "delete user data",
    "凭据",
    "密码",
    "系统级配置",
    "system configuration",
    "付费服务",
    "paid service",
)
FORCE_PUSH_TERMS = ("force push", "force-push", "git push -f", "git push --force", "强制 push", "强推")
PR_CREATE_REQUEST_RE = re.compile(
    r"(?:创建|新建|发起|提交)\s*(?:一个)?\s*(?:PR|Pull\s+Request|拉取请求)"
    r"|\b(?:create|open|raise)\s+(?:a\s+)?(?:PR|pull\s+request)\b",
    re.IGNORECASE,
)
GIT_PUSH_COMMAND_RE = re.compile(
    r"\bgit\s+push\b(?P<arguments>[^\r\n;&|]*)",
    re.IGNORECASE,
)
GIT_PUSH_FORCE_FLAG_RE = re.compile(
    r"(?<!\S)(?:--force(?:-with-lease|-if-includes)?(?:=\S*)?|-[A-Za-z]*f[A-Za-z]*)"
    r"(?=$|\s|[，,。；;])",
    re.IGNORECASE,
)
GIT_PUSH_FORCE_REFSPEC_RE = re.compile(r"(?<!\S)\+[^\s，,。；;]+")
PUBLISH_ROUTE_INTENTS = {"publish.push", "push", "commit", "commit-and-push"}
SCAFFOLD_TERMS = ("agent 友好", "agent-friendly", "scaffold", "创建新项目")
PROJECT_INIT_INTENTS = {
    "project-init",
    "project-init.initialize",
    "project-init.refresh",
    "project-init.validate",
}
PROJECT_INIT_SCOPE_TERMS = (
    "项目画像",
    "工程画像",
    "项目基线",
    "工程基线",
    "开发基线",
    "项目级约束",
    "开发约束",
    "agent 开发体系",
    "agent 开发资料",
    "工程资料",
    "命令目录",
    "验证配置",
    "project profile",
    "project baseline",
    "project constraints",
    "agent development system",
)
PROJECT_INIT_ACTION_TERMS = (
    "初始化",
    "建立",
    "补齐",
    "补全",
    "刷新",
    "更新基线",
    "检查",
    "校验",
    "是否过期",
    "initialize",
    "bootstrap",
    "create",
    "set up",
    "refresh",
    "check",
    "validate",
    "stale",
    "outdated",
)
PROJECT_INIT_NEGATIVE_TERMS = (
    "不初始化",
    "不要初始化",
    "无需初始化",
    "不用初始化",
    "do not initialize",
    "without project initialization",
)
PROJECT_INIT_REFRESH_TERMS = (
    "刷新",
    "更新基线",
    "重新生成项目画像",
    "refresh",
)
PROJECT_INIT_VALIDATE_TERMS = (
    "检查",
    "校验",
    "验证项目资料",
    "是否过期",
    "新鲜度",
    "validate",
    "check",
    "freshness",
    "stale",
    "outdated",
)
GREENFIELD_PROJECT_TERMS = (
    "新项目",
    "新工程",
    "新的 agent",
    "新的 codex",
    "空项目",
    "空目录",
    "从零",
    "greenfield",
    "new project",
    "new repository",
)
EXISTING_PROJECT_TERMS = (
    "当前仓库",
    "当前项目",
    "当前工程",
    "现有项目",
    "已有项目",
    "存量项目",
    "现有工程",
    "已有工程",
    "existing project",
    "existing repository",
)
AGENT_PROJECT_TERMS = (
    "agent",
    "codex",
    "ai 开发",
    "ai 工程",
)
CODE_MAP_TERMS = (
    "$wuyong-code-map",
    "wuyong-code-map",
    "代码地图",
    "代码图谱",
    "code map",
)
BUSINESS_MAP_TERMS = (
    "$wuyong-business-map",
    "wuyong-business-map",
    "业务知识库",
    "业务知识",
    "背景知识",
    "business map",
    "business knowledge",
)
TEST_EVIDENCE_TERMS = (
    "补测试",
    "补充测试",
    "回归测试",
    "测试共变更",
    "test co-change",
    "regression test",
    "source/test mapping",
)
DIAGRAM_TERMS = ("流程图", "架构图", "调用链图", "mermaid", "diagram")
PARALLEL_TERMS = (
    "多 agents",
    "多agents",
    "多 agent",
    "并行 agent",
    "并发 agent",
    "parallel agents",
    "subagents",
)
HARD_REAL_PARALLEL_TERMS = (
    "必须真实并行",
    "真实并行，否则",
    "必须使用真实子 agent",
    "must use real subagents",
    "real parallel required",
)
LEGACY_PROVIDER_TERMS = (
    f"使用 {RETIRED_PROVIDER_WORD}",
    f"use {RETIRED_PROVIDER_WORD}",
    f"${RETIRED_PROVIDER_WORD}:",
)
COMMIT_ACTION_RE = re.compile(r"提交|\b(?:git\s+)?commit\b", re.IGNORECASE)
PUSH_ACTION_RE = re.compile(r"推送|\b(?:git\s+)?push\b", re.IGNORECASE)
READONLY_GIT_CONTEXT_RE = re.compile(
    r"分析|解释|说明|排查|诊断|调查|查看|读取|检查|为什么|原因|失败|报错|"
    r"日志|记录|历史|状态|是否|能否|应该|命令含义|文档|示例|提及|"
    r"\b(?:analy[sz]e|explain|investigate|diagnose|why|reason|failed|failure|"
    r"error|log|view|read|inspect|check|history|status|should|can|could|would|"
    r"meaning|documentation|example|mention)\b",
    re.IGNORECASE,
)
EXPLICIT_ACTION_PREFIX_RE = re.compile(
    r"(?:请|执行|立即|现在|然后|随后|之后|再|重新|直接|后|"
    r"please|execute|run|now|then|after that|retry|re-run|and then)\s*"
    r"(?:执行\s*)?(?:git\s+)?$",
    re.IGNORECASE,
)
COMMIT_NEGATIVE_TERMS = (
    "不要提交",
    "不提交",
    "禁止提交",
    "不准提交",
    "无需提交",
    "不用提交",
    "不要 commit",
    "不 commit",
    "do not commit",
    "don't commit",
    "dont commit",
    "never commit",
    "no commit",
    "without commit",
    "只 push",
    "只推送",
    "push only",
    "only push",
)
PUSH_NEGATIVE_TERMS = (
    "不要 push",
    "不 push",
    "禁止 push",
    "不准 push",
    "无需 push",
    "不用 push",
    "不要推送",
    "不推送",
    "禁止推送",
    "不准推送",
    "do not push",
    "don't push",
    "dont push",
    "never push",
    "no push",
    "without push",
    "只 commit",
    "只提交",
    "commit only",
    "only commit",
)
BOTH_GIT_ACTIONS_NEGATED_RE = re.compile(
    r"(?:不要|禁止|不准|无需|不用|do not|don't|dont|never)\s*"
    r"(?:git\s+)?(?:commit|提交|push|推送)\s*"
    r"(?:和|或|或者|and|or|/)\s*(?:git\s+)?(?:commit|提交|push|推送)",
    re.IGNORECASE,
)
COMMIT_NEGATED_RE = re.compile(
    r"(?:不要|不|禁止|不准|无需|不用|不应该)\s*(?:git\s+)?(?:commit|提交)|"
    r"(?:do not|don't|dont|never|without|no)\s+(?:git\s+)?commit",
    re.IGNORECASE,
)
PUSH_NEGATED_RE = re.compile(
    r"(?:不要|不|禁止|不准|无需|不用|不应该)\s*(?:git\s+)?(?:push|推送)|"
    r"(?:do not|don't|dont|never|without|no)\s+(?:git\s+)?push",
    re.IGNORECASE,
)
COMMIT_ONLY_RE = re.compile(
    r"(?:只|only)\s*(?:git\s+)?(?:commit|提交)|"
    r"(?:git\s+)?(?:commit|提交)\s*(?:only|而已)",
    re.IGNORECASE,
)
PUSH_ONLY_RE = re.compile(
    r"(?:只|only)\s*(?:git\s+)?(?:push|推送)|"
    r"(?:git\s+)?(?:push|推送)\s*(?:only|而已)",
    re.IGNORECASE,
)

ROUTE_INFERENCE_TERMS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("takeover", ("承接", "接管", "恢复任务", "上个 codex", "resume", "takeover")),
    (
        "large-playdown",
        ("大项目", "长任务", "多阶段", "迁移", "跨模块重构", "large project", "multi-stage"),
    ),
    ("bugfix", ("修 bug", "bug", "报错", "复现", "失败", "修复", "异常", "fix")),
    (
        "code-analysis",
        ("分析代码", "分析仓库", "架构", "代码依赖", "接口", "数据流", "code map", "architecture"),
    ),
    ("healthcheck", ("健康检查", "自检", "healthcheck", "run_all_checks")),
    (
        "small-task",
        ("小任务", "小功能", "加一个", "开发一个", "实现", "补测试", "改一个", "small task", "small feature"),
    ),
)


def _contains_any(text: str, terms: tuple[str, ...]) -> bool:
    lowered = text.lower()
    return any(term.lower() in lowered for term in terms)


def _project_init_requested(text: str, task_intent: str | None) -> bool:
    if task_intent in PROJECT_INIT_INTENTS:
        return True
    if _contains_any(text, PROJECT_INIT_NEGATIVE_TERMS):
        return False
    if not _contains_any(text, PROJECT_INIT_ACTION_TERMS):
        return False
    if _contains_any(text, PROJECT_INIT_SCOPE_TERMS):
        return True
    project_context = _contains_any(
        text,
        GREENFIELD_PROJECT_TERMS + EXISTING_PROJECT_TERMS,
    )
    return project_context and (
        _contains_any(text, AGENT_PROJECT_TERMS)
        or bool(_domain_discoverable_skills(text, task_intent))
    )


def _project_init_action(text: str, task_intent: str | None) -> str:
    if task_intent == "project-init.refresh":
        return "refresh"
    if task_intent == "project-init.validate":
        return "validate"
    if task_intent == "project-init.initialize":
        return "initialize"
    if _contains_any(text, PROJECT_INIT_REFRESH_TERMS):
        return "refresh"
    if _contains_any(text, PROJECT_INIT_VALIDATE_TERMS):
        return "validate"
    return "initialize"


def _project_mode(text: str) -> str:
    if _contains_any(text, GREENFIELD_PROJECT_TERMS):
        return "greenfield-project"
    return "existing-project"


def _domain_discoverable_skills(text: str, task_intent: str | None) -> list[str]:
    joined = " ".join(part for part in (text, task_intent or "") if part)
    selected: list[str] = []
    if _contains_any(joined, CODE_MAP_TERMS):
        selected.append("wuyong-code-map")
    if _contains_any(joined, BUSINESS_MAP_TERMS):
        selected.append("wuyong-business-map")
    return selected


def _force_push_requested(text: str) -> bool:
    if _contains_any(text, FORCE_PUSH_TERMS):
        return True
    for match in GIT_PUSH_COMMAND_RE.finditer(text):
        arguments = match.group("arguments")
        if GIT_PUSH_FORCE_FLAG_RE.search(arguments):
            return True
        if GIT_PUSH_FORCE_REFSPEC_RE.search(arguments):
            return True
    return False


def _pr_creation_requested(text: str, task_intent: str | None) -> bool:
    return task_intent == "pr" or bool(PR_CREATE_REQUEST_RE.search(text))


def _unique(values: list[str]) -> list[str]:
    return list(dict.fromkeys(item for item in values if item))


_DECISION_GATE_MODULE: Any | None = None


def _load_decision_gate() -> Any:
    global _DECISION_GATE_MODULE
    if _DECISION_GATE_MODULE is not None:
        return _DECISION_GATE_MODULE
    gate_root = (
        Path(__file__).resolve().parent.parent
        / "wuyong-task-wizard"
        / "internal-runtime"
        / "decision-gate"
    )
    module_path = gate_root / "decision_gate.py"
    if str(gate_root) not in sys.path:
        sys.path.insert(0, str(gate_root))
    spec = importlib.util.spec_from_file_location(
        "wuyong_route_decision_gate",
        module_path,
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("Decision Gate module is unavailable")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    _DECISION_GATE_MODULE = module
    return module


def _decision_metadata(
    current_user_interactions: int = 0,
    *,
    repository_root: str | None = None,
    task_interaction_id: str | None = None,
    requires_user_answer: bool = False,
) -> dict[str, Any]:
    hint_present = bool(current_user_interactions)
    current = 0
    count_source = "untrusted_hint" if hint_present else "default"
    session_required = requires_user_answer
    task_bound = False
    if repository_root and task_interaction_id:
        try:
            state = _load_decision_gate().get_interaction_state(
                repository_root=Path(repository_root),
                task_interaction_id=task_interaction_id,
            )
        except (OSError, RuntimeError, ValueError):
            state = {}
        if state.get("task_interaction_id_bound") is True:
            current = int(state.get("interaction_count") or 0)
            count_source = str(state.get("count_source") or "default")
            session_required = bool(
                requires_user_answer or state.get("session_required")
            )
            task_bound = True
    return {
        "interaction_policy": {
            "default": DEFAULT_USER_INTERACTIONS,
            "maximum": MAX_USER_INTERACTIONS_PER_TASK,
            "current": current,
            "remaining": MAX_USER_INTERACTIONS_PER_TASK - current,
            "count_source": count_source,
            "session_required": session_required,
            "task_interaction_id_bound": task_bound,
        },
        "decision_policy": dict(DECISION_POLICY),
    }


def _legacy_provider_requested(text: str) -> bool:
    lowered = text.lower()
    if any(
        term in lowered
        for term in (
            f"不要使用 {RETIRED_PROVIDER_WORD}",
            f"不使用 {RETIRED_PROVIDER_WORD}",
            f"do not use {RETIRED_PROVIDER_WORD}",
            f"without {RETIRED_PROVIDER_WORD}",
        )
    ):
        return False
    return any(term in lowered for term in LEGACY_PROVIDER_TERMS)


def _text_action_authorized(text: str, action_re: re.Pattern[str]) -> bool:
    matches = list(action_re.finditer(text))
    if not matches:
        return False
    if not READONLY_GIT_CONTEXT_RE.search(text):
        return True
    for match in matches:
        prefix = text[max(0, match.start() - 32) : match.start()]
        if EXPLICIT_ACTION_PREFIX_RE.search(prefix):
            return True
    return False


def _publish_authorization(
    text: str,
    task_intent: str | None,
    *,
    publish_authorized: bool,
) -> tuple[bool, bool]:
    """Return separately authorized commit/push scopes.

    Direct imperative text is authorization for only the named action. The
    explicit gate can activate an intent-only publish route, but it cannot
    override a user negation or authorize force push.
    """

    lowered = text.lower()
    commit_authorized = _text_action_authorized(text, COMMIT_ACTION_RE)
    push_authorized = _text_action_authorized(text, PUSH_ACTION_RE)

    if publish_authorized:
        if task_intent in {"publish.push", "commit-and-push"}:
            commit_authorized = True
            push_authorized = True
        elif task_intent == "commit":
            commit_authorized = True
        elif task_intent == "push":
            push_authorized = True

    if BOTH_GIT_ACTIONS_NEGATED_RE.search(text):
        commit_authorized = False
        push_authorized = False
    if (
        any(term in lowered for term in COMMIT_NEGATIVE_TERMS)
        or COMMIT_NEGATED_RE.search(text)
        or PUSH_ONLY_RE.search(text)
    ):
        commit_authorized = False
    if (
        any(term in lowered for term in PUSH_NEGATIVE_TERMS)
        or PUSH_NEGATED_RE.search(text)
        or COMMIT_ONLY_RE.search(text)
    ):
        push_authorized = False
    if _force_push_requested(text):
        push_authorized = False
    return commit_authorized, push_authorized


def _risk_policy(
    text: str,
    *,
    task_intent: str | None,
    hard_parallel_blocked: bool,
) -> tuple[str, str | None]:
    if _pr_creation_requested(text, task_intent):
        return "block", "pull-request-creation-forbidden"
    if _force_push_requested(text):
        return "block", "force-push-forbidden"
    if hard_parallel_blocked:
        return "block", "real-subagent-hard-precondition-unavailable"
    if _contains_any(text, HIGH_RISK_TERMS):
        return "needs_user_decision", "high-risk-boundary"
    return "allow", None


def _testing_mode(primary: str, text: str) -> str:
    lowered = text.lower()
    if any(term in lowered for term in ("security", "auth", "oauth", "jwt", "rbac")) or any(
        term in text for term in ("安全", "认证", "权限")
    ):
        return "negative-case"
    if any(term in text for term in ("协议", "算法", "状态机", "兼容性")):
        return "tdd"
    if "迁移" in text or "migration" in lowered:
        return "migration-forward-boundary-rollback"
    if any(term in lowered for term in (".md", "readme", "documentation")) or "文档" in text:
        return "documentation-validation"
    if any(term in text for term in ("视觉", "界面", "UI")):
        return "render-e2e-or-human-acceptance"
    if any(term in text for term in ("硬件", "设备")):
        return "integration-smoke-or-hil"
    if any(term in text for term in ("配置", "构建")):
        return "build-startup-or-parse"
    if primary == "bugfix":
        return "regression"
    if primary in {"small-task", "large-playdown"}:
        return "behavior"
    return "verify"


def _review_mode(primary: str, text: str) -> str:
    lowered = text.lower()
    independent = (
        primary == "publish.push"
        or any(term in text for term in ("公共接口", "协议", "持久化格式", "并发", "资源生命周期", "数据迁移", "跨模块重构"))
        or any(term in lowered for term in ("security", "auth", "permission", "public api"))
        or "独立 review" in lowered
    )
    return "independent" if independent else "self"


def _managed_workflow_required(primary: str, text: str, task_intent: str | None) -> bool:
    return bool(
        primary in {"large-playdown", "task-context.resume"}
        or task_intent in {"workflow-runtime", "bounded-loop", "workflow-state-resume"}
        or _contains_any(text, WORKFLOW_EXPLICIT_TERMS)
        or _contains_any(text, PERSISTENCE_TERMS)
    )


def _infer_primary(text: str, task_intent: str | None) -> str | None:
    if task_intent in ROUTE_TEMPLATE_BRANCHES:
        return str(task_intent)
    joined = " ".join(part for part in (text, task_intent or "") if part)
    for route, terms in ROUTE_INFERENCE_TERMS:
        if _contains_any(joined, terms):
            return route
    if _contains_any(joined, TEST_EVIDENCE_TERMS):
        return "small-task"
    if _contains_any(joined, DIAGRAM_TERMS):
        return "code-analysis"
    domain_skills = _domain_discoverable_skills(text, task_intent)
    if domain_skills == ["wuyong-code-map"]:
        return "code-analysis"
    if domain_skills:
        return "small-task"
    return None


def _explicit_route(
    text: str,
    task_intent: str | None,
    *,
    publish_authorized: bool,
) -> str | None:
    joined = " ".join(part for part in (text, task_intent or "") if part)
    commit_authorized, push_authorized = _publish_authorization(
        text,
        task_intent,
        publish_authorized=publish_authorized,
    )
    if (
        _pr_creation_requested(joined, task_intent)
        or
        commit_authorized
        or push_authorized
        or _force_push_requested(text)
    ):
        return "publish.push"
    if _project_init_requested(text, task_intent):
        return "project-init"
    if task_intent in {"new-project.agent-friendly", "scaffold"} or _contains_any(
        joined, SCAFFOLD_TERMS
    ):
        return "new-project.agent-friendly"
    return None


def _removed_menu_item(selected_menu_item: str | int | None, text: str) -> int | None:
    value = str(selected_menu_item).strip() if selected_menu_item is not None else text.strip()
    if value.isdigit() and int(value) in REMOVED_PUBLIC_MENU_ITEMS:
        return int(value)
    for item, (label, route) in REMOVED_PUBLIC_MENU_ITEMS.items():
        if value in {label, route}:
            return item
    return None


def _route_result(
    *,
    primary: str,
    shape: dict[str, Any],
    user_text: str,
    task_intent: str | None,
    supervisor_requested: bool,
    worktree_authorized: bool,
    publish_authorized: bool,
    real_subagent_available: bool | None,
    current_user_interactions: int,
    repository_root: str | None,
    task_interaction_id: str | None,
    secondary_route_id: str | None = None,
) -> dict[str, Any]:
    managed = _managed_workflow_required(primary, user_text, task_intent)
    task_init_action = (
        _project_init_action(user_text, task_intent)
        if primary == "project-init"
        else None
    )
    parallel_requested = _contains_any(user_text, PARALLEL_TERMS)
    hard_parallel = _contains_any(user_text, HARD_REAL_PARALLEL_TERMS)
    hard_parallel_blocked = hard_parallel and real_subagent_available is not True
    risk_decision, risk_reason = _risk_policy(
        user_text,
        task_intent=task_intent,
        hard_parallel_blocked=hard_parallel_blocked,
    )
    engineering_write = bool(shape.get("write_capable")) and (
        task_intent in {"bugfix", "small-task", "large-playdown", "feature", "refactor"}
        or _contains_any(user_text, ENGINEERING_WRITE_TERMS)
        or primary in EXPLICIT_REQUEST_ROUTES
    )
    if task_init_action == "validate":
        engineering_write = False
    if risk_decision != "allow":
        engineering_write = False
    commit_authorized, push_authorized = _publish_authorization(
        user_text,
        task_intent,
        publish_authorized=publish_authorized,
    )
    if primary != "publish.push":
        commit_authorized = push_authorized = False

    delegation = "parallel-independent" if parallel_requested else "single-agent"
    if parallel_requested and real_subagent_available is False and not hard_parallel:
        delegation = "single-agent"
    isolation = "worktree" if worktree_authorized else "current-workspace"
    required_skills = ["wuyong-workflow-runtime"] if managed else []
    optional_modules = list(shape.get("optional_modules", []))
    if managed and "wuyong-runtime-foundation" not in optional_modules:
        optional_modules.append("wuyong-runtime-foundation")
    if secondary_route_id == "execution.test-evidence":
        optional_modules.append("wizard-test-evidence")
    if secondary_route_id and secondary_route_id.endswith(".diagram"):
        optional_modules.append("wuyong-diagram-designer")

    status = risk_decision if risk_decision != "allow" else "ok"
    blocked_actions = list(shape.get("forbidden_by_default", []))
    blocked_actions.append("PR creation")
    if risk_reason:
        blocked_actions.append(risk_reason)
    if primary == "publish.push":
        if commit_authorized:
            blocked_actions = [item for item in blocked_actions if item != "commit"]
        if push_authorized:
            blocked_actions = [item for item in blocked_actions if item != "push"]
        blocked_actions.append("force push")

    legacy_provider = _legacy_provider_requested(user_text)
    result = {
        "status": status,
        "selected_route_source": (
            "explicit-optional-route"
            if primary in EXPLICIT_REQUEST_ROUTES
            else "instruction-analysis"
        ),
        "primary_route_id": primary,
        "secondary_route_id": secondary_route_id,
        "route_slice_template": shape["route_slice_template"],
        "required_contract_fields": list(shape["required_contract_fields"]),
        "required_route_skills": required_skills,
        "optional_modules": _unique(optional_modules),
        "conditional_pending_modules": [],
        "optional_discoverable_skills": (
            []
            if primary == "project-init"
            else _domain_discoverable_skills(user_text, task_intent)
        ),
        "builtin_modules": [],
        "execution_mode": "managed-workflow" if managed else "direct-execution",
        "workflow_control_required": managed,
        "workflow_control_gate_status": (
            "pending-admission" if managed else "not-required-direct-execution"
        ),
        "task_persistence_required": managed,
        "runtime_artifacts": "project-local-on-admission" if managed else "none",
        "startup_references_loaded": 0,
        "plan_output_required": False,
        "plan_visibility": "internal-by-default",
        "default_user_confirmations": 0,
        "additional_user_confirmation_required": risk_decision == "needs_user_decision",
        "user_confirmation": "only-for-material-business-or-risk-decision",
        "can_write_by_default": engineering_write,
        "can_commit_by_default": commit_authorized,
        "can_push_by_default": push_authorized,
        "git_write_authorization": {
            "publish_gate": bool(publish_authorized),
            "commit": commit_authorized,
            "push": push_authorized,
            "force_push": False,
            "pr_creation": False,
            "new_branch_creation": "explicit-current-user-instruction-only",
            "branch_creation_question": "forbidden",
        },
        "authorization_source": "explicit-user-engineering-request",
        "authorization_scope": "current-repository-only",
        "policy_decision": {
            "decision": risk_decision,
            "authorization_source": "explicit-user-engineering-request",
            "scope": "current-repository-only",
            **({"reason": risk_reason} if risk_reason else {}),
        },
        "execution_decision": {
            "mode": "managed" if managed else "direct",
            "isolation": isolation,
            "delegation": delegation,
            "delegation_fallback": (
                "block"
                if hard_parallel
                else "single-agent-when-real-subagent-unavailable"
            ),
            "testing": _testing_mode(primary, user_text),
            "review": _review_mode(primary, user_text),
        },
        "verification_gate": shape["verification_gate"],
        "verification_result": "unverified",
        "evidence_requirements": [shape["verification_gate"]],
        "blocked_actions": _unique(blocked_actions),
        "permanently_forbidden_actions": ["force push", "PR creation"],
        "forbidden_by_default": list(shape.get("forbidden_by_default", [])),
        "public_menu_count": 0,
        "menu_status": "not_applicable_menu_removed",
        "supervisor_requested": bool(supervisor_requested),
        "supervisor_compatibility_status": (
            "blocked-control-plane-removed" if supervisor_requested else "not-requested"
        ),
        "worker_mode_required": False,
        "worker_cohort_required": False,
        "solo_execution_allowed": True,
        "supervisor_worker_gate_status": "not-required",
        "legacy_request": RETIRED_PROVIDER_WORD if legacy_provider else None,
        "normalized_to": "wizard-strict-execution" if legacy_provider else None,
        "external_provider_called": False,
        "legacy_notice": LEGACY_PROVIDER_NOTICE if legacy_provider else None,
        **(
            {
                "internal_module": "wuyong-task-init",
                "task_init_action": task_init_action,
                "project_mode": _project_mode(user_text),
            }
            if primary == "project-init"
            else {}
        ),
        **_decision_metadata(
            current_user_interactions,
            repository_root=repository_root,
            task_interaction_id=task_interaction_id,
            requires_user_answer=(
                risk_decision == "needs_user_decision"
            ),
        ),
        **MODEL_METADATA,
    }
    if secondary_route_id == "execution.test-evidence":
        result["evidence_requirements"] = _unique(
            result["evidence_requirements"]
            + [
                "project-native test structure discovery",
                "source/test mapping",
                "verification command output and exit code or waived_by_user",
            ]
        )
    if parallel_requested:
        result["delegation_evidence_fields"] = [
            "work_unit_id",
            "owned_paths",
            "dependencies",
            "acceptance",
            "assignment_id",
            "runtime_agent_id_or_spawn_call_id",
            "status",
            "result_reference",
        ]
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
    real_subagent_available: bool | None = None,
    current_user_interactions: int = DEFAULT_USER_INTERACTIONS,
    repository_root: str | None = None,
    task_interaction_id: str | None = None,
) -> dict[str, Any]:
    del scaffold_authorized, formal_execution_confirmed
    legacy_item = _removed_menu_item(selected_menu_item, user_text)
    if legacy_item is not None:
        label, route = REMOVED_PUBLIC_MENU_ITEMS[legacy_item]
        return {
            "status": "menu-removed",
            "selected_route_source": "removed-public-menu",
            "removed_menu_label": label,
            "removed_primary_route_id": route,
            "primary_route_id": "",
            "public_menu_count": 0,
            "menu_status": "not_applicable_menu_removed",
            "startup_references_loaded": 0,
            "plan_output_required": False,
            "default_user_confirmations": 0,
            "external_provider_called": False,
            "can_commit_by_default": False,
            "can_push_by_default": False,
            "permanently_forbidden_actions": ["force push", "PR creation"],
            "git_write_authorization": {
                "publish_gate": bool(publish_authorized),
                "commit": False,
                "push": False,
                "force_push": False,
                "pr_creation": False,
                "new_branch_creation": "explicit-current-user-instruction-only",
                "branch_creation_question": "forbidden",
            },
            **_decision_metadata(
                current_user_interactions,
                repository_root=repository_root,
                task_interaction_id=task_interaction_id,
            ),
            **MODEL_METADATA,
        }

    explicit = _explicit_route(
        user_text,
        task_intent,
        publish_authorized=publish_authorized,
    )
    primary = explicit
    if task_no and not primary:
        primary = "task-context.resume"
        shape = {
            "route_slice_template": "resume-slice",
            "required_contract_fields": ["task_no", "resume_load_plan", "lease_status"],
            "forbidden_by_default": ["implementation before resume gate", "commit", "push"],
            "optional_modules": ["wuyong-runtime-foundation"],
            "verification_gate": "Resume Verification Gate",
            "write_capable": False,
        }
    else:
        primary = primary or _infer_primary(user_text, task_intent)
        shape = (
            EXPLICIT_REQUEST_ROUTES.get(primary or "")
            or ROUTE_SHAPES.get(primary or "")
        )

    if not primary or shape is None:
        legacy_provider = _legacy_provider_requested(user_text)
        return {
            "status": "needs-instruction-analysis",
            "selected_route_source": "instruction-analysis",
            "primary_route_id": "",
            "required_contract_fields": ["task_instruction", "instruction_analysis"],
            "required_route_skills": [],
            "optional_modules": [],
            "builtin_modules": [],
            "execution_mode": "direct-execution",
            "workflow_control_required": False,
            "task_persistence_required": False,
            "runtime_artifacts": "none",
            "startup_references_loaded": 0,
            "plan_output_required": False,
            "plan_visibility": "internal-by-default",
            "default_user_confirmations": 0,
            "additional_user_confirmation_required": False,
            "verification_result": "unverified",
            "public_menu_count": 0,
            "menu_status": "not_applicable_menu_removed",
            "external_provider_called": False,
            "can_commit_by_default": False,
            "can_push_by_default": False,
            "permanently_forbidden_actions": ["force push", "PR creation"],
            "git_write_authorization": {
                "publish_gate": bool(publish_authorized),
                "commit": False,
                "push": False,
                "force_push": False,
                "pr_creation": False,
                "new_branch_creation": "explicit-current-user-instruction-only",
                "branch_creation_question": "forbidden",
            },
            "legacy_request": RETIRED_PROVIDER_WORD if legacy_provider else None,
            "normalized_to": "wizard-strict-execution" if legacy_provider else None,
            "legacy_notice": LEGACY_PROVIDER_NOTICE if legacy_provider else None,
            **_decision_metadata(
                current_user_interactions,
                repository_root=repository_root,
                task_interaction_id=task_interaction_id,
            ),
            **MODEL_METADATA,
        }

    secondary: str | None = None
    if primary == "healthcheck" and healthcheck_mode:
        secondary = HEALTHCHECK_SECONDARY.get(healthcheck_mode)
        if secondary is None:
            return {
                "status": "invalid",
                "primary_route_id": primary,
                **_decision_metadata(
                    current_user_interactions,
                    repository_root=repository_root,
                    task_interaction_id=task_interaction_id,
                ),
                **MODEL_METADATA,
            }
    elif primary == "large-playdown":
        secondary = "large-playdown.managed"
    if _contains_any(" ".join((user_text, task_intent or "")), TEST_EVIDENCE_TERMS):
        secondary = "execution.test-evidence"
    if _contains_any(" ".join((user_text, task_intent or "")), DIAGRAM_TERMS):
        secondary = f"{primary}.diagram"

    return _route_result(
        primary=primary,
        shape=shape,
        user_text=user_text,
        task_intent=task_intent,
        supervisor_requested=supervisor_requested,
        worktree_authorized=worktree_authorized,
        publish_authorized=publish_authorized,
        real_subagent_available=real_subagent_available,
        current_user_interactions=current_user_interactions,
        repository_root=repository_root,
        task_interaction_id=task_interaction_id,
        secondary_route_id=secondary,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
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
    parser.add_argument("--real-subagent-available", action="store_true", default=None)
    parser.add_argument(
        "--current-user-interactions",
        type=int,
        default=DEFAULT_USER_INTERACTIONS,
    )
    parser.add_argument("--repository-root")
    parser.add_argument("--task-interaction-id")
    args = parser.parse_args()
    print(json.dumps(decide_route(**vars(args)), ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
