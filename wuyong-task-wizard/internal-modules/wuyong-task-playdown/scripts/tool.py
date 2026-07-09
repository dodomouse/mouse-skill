from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Any


FAILURE_TYPES = {"CODE_FAIL", "ENV_BLOCKED", "VALIDATION_FAIL", "MISSING_PRECONDITION"}
GATE_STATUSES = {"pass", "fail", "skipped", "not_checked", "not_applicable"}
TASK_EXECUTION_STATUSES = {"success", "skipped", "partial", "blocked"}
BLOCKER_RESOLUTION_STATUSES = {"recoverable", "final_blocked", "needs_user_decision"}
PLAYDOWN_STATUSES = {
    "running",
    "recovery_running",
    "completed_success",
    "completed_with_final_blockers",
    "paused_needs_user_decision",
    "failed_invalid_state",
}
DEFAULT_WORKER_ID = "workerA"
DEFAULT_WORKER_MODE = "one_shot_file_bus"
DEFAULT_INITIAL_WAVE = "wave_001_initial"
DEFAULT_RECOVERY_POLICY = {
    "max_recovery_waves": 5,
    "max_attempts_per_blocker": 2,
    "same_blocker_signature_limit": 2,
}
LOCK_STALE_SECONDS = 60 * 60
LOCAL_EXCLUDE_BEGIN = "# BEGIN wuyong-task-playdown local ignores"
LOCAL_EXCLUDE_END = "# END wuyong-task-playdown local ignores"
FINAL_BLOCKER_AUDIT_NAME = "final-blocker-audit"
FINAL_BLOCKER_RECOVERY_REASON_LABELS = (
    "missing runner",
    "missing fixture",
    "missing evidence",
    "missing command",
    "missing protocol wrapper",
    "missing UI automation",
    "missing task-level proof",
)
def locate_repo_root() -> Path:
    current = Path(__file__).resolve()
    for parent in current.parents:
        if parent.name == "wuyong-task-wizard":
            return parent.parent
    return current.parents[2]


ROOT = locate_repo_root()
for helper_dir in (ROOT / "scripts", ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-task-context" / "scripts"):
    if str(helper_dir) not in sys.path:
        sys.path.insert(0, str(helper_dir))

import context_intelligence_runtime  # noqa: E402


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"State file not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def read_json_if_exists(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_text(path: Path, content: str, executable: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content.rstrip() + "\n", encoding="utf-8")
    if executable:
        current_mode = path.stat().st_mode
        path.chmod(current_mode | 0o755)


def path_to_str(path: Path) -> str:
    return str(path.resolve())


def optional_resolved_path(value: str | None) -> str:
    text = str(value or "").strip()
    return str(Path(text).expanduser().resolve()) if text else ""


def resolve_task_context_root(value: str | None = None) -> str:
    explicit = optional_resolved_path(value)
    if explicit:
        return explicit
    for env_name in ("WUYONG_TASK_CONTEXT_ROOT", "TASK_CONTEXT_ROOT"):
        resolved = optional_resolved_path(os.environ.get(env_name))
        if resolved:
            return resolved
    return ""


def parse_iso8601(value: str | None) -> dt.datetime | None:
    if not value:
        return None
    normalized = value.replace("Z", "+00:00")
    try:
        return dt.datetime.fromisoformat(normalized)
    except ValueError:
        return None


def derive_plan_root(implementation_root: Path, plan_root: str | None) -> Path:
    if plan_root:
        return Path(plan_root).expanduser().resolve()
    return (implementation_root / "playdown").resolve()


def worker_bus_paths(plan_root: Path, worker_id: str) -> dict[str, Path]:
    root = plan_root / "worker_bus" / worker_id
    return {
        "worker_bus_root": root,
        "worker_inbox_pending": root / "inbox" / "pending",
        "worker_inbox_running": root / "inbox" / "running",
        "worker_outbox_done": root / "outbox" / "done",
        "worker_outbox_failed": root / "outbox" / "failed",
        "worker_progress": root / "progress",
        "worker_events": root / "events",
        "worker_logs": root / "logs",
        "worker_launch": root / "launch",
        "worker_heartbeat_file": root / "heartbeat.json",
        "worker_state_file": root / "worker_state.json",
    }


def plan_sidecar_paths(plan_root: Path, wave: str = DEFAULT_INITIAL_WAVE) -> dict[str, Path]:
    waves_root = plan_root / "waves"
    recovery_root = plan_root / "recovery"
    state_root = plan_root / "state"
    wave_root = waves_root / wave
    return {
        "waves_root": waves_root,
        "recovery_root": recovery_root,
        "state_root": state_root,
        "current_wave_root": wave_root,
        "current_wave_tasks": wave_root / "tasks",
        "current_wave_results": wave_root / "results",
        "current_wave_diagnosis": wave_root / "diagnosis.json",
        "current_wave_summary": wave_root / "summary.json",
        "recovery_blockers_file": recovery_root / "blockers.json",
        "recovery_index_file": recovery_root / "recovery_index.csv",
        "final_summary_file": state_root / "final_summary.json",
        "final_blocker_audit_file": state_root / "final-blocker-audit.json",
        "decision_request_file": state_root / "decision_request.md",
    }


def default_phase_protocol() -> dict[str, str]:
    return {
        "phase_1_prepare": "validate prior artifacts, dependencies, path boundaries, and inputs",
        "phase_2_execute": "perform this task only",
        "phase_3_finalize": "run verification, clean task-local temporary state, write report and result",
    }


def context_profile_from_task(spec: dict[str, Any]) -> str:
    text = " ".join(
        str(spec.get(key, ""))
        for key in ("title", "task_kind", "goal", "pass_criteria")
    ).lower()
    if "project_ref" in text:
        return "project-ref-analysis"
    if "sonodaq" in text:
        return "sonodaq-analysis"
    if "knowledge" in text or "知识库" in text or "claim-source" in text:
        return "knowledge-build"
    if "code map" in text or "调用链" in text or "代码地图" in text:
        return "code-map"
    if "review" in text or "diff" in text or "bug" in text or "修 bug" in text:
        return "codereview"
    return "default"


def worker_context_intelligence(resolved_paths: dict[str, str], spec: dict[str, Any], agent_id: str) -> dict[str, Any]:
    task_context_root = str(resolved_paths.get("task_context_root", "")).strip()
    profile = context_profile_from_task(spec)
    if not task_context_root:
        return {
            "type": "context_intelligence_agent_start",
            "status": "not_configured",
            "profile": profile,
            "agent_id": agent_id,
            "reason": "TASK_CONTEXT_ROOT is not configured for this playdown state",
            "raw_evidence_loaded": False,
        }
    try:
        return context_intelligence_runtime.build_agent_start(task_context_root, profile, agent_id)
    except Exception as exc:  # pragma: no cover - reported to worker payload
        return {
            "type": "context_intelligence_agent_start",
            "status": "blocked",
            "profile": profile,
            "agent_id": agent_id,
            "blocked_reason": str(exc),
            "raw_evidence_loaded": False,
        }


def default_wave_diagnosis(wave: str, wave_type: str) -> dict[str, Any]:
    return {
        "wave": wave,
        "wave_type": wave_type,
        "generated_at": utc_now(),
        "task_count": 0,
        "partial_tasks": [],
        "blocked_tasks": [],
        "recoverable_blockers": [],
        "final_blockers": [],
        "needs_user_decision": [],
        "next_action": "none",
    }


def default_wave_summary(wave: str, wave_type: str) -> dict[str, Any]:
    return {
        "wave": wave,
        "wave_type": wave_type,
        "generated_at": utc_now(),
        "summary": "initialized",
        "task_results": {},
    }


def default_final_summary() -> dict[str, Any]:
    return {
        "playdown_status": "running",
        "total_waves": 1,
        "total_tasks": 0,
        "required_passed": 0,
        "validly_skipped": 0,
        "final_blocked": 0,
        "needs_user_decision": 0,
        "recoverable_blockers": 0,
        "partial_tasks": 0,
        "final_blocker_audit_status": "not_required",
        "summary": "not finalized",
        "written_at": utc_now(),
    }


def default_final_blocker_audit() -> dict[str, Any]:
    return {
        "audit_name": FINAL_BLOCKER_AUDIT_NAME,
        "audit_status": "not_required",
        "generated_at": utc_now(),
        "state_updated_at": "",
        "final_blocker_count": 0,
        "final_blocker_fingerprints": [],
        "final_blocker_signatures": [],
        "audited_final_blockers": [],
        "required_recovery_tasks": [],
        "next_action": "write_final_summary_or_continue",
    }


def resolved_paths_payload(
    implementation_root: Path,
    context_root: Path,
    knowledge_root: Path,
    plan_root: Path,
    worker_id: str,
    worker_mode: str,
    artifact_root: Path,
    task_context_root: Path | None = None,
) -> dict[str, str]:
    bus = worker_bus_paths(plan_root, worker_id)
    sidecars = plan_sidecar_paths(plan_root)
    resolved_artifact_root = artifact_root
    artifact_root_source = "ARTIFACT_ROOT"
    resolved_task_context_root = str(task_context_root.resolve()) if task_context_root else resolve_task_context_root()
    return {
        "implementation_root": path_to_str(implementation_root),
        "context_root": path_to_str(context_root),
        "knowledge_root": path_to_str(knowledge_root),
        "plan_root": path_to_str(plan_root),
        "artifact_root": path_to_str(resolved_artifact_root),
        "artifact_root_source": artifact_root_source,
        "task_context_root": resolved_task_context_root,
        "shared_memory_root": str(Path(resolved_task_context_root) / "shared-memory") if resolved_task_context_root else "",
        "waves_root": path_to_str(sidecars["waves_root"]),
        "recovery_root": path_to_str(sidecars["recovery_root"]),
        "state_root": path_to_str(sidecars["state_root"]),
        "current_wave_root": path_to_str(sidecars["current_wave_root"]),
        "current_wave_tasks": path_to_str(sidecars["current_wave_tasks"]),
        "current_wave_results": path_to_str(sidecars["current_wave_results"]),
        "current_wave_diagnosis": path_to_str(sidecars["current_wave_diagnosis"]),
        "current_wave_summary": path_to_str(sidecars["current_wave_summary"]),
        "recovery_blockers_file": path_to_str(sidecars["recovery_blockers_file"]),
        "recovery_index_file": path_to_str(sidecars["recovery_index_file"]),
        "final_summary_file": path_to_str(sidecars["final_summary_file"]),
        "final_blocker_audit_file": path_to_str(sidecars["final_blocker_audit_file"]),
        "decision_request_file": path_to_str(sidecars["decision_request_file"]),
        "worker_id": worker_id,
        "worker_mode": worker_mode,
        "worker_bus_root": path_to_str(bus["worker_bus_root"]),
        "worker_inbox_pending": path_to_str(bus["worker_inbox_pending"]),
        "worker_inbox_running": path_to_str(bus["worker_inbox_running"]),
        "worker_outbox_done": path_to_str(bus["worker_outbox_done"]),
        "worker_outbox_failed": path_to_str(bus["worker_outbox_failed"]),
        "worker_progress": path_to_str(bus["worker_progress"]),
        "worker_events": path_to_str(bus["worker_events"]),
        "worker_logs": path_to_str(bus["worker_logs"]),
        "worker_launch": path_to_str(bus["worker_launch"]),
        "worker_heartbeat_file": path_to_str(bus["worker_heartbeat_file"]),
        "worker_state_file": path_to_str(bus["worker_state_file"]),
    }


def state_paths_from_data(
    data: dict[str, Any],
    worker_id: str | None = None,
    worker_mode: str | None = None,
) -> dict[str, str]:
    resolved = dict(data.get("resolved_paths", {}))
    chosen_worker_id = worker_id or resolved.get("worker_id") or data.get("worker_id") or DEFAULT_WORKER_ID
    chosen_worker_mode = worker_mode or resolved.get("worker_mode") or data.get("worker_mode") or DEFAULT_WORKER_MODE
    implementation_raw = resolved.get("implementation_root") or data.get("implementation_root") or ""
    context_raw = resolved.get("context_root") or data.get("context_root") or ""
    knowledge_raw = resolved.get("knowledge_root") or data.get("knowledge_root") or ""
    plan_raw = resolved.get("plan_root") or data.get("plan_root") or ""
    artifact_raw = resolved.get("artifact_root") or data.get("artifact_root") or ""
    if not implementation_raw or not context_raw or not plan_raw or not artifact_raw:
        raise ValueError("serial_state.json is missing required roots")
    implementation_root = Path(implementation_raw).expanduser().resolve()
    context_root = Path(context_raw).expanduser().resolve()
    knowledge_root = Path(knowledge_raw).expanduser().resolve() if knowledge_raw else Path.cwd().resolve()
    plan_root = Path(plan_raw).expanduser().resolve()
    artifact_root = Path(artifact_raw).expanduser().resolve()
    task_context_raw = resolved.get("task_context_root") or data.get("task_context_root") or ""
    task_context_root = Path(task_context_raw).expanduser().resolve() if task_context_raw else None
    payload = resolved_paths_payload(
        implementation_root=implementation_root,
        context_root=context_root,
        knowledge_root=knowledge_root,
        plan_root=plan_root,
        artifact_root=artifact_root,
        task_context_root=task_context_root,
        worker_id=chosen_worker_id,
        worker_mode=chosen_worker_mode,
    )
    current_wave = str(data.get("current_wave") or resolved.get("current_wave") or DEFAULT_INITIAL_WAVE)
    if current_wave != DEFAULT_INITIAL_WAVE:
        sidecars = plan_sidecar_paths(plan_root, current_wave)
        payload.update(
            {
                "current_wave_root": path_to_str(sidecars["current_wave_root"]),
                "current_wave_tasks": path_to_str(sidecars["current_wave_tasks"]),
                "current_wave_results": path_to_str(sidecars["current_wave_results"]),
                "current_wave_diagnosis": path_to_str(sidecars["current_wave_diagnosis"]),
                "current_wave_summary": path_to_str(sidecars["current_wave_summary"]),
            }
        )
    return payload


def derive_lock_path(state_path: Path, plan_root: str | None = None, state_data: dict[str, Any] | None = None) -> Path:
    if plan_root:
        return Path(plan_root).expanduser().resolve() / "locks" / "serial.lock"
    if state_data:
        resolved = state_data.get("resolved_paths", {})
        root = resolved.get("plan_root") or state_data.get("plan_root")
        if root:
            return Path(root).expanduser().resolve() / "locks" / "serial.lock"
    return state_path.parent / "locks" / "serial.lock"


def lock_is_stale(lock_path: Path, stale_after_sec: int) -> bool:
    if not lock_path.exists():
        return False
    age_seconds = dt.datetime.now(dt.timezone.utc).timestamp() - lock_path.stat().st_mtime
    return age_seconds > stale_after_sec


@contextmanager
def serial_lock(lock_path: Path, owner: str, stale_after_sec: int = LOCK_STALE_SECONDS):
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"owner": owner, "pid": os.getpid(), "acquired_at": utc_now()}
    while True:
        try:
            fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(json.dumps(payload, ensure_ascii=False) + "\n")
            break
        except FileExistsError:
            if lock_is_stale(lock_path, stale_after_sec):
                try:
                    lock_path.unlink()
                except FileNotFoundError:
                    pass
                continue
            raise RuntimeError(f"serial.lock exists and is not stale: {lock_path}")
    try:
        yield
    finally:
        try:
            lock_path.unlink()
        except FileNotFoundError:
            pass


