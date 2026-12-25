#!/usr/bin/env python3
"""Deterministic metadata-only routing for the strong-model task wizard."""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
from pathlib import Path
import re
from typing import Any, Mapping


PUBLIC_MENU_BRANCHES: dict[int, tuple[str, str]] = {}
DEFAULT_USER_INTERACTIONS = 0
MAX_USER_INTERACTIONS_PER_TASK = 10
DELEGATION_POLICY = "opportunistic-safe-fanout"
EARLY_FANOUT_CHECKPOINT = "post-initial-scope-pre-deep-discovery"
EARLY_OPPORTUNITY_ACTION = "identify-eligible-helper-then-spawn"
MAX_CONCURRENT_AGENTS = 5
MAIN_AGENT_SLOTS = 1
MAX_CONCURRENT_HELPERS = MAX_CONCURRENT_AGENTS - MAIN_AGENT_SLOTS
MINIMUM_USEFUL_PARALLEL_OPPORTUNITIES = 1
MINIMUM_NONTRIVIAL_HELPERS = 1
HOST_HELPER_TOOL_BINDINGS = {
    "codex": "spawn_agent (load with tool_search when deferred)",
    "claude-code": "Agent",
    "gemini-cli": "same-name subagent tool, e.g. codebase_investigator",
    "antigravity": "invoke_subagent",
}
WIZARD_SESSION_RETENTION = 3
WIZARD_SESSION_PERSISTENCE = {
    "required": False,
    "schema_version": "wuyong-wizard-session/v1",
    "working_directory_rooted": True,
    "context_root": "codex_context/wizard-sessions",
    "artifact_root": "codex_artifact/wizard-sessions",
    "retention_count": WIZARD_SESSION_RETENTION,
    "retention_order": "created_at_then_session_id_oldest_first",
    "managed_workflow_state_separate": True,
    "failure_action": "disable_session_store_and_continue",
    "checkpoint_trigger": "every_completed_task_node",
    "checkpoint_command": "node-complete",
    "checkpoint_owner": "wizard_host",
    "default_max_context_bytes": 10485760,
    "task_isolation": "session_id",
}
AGENT_CONTEXT_ENTRYPOINT = (
    "wuyong-task-wizard/internal-runtime/agent-context/"
    "agent_context_source_adapter.py.source"
)
AGENT_CONTEXT_MAIN_MAX_TOKENS = 1000
AGENT_CONTEXT_HELPER_MAX_TOKENS = 500
AGENT_CONTEXT_BUSINESS_TERMS = (
    "business rule", "business workflow", "business behavior", "domain model",
    "business semantics", "业务规则", "业务流程", "业务行为", "业务语义",
    "领域模型", "领域对象", "用户行为",
)
AGENT_CONTEXT_IMPLEMENTATION_TERMS = (
    "bug", "fix", "implement", "refactor", "source code", "codebase",
    "function", "class", "api", "module dependency", "call graph",
    "修复", "实现", "重构", "源码", "代码库", "函数", "类", "接口",
    "模块依赖", "调用关系",
)
AGENT_CONTEXT_KNOWLEDGE_TERMS = (
    "standard", "protocol", "regulation", "compliance", "industry rule",
    "interoperability", "business correctness", "标准", "协议", "法规",
    "合规要求", "合规检查", "合规性", "行业规则", "互操作", "业务正确性",
)
DECISION_POLICY = {
    "ordinary_engineering_question": "model_decides",
    "genuine_business_ambiguity": "ask_user",
    "technical_choice": "agent_decides",
    "solution_discussion_basis": "evidence_over_user_agreement",
    "unsupported_user_premise": "challenge_with_evidence",
    "better_supported_alternative": "recommend_with_tradeoffs",
    "material_counterevidence": "must_report",
    "sycophancy": "forbidden",
    "user_goal_boundary": (
        "preserve_requested_outcome_unless_ambiguous_unsafe_or_unauthorized"
    ),
    "persistent_session": False,
}
DIRECT_ROUTE_IDS = {"healthcheck", "bugfix", "code-analysis", "direct-task", "takeover"}
SUPPORTED_HOSTS = ("codex", "claude-code", "gemini")
HOST_ENV_SIGNALS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("gemini", ("ANTIGRAVITY_CLI", "GEMINI_CLI", "GEMINI_CLI_HOME")),
    ("claude-code", ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CONFIG_DIR")),
    ("codex", ("CODEX_SANDBOX", "CODEX_THREAD_ID", "CODEX_CI", "CODEX_HOME")),
)
MODEL_METADATA = {
    "minimum_model_class": "strong-agentic-coding-model",
    "optimized_for": [
        "gpt-5.6-sol",
        "claude-opus",
        "gemini",
        "stronger-successor-models",
    ],
    "supported_hosts": list(SUPPORTED_HOSTS),
    "weak_model_compatibility": "best-effort",
}
RETIRED_PROVIDER_WORD = "super" + "powers"
RETIRED_PROVIDER_DISPLAY = "Super" + "powers"
LEGACY_PROVIDER_NOTICE = (
    f"{RETIRED_PROVIDER_DISPLAY} 支持已移除，本任务使用 Wizard 内建的严格工程规则执行。"
)
_SCRIPT_DIR = Path(__file__).resolve().parent
_WIZARD_ROOT = (
    _SCRIPT_DIR.parent
    if _SCRIPT_DIR.parent.name == "wuyong-task-wizard"
    else _SCRIPT_DIR.parent / "wuyong-task-wizard"
)
INDEPENDENT_REVIEW_POLICY_PATH = (
    _WIZARD_ROOT
    / "internal-modules"
    / "wuyong-verification-gate"
    / "templates"
    / "independent-review-policy.json"
)
ROUTES: dict[str, dict[str, Any]] = {
    "healthcheck": {"optional_modules": [], "write_capable": False},
    "bugfix": {"optional_modules": [], "write_capable": True},
    "code-analysis": {"optional_modules": [], "write_capable": False},
    "direct-task": {"optional_modules": [], "write_capable": True},
    "takeover": {"optional_modules": [], "write_capable": False},
    "managed-workflow": {"optional_modules": [], "write_capable": True},
}
EXPLICIT_REQUEST_ROUTES: dict[str, dict[str, Any]] = {
    "project-init": {
        "optional_modules": ["wuyong-task-init"],
        "write_capable": True,
    },
    "skill-maintenance.version-audit": {
        "optional_modules": ["wuyong-skill-maintenance"],
        "write_capable": False,
    },
    "new-project.agent-friendly": {
        "optional_modules": [],
        "write_capable": True,
    },
    "publish.push": {
        "optional_modules": [],
        # Publication is an action-scoped native Git operation, not a new
        # engineering-write lifecycle that reopens Scope or Verification.
        "write_capable": False,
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
    "/wuyong-workflow-runtime",
    "@wuyong-workflow-runtime",
    "workflow runtime",
    "bounded loop",
)
EXPLICIT_WORKFLOW_RUNTIME_RE = re.compile(
    r"(?<![\w/\\.-])[$@/]wuyong-workflow-runtime\b(?![/\\])",
    re.IGNORECASE,
)
SKILL_MAINTENANCE_TERMS = (
    "检查 skill 版本",
    "审计外置 skill",
    "比较上游版本",
    "skill version audit",
    "external skill version",
    "upstream skill version",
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
    "\u4ed3\u5e93\u5916",
    "\u751f\u4ea7\u73af\u5883",
    "\u4e0d\u53ef\u9006",
    "\u5220\u9664\u7528\u6237\u6570\u636e",
    "\u51ed\u636e",
    "\u5bc6\u7801",
    "\u7cfb\u7edf\u7ea7\u914d\u7f6e",
    "\u4ed8\u8d39\u670d\u52a1",
    "\u5bc6\u94a5\u5bfc\u51fa",
    "\u4ee4\u724c\u5bfc\u51fa",
    "\u5916\u90e8\u4ed8\u8d39",
    "\u652f\u4ed8",
    "\u8d2d\u4e70",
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
    "credential",
    "credentials",
    "credential export",
    "secret export",
    "token export",
    "payment",
    "purchase",
    "external cost",
    "production mutation",
    "irreversible external action",
    "生产环境",
    "不可逆",
    "凭据",
    "密钥导出",
    "令牌导出",
    "外部付费",
)
FORCE_PUSH_TERMS = (
    "force push", "force-push", "git push -f", "git push --force",
    "git push --mirror", "强制 push", "强推",
)
PR_CREATE_REQUEST_RE = re.compile(
    r"(?:创建|新建|发起|提交)\s*(?:一个)?\s*(?:PR|Pull\s+Request|拉取请求)"
    r"|\b(?:create|open|raise)\s+(?:a\s+)?(?:PR|pull\s+request)\b"
    r"|\bgh\s+pr\s+create\b",
    re.IGNORECASE,
)
GIT_PUSH_COMMAND_RE = re.compile(
    r"\bgit\s+push\b(?P<arguments>[^\r\n;&|]*)",
    re.IGNORECASE,
)
GIT_PUSH_FORCE_FLAG_RE = re.compile(
    r"(?<!\S)(?:--mirror|--force(?:-with-lease|-if-includes)?(?:=\S*)?|-[A-Za-z]*f[A-Za-z]*)"
    r"(?=$|\s|[，,。；;])",
    re.IGNORECASE,
)
GIT_PUSH_FORCE_REFSPEC_RE = re.compile(r"(?<!\S)\+[^\s，,。；;]+")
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
    "代码地图",
    "代码图谱",
    "code map",
)
MENTION_CODE_MAP_RE = re.compile(
    r"(?<![\w/\\.-])[$@/]?wuyong-code-map\b(?![/\\])",
    re.IGNORECASE,
)
CODE_REVIEW_TERMS = (
    "code review",
    "review delta",
    "full review",
    "targeted review",
    "bug hunt",
    "\u4ee3\u7801\u5ba1\u67e5",
    "\u5ba1\u67e5\u672c\u6b21\u6539\u52a8",
    "\u5168\u91cf\u5ba1\u67e5",
    "\u5b9a\u4f4d bug",
)
EXPLICIT_CODE_REVIEW_RE = re.compile(
    r"(?<![\w/\\.-])[$@/]wuyong-code-review\b(?![/\\])",
    re.IGNORECASE,
)
MENTION_CODE_REVIEW_RE = re.compile(
    r"(?<![\w/\\.-])[$@/]?wuyong-code-review\b(?![/\\])",
    re.IGNORECASE,
)
CODE_REVIEW_INTENTS = {
    "review_delta": "REVIEW_DELTA",
    "review-delta": "REVIEW_DELTA",
    "review_full": "REVIEW_FULL",
    "review-full": "REVIEW_FULL",
    "review_targeted": "REVIEW_TARGETED",
    "review-targeted": "REVIEW_TARGETED",
    "bug_hunt": "BUG_HUNT",
    "bug-hunt": "BUG_HUNT",
    "code-review": "REVIEW_DELTA",
}
PROJECT_INTELLIGENCE_INTENTS: dict[str, dict[str, Any]] = {
    "understand_project": {
        "route_id": "UNDERSTAND_PROJECT",
        "primary_route_id": "code-analysis",
        "route_modifier": "understand-project",
        "skills": ["wuyong-code-map"],
        "context_sources": ["code_map"],
        "provider_capabilities": ["multi-source-graph"],
        "diagram": False,
    },
    "build_code_map": {
        "route_id": "BUILD_CODE_MAP",
        "primary_route_id": "code-analysis",
        "route_modifier": "code-map",
        "skills": ["wuyong-code-map"],
        "context_sources": ["code_map"],
        "provider_capabilities": ["code-extraction"],
        "diagram": False,
    },
    "build_business_knowledge": {
        "route_id": "BUILD_BUSINESS_KNOWLEDGE",
        "primary_route_id": "direct-task",
        "route_modifier": "business-knowledge",
        "skills": ["wuyong-business-knowledge", "wuyong-business-map"],
        "context_sources": ["business_map", "business_knowledge"],
        "provider_capabilities": [],
        "diagram": False,
    },
    "link_business_and_code": {
        "route_id": "LINK_BUSINESS_AND_CODE",
        "primary_route_id": "direct-task",
        "route_modifier": "code-business-link",
        "skills": ["wuyong-code-map", "wuyong-business-map"],
        "context_sources": ["code_map", "business_map"],
        "provider_capabilities": ["multi-source-graph"],
        "diagram": False,
    },
    "review_delta": {
        "route_id": "REVIEW_DELTA",
        "primary_route_id": "direct-task",
        "route_modifier": "code-review",
        "skills": ["wuyong-code-review"],
        "context_sources": ["code_map", "business_map"],
        "provider_capabilities": ["diff-impact"],
        "diagram": False,
    },
    "review_full": {
        "route_id": "REVIEW_FULL",
        "primary_route_id": "direct-task",
        "route_modifier": "code-review",
        "skills": ["wuyong-code-review"],
        "context_sources": ["code_map", "business_map"],
        "provider_capabilities": ["multi-source-graph", "diff-impact"],
        "diagram": False,
    },
    "review_targeted": {
        "route_id": "REVIEW_TARGETED",
        "primary_route_id": "bugfix",
        "route_modifier": "code-review",
        "skills": ["wuyong-code-review"],
        "context_sources": ["code_map", "business_map"],
        "provider_capabilities": ["targeted-bug"],
        "diagram": False,
    },
    "bug_hunt": {
        "route_id": "BUG_HUNT",
        "primary_route_id": "bugfix",
        "route_modifier": "code-review",
        "skills": ["wuyong-code-review"],
        "context_sources": ["code_map", "business_map"],
        "provider_capabilities": ["targeted-bug"],
        "diagram": False,
    },
    "draw_architecture": {
        "route_id": "DRAW_ARCHITECTURE",
        "primary_route_id": "code-analysis",
        "route_modifier": "diagram",
        "skills": ["wuyong-architecture"],
        "context_sources": ["code_map", "business_map"],
        "provider_capabilities": ["diagram"],
        "diagram": True,
    },
    "draw_behavior": {
        "route_id": "DRAW_BEHAVIOR",
        "primary_route_id": "code-analysis",
        "route_modifier": "diagram",
        "skills": ["wuyong-code-map", "wuyong-business-map"],
        "context_sources": ["code_map", "business_map"],
        "provider_capabilities": ["diagram"],
        "diagram": True,
    },
    "draw_architecture_delta": {
        "route_id": "DRAW_ARCHITECTURE_DELTA",
        "primary_route_id": "code-analysis",
        "route_modifier": "diagram",
        "skills": ["wuyong-architecture"],
        "context_sources": ["code_map", "business_map"],
        "provider_capabilities": ["architecture-delta"],
        "diagram": True,
    },
}
ARCHITECTURE_TERMS = (
    "software architecture intelligence",
    "领域建模",
    "domain modeling",
    "限界上下文",
    "bounded context",
    "模块边界",
    "module boundary",
    "module boundaries",
    "architecture map",
    "架构评审",
    "架构审查",
    "评审架构",
    "评审当前系统架构",
    "审查架构",
    "architecture review",
    "review the architecture",
    "architecture assessment",
    "模块依赖分析",
    "分析模块依赖",
    "dependency analysis",
    "analyze module dependencies",
    "重构规划",
    "架构重构规划",
    "规划重构路径",
    "refactoring planning",
    "architecture refactoring plan",
    "架构决策记录",
    "architecture decision record",
    "adr management",
    "adr 管理",
    "管理 adr",
    "管理adr",
)
ARCHITECTURE_INTENT_RE = re.compile(
    r"(?:分析|评审|审查|检查|判断|设计|analy[sz]e|review|assess|"
    r"inspect|check|evaluate)\s*"
    r"(?:(?:当前|现有|这个|该|本)(?:系统|仓库|项目)?的?\s*|"
    r"(?:this|the|current|existing)\s+(?:system|repository|project)(?:'s)?\s+|"
    r"(?:this|the|current|existing)\s+)?"
    r"(?:架构问题|模块依赖(?:关系)?|"
    r"architecture(?:\s+(?:issues?|problems?))?|"
    r"module\s+dependenc(?:y|ies))"
    r"|(?:架构问题分析|architecture\s+(?:issue|problem)\s+analysis)"
    r"|(?:提出|制定|设计|define|propose)\s*(?:允许|allowed)?\s*依赖规则"
    r"|(?:梳理|identify|find)\s*"
    r"(?:(?:当前|现有|这个|该|本)\s*)?(?:模块依赖(?:关系)?|"
    r"module\s+dependenc(?:y|ies)).{0,24}"
    r"(?:是否合理|合理性|边界违规|allowed|valid|violation|architectural\s+judgment)",
    re.IGNORECASE,
)
ARCHITECTURE_CLAUSE_SPLIT_RE = re.compile(
    r"[,，。；;!?！？\r\n]+|(?<!不)(?:但是|但|不过|然而|改为|而是)|"
    r"\bbut\b|\binstead\b(?!\s+of\b)",
    re.IGNORECASE,
)
ARCHITECTURE_REJECTED_ALTERNATIVE_RE = re.compile(
    r"\b(?:rather\s+than|instead\s+of)\b",
    re.IGNORECASE,
)
ARCHITECTURE_MENTION_ONLY_RE = re.compile(
    r"^(?=.*(?:领域建模|domain\s+modeling|限界上下文|bounded\s+contexts?|"
    r"模块边界|module\s+boundar(?:y|ies)|模块依赖(?:关系|分析)?|"
    r"module\s+dependenc(?:y|ies)|dependency\s+analysis|architecture\s+map|"
    r"架构问题|architecture\s+(?:issues?|problems?)|架构评审|架构审查|"
    r"architecture\s+(?:review|assessment|analysis)|重构规划|refactoring\s+planning|"
    r"架构决策记录|architecture\s+decision\s+records?|adr\s*(?:管理|management|记录|records?)))"
    r"(?=.*(?:小节\s*标题|标题|错别字|拼写|section\s+heading|heading|title|typo)).*$",
    re.IGNORECASE,
)
BUSINESS_MAP_TERMS = (
    "业务地图",
    "业务知识图谱",
    "知识库治理",
    "维护业务知识库",
    "公开资料入库",
    "刷新目标业务知识库",
    "刷新业务知识库",
    "source registry",
    "claim map",
    "business map",
)
BUSINESS_KNOWLEDGE_TERMS = (
    "研究业务背景知识",
    "联网补充业务知识",
    "联网补充业务背景知识",
    "建立业务知识库",
    "建立业务背景知识库",
    "完善业务背景知识",
    "从 business map 扩展行业知识",
    "research business background knowledge",
    "research external domain knowledge",
    "build a business background knowledge base",
    "expand industry knowledge from business map",
    "research domain knowledge from business map",
)
EXPLICIT_CODE_MAP_RE = re.compile(
    r"(?<![\w/\\.-])[$@/]wuyong-code-map\b(?![/\\])",
    re.IGNORECASE,
)
STC_NAME = (
    r"(?:(?<![\w/\\.-])[$@/]?wuyong-simplified-technical-chinese\b(?![/\\])|"
    r"simplified\s+technical\s+chinese\b|(?<![a-z0-9_])stc(?![a-z0-9_])|简明技术中文|受控中文)"
)
EXPLICIT_STC_RE = re.compile(
    r"(?<![\w/\\.-])[$@/]wuyong-simplified-technical-chinese\b(?![/\\])",
    re.IGNORECASE,
)
LESS_AI_TONE_NAME = (
    r"(?:(?<![\w/\\.-])[$@/]?wuyong-less-ai-tone\b(?![/\\])|(?:去(?:除|掉)?|消除|减少|降低)\s*AI\s*(?:味|痕迹)|"
    r"自然表达|remove[- ]aismell|(?:remove|reduce)\s+(?:the\s+)?AI[- ](?:smell|tone|sounding))"
)
LESS_AI_TONE_NEGATIVE_RE = re.compile(
    r"(?:不要|不用|无需|不必|不需要|拒绝|禁止|不使用|跳过|别|without|do\s+not|don['’]?t|skip)"
    r"\s*(?:用|使用|启用|调用|加载|应用|use|apply|invoke)?\s*" + LESS_AI_TONE_NAME,
    re.IGNORECASE,
)
EXPLICIT_LESS_AI_TONE_RE = re.compile(
    r"(?<![\w/\\.-])[$@/]wuyong-less-ai-tone\b(?![/\\])",
    re.IGNORECASE,
)
LESS_AI_TONE_INTENT_RE = re.compile(
    r"(?:去(?:除)?|消除|减少|降低|淡化)\s*AI\s*(?:味|痕迹)|"
    r"(?:去掉|减少|消除).{0,10}(?:机器味|模板腔|机械感)|"
    r"\b(?:remove|reduce)\s+(?:the\s+)?AI[- ](?:smell|tone|sounding)|"
    r"\b(?:de[- ]?AI|humanize)\s+(?:this\s+)?(?:prose|text|article|draft)\b",
    re.IGNORECASE,
)
PROSE_WRITING_RE = re.compile(
    r"撰写|编写|生成|写(?:一份|一段|一篇|个|封|一封|一条)?|改写|重写|润色|整理|"
    r"\b(?:write|draft|rewrite|polish|revise|compose)\b",
    re.IGNORECASE,
)
PROSE_DOCUMENT_RE = re.compile(
    r"文章|文字|文稿|文案|正文|段落|这段话|这份说明|这段说明|介绍|邮件|通知|公告|"
    r"报告|总结|说明|手册|指南|步骤|教程|博客|日记|演讲|致辞|故事|小说|"
    r"\b(?:article|prose|text|paragraph|copy|email|announcement|report|summary|"
    r"documentation|manual|guide|instructions?|tutorial|blog|story|speech)\b",
    re.IGNORECASE,
)
PROSE_NONWRITING_RE = re.compile(
    r"(?:如何|怎么|怎样|是否|为什么).{0,16}(?:写|改写|润色)|"
    r"^(?:请|帮我)?\s*(?:解释|讲解).{0,24}(?:编写|撰写|改写|润色)|"
    r"(?:修复|重构|调试|整理).{0,36}(?:代码|函数|脚本|解析器|检查器|生成器|单元测试)|"
    r"(?:编写|实现|修改|更新|创建|移植|迁移|开发|维护).{0,48}(?:解析器|检查器|生成器|"
    r"单元测试|测试脚本|路由|算法|技能|\bskill\b|wuyong-less-ai-tone)|"
    r"\b(?:fix|debug|refactor|implement|create|migrate|write)\s+"
    r"(?:(?:a|an|the|this|new|python|javascript|typescript|unit|text|prose|ai[- ]smell|ai[- ]sounding|naturalness)\s+){0,5}"
    r"(?:code|function|"
    r"script|checker|detector|generator|tests?|skill|algorithm|router)\b|"
    r"(?:不要|不用|无需|不需要)\s*(?:撰写|编写|写|改写|重写|润色)|"
    r"错别字|拼写|触发词|(?:修改|更新).{0,12}版本号|"
    r"\b(?:Source\s+Card|Claim\s+Map|Adoption\s+Matrix)\b",
    re.IGNORECASE,
)
PROSE_LITERAL_OUTPUT_RE = re.compile(
    r"(?:只|仅|严格|strict(?:ly)?|only).{0,12}(?:JSON|YAML|XML|代码|code)|"
    r"(?:全文|全部|输出|内容|文本|原文).{0,8}(?:保持原样|原样保留|逐字|一字不改)|"
    r"(?:逐字(?:引用|输出|复制|保留)|原样(?:输出|复制))|"
    r"\b(?:verbatim|exact(?:ly)?\s+as[- ]is|read[- ]only)\b",
    re.IGNORECASE,
)
STC_NEGATIVE_RE = re.compile(
    r"(?:不要|不用|无需|不需要|拒绝|禁止|不采用|不使用|跳过|别|不|without|do\s+not|don['’]?t|skip)"
    r"\s*(?:用|使用|采用|应用|启用|按|调用|加载|检查|use|apply|invoke)?\s*" + STC_NAME,
    re.IGNORECASE,
)
STC_METHOD_RE = re.compile(
    r"(?:用|使用|采用|按照|按|遵循|遵守|改成|改为|转成|转换为|use|using|apply|follow)\s*" + STC_NAME
    + r"|" + STC_NAME + r"\s*(?:改写|润色|检查|校对|rewrite|check)",
    re.IGNORECASE,
)
STC_WRITING_RE = re.compile(
    r"撰写|编写|写(?:一份|一段|一篇)?|改写|重写|润色|整理|生成|补充|更新|"
    r"\b(?:write|draft|rewrite|edit|polish|revise|compose|document)\b",
    re.IGNORECASE,
)
STC_WORDING_CHECK_RE = re.compile(
    r"(?:检查|校对|核对|审查).{0,40}(?:用词|句式|句长|术语)|"
    r"(?:用词|句式|句长|术语).{0,16}(?:检查|校对|核对)|"
    r"\b(?:check|proofread)\b.{0,60}\b(?:wording|terminology|sentence\s+length)\b",
    re.IGNORECASE,
)
STC_DOCUMENT_RE = re.compile(
    r"(?:技术(?:说明|文档|文稿|文章|手册)|接口(?:说明|文档|手册)|"
    r"(?:api|sdk)\s*(?:接口)?(?:说明|文档|手册)|"
    r"(?:安装|部署|操作|配置|升级|排障|运维)(?:(?:和|与|及|、)?(?:安装|部署|操作|配置|升级|排障|运维))*"
    r"(?:步骤|指南|说明|手册|流程))(?!生成器|解析器|检查器)|"
    r"\b(?:technical\s+(?:documentation|document|manual|guide|instructions?)|"
    r"api\s+(?:documentation|reference)|(?:installation|deployment|operation)\s+(?:steps|guide|instructions?))\b",
    re.IGNORECASE,
)
STC_PRESERVED_ORIGINAL_RE = re.compile(
    r"(?:(?:法律|法条|合同|法规)原文\s*(?:保持原样|原样保留|不得改动|不作修改)|"
    r"(?:原样保留|不要改动|不要修改)\s*(?:法律|法条|合同|法规)原文)"
)
STC_OUTSIDE_SCOPE_RE = re.compile(
    r"营销|广告|品牌文案|销售文案|法律原文|法条原文|合同原文|法规原文|"
    r"\b(?:marketing|advertising|sales\s+copy|legal\s+(?:text|quotation)|verbatim\s+(?:law|contract))\b|"
    r"(?:如何|怎么|怎样|是否|为什么).{0,16}(?:写|改写|润色)|"
    r"^(?:请|帮我)?\s*(?:解释|讲解).{0,24}(?:编写|撰写|改写|润色)|"
    r"(?:修复|重构|调试).{0,36}(?:代码|函数|脚本|解析器|检查器|生成器|单元测试)|"
    r"(?:编写|实现|修改|更新).{0,20}(?:解析器|检查器|生成器|单元测试|测试脚本|路由|算法)|"
    r"(?:不要|不用|无需|不需要)\s*(?:撰写|编写|写|改写|重写|润色)|"
    r"错别字|拼写|触发词|(?:修改|更新).{0,12}版本号",
    re.IGNORECASE,
)
EXPLICIT_ARCHITECTURE_RE = re.compile(
    r"(?<![\w/\\.-])[$@/]wuyong-architecture\b(?![/\\])",
    re.IGNORECASE,
)
MENTION_ARCHITECTURE_RE = re.compile(
    r"(?<![\w/\\.-])[$@/]?wuyong-architecture\b(?![/\\])",
    re.IGNORECASE,
)
EXPLICIT_BUSINESS_MAP_RE = re.compile(
    r"(?<![\w/\\.-])[$@/]wuyong-business-map\b(?![/\\])",
    re.IGNORECASE,
)
MENTION_BUSINESS_MAP_RE = re.compile(
    r"(?<![\w/\\.-])[$@/]?wuyong-business-map\b(?![/\\])",
    re.IGNORECASE,
)
EXPLICIT_BUSINESS_KNOWLEDGE_RE = re.compile(
    r"(?<![\w/\\.-])[$@/]wuyong-business-knowledge\b(?![/\\])",
    re.IGNORECASE,
)
EXPLICIT_IMAGE_RE = re.compile(
    r"(?<![\w/\\.-])[$@/]wuyong-image\b(?![/\\])",
    re.IGNORECASE,
)
CODE_MAP_NEGATIVE_RE = re.compile(
    r"(?:不需要|无需|不要|不用|跳过|without)\s*"
    r"(?:建立|生成|使用|加载|调用)?\s*(?:代码地图|代码图谱|code\s+map)",
    re.IGNORECASE,
)
ARCHITECTURE_NEGATIVE_RE = re.compile(
    r"(?:不是(?:要)?|不需要|无需|不要|不用|不|跳过|without|do\s+not|"
    r"don['’]?t|skip)\s*"
    r"(?:进行|执行|做|开展|使用|加载|调用|分析|设计|建立|检查|判断|"
    r"评审|审查|manage|review|analy[sz]e|assess|inspect|check|evaluate|"
    r"design|build|create)?\s*"
    r"(?:(?:当前|现有|这个|该|本)(?:系统|仓库|项目)?的?\s*|"
    r"(?:this|the|current|existing)\s+(?:system|repository|project)(?:'s)?\s+)?"
    r"(?:an?|the)?\s*"
    r"(?:(?:(?<![\w/\\.-])[$@/]?wuyong-architecture\b(?![/\\]))|architecture(?:\s+(?:map|review|assessment|analysis|"
    r"issues?|problems?|decision\s+records?|refactoring\s+plan))?|"
    r"domain\s+modeling|bounded\s+contexts?|module\s+boundar(?:y|ies)|"
    r"module\s+dependenc(?:y|ies)|dependency\s+analysis|refactoring\s+planning|"
    r"adr\s+management|"
    r"领域建模|限界上下文|模块边界|架构问题(?:分析)?|架构智能|架构分析|"
    r"架构评审|架构审查|"
    r"评审(?:当前系统)?架构|模块依赖(?:分析|关系)?|分析模块依赖|"
    r"重构规划|架构重构规划|规划重构路径|架构决策记录|"
    r"adr\s*管理|管理\s*adr)",
    re.IGNORECASE,
)
BUSINESS_MAP_NEGATIVE_RE = re.compile(
    r"(?:不需要|无需|不要|不用|跳过|without)\s*"
    r"(?:建立|生成|使用|加载|调用)?\s*"
    r"(?:业务地图|业务知识库|业务知识|知识库治理|business\s+map|business\s+knowledge)",
    re.IGNORECASE,
)
BUSINESS_KNOWLEDGE_NEGATIVE_RE = re.compile(
    r"(?:不需要|无需|不要|不用|跳过|without|do\s+not)\s*"
    r"(?:研究|建立|生成|使用|加载|调用|补充|完善)?\s*"
    r"(?:业务背景知识(?:库)?|外部领域知识|business\s+(?:background|domain)\s+knowledge)",
    re.IGNORECASE,
)
BUSINESS_KNOWLEDGE_ORDINARY_TASK_TERMS = (
    "修改 readme",
    "改 readme",
    "修改文档",
    "改文档",
    "单文件 bug",
    "单文件bug",
    "格式化",
    "普通代码重构",
    "普通重构",
    "fix readme",
    "edit readme",
    "format this file",
    "single-file bug",
)
BUSINESS_KNOWLEDGE_RESEARCH_MARKERS = (
    "研究",
    "联网",
    "从 business map",
    "外部领域知识",
    "行业资料",
    "research",
    "web search",
    "external domain knowledge",
)
FRONTEND_SOURCE_SUBJECT_TERMS = (
    "前端项目",
    "前端源码",
    "页面",
    "路由",
    "组件",
    "控件",
    "frontend",
    "page",
    "route",
    "component",
    "control",
)
SOURCE_STRUCTURE_EVIDENCE_TERMS = (
    "源码结构",
    "代码结构",
    "源码证据",
    "依赖",
    "测试候选",
    "拓扑",
    "source structure",
    "source evidence",
    "dependency",
    "test candidate",
    "topology",
)
CLAIM_GOVERNANCE_TERMS = (
    "claim",
    "主张",
    "声明",
)
SOURCE_GOVERNANCE_TERMS = (
    "source card",
    "source_id",
    "source registry",
    "adoption matrix",
    "no-vendor",
    "来源卡",
    "来源注册",
    "采纳矩阵",
    "来源映射",
)
FRONTEND_BUSINESS_SUBJECT_TERMS = (
    "前端页面",
    "页面按钮",
    "页面控件",
    "按钮",
    "控件",
    "frontend page",
    "button",
    "control",
)
BUSINESS_BEHAVIOR_TERMS = (
    "业务操作",
    "业务语义",
    "业务行为",
    "点击路径",
    "操作过程",
    "business operation",
    "business semantics",
    "business behavior",
    "click path",
    "interaction path",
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
DIAGRAM_TASK_INTENTS = {
    "diagram",
    "architecture-diagram",
    "workflow-diagram",
    "sequence-diagram",
    "dataflow-diagram",
    "lifecycle-diagram",
    "draw_architecture",
    "draw_behavior",
    "draw_architecture_delta",
}
DIAGRAM_DRAW_ACTION_RE = re.compile(
    r"(?:画|绘制|制图|重画)",
    re.IGNORECASE,
)
DIAGRAM_ARTIFACT_ACTION_RE = re.compile(
    r"(?:生成|创建|制作|输出|更新|修改|编辑|修正|移(?:动|到|至)?|调整|重新定位)|"
    r"\b(?:create|generate|make|build|produce|output|update|edit|patch|fix|draw|drawing|"
    r"render|rendering|redraw|move|moving|reposition|repositioning|adjust|adjusting)\b",
    re.IGNORECASE,
)
DIAGRAM_TYPE_RE = re.compile(
    r"(?:图形?|架构|工作流|流程|时序|序列|数据流|生命周期|调用链|拓扑|依赖关系|"
    r"状态机|实体关系|组织结构)|"
    r"\b(?:architecture|workflow|sequence|data\s*flow|life\s*cycle|call\s+chain|"
    r"topology|dependency|state\s+(?:machine|transition)|entity\s+relationship|"
    r"org(?:anisation|anization)?\s+chart|er\s+diagram|mermaid|diagram|chart|graph)\b",
    re.IGNORECASE,
)
DIAGRAM_ARTIFACT_RE = re.compile(
    r"(?:流程图|工作流图|架构图|调用链图|时序图|序列图|数据流图|生命周期图|拓扑图|"
    r"网络拓扑|依赖(?:关系)?图|状态(?:机)?图|实体关系图|组织(?:结构)?图|组件图|部署图|"
    r"审批流程图|诊断流程图|er\s*图)|"
    r"\b(?:architecture|workflow|sequence|data\s*flow|life\s*cycle|topology|dependency|"
    r"state\s+(?:machine|transition)|entity\s+relationship)\s+(?:diagram|chart|graph)\b|"
    r"\b(?:network\s+topology|dependency\s+graph|org(?:anisation|anization)?\s+chart|"
    r"er\s+diagram|mermaid|diagram)\b",
    re.IGNORECASE,
)
DIAGRAM_NEGATIVE_RE = re.compile(
    r"(?:不要|不需要|无需|不用|禁止|不准)\s*(?:画|绘制|制图|生成|创建|制作|输出|渲染)"
    r"[^\r\n。！？]{0,48}(?:图|图形)|"
    r"(?:图|图形|diagram|chart|graph)[^\r\n。！？.!?]{0,48}(?:不画|不绘制|不要画|不要绘制|"
    r"do\s+not\s+draw|don't\s+draw|dont\s+draw)|"
    r"(?:do\s+not|don't|dont|never)\s+(?:draw|create|generate|render|produce|output)"
    r"[^\r\n.!?]{0,80}(?:diagram|chart|graph)|"
    r"(?:without\s+(?:drawing|rendering|creating)(?:\s+(?:an?\s+)?(?:diagram|chart|graph)s?|"
    r"\s+(?:anything|one|it)|(?=\s*(?:$|[.;!?])))|"
    r"without\s+(?:an?\s+)?(?:diagram|chart|graph)|no\s+(?:diagram|chart|graph)|"
    r"text[-\s]*only|only\s+(?:provide\s+|use\s+)?text|只(?:要|用|需)?(?:纯)?文字|"
    r"仅用文字|纯文字(?:即可|输出|说明|解释)?)",
    re.IGNORECASE,
)
_ASCII_WORD_END = r"(?![A-Za-z0-9_]|\.[A-Za-z])"
_AGENT_WORD = rf"agents?{_ASCII_WORD_END}"
_HELPER_WORD = rf"helpers?{_ASCII_WORD_END}"
_MULTI_AGENT_NOUN = (
    rf"(?:多 ?个? ?{_AGENT_WORD}|多个?代理(?!商)|子 ?{_AGENT_WORD}|子代理(?!商)"
    rf"|(?:并行|并发) ?(?:{_AGENT_WORD}|代理(?!商))"
    rf"|(?<![A-Za-z0-9_])(?:sub[- ]?{_AGENT_WORD}|multi[- ]?{_AGENT_WORD}|parallel {_AGENT_WORD}))"
)
_EN_HELPER_NOUN = (
    rf"(?:sub[- ]?{_AGENT_WORD}|multi[- ]?{_AGENT_WORD}|parallel {_AGENT_WORD}|{_HELPER_WORD})"
)
_OPT_OUT_NOUN_ATOM = (
    rf"(?:{_MULTI_AGENT_NOUN}|(?<![A-Za-z0-9_])(?:{_AGENT_WORD}|{_HELPER_WORD}))"
)
_OPT_OUT_NOUN = rf"{_OPT_OUT_NOUN_ATOM}(?: ?(?:或|和|与|及|/|or|and) ?{_OPT_OUT_NOUN_ATOM})?"
_ZH_NEGATING_VERB = (
    r"(?<![不别勿没莫])(?:停用|禁用|弃用|关闭|关掉|避开|绕开|绕过|跳过|去掉|停止|停掉|取消)"
)
_NEGATING_VERB_GAP = r"(?:再|继续|掉|去)?"
_ZH_PROXY_NOUN = r"代理(?!商|服务|请求|地址|池|转发|配置|ip)"
_ZH_NEGATION = (
    r"(?:不要|不用|不想|不希望|不打算|不需要|不必|没必要|没有必要|用不着|无需|无须|禁止|请勿|勿|避免"
    r"|不准|不许|(?<![特区类级识分告个辨差性派鉴])别)"
)
_DIRECTIVE_VERB = r"(?:使用|启用|开启|启动|派生|调用|拉起|创建|新建|用|开|起|派)"
_DIRECTIVE_MODIFIER = r"(?:多个|任何|几个|一些|并行的?|并发的?|额外的?|其他的?|更多的?)"
_DIRECTIVE_ACTION = r"(?: ?(?:来|去)? ?(?:做|跑|执行|处理|完成|并行|协作|干活|帮忙))?"
_DIRECTIVE_TAIL = (
    r"(?: ?(?:了|啦|吧|哈|哦|呀|即可|就行|就好|就可以|就够了|足够|please|thanks"
    r"|for (?:this|now|this task)))?"
)
_ZH_NEGATED_DIRECTIVE = (
    rf"(?:{_ZH_NEGATION} ?(?:再|去)? ?(?:{_DIRECTIVE_VERB} ?)?|不 ?{_DIRECTIVE_VERB} ?)"
    rf"(?:{_DIRECTIVE_MODIFIER} ?)?{_OPT_OUT_NOUN}{_DIRECTIVE_ACTION}{_DIRECTIVE_TAIL}"
)
_TASK_VERB = (
    r"(?:修复|修改|修正|实现|完成|处理|执行|做|跑|分析|排查|调查|检查|审查|重构|编写|写|开发|改|优化"
    r"|整理|迁移|测试|review|fix|implement)"
)
_DESCRIPTION_WORDS = (
    r"的|之|时|功能|接口|模块|调度|失败|报错|不通|崩溃|超时|异常|会(?!话|议|员|签)|能否|是否|吗|么"
    r"|开销|机制|逻辑|架构|框架|系统|配置|进程|实例|支持|后(?!续|端|台|面)|之后|以后|期间|过程中"
    r"|(?<![A-Za-z])(?:fails?|failed|failing|crash(?:es|ed)?|errors?|support|mode|orchestration"
    r"|runner|process|api|framework|system|config)(?![A-Za-z])"
)
_PREFIX_DESCRIPTION_MARKER_PATTERN = re.compile(
    r"失败|报错|不通|崩溃|超时|异常|会(?!话|议|员|签)|能否|是否|吗|么|架构|机制|逻辑|开销"
    r"|(?<![A-Za-z])(?:fails?|failed|failing|crash(?:es|ed)?|errors?)(?![A-Za-z])",
    re.IGNORECASE,
)
_DESCRIPTION_NEXT_PATTERN = re.compile(rf" ?(?:{_DESCRIPTION_WORDS})", re.IGNORECASE)
_EN_IMPERATIVE_PATTERN = re.compile(
    r"(?:please )?(?:fix|implement|refactor|add|update|review|investigate|debug|write|build|change"
    r"|do|handle|complete|finish|check|analy[sz]e|clean up|remove|rename|test|create|make|resolve"
    r"|migrate|document)(?![A-Za-z])",
    re.IGNORECASE,
)
_CLAUSE_SPLIT_PATTERN = re.compile(r"[，。,;；!！?？:：、\u3000\r\n]+|\.(?=\s|$)")
_QUOTED_SEGMENT_PATTERN = re.compile(
    r'"[^"\r\n]{0,200}"|“[^”\r\n]{0,200}”|「[^」\r\n]{0,200}」|`[^`\r\n]{0,200}`'
    r"|‘[^’\r\n]{0,200}’|(?<![A-Za-z0-9_])'[^'\r\n]{1,200}'(?![A-Za-z0-9_])"
)
_CLAUSE_LEAD_PATTERN = re.compile(
    r"^(?:(?:[$/@]wuyong-[\w-]+|但是?|而且|并且|同时|另外|还有|千万|最好|一定|也(?!许)|请(?!求)"
    r"|麻烦|这次|本次|我(?!们)|你(?!们)|(?:and|but|also|please|then|so)(?![A-Za-z])) ?){0,4}",
    re.IGNORECASE,
)
_SINGLE_AGENT_CLAUSE_PATTERNS = (
    re.compile(_ZH_NEGATED_DIRECTIVE, re.IGNORECASE),
    re.compile(
        rf"{_OPT_OUT_NOUN} ?(?:就|都|也)? ?(?:不要|不用|别|不必|不需要|免了)"
        r"(?: ?(?:用|开|启用|启动|派))?(?: ?了)?",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:(?:只|仅) ?)?(?:(?:用|使用|采用|以|保持|走) ?)?"
        rf"(?:(?:一个|单个|1 ?个|单|一) ?{_AGENT_WORD}|(?:单 ?个?|1 ?个) ?{_ZH_PROXY_NOUN})"
        rf"(?: ?模式)?{_DIRECTIVE_ACTION}{_DIRECTIVE_TAIL}",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:please )?(?:(?:i )?(?:do not|don't|dont|never|won't|will not|wont|no need to"
        r"|prefer not to|would rather not)(?: want to)? (?:use|spawn|start|launch|create|run|enable) "
        r"|(?:avoid|disable) (?:using |spawning )?|(?:stop|quit|cease) (?:using |spawning )"
        r"|without (?:using )?|no need for |no )"
        rf"(?:any |additional |extra |more |a |an )?{_EN_HELPER_NOUN}(?: (?:or|and) {_EN_HELPER_NOUN})?"
        r"(?: please| for (?:this|now|this task))?",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:please )?(?:use )?(?:only )?(?:a |one )?single[- ]?agent"
        r"(?: only| mode)?(?: please)?|(?:please )?(?:use )?only one agent(?: please)?"
        r"|one agent only",
        re.IGNORECASE,
    ),
)
_SINGLE_AGENT_ZH_SUFFIX_PATTERN = re.compile(rf"{_ZH_NEGATED_DIRECTIVE}$", re.IGNORECASE)
_SINGLE_AGENT_PREFIX_PATTERNS = (
    re.compile(
        r"(?:(?:只|仅) ?)?(?:用|使用|采用|以) ?"
        rf"(?:(?:一个|单个|1 ?个|单) ?{_AGENT_WORD}|(?:单 ?个?|1 ?个) ?{_ZH_PROXY_NOUN})"
        rf" ?(?:(?:来|去) ?)?{_TASK_VERB}",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:please )?(?:use|using|with) (?:only )?(?:a |one )?single[- ]?agent(?: only)? "
        r"(?:to|and|for) ",
        re.IGNORECASE,
    ),
)
_ZH_NEGATING_VERB_DIRECTIVE_PATTERN = re.compile(
    rf"(?:(?:直接|先|全部|都|就|统一|一律) ?)?{_ZH_NEGATING_VERB} ?{_NEGATING_VERB_GAP} ?"
    rf"(?:{_DIRECTIVE_VERB} ?)?(?:{_DIRECTIVE_MODIFIER} ?)?{_OPT_OUT_NOUN}"
    rf"{_DIRECTIVE_ACTION}{_DIRECTIVE_TAIL}(?:$| ?(?:直接 ?)?(?!改用|改成|改为){_TASK_VERB})",
    re.IGNORECASE,
)
_EN_SUBORDINATE_PATTERN = re.compile(
    r"(?<![A-Za-z])(?:that|which|who|when|whenever|while|where|if|because|since|after|before"
    r"|once|until)(?![A-Za-z])",
    re.IGNORECASE,
)
_SINGLE_AGENT_EN_SUFFIX_PATTERN = re.compile(
    r"(?<!used )(?<!running )(?<!run )(?<!runs )(?<!works )(?<!work )(?<!working )(?<!fine )"
    r"(?<!operate )(?<!operating )(?<!support for )(?<!supports )(?<!has )(?<!have )"
    rf"(?:without|with no) (?:using )?(?:any |a |an )?{_EN_HELPER_NOUN}(?: please)?$",
    re.IGNORECASE,
)
_PARALLEL_REQUEST_VERB_PATTERN = re.compile(
    r"(?:使用|启用|开启|启动|派生|拉起|采用|(?<![使调作应费适通信效采启停禁弃复])用"
    r"|(?<![离打展召启避绕公])开|(?<![发引拉挂])起|派|让)"
    rf" ?(?:\d+ ?个|几个|多个|一些|若干)? ?{_MULTI_AGENT_NOUN}"
    r"|(?<![A-Za-z])(?:use|using|spawn|spawning|launch|launching|enable|start|starting|employ"
    r"|leverage) (?:a |an |some |multiple |several |parallel |two |three |four |\d+ )?"
    rf"(?:sub[- ]?{_AGENT_WORD}|multi[- ]?{_AGENT_WORD}|parallel {_AGENT_WORD})",
    re.IGNORECASE,
)
_PARALLEL_REQUEST_LEAD_PATTERN = re.compile(
    rf"{_MULTI_AGENT_NOUN} ?(?:并行|并发|同时|协作|分工)",
    re.IGNORECASE,
)
_REQUEST_NEGATION_PATTERN = re.compile(
    r"不(?!同|断|少|仅|只是|但|管|论|久|错|如)|(?<![特区类级识分告个辨差性派鉴])别|勿|没|无需|无须|毋|免|禁"
    r"|与其|(?<![A-Za-z])(?:not|no|never|won't|wont|don't|dont|avoid|without|disable|instead of"
    r"|rather than)(?![A-Za-z])",
    re.IGNORECASE,
)
_ADJACENT_NEGATING_VERB_PATTERN = re.compile(
    rf"(?:{_ZH_NEGATING_VERB}|挂起) ?{_NEGATING_VERB_GAP} ?$"
    r"|(?<![A-Za-z])(?:stop|quit|cease) $",
    re.IGNORECASE,
)
_PREFERENCE_NEGATION_PATTERN = re.compile(
    rf"{_REQUEST_NEGATION_PATTERN.pattern}|{_ZH_NEGATING_VERB}|挂起",
    re.IGNORECASE,
)
_CONTRAST_PATTERN = re.compile(
    r"但(?!凡)是?|而是|(?<![通跑绕])不过(?![多度分])"
    r"|(?<![A-Za-z])(?:but|however|instead(?! of))(?![A-Za-z])",
    re.IGNORECASE,
)
_MAX_REQUEST_MATCHES_PER_CLAUSE = 8
_SINGLE_AGENT_NOUN = (
    rf"(?:主|(?<!简)单 ?个?|(?<![每第另])一 ?个) ?(?:{_AGENT_WORD}|{_ZH_PROXY_NOUN})"
    rf"|(?<![A-Za-z0-9_])(?:single[- ]?{_AGENT_WORD}|one {_AGENT_WORD})"
)
_PREFERENCE_NOUN_PATTERN = re.compile(
    rf"{_MULTI_AGENT_NOUN}|(?<![A-Za-z0-9_]){_HELPER_WORD}|(?P<single>{_SINGLE_AGENT_NOUN})",
    re.IGNORECASE,
)
_HARD_PARALLEL_NEGATED_PREFIX_PATTERN = re.compile(
    r"(?:不是?|不必|不需要|不要求|无需|无须|并非|未必|不一定|别|勿"
    r"|(?<![A-Za-z])(?:not|no|never|isn't|without|no longer))\s*$",
    re.IGNORECASE,
)


