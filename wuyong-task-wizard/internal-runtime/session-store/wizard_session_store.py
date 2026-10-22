#!/usr/bin/env python3
"""Persist bounded Wizard session context and intermediate artifact manifests."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys
import threading
import time
from typing import Any, Iterator, Mapping
import uuid


SESSION_SCHEMA = "wuyong-wizard-session/v1"
STATE_SCHEMA = "wuyong-wizard-session-state/v2"
LEGACY_STATE_SCHEMA = "wuyong-wizard-session-state/v1"
MANIFEST_SCHEMA = "wuyong-wizard-session-artifact-manifest/v1"
PRUNE_SCHEMA = "wuyong-wizard-session-prune-intent/v1"
SESSION_NAMESPACE = "wizard-sessions"
RETENTION_LIMIT = 3
LOCK_TIMEOUT_SECONDS = 5.0
SUMMARY_LIMIT = 64 * 1024
DEFAULT_CONTEXT_LIMIT = 10 * 1024 * 1024
MIN_CONTEXT_LIMIT = 256 * 1024
MAX_CONTEXT_LIMIT = 256 * 1024 * 1024
NODE_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z")
CONTROL_FILE_LIMIT = 1024 * 1024
ARTIFACT_FILE_LIMIT = 64 * 1024 * 1024
ARTIFACT_TOTAL_LIMIT = 256 * 1024 * 1024
SESSION_ID_RE = re.compile(r"[0-9]{8}T[0-9]{12}Z-[0-9a-f]{12}\Z")
FINAL_STATUSES = {"pass", "partial", "blocked", "unverified", "waived_by_user"}
TEXT_SUFFIXES = {
    ".csv", ".html", ".json", ".jsonl", ".log", ".md", ".ps1", ".py",
    ".sh", ".svg", ".txt", ".xml", ".yaml", ".yml",
}
MEDIA_TYPES = {
    ".csv": "text/csv",
    ".html": "text/html",
    ".json": "application/json",
    ".jsonl": "application/x-ndjson",
    ".log": "text/plain",
    ".md": "text/markdown",
    ".svg": "image/svg+xml",
    ".txt": "text/plain",
    ".xml": "application/xml",
    ".yaml": "application/yaml",
    ".yml": "application/yaml",
}
SECRET_ASSIGNMENT_RE = re.compile(
    r"(?i)\b(password|passwd|pwd|token|secret|api[_-]?key|authorization|cookie|private[_-]?key)\b"
    r"\s*[:=]\s*(?:\"[^\"]+\"|'[^']+'|[^\s,;]+)"
)
BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+")
PRIVATE_KEY_RE = re.compile(
    r"-----BEGIN [^-]*PRIVATE KEY-----.*?-----END [^-]*PRIVATE KEY-----",
    re.DOTALL,
)
RAW_MARKERS = ("BEGIN RAW LOG", "BEGIN RAW JSON", "BEGIN RAW SCREENSHOT")


class SessionStoreError(ValueError):
    """The session store could not prove a safe persistence or cleanup action."""


_THREAD_LOCKS: dict[str, threading.Lock] = {}
_THREAD_LOCKS_GUARD = threading.Lock()


def stable_json_bytes(value: Any) -> bytes:
    return (
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")


def sha256_bytes(value: bytes) -> str:
    return "sha256:" + hashlib.sha256(value).hexdigest()


def _with_integrity(value: Mapping[str, Any]) -> dict[str, Any]:
    result = dict(value)
    result["integrity_sha256"] = sha256_bytes(stable_json_bytes(result))
    return result


def _validate_integrity(value: Mapping[str, Any], *, label: str) -> None:
    claimed = value.get("integrity_sha256")
    material = dict(value)
    material.pop("integrity_sha256", None)
    if claimed != sha256_bytes(stable_json_bytes(material)):
        raise SessionStoreError(f"{label} integrity mismatch")


def _utc(value: datetime | None = None) -> datetime:
    current = value or datetime.now(timezone.utc)
    if current.tzinfo is None or current.utcoffset() is None:
        raise SessionStoreError("session time must be timezone-aware")
    return current.astimezone(timezone.utc)


def _timestamp(value: datetime | None = None) -> str:
    return _utc(value).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _parse_timestamp(value: Any, *, label: str) -> datetime:
    if not isinstance(value, str) or not value.endswith("Z"):
        raise SessionStoreError(f"{label} must be a canonical UTC timestamp")
    try:
        parsed = datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError as exc:
        raise SessionStoreError(f"{label} is invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise SessionStoreError(f"{label} must use UTC")
    canonical = parsed.isoformat(timespec="microseconds").replace("+00:00", "Z")
    if value != canonical:
        raise SessionStoreError(f"{label} is not canonical")
    return parsed


def _is_reparse(path: Path) -> bool:
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode):
        return True
    marker = int(getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))
    attributes = int(getattr(info, "st_file_attributes", 0))
    return bool(marker and attributes & marker)


def _existing_ancestors(path: Path) -> list[Path]:
    current = path.absolute()
    result: list[Path] = []
    while True:
        if current.exists() or current.is_symlink():
            result.append(current)
        if current.parent == current:
            break
        current = current.parent
    return list(reversed(result))


def _canonical_working_directory(raw: str | Path | None) -> Path:
    candidate = Path(raw) if raw is not None else Path.cwd()
    lexical = Path(os.path.abspath(os.fspath(candidate.expanduser())))
    for ancestor in _existing_ancestors(lexical):
        if _is_reparse(ancestor):
            raise SessionStoreError(
                f"working directory contains a link or reparse point: {ancestor}"
            )
    if not lexical.exists() or not lexical.is_dir():
        raise SessionStoreError("working directory must be an existing directory")
    resolved = lexical.resolve(strict=True)
    if os.path.normcase(os.fspath(resolved)) != os.path.normcase(os.fspath(lexical)):
        raise SessionStoreError("working directory canonical identity mismatch")
    return lexical


def _ensure_plain_directory(path: Path, *, create: bool = False) -> Path:
    if create:
        try:
            path.mkdir(mode=0o700)
        except FileExistsError:
            pass
    try:
        info = path.lstat()
    except FileNotFoundError as exc:
        raise SessionStoreError(f"required directory is missing: {path}") from exc
    if _is_reparse(path) or not stat.S_ISDIR(info.st_mode):
        raise SessionStoreError(f"directory is not a plain local directory: {path}")
    return path


def _store_roots(working_directory: Path) -> tuple[Path, Path]:
    context_root = working_directory / "codex_context"
    artifact_root = working_directory / "codex_artifact"
    _ensure_plain_directory(context_root, create=True)
    _ensure_plain_directory(artifact_root, create=True)
    context_sessions = context_root / SESSION_NAMESPACE
    artifact_sessions = artifact_root / SESSION_NAMESPACE
    _ensure_plain_directory(context_sessions, create=True)
    _ensure_plain_directory(artifact_sessions, create=True)
    return context_sessions, artifact_sessions


def _plain_file_stat(path: Path, *, label: str) -> os.stat_result:
    try:
        info = path.lstat()
    except FileNotFoundError as exc:
        raise SessionStoreError(f"{label} is missing") from exc
    if _is_reparse(path) or not stat.S_ISREG(info.st_mode):
        raise SessionStoreError(f"{label} must be a plain regular file")
    return info


def _read_plain_bytes(path: Path, *, limit: int, label: str) -> bytes:
    before = _plain_file_stat(path, label=label)
    if before.st_size > limit:
        raise SessionStoreError(f"{label} exceeds {limit} bytes")
    with path.open("rb") as stream:
        value = stream.read(limit + 1)
    after = _plain_file_stat(path, label=label)
    identity_before = (
        before.st_dev, before.st_ino, before.st_size,
        getattr(before, "st_mtime_ns", 0),
    )
    identity_after = (
        after.st_dev, after.st_ino, after.st_size,
        getattr(after, "st_mtime_ns", 0),
    )
    if identity_before != identity_after:
        raise SessionStoreError(f"{label} changed while being read")
    if len(value) > limit:
        raise SessionStoreError(f"{label} exceeds {limit} bytes")
    return value


def _read_json(path: Path, *, label: str) -> dict[str, Any]:
    try:
        value = json.loads(
            _read_plain_bytes(path, limit=CONTROL_FILE_LIMIT, label=label).decode("utf-8")
        )
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SessionStoreError(f"{label} must be UTF-8 JSON") from exc
    if not isinstance(value, dict):
        raise SessionStoreError(f"{label} must be a JSON object")
    return value


def _atomic_write(path: Path, value: bytes) -> None:
    _ensure_plain_directory(path.parent)
    if path.exists() or path.is_symlink():
        _plain_file_stat(path, label=str(path))
    # Extension-sensitive Windows filters can place .tmp and .json/.md on
    # different virtual volumes even in one directory (WinError 17). Keep
    # the destination suffix and retain atomic replace; never copy over state.
    temporary = path.parent / f".{path.name}.{uuid.uuid4().hex}.tmp{path.suffix}"
    descriptor: int | None = None
    try:
        descriptor = os.open(
            temporary,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0),
            0o600,
        )
        with os.fdopen(descriptor, "wb", closefd=True) as stream:
            descriptor = None
            stream.write(value)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        if os.name == "posix" and hasattr(os, "O_DIRECTORY"):
            directory_fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
    finally:
        if descriptor is not None:
            os.close(descriptor)
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass


def _thread_lock(path: Path) -> threading.Lock:
    key = os.path.normcase(os.path.abspath(os.fspath(path)))
    with _THREAD_LOCKS_GUARD:
        return _THREAD_LOCKS.setdefault(key, threading.Lock())


@contextmanager
def _runtime_lock(context_sessions: Path) -> Iterator[None]:
    lock_path = context_sessions / ".retention.lock"
    local_lock = _thread_lock(lock_path)
    if not local_lock.acquire(timeout=LOCK_TIMEOUT_SECONDS):
        raise SessionStoreError("Wizard session lock timeout")
    stream = None
    locked = False
    try:
        if lock_path.exists() or lock_path.is_symlink():
            _plain_file_stat(lock_path, label="Wizard session lock")
        flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0)
        flags |= getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(lock_path, flags, 0o600)
        try:
            opened = os.fstat(descriptor)
            visible = lock_path.lstat()
            visible_reparse = stat.S_ISLNK(visible.st_mode) or bool(
                int(getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))
                and int(getattr(visible, "st_file_attributes", 0))
                & int(getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))
            )
            if (
                visible_reparse
                or not stat.S_ISREG(opened.st_mode)
                or not stat.S_ISREG(visible.st_mode)
                or (opened.st_dev, opened.st_ino) != (visible.st_dev, visible.st_ino)
            ):
                raise SessionStoreError("Wizard session lock identity is unsafe")
            stream = os.fdopen(descriptor, "r+b", closefd=True)
            descriptor = -1
        finally:
            if descriptor >= 0:
                os.close(descriptor)
        if stream.seek(0, os.SEEK_END) == 0:
            stream.write(b"\0")
            stream.flush()
            os.fsync(stream.fileno())
        stream.seek(0)
        deadline = time.monotonic() + LOCK_TIMEOUT_SECONDS
        while True:
            try:
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                locked = True
                break
            except OSError as exc:
                if time.monotonic() >= deadline:
                    raise SessionStoreError("Wizard session lock timeout") from exc
                time.sleep(0.025)
        yield
    finally:
        if stream is not None and locked:
            stream.seek(0)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
        if stream is not None:
            stream.close()
        local_lock.release()


def _validate_session_id(value: Any) -> str:
    session_id = str(value or "")
    if not SESSION_ID_RE.fullmatch(session_id):
        raise SessionStoreError("session_id is invalid")
    return session_id


def _session_id(created_at: datetime, nonce: str | None = None) -> str:
    suffix = str(nonce or uuid.uuid4().hex[:12]).lower()
    if not re.fullmatch(r"[0-9a-f]{12}", suffix):
        raise SessionStoreError("session nonce is invalid")
    return created_at.strftime("%Y%m%dT%H%M%S%fZ-") + suffix


def _marker(working_directory: Path, session_id: str, created_at: datetime) -> dict[str, Any]:
    return _with_integrity(
        {
            "schema_version": SESSION_SCHEMA,
            "session_id": session_id,
            "created_at": _timestamp(created_at),
            "working_directory": str(working_directory),
            "namespace": SESSION_NAMESPACE,
            "retention_limit": RETENTION_LIMIT,
        }
    )


def _load_marker(directory: Path, working_directory: Path, session_id: str) -> dict[str, Any]:
    _ensure_plain_directory(directory)
    marker = _read_json(directory / ".wuyong-session.json", label="Wizard session marker")
    expected = {
        "schema_version", "session_id", "created_at", "working_directory",
        "namespace", "retention_limit", "integrity_sha256",
    }
    if set(marker) != expected:
        raise SessionStoreError("Wizard session marker fields are invalid")
    _validate_integrity(marker, label="Wizard session marker")
    if marker.get("schema_version") != SESSION_SCHEMA:
        raise SessionStoreError("Wizard session marker schema is invalid")
    if marker.get("session_id") != session_id:
        raise SessionStoreError("Wizard session marker identity mismatch")
    if marker.get("working_directory") != str(working_directory):
        raise SessionStoreError("Wizard session working directory mismatch")
    if marker.get("namespace") != SESSION_NAMESPACE or marker.get("retention_limit") != RETENTION_LIMIT:
        raise SessionStoreError("Wizard session retention contract mismatch")
    _parse_timestamp(marker.get("created_at"), label="Wizard session created_at")
    return marker


def _session_paths(
    context_sessions: Path,
    artifact_sessions: Path,
    session_id: str,
) -> tuple[Path, Path]:
    safe_id = _validate_session_id(session_id)
    return context_sessions / safe_id, artifact_sessions / safe_id


def _discover_sessions(
    working_directory: Path,
    context_sessions: Path,
    artifact_sessions: Path,
    *,
    excluded_session_ids: set[str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    names: set[str] = set()
    for root in (context_sessions, artifact_sessions):
        for entry in root.iterdir():
            if SESSION_ID_RE.fullmatch(entry.name):
                names.add(entry.name)
    sessions: list[dict[str, Any]] = []
    warnings: list[dict[str, str]] = []
    for session_id in sorted(names - (excluded_session_ids or set())):
        context_dir, artifact_dir = _session_paths(context_sessions, artifact_sessions, session_id)
        try:
            context_marker = _load_marker(context_dir, working_directory, session_id)
            artifact_marker = _load_marker(artifact_dir, working_directory, session_id)
            if stable_json_bytes(context_marker) != stable_json_bytes(artifact_marker):
                raise SessionStoreError("paired Wizard session markers differ")
            state = _load_state(context_dir, artifact_dir, session_id)
            if state.get("created_at") != context_marker.get("created_at"):
                raise SessionStoreError("Wizard session state creation identity mismatch")
            _ensure_plain_directory(artifact_dir / "files")
            _validate_plain_tree(context_dir)
            _validate_plain_tree(artifact_dir)
            sessions.append(
                {
                    "session_id": session_id,
                    "created_at": context_marker["created_at"],
                    "marker": context_marker,
                    "context_directory": context_dir,
                    "artifact_directory": artifact_dir,
                    "state": state,
                }
            )
        except (OSError, ValueError, TypeError, RecursionError) as exc:
            # Malformed control data may also fail JSON depth, Unicode or
            # field-type checks. This boundary performs no cleanup writes.
            warnings.append(_history_warning(session_id, "discovery", exc))
    sessions.sort(key=lambda item: (_parse_timestamp(item["created_at"], label="created_at"), item["session_id"]))
    return sessions, warnings


def _history_warning(session_id: str, phase: str, exc: Exception) -> dict[str, str]:
    return {
        "session_id": session_id,
        "phase": phase,
        # POSIX filenames can contain surrogateescaped bytes; diagnostics
        # must remain serializable without changing canonical store encoding.
        "detail": str(exc).encode("utf-8", "backslashreplace").decode("utf-8"),
        "action": "preserved",
    }


def _prune_intent(marker: Mapping[str, Any]) -> dict[str, Any]:
    return _with_integrity(
        {
            "schema_version": PRUNE_SCHEMA,
            "session_id": marker["session_id"],
            "marker_integrity_sha256": marker["integrity_sha256"],
            "requested_at": _timestamp(),
        }
    )


def _validate_prune_intent(value: Mapping[str, Any], session_id: str) -> None:
    expected = {
        "schema_version", "session_id", "marker_integrity_sha256",
        "requested_at", "integrity_sha256",
    }
    if set(value) != expected or value.get("schema_version") != PRUNE_SCHEMA:
        raise SessionStoreError("prune intent fields are invalid")
    _validate_integrity(value, label="prune intent")
    if value.get("session_id") != session_id:
        raise SessionStoreError("prune intent session mismatch")
    _parse_timestamp(value.get("requested_at"), label="prune requested_at")


def _safe_remove_tree(path: Path, *, allowed_parent: Path, session_id: str) -> None:
    if path.parent != allowed_parent or path.name not in {session_id, f".pruning-{session_id}"}:
        raise SessionStoreError("refusing to delete outside the exact Wizard session target")
    try:
        info = path.lstat()
    except FileNotFoundError:
        return
    if _is_reparse(path) or not stat.S_ISDIR(info.st_mode):
        raise SessionStoreError("refusing to delete a non-directory or reparse session target")
    for entry in list(path.iterdir()):
        child_info = entry.lstat()
        if _is_reparse(entry):
            raise SessionStoreError(f"refusing to traverse a link or reparse point: {entry.name}")
        if stat.S_ISDIR(child_info.st_mode):
            _safe_remove_subtree(entry)
        elif stat.S_ISREG(child_info.st_mode):
            entry.unlink()
        else:
            raise SessionStoreError(f"refusing to delete a special file: {entry.name}")
    path.rmdir()


def _safe_remove_subtree(path: Path) -> None:
    info = path.lstat()
    if _is_reparse(path) or not stat.S_ISDIR(info.st_mode):
        raise SessionStoreError("session subtree is not a plain directory")
    for entry in list(path.iterdir()):
        child_info = entry.lstat()
        if _is_reparse(entry):
            raise SessionStoreError(f"session subtree contains a link or reparse point: {entry.name}")
        if stat.S_ISDIR(child_info.st_mode):
            _safe_remove_subtree(entry)
        elif stat.S_ISREG(child_info.st_mode):
            entry.unlink()
        else:
            raise SessionStoreError(f"session subtree contains a special file: {entry.name}")
    path.rmdir()


def _validate_plain_tree(path: Path) -> None:
    """Inspect historical deletion candidates without modifying or following links."""
    info = path.lstat()
    if _is_reparse(path) or not stat.S_ISDIR(info.st_mode):
        raise SessionStoreError("historical session is not a plain directory")
    for entry in path.iterdir():
        child_info = entry.lstat()
        if _is_reparse(entry):
            raise SessionStoreError(f"historical session contains a link or reparse point: {entry.name}")
        if stat.S_ISDIR(child_info.st_mode):
            _validate_plain_tree(entry)
        elif not stat.S_ISREG(child_info.st_mode):
            raise SessionStoreError(f"historical session contains a special file: {entry.name}")


def _pending_session_ids(context_sessions: Path, artifact_sessions: Path) -> list[str]:
    result: set[str] = set()
    for root in (context_sessions, artifact_sessions):
        for entry in root.iterdir():
            name = entry.name
            candidate = name[len(".pruning-") :] if name.startswith(".pruning-") else name
            if not SESSION_ID_RE.fullmatch(candidate):
                continue
            if name.startswith(".pruning-"):
                result.add(candidate)
                continue
            # Do not probe through an untrusted historical directory link.
            # Ordinary malformed entries are reported by discovery instead.
            try:
                if _is_reparse(entry) or not stat.S_ISDIR(entry.lstat().st_mode):
                    continue
                intent = entry / ".prune-intent.json"
                if intent.exists() or intent.is_symlink():
                    result.add(candidate)
            except OSError:
                continue
    return sorted(result)


def _validated_pending_candidates(
    working_directory: Path,
    context_sessions: Path,
    artifact_sessions: Path,
    session_id: str,
) -> list[tuple[Path, int, int]]:
    candidates = [
        context_sessions / session_id,
        context_sessions / f".pruning-{session_id}",
        artifact_sessions / session_id,
        artifact_sessions / f".pruning-{session_id}",
    ]
    intents: list[dict[str, Any]] = []
    markers: list[dict[str, Any]] = []
    verified: list[tuple[Path, int, int]] = []
    for directory in candidates:
        if not directory.exists() and not directory.is_symlink():
            continue
        if any(item[0].parent == directory.parent for item in verified):
            raise SessionStoreError(f"pending prune {session_id} has ambiguous duplicate directories")
        identity = directory.lstat()
        marker = _load_marker(directory, working_directory, session_id)
        markers.append(marker)
        intent_path = directory / ".prune-intent.json"
        if intent_path.exists() or intent_path.is_symlink():
            intent = _read_json(intent_path, label="prune intent")
            _validate_prune_intent(intent, session_id)
            intents.append(intent)
        _validate_plain_tree(directory)
        current = directory.lstat()
        if (current.st_dev, current.st_ino) != (identity.st_dev, identity.st_ino):
            raise SessionStoreError(f"pending prune {session_id} directory identity changed")
        verified.append((directory, identity.st_dev, identity.st_ino))
    if not intents:
        raise SessionStoreError(f"pending prune {session_id} has no valid intent")
    marker_digests = {item.get("integrity_sha256") for item in markers}
    intent_digests = {item.get("marker_integrity_sha256") for item in intents}
    if len(marker_digests) != 1 or intent_digests != marker_digests:
        raise SessionStoreError(f"pending prune {session_id} marker binding mismatch")
    return verified


def _cleanup_pending_session(
    working_directory: Path,
    context_sessions: Path,
    artifact_sessions: Path,
    session_id: str,
    *,
    expected_candidates: list[tuple[Path, int, int]] | None = None,
) -> None:
    candidates = _validated_pending_candidates(
        working_directory, context_sessions, artifact_sessions, session_id
    )
    if expected_candidates is not None and candidates != expected_candidates:
        raise SessionStoreError(f"pending prune {session_id} candidates changed after validation")
    for directory, device, inode in candidates:
        identity = directory.lstat()
        if (identity.st_dev, identity.st_ino) != (device, inode):
            raise SessionStoreError(f"pending prune {session_id} directory identity changed")
        parent = directory.parent
        _safe_remove_tree(directory, allowed_parent=parent, session_id=session_id)


def _cleanup_pending(
    working_directory: Path,
    context_sessions: Path,
    artifact_sessions: Path,
) -> tuple[list[str], list[dict[str, str]]]:
    cleaned: list[str] = []
    warnings: list[dict[str, str]] = []
    for session_id in _pending_session_ids(context_sessions, artifact_sessions):
        try:
            candidates = _validated_pending_candidates(
                working_directory, context_sessions, artifact_sessions, session_id
            )
        except (OSError, ValueError, TypeError, RecursionError) as exc:
            warnings.append(_history_warning(session_id, "pending_prune", exc))
            continue
        # Validation failures are historical warnings. Once ownership is
        # verified, cleanup (including its recheck) must still fail closed.
        _cleanup_pending_session(
            working_directory, context_sessions, artifact_sessions, session_id,
            expected_candidates=candidates,
        )
        cleaned.append(session_id)
    return cleaned, warnings


def _session_history(
    working_directory: Path,
    context_sessions: Path,
    artifact_sessions: Path,
) -> tuple[list[dict[str, Any]], list[str], list[dict[str, str]]]:
    recovered, pending_warnings = _cleanup_pending(
        working_directory, context_sessions, artifact_sessions
    )
    sessions, discovery_warnings = _discover_sessions(
        working_directory,
        context_sessions,
        artifact_sessions,
        excluded_session_ids={item["session_id"] for item in pending_warnings},
    )
    return sessions, recovered, [*pending_warnings, *discovery_warnings]


def _prune_session(
    working_directory: Path,
    context_sessions: Path,
    artifact_sessions: Path,
    session: Mapping[str, Any],
) -> None:
    session_id = _validate_session_id(session.get("session_id"))
    context_dir, artifact_dir = _session_paths(context_sessions, artifact_sessions, session_id)
    marker = session.get("marker")
    if not isinstance(marker, Mapping):
        raise SessionStoreError("prune target marker is missing")
    intent = _prune_intent(marker)
    encoded = stable_json_bytes(intent)
    _atomic_write(context_dir / ".prune-intent.json", encoded)
    _atomic_write(artifact_dir / ".prune-intent.json", encoded)
    context_tombstone = context_sessions / f".pruning-{session_id}"
    artifact_tombstone = artifact_sessions / f".pruning-{session_id}"
    if context_tombstone.exists() or artifact_tombstone.exists():
        raise SessionStoreError("prune tombstone already exists")
    context_dir.rename(context_tombstone)
    try:
        artifact_dir.rename(artifact_tombstone)
    except Exception:
        context_tombstone.rename(context_dir)
        raise
    _cleanup_pending_session(
        working_directory, context_sessions, artifact_sessions, session_id
    )


def _summary_problems(value: str) -> list[str]:
    problems: list[str] = []
    if "\x00" in value:
        problems.append("NUL is forbidden")
    if SECRET_ASSIGNMENT_RE.search(value):
        problems.append("secret-like assignment")
    if BEARER_RE.search(value):
        problems.append("bearer credential")
    if PRIVATE_KEY_RE.search(value):
        problems.append("private key material")
    if any(marker in value for marker in RAW_MARKERS):
        problems.append("raw payload marker")
    return problems


def _validate_summary(value: Any, *, required: bool) -> str:
    if value is None:
        if required:
            raise SessionStoreError("bounded context summary is required")
        return ""
    summary = str(value).strip()
    if required and not summary:
        raise SessionStoreError("bounded context summary is required")
    if len(summary.encode("utf-8")) > SUMMARY_LIMIT:
        raise SessionStoreError(f"bounded context summary exceeds {SUMMARY_LIMIT} bytes")
    problems = _summary_problems(summary)
    if problems:
        raise SessionStoreError(
            "bounded context summary contains forbidden material: " + ", ".join(problems)
        )
    return summary


def _artifact_files(files_directory: Path) -> list[Path]:
    _ensure_plain_directory(files_directory)
    result: list[Path] = []

    def visit(directory: Path) -> None:
        for entry in sorted(directory.iterdir(), key=lambda item: item.name.casefold()):
            info = entry.lstat()
            if _is_reparse(entry):
                raise SessionStoreError(
                    f"artifact tree contains a link or reparse point: {entry}"
                )
            if stat.S_ISDIR(info.st_mode):
                visit(entry)
            elif stat.S_ISREG(info.st_mode):
                result.append(entry)
            else:
                raise SessionStoreError(f"artifact tree contains a special file: {entry}")

    visit(files_directory)
    return result


def _artifact_manifest(
    session_id: str,
    artifact_directory: Path,
    *,
    generated_at: datetime,
) -> dict[str, Any]:
    files_directory = artifact_directory / "files"
    files = _artifact_files(files_directory)
    artifacts: list[dict[str, Any]] = []
    total_size = 0
    for index, path in enumerate(files, 1):
        # `_read_plain_bytes` performs the bounded, identity-stable read.  Use
        # those exact bytes for both the entry and the aggregate; a separate
        # pre-read stat can become stale if a producer atomically replaces a
        # log between directory enumeration and the read.
        content = _read_plain_bytes(path, limit=ARTIFACT_FILE_LIMIT, label="artifact")
        total_size += len(content)
        if total_size > ARTIFACT_TOTAL_LIMIT:
            raise SessionStoreError(
                f"session artifacts exceed {ARTIFACT_TOTAL_LIMIT} bytes"
            )
        text = content.decode("utf-8", "replace")
        secret_problems = _summary_problems(text)
        if secret_problems:
            relative = path.relative_to(files_directory).as_posix()
            raise SessionStoreError(
                f"artifact contains forbidden secret-like material: {relative}"
            )
        relative = path.relative_to(files_directory).as_posix()
        pure = PurePosixPath(relative)
        if pure.is_absolute() or any(part in {"", ".", ".."} for part in pure.parts):
            raise SessionStoreError("artifact relative path is unsafe")
        suffix = path.suffix.casefold()
        media_type = MEDIA_TYPES.get(suffix, "text/plain" if suffix in TEXT_SUFFIXES else "application/octet-stream")
        artifacts.append(
            {
                "artifact_id": "artifact-" + hashlib.sha256(relative.encode("utf-8")).hexdigest()[:16],
                "relative_path": f"files/{relative}",
                "sha256": hashlib.sha256(content).hexdigest(),
                "size": len(content),
                "media_type": media_type,
                "secret_scan": "pass",
                "ordinal": index,
            }
        )
    return _with_integrity(
        {
            "schema_version": MANIFEST_SCHEMA,
            "session_id": session_id,
            "generated_at": _timestamp(generated_at),
            "artifact_count": len(artifacts),
            "total_size": total_size,
            "artifacts": artifacts,
        }
    )


def _render_context(
    marker: Mapping[str, Any],
    summary: str,
    manifest: Mapping[str, Any],
    *,
    checkpoint_index: int,
    lifecycle_status: str,
    final_status: str,
    updated_at: datetime,
) -> str:
    session_id = str(marker["session_id"])
    lines = [
        "# Wizard Session Context",
        "",
        f"- session_id: `{session_id}`",
        f"- created_at: `{marker['created_at']}`",
        f"- updated_at: `{_timestamp(updated_at)}`",
        f"- lifecycle_status: `{lifecycle_status}`",
        f"- final_status: `{final_status or 'not_final'}`",
        f"- checkpoint_index: `{checkpoint_index}`",
        f"- artifact_manifest: `codex_artifact/{SESSION_NAMESPACE}/{session_id}/manifest.json`",
        "",
        "## Current operational context",
        "",
        summary,
        "",
        "## Intermediate artifacts",
        "",
    ]
    artifacts = manifest.get("artifacts") or []
    if not artifacts:
        lines.append("- none")
    else:
        for item in artifacts:
            lines.append(
                "- `codex_artifact/"
                f"{SESSION_NAMESPACE}/{session_id}/{item['relative_path']}` "
                f"({item['size']} bytes, `{item['sha256']}`)"
            )
    lines.extend(
        [
            "",
            "> This file contains a bounded operational summary, not private chain-of-thought or raw secret material.",
            "",
        ]
    )
    return "\n".join(lines)


def _state(
    marker: Mapping[str, Any],
    summary: str,
    manifest_bytes: bytes,
    context_bytes: bytes,
    *,
    checkpoint_index: int,
    lifecycle_status: str,
    final_status: str,
    updated_at: datetime,
) -> dict[str, Any]:
    return _with_integrity(
        {
            "schema_version": STATE_SCHEMA,
            "session_id": marker["session_id"],
            "created_at": marker["created_at"],
            "updated_at": _timestamp(updated_at),
            "checkpoint_index": checkpoint_index,
            "lifecycle_status": lifecycle_status,
            "final_status": final_status,
            "summary": summary,
            "context_sha256": sha256_bytes(context_bytes),
            "artifact_manifest_sha256": sha256_bytes(manifest_bytes),
        }
    )


def _load_manifest(artifact_directory: Path, session_id: str) -> tuple[dict[str, Any], bytes]:
    manifest_path = artifact_directory / "manifest.json"
    encoded = _read_plain_bytes(
        manifest_path, limit=CONTROL_FILE_LIMIT, label="Wizard artifact manifest"
    )
    try:
        value = json.loads(encoded.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SessionStoreError("Wizard artifact manifest must be UTF-8 JSON") from exc
    if not isinstance(value, dict) or stable_json_bytes(value) != encoded:
        raise SessionStoreError("Wizard artifact manifest is not canonical JSON")
    expected = {
        "schema_version", "session_id", "generated_at", "artifact_count",
        "total_size", "artifacts", "integrity_sha256",
    }
    if set(value) != expected or value.get("schema_version") != MANIFEST_SCHEMA:
        raise SessionStoreError("Wizard artifact manifest fields are invalid")
    _validate_integrity(value, label="Wizard artifact manifest")
    if value.get("session_id") != session_id:
        raise SessionStoreError("Wizard artifact manifest identity mismatch")
    _parse_timestamp(value.get("generated_at"), label="artifact manifest generated_at")
    artifacts = value.get("artifacts")
    if not isinstance(artifacts, list):
        raise SessionStoreError("Wizard artifact manifest entries are invalid")
    artifact_count = value.get("artifact_count")
    total_size = value.get("total_size")
    if (
        isinstance(artifact_count, bool)
        or not isinstance(artifact_count, int)
        or artifact_count != len(artifacts)
        or isinstance(total_size, bool)
        or not isinstance(total_size, int)
        or total_size < 0
        or total_size > ARTIFACT_TOTAL_LIMIT
    ):
        raise SessionStoreError("Wizard artifact manifest totals are invalid")
    calculated_total = 0
    for ordinal, item in enumerate(artifacts, 1):
        if not isinstance(item, dict) or set(item) != {
            "artifact_id", "relative_path", "sha256", "size", "media_type",
            "secret_scan", "ordinal",
        }:
            raise SessionStoreError("Wizard artifact manifest entry fields are invalid")
        relative = str(item.get("relative_path") or "")
        pure = PurePosixPath(relative)
        size = item.get("size")
        expected_artifact_id = "artifact-" + hashlib.sha256(
            relative.removeprefix("files/").encode("utf-8")
        ).hexdigest()[:16]
        if (
            pure.is_absolute()
            or len(pure.parts) < 2
            or pure.parts[0] != "files"
            or any(part in {"", ".", ".."} for part in pure.parts)
            or isinstance(size, bool)
            or not isinstance(size, int)
            or size < 0
            or size > ARTIFACT_FILE_LIMIT
            or item.get("ordinal") != ordinal
            or item.get("secret_scan") != "pass"
            or item.get("artifact_id") != expected_artifact_id
            or not re.fullmatch(r"[0-9a-f]{64}", str(item.get("sha256") or ""))
            or not str(item.get("media_type") or "").strip()
        ):
            raise SessionStoreError("Wizard artifact manifest entry is invalid")
        calculated_total += size
    if calculated_total != total_size:
        raise SessionStoreError("Wizard artifact manifest size total mismatch")
    return value, encoded


def _load_state(
    context_directory: Path,
    artifact_directory: Path,
    session_id: str,
) -> dict[str, Any]:
    encoded = _read_plain_bytes(
        context_directory / "state.json", limit=MAX_CONTEXT_LIMIT, label="Wizard session state"
    )
    try:
        value = json.loads(encoded.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SessionStoreError("Wizard session state must be UTF-8 JSON") from exc
    if not isinstance(value, dict) or stable_json_bytes(value) != encoded:
        raise SessionStoreError("Wizard session state is not canonical JSON")
    expected = {
        "schema_version", "session_id", "created_at", "updated_at",
        "checkpoint_index", "lifecycle_status", "final_status", "summary",
        "context_sha256", "artifact_manifest_sha256", "integrity_sha256",
    }
    if value.get("schema_version") == STATE_SCHEMA:
        expected |= {"max_context_bytes", "progress", "dropped_progress_count"}
    elif value.get("schema_version") != LEGACY_STATE_SCHEMA:
        raise SessionStoreError("Wizard session state version is invalid")
    if set(value) != expected:
        raise SessionStoreError("Wizard session state fields are invalid")
    _validate_integrity(value, label="Wizard session state")
    if value.get("session_id") != session_id:
        raise SessionStoreError("Wizard session state identity mismatch")
    if value.get("lifecycle_status") not in {"active", "closed"}:
        raise SessionStoreError("Wizard session lifecycle status is invalid")
    if (
        isinstance(value.get("checkpoint_index"), bool)
        or not isinstance(value.get("checkpoint_index"), int)
        or value["checkpoint_index"] < 0
    ):
        raise SessionStoreError("Wizard session checkpoint index is invalid")
    lifecycle_status = str(value.get("lifecycle_status") or "")
    final_status = str(value.get("final_status") or "")
    if (
        (lifecycle_status == "active" and final_status)
        or (lifecycle_status == "closed" and final_status not in FINAL_STATUSES)
    ):
        raise SessionStoreError("Wizard session final status is inconsistent")
    created_at = _parse_timestamp(value.get("created_at"), label="state created_at")
    updated_at = _parse_timestamp(value.get("updated_at"), label="state updated_at")
    if updated_at < created_at:
        raise SessionStoreError("Wizard session update precedes creation")
    _validate_summary(value.get("summary"), required=True)
    context_bytes = _read_plain_bytes(
        context_directory / "current-context.md",
        limit=CONTROL_FILE_LIMIT,
        label="Wizard session context",
    )
    manifest, manifest_bytes = _load_manifest(artifact_directory, session_id)
    if manifest.get("generated_at") != value.get("updated_at"):
        raise SessionStoreError("Wizard artifact manifest/state time mismatch")
    expected_context = _render_context(
        {"session_id": session_id, "created_at": value["created_at"]},
        value["summary"],
        manifest,
        checkpoint_index=value["checkpoint_index"],
        lifecycle_status=lifecycle_status,
        final_status=final_status,
        updated_at=updated_at,
    ).encode("utf-8")
    if context_bytes != expected_context:
        raise SessionStoreError("Wizard session context/state content mismatch")
    if value.get("context_sha256") != sha256_bytes(context_bytes):
        raise SessionStoreError("Wizard session context/state digest mismatch")
    if value.get("artifact_manifest_sha256") != sha256_bytes(manifest_bytes):
        raise SessionStoreError("Wizard artifact manifest/state digest mismatch")
    if value["schema_version"] == STATE_SCHEMA:
        _validate_progress(value)
    return value


def _validate_context_limit(value: Any) -> int:
    if type(value) is not int or not MIN_CONTEXT_LIMIT <= value <= MAX_CONTEXT_LIMIT:
        raise SessionStoreError(
            f"max_context_bytes must be an integer in [{MIN_CONTEXT_LIMIT}, {MAX_CONTEXT_LIMIT}]"
        )
    return value


def _validate_progress(state: Mapping[str, Any]) -> None:
    _validate_context_limit(state.get("max_context_bytes"))
    rows = state.get("progress")
    dropped = state.get("dropped_progress_count")
    if not isinstance(rows, list) or not rows or type(dropped) is not int or dropped < 0:
        raise SessionStoreError("Wizard progress history is invalid")
    if len(rows) + dropped != state["checkpoint_index"] + 1:
        raise SessionStoreError("Wizard progress count is inconsistent")
    previous = dropped - 1
    previous_time = state["created_at"]
    node_ids: set[str] = set()
    for row in rows:
        if not isinstance(row, dict) or set(row) != {
            "checkpoint_index", "event", "node_id", "saved_at", "summary"
        }:
            raise SessionStoreError("Wizard progress entry fields are invalid")
        index = row["checkpoint_index"]
        if type(index) is not int or index != previous + 1 or index > state["checkpoint_index"]:
            raise SessionStoreError("Wizard progress order is invalid")
        previous = index
        if row["event"] not in {"start", "checkpoint", "node_completed", "finish"}:
            raise SessionStoreError("Wizard progress event is invalid")
        node_id = row["node_id"]
        if row["event"] == "node_completed":
            if not isinstance(node_id, str) or not NODE_ID_RE.fullmatch(node_id) or node_id in node_ids:
                raise SessionStoreError("Wizard progress node identity is invalid")
            node_ids.add(node_id)
        elif node_id != "":
            raise SessionStoreError("Wizard non-node progress cannot have a node identity")
        _parse_timestamp(row["saved_at"], label="progress saved_at")
        if not previous_time <= row["saved_at"] <= state["updated_at"]:
            raise SessionStoreError("Wizard progress timestamp is out of range")
        previous_time = row["saved_at"]
        _validate_summary(row["summary"], required=True)
    latest = rows[-1]
    if (latest["checkpoint_index"] != state["checkpoint_index"]
            or latest["summary"] != state["summary"]
            or latest["saved_at"] != state["updated_at"]
            or (latest["event"] == "finish") != (state["lifecycle_status"] == "closed")):
        raise SessionStoreError("Wizard latest progress/state mismatch")


def _context_extra_size(directory: Path) -> int:
    """Charge existing user files too, but never follow links or delete them."""
    _validate_plain_tree(directory)
    return sum(
        _plain_file_stat(path, label="Wizard context file").st_size
        for path in directory.rglob("*")
        if path.is_file() and path not in {
            directory / "state.json", directory / "current-context.md"
        }
    )


def _commit_checkpoint(
    marker: Mapping[str, Any],
    context_directory: Path,
    artifact_directory: Path,
    summary: str,
    *,
    checkpoint_index: int,
    lifecycle_status: str,
    final_status: str,
    now: datetime,
    previous_state: Mapping[str, Any] | None = None,
    max_context_bytes: int = DEFAULT_CONTEXT_LIMIT,
    node_id: str | None = None,
) -> dict[str, Any]:
    manifest = _artifact_manifest(
        str(marker["session_id"]), artifact_directory, generated_at=now
    )
    manifest_bytes = stable_json_bytes(manifest)
    if len(manifest_bytes) > CONTROL_FILE_LIMIT:
        raise SessionStoreError("Wizard artifact manifest exceeds the control-file limit")
    context_text = _render_context(
        marker,
        summary,
        manifest,
        checkpoint_index=checkpoint_index,
        lifecycle_status=lifecycle_status,
        final_status=final_status,
        updated_at=now,
    )
    context_bytes = context_text.encode("utf-8")
    if len(context_bytes) > CONTROL_FILE_LIMIT:
        raise SessionStoreError("Wizard session context exceeds the control-file limit")
    state = _state(
        marker,
        summary,
        manifest_bytes,
        context_bytes,
        checkpoint_index=checkpoint_index,
        lifecycle_status=lifecycle_status,
        final_status=final_status,
        updated_at=now,
    )
    prior = previous_state or {}
    limit = _validate_context_limit(prior.get("max_context_bytes", max_context_bytes))
    progress = list(prior.get("progress", []))
    progress.append({
        "checkpoint_index": checkpoint_index,
        "event": "finish" if lifecycle_status == "closed" else (
            "node_completed" if node_id is not None else ("start" if checkpoint_index == 0 else "checkpoint")
        ),
        "node_id": node_id or "",
        "saved_at": _timestamp(now),
        "summary": summary,
    })
    state.pop("integrity_sha256")
    state.update(max_context_bytes=limit, progress=progress,
                 dropped_progress_count=prior.get("dropped_progress_count", checkpoint_index))
    fixed_size = _context_extra_size(context_directory) + len(context_bytes)
    state_bytes = stable_json_bytes(_with_integrity(state))
    if fixed_size + len(state_bytes) > limit:
        # Find the smallest removable prefix in logarithmic serializations.
        # Re-encoding after each removed short row is quadratic at a full quota.
        original_dropped = state["dropped_progress_count"]
        low, high = 1, len(progress) - 1
        fitting: tuple[int, bytes] | None = None
        while low <= high:
            removed = (low + high) // 2
            state["progress"] = progress[removed:]
            state["dropped_progress_count"] = original_dropped + removed
            candidate = stable_json_bytes(_with_integrity(state))
            if fixed_size + len(candidate) <= limit:
                fitting = removed, candidate
                high = removed - 1
            else:
                low = removed + 1
        if fitting is None:
            raise SessionStoreError("latest Wizard context exceeds the task context quota")
        removed, state_bytes = fitting
        progress = progress[removed:]
        state["progress"] = progress
        state["dropped_progress_count"] = original_dropped + removed
    _validate_progress(state)
    _atomic_write(artifact_directory / "manifest.json", manifest_bytes)
    _atomic_write(context_directory / "current-context.md", context_bytes)
    _atomic_write(context_directory / "state.json", state_bytes)
    return {
        "checkpoint_index": checkpoint_index,
        "lifecycle_status": lifecycle_status,
        "final_status": final_status,
        "artifact_count": manifest["artifact_count"],
        "artifact_total_size": manifest["total_size"],
        "context_sha256": state["context_sha256"],
        "artifact_manifest_sha256": state["artifact_manifest_sha256"],
        "max_context_bytes": limit,
        "context_total_size": fixed_size + len(state_bytes),
        "progress_count": len(progress),
        "dropped_progress_count": state["dropped_progress_count"],
        "progress_file": str(context_directory / "state.json"),
    }


def start_session(
    working_directory: str | Path | None,
    context_summary: str,
    *,
    max_context_bytes: int = DEFAULT_CONTEXT_LIMIT,
    _now: datetime | None = None,
    _nonce: str | None = None,
) -> dict[str, Any]:
    max_context_bytes = _validate_context_limit(max_context_bytes)
    working = _canonical_working_directory(working_directory)
    summary = _validate_summary(context_summary, required=True)
    context_sessions, artifact_sessions = _store_roots(working)
    with _runtime_lock(context_sessions):
        existing, recovered_prunes, history_warnings = _session_history(
            working, context_sessions, artifact_sessions
        )
        requested_time = _utc(_now)
        if existing:
            latest = _parse_timestamp(existing[-1]["created_at"], label="created_at")
            requested_time = max(requested_time, latest + timedelta(microseconds=1))
        session_id = _session_id(requested_time, _nonce)
        context_directory, artifact_directory = _session_paths(
            context_sessions, artifact_sessions, session_id
        )
        if any(path.exists() or path.is_symlink() for path in (context_directory, artifact_directory)):
            raise SessionStoreError("generated Wizard session identity already exists")
        marker = _marker(working, session_id, requested_time)
        marker_bytes = stable_json_bytes(marker)
        try:
            context_directory.mkdir(mode=0o700)
            artifact_directory.mkdir(mode=0o700)
            (artifact_directory / "files").mkdir(mode=0o700)
            _atomic_write(context_directory / ".wuyong-session.json", marker_bytes)
            _atomic_write(artifact_directory / ".wuyong-session.json", marker_bytes)
            checkpoint = _commit_checkpoint(
                marker,
                context_directory,
                artifact_directory,
                summary,
                checkpoint_index=0,
                lifecycle_status="active",
                final_status="",
                now=requested_time,
                max_context_bytes=max_context_bytes,
            )
        except Exception:
            for directory, parent in (
                (context_directory, context_sessions),
                (artifact_directory, artifact_sessions),
            ):
                if directory.exists() and not directory.is_symlink():
                    _safe_remove_tree(directory, allowed_parent=parent, session_id=session_id)
            raise
        sessions = [*existing, {
            "session_id": session_id,
            "created_at": marker["created_at"],
            "marker": marker,
            "context_directory": context_directory,
            "artifact_directory": artifact_directory,
        }]
        sessions.sort(key=lambda item: (_parse_timestamp(item["created_at"], label="created_at"), item["session_id"]))
        victims = sessions[:-RETENTION_LIMIT]
        pruned: list[str] = []
        for victim in victims:
            _prune_session(working, context_sessions, artifact_sessions, victim)
            pruned.append(str(victim["session_id"]))
        retained = [item["session_id"] for item in sessions[-RETENTION_LIMIT:]]
        return {
            "status": "started",
            "schema_version": SESSION_SCHEMA,
            "session_id": session_id,
            "working_directory": str(working),
            "context_directory": str(context_directory),
            "context_file": str(context_directory / "current-context.md"),
            "artifact_directory": str(artifact_directory),
            "artifact_files_directory": str(artifact_directory / "files"),
            "artifact_manifest": str(artifact_directory / "manifest.json"),
            "retention_limit": RETENTION_LIMIT,
            "retained_session_ids": retained,
            "pruned_session_ids": pruned,
            "recovered_prune_session_ids": recovered_prunes,
            "history_warnings": history_warnings,
            **checkpoint,
        }


def checkpoint_session(
    working_directory: str | Path | None,
    session_id: str,
    context_summary: str | None = None,
    *,
    final_status: str | None = None,
    node_id: str | None = None,
    _now: datetime | None = None,
) -> dict[str, Any]:
    if node_id is not None:
        if not isinstance(node_id, str) or not NODE_ID_RE.fullmatch(node_id):
            raise SessionStoreError("node_id must be a safe identifier of 1 to 128 characters")
        if final_status is not None:
            raise SessionStoreError("node completion cannot finish the task")
        _validate_summary(context_summary, required=True)
    working = _canonical_working_directory(working_directory)
    safe_id = _validate_session_id(session_id)
    context_sessions, artifact_sessions = _store_roots(working)
    with _runtime_lock(context_sessions):
        _, recovered_prunes, history_warnings = _session_history(
            working, context_sessions, artifact_sessions
        )
        current_warnings = [item for item in history_warnings if item["session_id"] == safe_id]
        if current_warnings:
            raise SessionStoreError(
                "current Wizard session failed validation: " + current_warnings[0]["detail"]
            )
        context_directory, artifact_directory = _session_paths(
            context_sessions, artifact_sessions, safe_id
        )
        context_marker = _load_marker(context_directory, working, safe_id)
        artifact_marker = _load_marker(artifact_directory, working, safe_id)
        if stable_json_bytes(context_marker) != stable_json_bytes(artifact_marker):
            raise SessionStoreError("paired Wizard session markers differ")
        state = _load_state(context_directory, artifact_directory, safe_id)
        if state.get("created_at") != context_marker.get("created_at"):
            raise SessionStoreError("Wizard session state creation identity mismatch")
        if state["lifecycle_status"] == "closed":
            if final_status == state["final_status"]:
                return {
                    "status": "already_finished",
                    "session_id": safe_id,
                    "checkpoint_index": state["checkpoint_index"],
                    "final_status": state["final_status"],
                    "recovered_prune_session_ids": recovered_prunes,
                    "history_warnings": history_warnings,
                }
            raise SessionStoreError("closed Wizard session cannot be updated")
        summary = (
            _validate_summary(context_summary, required=True)
            if context_summary is not None
            else _validate_summary(state["summary"], required=True)
        )
        if node_id is not None:
            for row in state.get("progress", []):
                if row["node_id"] == node_id:
                    if row["summary"] != summary:
                        raise SessionStoreError("completed node already has a different context")
                    return {
                        "status": "already_checkpointed", "session_id": safe_id,
                        "node_id": node_id, "checkpoint_index": state["checkpoint_index"],
                        "history_warnings": history_warnings,
                        "recovered_prune_session_ids": recovered_prunes,
                    }
        lifecycle_status = "closed" if final_status is not None else "active"
        selected_final_status = str(final_status or "")
        if final_status is not None and selected_final_status not in FINAL_STATUSES:
            raise SessionStoreError("final Wizard session status is invalid")
        now = max(_utc(_now), _parse_timestamp(state["updated_at"], label="state updated_at"))
        checkpoint = _commit_checkpoint(
            context_marker,
            context_directory,
            artifact_directory,
            summary,
            checkpoint_index=int(state["checkpoint_index"]) + 1,
            lifecycle_status=lifecycle_status,
            final_status=selected_final_status,
            now=now,
            previous_state=state,
            node_id=node_id,
        )
        return {
            "status": "finished" if final_status is not None else "checkpointed",
            "session_id": safe_id,
            "context_file": str(context_directory / "current-context.md"),
            "artifact_manifest": str(artifact_directory / "manifest.json"),
            "recovered_prune_session_ids": recovered_prunes,
            "history_warnings": history_warnings,
            **checkpoint,
        }


def list_sessions(working_directory: str | Path | None) -> dict[str, Any]:
    working = _canonical_working_directory(working_directory)
    context_sessions, artifact_sessions = _store_roots(working)
    with _runtime_lock(context_sessions):
        sessions, recovered, history_warnings = _session_history(
            working, context_sessions, artifact_sessions
        )
        rows: list[dict[str, Any]] = []
        for item in sessions:
            state = item["state"]
            rows.append(
                {
                    "session_id": item["session_id"],
                    "created_at": item["created_at"],
                    "updated_at": state["updated_at"],
                    "lifecycle_status": state["lifecycle_status"],
                    "final_status": state["final_status"],
                    "checkpoint_index": state["checkpoint_index"],
                }
            )
        return {
            "status": "listed",
            "working_directory": str(working),
            "retention_limit": RETENTION_LIMIT,
            "session_count": len(rows),
            "sessions": rows,
            "recovered_prune_session_ids": recovered,
            "history_warnings": history_warnings,
        }


def _emit(value: Mapping[str, Any]) -> None:
    sys.stdout.buffer.write(stable_json_bytes(dict(value)))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    def common(command: argparse.ArgumentParser) -> None:
        command.add_argument(
            "--working-directory",
            help="Working directory that owns codex_context and codex_artifact; defaults to cwd.",
        )

    start = subparsers.add_parser("start")
    common(start)
    start.add_argument("--context-summary", required=True)
    start.add_argument("--max-context-bytes", type=int, default=DEFAULT_CONTEXT_LIMIT)

    node = subparsers.add_parser("node-complete", help="Save context automatically after a completed task node.")
    common(node)
    node.add_argument("--session-id", required=True)
    node.add_argument("--node-id", required=True)
    node.add_argument("--context-summary", required=True)

    checkpoint = subparsers.add_parser("checkpoint")
    common(checkpoint)
    checkpoint.add_argument("--session-id", required=True)
    checkpoint.add_argument("--context-summary")

    finish = subparsers.add_parser("finish")
    common(finish)
    finish.add_argument("--session-id", required=True)
    finish.add_argument("--status", choices=sorted(FINAL_STATUSES), required=True)
    finish.add_argument("--context-summary")

    listing = subparsers.add_parser("list")
    common(listing)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "start":
            result = start_session(args.working_directory, args.context_summary,
                                   max_context_bytes=args.max_context_bytes)
        elif args.command == "node-complete":
            result = checkpoint_session(args.working_directory, args.session_id,
                                        args.context_summary, node_id=args.node_id)
        elif args.command == "checkpoint":
            result = checkpoint_session(
                args.working_directory, args.session_id, args.context_summary
            )
        elif args.command == "finish":
            result = checkpoint_session(
                args.working_directory,
                args.session_id,
                args.context_summary,
                final_status=args.status,
            )
        else:
            result = list_sessions(args.working_directory)
        _emit(result)
        return 0
    except (OSError, SessionStoreError) as exc:
        _emit(
            {
                "status": "degraded",
                "reason": "wizard_session_persistence_failed",
                "detail": str(exc),
                "operation": args.command,
                "errno": getattr(exc, "errno", None),
                "winerror": getattr(exc, "winerror", None),
                "persistence_status": "unavailable",
                "task_execution": "continue",
                "next_action": "disable_session_store_for_current_task",
            }
        )
        # This archive is optional operational context, not a task gate. The
        # failed storage action still raises in the library and is never
        # reported as persisted, finished, or Verification PASS.
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
