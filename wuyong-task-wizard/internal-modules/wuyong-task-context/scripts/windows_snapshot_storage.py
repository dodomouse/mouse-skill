#!/usr/bin/env python3
"""Windows handle-based primitives for the canonical task snapshot store.

The public snapshot engine keeps its policy, schema, CAS, and validation logic
platform-neutral.  This module supplies the Windows equivalent of its POSIX
``dir_fd`` boundary:

* every descendant is opened relative to an already verified directory handle
  through ``NtCreateFile``;
* reparse points are opened, identified, and rejected instead of followed;
* directory handles deny delete sharing so verified ancestors cannot be
  renamed or swapped while an operation is in progress;
* cross-process operations are serialized by namespaced Windows mutexes; and
* replacement and deletion are issued by handle with a verified parent handle.

Only the Python standard library and Windows system APIs are used.
"""

from __future__ import annotations

import ctypes
import hashlib
import os
import stat
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import msvcrt


if os.name != "nt":  # pragma: no cover - imported only by the Windows adapter.
    raise ImportError("windows_snapshot_storage is available only on Windows")


FILE_LIST_DIRECTORY = 0x0001
FILE_READ_DATA = 0x0001
FILE_WRITE_DATA = 0x0002
FILE_ADD_FILE = 0x0002
FILE_APPEND_DATA = 0x0004
FILE_ADD_SUBDIRECTORY = 0x0004
FILE_TRAVERSE = 0x0020
FILE_DELETE_CHILD = 0x0040
FILE_READ_ATTRIBUTES = 0x0080
DELETE = 0x00010000
SYNCHRONIZE = 0x00100000
GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000

FILE_SHARE_READ = 0x00000001
FILE_SHARE_WRITE = 0x00000002
FILE_SHARE_DELETE = 0x00000004

FILE_OPEN = 0x00000001
FILE_CREATE = 0x00000002

FILE_DIRECTORY_FILE = 0x00000001
FILE_SYNCHRONOUS_IO_NONALERT = 0x00000020
FILE_NON_DIRECTORY_FILE = 0x00000040
FILE_OPEN_FOR_BACKUP_INTENT = 0x00004000
FILE_OPEN_REPARSE_POINT = 0x00200000

FILE_ATTRIBUTE_NORMAL = 0x00000080
FILE_ATTRIBUTE_REPARSE_POINT = 0x00000400

FILE_FLAG_BACKUP_SEMANTICS = 0x02000000
FILE_FLAG_OPEN_REPARSE_POINT = 0x00200000
OPEN_EXISTING = 3

FILE_BASIC_INFO_CLASS = 0
FILE_STANDARD_INFO_CLASS = 1
FILE_ATTRIBUTE_TAG_INFO_CLASS = 9
FILE_ID_INFO_CLASS = 18
FILE_DISPOSITION_INFO_CLASS = 4
FILE_DISPOSITION_INFO_EX_CLASS = 21

FILE_DISPOSITION_FLAG_DELETE = 0x00000001
FILE_DISPOSITION_FLAG_POSIX_SEMANTICS = 0x00000002
FILE_DISPOSITION_FLAG_IGNORE_READONLY_ATTRIBUTE = 0x00000010

INFINITE = 0xFFFFFFFF
WAIT_OBJECT_0 = 0
WAIT_ABANDONED = 0x00000080
FILE_DIRECTORY_INFORMATION_CLASS = 1
FILE_RENAME_INFORMATION_CLASS = 10
STATUS_NO_MORE_FILES = 0x80000006

ERROR_FILE_NOT_FOUND = 2
ERROR_PATH_NOT_FOUND = 3
ERROR_INVALID_FUNCTION = 1
ERROR_ALREADY_EXISTS = 183
ERROR_INVALID_PARAMETER = 87

INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value


class UNICODE_STRING(ctypes.Structure):
    _fields_ = [
        ("Length", wintypes.USHORT),
        ("MaximumLength", wintypes.USHORT),
        ("Buffer", wintypes.LPWSTR),
    ]


class OBJECT_ATTRIBUTES(ctypes.Structure):
    _fields_ = [
        ("Length", wintypes.ULONG),
        ("RootDirectory", wintypes.HANDLE),
        ("ObjectName", ctypes.POINTER(UNICODE_STRING)),
        ("Attributes", wintypes.ULONG),
        ("SecurityDescriptor", wintypes.LPVOID),
        ("SecurityQualityOfService", wintypes.LPVOID),
    ]


