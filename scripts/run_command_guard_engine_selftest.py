#!/usr/bin/env python3
"""Selftest for deterministic same-task and verification command guard."""

from __future__ import annotations

import json
from typing import Any

from command_guard_engine import classify_user_command
from habit_concurrency import habit_policy


def stable(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def assert_habit_policy(mode: str, expected_floor: int, problems: list[str], *, expected_ceiling: int | None = None) -> None:
    policy = habit_policy(mode)
    if policy is None:
        problems.append(f"{mode} habit policy must exist")
        return
    if policy.get("agent_floor") != expected_floor:
        problems.append(f"{mode} agent floor must be {expected_floor}")
    if policy.get("baseline_target") != expected_floor:
        problems.append(f"{mode} baseline target must be {expected_floor}")
    if policy.get("adaptive_concurrency") is not True:
        problems.append(f"{mode} must use adaptive concurrency")
    if policy.get("mode_hard_ceiling") != expected_ceiling:
        problems.append(f"{mode} mode hard ceiling must be {expected_ceiling!r}")


def main() -> int:
    problems: list[str] = []

    assert_habit_policy("wuyong-habit-lite", 2, problems)
    assert_habit_policy("wuyong-habit-full", 4, problems)
    assert_habit_policy("wuyong-habit-ultra", 8, problems, expected_ceiling=8)

    run_tests = classify_user_command("跑测试", active_task_no="123456")
    if run_tests["same_task_command_guard_status"] != "blocked_until_resume_gate":
        problems.append("active task verification command must block until resume gate")
    if run_tests["verification_command_guard_status"] != "blocked_until_resume_gate":
        problems.append("跑测试 must be classified as blocked verification command")
    if not run_tests["pollable_verification_plan_required"]:
        problems.append("verification command must require a Pollable Verification Plan")
    if run_tests["codex_process_name_status"] != "optional":
        problems.append("same-task command must treat Codex process name as optional metadata")
    if run_tests["next_habit_mode"] != "wuyong-habit" or run_tests["next_habit_profile"] != "lite" or run_tests["next_agent_floor"] != 2:
        problems.append("same-task command must default to canonical habit profile lite baseline 2")

    pytest_case = classify_user_command("pytest", wizard_session_active=True)
    if pytest_case["verification_command_guard_status"] != "blocked_until_resume_gate":
        problems.append("pytest in active wizard session must block until resume gate")
    if pytest_case["habit_gate_required"] is not True or pytest_case["next_habit_mode"] != "wuyong-habit" or pytest_case["next_habit_profile"] != "lite":
        problems.append("active wizard command must require canonical lite habit gate by default")
    if pytest_case["next_agent_floor"] != 2:
        problems.append("active wizard command must use lite baseline 2")

    inherited_full = classify_user_command("pytest", active_task_no="123456", inherited_habit_mode="wuyong-habit-full")
    if inherited_full["next_habit_mode"] != "wuyong-habit" or inherited_full["next_habit_profile"] != "full" or inherited_full["next_agent_floor"] != 4:
        problems.append("same-task command must preserve inherited full habit profile")
    if inherited_full["habit_gate_args"].get("inherited_habit_mode") != "wuyong-habit-full":
        problems.append("same-task command must emit habit_gate_args with inherited full mode")

    explicit_full = classify_user_command("$wuyong-habit-full 继续")
    if (
        explicit_full["habit_gate_required"] is not True
        or explicit_full["next_habit_mode"] != "wuyong-habit"
        or explicit_full["next_habit_profile"] != "full"
        or explicit_full["next_agent_floor"] != 4
    ):
        problems.append("explicit full text must require canonical habit gate even without active task")
    if explicit_full["habit_gate_args"].get("requested_mode") != "wuyong-habit-full":
        problems.append("explicit full text must set habit_gate_args.requested_mode")
    if explicit_full["codex_process_name_status"] != "optional":
        problems.append("explicit habit startup must not require a Codex process name")

    explicit_ultra = classify_user_command("$wuyong-habit-ultra 分析全仓")
    if (
        explicit_ultra["habit_gate_required"] is not True
        or explicit_ultra["next_habit_mode"] != "wuyong-habit"
        or explicit_ultra["next_habit_profile"] != "ultra"
        or explicit_ultra["next_agent_floor"] != 8
    ):
        problems.append("explicit ultra text must require habit gate with ultra baseline 8")
    if explicit_ultra["habit_gate_args"].get("requested_mode") != "wuyong-habit-ultra":
        problems.append("explicit ultra text must set habit_gate_args.requested_mode")

    explain = classify_user_command("解释一下", active_task_no="123456")
    if explain["same_task_command_guard_status"] != "blocked_until_resume_gate":
        problems.append("same-task ordinary question must still require resume preflight")
    if explain["verification_command_guard_status"] != "not_verification":
        problems.append("ordinary explanation must not be verification")
    if explain["pollable_verification_plan_required"]:
        problems.append("ordinary explanation must not require a Pollable Verification Plan")

    simple = classify_user_command("解释一下")
    if simple["same_task_command_guard_status"] != "not_required":
        problems.append("no active task simple question must not require same-task guard")

    if "unknown process must not be killed" not in run_tests["residual_process_cleanup_required_fields"]:
        problems.append("cleanup rule must forbid killing unknown processes")

    publish = classify_user_command("提交并 push 代码", active_task_no="123456", wizard_session_active=True)
    if publish["publish_command_guard_status"] != "blocked_until_publish_package_gate":
        problems.append("wizard commit/push request must block until Publish Package Gate")
    if not publish["publish_package_gate_required"]:
        problems.append("commit/push request must require Publish Package Gate")
    for section in ("Progress Status", "Closeout Sync Report", "Runtime Output Sync Gate", "Token / Context Savings Metrics", "Publish Package Gate"):
        if section not in publish["required_status_sections"]:
            problems.append(f"publish request missing required section: {section}")
    for field in (
        "explicit commit/push instruction counts as confirmation",
        "request extra confirmation only for ambiguous scope or unsafe package boundary",
        "context/artifact/knowledge sync checked before commit",
        "ARTIFACT_ROOT raw evidence is not auto-committed",
        "KNOWLEDGE_ROOT remains proposal-first unless separately authorized",
    ):
        if field not in publish["publish_package_gate_required_fields"]:
            problems.append(f"publish package gate missing field: {field}")
    if not publish["explicit_publish_instruction_counts_as_confirmation"]:
        problems.append("explicit commit/push request should count as publish confirmation")
    if "git push" not in publish["blocked_actions_before_gate"]:
        problems.append("push must be blocked before publish package gate")

    plain_publish = classify_user_command("git push")
    if plain_publish["publish_command_guard_status"] != "blocked_until_publish_package_gate":
        problems.append("plain git push must still require publish package gate")
    if plain_publish["same_task_command_guard_status"] != "not_required":
        problems.append("plain git push without active task should not pretend to be same-task resume")
    if not plain_publish["explicit_publish_instruction_counts_as_confirmation"]:
        problems.append("plain git push should count as explicit push confirmation after gate")

    if stable(run_tests) != stable(classify_user_command("跑测试", active_task_no="123456")):
        problems.append("command guard JSON is not stable")

    status = "PASS" if not problems else "FAIL"
    print(f"{status} command guard engine selftest")
    print("problems:")
    print("\n".join(f"- {item}" for item in problems) if problems else "(none)")
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