def _strip_quoted(text: str) -> str:
    return _QUOTED_SEGMENT_PATTERN.sub(" ", text or "")


def _instruction_clauses(text: str) -> list[str]:
    clauses = []
    for raw in _CLAUSE_SPLIT_PATTERN.split(_strip_quoted(text)):
        clause = _CLAUSE_LEAD_PATTERN.sub("", " ".join(raw.split()), count=1).strip()
        if clause:
            clauses.append(clause)
    return clauses


def _single_agent_opt_out_requested(text: str) -> bool:
    for clause in _instruction_clauses(text):
        if any(pattern.fullmatch(clause) for pattern in _SINGLE_AGENT_CLAUSE_PATTERNS):
            return True
        if _SINGLE_AGENT_ZH_SUFFIX_PATTERN.search(clause):
            return True
        negating_verb = _ZH_NEGATING_VERB_DIRECTIVE_PATTERN.match(clause)
        if negating_verb and (
            negating_verb.end() == len(clause)
            or not _PREFIX_DESCRIPTION_MARKER_PATTERN.search(clause)
        ):
            return True
        if any(
            pattern.match(clause) for pattern in _SINGLE_AGENT_PREFIX_PATTERNS
        ) and not _PREFIX_DESCRIPTION_MARKER_PATTERN.search(clause):
            return True
        if _EN_IMPERATIVE_PATTERN.match(clause):
            suffix = _SINGLE_AGENT_EN_SUFFIX_PATTERN.search(clause)
            if suffix and not _EN_SUBORDINATE_PATTERN.search(clause, 0, suffix.start()):
                return True
    return False


