#!/usr/bin/env python3
"""Detect and install missing external tool dependencies without vendoring them.

The manifest is data, not an executable command registry.  This module keeps a
small built-in trust anchor and constructs every subprocess argv itself.
"""

from __future__ import annotations

import argparse
import errno
import hashlib
import importlib.util
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlparse

import provider_cache as _provider_cache


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = ROOT / "external-projects" / "wuyong-external-capabilities.json"
TRUSTED_PROVIDER_IDS = ("cli-anything",)
DEFAULT_PROVIDER_IDS = ("cli-anything",)
TRUSTED_PROVIDER_REQUIRED = {
    "cli-anything": True,
}
TRUSTED_DOMAINS = {"github.com", "clianything.cc"}
INSTALL_TRANSACTION_MARKER = ".wuyong-install-transaction.json"
INSTALL_LOCK_DIRECTORY = ".wuyong-install-locks"


def _load_provider_trust() -> Any:
    module_path = ROOT / "wuyong-task-wizard" / "scripts" / "provider_trust.py"
    module_name = "_wuyong_provider_trust"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_path = Path(str(getattr(existing, "__file__", ""))).resolve(strict=False)
        if existing_path == module_path.resolve(strict=False):
            return existing
        raise RuntimeError(f"canonical provider trust module collision: {existing_path}")
    spec = importlib.util.spec_from_file_location(module_name, module_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load canonical provider trust module: {module_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


_PROVIDER_TRUST = _load_provider_trust()


def _load_process_containment() -> Any:
    module_path = (
        ROOT
        / "wuyong-task-wizard"
        / "scripts"
        / "wuyong_process_containment.py"
    )
    module_name = "_wuyong_process_containment"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_path = Path(str(getattr(existing, "__file__", ""))).resolve(
            strict=False
        )
        if existing_path == module_path.resolve(strict=False):
            return existing
        raise RuntimeError(f"canonical process containment module collision: {existing_path}")
    spec = importlib.util.spec_from_file_location(module_name, module_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load canonical process containment module: {module_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


_PROCESS_CONTAINMENT = _load_process_containment()
TRUSTED_CLI_REMOTE = _PROVIDER_TRUST.TRUSTED_CLI_REMOTE
TRUSTED_CLI_VERSION = _PROVIDER_TRUST.TRUSTED_CLI_VERSION
TRUSTED_CLI_REF = _PROVIDER_TRUST.TRUSTED_CLI_REF
TRUSTED_CLI_COMMIT = _PROVIDER_TRUST.TRUSTED_CLI_COMMIT
TRUSTED_CLI_SENTINEL_SHA256 = _PROVIDER_TRUST.TRUSTED_CLI_SENTINEL_SHA256
TRUSTED_CLI_INSTALLER_SHA256 = _PROVIDER_TRUST.TRUSTED_CLI_INSTALLER_SHA256
DEFAULT_TIMEOUT_SECONDS = 180
MAX_PINNED_CLI_CHECKOUT_ENTRIES = 20_000
MAX_PINNED_CLI_CHECKOUT_BYTES = 512 * 1024 * 1024
MAX_BOOTSTRAP_OUTPUT_BYTES = 8 * 1024 * 1024


@dataclass(frozen=True)
class CommandResult:
    returncode: int
    stdout: str
    stderr: str


def _fixed_windows_taskkill() -> tuple[Path, dict[str, str]]:
    system_root = os.environ.get("SYSTEMROOT") or os.environ.get("WINDIR")
    if not system_root:
        raise RuntimeError("cannot derive the fixed Windows system root for cancellation")
    candidate = _PROVIDER_TRUST.assert_no_path_indirection(
        Path(system_root) / "System32" / "taskkill.exe",
        "fixed Windows taskkill executable",
    ).resolve(strict=True)
    if not candidate.is_file():
        raise RuntimeError("fixed Windows taskkill executable is not a regular file")
    return candidate, {"SYSTEMROOT": system_root, "WINDIR": system_root}


def _cancel_process_tree(process: subprocess.Popen[bytes]) -> None:
    if isinstance(process, _PROCESS_CONTAINMENT.ContainedProcess):
        process.terminate_tree()
        return
    if process.poll() is not None:
        return
    if os.name == "nt":
        taskkill, environment = _fixed_windows_taskkill()
        subprocess.run(
            [str(taskkill), "/PID", str(process.pid), "/T", "/F"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
            env=environment,
            timeout=2.0,
        )
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    if process.poll() is None:
        process.kill()


def _decode_bounded(value: bytearray, truncated: bool) -> str:
    text = bytes(value).decode("utf-8", errors="replace")
    return text + ("\n[OUTPUT TRUNCATED]\n" if truncated else "")


class SubprocessRunner:
    def run(
        self,
        argv: Iterable[str],
        *,
        cwd: Path | str | None = None,
        env: dict[str, str] | None = None,
        timeout: int | None = None,
    ) -> CommandResult:
        command = [str(item) for item in argv]
        effective_timeout = timeout or DEFAULT_TIMEOUT_SECONDS
        process = _PROCESS_CONTAINMENT.spawn_contained(
            command,
            cwd=cwd,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        buffers = {"stdout": bytearray(), "stderr": bytearray()}
        truncated = {"stdout": False, "stderr": False}

        def drain(name: str, stream: Any) -> None:
            while True:
                chunk = stream.read(64 * 1024)
                if not chunk:
                    break
                remaining = MAX_BOOTSTRAP_OUTPUT_BYTES - len(buffers[name])
                if remaining > 0:
                    buffers[name].extend(chunk[:remaining])
                if len(chunk) > remaining:
                    truncated[name] = True

        threads = [
            threading.Thread(target=drain, args=("stdout", process.stdout), daemon=True),
            threading.Thread(target=drain, args=("stderr", process.stderr), daemon=True),
        ]
        for thread in threads:
            thread.start()
        try:
            returncode = process.wait(timeout=effective_timeout)
        except subprocess.TimeoutExpired as exc:
            _cancel_process_tree(process)
            try:
                process.wait(timeout=1.0)
            except subprocess.TimeoutExpired:
                process.kill()
                try:
                    process.wait(timeout=1.0)
                except subprocess.TimeoutExpired as termination_error:
                    raise RuntimeError(
                        "bootstrap process tree did not terminate after cancellation"
                    ) from termination_error
            for thread in threads:
                thread.join(timeout=1.0)
            if any(thread.is_alive() for thread in threads):
                if process.stdout:
                    process.stdout.close()
                if process.stderr:
                    process.stderr.close()
                for thread in threads:
                    thread.join(timeout=0.5)
            if any(thread.is_alive() for thread in threads):
                raise RuntimeError(
                    "bootstrap output reader did not terminate after process-tree cancellation"
                )
            if process.stdout:
                process.stdout.close()
            if process.stderr:
                process.stderr.close()
            raise subprocess.TimeoutExpired(
                command,
                effective_timeout,
                output=_decode_bounded(buffers["stdout"], truncated["stdout"]),
                stderr=_decode_bounded(buffers["stderr"], truncated["stderr"]),
            ) from exc
        _cancel_process_tree(process)
        for thread in threads:
            thread.join(timeout=1.0)
        if any(thread.is_alive() for thread in threads):
            _cancel_process_tree(process)
            if process.stdout:
                process.stdout.close()
            if process.stderr:
                process.stderr.close()
            for thread in threads:
                thread.join(timeout=0.5)
        if any(thread.is_alive() for thread in threads):
            raise RuntimeError("bootstrap output reader did not terminate")
        if process.stdout:
            process.stdout.close()
        if process.stderr:
            process.stderr.close()
        return CommandResult(
            returncode,
            _decode_bounded(buffers["stdout"], truncated["stdout"]),
            _decode_bounded(buffers["stderr"], truncated["stderr"]),
        )


@dataclass
class BootstrapContext:
    codex_home: Path
    home: Path
    platform: str
    scope: str = "user"
    runner: Any = field(default_factory=SubprocessRunner)
    executables: dict[str, str | None] = field(default_factory=dict)
    command_paths: dict[str, str] = field(default_factory=dict)
    distribution_versions: dict[str, str] = field(default_factory=dict)
    distribution_entry_points: dict[str, list[str]] = field(default_factory=dict)
    environment: dict[str, str] = field(default_factory=lambda: dict(os.environ))
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS

    def __post_init__(self) -> None:
        # Preserve lexical roots so Provider Manager can reject a supplied
        # symlink, junction or reparse-point component before resolution.
        self.codex_home = Path(self.codex_home).expanduser().absolute()
        self.home = Path(self.home).expanduser().absolute()
        self.platform = str(self.platform).strip().lower()
        self.scope = str(self.scope).strip().lower()


def load_manifest(path: Path | str = DEFAULT_MANIFEST) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("external provider manifest must be a JSON object")
    problems = validate_manifest(payload)
    if problems:
        raise ValueError("invalid external provider manifest: " + "; ".join(problems))
    return payload


def _host(url: str) -> str:
    return (urlparse(url).hostname or "").lower()


def validate_manifest(payload: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    if payload.get("schema_version") != "1.0":
        problems.append("schema_version must be 1.0")
    providers = payload.get("providers")
    if not isinstance(providers, list):
        return problems + ["providers must be an array"]
    ids = [str(item.get("id") or "") for item in providers if isinstance(item, dict)]
    if tuple(ids) != TRUSTED_PROVIDER_IDS:
        problems.append(f"provider ids/order must be {TRUSTED_PROVIDER_IDS!r}")
    for item in providers:
        if not isinstance(item, dict):
            problems.append("provider must be an object")
            continue
        provider_id = str(item.get("id") or "")
        if item.get("required") is not TRUSTED_PROVIDER_REQUIRED.get(provider_id):
            problems.append(
                f"{provider_id}: required must be "
                f"{TRUSTED_PROVIDER_REQUIRED.get(provider_id)!r}"
            )
        if item.get("upgrade_policy") != "never":
            problems.append(f"{provider_id}: upgrade_policy must be never")
        if item.get("overwrite_policy") != "never":
            problems.append(f"{provider_id}: overwrite_policy must be never")
        urls = item.get("official_urls")
        if not isinstance(urls, list) or not urls:
            problems.append(f"{provider_id}: official_urls must be non-empty")
        else:
            for url in urls:
                if not isinstance(url, str) or urlparse(url).scheme != "https" or _host(url) not in TRUSTED_DOMAINS:
                    problems.append(f"{provider_id}: untrusted official URL {url!r}")
        identity = item.get("canonical_identity") if isinstance(item.get("canonical_identity"), dict) else {}
        source = item.get("source") if isinstance(item.get("source"), dict) else {}
        if provider_id == "cli-anything":
            if item.get("audited_version") != TRUSTED_CLI_VERSION:
                problems.append("cli-anything: audited version mismatch")
            if source.get("git_url") != TRUSTED_CLI_REMOTE:
                problems.append("cli-anything: git URL mismatch")
            if identity.get("sentinel_sha256") != TRUSTED_CLI_SENTINEL_SHA256:
                problems.append("cli-anything: audited sentinel catalog mismatch")
            if identity.get("installer_sha256") != TRUSTED_CLI_INSTALLER_SHA256:
                problems.append("cli-anything: audited installer catalog mismatch")
            if not re.fullmatch(r"v\d+\.\d+\.\d+", str(source.get("git_ref") or "")):
                problems.append("cli-anything: git_ref must be a release tag")
            elif source.get("git_ref") != TRUSTED_CLI_REF:
                problems.append("cli-anything: audited git_ref mismatch")
            if not re.fullmatch(r"[0-9a-f]{40}", str(source.get("git_commit") or "")):
                problems.append("cli-anything: git_commit must be a full SHA-1")
            elif source.get("git_commit") != TRUSTED_CLI_COMMIT:
                problems.append("cli-anything: audited git_commit mismatch")
    return problems


def _normal_remote(value: str) -> str:
    return _PROVIDER_TRUST.normal_remote(value)


def _catalog_sha256(catalog: dict[str, str]) -> str:
    return _PROVIDER_TRUST.catalog_sha256(catalog)


def _normalized_file_sha256(path: Path) -> str:
    return _PROVIDER_TRUST.normalized_file_sha256(path)


def _lexists(path: Path) -> bool:
    return os.path.lexists(path)


def _is_indirect(path: Path) -> bool:
    if path.is_symlink():
        return True
    is_junction = getattr(os.path, "isjunction", None)
    if is_junction and is_junction(path):
        return True
    try:
        attributes = path.lstat().st_file_attributes
    except (AttributeError, OSError):
        return False
    return bool(attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    """Write one provider receipt without leaving a misleading partial file."""

    parent = path.parent.expanduser().absolute()
    current = parent
    while True:
        if _lexists(current) and _is_indirect(current):
            raise ValueError(f"provider receipt ancestry is indirect: {current}")
        if current.parent == current:
            break
        current = current.parent
    if not parent.is_dir() or _is_indirect(parent):
        raise ValueError(f"provider receipt parent is missing or indirect: {parent}")
    if _lexists(path):
        raise FileExistsError(f"provider receipt already exists; overwrite_policy=never: {path}")
    descriptor, raw_temporary = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=parent,
    )
    temporary = Path(raw_temporary)
    temporary_identity: dict[str, Any] | None = None
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        temporary_identity = _provider_cache.regular_file_cleanup_identity(temporary)
        if _is_indirect(parent) or not parent.is_dir():
            raise ValueError("provider receipt parent changed before publication")
        _provider_cache.claim_path_no_replace(
            temporary,
            path,
            expected_source_identity=(
                int(temporary_identity["device"]),
                int(temporary_identity["inode"]),
            ),
        )
    finally:
        if _lexists(temporary) and temporary_identity is not None:
            _provider_cache.delete_regular_file_if_exact(
                temporary,
                expected_bytes=int(temporary_identity["bytes"]),
                expected_sha256=str(temporary_identity["sha256"]),
                expected_identity=(
                    int(temporary_identity["device"]),
                    int(temporary_identity["inode"]),
                ),
            )


def validate_cli_provider_receipt(
    receipt_path: Path | str,
    *,
    expected_root: Path | str | None = None,
) -> dict[str, Any]:
    """Independently rehash a canonical CLI-Anything installation receipt.

    The receipt is evidence, never an authority: fixed in-code content anchors
    are checked in addition to the receipt's raw live-file hashes.
    """

    return _PROVIDER_TRUST.validate_cli_provider_receipt(
        receipt_path,
        expected_root=expected_root,
        anchors=TRUSTED_CLI_SENTINEL_SHA256,
    )


def _build_cli_provider_receipt(root: Path) -> dict[str, Any]:
    return _PROVIDER_TRUST.build_cli_provider_receipt(
        root,
        anchors=TRUSTED_CLI_SENTINEL_SHA256,
    )


def _safe_install_environment(context: BootstrapContext, private_root: Path) -> dict[str, str]:
    # Never inherit proxy, package-index, SSH, cloud, browser, or credential
    # variables into third-party installers.  pip additionally runs in isolated
    # mode with an explicit official index.
    allowed = {
        "PATH",
        "PATHEXT",
        "SYSTEMROOT",
        "WINDIR",
        "COMSPEC",
        "PROGRAMDATA",
        "LANG",
        "LC_ALL",
        "SSL_CERT_FILE",
        "SSL_CERT_DIR",
    }
    private_root = private_root.expanduser().absolute()
    current = private_root.parent
    while True:
        if _lexists(current) and _is_indirect(current):
            raise ValueError(f"legacy Provider private environment ancestry is indirect: {current}")
        if current.parent == current:
            break
        current = current.parent
    private_root.mkdir(parents=True, exist_ok=False)
    if _is_indirect(private_root) or not private_root.is_dir():
        raise ValueError("legacy Provider private environment root became indirect")
    home = private_root / "home"
    appdata = private_root / "appdata"
    local_appdata = private_root / "local-appdata"
    temporary = private_root / "temp"
    for path in (home, appdata, local_appdata, temporary):
        path.mkdir()
    env = {key: value for key, value in context.environment.items() if key.upper() in allowed}
    env.update(
        {
            "CODEX_HOME": str(context.codex_home),
            "HOME": str(home),
            "USERPROFILE": str(home),
            "APPDATA": str(appdata),
            "LOCALAPPDATA": str(local_appdata),
            "TEMP": str(temporary),
            "TMP": str(temporary),
            "TMPDIR": str(temporary),
            "XDG_CONFIG_HOME": str(home / ".config"),
            "XDG_CACHE_HOME": str(home / ".cache"),
            "XDG_DATA_HOME": str(home / ".local" / "share"),
            "CLI_HUB_NO_ANALYTICS": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_OPTIONAL_LOCKS": "0",
            "PIP_CONFIG_FILE": os.devnull,
            "PIP_CACHE_DIR": str(private_root / "pip-cache"),
            "PIP_DISABLE_PIP_VERSION_CHECK": "1",
            "PIP_NO_INPUT": "1",
            "NPM_CONFIG_CACHE": str(private_root / "npm-cache"),
            "NPM_CONFIG_USERCONFIG": os.devnull,
        }
    )
    return env


class _PinnedWindowsTree:
    def __init__(self, handles: list[Any] | None = None, close_handle: Any | None = None):
        self.handles = list(handles or [])
        self.close_handle = close_handle

    def close(self) -> None:
        if self.close_handle is None:
            self.handles.clear()
            return
        while self.handles:
            self.close_handle(self.handles.pop())

    def __enter__(self) -> "_PinnedWindowsTree":
        return self

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        self.close()


def _bounded_checkout_tree(root: Path) -> tuple[list[Path], list[Path]]:
    """Enumerate a small, direct checkout without following any indirection."""

    checkout = _PROVIDER_TRUST.assert_no_path_indirection(root, "CLI-Anything checkout")
    if not checkout.is_dir():
        raise ValueError("CLI-Anything checkout is missing or not a directory")
    directories = [checkout]
    files: list[Path] = []
    pending = [checkout]
    total_bytes = 0
    while pending:
        directory = pending.pop()
        try:
            entries = list(os.scandir(directory))
        except OSError as exc:
            raise ValueError(f"cannot enumerate CLI-Anything checkout: {exc}") from exc
        for entry in entries:
            candidate = Path(entry.path)
            if _is_indirect(candidate):
                raise ValueError(f"CLI-Anything checkout contains indirect path: {candidate}")
            try:
                if entry.is_dir(follow_symlinks=False):
                    directories.append(candidate)
                    pending.append(candidate)
                elif entry.is_file(follow_symlinks=False):
                    files.append(candidate)
                    total_bytes += entry.stat(follow_symlinks=False).st_size
                else:
                    raise ValueError(f"CLI-Anything checkout contains unsupported entry: {candidate}")
            except OSError as exc:
                raise ValueError(f"cannot inspect CLI-Anything checkout entry: {candidate}: {exc}") from exc
            if len(directories) + len(files) > MAX_PINNED_CLI_CHECKOUT_ENTRIES:
                raise ValueError("CLI-Anything checkout exceeds bounded entry count")
            if total_bytes > MAX_PINNED_CLI_CHECKOUT_BYTES:
                raise ValueError("CLI-Anything checkout exceeds bounded byte size")
    return sorted(files), sorted(directories, key=lambda item: len(item.parts), reverse=True)


def _pin_windows_checkout_tree(root: Path) -> _PinnedWindowsTree:
    """Deny write/delete replacement of the validated checkout on Windows."""

    files, directories = _bounded_checkout_tree(root)
    if os.name != "nt":
        # POSIX local copying uses the existing no-follow directory descriptors.
        return _PinnedWindowsTree()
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
    generic_read = 0x80000000
    file_share_read = 0x00000001
    open_existing = 3
    file_attribute_normal = 0x00000080
    file_flag_backup_semantics = 0x02000000
    invalid_handle = wintypes.HANDLE(-1).value
    handles: list[Any] = []
    try:
        for path, flags in [
            *((path, file_attribute_normal) for path in files),
            *((path, file_flag_backup_semantics) for path in directories),
        ]:
            handle = create_file(
                str(path),
                generic_read,
                file_share_read,
                None,
                open_existing,
                flags,
                None,
            )
            if handle == invalid_handle:
                error = ctypes.get_last_error()
                raise OSError(error, f"cannot pin CLI-Anything checkout entry: {path}")
            handles.append(handle)
    except BaseException:
        while handles:
            close_handle(handles.pop())
        raise
    return _PinnedWindowsTree(handles, close_handle)


_CLI_PAYLOAD_SOURCES = {
    "SKILL.md": "codex-skill/SKILL.md",
    "agents/openai.yaml": "codex-skill/agents/openai.yaml",
    "references/HARNESS.md": "cli-anything-plugin/HARNESS.md",
    "references/commands/cli-anything.md": "cli-anything-plugin/commands/cli-anything.md",
    "references/commands/list.md": "cli-anything-plugin/commands/list.md",
    "references/commands/refine.md": "cli-anything-plugin/commands/refine.md",
    "references/commands/test.md": "cli-anything-plugin/commands/test.md",
    "references/commands/validate.md": "cli-anything-plugin/commands/validate.md",
    "references/docs/PREVIEW_PROTOCOL.md": "docs/PREVIEW_PROTOCOL.md",
    "references/guides/auto-save-dry-run.md": "cli-anything-plugin/guides/auto-save-dry-run.md",
    "references/guides/filter-translation.md": "cli-anything-plugin/guides/filter-translation.md",
    "references/guides/mcp-backend.md": "cli-anything-plugin/guides/mcp-backend.md",
    "references/guides/preview-methodology.md": "cli-anything-plugin/guides/preview-methodology.md",
    "references/guides/pypi-publishing.md": "cli-anything-plugin/guides/pypi-publishing.md",
    "references/guides/session-locking.md": "cli-anything-plugin/guides/session-locking.md",
    "references/guides/skill-generation.md": "cli-anything-plugin/guides/skill-generation.md",
    "references/guides/timecode-precision.md": "cli-anything-plugin/guides/timecode-precision.md",
    "scripts/install.ps1": "codex-skill/scripts/install.ps1",
    "scripts/install.sh": "codex-skill/scripts/install.sh",
    "scripts/preview_bundle.py": "cli-anything-plugin/preview_bundle.py",
    "scripts/repl_skin.py": "cli-anything-plugin/repl_skin.py",
    "scripts/skill_generator.py": "cli-anything-plugin/skill_generator.py",
    "scripts/templates/SKILL.md.template": "cli-anything-plugin/templates/SKILL.md.template",
    "tests/test_install.sh": "codex-skill/tests/test_install.sh",
}


def _cli_git_prefix(context: BootstrapContext) -> list[str]:
    # This option is local to each audited Git child; no persistent setting changes.
    return [context.executables.get("git") or "git", "-c", "core.longpaths=true"]


def _copy_verified_cli_payload(checkout: Path, destination: Path) -> None:
    """Copy the audited installers' exact payload without executing either script."""
    checkout = _PROVIDER_TRUST.assert_no_path_indirection(checkout, "CLI-Anything checkout")
    destination = _PROVIDER_TRUST.assert_no_path_indirection(destination, "CLI-Anything private payload")
    if _lexists(destination):
        raise ValueError("CLI-Anything private payload already exists")
    destination.mkdir(parents=True)
    pins = _provider_cache._MaterializationDirectoryPins()
    directories = None
    try:
        pins.pin(destination.parent.parent)
        pins.pin(destination.parent)
        pins.pin(destination)
        directories = _provider_cache._PosixMaterializationDirectories(checkout, destination)
        for output_relative, source_relative in sorted(_CLI_PAYLOAD_SOURCES.items()):
            source = _PROVIDER_TRUST.assert_no_path_indirection(
                checkout / source_relative, "CLI-Anything payload source"
            )
            source_handle = (
                _provider_cache._open_windows_plain_source(source)
                if os.name == "nt" else directories.open_source(Path(source_relative))
            )
            with source_handle:
                source_metadata = os.fstat(source_handle.fileno())
                data = source_handle.read(MAX_PINNED_CLI_CHECKOUT_BYTES + 1)
            if len(data) > MAX_PINNED_CLI_CHECKOUT_BYTES:
                raise ValueError("CLI-Anything payload file exceeds its audited bound")
            if hashlib.sha256(data).hexdigest() != _sha256_file(source):
                raise ValueError(f"CLI-Anything payload changed while being read: {source_relative}")
            target = destination / output_relative
            if os.name == "nt":
                current = destination
                for part in Path(output_relative).parts[:-1]:
                    current /= part
                    _PROVIDER_TRUST.assert_no_path_indirection(current, "CLI-Anything payload directory")
                    current.mkdir(exist_ok=True)
                    pins.pin(current)
                target_handle = target.open("xb")
            else:
                target_handle = directories.open_target(Path(output_relative))
            with target_handle:
                target_handle.write(data)
                target_handle.flush()
                if os.name != "nt":
                    os.fchmod(target_handle.fileno(), stat.S_IMODE(source_metadata.st_mode))
                os.fsync(target_handle.fileno())
            if _is_indirect(target) or _sha256_file(target) != hashlib.sha256(data).hexdigest():
                raise ValueError(f"CLI-Anything private payload differs from its source: {output_relative}")
        directories.sync_candidate()
    finally:
        if directories is not None:
            directories.close()
        pins.close()


class LegacyProviderAdapter:
    def __init__(self, manifest: dict[str, Any], context: BootstrapContext):
        problems = validate_manifest(manifest)
        if problems:
            raise ValueError("invalid external provider manifest: " + "; ".join(problems))
        self.manifest = manifest
        self.context = context
        self.providers = {str(item["id"]): item for item in manifest["providers"]}
    def _run(self, argv: list[str], *, cwd: Path | None = None, env: dict[str, str] | None = None) -> CommandResult:
        try:
            return self.context.runner.run(
                argv,
                cwd=cwd,
                env=env,
                timeout=self.context.timeout_seconds,
            )
        except subprocess.TimeoutExpired as exc:
            return CommandResult(
                124,
                str(exc.output or ""),
                f"command timed out after {exc.timeout} seconds: {list(argv)!r}",
            )
        except OSError as exc:
            return CommandResult(126, "", f"command launch failed: {exc}")

    def detect(self, provider_id: str, *, offline: bool = False) -> dict[str, Any]:
        if provider_id not in self.providers:
            raise ValueError(f"unknown provider: {provider_id}")
        return self._detect_cli_anything()

    def _base_result(self, provider_id: str) -> dict[str, Any]:
        result = {
            "provider_id": provider_id,
            "required": bool(self.providers[provider_id]["required"]),
            "status": "missing",
            "identity_status": "not-found",
            "installed_version": "",
            "version_status": "missing",
            "install_kind": "",
            "install_attempted": False,
            "warnings": [],
            "evidence": [],
            "provider_observation_receipt_path": "",
            "provider_observation_receipt_sha256": "",
        }
        if provider_id == "cli-anything":
            result.update({"provider_receipt_path": "", "provider_receipt_sha256": ""})
        return result

    def _detect_cli_anything(self) -> dict[str, Any]:
        result = self._base_result("cli-anything")
        skill_root = self.context.codex_home / "skills" / "cli-anything"
        receipt_path = skill_root / ".wuyong-provider.json"
        if not _lexists(skill_root):
            return result
        try:
            observation = validate_cli_provider_receipt(receipt_path, expected_root=skill_root)
        except (OSError, UnicodeError, ValueError) as exc:
            result["status"] = "identity-conflict"
            result["identity_status"] = "canonical-identity-mismatch"
            result["warnings"].append(f"unverified CLI-Anything target-root footprint: {exc}")
            return result
        result.update(
            {
                "status": "present",
                "identity_status": "verified",
                "installed_version": TRUSTED_CLI_VERSION,
                "version_status": "audited-equal",
                "install_kind": "codex-skill",
                "evidence": [
                    str(skill_root / "SKILL.md"),
                    str(skill_root / "references" / "HARNESS.md"),
                    str(observation["receipt_path"]),
                ],
                "provider_receipt_path": str(observation["receipt_path"]),
                "provider_receipt_sha256": observation["receipt_sha256"],
                "provider_observation_receipt_path": str(observation["receipt_path"]),
                "provider_observation_receipt_sha256": observation["receipt_sha256"],
            }
        )
        return result


    def plan_install(
        self,
        provider_id: str,
        *,
        staging_root: Path | None = None,
    ) -> dict[str, Any]:
        if provider_id not in self.providers:
            raise ValueError(f"unknown provider: {provider_id}")
        commands: list[list[str]]
        metadata: dict[str, Any] = {}
        if provider_id == "cli-anything":
            source = self.providers[provider_id]["source"]
            base = Path(staging_root or tempfile.gettempdir()).resolve(strict=False)
            checkout = base / f"cli-anything-{source['git_ref']}"
            clone = [*_cli_git_prefix(self.context), "clone", "--depth", "1", "--branch", str(source["git_ref"]), str(source["git_url"]), str(checkout)]
            commands = [clone]
            metadata = {
                "staging_root": str(base),
                "checkout": str(checkout),
                "expected_commit": str(source["git_commit"]),
                "materialization": "verified-local-cli-copy",
                "upstream_installer_execution": False,
            }
        return {
            "provider_id": provider_id,
            "commands": commands,
            "shell": False,
            "upgrade": False,
            "overwrite": False,
            **metadata,
        }

    def install_candidate(
        self,
        provider_id: str,
        plan: dict[str, Any],
        *,
        claim_target: Any,
    ) -> tuple[bool, str]:
        """Execute one fixed plan under the caller's transaction ownership.

        This adapter constructs and verifies fixed Provider-specific argv.  It
        does not own locking, rollback, finalization, receipts or the install
        lifecycle; ``claim_target`` is supplied by Provider Manager's single
        canonical transaction coordinator.
        """
        if provider_id not in self.providers:
            return False, f"unknown provider: {provider_id}"
        commands = plan["commands"]
        staging_anchor = Path(str(plan.get("checkout") or "")).expanduser().absolute().parent
        staging_root_value = str(plan.get("staging_root") or "")
        staging_root = Path(staging_root_value).expanduser().absolute() if staging_root_value else staging_anchor
        cli_target: Path | None = None
        cli_checkout: Path | None = None
        cli_installer: Path | None = None
        cli_installer_relative = ""
        cli_private_home: Path | None = None
        cli_staged_target: Path | None = None
        if provider_id == "cli-anything":
            cli_target = self.context.codex_home / "skills" / "cli-anything"
            if _lexists(cli_target):
                return False, "CLI-Anything target already exists; overwrite_policy=never"
            if self.context.platform not in {"windows", "linux", "macos"}:
                return False, "CLI-Anything installer platform is unsupported"
            cli_checkout = Path(str(plan.get("checkout") or "")).expanduser().absolute()
            if _lexists(cli_checkout):
                return False, "CLI-Anything staging checkout already exists; overwrite_policy=never"
            if plan.get("expected_commit") != TRUSTED_CLI_COMMIT:
                return False, "CLI-Anything plan commit is not the audited commit"
            expected_clone = [
                *_cli_git_prefix(self.context),
                "clone",
                "--depth",
                "1",
                "--branch",
                TRUSTED_CLI_REF,
                TRUSTED_CLI_REMOTE,
                str(cli_checkout),
            ]
            cli_installer_relative = (
                "codex-skill/scripts/install.ps1"
                if self.context.platform == "windows"
                else "codex-skill/scripts/install.sh"
            )
            cli_installer = cli_checkout / Path(cli_installer_relative)
            cli_private_home = (
                cli_checkout.parent / f".wuyong-cli-install-{uuid.uuid4().hex}"
            )
            cli_staged_target = cli_private_home / "skills" / "cli-anything"
            if (
                commands != [expected_clone]
                or plan.get("materialization") != "verified-local-cli-copy"
                or plan.get("upstream_installer_execution") is not False
            ):
                return False, "CLI-Anything plan contains a non-canonical command"

        if staging_anchor != staging_root:
            return False, "legacy Provider staging root is missing, indirect or inconsistent"
        current = staging_root
        while True:
            if _lexists(current) and _is_indirect(current):
                return False, f"legacy Provider staging ancestry is indirect: {current}"
            if current.parent == current:
                break
            current = current.parent
        try:
            staging_root.mkdir(parents=True, exist_ok=True)
            if _is_indirect(staging_root) or not staging_root.is_dir():
                return False, "legacy Provider staging root became indirect"
            env = _safe_install_environment(self.context, staging_anchor / "private-environment")
        except (OSError, ValueError) as exc:
            return False, f"legacy Provider private environment setup failed: {exc}"

        def fail(message: str) -> tuple[bool, str]:
            return False, message

        def verify_cli_checkout() -> str:
            if cli_checkout is None or cli_installer is None:
                return "CLI-Anything checkout verifier has no bounded path"
            try:
                checkout = _PROVIDER_TRUST.assert_no_path_indirection(
                    cli_checkout, "CLI-Anything checkout"
                ).resolve(strict=True)
                installer = _PROVIDER_TRUST.assert_no_path_indirection(
                    cli_installer, "CLI-Anything installer"
                ).resolve(strict=True)
            except (OSError, ValueError) as exc:
                return str(exc)
            if not checkout.is_dir() or checkout not in installer.parents or not installer.is_file():
                return "CLI-Anything installer escaped or is missing from the audited checkout"
            if installer != (checkout / Path(cli_installer_relative)).resolve(strict=False):
                return "CLI-Anything installer path is not canonical"
            git_prefix = _cli_git_prefix(self.context)
            revision = self._run([*git_prefix, "-C", str(checkout), "rev-parse", "HEAD"], env=env)
            if revision.returncode != 0 or revision.stdout.strip() != TRUSTED_CLI_COMMIT:
                return "CLI-Anything checkout commit did not match audited commit"
            clean = self._run(
                [*git_prefix, "-C", str(checkout), "status", "--porcelain", "--untracked-files=all"],
                env=env,
            )
            if clean.returncode != 0 or clean.stdout.strip():
                return "CLI-Anything checkout is not a clean audited worktree"
            expected_sha256 = TRUSTED_CLI_INSTALLER_SHA256.get(cli_installer_relative, "")
            if _normalized_file_sha256(installer) != expected_sha256:
                return "CLI-Anything installer SHA256 did not match the audited commit"
            return ""

        for index, planned_command in enumerate(commands):
            command = list(planned_command)
            observed = self._run(command, env=env)
            if observed.returncode != 0:
                return fail(observed.stderr.strip() or observed.stdout.strip() or f"command failed: {command!r}")
            if provider_id == "cli-anything" and index == 0:
                verification_error = verify_cli_checkout()
                if verification_error:
                    return fail(verification_error)
        if provider_id == "cli-anything":
            skill_root = self.context.codex_home / "skills" / "cli-anything"
            if cli_checkout is None or cli_private_home is None or cli_staged_target is None:
                return fail("CLI-Anything private copy roots are missing")
            try:
                cli_private_home.mkdir(mode=0o700)
                if _is_indirect(cli_private_home) or not cli_private_home.is_dir():
                    return fail("CLI-Anything private install root became indirect")
                with _pin_windows_checkout_tree(cli_checkout):
                    verification_error = verify_cli_checkout()
                    if verification_error:
                        return fail(verification_error)
                    _copy_verified_cli_payload(cli_checkout, cli_staged_target)
                    verification_error = verify_cli_checkout()
                    if verification_error:
                        return fail(verification_error)
            except (OSError, UnicodeError, ValueError, _provider_cache.CacheError) as exc:
                return fail(f"CLI-Anything verified local payload copy failed: {exc}")
            try:
                # Keep the existing independent receipt and canonical claim.
                receipt = _build_cli_provider_receipt(cli_staged_target)
                receipt["root"] = str(skill_root.expanduser().absolute())
                staged_receipt_path = cli_staged_target / ".wuyong-provider.json"
                _write_json_atomic(staged_receipt_path, receipt)
                claim_target(
                    "cli-anything",
                    target=skill_root,
                    expected_parent=self.context.codex_home / "skills",
                    prepared_source=cli_staged_target,
                )
            except (OSError, UnicodeError, ValueError) as exc:
                return fail(str(exc))
            receipt_path = skill_root / ".wuyong-provider.json"
            try:
                validate_cli_provider_receipt(receipt_path, expected_root=skill_root)
            except (OSError, UnicodeError, ValueError) as exc:
                return fail(f"CLI-Anything canonical receipt validation failed: {exc}")
        return True, ""


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_context(args: argparse.Namespace) -> BootstrapContext:
    home = Path(args.home or Path.home())
    codex_home = Path(args.codex_home or os.environ.get("CODEX_HOME") or home / ".codex")
    platform = "windows" if os.name == "nt" else "macos" if sys.platform == "darwin" else "linux"
    executables = {
        "git": shutil.which("git"),
        "python": sys.executable,
        "powershell": shutil.which("powershell") or shutil.which("pwsh"),
        "bash": shutil.which("bash"),
    }
    return BootstrapContext(
        codex_home=codex_home,
        home=home,
        platform=platform,
        scope=args.scope,
        executables=executables,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    parser.add_argument("--mode", choices=("ensure", "check", "plan"), default="ensure")
    parser.add_argument("--check", action="store_true", help="alias for --mode check")
    parser.add_argument("--plan", action="store_true", help="alias for --mode plan")
    parser.add_argument("--dry-run", action="store_true", help="alias for --mode plan")
    parser.add_argument("--skip-external-dependencies", action="store_true")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--scope", choices=("user", "codex-home", "repo"), default="user")
    parser.add_argument("--codex-home")
    parser.add_argument("--home")
    parser.add_argument("--provider", action="append", choices=TRUSTED_PROVIDER_IDS)
    parser.add_argument("--format", choices=("json", "text"), default="text")
    return parser


def format_text_report(report: dict[str, Any]) -> str:
    lines = [f"external_dependencies_status={report['status']}"]
    for item in report.get("providers", []):
        lines.append(
            f"provider={item.get('provider_id')} status={item.get('status')} "
            f"required={str(bool(item.get('required'))).lower()} "
            f"identity={item.get('identity_status')} "
            f"version={item.get('installed_version') or '-'} "
            f"reason={item.get('reason') or '-'}"
        )
    return "\n".join(lines)
