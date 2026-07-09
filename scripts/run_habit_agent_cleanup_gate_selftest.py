#!/usr/bin/env python3
"""Selftest for habit_agent_cleanup_gate."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from habit_agent_cleanup_gate import evaluate_cleanup_gate


SCRIPT = Path(__file__).resolve().parent / "habit_agent_cleanup_gate.py"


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
    assert_true(completed.returncode == 0, f"cleanup gate CLI failed: {completed.stderr}")
    return json.loads(completed.stdout)


def run_selftest() -> dict:
    cases: list[str] = []

    missing_inventory = evaluate_cleanup_gate({})
    assert_true(missing_inventory["agent_cleanup_status"] == "blocked", "missing inventory should block cleanup")
    assert_true(missing_inventory["agent_inventory_status"] == "missing", "missing inventory status should be explicit")
    assert_true("agent inventory required before cleanup can be not_needed" in missing_inventory["cleanup_blockers"], "missing inventory blocker missing")
    cases.append("missing-inventory-blocked")

    null_inventory = evaluate_cleanup_gate({"visible_agents": None, "inventory_source": "visible_runtime_scan"})
    assert_true(null_inventory["agent_cleanup_status"] == "blocked", "null visible_agents should block cleanup")
    assert_true("visible_agents must be a list from a checked inventory" in null_inventory["cleanup_blockers"], "null inventory blocker missing")
    cases.append("null-inventory-blocked")

    empty_stale_without_source = evaluate_cleanup_gate({"stale_managed_agent_ids": []})
    assert_true(empty_stale_without_source["agent_cleanup_status"] == "blocked", "empty stale ids without source should block")
    cases.append("empty-stale-without-source-blocked")

    not_needed = evaluate_cleanup_gate({"visible_agents": [], "inventory_source": "visible_runtime_scan"})
    assert_true(not_needed["agent_cleanup_status"] == "not_needed", "empty scope should be not_needed")
    assert_true(not_needed["agent_inventory_status"] == "provided", "not_needed requires checked inventory")
    assert_true(not_needed["inventory_source"] == "visible_runtime_scan", "not_needed requires visible runtime scan")
    assert_true(not_needed["not_needed_requires_checked_inventory"] is True, "not_needed inventory guard missing")
    assert_true(not_needed["real_process_action_performed"] is False, "gate must not close processes")
    cases.append("not-needed")

    satisfied = evaluate_cleanup_gate(
        {
            "visible_agents": [
                {"id": "a1", "created_by": "wuyong-habit-full", "habit_managed": True},
                {"id": "a2", "created_by": "wuyong-habit-full", "habit_managed": True},
            ],
            "closed_agent_ids": ["a1", "a2"],
            "inventory_source": "visible_runtime_scan",
        }
    )
    assert_true(satisfied["agent_cleanup_status"] == "satisfied", "all managed agents closed should satisfy")
    assert_true(satisfied["spawn_allowed_after_cleanup"] is True, "satisfied cleanup should allow respawn")
    cases.append("satisfied")

    before_slice = evaluate_cleanup_gate(
        {
            "cleanup_phase": "before_slice",
            "visible_agents": [
                {"id": "slice-old-1", "created_by": "wuyong-habit-lite", "habit_managed": True},
                {"id": "slice-old-2", "created_by": "wuyong-habit-lite", "habit_managed": True},
            ],
            "closed_agent_ids": ["slice-old-1", "slice-old-2"],
            "inventory_source": "visible_runtime_scan",
        }
    )
    assert_true(before_slice["agent_cleanup_status"] == "satisfied", "before_slice cleanup must satisfy after closing prior agents")
    assert_true(before_slice["slice_start_cleanup_required"] is True, "before_slice must mark slice-start cleanup required")
    assert_true(before_slice["cleanup_previous_slice_agents_before_spawn"] is True, "before_slice must clean previous slice agents before spawn")
    assert_true(before_slice["fresh_agent_cohort_required_after_cleanup"] is True, "before_slice must require a fresh agent cohort")
    assert_true(before_slice["spawn_max_parallel_after_cleanup_required"] is True, "before_slice must require max parallel spawn after cleanup")
    cases.append("before-slice-cleanup-then-fresh-cohort")

    partial = evaluate_cleanup_gate(
        {
            "visible_agents": [
                {"id": "a1", "created_by": "wuyong-habit-full", "habit_managed": True},
                {"id": "a2", "created_by": "wuyong-habit-full", "habit_managed": True},
            ],
            "closed_agent_ids": ["a1"],
            "inventory_source": "visible_runtime_scan",
        }
    )
    assert_true(partial["agent_cleanup_status"] == "partial", "remaining managed agent should be partial")
    assert_true("claim completed" in partial["blocked_actions"], "partial cleanup must block completed claim")
    assert_true("shell execution" in partial["blocked_actions"], "partial cleanup must block shell execution")
    assert_true("test execution" in partial["blocked_actions"], "partial cleanup must block test execution")
    assert_true("claim PASS" in partial["blocked_actions"], "partial cleanup must block PASS claim")
    cases.append("partial")

    end_missing_current_inventory = evaluate_cleanup_gate(
        {
            "cleanup_phase": "end_of_task",
            "visible_agents": [],
            "inventory_source": "visible_runtime_scan",
        }
    )
    assert_true(end_missing_current_inventory["agent_cleanup_status"] == "blocked", "end-of-task cleanup must require current run inventory")
    assert_true(
        "end_of_task cleanup requires current_run_agent_ids inventory" in end_missing_current_inventory["cleanup_blockers"],
        "end-of-task current run inventory blocker missing",
    )
    assert_true(end_missing_current_inventory["completion_allowed"] is False, "missing end-of-task cleanup must block completion")
    cases.append("end-of-task-current-run-inventory-required")

    end_unclosed_current = evaluate_cleanup_gate(
        {
            "cleanup_phase": "end_of_task",
            "visible_agents": [],
            "current_run_agent_ids": ["run-agent-1"],
            "inventory_source": "visible_runtime_scan",
        }
    )
    assert_true(end_unclosed_current["agent_cleanup_status"] == "partial", "unclosed current-run agent must be partial")
    assert_true(end_unclosed_current["remaining_current_run_agent_ids"] == ["run-agent-1"], "remaining current-run id missing")
    assert_true(end_unclosed_current["completion_allowed"] is False, "unclosed current-run agent must block completion")
    cases.append("end-of-task-unclosed-current-run-agent-blocked")

    end_closed_current = evaluate_cleanup_gate(
        {
            "cleanup_phase": "end_of_task",
            "visible_agents": [],
            "current_run_agent_ids": ["run-agent-1"],
            "closed_agent_ids": ["run-agent-1"],
            "inventory_source": "visible_runtime_scan",
        }
    )
    assert_true(end_closed_current["agent_cleanup_status"] == "not_needed", "closed current-run agent with empty visible inventory should not require more cleanup")
    assert_true(end_closed_current["completion_allowed"] is True, "closed current-run agent should allow completion")
    cases.append("end-of-task-closed-current-run-agent")

    unobserved_close = evaluate_cleanup_gate(
        {
            "visible_agents": [],
            "closed_agent_ids": ["not-in-inventory"],
            "inventory_source": "visible_runtime_scan",
        }
    )
    assert_true(unobserved_close["agent_cleanup_status"] == "blocked", "unobserved closed ids must block")
    assert_true(unobserved_close["unobserved_closed_agent_ids"] == ["not-in-inventory"], "unobserved closed id missing")
    assert_true(
        "closed_agent_ids must come from visible or owned inventory" in unobserved_close["cleanup_blockers"],
        "unobserved closed id blocker missing",
    )
    cases.append("unobserved-closed-id-blocked")

    blocked = evaluate_cleanup_gate(
        {
            "visible_agents": [{"id": "a1", "created_by": "wuyong-habit-lite", "habit_managed": True}],
            "close_api_available": False,
            "inventory_source": "visible_runtime_scan",
        }
    )
    assert_true(blocked["agent_cleanup_status"] == "blocked", "missing close capability should block")
    assert_true(blocked["continuation_allowed"] is False, "blocked cleanup must block continuation")
    cases.append("blocked")

    exclusions = evaluate_cleanup_gate(
        {
            "visible_agents": [
                {"id": "supervisor-worker", "resource_type": "supervisor-worker-cohort", "habit_managed": True},
                {"id": "manual-window", "resource_type": "independent-codex-window", "habit_managed": True},
                {"id": "external", "resource_type": "external-worker", "habit_managed": True},
                {"id": "unknown-owner"},
                {"id": "owned", "created_by": "wuyong-habit-full", "habit_managed": True},
            ],
            "closed_agent_ids": ["owned"],
            "inventory_source": "visible_runtime_scan",
        }
    )
    assert_true(exclusions["agent_cleanup_status"] == "satisfied", "owned agent closed should satisfy")
    assert_true(set(exclusions["excluded_agent_ids"]) == {"supervisor-worker", "manual-window", "external", "unknown-owner"}, "protected agents must be excluded")
    assert_true("Supervisor Worker Cohort" in exclusions["must_not_close_categories"], "Supervisor Worker Cohort guard missing")
    cases.append("scope-exclusions")

    for case_name, agent in {
        "protected-close-supervisor-worker": {"id": "supervisor-worker", "resource_type": "supervisor-worker-cohort", "habit_managed": True},
        "protected-close-independent-window": {"id": "manual-window", "resource_type": "independent-codex-window", "habit_managed": True},
        "protected-close-unknown-owner": {"id": "unknown-owner"},
    }.items():
        protected_attempt = evaluate_cleanup_gate(
            {
                "visible_agents": [agent],
                "closed_agent_ids": [agent["id"]],
                "inventory_source": "visible_runtime_scan",
            }
        )
        assert_true(protected_attempt["agent_cleanup_status"] == "blocked", f"{case_name} should block")
        assert_true(protected_attempt["protected_close_attempts"] == [agent["id"]], f"{case_name} protected attempt missing")
        assert_true(
            "attempted to close protected agent" in protected_attempt["cleanup_blockers"],
            f"{case_name} blocker missing",
        )
        cases.append(case_name)

    spawn_call_id_agent = evaluate_cleanup_gate(
        {
            "visible_agents": [{"spawn_call_id": "s1", "created_by": "wuyong-habit-full", "habit_managed": True}],
            "inventory_source": "visible_runtime_scan",
        }
    )
    assert_true(spawn_call_id_agent["stale_managed_agent_ids"] == ["s1"], "spawn_call_id must be recognized as managed agent id")
    assert_true(spawn_call_id_agent["agent_cleanup_status"] == "partial", "unclosed spawn_call_id agent should be partial")
    cases.append("spawn-call-id-detected")

    task_record_owned = evaluate_cleanup_gate(
        {
            "visible_agents": [{"id": "task-record-agent"}],
            "task_record_agent_evidence_ids": ["task-record-agent"],
            "inventory_source": "visible_runtime_scan",
        }
    )
    assert_true(task_record_owned["stale_managed_agent_ids"] == ["task-record-agent"], "task record evidence id should mark habit-managed")
    assert_true(task_record_owned["agent_cleanup_status"] == "partial", "unclosed task record agent should be partial")
    cases.append("task-record-evidence-agent-managed")

    resume_card_owned = evaluate_cleanup_gate(
        {
            "visible_agents": [{"id": "resume-card-agent"}],
            "resume_card_agent_evidence_ids": ["resume-card-agent"],
            "closed_agent_ids": ["resume-card-agent"],
            "inventory_source": "visible_runtime_scan",
        }
    )
    assert_true(resume_card_owned["agent_cleanup_status"] == "satisfied", "closed resume-card evidence agent should satisfy")
    cases.append("resume-card-evidence-agent-managed")

    task_id_owned = evaluate_cleanup_gate(
        {
            "visible_agents": [{"id": "same-task-agent", "task_id": "task-1"}],
            "current_task_id": "task-1",
            "inventory_source": "visible_runtime_scan",
        }
    )
    assert_true(task_id_owned["stale_managed_agent_ids"] == ["same-task-agent"], "current_task_id should mark habit-managed")
    cases.append("current-task-id-agent-managed")

    reattach_required = evaluate_cleanup_gate(
        {
            "visible_agents": [{"id": "same-task-live", "created_by": "wuyong-habit-lite", "habit_managed": True}],
            "inventory_source": "visible_runtime_scan",
            "subagent_reattach_result": {
                "reattach_gate_status": "required",
                "same_task_live_agent_ids": ["same-task-live"],
                "cleanup_allowed": False,
            },
        }
    )
    assert_true(reattach_required["agent_cleanup_status"] == "blocked", "reattach-required result must block cleanup")
    assert_true(reattach_required["reattach_required_before_cleanup"] is True, "reattach-required flag missing")
    assert_true("reattach required before cleanup" in reattach_required["cleanup_blockers"], "reattach blocker missing")
    assert_true(reattach_required["spawn_allowed_after_cleanup"] is False, "reattach-required cleanup must block respawn")
    assert_true("claim completed" in reattach_required["blocked_actions"], "reattach-required cleanup must block completion claim")
    cases.append("reattach-required-blocks-cleanup")

    reattach_not_required = evaluate_cleanup_gate(
        {
            "visible_agents": [{"id": "old-agent", "created_by": "wuyong-habit-lite", "habit_managed": True}],
            "closed_agent_ids": ["old-agent"],
            "inventory_source": "visible_runtime_scan",
            "subagent_reattach_result": {"reattach_gate_status": "not_required"},
        }
    )
    assert_true(reattach_not_required["agent_cleanup_status"] == "satisfied", "not-required reattach result should allow cleanup decision")
    assert_true(reattach_not_required["reattach_required_before_cleanup"] is False, "not-required reattach should not block cleanup")
    cases.append("reattach-not-required-allows-cleanup")
    aggregate_blocked = evaluate_cleanup_gate({"stale_managed_agent_ids": ["a1"], "remaining_agent_count": "unknown", "inventory_source": "task_record_agent_evidence"})
    assert_true(aggregate_blocked["agent_cleanup_status"] == "blocked", "unknown remaining count should block")
    cases.append("unknown-remaining-blocked")

    cli_result = run_cli({"stale_managed_agent_ids": ["a1"], "closed_agent_count": 1, "remaining_agent_count": 0, "inventory_source": "task_record_agent_evidence"})
    assert_true(cli_result["agent_cleanup_status"] == "satisfied", "CLI stable JSON result mismatch")
    cases.append("stable-json-cli")

    invalid = subprocess.run(
        [sys.executable, str(SCRIPT), "--format", "json"],
        input="{bad-json",
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    assert_true(invalid.returncode != 0, "invalid JSON should return non-zero")
    cases.append("invalid-json")

    return {"status": "PASS", "checked_cases": cases, "problems": []}


def main() -> int:
    result = run_selftest()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
