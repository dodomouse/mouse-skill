#!/usr/bin/env python3
from __future__ import annotations

import argparse
import errno
import hashlib
import json
import os
import posixpath
import re
import shlex
import stat
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any


DECISIONS = {"done", "partial", "blocked", "unverified", "out_of_scope"}
DEFAULT_PRIMITIVES = ("fan_out", "barrier_join", "adversarial_verify", "synthesize", "closeout")
SUPPORTED_PRIMITIVES = {
    "sequential_pipeline",
    "fan_out",
    "barrier_join",
    "adversarial_verify",
    "generate_and_filter",
    "tournament",
    "loop_until_done",
    "retry_failed",
    "commit_range_scan",
    "branch_matrix_scan",
    "cache_lookup",
    "cache_store",
    "cache_invalidate",
    "worktree_prepare",
    "synthesize",
    "closeout",
}
SUPPORTED_PATTERNS = {
    "fan-out-and-synthesize",
    "adversarial-verification",
    "generate-and-filter",
    "tournament",
    "loop-until-done-skeleton",
    "commit-range-scan",
    "branch-matrix-scan",
    "diagnose-fix-verify-skeleton",
}
SUPPORTED_LOOP_MODES = {"host-mediated", "managed-auto-readonly", "managed-auto-within-contract"}
SUPPORTED_WAIT_MODES = {"none", "fixed_interval", "adaptive", "event_or_poll"}
LOOP_EVENT_TYPES = {"ci_passed", "ci_failed", "review_comment", "deployment_status", "manual_signal", "timeout"}
LOOP_EVENT_TYPES_REQUIRING_ARTIFACT_LINKS = {"ci_passed", "ci_failed", "deployment_status", "review_comment"}
LOOP_EVENT_TRANSIENT_FIELDS = {"raw_evidence_policy", "workflow_done", "event_path", "ingested_at"}
LOOP_RESULT_STATUSES = {"done", "partial", "blocked", "failed", "stop_condition_met", "unverified"}
SKELETON_PATTERNS = {"loop-until-done-skeleton", "diagnose-fix-verify-skeleton"}
SCAN_PATTERNS = {"commit-range-scan", "branch-matrix-scan"}
REQUIRED_FOUNDATION_COMPONENTS = {"runtime-core", "spawn-driver", "agent-result-cache", "runner-primitives"}
KNOWN_FOUNDATION_COMPONENTS = REQUIRED_FOUNDATION_COMPONENTS | {"worktree-adapter"}
HABIT_PROFILE_BASELINES = {"lite": 0, "full": 0, "ultra": 0}  # fixed profile targets retired
FINDING_SEVERITIES = {"info", "low", "medium", "high", "critical"}
FINDING_CONFIDENCES = {"low", "medium", "high"}
FINDING_CLAIM_TYPES = {"bug", "risk", "behavior", "coverage_gap", "design", "security", "unknown"}
FINDING_STATUSES = {
    "proposed",
    "confirmed",
    "false_positive",
    "insufficient_evidence",
    "conflict",
    "blocked",
    "out_of_scope",
    "unverified",
}
VERIFIER_STATUSES = {"confirmed", "false_positive", "insufficient_evidence", "conflict", "blocked", "out_of_scope"}
CONFLICT_STATUSES = {"false_positive", "insufficient_evidence", "conflict", "blocked", "out_of_scope"}
WORKER_RESULT_REQUIRED_FIELDS = [
    "run_id",
    "spawn_request_id",
    "assignment_id",
    "runtime_agent_id or spawn_call_id",
    "work_unit_id",
    "result_reference",
    "scope",
    "role",
    "status",
    "one_line_result",
    "findings",
    "evidence_links or at least one finding evidence_links/source_refs when status=done",
]
WORKER_FINDING_REQUIRED_FIELDS = [
    "finding_id",
    "title",
    "summary",
    "scope",
    "severity",
    "confidence",
    "claim_type",
    "evidence_links",
    "source_refs",
    "affected_paths",
    "requires_verifier",
    "dedupe_key",
    "status",
]
VERIFIER_RESULT_REQUIRED_FIELDS = [
    "verifier_id",
    "runtime_agent_id or spawn_call_id",
    "target_work_unit_id",
    "target_finding_id unless target_scope=work_unit_summary",
    "status",
    "challenge_summary",
    "evidence_review",
    "required_followup",
]
VERIFIER_CHALLENGES = [
    "false positive",
    "path boundary violation",
    "evidence gap",
    "missing negative test",
    "security risk",
    "violation of Slice Contract",
    "over-budget change",
    "conflict with other worker result",
]


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_name(f"{path.name}.tmp-{os.getpid()}-{time.time_ns()}")
    try:
        with temp_path.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, path)
    finally:
        try:
            temp_path.unlink()
        except FileNotFoundError:
            pass


WORKFLOW_STATE_LOCK_TIMEOUT_SECONDS = 30.0


def _validate_workflow_state_lock_descriptor(lock_path: Path, fd: int) -> None:
    """Reject symlink/reparse, non-regular, foreign, or multiply-linked locks."""

    path_lstat = lock_path.lstat()
    descriptor_stat = os.fstat(fd)
    if stat.S_ISLNK(path_lstat.st_mode) or not stat.S_ISREG(descriptor_stat.st_mode):
        raise ValueError(f"workflow state lock is indirect or non-regular: {lock_path}")
    path_stat = lock_path.stat()
    if (path_stat.st_dev, path_stat.st_ino) != (descriptor_stat.st_dev, descriptor_stat.st_ino):
        raise ValueError(f"workflow state lock path changed during open: {lock_path}")
    if descriptor_stat.st_nlink != 1:
        raise ValueError(f"workflow state lock must have exactly one link: {lock_path}")
    if os.name != "nt":
        if descriptor_stat.st_uid != os.geteuid():
            raise ValueError(f"workflow state lock owner mismatch: {lock_path}")
        if stat.S_IMODE(descriptor_stat.st_mode) & 0o022:
            raise ValueError(f"workflow state lock is writable by others: {lock_path}")


def _open_workflow_state_lock(lock_path: Path) -> int:
    flags = os.O_RDWR | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(str(lock_path), flags | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        fd = os.open(str(lock_path), flags)
    try:
        _validate_workflow_state_lock_descriptor(lock_path, fd)
        return fd
    except BaseException:
        os.close(fd)
        raise


@contextmanager
def workflow_state_update_lock(state_path: Path):
    lock_path = state_path.with_name(f"{state_path.name}.update.lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fd = _open_workflow_state_lock(lock_path)
    deadline = time.monotonic() + WORKFLOW_STATE_LOCK_TIMEOUT_SECONDS
    owner_token = f"{os.getpid()}-{time.time_ns()}"
    acquired = False
    try:
        _validate_workflow_state_lock_descriptor(lock_path, fd)
        if os.fstat(fd).st_size == 0:
            os.write(fd, b"\0")
            os.fsync(fd)
        while not acquired:
            try:
                os.lseek(fd, 0, os.SEEK_SET)
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                acquired = True
            except OSError as exc:
                if exc.errno not in {errno.EACCES, errno.EAGAIN, errno.EDEADLK}:
                    raise
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"workflow state lock timeout: {lock_path}") from exc
                time.sleep(0.01)
        _validate_workflow_state_lock_descriptor(lock_path, fd)
        payload = {"pid": os.getpid(), "acquired_at": time.time(), "owner_token": owner_token}
        encoded = json.dumps(payload, sort_keys=True).encode("utf-8")
        os.lseek(fd, 0, os.SEEK_SET)
        os.write(fd, encoded)
        os.ftruncate(fd, len(encoded))
        os.fsync(fd)
        yield
    finally:
        if acquired:
            try:
                os.lseek(fd, 0, os.SEEK_SET)
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(fd, fcntl.LOCK_UN)
            finally:
                os.close(fd)
        else:
            os.close(fd)


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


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


def normalize_text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip().lower())


def non_negative_int(value: Any, field_name: str) -> tuple[int, str]:
    error_code = f"invalid_{field_name}"
    if value in (None, ""):
        return 0, ""
    if isinstance(value, bool):
        return 0, error_code
    try:
        if isinstance(value, str):
            text = value.strip()
            if not re.fullmatch(r"\d+", text):
                return 0, error_code
            number = int(text)
        elif isinstance(value, float):
            if not value.is_integer():
                return 0, error_code
            number = int(value)
        else:
            number = int(value)
    except (TypeError, ValueError):
        return 0, error_code
    if number < 0:
        return 0, error_code
    return number, ""


def state_delta_has_evidence_pointer(result: dict[str, Any]) -> bool:
    pointer_fields = {"artifact", "evidence_link", "evidence_links", "source_ref", "source_refs", "sha256"}
    for item in as_list(result.get("state_delta")):
        if not isinstance(item, dict):
            continue
        for field in pointer_fields:
            if field not in item:
                continue
            value = item.get(field)
            if isinstance(value, list) and any(str(entry).strip() for entry in value):
                return True
            if isinstance(value, str) and value.strip():
                return True
            if value not in (None, "", [], {}):
                return True
    return False


def comparable_loop_event(event: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in event.items() if key not in LOOP_EVENT_TRANSIENT_FIELDS}


def equivalent_loop_events(left: dict[str, Any], right: dict[str, Any]) -> bool:
    return comparable_loop_event(left) == comparable_loop_event(right)

def safe_filename(value: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "-", value).strip("-")
    return safe or "item"


def short_hash(payload: Any, length: int = 16) -> str:
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:length]


def md_cell(value: Any) -> str:
    text = str(value or "").replace("\n", " ").replace("|", "\\|").strip()
    return text or "-"


CLI_EXIT_STRICT = False
CLI_EXIT_PIPELINE = False


def emit(payload: dict[str, Any], fmt: str) -> int:
    if fmt == "json":
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2))
    else:
        print(payload.get("status", "UNKNOWN"))
    ok = {
        "OK",
        "planned",
        "worker_wave_ready",
        "worker_results_collected",
        "worker_results_partial",
        "verifier_wave_ready",
        "verifier_results_collected",
        "verifier_results_partial",
        "synthesized",
        "closed_done",
        "closed_partial",
        "closed_blocked",
        "closed_unverified",
        "closed_out_of_scope",
        "host_delegation_required",
        "host_delegation_packet_ready",
        "result_intake_manifest_ready",
        "workflow_status",
        "assignment_event_recorded",
        "next_action_ready",
        "planning_required",
        "finding_index_built",
        "evidence_ledger_built",
        "conflict_matrix_built",
        "finding_gate_evaluated",
        "ref_matrix_ready",
        "ref_worktree_plan_ready",
        "ref_cache_manifest_ready",
        "ref_history_synthesized",
        "skipped-worktree-git-unavailable",
        "loop_initialized",
        "loop_iteration_planned",
        "loop_delegation_packet_ready",
        "loop_result_ingested",
        "loop_iteration_evaluated",
        "loop_status",
        "loop_wait_planned",
        "loop_wait_not_required",
        "loop_wait_blocked",
        "loop_event_ingested",
        "loop_event_duplicate",
        "loop_synthesized",
        "loop_max_iterations_reached",
        "artifact_index_built",
        "workflow_audited",
        "resume_packet_ready",
        "workflow_repair_planned",
        "workflow_repaired",
        "checkpoint_summary_ready",
        "auto_run_ready",
        "auto_agent_driver_required",
        "host_capability_required",
        "workflowd_started",
        "already-running",
        "background_runtime_unsupported",
        "workflowd_status",
        "workflowd_stopped",
        "not-running",
        "workflowd_tick_complete",
        "workflowd_run_once_complete",
    }
    strict_blocking = {
        "closed_blocked",
        "closed_unverified",
        "closed_out_of_scope",
        "host_capability_required",
        "auto_agent_driver_required",
        "background_runtime_unsupported",
        "loop_wait_blocked",
    }
    status = str(payload.get("status") or "")
    if CLI_EXIT_STRICT:
        if status in strict_blocking or status == "FAIL":
            return 1
        return 0 if status in ok else 1
    if CLI_EXIT_PIPELINE:
        return 0 if status in ok else 1
    return 0 if status in ok else 1


def fail(code: str, message: str, fmt: str, recoverability: str = "fix-input") -> int:
    return emit({"status": "FAIL", "error_code": code, "message": message, "recoverability": recoverability}, fmt)


def is_executable_work_unit(unit: dict[str, Any]) -> bool:
    return bool(
        isinstance(unit, dict)
        and (unit.get("id") or unit.get("work_unit_id"))
        and unit.get("action")
        and "target" in unit
        and isinstance(unit.get("params"), dict)
    )

