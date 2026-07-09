"""Text dashboard rendering for supervisor status."""

from __future__ import annotations

from collections import Counter
from typing import Any

from .models import TaskStatus
from .paths import SupervisorPaths
from .session_summary import completion_percent


class Dashboard:
    def __init__(self, paths: SupervisorPaths):
        self.paths = paths

    def render_status(self, snapshot: dict[str, Any], final: bool = False) -> str:
        tasks = snapshot.get("tasks", [])
        runtimes = snapshot.get("runtimes", [])
        task_counts = Counter(task.get("status") for task in tasks)
        status = "success" if final and task_counts.get(TaskStatus.DONE.value, 0) == len(tasks) and tasks else "not final"
        lines = [
            f"Session: {self.paths.session_id}",
            f"Progress: {completion_percent(snapshot, final=final)}% {status}",
            "",
            "Runtimes:",
        ]
        if runtimes:
            lines.append("Process | Task Progress | Current Progress")
            lines.append("--- | --- | ---")
            for runtime in runtimes:
                metadata = runtime.get("metadata") or {}
                process_no = metadata.get("process_no", runtime.get("runtime_id"))
                task_progress = metadata.get("task_progress", "0%")
                current_progress = metadata.get("current_progress", runtime.get("current_task_id") or "idle")
                lines.append(
                    f"{process_no} ({runtime.get('status')}) | {task_progress} | {current_progress}"
                )
        else:
            lines.append("(none)")
        lines.extend(["", "Tasks:"])
        if tasks:
            for task in tasks:
                lines.append(f"[{str(task.get('status')).upper():<18}] {task.get('task_id')} {task.get('title')}")
        else:
            lines.append("(none)")
        stale = [runtime for runtime in runtimes if runtime.get("status") == "stale"]
        lines.extend(
            [
                "",
                "Summary:",
                f"tasks_by_status: {dict(task_counts)}",
                f"running_tasks: {[task.get('task_id') for task in tasks if task.get('status') == TaskStatus.RUNNING.value]}",
                f"stale_workers: {[runtime.get('runtime_id') for runtime in stale]}",
                "",
                "Evidence:",
                str(self.paths.evidence_dir),
                "Final report:",
                str(self.paths.final_report_path),
            ]
        )
        return "\n".join(lines) + "\n"
