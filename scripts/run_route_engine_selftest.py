#!/usr/bin/env python3
"""Validate strong-model, direct-first task-wizard routing."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
import tempfile
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import wuyong_route_engine as engine  # noqa: E402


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


def assert_agent_context_plan(
    problems: list[str],
    label: str,
    result: dict[str, Any],
    expected_sources: list[str],
) -> None:
    plan = result.get("agent_context_plan", {})
    expect(problems, f"{label} context enabled", plan.get("enabled"), bool(expected_sources))
    expect(problems, f"{label} context sources", plan.get("sources"), expected_sources)
    expect(problems, f"{label} context persistence", plan.get("persistence"), "none")
    expect(problems, f"{label} context output", plan.get("output"), "stdout-json")
    expect(problems, f"{label} context build", plan.get("build"), False)
    expect(problems, f"{label} context refresh", plan.get("refresh"), False)
    expect(problems, f"{label} context research", plan.get("research"), False)
    expect(problems, f"{label} context network", plan.get("network"), False)
    expect(
        problems,
        f"{label} context consumer",
        plan.get("consumer"),
        "wizard-host-explicit-invocation",
    )
    expect(problems, f"{label} automatic consumer", plan.get("automatic_consumer"), False)
    expect(
        problems,
        f"{label} helper binding",
        plan.get("helper_binding_required"),
        ["assignment_id", "agent_identity_ref", "selector_digest"],
    )
    expect(
        problems,
        f"{label} context budgets",
        plan.get("budget_tokens"),
        {"main": 1000, "helper": 500},
    )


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
    count_source: str = "current_conversation",
    session_required: bool = False,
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
        },
    )
    expect(
        problems,
        f"{label} decision policy",
        result.get("decision_policy"),
        {
            "ordinary_engineering_question": "model_decides",
            "genuine_business_ambiguity": "ask_user",
            "technical_choice": "agent_decides",
            "solution_discussion_basis": "evidence_over_user_agreement",
            "unsupported_user_premise": "challenge_with_evidence",
            "better_supported_alternative": "recommend_with_tradeoffs",
            "material_counterevidence": "must_report",
            "sycophancy": "forbidden",
            "user_goal_boundary": "preserve_requested_outcome_unless_ambiguous_unsafe_or_unauthorized",
            "persistent_session": False,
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
    publish_projection = engine._independent_review_requirement(
        "publish.push", admission_text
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
    for retired_api in (
        "_issue_host_route_admission",
        "_host_route_admission_projection",
        "_consume_host_route_admission",
        "_HOST_ROUTE_ADMISSIONS",
    ):
        if hasattr(engine, retired_api):
            problems.append(f"opaque route admission API remains: {retired_api}")
    expect(problems, "bugfix write", bugfix.get("can_write_by_default"), True)
    assert_agent_context_plan(problems, "bugfix", bugfix, ["code_map"])

    architecture_context = engine.decide_route(
        user_text="请对这个系统做架构评审，识别错误的模块边界。"
    )
    assert_agent_context_plan(
        problems,
        "architecture context",
        architecture_context,
        ["code_map", "business_map"],
    )
    knowledge_context = engine.decide_route(
        user_text="按行业协议检查支付业务正确性"
    )
    assert_agent_context_plan(
        problems,
        "business knowledge context",
        knowledge_context,
        ["code_map", "business_map", "business_knowledge"],
    )
    trivial_context = engine.decide_route(user_text="修复 README 拼写")
    assert_agent_context_plan(problems, "trivial context", trivial_context, [])
    opted_out_context = engine.decide_route(
        user_text="请直接修复这个 bug，不需要建立代码地图。"
    )
    assert_agent_context_plan(problems, "context opt-out", opted_out_context, [])
    business_code_opt_out = engine.decide_route(
        user_text="分析业务规则，不需要代码地图"
    )
    assert_agent_context_plan(
        problems,
        "business code-map opt-out",
        business_code_opt_out,
        ["business_map"],
    )
    architecture_business_opt_out = engine.decide_route(
        user_text="评审模块边界，不需要业务地图"
    )
    assert_agent_context_plan(
        problems,
        "architecture business-map opt-out",
        architecture_business_opt_out,
        ["code_map"],
    )
    for label, text in (
        ("git status unrelated", "查看 git status"),
        ("file list unrelated", "列出文件"),
        ("lint unrelated", "只运行 lint"),
    ):
        assert_agent_context_plan(problems, label, engine.decide_route(user_text=text), [])
    compliance_substring = engine.decide_route(
        user_text="检查这个业务流程是否符合规则"
    )
    assert_agent_context_plan(
        problems,
        "compliance substring does not select knowledge",
        compliance_substring,
        ["code_map", "business_map"],
    )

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
            "explicit business-knowledge priority",
            "$wuyong-business-knowledge 研究当前项目的外部领域知识。",
            ["wuyong-business-knowledge"],
        ),
        (
            "business-knowledge natural intent",
            "从 Business Map 扩展行业知识，为后续业务正确性审查建立证据库。",
            ["wuyong-business-knowledge"],
        ),
        (
            "business-knowledge path mention does not activate research",
            "修复 wuyong-business-knowledge/scripts/business_knowledge_selftest.py 的单元测试。",
            [],
        ),
        (
            "business-knowledge research intent",
            "联网补充业务知识，并建立业务背景知识库。",
            ["wuyong-business-knowledge"],
        ),
        (
            "architecture review Chinese",
            "请对这个系统做架构评审，识别错误的模块边界。",
            ["wuyong-architecture"],
        ),
        (
            "architecture review exact Chinese",
            "评审当前系统架构",
            ["wuyong-architecture"],
        ),
        (
            "architecture review English",
            "Perform an architecture review of this repository.",
            ["wuyong-architecture"],
        ),
        (
            "dependency analysis Chinese",
            "分析模块依赖关系并提出允许依赖规则。",
            ["wuyong-architecture"],
        ),
        (
            "dependency analysis English",
            "Run dependency analysis and propose module boundaries.",
            ["wuyong-architecture"],
        ),
        (
            "refactoring planning Chinese",
            "为现有系统制定重构规划和迁移顺序。",
            ["wuyong-architecture"],
        ),
        (
            "refactoring path exact Chinese",
            "请规划重构路径",
            ["wuyong-architecture"],
        ),
        (
            "refactoring planning English",
            "Create a refactoring planning proposal for the current system.",
            ["wuyong-architecture"],
        ),
        (
            "ADR management Chinese",
            "建立 ADR 管理规则并记录关键架构决策。",
            ["wuyong-architecture"],
        ),
        (
            "ADR management exact Chinese",
            "请管理ADR",
            ["wuyong-architecture"],
        ),
        (
            "ADR management English",
            "Set up ADR management for the platform.",
            ["wuyong-architecture"],
        ),
        (
            "repository architecture problems",
            "分析这个仓库的架构问题。",
            ["wuyong-architecture"],
        ),
        (
            "module dependency judgment exact Chinese",
            "请分析模块依赖是否合理",
            ["wuyong-architecture"],
        ),
        (
            "architecture review do exact English",
            "请做 architecture review",
            ["wuyong-architecture"],
        ),
        (
            "positive architecture contrast across clauses",
            "不要只修 bug，需要评审当前系统架构",
            ["wuyong-architecture"],
        ),
        (
            "module dependency judgment surrounding variant",
            "请检查现有模块依赖关系是否合理并给出边界建议",
            ["wuyong-architecture"],
        ),
        (
            "architecture issues action composite English",
            "Assess this repository's architecture issues before planning changes.",
            ["wuyong-architecture"],
        ),
        (
            "allowed dependency rule design exact Chinese",
            "为系统提出允许依赖规则",
            ["wuyong-architecture"],
        ),
        (
            "bounded contexts from capabilities exact bilingual",
            "基于业务能力设计 bounded contexts",
            ["wuyong-architecture"],
        ),
        (
            "module boundary and public contract exact Chinese",
            "设计模块边界和公开契约",
            ["wuyong-architecture"],
        ),
        (
            "Architecture Map establishment exact bilingual",
            "为项目建立 Architecture Map",
            ["wuyong-architecture"],
        ),
        (
            "ADR management establishment exact bilingual",
            "建立 ADR 管理",
            ["wuyong-architecture"],
        ),
        (
            "cross-clause dependency review after listing rejection",
            "不要只列出当前依赖；请评审模块依赖是否合理",
            ["wuyong-architecture"],
        ),
        (
            "cross-clause architecture review after domain rejection",
            "不要做领域建模；直接评审当前系统架构",
            ["wuyong-architecture"],
        ),
        (
            "cross-clause domain modeling after architecture rejection",
            "不评审架构，只做领域建模",
            ["wuyong-architecture"],
        ),
        (
            "cross-clause boundary design replaces dependency analysis",
            "不要分析模块依赖，改为设计模块边界",
            ["wuyong-architecture"],
        ),
        (
            "cross-clause architecture review with map rejection",
            "请评审架构，但不要建立 Architecture Map",
            ["wuyong-architecture"],
        ),
        (
            "cross-clause dependency judgment with code-change rejection",
            "分析模块依赖是否合理，不要修改代码",
            ["wuyong-architecture"],
        ),
        (
            "English cross-clause review with map rejection",
            "Review this system architecture; do not create an Architecture Map",
            ["wuyong-architecture"],
        ),
        (
            "Chinese no-space replacement contrast",
            "不要分析模块依赖改为设计模块边界",
            ["wuyong-architecture"],
        ),
        (
            "English no-punctuation review contrast",
            "Review this architecture but do not create an Architecture Map",
            ["wuyong-architecture"],
        ),
        (
            "English instead replacement contrast",
            "Do not analyze module dependencies instead design module boundaries",
            ["wuyong-architecture"],
        ),
        (
            "README architecture design remains positive",
            "在 README 中设计模块边界",
            ["wuyong-architecture"],
        ),
        (
            "chosen architecture review before rather-than",
            "Review the architecture rather than only list dependencies",
            ["wuyong-architecture"],
        ),
        (
            "chosen architecture review after leading instead-of clause",
            "Instead of only listing dependencies, review the architecture",
            ["wuyong-architecture"],
        ),
        (
            "ordinary code review is not architecture review",
            "请 review 这段代码并检查命名和异常处理。",
            [],
        ),
        (
            "ordinary refactor is not refactoring planning",
            "重构这个函数并保持行为不变。",
            [],
        ),
        (
            "architecture word mention is insufficient",
            "README 里提到了 architecture 一词，请修正拼写。",
            [],
        ),
        (
            "architecture explanation is not architecture intelligence",
            "Explain the current architecture without reviewing or redesigning it.",
            [],
        ),
        (
            "architecture negative suppression",
            "不要进行架构评审，只修复这个单文件 bug。",
            [],
        ),
        (
            "architecture review exact negative suppression",
            "不要评审当前系统架构，只检查这个函数。",
            [],
        ),
        (
            "refactoring path exact negative suppression",
            "不要规划重构路径，只修改这个函数。",
            [],
        ),
        (
            "ADR management exact negative suppression",
            "不要管理ADR，只修改 README。",
            [],
        ),
        (
            "module dependency analysis exact negative suppression",
            "不要分析模块依赖，只修复这个 bug",
            [],
        ),
        (
            "module dependency reasonableness exact negative suppression",
            "不需要分析模块依赖是否合理，只改 README",
            [],
        ),
        (
            "domain modeling exact negative suppression",
            "不要做领域建模，只修复函数",
            [],
        ),
        (
            "module boundary exact negative suppression",
            "无需设计模块边界，只处理异常",
            [],
        ),
        (
            "Architecture Map exact negative suppression",
            "不要建立 Architecture Map，只解释代码",
            [],
        ),
        (
            "domain modeling English exact negative suppression",
            "without domain modeling, fix the bug",
            [],
        ),
        (
            "architecture problem analysis exact negative suppression",
            "不要分析架构问题，只修 bug",
            [],
        ),
        (
            "architecture problem noun-analysis exact negative suppression",
            "不要进行架构问题分析，只改README",
            [],
        ),
        (
            "architecture issues bilingual exact negative suppression",
            "无需检查 architecture issues, fix one bug",
            [],
        ),
        (
            "architecture scoped problem negative suppression",
            "不要分析这个仓库的架构问题，只修复异常",
            [],
        ),
        (
            "module dependency prose is not architecture intent",
            "README 加一段模块依赖关系说明",
            [],
        ),
        (
            "module dependency listing is not architecture intent",
            "列出当前模块依赖关系",
            [],
        ),
        (
            "module dependency explanation is not architecture intent",
            "解释当前模块依赖关系，不做架构判断",
            [],
        ),
        (
            "module dependency heading typo is not architecture intent",
            "修正“模块依赖关系”这个标题的错别字",
            [],
        ),
        (
            "bare architecture issues English is not architecture intent",
            "Document the current architecture issues heading in README.",
            [],
        ),
        (
            "module dependency README title exact negative",
            "修正 README 中“模块依赖关系”标题的错别字",
            [],
        ),
        (
            "Architecture Map README heading exact negative",
            "给 README 添加“Architecture Map”小节标题",
            [],
        ),
        (
            "Architecture Map heading without README is mention-only",
            "修正 Architecture Map 标题的错别字",
            [],
        ),
        (
            "dependency listing with architecture judgment rejection",
            "仅列出当前模块依赖关系，不做架构判断",
            [],
        ),
        (
            "Code Map source dependency scan is not architecture intent",
            "只扫描源码依赖并生成 Code Map",
            ["wuyong-code-map"],
        ),
        (
            "bounded context design exact negative suppression",
            "无需设计 bounded context，只解释当前代码",
            [],
        ),
        (
            "Architecture Map establishment exact negative suppression",
            "不要建立 Architecture Map，只改 README",
            [],
        ),
        (
            "single-character architecture review negative suppression",
            "不评审架构，只修 bug",
            [],
        ),
        (
            "English architecture review negative suppression",
            "Do not review the architecture; fix one bug",
            [],
        ),
        (
            "English Architecture Map negative suppression",
            "Do not create an Architecture Map; update README",
            [],
        ),
        (
            "module boundary README title mention-only",
            "修正 README 中“模块边界”标题的错别字",
            [],
        ),
        (
            "bounded context README heading mention-only",
            "给 README 添加“限界上下文”小节标题",
            [],
        ),
        (
            "Bounded Context English README heading mention-only",
            "Add a “Bounded Context” heading to README",
            [],
        ),
        (
            "domain modeling title mention-only",
            "修正“领域建模”这个标题的错别字",
            [],
        ),
        (
            "ADR title rename mention-only",
            "把“ADR 管理”标题改成“ADR 记录”",
            [],
        ),
        (
            "module boundary English heading mention-only",
            "Fix the 'module boundary' heading in README",
            [],
        ),
        (
            "dependency listing without judgment is not architecture intent",
            "梳理当前模块依赖关系但不要做架构判断",
            [],
        ),
        (
            "English architecture assessment exact negative suppression",
            "Do not assess architecture issues only fix the bug",
            [],
        ),
        (
            "rejected architecture review after rather-than",
            "Fix this bug rather than review the architecture",
            [],
        ),
        (
            "rejected architecture review after dependency listing",
            "List dependencies rather than perform an architecture review",
            [],
        ),
        (
            "leading rejected architecture review before comma",
            "Instead of performing an architecture review, fix this bug",
            [],
        ),
        (
            "suffix rejected architecture review after instead-of",
            "Fix this bug instead of doing an architecture review",
            [],
        ),
        (
            "architecture review Chinese heading mention-only",
            "修正“架构审查”标题的错别字",
            [],
        ),
        (
            "architecture assessment English heading mention-only",
            "Fix the architecture assessment heading typo",
            [],
        ),
        (
            "Chinese not-intended architecture review suppression",
            "不是要评审架构，只修复 bug",
            [],
        ),
        (
            "English contraction architecture review suppression",
            "Don't review the architecture; fix one bug",
            [],
        ),
        (
            "English skip architecture review suppression",
            "Skip architecture review and fix one bug",
            [],
        ),
        (
            "ordinary knowledge wording does not trigger research",
            "修改 README 里的业务知识说明。",
            [],
        ),
        (
            "ordinary README wording mentioning knowledge construction does not trigger research",
            "修改 README，补充如何建立业务知识库的说明。",
            [],
        ),
        (
            "ordinary direct zero-load",
            "修改 README 中的一个错别字。",
            [],
        ),
    ):
        assert_discoverable_skills(problems, label, text, expected)

    expect(
        problems,
        "business-knowledge task intent",
        engine.decide_route(task_intent="business-knowledge").get(
            "optional_discoverable_skills"
        ),
        ["wuyong-business-knowledge"],
    )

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
    expect(problems, "feature diagram modules", feature.get("optional_modules"), [])

    diagram_cases = (
        ("architecture-cn", "请绘制系统架构图", None),
        ("workflow-en", "Create a workflow diagram.", None),
        ("sequence-cn", "画一张 API 调用时序图", None),
        ("dataflow-en", "Generate a dataflow diagram for the event pipeline.", None),
        ("lifecycle-cn", "绘制订单生命周期图", None),
        ("topology-en", "Draw the network topology.", None),
        ("dependency-en", "Render a dependency graph for these modules.", None),
        ("state-cn", "画出任务状态机", None),
        ("er-en", "Create an ER diagram for the entities.", None),
        ("org-en", "Draw an org chart for the team.", None),
        ("stable-edit-cn", "把架构图中的 Redis 节点移到 API 右侧", None),
        ("stable-edit-en", "Reposition the Redis node in the architecture diagram.", None),
        ("adjust-workflow-cn", "调整工作流图中的审批节点", None),
        ("explicit-intent", "", "diagram"),
    )
    for label, text, task_intent in diagram_cases:
        diagram = engine.decide_route(user_text=text, task_intent=task_intent)
        assert_direct(problems, f"diagram {label}", diagram)
        secondary = str(diagram.get("secondary_route_id") or "")
        if not secondary.endswith(".diagram"):
            problems.append(
                f"diagram {label}: expected diagram secondary route, got {secondary!r}"
            )
        expect(
            problems,
            f"diagram {label} modules",
            diagram.get("optional_modules"),
            ["wuyong-diagram-designer"],
        )

    diagram_negative_cases = (
        ("text-only-cn", "只用文字解释系统架构，不要画图。", None),
        ("do-not-draw-en", "Do not draw a sequence diagram; text only.", None),
        (
            "concept-only-en",
            "Explain network topology and dependency graph concepts.",
            None,
        ),
        (
            "without-drawing-en",
            "Explain the architecture diagram without drawing anything.",
            None,
        ),
        (
            "without-rendering-en",
            "Explain the workflow diagram without rendering it.",
            None,
        ),
        (
            "without-creating-en",
            "Describe the dataflow without creating a diagram.",
            None,
        ),
        ("negative-explicit-intent", "不要画图，只用文字说明。", "diagram"),
    )
    for label, text, task_intent in diagram_negative_cases:
        non_diagram = engine.decide_route(user_text=text, task_intent=task_intent)
        assert_direct(problems, f"non-diagram {label}", non_diagram)
        if str(non_diagram.get("secondary_route_id") or "").endswith(".diagram"):
            problems.append(f"non-diagram {label}: negative intent activated diagram route")
        if "wuyong-diagram-designer" in non_diagram.get("optional_modules", []):
            problems.append(f"non-diagram {label}: negative intent loaded diagram module")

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
    expect(problems, "analysis secondary route", analysis.get("secondary_route_id"), None)
    expect(problems, "analysis optional modules", analysis.get("optional_modules"), [])
    expect(
        problems,
        "analysis architecture skill",
        analysis.get("optional_discoverable_skills"),
        ["wuyong-architecture"],
    )

    draw_conclusions = engine.decide_route(
        user_text="Draw conclusions about the architecture."
    )
    assert_direct(problems, "draw conclusions", draw_conclusions)
    expect(
        problems,
        "draw conclusions secondary route",
        draw_conclusions.get("secondary_route_id"),
        None,
    )
    expect(
        problems,
        "draw conclusions optional modules",
        draw_conclusions.get("optional_modules"),
        [],
    )
    expect(
        problems,
        "draw conclusions architecture skill",
        draw_conclusions.get("optional_discoverable_skills"),
        [],
    )

    health = engine.decide_route(user_text="运行仓库健康检查")
    assert_direct(problems, "healthcheck", health)

    managed = engine.decide_route(
        user_text="$wuyong-workflow-runtime",
        task_intent="workflow-runtime",
    )
    expect(problems, "managed route", managed.get("primary_route_id"), "managed-workflow")
    expect(problems, "managed mode", managed.get("execution_mode"), "managed-workflow")
    expect(problems, "managed persistence", managed.get("task_persistence_required"), True)
    expect(
        problems,
        "managed wizard helper request",
        managed.get("execution", {}).get("requested_helper_count"),
        1,
    )
    expect(
        problems,
        "managed wizard host action",
        managed.get("execution", {}).get("host_action_required"),
        True,
    )
    expect(
        problems,
        "managed wizard multi-agent contract",
        managed.get("parallelism", {}).get("wizard_multi_agent_required"),
        True,
    )
    assert_interaction_policy(problems, "managed", managed)
    if "wuyong-workflow-runtime" not in managed.get("required_route_skills", []):
        problems.append("managed route must require workflow runtime")

    legacy = engine.decide_route(user_text="使用 Superpowers 修复这个 bug")
    expect(problems, "legacy route", legacy.get("primary_route_id"), "bugfix")
    expect(problems, "legacy request", legacy.get("legacy_request"), "superpowers")
    expect(problems, "legacy normalized target", legacy.get("normalized_to"), "wizard-strict-execution")
    expect(problems, "legacy external call", legacy.get("external_provider_called"), False)
    assert_direct(problems, "legacy bugfix", legacy)

    direct_parallel = engine.decide_route(
        user_text="跨模块调查前端、后端、Native 和 tests，启用多 agents 并行",
        real_subagent_available=True,
        useful_parallel_opportunities=1,
    )
    assert_direct(problems, "direct temporary delegation", direct_parallel)
    expect(
        problems,
        "opportunistic fan-out preference",
        direct_parallel.get("parallelization_preference"),
        "opportunistic-safe-fanout",
    )
    expect(
        problems,
        "parallel objective",
        direct_parallel.get("parallelism_objective"),
        "minimize-wall-clock-time",
    )
    expect(
        problems,
        "direct temporary delegation compatibility allowance",
        direct_parallel.get("direct_temporary_delegation"),
        True,
    )
    expect(
        problems,
        "route does not claim delegation active before spawn",
        direct_parallel.get("execution", {}).get("temporary_delegation_active"),
        False,
    )
    expect(
        problems,
        "one useful opportunity spawns by default",
        direct_parallel.get("execution", {}).get("mode"),
        "spawn-required-by-wizard",
    )
    expect(
        problems,
        "one useful opportunity activation condition",
        direct_parallel.get("execution", {}).get("activation_condition"),
        "every-wizard-activation-with-host-capability",
    )
    expect(
        problems,
        "temporary delegation runtime independence",
        direct_parallel.get("temporary_delegation_requires_workflow"),
        False,
    )
    medium_default = engine.decide_route(
        user_text="调查这个跨模块功能的实现、依赖和测试",
        real_subagent_available=True,
    )
    expect(
        problems,
        "medium cross-module default",
        medium_default.get("parallelization_preference"),
        "opportunistic-safe-fanout",
    )
    expect(
        problems,
        "non-trivial route discovers opportunities",
        medium_default.get("execution", {}).get(
            "parallel_opportunity_discovery_required"
        ),
        True,
    )
    expect(
        problems,
        "early fan-out checkpoint",
        medium_default.get("execution", {}).get("fanout_checkpoint"),
        "post-initial-scope-pre-deep-discovery",
    )
    expect(
        problems,
        "early fan-out next action",
        medium_default.get("execution", {}).get("opportunity_discovery_action"),
        "materialize-first-safe-helper-and-spawn",
    )
    explicit_medium = engine.decide_route(
        user_text="处理中型任务的实现、依赖和测试",
        real_subagent_available=True,
    )
    expect(
        problems,
        "explicit medium-task default",
        explicit_medium.get("parallelization_preference"),
        "opportunistic-safe-fanout",
    )
    trivial = engine.decide_route(
        user_text="修复 README 中一个拼写错误",
        real_subagent_available=True,
        useful_parallel_opportunities=1,
    )
    expect(
        problems,
        "trivial Wizard task still requires multi-agent",
        trivial.get("parallelization_preference"),
        "opportunistic-safe-fanout",
    )
    expect(
        problems,
        "trivial task skips opportunity discovery",
        trivial.get("execution", {}).get(
            "parallel_opportunity_discovery_required"
        ),
        False,
    )
    compound_not_trivial = engine.decide_route(
        user_text="修改 README 一个错别字，并检查架构和测试问题",
        real_subagent_available=True,
    )
    expect(
        problems,
        "compound request is not a trivial override",
        compound_not_trivial.get("parallelism", {}).get("trivial_override"),
        False,
    )
    for text in (
        "修改后端服务并修改 README 一个错别字",
        "修改架构并更正 README 一个错别字",
    ):
        compound_prefix = engine.decide_route(
            user_text=text,
            real_subagent_available=True,
        )
        expect(
            problems,
            "prefixed compound request is not a trivial override",
            compound_prefix.get("parallelism", {}).get("trivial_override"),
            False,
        )
    implicit_tasks = (
        "检查设备发现为什么慢，看看前端、Java 服务、Native mDNS、设备通信和测试有没有问题。",
        "分析登录问题，检查 API、service、数据库访问和对应测试。",
        "检查这个仓库是否存在架构问题、测试缺口和性能风险。",
    )
    for index, text in enumerate(implicit_tasks, start=1):
        implicit = engine.decide_route(
            user_text=text,
            real_subagent_available=True,
            useful_parallel_opportunities=1,
        )
        expect(
            problems,
            f"implicit engineering task {index} adaptive policy",
            implicit.get("parallelization_preference"),
            "opportunistic-safe-fanout",
        )
        expect(
            problems,
            f"implicit engineering task {index} compatibility allowance",
            implicit.get("direct_temporary_delegation"),
            True,
        )

    unknown_host = engine.decide_route(
        user_text=implicit_tasks[0],
        useful_parallel_opportunities=1,
    )
    expect(
        problems,
        "unknown host keeps opportunistic policy",
        unknown_host.get("parallelization_preference"),
        "opportunistic-safe-fanout",
    )
    expect(
        problems,
        "unknown host allows one lightweight attempt",
        unknown_host.get("direct_temporary_delegation"),
        True,
    )
    expect(
        problems,
        "unknown host execution attempts lightweight spawn",
        unknown_host.get("execution", {}).get("mode"),
        "lightweight-spawn-probe",
    )

    parallel_fallback = engine.decide_route(
        user_text="实现小功能，启用多 agents 并行",
        real_subagent_available=False,
        useful_parallel_opportunities=1,
    )
    expect(
        problems,
        "parallel fallback",
        parallel_fallback["parallelization_preference"],
        "opportunistic-safe-fanout",
    )
    expect(problems, "parallel fallback status", parallel_fallback.get("status"), "ok")
    expect(
        problems,
        "parallel fallback has no temporary delegation",
        parallel_fallback.get("direct_temporary_delegation"),
        False,
    )
    expect(
        problems,
        "parallel fallback execution mode",
        parallel_fallback.get("execution", {}).get("mode"),
        "single-agent-fallback",
    )

    hard_parallel = engine.decide_route(
        user_text="实现小功能，必须真实并行",
        real_subagent_available=False,
    )
    expect(problems, "hard parallel status", hard_parallel.get("status"), "block")
    expect(
        problems,
        "blocked route skips opportunity discovery",
        hard_parallel.get("execution", {}).get(
            "parallel_opportunity_discovery_required"
        ),
        False,
    )

    no_opportunity = engine.decide_route(
        user_text="修复 API pagination bug",
        real_subagent_available=True,
        useful_parallel_opportunities=0,
    )
    expect(
        problems,
        "no useful opportunity remains single agent",
        no_opportunity.get("execution", {}).get("mode"),
        "spawn-required-by-wizard",
    )

    many_helpers_direct = engine.decide_route(
        user_text="修复 API pagination bug",
        real_subagent_available=True,
        useful_parallel_opportunities=5,
    )
    assert_direct(problems, "many temporary helpers remain direct", many_helpers_direct)
    expect(
        problems,
        "temporary helper count does not trigger workflow",
        many_helpers_direct.get("temporary_delegation_requires_workflow"),
        False,
    )
    expect(
        problems,
        "writer conflicts are locally serialized",
        many_helpers_direct.get("parallelism", {})
        .get("parallel_writers", {})
        .get("conflict_action"),
        "serialize_conflicting_writers_only",
    )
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
    expect(problems, "high-risk keyword routing", risky.get("status"), "ok")
    expect(problems, "high-risk duplicate confirmation", risky.get("additional_user_confirmation_required"), False)
    expect(problems, "high-risk policy delegation", risky.get("policy_decision", {}).get("reason"), "delegated-to-policy-enforcer")
    assert_interaction_policy(
        problems,
        "high-risk",
        risky,
        session_required=False,
    )

    interaction_progress = engine.decide_route(
        user_text="修复这个可复现 bug",
        current_user_interactions=7,
    )
    assert_interaction_policy(
        problems,
        "interaction progress",
        interaction_progress,
        current=7,
        count_source="current_conversation",
    )

    no_session_progress = engine.decide_route(
        user_text="production migration requested in this task",
        current_user_interactions=2,
    )
    assert_interaction_policy(
        problems,
        "conversation-local interaction progress",
        no_session_progress,
        current=2,
    )
    for removed_parameter in ("repository_root", "task_interaction_id"):
        if removed_parameter in engine.decide_route.__code__.co_varnames:
            problems.append(f"persistent decision parameter remains: {removed_parameter}")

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
