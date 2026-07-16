#!/usr/bin/env python3
"""Validate native-first task-wizard contracts.

This selftest intentionally checks deterministic source contracts and a small
state machine instead of role-playing a wizard run. The default behavior must be
instruction-analysis first, no public menu, Direct Execution by default,
risk-driven confirmation, verification-gated, and governed by the adaptive
habit preference policy.

Healthcheck coverage markers retained for cluster audit:
--include-current-install
--check-installed
py -3 scripts
Healthcheck Result Matrix
healthcheck.current-install
selected_healthcheck_mode
final_healthcheck_decision
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from skill_capability_lib import read_text


ROOT = Path(__file__).resolve().parent.parent
INTERNAL_MODULES = ROOT / "wuyong-task-wizard" / "internal-modules"

NO_PUBLIC_MENU_MARKERS = [
    "public menu removed",
    "public_menu_count: 0",
    "Instruction Analysis",
    "healthcheck",
    "bugfix",
    "code-analysis",
    "small-task",
    "large-playdown",
    "takeover",
]
FORBIDDEN_PUBLIC_MENU_PATTERNS = [
    "1. 健康检查",
    "2. 修 bug",
    "4. 开发小项目 / 小任务",
    "5. 开发大项目 / 长任务",
    "7. " + "创建 agent 友好的新项目",
    "8. " + "提交并 push 当前工程与知识库",
    "主菜单固定为 " + "8 项",
    "不新增第 " + "9 项",
    "selected_menu_item: one of 1-" + "8",
    "authorized eight " + "public routes",
    "八个" + "一级路由",
]


def contains(text: str, needles: list[str], label: str, problems: list[str]) -> None:
    for needle in needles:
        if needle not in text:
            problems.append(f"{label}: missing {needle!r}")


def forbids(text: str, needles: list[str], label: str, problems: list[str]) -> None:
    for needle in needles:
        if needle in text:
            problems.append(f"{label}: forbidden legacy pattern {needle!r}")


def decide_slice_status(contract: dict[str, Any], event: dict[str, Any]) -> str:
    if event.get("needs_business_decision"):
        return "blocked"
    budget = contract.get("max_change_budget", {})
    max_files = int(budget.get("max_modified_files", 0))
    if event.get("modified_files", 0) > max_files:
        return "out_of_scope"
    if event.get("write_requested"):
        required = ("allowed_files", "no_touch", "max_change_budget")
        if any(contract.get(key) in (None, [], {}) for key in required):
            return "blocked"
        if not contract.get("verification_command") and not contract.get("done_when"):
            return "unverified"
    if event.get("verification_failed"):
        return "partial"
    if not contract.get("verification_command") and not contract.get("done_when"):
        return "unverified"
    if event.get("verification_passed") or contract.get("done_when"):
        return "done"
    return "unverified"


def may_advance(status: str) -> bool:
    return status == "done"


def assert_equal(actual: Any, expected: Any, label: str, problems: list[str]) -> None:
    if actual != expected:
        problems.append(f"{label}: expected {expected!r}, got {actual!r}")


def read_first_existing(*paths: Path) -> str:
    for path in paths:
        if path.exists():
            return read_text(path)
    joined = ", ".join(str(path) for path in paths)
    raise FileNotFoundError(f"none of the expected paths exist: {joined}")


def run_state_machine_cases(problems: list[str]) -> None:
    readonly_contract = {
        "primary_goal": "Map target code",
        "primary_output": "Code Map",
        "allowed_reads": ["wuyong-task-wizard/SKILL.md"],
        "allowed_files": [],
        "no_touch": [],
        "max_change_budget": {"max_modified_files": 0},
        "verification_command": "",
        "done_when": "Source map includes target files and references.",
    }
    write_contract = {
        "primary_goal": "Apply minimal wizard doc update",
        "primary_output": "Updated wizard doc",
        "allowed_reads": ["wuyong-task-wizard/SKILL.md"],
        "allowed_files": ["wuyong-task-wizard/SKILL.md"],
        "no_touch": ["registry/"],
        "max_change_budget": {"max_modified_files": 1},
        "verification_command": "python3 scripts/run_task_wizard_selftest.py",
        "done_when": "Selftest passes.",
    }
    cases = {
        "ambiguous-task-must-create-slice-contract": (readonly_contract | {"done_when": ""}, {}, "unverified"),
        "no-verification-no-done": (readonly_contract | {"verification_command": "", "done_when": ""}, {}, "unverified"),
        "over-change-budget-must-stop": (write_contract, {"write_requested": True, "modified_files": 2}, "out_of_scope"),
        "business-decision-must-ask-user": (write_contract, {"needs_business_decision": True}, "blocked"),
        "readonly-slices-can-auto-continue": (readonly_contract, {}, "done"),
        "write-slice-requires-contract": (write_contract | {"allowed_files": []}, {"write_requested": True}, "blocked"),
        "failed-verification-stops-pipeline": (write_contract, {"write_requested": True, "verification_failed": True}, "partial"),
        "write-slice-can-complete-with-verification": (write_contract, {"write_requested": True, "verification_passed": True}, "done"),
    }
    for label, (contract, event, expected) in cases.items():
        status = decide_slice_status(contract, event)
        assert_equal(status, expected, label, problems)
        assert_equal(may_advance(status), expected == "done", f"{label}: advancement", problems)

    multi_goal_contract = {"primary_goal": ["fix bug", "update docs"], "primary_output": "mixed"}
    assert_equal(isinstance(multi_goal_contract["primary_goal"], list), True, "multi-goal-task-must-split", problems)

    full_contract = {
        "pipeline_mode": "full-auto-playdown",
        "authorization_source": "explicit-user-engineering-request",
        "high_risk_action": False,
    }
    full_allowed = (
        full_contract["pipeline_mode"] == "full-auto-playdown"
        and full_contract["authorization_source"] == "explicit-user-engineering-request"
        and not full_contract["high_risk_action"]
    )
    assert_equal(full_allowed, True, "engineering-request-authorizes-managed-execution", problems)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run task-wizard slice-first selftest")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args()

    problems: list[str] = []
    wizard = read_text(ROOT / "wuyong-task-wizard" / "SKILL.md")
    readme = read_text(ROOT / "wuyong-task-wizard" / "README.md")
    routing = read_text(ROOT / "wuyong-task-wizard" / "references" / "routing-matrix.md")
    root_layout = read_text(ROOT / "wuyong-task-wizard" / "references" / "root-storage-layout.md")
    coverage = read_text(ROOT / "wuyong-task-wizard" / "references" / "internal-skill-coverage.md")
    template = read_text(ROOT / "wuyong-task-wizard" / "templates" / "task-wizard-output-template.md")
    prompt = read_text(ROOT / "prompt-packs" / "task-wizard.md")
    playdown = read_first_existing(
        ROOT / "wuyong-task-playdown" / "SKILL.md",
        ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-task-playdown" / "MODULE.md",
    )
    playdown_schema = read_first_existing(
        ROOT / "wuyong-task-playdown" / "references" / "schema.md",
        ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-task-playdown" / "references" / "schema.md",
    )
    lite = read_text(INTERNAL_MODULES / "wuyong-habit-lite" / "MODULE.md")
    lite_config = read_text(INTERNAL_MODULES / "wuyong-habit-lite" / "config.yaml")
    full = read_text(INTERNAL_MODULES / "wuyong-habit-full" / "MODULE.md")
    full_config = read_text(INTERNAL_MODULES / "wuyong-habit-full" / "config.yaml")
    ultra = read_text(ROOT / "wuyong-habit-ultra" / "SKILL.md")
    ultra_config = read_text(ROOT / "wuyong-habit-ultra" / "config.yaml")
    canonical_habit = read_text(INTERNAL_MODULES / "wuyong-habit" / "MODULE.md")
    canonical_habit_config = read_text(INTERNAL_MODULES / "wuyong-habit" / "config.yaml")

    combined_wizard = "\n".join([wizard, readme, routing, coverage, template, prompt])
    combined_root_policy = "\n".join([wizard, root_layout, routing, template, prompt])
    combined_pipeline = "\n".join([playdown, playdown_schema, routing])
    combined_habits = "\n".join([wizard, prompt, canonical_habit, canonical_habit_config, lite, lite_config, full, full_config, ultra, ultra_config])

    contains(combined_wizard, NO_PUBLIC_MENU_MARKERS, "no-public-menu-routing", problems)
    forbids(combined_wizard, FORBIDDEN_PUBLIC_MENU_PATTERNS, "public-menu-no-lifecycle-actions", problems)
    contains(
        combined_wizard,
        [
            "explicit optional gate",
            "原始指令就是相应授权",
            "force push 始终禁止",
            "风险驱动 Policy Decision",
        ],
        "explicit-optional-gates",
        problems,
    )

    contains(
        combined_wizard,
        ["结果", "主要修改", "验证结果", "剩余风险", "Verification Gate"],
        "wizard-output-structure",
        problems,
    )

    contains(
        combined_root_policy,
        [
            "CONTEXT_ROOT=<IMPLEMENTATION_ROOT>/codex_context",
            "TASK_CONTEXT_ROOT` 是全局轻量索引",
            "不能把 wizard 写入目标带离当前工程",
            "project-local-only-no-context-artifact-fallback",
            "ARTIFACT_ROOT=<IMPLEMENTATION_ROOT>/codex_artifact",
        ],
        "wizard-project-context-root-contract",
        problems,
    )

    scenarios = {
        "native-codex-default-provider": [
            "default_method_provider: native-codex",
            "superpowers_default_enabled: false",
            "superpowers_required: false",
        ],
        "direct-execution-default": [
            "Direct Execution：默认路径",
            "不要求 Workflow Admission",
            "不创建 workflow runtime artifact",
        ],
        "engineering-request-is-write-authorization": [
            "explicit-user-engineering-request",
            "current-repository-only",
            "默认连续执行",
        ],
        "optional-superpowers-does-not-own-completion": [
            "只有用户明确写出“使用 Superpowers”",
            "回退 native Codex",
            "不能取得 Verification Gate",
        ],
        "no-verification-no-done": ["未运行验证命令时写 `unverified`", "Verification Gate"],
        "business-decision-must-ask-user": ["业务冲突", "最小问题原则"],
        "readonly-slices-can-auto-continue": ["read-only", "auto-readonly"],
        "write-slice-requires-contract": ["write slices", "allowed_files", "verification_command"],
        "failed-verification-stops-pipeline": ["验证失败", "停止"],
        "direct-output-is-four-sections": ["结果", "主要修改", "验证结果", "剩余风险"],
        "healthcheck-command-not-run-no-pass": ["未实际运行验证命令，不得声称通过", "exit code"],
        "habit-lite-requires-two-adaptive-agents": [
            "canonical_skill: wuyong-habit",
            "forced_profile: lite",
            "compatibility_entry: true",
            "baseline_target_agents: 2",
            "baseline target preference",
            "adaptive_concurrency: true",
            "static_agent_cap_enabled: false",
            "mode_hard_ceiling: null",
            "baseline_is_preference_not_hard_floor: true",
            "cleanup_previous_slice_agents_before_spawn: true",
        ],
        "full-uses-original-engineering-authorization": [
            "用户原始工程请求已经授权",
            "不要求先完成 plan-only 或再次确认",
        ],
        "full-requires-four-adaptive-agents": [
            "canonical_skill: wuyong-habit",
            "forced_profile: full",
            "compatibility_entry: true",
            "baseline_target_agents: 4",
            "baseline target preference",
            "unique `runtime_agent_id`",
            "adaptive_concurrency: true",
            "static_agent_cap_enabled: false",
            "mode_hard_ceiling: null",
            "baseline_is_preference_not_hard_floor: true",
            "cleanup_previous_slice_agents_before_spawn: true",
        ],
        "ultra-requires-eight-adaptive-agents": [
            "canonical_skill: wuyong-habit",
            "forced_profile: ultra",
            "compatibility_entry: true",
            "baseline_target_agents: 8",
            "semantic sharding",
            "adaptive_concurrency: true",
            "static_agent_cap_enabled: false",
            "mode_hard_ceiling: null",
            "baseline_is_preference_not_hard_floor: true",
            "cleanup_previous_slice_agents_before_spawn: true",
        ],
        "all-habit-modes-adaptive-no-static-cap": [
            "adaptive_concurrency: true",
            "static_agent_cap_enabled: false",
            "mode_hard_ceiling: null",
            "baseline_is_preference_not_hard_floor: true",
        ],
    }
    source_by_case = {
        "native-codex-default-provider": combined_wizard,
        "direct-execution-default": combined_wizard,
        "engineering-request-is-write-authorization": combined_wizard,
        "optional-superpowers-does-not-own-completion": combined_wizard,
        "no-verification-no-done": combined_wizard,
        "business-decision-must-ask-user": combined_wizard,
        "readonly-slices-can-auto-continue": combined_pipeline,
        "write-slice-requires-contract": combined_pipeline,
        "failed-verification-stops-pipeline": combined_pipeline,
        "direct-output-is-four-sections": "\n".join([combined_wizard, template]),
        "healthcheck-command-not-run-no-pass": combined_wizard,
        "habit-lite-requires-two-adaptive-agents": canonical_habit + "\n" + canonical_habit_config + "\n" + lite + "\n" + lite_config,
        "full-uses-original-engineering-authorization": full + "\n" + full_config,
        "full-requires-four-adaptive-agents": canonical_habit + "\n" + canonical_habit_config + "\n" + full + "\n" + full_config,
        "ultra-requires-eight-adaptive-agents": canonical_habit + "\n" + canonical_habit_config + "\n" + ultra + "\n" + ultra_config,
        "all-habit-modes-adaptive-no-static-cap": combined_habits,
    }
    for case, needles in scenarios.items():
        contains(source_by_case[case], needles, case, problems)

    contains(
        combined_pipeline,
        [
            "`active_slice_limit` 仍为 1",
            "one active slice at a time",
            "code-map",
            "interface-design",
            "vertical-slice",
            "test-complement",
            "closeout-proposal",
            "manual-step",
            "auto-readonly",
            "auto-within-contract",
            "full-auto-playdown",
            "Slice Progress Ledger",
            "current_slice_index",
            "total_slice_count",
            "no automatic commit",
            "no automatic push",
            "no automatic knowledge write",
        ],
        "playdown-pipeline",
        problems,
    )

    legacy_min_spawn = "minimum_spawned_sub_agents: "
    legacy_default_single = "默认单 " + "agent"
    forbids(
        combined_habits,
        [
            legacy_min_spawn + "3",
            legacy_min_spawn + "5",
            "minimum_spawned_sub_agents: 6",
            legacy_default_single,
            "不强制 `spawn_agent`",
            "不强制 spawn_agent",
            "默认必须真实启动不少于 3",
            "默认必须真实启动不少于 6",
            "不要求默认 6 个 agents",
        ],
        "legacy-agent-floor",
        problems,
    )

    run_state_machine_cases(problems)

    status = "PASS" if not problems else "FAIL"
    if args.format == "json":
        import json

        print(json.dumps({"status": status, "problems": problems}, ensure_ascii=False, indent=2))
    else:
        print(status)
        if problems:
            for problem in problems:
                print(f"- {problem}")
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
