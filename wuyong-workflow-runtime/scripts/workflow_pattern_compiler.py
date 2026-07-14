#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any


SUPPORTED_PATTERNS = (
    "fan-out-and-synthesize",
    "adversarial-verification",
    "generate-and-filter",
    "tournament",
    "loop-until-done-skeleton",
    "commit-range-scan",
    "branch-matrix-scan",
    "diagnose-fix-verify-skeleton",
)
CANONICAL_RESOURCE_CLASSES = {"readonly", "write_candidate", "verification", "review", "integration", "control", "handoff", "release"}

BASE_FOUNDATION_COMPONENTS = (
    "runtime-core",
    "spawn-driver",
    "agent-result-cache",
    "runner-primitives",
)
HABIT_PROFILE_BASELINES = {"lite": 2, "full": 4, "ultra": 8}
HABIT_PROFILE_BINDING_STATUSES = {"pending", "resolved", "not-required"}

SKELETON_PATTERNS = {"loop-until-done-skeleton", "diagnose-fix-verify-skeleton"}
SCAN_PATTERNS = {"commit-range-scan", "branch-matrix-scan"}

PATTERN_PRIMITIVES: dict[str, list[str]] = {
    "fan-out-and-synthesize": ["fan_out", "barrier_join", "synthesize", "closeout"],
    "adversarial-verification": ["fan_out", "barrier_join", "adversarial_verify", "synthesize", "closeout"],
    "generate-and-filter": ["generate_and_filter", "barrier_join", "synthesize", "closeout"],
    "tournament": ["tournament", "barrier_join", "synthesize", "closeout"],
    "loop-until-done-skeleton": ["loop_until_done", "synthesize", "closeout"],
    "commit-range-scan": ["commit_range_scan", "barrier_join", "synthesize", "closeout"],
    "branch-matrix-scan": ["branch_matrix_scan", "barrier_join", "synthesize", "closeout"],
    "diagnose-fix-verify-skeleton": ["sequential_pipeline", "loop_until_done", "adversarial_verify", "synthesize", "closeout"],
}

SYNTHESIS_STRATEGIES = {
    "fan-out-and-synthesize": "dedupe-filter-summarize",
    "adversarial-verification": "challenge-dedupe-filter-summarize",
    "generate-and-filter": "candidate-filter-summarize",
    "tournament": "judge-skeleton-summarize",
    "loop-until-done-skeleton": "loop-ledger-skeleton-summarize",
    "commit-range-scan": "readonly-ref-findings-summarize",
    "branch-matrix-scan": "readonly-branch-matrix-summarize",
    "diagnose-fix-verify-skeleton": "diagnose-fix-verify-skeleton-summarize",
}

FINDING_VERIFICATION_POLICIES = {
    "adversarial-verification": "all-findings",
    "commit-range-scan": "high-risk-only",
    "branch-matrix-scan": "high-risk-only",
}

REQUIRED_SLICE_FIELDS = (
    "slice_id",
    "primary_goal",
    "primary_output",
    "allowed_reads",
    "allowed_writes",
    "allowed_files",
    "no_touch",
    "max_change_budget",
    "verification_command",
    "done_when",
    "stop_when",
    "evidence_required",
    "status",
)


def emit(payload: dict[str, Any], fmt: str) -> int:
    if fmt == "json":
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2))
    else:
        print(payload.get("status", "UNKNOWN"))
    return 0 if payload.get("status") in {"OK", "written"} else 1