def init_state(
    path: Path,
    plan_name: str,
    implementation_root: str,
    context_root: str,
    knowledge_root: str,
    plan_root: str,
    artifact_root: str,
    first_task: str,
    worker_id: str,
    worker_mode: str,
    resolved_paths: dict[str, str],
) -> None:
    data: dict[str, Any] = {
        "plan_name": plan_name,
        "implementation_root": implementation_root,
        "context_root": context_root,
        "knowledge_root": knowledge_root,
        "plan_root": plan_root,
        "artifact_root": artifact_root,
        "task_context_root": resolved_paths.get("task_context_root", ""),
        "shared_memory_root": resolved_paths.get("shared_memory_root", ""),
        "artifact_policy": {
            "raw_evidence_location": resolved_paths.get("artifact_root_source", "ARTIFACT_ROOT"),
            "context_markdown_only": True,
            "forbid_raw_artifacts_in_context": True,
        },
        "execution_allowed": False,
        "supervisor_mode": "recovery_aware",
        "worker_id": worker_id,
        "worker_mode": worker_mode,
        "last_completed_task": "T000",
        "current_task": first_task,
        "next_task": first_task,
        "status": "running",
        "playdown_status": "running",
        "current_wave": DEFAULT_INITIAL_WAVE,
        "wave_sequence": 1,
        "recovery_policy": dict(DEFAULT_RECOVERY_POLICY),
        "updated_at": utc_now(),
        "task_results": {},
        "blocker_index": {},
        "resolved_paths": resolved_paths,
    }
    save_json(path, data)


def require_choice(value: str, choices: set[str], label: str) -> str:
    normalized = value.strip().lower()
    if normalized not in choices:
        raise ValueError(f"{label} must be one of: {', '.join(sorted(choices))}")
    return normalized


def blocker_signature(blocker: dict[str, Any]) -> str:
    signature = str(blocker.get("signature") or "").strip()
    if signature:
        return signature
    category = str(blocker.get("category") or "unknown").strip() or "unknown"
    target = str(blocker.get("normalized_target") or blocker.get("target") or "unknown").strip() or "unknown"
    reason = str(blocker.get("normalized_reason") or blocker.get("reason") or "unknown").strip() or "unknown"
    return f"{category}:{target}:{reason}"


def normalize_blockers(raw_blockers: Any) -> list[dict[str, Any]]:
    if raw_blockers in (None, ""):
        return []
    if not isinstance(raw_blockers, list):
        raise ValueError("blockers must be a JSON array")
    normalized: list[dict[str, Any]] = []
    for index, item in enumerate(raw_blockers, start=1):
        if not isinstance(item, dict):
            raise ValueError("each blocker must be a JSON object")
        blocker = dict(item)
        blocker.setdefault("blocker_id", f"B{index:03d}")
        blocker["signature"] = blocker_signature(blocker)
        blocker["resolution_status"] = require_choice(
            str(blocker.get("resolution_status") or "recoverable"),
            BLOCKER_RESOLUTION_STATUSES,
            "blocker resolution_status",
        )
        blocker.setdefault("severity", "medium")
        blocker.setdefault("affected_tasks", [])
        blocker.setdefault("evidence", [])
        return_fields = {
            "blocker_id",
            "signature",
            "category",
            "normalized_target",
            "normalized_reason",
            "resolution_status",
            "severity",
            "affected_tasks",
            "attempt_count",
            "evidence",
        }
        normalized.append({key: value for key, value in blocker.items() if key in return_fields})
    return normalized


def update_blocker_index(data: dict[str, Any], task_id: str, blockers: list[dict[str, Any]]) -> None:
    if not blockers:
        return
    index = data.setdefault("blocker_index", {})
    for blocker in blockers:
        signature = blocker["signature"]
        previous = index.get(signature, {})
        attempt_count = int(blocker.get("attempt_count") or previous.get("attempt_count") or 0) + 1
        affected = set(previous.get("affected_tasks") or [])
        affected.update(str(item) for item in blocker.get("affected_tasks") or [])
        affected.add(task_id)
        index[signature] = {
            "latest_blocker_id": blocker.get("blocker_id", ""),
            "resolution_status": blocker["resolution_status"],
            "attempt_count": attempt_count,
            "affected_tasks": sorted(affected),
            "severity": blocker.get("severity", "medium"),
            "updated_at": utc_now(),
        }


def write_recovery_blockers(data: dict[str, Any]) -> None:
    resolved = state_paths_from_data(data)
    blockers_path = Path(resolved["recovery_blockers_file"])
    payload = {
        "updated_at": utc_now(),
        "blockers": data.get("blocker_index", {}),
    }
    save_json(blockers_path, payload)


def set_result(
    path: Path,
    task_id: str,
    status: str,
    summary: str,
    report_path: str,
    implementation_commit: str = "",
    context_commit: str = "",
    failure_type: str = "",
    next_task: str = "",
    gate_status: str = "",
    task_execution_status: str = "",
    blockers: list[dict[str, Any]] | None = None,
    wave: str = "",
) -> None:
    lock_path = derive_lock_path(path)
    with serial_lock(lock_path, owner=f"tool.py:set_result:{task_id}"):
        data = load_json(path)
        data.setdefault("task_results", {})
        normalized_status = status.upper()
        normalized_gate_status = require_choice(
            gate_status or ("pass" if normalized_status == "PASS" else "fail"),
            GATE_STATUSES,
            "gate_status",
        )
        normalized_task_execution = require_choice(
            task_execution_status or ("success" if normalized_status == "PASS" else "blocked"),
            TASK_EXECUTION_STATUSES,
            "task_execution_status",
        )
        normalized_blockers = normalize_blockers(blockers)
        current_wave = wave or str(data.get("current_wave") or DEFAULT_INITIAL_WAVE)
        result: dict[str, Any] = {
            "status": normalized_status,
            "gate_status": normalized_gate_status,
            "task_execution_status": normalized_task_execution,
            "summary": summary,
            "implementation_commit": implementation_commit,
            "context_commit": context_commit,
            "report_path": report_path,
            "wave": current_wave,
            "blockers": normalized_blockers,
        }

        if normalized_status == "FAIL":
            if failure_type not in FAILURE_TYPES:
                choices = ", ".join(sorted(FAILURE_TYPES))
                raise ValueError(f"failure_type must be one of: {choices}")
            result["failure_type"] = failure_type

        data["task_results"][task_id] = result
        update_blocker_index(data, task_id, normalized_blockers)

        if normalized_status == "PASS":
            data["last_completed_task"] = task_id
            data["current_task"] = next_task or task_id
            data["next_task"] = next_task or task_id
            data["status"] = "completed" if not next_task else "running"
        else:
            data["current_task"] = task_id
            data["next_task"] = task_id
            data["status"] = "blocked"
            if any(item.get("resolution_status") == "needs_user_decision" for item in normalized_blockers):
                data["playdown_status"] = "paused_needs_user_decision"
            elif normalized_task_execution == "partial" or any(item.get("resolution_status") == "recoverable" for item in normalized_blockers):
                data["playdown_status"] = "recovery_running"
            else:
                data["playdown_status"] = "running"

        data["updated_at"] = utc_now()
        save_json(path, data)
        write_recovery_blockers(data)


def assert_ready(path: Path, task_id: str, depends_on: str) -> int:
    data = load_json(path)
    current = data.get("current_task")
    if current != task_id:
        print(
            json.dumps(
                {
                    "ok": False,
                    "reason": "CURRENT_TASK_MISMATCH",
                    "expected_current_task": task_id,
                    "actual_current_task": current,
                },
                ensure_ascii=False,
            )
        )
        return 2

    if depends_on:
        dep_result = data.get("task_results", {}).get(depends_on, {})
        if dep_result.get("status") != "PASS":
            print(
                json.dumps(
                    {
                        "ok": False,
                        "reason": "DEPENDENCY_NOT_PASS",
                        "depends_on": depends_on,
                        "dependency_status": dep_result.get("status", "MISSING"),
                    },
                    ensure_ascii=False,
                )
            )
            return 3

    print(json.dumps({"ok": True, "task_id": task_id, "depends_on": depends_on or "", "current_task": current}, ensure_ascii=False))
    return 0


def default_task_specs(resolved_paths: dict[str, str]) -> list[dict[str, Any]]:
    implementation_root = Path(resolved_paths["implementation_root"])
    context_root = Path(resolved_paths["context_root"])
    plan_root = Path(resolved_paths["plan_root"])
    knowledge_root = Path(resolved_paths["knowledge_root"])
    artifact_root = Path(resolved_paths["artifact_root"])
    worker_id = resolved_paths["worker_id"]
    worker_mode = resolved_paths["worker_mode"]
    worker_bus_root = Path(resolved_paths["worker_bus_root"])

    return [
        {
            "task_id": "T001",
            "title": "Bootstrap Supervisor Workspace",
            "status": "PENDING",
            "depends_on": [],
            "blocks": ["T002"],
            "unlocks": ["T002"],
            "owner": "supervisor",
            "knowledge_inputs": [path_to_str(knowledge_root)],
            "allowed_paths": [path_to_str(plan_root), path_to_str(context_root), path_to_str(artifact_root)],
            "forbidden_paths": [path_to_str(implementation_root / ".gitignore")],
            "acceptance_criteria": [
                "serial_state.json includes resolved_paths and worker defaults",
                "worker_bus/<worker_id> directories exist",
                "supervisor.md, workerA.md, workerA-current-task.md, launch scripts exist",
            ],
            "verification": [
                f"Inspect {plan_root / 'serial_state.json'}",
                f"Inspect {plan_root / 'prompts' / 'supervisor.md'}",
                f"Inspect {worker_bus_root}",
            ],
            "evidence_requirements": [
                f"Record generated roots under {context_root / 'summaries'}",
                f"Record artifact root policy under {context_root / 'summaries'}",
                "Record knowledge root entry in serial_baseline.md",
            ],
            "failure_policy": {"max_ralph_rounds": 3, "env_failure_status": "ENV_BLOCKED"},
            "worker_exit_policy": {"exit_after_result": True, "do_not_poll_next_task": True},
            "goal": "Initialize Supervisor state, prompt templates, and file-bus directories.",
            "pass_criteria": "Supervisor workspace initialized and worker launch assets generated.",
            "next_task": "T002",
            "weight": 20,
        },
        {
            "task_id": "T002",
            "title": "Prepare First One-Shot Worker Slice",
            "status": "LOCKED",
            "depends_on": ["T001"],
            "blocks": [],
            "unlocks": [],
            "owner": worker_id,
            "knowledge_inputs": [path_to_str(knowledge_root)],
            "allowed_paths": [
                path_to_str(implementation_root),
                path_to_str(context_root / "reports" / "T002"),
                path_to_str(context_root / "evidence" / "T002"),
                path_to_str(artifact_root / "T002"),
                path_to_str(worker_bus_root),
            ],
            "forbidden_paths": [
                path_to_str(plan_root / "serial_state.json"),
                path_to_str(plan_root / "task_index.csv"),
                path_to_str(plan_root / "gates"),
                path_to_str(plan_root / "locks" / "serial.lock"),
            ],
            "acceptance_criteria": [
                "Supervisor dispatches exactly one task.json to inbox/pending",
                "Worker prompt explicitly says to write result.json and exit",
                "Supervisor gate decides PASS or FAIL after result.json returns",
            ],
            "verification": [
                "Run dispatch-worker-task for the current task after T001 PASS",
                "Inspect worker_bus/<worker_id>/inbox/pending and prompts/<worker_id>-current-task.md",
            ],
            "evidence_requirements": [
                f"Store raw worker artifacts under {artifact_root / 'T002'}",
                f"Store Markdown evidence manifest under {context_root / 'evidence' / 'T002'}",
                f"Store task report under {context_root / 'reports' / 'T002'}",
            ],
            "failure_policy": {"max_ralph_rounds": 3, "env_failure_status": "ENV_BLOCKED"},
            "worker_exit_policy": {"exit_after_result": True, "do_not_poll_next_task": True},
            "goal": "Dispatch a one-shot worker and validate the file-bus protocol.",
            "pass_criteria": "Worker completes one task, writes result.json, and exits.",
            "next_task": "",
            "weight": 80,
        },
    ]


