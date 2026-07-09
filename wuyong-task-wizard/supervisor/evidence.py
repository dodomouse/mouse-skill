"""Evidence ingestion and indexing."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from .models import EvidenceRecord, TaskResult, utc_now_iso
from .paths import SupervisorPaths
from .store import SupervisorStore
from .worker_protocol import assignment_path, read_assignment, validate_worker_result


REQUIRED_RESULT_FIELDS = {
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

RESULT_STATUSES = {"done", "failed", "blocked", "waiting_worker_result", "manual_launch_required"}


class EvidenceCollector:
    def __init__(self, paths: SupervisorPaths, store: SupervisorStore):
        self.paths = paths
        self.store = store

    def validate_result_schema(self, data: dict[str, Any], task_id: str | None = None, runtime_id: str | None = None) -> None:
        missing = sorted(REQUIRED_RESULT_FIELDS - set(data))
        if missing:
            raise ValueError(f"result.json missing required fields: {missing}")
        if task_id is not None and data["task_id"] != task_id:
            raise ValueError(f"result.json task_id mismatch: expected {task_id}, got {data['task_id']}")
        if runtime_id is not None and data["runtime_id"] != runtime_id:
            raise ValueError(f"result.json runtime_id mismatch: expected {runtime_id}, got {data['runtime_id']}")
        if data["status"] not in RESULT_STATUSES:
            raise ValueError(f"result.json has invalid status: {data['status']}")
        for field in ("changed_files", "commands", "evidence", "errors", "sub_agent_evidence"):
            if not isinstance(data[field], list):
                raise ValueError(f"result.json field must be a list: {field}")
        if "metadata" in data and not isinstance(data["metadata"], dict):
            raise ValueError("result.json field must be an object: metadata")
        command_statuses = {"pass", "fail", "skipped"}
        for index, command in enumerate(data["commands"]):
            if not isinstance(command, dict):
                raise ValueError(f"result.json commands[{index}] must be an object")
            if command.get("status") not in command_statuses:
                raise ValueError(f"result.json commands[{index}] has invalid status: {command.get('status')}")
        if data["status"] == "done":
            if not data["commands"]:
                raise ValueError("result.json status done requires at least one verification command")
            if not data["evidence"]:
                raise ValueError("result.json status done requires at least one evidence record")
        assignment_file = assignment_path(self.paths, str(data["task_id"]), str(data["runtime_id"]))
        assignment = read_assignment(assignment_file) if assignment_file.exists() else None
        validate_worker_result(data, assignment)

    def ingest_worker_output(self, task_id: str, runtime_id: str, detected_changed_files: list[str] | None = None) -> TaskResult:
        worker_dir = self.paths.worker_output_dir(task_id, runtime_id)
        result_path = worker_dir / "result.json"
        evidence_dir = self.paths.task_evidence_dir(task_id)
        evidence_dir.mkdir(parents=True, exist_ok=True)
        if not result_path.exists():
            failure_path = evidence_dir / "missing-result.txt"
            failure_path.write_text(f"Missing result.json for task {task_id} runtime {runtime_id}\n", encoding="utf-8")
            result = TaskResult(
                task_id=task_id,
                runtime_id=runtime_id,
                status="failed",
                summary="Worker output missing result.json",
                changed_files=[],
                commands=[],
                evidence=[{"kind": "failure", "path": str(failure_path), "status": "failed"}],
                errors=["missing result.json"],
                started_at=utc_now_iso(),
                finished_at=utc_now_iso(),
                duration_seconds=0,
                metadata={"reason": "missing_result"},
            )
            self.collect_task_result(result, copied_paths=[failure_path])
            return result
        try:
            data = json.loads(result_path.read_text(encoding="utf-8"))
            self.validate_result_schema(data, task_id=task_id, runtime_id=runtime_id)
        except Exception as exc:  # noqa: BLE001 - convert invalid output into evidence.
            failure_path = evidence_dir / "invalid-result-schema.txt"
            failure_path.write_text(f"{type(exc).__name__}: {exc}\n", encoding="utf-8")
            result = TaskResult(
                task_id=task_id,
                runtime_id=runtime_id,
                status="failed",
                summary="Worker result schema invalid",
                changed_files=[],
                commands=[],
                evidence=[{"kind": "failure", "path": str(failure_path), "status": "failed"}],
                errors=[str(exc)],
                started_at=utc_now_iso(),
                finished_at=utc_now_iso(),
                duration_seconds=0,
                metadata={"reason": "invalid_result_schema"},
            )
            self.collect_task_result(result, copied_paths=[failure_path])
            return result

        copied: list[Path] = []
        copied_result = evidence_dir / "result.json"
        shutil.copy2(result_path, copied_result)
        copied.append(copied_result)
        for name in ("commands.log", "stdout.log", "stderr.log", "verification.log", "prompt.md"):
            source = worker_dir / name
            if source.exists():
                target = evidence_dir / name
                shutil.copy2(source, target)
                copied.append(target)
        result = TaskResult.from_dict(data)
        reported = list(result.changed_files)
        detected = list(detected_changed_files or [])
        result.changed_files = sorted(set(reported) | set(detected))
        result.metadata["worker_reported_changed_files"] = reported
        result.metadata["detected_changed_files"] = detected
        result.metadata["effective_changed_files"] = result.changed_files
        self.collect_task_result(result, copied_paths=copied)
        return result

    def collect_task_result(self, result: TaskResult, copied_paths: list[Path]) -> None:
        self.store.record_task_result(result)
        for path in copied_paths:
            record = EvidenceRecord(
                task_id=result.task_id,
                kind="worker-output",
                path=str(path),
                description=path.name,
                status="recorded" if result.status == "done" else result.status,
                created_at=utc_now_iso(),
            )
            self.store.record_evidence(record)

    def record_validation_result(self, command: dict[str, Any]) -> None:
        self._write_validation_result_manifest(command)
        status = str(command.get("status") or "unknown")
        for key, description in (("stdout_log", "validation stdout"), ("stderr_log", "validation stderr")):
            value = str(command.get(key) or "")
            if not value:
                continue
            record = EvidenceRecord(
                task_id="__validation__",
                kind="validation",
                path=value,
                description=f"{description}: {command.get('cmd', '')}",
                status=status,
                created_at=utc_now_iso(),
            )
            self.store.record_evidence(record)

    def _write_validation_result_manifest(self, command: dict[str, Any]) -> Path:
        manifest_path = self.paths.evidence_dir / "verification" / "validation_results.json"
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        if manifest_path.exists():
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                manifest = {}
        else:
            manifest = {}
        results = [item for item in manifest.get("results", []) if isinstance(item, dict)]
        command_id = str(command.get("command_id") or "")
        if not command_id:
            command_id = f"{len(results) + 1:03d}"
        result = {
            "command_id": command_id,
            "cmd": str(command.get("cmd") or ""),
            "status": str(command.get("status") or "unknown"),
            "summary": str(command.get("summary") or ""),
            "returncode": command.get("returncode"),
            "checked_at": str(command.get("checked_at") or utc_now_iso()),
            "stdout_log": str(command.get("stdout_log") or ""),
            "stderr_log": str(command.get("stderr_log") or ""),
        }
        updated = False
        for index, item in enumerate(results):
            if str(item.get("command_id") or "") == command_id:
                results[index] = result
                updated = True
                break
        if not updated:
            results.append(result)
        manifest = {
            "schema_version": "1.0",
            "updated_at": utc_now_iso(),
            "results": results,
        }
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return manifest_path

    def write_evidence_index(self, snapshot: dict[str, Any] | None = None) -> Path:
        data = snapshot or self.store.get_session_snapshot()
        lines = ["# Evidence Index", ""]
        for item in data.get("evidence", []):
            lines.append(f"- `{item['task_id']}` {item['kind']} {item['status']}: `{item['path']}` - {item['description']}")
        if len(lines) == 2:
            lines.append("- No evidence recorded.")
        self.paths.evidence_index_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return self.paths.evidence_index_path

    def list_evidence(self) -> list[dict[str, Any]]:
        return list(self.store.get_session_snapshot().get("evidence", []))