class IO_STATUS_BLOCK(ctypes.Structure):
    _fields_ = [
        ("Status", ctypes.c_void_p),
        ("Information", ctypes.c_size_t),
    ]


class FILE_BASIC_INFO(ctypes.Structure):
    _fields_ = [
        ("CreationTime", ctypes.c_longlong),
        ("LastAccessTime", ctypes.c_longlong),
        ("LastWriteTime", ctypes.c_longlong),
        ("ChangeTime", ctypes.c_longlong),
        ("FileAttributes", wintypes.DWORD),
    ]


class FILE_STANDARD_INFO(ctypes.Structure):
    _fields_ = [
        ("AllocationSize", ctypes.c_longlong),
        ("EndOfFile", ctypes.c_longlong),
        ("NumberOfLinks", wintypes.DWORD),
        ("DeletePending", wintypes.BOOLEAN),
        ("Directory", wintypes.BOOLEAN),
    ]


class FILE_ATTRIBUTE_TAG_INFO(ctypes.Structure):
    _fields_ = [
        ("FileAttributes", wintypes.DWORD),
        ("ReparseTag", wintypes.DWORD),
    ]


class FILE_ID_128(ctypes.Structure):
    _fields_ = [("Identifier", ctypes.c_ubyte * 16)]


class FILE_ID_INFO(ctypes.Structure):
    _fields_ = [
        ("VolumeSerialNumber", ctypes.c_ulonglong),
        ("FileId", FILE_ID_128),
    ]


class BY_HANDLE_FILE_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("FileAttributes", wintypes.DWORD),
        ("CreationTime", wintypes.FILETIME),
        ("LastAccessTime", wintypes.FILETIME),
        ("LastWriteTime", wintypes.FILETIME),
        ("VolumeSerialNumber", wintypes.DWORD),
        ("FileSizeHigh", wintypes.DWORD),
        ("FileSizeLow", wintypes.DWORD),
        ("NumberOfLinks", wintypes.DWORD),
        ("FileIndexHigh", wintypes.DWORD),
        ("FileIndexLow", wintypes.DWORD),
    ]


class OVERLAPPED(ctypes.Structure):
    _fields_ = [
        ("Internal", ctypes.c_size_t),
        ("InternalHigh", ctypes.c_size_t),
        ("Offset", wintypes.DWORD),
        ("OffsetHigh", wintypes.DWORD),
        ("hEvent", wintypes.HANDLE),
    ]


class FILE_RENAME_INFORMATION_HEADER(ctypes.Structure):
    _fields_ = [
        ("ReplaceIfExists", wintypes.BOOLEAN),
        ("RootDirectory", wintypes.HANDLE),
        ("FileNameLength", wintypes.DWORD),
        ("FileName", wintypes.WCHAR * 1),
    ]


class FILE_DIRECTORY_INFORMATION_HEADER(ctypes.Structure):
    _fields_ = [
        ("NextEntryOffset", wintypes.ULONG),
        ("FileIndex", wintypes.ULONG),
        ("CreationTime", ctypes.c_longlong),
        ("LastAccessTime", ctypes.c_longlong),
        ("LastWriteTime", ctypes.c_longlong),
        ("ChangeTime", ctypes.c_longlong),
        ("EndOfFile", ctypes.c_longlong),
        ("AllocationSize", ctypes.c_longlong),
        ("FileAttributes", wintypes.ULONG),
        ("FileNameLength", wintypes.ULONG),
        ("FileName", wintypes.WCHAR * 1),
    ]


class FILE_DISPOSITION_INFO(ctypes.Structure):
    _fields_ = [("DeleteFile", wintypes.BOOLEAN)]


class FILE_DISPOSITION_INFO_EX(ctypes.Structure):
    _fields_ = [("Flags", wintypes.DWORD)]


@dataclass(frozen=True)
class FileStat:
    st_dev: int
    st_ino: int
    st_mode: int
    st_size: int
    st_mtime_ns: int
    st_ctime_ns: int


@dataclass
class DirectoryHandle:
    raw: int
    path: Path


@dataclass
class MutexHandle:
    raw: int


kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
ntdll = ctypes.WinDLL("ntdll")

