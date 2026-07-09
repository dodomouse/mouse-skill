"""Final Markdown report generation."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .dashboard import completion_percent
from .paths import BEIJING_TZ, SupervisorPaths


class ReportWriter:
    def __init__(self, paths: SupervisorPaths):
        self.paths = paths

    def write_final_report(
        self,
        snapshot: dict[str, Any],
        started_at: str,
        finished_at: str,
        final_status: str,
        validation_commands: list[dict[str, Any]],
        skipped: list[str] | None = None,
    ) -> str:
        started = datetime.fromisoformat(started_at)
        finished = datetime.fromisoformat(finished_at)
        duration = max(0.0, (finished - started).total_seconds())
        beijing_time = finished.astimezone(BEIJING_TZ).strftime("%Y-%m-%d %H:%M:%S %Z")
        all_done = final_status == "success"
        percent = completion_percent(snapshot, final=all_done)
        if not all_done and percent >= 100:
            percent = 99
        changed_files = sorted(
            {
                path
                for result in snapshot.get("task_results", [])
                for path in (result.get("changed_files") or [])
            }
        )
        lines = [
            "# Supervisor Control Plane Final Report",
            "",
            f"- session_id: `{self.paths.session_id}`",
            f"- started_at: `{started_at}`",
            f"- finished_at: `{finished_at}`",
            f"- total_duration_seconds: `{duration:.2f}`",
            f"- beijing_time: `{beijing_time}`",
            f"- final_status: `{final_status}`",
            f"- completion_percent: `{percent}%`",
            "",
            "## Verification Gate",
            f"- completion_decision: `{'pass' if all_done else 'not-pass'}`",
            f"- verification_gate_status: `{'passed' if all_done else 'blocked'}`",
            "- acceptance_matrix:",
        ]
        for command in validation_commands:
            lines.append(
                f"  - `{command.get('cmd')}`: {command.get('status')} - {command.get('summary', '')}; "
                f"returncode={command.get('returncode')}; stdout={command.get('stdout_log', '')}; stderr={command.get('stderr_log', '')}"
            )
        if not validation_commands:
            lines.append("  - `not-run`: skipped - no verification command recorded")
        lines.extend(
            [
                "",
                "## Tasks",
            ]
        )
        for task in snapshot.get("tasks", []):
            lines.append(f"- `{task.get('task_id')}` {task.get('status')}: {task.get('title')}")
        lines.extend(["", "## Task Results"])
        results = snapshot.get("task_results", [])
        if results:
            for result in results:
                lines.append(
                    f"- `{result.get('task_id')}` {result.get('status')} runtime={result.get('runtime_id')}: "
                    f"{result.get('summary')}"
                )
        else:
            lines.append("- No worker results recorded.")
        lines.extend(["", "## Dependency Graph"])
        for task in snapshot.get("tasks", []):
            metadata = task.get("metadata") or {}
            depends = metadata.get("depends_on") or []
            if isinstance(depends, str):
                depends = [depends] if depends else []
            lines.append(
                f"- `{task.get('task_id')}` kind={metadata.get('task_kind') or task.get('role')} "
                f"wave={metadata.get('wave')} depends_on={depends or ['none']} gate={metadata.get('gate') or 'none'}"
            )
        lines.extend(["", "## Workers / Runtimes"])
        for runtime in snapshot.get("runtimes", []):
            lines.append(
                f"- `{runtime.get('runtime_id')}` {runtime.get('provider')} {runtime.get('role')} {runtime.get('status')} current_task={runtime.get('current_task_id')}"
            )
        lines.extend(["", "## Changed Files"])
        if changed_files:
            lines.extend(f"- `{path}`" for path in changed_files)
        else:
            lines.append("- None reported by workers.")
        lines.extend(["", "## Verification Commands"])
        for command in validation_commands:
            lines.append(
                f"- `{command.get('cmd')}`: {command.get('status')} - {command.get('summary', '')}; "
                f"returncode={command.get('returncode')}; stdout_log=`{command.get('stdout_log', '')}`; stderr_log=`{command.get('stderr_log', '')}`"
            )
        lines.extend(["", "## Evidence Index", f"- `{self.paths.evidence_index_path}`", ""])
        for item in snapshot.get("evidence", []):
            lines.append(f"- `{item.get('task_id')}` {item.get('status')}: `{item.get('path')}`")
        lines.extend(["", "## Failed / Skipped"])
        if skipped:
            lines.extend(f"- {item}" for item in skipped)
        else:
            failed = [task for task in snapshot.get("tasks", []) if task.get("status") not in {"done"}]
            if failed:
                for task in failed:
                    lines.append(f"- `{task.get('task_id')}` {task.get('status')}: {task.get('title')}")
            else:
                lines.append("- None.")
        lines.extend(["", "## Next Steps"])
        if all_done:
            lines.append("- No follow-up required for the mock dry-run control plane session.")
        else:
            lines.append("- Resume the session and resolve failed or blocked tasks before claiming completion.")
            waiting = [task for task in snapshot.get("tasks", []) if task.get("status") == "waiting_worker_result"]
            if waiting:
                lines.append("- manual-launch-required: worker prompt was generated and the session is waiting for an OS-level worker result.")
        self.paths.final_report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return str(self.paths.final_report_path)
