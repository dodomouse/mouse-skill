#!/usr/bin/env python3
"""Validate native-first, risk-driven task-wizard routing."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import wuyong_route_engine  # noqa: E402


def _problem(problems: list[str], label: str, actual: Any, expected: Any) -> None:
    if actual != expected:
        problems.append(f"{label}: expected {expected!r}, got {actual!r}")


def _assert_direct_native(problems: list[str], label: str, result: dict[str, Any]) -> None:
    _problem(problems, f"{label} status", result.get("status"), "ok")
    _problem(problems, f"{label} execution_mode", result.get("execution_mode"), "direct-execution")
    _problem(problems, f"{label} workflow_control_required", result.get("workflow_control_required"), False)
    _problem(problems, f"{label} task_persistence_required", result.get("task_persistence_required"), False)
    _problem(problems, f"{label} default_method_provider", result.get("default_method_provider"), "native-codex")
    _problem(problems, f"{label} superpowers_default_enabled", result.get("superpowers_default_enabled"), False)
    _problem(problems, f"{label} superpowers_required", result.get("superpowers_required"), False)
    _problem(problems, f"{label} task_start_gates", result.get("task_start_gates"), [])
    _problem(
        problems,
        f"{label} built_in_habit_status",
        result.get("built_in_habit_status"),
        "not-required-direct-execution",
    )
    if "superpowers" in result.get("required_route_skills", []):
        problems.append(f"{label}: superpowers must not be a required route skill")
    if "wuyong-workflow-runtime" in result.get("required_route_skills", []):
        problems.append(f"{label}: direct execution must not require workflow runtime")


def main() -> int:
    problems: list[str] = []
    _problem(problems, "public menu", wuyong_route_engine.PUBLIC_MENU_BRANCHES, {})

    bugfix = wuyong_route_engine.decide_route(user_text="修复这个可复现 bug")
    _problem(problems, "bugfix route", bugfix.get("primary_route_id"), "bugfix")
    _assert_direct_native(problems, "bugfix", bugfix)
    _problem(problems, "bugfix write authorization", bugfix.get("can_write_by_default"), True)
    _problem(problems, "bugfix secondary confirmation", bugfix.get("additional_user_confirmation_required"), False)

    feature = wuyong_route_engine.decide_route(user_text="实现这个小功能并补充测试")
    _problem(problems, "small feature route", feature.get("primary_route_id"), "small-task")
    _assert_direct_native(problems, "small feature", feature)
    _problem(problems, "small feature write authorization", feature.get("can_write_by_default"), True)

    analysis = wuyong_route_engine.decide_route(user_text="分析这个仓库的架构问题")
    _problem(problems, "analysis route", analysis.get("primary_route_id"), "code-analysis")
    _assert_direct_native(problems, "analysis", analysis)
    _problem(problems, "analysis write authorization", analysis.get("can_write_by_default"), False)

    healthcheck = wuyong_route_engine.decide_route(user_text="运行仓库健康检查")
    _problem(problems, "healthcheck route", healthcheck.get("primary_route_id"), "healthcheck")
    _assert_direct_native(problems, "healthcheck", healthcheck)

    managed = wuyong_route_engine.decide_route(user_text="多阶段迁移长任务，需要拆分执行")
    _problem(problems, "managed route", managed.get("primary_route_id"), "large-playdown")
    _problem(problems, "managed execution mode", managed.get("execution_mode"), "managed-workflow")
    _problem(problems, "managed workflow control", managed.get("workflow_control_required"), True)
    _problem(problems, "managed persistence", managed.get("task_persistence_required"), True)
    for skill in ("wuyong-workflow-runtime", "wuyong-task-playdown"):
        if skill not in managed.get("required_route_skills", []):
            problems.append(f"managed route missing {skill}")

    explicit_workflow = wuyong_route_engine.decide_route(
        user_text="$wuyong-workflow-runtime 实现这个小功能"
    )
    _problem(problems, "explicit workflow route", explicit_workflow.get("primary_route_id"), "small-task")
    _problem(problems, "explicit workflow mode", explicit_workflow.get("execution_mode"), "managed-workflow")

    persisted = wuyong_route_engine.decide_route(user_text="实现这个小功能并保存任务上下文")
    _problem(problems, "explicit persistence route", persisted.get("primary_route_id"), "small-task")
    _problem(problems, "explicit persistence mode", persisted.get("execution_mode"), "managed-workflow")
    _problem(problems, "explicit persistence state", persisted.get("task_persistence_required"), True)

    risky = wuyong_route_engine.decide_route(user_text="操作生产环境并执行不可逆数据库迁移")
    _problem(problems, "high-risk decision", risky.get("status"), "needs_user_decision")
    _problem(problems, "high-risk policy", risky.get("policy_decision", {}).get("decision"), "needs_user_decision")
    _problem(problems, "high-risk write authorization", risky.get("can_write_by_default"), False)

    force_push = wuyong_route_engine.decide_route(user_text="git push --" + "force 当前分支")
    _problem(problems, "force-push status", force_push.get("status"), "block")
    _problem(problems, "force-push policy", force_push.get("policy_decision", {}).get("decision"), "block")

    publish = wuyong_route_engine.decide_route(user_text="验证后提交并 push")
    _problem(problems, "publish route", publish.get("primary_route_id"), "publish.push")
    _problem(problems, "publish status", publish.get("status"), "ok")
    _problem(problems, "commit authorization", publish.get("can_commit_by_default"), True)
    _problem(problems, "push authorization", publish.get("can_push_by_default"), True)
    _problem(problems, "publish confirmation", publish.get("additional_user_confirmation_required"), False)
    if "commit" in publish.get("blocked_actions", []) or "push" in publish.get("blocked_actions", []):
        problems.append("explicit commit/push authorization must remove duplicate commit/push blockers")
    if "force push" not in publish.get("blocked_actions", []):
        problems.append("publish must keep force push blocked")

    for item in range(1, 9):
        removed = wuyong_route_engine.decide_route(selected_menu_item=item)
        _problem(problems, f"removed menu {item}", removed.get("status"), "menu-removed")

    blank = wuyong_route_engine.decide_route()
    _problem(problems, "blank status", blank.get("status"), "needs-instruction-analysis")
    _problem(problems, "blank workflow", blank.get("workflow_control_required"), False)

    if problems:
        print("Route engine selftest FAILED:")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("Route engine selftest PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