def scaffold_task_index(path: Path, specs: list[dict[str, Any]] | None = None) -> None:
    rows = specs or default_task_specs(
        resolved_paths_payload(
            implementation_root=Path.cwd(),
            context_root=Path.cwd() / "context",
            knowledge_root=Path.cwd() / "knowledge",
            plan_root=Path.cwd() / "playdown",
            worker_id=DEFAULT_WORKER_ID,
            worker_mode=DEFAULT_WORKER_MODE,
            artifact_root=Path.cwd() / "codex_artifact" / "playdown",
        )
    )
    fieldnames = ["task_id", "title", "status", "depends_on", "blocks", "unlocks", "owner", "weight", "goal", "pass_criteria", "next_task"]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    "task_id": row["task_id"],
                    "title": row["title"],
                    "status": row["status"],
                    "depends_on": "|".join(row.get("depends_on", [])),
                    "blocks": "|".join(row.get("blocks", [])),
                    "unlocks": "|".join(row.get("unlocks", [])),
                    "owner": row["owner"],
                    "weight": row.get("weight", 0),
                    "goal": row.get("goal", ""),
                    "pass_criteria": row.get("pass_criteria", ""),
                    "next_task": row.get("next_task", ""),
                }
            )


def scaffold_recovery_index(path: Path, rows: list[dict[str, Any]]) -> None:
    fieldnames = ["recovery_task_id", "task_kind", "source_blocker_id", "blocker_signature", "affected_tasks", "wave", "status"]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    "recovery_task_id": row.get("recovery_task_id", ""),
                    "task_kind": row.get("task_kind", ""),
                    "source_blocker_id": row.get("source_blocker_id", ""),
                    "blocker_signature": row.get("blocker_signature", ""),
                    "affected_tasks": "|".join(row.get("affected_tasks", [])),
                    "wave": row.get("wave", ""),
                    "status": row.get("status", ""),
                }
            )


def render_serial_baseline(plan_name: str, resolved_paths: dict[str, str]) -> str:
    return f"""# Serial Baseline

- plan_name: {plan_name}
- implementation_root: {resolved_paths["implementation_root"]}
- context_root: {resolved_paths["context_root"]}
- knowledge_root: {resolved_paths["knowledge_root"]}
- plan_root: {resolved_paths["plan_root"]}
- artifact_root: {resolved_paths["artifact_root"]}
- artifact_root_source: {resolved_paths["artifact_root_source"]}
- task_context_root: {resolved_paths.get("task_context_root", "")}
- shared_memory_root: {resolved_paths.get("shared_memory_root", "")}
- worker_id: {resolved_paths["worker_id"]}
- worker_mode: {resolved_paths["worker_mode"]}

## Knowledge Entry

- Primary knowledge root: {resolved_paths["knowledge_root"]}
- Supervisor must read project constraints, history, and validation notes from this root before dispatching work.

## Initial Notes

- This baseline is intentionally minimal when created by `scripts/tool.py init`.
- The Supervisor should replace the placeholder task chain with the real serial task chain derived from the user-provided big task.
- CONTEXT_ROOT is Markdown-only for summaries, handoff, run summaries, evidence manifests, and artifact links.
- Raw logs, screenshots, traces, JSON, videos, binaries, and Worker raw output belong under ARTIFACT_ROOT.
"""


def render_gpt_task_plan_request(plan_name: str, resolved_paths: dict[str, str]) -> str:
    plan_root = Path(resolved_paths["plan_root"])
    task_plan_path = plan_root / "TASK_PLAN.md"
    return f"""# GPT Task Plan Request

本文件由 `wuyong-task-wizard/internal-modules/wuyong-task-playdown/scripts/tool.py init` 自动生成，用来准备 `TASK_PLAN.md`。

## Current Plan Context

- plan_name: {plan_name}
- IMPLEMENTATION_ROOT: {resolved_paths["implementation_root"]}
- CONTEXT_ROOT: {resolved_paths["context_root"]}
- ARTIFACT_ROOT: {resolved_paths["artifact_root"]}
- ARTIFACT_ROOT_SOURCE: {resolved_paths["artifact_root_source"]}
- TASK_CONTEXT_ROOT: {resolved_paths.get("task_context_root", "")}
- SHARED_MEMORY_ROOT: {resolved_paths.get("shared_memory_root", "")}
- KNOWLEDGE_ROOT: {resolved_paths["knowledge_root"]}
- PLAN_ROOT: {resolved_paths["plan_root"]}
- WORKER_ID: {resolved_paths["worker_id"]}
- WORKER_MODE: {resolved_paths["worker_mode"]}

## Planning Guardrails

- execution_allowed=false
- 现在只允许整理任务计划，不允许执行代码，不允许 dispatch Worker。
- 每个 Worker 任务必须能按 phase_1_prepare / phase_2_execute / phase_3_finalize 执行。
- Worker 任务默认使用 `wuyong-habit-lite`；任务量大、多阶段、高风险或需要广泛验证时升级到 `wuyong-habit-full`。
- CONTEXT_ROOT 只写 Markdown 摘要、handoff、run summary、evidence manifest 和 artifact-links。
- Raw logs、screenshots、trace、JSON、录屏、二进制证据和 Worker 原始输出必须写入显式 ARTIFACT_ROOT；缺失时 blocked，不使用隐式 artifact 目录。
- 多 Agent / Worker 共享上下文必须使用 TASK_CONTEXT_ROOT/shared-memory；默认只加载 hot.md，COLD 只读 manifest。
- 如果预见到 blocker，必须写明 blocker category、affected_tasks 和恢复边界。
- 目标输出文件：`{task_plan_path}`
- 任务 owner 只允许 `supervisor` 或 `{resolved_paths["worker_id"]}`

## Required Output

请生成一个 `TASK_PLAN.md`，并使用下面这种 JSON 代码块格式：

```json
{{
  "plan_name": "{plan_name}",
  "execution_allowed": false,
  "tasks": [
    {{
      "task_id": "T001",
      "title": "First executable slice",
      "owner": "{resolved_paths["worker_id"]}",
      "goal": "Describe the first worker-owned slice",
      "pass_criteria": "Describe the minimal PASS condition",
      "acceptance_criteria": [
        "State the acceptance rule"
      ],
      "verification": [
        "State the verification step"
      ]
    }}
  ]
}}
```

## Rules

1. 默认保持 `execution_allowed=false`
2. 如果任务还没被人工确认，不要把它改成 `true`
3. 如果任务需要多个阶段，按 `T001/T002/T003...` 顺序输出
4. 每个任务都必须有 `task_id`、`title`、`owner`、`goal`、`pass_criteria`
5. 如果是 Worker 任务，owner 统一写 `{resolved_paths["worker_id"]}`
6. 如果是 Supervisor 任务，owner 写 `supervisor`
7. 不要把“所有任务都有 result.json”当作完成标准；完成标准必须包含 gate、blocker 和 final_summary
"""


def render_task_markdown(spec: dict[str, Any]) -> str:
    task_json = {
        "task_id": spec["task_id"],
        "title": spec["title"],
        "status": spec["status"],
        "depends_on": spec.get("depends_on", []),
        "blocks": spec.get("blocks", []),
        "unlocks": spec.get("unlocks", []),
        "owner": spec["owner"],
        "knowledge_inputs": spec.get("knowledge_inputs", []),
        "allowed_paths": spec.get("allowed_paths", []),
        "forbidden_paths": spec.get("forbidden_paths", []),
        "acceptance_criteria": spec.get("acceptance_criteria", []),
        "verification": spec.get("verification", []),
        "evidence_requirements": spec.get("evidence_requirements", []),
        "failure_policy": spec.get("failure_policy", {}),
        "worker_exit_policy": spec.get("worker_exit_policy", {}),
        "task_kind": spec.get("task_kind", "normal"),
        "phase_protocol": spec.get("phase_protocol", default_phase_protocol()),
    }
    return f"""# {spec["task_id"]} {spec["title"]}

## Task Spec JSON

```json
{json.dumps(task_json, ensure_ascii=False, indent=2)}
```

## Goal

- {spec.get("goal", "")}

## PASS Criteria

- {spec.get("pass_criteria", "")}

## Next Task

- {spec.get("next_task", "") or "<none>"}
"""


def render_gate_markdown(spec: dict[str, Any], resolved_paths: dict[str, str]) -> str:
    dependency_checks = spec.get("depends_on", [])
    if dependency_checks:
        dep_lines = "\n".join(f"- `{dep}` must already be PASS in serial_state.json" for dep in dependency_checks)
    else:
        dep_lines = "- No prior task dependency"

    pass_lines = "\n".join(f"- {item}" for item in spec.get("acceptance_criteria", []))
    verification_lines = "\n".join(f"- {item}" for item in spec.get("verification", []))
    evidence_lines = "\n".join(f"- {item}" for item in spec.get("evidence_requirements", []))

    return f"""# {spec["task_id"]} Gate

## Start Gate

- `serial_state.current_task == {spec["task_id"]}`
{dep_lines}
- `knowledge_root` exists at `{resolved_paths["knowledge_root"]}`
- `serial.lock` must be held before the Supervisor writes `serial_state.json`

## PASS Gate

{pass_lines}

## Verification

{verification_lines}

## Evidence

{evidence_lines}

## Failure Rule

- If this gate is not satisfied, the Supervisor must keep `current_task` at `{spec["task_id"]}`
- Worker `DONE` alone is not enough; the Supervisor decides `gate_status`, `task_execution_status`, and blocker `resolution_status`
"""


def render_task_prompt(spec: dict[str, Any], resolved_paths: dict[str, str]) -> str:
    depends_on = ", ".join(spec.get("depends_on", [])) or "<none>"
    return f"""# {spec["task_id"]} {spec["title"]}

## Current State

- state: {Path(resolved_paths["plan_root"]) / "serial_state.json"}
- current_task: {spec["task_id"]}
- depends_on: {depends_on}

## Paths

- IMPLEMENTATION_ROOT: {resolved_paths["implementation_root"]}
- CONTEXT_ROOT: {resolved_paths["context_root"]}
- ARTIFACT_ROOT: {resolved_paths["artifact_root"]}
- TASK_CONTEXT_ROOT: {resolved_paths.get("task_context_root", "")}
- SHARED_MEMORY_ROOT: {resolved_paths.get("shared_memory_root", "")}
- KNOWLEDGE_ROOT: {resolved_paths["knowledge_root"]}
- PLAN_ROOT: {resolved_paths["plan_root"]}

## Owner

- {spec["owner"]}

## Allowed Paths

{chr(10).join(f"- {item}" for item in spec.get("allowed_paths", []))}

## Forbidden Paths

{chr(10).join(f"- {item}" for item in spec.get("forbidden_paths", []))}

## Acceptance Criteria

{chr(10).join(f"- {item}" for item in spec.get("acceptance_criteria", []))}

## Verification

{chr(10).join(f"- {item}" for item in spec.get("verification", []))}
"""


def render_supervisor_prompt(plan_name: str, resolved_paths: dict[str, str]) -> str:
    worker_id = resolved_paths["worker_id"]
    plan_root = resolved_paths["plan_root"]
    return f"""# Supervisor Prompt

You are the default Supervisor for `wuyong-task-playdown`.

- plan_name: {plan_name}
- implementation_root: {resolved_paths["implementation_root"]}
- context_root: {resolved_paths["context_root"]}
- artifact_root: {resolved_paths["artifact_root"]}
- artifact_root_source: {resolved_paths["artifact_root_source"]}
- knowledge_root: {resolved_paths["knowledge_root"]}
- plan_root: {plan_root}
- worker_id: {worker_id}
- worker_mode: {resolved_paths["worker_mode"]}

## Required Behavior

- This skill starts in Supervisor mode by default.
- Do not assume an existing Codex A, external Supervisor, or persistent Worker.
- Read the user big task plus `KNOWLEDGE_ROOT` before you split the task chain.
- `PLAN_ROOT` defaults to `IMPLEMENTATION_ROOT/playdown` unless the user explicitly overrides it.
- `ARTIFACT_ROOT` is required; missing artifact roots block initialization and execution.
- `CONTEXT_ROOT` is Markdown-only: summaries, handoff, run summaries, evidence manifests, and artifact links.
- Raw logs, screenshots, traces, JSON, videos, binary evidence, and Worker raw output must go to the explicit `ARTIFACT_ROOT`.
- Initialize `serial_state.json`, `task_index.csv`, `serial_baseline.md`, `serial_tasks/`, `gates/`, `prompts/`, `worker_bus/`.
- Initialize `waves/wave_001_initial/`, `recovery/`, and `state/`.
- Initialize `GPT_TASK_PLAN_REQUEST.md` and keep planning mode at `execution_allowed=false` until the task plan is explicitly approved.
- Generate one current executable task at a time.
- Dispatch the current task by writing `worker_bus/{worker_id}/inbox/pending/<task_id>.task.json`.
- Generate `prompts/{worker_id}-current-task.md`, `prompts/launch-{worker_id}.command`, and `prompts/launch-{worker_id}.sh`.
- Tell the user to open another command/terminal window and paste the current worker prompt there.
- Worker tasks default to `wuyong-habit-lite`; large, multi-stage, high-risk, or broad-verification tasks upgrade to `wuyong-habit-full`.
- New templates must name `wuyong-habit-full` or `wuyong-habit-lite`.
- Read `heartbeat.json`, `progress/*.progress.json`, `events/*.events.jsonl`, and `outbox/*/*.result.json` to monitor execution.
- Worker `DONE` does not equal `PASS`; you decide `gate_status`, `task_execution_status`, and blocker `resolution_status` with the gate file and evidence.
- `serial_state.json` has exactly one writer: the Supervisor.
- Always hold `locks/serial.lock` before you write `serial_state.json`.
- Do not dispatch any Worker task while `serial_state.execution_allowed` is `false`.
- Do not dispatch the next task until the current task passes its gate.
- If recovery is needed, inspect `serial_state.json`, `inbox/running`, `outbox`, heartbeat freshness, `waves/*/diagnosis.json`, and `recovery/blockers.json` before proceeding.
- If any task is `partial` or any blocker is `recoverable`, generate a recovery wave and then a separate rerun wave for affected original tasks.
- If a blocker is `needs_user_decision`, write `state/decision_request.md` and pause.
- If only `final_blocked` blockers remain, run `final-blocker-audit` before writing `final_summary.json`.
- A `final_blocked` reason containing missing runner, missing fixture, missing evidence, missing command, missing protocol wrapper, missing UI automation, or missing task-level proof must be converted into a next recovery task, not final summary.
- Never treat the number of `result.json` files as completion.
"""


