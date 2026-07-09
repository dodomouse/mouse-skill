"""Task graph builder and dependency helpers for supervisor sessions."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .config import SupervisorConfig
from .models import Task, TaskStatus, utc_now_iso


REQUIRED_DRY_RUN_ROLES = (
    ("planning", "Plan supervisor work and boundaries"),
    ("investigation", "Inspect repository context and constraints"),
    ("implementation", "Apply scoped implementation work"),
    ("verification", "Verify implementation and guardrails"),
    ("docs", "Collect evidence and final report material"),
)


def task_dependencies(task: Task) -> list[str]:
    depends = task.metadata.get("depends_on", [])
    if isinstance(depends, str):
        return [depends] if depends else []
    return [str(item) for item in depends or []]


def task_wave(task: Task) -> int:
    value = task.metadata.get("wave")
    if isinstance(value, int):
        return value
    try:
        return int(str(value).replace("wave_", "").replace("wave", ""))
    except (TypeError, ValueError):
        return int(task.priority)


def task_kind(task: Task) -> str:
    return str(task.metadata.get("task_kind") or task.role or "implementation")


def task_is_ready(task: Task, completed_task_ids: set[str]) -> bool:
    depends = task_dependencies(task)
    missing = [task_id for task_id in depends if task_id not in completed_task_ids]
    if missing:
        task.metadata["ready_reason"] = "waiting_for_dependencies"
        task.metadata["blocked_reason"] = f"waiting for dependencies: {', '.join(missing)}"
        return False
    task.metadata["ready_reason"] = "dependencies_done" if depends else "no_dependencies"
    task.metadata.pop("blocked_reason", None)
    return True


class TaskGraphBuilder:
    def __init__(self, config: SupervisorConfig):
        self.config = config

    def build_initial_tasks(self) -> list[Task]:
        if self.config.playdown_file:
            return self._build_from_file(Path(self.config.playdown_file), synthetic=False, playdown=True)
        if self.config.task_file:
            return self._build_from_file(Path(self.config.task_file), synthetic=False, playdown=False)
        return self._build_synthetic()

    def _build_synthetic(self) -> list[Task]:
        count = max(int(self.config.initial_task_count or 0), len(REQUIRED_DRY_RUN_ROLES))
        root_title = self.config.task_title
        task_no = self.config.task_no or self.config.metadata.get("task_no")
        tasks: list[Task] = []
        for index in range(1, count + 1):
            role, label = REQUIRED_DRY_RUN_ROLES[index - 1] if index <= len(REQUIRED_DRY_RUN_ROLES) else ("implementation", f"Implementation slice {index}")
            task_id = f"T{index:03d}"
            depends_on = [f"T{index - 1:03d}"] if index > 1 else []
            now = utc_now_iso()
            tasks.append(
                Task(
                    task_id=task_id,
                    parent_task_id=depends_on[0] if depends_on else None,
                    title=f"{root_title}: {label}",
                    role=role,
                    status=TaskStatus.PENDING,
                    priority=index,
                    allowed_paths=list(self.config.default_allowed_paths),
                    forbidden_paths=list(self.config.default_forbidden_paths),
                    context_refs=["AGENTS.md", "README.md", "wuyong-task-wizard/SKILL.md"],
                    success_criteria=[
                        "write task-local result.json",
                        "record verification command",
                        "do not write SQLite directly",
                        "respect allowed_paths and forbidden_paths",
                    ],
                    assigned_runtime_id=None,
                    created_at=now,
                    updated_at=now,
                    attempt=0,
                    max_attempts=2,
                    metadata={
                        "depends_on": depends_on,
                        "wave": index,
                        "gate": f"{role}-gate" if role in {"verification", "docs"} else None,
                        "task_kind": "docs" if role == "docs" else role,
                        "ready_reason": "no_dependencies" if not depends_on else "waiting_for_dependencies",
                        "blocked_reason": "" if not depends_on else f"waiting for dependencies: {', '.join(depends_on)}",
                        "synthetic": True,
                        "root_task_title": root_title,
                        "root_task_id": "ROOT",
                        "task_no": task_no,
                        "task_context_root": self.config.metadata.get("task_context_root", ""),
                        "broker_root": self.config.metadata.get("broker_root", ""),
                        "codexmgr_db": self.config.metadata.get("codexmgr_db", ""),
                        "mock_changed_files": [],
                    },
                )
            )
        return tasks

    def _build_from_file(self, path: Path, *, synthetic: bool, playdown: bool) -> list[Task]:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"task graph file must contain a JSON object: {path}")
        items = self._task_items(data)
        if not items:
            items = [data]
        tasks: list[Task] = []
        for index, item in enumerate(items, start=1):
            if not isinstance(item, dict):
                raise ValueError(f"task entry must be an object in {path}")
            tasks.append(self._task_from_item(item, index=index, synthetic=synthetic, source_path=path, playdown=playdown))
        return tasks

    def _task_items(self, data: dict[str, Any]) -> list[Any]:
        for key in ("tasks", "slices", "task_graph", "items"):
            value = data.get(key)
            if isinstance(value, list):
                return value
        waves = data.get("waves")
        if isinstance(waves, list):
            items: list[Any] = []
            for wave in waves:
                if isinstance(wave, dict):
                    for key in ("tasks", "slices", "items"):
                        if isinstance(wave.get(key), list):
                            for item in wave[key]:
                                if isinstance(item, dict):
                                    enriched = dict(item)
                                    enriched.setdefault("wave", wave.get("wave") or wave.get("id") or wave.get("name"))
                                    items.append(enriched)
                            break
            return items
        return []

    def _task_from_item(self, item: dict[str, Any], *, index: int, synthetic: bool, source_path: Path, playdown: bool) -> Task:
        task_id = str(item.get("task_id") or item.get("id") or f"T{index:03d}")
        task_kind_value = str(item.get("task_kind") or item.get("kind") or item.get("role") or item.get("capability") or "implementation")
        role = "docs" if task_kind_value in {"docs/evidence", "evidence"} else task_kind_value
        if role == "code":
            role = "implementation"
        depends = item.get("depends_on", item.get("dependencies", []))
        if isinstance(depends, str):
            depends_on = [depends] if depends else []
        else:
            depends_on = [str(value) for value in depends or []]
        wave = item.get("wave", index)
        try:
            wave_value = int(str(wave).replace("wave_", "").replace("wave", ""))
        except (TypeError, ValueError):
            wave_value = index
        now = utc_now_iso()
        allowed = item.get("allowed_paths") or self.config.default_allowed_paths
        forbidden = item.get("forbidden_paths") or item.get("no_touch_paths") or self.config.default_forbidden_paths
        criteria = item.get("success_criteria") or item.get("acceptance") or [
            "write task-local result.json",
            "record verification command",
            "respect allowed_paths and forbidden_paths",
        ]
        if isinstance(criteria, str):
            criteria = [criteria]
        return Task(
            task_id=task_id,
            parent_task_id=str(item.get("parent_task_id") or (depends_on[0] if depends_on else "")) or None,
            title=str(item.get("title") or item.get("summary") or f"{self.config.task_title}: {task_id}"),
            role=role,
            status=TaskStatus.PENDING,
            priority=int(item.get("priority") or index),
            allowed_paths=[str(value) for value in allowed],
            forbidden_paths=[str(value) for value in forbidden],
            context_refs=[str(value) for value in (item.get("context_refs") or ["AGENTS.md", "README.md", "wuyong-task-wizard/SKILL.md"])],
            success_criteria=[str(value) for value in criteria],
            assigned_runtime_id=None,
            created_at=now,
            updated_at=now,
            attempt=int(item.get("attempt") or 0),
            max_attempts=int(item.get("max_attempts") or 2),
            metadata={
                "depends_on": depends_on,
                "wave": wave_value,
                "gate": item.get("gate"),
                "task_kind": "docs" if role == "docs" else role,
                "ready_reason": "no_dependencies" if not depends_on else "waiting_for_dependencies",
                "blocked_reason": "" if not depends_on else f"waiting for dependencies: {', '.join(depends_on)}",
                "synthetic": synthetic,
                "source_file": str(source_path),
                "source_kind": "playdown" if playdown else "task-file",
                "root_task_title": self.config.task_title,
                "root_task_id": str(item.get("root_task_id") or "ROOT"),
                "task_no": self.config.task_no or self.config.metadata.get("task_no"),
                "task_context_root": self.config.metadata.get("task_context_root", ""),
                "broker_root": self.config.metadata.get("broker_root", ""),
                "codexmgr_db": self.config.metadata.get("codexmgr_db", ""),
                "mock_changed_files": list(item.get("mock_changed_files") or []),
            },
        )