def validate_habit_profile_contract(contract: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    profile_fields = (
        "requested_habit_profile",
        "resolved_habit_profile",
        "habit_profile_binding_status",
    )
    has_profile_envelope = any(field in contract for field in profile_fields)
    legacy_ultra_contract = (
        not has_profile_envelope
        and contract.get("habit_profile") == "ultra"
        and contract.get("requested_skill") == "wuyong-habit-ultra"
    )
    if legacy_ultra_contract:
        return errors

    required = (
        *profile_fields,
        "habit_profile_authority",
        "legacy_profile_projection_source",
        "legacy_profile_projection_authority",
        "legacy_alias_used",
    )
    for field in required:
        if field not in contract:
            errors.append(f"missing {field}")

    requested = str(contract.get("requested_habit_profile") or "")
    resolved = str(contract.get("resolved_habit_profile") or "")
    binding = str(contract.get("habit_profile_binding_status") or "")
    if requested not in {*HABIT_PROFILE_BASELINES, "auto"}:
        errors.append("requested_habit_profile must be auto, lite, full, or ultra")
    if resolved not in {*HABIT_PROFILE_BASELINES, "not-required"}:
        errors.append("resolved_habit_profile has unsupported value")

    projected_profile = requested
    projection_source = "requested_habit_profile"
    baseline = HABIT_PROFILE_BASELINES.get(requested)
    if binding == "pending":
        if resolved != "not-required":
            errors.append("pending habit profile binding cannot claim a resolved profile")
        if requested == "auto":
            errors.append("auto habit profile must resolve before a runnable contract is valid")
    elif binding == "resolved":
        if resolved not in HABIT_PROFILE_BASELINES:
            errors.append("resolved habit profile binding requires a concrete profile")
        else:
            projected_profile = resolved
            projection_source = "resolved_habit_profile"
            baseline = HABIT_PROFILE_BASELINES[resolved]
            if requested != "auto" and resolved != requested:
                errors.append("explicit resolved habit profile must match requested_habit_profile")
    else:
        errors.append("new workflow contract habit_profile_binding_status must be pending or resolved")

    if projected_profile in HABIT_PROFILE_BASELINES and baseline is not None:
        expected_requested_skill = "wuyong-habit-ultra" if requested == "ultra" else "wuyong-habit"
        if contract.get("habit_profile") != projected_profile:
            errors.append("habit_profile legacy projection must match the effective concrete profile")
        if contract.get("requested_skill") != expected_requested_skill:
            errors.append("requested_skill legacy projection must use canonical wuyong-habit except for Ultra compatibility")
    if contract.get("habit_profile_authority") != "wuyong-habit":
        errors.append("habit_profile_authority must be wuyong-habit")
    if contract.get("legacy_profile_projection_source") != projection_source:
        errors.append(f"legacy_profile_projection_source must be {projection_source}")
    if contract.get("legacy_profile_projection_authority") != "none":
        errors.append("legacy_profile_projection_authority must be none")
    if contract.get("legacy_alias_used") is not False:
        errors.append("legacy_alias_used must be false unless an actual compatibility alias source is recorded")
    return errors



def validate_contract_data(contract: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    required = [
        "workflow_id",
        "slice_id",
        "primary_goal",
        "primary_output",
        "allowed_reads",
        "allowed_writes",
        "allowed_files",
        "no_touch",
        "foundation_skill",
        "canonical_habit_skill",
        "habit_profile",
        "requested_skill",
        "active_slice_limit",
        "work_units",
    ]
    for key in required:
        if key not in contract:
            errors.append(f"missing {key}")
    if not (contract.get("verification_command") or contract.get("done_when") or contract.get("stop_when")):
        errors.append("verification_command or done_when/stop_when required")
    expected = {
        "foundation_skill": "wuyong-runtime-foundation",
        "canonical_habit_skill": "wuyong-habit",
        "active_slice_limit": 1,
    }
    for key, value in expected.items():
        if contract.get(key) != value:
            errors.append(f"{key} must be {value}")
    errors.extend(validate_habit_profile_contract(contract))
    if contract.get("runtime_mode") not in {None, "dynamic_workflow"}:
        errors.append("runtime_mode must be dynamic_workflow")
    workflow_execution_mode = contract.get("workflow_execution_mode", "manual")
    if workflow_execution_mode not in {
        "manual",
        "managed-auto-readonly",
        "managed-auto-within-contract",
        "managed-auto-gated",
    }:
        errors.append("workflow_execution_mode has unsupported value")
    if contract.get("auto_commit_policy", "forbidden") != "forbidden":
        errors.append("auto_commit_policy must be forbidden")
    if contract.get("auto_push_policy", "forbidden") != "forbidden":
        errors.append("auto_push_policy must be forbidden")
    if workflow_execution_mode.startswith("managed-auto") and not contract.get("workflow_auto_authorization_source"):
        errors.append("managed auto workflow requires workflow_auto_authorization_source")
    pattern = contract.get("pattern") or contract.get("workflow_pattern")
    if pattern is not None and pattern not in SUPPORTED_PATTERNS:
        errors.append(f"unsupported workflow pattern: {pattern}")
    components = contract.get("foundation_components")
    if not isinstance(components, list):
        errors.append("foundation_components must be a list")
    else:
        component_set = {str(item) for item in components}
        missing = sorted(REQUIRED_FOUNDATION_COMPONENTS - component_set)
        if missing:
            errors.append(f"foundation_components missing required components: {', '.join(missing)}")
        unknown = sorted(component_set - KNOWN_FOUNDATION_COMPONENTS)
        if unknown:
            errors.append(f"foundation_components include unsupported components: {', '.join(unknown)}")
        if "worktree-adapter" in component_set and pattern and pattern not in SCAN_PATTERNS:
            errors.append("worktree-adapter is allowed only for commit/branch scan patterns")
    if contract.get("cross_slice_parallel") is True:
        errors.append("cross_slice_parallel=true is forbidden")
    if contract.get("external_agent_driver_enabled") is True:
        errors.append("external_agent_driver_enabled=true is forbidden")
    hooks = contract.get("after_decompose_hooks", [])
    if hooks is not None:
        if not isinstance(hooks, list):
            errors.append("after_decompose_hooks must be a list")
        else:
            unknown_hooks = sorted({str(item) for item in hooks} - {"runtime_execution_skill"})
            if unknown_hooks:
                errors.append(f"after_decompose_hooks include unsupported hooks: {', '.join(unknown_hooks)}")
    runtime_execution = contract.get("runtime_execution_layer")
    if runtime_execution is not None:
        if not isinstance(runtime_execution, dict):
            errors.append("runtime_execution_layer must be object")
        else:
            if runtime_execution.get("skill") != "wuyong-runtime-execution":
                errors.append("runtime_execution_layer.skill must be wuyong-runtime-execution")
            if runtime_execution.get("hook") != "after_decompose":
                errors.append("runtime_execution_layer.hook must be after_decompose")
            if runtime_execution.get("bridge_call") != "aiskill.runtime_bridge.execute(work_unit)":
                errors.append("runtime_execution_layer.bridge_call must be aiskill.runtime_bridge.execute(work_unit)")
            if runtime_execution.get("execution_claim", "not_executed") != "not_executed":
                errors.append("runtime_execution_layer.execution_claim must start as not_executed")
            if runtime_execution.get("verified_completion") is not False:
                errors.append("runtime_execution_layer.verified_completion must be false before Verification Gate")
            if runtime_execution.get("raw_evidence_policy") != "artifact-root-only":
                errors.append("runtime_execution_layer.raw_evidence_policy must be artifact-root-only")
            required_fields = {str(item) for item in as_list(runtime_execution.get("result_required_fields"))}
            missing_fields = sorted({"success", "state_change", "observation", "evidence"} - required_fields)
            if missing_fields:
                errors.append(f"runtime_execution_layer.result_required_fields missing: {', '.join(missing_fields)}")
            executable_units = contract.get("executable_work_units", [])
            executable_count = len([unit for unit in executable_units if isinstance(unit, dict) and is_executable_work_unit(unit)]) if isinstance(executable_units, list) else 0
            if "executable_work_unit_count" in runtime_execution:
                try:
                    layer_count = int(runtime_execution.get("executable_work_unit_count") or 0)
                except (TypeError, ValueError):
                    layer_count = -1
                if layer_count != executable_count:
                    errors.append("runtime_execution_layer.executable_work_unit_count must match executable_work_units")
    loop_policy = contract.get("loop_policy")
    if loop_policy is not None:
        if not isinstance(loop_policy, dict):
            errors.append("loop_policy must be object")
        else:
            if loop_policy.get("enabled") is not True:
                errors.append("loop_policy.enabled must be true when present")
            if str(loop_policy.get("loop_mode") or "host-mediated") not in SUPPORTED_LOOP_MODES:
                errors.append("loop_policy.loop_mode must be supported bounded mode")
            if loop_policy.get("automatic_execution") is not False:
                errors.append("loop_policy.automatic_execution must be false")
            if loop_policy.get("host_mediated_only") is not True:
                errors.append("loop_policy.host_mediated_only must be true")
            if loop_policy.get("verification_gate_required_for_done") is not True:
                errors.append("loop_policy.verification_gate_required_for_done must be true")
            delegation_policy = loop_policy.get("delegation_policy") if isinstance(loop_policy.get("delegation_policy"), dict) else {}
            if delegation_policy.get("worker_commit_allowed") not in (None, False):
                errors.append("loop_policy.delegation_policy.worker_commit_allowed must be false")
            if delegation_policy.get("worker_push_allowed") not in (None, False):
                errors.append("loop_policy.delegation_policy.worker_push_allowed must be false")
            if delegation_policy.get("auto_runtime_execution_allowed") not in (None, False):
                errors.append("loop_policy.delegation_policy.auto_runtime_execution_allowed must be false")
            authority_policy = loop_policy.get("authority_policy") if isinstance(loop_policy.get("authority_policy"), dict) else {}
            if authority_policy.get("auto_commit_policy") not in (None, "forbidden"):
                errors.append("loop_policy.authority_policy.auto_commit_policy must be forbidden")
            if authority_policy.get("auto_push_policy") not in (None, "forbidden"):
                errors.append("loop_policy.authority_policy.auto_push_policy must be forbidden")
            if int(loop_policy.get("max_iterations") or 0) < 1:
                errors.append("loop_policy.max_iterations must be >= 1")
    plan = resolve_pattern_plan(contract)
    if plan["pattern"] and plan["pattern"] not in SUPPORTED_PATTERNS:
        errors.append(f"unsupported workflow pattern: {plan['pattern']}")
    for primitive in plan["primitive_sequence"]:
        if primitive not in SUPPORTED_PRIMITIVES:
            errors.append(f"unsupported workflow primitive: {primitive}")
    work_units = contract.get("work_units")
    if not isinstance(work_units, list) or not work_units:
        errors.append("work_units must be a non-empty list")
    else:
        required_unit = [
            "work_unit_id",
            "role",
            "scope",
            "allowed_paths",
            "no_touch",
            "risk_level",
            "expected_output",
            "verification_hint",
            "fresh_context_policy",
        ]
        for index, unit in enumerate(work_units):
            if not isinstance(unit, dict):
                errors.append(f"work_units[{index}] must be object")
                continue
            for key in required_unit:
                if key not in unit:
                    errors.append(f"work_units[{index}] missing {key}")
    planner_work_units = contract.get("planner_work_units")
    if planner_work_units is not None and not isinstance(planner_work_units, list):
        errors.append("planner_work_units must be a list when present")
    executable_work_units = contract.get("executable_work_units", [])
    if executable_work_units is None:
        executable_work_units = []
    if not isinstance(executable_work_units, list):
        errors.append("executable_work_units must be a list when present")
    else:
        for index, unit in enumerate(executable_work_units):
            if not isinstance(unit, dict):
                errors.append(f"executable_work_units[{index}] must be object")
                continue
            for key in ("action", "target", "params"):
                if key not in unit:
                    errors.append(f"executable_work_units[{index}] missing {key}")
            if not (unit.get("id") or unit.get("work_unit_id")):
                errors.append(f"executable_work_units[{index}] missing id or work_unit_id")
            if "params" in unit and not isinstance(unit.get("params"), dict):
                errors.append(f"executable_work_units[{index}].params must be object")
    return errors


def validate_contract(path: Path) -> dict[str, Any]:
    contract = load_json(path)
    errors = validate_contract_data(contract)
    plan = resolve_pattern_plan(contract)
    return {
        "status": "OK" if not errors else "FAIL",
        "workflow_id": contract.get("workflow_id", ""),
        "pattern": plan["pattern"],
        "workflow_pattern_status": plan["workflow_pattern_status"],
        "skeleton_only": plan["skeleton_only"],
        "automatic_loop_execution": plan["automatic_loop_execution"],
        "foundation_components": contract.get("foundation_components", []),
        "primitive_sequence": plan["primitive_sequence"],
        "validation_errors": errors,
        "recoverability": "ready" if not errors else "fix-contract",
    }


def resolve_pattern_plan(contract: dict[str, Any]) -> dict[str, Any]:
    plan = contract.get("pattern_plan")
    pattern = contract.get("pattern") or contract.get("workflow_pattern")
    if isinstance(plan, dict):
        pattern = pattern or plan.get("pattern") or plan.get("pattern_id")
        sequence = plan.get("primitive_sequence")
        if not isinstance(sequence, list) or not sequence:
            sequence = list(DEFAULT_PRIMITIVES)
        skeleton = bool(plan.get("skeleton_only")) or pattern in SKELETON_PATTERNS
        status = str(plan.get("workflow_pattern_status") or plan.get("pattern_plan_status") or ("skeleton_planned" if skeleton else "planned"))
        automatic_loop = plan.get("automatic_loop_execution")
    else:
        sequence = list(DEFAULT_PRIMITIVES)
        skeleton = pattern in SKELETON_PATTERNS
        status = "skeleton_planned" if skeleton else ("planned" if pattern else "legacy-v0.3-default")
        automatic_loop = False if skeleton else None
    return {
        "pattern": pattern or "",
        "workflow_pattern_status": status,
        "skeleton_only": skeleton,
        "automatic_loop_execution": False if skeleton else automatic_loop,
        "primitive_sequence": [str(item) for item in sequence],
    }


def foundation_ctl(implementation_root: Path) -> Path:
    return implementation_root / "codex_context" / "wuyong-runtime-foundation" / "foundationctl.py"


def run_foundation(ctl: Path, runtime_root: Path, args: list[str]) -> dict[str, Any]:
    cmd = [sys.executable, str(ctl), "--runtime-root", str(runtime_root), *args, "--format", "json"]
    result = subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    if result.returncode != 0:
        try:
            payload = json.loads(result.stdout)
        except json.JSONDecodeError:
            payload = {"status": "FAIL", "error_code": "foundation_cli_failed", "message": result.stderr.strip() or result.stdout.strip(), "recoverability": "inspect-foundation"}
        payload.setdefault("foundation_returncode", result.returncode)
        return payload
    return json.loads(result.stdout)


def cache_key_material(workflow_id: str, unit: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    material = {
        "workflow_id": workflow_id,
        "work_unit_id": unit.get("work_unit_id"),
        "scope": result.get("scope") or unit.get("scope"),
        "allowed_paths": unit.get("allowed_paths", []),
        "no_touch": unit.get("no_touch", []),
        "verification_hint": unit.get("verification_hint", ""),
        "role": unit.get("role", ""),
        "status": result.get("status", "unverified"),
    }
    digest = hashlib.sha256(json.dumps(material, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
    material["cache_key"] = f"workflow:{workflow_id}:{unit.get('work_unit_id')}:{digest[:16]}"
    return material


def workflow_paths(runtime_root: Path, run_id: str, workflow_id: str) -> Path:
    return runtime_root / "runs" / run_id / "workflows" / workflow_id


def make_slice_contract(contract: dict[str, Any], path: Path) -> None:
    payload = {
        "run_id": contract.get("source_run_id") or "",
        "slice_id": contract.get("slice_id"),
        "primary_goal": contract.get("primary_goal"),
        "primary_output": contract.get("primary_output"),
        "allowed_reads": contract.get("allowed_reads", []),
        "allowed_writes": contract.get("allowed_writes", []),
        "allowed_files": contract.get("allowed_files", []),
        "no_touch": contract.get("no_touch", []),
        "verification_command": contract.get("verification_command", ""),
        "done_when": contract.get("done_when", ""),
        "stop_when": contract.get("stop_when", ""),
    }
    write_json(path, payload)


def plan_workflow(contract_path: Path, implementation_root: Path, runtime_root: Path) -> dict[str, Any]:
    validation = validate_contract(contract_path)
    if validation["status"] != "OK":
        return validation
    ctl = foundation_ctl(implementation_root)
    if not ctl.exists():
        return {
            "status": "planning_required",
            "error_code": "foundation_code_root_missing",
            "message": str(ctl),
            "recoverability": "init-project-runtime-foundation",
        }
    contract = load_json(contract_path)
    pattern_plan = resolve_pattern_plan(contract)
    planning_root = runtime_root / "planning" / contract["workflow_id"]
    slice_path = planning_root / "slice-contract.json"
    make_slice_contract(contract, slice_path)
    init = run_foundation(ctl, runtime_root, ["runtime", "init-run", "--slice-contract", str(slice_path)])
    if init.get("status") != "OK":
        return init
    run_id = init["run_id"]
    workflow_root = workflow_paths(runtime_root, run_id, contract["workflow_id"])
    primitive_contracts = workflow_root / "primitive-contracts"
    primitive_plans = workflow_root / "primitive-plans"
    workflow_root.mkdir(parents=True, exist_ok=True)
    write_json(workflow_root / "contract.json", contract)
    planner_units = contract.get("planner_work_units") if isinstance(contract.get("planner_work_units"), list) else contract["work_units"]
    executable_units = contract.get("executable_work_units") if isinstance(contract.get("executable_work_units"), list) else []
    work_units_path = workflow_root / "work_units.json"
    write_json(work_units_path, {"work_units": contract["work_units"]})
    planner_work_units_path = workflow_root / "planner_work_units.json"
    write_json(planner_work_units_path, {"planner_work_units": planner_units})
    executable_work_units_path = workflow_root / "executable_work_units.json"
    write_json(executable_work_units_path, {"executable_work_units": executable_units})
    pattern_plan_path = workflow_root / "pattern-plan.json"
    write_json(pattern_plan_path, pattern_plan)
    primitive_plan_paths: list[str] = []
    primitive_contract_paths: list[str] = []
    primitive_sequence = pattern_plan["primitive_sequence"]
    for index, name in enumerate(primitive_sequence):
        primitive_contract = {
            "name": name,
            "workflow_id": contract["workflow_id"],
            "run_id": run_id,
            "inputs": {
                "work_units": str(work_units_path),
                "planner_work_units": str(planner_work_units_path),
                "executable_work_units": str(executable_work_units_path),
            },
            "policy_decision": "needs_user_decision",
            "pattern": pattern_plan["pattern"],
            "workflow_pattern": pattern_plan["pattern"],
            "workflow_pattern_status": pattern_plan["workflow_pattern_status"],
            "skeleton_only": pattern_plan["skeleton_only"],
            "automatic_loop_execution": pattern_plan["automatic_loop_execution"],
            "pattern_step_index": index,
            "pattern_step_count": len(primitive_sequence),
            "pattern_primitive_sequence": primitive_sequence,
            "foundation_components": contract.get("foundation_components", []),
            "after_decompose_hooks": contract.get("after_decompose_hooks", []),
            "runtime_execution_layer": contract.get("runtime_execution_layer", {}),
            "compiler": contract.get("compiler", {}),
        }
        primitive_contract_path = primitive_contracts / f"{name}.json"
        primitive_plan_path = primitive_plans / f"{name}.json"
        write_json(primitive_contract_path, primitive_contract)
        primitive_contract_paths.append(str(primitive_contract_path))
        valid = run_foundation(ctl, runtime_root, ["primitive", "validate", "--contract", str(primitive_contract_path)])
        if valid.get("status") != "OK":
            return valid
        planned = run_foundation(ctl, runtime_root, ["primitive", "plan", "--contract", str(primitive_contract_path)])
        write_json(primitive_plan_path, planned)
        primitive_plan_paths.append(str(primitive_plan_path))
    state = {
        "workflow_id": contract["workflow_id"],
        "run_id": run_id,
        "slice_id": contract["slice_id"],
        "pattern": pattern_plan["pattern"],
        "workflow_pattern": pattern_plan["pattern"],
        "workflow_pattern_status": pattern_plan["workflow_pattern_status"],
        "skeleton_only": pattern_plan["skeleton_only"],
        "automatic_loop_execution": pattern_plan["automatic_loop_execution"],
        "primitive_sequence": primitive_sequence,
        "runtime_root": str(runtime_root),
        "workflow_root": str(workflow_root),
        "foundation_ctl": str(ctl),
        "contract_path": str(workflow_root / "contract.json"),
        "status": "planned",
        "workflow_execution_mode": contract.get("workflow_execution_mode", "manual"),
        "workflow_auto_authorization_source": contract.get("workflow_auto_authorization_source", ""),
        "auto_background_runtime": bool(contract.get("auto_background_runtime", False)),
        "auto_agent_execution": bool(contract.get("auto_agent_execution", False)),
        "auto_write_policy": contract.get("auto_write_policy", "blocked"),
        "auto_commit_policy": contract.get("auto_commit_policy", "forbidden"),
        "auto_push_policy": contract.get("auto_push_policy", "forbidden"),
        "auto_agent_driver_status": "",
        "after_decompose_hooks": contract.get("after_decompose_hooks", []),
        "runtime_execution_layer": contract.get("runtime_execution_layer", {}),
        "runtime_execution_results": [],
        "runtime_execution_status": str((contract.get("runtime_execution_layer") or {}).get("status") or "disabled"),
        "executable_work_units_path": str(executable_work_units_path),
        "executable_work_units": executable_units,
        "planner_work_units_path": str(planner_work_units_path),
        "planner_work_units": planner_units,
        "continuous_refill": contract.get("continuous_refill", {}),
        "work_units": contract["work_units"],
        "serialization_waves": contract.get("serialization_waves", []),
        "verifier_waves": contract.get("verifier_waves", []),
        "synthesis_strategy": contract.get("synthesis_strategy", ""),
        "finding_verification_policy": contract.get("finding_verification_policy", ""),
        "evidence_ledger_required": bool(contract.get("evidence_ledger_required", False)),
        "conflict_matrix_required": bool(contract.get("conflict_matrix_required", False)),
        "finding_dedupe_policy": contract.get("finding_dedupe_policy", {}),
        "ref_matrix_analysis": contract.get("ref_matrix_analysis", {}),
        "worker_prompts": {},
        "foundation_spawn_requests": {},
        "worker_assignments": {},
        "assignment_sequence": 0,
        "worker_results": {},
        "verifier_prompts": {},
        "verifier_results": {},
        "verifier_targets_path": "",
        "finding_index_path": "",
        "evidence_ledger_path": "",
        "conflict_matrix_path": "",
        "host_delegation_packet_path": "",
        "host_delegation_packet_md_path": "",
        "result_intake_manifest_path": "",
        "result_intake_manifest_md_path": "",
        "ref_matrix_path": "",
        "ref_matrix_md_path": "",
        "ref_matrix_analysis_status": "not_required" if not contract.get("ref_matrix_analysis") else "pending",
        "ref_worktree_plan_path": "",
        "ref_worktree_plan_md_path": "",
        "worktree_plan_status": "deferred" if contract.get("ref_matrix_analysis") else "not_required",
        "ref_cache_manifest_path": "",
        "ref_cache_manifest_md_path": "",
        "ref_history_synthesis_path": "",
        "ref_history_synthesis_md_path": "",
        "loop_policy": contract.get("loop_policy", {}),
        "loop_state_path": "",
        "loop_status": "not_required" if not contract.get("loop_policy") else "not_initialized",
        "loop_summary_path": "",
        "loop_summary_md_path": "",
        "artifact_index_path": "",
        "artifact_index_md_path": "",
        "workflow_audit_path": "",
        "workflow_audit_md_path": "",
        "resume_packet_path": "",
        "resume_packet_md_path": "",
        "checkpoint_summary_path": "",
        "checkpoint_summary_md_path": "",
        "audit_status": "",
        "resume_readiness": "",
        "finding_gate_path": "",
        "finding_gate_status": "not_ready",
        "pattern_plan_path": str(pattern_plan_path),
        "primitive_contracts": primitive_contract_paths,
        "primitive_plans": primitive_plan_paths,
        "synthesis_path": "",
        "closeout_path": "",
        "completion_decision": "unverified",
        "evidence_summary": [],
        "unresolved_conflicts": [],
        "created_at": time.time(),
        "updated_at": time.time(),
    }
    state_path = workflow_root / "workflow-state.json"
    state["workflow_state_path"] = str(state_path)
    write_json(state_path, state)
    return {
        "status": "planned",
        "run_id": run_id,
        "workflow_id": contract["workflow_id"],
        "pattern": pattern_plan["pattern"],
        "workflow_pattern_status": pattern_plan["workflow_pattern_status"],
        "skeleton_only": pattern_plan["skeleton_only"],
        "automatic_loop_execution": pattern_plan["automatic_loop_execution"],
        "workflow_root": str(workflow_root),
        "workflow_state": str(state_path),
        "pattern_plan_path": str(pattern_plan_path),
        "primitive_contract_paths": primitive_contract_paths,
        "primitive_plan_paths": primitive_plan_paths,
        "next_action": "emit-worker-prompts",
        "continuous_refill": contract.get("continuous_refill", {}),
        "after_decompose_hooks": contract.get("after_decompose_hooks", []),
        "runtime_execution_layer": contract.get("runtime_execution_layer", {}),
        "executable_work_unit_count": len(executable_units),
        "executable_work_units_path": str(executable_work_units_path),
    }


def load_state(path: Path) -> dict[str, Any]:
    return load_json(path)


def save_state(path: Path, state: dict[str, Any]) -> None:
    state["updated_at"] = time.time()
    write_json(path, state)


def emit_worker_prompts(state_path: Path) -> dict[str, Any]:
    state = load_state(state_path)
    root = Path(state["workflow_root"])
    prompt_dir = root / "worker_prompts"
    prompt_dir.mkdir(parents=True, exist_ok=True)
    prompt_paths: list[str] = []
    for unit in state["work_units"]:
        path = prompt_dir / f"{unit['work_unit_id']}.md"
        text = f"""# Worker Prompt

workflow_id: {state['workflow_id']}
run_id: {state['run_id']}
slice_id: {state['slice_id']}
pattern: {state.get('pattern', '')}
workflow_pattern_status: {state.get('workflow_pattern_status', '')}
skeleton_only: {state.get('skeleton_only', False)}
work_unit_id: {unit['work_unit_id']}
role: {unit['role']}
scope: {unit['scope']}
ref_id: {unit.get('ref_id', '')}
source_ref: {unit.get('source_ref', '')}
ref_label: {unit.get('ref_label', '')}
commit_sha: {unit.get('commit_sha', '')}
parent_ref: {unit.get('parent_ref', '')}
path_filters: {json.dumps(unit.get('path_filters', []), ensure_ascii=False)}

## Allowed Paths
{json.dumps(unit.get('allowed_paths', []), ensure_ascii=False)}

## No Touch
{json.dumps(unit.get('no_touch', []), ensure_ascii=False)}

## Expected Output
{unit.get('expected_output', '')}

## Verification Hint
{unit.get('verification_hint', '')}

## Required Finding Schema
Each finding must include finding_id, title, summary, scope, severity, confidence, claim_type, evidence_links, source_refs, affected_paths, requires_verifier, dedupe_key and status. Use status=proposed for new claims. High or critical findings must include evidence_links or source_refs. If dedupe_key is empty, the orchestrator will generate one with the contract finding_dedupe_policy; the default is cross-work-unit and does not include work_unit_id.

Use fresh-minimal context only. The host will add a Foundation assignment-bound section before dispatch. Return worker-result JSON with that exact run_id, spawn_request_id, assignment_id, work_unit_id and result_reference, plus exactly one of runtime_agent_id or spawn_call_id, scope, role, status, one_line_result, findings and evidence_links. assignment_id is delegation uniqueness only and never replaces real agent identity. Role-only checklists are not evidence. Do not commit, push, dump raw context, or write raw evidence outside ARTIFACT_ROOT.
"""
        path.write_text(text, encoding="utf-8")
        state["worker_prompts"][unit["work_unit_id"]] = str(path)
        prompt_paths.append(str(path))
    preparation_error = ensure_foundation_spawn_requests(state)
    if preparation_error:
        return preparation_error
    spawn_plan_path = root / "spawn-plan.json"
    state["status"] = "worker_wave_ready"
    save_state(state_path, state)
    return {
        "status": "worker_wave_ready",
        "prompt_packet_count": len(prompt_paths),
        "prompt_paths": prompt_paths,
        "spawn_plan_path": str(spawn_plan_path),
        "next_action": "host_delegate_workers",
    }


def path_matches(path: str, boundary: str) -> bool:
    normalized = path.strip().lstrip("./")
    bound = boundary.strip().lstrip("./")
    if not normalized:
        return False
    if bound in {"", "."}:
        return True
    bound = bound.rstrip("/")
    return normalized == bound or normalized.startswith(bound + "/")


def allowed_scope(scope: str, unit: dict[str, Any], contract: dict[str, Any]) -> bool:
    allowed = unique_strings(
        string_list(unit.get("allowed_paths"))
        + string_list(contract.get("allowed_reads"))
        + string_list(contract.get("allowed_files"))
    )
    return any(path_matches(scope, item) for item in allowed)


def allowed_result_scope(scope: str, unit: dict[str, Any], contract: dict[str, Any]) -> bool:
    if allowed_scope(scope, unit, contract):
        return True
    if unit.get("role") != "readonly-ref-analyzer":
        return False
    ref_scopes = {
        str(unit.get("scope") or ""),
        str(unit.get("source_ref") or ""),
        str(unit.get("ref_label") or ""),
        str(unit.get("ref_id") or ""),
    }
    return scope in {item for item in ref_scopes if item}


def no_touch_violation(path: str, unit: dict[str, Any], contract: dict[str, Any]) -> bool:
    boundaries = unique_strings(string_list(unit.get("no_touch")) + string_list(contract.get("no_touch")))
    return any(path_matches(path, item) for item in boundaries)


def finding_has_evidence(finding: dict[str, Any]) -> bool:
    return bool(string_list(finding.get("evidence_links")) or string_list(finding.get("source_refs")))


def worker_result_has_evidence(result: dict[str, Any]) -> bool:
    if string_list(result.get("evidence_links")) or string_list(result.get("source_refs")):
        return True
    return any(finding_has_evidence(finding) for finding in as_list(result.get("findings")) if isinstance(finding, dict))


def finding_dedupe_key(finding: dict[str, Any], dedupe_policy: dict[str, Any] | None = None) -> str:
    policy = dedupe_policy or {}
    material = {
        "title": normalize_text(finding.get("title")),
        "summary": normalize_text(finding.get("summary")),
        "claim_type": normalize_text(finding.get("claim_type") or "unknown"),
        "scope": normalize_text(finding.get("scope")),
        "affected_paths": sorted(string_list(finding.get("affected_paths"))),
        "evidence_links": sorted(string_list(finding.get("evidence_links"))),
        "source_refs": sorted(string_list(finding.get("source_refs"))),
    }
    if bool(policy.get("include_work_unit_id", False)):
        material["work_unit_id"] = str(finding.get("work_unit_id") or "")
    return "dedupe-" + short_hash(material, 20)


def normalize_finding(worker_result: dict[str, Any], unit: dict[str, Any], contract: dict[str, Any]) -> dict[str, Any]:
    raw = dict(worker_result.get("_current_finding", {}))
    warnings: list[str] = []
    errors: list[str] = []
    generated = False
    title = str(raw.get("title") or raw.get("summary") or raw.get("finding_id") or "Untitled finding")
    summary = str(raw.get("summary") or title)
    finding_id = str(raw.get("finding_id") or "").strip()
    if not finding_id:
        generated = True
        finding_id = "generated-finding-" + short_hash(
            {
                "work_unit_id": worker_result.get("work_unit_id"),
                "title": title,
                "summary": summary,
                "scope": raw.get("scope") or worker_result.get("scope") or unit.get("scope"),
            },
            12,
        )
        warnings.append("finding_id generated by orchestrator")
    severity = str(raw.get("severity") or "info")
    if severity not in FINDING_SEVERITIES:
        warnings.append(f"invalid severity normalized to info: {severity}")
        severity = "info"
    confidence = str(raw.get("confidence") or "medium")
    if confidence not in FINDING_CONFIDENCES:
        warnings.append(f"invalid confidence normalized to medium: {confidence}")
        confidence = "medium"
    claim_type = str(raw.get("claim_type") or "unknown")
    if claim_type not in FINDING_CLAIM_TYPES:
        warnings.append(f"invalid claim_type normalized to unknown: {claim_type}")
        claim_type = "unknown"
    status = str(raw.get("status") or "proposed")
    if status not in FINDING_STATUSES:
        warnings.append(f"invalid finding status normalized to proposed: {status}")
        status = "proposed"
    scope = str(raw.get("scope") or worker_result.get("scope") or unit.get("scope") or "")
    evidence_links = unique_strings(string_list(raw.get("evidence_links")) or string_list(worker_result.get("evidence_links")))
    source_refs = unique_strings(string_list(raw.get("source_refs")))
    affected_paths = unique_strings(string_list(raw.get("affected_paths")))
    if not affected_paths and scope and allowed_scope(scope, unit, contract):
        affected_paths = [scope]
    out_of_scope_paths = [
        path
        for path in affected_paths
        if not allowed_scope(path, unit, contract) or no_touch_violation(path, unit, contract)
    ]
    evidence_status = "present" if evidence_links or source_refs else "missing"
    if (severity in {"high", "critical"} or status == "confirmed") and not (evidence_links or source_refs):
        evidence_status = "insufficient"
        warnings.append("high/critical or confirmed finding lacks evidence_links/source_refs")
    if out_of_scope_paths:
        status = "out_of_scope"
        errors.append("affected_paths outside allowed scope or inside no_touch")
    requires_verifier = bool(raw.get("requires_verifier", raw.get("verifier_required", False)))
    normalized = {
        "finding_id": finding_id,
        "id_status": "generated" if generated else "provided",
        "title": title,
        "summary": summary,
        "scope": scope,
        "severity": severity,
        "confidence": confidence,
        "claim_type": claim_type,
        "evidence_links": evidence_links,
        "source_refs": source_refs,
        "affected_paths": affected_paths,
        "out_of_scope_paths": out_of_scope_paths,
        "requires_verifier": requires_verifier,
        "verifier_required": requires_verifier,
        "dedupe_key": str(raw.get("dedupe_key") or ""),
        "status": status,
        "evidence_status": evidence_status,
        "worker_id": worker_result.get("runtime_agent_id") or worker_result.get("spawn_call_id") or "",
        "runtime_agent_id": worker_result.get("runtime_agent_id", ""),
        "spawn_call_id": worker_result.get("spawn_call_id", ""),
        "work_unit_id": unit.get("work_unit_id", ""),
        "ref_id": worker_result.get("ref_id") or unit.get("ref_id", ""),
        "source_ref": worker_result.get("ref") or worker_result.get("source_ref") or unit.get("source_ref", ""),
        "ref_label": worker_result.get("ref_label") or unit.get("ref_label", ""),
        "role": worker_result.get("role") or unit.get("role", ""),
        "worker_scope": worker_result.get("scope") or unit.get("scope", ""),
        "validation_warnings": warnings,
        "validation_errors": errors,
    }
    if not normalized["dedupe_key"]:
        normalized["dedupe_key"] = finding_dedupe_key(normalized, contract.get("finding_dedupe_policy", {}))
        normalized["dedupe_key_status"] = "generated"
    else:
        normalized["dedupe_key_status"] = "provided"
    return normalized


def normalize_worker_findings(result: dict[str, Any], unit: dict[str, Any], contract: dict[str, Any]) -> list[dict[str, Any]]:
    findings = result.get("findings", [])
    if not isinstance(findings, list):
        raise ValueError("findings must be a list")
    normalized: list[dict[str, Any]] = []
    for finding in findings:
        if not isinstance(finding, dict):
            raise ValueError("each finding must be an object")
        result["_current_finding"] = finding
        normalized.append(normalize_finding(result, unit, contract))
    result.pop("_current_finding", None)
    return normalized


def build_finding_index(state_path: Path) -> dict[str, Any]:
    state = load_state(state_path)
    root = Path(state["workflow_root"])
    contract = load_json(Path(state["contract_path"]))
    dedupe_policy = contract.get("finding_dedupe_policy") or state.get("finding_dedupe_policy") or {}
    contract["finding_dedupe_policy"] = dedupe_policy
    unit_map = {unit["work_unit_id"]: unit for unit in state["work_units"]}
    findings: dict[str, dict[str, Any]] = {}
    dedupe_groups: dict[str, list[str]] = {}
    out_of_scope: list[str] = []
    insufficient: list[str] = []
    duplicate_ids: dict[str, int] = {}
    for worker_path in state.get("worker_results", {}).values():
        result = load_json(Path(worker_path))
        unit = unit_map.get(result.get("work_unit_id"))
        if unit is None:
            continue
        normalized = normalize_worker_findings(result, unit, contract)
        for finding in normalized:
            finding_id = finding["finding_id"]
            if finding_id in findings:
                duplicate_ids[finding_id] = duplicate_ids.get(finding_id, 1) + 1
                finding_id = f"{finding_id}-duplicate-{duplicate_ids[finding['finding_id']]}"
                finding["finding_id"] = finding_id
                finding["id_status"] = "duplicate_id_renamed"
            findings[finding_id] = finding
            dedupe_groups.setdefault(finding["dedupe_key"], []).append(finding_id)
            if finding.get("status") == "out_of_scope" or finding.get("out_of_scope_paths"):
                out_of_scope.append(finding_id)
            if finding.get("evidence_status") == "insufficient" or finding.get("status") == "insufficient_evidence":
                insufficient.append(finding_id)
    payload = {
        "workflow_id": state["workflow_id"],
        "finding_dedupe_policy": dedupe_policy,
        "findings": findings,
        "dedupe_groups": dedupe_groups,
        "out_of_scope_findings": out_of_scope,
        "insufficient_evidence_findings": insufficient,
    }
    path = root / "finding_index.json"
    write_json(path, payload)
    state["finding_index_path"] = str(path)
    save_state(state_path, state)
    return {"status": "finding_index_built", "finding_index_path": str(path), "finding_count": len(findings), "dedupe_group_count": len(dedupe_groups)}


def evidence_item(source: str, work_unit_id: str, finding_id: str, value: str, risk_level: str, *, source_ref: bool = False) -> dict[str, Any]:
    return {
        "evidence_id": "ev-" + short_hash({"source": source, "work_unit_id": work_unit_id, "finding_id": finding_id, "value": value}, 16),
        "source": source,
        "work_unit_id": work_unit_id,
        "finding_id": finding_id,
        "link": "" if source_ref else value,
        "source_ref": value if source_ref else "",
        "risk_level": risk_level,
        "raw_payload_in_context": False,
    }


def managed_auto_readonly_evidence_record(state: dict[str, Any]) -> dict[str, Any]:
    try:
        contract = load_json(Path(state["contract_path"]))
    except Exception:
        contract = {}
    workflow_mode = str(contract.get("workflow_execution_mode") or state.get("workflow_execution_mode") or "")
    loop_policy = contract.get("loop_policy") if isinstance(contract.get("loop_policy"), dict) else {}
    loop_mode = str(loop_policy.get("loop_mode") or "")
    if workflow_mode != "managed-auto-readonly" and loop_mode != "managed-auto-readonly":
        return {}
    executable_units = readonly_executable_work_units(state.get("executable_work_units", []))
    return {
        "managed_auto_readonly_status": "contract_only",
        "auto_runtime_execution_allowed": False,
        "readonly_executable_work_unit_count": len(executable_units),
    }


def build_evidence_ledger(state_path: Path, verification_result: dict[str, Any] | None = None) -> dict[str, Any]:
    state = load_state(state_path)
    if not state.get("finding_index_path") or not Path(state.get("finding_index_path", "")).exists():
        build_finding_index(state_path)
        state = load_state(state_path)
    root = Path(state["workflow_root"])
    index = load_json(Path(state["finding_index_path"]))
    items: list[dict[str, Any]] = []
    for finding in index.get("findings", {}).values():
        risk = str(finding.get("severity") or "info")
        for link in string_list(finding.get("evidence_links")):
            items.append(evidence_item("worker", finding.get("work_unit_id", ""), finding.get("finding_id", ""), link, risk))
        for source_ref in string_list(finding.get("source_refs")):
            items.append(evidence_item("worker", finding.get("work_unit_id", ""), finding.get("finding_id", ""), source_ref, risk, source_ref=True))
    for verifier_path in state.get("verifier_results", {}).values():
        verifier = load_json(Path(verifier_path))
        finding_id = str(verifier.get("target_finding_id") or "")
        work_unit_id = str(verifier.get("target_work_unit_id") or "")
        risk = str(index.get("findings", {}).get(finding_id, {}).get("severity") or "medium")
        for item in string_list(verifier.get("evidence_review")):
            items.append(evidence_item("verifier", work_unit_id, finding_id, item, risk))
    if verification_result:
        for link in string_list(verification_result.get("evidence_links")):
            items.append(evidence_item("verification", "", "", link, str(verification_result.get("risk_level") or "medium")))
    payload = {
        "workflow_id": state["workflow_id"],
        "evidence_items": items,
        "raw_evidence_policy": "artifact-root-only",
        **managed_auto_readonly_evidence_record(state),
    }
    path = root / "evidence_ledger.json"
    write_json(path, payload)
    state["evidence_ledger_path"] = str(path)
    save_state(state_path, state)
    return {"status": "evidence_ledger_built", "evidence_ledger_path": str(path), "evidence_item_count": len(items)}


def build_conflict_matrix(state_path: Path) -> dict[str, Any]:
    state = load_state(state_path)
    root = Path(state["workflow_root"])
    conflicts: list[dict[str, Any]] = []
    for verifier_path in state.get("verifier_results", {}).values():
        verifier = load_json(Path(verifier_path))
        status = str(verifier.get("status") or "")
        if status not in CONFLICT_STATUSES:
            continue
        conflicts.append(
            {
                "finding_id": str(verifier.get("target_finding_id") or ""),
                "verifier_id": str(verifier.get("verifier_id") or ""),
                "status": status,
                "summary": str(verifier.get("challenge_summary") or ""),
                "required_followup": string_list(verifier.get("required_followup")),
            }
        )
    payload = {
        "workflow_id": state["workflow_id"],
        "conflicts": conflicts,
    }
    path = root / "conflict_matrix.json"
    write_json(path, payload)
    state["conflict_matrix_path"] = str(path)
    save_state(state_path, state)
    return {"status": "conflict_matrix_built", "conflict_matrix_path": str(path), "conflict_count": len(conflicts)}


def ref_cache_key(workflow_id: str, unit: dict[str, Any], repo_identity: str) -> str:
    material = dict(unit.get("cache_key_material") or {})
    material.setdefault("repo_identity", repo_identity)
    material.setdefault("ref_id", unit.get("ref_id", ""))
    material.setdefault("ref", unit.get("source_ref") or unit.get("ref", ""))
    material.setdefault("commit_sha", unit.get("commit_sha", ""))
    material.setdefault("path_filters", unit.get("path_filters", []))
    material.setdefault("prompt_template", "readonly-ref-analysis-v0.7")
    material.setdefault("workflow_id", workflow_id)
    material.setdefault("work_unit_id", unit.get("work_unit_id", ""))
    return f"ref:{repo_identity}:{unit.get('work_unit_id', '')}:{short_hash(material, 20)}"


def ref_units(state: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        unit
        for unit in state.get("work_units", [])
        if unit.get("role") == "readonly-ref-analyzer" or unit.get("resource_class") == "readonly" and unit.get("ref_id")
    ]


def ref_matrix_markdown(payload: dict[str, Any]) -> str:
    rows = "\n".join(
        f"| {md_cell(item.get('ref_id'))} | {md_cell(item.get('ref'))} | {md_cell(item.get('label'))} | {md_cell(item.get('work_unit_id'))} | {md_cell(item.get('expected_result_path'))} | {md_cell(item.get('cache_key'))} |"
        for item in payload.get("refs", [])
    ) or "| - | - | - | - | - | - |"
    return (
        "# Ref Matrix\n\n"
        f"- workflow_id: {payload.get('workflow_id', '')}\n"
        f"- run_id: {payload.get('run_id', '')}\n"
        f"- repo_identity: {payload.get('repo_identity', '')}\n"
        f"- readonly: {str(payload.get('readonly', True)).lower()}\n"
        f"- worktree_plan_status: {payload.get('worktree_plan_status', 'deferred')}\n"
        f"- raw_evidence_policy: {payload.get('raw_evidence_policy', 'artifact-root-only')}\n\n"
        "| ref_id | ref | label | work_unit_id | expected_result_path | cache_key |\n"
        "|---|---|---|---|---|---|\n"
        f"{rows}\n\n"
        "Raw git output and raw worker output are not included in this Markdown artifact.\n"
    )


def build_ref_matrix(state_path: Path) -> dict[str, Any]:
    state = load_state(state_path)
    root = Path(state["workflow_root"])
    contract = load_json(Path(state["contract_path"]))
    analysis = contract.get("ref_matrix_analysis") or state.get("ref_matrix_analysis") or {}
    units = ref_units(state)
    repo_identity = str(analysis.get("repo_identity") or "generic-project")
    incoming_dir = root / "incoming" / "worker_results"
    refs_by_id = {
        str(ref.get("ref_id") or ref.get("id") or ref.get("ref") or ""): ref
        for ref in as_list(analysis.get("refs"))
        if isinstance(ref, dict)
    }
    refs_payload: list[dict[str, Any]] = []
    work_units_by_ref: dict[str, str] = {}
    cache_keys: dict[str, str] = {}
    for unit in units:
        ref_id = str(unit.get("ref_id") or safe_filename(str(unit.get("source_ref") or unit.get("scope") or unit.get("work_unit_id"))))
        ref_meta = refs_by_id.get(ref_id, {})
        source_ref = str(unit.get("source_ref") or ref_meta.get("ref") or unit.get("scope") or "")
        label = str(unit.get("ref_label") or ref_meta.get("label") or unit.get("scope") or source_ref)
        cache_key = ref_cache_key(state["workflow_id"], unit, repo_identity)
        expected_result_path = incoming_dir / f"{safe_filename(str(unit.get('work_unit_id') or ref_id))}.json"
        refs_payload.append(
            {
                "ref_id": ref_id,
                "ref": source_ref,
                "label": label,
                "group": str(ref_meta.get("group") or ""),
                "commit_sha": str(unit.get("commit_sha") or ref_meta.get("commit_sha") or ""),
                "parent_ref": str(unit.get("parent_ref") or ref_meta.get("parent_ref") or ""),
                "path_filters": string_list(unit.get("path_filters") or ref_meta.get("path_filters")),
                "work_unit_id": str(unit.get("work_unit_id") or ""),
                "expected_result_path": str(expected_result_path),
                "cache_key": cache_key,
            }
        )
        work_units_by_ref[ref_id] = str(unit.get("work_unit_id") or "")
        cache_keys[ref_id] = cache_key
    payload = {
        "status": "ref_matrix_ready",
        "workflow_id": state["workflow_id"],
        "run_id": state["run_id"],
        "repo_identity": repo_identity,
        "refs": refs_payload,
        "work_units_by_ref": work_units_by_ref,
        "cache_keys": cache_keys,
        "worktree_plan_status": state.get("worktree_plan_status", "deferred"),
        "readonly": True,
        "raw_evidence_policy": "artifact-root-only",
    }
    json_path = root / "ref_matrix.json"
    md_path = root / "ref_matrix.md"
    write_json(json_path, payload)
    write_text(md_path, ref_matrix_markdown(payload))
    state["ref_matrix_path"] = str(json_path)
    state["ref_matrix_md_path"] = str(md_path)
    state["ref_matrix_analysis_status"] = "ready"
    save_state(state_path, state)
    return {**payload, "ref_matrix_path": str(json_path), "ref_matrix_md_path": str(md_path), "ref_count": len(refs_payload)}


def ref_worktree_plan_markdown(payload: dict[str, Any]) -> str:
    rows = "\n".join(
        f"| {md_cell(item.get('ref'))} | {md_cell(item.get('mode'))} |"
        for item in payload.get("planned_refs", [])
        if isinstance(item, dict)
    ) or "| - | - |"
    return (
        "# Ref Worktree Plan\n\n"
        f"- workflow_id: {payload.get('workflow_id', '')}\n"
        f"- run_id: {payload.get('run_id', '')}\n"
        f"- status: {payload.get('status', '')}\n"
        f"- worktree_plan_status: {payload.get('worktree_plan_status', '')}\n"
        f"- readonly: true\n"
        f"- creates_worktree: false\n"
        f"- raw_evidence_policy: artifact-root-only\n\n"
        "| ref | mode |\n"
        "|---|---|\n"
        f"{rows}\n\n"
        "This artifact is a read-only plan only. It does not create worktrees and does not include raw git output.\n"
    )


def plan_ref_worktrees(state_path: Path, repo: Path, refs_path: Path) -> dict[str, Any]:
    state = load_state(state_path)
    root = Path(state["workflow_root"])
    plan = run_foundation(
        Path(state["foundation_ctl"]),
        Path(state["runtime_root"]),
        ["worktree", "plan", "--repo", str(repo), "--refs", str(refs_path), "--mode", "read-only"],
    )
    foundation_status = str(plan.get("status") or "unknown")
    if foundation_status == "FAIL" and "codec can't decode" in str(plan.get("message", "")):
        foundation_status = "skipped-worktree-git-unavailable"
        plan = {
            **plan,
            "status": foundation_status,
            "skip_reason": "worktree-ref-input-unreadable",
            "creates_worktree": False,
        }
    worktree_plan_status = "planned" if foundation_status == "OK" else "unavailable" if foundation_status == "skipped-worktree-git-unavailable" else "deferred"
    payload = {
        "status": "ref_worktree_plan_ready" if foundation_status == "OK" else foundation_status,
        "workflow_id": state["workflow_id"],
        "run_id": state["run_id"],
        "foundation_status": foundation_status,
        "worktree_plan_status": worktree_plan_status,
        "repo": str(repo),
        "refs_path": str(refs_path),
        "planned_refs": plan.get("planned_refs", []),
        "readonly": True,
        "creates_worktree": False,
        "raw_evidence_policy": "artifact-root-only",
        "foundation_plan": plan,
    }
    json_path = root / "ref_worktree_plan.json"
    md_path = root / "ref_worktree_plan.md"
    write_json(json_path, payload)
    write_text(md_path, ref_worktree_plan_markdown(payload))
    state["ref_worktree_plan_path"] = str(json_path)
    state["ref_worktree_plan_md_path"] = str(md_path)
    state["worktree_plan_status"] = worktree_plan_status
    save_state(state_path, state)
    return {**payload, "ref_worktree_plan_path": str(json_path), "ref_worktree_plan_md_path": str(md_path)}


def ref_cache_manifest_markdown(payload: dict[str, Any]) -> str:
    rows = "\n".join(
        f"| {md_cell(item.get('ref_id'))} | {md_cell(item.get('work_unit_id'))} | {md_cell(item.get('cache_key'))} | {md_cell(item.get('lookup_status'))} | {md_cell(item.get('recoverability'))} |"
        for item in payload.get("entries", [])
    ) or "| - | - | - | - | - |"
    return (
        "# Ref Cache Manifest\n\n"
        f"- workflow_id: {payload.get('workflow_id', '')}\n"
        "- verified_completion_from_cache_allowed: false\n"
        "- cache_result_is_evidence_input_only: true\n"
        "- raw_evidence_policy: artifact-root-only\n\n"
        "| ref_id | work_unit_id | cache_key | lookup_status | next_action |\n"
        "|---|---|---|---|---|\n"
        f"{rows}\n\n"
        "Cached result payloads are not included in this Markdown artifact.\n"
        "Cache hits are evidence inputs only and cannot mark the workflow done.\n"
    )


def build_ref_cache_manifest(state_path: Path) -> dict[str, Any]:
    state = load_state(state_path)
    if not state.get("ref_matrix_path") or not Path(state.get("ref_matrix_path", "")).exists():
        build_ref_matrix(state_path)
        state = load_state(state_path)
    root = Path(state["workflow_root"])
    matrix = load_json(Path(state["ref_matrix_path"]))
    foundation_ctl_path = Path(state["foundation_ctl"])
    runtime_root = Path(state["runtime_root"])
    entries = []
    for item in matrix.get("refs", []):
        cache_key = str(item.get("cache_key", "") or "")
        entry = {
            "ref_id": item.get("ref_id", ""),
            "work_unit_id": item.get("work_unit_id", ""),
            "cache_key": cache_key,
            "lookup_status": "lookup_failed",
            "cache_result_status": "",
            "verified_completion": False,
            "recoverability": "delegate-worker-if-not-found",
        }
        if not cache_key:
            entry["lookup_error_code"] = "missing_cache_key"
            entries.append(entry)
            continue
        lookup = run_foundation(foundation_ctl_path, runtime_root, ["cache", "lookup", "--cache-key", cache_key])
        lookup_status = str(lookup.get("status") or "lookup_failed")
        if lookup_status == "found":
            entry["lookup_status"] = "found"
            entry["cache_result_status"] = lookup.get("result_status", "")
            entry["recoverability"] = "cache-hit-review-as-evidence-input"
        elif lookup_status == "not_found":
            entry["lookup_status"] = "not_found"
        else:
            entry["lookup_status"] = "lookup_failed"
            entry["lookup_error_code"] = lookup.get("error_code") or lookup_status
            if lookup.get("foundation_returncode") is not None:
                entry["lookup_error_code"] = f"{entry['lookup_error_code']}:{lookup.get('foundation_returncode')}"
        entries.append(entry)
    payload = {
        "status": "ref_cache_manifest_ready",
        "workflow_id": state["workflow_id"],
        "run_id": state["run_id"],
        "cache_policy": {
            "verified_completion_from_cache_allowed": False,
            "cache_result_is_evidence_input_only": True,
        },
        "entries": entries,
        "raw_evidence_policy": "artifact-root-only",
    }
    json_path = root / "ref_cache_manifest.json"
    md_path = root / "ref_cache_manifest.md"
    write_json(json_path, payload)
    write_text(md_path, ref_cache_manifest_markdown(payload))
    state["ref_cache_manifest_path"] = str(json_path)
    state["ref_cache_manifest_md_path"] = str(md_path)
    save_state(state_path, state)
    return {**payload, "ref_cache_manifest_path": str(json_path), "ref_cache_manifest_md_path": str(md_path)}


def ref_history_synthesis_markdown(payload: dict[str, Any]) -> str:
    return (
        "# Ref History Synthesis\n\n"
        f"- workflow_id: {payload.get('workflow_id', '')}\n"
        f"- repo_identity: {payload.get('repo_identity', '')}\n"
        f"- ref_count: {payload.get('ref_count', 0)}\n"
        f"- refs_analyzed: {len(payload.get('refs_analyzed', []))}\n"
        f"- behavior_timeline_count: {len(payload.get('behavior_timeline', []))}\n"
        f"- risk_timeline_count: {len(payload.get('risk_timeline', []))}\n"
        f"- coverage_gap_count: {len(payload.get('coverage_gaps', []))}\n"
        f"- confirmed_findings: {len(payload.get('confirmed_findings', []))}\n"
        f"- unverified_claims: {len(payload.get('unverified_claims', []))}\n"
        f"- unresolved_conflict_count: {payload.get('unresolved_conflict_count', 0)}\n"
        f"- evidence_ledger_path: {payload.get('evidence_ledger_path', '')}\n"
        f"- conflict_matrix_path: {payload.get('conflict_matrix_path', '')}\n"
        f"- completion_decision_candidate: {payload.get('completion_decision_candidate', '')}\n\n"
        "This context-safe synthesis links artifacts only; raw worker results and raw git output are not included.\n"
    )


def synthesize_ref_history(state_path: Path) -> dict[str, Any]:
    state = load_state(state_path)
    if not state.get("ref_matrix_path") or not Path(state.get("ref_matrix_path", "")).exists():
        build_ref_matrix(state_path)
        state = load_state(state_path)
    build_finding_index(state_path)
    build_evidence_ledger(state_path)
    build_conflict_matrix(state_path)
    state = load_state(state_path)
    root = Path(state["workflow_root"])
    matrix = load_json(Path(state["ref_matrix_path"]))
    finding_index = load_json(Path(state["finding_index_path"]))
    conflict_matrix = load_json(Path(state["conflict_matrix_path"]))
    worker_results = [load_json(Path(path)) for path in state.get("worker_results", {}).values()]
    refs_analyzed = sorted({str(result.get("ref_id") or result.get("scope") or result.get("work_unit_id") or "") for result in worker_results if result})
    behavior_timeline: list[dict[str, Any]] = []
    for result in worker_results:
        for observation in as_list(result.get("behavior_observations")):
            if isinstance(observation, dict):
                behavior_timeline.append(
                    {
                        "ref_id": result.get("ref_id", ""),
                        "ref": result.get("ref", ""),
                        "observation_id": observation.get("observation_id", ""),
                        "summary": observation.get("summary", ""),
                        "evidence_links": string_list(observation.get("evidence_links")),
                    }
                )
    risk_timeline: list[dict[str, Any]] = []
    coverage_gaps: list[dict[str, Any]] = []
    unverified_claims: list[dict[str, Any]] = []
    confirmed_findings: list[dict[str, Any]] = []
    for finding_id, finding in finding_index.get("findings", {}).items():
        item = {
            "finding_id": finding_id,
            "ref_id": finding.get("ref_id", ""),
            "work_unit_id": finding.get("work_unit_id", ""),
            "severity": finding.get("severity", ""),
            "claim_type": finding.get("claim_type", ""),
            "artifact_links": finding.get("evidence_links", []),
        }
        if finding.get("claim_type") in {"bug", "risk", "security"} or finding.get("severity") in {"medium", "high", "critical"}:
            risk_timeline.append(item)
        if finding.get("claim_type") == "coverage_gap":
            coverage_gaps.append(item)
        if finding.get("status") == "confirmed":
            confirmed_findings.append(item)
        else:
            unverified_claims.append(item)
    conflicts = conflict_matrix.get("conflicts", [])
    if conflicts:
        candidate = "blocked"
    elif not worker_results:
        candidate = "unverified"
    elif unverified_claims:
        candidate = "unverified"
    else:
        candidate = "partial"
    payload = {
        "status": "ref_history_synthesized",
        "workflow_id": state["workflow_id"],
        "run_id": state["run_id"],
        "repo_identity": matrix.get("repo_identity", "generic-project"),
        "ref_count": len(matrix.get("refs", [])),
        "refs_analyzed": refs_analyzed,
        "behavior_timeline": behavior_timeline,
        "risk_timeline": risk_timeline,
        "coverage_gaps": coverage_gaps,
        "confirmed_findings": confirmed_findings,
        "unverified_claims": unverified_claims,
        "evidence_ledger_path": state.get("evidence_ledger_path", ""),
        "conflict_matrix_path": state.get("conflict_matrix_path", ""),
        "unresolved_conflict_count": len(conflicts),
        "completion_decision_candidate": candidate,
        "raw_evidence_policy": "artifact-root-only",
    }
    json_path = root / "ref_history_synthesis.json"
    md_path = root / "ref_history_synthesis.md"
    write_json(json_path, payload)
    write_text(md_path, ref_history_synthesis_markdown(payload))
    state["ref_history_synthesis_path"] = str(json_path)
    state["ref_history_synthesis_md_path"] = str(md_path)
    state["completion_decision"] = candidate
    save_state(state_path, state)
    return {**payload, "ref_history_synthesis_path": str(json_path), "ref_history_synthesis_md_path": str(md_path)}


def default_loop_policy(contract: dict[str, Any]) -> dict[str, Any]:
    policy = dict(contract.get("loop_policy") or {})
    if not policy and (contract.get("pattern") or contract.get("workflow_pattern")) == "loop-until-done-skeleton":
        policy = {}
    verification_command = str(contract.get("verification_command", ""))
    stop_when = str(contract.get("stop_when", ""))
    done_when = str(contract.get("done_when", ""))
    policy.setdefault("enabled", True)
    policy.setdefault("schema_version", "1.0")
    policy.setdefault("pattern", "loop-until-done-skeleton")
    policy.setdefault("loop_mode", "host-mediated")
    policy.setdefault("max_iterations", 3)
    policy.setdefault("current_iteration", 0)
    policy.setdefault("stop_when", stop_when)
    policy.setdefault("done_when", done_when)
    policy.setdefault("continue_when", "stop condition is not met and new evidence was produced")
    policy.setdefault("blocked_when", "policy conflict, out-of-scope result, missing evidence, no progress threshold or required approval gap")
    policy.setdefault("required_verification", verification_command)
    policy.setdefault("verification_command", verification_command)
    policy.setdefault("evidence_required", ["artifact_links", "exit_codes", "state_delta", "verification_result"])
    policy.setdefault(
        "check_policy",
        {
            "check_recipe": verification_command or done_when or "Verification Gate or explicit closeout evidence required",
            "commands_required": bool(verification_command),
            "screenshots_required": False,
            "logs_required": False,
        },
    )
    policy.setdefault(
        "stop_policy",
        {
            "stop_when": policy.get("stop_when", ""),
            "done_when": policy.get("done_when", ""),
            "worker_stop_signal_is_advisory": True,
            "evidence_required_for_stop": True,
            "verification_gate_required_for_done": True,
        },
    )
    policy.setdefault(
        "wait_policy",
        {
            "mode": "none",
            "interval_seconds": 0,
            "max_wait_seconds": 0,
            "watch_targets": [],
            "wake_when": [],
            "monitor_artifact": "",
            "event_cursor": "",
        },
    )
    policy.setdefault(
        "delegation_policy",
        {
            "host_mediated_only": True,
            "external_agent_driver_enabled": False,
            "worker_commit_allowed": False,
            "worker_push_allowed": False,
            "auto_runtime_execution_allowed": False,
        },
    )
    policy.setdefault(
        "evaluation_policy",
        {
            "independent_evaluator_required": True,
            "worker_stop_signal_is_advisory": True,
            "verification_gate_required_for_done": True,
        },
    )
    policy.setdefault("no_progress_policy", {"enabled": True, "window": 2, "action": "operator-review"})
    policy.setdefault(
        "authority_policy",
        {
            "auto_commit_policy": "forbidden",
            "auto_push_policy": "forbidden",
            "mutating_runtime_requires_policy_decision": True,
        },
    )
    policy.setdefault("allowed_iteration_statuses", ["planned", "delegated", "results_collected", "evaluated"])
    policy.setdefault("automatic_execution", False)
    policy.setdefault("host_mediated_only", True)
    policy.setdefault("raw_evidence_policy", "artifact-root-only")
    policy.setdefault("requires_human_review_between_iterations", True)
    policy.setdefault("iteration_result_schema", "loop-iteration-result")
    policy.setdefault("verification_gate_required_for_done", True)
    return policy


def loop_supported_contract(contract: dict[str, Any]) -> bool:
    pattern = contract.get("pattern") or contract.get("workflow_pattern")
    policy = contract.get("loop_policy")
    return pattern == "loop-until-done-skeleton" or (isinstance(policy, dict) and policy.get("enabled") is True)


def loop_state_markdown(payload: dict[str, Any]) -> str:
    return (
        "# Loop State\n\n"
        f"- workflow_id: {payload.get('workflow_id', '')}\n"
        f"- run_id: {payload.get('run_id', '')}\n"
        f"- loop_status: {payload.get('loop_status', '')}\n"
        f"- current_iteration: {payload.get('current_iteration', 0)}\n"
        f"- max_iterations: {payload.get('max_iterations', 0)}\n"
        f"- stop_condition_status: {payload.get('stop_condition_status', '')}\n"
        f"- next_action: {payload.get('next_action', '')}\n"
        "- automatic_execution: false\n"
        "- host_mediated_only: true\n"
        "- raw_evidence_policy: artifact-root-only\n\n"
        "Loop state is a planning ledger only. It does not execute shell, tests or fixes, and it does not start agents.\n"
    )


def load_loop_state(state: dict[str, Any]) -> dict[str, Any]:
    path = Path(str(state.get("loop_state_path") or ""))
    if path.exists():
        return load_json(path)
    return {}


def save_loop_state(state_path: Path, state: dict[str, Any], loop_state: dict[str, Any]) -> None:
    root = Path(state["workflow_root"])
    json_path = root / "loop_state.json"
    md_path = root / "loop_state.md"
    write_json(json_path, loop_state)
    write_text(md_path, loop_state_markdown(loop_state))
    state["loop_state_path"] = str(json_path)
    state["loop_status"] = loop_state.get("loop_status", "")
    state["loop_current_iteration"] = loop_state.get("current_iteration", 0)
    state["loop_next_action"] = loop_state.get("next_action", "")
    save_state(state_path, state)


def initialize_loop(state_path: Path) -> dict[str, Any]:
    state = load_state(state_path)
    contract = load_json(Path(state["contract_path"]))
    if not loop_supported_contract(contract):
        return {
            "status": "FAIL",
            "error_code": "loop_policy_missing",
            "message": "initialize-loop requires pattern=loop-until-done-skeleton or loop_policy.enabled=true",
            "recoverability": "compile-loop-contract",
        }
    policy = default_loop_policy(contract)
    wait_policy = dict(policy.get("wait_policy") or {})
    loop_state = {
        "workflow_id": state["workflow_id"],
        "run_id": state["run_id"],
        "loop_status": "not_started",
        "loop_mode": str(policy.get("loop_mode") or "host-mediated"),
        "current_iteration": 0,
        "max_iterations": int(policy.get("max_iterations") or 3),
        "iterations": [],
        "stop_condition_status": "not_evaluated",
        "blocking_reasons": [],
        "no_progress_count": 0,
        "last_evidence_fingerprint": "",
        "wait_state": {
            "wait_status": "not_required" if str(wait_policy.get("mode") or "none") == "none" else "not_started",
            "wait_policy": wait_policy,
            "next_check_after": "",
            "event_cursor": str(wait_policy.get("event_cursor") or ""),
            "monitor_artifact": str(wait_policy.get("monitor_artifact") or ""),
            "last_observed_event_count": 0,
        },
        "authority_policy": policy.get("authority_policy") or {},
        "next_action": "plan-next-iteration",
        "loop_policy": policy,
        "raw_evidence_policy": "artifact-root-only",
        "execution_claim": "not_executed",
    }
    save_loop_state(state_path, state, loop_state)
    return {
        "status": "loop_initialized",
        "workflow_id": state["workflow_id"],
        "run_id": state["run_id"],
        "loop_state_path": str(Path(state["workflow_root"]) / "loop_state.json"),
        "loop_status": "not_started",
        "loop_mode": loop_state["loop_mode"],
        "next_action": "plan-next-iteration",
        "execution_claim": "not_executed",
        "raw_evidence_policy": "artifact-root-only",
    }


def loop_iteration_markdown(payload: dict[str, Any]) -> str:
    rows = "\n".join(
        f"| {md_cell(item.get('work_unit_id'))} | {md_cell(item.get('prompt_path'))} | {md_cell(item.get('expected_result_path'))} |"
        for item in payload.get("work_units", [])
    ) or "| - | - | - |"
    return (
        "# Loop Iteration Plan\n\n"
        f"- workflow_id: {payload.get('workflow_id', '')}\n"
        f"- run_id: {payload.get('run_id', '')}\n"
        f"- iteration_id: {payload.get('iteration_id', '')}\n"
        f"- iteration_index: {payload.get('iteration_index', 0)}\n"
        f"- status: {payload.get('status', '')}\n"
        f"- decision: {payload.get('decision', '')}\n"
        f"- stop_condition_to_test: {payload.get('stop_condition_to_test', '')}\n"
        "- automatic_execution: false\n"
        "- host_mediated_only: true\n"
        "- raw_evidence_policy: artifact-root-only\n\n"
        "| work_unit_id | prompt_path | expected_result_path |\n"
        "|---|---|---|\n"
        f"{rows}\n\n"
        "This iteration plan does not include prompt bodies, raw results, shell output or test output.\n"
    )


def readonly_executable_work_units(units: list[dict[str, Any]]) -> list[dict[str, Any]]:
    allowed_actions = {"observe_backend", "call_api", "collect_logs"}
    result: list[dict[str, Any]] = []
    for unit in units:
        action = str(unit.get("action") or "")
        if action not in allowed_actions:
            continue
        params = unit.get("params") if isinstance(unit.get("params"), dict) else {}
        method = str(params.get("method") or "GET").upper()
        if action == "call_api" and (method not in {"GET", "HEAD"} or "body" in params):
            continue
        result.append({**unit, "execution_claim": "not_executed"})
    return result


def iteration_prompt_text(state: dict[str, Any], unit: dict[str, Any], iteration_id: str, iteration_index: int, policy: dict[str, Any]) -> str:
    return f"""# Loop Iteration Worker Prompt

workflow_id: {state['workflow_id']}
run_id: {state['run_id']}
iteration_id: {iteration_id}
iteration_index: {iteration_index}
work_unit_id: {unit.get('work_unit_id', '')}
role: {unit.get('role', '')}
scope: {unit.get('scope', '')}

## Goal
{unit.get('expected_output', '')}

## Stop Condition
{policy.get('stop_when', '')}

## Verification Hint
{unit.get('verification_hint', '')}

Return loop-iteration-result JSON with runtime_agent_id or spawn_call_id, iteration_id, work_unit_id, status, one_line_result, findings and evidence_links. Set stop_signal=true only when the stop condition is satisfied by artifact-linked evidence.

Do not run unauthorized shell commands, do not create worktrees, do not commit, do not push, and do not write raw evidence into codex_context.
"""


def plan_next_iteration(state_path: Path) -> dict[str, Any]:
    state = load_state(state_path)
    loop_state = load_loop_state(state)
    if not loop_state:
        initialize_loop(state_path)
        state = load_state(state_path)
        loop_state = load_loop_state(state)
    current = int(loop_state.get("current_iteration") or 0)
    max_iterations = int(loop_state.get("max_iterations") or 1)
    if current >= max_iterations:
        loop_state["loop_status"] = "max_iterations_reached"
        loop_state["stop_condition_status"] = "max_iterations"
        loop_state["next_action"] = "synthesize-loop"
        save_loop_state(state_path, state, loop_state)
        return {
            "status": "loop_max_iterations_reached",
            "loop_status": "max_iterations_reached",
            "next_action": "synthesize-loop",
        }
    iteration_index = current + 1
    iteration_id = f"iter-{iteration_index:03d}"
    root = Path(state["workflow_root"])
    iteration_root = root / "loop" / iteration_id
    prompt_dir = iteration_root / "worker_prompts"
    incoming_dir = iteration_root / "incoming"
    prompt_dir.mkdir(parents=True, exist_ok=True)
    incoming_dir.mkdir(parents=True, exist_ok=True)
    policy = loop_state.get("loop_policy") or {}
    wait_policy = dict(policy.get("wait_policy") or {})
    authority_policy = dict(policy.get("authority_policy") or loop_state.get("authority_policy") or {})
    loop_mode = str(loop_state.get("loop_mode") or policy.get("loop_mode") or "host-mediated")
    executable_units = readonly_executable_work_units(state.get("executable_work_units", [])) if loop_mode == "managed-auto-readonly" else []
    managed_auto_readonly_record = (
        {
            "managed_auto_readonly_status": "contract_only",
            "auto_runtime_execution_allowed": False,
            "readonly_executable_work_unit_count": len(executable_units),
        }
        if loop_mode == "managed-auto-readonly"
        else {}
    )
    prompt_paths: list[str] = []
    expected_paths: list[str] = []
    unit_records: list[dict[str, Any]] = []
    for unit in state.get("work_units", []):
        work_unit_id = str(unit.get("work_unit_id") or "")
        prompt_path = prompt_dir / f"{safe_filename(work_unit_id)}.md"
        result_path = incoming_dir / f"{safe_filename(work_unit_id)}.json"
        write_text(prompt_path, iteration_prompt_text(state, unit, iteration_id, iteration_index, policy))
        prompt_paths.append(str(prompt_path))
        expected_paths.append(str(result_path))
        unit_record = dict(unit)
        unit_record["prompt_path"] = str(prompt_path)
        unit_record["expected_result_path"] = str(result_path)
        unit_records.append(unit_record)
    record = {
        "iteration_id": iteration_id,
        "iteration_index": iteration_index,
        "goal": str(policy.get("done_when") or state.get("workflow_pattern_status") or "loop iteration"),
        "hypothesis": "bounded loop iteration can produce new evidence without self-judging workflow completion",
        "work_units": unit_records,
        "planner_work_units": state.get("planner_work_units", state.get("work_units", [])),
        "executable_work_units": executable_units,
        "worker_prompt_paths": prompt_paths,
        "expected_result_paths": expected_paths,
        "expected_evidence": string_list(policy.get("evidence_required")),
        "stop_condition_to_test": str(policy.get("stop_when") or policy.get("done_when") or ""),
        "wait_policy": wait_policy,
        "authority_policy": authority_policy,
        "risk_level": "medium",
        "result_paths": [],
        "finding_index_path": "",
        "evidence_ledger_path": "",
        "conflict_matrix_path": "",
        "synthesis_path": "",
        "status": "planned",
        "decision": "unverified",
        "decision_reason": "iteration planned; host delegation required",
    }
    plan_path = iteration_root / "iteration_plan.json"
    md_path = iteration_root / "iteration_plan.md"
    contract_path = iteration_root / "loop_iteration_contract.json"
    plan_payload = {
        "status": "loop_iteration_planned",
        "workflow_id": state["workflow_id"],
        "run_id": state["run_id"],
        **record,
        "automatic_execution": False,
        "host_mediated_only": True,
        "execution_claim": "not_executed",
        "raw_evidence_policy": "artifact-root-only",
        **managed_auto_readonly_record,
    }
    contract_payload = {
        "schema_version": "1.0",
        "workflow_id": state["workflow_id"],
        "run_id": state["run_id"],
        "iteration_id": iteration_id,
        "iteration_index": iteration_index,
        "goal": record["goal"],
        "hypothesis": record["hypothesis"],
        "work_units": unit_records,
        "planner_work_units": record["planner_work_units"],
        "executable_work_units": executable_units,
        "expected_result_paths": expected_paths,
        "expected_evidence": record["expected_evidence"],
        "stop_condition_to_test": record["stop_condition_to_test"],
        "wait_policy": wait_policy,
        "authority_policy": authority_policy,
        "risk_level": "medium",
        "automatic_execution": False,
        "host_mediated_only": True,
        "execution_claim": "not_executed",
        "raw_evidence_policy": "artifact-root-only",
        **managed_auto_readonly_record,
    }
    write_json(plan_path, plan_payload)
    write_json(contract_path, contract_payload)
    write_text(md_path, loop_iteration_markdown(plan_payload))
    iterations = [item for item in loop_state.get("iterations", []) if item.get("iteration_id") != iteration_id]
    iterations.append(
        {
            **record,
            "iteration_plan_path": str(plan_path),
            "iteration_plan_md_path": str(md_path),
            "loop_iteration_contract_path": str(contract_path),
        }
    )
    loop_state["iterations"] = iterations
    loop_state["current_iteration"] = iteration_index
    loop_state["loop_status"] = "iteration_planned"
    loop_state["stop_condition_status"] = "not_evaluated"
    loop_state["next_action"] = "export-loop-delegation"
    save_loop_state(state_path, state, loop_state)
    return {
        "status": "loop_iteration_planned",
        "iteration_id": iteration_id,
        "iteration_plan_path": str(plan_path),
        "iteration_plan_md_path": str(md_path),
        "loop_iteration_contract_path": str(contract_path),
        "next_action": "export-loop-delegation",
    }


def find_iteration(loop_state: dict[str, Any], iteration_id: str) -> dict[str, Any] | None:
    for iteration in loop_state.get("iterations", []):
        if iteration.get("iteration_id") == iteration_id:
            return iteration
    return None


def update_iteration(loop_state: dict[str, Any], updated: dict[str, Any]) -> None:
    loop_state["iterations"] = [
        updated if item.get("iteration_id") == updated.get("iteration_id") else item
        for item in loop_state.get("iterations", [])
    ]


def loop_delegation_markdown(payload: dict[str, Any]) -> str:
    rows = "\n".join(
        f"| {md_cell(item.get('work_unit_id'))} | {md_cell(item.get('prompt_path'))} | {md_cell(item.get('expected_result_path'))} | {md_cell(item.get('ingest_command'))} |"
        for item in payload.get("pending_loop_worker_results", [])
    ) or "| - | - | - | - |"
    return (
        "# Loop Delegation Packet\n\n"
        f"- workflow_id: {payload.get('workflow_id', '')}\n"
        f"- run_id: {payload.get('run_id', '')}\n"
        f"- iteration_id: {payload.get('iteration_id', '')}\n"
        f"- next_action: {payload.get('next_action', '')}\n"
        "- execution_claim: not_executed\n"
        "- host_mediated_only: true\n"
        "- external_agent_driver_enabled: false\n"
        "- worker_commit_allowed: false\n"
        "- worker_push_allowed: false\n"
        "- raw_evidence_policy: artifact-root-only\n"
        "- loop_result_is_workflow_done: false\n\n"
        "| work_unit_id | prompt_path | expected_result_path | ingest_command |\n"
        "|---|---|---|---|\n"
        f"{rows}\n\n"
        "This Markdown packet lists paths and commands only. It does not include prompt bodies, raw results or raw evidence.\n"
    )


def export_loop_delegation(state_path: Path, iteration_id: str) -> dict[str, Any]:
    state = load_state(state_path)
    loop_state = load_loop_state(state)
    iteration = find_iteration(loop_state, iteration_id)
    if iteration is None:
        return {"status": "FAIL", "error_code": "unknown_iteration", "message": iteration_id, "recoverability": "plan-next-iteration"}
    root = Path(state["workflow_root"]) / "loop" / iteration_id
    pending: list[dict[str, Any]] = []
    for unit in iteration.get("work_units", []):
        work_unit_id = str(unit.get("work_unit_id") or "")
        expected_path = Path(str(unit.get("expected_result_path") or root / "incoming" / f"{safe_filename(work_unit_id)}.json"))
        if any(Path(path).name == f"{safe_filename(work_unit_id)}.json" for path in iteration.get("result_paths", [])):
            continue
        command = (
            f"python3 wuyong-workflow-runtime/scripts/workflow_orchestrator.py ingest-loop-result "
            f"--workflow-state {shlex.quote(str(state_path))} --iteration-id {shlex.quote(iteration_id)} "
            f"--result {shlex.quote(str(expected_path))} --format json"
        )
        pending.append(
            {
                "work_unit_id": work_unit_id,
                "prompt_path": unit.get("prompt_path", ""),
                "expected_result_path": str(expected_path),
                "ingest_command": command,
            }
        )
    payload = {
        "status": "loop_delegation_packet_ready",
        "workflow_id": state["workflow_id"],
        "run_id": state["run_id"],
        "iteration_id": iteration_id,
        "pending_loop_worker_results": pending,
        "host_policy": {
            "host_mediated_only": True,
            "external_agent_driver_enabled": False,
            "worker_commit_allowed": False,
            "worker_push_allowed": False,
            "raw_evidence_policy": "artifact-root-only",
            "loop_result_is_workflow_done": False,
        },
        "execution_claim": "not_executed",
        "next_action": "host_delegate_loop_workers" if pending else "evaluate-loop-iteration",
    }
    json_path = root / "loop_delegation_packet.json"
    md_path = root / "loop_delegation_packet.md"
    payload["loop_delegation_packet_path"] = str(json_path)
    payload["loop_delegation_packet_md_path"] = str(md_path)
    write_json(json_path, payload)
    write_text(md_path, loop_delegation_markdown(payload))
    iteration["status"] = "waiting_for_host" if pending else "results_collected"
    iteration["loop_delegation_packet_path"] = str(json_path)
    iteration["loop_delegation_packet_md_path"] = str(md_path)
    update_iteration(loop_state, iteration)
    loop_state["loop_status"] = "waiting_for_host" if pending else "results_collected"
    loop_state["next_action"] = payload["next_action"]
    save_loop_state(state_path, state, loop_state)
    return payload


def ingest_loop_result(state_path: Path, iteration_id: str, result_path: Path) -> dict[str, Any]:
    state = load_state(state_path)
    loop_state = load_loop_state(state)
    iteration = find_iteration(loop_state, iteration_id)
    if iteration is None:
        return {"status": "FAIL", "error_code": "unknown_iteration", "message": iteration_id, "recoverability": "plan-next-iteration"}
    result = load_json(result_path)
    if str(result.get("iteration_id") or "") != iteration_id:
        return {"status": "FAIL", "error_code": "iteration_id_mismatch", "message": str(result.get("iteration_id") or ""), "recoverability": "fix-result"}
    if not (result.get("runtime_agent_id") or result.get("spawn_call_id")):
        return {"status": "FAIL", "error_code": "missing_agent_id", "message": "runtime_agent_id or spawn_call_id required", "recoverability": "fix-result"}
    result_status = str(result.get("status") or "")
    if result_status not in LOOP_RESULT_STATUSES:
        return {"status": "FAIL", "error_code": "invalid_loop_result_status", "message": result_status, "recoverability": "fix-result"}
    work_unit_id = str(result.get("work_unit_id") or "")
    unit_map = {str(unit.get("work_unit_id") or ""): unit for unit in iteration.get("work_units", [])}
    unit = unit_map.get(work_unit_id)
    if unit is None:
        return {"status": "FAIL", "error_code": "unknown_iteration_work_unit", "message": work_unit_id, "recoverability": "fix-result"}
    result.setdefault("role", unit.get("role", ""))
    result.setdefault("scope", unit.get("scope", ""))
    contract = load_json(Path(state["contract_path"]))
    if not allowed_result_scope(str(result.get("scope", "")), unit, contract):
        return {"status": "FAIL", "error_code": "scope_out_of_bounds", "message": str(result.get("scope", "")), "recoverability": "fix-result-or-contract"}
    try:
        result["findings"] = normalize_worker_findings(result, unit, contract)
    except ValueError as exc:
        return {"status": "FAIL", "error_code": "invalid_findings", "message": str(exc), "recoverability": "fix-result"}
    if result.get("status") == "done" and not worker_result_has_evidence(result):
        return {
            "status": "FAIL",
            "error_code": "empty_evidence",
            "message": "done loop result requires evidence_links/source_refs or finding evidence_links/source_refs",
            "recoverability": "add-evidence",
        }
    result["verified_completion"] = False
    root = Path(state["workflow_root"]) / "loop" / iteration_id
    stored = root / "results" / f"{safe_filename(work_unit_id)}.json"
    write_json(stored, result)
    result_paths = unique_strings(string_list(iteration.get("result_paths")) + [str(stored)])
    iteration["result_paths"] = result_paths
    expected_count = len(iteration.get("expected_result_paths", []))
    iteration["status"] = "results_collected" if len(result_paths) >= expected_count else "waiting_for_host"
    update_iteration(loop_state, iteration)
    loop_state["loop_status"] = iteration["status"]
    loop_state["next_action"] = "evaluate-loop-iteration" if iteration["status"] == "results_collected" else "host_delegate_loop_workers"
    save_loop_state(state_path, state, loop_state)
    return {
        "status": "loop_result_ingested",
        "iteration_id": iteration_id,
        "work_unit_id": work_unit_id,
        "result_path": str(stored),
        "collected": len(result_paths),
        "expected": expected_count,
        "verified_completion": False,
        "next_action": loop_state["next_action"],
    }


def iteration_artifacts(iteration: dict[str, Any], state: dict[str, Any], loop_state: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    findings: dict[str, dict[str, Any]] = {}
    dedupe_groups: dict[str, list[str]] = {}
    out_of_scope: list[str] = []
    insufficient: list[str] = []
    evidence_items: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    for result_path in string_list(iteration.get("result_paths")):
        result = load_json(Path(result_path))
        for finding in as_list(result.get("findings")):
            if not isinstance(finding, dict):
                continue
            finding_id = str(finding.get("finding_id") or f"finding-{short_hash(finding, 10)}")
            findings[finding_id] = finding
            dedupe_groups.setdefault(str(finding.get("dedupe_key") or finding_dedupe_key(finding)), []).append(finding_id)
            if finding.get("status") == "out_of_scope" or finding.get("out_of_scope_paths"):
                out_of_scope.append(finding_id)
            if finding.get("evidence_status") in {"missing", "insufficient"} or finding.get("status") == "insufficient_evidence":
                insufficient.append(finding_id)
            for link in string_list(finding.get("evidence_links")):
                evidence_items.append(evidence_item("worker", str(finding.get("work_unit_id") or result.get("work_unit_id") or ""), finding_id, link, str(finding.get("severity") or "info")))
            for source_ref in string_list(finding.get("source_refs")):
                evidence_items.append(evidence_item("worker", str(finding.get("work_unit_id") or result.get("work_unit_id") or ""), finding_id, source_ref, str(finding.get("severity") or "info"), source_ref=True))
            if finding.get("status") in CONFLICT_STATUSES:
                conflicts.append(
                    {
                        "finding_id": finding_id,
                        "verifier_id": "",
                        "status": finding.get("status"),
                        "summary": finding.get("summary", ""),
                        "required_followup": [],
                    }
                )
    finding_index = {
        "workflow_id": state["workflow_id"],
        "iteration_id": iteration.get("iteration_id", ""),
        "findings": findings,
        "dedupe_groups": dedupe_groups,
        "out_of_scope_findings": out_of_scope,
        "insufficient_evidence_findings": insufficient,
    }
    evidence_ledger = {
        "workflow_id": state["workflow_id"],
        "iteration_id": iteration.get("iteration_id", ""),
        "evidence_items": evidence_items,
        "raw_evidence_policy": "artifact-root-only",
    }
    conflict_matrix = {
        "workflow_id": state["workflow_id"],
        "iteration_id": iteration.get("iteration_id", ""),
        "conflicts": conflicts,
    }
    return finding_index, evidence_ledger, conflict_matrix


def result_state_delta_summaries(result: dict[str, Any]) -> list[str]:
    summaries: list[str] = []
    for item in as_list(result.get("state_delta")):
        if isinstance(item, dict):
            summaries.append(str(item.get("summary") or item.get("path") or item.get("description") or short_hash(item, 10)))
        else:
            summaries.append(str(item))
    return unique_strings(summaries)


def evidence_fingerprint(iteration: dict[str, Any]) -> str:
    material: dict[str, Any] = {
        "result_paths": sorted(Path(path).name for path in string_list(iteration.get("result_paths"))),
        "finding_ids": [],
        "evidence_links": [],
        "source_refs": [],
        "state_delta": [],
        "statuses": [],
    }
    for result_path in sorted(string_list(iteration.get("result_paths"))):
        result = load_json(Path(result_path))
        material["statuses"].append(str(result.get("status") or ""))
        material["evidence_links"].extend(string_list(result.get("evidence_links")))
        material["source_refs"].extend(string_list(result.get("source_refs")))
        material["state_delta"].extend(result_state_delta_summaries(result))
        for finding in as_list(result.get("findings")):
            if isinstance(finding, dict):
                material["finding_ids"].append(str(finding.get("finding_id") or ""))
                material["evidence_links"].extend(string_list(finding.get("evidence_links")))
                material["source_refs"].extend(string_list(finding.get("source_refs")))
    for key in ("finding_ids", "evidence_links", "source_refs", "state_delta", "statuses"):
        material[key] = sorted(unique_strings([str(item) for item in material[key] if str(item)]))
    return short_hash(material, 24)


def result_has_stop_evidence(result: dict[str, Any]) -> bool:
    return worker_result_has_evidence(result) or state_delta_has_evidence_pointer(result)

def iteration_evaluation_markdown(payload: dict[str, Any]) -> str:
    return (
        "# Loop Iteration Evaluation\n\n"
        f"- workflow_id: {payload.get('workflow_id', '')}\n"
        f"- iteration_id: {payload.get('iteration_id', '')}\n"
        f"- decision: {payload.get('decision', '')}\n"
        f"- decision_reason: {payload.get('decision_reason', '')}\n"
        f"- finding_count: {payload.get('finding_count', 0)}\n"
        f"- evidence_item_count: {payload.get('evidence_item_count', 0)}\n"
        f"- conflict_count: {payload.get('conflict_count', 0)}\n"
        f"- next_action: {payload.get('next_action', '')}\n"
        "- raw_evidence_policy: artifact-root-only\n\n"
        "This evaluation is context-safe and does not include raw loop results.\n"
    )


def evaluate_loop_iteration(state_path: Path, iteration_id: str) -> dict[str, Any]:
    state = load_state(state_path)
    loop_state = load_loop_state(state)
    iteration = find_iteration(loop_state, iteration_id)
    if iteration is None:
        return {"status": "FAIL", "error_code": "unknown_iteration", "message": iteration_id, "recoverability": "plan-next-iteration"}
    root = Path(state["workflow_root"]) / "loop" / iteration_id
    result_paths = string_list(iteration.get("result_paths"))
    finding_index, evidence_ledger, conflict_matrix = iteration_artifacts(iteration, state, loop_state)
    finding_index_path = root / "iteration_finding_index.json"
    evidence_ledger_path = root / "iteration_evidence_ledger.json"
    conflict_matrix_path = root / "iteration_conflict_matrix.json"
    write_json(finding_index_path, finding_index)
    write_json(evidence_ledger_path, evidence_ledger)
    write_json(conflict_matrix_path, conflict_matrix)
    stop_signal = False
    stop_signal_with_evidence = False
    result_statuses: list[str] = []
    for result_path in result_paths:
        result = load_json(Path(result_path))
        result_statuses.append(str(result.get("status") or ""))
        current_stop_signal = (
            bool(result.get("stop_signal"))
            or bool(result.get("loop_stop_requested"))
            or normalize_text(result.get("decision")) == "stop"
            or normalize_text(result.get("status")) == "stop_condition_met"
        )
        stop_signal = stop_signal or current_stop_signal
        stop_signal_with_evidence = stop_signal_with_evidence or (current_stop_signal and result_has_stop_evidence(result))
    max_iterations = int(loop_state.get("max_iterations") or 1)
    current = int(iteration.get("iteration_index") or loop_state.get("current_iteration") or 0)
    fingerprint = evidence_fingerprint(iteration) if result_paths else ""
    previous_fingerprint = str(loop_state.get("last_evidence_fingerprint") or "")
    no_progress_policy = loop_state.get("loop_policy", {}).get("no_progress_policy") if isinstance(loop_state.get("loop_policy"), dict) else {}
    if not isinstance(no_progress_policy, dict):
        no_progress_policy = {}
    no_progress_enabled = bool(no_progress_policy.get("enabled", True))
    no_progress_window = max(1, int(no_progress_policy.get("window") or 2))
    if fingerprint and fingerprint == previous_fingerprint:
        no_progress_count = int(loop_state.get("no_progress_count") or 0) + 1
    else:
        no_progress_count = 0
    if not result_paths:
        decision = "unverified"
        reason = "no loop iteration results were ingested"
        next_action = "operator-review"
        stop_status = "blocked"
    elif conflict_matrix.get("conflicts") or finding_index.get("out_of_scope_findings"):
        decision = "blocked"
        reason = "iteration has conflict or out_of_scope findings"
        next_action = "operator-review"
        stop_status = "blocked"
    elif stop_signal and not stop_signal_with_evidence:
        decision = "blocked"
        reason = "worker stop signal is advisory and lacks required evidence"
        next_action = "operator-review"
        stop_status = "blocked"
    elif no_progress_enabled and no_progress_count >= no_progress_window:
        decision = "blocked"
        reason = f"no new evidence for {no_progress_count} consecutive iterations"
        next_action = "operator-review"
        stop_status = "blocked"
    elif stop_signal_with_evidence:
        decision = "stop"
        reason = "iteration result reported advisory stop signal with evidence"
        next_action = "synthesize-loop"
        stop_status = "stop"
    elif current >= max_iterations:
        decision = "max_iterations"
        reason = "maximum iteration count reached"
        next_action = "synthesize-loop"
        stop_status = "max_iterations"
    else:
        decision = "continue"
        reason = "stop condition not met"
        next_action = "plan-next-iteration"
        stop_status = "continue"
    summary_path = root / "iteration_summary.json"
    payload = {
        "status": "loop_iteration_evaluated",
        "workflow_id": state["workflow_id"],
        "run_id": state["run_id"],
        "iteration_id": iteration_id,
        "iteration_index": current,
        "decision": decision,
        "decision_reason": reason,
        "result_statuses": result_statuses,
        "finding_count": len(finding_index.get("findings", {})),
        "evidence_item_count": len(evidence_ledger.get("evidence_items", [])),
        "conflict_count": len(conflict_matrix.get("conflicts", [])),
        "evidence_fingerprint": fingerprint,
        "no_progress_count": no_progress_count,
        "worker_stop_signal_is_advisory": True,
        "finding_index_path": str(finding_index_path),
        "evidence_ledger_path": str(evidence_ledger_path),
        "conflict_matrix_path": str(conflict_matrix_path),
        "synthesis_path": str(summary_path),
        "next_action": next_action,
        "raw_evidence_policy": "artifact-root-only",
    }
    evaluation_path = root / "iteration_evaluation.json"
    evaluation_md_path = root / "iteration_evaluation.md"
    write_json(summary_path, payload)
    write_json(evaluation_path, payload)
    write_text(evaluation_md_path, iteration_evaluation_markdown(payload))
    iteration["finding_index_path"] = str(finding_index_path)
    iteration["evidence_ledger_path"] = str(evidence_ledger_path)
    iteration["conflict_matrix_path"] = str(conflict_matrix_path)
    iteration["synthesis_path"] = str(summary_path)
    iteration["iteration_evaluation_path"] = str(evaluation_path)
    iteration["iteration_evaluation_md_path"] = str(evaluation_md_path)
    iteration["status"] = "evaluated"
    iteration["decision"] = decision
    iteration["decision_reason"] = reason
    update_iteration(loop_state, iteration)
    loop_state["loop_status"] = "stop_condition_met" if decision == "stop" else "max_iterations_reached" if decision == "max_iterations" else "blocked" if decision in {"blocked", "unverified"} else "iteration_planned"
    loop_state["stop_condition_status"] = stop_status
    loop_state["next_action"] = next_action
    if fingerprint:
        loop_state["last_evidence_fingerprint"] = fingerprint
    loop_state["no_progress_count"] = no_progress_count
    if decision == "blocked":
        loop_state["blocking_reasons"] = unique_strings(string_list(loop_state.get("blocking_reasons")) + [reason])
    save_loop_state(state_path, state, loop_state)
    return payload


def loop_wait_plan_markdown(payload: dict[str, Any]) -> str:
    return (
        "# Loop Wait Plan\n\n"
        f"- workflow_id: {payload.get('workflow_id', '')}\n"
        f"- run_id: {payload.get('run_id', '')}\n"
        f"- iteration_id: {payload.get('iteration_id', '')}\n"
        f"- status: {payload.get('status', '')}\n"
        f"- wait_mode: {payload.get('wait_mode', '')}\n"
        f"- effective_interval_seconds: {payload.get('effective_interval_seconds', 0)}\n"
        f"- next_check_after: {payload.get('next_check_after', '')}\n"
        f"- recommended_next_action: {payload.get('recommended_next_action', '')}\n"
        "- execution_claim: not_executed\n"
        "- raw_evidence_policy: artifact-root-only\n\n"
        "This wait plan is an instruction packet only. It does not sleep, poll, run a daemon or call external systems.\n"
    )


def latest_iteration_id(loop_state: dict[str, Any]) -> str:
    latest = loop_state.get("iterations", [])[-1] if loop_state.get("iterations") else {}
    return str(latest.get("iteration_id") or "")


def plan_loop_wait(state_path: Path, iteration_id: str = "") -> dict[str, Any]:
    state = load_state(state_path)
    loop_state = load_loop_state(state)
    if not loop_state:
        return {"status": "loop_wait_blocked", "error_code": "loop_not_initialized", "next_action": "initialize-loop"}
    policy = loop_state.get("loop_policy") if isinstance(loop_state.get("loop_policy"), dict) else {}
    wait_policy = dict(policy.get("wait_policy") or {})
    mode = str(wait_policy.get("mode") or "none")
    if mode not in SUPPORTED_WAIT_MODES:
        return {
            "status": "loop_wait_blocked",
            "error_code": "unsupported_wait_mode",
            "message": f"Unsupported wait_policy.mode: {mode}",
            "next_action": "operator-review",
        }
    interval, interval_error = non_negative_int(wait_policy.get("interval_seconds", 0), "wait_interval_seconds")
    if interval_error:
        return {
            "status": "loop_wait_blocked",
            "error_code": interval_error,
            "message": "wait_policy.interval_seconds must be a non-negative integer",
            "next_action": "operator-review",
        }
    max_wait, max_wait_error = non_negative_int(wait_policy.get("max_wait_seconds", 0), "max_wait_seconds")
    if max_wait_error:
        return {
            "status": "loop_wait_blocked",
            "error_code": max_wait_error,
            "message": "wait_policy.max_wait_seconds must be a non-negative integer",
            "next_action": "operator-review",
        }
    effective_interval = min(interval, max_wait) if max_wait > 0 and interval > max_wait else interval
    selected_iteration_id = iteration_id or latest_iteration_id(loop_state)
    root = Path(state["workflow_root"]) / "loop"
    if selected_iteration_id:
        root = root / selected_iteration_id
    if mode == "none":
        payload = {
            "status": "loop_wait_not_required",
            "workflow_id": state["workflow_id"],
            "run_id": state["run_id"],
            "iteration_id": selected_iteration_id,
            "wait_mode": mode,
            "interval_seconds": interval,
            "max_wait_seconds": max_wait,
            "effective_interval_seconds": 0,
            "next_check_after": "",
            "watch_targets": [],
            "wake_when": [],
            "monitor_artifact": "",
            "raw_evidence_policy": "artifact-root-only",
            "execution_claim": "not_executed",
            "recommended_next_action": "export-loop-delegation",
        }
    else:
        next_check_after = ""
        if effective_interval:
            next_check_after = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + effective_interval))
        payload = {
            "status": "loop_wait_planned",
            "workflow_id": state["workflow_id"],
            "run_id": state["run_id"],
            "iteration_id": selected_iteration_id,
            "wait_mode": mode,
            "interval_seconds": interval,
            "max_wait_seconds": max_wait,
            "effective_interval_seconds": effective_interval,
            "next_check_after": next_check_after,
            "watch_targets": string_list(wait_policy.get("watch_targets")),
            "wake_when": string_list(wait_policy.get("wake_when")),
            "monitor_artifact": str(wait_policy.get("monitor_artifact") or ""),
            "raw_evidence_policy": "artifact-root-only",
            "execution_claim": "not_executed",
            "recommended_next_action": "host_check_external_state" if mode != "event_or_poll" else "ingest-loop-event",
        }
    json_path = root / "loop_wait_plan.json"
    md_path = root / "loop_wait_plan.md"
    payload["loop_wait_plan_path"] = str(json_path)
    payload["loop_wait_plan_md_path"] = str(md_path)
    write_json(json_path, payload)
    write_text(md_path, loop_wait_plan_markdown(payload))
    wait_state = dict(loop_state.get("wait_state") or {})
    wait_state.update(
        {
            "wait_status": "not_required" if payload["status"] == "loop_wait_not_required" else "planned",
            "wait_policy": wait_policy,
            "next_check_after": payload["next_check_after"],
            "event_cursor": str(wait_policy.get("event_cursor") or wait_state.get("event_cursor") or ""),
            "monitor_artifact": payload["monitor_artifact"],
            "interval_seconds": payload["interval_seconds"],
            "max_wait_seconds": payload["max_wait_seconds"],
            "effective_interval_seconds": payload["effective_interval_seconds"],
            "last_observed_event_count": int(wait_state.get("last_observed_event_count") or 0),
            "loop_wait_plan_path": str(json_path),
            "loop_wait_plan_md_path": str(md_path),
        }
    )
    loop_state["wait_state"] = wait_state
    loop_state["loop_status"] = "waiting_for_event" if mode == "event_or_poll" and payload["status"] == "loop_wait_planned" else loop_state.get("loop_status", "")
    loop_state["next_action"] = payload["recommended_next_action"]
    save_loop_state(state_path, state, loop_state)
    return payload

def validate_loop_event(event: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    for field in ("event_id", "event_type", "source", "summary", "artifact_links", "created_at"):
        if field not in event:
            errors.append(f"missing {field}")
    event_type = str(event.get("event_type") or "")
    if event_type not in LOOP_EVENT_TYPES:
        errors.append("event_type must be supported")
    artifact_links = event.get("artifact_links")
    valid_artifact_links: list[str] = []
    if "artifact_links" in event and not isinstance(artifact_links, list):
        errors.append("artifact_links must be list")
    elif isinstance(artifact_links, list):
        for index, link in enumerate(artifact_links):
            if not isinstance(link, str):
                errors.append(f"artifact_links[{index}] must be string")
                continue
            if len(link) > 2048:
                errors.append(f"artifact_links[{index}] must be <= 2048 chars")
            if "\n" in link or "\r" in link:
                errors.append(f"artifact_links[{index}] must not contain newlines")
            if link:
                valid_artifact_links.append(link)
    if event_type in LOOP_EVENT_TYPES_REQUIRING_ARTIFACT_LINKS and not valid_artifact_links:
        errors.append(f"{event_type} event requires artifact_links")
    return errors


def ingest_loop_event(state_path: Path, event_path: Path) -> dict[str, Any]:
    state = load_state(state_path)
    loop_state = load_loop_state(state)
    if not loop_state:
        return {"status": "FAIL", "error_code": "loop_not_initialized", "message": "initialize loop before ingesting events", "recoverability": "initialize-loop"}
    event = load_json(event_path)
    if not isinstance(event, dict):
        return {"status": "FAIL", "error_code": "invalid_loop_event", "message": "event must be object", "recoverability": "fix-event"}
    errors = validate_loop_event(event)
    if errors:
        return {"status": "FAIL", "error_code": "invalid_loop_event", "validation_errors": errors, "recoverability": "fix-event"}
    root = Path(state["workflow_root"]) / "loop" / "events"
    event_id = str(event.get("event_id") or "event")
    stored = root / f"{safe_filename(event_id)}.json"
    if stored.exists():
        existing = load_json(stored)
        if isinstance(existing, dict) and equivalent_loop_events(existing, event):
            return {
                "status": "loop_event_duplicate",
                "event_id": event_id,
                "event_path": str(stored),
                "workflow_done": False,
                "next_action": str(loop_state.get("next_action") or ""),
                "raw_evidence_policy": "artifact-root-only",
                "execution_claim": "not_executed",
            }
        return {
            "status": "FAIL",
            "error_code": "loop_event_id_conflict",
            "message": f"Different loop event content already exists for event_id={event_id}",
            "recoverability": "use-unique-event-id",
        }
    event = dict(event)
    event["raw_evidence_policy"] = "artifact-root-only"
    event["workflow_done"] = False
    write_json(stored, event)
    wait_state = dict(loop_state.get("wait_state") or {})
    previous_count = int(wait_state.get("last_observed_event_count") or 0)
    wait_state.update(
        {
            "wait_status": "event_received",
            "event_cursor": event_id,
            "last_observed_event_count": previous_count + 1,
            "latest_event_path": str(stored),
        }
    )
    latest = find_iteration(loop_state, latest_iteration_id(loop_state)) if latest_iteration_id(loop_state) else None
    next_action = "evaluate-loop-iteration" if latest and latest.get("result_paths") else "plan-next-iteration"
    loop_state["wait_state"] = wait_state
    loop_state["loop_status"] = "event_received"
    loop_state["next_action"] = next_action
    save_loop_state(state_path, state, loop_state)
    return {
        "status": "loop_event_ingested",
        "workflow_id": state["workflow_id"],
        "run_id": state["run_id"],
        "event_id": event_id,
        "event_type": event.get("event_type", ""),
        "event_path": str(stored),
        "workflow_done": False,
        "next_action": next_action,
        "raw_evidence_policy": "artifact-root-only",
        "execution_claim": "not_executed",
    }

def _loop_status_payload_from_state(state: dict[str, Any]) -> dict[str, Any]:
    loop_state = load_loop_state(state)
    if not loop_state:
        return {
            "status": "loop_status",
            "workflow_id": state.get("workflow_id", ""),
            "run_id": state.get("run_id", ""),
            "loop_status": "not_initialized",
            "current_iteration": 0,
            "max_iterations": int((state.get("loop_policy") or {}).get("max_iterations") or 0),
            "latest_iteration": "",
            "latest_decision": "",
            "pending_results": [],
            "wait_state": {},
            "next_action": "initialize-loop",
            "loop_state_path": "",
        }
    latest = loop_state.get("iterations", [])[-1] if loop_state.get("iterations") else {}
    pending_results: list[str] = []
    if latest:
        collected = {Path(path).name for path in string_list(latest.get("result_paths"))}
        for expected in string_list(latest.get("expected_result_paths")):
            if Path(expected).name not in collected:
                pending_results.append(expected)
    return {
        "status": "loop_status",
        "workflow_id": state.get("workflow_id", ""),
        "run_id": state.get("run_id", ""),
        "loop_status": loop_state.get("loop_status", ""),
        "current_iteration": loop_state.get("current_iteration", 0),
        "max_iterations": loop_state.get("max_iterations", 0),
        "latest_iteration": latest.get("iteration_id", ""),
        "latest_decision": latest.get("decision", ""),
        "pending_results": pending_results,
        "wait_state": loop_state.get("wait_state", {}),
        "no_progress_count": loop_state.get("no_progress_count", 0),
        "next_action": loop_state.get("next_action", ""),
        "loop_state_path": state.get("loop_state_path", ""),
    }


def loop_status_payload(state_path: Path) -> dict[str, Any]:
    return _loop_status_payload_from_state(load_state(state_path))


def loop_summary_markdown(payload: dict[str, Any]) -> str:
    decision_rows = "\n".join(
        f"| {md_cell(item.get('iteration_id'))} | {md_cell(item.get('decision'))} | {md_cell(item.get('status'))} | {md_cell(item.get('decision_reason'))} |"
        for item in payload.get("decisions", [])
    ) or "| - | - | - | - |"
    return (
        "# Loop Summary\n\n"
        f"- workflow_id: {payload.get('workflow_id', '')}\n"
        f"- iteration_count: {payload.get('iteration_count', 0)}\n"
        f"- stop_condition_status: {payload.get('stop_condition_status', '')}\n"
        f"- completion_decision_candidate: {payload.get('completion_decision_candidate', '')}\n"
        "- loop_stop_is_workflow_done: false\n"
        "- verification_gate_required_for_done: true\n"
        "- raw_evidence_policy: artifact-root-only\n\n"
        "| iteration_id | decision | status | reason |\n"
        "|---|---|---|---|\n"
        f"{decision_rows}\n\n"
        "Loop summary is context-safe and links artifacts only; it does not include raw loop results.\n"
    )


def synthesize_loop(state_path: Path) -> dict[str, Any]:
    state = load_state(state_path)
    loop_state = load_loop_state(state)
    root = Path(state["workflow_root"])
    decisions = [
        {
            "iteration_id": item.get("iteration_id", ""),
            "iteration_index": item.get("iteration_index", 0),
            "status": item.get("status", ""),
            "decision": item.get("decision", ""),
            "decision_reason": item.get("decision_reason", ""),
            "finding_index_path": item.get("finding_index_path", ""),
            "evidence_ledger_path": item.get("evidence_ledger_path", ""),
            "conflict_matrix_path": item.get("conflict_matrix_path", ""),
        }
        for item in loop_state.get("iterations", [])
    ]
    blocking = string_list(loop_state.get("blocking_reasons"))
    latest_decision = decisions[-1]["decision"] if decisions else ""
    if not decisions:
        candidate = "unverified"
    elif latest_decision == "blocked" or blocking:
        candidate = "blocked"
    elif latest_decision in {"stop", "max_iterations", "continue"}:
        candidate = "partial"
    else:
        candidate = "unverified"
    payload = {
        "status": "loop_synthesized",
        "workflow_id": state["workflow_id"],
        "run_id": state["run_id"],
        "iteration_count": len(decisions),
        "decisions": decisions,
        "stop_condition_status": loop_state.get("stop_condition_status", "not_evaluated"),
        "blocking_reasons": blocking,
        "evidence_ledger_paths": [item["evidence_ledger_path"] for item in decisions if item.get("evidence_ledger_path")],
        "finding_index_paths": [item["finding_index_path"] for item in decisions if item.get("finding_index_path")],
        "completion_decision_candidate": candidate,
        "verification_gate_required_for_done": True,
        "loop_stop_is_workflow_done": False,
        "raw_evidence_policy": "artifact-root-only",
    }
    json_path = root / "loop_summary.json"
    md_path = root / "loop_summary.md"
    write_json(json_path, payload)
    write_text(md_path, loop_summary_markdown(payload))
    loop_state["loop_status"] = "closed"
    loop_state["next_action"] = "verification_gate_or_closeout"
    save_loop_state(state_path, state, loop_state)
    state = load_state(state_path)
    state["loop_summary_path"] = str(json_path)
    state["loop_summary_md_path"] = str(md_path)
    state["completion_decision"] = candidate
    save_state(state_path, state)
    return {**payload, "loop_summary_path": str(json_path), "loop_summary_md_path": str(md_path)}


def orchestrator_command(command: str, state_path: Path, result_path: Path | None = None) -> str:
    parts = [
        "python3",
        "wuyong-workflow-runtime/scripts/workflow_orchestrator.py",
        command,
        "--workflow-state",
        str(state_path),
    ]
    if result_path is not None:
        flag = "--result" if "ingest" in command else "--verification-result"
        parts.extend([flag, str(result_path)])
    parts.extend(["--format", "json"])
    return " ".join(shlex.quote(part) for part in parts)


def load_verifier_targets(state: dict[str, Any]) -> dict[str, dict[str, Any]]:
    path_text = str(state.get("verifier_targets_path") or "")
    if not path_text or not Path(path_text).exists():
        return {}
    payload = load_json(Path(path_text))
    targets: dict[str, dict[str, Any]] = {}
    for target in as_list(payload.get("targets")):
        if isinstance(target, dict) and target.get("verifier_id"):
            targets[str(target["verifier_id"])] = target
    return targets


ASSIGNMENT_TERMINAL_EVENTS = {"completed", "failed", "closed", "cancelled", "cleaned", "stale"}
ASSIGNMENT_SLOT_RELEASE_EVENTS = {"completed", "failed", "closed", "cancelled", "cleaned"}


def worker_assignment_records(state: dict[str, Any]) -> list[dict[str, Any]]:
    assignments = state.get("worker_assignments", {})
    if not isinstance(assignments, dict):
        return []
    return [item for item in assignments.values() if isinstance(item, dict)]


def latest_worker_assignments_by_unit(state: dict[str, Any]) -> dict[str, dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for assignment in worker_assignment_records(state):
        work_unit_id = str(assignment.get("work_unit_id") or "")
        if not work_unit_id:
            continue
        sequence = int(assignment.get("sequence") or 0)
        if work_unit_id not in latest or sequence >= int(latest[work_unit_id].get("sequence") or 0):
            latest[work_unit_id] = assignment
    return latest


def inflight_worker_assignments(state: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        assignment
        for assignment in latest_worker_assignments_by_unit(state).values()
        if str(assignment.get("status") or "") == "inflight" and not assignment.get("result_ingested")
    ]


def stale_worker_assignments(state: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        assignment
        for assignment in latest_worker_assignments_by_unit(state).values()
        if str(assignment.get("status") or "") == "stale" and not assignment.get("result_ingested")
    ]


def slot_occupying_worker_assignments(state: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        assignment
        for assignment in latest_worker_assignments_by_unit(state).values()
        if str(assignment.get("status") or "") in {"inflight", "stale"} and not assignment.get("result_ingested")
    ]


def real_agent_identity_values(item: dict[str, Any] | None) -> set[str]:
    if not isinstance(item, dict):
        return set()
    return {
        str(value).strip()
        for value in (item.get("runtime_agent_id"), item.get("spawn_call_id"))
        if str(value or "").strip()
    }


def assignment_agent_identity_mismatch(assignment: dict[str, Any], result: dict[str, Any]) -> bool:
    return any(
        str(assignment.get(field) or "").strip()
        != str(result.get(field) or "").strip()
        for field in ("runtime_agent_id", "spawn_call_id")
    )


def assignment_blocks_redispatch(assignment: dict[str, Any] | None) -> bool:
    if not assignment:
        return False
    status = str(assignment.get("status") or "")
    if assignment.get("result_ingested"):
        return True
    if status in {"inflight", "completed", "stale"}:
        return True
    return status in ASSIGNMENT_TERMINAL_EVENTS and not bool(assignment.get("requeue_allowed"))


def assignment_bound_worker_prompt(base_prompt_path: str, binding: dict[str, Any]) -> str:
    base = Path(base_prompt_path)
    assignment_id = str(binding.get("assignment_id") or "")
    bound = base.with_name(f"{base.stem}--{safe_filename(assignment_id)}{base.suffix}")
    contract = (
        "\n## Foundation Assignment Contract\n"
        f"run_id: {binding.get('run_id', '')}\n"
        f"spawn_request_id: {binding.get('spawn_request_id', '')}\n"
        f"assignment_id: {assignment_id}\n"
        f"work_unit_id: {binding.get('work_unit_id', '')}\n"
        f"result_reference: {binding.get('result_reference', '')}\n"
        "Return these exact five binding fields in worker-result JSON. Also return exactly one of runtime_agent_id or spawn_call_id as real host delegation evidence. "
        "assignment_id provides per-dispatch uniqueness only; it is not agent identity.\n"
    )
    rendered = base.read_text(encoding="utf-8").rstrip() + "\n" + contract
    if not bound.exists() or bound.read_text(encoding="utf-8") != rendered:
        bound.write_text(rendered, encoding="utf-8")
    return str(bound)


def _record_worker_assignment_event_locked(
    state_path: Path,
    *,
    event: str,
    work_unit_id: str,
    assignment_id: str,
    runtime_agent_id: str = "",
    spawn_call_id: str = "",
    dispatch_method: str = "",
    requeue_allowed: bool = False,
) -> dict[str, Any]:
    state = load_state(state_path)
    event = str(event or "").strip().lower()
    assignment_id = str(assignment_id or "").strip()
    work_unit_id = str(work_unit_id or "").strip()
    if event not in ({"dispatched", "reattached"} | ASSIGNMENT_TERMINAL_EVENTS):
        return {"status": "FAIL", "error_code": "invalid_assignment_event", "message": event}
    if not assignment_id or not work_unit_id:
        return {"status": "FAIL", "error_code": "missing_assignment_identity", "message": "assignment_id and work_unit_id are required"}
    unit_ids = {str(unit.get("work_unit_id") or "") for unit in state.get("work_units", []) if isinstance(unit, dict)}
    if work_unit_id not in unit_ids:
        return {"status": "FAIL", "error_code": "unknown_work_unit", "message": work_unit_id}
    assignments = state.setdefault("worker_assignments", {})
    if not isinstance(assignments, dict):
        return {"status": "FAIL", "error_code": "invalid_assignment_ledger", "message": "worker_assignments must be an object"}
    existing = assignments.get(assignment_id)
    candidate_identity = {"runtime_agent_id": runtime_agent_id, "spawn_call_id": spawn_call_id}
    if bool(runtime_agent_id) == bool(spawn_call_id):
        return {
            "status": "FAIL",
            "error_code": "invalid_worker_result_identity",
            "message": "exactly one of runtime_agent_id or spawn_call_id is required",
            "recoverability": "report-one-real-agent-identity",
        }
    if event == "reattached":
        if not isinstance(existing, dict) or str(existing.get("work_unit_id") or "") != work_unit_id:
            return {"status": "FAIL", "error_code": "assignment_not_found", "message": assignment_id}
        if str(existing.get("status") or "") != "stale":
            return {"status": "FAIL", "error_code": "assignment_not_stale", "message": assignment_id}
        if not real_agent_identity_values(candidate_identity):
            return {"status": "FAIL", "error_code": "missing_agent_id", "message": "runtime_agent_id or spawn_call_id required for reattached assignment"}
        if assignment_agent_identity_mismatch(existing, candidate_identity):
            return {"status": "FAIL", "error_code": "assignment_agent_identity_mismatch", "message": assignment_id, "recoverability": "reattach-original-runtime-thread"}
        candidate_values = real_agent_identity_values(candidate_identity)
        for active in slot_occupying_worker_assignments(state):
            if str(active.get("assignment_id") or "") == assignment_id:
                continue
            if candidate_values & real_agent_identity_values(active):
                return {"status": "FAIL", "error_code": "runtime_agent_already_inflight", "message": sorted(candidate_values & real_agent_identity_values(active))[0]}
        if runtime_agent_id:
            existing["runtime_agent_id"] = runtime_agent_id
        if spawn_call_id:
            existing["spawn_call_id"] = spawn_call_id
        existing["status"] = "inflight"
        existing["terminal_at"] = 0
        existing["reattached_at"] = time.time()
        existing["requeue_allowed"] = False
        save_state(state_path, state)
        return {"status": "assignment_event_recorded", "idempotent": False, "slot_released": False, "assignment": existing, "next_action": "not-required"}
    if event == "dispatched":
        if work_unit_id in state.get("worker_results", {}):
            return {"status": "FAIL", "error_code": "work_unit_already_completed", "message": work_unit_id}
        unit_map = {
            str(unit.get("work_unit_id") or ""): unit
            for unit in state.get("work_units", [])
            if isinstance(unit, dict)
        }
        dispatch_ready, dispatch_reason = dispatch_unit_ready(state, unit_map.get(work_unit_id, {}), unit_map)
        if not dispatch_ready:
            return {
                "status": "FAIL",
                "error_code": "work_unit_not_independently_ready",
                "message": dispatch_reason,
                "recoverability": "wait-for-dependencies-or-conflicting-assignment",
            }
        foundation_requests = state.get("foundation_spawn_requests", {})
        foundation_request = (
            foundation_requests.get(work_unit_id)
            if isinstance(foundation_requests, dict)
            else None
        )
        if not isinstance(foundation_request, dict):
            return {
                "status": "FAIL",
                "error_code": "legacy_assignment_unbound" if isinstance(existing, dict) else "foundation_assignment_not_prepared",
                "message": assignment_id,
                "recoverability": "prepare-foundation-assignment-before-dispatch",
            }
        required_binding = ("run_id", "spawn_request_id", "assignment_id", "work_unit_id", "result_reference")
        missing_binding = [
            field for field in required_binding
            if not str(foundation_request.get(field) or "").strip()
        ]
        if missing_binding:
            return {
                "status": "FAIL",
                "error_code": "invalid_foundation_assignment",
                "message": ", ".join(missing_binding),
                "missing_fields": missing_binding,
                "recoverability": "replan-foundation-assignment",
            }
        if assignment_id != str(foundation_request.get("assignment_id") or ""):
            return {
                "status": "FAIL",
                "error_code": "unexpected_assignment_id",
                "message": f"expected={foundation_request.get('assignment_id', '')} actual={assignment_id}",
                "recoverability": "use-foundation-assignment-contract",
            }
        same_dispatch = False
        if isinstance(existing, dict):
            if not bool(existing.get("foundation_bound")):
                return {
                    "status": "FAIL",
                    "error_code": "legacy_assignment_unbound",
                    "message": assignment_id,
                    "recoverability": "prepare-a-new-foundation-assignment",
                }
            same_dispatch = (
                str(existing.get("work_unit_id") or "") == work_unit_id
                and str(existing.get("runtime_agent_id") or "") == str(runtime_agent_id or "")
                and str(existing.get("spawn_call_id") or "") == str(spawn_call_id or "")
            )
            if same_dispatch and str(existing.get("status") or "") == "stale":
                return {"status": "FAIL", "error_code": "stale_assignment_requires_reattached_event", "message": assignment_id}
            if not same_dispatch:
                return {"status": "FAIL", "error_code": "duplicate_assignment_id", "message": assignment_id}
        candidate_values = real_agent_identity_values(candidate_identity)
        for active in slot_occupying_worker_assignments(state):
            if str(active.get("assignment_id") or "") == assignment_id:
                continue
            shared_identity = candidate_values & real_agent_identity_values(active)
            if shared_identity:
                return {"status": "FAIL", "error_code": "runtime_agent_already_inflight", "message": sorted(shared_identity)[0]}
            if str(active.get("work_unit_id") or "") == work_unit_id:
                return {"status": "FAIL", "error_code": "work_unit_already_inflight", "message": work_unit_id}
        bind_args = [
            "spawn",
            "bind",
            "--run-id",
            str(foundation_request["run_id"]),
            "--spawn-request-id",
            str(foundation_request["spawn_request_id"]),
            "--assignment-id",
            assignment_id,
            "--work-unit-id",
            work_unit_id,
        ]
        if runtime_agent_id:
            bind_args.extend(["--runtime-agent-id", runtime_agent_id])
        else:
            bind_args.extend(["--spawn-call-id", spawn_call_id])
        foundation_bind = run_foundation(
            Path(state["foundation_ctl"]),
            Path(state["runtime_root"]),
            bind_args,
        )
        if foundation_bind.get("status") != "OK":
            return foundation_bind
        if same_dispatch:
            return {
                "status": "assignment_event_recorded",
                "idempotent": True,
                "assignment": existing,
                "foundation_bind": foundation_bind,
            }
        sequence = int(state.get("assignment_sequence") or 0) + 1
        state["assignment_sequence"] = sequence
        assignment = {
            "run_id": foundation_request["run_id"],
            "spawn_request_id": foundation_request["spawn_request_id"],
            "assignment_id": assignment_id,
            "sequence": sequence,
            "work_unit_id": work_unit_id,
            "result_reference": foundation_request["result_reference"],
            "foundation_bound": True,
            "dispatch_method": dispatch_method,
            "runtime_agent_id": runtime_agent_id,
            "spawn_call_id": spawn_call_id,
            "status": "inflight",
            "result_ingested": False,
            "requeue_allowed": False,
            "assigned_at": time.time(),
            "terminal_at": 0,
            "result_path": "",
        }
        assignments[assignment_id] = assignment
        save_state(state_path, state)
        return {
            "status": "assignment_event_recorded",
            "idempotent": False,
            "slot_released": False,
            "assignment": assignment,
            "foundation_bind": foundation_bind,
        }
    if not isinstance(existing, dict) or str(existing.get("work_unit_id") or "") != work_unit_id:
        return {"status": "FAIL", "error_code": "assignment_not_found", "message": assignment_id}
    if not real_agent_identity_values(candidate_identity):
        return {
            "status": "FAIL",
            "error_code": "missing_agent_id",
            "message": "runtime_agent_id or spawn_call_id required for terminal assignment event",
            "slot_released": False,
            "recoverability": "report-event-from-assigned-runtime-agent",
        }
    if assignment_agent_identity_mismatch(existing, candidate_identity):
        return {
            "status": "FAIL",
            "error_code": "assignment_agent_identity_mismatch",
            "message": assignment_id,
            "slot_released": False,
            "recoverability": "report-event-from-assigned-runtime-agent",
        }
    previous_status = str(existing.get("status") or "")
    if previous_status == event:
        return {
            "status": "assignment_event_recorded",
            "idempotent": True,
            "assignment": existing,
            "slot_released": False,
            "next_action": "cleanup-or-reattach" if event == "stale" else "not-required",
        }
    if previous_status == "stale" and event != "cleaned":
        return {
            "status": "FAIL",
            "error_code": "stale_assignment_requires_cleanup_or_reattach",
            "message": f"{previous_status}->{event}",
            "slot_released": False,
            "recoverability": "record-cleaned-or-reattach-original-runtime-thread",
        }
    if previous_status in ASSIGNMENT_SLOT_RELEASE_EVENTS:
        return {
            "status": "FAIL",
            "error_code": "invalid_assignment_transition",
            "message": f"{previous_status}->{event}",
            "slot_released": False,
            "recoverability": "prepare-a-new-assignment-after-explicit-requeue",
        }
    if previous_status not in {"inflight", "stale"}:
        return {
            "status": "FAIL",
            "error_code": "invalid_assignment_transition",
            "message": f"{previous_status}->{event}",
            "slot_released": False,
            "recoverability": "inspect-assignment-state",
        }
    slot_released = previous_status in {"inflight", "stale"} and event in ASSIGNMENT_SLOT_RELEASE_EVENTS
    existing["status"] = event
    existing["terminal_at"] = time.time()
    existing["requeue_allowed"] = bool(requeue_allowed and event in {"failed", "closed", "cancelled", "cleaned"})
    save_state(state_path, state)
    return {
        "status": "assignment_event_recorded",
        "idempotent": False,
        "assignment": existing,
        "slot_released": slot_released,
        "next_action": "cleanup-or-reattach" if event == "stale" else "not-required",
    }


def record_worker_assignment_event(
    state_path: Path,
    *,
    event: str,
    work_unit_id: str,
    assignment_id: str,
    runtime_agent_id: str = "",
    spawn_call_id: str = "",
    dispatch_method: str = "",
    requeue_allowed: bool = False,
) -> dict[str, Any]:
    try:
        with workflow_state_update_lock(state_path):
            return _record_worker_assignment_event_locked(
                state_path,
                event=event,
                work_unit_id=work_unit_id,
                assignment_id=assignment_id,
                runtime_agent_id=runtime_agent_id,
                spawn_call_id=spawn_call_id,
                dispatch_method=dispatch_method,
                requeue_allowed=requeue_allowed,
            )
    except TimeoutError as exc:
        return {
            "status": "FAIL",
            "error_code": "workflow_state_lock_timeout",
            "message": str(exc),
            "recoverability": "retry-assignment-event",
        }

def work_unit_dependencies(unit: dict[str, Any]) -> list[str]:
    return unique_strings(string_list(unit.get("depends_on")))


def work_unit_owned_paths(unit: dict[str, Any]) -> list[str]:
    raw = unit.get("owned_paths")
    if not isinstance(raw, list):
        raw = unit.get("write_paths")
    if not isinstance(raw, list):
        raw = unit.get("allowed_writes")
    result: list[str] = []
    for value in string_list(raw):
        normalized = posixpath.normpath(value.replace("\\", "/")).replace("\\", "/").casefold()
        normalized = normalized.lstrip("/").rstrip("/")
        if normalized in {"", ".", ".."} or normalized.startswith("../"):
            normalized = "*"
        if normalized not in result:
            result.append(normalized)
    resource_class = str(unit.get("resource_class") or "").strip().lower()
    if not result and resource_class in {"write_candidate", "integration", "control", "handoff", "release"}:
        return ["*"]
    return result


def foundation_owned_paths(unit: dict[str, Any]) -> list[str]:
    owned_paths = work_unit_owned_paths(unit)
    if not owned_paths and str(unit.get("resource_class") or "").strip().lower() == "readonly":
        # Foundation requires a non-empty ownership key even though readonly work
        # has no exclusive file ownership. Use a per-unit lease namespace so
        # overlapping reads do not become false write conflicts.
        return [f".workflow-readonly/{safe_filename(str(unit.get('work_unit_id') or 'unit'))}"]
    candidates = owned_paths or unique_strings(string_list(unit.get("allowed_paths")))
    if not candidates and str(unit.get("scope") or "").strip():
        candidates = [str(unit["scope"])]
    normalized: list[str] = []
    for value in candidates:
        candidate = posixpath.normpath(str(value).replace("\\", "/")).lstrip("/")
        if candidate in {"", ".", ".."} or candidate.startswith("../"):
            candidate = "*"
        if candidate not in normalized:
            normalized.append(candidate)
    if normalized:
        return normalized
    return [f".workflow-readonly/{safe_filename(str(unit.get('work_unit_id') or 'unit'))}"]


def foundation_acceptance(unit: dict[str, Any]) -> list[str]:
    acceptance = unique_strings(string_list(unit.get("acceptance")))
    if acceptance:
        return acceptance
    for field in ("expected_output", "verification_hint"):
        value = str(unit.get(field) or "").strip()
        if value:
            return [value]
    return ["Return a structured worker result with evidence links."]


def foundation_work_unit(unit: dict[str, Any]) -> dict[str, Any]:
    return {
        **unit,
        "work_unit_id": str(unit.get("work_unit_id") or ""),
        "owned_paths": foundation_owned_paths(unit),
        # Workflow Runtime admits a unit only after its original dependencies pass.
        "dependencies": [],
        "acceptance": foundation_acceptance(unit),
        "integration_owner": str(unit.get("integration_owner") or "workflow-orchestrator"),
    }


def ensure_foundation_spawn_requests(state: dict[str, Any]) -> dict[str, Any] | None:
    requests = state.setdefault("foundation_spawn_requests", {})
    if not isinstance(requests, dict):
        return {
            "status": "FAIL",
            "error_code": "invalid_foundation_spawn_request_ledger",
            "message": "foundation_spawn_requests must be an object",
            "recoverability": "repair-workflow-state",
        }
    units = {
        str(unit.get("work_unit_id") or ""): unit
        for unit in state.get("work_units", [])
        if isinstance(unit, dict) and str(unit.get("work_unit_id") or "")
    }
    latest_assignments = latest_worker_assignments_by_unit(state)
    selected: list[dict[str, Any]] = []
    for work_unit_id, unit in units.items():
        if work_unit_id in state.get("worker_results", {}):
            continue
        latest = latest_assignments.get(work_unit_id)
        if latest and bool(latest.get("requeue_allowed")) and not assignment_blocks_redispatch(latest):
            requests.pop(work_unit_id, None)
        if work_unit_id in requests or assignment_blocks_redispatch(latest):
            continue
        ready, _reason = dispatch_unit_ready(state, unit, units, selected)
        if ready:
            selected.append(unit)
    root = Path(state["workflow_root"])
    spawn_plan_path = root / "spawn-plan.json"
    if not selected:
        if not spawn_plan_path.exists():
            write_json(
                spawn_plan_path,
                {
                    "status": "planned",
                    "run_id": state["run_id"],
                    "driver": "host-mediated",
                    "delegation_evidence": False,
                    "spawn_requests": list(requests.values()),
                    "waiting_on_dependencies": [],
                },
            )
        return None
    adapted = [foundation_work_unit(unit) for unit in selected]
    foundation_units_path = root / "foundation-ready-work-units.json"
    write_json(foundation_units_path, {"work_units": adapted})
    spawn_plan = run_foundation(
        Path(state["foundation_ctl"]),
        Path(state["runtime_root"]),
        [
            "spawn",
            "plan",
            "--run-id",
            state["run_id"],
            "--work-units",
            str(foundation_units_path),
            "--driver",
            "host-mediated",
            "--host-capability",
            "available",
        ],
    )
    if spawn_plan.get("status") != "planned":
        return {
            "status": "FAIL",
            "error_code": "foundation_spawn_plan_failed",
            "message": str(spawn_plan.get("message") or spawn_plan.get("reason") or spawn_plan.get("status") or "unknown"),
            "recoverability": str(spawn_plan.get("recoverability") or "inspect-foundation-spawn-plan"),
            "foundation_result": spawn_plan,
        }
    planned_requests = spawn_plan.get("spawn_requests")
    if not isinstance(planned_requests, list):
        return {
            "status": "FAIL",
            "error_code": "invalid_foundation_spawn_plan",
            "message": "spawn_requests must be an array",
            "recoverability": "inspect-foundation-runtime",
        }
    planned_by_unit = {
        str(item.get("work_unit_id") or ""): item
        for item in planned_requests
        if isinstance(item, dict) and str(item.get("work_unit_id") or "")
    }
    expected_ids = {str(unit["work_unit_id"]) for unit in selected}
    if set(planned_by_unit) != expected_ids:
        return {
            "status": "FAIL",
            "error_code": "foundation_spawn_plan_binding_mismatch",
            "message": f"expected={sorted(expected_ids)} actual={sorted(planned_by_unit)}",
            "recoverability": "reconcile-foundation-spawn-plan",
        }
    for work_unit_id, request in planned_by_unit.items():
        request = dict(request)
        request["result_reference"] = str(
            root / "worker_results" / f"{safe_filename(work_unit_id)}.json"
        )
        request["foundation_authority"] = True
        requests[work_unit_id] = request
    write_json(spawn_plan_path, {**spawn_plan, "spawn_requests": list(requests.values())})
    return None


def delegation_scope_anchor(value: str) -> tuple[str, bool]:
    if not value or value == "*":
        return value, value == "*"
    anchor: list[str] = []
    for segment in value.split("/"):
        if any(token in segment for token in ("*", "?", "[")):
            return "/".join(anchor) or "*", True
        anchor.append(segment)
    return value, False


def delegation_paths_overlap(left: str, right: str) -> bool:
    left_anchor, left_glob = delegation_scope_anchor(left)
    right_anchor, right_glob = delegation_scope_anchor(right)
    if not left_anchor or not right_anchor:
        return False
    if left_anchor == "*" or right_anchor == "*":
        return True
    if (
        left_anchor == right_anchor
        or left_anchor.startswith(right_anchor + "/")
        or right_anchor.startswith(left_anchor + "/")
    ):
        return True
    if left_glob and right_anchor.startswith(left_anchor + "/"):
        return True
    if right_glob and left_anchor.startswith(right_anchor + "/"):
        return True
    return False


def work_units_conflict(left: dict[str, Any], right: dict[str, Any]) -> bool:
    return any(
        delegation_paths_overlap(left_path, right_path)
        for left_path in work_unit_owned_paths(left)
        for right_path in work_unit_owned_paths(right)
    )


def dispatch_unit_ready(
    state: dict[str, Any],
    unit: dict[str, Any],
    units: dict[str, dict[str, Any]],
    selected: list[dict[str, Any]] | None = None,
) -> tuple[bool, str]:
    work_unit_id = str(unit.get("work_unit_id") or "")
    dependencies = work_unit_dependencies(unit)
    known_ids = set(units)
    if work_unit_id in dependencies:
        return False, "self_dependency"
    unknown = [dependency for dependency in dependencies if dependency not in known_ids]
    if unknown:
        return False, "unknown_dependency:" + ",".join(unknown)
    missing: list[str] = []
    for dependency in dependencies:
        result = state.get("worker_results", {}).get(dependency)
        if isinstance(result, str) and result:
            try:
                result = load_json(Path(result))
            except (OSError, json.JSONDecodeError):
                result = None
        if (
            not isinstance(result, dict)
            or str(result.get("status") or "").strip().lower() != "done"
            or not worker_result_has_evidence(result)
        ):
            missing.append(dependency)
    if missing:
        return False, "dependency_not_satisfied:" + ",".join(missing)
    for assignment in slot_occupying_worker_assignments(state):
        active_id = str(assignment.get("work_unit_id") or "")
        active_unit = units.get(active_id, {})
        if active_id != work_unit_id and work_units_conflict(unit, active_unit):
            return False, "owned_path_conflict:" + active_id
    for candidate in selected or []:
        if work_units_conflict(unit, candidate):
            return False, "owned_path_conflict:" + str(candidate.get("work_unit_id") or "")
    return True, "ready"


def pending_worker_items(state: dict[str, Any], state_path: Path, incoming_dir: Path) -> list[dict[str, Any]]:
    prompts = state.get("worker_prompts", {})
    units = {unit["work_unit_id"]: unit for unit in state.get("work_units", [])}
    foundation_requests = state.get("foundation_spawn_requests", {})
    foundation_requests = foundation_requests if isinstance(foundation_requests, dict) else {}
    latest_assignments = latest_worker_assignments_by_unit(state)
    pending: list[dict[str, Any]] = []
    for work_unit_id, prompt_path in prompts.items():
        if work_unit_id in state.get("worker_results", {}):
            continue
        if assignment_blocks_redispatch(latest_assignments.get(work_unit_id)):
            continue
        unit = units.get(work_unit_id, {})
        ready, _reason = dispatch_unit_ready(state, unit, units, pending)
        if not ready:
            continue
        result_path = incoming_dir / "worker_results" / f"{safe_filename(work_unit_id)}.json"
        foundation_request = foundation_requests.get(work_unit_id)
        if not isinstance(foundation_request, dict):
            continue
        assignment_id = str(foundation_request.get("assignment_id") or "")
        if not assignment_id:
            continue
        bound_prompt_path = assignment_bound_worker_prompt(str(prompt_path), foundation_request)
        pending.append(
            {
                "run_id": foundation_request.get("run_id", ""),
                "spawn_request_id": foundation_request.get("spawn_request_id", ""),
                "assignment_id": assignment_id,
                "work_unit_id": work_unit_id,
                "result_reference": foundation_request.get("result_reference", ""),
                "role": unit.get("role", ""),
                "scope": unit.get("scope", ""),
                "dependencies": work_unit_dependencies(unit),
                "owned_paths": work_unit_owned_paths(unit),
                "ref_id": unit.get("ref_id", ""),
                "source_ref": unit.get("source_ref", ""),
                "ref_label": unit.get("ref_label", ""),
                "base_prompt_path": prompt_path,
                "prompt_path": bound_prompt_path,
                "assignment_contract": {
                    "run_id": foundation_request.get("run_id", ""),
                    "spawn_request_id": foundation_request.get("spawn_request_id", ""),
                    "assignment_id": assignment_id,
                    "work_unit_id": work_unit_id,
                    "result_reference": foundation_request.get("result_reference", ""),
                    "foundation_authority": True,
                    "prepared_before_dispatch": True,
                    "result_requires_real_agent_identity": True,
                    "real_agent_identity_fields": ["runtime_agent_id", "spawn_call_id"],
                },
                "result_destination_path": str(result_path),
                "ingest_command": orchestrator_command("ingest-worker-result", state_path, result_path),
                "assignment_event_command": f"python3 wuyong-workflow-runtime/scripts/workflow_orchestrator.py record-worker-assignment-event --workflow-state {shlex.quote(str(state_path))} --event dispatched --work-unit-id {shlex.quote(str(work_unit_id))} --assignment-id {shlex.quote(assignment_id)} --runtime-agent-id <runtime_agent_id> --dispatch-method <followup_task|spawn_agent> --format json",
            }
        )
    return pending


def awaiting_worker_result_items(state: dict[str, Any], state_path: Path, incoming_dir: Path) -> list[dict[str, Any]]:
    units = {unit["work_unit_id"]: unit for unit in state.get("work_units", [])}
    waiting: list[dict[str, Any]] = []
    for work_unit_id, assignment in latest_worker_assignments_by_unit(state).items():
        if work_unit_id in state.get("worker_results", {}) or assignment.get("result_ingested"):
            continue
        assignment_status = str(assignment.get("status") or "")
        if assignment_status not in {"inflight", "completed", "stale"}:
            continue
        unit = units.get(work_unit_id, {})
        result_path = incoming_dir / "worker_results" / f"{safe_filename(work_unit_id)}.json"
        waiting.append(
            {
                "run_id": assignment.get("run_id", ""),
                "spawn_request_id": assignment.get("spawn_request_id", ""),
                "assignment_id": assignment.get("assignment_id", ""),
                "assignment_status": assignment_status,
                "runtime_agent_id": assignment.get("runtime_agent_id", ""),
                "spawn_call_id": assignment.get("spawn_call_id", ""),
                "work_unit_id": work_unit_id,
                "result_reference": assignment.get("result_reference", ""),
                "role": unit.get("role", ""),
                "scope": unit.get("scope", ""),
                "result_destination_path": str(result_path),
                "ingest_command": orchestrator_command("ingest-worker-result", state_path, result_path),
            }
        )
    return waiting


def pending_verifier_items(state: dict[str, Any], state_path: Path, incoming_dir: Path) -> list[dict[str, Any]]:
    targets = load_verifier_targets(state)
    pending: list[dict[str, Any]] = []
    for verifier_id, prompt_path in state.get("verifier_prompts", {}).items():
        if verifier_id in state.get("verifier_results", {}):
            continue
        target = targets.get(verifier_id, {})
        result_path = incoming_dir / "verifier_results" / f"{safe_filename(verifier_id)}.json"
        pending.append(
            {
                "verifier_id": verifier_id,
                "target_finding_id": target.get("target_finding_id", ""),
                "target_work_unit_id": target.get("target_work_unit_id", ""),
                "prompt_path": prompt_path,
                "result_destination_path": str(result_path),
                "ingest_command": orchestrator_command("ingest-verifier-result", state_path, result_path),
            }
        )
    return pending


def result_intake_manifest_markdown(payload: dict[str, Any]) -> str:
    worker_rows = "\n".join(
        f"| {md_cell(item.get('work_unit_id'))} | {md_cell(item.get('result_destination_path'))} | {md_cell(item.get('ingest_command'))} |"
        for item in payload.get("pending_worker_results", [])
    ) or "| - | - | - |"
    verifier_rows = "\n".join(
        f"| {md_cell(item.get('verifier_id'))} | {md_cell(item.get('target_finding_id'))} | {md_cell(item.get('result_destination_path'))} | {md_cell(item.get('ingest_command'))} |"
        for item in payload.get("pending_verifier_results", [])
    ) or "| - | - | - | - |"
    worker_fields = "\n".join(f"- {field}" for field in payload.get("worker_required_fields", []))
    finding_fields = "\n".join(f"- {field}" for field in payload.get("worker_finding_required_fields", []))
    verifier_fields = "\n".join(f"- {field}" for field in payload.get("verifier_required_fields", []))
    ingest = payload.get("ingest_policy", {})
    return (
        "# Result Intake Manifest\n\n"
        f"- workflow_id: {payload.get('workflow_id', '')}\n"
        f"- run_id: {payload.get('run_id', '')}\n"
        f"- incoming_root: {payload.get('incoming_root', '')}\n"
        f"- worker_result_directory: {payload.get('worker_result_directory', '')}\n"
        f"- verifier_result_directory: {payload.get('verifier_result_directory', '')}\n"
        f"- raw_evidence_policy: {payload.get('raw_evidence_policy', 'artifact-root-only')}\n"
        "- verified_completion_from_cache_allowed: false\n\n"
        "## Worker Required Fields\n\n"
        f"{worker_fields}\n\n"
        "## Worker Finding Required Fields\n\n"
        f"{finding_fields}\n\n"
        "## Verifier Required Fields\n\n"
        f"{verifier_fields}\n\n"
        "## Pending Worker Results\n\n"
        "| work_unit_id | expected_result_path | ingest_command |\n"
        "|---|---|---|\n"
        f"{worker_rows}\n\n"
        "## Pending Verifier Results\n\n"
        "| verifier_id | target_finding_id | expected_result_path | ingest_command |\n"
        "|---|---|---|---|\n"
        f"{verifier_rows}\n\n"
        "## Ingest Command Templates\n\n"
        f"- worker_command: {ingest.get('worker_command', '')}\n"
        f"- verifier_command: {ingest.get('verifier_command', '')}\n\n"
        "## Policy\n\n"
        "- cache result keeps verified_completion=false.\n"
        "- raw evidence remains artifact-root-only.\n"
        "- role-only checklist is not evidence.\n"
        "- worker commit and worker push are forbidden.\n"
    )


def _result_intake_manifest_locked(
    state_path: Path,
    state: dict[str, Any],
    output: Path | None = None,
) -> dict[str, Any]:
    root = Path(state["workflow_root"])
    preparation_error = ensure_foundation_spawn_requests(state)
    if preparation_error:
        return preparation_error
    incoming_dir = root / "incoming"
    (incoming_dir / "worker_results").mkdir(parents=True, exist_ok=True)
    (incoming_dir / "verifier_results").mkdir(parents=True, exist_ok=True)
    skill_dir = Path(__file__).resolve().parents[1]
    pending_workers = pending_worker_items(state, state_path, incoming_dir)
    awaiting_workers = awaiting_worker_result_items(state, state_path, incoming_dir)
    pending_verifiers = pending_verifier_items(state, state_path, incoming_dir)
    path = output or root / "result_intake_manifest.json"
    md_path = path.with_suffix(".md")
    payload = {
        "status": "result_intake_manifest_ready",
        "workflow_id": state["workflow_id"],
        "run_id": state["run_id"],
        "workflow_state_path": str(state_path),
        "incoming_root": str(incoming_dir),
        "worker_result_directory": str(incoming_dir / "worker_results"),
        "verifier_result_directory": str(incoming_dir / "verifier_results"),
        "worker_result_template": str(skill_dir / "templates" / "worker-result.json"),
        "verifier_result_template": str(skill_dir / "templates" / "verifier-result.json"),
        "worker_required_fields": WORKER_RESULT_REQUIRED_FIELDS,
        "worker_finding_required_fields": WORKER_FINDING_REQUIRED_FIELDS,
        "verifier_required_fields": VERIFIER_RESULT_REQUIRED_FIELDS,
        "verifier_allowed_statuses": sorted(VERIFIER_STATUSES),
        "ready_worker_results": pending_workers,
        "pending_worker_results": [*awaiting_workers, *pending_workers],
        "pending_verifier_results": pending_verifiers,
        "ingest_policy": {
            "worker_command": orchestrator_command("ingest-worker-result", state_path, incoming_dir / "worker_results" / "<work_unit_id>.json"),
            "verifier_command": orchestrator_command("ingest-verifier-result", state_path, incoming_dir / "verifier_results" / "<verifier_id>.json"),
            "role_only_checklist_is_evidence": False,
            "worker_commit_allowed": False,
            "worker_push_allowed": False,
            "verified_completion_from_cache_allowed": False,
        },
        "raw_evidence_policy": "artifact-root-only",
        "result_intake_manifest_path": str(path),
        "result_intake_manifest_md_path": str(md_path),
    }
    write_json(path, payload)
    write_text(md_path, result_intake_manifest_markdown(payload))
    state["workflow_state_path"] = str(state_path)
    state["result_intake_manifest_path"] = str(path)
    state["result_intake_manifest_md_path"] = str(md_path)
    return payload


def result_intake_manifest(state_path: Path, output: Path | None = None) -> dict[str, Any]:
    try:
        with workflow_state_update_lock(state_path):
            state = load_state(state_path)
            payload = _result_intake_manifest_locked(state_path, state, output)
            if payload.get("status") == "FAIL":
                return payload
            save_state(state_path, state)
            return payload
    except TimeoutError as exc:
        return {
            "status": "FAIL",
            "error_code": "workflow_state_lock_timeout",
            "message": str(exc),
            "recoverability": "retry-result-intake-manifest-export",
        }


def host_refill_event_contract() -> dict[str, Any]:
    """Compatibility record for the retired event-driven refill policy."""

    return {
        "status": "retired",
        "strategy": "not-required",
        "enabled": False,
        "assignment_identity_required": True,
        "real_agent_identity_required": True,
        "contract_generator_invokes_collaboration_tools": False,
    }


def _workflow_status_payload_from_state(state_path: Path, state: dict[str, Any]) -> dict[str, Any]:
    incoming_dir = Path(state["workflow_root"]) / "incoming"
    pending_workers = pending_worker_items(state, state_path, incoming_dir)
    pending_verifiers = pending_verifier_items(state, state_path, incoming_dir)
    inflight_workers = inflight_worker_assignments(state)
    stale_workers = stale_worker_assignments(state)
    slot_occupying_workers = slot_occupying_worker_assignments(state)
    awaiting_workers = awaiting_worker_result_items(state, state_path, incoming_dir)
    workflow_status = str(state.get("status") or "unknown")
    audit_payload: dict[str, Any] = {}
    audit_path = state.get("workflow_audit_path")
    if audit_path and Path(audit_path).exists():
        audit_payload = load_json(Path(audit_path))
    loop_payload = _loop_status_payload_from_state(state) if state.get("loop_policy") else {}
    if workflow_status.startswith("closed_"):
        next_action = "none"
        waiting_for = "complete"
    elif loop_payload and loop_payload.get("loop_status") not in {"", "closed"}:
        next_action = str(loop_payload.get("next_action") or "inspect-loop")
        wait_state = loop_payload.get("wait_state") if isinstance(loop_payload.get("wait_state"), dict) else {}
        wait_policy = wait_state.get("wait_policy") if isinstance(wait_state.get("wait_policy"), dict) else {}
        wait_mode = str(wait_policy.get("mode") or "none")
        if next_action == "export-loop-delegation" and wait_mode != "none" and not wait_state.get("loop_wait_plan_path"):
            next_action = "plan-loop-wait"
        elif loop_payload.get("loop_status") == "waiting_for_event":
            next_action = "ingest-loop-event"
        waiting_for = {
            "initialize-loop": "loop_initialization",
            "plan-next-iteration": "loop_iteration_plan",
            "plan-loop-wait": "loop_wait_plan",
            "export-loop-delegation": "loop_delegation_packet",
            "host_delegate_loop_workers": "loop_worker_results",
            "host_check_external_state": "host_external_state_check",
            "ingest-loop-event": "loop_event",
            "evaluate-loop-iteration": "loop_iteration_evaluation",
            "synthesize-loop": "loop_synthesis",
        }.get(next_action, "operator_review")
    elif workflow_status == "planned":
        next_action = "emit-worker-prompts"
        waiting_for = "worker_prompt_emission"
    elif stale_workers:
        next_action = "cleanup_or_reattach_stale_assignment"
        waiting_for = "host_cleanup_or_reattach"
    elif pending_workers:
        next_action = "host_delegate_workers"
        waiting_for = "worker_dispatch"
    elif inflight_workers:
        next_action = "wait_for_any_terminal_event"
        waiting_for = "worker_results"
    elif any(str(item.get("assignment_status") or "") == "stale" for item in awaiting_workers):
        next_action = "cleanup_or_reattach_stale_assignment"
        waiting_for = "host_cleanup_or_reattach"
    elif awaiting_workers:
        next_action = "wait_for_worker_results"
        waiting_for = "worker_results"
    elif workflow_status == "worker_results_collected" and not state.get("verifier_targets_path"):
        next_action = "build-verifier-wave"
        waiting_for = "verifier_wave"
    elif pending_verifiers:
        next_action = "host_delegate_verifiers"
        waiting_for = "verifier_results"
    elif workflow_status in {"worker_results_collected", "verifier_wave_ready", "verifier_results_collected", "verifier_results_partial"} and not state.get("synthesis_json_path"):
        next_action = "synthesize"
        waiting_for = "synthesis"
    elif workflow_status == "synthesized":
        next_action = "verification_gate"
        waiting_for = "verification_gate"
    else:
        next_action = "inspect-state"
        waiting_for = "operator_review"
    return {
        "status": "workflow_status",
        "workflow_id": state.get("workflow_id", ""),
        "run_id": state.get("run_id", ""),
        "workflow_status": workflow_status,
        "completion_decision": state.get("completion_decision", "unverified"),
        "finding_gate_status": state.get("finding_gate_status", "not_ready"),
        "next_action": next_action,
        "waiting_for": waiting_for,
        "counts": {
            "work_units": len(state.get("work_units", [])),
            "worker_prompts": len(state.get("worker_prompts", {})),
            "worker_results": len(state.get("worker_results", {})),
            "pending_worker_results": len(awaiting_workers) + len(pending_workers),
            "ready_worker_results": len(pending_workers),
            "inflight_worker_results": len(inflight_workers),
            "stale_worker_results": len(stale_workers),
            "slot_occupying_worker_results": len(slot_occupying_workers),
            "awaiting_worker_results": len(awaiting_workers),
            "verifier_prompts": len(state.get("verifier_prompts", {})),
            "verifier_results": len(state.get("verifier_results", {})),
            "pending_verifier_results": len(pending_verifiers),
        },
        "continuous_refill": state.get("continuous_refill", {}),
        "host_refill_event_contract": host_refill_event_contract(),
        "ready_work_unit_ids": [item.get("work_unit_id") for item in pending_workers],
        "inflight_work_unit_ids": [item.get("work_unit_id") for item in inflight_workers],
        "inflight_worker_assignments": inflight_workers,
        "stale_work_unit_ids": [item.get("work_unit_id") for item in stale_workers],
        "slot_occupying_work_unit_ids": [item.get("work_unit_id") for item in slot_occupying_workers],
        "awaiting_worker_results": awaiting_workers,
        "stale_worker_assignments": stale_workers,
        "slot_occupying_worker_assignments": slot_occupying_workers,
        "remaining_work_units": [item.get("work_unit_id") for item in pending_workers],
        "remaining_verifier_units": [item.get("verifier_id") for item in pending_verifiers],
        "workflow_state_path": str(state_path),
        "next_refill_action": "not_required",
        "workflow_root": state.get("workflow_root", ""),
        "host_delegation_packet_path": state.get("host_delegation_packet_path", ""),
        "host_delegation_packet_md_path": state.get("host_delegation_packet_md_path", ""),
        "result_intake_manifest_path": state.get("result_intake_manifest_path", ""),
        "result_intake_manifest_md_path": state.get("result_intake_manifest_md_path", ""),
        "artifact_index_path": state.get("artifact_index_path", ""),
        "artifact_index_md_path": state.get("artifact_index_md_path", ""),
        "workflow_audit_path": state.get("workflow_audit_path", ""),
        "workflow_audit_md_path": state.get("workflow_audit_md_path", ""),
        "resume_packet_path": state.get("resume_packet_path", ""),
        "resume_packet_md_path": state.get("resume_packet_md_path", ""),
        "checkpoint_summary_path": state.get("checkpoint_summary_path", ""),
        "checkpoint_summary_md_path": state.get("checkpoint_summary_md_path", ""),
        "audit_status": audit_payload.get("audit_status", state.get("audit_status", "")),
        "resume_readiness": audit_payload.get("resume_readiness", state.get("resume_readiness", "")),
        "ref_matrix_path": state.get("ref_matrix_path", ""),
        "ref_matrix_md_path": state.get("ref_matrix_md_path", ""),
        "ref_matrix_analysis_status": state.get("ref_matrix_analysis_status", ""),
        "ref_worktree_plan_path": state.get("ref_worktree_plan_path", ""),
        "ref_worktree_plan_md_path": state.get("ref_worktree_plan_md_path", ""),
        "worktree_plan_status": state.get("worktree_plan_status", ""),
        "ref_cache_manifest_path": state.get("ref_cache_manifest_path", ""),
        "ref_cache_manifest_md_path": state.get("ref_cache_manifest_md_path", ""),
        "ref_history_synthesis_path": state.get("ref_history_synthesis_path", ""),
        "ref_history_synthesis_md_path": state.get("ref_history_synthesis_md_path", ""),
        "loop_status": loop_payload.get("loop_status", state.get("loop_status", "")),
        "loop_current_iteration": loop_payload.get("current_iteration", 0),
        "loop_max_iterations": loop_payload.get("max_iterations", 0),
        "loop_next_action": loop_payload.get("next_action", ""),
        "loop_state_path": loop_payload.get("loop_state_path", state.get("loop_state_path", "")),
        "loop_summary_path": state.get("loop_summary_path", ""),
        "loop_summary_md_path": state.get("loop_summary_md_path", ""),
        "finding_index_path": state.get("finding_index_path", ""),
        "evidence_ledger_path": state.get("evidence_ledger_path", ""),
        "conflict_matrix_path": state.get("conflict_matrix_path", ""),
    }


def workflow_status_payload(state_path: Path) -> dict[str, Any]:
    return _workflow_status_payload_from_state(state_path, load_state(state_path))


def next_action_payload(state_path: Path) -> dict[str, Any]:
    payload = workflow_status_payload(state_path)
    state = load_state(state_path)
    action = payload["next_action"]
    recommended_override = ""
    if write_policy_missing(state):
        action = "request-policy-decision"
        recommended_override = "request explicit Policy Decision with allowed_files, no_touch and verification_command before auto write execution"
    elif managed_auto_mode(state) and action in {"host_delegate_workers", "host_delegate_verifiers", "emit-worker-prompts"}:
        if state.get("auto_agent_driver_status") == "host_capability_required":
            action = "configure-auto-agent-driver"
            recommended_override = "configure a real auto agent backend or use host_delegate_workers"
        elif state.get("auto_background_runtime"):
            action = "start-background-runtime"
            recommended_override = (
                f"python3 wuyong-workflow-runtime/scripts/workflow_orchestrator.py start-background-runtime "
                f"--workflow-state {shlex.quote(str(state_path))} --driver auto-host-readonly --format json"
            )
        else:
            action = "auto-run"
            recommended_override = (
                f"python3 wuyong-workflow-runtime/scripts/workflow_orchestrator.py auto-run "
                f"--workflow-state {shlex.quote(str(state_path))} --driver auto-host-readonly --max-ticks 1 --format json"
            )
    audit_path = payload.get("workflow_audit_path")
    if audit_path and Path(str(audit_path)).exists():
        audit = load_json(Path(str(audit_path)))
        if audit.get("blockers"):
            action = "inspect-audit"
            recommended_override = orchestrator_command("repair-workflow-state", state_path) + " --mode dry-run"
        elif audit.get("stale_state_refs") or audit.get("missing_artifacts"):
            action = "repair-workflow-state-dry-run"
            recommended_override = orchestrator_command("repair-workflow-state", state_path) + " --mode dry-run"
    loop_iteration = loop_status_payload(state_path).get("latest_iteration", "") if payload.get("loop_state_path") else ""
    loop_command_by_action = {
        "initialize-loop": orchestrator_command("initialize-loop", state_path),
        "plan-next-iteration": orchestrator_command("plan-next-iteration", state_path),
        "plan-loop-wait": orchestrator_command("plan-loop-wait", state_path),
        "export-loop-delegation": (
            f"python3 wuyong-workflow-runtime/scripts/workflow_orchestrator.py export-loop-delegation "
            f"--workflow-state {shlex.quote(str(state_path))} --iteration-id {shlex.quote(str(loop_iteration or '<iteration_id>'))} --format json"
        ),
        "host_delegate_loop_workers": "delegate loop worker prompts through current Codex host, then call ingest-loop-result",
        "host_check_external_state": "host checks external state manually, then call ingest-loop-event if an event occurred",
        "ingest-loop-event": (
            f"python3 wuyong-workflow-runtime/scripts/workflow_orchestrator.py ingest-loop-event "
            f"--workflow-state {shlex.quote(str(state_path))} --event <event-json-path> --format json"
        ),
        "evaluate-loop-iteration": (
            f"python3 wuyong-workflow-runtime/scripts/workflow_orchestrator.py evaluate-loop-iteration "
            f"--workflow-state {shlex.quote(str(state_path))} --iteration-id {shlex.quote(str(loop_iteration or '<iteration_id>'))} --format json"
        ),
        "synthesize-loop": orchestrator_command("synthesize-loop", state_path),
    }
    command_by_action = {
        "emit-worker-prompts": orchestrator_command("emit-worker-prompts", state_path),
        "host_delegate_workers": orchestrator_command("export-host-delegation-packet", state_path),
        "build-verifier-wave": orchestrator_command("build-verifier-wave", state_path),
        "host_delegate_verifiers": orchestrator_command("export-host-delegation-packet", state_path),
        "synthesize": orchestrator_command("synthesize", state_path),
        "verification_gate": "run Verification Gate, then call closeout with --verification-result <verification-result.json>",
    }
    return {
        "status": "next_action_ready",
        "workflow_id": payload["workflow_id"],
        "run_id": payload["run_id"],
        "workflow_status": payload["workflow_status"],
        "finding_gate_status": payload["finding_gate_status"],
        "next_action": action,
        "waiting_for": payload["waiting_for"],
        "counts": payload["counts"],
        "continuous_refill": payload.get("continuous_refill", {}),
        "host_refill_event_contract": payload.get("host_refill_event_contract", {}),
        "remaining_work_units": payload.get("remaining_work_units", []),
        "remaining_verifier_units": payload.get("remaining_verifier_units", []),
        "next_refill_action": payload.get("next_refill_action", ""),
        "ready_work_unit_ids": payload.get("ready_work_unit_ids", []),
        "inflight_work_unit_ids": payload.get("inflight_work_unit_ids", []),
        "inflight_worker_assignments": payload.get("inflight_worker_assignments", []),
        "stale_work_unit_ids": payload.get("stale_work_unit_ids", []),
        "stale_worker_assignments": payload.get("stale_worker_assignments", []),
        "slot_occupying_work_unit_ids": payload.get("slot_occupying_work_unit_ids", []),
        "slot_occupying_worker_assignments": payload.get("slot_occupying_worker_assignments", []),
        "awaiting_worker_results": payload.get("awaiting_worker_results", []),
        "host_delegation_packet_path": payload.get("host_delegation_packet_path", ""),
        "host_delegation_packet_md_path": payload.get("host_delegation_packet_md_path", ""),
        "result_intake_manifest_path": payload.get("result_intake_manifest_path", ""),
        "result_intake_manifest_md_path": payload.get("result_intake_manifest_md_path", ""),
        "ref_matrix_path": payload.get("ref_matrix_path", ""),
        "ref_cache_manifest_path": payload.get("ref_cache_manifest_path", ""),
        "ref_worktree_plan_path": payload.get("ref_worktree_plan_path", ""),
        "ref_history_synthesis_path": payload.get("ref_history_synthesis_path", ""),
        "loop_status": payload.get("loop_status", ""),
        "loop_current_iteration": payload.get("loop_current_iteration", 0),
        "loop_next_action": payload.get("loop_next_action", ""),
        "loop_state_path": payload.get("loop_state_path", ""),
        "loop_wait_state": loop_status_payload(state_path).get("wait_state", {}) if payload.get("loop_state_path") else {},
        "loop_summary_path": payload.get("loop_summary_path", ""),
        "loop_summary_md_path": payload.get("loop_summary_md_path", ""),
        "artifact_index_path": payload.get("artifact_index_path", ""),
        "workflow_audit_path": payload.get("workflow_audit_path", ""),
        "resume_packet_path": payload.get("resume_packet_path", ""),
        "checkpoint_summary_path": payload.get("checkpoint_summary_path", ""),
        "audit_status": payload.get("audit_status", ""),
        "resume_readiness": payload.get("resume_readiness", ""),
        "recommended_command": recommended_override or loop_command_by_action.get(action, command_by_action.get(action, "inspect workflow state")),
    }


def host_delegation_packet_markdown(payload: dict[str, Any]) -> str:
    worker_rows = "\n".join(
        f"| {md_cell(item.get('assignment_id'))} | {md_cell(item.get('work_unit_id'))} | {md_cell(item.get('prompt_path'))} | {md_cell(item.get('assignment_event_command'))} | {md_cell(item.get('result_destination_path'))} | {md_cell(item.get('ingest_command'))} |"
        for item in payload.get("pending_worker_prompts", [])
    ) or "| - | - | - | - | - | - |"
    ref_rows = "\n".join(
        f"| {md_cell(item.get('ref_id'))} | {md_cell(item.get('source_ref'))} | {md_cell(item.get('ref_label'))} | {md_cell(item.get('work_unit_id'))} | {md_cell(item.get('result_destination_path'))} |"
        for item in payload.get("pending_worker_prompts", [])
        if item.get("role") == "readonly-ref-analyzer" or item.get("ref_id")
    ) or "| - | - | - | - | - |"
    verifier_rows = "\n".join(
        f"| {md_cell(item.get('verifier_id'))} | {md_cell(item.get('target_finding_id'))} | {md_cell(item.get('prompt_path'))} | {md_cell(item.get('result_destination_path'))} | {md_cell(item.get('ingest_command'))} |"
        for item in payload.get("pending_verifier_prompts", [])
    ) or "| - | - | - | - | - |"
    policy = payload.get("host_policy", {})
    refill_event = payload.get("host_refill_event_contract", {})
    return (
        "# Host Delegation Packet\n\n"
        f"- workflow_id: {payload.get('workflow_id', '')}\n"
        f"- run_id: {payload.get('run_id', '')}\n"
        f"- status: {payload.get('workflow_status', '')}\n"
        f"- next_action: {payload.get('next_action', '')}\n"
        f"- waiting_for: {payload.get('waiting_for', '')}\n"
        f"- continuous_refill_enabled: {str(payload.get('continuous_refill', {}).get('enabled', False)).lower()}\n"
        f"- continuous_refill_target_profile: {payload.get('continuous_refill', {}).get('target_profile', '')}\n"
        f"- continuous_refill_baseline_target: {payload.get('continuous_refill', {}).get('baseline_refill_target', '')}\n"
        f"- next_refill_action: {payload.get('next_refill_action', '')}\n"
        f"- refill_strategy: {refill_event.get('strategy', '')}\n"
        f"- completion_wait_mode: {refill_event.get('completion_wait_mode', '')}\n"
        f"- wait_for_all_before_refill: {str(refill_event.get('wait_for_all_before_refill', True)).lower()}\n"
        f"- assignment_identity_required: {str(refill_event.get('assignment_identity_required', False)).lower()}\n"
        f"- assignment_prepared_before_dispatch: {str(refill_event.get('assignment_prepared_before_dispatch', False)).lower()}\n"
        f"- real_agent_identity_required: {str(refill_event.get('real_agent_identity_required', False)).lower()}\n"
        f"- inflight_work_unit_ids: {','.join(payload.get('inflight_work_unit_ids', []))}\n"
        f"- refill_dispatch_order: {','.join(refill_event.get('refill_dispatch_order', []))}\n"
        f"- rerun_continuity_gate_after_each_terminal_event: {str(refill_event.get('rerun_continuity_gate_after_each_terminal_event', False)).lower()}\n"
        f"- contract_generator_invokes_collaboration_tools: {str(refill_event.get('contract_generator_invokes_collaboration_tools', True)).lower()}\n"
        f"- execution_claim: {payload.get('execution_claim', 'not_executed')}\n"
        f"- raw_evidence_policy: {policy.get('raw_evidence_policy', 'artifact-root-only')}\n"
        f"- result_intake_manifest: {payload.get('result_intake_manifest_path', '')}\n"
        f"- result_intake_manifest_md: {payload.get('result_intake_manifest_md_path', '')}\n\n"
        "## Ref Matrix Workflow\n\n"
        f"- ref_matrix_path: {payload.get('ref_matrix_path', '')}\n"
        f"- ref_cache_manifest_path: {payload.get('ref_cache_manifest_path', '')}\n"
        f"- ref_worktree_plan_path: {payload.get('ref_worktree_plan_path', '')}\n"
        f"- worktree_decision_deferred: {str(policy.get('worktree_decision_deferred', False)).lower()}\n"
        "- role: readonly-ref-analyzer\n\n"
        "| ref_id | ref | label | work_unit_id | expected_result_path |\n"
        "|---|---|---|---|---|\n"
        f"{ref_rows}\n\n"
        "## Pending Worker Delegations\n\n"
        "| assignment_id | work_unit_id | prompt_path | assignment_event_command | expected_result_path | ingest_command |\n"
        "|---|---|---|---|---|---|\n"
        f"{worker_rows}\n\n"
        "## Pending Verifier Delegations\n\n"
        "| verifier_id | target_finding_id | prompt_path | expected_result_path | ingest_command |\n"
        "|---|---|---|---|---|\n"
        f"{verifier_rows}\n\n"
        "## Forbidden Operations\n\n"
        "- worker commit\n"
        "- worker push\n"
        "- external-agent-driver\n"
        "- raw evidence in codex_context\n"
        "- cache result as Verification Gate replacement\n"
    )


def host_delegation_packet(state_path: Path, output: Path | None = None) -> dict[str, Any]:
    try:
        with workflow_state_update_lock(state_path):
            state = load_state(state_path)
            root = Path(state["workflow_root"])
            manifest = _result_intake_manifest_locked(state_path, state)
            if manifest.get("status") == "FAIL":
                return manifest
            status_payload = _workflow_status_payload_from_state(state_path, state)
            incoming_dir = root / "incoming"
            path = output or root / "host_delegation_packet.json"
            md_path = path.with_suffix(".md")
            payload = {
        "status": "host_delegation_packet_ready",
        "workflow_id": state["workflow_id"],
        "run_id": state["run_id"],
        "workflow_state_path": str(state_path),
        "workflow_status": status_payload["workflow_status"],
        "next_action": status_payload["next_action"],
        "waiting_for": status_payload["waiting_for"],
        "pending_worker_prompts": pending_worker_items(state, state_path, incoming_dir),
        "ready_work_unit_ids": status_payload.get("ready_work_unit_ids", []),
        "inflight_work_unit_ids": status_payload.get("inflight_work_unit_ids", []),
        "inflight_worker_assignments": status_payload.get("inflight_worker_assignments", []),
        "stale_work_unit_ids": status_payload.get("stale_work_unit_ids", []),
        "slot_occupying_work_unit_ids": status_payload.get("slot_occupying_work_unit_ids", []),
        "awaiting_worker_results": status_payload.get("awaiting_worker_results", []),
        "pending_verifier_prompts": pending_verifier_items(state, state_path, incoming_dir),
        "stale_worker_assignments": status_payload.get("stale_worker_assignments", []),
        "slot_occupying_worker_assignments": status_payload.get("slot_occupying_worker_assignments", []),
        "continuous_refill": state.get("continuous_refill", {}),
        "host_refill_event_contract": host_refill_event_contract(),
        "remaining_work_units": status_payload.get("remaining_work_units", []),
        "remaining_verifier_units": status_payload.get("remaining_verifier_units", []),
        "next_refill_action": status_payload.get("next_refill_action", ""),
        "ref_matrix_path": state.get("ref_matrix_path", ""),
        "ref_matrix_md_path": state.get("ref_matrix_md_path", ""),
        "ref_cache_manifest_path": state.get("ref_cache_manifest_path", ""),
        "ref_cache_manifest_md_path": state.get("ref_cache_manifest_md_path", ""),
        "ref_worktree_plan_path": state.get("ref_worktree_plan_path", ""),
        "ref_worktree_plan_md_path": state.get("ref_worktree_plan_md_path", ""),
        "result_intake_manifest_path": manifest["result_intake_manifest_path"],
        "result_intake_manifest_md_path": manifest["result_intake_manifest_md_path"],
        "result_schemas": {
            "worker_result_template": manifest["worker_result_template"],
            "verifier_result_template": manifest["verifier_result_template"],
            "worker_required_fields": WORKER_RESULT_REQUIRED_FIELDS,
            "worker_finding_required_fields": WORKER_FINDING_REQUIRED_FIELDS,
            "verifier_required_fields": VERIFIER_RESULT_REQUIRED_FIELDS,
        },
        "host_policy": {
            "driver": "host-mediated",
            "continuous_refill_enabled": False,
            "maintain_until_exhausted": False,
            "refill_behavior": "retired",
            "completion_wait_mode": "not-required",
            "wait_for_all_before_refill": False,
            "rerun_continuity_gate_after_each_terminal_event": False,
            "refill_dispatch_order": [],
            "assignment_identity_required": True,
            "assignment_identity_field": "assignment_id",
            "assignment_prepared_before_dispatch": True,
            "assignment_injection": "assignment-bound-worker-prompt",
            "real_agent_identity_required": True,
            "real_agent_identity_fields": ["runtime_agent_id", "spawn_call_id"],
            "record_assignment_event_before_packet_refresh": True,
            "reuse_just_idled_agent_first": True,
            "new_agent_fallback": "spawn_agent",
            "contract_generator_invokes_collaboration_tools": False,
            "external_agent_driver_enabled": False,
            "executes_workflow": False,
            "spawns_agents": False,
            "worker_commit_allowed": False,
            "worker_push_allowed": False,
            "verified_completion_from_cache_allowed": False,
            "raw_evidence_policy": "artifact-root-only",
            "worktree_decision_deferred": bool(state.get("ref_matrix_analysis")),
        },
        "execution_claim": "not_executed",
        "host_delegation_packet_path": str(path),
        "host_delegation_packet_md_path": str(md_path),
            }
            write_json(path, payload)
            write_text(md_path, host_delegation_packet_markdown(payload))
            state["host_delegation_packet_path"] = str(path)
            state["host_delegation_packet_md_path"] = str(md_path)
            save_state(state_path, state)
            return payload
    except TimeoutError as exc:
        return {
            "status": "FAIL",
            "error_code": "workflow_state_lock_timeout",
            "message": str(exc),
            "recoverability": "retry-host-delegation-packet-export",
        }


def _ingest_worker_result_locked_impl(
    state_path: Path,
    *,
    state: dict[str, Any],
    result: dict[str, Any],
    result_path: Path,
    unit: dict[str, Any],
    assignment: dict[str, Any] | None,
) -> dict[str, Any]:
    normalized_result = json.loads(json.dumps(result, ensure_ascii=False))
    contract = load_json(Path(state["contract_path"]))
    if not allowed_result_scope(str(normalized_result.get("scope", "")), unit, contract):
        return {"status": "FAIL", "error_code": "scope_out_of_bounds", "message": str(normalized_result.get("scope", "")), "recoverability": "fix-result-or-contract"}
    try:
        normalized_result["findings"] = normalize_worker_findings(normalized_result, unit, contract)
    except ValueError as exc:
        return {"status": "FAIL", "error_code": "invalid_findings", "message": str(exc), "recoverability": "fix-result"}
    if normalized_result.get("status") == "done" and not worker_result_has_evidence(normalized_result):
        return {
            "status": "FAIL",
            "error_code": "empty_evidence",
            "message": "done worker result requires top-level evidence_links/source_refs or finding evidence_links/source_refs",
            "recoverability": "add-evidence",
        }
    ctl = Path(state["foundation_ctl"])
    runtime_root = Path(state["runtime_root"])
    spawn = run_foundation(
        ctl,
        runtime_root,
        ["spawn", "ingest-result", "--run-id", state["run_id"], "--result", str(result_path)],
    )
    if spawn.get("status") != "OK":
        return spawn
    normalized_result["verified_completion"] = False
    material = cache_key_material(state["workflow_id"], unit, normalized_result)
    normalized_result["cache_key_material"] = material
    normalized_result["cache_key"] = material["cache_key"]
    root = Path(state["workflow_root"])
    stored = root / "worker_results" / f"{safe_filename(str(normalized_result['work_unit_id']))}.json"
    write_json(stored, normalized_result)
    cache_lookup = run_foundation(ctl, runtime_root, ["cache", "lookup", "--cache-key", normalized_result["cache_key"]])
    cache_store = run_foundation(ctl, runtime_root, ["cache", "store", "--result", str(stored)])
    state["worker_results"][normalized_result["work_unit_id"]] = str(stored)
    if assignment:
        assignment_id = str(assignment.get("assignment_id") or "")
        assignment = state.setdefault("worker_assignments", {}).get(assignment_id, assignment)
        assignment["status"] = "completed"
        assignment["result_ingested"] = True
        assignment["result_path"] = str(stored)
    collected = len(state["worker_results"])
    total = len(state["work_units"])
    state["status"] = "worker_results_collected" if collected == total else "worker_results_partial"
    save_state(state_path, state)
    index_result = build_finding_index(state_path)
    ledger_result = build_evidence_ledger(state_path)
    state = load_state(state_path)
    state["status"] = "worker_results_collected" if collected == total else "worker_results_partial"
    save_state(state_path, state)
    return {
        "status": state["status"],
        "worker_result_status": normalized_result.get("status", "unverified"),
        "finding_count": index_result.get("finding_count", 0),
        "evidence_item_count": ledger_result.get("evidence_item_count", 0),
        "cache_lookup_status": cache_lookup.get("status"),
        "cache_store_status": cache_store.get("status"),
        "idempotent": bool(spawn.get("idempotent")),
        "verified_completion": False,
        "next_action": "build-verifier-wave" if collected == total else "host_delegate_workers",
    }


def validate_worker_result_required_fields(result: dict[str, Any], *, assignment_required: bool) -> dict[str, Any] | None:
    missing: list[str] = []
    for field in ("work_unit_id", "scope", "role", "status", "one_line_result"):
        if not str(result.get(field) or "").strip():
            missing.append(field)
    if assignment_required:
        for field in ("run_id", "spawn_request_id", "assignment_id", "result_reference"):
            if not str(result.get(field) or "").strip():
                missing.append(field)
    runtime_agent_id = str(result.get("runtime_agent_id") or "").strip()
    spawn_call_id = str(result.get("spawn_call_id") or "").strip()
    if runtime_agent_id and spawn_call_id:
        return {
            "status": "FAIL",
            "error_code": "invalid_worker_result_identity",
            "message": "exactly one of runtime_agent_id or spawn_call_id is required",
            "invalid_fields": ["runtime_agent_id", "spawn_call_id"],
            "recoverability": "fix-result",
        }
    if not runtime_agent_id and not spawn_call_id:
        missing.append("runtime_agent_id or spawn_call_id")
    if "findings" not in result:
        missing.append("findings")
    if missing:
        return {
            "status": "FAIL",
            "error_code": "missing_worker_result_fields",
            "message": ", ".join(missing),
            "missing_fields": missing,
            "recoverability": "fix-result",
        }
    if not isinstance(result.get("findings"), list):
        return {
            "status": "FAIL",
            "error_code": "invalid_worker_result_fields",
            "message": "findings must be a list",
            "invalid_fields": ["findings"],
            "recoverability": "fix-result",
        }
    invalid_lists = [field for field in ("evidence_links", "source_refs") if field in result and not isinstance(result.get(field), list)]
    if invalid_lists:
        return {
            "status": "FAIL",
            "error_code": "invalid_worker_result_fields",
            "message": ", ".join(f"{field} must be a list" for field in invalid_lists),
            "invalid_fields": invalid_lists,
            "recoverability": "fix-result",
        }
    return None


def validate_worker_result_binding(
    result: dict[str, Any],
    assignment: dict[str, Any] | None,
) -> dict[str, Any] | None:
    binding_fields = (
        "run_id",
        "spawn_request_id",
        "assignment_id",
        "work_unit_id",
        "result_reference",
    )
    if (
        not isinstance(assignment, dict)
        or not bool(assignment.get("foundation_bound"))
        or any(not str(assignment.get(field) or "").strip() for field in binding_fields)
    ):
        return {
            "status": "FAIL",
            "error_code": "legacy_assignment_unbound",
            "message": str((assignment or {}).get("assignment_id") or result.get("assignment_id") or ""),
            "recoverability": "prepare-and-dispatch-a-new-foundation-assignment",
        }
    mismatches = {
        field: {
            "expected": assignment.get(field),
            "actual": result.get(field),
        }
        for field in binding_fields
        if str(assignment.get(field) or "") != str(result.get(field) or "")
    }
    for field in ("runtime_agent_id", "spawn_call_id"):
        if str(assignment.get(field) or "") != str(result.get(field) or ""):
            mismatches[field] = {
                "expected": assignment.get(field, ""),
                "actual": result.get(field, ""),
            }
    if mismatches:
        return {
            "status": "FAIL",
            "error_code": "worker_result_binding_mismatch",
            "message": "worker result does not exactly match the Foundation assignment",
            "mismatches": mismatches,
            "recoverability": "return-result-from-bound-assignment",
        }
    return None


def ingest_worker_result(state_path: Path, result_path: Path) -> dict[str, Any]:
    try:
        with workflow_state_update_lock(state_path):
            state = load_state(state_path)
            result = load_json(result_path)
            if not isinstance(result, dict):
                return {
                    "status": "FAIL",
                    "error_code": "invalid_worker_result",
                    "message": "worker result must be an object",
                    "recoverability": "fix-result",
                }
            assignments = worker_assignment_records(state)
            validation_error = validate_worker_result_required_fields(result, assignment_required="worker_assignments" in state)
            if validation_error:
                return validation_error
            work_unit_id = str(result.get("work_unit_id") or "").strip()
            units = {str(unit.get("work_unit_id") or ""): unit for unit in state.get("work_units", []) if isinstance(unit, dict)}
            unit = units.get(work_unit_id)
            if unit is None:
                return {"status": "FAIL", "error_code": "unknown_work_unit", "message": work_unit_id, "recoverability": "fix-result"}
            actual_assignment_id = str(result.get("assignment_id") or "").strip()
            assignments_by_id = {str(item.get("assignment_id") or ""): item for item in assignments}
            assignment = assignments_by_id.get(actual_assignment_id) if actual_assignment_id else None
            if "worker_assignments" in state and assignment is None:
                return {"status": "FAIL", "error_code": "assignment_not_found", "message": actual_assignment_id, "recoverability": "return-host-bound-assignment-id"}
            if assignment:
                assigned_work_unit_id = str(assignment.get("work_unit_id") or "")
                if assigned_work_unit_id != work_unit_id:
                    return {"status": "FAIL", "error_code": "assignment_work_unit_mismatch", "message": f"assignment={actual_assignment_id} expected={assigned_work_unit_id} actual={work_unit_id}", "recoverability": "fix-result"}
                latest_assignment = latest_worker_assignments_by_unit(state).get(work_unit_id)
                expected_assignment_id = str((latest_assignment or {}).get("assignment_id") or "")
                if expected_assignment_id != actual_assignment_id:
                    return {"status": "FAIL", "error_code": "assignment_identity_mismatch", "message": f"expected={expected_assignment_id} actual={actual_assignment_id}", "recoverability": "return-host-bound-assignment-id"}
                assignment_status = str(assignment.get("status") or "")
                if assignment_status not in {"inflight", "completed"}:
                    return {"status": "FAIL", "error_code": "assignment_not_accepting_results", "message": f"assignment={actual_assignment_id} status={assignment_status}", "recoverability": "redispatch-or-reattach-before-intake"}
                binding_error = validate_worker_result_binding(result, assignment)
                if binding_error:
                    return binding_error
            if str(result.get("role") or "") != str(unit.get("role") or ""):
                return {"status": "FAIL", "error_code": "worker_role_mismatch", "message": f"expected={unit.get('role', '')} actual={result.get('role', '')}", "recoverability": "fix-result"}
            return _ingest_worker_result_locked_impl(
                state_path,
                state=state,
                result=result,
                result_path=result_path,
                unit=unit,
                assignment=assignment,
            )
    except TimeoutError as exc:
        return {"status": "FAIL", "error_code": "workflow_state_lock_timeout", "message": str(exc), "recoverability": "retry-result-intake"}


def build_verifier_wave(state_path: Path) -> dict[str, Any]:
    state = load_state(state_path)
    collected = len(state.get("worker_results", {}))
    total = len(state.get("work_units", []))
    if collected != total:
        return {"status": "FAIL", "error_code": "worker_results_partial", "message": f"collected={collected} total={total}", "recoverability": "wait-for-all-worker-results"}
    root = Path(state["workflow_root"])
    prompt_dir = root / "verifier_prompts"
    prompt_dir.mkdir(parents=True, exist_ok=True)
    contract = load_json(Path(state["contract_path"]))
    index_result = build_finding_index(state_path)
    state = load_state(state_path)
    index = load_json(Path(state["finding_index_path"]))
    prompt_paths: list[str] = []
    targets: list[dict[str, Any]] = []
    policy = str(contract.get("finding_verification_policy") or state.get("finding_verification_policy") or "")
    contract_requires_verifiers = bool(state.get("verifier_waves") or contract.get("verifier_waves"))
    for finding in index.get("findings", {}).values():
        severity = str(finding.get("severity") or "info")
        confidence = str(finding.get("confidence") or "medium")
        claim_type = str(finding.get("claim_type") or "unknown")
        evidence_missing = not finding_has_evidence(finding)
        should_verify = (
            bool(finding.get("requires_verifier") or finding.get("verifier_required"))
            or severity in {"medium", "high", "critical"}
            or confidence != "high"
            or claim_type == "security"
            or evidence_missing
            or state.get("pattern") == "adversarial-verification"
            or contract_requires_verifiers
            or policy in {"all-findings", "finding-level-all"}
            or (policy == "high-risk-only" and (severity in {"high", "critical"} or claim_type == "security"))
        )
        if not should_verify:
            continue
        finding_id = str(finding.get("finding_id") or "")
        verifier_id = f"verifier-{finding_id}"
        target = {
            "verifier_id": verifier_id,
            "target_finding_id": finding_id,
            "target_work_unit_id": str(finding.get("work_unit_id") or ""),
            "severity": severity,
            "claim_type": claim_type,
            "required_challenges": VERIFIER_CHALLENGES,
        }
        targets.append(target)
        path = prompt_dir / f"{safe_filename(finding_id)}.md"
        text = f"""# Verifier Prompt

verifier_id: {verifier_id}
workflow_id: {state['workflow_id']}
run_id: {state['run_id']}
target_work_unit_id: {finding.get('work_unit_id', '')}
finding_id: {finding_id}

## Finding
title: {finding.get('title', '')}
summary: {finding.get('summary', '')}
scope: {finding.get('scope', '')}
severity: {severity}
confidence: {confidence}
claim_type: {claim_type}

## Affected Paths
{json.dumps(finding.get('affected_paths', []), ensure_ascii=False)}

## Evidence Links
{json.dumps(finding.get('evidence_links', []), ensure_ascii=False)}

## Source Refs
{json.dumps(finding.get('source_refs', []), ensure_ascii=False)}

## Required Challenges
{json.dumps(VERIFIER_CHALLENGES, ensure_ascii=False)}

## Required Output Schema
Return verifier-result JSON with verifier_id, runtime_agent_id or spawn_call_id, target_work_unit_id, target_finding_id, status, challenge_summary, evidence_review and required_followup. status must be one of confirmed, false_positive, insufficient_evidence, conflict, blocked or out_of_scope.

Challenge false positive, path boundary violation, evidence gap, missing negative test, security risk, violation of Slice Contract, over-budget change, and conflict with other worker result. Do not treat verifier output as Verification Gate completion.
"""
        path.write_text(text, encoding="utf-8")
        state["verifier_prompts"][verifier_id] = str(path)
        prompt_paths.append(str(path))
    targets_path = root / "verifier_targets.json"
    write_json(
        targets_path,
        {
            "status": "verifier_wave_ready",
            "workflow_id": state["workflow_id"],
            "finding_index_path": state.get("finding_index_path", ""),
            "targets": targets,
            "verifier_prompt_paths": prompt_paths,
            "source_finding_index_build": index_result,
        },
    )
    state["verifier_targets_path"] = str(targets_path)
    state["status"] = "verifier_wave_ready"
    save_state(state_path, state)
    return {
        "status": "verifier_wave_ready",
        "verifier_prompt_count": len(prompt_paths),
        "verifier_targets_path": str(targets_path),
        "verifier_prompt_paths": prompt_paths,
        "next_action": "host_delegate_verifiers" if prompt_paths else "synthesize",
    }


def _ingest_verifier_result_locked(state_path: Path, result_path: Path) -> dict[str, Any]:
    state = load_state(state_path)
    result = load_json(result_path)
    if not state.get("finding_index_path") or not Path(state.get("finding_index_path", "")).exists():
        build_finding_index(state_path)
        state = load_state(state_path)
    finding_index = load_json(Path(state["finding_index_path"]))
    if result.get("target_work_unit_id") not in {unit["work_unit_id"] for unit in state["work_units"]}:
        return {"status": "FAIL", "error_code": "unknown_target_work_unit", "message": str(result.get("target_work_unit_id")), "recoverability": "fix-verifier-result"}
    verifier_id = result.get("verifier_id")
    if not verifier_id:
        return {"status": "FAIL", "error_code": "missing_verifier_id", "message": "verifier_id required", "recoverability": "fix-verifier-result"}
    if not (result.get("runtime_agent_id") or result.get("spawn_call_id")):
        return {"status": "FAIL", "error_code": "missing_verifier_agent_id", "message": "runtime_agent_id or spawn_call_id required", "recoverability": "fix-verifier-result"}
    status = str(result.get("status") or "")
    if status not in VERIFIER_STATUSES:
        return {"status": "FAIL", "error_code": "invalid_verifier_status", "message": status, "recoverability": "fix-verifier-result"}
    if not isinstance(result.get("evidence_review"), list):
        return {"status": "FAIL", "error_code": "invalid_evidence_review", "message": "evidence_review must be list", "recoverability": "fix-verifier-result"}
    if not isinstance(result.get("required_followup"), list):
        return {"status": "FAIL", "error_code": "invalid_required_followup", "message": "required_followup must be list", "recoverability": "fix-verifier-result"}
    if not str(result.get("challenge_summary") or "").strip():
        return {"status": "FAIL", "error_code": "missing_challenge_summary", "message": "challenge_summary required", "recoverability": "fix-verifier-result"}
    if result.get("target_scope") != "work_unit_summary":
        target_finding_id = str(result.get("target_finding_id") or "")
        if not target_finding_id:
            return {"status": "FAIL", "error_code": "missing_target_finding_id", "message": "target_finding_id required", "recoverability": "fix-verifier-result"}
        if target_finding_id not in finding_index.get("findings", {}):
            return {"status": "FAIL", "error_code": "unknown_target_finding", "message": target_finding_id, "recoverability": "fix-verifier-result"}
    if status == "confirmed" and not result.get("evidence_review"):
        result["confirmation_evidence_status"] = "weak"
    else:
        result["confirmation_evidence_status"] = "present" if result.get("evidence_review") else "not_applicable"
    result["verified_completion"] = False
    result["cache_key"] = f"verifier:{state['workflow_id']}:{verifier_id}"
    root = Path(state["workflow_root"])
    stored = root / "verifier_results" / f"{verifier_id}.json"
    write_json(stored, result)
    cache_store = run_foundation(Path(state["foundation_ctl"]), Path(state["runtime_root"]), ["cache", "store", "--result", str(stored)])
    state["verifier_results"][verifier_id] = str(stored)
    state["status"] = "verifier_results_collected" if len(state["verifier_results"]) >= len(state["verifier_prompts"]) else "verifier_results_partial"
    save_state(state_path, state)
    ledger = build_evidence_ledger(state_path)
    matrix = build_conflict_matrix(state_path)
    state = load_state(state_path)
    state["status"] = "verifier_results_collected" if len(state["verifier_results"]) >= len(state["verifier_prompts"]) else "verifier_results_partial"
    save_state(state_path, state)
    return {
        "status": state["status"],
        "cache_store_status": cache_store.get("status"),
        "finding_index_path": state.get("finding_index_path", ""),
        "evidence_ledger_path": ledger.get("evidence_ledger_path", ""),
        "conflict_matrix_path": matrix.get("conflict_matrix_path", ""),
        "verified_completion": False,
    }


def ingest_verifier_result(state_path: Path, result_path: Path) -> dict[str, Any]:
    try:
        with workflow_state_update_lock(state_path):
            return _ingest_verifier_result_locked(state_path, result_path)
    except TimeoutError as exc:
        return {
            "status": "FAIL",
            "error_code": "workflow_state_lock_timeout",
            "message": str(exc),
            "recoverability": "retry-verifier-result-intake",
        }


def evaluate_finding_gate(state_path: Path) -> dict[str, Any]:
    state = load_state(state_path)
    root = Path(state["workflow_root"])
    synthesis_path = Path(state.get("synthesis_json_path") or root / "synthesis.json")
    if not synthesis_path.exists():
        payload = {
            "status": "finding_gate_evaluated",
            "workflow_id": state["workflow_id"],
            "finding_gate_status": "not_ready",
            "ready_for_verification": False,
            "reason": "synthesis.json missing",
            "finding_summary": {},
        }
    else:
        synthesis = load_json(synthesis_path)
        summary = synthesis.get("finding_summary", {})
        pending_verifiers = max(len(state.get("verifier_prompts", {})) - len(state.get("verifier_results", {})), 0)
        high_critical_insufficient = any(
            item.get("severity") in {"high", "critical"}
            for item in synthesis.get("insufficient_evidence_claims", [])
        )
        if summary.get("out_of_scope", 0) or synthesis.get("out_of_scope_findings"):
            gate_status = "out_of_scope"
            ready = False
            reason = "out_of_scope findings remain"
        elif synthesis.get("unresolved_conflicts") or summary.get("conflict", 0) or summary.get("blocked", 0):
            gate_status = "blocked"
            ready = False
            reason = "unresolved conflict or blocked verifier remains"
        elif high_critical_insufficient:
            gate_status = "blocked"
            ready = False
            reason = "high/critical insufficient evidence remains"
        elif pending_verifiers:
            gate_status = "not_ready"
            ready = False
            reason = "pending verifier results remain"
        elif summary.get("unverified", 0):
            gate_status = "unverified"
            ready = False
            reason = "unverified findings remain"
        else:
            gate_status = "ready_for_verification"
            ready = True
            reason = "finding-level blockers cleared; Verification Gate still required"
        payload = {
            "status": "finding_gate_evaluated",
            "workflow_id": state["workflow_id"],
            "finding_gate_status": gate_status,
            "ready_for_verification": ready,
            "reason": reason,
            "finding_summary": summary,
            "synthesis_json_path": str(synthesis_path),
        }
    path = root / "finding_gate.json"
    write_json(path, payload)
    state["finding_gate_path"] = str(path)
    state["finding_gate_status"] = payload["finding_gate_status"]
    save_state(state_path, state)
    return {**payload, "finding_gate_path": str(path)}


def synthesize(state_path: Path) -> dict[str, Any]:
    state = load_state(state_path)
    root = Path(state["workflow_root"])
    build_finding_index(state_path)
    build_evidence_ledger(state_path)
    build_conflict_matrix(state_path)
    state = load_state(state_path)
    finding_index = load_json(Path(state["finding_index_path"]))
    evidence_ledger = load_json(Path(state["evidence_ledger_path"]))
    conflict_matrix = load_json(Path(state["conflict_matrix_path"]))
    verifier_results = [load_json(Path(path)) for path in state["verifier_results"].values()]
    verifier_by_finding: dict[str, list[dict[str, Any]]] = {}
    for verifier in verifier_results:
        verifier_by_finding.setdefault(str(verifier.get("target_finding_id") or ""), []).append(verifier)

    finding_summary = {
        "total": len(finding_index.get("findings", {})),
        "confirmed": 0,
        "false_positive": 0,
        "insufficient_evidence": 0,
        "conflict": 0,
        "out_of_scope": 0,
        "unverified": 0,
        "blocked": 0,
    }
    confirmed: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    unresolved_conflicts: list[dict[str, Any]] = []
    insufficient: list[dict[str, Any]] = []
    out_of_scope: list[dict[str, Any]] = []
    unverified: list[dict[str, Any]] = []

    for finding_id, finding in finding_index.get("findings", {}).items():
        verifiers = verifier_by_finding.get(finding_id, [])
        verifier_statuses = {str(verifier.get("status") or "") for verifier in verifiers}
        summary_item = {
            "finding_id": finding_id,
            "dedupe_key": finding.get("dedupe_key", ""),
            "work_unit_id": finding.get("work_unit_id", ""),
            "severity": finding.get("severity", ""),
            "status": finding.get("status", ""),
            "verifier_statuses": sorted(status for status in verifier_statuses if status),
            "artifact_links": finding.get("evidence_links", []),
        }
        if finding.get("status") == "out_of_scope" or finding_id in finding_index.get("out_of_scope_findings", []):
            finding_summary["out_of_scope"] += 1
            out_of_scope.append(summary_item)
        elif "conflict" in verifier_statuses:
            finding_summary["conflict"] += 1
            unresolved_conflicts.append(summary_item)
        elif "blocked" in verifier_statuses:
            finding_summary["blocked"] += 1
            unresolved_conflicts.append(summary_item)
        elif "false_positive" in verifier_statuses:
            finding_summary["false_positive"] += 1
            rejected.append(summary_item)
        elif "insufficient_evidence" in verifier_statuses or finding.get("evidence_status") == "insufficient":
            finding_summary["insufficient_evidence"] += 1
            insufficient.append(summary_item)
        elif "confirmed" in verifier_statuses:
            finding_summary["confirmed"] += 1
            confirmed.append(summary_item)
        else:
            finding_summary["unverified"] += 1
            unverified.append(summary_item)

    has_findings = finding_summary["total"] > 0
    has_verifier_evidence = any(string_list(verifier.get("evidence_review")) for verifier in verifier_results)
    high_critical_insufficient = any(item.get("severity") in {"high", "critical"} for item in insufficient)
    if out_of_scope:
        candidate = "out_of_scope"
    elif unresolved_conflicts:
        candidate = "blocked"
    elif high_critical_insufficient:
        candidate = "blocked"
    elif insufficient:
        candidate = "partial"
    elif has_findings and not has_verifier_evidence:
        candidate = "unverified"
    else:
        candidate = "partial"

    deduped: list[dict[str, Any]] = []
    for dedupe_key, finding_ids in finding_index.get("dedupe_groups", {}).items():
        representative = finding_index.get("findings", {}).get(finding_ids[0], {})
        deduped.append(
            {
                "dedupe_key": dedupe_key,
                "finding_ids": finding_ids,
                "representative_finding_id": finding_ids[0],
                "severity": representative.get("severity", ""),
                "status": representative.get("status", ""),
            }
        )

    synthesis_json = {
        "status": "synthesized",
        "workflow_id": state["workflow_id"],
        "finding_summary": finding_summary,
        "deduped_findings": deduped,
        "confirmed_findings": confirmed,
        "rejected_false_positives": rejected,
        "unresolved_conflicts": unresolved_conflicts,
        "insufficient_evidence_claims": insufficient,
        "out_of_scope_findings": out_of_scope,
        "unverified_findings": unverified,
        "evidence_summary": {
            "evidence_ledger_path": state.get("evidence_ledger_path", ""),
            "evidence_item_count": len(evidence_ledger.get("evidence_items", [])),
            "raw_evidence_policy": evidence_ledger.get("raw_evidence_policy", "artifact-root-only"),
        },
        "verifier_summary": [
            {
                "verifier_id": verifier.get("verifier_id", ""),
                "target_finding_id": verifier.get("target_finding_id", ""),
                "target_work_unit_id": verifier.get("target_work_unit_id", ""),
                "status": verifier.get("status", ""),
                "confirmation_evidence_status": verifier.get("confirmation_evidence_status", ""),
            }
            for verifier in verifier_results
        ],
        "conflict_matrix_path": state.get("conflict_matrix_path", ""),
        "conflict_count": len(conflict_matrix.get("conflicts", [])),
        "finding_index_path": state.get("finding_index_path", ""),
        "validation_requirements": [
            "Verification Gate required before workflow done",
            "Confirmed finding means finding-level confirmation only",
            "Cache result cannot replace Verification Gate",
        ],
        "completion_decision_candidate": candidate,
    }
    json_path = root / "synthesis.json"
    md_path = root / "synthesis.md"
    write_json(json_path, synthesis_json)
    md_path.write_text(
        "# Workflow Synthesis\n\n"
        f"- workflow_id: {state['workflow_id']}\n"
        f"- total_findings: {finding_summary['total']}\n"
        f"- confirmed_findings: {finding_summary['confirmed']}\n"
        f"- false_positive_findings: {finding_summary['false_positive']}\n"
        f"- unresolved_conflicts: {finding_summary['conflict'] + finding_summary['blocked']}\n"
        f"- insufficient_evidence_claims: {len(insufficient)}\n"
        f"- out_of_scope_findings: {len(out_of_scope)}\n"
        f"- finding_index: {state.get('finding_index_path', '')}\n"
        f"- evidence_ledger: {state.get('evidence_ledger_path', '')}\n"
        f"- conflict_matrix: {state.get('conflict_matrix_path', '')}\n"
        f"- completion_decision_candidate: {candidate}\n",
        encoding="utf-8",
    )
    state["status"] = "synthesized"
    state["synthesis_path"] = str(md_path)
    state["synthesis_json_path"] = str(json_path)
    state["completion_decision"] = candidate
    state["evidence_summary"] = synthesis_json["evidence_summary"]
    state["unresolved_conflicts"] = [item.get("finding_id", "") for item in unresolved_conflicts]
    save_state(state_path, state)
    finding_gate = evaluate_finding_gate(state_path)
    return {
        "status": "synthesized",
        "synthesis_path": str(md_path),
        "synthesis_json": str(json_path),
        "finding_gate_status": finding_gate.get("finding_gate_status", "not_ready"),
        "finding_gate_path": finding_gate.get("finding_gate_path", ""),
        "completion_decision_candidate": candidate,
        "next_action": "verification_gate_or_closeout",
    }


def closeout(state_path: Path, verification_path: Path) -> dict[str, Any]:
    state = load_state(state_path)
    verification = load_json(verification_path)
    root = Path(state["workflow_root"])
    if not state.get("synthesis_json_path") and not (root / "synthesis.json").exists():
        synthesize(state_path)
        state = load_state(state_path)
    if not state.get("finding_index_path") or not Path(state.get("finding_index_path", "")).exists():
        build_finding_index(state_path)
        state = load_state(state_path)
    build_evidence_ledger(state_path, verification)
    build_conflict_matrix(state_path)
    finding_gate = evaluate_finding_gate(state_path)
    state = load_state(state_path)
    synthesis_path = Path(state.get("synthesis_json_path") or root / "synthesis.json")
    synthesis = load_json(synthesis_path) if synthesis_path.exists() else {}
    conflict_matrix = load_json(Path(state["conflict_matrix_path"])) if state.get("conflict_matrix_path") else {"conflicts": []}
    verification_status = verification.get("status", "unverified")
    evidence = verification.get("evidence_links", [])
    finding_summary = synthesis.get("finding_summary", {})
    conflicts = conflict_matrix.get("conflicts", [])
    high_critical_insufficient = any(
        item.get("severity") in {"high", "critical"}
        for item in synthesis.get("insufficient_evidence_claims", [])
    )
    verification_evidence_status = "present" if evidence else "missing"
    finding_gate_status = str(finding_gate.get("finding_gate_status") or "not_ready")
    finding_gate_ready = bool(finding_gate.get("ready_for_verification"))
    finding_gate_reason = str(finding_gate.get("reason") or "")
    if verification.get("path_boundary_violation") or verification.get("over_budget"):
        decision = "out_of_scope"
        reason = "verification reported path boundary violation or over budget"
    elif finding_gate_status == "out_of_scope" or finding_summary.get("out_of_scope", 0) or synthesis.get("completion_decision_candidate") == "out_of_scope":
        decision = "out_of_scope"
        reason = "synthesis has out_of_scope findings"
    elif finding_gate_status == "blocked" or conflicts or synthesis.get("unresolved_conflicts"):
        decision = "partial" if verification_status == "pass" and evidence else "blocked"
        reason = "finding gate blocked by unresolved conflicts or evidence blockers"
    elif high_critical_insufficient:
        decision = "blocked"
        reason = "high/critical insufficient evidence remains"
    elif verification_status in {"skipped", "unverified"} or not evidence:
        decision = "unverified"
        reason = "Verification Gate evidence is missing"
    elif verification_status == "blocked":
        decision = "blocked"
        reason = "Verification Gate blocked"
    elif verification_status == "fail":
        decision = "partial"
        reason = "Verification Gate failed"
    elif not finding_gate_ready:
        decision = "unverified"
        reason = f"finding gate is {finding_gate_status}: {finding_gate_reason}"
    elif verification_status == "pass" and evidence:
        decision = "done"
        reason = "finding gate ready and Verification Gate passed with evidence"
    else:
        decision = "partial"
        reason = "Verification Gate status is not pass"
    status = f"closed_{decision}"
    closeout_json = {
        "status": status,
        "workflow_id": state["workflow_id"],
        "run_id": state["run_id"],
        "completion_decision": decision,
        "completion_decision_reason": reason,
        "verification_result": verification,
        "verification_evidence_status": verification_evidence_status,
        "finding_gate_status": finding_gate_status,
        "finding_gate_ready": finding_gate_ready,
        "finding_gate_reason": finding_gate_reason,
        "finding_gate_path": finding_gate.get("finding_gate_path", ""),
        "finding_summary": finding_summary,
        "conflict_summary": {
            "conflict_count": len(conflicts),
            "statuses": sorted({item.get("status", "") for item in conflicts if item.get("status")}),
        },
        "worker_results": state["worker_results"],
        "verifier_results": state["verifier_results"],
        "synthesis_path": state.get("synthesis_path", ""),
        "evidence_ledger_path": state.get("evidence_ledger_path", ""),
        "finding_index_path": state.get("finding_index_path", ""),
        "conflict_matrix_path": state.get("conflict_matrix_path", ""),
        "ref_history_synthesis_path": state.get("ref_history_synthesis_path", ""),
        "loop_summary_path": state.get("loop_summary_path", ""),
        "loop_summary_md_path": state.get("loop_summary_md_path", ""),
        "raw_evidence_policy": "artifact-root-only",
    }
    json_path = root / "closeout.json"
    md_path = root / "closeout.md"
    write_json(json_path, closeout_json)
    md_path.write_text(
        "# Workflow Closeout\n\n"
        f"- workflow_id: {state['workflow_id']}\n"
        f"- run_id: {state['run_id']}\n"
        f"- completion_decision: {decision}\n"
        f"- completion_decision_reason: {reason}\n"
        f"- synthesis: {state.get('synthesis_path', '')}\n"
        f"- finding_index: {state.get('finding_index_path', '')}\n"
        f"- evidence_ledger: {state.get('evidence_ledger_path', '')}\n"
        f"- conflict_matrix: {state.get('conflict_matrix_path', '')}\n"
        f"- ref_history_synthesis: {state.get('ref_history_synthesis_path', '')}\n"
        f"- loop_summary: {state.get('loop_summary_path', '')}\n"
        f"- verification_status: {verification_status}\n"
        f"- verification_evidence_status: {verification_evidence_status}\n"
        f"- finding_gate_status: {finding_gate_status}\n"
        "- raw evidence remains in ARTIFACT_ROOT.\n",
        encoding="utf-8",
    )
    state["status"] = status
    state["closeout_path"] = str(md_path)
    state["completion_decision"] = decision
    save_state(state_path, state)
    return {"status": status, "closeout_path": str(md_path), "closeout_json": str(json_path), "completion_decision": decision}


STATE_ARTIFACT_PATH_FIELDS = [
    "workflow_state_path",
    "contract_path",
    "pattern_plan_path",
    "verifier_targets_path",
    "finding_index_path",
    "evidence_ledger_path",
    "conflict_matrix_path",
    "host_delegation_packet_path",
    "host_delegation_packet_md_path",
    "result_intake_manifest_path",
    "result_intake_manifest_md_path",
    "ref_matrix_path",
    "ref_matrix_md_path",
    "ref_worktree_plan_path",
    "ref_worktree_plan_md_path",
    "ref_cache_manifest_path",
    "ref_cache_manifest_md_path",
    "ref_history_synthesis_path",
    "ref_history_synthesis_md_path",
    "loop_state_path",
    "loop_summary_path",
    "loop_summary_md_path",
    "artifact_index_path",
    "artifact_index_md_path",
    "workflow_audit_path",
    "workflow_audit_md_path",
    "resume_packet_path",
    "resume_packet_md_path",
    "checkpoint_summary_path",
    "checkpoint_summary_md_path",
    "finding_gate_path",
    "synthesis_json_path",
    "synthesis_path",
    "closeout_path",
]

REPAIRABLE_STATE_PATHS = {
    "finding_index_path": "finding_index.json",
    "evidence_ledger_path": "evidence_ledger.json",
    "conflict_matrix_path": "conflict_matrix.json",
    "synthesis_json_path": "synthesis.json",
    "synthesis_path": "synthesis.md",
    "closeout_path": "closeout.md",
    "host_delegation_packet_path": "host_delegation_packet.json",
    "host_delegation_packet_md_path": "host_delegation_packet.md",
    "result_intake_manifest_path": "result_intake_manifest.json",
    "result_intake_manifest_md_path": "result_intake_manifest.md",
    "ref_matrix_path": "ref_matrix.json",
    "ref_matrix_md_path": "ref_matrix.md",
    "ref_worktree_plan_path": "ref_worktree_plan.json",
    "ref_worktree_plan_md_path": "ref_worktree_plan.md",
    "ref_cache_manifest_path": "ref_cache_manifest.json",
    "ref_cache_manifest_md_path": "ref_cache_manifest.md",
    "ref_history_synthesis_path": "ref_history_synthesis.json",
    "ref_history_synthesis_md_path": "ref_history_synthesis.md",
    "loop_state_path": "loop_state.json",
    "loop_summary_path": "loop_summary.json",
    "loop_summary_md_path": "loop_summary.md",
    "artifact_index_path": "artifact_index.json",
    "artifact_index_md_path": "artifact_index.md",
    "workflow_audit_path": "workflow_audit.json",
    "workflow_audit_md_path": "workflow_audit.md",
    "resume_packet_path": "resume_packet.json",
    "resume_packet_md_path": "resume_packet.md",
    "checkpoint_summary_path": "checkpoint_summary.json",
    "checkpoint_summary_md_path": "checkpoint_summary.md",
    "finding_gate_path": "finding_gate.json",
}

CONTEXT_SAFE_ARTIFACT_KINDS = {
    "contract",
    "workflow_state",
    "finding_index",
    "evidence_ledger",
    "conflict_matrix",
    "synthesis",
    "closeout",
    "ref_matrix",
    "ref_cache_manifest",
    "ref_worktree_plan",
    "ref_history_synthesis",
    "loop_state",
    "loop_iteration",
    "loop_summary",
    "host_delegation_packet",
    "result_intake_manifest",
    "artifact_index",
    "workflow_audit",
    "resume_packet",
    "checkpoint_summary",
}

RAW_ARTIFACT_KINDS = {"worker_result", "verifier_result", "loop_iteration_result"}


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def path_under(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def relative_path(path: Path, root: Path) -> str:
    try:
        return str(path.resolve().relative_to(root.resolve()))
    except ValueError:
        return str(path)


def artifact_kind_for(relative: str) -> str:
    parts = Path(relative).parts
    name = parts[-1] if parts else relative
    if relative == "contract.json":
        return "contract"
    if relative == "workflow-state.json":
        return "workflow_state"
    if len(parts) == 2 and parts[0] in {"worker_prompts", "verifier_prompts"} and name.endswith(".md"):
        return "prompt"
    if len(parts) == 2 and parts[0] == "worker_results" and name.endswith(".json"):
        return "worker_result"
    if len(parts) == 2 and parts[0] == "verifier_results" and name.endswith(".json"):
        return "verifier_result"
    if relative == "finding_index.json" or name == "iteration_finding_index.json":
        return "finding_index"
    if relative == "evidence_ledger.json" or name == "iteration_evidence_ledger.json":
        return "evidence_ledger"
    if relative == "conflict_matrix.json" or name == "iteration_conflict_matrix.json":
        return "conflict_matrix"
    if name in {"synthesis.json", "synthesis.md"}:
        return "synthesis"
    if name in {"closeout.json", "closeout.md"}:
        return "closeout"
    if name in {"ref_matrix.json", "ref_matrix.md"}:
        return "ref_matrix"
    if name in {"ref_cache_manifest.json", "ref_cache_manifest.md"}:
        return "ref_cache_manifest"
    if name in {"ref_worktree_plan.json", "ref_worktree_plan.md"}:
        return "ref_worktree_plan"
    if name in {"ref_history_synthesis.json", "ref_history_synthesis.md"}:
        return "ref_history_synthesis"
    if name in {"host_delegation_packet.json", "host_delegation_packet.md"}:
        return "host_delegation_packet"
    if name in {"result_intake_manifest.json", "result_intake_manifest.md"}:
        return "result_intake_manifest"
    if name in {"loop_state.json", "loop_state.md"}:
        return "loop_state"
    if name in {"loop_summary.json", "loop_summary.md"}:
        return "loop_summary"
    if name in {"artifact_index.json", "artifact_index.md"}:
        return "artifact_index"
    if name in {"workflow_audit.json", "workflow_audit.md"}:
        return "workflow_audit"
    if name in {"resume_packet.json", "resume_packet.md"}:
        return "resume_packet"
    if name in {"checkpoint_summary.json", "checkpoint_summary.md"}:
        return "checkpoint_summary"
    if parts and parts[0] == "loop":
        if "results" in parts and name.endswith(".json"):
            return "loop_iteration_result"
        if name.startswith("iteration_") or name.startswith("loop_delegation_packet"):
            return "loop_iteration"
    return "unknown"


def expected_state_artifact_paths(state_path: Path, state: dict[str, Any]) -> list[Path]:
    expected: list[Path] = [state_path]
    workflow_root = Path(state["workflow_root"])
    expected.append(workflow_root / "contract.json")
    for key in STATE_ARTIFACT_PATH_FIELDS:
        value = state.get(key)
        if isinstance(value, str) and value:
            expected.append(Path(value))
    for key in ("primitive_contracts", "primitive_plans"):
        for value in string_list(state.get(key)):
            expected.append(Path(value))
    for value in state.get("worker_prompts", {}).values():
        if isinstance(value, str) and value:
            expected.append(Path(value))
    for value in state.get("worker_results", {}).values():
        if isinstance(value, str) and value:
            expected.append(Path(value))
    for value in state.get("verifier_prompts", {}).values():
        if isinstance(value, str) and value:
            expected.append(Path(value))
    for value in state.get("verifier_results", {}).values():
        if isinstance(value, str) and value:
            expected.append(Path(value))
    loop_state_path = state.get("loop_state_path")
    if loop_state_path and Path(loop_state_path).exists():
        loop_state = load_json(Path(loop_state_path))
        for iteration in loop_state.get("iterations", []):
            for field in (
                "iteration_plan_path",
                "iteration_plan_md_path",
                "loop_delegation_packet_path",
                "loop_delegation_packet_md_path",
                "finding_index_path",
                "evidence_ledger_path",
                "conflict_matrix_path",
                "evaluation_path",
                "evaluation_md_path",
                "summary_path",
            ):
                value = iteration.get(field)
                if isinstance(value, str) and value:
                    expected.append(Path(value))
            for list_field in ("worker_prompt_paths", "expected_result_paths", "result_paths"):
                for value in string_list(iteration.get(list_field)):
                    expected.append(Path(value))
    seen: set[str] = set()
    deduped: list[Path] = []
    for path in expected:
        key = str(path)
        if key not in seen:
            seen.add(key)
            deduped.append(path)
    return deduped


def artifact_index_payload(state_path: Path, state: dict[str, Any]) -> dict[str, Any]:
    workflow_root = Path(state["workflow_root"])
    update_lock_path = state_path.with_name(f"{state_path.name}.update.lock").resolve()
    expected_paths = expected_state_artifact_paths(state_path, state)
    expected_set = {str(path.resolve()) for path in expected_paths}
    artifacts: list[dict[str, Any]] = []
    missing: list[dict[str, Any]] = []
    raw_context_violations: list[dict[str, Any]] = []
    unexpected: list[dict[str, Any]] = []
    if workflow_root.exists():
        for path in sorted(item for item in workflow_root.rglob("*") if item.is_file()):
            if path.resolve() == update_lock_path:
                continue
            rel = relative_path(path, workflow_root)
            kind = artifact_kind_for(rel)
            raw_payload = kind in RAW_ARTIFACT_KINDS or any(token in path.name.lower() for token in ("raw", "transcript", "result-dump"))
            context_safe = kind in CONTEXT_SAFE_ARTIFACT_KINDS and not raw_payload
            item = {
                "artifact_id": f"artifact-{short_hash(rel)}",
                "kind": kind,
                "path": str(path),
                "relative_path": rel,
                "exists": True,
                "size_bytes": path.stat().st_size,
                "sha256": file_sha256(path),
                "context_safe": context_safe,
                "raw_payload": raw_payload,
            }
            artifacts.append(item)
            if kind == "unknown":
                unexpected.append(item)
            if raw_payload and "codex_context" in path.parts:
                raw_context_violations.append(item)
    for path in expected_paths:
        if not path.exists():
            missing.append(
                {
                    "path": str(path),
                    "relative_path": relative_path(path, workflow_root),
                    "exists": False,
                    "reason": "state_reference_missing",
                }
            )
    return {
        "status": "artifact_index_built",
        "workflow_id": state.get("workflow_id", ""),
        "run_id": state.get("run_id", ""),
        "workflow_root": str(workflow_root),
        "raw_evidence_policy": "artifact-root-only",
        "artifacts": artifacts,
        "missing_expected_artifacts": missing,
        "unexpected_artifacts": unexpected,
        "raw_context_violations": raw_context_violations,
        "expected_artifact_count": len(expected_set),
        "artifact_count": len(artifacts),
    }


def artifact_index_markdown(payload: dict[str, Any]) -> str:
    rows = "\n".join(
        f"| {md_cell(item.get('kind'))} | {md_cell(item.get('relative_path'))} | {item.get('size_bytes', 0)} | {md_cell(item.get('sha256'))} | {md_cell(item.get('context_safe'))} | {md_cell(item.get('raw_payload'))} |"
        for item in payload.get("artifacts", [])
    )
    rows = rows or "| - | - | 0 | - | - | - |"
    return (
        "# Artifact Index\n\n"
        f"- workflow_id: {payload.get('workflow_id', '')}\n"
        f"- run_id: {payload.get('run_id', '')}\n"
        f"- workflow_root: {payload.get('workflow_root', '')}\n"
        f"- raw_evidence_policy: {payload.get('raw_evidence_policy', 'artifact-root-only')}\n"
        f"- missing_expected_artifacts: {len(payload.get('missing_expected_artifacts', []))}\n"
        f"- raw_context_violations: {len(payload.get('raw_context_violations', []))}\n\n"
        "## Artifacts\n\n"
        "| kind | relative_path | size_bytes | sha256 | context_safe | raw_payload |\n"
        "|---|---|---:|---|---|---|\n"
        f"{rows}\n\n"
        "This Markdown artifact lists paths, sizes and hashes only. It does not include raw result payloads, raw evidence, logs or prompt bodies.\n"
    )


def build_artifact_index(state_path: Path) -> dict[str, Any]:
    state = load_state(state_path)
    root = Path(state["workflow_root"])
    payload = artifact_index_payload(state_path, state)
    json_path = root / "artifact_index.json"
    md_path = root / "artifact_index.md"
    write_json(json_path, payload)
    write_text(md_path, artifact_index_markdown(payload))
    state["artifact_index_path"] = str(json_path)
    state["artifact_index_md_path"] = str(md_path)
    save_state(state_path, state)
    return {**payload, "artifact_index_path": str(json_path), "artifact_index_md_path": str(md_path)}


def json_contains_true_key(value: Any, key_name: str) -> bool:
    if isinstance(value, dict):
        for key, child in value.items():
            if key == key_name and child is True:
                return True
            if json_contains_true_key(child, key_name):
                return True
    if isinstance(value, list):
        return any(json_contains_true_key(child, key_name) for child in value)
    return False


def json_key_true_paths(root: Path, key_name: str) -> list[str]:
    matches: list[str] = []
    if not root.exists():
        return matches
    for path in sorted(root.rglob("*.json")):
        try:
            data = load_json(path)
        except Exception:
            continue
        if json_contains_true_key(data, key_name):
            matches.append(str(path))
    return matches


def specific_project_name_pattern() -> re.Pattern[str]:
    return re.compile("Open" + "Test|open" + "test|OPEN" + "_TEST|open" + "-test")


def scan_specific_project_terms(paths: list[Path]) -> list[str]:
    pattern = specific_project_name_pattern()
    matches: list[str] = []
    for base in paths:
        if not base.exists():
            continue
        iterable = [base] if base.is_file() else sorted(path for path in base.rglob("*") if path.is_file())
        for path in iterable:
            if ".git" in path.parts or "__pycache__" in path.parts:
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            if pattern.search(text):
                matches.append(str(path))
    return matches


def context_root_from_state(state: dict[str, Any]) -> Path | None:
    runtime_root = Path(state.get("runtime_root", ""))
    if not runtime_root:
        return None
    artifact_root = runtime_root.parent
    implementation_root = artifact_root.parent
    return implementation_root / "codex_context"


def scan_raw_context_violations(state: dict[str, Any]) -> list[str]:
    context_root = context_root_from_state(state)
    if not context_root or not context_root.exists():
        return []
    violations: list[str] = []
    raw_name_tokens = ("raw", "transcript", "result-dump", "worker-result", "host-worker-result")
    for path in sorted(item for item in context_root.rglob("*") if item.is_file()):
        rel = relative_path(path, context_root)
        if rel.startswith("wuyong-runtime-foundation/selftests/"):
            continue
        if any(token in path.name.lower() for token in raw_name_tokens):
            violations.append(str(path))
    return violations


def audit_markdown(payload: dict[str, Any]) -> str:
    warning_rows = "\n".join(f"- {md_cell(item)}" for item in payload.get("warnings", [])) or "- none"
    blocker_rows = "\n".join(f"- {md_cell(item)}" for item in payload.get("blockers", [])) or "- none"
    return (
        "# Workflow Audit\n\n"
        f"- workflow_id: {payload.get('workflow_id', '')}\n"
        f"- audit_status: {payload.get('audit_status', '')}\n"
        f"- resume_readiness: {payload.get('resume_readiness', '')}\n"
        f"- recommended_next_action: {payload.get('recommended_next_action', '')}\n"
        f"- artifact_index_path: {payload.get('artifact_index_path', '')}\n"
        f"- raw_evidence_policy: artifact-root-only\n\n"
        "## Blockers\n\n"
        f"{blocker_rows}\n\n"
        "## Warnings\n\n"
        f"{warning_rows}\n\n"
        "This Markdown audit links paths and statuses only. Recovered state is not verified state, and audit output does not replace Verification Gate evidence.\n"
    )


def audit_workflow(state_path: Path) -> dict[str, Any]:
    state = load_state(state_path)
    root = Path(state["workflow_root"])
    artifact_index = build_artifact_index(state_path)
    state = load_state(state_path)
    contract = load_json(Path(state["contract_path"])) if state.get("contract_path") and Path(state["contract_path"]).exists() else {}
    warnings: list[str] = []
    blockers: list[str] = []
    missing_artifacts = artifact_index.get("missing_expected_artifacts", [])
    stale_state_refs = [item.get("path", "") for item in missing_artifacts]
    if missing_artifacts:
        warnings.append("state references missing artifacts")
    raw_context_violations = [item.get("path", "") for item in artifact_index.get("raw_context_violations", [])]
    raw_context_violations.extend(scan_raw_context_violations(state))
    if raw_context_violations:
        blockers.append("raw evidence-like files found in codex_context")
    verified_completion_paths = json_key_true_paths(root, "verified_completion")
    if verified_completion_paths:
        blockers.append("verified_completion=true found in workflow artifacts")
    if contract.get("external_agent_driver_enabled") is True or json_contains_true_key(state, "external_agent_driver_enabled"):
        blockers.append("external-agent-driver enabled")
    if json_contains_true_key(contract, "worker_commit_allowed") or json_contains_true_key(state, "worker_commit_allowed"):
        blockers.append("worker commit allowed")
    if json_contains_true_key(contract, "worker_push_allowed") or json_contains_true_key(state, "worker_push_allowed"):
        blockers.append("worker push allowed")
    closeout_json_path = root / "closeout.json"
    if closeout_json_path.exists():
        closeout_data = load_json(closeout_json_path)
        closed_done = closeout_data.get("status") == "closed_done" or closeout_data.get("completion_decision") == "done"
        evidence_missing = closeout_data.get("verification_evidence_status") != "present"
        if closed_done and evidence_missing:
            blockers.append("closeout done without Verification Gate evidence")
        if closeout_data.get("status", "").startswith("closed_") and not state.get("status", "").startswith("closed_"):
            warnings.append("closeout artifact exists but workflow state status is not closed")
    if state.get("worker_results") and not state.get("finding_index_path"):
        warnings.append("worker results exist but finding_index_path is empty")
    if state.get("finding_index_path") and Path(state["finding_index_path"]).exists():
        finding_index = load_json(Path(state["finding_index_path"]))
        if len(finding_index.get("findings", {})) == 0 and state.get("worker_results"):
            warnings.append("finding index has no findings while worker results exist")
    if state.get("evidence_ledger_path") and Path(state["evidence_ledger_path"]).exists():
        ledger = load_json(Path(state["evidence_ledger_path"]))
        if state.get("worker_results") and not ledger.get("evidence_items"):
            warnings.append("evidence ledger has no evidence items while worker results exist")
    if state.get("conflict_matrix_path") and Path(state["conflict_matrix_path"]).exists():
        conflict_matrix = load_json(Path(state["conflict_matrix_path"]))
        if state.get("verifier_results") and not isinstance(conflict_matrix.get("conflicts", []), list):
            warnings.append("conflict matrix malformed")
    pending_workers = pending_worker_items(state, state_path, root / "incoming")
    pending_verifiers = pending_verifier_items(state, state_path, root / "incoming")
    pending_loop_results: list[str] = []
    if state.get("loop_state_path") and Path(state["loop_state_path"]).exists():
        loop_state = load_json(Path(state["loop_state_path"]))
        for iteration in loop_state.get("iterations", []):
            expected = set(string_list(iteration.get("expected_result_paths")))
            collected = set(string_list(iteration.get("result_paths")))
            missing = sorted(expected - collected)
            pending_loop_results.extend(missing)
            for field in ("iteration_plan_path", "evaluation_path"):
                value = iteration.get(field)
                if value and not Path(value).exists():
                    warnings.append(f"loop iteration artifact missing: {field}")
    if pending_loop_results:
        warnings.append("loop has pending iteration results")
    specific_term_paths = scan_specific_project_terms([root, Path(__file__).resolve().parents[1]])
    if specific_term_paths:
        blockers.append("concrete project-specific term found")
    if blockers:
        audit_status = "blocked"
        resume_readiness = "blocked"
        recommended = "inspect workflow_audit.md and repair only safe state references"
    elif warnings or pending_loop_results:
        audit_status = "warnings"
        resume_readiness = "partial"
        recommended = "repair-workflow-state --mode dry-run" if stale_state_refs else workflow_status_payload(state_path)["next_action"]
    else:
        audit_status = "clean"
        resume_readiness = "ready"
        recommended = workflow_status_payload(state_path)["next_action"]
    payload = {
        "status": "workflow_audited",
        "workflow_id": state.get("workflow_id", ""),
        "run_id": state.get("run_id", ""),
        "audit_status": audit_status,
        "warnings": warnings,
        "blockers": blockers,
        "missing_artifacts": missing_artifacts,
        "stale_state_refs": stale_state_refs,
        "raw_context_violations": raw_context_violations,
        "verification_risks": [
            "cache result cannot replace Verification Gate",
            "recovered state is not verified state",
        ],
        "verified_completion_paths": verified_completion_paths,
        "pending_worker_results": pending_workers,
        "pending_verifier_results": pending_verifiers,
        "pending_loop_results": pending_loop_results,
        "resume_readiness": resume_readiness,
        "recommended_next_action": recommended,
        "artifact_index_path": artifact_index.get("artifact_index_path", ""),
        "artifact_index_md_path": artifact_index.get("artifact_index_md_path", ""),
        "raw_evidence_policy": "artifact-root-only",
    }
    json_path = root / "workflow_audit.json"
    md_path = root / "workflow_audit.md"
    write_json(json_path, payload)
    write_text(md_path, audit_markdown(payload))
    state["workflow_audit_path"] = str(json_path)
    state["workflow_audit_md_path"] = str(md_path)
    state["audit_status"] = audit_status
    state["resume_readiness"] = resume_readiness
    save_state(state_path, state)
    return {**payload, "workflow_audit_path": str(json_path), "workflow_audit_md_path": str(md_path)}


def pending_loop_results_for_state(state: dict[str, Any]) -> list[dict[str, str]]:
    results: list[dict[str, str]] = []
    if not state.get("loop_state_path") or not Path(state["loop_state_path"]).exists():
        return results
    loop_state = load_json(Path(state["loop_state_path"]))
    for iteration in loop_state.get("iterations", []):
        collected = set(string_list(iteration.get("result_paths")))
        for path in string_list(iteration.get("expected_result_paths")):
            if path not in collected:
                results.append({"iteration_id": iteration.get("iteration_id", ""), "expected_result_path": path})
    return results


def resume_packet_markdown(payload: dict[str, Any]) -> str:
    return (
        "# Workflow Resume Packet\n\n"
        f"- workflow_id: {payload.get('workflow_id', '')}\n"
        f"- run_id: {payload.get('run_id', '')}\n"
        f"- workflow_status: {payload.get('workflow_status', '')}\n"
        f"- resume_readiness: {payload.get('resume_readiness', '')}\n"
        f"- recommended_next_action: {payload.get('recommended_next_action', '')}\n"
        f"- recommended_command: {payload.get('recommended_command', '')}\n"
        f"- execution_claim: {payload.get('execution_claim', 'not_executed')}\n"
        f"- raw_evidence_policy: {payload.get('raw_evidence_policy', 'artifact-root-only')}\n\n"
        "## Artifact Links\n\n"
        f"- artifact_index_path: {payload.get('artifact_index_path', '')}\n"
        f"- workflow_audit_path: {payload.get('workflow_audit_path', '')}\n"
        f"- host_delegation_packet_path: {payload.get('host_delegation_packet_path', '')}\n"
        f"- result_intake_manifest_path: {payload.get('result_intake_manifest_path', '')}\n"
        f"- loop_state_path: {payload.get('loop_state_path', '')}\n"
        f"- closeout_path: {payload.get('closeout_path', '')}\n\n"
        "Resume packet is a context-safe continuation guide only. It does not execute workflow, recover evidence, verify results, or mark workflow done.\n"
    )


def export_resume_packet(state_path: Path) -> dict[str, Any]:
    audit = audit_workflow(state_path)
    state = load_state(state_path)
    status_payload = workflow_status_payload(state_path)
    next_action = next_action_payload(state_path)
    root = Path(state["workflow_root"])
    payload = {
        "status": "resume_packet_ready",
        "workflow_id": state.get("workflow_id", ""),
        "run_id": state.get("run_id", ""),
        "workflow_status": status_payload.get("workflow_status", ""),
        "resume_readiness": audit.get("resume_readiness", "partial"),
        "recommended_next_action": audit.get("recommended_next_action", next_action.get("next_action", "")),
        "recommended_command": next_action.get("recommended_command", ""),
        "required_human_review": bool(audit.get("blockers")),
        "pending_worker_results": audit.get("pending_worker_results", []),
        "pending_verifier_results": audit.get("pending_verifier_results", []),
        "pending_loop_results": pending_loop_results_for_state(state),
        "artifact_index_path": audit.get("artifact_index_path", ""),
        "workflow_audit_path": audit.get("workflow_audit_path", ""),
        "host_delegation_packet_path": state.get("host_delegation_packet_path", ""),
        "result_intake_manifest_path": state.get("result_intake_manifest_path", ""),
        "loop_state_path": state.get("loop_state_path", ""),
        "closeout_path": state.get("closeout_path", ""),
        "raw_evidence_policy": "artifact-root-only",
        "execution_claim": "not_executed",
    }
    json_path = root / "resume_packet.json"
    md_path = root / "resume_packet.md"
    write_json(json_path, payload)
    write_text(md_path, resume_packet_markdown(payload))
    state["resume_packet_path"] = str(json_path)
    state["resume_packet_md_path"] = str(md_path)
    save_state(state_path, state)
    return {**payload, "resume_packet_path": str(json_path), "resume_packet_md_path": str(md_path)}


def repair_plan_for_state(state_path: Path, state: dict[str, Any]) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    root = Path(state["workflow_root"])
    repairs: list[dict[str, str]] = []
    blocked: list[dict[str, str]] = []
    for field, relative in REPAIRABLE_STATE_PATHS.items():
        candidate = root / relative
        current = str(state.get(field) or "")
        current_exists = bool(current) and Path(current).exists()
        if candidate.exists() and not current_exists:
            repairs.append({"field": field, "value": str(candidate), "reason": "artifact_exists_state_reference_missing"})
    if state.get("worker_results") and not state.get("finding_index_path") and not (root / "finding_index.json").exists():
        blocked.append({"field": "finding_index_path", "reason": "cannot_repair_missing_finding_index_without_artifact"})
    if state.get("verifier_results") and not state.get("evidence_ledger_path") and not (root / "evidence_ledger.json").exists():
        blocked.append({"field": "evidence_ledger_path", "reason": "cannot_repair_missing_evidence_ledger_without_artifact"})
    closeout_json = root / "closeout.json"
    if closeout_json.exists():
        closeout_data = load_json(closeout_json)
        if closeout_data.get("status") == "closed_done" and closeout_data.get("verification_evidence_status") != "present":
            blocked.append({"field": "closeout_path", "reason": "cannot_repair_done_closeout_without_verification_evidence"})
    return repairs, blocked


def repair_workflow_state(state_path: Path, mode: str) -> dict[str, Any]:
    state = load_state(state_path)
    repairs, blocked_repairs = repair_plan_for_state(state_path, state)
    state_written = False
    if mode == "apply":
        for repair in repairs:
            state[repair["field"]] = repair["value"]
        save_state(state_path, state)
        state_written = bool(repairs)
    return {
        "status": "workflow_repaired" if mode == "apply" else "workflow_repair_planned",
        "mode": mode,
        "repairs": repairs,
        "blocked_repairs": blocked_repairs,
        "state_written": state_written,
        "raw_evidence_policy": "artifact-root-only",
        "recovered_state_is_verified_state": False,
    }


def checkpoint_summary_markdown(payload: dict[str, Any]) -> str:
    return (
        "# Workflow Checkpoint Summary\n\n"
        f"- workflow_id: {payload.get('workflow_id', '')}\n"
        f"- run_id: {payload.get('run_id', '')}\n"
        f"- current_status: {payload.get('current_status', '')}\n"
        f"- pattern: {payload.get('pattern', '')}\n"
        f"- work_unit_count: {payload.get('work_unit_count', 0)}\n"
        f"- worker_result_count: {payload.get('result_counts', {}).get('worker_results', 0)}\n"
        f"- verifier_result_count: {payload.get('result_counts', {}).get('verifier_results', 0)}\n"
        f"- conflict_count: {payload.get('conflict_count', 0)}\n"
        f"- loop_status: {payload.get('loop_status', '')}\n"
        f"- ref_matrix_status: {payload.get('ref_matrix_analysis_status', '')}\n"
        f"- next_action: {payload.get('next_action', '')}\n"
        f"- artifact_index_path: {payload.get('artifact_index_path', '')}\n"
        f"- resume_packet_path: {payload.get('resume_packet_path', '')}\n"
        f"- verification_status: {payload.get('verification_status', '')}\n\n"
        "This checkpoint is context-safe and does not include raw output, prompt bodies, raw results, or evidence payloads. It is not a Verification Gate result.\n"
    )


def export_checkpoint_summary(state_path: Path) -> dict[str, Any]:
    resume = export_resume_packet(state_path)
    state = load_state(state_path)
    status_payload = workflow_status_payload(state_path)
    root = Path(state["workflow_root"])
    finding_summary: dict[str, Any] = {}
    if state.get("synthesis_json_path") and Path(state["synthesis_json_path"]).exists():
        finding_summary = load_json(Path(state["synthesis_json_path"])).get("finding_summary", {})
    conflict_count = 0
    if state.get("conflict_matrix_path") and Path(state["conflict_matrix_path"]).exists():
        conflict_count = len(load_json(Path(state["conflict_matrix_path"])).get("conflicts", []))
    verification_status = "not_run"
    closeout_json = root / "closeout.json"
    if closeout_json.exists():
        closeout_data = load_json(closeout_json)
        verification_status = closeout_data.get("verification_result_status", closeout_data.get("verification_evidence_status", "unknown"))
    payload = {
        "status": "checkpoint_summary_ready",
        "workflow_id": state.get("workflow_id", ""),
        "run_id": state.get("run_id", ""),
        "current_status": status_payload.get("workflow_status", ""),
        "pattern": state.get("pattern", ""),
        "work_unit_count": len(state.get("work_units", [])),
        "result_counts": {
            "worker_results": len(state.get("worker_results", {})),
            "verifier_results": len(state.get("verifier_results", {})),
        },
        "finding_summary": finding_summary,
        "conflict_count": conflict_count,
        "loop_status": status_payload.get("loop_status", ""),
        "ref_matrix_analysis_status": state.get("ref_matrix_analysis_status", ""),
        "next_action": status_payload.get("next_action", ""),
        "artifact_index_path": resume.get("artifact_index_path", ""),
        "resume_packet_path": resume.get("resume_packet_path", ""),
        "verification_status": verification_status,
        "raw_evidence_policy": "artifact-root-only",
        "checkpoint_is_verification_gate": False,
    }
    json_path = root / "checkpoint_summary.json"
    md_path = root / "checkpoint_summary.md"
    write_json(json_path, payload)
    write_text(md_path, checkpoint_summary_markdown(payload))
    state["checkpoint_summary_path"] = str(json_path)
    state["checkpoint_summary_md_path"] = str(md_path)
    save_state(state_path, state)
    return {**payload, "checkpoint_summary_path": str(json_path), "checkpoint_summary_md_path": str(md_path)}


def workflowd_script() -> Path:
    return Path(__file__).resolve().with_name("workflowd.py")


def run_workflowd(args: list[str]) -> dict[str, Any]:
    proc = subprocess.run([sys.executable, str(workflowd_script()), *args], text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    try:
        payload = json.loads(proc.stdout) if proc.stdout.strip() else {}
    except json.JSONDecodeError:
        payload = {}
    if proc.returncode != 0:
        payload.setdefault("status", "FAIL")
        payload.setdefault("stderr", proc.stderr.strip())
    return payload


def runtime_root_from_state(state_path: Path) -> Path:
    state = load_state(state_path)
    runtime_root = state.get("runtime_root")
    if not runtime_root:
        raise ValueError("workflow state missing runtime_root")
    return Path(str(runtime_root)).resolve()


def managed_auto_mode(state: dict[str, Any]) -> bool:
    return str(state.get("workflow_execution_mode") or "manual").startswith("managed-auto")


def write_policy_missing(state: dict[str, Any]) -> bool:
    mode = str(state.get("workflow_execution_mode") or "manual")
    if mode not in {"managed-auto-within-contract", "managed-auto-gated"}:
        return False
    has_write_unit = any(str(unit.get("resource_class") or "readonly") != "readonly" for unit in state.get("work_units", []) if isinstance(unit, dict))
    if not has_write_unit:
        return False
    contract = load_json(Path(state["contract_path"])) if state.get("contract_path") else {}
    if not contract.get("allowed_files") or not contract.get("no_touch") or not contract.get("verification_command"):
        return True
    return str(contract.get("policy_decision") or state.get("policy_decision") or "") != "allow"


def auto_run(state_path: Path, driver: str, max_ticks: int) -> dict[str, Any]:
    state = load_state(state_path)
    runtime_root_value = str(state.get("runtime_root") or "")
    if not runtime_root_value:
        return {
            "status": "planning_required",
            "error_code": "runtime_root_missing",
            "message": "workflow state must include runtime_root",
            "recoverability": "plan-workflow-first",
        }
    runtime_root = Path(runtime_root_value).resolve()
    if write_policy_missing(state):
        return {
            "status": "planning_required",
            "auto_run_status": "request-policy-decision",
            "workflow_state": str(state_path),
            "workflow_execution_mode": state.get("workflow_execution_mode", "manual"),
            "next_action": "request-policy-decision",
            "ticks": 0,
            "pending_agents": 0,
            "ingested_results": [],
        }
    ticks: list[dict[str, Any]] = []
    pending_agents = 0
    ingested_results: list[Any] = []
    blocked_reason = ""
    hard_failure: dict[str, Any] | None = None
    for _ in range(max(1, max_ticks)):
        result = run_workflowd(
            [
                "run-once",
                "--workflow-state",
                str(state_path),
                "--runtime-root",
                str(runtime_root),
                "--driver",
                driver,
                "--format",
                "json",
            ]
        )
        ticks.append(result)
        pending_agents = int(result.get("pending_agents") or pending_agents or 0)
        ingested_results.extend(as_list(result.get("ingested_results")))
        if result.get("blocked_reason") and not blocked_reason:
            blocked_reason = str(result.get("blocked_reason"))
        if (
            result.get("status") == "workflowd_packet_export_failed"
            or result.get("error_code") == "host_delegation_packet_export_failed"
        ):
            hard_failure = result
            break
        if result.get("status") in {"auto_agent_driver_required", "host_capability_required"}:
            break
    if hard_failure:
        return {
            "status": "auto_run_failed",
            "auto_run_status": "auto_run_failed",
            "error_code": str(hard_failure.get("error_code") or "workflowd_run_once_failed"),
            "message": str(hard_failure.get("message") or "workflowd run-once failed"),
            "recoverability": str(hard_failure.get("recoverability") or "inspect-workflow-state-and-retry"),
            "workflow_state": str(state_path),
            "workflow_execution_mode": state.get("workflow_execution_mode", "manual"),
            "driver": driver,
            "ticks": len(ticks),
            "tick_results": ticks,
            "pending_agents": pending_agents,
            "ingested_results": ingested_results,
            "blocked_reason": blocked_reason or str(hard_failure.get("status") or "workflowd_run_once_failed"),
            "next_action": str(hard_failure.get("next_action") or "inspect-workflow-state-and-retry"),
            "recommended_command": str(hard_failure.get("recommended_command") or ""),
            "execution_claim": "not_executed",
            "verified_completion": False,
        }
    next_action = next_action_payload(state_path)
    status_value = "auto_agent_driver_required" if blocked_reason else "auto_run_ready"
    if blocked_reason == "host_capability_required":
        status_value = "host_capability_required"
    state = load_state(state_path)
    state["auto_agent_driver_status"] = blocked_reason
    save_state(state_path, state)
    return {
        "status": status_value,
        "auto_run_status": status_value,
        "workflow_state": str(state_path),
        "workflow_execution_mode": state.get("workflow_execution_mode", "manual"),
        "driver": driver,
        "ticks": len(ticks),
        "tick_results": ticks,
        "pending_agents": pending_agents,
        "ingested_results": ingested_results,
        "blocked_reason": blocked_reason,
        "next_action": "configure-auto-agent-driver" if blocked_reason == "host_capability_required" else next_action.get("next_action", ""),
        "recommended_command": next_action.get("recommended_command", ""),
        "execution_claim": "not_executed",
        "verified_completion": False,
    }


def start_background_runtime(state_path: Path, driver: str) -> dict[str, Any]:
    state = load_state(state_path)
    runtime_root_value = str(state.get("runtime_root") or "")
    if not runtime_root_value:
        return {"status": "planning_required", "error_code": "runtime_root_missing", "next_action": "plan-workflow"}
    runtime_root = Path(runtime_root_value).resolve()
    if not managed_auto_mode(state):
        return {
            "status": "planning_required",
            "error_code": "workflow_execution_mode_manual",
            "message": "background runtime starts only for explicit managed-auto workflow mode",
            "next_action": "request-explicit-workflow-auto-mode",
        }
    return run_workflowd(
        [
            "start",
            "--workflow-state",
            str(state_path),
            "--runtime-root",
            str(runtime_root),
            "--driver",
            driver,
            "--format",
            "json",
        ]
    )


def run_dry(contract: Path, implementation_root: Path, runtime_root: Path) -> dict[str, Any]:
    planned = plan_workflow(contract, implementation_root, runtime_root)
    if planned.get("status") != "planned":
        return planned
    emitted = emit_worker_prompts(Path(planned["workflow_state"]))
    if emitted.get("status") != "worker_wave_ready":
        return emitted
    packet = host_delegation_packet(Path(planned["workflow_state"]))
    return {
        "status": "host_delegation_required",
        "workflow_state": planned["workflow_state"],
        "pattern": planned.get("pattern", ""),
        "workflow_pattern_status": planned.get("workflow_pattern_status", ""),
        "skeleton_only": planned.get("skeleton_only", False),
        "automatic_loop_execution": planned.get("automatic_loop_execution"),
        "execution_claim": "not_executed",
        "primitive_sequence": load_json(Path(planned["pattern_plan_path"])).get("primitive_sequence", []),
        "prompt_packet_count": emitted["prompt_packet_count"],
        "host_delegation_packet_path": packet.get("host_delegation_packet_path", ""),
        "host_delegation_packet_md_path": packet.get("host_delegation_packet_md_path", ""),
        "result_intake_manifest_path": packet.get("result_intake_manifest_path", ""),
        "result_intake_manifest_md_path": packet.get("result_intake_manifest_md_path", ""),
        "next_action": "host_delegate_workers",
    }


def main() -> int:
    argv = sys.argv[1:]
    if "--format" in argv:
        idx = argv.index("--format")
        if idx + 1 < len(argv):
            value = argv[idx + 1]
            del argv[idx : idx + 2]
            argv = ["--format", value, *argv]
    parser = argparse.ArgumentParser(prog="workflow_orchestrator.py")
    parser.add_argument("--format", choices=("json", "text"), default="json")
    parser.add_argument("--strict-exit", action="store_true", help="Return non-zero for blocked, unverified, out-of-scope, or host-capability-required terminal states")
    parser.add_argument("--pipeline-exit", action="store_true", help="Return zero when a structured workflow result was emitted")
    sub = parser.add_subparsers(dest="cmd")

    validate = sub.add_parser("validate-contract")
    validate.add_argument("--contract", required=True)

    plan = sub.add_parser("plan")
    plan.add_argument("--contract", required=True)
    plan.add_argument("--implementation-root", required=True)
    plan.add_argument("--runtime-root", required=True)

    emit_cmd = sub.add_parser("emit-worker-prompts")
    emit_cmd.add_argument("--workflow-state", required=True)

    packet_cmd = sub.add_parser("export-host-delegation-packet")
    packet_cmd.add_argument("--workflow-state", required=True)
    packet_cmd.add_argument("--output", required=False)

    intake_cmd = sub.add_parser("export-result-intake-manifest")
    intake_cmd.add_argument("--workflow-state", required=True)
    intake_cmd.add_argument("--output", required=False)

    status_cmd = sub.add_parser("status")
    status_cmd.add_argument("--workflow-state", required=True)

    next_action_cmd = sub.add_parser("next-action")
    next_action_cmd.add_argument("--workflow-state", required=True)

    assignment_event = sub.add_parser("record-worker-assignment-event")
    assignment_event.add_argument("--workflow-state", required=True)
    assignment_event.add_argument("--event", choices=("dispatched", "completed", "failed", "closed", "cancelled", "cleaned", "stale"), required=True)
    assignment_event.add_argument("--work-unit-id", required=True)
    assignment_event.add_argument("--assignment-id", required=True)
    assignment_event.add_argument("--runtime-agent-id", default="")
    assignment_event.add_argument("--spawn-call-id", default="")
    assignment_event.add_argument("--dispatch-method", choices=("followup_task", "spawn_agent", "auto-driver", ""), default="")
    assignment_event.add_argument("--requeue-allowed", action="store_true")

    ingest_worker = sub.add_parser("ingest-worker-result")
    assignment_event._option_string_actions["--event"].choices = ("dispatched", "reattached", "completed", "failed", "closed", "cancelled", "cleaned", "stale")
    ingest_worker.add_argument("--workflow-state", required=True)
    ingest_worker.add_argument("--result", required=True)

    verifier = sub.add_parser("build-verifier-wave")
    verifier.add_argument("--workflow-state", required=True)

    finding_index = sub.add_parser("build-finding-index")
    finding_index.add_argument("--workflow-state", required=True)

    evidence_ledger = sub.add_parser("build-evidence-ledger")
    evidence_ledger.add_argument("--workflow-state", required=True)

    conflict_matrix = sub.add_parser("build-conflict-matrix")
    conflict_matrix.add_argument("--workflow-state", required=True)

    finding_gate = sub.add_parser("evaluate-finding-gate")
    finding_gate.add_argument("--workflow-state", required=True)

    ref_matrix = sub.add_parser("build-ref-matrix")
    ref_matrix.add_argument("--workflow-state", required=True)

    ref_worktrees = sub.add_parser("plan-ref-worktrees")
    ref_worktrees.add_argument("--workflow-state", required=True)
    ref_worktrees.add_argument("--repo", required=True)
    ref_worktrees.add_argument("--refs", required=True)

    ref_cache = sub.add_parser("build-ref-cache-manifest")
    ref_cache.add_argument("--workflow-state", required=True)

    ref_history = sub.add_parser("synthesize-ref-history")
    ref_history.add_argument("--workflow-state", required=True)

    init_loop = sub.add_parser("initialize-loop")
    init_loop.add_argument("--workflow-state", required=True)

    plan_loop = sub.add_parser("plan-next-iteration")
    plan_loop.add_argument("--workflow-state", required=True)

    export_loop = sub.add_parser("export-loop-delegation")
    export_loop.add_argument("--workflow-state", required=True)
    export_loop.add_argument("--iteration-id", required=True)

    ingest_loop = sub.add_parser("ingest-loop-result")
    ingest_loop.add_argument("--workflow-state", required=True)
    ingest_loop.add_argument("--iteration-id", required=True)
    ingest_loop.add_argument("--result", required=True)

    evaluate_loop = sub.add_parser("evaluate-loop-iteration")
    evaluate_loop.add_argument("--workflow-state", required=True)
    evaluate_loop.add_argument("--iteration-id", required=True)

    wait_loop = sub.add_parser("plan-loop-wait")
    wait_loop.add_argument("--workflow-state", required=True)
    wait_loop.add_argument("--iteration-id", required=False, default="")

    event_loop = sub.add_parser("ingest-loop-event")
    event_loop.add_argument("--workflow-state", required=True)
    event_loop.add_argument("--event", required=True)

    loop_status = sub.add_parser("loop-status")
    loop_status.add_argument("--workflow-state", required=True)

    loop_synth = sub.add_parser("synthesize-loop")
    loop_synth.add_argument("--workflow-state", required=True)

    artifact_index_cmd = sub.add_parser("build-artifact-index")
    artifact_index_cmd.add_argument("--workflow-state", required=True)

    audit_cmd = sub.add_parser("audit-workflow")
    audit_cmd.add_argument("--workflow-state", required=True)

    resume_cmd = sub.add_parser("export-resume-packet")
    resume_cmd.add_argument("--workflow-state", required=True)

    repair_cmd = sub.add_parser("repair-workflow-state")
    repair_cmd.add_argument("--workflow-state", required=True)
    repair_cmd.add_argument("--mode", choices=("dry-run", "apply"), required=True)

    checkpoint_cmd = sub.add_parser("export-checkpoint-summary")
    checkpoint_cmd.add_argument("--workflow-state", required=True)

    ingest_verifier = sub.add_parser("ingest-verifier-result")
    ingest_verifier.add_argument("--workflow-state", required=True)
    ingest_verifier.add_argument("--result", required=True)

    synth = sub.add_parser("synthesize")
    synth.add_argument("--workflow-state", required=True)

    close = sub.add_parser("closeout")
    close.add_argument("--workflow-state", required=True)
    close.add_argument("--verification-result", required=True)

    dry = sub.add_parser("run-dry")
    dry.add_argument("--contract", required=True)
    dry.add_argument("--implementation-root", required=True)
    dry.add_argument("--runtime-root", required=True)

    auto = sub.add_parser("auto-run")
    auto.add_argument("--workflow-state", required=True)
    auto.add_argument("--driver", default="auto-host-readonly")
    auto.add_argument("--max-ticks", type=int, default=1)

    start_bg = sub.add_parser("start-background-runtime")
    start_bg.add_argument("--workflow-state", required=True)
    start_bg.add_argument("--driver", default="auto-host-readonly")

    stop_bg = sub.add_parser("stop-background-runtime")
    stop_bg.add_argument("--runtime-root", required=True)

    bg_status = sub.add_parser("background-runtime-status")
    bg_status.add_argument("--runtime-root", required=True)

    args = parser.parse_args(argv)
    global CLI_EXIT_STRICT, CLI_EXIT_PIPELINE
    CLI_EXIT_STRICT = bool(args.strict_exit)
    CLI_EXIT_PIPELINE = bool(args.pipeline_exit)
    try:
        if args.cmd == "validate-contract":
            return emit(validate_contract(Path(args.contract)), args.format)
        if args.cmd == "plan":
            return emit(plan_workflow(Path(args.contract), Path(args.implementation_root).resolve(), Path(args.runtime_root).resolve()), args.format)
        if args.cmd == "emit-worker-prompts":
            return emit(emit_worker_prompts(Path(args.workflow_state)), args.format)
        if args.cmd == "export-host-delegation-packet":
            output = Path(args.output) if args.output else None
            return emit(host_delegation_packet(Path(args.workflow_state), output), args.format)
        if args.cmd == "export-result-intake-manifest":
            output = Path(args.output) if args.output else None
            return emit(result_intake_manifest(Path(args.workflow_state), output), args.format)
        if args.cmd == "status":
            return emit(workflow_status_payload(Path(args.workflow_state)), args.format)
        if args.cmd == "next-action":
            return emit(next_action_payload(Path(args.workflow_state)), args.format)
        if args.cmd == "record-worker-assignment-event":
            return emit(
                record_worker_assignment_event(
                    Path(args.workflow_state),
                    event=args.event,
                    work_unit_id=args.work_unit_id,
                    assignment_id=args.assignment_id,
                    runtime_agent_id=args.runtime_agent_id,
                    spawn_call_id=args.spawn_call_id,
                    dispatch_method=args.dispatch_method,
                    requeue_allowed=args.requeue_allowed,
                ),
                args.format,
            )
        if args.cmd == "ingest-worker-result":
            return emit(ingest_worker_result(Path(args.workflow_state), Path(args.result)), args.format)
        if args.cmd == "build-verifier-wave":
            return emit(build_verifier_wave(Path(args.workflow_state)), args.format)
        if args.cmd == "build-finding-index":
            return emit(build_finding_index(Path(args.workflow_state)), args.format)
        if args.cmd == "build-evidence-ledger":
            return emit(build_evidence_ledger(Path(args.workflow_state)), args.format)
        if args.cmd == "build-conflict-matrix":
            return emit(build_conflict_matrix(Path(args.workflow_state)), args.format)
        if args.cmd == "evaluate-finding-gate":
            return emit(evaluate_finding_gate(Path(args.workflow_state)), args.format)
        if args.cmd == "build-ref-matrix":
            return emit(build_ref_matrix(Path(args.workflow_state)), args.format)
        if args.cmd == "plan-ref-worktrees":
            return emit(plan_ref_worktrees(Path(args.workflow_state), Path(args.repo), Path(args.refs)), args.format)
        if args.cmd == "build-ref-cache-manifest":
            return emit(build_ref_cache_manifest(Path(args.workflow_state)), args.format)
        if args.cmd == "synthesize-ref-history":
            return emit(synthesize_ref_history(Path(args.workflow_state)), args.format)
        if args.cmd == "initialize-loop":
            return emit(initialize_loop(Path(args.workflow_state)), args.format)
        if args.cmd == "plan-next-iteration":
            return emit(plan_next_iteration(Path(args.workflow_state)), args.format)
        if args.cmd == "export-loop-delegation":
            return emit(export_loop_delegation(Path(args.workflow_state), args.iteration_id), args.format)
        if args.cmd == "ingest-loop-result":
            return emit(ingest_loop_result(Path(args.workflow_state), args.iteration_id, Path(args.result)), args.format)
        if args.cmd == "evaluate-loop-iteration":
            return emit(evaluate_loop_iteration(Path(args.workflow_state), args.iteration_id), args.format)
        if args.cmd == "plan-loop-wait":
            return emit(plan_loop_wait(Path(args.workflow_state), args.iteration_id), args.format)
        if args.cmd == "ingest-loop-event":
            return emit(ingest_loop_event(Path(args.workflow_state), Path(args.event)), args.format)
        if args.cmd == "loop-status":
            return emit(loop_status_payload(Path(args.workflow_state)), args.format)
        if args.cmd == "synthesize-loop":
            return emit(synthesize_loop(Path(args.workflow_state)), args.format)
        if args.cmd == "build-artifact-index":
            return emit(build_artifact_index(Path(args.workflow_state)), args.format)
        if args.cmd == "audit-workflow":
            return emit(audit_workflow(Path(args.workflow_state)), args.format)
        if args.cmd == "export-resume-packet":
            return emit(export_resume_packet(Path(args.workflow_state)), args.format)
        if args.cmd == "repair-workflow-state":
            return emit(repair_workflow_state(Path(args.workflow_state), args.mode), args.format)
        if args.cmd == "export-checkpoint-summary":
            return emit(export_checkpoint_summary(Path(args.workflow_state)), args.format)
        if args.cmd == "ingest-verifier-result":
            return emit(ingest_verifier_result(Path(args.workflow_state), Path(args.result)), args.format)
        if args.cmd == "synthesize":
            return emit(synthesize(Path(args.workflow_state)), args.format)
        if args.cmd == "closeout":
            return emit(closeout(Path(args.workflow_state), Path(args.verification_result)), args.format)
        if args.cmd == "run-dry":
            return emit(run_dry(Path(args.contract), Path(args.implementation_root).resolve(), Path(args.runtime_root).resolve()), args.format)
        if args.cmd == "auto-run":
            return emit(auto_run(Path(args.workflow_state), args.driver, args.max_ticks), args.format)
        if args.cmd == "start-background-runtime":
            return emit(start_background_runtime(Path(args.workflow_state), args.driver), args.format)
        if args.cmd == "stop-background-runtime":
            return emit(run_workflowd(["stop", "--runtime-root", str(Path(args.runtime_root).resolve()), "--format", "json"]), args.format)
        if args.cmd == "background-runtime-status":
            return emit(run_workflowd(["status", "--runtime-root", str(Path(args.runtime_root).resolve()), "--format", "json"]), args.format)
    except Exception as exc:
        return fail("workflow_orchestrator_exception", str(exc), args.format, "inspect-input-or-runtime")
    return fail("unknown_command", "Unsupported workflow_orchestrator command", args.format)


if __name__ == "__main__":
    raise SystemExit(main())
