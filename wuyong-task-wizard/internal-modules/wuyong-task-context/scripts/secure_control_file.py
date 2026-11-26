#!/usr/bin/env python3
"""Bounded, anchored control-file reads and atomic writes for POSIX and Windows."""

from __future__ import annotations

import importlib.util
import hashlib
import os
import re
import secrets
import stat
import sys
from pathlib import Path
from typing import Any

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows
    fcntl = None


class SecureControlFileError(ValueError):
    """The requested file could not be read without weakening path security."""


def _identity(item: Any) -> tuple[int, int, int, int, int]:
    return (item.st_dev, item.st_ino, item.st_size, item.st_mtime_ns, item.st_ctime_ns)


def _read_fd(descriptor: int, *, limit: int, label: str) -> bytes:
    chunks: list[bytes] = []
    remaining = limit + 1
    while remaining > 0:
        chunk = os.read(descriptor, min(64 * 1024, remaining))
        if not chunk:
            break
        chunks.append(chunk)
        remaining -= len(chunk)
    encoded = b"".join(chunks)
    if len(encoded) > limit:
        raise SecureControlFileError(f"{label} exceeds {limit} bytes")
    return encoded


def _canonical_path(path_value: str | os.PathLike[str], label: str) -> Path:
    raw = os.fspath(path_value)
    if not isinstance(raw, str) or not raw or "\x00" in raw:
        raise SecureControlFileError(f"{label} path must be non-empty")
    absolute = raw if os.path.isabs(raw) else os.path.join(os.getcwd(), raw)
    canonical = os.path.normpath(absolute)
    if absolute != canonical:
        raise SecureControlFileError(f"{label} path must use canonical absolute syntax")
    path = Path(canonical)
    if not path.is_absolute() or len(path.parts) < 2:
        raise SecureControlFileError(f"{label} path must name an absolute file")
    if any(part in {"", ".", ".."} for part in path.parts[1:]):
        raise SecureControlFileError(f"{label} path contains an unsafe segment")
    return path


