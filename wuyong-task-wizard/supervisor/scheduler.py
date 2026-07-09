"""Supervisor scheduler and dry-run execution loop."""

from __future__ import annotations

import json
import os
import sqlite3
import time
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from pathlib import Path
from typing import Any

from .adapters import CodexWorkerAdapter, MockWorkerAdapter, WorkerAdapter
from .config import SupervisorConfig
from .context_assembler import ContextAssembler
from .change_detector import ChangeDetector, ChangeSnapshot
from .dashboard import Dashboard
from .evidence import EvidenceCollector
from .guardrails import GuardrailEngine
from .models import Runtime, RuntimeStatus, Task, TaskStatus, utc_now_iso
from .paths import SupervisorPaths
from .process_liveness import pid_alive
from .reattach import build_supervisor_reattach_plan, render_supervisor_reattach_gate
from .recovery import RecoveryManager
from .report import ReportWriter
from .runtime_registry import RuntimeRegistry, runtime_from_worker
from .session_summary import final_status_from
from .store import SupervisorStore
from .task_graph import TaskGraphBuilder
from .task_queue import TaskQueue
from .verification import VerificationRunner


class SupervisorScheduler:
    def __init__(self, repo_root: Path, config: SupervisorConfig, session_id: str | None = None):
        self.repo_root = repo_root.resolve()
        self.config = config
        self.paths = SupervisorPaths.create(self.repo_root, config.session_root, session_id=session_id)
        self.paths.ensure()
        self.store = SupervisorStore(self.paths.sqlite_path)
        self.guardrails = GuardrailEngine(codex_context_markdown_only=config.codex_context_markdown_only)
        self.context = ContextAssembler(self.repo_root, self.guardrails)
        self.registry = RuntimeRegistry(self.paths.runtime_registry_json, self.store)
        self.task_queue = TaskQueue(self.paths.task_queue_jsonl, self.store)
        self.evidence = EvidenceCollector(self.paths, self.store)
        self.recovery = RecoveryManager(self.registry, self.task_queue)
        self.dashboard = Dashboard(self.paths)
        self.report = ReportWriter(self.paths)
        self.change_detector = ChangeDetector(self.repo_root)
        self.verification = VerificationRunner(self.repo_root, self.paths, timeout_seconds=config.task_timeout_seconds, evidence=self.evidence)
        self.started_at = utc_now_iso()

    def start(self) -> None:
        self.store.start()
        previous = self._read_previous_session_metadata()
        self.store.create_session(self.paths.session_id, self.started_at, self._session_metadata(previous))

    def stop(self) -> None:
        self.store.stop()

    def run(self, create_initial_tasks: bool = True) -> dict[str, Any]:
        self.start()
        try:
            self.registry.recover_from_checkpoint()
            self.task_queue.recover_from_store()
            if create_initial_tasks and not self.task_queue.snapshot()["tasks"]:
                self.create_initial_tasks()
            runtimes = self.registry.list_runtimes()
            if not runtimes or not any(runtime.status == RuntimeStatus.IDLE for runtime in runtimes):
                self.register_default_workers()
            adapter = self._adapter()
            self._run_loop(adapter)
            snapshot = self.store.get_session_snapshot()
            self.evidence.write_evidence_index(snapshot)
            validation_commands = self._final_validation(snapshot)
            final_status = "success" if self._can_mark_success(snapshot, validation_commands) else self._incomplete_status(snapshot)
            finished_at = utc_now_iso()
            self.store.finish_session(self.paths.session_id, final_status, finished_at)
            snapshot = self.store.get_session_snapshot()
            self.evidence.write_evidence_index(snapshot)
            final_report = self.report.write_final_report(
                snapshot=snapshot,
                started_at=self.started_at,
                finished_at=finished_at,
                final_status=final_status,
                validation_commands=validation_commands,
                skipped=[],
            )
            status_text = self.dashboard.render_status(snapshot, final=final_status == "success")
            return {
                "status": final_status,
                "session_id": self.paths.session_id,
                "paths": self.paths.to_dict(),
                "snapshot": snapshot,
                "validation_commands": validation_commands,
                "final_report": final_report,
                "status_text": status_text,
            }
        finally:
            self.stop()

    def resume(self) -> dict[str, Any]:
        reattach_plan = self._build_supervisor_reattach_plan()
        if reattach_plan.get("old_supervisor_status") == "alive":
            return {
                "status": "blocked",
                "session_id": self.paths.session_id,
                "paths": self.paths.to_dict(),
                "supervisor_reattach_gate": reattach_plan,
                "status_text": render_supervisor_reattach_gate(reattach_plan),
                "recovered_tasks": [],
                "blocked_reason": "old supervisor process is still alive; takeover needs user decision",
            }

        self.start()
        try:
            recovered_tasks = self.recovery.recover_session(reattach_plan=reattach_plan)
            ingested_results = self._ingest_reattach_results(reattach_plan)
            self.store.checkpoint()
        finally:
            self.stop()

        if self._requires_manual_reattach_decision(reattach_plan):
            status = self._reattach_status(reattach_plan)
            return {
                "status": status,
                "session_id": self.paths.session_id,
                "paths": self.paths.to_dict(),
                "supervisor_reattach_gate": reattach_plan,
                "status_text": render_supervisor_reattach_gate(reattach_plan),
                "recovered_tasks": recovered_tasks,
                "ingested_reattach_results": ingested_results,
                "blocked_reason": "Supervisor Reattach Gate requires wait, manual attach, reheartbeat, or user-confirmed reassignment before scheduling continues",
            }
        result = self.run(create_initial_tasks=False)
        result["recovered_tasks"] = recovered_tasks
        result["ingested_reattach_results"] = ingested_results
        result["supervisor_reattach_gate"] = reattach_plan
        return result

    def _read_previous_session_metadata(self) -> dict[str, Any]:
        try:
            return self.store.get_session_metadata(self.paths.session_id)
        except (OSError, sqlite3.Error, RuntimeError, FileNotFoundError, AttributeError, NameError):
            return {}

    def _session_metadata(self, previous: dict[str, Any] | None = None) -> dict[str, Any]:
        previous = dict(previous or {})
        config_metadata = dict(self.config.metadata or {})
        task_no = str(self.config.task_no or config_metadata.get("task_no") or previous.get("task_no") or "").strip()
        supervisor_domain_id = str(config_metadata.get("supervisor_domain_id") or previous.get("supervisor_domain_id") or (f"sup-{task_no}" if task_no else "sup-unknown"))
        broker_domain_id = str(config_metadata.get("broker_domain_id") or previous.get("broker_domain_id") or (f"broker-{task_no}" if task_no else "broker-unknown"))
        previous_process_ids = [str(item) for item in (previous.get("previous_supervisor_process_ids") or []) if str(item)]
        old_process_id = previous.get("new_supervisor_process_id") or previous.get("active_supervisor_process_id")
        if old_process_id and str(old_process_id) not in previous_process_ids:
            previous_process_ids.append(str(old_process_id))
        generation = int(previous.get("active_supervisor_generation") or 0) + 1
        task_context_root = str(config_metadata.get("task_context_root") or previous.get("task_context_root") or "")
        broker_root = str(config_metadata.get("broker_root") or previous.get("broker_root") or (Path(task_context_root) / "broker" if task_context_root else ""))
        codexmgr_db = str(config_metadata.get("codexmgr_db") or previous.get("codexmgr_db") or "")
        worker_output_roots = list(previous.get("worker_output_roots") or [])
        worker_output = str(self.paths.worker_outputs_dir)
        if worker_output not in worker_output_roots:
            worker_output_roots.append(worker_output)
        metadata = {
            **config_metadata,
            "config": self.config.to_dict(),
            "paths": self.paths.to_dict(),
            "task_no": task_no,
            "supervisor_domain_id": supervisor_domain_id,
            "broker_domain_id": broker_domain_id,
            "active_session_id": self.paths.session_id,
            "session_root": str(self.paths.session_root),
            "session_dir": str(self.paths.session_dir),
            "broker_root": broker_root,
            "codexmgr_db": codexmgr_db,
            "worker_output_roots": worker_output_roots,
            "active_supervisor_generation": generation,
            "previous_supervisor_process_ids": previous_process_ids,
            "old_supervisor_process_id": old_process_id,
            "new_supervisor_process_id": os.getpid(),
        }
        return metadata

    def _build_supervisor_reattach_plan(self) -> dict[str, Any]:
        previous = self._read_previous_session_metadata()
        tasks: list[dict[str, Any]] = []
        runtimes: list[dict[str, Any]] = []
        if self.paths.sqlite_path.exists():
            try:
                snapshot = self.store.get_session_snapshot()
                tasks = list(snapshot.get("tasks") or [])
                runtimes = list(snapshot.get("runtimes") or [])
            except (OSError, sqlite3.Error, RuntimeError):
                tasks = []
                runtimes = []
        old_pid = previous.get("new_supervisor_process_id") or previous.get("active_supervisor_process_id")
        return build_supervisor_reattach_plan(
            task_no=self.config.task_no or previous.get("task_no"),
            paths=self.paths,
            session_metadata=previous,
            tasks=tasks,
            runtimes=runtimes,
            old_supervisor_process_id=old_pid,
            new_supervisor_process_id=os.getpid(),
            broker_root=previous.get("broker_root"),
            codexmgr_db=previous.get("codexmgr_db"),
            worker_output_roots=previous.get("worker_output_roots") or [],
            stale_after_seconds=self.config.stale_after_seconds,
            stale_grace_seconds=max(float(self.config.worker_result_wait_timeout_seconds), float(self.config.stale_after_seconds) * 4),
            allow_reassign=False,
        )

    def _ingest_reattach_results(self, reattach_plan: dict[str, Any]) -> list[dict[str, Any]]:
        ingested: list[dict[str, Any]] = []
        for item in reattach_plan.get("tasks", []):
            if item.get("reattach_decision") != "ingest_result_now":
                continue
            task_id = str(item.get("task_id") or "")
            runtime_id = str(item.get("assigned_runtime_id") or item.get("assigned_agent") or "")
            if not task_id or not runtime_id:
                continue
            task = self.store.get_task(task_id)
            if task is None:
                continue
            result = self.evidence.ingest_worker_output(task_id, runtime_id)
            self._apply_worker_result(task, runtime_id, result)
            ingested.append({"task_id": task_id, "runtime_id": runtime_id, "status": result.status})
        return ingested

    def _requires_manual_reattach_decision(self, reattach_plan: dict[str, Any]) -> bool:
        if not reattach_plan.get("tasks"):
            return False
        decisions = {str(item.get("reattach_decision") or "") for item in reattach_plan.get("tasks", [])}
        decisions.discard("ingest_result_now")
        if not decisions:
            return False
        return any(
            decision in {
                "keep_assigned_and_wait",
                "ask_worker_to_reheartbeat",
                "manual_attach_required",
                "reassign_after_user_confirmation",
                "mark_blocked",
            }
            for decision in decisions
        )

    def _reattach_status(self, reattach_plan: dict[str, Any]) -> str:
        decision = str(reattach_plan.get("reattach_decision") or "")
        if decision == "keep_assigned_and_wait":
            return "waiting_worker_result"
        if decision == "reassign_after_user_confirmation":
            return "needs_user_decision"
        if decision in {"manual_attach_required", "ask_worker_to_reheartbeat"}:
            return "reattach-required"
        if decision == "mark_blocked":
            return "blocked"
        return "reattach-required"

    def create_initial_tasks(self) -> list[Task]:
        tasks: list[Task] = []
        for task in TaskGraphBuilder(self.config).build_initial_tasks():
            self.task_queue.add_task(task)
            tasks.append(task)
        return tasks

    def register_default_workers(self) -> list[Runtime]:
        worker_count = max(1, self.config.max_workers)
        runtimes = [runtime_from_worker(index, str(self.repo_root), provider=self.config.worker_adapter) for index in range(1, worker_count + 1)]
        if worker_count < 5:
            fallback = runtimes[-1]
            fallback.role = "general"
            fallback.capabilities = ["planning", "investigation", "implementation", "verification", "docs", "recovery", "repo-analysis", "code-edit", "pytest", "evidence"]
            fallback.metadata["fallback_general_worker"] = True
        for runtime in runtimes:
            self.registry.register_runtime(runtime)
        return runtimes

    def _run_loop(self, adapter: WorkerAdapter) -> None:
        active: dict[Future[TaskResult], tuple[Task, Runtime, ChangeSnapshot]] = {}
        waiting_since: dict[str, float] = {}
        with ThreadPoolExecutor(max_workers=max(1, self.config.max_workers)) as pool:
            while True:
                self.recovery.recover_stale_runtimes(self.config.stale_after_seconds)
                assigned_any = self._assign_ready_tasks(pool, adapter, active)
                if not active:
                    if self._poll_waiting_worker_results():
                        waiting_since.clear()
                        continue
                    snapshot = self.task_queue.snapshot()
                    if self._should_continue_managing_waiting_workers(waiting_since):
                        time.sleep(max(0.05, float(self.config.worker_result_poll_interval_seconds)))
                        continue
                    if not snapshot["counts"].get(TaskStatus.PENDING.value) and not snapshot["counts"].get(TaskStatus.FAILED_RECOVERABLE.value):
                        break
                    if not assigned_any:
                        break
                done, _ = wait(set(active.keys()), timeout=0.1, return_when=FIRST_COMPLETED) if active else (set(), set())
                for future in done:
                    task, runtime, before = active.pop(future)
                    self._ingest_finished_future(future, task, runtime, before)
        self.store.checkpoint()

    def _assign_ready_tasks(
        self,
        pool: ThreadPoolExecutor,
        adapter: WorkerAdapter,
        active: dict[Future[TaskResult], tuple[Task, Runtime, ChangeSnapshot]],
    ) -> bool:
        assigned_any = False
        busy_runtime_ids = {runtime.runtime_id for _, runtime, _before in active.values()}
        completed_task_ids = self.task_queue.completed_task_ids()
        for runtime in self.registry.list_runtimes():
            if runtime.runtime_id in busy_runtime_ids or runtime.current_task_id:
                continue
            if runtime.status.value != "idle":
                continue
            task = self.task_queue.claim_next(runtime, completed_task_ids=completed_task_ids)
            if task is None:
                continue
            violations = self.guardrails.validate_task(task)
            if violations:
                self.task_queue.mark_failed(task.task_id, recoverable=False, reason=f"guardrail violations: {[item.to_dict() for item in violations]}")
                self.registry.mark_idle(runtime.runtime_id)
                continue
            self.task_queue.mark_running(task.task_id, runtime.runtime_id)
            self.registry.mark_running(runtime.runtime_id, task.task_id)
            context = self.context.assemble_for_task(task, runtime, self.store.get_session_snapshot())
            output_dir = self.paths.worker_output_dir(task.task_id, runtime.runtime_id)
            self.context.write_prompt_bundle(output_dir, task, runtime, context)
            before = self.change_detector.snapshot()
            future = pool.submit(adapter.run_task, task, runtime, context["prompt"], self.paths, self.config)
            active[future] = (task, runtime, before)
            assigned_any = True
        return assigned_any

    def _ingest_finished_future(self, future: Future[TaskResult], task: Task, runtime: Runtime, before: ChangeSnapshot | None = None) -> None:
        try:
            future.result(timeout=0)
            after = self.change_detector.snapshot()
            detected = self.change_detector.changed_between(before, after) if before else []
            result = self.evidence.ingest_worker_output(task.task_id, runtime.runtime_id, detected_changed_files=detected)
        except Exception as exc:  # noqa: BLE001 - convert worker crash to recoverable task failure.
            self.task_queue.mark_failed(task.task_id, recoverable=True, reason=f"worker exception: {type(exc).__name__}: {exc}")
            self.registry.mark_idle(runtime.runtime_id)
            return
        self._apply_worker_result(task, runtime.runtime_id, result)

    def _apply_worker_result(self, task: Task, runtime_id: str, result: TaskResult) -> None:
        violations = self.guardrails.validate_changed_files(task, result.changed_files)
        if violations:
            self.task_queue.mark_failed(task.task_id, recoverable=False, reason=f"changed file guardrail violations: {[item.to_dict() for item in violations]}")
        elif result.status == "done":
            self.task_queue.mark_done(task.task_id)
        elif result.status in {"waiting_worker_result", "manual_launch_required"} or result.metadata.get("reason") == "manual_launch_required":
            self.task_queue.mark_waiting_worker_result(
                task.task_id,
                reason=result.summary,
                metadata_update={
                    "worker_spawn_status": "manual-launch-required",
                    "launch_manifest": result.metadata.get("launch_manifest"),
                    "runtime_id": runtime_id,
                },
            )
        elif result.status == "blocked":
            self.task_queue.mark_blocked(task.task_id, reason=result.summary, metadata_update={"blocker": result.metadata.get("reason", "worker_blocked")})
        else:
            failed = self.task_queue.mark_failed(task.task_id, recoverable=True, reason=result.summary)
            if failed.status == TaskStatus.FAILED_RECOVERABLE:
                self.task_queue.requeue_recoverable(task.task_id, reason=result.summary)
        try:
            self.registry.mark_idle(runtime_id)
        except KeyError:
            pass

    def _poll_waiting_worker_results(self) -> bool:
        completed_any = False
        for task in self.task_queue.list_by_status(TaskStatus.WAITING_WORKER_RESULT):
            pointer = self._waiting_result_pointer(task)
            if pointer is None:
                continue
            runtime_id, result_path = pointer
            if not result_path.exists():
                continue
            try:
                payload = json.loads(result_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                if self._task_has_live_worker_process(task):
                    continue
                payload = {"status": "failed"}
            status = str(payload.get("status") or "")
            if status in {"waiting_worker_result", "manual_launch_required"}:
                continue
            result = self.evidence.ingest_worker_output(task.task_id, runtime_id)
            self._apply_worker_result(task, runtime_id, result)
            completed_any = True
        return completed_any

    def _should_continue_managing_waiting_workers(self, waiting_since: dict[str, float]) -> bool:
        waiting_tasks = self.task_queue.list_by_status(TaskStatus.WAITING_WORKER_RESULT)
        if not waiting_tasks:
            waiting_since.clear()
            return False
        now = time.monotonic()
        live_worker = False
        for task in waiting_tasks:
            waiting_since.setdefault(task.task_id, now)
            if self._task_has_live_worker_process(task):
                live_worker = True
        if live_worker:
            return True
        timeout = float(self.config.worker_result_wait_timeout_seconds)
        if timeout <= 0:
            return False
        return any(now - waiting_since.get(task.task_id, now) < timeout for task in waiting_tasks)

    def _waiting_result_pointer(self, task: Task) -> tuple[str, Path] | None:
        manifest_path = task.metadata.get("launch_manifest")
        if manifest_path:
            try:
                manifest = json.loads(Path(str(manifest_path)).read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                manifest = {}
            runtime_id = str(manifest.get("runtime_id") or task.metadata.get("runtime_id") or "")
            result_path = manifest.get("result_json_path")
            if runtime_id and result_path:
                return runtime_id, Path(str(result_path))
        worker_root = self.paths.worker_outputs_dir / task.task_id
        for result_path in sorted(worker_root.glob("*/result.json")):
            runtime_id = result_path.parent.name
            if runtime_id:
                return runtime_id, result_path
        return None

    def _task_has_live_worker_process(self, task: Task) -> bool:
        for pid in self._worker_pids(task):
            if pid > 0 and self._pid_alive(pid):
                return True
        return False

    def _worker_pids(self, task: Task) -> list[int]:
        values: list[Any] = []
        for key in (
            "pid",
            "worker_pid",
            "worker_process_pid",
            "external_worker_pid",
            "worker_pids",
            "worker_process_pids",
            "external_worker_pids",
        ):
            if key in task.metadata:
                values.append(task.metadata[key])
        manifest_path = task.metadata.get("launch_manifest")
        if manifest_path:
            try:
                manifest = json.loads(Path(str(manifest_path)).read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                manifest = {}
            for key in ("pid", "worker_pid", "worker_process_pid", "worker_pids", "worker_process_pids"):
                if key in manifest:
                    values.append(manifest[key])
        pids: list[int] = []
        for value in values:
            iterable = value if isinstance(value, (list, tuple)) else [value]
            for item in iterable:
                try:
                    pids.append(int(item))
                except (TypeError, ValueError):
                    continue
        return pids

    def _pid_alive(self, pid: int) -> bool:
        return pid_alive(pid)

    def _adapter(self) -> WorkerAdapter:
        if self.config.worker_adapter in {"codex", "prompt"}:
            return CodexWorkerAdapter()
        return MockWorkerAdapter()

    def _all_tasks_done(self, snapshot: dict[str, Any]) -> bool:
        tasks = snapshot.get("tasks", [])
        return bool(tasks) and all(task.get("status") == TaskStatus.DONE.value for task in tasks)

    def _final_validation(self, snapshot: dict[str, Any]) -> list[dict[str, Any]]:
        return self.verification.run_commands(self.config.validation_commands)

    def _can_mark_success(self, snapshot: dict[str, Any], validation_commands: list[dict[str, Any]]) -> bool:
        return final_status_from(snapshot, validation_commands) == "success" and self.paths.evidence_index_path.exists()

    def _incomplete_status(self, snapshot: dict[str, Any]) -> str:
        statuses = {task.get("status") for task in snapshot.get("tasks", [])}
        if TaskStatus.WAITING_WORKER_RESULT.value in statuses:
            return "waiting_worker_result"
        if TaskStatus.BLOCKED.value in statuses:
            return "blocked"
        return "incomplete"
