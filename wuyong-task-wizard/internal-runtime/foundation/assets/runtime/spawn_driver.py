from __future__ import annotations

import contextlib
import json
import sqlite3
import time
import uuid
from pathlib import Path, PurePosixPath

import runtime_core


WORK_UNIT_REQUIRED_FIELDS = (
    "work_unit_id",
    "owned_paths",
    "dependencies",
    "acceptance",
    "integration_owner",
)
TERMINAL_RESULT_STATUSES = {"done", "completed", "failed", "blocked", "cancelled"}


def _error(error_code: str, message: str, recoverability: str = "fix-input", **extra) -> dict:
    return {
        "status": "FAIL",
        "error_code": error_code,
        "message": message,
        "recoverability": recoverability,
        **extra,
    }


def _load(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        units = data.get("work_units", [])
        return units if isinstance(units, list) else []
    return []


def _normalize_owned_path(value: str) -> str:
    candidate = value.replace("\\", "/").strip()
    path = PurePosixPath(candidate)
    if not candidate or path.is_absolute() or ".." in path.parts:
        raise ValueError(value)
    normalized = path.as_posix().rstrip("/")
    return normalized or "."


def _paths_overlap(left: str, right: str) -> bool:
    if left == "." or right == ".":
        return True
    left_parts = PurePosixPath(left).parts
    right_parts = PurePosixPath(right).parts
    common = min(len(left_parts), len(right_parts))
    return left_parts[:common] == right_parts[:common]


def _validate_work_units(work_units: list[dict]) -> tuple[dict | None, dict]:
    if not work_units:
        return _error("empty_work_units", "At least one work unit is required"), {}

    by_id: dict[str, dict] = {}
    normalized_paths: dict[str, list[str]] = {}
    for index, unit in enumerate(work_units):
        if not isinstance(unit, dict):
            return _error("invalid_work_unit", f"work_units[{index}] must be an object"), {}
        missing = [field for field in WORK_UNIT_REQUIRED_FIELDS if field not in unit]
        if missing:
            return _error(
                "missing_work_unit_fields",
                f"work_units[{index}] is missing: {', '.join(missing)}",
            ), {}
        work_unit_id = unit.get("work_unit_id")
        if not isinstance(work_unit_id, str) or not work_unit_id.strip():
            return _error("invalid_work_unit_id", f"work_units[{index}].work_unit_id must be non-empty"), {}
        if work_unit_id in by_id:
            return _error("duplicate_work_unit_id", work_unit_id), {}
        for field in ("owned_paths", "dependencies", "acceptance"):
            if not isinstance(unit.get(field), list):
                return _error("invalid_work_unit_field", f"{work_unit_id}.{field} must be an array"), {}
        if not unit["owned_paths"]:
            return _error("empty_owned_paths", work_unit_id), {}
        if not unit["acceptance"]:
            return _error("empty_acceptance", work_unit_id), {}
        if not isinstance(unit.get("integration_owner"), str) or not unit["integration_owner"].strip():
            return _error("invalid_integration_owner", work_unit_id), {}
        try:
            normalized_paths[work_unit_id] = [_normalize_owned_path(str(path)) for path in unit["owned_paths"]]
        except ValueError as exc:
            return _error("invalid_owned_path", f"{work_unit_id}: {exc.args[0]}"), {}
        by_id[work_unit_id] = unit

    for work_unit_id, unit in by_id.items():
        dependencies = unit["dependencies"]
        if any(not isinstance(item, str) or not item for item in dependencies):
            return _error("invalid_dependency", work_unit_id), {}
        if len(dependencies) != len(set(dependencies)):
            return _error("duplicate_dependency", work_unit_id), {}
        missing_dependencies = [item for item in dependencies if item not in by_id]
        if missing_dependencies:
            return _error(
                "unknown_dependency",
                f"{work_unit_id}: {', '.join(missing_dependencies)}",
            ), {}
        if work_unit_id in dependencies:
            return _error("self_dependency", work_unit_id), {}

    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(work_unit_id: str) -> bool:
        if work_unit_id in visiting:
            return False
        if work_unit_id in visited:
            return True
        visiting.add(work_unit_id)
        for dependency in by_id[work_unit_id]["dependencies"]:
            if not visit(dependency):
                return False
        visiting.remove(work_unit_id)
        visited.add(work_unit_id)
        return True

    for work_unit_id in by_id:
        if not visit(work_unit_id):
            return _error("dependency_cycle", work_unit_id), {}

    dependency_closure: dict[str, set[str]] = {}

    def closure(work_unit_id: str) -> set[str]:
        if work_unit_id in dependency_closure:
            return dependency_closure[work_unit_id]
        result: set[str] = set()
        for dependency in by_id[work_unit_id]["dependencies"]:
            result.add(dependency)
            result.update(closure(dependency))
        dependency_closure[work_unit_id] = result
        return result

    for work_unit_id in by_id:
        closure(work_unit_id)

    conflicts: list[dict] = []
    ids = list(by_id)
    for index, left_id in enumerate(ids):
        for right_id in ids[index + 1 :]:
            if left_id in dependency_closure[right_id] or right_id in dependency_closure[left_id]:
                continue
            overlaps = [
                [left, right]
                for left in normalized_paths[left_id]
                for right in normalized_paths[right_id]
                if _paths_overlap(left, right)
            ]
            if overlaps:
                conflicts.append(
                    {
                        "left_work_unit_id": left_id,
                        "right_work_unit_id": right_id,
                        "overlapping_paths": overlaps,
                    }
                )

    ready_ids = [work_unit_id for work_unit_id, unit in by_id.items() if not unit["dependencies"]]
    waiting_ids = [work_unit_id for work_unit_id in by_id if work_unit_id not in ready_ids]
    return None, {
        "by_id": by_id,
        "normalized_paths": normalized_paths,
        "conflicts": conflicts,
        "ready_ids": ready_ids,
        "waiting_ids": waiting_ids,
    }


def _requests(run_id: str, work_units: list[dict], driver: str, status: str) -> list[dict]:
    requests: list[dict] = []
    for unit in work_units:
        assignment_id = f"assignment-{uuid.uuid4().hex}"
        spawn_request_id = f"spawn-{uuid.uuid4().hex}"
        requests.append(
            {
                "spawn_request_id": spawn_request_id,
                "run_id": run_id,
                "driver": driver,
                "work_unit_id": unit["work_unit_id"],
                "owned_paths": unit["owned_paths"],
                "dependencies": unit["dependencies"],
                "acceptance": unit["acceptance"],
                "integration_owner": unit["integration_owner"],
                "assignment_id": assignment_id,
                "runtime_agent_id": "",
                "spawn_call_id": "",
                "status": status,
                "result_reference": "",
                "prompt_packet_required": True,
                "work_unit": unit,
            }
        )
    return requests


def _store_requests(requests: list[dict], runtime_root: Path | None) -> None:
    now = time.time()
    with contextlib.closing(sqlite3.connect(runtime_core.init_db(runtime_root))) as con, con:
        for request in requests:
            con.execute(
                """
                insert into assignments(
                    assignment_id, spawn_request_id, run_id, work_unit_id,
                    status, request_json, created_at, updated_at
                ) values(?,?,?,?,?,?,?,?)
                """,
                (
                    request["assignment_id"],
                    request["spawn_request_id"],
                    request["run_id"],
                    request["work_unit_id"],
                    request["status"],
                    json.dumps(request, ensure_ascii=False, sort_keys=True),
                    now,
                    now,
                ),
            )


def plan(
    run_id: str,
    work_units_path: Path,
    driver: str,
    runtime_root: Path | None = None,
    host_capability: str = "unavailable",
    real_parallel_required: bool = False,
) -> dict:
    work_units = _load(work_units_path)
    validation_error, graph = _validate_work_units(work_units)
    if validation_error:
        return validation_error
    if driver == "external-agent-driver-gated":
        return {
            "status": "blocked_by_default",
            "error_code": "external_agent_driver_blocked",
            "message": "external-agent-driver-gated requires explicit policy decision",
            "recoverability": "request-policy-decision",
        }
    if driver == "auto-host-readonly":
        non_readonly = [
            unit["work_unit_id"]
            for unit in work_units
            if unit.get("resource_class", "readonly") != "readonly"
        ]
        if non_readonly:
            return _error(
                "non_readonly_auto_host",
                "auto-host-readonly only accepts readonly work units",
                "use-host-mediated-gated",
                work_unit_ids=non_readonly,
            )

    conflicts = graph["conflicts"]
    if conflicts:
        status = "blocked" if real_parallel_required else "single_agent_fallback"
        return {
            "status": status,
            "error_code": "parallel_path_conflict" if real_parallel_required else "",
            "run_id": run_id,
            "driver": driver,
            "reason": "path_conflict",
            "path_conflicts": conflicts,
            "single_agent_work_units": [unit["work_unit_id"] for unit in work_units],
            "spawn_requests": [],
            "recoverability": "revise-owned-paths-or-run-serially",
        }

    ready_units = [graph["by_id"][work_unit_id] for work_unit_id in graph["ready_ids"]]
    if driver == "dry-run":
        return {
            "status": "planned",
            "run_id": run_id,
            "driver": driver,
            "delegation_evidence": False,
            "spawn_requests": _requests(run_id, ready_units, driver, "prompt_only"),
            "waiting_on_dependencies": graph["waiting_ids"],
        }

    if host_capability != "available":
        status = "blocked" if real_parallel_required else "single_agent_fallback"
        return {
            "status": status,
            "error_code": "real_parallel_host_unavailable" if real_parallel_required else "",
            "run_id": run_id,
            "driver": driver,
            "reason": "real_host_delegation_unavailable",
            "delegation_evidence": False,
            "single_agent_work_units": [unit["work_unit_id"] for unit in work_units],
            "spawn_requests": [],
            "recoverability": "provide-real-host-or-run-single-agent",
        }
    if real_parallel_required and len(ready_units) < 2:
        return {
            "status": "blocked",
            "error_code": "insufficient_independent_ready_work",
            "run_id": run_id,
            "driver": driver,
            "ready_work_unit_ids": graph["ready_ids"],
            "waiting_on_dependencies": graph["waiting_ids"],
            "recoverability": "materialize-at-least-two-independent-work-units",
        }

    requests = _requests(run_id, ready_units, driver, "planned")
    try:
        _store_requests(requests, runtime_root)
    except sqlite3.IntegrityError as exc:
        return _error("assignment_persistence_conflict", str(exc), "replan")
    return {
        "status": "planned",
        "run_id": run_id,
        "driver": driver,
        "delegation_evidence": False,
        "spawn_requests": requests,
        "waiting_on_dependencies": graph["waiting_ids"],
    }


def _load_assignment(assignment_id: str, runtime_root: Path | None) -> dict | None:
    with contextlib.closing(sqlite3.connect(runtime_core.init_db(runtime_root))) as con, con:
        con.row_factory = sqlite3.Row
        row = con.execute(
            "select * from assignments where assignment_id=?",
            (assignment_id,),
        ).fetchone()
    return dict(row) if row else None


def _cas_assignment_update(
    runtime_root: Path | None,
    sql: str,
    parameters: tuple,
) -> dict:
    try:
        with contextlib.closing(
            sqlite3.connect(
                runtime_core.init_db(runtime_root),
                timeout=10.0,
                isolation_level=None,
            )
        ) as con:
            con.execute("pragma busy_timeout=10000")
            con.execute("begin immediate")
            try:
                cursor = con.execute(sql, parameters)
                con.commit()
            except Exception:
                con.rollback()
                raise
    except sqlite3.IntegrityError as exc:
        return {
            "applied": False,
            "error_code": "assignment_integrity_conflict",
            "message": str(exc),
        }
    except sqlite3.OperationalError as exc:
        return {
            "applied": False,
            "error_code": "assignment_database_busy",
            "message": str(exc),
        }
    return {"applied": cursor.rowcount == 1, "rowcount": cursor.rowcount}


def _check_binding(
    assignment: dict | None,
    run_id: str,
    spawn_request_id: str,
    work_unit_id: str,
) -> dict | None:
    if not assignment:
        return _error("assignment_not_found", "assignment_id is not registered", "replan")
    expected = {
        "run_id": run_id,
        "spawn_request_id": spawn_request_id,
        "work_unit_id": work_unit_id,
    }
    mismatches = {
        key: {"expected": assignment[key], "actual": value}
        for key, value in expected.items()
        if assignment[key] != value
    }
    if mismatches:
        return _error(
            "assignment_binding_mismatch",
            "request/result/run/work-unit binding mismatch",
            "use-matching-request",
            mismatches=mismatches,
        )
    return None


def bind_assignment(
    run_id: str,
    spawn_request_id: str,
    assignment_id: str,
    work_unit_id: str,
    runtime_agent_id: str = "",
    spawn_call_id: str = "",
    runtime_root: Path | None = None,
) -> dict:
    if bool(runtime_agent_id) == bool(spawn_call_id):
        return _error(
            "invalid_agent_identity",
            "exactly one of runtime_agent_id or spawn_call_id is required",
        )
    mutation = _cas_assignment_update(
        runtime_root,
        """
        update assignments
        set runtime_agent_id=?, spawn_call_id=?, status='inflight', updated_at=?
        where assignment_id=?
          and run_id=?
          and spawn_request_id=?
          and work_unit_id=?
          and status in ('planned', 'confirmed_not_started')
        """,
        (
            runtime_agent_id,
            spawn_call_id,
            time.time(),
            assignment_id,
            run_id,
            spawn_request_id,
            work_unit_id,
        ),
    )
    if mutation.get("error_code") == "assignment_integrity_conflict":
        return _error(
            "agent_identity_already_inflight",
            runtime_agent_id or spawn_call_id,
            "wait-for-slot-release",
        )
    if mutation.get("error_code") == "assignment_database_busy":
        return _error(
            "assignment_database_busy",
            mutation["message"],
            "retry-after-lock-release",
        )
    if not mutation["applied"]:
        assignment = _load_assignment(assignment_id, runtime_root)
        binding_error = _check_binding(assignment, run_id, spawn_request_id, work_unit_id)
        if binding_error:
            return binding_error
        if assignment["status"] == "inflight":
            if (
                assignment["runtime_agent_id"] == runtime_agent_id
                and assignment["spawn_call_id"] == spawn_call_id
            ):
                return {
                    "status": "OK",
                    "run_id": run_id,
                    "spawn_request_id": spawn_request_id,
                    "assignment_id": assignment_id,
                    "work_unit_id": work_unit_id,
                    "runtime_agent_id": runtime_agent_id,
                    "spawn_call_id": spawn_call_id,
                    "assignment_status": "inflight",
                    "delegation_evidence": True,
                    "idempotent": True,
                }
            return _error(
                "assignment_agent_identity_mismatch",
                "assignment is already bound to a different agent identity",
                "use-bound-agent-identity",
            )
        return _error(
            "assignment_not_dispatchable",
            assignment["status"],
            "reconcile-existing-assignment",
        )
    return {
        "status": "OK",
        "run_id": run_id,
        "spawn_request_id": spawn_request_id,
        "assignment_id": assignment_id,
        "work_unit_id": work_unit_id,
        "runtime_agent_id": runtime_agent_id,
        "spawn_call_id": spawn_call_id,
        "assignment_status": "inflight",
        "delegation_evidence": True,
        "idempotent": False,
    }


def emit_prompts(run_id: str, output_dir: Path) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)
    prompt = output_dir / f"{run_id}-prompt-1.md"
    prompt.write_text(
        "# Worker Prompt\n\nUse fresh-minimal context and return a bound structured worker result with evidence links.\n",
        encoding="utf-8",
    )
    return {"status": "OK", "run_id": run_id, "prompt_packets": [str(prompt)]}


