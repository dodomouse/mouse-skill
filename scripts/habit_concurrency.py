#!/usr/bin/env python3
"""Canonical adaptive concurrency policy for Wuyong habit modes."""

from __future__ import annotations

import argparse
import json
import posixpath
from typing import Any


SCHEMA = "wuyong.habit_adaptive_concurrency.v1"
CANONICAL_HABIT_SKILL = "wuyong-habit"
HABIT_PROFILES = ("lite", "full", "ultra")
HABIT_PROFILE_POLICIES = {
    "lite": {
        "agent_floor": 2,
        "baseline_target": 2,
        "mode_hard_ceiling": None,
        "adaptive_concurrency": True,
    },
    "full": {
        "agent_floor": 4,
        "baseline_target": 4,
        "mode_hard_ceiling": None,
        "adaptive_concurrency": True,
    },
    "ultra": {
        "agent_floor": 8,
        "baseline_target": 8,
        "declared_target_agent_count": 8,
        "concurrent_pool_target": 8,
        "continuous_refill_target": 8,
        "mode_hard_ceiling": 8,
        "adaptive_concurrency": True,
    },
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
HABIT_MODE_ALIASES = {
    CANONICAL_HABIT_SKILL: CANONICAL_HABIT_SKILL,
    f"${CANONICAL_HABIT_SKILL}": CANONICAL_HABIT_SKILL,
}
for _profile in HABIT_PROFILES:
    _legacy = f"{CANONICAL_HABIT_SKILL}-{_profile}"
    HABIT_MODE_ALIASES.update(
        {
            _profile: _legacy,
            f"--profile {_profile}": _legacy,
            f"profile={_profile}": _legacy,
            f"模式 {_profile}": _legacy,
            f"模式={_profile}": _legacy,
            _legacy: _legacy,
            f"${_legacy}": _legacy,
        }
    )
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
}
HIGH_RISK_TOKENS = {
    "auth",
    "authentication",
    "security",
    "permission",
    "permissions",
    "token",
    "cookie",
    "oauth",
    "jwt",
    "rbac",
    "database migration",
    "db migration",
    "migration",
    "dependency",
    "lockfile",
    "deploy",
    "release",
    "global config",
}
SERIAL_RESOURCE_CLASSES = {"review", "handoff", "release"}
RESOURCE_CLASS_VALUES = {"readonly", "write_candidate", "verification", "review", "integration", "control", "handoff", "release"}
RISK_LEVEL_VALUES = {"low", "medium", "high", "critical"}
DEPENDENCY_SUCCESS_STATES = {"done", "passed", "success", "succeeded", "complete", "completed", "satisfied", "verified"}
DEPENDENCY_FAILED_STATES = {"fail", "failed", "blocked", "error", "errored", "cancelled", "canceled", "rejected"}


def normalize_habit_mode(value: str | None) -> str:
    raw = str(value or "").strip().lower()
    return HABIT_MODE_ALIASES.get(raw, raw)


def habit_profile_for(value: str | None) -> str:
    normalized = normalize_habit_mode(value)
    if normalized in HABIT_PROFILES:
        return normalized
    if normalized in LEGACY_HABIT_SKILL_PROFILES:
        return LEGACY_HABIT_SKILL_PROFILES[normalized]
    return ""


def legacy_habit_mode_for_profile(profile: str | None) -> str:
    normalized = str(profile or "").strip().lower()
    return f"{CANONICAL_HABIT_SKILL}-{normalized}" if normalized in HABIT_PROFILES else ""


def _profile_from_text(text: str) -> str:
    normalized = text.lower()
    for legacy, profile in LEGACY_HABIT_SKILL_PROFILES.items():
        if legacy in normalized or f"${legacy}" in normalized:
            return profile
    for profile in ("ultra", "full", "lite"):
        if f"模式 {profile}" in normalized or f"模式={profile}" in normalized or f"profile={profile}" in normalized or f"--profile {profile}" in normalized:
            return profile
    if "超并行" in normalized or "adaptive agents" in normalized:
        return "ultra"
    if "full-auto-playdown" in normalized or "auto-within-contract" in normalized:
        return "full"
    for profile in ("ultra", "full", "lite"):
        if profile in normalized:
            return profile
    return ""


def _auto_profile(task_context: dict[str, Any]) -> tuple[str, str, str]:
    phase = _text(task_context.get("task_phase") or task_context.get("phase")).lower()
    route = _text(task_context.get("route_id") or task_context.get("primary_route_id") or task_context.get("wizard_route")).lower()
    task_type = _text(task_context.get("task_type") or task_context.get("intent")).lower()
    execution_status = _text(task_context.get("execution_plan_status")).lower()
    semantic_shards = int_or_none(task_context.get("semantic_shard_count")) or 0
    if execution_status in {"blocked", "planning_required"}:
        return "lite", "execution plan is not runnable", "wizard-route"
    if semantic_shards >= 8 or any(token in task_type for token in ("全仓", "repository-wide", "repo-wide", "code-map", "data flow", "数据流")):
        return "ultra", "large semantic shard slice", "playdown-route" if "playdown" in route else "wizard-route"
    if (
        "playdown" in route
        or bool(task_context.get("formal_playdown_execution"))
        or bool(task_context.get("formal_execution_confirmed"))
        or bool(task_context.get("full_auto_playdown_confirmed"))
        or bool(task_context.get("auto_within_contract_confirmed"))
        or (int_or_none(task_context.get("slice_count") or task_context.get("planned_slice_count")) or 0) > 1
    ):
        return "full", "formal long/playdown execution", "playdown-route" if "playdown" in route else "wizard-route"
    return "lite", "default single slice", "wizard-route" if route else "inherited"


