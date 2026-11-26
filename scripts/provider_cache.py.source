#!/usr/bin/env python3
"""Content-addressed offline cache used only by Provider Manager.

The cache is descriptive storage.  It never executes entries from its
manifest and it never installs a Provider.  Provider Manager remains the
single owner of preflight, staging, commit, rollback and receipts.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import os
import platform
import re
import shutil
import stat
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Iterable


SCHEMA_VERSION = "wuyong-provider-cache/v1"
MANIFEST_NAME = "provider-cache-manifest.json"
CACHE_OWNER_NAME = "provider-cache-owner.json"
CACHE_STATE_MARKER = "provider-cache-state.json"
CACHE_OWNER_SECONDARY = "provider-cache-owner.secondary.json"
MANIFEST_SECONDARY = "provider-cache-manifest.secondary.json"
CACHE_LEASE_NAME = "provider-cache-operation.lock"
PRUNE_INTENT_NAME = "provider-cache-prune-intent.json"
MAX_OBJECTS = 100_000
MAX_TOTAL_BYTES = 4 * 1024 * 1024 * 1024
_PORTABLE_PART = re.compile(r"^[^<>:\"|?*\x00-\x1f]+$")
REPOSITORY_ROOT = Path(__file__).resolve().parents[1]


class CacheError(RuntimeError):
    pass


_LEASE_GUARD = threading.RLock()
_PROCESS_LEASES: dict[str, dict[str, Any]] = {}


@contextlib.contextmanager
def cache_operation_lease(
    cache_root: Path,
    *,
    timeout_seconds: float = 60.0,
    create: bool = False,
) -> Any:
    """Serialize cache mutation/verification; process exit releases the lock."""

    lexical_root = Path(os.path.abspath(cache_root))
    _assert_plain_existing_ancestry(lexical_root, "controlled cache root")
    if _lexists(lexical_root) and (_is_indirect(lexical_root) or not lexical_root.is_dir()):
        raise CacheError(f"controlled cache root is indirect or invalid: {lexical_root}")
    if not _lexists(lexical_root):
        if not create:
            raise CacheError(f"controlled cache root does not exist: {lexical_root}")
        lexical_root.mkdir(parents=True, exist_ok=False)
    lexical_root = _plain_root(lexical_root, "controlled cache root")
    key = os.path.normcase(str(lexical_root)) if os.name == "nt" else str(lexical_root)
    with _LEASE_GUARD:
        existing = _PROCESS_LEASES.get(key)
        if existing is not None:
            existing["depth"] = int(existing["depth"]) + 1
            descriptor = int(existing["descriptor"])
        else:
            lease_path = lexical_root / CACHE_LEASE_NAME
            created = False
            flags = os.O_RDWR | getattr(os, "O_BINARY", 0)
            if hasattr(os, "O_NOFOLLOW"):
                flags |= os.O_NOFOLLOW
            try:
                if create:
                    descriptor = os.open(lease_path, flags | os.O_CREAT | os.O_EXCL, 0o600)
                    created = True
                else:
                    descriptor = os.open(lease_path, flags)
            except FileExistsError:
                if _is_indirect(lease_path) or not lease_path.is_file():
                    raise CacheError("controlled cache operation lease is indirect or invalid")
                descriptor = os.open(lease_path, flags)
            except FileNotFoundError as exc:
                raise CacheError("controlled cache operation lease is missing") from exc
            try:
                metadata = os.fstat(descriptor)
                if not stat.S_ISREG(metadata.st_mode):
                    raise CacheError("controlled cache operation lease is not a regular file")
                if _is_indirect(lease_path) or _plain_file_identity(
                    lease_path,
                    "controlled cache operation lease",
                ) != (int(metadata.st_dev), int(metadata.st_ino)):
                    raise CacheError("controlled cache operation lease identity changed")
                deadline = time.monotonic() + timeout_seconds
                while True:
                    try:
                        os.lseek(descriptor, 0, os.SEEK_SET)
                        if os.name == "nt":
                            import msvcrt

                            msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
                        else:
                            import fcntl

                            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except OSError as exc:
                        if time.monotonic() >= deadline:
                            raise CacheError("timed out waiting for controlled cache operation lease") from exc
                        time.sleep(0.05)
                # Windows byte-range locks also exclude reads and writes.  Do
                # not inspect or initialize the marker until this handle owns
                # the lock, and never overwrite an existing marker.
                if _is_indirect(lease_path) or _plain_file_identity(
                    lease_path,
                    "controlled cache operation lease",
                ) != (int(metadata.st_dev), int(metadata.st_ino)):
                    raise CacheError("controlled cache operation lease identity changed")
                if created:
                    os.lseek(descriptor, 0, os.SEEK_SET)
                    os.write(descriptor, b"WUYONG_PROVIDER_CACHE_LEASE_V1\n")
                    os.fsync(descriptor)
                os.lseek(descriptor, 0, os.SEEK_SET)
                lease_bytes = os.read(descriptor, 32)
                if lease_bytes not in {
                    b"WUYONG_PROVIDER_CACHE_LEASE_V1\n",
                    b"WUYONG_PROVIDER_CACHE_LEASE_V1\r\n",
                }:
                    raise CacheError("controlled cache operation lease content is invalid")
            except BaseException:
                os.close(descriptor)
                raise
            _PROCESS_LEASES[key] = {"descriptor": descriptor, "depth": 1}
        # Keep the re-entrant process guard for the complete operation.  The
        # same thread may nest load_and_verify inside materialize, while a
        # different thread cannot mistake that nesting for ownership and
        # enter the cache concurrently.
        try:
            yield lexical_root
        finally:
            row = _PROCESS_LEASES.get(key)
            if row is not None:
                row["depth"] = int(row["depth"]) - 1
                if int(row["depth"]) == 0:
                    _PROCESS_LEASES.pop(key, None)
                    descriptor = int(row["descriptor"])
                    try:
                        os.lseek(descriptor, 0, os.SEEK_SET)
                        if os.name == "nt":
                            import msvcrt

                            msvcrt.locking(descriptor, msvcrt.LK_UNLCK, 1)
                        else:
                            import fcntl

                            fcntl.flock(descriptor, fcntl.LOCK_UN)
                    finally:
                        os.close(descriptor)


def _cache_leased(function: Any) -> Any:
    def wrapped(cache_root: Path, *args: Any, **kwargs: Any) -> Any:
        with cache_operation_lease(cache_root) as lexical_root:
            return function(lexical_root, *args, **kwargs)

    wrapped.__name__ = function.__name__
    wrapped.__doc__ = function.__doc__
    return wrapped


def _cache_leased_create(function: Any) -> Any:
    def wrapped(cache_root: Path, *args: Any, **kwargs: Any) -> Any:
        with cache_operation_lease(cache_root, create=True) as lexical_root:
            return function(lexical_root, *args, **kwargs)

    wrapped.__name__ = function.__name__
    wrapped.__doc__ = function.__doc__
    return wrapped


def _utc_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _test_pause_point(state_name: str) -> None:
    if (
        os.environ.get("WUYONG_PROVIDER_TEST_MODE") != "1"
        or os.environ.get("WUYONG_PROVIDER_TEST_PAUSE_AT") != state_name
    ):
        return
    ready = os.environ.get("WUYONG_PROVIDER_TEST_PAUSE_FILE")
    if ready:
        Path(ready).write_text(
            json.dumps({"state": state_name, "pid": os.getpid()}) + "\n",
            encoding="utf-8",
        )
    deadline = time.monotonic() + 300
    while time.monotonic() < deadline:
        time.sleep(0.1)
    raise CacheError(f"test pause timed out: {state_name}")


def _canonical_digest(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with _open_plain_source(path) as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _open_plain_source(path: Path) -> Any:
    """Open one regular source through a no-follow, parent-bound path."""

    if os.name == "nt":
        return _open_windows_plain_source(path)
    if not hasattr(os, "O_NOFOLLOW"):
        raise CacheError("POSIX no-follow source descriptors are unavailable")
    parent_fd = _open_posix_plain_directory(path.parent)
    try:
        descriptor = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=parent_fd)
    finally:
        os.close(parent_fd)
    metadata = os.fstat(descriptor)
    if not stat.S_ISREG(metadata.st_mode):
        os.close(descriptor)
        raise CacheError(f"cache source is not a regular file: {path}")
    return os.fdopen(descriptor, "rb")


def regular_file_cleanup_identity(path: Path) -> dict[str, int | str]:
    """Return the byte identity seen by exact-object cleanup primitives.

    Windows workspace protection may project logical source bytes through
    ordinary Python reads while the native delete handle sees the backing
    bytes.  Cleanup authority must therefore be recorded through the same
    no-follow native handle that deletion later verifies.
    """

    handle = _open_plain_source(path)
    with handle:
        metadata = os.fstat(handle.fileno())
        if not stat.S_ISREG(metadata.st_mode):
            raise CacheError(f"cleanup identity is not a regular file: {path}")
        digest = hashlib.sha256()
        size = 0
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
            size += len(block)
    return {
        "bytes": size,
        "sha256": digest.hexdigest(),
        "device": int(metadata.st_dev),
        "inode": int(metadata.st_ino),
    }


def rewrite_regular_file_exact(
    path: Path,
    content: bytes,
    *,
    expected_identity: tuple[int, int],
) -> dict[str, int | str]:
    """Rewrite only the previously identified regular-file object.

    The opened object stays pinned for the complete truncate/write/fsync
    sequence.  A concurrent same-name replacement is therefore never
    overwritten; it is detected after the durable write and reported.
    Callers that require interruption recovery must keep another already
    durable slot while this object is being rewritten.
    """

    descriptor: int
    if os.name == "nt":
        import ctypes
        import msvcrt
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        create_file = kernel32.CreateFileW
        create_file.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.LPVOID,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.HANDLE,
        ]
        create_file.restype = wintypes.HANDLE
        close_handle = kernel32.CloseHandle
        close_handle.argtypes = [wintypes.HANDLE]
        close_handle.restype = wintypes.BOOL
        native_handle = create_file(
            str(path),
            0x80000000 | 0x40000000,
            0x00000001 | 0x00000002,
            None,
            3,
            0x00200000 | 0x80000000,
            None,
        )
        if native_handle == wintypes.HANDLE(-1).value:
            error = ctypes.get_last_error()
            raise OSError(error, f"cannot open exact rewrite target: {path}")
        try:
            if not _windows_handle_matches_path(native_handle, path):
                raise CacheError(f"exact rewrite target escaped its lexical path: {path}")
            descriptor = msvcrt.open_osfhandle(
                int(native_handle),
                os.O_RDWR | getattr(os, "O_BINARY", 0),
            )
            native_handle = None
        finally:
            if native_handle is not None:
                close_handle(native_handle)
    else:
        if not hasattr(os, "O_NOFOLLOW"):
            raise CacheError("POSIX exact rewrite requires no-follow file descriptors")
        parent_fd = _open_posix_plain_directory(path.parent)
        try:
            descriptor = os.open(path.name, os.O_RDWR | os.O_NOFOLLOW, dir_fd=parent_fd)
        finally:
            os.close(parent_fd)
    try:
        metadata = os.fstat(descriptor)
        observed_identity = (int(metadata.st_dev), int(metadata.st_ino))
        if not stat.S_ISREG(metadata.st_mode) or observed_identity != expected_identity:
            raise CacheError(f"exact rewrite target identity changed: {path}")
        os.ftruncate(descriptor, 0)
        offset = 0
        while offset < len(content):
            written = os.write(descriptor, content[offset:])
            if written <= 0:
                raise OSError("exact rewrite made no forward progress")
            offset += written
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
    try:
        current = path.lstat()
    except (FileNotFoundError, OSError) as exc:
        raise CacheError(f"exact rewrite target name disappeared: {path}") from exc
    if (int(current.st_dev), int(current.st_ino)) != expected_identity:
        raise CacheError(f"exact rewrite target name was replaced: {path}")
    observed = regular_file_cleanup_identity(path)
    expected_digest = hashlib.sha256(content).hexdigest()
    if int(observed["bytes"]) != len(content) or str(observed["sha256"]) != expected_digest:
        raise CacheError(f"exact rewrite target content differs after fsync: {path}")
    _fsync_plain_directory(path.parent, "exact rewrite parent")
    return observed


def read_regular_file_exact(
    path: Path,
    *,
    expected_identity: tuple[int, int],
    maximum_bytes: int = 16 * 1024 * 1024,
) -> bytes:
    """Read only the exact regular-file object identified by the caller."""

    if maximum_bytes < 1:
        raise CacheError("exact read byte limit must be positive")
    if os.name == "nt":
        handle = _open_windows_plain_source(path)
        with handle:
            metadata = os.fstat(handle.fileno())
            if (int(metadata.st_dev), int(metadata.st_ino)) != expected_identity:
                raise CacheError(f"exact read target identity changed: {path}")
            raw = handle.read(maximum_bytes + 1)
    else:
        if not hasattr(os, "O_NOFOLLOW"):
            raise CacheError("POSIX exact read requires no-follow file descriptors")
        parent_fd = _open_posix_plain_directory(path.parent)
        try:
            descriptor = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=parent_fd)
        finally:
            os.close(parent_fd)
        try:
            metadata = os.fstat(descriptor)
            if (
                not stat.S_ISREG(metadata.st_mode)
                or (int(metadata.st_dev), int(metadata.st_ino)) != expected_identity
            ):
                raise CacheError(f"exact read target identity changed: {path}")
            blocks: list[bytes] = []
            size = 0
            while True:
                block = os.read(descriptor, min(1024 * 1024, maximum_bytes + 1 - size))
                if not block:
                    break
                blocks.append(block)
                size += len(block)
                if size > maximum_bytes:
                    break
            raw = b"".join(blocks)
        finally:
            os.close(descriptor)
    if len(raw) > maximum_bytes:
        raise CacheError(f"exact read target exceeds its byte limit: {path}")
    try:
        current = path.lstat()
    except (FileNotFoundError, OSError) as exc:
        raise CacheError(f"exact read target name disappeared: {path}") from exc
    if (int(current.st_dev), int(current.st_ino)) != expected_identity:
        raise CacheError(f"exact read target name was replaced: {path}")
    return raw


def _deletion_quarantine_name(path: Path, expected_sha256: str) -> str:
    """Return a deterministic, content-bound POSIX deletion continuation."""

    name_digest = hashlib.sha256(os.fsencode(path.name)).hexdigest()[:16]
    return f".wuyong-delete-{expected_sha256}-{name_digest}"


def deletion_quarantine_path(path: Path, expected_sha256: str) -> Path:
    return path.with_name(_deletion_quarantine_name(path, expected_sha256))


def directory_deletion_quarantine_path(path: Path, quarantine_token: str) -> Path:
    return path.with_name(f".wuyong-delete-dir-{quarantine_token}")


def _open_posix_plain_directory(path: Path) -> int:
    """Open an absolute directory one component at a time without following links."""

    if os.name == "nt" or not hasattr(os, "O_DIRECTORY") or not hasattr(os, "O_NOFOLLOW"):
        raise CacheError("POSIX no-follow directory descriptors are unavailable")
    lexical = Path(os.path.abspath(path))
    anchor = Path(lexical.anchor)
    traverse_flags = getattr(os, "O_SEARCH", os.O_RDONLY) | os.O_DIRECTORY | os.O_NOFOLLOW
    leaf_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    parts = lexical.parts[1:]
    descriptor = os.open(anchor, traverse_flags if parts else leaf_flags)
    try:
        for index, part in enumerate(parts):
            flags = leaf_flags if index == len(parts) - 1 else traverse_flags
            next_descriptor = os.open(
                part,
                flags,
                dir_fd=descriptor,
            )
            os.close(descriptor)
            descriptor = next_descriptor
        return descriptor
    except BaseException:
        os.close(descriptor)
        raise


def _windows_normalized_final_path(value: str) -> str:
    normalized = value
    if normalized.startswith("\\\\?\\UNC\\"):
        normalized = "\\\\" + normalized[8:]
    elif normalized.startswith("\\\\?\\"):
        normalized = normalized[4:]
    return os.path.normcase(os.path.abspath(normalized)).rstrip("\\/")


def _windows_handle_matches_path(handle: Any, path: Path) -> bool:
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    get_final_path = kernel32.GetFinalPathNameByHandleW
    get_final_path.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
    get_final_path.restype = wintypes.DWORD
    required = int(get_final_path(handle, None, 0, 0))
    if required <= 0:
        return False
    buffer = ctypes.create_unicode_buffer(required + 1)
    written = int(get_final_path(handle, buffer, len(buffer), 0))
    if written <= 0 or written >= len(buffer):
        return False
    return _windows_normalized_final_path(buffer.value) == _windows_normalized_final_path(str(path))


def delete_regular_file_if_exact(
    path: Path,
    *,
    expected_bytes: int,
    expected_sha256: str,
    expected_identity: tuple[int, int] | None = None,
) -> bool:
    """Delete the exact opened file, never a later same-name replacement."""

    if os.name == "nt":
        import ctypes
        import msvcrt
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        create_file = kernel32.CreateFileW
        create_file.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.LPVOID,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.HANDLE,
        ]
        create_file.restype = wintypes.HANDLE
        close_handle = kernel32.CloseHandle
        close_handle.argtypes = [wintypes.HANDLE]
        close_handle.restype = wintypes.BOOL
        handle = create_file(
            str(path),
            0x80000000 | 0x00010000,
            0x00000001 | 0x00000002 | 0x00000004,
            None,
            3,
            0x00200000,
            None,
        )
        if handle == wintypes.HANDLE(-1).value:
            return False
        descriptor: int | None = None
        try:
            if not _windows_handle_matches_path(handle, path):
                return False
            descriptor = msvcrt.open_osfhandle(int(handle), os.O_RDONLY | getattr(os, "O_BINARY", 0))
            handle = None
            metadata = os.fstat(descriptor)
            if (
                not stat.S_ISREG(metadata.st_mode)
                or int(metadata.st_size) != int(expected_bytes)
                or (
                    expected_identity is not None
                    and (int(metadata.st_dev), int(metadata.st_ino)) != expected_identity
                )
            ):
                return False
            digest = hashlib.sha256()
            while True:
                block = os.read(descriptor, 1024 * 1024)
                if not block:
                    break
                digest.update(block)
            if digest.hexdigest() != expected_sha256:
                return False

            class _FileDispositionInformation(ctypes.Structure):
                _fields_ = [("DeleteFile", wintypes.BOOL)]

            set_information = kernel32.SetFileInformationByHandle
            set_information.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
            set_information.restype = wintypes.BOOL
            disposition = _FileDispositionInformation(True)
            native_handle = wintypes.HANDLE(msvcrt.get_osfhandle(descriptor))
            if set_information(native_handle, 4, ctypes.byref(disposition), ctypes.sizeof(disposition)):
                return True

            # Git pack files are normally read-only.  Only after the exact
            # opened bytes and identity have passed may that attribute be
            # ignored for deletion; no path-based chmod can touch a replacement.
            class _FileAttributeTagInformation(ctypes.Structure):
                _fields_ = [("FileAttributes", wintypes.DWORD), ("ReparseTag", wintypes.DWORD)]

            get_information = kernel32.GetFileInformationByHandleEx
            get_information.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
            get_information.restype = wintypes.BOOL
            attributes = _FileAttributeTagInformation()
            if (
                not get_information(native_handle, 9, ctypes.byref(attributes), ctypes.sizeof(attributes))
                or not attributes.FileAttributes & 0x00000001
                or attributes.FileAttributes & 0x00000400
            ):
                return False
            # ReOpenFile stays bound to the already verified object.  Ordinary
            # writable files never request the additional WRITE_ATTRIBUTES right.
            reopen_file = kernel32.ReOpenFile
            reopen_file.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD]
            reopen_file.restype = wintypes.HANDLE
            readonly_handle = reopen_file(
                native_handle,
                0x80000000 | 0x00010000 | 0x00000100,
                0x00000001 | 0x00000002 | 0x00000004,
                0,
            )
            if readonly_handle == wintypes.HANDLE(-1).value:
                return False
            try:
                if not _windows_handle_matches_path(readonly_handle, path):
                    return False

                class _FileDispositionInformationEx(ctypes.Structure):
                    _fields_ = [("Flags", wintypes.DWORD)]

                # DELETE | IGNORE_READONLY_ATTRIBUTE does not clear attributes;
                # an unsuccessful deletion therefore leaves the file unchanged.
                extended = _FileDispositionInformationEx(0x00000001 | 0x00000010)
                return bool(set_information(readonly_handle, 21, ctypes.byref(extended), ctypes.sizeof(extended)))
            finally:
                close_handle(readonly_handle)
        except OSError:
            return False
        finally:
            if descriptor is not None:
                os.close(descriptor)
            elif handle is not None:
                close_handle(handle)

    if not hasattr(os, "O_NOFOLLOW") or not hasattr(os, "O_DIRECTORY"):
        return False
    parent_fd: int | None = None
    descriptor: int | None = None
    quarantine_name = _deletion_quarantine_name(path, expected_sha256)
    try:
        parent_fd = _open_posix_plain_directory(path.parent)
        original_exists = True
        try:
            os.stat(path.name, dir_fd=parent_fd, follow_symlinks=False)
        except FileNotFoundError:
            original_exists = False
        quarantine_exists = True
        try:
            os.stat(quarantine_name, dir_fd=parent_fd, follow_symlinks=False)
        except FileNotFoundError:
            quarantine_exists = False
        if original_exists and quarantine_exists:
            original_row = os.stat(path.name, dir_fd=parent_fd, follow_symlinks=False)
            quarantine_row = os.stat(quarantine_name, dir_fd=parent_fd, follow_symlinks=False)
            if (original_row.st_dev, original_row.st_ino) != (quarantine_row.st_dev, quarantine_row.st_ino):
                return False
        if not original_exists and not quarantine_exists:
            return False
        selected_name = path.name if original_exists else quarantine_name
        descriptor = os.open(selected_name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=parent_fd)
        metadata = os.fstat(descriptor)
        if (
            not stat.S_ISREG(metadata.st_mode)
            or int(metadata.st_size) != int(expected_bytes)
            or (
                expected_identity is not None
                and (int(metadata.st_dev), int(metadata.st_ino)) != expected_identity
            )
        ):
            return False
        digest = hashlib.sha256()
        while True:
            block = os.read(descriptor, 1024 * 1024)
            if not block:
                break
            digest.update(block)
        if digest.hexdigest() != expected_sha256:
            return False
        if original_exists and not quarantine_exists:
            # A hard link is an atomic, no-replace claim of the exact inode.
            # Its deterministic name lets a later process recognize and
            # finish the operation after SIGKILL between the two unlinks.
            os.link(
                path.name,
                quarantine_name,
                src_dir_fd=parent_fd,
                dst_dir_fd=parent_fd,
                follow_symlinks=False,
            )
            moved = os.stat(quarantine_name, dir_fd=parent_fd, follow_symlinks=False)
            if (int(moved.st_dev), int(moved.st_ino)) != (int(metadata.st_dev), int(metadata.st_ino)):
                return False
            os.fsync(parent_fd)
            _test_pause_point("posix-file-delete-linked")
        if original_exists:
            current = os.stat(path.name, dir_fd=parent_fd, follow_symlinks=False)
            if (int(current.st_dev), int(current.st_ino)) != (int(metadata.st_dev), int(metadata.st_ino)):
                return False
            os.unlink(path.name, dir_fd=parent_fd)
            os.fsync(parent_fd)
            _test_pause_point("posix-file-delete-quarantined")
        os.unlink(quarantine_name, dir_fd=parent_fd)
        os.fsync(parent_fd)
        return True
    except OSError:
        return False
    finally:
        if descriptor is not None:
            os.close(descriptor)
        if parent_fd is not None:
            os.close(parent_fd)


def delete_plain_directory_if_exact(
    path: Path,
    *,
    expected_identity: tuple[int, int],
    quarantine_token: str,
) -> bool:
    """Delete the exact empty directory, preserving a same-name replacement."""

    if not re.fullmatch(r"[0-9a-f]{16,64}", quarantine_token):
        return False
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        create_file = kernel32.CreateFileW
        create_file.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.LPVOID,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.HANDLE,
        ]
        create_file.restype = wintypes.HANDLE
        handle = create_file(
            str(path),
            0x80000000 | 0x00010000,
            0x00000001 | 0x00000002 | 0x00000004,
            None,
            3,
            0x02000000 | 0x00200000,
            None,
        )
        if handle == wintypes.HANDLE(-1).value:
            return False
        close_handle = kernel32.CloseHandle
        close_handle.argtypes = [wintypes.HANDLE]
        close_handle.restype = wintypes.BOOL
        try:
            if not _windows_handle_matches_path(handle, path):
                return False
            class _ByHandleFileInformation(ctypes.Structure):
                _fields_ = [
                    ("dwFileAttributes", wintypes.DWORD),
                    ("ftCreationTime", wintypes.FILETIME),
                    ("ftLastAccessTime", wintypes.FILETIME),
                    ("ftLastWriteTime", wintypes.FILETIME),
                    ("dwVolumeSerialNumber", wintypes.DWORD),
                    ("nFileSizeHigh", wintypes.DWORD),
                    ("nFileSizeLow", wintypes.DWORD),
                    ("nNumberOfLinks", wintypes.DWORD),
                    ("nFileIndexHigh", wintypes.DWORD),
                    ("nFileIndexLow", wintypes.DWORD),
                ]

            information = _ByHandleFileInformation()
            get_information = kernel32.GetFileInformationByHandle
            get_information.argtypes = [wintypes.HANDLE, ctypes.POINTER(_ByHandleFileInformation)]
            get_information.restype = wintypes.BOOL
            if not get_information(handle, ctypes.byref(information)):
                return False
            file_index = (int(information.nFileIndexHigh) << 32) | int(information.nFileIndexLow)
            if (
                information.dwFileAttributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
                or not information.dwFileAttributes & stat.FILE_ATTRIBUTE_DIRECTORY
                or file_index != expected_identity[1]
                or _plain_directory_identity(path, "directory deletion target") != expected_identity
            ):
                return False
            class _FileDispositionInformation(ctypes.Structure):
                _fields_ = [("DeleteFile", wintypes.BOOL)]

            disposition = _FileDispositionInformation(True)
            set_information = kernel32.SetFileInformationByHandle
            set_information.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
            set_information.restype = wintypes.BOOL
            return bool(set_information(handle, 4, ctypes.byref(disposition), ctypes.sizeof(disposition)))
        finally:
            close_handle(handle)

    if not hasattr(os, "O_NOFOLLOW") or not hasattr(os, "O_DIRECTORY"):
        return False
    parent_fd: int | None = None
    descriptor: int | None = None
    quarantine_name = f".wuyong-delete-dir-{quarantine_token}"
    try:
        parent_fd = _open_posix_plain_directory(path.parent)
        selected_name = path.name
        try:
            descriptor = os.open(selected_name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent_fd)
        except FileNotFoundError:
            selected_name = quarantine_name
            descriptor = os.open(selected_name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent_fd)
        metadata = os.fstat(descriptor)
        if (int(metadata.st_dev), int(metadata.st_ino)) != expected_identity:
            return False
        if os.listdir(descriptor):
            return False
        if selected_name == path.name:
            quarantine_path = path.with_name(quarantine_name)
            _claim_directory_no_replace(
                path,
                quarantine_path,
                expected_source_identity=expected_identity,
            )
            moved = os.stat(quarantine_name, dir_fd=parent_fd, follow_symlinks=False)
            if (int(moved.st_dev), int(moved.st_ino)) != expected_identity:
                return False
            os.fsync(parent_fd)
            _test_pause_point("posix-directory-delete-quarantined")
        os.rmdir(quarantine_name, dir_fd=parent_fd)
        os.fsync(parent_fd)
        return True
    except OSError:
        return False
    finally:
        if descriptor is not None:
            os.close(descriptor)
        if parent_fd is not None:
            os.close(parent_fd)


def _is_indirect(path: Path) -> bool:
    try:
        metadata = path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(metadata.st_mode) or bool(
        os.name == "nt"
        and getattr(metadata, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _lexists(path: Path) -> bool:
    try:
        path.lstat()
    except FileNotFoundError:
        return False
    return True


def _plain_directory_identity(path: Path, label: str) -> tuple[int, int]:
    _assert_plain_existing_ancestry(path, label)
    if _is_indirect(path):
        raise CacheError(f"{label} is indirect: {path}")
    try:
        metadata = path.lstat()
    except (FileNotFoundError, OSError) as exc:
        raise CacheError(f"{label} is unavailable: {path}") from exc
    if not stat.S_ISDIR(metadata.st_mode):
        raise CacheError(f"{label} is not a plain directory: {path}")
    return int(metadata.st_dev), int(metadata.st_ino)


def _plain_file_identity(path: Path, label: str) -> tuple[int, int]:
    _assert_plain_existing_ancestry(path.parent, label)
    if _is_indirect(path):
        raise CacheError(f"{label} is indirect: {path}")
    try:
        metadata = path.lstat()
    except (FileNotFoundError, OSError) as exc:
        raise CacheError(f"{label} is unavailable: {path}") from exc
    if not stat.S_ISREG(metadata.st_mode):
        raise CacheError(f"{label} is not a regular file: {path}")
    return int(metadata.st_dev), int(metadata.st_ino)


def _directory_identity_matches(path: Path, expected: tuple[int, int], label: str) -> None:
    if _plain_directory_identity(path, label) != expected:
        raise CacheError(f"{label} identity changed: {path}")


def _fsync_plain_directory(path: Path, label: str) -> None:
    if os.name == "nt":
        return
    if not hasattr(os, "O_DIRECTORY") or not hasattr(os, "O_NOFOLLOW"):
        raise CacheError(f"{label} cannot be durably synchronized without no-follow directory support")
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _relative(value: str) -> Path:
    path = Path(value)
    if (
        not value
        or path.is_absolute()
        or any(part in {"", ".", ".."} or not _PORTABLE_PART.fullmatch(part) for part in path.parts)
    ):
        raise CacheError(f"cache logical path is not portable: {value}")
    return path


def _plain_root(path: Path, label: str) -> Path:
    lexical = Path(os.path.abspath(path))
    _assert_plain_existing_ancestry(lexical, label)
    if not lexical.is_dir():
        raise CacheError(f"{label} is unavailable or has the wrong type: {lexical}")
    return lexical


def _assert_plain_existing_ancestry(lexical: Path, label: str) -> None:
    parts = lexical.parts
    current = Path(parts[0]) if parts else lexical
    for part in parts[1:]:
        current /= part
        if _is_indirect(current):
            raise CacheError(f"{label} indirection is forbidden: {current}")


def _plain_file(path: Path, root: Path) -> Path:
    lexical = Path(os.path.abspath(path))
    lexical_root = _plain_root(root, "cache root")
    root = lexical_root.resolve(strict=True)
    try:
        lexical.relative_to(root)
    except ValueError as exc:
        raise CacheError(f"cache file escapes its root: {path}") from exc
    current = root
    for part in lexical.relative_to(root).parts:
        current /= part
        if _is_indirect(current):
            raise CacheError(f"cache indirection is forbidden: {current}")
    try:
        resolved = lexical.resolve(strict=True)
    except (FileNotFoundError, OSError) as exc:
        raise CacheError(f"cache object is missing or inaccessible: {lexical}") from exc
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise CacheError(f"resolved cache file escapes its root: {path}") from exc
    if not resolved.is_file():
        raise CacheError(f"cache object is not a regular file: {resolved}")
    return resolved


def lock_digest(lock: dict[str, Any]) -> str:
    return _canonical_digest(lock)


def _current_completeness_profile() -> dict[str, Any]:
    operating_system = {"win32": "windows", "linux": "linux", "darwin": "macos"}.get(sys.platform, sys.platform)
    architecture = platform.machine().casefold()
    architecture = {"amd64": "x86_64", "x64": "x86_64", "aarch64": "arm64"}.get(architecture, architecture)
    libc_name, libc_version = platform.libc_ver() if operating_system == "linux" else ("", "")
    return {
        "operating_system": operating_system,
        "architecture": architecture,
        "python_implementation": sys.implementation.name,
        "python_major_minor": f"{sys.version_info.major}.{sys.version_info.minor}",
        "libc": {"name": libc_name, "version": libc_version} if operating_system == "linux" else None,
        "npm_os": {"windows": "win32", "macos": "darwin"}.get(operating_system, operating_system),
        "npm_cpu": {"x86_64": "x64", "arm64": "arm64"}.get(architecture, architecture),
    }


def _locked_rows(lock: dict[str, Any]) -> dict[str, dict[str, Any]]:
    rows = lock.get("providers")
    if not isinstance(rows, list):
        raise CacheError("Provider Lock providers must be an array")
    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or row["id"] in result:
            raise CacheError("Provider Lock has malformed or duplicate Provider rows")
        result[row["id"]] = row
    return result


def selected_artifact(row: dict[str, Any]) -> dict[str, Any]:
    """Select the current host's locked archive without changing lock identity."""
    variants = row.get("platform_artifacts")
    if variants is None:
        return row
    if not isinstance(variants, list) or not variants:
        raise CacheError("platform artifact matrix is missing or malformed")
    profile = _current_completeness_profile()
    key = (profile["operating_system"], profile["architecture"])
    seen: set[tuple[str, str]] = set()
    selected: dict[str, Any] | None = None
    for variant in variants:
        if not isinstance(variant, dict):
            raise CacheError("platform artifact row is malformed")
        variant_key = (str(variant.get("platform") or ""), str(variant.get("architecture") or ""))
        if not all(variant_key) or variant_key in seen:
            raise CacheError("platform artifact matrix has missing or duplicate host identities")
        seen.add(variant_key)
        if variant_key == key:
            selected = variant
    if selected is None:
        raise CacheError(f"no locked artifact for current host: {key[0]}/{key[1]}")
    return {**row, **selected}


