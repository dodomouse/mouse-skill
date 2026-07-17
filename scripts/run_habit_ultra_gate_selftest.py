#!/usr/bin/env python3
"""Selftest ultra-specific habit gate requirements."""

from __future__ import annotations

import json
from typing import Any

from habit_gate import evaluate_habit_gate
from habit_concurrency import plan_adaptive_concurrency


def cleanup_ok() -> dict[str, object]:
    return {"agent_cleanup_status": "not_needed", "agent_inventory_status": "provided", "inventory_source": "visible_runtime_scan", "cleanup_blockers": []}


def evidence(count: int) -> list[dict[str, Any]]:
    roles = [
        "Ultra Orchestrator / Scope",
        "Boundary / Risk",
        "Integration / Synthesis",
        "Independent Verifier",
        "Semantic Shard Agent A",
        "Semantic Shard Agent B",
        "Semantic Shard Agent C",
        "Semantic Shard Agent D",
    ]
    return [
        {
            "role": roles[index % len(roles)],
            "assignment_id": f"ultra-assignment-{index}",
            "runtime_agent_id": f"ultra-{index}",
            "status": "completed",
            "one_line_result": "ok",
            "scope": f"scope-{index}",
            "scope_key": f"scope-{index}",
            "work_unit_id": f"work-{index}",
            "evidence_links": [f"artifact://ultra/{index}"],
        }
        for index in range(count)
    ]


def ready(index: int, *, path: str | None = None, risk_level: str = "low") -> dict:
    target = path or f"src/shard_{index}.py"
    return {
        "work_unit_id": f"wu-{index:02d}",
        "role": "semantic-shard-worker",
        "scope": target,
        "scope_key": target,
        "resource_class": "readonly",
        "state": "ready",
        "depends_on": [],
        "allowed_paths": [target],
        "no_touch_paths": [".git"],
        "risk_level": risk_level,
        "verification_hint": "return artifact-linked evidence",
    }