def _affirmative_request_at(clause: str, start: int, end: int) -> bool:
    segment_start = 0
    for contrast in _CONTRAST_PATTERN.finditer(clause, 0, start):
        segment_start = contrast.end()
    return not (
        _REQUEST_NEGATION_PATTERN.search(clause, segment_start, start)
        or _ADJACENT_NEGATING_VERB_PATTERN.search(clause, segment_start, start)
        or _DESCRIPTION_NEXT_PATTERN.match(clause, end)
    )


def _explicit_parallel_requested(text: str) -> bool:
    for clause in _instruction_clauses(text):
        lead = _PARALLEL_REQUEST_LEAD_PATTERN.match(clause)
        if lead and _affirmative_request_at(clause, lead.start(), lead.end()):
            return True
        for index, match in enumerate(_PARALLEL_REQUEST_VERB_PATTERN.finditer(clause)):
            if index >= _MAX_REQUEST_MATCHES_PER_CLAUSE:
                break
            if _affirmative_request_at(clause, match.start(), match.end()):
                return True
    return False


def _explicit_helper_term_requested(text: str) -> bool:
    for clause in _instruction_clauses(text):
        for index, match in enumerate(_EXPLICIT_HELPER_TERM_PATTERN.finditer(clause)):
            if index >= _MAX_REQUEST_MATCHES_PER_CLAUSE:
                break
            if _affirmative_request_at(clause, match.start(), match.end()):
                return True
    return False


