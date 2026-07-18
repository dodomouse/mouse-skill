#!/usr/bin/env python3
"""Deterministic habit activation gate.

The gate turns habit activation claims into data that selftests and callers can
verify. Reading skill docs, doing wizard preflight, or reporting a partial
agent spawn is not enough to continue implementation work.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any, Callable
from habit_full_load_gate import ENFORCED_PHASES, validate_full_load_gate

from habit_concurrency import (
    CANONICAL_HABIT_SKILL,
    HABIT_PROFILE_POLICIES,
    habit_policy,
    habit_profile_for,
    legacy_habit_mode_for_profile,
    normalize_habit_mode,
    plan_adaptive_concurrency,
    resolve_habit_request,
)

HABIT_REENTRY_CLEANUP_FIELDS = [
    "cleanup_phase",
    "stale_managed_agent_ids",
    "current_run_agent_ids",
    "remaining_current_run_agent_ids",
    "agent_inventory_status",
    "inventory_source",
    "not_needed_requires_checked_inventory",
    "closed_agent_count",
    "remaining_agent_count",
    "cleanup_blockers",
    "completion_allowed",
    "respawn_required_before_next_slice",
]
ROLE_GROUPS = {
    "lite": {
        "primary_specialist": ("primary", "specialist", "investigation", "implementation", "analysis", "调查", "实现", "分析"),
        "independent_reviewer_or_verifier": ("reviewer", "verifier", "negative", "verification", "evidence gap", "审查", "验证", "证据"),
    },
    "full": {
        "planning_scope_boundary": ("planner", "planning", "scope", "boundary", "orchestrator", "规划", "边界", "范围"),
        "investigation_implementation": ("investigator", "investigation", "implementation", "codebase", "builder", "源码", "调查", "实现"),
        "verification_testing": ("verifier", "verification", "tester", "testing", "regression", "测试", "验证"),
        "review_evidence_integration": ("reviewer", "review", "evidence", "integration", "recorder", "docs", "审查", "证据", "集成", "记录"),
    },
    "ultra": {
        "orchestrator_scope": ("orchestrator", "scope", "规划", "范围"),
        "boundary_risk": ("boundary", "risk", "security", "边界", "风险"),
        "integration_synthesis": ("integration", "synthesis", "集成", "汇总"),
        "independent_verifier": ("independent verifier", "verifier", "verification", "独立复核", "验证"),
        "semantic_shard": ("semantic shard", "shard", "scope_glob", "分片"),
    },
}
TRUSTED_SPAWN_DRIVER_SOURCES = {
    "wuyong-runtime-foundation.spawn-driver",
}
TRUSTED_ACTIVE_AGENT_STATUSES = {"active", "inflight", "running", "working", "spawned"}
TRUSTED_SPAWN_RESULT_STATUSES = {"ok", "satisfied", "completed", "spawned"}
TRUSTED_AGENT_EVIDENCE_STATUSES = {"ok", "satisfied", "completed", "done", "passed", "success"}
OPTIONAL_ASSIGNMENT_OWNERSHIP_FIELDS = ("task_id", "run_id", "slice_id")
TRUSTED_RUNTIME_INVENTORY_SOURCES = {
    "host_runtime_inventory",
    "codex_host_runtime_inventory",
    "codexmgr_runtime_inventory",
}
TRUSTED_RUNTIME_INVENTORY_STATUSES = {"provided", "observed", "satisfied"}
TRUSTED_HOST_PROVENANCE_VERIFIER_SOURCES = {
    "codex_host_runtime",
    "wuyong-runtime-foundation.host-bridge",
}

BLOCKED_ACTIONS_WHEN_UNSATISFIED = [
    "source search for implementation",
    "shell/test/typecheck/build/browser execution",
    "file writes",
    "completed claim",
    "PASS claim",
]

PREFLIGHT_ALLOWED_ACTIONS = [
    "plan-only",
    "correction recall",
    "spawn_agent retry",
    "agent evidence confirmation",
    "request user choice",
]

BATCH_BLOCKED_ACTIONS_WHEN_PENDING = [
    "solo implementation while real spawn batch pending",
    "source search for implementation",
    "shell/test/typecheck/build/browser execution",
    "file writes",
    "completed claim",
    "PASS claim",
]

FULL_LOAD_BLOCKED_ACTIONS_WHEN_PENDING = [
    "source search for implementation",
    "shell/test/typecheck/build/browser execution",
    "file writes",
    "non-refill orchestration while live pool is below effective target",
    "completed claim",
    "PASS claim",
    "solo implementation while full-load gate is pending",
    "source search for implementation",
    "shell/test/typecheck/build/browser execution",
    "file writes",
    "completed claim",
    "PASS claim",
]


def resolve_requested_habit_mode(
    requested_mode: str,
    activation_text: str = "",
    inherited_habit_mode: str = "",
    same_task_continuation: bool = False,
    wizard_latched: bool = False,
) -> dict[str, Any]:
    """Resolve explicit and inherited habit mode triggers into a hard-gate mode."""

    requested_profile = ""
    if str(requested_mode or "").strip().lower() == CANONICAL_HABIT_SKILL:
        requested_profile = habit_profile_for(inherited_habit_mode)
    resolution = resolve_habit_request(
        requested_skill=requested_mode,
        requested_profile=requested_profile,
        activation_text=activation_text,
        task_context={
            "inherited_habit_mode": inherited_habit_mode,
            "same_task_continuation": same_task_continuation,
            "wizard_latched": wizard_latched,
        },
    )
    if not requested_mode and not activation_text:
        inherited_profile = habit_profile_for(inherited_habit_mode)
        if inherited_profile and (same_task_continuation or wizard_latched):
            resolution = resolve_habit_request(
                requested_skill=legacy_habit_mode_for_profile(inherited_profile),
                activation_text="",
                task_context={},
            )
            resolution["activation_source"] = "inherited"
            resolution["profile_resolution_source"] = "inherited_same_task"
    resolved_mode = resolution["habit_mode"]
    resolved_profile = resolution["habit_profile"]
    source = resolution["profile_resolution_source"]

    explicit_full = resolved_profile == "full" and resolution["activation_source"] in {"explicit-skill", "explicit-profile"}
    inherited_full = (
        habit_profile_for(inherited_habit_mode) == "full"
        and resolved_profile == "full"
        and (same_task_continuation or wizard_latched)
    )
    return {
        "requested_mode": resolved_mode,
        "canonical_habit_skill": resolution["canonical_habit_skill"],
        "habit_profile": resolved_profile,
        "requested_skill": resolution["requested_skill"],
        "legacy_alias_used": resolution["legacy_alias_used"],
        "mode_resolution_source": source,
        "activation_source": resolution["activation_source"],
        "explicit_habit_full_request": explicit_full,
        "inherited_full_mode_required": inherited_full,
        "same_task_continuation": bool(same_task_continuation),
        "wizard_latched": bool(wizard_latched),
    }


def _evidence_items(agent_evidence: Any) -> list[Any]:
    if agent_evidence is None:
        return []
    if isinstance(agent_evidence, list):
        return [item for item in agent_evidence if item]
    if isinstance(agent_evidence, dict):
        return [item for item in agent_evidence.values() if item] if "agents" not in agent_evidence else _evidence_items(agent_evidence.get("agents"))
    return []


def _activation_status(
    *,
    count_ok: bool,
    evidence_ok: bool,
    spawn_status_ok: bool,
    cleanup_ok: bool,
    spawned_agent_count: int,
) -> str:
    if count_ok and evidence_ok and spawn_status_ok and cleanup_ok:
        return "satisfied"
    if spawned_agent_count > 0:
        return "partial"
    return "blocked"


def _runtime_id(item: dict[str, Any], *, allow_legacy: bool = False) -> str:
    """Return a dispatch identity, with explicit v1 fallback when requested."""
    assignment_id = str(item.get("assignment_id") or "").strip()
    if assignment_id or not allow_legacy:
        return assignment_id
    return _runtime_thread_id(item)


def _runtime_thread_id(item: dict[str, Any]) -> str:
    """Return the real host runtime thread identity, never an assignment-only id."""
    return str(
        item.get("runtime_agent_id")
        or item.get("spawn_call_id")
        or item.get("agent_id")
        or item.get("spawn_call_id_or_runtime_agent_id")
        or ""
    ).strip()


def _legacy_agent_evidence_requested(inputs: dict[str, Any]) -> bool:
    raw = inputs.get("agent_evidence_schema_version")
    if isinstance(raw, bool):
        return False
    if isinstance(raw, int):
        return raw == 1
    return str(raw or "").strip().lower() in {"1", "legacy"}


def _evidence_links(item: dict[str, Any]) -> list[Any]:
    value = item.get("evidence_links")
    if isinstance(value, list):
        return [link for link in value if str(link).strip()]
    return []


def _role_matches(role: str, markers: tuple[str, ...]) -> bool:
    normalized_role = role.lower()
    return any(marker.lower() in normalized_role for marker in markers)


def _validate_role_coverage(role_items: list[tuple[int, str]], requested_profile: str) -> dict[str, Any]:
    groups = ROLE_GROUPS.get(requested_profile, {})
    candidates: dict[str, list[int]] = {}
    for group, markers in groups.items():
        candidates[group] = [index for index, role in role_items if _role_matches(role, markers)]

    missing = [group for group, indexes in candidates.items() if not indexes]
    assignment: dict[str, int] = {}
    if not groups:
        distinct_ok = True
    elif missing:
        distinct_ok = False
    else:
        ordered_groups = sorted(groups, key=lambda group: (len(candidates[group]), group))
        assigned_indexes: set[int] = set()

        def assign(group_index: int) -> bool:
            if group_index >= len(ordered_groups):
                return True
            group = ordered_groups[group_index]
            for agent_index in candidates[group]:
                if agent_index in assigned_indexes:
                    continue
                assigned_indexes.add(agent_index)
                assignment[group] = agent_index
                if assign(group_index + 1):
                    return True
                assigned_indexes.remove(agent_index)
                assignment.pop(group, None)
            return False

        distinct_ok = assign(0)

    if not distinct_ok and not missing:
        assignment = {}
    insufficient_distinct_groups = [] if distinct_ok or missing else list(groups)
    return {
        "missing_role_groups": missing,
        "role_group_candidates": candidates,
        "role_group_assignment": assignment,
        "role_group_distinct_agent_indexes": sorted(set(assignment.values())),
        "role_group_distinct_agent_count": len(set(assignment.values())),
        "required_distinct_role_agent_count": len(groups),
        "role_group_distinct_coverage_ok": distinct_ok,
        "insufficient_distinct_role_groups": insufficient_distinct_groups,
    }


def _validate_ultra_semantic_shards(evidence: list[Any]) -> tuple[list[str], bool, bool]:
    semantic_scopes: list[str] = []
    has_integration = False
    has_independent_verifier = False
    for item in evidence:
        if not isinstance(item, dict):
            continue
        role = str(item.get("role") or "").lower()
        scope = str(item.get("scope") or item.get("scope_key") or "").strip()
        if "semantic" in role or "shard" in role or "分片" in role:
            if scope:
                semantic_scopes.append(scope)
        if ("integration" in role or "synthesis" in role or "集成" in role or "汇总" in role):
            has_integration = True
        if ("independent verifier" in role or "independent verification" in role or "独立复核" in role):
            has_independent_verifier = True
    return sorted(set(semantic_scopes)), has_integration, has_independent_verifier


def _validate_agent_evidence(
    evidence: list[Any],
    requested_mode: str,
    requested_profile: str,
    *,
    legacy_agent_evidence: bool = False,
) -> dict[str, Any]:
    problems: list[str] = []
    roles: list[str] = []
    role_items: list[tuple[int, str]] = []
    assignment_ids: list[str] = []
    delegation_ids: list[str] = []
    runtime_thread_ids: list[str] = []
    missing_assignment_id_indexes: list[int] = []
    legacy_runtime_fallback_indexes: list[int] = []
    work_unit_ids: list[str] = []
    scope_keys: list[str] = []
    for index, item in enumerate(evidence):
        if not isinstance(item, dict):
            problems.append(f"agent_evidence[{index}] must be an object")
            continue
        role = str(item.get("role") or "").strip()
        status = str(item.get("status") or "").strip()
        one_line_result = str(item.get("one_line_result") or "").strip()
        assignment_id = _runtime_id(item)
        runtime_thread_id = _runtime_thread_id(item)
        delegation_id = assignment_id or (runtime_thread_id if legacy_agent_evidence else "")
        scope = str(item.get("scope") or "").strip()
        scope_key = str(item.get("scope_key") or scope).strip()
        work_unit_id = str(item.get("work_unit_id") or "").strip()
        if not role:
            problems.append(f"agent_evidence[{index}] missing role")
        else:
            roles.append(role)
            role_items.append((index, role))
        if not assignment_id:
            missing_assignment_id_indexes.append(index)
            if legacy_agent_evidence and runtime_thread_id:
                legacy_runtime_fallback_indexes.append(index)
            else:
                problems.append(f"agent_evidence[{index}] missing assignment_id")
        else:
            assignment_ids.append(assignment_id)
        if delegation_id:
            delegation_ids.append(delegation_id)
        if not runtime_thread_id:
            problems.append(f"agent_evidence[{index}] assignment_id requires real runtime_agent_id or spawn_call_id")
        else:
            runtime_thread_ids.append(runtime_thread_id)
        if not status:
            problems.append(f"agent_evidence[{index}] missing status")
        elif status.lower() not in TRUSTED_AGENT_EVIDENCE_STATUSES:
            problems.append(f"agent_evidence[{index}] status is not completed")
        if not one_line_result:
            problems.append(f"agent_evidence[{index}] missing one_line_result")
        if not scope:
            problems.append(f"agent_evidence[{index}] missing scope")
        if not work_unit_id:
            problems.append(f"agent_evidence[{index}] missing work_unit_id")
        else:
            work_unit_ids.append(work_unit_id)
        if scope_key:
            scope_keys.append(scope_key)
        if requested_profile in {"full", "ultra"} and not _evidence_links(item):
            problems.append(f"agent_evidence[{index}] missing evidence_links")

    role_coverage: dict[str, Any] = {
        "missing_role_groups": [],
        "role_group_candidates": {},
        "role_group_assignment": {},
        "role_group_distinct_agent_indexes": [],
        "role_group_distinct_agent_count": 0,
        "required_distinct_role_agent_count": 0,
        "role_group_distinct_coverage_ok": True,
        "insufficient_distinct_role_groups": [],
    }
    duplicate_assignment_ids = sorted(
        {assignment_id for assignment_id in assignment_ids if assignment_ids.count(assignment_id) > 1}
    )
    duplicate_delegation_ids = sorted(
        {delegation_id for delegation_id in delegation_ids if delegation_ids.count(delegation_id) > 1}
    )
    reused_runtime_thread_ids = sorted(
        {runtime_id for runtime_id in runtime_thread_ids if runtime_thread_ids.count(runtime_id) > 1}
    )
    duplicate_work_unit_ids = sorted({work_unit_id for work_unit_id in work_unit_ids if work_unit_ids.count(work_unit_id) > 1})
    duplicate_scope_keys = sorted({scope_key for scope_key in scope_keys if scope_keys.count(scope_key) > 1})
    if duplicate_assignment_ids:
        problems.append("agent_evidence assignment_id values must be unique")
    if duplicate_delegation_ids and not duplicate_assignment_ids:
        problems.append("agent_evidence delegation ids must be unique")
    if legacy_agent_evidence and reused_runtime_thread_ids:
        problems.append("legacy agent_evidence runtime ids must be unique within one run")
    if duplicate_work_unit_ids:
        problems.append("agent_evidence work_unit_id values must be unique")
    if duplicate_scope_keys:
        problems.append("agent_evidence active scope_key values must be unique")
    if requested_profile in ROLE_GROUPS:
        role_coverage = _validate_role_coverage(role_items, requested_profile)
        missing_role_groups = role_coverage["missing_role_groups"]
        if missing_role_groups:
            problems.append(f"{requested_profile} agent_evidence missing complementary role groups")
        if role_coverage["insufficient_distinct_role_groups"]:
            problems.append(f"{requested_profile} role groups must be covered by distinct agent evidence items")
    ultra_semantic_scopes: list[str] = []
    ultra_has_integration = True
    ultra_has_independent_verifier = True
    if requested_profile == "ultra":
        ultra_semantic_scopes, ultra_has_integration, ultra_has_independent_verifier = _validate_ultra_semantic_shards(evidence)
        if len(ultra_semantic_scopes) < 4:
            problems.append("ultra mode requires at least 4 distinct semantic shard scopes")
        if not ultra_has_integration:
            problems.append("ultra mode requires Integration / Synthesis role")
        if not ultra_has_independent_verifier:
            problems.append("ultra mode requires Independent Verifier role")

    return {
        "agent_evidence_structure_ok": not problems,
        "agent_evidence_problems": problems,
        "agent_evidence_schema_version": "legacy" if legacy_agent_evidence else "2",
        "legacy_agent_evidence": legacy_agent_evidence,
        "legacy_runtime_fallback_indexes": legacy_runtime_fallback_indexes,
        "agent_evidence_roles": roles,
        "agent_evidence_runtime_ids": runtime_thread_ids,
        "agent_evidence_delegation_ids": delegation_ids,
        "agent_evidence_runtime_thread_ids": runtime_thread_ids,
        "agent_evidence_work_unit_ids": work_unit_ids,
        "agent_evidence_scope_keys": scope_keys,
        "missing_assignment_id_indexes": missing_assignment_id_indexes,
        "duplicate_assignment_ids": duplicate_assignment_ids,
        "duplicate_runtime_ids": reused_runtime_thread_ids if legacy_agent_evidence else duplicate_assignment_ids,
        "reused_runtime_thread_ids": reused_runtime_thread_ids,
        "duplicate_work_unit_ids": duplicate_work_unit_ids,
        "duplicate_scope_keys": duplicate_scope_keys,
        "independent_agent_identity_ok": (
            bool(delegation_ids)
            and not duplicate_delegation_ids
            and not (legacy_agent_evidence and reused_runtime_thread_ids)
            and len(delegation_ids) == len(evidence)
            and len(runtime_thread_ids) == len(evidence)
        ),
        "missing_role_groups": role_coverage["missing_role_groups"],
        "full_missing_role_groups": role_coverage["missing_role_groups"] if requested_profile == "full" else [],
        "ultra_missing_role_groups": role_coverage["missing_role_groups"] if requested_profile == "ultra" else [],
        "role_group_candidates": role_coverage["role_group_candidates"],
        "role_group_assignment": role_coverage["role_group_assignment"],
        "role_group_distinct_agent_indexes": role_coverage["role_group_distinct_agent_indexes"],
        "role_group_distinct_agent_count": role_coverage["role_group_distinct_agent_count"],
        "required_distinct_role_agent_count": role_coverage["required_distinct_role_agent_count"],
        "role_group_distinct_coverage_ok": role_coverage["role_group_distinct_coverage_ok"],
        "insufficient_distinct_role_groups": role_coverage["insufficient_distinct_role_groups"],
        "ultra_semantic_shard_scopes": ultra_semantic_scopes,
        "ultra_has_integration": ultra_has_integration,
        "ultra_has_independent_verifier": ultra_has_independent_verifier,
    }


def _validate_agent_evidence_provenance(
    evidence: list[Any],
    concurrency_inputs: dict[str, Any],
    provenance_verifier: Callable[[dict[str, Any]], dict[str, Any]] | None,
    *,
    legacy_agent_evidence: bool = False,
) -> dict[str, Any]:
    problems: list[str] = []

    def normalized_claim(item: dict[str, Any], *, allow_legacy: bool = False) -> dict[str, str]:
        claim = {
            "assignment_id": _runtime_id(item, allow_legacy=allow_legacy),
            "runtime_agent_id": _runtime_thread_id(item),
            "work_unit_id": str(item.get("work_unit_id") or "").strip(),
            "status": str(item.get("status") or "").strip().lower(),
        }
        for field in ("task_id", "run_id", "slice_id", "wave_id", "slice_contract_hash", "lease_epoch"):
            value = str(item.get(field) or "").strip()
            if value:
                claim[field] = value
        return claim

    evidence_by_id: dict[str, dict[str, Any]] = {}
    for item in evidence:
        if not isinstance(item, dict):
            continue
        runtime_id = _runtime_id(item, allow_legacy=legacy_agent_evidence)
        if runtime_id:
            evidence_by_id[runtime_id] = item

    active_by_id: dict[str, dict[str, Any]] = {}
    raw_active_agents = concurrency_inputs.get("active_agents")
    active_agents = raw_active_agents if isinstance(raw_active_agents, list) else []
    for index, item in enumerate(active_agents):
        if not isinstance(item, dict):
            problems.append(f"active_agents[{index}] must be an object for provenance validation")
            continue
        assignment_id = _runtime_id(item)
        if not assignment_id:
            problems.append(f"active_agents[{index}] missing assignment_id for provenance validation")
            continue
        if assignment_id in active_by_id:
            problems.append("active agent provenance assignment ids must be unique")
            continue
        active_by_id[assignment_id] = item

    raw_spawn_results = concurrency_inputs.get("spawn_driver_results")
    if isinstance(raw_spawn_results, dict):
        raw_spawn_results = raw_spawn_results.get("results") or raw_spawn_results.get("spawn_results") or []
    spawn_results = raw_spawn_results if isinstance(raw_spawn_results, list) else []
    default_spawn_source = str(concurrency_inputs.get("spawn_driver_provenance_source") or "").strip()
    trusted_spawn_by_id: dict[str, dict[str, Any]] = {}
    for index, item in enumerate(spawn_results):
        if not isinstance(item, dict):
            problems.append(f"spawn_driver_results[{index}] must be an object")
            continue
        runtime_id = _runtime_id(item, allow_legacy=legacy_agent_evidence)
        runtime_thread_id = _runtime_thread_id(item)
        status = str(item.get("status") or "").strip().lower()
        source = str(item.get("provenance_source") or default_spawn_source).strip()
        if not runtime_id or not runtime_thread_id:
            identity_requirement = "runtime_agent_id or spawn_call_id" if legacy_agent_evidence else "assignment identity plus runtime_agent_id or spawn_call_id"
            problems.append(f"spawn_driver_results[{index}] requires {identity_requirement}")
            continue
        if source not in TRUSTED_SPAWN_DRIVER_SOURCES:
            problems.append(f"spawn_driver_results[{index}] missing trusted spawn-driver provenance")
            continue
        if status not in TRUSTED_SPAWN_RESULT_STATUSES:
            problems.append(f"spawn_driver_results[{index}] status is not satisfied")
            continue
        if runtime_id in trusted_spawn_by_id:
            problems.append("spawn_driver_results delegation ids must be unique")
            continue
        trusted_spawn_by_id[runtime_id] = item

    runtime_inventory = concurrency_inputs.get("runtime_inventory")
    if not isinstance(runtime_inventory, dict):
        runtime_inventory = {}
    inventory_source = str(runtime_inventory.get("source") or runtime_inventory.get("inventory_source") or "").strip()
    inventory_status = str(runtime_inventory.get("status") or runtime_inventory.get("agent_inventory_status") or "").strip().lower()
    raw_inventory_agents = runtime_inventory.get("agent_ids")
    if not isinstance(raw_inventory_agents, list):
        raw_inventory_agents = runtime_inventory.get("agents") if isinstance(runtime_inventory.get("agents"), list) else []
    inventory_ids: set[str] = set()
    for item in raw_inventory_agents:
        runtime_thread_id = _runtime_thread_id(item) if isinstance(item, dict) else str(item or "").strip()
        if runtime_thread_id:
            inventory_ids.add(runtime_thread_id)

    evidence_ids = set(evidence_by_id)
    active_ids = set(active_by_id)
    overlapping_completed_active_ids = sorted(evidence_ids & active_ids)
    if overlapping_completed_active_ids:
        problems.append("assignment ids cannot be both completed evidence and live active assignments")
    claimed_assignment_ids = evidence_ids | active_ids
    evidence_runtime_ids = {
        _runtime_thread_id(item)
        for item in evidence_by_id.values()
        if _runtime_thread_id(item)
    }
    active_runtime_ids = {
        _runtime_thread_id(item)
        for item in active_by_id.values()
        if _runtime_thread_id(item)
    }
    if claimed_assignment_ids and not spawn_results:
        problems.append("trusted spawn-driver results are required for agent and active assignment evidence")
    if claimed_assignment_ids and inventory_source not in TRUSTED_RUNTIME_INVENTORY_SOURCES:
        problems.append("trusted runtime inventory source is required for agent and active assignment evidence")
    if claimed_assignment_ids and inventory_status not in TRUSTED_RUNTIME_INVENTORY_STATUSES:
        problems.append("runtime inventory status must show an observed inventory")

    missing_spawn_ids = sorted(evidence_ids - set(trusted_spawn_by_id))
    active_missing_spawn_ids = sorted(active_ids - set(trusted_spawn_by_id))
    unclaimed_spawn_ids = sorted(set(trusted_spawn_by_id) - claimed_assignment_ids)
    missing_inventory_ids = sorted(evidence_runtime_ids - inventory_ids)
    active_missing_inventory_ids = sorted(active_runtime_ids - inventory_ids)
    if missing_spawn_ids:
        problems.append("agent evidence ids are missing from trusted spawn-driver results")
    if active_missing_spawn_ids:
        problems.append("active assignment ids are missing from trusted spawn-driver results")
    if unclaimed_spawn_ids:
        problems.append("trusted spawn-driver results contain assignment ids not claimed by completed or active evidence")
    if missing_inventory_ids:
        problems.append("agent evidence ids are missing from runtime inventory")
    if active_missing_inventory_ids:
        problems.append("active assignment runtime ids are missing from runtime inventory")

    work_unit_mismatches: list[str] = []
    runtime_thread_mismatches: list[str] = []
    completed_ownership_mismatches: list[str] = []
    for runtime_id in sorted(evidence_ids & set(trusted_spawn_by_id)):
        evidence_claim = normalized_claim(
            evidence_by_id[runtime_id],
            allow_legacy=legacy_agent_evidence,
        )
        spawn_claim = normalized_claim(
            trusted_spawn_by_id[runtime_id],
            allow_legacy=legacy_agent_evidence,
        )
        if not spawn_claim["runtime_agent_id"] or spawn_claim["runtime_agent_id"] != evidence_claim["runtime_agent_id"]:
            runtime_thread_mismatches.append(runtime_id)
        if not spawn_claim["work_unit_id"] or spawn_claim["work_unit_id"] != evidence_claim["work_unit_id"]:
            work_unit_mismatches.append(runtime_id)
        ownership_fields = {
            field
            for field in ("task_id", "run_id", "slice_id", "wave_id", "slice_contract_hash", "lease_epoch")
            if field in evidence_claim or field in spawn_claim
        }
        if any(evidence_claim.get(field, "") != spawn_claim.get(field, "") for field in ownership_fields):
            completed_ownership_mismatches.append(runtime_id)
    if work_unit_mismatches:
        problems.append("agent evidence work_unit_id does not match trusted spawn-driver result")
    if runtime_thread_mismatches:
        problems.append("agent evidence runtime thread does not match trusted spawn-driver result")
    if completed_ownership_mismatches:
        problems.append("completed evidence ownership fields do not match trusted spawn-driver result")

    active_work_unit_mismatches: list[str] = []
    active_runtime_thread_mismatches: list[str] = []
    active_ownership_mismatches: list[str] = []
    for assignment_id in sorted(active_ids & set(trusted_spawn_by_id)):
        active_claim = normalized_claim(active_by_id[assignment_id])
        spawn_claim = normalized_claim(trusted_spawn_by_id[assignment_id])
        if not spawn_claim["runtime_agent_id"] or spawn_claim["runtime_agent_id"] != active_claim["runtime_agent_id"]:
            active_runtime_thread_mismatches.append(assignment_id)
        if not spawn_claim["work_unit_id"] or spawn_claim["work_unit_id"] != active_claim["work_unit_id"]:
            active_work_unit_mismatches.append(assignment_id)
        ownership_fields = {
            field
            for field in ("task_id", "run_id", "slice_id", "wave_id", "slice_contract_hash", "lease_epoch")
            if field in active_claim or field in spawn_claim
        }
        if any(active_claim.get(field, "") != spawn_claim.get(field, "") for field in ownership_fields):
            active_ownership_mismatches.append(assignment_id)
    if active_work_unit_mismatches:
        problems.append("active assignment work_unit_id does not match trusted spawn-driver result")
    if active_runtime_thread_mismatches:
        problems.append("active assignment runtime thread does not match trusted spawn-driver result")
    if active_ownership_mismatches:
        problems.append("active assignment ownership fields do not match trusted spawn-driver result")

    host_verifier_status = "not_required" if not claimed_assignment_ids else "required"
    host_verifier_source = ""
    host_verified_runtime_work_units: list[dict[str, str]] = []
    host_work_unit_mismatch_runtime_ids: list[str] = []
    host_status_mismatch_runtime_ids: list[str] = []
    host_runtime_thread_mismatch_ids: list[str] = []
    host_completed_ownership_mismatch_ids: list[str] = []
    host_verified_runtime_ids: list[str] = []
    host_verified_active_assignment_ids: list[str] = []
    host_verified_active_runtime_ids: list[str] = []
    host_verified_active_runtime_work_units: list[dict[str, str]] = []
    host_active_claim_mismatch_assignment_ids: list[str] = []
    host_full_load_checkpoint: dict[str, Any] = {}
    if claimed_assignment_ids and provenance_verifier is None:
        problems.append("trusted host provenance verifier is required; caller JSON attestation is insufficient")
    elif claimed_assignment_ids:
        expected_completed_claims = [
            normalized_claim(evidence_by_id[runtime_id], allow_legacy=legacy_agent_evidence)
            for runtime_id in sorted(evidence_ids)
        ]
        expected_active_claims = [
            normalized_claim(active_by_id[assignment_id])
            for assignment_id in sorted(active_ids)
        ]
        claim = {
            "evidence": [item for item in evidence if isinstance(item, dict)],
            "active_agents": [item for item in active_agents if isinstance(item, dict)],
            "spawn_driver_results": spawn_results,
            "runtime_inventory": runtime_inventory,
            "full_load_ownership": concurrency_inputs.get("full_load_ownership"),
            "full_load_checkpoint_nonce": concurrency_inputs.get("full_load_checkpoint_nonce"),
            "last_accepted_full_load_inventory_epoch": concurrency_inputs.get("last_accepted_full_load_inventory_epoch"),
            "runtime_spawn_capacity": concurrency_inputs.get("runtime_spawn_capacity"),
            "agent_terminal_events": concurrency_inputs.get("agent_terminal_events", []),
            "full_load_refill_chain": concurrency_inputs.get("full_load_refill_chain", {}),
            "expected_assignment_ids": sorted(
                _runtime_id(item)
                for item in evidence_by_id.values()
                if _runtime_id(item)
            ),
            "expected_delegation_ids": sorted(evidence_ids),
            "expected_runtime_ids": sorted(evidence_runtime_ids),
            "expected_work_unit_ids": sorted(
                str(item.get("work_unit_id") or "")
                for item in evidence_by_id.values()
                if str(item.get("work_unit_id") or "").strip()
            ),
            "expected_runtime_work_units": expected_completed_claims,
            "expected_active_assignment_ids": sorted(active_ids),
            "expected_active_runtime_ids": sorted(active_runtime_ids),
            "expected_active_runtime_work_units": expected_active_claims,
        }
        try:
            host_result = provenance_verifier(claim) if provenance_verifier is not None else {}
        except Exception as exc:  # noqa: BLE001 - trust adapter boundary must fail closed.
            host_result = {}
            host_verifier_status = "error"
            problems.append(f"host provenance verifier failed closed: {type(exc).__name__}")
        if isinstance(host_result, dict):
            host_contract_problems: list[str] = []
            host_status = str(host_result.get("status") or "").strip().lower()
            host_verifier_source = str(host_result.get("verifier_source") or "").strip()
            raw_matched = host_result.get("matched_runtime_ids")
            raw_full_load_checkpoint = host_result.get("full_load_checkpoint")
            if isinstance(raw_full_load_checkpoint, dict):
                host_full_load_checkpoint = raw_full_load_checkpoint
            if evidence_by_id:
                if isinstance(raw_matched, list):
                    host_verified_runtime_ids = sorted(str(item).strip() for item in raw_matched if str(item).strip())
                else:
                    host_contract_problems.append("host provenance verifier missing matched_runtime_ids")

            raw_runtime_work_units = host_result.get("matched_runtime_work_units")
            host_claims_by_id: dict[str, dict[str, str]] = {}
            if evidence_by_id and not isinstance(raw_runtime_work_units, list):
                host_contract_problems.append("host provenance verifier missing matched_runtime_work_units")
            else:
                for index, raw_claim in enumerate(raw_runtime_work_units or []):
                    if not isinstance(raw_claim, dict):
                        host_contract_problems.append(
                            f"host matched_runtime_work_units[{index}] must be an object"
                        )
                        continue
                    runtime_id = _runtime_id(raw_claim, allow_legacy=legacy_agent_evidence)
                    work_unit_id = str(raw_claim.get("work_unit_id") or "").strip()
                    runtime_status = str(raw_claim.get("status") or "").strip().lower()
                    if not runtime_id or not work_unit_id or not runtime_status:
                        identity_requirement = "runtime_agent_id or spawn_call_id" if legacy_agent_evidence else "assignment_id plus runtime_agent_id or spawn_call_id"
                        host_contract_problems.append(
                            f"host matched_runtime_work_units[{index}] requires {identity_requirement}, work_unit_id, and status"
                        )
                        continue
                    if runtime_id in host_claims_by_id:
                        host_contract_problems.append("host matched runtime ids must be unique")
                        continue
                    host_claims_by_id[runtime_id] = normalized_claim(
                        raw_claim,
                        allow_legacy=legacy_agent_evidence,
                    )

            if evidence_by_id and set(host_verified_runtime_ids) != evidence_runtime_ids:
                host_contract_problems.append("host provenance verifier did not verify the exact evidence runtime ids")
            if evidence_by_id and set(host_claims_by_id) != evidence_ids:
                host_contract_problems.append("host provenance verifier did not return exact runtime work-unit claims")

            for runtime_id in sorted(evidence_ids & set(host_claims_by_id)):
                evidence_claim = normalized_claim(
                    evidence_by_id[runtime_id],
                    allow_legacy=legacy_agent_evidence,
                )
                spawn_claim = normalized_claim(
                    trusted_spawn_by_id.get(runtime_id, {}),
                    allow_legacy=legacy_agent_evidence,
                )
                host_claim = host_claims_by_id[runtime_id]
                if host_claim["work_unit_id"] != evidence_claim["work_unit_id"] or host_claim["work_unit_id"] != spawn_claim["work_unit_id"]:
                    host_work_unit_mismatch_runtime_ids.append(runtime_id)
                if host_claim["runtime_agent_id"] != evidence_claim["runtime_agent_id"] or host_claim["runtime_agent_id"] != spawn_claim["runtime_agent_id"]:
                    host_runtime_thread_mismatch_ids.append(runtime_id)
                if (
                    evidence_claim["status"] not in TRUSTED_AGENT_EVIDENCE_STATUSES
                    or host_claim["status"] not in TRUSTED_AGENT_EVIDENCE_STATUSES
                    or host_claim["status"] != evidence_claim["status"]
                ):
                    host_status_mismatch_runtime_ids.append(runtime_id)
                ownership_fields = {
                    field
                    for field in ("task_id", "run_id", "slice_id", "wave_id", "slice_contract_hash", "lease_epoch")
                    if field in evidence_claim or field in spawn_claim or field in host_claim
                }
                if any(
                    host_claim.get(field, "") != evidence_claim.get(field, "")
                    or host_claim.get(field, "") != spawn_claim.get(field, "")
                    for field in ownership_fields
                ):
                    host_completed_ownership_mismatch_ids.append(runtime_id)

            if host_work_unit_mismatch_runtime_ids:
                host_contract_problems.append("host runtime work_unit_id does not match evidence and spawn result")
            if host_status_mismatch_runtime_ids:
                host_contract_problems.append("host runtime status does not exactly match completed evidence status")
            host_verified_runtime_work_units = [host_claims_by_id[key] for key in sorted(host_claims_by_id)]

            if host_runtime_thread_mismatch_ids:
                host_contract_problems.append("host runtime thread does not match evidence and spawn result")
            if host_completed_ownership_mismatch_ids:
                host_contract_problems.append(
                    "host completed ownership fields do not match evidence and spawn result"
                )

            raw_active_assignment_ids = host_result.get("matched_active_assignment_ids")
            raw_active_runtime_ids = host_result.get("matched_active_runtime_ids")
            raw_active_claims = host_result.get("matched_active_runtime_work_units")
            if active_by_id:
                if isinstance(raw_active_assignment_ids, list):
                    host_verified_active_assignment_ids = sorted(
                        str(item).strip() for item in raw_active_assignment_ids if str(item).strip()
                    )
                else:
                    host_contract_problems.append("host provenance verifier missing matched_active_assignment_ids")
                if isinstance(raw_active_runtime_ids, list):
                    host_verified_active_runtime_ids = sorted(
                        str(item).strip() for item in raw_active_runtime_ids if str(item).strip()
                    )
                else:
                    host_contract_problems.append("host provenance verifier missing matched_active_runtime_ids")

                host_active_claims_by_id: dict[str, dict[str, str]] = {}
                if not isinstance(raw_active_claims, list):
                    host_contract_problems.append("host provenance verifier missing matched_active_runtime_work_units")
                else:
                    for index, raw_claim in enumerate(raw_active_claims):
                        if not isinstance(raw_claim, dict):
                            host_contract_problems.append(
                                f"host matched_active_runtime_work_units[{index}] must be an object"
                            )
                            continue
                        normalized = normalized_claim(raw_claim)
                        assignment_id = normalized["assignment_id"]
                        if (
                            not assignment_id
                            or not normalized["runtime_agent_id"]
                            or not normalized["work_unit_id"]
                            or normalized["status"] not in TRUSTED_ACTIVE_AGENT_STATUSES
                        ):
                            host_contract_problems.append(
                                f"host matched_active_runtime_work_units[{index}] requires assignment_id, runtime identity, work_unit_id, and live status"
                            )
                            continue
                        if assignment_id in host_active_claims_by_id:
                            host_contract_problems.append("host matched active assignment ids must be unique")
                            continue
                        host_active_claims_by_id[assignment_id] = normalized

                if set(host_verified_active_assignment_ids) != active_ids:
                    host_contract_problems.append("host provenance verifier did not verify the exact active assignment ids")
                if set(host_verified_active_runtime_ids) != active_runtime_ids:
                    host_contract_problems.append("host provenance verifier did not verify the exact active runtime ids")
                if set(host_active_claims_by_id) != active_ids:
                    host_contract_problems.append("host provenance verifier did not return exact active runtime work-unit claims")

                expected_active_by_id = {
                    row["assignment_id"]: row for row in expected_active_claims
                }
                for assignment_id in sorted(active_ids & set(host_active_claims_by_id)):
                    if host_active_claims_by_id[assignment_id] != expected_active_by_id[assignment_id]:
                        host_active_claim_mismatch_assignment_ids.append(assignment_id)
                if host_active_claim_mismatch_assignment_ids:
                    host_contract_problems.append(
                        "host active assignment claims do not exactly match assignment, runtime, work, status, and ownership"
                    )
                host_verified_active_runtime_work_units = [
                    host_active_claims_by_id[key] for key in sorted(host_active_claims_by_id)
                ]

            if (
                host_status == "verified"
                and host_verifier_source in TRUSTED_HOST_PROVENANCE_VERIFIER_SOURCES
                and not host_contract_problems
            ):
                host_verifier_status = "verified"
            elif host_verifier_status != "error":
                host_verifier_status = "rejected"
                if host_status != "verified" or host_verifier_source not in TRUSTED_HOST_PROVENANCE_VERIFIER_SOURCES:
                    host_contract_problems.append("host provenance verifier did not return a trusted verified decision")
            problems.extend(host_contract_problems)
        elif host_verifier_status != "error":
            host_verifier_status = "rejected"
            problems.append("host provenance verifier returned an invalid result")

    return {
        "agent_evidence_provenance_ok": bool(evidence_by_id) and not problems,
        "active_agent_provenance_ok": bool(active_by_id) and not problems,
        "agent_evidence_provenance_problems": list(dict.fromkeys(problems)),
        "spawn_driver_provenance_source": default_spawn_source or (
            "wuyong-runtime-foundation.spawn-driver" if trusted_spawn_by_id else ""
        ),
        "runtime_inventory_source": inventory_source,
        "provenance_matched_runtime_ids": sorted(evidence_runtime_ids & inventory_ids),
        "provenance_missing_spawn_runtime_ids": missing_spawn_ids,
        "provenance_unclaimed_spawn_runtime_ids": unclaimed_spawn_ids,
        "provenance_missing_inventory_runtime_ids": missing_inventory_ids,
        "active_provenance_missing_spawn_assignment_ids": active_missing_spawn_ids,
        "active_provenance_completed_assignment_overlap_ids": overlapping_completed_active_ids,
        "active_provenance_missing_inventory_runtime_ids": active_missing_inventory_ids,
        "active_provenance_work_unit_mismatch_assignment_ids": active_work_unit_mismatches,
        "active_provenance_runtime_thread_mismatch_assignment_ids": active_runtime_thread_mismatches,
        "active_provenance_ownership_mismatch_assignment_ids": active_ownership_mismatches,
        "provenance_work_unit_mismatch_runtime_ids": work_unit_mismatches,
        "provenance_completed_ownership_mismatch_assignment_ids": completed_ownership_mismatches,
        "host_provenance_verifier_status": host_verifier_status,
        "host_provenance_verifier_source": host_verifier_source,
        "host_verified_runtime_ids": host_verified_runtime_ids,
        "host_verified_active_assignment_ids": host_verified_active_assignment_ids,
        "host_verified_active_runtime_ids": host_verified_active_runtime_ids,
        "host_verified_active_runtime_work_units": host_verified_active_runtime_work_units,
        "host_active_claim_mismatch_assignment_ids": host_active_claim_mismatch_assignment_ids,
        "provenance_runtime_thread_mismatch_ids": runtime_thread_mismatches,
        "host_full_load_checkpoint": host_full_load_checkpoint,
        "host_verified_runtime_work_units": host_verified_runtime_work_units,
        "host_work_unit_mismatch_runtime_ids": host_work_unit_mismatch_runtime_ids,
        "host_status_mismatch_runtime_ids": host_status_mismatch_runtime_ids,
        "host_runtime_thread_mismatch_ids": host_runtime_thread_mismatch_ids,
        "host_completed_ownership_mismatch_assignment_ids": host_completed_ownership_mismatch_ids,
    }


def _validate_pool_continuity(
    concurrency_plan: dict[str, Any],
    evidence_validation: dict[str, Any],
    task_phase: str,
    concurrency_inputs: dict[str, Any],
) -> dict[str, Any]:
    problems: list[str] = []
    record = concurrency_plan.get("active_agent_pool_record")
    if not isinstance(record, dict):
        record = {}
        if concurrency_plan.get("explicit_delegation_intent") or concurrency_plan.get("explicit_workflow_intent"):
            problems.append("active_agent_pool_record is required for explicit delegation or workflow intent")

    pool_status = str(concurrency_plan.get("pool_continuity_status") or record.get("pool_continuity_status") or "").strip()
    current_active = int(concurrency_plan.get("current_active_agent_count") or record.get("current_active_agent_count") or 0)
    explicit_intent = bool(
        concurrency_plan.get("explicit_delegation_intent")
        or concurrency_plan.get("explicit_workflow_intent")
    )
    live_active_pool_required = task_phase in ENFORCED_PHASES and explicit_intent and current_active > 0
    remaining_verifiers = int(record.get("remaining_readonly_verifier_units") or concurrency_plan.get("remaining_readonly_verifier_units") or 0)
    verifier_wave_required = bool(concurrency_plan.get("verifier_wave_required") or record.get("verifier_wave_required"))
    roles = [str(role).lower() for role in evidence_validation.get("agent_evidence_roles", [])]
    has_verifier_or_auditor_evidence = any("verifier" in role or "auditor" in role or "复核" in role or "审计" in role for role in roles)

    if current_active <= 1 and remaining_verifiers >= 2 and pool_status == "satisfied":
        problems.append("pool_continuity_status cannot be satisfied when active count drops to one with verifier backlog")
    if verifier_wave_required and not has_verifier_or_auditor_evidence:
        problems.append("verifier_wave_required needs verifier/auditor wave evidence before satisfied status")

    active_agents = record.get("active_agents", [])
    assignment_ids: list[str] = []
    runtime_ids: list[str] = []
    work_unit_ids: list[str] = []
    missing_assignment_id_indexes: list[int] = []
    if live_active_pool_required:
        if not isinstance(active_agents, list) or not active_agents:
            problems.append(
                "active_agent_pool_record.active_agents is required for explicit execution with current_active_agent_count > 0"
            )
        if not isinstance(active_agents, list) or len(active_agents) != current_active:
            problems.append(
                "active_agent_pool_record.active_agents count must match current_active_agent_count"
            )

    if isinstance(active_agents, list) and active_agents:
        for index, agent in enumerate(active_agents):
            if not isinstance(agent, dict):
                problems.append(f"active_agent_pool_record.active_agents[{index}] must be an object")
                continue
            runtime_id = str(agent.get("runtime_agent_id") or agent.get("spawn_call_id") or "").strip()
            assignment_id = str(agent.get("assignment_id") or "").strip()
            work_unit_id = str(agent.get("work_unit_id") or "").strip()
            status = str(agent.get("status") or "").strip().lower()
            links = agent.get("evidence_links") if isinstance(agent.get("evidence_links"), list) else []
            if not assignment_id:
                missing_assignment_id_indexes.append(index)
                problems.append(f"active_agent_pool_record.active_agents[{index}] missing assignment_id")
            else:
                assignment_ids.append(assignment_id)
            if not runtime_id:
                problems.append(f"active_agent_pool_record.active_agents[{index}] missing runtime_agent_id or spawn_call_id")
            else:
                runtime_ids.append(runtime_id)
            if not work_unit_id:
                problems.append(f"active_agent_pool_record.active_agents[{index}] missing work_unit_id")
            else:
                work_unit_ids.append(work_unit_id)
            if status not in TRUSTED_ACTIVE_AGENT_STATUSES:
                problems.append(
                    f"active_agent_pool_record.active_agents[{index}] must have a live status"
                )
            if not [link for link in links if str(link).strip()]:
                problems.append(f"active_agent_pool_record.active_agents[{index}] missing evidence_links")
        if len(runtime_ids) != len(set(runtime_ids)):
            problems.append("active_agent_pool_record active runtime ids must be unique")
        if len(assignment_ids) != len(set(assignment_ids)):
            problems.append("active_agent_pool_record active assignment_id values must be unique")
        if len(work_unit_ids) != len(set(work_unit_ids)):
            problems.append("active_agent_pool_record active work_unit_id values must be unique")

    active_agent_record_count = len(active_agents) if isinstance(active_agents, list) else 0
    active_agent_count_matches = active_agent_record_count == current_active
    active_runtime_identity_count_matches = len(set(runtime_ids)) == current_active
    active_assignment_identity_count_matches = len(set(assignment_ids)) == current_active
    if live_active_pool_required and not active_runtime_identity_count_matches:
        problems.append(
            "active_agent_pool_record unique active runtime identity count must match current_active_agent_count"
        )
    if live_active_pool_required and not active_assignment_identity_count_matches:
        problems.append(
            "active_agent_pool_record unique active assignment_id count must match current_active_agent_count"
        )

    runtime_inventory = concurrency_inputs.get("runtime_inventory")
    if not isinstance(runtime_inventory, dict):
        runtime_inventory = {}
    active_inventory_source = str(
        runtime_inventory.get("source") or runtime_inventory.get("inventory_source") or ""
    ).strip()
    active_inventory_status = str(
        runtime_inventory.get("status") or runtime_inventory.get("agent_inventory_status") or ""
    ).strip().lower()
    trusted_active_runtime_inventory = bool(
        active_inventory_source in TRUSTED_RUNTIME_INVENTORY_SOURCES
        and active_inventory_status in TRUSTED_RUNTIME_INVENTORY_STATUSES
    )
    raw_inventory_agents = runtime_inventory.get("agent_ids")
    if not isinstance(raw_inventory_agents, list):
        raw_inventory_agents = (
            runtime_inventory.get("agents")
            if isinstance(runtime_inventory.get("agents"), list)
            else []
        )
    active_inventory_runtime_ids = sorted(
        {
            _runtime_thread_id(item) if isinstance(item, dict) else str(item or "").strip()
            for item in raw_inventory_agents
        }
        - {""}
    )
    active_runtime_inventory_check_required = live_active_pool_required and trusted_active_runtime_inventory
    active_runtime_inventory_missing_ids = (
        sorted(set(runtime_ids) - set(active_inventory_runtime_ids))
        if active_runtime_inventory_check_required
        else []
    )
    if active_runtime_inventory_missing_ids:
        problems.append(
            "active_agent_pool_record live runtime ids are missing from trusted runtime inventory"
        )

    duplicate_assignment_ids = sorted(
        {assignment_id for assignment_id in assignment_ids if assignment_ids.count(assignment_id) > 1}
    )
    return {
        "pool_continuity_ok": not problems,
        "pool_continuity_problems": problems,
        "pool_continuity_status": pool_status or "unknown",
        "live_active_pool_required": live_active_pool_required,
        "active_agent_record_count": active_agent_record_count,
        "active_agent_count_matches": active_agent_count_matches,
        "active_assignment_ids": assignment_ids,
        "active_runtime_ids": runtime_ids,
        "active_work_unit_ids": work_unit_ids,
        "active_runtime_identity_count_matches": active_runtime_identity_count_matches,
        "active_assignment_identity_count_matches": active_assignment_identity_count_matches,
        "active_runtime_inventory_check_required": active_runtime_inventory_check_required,
        "active_runtime_inventory_source": active_inventory_source,
        "active_runtime_inventory_status": active_inventory_status or "missing",
        "active_runtime_inventory_ids": active_inventory_runtime_ids,
        "active_runtime_inventory_missing_ids": active_runtime_inventory_missing_ids,
        "active_runtime_inventory_ok": not active_runtime_inventory_missing_ids,
        "missing_active_assignment_id_indexes": missing_assignment_id_indexes,
        "duplicate_active_assignment_ids": duplicate_assignment_ids,
    }


def _validate_downshift_record(concurrency_plan: dict[str, Any]) -> dict[str, Any]:
    problems: list[str] = []
    record = concurrency_plan.get("downshift_record")
    if not isinstance(record, dict):
        record = {}
    spawn_decision = str(concurrency_plan.get("spawn_decision") or "").strip()
    record_status = str(record.get("status") or "").strip().lower()
    not_applicable_non_executable = (
        record.get("required") is False and record_status == "not-applicable-non-executable"
    )
    required = bool(
        record.get("required") is True
        or (
            not not_applicable_non_executable
            and record_status not in {"", "not_required", "none", "not-applicable-non-executable"}
        )
    )
    explicit = bool(concurrency_plan.get("explicit_delegation_intent") or concurrency_plan.get("explicit_workflow_intent"))
    if explicit and spawn_decision in {"no_spawn", "planning_required", "blocked"} and not not_applicable_non_executable:
        required = True
    if required:
        for field in (
            "trigger",
            "host_delegation_capability",
            "materializable_work_unit_count",
            "remaining_ready_work_units",
            "remaining_readonly_verifier_units",
            "current_active_agent_count",
            "desired_target_agent_count",
            "effective_target_agent_count",
            "spawn_decision",
        ):
            if field not in record:
                problems.append(f"downshift_record missing {field}")
        reasons = record.get("downshift_reasons") or record.get("reasons")
        if not isinstance(reasons, list) or not [reason for reason in reasons if str(reason).strip()]:
            problems.append("downshift_record requires non-empty downshift_reasons")
    return {
        "downshift_record_ok": not problems,
        "downshift_record_required": required,
        "downshift_record_problems": problems,
    }


def _real_spawn_batch_status(concurrency_plan: dict[str, Any], started_work_unit_ids: list[str]) -> dict[str, Any]:
    runnable_now = concurrency_plan.get("runnable_now")
    required_ids: list[str] = []
    if isinstance(runnable_now, list):
        for item in runnable_now:
            if not isinstance(item, dict):
                continue
            work_unit_id = str(item.get("work_unit_id") or "").strip()
            if work_unit_id:
                required_ids.append(work_unit_id)
    try:
        required_count = max(0, int(concurrency_plan.get("spawn_batch_size") or 0))
    except (TypeError, ValueError):
        required_count = 0
    required_ids = required_ids[:required_count]
    started_id_set = {str(item) for item in started_work_unit_ids if str(item)}
    started_ids = [work_unit_id for work_unit_id in required_ids if work_unit_id in started_id_set]
    pending_ids = [work_unit_id for work_unit_id in required_ids if work_unit_id not in started_id_set]
    started_count = len(started_ids)
    pending_count = max(0, required_count - started_count)
    execution_plan_status = str(concurrency_plan.get("execution_plan_status") or "").strip().lower()
    target_attainment = str(concurrency_plan.get("target_attainment") or "").strip().lower()

    if execution_plan_status == "blocked":
        status = "blocked"
        reason = "execution_plan_status=blocked"
    elif execution_plan_status == "planning_required":
        status = "planning_required"
        reason = "execution_plan_status=planning_required"
    elif execution_plan_status == "no_spawn":
        status = "not_applicable"
        reason = "execution_plan_status=no_spawn"
    elif required_count == 0 and target_attainment in {"reached", "over_target"}:
        status = "satisfied"
        reason = "current target already reached"
    elif required_count == 0:
        status = "not_applicable"
        reason = "no real spawn batch required"
    elif started_count == required_count:
        status = "satisfied"
        reason = "all runnable batch work units have matching completed or live host-verified assignments"
    elif started_count > 0:
        status = "partial"
        reason = "some runnable batch work units have matching completed or live host-verified assignments"
    else:
        status = "not_started"
        reason = "no runnable batch work units have matching completed or live host-verified assignments"

    return {
        "real_spawn_batch_start_status": status,
        "real_spawn_batch_required_count": int(required_count),
        "real_spawn_batch_started_count": int(started_count),
        "real_spawn_batch_pending_count": int(pending_count),
        "real_spawn_batch_required_work_unit_ids": required_ids,
        "real_spawn_batch_started_work_unit_ids": started_ids,
        "real_spawn_batch_pending_work_unit_ids": pending_ids,
        "real_spawn_batch_status_reason": reason,
        "real_spawn_batch_launch_obligation": required_count > 0,
        "real_spawn_batch_blocks_solo_execution": status not in {"satisfied", "not_applicable"},
    }


def _validate_full_load_gate(
    concurrency_plan: dict[str, Any],
    provenance_validation: dict[str, Any],
    pool_validation: dict[str, Any],
    task_phase: str,
    concurrency_inputs: dict[str, Any],
) -> dict[str, Any]:
    return validate_full_load_gate(
        concurrency_plan, provenance_validation, pool_validation, task_phase, concurrency_inputs
    )


def evaluate_habit_gate(
    requested_mode: str,
    spawned_agent_count: int,
    agent_evidence: Any,
    agent_spawn_status: str,
    task_phase: str,
    activation_text: str = "",
    inherited_habit_mode: str = "",
    same_task_continuation: bool = False,
    wizard_latched: bool = False,
    cleanup_result: dict[str, Any] | None = None,
    codex_process_name: str = "",
    process_session_reset: bool = False,
    concurrency_inputs: dict[str, Any] | None = None,
    provenance_verifier: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    task_agent_ceiling: int | None = None,
) -> dict[str, Any]:
    """Evaluate whether a habit mode is truly active."""

    resolution = resolve_requested_habit_mode(
        requested_mode,
        activation_text=activation_text,
        inherited_habit_mode=inherited_habit_mode,
        same_task_continuation=same_task_continuation,
        wizard_latched=wizard_latched,
    )
    normalized_mode = resolution["requested_mode"]
    habit_profile = resolution["habit_profile"]
    mode = normalized_mode
    policy = habit_policy(normalized_mode)
    floor = policy.get("agent_floor") if policy else None
    baseline_target = policy.get("baseline_target") if policy else None
    process_name = str(codex_process_name or "").strip()
    process_name_required = False
    process_name_ok = True
    plan_inputs = dict(concurrency_inputs or {})
    legacy_agent_evidence = _legacy_agent_evidence_requested(plan_inputs)
    evidence = _evidence_items(agent_evidence)
    evidence_validation = _validate_agent_evidence(
        evidence,
        normalized_mode,
        habit_profile,
        legacy_agent_evidence=legacy_agent_evidence,
    )
    evidence_count = len(evidence)
    spawned_count = max(0, int(spawned_agent_count or 0))
    spawn_status = str(agent_spawn_status or "").strip().lower()
    phase = str(task_phase or "").strip().lower() or "unknown"
    cleanup = cleanup_result if isinstance(cleanup_result, dict) else {}
    cleanup_status = str(cleanup.get("agent_cleanup_status") or "").strip().lower()
    cleanup_gate_present = isinstance(cleanup_result, dict)
    cleanup_gate_ok = cleanup_status in {"satisfied", "not_needed"}
    cleanup_blockers = [str(item) for item in cleanup.get("cleanup_blockers", [])] if isinstance(cleanup.get("cleanup_blockers", []), list) else [str(cleanup.get("cleanup_blockers"))]
    closed_agent_ids = {
        str(item).strip()
        for item in cleanup.get("closed_agent_ids", [])
        if str(item).strip()
    } if isinstance(cleanup.get("closed_agent_ids", []), list) else set()
    closed_worker_evidence_runtime_ids = sorted(
        runtime_id
        for runtime_id in evidence_validation["agent_evidence_runtime_thread_ids"]
        if runtime_id in closed_agent_ids
    )
    if closed_worker_evidence_runtime_ids:
        evidence_validation = {
            **evidence_validation,
            "agent_evidence_structure_ok": False,
            "agent_evidence_problems": [
                *evidence_validation["agent_evidence_problems"],
                "closed worker evidence cannot satisfy active agent evidence",
            ],
        }

    required_active_count = 0
    no_spawn_ok = False
    evidence_non_empty = evidence_count > 0
    evidence_count_matches = evidence_count == spawned_count
    spawn_status_ok = spawn_status == "satisfied"
    provenance_validation = _validate_agent_evidence_provenance(
        evidence,
        plan_inputs,
        provenance_verifier,
        legacy_agent_evidence=legacy_agent_evidence,
    )
    plan_inputs.setdefault("habit_mode", normalized_mode)
    plan_inputs.setdefault("habit_profile", habit_profile)
    plan_inputs.setdefault("task_phase", phase)
    plan_inputs.setdefault("active_agent_count", spawned_count)
    if task_agent_ceiling is not None:
        plan_inputs.setdefault("task_agent_ceiling", task_agent_ceiling)
    concurrency_plan = plan_adaptive_concurrency(plan_inputs)
    pool_validation = _validate_pool_continuity(
        concurrency_plan,
        evidence_validation,
        phase,
        plan_inputs,
    )
    current_active_count = int(concurrency_plan.get("current_active_agent_count") or 0)
    downshift_validation = _validate_downshift_record(concurrency_plan)
    adaptive_status = concurrency_plan.get("adaptive_concurrency_status", "unknown")
    effective_target_count = int(concurrency_plan.get("effective_target_agent_count") or 0)
    required_active_count = min(int(floor or 0), effective_target_count) if effective_target_count else 0
    if concurrency_plan.get("spawn_decision") == "no_spawn":
        required_active_count = 0
        no_spawn_ok = True
    concurrency_policy_ok = habit_profile in HABIT_PROFILE_POLICIES and adaptive_status != "blocked"
    count_ok = floor is not None and (no_spawn_ok or spawned_count >= required_active_count)
    evidence_count_explainable = (
        no_spawn_ok
        or evidence_count_matches
        or (floor is not None and evidence_count >= required_active_count and spawned_count >= required_active_count)
    )
    role_group_downshift_reason = ""
    required_distinct_role_count = int(evidence_validation.get("required_distinct_role_agent_count") or 0)
    downshift_record = concurrency_plan.get("downshift_record")
    legitimate_downshift = bool(
        isinstance(downshift_record, dict)
        and downshift_record.get("required") is True
        and downshift_validation["downshift_record_ok"]
        and 0 < effective_target_count < int(policy.get("baseline_target") or 0)
        and spawned_count >= effective_target_count
        and evidence_count >= effective_target_count
    )
    if legitimate_downshift and required_distinct_role_count and effective_target_count < required_distinct_role_count:
        role_group_downshift_reason = "effective target below static role group count"
        role_problem_markers = (
            "agent_evidence missing complementary role groups",
            "role groups must be covered by distinct agent evidence items",
            "ultra mode requires at least 4 distinct semantic shard scopes",
        )
        kept_problems = [
            problem
            for problem in evidence_validation["agent_evidence_problems"]
            if not any(marker in problem for marker in role_problem_markers)
        ]
        evidence_validation = {
            **evidence_validation,
            "agent_evidence_problems": kept_problems,
            "agent_evidence_structure_ok": not kept_problems,
            "role_group_coverage_ok_after_downshift": True,
            "role_group_downshift_reason": role_group_downshift_reason,
        }
    explicit_live_execution = bool(
        phase == "execution"
        and (
            concurrency_plan.get("explicit_delegation_intent")
            or concurrency_plan.get("explicit_workflow_intent")
        )
        and current_active_count > 0
    )
    live_active_evidence_ok = bool(
        explicit_live_execution
        and current_active_count >= required_active_count
        and pool_validation["pool_continuity_ok"]
        and provenance_validation["active_agent_provenance_ok"]
        and downshift_validation["downshift_record_ok"]
    )
    evidence_ok = (
        (no_spawn_ok and pool_validation["pool_continuity_ok"] and downshift_validation["downshift_record_ok"])
        or live_active_evidence_ok
        or (
            evidence_non_empty
            and evidence_count_explainable
            and evidence_validation["agent_evidence_structure_ok"]
            and provenance_validation["agent_evidence_provenance_ok"]
            and pool_validation["pool_continuity_ok"]
            and downshift_validation["downshift_record_ok"]
        )
    )
    spawn_status_ok = no_spawn_ok or spawn_status_ok
    started_work_unit_ids = list(
        dict.fromkeys(
            [
                *evidence_validation["agent_evidence_work_unit_ids"],
                *pool_validation["active_work_unit_ids"],
            ]
        )
    )
    real_batch = _real_spawn_batch_status(concurrency_plan, started_work_unit_ids)
    full_load_gate = _validate_full_load_gate(
        concurrency_plan, provenance_validation, pool_validation, phase, plan_inputs
    )
    activation_status = _activation_status(
        count_ok=count_ok,
        evidence_ok=evidence_ok,
        spawn_status_ok=spawn_status_ok and concurrency_policy_ok,
        cleanup_ok=cleanup_gate_ok,
        spawned_agent_count=spawned_count,
    )
    satisfied = activation_status == "satisfied"
    batch_ready = real_batch["real_spawn_batch_start_status"] in {"satisfied", "not_applicable"}
    full_load_ready = full_load_gate["full_load_gate_ok"]
    execution_ready = satisfied and batch_ready and full_load_ready
    if not satisfied:
        blocked_actions = list(BLOCKED_ACTIONS_WHEN_UNSATISFIED)
    elif not batch_ready:
        blocked_actions = list(BATCH_BLOCKED_ACTIONS_WHEN_PENDING)
    elif not full_load_ready:
        blocked_actions = list(FULL_LOAD_BLOCKED_ACTIONS_WHEN_PENDING)
    else:
        blocked_actions = []
    if execution_ready:
        next_actions = ["implementation may proceed through normal policy gates"]
    elif satisfied and not batch_ready:
        next_actions = ["spawn pending real batch agents", "record downshift reason if spawn is unavailable"]
    elif satisfied and not full_load_ready:
        next_actions = ["dispatch refill only", "refresh trusted host inventory and provenance"]
    else:
        next_actions = list(PREFLIGHT_ALLOWED_ACTIONS)
    evidence_explanation = ""
    if not evidence_non_empty and not live_active_evidence_ok:
        evidence_explanation = "agent_evidence is empty"
    elif not evidence_count_matches:
        evidence_explanation = "agent_evidence count differs from spawned_agent_count; accepted only when both satisfy the requested floor"
    elif not evidence_validation["agent_evidence_structure_ok"]:
        evidence_explanation = "; ".join(evidence_validation["agent_evidence_problems"])
    elif not provenance_validation["agent_evidence_provenance_ok"]:
        evidence_explanation = "; ".join(provenance_validation["agent_evidence_provenance_problems"])
    elif not pool_validation["pool_continuity_ok"]:
        evidence_explanation = "; ".join(pool_validation["pool_continuity_problems"])
    elif not downshift_validation["downshift_record_ok"]:
        evidence_explanation = "; ".join(downshift_validation["downshift_record_problems"])

    return {
        "requested_mode": mode,
        "canonical_habit_skill": resolution["canonical_habit_skill"],
        "habit_profile": habit_profile,
        "requested_skill": resolution["requested_skill"],
        "legacy_alias_used": resolution["legacy_alias_used"],
        "mode_resolution_source": resolution["mode_resolution_source"],
        "activation_source": resolution["activation_source"],
        "explicit_habit_full_request": resolution["explicit_habit_full_request"],
        "inherited_full_mode_required": resolution["inherited_full_mode_required"],
        "same_task_continuation": resolution["same_task_continuation"],
        "wizard_latched": resolution["wizard_latched"],
        "task_phase": phase,
        "agent_floor": floor,
        "agent_floor_semantics": "compatibility_field_baseline_preference_not_hard_gate",
        "baseline_target_agent_count": baseline_target,
        "required_active_agent_count": required_active_count,
        "desired_target_agent_count": concurrency_plan.get("desired_target_agent_count"),
        "effective_target_agent_count": concurrency_plan.get("effective_target_agent_count"),
        "current_active_agent_count": concurrency_plan.get("current_active_agent_count", spawned_count),
        "available_runtime_slots": concurrency_plan.get("available_runtime_slots"),
        "task_agent_ceiling": concurrency_plan.get("task_agent_ceiling"),
        "optional_task_agent_ceiling": concurrency_plan.get("optional_task_agent_ceiling"),
        "declared_target_agent_count": concurrency_plan.get("declared_target_agent_count"),
        "concurrent_pool_target": concurrency_plan.get("concurrent_pool_target"),
        "continuous_refill_target": concurrency_plan.get("continuous_refill_target"),
        "target_shortfall": concurrency_plan.get("target_shortfall"),
        "target_shortfall_status": concurrency_plan.get("target_shortfall_status"),
        "mode_hard_ceiling": concurrency_plan.get("mode_hard_ceiling"),
        "no_static_agent_ceiling": concurrency_plan.get("no_static_agent_ceiling", True),
        "static_agent_cap_enabled": concurrency_plan.get("static_agent_cap_enabled", False),
        "ultra_target_contract_version": concurrency_plan.get("ultra_target_contract_version"),
        "adaptive_concurrency_enabled": bool(policy and policy.get("adaptive_concurrency")),
        "adaptive_concurrency_status": adaptive_status,
        "target_attainment": concurrency_plan.get("target_attainment"),
        "scale_decision": concurrency_plan.get("scale_decision"),
        "spawn_delta": concurrency_plan.get("spawn_delta"),
        "real_spawn_batch_start_status": real_batch["real_spawn_batch_start_status"],
        "real_spawn_batch_required_count": real_batch["real_spawn_batch_required_count"],
        "real_spawn_batch_started_count": real_batch["real_spawn_batch_started_count"],
        "real_spawn_batch_pending_count": real_batch["real_spawn_batch_pending_count"],
        "real_spawn_batch_required_work_unit_ids": real_batch["real_spawn_batch_required_work_unit_ids"],
        "real_spawn_batch_started_work_unit_ids": real_batch["real_spawn_batch_started_work_unit_ids"],
        "real_spawn_batch_pending_work_unit_ids": real_batch["real_spawn_batch_pending_work_unit_ids"],
        "real_spawn_batch_status_reason": real_batch["real_spawn_batch_status_reason"],
        "real_spawn_batch_launch_obligation": real_batch["real_spawn_batch_launch_obligation"],
        "real_spawn_batch_blocks_solo_execution": real_batch["real_spawn_batch_blocks_solo_execution"],
        "started_work_unit_ids": started_work_unit_ids,
        **full_load_gate,
        "concurrency_plan": concurrency_plan,
        "active_agent_pool_record": concurrency_plan.get("active_agent_pool_record"),
        "pool_continuity_status": pool_validation["pool_continuity_status"],
        "pool_continuity_ok": pool_validation["pool_continuity_ok"],
        "pool_continuity_problems": pool_validation["pool_continuity_problems"],
        "live_active_pool_required": pool_validation["live_active_pool_required"],
        "active_agent_record_count": pool_validation["active_agent_record_count"],
        "active_agent_count_matches": pool_validation["active_agent_count_matches"],
        "active_assignment_ids": pool_validation["active_assignment_ids"],
        "active_runtime_ids": pool_validation["active_runtime_ids"],
        "active_work_unit_ids": pool_validation["active_work_unit_ids"],
        "active_runtime_identity_count_matches": pool_validation["active_runtime_identity_count_matches"],
        "active_assignment_identity_count_matches": pool_validation["active_assignment_identity_count_matches"],
        "active_runtime_inventory_check_required": pool_validation["active_runtime_inventory_check_required"],
        "active_runtime_inventory_source": pool_validation["active_runtime_inventory_source"],
        "active_runtime_inventory_status": pool_validation["active_runtime_inventory_status"],
        "active_runtime_inventory_ids": pool_validation["active_runtime_inventory_ids"],
        "active_runtime_inventory_missing_ids": pool_validation["active_runtime_inventory_missing_ids"],
        "active_runtime_inventory_ok": pool_validation["active_runtime_inventory_ok"],
        "missing_active_assignment_id_indexes": pool_validation["missing_active_assignment_id_indexes"],
        "duplicate_active_assignment_ids": pool_validation["duplicate_active_assignment_ids"],
        "verifier_wave_required": concurrency_plan.get("verifier_wave_required"),
        "downshift_record": concurrency_plan.get("downshift_record"),
        "downshift_record_required": downshift_validation["downshift_record_required"],
        "downshift_record_ok": downshift_validation["downshift_record_ok"],
        "downshift_record_problems": downshift_validation["downshift_record_problems"],
        "codex_process_name": process_name,
        "codex_process_name_required": process_name_required,
        "codex_process_name_status": "confirmed" if process_name else "not_required",
        "codex_process_name_persistence": "optional display_name metadata; yongcodex may own task/process naming",
        "process_session_reset": bool(process_session_reset),
        "spawned_agent_count": spawned_count,
        "agent_evidence_schema_version": evidence_validation["agent_evidence_schema_version"],
        "legacy_agent_evidence": evidence_validation["legacy_agent_evidence"],
        "legacy_runtime_fallback_indexes": evidence_validation["legacy_runtime_fallback_indexes"],
        "agent_evidence_delegation_ids": evidence_validation["agent_evidence_delegation_ids"],
        "agent_evidence_runtime_thread_ids": evidence_validation["agent_evidence_runtime_thread_ids"],
        "reused_runtime_thread_ids": evidence_validation["reused_runtime_thread_ids"],
        "agent_evidence_count": evidence_count,
        "agent_evidence_structure_ok": evidence_validation["agent_evidence_structure_ok"],
        "agent_evidence_problems": evidence_validation["agent_evidence_problems"],
        "agent_evidence_roles": evidence_validation["agent_evidence_roles"],
        "agent_evidence_runtime_ids": evidence_validation["agent_evidence_runtime_ids"],
        "agent_evidence_work_unit_ids": evidence_validation["agent_evidence_work_unit_ids"],
        "agent_evidence_scope_keys": evidence_validation["agent_evidence_scope_keys"],
        "missing_assignment_id_indexes": evidence_validation["missing_assignment_id_indexes"],
        "duplicate_assignment_ids": evidence_validation["duplicate_assignment_ids"],
        "duplicate_runtime_ids": evidence_validation["duplicate_runtime_ids"],
        "duplicate_work_unit_ids": evidence_validation["duplicate_work_unit_ids"],
        "duplicate_scope_keys": evidence_validation["duplicate_scope_keys"],
        "closed_worker_evidence_runtime_ids": closed_worker_evidence_runtime_ids,
        "independent_agent_identity_ok": evidence_validation["independent_agent_identity_ok"],
        "independent_agent_identity_required": habit_profile in HABIT_PROFILE_POLICIES,
        "agent_evidence_provenance_ok": provenance_validation["agent_evidence_provenance_ok"],
        "active_agent_provenance_ok": provenance_validation["active_agent_provenance_ok"],
        "agent_evidence_provenance_problems": provenance_validation["agent_evidence_provenance_problems"],
        "spawn_driver_provenance_source": provenance_validation["spawn_driver_provenance_source"],
        "runtime_inventory_source": provenance_validation["runtime_inventory_source"],
        "provenance_matched_runtime_ids": provenance_validation["provenance_matched_runtime_ids"],
        "provenance_missing_spawn_runtime_ids": provenance_validation["provenance_missing_spawn_runtime_ids"],
        "provenance_unclaimed_spawn_runtime_ids": provenance_validation["provenance_unclaimed_spawn_runtime_ids"],
        "provenance_missing_inventory_runtime_ids": provenance_validation["provenance_missing_inventory_runtime_ids"],
        "active_provenance_missing_spawn_assignment_ids": provenance_validation["active_provenance_missing_spawn_assignment_ids"],
        "active_provenance_completed_assignment_overlap_ids": provenance_validation["active_provenance_completed_assignment_overlap_ids"],
        "active_provenance_missing_inventory_runtime_ids": provenance_validation["active_provenance_missing_inventory_runtime_ids"],
        "active_provenance_work_unit_mismatch_assignment_ids": provenance_validation["active_provenance_work_unit_mismatch_assignment_ids"],
        "active_provenance_runtime_thread_mismatch_assignment_ids": provenance_validation["active_provenance_runtime_thread_mismatch_assignment_ids"],
        "active_provenance_ownership_mismatch_assignment_ids": provenance_validation["active_provenance_ownership_mismatch_assignment_ids"],
        "provenance_work_unit_mismatch_runtime_ids": provenance_validation["provenance_work_unit_mismatch_runtime_ids"],
        "provenance_completed_ownership_mismatch_assignment_ids": provenance_validation["provenance_completed_ownership_mismatch_assignment_ids"],
        "provenance_runtime_thread_mismatch_ids": provenance_validation["provenance_runtime_thread_mismatch_ids"],
        "host_provenance_verifier_status": provenance_validation["host_provenance_verifier_status"],
        "host_provenance_verifier_source": provenance_validation["host_provenance_verifier_source"],
        "host_verified_runtime_ids": provenance_validation["host_verified_runtime_ids"],
        "host_verified_active_assignment_ids": provenance_validation["host_verified_active_assignment_ids"],
        "host_verified_active_runtime_ids": provenance_validation["host_verified_active_runtime_ids"],
        "host_verified_active_runtime_work_units": provenance_validation["host_verified_active_runtime_work_units"],
        "host_active_claim_mismatch_assignment_ids": provenance_validation["host_active_claim_mismatch_assignment_ids"],
        "host_verified_runtime_work_units": provenance_validation["host_verified_runtime_work_units"],
        "host_work_unit_mismatch_runtime_ids": provenance_validation["host_work_unit_mismatch_runtime_ids"],
        "host_status_mismatch_runtime_ids": provenance_validation["host_status_mismatch_runtime_ids"],
        "host_runtime_thread_mismatch_ids": provenance_validation["host_runtime_thread_mismatch_ids"],
        "host_completed_ownership_mismatch_assignment_ids": provenance_validation["host_completed_ownership_mismatch_assignment_ids"],
        "missing_role_groups": evidence_validation["missing_role_groups"],
        "full_missing_role_groups": evidence_validation["full_missing_role_groups"],
        "ultra_missing_role_groups": evidence_validation["ultra_missing_role_groups"],
        "role_group_candidates": evidence_validation["role_group_candidates"],
        "role_group_assignment": evidence_validation["role_group_assignment"],
        "role_group_distinct_agent_indexes": evidence_validation["role_group_distinct_agent_indexes"],
        "role_group_distinct_agent_count": evidence_validation["role_group_distinct_agent_count"],
        "required_distinct_role_agent_count": evidence_validation["required_distinct_role_agent_count"],
        "role_group_distinct_coverage_ok": evidence_validation["role_group_distinct_coverage_ok"],
        "role_group_coverage_ok_after_downshift": evidence_validation.get("role_group_coverage_ok_after_downshift", False),
        "role_group_downshift_reason": evidence_validation.get("role_group_downshift_reason", ""),
        "insufficient_distinct_role_groups": evidence_validation["insufficient_distinct_role_groups"],
        "ultra_semantic_shard_scopes": evidence_validation["ultra_semantic_shard_scopes"],
        "ultra_has_integration": evidence_validation["ultra_has_integration"],
        "ultra_has_independent_verifier": evidence_validation["ultra_has_independent_verifier"],
        "agent_spawn_status": spawn_status,
        "cleanup_gate_present": cleanup_gate_present,
        "cleanup_gate_status": cleanup_status or "missing",
        "cleanup_gate_blocks_activation": not cleanup_gate_ok,
        "agent_inventory_status": cleanup.get("agent_inventory_status", "missing"),
        "inventory_source": cleanup.get("inventory_source", ""),
        "cleanup_blockers": cleanup_blockers if cleanup_gate_present else ["cleanup gate result is required before habit activation"],
        "activation_status": activation_status,
        "count_status": "satisfied" if count_ok else "blocked",
        "evidence_status": "satisfied" if evidence_ok else "blocked",
        "live_active_evidence_ok": live_active_evidence_ok,
        "agent_spawn_status_required": "satisfied-current-runnable-plan",
        "real_spawn_batch_start_status_required": "satisfied-or-not_applicable-before-solo-execution",
        "full_load_gate_status_required": "satisfied-or-not_applicable-before-non-refill-work",
        "codex_process_name_required_before_spawn": False,
        "single_session_execution_allowed": execution_ready,
        "continuation_allowed": execution_ready,
        "execution_ready_after_parallel_spawn_and_full_load_gates": execution_ready,
        "blocked_actions": blocked_actions,
        "allowed_next_actions": next_actions,
        "preflight_resume_phase_allows_only": list(PREFLIGHT_ALLOWED_ACTIONS) if phase in {"preflight", "resume", "resume-preflight"} and not execution_ready else [],
        "required_status_sections": [
            "Habit Mode Status",
            "Progress Status",
            "Context Compression Status",
            "Transcript Overlay Status",
            "agent_evidence",
            "agent_spawn_status",
            "agent_cleanup_status",
            "Habit Re-Entry Gate" if phase in {"resume", "resume-preflight"} else "Habit Activation Gate",
        ],
        "agent_cleanup_required_before_spawn": True,
        "cleanup_gate_required_before_any_spawn_or_execution": True,
        "cleanup_previous_slice_agents_before_spawn": True,
        "slice_start_cleanup_required": True,
        "fresh_parallel_cohort_required_after_cleanup": True,
        "cleanup_gate_status_required": True,
        "missing_or_partial_cleanup_blocks_execution": True,
        "end_of_task_cleanup_required_before_completion": True,
        "completion_requires_cleanup_phase": "end_of_task",
        "completion_requires_current_run_agent_inventory": True,
        "transcript_overlay_enabled": False,
        "transcript_overlay_allowed": False,
        "transcript_overlay_policy": "disabled_no_override",
        "transcript_overlay_allowed_alternative": "ARTIFACT_ROOT raw evidence plus CONTEXT_ROOT compressed summary / manifest / links",
        "habit_reentry_cleanup_required_fields": list(HABIT_REENTRY_CLEANUP_FIELDS),
        "respawn_required_before_next_slice": True,
        "progress_update_max_interval_seconds": 30,
        "task_start_context_compression_required": True,
        "evidence_count_matches_spawned_count": evidence_count_matches,
        "evidence_count_explanation": evidence_explanation,
        "must_not_fall_through_to_plain_shell": floor is not None and not execution_ready,
        "plain_shell_fallback_allowed": floor is None or execution_ready,
        "cannot_claim_done_reasons": [] if execution_ready else blocked_actions,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate deterministic habit activation gate")
    parser.add_argument("--requested-mode", default="")
    parser.add_argument("--spawned-agent-count", type=int, required=True)
    parser.add_argument("--agent-spawn-status", required=True)
    parser.add_argument("--task-phase", default="preflight")
    parser.add_argument("--agent-evidence-json", default="[]")
    parser.add_argument("--activation-text", default="")
    parser.add_argument("--inherited-habit-mode", default="")
    parser.add_argument("--same-task-continuation", action="store_true")
    parser.add_argument("--wizard-latched", action="store_true")
    parser.add_argument("--cleanup-result-json", default="")
    parser.add_argument("--codex-process-name", default="")
    parser.add_argument("--process-session-reset", action="store_true")
    parser.add_argument("--concurrency-inputs-json", default="")
    parser.add_argument("--task-agent-ceiling", type=int, default=None)
    args = parser.parse_args(argv)
    try:
        evidence = json.loads(args.agent_evidence_json)
        cleanup_result = json.loads(args.cleanup_result_json) if args.cleanup_result_json else None
        concurrency_inputs = json.loads(args.concurrency_inputs_json) if args.concurrency_inputs_json else None
    except json.JSONDecodeError as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False, sort_keys=True), file=sys.stderr)
        return 2
    print(
        json.dumps(
            evaluate_habit_gate(
                args.requested_mode,
                args.spawned_agent_count,
                evidence,
                args.agent_spawn_status,
                args.task_phase,
                activation_text=args.activation_text,
                inherited_habit_mode=args.inherited_habit_mode,
                same_task_continuation=args.same_task_continuation,
                wizard_latched=args.wizard_latched,
                cleanup_result=cleanup_result,
                codex_process_name=args.codex_process_name,
                process_session_reset=args.process_session_reset,
                concurrency_inputs=concurrency_inputs,
                task_agent_ceiling=args.task_agent_ceiling,
            ),
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