def check_ultra_target_matrix() -> None:
    cases = [
        ({"ready_work_units": [ready(i) for i in range(8)], "runtime_spawn_capacity": 8}, 8, []),
        ({"ready_work_units": [ready(i) for i in range(12)], "runtime_spawn_capacity": 8}, 8, []),
        ({"ready_work_units": [ready(i) for i in range(3)], "runtime_spawn_capacity": 8}, 3, ["materialized_ready_work_units"]),
        ({"ready_work_units": [ready(i) for i in range(8)], "runtime_spawn_capacity": 3}, 3, ["runtime_spawn_capacity"]),
        ({"ready_work_units": [ready(i, path="src/shared.py") for i in range(8)], "runtime_spawn_capacity": 8}, 1, ["conflict_free_runnable_width"]),
        ({"ready_work_units": [ready(i) for i in range(8)], "rate_limit_slots": 3}, 3, ["rate_limit_slots"]),
        ({"ready_work_units": [ready(i) for i in range(8)], "cpu_slots": 4}, 4, ["cpu_slots"]),
        ({"ready_work_units": [ready(i) for i in range(8)], "memory_slots": 5}, 5, ["memory_slots"]),
        ({"ready_work_units": [ready(i) for i in range(8)], "task_agent_ceiling": 6}, 6, ["task_agent_ceiling"]),
        ({"ready_work_units": [ready(i) for i in range(8)], "policy_allowed_parallel_width": 2}, 2, ["policy_allowed_parallel_width"]),
        ({"ready_work_units": [ready(i) for i in range(8)], "risk_allowed_parallel_width": 1}, 1, ["risk_allowed_parallel_width"]),
        ({"ready_work_units": [ready(i, risk_level="high") for i in range(8)]}, 1, ["risk_allowed_parallel_width"]),
        ({"ready_work_units": [ready(i, risk_level="high") for i in range(8)], "risk_allowed_parallel_width": 3}, 3, ["risk_allowed_parallel_width"]),
        ({"ready_work_units": [ready(i) for i in range(8)], "serial_critical_section_status": "active"}, 1, ["serial_critical_section_allowed_width"]),
        ({"ready_work_units": [ready(i) for i in range(8)], "verification_capacity": 2}, 2, ["verification_capacity"]),
    ]
    base = {
        "requested_skill": "wuyong-habit-ultra",
        "requested_profile": "ultra",
        "task_phase": "execution",
        "host_delegation_capability": "available",
        "continuous_refill": True,
    }
    twelve_unit_plan: dict | None = None
    for overrides, expected, limiting_fields in cases:
        plan = plan_adaptive_concurrency({**base, **overrides})
        assert plan["declared_target_agent_count"] == 8, plan
        assert plan["concurrent_pool_target"] == 8, plan
        assert plan["continuous_refill_target"] == 8, plan
        assert plan["effective_target_agent_count"] == expected, plan
        assert plan["spawn_batch_size"] == expected, plan
        assert plan["effective_target_agent_count"] <= plan["concurrent_pool_target"], plan
        if expected < 8:
            downshift = plan["downshift_record"]
            downshift_reasons = downshift.get("downshift_reasons") or downshift.get("reasons") or []
            reason_text = json.dumps(downshift_reasons, ensure_ascii=False, sort_keys=True)
            assert downshift["required"] is True, downshift
            assert downshift_reasons, downshift
            for field in limiting_fields:
                assert field in reason_text, (field, downshift_reasons)
        if len(overrides.get("ready_work_units", [])) == 12:
            twelve_unit_plan = plan

    assert twelve_unit_plan is not None
    first_wave = twelve_unit_plan["runnable_now"]
    later_refill_wave = twelve_unit_plan["remaining_ready_work_units"]
    first_ids = {unit["work_unit_id"] for unit in first_wave}
    later_ids = {unit["work_unit_id"] for unit in later_refill_wave}
    assert len(first_wave) == len(first_ids) == 8, twelve_unit_plan
    assert len(later_refill_wave) == len(later_ids) == 4, twelve_unit_plan
    assert first_ids.isdisjoint(later_ids), twelve_unit_plan
    assert len(first_ids | later_ids) == 12, twelve_unit_plan
    assert max(len(first_wave), len(later_refill_wave)) <= 8, twelve_unit_plan
    assert twelve_unit_plan["continuous_refill"]["remaining_ready_work_unit_count"] == 4, twelve_unit_plan
    assert twelve_unit_plan["continuous_refill"]["maintain_until_exhausted"] is True, twelve_unit_plan

    inflight_units = [ready(index) for index in range(4)] + [ready(index, path="src/inflight-shared.py") for index in range(4, 8)]
    inflight_ids = [unit["work_unit_id"] for unit in inflight_units[:4]]
    inflight_filtered = plan_adaptive_concurrency(
        {
            **base,
            "ready_work_units": inflight_units,
            "active_work_unit_ids": inflight_ids,
            "current_active_agent_count": 4,
            "runtime_spawn_capacity": 8,
        }
    )
    planned_ids = {
        work_unit_id
        for wave in inflight_filtered["serialization_waves"]
        for work_unit_id in wave["work_unit_ids"]
    }
    assert planned_ids.isdisjoint(inflight_ids), inflight_filtered
    assert inflight_filtered["effective_target_agent_count"] == 5, inflight_filtered
    assert inflight_filtered["spawn_batch_size"] == 1, inflight_filtered
    assert "conflict_free_runnable_width" in inflight_filtered["downshift_record"]["reasons"], inflight_filtered

    active_prerequisite = ready(0)
    dependent_units = [ready(index) for index in range(1, 9)]
    for unit in dependent_units:
        unit["depends_on"] = [active_prerequisite["work_unit_id"]]
    dependency_barrier = plan_adaptive_concurrency(
        {
            **base,
            "ready_work_units": [active_prerequisite, *dependent_units],
            "active_work_unit_ids": [active_prerequisite["work_unit_id"]],
            "current_active_agent_count": 1,
            "runtime_spawn_capacity": 8,
        }
    )
    assert dependency_barrier["effective_target_agent_count"] == 1, dependency_barrier
    assert dependency_barrier["spawn_batch_size"] == 0, dependency_barrier
    assert dependency_barrier["runnable_now"] == [], dependency_barrier
    blocked_dependency_ids = {
        item["work_unit_id"]
        for item in dependency_barrier["deferred_work_units"]
        if "active_or_inflight_dependency" in item.get("deferred_reason", "")
    }
    assert blocked_dependency_ids == {unit["work_unit_id"] for unit in dependent_units}, dependency_barrier
    assert dependency_barrier["continuous_refill"]["status"] == "blocked", dependency_barrier
    assert "ready_work_units_exhausted" not in dependency_barrier["continuous_refill"]["no_refill_reasons"], dependency_barrier

    active_shared_scope = ready(0, path="src/shared.py")
    conflicting_shared_scope = ready(1, path="src/shared.py")
    independent_units = [ready(index) for index in range(2, 9)]
    conflict_barrier = plan_adaptive_concurrency(
        {
            **base,
            "ready_work_units": [active_shared_scope, conflicting_shared_scope, *independent_units],
            "active_work_unit_ids": [active_shared_scope["work_unit_id"]],
            "current_active_agent_count": 1,
            "runtime_spawn_capacity": 8,
        }
    )
    runnable_conflict_ids = {item["work_unit_id"] for item in conflict_barrier["runnable_now"]}
    assert conflicting_shared_scope["work_unit_id"] not in runnable_conflict_ids, conflict_barrier
    assert runnable_conflict_ids.issubset({unit["work_unit_id"] for unit in independent_units}), conflict_barrier
    deferred_conflict_ids = {
        item["work_unit_id"]
        for item in conflict_barrier["deferred_work_units"]
        if "active_or_inflight_conflict" in item.get("deferred_reason", "")
    }
    assert deferred_conflict_ids == {conflicting_shared_scope["work_unit_id"]}, conflict_barrier
    assert conflict_barrier["continuous_refill"]["status"] in {"refill_ready", "refill_required"}, conflict_barrier
    assert "ready_work_units_exhausted" not in conflict_barrier["continuous_refill"]["no_refill_reasons"], conflict_barrier

