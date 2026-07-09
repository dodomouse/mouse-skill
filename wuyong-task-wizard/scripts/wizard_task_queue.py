#!/usr/bin/env python3
"""Deterministic file-backed task queue for wuyong-task-wizard.

The queue is a local JSON file edited by the wizard management page or by this
CLI. Direct HTML recording uses a localhost-only, token-gated HTTP endpoint
that can only mutate one resolved queue file. This module never runs shell
tasks, git commands, or Codex sessions.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, ClassVar
from urllib.parse import parse_qs, urlencode, urlparse
import webbrowser


QUEUE_SCHEMA = "wuyong.wizard.task_queue.v1"
TASK_NO_RE = re.compile(r"^\d{6}$")
QUEUE_SCOPES = {"task", "inbox"}
QUEUE_STATUSES = {"queued", "reserved", "running", "done", "blocked", "skipped", "cancelled"}
TERMINAL_STATUSES = {"done", "blocked", "skipped", "cancelled"}
ITEM_SOURCES = {"cli", "html", "unknown"}
SOURCE_RANK = {"cli": 0, "html": 10, "unknown": 20}
DEFAULT_EDITOR_HOST = "127.0.0.1"
DEFAULT_EDITOR_PORT = 0
DEFAULT_EDITOR_IDLE_TIMEOUT_SECONDS = 7200
NEXT_BLOCKED_ACTIONS = [
    "execute queued task directly",
    "shell",
    "git",
    "browser",
    "tmux",
    "write files",
    "test",
    "typecheck",
    "build",
    "commit",
    "push",
    "claim completed",
    "claim PASS",
]
QUEUE_GATE_REQUIRED_ACTIONS = [
    "Resume Execution Gate",
    "Task Context Status",
    "Context Budget Status",
    "Context Compression Status",
    "Habit Re-Entry Gate",
    "Active Route Skills",
    "Policy Decision",
    "Verification Gate",
]
FORBIDDEN_ITEM_KEYS = {
    "secret",
    "secrets",
    "token",
    "tokens",
    "cookie",
    "cookies",
    "password",
    "private_key",
    "privateKey",
    "raw_log",
    "raw_logs",
    "terminal_transcript",
    "trace",
    "screenshot",
}


class QueueError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def parse_iso(value: str) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def assert_task_no(task_no: str) -> None:
    if not TASK_NO_RE.match(str(task_no or "")):
        raise QueueError("invalid-task-no", "task_no must be exactly 6 digits")


def normalize_task_context_root(path: Path) -> Path:
    names = {"wuyong-task-context", "wuyong-context-task", "task-context", ".wuyong-task-context", ".wuyong-context-task", ".task-context"}
    if path.name in names or (path / "tasks").exists() or (path / "registry").exists():
        return path
    return path / "wuyong-context-task"


def user_home_path() -> Path:
    if os.name == "nt":
        return Path(os.environ.get("HOME") or os.environ.get("USERPROFILE") or str(Path.home())).expanduser()
    return Path(os.environ.get("HOME") or str(Path.home())).expanduser()


def default_task_context_root() -> Path:
    explicit = os.environ.get("WUYONG_TASK_CONTEXT_ROOT", "").strip()
    if explicit:
        return normalize_task_context_root(Path(explicit).expanduser())
    task_context = os.environ.get("TASK_CONTEXT_ROOT", "").strip()
    if task_context:
        return normalize_task_context_root(Path(task_context).expanduser())
    return user_home_path() / ".wuyong" / "task-context"


def queue_path(task_context_root: str, task_no: str = "") -> Path:
    root = normalize_task_context_root(Path(task_context_root).expanduser())
    if task_no:
        assert_task_no(task_no)
        return root / "tasks" / task_no / "queue" / "task-queue.json"
    return root / "queue" / "task-queue.json"


def atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp-{os.getpid()}-{time.time_ns()}")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def load_queue(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise QueueError("queue-missing", f"queue file does not exist: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise QueueError("queue-json-invalid", str(exc)) from exc
    if not isinstance(data, dict):
        raise QueueError("queue-invalid", "queue root must be an object")
    return data


def empty_queue(task_no: str = "") -> dict[str, Any]:
    if task_no:
        assert_task_no(task_no)
    queue_scope = "task" if task_no else "inbox"
    timestamp = now_iso()
    return {
        "schema": QUEUE_SCHEMA,
        "queue_scope": queue_scope,
        "task_no": task_no,
        "created_at": timestamp,
        "updated_at": timestamp,
        "items": [],
    }


def _item_text(item: dict[str, Any], key: str) -> str:
    return str(item.get(key) or "").strip()


def validate_queue(data: dict[str, Any], *, expected_task_no: str = "") -> dict[str, Any]:
    problems: list[str] = []
    if data.get("schema") != QUEUE_SCHEMA:
        problems.append("schema must be wuyong.wizard.task_queue.v1")
    queue_scope = str(data.get("queue_scope") or ("task" if data.get("task_no") else "inbox"))
    if queue_scope not in QUEUE_SCOPES:
        problems.append("queue_scope must be task or inbox")
    task_no = str(data.get("task_no") or "")
    if queue_scope == "task" and not TASK_NO_RE.match(task_no):
        problems.append("task_no must be exactly 6 digits")
    if queue_scope == "inbox" and task_no and not TASK_NO_RE.match(task_no):
        problems.append("inbox task_no must be empty or exactly 6 digits")
    if expected_task_no and task_no != expected_task_no:
        problems.append("queue task_no does not match expected task_no")
    items = data.get("items")
    if not isinstance(items, list):
        problems.append("items must be a list")
        items = []

    seen_ids: set[str] = set()
    status_counts = {status: 0 for status in sorted(QUEUE_STATUSES)}
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            problems.append(f"items[{index}] must be an object")
            continue
        forbidden = sorted(key for key in item if key in FORBIDDEN_ITEM_KEYS)
        if forbidden:
            problems.append(f"items[{index}] contains forbidden raw/secret keys: {', '.join(forbidden)}")
        queue_id = _item_text(item, "queue_id")
        if not queue_id:
            problems.append(f"items[{index}] missing queue_id")
        elif queue_id in seen_ids:
            problems.append(f"duplicate queue_id: {queue_id}")
        else:
            seen_ids.add(queue_id)
        status = _item_text(item, "status")
        if status not in QUEUE_STATUSES:
            problems.append(f"items[{index}] has invalid status: {status}")
        else:
            status_counts[status] += 1
        source = str(item.get("source") or "unknown").strip() or "unknown"
        if source not in ITEM_SOURCES:
            problems.append(f"items[{index}] has invalid source: {source}")
        if status in {"queued", "reserved", "running"} and not _item_text(item, "description"):
            problems.append(f"items[{index}] active queue item requires description")
        if status == "reserved" and not _item_text(item, "reserved_by"):
            problems.append(f"items[{index}] reserved item requires reserved_by")

    return {
        "status": "PASS" if not problems else "FAIL",
        "schema": data.get("schema", ""),
        "queue_scope": queue_scope,
        "task_no": task_no,
        "item_count": len(items),
        "status_counts": status_counts,
        "problems": problems,
    }


def next_queue_id(data: dict[str, Any]) -> str:
    max_id = 0
    for item in data.get("items", []):
        if not isinstance(item, dict):
            continue
        raw = str(item.get("queue_id") or "")
        if raw.startswith("q-") and raw[2:].isdigit():
            max_id = max(max_id, int(raw[2:]))
    return f"q-{max_id + 1:04d}"


def source_rank(item: dict[str, Any]) -> int:
    source = str(item.get("source") or "unknown").strip() or "unknown"
    return SOURCE_RANK.get(source, SOURCE_RANK["unknown"])


def append_item(
    data: dict[str, Any],
    *,
    title: str,
    description: str,
    priority: int = 50,
    source: str = "cli",
    status: str = "queued",
) -> dict[str, Any]:
    validation = validate_queue(data)
    if validation["status"] != "PASS":
        raise QueueError("queue-invalid", "; ".join(validation["problems"]))
    if not description.strip():
        raise QueueError("description-required", "queued task description is required")
    source = source.strip() or "cli"
    if source not in ITEM_SOURCES:
        raise QueueError("invalid-source", f"invalid queue item source: {source}")
    if status not in QUEUE_STATUSES:
        raise QueueError("invalid-status", f"invalid queue status: {status}")
    timestamp = now_iso()
    item = {
        "queue_id": next_queue_id(data),
        "title": title.strip() or description.strip().splitlines()[0][:80],
        "description": description.strip(),
        "priority": int(priority),
        "source": source,
        "source_priority": SOURCE_RANK[source],
        "status": status,
        "created_at": timestamp,
        "updated_at": timestamp,
        "allowed_paths": [],
        "no_touch_paths": [],
        "acceptance": [],
    }
    data.setdefault("items", []).append(item)
    data["updated_at"] = timestamp
    return item


def patch_item(data: dict[str, Any], *, queue_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    validation = validate_queue(data)
    if validation["status"] != "PASS":
        raise QueueError("queue-invalid", "; ".join(validation["problems"]))
    allowed_fields = {"title", "description", "priority", "status"}
    for item in data.get("items", []):
        if not isinstance(item, dict) or item.get("queue_id") != queue_id:
            continue
        for key, value in patch.items():
            if key not in allowed_fields:
                continue
            if key == "status":
                if value not in QUEUE_STATUSES:
                    raise QueueError("invalid-status", f"invalid queue status: {value}")
                item[key] = value
            elif key == "priority":
                item[key] = int(value or 0)
            else:
                item[key] = str(value or "").strip()
        if item.get("status") in {"queued", "reserved", "running"} and not str(item.get("description") or "").strip():
            raise QueueError("description-required", "active queue item requires description")
        item["updated_at"] = now_iso()
        data["updated_at"] = item["updated_at"]
        return item
    raise QueueError("queue-id-not-found", f"queue item not found: {queue_id}")


def delete_item(data: dict[str, Any], *, queue_id: str) -> dict[str, Any]:
    validation = validate_queue(data)
    if validation["status"] != "PASS":
        raise QueueError("queue-invalid", "; ".join(validation["problems"]))
    items = data.get("items", [])
    if not isinstance(items, list):
        raise QueueError("queue-invalid", "items must be a list")
    for index, item in enumerate(items):
        if isinstance(item, dict) and item.get("queue_id") == queue_id:
            removed = items.pop(index)
            data["updated_at"] = now_iso()
            return removed
    raise QueueError("queue-id-not-found", f"queue item not found: {queue_id}")


def active_reservations(data: dict[str, Any], *, now: datetime) -> list[dict[str, Any]]:
    active: list[dict[str, Any]] = []
    for item in data.get("items", []):
        if not isinstance(item, dict) or item.get("status") not in {"reserved", "running"}:
            continue
        expires_at = parse_iso(str(item.get("lease_expires_at") or ""))
        if expires_at is None or expires_at > now:
            active.append(item)
    return active


def reserve_next(data: dict[str, Any], *, run_id: str, lease_ttl_seconds: int = 1800) -> dict[str, Any]:
    validation = validate_queue(data)
    if validation["status"] != "PASS":
        return queue_gate("blocked", data, reason="queue-invalid", validation=validation)
    if not run_id.strip():
        return queue_gate("blocked", data, reason="run-id-required", validation=validation)

    now = datetime.now(timezone.utc).astimezone()
    active = active_reservations(data, now=now)
    if active:
        return queue_gate(
            "blocked",
            data,
            reason="active-reservation",
            validation=validation,
            item=active[0],
        )

    queued = [
        item
        for item in data.get("items", [])
        if isinstance(item, dict) and item.get("status") == "queued"
    ]
    if not queued:
        return queue_gate("empty", data, reason="no-queued-items", validation=validation)
    queued.sort(
        key=lambda item: (
            source_rank(item),
            -int(item.get("priority") or 0),
            str(item.get("created_at") or ""),
            str(item.get("queue_id") or ""),
        )
    )
    item = queued[0]
    timestamp = now_iso()
    item["status"] = "reserved"
    item["reserved_by"] = run_id.strip()
    item["reserved_at"] = timestamp
    item["lease_expires_at"] = (now + timedelta(seconds=max(60, int(lease_ttl_seconds)))).isoformat(timespec="seconds")
    item["updated_at"] = timestamp
    data["updated_at"] = timestamp
    return queue_gate("next_available", data, reason="reserved-next-task", validation=validate_queue(data), item=item)


def update_item_status(data: dict[str, Any], *, queue_id: str, status: str, reason: str = "") -> dict[str, Any]:
    if status not in QUEUE_STATUSES:
        raise QueueError("invalid-status", f"invalid queue status: {status}")
    validation = validate_queue(data)
    if validation["status"] != "PASS":
        raise QueueError("queue-invalid", "; ".join(validation["problems"]))
    for item in data.get("items", []):
        if isinstance(item, dict) and item.get("queue_id") == queue_id:
            item["status"] = status
            item["updated_at"] = now_iso()
            if reason:
                item["status_reason"] = reason
            data["updated_at"] = item["updated_at"]
            return item
    raise QueueError("queue-id-not-found", f"queue item not found: {queue_id}")


def queue_gate(
    status: str,
    data: dict[str, Any],
    *,
    reason: str,
    validation: dict[str, Any],
    item: dict[str, Any] | None = None,
) -> dict[str, Any]:
    item = item or {}
    next_available = status == "next_available"
    return {
        "task_queue_gate": {
            "status": status,
            "reason": reason,
            "task_no": data.get("task_no", ""),
            "queue_scope": data.get("queue_scope", ""),
            "queue_schema": data.get("schema", ""),
            "next_queue_id": item.get("queue_id", "") if next_available else "",
            "next_title": item.get("title", "") if next_available else "",
            "next_description": item.get("description", "") if next_available else "",
            "next_source": item.get("source", "") if next_available else "",
            "reserved_by": item.get("reserved_by", ""),
            "lease_expires_at": item.get("lease_expires_at", ""),
            "queue_validation_status": validation.get("status", "FAIL"),
            "cli_items_have_priority": True,
            "required_gates_before_execution": list(QUEUE_GATE_REQUIRED_ACTIONS),
            "allowed_next_actions": [
                "enter resume/preflight for reserved queue item",
                "output queue status",
            ]
            if next_available
            else ["output queue status"],
            "blocked_actions": list(NEXT_BLOCKED_ACTIONS) if next_available else [],
            "no_browser_or_server_started": True,
            "raw_evidence_loaded": False,
            "completed_or_pass_claim": False,
        },
        "queue_validation": validation,
    }


def resolve_queue_path(args: argparse.Namespace) -> Path:
    if args.queue_path:
        return Path(args.queue_path).expanduser()
    task_context_root = args.task_context_root or str(default_task_context_root())
    return queue_path(task_context_root, args.task_no or "")


def default_editor_template_path() -> Path:
    script_path = Path(__file__).resolve()
    candidates = [
        script_path.parent.parent / "wuyong-task-wizard" / "templates" / "task-queue-editor.html",
        script_path.parent.parent / "templates" / "task-queue-editor.html",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return candidates[0]


def static_editor_url(template_path: Path, queue_path_value: Path, data: dict[str, Any]) -> str:
    query = urlencode(
        {
            "queue_path": str(queue_path_value),
            "task_no": str(data.get("task_no") or ""),
            "queue_scope": str(data.get("queue_scope") or ("task" if data.get("task_no") else "inbox")),
        }
    )
    return f"{template_path.resolve().as_uri()}?{query}"


def managed_editor_url(host: str, port: int, token: str, queue_path_value: Path, data: dict[str, Any]) -> str:
    query = urlencode(
        {
            "token": token,
            "queue_path": str(queue_path_value),
            "task_no": str(data.get("task_no") or ""),
            "queue_scope": str(data.get("queue_scope") or ("task" if data.get("task_no") else "inbox")),
        }
    )
    return f"http://{host}:{port}/?{query}"


def read_or_init_queue(path: Path, task_no: str) -> dict[str, Any]:
    if path.exists():
        return load_queue(path)
    data = empty_queue(task_no)
    atomic_write_json(path, data)
    return data


def open_editor_result(
    *,
    path: Path,
    task_no: str,
    template_path: Path,
    no_open: bool,
    static_file: bool = False,
    host: str = DEFAULT_EDITOR_HOST,
    port: int = DEFAULT_EDITOR_PORT,
    idle_timeout_seconds: int = DEFAULT_EDITOR_IDLE_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    data = read_or_init_queue(path, task_no)
    validation = validate_queue(data, expected_task_no=task_no if task_no else "")
    if validation["status"] != "PASS":
        raise QueueError("queue-invalid", "; ".join(validation["problems"]))
    if not template_path.exists():
        raise QueueError("template-missing", f"task queue editor template does not exist: {template_path}")
    if static_file:
        url = static_editor_url(template_path, path, data)
        opened = False if no_open else bool(webbrowser.open(url))
        return {
            "status": "PASS",
            "queue_path": str(path),
            "queue_validation": validation,
            "editor_template": str(template_path),
            "editor_url": url,
            "editor_mode": "static-file",
            "browser_open_attempted": not no_open,
            "browser_opened": opened,
            "http_server_started": False,
            "task_queue_api_started": False,
            "browser_facing_endpoint_started": False,
        }

    server = start_editor_server(
        path=path,
        task_no=task_no,
        template_path=template_path,
        host=host,
        port=port,
        idle_timeout_seconds=idle_timeout_seconds,
    )
    url = str(server["editor_url"])
    opened = False if no_open else bool(webbrowser.open(url))
    return {
        "status": "PASS",
        "queue_path": str(path),
        "queue_validation": validation,
        "editor_template": str(template_path),
        "editor_url": url,
        "editor_mode": "managed-localhost",
        "browser_open_attempted": not no_open,
        "browser_opened": opened,
        "http_server_started": True,
        "task_queue_api_started": True,
        "browser_facing_endpoint_started": True,
        "server_host": server["host"],
        "server_port": server["port"],
        "server_pid": server["pid"],
        "ready_file": server["ready_file"],
        "idle_timeout_seconds": idle_timeout_seconds,
    }


def start_editor_server(
    *,
    path: Path,
    task_no: str,
    template_path: Path,
    host: str,
    port: int,
    idle_timeout_seconds: int,
) -> dict[str, Any]:
    token = secrets.token_urlsafe(24)
    ready_dir = path.parent
    ready_dir.mkdir(parents=True, exist_ok=True)
    ready_fd, ready_name = tempfile.mkstemp(prefix="task-queue-server-", suffix=".json", dir=str(ready_dir))
    os.close(ready_fd)
    ready_file = Path(ready_name)
    ready_file.unlink(missing_ok=True)
    log_file = ready_dir / "task-queue-server.log"
    cmd = [
        sys.executable,
        str(Path(__file__).resolve()),
        "--queue-path",
        str(path),
        "--task-no",
        task_no,
        "serve-editor",
        "--template-path",
        str(template_path),
        "--host",
        host,
        "--port",
        str(port),
        "--token",
        token,
        "--ready-file",
        str(ready_file),
        "--idle-timeout-seconds",
        str(max(60, int(idle_timeout_seconds))),
    ]
    with log_file.open("a", encoding="utf-8") as log:
        process = subprocess.Popen(cmd, stdout=log, stderr=log, start_new_session=True)  # noqa: S603 - argv is fixed.
    deadline = time.time() + 15
    while time.time() < deadline:
        if ready_file.exists():
            ready = json.loads(ready_file.read_text(encoding="utf-8"))
            ready["pid"] = process.pid
            ready["ready_file"] = str(ready_file)
            return ready
        if process.poll() is not None:
            raise QueueError("server-start-failed", f"task queue server exited early; see {log_file}")
        time.sleep(0.05)
    process.terminate()
    raise QueueError("server-start-timeout", f"task queue server did not become ready; see {log_file}")


def require_localhost(host: str) -> str:
    if host not in {"127.0.0.1", "localhost"}:
        raise QueueError("invalid-host", "task queue server may only bind to 127.0.0.1 or localhost")
    return "127.0.0.1" if host == "localhost" else host


def read_json_body(handler: BaseHTTPRequestHandler) -> dict[str, Any]:
    length = int(handler.headers.get("Content-Length") or "0")
    if length <= 0:
        return {}
    if length > 32_768:
        raise QueueError("request-too-large", "request body is too large")
    try:
        payload = json.loads(handler.rfile.read(length).decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise QueueError("json-invalid", str(exc)) from exc
    if not isinstance(payload, dict):
        raise QueueError("json-invalid", "request body must be an object")
    return payload


class TaskQueueEditorHandler(BaseHTTPRequestHandler):
    server_version = "WuyongTaskQueueEditor/1.0"
    allowed_methods: ClassVar[set[str]] = {"GET", "POST", "PATCH", "DELETE", "OPTIONS"}

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - stdlib signature.
        return

    def _touch(self) -> None:
        self.server.last_request_at = time.monotonic()  # type: ignore[attr-defined]

    def _send_json(self, payload: dict[str, Any], status: int = 200) -> None:
        self._touch()
        body = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_text(self, text: str, content_type: str = "text/html; charset=utf-8", status: int = 200) -> None:
        self._touch()
        body = text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _token_ok(self) -> bool:
        parsed = urlparse(self.path)
        token = parse_qs(parsed.query).get("token", [""])[0]
        return secrets.compare_digest(token, str(self.server.access_token))  # type: ignore[attr-defined]

    def _require_token(self) -> None:
        if not self._token_ok():
            raise QueueError("forbidden", "invalid task queue token")

    def _state(self) -> dict[str, Any]:
        queue_path_value: Path = self.server.queue_path  # type: ignore[attr-defined]
        data = read_or_init_queue(queue_path_value, str(self.server.task_no))  # type: ignore[attr-defined]
        validation = validate_queue(data, expected_task_no=str(self.server.task_no) if self.server.task_no else "")  # type: ignore[attr-defined]
        return {
            "status": "PASS" if validation["status"] == "PASS" else "FAIL",
            "queue_path": str(queue_path_value),
            "queue": data,
            "queue_validation": validation,
            "server": {
                "host": self.server.server_address[0],
                "port": self.server.server_address[1],
                "mode": "managed-localhost",
                "task_queue_api_started": True,
                "http_server_started": True,
                "browser_facing_endpoint_started": True,
            },
        }

    def do_OPTIONS(self) -> None:
        self._touch()
        self.send_response(204)
        self.send_header("Allow", ", ".join(sorted(self.allowed_methods)))
        self.end_headers()

    def do_GET(self) -> None:
        try:
            parsed = urlparse(self.path)
            if parsed.path in {"", "/"}:
                self._require_token()
                template = Path(self.server.template_path).read_text(encoding="utf-8")  # type: ignore[attr-defined]
                self._send_text(template)
                return
            if parsed.path == "/api/state":
                self._require_token()
                self._send_json(self._state())
                return
            self._send_json({"status": "FAIL", "error_code": "not-found", "error": "not found"}, status=404)
        except QueueError as exc:
            self._send_json({"status": "FAIL", "error_code": exc.code, "error": exc.message}, status=403 if exc.code == "forbidden" else 400)
        except OSError as exc:
            self._send_json({"status": "FAIL", "error_code": "io-error", "error": str(exc)}, status=500)

    def do_POST(self) -> None:
        try:
            parsed = urlparse(self.path)
            self._require_token()
            if parsed.path == "/api/items":
                payload = read_json_body(self)
                data = read_or_init_queue(self.server.queue_path, str(self.server.task_no))  # type: ignore[attr-defined]
                item = append_item(
                    data,
                    title=str(payload.get("title") or ""),
                    description=str(payload.get("description") or ""),
                    priority=int(payload.get("priority") or 50),
                    source="html",
                    status=str(payload.get("status") or "queued"),
                )
                atomic_write_json(self.server.queue_path, data)  # type: ignore[attr-defined]
                self._send_json({"status": "PASS", "item": item, "queue_validation": validate_queue(data)})
                return
            if parsed.path == "/api/shutdown":
                self.server.stop_requested = True  # type: ignore[attr-defined]
                self._send_json({"status": "PASS", "shutdown": True})
                return
            self._send_json({"status": "FAIL", "error_code": "not-found", "error": "not found"}, status=404)
        except QueueError as exc:
            self._send_json({"status": "FAIL", "error_code": exc.code, "error": exc.message}, status=403 if exc.code == "forbidden" else 400)
        except (OSError, ValueError) as exc:
            self._send_json({"status": "FAIL", "error_code": "request-failed", "error": str(exc)}, status=400)

    def do_PATCH(self) -> None:
        try:
            parsed = urlparse(self.path)
            self._require_token()
            match = re.match(r"^/api/items/([^/]+)$", parsed.path)
            if not match:
                self._send_json({"status": "FAIL", "error_code": "not-found", "error": "not found"}, status=404)
                return
            payload = read_json_body(self)
            data = read_or_init_queue(self.server.queue_path, str(self.server.task_no))  # type: ignore[attr-defined]
            item = patch_item(data, queue_id=match.group(1), patch=payload)
            atomic_write_json(self.server.queue_path, data)  # type: ignore[attr-defined]
            self._send_json({"status": "PASS", "item": item, "queue_validation": validate_queue(data)})
        except QueueError as exc:
            self._send_json({"status": "FAIL", "error_code": exc.code, "error": exc.message}, status=403 if exc.code == "forbidden" else 400)
        except (OSError, ValueError) as exc:
            self._send_json({"status": "FAIL", "error_code": "request-failed", "error": str(exc)}, status=400)

    def do_DELETE(self) -> None:
        try:
            parsed = urlparse(self.path)
            self._require_token()
            match = re.match(r"^/api/items/([^/]+)$", parsed.path)
            if not match:
                self._send_json({"status": "FAIL", "error_code": "not-found", "error": "not found"}, status=404)
                return
            data = read_or_init_queue(self.server.queue_path, str(self.server.task_no))  # type: ignore[attr-defined]
            item = delete_item(data, queue_id=match.group(1))
            atomic_write_json(self.server.queue_path, data)  # type: ignore[attr-defined]
            self._send_json({"status": "PASS", "item": item, "queue_validation": validate_queue(data)})
        except QueueError as exc:
            self._send_json({"status": "FAIL", "error_code": exc.code, "error": exc.message}, status=403 if exc.code == "forbidden" else 400)
        except OSError as exc:
            self._send_json({"status": "FAIL", "error_code": "request-failed", "error": str(exc)}, status=400)


def serve_editor(
    *,
    path: Path,
    task_no: str,
    template_path: Path,
    host: str,
    port: int,
    token: str,
    ready_file: Path,
    idle_timeout_seconds: int,
) -> dict[str, Any]:
    host = require_localhost(host)
    data = read_or_init_queue(path, task_no)
    validation = validate_queue(data, expected_task_no=task_no if task_no else "")
    if validation["status"] != "PASS":
        raise QueueError("queue-invalid", "; ".join(validation["problems"]))
    if not template_path.exists():
        raise QueueError("template-missing", f"task queue editor template does not exist: {template_path}")
    httpd = ThreadingHTTPServer((host, int(port)), TaskQueueEditorHandler)
    httpd.queue_path = path
    httpd.task_no = task_no
    httpd.template_path = template_path
    httpd.access_token = token
    httpd.last_request_at = time.monotonic()
    httpd.stop_requested = False
    actual_host, actual_port = httpd.server_address
    url = managed_editor_url(actual_host, int(actual_port), token, path, data)
    ready = {
        "status": "PASS",
        "host": actual_host,
        "port": int(actual_port),
        "editor_url": url,
        "queue_path": str(path),
        "queue_validation": validation,
        "http_server_started": True,
        "task_queue_api_started": True,
        "browser_facing_endpoint_started": True,
        "mode": "managed-localhost",
    }
    ready_file.parent.mkdir(parents=True, exist_ok=True)
    ready_file.write_text(json.dumps(ready, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    timeout = max(60, int(idle_timeout_seconds))
    httpd.timeout = 1
    try:
        while True:
            httpd.handle_request()
            if bool(httpd.stop_requested):
                break
            if time.monotonic() - float(httpd.last_request_at) > timeout:
                break
    finally:
        httpd.server_close()
    return ready


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Manage the internal wuyong-task-wizard file task queue")
    parser.add_argument("--queue-path", default="")
    parser.add_argument("--task-context-root", default="")
    parser.add_argument("--task-no", default="")
    parser.add_argument("--format", choices=("json",), default="json")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init")
    sub.add_parser("validate")
    p_append = sub.add_parser("append")
    p_append.add_argument("--title", default="")
    p_append.add_argument("--description", required=True)
    p_append.add_argument("--priority", type=int, default=50)
    p_append.add_argument("--source", choices=sorted(ITEM_SOURCES), default="cli")
    p_append.add_argument("--status", choices=sorted(QUEUE_STATUSES), default="queued")
    p_reserve = sub.add_parser("reserve-next")
    p_reserve.add_argument("--run-id", required=True)
    p_reserve.add_argument("--lease-ttl-seconds", type=int, default=1800)
    p_update = sub.add_parser("update-status")
    p_update.add_argument("--queue-id", required=True)
    p_update.add_argument("--status", required=True, choices=sorted(QUEUE_STATUSES))
    p_update.add_argument("--reason", default="")
    p_open = sub.add_parser("open-editor")
    p_open.add_argument("--template-path", default="")
    p_open.add_argument("--no-open", action="store_true", help="prepare URL without opening the default browser")
    p_open.add_argument("--static-file", action="store_true", help="open the static file editor without starting the direct-recording localhost API")
    p_open.add_argument("--host", default=DEFAULT_EDITOR_HOST)
    p_open.add_argument("--port", type=int, default=DEFAULT_EDITOR_PORT)
    p_open.add_argument("--idle-timeout-seconds", type=int, default=DEFAULT_EDITOR_IDLE_TIMEOUT_SECONDS)
    p_serve = sub.add_parser("serve-editor")
    p_serve.add_argument("--template-path", default="")
    p_serve.add_argument("--host", default=DEFAULT_EDITOR_HOST)
    p_serve.add_argument("--port", type=int, default=DEFAULT_EDITOR_PORT)
    p_serve.add_argument("--token", required=True)
    p_serve.add_argument("--ready-file", required=True)
    p_serve.add_argument("--idle-timeout-seconds", type=int, default=DEFAULT_EDITOR_IDLE_TIMEOUT_SECONDS)
    return parser


def emit(data: dict[str, Any]) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True))


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        path = resolve_queue_path(args)
        if args.cmd == "init":
            task_no = args.task_no
            if not task_no and path.parent.parent.name.isdigit():
                task_no = path.parent.parent.name
            data = empty_queue(task_no)
            atomic_write_json(path, data)
            emit({"status": "PASS", "queue_path": str(path), "queue": data})
        elif args.cmd == "validate":
            data = load_queue(path)
            emit(validate_queue(data, expected_task_no=args.task_no or ""))
        elif args.cmd == "append":
            data = load_queue(path) if path.exists() else empty_queue(args.task_no or "")
            item = append_item(
                data,
                title=args.title,
                description=args.description,
                priority=args.priority,
                source=args.source,
                status=args.status,
            )
            atomic_write_json(path, data)
            emit({"status": "PASS", "queue_path": str(path), "item": item, "queue_validation": validate_queue(data)})
        elif args.cmd == "reserve-next":
            data = load_queue(path)
            result = reserve_next(data, run_id=args.run_id, lease_ttl_seconds=args.lease_ttl_seconds)
            if result["task_queue_gate"]["status"] == "next_available":
                atomic_write_json(path, data)
            emit({"status": "PASS", "queue_path": str(path), **result})
        elif args.cmd == "update-status":
            data = load_queue(path)
            item = update_item_status(data, queue_id=args.queue_id, status=args.status, reason=args.reason)
            atomic_write_json(path, data)
            emit({"status": "PASS", "queue_path": str(path), "item": item, "queue_validation": validate_queue(data)})
        elif args.cmd == "open-editor":
            template_path = Path(args.template_path).expanduser() if args.template_path else default_editor_template_path()
            emit(
                open_editor_result(
                    path=path,
                    task_no=args.task_no or "",
                    template_path=template_path,
                    no_open=bool(args.no_open),
                    static_file=bool(args.static_file),
                    host=args.host,
                    port=args.port,
                    idle_timeout_seconds=args.idle_timeout_seconds,
                )
            )
        elif args.cmd == "serve-editor":
            template_path = Path(args.template_path).expanduser() if args.template_path else default_editor_template_path()
            result = serve_editor(
                path=path,
                task_no=args.task_no or "",
                template_path=template_path,
                host=args.host,
                port=args.port,
                token=args.token,
                ready_file=Path(args.ready_file).expanduser(),
                idle_timeout_seconds=args.idle_timeout_seconds,
            )
            emit(result)
        else:
            raise QueueError("unknown-command", args.cmd)
    except QueueError as exc:
        emit({"status": "FAIL", "error_code": exc.code, "error": exc.message})
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
