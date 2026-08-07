#!/usr/bin/env python3
"""Bounded, anchored UTF-8 control-file reads for POSIX and Windows."""

from __future__ import annotations

import importlib.util
import os
import stat
import sys
from pathlib import Path
from typing import Any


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
    directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    if hasattr(os, "O_CLOEXEC"):
        directory_flags |= os.O_CLOEXEC
    try:
        root = os.open(os.sep, directory_flags)
        directories.append(root)
        parent = root
        for part in path.parts[1:-1]:
            path_before = os.stat(part, dir_fd=parent, follow_symlinks=False)
            child = os.open(part, directory_flags, dir_fd=parent)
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
