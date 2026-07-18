#!/usr/bin/env python3
"""Fail-closed validator for host-observed habit pool saturation checkpoints."""

from __future__ import annotations

from typing import Any


ENFORCED_PHASES = {
    "execution",
    "resume",
    "resume-preflight",
    "re-entry",
    "reentry",
    "takeover",
}
TRUSTED_VERIFIER_SOURCES = {
    "codex_host_runtime",
    "wuyong-runtime-foundation.host-bridge",
}
LIVE_STATUSES = {"active", "running", "working", "spawned", "inflight"}
TERMINAL_STATUSES = {"completed", "failed", "closed", "cancelled", "cleaned", "stale"}
REQUIRED_OWNERSHIP_FIELDS = (
    "task_id",
    "run_id",
    "slice_id",
    "slice_contract_hash",
    "lease_epoch",
)
REFILL_ONLY_ACTIONS = [
    "followup_task",
    "spawn_agent",
    "refresh-host-inventory",
    "record-dispatch-ack",
    "cleanup-or-reattach-stale",
    "record-downshift",
]
UNVERIFIED_ACTIONS = [
    "refresh-host-inventory",
    "cleanup-or-reattach-stale",
    "record-downshift",
]
STALE_ONLY_ACTIONS = [
    "cleanup-or-reattach-stale",
    "refresh-host-inventory",
]


def _text(value: Any) -> str:
    return str(value or "").strip()


