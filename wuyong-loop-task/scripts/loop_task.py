#!/usr/bin/env python3
"""Minimal deterministic validator for wuyong-loop-task contracts and results."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any


VALID_CHECKPOINT_MODES = {"every-iteration", "risk-gated", "final-only"}
RISK_GATED_PAUSE_REASONS = {"writes", "budget-extension", "risk-escalation", "stop-decision"}

class EvaluationInputChangedError(ValueError):
    """The source no longer matches the bytes validated by the facade."""


def stable_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return data


def emit(payload: dict[str, Any], fmt: str, exit_code: int = 0) -> int:
    if fmt == "json":
        print(stable_json(payload), end="")
    else:
        print(payload.get("status", "UNKNOWN"))
        for key, value in payload.items():
            if key != "status":
                print(f"{key}: {value}")
    return exit_code


def as_list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if value in (None, ""):
        return []
    return [value]


def string_list(value: Any) -> list[str]:
    return [str(item) for item in as_list(value) if str(item).strip()]


def non_empty(value: Any) -> bool:
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, list):
        return any(non_empty(item) for item in value)
    if isinstance(value, dict):
        return bool(value)
    return value is not None


def positive_int(value: Any) -> bool:
    try:
        return int(value) >= 1
    except (TypeError, ValueError):
        return False


def add_error(errors: list[str], path: str, message: str) -> None:
    errors.append(f"{path}: {message}")


def validate_contract_obj(contract: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    required = [
        "loop_id",
        "project_slug",
        "implementation_root",
        "goal",
        "discovery_sources",
        "state_policy",
        "iteration_policy",
        "budget",
        "maker_checker",
        "verification",
        "stop_when",
        "done_when",
        "human_checkpoint",
    ]
    for key in required:
        if key not in contract or not non_empty(contract.get(key)):
            add_error(errors, key, "required field is missing or empty")

    iteration = contract.get("iteration_policy") if isinstance(contract.get("iteration_policy"), dict) else {}
    if iteration.get("automatic_execution") is not False:
        add_error(errors, "iteration_policy.automatic_execution", "must be false")
    if iteration.get("host_mediated_only") is not True:
        add_error(errors, "iteration_policy.host_mediated_only", "must be true")
    if iteration.get("requires_human_review_between_iterations") is not True:
        add_error(errors, "iteration_policy.requires_human_review_between_iterations", "must be true")
    if not positive_int(iteration.get("max_iterations", contract.get("budget", {}).get("max_iterations") if isinstance(contract.get("budget"), dict) else None)):
        add_error(errors, "iteration_policy.max_iterations", "must be >= 1")

    checkpoint = contract.get("human_checkpoint") if isinstance(contract.get("human_checkpoint"), dict) else {}
    if not checkpoint:
        add_error(errors, "human_checkpoint", "must be an object")
    for key in ("mode", "owner", "required_before_completion"):
        if key not in checkpoint:
            add_error(errors, f"human_checkpoint.{key}", "required")
    mode = str(checkpoint.get("mode") or "")
    if mode and mode not in VALID_CHECKPOINT_MODES:
        add_error(errors, "human_checkpoint.mode", "must be every-iteration, risk-gated or final-only")
    if "owner" in checkpoint and checkpoint.get("owner") != "user":
        add_error(errors, "human_checkpoint.owner", "must be user")
    if "required_before_completion" in checkpoint and checkpoint.get("required_before_completion") is not True:
        add_error(errors, "human_checkpoint.required_before_completion", "must be true")
    if mode == "risk-gated":
        pause_on = set(string_list(checkpoint.get("pause_on")))
        missing_pause = sorted(RISK_GATED_PAUSE_REASONS - pause_on)
        if missing_pause:
            add_error(errors, "human_checkpoint.pause_on", f"missing required pause reasons: {', '.join(missing_pause)}")
    work_units = [unit for unit in as_list(contract.get("work_units")) if isinstance(unit, dict)]
    explicitly_read_only = (
        iteration.get("mutating_iteration") is False
        and bool(work_units)
        and all(unit.get("mutates_state") is False for unit in work_units)
    )
    if mode == "final-only" and not explicitly_read_only:
        add_error(errors, "human_checkpoint.mode", "final-only requires explicit read-only iteration and work-unit declarations")

    state = contract.get("state_policy") if isinstance(contract.get("state_policy"), dict) else {}
    if not state:
        add_error(errors, "state_policy", "must be an object")
    if not non_empty(state.get("context_root")):
        add_error(errors, "state_policy.context_root", "required")
    if not non_empty(state.get("artifact_root")):
        add_error(errors, "state_policy.artifact_root", "required")
    if state.get("raw_evidence_policy") != "artifact-root-only":
        add_error(errors, "state_policy.raw_evidence_policy", "must be artifact-root-only")

    budget = contract.get("budget") if isinstance(contract.get("budget"), dict) else {}
    if not budget:
        add_error(errors, "budget", "must be an object")
    for key in ("max_iterations", "max_worker_units_per_iteration", "max_modified_files_per_iteration"):
        if not positive_int(budget.get(key)):
            add_error(errors, f"budget.{key}", "must be >= 1")
    if not non_empty(budget.get("token_budget_policy")):
        add_error(errors, "budget.token_budget_policy", "required")

    maker = contract.get("maker_checker") if isinstance(contract.get("maker_checker"), dict) else {}
    if not maker:
        add_error(errors, "maker_checker", "must be an object")
    if not non_empty(maker.get("generator_role")):
        add_error(errors, "maker_checker.generator_role", "required")
    if not non_empty(maker.get("evaluator_role")):
        add_error(errors, "maker_checker.evaluator_role", "required")
    if maker.get("same_agent_self_grade_allowed") is not False:
        add_error(errors, "maker_checker.same_agent_self_grade_allowed", "must be false")

    verification = contract.get("verification") if isinstance(contract.get("verification"), dict) else {}
    if not verification:
        add_error(errors, "verification", "must be an object")
    if verification.get("verification_gate_required_for_done") is not True:
        add_error(errors, "verification.verification_gate_required_for_done", "must be true")
    evaluator = verification.get("evaluator") if isinstance(verification.get("evaluator"), dict) else {}
    verifier = verification.get("verifier") if isinstance(verification.get("verifier"), dict) else {}
    if not non_empty(evaluator.get("role") or maker.get("evaluator_role")):
        add_error(errors, "verification.evaluator.role", "required")
    if not non_empty(verifier.get("role") or verification.get("verifier_role")):
        add_error(errors, "verification.verifier.role", "required")

    if not non_empty(contract.get("stop_when")):
        add_error(errors, "stop_when", "must be non-empty")
    if not non_empty(contract.get("done_when")):
        add_error(errors, "done_when", "must be non-empty")

    for index, unit in enumerate(as_list(contract.get("work_units"))):
        if not isinstance(unit, dict):
            add_error(errors, f"work_units[{index}]", "must be object")
            continue
        if not non_empty(unit.get("work_unit_id")):
            add_error(errors, f"work_units[{index}].work_unit_id", "required")
        if not non_empty(unit.get("role")):
            add_error(errors, f"work_units[{index}].role", "required")

    return errors


def contract_error_code(contract: dict[str, Any], errors: list[str]) -> str:
    checkpoint = contract.get("human_checkpoint")
    if not isinstance(checkpoint, dict) or any(
        key not in checkpoint for key in ("mode", "owner", "required_before_completion")
    ):
        return "missing_checkpoint_policy"
    if any(error.startswith("maker_checker.evaluator_role") or error.startswith("verification.evaluator") for error in errors):
        return "missing_evaluator"
    if any(error.startswith("budget") for error in errors):
        return "missing_budget"
    return "invalid_contract"


def workflow_adapter_module():
    module_name = "_wuyong_loop_workflow_adapter"
    existing = sys.modules.get(module_name)
    if existing is not None:
        return existing
    path = Path(__file__).with_name("workflow_adapter.py")
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import workflow adapter: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def runtime_admission_block(missing: list[str], fmt: str) -> int:
    return emit(
        {
            "status": "blocked",
            "error_code": "missing_runtime_binding",
            "loop_facade_status": "wizard_admission_required",
            "missing": missing,
            "next_action": "wuyong-task-wizard",
            "runtime_invoked": False,
        },
        fmt,
        1,
    )


def binding_contract_errors(contract: dict[str, Any], binding: dict[str, Any]) -> list[str]:
    adapter = workflow_adapter_module()
    errors: list[str] = []
    if str(binding.get("loop_id") or "") != str(contract.get("loop_id") or ""):
        add_error(errors, "loop_id", "does not match canonical binding")
    if str(binding.get("contract_hash") or "") != adapter.canonical_payload_hash(contract):
        add_error(errors, "contract_hash", "loop contract changed after canonical binding")
    return errors


def adapter_from_binding(binding_path: Path, binding: dict[str, Any]):
    adapter = workflow_adapter_module()
    implementation_root = str(binding.get("implementation_root") or "")
    if not implementation_root:
        raise ValueError("binding.implementation_root is required")
    return adapter.LoopWorkflowAdapter(
        adapter.SubprocessRuntimeInvoker(),
        adapter.FileBindingStore(binding_path),
        implementation_root=Path(implementation_root),
    )


def payload_from_binding(
    binding: dict[str, Any],
    *,
    iteration_id: str = "",
    result_path: str = "",
    worker_result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload = {
        key: binding.get(key, "")
        for key in (
            "loop_id",
            "workflow_id",
            "project_slug",
            "contract_hash",
            "contract_path",
            "canonical_state_path",
            "legacy_state_path",
            "implementation_root",
            "artifact_root",
            "runtime_artifact_root",
        )
    }
    if iteration_id:
        payload["iteration_id"] = iteration_id
    if result_path:
        payload["result_path"] = result_path
    if worker_result is not None:
        payload["worker_result"] = worker_result
    return payload


def load_bound_workflow_state(binding: dict[str, Any]) -> dict[str, Any]:
    canonical_path = Path(str(binding.get("canonical_state_path") or ""))
    if not canonical_path.is_absolute():
        canonical_path = Path(str(binding.get("implementation_root") or "")) / canonical_path
    return load_json(canonical_path.resolve(strict=False))


def validate_bound_workflow_state(facade: Any, binding: dict[str, Any]) -> dict[str, Any] | None:
    """Validate runtime-owned paths embedded in the canonical workflow state."""

    payload = payload_from_binding(binding)
    path_error = facade.validate_paths(payload)
    if path_error:
        return path_error
    workflow_state = load_bound_workflow_state(binding)
    return facade.validate_workflow_state(workflow_state, payload)


def canonical_plan_operation_id(binding: dict[str, Any], workflow_state: dict[str, Any]) -> tuple[str, bool]:
    """Bind plan replay to the loop iteration instead of a caller-selected token."""

    current_iteration = int(workflow_state.get("loop_current_iteration") or 0)
    next_action = str(workflow_state.get("loop_next_action") or "")
    planning_allowed = next_action == "plan-next-iteration"
    iteration_index = current_iteration + 1 if planning_allowed else max(current_iteration, 1)
    loop_id = str(binding.get("loop_id") or "")
    return f"{loop_id}:plan-next:iter-{iteration_index:03d}", not planning_allowed


def canonical_evaluation_operation_id(binding: dict[str, Any], iteration_id: str) -> str:
    """Bind one immutable evaluation input to each loop iteration."""
    return f"{binding.get('loop_id', '')}:evaluate:{iteration_id}"


def merged_runtime_fields(result: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    merged: dict[str, Any] = {}
    statuses: list[str] = []
    for item in result.get("runtime_results") or []:
        if not isinstance(item, dict):
            continue
        statuses.append(str(item.get("status") or ""))
        merged.update({key: value for key, value in item.items() if key != "status"})
    return merged, statuses


def resolve_compatibility_path(value: str | Path, binding: dict[str, Any], root_field: str) -> Path:
    implementation_root = Path(str(binding.get("implementation_root") or "")).resolve(strict=False)
    root = Path(str(binding.get(root_field) or ""))
    if not root.is_absolute():
        root = implementation_root / root
    root = root.resolve(strict=False)
    path = Path(value)
    if not path.is_absolute():
        path = implementation_root / path
    resolved = path.resolve(strict=False)
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"compatibility output is outside {root_field}") from exc
    return resolved


def copy_compatibility_artifact(source: Path, target: Path) -> None:
    if not source.is_file():
        raise ValueError(f"canonical artifact does not exist: {source}")
    target.parent.mkdir(parents=True, exist_ok=True)
    if source == target:
        return
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{target.name}.", suffix=".tmp", dir=target.parent
    )
    os.close(descriptor)
    temporary = Path(temporary_name)
    try:
        shutil.copyfile(source, temporary)
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)


def bind_evaluation_input(
    binding: dict[str, Any],
    iteration_id: str,
    result_path: Path,
    expected_result_hash: str = "",
) -> tuple[Path, str, str]:
    """Snapshot a stable per-iteration input so replay does not depend on caller paths."""

    canonical_state = resolve_compatibility_path(
        str(binding.get("canonical_state_path") or ""), binding, "runtime_artifact_root"
    )
    canonical_input = resolve_compatibility_path(
        canonical_state.parent / "loop" / iteration_id / "incoming" / "evaluation-input.json",
        binding,
        "runtime_artifact_root",
    )
    result_hash = expected_result_hash or hashlib.sha256(result_path.read_bytes()).hexdigest()
    existing_hash = (
        hashlib.sha256(canonical_input.read_bytes()).hexdigest()
        if canonical_input.is_file()
        else ""
    )
    if not existing_hash:
        copy_compatibility_artifact(result_path, canonical_input)
        copied_hash = hashlib.sha256(canonical_input.read_bytes()).hexdigest()
        if copied_hash != result_hash:
            canonical_input.unlink(missing_ok=True)
            raise EvaluationInputChangedError("evaluation input changed after validation")
    return canonical_input, result_hash, existing_hash


def plan_compatibility_overrides(
    result: dict[str, Any],
    binding: dict[str, Any],
    legacy_output_dir: Path,
) -> dict[str, Any]:
    merged, _ = merged_runtime_fields(result)
    iteration_id = str(merged.get("iteration_id") or "")
    if not iteration_id:
        raise ValueError("runtime plan result is missing iteration_id")
    canonical_json = resolve_compatibility_path(
        str(merged.get("iteration_plan_path") or ""), binding, "runtime_artifact_root"
    )
    canonical_md = resolve_compatibility_path(
        str(merged.get("iteration_plan_md_path") or ""), binding, "runtime_artifact_root"
    )
    legacy_json = legacy_output_dir / f"{iteration_id}-iteration-plan.json"
    legacy_md = legacy_output_dir / f"{iteration_id}-iteration-plan.md"
    copy_compatibility_artifact(canonical_json, legacy_json)
    copy_compatibility_artifact(canonical_md, legacy_md)
    return {
        "canonical_artifact_path": str(canonical_json),
        "canonical_iteration_plan_md_path": str(canonical_md),
        "canonical_iteration_plan_path": str(canonical_json),
        "iteration_plan_md_path": str(legacy_md),
        "iteration_plan_path": str(legacy_json),
        "legacy_artifact_path": str(legacy_json),
    }


def evaluation_compatibility_overrides(
    result: dict[str, Any],
    binding: dict[str, Any],
    legacy_output: Path,
) -> dict[str, Any]:
    merged, _ = merged_runtime_fields(result)
    iteration_id = str(merged.get("iteration_id") or "")
    if not iteration_id:
        raise ValueError("runtime evaluation result is missing iteration_id")
    canonical_state = resolve_compatibility_path(
        str(binding.get("canonical_state_path") or ""), binding, "runtime_artifact_root"
    )
    canonical_evaluation = resolve_compatibility_path(
        canonical_state.parent / "loop" / iteration_id / "iteration_evaluation.json",
        binding,
        "runtime_artifact_root",
    )
    copy_compatibility_artifact(canonical_evaluation, legacy_output)
    return {
        "canonical_artifact_path": str(canonical_evaluation),
        "canonical_evaluation_path": str(canonical_evaluation),
        "evaluation_path": str(legacy_output),
        "legacy_artifact_path": str(legacy_output),
    }


def emit_adapter_result(
    result: dict[str, Any],
    fmt: str,
    facade_command: str,
    *,
    overrides: dict[str, Any] | None = None,
) -> int:
    adapter_status = str(result.get("status") or "")
    if adapter_status not in {"ok", "already_applied"}:
        return emit({**result, "status": "FAIL", "adapter_status": adapter_status}, fmt, 1)
    merged, runtime_statuses = merged_runtime_fields(result)
    binding = result.get("binding") if isinstance(result.get("binding"), dict) else {}
    compatibility: dict[str, Any] = {}
    if facade_command == "init-state":
        loop_state_path = str(merged.get("loop_state_path") or "")
        if loop_state_path:
            compatibility["loop_state_md_path"] = str(Path(loop_state_path).with_suffix(".md"))
    elif facade_command == "evaluate-iteration":
        iteration_id = str(merged.get("iteration_id") or "")
        canonical_state_path = str(binding.get("canonical_state_path") or "")
        evaluation_path = ""
        if canonical_state_path and iteration_id:
            evaluation_path = str(
                Path(canonical_state_path).parent
                / "loop"
                / iteration_id
                / "iteration_evaluation.json"
            )
        compatibility.update(
            {
                "blocking_reasons": merged.get("blocking_reasons") or [],
                "completion_decision_candidate": str(merged.get("decision") or "unverified"),
                "evaluation_path": evaluation_path,
                "evidence_gaps": merged.get("evidence_gaps") or [],
                "loop_id": str(binding.get("loop_id") or ""),
                "verified_completion": False,
            }
        )
    elif facade_command == "status":
        compatibility.update(
            {
                "loop_id": str(binding.get("loop_id") or ""),
                "project_slug": str(binding.get("project_slug") or ""),
                "verified_completion": False,
            }
        )
    payload = {
        "status": "PASS",
        "adapter_status": adapter_status,
        "facade_command": facade_command,
        "runtime_statuses": runtime_statuses,
        "legacy_artifact_path": binding.get("legacy_state_path", ""),
        "canonical_artifact_path": binding.get("canonical_state_path", ""),
        **merged,
        **compatibility,
        **(overrides or {}),
    }
    return emit(payload, fmt)


def result_evidence_links(result: dict[str, Any]) -> list[str]:
    links = string_list(result.get("evidence_links")) + string_list(result.get("source_refs"))
    for finding in as_list(result.get("findings")):
        if isinstance(finding, dict):
            links.extend(string_list(finding.get("evidence_links")))
            links.extend(string_list(finding.get("source_refs")))
    gate = result.get("verification_gate")
    if isinstance(gate, dict):
        links.extend(string_list(gate.get("evidence_links")))
    return [link for link in links if link]


def work_unit_ids(contract: dict[str, Any]) -> set[str]:
    return {
        str(unit.get("work_unit_id"))
        for unit in as_list(contract.get("work_units"))
        if isinstance(unit, dict) and unit.get("work_unit_id")
    }


def validate_worker_result_obj(contract: dict[str, Any], state: dict[str, Any], result: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if not (result.get("runtime_agent_id") or result.get("spawn_call_id")):
        add_error(errors, "runtime_agent_id|spawn_call_id", "one is required")
    if not non_empty(result.get("work_unit_id")):
        add_error(errors, "work_unit_id", "required")
    elif work_unit_ids(contract) and str(result.get("work_unit_id")) not in work_unit_ids(contract):
        add_error(errors, "work_unit_id", "unknown for contract")
    if not non_empty(result.get("status")):
        add_error(errors, "status", "required")

    status = str(result.get("status") or "").lower()
    if status == "done" and not result_evidence_links(result):
        add_error(errors, "evidence_links", "status=done requires artifact/source evidence links")

    maker = contract.get("maker_checker") if isinstance(contract.get("maker_checker"), dict) else {}
    evaluator_role = str(maker.get("evaluator_role") or "")
    producer = str(result.get("result_producer_role") or result.get("producer_role") or "").lower()
    role = str(result.get("role") or "")
    if producer == "generator" and evaluator_role and role == evaluator_role:
        add_error(errors, "role", "generator result cannot use evaluator role for self-grade")
    if result.get("same_agent_self_grade") is True or result.get("self_graded_done") is True:
        add_error(errors, "self_grade", "generator self-grade is not allowed")

    decision = str(result.get("completion_decision") or "").lower()
    if decision == "done":
        add_error(errors, "completion_decision", "worker cannot authorize done; independent evaluator and Verification Gate are required")

    if result.get("verified_completion") is True:
        add_error(errors, "verified_completion", "worker cannot verify completion; independent evaluator and Verification Gate are required")

    return errors


def worker_result_error_code(errors: list[str]) -> str:
    """Keep self-grade failures stable across validate and evaluate commands."""

    verification_markers = ("self-grade", "authorize done", "verify completion")
    return (
        "verification_required"
        if any(marker in error.lower() for error in errors for marker in verification_markers)
        else "invalid_result"
    )


def cmd_validate_contract(args: argparse.Namespace) -> int:
    try:
        contract = load_json(Path(args.contract))
        errors = validate_contract_obj(contract)
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        errors = [str(exc)]
        contract = {}
    payload = {
        "status": "PASS" if not errors else "FAIL",
        "contract": str(args.contract),
        "loop_id": contract.get("loop_id", ""),
        "errors": errors,
        **({"error_code": contract_error_code(contract, errors)} if errors else {}),
    }
    return emit(payload, args.format, 0 if not errors else 1)


def cmd_init_state(args: argparse.Namespace) -> int:
    contract_path = Path(args.contract)
    output = Path(args.output)
    contract = load_json(contract_path)
    errors = validate_contract_obj(contract)
    if errors:
        return emit({"status": "FAIL", "error_code": contract_error_code(contract, errors), "errors": errors}, args.format, 1)
    required = {
        "implementation_root": args.implementation_root,
        "workflow_state": args.workflow_state,
        "workflow_contract": args.workflow_contract,
    }
    missing = [key for key, value in required.items() if not value]
    if missing:
        return runtime_admission_block(missing, args.format)
    adapter = workflow_adapter_module()
    implementation_root = Path(args.implementation_root).resolve()
    workflow_state_path = Path(args.workflow_state)
    workflow_contract_path = Path(args.workflow_contract)
    preflight_payload = {
        "implementation_root": str(implementation_root),
        "artifact_root": str(implementation_root / "codex_artifact"),
        "runtime_artifact_root": str(implementation_root / "codex_artifact" / "aiskill-runtime"),
        "canonical_state_path": str(workflow_state_path),
        "contract_hash": adapter.canonical_payload_hash(contract),
        "contract_path": str(workflow_contract_path),
        "legacy_state_path": str(output),
        "loop_id": str(contract.get("loop_id") or ""),
        "project_slug": str(contract.get("project_slug") or ""),
        "workflow_id": "",
    }
    facade = adapter.LoopWorkflowAdapter(
        adapter.SubprocessRuntimeInvoker(),
        adapter.FileBindingStore(output),
        implementation_root=implementation_root,
    )
    path_error = facade.validate_paths(preflight_payload)
    if path_error:
        return emit_adapter_result(path_error, args.format, "init-state")
    if not workflow_state_path.is_file() or not workflow_contract_path.is_file():
        missing_files = [str(path) for path in (workflow_state_path, workflow_contract_path) if not path.is_file()]
        return runtime_admission_block(missing_files, args.format)
    workflow_state = load_json(workflow_state_path)
    payload = {**preflight_payload, "workflow_id": str(workflow_state.get("workflow_id") or "")}
    state_error = facade.validate_workflow_state(workflow_state, payload)
    if state_error:
        return emit_adapter_result(state_error, args.format, "init-state")
    loop_status = str(workflow_state.get("loop_status") or "")
    if not output.is_file() and (
        non_empty(workflow_state.get("loop_state_path"))
        or loop_status not in {"", "not_initialized"}
    ):
        return emit(
            {
                "status": "FAIL",
                "error_code": "id_conflict",
                "message": "canonical workflow state is already bound to an initialized loop",
                "runtime_invoked": False,
            },
            args.format,
            1,
        )
    result = facade.execute(
        facade_command="init-state",
        operation_id=f"{payload['loop_id']}:init-state",
        payload=payload,
    )
    return emit_adapter_result(result, args.format, "init-state")


def cmd_plan_next(args: argparse.Namespace) -> int:
    contract = load_json(Path(args.contract))
    state_path = Path(args.state)
    errors = validate_contract_obj(contract)
    if errors:
        return emit({"status": "FAIL", "error_code": contract_error_code(contract, errors), "errors": errors}, args.format, 1)
    try:
        binding = load_json(state_path)
        errors = binding_contract_errors(contract, binding)
        if errors:
            return emit({"status": "FAIL", "error_code": "id_conflict", "errors": errors}, args.format, 1)
        facade = adapter_from_binding(state_path, binding)
        state_error = validate_bound_workflow_state(facade, binding)
        if state_error:
            return emit_adapter_result(state_error, args.format, "plan-next")
        workflow_state = load_bound_workflow_state(binding)
        operation_id, replay_only = canonical_plan_operation_id(binding, workflow_state)
        operation_ledger = binding.get("operation_ledger")
        try:
            legacy_output_dir = resolve_compatibility_path(
                args.output_dir, binding, "runtime_artifact_root"
            )
        except (OSError, ValueError) as exc:
            return emit(
                {"status": "FAIL", "error_code": "path_violation", "message": str(exc), "runtime_invoked": False},
                args.format,
                1,
            )
        if replay_only and (
            not isinstance(operation_ledger, dict) or operation_id not in operation_ledger
        ):
            return emit(
                {
                    "status": "FAIL",
                    "error_code": "id_conflict",
                    "message": "plan-next is not allowed before the active iteration is evaluated",
                    "runtime_invoked": False,
                },
                args.format,
                1,
            )
        result = facade.execute(
            facade_command="plan-next",
            operation_id=operation_id,
            payload=payload_from_binding(binding),
        )
    except Exception as exc:  # noqa: BLE001 - CLI compatibility boundary
        return emit({"status": "FAIL", "error_code": "missing_runtime_binding", "message": str(exc)}, args.format, 1)
    try:
        overrides = plan_compatibility_overrides(result, binding, legacy_output_dir)
    except (OSError, ValueError) as exc:
        return emit(
            {"status": "FAIL", "error_code": "path_violation", "message": str(exc), "runtime_invoked": True},
            args.format,
            1,
        )
    return emit_adapter_result(result, args.format, "plan-next", overrides=overrides)


def cmd_validate_worker_result(args: argparse.Namespace) -> int:
    try:
        contract = load_json(Path(args.contract))
        state_path = Path(args.state)
        binding = load_json(state_path)
        facade = adapter_from_binding(state_path, binding)
        result_path = Path(args.result).resolve()
        path_error = facade.validate_paths(payload_from_binding(binding, result_path=str(result_path)))
        if path_error:
            return emit_adapter_result(path_error, args.format, "validate-worker-result")
        result = load_json(Path(args.result))
        contract_errors = validate_contract_obj(contract)
        result_errors = validate_worker_result_obj(contract, binding, result)
        errors = contract_errors + binding_contract_errors(contract, binding) + result_errors
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        errors = [str(exc)]
        result = {}
        binding = {}
        facade = None
    payload = {
        "status": "PASS" if not errors else "FAIL",
        "result_status": result.get("status", ""),
        "work_unit_id": result.get("work_unit_id", ""),
        "verified_completion": False,
        "errors": errors,
    }
    if errors:
        return emit({**payload, "error_code": worker_result_error_code(errors)}, args.format, 1)
    assert facade is not None
    adapter_result = facade.execute(
        facade_command="validate-worker-result",
        operation_id=f"validate-{result.get('iteration_id') or result.get('work_unit_id') or 'result'}",
        payload=payload_from_binding(
            binding,
            iteration_id=str(result.get("iteration_id") or ""),
            result_path=str(Path(args.result).resolve()),
            worker_result=result,
        ),
    )
    if adapter_result.get("status") != "validated":
        return emit({**adapter_result, "status": "FAIL"}, args.format, 1)
    return emit({**payload, **adapter_result, "status": "PASS"}, args.format)


def cmd_evaluate_iteration(args: argparse.Namespace) -> int:
    try:
        contract = load_json(Path(args.contract))
        state_path = Path(args.state)
        binding = load_json(state_path)
        facade = adapter_from_binding(state_path, binding)
    except Exception as exc:  # noqa: BLE001 - CLI compatibility boundary
        return emit({"status": "FAIL", "error_code": "missing_runtime_binding", "message": str(exc)}, args.format, 1)
    state_error = validate_bound_workflow_state(facade, binding)
    if state_error:
        return emit_adapter_result(state_error, args.format, "evaluate-iteration")
    result_path = Path(args.result).resolve()
    path_error = facade.validate_paths(payload_from_binding(binding, result_path=str(result_path)))
    if path_error:
        return emit_adapter_result(path_error, args.format, "evaluate-iteration")
    try:
        result_bytes = result_path.read_bytes()
        result = json.loads(result_bytes.decode("utf-8"))
        if not isinstance(result, dict):
            raise ValueError(f"{result_path} must contain a JSON object")
        result_hash = hashlib.sha256(result_bytes).hexdigest()
    except Exception as exc:  # noqa: BLE001 - result schema boundary
        return emit({"status": "FAIL", "error_code": "invalid_result", "errors": [str(exc)]}, args.format, 1)
    try:
        legacy_output = resolve_compatibility_path(args.output, binding, "artifact_root")
    except (OSError, ValueError) as exc:
        return emit(
            {"status": "FAIL", "error_code": "path_violation", "message": str(exc), "runtime_invoked": False},
            args.format,
            1,
        )
    errors = validate_contract_obj(contract) + binding_contract_errors(contract, binding)
    errors.extend(validate_worker_result_obj(contract, binding, result))
    if errors:
        return emit({"status": "FAIL", "error_code": worker_result_error_code(errors), "errors": errors}, args.format, 1)
    iteration_id = str(result.get("iteration_id") or "")
    if not iteration_id:
        return emit(
            {"status": "FAIL", "error_code": "invalid_result", "errors": ["iteration_id: required"]},
            args.format,
            1,
        )
    workflow_state = load_bound_workflow_state(binding)
    current_iteration = int(workflow_state.get("loop_current_iteration") or 0)
    expected_iteration_id = f"iter-{current_iteration:03d}" if current_iteration >= 1 else ""
    if iteration_id != expected_iteration_id:
        return emit(
            {
                "status": "FAIL",
                "error_code": "invalid_result",
                "errors": [
                    f"iteration_id: expected active iteration {expected_iteration_id or 'none'}"
                ],
                "runtime_invoked": False,
            },
            args.format,
            1,
        )
    try:
        canonical_result_path, result_hash, existing_hash = bind_evaluation_input(
            binding,
            iteration_id,
            result_path,
            expected_result_hash=result_hash,
        )
    except EvaluationInputChangedError as exc:
        return emit(
            {"status": "FAIL", "error_code": "id_conflict", "message": str(exc), "runtime_invoked": False},
            args.format,
            1,
        )
    except (OSError, ValueError) as exc:
        return emit(
            {
                "status": "FAIL",
                "error_code": "path_violation",
                "message": str(exc),
                "runtime_invoked": False,
            },
            args.format,
            1,
        )
    if existing_hash and existing_hash != result_hash:
        return emit(
            {
                "status": "FAIL",
                "error_code": "id_conflict",
                "message": "iteration already has a different immutable evaluation input",
                "existing_result_sha256": existing_hash,
                "received_result_sha256": result_hash,
                "runtime_invoked": False,
            },
            args.format,
            1,
        )
    adapter_result = facade.execute(
        facade_command="evaluate-iteration",
        operation_id=canonical_evaluation_operation_id(binding, iteration_id),
        payload=payload_from_binding(
            binding,
            iteration_id=iteration_id,
            result_path=str(canonical_result_path),
            worker_result=result,
        ),
    )
    if str(adapter_result.get("status") or "") not in {"ok", "already_applied"}:
        return emit_adapter_result(adapter_result, args.format, "evaluate-iteration")
    try:
        overrides = evaluation_compatibility_overrides(adapter_result, binding, legacy_output)
    except (OSError, ValueError) as exc:
        return emit(
            {"status": "FAIL", "error_code": "path_violation", "message": str(exc), "runtime_invoked": True},
            args.format,
            1,
        )
    return emit_adapter_result(adapter_result, args.format, "evaluate-iteration", overrides=overrides)


def cmd_status(args: argparse.Namespace) -> int:
    state_path = Path(args.state)
    try:
        binding = load_json(state_path)
        facade = adapter_from_binding(state_path, binding)
        state_error = validate_bound_workflow_state(facade, binding)
        if state_error:
            return emit_adapter_result(state_error, args.format, "status")
        result = facade.execute(
            facade_command="status",
            operation_id="status",
            payload=payload_from_binding(binding),
        )
    except Exception as exc:  # noqa: BLE001 - CLI compatibility boundary
        return emit(
            {"status": "FAIL", "error_code": "missing_runtime_binding", "message": str(exc)},
            args.format,
            1,
        )
    return emit_adapter_result(result, args.format, "status")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="loop_task.py")
    parser.add_argument("--format", choices=("json", "text"), default="json")
    sub = parser.add_subparsers(dest="cmd", required=True)

    validate = sub.add_parser("validate-contract")
    validate.add_argument("--contract", required=True)
    validate.set_defaults(func=cmd_validate_contract)

    init_state = sub.add_parser("init-state")
    init_state.add_argument("--contract", required=True)
    init_state.add_argument("--output", required=True)
    init_state.add_argument("--implementation-root")
    init_state.add_argument("--workflow-state")
    init_state.add_argument("--workflow-contract")
    init_state.add_argument("--operation-id")
    init_state.set_defaults(func=cmd_init_state)

    plan_next = sub.add_parser("plan-next")
    plan_next.add_argument("--contract", required=True)
    plan_next.add_argument("--state", required=True)
    plan_next.add_argument("--output-dir", required=True)
    plan_next.add_argument("--operation-id")
    plan_next.set_defaults(func=cmd_plan_next)

    validate_worker = sub.add_parser("validate-worker-result")
    validate_worker.add_argument("--contract", required=True)
    validate_worker.add_argument("--state", required=True)
    validate_worker.add_argument("--result", required=True)
    validate_worker.set_defaults(func=cmd_validate_worker_result)

    evaluate = sub.add_parser("evaluate-iteration")
    evaluate.add_argument("--contract", required=True)
    evaluate.add_argument("--state", required=True)
    evaluate.add_argument("--result", required=True)
    evaluate.add_argument("--output", required=True)
    evaluate.add_argument("--operation-id")
    evaluate.set_defaults(func=cmd_evaluate_iteration)

    status = sub.add_parser("status")
    status.add_argument("--state", required=True)
    status.set_defaults(func=cmd_status)
    return parser


def normalize_format_arg(argv: list[str]) -> list[str]:
    """Allow `--format json` after subcommands for repo CLI consistency."""
    if "--format" not in argv:
        return argv
    index = argv.index("--format")
    if index == 0:
        return argv
    if index + 1 >= len(argv):
        return argv
    value = argv[index + 1]
    updated = list(argv)
    del updated[index : index + 2]
    return ["--format", value, *updated]


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    raw = list(sys.argv[1:] if argv is None else argv)
    args = parser.parse_args(normalize_format_arg(raw))
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
