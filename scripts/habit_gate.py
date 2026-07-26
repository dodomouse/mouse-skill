#!/usr/bin/env python3
"""Gate real delegation evidence without fixed agent-pool semantics."""

from __future__ import annotations

import argparse
from datetime import datetime
import json
import posixpath
import sys
import time
from typing import Any, Callable

from habit_concurrency import (
    CANONICAL_HABIT_SKILL,
    habit_profile_for,
    normalize_habit_mode,
    plan_adaptive_concurrency,
    resolve_habit_request,
)


HABIT_REENTRY_CLEANUP_FIELDS: list[str] = []
BLOCKED_ACTIONS_WHEN_UNSATISFIED = [
    "claim_real_parallel_satisfied",
    "claim_real_delegation_verified",
    "claim_task_complete_from_worker_result",
]
PREFLIGHT_ALLOWED_ACTIONS = ["inspect", "materialize-independent-work-units", "check-host-capability"]
LIVE_STATES = {"active", "inflight", "running", "spawned", "started"}
COMPLETED_STATES = {"done", "passed", "success", "succeeded", "complete", "completed", "satisfied", "verified"}


def _text(value: Any) -> str:
    return str(value or "").strip()


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def resolve_requested_habit_mode(
    requested_mode: str,
    activation_text: str = "",
    inherited_habit_mode: str = "",
    same_task_continuation: bool = False,
    wizard_latched: bool = False,
) -> dict[str, Any]:
    source = requested_mode or inherited_habit_mode or CANONICAL_HABIT_SKILL
    resolution = resolve_habit_request(source, activation_text=activation_text)
    normalized = normalize_habit_mode(resolution["habit_mode"])
    return {
        **resolution,
        "requested_mode": normalized,
        "mode_resolution_source": "explicit" if requested_mode else "inherited",
        "same_task_continuation": bool(same_task_continuation),
        "wizard_latched": bool(wizard_latched),
        "explicit_habit_full_request": habit_profile_for(source) == "full",
        "inherited_full_mode_required": not requested_mode and habit_profile_for(inherited_habit_mode) == "full",
    }


def _parse_time(value: Any) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    text = _text(value)
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        pass
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _paths(item: dict[str, Any]) -> list[str]:
    raw = item.get("owned_paths")
    if not isinstance(raw, list):
        raw = item.get("write_paths")
    paths: list[str] = []
    for path in _list(raw):
        if not isinstance(path, str) or not path.strip():
            continue
        normalized = posixpath.normpath(path.replace("\\", "/").strip()).rstrip("/").lower()
        if normalized and normalized not in paths:
            paths.append(normalized)
    return paths


def _paths_overlap(left: str, right: str) -> bool:
    if left in {".", "/"} or right in {".", "/"}:
        return bool(left and right)
    return left == right or left.startswith(right + "/") or right.startswith(left + "/")


def _intervals_overlap(left: dict[str, Any], right: dict[str, Any]) -> bool:
    left_start = _parse_time(left.get("started_at"))
    left_end = _parse_time(left.get("ended_at"))
    right_start = _parse_time(right.get("started_at"))
    right_end = _parse_time(right.get("ended_at"))
    if None in {left_start, left_end, right_start, right_end}:
        return False
    return max(float(left_start), float(right_start)) < min(float(left_end), float(right_end))


