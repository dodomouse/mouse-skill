#!/usr/bin/env python3
"""Selftest for deterministic habit activation gate."""

from __future__ import annotations

import json
from typing import Any

from habit_gate import BLOCKED_ACTIONS_WHEN_UNSATISFIED, evaluate_habit_gate


HABIT_PROCESS_NAME = "main-codex"
DEFAULT_OWNERSHIP = {
    "task_id": "task-100001",
    "run_id": "run-1",
    "slice_id": "slice-1",
    "slice_contract_hash": "sha256:selftest-slice",
    "lease_epoch": 1,
}



ROLE_SETS = {
    "wuyong-habit-lite": [
        "Primary Specialist / Investigation",
        "Independent Reviewer / Verifier",
    ],
    "wuyong-habit-full": [
        "Planning / Scope / Boundary",
        "Investigation / Implementation",
        "Verification / Testing",
        "Review / Evidence / Integration",
    ],
    "wuyong-habit-ultra": [
        "Ultra Orchestrator / Scope",
        "Boundary / Risk",
        "Integration / Synthesis",
        "Independent Verifier",
        "Semantic Shard Agent A",
        "Semantic Shard Agent B",
        "Semantic Shard Agent C",
        "Semantic Shard Agent D",
    ],
}


def evidence(mode: str, count: int) -> list[dict[str, Any]]:
    roles = ROLE_SETS[mode]
    rows: list[dict[str, Any]] = []
    for index in range(count):
        role = roles[index % len(roles)]
        rows.append(
            {
                "role": role,
                "assignment_id": f"{mode}-assignment-{index}",
                "runtime_agent_id": f"{mode}-agent-{index}",
                "status": "completed",
                "one_line_result": "ok",
                "scope": f"{mode}/scope-{index}",
                "scope_key": f"{mode}:scope-{index}",
                "work_unit_id": f"{mode}:work-{index}",
                "evidence_links": [f"artifact://{mode}/{index}"],
            }
        )
    return rows