kernel32.CreateFileW.argtypes = [
    wintypes.LPCWSTR,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.LPVOID,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.HANDLE,
]
kernel32.CreateFileW.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL
kernel32.GetFileInformationByHandleEx.argtypes = [
    wintypes.HANDLE,
    ctypes.c_int,
    wintypes.LPVOID,
    wintypes.DWORD,
]
kernel32.GetFileInformationByHandleEx.restype = wintypes.BOOL
kernel32.GetFileInformationByHandle.argtypes = [
    wintypes.HANDLE,
    ctypes.POINTER(BY_HANDLE_FILE_INFORMATION),
]
kernel32.GetFileInformationByHandle.restype = wintypes.BOOL
kernel32.FlushFileBuffers.argtypes = [wintypes.HANDLE]
kernel32.FlushFileBuffers.restype = wintypes.BOOL
kernel32.DuplicateHandle.argtypes = [
    wintypes.HANDLE,
    wintypes.HANDLE,
    wintypes.HANDLE,
    ctypes.POINTER(wintypes.HANDLE),
    wintypes.DWORD,
    wintypes.BOOL,
    wintypes.DWORD,
]
kernel32.DuplicateHandle.restype = wintypes.BOOL
kernel32.GetCurrentProcess.restype = wintypes.HANDLE
kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.CreateMutexW.restype = wintypes.HANDLE
kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
kernel32.WaitForSingleObject.restype = wintypes.DWORD
kernel32.ReleaseMutex.argtypes = [wintypes.HANDLE]
kernel32.ReleaseMutex.restype = wintypes.BOOL
kernel32.SetFileInformationByHandle.argtypes = [
    wintypes.HANDLE,
    ctypes.c_int,
    wintypes.LPVOID,
    wintypes.DWORD,
]
kernel32.SetFileInformationByHandle.restype = wintypes.BOOL

ntdll.NtCreateFile.argtypes = [
    ctypes.POINTER(wintypes.HANDLE),
    wintypes.DWORD,
    ctypes.POINTER(OBJECT_ATTRIBUTES),
    ctypes.POINTER(IO_STATUS_BLOCK),
    ctypes.c_void_p,
    wintypes.ULONG,
    wintypes.ULONG,
    wintypes.ULONG,
    wintypes.ULONG,
    ctypes.c_void_p,
    wintypes.ULONG,
]
ntdll.NtCreateFile.restype = ctypes.c_long
ntdll.NtQueryDirectoryFile.argtypes = [
    wintypes.HANDLE,
    wintypes.HANDLE,
    ctypes.c_void_p,
    ctypes.c_void_p,
    ctypes.POINTER(IO_STATUS_BLOCK),
    ctypes.c_void_p,
    wintypes.ULONG,
    ctypes.c_int,
    wintypes.BOOLEAN,
    ctypes.c_void_p,
    wintypes.BOOLEAN,
]
ntdll.NtQueryDirectoryFile.restype = ctypes.c_long
ntdll.NtSetInformationFile.argtypes = [
    wintypes.HANDLE,
    ctypes.POINTER(IO_STATUS_BLOCK),
    ctypes.c_void_p,
    wintypes.ULONG,
    ctypes.c_int,
]
ntdll.NtSetInformationFile.restype = ctypes.c_long
ntdll.RtlNtStatusToDosError.argtypes = [ctypes.c_long]
ntdll.RtlNtStatusToDosError.restype = wintypes.ULONG


def _raw(value: object) -> int:
    if isinstance(value, int):
        return value
    raw = ctypes.cast(value, ctypes.c_void_p).value
    if raw is None:
        raise OSError("invalid null Windows handle")
    return int(raw)


def _raise_last_error(message: str) -> None:
    code = ctypes.get_last_error()
    if code in {ERROR_FILE_NOT_FOUND, ERROR_PATH_NOT_FOUND}:
        raise FileNotFoundError(code, message)
    if code == ERROR_ALREADY_EXISTS:
        raise FileExistsError(code, message)
    raise OSError(code, f"{message}: {ctypes.FormatError(code).strip()}")


def _raise_ntstatus(status: int, message: str) -> None:
    code = int(ntdll.RtlNtStatusToDosError(status))
    if code in {ERROR_FILE_NOT_FOUND, ERROR_PATH_NOT_FOUND}:
        raise FileNotFoundError(code, message)
    if code == ERROR_ALREADY_EXISTS:
        raise FileExistsError(code, message)
    raise OSError(code, f"{message}: {ctypes.FormatError(code).strip()}")