def _repository_contract_file(relative_value: Any, expected_sha256: Any, label: str) -> Path:
    relative = Path(str(relative_value or ""))
    if not str(relative_value or "") or relative.is_absolute() or ".." in relative.parts:
        raise CacheError(f"{label} repository path is malformed")
    repository_root = _plain_root(REPOSITORY_ROOT, "repository root")
    candidate = Path(os.path.abspath(repository_root / relative))
    try:
        candidate.relative_to(repository_root)
    except ValueError as exc:
        raise CacheError(f"{label} escapes the repository root") from exc
    candidate = _plain_file(candidate, repository_root)
    digest = str(expected_sha256 or "")
    if not re.fullmatch(r"[0-9a-f]{64}", digest) or _sha256(candidate) != digest:
        raise CacheError(f"{label} repository identity mismatch")
    return candidate


def _repository_projection_file(relative_value: str, label: str) -> Path:
    relative = Path(relative_value)
    if not relative_value or relative.is_absolute() or ".." in relative.parts:
        raise CacheError(f"{label} repository path is malformed")
    repository_root = _plain_root(REPOSITORY_ROOT, "repository root")
    candidate = Path(os.path.abspath(repository_root / relative))
    try:
        candidate.relative_to(repository_root)
    except ValueError as exc:
        raise CacheError(f"{label} escapes the repository root") from exc
    return _plain_file(candidate, repository_root)


