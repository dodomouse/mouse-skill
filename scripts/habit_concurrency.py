#!/usr/bin/env python3
"""Habit delegation planning without fixed pools or refill targets.

Former quantity fields stay parse-compatible as inert metadata. They never
admit, block, or size a delegation.
"""

from __future__ import annotations

import argparse
import json
import posixpath
import sys
from typing import Any


SCHEMA = "wuyong.habit_parallel_independent.v2"
CANONICAL_HABIT_SKILL = "wuyong-habit"
HABIT_PROFILES = ("lite", "full", "ultra")
HABIT_PROFILE_POLICIES = {
    profile: {
        "parallel_policy": "parallel-independent-preference",
        "agent_floor": 0,
        "baseline_target": 0,
        "mode_hard_ceiling": None,
        "adaptive_concurrency": False,
        "legacy_pool_policy": "retired",
    }
    for profile in HABIT_PROFILES
}
LEGACY_HABIT_SKILL_PROFILES = {
    "wuyong-habit-lite": "lite",
    "wuyong-habit-full": "full",
    "wuyong-habit-ultra": "ultra",
}
HABIT_MODE_POLICIES = {
    f"{CANONICAL_HABIT_SKILL}-{profile}": dict(policy)
    for profile, policy in HABIT_PROFILE_POLICIES.items()
}
NO_SPAWN_PHASES = {
    "",
    "blank",
    "blank-startup",
    "startup",
    "menu",
    "menu-selection",
    "clarification",
    "question",
    "plan",
    "plan-only",
    "planning",
    "publish",
    "closeout",
}
RESOURCE_CLASS_VALUES = {
    "readonly",
    "write_candidate",
    "verification",
    "review",
    "integration",
    "control",
    "handoff",
    "release",
}


def _text(value: Any) -> str:
    return str(value or "").strip()


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def normalize_habit_mode(value: str | None) -> str:
    raw = _text(value).lower().lstrip("$")
    if raw in HABIT_PROFILES:
        return f"{CANONICAL_HABIT_SKILL}-{raw}"
    return raw


def habit_profile_for(value: str | None) -> str:
    normalized = normalize_habit_mode(value)
    if normalized in HABIT_PROFILES:
        return normalized
    return LEGACY_HABIT_SKILL_PROFILES.get(normalized, "")


def legacy_habit_mode_for_profile(profile: str | None) -> str:
    normalized = _text(profile).lower()
    return f"{CANONICAL_HABIT_SKILL}-{normalized}" if normalized in HABIT_PROFILES else ""


def _profile_from_text(text: str) -> str:
    lowered = text.lower()
    for profile in ("ultra", "full", "lite"):
        if (
            f"wuyong-habit-{profile}" in lowered
            or f"profile={profile}" in lowered
            or f"--profile {profile}" in lowered
            or f"模式 {profile}" in lowered
            or f"模式={profile}" in lowered
        ):
            return profile
    return ""


def _auto_profile(task_context: dict[str, Any]) -> tuple[str, str, str]:
    task_type = _text(task_context.get("task_type") or task_context.get("intent")).lower()
    route = _text(task_context.get("route_id") or task_context.get("wizard_route")).lower()
    shards = int(task_context.get("semantic_shard_count") or 0)
    if shards >= 8 or any(token in task_type for token in ("repository-wide", "repo-wide", "全仓", "code-map")):
        return "ultra", "large semantic shard slice", "wizard-route"
    if "playdown" in route or task_context.get("formal_execution_confirmed"):
        return "full", "formal long execution", "playdown-route"
    return "lite", "default single slice", "wizard-route" if route else "inherited"


