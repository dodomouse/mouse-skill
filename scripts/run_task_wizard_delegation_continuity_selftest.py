#!/usr/bin/env python3
"""Selftest wizard-facing delegation continuity contracts."""

from __future__ import annotations

import json
from typing import Any

from habit_concurrency import plan_adaptive_concurrency
from habit_gate import evaluate_habit_gate


def expect(condition: bool, message: str, problems: list[str]) -> None:
    if not condition:
        problems.append(message)


def ready_unit(work_unit_id: str, resource_class: str = "readonly") -> dict[str, Any]:
    return {
        "work_unit_id": work_unit_id,
        "scope": f"scope/{work_unit_id}",
        "scope_key": f"scope:{work_unit_id}",
        "resource_class": resource_class,
        "state": "ready",
        "depends_on": [],
        "allowed_paths": ["."],
        "no_touch_paths": [],
        "risk_level": "low",
        "verification_hint": "selftest",
    }


def cleanup_ok(**extra: Any) -> dict[str, Any]:
    result: dict[str, Any] = {
        "agent_cleanup_status": "satisfied",
        "agent_inventory_status": "provided",
        "inventory_source": "visible_runtime_scan",
        "cleanup_blockers": [],
    }
    result.update(extra)
    return result


def evidence(work_unit_id: str, runtime_agent_id: str, *, links: list[str] | None = None) -> dict[str, Any]:
    return {
        "role": "Planning / Scope / Boundary",
        "runtime_agent_id": runtime_agent_id,
        "status": "completed",
        "one_line_result": "ok",
        "scope": f"scope/{work_unit_id}",
        "scope_key": f"scope:{work_unit_id}",
        "work_unit_id": work_unit_id,
        "evidence_links": ["artifact://ok"] if links is None else links,
    }


def check_workflow_intent_fields(problems: list[str]) -> None:
    plan = plan_adaptive_concurrency(
        {
            "requested_skill": "wuyong-habit-ultra",
            "activation_text": "use $wuyong-workflow-runtime with parallel verifier loop",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "workflow_route_requested": True,
            "active_agent_count": 0,
            "runtime_spawn_capacity": 8,
            "ready_work_units": [ready_unit("facts"), ready_unit("diagram"), ready_unit("verifier", "verification")],
        }
    )
    expect(plan.get("explicit_delegation_intent") is True, "explicit ultra/workflow must set explicit_delegation_intent", problems)
    expect(plan.get("explicit_workflow_intent") is True, "explicit workflow must set explicit_workflow_intent", problems)
    expect(plan.get("workflow_route_requested") is True, "workflow_route_requested must be propagated", problems)
    expect(plan.get("spawn_decision") in {"spawn", "host-mediated-workflow"}, "workflow with host available and ready units must delegate", problems)
    expect(plan.get("next_wave_work_units"), "workflow delegation must expose next_wave_work_units", problems)


