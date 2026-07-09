"""Prompt-file-first Codex worker adapter."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

from ..config import SupervisorConfig
from ..models import Runtime, Task, TaskResult, utc_now_iso
from ..paths import SupervisorPaths
from ..worker_protocol import write_assignment, write_worker_launch_prompt
from .base import WorkerAdapter


FORBIDDEN_CODEX_ARGS = ("--dangerously-bypass", "git push", "git commit", "git reset", "git clean", "rm -rf")


class CodexWorkerAdapter(WorkerAdapter):
    """Codex adapter.

    Default mode is prompt-only. Subprocess execution is opt-in through
    SupervisorConfig.allow_codex_subprocess and still writes prompt/result files
    under worker_outputs.
    """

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
        prompt_path = write_worker_launch_prompt(assignment, prompt)
        stdout_path = output_dir / "stdout.log"
        stderr_path = output_dir / "stderr.log"
        commands_path = output_dir / "commands.log"
        executable = shutil.which(config.codex_executable)
        result_path = output_dir / "result.json"
        supervised_subprocess_blocked = (
            os.environ.get("YONGCODEX_SUPERVISED") == "1"
            and config.allow_codex_subprocess
            and not config.dry_run
        )
        if config.dry_run or not config.allow_codex_subprocess or not executable or supervised_subprocess_blocked:
            summary = "Codex prompt generated; manual OS-level worker launch is required."
            reason = "manual_launch_required"
            if supervised_subprocess_blocked:
                summary = "Codex subprocess blocked because YONGCODEX_SUPERVISED=1 owns child process lifecycle."
                reason = "supervised_guard_blocked_nested_codex_subprocess"
            launch_manifest = {
                "task_id": task.task_id,
                "task_no": assignment.task_no,
                "supervisor_domain_id": assignment.supervisor_domain_id,
                "broker_domain_id": assignment.broker_domain_id,
                "task_context_root": assignment.task_context_root,
                "broker_root": assignment.broker_root,
                "codexmgr_db": assignment.codexmgr_db,
                "runtime_id": runtime.runtime_id,
                "agent_no": assignment.agent_no,
                "status": "manual-launch-required",
                "assignment_id": assignment.assignment_id,
                "session_id": assignment.session_id,
                "prompt_path": assignment.prompt_path,
                "assignment_json_path": assignment.assignment_json_path,
                "result_json_path": assignment.result_json_path,
                "heartbeat_jsonl_path": assignment.heartbeat_jsonl_path,
                "heartbeat_command": assignment.heartbeat_command,
                "evidence_dir": assignment.evidence_dir,
                "session_root": assignment.session_root,
                "session_dir": assignment.session_dir,
                "worker_output_dir": assignment.worker_output_dir,
                "context_summary_path": assignment.context_summary_path,
                "task_json_path": assignment.task_json_path,
                "launch_manifest_path": assignment.launch_manifest_path,
                "reattach_command": assignment.reattach_command,
                "reattach_instructions": assignment.reattach_instructions,
                "allowed_paths": task.allowed_paths,
                "forbidden_paths": task.forbidden_paths,
                "depends_on": assignment.depends_on,
                "exit_policy": "one-shot-exit-after-result",
                "supervised_guard": "blocked_nested_codex_subprocess" if supervised_subprocess_blocked else "",
            }
            (output_dir / "launch_manifest.json").write_text(json.dumps(launch_manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            result = TaskResult(
                task_id=task.task_id,
                runtime_id=runtime.runtime_id,
                status="waiting_worker_result",
                summary=summary,
                changed_files=[],
                commands=[{"cmd": "codex prompt-file", "status": "skipped", "log": str(prompt_path)}],
                evidence=[{"kind": "prompt", "path": str(prompt_path), "status": "manual-launch-required"}],
                errors=(
                    ["codex subprocess disabled while YONGCODEX_SUPERVISED=1"]
                    if supervised_subprocess_blocked
                    else ([] if executable else [f"codex executable not found: {config.codex_executable}"])
                ),
                started_at=started_at,
                finished_at=utc_now_iso(),
                duration_seconds=time.monotonic() - started,
                metadata={"reason": reason, "launch_manifest": str(output_dir / "launch_manifest.json")},
                assignment_id=assignment.assignment_id,
                session_id=assignment.session_id,
                sub_agent_evidence=[],
            )
            stdout_path.write_text(summary + "\n", encoding="utf-8")
            stderr_path.write_text("", encoding="utf-8")
            commands_path.write_text("codex prompt-file: skipped\n", encoding="utf-8")
            result_path.write_text(json.dumps(result.to_dict(), ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            return result

        extra = " ".join(config.codex_extra_args).lower()
        forbidden = next((item for item in FORBIDDEN_CODEX_ARGS if item in extra), None)
        if forbidden:
            raise ValueError(f"forbidden codex extra arg fragment: {forbidden}")
        command = [executable, *config.codex_extra_args]
        commands_path.write_text(" ".join(command) + "\n", encoding="utf-8")
        child_env = os.environ.copy()
        if assignment.task_context_root:
            child_env["TASK_CONTEXT_ROOT"] = assignment.task_context_root
            child_env["WUYONG_TASK_CONTEXT_ROOT"] = assignment.task_context_root
        with stdout_path.open("w", encoding="utf-8") as stdout, stderr_path.open("w", encoding="utf-8") as stderr:
            completed = subprocess.run(
                command,
                cwd=Path(runtime.workspace_path),
                env=child_env,
                input=prompt,
                text=True,
                encoding="utf-8",
                errors="replace",
                stdout=stdout,
                stderr=stderr,
                timeout=config.task_timeout_seconds,
                check=False,
            )
        if result_path.exists():
            return TaskResult.from_dict(json.loads(result_path.read_text(encoding="utf-8")))
        result = TaskResult(
            task_id=task.task_id,
            runtime_id=runtime.runtime_id,
            status="failed",
            summary=f"codex subprocess exited with {completed.returncode} but did not write result.json",
            changed_files=[],
            commands=[{"cmd": " ".join(command), "status": "pass" if completed.returncode == 0 else "fail", "log": str(stdout_path)}],
            evidence=[{"kind": "stdout", "path": str(stdout_path), "status": "failed"}, {"kind": "stderr", "path": str(stderr_path), "status": "failed"}],
            errors=[f"missing result.json; returncode={completed.returncode}"],
            started_at=started_at,
            finished_at=utc_now_iso(),
            duration_seconds=time.monotonic() - started,
            metadata={"reason": "missing_result_json", "returncode": completed.returncode},
            assignment_id=assignment.assignment_id,
            session_id=assignment.session_id,
            sub_agent_evidence=[],
        )
        result_path.write_text(json.dumps(result.to_dict(), ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return result