def resolve_habit_request(
    requested_skill: str | None = None,
    requested_profile: str | None = None,
    activation_text: str | None = None,
    task_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    context = dict(task_context or {})
    raw_skill = _text(requested_skill)
    normalized_skill = normalize_habit_mode(raw_skill)
    if normalized_skill in LEGACY_HABIT_SKILL_PROFILES:
        profile = LEGACY_HABIT_SKILL_PROFILES[normalized_skill]
        return {
            "canonical_habit_skill": CANONICAL_HABIT_SKILL,
            "habit_profile": profile,
            "requested_skill": normalized_skill,
            "activation_source": "explicit-skill",
            "legacy_alias_used": raw_skill.lower().lstrip("$") == normalized_skill,
            "profile_resolution_source": "profile-forced",
            "habit_mode": normalized_skill,
            "compatibility_warning": "legacy habit profile normalized to canonical wuyong-habit",
        }

    explicit_profile = habit_profile_for(requested_profile)
    if not explicit_profile and _text(requested_profile).lower() in HABIT_PROFILES:
        explicit_profile = _text(requested_profile).lower()
    text_profile = _profile_from_text(_text(activation_text))
    if explicit_profile or text_profile:
        profile = explicit_profile or text_profile
        return {
            "canonical_habit_skill": CANONICAL_HABIT_SKILL,
            "habit_profile": profile,
            "requested_skill": CANONICAL_HABIT_SKILL,
            "activation_source": "explicit-profile",
            "legacy_alias_used": False,
            "profile_resolution_source": "profile-forced" if explicit_profile else "activation-text",
            "habit_mode": legacy_habit_mode_for_profile(profile),
        }

    profile, reason, source = _auto_profile(context)
    return {
        "canonical_habit_skill": CANONICAL_HABIT_SKILL,
        "habit_profile": profile,
        "requested_skill": CANONICAL_HABIT_SKILL,
        "activation_source": source,
        "legacy_alias_used": False,
        "profile_resolution_source": reason,
        "habit_mode": legacy_habit_mode_for_profile(profile),
    }


def habit_policy(value: str | None) -> dict[str, Any] | None:
    profile = habit_profile_for(value)
    if not profile and normalize_habit_mode(value) == CANONICAL_HABIT_SKILL:
        profile = "lite"
    return HABIT_PROFILE_POLICIES.get(profile)


def _normalize_path(value: Any) -> str:
    text = _text(value).replace("\\", "/")
    while text.startswith("./"):
        text = text[2:]
    if text in {"", ".", "/"}:
        return text
    return posixpath.normpath(text).rstrip("/").lower()


def _paths(unit: dict[str, Any]) -> list[str]:
    raw = unit.get("owned_paths")
    if not isinstance(raw, list):
        raw = unit.get("write_paths")
    if not isinstance(raw, list):
        raw = unit.get("paths")
    return sorted({_normalize_path(item) for item in _as_list(raw) if _normalize_path(item)})


def _overlap(left: str, right: str) -> bool:
    if left in {".", "/"} or right in {".", "/"}:
        return bool(left and right)
    return bool(
        left
        and right
        and (
            left == right
            or left.startswith(right.rstrip("/") + "/")
            or right.startswith(left.rstrip("/") + "/")
        )
    )


def _units_conflict(left: dict[str, Any], right: dict[str, Any]) -> bool:
    left_id = _text(left.get("work_unit_id"))
    right_id = _text(right.get("work_unit_id"))
    if right_id in {_text(item) for item in _as_list(left.get("depends_on"))}:
        return True
    if left_id in {_text(item) for item in _as_list(right.get("depends_on"))}:
        return True
    return any(_overlap(a, b) for a in _paths(left) for b in _paths(right))


def _validate_units(raw_units: Any, completed_ids: set[str]) -> tuple[list[dict[str, Any]], list[str]]:
    problems: list[str] = []
    units: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, raw in enumerate(_as_list(raw_units)):
        if not isinstance(raw, dict):
            problems.append(f"work unit {index} must be an object")
            continue
        unit = dict(raw)
        work_unit_id = _text(unit.get("work_unit_id"))
        if not work_unit_id:
            problems.append(f"work unit {index} missing work_unit_id")
            continue
        if work_unit_id in seen:
            problems.append(f"duplicate work_unit_id: {work_unit_id}")
            continue
        seen.add(work_unit_id)
        if _text(unit.get("state") or "ready").lower() != "ready":
            problems.append(f"{work_unit_id} state must be ready")
            continue
        resource_class = _text(unit.get("resource_class") or "readonly").lower()
        if resource_class not in RESOURCE_CLASS_VALUES:
            problems.append(f"{work_unit_id} unknown resource_class: {resource_class}")
            continue
        unit["resource_class"] = resource_class
        unit["depends_on"] = [_text(item) for item in _as_list(unit.get("depends_on")) if _text(item)]
        if resource_class == "write_candidate" and not _paths(unit):
            problems.append(f"{work_unit_id} write_candidate missing owned_paths")
            continue
        units.append(unit)

    known_ids = {str(unit["work_unit_id"]) for unit in units} | completed_ids
    for unit in units:
        for dependency in unit["depends_on"]:
            if dependency not in known_ids:
                problems.append(f"{unit['work_unit_id']} missing dependency: {dependency}")

    pending = {
        str(unit["work_unit_id"]): set(unit["depends_on"]) - completed_ids
        for unit in units
    }
    while pending:
        roots = {key for key, dependencies in pending.items() if not (dependencies & set(pending))}
        if not roots:
            problems.append("dependency cycle detected")
            break
        for root in roots:
            pending.pop(root, None)
    return units, problems


def _select_independent(
    units: list[dict[str, Any]], completed_ids: set[str]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    ready = [unit for unit in units if set(unit.get("depends_on", [])) <= completed_ids]
    selected: list[dict[str, Any]] = []
    deferred: list[dict[str, Any]] = []
    for unit in ready:
        if any(_units_conflict(unit, prior) for prior in selected):
            deferred.append({**unit, "deferred_reason": "path-or-dependency-conflict"})
        else:
            selected.append(unit)
    ready_ids = {str(unit["work_unit_id"]) for unit in ready}
    for unit in units:
        if str(unit["work_unit_id"]) not in ready_ids:
            deferred.append({**unit, "deferred_reason": "dependency-not-satisfied"})
    return selected, deferred


def _host_capability(inputs: dict[str, Any]) -> str:
    value = _text(inputs.get("host_delegation_capability")).lower()
    if value in {"available", "supported", "true", "yes"}:
        return "available"
    if value in {"unavailable", "unsupported", "false", "no"}:
        return "unavailable"
    return "unknown"


def _explicit_delegation(inputs: dict[str, Any]) -> bool:
    text = " ".join(
        [
            _text(inputs.get("activation_text")),
            _text(inputs.get("requested_skill")),
            _text(inputs.get("habit_mode")),
            " ".join(_text(item) for item in _as_list(inputs.get("explicit_skill_calls"))),
        ]
    ).lower()
    return bool(
        inputs.get("delegation_requested")
        or inputs.get("parallel_requested")
        or inputs.get("real_parallel_required")
        or habit_profile_for(inputs.get("habit_mode"))
        or "wuyong-habit" in text
        or "multi-agent" in text
        or "multi agent" in text
        or "多 agent" in text
        or "多agents" in text
        or "并行" in text
    )


def plan_pool_refill(_inputs: dict[str, Any]) -> dict[str, Any]:
    """Parse-compatible tombstone for the retired refill scheduler."""

    return {
        "schema": "wuyong.habit_pool_refill.retired.v1",
        "status": "retired",
        "enabled": False,
        "trigger": "not-required",
        "maintain_until_exhausted": False,
        "spawn_count": 0,
        "reason": "continuous refill and fixed agent pools are retired",
    }


def compute_ultra_effective_target(*_args: Any, **_kwargs: Any) -> int:
    """Legacy helper retained for imports; Ultra no longer declares a target."""

    return 0


def plan_adaptive_concurrency(inputs: dict[str, Any]) -> dict[str, Any]:
    payload = dict(inputs or {})
    requested_skill = _text(payload.get("requested_skill") or payload.get("habit_mode") or CANONICAL_HABIT_SKILL)
    resolution = resolve_habit_request(
        requested_skill,
        _text(payload.get("requested_profile") or payload.get("habit_profile")),
        _text(payload.get("activation_text")),
        payload,
    )
    phase = _text(payload.get("task_phase") or payload.get("phase") or "execution").lower()
    completed_ids = {_text(item) for item in _as_list(payload.get("completed_work_unit_ids")) if _text(item)}
    units, problems = _validate_units(payload.get("ready_work_units"), completed_ids)
    independent, deferred = _select_independent(units, completed_ids) if not problems else ([], [])
    capacity = payload.get("runtime_spawn_capacity")
    if isinstance(capacity, int) and capacity >= 0:
        independent = independent[:capacity]
    active_count = max(0, int(payload.get("active_agent_count") or 0))
    if active_count:
        slots = max(0, (capacity if isinstance(capacity, int) else len(independent)) - active_count)
        independent = independent[:slots]

    real_parallel_required = bool(payload.get("real_parallel_required"))
    explicit_delegation = _explicit_delegation(payload)
    host = _host_capability(payload)
    executable = phase not in NO_SPAWN_PHASES
    parallel_ready = executable and host == "available" and len(independent) >= 2
    if problems:
        decision, status, fallback = "blocked", "blocked", False
    elif parallel_ready:
        decision, status, fallback = "spawn", "allowed", False
    elif real_parallel_required:
        decision, status, fallback = "blocked", "blocked", False
        if host != "available":
            problems.append("real_parallel_required needs real host delegation capability")
        if len(independent) < 2:
            problems.append("real_parallel_required needs at least two independent runnable work units")
    else:
        decision, status = "no_spawn", "allowed"
        fallback = executable and explicit_delegation

    return {
        "schema": SCHEMA,
        **resolution,
        "task_phase": phase,
        "parallel_policy": "parallel-independent-preference",
        "real_parallel_required": real_parallel_required,
        "explicit_delegation_intent": explicit_delegation,
        "explicit_workflow_intent": bool(payload.get("workflow_route_requested") or payload.get("managed_workflow")),
        "workflow_route_requested": bool(payload.get("workflow_route_requested")),
        "host_delegation_capability": host,
        "spawn_driver_status": (
            "available"
            if host == "available"
            else "host_capability_required"
            if real_parallel_required
            else "single_agent_fallback"
        ),
        "spawn_decision": decision,
        "execution_plan_status": status,
        "adaptive_concurrency_status": "retired",
        "adaptive_concurrency_enabled": False,
        "single_agent_fallback": fallback,
        "single_agent_fallback_reason": (
            "no real host delegation capability"
            if host != "available"
            else "fewer than two independent runnable work units"
            if len(independent) < 2
            else ""
        ),
        "runnable_now": independent if decision == "spawn" else [],
        "runnable_now_count": len(independent) if decision == "spawn" else 0,
        "runnable_width": len(independent) if decision == "spawn" else 0,
        "independent_work_unit_count": len(independent),
        "remaining_ready_work_units": deferred,
        "deferred_work_units": deferred,
        "serialization_waves": [],
        "spawn_batch_size": len(independent) if decision == "spawn" else 0,
        "conflict_free_wave_width": len(independent),
        "planning_required": False,
        "problems": problems,
        # Retired scheduler compatibility fields. These values are never gates.
        "agent_floor": 0,
        "agent_floor_semantics": "retired",
        "baseline_target_agent_count": 0,
        "desired_target_agent_count": 0,
        "effective_target_agent_count": 0,
        "declared_target_agent_count": None,
        "concurrent_pool_target": None,
        "continuous_refill_target": None,
        "target_attainment": "retired",
        "target_shortfall": 0,
        "target_shortfall_status": "not-required",
        "spawn_delta": 0,
        "spawn_wave_limit": 0,
        "mode_hard_ceiling": None,
        "no_static_agent_ceiling": True,
        "static_agent_cap_enabled": False,
        "continuous_refill": plan_pool_refill(payload),
        "pool_continuity_status": "retired",
        "active_agent_pool_record": {"status": "retired"},
        "full_load_policy": {"status": "retired", "required": False},
        "full_load_gate_required": False,
        "full_load_gate_status": "not-required",
        "downshift_record": {"status": "retired", "reasons": []},
        "verifier_wave_required": False,
        "verifier_wave_recommendation": {"status": "not-required", "work_units": []},
        "serial_critical_section_status": "not-required",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Plan independent habit delegation")
    parser.add_argument("--input-json", default="")
    args = parser.parse_args(argv)
    try:
        payload = json.loads(args.input_json) if args.input_json else json.load(sys.stdin)
    except (json.JSONDecodeError, OSError) as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False))
        return 2
    print(json.dumps(plan_adaptive_concurrency(payload), ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