def ingest_result(run_id: str, result_path: Path, runtime_root: Path | None = None) -> dict:
    result = json.loads(result_path.read_text(encoding="utf-8"))
    required = (
        "run_id",
        "spawn_request_id",
        "assignment_id",
        "work_unit_id",
        "status",
        "result_reference",
    )
    missing = [field for field in required if not result.get(field)]
    if missing:
        return _error("missing_result_fields", ", ".join(missing), "fix-result")
    if result["run_id"] != run_id:
        return _error(
            "result_run_mismatch",
            f"expected {run_id}, got {result['run_id']}",
            "use-matching-run",
        )
    runtime_agent_id = result.get("runtime_agent_id", "")
    spawn_call_id = result.get("spawn_call_id", "")
    if bool(runtime_agent_id) == bool(spawn_call_id):
        return _error(
            "invalid_agent_identity",
            "exactly one of runtime_agent_id or spawn_call_id is required",
            "fix-result",
        )
    if result["status"] not in TERMINAL_RESULT_STATUSES:
        return _error("invalid_worker_status", result["status"], "fix-result")
    if result["status"] in {"done", "completed"} and not result.get("evidence_links"):
        return _error(
            "empty_evidence",
            "completed worker result requires evidence_links",
            "add-evidence",
        )

    stored_status = "completed" if result["status"] in {"done", "completed"} else result["status"]
    mutation = _cas_assignment_update(
        runtime_root,
        """
        update assignments
        set status=?, result_reference=?, result_json=?, updated_at=?
        where assignment_id=?
          and run_id=?
          and spawn_request_id=?
          and work_unit_id=?
          and runtime_agent_id=?
          and spawn_call_id=?
          and status in ('inflight', 'awaiting_result_evidence', 'unknown_outcome')
        """,
        (
            stored_status,
            result["result_reference"],
            json.dumps(result, ensure_ascii=False, sort_keys=True),
            time.time(),
            result["assignment_id"],
            run_id,
            result["spawn_request_id"],
            result["work_unit_id"],
            runtime_agent_id,
            spawn_call_id,
        ),
    )
    if mutation.get("error_code") == "assignment_database_busy":
        return _error(
            "assignment_database_busy",
            mutation["message"],
            "retry-after-lock-release",
        )
    if not mutation["applied"]:
        assignment = _load_assignment(result["assignment_id"], runtime_root)
        binding_error = _check_binding(
            assignment,
            run_id,
            result["spawn_request_id"],
            result["work_unit_id"],
        )
        if binding_error:
            return binding_error
        if assignment["status"] in TERMINAL_RESULT_STATUSES | {"completed"}:
            try:
                stored_result = json.loads(assignment["result_json"] or "{}")
            except json.JSONDecodeError:
                stored_result = {}
            exact_replay = (
                assignment["status"] == stored_status
                and assignment["runtime_agent_id"] == runtime_agent_id
                and assignment["spawn_call_id"] == spawn_call_id
                and assignment["result_reference"] == result["result_reference"]
                and stored_result == result
            )
            if exact_replay:
                return {
                    "status": "OK",
                    "run_id": run_id,
                    "spawn_request_id": result["spawn_request_id"],
                    "assignment_id": result["assignment_id"],
                    "work_unit_id": result["work_unit_id"],
                    "runtime_agent_id": runtime_agent_id,
                    "spawn_call_id": spawn_call_id,
                    "worker_status": stored_status,
                    "result_reference": result["result_reference"],
                    "evidence_input": True,
                    "verified_completion": False,
                    "completion_authority": "Verification Gate",
                    "idempotent": True,
                }
            return _error(
                "assignment_result_replay_mismatch",
                "terminal assignment result replay does not exactly match stored evidence",
                "use-original-result",
            )
        if assignment["status"] not in {"inflight", "awaiting_result_evidence", "unknown_outcome"}:
            return _error(
                "assignment_not_inflight",
                assignment["status"],
                "bind-or-reconcile-assignment",
            )
        if (
            assignment["runtime_agent_id"] != runtime_agent_id
            or assignment["spawn_call_id"] != spawn_call_id
        ):
            return _error(
                "agent_identity_binding_mismatch",
                "worker result identity does not match the bound assignment",
                "use-bound-agent-identity",
            )
        return _error(
            "assignment_cas_conflict",
            "assignment changed before result ingestion",
            "reload-assignment",
        )
    return {
        "status": "OK",
        "run_id": run_id,
        "spawn_request_id": result["spawn_request_id"],
        "assignment_id": result["assignment_id"],
        "work_unit_id": result["work_unit_id"],
        "runtime_agent_id": runtime_agent_id,
        "spawn_call_id": spawn_call_id,
        "worker_status": stored_status,
        "result_reference": result["result_reference"],
        "evidence_input": True,
        "verified_completion": False,
        "completion_authority": "Verification Gate",
        "idempotent": False,
    }