def check_evidence_rejections(problems: list[str]) -> None:
    role_only = [{"role": "Planner"}, {"role": "Verifier"}]
    role_only_result = evaluate_habit_gate("wuyong-habit-full", 2, role_only, "satisfied", "execution", cleanup_result=cleanup_ok())
    expect(role_only_result.get("activation_status") != "satisfied", "role-only checklist must be rejected", problems)
    expect(role_only_result.get("evidence_status") == "blocked", "role-only checklist must block evidence_status", problems)

    duplicate_runtime = [evidence("wu-a", "agent-1"), evidence("wu-b", "agent-1")]
    duplicate_runtime_result = evaluate_habit_gate("wuyong-habit-full", 2, duplicate_runtime, "satisfied", "execution", cleanup_result=cleanup_ok())
    expect(duplicate_runtime_result.get("duplicate_runtime_ids") == ["agent-1"], "duplicate runtime id must be reported", problems)
    expect(duplicate_runtime_result.get("activation_status") != "satisfied", "duplicate runtime id must block", problems)

    serial_reuse = [evidence("wu-reuse-a", "agent-reuse"), evidence("wu-reuse-b", "agent-reuse")]
    serial_reuse[0]["assignment_id"] = "assignment-a"
    serial_reuse[1]["assignment_id"] = "assignment-b"
    serial_reuse_result = evaluate_habit_gate("wuyong-habit-full", 2, serial_reuse, "satisfied", "execution", cleanup_result=cleanup_ok())
    expect(serial_reuse_result.get("duplicate_runtime_ids") == [], "serial thread reuse with unique assignments must not look duplicated", problems)
    expect("runtime ids must be unique" not in " ".join(serial_reuse_result.get("agent_evidence_problems", [])), "unique assignment identities must permit serial thread reuse", problems)

    serial_reuse[0]["role"] = "Planning / Scope / Boundary"
    serial_reuse[1]["role"] = "Implementation / Tests / Evidence"
    spawn_results = [
        {
            "assignment_id": item["assignment_id"],
            "runtime_agent_id": item["runtime_agent_id"],
            "work_unit_id": item["work_unit_id"],
            "status": "completed",
            "provenance_source": "wuyong-runtime-foundation.spawn-driver",
        }
        for item in serial_reuse
    ]

    def verify_serial_reuse(claim: dict[str, Any]) -> dict[str, Any]:
        return {
            "status": "verified",
            "verifier_source": "codex_host_runtime",
            "matched_runtime_ids": claim.get("expected_runtime_ids", []),
            "matched_runtime_work_units": claim.get("expected_runtime_work_units", []),
        }

    serial_reuse_provenance = evaluate_habit_gate(
        "wuyong-habit-full",
        2,
        serial_reuse,
        "satisfied",
        "execution",
        cleanup_result=cleanup_ok(),
        task_agent_ceiling=2,
        provenance_verifier=verify_serial_reuse,
        concurrency_inputs={
            "habit_mode": "wuyong-habit-full",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "active_agent_count": 2,
            "runtime_spawn_capacity": 2,
            "ready_work_units": [ready_unit("wu-reuse-a"), ready_unit("wu-reuse-b")],
            "spawn_driver_results": spawn_results,
            "runtime_inventory": {
                "status": "observed",
                "source": "host_runtime_inventory",
                "agent_ids": ["agent-reuse"],
            },
        },
    )
    expect(serial_reuse_provenance.get("activation_status") == "satisfied", f"serial runtime reuse must satisfy the full provenance chain: {serial_reuse_provenance}", problems)
    expect(serial_reuse_provenance.get("agent_evidence_provenance_ok") is True, f"assignment to runtime to work-unit provenance must verify: {serial_reuse_provenance}", problems)
    expect(serial_reuse_provenance.get("duplicate_runtime_ids") == [], f"unique assignments must remain distinct delegation evidence: {serial_reuse_provenance}", problems)
    tampered_spawn_results = [dict(item) for item in spawn_results]
    tampered_spawn_results[1]["runtime_agent_id"] = "agent-tampered"
    tampered_provenance = evaluate_habit_gate(
        "wuyong-habit-full",
        2,
        serial_reuse,
        "satisfied",
        "execution",
        cleanup_result=cleanup_ok(),
        task_agent_ceiling=2,
        provenance_verifier=verify_serial_reuse,
        concurrency_inputs={
            "habit_mode": "wuyong-habit-full",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "active_agent_count": 2,
            "runtime_spawn_capacity": 2,
            "ready_work_units": [ready_unit("wu-reuse-a"), ready_unit("wu-reuse-b")],
            "spawn_driver_results": tampered_spawn_results,
            "runtime_inventory": {
                "status": "observed",
                "source": "host_runtime_inventory",
                "agent_ids": ["agent-reuse"],
            },
        },
    )
    expect(tampered_provenance.get("agent_evidence_provenance_ok") is False, f"assignment identity must not hide a mismatched runtime thread: {tampered_provenance}", problems)
    expect(
        "assignment-b" in tampered_provenance.get("provenance_runtime_thread_mismatch_ids", []),
        f"runtime thread mismatch must identify the affected assignment: {tampered_provenance}",
        problems,
    )


    duplicate_assignment = [evidence("wu-assignment-a", "agent-1"), evidence("wu-assignment-b", "agent-2")]
    duplicate_assignment[0]["assignment_id"] = duplicate_assignment[1]["assignment_id"] = "assignment-duplicate"
    duplicate_assignment_result = evaluate_habit_gate("wuyong-habit-full", 2, duplicate_assignment, "satisfied", "execution", cleanup_result=cleanup_ok())
    expect(duplicate_assignment_result.get("duplicate_runtime_ids") == ["assignment-duplicate"], "duplicate assignment identity must block", problems)

    duplicate_work = [evidence("wu-a", "agent-1"), evidence("wu-a", "agent-2")]
    duplicate_work_result = evaluate_habit_gate("wuyong-habit-full", 2, duplicate_work, "satisfied", "execution", cleanup_result=cleanup_ok())
    expect(duplicate_work_result.get("duplicate_work_unit_ids") == ["wu-a"], "duplicate work_unit_id must be reported", problems)
    expect(duplicate_work_result.get("activation_status") != "satisfied", "duplicate work_unit_id must block", problems)

    duplicate_scope = [evidence("wu-a", "agent-1"), evidence("wu-b", "agent-2")]
    duplicate_scope[1]["scope"] = duplicate_scope[0]["scope"]
    duplicate_scope[1]["scope_key"] = duplicate_scope[0]["scope_key"]
    duplicate_scope_result = evaluate_habit_gate("wuyong-habit-full", 2, duplicate_scope, "satisfied", "execution", cleanup_result=cleanup_ok())
    expect(duplicate_scope_result.get("duplicate_scope_keys") == ["scope:wu-a"], "duplicate scope_key must be reported", problems)
    expect(duplicate_scope_result.get("activation_status") != "satisfied", "duplicate scope_key must block", problems)

    empty_evidence = [evidence("wu-a", "agent-1", links=[]), evidence("wu-b", "agent-2", links=[])]
    empty_evidence_result = evaluate_habit_gate("wuyong-habit-full", 2, empty_evidence, "satisfied", "execution", cleanup_result=cleanup_ok())
    expect(empty_evidence_result.get("activation_status") != "satisfied", "empty evidence_links must block", problems)
    expect("missing evidence_links" in " ".join(empty_evidence_result.get("agent_evidence_problems", [])), "empty evidence problem must be explicit", problems)

    missing_runtime = [evidence("wu-a", "agent-1"), evidence("wu-b", "agent-2")]
    missing_runtime[1].pop("runtime_agent_id")
    missing_runtime_result = evaluate_habit_gate("wuyong-habit-full", 2, missing_runtime, "satisfied", "execution", cleanup_result=cleanup_ok())
    expect(missing_runtime_result.get("activation_status") != "satisfied", "missing runtime_agent_id/spawn_call_id must block", problems)
    expect("runtime_agent_id or spawn_call_id" in " ".join(missing_runtime_result.get("agent_evidence_problems", [])), "missing runtime id problem must be explicit", problems)

    closed = [evidence("wu-a", "closed-agent"), evidence("wu-b", "active-agent")]
    closed[0]["assignment_id"] = "assignment-closed"
    closed[1]["assignment_id"] = "assignment-active"
    closed_result = evaluate_habit_gate(
        "wuyong-habit-full",
        2,
        closed,
        "satisfied",
        "execution",
        cleanup_result=cleanup_ok(closed_agent_ids=["closed-agent"], closed_agent_count=1),
    )
    expect(closed_result.get("activation_status") != "satisfied", "closed worker evidence must not masquerade as active", problems)
    expect(closed_result.get("closed_worker_evidence_runtime_ids") == ["closed-agent"], "closed worker evidence must be reported", problems)


def main() -> int:
    problems: list[str] = []
    check_workflow_intent_fields(problems)
    check_evidence_rejections(problems)
    status = "PASS" if not problems else "FAIL"
    print(json.dumps({"status": status, "problems": problems}, ensure_ascii=False, indent=2))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
