#!/usr/bin/env python3
"""End-to-end habit runtime contract selftest."""

from __future__ import annotations

import json
from typing import Any

from habit_agent_cleanup_gate import evaluate_cleanup_gate
from habit_gate import evaluate_habit_gate

PROCESS_NAME = "main-codex"


def agent(role: str, index: int) -> dict[str, Any]:
    return {
        "role": role,
        "spawn_call_id": f"spawn-{index}",
        "status": "completed",
        "one_line_result": "ok",
        "scope": f"scope-{index}",
        "scope_key": f"scope-{index}",
        "work_unit_id": f"work-{index}",
        "evidence_links": [f"artifact://habit/{index}"],
    }


def evidence(mode: str, count: int) -> list[dict[str, Any]]:
    roles = {
        "wuyong-habit-lite": ["Primary Specialist / Investigation", "Independent Reviewer / Verifier"],
        "wuyong-habit-full": ["Planning / Scope / Boundary", "Investigation / Implementation", "Verification / Testing", "Review / Evidence / Integration"],
    }[mode]
    return [agent(roles[index % len(roles)], index) for index in range(count)]


def assert_true(condition: bool, message: str, problems: list[str]) -> None:
    if not condition:
        problems.append(message)


def ready_unit(index: int) -> dict[str, object]:
    return {
        "work_unit_id": f"ready-{index}",
        "scope": f"ready-{index}",
        "scope_key": f"ready-{index}",
        "resource_class": "readonly",
        "state": "ready",
        "depends_on": [],
        "allowed_paths": ["."],
        "no_touch_paths": [],
        "risk_level": "low",
        "verification_hint": "selftest",
    }