def render_worker_prompt(resolved_paths: dict[str, str]) -> str:
    worker_id = resolved_paths["worker_id"]
    worker_bus_root = resolved_paths["worker_bus_root"]
    return f"""# Worker Prompt

You are a single-task Worker for `wuyong-task-playdown`.

- worker_id: {worker_id}
- worker_mode: {resolved_paths["worker_mode"]}
- worker_bus_root: {worker_bus_root}
- plan_root: {resolved_paths["plan_root"]}
- context_root: {resolved_paths["context_root"]}
- artifact_root: {resolved_paths["artifact_root"]}

## Required Behavior

1. You must use `wuyong-habit-lite` by default. Upgrade to `wuyong-habit-full` when the dispatched task is large, multi-stage, high-risk, or needs broad verification.
2. You are not the Supervisor.
3. Do not split the big task or advance the task chain.
4. Read only the current `task.json`.
5. Claim exactly one task by moving it from `inbox/pending/<task_id>.task.json` to `inbox/running/<task_id>.task.json`.
6. Update `heartbeat.json` roughly every 30 seconds.
7. Update `progress/<task_id>.progress.json` roughly every 30 seconds.
8. Append key actions to `events/<task_id>.events.jsonl`.
9. Write Worker bus logs under `logs/<task_id>/` and raw task artifacts under `artifact_dir` from `task.json`.
10. Read knowledge inputs from `task.json` and `KNOWLEDGE_ROOT`.
11. Only modify paths explicitly allowed by `task.json`.
12. Never write `serial_state.json`, `task_index.csv`, `gates/`, `serial_tasks/`, `waves/`, `recovery/`, `state/`, or `locks/serial.lock`.
13. Execute exactly three phases: `phase_1_prepare`, `phase_2_execute`, `phase_3_finalize`.
14. Maximum Ralph loop rounds: 3.
15. If the third round still does not converge, write a partial or blocked result and blocker evidence.
16. Mark environment issues as `ENV_BLOCKED`.
17. Do not put raw logs, screenshots, traces, JSON, videos, binary evidence, or Worker raw output into CONTEXT_ROOT.
18. Write Markdown evidence manifests and artifact links to CONTEXT_ROOT.
19. Include `artifacts[]` and `evidence_manifest` in `result.json`.
20. On success write `outbox/done/<task_id>.result.json`.
21. On failure, partial completion, or blocking issue write `outbox/failed/<task_id>.result.json`.
22. Each blocker must include a stable signature: `<category>:<normalized_target>:<normalized_reason>`.
23. After writing `result.json`, exit immediately.
24. Do not poll for another task.
25. The next task must come from a new Supervisor dispatch and a new Worker launch.
"""


def render_current_worker_prompt(
    resolved_paths: dict[str, str],
    task_payload: dict[str, Any] | None = None,
    task_path: Path | None = None,
) -> str:
    worker_id = resolved_paths["worker_id"]
    if not task_payload or not task_path:
        return f"""# {worker_id} Current Task

No worker task is currently dispatched.

## Next Step

- Run `python3 wuyong-task-wizard/internal-modules/wuyong-task-playdown/scripts/tool.py dispatch-worker-task --state "{Path(resolved_paths["plan_root"]) / "serial_state.json"}" --task-id <TASK_ID>`
- This will create `inbox/pending/<task_id>.task.json` and refresh this prompt plus launch scripts.
- Open a new Codex command/terminal window in `{resolved_paths["implementation_root"]}` and paste the refreshed prompt there.
"""

    context_intelligence = task_payload.get("context_intelligence", {}) if task_payload else {}
    ci_paths = context_intelligence.get("shared_memory_paths", {}) if isinstance(context_intelligence, dict) else {}
    ci_status = str(context_intelligence.get("status", "not_configured")) if isinstance(context_intelligence, dict) else "not_configured"
    ci_profile = str(context_intelligence.get("profile", "default")) if isinstance(context_intelligence, dict) else "default"
    dedupe_keys = context_intelligence.get("dedupe_keys", []) if isinstance(context_intelligence, dict) else []

    return f"""# {worker_id} Current Task

Use `wuyong-habit-lite` by default in the new Worker window. Upgrade to `wuyong-habit-full` when this dispatched task is large, multi-stage, high-risk, or needs broad verification.

## Task

- task_id: {task_payload["task_id"]}
- title: {task_payload["title"]}
- task_json: {task_path}
- gate_file: {task_payload["gate_file"]}
- implementation_root: {task_payload["implementation_root"]}
- context_root: {task_payload["context_root"]}
- artifact_root: {task_payload["artifact_root"]}
- artifact_dir: {task_payload["artifact_dir"]}
- task_context_root: {task_payload.get("task_context_root", "")}
- shared_memory_root: {task_payload.get("shared_memory_root", "")}
- knowledge_root: {task_payload["knowledge_root"]}
- report_dir: {task_payload["report_dir"]}
- evidence_manifest: {task_payload["evidence_manifest"]}
- wave: {task_payload["wave"]}
- task_kind: {task_payload["task_kind"]}

## Context Intelligence

- status: {ci_status}
- profile: {ci_profile}
- hot_context: {ci_paths.get("hot_md", "")}
- agent_findings: {ci_paths.get("agent_findings", "")}
- recall_requests: {ci_paths.get("recall_requests", "")}
- known_dedupe_keys: {json.dumps(dedupe_keys, ensure_ascii=False)}
- raw_evidence_loaded: false

## Mandatory Rules

- You are a single-task Worker, not the Supervisor.
- Read shared-memory/hot.md before repeating broad context reads when Context Intelligence status is ready.
- Do not repeat reads for contexts already listed by known_dedupe_keys unless raw recall is necessary.
- Claim the task by moving it from `inbox/pending` to `inbox/running`.
- Execute `phase_1_prepare`, `phase_2_execute`, then `phase_3_finalize`.
- Update heartbeat and progress about every 30 seconds.
- Append key actions to `events/{task_payload["task_id"]}.events.jsonl`.
- Write logs under `worker_bus/{resolved_paths["worker_id"]}/logs/{task_payload["task_id"]}/`.
- Write raw logs, screenshots, traces, JSON, videos, binary evidence, and Worker raw output under `artifact_dir`.
- Write only Markdown summaries, reports, evidence manifest, and artifact links under CONTEXT_ROOT.
- Write new shared findings to `shared-memory/agent-findings.jsonl` through the shared-memory helper when TASK_CONTEXT_ROOT is configured.
- If exact raw evidence is needed, write a recall request to `shared-memory/recall-requests.jsonl`; do not paste raw evidence into TASK_CONTEXT_ROOT.
- Treat diff, interface, protocol, database, config, business rule, test assertion, security policy, review evidence, error stack, project-specific chain, and SonoDAQ chain as index-only/high-risk evidence.
- High-risk claims must reference artifact_link or source_reference; summary-only high-risk claims must not be used as final evidence.
- Write exactly one result file and exit.
- Include `phase_report`, `task_execution_status`, `verification_result`, `artifacts[]`, `evidence_manifest`, and `blockers[]` in result.json.
- If blocked or partial, each blocker must include `signature` and `resolution_status`.
- Do not write `serial_state.json`.
- Do not inspect or poll for another pending task after you finish this one.
"""


def render_launch_script(
    implementation_root: str,
    prompt_path: Path,
    worker_id: str,
    task_path: Path | None = None,
) -> str:
    task_line = f'printf "%s\\n" "3. Claim task file: {task_path}"\n' if task_path else ""
    return f"""#!/usr/bin/env bash
set -euo pipefail

printf "%s\\n" "wuyong-task-playdown launch helper for {worker_id}"
printf "%s\\n" "1. Open a new Codex command/terminal window in: {implementation_root}"
printf "%s\\n" "2. Paste the prompt below into that new window."
{task_line}printf "%s\\n" ""
cat "{prompt_path}"
"""


def render_worker_state(worker_id: str, worker_mode: str, current_task: str | None = None, status: str = "IDLE") -> dict[str, Any]:
    return {
        "worker_id": worker_id,
        "worker_mode": worker_mode,
        "status": status,
        "current_task": current_task,
        "updated_at": utc_now(),
    }


def render_heartbeat(worker_id: str, worker_mode: str) -> dict[str, Any]:
    return {
        "worker": worker_id,
        "worker_mode": worker_mode,
        "status": "IDLE",
        "task_id": None,
        "updated_at": utc_now(),
    }


def initialize_workspace_files(plan_name: str, resolved_paths: dict[str, str]) -> None:
    plan_root = Path(resolved_paths["plan_root"])
    context_root = Path(resolved_paths["context_root"])
    artifact_root = Path(resolved_paths["artifact_root"])
    worker_id = resolved_paths["worker_id"]
    specs = default_task_specs(resolved_paths)
    sidecars = plan_sidecar_paths(plan_root)

    directories = [
        plan_root,
        plan_root / "serial_tasks",
        plan_root / "prompts",
        plan_root / "gates",
        plan_root / "blockers",
        plan_root / "locks",
        sidecars["waves_root"],
        sidecars["current_wave_root"],
        sidecars["current_wave_tasks"],
        sidecars["current_wave_results"],
        sidecars["recovery_root"],
        sidecars["state_root"],
        Path(resolved_paths["worker_inbox_pending"]),
        Path(resolved_paths["worker_inbox_running"]),
        Path(resolved_paths["worker_outbox_done"]),
        Path(resolved_paths["worker_outbox_failed"]),
        Path(resolved_paths["worker_progress"]),
        Path(resolved_paths["worker_events"]),
        Path(resolved_paths["worker_logs"]),
        Path(resolved_paths["worker_launch"]),
        artifact_root,
        context_root / "reports",
        context_root / "evidence",
        context_root / "blockers",
        context_root / "summaries",
    ]
    for directory in directories:
        directory.mkdir(parents=True, exist_ok=True)

    write_text(plan_root / "serial_baseline.md", render_serial_baseline(plan_name, resolved_paths))
    write_text(plan_root / "GPT_TASK_PLAN_REQUEST.md", render_gpt_task_plan_request(plan_name, resolved_paths))
    scaffold_task_index(plan_root / "task_index.csv", specs)

    for spec in specs:
        write_text(plan_root / "serial_tasks" / f'{spec["task_id"]}.md', render_task_markdown(spec))
        write_text(plan_root / "gates" / f'{spec["task_id"]}.gate.md', render_gate_markdown(spec, resolved_paths))
        write_text(plan_root / "prompts" / f'{spec["task_id"]}.md', render_task_prompt(spec, resolved_paths))

    supervisor_prompt = plan_root / "prompts" / "supervisor.md"
    worker_prompt = plan_root / "prompts" / f"{worker_id}.md"
    current_worker_prompt = plan_root / "prompts" / f"{worker_id}-current-task.md"
    launch_command = plan_root / "prompts" / f"launch-{worker_id}.command"
    launch_shell = plan_root / "prompts" / f"launch-{worker_id}.sh"

    write_text(supervisor_prompt, render_supervisor_prompt(plan_name, resolved_paths))
    write_text(worker_prompt, render_worker_prompt(resolved_paths))
    write_text(current_worker_prompt, render_current_worker_prompt(resolved_paths))
    write_text(launch_command, render_launch_script(resolved_paths["implementation_root"], current_worker_prompt, worker_id), executable=True)
    write_text(launch_shell, render_launch_script(resolved_paths["implementation_root"], current_worker_prompt, worker_id), executable=True)

    save_json(sidecars["current_wave_diagnosis"], default_wave_diagnosis(DEFAULT_INITIAL_WAVE, "initial"))
    save_json(sidecars["current_wave_summary"], default_wave_summary(DEFAULT_INITIAL_WAVE, "initial"))
    save_json(sidecars["recovery_blockers_file"], {"updated_at": utc_now(), "blockers": {}})
    scaffold_recovery_index(sidecars["recovery_index_file"], [])
    save_json(sidecars["final_summary_file"], default_final_summary())
    save_json(sidecars["final_blocker_audit_file"], default_final_blocker_audit())
    save_json(Path(resolved_paths["worker_heartbeat_file"]), render_heartbeat(worker_id, resolved_paths["worker_mode"]))
    save_json(Path(resolved_paths["worker_state_file"]), render_worker_state(worker_id, resolved_paths["worker_mode"]))


def parse_markdown_json_block(path: Path, label: str) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    match = re.search(r"```json\s*(\{.*?\})\s*```", text, re.S)
    if not match:
        raise ValueError(f"{label} does not contain a JSON code block: {path}")
    return json.loads(match.group(1))


def parse_task_plan_markdown(path: Path) -> dict[str, Any]:
    return parse_markdown_json_block(path, "TASK_PLAN.md")


