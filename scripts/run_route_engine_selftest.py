#!/usr/bin/env python3
"""Validate deterministic route engine uses instruction analysis instead of menus."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import wuyong_route_engine  # noqa: E402


EXPECTED_INFERRED_ROUTES = {
    "\u5e2e\u6211\u505a\u8fd9\u4e2a\u4ed3\u5e93\u7684\u5065\u5eb7\u68c0\u67e5": "healthcheck",
    "\u8fd9\u4e2a\u62a5\u9519\u5e2e\u6211\u590d\u73b0\u5e76\u4fee bug": "bugfix",
    "\u5e2e\u6211\u5206\u6790\u4ee3\u7801\u4f9d\u8d56\uff0c\u4e0d\u8981\u6539\u4ee3\u7801": "code-analysis",
    "\u6211\u8981\u52a0\u4e00\u4e2a\u5c0f\u529f\u80fd\u5e76\u8865\u6d4b\u8bd5": "small-task",
    "\u8fd9\u662f\u4e00\u4e2a\u591a\u9636\u6bb5\u8fc1\u79fb\u957f\u4efb\u52a1\uff0c\u9700\u8981\u62c6\u5206\u6267\u884c": "large-playdown",
    "\u627f\u63a5 123456 \u4e4b\u524d\u7684 Codex \u4efb\u52a1\uff0c\u5148\u91cd\u5efa\u4e0a\u4e0b\u6587": "takeover",
}
REMOVED_PUBLIC_ROUTES = {"new-project.agent-friendly", "publish.push"}
WRITE_CONTRACT_FIELDS = {"allowed_files", "no_touch", "max_change_budget", "verification_command"}
REQUIRED_BUILT_IN_ROUTE_SKILLS = {
    "superpowers",
    "wuyong-workflow-runtime",
    "wuyong-task-playdown",
    "wuyong-habit",
    "wuyong-slice-contract",
}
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


def _problem(problems: list[str], label: str, actual: Any, expected: Any) -> None:
    if actual != expected:
        problems.append(f"{label}: expected {expected!r}, got {actual!r}")


def _expect_removed_menu_result(problems: list[str], item: str | int, result: dict[str, Any]) -> None:
    _problem(problems, f"removed menu {item} status", result.get("status"), "menu-removed")
    _problem(problems, f"removed menu {item} primary_route_id", result.get("primary_route_id"), "")
    _problem(problems, f"removed menu {item} public_menu_count", result.get("public_menu_count"), 0)
    _problem(problems, f"removed menu {item} menu_status", result.get("menu_status"), "removed")
    _problem(problems, f"removed menu {item} can_commit_by_default", result.get("can_commit_by_default"), False)
    _problem(problems, f"removed menu {item} can_push_by_default", result.get("can_push_by_default"), False)
    required = set(result.get("required_route_skills", []))
    if not REQUIRED_BUILT_IN_ROUTE_SKILLS <= required:
        problems.append(f"removed menu {item} missing built-in route skills: {sorted(REQUIRED_BUILT_IN_ROUTE_SKILLS - required)}")
    if "public-menu-removed" not in result.get("blocked_actions", []):
        problems.append(f"removed menu {item} must explain public-menu-removed")


def _check_inferred_route(problems: list[str], text: str, route: str) -> dict[str, Any]:
    result = wuyong_route_engine.decide_route(user_text=text)
    _problem(problems, f"inferred route primary_route_id: {text}", result.get("primary_route_id"), route)
    _problem(problems, f"inferred route public_menu_count: {text}", result.get("public_menu_count"), 0)
    _problem(problems, f"inferred route menu_status: {text}", result.get("menu_status"), "removed")
    _problem(problems, f"inferred route selected_route_source: {text}", result.get("selected_route_source"), "instruction-analysis")
    _problem(problems, f"inferred route workflow_runtime_control: {text}", result.get("workflow_runtime_control"), "required")
    _problem(problems, f"inferred route built_in_habit_status: {text}", result.get("built_in_habit_status"), "required")
    _problem(problems, f"inferred route continuous_refill_required: {text}", result.get("continuous_refill_required"), True)
    required = set(result.get("required_route_skills", []))
    if not REQUIRED_BUILT_IN_ROUTE_SKILLS <= required:
        problems.append(f"inferred route {text!r} missing built-in route skills: {sorted(REQUIRED_BUILT_IN_ROUTE_SKILLS - required)}")
    if result.get("builtin_modules") != ["wuyong-habit"]:
        problems.append(f"inferred route {text!r} must expose builtin_modules=['wuyong-habit']")
    optional_modules = set(result.get("optional_modules", []))
    conditional_modules = set(result.get("conditional_pending_modules", []))
    optional_discoverable = set(result.get("optional_discoverable_skills", []))
    optional_skills = set(result.get("optional_skills", []))
    conditional_skills = set(result.get("conditional_pending_skills", []))
    if not optional_modules <= optional_skills:
        problems.append(f"inferred route {text!r} optional_modules must be compatible subset of optional_skills")
    if not conditional_modules <= conditional_skills:
        problems.append(f"inferred route {text!r} conditional_pending_modules must be compatible subset of conditional_pending_skills")
    if optional_modules & DISCOVERABLE_ROUTE_SKILLS:
        problems.append(f"inferred route {text!r} optional_modules must not include discoverable skills: {sorted(optional_modules & DISCOVERABLE_ROUTE_SKILLS)}")
    if optional_discoverable - DISCOVERABLE_ROUTE_SKILLS:
        problems.append(f"inferred route {text!r} optional_discoverable_skills contains non-discoverable entries: {sorted(optional_discoverable - DISCOVERABLE_ROUTE_SKILLS)}")
    decomposition = result.get("decomposition_plan", {})
    for field in ("instruction_analysis", "parallel_work_units", "serial_playdown_tasks", "agent_pool_continuity_check"):
        if field not in decomposition:
            problems.append(f"inferred route {text!r} missing decomposition_plan.{field}")
    if not result.get("route_slice_template"):
        problems.append(f"inferred route {text!r} missing route_slice_template")
    if result.get("write_capable"):
        missing = WRITE_CONTRACT_FIELDS - set(result.get("required_contract_fields", []))
        if missing:
            problems.append(f"write-capable inferred route {text!r} missing contract fields {sorted(missing)}")
    _problem(problems, f"inferred route can_write_by_default: {text}", result.get("can_write_by_default"), False)
    _problem(problems, f"inferred route can_commit_by_default: {text}", result.get("can_commit_by_default"), False)
    _problem(problems, f"inferred route can_push_by_default: {text}", result.get("can_push_by_default"), False)
    return result


def main() -> int:
    problems: list[str] = []
    public_keys = set(wuyong_route_engine.PUBLIC_MENU_BRANCHES)
    _problem(problems, "PUBLIC_MENU_BRANCHES keys", public_keys, set())

    workflow_control_ok_cases = (
        ("healthcheck", {"task_intent": "healthcheck"}),
        ("bugfix", {"task_intent": "bugfix"}),
        ("code-analysis", {"task_intent": "code-analysis"}),
        ("small-task", {"task_intent": "small-task"}),
        ("large-playdown", {"task_intent": "large-playdown"}),
        ("takeover", {"task_intent": "takeover"}),
        ("task-context.resume", {"task_no": "123456"}),
        ("new-project.agent-friendly", {"task_intent": "scaffold", "scaffold_authorized": True}),
        (
            "publish.push",
            {
                "task_intent": "publish.push",
                "publish_authorized": True,
                "formal_execution_confirmed": True,
            },
        ),
    )
    for label, kwargs in workflow_control_ok_cases:
        result = wuyong_route_engine.decide_route(**kwargs)
        _problem(problems, f"{label} workflow admission status", result.get("status"), "ok")
        _problem(problems, f"{label} workflow_control_required", result.get("workflow_control_required"), True)
        _problem(
            problems,
            f"{label} workflow_control_gate_status",
            result.get("workflow_control_gate_status"),
            "pending-admission",
        )

    public_routes = {route_id for _, route_id in wuyong_route_engine.PUBLIC_MENU_BRANCHES.values()}
    for removed_route in REMOVED_PUBLIC_ROUTES:
        if removed_route in public_routes:
            problems.append(f"{removed_route} must not be exposed as a public menu route")

    for text, route in EXPECTED_INFERRED_ROUTES.items():
        _check_inferred_route(problems, text, route)

    direct_intent = wuyong_route_engine.decide_route(task_intent="bugfix")
    _problem(problems, "direct task_intent route", direct_intent.get("primary_route_id"), "bugfix")

    for item in range(1, 9):
        _expect_removed_menu_result(problems, item, wuyong_route_engine.decide_route(selected_menu_item=item))
    for item in tuple(str(index) for index in range(1, 9)):
        _expect_removed_menu_result(problems, item, wuyong_route_engine.decide_route(user_text=item))

    large = wuyong_route_engine.decide_route(user_text="\u591a\u9636\u6bb5\u8fc1\u79fb\u957f\u4efb\u52a1\u9700\u8981\u62c6\u5206")
    _problem(problems, "large-playdown route_slice_template", large.get("route_slice_template"), "playdown-plan-slice")
    _problem(problems, "large-playdown default_auto_continue_mode", large.get("default_auto_continue_mode"), "auto-readonly")
    _problem(problems, "large-playdown formal_execution_required", large.get("formal_execution_required"), False)
    _problem(problems, "large-playdown full_auto_playdown_requires_explicit_confirmation", large.get("full_auto_playdown_requires_explicit_confirmation"), True)
    forbidden = " ".join(large.get("forbidden_by_default", []))
    if "parallel by default" in forbidden:
        problems.append("large-playdown must no longer forbid parallelism by default; it should forbid unmaterialized parallel work")

    explicit_routes = getattr(wuyong_route_engine, "EXPLICIT_REQUEST_ROUTES", {})
    optional_gates = getattr(wuyong_route_engine, "OPTIONAL_GATES", {})
    non_menu_routes = getattr(wuyong_route_engine, "NON_MENU_ROUTES", {})
    if "new-project.agent-friendly" not in explicit_routes:
        problems.append("agent-friendly scaffold must be an explicit request route")
    if "publish.push" not in explicit_routes:
        problems.append("publish.push must be an explicit request route")
    if "scaffold" not in optional_gates:
        problems.append("scaffold gate must be optional, not public menu")
    if "publish" not in optional_gates:
        problems.append("publish gate must be optional, not public menu")
    for removed_route in REMOVED_PUBLIC_ROUTES:
        if removed_route not in non_menu_routes:
            problems.append(f"{removed_route} must be recorded as non-menu route")

    false_positive_publish_cases = (
        "release notes only",
        "review only, no push",
        "do not commit",
        "do not create PR",
        "\u53ea\u68c0\u67e5\u4e0d\u8981\u63d0\u4ea4",
        "\u4e0d\u8981 push",
    )
    for text in false_positive_publish_cases:
        result = wuyong_route_engine.decide_route(user_text=text)
        if result.get("primary_route_id") == "publish.push":
            problems.append(f"false-positive publish intent must not route to publish.push: {text}")

    positive_publish_cases = (
        "commit and push current branch",
        "git commit this package",
        "publish package",
        "\u63d0\u4ea4\u5e76 push \u5f53\u524d\u6539\u52a8",
    )
    for text in positive_publish_cases:
        result = wuyong_route_engine.decide_route(user_text=text)
        _problem(problems, f"positive publish primary_route_id: {text}", result.get("primary_route_id"), "publish.push")
        _problem(problems, f"positive publish public_menu_count: {text}", result.get("public_menu_count"), 0)
        _problem(problems, f"positive publish can_commit_by_default: {text}", result.get("can_commit_by_default"), False)
        _problem(problems, f"positive publish can_push_by_default: {text}", result.get("can_push_by_default"), False)
        _problem(problems, f"positive publish selected_route_source: {text}", result.get("selected_route_source"), "explicit-optional-route")
        if "push_requires_separate_confirmation" not in result.get("approval_gates", []):
            problems.append(f"positive publish must include push_requires_separate_confirmation: {text}")
        if "no force push" not in result.get("approval_gates", []):
            problems.append(f"positive publish must include no force push gate: {text}")

    positive_scaffold = wuyong_route_engine.decide_route(user_text="scaffold project")
    _problem(problems, "positive scaffold primary_route_id", positive_scaffold.get("primary_route_id"), "new-project.agent-friendly")
    _problem(problems, "positive scaffold default status", positive_scaffold.get("status"), "blocked")
    _problem(problems, "positive scaffold public_menu_count", positive_scaffold.get("public_menu_count"), 0)
    _problem(problems, "positive scaffold selected_route_source", positive_scaffold.get("selected_route_source"), "explicit-optional-route")
    if "scaffold by default" not in positive_scaffold.get("blocked_actions", []):
        problems.append("positive scaffold must keep scaffold blocked by default")

    natural_scaffold = wuyong_route_engine.decide_route(user_text="\u521b\u5efa agent \u53cb\u597d\u7684\u65b0\u9879\u76ee")
    _problem(problems, "natural scaffold primary_route_id", natural_scaffold.get("primary_route_id"), "new-project.agent-friendly")
    _problem(problems, "natural scaffold status", natural_scaffold.get("status"), "blocked")
    _problem(problems, "natural scaffold can_write_by_default", natural_scaffold.get("can_write_by_default"), False)
    _problem(problems, "natural scaffold can_commit_by_default", natural_scaffold.get("can_commit_by_default"), False)
    _problem(problems, "natural scaffold can_push_by_default", natural_scaffold.get("can_push_by_default"), False)
    for gate in ("scaffold explicit optional gate", "target directory confirmation", "file list confirmation"):
        if gate not in natural_scaffold.get("approval_gates", []):
            problems.append(f"natural scaffold missing approval gate {gate}")

    negative_natural_scaffold = wuyong_route_engine.decide_route(user_text="do not scaffold")
    if negative_natural_scaffold.get("primary_route_id") == "new-project.agent-friendly":
        problems.append("negative natural scaffold intent must not route to new-project.agent-friendly")

    diagram = wuyong_route_engine.decide_route(user_text="create a technical diagram")
    _problem(problems, "diagram inferred primary route", diagram.get("primary_route_id"), "code-analysis")
    _problem(problems, "diagram secondary route", diagram.get("secondary_route_id"), "code-analysis.diagram")
    _problem(problems, "diagram public menu count", diagram.get("public_menu_count"), 0)
    if "wuyong-diagram-designer" not in diagram.get("optional_skills", []):
        problems.append("diagram secondary route must lazy-load wuyong-diagram-designer")

    test_cochange_bugfix = wuyong_route_engine.decide_route(user_text="这个 bug 修改 src/auth/login.py，需要补 regression test")
    _problem(problems, "test cochange bugfix primary route", test_cochange_bugfix.get("primary_route_id"), "bugfix")
    _problem(problems, "test cochange bugfix secondary route", test_cochange_bugfix.get("secondary_route_id"), "execution.test-cochange")
    _problem(problems, "test cochange bugfix public menu count", test_cochange_bugfix.get("public_menu_count"), 0)
    for skill in ("wuyong-optimize-test", "wuyong-testcase-normalizer", "wuyong-verification-orchestrator"):
        if skill not in test_cochange_bugfix.get("optional_skills", []):
            problems.append(f"test cochange bugfix must lazy-load {skill}")
    if "wuyong-optimize-test" not in test_cochange_bugfix.get("conditional_pending_skills", []):
        problems.append("test cochange bugfix must mark wuyong-optimize-test conditional pending")
    for requirement in ("Test Co-change Gate", "test/test-manifest.json mapping", "verification command evidence or waived_by_user"):
        if requirement not in test_cochange_bugfix.get("evidence_requirements", []):
            problems.append(f"test cochange bugfix missing evidence requirement: {requirement}")
    for gate in ("Test Co-change Gate", "Verification Gate evidence or waiver"):
        if gate not in test_cochange_bugfix.get("approval_gates", []):
            problems.append(f"test cochange bugfix missing approval gate: {gate}")
    _problem(problems, "test cochange bugfix can_write_by_default", test_cochange_bugfix.get("can_write_by_default"), False)
    _problem(problems, "test cochange bugfix can_commit_by_default", test_cochange_bugfix.get("can_commit_by_default"), False)
    _problem(problems, "test cochange bugfix can_push_by_default", test_cochange_bugfix.get("can_push_by_default"), False)

    test_cochange_small = wuyong_route_engine.decide_route(user_text="我要加一个小功能并补测试")
    _problem(problems, "test cochange small-task primary route", test_cochange_small.get("primary_route_id"), "small-task")
    _problem(problems, "test cochange small-task secondary route", test_cochange_small.get("secondary_route_id"), "execution.test-cochange")
    _problem(problems, "test cochange small-task public menu count", test_cochange_small.get("public_menu_count"), 0)

    explicit_test_cochange = wuyong_route_engine.decide_route(user_text="使用 wuyong-optimize-test 检查测试共变更")
    _problem(problems, "explicit test cochange primary route", explicit_test_cochange.get("primary_route_id"), "small-task")
    _problem(problems, "explicit test cochange secondary route", explicit_test_cochange.get("secondary_route_id"), "execution.test-cochange")
    _problem(problems, "explicit test cochange public menu count", explicit_test_cochange.get("public_menu_count"), 0)

    explicit_test_cochange_intent = wuyong_route_engine.decide_route(task_intent="execution.test-cochange")
    _problem(problems, "explicit task_intent test cochange primary route", explicit_test_cochange_intent.get("primary_route_id"), "small-task")
    _problem(problems, "explicit task_intent test cochange secondary route", explicit_test_cochange_intent.get("secondary_route_id"), "execution.test-cochange")
    _problem(problems, "explicit task_intent test cochange public menu count", explicit_test_cochange_intent.get("public_menu_count"), 0)

    publish_test_cochange = wuyong_route_engine.decide_route(user_text="publish package，包含行为代码改动和测试共变更检查")
    _problem(problems, "publish test cochange primary route", publish_test_cochange.get("primary_route_id"), "publish.push")
    _problem(problems, "publish test cochange secondary route", publish_test_cochange.get("secondary_route_id"), "execution.test-cochange")
    _problem(problems, "publish test cochange status", publish_test_cochange.get("status"), "blocked")
    _problem(problems, "publish test cochange can_commit_by_default", publish_test_cochange.get("can_commit_by_default"), False)
    _problem(problems, "publish test cochange can_push_by_default", publish_test_cochange.get("can_push_by_default"), False)

    docs_only = wuyong_route_engine.decide_route(user_text="docs-only，只改 README，不改行为代码")
    if docs_only.get("secondary_route_id") == "execution.test-cochange":
        problems.append("docs-only change must not activate execution.test-cochange")

    large_plan_only_test = wuyong_route_engine.decide_route(user_text="这是一个多阶段迁移长任务，需要拆分执行并补 regression test")
    _problem(problems, "large plan-only keeps primary route", large_plan_only_test.get("primary_route_id"), "large-playdown")
    _problem(problems, "large plan-only must not activate test cochange", large_plan_only_test.get("secondary_route_id"), "large-playdown.plan-only")

    blank = wuyong_route_engine.decide_route()
    _problem(problems, "blank activation status", blank.get("status"), "needs-instruction-analysis")
    _problem(problems, "blank activation primary_route_id", blank.get("primary_route_id"), "")
    _problem(problems, "blank activation public_menu_count", blank.get("public_menu_count"), 0)
    _problem(problems, "blank activation menu_status", blank.get("menu_status"), "removed")
    _problem(problems, "blank activation workflow_runtime_control", blank.get("workflow_runtime_control"), "required")
    _problem(problems, "blank activation workflow_control_required", blank.get("workflow_control_required"), False)
    _problem(
        problems,
        "blank activation workflow_control_gate_status",
        blank.get("workflow_control_gate_status"),
        "not-applicable-non-executable",
    )

    if problems:
        print("Route engine selftest FAILED:")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("Route engine selftest PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