def _extended_path(path: Path) -> str:
    value = str(path)
    if value.startswith("\\\\?\\"):
        return value
    if value.startswith("\\\\"):
        return "\\\\?\\UNC\\" + value[2:]
    return "\\\\?\\" + value


def _unicode_string(value: str) -> tuple[UNICODE_STRING, ctypes.Array[ctypes.c_wchar]]:
    if not value or "\x00" in value or "\\" in value or "/" in value:
        raise ValueError("relative Windows storage names must be one safe component")
    buffer = ctypes.create_unicode_buffer(value)
    encoded_length = len(value.encode("utf-16-le"))
    return (
        UNICODE_STRING(
            Length=encoded_length,
            MaximumLength=encoded_length + 2,
            Buffer=ctypes.cast(buffer, wintypes.LPWSTR),
        ),
        buffer,
    )


def _nt_open(
    parent: DirectoryHandle,
    name: str,
    *,
    desired_access: int,
    share_access: int,
    disposition: int,
    options: int,
) -> tuple[int, int]:
    unicode_name, keepalive = _unicode_string(name)
    attributes = OBJECT_ATTRIBUTES(
        Length=ctypes.sizeof(OBJECT_ATTRIBUTES),
        RootDirectory=wintypes.HANDLE(parent.raw),
        ObjectName=ctypes.pointer(unicode_name),
        Attributes=0,
        SecurityDescriptor=None,
        SecurityQualityOfService=None,
    )
    io_status = IO_STATUS_BLOCK()
    result = wintypes.HANDLE()
    status = int(
        ntdll.NtCreateFile(
            ctypes.byref(result),
            desired_access,
            ctypes.byref(attributes),
            ctypes.byref(io_status),
            None,
            FILE_ATTRIBUTE_NORMAL,
            share_access,
            disposition,
            options,
            None,
            0,
        )
    )
    del keepalive
    if status < 0:
        _raise_ntstatus(status, f"cannot open anchored Windows storage entry {name}")
    return _raw(result), int(io_status.Information)


def _query(handle: int, info_class: int, value: ctypes.Structure) -> None:
    if not kernel32.GetFileInformationByHandleEx(
        wintypes.HANDLE(handle),
        info_class,
        ctypes.byref(value),
        ctypes.sizeof(value),
    ):
        _raise_last_error("cannot query Windows file identity")


def stat_handle(handle: int) -> FileStat:
    basic = FILE_BASIC_INFO()
    standard = FILE_STANDARD_INFO()
    tags = FILE_ATTRIBUTE_TAG_INFO()
    _query(handle, FILE_BASIC_INFO_CLASS, basic)
    _query(handle, FILE_STANDARD_INFO_CLASS, standard)
    _query(handle, FILE_ATTRIBUTE_TAG_INFO_CLASS, tags)

    volume: int
    inode: int
    identity = FILE_ID_INFO()
    if kernel32.GetFileInformationByHandleEx(
        wintypes.HANDLE(handle),
        FILE_ID_INFO_CLASS,
        ctypes.byref(identity),
        ctypes.sizeof(identity),
    ):
        volume = int(identity.VolumeSerialNumber)
        inode = int.from_bytes(bytes(identity.FileId.Identifier), "little")
    else:
        fallback = BY_HANDLE_FILE_INFORMATION()
        if not kernel32.GetFileInformationByHandle(
            wintypes.HANDLE(handle), ctypes.byref(fallback)
        ):
            _raise_last_error("cannot query fallback Windows file identity")
        volume = int(fallback.VolumeSerialNumber)
        inode = (int(fallback.FileIndexHigh) << 32) | int(fallback.FileIndexLow)

    if tags.FileAttributes & FILE_ATTRIBUTE_REPARSE_POINT:
        mode = stat.S_IFLNK | 0o777
    elif standard.Directory:
        mode = stat.S_IFDIR | 0o700
    else:
        mode = stat.S_IFREG | 0o600
    return FileStat(
        st_dev=volume,
        st_ino=inode,
        st_mode=mode,
        st_size=int(standard.EndOfFile),
        st_mtime_ns=int(basic.LastWriteTime) * 100,
        st_ctime_ns=int(basic.ChangeTime) * 100,
    )