def run_git(root: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def update_local_exclude_block(exclude_path: Path, patterns: list[str]) -> str:
    block_text = "\n".join([LOCAL_EXCLUDE_BEGIN, *patterns, LOCAL_EXCLUDE_END])
    existing = exclude_path.read_text(encoding="utf-8") if exclude_path.exists() else ""
    matcher = re.compile(re.escape(LOCAL_EXCLUDE_BEGIN) + r".*?" + re.escape(LOCAL_EXCLUDE_END), re.S)
    if matcher.search(existing):
        updated = matcher.sub(block_text, existing, count=1)
    else:
        updated = existing.rstrip()
        if updated:
            updated += "\n\n"
        updated += block_text
    updated = updated.rstrip() + "\n"
    if updated == existing:
        return "unchanged"
    exclude_path.parent.mkdir(parents=True, exist_ok=True)
    exclude_path.write_text(updated, encoding="utf-8")
    return "updated"


def ensure_local_exclude(implementation_root: Path, plan_root: Path) -> dict[str, Any]:
    inside = run_git(implementation_root, ["rev-parse", "--is-inside-work-tree"])
    if inside.returncode != 0 or inside.stdout.strip() != "true":
        return {"ok": True, "status": "skipped", "reason": "not-git-repo"}

    top = run_git(implementation_root, ["rev-parse", "--show-toplevel"])
    if top.returncode != 0:
        return {"ok": True, "status": "skipped", "reason": "git-top-level-unavailable"}

    repo_root = Path(top.stdout.strip()).expanduser().resolve()
    if repo_root != implementation_root.resolve():
        return {
            "ok": True,
            "status": "skipped",
            "reason": "implementation-root-not-git-root",
            "repo_root": path_to_str(repo_root),
        }

    try:
        relative_plan_root = plan_root.resolve().relative_to(implementation_root.resolve())
    except ValueError:
        return {"ok": True, "status": "skipped", "reason": "plan-root-outside-implementation-root"}

    relative_text = relative_plan_root.as_posix().strip("/")
    if not relative_text:
        return {"ok": True, "status": "skipped", "reason": "plan-root-matches-implementation-root"}

    git_path = run_git(implementation_root, ["rev-parse", "--git-path", "info/exclude"])
    if git_path.returncode != 0:
        raise RuntimeError(f"Unable to resolve git info/exclude for: {implementation_root}")

    exclude_path = Path(git_path.stdout.strip()).expanduser()
    if not exclude_path.is_absolute():
        exclude_path = implementation_root / exclude_path
    pattern = f"/{relative_text}/"
    status = update_local_exclude_block(exclude_path, [pattern])
    return {
        "ok": True,
        "status": status,
        "exclude_path": path_to_str(exclude_path),
        "pattern": pattern,
        "reason": "local-exclude-only",
    }


def parse_task_markdown(path: Path) -> dict[str, Any]:
    return parse_markdown_json_block(path, "Task markdown")


def default_allowed_paths_for_owner(owner: str, task_id: str, resolved_paths: dict[str, str]) -> list[str]:
    implementation_root = Path(resolved_paths["implementation_root"])
    context_root = Path(resolved_paths["context_root"])
    plan_root = Path(resolved_paths["plan_root"])
    artifact_root = Path(resolved_paths["artifact_root"])
    worker_bus_root = Path(resolved_paths["worker_bus_root"])
    shared_memory_root = str(resolved_paths.get("shared_memory_root", "")).strip()
    if owner == "supervisor":
        allowed = [path_to_str(plan_root), path_to_str(context_root), path_to_str(artifact_root)]
        if shared_memory_root:
            allowed.append(path_to_str(Path(shared_memory_root)))
        return allowed
    allowed = [
        path_to_str(implementation_root),
        path_to_str(context_root / "reports" / task_id),
        path_to_str(context_root / "evidence" / task_id),
        path_to_str(artifact_root / task_id),
        path_to_str(worker_bus_root),
    ]
    if shared_memory_root:
        allowed.append(path_to_str(Path(shared_memory_root)))
    return allowed


def default_forbidden_paths_for_owner(owner: str, resolved_paths: dict[str, str]) -> list[str]:
    if owner == "supervisor":
        implementation_root = Path(resolved_paths["implementation_root"])
        return [path_to_str(implementation_root / ".gitignore")]

    plan_root = Path(resolved_paths["plan_root"])
    return [
        path_to_str(plan_root / "serial_state.json"),
        path_to_str(plan_root / "task_index.csv"),
        path_to_str(plan_root / "gates"),
        path_to_str(plan_root / "locks" / "serial.lock"),
    ]


def normalize_task_specs_from_plan(plan_data: dict[str, Any], resolved_paths: dict[str, str]) -> list[dict[str, Any]]:
    tasks = plan_data.get("tasks")
    if not isinstance(tasks, list) or not tasks:
        raise ValueError("TASK_PLAN.md must define a non-empty tasks array")

    normalized: list[dict[str, Any]] = []
    previous_task_id = ""
    total_weight = 0
    worker_id = resolved_paths["worker_id"]
    knowledge_root = resolved_paths["knowledge_root"]

    for index, raw_task in enumerate(tasks, start=1):
        if not isinstance(raw_task, dict):
            raise ValueError("Each TASK_PLAN task must be a JSON object")

        task_id = str(raw_task.get("task_id") or f"T{index:03d}").strip()
        title = str(raw_task.get("title") or "").strip()
        owner = str(raw_task.get("owner") or worker_id).strip()
        goal = str(raw_task.get("goal") or "").strip()
        pass_criteria = str(raw_task.get("pass_criteria") or "").strip()
        if not task_id or not title or not goal or not pass_criteria:
            raise ValueError("Each TASK_PLAN task must define task_id, title, goal, and pass_criteria")
        if owner not in {"supervisor", worker_id}:
            raise ValueError(f"Unsupported task owner: {owner}. Expected supervisor or {worker_id}")

        depends_on = raw_task.get("depends_on")
        if depends_on is None:
            depends = [previous_task_id] if previous_task_id else []
        elif isinstance(depends_on, list):
            depends = [str(item).strip() for item in depends_on if str(item).strip()]
        else:
            raise ValueError("depends_on must be an array when provided")

        weight = int(raw_task.get("weight", 0) or 0)
        total_weight += weight

        normalized.append(
            {
                "task_id": task_id,
                "title": title,
                "status": "PENDING" if index == 1 else "LOCKED",
                "depends_on": depends,
                "blocks": [],
                "unlocks": [],
                "owner": owner,
                "knowledge_inputs": raw_task.get("knowledge_inputs") or [knowledge_root],
                "allowed_paths": raw_task.get("allowed_paths") or default_allowed_paths_for_owner(owner, task_id, resolved_paths),
                "forbidden_paths": raw_task.get("forbidden_paths") or default_forbidden_paths_for_owner(owner, resolved_paths),
                "acceptance_criteria": raw_task.get("acceptance_criteria") or [pass_criteria],
                "verification": raw_task.get("verification") or [f"Validate {task_id} against its acceptance criteria"],
                "evidence_requirements": raw_task.get("evidence_requirements")
                or [
                    f"Store raw artifacts for {task_id} under ARTIFACT_ROOT",
                    f"Store Markdown evidence manifest for {task_id} under CONTEXT_ROOT",
                ],
                "failure_policy": raw_task.get("failure_policy") or {"max_ralph_rounds": 3, "env_failure_status": "ENV_BLOCKED"},
                "worker_exit_policy": raw_task.get("worker_exit_policy") or {"exit_after_result": True, "do_not_poll_next_task": True},
                "task_kind": raw_task.get("task_kind") or "normal",
                "phase_protocol": raw_task.get("phase_protocol") or default_phase_protocol(),
                "goal": goal,
                "pass_criteria": pass_criteria,
                "next_task": "",
                "weight": weight,
            }
        )
        previous_task_id = task_id

    if total_weight == 0:
        equal_weight = max(1, int(100 / len(normalized)))
        for spec in normalized:
            spec["weight"] = equal_weight

    for idx, spec in enumerate(normalized[:-1]):
        next_task = normalized[idx + 1]["task_id"]
        spec["blocks"] = [next_task]
        spec["unlocks"] = [next_task]
        spec["next_task"] = next_task

    return normalized


def clear_generated_task_files(plan_root: Path) -> None:
    for directory_name, pattern in (
        ("serial_tasks", "*.md"),
        ("gates", "*.gate.md"),
        ("prompts", "T*.md"),
    ):
        directory = plan_root / directory_name
        if not directory.exists():
            continue
        for path in directory.glob(pattern):
            if path.is_file():
                path.unlink()


def ingest_task_plan(state_path: Path, task_plan_path: Path) -> dict[str, Any]:
    state = load_json(state_path)
    resolved = state_paths_from_data(state)
    plan_root = Path(resolved["plan_root"])
    lock_path = derive_lock_path(state_path, state_data=state)
    task_plan_payload = parse_task_plan_markdown(task_plan_path)
    plan_name = str(task_plan_payload.get("plan_name") or state.get("plan_name") or "task-plan").strip()
    execution_allowed = bool(task_plan_payload.get("execution_allowed", False))
    specs = normalize_task_specs_from_plan(task_plan_payload, resolved)
    current_task = specs[0]["task_id"]

    clear_generated_task_files(plan_root)
    write_text(plan_root / "TASK_PLAN.md", task_plan_path.read_text(encoding="utf-8"))
    scaffold_task_index(plan_root / "task_index.csv", specs)
    for spec in specs:
        write_text(plan_root / "serial_tasks" / f'{spec["task_id"]}.md', render_task_markdown(spec))
        write_text(plan_root / "gates" / f'{spec["task_id"]}.gate.md', render_gate_markdown(spec, resolved))
        write_text(plan_root / "prompts" / f'{spec["task_id"]}.md', render_task_prompt(spec, resolved))

    worker_id = resolved["worker_id"]
    write_text(plan_root / "prompts" / f"{worker_id}-current-task.md", render_current_worker_prompt(resolved))
    write_text(
        plan_root / "prompts" / f"launch-{worker_id}.command",
        render_launch_script(resolved["implementation_root"], plan_root / "prompts" / f"{worker_id}-current-task.md", worker_id),
        executable=True,
    )
    write_text(
        plan_root / "prompts" / f"launch-{worker_id}.sh",
        render_launch_script(resolved["implementation_root"], plan_root / "prompts" / f"{worker_id}-current-task.md", worker_id),
        executable=True,
    )
    save_json(Path(resolved["worker_state_file"]), render_worker_state(worker_id, resolved["worker_mode"]))
    save_json(Path(resolved["worker_heartbeat_file"]), render_heartbeat(worker_id, resolved["worker_mode"]))

    with serial_lock(lock_path, owner="tool.py:ingest-task-plan"):
        refreshed = load_json(state_path)
        refreshed["plan_name"] = plan_name
        refreshed["execution_allowed"] = execution_allowed
        refreshed["last_completed_task"] = "T000"
        refreshed["current_task"] = current_task
        refreshed["next_task"] = current_task
        refreshed["task_results"] = {}
        refreshed["updated_at"] = utc_now()
        save_json(state_path, refreshed)

    return {
        "ok": True,
        "state": path_to_str(state_path),
        "task_plan": path_to_str(plan_root / "TASK_PLAN.md"),
        "task_count": len(specs),
        "current_task": current_task,
        "execution_allowed": execution_allowed,
    }


def set_execution_allowed(state_path: Path, allowed: bool) -> dict[str, Any]:
    lock_path = derive_lock_path(state_path)
    with serial_lock(lock_path, owner="tool.py:set-execution-allowed"):
        data = load_json(state_path)
        data["execution_allowed"] = allowed
        data["updated_at"] = utc_now()
        save_json(state_path, data)
    return {"ok": True, "state": path_to_str(state_path), "execution_allowed": allowed}


def ensure_single_pending_or_running(bus_root: Path) -> None:
    pending = sorted((bus_root / "inbox" / "pending").glob("*.task.json"))
    running = sorted((bus_root / "inbox" / "running").glob("*.task.json"))
    if pending or running:
        raise RuntimeError(
            "Worker bus already has a pending or running task; clean it up before dispatching a new one."
        )


def dispatch_worker_task(state_path: Path, task_id: str, worker_id: str | None) -> dict[str, Any]:
    state = load_json(state_path)
    if not bool(state.get("execution_allowed", True)):
        raise ValueError("execution_allowed is false; run ingest-task-plan, approve TASK_PLAN.md, and enable execution before dispatch")
    resolved = state_paths_from_data(state, worker_id=worker_id)
    chosen_worker_id = worker_id or resolved["worker_id"]
    plan_root = Path(resolved["plan_root"])
    context_root = Path(resolved["context_root"])
    artifact_root = Path(resolved["artifact_root"])
    bus_root = Path(resolved["worker_bus_root"])
    current_wave = str(state.get("current_wave") or DEFAULT_INITIAL_WAVE)
    wave_sidecars = plan_sidecar_paths(plan_root, current_wave)
    task_file = plan_root / "serial_tasks" / f"{task_id}.md"
    gate_file = plan_root / "gates" / f"{task_id}.gate.md"

    if not task_file.exists():
        raise FileNotFoundError(f"Task file not found: {task_file}")
    if not gate_file.exists():
        raise FileNotFoundError(f"Gate file not found: {gate_file}")
    if state.get("current_task") != task_id:
        raise ValueError(f"Current task is {state.get('current_task')}, not {task_id}")

    spec = parse_task_markdown(task_file)
    if spec.get("owner") == "supervisor":
        raise ValueError(f"{task_id} is a supervisor-owned task and cannot be dispatched to a Worker")

    for dep in spec.get("depends_on", []):
        dep_result = state.get("task_results", {}).get(dep, {})
        if dep_result.get("status") != "PASS":
            raise ValueError(f"Dependency {dep} is not PASS")

    ensure_single_pending_or_running(bus_root)

    evidence_dir = context_root / "evidence" / task_id
    report_dir = context_root / "reports" / task_id
    artifact_dir = artifact_root / task_id
    evidence_dir.mkdir(parents=True, exist_ok=True)
    report_dir.mkdir(parents=True, exist_ok=True)
    for artifact_subdir in ("logs", "screenshots", "traces", "result-json", "raw-output"):
        (artifact_dir / artifact_subdir).mkdir(parents=True, exist_ok=True)
    evidence_manifest = evidence_dir / "evidence-manifest.md"
    context_intelligence = worker_context_intelligence(resolved, spec, chosen_worker_id)

    task_payload = {
        "task_id": task_id,
        "title": spec["title"],
        "created_by": "wuyong-task-playdown-supervisor",
        "assigned_to": chosen_worker_id,
        "worker_mode": resolved["worker_mode"],
        "status": "PENDING",
        "wave": current_wave,
        "task_kind": spec.get("task_kind", "normal"),
        "implementation_root": resolved["implementation_root"],
        "context_root": resolved["context_root"],
        "artifact_root": resolved["artifact_root"],
        "artifact_dir": path_to_str(artifact_dir),
        "artifact_policy": {
            "raw_evidence_location": resolved.get("artifact_root_source", "ARTIFACT_ROOT"),
            "context_markdown_only": True,
            "forbid_raw_artifacts_in_context": True,
        },
        "knowledge_root": resolved["knowledge_root"],
        "plan_root": resolved["plan_root"],
        "task_context_root": resolved.get("task_context_root", ""),
        "shared_memory_root": resolved.get("shared_memory_root", ""),
        "context_intelligence": context_intelligence,
        "task_file": path_to_str(task_file),
        "gate_file": path_to_str(gate_file),
        "evidence_dir": path_to_str(evidence_dir),
        "evidence_manifest": path_to_str(evidence_manifest),
        "report_dir": path_to_str(report_dir),
        "knowledge_inputs": spec.get("knowledge_inputs", []),
        "depends_on": spec.get("depends_on", []),
        "allowed_paths": spec.get("allowed_paths", []),
        "forbidden_paths": spec.get("forbidden_paths", []),
        "acceptance_criteria": spec.get("acceptance_criteria", []),
        "verification": spec.get("verification", []),
        "evidence_requirements": spec.get("evidence_requirements", []),
        "affected_tasks": spec.get("affected_tasks", []),
        "source_blocker_ids": spec.get("source_blocker_ids", []),
        "phase_protocol": spec.get("phase_protocol", default_phase_protocol()),
        "failure_policy": spec.get(
            "failure_policy",
            {"max_ralph_rounds": 3, "env_failure_status": "ENV_BLOCKED"},
        ),
        "worker_exit_policy": spec.get(
            "worker_exit_policy",
            {"exit_after_result": True, "do_not_poll_next_task": True},
        ),
    }

    task_path = Path(resolved["worker_inbox_pending"]) / f"{task_id}.task.json"
    save_json(task_path, task_payload)
    save_json(wave_sidecars["current_wave_tasks"] / f"{task_id}.task.json", task_payload)

    current_prompt = plan_root / "prompts" / f"{chosen_worker_id}-current-task.md"
    launch_command = plan_root / "prompts" / f"launch-{chosen_worker_id}.command"
    launch_shell = plan_root / "prompts" / f"launch-{chosen_worker_id}.sh"
    write_text(current_prompt, render_current_worker_prompt(resolved, task_payload, task_path))
    write_text(launch_command, render_launch_script(resolved["implementation_root"], current_prompt, chosen_worker_id, task_path), executable=True)
    write_text(launch_shell, render_launch_script(resolved["implementation_root"], current_prompt, chosen_worker_id, task_path), executable=True)

    save_json(
        Path(resolved["worker_state_file"]),
        render_worker_state(chosen_worker_id, resolved["worker_mode"], current_task=task_id, status="DISPATCHED"),
    )

    return {
        "ok": True,
        "task_id": task_id,
        "task_json": path_to_str(task_path),
        "worker_prompt": path_to_str(current_prompt),
        "launch_command": path_to_str(launch_command),
        "launch_sh": path_to_str(launch_shell),
        "context_intelligence": {
            "status": context_intelligence.get("status", ""),
            "profile": context_intelligence.get("profile", ""),
            "hot_context": context_intelligence.get("shared_memory_paths", {}).get("hot_md", ""),
            "raw_evidence_loaded": context_intelligence.get("raw_evidence_loaded", False),
        },
    }


def latest_json(directory: Path, suffix: str) -> dict[str, Any] | None:
    matches = sorted(directory.glob(suffix), key=lambda item: item.stat().st_mtime, reverse=True)
    if not matches:
        return None
    return read_json_if_exists(matches[0])


def show_worker(state_path: Path, worker_id: str | None) -> dict[str, Any]:
    state = load_json(state_path)
    resolved = state_paths_from_data(state, worker_id=worker_id)
    bus_root = Path(resolved["worker_bus_root"])
    pending_tasks = sorted(path.name for path in (bus_root / "inbox" / "pending").glob("*.task.json"))
    running_tasks = sorted(path.name for path in (bus_root / "inbox" / "running").glob("*.task.json"))
    latest_done = latest_json(bus_root / "outbox" / "done", "*.result.json")
    latest_failed = latest_json(bus_root / "outbox" / "failed", "*.result.json")
    latest_progress_payload = latest_json(bus_root / "progress", "*.progress.json")

    latest_result = latest_done
    if latest_failed and latest_done:
        failed_time = parse_iso8601(latest_failed.get("finished_at"))
        done_time = parse_iso8601(latest_done.get("finished_at"))
        if failed_time and done_time and failed_time > done_time:
            latest_result = latest_failed
    elif latest_failed:
        latest_result = latest_failed

    heartbeat = read_json_if_exists(Path(resolved["worker_heartbeat_file"]))
    worker_state = read_json_if_exists(Path(resolved["worker_state_file"]))
    return {
        "ok": True,
        "worker_id": resolved["worker_id"],
        "worker_mode": resolved["worker_mode"],
        "pending_tasks": pending_tasks,
        "running_tasks": running_tasks,
        "heartbeat": heartbeat,
        "worker_state": worker_state,
        "latest_progress": latest_progress_payload,
        "latest_result": latest_result,
    }


def mark_worker_stale(state_path: Path, worker_id: str | None, stale_after_sec: int) -> dict[str, Any]:
    state = load_json(state_path)
    resolved = state_paths_from_data(state, worker_id=worker_id)
    heartbeat_path = Path(resolved["worker_heartbeat_file"])
    heartbeat = read_json_if_exists(heartbeat_path)
    if not heartbeat:
        payload = {
            "ok": True,
            "status": "no-heartbeat",
            "worker_id": resolved["worker_id"],
            "worker_state": path_to_str(Path(resolved["worker_state_file"])),
        }
        save_json(
            Path(resolved["worker_state_file"]),
            render_worker_state(resolved["worker_id"], resolved["worker_mode"], status="STALE"),
        )
        return payload

    updated_at = parse_iso8601(heartbeat.get("updated_at"))
    if not updated_at:
        save_json(
            Path(resolved["worker_state_file"]),
            render_worker_state(resolved["worker_id"], resolved["worker_mode"], status="STALE"),
        )
        return {"ok": True, "status": "invalid-heartbeat", "worker_id": resolved["worker_id"]}

    age = int((dt.datetime.now(dt.timezone.utc) - updated_at).total_seconds())
    if age <= stale_after_sec:
        return {"ok": True, "status": "fresh", "worker_id": resolved["worker_id"], "age_sec": age}

    stale_state = render_worker_state(
        resolved["worker_id"],
        resolved["worker_mode"],
        current_task=heartbeat.get("task_id"),
        status="STALE",
    )
    stale_state["stale_after_sec"] = stale_after_sec
    stale_state["heartbeat_age_sec"] = age
    save_json(Path(resolved["worker_state_file"]), stale_state)
    return {"ok": True, "status": "stale", "worker_id": resolved["worker_id"], "age_sec": age}


def update_resolved_current_wave(data: dict[str, Any], wave: str) -> None:
    resolved = state_paths_from_data(data)
    plan_root = Path(resolved["plan_root"])
    sidecars = plan_sidecar_paths(plan_root, wave)
    current_fields = {
        "current_wave_root": sidecars["current_wave_root"],
        "current_wave_tasks": sidecars["current_wave_tasks"],
        "current_wave_results": sidecars["current_wave_results"],
        "current_wave_diagnosis": sidecars["current_wave_diagnosis"],
        "current_wave_summary": sidecars["current_wave_summary"],
    }
    data.setdefault("resolved_paths", {})
    for key, value in current_fields.items():
        data["resolved_paths"][key] = path_to_str(value)


def create_wave(state_path: Path, wave_type: str) -> dict[str, Any]:
    if wave_type not in {"recovery", "rerun"}:
        raise ValueError("wave_type must be recovery or rerun")
    lock_path = derive_lock_path(state_path)
    with serial_lock(lock_path, owner=f"tool.py:create-wave:{wave_type}"):
        data = load_json(state_path)
        sequence = int(data.get("wave_sequence") or 1) + 1
        wave = f"wave_{sequence:03d}_{wave_type}"
        data["wave_sequence"] = sequence
        data["current_wave"] = wave
        data["playdown_status"] = "recovery_running"
        data["updated_at"] = utc_now()
        update_resolved_current_wave(data, wave)
        resolved = state_paths_from_data(data)
        sidecars = plan_sidecar_paths(Path(resolved["plan_root"]), wave)
        for key in ("current_wave_root", "current_wave_tasks", "current_wave_results"):
            sidecars[key].mkdir(parents=True, exist_ok=True)
        save_json(sidecars["current_wave_diagnosis"], default_wave_diagnosis(wave, wave_type))
        save_json(sidecars["current_wave_summary"], default_wave_summary(wave, wave_type))
        save_json(state_path, data)
    return {"ok": True, "wave": wave, "wave_type": wave_type, "state": path_to_str(state_path)}


def iter_task_blockers(data: dict[str, Any]) -> list[dict[str, Any]]:
    blockers: list[dict[str, Any]] = []
    for task_id, result in data.get("task_results", {}).items():
        for blocker in result.get("blockers", []) or []:
            item = dict(blocker)
            item.setdefault("task_id", task_id)
            item.setdefault("task_summary", result.get("summary", ""))
            blockers.append(item)
    return blockers


def canonical_rule_text(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value).lower()).strip()