def _validate_evidence(agent_evidence: Any, real_parallel_required: bool) -> dict[str, Any]:
    rows = _list(agent_evidence)
    problems: list[str] = []
    normalized: list[dict[str, Any]] = []
    assignments: set[str] = set()
    runtimes: set[str] = set()
    work_units: set[str] = set()
    for index, raw in enumerate(rows):
        if not isinstance(raw, dict):
            problems.append(f"agent_evidence[{index}] must be an object")
            continue
        row = dict(raw)
        assignment_id = _text(row.get("assignment_id"))
        runtime_id = _text(row.get("runtime_agent_id") or row.get("spawn_call_id"))
        work_unit_id = _text(row.get("work_unit_id"))
        if not assignment_id:
            problems.append(f"agent_evidence[{index}] missing assignment_id")
        elif assignment_id in assignments:
            problems.append(f"duplicate assignment_id: {assignment_id}")
        if not runtime_id:
            problems.append(f"agent_evidence[{index}] missing runtime_agent_id_or_spawn_call_id")
        elif real_parallel_required and runtime_id in runtimes:
            problems.append(f"duplicate runtime identity: {runtime_id}")
        if not work_unit_id:
            problems.append(f"agent_evidence[{index}] missing work_unit_id")
        elif work_unit_id in work_units:
            problems.append(f"duplicate work_unit_id: {work_unit_id}")
        assignments.add(assignment_id)
        runtimes.add(runtime_id)
        work_units.add(work_unit_id)
        normalized.append(row)

    dependencies_independent = True
    owned_paths_disjoint = True
    overlap = False
    if real_parallel_required:
        if len(normalized) < 2:
            problems.append("real_parallel_required needs at least two assignment records")
        if len(assignments - {""}) < 2:
            problems.append("real_parallel_required needs at least two unique assignment_id values")
        if len(runtimes - {""}) < 2:
            problems.append("real_parallel_required needs at least two unique runtime identities")
        if len(work_units - {""}) < 2:
            problems.append("real_parallel_required needs at least two unique work_unit_id values")
        for index, row in enumerate(normalized):
            raw_paths = row.get("owned_paths")
            if not isinstance(raw_paths, list) or not raw_paths:
                problems.append(f"agent_evidence[{index}] owned_paths must be a non-empty string list")
            elif any(not isinstance(path, str) or not path.strip() for path in raw_paths):
                problems.append(f"agent_evidence[{index}] owned_paths must contain only non-empty strings")
            dependency_value = row.get("dependencies") if "dependencies" in row else row.get("depends_on")
            if not isinstance(dependency_value, list):
                problems.append(f"agent_evidence[{index}] dependencies must be a list")
            elif any(not isinstance(dependency, str) or not dependency.strip() for dependency in dependency_value):
                problems.append(f"agent_evidence[{index}] dependencies must contain only non-empty strings")
            if _text(row.get("status")).lower() not in COMPLETED_STATES:
                problems.append(f"agent_evidence[{index}] status must be completed")
            if not _text(row.get("result_reference")):
                problems.append(f"agent_evidence[{index}] missing result_reference")
            started_at = _parse_time(row.get("started_at"))
            ended_at = _parse_time(row.get("ended_at"))
            if started_at is None or ended_at is None or ended_at <= started_at:
                problems.append(f"agent_evidence[{index}] has invalid execution interval")
            elif ended_at > time.time() + 300:
                problems.append(f"agent_evidence[{index}] execution interval is in the future")

        graph: dict[str, set[str]] = {}
        for row in normalized:
            work_unit_id = _text(row.get("work_unit_id"))
            dependencies = {
                _text(item)
                for item in _list(row.get("dependencies") if "dependencies" in row else row.get("depends_on"))
                if _text(item)
            }
            graph[work_unit_id] = dependencies
            if work_unit_id in dependencies:
                problems.append(f"{work_unit_id} cannot depend on itself")
            unknown = sorted(dependencies - work_units)
            if unknown:
                problems.append(f"{work_unit_id} has unknown dependencies: {','.join(unknown)}")

        def reachable(source: str, target: str, visiting: set[str] | None = None) -> bool:
            if source not in graph:
                return False
            current = set(visiting or ())
            if source in current:
                return False
            current.add(source)
            for dependency in graph[source]:
                if dependency == target or reachable(dependency, target, current):
                    return True
            return False

        for work_unit_id in graph:
            if any(reachable(dependency, work_unit_id, {work_unit_id}) for dependency in graph[work_unit_id]):
                problems.append(f"dependency cycle includes {work_unit_id}")
        graph_ids = sorted(graph)
        for left_index, left_id in enumerate(graph_ids):
            for right_id in graph_ids[left_index + 1 :]:
                if reachable(left_id, right_id) or reachable(right_id, left_id):
                    dependencies_independent = False

        for left_index, left in enumerate(normalized):
            left_id = _text(left.get("work_unit_id"))
            left_dependencies = {_text(item) for item in _list(left.get("dependencies") or left.get("depends_on"))}
            for right in normalized[left_index + 1 :]:
                right_id = _text(right.get("work_unit_id"))
                right_dependencies = {_text(item) for item in _list(right.get("dependencies") or right.get("depends_on"))}
                if right_id in left_dependencies or left_id in right_dependencies:
                    dependencies_independent = False
                if any(_paths_overlap(a, b) for a in _paths(left) for b in _paths(right)):
                    owned_paths_disjoint = False
                overlap = overlap or _intervals_overlap(left, right)
        if not dependencies_independent:
            problems.append("real_parallel_required work units must be dependency-independent")
        if not owned_paths_disjoint:
            problems.append("real_parallel_required work units must have disjoint owned_paths")
        if len(normalized) >= 2 and not overlap:
            problems.append("real_parallel_required needs overlapping execution intervals")

    return {
        "rows": normalized,
        "problems": problems,
        "structure_ok": not problems,
        "assignment_ids": sorted(assignments - {""}),
        "runtime_ids": sorted(runtimes - {""}),
        "work_unit_ids": sorted(work_units - {""}),
        "owned_paths_disjoint": owned_paths_disjoint,
        "dependency_independent": dependencies_independent,
        "execution_time_overlap": overlap,
    }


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
    del cleanup_result, codex_process_name, process_session_reset, task_agent_ceiling
    resolution = resolve_requested_habit_mode(
        requested_mode,
        activation_text=activation_text,
        inherited_habit_mode=inherited_habit_mode,
        same_task_continuation=same_task_continuation,
        wizard_latched=wizard_latched,
    )
    plan_inputs = dict(concurrency_inputs or {})
    plan_inputs.setdefault("habit_mode", resolution["requested_mode"])
    plan_inputs.setdefault("task_phase", task_phase)
    plan_inputs.setdefault("activation_text", activation_text)
    plan = plan_adaptive_concurrency(plan_inputs)
    real_parallel_required = bool(plan.get("real_parallel_required"))
    evidence = _validate_evidence(agent_evidence, real_parallel_required)

    provenance_required = bool(evidence["rows"]) or real_parallel_required
    provenance = {
        "status": "host-verifier-required" if provenance_required else "not-required",
        "problems": ["delegation evidence needs host provenance verification"] if provenance_required else [],
    }
    if evidence["rows"] and provenance_verifier:
        try:
            raw = provenance_verifier({"agent_evidence": evidence["rows"], "concurrency_plan": plan})
            provenance = dict(raw) if isinstance(raw, dict) else {"status": "invalid", "problems": ["invalid provenance verifier result"]}
        except Exception as exc:  # defensive host boundary
            provenance = {"status": "error", "problems": [str(exc)]}
    provenance_ok = (
        provenance.get("status") in {"not-required", "satisfied", "verified", "pass"}
        and not _list(provenance.get("problems"))
    )

    claimed_spawn = _text(agent_spawn_status).lower() in {"satisfied", "spawned", "pass", "verified"}
    evidence_ok = evidence["structure_ok"] and provenance_ok
    hard_parallel_ok = (
        evidence["structure_ok"]
        and provenance_ok
        and len(evidence["assignment_ids"]) >= 2
        and len(evidence["runtime_ids"]) >= 2
        and len(evidence["work_unit_ids"]) >= 2
        and evidence["owned_paths_disjoint"]
        and evidence["dependency_independent"]
        and evidence["execution_time_overlap"]
    )
    if plan["execution_plan_status"] == "blocked":
        activation_status = "blocked"
    elif real_parallel_required and not hard_parallel_ok:
        activation_status = "blocked"
    elif claimed_spawn and not evidence["rows"]:
        activation_status = "blocked"
    elif claimed_spawn and not evidence_ok:
        activation_status = "blocked"
    else:
        activation_status = "satisfied"

    blocked_actions = list(BLOCKED_ACTIONS_WHEN_UNSATISFIED) if activation_status != "satisfied" else []
    return {
        "requested_mode": resolution["requested_mode"],
        "canonical_habit_skill": resolution["canonical_habit_skill"],
        "habit_profile": resolution["habit_profile"],
        "requested_skill": resolution["requested_skill"],
        "legacy_alias_used": resolution["legacy_alias_used"],
        "mode_resolution_source": resolution["mode_resolution_source"],
        "activation_source": resolution["activation_source"],
        "same_task_continuation": resolution["same_task_continuation"],
        "wizard_latched": resolution["wizard_latched"],
        "task_phase": task_phase,
        "parallel_policy": "parallel-independent-preference",
        "real_parallel_required": real_parallel_required,
        "real_parallel_evidence_ok": hard_parallel_ok if real_parallel_required else None,
        "assignment_count": len(evidence["assignment_ids"]),
        "runtime_identity_count": len(evidence["runtime_ids"]),
        "owned_paths_disjoint": evidence["owned_paths_disjoint"],
        "dependency_independent": evidence["dependency_independent"],
        "execution_time_overlap": evidence["execution_time_overlap"],
        "agent_evidence_count": len(evidence["rows"]),
        "agent_evidence_structure_ok": evidence["structure_ok"],
        "agent_evidence_problems": evidence["problems"],
        "agent_evidence_delegation_ids": evidence["assignment_ids"],
        "agent_evidence_runtime_ids": evidence["runtime_ids"],
        "agent_evidence_work_unit_ids": evidence["work_unit_ids"],
        "agent_evidence_provenance_ok": provenance_ok,
        "host_provenance_verifier_status": provenance.get("status", "not-required"),
        "spawned_agent_count": max(0, int(spawned_agent_count or 0)),
        "agent_spawn_status": _text(agent_spawn_status) or "not-required",
        "spawn_driver_status": plan["spawn_driver_status"],
        "single_agent_fallback": plan["single_agent_fallback"],
        "concurrency_plan": plan,
        "activation_status": activation_status,
        "evidence_status": "satisfied" if evidence_ok else "blocked",
        "count_status": "retired",
        "agent_floor": 0,
        "agent_floor_semantics": "retired",
        "baseline_target_agent_count": 0,
        "required_active_agent_count": 0,
        "adaptive_concurrency_status": "retired",
        "pool_continuity_status": "retired",
        "pool_continuity_ok": True,
        "pool_continuity_problems": [],
        "full_load_gate_required": False,
        "full_load_gate_status": "not-required",
        "downshift_record_required": False,
        "downshift_record_ok": True,
        "downshift_record": {"status": "retired", "reasons": []},
        "cleanup_gate_status": "not-required",
        "cleanup_gate_blocks_activation": False,
        "blocked_actions": blocked_actions,
        "allowed_next_actions": ["single-agent-execution"] if plan["single_agent_fallback"] else ["execute-runnable-work-units"],
        "single_session_execution_allowed": activation_status == "satisfied",
        "continuation_allowed": activation_status == "satisfied",
        "cannot_claim_done_reasons": [] if activation_status == "satisfied" else evidence["problems"] + plan["problems"],
        "must_not_fall_through_to_plain_shell": real_parallel_required and activation_status != "satisfied",
        "plain_shell_fallback_allowed": not real_parallel_required,
        "progress_update_max_interval_seconds": 30,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate independent habit delegation")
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
        concurrency_inputs = json.loads(args.concurrency_inputs_json) if args.concurrency_inputs_json else None
    except json.JSONDecodeError as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    result = evaluate_habit_gate(
        args.requested_mode,
        args.spawned_agent_count,
        evidence,
        args.agent_spawn_status,
        args.task_phase,
        activation_text=args.activation_text,
        inherited_habit_mode=args.inherited_habit_mode,
        same_task_continuation=args.same_task_continuation,
        wizard_latched=args.wizard_latched,
        codex_process_name=args.codex_process_name,
        process_session_reset=args.process_session_reset,
        concurrency_inputs=concurrency_inputs,
        task_agent_ceiling=args.task_agent_ceiling,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