def _windows_storage() -> Any:
    adapter_path = Path(__file__).with_name("windows_snapshot_storage.py")
    spec = importlib.util.spec_from_file_location("_wuyong_secure_control_windows", adapter_path)
    if spec is None or spec.loader is None:
        raise SecureControlFileError(f"Windows secure adapter is unavailable: {adapter_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _read_windows(path: Path, *, limit: int, label: str) -> bytes:
    storage = _windows_storage()
    directories: list[Any] = []
    descriptor: int | None = None
    try:
        root, _ = storage.open_root(Path(path.anchor))
        directories.append(root)
        parent = root
        for part in path.parts[1:-1]:
            child, _ = storage.open_child_directory(parent, part, create=False)
            if child is None:
                raise FileNotFoundError(part)
            directories.append(child)
            parent = child
        descriptor = storage.open_regular_read(parent, path.parts[-1])
        opened_before = storage.stat_fd(descriptor)
        path_before = storage.stat_child(parent, path.parts[-1])
        if not stat.S_ISREG(opened_before.st_mode) or not stat.S_ISREG(path_before.st_mode):
            raise SecureControlFileError(f"{label} must be a regular file")
        if _identity(opened_before) != _identity(path_before):
            raise SecureControlFileError(f"{label} changed during secure open")
        if opened_before.st_size > limit:
            raise SecureControlFileError(f"{label} exceeds {limit} bytes")
        encoded = _read_fd(descriptor, limit=limit, label=label)
        opened_after = storage.stat_fd(descriptor)
        path_after = storage.stat_child(parent, path.parts[-1])
        if _identity(opened_before) != _identity(opened_after) or _identity(opened_after) != _identity(path_after):
            raise SecureControlFileError(f"{label} changed during secure read")
        return encoded
    finally:
        if descriptor is not None:
            os.close(descriptor)
        for directory in reversed(directories):
            storage.close_directory(directory)


def _read_posix(path: Path, *, limit: int, label: str) -> bytes:
    required = ("O_DIRECTORY", "O_NOFOLLOW", "O_NONBLOCK")
    if os.name != "posix" or any(not hasattr(os, name) for name in required):
        raise SecureControlFileError("unsupported secure control-file platform")
    if os.open not in getattr(os, "supports_dir_fd", set()) or os.stat not in getattr(os, "supports_dir_fd", set()):
        raise SecureControlFileError("unsupported secure control-file dir_fd operations")
    directories: list[int] = []
    links: list[tuple[int, str, int, tuple[int, int]]] = []
    descriptor: int | None = None
    traverse_flags = getattr(os, "O_SEARCH", os.O_RDONLY) | os.O_DIRECTORY | os.O_NOFOLLOW
    if hasattr(os, "O_CLOEXEC"):
        traverse_flags |= os.O_CLOEXEC
    try:
        root = os.open(os.sep, traverse_flags)
        directories.append(root)
        parent = root
        for part in path.parts[1:-1]:
            path_before = os.stat(part, dir_fd=parent, follow_symlinks=False)
            child = os.open(part, traverse_flags, dir_fd=parent)
            opened = os.fstat(child)
            if not stat.S_ISDIR(path_before.st_mode) or not stat.S_ISDIR(opened.st_mode):
                os.close(child)
                raise SecureControlFileError(f"{label} parent is not a directory")
            before_identity = (opened.st_dev, opened.st_ino)
            if before_identity != (path_before.st_dev, path_before.st_ino):
                os.close(child)
                raise SecureControlFileError(f"{label} parent changed during secure open")
            directories.append(child)
            links.append((parent, part, child, before_identity))
            parent = child
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        if hasattr(os, "O_CLOEXEC"):
            flags |= os.O_CLOEXEC
        descriptor = os.open(path.parts[-1], flags, dir_fd=parent)
        opened_before = os.fstat(descriptor)
        path_before = os.stat(path.parts[-1], dir_fd=parent, follow_symlinks=False)
        if not stat.S_ISREG(opened_before.st_mode) or not stat.S_ISREG(path_before.st_mode):
            raise SecureControlFileError(f"{label} must be a regular file")
        if _identity(opened_before) != _identity(path_before):
            raise SecureControlFileError(f"{label} changed during secure open")
        if opened_before.st_size > limit:
            raise SecureControlFileError(f"{label} exceeds {limit} bytes")
        encoded = _read_fd(descriptor, limit=limit, label=label)
        opened_after = os.fstat(descriptor)
        path_after = os.stat(path.parts[-1], dir_fd=parent, follow_symlinks=False)
        if _identity(opened_before) != _identity(opened_after) or _identity(opened_after) != _identity(path_after):
            raise SecureControlFileError(f"{label} changed during secure read")
        for ancestor, part, child, before_identity in reversed(links):
            child_after = os.fstat(child)
            path_after = os.stat(part, dir_fd=ancestor, follow_symlinks=False)
            if before_identity != (child_after.st_dev, child_after.st_ino) or before_identity != (path_after.st_dev, path_after.st_ino):
                raise SecureControlFileError(f"{label} parent changed during secure read")
        return encoded
    finally:
        if descriptor is not None:
            os.close(descriptor)
        for directory in reversed(directories):
            os.close(directory)


def read_secure_bytes(
    path_value: str | os.PathLike[str], *, limit: int, label: str
) -> bytes:
    path = _canonical_path(path_value, label)
    try:
        return _read_windows(path, limit=limit, label=label) if os.name == "nt" else _read_posix(path, limit=limit, label=label)
    except SecureControlFileError:
        raise
    except OSError as exc:
        raise SecureControlFileError(f"cannot securely read {label}: {exc}") from exc


def read_secure_text(
    path_value: str | os.PathLike[str], *, limit: int, label: str
) -> str:
    encoded = read_secure_bytes(path_value, limit=limit, label=label)
    try:
        return encoded.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise SecureControlFileError(f"{label} must contain valid UTF-8") from exc


def _canonical_directory(path_value: str | os.PathLike[str], label: str) -> Path:
    raw = os.fspath(path_value)
    if not isinstance(raw, str) or not raw or "\x00" in raw:
        raise SecureControlFileError(f"{label} path must be non-empty")
    absolute = raw if os.path.isabs(raw) else os.path.join(os.getcwd(), raw)
    canonical = os.path.normpath(absolute)
    if absolute != canonical:
        raise SecureControlFileError(f"{label} path must use canonical absolute syntax")
    path = Path(canonical)
    if not path.is_absolute() or len(path.parts) < 2:
        raise SecureControlFileError(f"{label} path must name an absolute directory")
    if any(part in {"", ".", ".."} for part in path.parts[1:]):
        raise SecureControlFileError(f"{label} path contains an unsafe segment")
    return path


def _relative_parts(path_value: str | os.PathLike[str], label: str) -> tuple[str, ...]:
    raw = os.fspath(path_value)
    if not isinstance(raw, str) or not raw or "\x00" in raw:
        raise SecureControlFileError(f"{label} relative path must be non-empty")
    path = Path(raw)
    if path.is_absolute() or path.drive or raw != os.path.normpath(raw):
        raise SecureControlFileError(f"{label} must use canonical relative syntax")
    parts = path.parts
    if not parts or any(part in {"", ".", ".."} for part in parts):
        raise SecureControlFileError(f"{label} contains an unsafe segment")
    return tuple(parts)


def _directory_identity(item: Any) -> tuple[int, int]:
    return item.st_dev, item.st_ino


def _read_open_regular(
    storage: Any | None,
    parent: Any,
    name: str,
    *,
    limit: int,
    label: str,
) -> bytes:
    descriptor = None
    try:
        if storage is None:
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
            if hasattr(os, "O_CLOEXEC"):
                flags |= os.O_CLOEXEC
            descriptor = os.open(name, flags, dir_fd=parent)
            opened_before = os.fstat(descriptor)
            path_before = os.stat(name, dir_fd=parent, follow_symlinks=False)
        else:
            descriptor = storage.open_regular_read(parent, name)
            opened_before = storage.stat_fd(descriptor)
            path_before = storage.stat_child(parent, name)
        if not stat.S_ISREG(opened_before.st_mode) or not stat.S_ISREG(path_before.st_mode):
            raise SecureControlFileError(f"{label} must be a regular file")
        if _identity(opened_before) != _identity(path_before):
            raise SecureControlFileError(f"{label} changed during secure open")
        if opened_before.st_size > limit:
            raise SecureControlFileError(f"{label} exceeds {limit} bytes")
        payload = _read_fd(descriptor, limit=limit, label=label)
        if storage is None:
            opened_after = os.fstat(descriptor)
            path_after = os.stat(name, dir_fd=parent, follow_symlinks=False)
        else:
            opened_after = storage.stat_fd(descriptor)
            path_after = storage.stat_child(parent, name)
        if _identity(opened_before) != _identity(opened_after) or _identity(opened_after) != _identity(path_after):
            raise SecureControlFileError(f"{label} changed during secure read")
        return payload
    finally:
        if descriptor is not None:
            os.close(descriptor)


def _write_all(descriptor: int, payload: bytes, label: str) -> None:
    offset = 0
    while offset < len(payload):
        written = os.write(descriptor, payload[offset:])
        if written <= 0:
            raise SecureControlFileError(f"{label} temporary write made no progress")
        offset += written


def atomic_write_secure_bytes(
    allowed_root: str | os.PathLike[str],
    relative_path: str | os.PathLike[str],
    payload: bytes,
    *,
    limit: int,
    label: str,
    create: bool,
    expected_sha256: str | None = None,
    create_parents: bool = False,
) -> dict[str, Any]:
    """Atomically write one bounded file below an existing, anchored root.

    ``create`` is exclusive. Updates require the current lowercase SHA-256
    digest, providing compare-and-swap semantics without following symlinks or
    Windows reparse points. Only relative descendants of ``allowed_root`` are
    accepted.
    """

    root = _canonical_directory(allowed_root, "allowed_root")
    parts = _relative_parts(relative_path, label)
    if not isinstance(payload, bytes):
        raise SecureControlFileError(f"{label} payload must be bytes")
    if len(payload) > limit:
        raise SecureControlFileError(f"{label} exceeds {limit} bytes")
    if not isinstance(create, bool):
        raise SecureControlFileError("create must be a boolean")
    if create:
        if expected_sha256 is not None:
            raise SecureControlFileError("exclusive create cannot include expected_sha256")
    elif not isinstance(expected_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
        raise SecureControlFileError("update requires a lowercase expected_sha256 digest")

    target_digest = hashlib.sha256(payload).hexdigest()
    temporary_name = f".wuyong-control-{secrets.token_hex(16)}.tmp"
    storage = _windows_storage() if os.name == "nt" else None
    directories: list[Any] = []
    links: list[tuple[Any, str, Any, tuple[int, int]]] = []
    descriptor: int | None = None
    mutex: Any | None = None
    locked = False
    committed = False
    parent: Any | None = None
    try:
        if storage is not None:
            anchor, anchor_stat = storage.open_root(Path(root.anchor))
            directories.append(anchor)
            parent = anchor
            # Serialize the complete verified-parent handle lifetime. A waiter
            # must not keep child-directory handles open while the current
            # writer flushes and commits the replacement on Windows.
            mutex = storage.acquire_mutex(
                (
                    *_directory_identity(anchor_stat),
                    os.path.normcase(str(root)),
                    *(os.path.normcase(part) for part in parts),
                )
            )
        else:
            required = ("O_DIRECTORY", "O_NOFOLLOW", "O_NONBLOCK")
            if os.name != "posix" or fcntl is None or any(not hasattr(os, name) for name in required):
                raise SecureControlFileError("unsupported secure control-file platform")
            traverse_flags = getattr(os, "O_SEARCH", os.O_RDONLY) | os.O_DIRECTORY | os.O_NOFOLLOW
            parent_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
            if hasattr(os, "O_CLOEXEC"):
                traverse_flags |= os.O_CLOEXEC
                parent_flags |= os.O_CLOEXEC
            parent = os.open(os.sep, traverse_flags)
            anchor_stat = os.fstat(parent)
            directories.append(parent)

        root_parts = root.parts[1:]
        directory_parts = (*root_parts, *parts[:-1])
        for index, part in enumerate(directory_parts):
            may_create = create_parents and index >= len(root_parts)
            if storage is not None:
                is_target_parent = index == len(directory_parts) - 1
                may_create_next_parent = (
                    create_parents
                    and index >= len(root_parts) - 1
                    and not is_target_parent
                )
                child, _ = storage.open_child_directory(
                    parent,
                    part,
                    create=may_create,
                    create_children=may_create_next_parent,
                    # The final parent always needs FILE_ADD_FILE/WRITE_DATA:
                    # updates still create a temporary file and flush directory
                    # metadata even when every parent already exists.
                    create_files=is_target_parent,
                )
                if child is None:
                    raise FileNotFoundError(part)
                opened = storage.stat_directory(child)
                path_stat = storage.stat_child(parent, part)
            else:
                step_flags = (
                    parent_flags
                    if index == len(directory_parts) - 1
                    else traverse_flags
                )
                try:
                    path_stat = os.stat(part, dir_fd=parent, follow_symlinks=False)
                    child = os.open(part, step_flags, dir_fd=parent)
                except FileNotFoundError:
                    if not may_create:
                        raise
                    os.mkdir(part, 0o700, dir_fd=parent)
                    os.fsync(parent)
                    path_stat = os.stat(part, dir_fd=parent, follow_symlinks=False)
                    child = os.open(part, step_flags, dir_fd=parent)
                opened = os.fstat(child)
            if not stat.S_ISDIR(opened.st_mode) or not stat.S_ISDIR(path_stat.st_mode):
                if storage is not None:
                    storage.close_directory(child)
                else:
                    os.close(child)
                raise SecureControlFileError(f"{label} parent is not a real directory")
            identity = _directory_identity(opened)
            if identity != _directory_identity(path_stat):
                if storage is not None:
                    storage.close_directory(child)
                else:
                    os.close(child)
                raise SecureControlFileError(f"{label} parent changed during secure open")
            directories.append(child)
            links.append((parent, part, child, identity))
            parent = child

        if storage is None:
            fcntl.flock(parent, fcntl.LOCK_EX)
            locked = True

        target_name = parts[-1]
        current: bytes | None
        try:
            current = _read_open_regular(storage, parent, target_name, limit=limit, label=label)
        except FileNotFoundError:
            current = None
        if create and current is not None:
            raise SecureControlFileError(f"exclusive create failed: {label} already exists")
        if not create:
            if current is None:
                raise SecureControlFileError(f"update failed: {label} does not exist")
            current_digest = hashlib.sha256(current).hexdigest()
            if current_digest != expected_sha256:
                raise SecureControlFileError(
                    f"compare-and-swap conflict for {label}: expected digest does not match"
                )

        if storage is not None:
            descriptor = storage.create_regular_temp(parent, temporary_name)
        else:
            temp_flags = os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
            if hasattr(os, "O_CLOEXEC"):
                temp_flags |= os.O_CLOEXEC
            descriptor = os.open(temporary_name, temp_flags, 0o600, dir_fd=parent)
        _write_all(descriptor, payload, label)
        os.fsync(descriptor)
        os.lseek(descriptor, 0, os.SEEK_SET)
        if _read_fd(descriptor, limit=limit, label=f"temporary {label}") != payload:
            raise SecureControlFileError(f"temporary {label} readback differs")
        os.close(descriptor)
        descriptor = None

        for ancestor, name, child, identity in reversed(links):
            opened = storage.stat_directory(child) if storage is not None else os.fstat(child)
            path_stat = storage.stat_child(ancestor, name) if storage is not None else os.stat(
                name, dir_fd=ancestor, follow_symlinks=False
            )
            if identity != _directory_identity(opened) or identity != _directory_identity(path_stat):
                raise SecureControlFileError(f"{label} parent changed before atomic replace")

        try:
            latest = _read_open_regular(storage, parent, target_name, limit=limit, label=label)
        except FileNotFoundError:
            latest = None
        if create and latest is not None:
            raise SecureControlFileError(
                f"exclusive create conflict for {label}: target appeared during write"
            )
        if not create:
            if latest is None or hashlib.sha256(latest).hexdigest() != expected_sha256:
                raise SecureControlFileError(
                    f"compare-and-swap conflict for {label}: target changed during write"
                )

        if storage is not None:
            storage.replace_child(parent, temporary_name, target_name)
        else:
            os.replace(temporary_name, target_name, src_dir_fd=parent, dst_dir_fd=parent)
        committed = True
        temporary_name = ""
        if storage is not None:
            storage.flush_directory(parent)
        else:
            os.fsync(parent)
        verified = _read_open_regular(storage, parent, target_name, limit=limit, label=label)
        if verified != payload:
            raise SecureControlFileError(f"committed {label} readback differs")
        for ancestor, name, child, identity in reversed(links):
            opened = storage.stat_directory(child) if storage is not None else os.fstat(child)
            path_stat = storage.stat_child(ancestor, name) if storage is not None else os.stat(
                name, dir_fd=ancestor, follow_symlinks=False
            )
            if identity != _directory_identity(opened) or identity != _directory_identity(path_stat):
                raise SecureControlFileError(f"{label} parent changed after atomic replace")
        return {
            "path": str(root.joinpath(*parts)),
            "sha256": target_digest,
            "created": create,
            "replaced": not create,
        }
    except SecureControlFileError:
        raise
    except OSError as exc:
        suffix = "after commit" if committed else "before commit"
        raise SecureControlFileError(f"cannot securely write {label} ({suffix}): {exc}") from exc
    finally:
        if descriptor is not None:
            os.close(descriptor)
        if temporary_name and parent is not None:
            try:
                if storage is not None:
                    storage.unlink_child(parent, temporary_name)
                else:
                    os.unlink(temporary_name, dir_fd=parent)
            except FileNotFoundError:
                pass
            except OSError:
                pass
        if storage is not None and mutex is not None:
            storage.release_mutex(mutex)
        elif locked and parent is not None:
            fcntl.flock(parent, fcntl.LOCK_UN)
        for directory in reversed(directories):
            if storage is not None:
                storage.close_directory(directory)
            else:
                os.close(directory)


def atomic_write_secure_text(
    allowed_root: str | os.PathLike[str],
    relative_path: str | os.PathLike[str],
    payload: str,
    *,
    limit: int,
    label: str,
    create: bool,
    expected_sha256: str | None = None,
    create_parents: bool = False,
) -> dict[str, Any]:
    if not isinstance(payload, str):
        raise SecureControlFileError(f"{label} payload must be text")
    return atomic_write_secure_bytes(
        allowed_root,
        relative_path,
        payload.encode("utf-8"),
        limit=limit,
        label=label,
        create=create,
        expected_sha256=expected_sha256,
        create_parents=create_parents,
    )
