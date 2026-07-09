"""Worker context assembly for supervisor tasks."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .guardrails import GuardrailEngine
from .models import Runtime, Task, TaskStatus


MAX_SECTION_CHARS = 2400


def _read_excerpt(path: Path, limit: int = MAX_SECTION_CHARS) -> str:
    text = path.read_text(encoding="utf-8", errors="replace")
    if len(text) <= limit:
        return text
    return text[:limit] + "\n...[truncated]\n"


class ContextAssembler:
    def __init__(self, repo_root: Path, guardrails: GuardrailEngine | None = None):
        self.repo_root = repo_root.resolve()
        self.guardrails = guardrails or GuardrailEngine()

    def assemble_for_task(self, task: Task, runtime: Runtime, session_snapshot: dict[str, Any] | None = None) -> dict[str, Any]:
        project_rules = self.load_project_rules()
        skill_context = self.load_skills()
        prior_results = self.summarize_prior_results(session_snapshot or {})
        context_summary = "\n\n".join(
            [
                "## Session Summary",
                prior_results or "No completed prior task results.",
                "## Project Rules",
                project_rules,
                "## Skill Context",
                skill_context,
            ]
        )
        prompt = self.render_worker_prompt(task, runtime, context_summary)
        return {
            "task": task.to_dict(),
            "runtime": runtime.to_dict(),
            "context_summary": context_summary,
            "prompt": prompt,
        }

    def load_project_rules(self) -> str:
        files = [
            self.repo_root / "AGENTS.md",
            self.repo_root / "README.md",
            self.repo_root / "wuyong-task-wizard" / "README.md",
            self.repo_root / "wuyong-task-wizard" / "SKILL.md",
        ]
        sections: list[str] = []
        for path in files:
            if path.exists():
                sections.append(f"### {path.relative_to(self.repo_root).as_posix()}\n{_read_excerpt(path)}")
            else:
                sections.append(f"### {path.relative_to(self.repo_root).as_posix()}\nmissing")
        metadata_files = [self.repo_root / "pyproject.toml", self.repo_root / "setup.cfg", self.repo_root / "setup.py"]
        present = [path for path in metadata_files if path.exists()]
        if present:
            for path in present:
                sections.append(f"### {path.name}\n{_read_excerpt(path, 1200)}")
        else:
            sections.append("### package metadata\nNo pyproject.toml/setup.cfg/setup.py found.")
        return "\n\n".join(sections)

    def load_skills(self) -> str:
        skill_paths = [
            self.repo_root / "wuyong-task-wizard" / "internal-modules" / "wuyong-habit-lite" / "MODULE.md",
            self.repo_root / "wuyong-task-wizard" / "internal-modules" / "wuyong-habit-full" / "MODULE.md",
            self.repo_root / "wuyong-task-wizard" / "internal-modules" / "wuyong-task-context" / "MODULE.md",
            self.repo_root / "wuyong-task-wizard" / "internal-modules" / "wuyong-task-playdown" / "MODULE.md",
            self.repo_root / "wuyong-task-wizard" / "internal-modules" / "wuyong-operation-guardrails" / "MODULE.md",
            self.repo_root / "wuyong-task-wizard" / "internal-modules" / "wuyong-evidence-guardian" / "MODULE.md",
        ]
        sections: list[str] = []
        for path in skill_paths:
            label = path.relative_to(self.repo_root).as_posix()
            if path.exists():
                sections.append(f"### {label}\n{_read_excerpt(path, 1600)}")
            else:
                sections.append(f"### {label}\nmissing")
        return "\n\n".join(sections)

    def summarize_prior_results(self, session_snapshot: dict[str, Any]) -> str:
        results = session_snapshot.get("task_results") or []
        if not results:
            return ""
        lines = []
        for result in results[-10:]:
            lines.append(f"- {result.get('task_id')}: {result.get('status')} - {result.get('summary')}")
        blocked = [
            task
            for task in session_snapshot.get("tasks", [])
            if task.get("status") in {TaskStatus.BLOCKED.value, TaskStatus.FAILED_RECOVERABLE.value, TaskStatus.FAILED_FINAL.value}
        ]
        if blocked:
            lines.append("\nBlocked / failed tasks:")
            for task in blocked[-10:]:
                lines.append(f"- {task.get('task_id')}: {task.get('status')} - {task.get('title')}")
        return "\n".join(lines)

    def render_worker_prompt(self, task: Task, runtime: Runtime, context_summary: str) -> str:
        return f"""你是一个 Codex Worker，由本地 Supervisor 调度。

你只能完成当前 task，不要擅自扩大范围。

Task:
- task_id: {task.task_id}
- runtime_id: {runtime.runtime_id}
- role: {task.role}
- title: {task.title}

Allowed paths:
{self._bullet(task.allowed_paths)}

Forbidden paths:
{self._bullet(task.forbidden_paths)}

Success criteria:
{self._bullet(task.success_criteria)}

Context:
{context_summary}

{self.guardrails.render_prompt_constraints(task)}

Output result.json schema:
{{
  "assignment_id": "from assignment.json",
  "session_id": "from assignment.json",
  "task_id": "{task.task_id}",
  "runtime_id": "{runtime.runtime_id}",
  "status": "done | failed | blocked",
  "summary": "...",
  "changed_files": [],
  "commands": [
    {{
      "cmd": "...",
      "status": "pass | fail | skipped",
      "log": "..."
    }}
  ],
  "evidence": [],
  "errors": [],
  "task_execution_status": "done | failed | blocked",
  "phase_report": "...",
  "verification_result": "pass | fail | skipped",
  "artifacts": [],
  "evidence_manifest": [],
  "blockers": [],
  "sub_agent_evidence": [],
  "started_at": "ISO-8601 timestamp",
  "finished_at": "ISO-8601 timestamp",
  "duration_seconds": 0,
  "metadata": {{}},
  "worker_exit": "exiting after writing result.json"
}}

Return only task-local evidence. Do not write SQLite. Do not write JSON, JSONL, logs, screenshots or raw evidence under codex_context.
Do not commit, push, open PRs, create worktrees, or bypass Supervisor/Broker/Policy/Verification gates.
If you use task-local sub-agents, include sub_agent_evidence in result.json and keep them inside this task boundary.
If the supervisor process disappears, do not stop the task; keep writing heartbeat metadata and write the final result to the assigned result_json_path.
Exit promptly after writing result.json and task-local evidence.
"""

    def write_prompt_bundle(self, output_dir: Path, task: Task, runtime: Runtime, context: dict[str, Any]) -> Path:
        output_dir.mkdir(parents=True, exist_ok=True)
        prompt_path = output_dir / "prompt.md"
        prompt_path.write_text(context["prompt"], encoding="utf-8")
        (output_dir / "context-summary.md").write_text(context["context_summary"], encoding="utf-8")
        (output_dir / "task.json").write_text(json.dumps(task.to_dict(), ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return prompt_path

    def _bullet(self, items: list[str]) -> str:
        if not items:
            return "- none"
        return "\n".join(f"- {item}" for item in items)
