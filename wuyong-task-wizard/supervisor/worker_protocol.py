"""Worker assignment and result protocol for local supervisor workers."""

from __future__ import annotations

import json
from dataclasses import field
from pathlib import Path
from typing import Any

from .compat import dataclass
from .models import Runtime, Task, utc_now_iso
from .paths import SupervisorPaths
from .task_graph import task_dependencies


WORKER_RESULT_STATUSES = {"done", "failed", "blocked", "waiting_worker_result", "manual_launch_required"}


@dataclass(slots=True)
class WorkerAssignment:
    assignment_id: str
    session_id: str
    task_no: str
    supervisor_domain_id: str
    broker_domain_id: str
    task_context_root: str
    broker_root: str
    codexmgr_db: str
    task_id: str
    runtime_id: str
    agent_no: str
    role: str
    prompt_path: str
    assignment_json_path: str
    result_json_path: str
    heartbeat_jsonl_path: str
    heartbeat_command: str
    evidence_dir: str
    session_root: str
    session_dir: str
    worker_output_dir: str
    context_summary_path: str
    task_json_path: str
    launch_manifest_path: str
    reattach_command: str
    result_validate_command: str
    result_stage_command: str
    result_ingest_command_template: str
    reattach_instructions: list[str]
    allowed_paths: list[str]
    forbidden_paths: list[str]
    depends_on: list[str]
    validation_commands: list[Any]
    created_at: str
    expires_at: str | None = None
    exit_policy: str = "one-shot-exit-after-result"

    def to_dict(self) -> dict[str, Any]:
        return {
            "assignment_id": self.assignment_id,
            "session_id": self.session_id,
            "task_no": self.task_no,
            "supervisor_domain_id": self.supervisor_domain_id,
            "broker_domain_id": self.broker_domain_id,
            "task_context_root": self.task_context_root,
            "broker_root": self.broker_root,
            "codexmgr_db": self.codexmgr_db,
            "task_id": self.task_id,
            "runtime_id": self.runtime_id,
            "agent_no": self.agent_no,
            "role": self.role,
            "prompt_path": self.prompt_path,
            "assignment_json_path": self.assignment_json_path,
            "result_json_path": self.result_json_path,
            "heartbeat_jsonl_path": self.heartbeat_jsonl_path,
            "heartbeat_command": self.heartbeat_command,
            "evidence_dir": self.evidence_dir,
            "session_root": self.session_root,
            "session_dir": self.session_dir,
            "worker_output_dir": self.worker_output_dir,
            "context_summary_path": self.context_summary_path,
            "task_json_path": self.task_json_path,
            "launch_manifest_path": self.launch_manifest_path,
            "reattach_command": self.reattach_command,
            "result_validate_command": self.result_validate_command,
            "result_stage_command": self.result_stage_command,
            "result_ingest_command_template": self.result_ingest_command_template,
            "reattach_instructions": self.reattach_instructions,
            "allowed_paths": self.allowed_paths,
            "forbidden_paths": self.forbidden_paths,
            "depends_on": self.depends_on,
            "validation_commands": self.validation_commands,
            "created_at": self.created_at,
            "expires_at": self.expires_at,
            "exit_policy": self.exit_policy,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "WorkerAssignment":
        return cls(
            assignment_id=str(data["assignment_id"]),
            session_id=str(data["session_id"]),
            task_no=str(data.get("task_no") or ""),
            supervisor_domain_id=str(data.get("supervisor_domain_id") or ""),
            broker_domain_id=str(data.get("broker_domain_id") or ""),
            task_context_root=str(data.get("task_context_root") or ""),
            broker_root=str(data.get("broker_root") or ""),
            codexmgr_db=str(data.get("codexmgr_db") or ""),
            task_id=str(data["task_id"]),
            runtime_id=str(data["runtime_id"]),
            agent_no=str(data.get("agent_no") or data.get("runtime_id") or ""),
            role=str(data.get("role") or "worker"),
            prompt_path=str(data["prompt_path"]),
            assignment_json_path=str(data.get("assignment_json_path") or ""),
            result_json_path=str(data["result_json_path"]),
            heartbeat_jsonl_path=str(data.get("heartbeat_jsonl_path") or ""),
            heartbeat_command=str(data.get("heartbeat_command") or ""),
            evidence_dir=str(data["evidence_dir"]),
            session_root=str(data.get("session_root") or ""),
            session_dir=str(data.get("session_dir") or ""),
            worker_output_dir=str(data.get("worker_output_dir") or ""),
            context_summary_path=str(data.get("context_summary_path") or ""),
            task_json_path=str(data.get("task_json_path") or ""),
            launch_manifest_path=str(data.get("launch_manifest_path") or ""),
            reattach_command=str(data.get("reattach_command") or ""),
            result_validate_command=str(data.get("result_validate_command") or ""),
            result_stage_command=str(data.get("result_stage_command") or ""),
            result_ingest_command_template=str(data.get("result_ingest_command_template") or ""),
            reattach_instructions=[str(item) for item in (data.get("reattach_instructions") or [])],
            allowed_paths=[str(item) for item in data.get("allowed_paths") or []],
            forbidden_paths=[str(item) for item in data.get("forbidden_paths") or []],
            depends_on=[str(item) for item in data.get("depends_on") or []],
            validation_commands=list(data.get("validation_commands") or []),
            created_at=str(data.get("created_at") or utc_now_iso()),
            expires_at=data.get("expires_at"),
            exit_policy=str(data.get("exit_policy") or "one-shot-exit-after-result"),
        )


def assignment_id(session_id: str, task_id: str, runtime_id: str) -> str:
    return f"{session_id}:{task_id}:{runtime_id}"


def result_path_for_assignment(paths: SupervisorPaths, task_id: str, runtime_id: str) -> Path:
    return paths.worker_output_dir(task_id, runtime_id) / "result.json"


def heartbeat_path_for_assignment(paths: SupervisorPaths, task_id: str, runtime_id: str) -> Path:
    return paths.worker_output_dir(task_id, runtime_id) / "heartbeat.jsonl"


def assignment_path(paths: SupervisorPaths, task_id: str, runtime_id: str) -> Path:
    return paths.worker_output_dir(task_id, runtime_id) / "assignment.json"


def _ensure_inside_session(paths: SupervisorPaths, path: Path) -> None:
    root = paths.session_dir.resolve()
    try:
        path.resolve().relative_to(root)
    except ValueError as exc:
        raise ValueError(f"worker protocol path must stay inside session: {path}") from exc


def build_assignment(task: Task, runtime: Runtime, paths: SupervisorPaths, validation_commands: list[Any]) -> WorkerAssignment:
    output_dir = paths.worker_output_dir(task.task_id, runtime.runtime_id)
    prompt_path = output_dir / "prompt.md"
    assignment_json_path = assignment_path(paths, task.task_id, runtime.runtime_id)
    result_json_path = result_path_for_assignment(paths, task.task_id, runtime.runtime_id)
    heartbeat_jsonl_path = heartbeat_path_for_assignment(paths, task.task_id, runtime.runtime_id)
    evidence_dir = paths.task_evidence_dir(task.task_id)
    context_summary_path = output_dir / "context-summary.md"
    task_json_path = output_dir / "task.json"
    launch_manifest_path = output_dir / "launch_manifest.json"
    for path in (prompt_path, result_json_path, heartbeat_jsonl_path, evidence_dir, assignment_json_path, context_summary_path, task_json_path, launch_manifest_path):
        _ensure_inside_session(paths, path)
    task_no = str(task.metadata.get("task_no") or "")
    supervisor_domain_id = f"sup-{task_no}" if task_no else "sup-unknown"
    broker_domain_id = f"broker-{task_no}" if task_no else "broker-unknown"
    task_context_root = str(task.metadata.get("task_context_root") or "")
    broker_root = str(task.metadata.get("broker_root") or "")
    codexmgr_db = str(task.metadata.get("codexmgr_db") or "")
    agent_no = str(runtime.metadata.get("agent_no") or runtime.metadata.get("process_no") or runtime.runtime_id)
    heartbeat_command = (
        "append heartbeat JSON lines to "
        f"{heartbeat_jsonl_path}; broker heartbeat is disabled because the multi-process broker skill was removed"
    )
    result_validate_command = (
        "python3 wuyong-task-wizard/scripts/supervisor_cli.py "
        f"--session-root {paths.session_root} --session-id {paths.session_id} "
        f"--assignment-id {assignment_id(paths.session_id, task.task_id, runtime.runtime_id)} "
        f"--result-file {result_json_path} --json supervisor result validate"
    )
    result_stage_command = result_validate_command.replace(" result validate", " result stage")
    result_ingest_command_template = (
        "python3 wuyong-task-wizard/scripts/supervisor_cli.py "
        f"--session-root {paths.session_root} --session-id {paths.session_id} "
        f"--assignment-id {assignment_id(paths.session_id, task.task_id, runtime.runtime_id)} "
        "--staged-result-sha256 <sha256> --json supervisor result ingest"
    )
    return WorkerAssignment(
        assignment_id=assignment_id(paths.session_id, task.task_id, runtime.runtime_id),
        session_id=paths.session_id,
        task_no=task_no,
        supervisor_domain_id=supervisor_domain_id,
        broker_domain_id=broker_domain_id,
        task_context_root=task_context_root,
        broker_root=broker_root,
        codexmgr_db=codexmgr_db,
        task_id=task.task_id,
        runtime_id=runtime.runtime_id,
        agent_no=agent_no,
        role=task.role,
        prompt_path=str(prompt_path),
        assignment_json_path=str(assignment_json_path),
        result_json_path=str(result_json_path),
        heartbeat_jsonl_path=str(heartbeat_jsonl_path),
        heartbeat_command=heartbeat_command,
        evidence_dir=str(evidence_dir),
        session_root=str(paths.session_root),
        session_dir=str(paths.session_dir),
        worker_output_dir=str(output_dir),
        context_summary_path=str(context_summary_path),
        task_json_path=str(task_json_path),
        launch_manifest_path=str(launch_manifest_path),
        reattach_command=f"使用 $wuyong-task-wizard {task_no} -s" if task_no else "使用 $wuyong-task-wizard <task_no> -s",
        result_validate_command=result_validate_command,
        result_stage_command=result_stage_command,
        result_ingest_command_template=result_ingest_command_template,
        reattach_instructions=[
            "If the supervisor process disappears, do not stop the assigned task.",
            "Keep writing heartbeat metadata to heartbeat_jsonl_path and broker/codexmgr when available.",
            "Write the final result to result_json_path even if the original supervisor is gone.",
            "Do not write raw logs, terminal transcripts, screenshots, or raw evidence to CONTEXT_ROOT.",
            "Do not commit or push unless this assignment explicitly authorizes those actions.",
        ],
        allowed_paths=list(task.allowed_paths),
        forbidden_paths=list(task.forbidden_paths),
        depends_on=task_dependencies(task),
        validation_commands=list(validation_commands),
        created_at=utc_now_iso(),
    )


def write_assignment(task: Task, runtime: Runtime, paths: SupervisorPaths, validation_commands: list[Any]) -> WorkerAssignment:
    assignment = build_assignment(task, runtime, paths, validation_commands)
    path = assignment_path(paths, task.task_id, runtime.runtime_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(assignment.to_dict(), ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return assignment


def read_assignment(path: str | Path) -> WorkerAssignment:
    return WorkerAssignment.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def write_worker_launch_prompt(assignment: WorkerAssignment, prompt: str) -> Path:
    path = Path(assignment.prompt_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    launch = [
        "You are a local Codex Worker assigned by wuyong Supervisor.",
        "",
        f"- assignment_id: {assignment.assignment_id}",
        f"- session_id: {assignment.session_id}",
        f"- task_no: {assignment.task_no}",
        f"- supervisor_domain_id: {assignment.supervisor_domain_id}",
        f"- broker_domain_id: {assignment.broker_domain_id}",
        f"- task_context_root: {assignment.task_context_root}",
        f"- broker_root: {assignment.broker_root}",
        f"- codexmgr_db: {assignment.codexmgr_db}",
        f"- task_id: {assignment.task_id}",
        f"- runtime_id: {assignment.runtime_id}",
        f"- agent_no: {assignment.agent_no}",
        f"- role: {assignment.role}",
        f"- result_json_path: {assignment.result_json_path}",
        f"- heartbeat_jsonl_path: {assignment.heartbeat_jsonl_path}",
        f"- heartbeat_command: {assignment.heartbeat_command}",
        f"- evidence_dir: {assignment.evidence_dir}",
        f"- exit_policy: {assignment.exit_policy}",
        "",
        "Reattach / supervisor interruption instructions:",
        *[f"- {item}" for item in assignment.reattach_instructions],
        "",
        "Result handoff commands:",
        f"- validate: {assignment.result_validate_command}",
        f"- stage: {assignment.result_stage_command}",
        f"- ingest template: {assignment.result_ingest_command_template}",
        "",
        "Allowed paths:",
        *[f"- {item}" for item in assignment.allowed_paths],
        "",
        "Forbidden paths:",
        *[f"- {item}" for item in assignment.forbidden_paths],
        "",
        "Dependencies:",
        *([f"- {item}" for item in assignment.depends_on] or ["- none"]),
        "",
        prompt,
    ]
    path.write_text("\n".join(launch).rstrip() + "\n", encoding="utf-8")
    return path


def validate_worker_result(data: dict[str, Any], assignment: WorkerAssignment | None = None) -> None:
    required = {
        "assignment_id",
        "session_id",
        "task_id",
        "runtime_id",
        "status",
        "summary",
        "changed_files",
        "commands",
        "evidence",
        "errors",
        "sub_agent_evidence",
        "started_at",
        "finished_at",
        "duration_seconds",
        "metadata",
    }
    missing = sorted(required - set(data))
    if missing:
        raise ValueError(f"worker result missing required fields: {missing}")
    if data["status"] not in WORKER_RESULT_STATUSES:
        raise ValueError(f"worker result has invalid status: {data['status']}")
    for field_name in ("assignment_id", "session_id", "task_id", "runtime_id"):
        if not str(data.get(field_name) or "").strip():
            raise ValueError(f"worker result field is required: {field_name}")
    for field_name in ("changed_files", "commands", "evidence", "errors", "sub_agent_evidence"):
        if not isinstance(data[field_name], list):
            raise ValueError(f"worker result field must be a list: {field_name}")
    if not isinstance(data["metadata"], dict):
        raise ValueError("worker result metadata must be an object")
    if assignment:
        expected = assignment.to_dict()
        for field_name in ("assignment_id", "session_id", "task_id", "runtime_id"):
            if str(data.get(field_name)) != str(expected[field_name]):
                raise ValueError(f"worker result {field_name} mismatch: expected {expected[field_name]}, got {data.get(field_name)}")