def _hard_real_parallel_requested(text: str) -> bool:
    lowered = _strip_quoted(text).lower()
    for term in HARD_REAL_PARALLEL_TERMS:
        needle = term.lower()
        start = lowered.find(needle)
        while start >= 0:
            window = lowered[max(0, start - 64) : start]
            clause_prefix = _CLAUSE_SPLIT_PATTERN.split(window)[-1]
            if not _HARD_PARALLEL_NEGATED_PREFIX_PATTERN.search(clause_prefix):
                return True
            start = lowered.find(needle, start + len(needle))
    return False


def _agent_preference_unresolved(text: str) -> bool:
    for clause in _instruction_clauses(text):
        nouns = []
        for index, match in enumerate(_PREFERENCE_NOUN_PATTERN.finditer(clause)):
            if index >= _MAX_REQUEST_MATCHES_PER_CLAUSE:
                break
            if not _DESCRIPTION_NEXT_PATTERN.match(clause, match.end()):
                nouns.append(match)
        if any(match.group("single") for match in nouns):
            return True
        if nouns and _PREFERENCE_NEGATION_PATTERN.search(clause):
            return True
    return False


def _agent_preference(
    text: str,
    *,
    hard_parallel: bool,
    opt_out: bool,
    requested: bool,
) -> str:
    if hard_parallel:
        return "hard-real-parallel"
    if opt_out and requested:
        return "conflicting"
    if opt_out:
        return "single-agent"
    if requested:
        return "multi-agent"
    if _agent_preference_unresolved(text):
        return "unclear"
    return "none"


EXPLICIT_HELPER_TERMS = (
    "使用 helper",
    "启动 helper",
    "使用子 agent",
    "启动子 agent",
    "use a helper",
    "spawn a helper",
    "use a subagent",
    "spawn a subagent",
)


def _helper_term_regex(term: str) -> str:
    escaped = re.escape(term)
    if not term.isascii():
        escaped = escaped.replace(r"\ ", " ?")
    return rf"(?<![A-Za-z0-9_]){escaped}s?(?![A-Za-z0-9_])"


_EXPLICIT_HELPER_TERM_PATTERN = re.compile(
    "|".join(_helper_term_regex(term) for term in EXPLICIT_HELPER_TERMS),
    re.IGNORECASE,
)
PARALLEL_HINT_TERMS = (
    "中型任务",
    "medium task",
    "跨模块",
    "多模块",
    "cross-module",
    "cross module",
    "repository-wide",
    "全仓调查",
)
HARD_REAL_PARALLEL_TERMS = (
    "必须真实并行",
    "真实并行，否则",
    "必须使用真实子 agent",
    "must use real subagents",
    "real parallel required",
)
_WIZARD_INVOCATION = re.compile(r"^\s*[$/@]wuyong-task-wizard\s+")
TRIVIAL_TASK_PATTERNS = (
    re.compile(
        r"^\s*(?:请\s*)?(?:修改|修复|修正|更正)\s*[`'\"]?(?:README(?:\.md)?|文档)[`'\"]?"
        r"(?:\s*[中里内])?(?:\s*的)?(?:\s*[一1]\s*[个处])?\s*(?:错别字|拼写(?:错误)?|typo)"
        r"\s*[。.!]?\s*$",
        re.IGNORECASE,
    ),
    re.compile(
        r"^\s*(?:请)?(?:修改|修复|更正)?.{0,6}(?:单文件).{0,12}"
        r"(?:一行|单行).{0,12}(?:错别字|拼写错误|typo|文本替换)\s*[。.!]?\s*$",
        re.IGNORECASE,
    ),
    re.compile(r"^\s*(?:请)?(?:修改单个配置值|简单配置值修改)\s*[。.!]?\s*$", re.IGNORECASE),
    re.compile(r"^\s*(?:请)?(?:机械(?:式)?\s*rename|mechanical\s+rename)\s*[。.!]?\s*$", re.IGNORECASE),
    re.compile(
        r"^\s*(?:please\s+)?(?:fix|correct|change)\s+(?:(?:a|one|the)\s+)?"
        r"(?:README(?:\.md)?\s+(?:one\s+)?typo|typo\s+in\s+(?:the\s+)?README(?:\.md)?)"
        r"\s*[.!]?\s*$",
        re.IGNORECASE,
    ),
    re.compile(r"^\s*(?:请)?(?:格式化|format)\s+(?:README(?:\.md)?|单个文件|one\s+file)\s*[。.!]?\s*$", re.IGNORECASE),
)
LEGACY_PROVIDER_TERMS = (
    f"使用 {RETIRED_PROVIDER_WORD}",
    f"use {RETIRED_PROVIDER_WORD}",
    f"${RETIRED_PROVIDER_WORD}:",
    f"/{RETIRED_PROVIDER_WORD}:",
    f"@{RETIRED_PROVIDER_WORD}:",
)
COMMIT_ACTION_RE = re.compile(
    r"提交|(?<![A-Za-z0-9_])(?:git\s+)?commit(?![A-Za-z0-9_])",
    re.IGNORECASE,
)
PUSH_ACTION_RE = re.compile(
    r"推送|(?<![A-Za-z0-9_])(?:git\s+)?push(?![A-Za-z0-9_])",
    re.IGNORECASE,
)
READONLY_GIT_CONTEXT_RE = re.compile(
    r"分析|解释|说明|排查|诊断|调查|查看|读取|检查|审查|为什么|原因|失败|报错|"
    r"日志|记录|历史|状态|是否|能否|应该|命令含义|文档|示例|提及|输出|展示|显示|打印|"
    r"\b(?:analy[sz]e|explain|investigate|diagnose|why|reason|failed|failure|"
    r"error|log|view|read|inspect|check|history|status|should|can|could|would|"
    r"meaning|documentation|example|mention|review|show|print|output|display)\b",
    re.IGNORECASE,
)
NON_EXECUTION_GIT_CONTEXT_RE = re.compile(
    r"(?:不要|禁止|不准|无需|不用)\s*(?:运行|执行)(?:任何\s*)?(?:命令|command)|"
    r"只\s*(?:输出|展示|显示|打印)|"
    r"是否\s*(?:要|需要|应该)?|"
    r"\b(?:do\s+not|don't|dont|never)\s+(?:run|execute)\s+(?:any\s+)?commands?\b|"
    r"\b(?:only\s+)?(?:show|print|output|display)\b|"
    r"\b(?:review\s+)?whether\s+to\b",
    re.IGNORECASE,
)
READONLY_RISK_CONTEXT_RE = re.compile(
    READONLY_GIT_CONTEXT_RE.pattern
    + r"|\b(?:compare|review|research|describe|discuss)\b"
    + r"|(?:\u5206\u6790|\u89e3\u91ca|\u8bf4\u660e|\u6bd4\u8f83|\u4e3a\u4ec0\u4e48|"
      r"\u539f\u56e0|\u5931\u8d25|\u67e5\u770b|\u68c0\u67e5|\u5ba1\u67e5|\u7814\u7a76|\u6587\u6863|\u7b56\u7565)",
    re.IGNORECASE,
)
HIGH_RISK_ACTION_REQUEST_RE = re.compile(
    r"^\s*(?:deploy|release|publish|migrate|modify|write|delete|"
    r"restart|scale|export|dump|copy|purchase|buy|pay|charge|remove)\b"
    r"|(?:[;,.!?]\s*|\b(?:please|now|then|and\s+then|after\s+that|"
    r"execute|run|perform|can\s+you|could\s+you|would\s+you|need\s+to)\s+)"
    r"(?:\w+\s+){0,4}(?:deploy|release|publish|migrate|modify|write|delete|"
    r"restart|scale|export|dump|copy|purchase|buy|pay|charge|remove)\b"
    r"|^\s*(?:\u90e8\u7f72|\u53d1\u5e03|\u8fc1\u79fb|\u4fee\u6539|\u5199\u5165|"
    r"\u5220\u9664|\u91cd\u542f|\u5bfc\u51fa|\u8d2d\u4e70|\u652f\u4ed8)"
    r"|(?:[\uff0c\u3002\uff1b;]\s*|(?:\u8bf7|\u7acb\u5373|\u73b0\u5728|"
    r"\u7136\u540e|\u6267\u884c|\u76f4\u63a5|\u5e2e\u6211)\s*)"
    r"(?:\u90e8\u7f72|\u53d1\u5e03|\u8fc1\u79fb|\u4fee\u6539|\u5199\u5165|"
    r"\u5220\u9664|\u91cd\u542f|\u5bfc\u51fa|\u8d2d\u4e70|\u652f\u4ed8)",
    re.IGNORECASE,
)
EXPLICIT_ACTION_PREFIX_RE = re.compile(
    r"(?:请|执行|立即|现在|然后|随后|之后|再|重新|直接|后|并|"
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
    r"(?:不要|不|禁止|不准|无需|不用|不应该)\s*(?:(?:运行|执行)\s*)?(?:git\s+)?(?:commit|提交)|"
    r"(?:do not|don't|dont|never|without|no)\s+(?:git\s+)?commit",
    re.IGNORECASE,
)
PUSH_NEGATED_RE = re.compile(
    r"(?:不要|不|禁止|不准|无需|不用|不应该)\s*(?:(?:运行|执行)\s*)?(?:git\s+)?(?:push|推送)|"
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
    ("bugfix", ("修 bug", "bug", "报错", "复现", "失败", "修复", "异常", "fix")),
    (
        "code-analysis",
        ("分析代码", "分析仓库", "架构", "代码依赖", "接口", "数据流", "code map", "architecture"),
    ),
    ("healthcheck", ("健康检查", "自检", "healthcheck", "run_all_checks")),
    (
        "direct-task",
        ("小任务", "小功能", "加一个", "开发一个", "实现", "补测试", "改一个", "small task", "small feature"),
    ),
)