def main() -> int:
    problems: list[str] = []
    cases: list[str] = []

    missing_cleanup = evaluate_habit_gate("wuyong-habit-full", 4, evidence("wuyong-habit-full", 4), "satisfied", "resume", codex_process_name=PROCESS_NAME)
    assert_true(missing_cleanup["activation_status"] != "satisfied", "missing cleanup gate must block full activation", problems)
    assert_true(missing_cleanup["cleanup_gate_status"] == "missing", "missing cleanup status must be explicit", problems)
    cases.append("missing-cleanup-blocks-full")

    cleanup_partial = evaluate_cleanup_gate(
        {"visible_agents": [{"spawn_call_id": "old", "created_by": "wuyong-habit-full", "habit_managed": True}], "inventory_source": "visible_runtime_scan"}
    )
    partial_gate = evaluate_habit_gate("wuyong-habit-full", 4, evidence("wuyong-habit-full", 4), "satisfied", "resume", cleanup_result=cleanup_partial, codex_process_name=PROCESS_NAME)
    assert_true(cleanup_partial["spawn_allowed_after_cleanup"] is False, "partial cleanup must block respawn", problems)
    assert_true(partial_gate["continuation_allowed"] is False, "partial cleanup must block continuation", problems)
    assert_true("file writes" in partial_gate["blocked_actions"], "partial cleanup must block file writes", problems)
    assert_true("completed claim" in partial_gate["blocked_actions"], "partial cleanup must block completed claim", problems)
    cases.append("partial-cleanup-blocks-execution")

    cleanup_not_needed = evaluate_cleanup_gate({"visible_agents": [], "inventory_source": "visible_runtime_scan"})
    full_ok = evaluate_habit_gate("wuyong-habit-full", 4, evidence("wuyong-habit-full", 4), "satisfied", "resume", cleanup_result=cleanup_not_needed, codex_process_name=PROCESS_NAME)
    assert_true(cleanup_not_needed["agent_cleanup_status"] == "not_needed", "checked empty inventory should be not_needed", problems)
    assert_true(full_ok["activation_status"] == "satisfied", "valid cleanup plus four full agents should satisfy", problems)
    assert_true(full_ok["agent_floor"] == 4 and full_ok["baseline_target_agent_count"] == 4, "full floor/baseline must be 4", problems)
    assert_true(full_ok["mode_hard_ceiling"] is None and full_ok["no_static_agent_ceiling"] is True, "full must have no static mode cap", problems)
    assert_true(full_ok["transcript_overlay_policy"] == "disabled_no_override", "full runtime contract must use disabled_no_override transcript overlay policy", problems)
    assert_true("Transcript Overlay Status" in full_ok["required_status_sections"], "full runtime contract must require Transcript Overlay Status", problems)
    cases.append("cleanup-and-full-spawn-satisfy")

    full_extra = evaluate_habit_gate("wuyong-habit-full", 8, evidence("wuyong-habit-full", 8), "satisfied", "resume", cleanup_result=cleanup_not_needed, codex_process_name=PROCESS_NAME)
    assert_true(full_extra["activation_status"] == "satisfied", "full may spawn more than four agents; four is a floor", problems)
    cases.append("full-extra-agents-satisfy")

    lite_cleanup_not_needed = evaluate_cleanup_gate({"visible_agents": [], "inventory_source": "visible_runtime_scan"})
    lite_ok = evaluate_habit_gate("wuyong-habit-lite", 2, evidence("wuyong-habit-lite", 2), "satisfied", "preflight", cleanup_result=lite_cleanup_not_needed, codex_process_name=PROCESS_NAME)
    assert_true(lite_ok["activation_status"] == "satisfied", "valid cleanup plus two lite agents should satisfy", problems)
    assert_true(lite_ok["agent_floor"] == 2 and lite_ok["baseline_target_agent_count"] == 2, "lite floor/baseline must be 2", problems)
    assert_true(lite_ok["transcript_overlay_policy"] == "disabled_no_override", "lite runtime contract must use disabled_no_override transcript overlay policy", problems)
    cases.append("cleanup-and-lite-spawn-transcript-overlay-disabled")

    lite_extra = evaluate_habit_gate("wuyong-habit-lite", 4, evidence("wuyong-habit-lite", 4), "satisfied", "preflight", cleanup_result=lite_cleanup_not_needed, codex_process_name=PROCESS_NAME)
    assert_true(lite_extra["activation_status"] == "satisfied", "lite may spawn more than two agents; two is a floor", problems)
    cases.append("lite-extra-agents-satisfy")

    fake_agents = evaluate_habit_gate("wuyong-habit-full", 4, ["fake-agent"] * 4, "satisfied", "resume", cleanup_result=cleanup_not_needed, codex_process_name=PROCESS_NAME)
    assert_true(fake_agents["activation_status"] != "satisfied", "fake four-agent evidence must not satisfy", problems)
    assert_true(fake_agents["agent_evidence_structure_ok"] is False, "fake evidence structure status must be false", problems)
    cases.append("fake-agent-evidence-blocked")

    target_partial = evaluate_habit_gate(
        "wuyong-habit-full",
        4,
        evidence("wuyong-habit-full", 4),
        "satisfied",
        "resume",
        cleanup_result=cleanup_not_needed,
        codex_process_name=PROCESS_NAME,
        concurrency_inputs={
            "habit_mode": "wuyong-habit-full",
            "task_phase": "execution",
            "active_agent_count": 4,
            "runtime_spawn_capacity": 6,
            "ready_work_units": [
                ready_unit(index)
                for index in range(10)
            ],
        },
    )
    assert_true(target_partial["activation_status"] == "satisfied", "floor satisfaction must remain separate from target attainment", problems)
    assert_true(target_partial["target_attainment"] == "partial", "target partial must be independent field", problems)
    assert_true(
        target_partial["real_spawn_batch_start_status"] == "not_started",
        "target partial must expose pending real spawn batch separately from activation",
        problems,
    )
    assert_true(target_partial["continuation_allowed"] is False, "pending real spawn batch must block continuation", problems)
    cases.append("floor-satisfied-target-partial")

    result = {"status": "PASS" if not problems else "FAIL", "checked_cases": cases, "problems": problems}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