def fail(code: str, message: str, fmt: str, recoverability: str = "fix-input") -> int:
    return emit({"status": "FAIL", "error_code": code, "message": message, "recoverability": recoverability}, fmt)


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        repo_root = Path(__file__).resolve().parents[2]
        try:
            rel_path = path.resolve().relative_to(repo_root).as_posix()
        except ValueError:
            raise
        for ref in (f":{rel_path}", f"HEAD:{rel_path}"):
            proc = subprocess.run(["git", "show", ref], cwd=repo_root, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            if proc.returncode == 0:
                return proc.stdout
        raise


def load_json(path: Path) -> Any:
    return json.loads(read_text(path))


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def string_list(value: Any) -> list[str]:
    return [str(item) for item in as_list(value) if str(item)]


def unique_strings(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def dependency_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return unique_strings(string_list(value))
    text = str(value or "").strip()
    if not text or text.lower() == "none":
        return []
    items: list[str] = []
    for raw in text.split(","):
        item = raw.strip()
        item = item.replace(" when present", "").replace(" if present", "").strip()
        if item and item.lower() != "none":
            items.append(item)
    return unique_strings(items)


def canonical_resource_class_for_unit(raw: dict[str, Any]) -> str:
    raw_resource = str(raw.get("resource_class") or raw.get("type") or "").strip().lower()
    role = str(raw.get("role") or raw.get("work_unit_id") or "").lower()
    boundary = str(raw.get("conflict_boundary") or "").lower()
    readonly_boundary = any(token in boundary for token in ("read-only", "readonly", "read only"))
    if raw_resource in CANONICAL_RESOURCE_CLASSES:
        if raw_resource == "review" and any(token in role for token in ("auditor", "audit")) and readonly_boundary:
            return "readonly"
        return raw_resource
    if any(token in role for token in ("verifier", "verification", "verify")):
        return "verification"
    if any(token in role for token in ("auditor", "audit")) and readonly_boundary:
        return "readonly"
    if any(token in role for token in ("auditor", "audit", "reviewer", "review")):
        return "review"
    if any(token in role for token in ("integration", "synthesis", "synthesize")):
        return "integration"
    if any(token in role for token in ("implementation", "candidate-fix", "patch", "write")) or "write" in boundary:
        return "write_candidate"
    if any(token in role for token in ("release", "publish")):
        return "release"
    if any(token in role for token in ("handoff", "transfer")):
        return "handoff"
    if any(token in role for token in ("control", "policy", "planning", "diagnosis", "loop-policy")):
        return "control"
    return "readonly"


def worktree_id_for(work_unit_id: str) -> str:
    safe = "".join(ch if ch.isalnum() else "-" for ch in work_unit_id).strip("-").lower()
    return f"wt-{safe or 'work-unit'}"


def require_supported_pattern(pattern: str) -> None:
    if pattern not in SUPPORTED_PATTERNS:
        raise ValueError(f"unsupported_workflow_pattern:{pattern}")


def validate_habit_profile_binding(requested: str, resolved: str, binding: str) -> int:
    if requested not in {*HABIT_PROFILE_BASELINES, "auto"}:
        raise ValueError(f"requested_habit_profile must be auto, lite, full, or ultra: {requested}")
    if resolved not in {*HABIT_PROFILE_BASELINES, "not-required"}:
        raise ValueError(f"resolved_habit_profile has unsupported value: {resolved}")
    if binding not in HABIT_PROFILE_BINDING_STATUSES:
        raise ValueError(f"habit_profile_binding_status has unsupported value: {binding}")
    if binding == "not-required":
        raise ValueError("new workflow contracts cannot use not-required habit profile binding")
    if binding == "pending":
        if resolved != "not-required":
            raise ValueError("pending habit profile binding cannot claim a resolved profile")
        if requested == "auto":
            raise ValueError("auto habit profile must be resolved by canonical wuyong-habit before compilation")
        return HABIT_PROFILE_BASELINES[requested]
    if resolved not in HABIT_PROFILE_BASELINES:
        raise ValueError("resolved habit profile binding requires a concrete profile")
    if requested != "auto" and resolved != requested:
        raise ValueError("explicit habit profile binding must match the requested profile")
    return HABIT_PROFILE_BASELINES[resolved]


def validate_slice_contract(slice_contract: dict[str, Any], readonly: bool = False) -> list[str]:
    errors: list[str] = []
    for field in REQUIRED_SLICE_FIELDS:
        if field not in slice_contract:
            errors.append(f"missing {field}")
    for field in ("allowed_reads", "allowed_writes", "allowed_files", "no_touch"):
        if field in slice_contract and not isinstance(slice_contract.get(field), list):
            errors.append(f"{field} must be list")
    if not slice_contract.get("slice_id"):
        errors.append("slice_id required")
    if not slice_contract.get("primary_goal"):
        errors.append("primary_goal required")
    if not slice_contract.get("primary_output"):
        errors.append("primary_output required")
    if not readonly and not (slice_contract.get("allowed_reads") or slice_contract.get("allowed_files")):
        errors.append("allowed_reads or allowed_files required")
    if not (slice_contract.get("verification_command") or slice_contract.get("done_when") or slice_contract.get("stop_when")):
        errors.append("verification_command or done_when/stop_when required")
    return errors


def scope_candidates(slice_contract: dict[str, Any]) -> list[str]:
    candidates = string_list(slice_contract.get("allowed_files")) or string_list(slice_contract.get("allowed_reads"))
    return unique_strings(candidates)


def work_unit(
    work_unit_id: str,
    role: str,
    scope: str,
    allowed_paths: list[str],
    no_touch: list[str],
    expected_output: str,
    verification_hint: str,
    *,
    depends_on: list[str] | None = None,
    risk_level: str = "medium",
    resource_class: str = "readonly",
    status: str = "ready",
    state: str | None = None,
) -> dict[str, Any]:
    canonical_resource = canonical_resource_class_for_unit({"resource_class": resource_class, "role": role, "work_unit_id": work_unit_id})
    unit: dict[str, Any] = {
        "work_unit_id": work_unit_id,
        "role": role,
        "scope": scope,
        "scope_key": scope,
        "allowed_paths": allowed_paths,
        "no_touch": no_touch,
        "no_touch_paths": no_touch,
        "depends_on": depends_on or [],
        "risk_level": risk_level,
        "resource_class": canonical_resource,
        "expected_output": expected_output,
        "verification_hint": verification_hint,
        "fresh_context_policy": "fresh-minimal",
        "state": state or status or "ready",
        "status": status,
    }
    if canonical_resource == "write_candidate":
        unit["worktree_id"] = worktree_id_for(work_unit_id)
        unit["write_paths"] = allowed_paths
    return unit


def verifier_wave_for(pattern: str, units: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if pattern != "adversarial-verification":
        if pattern in SKELETON_PATTERNS:
            return [
                {
                    "wave_id": "verifier-wave-skeleton",
                    "status": "planning_required",
                    "policy": "challenge false positive, evidence gap, path boundary, security risk before execution",
                    "targets": [unit["work_unit_id"] for unit in units],
                }
            ]
        return []
    return [
        {
            "wave_id": "verifier-wave-1",
            "status": "ready",
            "policy": "challenge false positive, evidence gap, path boundary, security risk",
            "targets": [
                {
                    "target_work_unit_id": unit["work_unit_id"],
                    "verifier_id": f"verifier-{unit['work_unit_id']}",
                    "required_challenges": [
                        "false positive",
                        "evidence gap",
                        "path boundary",
                        "security risk",
                    ],
                }
                for unit in units
            ],
        }
    ]


def serialization_waves(units: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "wave_id": "worker-wave-1",
            "runnable_now": [unit["work_unit_id"] for unit in units if unit.get("status") == "ready"],
            "deferred_work_units": [],
            "runnable_width": len([unit for unit in units if unit.get("status") == "ready"]),
        }
    ]


def pattern_plan(pattern: str) -> dict[str, Any]:
    skeleton = pattern in SKELETON_PATTERNS
    plan = {
        "pattern": pattern,
        "workflow_pattern_status": "skeleton_planned" if skeleton else "planned",
        "skeleton_only": skeleton,
        "automatic_loop_execution": False if skeleton else None,
        "primitive_sequence": PATTERN_PRIMITIVES[pattern],
        "unsupported_behavior": "automatic multi-iteration execution is not implemented" if skeleton else "",
        "planning_required": skeleton,
    }
    if pattern == "loop-until-done-skeleton":
        plan["loop_planner_supported"] = True
        plan["host_mediated_loop_only"] = True
    return plan


def loop_policy(slice_contract: dict[str, Any], max_iterations: int) -> dict[str, Any]:
    verification_command = str(slice_contract.get("verification_command", ""))
    stop_when = str(slice_contract.get("stop_when", ""))
    done_when = str(slice_contract.get("done_when", ""))
    evidence_required = string_list(slice_contract.get("evidence_required")) or [
        "artifact_links",
        "exit_codes",
        "state_delta",
        "verification_result",
    ]
    return {
        "schema_version": "1.0",
        "enabled": True,
        "pattern": "loop-until-done-skeleton",
        "loop_mode": str(slice_contract.get("loop_mode") or "host-mediated"),
        "max_iterations": max(1, int(max_iterations or 1)),
        "current_iteration": 0,
        "stop_when": stop_when,
        "done_when": done_when,
        "continue_when": "stop condition is not met and new evidence was produced",
        "blocked_when": "policy conflict, out-of-scope result, missing evidence, no progress threshold or required approval gap",
        "required_verification": verification_command,
        "verification_command": verification_command,
        "evidence_required": evidence_required,
        "check_policy": {
            "check_recipe": verification_command or done_when or "Verification Gate or explicit closeout evidence required",
            "commands_required": bool(verification_command),
            "screenshots_required": False,
            "logs_required": False,
        },
        "stop_policy": {
            "stop_when": stop_when,
            "done_when": done_when,
            "worker_stop_signal_is_advisory": True,
            "evidence_required_for_stop": True,
            "verification_gate_required_for_done": True,
        },
        "wait_policy": {
            "mode": "none",
            "interval_seconds": 0,
            "max_wait_seconds": 0,
            "watch_targets": [],
            "wake_when": [],
            "monitor_artifact": "",
            "event_cursor": "",
        },
        "delegation_policy": {
            "host_mediated_only": True,
            "external_agent_driver_enabled": False,
            "worker_commit_allowed": False,
            "worker_push_allowed": False,
            "auto_runtime_execution_allowed": False,
        },
        "evaluation_policy": {
            "independent_evaluator_required": True,
            "worker_stop_signal_is_advisory": True,
            "verification_gate_required_for_done": True,
        },
        "no_progress_policy": {
            "enabled": True,
            "window": 2,
            "action": "operator-review",
        },
        "authority_policy": {
            "auto_commit_policy": "forbidden",
            "auto_push_policy": "forbidden",
            "mutating_runtime_requires_policy_decision": True,
        },
        "allowed_iteration_statuses": ["planned", "delegated", "results_collected", "evaluated"],
        "automatic_execution": False,
        "host_mediated_only": True,
        "raw_evidence_policy": "artifact-root-only",
        "requires_human_review_between_iterations": True,
        "iteration_result_schema": "loop-iteration-result",
        "verification_gate_required_for_done": True,
    }


def is_executable_work_unit(unit: dict[str, Any]) -> bool:
    return bool(
        isinstance(unit, dict)
        and (unit.get("id") or unit.get("work_unit_id"))
        and unit.get("action")
        and "target" in unit
        and isinstance(unit.get("params"), dict)
    )


def executable_work_unit_count(executable_work_units: list[dict[str, Any]]) -> int:
    return sum(1 for unit in executable_work_units if is_executable_work_unit(unit))


def materialize_executable_work_unit(
    raw: dict[str, Any],
    planner_unit: dict[str, Any],
    slice_contract: dict[str, Any],
) -> dict[str, Any] | None:
    source = raw.get("runtime_execution") if isinstance(raw.get("runtime_execution"), dict) else raw
    if not isinstance(source, dict) or not is_executable_work_unit(source):
        return None
    planner_id = str(planner_unit.get("work_unit_id") or source.get("work_unit_id") or source.get("id") or "")
    executable: dict[str, Any] = {
        "id": str(source.get("id") or source.get("work_unit_id") or planner_id),
        "work_unit_id": str(source.get("work_unit_id") or source.get("id") or planner_id),
        "planner_source_work_unit_id": planner_id,
        "action": str(source["action"]),
        "target": str(source.get("target") or ""),
        "params": dict(source.get("params") or {}),
        "execution_claim": "not_executed",
    }
    for key in (
        "role",
        "scope",
        "scope_key",
        "resource_class",
        "depends_on",
        "allowed_paths",
        "no_touch_paths",
        "risk_level",
        "expected_output",
        "verification_hint",
    ):
        if key in planner_unit:
            executable[key] = planner_unit[key]
        elif key in source:
            executable[key] = source[key]
    if "artifact_root" not in executable["params"] and source.get("artifact_root"):
        executable["params"]["artifact_root"] = str(source["artifact_root"])
    if "implementation_root" not in executable["params"] and slice_contract.get("implementation_root"):
        executable["params"]["implementation_root"] = str(slice_contract["implementation_root"])
    for key in (
        "allowed_paths",
        "no_touch_paths",
        "risk_level",
        "verification_hint",
        "allowed_domains",
        "allow_localhost",
        "allow_private_network",
    ):
        if key in executable and key not in executable["params"]:
            executable["params"][key] = executable[key]
    return executable


def dedupe_executable_work_units(executable_work_units: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    result: list[dict[str, Any]] = []
    for unit in executable_work_units:
        if not is_executable_work_unit(unit):
            continue
        unit_id = str(unit.get("work_unit_id") or unit.get("id") or "")
        if unit_id in seen:
            continue
        seen.add(unit_id)
        result.append(unit)
    return result


def runtime_execution_layer_record(executable_work_units: list[dict[str, Any]]) -> dict[str, Any]:
    executable_count = executable_work_unit_count(executable_work_units)
    return {
        "status": "ready" if executable_count else "planning_required",
        "skill": "wuyong-runtime-execution",
        "hook": "after_decompose",
        "adapter": "runtime_execution_skill",
        "bridge_call": "aiskill.runtime_bridge.execute(work_unit)",
        "executor": "wuyong-task-wizard/internal-modules/wuyong-runtime-execution/scripts/executor.py",
        "work_unit_schema": "id/action/target/params",
        "executable_work_unit_count": executable_count,
        "executable_work_unit_ids": [str(unit.get("work_unit_id") or unit.get("id") or "") for unit in executable_work_units if is_executable_work_unit(unit)],
        "policy_decision_status": "needs_user_decision",
        "workflow_execution_mode": "manual",
        "execution_claim": "not_executed",
        "verified_completion": False,
        "raw_evidence_policy": "artifact-root-only",
        "result_required_fields": ["success", "state_change", "observation", "evidence"],
        "forbidden_success_modes": [
            "plan_without_execution",
            "test_without_runtime",
            "log_without_state_change",
            "mock_execution",
            "simulate_execution",
            "self_judged_success",
        ],
    }


def build_contract(
    *,
    slice_contract: dict[str, Any],
    pattern: str,
    workflow_id: str,
    work_units: list[dict[str, Any]],
    executable_work_units: list[dict[str, Any]] | None = None,
    verifier_waves: list[dict[str, Any]] | None = None,
    requested_habit_profile: str = "full",
    resolved_habit_profile: str = "not-required",
    habit_profile_binding_status: str = "pending",
) -> dict[str, Any]:
    require_supported_pattern(pattern)
    components = list(BASE_FOUNDATION_COMPONENTS)
    if pattern in SCAN_PATTERNS:
        components.append("worktree-adapter")
    plan = pattern_plan(pattern)
    skeleton = pattern in SKELETON_PATTERNS
    finding_policy = FINDING_VERIFICATION_POLICIES.get(pattern, "medium-risk-low-confidence-or-missing-evidence")
    executable_units = executable_work_units or []
    baseline_target = validate_habit_profile_binding(requested_habit_profile, resolved_habit_profile, habit_profile_binding_status)
    projected_profile = resolved_habit_profile if habit_profile_binding_status == "resolved" else requested_habit_profile
    projection_source = "resolved_habit_profile" if habit_profile_binding_status == "resolved" else "requested_habit_profile"
    return {
        "workflow_id": workflow_id,
        "source_task_id": str(slice_contract.get("source_task_id", "")),
        "source_run_id": str(slice_contract.get("source_run_id", "")),
        "slice_id": str(slice_contract["slice_id"]),
        "primary_goal": str(slice_contract["primary_goal"]),
        "primary_output": str(slice_contract["primary_output"]),
        "allowed_reads": string_list(slice_contract.get("allowed_reads")),
        "allowed_writes": string_list(slice_contract.get("allowed_writes")),
        "allowed_files": string_list(slice_contract.get("allowed_files")),
        "no_touch": string_list(slice_contract.get("no_touch")),
        "max_change_budget": slice_contract.get("max_change_budget", ""),
        "verification_command": str(slice_contract.get("verification_command", "")),
        "done_when": str(slice_contract.get("done_when", "")),
        "stop_when": str(slice_contract.get("stop_when", "")),
        "evidence_required": slice_contract.get("evidence_required", []),
        "status": "pending",
        "pattern": pattern,
        "workflow_pattern": pattern,
        "workflow_pattern_status": plan["workflow_pattern_status"],
        "pattern_plan": plan,
        "foundation_skill": "wuyong-runtime-foundation",
        "foundation_components": components,
        "after_decompose_hooks": ["runtime_execution_skill"],
        "runtime_execution_layer": runtime_execution_layer_record(executable_units),
        "canonical_habit_skill": "wuyong-habit",
        "habit_profile_authority": "wuyong-habit",
        "requested_habit_profile": requested_habit_profile,
        "resolved_habit_profile": resolved_habit_profile,
        "habit_profile_binding_status": habit_profile_binding_status,
        "habit_profile": projected_profile,
        "requested_skill": "wuyong-habit-ultra" if requested_habit_profile == "ultra" else "wuyong-habit",
        "legacy_profile_projection_source": projection_source,
        "legacy_profile_projection_authority": "none",
        "activation_source": "workflow-runtime",
        "legacy_alias_used": False,
        "adaptive_concurrency": True,
        "baseline_target_preference": baseline_target,
        "continuous_refill": {
            "enabled": True,
            "maintain_until_exhausted": True,
            "refill_trigger_policy": [
                "agent_exit",
                "post_wave",
                "post_cleanup",
                "post_critical_section",
                "resume",
            ],
            "target_profile": projected_profile,
            "baseline_refill_target": baseline_target,
            "no_refill_requires_downshift_record": True,
        },
        "mode_hard_ceiling": 8 if projected_profile == "ultra" else None,
        "static_agent_cap_enabled": False,
        "active_slice_limit": 1,
        "cross_slice_parallel": False,
        "external_agent_driver_enabled": False,
        "runtime_mode": "dynamic_workflow",
        "workflow_execution_mode": "manual",
        "workflow_auto_authorization_source": "",
        "auto_background_runtime": False,
        "auto_agent_execution": False,
        "auto_write_policy": "blocked",
        "auto_commit_policy": "forbidden",
        "auto_push_policy": "forbidden",
        "execution_plan_status": "allowed_for_loop_planning" if pattern == "loop-until-done-skeleton" else "planning_required" if skeleton else "allowed",
        "spawn_decision": "host_mediated_required" if pattern == "loop-until-done-skeleton" else "no_spawn" if skeleton else "spawn",
        "desired_target_agent_count": len(work_units),
        "effective_target_agent_count": len([unit for unit in work_units if unit.get("status") == "ready"]),
        "downshift_reasons": [],
        "materialized_ready_work_unit_count": len(work_units),
        "planner_work_unit_count": len(work_units),
        "executable_work_unit_count": len(executable_units),
        "planner_work_units": work_units,
        "work_units": work_units,
        "executable_work_units": executable_units,
        "serialization_waves": serialization_waves(work_units),
        "verifier_waves": verifier_waves if verifier_waves is not None else verifier_wave_for(pattern, work_units),
        "finding_verification_policy": finding_policy,
        "evidence_ledger_required": True,
        "conflict_matrix_required": True,
        "finding_dedupe_policy": {
            "mode": "cross-work-unit",
            "include_work_unit_id": False,
            "normalize_title": True,
            "normalize_summary": True,
            "strategy": "orchestrator-generated-when-missing",
            "key_fields": [
                "normalized title",
                "normalized summary",
                "claim_type",
                "scope",
                "affected_paths",
                "evidence_links",
                "source_refs",
            ],
        },
        "worktree_decision_deferred": pattern in SCAN_PATTERNS,
        "synthesis_strategy": SYNTHESIS_STRATEGIES[pattern],
        "evidence_schema": "artifact-links-only",
        "artifact_policy": "artifact-root-only",
        "verification_gate": "required",
        "completion_decision": "unverified",
        "compiler": {
            "name": "workflow_pattern_compiler",
            "version": "0.9",
            "compile_only": True,
            "executes_workflow": False,
            "spawns_agents": False,
            "reads_raw_evidence": False,
        },
    }


def compile_units_from_slice(slice_contract: dict[str, Any], pattern: str) -> list[dict[str, Any]]:
    no_touch = string_list(slice_contract.get("no_touch"))
    verification_hint = str(slice_contract.get("verification_command") or slice_contract.get("done_when") or "Verification Gate required")
    scopes = scope_candidates(slice_contract)
    units: list[dict[str, Any]] = []
    if pattern == "diagnose-fix-verify-skeleton":
        return [
            work_unit("wu-diagnose", "diagnosis-owner", "diagnose", scopes, no_touch, "Diagnose failure signal and evidence gaps only.", verification_hint, resource_class="control"),
            work_unit("wu-candidate-fix", "candidate-fix-owner", "candidate-fix", scopes, no_touch, "Draft candidate fix plan gated by allowed writes.", verification_hint, depends_on=["wu-diagnose"], resource_class="control"),
            work_unit("wu-verify", "verification-owner", "verify", scopes, no_touch, "Plan verification wave; do not run automatic fix loop.", verification_hint, depends_on=["wu-candidate-fix"], resource_class="control"),
        ]
    if pattern == "loop-until-done-skeleton":
        return [
            work_unit("wu-loop-policy", "loop-policy-owner", "loop-policy", scopes, no_touch, "Define max_iterations, stop_when and required_verification. Do not execute loop.", verification_hint, resource_class="control"),
        ]
    role_by_pattern = {
        "fan-out-and-synthesize": "independent-worker",
        "adversarial-verification": "claim-worker",
        "generate-and-filter": "candidate-generator",
        "tournament": "tournament-contestant",
        "commit-range-scan": "readonly-commit-scan",
        "branch-matrix-scan": "readonly-branch-scan",
    }
    for index, scope in enumerate(scopes, start=1):
        safe_id = "".join(ch if ch.isalnum() else "-" for ch in scope).strip("-").lower() or str(index)
        units.append(
            work_unit(
                f"wu-{safe_id}",
                role_by_pattern.get(pattern, "workflow-worker"),
                scope,
                [scope],
                no_touch,
                f"Produce context-safe output for {scope}.",
                verification_hint,
                risk_level="low" if pattern in SCAN_PATTERNS else "medium",
                resource_class="readonly",
            )
        )
    return units


def safe_ref_id(label: str, index: int) -> str:
    safe = "".join(ch if ch.isalnum() else "-" for ch in label).strip("-").lower()
    return f"ref-{safe or index}"


def normalize_ref_item(ref: Any, index: int) -> dict[str, Any]:
    if isinstance(ref, dict):
        source_ref = str(ref.get("ref") or ref.get("source_ref") or ref.get("name") or ref.get("id") or f"ref-{index:03d}")
        label = str(ref.get("label") or ref.get("name") or source_ref)
        return {
            "ref_id": str(ref.get("ref_id") or ref.get("id") or safe_ref_id(label, index)),
            "ref": source_ref,
            "label": label,
            "group": str(ref.get("group") or ""),
            "commit_sha": str(ref.get("commit_sha") or ""),
            "parent_ref": str(ref.get("parent_ref") or ""),
            "path_filters": string_list(ref.get("path_filters")),
        }
    if isinstance(ref, list):
        label = "+".join(str(item) for item in ref)
    else:
        label = str(ref)
    return {
        "ref_id": safe_ref_id(label, index),
        "ref": label,
        "label": label,
        "group": "",
        "commit_sha": "",
        "parent_ref": "",
        "path_filters": [],
    }


def normalize_ref_payload(payload: Any) -> dict[str, Any]:
    repo_identity = "generic-project"
    if isinstance(payload, dict):
        refs = payload.get("refs", [])
        repo_identity = str(payload.get("repo_identity") or repo_identity)
    else:
        refs = payload
    if not isinstance(refs, list):
        raise ValueError("refs must be a list")
    return {
        "repo_identity": repo_identity,
        "refs": [normalize_ref_item(ref, index) for index, ref in enumerate(refs, start=1)],
    }


def ref_label(ref: Any) -> str:
    if isinstance(ref, dict):
        return str(ref.get("label") or ref.get("name") or ref.get("ref") or ref.get("id") or "ref")
    if isinstance(ref, list):
        return "+".join(str(item) for item in ref)
    return str(ref)


def infer_ref_pattern(refs: list[Any]) -> str:
    labels = []
    for ref in refs:
        if isinstance(ref, dict):
            labels.append(" ".join(str(ref.get(key) or "") for key in ("label", "ref", "group")).lower())
        else:
            labels.append(ref_label(ref).lower())
    if any("branch" in label or "origin/" in label or "refs/heads/" in label for label in labels):
        return "branch-matrix-scan"
    return "commit-range-scan"


def compile_ref_matrix_units(slice_contract: dict[str, Any], ref_matrix: dict[str, Any]) -> list[dict[str, Any]]:
    allowed_paths = unique_strings(string_list(slice_contract.get("allowed_reads")) + string_list(slice_contract.get("allowed_files")))
    no_touch = unique_strings(string_list(slice_contract.get("no_touch")) + [".git", "codex_context", "codex_artifact"])
    units: list[dict[str, Any]] = []
    for index, ref in enumerate(ref_matrix.get("refs", []), start=1):
        label = str(ref.get("label") or ref.get("ref") or ref.get("ref_id") or f"ref-{index:03d}")
        ref_id = str(ref.get("ref_id") or safe_ref_id(label, index))
        safe_id = "".join(ch if ch.isalnum() else "-" for ch in ref_id).strip("-").lower() or str(index)
        unit = work_unit(
            f"wu-ref-{safe_id}",
            "readonly-ref-analyzer",
            label,
            allowed_paths,
            no_touch,
            f"Analyze readonly ref / commit / branch evidence for ref {label}; do not create worktree.",
            str(slice_contract.get("verification_command") or "readonly ref analysis must preserve artifact links"),
            risk_level="low",
            resource_class="readonly",
        )
        unit.update(
            {
                "source_ref": str(ref.get("ref") or ""),
                "ref_id": ref_id,
                "ref_label": label,
                "commit_sha": str(ref.get("commit_sha") or ""),
                "parent_ref": str(ref.get("parent_ref") or ""),
                "path_filters": string_list(ref.get("path_filters")),
                "cache_key_material": {
                    "repo_identity": str(ref_matrix.get("repo_identity") or "generic-project"),
                    "ref_id": ref_id,
                    "ref": str(ref.get("ref") or ""),
                    "commit_sha": str(ref.get("commit_sha") or ""),
                    "path_filters": string_list(ref.get("path_filters")),
                    "prompt_template": "readonly-ref-analysis-v0.7",
                },
            }
        )
        units.append(unit)
    return units


def raw_planner_work_units(payload: Any) -> list[Any]:
    if isinstance(payload, dict):
        raw_units = payload.get("planner_work_units", payload.get("work_units"))
        if raw_units is None and payload.get("executable_work_units") is not None:
            raw_units = payload.get("executable_work_units")
    else:
        raw_units = payload
    if not isinstance(raw_units, list) or not raw_units:
        raise ValueError("work-units must be a non-empty list or object with work_units")
    return raw_units


def raw_executable_work_units(payload: Any) -> list[Any]:
    if not isinstance(payload, dict):
        return []
    raw_units = payload.get("executable_work_units", [])
    if raw_units in (None, ""):
        return []
    if not isinstance(raw_units, list):
        raise ValueError("executable_work_units must be a list")
    return raw_units


def normalize_raw_work_units(raw_units: list[Any], slice_contract: dict[str, Any]) -> list[dict[str, Any]]:
    inherited_no_touch = string_list(slice_contract.get("no_touch"))
    known_unit_ids = {
        str(raw.get("work_unit_id") or raw.get("id") or f"wu-{index}")
        for index, raw in enumerate(raw_units, start=1)
        if isinstance(raw, dict)
    }
    normalized: list[dict[str, Any]] = []
    for index, raw in enumerate(raw_units, start=1):
        if not isinstance(raw, dict):
            raise ValueError(f"work_units[{index - 1}] must be object")
        unit_id = str(raw.get("work_unit_id") or raw.get("id") or f"wu-{index}")
        scope = str(raw.get("scope") or raw.get("path") or unit_id)
        allowed_paths = (
            string_list(raw.get("allowed_paths"))
            or unique_strings([*string_list(raw.get("allowed_reads")), *string_list(raw.get("allowed_writes")), *string_list(raw.get("allowed_files"))])
            or [scope]
        )
        raw_dependency = raw.get("depends_on") if "depends_on" in raw else raw.get("dependency")
        depends_on = dependency_list(raw_dependency)
        if "depends_on" not in raw and any(marker in str(raw.get("dependency") or "") for marker in ("when present", "if present")):
            depends_on = [dependency for dependency in depends_on if dependency in known_unit_ids]
        resource_class = canonical_resource_class_for_unit(raw)
        unit = work_unit(
            unit_id,
            str(raw.get("role") or "workflow-worker"),
            scope,
            allowed_paths,
            string_list(raw.get("no_touch_paths")) or string_list(raw.get("no_touch")) or inherited_no_touch,
            str(raw.get("expected_output") or "Produce context-safe workflow output."),
            str(raw.get("verification_hint") or slice_contract.get("verification_command") or "Verification Gate required"),
            depends_on=depends_on,
            risk_level=str(raw.get("risk_level") or "medium"),
            resource_class=resource_class,
            status=str(raw.get("status") or "ready"),
            state=str(raw.get("state") or raw.get("status") or "ready"),
        )
        for key in ("dependency", "can_run_parallel", "conflict_boundary", "allowed_reads", "allowed_writes"):
            if key in raw:
                unit[key] = raw[key]
        if resource_class == "write_candidate" and raw.get("write_paths"):
            unit["write_paths"] = string_list(raw.get("write_paths"))
        if resource_class == "write_candidate" and raw.get("worktree_id"):
            unit["worktree_id"] = str(raw.get("worktree_id"))
        normalized.append(unit)
    return normalized


def normalize_work_unit_bundle(payload: Any, slice_contract: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    raw_units = raw_planner_work_units(payload)
    planner_units = normalize_raw_work_units(raw_units, slice_contract)
    planner_by_id = {
        str(unit.get("work_unit_id") or unit.get("id") or ""): unit
        for unit in planner_units
    }
    executable_units: list[dict[str, Any]] = []
    for raw, planner_unit in zip(raw_units, planner_units):
        if not isinstance(raw, dict):
            continue
        executable = materialize_executable_work_unit(raw, planner_unit, slice_contract)
        if executable:
            executable_units.append(executable)
    for raw in raw_executable_work_units(payload):
        if not isinstance(raw, dict):
            raise ValueError("executable_work_units entries must be object")
        source = raw.get("runtime_execution") if isinstance(raw.get("runtime_execution"), dict) else raw
        source_id = str(
            source.get("planner_source_work_unit_id")
            or source.get("source_work_unit_id")
            or source.get("work_unit_id")
            or source.get("id")
            or ""
        )
        planner_unit = planner_by_id.get(source_id, {})
        executable = materialize_executable_work_unit(raw, planner_unit, slice_contract)
        if executable:
            executable_units.append(executable)
    return planner_units, dedupe_executable_work_units(executable_units)
def contract_profile_kwargs(args: argparse.Namespace) -> dict[str, str]:
    return {
        "requested_habit_profile": args.requested_habit_profile,
        "resolved_habit_profile": args.resolved_habit_profile,
        "habit_profile_binding_status": args.habit_profile_binding_status,
    }


def add_habit_profile_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--requested-habit-profile", choices=("auto", *HABIT_PROFILE_BASELINES), default="full")
    parser.add_argument("--resolved-habit-profile", choices=("not-required", *HABIT_PROFILE_BASELINES), default="not-required")
    parser.add_argument("--habit-profile-binding-status", choices=tuple(sorted(HABIT_PROFILE_BINDING_STATUSES)), default="pending")




def compile_from_slice(args: argparse.Namespace) -> dict[str, Any]:
    pattern = args.pattern
    require_supported_pattern(pattern)
    slice_contract = load_json(Path(args.slice_contract))
    errors = validate_slice_contract(slice_contract)
    if errors:
        return {"status": "FAIL", "error_code": "invalid_slice_contract", "validation_errors": errors, "recoverability": "fix-slice-contract"}
    units = compile_units_from_slice(slice_contract, pattern)
    if not units:
        return {"status": "FAIL", "error_code": "no_work_units", "message": "slice contract did not materialize work units", "recoverability": "add-allowed-scope-or-work-units"}
    contract = build_contract(slice_contract=slice_contract, pattern=pattern, workflow_id=args.workflow_id, work_units=units, **contract_profile_kwargs(args))
    if pattern == "loop-until-done-skeleton":
        contract["loop_policy"] = loop_policy(slice_contract, getattr(args, "max_iterations", 3))
    if pattern == "diagnose-fix-verify-skeleton":
        contract["diagnose_fix_verify_policy"] = {
            "sequence": ["diagnose", "candidate_fix", "verify"],
            "write_tasks_gated": True,
            "automatic_fix_execution": False,
            "planning_required": True,
        }
    write_json(Path(args.output), contract)
    return {"status": "written", "workflow_id": args.workflow_id, "pattern": pattern, "output": args.output, "work_unit_count": len(units)}


def compile_ref_matrix(args: argparse.Namespace) -> dict[str, Any]:
    slice_contract = load_json(Path(args.slice_contract))
    errors = validate_slice_contract(slice_contract, readonly=True)
    if errors:
        return {"status": "FAIL", "error_code": "invalid_slice_contract", "validation_errors": errors, "recoverability": "fix-slice-contract"}
    ref_matrix = normalize_ref_payload(load_json(Path(args.refs)))
    refs = ref_matrix["refs"]
    if not refs:
        return {"status": "FAIL", "error_code": "empty_refs", "message": "refs must not be empty", "recoverability": "add-refs"}
    pattern = infer_ref_pattern(refs)
    units = compile_ref_matrix_units(slice_contract, ref_matrix)
    contract = build_contract(slice_contract=slice_contract, pattern=pattern, workflow_id=args.workflow_id, work_units=units, **contract_profile_kwargs(args))
    contract["no_touch"] = unique_strings(string_list(slice_contract.get("no_touch")) + [".git", "codex_context", "codex_artifact"])
    contract["ref_matrix_analysis"] = {
        "enabled": True,
        "repo_identity": ref_matrix["repo_identity"],
        "refs": refs,
        "ref_matrix_required": True,
        "history_synthesis_required": True,
        "readonly": True,
        "creates_worktree": False,
        "worktree_decision_deferred": True,
    }
    write_json(Path(args.output), contract)
    return {"status": "written", "workflow_id": args.workflow_id, "pattern": pattern, "output": args.output, "work_unit_count": len(units)}


def compile_from_work_units(args: argparse.Namespace) -> dict[str, Any]:
    pattern = args.pattern
    require_supported_pattern(pattern)
    slice_contract = load_json(Path(args.slice_contract))
    errors = validate_slice_contract(slice_contract)
    if errors:
        return {"status": "FAIL", "error_code": "invalid_slice_contract", "validation_errors": errors, "recoverability": "fix-slice-contract"}
    units, executable_units = normalize_work_unit_bundle(load_json(Path(args.work_units)), slice_contract)
    contract = build_contract(
        slice_contract=slice_contract,
        pattern=pattern,
        workflow_id=args.workflow_id,
        work_units=units,
        executable_work_units=executable_units,
        **contract_profile_kwargs(args),
    )
    if pattern == "loop-until-done-skeleton":
        contract["loop_policy"] = loop_policy(slice_contract, getattr(args, "max_iterations", 3))
    write_json(Path(args.output), contract)
    return {
        "status": "written",
        "workflow_id": args.workflow_id,
        "pattern": pattern,
        "output": args.output,
        "work_unit_count": len(units),
        "planner_work_unit_count": len(units),
        "executable_work_unit_count": len(executable_units),
    }


def list_patterns() -> dict[str, Any]:
    return {
        "status": "OK",
        "patterns": [
            {
                "name": pattern,
                "skeleton_only": pattern in SKELETON_PATTERNS,
                "primitive_sequence": PATTERN_PRIMITIVES[pattern],
                "executes_workflow": False,
            }
            for pattern in SUPPORTED_PATTERNS
        ],
    }


def main() -> int:
    argv = sys.argv[1:]
    if "--format" in argv:
        idx = argv.index("--format")
        if idx + 1 < len(argv):
            value = argv[idx + 1]
            del argv[idx : idx + 2]
            argv = ["--format", value, *argv]
    parser = argparse.ArgumentParser(prog="workflow_pattern_compiler.py")
    parser.add_argument("--format", choices=("json", "text"), default="json")
    sub = parser.add_subparsers(dest="cmd")

    sub.add_parser("list-patterns")

    from_slice = sub.add_parser("compile-from-slice")
    from_slice.add_argument("--slice-contract", required=True)
    from_slice.add_argument("--pattern", required=True)
    from_slice.add_argument("--workflow-id", required=True)
    from_slice.add_argument("--output", required=True)
    from_slice.add_argument("--max-iterations", type=int, default=3)
    add_habit_profile_arguments(from_slice)

    ref_matrix = sub.add_parser("compile-ref-matrix-analysis")
    ref_matrix.add_argument("--slice-contract", required=True)
    ref_matrix.add_argument("--refs", required=True)
    ref_matrix.add_argument("--workflow-id", required=True)
    ref_matrix.add_argument("--output", required=True)
    add_habit_profile_arguments(ref_matrix)

    from_units = sub.add_parser("compile-from-work-units")
    from_units.add_argument("--slice-contract", required=True)
    from_units.add_argument("--work-units", required=True)
    from_units.add_argument("--pattern", required=True)
    from_units.add_argument("--workflow-id", required=True)
    from_units.add_argument("--output", required=True)
    from_units.add_argument("--max-iterations", type=int, default=3)
    add_habit_profile_arguments(from_units)

    args = parser.parse_args(argv)
    try:
        if args.cmd == "list-patterns":
            return emit(list_patterns(), args.format)
        if args.cmd == "compile-from-slice":
            return emit(compile_from_slice(args), args.format)
        if args.cmd == "compile-ref-matrix-analysis":
            return emit(compile_ref_matrix(args), args.format)
        if args.cmd == "compile-from-work-units":
            return emit(compile_from_work_units(args), args.format)
    except ValueError as exc:
        text = str(exc)
        if text.startswith("unsupported_workflow_pattern:"):
            return fail("unsupported_workflow_pattern", text.split(":", 1)[1], args.format, "choose-supported-pattern")
        return fail("invalid_input", text, args.format)
    except Exception as exc:  # noqa: BLE001 - CLI boundary.
        return fail("workflow_pattern_compiler_exception", str(exc), args.format, "inspect-input")
    return fail("unknown_command", "Unsupported workflow_pattern_compiler command", args.format)


if __name__ == "__main__":
    raise SystemExit(main())
