#!/usr/bin/env python3
"""Selftest for habit_subagent_reattach_gate."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from habit_subagent_reattach_gate import evaluate_habit_subagent_reattach_gate


SCRIPT = Path(__file__).resolve().parent / "habit_subagent_reattach_gate.py"


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def run_cli(payload: dict) -> dict:
    completed = subprocess.run(
        [sys.executable, str(SCRIPT), "--format", "json"],
        input=json.dumps(payload),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    assert_true(completed.returncode == 0, f"reattach gate CLI failed: {completed.stderr}")
    return json.loads(completed.stdout)


def agent(agent_id: str, **kwargs: object) -> dict:
    data = {
        "id": agent_id,
        "runtime_agent_id": agent_id,
        "created_by": "wuyong-habit-lite",
        "habit_managed": True,
    }
    data.update(kwargs)
    return data


def run_selftest() -> dict:
    cases: list[str] = []

    live_same_task = evaluate_habit_subagent_reattach_gate(
        {
            "current_task_id": "task-1",
            "parent_process_status": "stale",
            "visible_agents": [
                agent(
                    "agent-1",
                    task_id="task-1",
                    status="running",
                    last_seen_status="live",
                )
            ],
            "inventory_source": "visible_runtime_scan",
        }
    )
    assert_true(live_same_task["reattach_gate_status"] == "required", "live same-task agent requires reattach")
    assert_true(live_same_task["same_task_live_agent_ids"] == ["agent-1"], "live same-task agent should be tracked")
    assert_true(live_same_task["cleanup_allowed_agent_ids"] == [], "live same-task agent must not be cleanup-allowed")
    assert_true(live_same_task["cleanup_allowed"] is False, "live same-task agent must block cleanup")
    assert_true(live_same_task["reattach_required_before_cleanup"] is True, "reattach must precede cleanup")
    assert_true(
        live_same_task["agents"][0]["reattach_decision"] == "keep_assigned_and_wait",
        "live same-task agent should be kept and waited on",
    )
    for blocked in (
        "cleanup live same-task habit sub-agent",
        "respawn duplicate habit sub-agent",
        "claim completed",
        "claim PASS",
        "overwrite sub-agent result",
    ):
        assert_true(blocked in live_same_task["blocked_actions_before_reattach"], f"missing blocker: {blocked}")
    cases.append("live-same-task-kept-for-reattach")

    result_ready = evaluate_habit_subagent_reattach_gate(
        {
            "current_task_id": "task-1",
            "parent_process_status": "stale",
            "visible_agents": [
                agent(
                    "agent-2",
                    task_id="task-1",
                    status="running",
                    result_ready=True,
                    result_json_path="codex_artifact/task-1/agent-2/result.json",
                    result_path_exists=True,
                )
            ],
            "inventory_source": "visible_runtime_scan",
        }
    )
    assert_true(result_ready["reattach_gate_status"] == "required", "ready result requires ingest before cleanup")
    assert_true(result_ready["result_ingest_agent_ids"] == ["agent-2"], "ready result agent should be ingested")
    assert_true(result_ready["cleanup_allowed_agent_ids"] == [], "ready result must not be cleanup-allowed first")
    assert_true(
        result_ready["agents"][0]["reattach_decision"] == "ingest_result_now",
        "ready result should be ingested immediately",
    )
    cases.append("result-ready-ingested-before-cleanup")

    waiting_then_result_first = evaluate_habit_subagent_reattach_gate(
        {
            "current_task_id": "task-1",
            "parent_process_status": "stale",
            "visible_agents": [
                agent(
                    "agent-wait-result",
                    task_id="task-1",
                    status="running",
                    last_seen_status="live",
                )
            ],
            "inventory_source": "visible_runtime_scan",
        }
    )
    waiting_then_result_second = evaluate_habit_subagent_reattach_gate(
        {
            "current_task_id": "task-1",
            "parent_process_status": "stale",
            "visible_agents": [
                agent(
                    "agent-wait-result",
                    task_id="task-1",
                    status="running",
                    last_seen_status="live",
                    result_ready=True,
                    result_json_path="codex_artifact/task-1/agent-wait-result/result.json",
                    result_path_exists=True,
                )
            ],
            "inventory_source": "visible_runtime_scan",
        }
    )
    assert_true(
        waiting_then_result_first["agents"][0]["reattach_decision"] == "keep_assigned_and_wait",
        "first resume should wait for live same-task agent",
    )
    assert_true(
        waiting_then_result_second["agents"][0]["reattach_decision"] == "ingest_result_now",
        "later resume should ingest newly available same-task result",
    )
    assert_true(waiting_then_result_second["cleanup_allowed_agent_ids"] == [], "new result must still precede cleanup")
    cases.append("wait-first-then-ingest-result")

    stale_same_task = evaluate_habit_subagent_reattach_gate(
        {
            "current_task_id": "task-1",
            "parent_process_status": "stale",
            "visible_agents": [
                agent(
                    "agent-3",
                    task_id="task-1",
                    status="stale",
                    pid_alive=True,
                )
            ],
            "inventory_source": "visible_runtime_scan",
        }
    )
    assert_true(stale_same_task["reattach_gate_status"] == "required", "pid-live stale same-task agent requires reheartbeat")
    assert_true(stale_same_task["reheartbeat_agent_ids"] == ["agent-3"], "pid-live same-task agent should ask reheartbeat")
    assert_true(
        stale_same_task["agents"][0]["reattach_decision"] == "ask_agent_to_reheartbeat",
        "pid-live stale same-task agent should not be closed",
    )
    cases.append("same-task-pid-live-asks-reheartbeat")

    unknown_same_task = evaluate_habit_subagent_reattach_gate(
        {
            "current_task_id": "task-1",
            "parent_process_status": "stale",
            "visible_agents": [
                agent(
                    "agent-4",
                    task_id="task-1",
                    status="stale",
                )
            ],
            "inventory_source": "visible_runtime_scan",
        }
    )
    assert_true(unknown_same_task["reattach_gate_status"] == "blocked", "unknown same-task agent should block continuation")
    assert_true(unknown_same_task["manual_attach_agent_ids"] == ["agent-4"], "unknown same-task agent requires manual attach")
    assert_true(unknown_same_task["continuation_allowed"] is False, "unknown same-task agent blocks continuation")
    assert_true(
        unknown_same_task["agents"][0]["reattach_decision"] == "manual_attach_required",
        "unknown same-task agent should require manual attach",
    )
    cases.append("unknown-same-task-manual-attach")

    abandoned_other_task = evaluate_habit_subagent_reattach_gate(
        {
            "current_task_id": "task-2",
            "parent_process_status": "stale",
            "task_continuation_status": "abandoned",
            "visible_agents": [
                agent(
                    "agent-5",
                    task_id="task-1",
                    status="running",
                    last_seen_status="live",
                )
            ],
            "inventory_source": "visible_runtime_scan",
        }
    )
    assert_true(abandoned_other_task["reattach_gate_status"] == "not_required", "abandoned other task does not need reattach")
    assert_true(abandoned_other_task["cleanup_allowed_agent_ids"] == ["agent-5"], "abandoned other-task agent can enter cleanup")
    assert_true(
        abandoned_other_task["agents"][0]["reattach_decision"] == "cleanup_after_abandonment",
        "abandoned other-task agent should be cleanup candidate",
    )
    cases.append("abandoned-other-task-cleanup-candidate")

    other_task_without_abandonment = evaluate_habit_subagent_reattach_gate(
        {
            "current_task_id": "task-2",
            "parent_process_status": "stale",
            "visible_agents": [
                agent(
                    "agent-6",
                    task_id="task-1",
                    status="running",
                    last_seen_status="live",
                )
            ],
            "inventory_source": "visible_runtime_scan",
        }
    )
    assert_true(other_task_without_abandonment["reattach_gate_status"] == "needs_user_decision", "other task live agent needs user decision")
    assert_true(other_task_without_abandonment["manual_decision_agent_ids"] == ["agent-6"], "other task live agent should need decision")
    assert_true(other_task_without_abandonment["cleanup_allowed_agent_ids"] == [], "other task live agent must not be closed by default")
    cases.append("other-task-live-needs-user-decision")

    excluded = evaluate_habit_subagent_reattach_gate(
        {
            "current_task_id": "task-1",
            "parent_process_status": "stale",
            "visible_agents": [
                {
                    "id": "manual-window",
                    "task_id": "task-1",
                    "resource_type": "independent-codex-window",
                    "status": "running",
                }
            ],
            "inventory_source": "visible_runtime_scan",
        }
    )
    assert_true(excluded["reattach_gate_status"] == "not_required", "protected resource should not enter habit reattach")
    assert_true(excluded["excluded_agent_ids"] == ["manual-window"], "protected resource should be excluded")
    cases.append("protected-resource-excluded")

    missing_inventory = evaluate_habit_subagent_reattach_gate({})
    assert_true(missing_inventory["reattach_gate_status"] == "blocked", "missing inventory blocks reattach gate")
    assert_true("agent inventory required before reattach can be not_required" in missing_inventory["reattach_blockers"], "missing inventory blocker missing")
    cases.append("missing-inventory-blocked")

    cli = run_cli(
        {
            "current_task_id": "task-1",
            "parent_process_status": "stale",
            "visible_agents": [
                agent(
                    "agent-cli",
                    task_id="task-1",
                    status="running",
                    last_seen_status="live",
                )
            ],
            "inventory_source": "visible_runtime_scan",
        }
    )
    assert_true(cli["agents"][0]["reattach_decision"] == "keep_assigned_and_wait", "CLI result should match evaluator")
    cases.append("cli-json")

    return {"status": "PASS", "cases": cases, "case_count": len(cases)}


def main() -> int:
    result = run_selftest()
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