def _python_dependency_contracts(lock: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Load trusted hashed requirements bound to checked-in uv facts."""

    contracts: dict[str, dict[str, Any]] = {}
    for provider_id in ("graphify", "code-review-graph"):
        provider = _locked_rows(lock).get(provider_id)
        if provider is None:
            continue
        dependency = provider.get("dependency_lock")
        if not isinstance(dependency, dict) or dependency.get("kind") != "wuyong-frozen-uv-lock":
            raise CacheError(f"{provider_id}: frozen dependency lock contract is unavailable")
        uv_lock = _repository_contract_file(
            dependency.get("repository_path"),
            dependency.get("sha256"),
            f"{provider_id} uv.lock",
        )
        project_manifest = _repository_contract_file(
            dependency.get("project_manifest"),
            dependency.get("project_manifest_sha256"),
            f"{provider_id} project manifest",
        )
        expected_lock_path = f"external-projects/locks/{provider_id}/uv.lock"
        expected_project_path = f"external-projects/locks/{provider_id}/pyproject.toml"
        requirements_path = f"external-projects/locks/{provider_id}/requirements.locked.txt"
        requirements = _repository_projection_file(
            requirements_path,
            f"{provider_id} canonical requirements projection",
        )
        selected_extras = dependency.get("selected_extras")
        expected_extras = ["pdf", "office", "chinese"] if provider_id == "graphify" else []
        export_contract = {
            "no_header": True,
            "no_dev": True,
            "no_emit_project": True,
            "selected_extras": selected_extras,
        }
        if (
            dependency.get("frozen_mode_required") is not True
            or dependency.get("repository_path") != expected_lock_path
            or dependency.get("project_manifest") != expected_project_path
            or not isinstance(selected_extras, list)
            or selected_extras != expected_extras
            or not requirements.read_bytes().strip()
        ):
            raise CacheError(f"{provider_id}: canonical requirements export contract is malformed")
        contracts[provider_id] = {
            "uv_lock_sha256": _sha256(uv_lock),
            "project_manifest_sha256": _sha256(project_manifest),
            "canonical_requirements_sha256": _sha256(requirements),
            "canonical_requirements_path": requirements_path,
            "canonical_requirements_export": export_contract,
            "source": requirements,
        }
    return contracts


def _dependency_contract_manifest(lock: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        provider_id: {key: value for key, value in contract.items() if key != "source"}
        for provider_id, contract in _python_dependency_contracts(lock).items()
    }


def _normalized_flat_requirements(path: Path, root: Path) -> bytes:
    """Remove only uv's two-line generated header and normalize newlines."""

    source = _plain_file(path, root)
    try:
        text = source.read_text(encoding="utf-8")
    except UnicodeError as exc:
        raise CacheError(f"flat requirements are not UTF-8: {source.name}") from exc
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = normalized.split("\n")
    if lines and lines[0] == "# This file was autogenerated by uv via the following command:":
        if len(lines) < 2 or not lines[1].startswith("#    uv export "):
            raise CacheError(f"flat requirements have a malformed uv header: {source.name}")
        lines = lines[2:]
    return "\n".join(lines).encode("utf-8")


def _validate_locked_artifact(path: Path, row: dict[str, Any]) -> None:
    locked_size = row.get("artifact_size_bytes")
    if isinstance(locked_size, int) and locked_size >= 0 and path.stat().st_size != locked_size:
        raise CacheError(f"{row['id']}: locked artifact size mismatch")
    identity = str(row.get("artifact_sha256_or_registry_integrity") or "")
    if identity.startswith("sha256:"):
        if _sha256(path) != identity.removeprefix("sha256:"):
            raise CacheError(f"{row['id']}: locked artifact SHA-256 mismatch")
    elif re.fullmatch(r"[0-9a-f]{64}", identity):
        if _sha256(path) != identity:
            raise CacheError(f"{row['id']}: locked artifact SHA-256 mismatch")
    elif identity.startswith("sha512-"):
        try:
            expected = base64.b64decode(identity.removeprefix("sha512-"), validate=True)
        except ValueError as exc:
            raise CacheError(f"{row['id']}: malformed registry integrity") from exc
        digest = hashlib.sha512(path.read_bytes()).digest()
        if digest != expected:
            raise CacheError(f"{row['id']}: locked registry integrity mismatch")
    else:
        raise CacheError(f"{row['id']}: locked artifact has no supported fixed integrity")


def _object_path(cache_root: Path, digest: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise CacheError("cache object digest is malformed")
    return cache_root / "objects" / "sha256" / digest[:2] / digest


def _object_owner_path(cache_root: Path, digest: str) -> Path:
    return _object_path(cache_root, digest).with_name(f"{digest}.owner.json")


def _cache_state_slot_names(path_name: str) -> tuple[str, str]:
    if path_name == CACHE_OWNER_NAME:
        return CACHE_OWNER_NAME, CACHE_OWNER_SECONDARY
    if path_name == MANIFEST_NAME:
        return MANIFEST_NAME, MANIFEST_SECONDARY
    raise CacheError(f"unsupported cache state file: {path_name}")


def _load_cache_state_marker(cache_root: Path) -> dict[str, Any]:
    marker_path = _plain_file(cache_root / CACHE_STATE_MARKER, cache_root)
    observed_marker_identity = _plain_file_identity(marker_path, "controlled cache state marker")
    try:
        marker = json.loads(
            read_regular_file_exact(
                marker_path,
                expected_identity=observed_marker_identity,
            ).decode("utf-8")
        )
    except Exception as exc:
        raise CacheError(f"controlled cache state marker is malformed: {exc}") from exc
    rows = marker.get("slot_identities") if isinstance(marker, dict) else None
    expected_names = {
        CACHE_OWNER_NAME,
        CACHE_OWNER_SECONDARY,
        MANIFEST_NAME,
        MANIFEST_SECONDARY,
    }
    if (
        not isinstance(marker, dict)
        or marker.get("schema_version") != "wuyong-provider-cache-state/v1"
        or Path(os.path.abspath(str(marker.get("cache_root") or ""))) != cache_root
        or not re.fullmatch(r"[0-9a-f]{32}", str(marker.get("cache_id") or ""))
        or not isinstance(rows, dict)
        or set(rows) != expected_names
    ):
        raise CacheError("controlled cache state marker identity cannot be proven")
    for name, row in rows.items():
        slot = cache_root / name
        if (
            not isinstance(row, list)
            or len(row) != 2
            or not all(isinstance(value, int) for value in row)
            or _plain_file_identity(slot, f"controlled cache state slot {name}")
            != (int(row[0]), int(row[1]))
        ):
            raise CacheError("controlled cache state slot identity changed")
    return marker


def _cache_state_candidates(
    cache_root: Path,
    path_name: str,
    marker: dict[str, Any],
) -> list[tuple[int, Path, dict[str, Any]]]:
    names = _cache_state_slot_names(path_name)
    identities = marker["slot_identities"]
    candidates: list[tuple[int, Path, dict[str, Any]]] = []
    for name in names:
        slot = cache_root / name
        try:
            expected = (int(identities[name][0]), int(identities[name][1]))
            raw = read_regular_file_exact(slot, expected_identity=expected)
            payload = json.loads(raw.decode("utf-8"))
        except Exception:
            continue
        generation = payload.get("cache_state_generation") if isinstance(payload, dict) else None
        if (
            not isinstance(payload, dict)
            or not isinstance(generation, int)
            or generation < 0
            or _path_identity_tuple(slot) != expected
        ):
            continue
        candidates.append((generation, slot, payload))
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates


def _path_identity_tuple(path: Path) -> tuple[int, int]:
    metadata = path.lstat()
    return int(metadata.st_dev), int(metadata.st_ino)


def _load_cache_state_json(cache_root: Path, path_name: str, label: str) -> dict[str, Any]:
    marker = _load_cache_state_marker(cache_root)
    candidates = _cache_state_candidates(cache_root, path_name, marker)
    if not candidates:
        raise CacheError(f"{label} has no complete fixed-identity generation")
    payload = dict(candidates[0][2])
    payload.pop("cache_state_generation", None)
    return payload


def _write_cache_state_json(path: Path, value: dict[str, Any]) -> dict[str, Any]:
    cache_root = Path(os.path.abspath(path.parent))
    marker = _load_cache_state_marker(cache_root)
    candidates = _cache_state_candidates(cache_root, path.name, marker)
    names = _cache_state_slot_names(path.name)
    if candidates:
        current_generation, current_path, _payload = candidates[0]
        next_name = names[1] if current_path.name == names[0] else names[0]
        generation = current_generation + 1
    else:
        next_name = names[0]
        generation = 0
    next_path = cache_root / next_name
    next_payload = dict(value)
    next_payload.pop("cache_state_generation", None)
    next_payload["cache_state_generation"] = generation
    raw = (json.dumps(next_payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    expected = marker["slot_identities"][next_name]
    rewrite_regular_file_exact(
        next_path,
        raw,
        expected_identity=(int(expected[0]), int(expected[1])),
    )
    return regular_file_cleanup_identity(next_path)


def _initialize_cache_state(cache_root: Path, owner: dict[str, Any]) -> dict[str, Any]:
    """Create fixed cache-state slots and a mutually bound root marker."""

    cache_id = str(owner.get("cache_id") or "")
    if not re.fullmatch(r"[0-9a-f]{32}", cache_id):
        raise CacheError("controlled cache owner has no canonical cache identity")
    paths = {
        CACHE_OWNER_NAME: cache_root / CACHE_OWNER_NAME,
        CACHE_OWNER_SECONDARY: cache_root / CACHE_OWNER_SECONDARY,
        MANIFEST_NAME: cache_root / MANIFEST_NAME,
        MANIFEST_SECONDARY: cache_root / MANIFEST_SECONDARY,
    }
    identities: dict[str, list[int]] = {}
    for name, path in paths.items():
        if _lexists(path):
            if _is_indirect(path) or not path.is_file():
                raise CacheError(f"controlled cache state slot is indirect or invalid: {path}")
            identity = _plain_file_identity(path, f"controlled cache state slot {name}")
        else:
            created = _atomic_json_new(path, {})
            identity = (int(created["device"]), int(created["inode"]))
        identities[name] = [int(identity[0]), int(identity[1])]
    _test_pause_point("cache-state-slots-created")
    marker_path = cache_root / CACHE_STATE_MARKER
    if _lexists(marker_path):
        raise CacheError("controlled cache state marker already exists without a valid state")
    marker = {
        "schema_version": "wuyong-provider-cache-state/v1",
        "cache_id": cache_id,
        "cache_root": str(cache_root),
        "slot_identities": identities,
        "created_at": _utc_now(),
    }
    marker_published = _atomic_json_new(marker_path, marker)
    _test_pause_point("cache-state-marker-published")
    marker_identity = [int(marker_published["device"]), int(marker_published["inode"])]
    owner = dict(owner)
    owner["cache_state_marker_identity"] = marker_identity
    _write_cache_state_json(cache_root / CACHE_OWNER_NAME, owner)
    return owner


def _atomic_json(path: Path, value: dict[str, Any]) -> dict[str, Any]:
    """Publish JSON without overwriting a same-name replacement object."""

    path.parent.mkdir(parents=True, exist_ok=True)
    if path.name in {CACHE_OWNER_NAME, MANIFEST_NAME} and _lexists(path.parent / CACHE_STATE_MARKER):
        return _write_cache_state_json(path, value)
    parent_identity = _plain_directory_identity(path.parent, "controlled cache JSON parent")
    raw = (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    if _lexists(path):
        if _is_indirect(path) or not path.is_file():
            raise CacheError(f"controlled cache JSON target is indirect or invalid: {path}")
        target_identity = _plain_file_identity(path, "controlled cache JSON target")
        _directory_identity_matches(path.parent, parent_identity, "controlled cache JSON parent")
        return rewrite_regular_file_exact(
            path,
            raw,
            expected_identity=target_identity,
        )
    descriptor, raw_temp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary = Path(raw_temp)
    temporary_identity: tuple[int, int] | None = None
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        temporary_identity = _plain_file_identity(temporary, "controlled cache JSON candidate")
        _directory_identity_matches(path.parent, parent_identity, "controlled cache JSON parent")
        claim_path_no_replace(
            temporary,
            path,
            expected_source_identity=temporary_identity,
        )
        published = regular_file_cleanup_identity(path)
        if (
            published["bytes"] != len(raw)
            or published["sha256"] != hashlib.sha256(raw).hexdigest()
            or (int(published["device"]), int(published["inode"])) != temporary_identity
        ):
            raise CacheError("controlled cache JSON publication changed")
        _fsync_plain_directory(path.parent, "controlled cache JSON parent")
        return published
    finally:
        if _lexists(temporary) and temporary_identity is not None:
            delete_regular_file_if_exact(
                temporary,
                expected_bytes=len(raw),
                expected_sha256=hashlib.sha256(raw).hexdigest(),
                expected_identity=temporary_identity,
            )


def _atomic_json_new(path: Path, value: dict[str, Any]) -> dict[str, Any]:
    """Publish a new JSON record without replacing an existing object."""

    if _lexists(path):
        raise CacheError(f"controlled cache record already exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary = Path(temporary_name)
    temporary_identity: tuple[int, int] | None = None
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        temporary_identity = _plain_file_identity(temporary, "controlled cache JSON candidate")
        claim_path_no_replace(temporary, path, expected_source_identity=temporary_identity)
        identity = regular_file_cleanup_identity(path)
        if identity["bytes"] != len(raw) or identity["sha256"] != hashlib.sha256(raw).hexdigest():
            raise CacheError("controlled cache JSON publication changed")
        return identity
    finally:
        if _lexists(temporary) and temporary_identity is not None:
            delete_regular_file_if_exact(
                temporary,
                expected_bytes=len(raw),
                expected_sha256=hashlib.sha256(raw).hexdigest(),
                expected_identity=temporary_identity,
            )


def _without_retired_objects(
    manifest: dict[str, Any],
    retired_digests: set[str] | None = None,
) -> dict[str, Any]:
    updated = {
        key: value
        for key, value in manifest.items()
        if key not in {
            "manifest_digest",
            "logical_index",
            "retired_index",
            "cache_root",
            "verified_bytes",
            "prune_intent_identity",
        }
    }
    if retired_digests is None:
        updated["retired_objects"] = []
    else:
        updated["retired_objects"] = [
            row
            for row in manifest.get("retired_objects") or []
            if str(row.get("object_sha256") or "") not in retired_digests
        ]
    updated["manifest_digest"] = _canonical_digest(updated)
    return updated


def _prune_intent_payload(manifest: dict[str, Any]) -> dict[str, Any]:
    retired = manifest.get("retired_objects")
    if not isinstance(retired, list) or not retired:
        raise CacheError("controlled cache has no retired objects for a prune intent")
    eligible = [
        row
        for row in retired
        if isinstance(row, dict)
        and isinstance(row.get("object_cleanup_identity"), dict)
        and isinstance(row.get("sidecar_cleanup_identity"), dict)
    ]
    if not eligible:
        raise CacheError("controlled cache has no prepare-time proven retired objects")
    retired_digests = {str(row["object_sha256"]) for row in eligible}
    pruned = _without_retired_objects(manifest, retired_digests)
    intent = {
        "schema_version": "wuyong-provider-cache-prune-intent/v1",
        "cache_id": manifest.get("cache_id"),
        "lock_digest": manifest.get("lock_digest"),
        "from_manifest_digest": manifest.get("manifest_digest"),
        "to_manifest_digest": pruned["manifest_digest"],
        "retired_objects": eligible,
        "created_at": _utc_now(),
    }
    intent["intent_digest"] = _canonical_digest(intent)
    return intent


def _cache_owner(cache_root: Path, *, create: bool = True) -> dict[str, Any]:
    owner_path = cache_root / CACHE_OWNER_NAME
    state_marker_exists = _lexists(cache_root / CACHE_STATE_MARKER)
    if state_marker_exists:
        state_marker = _load_cache_state_marker(cache_root)
        owner_candidates = _cache_state_candidates(cache_root, CACHE_OWNER_NAME, state_marker)
        if owner_candidates:
            owner = dict(owner_candidates[0][2])
            owner.pop("cache_state_generation", None)
        elif create:
            state_marker_identity = _plain_file_identity(
                cache_root / CACHE_STATE_MARKER,
                "controlled cache state marker",
            )
            owner = {
                "schema_version": "wuyong-provider-cache-owner/v1",
                "cache_id": str(state_marker["cache_id"]),
                "cache_root": str(cache_root),
                "retirement_proofs": [],
                "prune_intents": [],
                "manifest_generations": [],
                "manifest_publish_intent": None,
                "cache_state_marker_identity": list(state_marker_identity),
                "created_at": str(state_marker.get("created_at") or _utc_now()),
            }
            _write_cache_state_json(owner_path, owner)
        else:
            raise CacheError("controlled cache owner has no complete fixed-identity generation")
    elif owner_path.is_file() and not _is_indirect(owner_path):
        try:
            owner = json.loads(owner_path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise CacheError(f"controlled cache owner is malformed: {exc}") from exc
    else:
        owner = None
    if owner is not None:
        if (
            not isinstance(owner, dict)
            or owner.get("schema_version") != "wuyong-provider-cache-owner/v1"
            or not re.fullmatch(r"[0-9a-f]{32}", str(owner.get("cache_id") or ""))
            or Path(os.path.abspath(str(owner.get("cache_root") or ""))) != cache_root
        ):
            raise CacheError("controlled cache owner identity cannot be proven")
        proofs = owner.get("retirement_proofs")
        if proofs is not None and not isinstance(proofs, list):
            raise CacheError("controlled cache retirement proof list is malformed")
        prune_intents = owner.get("prune_intents")
        if prune_intents is not None and not isinstance(prune_intents, list):
            raise CacheError("controlled cache prune intent list is malformed")
        manifest_generations = owner.get("manifest_generations")
        if manifest_generations is not None and (
            not isinstance(manifest_generations, list)
            or len(manifest_generations) > 2
            or any(
                not isinstance(row, dict)
                or not re.fullmatch(r"sha256:[0-9a-f]{64}", str(row.get("manifest_digest") or ""))
                or not re.fullmatch(r"sha256:[0-9a-f]{64}", str(row.get("lock_digest") or ""))
                or not re.fullmatch(r"sha256:[0-9a-f]{64}", str(row.get("object_rows_digest") or ""))
                or not isinstance(row.get("file_identity"), dict)
                for row in manifest_generations
            )
        ):
            raise CacheError("controlled cache manifest generation list is malformed")
        manifest_publish_intent = owner.get("manifest_publish_intent")
        if manifest_publish_intent is not None and not isinstance(manifest_publish_intent, dict):
            raise CacheError("controlled cache manifest publication intent is malformed")
        if proofs is None:
            owner["retirement_proofs"] = []
        if prune_intents is None:
            owner["prune_intents"] = []
        if manifest_generations is None:
            owner["manifest_generations"] = []
        if "manifest_publish_intent" not in owner:
            owner["manifest_publish_intent"] = None
        if state_marker_exists:
            marker = _load_cache_state_marker(cache_root)
            observed_state_marker_identity = list(
                _plain_file_identity(cache_root / CACHE_STATE_MARKER, "controlled cache state marker")
            )
            if (
                owner.get("cache_id") != marker.get("cache_id")
                or owner.get("cache_state_marker_identity") != observed_state_marker_identity
            ):
                raise CacheError("controlled cache owner and state marker disagree")
            if create and any(value is None for value in (proofs, prune_intents, manifest_generations)):
                _atomic_json(owner_path, owner)
        elif create:
            owner = _initialize_cache_state(cache_root, owner)
        return owner
    if owner_path.exists() or _is_indirect(owner_path):
        raise CacheError("controlled cache owner has the wrong type or is indirect")
    if not create:
        raise CacheError("controlled cache owner is missing")
    owner = {
        "schema_version": "wuyong-provider-cache-owner/v1",
        "cache_id": uuid.uuid4().hex,
        "cache_root": str(cache_root),
        "retirement_proofs": [],
        "prune_intents": [],
        "manifest_generations": [],
        "manifest_publish_intent": None,
        "created_at": _utc_now(),
    }
    # The canonical owner is the bootstrap authority for a brand-new cache.
    # Publish it before allocating the fixed secondary slots, so an exit at
    # any later point can retry initialization from this complete generation
    # instead of being stranded with unidentifiable placeholder files.
    _atomic_json_new(owner_path, owner)
    _test_pause_point("cache-state-bootstrap-owner-published")
    return _initialize_cache_state(cache_root, owner)


def _record_manifest_generation(
    cache_root: Path,
    owner: dict[str, Any],
    manifest: dict[str, Any],
    manifest_identity: dict[str, Any],
) -> dict[str, Any]:
    """Anchor a verified manifest generation before it can grant retirement."""

    intent = owner.get("manifest_publish_intent")
    payload_digest = _canonical_digest(manifest)
    if (
        not isinstance(intent, dict)
        or intent.get("manifest_digest") != manifest.get("manifest_digest")
        or intent.get("lock_digest") != manifest.get("lock_digest")
        or intent.get("object_rows_digest") != _canonical_digest(manifest.get("objects") or [])
        or intent.get("payload_digest") != payload_digest
        or intent.get("slot_identity")
        != [int(manifest_identity.get("device", -1)), int(manifest_identity.get("inode", -1))]
    ):
        raise CacheError("controlled cache manifest publication did not match its durable intent")
    row = {
        "manifest_digest": str(manifest.get("manifest_digest") or ""),
        "lock_digest": str(manifest.get("lock_digest") or ""),
        "object_rows_digest": _canonical_digest(manifest.get("objects") or []),
        "file_identity": manifest_identity,
    }
    rows = [
        item
        for item in owner.get("manifest_generations") or []
        if isinstance(item, dict) and item.get("manifest_digest") != row["manifest_digest"]
    ]
    rows.append(row)
    updated = dict(owner)
    updated["manifest_generations"] = rows[-2:]
    updated["manifest_publish_intent"] = None
    _atomic_json(cache_root / CACHE_OWNER_NAME, updated)
    return updated


def _next_manifest_slot(cache_root: Path) -> tuple[str, tuple[int, int], int]:
    marker = _load_cache_state_marker(cache_root)
    names = _cache_state_slot_names(MANIFEST_NAME)
    candidates = _cache_state_candidates(cache_root, MANIFEST_NAME, marker)
    if candidates:
        current_generation, current_path, _payload = candidates[0]
        next_name = names[1] if current_path.name == names[0] else names[0]
        generation = current_generation + 1
    else:
        next_name = names[0]
        generation = 0
    row = marker["slot_identities"][next_name]
    return next_name, (int(row[0]), int(row[1])), generation


def _valid_manifest_prepared_at(value: Any) -> bool:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", value):
        return False
    try:
        time.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return False
    return True


def _prepare_manifest_generation(
    cache_root: Path,
    owner: dict[str, Any],
    manifest: dict[str, Any],
    *,
    prepared_at: str,
) -> dict[str, Any]:
    if not _valid_manifest_prepared_at(prepared_at):
        raise CacheError("controlled cache manifest preparation time is malformed")
    slot_name, slot_identity, generation = _next_manifest_slot(cache_root)
    intent = {
        "schema_version": "wuyong-provider-cache-manifest-publish-intent/v1",
        "prepared_at": prepared_at,
        "slot_name": slot_name,
        "slot_identity": [int(slot_identity[0]), int(slot_identity[1])],
        "cache_state_generation": generation,
        "manifest_digest": str(manifest.get("manifest_digest") or ""),
        "lock_digest": str(manifest.get("lock_digest") or ""),
        "object_rows_digest": _canonical_digest(manifest.get("objects") or []),
        "payload_digest": _canonical_digest(manifest),
    }
    existing = owner.get("manifest_publish_intent")
    if existing is not None:
        if existing != intent:
            raise CacheError("controlled cache has an unfinished manifest publication for another generation")
        return owner
    updated = dict(owner)
    updated["manifest_publish_intent"] = intent
    _atomic_json(cache_root / CACHE_OWNER_NAME, updated)
    return updated


def _reconcile_manifest_publish_intent(cache_root: Path, owner: dict[str, Any]) -> dict[str, Any]:
    intent = owner.get("manifest_publish_intent")
    if intent is None:
        return owner
    if isinstance(intent, dict) and "prepared_at" in intent and not _valid_manifest_prepared_at(intent["prepared_at"]):
        raise CacheError("controlled cache manifest preparation time is malformed")

    def unreconciled() -> dict[str, Any]:
        if "prepared_at" not in intent:
            raise CacheError("controlled cache unpublished legacy manifest intent has no stable preparation time; preserved")
        return owner

    marker = _load_cache_state_marker(cache_root)
    if (
        not isinstance(intent, dict)
        or intent.get("schema_version") != "wuyong-provider-cache-manifest-publish-intent/v1"
        or intent.get("slot_name") not in _cache_state_slot_names(MANIFEST_NAME)
        or not isinstance(intent.get("slot_identity"), list)
        or len(intent["slot_identity"]) != 2
        or marker["slot_identities"].get(intent["slot_name"]) != intent["slot_identity"]
        or not isinstance(intent.get("cache_state_generation"), int)
        or not re.fullmatch(r"sha256:[0-9a-f]{64}", str(intent.get("manifest_digest") or ""))
        or not re.fullmatch(r"sha256:[0-9a-f]{64}", str(intent.get("lock_digest") or ""))
        or not re.fullmatch(r"sha256:[0-9a-f]{64}", str(intent.get("object_rows_digest") or ""))
        or not re.fullmatch(r"sha256:[0-9a-f]{64}", str(intent.get("payload_digest") or ""))
    ):
        raise CacheError("controlled cache manifest publication intent is malformed")
    slot = cache_root / str(intent["slot_name"])
    expected_identity = (int(intent["slot_identity"][0]), int(intent["slot_identity"][1]))
    try:
        raw = read_regular_file_exact(slot, expected_identity=expected_identity)
        payload = json.loads(raw.decode("utf-8"))
    except Exception:
        # An interrupted rewrite of the pre-registered fixed slot is safe to
        # retry.  The previous complete slot remains authoritative.
        return unreconciled()
    if not isinstance(payload, dict):
        return unreconciled()
    observed_generation = payload.get("cache_state_generation")
    if observed_generation != intent["cache_state_generation"]:
        return unreconciled()
    normalized = dict(payload)
    normalized.pop("cache_state_generation", None)
    if (
        normalized.get("manifest_digest") != intent["manifest_digest"]
        or normalized.get("lock_digest") != intent["lock_digest"]
        or _canonical_digest(normalized.get("objects") or []) != intent["object_rows_digest"]
        or _canonical_digest(normalized) != intent["payload_digest"]
    ):
        raise CacheError("controlled cache manifest slot differs from its durable publication intent")
    return _record_manifest_generation(
        cache_root,
        owner,
        normalized,
        regular_file_cleanup_identity(slot),
    )


def _record_retirement_proofs(
    cache_root: Path,
    owner: dict[str, Any],
    retired_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    proofs = {
        (
            str(row.get("object_sha256") or ""),
            str(row.get("logical_path") or ""),
            str(row.get("retired_from_manifest_digest") or ""),
        )
        for row in owner.get("retirement_proofs", [])
        if isinstance(row, dict)
    }
    for row in retired_rows:
        proofs.add(
            (
                str(row["object_sha256"]),
                str(row["logical_path"]),
                str(row["retired_from_manifest_digest"]),
            )
        )
    updated = dict(owner)
    updated["retirement_proofs"] = [
        {
            "object_sha256": digest,
            "logical_path": logical,
            "retired_from_manifest_digest": manifest_digest,
        }
        for digest, logical, manifest_digest in sorted(proofs)
    ]
    _atomic_json(cache_root / CACHE_OWNER_NAME, updated)
    return updated


def _record_prune_intent(
    cache_root: Path,
    owner: dict[str, Any],
    intent: dict[str, Any],
    identity: dict[str, Any] | None,
    *,
    allow_prepared_update: bool = False,
) -> dict[str, Any]:
    existing = owner.get("prune_intents") or []
    if existing and not allow_prepared_update:
        raise CacheError("controlled cache already has an unfinished prune intent")
    if existing and (
        len(existing) != 1
        or existing[0].get("state") != "prepared"
        or existing[0].get("intent_payload") != intent
        or identity is None
    ):
        raise CacheError("controlled cache prepared prune intent cannot advance")
    updated = dict(owner)
    updated["prune_intents"] = [
        {
            "path": PRUNE_INTENT_NAME,
            "state": "ready" if identity is not None else "prepared",
            "intent_digest": intent["intent_digest"],
            "from_manifest_digest": intent["from_manifest_digest"],
            "to_manifest_digest": intent["to_manifest_digest"],
            "file_identity": identity,
            "intent_payload": intent,
            "retirement_proofs": [
                {
                    "object_sha256": str(row["object_sha256"]),
                    "logical_path": str(row["logical_path"]),
                    "retired_from_manifest_digest": str(row["retired_from_manifest_digest"]),
                }
                for row in intent.get("retired_objects") or []
            ],
        }
    ]
    _atomic_json(cache_root / CACHE_OWNER_NAME, updated)
    return updated


def _reconcile_prepared_prune_intent(
    cache_root: Path,
    owner: dict[str, Any],
    manifest: dict[str, Any],
) -> dict[str, Any]:
    rows = owner.get("prune_intents") or []
    if len(rows) != 1 or not isinstance(rows[0], dict) or rows[0].get("state") != "prepared":
        return owner
    row = rows[0]
    intent = row.get("intent_payload")
    if (
        not isinstance(intent, dict)
        or row.get("intent_digest") != intent.get("intent_digest")
        or intent.get("intent_digest")
        != _canonical_digest({key: value for key, value in intent.items() if key != "intent_digest"})
        or manifest.get("manifest_digest") != intent.get("from_manifest_digest")
    ):
        raise CacheError("controlled cache prepared prune intent identity cannot be reconciled")
    intent_path = cache_root / PRUNE_INTENT_NAME
    if not _lexists(intent_path):
        updated = dict(owner)
        updated["prune_intents"] = []
        _atomic_json(cache_root / CACHE_OWNER_NAME, updated)
        return updated
    raw = (json.dumps(intent, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    identity = regular_file_cleanup_identity(_plain_file(intent_path, cache_root))
    if identity.get("bytes") != len(raw) or identity.get("sha256") != hashlib.sha256(raw).hexdigest():
        raise CacheError("controlled cache prepared prune intent file changed")
    return _record_prune_intent(
        cache_root,
        owner,
        intent,
        identity,
        allow_prepared_update=True,
    )


def _owner_after_prune(owner: dict[str, Any], intent_owner: dict[str, Any]) -> dict[str, Any]:
    consumed_rows = intent_owner.get("retirement_proofs")
    if not isinstance(consumed_rows, list) or any(not isinstance(row, dict) for row in consumed_rows):
        raise CacheError("controlled cache prune intent has no bounded retirement proof set")
    consumed = {
        (
            str(row.get("object_sha256") or ""),
            str(row.get("logical_path") or ""),
            str(row.get("retired_from_manifest_digest") or ""),
        )
        for row in consumed_rows
    }
    updated = dict(owner)
    updated["prune_intents"] = []
    updated["retirement_proofs"] = [
        row
        for row in owner.get("retirement_proofs") or []
        if isinstance(row, dict)
        and (
            str(row.get("object_sha256") or ""),
            str(row.get("logical_path") or ""),
            str(row.get("retired_from_manifest_digest") or ""),
        ) not in consumed
    ]
    return updated


def _ensure_object_owner(
    cache_root: Path,
    *,
    cache_id: str,
    digest: str,
    size: int,
    logical_paths: list[str],
) -> dict[str, Any]:
    canonical_paths = sorted(set(logical_paths))
    if not canonical_paths or canonical_paths != logical_paths:
        raise CacheError(f"cache object owner paths are not canonical: {digest}")
    for logical_path in canonical_paths:
        _relative(logical_path)
    sidecar = _object_owner_path(cache_root, digest)
    if sidecar.is_file() and not _is_indirect(sidecar):
        try:
            payload = json.loads(sidecar.read_text(encoding="utf-8"))
        except Exception as exc:
            raise CacheError(f"cache object owner is malformed: {digest}: {exc}") from exc
        if (
            not isinstance(payload, dict)
            or payload.get("schema_version") != "wuyong-provider-cache-object-owner/v1"
            or payload.get("cache_id") != cache_id
            or payload.get("object_sha256") != digest
            or payload.get("bytes") != size
            or not isinstance(payload.get("source_logical_paths"), list)
            or any(not isinstance(item, str) for item in payload["source_logical_paths"])
            or payload["source_logical_paths"] != sorted(set(payload["source_logical_paths"]))
        ):
            raise CacheError(f"cache object owner identity cannot be proven: {digest}")
        # Object-owner sidecars are immutable deletion authority.  A later
        # generation may reuse these bytes under another logical name, but it
        # cannot expand the sidecar after publication.  Such an alias remains
        # usable while active and is conservatively ineligible for retirement.
        return payload
    if sidecar.exists() or _is_indirect(sidecar):
        raise CacheError(f"cache object owner has the wrong type or is indirect: {digest}")
    payload = {
        "schema_version": "wuyong-provider-cache-object-owner/v1",
        "cache_id": cache_id,
        "object_sha256": digest,
        "bytes": size,
        "source_logical_paths": canonical_paths,
        "created_at": _utc_now(),
    }
    _atomic_json_new(sidecar, payload)
    return payload


def _source_files(source_root: Path, lock: dict[str, Any]) -> list[tuple[Path, str, list[str], str]]:
    source_root = _plain_root(source_root, "cache import root")
    rows = _locked_rows(lock)
    selected: list[tuple[Path, str, list[str], str]] = []
    locked_names: set[str] = set()
    for provider_id, row in rows.items():
        row = selected_artifact(row)
        filename = str(row.get("artifact_filename") or "")
        if not filename or Path(filename).name != filename:
            raise CacheError(f"{provider_id}: locked artifact filename is not portable")
        source = _plain_file(source_root / filename, source_root)
        _validate_locked_artifact(source, row)
        selected.append((source, f"artifacts/{filename}", [provider_id], "provider-artifact"))
        locked_names.add(filename.casefold())

    # The requirements contract comes only from checked-in uv exports bound by
    # the active Lock.  A flat cache may supply artifacts, but it cannot define
    # which dependency closure counts as complete.
    python_ids = [provider_id for provider_id in rows if provider_id in {"graphify", "code-review-graph"}]
    for provider_id, contract in _python_dependency_contracts(lock).items():
        requirements = Path(contract["source"])
        flat_requirements = source_root / f"requirements.{provider_id}.txt"
        if not flat_requirements.exists() or _is_indirect(flat_requirements):
            raise CacheError(f"cache import is missing frozen requirements for {provider_id}")
        if _normalized_flat_requirements(flat_requirements, source_root) != requirements.read_bytes().replace(
            b"\r\n", b"\n"
        ):
            raise CacheError(
                f"flat requirements do not match the checked-in dependency contract: {provider_id}"
            )
        selected.append(
            (requirements, f"python-requirements/requirements.{provider_id}.txt", [provider_id], "python-requirements")
        )
    for source in sorted(source_root.iterdir(), key=lambda item: item.name.casefold()):
        if source.name.casefold() in locked_names or source.name.startswith("uv-install-cache"):
            continue
        if not source.is_file() or _is_indirect(source):
            continue
        if not source.name.casefold().endswith((".whl", ".tar.gz", ".zip")):
            continue
        source = _plain_file(source, source_root)
        selected.append((source, f"python-artifacts/{source.name}", python_ids, "python-dependency"))

    npm_root = source_root / "npm-cache"
    if "codegraph" in rows:
        if not npm_root.is_dir() or _is_indirect(npm_root):
            raise CacheError("cache import is missing the CodeGraph npm cache")
        for source in sorted(npm_root.rglob("*"), key=lambda item: item.as_posix()):
            if source.is_dir() and not _is_indirect(source):
                continue
            source = _plain_file(source, npm_root)
            relative = source.relative_to(npm_root).as_posix()
            selected.append((source, f"npm-cache/{relative}", ["codegraph"], "npm-cache"))
    return selected


def _load_verified_previous(
    cache_root: Path,
    lock: dict[str, Any],
    manifest_path: Path,
) -> tuple[dict[str, Any], set[str], list[dict[str, Any]]]:
    """Validate an existing manifest before inheriting any deletion authority."""

    try:
        if _lexists(cache_root / CACHE_STATE_MARKER):
            marker = _load_cache_state_marker(cache_root)
            candidates = _cache_state_candidates(cache_root, MANIFEST_NAME, marker)
            if not candidates:
                raise CacheError("existing controlled cache has no complete manifest generation")
            manifest_file = candidates[0][1]
            previous = dict(candidates[0][2])
            previous.pop("cache_state_generation", None)
        else:
            manifest_file = _plain_file(manifest_path, cache_root)
            previous = json.loads(manifest_file.read_text(encoding="utf-8"))
    except Exception as exc:
        raise CacheError(f"existing controlled cache manifest is invalid: {exc}") from exc
    if not isinstance(previous, dict) or previous.get("schema_version") != SCHEMA_VERSION:
        raise CacheError("existing controlled cache manifest schema is unsupported")
    owner_path = cache_root / CACHE_OWNER_NAME
    existing_owner = _cache_owner(cache_root, create=False) if owner_path.is_file() and not _is_indirect(owner_path) else None
    if previous.get("cache_id") is not None and (
        existing_owner is None or previous.get("cache_id") != existing_owner.get("cache_id")
    ):
        raise CacheError("existing controlled cache manifest owner does not match the cache root")
    expected_lock = str(previous.get("lock_digest") or "")
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", expected_lock):
        raise CacheError("existing controlled cache lock identity is malformed")
    expected_owners = [{"kind": "provider-lock", "lock_digest": expected_lock}]
    references = previous.get("references")
    if not isinstance(references, list) or any(
        not isinstance(row, dict)
        or set(row) != {"kind", "provider_id", "lock_digest"}
        or row.get("kind") != "provider"
        or row.get("lock_digest") != expected_lock
        or not re.fullmatch(r"[a-z][a-z0-9-]*", str(row.get("provider_id") or ""))
        for row in references
    ):
        raise CacheError("existing controlled cache Provider references are malformed")
    previous_provider_ids = [row["provider_id"] for row in references]
    if previous_provider_ids != sorted(set(previous_provider_ids)):
        raise CacheError("existing controlled cache Provider references are duplicated or unordered")
    expected_references = [
        {"kind": "provider", "provider_id": provider_id, "lock_digest": expected_lock}
        for provider_id in previous_provider_ids
    ]
    if (
        previous.get("owners") != expected_owners
        or previous.get("references") != expected_references
        or previous.get("manifest_digest")
        != _canonical_digest({key: value for key, value in previous.items() if key != "manifest_digest"})
    ):
        raise CacheError("existing controlled cache manifest identity cannot be proven")
    previous_profiles = previous.get("completeness_profiles")
    if previous_profiles not in (None, [_current_completeness_profile()]):
        raise CacheError("existing controlled cache completeness profile does not match this host")
    rows = previous.get("objects")
    if not isinstance(rows, list) or len(rows) > MAX_OBJECTS:
        raise CacheError("existing controlled cache object list is malformed")
    owned = previous.get("owned_objects")
    if (
        not isinstance(owned, list)
        or len(owned) > MAX_OBJECTS
        or len(set(owned)) != len(owned)
        or any(not isinstance(item, str) or not re.fullmatch(r"[0-9a-f]{64}", item) for item in owned)
    ):
        raise CacheError("existing controlled cache deletion authority is malformed")
    owned_set = set(owned)
    manifest_identity = regular_file_cleanup_identity(manifest_file)
    generation_proven = bool(existing_owner) and any(
        isinstance(item, dict)
        and item.get("manifest_digest") == previous.get("manifest_digest")
        and item.get("lock_digest") == expected_lock
        and item.get("object_rows_digest") == _canonical_digest(rows)
        and item.get("file_identity") == manifest_identity
        for item in existing_owner.get("manifest_generations", [])
    )
    if previous_provider_ids != sorted(_locked_rows(lock)) and not generation_proven:
        raise CacheError("existing controlled cache Provider inventory migration has no proven prior generation")
    ownership_paths_complete: dict[str, bool] = {}
    provider_artifact_ids: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            raise CacheError("existing controlled cache object row is malformed")
        digest = str(row.get("object_sha256") or "")
        size = row.get("bytes")
        if not re.fullmatch(r"[0-9a-f]{64}", digest) or not isinstance(size, int) or size < 0:
            raise CacheError("existing controlled cache object identity is malformed")
        provider_ids = row.get("provider_ids")
        if (
            not isinstance(provider_ids, list)
            or any(not isinstance(value, str) for value in provider_ids)
            or provider_ids != sorted(set(provider_ids))
            or not set(provider_ids).issubset(previous_provider_ids)
        ):
            raise CacheError("existing controlled cache object Provider references are inconsistent")
        if row.get("role") == "provider-artifact":
            provider_artifact_ids.update(provider_ids)
        object_path = _plain_file(_object_path(cache_root, digest), cache_root)
        if object_path.stat().st_size != size or _sha256(object_path) != digest:
            raise CacheError("existing controlled cache object content cannot be proven")
        if digest not in owned_set:
            raise CacheError("existing controlled cache row is absent from its deletion authority")
        if existing_owner is None:
            raise CacheError("existing controlled cache row has no durable cache owner")
        sidecar = _plain_file(_object_owner_path(cache_root, digest), cache_root)
        try:
            sidecar_payload = json.loads(sidecar.read_text(encoding="utf-8"))
        except Exception as exc:
            raise CacheError(f"existing controlled cache object owner is malformed: {digest}: {exc}") from exc
        if (
            not isinstance(sidecar_payload, dict)
            or sidecar_payload.get("schema_version") != "wuyong-provider-cache-object-owner/v1"
            or sidecar_payload.get("cache_id") != existing_owner.get("cache_id")
            or sidecar_payload.get("object_sha256") != digest
            or sidecar_payload.get("bytes") != size
            or not isinstance(sidecar_payload.get("source_logical_paths"), list)
            or any(not isinstance(item, str) for item in sidecar_payload["source_logical_paths"])
            or sidecar_payload["source_logical_paths"]
            != sorted(set(sidecar_payload["source_logical_paths"]))
        ):
            raise CacheError("existing controlled cache object owner cannot be proven")
        logical_authorized = str(row.get("logical_path") or "") in sidecar_payload["source_logical_paths"]
        ownership_paths_complete[digest] = ownership_paths_complete.get(digest, True) and logical_authorized
    if provider_artifact_ids != set(previous_provider_ids):
        raise CacheError("existing controlled cache Provider inventory does not match its artifact objects")
    proven: set[str] = (
        {digest for digest, complete in ownership_paths_complete.items() if complete}
        if generation_proven
        else set()
    )
    retired_rows = previous.get("retired_objects") or []
    if not isinstance(retired_rows, list):
        raise CacheError("existing controlled cache retired object list is malformed")
    proven_retired: list[dict[str, Any]] = []
    for row in retired_rows:
        if not isinstance(row, dict):
            raise CacheError("existing retired cache object row is malformed")
        digest = str(row.get("object_sha256") or "")
        size = row.get("bytes")
        if (
            not re.fullmatch(r"[0-9a-f]{64}", digest)
            or not isinstance(size, int)
            or size < 0
            or not re.fullmatch(r"sha256:[0-9a-f]{64}", str(row.get("lock_digest") or ""))
            or row.get("cache_id") != (existing_owner or {}).get("cache_id")
            or not re.fullmatch(r"sha256:[0-9a-f]{64}", str(row.get("retired_from_manifest_digest") or ""))
            or not isinstance(row.get("logical_path"), str)
        ):
            raise CacheError("existing retired cache object identity is malformed")
        _relative(str(row["logical_path"]))
        object_path = _plain_file(_object_path(cache_root, digest), cache_root)
        if object_path.stat().st_size != size or _sha256(object_path) != digest:
            raise CacheError("existing retired cache object content cannot be proven")
        if existing_owner is None:
            raise CacheError("existing retired cache objects have no durable cache owner")
        sidecar = _plain_file(_object_owner_path(cache_root, digest), cache_root)
        sidecar_payload = json.loads(sidecar.read_text(encoding="utf-8"))
        proof = (
            digest,
            str(row["logical_path"]),
            str(row["retired_from_manifest_digest"]),
        )
        owner_proofs = {
            (
                str(item.get("object_sha256") or ""),
                str(item.get("logical_path") or ""),
                str(item.get("retired_from_manifest_digest") or ""),
            )
            for item in existing_owner.get("retirement_proofs", [])
            if isinstance(item, dict)
        }
        if (
            sidecar_payload.get("cache_id") != existing_owner.get("cache_id")
            or sidecar_payload.get("object_sha256") != digest
            or sidecar_payload.get("bytes") != size
            or row.get("source_logical_paths") != sidecar_payload.get("source_logical_paths")
            or proof not in owner_proofs
        ):
            raise CacheError("existing retired cache object owner cannot be proven")
        object_cleanup = row.get("object_cleanup_identity")
        sidecar_cleanup = row.get("sidecar_cleanup_identity")
        if (object_cleanup is None) != (sidecar_cleanup is None):
            raise CacheError("existing retired cache object cleanup identity is incomplete")
        if object_cleanup is not None and (
            not isinstance(object_cleanup, dict)
            or not isinstance(sidecar_cleanup, dict)
            or regular_file_cleanup_identity(object_path) != object_cleanup
            or regular_file_cleanup_identity(sidecar) != sidecar_cleanup
        ):
            raise CacheError("existing retired cache object cleanup identity cannot be proven")
        if generation_proven:
            proven_retired.append(dict(row))
    return previous, proven if previous_profiles is not None else set(), proven_retired


def _normalized_distribution(value: str) -> str:
    return re.sub(r"[-_.]+", "_", value).casefold()


def _compatible_python_artifact(filename: str) -> tuple[bool, bool]:
    """Return (compatible, is_sdist) for this exact interpreter/platform."""

    lower = filename.casefold()
    if lower.endswith((".tar.gz", ".zip")):
        return True, True
    if not lower.endswith(".whl"):
        return False, False
    try:
        try:
            from packaging.tags import sys_tags
            from packaging.utils import parse_wheel_filename
        except ImportError:
            from pip._vendor.packaging.tags import sys_tags  # type: ignore[no-redef]
            from pip._vendor.packaging.utils import parse_wheel_filename  # type: ignore[no-redef]
        _name, _version, _build, tags = parse_wheel_filename(filename)
        return bool(tags.intersection(set(sys_tags()))), False
    except Exception as exc:
        raise CacheError(f"cannot validate Python artifact compatibility: {filename}: {exc}") from exc


def _requirement_is_current(marker: str) -> bool:
    marker = marker.strip()
    if not marker:
        return True
    for condition in re.split(r"\s+and\s+", marker):
        match = re.fullmatch(r"([a-z_]+)\s*(<=|>=|!=|<|>|==)\s*['\"]([^'\"]+)['\"]", condition.strip())
        if match is None:
            raise CacheError(f"frozen requirement uses an unsupported environment marker: {marker}")
        variable, operator, expected_text = match.groups()
        if variable == "python_full_version":
            current: Any = tuple(sys.version_info[:3])
            expected: Any = tuple(int(item) for item in expected_text.split("."))
            expected += (0,) * (3 - len(expected))
        else:
            values = {
                "sys_platform": sys.platform,
                "implementation_name": sys.implementation.name,
                "platform_python_implementation": platform.python_implementation(),
            }
            if variable not in values:
                raise CacheError(f"frozen requirement uses an unsupported environment marker: {marker}")
            current = values[variable]
            expected = expected_text
        satisfied = {
            "<": current < expected,
            "<=": current <= expected,
            ">": current > expected,
            ">=": current >= expected,
            "==": current == expected,
            "!=": current != expected,
        }[operator]
        if not satisfied:
            return False
    return True


def _verify_frozen_dependency_set(cache_root: Path, logical: dict[str, dict[str, Any]], lock: dict[str, Any]) -> None:
    python_artifacts = {
        Path(path).name.casefold(): str(row.get("object_sha256") or "")
        for path, row in logical.items()
        if row.get("role") == "python-dependency"
    }
    dependency_contracts = _python_dependency_contracts(lock)
    for provider_id in ("graphify", "code-review-graph"):
        if provider_id not in _locked_rows(lock):
            continue
        key = f"python-requirements/requirements.{provider_id}.txt"
        row = logical.get(key)
        if row is None or row.get("role") != "python-requirements":
            raise CacheError(f"controlled cache is missing frozen requirements for {provider_id}")
        trusted_requirements_digest = str(
            dependency_contracts[provider_id]["canonical_requirements_sha256"]
        )
        if row.get("object_sha256") != trusted_requirements_digest:
            raise CacheError(
                f"controlled cache requirements are not bound to the checked-in dependency contract: {provider_id}"
            )
        requirements_path = _object_path(cache_root, str(row["object_sha256"]))
        requirement_count = 0
        requirement_lines = requirements_path.read_text(encoding="utf-8").splitlines()
        for line_index, raw_line in enumerate(requirement_lines):
            line = raw_line.strip().removesuffix("\\").strip()
            if not line or line.startswith(("#", "--")) or "==" not in line:
                continue
            match = re.fullmatch(r"([A-Za-z0-9_.-]+)==([^;\s]+)(?:\s*;\s*(.+))?", line)
            if match is None or not _requirement_is_current(match.group(3) or ""):
                continue
            requirement_count += 1
            name = _normalized_distribution(match.group(1))
            version = _normalized_distribution(match.group(2))
            prefix = f"{name}_{version}_"
            hashes: set[str] = set()
            for continuation in requirement_lines[line_index + 1:]:
                stripped = continuation.strip()
                if stripped.startswith("--hash=sha256:"):
                    digest = stripped.removeprefix("--hash=sha256:").removesuffix("\\").strip()
                    if re.fullmatch(r"[0-9a-f]{64}", digest):
                        hashes.add(digest)
                    continue
                if stripped.startswith("#") or not stripped:
                    continue
                break
            if not hashes:
                raise CacheError(f"frozen requirement has no SHA-256 hashes: {provider_id}:{match.group(1)}")
            candidates = {
                digest: _compatible_python_artifact(filename)
                for filename, digest in python_artifacts.items()
                if _normalized_distribution(filename).startswith(prefix)
            }
            accepted = [
                (digest, is_sdist)
                for digest, (compatible, is_sdist) in candidates.items()
                if compatible and digest in hashes
            ]
            if not accepted:
                raise CacheError(f"controlled cache is missing a frozen Python artifact: {provider_id}:{match.group(1)}=={match.group(2)}")
            if accepted and all(is_sdist for _digest, is_sdist in accepted):
                build_dependencies = ((_locked_rows(lock)[provider_id].get("dependency_lock") or {}).get("build_dependencies") or [])
                if not build_dependencies:
                    raise CacheError(f"{provider_id}: sdist has no frozen build dependency contract")
                for build in build_dependencies:
                    if not isinstance(build, dict):
                        raise CacheError(f"{provider_id}: frozen build dependency row is malformed")
                    filename = str(build.get("artifact_filename") or "").casefold()
                    expected_digest = str(build.get("sha256") or "")
                    if python_artifacts.get(filename) != expected_digest:
                        raise CacheError(f"{provider_id}: frozen sdist build dependency is missing or mismatched")
        if requirement_count == 0:
            raise CacheError(f"controlled cache frozen requirements are empty: {provider_id}")

    codegraph = _locked_rows(lock).get("codegraph")
    if codegraph is None:
        return
    dependency_lock = codegraph.get("dependency_lock")
    lock_path = REPOSITORY_ROOT / str((dependency_lock or {}).get("repository_path") or "")
    if not lock_path.is_file() or _is_indirect(lock_path):
        raise CacheError("CodeGraph frozen package lock is missing or indirect")
    expected_sha = str((dependency_lock or {}).get("sha256") or "")
    if _sha256(lock_path) != expected_sha:
        raise CacheError("CodeGraph frozen package lock identity mismatch")
    try:
        package_lock = json.loads(lock_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise CacheError(f"CodeGraph frozen package lock is malformed: {exc}") from exc
    npm_paths = set(logical)
    integrity_count = 0
    for package in (package_lock.get("packages") or {}).values():
        if not isinstance(package, dict) or not str(package.get("integrity") or "").startswith("sha512-"):
            continue
        try:
            digest = base64.b64decode(str(package["integrity"])[7:], validate=True).hex()
        except ValueError as exc:
            raise CacheError("CodeGraph package lock contains malformed registry integrity") from exc
        expected_path = f"npm-cache/_cacache/content-v2/sha512/{digest[:2]}/{digest[2:4]}/{digest[4:]}"
        if expected_path not in npm_paths:
            raise CacheError("controlled cache is missing a frozen CodeGraph npm object")
        integrity_count += 1
    if integrity_count == 0:
        raise CacheError("CodeGraph frozen package lock has no registry integrity entries")


@_cache_leased_create
def prepare_from_flat(cache_root: Path, source_root: Path, lock: dict[str, Any]) -> dict[str, Any]:
    """Import a previously downloaded flat cache after verifying every file."""

    cache_root = Path(os.path.abspath(cache_root))
    source_root = Path(os.path.abspath(source_root))
    if cache_root == source_root:
        raise CacheError("controlled cache root must differ from the flat import root")
    _assert_plain_existing_ancestry(cache_root, "controlled cache root")
    if _is_indirect(cache_root):
        raise CacheError(f"controlled cache root is indirect: {cache_root}")
    selected = _source_files(source_root, lock)
    if len(selected) > MAX_OBJECTS:
        raise CacheError("cache import exceeds the object-count limit")
    selected_rows: list[tuple[Path, str, list[str], str, str, int]] = []
    logical_paths_by_digest: dict[str, set[str]] = {}
    total = 0
    for source, logical, providers, role in selected:
        source_identity = regular_file_cleanup_identity(source)
        digest = str(source_identity["sha256"])
        size = int(source_identity["bytes"])
        total += size
        selected_rows.append((source, logical, providers, role, digest, size))
        logical_paths_by_digest.setdefault(digest, set()).add(logical)
    if total > MAX_TOTAL_BYTES:
        raise CacheError("cache import exceeds the byte limit")
    cache_root.mkdir(parents=True, exist_ok=True)
    cache_root = _plain_root(cache_root, "controlled cache root")
    manifest_path = cache_root / MANIFEST_NAME
    cache_owner = _cache_owner(cache_root)
    cache_owner = _reconcile_manifest_publish_intent(cache_root, cache_owner)
    previous: dict[str, Any] = {}
    previous_owned: set[str] = set()
    previous_retired: list[dict[str, Any]] = []
    if manifest_path.is_file() and not _is_indirect(manifest_path):
        has_complete_manifest = True
        if _lexists(cache_root / CACHE_STATE_MARKER):
            state_marker = _load_cache_state_marker(cache_root)
            has_complete_manifest = bool(_cache_state_candidates(cache_root, MANIFEST_NAME, state_marker))
        if has_complete_manifest:
            previous, previous_owned, previous_retired = _load_verified_previous(cache_root, lock, manifest_path)
    cache_owner = _reconcile_prepared_prune_intent(cache_root, cache_owner, previous)
    existing_prune_intents = cache_owner.get("prune_intents") or []
    if len(existing_prune_intents) > 1 or any(not isinstance(row, dict) for row in existing_prune_intents):
        raise CacheError("controlled cache has an ambiguous unfinished prune intent")
    cache_id = str(cache_owner["cache_id"])
    previous_rows = {
        str(row.get("logical_path")): row
        for row in previous.get("objects", [])
        if isinstance(row, dict)
    }
    rows: list[dict[str, Any]] = []
    hits = misses = reused_bytes = added_bytes = 0
    for source, logical, providers, role, digest, size in selected_rows:
        destination = _object_path(cache_root, digest)
        if destination.is_file() and not _is_indirect(destination) and destination.stat().st_size == size and _sha256(destination) == digest:
            hits += 1
            reused_bytes += size
        else:
            if destination.exists() or _is_indirect(destination):
                raise CacheError(f"cache object collision or indirection: {destination}")
            destination.parent.mkdir(parents=True, exist_ok=True)
            descriptor, temporary_name = tempfile.mkstemp(
                prefix=f".{destination.name}.",
                suffix=".tmp",
                dir=destination.parent,
            )
            temporary = Path(temporary_name)
            temporary_identity: tuple[int, int] | None = None
            try:
                copied_digest = hashlib.sha256()
                copied_bytes = 0
                with os.fdopen(descriptor, "wb") as output, _open_plain_source(source) as input_handle:
                    for block in iter(lambda: input_handle.read(1024 * 1024), b""):
                        copied_bytes += len(block)
                        copied_digest.update(block)
                        output.write(block)
                    output.flush()
                    os.fsync(output.fileno())
                temporary_identity = _plain_file_identity(temporary, "cache import temporary")
                if copied_bytes != size or copied_digest.hexdigest() != digest:
                    raise CacheError(f"cache object changed during import: {source}")
                try:
                    claim_path_no_replace(
                        temporary,
                        destination,
                        expected_source_identity=temporary_identity,
                    )
                    misses += 1
                    added_bytes += size
                except (FileExistsError, OSError):
                    if (
                        not destination.is_file()
                        or _is_indirect(destination)
                        or destination.stat().st_size != size
                        or _sha256(destination) != digest
                    ):
                        raise CacheError(f"cache object was claimed concurrently with different content: {destination}")
                    hits += 1
                    reused_bytes += size
            finally:
                if _lexists(temporary) and temporary_identity is not None:
                    delete_regular_file_if_exact(
                        temporary,
                        expected_bytes=size,
                        expected_sha256=digest,
                        expected_identity=temporary_identity,
                    )
        _ensure_object_owner(
            cache_root,
            cache_id=cache_id,
            digest=digest,
            size=size,
            logical_paths=sorted(logical_paths_by_digest[digest]),
        )
        row = {
            "logical_path": logical,
            "object_sha256": digest,
            "bytes": size,
            "provider_ids": sorted(set(providers)),
            "role": role,
            "source": str(source),
            "verified_at": "",
        }
        # Preserve the stable source description for byte-identical repeated
        # imports from the same flat cache.
        if logical in previous_rows and previous_rows[logical].get("object_sha256") == digest:
            row["source"] = str(previous_rows[logical].get("source") or source)
            row["verified_at"] = str(previous_rows[logical].get("verified_at") or row["verified_at"])
        rows.append(row)
    rows.sort(key=lambda row: str(row["logical_path"]))
    # Establish the whole batch's content, ownership and frozen completeness
    # before sampling its verification-completion time. Old published rows
    # keep their original verified_at; an exact pending retry reuses only the
    # time already bound to its original, fully verified candidate.
    _verify_frozen_dependency_set(
        cache_root,
        {str(row["logical_path"]): row for row in rows},
        lock,
    )
    pending_manifest = cache_owner.get("manifest_publish_intent")
    prepared_at = pending_manifest["prepared_at"] if isinstance(pending_manifest, dict) else _utc_now()
    for row in rows:
        if not row["verified_at"]:
            row["verified_at"] = prepared_at
    active_digests = {str(row["object_sha256"]) for row in rows}
    retired_by_digest = {
        str(row["object_sha256"]): row
        for row in previous_retired
        if str(row.get("object_sha256") or "") not in active_digests
    }
    for old_row in previous_rows.values():
        digest = str(old_row.get("object_sha256") or "")
        if digest and digest not in active_digests and digest in previous_owned:
            sidecar_path = _plain_file(_object_owner_path(cache_root, digest), cache_root)
            sidecar = json.loads(sidecar_path.read_text(encoding="utf-8"))
            if (
                not isinstance(sidecar, dict)
                or sidecar.get("cache_id") != cache_id
                or sidecar.get("object_sha256") != digest
                or sidecar.get("bytes") != int(old_row["bytes"])
                or str(old_row["logical_path"]) not in (sidecar.get("source_logical_paths") or [])
            ):
                raise CacheError("retired cache object had no pre-existing deletion authority")
            object_identity = regular_file_cleanup_identity(_object_path(cache_root, digest))
            sidecar_identity = regular_file_cleanup_identity(sidecar_path)
            retired_by_digest[digest] = {
                "object_sha256": digest,
                "bytes": int(old_row["bytes"]),
                "logical_path": str(old_row["logical_path"]),
                "provider_ids": list(old_row.get("provider_ids") or []),
                "role": str(old_row.get("role") or ""),
                "lock_digest": str(previous.get("lock_digest") or ""),
                "cache_id": cache_id,
                "source_logical_paths": sidecar["source_logical_paths"],
                "object_cleanup_identity": object_identity,
                "sidecar_cleanup_identity": sidecar_identity,
                "retired_from_manifest_digest": str(previous.get("manifest_digest") or ""),
                "retired_at": prepared_at,
            }
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "cache_id": cache_id,
        "lock_digest": lock_digest(lock),
        "owners": [
            {
                "kind": "provider-lock",
                "lock_digest": lock_digest(lock),
            }
        ],
        "references": [
            {"kind": "provider", "provider_id": provider_id, "lock_digest": lock_digest(lock)}
            for provider_id in sorted(_locked_rows(lock))
        ],
        "completeness_profiles": [_current_completeness_profile()],
        "dependency_contracts": _dependency_contract_manifest(lock),
        "objects": rows,
        # This is the complete deletion authority for the object store.  A
        # correctly named content-addressed file that is absent here remains
        # unknown and prune must preserve it.
        "owned_objects": sorted(active_digests),
        "retired_objects": [retired_by_digest[key] for key in sorted(retired_by_digest)],
        "object_count": len(rows),
        "logical_bytes": sum(int(row["bytes"]) for row in rows),
        "content_bytes": sum(
            int(next(row["bytes"] for row in rows if row["object_sha256"] == digest))
            for digest in sorted({str(row["object_sha256"]) for row in rows})
        ),
    }
    manifest["manifest_digest"] = _canonical_digest({key: value for key, value in manifest.items() if key != "manifest_digest"})
    if existing_prune_intents:
        existing_intent = existing_prune_intents[0]
        if (
            existing_intent.get("state") != "ready"
            or not isinstance(existing_intent.get("intent_payload"), dict)
            or previous.get("manifest_digest") != existing_intent.get("from_manifest_digest")
            or manifest.get("manifest_digest") != previous.get("manifest_digest")
        ):
            raise CacheError("controlled cache has an unfinished prune intent for another generation")
        # A retry after the intent file was published but before its owner row
        # was advanced reaches the same verified generation.  Do not rewrite
        # either authority file; simply report the idempotent preparation.
        return {
            "status": "prepared",
            "cache_root": str(cache_root),
            "lock_digest": manifest["lock_digest"],
            "objects": len(rows),
            "hits": hits,
            "misses": misses,
            "reused_bytes": reused_bytes,
            "added_bytes": added_bytes,
            "excluded_uv_install_cache": True,
            "pending_prune_intent": True,
        }
    if manifest["retired_objects"]:
        cache_owner = _record_retirement_proofs(cache_root, cache_owner, manifest["retired_objects"])
    # Publish the new, fully verified generation before creating a deletion
    # intent for its retired rows.  A crash before the intent exists leaves a
    # valid generation whose retired objects are conservatively retained; a
    # retry can deterministically recreate the same intent.
    cache_owner = _prepare_manifest_generation(cache_root, cache_owner, manifest, prepared_at=prepared_at)
    _test_pause_point("cache-prepare-manifest-intent-prepared")
    manifest_identity = _atomic_json(manifest_path, manifest)
    _test_pause_point("cache-prepare-manifest-slot-published")
    cache_owner = _record_manifest_generation(
        cache_root,
        cache_owner,
        manifest,
        manifest_identity,
    )
    _test_pause_point("cache-prepare-manifest-published")
    if any(
        isinstance(row.get("object_cleanup_identity"), dict)
        and isinstance(row.get("sidecar_cleanup_identity"), dict)
        for row in manifest["retired_objects"]
        if isinstance(row, dict)
    ):
        prune_intent_path = cache_root / PRUNE_INTENT_NAME
        if _lexists(prune_intent_path):
            raise CacheError("controlled cache has an unfinished prune intent; run cache-prune first")
        prune_intent = _prune_intent_payload(manifest)
        cache_owner = _record_prune_intent(cache_root, cache_owner, prune_intent, None)
        _test_pause_point("cache-prune-intent-owner-prepared")
        prune_intent_identity = _atomic_json_new(prune_intent_path, prune_intent)
        _test_pause_point("cache-prune-intent-file-published")
        cache_owner = _record_prune_intent(
            cache_root,
            cache_owner,
            prune_intent,
            prune_intent_identity,
            allow_prepared_update=True,
        )
    return {
        "status": "prepared",
        "cache_root": str(cache_root),
        "lock_digest": manifest["lock_digest"],
        "objects": len(rows),
        "hits": hits,
        "misses": misses,
        "reused_bytes": reused_bytes,
        "added_bytes": added_bytes,
        "excluded_uv_install_cache": True,
    }


@_cache_leased
def load_and_verify(cache_root: Path, lock: dict[str, Any]) -> dict[str, Any]:
    cache_root = Path(os.path.abspath(cache_root))
    cache_root = _plain_root(cache_root, "controlled cache root")
    try:
        if _lexists(cache_root / CACHE_STATE_MARKER):
            manifest = _load_cache_state_json(cache_root, MANIFEST_NAME, "controlled cache manifest")
        else:
            manifest_path = _plain_file(cache_root / MANIFEST_NAME, cache_root)
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise CacheError(f"cannot read controlled cache manifest: {exc}") from exc
    if not isinstance(manifest, dict) or manifest.get("schema_version") != SCHEMA_VERSION:
        raise CacheError("controlled cache manifest schema is unsupported")
    cache_owner = _cache_owner(cache_root, create=False)
    if manifest.get("cache_id") != cache_owner.get("cache_id"):
        raise CacheError("controlled cache manifest is not bound to its durable owner")
    if manifest.get("lock_digest") != lock_digest(lock):
        raise CacheError("controlled cache is not bound to the active Provider Lock")
    owners = manifest.get("owners")
    references = manifest.get("references")
    if (
        not isinstance(owners, list)
        or owners != [{"kind": "provider-lock", "lock_digest": lock_digest(lock)}]
        or not isinstance(references, list)
        or {
            str(row.get("provider_id") or "")
            for row in references
            if isinstance(row, dict)
            and row.get("kind") == "provider"
            and row.get("lock_digest") == lock_digest(lock)
        }
        != set(_locked_rows(lock))
    ):
        raise CacheError("controlled cache owners/references do not bind the active Provider Lock")
    if manifest.get("completeness_profiles") != [_current_completeness_profile()]:
        raise CacheError("controlled cache completeness profile does not match this host")
    if manifest.get("dependency_contracts") != _dependency_contract_manifest(lock):
        raise CacheError("controlled cache dependency contracts do not match the checked-in active Lock")
    expected_manifest_digest = _canonical_digest({key: value for key, value in manifest.items() if key != "manifest_digest"})
    if manifest.get("manifest_digest") != expected_manifest_digest:
        raise CacheError("controlled cache manifest digest mismatch")
    rows = manifest.get("objects")
    if not isinstance(rows, list) or not rows or len(rows) > MAX_OBJECTS:
        raise CacheError("controlled cache object list is empty, malformed or excessive")
    owned_objects = manifest.get("owned_objects")
    if (
        not isinstance(owned_objects, list)
        or len(owned_objects) > MAX_OBJECTS
        or len(set(owned_objects)) != len(owned_objects)
        or any(not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest) for digest in owned_objects)
    ):
        raise CacheError("controlled cache owned object list is malformed or excessive")
    logical: dict[str, dict[str, Any]] = {}
    total = 0
    for row in rows:
        if not isinstance(row, dict):
            raise CacheError("controlled cache object row is malformed")
        logical_path = str(row.get("logical_path") or "")
        _relative(logical_path)
        if logical_path in logical:
            raise CacheError(f"controlled cache logical path is duplicated: {logical_path}")
        digest = str(row.get("object_sha256") or "")
        size = row.get("bytes")
        verified_at = row.get("verified_at")
        if not isinstance(size, int) or size < 0:
            raise CacheError(f"controlled cache object size is malformed: {logical_path}")
        if not isinstance(verified_at, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", verified_at):
            raise CacheError(f"controlled cache object verified_at is malformed: {logical_path}")
        object_path = _plain_file(_object_path(cache_root, digest), cache_root)
        if object_path.stat().st_size != size or _sha256(object_path) != digest:
            raise CacheError(f"controlled cache object content mismatch: {logical_path}")
        sidecar = _plain_file(_object_owner_path(cache_root, digest), cache_root)
        sidecar_payload = json.loads(sidecar.read_text(encoding="utf-8"))
        if (
            sidecar_payload.get("schema_version") != "wuyong-provider-cache-object-owner/v1"
            or sidecar_payload.get("cache_id") != cache_owner.get("cache_id")
            or sidecar_payload.get("object_sha256") != digest
            or sidecar_payload.get("bytes") != size
            or not isinstance(sidecar_payload.get("source_logical_paths"), list)
            or any(not isinstance(item, str) for item in sidecar_payload["source_logical_paths"])
            or sidecar_payload["source_logical_paths"]
            != sorted(set(sidecar_payload["source_logical_paths"]))
        ):
            raise CacheError(f"controlled cache object owner mismatch: {logical_path}")
        total += size
        if total > MAX_TOTAL_BYTES:
            raise CacheError("controlled cache exceeds the byte limit")
        logical[logical_path] = row
    referenced_digests = {str(row["object_sha256"]) for row in rows}
    if not referenced_digests.issubset(set(owned_objects)):
        raise CacheError("controlled cache references an object that it does not own")
    retired_rows = manifest.get("retired_objects") or []
    if not isinstance(retired_rows, list):
        raise CacheError("controlled cache retired object list is malformed")
    retired: dict[str, dict[str, Any]] = {}
    owner_proofs = {
        (
            str(item.get("object_sha256") or ""),
            str(item.get("logical_path") or ""),
            str(item.get("retired_from_manifest_digest") or ""),
        )
        for item in cache_owner.get("retirement_proofs", [])
        if isinstance(item, dict)
    }
    for row in retired_rows:
        if not isinstance(row, dict):
            raise CacheError("controlled cache retired object row is malformed")
        digest = str(row.get("object_sha256") or "")
        size = row.get("bytes")
        if (
            not re.fullmatch(r"[0-9a-f]{64}", digest)
            or digest in referenced_digests
            or digest in retired
            or not isinstance(size, int)
            or row.get("cache_id") != cache_owner.get("cache_id")
            or not re.fullmatch(r"sha256:[0-9a-f]{64}", str(row.get("lock_digest") or ""))
            or not re.fullmatch(r"sha256:[0-9a-f]{64}", str(row.get("retired_from_manifest_digest") or ""))
            or (
                digest,
                str(row.get("logical_path") or ""),
                str(row.get("retired_from_manifest_digest") or ""),
            ) not in owner_proofs
        ):
            raise CacheError("controlled cache retired object identity is malformed")
        object_path = _plain_file(_object_path(cache_root, digest), cache_root)
        sidecar = _plain_file(_object_owner_path(cache_root, digest), cache_root)
        sidecar_payload = json.loads(sidecar.read_text(encoding="utf-8"))
        if (
            object_path.stat().st_size != size
            or _sha256(object_path) != digest
            or sidecar_payload.get("cache_id") != cache_owner.get("cache_id")
            or sidecar_payload.get("object_sha256") != digest
            or sidecar_payload.get("bytes") != size
            or row.get("source_logical_paths") != sidecar_payload.get("source_logical_paths")
        ):
            raise CacheError("controlled cache retired object owner cannot be proven")
        object_cleanup = row.get("object_cleanup_identity")
        sidecar_cleanup = row.get("sidecar_cleanup_identity")
        if (object_cleanup is None) != (sidecar_cleanup is None):
            raise CacheError("controlled cache retired object cleanup identity is incomplete")
        if object_cleanup is not None and (
            not isinstance(object_cleanup, dict)
            or not isinstance(sidecar_cleanup, dict)
            or regular_file_cleanup_identity(object_path) != object_cleanup
            or regular_file_cleanup_identity(sidecar) != sidecar_cleanup
        ):
            raise CacheError("controlled cache retired object cleanup identity cannot be proven")
        retired[digest] = row
    locked = _locked_rows(lock)
    for provider_id, locked_row in locked.items():
        locked_row = selected_artifact(locked_row)
        filename = str(locked_row.get("artifact_filename") or "")
        key = f"artifacts/{filename}"
        if key not in logical:
            raise CacheError(f"controlled cache is missing the locked artifact for {provider_id}")
        _validate_locked_artifact(_object_path(cache_root, str(logical[key]["object_sha256"])), locked_row)
    roles = {str(row.get("role") or "") for row in rows}
    if {"graphify", "code-review-graph"}.intersection(locked) and "python-dependency" not in roles:
        raise CacheError("controlled cache is missing frozen Python dependency artifacts")
    if "codegraph" in locked and "npm-cache" not in roles:
        raise CacheError("controlled cache is missing the CodeGraph npm cache")
    _verify_frozen_dependency_set(cache_root, logical, lock)
    return {**manifest, "cache_root": str(cache_root), "logical_index": logical, "retired_index": retired, "verified_bytes": total}


def status(cache_root: Path, lock: dict[str, Any]) -> dict[str, Any]:
    try:
        with cache_operation_lease(cache_root) as lexical_root:
            manifest = load_and_verify(lexical_root, lock)
    except CacheError as exc:
        return {"status": "unavailable", "cache_root": str(Path(cache_root)), "reason": str(exc)}
    return {
        "status": "valid",
        "cache_root": manifest["cache_root"],
        "lock_digest": manifest["lock_digest"],
        "objects": manifest["object_count"],
        "logical_bytes": manifest["logical_bytes"],
        "content_bytes": manifest["content_bytes"],
        "deduplicated_bytes": int(manifest["logical_bytes"]) - int(manifest["content_bytes"]),
    }


def materialization_expected_files(manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    expected: dict[str, dict[str, Any]] = {}
    portable_keys: dict[str, str] = {}
    logical_index = manifest.get("logical_index")
    if not isinstance(logical_index, dict):
        raise CacheError("verified cache manifest has no logical index")
    for logical_path, row in sorted(logical_index.items()):
        if not isinstance(row, dict):
            raise CacheError("verified cache manifest has a malformed logical row")
        logical = _relative(str(logical_path))
        relative = logical if logical.parts[0] == "npm-cache" else Path(logical.name)
        key = relative.as_posix()
        portable_key = key.casefold() if os.name == "nt" else key
        prior_key = portable_keys.get(portable_key)
        if prior_key is not None and prior_key != key:
            raise CacheError(f"cache view logical paths collide on this platform: {prior_key}, {key}")
        portable_keys[portable_key] = key
        prior = expected.get(key)
        if prior is not None and prior.get("object_sha256") != row.get("object_sha256"):
            raise CacheError(f"cache view logical filename collides: {key}")
        expected[key] = row
    return expected


def _claim_directory_no_replace(
    source: Path,
    destination: Path,
    *,
    expected_source_identity: tuple[int, int] | None = None,
    allow_source_indirect: bool = False,
) -> None:
    """Atomically publish a completed directory without replacing a target."""

    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        create_file = kernel32.CreateFileW
        create_file.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.LPVOID,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.HANDLE,
        ]
        create_file.restype = wintypes.HANDLE
        close_handle = kernel32.CloseHandle
        close_handle.argtypes = [wintypes.HANDLE]
        close_handle.restype = wintypes.BOOL
        source_handle = create_file(
            str(source),
            0x80000000 | 0x00010000,
            0x00000001,
            None,
            3,
            0x02000000 | 0x00200000,
            None,
        )
        if source_handle == wintypes.HANDLE(-1).value:
            error = ctypes.get_last_error()
            raise OSError(error, f"cannot open cache publication source: {source}")
        parent_handle = create_file(
            str(destination.parent),
            0x80000000,
            0x00000001 | 0x00000002 | 0x00000004,
            None,
            3,
            0x02000000 | 0x00200000,
            None,
        )
        if parent_handle == wintypes.HANDLE(-1).value:
            error = ctypes.get_last_error()
            close_handle(source_handle)
            raise OSError(error, f"cannot pin cache publication parent: {destination.parent}")
        try:
            if not _windows_handle_matches_path(source_handle, source):
                raise CacheError("cache publication source handle escaped its lexical path")
            if not _windows_handle_matches_path(parent_handle, destination.parent):
                raise CacheError("cache publication parent handle escaped its lexical path")
            get_attributes = kernel32.GetFileInformationByHandleEx
            get_attributes.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
            get_attributes.restype = wintypes.BOOL
            class _FileAttributeTagInformation(ctypes.Structure):
                _fields_ = [("FileAttributes", wintypes.DWORD), ("ReparseTag", wintypes.DWORD)]

            for handle, label, requires_directory in (
                (source_handle, "cache publication source", False),
                (parent_handle, "cache publication parent", True),
            ):
                attributes = _FileAttributeTagInformation()
                if not get_attributes(handle, 9, ctypes.byref(attributes), ctypes.sizeof(attributes)):
                    error = ctypes.get_last_error()
                    raise OSError(error, f"cannot identify {label}")
                is_reparse = bool(attributes.FileAttributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
                if (
                    (is_reparse and (handle != source_handle or not allow_source_indirect))
                    or (requires_directory and not attributes.FileAttributes & stat.FILE_ATTRIBUTE_DIRECTORY)
                ):
                    raise CacheError(f"{label} is indirect or invalid")
            if expected_source_identity is not None:
                class _ByHandleFileInformation(ctypes.Structure):
                    _fields_ = [
                        ("dwFileAttributes", wintypes.DWORD),
                        ("ftCreationTime", wintypes.FILETIME),
                        ("ftLastAccessTime", wintypes.FILETIME),
                        ("ftLastWriteTime", wintypes.FILETIME),
                        ("dwVolumeSerialNumber", wintypes.DWORD),
                        ("nFileSizeHigh", wintypes.DWORD),
                        ("nFileSizeLow", wintypes.DWORD),
                        ("nNumberOfLinks", wintypes.DWORD),
                        ("nFileIndexHigh", wintypes.DWORD),
                        ("nFileIndexLow", wintypes.DWORD),
                    ]
                get_information = kernel32.GetFileInformationByHandle
                get_information.argtypes = [wintypes.HANDLE, ctypes.POINTER(_ByHandleFileInformation)]
                get_information.restype = wintypes.BOOL
                information = _ByHandleFileInformation()
                if not get_information(source_handle, ctypes.byref(information)):
                    raise OSError(ctypes.get_last_error(), "cannot identify cache publication source")
                file_index = (int(information.nFileIndexHigh) << 32) | int(information.nFileIndexLow)
                if file_index != expected_source_identity[1]:
                    raise CacheError("cache publication source object identity changed")
            encoded_name = destination.name.encode("utf-16-le")
            class _FileRenameInformation(ctypes.Structure):
                _fields_ = [
                    ("ReplaceIfExists", ctypes.c_ubyte),
                    ("RootDirectory", wintypes.HANDLE),
                    ("FileNameLength", wintypes.DWORD),
                    ("FileName", wintypes.WCHAR * 1),
                ]

            size = max(
                ctypes.sizeof(_FileRenameInformation),
                _FileRenameInformation.FileName.offset + len(encoded_name),
            )
            raw = ctypes.create_string_buffer(size)
            information = _FileRenameInformation.from_buffer(raw)
            information.ReplaceIfExists = False
            information.RootDirectory = parent_handle
            information.FileNameLength = len(encoded_name)
            ctypes.memmove(
                ctypes.addressof(raw) + _FileRenameInformation.FileName.offset,
                encoded_name,
                len(encoded_name),
            )
            class _IoStatusBlock(ctypes.Structure):
                _fields_ = [("Status", ctypes.c_void_p), ("Information", ctypes.c_size_t)]

            ntdll = ctypes.WinDLL("ntdll")
            set_information = ntdll.NtSetInformationFile
            set_information.argtypes = [
                wintypes.HANDLE,
                ctypes.POINTER(_IoStatusBlock),
                wintypes.LPVOID,
                wintypes.ULONG,
                ctypes.c_int,
            ]
            set_information.restype = ctypes.c_long
            io_status = _IoStatusBlock()
            status = int(set_information(source_handle, ctypes.byref(io_status), raw, size, 10))
            if status < 0:
                convert = ntdll.RtlNtStatusToDosError
                convert.argtypes = [ctypes.c_long]
                convert.restype = wintypes.ULONG
                error = int(convert(status))
                raise OSError(error, f"cannot atomically claim cache destination: {destination}")
        finally:
            close_handle(parent_handle)
            close_handle(source_handle)
        return
    import ctypes

    if not hasattr(os, "O_DIRECTORY") or not hasattr(os, "O_NOFOLLOW"):
        raise CacheError("POSIX no-follow publication descriptors are unavailable")
    source_parent_fd = _open_posix_plain_directory(source.parent)
    destination_parent_fd = _open_posix_plain_directory(destination.parent)
    source_bytes = os.fsencode(source.name)
    destination_bytes = os.fsencode(destination.name)
    libc = ctypes.CDLL(None, use_errno=True)
    if expected_source_identity is not None:
        observed_source = os.stat(source.name, dir_fd=source_parent_fd, follow_symlinks=False)
        if (int(observed_source.st_dev), int(observed_source.st_ino)) != expected_source_identity:
            os.close(source_parent_fd)
            os.close(destination_parent_fd)
            raise CacheError("cache publication source object identity changed")
    if sys.platform == "linux":
        renameat2 = getattr(libc, "renameat2", None)
        if renameat2 is None:
            os.close(source_parent_fd)
            os.close(destination_parent_fd)
            raise CacheError("atomic no-replace directory claim is unavailable on this Linux host")
        renameat2.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
        renameat2.restype = ctypes.c_int
        result = renameat2(
            source_parent_fd,
            source_bytes,
            destination_parent_fd,
            destination_bytes,
            1,
        )
    elif sys.platform == "darwin":
        renameatx_np = getattr(libc, "renameatx_np", None)
        if renameatx_np is None:
            os.close(source_parent_fd)
            os.close(destination_parent_fd)
            raise CacheError("atomic exclusive directory claim is unavailable on this macOS host")
        renameatx_np.argtypes = [
            ctypes.c_int,
            ctypes.c_char_p,
            ctypes.c_int,
            ctypes.c_char_p,
            ctypes.c_uint,
        ]
        renameatx_np.restype = ctypes.c_int
        result = renameatx_np(
            source_parent_fd,
            source_bytes,
            destination_parent_fd,
            destination_bytes,
            0x00000004,
        )
    else:
        os.close(source_parent_fd)
        os.close(destination_parent_fd)
        raise CacheError(f"atomic exclusive directory claim is unsupported on {sys.platform}")
    try:
        if result != 0:
            error_number = ctypes.get_errno()
            raise OSError(error_number, os.strerror(error_number), str(destination))
    finally:
        os.close(source_parent_fd)
        os.close(destination_parent_fd)


def claim_path_no_replace(
    source: Path,
    destination: Path,
    *,
    expected_source_identity: tuple[int, int] | None = None,
) -> None:
    """Publish a plain file/directory through bound parent identities."""

    _claim_directory_no_replace(
        source,
        destination,
        expected_source_identity=expected_source_identity,
    )


def claim_symlink_no_replace(
    source: Path,
    destination: Path,
    *,
    expected_source_identity: tuple[int, int],
) -> None:
    """Publish the exact recorded symlink without replacing its destination."""

    if not _is_indirect(source):
        raise CacheError("symlink publication source is no longer indirect")
    _claim_directory_no_replace(
        source,
        destination,
        expected_source_identity=expected_source_identity,
        allow_source_indirect=True,
    )


def _materialization_tree_is_owned(
    root: Path,
    *,
    identity: tuple[int, int],
    allowed_files: set[str],
    require_complete: bool = False,
    allow_cleanup_progress: bool = False,
    expected_files: dict[str, dict[str, Any]] | None = None,
) -> bool:
    try:
        _directory_identity_matches(root, identity, "cache materialization staging root")
        allowed = set(allowed_files)
        allowed_directories: set[str] = set()
        for value in allowed:
            relative = Path(value)
            for parent in relative.parents:
                if parent != Path("."):
                    allowed_directories.add(parent.as_posix())
        observed_files: set[str] = set()
        observed_directories: set[str] = set()
        for current_raw, directories, files in os.walk(root, topdown=True, followlinks=False):
            current = Path(current_raw)
            _directory_identity_matches(root, identity, "cache materialization staging root")
            for name in directories:
                candidate = current / name
                if _is_indirect(candidate):
                    return False
                relative = candidate.relative_to(root).as_posix()
                observed_directories.add(relative)
            for name in files:
                candidate = current / name
                if _is_indirect(candidate) or not candidate.is_file():
                    return False
                observed_files.add(candidate.relative_to(root).as_posix())
        normalized_files: set[str] = set()
        allowed_observed_files = set(allowed)
        if allow_cleanup_progress and expected_files is not None:
            for relative, row in expected_files.items():
                logical = Path(relative)
                quarantine = logical.with_name(
                    _deletion_quarantine_name(logical, str(row["object_sha256"]))
                ).as_posix()
                allowed_observed_files.add(quarantine)
                if quarantine in observed_files:
                    normalized_files.add(relative)
            normalized_files.update(observed_files & allowed)
        else:
            normalized_files = set(observed_files)
        if not observed_files.issubset(allowed_observed_files):
            return False
        files_valid = (
            normalized_files == allowed
            if require_complete
            else normalized_files.issubset(allowed)
        )
        allowed_observed_directories = set(allowed_directories)
        normalized_directories: set[str] = set(observed_directories)
        if allow_cleanup_progress:
            normalized_directories = set()
            for relative in allowed_directories:
                logical = Path(relative)
                token = hashlib.sha256(relative.encode("utf-8")).hexdigest()
                quarantine = logical.with_name(f".wuyong-delete-dir-{token}").as_posix()
                allowed_observed_directories.add(quarantine)
                if relative in observed_directories or quarantine in observed_directories:
                    normalized_directories.add(relative)
        if (
            not files_valid
            or not observed_directories.issubset(allowed_observed_directories)
            or not normalized_directories.issubset(allowed_directories)
        ):
            return False
        if expected_files is not None:
            if set(expected_files) != allowed:
                return False
            paths_to_verify = allowed if require_complete else normalized_files
            for relative in paths_to_verify:
                row = expected_files[relative]
                candidate = root / _relative(relative)
                quarantine = deletion_quarantine_path(candidate, str(row["object_sha256"]))
                if allow_cleanup_progress and not _lexists(candidate) and _lexists(quarantine):
                    candidate = quarantine
                if (
                    _is_indirect(candidate)
                    or not candidate.is_file()
                    or candidate.stat().st_size != int(row["bytes"])
                    or _sha256(candidate) != str(row["object_sha256"])
                ):
                    return False
        return True
    except (CacheError, OSError, ValueError, json.JSONDecodeError):
        return False


def _remove_owned_materialization_tree(
    root: Path,
    *,
    identity: tuple[int, int],
    allowed_files: set[str],
    expected_files: dict[str, dict[str, Any]],
    expected_directory_identities: dict[str, tuple[int, int]] | None = None,
    expected_file_identities: dict[str, tuple[int, int]] | None = None,
) -> bool:
    if not _materialization_tree_is_owned(
        root,
        identity=identity,
        allowed_files=allowed_files,
        allow_cleanup_progress=True,
        expected_files=expected_files,
    ):
        return False
    pins = _MaterializationDirectoryPins()
    allowed_directories: set[Path] = set()
    directory_identities: dict[Path, tuple[int, int]] = {}
    try:
        pins.pin(root, identity)
        for relative_text in allowed_files:
            relative = _relative(relative_text)
            for parent in relative.parents:
                if parent != Path("."):
                    allowed_directories.add(parent)
        for relative in sorted(allowed_directories, key=lambda item: len(item.parts)):
            directory = root / relative
            if _lexists(directory):
                directory_identity = _plain_directory_identity(directory, "cache materialization cleanup directory")
                if expected_directory_identities is not None:
                    durable = expected_directory_identities.get(relative.as_posix())
                    if durable is None or directory_identity != durable:
                        return False
                    directory_identity = durable
                directory_identities[relative] = directory_identity
                pins.pin(directory, directory_identity)
        # Delete only files whose exact logical path, length and digest remain
        # in the verified cache manifest.  An unknown entry is never handed
        # to recursive deletion and therefore makes a later rmdir fail closed.
        for relative_text in sorted(allowed_files):
            path = root / _relative(relative_text)
            row = expected_files[relative_text]
            quarantine = deletion_quarantine_path(path, str(row["object_sha256"]))
            if not _lexists(path) and not _lexists(quarantine):
                continue
            durable_file_identity = (
                expected_file_identities.get(relative_text)
                if expected_file_identities is not None
                else None
            )
            if durable_file_identity is None:
                return False
            if _lexists(path) and (_is_indirect(path) or not path.is_file()):
                return False
            if not delete_regular_file_if_exact(
                path,
                expected_bytes=int(row["bytes"]),
                expected_sha256=str(row["object_sha256"]),
                expected_identity=durable_file_identity,
            ):
                return False
    except (CacheError, OSError, ValueError):
        return False
    finally:
        pins.close()
    try:
        for relative in sorted(allowed_directories, key=lambda item: len(item.parts), reverse=True):
            directory = root / relative
            if _lexists(directory):
                if _is_indirect(directory) or not directory.is_dir():
                    return False
                token = hashlib.sha256(relative.as_posix().encode("utf-8")).hexdigest()
                if not delete_plain_directory_if_exact(
                    directory,
                    expected_identity=directory_identities[relative],
                    quarantine_token=token,
                ):
                    return False
        _directory_identity_matches(root, identity, "cache materialization staging root")
        durable_root_identity = (
            expected_directory_identities.get(".")
            if expected_directory_identities is not None
            else identity
        )
        if durable_root_identity is None or identity != durable_root_identity:
            return False
        root_token = hashlib.sha256(str(root).encode("utf-8")).hexdigest()
        return delete_plain_directory_if_exact(
            root,
            expected_identity=durable_root_identity,
            quarantine_token=root_token,
        )
    except (CacheError, OSError, ValueError):
        return False


def materialization_view_is_exact(
    view: Path,
    expected_files: dict[str, dict[str, Any]],
) -> bool:
    if not _lexists(view):
        return False
    try:
        identity = _plain_directory_identity(view, "cache materialization view")
    except CacheError:
        return False
    return _materialization_tree_is_owned(
        view,
        identity=identity,
        allowed_files=set(expected_files),
        require_complete=True,
        expected_files=expected_files,
    )


def materialization_view_is_cleanup_progress(
    view: Path,
    expected_files: dict[str, dict[str, Any]],
) -> bool:
    if not _lexists(view):
        return True
    try:
        identity = _plain_directory_identity(view, "cache materialization view")
    except CacheError:
        return False
    return _materialization_tree_is_owned(
        view,
        identity=identity,
        allowed_files=set(expected_files),
        allow_cleanup_progress=True,
        expected_files=expected_files,
    )


def remove_materialization_view_if_exact(
    view: Path,
    expected_files: dict[str, dict[str, Any]],
    expected_directory_identities: dict[str, tuple[int, int]] | None = None,
    expected_file_identities: dict[str, tuple[int, int]] | None = None,
) -> bool:
    if (
        not expected_directory_identities
        or "." not in expected_directory_identities
        or not expected_file_identities
        or set(expected_file_identities) != set(expected_files)
    ):
        return False
    if not materialization_view_is_exact(view, expected_files):
        return False
    try:
        identity = expected_directory_identities["."]
        _directory_identity_matches(view, identity, "cache materialization view")
    except CacheError:
        return False
    return _remove_owned_materialization_tree(
        view,
        identity=identity,
        allowed_files=set(expected_files),
        expected_files=expected_files,
        expected_directory_identities=expected_directory_identities,
        expected_file_identities=expected_file_identities,
    )


def materialization_stage_is_owned(
    staging_parent: Path,
    *,
    destination: Path,
    nonce: str,
    lock_digest_value: str,
    expected_files: dict[str, dict[str, Any]],
    expected_staging_parent_identity: tuple[int, int],
    expected_directory_identities: dict[str, tuple[int, int]],
    expected_file_identities: dict[str, tuple[int, int]],
) -> bool:
    """Validate a dead transaction's exact cache-view staging shape."""

    if not _lexists(staging_parent):
        return True
    try:
        expected_stage = Path(os.path.abspath(destination)).with_name(
            f"{Path(destination).name}-stage"
        )
        if Path(os.path.abspath(staging_parent)) != expected_stage:
            return False
        staging_identity = _plain_directory_identity(
            staging_parent,
            "cache materialization staging parent",
        )
        if staging_identity != expected_staging_parent_identity:
            return False
        children = {child.name: child for child in staging_parent.iterdir()}
        if not children:
            return True
        if set(children) != {nonce}:
            return False
        if (
            not re.fullmatch(r"[0-9a-f]{32}", nonce)
            or not re.fullmatch(r"sha256:[0-9a-f]{64}", str(lock_digest_value))
        ):
            return False
        candidate = children[nonce]
        if _is_indirect(candidate) or not candidate.is_dir():
            return False
        _assert_plain_existing_ancestry(candidate, "cache materialization staging root")
        observed_directory_paths = {"."}
        for current_raw, directories, files in os.walk(candidate, topdown=True, followlinks=False):
            current = Path(current_raw)
            for name in [*directories, *files]:
                child = current / name
                if _is_indirect(child):
                    return False
                metadata = child.lstat()
                if not (stat.S_ISDIR(metadata.st_mode) or stat.S_ISREG(metadata.st_mode)):
                    return False
                if stat.S_ISDIR(metadata.st_mode):
                    observed_directory_paths.add(child.relative_to(candidate).as_posix())
        candidate_identity = _plain_directory_identity(
            candidate,
            "cache materialization staging root",
        )
        if expected_directory_identities.get(".") != candidate_identity:
            return False
        if not _materialization_tree_is_owned(
            candidate,
            identity=candidate_identity,
            allowed_files=set(expected_files),
            expected_files=expected_files,
        ):
            return False
        observed_file_paths = {
            child.relative_to(candidate).as_posix()
            for child in candidate.rglob("*")
            if child.is_file() and not _is_indirect(child)
        }
        if set(expected_file_identities) != observed_file_paths:
            return False
        for relative_text, expected_identity in expected_file_identities.items():
            if _plain_file_identity(
                candidate / _relative(relative_text),
                "cache materialization staged file",
            ) != expected_identity:
                return False
        expected_directory_paths = {"."}
        for relative_text in expected_files:
            for parent in _relative(relative_text).parents:
                if parent != Path("."):
                    expected_directory_paths.add(parent.as_posix())
        if (
            not set(expected_directory_identities).issubset(expected_directory_paths)
            or set(expected_directory_identities) != observed_directory_paths
        ):
            return False
        for relative_text, expected_identity in expected_directory_identities.items():
            directory = candidate if relative_text == "." else candidate / _relative(relative_text)
            if (
                not _lexists(directory)
                or _is_indirect(directory)
                or not directory.is_dir()
                or _plain_directory_identity(directory, "cache materialization staging directory")
                != expected_identity
            ):
                return False
        _directory_identity_matches(
            staging_parent,
            staging_identity,
            "cache materialization staging parent",
        )
        return True
    except (CacheError, OSError, ValueError, json.JSONDecodeError):
        return False


def remove_materialization_stage_if_owned(
    staging_parent: Path,
    *,
    destination: Path,
    nonce: str,
    lock_digest_value: str,
    expected_files: dict[str, dict[str, Any]],
    expected_staging_parent_identity: tuple[int, int],
    expected_directory_identities: dict[str, tuple[int, int]],
    expected_file_identities: dict[str, tuple[int, int]],
) -> bool:
    if not _lexists(staging_parent):
        return True
    if not materialization_stage_is_owned(
        staging_parent,
        destination=destination,
        nonce=nonce,
        lock_digest_value=lock_digest_value,
        expected_files=expected_files,
        expected_staging_parent_identity=expected_staging_parent_identity,
        expected_directory_identities=expected_directory_identities,
        expected_file_identities=expected_file_identities,
    ):
        return False
    try:
        candidate = staging_parent / nonce
        if _lexists(candidate):
            candidate_identity = expected_directory_identities.get(".")
            if candidate_identity is None:
                return False
            if not _remove_owned_materialization_tree(
                candidate,
                identity=candidate_identity,
                allowed_files=set(expected_files),
                expected_files=expected_files,
                expected_directory_identities=expected_directory_identities,
                expected_file_identities=expected_file_identities,
            ):
                return False
        _directory_identity_matches(staging_parent, expected_staging_parent_identity, "cache materialization staging parent")
        if not delete_plain_directory_if_exact(
            staging_parent,
            expected_identity=expected_staging_parent_identity,
            quarantine_token=hashlib.sha256(str(staging_parent).encode("utf-8")).hexdigest(),
        ):
            raise CacheError("cache materialization staging parent changed during cleanup")
        return True
    except (CacheError, OSError, ValueError):
        return False


class _MaterializationDirectoryPins:
    """Deny Windows directory replacement while descendants are written."""

    def __init__(self) -> None:
        self._handles: list[Any] = []
        self._paths: set[str] = set()
        self._close_handle: Any | None = None

    def pin(self, path: Path, expected: tuple[int, int] | None = None) -> None:
        if os.name != "nt":
            return
        normalized = os.path.normcase(str(Path(os.path.abspath(path))))
        if normalized in self._paths:
            return
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        create_file = kernel32.CreateFileW
        create_file.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.LPVOID,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.HANDLE,
        ]
        create_file.restype = wintypes.HANDLE
        close_handle = kernel32.CloseHandle
        close_handle.argtypes = [wintypes.HANDLE]
        close_handle.restype = wintypes.BOOL
        before = expected or _plain_directory_identity(path, "cache materialization directory")
        handle = create_file(
            str(path),
            0x80000000,
            0x00000001,
            None,
            3,
            0x02000000 | 0x00200000,
            None,
        )
        if handle == wintypes.HANDLE(-1).value:
            error = ctypes.get_last_error()
            raise OSError(error, f"cannot pin cache materialization directory: {path}")
        try:
            class _ByHandleFileInformation(ctypes.Structure):
                _fields_ = [
                    ("dwFileAttributes", wintypes.DWORD),
                    ("ftCreationTime", wintypes.FILETIME),
                    ("ftLastAccessTime", wintypes.FILETIME),
                    ("ftLastWriteTime", wintypes.FILETIME),
                    ("dwVolumeSerialNumber", wintypes.DWORD),
                    ("nFileSizeHigh", wintypes.DWORD),
                    ("nFileSizeLow", wintypes.DWORD),
                    ("nNumberOfLinks", wintypes.DWORD),
                    ("nFileIndexHigh", wintypes.DWORD),
                    ("nFileIndexLow", wintypes.DWORD),
                ]

            get_information = kernel32.GetFileInformationByHandle
            get_information.argtypes = [wintypes.HANDLE, ctypes.POINTER(_ByHandleFileInformation)]
            get_information.restype = wintypes.BOOL
            information = _ByHandleFileInformation()
            if not get_information(handle, ctypes.byref(information)):
                error = ctypes.get_last_error()
                raise OSError(error, f"cannot identify cache materialization directory: {path}")
            if (
                information.dwFileAttributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
                or not information.dwFileAttributes & stat.FILE_ATTRIBUTE_DIRECTORY
            ):
                raise CacheError(f"cache materialization directory is indirect or invalid: {path}")
            after = _plain_directory_identity(path, "cache materialization directory")
            file_index = (int(information.nFileIndexHigh) << 32) | int(information.nFileIndexLow)
            if after != before or (after[1] and file_index and after[1] != file_index):
                raise CacheError(f"cache materialization directory identity changed before pinning: {path}")
            final_path = kernel32.GetFinalPathNameByHandleW
            final_path.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
            final_path.restype = wintypes.DWORD
            buffer = ctypes.create_unicode_buffer(32768)
            length = final_path(handle, buffer, len(buffer), 0)
            if not length or length >= len(buffer):
                error = ctypes.get_last_error()
                raise OSError(error, f"cannot resolve pinned cache materialization directory: {path}")
            observed = buffer.value
            if observed.startswith("\\\\?\\UNC\\"):
                observed = "\\\\" + observed[8:]
            elif observed.startswith("\\\\?\\"):
                observed = observed[4:]
            if os.path.normcase(os.path.abspath(observed)) != os.path.normcase(
                os.path.abspath(path.resolve(strict=True))
            ):
                raise CacheError(f"pinned cache materialization directory resolved elsewhere: {path}")
        except Exception:
            close_handle(handle)
            raise
        self._handles.append(handle)
        self._paths.add(normalized)
        self._close_handle = close_handle

    def close(self) -> None:
        close_handle = self._close_handle
        if close_handle is not None:
            while self._handles:
                close_handle(self._handles.pop())
        self._paths.clear()


class _PosixMaterializationDirectories:
    """Anchor POSIX cache reads and writes beneath no-follow directory FDs."""

    def __init__(self, cache_root: Path, candidate: Path) -> None:
        self._fds: list[int] = []
        self.cache_root = Path(cache_root)
        self.candidate = Path(candidate)
        self.cache_fd: int | None = None
        self.candidate_fd: int | None = None
        if os.name == "nt":
            return
        if not hasattr(os, "O_DIRECTORY") or not hasattr(os, "O_NOFOLLOW"):
            raise CacheError("POSIX no-follow directory descriptors are unavailable")
        directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        try:
            self.cache_fd = os.open(self.cache_root, directory_flags)
            self._fds.append(self.cache_fd)
            self.candidate_fd = os.open(self.candidate, directory_flags)
            self._fds.append(self.candidate_fd)
        except Exception:
            self.close()
            raise

    def _directory_chain(self, root_fd: int, parts: tuple[str, ...], *, create: bool) -> int:
        current = os.dup(root_fd)
        directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        try:
            for part in parts:
                if create:
                    try:
                        os.mkdir(part, mode=0o700, dir_fd=current)
                        os.fsync(current)
                    except FileExistsError:
                        pass
                child = os.open(part, directory_flags, dir_fd=current)
                os.close(current)
                current = child
            return current
        except Exception:
            os.close(current)
            raise

    def open_source(self, relative: Path) -> Any:
        if self.cache_fd is None:
            raise CacheError("POSIX cache root descriptor is unavailable")
        parent_fd = self._directory_chain(self.cache_fd, tuple(relative.parts[:-1]), create=False)
        descriptor: int | None = None
        try:
            descriptor = os.open(relative.name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=parent_fd)
            metadata = os.fstat(descriptor)
            if not stat.S_ISREG(metadata.st_mode):
                raise CacheError(f"cache source is not a regular file: {relative}")
            handle = os.fdopen(descriptor, "rb")
            descriptor = None
            return handle
        finally:
            if descriptor is not None:
                os.close(descriptor)
            os.close(parent_fd)

    def open_target(self, relative: Path) -> Any:
        if self.candidate_fd is None:
            raise CacheError("POSIX cache destination descriptor is unavailable")
        parent_fd = self._directory_chain(self.candidate_fd, tuple(relative.parts[:-1]), create=True)
        descriptor: int | None = None
        try:
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
            descriptor = os.open(relative.name, flags, 0o600, dir_fd=parent_fd)
            os.fsync(parent_fd)
            metadata = os.fstat(descriptor)
            if not stat.S_ISREG(metadata.st_mode):
                raise CacheError(f"cache destination is not a regular file: {relative}")
            handle = os.fdopen(descriptor, "wb")
            descriptor = None
            return handle
        finally:
            if descriptor is not None:
                os.close(descriptor)
            os.close(parent_fd)

    def sync_candidate(self) -> None:
        if self.candidate_fd is not None:
            os.fsync(self.candidate_fd)

    def close(self) -> None:
        while self._fds:
            descriptor = self._fds.pop()
            try:
                os.close(descriptor)
            except OSError:
                pass


def _open_windows_plain_source(path: Path) -> Any:
    """Open a regular source without following a last-component reparse point."""

    if os.name != "nt":
        return path.open("rb")
    import ctypes
    import msvcrt
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    create_file = kernel32.CreateFileW
    create_file.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    create_file.restype = wintypes.HANDLE
    close_handle = kernel32.CloseHandle
    close_handle.argtypes = [wintypes.HANDLE]
    close_handle.restype = wintypes.BOOL
    get_attributes = kernel32.GetFileAttributesW
    get_attributes.argtypes = [wintypes.LPCWSTR]
    get_attributes.restype = wintypes.DWORD
    handle = create_file(
        str(path),
        0x80000000,
        0x00000001,
        None,
        3,
        0x00200000,
        None,
    )
    if handle == wintypes.HANDLE(-1).value:
        error = ctypes.get_last_error()
        raise OSError(error, f"cannot securely open cache source: {path}")
    try:
        if not _windows_handle_matches_path(handle, path):
            raise CacheError(f"cache source handle resolved outside its lexical path: {path}")
        attributes = get_attributes(str(path))
        if attributes == 0xFFFFFFFF:
            error = ctypes.get_last_error()
            raise OSError(error, f"cannot identify cache source: {path}")
        if attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT or attributes & stat.FILE_ATTRIBUTE_DIRECTORY:
            raise CacheError(f"cache source is indirect or invalid: {path}")
        descriptor = msvcrt.open_osfhandle(int(handle), os.O_RDONLY | getattr(os, "O_BINARY", 0))
        handle = None
        metadata = os.fstat(descriptor)
        if not stat.S_ISREG(metadata.st_mode):
            os.close(descriptor)
            raise CacheError(f"cache source is not a regular file: {path}")
        return os.fdopen(descriptor, "rb")
    except Exception:
        if handle is not None:
            close_handle(handle)
        raise


@_cache_leased
def materialize(
    cache_root: Path,
    lock: dict[str, Any],
    destination: Path,
    *,
    materialization_nonce: str | None = None,
    expected_cache_id: str | None = None,
    expected_manifest_digest: str | None = None,
    identity_callback: Any | None = None,
) -> dict[str, Any]:
    manifest = load_and_verify(cache_root, lock)
    if (
        expected_cache_id is not None
        and manifest.get("cache_id") != expected_cache_id
    ) or (
        expected_manifest_digest is not None
        and manifest.get("manifest_digest") != expected_manifest_digest
    ):
        raise CacheError("controlled cache identity changed between preflight and materialization")
    expected = materialization_expected_files(manifest)
    allowed_files = set(expected)
    nonce = materialization_nonce or uuid.uuid4().hex
    if not re.fullmatch(r"[0-9a-f]{32}", nonce):
        raise CacheError("cache materialization nonce is malformed")
    destination = Path(os.path.abspath(destination))
    _assert_plain_existing_ancestry(destination.parent, "cache materialization parent")
    if _lexists(destination):
        raise CacheError(f"cache materialization destination already exists: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    parent_identity = _plain_directory_identity(destination.parent, "cache materialization parent")
    staging_parent = destination.with_name(f"{destination.name}-stage")
    if _lexists(staging_parent):
        raise CacheError(f"cache materialization staging parent already exists: {staging_parent}")
    staging_parent.mkdir()
    staging_parent_identity = _plain_directory_identity(staging_parent, "cache materialization staging parent")
    candidate = staging_parent / nonce
    candidate.mkdir()
    candidate_identity = _plain_directory_identity(candidate, "cache materialization staging root")
    candidate_directory_identities: dict[str, list[int]] = {".": list(candidate_identity)}
    candidate_file_identities: dict[str, list[int]] = {}
    if identity_callback is not None:
        identity_callback(
            {
                "staging_parent_identity": list(staging_parent_identity),
                "candidate_directory_identities": dict(candidate_directory_identities),
                "candidate_file_identities": dict(candidate_file_identities),
            }
        )
    directory_pins = _MaterializationDirectoryPins()
    posix_directories: _PosixMaterializationDirectories | None = None
    materialized = 0
    copied_bytes = 0
    published = False
    try:
        directory_pins.pin(staging_parent, staging_parent_identity)
        directory_pins.pin(candidate, candidate_identity)
        cache_root = Path(str(manifest["cache_root"]))
        cache_root_identity = _plain_directory_identity(cache_root, "cache materialization cache root")
        directory_pins.pin(cache_root, cache_root_identity)
        posix_directories = _PosixMaterializationDirectories(cache_root, candidate)
        for relative_text, row in sorted(expected.items()):
            source = _object_path(cache_root, str(row["object_sha256"]))
            source = _plain_file(source, cache_root)
            try:
                source_relative = source.relative_to(cache_root.resolve(strict=True))
            except ValueError as exc:
                raise CacheError(f"cache source escaped its verified root: {source}") from exc
            relative = _relative(relative_text)
            target = candidate / relative
            current = candidate
            for part in relative.parts[:-1]:
                _directory_identity_matches(candidate, candidate_identity, "cache materialization staging root")
                current /= part
                if not _lexists(current):
                    current.mkdir()
                if _is_indirect(current) or not current.is_dir():
                    raise CacheError(f"cache materialization parent is indirect or invalid: {current}")
                current_identity = _plain_directory_identity(current, "cache materialization nested parent")
                directory_pins.pin(current, current_identity)
                relative_directory = current.relative_to(candidate).as_posix()
                if candidate_directory_identities.get(relative_directory) != list(current_identity):
                    candidate_directory_identities[relative_directory] = list(current_identity)
                    if identity_callback is not None:
                        identity_callback(
                            {
                                "staging_parent_identity": list(staging_parent_identity),
                                "candidate_directory_identities": dict(candidate_directory_identities),
                                "candidate_file_identities": dict(candidate_file_identities),
                            }
                        )
            source_current = cache_root
            for source_part in source_relative.parts[:-1]:
                source_current /= source_part
                source_identity = _plain_directory_identity(source_current, "cache materialization source parent")
                directory_pins.pin(source_current, source_identity)
            _directory_identity_matches(candidate, candidate_identity, "cache materialization staging root")
            if _lexists(target):
                raise CacheError(f"cache materialization target already exists: {target}")
            digest = hashlib.sha256()
            copied = 0
            with contextlib.ExitStack() as opened:
                if posix_directories is None or os.name == "nt":
                    input_handle = opened.enter_context(_open_windows_plain_source(source))
                    output_handle = opened.enter_context(target.open("xb"))
                else:
                    input_handle = opened.enter_context(posix_directories.open_source(source_relative))
                    output_handle = opened.enter_context(posix_directories.open_target(relative))
                for block in iter(lambda: input_handle.read(1024 * 1024), b""):
                    copied += len(block)
                    if copied > int(row["bytes"]):
                        raise CacheError(f"cache object grew while materializing: {relative_text}")
                    digest.update(block)
                    output_handle.write(block)
                output_handle.flush()
                os.fsync(output_handle.fileno())
            if copied != int(row["bytes"]) or digest.hexdigest() != row["object_sha256"]:
                raise CacheError(f"cache object changed while materializing: {relative_text}")
            copied_identity = _plain_file_identity(target, "cache materialization completed file")
            candidate_file_identities[relative.as_posix()] = list(copied_identity)
            if identity_callback is not None:
                identity_callback(
                    {
                        "staging_parent_identity": list(staging_parent_identity),
                        "candidate_directory_identities": dict(candidate_directory_identities),
                        "candidate_file_identities": dict(candidate_file_identities),
                    }
                )
            _directory_identity_matches(candidate, candidate_identity, "cache materialization staging root")
            copied_bytes += copied
            materialized += 1
        if posix_directories is not None:
            posix_directories.sync_candidate()
        if not _materialization_tree_is_owned(
            candidate,
            identity=candidate_identity,
            allowed_files=allowed_files,
            require_complete=True,
            expected_files=expected,
        ):
            raise CacheError("cache materialization staging ownership changed before publication")
        _test_pause_point("cache-materialization-staged")
        if posix_directories is not None:
            posix_directories.close()
        directory_pins.close()
        _directory_identity_matches(destination.parent, parent_identity, "cache materialization parent")
        if _lexists(destination):
            raise CacheError(f"cache materialization destination was claimed concurrently: {destination}")
        _claim_directory_no_replace(
            candidate,
            destination,
            expected_source_identity=candidate_identity,
        )
        published = True
        _fsync_plain_directory(destination.parent, "cache materialization parent")
        _directory_identity_matches(destination, candidate_identity, "cache materialization destination")
        if not _materialization_tree_is_owned(
            destination,
            identity=candidate_identity,
            allowed_files=allowed_files,
            require_complete=True,
            expected_files=expected,
        ):
            raise CacheError("cache materialization destination changed during publication")
        _directory_identity_matches(staging_parent, staging_parent_identity, "cache materialization staging parent")
        if any(staging_parent.iterdir()):
            raise CacheError("cache materialization staging parent contains unknown entries")
        if not delete_plain_directory_if_exact(
            staging_parent,
            expected_identity=staging_parent_identity,
            quarantine_token=hashlib.sha256(str(staging_parent).encode("utf-8")).hexdigest(),
        ):
            raise CacheError("cache materialization staging parent changed during publication cleanup")
        _fsync_plain_directory(destination.parent, "cache materialization parent")
        directory_identities: dict[str, list[int]] = {
            ".": list(_plain_directory_identity(destination, "cache materialization destination"))
        }
        for current_raw, directories, _files in os.walk(destination, topdown=True, followlinks=False):
            current = Path(current_raw)
            for name in directories:
                child = current / name
                relative = child.relative_to(destination).as_posix()
                directory_identities[relative] = list(
                    _plain_directory_identity(child, "cache materialization directory")
                )
        return {
            "status": "materialized",
            "objects": materialized,
            "copied_bytes": copied_bytes,
            "cache_root": str(manifest["cache_root"]),
            "cache_id": str(manifest["cache_id"]),
            "manifest_digest": str(manifest["manifest_digest"]),
            "lock_digest": str(manifest["lock_digest"]),
            "directory_identities": directory_identities,
            "file_identities": dict(candidate_file_identities),
            "durability": (
                "file-fsync+directory-fsync+atomic-no-replace"
                if os.name != "nt"
                else "file-fsync+directory-pin+atomic-no-replace;directory-flush-unavailable"
            ),
        }
    except Exception:
        if posix_directories is not None:
            posix_directories.close()
        directory_pins.close()
        cleanup_root = destination if published else candidate
        _remove_owned_materialization_tree(
            cleanup_root,
            identity=candidate_identity,
            allowed_files=allowed_files,
            expected_files=expected,
            expected_directory_identities={
                key: (int(value[0]), int(value[1]))
                for key, value in candidate_directory_identities.items()
            },
            expected_file_identities={
                key: (int(value[0]), int(value[1]))
                for key, value in candidate_file_identities.items()
            },
        )
        if _lexists(staging_parent):
            try:
                _directory_identity_matches(
                    staging_parent,
                    staging_parent_identity,
                    "cache materialization staging parent",
                )
                if not any(staging_parent.iterdir()):
                    delete_plain_directory_if_exact(
                        staging_parent,
                        expected_identity=staging_parent_identity,
                        quarantine_token=hashlib.sha256(str(staging_parent).encode("utf-8")).hexdigest(),
                    )
            except (CacheError, OSError, json.JSONDecodeError):
                pass
        raise


@_cache_leased
def prune(cache_root: Path, lock: dict[str, Any], active_install_roots: Iterable[Path]) -> dict[str, Any]:
    manifest = load_and_verify(cache_root, lock)
    explicit_roots = [Path(os.path.abspath(root)) for root in active_install_roots]
    if not explicit_roots:
        return {
            "status": "protected-ambiguous-active",
            "removed_objects": 0,
            "reclaimed_bytes": 0,
            "active_reference": False,
            "unknown_files_preserved": True,
            "cleanup_warnings": ["cache prune requires an explicit complete active-install root inventory"],
        }
    active = False
    ambiguous_active = False
    locked_rows = _locked_rows(lock)
    expected_provider_ids = list(locked_rows)
    for install_root in explicit_roots:
        _assert_plain_existing_ancestry(install_root, "active install root")
        if _lexists(install_root) and (_is_indirect(install_root) or not install_root.is_dir()):
            ambiguous_active = True
            continue
        managed = Path(install_root) / ".wuyong-third-party"
        runtime = managed / "provider-runtime.json"
        receipt = managed / "provider-install-receipt.json"
        if not _lexists(runtime) and not _lexists(receipt):
            continue
        try:
            if (
                _is_indirect(runtime)
                or _is_indirect(receipt)
                or not runtime.is_file()
                or not receipt.is_file()
            ):
                ambiguous_active = True
                continue
            payload = json.loads(runtime.read_text(encoding="utf-8"))
            receipt_payload = json.loads(receipt.read_text(encoding="utf-8"))
        except Exception:
            ambiguous_active = True
            continue
        runtime_ids = [
            str(row.get("id") or "")
            for row in payload.get("providers") or []
            if isinstance(row, dict)
        ]
        receipt_ids = [
            str(row.get("id") or "")
            for row in receipt_payload.get("providers") or []
            if isinstance(row, dict)
        ]
        if payload.get("lock_digest") == manifest["lock_digest"] and (
            payload.get("schema_version") != "wuyong-provider-runtime/v1"
            or receipt_payload.get("schema_version") != "wuyong-provider-install-receipt/v1"
            or receipt_payload.get("status") != "success"
            # Canonical v1 receipts bind the lock through the matching runtime
            # and Provider rows; older optional top-level digests must agree.
            or (
                "lock_digest" in receipt_payload
                and receipt_payload["lock_digest"] != manifest["lock_digest"]
            )
            or not isinstance(payload.get("installation_id"), str)
            or payload.get("installation_id") != receipt_payload.get("installation_id")
            or runtime_ids != expected_provider_ids
            or runtime_ids != receipt_ids
            or len(runtime_ids) != len(set(runtime_ids))
            or payload.get("providers") != receipt_payload.get("providers")
            or any(
                isinstance(locked_rows[provider_id].get("version"), str)
                and (
                    next(row for row in payload["providers"] if row.get("id") == provider_id).get("active_version")
                    != locked_rows[provider_id]["version"]
                    or next(row for row in receipt_payload["providers"] if row.get("id") == provider_id).get("active_version")
                    != locked_rows[provider_id]["version"]
                )
                for provider_id in expected_provider_ids
            )
        ):
            ambiguous_active = True
            continue
        if payload.get("lock_digest") == manifest["lock_digest"]:
            active = True
            break
    if active or ambiguous_active:
        return {
            "status": "protected-active" if active else "protected-ambiguous-active",
            "removed_objects": 0,
            "reclaimed_bytes": 0,
            "active_reference": active,
            "unknown_files_preserved": True,
            "cleanup_warnings": (
                [] if active else ["an explicit active install root had an incomplete managed identity"]
            ),
        }

    cache_owner = _cache_owner(cache_root, create=False)
    cache_owner = _reconcile_manifest_publish_intent(cache_root, cache_owner)
    cache_owner = _reconcile_prepared_prune_intent(cache_root, cache_owner, manifest)
    intent_rows = cache_owner.get("prune_intents") or []
    if not intent_rows:
        return {
            "status": "preserved-retired" if manifest["retired_index"] else "pruned",
            "removed_objects": 0,
            "reclaimed_bytes": 0,
            "active_reference": False,
            "unknown_files_preserved": True,
            "cleanup_warnings": (
                ["retired objects have no prepare-time prune intent"]
                if manifest["retired_index"]
                else []
            ),
        }
    if len(intent_rows) != 1 or not isinstance(intent_rows[0], dict):
        raise CacheError("controlled cache prune intent owner is ambiguous")
    intent_owner = intent_rows[0]
    intent_path = cache_root / PRUNE_INTENT_NAME
    if not _lexists(intent_path):
        if manifest.get("manifest_digest") != intent_owner.get("to_manifest_digest"):
            raise CacheError("controlled cache prune intent disappeared before its manifest commit")
        updated_owner = _owner_after_prune(cache_owner, intent_owner)
        _atomic_json(cache_root / CACHE_OWNER_NAME, updated_owner)
        return {
            "status": "pruned",
            "removed_objects": 0,
            "reclaimed_bytes": 0,
            "active_reference": False,
            "unknown_files_preserved": True,
            "cleanup_warnings": [],
        }
    intent_identity = intent_owner.get("file_identity")
    if (
        intent_owner.get("path") != PRUNE_INTENT_NAME
        or intent_owner.get("state") != "ready"
        or not isinstance(intent_identity, dict)
        or regular_file_cleanup_identity(_plain_file(intent_path, cache_root)) != intent_identity
    ):
        raise CacheError("controlled cache prune intent file identity changed")
    try:
        intent = json.loads(intent_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise CacheError(f"controlled cache prune intent is malformed: {exc}") from exc
    if (
        not isinstance(intent, dict)
        or intent.get("schema_version") != "wuyong-provider-cache-prune-intent/v1"
        or intent.get("cache_id") != cache_owner.get("cache_id")
        or intent.get("lock_digest") != manifest.get("lock_digest")
        or intent.get("intent_digest")
        != _canonical_digest({key: value for key, value in intent.items() if key != "intent_digest"})
        or intent_owner.get("intent_digest") != intent.get("intent_digest")
        or intent_owner.get("from_manifest_digest") != intent.get("from_manifest_digest")
        or intent_owner.get("to_manifest_digest") != intent.get("to_manifest_digest")
        or intent_owner.get("intent_payload") != intent
    ):
        raise CacheError("controlled cache prune intent identity cannot be proven")
    current_digest = manifest.get("manifest_digest")
    if current_digest == intent.get("from_manifest_digest"):
        active_retired = {
            str(row.get("object_sha256") or ""): row
            for row in manifest.get("retired_objects") or []
            if isinstance(row, dict)
        }
        intended_retired = intent.get("retired_objects")
        if (
            not isinstance(intended_retired, list)
            or any(
                active_retired.get(str(row.get("object_sha256") or "")) != row
                for row in intended_retired
                if isinstance(row, dict)
            )
            or any(not isinstance(row, dict) for row in intended_retired)
        ):
            raise CacheError("controlled cache retired rows differ from their prepare-time intent")
        intended_digests = {str(row["object_sha256"]) for row in intended_retired}
        pruned_manifest = _without_retired_objects(manifest, intended_digests)
        if pruned_manifest.get("manifest_digest") != intent.get("to_manifest_digest"):
            raise CacheError("controlled cache prune target manifest digest changed")
        pending_manifest = cache_owner.get("manifest_publish_intent")
        prepared_at = pending_manifest["prepared_at"] if isinstance(pending_manifest, dict) else _utc_now()
        cache_owner = _prepare_manifest_generation(cache_root, cache_owner, pruned_manifest, prepared_at=prepared_at)
        _test_pause_point("cache-prune-manifest-intent-prepared")
        pruned_manifest_identity = _atomic_json(cache_root / MANIFEST_NAME, pruned_manifest)
        _test_pause_point("cache-prune-manifest-slot-published")
        cache_owner = _record_manifest_generation(
            cache_root,
            cache_owner,
            pruned_manifest,
            pruned_manifest_identity,
        )
        _test_pause_point("cache-prune-manifest-published")
    elif current_digest != intent.get("to_manifest_digest"):
        raise CacheError("controlled cache prune intent does not bind the active manifest generation")

    removed: list[str] = []
    reclaimed = 0
    for row in intent.get("retired_objects") or []:
        if not isinstance(row, dict):
            raise CacheError("controlled cache prune object row is malformed")
        digest = str(row.get("object_sha256") or "")
        size = int(row.get("bytes", -1))
        if not re.fullmatch(r"[0-9a-f]{64}", digest) or size < 0:
            raise CacheError("controlled cache prune object identity is malformed")
        object_path = _object_path(cache_root, digest)
        sidecar_path = _object_owner_path(cache_root, digest)
        object_identity = row.get("object_cleanup_identity")
        sidecar_identity = row.get("sidecar_cleanup_identity")
        if not isinstance(object_identity, dict) or not isinstance(sidecar_identity, dict):
            raise CacheError("controlled cache prune object lacks prepare-time cleanup identity")
        existed = _lexists(object_path)

        def finish_exact_file_cleanup(candidate: Path, identity: dict[str, Any]) -> bool:
            expected_sha256 = str(identity.get("sha256") or "")
            quarantine = candidate.with_name(_deletion_quarantine_name(candidate, expected_sha256))
            # Once the to-manifest generation is durably active, absence of
            # both the original name and its deterministic quarantine means a
            # prior prune process completed this exact unlink.  A replacement
            # at either name is still verified and rejected below.
            if not _lexists(candidate) and not _lexists(quarantine):
                return True
            return delete_regular_file_if_exact(
                candidate,
                expected_bytes=int(identity.get("bytes", -1)),
                expected_sha256=expected_sha256,
                expected_identity=(int(identity.get("device", -1)), int(identity.get("inode", -1))),
            )

        if not finish_exact_file_cleanup(object_path, object_identity):
            raise CacheError(f"retired cache object changed before exact cleanup: {digest}")
        if not finish_exact_file_cleanup(sidecar_path, sidecar_identity):
            raise CacheError(f"retired cache object owner changed before exact cleanup: {digest}")
        if existed:
            removed.append(digest)
            reclaimed += size
        _test_pause_point("cache-prune-object-removed")
    if not delete_regular_file_if_exact(
        intent_path,
        expected_bytes=int(intent_identity.get("bytes", -1)),
        expected_sha256=str(intent_identity.get("sha256") or ""),
        expected_identity=(int(intent_identity.get("device", -1)), int(intent_identity.get("inode", -1))),
    ):
        raise CacheError("controlled cache prune intent changed before exact cleanup")
    updated_owner = _owner_after_prune(cache_owner, intent_owner)
    _atomic_json(cache_root / CACHE_OWNER_NAME, updated_owner)
    return {
        "status": "pruned",
        "removed_objects": len(removed),
        "reclaimed_bytes": reclaimed,
        "active_reference": False,
        "unknown_files_preserved": True,
        "cleanup_warnings": [],
    }
