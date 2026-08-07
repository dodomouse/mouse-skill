#!/usr/bin/env python3
"""Validate project-init trigger, action, mode, and exclusion routing."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import wuyong_route_engine as engine  # noqa: E402


LOADER_PATH = ROOT / "wuyong-task-wizard" / "scripts" / "internal_module_loader.py"
TASK_INIT_MODULE = "wuyong-task-init"


def load_loader() -> Any:
    spec = importlib.util.spec_from_file_location("internal_module_loader", LOADER_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {LOADER_PATH}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def expect(
    problems: list[str],
    label: str,
    actual: Any,
    expected: Any,
) -> None:
    if actual != expected:
        problems.append(f"{label}: expected {expected!r}, got {actual!r}")


def assert_project_init(
    problems: list[str],
    label: str,
    result: dict[str, Any],
    *,
    action: str,
    mode: str,
) -> None:
    expect(problems, f"{label} status", result.get("status"), "ok")
    expect(problems, f"{label} route", result.get("primary_route_id"), "project-init")
    expect(problems, f"{label} module", result.get("internal_module"), TASK_INIT_MODULE)
    expect(problems, f"{label} action", result.get("task_init_action"), action)
    expect(problems, f"{label} mode", result.get("project_mode"), mode)
    expect(problems, f"{label} execution", result.get("execution_mode"), "direct-execution")
    expect(problems, f"{label} public menu", result.get("public_menu_count", 0) or 0, 0)
    interaction = result.get("interaction_policy", {})
    expect(problems, f"{label} default interactions", interaction.get("default"), 0)
    expect(problems, f"{label} maximum interactions", interaction.get("maximum"), 10)
    expect(problems, f"{label} current interactions", interaction.get("current"), 0)
    expect(problems, f"{label} interaction session", interaction.get("session_required"), False)
    if TASK_INIT_MODULE not in result.get("optional_modules", []):
        problems.append(f"{label}: task-init module was not selected")


def assert_not_project_init(
    problems: list[str],
    label: str,
    result: dict[str, Any],
) -> None:
    if result.get("primary_route_id") == "project-init":
        problems.append(f"{label}: ordinary/domain-only request selected project-init")
    if result.get("internal_module") == TASK_INIT_MODULE:
        problems.append(f"{label}: ordinary/domain-only request exposed task-init module")
    if TASK_INIT_MODULE in result.get("optional_modules", []):
        problems.append(f"{label}: ordinary/domain-only request loaded task-init module")


def main() -> int:
    problems: list[str] = []

    positive_cases = (
        (
            "user exact initialize current repository",
            {"user_text": "初始化当前仓库的 AI 开发约束体系"},
            "initialize",
            "existing-project",
        ),
        (
            "user exact existing maps",
            {"user_text": "给这个已有工程建立代码地图和背景知识"},
            "initialize",
            "existing-project",
        ),
        (
            "existing project maps variant",
            {"user_text": "为已有项目建立代码地图和背景知识"},
            "initialize",
            "existing-project",
        ),
        (
            "user exact refresh current code map",
            {"user_text": "刷新当前工程的代码地图"},
            "refresh",
            "existing-project",
        ),
        (
            "user exact validate project profile",
            {"user_text": "检查项目画像是否过期"},
            "validate",
            "existing-project",
        ),
        (
            "user exact initialize greenfield",
            {"user_text": "把这个新项目初始化为适合 Codex 开发的工程"},
            "initialize",
            "greenfield-project",
        ),
        (
            "existing initialize",
            {"user_text": "初始化现有项目的 Agent 开发体系和项目级约束"},
            "initialize",
            "existing-project",
        ),
        (
            "greenfield initialize",
            {"user_text": "把这个新项目初始化为适合 Codex 长期开发的工程"},
            "initialize",
            "greenfield-project",
        ),
        (
            "existing refresh",
            {"user_text": "刷新已有工程的项目画像、命令目录和开发基线"},
            "refresh",
            "existing-project",
        ),
        (
            "existing combined baseline",
            {"user_text": "给已有工程补齐项目画像、代码地图、背景知识和开发约束"},
            "initialize",
            "existing-project",
        ),
        (
            "existing validate",
            {"user_text": "检查现有项目画像和 Agent 开发约束是否过期"},
            "validate",
            "existing-project",
        ),
        (
            "explicit refresh intent",
            {"task_intent": "project-init.refresh"},
            "refresh",
            "existing-project",
        ),
        (
            "agent-friendly compatibility",
            {"user_text": "初始化一个新的 agent-friendly 工程开发基线"},
            "initialize",
            "greenfield-project",
        ),
        (
            "english greenfield initialize",
            {"user_text": "Create a new project with an Agent development system"},
            "initialize",
            "greenfield-project",
        ),
        (
            "english validate",
            {"user_text": "Check whether the existing project profile is outdated"},
            "validate",
            "existing-project",
        ),
    )
    for label, kwargs, action, mode in positive_cases:
        assert_project_init(
            problems,
            label,
            engine.decide_route(**kwargs),
            action=action,
            mode=mode,
        )

    validate = engine.decide_route(user_text="检查项目工程资料和 Agent 约束是否过期")
    expect(problems, "validate is read-only", validate.get("can_write_by_default"), False)

    negative_cases = (
        ("user exact ordinary bugfix", "修复一个登录 Bug"),
        ("user exact function analysis", "分析这个函数"),
        ("user exact ordinary feature", "给 FFT 增加一个窗函数"),
        ("user exact project tests", "运行项目测试"),
        ("user exact PR review", "审查当前 PR"),
        ("scope-lock only", "当前任务只需要 Scope Lock，不初始化项目资料"),
    )
    for label, text in negative_cases:
        assert_not_project_init(problems, label, engine.decide_route(user_text=text))

    code_map = engine.decide_route(user_text="只生成代码地图")
    assert_not_project_init(problems, "code-map only", code_map)
    expect(
        problems,
        "code-map discoverable skill",
        code_map.get("optional_discoverable_skills"),
        ["wuyong-code-map"],
    )

    business_map = engine.decide_route(
        user_text="只维护业务知识库"
    )
    assert_not_project_init(problems, "business-map only", business_map)
    expect(
        problems,
        "business-map discoverable skill",
        business_map.get("optional_discoverable_skills"),
        ["wuyong-business-map"],
    )

    loader = load_loader()
    loader_result = loader.command_route(ROOT / "wuyong-task-wizard", "project-init")
    expect(problems, "loader route status", loader_result.get("status"), "PASS")
    loaded = [
        str(record.get("module_id") or "")
        for record in loader_result.get("records", [])
        if isinstance(record, dict)
    ]
    expect(problems, "loader route modules", loaded, [TASK_INIT_MODULE])

    expect(problems, "public menu remains empty", engine.PUBLIC_MENU_BRANCHES, {})

    if problems:
        print("Project-init routing selftest FAILED:")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("Project-init routing selftest PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
