#!/usr/bin/env python3
"""Task-bound persistence for the Decision Gate.

This module is deliberately not a public entry point.  A trusted Wizard host
first mints an opaque task identity.  Decision evaluation then resolves the
single task record and its optional Session through a repository-scoped index;
caller-provided counters and Session roots never create authority.
"""

from __future__ import annotations

from contextlib import contextmanager
import csv
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
from typing import Any, Callable, Iterator, Mapping
import uuid


MAX_USER_INTERACTIONS = 10
TASK_SCHEMA_VERSION = 1
SESSION_SCHEMA_VERSION = 2
LOCK_TIMEOUT_SECONDS = 5.0
LOCK_LEASE_SECONDS = 30.0
TERMINAL_STATUSES = {"closed", "expired", "abandoned"}
LIFECYCLE_STATUSES = {"active", *TERMINAL_STATUSES}
HEX_32 = set("0123456789abcdef")
HEX_64 = HEX_32


class TaskBoundDecisionError(ValueError):
    """Raised when trusted task/session state is unavailable or invalid."""


def _now_datetime() -> datetime:
    return datetime.now(timezone.utc)


def _now() -> str:
    return _now_datetime().isoformat().replace("+00:00", "Z")


def _parse_time(value: Any) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise TaskBoundDecisionError("invalid lifecycle timestamp")
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise TaskBoundDecisionError("invalid lifecycle timestamp") from exc


def _stable_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def _sha256(value: Any) -> str:
    return hashlib.sha256(_stable_bytes(value)).hexdigest()


def _valid_hex(value: Any, length: int) -> bool:
    return (
        isinstance(value, str)
        and len(value) == length
        and all(character in HEX_64 for character in value)
    )


def _blocked(reason: str, *, count: int = 0, **extra: Any) -> dict[str, Any]:
    return {
        "status": "blocked",
        "reason": reason,
        "interaction_count": count,
        "maximum_user_interactions": MAX_USER_INTERACTIONS,
        **extra,
    }