def _integer(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _ownership(record: Any) -> dict[str, Any]:
    if not isinstance(record, dict):
        return {}
    return {
        field: (_integer(record.get(field)) if field == "lease_epoch" else _text(record.get(field)))
        for field in REQUIRED_OWNERSHIP_FIELDS
    }


def _assignment_claim(record: Any) -> dict[str, Any]:
    if not isinstance(record, dict):
        return {}
    return {
        "assignment_id": _text(record.get("assignment_id")),
        "runtime_agent_id": _text(record.get("runtime_agent_id") or record.get("spawn_call_id")),
        "work_unit_id": _text(record.get("work_unit_id")),
        "status": _text(record.get("status")).lower(),
        **_ownership(record),
    }


def _base_result(
    *,
    status: str,
    reason: str,
    applicable: bool,
    effective_target: int,
    current_active: int,
    verified_active: int,
    physical_zero_gap: bool = False,
) -> dict[str, Any]:
    gate_ok = status in {"satisfied", "not_applicable"}
    if gate_ok:
        allowed_actions: list[str] = []
    elif status == "refill_pending":
        allowed_actions = list(REFILL_ONLY_ACTIONS)
    elif "stale" in reason.lower():
        allowed_actions = list(STALE_ONLY_ACTIONS)
    else:
        allowed_actions = list(UNVERIFIED_ACTIONS)
    return {
        "full_load_gate_status": status,
        "full_load_gate_ok": gate_ok,
        "full_load_gate_applicable": applicable,
        "full_load_guarantee_scope": "host-observable scheduling checkpoints within effective target",
        "physical_always_full_guaranteed": bool(physical_zero_gap and status == "satisfied"),
        "effective_target_verified_at_checkpoint": status == "satisfied" and applicable,
        "full_load_gate_reason": reason,
        "full_load_effective_target_agent_count": effective_target,
        "full_load_current_active_agent_count": current_active,
        "full_load_verified_active_assignment_count": verified_active,
        "full_load_verified_active_runtime_count": verified_active,
        "full_load_blocks_non_refill_work": applicable and not gate_ok,
        "full_load_allowed_actions": allowed_actions,
    }


def validate_full_load_gate(
    concurrency_plan: dict[str, Any],
    provenance_validation: dict[str, Any],
    pool_validation: dict[str, Any],
    task_phase: str,
    concurrency_inputs: dict[str, Any],
) -> dict[str, Any]:
    """Validate an exact, fresh, host-mediated full-load checkpoint.

    This module deliberately cannot create host evidence. Missing host inventory,
    capacity, dispatch ACK, ownership, or terminal-chain evidence fails closed.
    """

    explicit_intent = bool(
        concurrency_plan.get("explicit_delegation_intent")
        or concurrency_plan.get("explicit_workflow_intent")
    )
    phase = _text(task_phase).lower()
    effective_target = max(0, _integer(concurrency_plan.get("effective_target_agent_count")) or 0)
    current_active = max(0, _integer(concurrency_plan.get("current_active_agent_count")) or 0)
    applicable = phase in ENFORCED_PHASES and explicit_intent and effective_target > 0
    continuous_refill = concurrency_plan.get("continuous_refill")
    if not isinstance(continuous_refill, dict):
        continuous_refill = {}
    dispatch_contract = continuous_refill.get("host_dispatch_contract")
    if not isinstance(dispatch_contract, dict):
        dispatch_contract = {}

    def result(status: str, reason: str, verified_active: int = 0, *, physical: bool = False) -> dict[str, Any]:
        return {
            **_base_result(
                status=status,
                reason=reason,
                applicable=applicable,
                effective_target=effective_target,
                current_active=current_active,
                verified_active=verified_active,
                physical_zero_gap=physical,
            ),
            "full_load_refill_status": _text(continuous_refill.get("status")) or "unknown",
            "full_load_host_action": _text(dispatch_contract.get("host_action")),
        }

    if not applicable:
        return result(
            "not_applicable",
            "full-load gate applies to execution/resume/re-entry/takeover with explicit delegation and a positive target",
        )

    if _text(concurrency_plan.get("host_delegation_capability")).lower() != "available":
        return result("host_capability_required", "trusted Codex host delegation capability is unavailable")

    checkpoint = provenance_validation.get("host_full_load_checkpoint")
    if not isinstance(checkpoint, dict):
        return result(
            "host_capability_required",
            "trusted host full-load checkpoint is required; caller counts and planner output are insufficient",
        )
    if (
        _text(checkpoint.get("status")).lower() != "verified"
        or _text(checkpoint.get("verifier_source")) not in TRUSTED_VERIFIER_SOURCES
        or not _text(checkpoint.get("checkpoint_id"))
    ):
        return result("host_capability_required", "host full-load checkpoint is untrusted or incomplete")
    expected_checkpoint_nonce = _text(concurrency_inputs.get("full_load_checkpoint_nonce"))
    if not expected_checkpoint_nonce or _text(checkpoint.get("checkpoint_nonce")) != expected_checkpoint_nonce:
        return result("stale_checkpoint", "host checkpoint nonce is missing or does not match the current gate request")

    expected_ownership = _ownership(concurrency_inputs.get("full_load_ownership"))
    current_ownership = _ownership(concurrency_inputs)
    observed_ownership = _ownership(checkpoint.get("ownership"))
    if any(expected_ownership.get(field) in {None, ""} for field in REQUIRED_OWNERSHIP_FIELDS):
        return result("ownership_unverified", "current task/run/slice ownership contract is incomplete")
    if _integer(expected_ownership.get("lease_epoch")) is None or int(expected_ownership["lease_epoch"]) < 0:
        return result("ownership_unverified", "current slice lease epoch must be a nonnegative integer")
    if current_ownership != expected_ownership:
        return result(
            "ownership_unverified",
            "full-load ownership does not match the authoritative current task/run/slice context",
        )
    if observed_ownership != expected_ownership:
        return result("ownership_unverified", "host checkpoint ownership does not match current task/run/slice")
    allowed_work_unit_ids = {
        _text(item)
        for item in (concurrency_inputs.get("full_load_ownership") or {}).get("allowed_work_unit_ids", [])
        if _text(item)
    }
    if not allowed_work_unit_ids:
        return result("ownership_unverified", "current slice has no host-verifiable allowed work-unit set")

    capacity = checkpoint.get("host_capacity_snapshot")
    if not isinstance(capacity, dict):
        return result("host_capability_required", "host capacity snapshot is missing")
    inventory_epoch = _integer(capacity.get("inventory_epoch"))
    observed_capacity = _integer(capacity.get("max_worker_slots"))
    resource_slots = concurrency_plan.get("resource_slots")
    planned_capacity = _integer(
        resource_slots.get("runtime_spawn_capacity") if isinstance(resource_slots, dict) else None
    )
    if (
        _text(capacity.get("status")).lower() != "verified"
        or not _text(capacity.get("snapshot_id"))
        or inventory_epoch is None
        or inventory_epoch < 0
        or observed_capacity is None
        or observed_capacity < 0
    ):
        return result("host_capability_required", "host capacity snapshot is incomplete or invalid")
    last_accepted_epoch = _integer(concurrency_inputs.get("last_accepted_full_load_inventory_epoch"))
    if last_accepted_epoch is None or last_accepted_epoch < 0 or inventory_epoch <= last_accepted_epoch:
        return result("stale_checkpoint", "host inventory epoch is not newer than the last accepted checkpoint")
    if planned_capacity is None or observed_capacity != planned_capacity:
        return result(
            "host_capacity_mismatch",
            "planner runtime capacity does not exactly match the trusted host capacity snapshot",
        )

    raw_observations = checkpoint.get("active_assignments")
    observations = raw_observations if isinstance(raw_observations, list) else []
    normalized = [_assignment_claim(item) for item in observations]
    assignment_ids = [item.get("assignment_id") for item in normalized if item.get("assignment_id")]
    runtime_ids = [item.get("runtime_agent_id") for item in normalized if item.get("runtime_agent_id")]
    work_unit_ids = [item.get("work_unit_id") for item in normalized if item.get("work_unit_id")]
    observation_problems: list[str] = []
    if len(observations) != current_active:
        observation_problems.append("host active assignment count differs from planner current_active")
    if len(assignment_ids) != len(set(assignment_ids)) or len(assignment_ids) != current_active:
        observation_problems.append("host active assignment identities are missing or duplicated")
    if len(runtime_ids) != len(set(runtime_ids)) or len(runtime_ids) != current_active:
        observation_problems.append("host active runtime identities are missing or duplicated")
    if len(work_unit_ids) != len(set(work_unit_ids)) or len(work_unit_ids) != current_active:
        observation_problems.append("host active work-unit identities are missing or duplicated")

    ack_ids: list[str] = []
    ack_epochs: list[int] = []
    for index, (raw, claim) in enumerate(zip(observations, normalized)):
        if claim.get("status") not in LIVE_STATUSES:
            observation_problems.append(f"active_assignments[{index}] is not live")
        if _ownership(claim) != expected_ownership:
            observation_problems.append(f"active_assignments[{index}] ownership mismatch")
        if claim.get("work_unit_id") not in allowed_work_unit_ids:
            observation_problems.append(f"active_assignments[{index}] work unit is outside current slice")
        ack_id = _text(raw.get("dispatch_ack_id")) if isinstance(raw, dict) else ""
        ack_epoch = _integer(raw.get("dispatch_ack_epoch")) if isinstance(raw, dict) else None
        observed_epoch = _integer(raw.get("observed_inventory_epoch")) if isinstance(raw, dict) else None
        if not ack_id or ack_epoch is None or ack_epoch < 0:
            observation_problems.append(f"active_assignments[{index}] lacks host dispatch ACK")
        else:
            ack_ids.append(ack_id)
            ack_epochs.append(ack_epoch)
        if observed_epoch != inventory_epoch:
            observation_problems.append(f"active_assignments[{index}] is absent from the current inventory epoch")
    if len(ack_ids) != len(set(ack_ids)):
        observation_problems.append("host dispatch ACK ids must be unique per active assignment")

    verified_claims = provenance_validation.get("host_verified_active_runtime_work_units")
    if not isinstance(verified_claims, list):
        verified_claims = []
    verified_by_assignment = {
        _assignment_claim(item).get("assignment_id"): _assignment_claim(item)
        for item in verified_claims
        if _assignment_claim(item).get("assignment_id")
    }
    observed_by_assignment = {
        item.get("assignment_id"): item for item in normalized if item.get("assignment_id")
    }
    raw_observed_by_assignment = {
        _text(item.get("assignment_id")): item
        for item in observations
        if isinstance(item, dict) and _text(item.get("assignment_id"))
    }
    if verified_by_assignment != observed_by_assignment:
        observation_problems.append("host checkpoint active set differs from trusted provenance active set")
    if not pool_validation.get("pool_continuity_ok") or not provenance_validation.get("active_agent_provenance_ok"):
        observation_problems.append("pool continuity or active provenance is not verified")

    verified_active = len(observed_by_assignment) if not observation_problems else 0
    if observation_problems:
        return result("live_pool_unverified", "; ".join(dict.fromkeys(observation_problems)))

    refill_chain = checkpoint.get("refill_chain")
    if not isinstance(refill_chain, dict):
        return result("refill_chain_unverified", "host terminal/refill chain is missing", verified_active)
    latest_terminal = _integer(refill_chain.get("latest_terminal_event_seq"))
    latest_resolved = _integer(refill_chain.get("latest_resolved_terminal_event_seq"))
    post_dispatch_epoch = _integer(refill_chain.get("latest_post_dispatch_inventory_epoch"))
    if (
        latest_terminal is None
        or latest_terminal < 0
        or latest_resolved is None
        or latest_resolved < 0
        or post_dispatch_epoch is None
        or post_dispatch_epoch < 0
    ):
        return result("refill_chain_unverified", "host terminal/refill sequence fields are incomplete or negative", verified_active)

    raw_terminal_events = refill_chain.get("terminal_events")
    terminal_events = raw_terminal_events if isinstance(raw_terminal_events, list) else []
    if latest_terminal > 0 and not terminal_events:
        return result("refill_chain_unverified", "terminal-event head lacks host-confirmed event details", verified_active)
    seen_sequences: set[int] = set()
    normalized_terminal_events: list[dict[str, Any]] = []
    for index, event in enumerate(terminal_events):
        if not isinstance(event, dict):
            return result("refill_chain_unverified", f"terminal_events[{index}] is invalid", verified_active)
        sequence = _integer(event.get("event_seq"))
        event_type = _text(event.get("event_type") or event.get("status")).lower()
        terminal_assignment_id = _text(event.get("assignment_id"))
        terminal_runtime_id = _text(event.get("runtime_agent_id") or event.get("spawn_call_id"))
        terminal_work_unit_id = _text(event.get("work_unit_id"))
        terminal_epoch = _integer(event.get("event_epoch"))
        replacement_id = _text(event.get("replacement_assignment_id"))
        resolution_action = _text(event.get("resolution_action")).lower()
        if (
            sequence is None
            or sequence <= 0
            or sequence in seen_sequences
            or event_type not in TERMINAL_STATUSES
            or not terminal_assignment_id
            or not terminal_runtime_id
            or not terminal_work_unit_id
            or terminal_epoch is None
            or terminal_epoch < 0
            or _ownership(event) != expected_ownership
        ):
            return result("refill_chain_unverified", f"terminal_events[{index}] is incomplete or duplicated", verified_active)
        seen_sequences.add(sequence)
        if event_type == "stale" and resolution_action not in {"reattached", "cleaned"}:
            return result("refill_chain_unverified", "stale does not release a slot before cleanup or reattach", verified_active)
        if (
            event_type == "stale"
            and resolution_action == "reattached"
            and terminal_assignment_id not in observed_by_assignment
        ):
            return result("refill_chain_unverified", "reattached stale assignment is absent from current inventory", verified_active)
        if event_type == "stale" and resolution_action == "reattached":
            reattached_claim = observed_by_assignment.get(terminal_assignment_id, {})
            reattached_ack_epoch = _integer(
                raw_observed_by_assignment.get(terminal_assignment_id, {}).get("dispatch_ack_epoch")
            )
            if (
                reattached_claim.get("runtime_agent_id") != terminal_runtime_id
                or reattached_claim.get("work_unit_id") != terminal_work_unit_id
                or reattached_ack_epoch is None
                or reattached_ack_epoch <= terminal_epoch
            ):
                return result(
                    "refill_chain_unverified",
                    "stale reattach identity or ACK ordering does not match the host event",
                    verified_active,
                )
        normalized_terminal_events.append(
            {
                "assignment_id": terminal_assignment_id,
                "event_epoch": terminal_epoch,
                "event_type": event_type,
                "replacement_assignment_id": replacement_id,
                "resolution_action": resolution_action,
                "runtime_agent_id": terminal_runtime_id,
                "work_unit_id": terminal_work_unit_id,
            }
        )
    if terminal_events and max(seen_sequences) != latest_terminal:
        return result("refill_chain_unverified", "terminal-event sequence does not match checkpoint head", verified_active)

    if current_active < effective_target:
        return result(
            "refill_pending",
            "host-observed live pool is below effective target; only refill actions may proceed",
            verified_active,
        )
    if current_active > effective_target:
        return result("live_pool_unverified", "host-observed live pool exceeds the effective target", verified_active)
    if latest_terminal != latest_resolved:
        return result("refill_chain_unverified", "a host terminal event has not completed dispatch ACK and inventory refresh", verified_active)
    if post_dispatch_epoch != inventory_epoch:
        return result("refill_chain_unverified", "post-dispatch inventory epoch is not the current host inventory epoch", verified_active)
    if ack_epochs and post_dispatch_epoch <= max(ack_epochs):
        return result("refill_chain_unverified", "post-dispatch inventory does not strictly follow every live assignment ACK", verified_active)

    for event in normalized_terminal_events:
        terminal_assignment_id = _text(event.get("assignment_id"))
        terminal_epoch = _integer(event.get("event_epoch"))
        event_type = _text(event.get("event_type"))
        replacement_id = _text(event.get("replacement_assignment_id"))
        resolution_action = _text(event.get("resolution_action"))
        if event_type == "stale" and resolution_action == "reattached":
            if terminal_assignment_id not in observed_by_assignment:
                return result("refill_chain_unverified", "reattached stale assignment is absent from current inventory", verified_active)
            continue
        if terminal_assignment_id in observed_by_assignment:
            return result("refill_chain_unverified", "terminal assignment is still counted as live", verified_active)
        if not replacement_id or replacement_id not in observed_by_assignment:
            return result("refill_chain_unverified", "terminal-event replacement is absent from current inventory", verified_active)
        replacement_ack_epoch = _integer(
            raw_observed_by_assignment.get(replacement_id, {}).get("dispatch_ack_epoch")
        )
        if replacement_ack_epoch is None or terminal_epoch is None or replacement_ack_epoch <= terminal_epoch:
            return result("refill_chain_unverified", "replacement dispatch ACK does not follow its terminal event", verified_active)

    return result(
        "satisfied",
        "trusted host capacity, ownership, dispatch ACK, inventory, and terminal chain prove the effective target",
        verified_active,
        physical=capacity.get("atomic_handoff_or_hot_standby_verified") is True,
    )
