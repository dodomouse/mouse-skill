#!/usr/bin/env python3
"""Regression tests for the host-mediated habit Full Load Gate."""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Callable

from habit_gate import evaluate_habit_gate
from run_habit_gate_selftest import (
    DEFAULT_OWNERSHIP,
    active_pool,
    cleanup_ok,
    evidence,
    host_provenance_verifier,
    provenance_inputs,
    ready_unit,
)


def evaluate_live(
    agents: list[dict[str, Any]],
    *,
    capacity: int,
    phase: str = "execution",
    rows: list[dict[str, Any]] | None = None,
    ready_count: int = 8,
    verifier: Callable[[dict[str, Any]], dict[str, Any]] | None = host_provenance_verifier,
    terminal_events: list[dict[str, Any]] | None = None,
    resolved_terminal_seq: int | None = None,
    mutate_inputs: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    completed = rows or []
    inputs = {
        **provenance_inputs(completed, agents),
        "habit_mode": "wuyong-habit-full",
        "task_phase": phase,
        "active_agent_count": len(agents),
        "active_agents": agents,
        "runtime_spawn_capacity": capacity,
        "ready_work_units": [
            ready_unit(f"wu-{index}", f"scope-{index}", f"scope-{index}")
            for index in range(ready_count)
        ],
    }
    if terminal_events is not None:
        inputs["agent_terminal_events"] = terminal_events
    if resolved_terminal_seq is not None:
        inputs["full_load_refill_chain"] = {
            "latest_resolved_terminal_event_seq": resolved_terminal_seq,
        }
    if mutate_inputs is not None:
        mutate_inputs(inputs)
    return evaluate_habit_gate(
        "wuyong-habit-full",
        max(len(completed), len(agents)),
        completed,
        "satisfied",
        phase,
        cleanup_result=cleanup_ok(),
        provenance_verifier=verifier,
        concurrency_inputs=inputs,
    )


def terminal_event(released: dict[str, Any], replacement: dict[str, Any]) -> dict[str, Any]:
    return {
        "event_seq": 1,
        "event_epoch": 8,
        "event_type": "completed",
        "assignment_id": released["assignment_id"],
        "runtime_agent_id": released["runtime_agent_id"],
        "work_unit_id": released["work_unit_id"],
        "replacement_assignment_id": replacement["assignment_id"],
        **DEFAULT_OWNERSHIP,
    }


def main() -> int:
    problems: list[str] = []

    full_agents = active_pool("checkpoint", 4)
    baseline = evaluate_live(full_agents, capacity=4)
    if baseline["full_load_gate_status"] != "satisfied":
        problems.append("trusted 4/4 checkpoint must satisfy Full Load Gate")
    if baseline["effective_target_verified_at_checkpoint"] is not True:
        problems.append("satisfied checkpoint must expose exact target verification")
    if baseline["physical_always_full_guaranteed"] is not False:
        problems.append("ordinary host checkpoint must not claim physical zero-gap saturation")

    def string_atomic_verifier(claim: dict[str, Any]) -> dict[str, Any]:
        result = host_provenance_verifier(claim)
        result["full_load_checkpoint"]["host_capacity_snapshot"]["atomic_handoff_or_hot_standby_verified"] = "false"
        return result

    string_atomic = evaluate_live(full_agents, capacity=4, verifier=string_atomic_verifier)
    if string_atomic["full_load_gate_status"] != "satisfied":
        problems.append("string atomic fixture must otherwise remain a valid checkpoint")
    if string_atomic["physical_always_full_guaranteed"] is not False:
        problems.append("only JSON boolean true may prove atomic handoff or hot standby")

    isolated_rows = evidence("wuyong-habit-full", 4)
    isolated_rows[0]["work_unit_id"] = "wu-0"
    isolated_rows[1]["work_unit_id"] = "wu-1"
    isolated = evaluate_live(
        active_pool("isolated", 4),
        capacity=6,
        rows=isolated_rows,
        ready_count=10,
    )
    if isolated["real_spawn_batch_start_status"] != "satisfied":
        problems.append("isolated under-target fixture must satisfy the separate batch-start gate")
    if isolated["activation_status"] != "satisfied":
        problems.append("isolated under-target fixture must satisfy activation before Full Load Gate blocks")
    if isolated["full_load_gate_status"] != "refill_pending":
        problems.append("4/6 pool must fail closed in Full Load Gate after batch gate succeeds")
    if isolated["continuation_allowed"] is not False or isolated["effective_target_verified_at_checkpoint"] is not False:
        problems.append("under-target Full Load Gate must independently block continuation")
    if "file writes" not in isolated["blocked_actions"]:
        problems.append("under-target Full Load Gate must block implementation writes")
    if set(isolated["full_load_allowed_actions"]) != {
        "followup_task",
        "spawn_agent",
        "refresh-host-inventory",
        "record-dispatch-ack",
        "cleanup-or-reattach-stale",
        "record-downshift",
    }:
        problems.append("under-target Full Load Gate must expose refill-only actions")

    one_agent = active_pool("capacity-spoof", 1)

    def capacity_mismatch_verifier(claim: dict[str, Any]) -> dict[str, Any]:
        result = host_provenance_verifier(claim)
        result["full_load_checkpoint"]["host_capacity_snapshot"]["max_worker_slots"] = 4
        return result

    capacity_mismatch = evaluate_live(one_agent, capacity=1, verifier=capacity_mismatch_verifier)
    if capacity_mismatch["full_load_gate_status"] != "host_capacity_mismatch":
        problems.append("caller capacity smaller than trusted host capacity must fail closed")
    if capacity_mismatch["continuation_allowed"] is not False:
        problems.append("host capacity mismatch must never accept a fabricated 1/1 target")

    resume = evaluate_live(active_pool("resume", 3), capacity=4, phase="resume")
    if resume["full_load_gate_applicable"] is not True or resume["full_load_gate_status"] != "refill_pending":
        problems.append("resume 3/4 must enter Full Load Gate and remain refill_pending")
    if resume["continuation_allowed"] is not False:
        problems.append("resume cannot bypass pool saturation")

    def ownership_mismatch_verifier(claim: dict[str, Any]) -> dict[str, Any]:
        result = host_provenance_verifier(claim)
        result["full_load_checkpoint"]["ownership"]["slice_id"] = "slice-other"
        return result

    ownership_mismatch = evaluate_live(full_agents, capacity=4, verifier=ownership_mismatch_verifier)
    if ownership_mismatch["full_load_gate_status"] != "ownership_unverified":
        problems.append("cross-slice host checkpoint must be rejected")

    def mutate_current_ownership(inputs: dict[str, Any]) -> None:
        inputs.update(
            {
                "task_id": "task-current-other",
                "run_id": "run-current-other",
                "slice_id": "slice-current-other",
                "slice_contract_hash": "sha256:current-other",
                "lease_epoch": 99,
            }
        )

    stale_nested_ownership = evaluate_live(
        full_agents,
        capacity=4,
        mutate_inputs=mutate_current_ownership,
    )
    if stale_nested_ownership["full_load_gate_status"] != "ownership_unverified":
        problems.append("nested old-slice ownership must not override current top-level task/run/slice")

    def partial_host_set_verifier(claim: dict[str, Any]) -> dict[str, Any]:
        result = host_provenance_verifier(claim)
        result["full_load_checkpoint"]["active_assignments"] = result["full_load_checkpoint"]["active_assignments"][:-1]
        return result

    partial_host_set = evaluate_live(full_agents, capacity=4, verifier=partial_host_set_verifier)
    if partial_host_set["full_load_gate_status"] != "live_pool_unverified":
        problems.append("host verifier returning only 3/4 active assignments must fail closed")

    duplicate_runtime_agents = active_pool("duplicate-runtime", 4)
    duplicate_runtime_agents[1]["runtime_agent_id"] = duplicate_runtime_agents[0]["runtime_agent_id"]
    duplicate_runtime = evaluate_live(duplicate_runtime_agents, capacity=4)
    if duplicate_runtime["full_load_gate_status"] != "live_pool_unverified":
        problems.append("duplicate runtime identity must fail closed")

    duplicate_under_target_agents = active_pool("duplicate-under-target", 3)
    duplicate_under_target_agents[1]["runtime_agent_id"] = duplicate_under_target_agents[0]["runtime_agent_id"]
    duplicate_under_target = evaluate_live(duplicate_under_target_agents, capacity=4)
    if duplicate_under_target["full_load_gate_status"] != "live_pool_unverified":
        problems.append("invalid 3/4 inventory must not be downgraded to ordinary refill_pending")
    if {"followup_task", "spawn_agent"} & set(duplicate_under_target["full_load_allowed_actions"]):
        problems.append("invalid under-target inventory must not allow another dispatch")

    missing_inventory = evaluate_live(
        full_agents,
        capacity=4,
        mutate_inputs=lambda inputs: inputs["runtime_inventory"].update({"agent_ids": []}),
    )
    if missing_inventory["full_load_gate_status"] != "live_pool_unverified":
        problems.append("missing runtime inventory must fail closed")

    def missing_ack_verifier(claim: dict[str, Any]) -> dict[str, Any]:
        result = host_provenance_verifier(claim)
        del result["full_load_checkpoint"]["active_assignments"][0]["dispatch_ack_id"]
        return result

    missing_ack = evaluate_live(full_agents, capacity=4, verifier=missing_ack_verifier)
    if missing_ack["full_load_gate_status"] != "live_pool_unverified":
        problems.append("missing host dispatch ACK must fail closed")

    def negative_ack_verifier(claim: dict[str, Any]) -> dict[str, Any]:
        result = host_provenance_verifier(claim)
        result["full_load_checkpoint"]["active_assignments"][0]["dispatch_ack_epoch"] = -1
        return result

    negative_ack = evaluate_live(full_agents, capacity=4, verifier=negative_ack_verifier)
    if negative_ack["full_load_gate_status"] != "live_pool_unverified":
        problems.append("negative dispatch ACK epoch must fail closed")

    def duplicate_ack_verifier(claim: dict[str, Any]) -> dict[str, Any]:
        result = host_provenance_verifier(claim)
        for item in result["full_load_checkpoint"]["active_assignments"]:
            item["dispatch_ack_id"] = "ack-duplicate"
        return result

    duplicate_ack = evaluate_live(full_agents, capacity=4, verifier=duplicate_ack_verifier)
    if duplicate_ack["full_load_gate_status"] != "live_pool_unverified":
        problems.append("duplicate dispatch ACK identity must fail closed")

    def non_fresh_inventory_verifier(claim: dict[str, Any]) -> dict[str, Any]:
        result = host_provenance_verifier(claim)
        result["full_load_checkpoint"]["refill_chain"]["latest_post_dispatch_inventory_epoch"] = 9
        return result

    non_fresh_inventory = evaluate_live(full_agents, capacity=4, verifier=non_fresh_inventory_verifier)
    if non_fresh_inventory["full_load_gate_status"] != "refill_chain_unverified":
        problems.append("post-dispatch inventory epoch must strictly follow dispatch ACK epoch")

    def replayed_checkpoint_verifier(claim: dict[str, Any]) -> dict[str, Any]:
        result = host_provenance_verifier(claim)
        checkpoint = result["full_load_checkpoint"]
        checkpoint["host_capacity_snapshot"]["inventory_epoch"] = 1
        checkpoint["refill_chain"]["latest_post_dispatch_inventory_epoch"] = 1
        for item in checkpoint["active_assignments"]:
            item["dispatch_ack_epoch"] = 0
            item["observed_inventory_epoch"] = 1
        return result

    replayed_checkpoint = evaluate_live(full_agents, capacity=4, verifier=replayed_checkpoint_verifier)
    if replayed_checkpoint["full_load_gate_status"] != "stale_checkpoint":
        problems.append("inventory epoch older than the accepted watermark must be rejected as replay")

    def equal_watermark_verifier(claim: dict[str, Any]) -> dict[str, Any]:
        result = host_provenance_verifier(claim)
        checkpoint = result["full_load_checkpoint"]
        checkpoint["host_capacity_snapshot"]["inventory_epoch"] = 9
        checkpoint["refill_chain"]["latest_post_dispatch_inventory_epoch"] = 9
        for item in checkpoint["active_assignments"]:
            item["dispatch_ack_epoch"] = 8
            item["observed_inventory_epoch"] = 9
        return result

    equal_watermark = evaluate_live(full_agents, capacity=4, verifier=equal_watermark_verifier)
    if equal_watermark["full_load_gate_status"] != "stale_checkpoint":
        problems.append("inventory epoch equal to the accepted watermark must be rejected as replay")

    def nonce_mismatch_verifier(claim: dict[str, Any]) -> dict[str, Any]:
        result = host_provenance_verifier(claim)
        result["full_load_checkpoint"]["checkpoint_nonce"] = "nonce-other"
        return result

    nonce_mismatch = evaluate_live(full_agents, capacity=4, verifier=nonce_mismatch_verifier)
    if nonce_mismatch["full_load_gate_status"] != "stale_checkpoint":
        problems.append("checkpoint nonce mismatch must fail closed")

    def negative_terminal_head_verifier(claim: dict[str, Any]) -> dict[str, Any]:
        result = host_provenance_verifier(claim)
        chain = result["full_load_checkpoint"]["refill_chain"]
        chain["latest_terminal_event_seq"] = -1
        chain["latest_resolved_terminal_event_seq"] = -1
        return result

    negative_terminal_head = evaluate_live(full_agents, capacity=4, verifier=negative_terminal_head_verifier)
    if negative_terminal_head["full_load_gate_status"] != "refill_chain_unverified":
        problems.append("negative terminal/refill sequence head must fail closed")

    missing_verifier = evaluate_live(full_agents, capacity=4, verifier=None)
    if missing_verifier["full_load_gate_status"] != "host_capability_required":
        problems.append("missing trusted host verifier must fail closed")

    old_agent = full_agents[0]
    remaining = deepcopy(full_agents[1:])
    replacement = active_pool("replacement", 1)[0]
    event = terminal_event(old_agent, replacement)

    after_terminal = evaluate_live(
        remaining,
        capacity=4,
        terminal_events=[event],
        resolved_terminal_seq=0,
    )
    if after_terminal["full_load_gate_status"] != "refill_pending":
        problems.append("terminal event must immediately expose a refill deficit")

    stale_event = {
        **event,
        "event_type": "stale",
        "replacement_assignment_id": "",
        "resolution_action": "",
    }
    unresolved_stale = evaluate_live(
        remaining,
        capacity=4,
        terminal_events=[stale_event],
        resolved_terminal_seq=0,
    )
    if unresolved_stale["full_load_gate_status"] != "refill_chain_unverified":
        problems.append("unresolved stale assignment must block slot release")
    if set(unresolved_stale["full_load_allowed_actions"]) != {
        "cleanup-or-reattach-stale",
        "refresh-host-inventory",
    }:
        problems.append("unresolved stale may only allow cleanup/reattach and inventory refresh")

    false_reattach_event = {
        **stale_event,
        "resolution_action": "reattached",
    }
    false_reattach = evaluate_live(
        remaining,
        capacity=4,
        terminal_events=[false_reattach_event],
        resolved_terminal_seq=1,
    )
    if false_reattach["full_load_gate_status"] != "refill_chain_unverified":
        problems.append("stale reattach must be visible in current active inventory before refill")
    if {"followup_task", "spawn_agent"} & set(false_reattach["full_load_allowed_actions"]):
        problems.append("unverified stale reattach must not release a slot for dispatch")

    reattached_agent = full_agents[0]
    valid_reattach_event = {
        "event_seq": 1,
        "event_epoch": 8,
        "event_type": "stale",
        "assignment_id": reattached_agent["assignment_id"],
        "runtime_agent_id": reattached_agent["runtime_agent_id"],
        "work_unit_id": reattached_agent["work_unit_id"],
        "replacement_assignment_id": "",
        "resolution_action": "reattached",
        **DEFAULT_OWNERSHIP,
    }
    valid_reattach = evaluate_live(
        full_agents,
        capacity=4,
        terminal_events=[valid_reattach_event],
        resolved_terminal_seq=1,
    )
    if valid_reattach["full_load_gate_status"] != "satisfied":
        problems.append("stale reattach with exact identity and newer ACK must satisfy")

    late_reattach_event = {
        **valid_reattach_event,
        "event_epoch": 100,
    }
    late_reattach = evaluate_live(
        full_agents,
        capacity=4,
        terminal_events=[late_reattach_event],
        resolved_terminal_seq=1,
    )
    if late_reattach["full_load_gate_status"] != "refill_chain_unverified":
        problems.append("stale reattach must use an ACK newer than the stale event")

    mismatched_reattach_event = {
        **valid_reattach_event,
        "runtime_agent_id": "runtime-other",
        "work_unit_id": "work-other",
    }
    mismatched_reattach = evaluate_live(
        full_agents,
        capacity=4,
        terminal_events=[mismatched_reattach_event],
        resolved_terminal_seq=1,
    )
    if mismatched_reattach["full_load_gate_status"] != "refill_chain_unverified":
        problems.append("stale reattach event must match current runtime and work-unit identity")

    replacement_pool = [*remaining, replacement]
    pre_inventory = evaluate_live(
        replacement_pool,
        capacity=4,
        terminal_events=[event],
        resolved_terminal_seq=1,
        mutate_inputs=lambda inputs: inputs["runtime_inventory"].update(
            {"agent_ids": [item["runtime_agent_id"] for item in remaining]}
        ),
    )
    if pre_inventory["full_load_gate_status"] != "live_pool_unverified":
        problems.append("dispatch ACK without post-dispatch inventory must remain unverified")

    unresolved_chain = evaluate_live(
        replacement_pool,
        capacity=4,
        terminal_events=[event],
        resolved_terminal_seq=0,
    )
    if unresolved_chain["full_load_gate_status"] != "refill_chain_unverified":
        problems.append("restored 4/4 inventory must stay blocked until terminal chain is resolved")
    if unresolved_chain["effective_target_verified_at_checkpoint"] is not False:
        problems.append("unresolved terminal chain must not verify the effective target")
    if unresolved_chain["continuation_allowed"] is not False:
        problems.append("unresolved terminal chain must block continuation even with a full live pool")

    def missing_terminal_details_verifier(claim: dict[str, Any]) -> dict[str, Any]:
        result = host_provenance_verifier(claim)
        result["full_load_checkpoint"]["refill_chain"]["terminal_events"] = []
        return result

    missing_terminal_details = evaluate_live(
        replacement_pool,
        capacity=4,
        terminal_events=[event],
        resolved_terminal_seq=1,
        verifier=missing_terminal_details_verifier,
    )
    if missing_terminal_details["full_load_gate_status"] != "refill_chain_unverified":
        problems.append("nonzero terminal head must include host-confirmed terminal event details")

    recovered = evaluate_live(
        replacement_pool,
        capacity=4,
        terminal_events=[event],
        resolved_terminal_seq=1,
    )
    if recovered["full_load_gate_status"] != "satisfied" or recovered["continuation_allowed"] is not True:
        problems.append("terminal -> dispatch ACK -> refreshed inventory must restore 4/4 checkpoint")
    if old_agent["assignment_id"] in recovered["active_assignment_ids"]:
        problems.append("released assignment must not remain in recovered active pool")
    if replacement["assignment_id"] not in recovered["active_assignment_ids"]:
        problems.append("replacement assignment must be present in recovered active pool")

    status = "PASS" if not problems else "FAIL"
    print(f"{status} habit full-load gate selftest")
    print("problems:")
    print("\n".join(f"- {problem}" for problem in problems) if problems else "(none)")
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