def legitimate_downshift_evidence(count: int) -> list[dict[str, Any]]:
    roles = [
        "Ultra Orchestrator / Scope / Boundary / Risk / Integration / Synthesis / Independent Verifier / Semantic Shard Agent A",
        "Integration / Synthesis / Semantic Shard Agent B",
        "Independent Verifier / Semantic Shard Agent C",
    ]
    return [
        {
            "role": roles[index],
            "assignment_id": f"downshift-assignment-{count}-{index}",
            "runtime_agent_id": f"downshift-{count}-{index}",
            "status": "completed",
            "one_line_result": "artifact-linked downshift work complete",
            "scope": f"src/shard_{index}.py",
            "scope_key": f"src/shard_{index}.py",
            "work_unit_id": f"wu-{index:02d}",
            "evidence_links": [f"artifact://downshift/{count}/{index}"],
        }
        for index in range(count)
    ]


def active_pool(prefix: str, count: int) -> list[dict[str, Any]]:
    return [
        {
            "assignment_id": f"{prefix}-live-assignment-{index}",
            "runtime_agent_id": f"{prefix}-live-agent-{index}",
            "work_unit_id": f"{prefix}-live-work-{index}",
            "status": "inflight",
            "evidence_links": [f"artifact://{prefix}/live/{index}"],
        }
        for index in range(count)
    ]


