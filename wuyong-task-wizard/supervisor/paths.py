"""Path helpers for supervisor sessions."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .compat import dataclass


BEIJING_TZ = timezone(timedelta(hours=8))


def beijing_now() -> datetime:
    return datetime.now(BEIJING_TZ)


def new_session_id() -> str:
    return beijing_now().strftime("%Y%m%d-%H%M%S")


@dataclass(slots=True)
class SupervisorPaths:
    repo_root: Path
    session_root: Path
    session_id: str

    @classmethod
    def create(cls, repo_root: Path, session_root: Path | None = None, session_id: str | None = None) -> "SupervisorPaths":
        root = repo_root.resolve()
        sessions = (session_root or (root / ".wuyong" / "supervisor" / "sessions")).expanduser()
        if not sessions.is_absolute():
            sessions = root / sessions
        return cls(repo_root=root, session_root=sessions.resolve(), session_id=session_id or new_session_id())

    @property
    def session_dir(self) -> Path:
        return self.session_root / self.session_id

    @property
    def sqlite_path(self) -> Path:
        return self.session_dir / "supervisor_state.sqlite"

    @property
    def task_queue_jsonl(self) -> Path:
        return self.session_dir / "task_queue.jsonl"

    @property
    def runtime_registry_json(self) -> Path:
        return self.session_dir / "runtime_registry.json"

    @property
    def worker_outputs_dir(self) -> Path:
        return self.session_dir / "worker_outputs"

    @property
    def evidence_dir(self) -> Path:
        return self.session_dir / "evidence"

    @property
    def logs_dir(self) -> Path:
        return self.session_dir / "logs"

    @property
    def reports_dir(self) -> Path:
        return self.session_dir / "reports"

    @property
    def final_report_path(self) -> Path:
        return self.reports_dir / "final_report.md"

    @property
    def evidence_index_path(self) -> Path:
        return self.evidence_dir / "evidence_index.md"

    def ensure(self) -> None:
        for path in (
            self.session_dir,
            self.worker_outputs_dir,
            self.evidence_dir,
            self.logs_dir,
            self.reports_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)

    def worker_output_dir(self, task_id: str, runtime_id: str) -> Path:
        return self.worker_outputs_dir / task_id / runtime_id

    def task_evidence_dir(self, task_id: str) -> Path:
        return self.evidence_dir / f"task_{task_id}"

    def to_dict(self) -> dict[str, str]:
        return {
            "repo_root": str(self.repo_root),
            "session_root": str(self.session_root),
            "session_id": self.session_id,
            "session_dir": str(self.session_dir),
            "sqlite": str(self.sqlite_path),
            "task_queue": str(self.task_queue_jsonl),
            "runtime_registry": str(self.runtime_registry_json),
            "worker_outputs": str(self.worker_outputs_dir),
            "evidence": str(self.evidence_dir),
            "logs": str(self.logs_dir),
            "reports": str(self.reports_dir),
            "final_report": str(self.final_report_path),
        }


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))
