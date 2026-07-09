"""Supervisor reattach planning for resumed OS-level worker cohorts."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
from typing import Any

from .models import Runtime, RuntimeStatus, Task, TaskStatus, utc_now_iso
from .paths import SupervisorPaths
from .process_liveness import pid_alive


WORKER_CONTACT_STATUSES = {
    "live_broker_heartbeat",
    "live_codexmgr_heartbeat",
    "live_pid_no_heartbeat",
    "result_ready_uningested",
    "waiting_result_path",
    "stale_grace_period",
    "orphaned_needs_manual_attach",
    "lost_reassign_allowed",
    "completed",
}
TASK_REATTACH_DECISIONS = {
    "keep_assigned_and_wait",
    "ingest_result_now",
    "ask_worker_to_reheartbeat",
    "manual_attach_required",
    "reassign_after_user_confirmation",
    "mark_blocked",
}
ACTIVE_TASK_STATUSES = {
    TaskStatus.CLAIMED.value,
    TaskStatus.RUNNING.value,
    TaskStatus.WAITING_WORKER_RESULT.value,
    "claimed",
    "running",
    "waiting_worker_result",
}
COMPLETED_WORKER_STATUSES = {"completed", "done", "accepted"}
BLOCKED_ACTIONS_BEFORE_REATTACH = [
    "direct solo implementation",
    "requeue running worker task",
    "mark completed",
    "claim PASS",
    "overwrite worker result",
    "commit",
    "push",
]
DEFAULT_ALLOWED_NEXT_ACTIONS = [
    "wait for live worker",
    "ingest existing result",
    "ask worker to reheartbeat",
    "manual attach worker",
    "mark lost after confirmation",
    "reassign after confirmation",
]


def _parse_time(value: Any) -> datetime | None:
    if value in {None, ""}:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _age_seconds(value: Any, now: datetime) -> float | None:
    parsed = _parse_time(value)
    if parsed is None:
        return None
    return max(0.0, (now - parsed).total_seconds())


def _is_fresh(value: Any, now: datetime, threshold_seconds: float) -> bool:
    age = _age_seconds(value, now)
    return age is not None and age <= threshold_seconds


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _task_dict(task: Task | dict[str, Any]) -> dict[str, Any]:
    return task.to_dict() if isinstance(task, Task) else dict(task)


def _runtime_dict(runtime: Runtime | dict[str, Any]) -> dict[str, Any]:
    return runtime.to_dict() if isinstance(runtime, Runtime) else dict(runtime)


def _load_broker_snapshot(broker_root: Path | None) -> tuple[str, dict[str, Any]]:
    if broker_root is None:
        return "not_configured", {"agents": [], "tasks": []}
    db_path = broker_root / "broker.sqlite3"
    if not db_path.exists():
        return "missing", {"agents": [], "tasks": [], "database": str(db_path)}
    try:
        conn = sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True, timeout=30)
        conn.row_factory = sqlite3.Row
        try:
            agents = [dict(row) for row in conn.execute("SELECT * FROM agents ORDER BY agent_no").fetchall()]
            tasks = [dict(row) for row in conn.execute("SELECT * FROM tasks ORDER BY task_id").fetchall()]
        finally:
            conn.close()
    except sqlite3.Error as exc:
        return "blocked", {"agents": [], "tasks": [], "database": str(db_path), "error": str(exc)}
    return "ok", {"agents": agents, "tasks": tasks, "database": str(db_path)}


def _load_codexmgr_snapshot(codexmgr_db: Path | None) -> tuple[str, dict[str, Any]]:
    if codexmgr_db is None:
        return "not_configured", {"processes": []}
    if not codexmgr_db.exists():
        return "missing", {"processes": [], "database": str(codexmgr_db)}
    try:
        conn = sqlite3.connect(f"{codexmgr_db.resolve().as_uri()}?mode=ro", uri=True, timeout=30)
        conn.row_factory = sqlite3.Row
        try:
            rows = conn.execute(
                """
                SELECT process_id, process_no, pid, display_name, role, status, current_task_no,
                       current_queue_id, current_run_id, progress_text, current_progress,
                       last_seen_at, runtime_json
                FROM codex_processes
                WHERE role IN ('worker', 'reviewer', 'verifier')
                   OR runtime_json LIKE '%supervisor_domain_id%'
                   OR runtime_json LIKE '%broker_domain_id%'
                ORDER BY last_seen_at DESC, process_no
                """
            ).fetchall()
            processes = [dict(row) for row in rows]
        finally:
            conn.close()
    except sqlite3.Error as exc:
        return "blocked", {"processes": [], "database": str(codexmgr_db), "error": str(exc)}
    return "ok", {"processes": processes, "database": str(codexmgr_db)}


def _runtime_by_id(runtimes: list[Runtime | dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {str(item["runtime_id"]): item for item in (_runtime_dict(runtime) for runtime in runtimes)}


def _broker_agent_by_no(agents: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {str(agent.get("agent_no") or ""): agent for agent in agents if agent.get("agent_no")}


def _broker_task_by_id(tasks: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {str(task.get("task_id") or ""): task for task in tasks if task.get("task_id")}


def _runtime_json(process: dict[str, Any]) -> dict[str, Any]:
    value = process.get("runtime_json")
    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value.strip():
        try:
            data = json.loads(value)
        except json.JSONDecodeError:
            return {}
        return data if isinstance(data, dict) else {}
    return {}


def _codexmgr_candidates(
    processes: list[dict[str, Any]],
    *,
    task_no: str | None,
    supervisor_domain_id: str,
    broker_domain_id: str,
    runtime_id: str,
    task_id: str,
) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    for process in processes:
        runtime = _runtime_json(process)
        reattach = runtime.get("reattach") if isinstance(runtime.get("reattach"), dict) else {}
        haystack = json.dumps(runtime, ensure_ascii=False, sort_keys=True)
        if task_no and process.get("current_task_no") == task_no:
            candidates.append(process)
        elif runtime_id and str(reattach.get("runtime_id") or runtime.get("runtime_id") or "") == runtime_id:
            candidates.append(process)
        elif task_id and str(reattach.get("task_id") or runtime.get("task_id") or "") == task_id:
            candidates.append(process)
        elif supervisor_domain_id in haystack or broker_domain_id in haystack:
            candidates.append(process)
    return candidates


def _path_from(value: Any) -> Path | None:
    if not value:
        return None
    try:
        return Path(str(value)).expanduser()
    except TypeError:
        return None


def _append_unique(paths: list[Path], path: Path | None) -> None:
    if path is None:
        return
    if path not in paths:
        paths.append(path)


def _assignment_paths_for(paths: SupervisorPaths | None, task_id: str, runtime_id: str, worker_output_roots: list[Path]) -> list[Path]:
    candidates: list[Path] = []
    if paths is not None:
        _append_unique(candidates, paths.worker_output_dir(task_id, runtime_id) / "assignment.json")
    for root in worker_output_roots:
        _append_unique(candidates, root / task_id / runtime_id / "assignment.json")
    return candidates


def _candidate_paths(
    *,
    paths: SupervisorPaths | None,
    task: dict[str, Any],
    runtime_id: str,
    worker_output_roots: list[Path],
) -> dict[str, Any]:
    task_id = str(task.get("task_id") or "")
    metadata = task.get("metadata") if isinstance(task.get("metadata"), dict) else {}
    result_paths: list[Path] = []
    heartbeat_paths: list[Path] = []
    manifest_paths: list[Path] = []
    assignment_paths: list[Path] = _assignment_paths_for(paths, task_id, runtime_id, worker_output_roots)

    for key in ("result_json_path", "worker_result_json_path"):
        _append_unique(result_paths, _path_from(metadata.get(key)))
    for key in ("heartbeat_jsonl_path", "worker_heartbeat_jsonl_path"):
        _append_unique(heartbeat_paths, _path_from(metadata.get(key)))
    manifest_path = _path_from(metadata.get("launch_manifest"))
    _append_unique(manifest_paths, manifest_path)
    if manifest_path and manifest_path.exists():
        manifest = _read_json(manifest_path)
        _append_unique(result_paths, _path_from(manifest.get("result_json_path")))
        _append_unique(heartbeat_paths, _path_from(manifest.get("heartbeat_jsonl_path")))

    for assignment_path in assignment_paths:
        if assignment_path.exists():
            assignment = _read_json(assignment_path)
            _append_unique(result_paths, _path_from(assignment.get("result_json_path")))
            _append_unique(heartbeat_paths, _path_from(assignment.get("heartbeat_jsonl_path")))
            if assignment.get("launch_manifest_path"):
                _append_unique(manifest_paths, _path_from(assignment.get("launch_manifest_path")))

    if paths is not None:
        _append_unique(result_paths, paths.worker_output_dir(task_id, runtime_id) / "result.json")
        _append_unique(heartbeat_paths, paths.worker_output_dir(task_id, runtime_id) / "heartbeat.jsonl")
    for root in worker_output_roots:
        _append_unique(result_paths, root / task_id / runtime_id / "result.json")
        _append_unique(heartbeat_paths, root / task_id / runtime_id / "heartbeat.jsonl")

    return {
        "result_paths": [str(path) for path in result_paths],
        "heartbeat_paths": [str(path) for path in heartbeat_paths],
        "assignment_paths": [str(path) for path in assignment_paths],
        "manifest_paths": [str(path) for path in manifest_paths],
        "existing_result_path": str(next((path for path in result_paths if path.exists()), "")),
        "existing_heartbeat_path": str(next((path for path in heartbeat_paths if path.exists()), "")),
    }


def _result_ready(path_value: str) -> bool:
    if not path_value:
        return False
    path = Path(path_value)
    if not path.exists():
        return False
    data = _read_json(path)
    status = str(data.get("status") or "").strip()
    return bool(data) and status not in {"", "waiting_worker_result", "manual_launch_required"}


def _last_jsonl_time(path_value: str) -> str | None:
    if not path_value:
        return None
    path = Path(path_value)
    if not path.exists():
        return None
    try:
        lines = [line.strip() for line in path.read_text(encoding="utf-8", errors="replace").splitlines() if line.strip()]
    except OSError:
        return None
    for line in reversed(lines):
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        for key in ("last_seen_at", "heartbeat_at", "created_at", "timestamp"):
            if item.get(key):
                return str(item[key])
    return None


def _metadata_pids(task: dict[str, Any], runtime: dict[str, Any] | None = None, manifest_paths: list[str] | None = None) -> list[int]:
    values: list[Any] = []
    metadata = task.get("metadata") if isinstance(task.get("metadata"), dict) else {}
    runtime_metadata = runtime.get("metadata") if runtime and isinstance(runtime.get("metadata"), dict) else {}
    for source in (metadata, runtime_metadata):
        for key in (
            "pid",
            "worker_pid",
            "worker_process_pid",
            "external_worker_pid",
            "worker_pids",
            "worker_process_pids",
            "external_worker_pids",
        ):
            if key in source:
                values.append(source[key])
    for item in manifest_paths or []:
        path = Path(item)
        if not path.exists():
            continue
        manifest = _read_json(path)
        for key in ("pid", "worker_pid", "worker_process_pid", "worker_pids", "worker_process_pids", "process_id"):
            if key in manifest:
                values.append(manifest[key])
    pids: list[int] = []
    for value in values:
        iterable = value if isinstance(value, (list, tuple)) else [value]
        for item in iterable:
            try:
                pid = int(item)
            except (TypeError, ValueError):
                continue
            if pid > 0 and pid not in pids:
                pids.append(pid)
    return pids


def classify_worker_contact(worker: dict[str, Any], *, now: datetime | None = None, stale_after_seconds: float = 30, stale_grace_seconds: float = 120, allow_reassign: bool = False) -> str:
    """Classify the strongest persistent contact signal for one worker."""

    current = now or datetime.now(timezone.utc)
    if str(worker.get("worker_status") or "").lower() in COMPLETED_WORKER_STATUSES:
        return "completed"
    if _result_ready(str(worker.get("result_json_path") or "")):
        return "result_ready_uningested"
    if _is_fresh(worker.get("broker_last_seen_at"), current, stale_after_seconds):
        return "live_broker_heartbeat"
    if _is_fresh(worker.get("codexmgr_last_seen_at"), current, stale_after_seconds):
        return "live_codexmgr_heartbeat"
    if worker.get("pid_alive") is True:
        return "live_pid_no_heartbeat"
    heartbeat_path = str(worker.get("heartbeat_jsonl_path") or "")
    heartbeat_time = _last_jsonl_time(heartbeat_path)
    if _is_fresh(heartbeat_time, current, stale_after_seconds):
        worker["heartbeat_jsonl_last_seen_at"] = heartbeat_time
        return "waiting_result_path"
    if worker.get("result_path_exists") is True or str(worker.get("task_status") or "") == "waiting_worker_result":
        return "waiting_result_path"
    heartbeat_values = [
        worker.get("broker_last_seen_at"),
        worker.get("codexmgr_last_seen_at"),
        worker.get("runtime_heartbeat_at"),
        heartbeat_time,
    ]
    if any(_age_seconds(value, current) is not None and _age_seconds(value, current) <= stale_grace_seconds for value in heartbeat_values):
        return "stale_grace_period"
    if allow_reassign:
        return "lost_reassign_allowed"
    if worker.get("worker_id") or worker.get("runtime_id") or worker.get("agent_no"):
        return "stale_grace_period"
    return "orphaned_needs_manual_attach"


def classify_task_reattach_decision(task: dict[str, Any]) -> str:
    """Map worker contact status to a task-level resume decision."""

    if task.get("old_supervisor_still_alive") is True:
        return "mark_blocked"
    status = str(task.get("worker_contact_status") or "")
    if status == "result_ready_uningested":
        return "ingest_result_now"
    if status in {"live_broker_heartbeat", "live_codexmgr_heartbeat", "waiting_result_path", "completed"}:
        return "keep_assigned_and_wait"
    if status == "live_pid_no_heartbeat":
        return "ask_worker_to_reheartbeat"
    if status == "orphaned_needs_manual_attach":
        return "manual_attach_required"
    if status == "lost_reassign_allowed":
        return "reassign_after_user_confirmation"
    return "mark_blocked"


def _aggregate_decision(task_items: list[dict[str, Any]], *, old_supervisor_still_alive: bool) -> str:
    if old_supervisor_still_alive:
        return "mark_blocked"
    decisions = {str(task.get("reattach_decision") or "") for task in task_items}
    for decision in (
        "ingest_result_now",
        "ask_worker_to_reheartbeat",
        "manual_attach_required",
        "reassign_after_user_confirmation",
        "mark_blocked",
        "keep_assigned_and_wait",
    ):
        if decision in decisions:
            return decision
    return "not_required"


def _broker_root_from_task_context(task_context_root: Path | None) -> Path | None:
    if task_context_root is None:
        return None
    return task_context_root / "broker"


def _metadata_value(metadata: dict[str, Any], key: str, default: Any = None) -> Any:
    if key in metadata:
        return metadata[key]
    supervisor = metadata.get("supervisor_domains")
    if isinstance(supervisor, dict) and key in supervisor:
        return supervisor[key]
    return default


def build_supervisor_reattach_plan(
    *,
    task_no: str | None = None,
    paths: SupervisorPaths | None = None,
    session_metadata: dict[str, Any] | None = None,
    tasks: list[Task | dict[str, Any]] | None = None,
    runtimes: list[Runtime | dict[str, Any]] | None = None,
    broker_root: str | Path | None = None,
    codexmgr_db: str | Path | None = None,
    worker_output_roots: list[str | Path] | None = None,
    old_supervisor_process_id: int | str | None = None,
    new_supervisor_process_id: int | str | None = None,
    supervisor_generation: int | None = None,
    stale_after_seconds: float = 30,
    stale_grace_seconds: float = 120,
    allow_reassign: bool = False,
) -> dict[str, Any]:
    """Build a fail-closed reattach plan without mutating worker state."""

    metadata = dict(session_metadata or {})
    effective_task_no = str(task_no or _metadata_value(metadata, "task_no", "") or "").strip() or None
    supervisor_domain_id = str(_metadata_value(metadata, "supervisor_domain_id", "") or (f"sup-{effective_task_no}" if effective_task_no else "sup-unknown"))
    broker_domain_id = str(_metadata_value(metadata, "broker_domain_id", "") or (f"broker-{effective_task_no}" if effective_task_no else "broker-unknown"))
    old_pid_value = old_supervisor_process_id if old_supervisor_process_id is not None else _metadata_value(metadata, "new_supervisor_process_id")
    new_pid = int(new_supervisor_process_id if new_supervisor_process_id is not None else os.getpid())
    try:
        old_pid = int(old_pid_value) if old_pid_value not in {None, ""} else None
    except (TypeError, ValueError):
        old_pid = None
    old_supervisor_still_alive = bool(old_pid and old_pid != new_pid and pid_alive(old_pid))
    generation = int(supervisor_generation or _metadata_value(metadata, "active_supervisor_generation", 0) or 0)
    if generation <= 0:
        generation = 1

    task_context_root = _path_from(_metadata_value(metadata, "task_context_root"))
    broker_root_path = _path_from(broker_root) or _path_from(_metadata_value(metadata, "broker_root")) or _broker_root_from_task_context(task_context_root)
    codexmgr_db_path = _path_from(codexmgr_db) or _path_from(_metadata_value(metadata, "codexmgr_db"))
    roots = [Path(item).expanduser() for item in (worker_output_roots or [])]
    for value in _metadata_value(metadata, "worker_output_roots", []) or []:
        _append_unique(roots, _path_from(value))
    if paths is not None:
        _append_unique(roots, paths.worker_outputs_dir)

    broker_status, broker_snapshot = _load_broker_snapshot(broker_root_path)
    codexmgr_status, codexmgr_snapshot = _load_codexmgr_snapshot(codexmgr_db_path)
    runtime_items = _runtime_by_id(runtimes or [])
    task_items_raw = [_task_dict(task) for task in (tasks or [])]
    broker_agents = _broker_agent_by_no(list(broker_snapshot.get("agents") or []))
    broker_tasks = _broker_task_by_id(list(broker_snapshot.get("tasks") or []))
    now = datetime.now(timezone.utc)

    task_rows: list[dict[str, Any]] = []
    worker_rows: list[dict[str, Any]] = []

    seen_task_ids: set[str] = set()
    for task in task_items_raw:
        task_id = str(task.get("task_id") or "")
        if not task_id:
            continue
        seen_task_ids.add(task_id)
        status = str(task.get("status") or "")
        if status not in ACTIVE_TASK_STATUSES:
            continue
        runtime_id = str(task.get("assigned_runtime_id") or "")
        runtime = runtime_items.get(runtime_id)
        metadata_task_no = str((task.get("metadata") or {}).get("task_no") or "")
        broker_task = broker_tasks.get(task_id, {})
        agent_no = str(broker_task.get("assigned_agent") or (runtime or {}).get("metadata", {}).get("agent_no") or runtime_id or "")
        broker_agent = broker_agents.get(agent_no, {})
        candidates = _candidate_paths(paths=paths, task=task, runtime_id=runtime_id or agent_no, worker_output_roots=roots)
        result_path = candidates["existing_result_path"] or (candidates["result_paths"][0] if candidates["result_paths"] else "")
        heartbeat_path = candidates["existing_heartbeat_path"] or (candidates["heartbeat_paths"][0] if candidates["heartbeat_paths"] else "")
        codex_candidates = _codexmgr_candidates(
            list(codexmgr_snapshot.get("processes") or []),
            task_no=effective_task_no or metadata_task_no,
            supervisor_domain_id=supervisor_domain_id,
            broker_domain_id=broker_domain_id,
            runtime_id=runtime_id,
            task_id=task_id,
        )
        codex_candidate = codex_candidates[0] if codex_candidates else {}
        pids = _metadata_pids(task, runtime, candidates["manifest_paths"])
        if codex_candidate.get("pid"):
            try:
                pids.append(int(codex_candidate["pid"]))
            except (TypeError, ValueError):
                pass
        live_pids = [pid for pid in dict.fromkeys(pids) if pid_alive(pid)]
        worker = {
            "worker_id": agent_no or runtime_id,
            "runtime_id": runtime_id,
            "agent_no": agent_no,
            "task_id": task_id,
            "task_status": status,
            "role": str(task.get("role") or (runtime or {}).get("role") or broker_agent.get("role") or ""),
            "worker_status": str((runtime or {}).get("status") or broker_agent.get("status") or status),
            "broker_last_seen_at": broker_agent.get("last_seen_at"),
            "codexmgr_last_seen_at": codex_candidate.get("last_seen_at"),
            "runtime_heartbeat_at": (runtime or {}).get("heartbeat_at"),
            "pid": live_pids[0] if live_pids else (pids[0] if pids else None),
            "pid_alive": bool(live_pids),
            "result_json_path": result_path,
            "result_path_exists": bool(result_path and Path(result_path).exists()),
            "heartbeat_jsonl_path": heartbeat_path,
            "assignment_paths": candidates["assignment_paths"],
            "launch_manifest_paths": candidates["manifest_paths"],
            "sources": [
                source
                for source, available in (
                    ("session_store", bool(task)),
                    ("old_supervisor_runtime_registry", bool(runtime)),
                    ("broker", bool(broker_agent or broker_task)),
                    ("codexmgr", bool(codex_candidate)),
                    ("worker_output_manifest", bool(candidates["assignment_paths"] or candidates["manifest_paths"])),
                )
                if available
            ],
        }
        worker["contact_status"] = classify_worker_contact(
            worker,
            now=now,
            stale_after_seconds=stale_after_seconds,
            stale_grace_seconds=stale_grace_seconds,
            allow_reassign=allow_reassign,
        )
        task_row = {
            "task_id": task_id,
            "status": status,
            "assigned_runtime_id": runtime_id,
            "assigned_agent": agent_no,
            "task_no": effective_task_no or metadata_task_no,
            "worker_contact_status": worker["contact_status"],
            "result_json_path": result_path,
            "heartbeat_jsonl_path": heartbeat_path,
            "result_exists": bool(result_path and Path(result_path).exists()),
            "old_supervisor_still_alive": old_supervisor_still_alive,
            "sources": worker["sources"],
        }
        task_row["reattach_decision"] = classify_task_reattach_decision(task_row)
        worker["reattach_decision"] = task_row["reattach_decision"]
        task_rows.append(task_row)
        worker_rows.append(worker)

    for broker_task in broker_tasks.values():
        task_id = str(broker_task.get("task_id") or "")
        if not task_id or task_id in seen_task_ids or str(broker_task.get("status") or "") not in {"claimed", "running"}:
            continue
        agent_no = str(broker_task.get("assigned_agent") or "")
        broker_agent = broker_agents.get(agent_no, {})
        worker = {
            "worker_id": agent_no,
            "runtime_id": "",
            "agent_no": agent_no,
            "task_id": task_id,
            "task_status": str(broker_task.get("status") or ""),
            "role": str(broker_agent.get("role") or ""),
            "worker_status": str(broker_agent.get("status") or broker_task.get("status") or ""),
            "broker_last_seen_at": broker_agent.get("last_seen_at"),
            "codexmgr_last_seen_at": None,
            "runtime_heartbeat_at": None,
            "pid": broker_agent.get("pid"),
            "pid_alive": pid_alive(int(broker_agent["pid"])) if str(broker_agent.get("pid") or "").isdigit() else False,
            "result_json_path": str(broker_task.get("result_json_path") or ""),
            "result_path_exists": bool(broker_task.get("result_json_path") and Path(str(broker_task.get("result_json_path"))).exists()),
            "heartbeat_jsonl_path": str(broker_agent.get("heartbeat_jsonl_path") or ""),
            "assignment_paths": [],
            "launch_manifest_paths": [],
            "sources": ["broker"],
        }
        worker["contact_status"] = classify_worker_contact(
            worker,
            now=now,
            stale_after_seconds=stale_after_seconds,
            stale_grace_seconds=stale_grace_seconds,
            allow_reassign=allow_reassign,
        )
        task_row = {
            "task_id": task_id,
            "status": str(broker_task.get("status") or ""),
            "assigned_runtime_id": "",
            "assigned_agent": agent_no,
            "task_no": effective_task_no,
            "worker_contact_status": worker["contact_status"],
            "result_json_path": worker["result_json_path"],
            "heartbeat_jsonl_path": worker["heartbeat_jsonl_path"],
            "result_exists": False,
            "old_supervisor_still_alive": old_supervisor_still_alive,
            "sources": ["broker"],
        }
        task_row["reattach_decision"] = classify_task_reattach_decision(task_row)
        worker["reattach_decision"] = task_row["reattach_decision"]
        task_rows.append(task_row)
        worker_rows.append(worker)

    aggregate = _aggregate_decision(task_rows, old_supervisor_still_alive=old_supervisor_still_alive)
    result_ingest_candidates = [task["task_id"] for task in task_rows if task.get("reattach_decision") == "ingest_result_now"]
    manual_attach_required = [task["task_id"] for task in task_rows if task.get("reattach_decision") in {"manual_attach_required", "ask_worker_to_reheartbeat", "mark_blocked"}]
    reassign_candidates = [task["task_id"] for task in task_rows if task.get("reattach_decision") == "reassign_after_user_confirmation"]
    worker_registry_status = "available" if worker_rows else ("empty" if task_rows else "not_required")
    supervisor_lease_status = "needs_user_decision" if old_supervisor_still_alive else "reattachable"
    continuation_allowed = bool(task_rows) and aggregate in {"keep_assigned_and_wait", "ingest_result_now"}
    if aggregate in {"manual_attach_required", "ask_worker_to_reheartbeat", "mark_blocked", "reassign_after_user_confirmation"}:
        continuation_allowed = False

    return {
        "task_no": effective_task_no,
        "supervisor_domain_id": supervisor_domain_id,
        "broker_domain_id": broker_domain_id,
        "old_supervisor_process_id": old_pid,
        "new_supervisor_process_id": new_pid,
        "old_supervisor_status": "alive" if old_supervisor_still_alive else ("not_found" if old_pid else "unknown"),
        "supervisor_generation": generation,
        "supervisor_lease_status": supervisor_lease_status,
        "broker_status": broker_status,
        "codexmgr_status": codexmgr_status,
        "session_store_status": "available" if tasks is not None or paths is not None else "not_loaded",
        "worker_registry_status": worker_registry_status,
        "workers": worker_rows,
        "tasks": task_rows,
        "reattach_decision": aggregate,
        "worker_contact_summary": _count_by(worker_rows, "contact_status"),
        "tasks_reattach_summary": _count_by(task_rows, "reattach_decision"),
        "result_ingest_candidates": result_ingest_candidates,
        "manual_attach_required": manual_attach_required,
        "reassign_candidates": reassign_candidates,
        "continuation_allowed": continuation_allowed,
        "blocked_actions_before_reattach": list(BLOCKED_ACTIONS_BEFORE_REATTACH),
        "allowed_next_actions": list(DEFAULT_ALLOWED_NEXT_ACTIONS),
        "generated_at": utc_now_iso(),
    }


def _count_by(items: list[dict[str, Any]], key: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in items:
        value = str(item.get(key) or "missing")
        counts[value] = counts.get(value, 0) + 1
    return dict(sorted(counts.items()))


def render_supervisor_reattach_gate(plan: dict[str, Any]) -> str:
    """Render the compact Task Wizard output block for the reattach gate."""

    lines = [
        "## Supervisor Reattach Gate",
        "",
        f"- task_no: {plan.get('task_no') or ''}",
        f"- supervisor_domain_id: {plan.get('supervisor_domain_id') or ''}",
        f"- broker_domain_id: {plan.get('broker_domain_id') or ''}",
        f"- old_supervisor_status: {plan.get('old_supervisor_status') or ''}",
        f"- new_supervisor_process_id: {plan.get('new_supervisor_process_id') or ''}",
        f"- supervisor_generation: {plan.get('supervisor_generation') or ''}",
        f"- supervisor_lease_status: {plan.get('supervisor_lease_status') or ''}",
        f"- broker_status: {plan.get('broker_status') or ''}",
        f"- codexmgr_status: {plan.get('codexmgr_status') or ''}",
        f"- session_store_status: {plan.get('session_store_status') or ''}",
        f"- worker_registry_status: {plan.get('worker_registry_status') or ''}",
        f"- worker_contact_summary: {json.dumps(plan.get('worker_contact_summary') or {}, ensure_ascii=False, sort_keys=True)}",
        f"- tasks_reattach_summary: {json.dumps(plan.get('tasks_reattach_summary') or {}, ensure_ascii=False, sort_keys=True)}",
        f"- result_ingest_candidates: {json.dumps(plan.get('result_ingest_candidates') or [], ensure_ascii=False)}",
        f"- manual_attach_required: {json.dumps(plan.get('manual_attach_required') or [], ensure_ascii=False)}",
        f"- reassign_candidates: {json.dumps(plan.get('reassign_candidates') or [], ensure_ascii=False)}",
        f"- continuation_allowed: {str(bool(plan.get('continuation_allowed'))).lower()}",
        "- blocked_actions_before_reattach:",
    ]
    lines.extend(f"  - {item}" for item in plan.get("blocked_actions_before_reattach") or [])
    lines.append("- allowed_next_actions:")
    lines.extend(f"  - {item}" for item in plan.get("allowed_next_actions") or [])
    return "\n".join(lines)