def _contains_any(text: str, terms: tuple[str, ...]) -> bool:
    lowered = text.lower()
    return any(term.lower() in lowered for term in terms)


def _project_intelligence_intent(task_intent: str | None) -> dict[str, Any] | None:
    normalized = str(task_intent or "").strip().casefold().replace("-", "_")
    profile = PROJECT_INTELLIGENCE_INTENTS.get(normalized)
    return dict(profile) if profile is not None else None


def _diagram_requested(text: str, task_intent: str | None) -> bool:
    joined = " ".join(part for part in (text, task_intent or "") if part)
    if DIAGRAM_NEGATIVE_RE.search(joined):
        return False
    normalized_intent = str(task_intent or "").strip().casefold()
    if normalized_intent in DIAGRAM_TASK_INTENTS:
        return True
    return bool(
        (
            DIAGRAM_DRAW_ACTION_RE.search(joined)
            and DIAGRAM_TYPE_RE.search(joined)
        )
        or (
            DIAGRAM_ARTIFACT_ACTION_RE.search(joined)
            and DIAGRAM_ARTIFACT_RE.search(joined)
        )
    )


def _is_high_confidence_trivial(text: str) -> bool:
    """Return true only for narrow, explicit, investigation-free edits."""

    # Only the size heuristic ignores the host prefix. Policy sees the original text.
    task = _WIZARD_INVOCATION.sub("", text, count=1)
    return any(pattern.search(task) for pattern in TRIVIAL_TASK_PATTERNS)


