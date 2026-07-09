"""Safe manual worker result validation, staging, and ingest."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path
from typing import Any

from .evidence import EvidenceCollector
from .guardrails import GuardrailEngine
from .models import EvidenceRecord, RuntimeStatus, Task, TaskResult, TaskStatus, utc_now_iso
from .paths import SupervisorPaths
from .report import ReportWriter
from .safety import ensure_inside, redact_value, scan_secrets
from .session_summary import final_status_from, ready_tasks_from
from .store import SupervisorStore
from .task_graph import task_dependencies
from .task_queue import TaskQueue
from .verification import VerificationRunner
from .worker_protocol import WorkerAssignment, read_assignment


INGEST_STATE_ORDER = (
    "staged",
    "copy_started",
    "copied_to_worker_output",
    "evidence_recorded",
    "task_status_updated",
    "validation_rerun",
    "report_refreshed",
    "complete",
    "failed",
)

MANUAL_RESULT_EVIDENCE_KIND = "manual-result-ingest"
# Legacy old-session / old-evidence dedupe compatibility only. This constant
# does not represent a runtime browser surface and must not be used for new
# evidence records.
LEGACY_RESULT_EVIDENCE_KIND = "web-result-ingest"


class WorkerResultIngestor:
    """Session-local result lifecycle for manually produced worker outputs."""

    def __init__(self, repo_root: Path, session_root: Path, session_id: str):
        self.repo_root = repo_root.resolve()
        self.paths = SupervisorPaths.create(self.repo_root, session_root, session_id=session_id)
        self.store = SupervisorStore(self.paths.sqlite_path)
        self.guardrails = GuardrailEngine()

    def validate_result(self, assignment_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        assignment = self._load_assignment(assignment_id)
        result, raw_text = self._result_from_payload(payload)
        return self._validate_result_object(assignment, result, raw_text=raw_text)

    def stage_result(self, assignment_id: str, payload: dict[str, Any], *, replace: bool = False) -> dict[str, Any]:
        assignment = self._load_assignment(assignment_id)
        result, raw_text = self._result_from_payload(payload)
        validation = self._validate_result_object(assignment, result, raw_text=raw_text)
        if validation["status"] != "valid":
            raise ValueError(f"worker result validation failed: {validation['violations']}")
        stage_dir = self._stage_dir(assignment.assignment_id)
        staged_result = stage_dir / "result.json"
        manifest_path = stage_dir / "manifest.json"
        if staged_result.exists() and not replace:
            raise FileExistsError("staged worker result already exists; pass replace=true")
        result_bytes = self._result_bytes(result)
        result_sha = hashlib.sha256(result_bytes).hexdigest()
        target_path = Path(assignment.result_json_path).resolve()
        self._ensure_inside_session(target_path)
        stage_dir.mkdir(parents=True, exist_ok=True)
        staged_result.write_bytes(result_bytes)
        manifest = {
            "assignment_id": assignment.assignment_id,
            "session_id": assignment.session_id,
            "task_id": assignment.task_id,
            "runtime_id": assignment.runtime_id,
            "staged_at": utc_now_iso(),
            "validation_status": validation["status"],
            "result_sha256": result_sha,
            "target_result_json_path": str(target_path),
            "staged_result_path": str(staged_result),
            "staged_by": "manual-cli",
            "safe_write": True,
        }
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        self._write_ingest_manifest(
            self._base_ingest_manifest(
                assignment=assignment,
                result_sha=result_sha,
                target_path=target_path,
                staged_result=staged_result,
                state="staged",
            )
        )
        return {
            "status": "staged",
            "assignment_id": assignment.assignment_id,
            "session_id": assignment.session_id,
            "task_id": assignment.task_id,
            "runtime_id": assignment.runtime_id,
            "staging_manifest": str(manifest_path),
            "staged_result_path": str(staged_result),
            "result_sha256": result_sha,
            "target_result_json_path": str(target_path),
            "next_action": "confirm-ingest",
            "validation": validation,
            "impact_preview": validation.get("impact_preview", {}),
            **self._safety_fields(),
        }

    def confirm_ingest(
        self,
        assignment_id: str,
        *,
        staged_result_sha256: str,
        rerun_validation: bool = False,
        refresh_report: bool = False,
    ) -> dict[str, Any]:
        assignment = self._load_assignment(assignment_id)
        return self._run_confirm_ingest(
            assignment,
            staged_result_sha256=staged_result_sha256,
            rerun_validation=rerun_validation,
            refresh_report=refresh_report,
            repair=False,
        )

    def repair_ingest(self, assignment_id: str) -> dict[str, Any]:
        assignment = self._load_assignment(assignment_id)
        ingest_manifest_path = self._ingest_manifest_path(assignment)
        if not ingest_manifest_path.exists():
            raise LookupError("ingest manifest not found")
        manifest = json.loads(ingest_manifest_path.read_text(encoding="utf-8"))
        if manifest.get("state") == "complete":
            return {
                "status": "already-complete",
                "assignment_id": assignment.assignment_id,
                "session_id": assignment.session_id,
                "task_id": assignment.task_id,
                "runtime_id": assignment.runtime_id,
                "ingest_manifest": str(ingest_manifest_path),
                "result_sha256": manifest.get("result_sha256"),
                **self._safety_fields(),
            }
        staged_result = Path(str(manifest.get("staged_result_path") or self._stage_dir(assignment.assignment_id) / "result.json")).resolve()
        self._ensure_inside_session(staged_result)
        if not staged_result.exists():
            raise LookupError("staged worker result not found")
        expected_sha = str(manifest.get("result_sha256") or "")
        actual_sha = hashlib.sha256(staged_result.read_bytes()).hexdigest()
        if not expected_sha or actual_sha != expected_sha:
            return {
                "status": "invalid",
                "assignment_id": assignment.assignment_id,
                "session_id": assignment.session_id,
                "task_id": assignment.task_id,
                "runtime_id": assignment.runtime_id,
                "reason": "sha-mismatch",
                "ingest_manifest": str(ingest_manifest_path),
                **self._safety_fields(),
            }
        return self._run_confirm_ingest(
            assignment,
            staged_result_sha256=expected_sha,
            rerun_validation=False,
            refresh_report=True,
            repair=True,
        )

    def _run_confirm_ingest(
        self,
        assignment: WorkerAssignment,
        *,
        staged_result_sha256: str,
        rerun_validation: bool = False,
        refresh_report: bool = False,
        repair: bool = False,
    ) -> dict[str, Any]:
        manifest_path = self._stage_dir(assignment.assignment_id) / "manifest.json"
        staged_result = self._stage_dir(assignment.assignment_id) / "result.json"
        if not manifest_path.exists() or not staged_result.exists():
            raise LookupError("staged worker result not found")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        expected_sha = str(manifest.get("result_sha256") or "")
        actual_sha = hashlib.sha256(staged_result.read_bytes()).hexdigest()
        requested_sha = str(staged_result_sha256 or "")
        target_path = Path(str(manifest.get("target_result_json_path") or assignment.result_json_path)).resolve()
        self._ensure_inside_session(target_path)
        if target_path != Path(assignment.result_json_path).resolve():
            raise ValueError("staging manifest target does not match assignment")
        if not requested_sha:
            exc = ValueError("staged_result_sha256 is required")
            self._ensure_ingest_manifest(assignment, expected_sha or actual_sha, target_path, staged_result)
            self._fail_ingest_manifest(assignment, exc)
            raise exc
        if requested_sha != expected_sha or actual_sha != expected_sha:
            exc = ValueError("staged worker result sha256 mismatch")
            self._ensure_ingest_manifest(assignment, expected_sha or actual_sha, target_path, staged_result)
            self._fail_ingest_manifest(assignment, exc)
            raise exc
        ingest_manifest = self._ensure_ingest_manifest(assignment, expected_sha, target_path, staged_result)
        previous_task_status = self._load_task(assignment.task_id).status.value
        if ingest_manifest.get("state") == "complete":
            return {
                "status": "already-complete",
                "assignment_id": assignment.assignment_id,
                "session_id": assignment.session_id,
                "task_id": assignment.task_id,
                "runtime_id": assignment.runtime_id,
                "result_sha256": expected_sha,
                "target_result_json_path": str(target_path),
                "ingest_manifest": str(self._ingest_manifest_path(assignment)),
                "task_status": previous_task_status,
                "applied_impact": {
                    "previous_task_status": previous_task_status,
                    "new_task_status": previous_task_status,
                    "new_evidence_count": 0,
                    "ready_tasks_after": self.ready_tasks()["ready_tasks"],
                },
                "next_action": "refresh-session",
                **self._safety_fields(),
            }
        evidence_count_before = len((self.store.get_session_snapshot().get("evidence") or []))
        try:
            raw_text = staged_result.read_text(encoding="utf-8")
            result = json.loads(raw_text)
            validation = self._validate_result_object(assignment, result, raw_text=raw_text)
            if validation["status"] != "valid":
                raise ValueError(f"staged worker result validation failed: {validation['violations']}")
            task = self._load_task(assignment.task_id)
            task_already_done = task.status == TaskStatus.DONE
            if task_already_done and not repair and not self._ingest_state_at_least(assignment, "task_status_updated"):
                raise ValueError("task is already done; replace_done is not supported")
            target_path.parent.mkdir(parents=True, exist_ok=True)
            self._advance_ingest_manifest(assignment, "copy_started")
            target_sha = hashlib.sha256(target_path.read_bytes()).hexdigest() if target_path.exists() else ""
            if target_sha != expected_sha:
                tmp_path = target_path.with_name(f".{target_path.name}.tmp")
                self._ensure_inside_session(tmp_path)
                shutil.copy2(staged_result, tmp_path)
                tmp_path.replace(target_path)
            self._advance_ingest_manifest(assignment, "copied_to_worker_output")

            self.store.start()
            queue = TaskQueue(self.paths.task_queue_jsonl, self.store)
            queue.recover_from_store()
            evidence = EvidenceCollector(self.paths, self.store)
            if self._ingest_state_at_least(assignment, "evidence_recorded"):
                task_result = TaskResult.from_dict(result)
            else:
                task_result = evidence.ingest_worker_output(assignment.task_id, assignment.runtime_id)
                if not self._manual_result_evidence_exists(assignment, expected_sha):
                    self.store.record_evidence(
                        EvidenceRecord(
                            task_id=assignment.task_id,
                            kind=MANUAL_RESULT_EVIDENCE_KIND,
                            path=str(target_path),
                            description=f"{assignment.assignment_id} sha256={expected_sha}",
                            status="recorded" if task_result.status == "done" else task_result.status,
                            created_at=utc_now_iso(),
                        )
                    )
            self._advance_ingest_manifest(assignment, "evidence_recorded")
            if self._ingest_state_at_least(assignment, "task_status_updated"):
                current_task = self._load_task(assignment.task_id)
                task_status = current_task.status.value
            else:
                task_status = self._apply_task_status(queue, assignment, task_result)
            self._advance_ingest_manifest(assignment, "task_status_updated")
            validation_commands: list[dict[str, Any]] = []
            if rerun_validation and not self._ingest_state_at_least(assignment, "validation_rerun"):
                validation_commands = VerificationRunner(
                    self.repo_root,
                    self.paths,
                    evidence=evidence,
                ).run_commands(assignment.validation_commands)
                self._advance_ingest_manifest(assignment, "validation_rerun")
            if not validation_commands:
                validation_commands = self._validation_manifest()
            final_report = ""
            final_status = self._session_final_status(self.store.get_session_snapshot(), validation_commands)
            self.store.finish_session(self.paths.session_id, final_status, utc_now_iso())
            snapshot = self.store.get_session_snapshot()
            if refresh_report and not self._ingest_state_at_least(assignment, "report_refreshed"):
                evidence.write_evidence_index(snapshot)
                final_report = ReportWriter(self.paths).write_final_report(
                    snapshot=snapshot,
                    started_at=self._session_started_at(snapshot),
                    finished_at=utc_now_iso(),
                    final_status=final_status,
                    validation_commands=validation_commands,
                    skipped=[],
                )
                self._advance_ingest_manifest(assignment, "report_refreshed")
            else:
                evidence.write_evidence_index(snapshot)
            snapshot_after = self.store.get_session_snapshot()
            evidence_count_after = len(snapshot_after.get("evidence") or [])
            self._advance_ingest_manifest(assignment, "complete")
            return {
                "status": "repaired" if repair else "ingested",
                "assignment_id": assignment.assignment_id,
                "session_id": assignment.session_id,
                "task_id": assignment.task_id,
                "runtime_id": assignment.runtime_id,
                "result_sha256": expected_sha,
                "target_result_json_path": str(target_path),
                "ingest_manifest": str(self._ingest_manifest_path(assignment)),
                "task_status": task_status,
                "session_status": final_status,
                "validation": validation,
                "validation_commands": validation_commands,
                "final_report": final_report,
                "applied_impact": {
                    "previous_task_status": previous_task_status,
                    "new_task_status": task_status,
                    "new_evidence_count": max(0, evidence_count_after - evidence_count_before),
                    "ready_tasks_after": self.ready_tasks()["ready_tasks"],
                },
                "next_action": "refresh-session",
                **self._safety_fields(),
            }
        except Exception as exc:
            self._fail_ingest_manifest(assignment, exc)
            raise
        finally:
            self.store.stop()

    def refresh_session_report(self) -> dict[str, Any]:
        self.store.start()
        try:
            evidence = EvidenceCollector(self.paths, self.store)
            validation_commands = self._validation_manifest()
            snapshot = self.store.get_session_snapshot()
            final_status = self._session_final_status(snapshot, validation_commands)
            self.store.finish_session(self.paths.session_id, final_status, utc_now_iso())
            snapshot = self.store.get_session_snapshot()
            evidence_index = evidence.write_evidence_index(snapshot)
            final_report = ReportWriter(self.paths).write_final_report(
                snapshot=snapshot,
                started_at=self._session_started_at(snapshot),
                finished_at=utc_now_iso(),
                final_status=final_status,
                validation_commands=validation_commands,
                skipped=[],
            )
            return {
                "status": "refreshed",
                "session_id": self.paths.session_id,
                "session_status": final_status,
                "evidence_index": str(evidence_index),
                "final_report": final_report,
                **self._safety_fields(),
            }
        finally:
            self.store.stop()

    def ready_tasks(self) -> dict[str, Any]:
        snapshot = self.store.get_session_snapshot()
        ready = ready_tasks_from(snapshot)
        return {"session_id": self.paths.session_id, "ready_tasks": ready, "ready_count": len(ready)}

    def _validate_result_object(self, assignment: WorkerAssignment, result: dict[str, Any], *, raw_text: str | None = None) -> dict[str, Any]:
        violations: list[dict[str, Any]] = []
        warnings: list[str] = []
        schema_valid = True
        guardrail_valid = True
        secret_violations = scan_secrets(result, raw_text=raw_text)
        secret_scan_valid = not secret_violations
        task: Task | None = None
        try:
            EvidenceCollector(self.paths, self.store).validate_result_schema(
                result,
                task_id=assignment.task_id,
                runtime_id=assignment.runtime_id,
            )
            task = self._load_task(assignment.task_id)
        except Exception as exc:  # noqa: BLE001 - return validation report instead of throwing.
            schema_valid = False
            guardrail_valid = False
            violations.append({"code": "schema-invalid", "message": str(exc), "severity": "error"})
        if schema_valid and task is not None:
            changed_files = [str(item) for item in result.get("changed_files") or []]
            guardrail_violations = self.guardrails.validate_changed_files(task, changed_files)
            if guardrail_violations:
                guardrail_valid = False
                violations.extend(item.to_dict() for item in guardrail_violations)
        if secret_violations:
            violations.extend(secret_violations)
        status = "valid" if schema_valid and guardrail_valid and secret_scan_valid else "invalid"
        impact_preview = self._impact_preview(assignment, result)
        return {
            "status": status,
            "assignment_id": assignment.assignment_id,
            "session_id": assignment.session_id,
            "task_id": assignment.task_id,
            "runtime_id": assignment.runtime_id,
            "result_status": str(result.get("status") or ""),
            "schema_valid": schema_valid,
            "guardrail_valid": guardrail_valid,
            "secret_scan_status": "pass" if secret_scan_valid else "fail",
            "secret_violations": secret_violations,
            "violations": violations,
            "warnings": warnings,
            "changed_files": self._redact_value(result.get("changed_files") or []),
            "commands": self._redact_value(result.get("commands") or []),
            "evidence": self._redact_value(result.get("evidence") or []),
            "would_write_path": str(Path(assignment.result_json_path).resolve()),
            "impact_preview": impact_preview,
            "next_action": "stage-result" if status == "valid" else "fix-result",
            **self._safety_fields(),
        }

    def _apply_task_status(self, queue: TaskQueue, assignment: WorkerAssignment, result: TaskResult) -> str:
        if result.status == "done":
            queue.mark_done(assignment.task_id)
            self.store.update_runtime_status(assignment.runtime_id, RuntimeStatus.IDLE, current_task_id=None)
            return TaskStatus.DONE.value
        if result.status in {"waiting_worker_result", "manual_launch_required"}:
            queue.mark_waiting_worker_result(
                assignment.task_id,
                reason=result.summary,
                metadata_update={"runtime_id": assignment.runtime_id, "manual_result_ingest": True},
            )
            self.store.update_runtime_status(assignment.runtime_id, RuntimeStatus.IDLE, current_task_id=None)
            return TaskStatus.WAITING_WORKER_RESULT.value
        if result.status == "blocked":
            queue.mark_blocked(assignment.task_id, reason=result.summary, metadata_update={"manual_result_ingest": True})
            self.store.update_runtime_status(assignment.runtime_id, RuntimeStatus.IDLE, current_task_id=None)
            return TaskStatus.BLOCKED.value
        failed_task = queue.mark_failed(assignment.task_id, recoverable=True, reason=result.summary)
        self.store.update_runtime_status(assignment.runtime_id, RuntimeStatus.IDLE, current_task_id=None)
        return failed_task.status.value

    def _result_from_payload(self, payload: dict[str, Any]) -> tuple[dict[str, Any], str]:
        if "result" in payload:
            result = payload["result"]
            raw_text = json.dumps(result, ensure_ascii=False, sort_keys=True)
        elif "result_text" in payload:
            raw_text = str(payload["result_text"])
            try:
                result = json.loads(raw_text)
            except json.JSONDecodeError as exc:
                raise ValueError(f"result_text is not valid JSON: {exc}") from exc
        else:
            raise ValueError("request must include result or result_text")
        if not isinstance(result, dict):
            raise ValueError("worker result must be a JSON object")
        return result, raw_text

    def _load_assignment(self, assignment_id: str) -> WorkerAssignment:
        requested = str(assignment_id or "")
        if not requested:
            raise ValueError("assignment_id is required")
        for path in sorted(self.paths.worker_outputs_dir.glob("*/*/assignment.json")):
            self._ensure_inside_session(path)
            try:
                assignment = read_assignment(path)
            except (OSError, json.JSONDecodeError, KeyError, ValueError):
                continue
            if assignment.assignment_id == requested and assignment.session_id == self.paths.session_id:
                for value in (assignment.prompt_path, assignment.result_json_path, assignment.evidence_dir):
                    self._ensure_inside_session(Path(value))
                return assignment
        raise LookupError("assignment not found")

    def _load_task(self, task_id: str) -> Task:
        task = self.store.get_task(task_id)
        if task is None:
            raise LookupError("task not found")
        return task

    def _stage_dir(self, assignment_id: str) -> Path:
        safe_id = re.sub(r"[^A-Za-z0-9_.-]+", "_", assignment_id).strip("._") or hashlib.sha256(assignment_id.encode("utf-8")).hexdigest()
        path = self.paths.session_dir / "staging" / "results" / safe_id
        self._ensure_inside_session(path)
        return path

    def _ensure_inside_session(self, path: Path) -> None:
        try:
            ensure_inside(self.paths.session_dir, path)
        except ValueError as exc:
            raise ValueError(f"path must stay inside session: {path}") from exc

    def _result_bytes(self, result: dict[str, Any]) -> bytes:
        return (json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")

    def _ingest_manifest_path(self, assignment: WorkerAssignment) -> Path:
        path = self._stage_dir(assignment.assignment_id) / "ingest_manifest.json"
        self._ensure_inside_session(path)
        return path

    def _base_ingest_manifest(
        self,
        *,
        assignment: WorkerAssignment,
        result_sha: str,
        target_path: Path,
        staged_result: Path,
        state: str,
    ) -> dict[str, Any]:
        now = utc_now_iso()
        return {
            "schema_version": "1.0",
            "assignment_id": assignment.assignment_id,
            "session_id": assignment.session_id,
            "task_id": assignment.task_id,
            "runtime_id": assignment.runtime_id,
            "result_sha256": result_sha,
            "target_result_json_path": str(target_path),
            "staged_result_path": str(staged_result),
            "state": state,
            "started_at": now if state != "staged" else "",
            "updated_at": now,
            "completed_at": "",
            "error": "",
            "steps": ([{"step": state, "at": now}] if state != "staged" else []),
            "dedupe_key": {
                "assignment_id": assignment.assignment_id,
                "session_id": assignment.session_id,
                "task_id": assignment.task_id,
                "runtime_id": assignment.runtime_id,
                "result_sha256": result_sha,
            },
            "safe_write": True,
            "real_codex_started": False,
            "worktree_created": False,
            "git_write_allowed": False,
        }

    def _write_ingest_manifest(self, manifest: dict[str, Any]) -> None:
        assignment_id = str(manifest.get("assignment_id") or "")
        path = self._stage_dir(assignment_id) / "ingest_manifest.json"
        self._ensure_inside_session(path)
        path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    def _ensure_ingest_manifest(
        self,
        assignment: WorkerAssignment,
        result_sha: str,
        target_path: Path,
        staged_result: Path,
    ) -> dict[str, Any]:
        path = self._ingest_manifest_path(assignment)
        if path.exists():
            try:
                manifest = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                manifest = {}
        else:
            manifest = {}
        if not manifest or manifest.get("result_sha256") != result_sha:
            manifest = self._base_ingest_manifest(
                assignment=assignment,
                result_sha=result_sha,
                target_path=target_path,
                staged_result=staged_result,
                state="staged",
            )
        elif manifest.get("state") == "failed":
            manifest["state"] = "staged"
            manifest["updated_at"] = utc_now_iso()
        manifest.setdefault(
            "dedupe_key",
            {
                "assignment_id": assignment.assignment_id,
                "session_id": assignment.session_id,
                "task_id": assignment.task_id,
                "runtime_id": assignment.runtime_id,
                "result_sha256": result_sha,
            },
        )
        manifest["started_at"] = manifest.get("started_at") or utc_now_iso()
        manifest["error"] = ""
        self._write_ingest_manifest(manifest)
        return manifest

    def _advance_ingest_manifest(self, assignment: WorkerAssignment, state: str) -> None:
        path = self._ingest_manifest_path(assignment)
        if not path.exists():
            raise LookupError("ingest manifest not found")
        manifest = json.loads(path.read_text(encoding="utf-8"))
        current_state = str(manifest.get("state") or "staged")
        if self._ingest_state_rank(state) < self._ingest_state_rank(current_state):
            return
        if state == current_state:
            return
        now = utc_now_iso()
        manifest["state"] = state
        manifest["updated_at"] = now
        if not manifest.get("started_at") and state != "staged":
            manifest["started_at"] = now
        if state == "complete":
            manifest["completed_at"] = now
        steps = manifest.setdefault("steps", [])
        if isinstance(steps, list):
            steps.append({"step": state, "at": now})
        manifest.update(self._safety_fields())
        manifest["safe_write"] = True
        self._write_ingest_manifest(manifest)

    def _ingest_state_rank(self, state: str) -> int:
        try:
            return INGEST_STATE_ORDER.index(state)
        except ValueError:
            return -1

    def _ingest_state_at_least(self, assignment: WorkerAssignment, state: str) -> bool:
        path = self._ingest_manifest_path(assignment)
        if not path.exists():
            return False
        try:
            manifest = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return False
        return self._ingest_state_rank(str(manifest.get("state") or "staged")) >= self._ingest_state_rank(state)

    def _manual_result_evidence_exists(self, assignment: WorkerAssignment, result_sha: str) -> bool:
        description = f"{assignment.assignment_id} sha256={result_sha}"
        snapshot = self.store.get_session_snapshot()
        return any(
            item.get("task_id") == assignment.task_id
            and item.get("kind") in {MANUAL_RESULT_EVIDENCE_KIND, LEGACY_RESULT_EVIDENCE_KIND}
            and str(item.get("description") or "") == description
            for item in snapshot.get("evidence", [])
        )

    def _fail_ingest_manifest(self, assignment: WorkerAssignment, exc: Exception) -> None:
        path = self._ingest_manifest_path(assignment)
        if path.exists():
            try:
                manifest = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                manifest = {}
        else:
            manifest = {
                "schema_version": "1.0",
                "assignment_id": assignment.assignment_id,
                "session_id": assignment.session_id,
                "task_id": assignment.task_id,
                "runtime_id": assignment.runtime_id,
                "result_sha256": "",
                "target_result_json_path": str(Path(assignment.result_json_path).resolve()),
                "staged_result_path": str(self._stage_dir(assignment.assignment_id) / "result.json"),
                "steps": [],
            }
        now = utc_now_iso()
        manifest["state"] = "failed"
        manifest["updated_at"] = now
        manifest["error"] = f"{type(exc).__name__}: {str(exc)[:240]}"
        manifest.setdefault("started_at", now)
        manifest.setdefault("completed_at", "")
        manifest.setdefault("steps", [])
        if isinstance(manifest["steps"], list):
            manifest["steps"].append({"step": "failed", "at": now})
        manifest["safe_write"] = True
        manifest.update(self._safety_fields())
        self._write_ingest_manifest(manifest)

    def _impact_preview(self, assignment: WorkerAssignment, result: dict[str, Any]) -> dict[str, Any]:
        snapshot = self.store.get_session_snapshot()
        tasks = list(snapshot.get("tasks") or [])
        task = next((item for item in tasks if str(item.get("task_id")) == assignment.task_id), {})
        current_status = str(task.get("status") or "")
        result_status = str(result.get("status") or "")
        next_status = {
            "done": TaskStatus.DONE.value,
            "blocked": TaskStatus.BLOCKED.value,
            "waiting_worker_result": TaskStatus.WAITING_WORKER_RESULT.value,
            "manual_launch_required": TaskStatus.WAITING_WORKER_RESULT.value,
            "failed": TaskStatus.FAILED_RECOVERABLE.value,
        }.get(result_status, current_status)
        done_ids = {str(item.get("task_id")) for item in tasks if item.get("status") == TaskStatus.DONE.value}
        if next_status == TaskStatus.DONE.value:
            done_ids.add(assignment.task_id)
        downstream_ready: list[str] = []
        for candidate in tasks:
            if candidate.get("status") != TaskStatus.PENDING.value:
                continue
            metadata = candidate.get("metadata") or {}
            depends_on = metadata.get("depends_on") or []
            if isinstance(depends_on, str):
                depends_on = [depends_on] if depends_on else []
            deps = [str(item) for item in depends_on]
            if assignment.task_id in deps and all(dep in done_ids for dep in deps):
                downstream_ready.append(str(candidate.get("task_id")))
        sessions = list(snapshot.get("sessions") or [])
        session_status_before = str((sessions[-1] if sessions else {}).get("status") or "unknown")
        possible_session_status_after = self._possible_session_status_after(tasks, assignment.task_id, next_status)
        return {
            "current_task_status": current_status,
            "next_task_status": next_status,
            "will_write_result_json": True,
            "will_record_evidence": True,
            "will_update_task_status": True,
            "will_refresh_report": False,
            "changed_files_count": len(result.get("changed_files") or []),
            "commands_count": len(result.get("commands") or []),
            "evidence_count": len(result.get("evidence") or []),
            "downstream_tasks_that_may_become_ready": downstream_ready,
            "session_status_before": session_status_before,
            "possible_session_status_after": possible_session_status_after,
        }

    def _possible_session_status_after(self, tasks: list[dict[str, Any]], task_id: str, next_status: str) -> str:
        statuses = []
        for task in tasks:
            if str(task.get("task_id")) == task_id:
                statuses.append(next_status)
            else:
                statuses.append(str(task.get("status") or ""))
        status_set = set(statuses)
        if statuses and status_set == {TaskStatus.DONE.value}:
            return "success"
        if TaskStatus.WAITING_WORKER_RESULT.value in status_set:
            return "incomplete"
        if TaskStatus.BLOCKED.value in status_set:
            return "blocked"
        if TaskStatus.FAILED_FINAL.value in status_set:
            return "failed_final"
        if TaskStatus.FAILED_RECOVERABLE.value in status_set:
            return "failed_recoverable"
        return "incomplete"

    def _validation_manifest(self) -> list[dict[str, Any]]:
        manifest_path = self.paths.evidence_dir / "verification" / "validation_results.json"
        if not manifest_path.exists():
            return []
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        results = data.get("results") if isinstance(data, dict) else None
        return [item for item in results if isinstance(item, dict)] if isinstance(results, list) else []

    def _session_started_at(self, snapshot: dict[str, Any]) -> str:
        sessions = snapshot.get("sessions") or []
        if sessions:
            return str(sessions[-1].get("started_at") or utc_now_iso())
        return utc_now_iso()

    def _session_final_status(self, snapshot: dict[str, Any], validation_commands: list[dict[str, Any]]) -> str:
        return final_status_from(snapshot, validation_commands)

    def _redact_value(self, value: Any) -> Any:
        return redact_value(value)

    def _safety_fields(self) -> dict[str, Any]:
        return {
            "real_codex_started": False,
            "codex_subprocess_allowed": False,
            "worktree_created": False,
            "git_write_allowed": False,
        }