def reconcile_unknown(
    run_id: str,
    spawn_request_id: str,
    assignment_id: str,
    work_unit_id: str,
    outcome: str,
    result_reference: str = "",
    runtime_root: Path | None = None,
) -> dict:
    if outcome == "still-unknown":
        next_status = "unknown_outcome"
        response_status = "blocked_unknown_outcome"
        recoverability = "query-host-before-retry"
        allowed_statuses = ("inflight",)
    elif outcome == "confirmed-not-started":
        next_status = "confirmed_not_started"
        response_status = "OK"
        recoverability = "safe-to-bind-and-retry"
        allowed_statuses = ("inflight", "unknown_outcome")
    elif outcome == "confirmed-completed":
        if not result_reference:
            return _error(
                "result_reference_required",
                "confirmed-completed requires result_reference",
                "add-evidence-reference",
            )
        next_status = "awaiting_result_evidence"
        response_status = "partial"
        recoverability = "ingest-bound-worker-result-then-verify"
        allowed_statuses = ("inflight", "unknown_outcome")
    else:
        return _error("invalid_reconciliation_outcome", outcome)

    if outcome == "confirmed-not-started":
        set_clause = """
            set runtime_agent_id='', spawn_call_id='', status=?,
                result_reference=?, updated_at=?
        """
    else:
        set_clause = """
            set status=?, result_reference=?, updated_at=?
        """
    placeholders = ", ".join("?" for _ in allowed_statuses)
    mutation = _cas_assignment_update(
        runtime_root,
        f"""
            update assignments
            {set_clause}
            where assignment_id=?
              and run_id=?
              and spawn_request_id=?
              and work_unit_id=?
              and status in ({placeholders})
        """,
        (
            next_status,
            result_reference,
            time.time(),
            assignment_id,
            run_id,
            spawn_request_id,
            work_unit_id,
            *allowed_statuses,
        ),
    )
    if mutation.get("error_code") == "assignment_database_busy":
        return _error(
            "assignment_database_busy",
            mutation["message"],
            "retry-after-lock-release",
        )
    if not mutation["applied"]:
        assignment = _load_assignment(assignment_id, runtime_root)
        binding_error = _check_binding(assignment, run_id, spawn_request_id, work_unit_id)
        if binding_error:
            return binding_error
        return _error(
            "assignment_not_reconcilable",
            assignment["status"],
            "inspect-assignment",
        )
    return {
        "status": response_status,
        "run_id": run_id,
        "spawn_request_id": spawn_request_id,
        "assignment_id": assignment_id,
        "work_unit_id": work_unit_id,
        "outcome": outcome,
        "assignment_status": next_status,
        "result_reference": result_reference,
        "verified_completion": False,
        "completion_authority": "Verification Gate",
        "recoverability": recoverability,
    }