def _validate_directory(handle: int, label: str) -> FileStat:
    item = stat_handle(handle)
    if stat.S_ISLNK(item.st_mode):
        raise OSError(f"{label} is a reparse point")
    if not stat.S_ISDIR(item.st_mode):
        raise OSError(f"{label} is not a directory")
    return item


def _directory_access(
    *,
    create_children: bool = False,
    create_files: bool = False,
) -> int:
    access = FILE_LIST_DIRECTORY | FILE_TRAVERSE | FILE_READ_ATTRIBUTES | SYNCHRONIZE
    if create_children:
        access |= FILE_ADD_SUBDIRECTORY
    if create_files:
        access |= FILE_ADD_FILE
    return access


def open_root(
    path: Path, *, create_children: bool = False, create_files: bool = False
) -> tuple[DirectoryHandle, FileStat]:
    raw = kernel32.CreateFileW(
        _extended_path(path),
        _directory_access(
            create_children=create_children,
            create_files=create_files,
        ),
        FILE_SHARE_READ | FILE_SHARE_WRITE,
        None,
        OPEN_EXISTING,
        FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT,
        None,
    )
    raw_value = _raw(raw)
    if raw_value == INVALID_HANDLE_VALUE:
        _raise_last_error("cannot open Windows implementation_root without following reparse points")
    try:
        item = _validate_directory(raw_value, "implementation_root")
        return DirectoryHandle(raw=raw_value, path=path), item
    except BaseException:
        close_directory(DirectoryHandle(raw=raw_value, path=path))
        raise


def open_child_directory(
    parent: DirectoryHandle,
    name: str,
    *,
    create: bool,
    create_children: bool = False,
    create_files: bool = False,
) -> tuple[DirectoryHandle | None, bool]:
    access = _directory_access(
        create_children=create_children,
        create_files=create_files,
    )
    options = (
        FILE_DIRECTORY_FILE
        | FILE_SYNCHRONOUS_IO_NONALERT
        | FILE_OPEN_FOR_BACKUP_INTENT
        | FILE_OPEN_REPARSE_POINT
    )
    created = False
    try:
        raw, _ = _nt_open(
            parent,
            name,
            desired_access=access,
            share_access=FILE_SHARE_READ | FILE_SHARE_WRITE,
            disposition=FILE_OPEN,
            options=options,
        )
    except FileNotFoundError:
        if not create:
            return None, False
        try:
            raw, _ = _nt_open(
                parent,
                name,
                desired_access=access,
                share_access=FILE_SHARE_READ | FILE_SHARE_WRITE,
                disposition=FILE_CREATE,
                options=options,
            )
            created = True
        except FileExistsError:
            raw, _ = _nt_open(
                parent,
                name,
                desired_access=access,
                share_access=FILE_SHARE_READ | FILE_SHARE_WRITE,
                disposition=FILE_OPEN,
                options=options,
            )
    handle = DirectoryHandle(raw=raw, path=parent.path / name)
    try:
        _validate_directory(raw, name)
        return handle, created
    except BaseException:
        close_directory(handle)
        raise


def duplicate_directory(handle: DirectoryHandle) -> DirectoryHandle:
    current = kernel32.GetCurrentProcess()
    duplicate = wintypes.HANDLE()
    if not kernel32.DuplicateHandle(
        current,
        wintypes.HANDLE(handle.raw),
        current,
        ctypes.byref(duplicate),
        0,
        False,
        0x00000002,  # DUPLICATE_SAME_ACCESS
    ):
        _raise_last_error("cannot duplicate Windows directory handle")
    return DirectoryHandle(raw=_raw(duplicate), path=handle.path)


def close_directory(handle: DirectoryHandle) -> None:
    if handle.raw and not kernel32.CloseHandle(wintypes.HANDLE(handle.raw)):
        _raise_last_error("cannot close Windows directory handle")
    handle.raw = 0


def stat_directory(handle: DirectoryHandle) -> FileStat:
    return stat_handle(handle.raw)


def stat_child(parent: DirectoryHandle, name: str) -> FileStat:
    raw, _ = _nt_open(
        parent,
        name,
        desired_access=FILE_READ_ATTRIBUTES | SYNCHRONIZE,
        share_access=FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
        disposition=FILE_OPEN,
        options=(
            FILE_SYNCHRONOUS_IO_NONALERT
            | FILE_OPEN_FOR_BACKUP_INTENT
            | FILE_OPEN_REPARSE_POINT
        ),
    )
    try:
        return stat_handle(raw)
    finally:
        kernel32.CloseHandle(wintypes.HANDLE(raw))


