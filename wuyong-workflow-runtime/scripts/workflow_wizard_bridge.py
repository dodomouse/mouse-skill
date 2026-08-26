#!/usr/bin/env python3
"""Deterministic managed-workflow admission and Task Context binding."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Mapping


NON_EXECUTABLE_TASK_KINDS = {
    "", "blank", "blank-startup", "startup", "menu", "clarification",
    "question", "plan", "plan-only",
}
FULL_RUNTIME_TASK_KINDS = {
    "workflow-state-resume", "artifact-repair", "multi-wave",
    "finding-verification",
}
WRITE_TASK_KINDS = {"bugfix", "small-task", "bounded-loop"}
SATISFIED_TEST_ORACLE_STATUSES = {"pass", "waived_by_user"}
REQUIRED_ADMISSION_BOUNDARIES = (
    "admission_id",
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
)
REQUIRED_WORK_UNIT_FIELDS = (
    "work_unit_id",
    "depends_on",
    "allowed_paths",
    "acceptance",
    "verification",
    "ownership",
    "budget",
    "resource_class",
)
CHECKPOINT_ADMISSION_SCHEMA_VERSION = "wuyong-checkpoint-admission/v1"
WORKFLOW_CHECKPOINT_BINDING_SCHEMA_VERSION = "wuyong-workflow-checkpoint-binding/v1"
CHECKPOINT_CONTEXT_ARGUMENTS = (
    "route_packet", "implementation_root", "project_slug", "task_id",
)
CHECKPOINT_IDENTIFIER_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z")
CHECKPOINT_PATH_IDENTIFIER_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}\Z")
WINDOWS_RESERVED_NAMES = {
    "con", "prn", "aux", "nul",
    *(f"com{number}" for number in range(1, 10)),
    *(f"lpt{number}" for number in range(1, 10)),
}
CHECKPOINT_DIGEST_DOMAINS = {
    "implementation_root": f"{CHECKPOINT_ADMISSION_SCHEMA_VERSION}:implementation-root",
    "route": f"{CHECKPOINT_ADMISSION_SCHEMA_VERSION}:route",
    # v1/v4 Task Context snapshot compatibility only. Active Workflow APIs never emit
    # or consume this legacy domain.
    "legacy_snapshot_contract": f"{CHECKPOINT_ADMISSION_SCHEMA_VERSION}:slice-contract",
    "intent": f"{CHECKPOINT_ADMISSION_SCHEMA_VERSION}:intent",
    "decision": f"{CHECKPOINT_ADMISSION_SCHEMA_VERSION}:decision",
    "binding": f"{CHECKPOINT_ADMISSION_SCHEMA_VERSION}:binding",
}
MAX_CHECKPOINT_CONTROL_FILE_BYTES = 2 * 1024 * 1024
_SECURE_CONTROL_FILE: Any | None = None


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        repo_root = Path(__file__).resolve().parents[1]
        try:
            rel_path = path.resolve().relative_to(repo_root.parent).as_posix()
        except ValueError:
            raise
        for ref in (f":{rel_path}", f"HEAD:{rel_path}"):
            proc = subprocess.run(
                ["git", "show", ref], cwd=repo_root.parent,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                encoding="utf-8", errors="strict",
            )
            if proc.returncode == 0:
                return proc.stdout
        raise


def load_json(path: Path) -> Any:
    return json.loads(read_text(path))


def _require_object(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be a JSON object")
    return value


def _secure_control_file_module() -> Any:
    global _SECURE_CONTROL_FILE
    if _SECURE_CONTROL_FILE is not None:
        return _SECURE_CONTROL_FILE
    module_path = (
        Path(__file__).resolve().parents[1]
        / "wuyong-task-wizard"
        / "internal-modules"
        / "wuyong-task-context"
        / "scripts"
        / "secure_control_file.py"
    )
    if not module_path.is_file():
        module_path = (
            Path(__file__).resolve().parents[2]
            / "wuyong-task-wizard"
            / "internal-modules"
            / "wuyong-task-context"
            / "scripts"
            / "secure_control_file.py"
        )
    spec = importlib.util.spec_from_file_location(
        "_wuyong_workflow_secure_control_file", module_path,
    )
    if spec is None or spec.loader is None:
        raise ValueError(f"secure checkpoint reader is unavailable: {module_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    _SECURE_CONTROL_FILE = module
    return module


def _read_secure_checkpoint_control_file(
    path: str | os.PathLike[str], label: str,
) -> str:
    module = _secure_control_file_module()
    try:
        return module.read_secure_text(
            path, limit=MAX_CHECKPOINT_CONTROL_FILE_BYTES, label=label,
        )
    except module.SecureControlFileError as exc:
        raise ValueError(str(exc)) from exc


def load_checkpoint_json_object(
    path: str | os.PathLike[str], label: str,
) -> dict[str, Any]:
    def reject_constant(value: str) -> None:
        raise ValueError(f"{label} must contain only finite JSON numbers, got {value}")

    def reject_duplicate_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"{label} contains duplicate JSON key: {key}")
            result[key] = value
        return result

    try:
        value = json.loads(
            _read_secure_checkpoint_control_file(path, label),
            parse_constant=reject_constant,
            object_pairs_hook=reject_duplicate_pairs,
        )
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"{label} is not valid JSON at line {exc.lineno}, column {exc.colno}"
        ) from exc
    return _require_object(value, label)


def canonical_checkpoint_json(value: Any) -> str:
    try:
        return json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError, RecursionError) as exc:
        raise ValueError(
            "checkpoint admission values must contain only finite JSON-compatible data"
        ) from exc


def checkpoint_digest(domain: str, value: Any) -> str:
    if not isinstance(domain, str) or not domain:
        raise ValueError("checkpoint digest domain must be a non-empty string")
    material = domain.encode("utf-8") + b"\0" + canonical_checkpoint_json(value).encode("utf-8")
    return hashlib.sha256(material).hexdigest()


def checkpoint_context_requested(
    route_packet: str | None,
    implementation_root: str | None,
    project_slug: str | None,
    task_id: str | None,
) -> bool:
    values = (route_packet, implementation_root, project_slug, task_id)
    supplied = tuple(value is not None for value in values)
    if any(supplied) and not all(supplied):
        missing = [
            f"--{name.replace('_', '-')}"
            for name, present in zip(CHECKPOINT_CONTEXT_ARGUMENTS, supplied)
            if not present
        ]
        raise ValueError(
            "checkpoint context arguments are all-or-none; missing " + ", ".join(missing)
        )
    return all(supplied)


def _validate_checkpoint_identifier(
    value: Any, label: str, *, path_identifier: bool = False,
) -> str:
    pattern = CHECKPOINT_PATH_IDENTIFIER_PATTERN if path_identifier else CHECKPOINT_IDENTIFIER_PATTERN
    if not isinstance(value, str) or not pattern.fullmatch(value):
        maximum = 80 if path_identifier else 128
        raise ValueError(
            f"{label} must be a 1-{maximum} character safe identifier containing only "
            "letters, digits, '.', '_' and '-'"
        )
    if value in {".", ".."} or value.endswith("."):
        raise ValueError(f"{label} cannot be a traversal segment or end with '.'")
    if path_identifier and value.casefold() in WINDOWS_RESERVED_NAMES:
        raise ValueError(f"{label} cannot be a reserved filesystem name")
    return value


def _resolve_checkpoint_implementation_root(value: Any) -> Path:
    if not isinstance(value, (str, Path)):
        raise ValueError("implementation_root must be an explicit absolute path")
    candidate = Path(value)
    if not candidate.is_absolute():
        raise ValueError("implementation_root must be an explicit absolute path")
    try:
        resolved = candidate.resolve(strict=True)
    except (FileNotFoundError, OSError) as exc:
        raise ValueError("implementation_root must already exist and resolve safely") from exc
    if not resolved.is_dir():
        raise ValueError("implementation_root must be a directory")
    return resolved


def _validate_checkpoint_route_packet(route_packet: dict[str, Any]) -> str:
    route_id = _validate_checkpoint_identifier(
        route_packet.get("primary_route_id"), "route primary_route_id",
    )
    expected = {
        "status": "ok",
        "execution_mode": "managed-workflow",
        "workflow_control_required": True,
        "task_persistence_required": True,
        "runtime_artifacts": "project-local-on-admission",
    }
    inconsistent = [
        field for field, value in expected.items() if route_packet.get(field) != value
    ]
    if inconsistent:
        raise ValueError(
            "checkpoint route packet is inconsistent with managed admission: "
            + ", ".join(inconsistent)
        )
    policy = route_packet.get("policy_decision")
    if (
        not isinstance(policy, dict)
        or policy.get("decision") != "allow"
        or policy.get("authorization_source")
        != "explicit-user-engineering-request"
        or policy.get("scope") != "current-repository-only"
    ):
        raise ValueError("checkpoint route policy decision is not allowed")
    required_route_skills = route_packet.get("required_route_skills")
    if (
        not isinstance(required_route_skills, list)
        or any(not isinstance(item, str) for item in required_route_skills)
        or "wuyong-workflow-runtime" not in required_route_skills
    ):
        raise ValueError("checkpoint route does not require workflow runtime")
    if not isinstance(route_packet.get("can_write_by_default"), bool):
        raise ValueError("checkpoint route write capability is invalid")
    return route_id


def _validate_checkpoint_decision(decision: dict[str, Any]) -> None:
    if decision.get("workflow_admission_version") != "v2":
        raise ValueError("checkpoint workflow control decision must retain admission v2")
    if decision.get("status") not in {"contract-required", "full-runtime"}:
        raise ValueError(
            "checkpoint workflow control decision must be contract-required or full-runtime"
        )
    if (
        decision.get("boundary_status") != "satisfied"
        or decision.get("missing_boundaries") != []
        or decision.get("workflow_control_execution_ready") is not True
    ):
        raise ValueError(
            "checkpoint workflow control decision is not ready for managed persistence"
        )


def build_checkpoint_admission(
    *,
    route_packet: dict[str, Any],
    implementation_root: str | Path,
    project_slug: str,
    task_id: str,
    admission_contract: dict[str, Any],
    intent: dict[str, Any],
    workflow_control_decision: dict[str, Any],
) -> dict[str, str]:
    """Return the legacy v1/v4 Task Context binding envelope.

    The two legacy field names below are deliberately isolated here because the
    current Task Context snapshot schema still verifies them. They are not active
    Workflow identifiers.
    """

    route_packet = _require_object(route_packet, "route packet")
    admission_contract = _require_object(admission_contract, "managed admission contract")
    intent = _require_object(intent, "intent")
    workflow_control_decision = _require_object(
        workflow_control_decision, "workflow control decision",
    )
    route_id = _validate_checkpoint_route_packet(route_packet)
    _validate_checkpoint_decision(workflow_control_decision)
    root = _resolve_checkpoint_implementation_root(implementation_root)
    normalized_project_slug = _validate_checkpoint_identifier(
        project_slug, "project_slug", path_identifier=True,
    )
    normalized_task_id = _validate_checkpoint_identifier(
        task_id, "task_id", path_identifier=True,
    )
    admission_id = _validate_checkpoint_identifier(
        admission_contract.get("admission_id"), "admission_id",
    )
    binding_material = {
        "schema_version": CHECKPOINT_ADMISSION_SCHEMA_VERSION,
        "project_slug": normalized_project_slug,
        "implementation_root_sha256": checkpoint_digest(
            CHECKPOINT_DIGEST_DOMAINS["implementation_root"], str(root),
        ),
        "task_id": normalized_task_id,
        "route_id": route_id,
        "route_sha256": checkpoint_digest(
            CHECKPOINT_DIGEST_DOMAINS["route"], route_packet,
        ),
        "slice_id": admission_id,
        "slice_contract_sha256": checkpoint_digest(
            CHECKPOINT_DIGEST_DOMAINS["legacy_snapshot_contract"], admission_contract,
        ),
        "intent_sha256": checkpoint_digest(
            CHECKPOINT_DIGEST_DOMAINS["intent"], intent,
        ),
        "decision_sha256": checkpoint_digest(
            CHECKPOINT_DIGEST_DOMAINS["decision"], workflow_control_decision,
        ),
    }
    return {
        **binding_material,
        "binding_sha256": checkpoint_digest(
            CHECKPOINT_DIGEST_DOMAINS["binding"], binding_material,
        ),
    }


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _string_list(value: Any) -> list[str]:
    return [str(item).strip() for item in _as_list(value) if str(item).strip()]


def _status(value: Any, primary_key: str) -> str:
    if isinstance(value, Mapping):
        value = value.get(primary_key, value.get("status"))
    return str(value or "").strip().lower().replace("-", "_")


def _explicit_workflow_requested(intent: Mapping[str, Any]) -> bool:
    return bool(
        intent.get("user_requested_workflow")
        or intent.get("user_requested_workflow_runtime")
        or intent.get("route_modifier") in {"workflow-runtime", "bounded-recovery"}
        or intent.get("task_kind") in FULL_RUNTIME_TASK_KINDS
    )


def _behavior_write(intent: Mapping[str, Any]) -> bool:
    return bool(intent.get("behavior_write")) or (
        not bool(intent.get("readonly", False))
        and str(intent.get("task_kind") or "") in WRITE_TASK_KINDS
    )


def validate_work_units(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list) or not value:
        raise ValueError("materialized_work_units must be a non-empty list")
    normalized: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, raw in enumerate(value):
        if not isinstance(raw, dict):
            raise ValueError(f"materialized_work_units[{index}] must be an object")
        unit = dict(raw)
        if "ownership" not in unit and unit.get("owner") not in (None, ""):
            unit["ownership"] = unit.pop("owner")
        missing = [field for field in REQUIRED_WORK_UNIT_FIELDS if field not in unit]
        if missing:
            raise ValueError(
                f"materialized_work_units[{index}] missing " + ", ".join(missing)
            )
        work_unit_id = str(unit["work_unit_id"]).strip()
        if not work_unit_id or work_unit_id in seen:
            raise ValueError(
                f"materialized_work_units[{index}].work_unit_id must be unique and non-empty"
            )
        seen.add(work_unit_id)
        unit["work_unit_id"] = work_unit_id
        unit["depends_on"] = _string_list(unit["depends_on"])
        for field in ("allowed_paths", "acceptance", "verification"):
            unit[field] = _string_list(unit[field])
            if not unit[field]:
                raise ValueError(f"materialized_work_units[{index}].{field} must be non-empty")
        if unit["ownership"] in (None, "", [], {}) or unit["budget"] in (None, "", [], {}):
            raise ValueError(
                f"materialized_work_units[{index}] ownership and budget must be non-empty"
            )
        normalized.append(unit)
    for unit in normalized:
        unknown = sorted(set(unit["depends_on"]) - seen)
        if unknown or unit["work_unit_id"] in unit["depends_on"]:
            raise ValueError(
                f"materialized work unit dependencies are invalid for {unit['work_unit_id']}"
            )
    return normalized


def workflow_control_decision(
    admission_contract: dict[str, Any], intent: dict[str, Any],
) -> dict[str, Any] | None:
    task_kind = str(intent.get("task_kind") or "").strip().lower()
    if task_kind in NON_EXECUTABLE_TASK_KINDS:
        return None
    behavior_write = _behavior_write(intent)
    required = list(REQUIRED_ADMISSION_BOUNDARIES) + ["policy_decision"]
    if behavior_write:
        required.append("test_oracle_contract")
    missing: list[str] = []
    for field in REQUIRED_ADMISSION_BOUNDARIES:
        if field not in admission_contract:
            missing.append(field)
            continue
        value = admission_contract[field]
        if field in {"allowed_writes", "allowed_files"} and not behavior_write:
            continue
        if value in (None, "", []):
            missing.append(field)
    policy_value = intent.get("policy_decision", admission_contract.get("policy_decision"))
    if _status(policy_value, "decision") != "allow":
        missing.append("policy_decision")
    if behavior_write:
        oracle_value = intent.get(
            "test_oracle_contract", admission_contract.get("test_oracle_contract"),
        )
        if _status(oracle_value, "status") not in SATISFIED_TEST_ORACLE_STATUSES:
            missing.append("test_oracle_contract")
    raw_units = intent.get("materialized_work_units")
    units: list[dict[str, Any]] = []
    unit_error = ""
    if raw_units not in (None, []):
        try:
            units = validate_work_units(raw_units)
        except ValueError as exc:
            unit_error = str(exc)
            missing.append("materialized_work_units")
    explicit_workflow = _explicit_workflow_requested(intent)
    explicit_count = int(intent.get("independent_work_unit_count") or 0)
    unit_count = max(explicit_count, len(units))
    workflow_resume = bool(intent.get("workflow_state_present")) or task_kind in FULL_RUNTIME_TASK_KINDS
    bounded = task_kind == "bounded-loop" or intent.get("route_modifier") == "bounded-recovery"
    if (explicit_workflow or bounded or explicit_count >= 2) and not units and not workflow_resume:
        missing.append("materialized_work_units")
    if missing:
        status = "blocked"
        reason = "missing or unsatisfied managed admission boundaries: " + ", ".join(sorted(set(missing)))
    elif workflow_resume or bounded:
        status = "full-runtime"
        reason = "bounded recovery or resume requires persisted managed runtime state"
    elif explicit_workflow or unit_count >= 2:
        status = "contract-required"
        reason = "managed admission validates model-supplied work units before persistence"
    else:
        status = "control-only"
        reason = "direct execution does not create managed runtime state"
    persist = status in {"contract-required", "full-runtime"}
    result = {
        "status": status,
        "reason": reason,
        "boundary_status": "blocked" if missing else "satisfied",
        "required_boundaries": sorted(set(required)),
        "missing_boundaries": sorted(set(missing)),
        "materialized_work_unit_count": unit_count,
        "materialized_work_units": units,
        "foundation_required": status == "full-runtime",
        "artifact_persistence_required": persist,
        "workflow_control_execution_ready": status != "blocked",
        "workflow_admission_version": "v2",
    }
    if unit_error:
        result["work_unit_validation_error"] = unit_error
    return result


def classify_payload(
    admission_contract_path: str | None, intent_path: str | None,
) -> dict[str, Any]:
    admission_contract = _require_object(
        load_json(Path(admission_contract_path)) if admission_contract_path else {},
        "managed admission contract",
    )
    intent = _require_object(
        load_json(Path(intent_path)) if intent_path else {}, "intent",
    )
    decision = workflow_control_decision(admission_contract, intent)
    if decision is None:
        route = "direct"
    elif decision["status"] in {"contract-required", "full-runtime"}:
        route = "managed"
    elif decision["status"] == "blocked":
        route = "blocked"
    else:
        route = "direct"
    return {
        "status": "workflow_route_classified",
        "route": route,
        "workflow_control_decision": decision,
        "work_units": [] if decision is None else decision.get("materialized_work_units", []),
        "execution_claim": "not_executed",
    }


def checkpoint_compatibility_decision(decision: dict[str, Any] | None) -> dict[str, Any] | None:
    """Project the active decision onto the Task Context v1/v4 binding envelope.

    The checkpoint driver retains a digest-bound legacy field set for existing
    snapshots. This projection is used only when all checkpoint context
    arguments are supplied; normal admission and classification keep the
    validated model-supplied work units.
    """

    if decision is None:
        return None
    required_boundaries = [
        "slice_id" if item == "admission_id" else item
        for item in decision.get("required_boundaries", [])
    ]
    return {
        "status": decision.get("status"),
        "reason": decision.get("reason"),
        "boundary_status": decision.get("boundary_status"),
        "required_boundaries": sorted(required_boundaries),
        "missing_boundaries": decision.get("missing_boundaries"),
        "materialized_work_unit_count": decision.get("materialized_work_unit_count"),
        "compile_required": True,
        "foundation_required": decision.get("foundation_required"),
        "artifact_persistence_required": decision.get("artifact_persistence_required"),
        "workflow_control_execution_ready": decision.get("workflow_control_execution_ready"),
        "serial_critical_section": False,
        "workflow_admission_version": decision.get("workflow_admission_version"),
    }


def emit(payload: dict[str, Any], fmt: str) -> int:
    if fmt == "json":
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2))
    else:
        print(payload.get("status", "UNKNOWN"))
    return 0 if payload.get("status") in {
        "workflow_control_decided", "not_applicable_non_executable",
        "workflow_route_classified",
    } else 1


def fail(code: str, message: str, fmt: str) -> int:
    return emit(
        {"status": "FAIL", "error_code": code, "message": message,
         "recoverability": "inspect-input"},
        fmt,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="workflow_wizard_bridge.py")
    parser.add_argument("--format", choices=("json", "text"), default="json")
    sub = parser.add_subparsers(dest="cmd", required=True)

    admit = sub.add_parser("admit-route")
    admit.add_argument("--admission-contract", required=True)
    admit.add_argument("--intent", required=True)
    admit.add_argument("--route-packet")
    admit.add_argument("--implementation-root")
    admit.add_argument("--project-slug")
    admit.add_argument("--task-id")

    classify = sub.add_parser("classify-route")
    classify.add_argument("--admission-contract", required=True)
    classify.add_argument("--intent", required=True)

    args = parser.parse_args(argv)
    try:
        if args.cmd == "classify-route":
            return emit(classify_payload(args.admission_contract, args.intent), args.format)
        with_checkpoint_context = checkpoint_context_requested(
            args.route_packet, args.implementation_root, args.project_slug, args.task_id,
        )
        if with_checkpoint_context:
            admission_contract = load_checkpoint_json_object(
                args.admission_contract, "managed admission contract",
            )
            intent = load_checkpoint_json_object(args.intent, "intent")
            route_packet = load_checkpoint_json_object(args.route_packet, "route packet")
        else:
            admission_contract = _require_object(
                load_json(Path(args.admission_contract)), "managed admission contract",
            )
            intent = _require_object(load_json(Path(args.intent)), "intent")
            route_packet = None
        decision = workflow_control_decision(admission_contract, intent)
        payload: dict[str, Any] = {
            "status": "not_applicable_non_executable" if decision is None else "workflow_control_decided",
            "workflow_control_decision": decision,
            "executes_workflow": False,
            "spawns_agents": False,
            "writes_artifacts": False,
        }
        if with_checkpoint_context:
            decision = checkpoint_compatibility_decision(decision)
            payload["workflow_control_decision"] = decision
            payload["checkpoint_admission"] = build_checkpoint_admission(
                route_packet=route_packet,
                implementation_root=args.implementation_root,
                project_slug=args.project_slug,
                task_id=args.task_id,
                admission_contract=admission_contract,
                intent=intent,
                workflow_control_decision=decision,
            )
        return emit(payload, args.format)
    except Exception as exc:  # noqa: BLE001 - deterministic CLI boundary
        return fail("workflow_wizard_bridge_exception", str(exc), args.format)


if __name__ == "__main__":
    raise SystemExit(main())
