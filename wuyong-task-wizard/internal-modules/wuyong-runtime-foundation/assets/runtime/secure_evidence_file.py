"""Exclusive evidence-file creation with platform-native private access."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
from pathlib import Path


class SecureEvidenceFileError(OSError):
    """A private evidence file could not be created or inspected."""


def _windows_open_owner_only(path: Path) -> int:
    import msvcrt

    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class SecurityAttributes(ctypes.Structure):
        _fields_ = [
            ("nLength", wintypes.DWORD),
            ("lpSecurityDescriptor", wintypes.LPVOID),
            ("bInheritHandle", wintypes.BOOL),
        ]

    advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.LPVOID),
        ctypes.POINTER(wintypes.ULONG),
    ]
    advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW.restype = (
        wintypes.BOOL
    )
    kernel32.CreateFileW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(SecurityAttributes),
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.LocalFree.argtypes = [wintypes.HLOCAL]
    kernel32.LocalFree.restype = wintypes.HLOCAL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    descriptor = wintypes.LPVOID()
    descriptor_size = wintypes.ULONG()
    if not advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW(
        "D:P(A;;FA;;;OW)",
        1,
        ctypes.byref(descriptor),
        ctypes.byref(descriptor_size),
    ):
        raise SecureEvidenceFileError(
            f"cannot build owner-only DACL: {ctypes.get_last_error()}"
        )
    invalid_handle = ctypes.c_void_p(-1).value
    try:
        attributes = SecurityAttributes(
            ctypes.sizeof(SecurityAttributes),
            descriptor,
            False,
        )
        handle = kernel32.CreateFileW(
            str(path),
            0x40000000,
            0,
            ctypes.byref(attributes),
            1,
            0x00000080,
            None,
        )
        if handle == invalid_handle:
            error = ctypes.get_last_error()
            if error in {80, 183}:
                raise FileExistsError(error, "evidence path already exists", path)
            raise SecureEvidenceFileError(
                error, "CreateFileW owner-only evidence failed", path
            )
        try:
            return msvcrt.open_osfhandle(
                int(handle),
                os.O_WRONLY | getattr(os, "O_BINARY", 0),
            )
        except BaseException:
            kernel32.CloseHandle(handle)
            raise
    finally:
        kernel32.LocalFree(descriptor)


def open_private_exclusive(path: Path) -> int:
    """Return a writable fd for a new owner-private evidence path."""

    if os.name == "nt":
        return _windows_open_owner_only(path)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    descriptor = os.open(path, flags, 0o600)
    try:
        os.fchmod(descriptor, 0o600)
    except BaseException:
        os.close(descriptor)
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        raise
    return descriptor


def windows_dacl_sddl(path: Path) -> str:
    """Return a Windows file's DACL SDDL for deterministic self-tests."""

    if os.name != "nt":
        raise SecureEvidenceFileError("Windows DACL inspection is unavailable")
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    descriptor = wintypes.LPVOID()
    advapi32.GetNamedSecurityInfoW.argtypes = [
        wintypes.LPWSTR,
        ctypes.c_int,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.LPVOID),
        ctypes.POINTER(wintypes.LPVOID),
        ctypes.POINTER(wintypes.LPVOID),
        ctypes.POINTER(wintypes.LPVOID),
        ctypes.POINTER(wintypes.LPVOID),
    ]
    advapi32.GetNamedSecurityInfoW.restype = wintypes.DWORD
    error = advapi32.GetNamedSecurityInfoW(
        str(path),
        1,
        0x00000004,
        None,
        None,
        None,
        None,
        ctypes.byref(descriptor),
    )
    if error:
        raise SecureEvidenceFileError(error, "GetNamedSecurityInfoW failed", path)
    converted = wintypes.LPWSTR()
    converted_length = wintypes.ULONG()
    advapi32.ConvertSecurityDescriptorToStringSecurityDescriptorW.argtypes = [
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.LPWSTR),
        ctypes.POINTER(wintypes.ULONG),
    ]
    advapi32.ConvertSecurityDescriptorToStringSecurityDescriptorW.restype = (
        wintypes.BOOL
    )
    kernel32.LocalFree.argtypes = [wintypes.HLOCAL]
    kernel32.LocalFree.restype = wintypes.HLOCAL
    try:
        if not advapi32.ConvertSecurityDescriptorToStringSecurityDescriptorW(
            descriptor,
            1,
            0x00000004,
            ctypes.byref(converted),
            ctypes.byref(converted_length),
        ):
            raise SecureEvidenceFileError(
                f"cannot render DACL SDDL: {ctypes.get_last_error()}"
            )
        return converted.value
    finally:
        if converted:
            kernel32.LocalFree(converted)
        kernel32.LocalFree(descriptor)
