"""Single-writer SQLite state store for Supervisor sessions."""

from __future__ import annotations

import json
import os
import queue
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator

from .compat import dataclass
from .models import EvidenceRecord, Runtime, RuntimeStatus, Task, TaskResult, TaskStatus, utc_now_iso
from .process_liveness import pid_alive


SQLITE_BUSY_TIMEOUT_MS = 30000


@dataclass(slots=True)
class _WriteRequest:
    operation: Callable[[sqlite3.Connection], Any] | None
    done: threading.Event
    result: Any = None
    error: BaseException | None = None


class SupervisorStore:
    """SQLite store where all writes are serialized through one writer thread."""

    def __init__(self, db_path: Path, busy_timeout_ms: int = SQLITE_BUSY_TIMEOUT_MS):
        self.db_path = db_path
        self.lock_path = db_path.with_suffix(db_path.suffix + ".writer.lock")
        self.busy_timeout_ms = busy_timeout_ms
        self._queue: queue.Queue[_WriteRequest] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._started = threading.Event()
        self._startup_error: BaseException | None = None
        self._stopped = False
        self._lock_fd: int | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._acquire_writer_lock()
        self._queue = queue.Queue()
        self._started = threading.Event()
        self._startup_error = None
        self._stopped = False
        self._thread = threading.Thread(target=self._writer_loop, name="wuyong-supervisor-sqlite-writer", daemon=True)
        self._thread.start()
        self._started.wait(timeout=10)
        if self._startup_error is not None:
            self._release_writer_lock()
            raise RuntimeError(f"supervisor store failed to start: {self._startup_error}") from self._startup_error
        if not self._started.is_set():
            self._release_writer_lock()
            raise TimeoutError("supervisor store writer did not start")

    def stop(self) -> None:
        if self._stopped:
            return
        self._stopped = True
        if self._thread and self._thread.is_alive():
            request = _WriteRequest(operation=None, done=threading.Event())
            self._queue.put(request)
            request.done.wait(timeout=10)
            self._thread.join(timeout=10)
        self._thread = None
        self._release_writer_lock()

    def __enter__(self) -> "SupervisorStore":
        self.start()
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.stop()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=self.busy_timeout_ms / 1000)
        conn.row_factory = sqlite3.Row
        conn.execute(f"PRAGMA busy_timeout={self.busy_timeout_ms}")
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def _pid_alive(self, pid: int) -> bool:
        return pid_alive(pid)

    def _acquire_writer_lock(self) -> None:
        while True:
            try:
                self._lock_fd = os.open(str(self.lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(self._lock_fd, str(os.getpid()).encode("ascii"))
                return
            except FileExistsError as exc:
                try:
                    pid_text = self.lock_path.read_text(encoding="ascii").strip()
                    pid = int(pid_text) if pid_text else -1
                except (OSError, ValueError):
                    pid = -1
                if not self._pid_alive(pid):
                    try:
                        self.lock_path.unlink()
                    except FileNotFoundError:
                        pass
                    continue
                raise RuntimeError(
                    f"active supervisor SQLite writer already owns {self.db_path}; lock={self.lock_path} pid={pid}"
                ) from exc

    def _release_writer_lock(self) -> None:
        owned = self._lock_fd is not None
        if self._lock_fd is not None:
            try:
                os.close(self._lock_fd)
            finally:
                self._lock_fd = None
        try:
            if owned and self.lock_path.exists():
                self.lock_path.unlink()
        except OSError:
            pass

    def _writer_loop(self) -> None:
        conn: sqlite3.Connection | None = None
        try:
            conn = self._connect()
            self._init_schema(conn)
            conn.commit()
            self._started.set()
            while True:
                request = self._queue.get()
                if request.operation is None:
                    try:
                        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                        conn.commit()
                    finally:
                        request.done.set()
                    break
                try:
                    request.result = request.operation(conn)
                    conn.commit()
                except BaseException as exc:  # noqa: BLE001 - propagate through request.
                    conn.rollback()
                    request.error = exc
                finally:
                    request.done.set()
        except BaseException as exc:  # noqa: BLE001 - writer startup error.
            self._startup_error = exc
            self._started.set()
        finally:
            if conn is not None:
                conn.close()

    def _init_schema(self, conn: sqlite3.Connection) -> None:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                session_id TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                started_at TEXT NOT NULL,
                finished_at TEXT,
                metadata_json TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS runtimes (
                runtime_id TEXT PRIMARY KEY,
                provider TEXT NOT NULL,
                role TEXT NOT NULL,
                status TEXT NOT NULL,
                workspace_path TEXT NOT NULL,
                current_task_id TEXT,
                heartbeat_at TEXT NOT NULL,
                capabilities_json TEXT NOT NULL,
                max_concurrent_tasks INTEGER NOT NULL,
                metadata_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS tasks (
                task_id TEXT PRIMARY KEY,
                parent_task_id TEXT,
                title TEXT NOT NULL,
                role TEXT NOT NULL,
                status TEXT NOT NULL,
                priority INTEGER NOT NULL,
                allowed_paths_json TEXT NOT NULL,
                forbidden_paths_json TEXT NOT NULL,
                context_refs_json TEXT NOT NULL,
                success_criteria_json TEXT NOT NULL,
                assigned_runtime_id TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                attempt INTEGER NOT NULL,
                max_attempts INTEGER NOT NULL,
                metadata_json TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS task_results (
                task_id TEXT NOT NULL,
                runtime_id TEXT NOT NULL,
                status TEXT NOT NULL,
                summary TEXT NOT NULL,
                changed_files_json TEXT NOT NULL,
                commands_json TEXT NOT NULL,
                evidence_json TEXT NOT NULL,
                errors_json TEXT NOT NULL,
                started_at TEXT NOT NULL,
                finished_at TEXT NOT NULL,
                duration_seconds REAL NOT NULL,
                metadata_json TEXT NOT NULL DEFAULT '{}',
                PRIMARY KEY(task_id, runtime_id, finished_at)
            );
            CREATE TABLE IF NOT EXISTS evidence (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id TEXT NOT NULL,
                kind TEXT NOT NULL,
                path TEXT NOT NULL,
                description TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS store_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_type TEXT NOT NULL,
                task_id TEXT,
                runtime_id TEXT,
                created_at TEXT NOT NULL,
                body_json TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status);
            CREATE INDEX IF NOT EXISTS idx_runtimes_status ON runtimes(status);
            CREATE INDEX IF NOT EXISTS idx_evidence_task ON evidence(task_id);
            """
        )
        self._ensure_column(conn, "task_results", "metadata_json", "TEXT NOT NULL DEFAULT '{}'")

    def _ensure_column(self, conn: sqlite3.Connection, table: str, column: str, definition: str) -> None:
        columns = {str(row["name"]) for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        if column not in columns:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

    def enqueue_write(self, operation: Callable[[sqlite3.Connection], Any]) -> Any:
        if not self._thread or not self._thread.is_alive():
            raise RuntimeError("supervisor store must be started before writes")
        request = _WriteRequest(operation=operation, done=threading.Event())
        self._queue.put(request)
        request.done.wait()
        if request.error is not None:
            raise request.error
        return request.result

    @contextmanager
    def _read_conn(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(f"{self.db_path.resolve().as_uri()}?mode=ro", uri=True, timeout=self.busy_timeout_ms / 1000)
        conn.row_factory = sqlite3.Row
        conn.execute(f"PRAGMA busy_timeout={self.busy_timeout_ms}")
        try:
            yield conn
        finally:
            conn.close()

    def create_session(self, session_id: str, started_at: str, metadata: dict[str, Any] | None = None) -> None:
        def op(conn: sqlite3.Connection) -> None:
            conn.execute(
                """
                INSERT INTO sessions(session_id, status, started_at, finished_at, metadata_json)
                VALUES (?, 'running', ?, NULL, ?)
                ON CONFLICT(session_id) DO UPDATE SET
                  status='running',
                  started_at=excluded.started_at,
                  finished_at=NULL,
                  metadata_json=excluded.metadata_json
                """,
                (session_id, started_at, json.dumps(metadata or {}, ensure_ascii=False, sort_keys=True)),
            )

        self.enqueue_write(op)

    def finish_session(self, session_id: str, status: str, finished_at: str) -> None:
        self.enqueue_write(
            lambda conn: conn.execute(
                "UPDATE sessions SET status=?, finished_at=? WHERE session_id=?",
                (status, finished_at, session_id),
            )
        )

    def upsert_runtime(self, runtime: Runtime) -> None:
        data = runtime.to_dict()

        def op(conn: sqlite3.Connection) -> None:
            conn.execute(
                """
                INSERT INTO runtimes(runtime_id, provider, role, status, workspace_path, current_task_id,
                                     heartbeat_at, capabilities_json, max_concurrent_tasks, metadata_json, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(runtime_id) DO UPDATE SET
                  provider=excluded.provider,
                  role=excluded.role,
                  status=excluded.status,
                  workspace_path=excluded.workspace_path,
                  current_task_id=excluded.current_task_id,
                  heartbeat_at=excluded.heartbeat_at,
                  capabilities_json=excluded.capabilities_json,
                  max_concurrent_tasks=excluded.max_concurrent_tasks,
                  metadata_json=excluded.metadata_json,
                  updated_at=excluded.updated_at
                """,
                (
                    data["runtime_id"],
                    data["provider"],
                    data["role"],
                    data["status"],
                    data["workspace_path"],
                    data["current_task_id"],
                    data["heartbeat_at"],
                    json.dumps(data["capabilities"], ensure_ascii=False, sort_keys=True),
                    data["max_concurrent_tasks"],
                    json.dumps(data["metadata"], ensure_ascii=False, sort_keys=True),
                    utc_now_iso(),
                ),
            )

        self.enqueue_write(op)

    def update_runtime_status(
        self,
        runtime_id: str,
        status: RuntimeStatus,
        current_task_id: str | None = None,
        heartbeat_at: str | None = None,
    ) -> None:
        def op(conn: sqlite3.Connection) -> None:
            conn.execute(
                "UPDATE runtimes SET status=?, current_task_id=?, heartbeat_at=COALESCE(?, heartbeat_at), updated_at=? WHERE runtime_id=?",
                (status.value, current_task_id, heartbeat_at, utc_now_iso(), runtime_id),
            )

        self.enqueue_write(op)

    def create_task(self, task: Task) -> None:
        data = task.to_dict()

        def op(conn: sqlite3.Connection) -> None:
            conn.execute(
                """
                INSERT INTO tasks(task_id, parent_task_id, title, role, status, priority, allowed_paths_json,
                                  forbidden_paths_json, context_refs_json, success_criteria_json, assigned_runtime_id,
                                  created_at, updated_at, attempt, max_attempts, metadata_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(task_id) DO UPDATE SET
                  title=excluded.title,
                  role=excluded.role,
                  status=excluded.status,
                  priority=excluded.priority,
                  allowed_paths_json=excluded.allowed_paths_json,
                  forbidden_paths_json=excluded.forbidden_paths_json,
                  context_refs_json=excluded.context_refs_json,
                  success_criteria_json=excluded.success_criteria_json,
                  assigned_runtime_id=excluded.assigned_runtime_id,
                  updated_at=excluded.updated_at,
                  attempt=excluded.attempt,
                  max_attempts=excluded.max_attempts,
                  metadata_json=excluded.metadata_json
                """,
                (
                    data["task_id"],
                    data["parent_task_id"],
                    data["title"],
                    data["role"],
                    data["status"],
                    data["priority"],
                    json.dumps(data["allowed_paths"], ensure_ascii=False, sort_keys=True),
                    json.dumps(data["forbidden_paths"], ensure_ascii=False, sort_keys=True),
                    json.dumps(data["context_refs"], ensure_ascii=False, sort_keys=True),
                    json.dumps(data["success_criteria"], ensure_ascii=False, sort_keys=True),
                    data["assigned_runtime_id"],
                    data["created_at"],
                    data["updated_at"],
                    data["attempt"],
                    data["max_attempts"],
                    json.dumps(data["metadata"], ensure_ascii=False, sort_keys=True),
                ),
            )

        self.enqueue_write(op)

    def claim_task(self, task_id: str, runtime_id: str) -> bool:
        def op(conn: sqlite3.Connection) -> bool:
            now = utc_now_iso()
            cursor = conn.execute(
                """
                UPDATE tasks
                SET status=?, assigned_runtime_id=?, attempt=attempt + 1, updated_at=?
                WHERE task_id=? AND status=?
                """,
                (
                    TaskStatus.CLAIMED.value,
                    runtime_id,
                    now,
                    task_id,
                    TaskStatus.PENDING.value,
                ),
            )
            if cursor.rowcount:
                conn.execute(
                    "UPDATE runtimes SET status=?, current_task_id=?, updated_at=? WHERE runtime_id=?",
                    (RuntimeStatus.RUNNING.value, task_id, now, runtime_id),
                )
                return True
            return False

        return bool(self.enqueue_write(op))

    def update_task_status(
        self,
        task_id: str,
        status: TaskStatus,
        assigned_runtime_id: str | None = None,
        metadata_update: dict[str, Any] | None = None,
    ) -> None:
        def op(conn: sqlite3.Connection) -> None:
            row = conn.execute("SELECT metadata_json FROM tasks WHERE task_id=?", (task_id,)).fetchone()
            metadata = json.loads(row["metadata_json"]) if row else {}
            metadata.update(metadata_update or {})
            conn.execute(
                "UPDATE tasks SET status=?, assigned_runtime_id=?, updated_at=?, metadata_json=? WHERE task_id=?",
                (status.value, assigned_runtime_id, utc_now_iso(), json.dumps(metadata, ensure_ascii=False, sort_keys=True), task_id),
            )

        self.enqueue_write(op)

    def complete_task(self, task_id: str) -> None:
        def op(conn: sqlite3.Connection) -> None:
            now = utc_now_iso()
            row = conn.execute("SELECT assigned_runtime_id FROM tasks WHERE task_id=?", (task_id,)).fetchone()
            runtime_id = row["assigned_runtime_id"] if row else None
            conn.execute(
                "UPDATE tasks SET status=?, assigned_runtime_id=NULL, updated_at=? WHERE task_id=?",
                (TaskStatus.DONE.value, now, task_id),
            )
            if runtime_id:
                conn.execute(
                    "UPDATE runtimes SET status=?, current_task_id=NULL, heartbeat_at=?, updated_at=? WHERE runtime_id=?",
                    (RuntimeStatus.IDLE.value, now, now, runtime_id),
                )

        self.enqueue_write(op)

    def record_task_result(self, result: TaskResult) -> None:
        data = result.to_dict()

        def op(conn: sqlite3.Connection) -> None:
            conn.execute(
                """
                INSERT OR REPLACE INTO task_results(task_id, runtime_id, status, summary, changed_files_json, commands_json,
                                                    evidence_json, errors_json, started_at, finished_at, duration_seconds,
                                                    metadata_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    data["task_id"],
                    data["runtime_id"],
                    data["status"],
                    data["summary"],
                    json.dumps(data["changed_files"], ensure_ascii=False, sort_keys=True),
                    json.dumps(data["commands"], ensure_ascii=False, sort_keys=True),
                    json.dumps(data["evidence"], ensure_ascii=False, sort_keys=True),
                    json.dumps(data["errors"], ensure_ascii=False, sort_keys=True),
                    data["started_at"],
                    data["finished_at"],
                    data["duration_seconds"],
                    json.dumps(data.get("metadata") or {}, ensure_ascii=False, sort_keys=True),
                ),
            )
            conn.execute(
                "INSERT INTO store_events(event_type, task_id, runtime_id, created_at, body_json) VALUES (?, ?, ?, ?, ?)",
                (
                    "task_result_recorded",
                    data["task_id"],
                    data["runtime_id"],
                    utc_now_iso(),
                    json.dumps({"status": data["status"]}, ensure_ascii=False, sort_keys=True),
                ),
            )

        self.enqueue_write(op)

    def record_evidence(self, evidence: EvidenceRecord) -> None:
        data = evidence.to_dict()

        def op(conn: sqlite3.Connection) -> None:
            conn.execute(
                "INSERT INTO evidence(task_id, kind, path, description, status, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    data["task_id"],
                    data["kind"],
                    data["path"],
                    data["description"],
                    data["status"],
                    data["created_at"],
                ),
            )

        self.enqueue_write(op)

    def checkpoint(self) -> None:
        self.enqueue_write(lambda conn: conn.execute("PRAGMA wal_checkpoint(PASSIVE)"))

    def get_session_snapshot(self) -> dict[str, Any]:
        with self._read_conn() as conn:
            sessions = [dict(row) for row in conn.execute("SELECT * FROM sessions ORDER BY started_at").fetchall()]
            runtimes = [self._runtime_row(row) for row in conn.execute("SELECT * FROM runtimes ORDER BY runtime_id").fetchall()]
            tasks = [self._task_row(row) for row in conn.execute("SELECT * FROM tasks ORDER BY priority, task_id").fetchall()]
            results = [self._result_row(row) for row in conn.execute("SELECT * FROM task_results ORDER BY finished_at, task_id").fetchall()]
            evidence = [dict(row) for row in conn.execute("SELECT task_id, kind, path, description, status, created_at FROM evidence ORDER BY id").fetchall()]
        return {
            "sessions": sessions,
            "runtimes": runtimes,
            "tasks": tasks,
            "task_results": results,
            "evidence": evidence,
        }

    def get_session_metadata(self, session_id: str) -> dict[str, Any]:
        if not self.db_path.exists():
            return {}
        with self._read_conn() as conn:
            row = conn.execute("SELECT metadata_json FROM sessions WHERE session_id=?", (session_id,)).fetchone()
        if not row:
            return {}
        try:
            metadata = json.loads(row["metadata_json"])
        except json.JSONDecodeError:
            return {}
        return metadata if isinstance(metadata, dict) else {}

    def get_task(self, task_id: str) -> Task | None:
        with self._read_conn() as conn:
            row = conn.execute("SELECT * FROM tasks WHERE task_id=?", (task_id,)).fetchone()
        return Task.from_dict(self._task_row(row)) if row else None

    def get_runtime(self, runtime_id: str) -> Runtime | None:
        with self._read_conn() as conn:
            row = conn.execute("SELECT * FROM runtimes WHERE runtime_id=?", (runtime_id,)).fetchone()
        return Runtime.from_dict(self._runtime_row(row)) if row else None

    def task_is_assigned_to_runtime(self, task_id: str, runtime_id: str) -> bool:
        with self._read_conn() as conn:
            row = conn.execute(
                "SELECT status, assigned_runtime_id FROM tasks WHERE task_id=?",
                (task_id,),
            ).fetchone()
        if not row:
            return False
        return row["assigned_runtime_id"] == runtime_id and row["status"] in {TaskStatus.CLAIMED.value, TaskStatus.RUNNING.value}

    def detach_runtime_current_task(self, runtime_id: str, status: RuntimeStatus | None = None) -> None:
        def op(conn: sqlite3.Connection) -> None:
            if status is None:
                conn.execute(
                    "UPDATE runtimes SET current_task_id=NULL, updated_at=? WHERE runtime_id=?",
                    (utc_now_iso(), runtime_id),
                )
            else:
                conn.execute(
                    "UPDATE runtimes SET status=?, current_task_id=NULL, updated_at=? WHERE runtime_id=?",
                    (status.value, utc_now_iso(), runtime_id),
                )

        self.enqueue_write(op)

    def list_tasks(self) -> list[Task]:
        return [Task.from_dict(item) for item in self.get_session_snapshot()["tasks"]]

    def list_runtimes(self) -> list[Runtime]:
        return [Runtime.from_dict(item) for item in self.get_session_snapshot()["runtimes"]]

    def _runtime_row(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "runtime_id": row["runtime_id"],
            "provider": row["provider"],
            "role": row["role"],
            "status": row["status"],
            "workspace_path": row["workspace_path"],
            "current_task_id": row["current_task_id"],
            "heartbeat_at": row["heartbeat_at"],
            "capabilities": json.loads(row["capabilities_json"]),
            "max_concurrent_tasks": row["max_concurrent_tasks"],
            "metadata": json.loads(row["metadata_json"]),
        }

    def _task_row(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "task_id": row["task_id"],
            "parent_task_id": row["parent_task_id"],
            "title": row["title"],
            "role": row["role"],
            "status": row["status"],
            "priority": row["priority"],
            "allowed_paths": json.loads(row["allowed_paths_json"]),
            "forbidden_paths": json.loads(row["forbidden_paths_json"]),
            "context_refs": json.loads(row["context_refs_json"]),
            "success_criteria": json.loads(row["success_criteria_json"]),
            "assigned_runtime_id": row["assigned_runtime_id"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "attempt": row["attempt"],
            "max_attempts": row["max_attempts"],
            "metadata": json.loads(row["metadata_json"]),
        }

    def _result_row(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "task_id": row["task_id"],
            "runtime_id": row["runtime_id"],
            "status": row["status"],
            "summary": row["summary"],
            "changed_files": json.loads(row["changed_files_json"]),
            "commands": json.loads(row["commands_json"]),
            "evidence": json.loads(row["evidence_json"]),
            "errors": json.loads(row["errors_json"]),
            "started_at": row["started_at"],
            "finished_at": row["finished_at"],
            "duration_seconds": row["duration_seconds"],
            "metadata": json.loads(row["metadata_json"]) if "metadata_json" in row.keys() else {},
        }
