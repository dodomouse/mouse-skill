#!/usr/bin/env python3
"""Validate strong-model, direct-first task-wizard routing."""

from __future__ import annotations

import hashlib
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
import tempfile
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
ENGINE_SOURCE = ROOT / "scripts" / "wuyong_route_engine.py.source"
AGENT_CONTEXT_ADAPTER_SELFTEST = (
    ROOT
    / "wuyong-task-wizard"
    / "internal-runtime"
    / "agent-context"
    / "agent_context_source_adapter_selftest.py.source"
)
ENGINE_LOADER = importlib.machinery.SourceFileLoader(
    "wuyong_route_engine_source", str(ENGINE_SOURCE)
)
ENGINE_SPEC = importlib.util.spec_from_loader(ENGINE_LOADER.name, ENGINE_LOADER)
if ENGINE_SPEC is None:
    raise RuntimeError(f"cannot load route engine source: {ENGINE_SOURCE}")
engine = importlib.util.module_from_spec(ENGINE_SPEC)
sys.modules[ENGINE_SPEC.name] = engine
ENGINE_LOADER.exec_module(engine)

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
    expect(
        problems,
        f"{label} Wizard session persistence",
        result.get("wizard_session_persistence"),
        {
            "required": False,
            "schema_version": "wuyong-wizard-session/v1",
            "working_directory_rooted": True,
            "context_root": "codex_context/wizard-sessions",
            "artifact_root": "codex_artifact/wizard-sessions",
            "retention_count": 3,
            "retention_order": "created_at_then_session_id_oldest_first",
            "managed_workflow_state_separate": True,
            "failure_action": "disable_session_store_and_continue",
            "checkpoint_trigger": "every_completed_task_node",
            "checkpoint_command": "node-complete",
            "checkpoint_owner": "wizard_host",
            "default_max_context_bytes": 10485760,
            "task_isolation": "session_id",
        },
    )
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
    environment = os.environ.copy()
    environment.update({"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"})
    adapter_check = subprocess.run(
        [sys.executable, "-X", "utf8", "-B", str(AGENT_CONTEXT_ADAPTER_SELFTEST)],
        cwd=str(ROOT),
        env=environment,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
        timeout=60,
    )
    if adapter_check.returncode != 0:
        problems.append(
            "Agent Context source adapter selftest failed: "
            + (adapter_check.stderr or adapter_check.stdout).strip()[-500:]
        )
    expect(problems, "public menu", engine.PUBLIC_MENU_BRANCHES, {})

    bugfix = engine.decide_route(user_text="修复这个可复现 bug")
    expect(problems, "bugfix route", bugfix.get("primary_route_id"), "bugfix")
    assert_direct(problems, "bugfix", bugfix)
    assert_interaction_policy(problems, "bugfix", bugfix)
    expect(problems, "bugfix review", bugfix["independent_review_required"], False)
    expect(
        problems,
        "low-risk Policy requirement",
        bugfix.get("policy_requirement", {}).get("status"),
        "not_required",
    )
    expect(
        problems,
        "low-risk static decision",
        bugfix.get("policy_decision", {}).get("decision"),
        "allow",
    )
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
        "publish route does not imply review admission",
        publish_projection.get("required"),
        False,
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

    for label, text, expected in (
        (
            "explicit simplified technical Chinese activation",
            "$wuyong-simplified-technical-chinese 改写这段话。",
            ["wuyong-simplified-technical-chinese", "wuyong-less-ai-tone"],
        ),
        (
            "simplified technical Chinese named method",
            "用简明技术中文改写这份说明。",
            ["wuyong-simplified-technical-chinese", "wuyong-less-ai-tone"],
        ),
        (
            "STC abbreviation without whitespace",
            "请用STC改写这段操作说明。",
            ["wuyong-simplified-technical-chinese", "wuyong-less-ai-tone"],
        ),
        (
            "controlled Chinese explicit method",
            "使用受控中文整理这段说明。",
            ["wuyong-simplified-technical-chinese", "wuyong-less-ai-tone"],
        ),
        (
            "Chinese technical prose writing",
            "请用中文撰写缓存失效的技术说明。",
            ["wuyong-simplified-technical-chinese", "wuyong-less-ai-tone"],
        ),
        (
            "Chinese technical prose polish",
            "润色这段中文技术文稿。",
            ["wuyong-simplified-technical-chinese", "wuyong-less-ai-tone"],
        ),
        (
            "STC technical wording inspection",
            "检查接口文档用词。",
            ["wuyong-simplified-technical-chinese"],
        ),
        (
            "STC technical sentence inspection",
            "校对中文技术说明中的句式和句长。",
            ["wuyong-simplified-technical-chinese"],
        ),
        (
            "STC general document review exclusion",
            "检查接口文档是否与代码实现一致。",
            [],
        ),
        (
            "installation and deployment instructions",
            "写一份安装部署步骤，供运维使用。",
            ["wuyong-simplified-technical-chinese", "wuyong-less-ai-tone"],
        ),
        (
            "API documentation writing",
            "编写这个服务的 API 接口说明。",
            ["wuyong-simplified-technical-chinese", "wuyong-less-ai-tone"],
        ),
        (
            "Chinese technical documentation English request",
            "Rewrite this Chinese technical documentation for operators.",
            ["wuyong-simplified-technical-chinese", "wuyong-less-ai-tone"],
        ),
        (
            "STC ordinary explanation exclusion",
            "解释一下缓存失效原理。",
            [],
        ),
        (
            "STC ordinary technical discussion exclusion",
            "中文技术文档应该怎么写？",
            [],
        ),
        (
            "STC code modification exclusion",
            "修复接口文档生成器的代码。",
            [],
        ),
        (
            "STC document generator code cleanup exclusion",
            "整理接口文档生成器的代码。",
            [],
        ),
        (
            "STC prose about documentation tools remains eligible",
            "为接口文档生成器撰写中文技术说明。",
            ["wuyong-simplified-technical-chinese", "wuyong-less-ai-tone"],
        ),
        (
            "STC tool implementation exclusion",
            "编写简明技术中文检查器的单元测试。",
            [],
        ),
        (
            "STC marketing exclusion",
            "用简明技术中文改写这段营销文案。",
            ["wuyong-less-ai-tone"],
        ),
        (
            "STC legal quotation exclusion",
            "把法律原文改成简明技术中文。",
            [],
        ),
        (
            "STC technical writing with protected legal quotation",
            "请用中文撰写安装手册，法律原文保持原样。",
            ["wuyong-simplified-technical-chinese", "wuyong-less-ai-tone"],
        ),
        (
            "STC protected legal quotation before technical writing",
            "原样保留法律原文，请用中文撰写安装手册。",
            ["wuyong-simplified-technical-chinese", "wuyong-less-ai-tone"],
        ),
        (
            "STC preserved quotation retains cross-clause language constraint",
            "请用英文，撰写安装手册，法律原文保持原样。",
            ["wuyong-less-ai-tone"],
        ),
        (
            "STC explicit refusal suppresses prose discovery",
            "写一份中文技术说明，不要用STC。",
            ["wuyong-less-ai-tone"],
        ),
        (
            "STC named skill refusal",
            "不要使用 $wuyong-simplified-technical-chinese，润色这段接口说明。",
            ["wuyong-less-ai-tone"],
        ),
        (
            "STC refusal to enable suppresses prose discovery",
            "不要启用 STC，写一份中文技术说明。",
            ["wuyong-less-ai-tone"],
        ),
        (
            "STC English refusal",
            "Rewrite this Chinese API documentation without STC.",
            ["wuyong-less-ai-tone"],
        ),
        (
            "STC code path mention exclusion",
            "修复 wuyong-simplified-technical-chinese/scripts/selftest.py 的测试。",
            [],
        ),
        (
            "STC English documentation language exclusion",
            "Write English technical documentation for this API.",
            ["wuyong-less-ai-tone"],
        ),
        (
            "STC Chinese request for English documentation exclusion",
            "请用英语编写 API 接口说明。",
            ["wuyong-less-ai-tone"],
        ),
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
        "simplified technical Chinese task intent",
        engine.decide_route(task_intent="simplified-technical-chinese").get(
            "optional_discoverable_skills"
        ),
        ["wuyong-simplified-technical-chinese"],
    )
    expect(
        problems,
        "STC user refusal overrides task intent",
        engine.decide_route(user_text="不要用 STC", task_intent="simplified-technical-chinese").get(
            "optional_discoverable_skills"
        ),
        [],
    )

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
        "managed workflow without independent work stays single-agent",
        managed.get("execution", {}).get("requested_helper_count"),
        0,
    )
    expect(
        problems,
        "managed workflow without independent work has no host action",
        managed.get("execution", {}).get("host_action_required"),
        False,
    )
    expect(
        problems,
        "managed workflow does not imply multi-agent",
        managed.get("parallelism", {}).get("wizard_multi_agent_required"),
        False,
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
        "one useful opportunity spawns an eligible helper",
        direct_parallel.get("execution", {}).get("mode"),
        "spawn-eligible-helper",
    )
    expect(
        problems,
        "one useful opportunity activation condition",
        direct_parallel.get("execution", {}).get("activation_condition"),
        "nontrivial-default-or-eligible-opportunity-or-explicit-request",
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
        "identify-eligible-helper-then-spawn",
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
    )
    expect(
        problems,
        "trivial Wizard task keeps opportunistic policy",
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
    expect(
        problems,
        "trivial task remains single-agent",
        trivial.get("execution", {}).get("mode"),
        "single-agent",
    )
    expect(
        problems,
        "trivial task requests no helper",
        trivial.get("execution", {}).get("requested_helper_count"),
        0,
    )
    expect(
        problems,
        "trivial task allows single-agent override",
        trivial.get("parallelism", {}).get("trivial_override"),
        True,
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
        "non-trivial task still spawns the default helper",
        no_opportunity.get("execution", {}).get("mode"),
        "spawn-eligible-helper",
    )
    expect(
        problems,
        "non-trivial default helper count",
        no_opportunity.get("execution", {}).get("requested_helper_count"),
        1,
    )

    opted_out = engine.decide_route(
        user_text="修复 API pagination bug，不要用多 agent",
        real_subagent_available=True,
        useful_parallel_opportunities=2,
    )
    expect(
        problems,
        "explicit single-agent request suppresses default helper",
        opted_out.get("execution", {}).get("requested_helper_count"),
        0,
    )

    no_spawn_opt_out = engine.decide_route(
        user_text="修复 bug，不开子代理",
        real_subagent_available=True,
        useful_parallel_opportunities=2,
    )
    expect(
        problems,
        "不开子代理 is a single-agent request",
        no_spawn_opt_out.get("parallelism", {}).get("single_agent_requested"),
        True,
    )
    expect(
        problems,
        "不开子代理 suppresses default helper",
        no_spawn_opt_out.get("execution", {}).get("requested_helper_count"),
        0,
    )

    for subject_text in (
        "排查为什么单 agent 模式不生效",
        "实现多代理商结算模块",
        "修复 subagent_runner 的 bug",
        "不要 agent 化这个模块",
    ):
        subject_route = engine.decide_route(
            user_text=subject_text,
            real_subagent_available=True,
        )
        expect(
            problems,
            f"agent words in task subject are not opt-out: {subject_text}",
            subject_route.get("parallelism", {}).get("single_agent_requested"),
            False,
        )
        expect(
            problems,
            f"agent words in task subject are not explicit request: {subject_text}",
            "explicit-user-request"
            in subject_route.get("parallelism", {}).get("helper_trigger_reasons", []),
            False,
        )

    refusal_route = engine.decide_route(
        user_text="不想用子 agent",
        real_subagent_available=True,
        useful_parallel_opportunities=2,
    )
    expect(
        problems,
        "不想用子 agent is a single-agent request",
        refusal_route.get("parallelism", {}).get("single_agent_requested"),
        True,
    )
    expect(
        problems,
        "不想用子 agent suppresses default helper",
        refusal_route.get("execution", {}).get("requested_helper_count"),
        0,
    )

    single_subject_route = engine.decide_route(
        user_text="用单 agent 跑会失败，修复 security 问题",
        real_subagent_available=True,
    )
    expect(
        problems,
        "single-agent subject wording is not opt-out",
        single_subject_route.get("parallelism", {}).get("single_agent_requested"),
        False,
    )
    expect(
        problems,
        "single-agent subject wording does not self-review fallback",
        single_subject_route.get("parallelism", {}).get(
            "review_self_fallback_due_to_opt_out"
        ),
        False,
    )
    expect(
        problems,
        "single-agent subject wording keeps helper",
        single_subject_route.get("execution", {}).get("requested_helper_count", 0) >= 1,
        True,
    )

    spawn_failure_route = engine.decide_route(
        user_text="派生子 agent 失败，修复",
        real_subagent_available=True,
    )
    expect(
        problems,
        "subagent failure subject is not explicit request",
        "explicit-user-request"
        in spawn_failure_route.get("parallelism", {}).get("helper_trigger_reasons", []),
        False,
    )

    hard_over_opt_out = engine.decide_route(
        user_text="必须真实并行，不要子代理以外的方式",
        real_subagent_available=True,
    )
    expect(
        problems,
        "hard real-parallel request overrides single-agent wording",
        hard_over_opt_out.get("parallelism", {}).get("single_agent_requested"),
        False,
    )

    negated_single_parallel = engine.decide_route(
        user_text="不要只用一个 agent，用多 agent",
        real_subagent_available=True,
    )
    expect(
        problems,
        "negated single-agent wording is not opt-out",
        negated_single_parallel.get("parallelism", {}).get("single_agent_requested"),
        False,
    )
    expect(
        problems,
        "negated single-agent wording keeps explicit multi-agent request",
        "explicit-user-request"
        in negated_single_parallel.get("parallelism", {}).get(
            "helper_trigger_reasons", []
        ),
        True,
    )
    expect(
        problems,
        "negated single-agent wording is multi-agent preference",
        negated_single_parallel.get("parallelism", {}).get("agent_preference"),
        "multi-agent",
    )
    expect(
        problems,
        "unquoted hard real-parallel preference",
        hard_over_opt_out.get("parallelism", {}).get("agent_preference"),
        "hard-real-parallel",
    )

    for single_text in (
        "修复 bug，停用子代理",
        "I don't want to use subagents, it's fine",
        "fix the bug, do not spawn a subagent",
        "please do not use a helper",
    ):
        single_route = engine.decide_route(
            user_text=single_text,
            real_subagent_available=True,
            useful_parallel_opportunities=2,
        )
        expect(
            problems,
            f"refusal wording is single-agent preference: {single_text}",
            single_route.get("parallelism", {}).get("agent_preference"),
            "single-agent",
        )
        expect(
            problems,
            f"refusal wording suppresses helpers: {single_text}",
            single_route.get("execution", {}).get("requested_helper_count"),
            0,
        )
        expect(
            problems,
            f"refusal wording is not explicit hint: {single_text}",
            single_route.get("parallelism", {}).get("explicit_hint"),
            False,
        )

    for neutral_text in (
        "挂起子代理",
        "实现 'use subagents' 关键字检测",
        "reuse a helper from utils",
        "使用子 agent_runner",
    ):
        neutral_route = engine.decide_route(
            user_text=neutral_text,
            real_subagent_available=True,
        )
        expect(
            problems,
            f"non-request wording is not explicit request: {neutral_text}",
            "explicit-user-request"
            in neutral_route.get("parallelism", {}).get("helper_trigger_reasons", []),
            False,
        )
    expect(
        problems,
        "helper term requires word boundary",
        engine._explicit_helper_term_requested("reuse a helper from utils"),
        False,
    )

    quoted_hard_route = engine.decide_route(
        user_text='实现 "必须真实并行" 关键字检测，不要用子代理',
        real_subagent_available=False,
    )
    expect(
        problems,
        "quoted hard real-parallel term is single-agent preference",
        quoted_hard_route.get("parallelism", {}).get("agent_preference"),
        "single-agent",
    )
    expect(
        problems,
        "quoted hard real-parallel term does not block",
        quoted_hard_route.get("status"),
        "ok",
    )

    conflicting_route = engine.decide_route(
        user_text="不要使用子代理，但请使用 helper 做验证",
        real_subagent_available=True,
    )
    conflicting_parallelism = conflicting_route.get("parallelism", {})
    expect(
        problems,
        "conflicting preference",
        conflicting_parallelism.get("agent_preference"),
        "conflicting",
    )
    expect(
        problems,
        "conflicting preference requires model judgment",
        conflicting_parallelism.get("preference_model_judgment_required"),
        True,
    )
    expect(
        problems,
        "conflicting preference is not single-agent",
        conflicting_parallelism.get("single_agent_requested"),
        False,
    )
    expect(
        problems,
        "conflicting preference is not explicit request",
        "explicit-user-request"
        in conflicting_parallelism.get("helper_trigger_reasons", []),
        False,
    )
    expect(
        problems,
        "conflicting preference is not explicit hint",
        conflicting_parallelism.get("explicit_hint"),
        False,
    )

    unclear_route = engine.decide_route(
        user_text="我们只用单 agent 修复这个 bug",
        real_subagent_available=True,
    )
    expect(
        problems,
        "unclear preference",
        unclear_route.get("parallelism", {}).get("agent_preference"),
        "unclear",
    )
    expect(
        problems,
        "unclear preference requires model judgment",
        unclear_route.get("parallelism", {}).get("preference_model_judgment_required"),
        True,
    )
    expect(
        problems,
        "unclear preference keeps default helper",
        unclear_route.get("execution", {}).get("requested_helper_count", 0) >= 1,
        True,
    )

    plain_route = engine.decide_route(
        user_text="修复 API pagination bug",
        real_subagent_available=True,
    )
    expect(
        problems,
        "plain task has no agent preference",
        plain_route.get("parallelism", {}).get("agent_preference"),
        "none",
    )
    expect(
        problems,
        "plain task needs no preference judgment",
        plain_route.get("parallelism", {}).get("preference_model_judgment_required"),
        False,
    )
    expect(
        problems,
        "later affirmative parallel match in same clause",
        engine._explicit_parallel_requested("不要用多 agent 但用多 agent"),
        True,
    )

    review_regression_cases = (
        ("不要降级必须真实并行", False, "hard-real-parallel"),
        ("No fallback allowed - real parallel required", False, "hard-real-parallel"),
        ("不要关闭子 agent", True, "unclear"),
        ("支持禁用子 agent", True, "unclear"),
        ("Fix the permission check that fails without a subagent", True, "unclear"),
        ("用一个代理来处理跨域请求", True, "unclear"),
        ("停止继续使用子 agent", True, "single-agent"),
        ("排查为什么启用子 agent 后变慢，不要用子 agent", True, "single-agent"),
        ("不过多使用子 agent", True, "unclear"),
        ("修复主 agent 的 slot 计数", True, "none"),
        ("停用 helper 改用子 agent", True, "multi-agent"),
    )
    for text, available, expected in review_regression_cases:
        review_route = engine.decide_route(
            user_text=text,
            real_subagent_available=available,
        )
        expect(
            problems,
            f"agent preference: {text}",
            review_route.get("parallelism", {}).get("agent_preference"),
            expected,
        )
        if expected == "hard-real-parallel":
            expect(
                problems,
                f"hard parallel blocks without host: {text}",
                review_route.get("status"),
                "block",
            )

    opted_out_review = engine.decide_route(
        user_text="修复认证授权模块的并发 bug，不要用子代理",
        real_subagent_available=True,
    )
    expect(
        problems,
        "single-agent opt-out suppresses mandatory review helper",
        opted_out_review.get("execution", {}).get("requested_helper_count"),
        0,
    )
    expect(
        problems,
        "single-agent opt-out keeps independent review requirement",
        opted_out_review.get("independent_review_required"),
        True,
    )

    explicit_helper = engine.decide_route(
        user_text="修复 API pagination bug，使用 helper 做独立验证",
        real_subagent_available=True,
    )
    expect(
        problems,
        "explicit helper request spawns one helper",
        explicit_helper.get("execution", {}).get("requested_helper_count"),
        1,
    )
    expect(
        problems,
        "explicit helper request mode",
        explicit_helper.get("execution", {}).get("mode"),
        "spawn-eligible-helper",
    )

    mandatory_review = engine.decide_route(
        user_text="修改公共 API 的返回字段",
        task_intent="feature",
        real_subagent_available=True,
    )
    expect(
        problems,
        "mandatory independent review requests one helper",
        mandatory_review.get("execution", {}).get("requested_helper_count"),
        1,
    )
    expect(
        problems,
        "mandatory independent review trigger reason",
        mandatory_review.get("parallelism", {}).get("helper_trigger_reasons"),
        ["mandatory-independent-review", "nontrivial-task-default"],
    )

    many_helpers_direct = engine.decide_route(
        user_text="修复 API pagination bug",
        real_subagent_available=True,
        useful_parallel_opportunities=5,
    )
    assert_direct(problems, "many temporary helpers remain direct", many_helpers_direct)
    expect(
        problems,
        "helper requests retain total concurrency maximum",
        many_helpers_direct.get("execution", {}).get("requested_helper_count"),
        4,
    )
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
    expect(
        problems,
        "high-risk keyword routing",
        risky.get("status"),
        "needs_policy_decision",
    )
    expect(problems, "high-risk duplicate confirmation", risky.get("additional_user_confirmation_required"), False)
    expect(
        problems,
        "high-risk policy pending",
        risky.get("policy_decision", {}).get("status"),
        "pending",
    )
    expect(problems, "high-risk no write", risky.get("can_write_by_default"), False)
    expect(problems, "high-risk no commit", risky.get("can_commit_by_default"), False)
    expect(problems, "high-risk no push", risky.get("can_push_by_default"), False)
    expect(
        problems,
        "high-risk Policy route",
        risky.get("internal_module_routes"),
        ["high-risk-policy"],
    )
    assert_interaction_policy(
        problems,
        "high-risk",
        risky,
        session_required=False,
    )

    for label, text in (
        ("production", "perform a production mutation"),
        ("credential", "export credentials for another system"),
        ("irreversible external action", "perform an irreversible external action"),
        ("paid external action", "purchase a paid service with external cost"),
    ):
        pending = engine.decide_route(user_text=text, task_intent="direct-task")
        expect(problems, f"{label} status", pending.get("status"), "needs_policy_decision")
        expect(problems, f"{label} write", pending.get("can_write_by_default"), False)
        expect(problems, f"{label} commit", pending.get("can_commit_by_default"), False)
        expect(problems, f"{label} push", pending.get("can_push_by_default"), False)
        expect(
            problems,
            f"{label} requirement",
            pending.get("policy_requirement", {}).get("status"),
            "pending",
        )

    for label, text in (
        ("production analysis", "analyze production deployment logic"),
        ("credential explanation", "explain credential export policy"),
        ("paid-service comparison", "compare paid service options"),
        ("irreversible question", "why is irreversible deletion unsafe"),
        ("production analysis zh", "\u5206\u6790\u751f\u4ea7\u73af\u5883\u90e8\u7f72\u903b\u8f91"),
        ("credential explanation zh", "\u89e3\u91ca\u51ed\u636e\u5bfc\u51fa\u7b56\u7565"),
        ("paid-service comparison zh", "\u6bd4\u8f83\u4ed8\u8d39\u670d\u52a1\u9009\u9879"),
        ("irreversible question zh", "\u4e3a\u4ec0\u4e48\u4e0d\u53ef\u9006\u5220\u9664\u4e0d\u5b89\u5168"),
    ):
        readonly_risk = engine.decide_route(user_text=text)
        expect(problems, f"{label} status", readonly_risk.get("status"), "ok")
        expect(
            problems,
            f"{label} Policy routes",
            readonly_risk.get("internal_module_routes"),
            [],
        )
        expect(problems, f"{label} write", readonly_risk.get("can_write_by_default"), False)

    for label, text in (
        ("sequenced production", "analyze and then deploy production"),
        ("question-form production", "can you deploy production"),
        ("sequenced credential zh", "\u5206\u6790\u540e\u7136\u540e\u5bfc\u51fa\u51ed\u636e"),
    ):
        requested_risk = engine.decide_route(user_text=text)
        expect(
            problems,
            f"{label} status",
            requested_risk.get("status"),
            "needs_policy_decision",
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
        ("force push mirror leading", "git push --mirror origin"),
        ("force push mirror trailing", "git push origin --mirror"),
    ):
        force_push = engine.decide_route(user_text=text)
        expect(problems, f"{label} action requested", force_push["policy_requirement"]["requested_permissions"]["force_push"], True)
        expect(problems, label, force_push.get("status"), "needs_policy_decision")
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
    expect(problems, "ordinary push status", ordinary_push.get("status"), "needs_policy_decision")
    expect(problems, "ordinary push authorization", ordinary_push.get("can_push_by_default"), False)
    expect(problems, "ordinary push Policy route", ordinary_push.get("internal_module_routes"), ["high-risk-policy"])
    expect(problems, "ordinary push requested action", ordinary_push.get("policy_requirement", {}).get("requested_permissions", {}).get("push"), True)
    expect(problems, "ordinary push is not engineering write", ordinary_push.get("can_write_by_default"), False)

    no_force_option = engine.decide_route(user_text="git push origin main --no-force")
    expect(problems, "no-force option status", no_force_option.get("status"), "needs_policy_decision")
    expect(problems, "no-force option authorization", no_force_option.get("can_push_by_default"), False)

    force_option_explanation = engine.decide_route(user_text="说明 --force 参数的含义")
    if force_option_explanation.get("status") == "block":
        problems.append("standalone --force explanation must not be treated as force push")

    publish = engine.decide_route(user_text="验证后提交并 push")
    expect(problems, "publish route", publish.get("primary_route_id"), "publish.push")
    expect(problems, "publish Policy handoff", publish.get("status"), "needs_policy_decision")
    expect(problems, "commit auth", publish.get("can_commit_by_default"), False)
    expect(problems, "push auth", publish.get("can_push_by_default"), False)
    expect(problems, "publish duplicate optional modules", publish.get("optional_modules"), [])
    expect(problems, "publish review", publish["independent_review_required"], False)
    expect(problems, "publish Policy-only lifecycle", publish.get("internal_module_routes"), ["high-risk-policy"])
    expect(problems, "publish Scope lifecycle", publish.get("can_write_by_default"), False)
    expect(problems, "publish requested commit", publish.get("policy_requirement", {}).get("requested_permissions", {}).get("commit"), True)
    expect(problems, "publish requested push", publish.get("policy_requirement", {}).get("requested_permissions", {}).get("push"), True)
    expect(problems, "publish duplicate confirmation", publish.get("additional_user_confirmation_required"), False)
    expect(
        problems,
        "publish PR is not permanently forbidden",
        "PR creation"
        in publish.get("permanently_forbidden_actions", []),
        False,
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
        ("gh pr create", "gh pr create --title test"),
        ("commit plus gh pr create", "git commit and gh pr create --title test"),
    ):
        result = engine.decide_route(user_text=text)
        expect(problems, f"{label} route", result.get("primary_route_id"), "publish.push")
        expect(problems, f"{label} action requested", result["policy_requirement"]["requested_permissions"]["pr_creation"], True)
        expect(problems, f"{label} status", result.get("status"), "needs_policy_decision")
        expect(
            problems,
            f"{label} reason",
            result.get("policy_decision", {}).get("reason"),
            "explicit-current-user-git-policy-handoff",
        )
        expect(
            problems,
            f"{label} no follow-up question",
            result.get("additional_user_confirmation_required"),
            False,
        )
        expect(
            problems,
            f"{label} PR awaits canonical Policy",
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
        ("non-execution output zh", "不要运行任何命令，只输出 git commit 的命令"),
        ("non-execution display zh", "禁止执行，只展示 git push origin main"),
        ("whether review en", "review whether to git commit and git push"),
        ("quoted command", 'command example: "git commit and git push"'),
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
        expect(problems, f"{label} Policy handoff", result.get("status"), "needs_policy_decision")
        expect(problems, f"{label} commit auth", result.get("can_commit_by_default"), False)
        expect(problems, f"{label} push auth", result.get("can_push_by_default"), False)
        expect(problems, f"{label} requested commit", result.get("policy_requirement", {}).get("requested_permissions", {}).get("commit"), True)

    for label, text in (
        ("push only zh", "只 push 当前分支，不要 commit"),
        ("push only en", "push the current branch only; do not commit"),
        ("push only optional git zh", "只 git push，不要 git commit"),
        ("push only optional git en", "only git push; do not git commit"),
    ):
        result = engine.decide_route(user_text=text)
        expect(problems, f"{label} route", result.get("primary_route_id"), "publish.push")
        expect(problems, f"{label} commit auth", result.get("can_commit_by_default"), False)
        expect(problems, f"{label} Policy handoff", result.get("status"), "needs_policy_decision")
        expect(problems, f"{label} push auth", result.get("can_push_by_default"), False)
        expect(problems, f"{label} requested push", result.get("policy_requirement", {}).get("requested_permissions", {}).get("push"), True)

    adjacent_chinese = engine.decide_route(user_text="代码提交并push")
    expect(problems, "adjacent Chinese commit requested", adjacent_chinese.get("policy_requirement", {}).get("requested_permissions", {}).get("commit"), True)
    expect(problems, "adjacent Chinese push requested", adjacent_chinese.get("policy_requirement", {}).get("requested_permissions", {}).get("push"), True)
    expect(problems, "adjacent Chinese Policy handoff", adjacent_chinese.get("status"), "needs_policy_decision")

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
        "caller gate cannot create publish route",
        intent_with_gate.get("primary_route_id"),
        "",
    )
    expect(
        problems,
        "intent-only publish with gate status",
        intent_with_gate.get("status"),
        "needs-instruction-analysis",
    )
    expect(
        problems,
        "intent-only publish with gate commit",
        intent_with_gate.get("can_commit_by_default"),
        False,
    )
    expect(
        problems,
        "intent-only publish with gate push",
        intent_with_gate.get("can_push_by_default"),
        False,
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
        False,
    )
    expect(
        problems,
        "gated commit-only push",
        gated_commit_only.get("can_push_by_default"),
        False,
    )
    expect(problems, "gated commit-only requested", gated_commit_only.get("policy_requirement", {}).get("requested_permissions", {}).get("commit"), True)
    caller_cannot_override_readonly = engine.decide_route(
        user_text="review whether to git commit and git push",
        task_intent="publish.push",
        publish_authorized=True,
    )
    expect(
        problems,
        "caller cannot override readonly commit",
        caller_cannot_override_readonly.get("can_commit_by_default", False),
        False,
    )
    expect(
        problems,
        "caller cannot override readonly push",
        caller_cannot_override_readonly.get("can_push_by_default", False),
        False,
    )

    mixed_high_risk = engine.decide_route(
        user_text="git commit and deploy production",
    )
    expect(problems, "mixed high-risk remains pending", mixed_high_risk.get("status"), "needs_policy_decision")
    expect(problems, "mixed high-risk uses only Policy", mixed_high_risk.get("internal_module_routes"), ["high-risk-policy"])
    expect(problems, "mixed high-risk commit blocked", mixed_high_risk.get("can_commit_by_default"), False)

    blank = engine.decide_route()
    expect(problems, "blank", blank.get("status"), "needs-instruction-analysis")
    assert_interaction_policy(problems, "blank", blank)
    for key, expected in engine.MODEL_METADATA.items():
        expect(problems, f"model metadata {key}", bugfix.get(key), expected)

    serialized = str(engine.decide_route(user_text="修复 bug"))
    for forbidden in REMOVED_MODULES | {"wuyong-optimize-test", "wuyong-answer-html"}:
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