def _canonical_repository(repository_root: Path | None) -> Path:
    if repository_root is None:
        raise TaskBoundDecisionError("repository_root is required")
    try:
        candidate = repository_root.expanduser().resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise TaskBoundDecisionError("repository_root is unavailable") from exc
    if not candidate.is_dir():
        raise TaskBoundDecisionError("repository_root must be a directory")
    completed = subprocess.run(
        ["git", "-C", str(candidate), "rev-parse", "--show-toplevel"],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if completed.returncode == 0 and completed.stdout.strip():
        return Path(completed.stdout.strip()).resolve(strict=True)
    return candidate


def repository_identity(repository_root: Path | None) -> tuple[Path, str]:
    repository = _canonical_repository(repository_root)
    completed = subprocess.run(
        [
            "git",
            "-C",
            str(repository),
            "rev-parse",
            "--path-format=absolute",
            "--git-common-dir",
        ],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    git_identity = (
        str(Path(completed.stdout.strip()).resolve())
        if completed.returncode == 0 and completed.stdout.strip()
        else "not-a-git-repository"
    )
    return repository, _sha256(
        {
            "canonical_repository_root": str(repository),
            "git_common_dir": git_identity,
        }
    )


def _runtime_root() -> Path:
    root = (
        Path(tempfile.gettempdir()) / "wuyong-decision-task-runtime-v2"
    ).resolve()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        root.chmod(0o700)
    except OSError:
        pass
    return root


def _task_path(repository_identity_sha256: str, task_id: str) -> Path:
    if not _valid_hex(repository_identity_sha256, 64):
        raise TaskBoundDecisionError("invalid repository identity")
    if not _valid_hex(task_id, 32):
        raise TaskBoundDecisionError("invalid task interaction identity")
    return (
        _runtime_root()
        / "tasks"
        / repository_identity_sha256
        / f"{task_id}.json"
    )


def _active_index_path(repository_identity_sha256: str, task_id: str) -> Path:
    return (
        _runtime_root()
        / "active"
        / repository_identity_sha256
        / f"{task_id}.json"
    )


def _session_path(session_id: str, root: Path) -> Path:
    if not _valid_hex(session_id, 32):
        raise TaskBoundDecisionError("invalid Decision Session id")
    return root / f"{session_id}.json"


def _inside_repository(path: Path, repository: Path) -> bool:
    try:
        path.resolve().relative_to(repository)
    except ValueError:
        return False
    return True


def _with_integrity(
    value: Mapping[str, Any],
    *,
    field: str,
) -> dict[str, Any]:
    result = dict(value)
    result.pop(field, None)
    result[field] = _sha256(result)
    return result


def _validate_integrity(
    value: Mapping[str, Any],
    *,
    field: str,
) -> None:
    expected = value.get(field)
    candidate = dict(value)
    candidate.pop(field, None)
    if not _valid_hex(expected, 64) or _sha256(candidate) != expected:
        raise TaskBoundDecisionError("Decision state integrity mismatch")


def _atomic_write(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    descriptor: int | None = None
    try:
        descriptor = os.open(
            temporary,
            os.O_CREAT | os.O_EXCL | os.O_WRONLY,
            0o600,
        )
        with os.fdopen(descriptor, "wb") as handle:
            descriptor = None
            handle.write(_stable_bytes(dict(value)) + b"\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if descriptor is not None:
            os.close(descriptor)
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass


def _pid_alive(pid: Any) -> bool:
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return False
    try:
        if os.name == "nt":
            completed = subprocess.run(
                ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            if completed.returncode != 0:
                return False
            return any(
                len(row) >= 2 and row[1] == str(pid)
                for row in csv.reader(completed.stdout.splitlines())
            )
        completed = subprocess.run(
            ["ps", "-p", str(pid), "-o", "pid="],
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        return completed.returncode == 0 and completed.stdout.strip() == str(pid)
    except OSError:
        # Unknown liveness is treated as active so recovery never steals a
        # potentially valid lock merely because the probe is unavailable.
        return True


def _lock_payload(owner_id: str) -> dict[str, Any]:
    now = time.time()
    return {
        "owner_id": owner_id,
        "pid": os.getpid(),
        "created_at_epoch": now,
        "expires_at_epoch": now + LOCK_LEASE_SECONDS,
    }


def _read_lock(lock: Path) -> dict[str, Any] | None:
    try:
        value = json.loads(lock.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return dict(value) if isinstance(value, Mapping) else None


def _try_reclaim_lock(lock: Path) -> bool:
    existing = _read_lock(lock)
    if not existing:
        return False
    pid = existing.get("pid")
    expires = existing.get("expires_at_epoch")
    expired = (
        isinstance(expires, (int, float))
        and not isinstance(expires, bool)
        and float(expires) <= time.time()
    )
    if _pid_alive(pid):
        return False
    if not expired and not isinstance(pid, int):
        return False
    quarantine = lock.with_name(f".{lock.name}.reclaimed.{uuid.uuid4().hex}")
    try:
        os.replace(lock, quarantine)
    except FileNotFoundError:
        return True
    try:
        quarantine.unlink()
    except FileNotFoundError:
        pass
    return True


@contextmanager
def state_lock(path: Path) -> Iterator[None]:
    """Lock one state file without stealing locks owned by live processes."""

    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = path.with_suffix(path.suffix + ".lock")
    owner_id = uuid.uuid4().hex
    deadline = time.monotonic() + LOCK_TIMEOUT_SECONDS
    acquired = False
    while not acquired:
        try:
            descriptor = os.open(
                lock,
                os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                0o600,
            )
        except FileExistsError as exc:
            if _try_reclaim_lock(lock):
                continue
            if time.monotonic() >= deadline:
                raise TaskBoundDecisionError(
                    "Decision state lock timeout"
                ) from exc
            time.sleep(0.01)
            continue
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(_stable_bytes(_lock_payload(owner_id)) + b"\n")
            handle.flush()
            os.fsync(handle.fileno())
        acquired = True
    try:
        yield
    finally:
        current = _read_lock(lock)
        if current and current.get("owner_id") == owner_id:
            try:
                lock.unlink()
            except FileNotFoundError:
                pass


def _read_object(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise TaskBoundDecisionError("Decision state is unavailable") from exc
    if not isinstance(value, Mapping):
        raise TaskBoundDecisionError("Decision state structure is invalid")
    return dict(value)


def _validated_task(
    repository_identity_sha256: str,
    task_interaction_id: str,
) -> tuple[Path, dict[str, Any]]:
    path = _task_path(repository_identity_sha256, task_interaction_id)
    task = _read_object(path)
    _validate_integrity(task, field="task_integrity_sha256")
    required = {
        "schema_version",
        "task_interaction_id",
        "repository_identity_sha256",
        "wizard_invocation_id",
        "created_by",
        "status",
        "interaction_count",
        "maximum_user_interactions",
        "created_at",
        "updated_at",
        "expires_at",
        "decision_session_id",
        "decision_session_root",
        "scope_session_id",
        "task_integrity_sha256",
    }
    if (
        set(task) != required
        or task.get("schema_version") != TASK_SCHEMA_VERSION
        or task.get("task_interaction_id") != task_interaction_id
        or task.get("repository_identity_sha256")
        != repository_identity_sha256
        or task.get("created_by") != "wizard-host-wrapper"
        or not _valid_hex(task.get("wizard_invocation_id"), 32)
        or task.get("status") not in LIFECYCLE_STATUSES
        or isinstance(task.get("interaction_count"), bool)
        or not isinstance(task.get("interaction_count"), int)
        or not 0
        <= task["interaction_count"]
        <= MAX_USER_INTERACTIONS
        or task.get("maximum_user_interactions")
        != MAX_USER_INTERACTIONS
    ):
        raise TaskBoundDecisionError(
            "trusted task interaction identity is invalid"
        )
    _parse_time(task["created_at"])
    _parse_time(task["updated_at"])
    _parse_time(task["expires_at"])
    return path, task


def _validated_session(path: Path, session_id: str) -> dict[str, Any]:
    session = _read_object(path)
    _validate_integrity(session, field="session_integrity_sha256")
    required = {
        "schema_version",
        "session_id",
        "task_interaction_id",
        "repository_identity_sha256",
        "wizard_invocation_id",
        "created_by",
        "scope_session_id",
        "status",
        "interaction_count",
        "maximum_user_interactions",
        "decision_fingerprints",
        "dedupe_index",
        "created_at",
        "updated_at",
        "expires_at",
        "session_integrity_sha256",
    }
    if (
        set(session) != required
        or session.get("schema_version") != SESSION_SCHEMA_VERSION
        or session.get("session_id") != session_id
        or session.get("status") not in LIFECYCLE_STATUSES
        or session.get("created_by") != "wizard-host-wrapper"
        or not isinstance(session.get("decision_fingerprints"), list)
        or not isinstance(session.get("dedupe_index"), Mapping)
        or session.get("maximum_user_interactions")
        != MAX_USER_INTERACTIONS
    ):
        raise TaskBoundDecisionError("Decision Session structure is invalid")
    return session


def _remove_active_index(
    repository_identity_sha256: str,
    task_interaction_id: str,
) -> None:
    path = _active_index_path(
        repository_identity_sha256,
        task_interaction_id,
    )
    if not path.exists():
        return
    with state_lock(path):
        try:
            path.unlink()
        except FileNotFoundError:
            pass


def _session_from_task(task: Mapping[str, Any]) -> tuple[Path, dict[str, Any]] | None:
    session_id = task.get("decision_session_id")
    session_root = task.get("decision_session_root")
    if session_id is None and session_root is None:
        return None
    if not _valid_hex(session_id, 32) or not isinstance(session_root, str):
        raise TaskBoundDecisionError("Decision task/session binding is invalid")
    path = _session_path(session_id, Path(session_root).resolve())
    session = _validated_session(path, session_id)
    for field in (
        "task_interaction_id",
        "repository_identity_sha256",
        "wizard_invocation_id",
    ):
        if session.get(field) != task.get(field):
            raise TaskBoundDecisionError(
                "Decision Session task binding mismatch"
            )
    return path, session


def _expire_task_if_needed(
    task_path: Path,
    task: dict[str, Any],
) -> dict[str, Any]:
    if task["status"] != "active":
        return task
    if _parse_time(task["expires_at"]) > _now_datetime():
        return task
    now = _now()
    task["status"] = "expired"
    task["updated_at"] = now
    session_pair = _session_from_task(task)
    if session_pair:
        session_path, session = session_pair
        with state_lock(session_path):
            current = _validated_session(
                session_path,
                str(task["decision_session_id"]),
            )
            current["status"] = "expired"
            current["updated_at"] = now
            _atomic_write(
                session_path,
                _with_integrity(
                    current,
                    field="session_integrity_sha256",
                ),
            )
    _atomic_write(
        task_path,
        _with_integrity(task, field="task_integrity_sha256"),
    )
    _remove_active_index(
        str(task["repository_identity_sha256"]),
        str(task["task_interaction_id"]),
    )
    return task


def create_task_identity(
    *,
    repository_root: Path,
    expires_in_seconds: float = 86400.0,
    scope_session_id: str | None = None,
) -> dict[str, Any]:
    if (
        isinstance(expires_in_seconds, bool)
        or not isinstance(expires_in_seconds, (int, float))
        or expires_in_seconds <= 0
    ):
        return _blocked("invalid_task_identity_expiry")
    try:
        _repository, repository_hash = repository_identity(repository_root)
        task_id = uuid.uuid4().hex
        wizard_invocation_id = uuid.uuid4().hex
        if scope_session_id is not None and not _valid_hex(
            scope_session_id,
            32,
        ):
            raise TaskBoundDecisionError("invalid Scope Session association")
        now_dt = _now_datetime()
        now = now_dt.isoformat().replace("+00:00", "Z")
        expires_at = (
            now_dt + timedelta(seconds=float(expires_in_seconds))
        ).isoformat().replace("+00:00", "Z")
        task = {
            "schema_version": TASK_SCHEMA_VERSION,
            "task_interaction_id": task_id,
            "repository_identity_sha256": repository_hash,
            "wizard_invocation_id": wizard_invocation_id,
            "created_by": "wizard-host-wrapper",
            "status": "active",
            "interaction_count": 0,
            "maximum_user_interactions": MAX_USER_INTERACTIONS,
            "created_at": now,
            "updated_at": now,
            "expires_at": expires_at,
            "decision_session_id": None,
            "decision_session_root": None,
            "scope_session_id": scope_session_id,
        }
        path = _task_path(repository_hash, task_id)
        with state_lock(path):
            if path.exists():
                raise TaskBoundDecisionError(
                    "task interaction identity collision"
                )
            _atomic_write(
                path,
                _with_integrity(task, field="task_integrity_sha256"),
            )
    except (OSError, TaskBoundDecisionError) as exc:
        return _blocked(
            "task_identity_creation_failed",
            detail=str(exc),
        )
    return {
        "status": "active",
        "task_interaction_id": task_id,
        "repository_identity_sha256": repository_hash,
        "wizard_invocation_id": wizard_invocation_id,
        "created_by": "wizard-host-wrapper",
        "interaction_count": 0,
        "maximum_user_interactions": MAX_USER_INTERACTIONS,
        "expires_at": expires_at,
        "scope_session_id": scope_session_id,
    }


def _load_bound_task(
    *,
    repository_root: Path | None,
    task_interaction_id: str | None,
) -> tuple[Path, dict[str, Any], Path, str]:
    repository, repository_hash = repository_identity(repository_root)
    if not _valid_hex(task_interaction_id, 32):
        raise TaskBoundDecisionError(
            "trusted task interaction identity is required"
        )
    task_path, task = _validated_task(
        repository_hash,
        str(task_interaction_id),
    )
    with state_lock(task_path):
        task_path, task = _validated_task(
            repository_hash,
            str(task_interaction_id),
        )
        task = _expire_task_if_needed(task_path, task)
    return task_path, task, repository, repository_hash


def _task_terminal_reason(task: Mapping[str, Any]) -> str:
    return f"decision_task_{task['status']}"


def get_interaction_state(
    *,
    repository_root: Path | None,
    task_interaction_id: str | None,
) -> dict[str, Any]:
    if task_interaction_id is None:
        return {
            "status": "not_created",
            "interaction_count": 0,
            "remaining_user_interactions": MAX_USER_INTERACTIONS,
            "maximum_user_interactions": MAX_USER_INTERACTIONS,
            "count_source": "default",
            "session_required": False,
            "task_interaction_id_bound": False,
        }
    try:
        _path, task, _repository, _repository_hash = _load_bound_task(
            repository_root=repository_root,
            task_interaction_id=task_interaction_id,
        )
    except (OSError, TaskBoundDecisionError) as exc:
        return {
            **_blocked(
                "trusted_task_interaction_identity_required",
                detail=str(exc),
            ),
            "remaining_user_interactions": MAX_USER_INTERACTIONS,
            "count_source": "default",
            "session_required": False,
            "task_interaction_id_bound": False,
        }
    count = int(task["interaction_count"])
    return {
        "status": str(task["status"]),
        "interaction_count": count,
        "remaining_user_interactions": MAX_USER_INTERACTIONS - count,
        "maximum_user_interactions": MAX_USER_INTERACTIONS,
        "count_source": (
            "decision_session"
            if task.get("decision_session_id")
            else "default"
        ),
        "session_required": bool(task.get("decision_session_id")),
        "task_interaction_id_bound": True,
        "task_interaction_id": task["task_interaction_id"],
        "repository_identity_sha256": task[
            "repository_identity_sha256"
        ],
        "decision_session_id": task.get("decision_session_id"),
    }


def _create_session(
    *,
    task_path: Path,
    task: dict[str, Any],
    session_root: Path,
    repository: Path,
) -> tuple[Path, dict[str, Any], dict[str, Any]]:
    root = session_root.expanduser().resolve()
    if _inside_repository(root, repository):
        raise TaskBoundDecisionError(
            "Decision Session root must be outside repository"
        )
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    now = _now()
    session_id = uuid.uuid4().hex
    session = {
        "schema_version": SESSION_SCHEMA_VERSION,
        "session_id": session_id,
        "task_interaction_id": task["task_interaction_id"],
        "repository_identity_sha256": task[
            "repository_identity_sha256"
        ],
        "wizard_invocation_id": task["wizard_invocation_id"],
        "created_by": task["created_by"],
        "scope_session_id": task.get("scope_session_id"),
        "status": "active",
        "interaction_count": int(task["interaction_count"]),
        "maximum_user_interactions": MAX_USER_INTERACTIONS,
        "decision_fingerprints": [],
        "dedupe_index": {},
        "created_at": now,
        "updated_at": now,
        "expires_at": task["expires_at"],
    }
    session_path = _session_path(session_id, root)
    with state_lock(session_path):
        _atomic_write(
            session_path,
            _with_integrity(
                session,
                field="session_integrity_sha256",
            ),
        )
    task["decision_session_id"] = session_id
    task["decision_session_root"] = str(root)
    task["updated_at"] = now
    _atomic_write(
        task_path,
        _with_integrity(task, field="task_integrity_sha256"),
    )
    active = {
        "schema_version": 1,
        "repository_identity_sha256": task[
            "repository_identity_sha256"
        ],
        "task_interaction_id": task["task_interaction_id"],
        "decision_session_id": session_id,
        "decision_session_root": str(root),
    }
    active = _with_integrity(active, field="index_integrity_sha256")
    index_path = _active_index_path(
        str(task["repository_identity_sha256"]),
        str(task["task_interaction_id"]),
    )
    with state_lock(index_path):
        _atomic_write(index_path, active)
    return session_path, session, task


def _decision_record(
    session: Mapping[str, Any],
    dedupe_sha256: str,
) -> dict[str, Any] | None:
    index = session.get("dedupe_index", {}).get(dedupe_sha256)
    records = session.get("decision_fingerprints")
    if index is None:
        return None
    if (
        isinstance(index, bool)
        or not isinstance(index, int)
        or index < 1
        or not isinstance(records, list)
        or index > len(records)
        or not isinstance(records[index - 1], Mapping)
    ):
        raise TaskBoundDecisionError("Decision dedupe index is invalid")
    record = dict(records[index - 1])
    if record.get("dedupe_key_sha256") != dedupe_sha256:
        raise TaskBoundDecisionError("Decision dedupe record mismatch")
    return record


def evaluate(
    request: Mapping[str, Any],
    *,
    normalize_request: Callable[[Mapping[str, Any]], dict[str, Any]],
    automatic_reason: Callable[[Mapping[str, Any]], str],
    task_interaction_id: str | None,
    decision_session_id: str | None,
    session_root: Path | None,
    repository_root: Path | None,
) -> dict[str, Any]:
    try:
        normalized = normalize_request(request)
    except Exception as exc:
        return _blocked("invalid_decision_request", detail=str(exc))
    automatic = automatic_reason(normalized)
    if automatic and task_interaction_id is None:
        return {
            "status": "auto_resolved",
            "reason": automatic,
            "interaction_count": 0,
            "maximum_user_interactions": MAX_USER_INTERACTIONS,
            "recommended_option": normalized["recommended_option"],
            "decision_session_id": None,
        }
    if not automatic and (
        not normalized["facts_checked"]
        or not normalized["blocking_reason"]
        or not normalized["evidence_insufficiency"]
        or not normalized["model_cannot_decide_reason"]
        or not normalized["answer_impact"]
        or not normalized["recommended_option_not_automatic_reason"]
        or not normalized["impact_on"]
    ):
        return _blocked("decision_evidence_incomplete")
    try:
        task_path, task, repository, _repository_hash = _load_bound_task(
            repository_root=repository_root,
            task_interaction_id=task_interaction_id,
        )
    except (OSError, TaskBoundDecisionError) as exc:
        return _blocked(
            "trusted_task_interaction_identity_required",
            detail=str(exc),
        )
    count = int(task["interaction_count"])
    if task["status"] != "active":
        return _blocked(
            _task_terminal_reason(task),
            count=count,
            task_interaction_id=task["task_interaction_id"],
        )
    root_hint = (
        session_root.expanduser().resolve()
        if session_root is not None
        else (Path(tempfile.gettempdir()) / "wuyong-decision-sessions")
    )
    if _inside_repository(root_hint, repository):
        return _blocked(
            "decision_session_root_inside_repository",
            count=count,
        )
    try:
        with state_lock(task_path):
            task_path, task = _validated_task(
                str(task["repository_identity_sha256"]),
                str(task["task_interaction_id"]),
            )
            task = _expire_task_if_needed(task_path, task)
            if task["status"] != "active":
                return _blocked(
                    _task_terminal_reason(task),
                    count=int(task["interaction_count"]),
                )
            session_pair = _session_from_task(task)
            if session_pair is None:
                if decision_session_id is not None:
                    return _blocked(
                        "decision_session_task_mismatch",
                        count=int(task["interaction_count"]),
                    )
                if automatic:
                    return {
                        "status": "auto_resolved",
                        "reason": automatic,
                        "interaction_count": int(
                            task["interaction_count"]
                        ),
                        "maximum_user_interactions": (
                            MAX_USER_INTERACTIONS
                        ),
                        "recommended_option": normalized[
                            "recommended_option"
                        ],
                        "decision_session_id": None,
                        "task_interaction_id": task[
                            "task_interaction_id"
                        ],
                    }
                session_path, session, task = _create_session(
                    task_path=task_path,
                    task=task,
                    session_root=root_hint,
                    repository=repository,
                )
            else:
                session_path, session = session_pair
                if (
                    decision_session_id is not None
                    and decision_session_id != session["session_id"]
                ):
                    return _blocked(
                        "decision_session_task_mismatch",
                        count=int(task["interaction_count"]),
                    )
            with state_lock(session_path):
                session = _validated_session(
                    session_path,
                    str(task["decision_session_id"]),
                )
                if session["status"] != "active":
                    return _blocked(
                        f"decision_session_{session['status']}",
                        count=int(session["interaction_count"]),
                    )
                count = int(session["interaction_count"])
                dedupe_sha = _sha256(normalized["dedupe_key"])
                record = _decision_record(session, dedupe_sha)
                if record is not None:
                    if record.get("status") == "resolved":
                        return {
                            "status": "auto_resolved",
                            "reason": "reuse_resolved",
                            "deduped": True,
                            "interaction_count": count,
                            "interaction_index": record[
                                "interaction_index"
                            ],
                            "maximum_user_interactions": (
                                MAX_USER_INTERACTIONS
                            ),
                            "decision_session_id": session["session_id"],
                            "task_interaction_id": task[
                                "task_interaction_id"
                            ],
                        }
                    if automatic:
                        summary = str(
                            normalized.get("resolution_summary")
                            or normalized["recommended_option"]
                        )
                        return resolve(
                            str(session["session_id"]),
                            str(normalized["dedupe_key"]),
                            summary,
                            task_interaction_id=str(
                                task["task_interaction_id"]
                            ),
                            repository_root=repository,
                        )
                    return {
                        "status": "needs_user_decision",
                        "reason": "duplicate_decision_reused",
                        "deduped": True,
                        "interaction_count": count,
                        "interaction_index": record[
                            "interaction_index"
                        ],
                        "maximum_user_interactions": (
                            MAX_USER_INTERACTIONS
                        ),
                        "decision_session_id": session["session_id"],
                        "task_interaction_id": task[
                            "task_interaction_id"
                        ],
                    }
                if automatic:
                    return {
                        "status": "auto_resolved",
                        "reason": automatic,
                        "interaction_count": count,
                        "maximum_user_interactions": (
                            MAX_USER_INTERACTIONS
                        ),
                        "recommended_option": normalized[
                            "recommended_option"
                        ],
                        "decision_session_id": session["session_id"],
                        "task_interaction_id": task[
                            "task_interaction_id"
                        ],
                    }
                if count >= MAX_USER_INTERACTIONS:
                    return _blocked(
                        "user_interaction_limit_reached",
                        count=count,
                        decision_session_id=session["session_id"],
                        task_interaction_id=task[
                            "task_interaction_id"
                        ],
                    )
                expected_index = count + 1
                if normalized["interaction_index"] != expected_index:
                    return _blocked(
                        "interaction_index_mismatch",
                        count=count,
                        expected_interaction_index=expected_index,
                        decision_session_id=session["session_id"],
                    )
                recorded_at = _now()
                session["interaction_count"] = expected_index
                session["decision_fingerprints"].append(
                    {
                        "decision_request_sha256": _sha256(normalized),
                        "decision_id_sha256": _sha256(
                            normalized["decision_id"]
                        ),
                        "dedupe_key_sha256": dedupe_sha,
                        "category": normalized["category"],
                        "interaction_index": expected_index,
                        "status": "needs_user_decision",
                        "recorded_at": recorded_at,
                    }
                )
                session["dedupe_index"][dedupe_sha] = expected_index
                session["updated_at"] = recorded_at
                _atomic_write(
                    session_path,
                    _with_integrity(
                        session,
                        field="session_integrity_sha256",
                    ),
                )
                task["interaction_count"] = expected_index
                task["updated_at"] = recorded_at
                _atomic_write(
                    task_path,
                    _with_integrity(
                        task,
                        field="task_integrity_sha256",
                    ),
                )
    except (OSError, TaskBoundDecisionError) as exc:
        return _blocked(
            "invalid_decision_session",
            count=count,
            detail=str(exc),
        )
    return {
        "status": "needs_user_decision",
        "reason": "user_decision_required",
        "deduped": False,
        "interaction_count": expected_index,
        "interaction_index": expected_index,
        "maximum_user_interactions": MAX_USER_INTERACTIONS,
        "decision_session_id": session["session_id"],
        "task_interaction_id": task["task_interaction_id"],
    }


def _receipt(
    *,
    session: Mapping[str, Any],
    record: Mapping[str, Any],
    selected_option_sha256: str,
    resolved_at: str,
) -> dict[str, Any]:
    receipt = {
        "decision_session_id": session["session_id"],
        "task_interaction_id": session["task_interaction_id"],
        "repository_identity_sha256": session[
            "repository_identity_sha256"
        ],
        "decision_id_sha256": record["decision_id_sha256"],
        "dedupe_key_sha256": record["dedupe_key_sha256"],
        "selected_option_sha256": selected_option_sha256,
        "interaction_index": record["interaction_index"],
        "resolved_at": resolved_at,
    }
    receipt["receipt_sha256"] = _sha256(receipt)
    return receipt


def resolve(
    decision_session_id: str,
    dedupe_key: str,
    resolution_summary: str,
    *,
    task_interaction_id: str | None,
    repository_root: Path | None,
) -> dict[str, Any]:
    normalized_dedupe = dedupe_key.strip() if isinstance(dedupe_key, str) else ""
    normalized_summary = (
        resolution_summary.strip()
        if isinstance(resolution_summary, str)
        else ""
    )
    if not normalized_dedupe or not normalized_summary:
        return _blocked("invalid_decision_resolution")
    try:
        task_path, task, _repository, _repository_hash = _load_bound_task(
            repository_root=repository_root,
            task_interaction_id=task_interaction_id,
        )
        if task["status"] != "active":
            return _blocked(
                _task_terminal_reason(task),
                count=int(task["interaction_count"]),
            )
        with state_lock(task_path):
            task_path, task = _validated_task(
                str(task["repository_identity_sha256"]),
                str(task["task_interaction_id"]),
            )
            pair = _session_from_task(task)
            if pair is None or task.get("decision_session_id") != decision_session_id:
                return _blocked(
                    "decision_session_task_mismatch",
                    count=int(task["interaction_count"]),
                )
            session_path, _session = pair
            with state_lock(session_path):
                session = _validated_session(
                    session_path,
                    decision_session_id,
                )
                if session["status"] != "active":
                    return _blocked(
                        f"decision_session_{session['status']}",
                        count=int(session["interaction_count"]),
                    )
                count = int(session["interaction_count"])
                record = _decision_record(
                    session,
                    _sha256(normalized_dedupe),
                )
                if record is None:
                    return _blocked(
                        "unknown_decision_dedupe_key",
                        count=count,
                    )
                selected_sha = _sha256(normalized_summary)
                if record.get("status") == "resolved":
                    receipt = record.get("resolution_receipt")
                    if (
                        not isinstance(receipt, Mapping)
                        or receipt.get("selected_option_sha256")
                        != selected_sha
                    ):
                        return _blocked(
                            "conflicting_decision_resolution",
                            count=count,
                        )
                    reason = "decision_already_resolved"
                elif record.get("status") == "needs_user_decision":
                    resolved_at = _now()
                    receipt = _receipt(
                        session=session,
                        record=record,
                        selected_option_sha256=selected_sha,
                        resolved_at=resolved_at,
                    )
                    index = int(record["interaction_index"]) - 1
                    session["decision_fingerprints"][index][
                        "status"
                    ] = "resolved"
                    session["decision_fingerprints"][index][
                        "resolution_receipt"
                    ] = receipt
                    session["updated_at"] = resolved_at
                    _atomic_write(
                        session_path,
                        _with_integrity(
                            session,
                            field="session_integrity_sha256",
                        ),
                    )
                    task["updated_at"] = resolved_at
                    _atomic_write(
                        task_path,
                        _with_integrity(
                            task,
                            field="task_integrity_sha256",
                        ),
                    )
                    reason = "decision_resolved"
                else:
                    raise TaskBoundDecisionError(
                        "Decision record status is invalid"
                    )
    except (OSError, TaskBoundDecisionError) as exc:
        return _blocked(
            "trusted_task_interaction_identity_required",
            detail=str(exc),
        )
    return {
        "status": "resolved",
        "reason": reason,
        "interaction_count": count,
        "maximum_user_interactions": MAX_USER_INTERACTIONS,
        "decision_session_id": decision_session_id,
        "task_interaction_id": task_interaction_id,
        "interaction_index": receipt["interaction_index"],
        "resolution_receipt": dict(receipt),
    }


def validate_resolution_receipt(
    receipt: Any,
    *,
    repository_root: Path | None,
    task_interaction_id: str | None,
) -> dict[str, Any]:
    if not isinstance(receipt, Mapping):
        return _blocked("invalid_decision_resolution_receipt")
    expected_fields = {
        "decision_session_id",
        "task_interaction_id",
        "repository_identity_sha256",
        "decision_id_sha256",
        "dedupe_key_sha256",
        "selected_option_sha256",
        "interaction_index",
        "resolved_at",
        "receipt_sha256",
    }
    candidate = dict(receipt)
    integrity = candidate.pop("receipt_sha256", None)
    if set(receipt) != expected_fields or not _valid_hex(integrity, 64):
        return _blocked("invalid_decision_resolution_receipt")
    if _sha256(candidate) != integrity:
        return _blocked("invalid_decision_resolution_receipt")
    try:
        _task_path_value, task, _repository, _repository_hash = (
            _load_bound_task(
                repository_root=repository_root,
                task_interaction_id=task_interaction_id,
            )
        )
        if (
            receipt.get("task_interaction_id")
            != task.get("task_interaction_id")
            or receipt.get("repository_identity_sha256")
            != task.get("repository_identity_sha256")
            or receipt.get("decision_session_id")
            != task.get("decision_session_id")
        ):
            raise TaskBoundDecisionError(
                "decision receipt task binding mismatch"
            )
        pair = _session_from_task(task)
        if pair is None:
            raise TaskBoundDecisionError(
                "decision receipt Session is unavailable"
            )
        _path, session = pair
        record = _decision_record(
            session,
            str(receipt.get("dedupe_key_sha256")),
        )
        if (
            record is None
            or record.get("status") != "resolved"
            or record.get("resolution_receipt") != dict(receipt)
        ):
            raise TaskBoundDecisionError(
                "decision receipt is not persisted"
            )
    except (OSError, TaskBoundDecisionError) as exc:
        return _blocked(
            "invalid_decision_resolution_receipt",
            detail=str(exc),
        )
    return {
        "status": "valid",
        "reason": "trusted_decision_resolution_receipt",
        "resolution_receipt": dict(receipt),
        "category": record.get("category"),
    }


def close_decision_session(
    *,
    repository_root: Path | None,
    task_interaction_id: str | None,
    lifecycle_status: str = "closed",
) -> dict[str, Any]:
    if lifecycle_status not in {"closed", "abandoned"}:
        return _blocked("invalid_decision_lifecycle_status")
    try:
        task_path, task, _repository, _repository_hash = _load_bound_task(
            repository_root=repository_root,
            task_interaction_id=task_interaction_id,
        )
        with state_lock(task_path):
            task_path, task = _validated_task(
                str(task["repository_identity_sha256"]),
                str(task["task_interaction_id"]),
            )
            if task["status"] in TERMINAL_STATUSES:
                if task["status"] != lifecycle_status:
                    return _blocked(
                        "decision_task_already_terminal",
                        count=int(task["interaction_count"]),
                    )
                return {
                    "status": lifecycle_status,
                    "reason": "decision_task_already_terminal",
                    "interaction_count": task["interaction_count"],
                }
            now = _now()
            pair = _session_from_task(task)
            if pair:
                session_path, _session = pair
                with state_lock(session_path):
                    current = _validated_session(
                        session_path,
                        str(task["decision_session_id"]),
                    )
                    current["status"] = lifecycle_status
                    current["updated_at"] = now
                    _atomic_write(
                        session_path,
                        _with_integrity(
                            current,
                            field="session_integrity_sha256",
                        ),
                    )
            task["status"] = lifecycle_status
            task["updated_at"] = now
            _atomic_write(
                task_path,
                _with_integrity(
                    task,
                    field="task_integrity_sha256",
                ),
            )
            _remove_active_index(
                str(task["repository_identity_sha256"]),
                str(task["task_interaction_id"]),
            )
    except (OSError, TaskBoundDecisionError) as exc:
        return _blocked(
            "trusted_task_interaction_identity_required",
            detail=str(exc),
        )
    return {
        "status": lifecycle_status,
        "reason": f"decision_task_{lifecycle_status}",
        "interaction_count": int(task["interaction_count"]),
        "maximum_user_interactions": MAX_USER_INTERACTIONS,
        "task_interaction_id": task["task_interaction_id"],
        "decision_session_id": task.get("decision_session_id"),
    }