def open_regular_read(parent: DirectoryHandle, name: str) -> int:
    raw, _ = _nt_open(
        parent,
        name,
        desired_access=FILE_READ_DATA | FILE_READ_ATTRIBUTES | SYNCHRONIZE,
        share_access=FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
        disposition=FILE_OPEN,
        options=(
            FILE_NON_DIRECTORY_FILE
            | FILE_SYNCHRONOUS_IO_NONALERT
            | FILE_OPEN_REPARSE_POINT
        ),
    )
    try:
        item = stat_handle(raw)
        if not stat.S_ISREG(item.st_mode):
            raise OSError(f"{name} is not a regular non-reparse file")
        return msvcrt.open_osfhandle(raw, os.O_RDONLY | os.O_BINARY)
    except BaseException:
        kernel32.CloseHandle(wintypes.HANDLE(raw))
        raise


def create_regular_temp(parent: DirectoryHandle, name: str) -> int:
    raw, _ = _nt_open(
        parent,
        name,
        desired_access=GENERIC_READ | GENERIC_WRITE | DELETE | SYNCHRONIZE,
        share_access=FILE_SHARE_READ,
        disposition=FILE_CREATE,
        options=(
            FILE_NON_DIRECTORY_FILE
            | FILE_SYNCHRONOUS_IO_NONALERT
            | FILE_OPEN_REPARSE_POINT
        ),
    )
    try:
        item = stat_handle(raw)
        if not stat.S_ISREG(item.st_mode):
            raise OSError("new snapshot temporary is not a regular file")
        return msvcrt.open_osfhandle(raw, os.O_RDWR | os.O_BINARY)
    except BaseException:
        kernel32.CloseHandle(wintypes.HANDLE(raw))
        raise


def stat_fd(descriptor: int) -> FileStat:
    raw = int(msvcrt.get_osfhandle(descriptor))
    if raw == -1:
        raise OSError("invalid Windows CRT file descriptor")
    return stat_handle(raw)


def list_directory(handle: DirectoryHandle) -> list[str]:
    names: list[str] = []
    restart = True
    name_offset = FILE_DIRECTORY_INFORMATION_HEADER.FileName.offset
    while True:
        buffer = ctypes.create_string_buffer(64 * 1024)
        io_status = IO_STATUS_BLOCK()
        status = int(
            ntdll.NtQueryDirectoryFile(
                wintypes.HANDLE(handle.raw),
                None,
                None,
                None,
                ctypes.byref(io_status),
                buffer,
                len(buffer),
                FILE_DIRECTORY_INFORMATION_CLASS,
                False,
                None,
                restart,
            )
        )
        restart = False
        if status & 0xFFFFFFFF == STATUS_NO_MORE_FILES:
            break
        if status < 0:
            _raise_ntstatus(status, "cannot enumerate anchored Windows directory")
        used = int(io_status.Information)
        offset = 0
        while offset < used:
            header = FILE_DIRECTORY_INFORMATION_HEADER.from_buffer(buffer, offset)
            length = int(header.FileNameLength)
            if length % 2 or name_offset + length > used - offset:
                raise OSError("invalid Windows directory enumeration record")
            raw_name = buffer.raw[
                offset + name_offset : offset + name_offset + length
            ]
            name = raw_name.decode("utf-16-le")
            if name not in {".", ".."}:
                names.append(name)
            next_offset = int(header.NextEntryOffset)
            if next_offset == 0:
                break
            if next_offset < name_offset or offset + next_offset > used:
                raise OSError("invalid Windows directory enumeration offset")
            offset += next_offset
    return names


def flush_directory(handle: DirectoryHandle) -> None:
    if kernel32.FlushFileBuffers(wintypes.HANDLE(handle.raw)):
        return
    _raise_last_error("Windows directory metadata flush failed")


def acquire_mutex(key_parts: Iterable[object]) -> MutexHandle:
    material = "\0".join(str(part) for part in key_parts).encode("utf-8")
    name = "Local\\WuyongCanonicalSnapshot-" + hashlib.sha256(material).hexdigest()
    raw = kernel32.CreateMutexW(None, False, name)
    raw_value = _raw(raw)
    if not raw_value:
        _raise_last_error("cannot create Windows snapshot mutex")
    wait = int(kernel32.WaitForSingleObject(wintypes.HANDLE(raw_value), INFINITE))
    if wait not in {WAIT_OBJECT_0, WAIT_ABANDONED}:
        kernel32.CloseHandle(wintypes.HANDLE(raw_value))
        raise OSError(f"cannot acquire Windows snapshot mutex: wait status {wait}")
    return MutexHandle(raw=raw_value)


