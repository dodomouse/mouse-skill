"""Deterministic mock worker adapter for tests and dry-runs."""

from __future__ import annotations

import json
import time
from pathlib import Path

from ..config import SupervisorConfig
from ..models import Runtime, Task, TaskResult, utc_now_iso
from ..paths import SupervisorPaths
from ..worker_protocol import write_assignment, write_worker_launch_prompt
from .base import WorkerAdapter


class MockWorkerAdapter(WorkerAdapter):
    def run_task(
        self,
        task: Task,
        runtime: Runtime,
        prompt: str,
        paths: SupervisorPaths,
        config: SupervisorConfig,
    ) -> TaskResult:
        started = time.monotonic()
        started_at = utc_now_iso()
        output_dir = paths.worker_output_dir(task.task_id, runtime.runtime_id)
        output_dir.mkdir(parents=True, exist_ok=True)
        assignment = write_assignment(task, runtime, paths, config.validation_commands)
        write_worker_launch_prompt(assignment, prompt)
        (output_dir / "stdout.log").write_text(f"mock worker {runtime.runtime_id} started {task.task_id}\n", encoding="utf-8")
        (output_dir / "stderr.log").write_text("", encoding="utf-8")
        (output_dir / "commands.log").write_text("mock verification: pass\n", encoding="utf-8")
        (output_dir / "verification.log").write_text("mock verification completed\n", encoding="utf-8")
        delay = float(task.metadata.get("mock_delay_seconds", 0.01))
        if delay:
            time.sleep(delay)
        write_file = task.metadata.get("mock_write_file")
        if write_file:
            target = Path(runtime.workspace_path) / str(write_file)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(str(task.metadata.get("mock_write_content") or "mock change\n"), encoding="utf-8")
        status = str(task.metadata.get("mock_status") or "done")
        if status not in {"done", "failed", "blocked", "waiting_worker_result", "manual_launch_required"}:
            status = "failed"
        result = TaskResult(
            task_id=task.task_id,
            runtime_id=runtime.runtime_id,
            status=status,
            summary=f"Mock worker completed {task.title}" if status == "done" else f"Mock worker reported {status}",
            changed_files=list(task.metadata.get("mock_changed_files") or []),
            commands=[{"cmd": "mock verification", "status": "pass" if status == "done" else "fail", "log": str(output_dir / "verification.log")}],
            evidence=[{"kind": "log", "path": str(output_dir / "stdout.log"), "status": status}],
            errors=[] if status == "done" else [f"mock {status}"],
            started_at=started_at,
            finished_at=utc_now_iso(),
            duration_seconds=time.monotonic() - started,
            assignment_id=assignment.assignment_id,
            session_id=assignment.session_id,
            sub_agent_evidence=list(task.metadata.get("mock_sub_agent_evidence") or []),
        )
        (output_dir / "result.json").write_text(json.dumps(result.to_dict(), ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return result