def provenance_inputs(
    rows: list[dict[str, Any]],
    active_agents: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    runtime_ids = [
        str(row.get("runtime_agent_id") or row.get("spawn_call_id") or "")
        for row in rows
    ]
    live_runtime_ids = [
        str(row.get("runtime_agent_id") or row.get("spawn_call_id") or "")
        for row in (active_agents or [])
    ]
    return {
        "spawn_driver_results": [
            {
                "status": "OK",
                "provenance_source": "wuyong-runtime-foundation.spawn-driver",
                "assignment_id": row.get("assignment_id"),
                "runtime_agent_id": row.get("runtime_agent_id"),
                "spawn_call_id": row.get("spawn_call_id"),
                "work_unit_id": row.get("work_unit_id"),
            }
            for row in [*rows, *(active_agents or [])]
        ],
        "runtime_inventory": {
            "status": "observed",
            "source": "host_runtime_inventory",
            "agent_ids": runtime_ids + live_runtime_ids,
        },
    }


def host_provenance_result(rows: list[dict[str, Any]]) -> dict[str, Any]:
    runtime_work_units = sorted(
        [
            {
                "assignment_id": str(row.get("assignment_id") or ""),
                "runtime_agent_id": str(row.get("runtime_agent_id") or row.get("spawn_call_id") or ""),
                "work_unit_id": str(row.get("work_unit_id") or ""),
                "status": str(row.get("status") or "").lower(),
            }
            for row in rows
            if isinstance(row, dict)
        ],
        key=lambda item: item["assignment_id"],
    )
    return {
        "status": "verified",
        "verifier_source": "codex_host_runtime",
        "matched_runtime_ids": [item["runtime_agent_id"] for item in runtime_work_units],
        "matched_runtime_work_units": runtime_work_units,
    }


def host_provenance_verifier(claim: dict[str, Any]) -> dict[str, Any]:
    result = host_provenance_result(
        [item for item in claim.get("evidence", []) if isinstance(item, dict)]
    )
    matched_active = sorted(
        [
            {
                "assignment_id": str(item.get("assignment_id") or ""),
                "runtime_agent_id": str(item.get("runtime_agent_id") or item.get("spawn_call_id") or ""),
                "work_unit_id": str(item.get("work_unit_id") or ""),
                "status": str(item.get("status") or "").lower(),
                **{
                    field: str(item.get(field) or "")
                    for field in ("task_id", "run_id", "slice_id", "wave_id")
                    if str(item.get(field) or "")
                },
            }
            for item in claim.get("active_agents", [])
            if isinstance(item, dict)
        ],
        key=lambda item: item["assignment_id"],
    )
    result.update(
        {
            "matched_active_assignment_ids": [item["assignment_id"] for item in matched_active],
            "matched_active_runtime_ids": sorted(item["runtime_agent_id"] for item in matched_active),
            "matched_active_runtime_work_units": matched_active,
        }
    )
    return result


def check_legitimate_ultra_downshift_gate() -> None:
    for count in (1, 3):
        rows = legitimate_downshift_evidence(count)
        live_agents = active_pool(f"downshift-{count}", count)
        result = evaluate_habit_gate(
            "ultra",
            count,
            rows,
            "satisfied",
            "execution",
            cleanup_result=cleanup_ok(),
            provenance_verifier=host_provenance_verifier,
            concurrency_inputs={
                **provenance_inputs(rows, live_agents),
                "requested_skill": "wuyong-habit-ultra",
                "requested_profile": "ultra",
                "task_phase": "execution",
                "host_delegation_capability": "available",
                "runtime_spawn_capacity": 8,
                "current_active_agent_count": count,
                "active_agents": live_agents,
                "continuous_refill": True,
                "ready_work_units": [],
            },
        )
        assert result["effective_target_agent_count"] == count, result["concurrency_plan"]
        assert result["downshift_record_required"] is True, result["downshift_record"]
        assert result["downshift_record_ok"] is True, result["downshift_record_problems"]
        assert result["role_group_coverage_ok_after_downshift"] is True, result["agent_evidence_problems"]
        assert result["concurrency_plan"]["target_attainment"] == "reached", result["concurrency_plan"]
        assert result["activation_status"] == "satisfied", {
            "count": count,
            "activation_status": result["activation_status"],
            "evidence_problems": result["agent_evidence_problems"],
            "downshift_problems": result["downshift_record_problems"],
        }

    fabricated_rows = legitimate_downshift_evidence(1)
    fabricated = evaluate_habit_gate(
        "ultra",
        1,
        fabricated_rows,
        "satisfied",
        "execution",
        cleanup_result=cleanup_ok(),
        concurrency_inputs={
            "requested_skill": "wuyong-habit-ultra",
            "requested_profile": "ultra",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "runtime_spawn_capacity": 8,
            "current_active_agent_count": 1,
            "continuous_refill": True,
            "ready_work_units": [ready(0)],
        },
    )
    assert fabricated["agent_evidence_provenance_ok"] is False, fabricated
    assert fabricated["activation_status"] != "satisfied", fabricated
    assert fabricated["continuation_allowed"] is False, fabricated
    assert "spawn-driver" in " ".join(fabricated["agent_evidence_provenance_problems"]).lower(), fabricated

    forged_rows = legitimate_downshift_evidence(1)
    forged = evaluate_habit_gate(
        "ultra",
        1,
        forged_rows,
        "satisfied",
        "execution",
        cleanup_result=cleanup_ok(),
        concurrency_inputs={
            **provenance_inputs(forged_rows),
            "requested_skill": "wuyong-habit-ultra",
            "requested_profile": "ultra",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "runtime_spawn_capacity": 8,
            "current_active_agent_count": 1,
            "ready_work_units": [ready(0)],
        },
    )
    assert forged["agent_evidence_provenance_ok"] is False, forged
    assert forged["host_provenance_verifier_status"] == "required", forged
    assert forged["activation_status"] != "satisfied", forged

    mismatched_rows = legitimate_downshift_evidence(1)
    mismatched_provenance = provenance_inputs(mismatched_rows)
    mismatched_provenance["spawn_driver_results"][0]["work_unit_id"] = "different-work-unit"
    mismatched = evaluate_habit_gate(
        "ultra",
        1,
        mismatched_rows,
        "satisfied",
        "execution",
        cleanup_result=cleanup_ok(),
        provenance_verifier=host_provenance_verifier,
        concurrency_inputs={
            **mismatched_provenance,
            "requested_skill": "wuyong-habit-ultra",
            "requested_profile": "ultra",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "runtime_spawn_capacity": 8,
            "current_active_agent_count": 1,
            "ready_work_units": [ready(0)],
        },
    )
    assert mismatched["agent_evidence_provenance_ok"] is False, mismatched
    assert mismatched["activation_status"] != "satisfied", mismatched
    assert mismatched["provenance_work_unit_mismatch_runtime_ids"] == ["downshift-assignment-1-0"], mismatched

    trusted_host_rows = legitimate_downshift_evidence(1)
    forged_work_unit_rows = [dict(trusted_host_rows[0], work_unit_id="caller-forged-work-unit")]
    forged_work_unit = evaluate_habit_gate(
        "ultra",
        1,
        forged_work_unit_rows,
        "satisfied",
        "execution",
        cleanup_result=cleanup_ok(),
        provenance_verifier=lambda _claim: host_provenance_result(trusted_host_rows),
        concurrency_inputs={
            **provenance_inputs(forged_work_unit_rows),
            "requested_skill": "wuyong-habit-ultra",
            "requested_profile": "ultra",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "runtime_spawn_capacity": 8,
            "current_active_agent_count": 1,
            "continuous_refill": True,
            "ready_work_units": [dict(ready(0), work_unit_id="caller-forged-work-unit")],
        },
    )
    assert forged_work_unit["agent_evidence_provenance_ok"] is False, forged_work_unit
    assert forged_work_unit["activation_status"] != "satisfied", forged_work_unit
    assert forged_work_unit["continuation_allowed"] is False, forged_work_unit

    failed_status_rows = legitimate_downshift_evidence(1)
    failed_status_rows[0]["status"] = "failed"
    failed_status = evaluate_habit_gate(
        "ultra",
        1,
        failed_status_rows,
        "satisfied",
        "execution",
        cleanup_result=cleanup_ok(),
        provenance_verifier=lambda _claim: host_provenance_result(trusted_host_rows),
        concurrency_inputs={
            **provenance_inputs(failed_status_rows),
            "requested_skill": "wuyong-habit-ultra",
            "requested_profile": "ultra",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "runtime_spawn_capacity": 8,
            "current_active_agent_count": 1,
            "continuous_refill": True,
            "ready_work_units": [ready(0)],
        },
    )
    assert failed_status["agent_evidence_structure_ok"] is False, failed_status
    assert failed_status["agent_evidence_provenance_ok"] is False, failed_status
    assert failed_status["activation_status"] != "satisfied", failed_status
    assert failed_status["continuation_allowed"] is False, failed_status
    status_alias_result = host_provenance_result(trusted_host_rows)
    status_alias_result["matched_runtime_work_units"][0]["status"] = "success"
    status_alias = evaluate_habit_gate(
        "ultra",
        1,
        trusted_host_rows,
        "satisfied",
        "execution",
        cleanup_result=cleanup_ok(),
        provenance_verifier=lambda _claim: status_alias_result,
        concurrency_inputs={
            **provenance_inputs(trusted_host_rows),
            "requested_skill": "wuyong-habit-ultra",
            "requested_profile": "ultra",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "runtime_spawn_capacity": 8,
            "current_active_agent_count": 1,
            "continuous_refill": True,
            "ready_work_units": [ready(0)],
        },
    )
    assert status_alias["agent_evidence_provenance_ok"] is False, status_alias
    assert status_alias["host_status_mismatch_runtime_ids"] == ["downshift-assignment-1-0"], status_alias
    assert status_alias["activation_status"] != "satisfied", status_alias

    extra_spawn_inputs = provenance_inputs(trusted_host_rows)
    extra_spawn_inputs["spawn_driver_results"].append(
        {
            "status": "OK",
            "provenance_source": "wuyong-runtime-foundation.spawn-driver",
            "assignment_id": "unclaimed-extra-assignment",
            "runtime_agent_id": "unclaimed-extra-runtime",
            "work_unit_id": "unclaimed-extra-work-unit",
        }
    )
    extra_spawn = evaluate_habit_gate(
        "ultra",
        1,
        trusted_host_rows,
        "satisfied",
        "execution",
        cleanup_result=cleanup_ok(),
        provenance_verifier=lambda _claim: host_provenance_result(trusted_host_rows),
        concurrency_inputs={
            **extra_spawn_inputs,
            "requested_skill": "wuyong-habit-ultra",
            "requested_profile": "ultra",
            "task_phase": "execution",
            "host_delegation_capability": "available",
            "runtime_spawn_capacity": 8,
            "current_active_agent_count": 1,
            "continuous_refill": True,
            "ready_work_units": [ready(0)],
        },
    )
    assert extra_spawn["agent_evidence_provenance_ok"] is False, extra_spawn
    assert extra_spawn["provenance_unclaimed_spawn_runtime_ids"] == ["unclaimed-extra-assignment"], extra_spawn
    assert extra_spawn["activation_status"] != "satisfied", extra_spawn




def main() -> int:
    problems: list[str] = []

    seven = evaluate_habit_gate("ultra", 7, evidence(7), "partial", "execution", cleanup_result=cleanup_ok())
    if seven["activation_status"] == "satisfied":
        problems.append("ultra 7 agents must not satisfy floor 8")

    eight_rows = evidence(8)
    eight_live_agents = active_pool("eight", 8)
    eight = evaluate_habit_gate(
        "ultra",
        8,
        eight_rows,
        "satisfied",
        "execution",
        cleanup_result=cleanup_ok(),
        provenance_verifier=host_provenance_verifier,
        concurrency_inputs={
            **provenance_inputs(eight_rows, eight_live_agents),
            "active_agent_count": 8,
            "active_agents": eight_live_agents,
        },
    )
    if eight["activation_status"] != "satisfied" or eight["agent_floor"] != 8:
        problems.append("ultra 8 valid agents must satisfy")
    if eight["role_group_distinct_coverage_ok"] is not True or len(eight["ultra_semantic_shard_scopes"]) < 4:
        problems.append("ultra valid agents must satisfy distinct role coverage and four semantic shard scopes")
    if (
        eight.get("mode_hard_ceiling") != 8
        or eight.get("no_static_agent_ceiling") is not False
        or eight.get("static_agent_cap_enabled") is not False
    ):
        problems.append("Ultra v2 must report hard ceiling 8 without enabling a static agent cap")

    thirty_two_rows = evidence(32)
    thirty_two_live_agents = active_pool("thirty-two-history", 8)
    thirty_two = evaluate_habit_gate(
        "ultra",
        32,
        thirty_two_rows,
        "satisfied",
        "execution",
        cleanup_result=cleanup_ok(),
        provenance_verifier=host_provenance_verifier,
        concurrency_inputs={
            **provenance_inputs(thirty_two_rows, thirty_two_live_agents),
            "active_agent_count": 8,
            "active_agents": thirty_two_live_agents,
        },
    )
    if thirty_two["activation_status"] != "satisfied":
        problems.append("Ultra 32 cumulative evidence entries must remain valid because evidence history is not simultaneous pool width")

    check_legitimate_ultra_downshift_gate()

    check_ultra_target_matrix()

    no_integration = evidence(8)
    no_integration[2]["role"] = "Semantic Shard Agent E"
    if evaluate_habit_gate("ultra", 8, no_integration, "satisfied", "execution", cleanup_result=cleanup_ok())["activation_status"] == "satisfied":
        problems.append("ultra missing integration role must block")

    no_verifier = evidence(8)
    no_verifier[3]["role"] = "Semantic Shard Agent E"
    if evaluate_habit_gate("ultra", 8, no_verifier, "satisfied", "execution", cleanup_result=cleanup_ok())["activation_status"] == "satisfied":
        problems.append("ultra missing independent verifier must block")

    repeated_shards = evidence(8)
    for row in repeated_shards:
        if "Semantic Shard" in row["role"]:
            row["scope"] = "same-shard"
            row["scope_key"] = row["work_unit_id"]
    if evaluate_habit_gate("ultra", 8, repeated_shards, "satisfied", "execution", cleanup_result=cleanup_ok())["activation_status"] == "satisfied":
        problems.append("ultra fewer than 4 distinct semantic shard scopes must block")

    single_control_agent = evidence(8)
    single_control_agent[0]["role"] = "Ultra Orchestrator / Scope / Boundary / Risk / Integration / Synthesis / Independent Verifier"
    for index, row in enumerate(single_control_agent[1:], start=1):
        row["role"] = f"Semantic Shard Agent {index}" if index <= 4 else "Support Agent"
    bad_control_coverage = evaluate_habit_gate("ultra", 8, single_control_agent, "satisfied", "execution", cleanup_result=cleanup_ok())
    if bad_control_coverage["activation_status"] == "satisfied" or bad_control_coverage["role_group_distinct_coverage_ok"] is not False:
        problems.append("ultra control roles collapsed into one agent must block even with four semantic shard scopes")

    status = "PASS" if not problems else "FAIL"
    print(json.dumps({"status": status, "problems": problems}, ensure_ascii=False, indent=2))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