def detect_host_environment(
    environ: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Return a read-only descriptive Host environment observation."""

    env = os.environ if environ is None else environ
    for host_id, keys in HOST_ENV_SIGNALS:
        matched = [
            key
            for key in keys
            if str(env.get(key) or "").strip()
            and str(env.get(key) or "").strip().lower() not in {"0", "false"}
        ]
        if matched:
            return {
                "host": host_id,
                "matched_env_keys": matched,
                "supported": host_id in SUPPORTED_HOSTS,
                "attestation": False,
            }
    return {
        "host": "generic",
        "matched_env_keys": [],
        "supported": False,
        "attestation": False,
    }


def _project_host_delegation(
    explicit_availability: bool | None,
) -> dict[str, str]:
    """Project an explicit override or the installed read-only Host probe."""

    if explicit_availability is not None:
        return {
            "status": "available" if explicit_availability else "unavailable",
            "source": "explicit-compatibility-override",
        }
    try:
        capability = importlib.import_module(
            "codexmgr.services.host_delegation_capability"
        )
        probe = getattr(capability, "probe_current_host_delegation")
    except (ImportError, AttributeError):
        return {"status": "unknown", "source": "installed-capability-probe-unavailable"}
    try:
        observation = probe()
    except Exception:
        return {"status": "unknown", "source": "installed-capability-probe-unobservable"}
    if not isinstance(observation, Mapping):
        return {"status": "unknown", "source": "installed-capability-probe-invalid-result"}
    status = observation.get("status")
    source = observation.get("source")
    if status not in {"available", "unavailable", "unknown"} or not isinstance(source, str):
        return {"status": "unknown", "source": "installed-capability-probe-invalid-result"}
    return {"status": status, "source": source}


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


def _architecture_requested(text: str, task_intent: str | None) -> bool:
    """Recognize unnegated architecture intent within a single request clause."""

    if (task_intent or "").strip().casefold() == "architecture":
        return True
    for raw_clause in ARCHITECTURE_CLAUSE_SPLIT_RE.split(text):
        clause = ARCHITECTURE_REJECTED_ALTERNATIVE_RE.split(
            raw_clause,
            maxsplit=1,
        )[0]
        if not clause.strip():
            continue
        requested = (
            _contains_any(clause, ARCHITECTURE_TERMS)
            or bool(MENTION_ARCHITECTURE_RE.search(clause))
            or bool(ARCHITECTURE_INTENT_RE.search(clause))
        )
        if (
            requested
            and not ARCHITECTURE_NEGATIVE_RE.search(clause)
            and not ARCHITECTURE_MENTION_ONLY_RE.search(clause)
        ):
            return True
    return False


def _code_review_route(text: str, task_intent: str | None) -> str | None:
    normalized_intent = str(task_intent or "").strip().casefold()
    explicit_intent = CODE_REVIEW_INTENTS.get(normalized_intent)
    if explicit_intent:
        return explicit_intent
    joined = " ".join(part for part in (text, task_intent or "") if part).casefold()
    if not (
        EXPLICIT_CODE_REVIEW_RE.search(joined)
        or MENTION_CODE_REVIEW_RE.search(joined)
        or _contains_any(joined, CODE_REVIEW_TERMS)
    ):
        return None
    if _contains_any(joined, ("review_full", "review-full", "full review", "\u5168\u91cf\u5ba1\u67e5")):
        return "REVIEW_FULL"
    if _contains_any(
        joined,
        (
            "review_targeted",
            "review-targeted",
            "targeted review",
            "bug hunt",
            "\u5b9a\u4f4d bug",
        ),
    ):
        return "REVIEW_TARGETED"
    return "REVIEW_DELTA"


def _simplified_technical_chinese_requested(text: str, task_intent: str | None) -> bool:
    # An explicit refusal takes precedence over automatic discovery and modifiers.
    if STC_NEGATIVE_RE.search(text):
        return False
    if (task_intent or "").strip().casefold() == "simplified-technical-chinese" or EXPLICIT_STC_RE.search(text):
        return True
    for clause in re.split(r"[。；;!?！？\r\n]+", text):
        # A separately stated preservation constraint is not a request to rewrite
        # the quoted original. Keep the other clauses together so language and
        # writing constraints still apply across commas.
        clause = "，".join(
            part for part in re.split(r"[，,]", clause)
            if not STC_PRESERVED_ORIGINAL_RE.fullmatch(part.strip())
        )
        if STC_OUTSIDE_SCOPE_RE.search(clause):
            continue
        if STC_METHOD_RE.search(clause) or re.fullmatch(STC_NAME, clause.strip(), re.IGNORECASE):
            return True
        if re.search(r"英文|英语|\benglish\b", clause, re.IGNORECASE) and not re.search(r"中文|汉语|\bchinese\b", clause, re.IGNORECASE):
            continue
        chinese = re.search(r"[\u3400-\u9fff]|\bchinese\b", clause, re.IGNORECASE)
        if chinese and (STC_WRITING_RE.search(clause) or STC_WORDING_CHECK_RE.search(clause)) and STC_DOCUMENT_RE.search(clause):
            return True
    return False


def _less_ai_tone_requested(text: str, task_intent: str | None) -> bool:
    # Declining this writing support takes precedence even over explicit intent.
    if LESS_AI_TONE_NEGATIVE_RE.search(text):
        return False
    editable_request = "，".join(
        part for part in re.split(r"[，,。；;!?！？\r\n]+", text)
        if not STC_PRESERVED_ORIGINAL_RE.fullmatch(part.strip())
    )
    if PROSE_LITERAL_OUTPUT_RE.search(editable_request):
        return False
    if (task_intent or "").strip().casefold() == "less-ai-tone" or EXPLICIT_LESS_AI_TONE_RE.search(text):
        return True
    for clause in re.split(r"[，,。；;!?！？\r\n]+", text):
        # Local exclusions describe only their own clause: retaining a quotation or
        # discussing how to write does not cancel a separate positive prose request.
        if STC_PRESERVED_ORIGINAL_RE.fullmatch(clause.strip()):
            continue
        if PROSE_NONWRITING_RE.search(clause):
            continue
        if LESS_AI_TONE_INTENT_RE.search(clause):
            return True
        if PROSE_WRITING_RE.search(clause) and PROSE_DOCUMENT_RE.search(clause):
            return True
    return False


def _image_requested(text: str, task_intent: str | None) -> bool:
    if re.search(r"(?:不要|不用|无需|禁止|skip|do\s+not).{0,12}(?:生图|生成图片|图像生成|修图|(?:(?<![\w/\\.-])[$@/]?wuyong-image\b(?![/\\])))", text, re.IGNORECASE):
        return False
    if EXPLICIT_IMAGE_RE.search(text) or (task_intent or '').casefold() == 'image':
        return True
    if re.search(r"(?:实现|修复|开发|重构|维护|更新).{0,40}(?:图像生成|生图|修图|image).{0,24}(?:代码|脚本|适配器|路由|skill|技能|API|接口)", text, re.IGNORECASE):
        return False
    return bool(re.search(
        r"(?:生成|制作|创建|画|绘制).{0,16}(?:图片|图像|插画|头像|海报|照片|图标)|"
        r"(?:编辑|修改|重绘|处理).{0,12}(?:这张|图片|图像|照片)|生图|修图|去除背景|透明背景|"
        r"\b(?:generate|create|draw|edit|restyle)\b.{0,30}\b(?:image|picture|photo|illustration|icon|poster)\b",
        text, re.IGNORECASE))


_MEDIA_REQUESTS = {
    "wuyong-vedio": re.compile(
        r"一句话生视频|"
        r"(?:生成|制作|做|创建|剪辑|渲染|导出|转成|转为).{0,28}(?:视频|短片|宣传片|动画|MP4)|"
        r"\b(?:make|create|generate|render|edit|export)\b.{0,40}\b(?:video|animation|mp4)\b",
        re.IGNORECASE,
    ),
    "wuyong-voice": re.compile(
        r"(?:本地|离线|请|帮我)?转写.{0,15}(?:录音|音频|WAV)|(?:按|根据).{0,15}画面.{0,10}配音|"
        r"(?:配|带)(?:中文|英文)?旁白|"
        r"(?:合成|生成|制作|录制|转成|转为|添加|加上|带上|包含).{0,20}(?:语音|配音|旁白|人声)|"
        r"(?:给|为).{1,20}配音|文字转语音|(?:帮我|请|并)配音|"
        r"\b(?:synthesize|generate|produce|add)\b.{0,32}\b(?:speech|voice[ -]?over|narration)\b",
        re.IGNORECASE,
    ),
}
_VIDEO_DUB = re.compile(
    r"(?:给|为|把).{0,20}(?:视频|影片|短片|录屏|宣传片|动画|\.mp4).{0,18}(?:配音|配旁白|加上?旁白)|"
    r"(?:视频|影片|短片|录屏)(?:自动|重新|添加|加上)?配音|"
    r"\b(?:dub|add (?:a )?voice[ -]?over to)\b.{0,32}\b(?:video|film|footage|mp4)\b",
    re.IGNORECASE,
)
_VIDEO_ANALYSIS = re.compile(
    r"(?:分析|拆解|解读|反推|逆向|提取|拆分).{0,24}(?:影片|视频|短片|分镜|电影|镜头语言)|"
    r"(?:视频|影片|短片|电影|分镜|镜头语言).{0,20}(?:分析|拆解|解读|反推|逆向|提取分镜)|"
    r"\b(?:analyze|analyse|break down|reverse[- ]engineer)\b.{0,32}\b(?:video|film|footage|storyboard)\b",
    re.IGNORECASE,
)
_MEDIA_OTHER_TASK = re.compile(
    r"(?:如何|怎么|能否|可否|可以.{0,24}吗|是否|比较|对比|计费|收费|多少钱|为什么|推荐工具|工具推荐|"
    r"开发|实现|重构|修复|单元测试|适配器|生成器|编辑器|播放器|渲染库|讨论|可行性|原理|有哪些|能不能|"
    r"(?:视频|影片|音频|语音|配音)(?:生成|合成|分析|渲染|拆解)?(?:接口|代码|数据库))|"
    r"\b(?:how to|compare|implement|debug|tutorial)\b",
    re.IGNORECASE,
)
_MEDIA_TEXT_OUTPUT = re.compile(
    r"(?:视频|短片|宣传片|动画|配音|语音|旁白).{0,5}(?:文稿|解说词|台词|脚本|文案|提示词|教程)|"
    r"\b(?:video|voice[ -]?over)\s+(?:script|prompt)\b",
    re.IGNORECASE,
)


def _media_requested(name: str, text: str, task_intent: str | None) -> bool:
    intent = "video" if name == "wuyong-vedio" else "voice"
    explicit = re.compile(rf"(?<![\w/\\.-])[$@/]{name}\b(?![/\\])", re.IGNORECASE)
    requested = False
    for clause in re.split(r"[，,。；;!?！？\r\n]+|(?=不要|不用|无需|禁止|不需要|跳过|不配音|\bwithout\b)", text):
        if re.search(r"不要|不用|无需|禁止|不需要|跳过|不配音|别给|\b(?:skip|without|do not|don't)\b", clause, re.I):
            if (explicit.search(clause) or _MEDIA_REQUESTS[name].search(clause)
                    or (intent == "voice" and re.search(r"配音|旁白|语音|voice[ -]?over", clause, re.I))):
                return False
            continue
        if explicit.search(clause):
            requested = True
            continue
        if _MEDIA_OTHER_TASK.search(clause):
            continue
        if intent == "video" and _VIDEO_ANALYSIS.search(clause):
            requested = True
        if not _MEDIA_TEXT_OUTPUT.search(clause) and (_VIDEO_DUB.search(clause) or _MEDIA_REQUESTS[name].search(clause)):
            requested = True
    return requested or (task_intent or "").casefold() == intent


def _domain_discoverable_skills(text: str, task_intent: str | None) -> list[str]:
    joined = " ".join(part for part in (text, task_intent or "") if part)
    selected: list[str] = []
    if _simplified_technical_chinese_requested(text, task_intent):
        selected.append("wuyong-simplified-technical-chinese")
    explicit_code_map = bool(EXPLICIT_CODE_MAP_RE.search(joined))
    explicit_architecture = bool(EXPLICIT_ARCHITECTURE_RE.search(joined))
    explicit_business_map = bool(EXPLICIT_BUSINESS_MAP_RE.search(joined))
    explicit_business_knowledge = bool(EXPLICIT_BUSINESS_KNOWLEDGE_RE.search(joined))
    internal_business_knowledge_modifier = (
        (task_intent or "").strip().casefold() == "business-knowledge"
    )
    code_map_composite = _contains_any(
        joined, FRONTEND_SOURCE_SUBJECT_TERMS
    ) and _contains_any(joined, SOURCE_STRUCTURE_EVIDENCE_TERMS)
    business_provenance_composite = _contains_any(
        joined, CLAIM_GOVERNANCE_TERMS
    ) and _contains_any(joined, SOURCE_GOVERNANCE_TERMS)
    frontend_business_composite = _contains_any(
        joined, FRONTEND_BUSINESS_SUBJECT_TERMS
    ) and _contains_any(joined, BUSINESS_BEHAVIOR_TERMS)
    business_knowledge_composite = _contains_any(
        joined, ("business map", "业务地图")
    ) and _contains_any(
        joined,
        (
            "联网补充",
            "扩展行业",
            "业务背景知识",
            "行业标准",
            "失败模式",
            "research domain knowledge",
            "expand industry",
        ),
    )
    code_map_requested = (
        _contains_any(joined, CODE_MAP_TERMS)
        or bool(MENTION_CODE_MAP_RE.search(joined))
        or code_map_composite
    )
    architecture_requested = _architecture_requested(joined, task_intent)
    business_map_requested = (
        _contains_any(joined, BUSINESS_MAP_TERMS)
        or bool(MENTION_BUSINESS_MAP_RE.search(joined))
        or business_provenance_composite
        or frontend_business_composite
    )
    business_knowledge_requested = (
        _contains_any(joined, BUSINESS_KNOWLEDGE_TERMS)
        or business_knowledge_composite
        or internal_business_knowledge_modifier
    )
    ordinary_task_only = _contains_any(
        joined, BUSINESS_KNOWLEDGE_ORDINARY_TASK_TERMS
    ) and not _contains_any(joined, BUSINESS_KNOWLEDGE_RESEARCH_MARKERS)
    if explicit_code_map or (
        code_map_requested and not CODE_MAP_NEGATIVE_RE.search(joined)
    ):
        selected.append("wuyong-code-map")
    if explicit_architecture or architecture_requested:
        selected.append("wuyong-architecture")
    if explicit_business_map or (
        business_map_requested
        and not business_knowledge_requested
        and not BUSINESS_MAP_NEGATIVE_RE.search(joined)
    ):
        selected.append("wuyong-business-map")
    if explicit_business_knowledge or (
        business_knowledge_requested
        and not ordinary_task_only
        and not BUSINESS_KNOWLEDGE_NEGATIVE_RE.search(joined)
    ):
        selected.append("wuyong-business-knowledge")
    if _code_review_route(joined, task_intent):
        selected.append("wuyong-code-review")
    if _less_ai_tone_requested(text, task_intent):
        selected.append("wuyong-less-ai-tone")
    if _image_requested(text, task_intent):
        selected.append("wuyong-image")
    selected.extend(name for name in _MEDIA_REQUESTS if _media_requested(name, text, task_intent))
    return selected


def _agent_context_plan(
    primary: str | None,
    text: str,
    task_intent: str | None,
) -> dict[str, Any]:
    """Select bounded existing Map projections without admitting a lifecycle."""
    joined = " ".join(part for part in (text, task_intent or "") if part)
    intent_profile = _project_intelligence_intent(task_intent)
    explicit_sources: list[str] = list(
        intent_profile.get("context_sources", []) if intent_profile else []
    )
    if not intent_profile:
        if EXPLICIT_CODE_MAP_RE.search(joined):
            explicit_sources.append("code_map")
        if EXPLICIT_BUSINESS_MAP_RE.search(joined):
            explicit_sources.append("business_map")
        if EXPLICIT_BUSINESS_KNOWLEDGE_RE.search(joined):
            explicit_sources.append("business_knowledge")

    selection_mode = "intent-contract" if intent_profile else "explicit" if explicit_sources else "auto"
    sources = list(explicit_sources)
    if not sources and primary and not _is_high_confidence_trivial(joined):
        discoverable = set(_domain_discoverable_skills(text, task_intent))
        if "wuyong-code-review" in discoverable:
            if not CODE_MAP_NEGATIVE_RE.search(joined):
                sources.append("code_map")
            if not BUSINESS_MAP_NEGATIVE_RE.search(joined):
                sources.append("business_map")
        elif "wuyong-architecture" in discoverable:
            if not CODE_MAP_NEGATIVE_RE.search(joined):
                sources.append("code_map")
            if not BUSINESS_MAP_NEGATIVE_RE.search(joined):
                sources.append("business_map")
        else:
            if (
                (
                    primary in {"bugfix", "code-analysis", "takeover"}
                    or _contains_any(joined, AGENT_CONTEXT_IMPLEMENTATION_TERMS)
                )
                and not CODE_MAP_NEGATIVE_RE.search(joined)
            ):
                sources.append("code_map")
            if (
                "wuyong-code-map" in discoverable
                and not CODE_MAP_NEGATIVE_RE.search(joined)
            ):
                sources.append("code_map")
            if (
                "wuyong-business-map" in discoverable
                and not BUSINESS_MAP_NEGATIVE_RE.search(joined)
            ):
                sources.append("business_map")
            if (
                "wuyong-business-knowledge" in discoverable
                and not BUSINESS_KNOWLEDGE_NEGATIVE_RE.search(joined)
                and not BUSINESS_MAP_NEGATIVE_RE.search(joined)
            ):
                sources.extend(("business_map", "business_knowledge"))
        if (
            _contains_any(joined, AGENT_CONTEXT_BUSINESS_TERMS)
            and not BUSINESS_MAP_NEGATIVE_RE.search(joined)
        ):
            if not CODE_MAP_NEGATIVE_RE.search(joined):
                sources.append("code_map")
            sources.append("business_map")
        if (
            _contains_any(joined, AGENT_CONTEXT_KNOWLEDGE_TERMS)
            and not BUSINESS_KNOWLEDGE_NEGATIVE_RE.search(joined)
            and not BUSINESS_MAP_NEGATIVE_RE.search(joined)
        ):
            if not CODE_MAP_NEGATIVE_RE.search(joined):
                sources.append("code_map")
            sources.extend(("business_map", "business_knowledge"))
    sources = [
        item
        for item in ("code_map", "business_map", "business_knowledge")
        if item in set(sources)
    ]
    return {
        "enabled": bool(sources),
        "mode": "task-scoped-read-only",
        "selection_mode": selection_mode,
        "sources": sources,
        "entrypoint": AGENT_CONTEXT_ENTRYPOINT,
        "budget_tokens": {
            "main": AGENT_CONTEXT_MAIN_MAX_TOKENS,
            "helper": AGENT_CONTEXT_HELPER_MAX_TOKENS,
        },
        "output": "stdout-json",
        "persistence": "none",
        "build": False,
        "refresh": False,
        "research": False,
        "network": False,
        "consumer": "wizard-host-explicit-invocation",
        "automatic_consumer": False,
        "helper_binding_required": [
            "assignment_id",
            "agent_identity_ref",
            "selector_digest",
        ],
    }


def _browser_plan(text: str, task_intent: str | None, *, permitted: bool = True) -> dict[str, Any]:
    joined = text + " " + (task_intent or "")
    browser_negative = bool(re.search(r"(?:不要|不用|禁止|不使用)\s*(?:(?:使用|用)\s*)?(?:任何\s*)?浏览器|(?:do not|don't|without|disable)\s+(?:use\s+)?(?:a\s+|the\s+)?browser", joined, re.I))
    moli_negative = bool(re.search(r"(?:不要|不用|禁用|禁止|不使用).{0,6}moli|(?:do not|don't|without|disable)\s+(?:use\s+)?moli", joined, re.I))
    relevant = bool(re.search(r"https?://|浏览器|网页|网站|爬取|截图|browser|playwright|puppeteer|\bcdp\b|web\s*(?:fetch|search|page|site)", joined, re.I))
    browser_choice = re.sub(r"(?:不要|不用|禁用|禁止|不使用)\s*(?:使用\s*)?(?:Chrome|Chromium|Safari|Firefox|Edge|宿主浏览器)|(?:do not|don't|without|disable)\s+(?:use\s+)?(?:the\s+)?(?:Chrome|Chromium|Safari|Firefox|Edge|host browser)", "", joined, flags=re.I)
    explicit_host = bool(re.search(r"(?:使用|用|通过|指定|打开|在).{0,8}(?:Chrome|Chromium|Safari|Firefox|Edge|宿主浏览器)|(?:use|using|via|in|open)\s+(?:the\s+)?(?:Chrome|Chromium|Safari|Firefox|Edge|host browser)|登录态|已登录|现有标签|当前标签|existing (?:tab|browser)|logged.in", browser_choice, re.I))
    status = "not-required" if not relevant or browser_negative else "blocked" if not permitted else "host-browser-requested" if explicit_host or moli_negative else "requested"
    return {"status": status, "preferred_provider": "moli", "mode": "headless",
            "entrypoint": "wuyong-task-wizard/internal-runtime/browser/moli_browser.py",
            "reference": "wuyong-task-wizard/references/browser.md",
            "resolution": "verified-managed-runtime-only", "runtime_install": "forbidden",
            "fallback": "authorized-host-browser-on-unavailable-or-unsupported",
            "explicit_browser_choice_wins": True}


def _context_plans(primary: str | None, text: str, task_intent: str | None, *, permitted: bool) -> dict[str, Any]:
    """Select Map sources once and reuse them for the bounded XERJ request."""
    joined = " ".join((text, task_intent or ""))
    negative = bool(re.search(r"(?:不要|不用|禁用|禁止|不使用).{0,12}(?:xerj|索引|检索)|(?:do not|don't|disable|without).{0,16}(?:xerj|index|search)", joined, re.I))
    frozen = _contains_any(joined, ("只读", "readonly", "read-only", "不写入", "禁止写入", "no writes"))
    map_plan = _agent_context_plan(primary, text, task_intent)
    relevant = "code_map" in map_plan["sources"] or _contains_any(joined, ("xerj", "本地代码检索", "local code search"))
    enabled = bool(permitted and primary and relevant and not negative and not frozen and not _is_high_confidence_trivial(joined) and primary not in {"publish.push", "healthcheck", "project-init"})
    search_plan = {
        "enabled": enabled,
        "provider": "xerj",
        "capability": "local-code-search",
        "entrypoint": "wuyong-task-wizard/internal-runtime/local-search/xerj_search.py",
        "consumer": "wizard-host-explicit-invocation",
        "automatic_consumer": False,
        "invocation_required_when_enabled": True,
        "mode": "bounded-task-source-projection",
        "paths": "host-selected-workspace-relative-files-or-directories",
        "budget": {"max_files": 128, "max_source_bytes": 4194304, "timeout_seconds": 45, "max_passages": 5},
        "network": "owned-loopback-only",
        "persistent_service": False,
        "persistent_index": False,
        "install_during_task": False,
        "map_authority": False,
        "fallback": "rg-and-targeted-source-read",
        "disabled_reason": "readonly-or-frozen" if frozen else "explicit-opt-out" if negative else "policy" if not permitted else "unrelated-or-trivial" if not enabled else None,
    }
    return {"agent_context_plan": map_plan, "local_search_plan": search_plan}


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


def _decision_metadata(
    current_user_interactions: int = 0,
) -> dict[str, Any]:
    """Return conversation UX policy plus the best-effort session-store contract."""
    current = max(0, min(int(current_user_interactions), MAX_USER_INTERACTIONS_PER_TASK))
    return {
        "interaction_policy": {
            "default": DEFAULT_USER_INTERACTIONS,
            "maximum": MAX_USER_INTERACTIONS_PER_TASK,
            "current": current,
            "remaining": MAX_USER_INTERACTIONS_PER_TASK - current,
            "count_source": "current_conversation",
            "session_required": False,
        },
        "decision_policy": dict(DECISION_POLICY),
        "wizard_session_persistence": dict(WIZARD_SESSION_PERSISTENCE),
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


def _match_is_quoted(text: str, start: int, end: int) -> bool:
    """Return whether an action mention is contained in a quoted/code span."""

    for opener, closer in (
        ("`", "`"),
        ('"', '"'),
        ("'", "'"),
        ("“", "”"),
        ("‘", "’"),
        ("「", "」"),
        ("『", "』"),
    ):
        prefix = text[:start]
        if opener == closer:
            last_open = prefix.rfind(opener)
            if (
                opener == "'"
                and 0 < last_open < len(prefix) - 1
                and prefix[last_open - 1].isalnum()
                and prefix[last_open + 1].isalnum()
            ):
                # Apostrophes in contractions such as "don't" are not quotes.
                continue
            if prefix.count(opener) % 2 and text.find(closer, end) >= 0:
                return True
            continue
        open_at = prefix.rfind(opener)
        close_before = prefix.rfind(closer)
        if open_at > close_before and text.find(closer, end) >= 0:
            return True
    return False


def _text_action_authorized(text: str, action_re: re.Pattern[str]) -> bool:
    matches = list(action_re.finditer(text))
    if not matches:
        return False
    for match in matches:
        if _match_is_quoted(text, match.start(), match.end()):
            continue
        prefix = text[max(0, match.start() - 32) : match.start()]
        if NON_EXECUTION_GIT_CONTEXT_RE.search(text):
            continue
        if EXPLICIT_ACTION_PREFIX_RE.search(prefix):
            return True
        if not READONLY_GIT_CONTEXT_RE.search(text):
            return True
    return False


def _publish_authorization(
    text: str,
    task_intent: str | None,
    *,
    publish_authorized: bool,
) -> tuple[bool, bool]:
    """Return separately authorized commit/push scopes.

    Direct imperative text is authorization for only the named action. Caller
    flags and normalized intents cannot activate an intent-only publish route,
    override a user negation, or grant execution authority.
    """

    # Caller flags and normalized task intents are routing hints, never
    # publication authority. Only the current user text can grant an action.
    del task_intent, publish_authorized
    lowered = text.lower()
    commit_authorized = _text_action_authorized(text, COMMIT_ACTION_RE)
    push_authorized = _text_action_authorized(text, PUSH_ACTION_RE)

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
    return commit_authorized, push_authorized


def _risk_policy(
    text: str,
    *,
    task_intent: str | None,
    hard_parallel_blocked: bool,
) -> tuple[str, str | None]:
    if hard_parallel_blocked:
        return "block", "real-subagent-hard-precondition-unavailable"
    if _pr_creation_requested(text, task_intent) or _force_push_requested(text):
        return "needs_policy_decision", "explicit-current-user-git-policy-handoff"
    # Keyword presence is not an authorization decision. The canonical Policy
    # engine evaluates the concrete action and the current user instruction.
    if _contains_any(text, HIGH_RISK_TERMS):
        if (
            READONLY_RISK_CONTEXT_RE.search(text)
            and not HIGH_RISK_ACTION_REQUEST_RE.search(text)
        ):
            return "allow", None
        return "needs_policy_decision", "high-risk-action-requires-policy"
    commit_authorized, push_authorized = _publish_authorization(
        text,
        task_intent,
        publish_authorized=False,
    )
    if commit_authorized or push_authorized:
        # The Router only recognizes the requested action. A trusted Host must
        # bind the real current-user message to AuthorizationContext and let
        # canonical Policy allow it before native Git execution.
        return "needs_policy_decision", "explicit-current-user-git-policy-handoff"
    return "allow", None


def _load_independent_review_policy() -> dict[str, Any]:
    raw = INDEPENDENT_REVIEW_POLICY_PATH.read_bytes()
    policy = json.loads(raw.decode("utf-8"))
    if not isinstance(policy, dict):
        raise ValueError("independent review policy must be an object")
    if policy.get("schema_version") != "wuyong-independent-review-policy/v1":
        raise ValueError("independent review policy schema_version is invalid")
    if policy.get("owner") != "wuyong-verification-gate":
        raise ValueError("independent review policy owner is invalid")
    if policy.get("match_mode") != "substring_casefold":
        raise ValueError("independent review policy match_mode is invalid")
    triggers = policy.get("triggers")
    if not isinstance(triggers, list) or len(triggers) != 13:
        raise ValueError("independent review policy must define exactly 13 triggers")
    normalized: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for trigger in triggers:
        if not isinstance(trigger, dict) or set(trigger) != {
            "id",
            "intent_markers",
            "primary_route_ids",
        }:
            raise ValueError("independent review trigger shape is invalid")
        trigger_id = trigger.get("id")
        markers = trigger.get("intent_markers")
        primary_routes = trigger.get("primary_route_ids")
        if not isinstance(trigger_id, str) or not trigger_id or trigger_id in seen_ids:
            raise ValueError("independent review trigger id is invalid or duplicated")
        if (
            not isinstance(markers, list)
            or not markers
            or any(not isinstance(item, str) or not item.strip() for item in markers)
        ):
            raise ValueError(f"independent review markers are invalid: {trigger_id}")
        if not isinstance(primary_routes, list) or any(
            not isinstance(item, str) or not item.strip() for item in primary_routes
        ):
            raise ValueError(f"independent review primary routes are invalid: {trigger_id}")
        seen_ids.add(trigger_id)
        normalized.append(
            {
                "id": trigger_id,
                "intent_markers": [item.casefold() for item in markers],
                "primary_route_ids": primary_routes,
            }
        )
    return {
        "schema_version": policy["schema_version"],
        "sha256": hashlib.sha256(raw).hexdigest(),
        "triggers": normalized,
    }


def _independent_review_requirement(primary: str, text: str) -> dict[str, Any]:
    try:
        policy = _load_independent_review_policy()
    except OSError:
        reason = "policy_read_failed"
    except UnicodeError:
        reason = "policy_encoding_invalid"
    except json.JSONDecodeError:
        reason = "policy_json_invalid"
    except (TypeError, ValueError):
        reason = "policy_contract_invalid"
    else:
        lowered = text.casefold()
        matched = [
            trigger["id"]
            for trigger in policy["triggers"]
            if primary in trigger["primary_route_ids"]
            or any(marker in lowered for marker in trigger["intent_markers"])
        ]
        return {
            "required": bool(matched),
            "primary_route_id": primary,
            "policy_schema_version": policy["schema_version"],
            "policy_sha256": policy["sha256"],
            "matched_trigger_ids": matched,
            "policy_load_status": "loaded",
            "policy_load_fail_closed_reason": None,
            "normalization_sources": ["canonical_13_class_policy"],
            "instruction_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        }
    policy_sha256 = ""
    try:
        policy_sha256 = hashlib.sha256(
            INDEPENDENT_REVIEW_POLICY_PATH.read_bytes()
        ).hexdigest()
    except OSError:
        pass
    return {
        "required": True,
        "primary_route_id": primary,
        "policy_schema_version": "wuyong-independent-review-policy/v1",
        "policy_sha256": policy_sha256,
        "matched_trigger_ids": [],
        "policy_load_status": "fail_closed",
        "policy_load_fail_closed_reason": reason,
        "normalization_sources": ["policy_load_fail_closed"],
        "instruction_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
    }


def _independent_review_required(primary: str, text: str) -> bool:
    """Compatibility projection; canonical metadata is the requirement object."""

    return bool(_independent_review_requirement(primary, text)["required"])


def _workflow_explicit_requested(text: str) -> bool:
    if EXPLICIT_WORKFLOW_RUNTIME_RE.search(text):
        return True
    non_token_terms = tuple(
        term
        for term in WORKFLOW_EXPLICIT_TERMS
        if not term.endswith("wuyong-workflow-runtime")
    )
    return _contains_any(text, non_token_terms)


def _managed_workflow_required(primary: str, text: str, task_intent: str | None) -> bool:
    return bool(
        primary in {"managed-workflow", "task-context.resume"}
        or task_intent in {"workflow-runtime", "bounded-loop", "workflow-state-resume"}
        or _workflow_explicit_requested(text)
        or _contains_any(text, PERSISTENCE_TERMS)
    )


def _infer_primary(text: str, task_intent: str | None) -> str | None:
    if _managed_workflow_required("", text, task_intent):
        return "managed-workflow"
    intent_profile = _project_intelligence_intent(task_intent)
    if intent_profile:
        return str(intent_profile["primary_route_id"])
    if task_intent in DIRECT_ROUTE_IDS:
        return str(task_intent)
    joined = " ".join(part for part in (text, task_intent or "") if part)
    for route, terms in ROUTE_INFERENCE_TERMS:
        if _contains_any(joined, terms):
            return route
    if _contains_any(joined, TEST_EVIDENCE_TERMS):
        return "direct-task"
    if _diagram_requested(text, task_intent):
        return "code-analysis"
    domain_skills = _domain_discoverable_skills(text, task_intent)
    if domain_skills == ["wuyong-code-map"]:
        return "code-analysis"
    if domain_skills:
        return "direct-task"
    return "direct-task" if text.strip() else None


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
    if task_intent in {"check-version", "version-audit", "skill-maintenance"} or _contains_any(
        joined, SKILL_MAINTENANCE_TERMS
    ):
        return "skill-maintenance.version-audit"
    if _project_init_requested(text, task_intent):
        return "project-init"
    if task_intent in {"new-project.agent-friendly", "scaffold"} or _contains_any(
        joined, SCAFFOLD_TERMS
    ):
        return "new-project.agent-friendly"
    return None



def _route_result(
    *,
    primary: str,
    shape: dict[str, Any],
    user_text: str,
    task_intent: str | None,
    publish_authorized: bool,
    real_subagent_available: bool | None,
    useful_parallel_opportunities: int | None,
    active_agent_count: int,
    current_user_interactions: int,
    secondary_route_id: str | None = None,
) -> dict[str, Any]:
    if (
        useful_parallel_opportunities is not None
        and (
            isinstance(useful_parallel_opportunities, bool)
            or not isinstance(useful_parallel_opportunities, int)
            or useful_parallel_opportunities < 0
        )
    ):
        raise ValueError("useful_parallel_opportunities must be a non-negative integer or None")
    if (
        isinstance(active_agent_count, bool)
        or not isinstance(active_agent_count, int)
        or active_agent_count < 1
        or active_agent_count > MAX_CONCURRENT_AGENTS
    ):
        raise ValueError(
            f"active_agent_count must be an integer between 1 and {MAX_CONCURRENT_AGENTS}"
        )
    managed = _managed_workflow_required(primary, user_text, task_intent)
    task_init_action = (
        _project_init_action(user_text, task_intent)
        if primary == "project-init"
        else None
    )
    host_delegation = _project_host_delegation(real_subagent_available)
    host_delegation_status = host_delegation["status"]
    hard_parallel = _hard_real_parallel_requested(user_text)
    parallel_detected = _explicit_parallel_requested(user_text)
    helper_term_detected = _explicit_helper_term_requested(user_text)
    agent_preference = _agent_preference(
        user_text,
        hard_parallel=hard_parallel,
        opt_out=_single_agent_opt_out_requested(user_text),
        requested=parallel_detected or helper_term_detected,
    )
    single_agent_requested = agent_preference == "single-agent"
    preference_request_honored = agent_preference in {"multi-agent", "hard-real-parallel"}
    parallel_requested = parallel_detected and preference_request_honored
    helper_term_requested = helper_term_detected and preference_request_honored
    parallel_hint = bool(
        parallel_requested
        or helper_term_requested
        or _contains_any(user_text, PARALLEL_HINT_TERMS)
    )
    trivial_task = _is_high_confidence_trivial(user_text)
    hard_parallel_blocked = hard_parallel and host_delegation_status == "unavailable"
    risk_decision, risk_reason = _risk_policy(
        user_text,
        task_intent=task_intent,
        hard_parallel_blocked=hard_parallel_blocked,
    )
    engineering_write = bool(shape.get("write_capable")) and (
        task_intent in {"bugfix", "direct-task", "feature", "refactor", "workflow-runtime", "bounded-loop"}
        or _contains_any(user_text, ENGINEERING_WRITE_TERMS)
        or primary in EXPLICIT_REQUEST_ROUTES
    )
    if task_init_action == "validate":
        engineering_write = False
    requested_engineering_write = engineering_write
    if risk_decision != "allow":
        engineering_write = False
    commit_authorized, push_authorized = _publish_authorization(
        user_text,
        task_intent,
        publish_authorized=publish_authorized,
    )
    requested_commit_authorized = commit_authorized
    requested_push_authorized = push_authorized
    if primary != "publish.push":
        commit_authorized = push_authorized = False
        requested_commit_authorized = requested_push_authorized = False
    if risk_decision != "allow":
        # Route classification is not execution authorization. In particular,
        # an explicit commit/push phrase must not bypass a pending Policy
        # decision for a high-risk action.
        commit_authorized = push_authorized = False

    required_skills = ["wuyong-workflow-runtime"] if managed else []
    optional_modules = list(shape.get("optional_modules", []))
    intent_profile = _project_intelligence_intent(task_intent)
    if intent_profile is None and secondary_route_id in {
        "REVIEW_DELTA",
        "REVIEW_FULL",
        "REVIEW_TARGETED",
        "BUG_HUNT",
    }:
        intent_profile = _project_intelligence_intent(secondary_route_id)
    if intent_profile is None and secondary_route_id and secondary_route_id.endswith(".diagram"):
        intent_profile = {
            "route_modifier": "diagram",
            "skills": [],
            "context_sources": [],
            "provider_capabilities": ["diagram"],
            "diagram": True,
        }
    internal_module_routes: list[str] = []
    policy_required = risk_decision == "needs_policy_decision"
    # Publication authorization is handed only to canonical Policy. This route
    # never loads the retired publish Verification/review lifecycle.
    policy_route_id = "high-risk-policy"
    if policy_required:
        internal_module_routes.append(policy_route_id)
    if secondary_route_id and secondary_route_id.endswith(".diagram"):
        optional_modules.append("wuyong-diagram-designer")
    if intent_profile and intent_profile.get("diagram"):
        optional_modules.append("wuyong-diagram-designer")

    status = risk_decision if risk_decision != "allow" else "ok"
    legacy_provider = _legacy_provider_requested(user_text)
    independent_review_requirement = _independent_review_requirement(
        primary,
        user_text,
    )
    opportunistic_parallelism = True
    explicit_helper_request = hard_parallel or parallel_requested or helper_term_requested
    explicit_review_request = "explicit_user_request" in independent_review_requirement.get(
        "matched_trigger_ids", []
    )
    review_self_fallback_due_to_opt_out = bool(
        independent_review_requirement["required"]
        and independent_review_requirement.get("policy_load_status") == "loaded"
        and single_agent_requested
        and not explicit_review_request
    )
    mandatory_independent_review = bool(
        independent_review_requirement["required"]
        and not review_self_fallback_due_to_opt_out
    )
    nontrivial_default_helper = bool(
        risk_decision == "allow"
        and not managed
        and not trivial_task
        and not single_agent_requested
    )
    minimum_helpers_for_activation = (
        MINIMUM_NONTRIVIAL_HELPERS if nontrivial_default_helper else 0
    )
    default_helper_shortfall = max(
        0,
        minimum_helpers_for_activation - (active_agent_count - MAIN_AGENT_SLOTS),
    )
    observed_useful_parallel_opportunities = (
        0 if single_agent_requested else useful_parallel_opportunities or 0
    )
    helper_trigger_reasons = [
        reason
        for reason, matched in (
            ("explicit-user-request", explicit_helper_request),
            ("mandatory-independent-review", mandatory_independent_review),
            ("nontrivial-task-default", nontrivial_default_helper),
            (
                "caller-observed-independent-opportunity",
                observed_useful_parallel_opportunities > 0,
            ),
        )
        if matched
    ]
    parallel_opportunity_discovery_required = bool(
        opportunistic_parallelism
        and risk_decision == "allow"
        and not trivial_task
        and not single_agent_requested
        and useful_parallel_opportunities is None
    )
    effective_useful_parallel_opportunities = (
        max(
            observed_useful_parallel_opportunities,
            MINIMUM_USEFUL_PARALLEL_OPPORTUNITIES
            if explicit_helper_request or mandatory_independent_review
            else 0,
            default_helper_shortfall,
        )
        if risk_decision == "allow"
        else 0
    )
    available_agent_slots = MAX_CONCURRENT_AGENTS - active_agent_count
    temporary_delegation_eligible = bool(
        risk_decision == "allow" and effective_useful_parallel_opportunities > 0
    )
    temporary_delegation_allowed = bool(
        temporary_delegation_eligible
        and available_agent_slots > 0
        and host_delegation_status in {"available", "unknown"}
    )
    temporary_delegation_active = False
    requested_helper_count = (
        min(effective_useful_parallel_opportunities, available_agent_slots)
        if temporary_delegation_allowed and host_delegation_status == "available"
        else MINIMUM_USEFUL_PARALLEL_OPPORTUNITIES
        if temporary_delegation_allowed and host_delegation_status == "unknown"
        else 0
    )
    if managed:
        delegation_execution_mode = "managed-workflow"
    elif risk_decision != "allow":
        delegation_execution_mode = "blocked"
    elif active_agent_count >= 2 and available_agent_slots == 0:
        delegation_execution_mode = "multi-agent-capacity-reached"
    elif active_agent_count >= 2 and requested_helper_count == 0:
        delegation_execution_mode = "multi-agent-already-active"
    elif not temporary_delegation_eligible:
        delegation_execution_mode = "single-agent"
    elif host_delegation_status == "unavailable":
        delegation_execution_mode = "single-agent-fallback"
    elif host_delegation_status == "unknown":
        delegation_execution_mode = "lightweight-spawn-probe"
    else:
        delegation_execution_mode = "spawn-eligible-helper"
    parallel_opportunity_discovery_required = bool(
        parallel_opportunity_discovery_required
        and useful_parallel_opportunities is None
    )
    domain_skills = (
        [] if primary == "project-init" else _domain_discoverable_skills(user_text, task_intent)
    )
    if intent_profile:
        domain_skills.extend(str(item) for item in intent_profile.get("skills", []))
    provider_capabilities = (
        [str(item) for item in intent_profile.get("provider_capabilities", [])]
        if intent_profile
        else []
    )
    result = {
        "status": status,
        "primary_route_id": primary,
        "secondary_route_id": secondary_route_id,
        "route_modifier": intent_profile.get("route_modifier") if intent_profile else None,
        "provider_capability_selection": {
            "status": "requested" if provider_capabilities else "not-required",
            "selection_owner": "provider-hub",
            "capabilities": provider_capabilities,
            "selection_policy": "one-primary-plus-at-most-one-structural-secondary-per-capability",
        },
        "required_route_skills": required_skills,
        "internal_module_routes": internal_module_routes,
        "optional_modules": _unique(optional_modules),
        "optional_discoverable_skills": _unique(domain_skills),
        **_context_plans(primary, user_text, task_intent, permitted=risk_decision == "allow"),
        "browser_plan": _browser_plan(user_text, task_intent, permitted=risk_decision == "allow"),
        "execution_mode": "managed-workflow" if managed else "direct-execution",
        "workflow_control_required": managed,
        "task_persistence_required": managed,
        "runtime_artifacts": "project-local-on-admission" if managed else "none",
        "startup_references_loaded": 0,
        "additional_user_confirmation_required": risk_decision == "needs_user_decision",
        "can_write_by_default": engineering_write,
        "can_commit_by_default": commit_authorized,
        "can_push_by_default": push_authorized,
        "git_write_authorization": {
            # Kept as a compatibility field; caller booleans are never an
            # authorization gate for native Git publication.
            "publish_gate": False,
            "commit": commit_authorized,
            "push": push_authorized,
            "force_push": False,
            "pr_creation": False,
            "new_branch_creation": "explicit-current-user-instruction-only",
            "branch_creation_question": "forbidden",
        },
        "policy_requirement": {
            "required": policy_required,
            "status": "pending" if policy_required else "not_required",
            "route_id": policy_route_id if policy_required else None,
            "authority": "wuyong-policy-enforcer" if policy_required else None,
            "instruction_sha256": (
                hashlib.sha256(user_text.encode("utf-8")).hexdigest()
                if policy_required
                else None
            ),
            "requested_permissions": {
                "write": requested_engineering_write,
                "commit": requested_commit_authorized,
                "push": requested_push_authorized,
                # Requests only: canonical Policy requires action-specific Host authorization.
                "force_push": _force_push_requested(user_text),
                "pr_creation": _pr_creation_requested(user_text, task_intent),
            },
        },
        "policy_decision": (
            {
                "status": "pending",
                "decision": None,
                "authorization_source": None,
                "scope": "current-repository-only",
                "authority": "wuyong-policy-enforcer",
                **({"reason": risk_reason} if risk_reason else {}),
            }
            if policy_required
            else {
                "status": "completed",
                "decision": risk_decision,
                "authorization_source": "explicit-user-engineering-request",
                "scope": "current-repository-only",
                "authority": "wuyong-task-wizard",
                **({"reason": risk_reason} if risk_reason else {}),
            }
        ),
        "parallelization_preference": DELEGATION_POLICY,
        "parallelism_objective": "minimize-wall-clock-time",
        "parallelism": {
            "policy": DELEGATION_POLICY,
            "objective": "minimize-wall-clock-time",
            "explicit_hint": parallel_hint,
            "trivial_override": bool(
                trivial_task and not temporary_delegation_eligible
            ),
            "task_shape_trivial": trivial_task,
            "single_agent_requested": single_agent_requested,
            "agent_preference": agent_preference,
            "preference_model_judgment_required": agent_preference
            in {"conflicting", "unclear"},
            "review_self_fallback_due_to_opt_out": review_self_fallback_due_to_opt_out,
            "nontrivial_default_helper": nontrivial_default_helper,
            "wizard_multi_agent_required": bool(
                explicit_helper_request or mandatory_independent_review
            ),
            "helper_trigger_reasons": helper_trigger_reasons,
            "parallel_opportunity_discovery_required": (
                parallel_opportunity_discovery_required
            ),
            "useful_parallel_opportunities": useful_parallel_opportunities,
            "effective_useful_parallel_opportunities": (
                effective_useful_parallel_opportunities
            ),
            "opportunity_count_source": (
                "caller-observed"
                if useful_parallel_opportunities is not None
                else "explicit-user-request"
                if explicit_helper_request
                else "mandatory-independent-review"
                if mandatory_independent_review
                else "nontrivial-task-default"
                if nontrivial_default_helper
                else "not-yet-observed"
            ),
            "agent_concurrency": {
                "max_concurrent_agents": MAX_CONCURRENT_AGENTS,
                "main_agent_slots": MAIN_AGENT_SLOTS,
                "max_concurrent_helpers": MAX_CONCURRENT_HELPERS,
                "includes_main_agent": True,
                "task_tree_live_agent_count": active_agent_count,
                "task_tree_live_agent_count_source": "host-caller-input",
                "available_agent_slots": available_agent_slots,
                "nested_spawn_counts_toward_limit": True,
                "host_must_enforce_before_spawn": True,
            },
            "early_fanout": {
                "checkpoint": EARLY_FANOUT_CHECKPOINT,
                "opportunity_discovery_action": EARLY_OPPORTUNITY_ACTION,
                "first_useful_action": "spawn-when-eligible",
                "blocking_helper_policy": "spawn-early-wait-at-consumer",
            },
            "assistive_fanout": {
                "minimum_useful_opportunities": MINIMUM_USEFUL_PARALLEL_OPPORTUNITIES,
                "minimum_helpers_per_wizard_activation": 0,
                "minimum_helpers_per_nontrivial_activation": MINIMUM_NONTRIVIAL_HELPERS,
                "minimum_helpers_for_this_activation": minimum_helpers_for_activation,
                "default_action": "spawn_minimum_helper_unless_trivial",
                "trivial_task_action": "single_agent_unless_eligible",
                "single_agent_opt_out": "explicit_user_request_only",
                "read_only_default": "non_blocking_parallel",
            },
            "parallel_writers": {
                "parallel_condition": "disjoint_concrete_write_scope",
                "conflict_action": "serialize_conflicting_writers_only",
                "read_only_helpers_continue_on_conflict": True,
            },
            "host_unknown_default": "attempt_lightweight_spawn_only_when_eligible",
            "host_tool_bindings": dict(HOST_HELPER_TOOL_BINDINGS),
        },
        "host_delegation": host_delegation,
        "execution": {
            "mode": delegation_execution_mode,
            "temporary_delegation_eligible": temporary_delegation_eligible,
            "temporary_delegation_allowed": temporary_delegation_allowed,
            "temporary_delegation_active": temporary_delegation_active,
            "host_action_required": bool(
                requested_helper_count > 0
            ),
            "host_action": (
                "spawn_temporary_subagent"
                if requested_helper_count > 0
                else "single_agent_fallback"
                if host_delegation_status == "unavailable"
                else "none"
            ),
            "requested_helper_count": requested_helper_count,
            "max_concurrent_agents": MAX_CONCURRENT_AGENTS,
            "max_concurrent_helpers": MAX_CONCURRENT_HELPERS,
            "includes_main_agent": True,
            "task_tree_live_agent_count": active_agent_count,
            "task_tree_live_agent_count_source": "host-caller-input",
            "available_agent_slots": available_agent_slots,
            "nested_spawn_counts_toward_limit": True,
            "host_must_enforce_before_spawn": True,
            "capability_dependent": bool(
                temporary_delegation_eligible and host_delegation_status == "unknown"
            ),
            "parallel_opportunity_discovery_required": (
                parallel_opportunity_discovery_required
            ),
            "fanout_checkpoint": (
                EARLY_FANOUT_CHECKPOINT
                if parallel_opportunity_discovery_required
                else None
            ),
            "opportunity_discovery_action": (
                EARLY_OPPORTUNITY_ACTION
                if parallel_opportunity_discovery_required
                else None
            ),
            "lightweight_spawn_attempt_allowed": bool(
                temporary_delegation_eligible
                and host_delegation_status == "unknown"
            ),
            "activation_condition": "nontrivial-default-or-eligible-opportunity-or-explicit-request",
        },
        "direct_temporary_delegation": temporary_delegation_allowed,
        "temporary_delegation_requires_workflow": False,
        "delegation_fallback": (
            "block"
            if hard_parallel_blocked
            else "single-agent-when-real-subagent-unavailable"
        ),
        "verification_gate": "wuyong-verification-gate",
        "verification_result": "unverified",
        "independent_review_required": independent_review_requirement["required"],
        "independent_review_requirement": independent_review_requirement,
        "permanently_forbidden_actions": [],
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
        **_decision_metadata(current_user_interactions),
        **MODEL_METADATA,
    }
    return result


def decide_route(
    *,
    user_text: str = "",
    healthcheck_mode: str | None = None,
    task_intent: str | None = None,
    publish_authorized: bool = False,
    real_subagent_available: bool | None = None,
    useful_parallel_opportunities: int | None = None,
    active_agent_count: int = MAIN_AGENT_SLOTS,
    current_user_interactions: int = DEFAULT_USER_INTERACTIONS,
) -> dict[str, Any]:
    explicit = _explicit_route(
        user_text,
        task_intent,
        publish_authorized=publish_authorized,
    )
    primary = explicit or _infer_primary(user_text, task_intent)
    shape = EXPLICIT_REQUEST_ROUTES.get(primary or "") or ROUTES.get(primary or "")

    if not primary or shape is None:
        legacy_provider = _legacy_provider_requested(user_text)
        return {
            **_context_plans(None, user_text, task_intent, permitted=False),
            "browser_plan": _browser_plan(user_text, task_intent, permitted=False),
            "status": "needs-instruction-analysis",
            "primary_route_id": "",
            "required_route_skills": [],
            "optional_modules": [],
            "execution_mode": "direct-execution",
            "workflow_control_required": False,
            "task_persistence_required": False,
            "runtime_artifacts": "none",
            "startup_references_loaded": 0,
            "additional_user_confirmation_required": False,
            "verification_result": "unverified",
            "external_provider_called": False,
            "can_commit_by_default": False,
            "can_push_by_default": False,
            "permanently_forbidden_actions": [],
            "git_write_authorization": {
                "publish_gate": False,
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
            **_decision_metadata(current_user_interactions),
            **MODEL_METADATA,
        }

    secondary: str | None = None
    if primary == "healthcheck" and healthcheck_mode:
        secondary = HEALTHCHECK_SECONDARY.get(healthcheck_mode)
        if secondary is None:
            return {
                "status": "invalid",
                **_context_plans(primary, user_text, task_intent, permitted=False),
                "primary_route_id": primary,
                **_decision_metadata(current_user_interactions),
                **MODEL_METADATA,
            }
    if _contains_any(" ".join((user_text, task_intent or "")), TEST_EVIDENCE_TERMS):
        secondary = "execution.test-evidence"
    review_route = _code_review_route(user_text, task_intent)
    if review_route:
        secondary = review_route
    if _diagram_requested(user_text, task_intent):
        secondary = f"{primary}.diagram"
    intent_profile = _project_intelligence_intent(task_intent)
    if intent_profile:
        secondary = str(intent_profile["route_id"])

    return _route_result(
        primary=primary,
        shape=shape,
        user_text=user_text,
        task_intent=task_intent,
        publish_authorized=publish_authorized,
        real_subagent_available=real_subagent_available,
        useful_parallel_opportunities=useful_parallel_opportunities,
        active_agent_count=active_agent_count,
        current_user_interactions=current_user_interactions,
        secondary_route_id=secondary,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--user-text", default="")
    parser.add_argument("--healthcheck-mode", choices=tuple(HEALTHCHECK_SECONDARY), default=None)
    parser.add_argument("--task-intent", default=None)
    parser.add_argument("--publish-authorized", action="store_true")
    parser.add_argument("--real-subagent-available", action="store_true", default=None)
    parser.add_argument("--useful-parallel-opportunities", type=int, default=None)
    parser.add_argument("--active-agent-count", type=int, default=MAIN_AGENT_SLOTS)
    parser.add_argument(
        "--current-user-interactions",
        type=int,
        default=DEFAULT_USER_INTERACTIONS,
    )
    args = parser.parse_args()
    print(json.dumps(decide_route(**vars(args)), ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
