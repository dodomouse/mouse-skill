#!/usr/bin/env python3
"""Detect and install missing external tool dependencies without vendoring them.

The manifest is data, not an executable command registry.  This module keeps a
small built-in trust anchor and constructs every subprocess argv itself.
"""

from __future__ import annotations

import argparse
import errno
import hashlib
import importlib.metadata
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
TRUSTED_PROVIDER_IDS = ("cli-anything", "ralph-loop")
DEFAULT_PROVIDER_IDS = ("cli-anything", "ralph-loop")
TRUSTED_PROVIDER_REQUIRED = {
    "cli-anything": True,
    "ralph-loop": False,
}
TRUSTED_DOMAINS = {"github.com", "pypi.org", "clianything.cc"}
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
TRUSTED_RALPH_DISTRIBUTION = "ralph-loop"
TRUSTED_RALPH_VERSION = "0.6.0"
TRUSTED_RALPH_WHEEL_SHA256 = "b9e40c4b70e47e7ede8832f33f8c5962db5293a898ef7ca4d91b588ef4ea2a49"
VERIFIED_RALPH_WHEEL_TOKEN = "__WUYONG_VERIFIED_RALPH_WHEEL__"
LOCKED_WHEEL_TOKEN_PREFIX = "__WUYONG_LOCKED_WHEEL__:"
TRUSTED_RALPH_WHEELS = (
    {"distribution": "annotated-doc", "version": "0.0.4", "filename": "annotated_doc-0.0.4-py3-none-any.whl", "sha256": "571ac1dc6991c450b25a9c2d84a3705e2ae7a53467b5d111c24fa8baabbed320"},
    {"distribution": "colorama", "version": "0.4.6", "filename": "colorama-0.4.6-py2.py3-none-any.whl", "sha256": "4f1d9991f5acc0ca119f9d443620b77f9d6b33703e51011c16baf57afb285fc6"},
    {"distribution": "mdurl", "version": "0.1.2", "filename": "mdurl-0.1.2-py3-none-any.whl", "sha256": "84008a41e51615a49fc9966191ff91509e3c40b939176e643fd50a5c2196b8f8"},
    {"distribution": "markdown-it-py", "version": "4.2.0", "filename": "markdown_it_py-4.2.0-py3-none-any.whl", "sha256": "9f7ebbcd14fe59494226453aed97c1070d83f8d24b6fc3a3bcf9a38092641c4a"},
    {"distribution": "pathspec", "version": "1.1.1", "filename": "pathspec-1.1.1-py3-none-any.whl", "sha256": "a00ce642f577bf7f473932318056212bc4f8bfdf53128c78bbd5af0b9b20b189"},
    {"distribution": "pygments", "version": "2.20.0", "filename": "pygments-2.20.0-py3-none-any.whl", "sha256": "81a9e26dd42fd28a23a2d169d86d7ac03b46e2f8b59ed4698fb4785f946d0176"},
    {"distribution": "rich", "version": "15.0.0", "filename": "rich-15.0.0-py3-none-any.whl", "sha256": "33bd4ef74232fb73fe9279a257718407f169c09b78a87ad3d296f548e27de0bb"},
    {"distribution": "shellingham", "version": "1.5.4", "filename": "shellingham-1.5.4-py2.py3-none-any.whl", "sha256": "7ecfff8f2fd72616f7481040475a65b2bf8af90a56c89140852d1120324e8686"},
    {"distribution": "typer", "version": "0.26.8", "filename": "typer-0.26.8-py3-none-any.whl", "sha256": "3512ca79ac5c11113414b36e80281b872884477722440691c89d1112e321a49c"},
    {"distribution": "ralph-loop", "version": "0.6.0", "filename": "ralph_loop-0.6.0-py3-none-any.whl", "sha256": TRUSTED_RALPH_WHEEL_SHA256},
)
RALPH_SMOKE_CODE = (
    "import importlib.metadata as metadata; "
    f"assert metadata.version({TRUSTED_RALPH_DISTRIBUTION!r}) == {TRUSTED_RALPH_VERSION!r}; "
    "import ralph.cli; "
    f"print({TRUSTED_RALPH_VERSION!r})"
)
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
        elif provider_id == "ralph-loop":
            if item.get("audited_version") != TRUSTED_RALPH_VERSION:
                problems.append("ralph-loop: audited version mismatch")
            if identity.get("distribution") != TRUSTED_RALPH_DISTRIBUTION:
                problems.append("ralph-loop: distribution identity mismatch")
            if source.get("distribution") != TRUSTED_RALPH_DISTRIBUTION:
                problems.append("ralph-loop: source distribution mismatch")
            if not re.fullmatch(r"\d+\.\d+\.\d+", str(source.get("version") or "")):
                problems.append("ralph-loop: version must be exact")
            elif source.get("version") != TRUSTED_RALPH_VERSION:
                problems.append("ralph-loop: audited version source mismatch")
            if not re.fullmatch(r"[0-9a-f]{64}", str(source.get("wheel_sha256") or "")):
                problems.append("ralph-loop: wheel hash must be SHA256")
            elif source.get("wheel_sha256") != TRUSTED_RALPH_WHEEL_SHA256:
                problems.append("ralph-loop: audited wheel SHA256 mismatch")
            if source.get("locked_wheels") != list(TRUSTED_RALPH_WHEELS):
                problems.append("ralph-loop: locked wheel closure mismatch")
    return problems