def provenance_inputs(
    rows: list[dict[str, Any]],
    active_agents: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    live_runtime_ids = [
        str(row.get("runtime_agent_id") or row.get("spawn_call_id") or "")
        for row in (active_agents or [])
    ]
    return {
        **DEFAULT_OWNERSHIP,
        "full_load_checkpoint_nonce": "nonce-selftest",
        "last_accepted_full_load_inventory_epoch": 9,
        "spawn_driver_results": [
            {
                "status": "OK",
                "provenance_source": "wuyong-runtime-foundation.spawn-driver",
                "assignment_id": row.get("assignment_id"),
                "runtime_agent_id": row.get("runtime_agent_id"),
                "spawn_call_id": row.get("spawn_call_id"),
                "work_unit_id": row.get("work_unit_id"),
                **{
                    field: row.get(field)
                    for field in ("task_id", "run_id", "slice_id", "slice_contract_hash", "lease_epoch")
                    if row.get(field) not in (None, "")
                },
            }
            for row in [*rows, *(active_agents or [])]
        ],
        "runtime_inventory": {
            "status": "observed",
            "source": "host_runtime_inventory",
            "agent_ids": [
                str(row.get("runtime_agent_id") or row.get("spawn_call_id") or "")
                for row in rows
            ] + live_runtime_ids,
        },
        "full_load_ownership": {
            **DEFAULT_OWNERSHIP,
            "allowed_work_unit_ids": [
                str(row.get("work_unit_id") or "") for row in (active_agents or [])
            ],
        },
    }


def host_provenance_verifier(claim: dict[str, Any]) -> dict[str, Any]:
    matched = sorted(
        [
            {
                "assignment_id": str(item.get("assignment_id") or ""),
                "runtime_agent_id": str(item.get("runtime_agent_id") or item.get("spawn_call_id") or ""),
                "work_unit_id": str(item.get("work_unit_id") or ""),
                "status": str(item.get("status") or "").lower(),
            }
            for item in claim.get("evidence", [])
            if isinstance(item, dict)
        ],
        key=lambda item: item["assignment_id"],
    )
    matched_active = sorted(
        [
            {
                "assignment_id": str(item.get("assignment_id") or ""),
                "runtime_agent_id": str(item.get("runtime_agent_id") or item.get("spawn_call_id") or ""),
                "work_unit_id": str(item.get("work_unit_id") or ""),
                "status": str(item.get("status") or "").lower(),
                **{
                    field: str(item.get(field))
                    for field in (
                        "task_id",
                        "run_id",
                        "slice_id",
                        "wave_id",
                        "slice_contract_hash",
                        "lease_epoch",
                    )
                    if item.get(field) not in (None, "")
                },
            }
            for item in claim.get("active_agents", [])
            if isinstance(item, dict)
        ],
        key=lambda item: item["assignment_id"],
    )
    ownership = dict(claim.get("full_load_ownership") or {})
    capacity = int(claim.get("runtime_spawn_capacity") or 0)
    inventory_epoch = 10
    active_checkpoint_rows = [
        {
            **item,
            "dispatch_ack_id": f"ack-{item['assignment_id']}",
            "dispatch_ack_epoch": inventory_epoch - 1,
            "observed_inventory_epoch": inventory_epoch,
        }
        for item in matched_active
    ]
    terminal_events = [
        dict(item)
        for item in claim.get("agent_terminal_events", [])
        if isinstance(item, dict)
    ]
    latest_terminal = max([int(item.get("event_seq") or 0) for item in terminal_events] or [0])
    supplied_chain = claim.get("full_load_refill_chain")
    resolved_terminal = latest_terminal
    if isinstance(supplied_chain, dict) and "latest_resolved_terminal_event_seq" in supplied_chain:
        resolved_terminal = int(supplied_chain.get("latest_resolved_terminal_event_seq") or 0)
    return {
        "status": "verified",
        "verifier_source": "codex_host_runtime",
        "matched_runtime_ids": [item["runtime_agent_id"] for item in matched],
        "matched_runtime_work_units": matched,
        "matched_active_assignment_ids": [item["assignment_id"] for item in matched_active],
        "matched_active_runtime_ids": sorted(item["runtime_agent_id"] for item in matched_active),
        "matched_active_runtime_work_units": matched_active,
        "full_load_checkpoint": {
            "status": "verified",
            "verifier_source": "codex_host_runtime",
            "checkpoint_id": f"checkpoint-{inventory_epoch}",
            "checkpoint_nonce": str(claim.get("full_load_checkpoint_nonce") or ""),
            "ownership": ownership,
            "host_capacity_snapshot": {
                "status": "verified",
                "snapshot_id": f"capacity-{inventory_epoch}",
                "inventory_epoch": inventory_epoch,
                "max_worker_slots": capacity,
                "atomic_handoff_or_hot_standby_verified": False,
            },
            "active_assignments": active_checkpoint_rows,
            "refill_chain": {
                "latest_terminal_event_seq": latest_terminal,
                "latest_resolved_terminal_event_seq": resolved_terminal,
                "latest_post_dispatch_inventory_epoch": inventory_epoch,
                "terminal_events": terminal_events,
            },
        },
    }


def cleanup_ok(status: str = "not_needed") -> dict[str, object]:
    return {
        "agent_cleanup_status": status,
        "agent_inventory_status": "provided",
        "inventory_source": "visible_runtime_scan",
        "cleanup_blockers": [],
    }


def stable(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def ready_unit(work_unit_id: str, scope: str, scope_key: str) -> dict[str, object]:
    return {
        "work_unit_id": work_unit_id,
        "scope": scope,
        "scope_key": scope_key,
        "resource_class": "readonly",
        "state": "ready",
        "depends_on": [],
        "allowed_paths": ["."],
        "no_touch_paths": [],
        "risk_level": "low",
        "verification_hint": "selftest",
    }


def active_pool(prefix: str, count: int) -> list[dict[str, Any]]:
    return [
        {
            "assignment_id": f"{prefix}-live-assignment-{index}",
            "runtime_agent_id": f"{prefix}-live-agent-{index}",
            "work_unit_id": f"{prefix}:live-work-{index}",
            "status": "inflight",
            "evidence_links": [f"artifact://{prefix}/live/{index}"],
            **DEFAULT_OWNERSHIP,
        }
        for index in range(count)
    ]


def gate(mode: str, count: int, *, spawn_status: str = "satisfied", task_agent_ceiling: int | None = None) -> dict[str, Any]:
    rows = evidence(mode, count)
    live_agents = active_pool(mode, count)
    return evaluate_habit_gate(
        mode,
        count,
        rows,
        spawn_status,
        "execution",
        cleanup_result=cleanup_ok(),
        codex_process_name=HABIT_PROCESS_NAME,
        provenance_verifier=host_provenance_verifier,
        task_agent_ceiling=task_agent_ceiling,
        concurrency_inputs={
            **provenance_inputs(rows, live_agents),
            "habit_mode": mode,
            **DEFAULT_OWNERSHIP,
            "task_phase": "execution",
            "active_agent_count": count,
            "active_agents": live_agents,
            "runtime_spawn_capacity": 64,
            "ready_work_units": [
                ready_unit(f"{mode}:ready-{index}", f"{mode}/ready-{index}", f"{mode}:ready-{index}")
                for index in range(max(count, 1))
            ],
        },
    )


def main() -> int:
    problems: list[str] = []

    unknown = evaluate_habit_gate("unknown-mode", 99, [], "satisfied", "execution", cleanup_result=cleanup_ok())
    if unknown["activation_status"] == "satisfied" or unknown["agent_floor"] is not None:
        problems.append("unknown habit mode must never satisfy")

    explicit_ultra = evaluate_habit_gate(
        "",
        0,
        [],
        "blocked",
        "preflight",
        activation_text="用户要求：$wuyong-habit-ultra code-map",
        cleanup_result=cleanup_ok(),
    )
    if explicit_ultra["requested_mode"] != "wuyong-habit-ultra":
        problems.append("explicit ultra activation text must resolve to ultra mode")

    floor_cases = [
        ("wuyong-habit-lite", 1, False, 2),
        ("wuyong-habit-lite", 2, True, 2),
        ("wuyong-habit-full", 3, False, 4),
        ("wuyong-habit-full", 4, True, 4),
        ("wuyong-habit-ultra", 7, False, 8),
        ("wuyong-habit-ultra", 8, True, 8),
    ]
    for mode, count, should_satisfy, floor in floor_cases:
        result = gate(mode, count, spawn_status="satisfied" if should_satisfy else "partial")
        if result["agent_floor"] != floor or result["baseline_target_agent_count"] != floor:
            problems.append(f"{mode} floor/baseline must be {floor}")
        if should_satisfy and result["activation_status"] != "satisfied":
            problems.append(f"{mode} with floor evidence must satisfy")
        if should_satisfy and result["role_group_distinct_coverage_ok"] is not True:
            problems.append(f"{mode} with distinct role evidence must satisfy role coverage")
        if not should_satisfy and result["activation_status"] == "satisfied":
            problems.append(f"{mode} below floor must not satisfy")

    lite_single_all_roles = evidence("wuyong-habit-lite", 2)
    lite_single_all_roles[0]["role"] = "Primary Specialist / Investigation / Independent Reviewer / Verifier"
    lite_single_all_roles[1]["role"] = "Support Agent"
    bad_lite_roles = evaluate_habit_gate("wuyong-habit-lite", 2, lite_single_all_roles, "satisfied", "execution", cleanup_result=cleanup_ok())
    if bad_lite_roles["activation_status"] == "satisfied" or bad_lite_roles["role_group_distinct_coverage_ok"] is not False:
        problems.append("lite role keywords on one agent must not satisfy two distinct role groups")

    full_single_all_roles = evidence("wuyong-habit-full", 4)
    full_single_all_roles[0]["role"] = (
        "Planning / Scope / Boundary / Investigation / Implementation / "
        "Verification / Testing / Review / Evidence / Integration"
    )
    for row in full_single_all_roles[1:]:
        row["role"] = "Support Agent"
    bad_full_roles = evaluate_habit_gate("wuyong-habit-full", 4, full_single_all_roles, "satisfied", "execution", cleanup_result=cleanup_ok())
    if bad_full_roles["activation_status"] == "satisfied" or bad_full_roles["role_group_distinct_coverage_ok"] is not False:
        problems.append("full role keywords on one agent must not satisfy four distinct role groups")

    ultra_single_control_roles = evidence("wuyong-habit-ultra", 8)
    ultra_single_control_roles[0]["role"] = "Ultra Orchestrator / Scope / Boundary / Risk / Integration / Synthesis / Independent Verifier"
    for index, row in enumerate(ultra_single_control_roles[1:], start=1):
        row["role"] = f"Semantic Shard Agent {index}" if index <= 4 else "Support Agent"
    bad_ultra_roles = evaluate_habit_gate("wuyong-habit-ultra", 8, ultra_single_control_roles, "satisfied", "execution", cleanup_result=cleanup_ok())
    if bad_ultra_roles["activation_status"] == "satisfied" or bad_ultra_roles["role_group_distinct_coverage_ok"] is not False:
        problems.append("ultra control role keywords on one agent must not satisfy distinct control role groups")

    legal_ultra_roles = gate("wuyong-habit-ultra", 8)
    if legal_ultra_roles["activation_status"] != "satisfied" or len(legal_ultra_roles["ultra_semantic_shard_scopes"]) < 4:
        problems.append("ultra legal distinct control roles plus four semantic shard scopes must satisfy")

    no_cap_cases = [
        ("wuyong-habit-lite", 12),
        ("wuyong-habit-full", 24),
        ("wuyong-habit-ultra", 32),
    ]
    for mode, count in no_cap_cases:
        result = gate(mode, count)
        if result["activation_status"] != "satisfied":
            problems.append(f"{mode} above old caps must satisfy when evidence is valid")
        if mode == "wuyong-habit-ultra":
            if (
                result["mode_hard_ceiling"] != 8
                or result["no_static_agent_ceiling"] is not False
                or result["static_agent_cap_enabled"] is not False
            ):
                problems.append("Ultra must use an adaptive pool while its simultaneous mode safety ceiling remains 8")
        elif result["mode_hard_ceiling"] is not None or result["no_static_agent_ceiling"] is not True:
            problems.append(f"{mode} must report no static mode ceiling")
        if len(result["agent_evidence_delegation_ids"]) != count or len(result["agent_evidence_work_unit_ids"]) != count:
            problems.append(f"{mode} above-floor evidence must preserve unique assignment/work unit ids")

    ceiling_null = gate("wuyong-habit-full", 4)
    if ceiling_null["task_agent_ceiling"] is not None or ceiling_null["concurrency_plan"]["task_ceiling_status"] != "not_set":
        problems.append("null task ceiling must mean no task static ceiling")
    if gate("wuyong-habit-lite", 2, task_agent_ceiling=8)["effective_target_agent_count"] > 8:
        problems.append("lite task ceiling=8 must cap effective target")
    for mode, ceiling in (("wuyong-habit-full", 3), ("wuyong-habit-ultra", 6)):
        result = gate(mode, ROLE_SETS[mode].__len__(), task_agent_ceiling=ceiling)
        if result["activation_status"] != "satisfied" or result["concurrency_plan"]["task_ceiling_status"] != "set":
            problems.append(f"{mode} task ceiling below baseline must be legal downshift")

    reused_runtime = evidence("wuyong-habit-full", 4)
    reused_runtime[1]["runtime_agent_id"] = reused_runtime[0]["runtime_agent_id"]
    reused_runtime_result = evaluate_habit_gate("wuyong-habit-full", 4, reused_runtime, "satisfied", "execution", cleanup_result=cleanup_ok())
    if reused_runtime_result["duplicate_assignment_ids"] or reused_runtime_result["reused_runtime_thread_ids"] != [reused_runtime[0]["runtime_agent_id"]]:
        problems.append("serial runtime thread reuse with unique assignment ids must remain structurally valid")

    missing_assignment = evidence("wuyong-habit-full", 4)
    missing_assignment[1].pop("assignment_id")
    missing_assignment_result = evaluate_habit_gate(
        "wuyong-habit-full", 4, missing_assignment, "satisfied", "execution", cleanup_result=cleanup_ok()
    )
    if (
        missing_assignment_result["activation_status"] == "satisfied"
        or missing_assignment_result["missing_assignment_id_indexes"] != [1]
        or "assignment_id" not in " ".join(missing_assignment_result["agent_evidence_problems"])
    ):
        problems.append("missing assignment_id must block v2 agent evidence")

    for legacy_schema in (1, "legacy"):
        legacy_rows = evidence("wuyong-habit-lite", 2)
        for row in legacy_rows:
            row.pop("assignment_id")
        legacy_result = evaluate_habit_gate(
            "wuyong-habit-lite",
            2,
            legacy_rows,
            "satisfied",
            "execution",
            cleanup_result=cleanup_ok(),
            provenance_verifier=host_provenance_verifier,
            concurrency_inputs={
                **provenance_inputs(legacy_rows),
                "agent_evidence_schema_version": legacy_schema,
                "habit_mode": "wuyong-habit-lite",
                "task_phase": "execution",
                "active_agent_count": 2,
                "runtime_spawn_capacity": 2,
                "ready_work_units": [
                    ready_unit(str(row["work_unit_id"]), str(row["scope"]), str(row["scope_key"]))
                    for row in legacy_rows
                ],
            },
        )
        if (
            legacy_result["activation_status"] != "satisfied"
            or legacy_result.get("agent_evidence_schema_version") != "legacy"
            or legacy_result.get("legacy_agent_evidence") is not True
            or legacy_result.get("agent_evidence_delegation_ids")
            != [str(row["runtime_agent_id"]) for row in legacy_rows]
        ):
            problems.append(f"explicit agent evidence schema {legacy_schema!r} must allow unique legacy runtime identity fallback")

    legacy_reused_runtime = evidence("wuyong-habit-lite", 2)
    for row in legacy_reused_runtime:
        row.pop("assignment_id")
    legacy_reused_runtime[1]["runtime_agent_id"] = legacy_reused_runtime[0]["runtime_agent_id"]
    legacy_reused_result = evaluate_habit_gate(
        "wuyong-habit-lite",
        2,
        legacy_reused_runtime,
        "satisfied",
        "execution",
        cleanup_result=cleanup_ok(),
        concurrency_inputs={"agent_evidence_schema_version": "legacy"},
    )
    if (
        legacy_reused_result["activation_status"] == "satisfied"
        or legacy_reused_result.get("duplicate_runtime_ids") != [legacy_reused_runtime[0]["runtime_agent_id"]]
        or "legacy agent_evidence runtime ids must be unique" not in " ".join(legacy_reused_result["agent_evidence_problems"])
    ):
        problems.append("legacy agent evidence must reject same-run runtime identity reuse")

    duplicate_assignment = evidence("wuyong-habit-full", 4)
    duplicate_assignment[1]["assignment_id"] = duplicate_assignment[0]["assignment_id"]
    duplicate_assignment_result = evaluate_habit_gate(
        "wuyong-habit-full", 4, duplicate_assignment, "satisfied", "execution", cleanup_result=cleanup_ok()
    )
    if (
        duplicate_assignment_result["activation_status"] == "satisfied"
        or duplicate_assignment_result["duplicate_assignment_ids"] != [duplicate_assignment[0]["assignment_id"]]
    ):
        problems.append("duplicate assignment_id must block v2 agent evidence")

    duplicate_work = evidence("wuyong-habit-full", 4)
    duplicate_work[1]["work_unit_id"] = duplicate_work[0]["work_unit_id"]
    bad_work = evaluate_habit_gate("wuyong-habit-full", 4, duplicate_work, "satisfied", "execution", cleanup_result=cleanup_ok())
    if bad_work["activation_status"] == "satisfied" or not bad_work["duplicate_work_unit_ids"]:
        problems.append("duplicate work_unit_id must block")

    duplicate_scope = evidence("wuyong-habit-full", 4)
    duplicate_scope[1]["scope_key"] = duplicate_scope[0]["scope_key"]
    bad_scope = evaluate_habit_gate("wuyong-habit-full", 4, duplicate_scope, "satisfied", "execution", cleanup_result=cleanup_ok())
    if bad_scope["activation_status"] == "satisfied" or not bad_scope["duplicate_scope_keys"]:
        problems.append("duplicate active scope_key must block")

    role_only = [{"role": "Planner"} for _ in range(4)]
    bad_role_only = evaluate_habit_gate("wuyong-habit-full", 4, role_only, "satisfied", "execution", cleanup_result=cleanup_ok())
    if bad_role_only["activation_status"] == "satisfied":
        problems.append("role checklist without runtime evidence must block")

    cleanup_claim_without_runtime = evidence("wuyong-habit-lite", 2)
    for row in cleanup_claim_without_runtime:
        row.pop("runtime_agent_id", None)
        row.pop("spawn_call_id", None)
    bad_cleanup_runtime = evaluate_habit_gate(
        "wuyong-habit-lite",
        2,
        cleanup_claim_without_runtime,
        "satisfied",
        "execution",
        cleanup_result=cleanup_ok("satisfied"),
    )
    if (
        bad_cleanup_runtime["activation_status"] == "satisfied"
        or bad_cleanup_runtime["cleanup_gate_status"] != "satisfied"
        or bad_cleanup_runtime["evidence_status"] != "blocked"
        or "runtime" not in " ".join(bad_cleanup_runtime["agent_evidence_problems"]).lower()
    ):
        problems.append("cleanup satisfied claim must not override missing runtime evidence")

    ultra_missing_integration = evidence("wuyong-habit-ultra", 8)
    ultra_missing_integration[2]["role"] = "Semantic Shard Agent Z"
    if evaluate_habit_gate("wuyong-habit-ultra", 8, ultra_missing_integration, "satisfied", "execution", cleanup_result=cleanup_ok())["activation_status"] == "satisfied":
        problems.append("ultra missing Integration / Synthesis role must block")

    ultra_missing_verifier = evidence("wuyong-habit-ultra", 8)
    ultra_missing_verifier[3]["role"] = "Semantic Shard Agent Z"
    if evaluate_habit_gate("wuyong-habit-ultra", 8, ultra_missing_verifier, "satisfied", "execution", cleanup_result=cleanup_ok())["activation_status"] == "satisfied":
        problems.append("ultra missing Independent Verifier role must block")

    ultra_missing_shards = evidence("wuyong-habit-ultra", 8)
    for row in ultra_missing_shards:
        if "Semantic Shard" in row["role"]:
            row["scope"] = "shared/scope"
            row["scope_key"] = f"unique:{row['work_unit_id']}"
    if evaluate_habit_gate("wuyong-habit-ultra", 8, ultra_missing_shards, "satisfied", "execution", cleanup_result=cleanup_ok())["activation_status"] == "satisfied":
        problems.append("ultra with fewer than 4 distinct semantic shard scopes must block")

    target_partial_rows = evidence("wuyong-habit-full", 4)
    target_partial_live_agents = active_pool("target-partial", 4)
    target_partial = evaluate_habit_gate(
        "wuyong-habit-full",
        4,
        target_partial_rows,
        "satisfied",
        "execution",
        cleanup_result=cleanup_ok(),
        provenance_verifier=host_provenance_verifier,
        concurrency_inputs={
            **provenance_inputs(target_partial_rows, target_partial_live_agents),
            "habit_mode": "wuyong-habit-full",
            "task_phase": "execution",
            "active_agent_count": 4,
            "active_agents": target_partial_live_agents,
            "runtime_spawn_capacity": 6,
            "ready_work_units": [
                ready_unit(f"wu-{index}", f"scope-{index}", f"scope-{index}")
                for index in range(10)
            ],
        },
    )
    if target_partial["activation_status"] != "satisfied" or target_partial["target_attainment"] != "partial":
        problems.append("floor satisfied with lower-than-desired target must remain activation satisfied + target partial")
    if target_partial["full_load_gate_status"] != "refill_pending":
        problems.append("under-target live pool must keep full-load gate refill_pending")
    if target_partial["full_load_current_active_agent_count"] != 4 or target_partial["full_load_effective_target_agent_count"] != 6:
        problems.append("full-load gate must expose the exact 4/6 saturation deficit")
    if target_partial["real_spawn_batch_start_status"] != "not_started":
        problems.append("floor satisfied + target partial must expose batch not_started separately")
    if target_partial["real_spawn_batch_required_count"] != 2:
        problems.append("target partial must expose two required runnable batch agents")
    if target_partial["real_spawn_batch_pending_work_unit_ids"] != ["wu-0", "wu-1"]:
        problems.append("pending batch work units must match runnable_now")
    if target_partial["continuation_allowed"] is not False or "file writes" not in target_partial["blocked_actions"]:
        problems.append("pending real spawn batch must block solo execution and file writes")

    batch_evidence = evidence("wuyong-habit-full", 6)
    batch_evidence[4]["work_unit_id"] = "wu-0"
    batch_evidence[5]["work_unit_id"] = "wu-1"
    target_partial_batch_live_agents = active_pool("target-partial-batch", 6)
    target_partial_batch_started = evaluate_habit_gate(
        "wuyong-habit-full",
        6,
        batch_evidence,
        "satisfied",
        "execution",
        cleanup_result=cleanup_ok(),
        provenance_verifier=host_provenance_verifier,
        concurrency_inputs={
            **provenance_inputs(batch_evidence, target_partial_batch_live_agents),
            "habit_mode": "wuyong-habit-full",
            "task_phase": "execution",
            "active_agent_count": 6,
            "active_agents": target_partial_batch_live_agents,
            "runtime_spawn_capacity": 6,
            "ready_work_units": [
                ready_unit(f"wu-{index}", f"scope-{index}", f"scope-{index}")
                for index in range(10)
            ],
        },
    )
    if target_partial_batch_started["activation_status"] != "satisfied" or target_partial_batch_started["target_attainment"] != "reached":
        problems.append("refilled live pool must reach the effective target")
    if target_partial_batch_started["real_spawn_batch_start_status"] != "satisfied":
        problems.append("target-reached live pool must satisfy real spawn batch status")
    if target_partial_batch_started["full_load_gate_status"] != "satisfied":
        problems.append("host-verified 6/6 live pool must satisfy full-load gate")
    if target_partial_batch_started["continuation_allowed"] is not True:
        problems.append("host-verified full live pool should allow continuation through normal gates")

    active_only_agents = active_pool("active-only", 4)
    active_only = evaluate_habit_gate(
        "wuyong-habit-full",
        4,
        [],
        "satisfied",
        "execution",
        cleanup_result=cleanup_ok(),
        provenance_verifier=host_provenance_verifier,
        concurrency_inputs={
            **provenance_inputs([], active_only_agents),
            "habit_mode": "wuyong-habit-full",
            "task_phase": "execution",
            "active_agent_count": 4,
            "active_agents": active_only_agents,
            "runtime_spawn_capacity": 4,
            "ready_work_units": [
                ready_unit(f"active-only-ready-{index}", f"scope-{index}", f"scope-{index}")
                for index in range(4)
            ],
        },
    )
    if active_only["live_active_evidence_ok"] is not True:
        problems.append("trusted active assignments must be first-class live execution evidence")
    if active_only["full_load_gate_status"] != "satisfied" or active_only["continuation_allowed"] is not True:
        problems.append("active-only 4/4 trusted live pool must satisfy full-load continuation")

    missing_cleanup = evaluate_habit_gate("wuyong-habit-full", 4, evidence("wuyong-habit-full", 4), "satisfied", "execution")
    if missing_cleanup["activation_status"] == "satisfied" or missing_cleanup["cleanup_gate_blocks_activation"] is not True:
        problems.append("missing cleanup gate result must block activation")

    blocked = evaluate_habit_gate("wuyong-habit-full", 0, [], "blocked", "execution", cleanup_result=cleanup_ok())
    for action in ("completed claim", "PASS claim"):
        if action not in blocked["blocked_actions"]:
            problems.append(f"blocked status must forbid {action}")
    partial = gate("wuyong-habit-full", 3, spawn_status="partial")
    for action in BLOCKED_ACTIONS_WHEN_UNSATISFIED:
        if action not in partial["blocked_actions"]:
            problems.append(f"partial status missing blocked action: {action}")

    if stable(ceiling_null) != stable(gate("wuyong-habit-full", 4)):
        problems.append("habit gate JSON is not stable")

    status = "PASS" if not problems else "FAIL"
    print(f"{status} habit gate selftest")
    print("problems:")
    print("\n".join(f"- {item}" for item in problems) if problems else "(none)")
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