def resolve_habit_request(
    requested_skill: str | None = None,
    requested_profile: str | None = None,
    activation_text: str | None = None,
    task_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Resolve a habit activation into canonical skill plus execution profile.

    Priority:
    1. explicit legacy skill name;
    2. explicit canonical skill profile;
    3. explicit lite/full/ultra semantics;
    4. playdown / wizard route hints;
    5. lite default.
    """

    context = dict(task_context or {})
    raw_skill = str(requested_skill or "").strip()
    normalized_skill = normalize_habit_mode(raw_skill)
    text = str(activation_text or "")
    text_lower = text.lower()

    for legacy, profile in LEGACY_HABIT_SKILL_PROFILES.items():
        if normalized_skill == legacy or legacy in text_lower or f"${legacy}" in text_lower:
            return {
                "canonical_habit_skill": CANONICAL_HABIT_SKILL,
                "habit_profile": profile,
                "requested_skill": legacy,
                "activation_source": "explicit-skill",
                "legacy_alias_used": True,
                "profile_resolution_source": "profile-forced",
                "habit_mode": legacy,
                "compatibility_warning": "legacy habit skill normalized to canonical wuyong-habit profile",
            }

    explicit_profile = habit_profile_for(requested_profile)
    if normalized_skill == CANONICAL_HABIT_SKILL and explicit_profile:
        return {
            "canonical_habit_skill": CANONICAL_HABIT_SKILL,
            "habit_profile": explicit_profile,
            "requested_skill": CANONICAL_HABIT_SKILL,
            "activation_source": "explicit-profile",
            "legacy_alias_used": False,
            "profile_resolution_source": "profile-forced",
            "habit_mode": legacy_habit_mode_for_profile(explicit_profile),
        }

    skill_profile = habit_profile_for(normalized_skill)
    if skill_profile and not raw_skill.startswith("wuyong-habit-"):
        return {
            "canonical_habit_skill": CANONICAL_HABIT_SKILL,
            "habit_profile": skill_profile,
            "requested_skill": CANONICAL_HABIT_SKILL if normalized_skill == CANONICAL_HABIT_SKILL else raw_skill or skill_profile,
            "activation_source": "explicit-profile",
            "legacy_alias_used": False,
            "profile_resolution_source": "profile-forced",
            "habit_mode": legacy_habit_mode_for_profile(skill_profile),
        }

    if raw_skill and normalized_skill != CANONICAL_HABIT_SKILL and not skill_profile:
        return {
            "canonical_habit_skill": CANONICAL_HABIT_SKILL,
            "habit_profile": "",
            "requested_skill": raw_skill,
            "activation_source": "explicit-skill",
            "legacy_alias_used": False,
            "profile_resolution_source": "unknown-skill",
            "habit_mode": normalized_skill,
        }

    text_profile = _profile_from_text(text)
    if text_profile:
        return {
            "canonical_habit_skill": CANONICAL_HABIT_SKILL,
            "habit_profile": text_profile,
            "requested_skill": CANONICAL_HABIT_SKILL if CANONICAL_HABIT_SKILL in text_lower else raw_skill,
            "activation_source": "explicit-profile",
            "legacy_alias_used": False,
            "profile_resolution_source": "activation-text",
            "habit_mode": legacy_habit_mode_for_profile(text_profile),
        }

    auto_profile, reason, source = _auto_profile(context)
    return {
        "canonical_habit_skill": CANONICAL_HABIT_SKILL,
        "habit_profile": auto_profile,
        "requested_skill": CANONICAL_HABIT_SKILL if normalized_skill == CANONICAL_HABIT_SKILL or not raw_skill else raw_skill,
        "activation_source": source,
        "legacy_alias_used": False,
        "profile_resolution_source": reason,
        "habit_mode": legacy_habit_mode_for_profile(auto_profile),
    }


def habit_policy(value: str | None) -> dict[str, Any] | None:
    profile = habit_profile_for(value)
    if not profile and normalize_habit_mode(value) == CANONICAL_HABIT_SKILL:
        profile = "lite"
    return HABIT_PROFILE_POLICIES.get(profile)


def int_or_none(value: Any) -> int | None:
    if value in (None, ""):
        return None
    if isinstance(value, bool):
        return None
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed >= 0 else None


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _text(value: Any) -> str:
    return str(value or "").strip()


def _resource_class(unit: dict[str, Any]) -> str:
    value = _text(unit.get("resource_class") or unit.get("type") or "readonly").lower()
    return value if value in RESOURCE_CLASS_VALUES else "invalid"


def _scope_key(unit: dict[str, Any]) -> str:
    for key in ("scope_key", "scope_glob", "scope", "path", "worktree_id", "candidate_id"):
        value = _text(unit.get(key))
        if value:
            return value
    return _text(unit.get("work_unit_id"))


def _string_list(value: Any) -> tuple[list[str], list[str]]:
    if not isinstance(value, list):
        return [], ["must be a list"]
    items: list[str] = []
    problems: list[str] = []
    seen: set[str] = set()
    for index, raw in enumerate(value):
        item = _text(raw)
        if not item:
            problems.append(f"index:{index} is empty")
            continue
        if item in seen:
            problems.append(f"duplicate value: {item}")
            continue
        seen.add(item)
        normalized = _normalize_plan_path(item)
        items.append(normalized if normalized else item.rstrip("/") if item not in {"/", "."} else item)
    return items, problems


def _normalize_plan_path(value: Any) -> str:
    text = _text(value)
    if not text:
        return ""
    if text in {".", "/"}:
        return text
    slash_text = text.replace("\\", "/")
    while slash_text.startswith("./"):
        slash_text = slash_text[2:]
    prefix = ""
    if slash_text.startswith("//"):
        parts = [part for part in slash_text.lstrip("/").split("/") if part]
        if len(parts) >= 2:
            prefix = "//" + "/".join(part.lower() for part in parts[:2])
            slash_text = "/".join(parts[2:])
        else:
            return "//" + "/".join(part.lower() for part in parts)
    elif len(slash_text) >= 2 and slash_text[1] == ":":
        prefix = slash_text[:2].lower()
        slash_text = slash_text[2:].lstrip("/")
    normalized = posixpath.normpath(slash_text)
    if normalized == ".":
        normalized = ""
    if prefix and normalized:
        return f"{prefix}/{normalized.lower() if prefix.startswith(('//', 'c:', 'd:', 'e:', 'f:')) else normalized}".rstrip("/")
    if prefix:
        return prefix
    return normalized.rstrip("/")


def _path_parts(path: str) -> tuple[str, tuple[str, ...]]:
    normalized = _normalize_plan_path(path)
    if not normalized:
        return "", ()
    if normalized.startswith("//"):
        parts = tuple(part.lower() for part in normalized.lstrip("/").split("/") if part)
        root = "//" + "/".join(parts[:2]) if len(parts) >= 2 else "//" + "/".join(parts)
        return root, parts[2:]
    if len(normalized) >= 2 and normalized[1] == ":":
        return normalized[:2].lower(), tuple(part.lower() for part in normalized[2:].strip("/").split("/") if part)
    if normalized.startswith("/"):
        return "/", tuple(part for part in normalized.strip("/").split("/") if part)
    return "", tuple(part for part in normalized.split("/") if part)


def _path_contains(base: str, path: str) -> bool:
    base_root, base_parts = _path_parts(base)
    path_root, path_parts = _path_parts(path)
    if base_root != path_root:
        return False
    return path_parts[: len(base_parts)] == base_parts


def _path_within_allowed(path: str, allowed_paths: list[str]) -> bool:
    if not path:
        return False
    if any(allowed in {".", "/"} for allowed in allowed_paths):
        return True
    return any(_path_contains(allowed, path) for allowed in allowed_paths)


def _path_violates_no_touch(path: str, no_touch_paths: list[str]) -> bool:
    return any(_paths_overlap(path, blocked_path) for blocked_path in no_touch_paths)


def _write_paths(unit: dict[str, Any]) -> list[str]:
    paths = unit.get("write_paths")
    if not isinstance(paths, list):
        paths = unit.get("paths")
    return sorted({_normalize_plan_path(path) for path in _as_list(paths) if _normalize_plan_path(path)})


def _paths_overlap(left: str, right: str) -> bool:
    if not left or not right:
        return False
    left = _normalize_plan_path(left)
    right = _normalize_plan_path(right)
    if left == right:
        return True
    return _path_contains(left, right) or _path_contains(right, left)


def _runtime_flagged_blocker(metrics: dict[str, Any]) -> list[str]:
    blockers: list[str] = []
    if metrics.get("rate_limit_signal") or metrics.get("rate_limited"):
        blockers.append("rate-limit signal")
    if metrics.get("memory_pressure"):
        blockers.append("memory pressure")
    if metrics.get("cpu_pressure"):
        blockers.append("cpu pressure")
    if metrics.get("agent_failure_rate_high"):
        blockers.append("agent failure rate high")
    if metrics.get("evidence_conflict"):
        blockers.append("evidence conflict")
    if metrics.get("binding_drift"):
        blockers.append("binding drift")
    if metrics.get("stale_evidence"):
        blockers.append("stale evidence")
    if metrics.get("verification_queue_bottleneck"):
        blockers.append("verification queue bottleneck")
    if metrics.get("repeated_duplicate_findings"):
        blockers.append("repeated duplicate findings")
    return blockers


def _normalize_host_delegation_capability(inputs: dict[str, Any]) -> str:
    value = _text(inputs.get("host_delegation_capability") or inputs.get("host_subagent_delegation_capability")).lower()
    if value in {"available", "unavailable", "unknown"}:
        return value
    spawn_status = _text(inputs.get("spawn_driver_status")).lower()
    if spawn_status in {"available", "ready", "host-mediated", "host-mediated-ready"}:
        return "available"
    if spawn_status in {"unavailable", "host_capability_required", "blocked"}:
        return "unavailable"
    if int_or_none(inputs.get("runtime_spawn_capacity")) is not None:
        return "available"
    return "unknown"


def _explicit_delegation_intent(resolution: dict[str, Any], inputs: dict[str, Any]) -> bool:
    profile = _text(resolution.get("habit_profile")).lower()
    activation_source = _text(resolution.get("activation_source")).lower()
    text = " ".join(
        _text(value).lower()
        for value in (
            inputs.get("activation_text"),
            inputs.get("user_text"),
            inputs.get("route_modifier"),
            inputs.get("matched_intent"),
        )
    )
    explicit_skill_calls = " ".join(_text(item).lower() for item in _as_list(inputs.get("explicit_skill_calls")))
    return bool(
        inputs.get("explicit_delegation_intent")
        or inputs.get("continuous_refill")
        or inputs.get("user_requested_multi_agent")
        or (profile in {"full", "ultra"} and activation_source in {"explicit-skill", "explicit-profile"})
        or "wuyong-habit-lite" in text
        or "wuyong-habit-full" in text
        or "wuyong-habit-ultra" in text
        or "wuyong-habit-lite" in explicit_skill_calls
        or "wuyong-habit-full" in explicit_skill_calls
        or "wuyong-habit-ultra" in explicit_skill_calls
        or any(
            token in text
            for token in (
                "multi-agent",
                "multi agent",
                "多 agent",
                "多 agents",
                "并发",
                "并行",
                "尽可能并发",
                "自动并发",
                "自动补位",
                "继续启动",
                "agent 完成后继续启动",
                "parallel",
                "verifier",
                "tournament",
            )
        )
    )


def _explicit_workflow_intent(inputs: dict[str, Any]) -> bool:
    text = " ".join(
        _text(value).lower()
        for value in (
            inputs.get("activation_text"),
            inputs.get("user_text"),
            inputs.get("route_modifier"),
            inputs.get("matched_intent"),
        )
    )
    optional_skills = " ".join(_text(item).lower() for item in _as_list(inputs.get("optional_route_skills")))
    explicit_skill_calls = " ".join(_text(item).lower() for item in _as_list(inputs.get("explicit_skill_calls")))
    return bool(
        inputs.get("explicit_workflow_intent")
        or inputs.get("workflow_route_requested")
        or inputs.get("user_requested_auto_workflow")
        or "workflow-runtime" in text
        or "wuyong-workflow-runtime" in text
        or "workflow" in text
        or "wuyong-workflow-runtime" in optional_skills
        or "wuyong-workflow-runtime" in explicit_skill_calls
    )


def _serial_critical_section_active(inputs: dict[str, Any]) -> bool:
    return _serial_critical_section_status(inputs) == "active"


def _serial_critical_section_status(inputs: dict[str, Any]) -> str:
    status = _text(inputs.get("serial_critical_section_status")).lower()
    if status in {"active", "completed", "inactive"}:
        return status
    if inputs.get("serial_critical_section_active"):
        return "active"
    if inputs.get("serial_critical_section_completed"):
        return "completed"
    return "inactive"


def _finite_capacity_limits(inputs: dict[str, Any], task_agent_ceiling: int | None) -> tuple[list[int], list[str], dict[str, Any]]:
    limits: list[int] = []
    reasons: list[str] = []
    slots: dict[str, Any] = {
        "runtime_spawn_capacity": int_or_none(inputs.get("runtime_spawn_capacity")),
        "rate_limit_slots": int_or_none(inputs.get("rate_limit_slots")),
        "cpu_slots": int_or_none(inputs.get("cpu_slots")),
        "memory_slots": int_or_none(inputs.get("memory_slots")),
        "task_agent_ceiling": task_agent_ceiling,
        "candidate_parallelism": int_or_none(inputs.get("candidate_parallelism_override")) or 2,
        "verification_parallelism": int_or_none(inputs.get("verification_parallelism_override")) or 2,
        "review_parallelism": 1,
        "handoff_parallelism": 1,
        "release_parallelism": 1,
    }
    for key in ("runtime_spawn_capacity", "rate_limit_slots", "cpu_slots", "memory_slots", "task_agent_ceiling"):
        value = slots[key]
        if value is not None:
            limits.append(value)
            reasons.append(f"{key}={value}")
    return limits, reasons, slots


def compute_ultra_effective_target(
    *,
    materialized_ready_work_units: int,
    conflict_free_runnable_width: int,
    runtime_spawn_capacity: int,
    rate_limit_slots: int,
    cpu_slots: int,
    memory_slots: int,
    task_agent_ceiling: int,
    policy_allowed_parallel_width: int,
    risk_allowed_parallel_width: int,
    serial_critical_section_allowed_width: int,
    verification_capacity: int,
) -> tuple[int, list[str], dict[str, int]]:
    """Return the bounded Ultra pool target and every slot tied at the limit."""

    slots = {
        "declared_target_agent_count": 8,
        "materialized_ready_work_units": max(0, int(materialized_ready_work_units)),
        "conflict_free_runnable_width": max(0, int(conflict_free_runnable_width)),
        "runtime_spawn_capacity": max(0, int(runtime_spawn_capacity)),
        "rate_limit_slots": max(0, int(rate_limit_slots)),
        "cpu_slots": max(0, int(cpu_slots)),
        "memory_slots": max(0, int(memory_slots)),
        "task_agent_ceiling": max(0, int(task_agent_ceiling)),
        "policy_allowed_parallel_width": max(0, int(policy_allowed_parallel_width)),
        "risk_allowed_parallel_width": max(0, int(risk_allowed_parallel_width)),
        "serial_critical_section_allowed_width": max(0, int(serial_critical_section_allowed_width)),
        "verification_capacity": max(0, int(verification_capacity)),
    }
    effective = min(slots.values())
    reasons = [
        key
        for key, value in slots.items()
        if key != "declared_target_agent_count" and value == effective and effective < 8
    ]
    return effective, reasons, slots


def _summarize_work_units(units: list[Any]) -> dict[str, Any]:
    valid_units: list[dict[str, Any]] = []
    work_unit_ids: list[str] = []
    scope_keys: list[str] = []
    duplicate_work_units: list[str] = []
    duplicate_scope_keys: list[str] = []
    missing_work_unit_ids: list[int] = []
    missing_scope_keys: list[int] = []
    invalid_write_candidates: list[str] = []
    contract_violations: list[dict[str, Any]] = []
    by_resource: dict[str, int] = {key: 0 for key in sorted(RESOURCE_CLASS_VALUES)}
    by_resource["invalid"] = 0

    def add_violation(index: int, work_unit_id: str, field: str, reason: str) -> None:
        contract_violations.append(
            {
                "index": index,
                "work_unit_id": work_unit_id or f"index:{index}",
                "field": field,
                "reason": reason,
            }
        )

    for index, raw in enumerate(units):
        if not isinstance(raw, dict):
            add_violation(index, "", "work_unit", "must be an object")
            continue
        unit = dict(raw)
        unit["_input_index"] = index
        resource = _resource_class(unit)
        unit["resource_class"] = resource
        work_unit_id = _text(unit.get("work_unit_id"))
        scope_key = _scope_key(unit)

        state = _text(unit.get("state")).lower()
        if state != "ready":
            add_violation(index, work_unit_id, "state", "must be ready")

        raw_resource = _text(raw.get("resource_class")).lower()
        if not raw_resource:
            add_violation(index, work_unit_id, "resource_class", "missing required resource_class")
        elif raw_resource not in RESOURCE_CLASS_VALUES:
            add_violation(index, work_unit_id, "resource_class", f"unknown resource_class: {raw_resource}")

        if "depends_on" not in raw:
            depends_on: list[str] = []
            add_violation(index, work_unit_id, "depends_on", "missing required depends_on list")
        else:
            depends_on, depends_problems = _string_list(raw.get("depends_on"))
            for problem in depends_problems:
                add_violation(index, work_unit_id, "depends_on", problem)
        unit["depends_on"] = depends_on
        unit["_depends_on"] = depends_on

        if "allowed_paths" not in raw:
            allowed_paths: list[str] = []
            add_violation(index, work_unit_id, "allowed_paths", "missing required allowed_paths list")
        else:
            allowed_paths, allowed_problems = _string_list(raw.get("allowed_paths"))
            if not allowed_paths:
                add_violation(index, work_unit_id, "allowed_paths", "must contain at least one path")
            for problem in allowed_problems:
                add_violation(index, work_unit_id, "allowed_paths", problem)
        unit["allowed_paths"] = allowed_paths
        unit["_allowed_paths"] = allowed_paths

        if "no_touch_paths" not in raw:
            no_touch_paths: list[str] = []
            add_violation(index, work_unit_id, "no_touch_paths", "missing required no_touch_paths list")
        else:
            no_touch_paths, no_touch_problems = _string_list(raw.get("no_touch_paths"))
            for problem in no_touch_problems:
                add_violation(index, work_unit_id, "no_touch_paths", problem)
        unit["no_touch_paths"] = no_touch_paths
        unit["_no_touch_paths"] = no_touch_paths

        risk_level = _text(unit.get("risk_level")).lower()
        if risk_level not in RISK_LEVEL_VALUES:
            add_violation(index, work_unit_id, "risk_level", "must be one of low, medium, high, critical")
        unit["risk_level"] = risk_level
        unit["_risk_level"] = risk_level

        verification_hint = unit.get("verification_hint")
        if verification_hint in (None, "", [], {}):
            add_violation(index, work_unit_id, "verification_hint", "missing required verification_hint")

        if not work_unit_id:
            missing_work_unit_ids.append(index)
            add_violation(index, work_unit_id, "work_unit_id", "missing required work_unit_id")
        else:
            if work_unit_id in work_unit_ids and work_unit_id not in duplicate_work_units:
                duplicate_work_units.append(work_unit_id)
                add_violation(index, work_unit_id, "work_unit_id", "duplicate work_unit_id")
            work_unit_ids.append(work_unit_id)
        if not scope_key:
            missing_scope_keys.append(index)
            add_violation(index, work_unit_id, "scope_key", "missing scope_key/scope")
        else:
            if scope_key in scope_keys and scope_key not in duplicate_scope_keys:
                duplicate_scope_keys.append(scope_key)
            scope_keys.append(scope_key)
        if resource == "write_candidate" and not _text(unit.get("worktree_id")):
            invalid_write_candidates.append(work_unit_id or f"index:{index}")
            add_violation(index, work_unit_id, "worktree_id", "write_candidate missing worktree_id")
        by_resource[resource] = by_resource.get(resource, 0) + 1
        unit["_scope_key"] = scope_key
        unit["_write_paths"] = _write_paths(unit)
        for write_path in unit["_write_paths"]:
            if not _path_within_allowed(write_path, allowed_paths):
                add_violation(index, work_unit_id, "allowed_paths", f"write_path outside allowed_paths: {write_path}")
            if _path_violates_no_touch(write_path, no_touch_paths):
                add_violation(index, work_unit_id, "no_touch_paths", f"write_path overlaps no_touch_paths: {write_path}")
        valid_units.append(unit)
    return {
        "valid_units": valid_units,
        "work_unit_ids": work_unit_ids,
        "scope_keys": scope_keys,
        "duplicate_work_unit_ids": duplicate_work_units,
        "duplicate_scope_keys": duplicate_scope_keys,
        "missing_work_unit_indexes": missing_work_unit_ids,
        "missing_scope_key_indexes": missing_scope_keys,
        "invalid_write_candidates": invalid_write_candidates,
        "contract_violations": contract_violations,
        "by_resource": by_resource,
    }


def _conflicts(
    units: list[dict[str, Any]],
    conflict_edges: list[Any],
    *,
    high_risk: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, set[str]]]:
    serialized: list[dict[str, Any]] = []
    graph: dict[str, set[str]] = {
        _text(unit.get("work_unit_id")): set()
        for unit in units
        if _text(unit.get("work_unit_id"))
    }
    conflict_keys: set[tuple[str, str, str]] = set()
    group_keys: set[tuple[str, tuple[str, ...], str]] = set()
    edge_count = 0

    def add_group(reason: str, members: list[str], extra: dict[str, Any] | None = None) -> None:
        clean_members = [_text(member) for member in members if _text(member)]
        if not clean_members:
            return
        extra_key = json.dumps(extra or {}, sort_keys=True)
        key = (reason, tuple(clean_members), extra_key)
        if key in group_keys:
            return
        group_keys.add(key)
        item: dict[str, Any] = {"reason": reason, "members": clean_members}
        if extra:
            item.update(extra)
        serialized.append(item)

    def add_pair(left_id: str, right_id: str, reason: str, extra: dict[str, Any] | None = None, *, emit_group: bool = True) -> None:
        left_key = _text(left_id)
        right_key = _text(right_id)
        if not left_key or not right_key or left_key == right_key:
            return
        ordered = tuple(sorted((left_key, right_key)))
        conflict_key = (ordered[0], ordered[1], reason)
        if conflict_key in conflict_keys:
            return
        conflict_keys.add(conflict_key)
        if left_key in graph and right_key in graph:
            graph[left_key].add(right_key)
            graph[right_key].add(left_key)
        if emit_group:
            add_group(reason, [left_key, right_key], extra)

    for edge in conflict_edges:
        if isinstance(edge, dict):
            left = edge.get("left") or edge.get("from") or edge.get("a")
            right = edge.get("right") or edge.get("to") or edge.get("b")
        elif isinstance(edge, (list, tuple)) and len(edge) >= 2:
            left, right = edge[0], edge[1]
        else:
            continue
        edge_count += 1
        add_pair(_text(left), _text(right), "explicit conflict edge")

    unit_ids = [_text(unit.get("work_unit_id")) for unit in units if _text(unit.get("work_unit_id"))]
    if high_risk and len(unit_ids) > 1:
        add_group("high-risk task serial rule", unit_ids)
        for left_index, left_id in enumerate(unit_ids):
            for right_id in unit_ids[left_index + 1 :]:
                add_pair(left_id, right_id, "high-risk task serial rule", emit_group=False)

    for index, left in enumerate(units):
        left_id = _text(left.get("work_unit_id")) or f"index:{index}"
        left_resource = _resource_class(left)
        if left_resource in SERIAL_RESOURCE_CLASSES:
            add_group(f"{left_resource} is serial", [left_id])
        for right in units[index + 1 :]:
            right_id = _text(right.get("work_unit_id")) or "unknown"
            right_resource = _resource_class(right)
            if _scope_key(left) and _scope_key(left) == _scope_key(right):
                add_pair(left_id, right_id, "shared active scope serialization")
            if left_resource in SERIAL_RESOURCE_CLASSES:
                add_pair(left_id, right_id, f"{left_resource} is serial")
            if right_resource in SERIAL_RESOURCE_CLASSES:
                add_pair(left_id, right_id, f"{right_resource} is serial")
            if _text(left.get("worktree_id")) and _text(left.get("worktree_id")) == _text(right.get("worktree_id")):
                if _is_write_unit(left) or _is_write_unit(right):
                    add_pair(left_id, right_id, "same worktree write/read serialization")
            for left_path in left.get("_write_paths", []):
                path_conflict_recorded = False
                for right_path in right.get("_write_paths", []):
                    if _paths_overlap(left_path, right_path):
                        add_pair(left_id, right_id, "overlapping write paths", {"paths": [left_path, right_path]})
                        path_conflict_recorded = True
                        break
                if path_conflict_recorded:
                    break
            if left_resource == "verification" and right_resource == "verification":
                left_db = _text(left.get("mutable_db_id") or left.get("database_id") or left.get("db_session_id"))
                right_db = _text(right.get("mutable_db_id") or right.get("database_id") or right.get("db_session_id"))
                if left.get("shared_mutable_db") or right.get("shared_mutable_db"):
                    add_pair(left_id, right_id, "shared mutable verification database")
                elif left_db and left_db == right_db:
                    add_pair(left_id, right_id, "same mutable verification database")
                if _text(left.get("browser_session_id")) and _text(left.get("browser_session_id")) == _text(right.get("browser_session_id")):
                    add_pair(left_id, right_id, "same browser session")
    return serialized, {"explicit_conflict_edges": edge_count, "serialized_conflict_count": len(conflict_keys)}, graph


def _is_write_unit(unit: dict[str, Any]) -> bool:
    return _resource_class(unit) == "write_candidate" or bool(unit.get("_write_paths"))


def _dependency_state_sets(inputs: dict[str, Any]) -> tuple[set[str], set[str]]:
    completed: set[str] = set()
    failed: set[str] = set()
    for key in ("completed_work_unit_ids", "satisfied_dependency_ids", "finished_work_unit_ids"):
        completed.update(_text(item) for item in _as_list(inputs.get(key)) if _text(item))
    for key in ("failed_work_unit_ids", "blocked_work_unit_ids"):
        failed.update(_text(item) for item in _as_list(inputs.get(key)) if _text(item))
    statuses = inputs.get("dependency_statuses")
    if not isinstance(statuses, dict):
        statuses = inputs.get("work_unit_statuses")
    if isinstance(statuses, dict):
        for raw_id, raw_status in statuses.items():
            item_id = _text(raw_id)
            status = _text(raw_status).lower()
            if not item_id:
                continue
            if status in DEPENDENCY_SUCCESS_STATES:
                completed.add(item_id)
            elif status in DEPENDENCY_FAILED_STATES:
                failed.add(item_id)
    return completed, failed


def _dependency_layers(units: list[dict[str, Any]], inputs: dict[str, Any]) -> tuple[list[list[dict[str, Any]]], dict[str, Any], list[dict[str, Any]]]:
    unit_by_id = {_text(unit.get("work_unit_id")): unit for unit in units if _text(unit.get("work_unit_id"))}
    order = {unit_id: index for index, unit_id in enumerate(unit_by_id)}
    completed, failed = _dependency_state_sets(inputs)
    blockers: list[dict[str, Any]] = []
    graph: dict[str, set[str]] = {unit_id: set() for unit_id in unit_by_id}
    indegree: dict[str, int] = {unit_id: 0 for unit_id in unit_by_id}
    edge_count = 0

    def block(work_unit_id: str, reason: str, dependency_id: str = "") -> None:
        item: dict[str, Any] = {"work_unit_id": work_unit_id, "reason": reason}
        if dependency_id:
            item["dependency_id"] = dependency_id
        blockers.append(item)

    for unit_id, unit in unit_by_id.items():
        if unit_id in failed:
            block(unit_id, "work unit marked failed")
        for dependency_id in unit.get("_depends_on", []):
            dep = _text(dependency_id)
            if not dep:
                continue
            if dep in failed:
                block(unit_id, "failed dependency", dep)
            elif dep in unit_by_id:
                if unit_id not in graph[dep]:
                    graph[dep].add(unit_id)
                    indegree[unit_id] += 1
                    edge_count += 1
            elif dep in completed:
                continue
            else:
                block(unit_id, "missing dependency", dep)

    if blockers:
        return [], {"dependency_status": "blocked", "dependency_edge_count": edge_count, "dependency_blockers": blockers}, blockers

    layers: list[list[dict[str, Any]]] = []
    ready = sorted([unit_id for unit_id, degree in indegree.items() if degree == 0], key=lambda item: order[item])
    processed: set[str] = set()
    while ready:
        current_level = ready
        layers.append([unit_by_id[unit_id] for unit_id in current_level])
        processed.update(current_level)
        next_ready: list[str] = []
        for unit_id in current_level:
            for child in sorted(graph[unit_id], key=lambda item: order[item]):
                indegree[child] -= 1
                if indegree[child] == 0:
                    next_ready.append(child)
        ready = sorted(next_ready, key=lambda item: order[item])

    if len(processed) != len(unit_by_id):
        cycle_ids = [unit_id for unit_id in unit_by_id if unit_id not in processed]
        blockers = [{"work_unit_id": unit_id, "reason": "dependency cycle"} for unit_id in cycle_ids]
        return [], {
            "dependency_status": "blocked",
            "dependency_edge_count": edge_count,
            "dependency_blockers": blockers,
            "cycle_work_unit_ids": cycle_ids,
        }, blockers

    return layers, {
        "dependency_status": "ok",
        "dependency_edge_count": edge_count,
        "dependency_level_count": len(layers),
        "dependency_levels": [
            [_text(unit.get("work_unit_id")) for unit in layer if _text(unit.get("work_unit_id"))]
            for layer in layers
        ],
        "external_satisfied_dependency_ids": sorted(completed),
    }, []


def _role_for_unit(unit: dict[str, Any], index: int) -> str:
    kind = _work_unit_kind(unit)
    if kind == "auditor":
        return "Independent Auditor Agent"
    if kind == "verifier":
        return "Verification Agent"
    resource = _resource_class(unit)
    if resource == "write_candidate":
        return "Candidate Implementation Agent"
    if resource == "review":
        return "Independent Reviewer Agent"
    if resource == "integration":
        return "Integration / Synthesis Agent"
    if resource == "control":
        return "Scope / Boundary Agent"
    return f"Readonly Semantic Shard Agent {index + 1}"


def _unit_descriptor(unit: dict[str, Any], index: int, reason: str | None = None) -> dict[str, Any]:
    item: dict[str, Any] = {
        "work_unit_id": _text(unit.get("work_unit_id")),
        "role": _role_for_unit(unit, index),
        "scope_key": unit.get("_scope_key") or _scope_key(unit),
        "resource_class": _resource_class(unit),
        "refill_unit_kind": _work_unit_kind(unit),
    }
    if reason:
        item["deferred_reason"] = reason
    return item


def _awaiting_result_descriptor(unit: dict[str, Any], index: int) -> dict[str, Any]:
    item = _unit_descriptor(unit, index)
    item["state"] = "awaiting-result"
    for field in ("assignment_id", "runtime_agent_id", "spawn_call_id", "status"):
        value = _text(unit.get(field))
        if value:
            item[field] = value
    evidence_links = [link for link in _as_list(unit.get("evidence_links")) if _text(link)]
    if evidence_links:
        item["evidence_links"] = evidence_links
    return item


def _execution_candidates(
    units: list[dict[str, Any]],
    contract_violations: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    candidates: list[dict[str, Any]] = []
    deferred: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    violations_by_key: dict[str, list[str]] = {}
    for violation in contract_violations:
        work_unit_id = _text(violation.get("work_unit_id"))
        index = _text(violation.get("index"))
        key = work_unit_id if work_unit_id and not work_unit_id.startswith("index:") else f"index:{index}"
        violations_by_key.setdefault(key, []).append(f"{violation.get('field')}: {violation.get('reason')}")
    for index, unit in enumerate(units):
        work_unit_id = _text(unit.get("work_unit_id"))
        scope_key = _text(unit.get("_scope_key") or _scope_key(unit))
        reasons: list[str] = []
        violation_key = work_unit_id or f"index:{unit.get('_input_index', index)}"
        reasons.extend(violations_by_key.get(violation_key, []))
        if not work_unit_id:
            reasons.append("missing work_unit_id")
        elif work_unit_id in seen_ids:
            reasons.append("duplicate work_unit_id")
        if not scope_key:
            reasons.append("missing scope_key")
        if _resource_class(unit) == "write_candidate" and not _text(unit.get("worktree_id")):
            reasons.append("write_candidate missing worktree_id")
        if reasons:
            deferred.append(_unit_descriptor(unit, index, "; ".join(reasons)))
            continue
        seen_ids.add(work_unit_id)
        candidates.append(unit)
    return candidates, deferred


def _serial_allowed_unit(unit: dict[str, Any]) -> bool:
    resource = _resource_class(unit)
    return resource in {"readonly", "verification", "review"} and not _is_write_unit(unit)


def _spawn_wave_limit(normalized_mode: str, current_active: int, baseline: int, effective_target: int) -> int:
    del normalized_mode, current_active
    return max(0, int(effective_target or 0), int(baseline or 0))


def _resource_wave_limit(resource: str, resource_slots: dict[str, Any]) -> int | None:
    if resource == "write_candidate":
        return int(resource_slots.get("candidate_parallelism") or 2)
    if resource == "verification":
        return int(resource_slots.get("verification_parallelism") or 2)
    if resource in SERIAL_RESOURCE_CLASSES:
        return 1
    return None


def _can_join_wave(
    unit: dict[str, Any],
    wave: list[dict[str, Any]],
    conflict_graph: dict[str, set[str]],
    resource_slots: dict[str, Any],
    *,
    high_risk: bool,
) -> bool:
    if not wave:
        return True
    if high_risk:
        return False
    resource = _resource_class(unit)
    if resource in SERIAL_RESOURCE_CLASSES:
        return False
    if any(_resource_class(existing) in SERIAL_RESOURCE_CLASSES for existing in wave):
        return False
    unit_id = _text(unit.get("work_unit_id"))
    for existing in wave:
        existing_id = _text(existing.get("work_unit_id"))
        if existing_id in conflict_graph.get(unit_id, set()):
            return False
    resource_limit = _resource_wave_limit(resource, resource_slots)
    if resource_limit is not None:
        resource_count = sum(1 for existing in wave if _resource_class(existing) == resource)
        if resource_count >= resource_limit:
            return False
    return True


def _build_serialization_waves(
    units: list[dict[str, Any]],
    conflict_graph: dict[str, set[str]],
    resource_slots: dict[str, Any],
    *,
    high_risk: bool,
) -> list[list[dict[str, Any]]]:
    waves: list[list[dict[str, Any]]] = []
    for unit in units:
        placed = False
        for wave in waves:
            if _can_join_wave(unit, wave, conflict_graph, resource_slots, high_risk=high_risk):
                wave.append(unit)
                placed = True
                break
        if not placed:
            waves.append([unit])
    return waves


def _build_dependency_aware_waves(
    dependency_layers: list[list[dict[str, Any]]],
    conflict_graph: dict[str, set[str]],
    resource_slots: dict[str, Any],
    *,
    high_risk: bool,
) -> list[list[dict[str, Any]]]:
    waves: list[list[dict[str, Any]]] = []
    for layer in dependency_layers:
        waves.extend(_build_serialization_waves(layer, conflict_graph, resource_slots, high_risk=high_risk))
    return waves


def _wave_records(waves: list[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    return [
        {
            "wave_index": index + 1,
            "runnable_width": len(wave),
            "work_unit_ids": [_text(unit.get("work_unit_id")) for unit in wave if _text(unit.get("work_unit_id"))],
            "work_units": [_unit_descriptor(unit, unit_index) for unit_index, unit in enumerate(wave)],
        }
        for index, wave in enumerate(waves)
    ]


def _deferred_reason_for_unit(
    unit: dict[str, Any],
    *,
    first_wave_ids: set[str],
    runnable_ids: set[str],
    wave_index_by_id: dict[str, int],
    effective_unit_ids: set[str],
    spawn_delta: int,
    runnable_width: int,
) -> str:
    work_unit_id = _text(unit.get("work_unit_id"))
    if work_unit_id in runnable_ids:
        return ""
    if work_unit_id not in effective_unit_ids:
        return "outside_effective_target"
    wave_index = wave_index_by_id.get(work_unit_id)
    if wave_index and wave_index > 1:
        return f"serialization_wave_{wave_index}"
    if work_unit_id in first_wave_ids and spawn_delta == 0:
        return "no_spawn_delta"
    if work_unit_id in first_wave_ids and runnable_width:
        return "bounded_spawn_wave_limit"
    return "deferred"


def _work_unit_kind(unit: dict[str, Any]) -> str:
    resource = _resource_class(unit)
    role = _text(unit.get("role")).lower()
    if resource == "verification" or "verifier" in role or "verification" in role:
        return "verifier"
    if resource == "review" or "auditor" in role or "audit" in role:
        return "auditor"
    return "worker"


def _refill_unit_kind(units: list[dict[str, Any]]) -> str:
    kinds = {_text(unit.get("refill_unit_kind")) or _work_unit_kind(unit) for unit in units}
    if not kinds:
        return ""
    return next(iter(kinds)) if len(kinds) == 1 else "mixed"


def _continuous_refill_trigger(inputs: dict[str, Any], explicit_delegation_intent: bool, explicit_workflow_intent: bool, closed_agent_count: int) -> str:
    legacy_exit_observed = False
    for item in _as_list(inputs.get("agent_exit_events")):
        if not isinstance(item, dict):
            legacy_exit_observed = True
            continue
        legacy_status = _text(item.get("event_type") or item.get("event") or item.get("status")).lower()
        # Legacy identity-only exits remain valid; an explicit stale observation does not release a slot.
        if not legacy_status or legacy_status in {"completed", "failed", "closed", "cancelled", "cleaned"}:
            legacy_exit_observed = True
    terminal_events: list[str] = []
    for item in _as_list(inputs.get("agent_terminal_events")):
        if isinstance(item, dict):
            terminal_events.append(_text(item.get("event_type") or item.get("event") or item.get("status")).lower())
        else:
            terminal_events.append(_text(item).lower())
    canonical_terminal_observed = any(
        event in {"completed", "failed", "closed", "cancelled", "cleaned"}
        for event in terminal_events
    )
    terminal_count_observed = any(
        int_or_none(inputs.get(key))
        for key in (
            "completed_agent_count",
            "failed_agent_count",
            "cancelled_agent_count",
            "cleaned_agent_count",
        )
    )
    if legacy_exit_observed or canonical_terminal_observed or closed_agent_count > 0 or terminal_count_observed:
        return "agent_exit"
    if _serial_critical_section_status(inputs) == "completed":
        return "post_critical_section"
    if inputs.get("post_wave") or _text(inputs.get("continuity_gate_trigger")).lower() == "post_wave":
        return "post_wave"
    if inputs.get("post_cleanup") or _text(inputs.get("continuity_gate_trigger")).lower() == "post_cleanup":
        return "post_cleanup"
    if _text(inputs.get("task_phase")).lower() in {"resume", "re-entry", "reentry"}:
        return "resume"
    if explicit_workflow_intent or inputs.get("workflow_route_requested"):
        return "workflow_runtime"
    if explicit_delegation_intent or inputs.get("user_requested_multi_agent"):
        return "explicit_multi_agent"
    return "not_required"


def plan_pool_refill(inputs: dict[str, Any]) -> dict[str, Any]:
    enabled = bool(inputs.get("enabled"))
    current_active = int(int_or_none(inputs.get("current_active_agent_count")) or 0)
    target = int(int_or_none(inputs.get("target_agent_count")) or 0)
    available_slots = int_or_none(inputs.get("available_agent_slots"))
    if available_slots is None:
        available_slots = max(0, target - current_active)
    remaining_units = [item for item in _as_list(inputs.get("remaining_ready_work_units")) if isinstance(item, dict)]
    refill_units = [item for item in _as_list(inputs.get("refill_work_units")) if isinstance(item, dict)]
    no_refill_reasons = list(dict.fromkeys(_text(item) for item in _as_list(inputs.get("no_refill_reasons")) if _text(item)))
    host_delegation_capability = _text(inputs.get("host_delegation_capability")).lower()
    trigger = _text(inputs.get("trigger")) or "not_required"
    remaining_count = int(int_or_none(inputs.get("remaining_ready_work_unit_count")) or len(remaining_units))
    remaining_parallel = int(int_or_none(inputs.get("remaining_parallel_work_unit_count")) or len(refill_units))
    refill_batch_size = int(int_or_none(inputs.get("refill_batch_size")) or len(refill_units))
    blocking_no_refill_reasons = [reason for reason in no_refill_reasons if reason != "target_agent_count_reached"]

    if not enabled:
        status = "not_required"
    elif host_delegation_capability and host_delegation_capability != "available":
        status = "host_capability_required"
    elif refill_batch_size > 0:
        status = "refill_required" if trigger in {"agent_exit", "post_wave", "post_cleanup", "post_critical_section", "resume"} else "refill_ready"
    elif not remaining_count:
        status = "exhausted"
    elif blocking_no_refill_reasons:
        status = "blocked"
    else:
        status = "not_required"

    if status == "blocked" and any("host_capability_required" in reason for reason in no_refill_reasons):
        status = "host_capability_required"
    refill_reason = _text(inputs.get("refill_reason"))
    if not refill_reason:
        if status in {"refill_required", "refill_ready"}:
            refill_reason = "active agent pool below target and ready work units remain"
        elif status == "not_required" and "target_agent_count_reached" in no_refill_reasons:
            refill_reason = "target agent count reached"
        elif no_refill_reasons:
            refill_reason = no_refill_reasons[0]
        elif status == "exhausted":
            refill_reason = "ready work units exhausted"
        else:
            refill_reason = "continuous refill not required"
    refill_dispatchable = status in {"refill_required", "refill_ready"}
    required_slots = min(refill_batch_size, len(refill_units)) if refill_dispatchable else 0
    required_work_unit_ids = [
        _text(unit.get("work_unit_id"))
        for unit in refill_units[:required_slots]
        if _text(unit.get("work_unit_id"))
    ]
    if refill_dispatchable:
        host_action = "dispatch-refill-now"
    elif status in {"not_required", "exhausted"} and current_active > 0:
        host_action = "wait-for-any-terminal-event"
    elif status == "exhausted":
        host_action = "stop-refill"
    elif status == "host_capability_required":
        host_action = "record-downshift"
    elif status == "blocked":
        host_action = "wait-for-blocker-resolution"
    else:
        host_action = "not-required"
    return {
        "enabled": enabled,
        "status": status,
        "trigger": trigger,
        "target_agent_count": target,
        "current_active_agent_count": current_active,
        "available_agent_slots": int(available_slots),
        "remaining_ready_work_unit_count": remaining_count,
        "remaining_parallel_work_unit_count": remaining_parallel,
        "refill_batch_size": refill_batch_size if status in {"refill_required", "refill_ready"} else 0,
        "refill_work_units": refill_units if status in {"refill_required", "refill_ready"} else [],
        "refill_unit_kind": _refill_unit_kind(refill_units) if status in {"refill_required", "refill_ready"} else "",
        "refill_reason": refill_reason,
        "no_refill_reasons": no_refill_reasons,
        "maintain_until_exhausted": bool(inputs.get("maintain_until_exhausted") or enabled),
        "host_dispatch_contract": {
            "strategy": "event-driven-slot-refill",
            "completion_wait_mode": "any-agent-terminal-event",
            "wait_for_all_before_refill": False,
            "terminal_events": ["completed", "failed", "closed", "cancelled", "cleaned"],
            "stale_event_action": "cleanup-or-reattach-before-slot-release",
            "rerun_continuity_gate_after_each_terminal_event": True,
            "dispatch_preference": ["followup_task", "spawn_agent"],
            "reuse_just_idled_agent_first": True,
            "assignment_identity_required": True,
            "assignment_identity_field": "assignment_id",
            "followup_requires_unique_assignment_id": True,
            "host_inventory_required": True,
            "dispatch_ack_required": True,
            "terminal_event_host_confirmation_required": True,
            "full_load_gate_required": enabled and target > 0,
            "full_load_scope": "effective_target_agent_count",
            "host_capacity_snapshot_required": True,
            "checkpoint_nonce_required": True,
            "inventory_epoch_monotonic_required": True,
            "dispatch_ack_epoch_nonnegative": True,
            "dispatch_ack_identity_unique": True,
            "invalid_inventory_blocks_dispatch": True,
            "unresolved_stale_allowed_actions": ["cleanup-or-reattach-stale", "refresh-host-inventory"],
            "host_observer_in_repository": False,
            "ownership_fields_required": ["task_id", "run_id", "slice_id", "slice_contract_hash", "lease_epoch"],
            "full_load_enforced_phases": ["execution", "resume", "resume-preflight", "re-entry", "takeover"],
            "post_dispatch_inventory_epoch_required": True,
            "terminal_replacement_chain_required": True,
            "host_connector_missing_status": "host_capability_required",
            "no_avoidable_idle_slot": True,
            "physical_zero_gap_guarantee": False,
            "required_slots": required_slots,
            "required_work_unit_ids": required_work_unit_ids,
            "host_action": host_action,
            "refill_until": "ready-and-inflight-work-units-exhausted",
            "contract_generator_invokes_collaboration_tools": False,
        },
    }


def plan_adaptive_concurrency(inputs: dict[str, Any]) -> dict[str, Any]:
    """Return a deterministic finite concurrency plan for one habit run."""

    inputs = dict(inputs or {})
    resolution = resolve_habit_request(
        requested_skill=inputs.get("requested_skill") or inputs.get("habit_mode") or inputs.get("habit_skill"),
        requested_profile=inputs.get("requested_profile") or inputs.get("habit_profile") or inputs.get("profile"),
        activation_text=inputs.get("activation_text") or inputs.get("user_text") or "",
        task_context=inputs,
    )
    normalized_mode = resolution["habit_mode"]
    habit_profile = resolution["habit_profile"]
    policy = HABIT_PROFILE_POLICIES.get(habit_profile)
    explicit_delegation_intent = _explicit_delegation_intent(resolution, inputs)
    explicit_workflow_intent = _explicit_workflow_intent(inputs)
    workflow_route_requested = bool(inputs.get("workflow_route_requested") or explicit_workflow_intent)
    continuous_refill_enabled = bool(
        inputs.get("continuous_refill")
        or explicit_delegation_intent
        or explicit_workflow_intent
        or workflow_route_requested
        or inputs.get("user_requested_multi_agent")
    )
    host_delegation_capability = _normalize_host_delegation_capability(inputs)
    current_active = int_or_none(inputs.get("active_agent_count")) or int_or_none(inputs.get("current_active_agent_count")) or 0
    runtime_metrics = inputs.get("runtime_metrics") if isinstance(inputs.get("runtime_metrics"), dict) else {}
    task_phase = _text(inputs.get("task_phase")).lower()
    task_type = _text(inputs.get("task_type")).lower()
    risk_level = _text(inputs.get("risk_level")).lower()
    global_allowed_paths = _as_list(inputs.get("allowed_paths"))
    global_no_touch_paths = _as_list(inputs.get("no_touch_paths"))
    awaiting_result_by_id: dict[str, dict[str, Any]] = {}
    for raw_unit in _as_list(inputs.get("awaiting_result_work_units")):
        if not isinstance(raw_unit, dict):
            continue
        work_unit_id = _text(raw_unit.get("work_unit_id"))
        if not work_unit_id or work_unit_id in awaiting_result_by_id:
            continue
        unit = dict(raw_unit)
        unit["work_unit_id"] = work_unit_id
        unit["state"] = "awaiting-result"
        unit["_scope_key"] = _scope_key(unit)
        unit["_write_paths"] = _write_paths(unit)
        awaiting_result_by_id[work_unit_id] = unit
    for raw_work_unit_id in _as_list(inputs.get("awaiting_result_work_unit_ids")):
        work_unit_id = _text(raw_work_unit_id)
        if not work_unit_id or work_unit_id in awaiting_result_by_id:
            continue
        awaiting_result_by_id[work_unit_id] = {
            "work_unit_id": work_unit_id,
            "state": "awaiting-result",
            "resource_class": "readonly",
            "_scope_key": "",
            "_write_paths": [],
        }
    awaiting_result_work_unit_ids = list(awaiting_result_by_id)
    awaiting_result_id_set = set(awaiting_result_work_unit_ids)
    awaiting_result_work_units = [
        _awaiting_result_descriptor(unit, index)
        for index, unit in enumerate(awaiting_result_by_id.values())
    ]
    awaiting_result_ready_deferred_units: list[dict[str, Any]] = []
    awaiting_result_ready_deferred_ids: set[str] = set()
    raw_ready_units: list[Any] = []
    seen_raw_work_unit_ids: set[str] = set()
    for source_key in ("ready_work_units", "remaining_ready_work_units"):
        for index, raw_unit in enumerate(_as_list(inputs.get(source_key))):
            if isinstance(raw_unit, dict):
                work_unit_id = _text(raw_unit.get("work_unit_id"))
                if work_unit_id in awaiting_result_id_set:
                    if work_unit_id not in awaiting_result_ready_deferred_ids:
                        awaiting_result_ready_deferred_units.append(_unit_descriptor(raw_unit, index, "awaiting_result"))
                        awaiting_result_ready_deferred_ids.add(work_unit_id)
                    continue
                if work_unit_id:
                    if work_unit_id in seen_raw_work_unit_ids:
                        continue
                    seen_raw_work_unit_ids.add(work_unit_id)
            raw_ready_units.append(raw_unit)
    for index, raw_unit in enumerate(_as_list(inputs.get("deferred_work_units"))):
        if not isinstance(raw_unit, dict) or _text(raw_unit.get("state")).lower() != "ready":
            continue
        work_unit_id = _text(raw_unit.get("work_unit_id"))
        if work_unit_id in awaiting_result_id_set:
            if work_unit_id not in awaiting_result_ready_deferred_ids:
                awaiting_result_ready_deferred_units.append(_unit_descriptor(raw_unit, index, "awaiting_result"))
                awaiting_result_ready_deferred_ids.add(work_unit_id)
            continue
        if work_unit_id:
            if work_unit_id in seen_raw_work_unit_ids:
                continue
            seen_raw_work_unit_ids.add(work_unit_id)
        raw_ready_units.append(raw_unit)
    normalized_ready_units: list[Any] = []
    for raw_unit in raw_ready_units:
        if not isinstance(raw_unit, dict):
            normalized_ready_units.append(raw_unit)
            continue
        unit = dict(raw_unit)
        if global_allowed_paths and "allowed_paths" not in unit:
            unit["allowed_paths"] = list(global_allowed_paths)
        if global_no_touch_paths:
            unit_no_touch = list(_as_list(unit.get("no_touch_paths")))
            unit["no_touch_paths"] = [*unit_no_touch, *global_no_touch_paths]
        normalized_ready_units.append(unit)
    completed_work_unit_ids, failed_work_unit_ids = _dependency_state_sets(inputs)
    terminal_deferred_units: list[dict[str, Any]] = []
    if normalized_ready_units:
        terminal_filtered_ready_units: list[Any] = []
        for index, raw_unit in enumerate(normalized_ready_units):
            if isinstance(raw_unit, dict):
                work_unit_id = _text(raw_unit.get("work_unit_id"))
                if work_unit_id in completed_work_unit_ids:
                    terminal_deferred_units.append(_unit_descriptor(raw_unit, index, "already_completed"))
                    continue
                if work_unit_id in failed_work_unit_ids:
                    terminal_deferred_units.append(_unit_descriptor(raw_unit, index, "already_failed"))
                    continue
            terminal_filtered_ready_units.append(raw_unit)
        normalized_ready_units = terminal_filtered_ready_units
    ready_units_summary = _summarize_work_units(normalized_ready_units)
    valid_units = ready_units_summary["valid_units"]
    contract_violations = ready_units_summary["contract_violations"]
    active_context_units: list[dict[str, Any]] = []
    seen_active_context_ids: set[str] = set()
    for source_key in ("active_work_units", "inflight_work_units"):
        for raw_unit in _as_list(inputs.get(source_key)):
            if not isinstance(raw_unit, dict):
                continue
            work_unit_id = _text(raw_unit.get("work_unit_id"))
            if not work_unit_id or work_unit_id in seen_active_context_ids:
                continue
            unit = dict(raw_unit)
            unit["work_unit_id"] = work_unit_id
            unit["_scope_key"] = _scope_key(unit)
            unit["_write_paths"] = _write_paths(unit)
            active_context_units.append(unit)
            seen_active_context_ids.add(work_unit_id)
    for raw_agent in _as_list(inputs.get("active_agents")):
        if not isinstance(raw_agent, dict):
            continue
        raw_unit = raw_agent.get("work_unit") if isinstance(raw_agent.get("work_unit"), dict) else raw_agent
        work_unit_id = _text(raw_unit.get("work_unit_id"))
        if not work_unit_id or work_unit_id in seen_active_context_ids:
            continue
        unit = dict(raw_unit)
        unit["work_unit_id"] = work_unit_id
        unit["_scope_key"] = _scope_key(unit)
        unit["_write_paths"] = _write_paths(unit)
        active_context_units.append(unit)
        seen_active_context_ids.add(work_unit_id)
    task_agent_ceiling = int_or_none(inputs.get("task_agent_ceiling"))
    closed_agent_count = int_or_none(inputs.get("closed_agent_count")) or 0
    remaining_readonly_verifier_units = int_or_none(inputs.get("remaining_readonly_verifier_units")) or 0
    remaining_readonly_auditor_units = int_or_none(inputs.get("remaining_readonly_auditor_units")) or 0
    serial_critical_section_status = _serial_critical_section_status(inputs)
    serial_critical_active = serial_critical_section_status == "active"

    if policy is None:
        return {
            "schema": SCHEMA,
            "canonical_habit_skill": CANONICAL_HABIT_SKILL,
            "habit_profile": habit_profile,
            "requested_skill": resolution["requested_skill"],
            "legacy_alias_used": resolution["legacy_alias_used"],
            "activation_source": resolution["activation_source"],
            "profile_resolution_source": resolution["profile_resolution_source"],
            "habit_mode": normalized_mode,
            "agent_floor": None,
            "baseline_target_agent_count": None,
            "mode_hard_ceiling": None,
            "task_agent_ceiling": task_agent_ceiling,
            "desired_target_agent_count": 0,
            "effective_target_agent_count": 0,
            "current_active_agent_count": current_active,
            "available_runtime_slots": 0,
            "spawn_delta": 0,
            "spawn_batch_size": 0,
            "spawn_decision": "blocked",
            "activation_floor_satisfied": False,
            "target_attainment": "blocked",
            "scale_decision": "blocked",
            "upshift_reasons": [],
            "downshift_reasons": ["unknown habit mode"],
            "primary_downshift_reason": "unknown habit mode",
            "capacity_limit_reasons": [],
            "parallel_groups": [],
            "serialized_groups": [],
            "runnable_now": [],
            "deferred_work_units": [],
            "blocked_work_units": [],
            "serialization_waves": [],
            "runnable_width": 0,
            "conflict_free_wave_width": 0,
            "runnable_now_count": 0,
            "spawn_wave_limit": 0,
            "execution_plan_status": "blocked",
            "planning_required": False,
            "resource_slots": {},
            "conflict_summary": {},
            "dependency_summary": {"dependency_status": "not_evaluated"},
            "work_unit_contract_status": "not_evaluated",
            "work_unit_contract_violations": [],
            "estimated_bottleneck": "unknown habit mode",
            "agent_role_plan": [],
            "no_static_agent_ceiling": True,
            "static_agent_cap_enabled": False,
            "adaptive_concurrency_status": "blocked",
            "task_ceiling_status": "not_applicable",
            "explicit_delegation_intent": explicit_delegation_intent,
            "explicit_workflow_intent": explicit_workflow_intent,
            "workflow_route_requested": workflow_route_requested,
            "host_delegation_capability": host_delegation_capability,
            "spawn_driver_status": "blocked",
            "awaiting_result_work_unit_count": len(awaiting_result_work_units),
            "awaiting_result_work_unit_ids": awaiting_result_work_unit_ids,
            "awaiting_result_work_units": awaiting_result_work_units,
            "awaiting_result_dependency_blockers": [],
            "active_agent_pool_record": {
                "current_active_agent_count": current_active,
                "closed_agent_count": closed_agent_count,
                "awaiting_result_work_unit_count": len(awaiting_result_work_units),
                "awaiting_result_work_unit_ids": awaiting_result_work_unit_ids,
                "awaiting_result_work_units": awaiting_result_work_units,
                "awaiting_result_dependency_blockers": [],
                "remaining_readonly_verifier_units": remaining_readonly_verifier_units,
                "remaining_readonly_auditor_units": remaining_readonly_auditor_units,
            },
            "serial_critical_section_status": serial_critical_section_status,
            "verifier_wave_required": False,
            "verifier_wave_recommendation": {"status": "not_required", "work_units": []},
            "pool_continuity_status": "blocked",
            "continuous_refill": plan_pool_refill(
                {
                    "enabled": continuous_refill_enabled,
                    "trigger": "not_required",
                    "target_agent_count": 0,
                    "current_active_agent_count": current_active,
                    "available_agent_slots": 0,
                    "remaining_ready_work_unit_count": 0,
                    "remaining_parallel_work_unit_count": 0,
                    "refill_batch_size": 0,
                    "refill_work_units": [],
                    "host_delegation_capability": host_delegation_capability,
                    "no_refill_reasons": ["unknown habit mode"],
                }
            ),
            "next_wave_work_units": [],
            "downshift_record": {
                "required": True,
                "status": "blocked",
                "downshift_status": "blocked",
                "trigger": "unknown_habit_mode",
                "reasons": ["unknown habit mode"],
                "downshift_reasons": ["unknown habit mode"],
                "refill_attempted": False,
                "refill_decision": "blocked",
                "evidence_requirement": "runtime_agent_id or spawn_call_id for real delegation",
            },
        }

    floor = int(policy["agent_floor"])
    baseline = int(policy["baseline_target"])
    no_spawn_phase = task_phase in NO_SPAWN_PHASES
    semantic_shards = int_or_none(inputs.get("semantic_shard_count")) or 0
    additional_specialists = int_or_none(inputs.get("additional_specialist_count")) or 0
    explicit_counts = [
        int_or_none(inputs.get("readonly_ready_count")) or 0,
        int_or_none(inputs.get("write_candidate_ready_count")) or 0,
        int_or_none(inputs.get("verification_ready_count")) or 0,
        int_or_none(inputs.get("review_ready_count")) or 0,
    ]
    ready_count = max(len(valid_units), semantic_shards, sum(explicit_counts))
    explicit_target = int_or_none(inputs.get("target_agents")) or int_or_none(inputs.get("desired_target_agent_count"))
    if no_spawn_phase:
        desired = 0
    elif habit_profile == "ultra":
        desired = 8
    elif explicit_target is not None:
        desired = max(baseline, explicit_target)
    elif ready_count:
        desired = max(baseline, ready_count)
    else:
        desired = baseline

    high_risk = risk_level in {"high", "critical"} or any(token in task_type for token in HIGH_RISK_TOKENS)
    high_risk = high_risk or any(unit.get("risk_level") in {"high", "critical"} for unit in valid_units)
    explicit_risk_allowed_parallel_width = int_or_none(inputs.get("risk_allowed_parallel_width"))
    high_risk_serial = high_risk and not (habit_profile == "ultra" and explicit_risk_allowed_parallel_width is not None)
    executable_candidates, invalid_deferred_units = _execution_candidates(valid_units, contract_violations)
    blocking_contract_violations = list(contract_violations)
    awaiting_result_dependency_waiting_units: list[dict[str, Any]] = []
    awaiting_result_dependency_deferred_units: list[dict[str, Any]] = []
    awaiting_result_dependency_blockers: list[dict[str, Any]] = []
    dependency_candidates = list(executable_candidates)
    if not blocking_contract_violations and awaiting_result_id_set:
        awaiting_dependency_ids: set[str] = set()
        changed = True
        while changed:
            changed = False
            dependency_barrier_ids = awaiting_result_id_set | awaiting_dependency_ids
            for unit in executable_candidates:
                work_unit_id = _text(unit.get("work_unit_id"))
                dependencies = {_text(item) for item in unit.get("_depends_on", []) if _text(item)}
                if work_unit_id and work_unit_id not in awaiting_dependency_ids and dependencies & dependency_barrier_ids:
                    awaiting_dependency_ids.add(work_unit_id)
                    changed = True
        awaiting_result_dependency_waiting_units = [
            unit
            for unit in executable_candidates
            if _text(unit.get("work_unit_id")) in awaiting_dependency_ids
        ]
        awaiting_result_dependency_deferred_units = [
            _unit_descriptor(unit, index, "awaiting_result_dependency")
            for index, unit in enumerate(awaiting_result_dependency_waiting_units)
        ]
        awaiting_result_dependency_blockers = [
            {
                "work_unit_id": _text(unit.get("work_unit_id")),
                "reason": "awaiting_result_dependency",
                "dependency_ids": sorted(
                    {
                        _text(item)
                        for item in unit.get("_depends_on", [])
                        if _text(item) in (awaiting_result_id_set | awaiting_dependency_ids)
                    }
                ),
            }
            for unit in awaiting_result_dependency_waiting_units
        ]
        dependency_candidates = [
            unit
            for unit in executable_candidates
            if _text(unit.get("work_unit_id")) not in awaiting_dependency_ids
        ]
    dependency_layers: list[list[dict[str, Any]]] = []
    dependency_summary: dict[str, Any] = {"dependency_status": "not_evaluated", "dependency_edge_count": 0, "dependency_blockers": []}
    dependency_blockers: list[dict[str, Any]] = []
    if not blocking_contract_violations:
        dependency_layers, dependency_summary, dependency_blockers = _dependency_layers(dependency_candidates, inputs)
        if awaiting_result_dependency_blockers:
            dependency_summary["awaiting_result_dependency_blockers"] = awaiting_result_dependency_blockers
    contract_blocked = bool(blocking_contract_violations)
    dependency_blocked = bool(dependency_blockers)
    executable_units = [] if contract_blocked or dependency_blocked else dependency_candidates
    active_or_inflight_ids = set(seen_active_context_ids)
    active_or_inflight_ids.update(
        _text(item)
        for key in ("active_work_unit_ids", "inflight_work_unit_ids")
        for item in _as_list(inputs.get(key))
        if _text(item)
    )
    active_conflict_waiting_units: list[dict[str, Any]] = []
    active_conflict_deferred_units: list[dict[str, Any]] = []
    active_dependency_waiting_units: list[dict[str, Any]] = []
    active_dependency_deferred_units: list[dict[str, Any]] = []
    inflight_deferred_units: list[dict[str, Any]] = []
    if executable_units and active_or_inflight_ids:
        active_context_by_id = {
            _text(unit.get("work_unit_id")): unit
            for unit in active_context_units
            if _text(unit.get("work_unit_id"))
        }
        # Runtime-observed active descriptors are authoritative over stale ready copies.
        conflict_units = [active_context_by_id.get(_text(unit.get("work_unit_id")), unit) for unit in executable_units]
        conflict_unit_ids = {_text(unit.get("work_unit_id")) for unit in conflict_units}
        conflict_units.extend(unit for unit in active_context_units if _text(unit.get("work_unit_id")) not in conflict_unit_ids)
        conflict_unit_ids.update(_text(unit.get("work_unit_id")) for unit in conflict_units)
        conflict_units.extend(
            {"work_unit_id": work_unit_id, "resource_class": "readonly", "scope_key": work_unit_id, "_write_paths": []}
            for work_unit_id in sorted(active_or_inflight_ids - conflict_unit_ids)
        )
        _, _, active_conflict_graph = _conflicts(
            conflict_units,
            _as_list(inputs.get("conflict_edges")),
            high_risk=high_risk_serial,
        )
        active_conflict_blocked_ids = {
            blocked_id
            for active_id in active_or_inflight_ids
            for blocked_id in active_conflict_graph.get(active_id, set())
            if blocked_id not in active_or_inflight_ids
        }
        active_dependency_blocked_ids: set[str] = set()
        changed = True
        while changed:
            changed = False
            dependency_barrier_ids = active_or_inflight_ids | active_conflict_blocked_ids | active_dependency_blocked_ids
            for unit in executable_units:
                work_unit_id = _text(unit.get("work_unit_id"))
                dependencies = {_text(item) for item in unit.get("_depends_on", []) if _text(item)}
                if (
                    work_unit_id
                    and work_unit_id not in dependency_barrier_ids
                    and dependencies & dependency_barrier_ids
                ):
                    active_dependency_blocked_ids.add(work_unit_id)
                    changed = True
        active_conflict_waiting_units = [
            unit
            for unit in executable_units
            if _text(unit.get("work_unit_id")) in active_conflict_blocked_ids
        ]
        active_conflict_deferred_units = [
            _unit_descriptor(unit, index, "active_or_inflight_conflict")
            for index, unit in enumerate(active_conflict_waiting_units)
        ]
        active_dependency_waiting_units = [
            unit
            for unit in executable_units
            if _text(unit.get("work_unit_id")) in active_dependency_blocked_ids
        ]
        active_dependency_deferred_units = [
            _unit_descriptor(unit, index, "active_or_inflight_dependency")
            for index, unit in enumerate(active_dependency_waiting_units)
        ]
        inflight_deferred_units = [
            _unit_descriptor(unit, index, "already_inflight")
            for index, unit in enumerate(executable_units)
            if _text(unit.get("work_unit_id")) in active_or_inflight_ids
        ]
        dependency_barrier_ids = active_or_inflight_ids | active_conflict_blocked_ids | active_dependency_blocked_ids
        executable_units = [
            unit
            for unit in executable_units
            if _text(unit.get("work_unit_id")) not in dependency_barrier_ids
        ]
        dependency_layers = [
            [
                unit
                for unit in layer
                if _text(unit.get("work_unit_id")) not in dependency_barrier_ids
            ]
            for layer in dependency_layers
        ]
        dependency_layers = [layer for layer in dependency_layers if layer]
        if active_conflict_blocked_ids:
            dependency_summary["active_or_inflight_conflict_blockers"] = sorted(active_conflict_blocked_ids)
        if active_dependency_blocked_ids:
            dependency_summary["active_or_inflight_dependency_blockers"] = sorted(active_dependency_blocked_ids)
    active_boundary_missing_count = max(0, current_active - len(active_context_units))
    active_boundary_waiting_units: list[dict[str, Any]] = []
    active_boundary_deferred_units: list[dict[str, Any]] = []
    if active_boundary_missing_count and executable_units:
        unsafe_resources = {"write_candidate", "review", "integration", "control", "handoff", "release"}
        active_boundary_waiting_units = [
            unit
            for unit in executable_units
            if (
                _is_write_unit(unit)
                or _resource_class(unit) in unsafe_resources
                or (
                    _resource_class(unit) == "verification"
                    and (
                        bool(unit.get("shared_mutable_db"))
                        or bool(_text(unit.get("mutable_db_id") or unit.get("database_id") or unit.get("db_session_id")))
                        or bool(_text(unit.get("browser_session_id")))
                    )
                )
            )
        ]
        active_boundary_deferred_units = [
            _unit_descriptor(unit, index, "active_boundary_unknown")
            for index, unit in enumerate(active_boundary_waiting_units)
        ]
        active_boundary_ids = {
            _text(unit.get("work_unit_id"))
            for unit in active_boundary_waiting_units
            if _text(unit.get("work_unit_id"))
        }
        executable_units = [unit for unit in executable_units if _text(unit.get("work_unit_id")) not in active_boundary_ids]
        dependency_layers = [
            [unit for unit in layer if _text(unit.get("work_unit_id")) not in active_boundary_ids]
            for layer in dependency_layers
        ]
        dependency_layers = [layer for layer in dependency_layers if layer]
    serial_deferred_units: list[dict[str, Any]] = []
    if serial_critical_active and executable_units:
        serial_deferred_units = [
            _unit_descriptor(unit, index, "serial_critical_section_active")
            for index, unit in enumerate(executable_units)
            if not _serial_allowed_unit(unit)
        ]
        serial_deferred_ids = {
            _text(item.get("work_unit_id"))
            for item in serial_deferred_units
            if _text(item.get("work_unit_id"))
        }
        executable_units = [unit for unit in executable_units if _serial_allowed_unit(unit)]
        dependency_layers = [
            [
                unit
                for unit in layer
                if _text(unit.get("work_unit_id")) not in serial_deferred_ids
            ]
            for layer in dependency_layers
        ]
        dependency_layers = [layer for layer in dependency_layers if layer]
    serialized_groups, conflict_summary, conflict_graph = _conflicts(
        executable_units,
        _as_list(inputs.get("conflict_edges")),
        high_risk=high_risk_serial,
    )
    runtime_blockers = _runtime_flagged_blocker(runtime_metrics)
    limits, limit_reasons, resource_slots = _finite_capacity_limits(inputs, task_agent_ceiling)
    materialized_count = len(executable_units)
    active_materialized_count = current_active
    preliminary_serialization_waves = (
        _build_dependency_aware_waves(dependency_layers, conflict_graph, resource_slots, high_risk=high_risk_serial)
        if not contract_blocked and not dependency_blocked and not no_spawn_phase
        else []
    )
    preliminary_first_wave = preliminary_serialization_waves[0] if preliminary_serialization_waves else []
    # Matched active units were removed from executable_units to prevent duplicate scheduling,
    # but they still occupy the current pool. Keep them in the total target widths so
    # spawn_delta subtracts current_active exactly once.
    materialized_pool_width_for_target = materialized_count + active_materialized_count
    conflict_free_pool_width_for_target = len(preliminary_first_wave) + active_materialized_count
    host_capability_blocked = bool(
        not no_spawn_phase
        and not contract_blocked
        and not dependency_blocked
        and (explicit_delegation_intent or explicit_workflow_intent)
        and ready_count >= (1 if habit_profile == "ultra" else 2)
        and host_delegation_capability != "available"
    )
    materialized_shortfall = not no_spawn_phase and desired > materialized_pool_width_for_target
    planning_required = bool(
        not contract_blocked
        and not dependency_blocked
        and (
            (not no_spawn_phase and desired > 0 and materialized_pool_width_for_target == 0)
            or (semantic_shards and semantic_shards > materialized_pool_width_for_target)
        )
    )
    capacity_limit_reasons: list[str] = []
    hard_blocked = contract_blocked or dependency_blocked
    ultra_target_slots: dict[str, int] = {}
    if habit_profile == "ultra":
        if no_spawn_phase:
            effective = 0
        else:
            runtime_spawn_capacity = int_or_none(inputs.get("runtime_spawn_capacity"))
            if runtime_spawn_capacity is None:
                runtime_spawn_capacity = 8 if host_delegation_capability == "available" else 0
            rate_limit_slots = int_or_none(inputs.get("rate_limit_slots"))
            cpu_slots = int_or_none(inputs.get("cpu_slots"))
            memory_slots = int_or_none(inputs.get("memory_slots"))
            policy_allowed_parallel_width = int_or_none(inputs.get("policy_allowed_parallel_width"))
            risk_allowed_parallel_width = explicit_risk_allowed_parallel_width
            serial_critical_section_allowed_width = int_or_none(inputs.get("serial_critical_section_allowed_width"))
            verification_capacity = int_or_none(inputs.get("verification_capacity"))
            effective, ultra_limiting_reasons, ultra_target_slots = compute_ultra_effective_target(
                materialized_ready_work_units=materialized_pool_width_for_target,
                conflict_free_runnable_width=conflict_free_pool_width_for_target,
                runtime_spawn_capacity=runtime_spawn_capacity,
                rate_limit_slots=8 if rate_limit_slots is None else rate_limit_slots,
                cpu_slots=8 if cpu_slots is None else cpu_slots,
                memory_slots=8 if memory_slots is None else memory_slots,
                task_agent_ceiling=8 if task_agent_ceiling is None else task_agent_ceiling,
                policy_allowed_parallel_width=8 if policy_allowed_parallel_width is None else policy_allowed_parallel_width,
                risk_allowed_parallel_width=(1 if high_risk else 8) if risk_allowed_parallel_width is None else risk_allowed_parallel_width,
                serial_critical_section_allowed_width=(1 if serial_critical_active else 8) if serial_critical_section_allowed_width is None else serial_critical_section_allowed_width,
                verification_capacity=8 if verification_capacity is None else verification_capacity,
            )
            capacity_limit_reasons.extend(ultra_limiting_reasons)
            resource_slots.update(ultra_target_slots)
        if contract_blocked:
            effective = 0
            capacity_limit_reasons.append("work unit contract violation")
        if dependency_blocked:
            effective = 0
            capacity_limit_reasons.append("dependency graph blocked")
        if host_capability_blocked:
            effective = 0
            capacity_limit_reasons.append("host_capability_required")
        if runtime_blockers:
            capacity_limit_reasons.extend(runtime_blockers)
            effective = min(effective, max(current_active, 1 if desired else 0), 8)
    else:
        effective = desired
        if contract_blocked:
            effective = 0
            capacity_limit_reasons.append("work unit contract violation")
        if dependency_blocked:
            effective = 0
            capacity_limit_reasons.append("dependency graph blocked")
        if no_spawn_phase:
            effective = 0
            capacity_limit_reasons.append("plan/menu/clarification phase does not spawn agents")
        if host_capability_blocked:
            effective = 0
            capacity_limit_reasons.append("host_capability_required")
        if limits:
            cap = min(limits)
            if cap < effective:
                effective = cap
                capacity_limit_reasons.extend(limit_reasons)
        elif not hard_blocked:
            # Unknown capacity is finite but conservative: start at baseline, then expand by later waves.
            if desired > baseline:
                effective = baseline
                capacity_limit_reasons.append("runtime capacity unknown; start baseline then wave-expand")
        if runtime_blockers:
            capacity_limit_reasons.extend(runtime_blockers)
            effective = min(effective, max(current_active, 1 if desired else 0))
        if materialized_pool_width_for_target < effective:
            effective = materialized_pool_width_for_target
            if materialized_shortfall:
                capacity_limit_reasons.append("materialized ready_work_units cap effective target")
    if high_risk_serial:
        capacity_limit_reasons.append("high-risk task serial rule")
    if serialized_groups:
        capacity_limit_reasons.append("conflict serialization required")
    if effective < 0:
        effective = 0

    runtime_capacity = resource_slots.get("runtime_spawn_capacity")
    if runtime_capacity is None:
        available_runtime_slots: int | None = None
    else:
        available_runtime_slots = max(0, runtime_capacity - current_active)
    if hard_blocked:
        execution_plan_status = "blocked"
    elif host_capability_blocked:
        execution_plan_status = "planning_required"
    elif no_spawn_phase or (effective == 0 and desired == 0):
        execution_plan_status = "allowed"
    elif planning_required:
        execution_plan_status = "planning_required"
    else:
        execution_plan_status = "allowed"
    spawn_delta = max(0, effective - current_active)
    spawn_wave_limit = _spawn_wave_limit(normalized_mode, current_active, floor, effective)
    serialization_waves_raw = (
        preliminary_serialization_waves if execution_plan_status == "allowed" and not no_spawn_phase else []
    )
    serialization_waves = _wave_records(serialization_waves_raw)
    first_wave = serialization_waves_raw[0] if serialization_waves_raw else []
    wave_ordered_units = [unit for wave in serialization_waves_raw for unit in wave]
    effective_units = wave_ordered_units[:effective]
    effective_unit_ids = {_text(unit.get("work_unit_id")) for unit in effective_units if _text(unit.get("work_unit_id"))}
    first_wave_effective = [unit for unit in first_wave if _text(unit.get("work_unit_id")) in effective_unit_ids]
    conflict_free_wave_width = len(first_wave_effective)
    next_spawn_count = min(spawn_delta, spawn_wave_limit, conflict_free_wave_width)
    spawn_decision = "spawn"
    if no_spawn_phase or (effective == 0 and desired == 0):
        spawn_decision = "no_spawn"
    elif execution_plan_status == "blocked":
        spawn_decision = "blocked"
    elif execution_plan_status == "planning_required":
        spawn_decision = "planning_required"
    if execution_plan_status in {"blocked", "planning_required"} or spawn_decision == "no_spawn":
        spawn_delta = 0
        next_spawn_count = 0
    runnable_units = first_wave_effective[:next_spawn_count] if execution_plan_status == "allowed" and spawn_decision == "spawn" else []
    runnable_now = [_unit_descriptor(unit, index) for index, unit in enumerate(runnable_units)]
    runnable_width = len(runnable_now)
    runnable_now_count = len(runnable_now)
    runnable_ids = {_text(unit.get("work_unit_id")) for unit in runnable_units if _text(unit.get("work_unit_id"))}
    first_wave_ids = {_text(unit.get("work_unit_id")) for unit in first_wave if _text(unit.get("work_unit_id"))}
    wave_index_by_id: dict[str, int] = {}
    for wave_index, wave in enumerate(serialization_waves_raw, start=1):
        for unit in wave:
            work_unit_id = _text(unit.get("work_unit_id"))
            if work_unit_id:
                wave_index_by_id[work_unit_id] = wave_index
    deferred_work_units = [
        *invalid_deferred_units,
        *terminal_deferred_units,
        *awaiting_result_ready_deferred_units,
        *awaiting_result_dependency_deferred_units,
        *inflight_deferred_units,
        *active_conflict_deferred_units,
        *active_dependency_deferred_units,
        *active_boundary_deferred_units,
        *serial_deferred_units,
    ]
    for violation in contract_violations:
        deferred_work_units.append(
            {
                "work_unit_id": violation.get("work_unit_id", ""),
                "role": "Blocked Work Unit",
                "scope_key": "",
                "resource_class": "invalid",
                "deferred_reason": f"work_unit_contract_violation:{violation.get('field')}:{violation.get('reason')}",
            }
        )
    for blocker in dependency_blockers:
        reason = blocker.get("reason", "dependency blocked")
        dependency_id = blocker.get("dependency_id")
        deferred_reason = f"{reason}: {dependency_id}" if dependency_id else str(reason)
        deferred_work_units.append(
            {
                "work_unit_id": blocker.get("work_unit_id", ""),
                "role": "Dependency Blocked Work Unit",
                "scope_key": "",
                "resource_class": "invalid",
                "deferred_reason": deferred_reason,
            }
        )
    for index, unit in enumerate(executable_units):
        reason = _deferred_reason_for_unit(
            unit,
            first_wave_ids=first_wave_ids,
            runnable_ids=runnable_ids,
            wave_index_by_id=wave_index_by_id,
            effective_unit_ids=effective_unit_ids,
            spawn_delta=spawn_delta,
            runnable_width=runnable_width,
        )
        if reason:
            deferred_work_units.append(_unit_descriptor(unit, index, reason))
    activation_floor_satisfied = current_active >= min(floor, effective) if effective else spawn_decision == "no_spawn"
    if spawn_decision == "no_spawn":
        target_attainment = "not_applicable"
        scale_decision = "no_spawn"
    elif execution_plan_status == "blocked":
        target_attainment = "blocked"
        scale_decision = "blocked"
    elif execution_plan_status == "planning_required":
        target_attainment = "planning_required"
        scale_decision = "planning_required"
    elif current_active < min(floor, effective):
        target_attainment = "below_floor"
        scale_decision = "scale_up" if spawn_delta else "blocked"
    elif current_active < effective:
        target_attainment = "partial"
        scale_decision = "scale_up"
    elif current_active == effective:
        target_attainment = "reached"
        scale_decision = "hold"
    else:
        target_attainment = "over_target"
        scale_decision = "scale_down"

    upshift_reasons: list[str] = []
    if ready_count > baseline:
        upshift_reasons.append("independent ready work units exceed baseline")
    if habit_profile == "ultra" and semantic_shards:
        upshift_reasons.append("semantic shard count drives adaptive target")
    downshift_reasons = list(dict.fromkeys(capacity_limit_reasons))
    if planning_required and not materialized_count:
        downshift_reasons.append("materialized ready_work_units required before spawning")
    elif planning_required:
        downshift_reasons.append("semantic shard count exceeds materialized ready_work_units")
    if not ready_count and not no_spawn_phase:
        downshift_reasons.append("no independent ready work units; planning required")
    if host_capability_blocked:
        downshift_reasons.append("host_capability_required")

    parallel_groups = [
        {
            "parallel_group": "ready-work",
            "work_unit_ids": [unit.get("work_unit_id") for unit in executable_units if unit.get("work_unit_id")],
        }
    ] if executable_units else []
    if runnable_now:
        parallel_groups.insert(0, {"parallel_group": "runnable-now", "work_unit_ids": [item["work_unit_id"] for item in runnable_now]})
    agent_role_plan = list(runnable_now)
    estimated_bottleneck = ""
    primary_downshift_reason = downshift_reasons[0] if downshift_reasons else ""
    if downshift_reasons:
        estimated_bottleneck = downshift_reasons[0]
    elif not executable_units and desired > baseline:
        estimated_bottleneck = "semantic shard assignment pending"

    verifier_candidates = [
        _unit_descriptor(unit, index)
        for index, unit in enumerate(executable_units)
        if _resource_class(unit) == "verification" or "verifier" in _text(unit.get("role")).lower()
    ]
    auditor_candidates = [
        _unit_descriptor(unit, index)
        for index, unit in enumerate(executable_units)
        if _work_unit_kind(unit) == "auditor"
    ]
    verifier_or_auditor_hint = remaining_readonly_verifier_units + remaining_readonly_auditor_units
    verifier_wave_required = bool(
        verifier_or_auditor_hint >= 2
        and (closed_agent_count > 0 or current_active <= 1 or serial_critical_section_status == "completed")
    )
    verifier_wave_work_units = verifier_candidates[:remaining_readonly_verifier_units or len(verifier_candidates)]
    auditor_wave_work_units = auditor_candidates[:remaining_readonly_auditor_units or len(auditor_candidates)]
    verifier_or_auditor_wave_work_units = [*verifier_wave_work_units, *auditor_wave_work_units]
    if verifier_wave_required:
        pool_continuity_status = "refill_required"
    elif closed_agent_count > 0:
        pool_continuity_status = "closed_agents_observed"
    else:
        pool_continuity_status = "satisfied" if current_active else "not_started"
    if host_capability_blocked:
        spawn_driver_status = "host_capability_required"
    elif spawn_decision == "spawn":
        spawn_driver_status = "ready" if host_delegation_capability == "available" else "host_capability_required"
    elif spawn_decision == "no_spawn":
        spawn_driver_status = "not_required"
    else:
        spawn_driver_status = spawn_decision
    remaining_ready_work_units = [
        _unit_descriptor(unit, index)
        for index, unit in enumerate(executable_units)
        if _text(unit.get("work_unit_id")) not in runnable_ids
    ]
    remaining_ready_work_units.extend(
        _unit_descriptor(unit, index)
        for index, unit in enumerate(
            [
                *awaiting_result_dependency_waiting_units,
                *active_conflict_waiting_units,
                *active_dependency_waiting_units,
                *active_boundary_waiting_units,
            ]
        )
    )
    refill_candidate_units = list(runnable_now)
    remaining_pool_units = [
        *executable_units,
        *awaiting_result_dependency_waiting_units,
        *active_conflict_waiting_units,
        *active_dependency_waiting_units,
        *active_boundary_waiting_units,
    ]
    remaining_worker_units = sum(1 for unit in remaining_pool_units if _work_unit_kind(unit) == "worker")
    remaining_verifier_units = sum(1 for unit in remaining_pool_units if _work_unit_kind(unit) == "verifier")
    remaining_auditor_units = sum(1 for unit in remaining_pool_units if _work_unit_kind(unit) == "auditor")
    runtime_refill_enabled = continuous_refill_enabled and not no_spawn_phase
    no_refill_reasons: list[str] = []
    if not runtime_refill_enabled:
        no_refill_reasons.append("continuous_refill_not_enabled")
    if host_delegation_capability != "available" and runtime_refill_enabled and ready_count:
        no_refill_reasons.append("host_capability_required")
    if serial_critical_active and serial_deferred_units:
        no_refill_reasons.append("serial_critical_section_active")
    if active_conflict_waiting_units:
        no_refill_reasons.append("active_or_inflight_conflict")
    if active_dependency_waiting_units:
        no_refill_reasons.append("active_or_inflight_dependency")
    if active_boundary_waiting_units:
        no_refill_reasons.append("active_boundary_unknown")
    if awaiting_result_dependency_waiting_units:
        no_refill_reasons.append("awaiting_result_dependency")
    if contract_blocked:
        no_refill_reasons.append("work_unit_contract_violation")
    if dependency_blocked:
        no_refill_reasons.append("dependency_blocked")
    if execution_plan_status == "planning_required" and not host_capability_blocked:
        no_refill_reasons.append("planning_required")
    target_reached_no_refill = bool(runtime_refill_enabled and executable_units and current_active >= effective and not refill_candidate_units)
    if target_reached_no_refill:
        no_refill_reasons.append("target_agent_count_reached")
    if runtime_refill_enabled and executable_units and available_runtime_slots == 0 and not refill_candidate_units and not target_reached_no_refill:
        no_refill_reasons.append("runtime_capacity_exhausted")
    if runtime_refill_enabled and not remaining_ready_work_units and not refill_candidate_units and not (contract_blocked or dependency_blocked):
        no_refill_reasons.append("ready_work_units_exhausted")
    refill_trigger = _continuous_refill_trigger(inputs, explicit_delegation_intent, explicit_workflow_intent, closed_agent_count)
    continuous_refill = plan_pool_refill(
        {
            "enabled": runtime_refill_enabled,
            "trigger": refill_trigger,
            "target_agent_count": effective,
            "current_active_agent_count": current_active,
            "available_agent_slots": max(0, effective - current_active) if available_runtime_slots is None else min(max(0, effective - current_active), available_runtime_slots),
            "remaining_ready_work_unit_count": len(remaining_ready_work_units),
            "remaining_parallel_work_unit_count": len(remaining_ready_work_units),
            "refill_batch_size": next_spawn_count,
            "refill_work_units": refill_candidate_units,
            "host_delegation_capability": host_delegation_capability,
            "no_refill_reasons": no_refill_reasons,
            "maintain_until_exhausted": runtime_refill_enabled,
        }
    )
    if runtime_refill_enabled and continuous_refill["status"] in {"refill_required", "refill_ready"}:
        pool_continuity_status = continuous_refill["status"]
    if continuous_refill["status"] == "blocked":
        pool_continuity_status = "blocked"
    if continuous_refill["status"] == "host_capability_required":
        pool_continuity_status = "host_capability_required"
        spawn_driver_status = "host_capability_required"
    verifier_or_auditor_refill_successful = bool(
        verifier_wave_required and continuous_refill["status"] in {"refill_required", "refill_ready"}
    )
    if verifier_or_auditor_refill_successful:
        upshift_reasons.append("verification_or_auditor_refill")
    elif verifier_wave_required:
        downshift_reasons.append("verification_or_auditor_bottleneck")
    downshift_reasons = list(dict.fromkeys(downshift_reasons))
    if habit_profile == "ultra" and no_spawn_phase:
        downshift_reasons = []
    elif habit_profile == "ultra" and effective < 8 and not downshift_reasons:
        downshift_reasons = ["effective_target_below_declared_target"]
    primary_downshift_reason = downshift_reasons[0] if downshift_reasons else ""
    if downshift_reasons:
        estimated_bottleneck = downshift_reasons[0]
    elif not executable_units and desired > baseline:
        estimated_bottleneck = "semantic shard assignment pending"
    else:
        estimated_bottleneck = ""
    if habit_profile == "ultra" and no_spawn_phase:
        downshift_record_status = "not-applicable-non-executable"
        downshift_required = False
    elif habit_profile == "ultra":
        downshift_required = effective < 8
        downshift_record_status = (
            "host_capability_required" if host_capability_blocked else ("downshifted" if downshift_required else "not_required")
        )
    else:
        downshift_record_status = "host_capability_required" if host_capability_blocked else ("downshifted" if downshift_reasons else "not_required")
        downshift_required = bool(
            downshift_record_status != "not_required"
            or (
                (explicit_delegation_intent or explicit_workflow_intent)
                and spawn_decision in {"no_spawn", "planning_required", "blocked"}
            )
            or (verifier_wave_required and not verifier_or_auditor_refill_successful)
        )
    downshift_trigger = ""
    if host_capability_blocked:
        downshift_trigger = "host_capability_required"
    elif verifier_wave_required and not verifier_or_auditor_refill_successful:
        downshift_trigger = "pool_refill_required"
    elif downshift_required:
        downshift_trigger = spawn_decision
    downshift_record = {
        "required": downshift_required,
        "status": downshift_record_status,
        "downshift_status": "host_capability_required" if host_capability_blocked else ("applied" if downshift_reasons else "none"),
        "trigger": downshift_trigger,
        "from_target": 8 if habit_profile == "ultra" else int(desired),
        "to_target": int(effective),
        "explicit_delegation_intent": explicit_delegation_intent,
        "explicit_workflow_intent": explicit_workflow_intent,
        "requested_habit_profile": habit_profile,
        "reasons": list(dict.fromkeys(downshift_reasons)),
        "downshift_reasons": list(dict.fromkeys(downshift_reasons)),
        "host_delegation_capability": host_delegation_capability,
        "materializable_work_unit_count": 0 if habit_profile == "ultra" and no_spawn_phase else ready_count,
        "ready_work_unit_count": 0 if habit_profile == "ultra" and no_spawn_phase else ready_count,
        "materialized_ready_work_units": [] if habit_profile == "ultra" and no_spawn_phase else [_unit_descriptor(unit, index) for index, unit in enumerate(executable_units)],
        "remaining_ready_work_units": [] if habit_profile == "ultra" and no_spawn_phase else remaining_ready_work_units,
        "remaining_readonly_verifier_units": int(remaining_readonly_verifier_units),
        "remaining_readonly_auditor_units": int(remaining_readonly_auditor_units),
        "current_active_agent_count": int(current_active),
        "desired_target_agent_count": int(desired),
        "spawn_decision": spawn_decision,
        "effective_target_agent_count": int(effective),
        "refill_attempted": bool(runtime_refill_enabled),
        "refill_decision": "no-refill" if no_spawn_phase else "refill" if continuous_refill["status"] in {"refill_required", "refill_ready"} else "blocked" if continuous_refill["status"] in {"blocked", "host_capability_required"} else "no-refill" if habit_profile == "ultra" else "no_refill",
        "verifier_or_auditor_units_remaining": int(
            remaining_verifier_units
            + remaining_auditor_units
            + remaining_readonly_verifier_units
            + remaining_readonly_auditor_units
        ),
        "evidence_requirement": "runtime_agent_id or spawn_call_id for real delegation",
        "conflict_paths": sorted(conflict_graph.get("conflict_paths", [])) if isinstance(conflict_graph, dict) else [],
        "dependency_blockers": dependency_blockers,
        "serial_critical_section_reason": "serial_critical_section_active" if serial_critical_active else "",
        "recovery_condition": "host capability available and independent work units materialized" if downshift_required else "",
        "next_attempted_wave": verifier_or_auditor_wave_work_units if verifier_wave_required else runnable_now,
    }
    active_agent_pool_record = {
        "pool_record_id": inputs.get("pool_record_id") or "",
        "run_id": inputs.get("run_id") or "",
        "slice_id": inputs.get("slice_id") or "",
        "wave_id": inputs.get("wave_id") or "",
        "requested_habit_profile": habit_profile,
        "canonical_habit_skill": CANONICAL_HABIT_SKILL,
        "workflow_route_requested": workflow_route_requested,
        "explicit_delegation_intent": explicit_delegation_intent,
        "host_delegation_capability": host_delegation_capability,
        "target_agent_count": int(effective),
        "desired_target_agent_count": int(desired),
        "effective_target_agent_count": int(effective),
        "current_active_agent_count": int(current_active),
        "spawned_agent_count": int(int_or_none(inputs.get("spawned_agent_count")) or current_active),
        "closed_agent_count": int(closed_agent_count),
        "pending_agent_count": int(int_or_none(inputs.get("pending_agent_count")) or 0),
        "completed_agent_count": int(int_or_none(inputs.get("completed_agent_count")) or 0),
        "failed_agent_count": int(int_or_none(inputs.get("failed_agent_count")) or 0),
        "active_agents": _as_list(inputs.get("active_agents")),
        "awaiting_result_work_unit_count": len(awaiting_result_work_units),
        "awaiting_result_work_unit_ids": awaiting_result_work_unit_ids,
        "awaiting_result_work_units": awaiting_result_work_units,
        "awaiting_result_dependency_blockers": awaiting_result_dependency_blockers,
        "materialized_ready_work_units": [_unit_descriptor(unit, index) for index, unit in enumerate(executable_units)],
        "remaining_ready_work_units": remaining_ready_work_units,
        "remaining_worker_units": int(remaining_worker_units),
        "remaining_verifier_units": int(remaining_verifier_units),
        "remaining_auditor_units": int(remaining_auditor_units),
        "remaining_readonly_verifier_units": int(remaining_readonly_verifier_units),
        "remaining_readonly_auditor_units": int(remaining_readonly_auditor_units),
        "continuous_refill": continuous_refill,
        "serial_critical_section": {
            "status": serial_critical_section_status,
            "reason": inputs.get("serial_critical_section_reason") or ("serial_critical_section_active" if serial_critical_active else ""),
            "protected_paths": _as_list(inputs.get("serial_critical_section_protected_paths") or inputs.get("protected_paths")),
            "started_at": inputs.get("serial_critical_section_started_at") or "",
            "ended_at": inputs.get("serial_critical_section_ended_at") or "",
        },
        "verifier_wave_required": verifier_wave_required,
        "next_wave_recommendation": "refill verifier/auditor wave" if verifier_wave_required else "",
        "pool_continuity_status": pool_continuity_status,
    }
    next_wave_work_units = list(
        verifier_or_auditor_wave_work_units
        if verifier_wave_required
        else (remaining_ready_work_units[: max(1, effective)] or runnable_now)
    )

    return {
        "schema": SCHEMA,
        "canonical_habit_skill": CANONICAL_HABIT_SKILL,
        "habit_profile": habit_profile,
        "requested_skill": resolution["requested_skill"],
        "legacy_alias_used": resolution["legacy_alias_used"],
        "activation_source": resolution["activation_source"],
        "profile_resolution_source": resolution["profile_resolution_source"],
        "habit_mode": normalized_mode,
        "agent_floor": floor,
        "agent_floor_semantics": "compatibility_field_baseline_preference_not_hard_gate",
        "hard_floor_agent_count": None,
        "baseline_target_agent_count": baseline,
        "declared_target_agent_count": 8 if habit_profile == "ultra" else None,
        "concurrent_pool_target": 8 if habit_profile == "ultra" else None,
        "continuous_refill_target": 8 if habit_profile == "ultra" else None,
        "full_load_policy": {
            "mode": "fail-closed-effective-target",
            "scope": "host-observable execution checkpoints",
            "host_inventory_required": True,
            "dispatch_ack_required": True,
            "terminal_event_host_confirmation_required": True,
            "physical_zero_gap_guarantee": False,
            "host_capacity_snapshot_required": True,
            "checkpoint_nonce_required": True,
            "inventory_epoch_monotonic_required": True,
            "dispatch_ack_epoch_nonnegative": True,
            "dispatch_ack_identity_unique": True,
            "invalid_inventory_blocks_dispatch": True,
            "unresolved_stale_allowed_actions": ["cleanup-or-reattach-stale", "refresh-host-inventory"],
            "host_observer_in_repository": False,
            "ownership_fields_required": ["task_id", "run_id", "slice_id", "slice_contract_hash", "lease_epoch"],
            "enforced_phases": ["execution", "resume", "resume-preflight", "re-entry", "takeover"],
            "post_dispatch_inventory_epoch_required": True,
            "terminal_replacement_chain_required": True,
            "host_connector_missing_status": "host_capability_required",
        },
        "target_expression_required": habit_profile == "ultra",
        "maintain_until_ready_work_exhausted": habit_profile == "ultra",
        "target_shortfall": max(0, 8 - effective) if habit_profile == "ultra" else 0,
        "target_shortfall_status": (
            "not-applicable" if no_spawn_phase else ("present" if effective < 8 else "none")
        ) if habit_profile == "ultra" else "not-applicable",
        "mode_hard_ceiling": policy.get("mode_hard_ceiling"),
        "ultra_target_contract_version": 2 if habit_profile == "ultra" else None,
        "task_agent_ceiling": task_agent_ceiling,
        "desired_target_agent_count": int(desired),
        "effective_target_agent_count": int(effective),
        "current_active_agent_count": int(current_active),
        "available_runtime_slots": available_runtime_slots,
        "optional_task_agent_ceiling": task_agent_ceiling,
        "spawn_delta": int(spawn_delta),
        "spawn_batch_size": int(next_spawn_count),
        "spawn_decision": spawn_decision,
        "spawn_driver_status": spawn_driver_status,
        "spawn_wave_limit": int(spawn_wave_limit),
        "activation_floor_satisfied": bool(activation_floor_satisfied),
        "target_attainment": target_attainment,
        "scale_decision": scale_decision,
        "upshift_reasons": upshift_reasons,
        "downshift_reasons": list(dict.fromkeys(downshift_reasons)),
        "primary_downshift_reason": primary_downshift_reason,
        "capacity_limit_reasons": list(dict.fromkeys(capacity_limit_reasons)),
        "parallel_groups": parallel_groups,
        "serialized_groups": serialized_groups,
        "runnable_now": runnable_now,
        "deferred_work_units": deferred_work_units,
        "blocked_work_units": [
            item for item in deferred_work_units
            if "violation" in str(item.get("deferred_reason", "")) or "blocked" in str(item.get("deferred_reason", ""))
        ],
        "serialization_waves": serialization_waves,
        "runnable_width": int(runnable_width),
        "conflict_free_wave_width": int(conflict_free_wave_width),
        "runnable_now_count": int(runnable_now_count),
        "planning_required": bool(planning_required),
        "execution_plan_status": execution_plan_status,
        "resource_slots": resource_slots,
        "conflict_summary": {
            **conflict_summary,
            **dependency_summary,
            "duplicate_work_unit_ids": ready_units_summary["duplicate_work_unit_ids"],
            "duplicate_scope_keys": ready_units_summary["duplicate_scope_keys"],
            "missing_work_unit_indexes": ready_units_summary["missing_work_unit_indexes"],
            "missing_scope_key_indexes": ready_units_summary["missing_scope_key_indexes"],
            "invalid_write_candidates": ready_units_summary["invalid_write_candidates"],
            "work_unit_contract_violations": contract_violations,
            "dependency_blockers": dependency_blockers,
            "executable_work_unit_count": materialized_count,
            "high_risk_serial": high_risk_serial,
        },
        "dependency_summary": dependency_summary,
        "work_unit_contract_status": "blocked" if contract_violations else "ok",
        "work_unit_contract_violations": contract_violations,
        "estimated_bottleneck": estimated_bottleneck,
        "agent_role_plan": agent_role_plan,
        "no_static_agent_ceiling": habit_profile != "ultra",
        # Ultra remains adaptive; its mode_hard_ceiling is a safety bound, not a fixed-size pool.
        "static_agent_cap_enabled": False,
        "adaptive_concurrency_enabled": True,
        "adaptive_concurrency_status": execution_plan_status,
        "task_ceiling_status": "set" if task_agent_ceiling is not None else "not_set",
        "ready_work_unit_count": len(valid_units),
        "awaiting_result_work_unit_count": len(awaiting_result_work_units),
        "awaiting_result_work_unit_ids": awaiting_result_work_unit_ids,
        "awaiting_result_work_units": awaiting_result_work_units,
        "awaiting_result_dependency_blockers": awaiting_result_dependency_blockers,
        "materialized_ready_work_units": [_unit_descriptor(unit, index) for index, unit in enumerate(executable_units)],
        "remaining_ready_work_units": remaining_ready_work_units,
        "remaining_worker_units": int(remaining_worker_units),
        "remaining_verifier_units": int(remaining_verifier_units),
        "remaining_auditor_units": int(remaining_auditor_units),
        "remaining_readonly_verifier_units": int(remaining_readonly_verifier_units),
        "remaining_readonly_auditor_units": int(remaining_readonly_auditor_units),
        "verifier_or_auditor_units_remaining": int(
            remaining_verifier_units
            + remaining_auditor_units
            + remaining_readonly_verifier_units
            + remaining_readonly_auditor_units
        ),
        "terminal_deferred_work_units": terminal_deferred_units,
        "semantic_shard_count": semantic_shards,
        "explicit_delegation_intent": explicit_delegation_intent,
        "explicit_workflow_intent": explicit_workflow_intent,
        "workflow_route_requested": workflow_route_requested,
        "host_delegation_capability": host_delegation_capability,
        "active_agent_pool_record": active_agent_pool_record,
        "serial_critical_section_status": serial_critical_section_status,
        "verifier_wave_required": verifier_wave_required,
        "verifier_wave_recommendation": {
            "status": "refill_required" if verifier_wave_required else "not_required",
            "work_units": verifier_or_auditor_wave_work_units,
        },
        "pool_continuity_status": pool_continuity_status,
        "continuous_refill": continuous_refill,
        "next_wave_work_units": next_wave_work_units,
        "downshift_record": downshift_record,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Plan Wuyong habit adaptive concurrency")
    parser.add_argument("--input-json", default="{}")
    args = parser.parse_args(argv)
    try:
        payload = json.loads(args.input_json)
    except json.JSONDecodeError as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False, sort_keys=True), file=None)
        return 2
    print(json.dumps(plan_adaptive_concurrency(payload), ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
