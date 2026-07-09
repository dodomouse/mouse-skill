"""Local daemon-lite state shell for supervisor sessions.

This is deliberately not a web server, socket server, SaaS runtime, or Codex
launcher. It records local controller state and can create/read safe mock
supervisor sessions.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from .config import SupervisorConfig
from .models import utc_now_iso
from .paths import SupervisorPaths
from .process_liveness import pid_alive
from .scheduler import SupervisorScheduler
from .store import SupervisorStore


DAEMON_STATE = "daemon_state.json"
DAEMON_KIND = "daemon-lite-state-shell"


class DaemonLite:
    def __init__(self, repo_root: Path, session_root: Path):
        self.repo_root = repo_root.resolve()
        self.session_root = session_root
        self.state_path = self.session_root / DAEMON_STATE

    def start(self, config: SupervisorConfig) -> dict[str, Any]:
        self.session_root.mkdir(parents=True, exist_ok=True)
        safe_config = config.with_overrides(
            supervisor_enabled=True,
            session_root=self.session_root,
            dry_run=True,
            worker_adapter="mock",
            allow_codex_subprocess=False,
            max_workers=max(5, int(config.max_workers or 5)),
            initial_task_count=max(5, int(config.initial_task_count or 5)),
        )
        session = SupervisorScheduler(self.repo_root, safe_config).run()
        last_state_shell_session = {"session_id": session["session_id"], "status": session["status"]}
        state = {
            "kind": "supervisor-daemon-lite",
            "daemon_kind": DAEMON_KIND,
            "status": "state-shell",
            "background_daemon": False,
            "state_shell_only": True,
            "process_status": "current_process_alive",
            "state_shell_status": "active",
            "stale_reason": "",
            "pid": os.getpid(),
            "started_at": utc_now_iso(),
            "last_heartbeat": utc_now_iso(),
            "session_root": str(self.session_root),
            "session_id": session["session_id"],
            "session_status": session["status"],
            "last_state_shell_session": last_state_shell_session,
            "last_session_id": session["session_id"],
            "last_session_status": session["status"],
            "mock_workers_registered": len(session.get("snapshot", {}).get("runtimes", [])),
            "real_codex_started": False,
            "codex_subprocess_allowed": False,
            "notes": [
                "daemon-lite is a local state shell",
                "daemon-lite is not a long-running background process",
                "does not start real Codex",
                "does not expose HTTP/WebSocket",
            ],
        }
        self._write_state(state)
        return state

    def status(self) -> dict[str, Any]:
        state = self._read_state()
        original_status = str(state.get("state_shell_status") or state.get("status") or "missing")
        pid = self._state_pid(state)
        alive = self._pid_alive(pid)
        if original_status in {"running", "state-shell", "active"}:
            if alive:
                process_status = "current_process_alive"
                state_shell_status = "active"
                public_status = "state-shell"
                stale_reason = ""
            else:
                process_status = "stale"
                state_shell_status = "stale"
                public_status = "stale"
                stale_reason = "pid_not_alive"
        elif original_status == "stopped":
            process_status = "stopped"
            state_shell_status = "stopped"
            public_status = "stopped"
            stale_reason = ""
        elif original_status == "stale":
            process_status = "stale"
            state_shell_status = "stale"
            public_status = "stale"
            stale_reason = str(state.get("stale_reason") or "pid_not_alive")
        else:
            process_status = "missing"
            state_shell_status = "missing"
            public_status = "missing"
            stale_reason = ""
        session_id = str(state.get("last_session_id") or state.get("session_id") or "")
        session_status = str(state.get("last_session_status") or state.get("session_status") or "missing")
        last_state_shell_session = {"session_id": session_id, "status": session_status}
        paths: dict[str, Any] = {"session_root": str(self.session_root)}
        if session_id:
            supervisor_paths = SupervisorPaths.create(self.repo_root, self.session_root, session_id=session_id)
            paths = supervisor_paths.to_dict()
            if supervisor_paths.sqlite_path.exists():
                store = SupervisorStore(supervisor_paths.sqlite_path)
                snapshot = store.get_session_snapshot()
                sessions = snapshot.get("sessions", [])
                session_status = str(sessions[-1].get("status")) if sessions else "missing"
        state.update(
            {
                "kind": "supervisor-daemon-lite",
                "daemon_kind": DAEMON_KIND,
                "status": public_status,
                "background_daemon": False,
                "state_shell_only": True,
                "process_status": process_status,
                "state_shell_status": state_shell_status,
                "stale_reason": stale_reason,
                "session_status": session_status,
                "last_state_shell_session": last_state_shell_session,
                "last_session_id": session_id,
                "last_session_status": session_status,
                "paths": paths,
                "real_codex_started": False,
                "codex_subprocess_allowed": False,
            }
        )
        return state

    def stop(self) -> dict[str, Any]:
        state = self._read_state()
        session_id = str(state.get("last_session_id") or state.get("session_id") or "")
        session_status = str(state.get("last_session_status") or state.get("session_status") or "missing")
        state.update(
            {
                "kind": "supervisor-daemon-lite",
                "daemon_kind": DAEMON_KIND,
                "status": "stopped",
                "background_daemon": False,
                "state_shell_only": True,
                "process_status": "stopped",
                "state_shell_status": "stopped",
                "stale_reason": "",
                "stopped_at": utc_now_iso(),
                "last_state_shell_session": {"session_id": session_id, "status": session_status},
                "last_session_id": session_id,
                "last_session_status": session_status,
                "real_codex_started": False,
                "codex_subprocess_allowed": False,
            }
        )
        self._write_state(state)
        return state

    def _read_state(self) -> dict[str, Any]:
        if not self.state_path.exists():
            return {
                "kind": "supervisor-daemon-lite",
                "daemon_kind": DAEMON_KIND,
                "status": "missing",
                "background_daemon": False,
                "state_shell_only": True,
                "process_status": "missing",
                "state_shell_status": "missing",
                "stale_reason": "",
                "session_root": str(self.session_root),
                "last_state_shell_session": {"session_id": "", "status": "missing"},
                "last_session_id": "",
                "last_session_status": "missing",
                "real_codex_started": False,
                "codex_subprocess_allowed": False,
            }
        return json.loads(self.state_path.read_text(encoding="utf-8"))

    def _write_state(self, state: dict[str, Any]) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    def _state_pid(self, state: dict[str, Any]) -> int:
        try:
            return int(state.get("pid") or 0)
        except (TypeError, ValueError):
            return 0

    def _pid_alive(self, pid: int) -> bool:
        return pid_alive(pid)
