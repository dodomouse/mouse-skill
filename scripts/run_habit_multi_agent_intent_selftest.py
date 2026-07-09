#!/usr/bin/env python3
"""Selftest explicit multi-agent intent detection for habit planner."""

from __future__ import annotations

import json
from typing import Any

from habit_concurrency import plan_adaptive_concurrency


def expect(condition: bool, message: str, problems: list[str]) -> None:
    if not condition:
        problems.append(message)


def unit(work_unit_id: str) -> dict[str, Any]:
    return {
        "work_unit_id": work_unit_id,
        "scope": work_unit_id,
        "scope_key": work_unit_id,
        "resource_class": "readonly",
        "state": "ready",
        "depends_on": [],
        "allowed_paths": ["."],
        "no_touch_paths": [".git"],
        "risk_level": "low",
        "verification_hint": "selftest",
    }


def check_text_intent(problems: list[str]) -> None:
    plan = plan_adaptive_concurrency(
        {
            "requested_skill": "wuyong-habit",
            "requested_profile": "full",
            "activation_text": "请启用多 agents，尽可能并发，agent 完成后继续启动新的 agent",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "runtime_spawn_capacity": 4,
            "ready_work_units": [unit("wu-a"), unit("wu-b"), unit("wu-c"), unit("wu-d")],
        }
    )
    refill = plan.get("continuous_refill", {})
    expect(plan.get("explicit_delegation_intent") is True, "Chinese multi-agent text must set explicit delegation intent", problems)
    expect(refill.get("enabled") is True, "Chinese multi-agent text must enable continuous refill", problems)
    expect(plan.get("spawn_decision") == "spawn", "available host + multi-agent text must spawn", problems)


def check_explicit_skill_calls(problems: list[str]) -> None:
    plan = plan_adaptive_concurrency(
        {
            "requested_skill": "wuyong-habit-lite",
            "explicit_skill_calls": ["wuyong-task-wizard", "wuyong-habit-lite"],
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "runtime_spawn_capacity": 2,
            "ready_work_units": [unit("lite-a"), unit("lite-b")],
        }
    )
    expect(plan.get("habit_profile") == "lite", "explicit lite call must normalize to lite", problems)
    expect(plan.get("explicit_delegation_intent") is True, "explicit lite call must be a delegation planning signal", problems)
    expect(plan.get("continuous_refill", {}).get("enabled") is True, "explicit lite call must enable refill planning", problems)


def check_workflow_intent(problems: list[str]) -> None:
    plan = plan_adaptive_concurrency(
        {
            "requested_skill": "wuyong-habit-ultra",
            "explicit_skill_calls": ["wuyong-task-wizard", "wuyong-habit-full", "wuyong-workflow-runtime"],
            "workflow_route_requested": True,
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "runtime_spawn_capacity": 8,
            "ready_work_units": [unit(f"wf-{index}") for index in range(1, 7)],
        }
    )
    expect(plan.get("explicit_workflow_intent") is True, "workflow skill call must set explicit workflow intent", problems)
    expect(plan.get("workflow_route_requested") is True, "workflow route request must propagate", problems)
    expect(plan.get("continuous_refill", {}).get("trigger") == "workflow_runtime", "workflow intent must mark workflow_runtime trigger", problems)
    expect(plan.get("continuous_refill", {}).get("maintain_until_exhausted") is True, "workflow intent must maintain until exhausted", problems)


def main() -> int:
    problems: list[str] = []
    check_text_intent(problems)
    check_explicit_skill_calls(problems)
    check_workflow_intent(problems)
    status = "PASS" if not problems else "FAIL"
    print(json.dumps({"status": status, "problems": problems}, ensure_ascii=False, indent=2))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