def release_mutex(handle: MutexHandle) -> None:
    try:
        if handle.raw and not kernel32.ReleaseMutex(wintypes.HANDLE(handle.raw)):
            _raise_last_error("cannot release Windows snapshot mutex")
    finally:
        if handle.raw:
            kernel32.CloseHandle(wintypes.HANDLE(handle.raw))
            handle.raw = 0


def _open_delete_handle(parent: DirectoryHandle, name: str) -> int:
    raw, _ = _nt_open(
        parent,
        name,
        desired_access=DELETE | FILE_READ_ATTRIBUTES | SYNCHRONIZE,
        share_access=FILE_SHARE_READ | FILE_SHARE_WRITE,
        disposition=FILE_OPEN,
        options=(
            FILE_NON_DIRECTORY_FILE
            | FILE_SYNCHRONOUS_IO_NONALERT
            | FILE_OPEN_REPARSE_POINT
        ),
    )
    try:
        item = stat_handle(raw)
        if not stat.S_ISREG(item.st_mode):
            raise OSError(f"{name} is not a regular non-reparse file")
        return raw
    except BaseException:
        kernel32.CloseHandle(wintypes.HANDLE(raw))
        raise


def unlink_child(parent: DirectoryHandle, name: str) -> None:
    raw = _open_delete_handle(parent, name)
    try:
        extended = FILE_DISPOSITION_INFO_EX(
            Flags=(
                FILE_DISPOSITION_FLAG_DELETE
                | FILE_DISPOSITION_FLAG_POSIX_SEMANTICS
                | FILE_DISPOSITION_FLAG_IGNORE_READONLY_ATTRIBUTE
            )
        )
        if kernel32.SetFileInformationByHandle(
            wintypes.HANDLE(raw),
            FILE_DISPOSITION_INFO_EX_CLASS,
            ctypes.byref(extended),
            ctypes.sizeof(extended),
        ):
            return
        code = ctypes.get_last_error()
        if code not in {ERROR_INVALID_PARAMETER, ERROR_INVALID_FUNCTION}:
            _raise_last_error(f"cannot delete anchored Windows entry {name}")
        legacy = FILE_DISPOSITION_INFO(DeleteFile=True)
        if not kernel32.SetFileInformationByHandle(
            wintypes.HANDLE(raw),
            FILE_DISPOSITION_INFO_CLASS,
            ctypes.byref(legacy),
            ctypes.sizeof(legacy),
        ):
            _raise_last_error(f"cannot delete anchored Windows entry {name}")
    finally:
        kernel32.CloseHandle(wintypes.HANDLE(raw))


def replace_child(parent: DirectoryHandle, source: str, target: str) -> None:
    raw = _open_delete_handle(parent, source)
    try:
        target_bytes = target.encode("utf-16-le")
        name_offset = FILE_RENAME_INFORMATION_HEADER.FileName.offset
        # Keep an explicit UTF-16 terminator even though FileNameLength excludes
        # it. Some Windows file-system drivers inspect the variable tail as a
        # string after validating the counted name.
        buffer = ctypes.create_string_buffer(name_offset + len(target_bytes) + 2)
        header = ctypes.cast(
            buffer, ctypes.POINTER(FILE_RENAME_INFORMATION_HEADER)
        ).contents
        header.ReplaceIfExists = True
        header.RootDirectory = wintypes.HANDLE(parent.raw)
        header.FileNameLength = len(target_bytes)
        ctypes.memmove(
            ctypes.addressof(buffer) + name_offset,
            target_bytes,
            len(target_bytes),
        )
        io_status = IO_STATUS_BLOCK()
        status = int(
            ntdll.NtSetInformationFile(
                wintypes.HANDLE(raw),
                ctypes.byref(io_status),
                buffer,
                len(buffer),
                FILE_RENAME_INFORMATION_CLASS,
            )
        )
        if status < 0:
            _raise_ntstatus(
                status, "cannot atomically replace the anchored Windows snapshot"
            )
    finally:
        kernel32.CloseHandle(wintypes.HANDLE(raw))