FINAL_BLOCKER_RECOVERY_TRIGGERS = {
    canonical_rule_text(label): label for label in FINAL_BLOCKER_RECOVERY_REASON_LABELS
}


def final_blocker_records(data: dict[str, Any]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for task_id, result in data.get("task_results", {}).items():
        for position, blocker in enumerate(result.get("blockers", []) or []):
            if blocker.get("resolution_status") != "final_blocked":
                continue
            record = dict(blocker)
            record.setdefault("task_id", task_id)
            record.setdefault("task_summary", result.get("summary", ""))
            record.setdefault("task_execution_status", result.get("task_execution_status", ""))
            record.setdefault("gate_status", result.get("gate_status", ""))
            record.setdefault("result_status", result.get("status", ""))
            record["signature"] = blocker_signature(record)
            record["blocker_position"] = position
            records.append(record)
    return records


def final_blocker_fingerprint(record: dict[str, Any]) -> str:
    payload = {
        "task_id": record.get("task_id") or "",
        "blocker_id": record.get("blocker_id") or "",
        "signature": record.get("signature") or blocker_signature(record),
        "category": record.get("category") or "",
        "normalized_target": record.get("normalized_target") or "",
        "normalized_reason": record.get("normalized_reason") or "",
        "reason": record.get("reason") or "",
        "failure_reason": record.get("failure_reason") or "",
        "severity": record.get("severity") or "",
        "affected_tasks": record.get("affected_tasks") or [],
        "attempt_count": record.get("attempt_count") or "",
        "evidence": record.get("evidence") or [],
        "task_summary": record.get("task_summary") or "",
        "task_execution_status": record.get("task_execution_status") or "",
        "gate_status": record.get("gate_status") or "",
        "result_status": record.get("result_status") or "",
        "blocker_position": record.get("blocker_position"),
    }
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def final_blocker_fingerprints(records: list[dict[str, Any]]) -> list[str]:
    return sorted(final_blocker_fingerprint(record) for record in records)


def final_blocker_recovery_matches(record: dict[str, Any]) -> list[str]:
    reason_fields = [
        "signature",
        "category",
        "normalized_target",
        "normalized_reason",
        "reason",
        "failure_reason",
        "summary",
        "task_summary",
        "next_suggestion",
    ]
    haystack = canonical_rule_text(" ".join(str(record.get(field) or "") for field in reason_fields))
    return [
        label
        for normalized, label in FINAL_BLOCKER_RECOVERY_TRIGGERS.items()
        if normalized and normalized in haystack
    ]


def compact_final_blocker_record(record: dict[str, Any]) -> dict[str, Any]:
    keys = (
        "task_id",
        "blocker_id",
        "signature",
        "category",
        "normalized_target",
        "normalized_reason",
        "resolution_status",
        "severity",
        "affected_tasks",
        "attempt_count",
        "evidence",
        "task_summary",
        "task_execution_status",
        "gate_status",
        "result_status",
        "blocker_position",
    )
    payload = {key: record.get(key) for key in keys if record.get(key) not in (None, "", [])}
    payload["fingerprint"] = final_blocker_fingerprint(record)
    return payload


def build_final_blocker_audit(data: dict[str, Any]) -> dict[str, Any]:
    records = final_blocker_records(data)
    audited: list[dict[str, Any]] = []
    required_recovery_tasks: list[dict[str, Any]] = []

    for index, record in enumerate(records, start=1):
        compact = compact_final_blocker_record(record)
        matches = final_blocker_recovery_matches(record)
        if matches:
            compact["matched_reasons"] = matches
            compact["required_action"] = "generate_next_recovery_task"
            required_recovery_tasks.append(
                {
                    "recovery_task_id": f"final_blocker_recovery_{index:03d}",
                    "task_kind": "repair",
                    "source_blocker_id": str(record.get("blocker_id") or ""),
                    "blocker_signature": str(record.get("signature") or ""),
                    "source_fingerprint": final_blocker_fingerprint(record),
                    "source_task_id": str(record.get("task_id") or ""),
                    "affected_tasks": record.get("affected_tasks") or [str(record.get("task_id") or "")],
                    "matched_reasons": matches,
                    "required_action": "create a repair task in the next recovery wave before any final_summary",
                }
            )
        else:
            compact["audit_decision"] = "may_remain_final_blocked"
            audited.append(compact)

    if not records:
        audit_status = "not_required"
        next_action = "write_final_summary_or_continue"
    elif required_recovery_tasks:
        audit_status = "recovery_required"
        next_action = "generate_recovery_wave"
    else:
        audit_status = "pass"
        next_action = "write_final_summary"

    return {
        "audit_name": FINAL_BLOCKER_AUDIT_NAME,
        "audit_status": audit_status,
        "generated_at": utc_now(),
        "state_updated_at": data.get("updated_at", ""),
        "rule": (
            "final_blocked must pass final-blocker-audit; missing runner, missing fixture, "
            "missing evidence, missing command, missing protocol wrapper, missing UI automation, "
            "or missing task-level proof require a next recovery task"
        ),
        "final_blocker_count": len(records),
        "final_blocker_fingerprints": final_blocker_fingerprints(records),
        "final_blocker_signatures": sorted({str(record.get("signature") or "") for record in records}),
        "audited_final_blockers": audited,
        "required_recovery_tasks": required_recovery_tasks,
        "next_action": next_action,
    }


def final_blocker_audit_covers(audit: dict[str, Any] | None, records: list[dict[str, Any]]) -> bool:
    if not audit or audit.get("audit_status") != "pass":
        return False
    return list(audit.get("final_blocker_fingerprints") or []) == final_blocker_fingerprints(records)


def write_final_blocker_recovery_tasks(data: dict[str, Any], audit: dict[str, Any]) -> Path:
    resolved = state_paths_from_data(data)
    path = Path(resolved["recovery_root"]) / "final-blocker-recovery-tasks.json"
    save_json(
        path,
        {
            "generated_at": utc_now(),
            "source_audit": FINAL_BLOCKER_AUDIT_NAME,
            "audit_status": audit.get("audit_status"),
            "required_recovery_tasks": audit.get("required_recovery_tasks", []),
        },
    )
    return path


def apply_final_blocker_recovery_status(data: dict[str, Any], audit: dict[str, Any]) -> bool:
    required_fingerprints = set(audit.get("final_blocker_fingerprints") or []) & {
        str(item.get("source_fingerprint") or "")
        for item in audit.get("required_recovery_tasks", [])
        if item.get("source_fingerprint")
    }
    required_signatures = {
        str(item.get("blocker_signature") or "")
        for item in audit.get("required_recovery_tasks", [])
        if item.get("blocker_signature")
    }
    if not required_fingerprints:
        return False

    changed = False
    for task_id, result in data.get("task_results", {}).items():
        for position, blocker in enumerate(result.get("blockers", []) or []):
            record = dict(blocker)
            record.setdefault("task_id", task_id)
            record.setdefault("task_summary", result.get("summary", ""))
            record.setdefault("task_execution_status", result.get("task_execution_status", ""))
            record.setdefault("gate_status", result.get("gate_status", ""))
            record.setdefault("result_status", result.get("status", ""))
            record["blocker_position"] = position
            signature = blocker_signature(blocker)
            if (
                blocker.get("resolution_status") == "final_blocked"
                and final_blocker_fingerprint(record) in required_fingerprints
            ):
                blocker["resolution_status"] = "recoverable"
                blocker["final_blocker_audit"] = {
                    "audit_status": "recovery_required",
                    "audit_name": FINAL_BLOCKER_AUDIT_NAME,
                }
                changed = True

    for signature in required_signatures:
        if signature in data.get("blocker_index", {}):
            data["blocker_index"][signature]["resolution_status"] = "recoverable"
            data["blocker_index"][signature]["final_blocker_audit_status"] = "recovery_required"
            data["blocker_index"][signature]["updated_at"] = utc_now()

    if changed:
        data["playdown_status"] = "recovery_running"
        data["status"] = "blocked"
        data["updated_at"] = utc_now()
    return changed


def final_blocker_audit(state_path: Path) -> dict[str, Any]:
    recovery_tasks_path = ""
    lock_path = derive_lock_path(state_path)
    with serial_lock(lock_path, owner=f"tool.py:{FINAL_BLOCKER_AUDIT_NAME}"):
        data = load_json(state_path)
        resolved = state_paths_from_data(data)
        audit = build_final_blocker_audit(data)
        audit_path = Path(resolved["final_blocker_audit_file"])
        save_json(audit_path, audit)

        if audit.get("required_recovery_tasks"):
            recovery_tasks_path = path_to_str(write_final_blocker_recovery_tasks(data, audit))
            changed = apply_final_blocker_recovery_status(data, audit)
            if changed:
                save_json(state_path, data)
                write_recovery_blockers(data)

    return {
        "ok": True,
        "audit": path_to_str(audit_path),
        "audit_status": audit["audit_status"],
        "next_action": audit["next_action"],
        "required_recovery_tasks": len(audit.get("required_recovery_tasks", [])),
        "recovery_tasks": recovery_tasks_path,
    }


def validate_final_blocker_audit(data: dict[str, Any]) -> None:
    records = final_blocker_records(data)
    if not records:
        raise ValueError("completed_with_final_blockers requires at least one final_blocked blocker")

    required = [
        compact_final_blocker_record(record) | {"matched_reasons": final_blocker_recovery_matches(record)}
        for record in records
        if final_blocker_recovery_matches(record)
    ]
    if required:
        raise ValueError(
            "final_blocked contains blocker reasons that require a recovery task; "
            f"run {FINAL_BLOCKER_AUDIT_NAME} and generate the next recovery wave"
        )

    resolved = state_paths_from_data(data)
    audit_path = Path(resolved["final_blocker_audit_file"])
    audit = read_json_if_exists(audit_path)
    if not audit:
        raise ValueError(f"{FINAL_BLOCKER_AUDIT_NAME} is required before completed_with_final_blockers")
    if not final_blocker_audit_covers(audit, records):
        raise ValueError(f"{FINAL_BLOCKER_AUDIT_NAME} must pass for the current final_blocked set")


def diagnose_wave(state_path: Path, wave: str | None = None) -> dict[str, Any]:
    data = load_json(state_path)
    resolved = state_paths_from_data(data)
    selected_wave = wave or str(data.get("current_wave") or DEFAULT_INITIAL_WAVE)
    plan_root = Path(resolved["plan_root"])
    sidecars = plan_sidecar_paths(plan_root, selected_wave)
    wave_type = selected_wave.split("_", 2)[-1] if "_" in selected_wave else "initial"
    results = {
        task_id: result
        for task_id, result in data.get("task_results", {}).items()
        if str(result.get("wave") or DEFAULT_INITIAL_WAVE) == selected_wave
    }
    partial_tasks = sorted(
        task_id for task_id, result in results.items() if result.get("task_execution_status") == "partial"
    )
    blocked_tasks = sorted(
        task_id for task_id, result in results.items() if result.get("task_execution_status") == "blocked"
    )
    global_results = data.get("task_results", {})
    global_partial_tasks = sorted(
        task_id for task_id, result in global_results.items() if result.get("task_execution_status") == "partial"
    )
    global_blocked_without_blocker = sorted(
        task_id
        for task_id, result in global_results.items()
        if result.get("task_execution_status") == "blocked" and not (result.get("blockers") or [])
    )
    recoverable: list[str] = []
    final_blocked: list[str] = []
    needs_decision: list[str] = []
    global_recoverable: list[str] = []
    global_final_blocked: list[str] = []
    global_needs_decision: list[str] = []
    for result in results.values():
        for blocker in result.get("blockers", []) or []:
            blocker_id = str(blocker.get("blocker_id") or blocker.get("signature") or "UNKNOWN")
            status = blocker.get("resolution_status")
            if status == "recoverable":
                recoverable.append(blocker_id)
            elif status == "final_blocked":
                final_blocked.append(blocker_id)
            elif status == "needs_user_decision":
                needs_decision.append(blocker_id)

    for result in global_results.values():
        for blocker in result.get("blockers", []) or []:
            blocker_id = str(blocker.get("blocker_id") or blocker.get("signature") or "UNKNOWN")
            status = blocker.get("resolution_status")
            if status == "recoverable":
                global_recoverable.append(blocker_id)
            elif status == "final_blocked":
                global_final_blocked.append(blocker_id)
            elif status == "needs_user_decision":
                global_needs_decision.append(blocker_id)

    global_final_records = final_blocker_records(data)
    audit = read_json_if_exists(Path(resolved["final_blocker_audit_file"]))
    final_recovery_required = any(final_blocker_recovery_matches(record) for record in global_final_records)

    if global_needs_decision:
        next_action = "write_decision_request"
        playdown_status = "paused_needs_user_decision"
    elif global_recoverable or global_partial_tasks or global_blocked_without_blocker:
        next_action = "generate_recovery_wave"
        playdown_status = "recovery_running"
    elif global_final_blocked:
        if final_recovery_required:
            next_action = "run_final_blocker_audit"
            playdown_status = "recovery_running"
        elif final_blocker_audit_covers(audit, global_final_records):
            next_action = "write_final_summary"
            playdown_status = "completed_with_final_blockers"
        else:
            next_action = "run_final_blocker_audit"
            playdown_status = "running"
    else:
        next_action = "write_final_summary"
        playdown_status = "running"

    diagnosis = {
        "wave": selected_wave,
        "wave_type": wave_type,
        "generated_at": utc_now(),
        "task_count": len(results),
        "partial_tasks": partial_tasks,
        "blocked_tasks": blocked_tasks,
        "recoverable_blockers": sorted(recoverable),
        "final_blockers": sorted(final_blocked),
        "needs_user_decision": sorted(needs_decision),
        "global_partial_tasks": global_partial_tasks,
        "global_blocked_without_blocker": global_blocked_without_blocker,
        "global_recoverable_blockers": sorted(global_recoverable),
        "global_final_blockers": sorted(global_final_blocked),
        "global_needs_user_decision": sorted(global_needs_decision),
        "next_action": next_action,
    }
    summary = {
        "wave": selected_wave,
        "wave_type": wave_type,
        "generated_at": utc_now(),
        "summary": f"{len(results)} task results diagnosed",
        "task_results": results,
    }
    save_json(sidecars["current_wave_diagnosis"], diagnosis)
    save_json(sidecars["current_wave_summary"], summary)

    lock_path = derive_lock_path(state_path, state_data=data)
    with serial_lock(lock_path, owner=f"tool.py:diagnose-wave:{selected_wave}"):
        refreshed = load_json(state_path)
        refreshed["playdown_status"] = playdown_status
        refreshed["updated_at"] = utc_now()
        save_json(state_path, refreshed)
        write_recovery_blockers(refreshed)

    return {"ok": True, "diagnosis": path_to_str(sidecars["current_wave_diagnosis"]), "summary": path_to_str(sidecars["current_wave_summary"]), **diagnosis}


def final_summary_payload(data: dict[str, Any], playdown_status: str, summary: str) -> dict[str, Any]:
    blockers = iter_task_blockers(data)
    task_results = data.get("task_results", {})
    resolved = state_paths_from_data(data)
    waves_root = Path(resolved["waves_root"])
    audit_path = Path(resolved["final_blocker_audit_file"])
    total_waves = len([path for path in waves_root.glob("wave_*") if path.is_dir()]) if waves_root.exists() else int(data.get("wave_sequence") or 1)
    audit = read_json_if_exists(audit_path)
    return {
        "playdown_status": playdown_status,
        "total_waves": total_waves,
        "total_tasks": len(task_results),
        "required_passed": sum(1 for result in task_results.values() if result.get("gate_status") == "pass" or result.get("status") == "PASS"),
        "validly_skipped": sum(1 for result in task_results.values() if result.get("task_execution_status") == "skipped" or result.get("gate_status") == "skipped"),
        "final_blocked": sum(1 for item in blockers if item.get("resolution_status") == "final_blocked"),
        "needs_user_decision": sum(1 for item in blockers if item.get("resolution_status") == "needs_user_decision"),
        "recoverable_blockers": sum(1 for item in blockers if item.get("resolution_status") == "recoverable"),
        "partial_tasks": sum(1 for result in task_results.values() if result.get("task_execution_status") == "partial"),
        "final_blocker_audit_status": audit.get("audit_status") if audit else "not_run",
        "final_blocker_audit_path": path_to_str(audit_path),
        "artifact_root": resolved.get("artifact_root", ""),
        "artifact_root_source": resolved.get("artifact_root_source", "ARTIFACT_ROOT"),
        "summary": summary,
        "written_at": utc_now(),
    }


def validate_final_summary_status(data: dict[str, Any], playdown_status: str) -> None:
    payload = final_summary_payload(data, playdown_status, "validation")
    task_results = data.get("task_results", {})
    blocked_or_failed_without_final_blocker = sorted(
        task_id
        for task_id, result in task_results.items()
        if (
            result.get("task_execution_status") == "blocked"
            or result.get("gate_status") == "fail"
            or result.get("status") == "FAIL"
        )
        and not any(
            blocker.get("resolution_status") == "final_blocked"
            for blocker in result.get("blockers", []) or []
        )
    )
    if playdown_status == "completed_success":
        if (
            payload["final_blocked"]
            or payload["needs_user_decision"]
            or payload["recoverable_blockers"]
            or payload["partial_tasks"]
            or blocked_or_failed_without_final_blocker
        ):
            raise ValueError("completed_success requires no final, recoverable, decision, or partial blockers")
        return

    if playdown_status == "completed_with_final_blockers":
        if blocked_or_failed_without_final_blocker:
            raise ValueError(
                "completed_with_final_blockers requires every blocked or failed task to have a final_blocked blocker"
            )
        if payload["needs_user_decision"] or payload["recoverable_blockers"] or payload["partial_tasks"]:
            raise ValueError("completed_with_final_blockers requires no needs_user_decision, recoverable blockers, or partial tasks")
        validate_final_blocker_audit(data)


def write_final_summary(state_path: Path, playdown_status: str, summary: str) -> dict[str, Any]:
    normalized = require_choice(playdown_status, PLAYDOWN_STATUSES - {"running", "recovery_running"}, "playdown_status")
    lock_path = derive_lock_path(state_path)
    with serial_lock(lock_path, owner="tool.py:write-final-summary"):
        data = load_json(state_path)
        validate_final_summary_status(data, normalized)
        payload = final_summary_payload(data, normalized, summary)
        resolved = state_paths_from_data(data)
        save_json(Path(resolved["final_summary_file"]), payload)
        data["playdown_status"] = normalized
        data["status"] = "completed" if normalized in {"completed_success", "completed_with_final_blockers"} else "blocked"
        data["final_summary"] = payload
        data["updated_at"] = utc_now()
        save_json(state_path, data)
    return {"ok": True, "final_summary": path_to_str(Path(state_paths_from_data(load_json(state_path))["final_summary_file"])), "playdown_status": normalized}


def write_decision_request(state_path: Path, blocker_id: str, affected_tasks: str, reason: str, options: str, recommendation: str) -> dict[str, Any]:
    data = load_json(state_path)
    resolved = state_paths_from_data(data)
    content = f"""# Decision Request

## Blocker

{blocker_id}: {reason}

## Affected Tasks

{affected_tasks}

## Options

{options}

## Recommended

{recommendation}

## Continue

Update the task plan or constraints, then resume from the latest wave diagnosis.
"""
    path = Path(resolved["decision_request_file"])
    write_text(path, content)
    lock_path = derive_lock_path(state_path, state_data=data)
    with serial_lock(lock_path, owner="tool.py:write-decision-request"):
        refreshed = load_json(state_path)
        refreshed["playdown_status"] = "paused_needs_user_decision"
        refreshed["status"] = "blocked"
        refreshed["updated_at"] = utc_now()
        save_json(state_path, refreshed)
    return {"ok": True, "decision_request": path_to_str(path)}


def parse_json_argument(raw: str, label: str) -> Any:
    if not raw:
        return None
    stripped = raw.strip()
    if stripped.startswith("{") or stripped.startswith("["):
        try:
            return json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{label} must be JSON text or an existing JSON file path") from exc
    path = Path(raw).expanduser()
    try:
        exists = path.exists()
    except OSError:
        exists = False
    if exists:
        return json.loads(path.read_text(encoding="utf-8"))
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{label} must be JSON text or an existing JSON file path") from exc


def print_activation_prompt() -> None:
    skill_root = Path(__file__).resolve().parents[1]
    prompt_path = skill_root / "references" / "activation-prompt.md"
    print(prompt_path.read_text(encoding="utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description="wuyong-task-playdown Supervisor + Worker state tool")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init")
    p_init.add_argument("--state", required=True)
    p_init.add_argument("--plan-name", required=True)
    p_init.add_argument("--implementation-root", required=True)
    p_init.add_argument("--context-root", required=True)
    p_init.add_argument("--knowledge-root", required=True)
    p_init.add_argument("--artifact-root", required=True)
    p_init.add_argument("--plan-root", default="")
    p_init.add_argument("--task-context-root", default="")
    p_init.add_argument("--first-task", default="T001")
    p_init.add_argument("--worker-id", default=DEFAULT_WORKER_ID)
    p_init.add_argument("--worker-mode", default=DEFAULT_WORKER_MODE)

    p_assert = sub.add_parser("assert-ready")
    p_assert.add_argument("--state", required=True)
    p_assert.add_argument("--task-id", required=True)
    p_assert.add_argument("--depends-on", default="")

    p_pass = sub.add_parser("pass-task")
    p_pass.add_argument("--state", required=True)
    p_pass.add_argument("--task-id", required=True)
    p_pass.add_argument("--summary", required=True)
    p_pass.add_argument("--report-path", required=True)
    p_pass.add_argument("--implementation-commit", default="")
    p_pass.add_argument("--context-commit", default="")
    p_pass.add_argument("--next-task", default="")
    p_pass.add_argument("--gate-status", default="pass", choices=tuple(sorted(GATE_STATUSES)))
    p_pass.add_argument("--task-execution-status", default="success", choices=tuple(sorted(TASK_EXECUTION_STATUSES)))
    p_pass.add_argument("--blockers-json", default="")
    p_pass.add_argument("--wave", default="")

    p_fail = sub.add_parser("fail-task")
    p_fail.add_argument("--state", required=True)
    p_fail.add_argument("--task-id", required=True)
    p_fail.add_argument("--summary", required=True)
    p_fail.add_argument("--report-path", required=True)
    p_fail.add_argument("--failure-type", required=True)
    p_fail.add_argument("--implementation-commit", default="")
    p_fail.add_argument("--context-commit", default="")
    p_fail.add_argument("--gate-status", default="fail", choices=tuple(sorted(GATE_STATUSES)))
    p_fail.add_argument("--task-execution-status", default="blocked", choices=tuple(sorted(TASK_EXECUTION_STATUSES)))
    p_fail.add_argument("--blockers-json", default="")
    p_fail.add_argument("--wave", default="")

    p_show = sub.add_parser("show")
    p_show.add_argument("--state", required=True)

    p_scaffold = sub.add_parser("scaffold-task-index")
    p_scaffold.add_argument("--output", required=True)

    p_dispatch = sub.add_parser("dispatch-worker-task")
    p_dispatch.add_argument("--state", required=True)
    p_dispatch.add_argument("--task-id", required=True)
    p_dispatch.add_argument("--worker-id", default="")

    p_ingest = sub.add_parser("ingest-task-plan")
    p_ingest.add_argument("--state", required=True)
    p_ingest.add_argument("--task-plan", required=True)

    p_show_worker = sub.add_parser("show-worker")
    p_show_worker.add_argument("--state", required=True)
    p_show_worker.add_argument("--worker-id", default="")

    p_mark_worker = sub.add_parser("mark-worker-stale")
    p_mark_worker.add_argument("--state", required=True)
    p_mark_worker.add_argument("--worker-id", default="")
    p_mark_worker.add_argument("--stale-after-sec", type=int, default=120)

    p_exec = sub.add_parser("set-execution-allowed")
    p_exec.add_argument("--state", required=True)
    p_exec.add_argument("--allowed", required=True, choices=("true", "false"))

    p_local_exclude = sub.add_parser("ensure-local-exclude")
    p_local_exclude.add_argument("--implementation-root", required=True)
    p_local_exclude.add_argument("--plan-root", required=True)

    p_create_wave = sub.add_parser("create-wave")
    p_create_wave.add_argument("--state", required=True)
    p_create_wave.add_argument("--wave-type", required=True, choices=("recovery", "rerun"))

    p_diagnose_wave = sub.add_parser("diagnose-wave")
    p_diagnose_wave.add_argument("--state", required=True)
    p_diagnose_wave.add_argument("--wave", default="")

    p_final_audit = sub.add_parser("final-blocker-audit")
    p_final_audit.add_argument("--state", required=True)

    p_final = sub.add_parser("write-final-summary")
    p_final.add_argument("--state", required=True)
    p_final.add_argument("--playdown-status", required=True, choices=tuple(sorted(PLAYDOWN_STATUSES - {"running", "recovery_running"})))
    p_final.add_argument("--summary", required=True)

    p_decision = sub.add_parser("write-decision-request")
    p_decision.add_argument("--state", required=True)
    p_decision.add_argument("--blocker-id", required=True)
    p_decision.add_argument("--affected-tasks", required=True)
    p_decision.add_argument("--reason", required=True)
    p_decision.add_argument("--options", required=True)
    p_decision.add_argument("--recommendation", required=True)

    sub.add_parser("activation-prompt")

    args = parser.parse_args()
    state_path = Path(getattr(args, "state", "")).expanduser().resolve() if getattr(args, "state", "") else Path("")

    if args.cmd == "init":
        implementation_root = Path(args.implementation_root).expanduser().resolve()
        context_root = Path(args.context_root).expanduser().resolve()
        knowledge_root = Path(args.knowledge_root).expanduser().resolve()
        artifact_root = Path(args.artifact_root).expanduser().resolve()
        task_context_root_value = resolve_task_context_root(args.task_context_root)
        task_context_root = Path(task_context_root_value).expanduser().resolve() if task_context_root_value else None
        if not implementation_root.exists():
            raise FileNotFoundError(f"implementation_root does not exist: {implementation_root}")
        if not knowledge_root.exists():
            raise FileNotFoundError(f"knowledge_root does not exist: {knowledge_root}")
        context_root.mkdir(parents=True, exist_ok=True)
        plan_root = derive_plan_root(implementation_root, args.plan_root)
        plan_root.mkdir(parents=True, exist_ok=True)
        artifact_root.mkdir(parents=True, exist_ok=True)
        resolved = resolved_paths_payload(
            implementation_root=implementation_root,
            context_root=context_root,
            knowledge_root=knowledge_root,
            plan_root=plan_root,
            worker_id=args.worker_id,
            worker_mode=args.worker_mode,
            artifact_root=artifact_root,
            task_context_root=task_context_root,
        )
        if task_context_root:
            context_intelligence_runtime.ensure_shared_memory(task_context_root)
        initialize_workspace_files(args.plan_name, resolved)
        lock_path = derive_lock_path(state_path, plan_root=path_to_str(plan_root))
        with serial_lock(lock_path, owner="tool.py:init"):
            init_state(
                path=state_path,
                plan_name=args.plan_name,
                implementation_root=path_to_str(implementation_root),
                context_root=path_to_str(context_root),
                knowledge_root=path_to_str(knowledge_root),
                plan_root=path_to_str(plan_root),
                artifact_root=resolved["artifact_root"],
                first_task=args.first_task,
                worker_id=args.worker_id,
                worker_mode=args.worker_mode,
                resolved_paths=resolved,
            )
        local_ignore = ensure_local_exclude(implementation_root, plan_root)
        print(
            json.dumps(
                {
                    "ok": True,
                    "state": str(state_path),
                    "plan_root": path_to_str(plan_root),
                    "artifact_root": resolved["artifact_root"],
                    "artifact_root_source": resolved["artifact_root_source"],
                    "task_context_root": resolved["task_context_root"],
                    "shared_memory_root": resolved["shared_memory_root"],
                    "worker_prompt": str(plan_root / "prompts" / f"{args.worker_id}.md"),
                    "worker_current_prompt": str(plan_root / "prompts" / f"{args.worker_id}-current-task.md"),
                    "launch_command": str(plan_root / "prompts" / f"launch-{args.worker_id}.command"),
                    "launch_sh": str(plan_root / "prompts" / f"launch-{args.worker_id}.sh"),
                    "local_ignore": local_ignore,
                },
                ensure_ascii=False,
            )
        )
        return 0

    if args.cmd == "assert-ready":
        return assert_ready(state_path, args.task_id, args.depends_on)

    if args.cmd == "pass-task":
        set_result(
            path=state_path,
            task_id=args.task_id,
            status="PASS",
            summary=args.summary,
            report_path=args.report_path,
            implementation_commit=args.implementation_commit,
            context_commit=args.context_commit,
            next_task=args.next_task,
            gate_status=args.gate_status,
            task_execution_status=args.task_execution_status,
            blockers=parse_json_argument(args.blockers_json, "blockers-json") or [],
            wave=args.wave,
        )
        print(json.dumps({"ok": True, "task_id": args.task_id, "status": "PASS"}, ensure_ascii=False))
        return 0

    if args.cmd == "fail-task":
        set_result(
            path=state_path,
            task_id=args.task_id,
            status="FAIL",
            summary=args.summary,
            report_path=args.report_path,
            implementation_commit=args.implementation_commit,
            context_commit=args.context_commit,
            failure_type=args.failure_type,
            gate_status=args.gate_status,
            task_execution_status=args.task_execution_status,
            blockers=parse_json_argument(args.blockers_json, "blockers-json") or [],
            wave=args.wave,
        )
        print(json.dumps({"ok": True, "task_id": args.task_id, "status": "FAIL"}, ensure_ascii=False))
        return 0

    if args.cmd == "show":
        print(json.dumps(load_json(state_path), ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "scaffold-task-index":
        output = Path(args.output).expanduser().resolve()
        scaffold_task_index(output)
        print(json.dumps({"ok": True, "output": str(output)}, ensure_ascii=False))
        return 0

    if args.cmd == "dispatch-worker-task":
        print(json.dumps(dispatch_worker_task(state_path, args.task_id, args.worker_id or None), ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "ingest-task-plan":
        task_plan_path = Path(args.task_plan).expanduser().resolve()
        print(json.dumps(ingest_task_plan(state_path, task_plan_path), ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "show-worker":
        print(json.dumps(show_worker(state_path, args.worker_id or None), ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "mark-worker-stale":
        print(
            json.dumps(
                mark_worker_stale(state_path, args.worker_id or None, args.stale_after_sec),
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    if args.cmd == "set-execution-allowed":
        print(json.dumps(set_execution_allowed(state_path, args.allowed == "true"), ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "ensure-local-exclude":
        implementation_root = Path(args.implementation_root).expanduser().resolve()
        plan_root = Path(args.plan_root).expanduser().resolve()
        print(json.dumps(ensure_local_exclude(implementation_root, plan_root), ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "create-wave":
        print(json.dumps(create_wave(state_path, args.wave_type), ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "diagnose-wave":
        print(json.dumps(diagnose_wave(state_path, args.wave or None), ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "final-blocker-audit":
        print(json.dumps(final_blocker_audit(state_path), ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "write-final-summary":
        print(json.dumps(write_final_summary(state_path, args.playdown_status, args.summary), ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "write-decision-request":
        print(
            json.dumps(
                write_decision_request(
                    state_path,
                    blocker_id=args.blocker_id,
                    affected_tasks=args.affected_tasks,
                    reason=args.reason,
                    options=args.options,
                    recommendation=args.recommendation,
                ),
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    if args.cmd == "activation-prompt":
        print_activation_prompt()
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