def _normal_remote(value: str) -> str:
    return _PROVIDER_TRUST.normal_remote(value)


def _version_tuple(value: str) -> tuple[int, ...] | None:
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)(?:[.+-].*)?", value.strip())
    return tuple(int(group) for group in match.groups()) if match else None


def _version_status(installed: str, audited: str) -> str:
    if installed == audited:
        return "audited-equal"
    left = _version_tuple(installed)
    right = _version_tuple(audited)
    if left is None or right is None:
        return "present-unverified"
    return "present-outdated" if left < right else "present-newer"


def _locked_wheel_closure_sha256() -> str:
    encoded = json.dumps(
        list(TRUSTED_RALPH_WHEELS),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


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


def _ralph_environment_paths(codex_home: Path, platform: str) -> tuple[Path, Path, Path, Path]:
    root = codex_home / "external-providers" / "ralph-loop" / TRUSTED_RALPH_VERSION
    if platform == "windows":
        python = root / "Scripts" / "python.exe"
        executable = root / "Scripts" / "ralph.exe"
    else:
        python = root / "bin" / "python"
        executable = root / "bin" / "ralph"
    return root, python, executable, root / ".wuyong-provider.json"


def _pipx_app_path(record: dict[str, Any]) -> str:
    for item in record.get("app_paths") or []:
        value = item.get("__Path__") if isinstance(item, dict) else item
        candidate = str(value or "").strip()
        normalized = candidate.replace("\\", "/").lower()
        if normalized.endswith(("/ralph", "/ralph.exe")) and "/ralph-loop/" in normalized:
            return candidate
    return ""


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
        if provider_id == "cli-anything":
            return self._detect_cli_anything()
        return self._detect_ralph_loop()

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

    def _detect_ralph_loop(self) -> dict[str, Any]:
        result = self._base_result("ralph-loop")
        environment_root, environment_python, environment_executable, receipt_path = _ralph_environment_paths(
            self.context.codex_home,
            self.context.platform,
        )
        if _lexists(environment_root) or _lexists(receipt_path):
            required = (environment_python, environment_executable, receipt_path)
            if not all(path.is_file() for path in required):
                result.update(
                    {
                        "status": "identity-conflict",
                        "identity_status": "canonical-identity-mismatch",
                        "install_kind": "isolated-venv",
                    }
                )
                result["warnings"].append(f"partial Ralph Loop isolated environment: {environment_root}")
                return result
            try:
                receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, ValueError) as exc:
                result.update({"status": "identity-conflict", "identity_status": "canonical-identity-mismatch"})
                result["warnings"].append(f"invalid Ralph Loop receipt: {exc}")
                return result
            receipt_valid = (
                receipt.get("schema_version") == "1.0"
                and receipt.get("provider_id") == "ralph-loop"
                and receipt.get("distribution") == TRUSTED_RALPH_DISTRIBUTION
                and receipt.get("version") == TRUSTED_RALPH_VERSION
                and receipt.get("locked_wheel_closure_sha256") == _locked_wheel_closure_sha256()
                and receipt.get("upgrade_policy") == "never"
                and receipt.get("overwrite_policy") == "never"
                and Path(str(receipt.get("environment_root") or "")).resolve(strict=False)
                == environment_root.resolve(strict=False)
                and receipt.get("ralph_sha256") == _sha256_file(environment_executable)
            )
            if not receipt_valid:
                result.update({"status": "identity-conflict", "identity_status": "canonical-identity-mismatch"})
                result["warnings"].append(f"Ralph Loop receipt or executable digest mismatch: {receipt_path}")
                return result
            result.update(
                {
                    "status": "present",
                    "identity_status": "verified",
                    "installed_version": TRUSTED_RALPH_VERSION,
                    "version_status": "audited-equal",
                    "install_kind": "isolated-venv",
                    "evidence": [str(receipt_path), str(environment_executable), "metadata-and-live-hash-only"],
                }
            )
            return result

        pipx = self.context.executables.get("pipx")
        if pipx:
            observed = self._run([pipx, "list", "--json"])
            if observed.returncode != 0:
                result.update({"status": "provider-query-failed", "identity_status": "unverified-query-failure"})
                result["warnings"].append("pipx list failed; parallel Ralph installation is blocked")
                return result
            try:
                payload = json.loads(observed.stdout)
                record = ((payload.get("venvs") or {}).get("ralph-loop") or {}).get("metadata", {}).get("main_package", {})
                if record:
                    apps = {str(item).lower().removesuffix(".exe") for item in record.get("apps") or []}
                    if (
                        record.get("package") == TRUSTED_RALPH_DISTRIBUTION
                        and record.get("package_or_url") == TRUSTED_RALPH_DISTRIBUTION
                        and "ralph" in apps
                    ):
                        version = str(record.get("package_version") or "")
                        app_path = _pipx_app_path(record)
                        if not app_path:
                            result.update({"status": "identity-conflict", "identity_status": "present-unverified"})
                            result["warnings"].append("pipx Ralph Loop metadata has no bounded canonical app path")
                            return result
                        result.update(
                            {
                                "status": "present",
                                "identity_status": "verified",
                                "installed_version": version,
                                "version_status": _version_status(version, str(self.providers["ralph-loop"]["audited_version"])),
                                "install_kind": "pipx",
                                "evidence": ["pipx-metadata:ralph-loop", app_path, "metadata-only-no-provider-execution"],
                            }
                        )
                        return result
                    result.update({"status": "identity-conflict", "identity_status": "canonical-identity-mismatch"})
                    result["warnings"].append("pipx environment named ralph-loop has non-canonical metadata")
                    return result
            except (AttributeError, TypeError, ValueError) as exc:
                result.update({"status": "provider-query-failed", "identity_status": "unverified-query-failure"})
                result["warnings"].append(f"cannot parse pipx metadata: {exc}")
                return result

        version = self.context.distribution_versions.get(TRUSTED_RALPH_DISTRIBUTION, "")
        entry_points = {item.lower() for item in self.context.distribution_entry_points.get(TRUSTED_RALPH_DISTRIBUTION, [])}
        if version and "ralph" in entry_points:
            command = self.context.command_paths.get("ralph", "")
            if not command:
                result.update({"status": "identity-conflict", "identity_status": "present-unverified"})
                result["warnings"].append("Python Ralph Loop distribution has no resolved console entry point")
                return result
            result.update(
                {
                    "status": "present",
                    "identity_status": "verified",
                    "installed_version": version,
                    "version_status": _version_status(version, str(self.providers["ralph-loop"]["audited_version"])),
                    "install_kind": "python-user",
                    "evidence": ["python-distribution:ralph-loop", command, "metadata-only-no-provider-execution"],
                }
            )
            return result
        collision = self.context.command_paths.get("ralph")
        if collision:
            result["identity_status"] = "command-name-collision"
            result["warnings"].append(f"ralph command exists but canonical ralph-loop metadata is absent: {collision}")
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
        else:
            version = str(self.providers[provider_id]["source"]["version"])
            base = Path(staging_root or tempfile.gettempdir()).resolve(strict=False)
            wheel_directory = base / f"ralph-loop-{version}"
            python = self.context.executables.get("python") or sys.executable
            expected_wheels = list(TRUSTED_RALPH_WHEELS)
            downloads = [
                [
                    python,
                    "-m",
                    "pip",
                    "--isolated",
                    "download",
                    "--no-deps",
                    "--only-binary=:all:",
                    "--no-cache-dir",
                    "--index-url",
                    "https://pypi.org/simple",
                    "--dest",
                    str(wheel_directory),
                    f"{wheel['distribution']}=={wheel['version']}",
                ]
                for wheel in expected_wheels
            ]
            environment_root, environment_python, environment_executable, receipt_path = _ralph_environment_paths(
                self.context.codex_home,
                self.context.platform,
            )
            create_environment = [python, "-m", "venv", str(environment_root)]
            install = [
                str(environment_python),
                "-m",
                "pip",
                "--isolated",
                "install",
                "--no-index",
                "--no-deps",
                *(f"{LOCKED_WHEEL_TOKEN_PREFIX}{wheel['filename']}" for wheel in expected_wheels),
            ]
            import_smoke = [str(environment_python), "-I", "-c", RALPH_SMOKE_CODE]
            version_smoke = [str(environment_executable), "--version"]
            commands = [*downloads, create_environment, install, import_smoke, version_smoke]
            metadata = {
                "staging_root": str(base),
                "wheel_directory": str(wheel_directory),
                "expected_wheels": expected_wheels,
                "download_command_count": len(downloads),
                "environment_root": str(environment_root),
                "environment_python": str(environment_python),
                "environment_executable": str(environment_executable),
                "receipt_path": str(receipt_path),
                "locked_wheel_closure_sha256": _locked_wheel_closure_sha256(),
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
        commands = plan["commands"]
        staging_anchor = (
            Path(str(plan.get("checkout") or "")).expanduser().absolute().parent
            if provider_id == "cli-anything"
            else Path(str(plan.get("wheel_directory") or "")).expanduser().absolute().parent
        )
        staging_root_value = str(plan.get("staging_root") or "")
        staging_root = Path(staging_root_value).expanduser().absolute() if staging_root_value else staging_anchor
        cli_target: Path | None = None
        cli_checkout: Path | None = None
        cli_installer: Path | None = None
        cli_installer_relative = ""
        cli_private_home: Path | None = None
        cli_staged_target: Path | None = None
        ralph_environment_root: Path | None = None
        ralph_private_root: Path | None = None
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
        if provider_id == "ralph-loop":
            ralph_environment_root = Path(str(plan.get("environment_root") or "")).resolve(strict=False)
            expected_root, _, _, _ = _ralph_environment_paths(self.context.codex_home, self.context.platform)
            if ralph_environment_root != expected_root.resolve(strict=False):
                return False, "Ralph Loop environment escaped the fixed Codex provider root"
            if _lexists(ralph_environment_root):
                return False, "Ralph Loop environment already exists; overwrite_policy=never"
            ralph_private_root = staging_root / f".wuyong-ralph-install-{uuid.uuid4().hex}"
            if _lexists(ralph_private_root):
                return False, "Ralph Loop private staging root already exists"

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
            if provider_id == "ralph-loop" and any(
                str(item).startswith(LOCKED_WHEEL_TOKEN_PREFIX) for item in command
            ):
                wheel_directory = Path(str(plan.get("wheel_directory") or "")).resolve(strict=False)
                expected_wheels = list(plan.get("expected_wheels") or [])
                expected_names = {str(item["filename"]) for item in expected_wheels}
                actual_names = {item.name for item in wheel_directory.glob("*.whl") if item.is_file()}
                if actual_names != expected_names:
                    return fail("Ralph Loop download did not produce the exact audited wheel closure")
                locked_paths: dict[str, Path] = {}
                for wheel in expected_wheels:
                    candidate = wheel_directory / str(wheel["filename"])
                    if candidate.is_symlink() or not candidate.is_file():
                        return fail(f"Ralph Loop audited wheel is missing or indirect: {candidate.name}")
                    resolved = candidate.resolve(strict=True)
                    if resolved.parent != wheel_directory:
                        return fail(f"Ralph Loop wheel escaped its staging directory: {candidate.name}")
                    if _sha256_file(resolved) != str(wheel["sha256"]):
                        return fail(f"Ralph Loop wheel SHA256 did not match the audited hash: {candidate.name}")
                    locked_paths[candidate.name] = resolved
                command = [
                    str(locked_paths[str(item)[len(LOCKED_WHEEL_TOKEN_PREFIX) :]])
                    if str(item).startswith(LOCKED_WHEEL_TOKEN_PREFIX)
                    else item
                    for item in command
                ]
            if provider_id == "ralph-loop" and ralph_environment_root is not None and ralph_private_root is not None:
                translated: list[str] = []
                root_text = str(ralph_environment_root)
                root_key = root_text.casefold() if self.context.platform == "windows" else root_text
                for item in command:
                    item_text = str(item)
                    item_key = item_text.casefold() if self.context.platform == "windows" else item_text
                    if item_key == root_key or item_key.startswith(root_key + os.sep):
                        suffix = item_text[len(root_text) :].lstrip("\\/")
                        translated.append(str(ralph_private_root / Path(suffix)) if suffix else str(ralph_private_root))
                    else:
                        translated.append(item_text)
                command = translated
            observed = self._run(command, env=env)
            if observed.returncode != 0:
                return fail(observed.stderr.strip() or observed.stdout.strip() or f"command failed: {command!r}")
            if provider_id == "ralph-loop" and index < int(plan.get("download_command_count") or 0):
                wheel = list(plan.get("expected_wheels") or [])[index]
                candidate = Path(plan["wheel_directory"]).resolve(strict=False) / str(wheel["filename"])
                if candidate.is_symlink() or not candidate.is_file():
                    return fail(f"Ralph Loop download did not produce audited wheel: {candidate.name}")
                if candidate.resolve(strict=True).parent != Path(plan["wheel_directory"]).resolve(strict=False):
                    return fail(f"Ralph Loop wheel escaped its staging directory: {candidate.name}")
                if _sha256_file(candidate) != str(wheel["sha256"]):
                    return fail(f"Ralph Loop wheel SHA256 did not match the audited hash: {candidate.name}")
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
        if provider_id == "ralph-loop":
            environment_root = Path(plan["environment_root"]).resolve(strict=False)
            if ralph_private_root is None:
                return fail("Ralph Loop private staging root is unavailable")
            environment_executable = ralph_private_root / Path(plan["environment_executable"]).resolve(strict=False).relative_to(environment_root)
            receipt_path = ralph_private_root / Path(plan["receipt_path"]).resolve(strict=False).relative_to(environment_root)
            if not environment_executable.is_file() or receipt_path.parent != ralph_private_root:
                return fail("Ralph Loop isolated environment did not materialize its audited executable")
            try:
                receipt = {
                    "schema_version": "1.0",
                    "provider_id": "ralph-loop",
                    "distribution": TRUSTED_RALPH_DISTRIBUTION,
                    "version": TRUSTED_RALPH_VERSION,
                    "environment_root": str(environment_root),
                    "locked_wheel_closure_sha256": _locked_wheel_closure_sha256(),
                    "ralph_sha256": _sha256_file(environment_executable),
                    "upgrade_policy": "never",
                    "overwrite_policy": "never",
                }
                _write_json_atomic(receipt_path, receipt)
                claim_target(
                    "ralph-loop",
                    target=environment_root,
                    expected_parent=(self.context.codex_home / "external-providers" / "ralph-loop"),
                    prepared_source=ralph_private_root,
                )
            except OSError as exc:
                return fail(f"Ralph Loop receipt write failed: {exc}")
        return True, ""

    def _verify_existing_ralph_runtime(self, detected: dict[str, Any]) -> tuple[bool, str]:
        """Run provider code only on the mutating/ensure route, never check/plan."""

        install_kind = str(detected.get("install_kind") or "")
        version = str(detected.get("installed_version") or "")
        probes: list[list[str]] = []
        if install_kind == "isolated-venv":
            _, environment_python, environment_executable, _ = _ralph_environment_paths(
                self.context.codex_home,
                self.context.platform,
            )
            probes = [
                [str(environment_python), "-I", "-c", RALPH_SMOKE_CODE],
                [str(environment_executable), "--version"],
            ]
        elif install_kind == "pipx":
            evidence = list(detected.get("evidence") or [])
            if len(evidence) < 2:
                return False, "pipx Ralph Loop observation has no bounded executable path"
            probes = [[str(evidence[1]), "--version"]]
        elif install_kind == "python-user":
            evidence = list(detected.get("evidence") or [])
            if len(evidence) < 2:
                return False, "Python Ralph Loop observation has no console entry point"
            python = self.context.executables.get("python") or sys.executable
            probes = [
                [python, "-I", "-c", RALPH_SMOKE_CODE],
                [str(evidence[1]), "--version"],
            ]
        else:
            return False, "Ralph Loop install kind has no fixed runtime smoke contract"
        outputs: list[str] = []
        for command in probes:
            observed = self._run(command)
            outputs.append(f"{observed.stdout}\n{observed.stderr}")
            if observed.returncode != 0:
                return False, "Ralph Loop failed its fixed ensure-route runtime smoke"
        if not outputs or version not in outputs[-1]:
            return False, "Ralph Loop runtime version output did not match detected metadata"
        detected["evidence"] = [
            *list(detected.get("evidence") or []),
            "ensure-route-runtime-smoke",
        ]
        return True, ""

def _local_python_distributions() -> tuple[dict[str, str], dict[str, list[str]]]:
    versions: dict[str, str] = {}
    entry_points: dict[str, list[str]] = {}
    try:
        distribution = importlib.metadata.distribution(TRUSTED_RALPH_DISTRIBUTION)
    except importlib.metadata.PackageNotFoundError:
        return versions, entry_points
    versions[TRUSTED_RALPH_DISTRIBUTION] = distribution.version
    entry_points[TRUSTED_RALPH_DISTRIBUTION] = [item.name for item in distribution.entry_points if item.group == "console_scripts"]
    return versions, entry_points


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
    versions, entry_points = _local_python_distributions()
    executables = {
        "git": shutil.which("git"),
        "pipx": shutil.which("pipx"),
        "python": sys.executable,
        "powershell": shutil.which("powershell") or shutil.which("pwsh"),
        "bash": shutil.which("bash"),
    }
    command_paths = {name: path for name in ("ralph",) if (path := shutil.which(name))}
    return BootstrapContext(
        codex_home=codex_home,
        home=home,
        platform=platform,
        scope=args.scope,
        executables=executables,
        command_paths=command_paths,
        distribution_versions=versions,
        distribution_entry_points=entry_points,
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
