#!/usr/bin/env python3
"""Detect and install missing external method providers without vendoring them.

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


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = ROOT / "external-projects" / "wuyong-external-capabilities.json"
TRUSTED_PROVIDER_IDS = ("superpowers", "cli-anything", "ralph-loop")
DEFAULT_PROVIDER_IDS = ("cli-anything", "ralph-loop")
TRUSTED_DOMAINS = {"github.com", "pypi.org", "clianything.cc", "developers.openai.com"}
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
TRUSTED_PLUGIN_ID = _PROVIDER_TRUST.TRUSTED_PLUGIN_ID
TRUSTED_SUPERPOWERS_REMOTE = _PROVIDER_TRUST.TRUSTED_SUPERPOWERS_REMOTE
TRUSTED_SUPERPOWERS_PLUGIN_VERSION = (
    _PROVIDER_TRUST.TRUSTED_SUPERPOWERS_PLUGIN_VERSION
)
TRUSTED_SUPERPOWERS_LEGACY_VERSION = (
    _PROVIDER_TRUST.TRUSTED_SUPERPOWERS_LEGACY_VERSION
)
TRUSTED_SUPERPOWERS_VERSION = _PROVIDER_TRUST.TRUSTED_SUPERPOWERS_VERSION
TRUSTED_SUPERPOWERS_COMMIT = _PROVIDER_TRUST.TRUSTED_SUPERPOWERS_COMMIT
TRUSTED_SUPERPOWERS_METHOD_SHA256 = _PROVIDER_TRUST.TRUSTED_SUPERPOWERS_METHOD_SHA256
TRUSTED_SUPERPOWERS_PLUGIN_METHOD_SHA256 = (
    _PROVIDER_TRUST.TRUSTED_SUPERPOWERS_PLUGIN_METHOD_SHA256
)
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
        self.codex_home = Path(self.codex_home).expanduser().resolve(strict=False)
        self.home = Path(self.home).expanduser().resolve(strict=False)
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
        expected_required = provider_id != "superpowers"
        if item.get("required") is not expected_required:
            problems.append(f"{provider_id}: required must be {expected_required!r}")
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
        if provider_id == "superpowers":
            if item.get("activation_policy") != "explicit-or-opt-in":
                problems.append("superpowers: activation_policy must be explicit-or-opt-in")
            if item.get("runtime_default") != "disabled-unless-explicitly-selected":
                problems.append("superpowers: runtime_default must disable implicit selection")
            if item.get("audited_versions") != {
                "codex-plugin": TRUSTED_SUPERPOWERS_PLUGIN_VERSION,
                "legacy-official-clone": TRUSTED_SUPERPOWERS_LEGACY_VERSION,
                "legacy-official-copy": TRUSTED_SUPERPOWERS_LEGACY_VERSION,
            } or "audited_version" in item:
                problems.append("superpowers: audited versions by install kind mismatch")
            if identity.get("plugin_id") != TRUSTED_PLUGIN_ID or source.get("plugin_id") != TRUSTED_PLUGIN_ID:
                problems.append("superpowers: canonical plugin id mismatch")
            if identity.get("legacy_git_remote") != TRUSTED_SUPERPOWERS_REMOTE:
                problems.append("superpowers: legacy remote mismatch")
            if identity.get("method_skill_sha256") != TRUSTED_SUPERPOWERS_METHOD_SHA256:
                problems.append("superpowers: audited method catalog mismatch")
            if identity.get("plugin_method_skill_sha256") != TRUSTED_SUPERPOWERS_PLUGIN_METHOD_SHA256:
                problems.append("superpowers: audited plugin method catalog mismatch")
            if source.get("git_url") != TRUSTED_SUPERPOWERS_REMOTE:
                problems.append("superpowers: fallback git URL mismatch")
            if not re.fullmatch(r"[0-9a-f]{40}", str(source.get("git_commit") or "")):
                problems.append("superpowers: fallback git_commit must be a full SHA-1")
            elif source.get("git_commit") != TRUSTED_SUPERPOWERS_COMMIT:
                problems.append("superpowers: audited git_commit mismatch")
        elif provider_id == "cli-anything":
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


def _remove_new_target(path: Path, *, expected_parent: Path) -> None:
    """Remove only a target whose fixed parent was validated before installation.

    Reparse points are removed as links/directories themselves and are never
    traversed.  Callers must additionally prove that the target did not exist
    before their own bounded installation/copy operation began.
    """

    unresolved = path.expanduser().absolute()
    parent = expected_parent.expanduser().absolute().resolve(strict=False)
    if unresolved.parent.resolve(strict=False) != parent:
        raise ValueError(f"refusing cleanup outside fixed provider parent: {unresolved}")
    if not _lexists(unresolved):
        return
    if _is_indirect(unresolved):
        if unresolved.is_dir():
            os.rmdir(unresolved)
        else:
            unresolved.unlink()
        return
    if unresolved.is_dir():
        shutil.rmtree(unresolved)
    else:
        unresolved.unlink()


def _read_json_object(path: Path, label: str) -> dict[str, Any]:
    if _is_indirect(path) or not path.is_file():
        raise ValueError(f"{label} is missing or indirect: {path}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise ValueError(f"invalid {label}: {exc}") from exc
    if not isinstance(payload, dict):
        raise ValueError(f"{label} must be a JSON object")
    return payload


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    """Write one provider receipt without leaving a misleading partial file."""

    temporary = path.with_suffix(path.suffix + ".tmp")
    try:
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8",
        )
        temporary.replace(path)
    finally:
        if _lexists(temporary):
            temporary.unlink()


def _write_json_atomic_new(path: Path, payload: dict[str, Any]) -> None:
    """Atomically create one complete JSON file without replacing a neighbor.

    The prepared temporary file and final hard link live in the same directory.
    Creating the final directory entry is therefore atomic and fails if another
    process has already registered the provider.  The temporary link is always
    removed; callers remain responsible for rolling back the newly-created
    final link when later verification fails.
    """

    parent = path.parent.expanduser().absolute()
    if _is_indirect(parent) or not parent.is_dir():
        raise ValueError(f"provider receipt parent is missing or indirect: {parent}")
    target = parent / path.name
    if _lexists(target):
        raise FileExistsError(f"provider receipt already exists; overwrite_policy=never: {target}")
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{target.name}.", suffix=".tmp", dir=str(parent)
    )
    temporary = Path(temporary_name)
    target_created = False
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.link(temporary, target)
        target_created = True
        temporary.unlink()
    except BaseException as exc:
        cleanup_errors: list[str] = []
        if target_created and _lexists(target):
            try:
                target.unlink()
            except OSError as cleanup_exc:
                cleanup_errors.append(f"new final receipt rollback failed: {cleanup_exc}")
        if _lexists(temporary):
            try:
                temporary.unlink()
            except OSError as cleanup_exc:
                cleanup_errors.append(f"temporary receipt cleanup failed: {cleanup_exc}")
        if cleanup_errors:
            raise OSError(f"{exc}; " + "; ".join(cleanup_errors)) from exc
        raise


@dataclass(frozen=True)
class _InstallTargetOwnership:
    provider_id: str
    target: Path
    expected_parent: Path
    nonce: str
    device: int
    inode: int

    @property
    def marker(self) -> Path:
        return self.target / INSTALL_TRANSACTION_MARKER


def _path_identity(path: Path) -> tuple[int, int]:
    observed = path.lstat()
    return int(observed.st_dev), int(observed.st_ino)


def _claim_install_target(
    provider_id: str,
    *,
    target: Path,
    expected_parent: Path,
) -> _InstallTargetOwnership:
    """Atomically claim an absent canonical directory for one transaction."""

    unresolved = target.expanduser().absolute()
    parent = expected_parent.expanduser().absolute().resolve(strict=False)
    if unresolved.parent.resolve(strict=False) != parent:
        raise ValueError(f"refusing install claim outside fixed provider parent: {unresolved}")
    parent.mkdir(parents=True, exist_ok=True)
    if _is_indirect(parent) or not parent.is_dir():
        raise ValueError(f"provider parent is missing or indirect: {parent}")
    try:
        unresolved.mkdir(mode=0o700)
    except FileExistsError as exc:
        raise FileExistsError(
            f"provider target appeared before atomic claim; overwrite_policy=never: {unresolved}"
        ) from exc
    nonce = uuid.uuid4().hex
    try:
        if _is_indirect(unresolved) or not unresolved.is_dir():
            raise ValueError(f"claimed provider target became indirect: {unresolved}")
        device, inode = _path_identity(unresolved)
        ownership = _InstallTargetOwnership(
            provider_id=provider_id,
            target=unresolved,
            expected_parent=parent,
            nonce=nonce,
            device=device,
            inode=inode,
        )
        _write_json_atomic_new(
            ownership.marker,
            {
                "schema_version": "1.0",
                "provider_id": provider_id,
                "target": str(unresolved),
                "transaction_nonce": nonce,
            },
        )
        if not _install_ownership_matches(ownership):
            raise ValueError("provider transaction ownership could not be revalidated")
        return ownership
    except BaseException as exc:
        # Only remove an empty directory here.  Without a durable nonce marker,
        # recursively deleting a concurrently populated target is never safe.
        removed_empty_claim = False
        try:
            unresolved.rmdir()
            removed_empty_claim = True
        except OSError:
            pass
        if not removed_empty_claim and _lexists(unresolved):
            raise ValueError(
                f"{exc}; ownership-unproven-preserved: {unresolved}"
            ) from exc
        raise


def _install_ownership_matches(ownership: _InstallTargetOwnership) -> bool:
    target = ownership.target
    if not _lexists(target) or _is_indirect(target) or not target.is_dir():
        return False
    try:
        if _path_identity(target) != (ownership.device, ownership.inode):
            return False
        marker = _read_json_object(ownership.marker, "provider transaction marker")
        if (
            marker.get("schema_version") != "1.0"
            or marker.get("provider_id") != ownership.provider_id
            or marker.get("target") != str(target)
            or marker.get("transaction_nonce") != ownership.nonce
        ):
            return False
        return _path_identity(target) == (ownership.device, ownership.inode)
    except (OSError, UnicodeError, ValueError):
        return False


class _ProviderInstallLease:
    """Cross-process advisory lease for cooperating Wuyong installers."""

    def __init__(self, codex_home: Path, provider_id: str, timeout_seconds: float):
        self.codex_home = codex_home.expanduser().absolute().resolve(strict=False)
        self.provider_id = provider_id
        self.timeout_seconds = max(0.05, float(timeout_seconds))
        self.descriptor: int | None = None

    @property
    def path(self) -> Path:
        return self.codex_home / INSTALL_LOCK_DIRECTORY / f"{self.provider_id}.lock"

    def acquire(self) -> "_ProviderInstallLease":
        lock_directory = self.path.parent
        lock_directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        if _is_indirect(lock_directory) or not lock_directory.is_dir():
            raise ValueError(f"provider install lock directory is indirect: {lock_directory}")
        if os.name != "nt":
            lock_directory_stat = lock_directory.lstat()
            if lock_directory_stat.st_uid != os.geteuid():
                raise ValueError(f"provider install lock directory owner mismatch: {lock_directory}")
            if stat.S_IMODE(lock_directory_stat.st_mode) & 0o022:
                raise ValueError(f"provider install lock directory is writable by others: {lock_directory}")
        flags = os.O_CREAT | os.O_RDWR
        flags |= getattr(os, "O_BINARY", 0)
        flags |= getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(self.path, flags, 0o600)
        try:
            if _is_indirect(self.path) or not stat.S_ISREG(os.fstat(descriptor).st_mode):
                raise ValueError(f"provider install lock is indirect or non-regular: {self.path}")
            if os.name != "nt":
                lock_stat = os.fstat(descriptor)
                if lock_stat.st_uid != os.geteuid() or stat.S_IMODE(lock_stat.st_mode) & 0o022:
                    raise ValueError(f"provider install lock ownership or mode mismatch: {self.path}")
            if os.fstat(descriptor).st_size == 0:
                os.write(descriptor, b"\0")
                os.fsync(descriptor)
            deadline = time.monotonic() + self.timeout_seconds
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
                    if exc.errno not in {errno.EACCES, errno.EAGAIN, errno.EDEADLK}:
                        raise
                    if time.monotonic() >= deadline:
                        raise TimeoutError(
                            f"timed out waiting for provider install lease: {self.provider_id}"
                        ) from exc
                    time.sleep(0.05)
            self.descriptor = descriptor
            return self
        except BaseException:
            os.close(descriptor)
            raise

    def release(self) -> None:
        descriptor = self.descriptor
        self.descriptor = None
        if descriptor is None:
            return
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

    def __enter__(self) -> "_ProviderInstallLease":
        return self.acquire()

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        self.release()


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


def _superpowers_skill_path(root: Path, install_kind: str, method: str) -> Path:
    return _PROVIDER_TRUST.superpowers_skill_path(root, install_kind, method)


def _validate_superpowers_plugin(root_value: Any, *, codex_home: Path) -> dict[str, Any]:
    return _PROVIDER_TRUST.validate_superpowers_plugin(
        root_value,
        codex_home=codex_home,
        anchors=TRUSTED_SUPERPOWERS_PLUGIN_METHOD_SHA256,
    )


def _validate_superpowers_receipt(
    receipt_path: Path,
    *,
    expected_root: Path,
    install_kind: str,
) -> dict[str, Any]:
    return _PROVIDER_TRUST.validate_superpowers_receipt(
        receipt_path,
        expected_root=expected_root,
        install_kind=install_kind,
        anchors=TRUSTED_SUPERPOWERS_METHOD_SHA256,
    )


def _build_cli_provider_receipt(root: Path) -> dict[str, Any]:
    return _PROVIDER_TRUST.build_cli_provider_receipt(
        root,
        anchors=TRUSTED_CLI_SENTINEL_SHA256,
    )


def _build_superpowers_provider_receipt(root: Path, install_kind: str) -> dict[str, Any]:
    return _PROVIDER_TRUST.build_superpowers_provider_receipt(
        root,
        install_kind,
        anchors=TRUSTED_SUPERPOWERS_METHOD_SHA256,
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


def _safe_install_environment(context: BootstrapContext) -> dict[str, str]:
    # Never inherit proxy, package-index, SSH, cloud, browser, or credential
    # variables into third-party installers.  pip additionally runs in isolated
    # mode with an explicit official index.
    allowed = {
        "PATH",
        "PATHEXT",
        "SYSTEMROOT",
        "WINDIR",
        "COMSPEC",
        "TEMP",
        "TMP",
        "TMPDIR",
        "HOME",
        "USERPROFILE",
        "APPDATA",
        "LOCALAPPDATA",
        "PROGRAMDATA",
        "LANG",
        "LC_ALL",
        "SSL_CERT_FILE",
        "SSL_CERT_DIR",
    }
    env = {key: value for key, value in context.environment.items() if key.upper() in allowed}
    env.update(
        {
            "CODEX_HOME": str(context.codex_home),
            "CLI_HUB_NO_ANALYTICS": "1",
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_OPTIONAL_LOCKS": "0",
            "PIP_CONFIG_FILE": os.devnull,
            "PIP_DISABLE_PIP_VERSION_CHECK": "1",
            "PIP_NO_INPUT": "1",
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
        # POSIX retains the bounded clean-worktree and installer-hash checks,
        # but autonomous CLI adapter execution itself remains fail-closed.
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


class ExternalDependencyManager:
    def __init__(self, manifest: dict[str, Any], context: BootstrapContext):
        problems = validate_manifest(manifest)
        if problems:
            raise ValueError("invalid external provider manifest: " + "; ".join(problems))
        self.manifest = manifest
        self.context = context
        self.providers = {str(item["id"]): item for item in manifest["providers"]}
        # A successful installer is not committed until the following detect
        # pass validates the canonical receipt/identity.  Directory rollback
        # requires an atomic claim plus a nonce and directory identity; an
        # absent-before/present-after observation is never ownership evidence.
        self._pending_install_rollbacks: dict[str, dict[str, Any]] = {}
        self._last_install_rollback_status = ""
        self._last_install_rollback_error = ""

    def _claim_pending_path_install(
        self,
        provider_id: str,
        *,
        target: Path,
        expected_parent: Path,
    ) -> _InstallTargetOwnership:
        fixed_targets = {
            "cli-anything": (
                self.context.codex_home / "skills" / "cli-anything",
                self.context.codex_home / "skills",
            ),
            "superpowers": (
                self.context.codex_home / "skills" / "superpowers",
                self.context.codex_home / "skills",
            ),
            "ralph-loop": (
                _ralph_environment_paths(self.context.codex_home, self.context.platform)[0],
                self.context.codex_home / "external-providers" / "ralph-loop",
            ),
        }
        expected = fixed_targets.get(provider_id)
        if expected is None:
            raise ValueError(f"provider has no fixed path rollback contract: {provider_id}")
        canonical_target = target.expanduser().absolute().resolve(strict=False)
        canonical_parent = expected_parent.expanduser().absolute().resolve(strict=False)
        if (
            canonical_target != expected[0].expanduser().absolute().resolve(strict=False)
            or canonical_parent != expected[1].expanduser().absolute().resolve(strict=False)
        ):
            raise ValueError(f"refusing non-canonical install target for {provider_id}")
        ownership = _claim_install_target(
            provider_id,
            target=target,
            expected_parent=expected_parent,
        )
        self._pending_install_rollbacks[provider_id] = {
            "kind": "owned-path",
            "ownership": ownership,
        }
        return ownership

    def _record_pending_plugin_preservation(self, provider_id: str) -> None:
        if provider_id != "superpowers":
            raise ValueError(f"provider has no plugin preservation contract: {provider_id}")
        self._pending_install_rollbacks[provider_id] = {
            "kind": "codex-plugin-ownership-unproven",
            "plugin_id": TRUSTED_PLUGIN_ID,
        }

    def _rollback_pending_install(self, provider_id: str) -> tuple[str, str]:
        transaction = self._pending_install_rollbacks.pop(provider_id, None)
        if not isinstance(transaction, dict):
            return "not-recorded", "no exact newly-created footprint was recorded for rollback"
        kind = str(transaction.get("kind") or "")
        if kind == "owned-path":
            ownership = transaction.get("ownership")
            if not isinstance(ownership, _InstallTargetOwnership):
                return "failed", "provider rollback ownership record is invalid"
            if not _install_ownership_matches(ownership):
                return (
                    "ownership-unproven-preserved",
                    "provider target ownership changed or could not be proven; target was preserved",
                )
            try:
                _remove_new_target(
                    ownership.target,
                    expected_parent=ownership.expected_parent,
                )
            except (OSError, ValueError) as exc:
                return "failed", f"new provider footprint rollback failed: {exc}"
            return "completed", ""
        if (
            kind == "codex-plugin-ownership-unproven"
            and transaction.get("plugin_id") == TRUSTED_PLUGIN_ID
        ):
            return (
                "ownership-unproven-preserved",
                "Codex plugin ownership cannot be attributed to this add call; plugin was preserved",
            )
        return "failed", "pending provider rollback transaction is invalid"

    def _finalize_pending_install(self, provider_id: str) -> tuple[bool, str]:
        transaction = self._pending_install_rollbacks.get(provider_id)
        if not isinstance(transaction, dict):
            return True, ""
        kind = str(transaction.get("kind") or "")
        if kind == "owned-path":
            ownership = transaction.get("ownership")
            if not isinstance(ownership, _InstallTargetOwnership):
                return False, "provider finalization ownership record is invalid"
            if not _install_ownership_matches(ownership):
                return False, "provider transaction ownership changed before finalization"
            try:
                ownership.marker.unlink()
            except OSError as exc:
                return False, f"provider transaction marker finalization failed: {exc}"
        elif kind != "codex-plugin-ownership-unproven":
            return False, "pending provider finalization transaction is invalid"
        self._pending_install_rollbacks.pop(provider_id, None)
        return True, ""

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
        if provider_id == "superpowers":
            return self._detect_superpowers(offline=offline)
        if provider_id == "cli-anything":
            return self._detect_cli_anything()
        return self._detect_ralph_loop()

    def _base_result(self, provider_id: str) -> dict[str, Any]:
        result = {
            "provider_id": provider_id,
            "status": "missing",
            "identity_status": "not-found",
            "installed_version": "",
            "version_status": "missing",
            "install_kind": "",
            "install_attempted": False,
            "warnings": [],
            "evidence": [],
            "plugin_available": False,
            "plugin_policy_status": "unknown",
            "plugin_query_status": "not-run",
            "provider_observation_receipt_path": "",
            "provider_observation_receipt_sha256": "",
        }
        if provider_id == "cli-anything":
            result.update({"provider_receipt_path": "", "provider_receipt_sha256": ""})
        if provider_id == "superpowers":
            result.update(
                {
                    "provider_root": "",
                    "registration_required": False,
                    "registration_attempted": False,
                    "registration_status": "not-required",
                }
            )
        return result

    def _verify_superpowers_clone(self, clone_root: Path) -> str:
        try:
            root = _PROVIDER_TRUST.assert_no_path_indirection(
                clone_root, "Superpowers official clone"
            ).resolve(strict=True)
        except (OSError, ValueError) as exc:
            return str(exc)
        if not root.is_dir():
            return "Superpowers official clone is not a directory"
        git = self.context.executables.get("git") or "git"
        remote = self._run([git, "-C", str(root), "remote", "get-url", "origin"])
        head = self._run([git, "-C", str(root), "rev-parse", "HEAD"])
        clean = self._run(
            [git, "-C", str(root), "status", "--porcelain", "--untracked-files=all"]
        )
        if remote.returncode != 0 or _normal_remote(remote.stdout) != _normal_remote(
            TRUSTED_SUPERPOWERS_REMOTE
        ):
            return "Superpowers clone origin did not match the audited official remote"
        if head.returncode != 0 or head.stdout.strip() != TRUSTED_SUPERPOWERS_COMMIT:
            return "Superpowers clone HEAD did not match the audited commit"
        if clean.returncode != 0 or clean.stdout.strip():
            return "Superpowers clone is not a clean audited worktree"
        return ""

    def _register_compatible_superpowers_clone(
        self, detected: dict[str, Any]
    ) -> tuple[Path | None, str, str]:
        """Register one already-compatible official clone without changing it."""

        if (
            detected.get("status") != "present-compatible"
            or detected.get("identity_status") != "verified-compatible-unregistered"
            or detected.get("install_kind") != "legacy-official-clone"
            or detected.get("registration_required") is not True
        ):
            return None, "Superpowers registration input is not a compatible unregistered clone", "not-recorded"
        clone_root = Path(str(detected.get("provider_root") or "")).expanduser().absolute()
        allowed_roots = {
            candidate.expanduser().absolute().resolve(strict=False)
            for candidate in (
                self.context.codex_home / "superpowers",
                self.context.home / ".codex" / "superpowers",
            )
        }
        if clone_root.resolve(strict=False) not in allowed_roots:
            return None, "Superpowers registration root is not a fixed legacy clone candidate", "not-recorded"
        receipt_path = clone_root.parent / f".{clone_root.name}.wuyong-provider.json"
        if _lexists(receipt_path):
            return None, "Superpowers registration receipt already exists; overwrite_policy=never", "not-recorded"
        verification_error = self._verify_superpowers_clone(clone_root)
        if verification_error:
            return None, verification_error, "not-recorded"
        try:
            receipt = _build_superpowers_provider_receipt(
                clone_root, "legacy-official-clone"
            )
            _write_json_atomic_new(receipt_path, receipt)
        except (OSError, UnicodeError, ValueError) as exc:
            return None, f"Superpowers compatible clone registration failed: {exc}", "not-recorded"
        try:
            _validate_superpowers_receipt(
                receipt_path,
                expected_root=clone_root,
                install_kind="legacy-official-clone",
            )
        except (OSError, UnicodeError, ValueError) as exc:
            try:
                _remove_new_target(receipt_path, expected_parent=clone_root.parent)
            except (OSError, ValueError) as rollback_exc:
                return (
                    None,
                    f"Superpowers registration validation failed: {exc}; sidecar rollback failed: {rollback_exc}",
                    "failed",
                )
            return None, f"Superpowers registration validation failed: {exc}", "completed"
        return receipt_path, "", "not-required"

    def _detect_superpowers(self, *, offline: bool = False) -> dict[str, Any]:
        result = self._base_result("superpowers")
        copied_root = self.context.codex_home / "skills" / "superpowers"
        if _lexists(copied_root):
            receipt_path = copied_root / ".wuyong-provider.json"
            try:
                observation = _validate_superpowers_receipt(
                    receipt_path,
                    expected_root=copied_root,
                    install_kind="legacy-official-copy",
                )
            except (OSError, UnicodeError, ValueError) as exc:
                result.update(
                    {
                        "status": "identity-conflict",
                        "identity_status": "canonical-identity-mismatch",
                        "install_kind": "legacy-official-copy",
                    }
                )
                result["warnings"].append(f"unverified Superpowers target-root footprint: {exc}")
                return result
            result.update(
                {
                    "status": "present",
                    "identity_status": "verified",
                    "installed_version": TRUSTED_SUPERPOWERS_LEGACY_VERSION,
                    "version_status": "audited-equal",
                    "install_kind": "legacy-official-copy",
                    "evidence": [
                        str(_superpowers_skill_path(copied_root, "legacy-official-copy", method))
                        for method in TRUSTED_SUPERPOWERS_METHOD_SHA256
                    ] + [str(observation["receipt_path"])],
                    "provider_observation_receipt_path": str(observation["receipt_path"]),
                    "provider_observation_receipt_sha256": observation["receipt_sha256"],
                }
            )
            return result

        clone_candidates = [
            self.context.codex_home / "superpowers",
            self.context.home / ".codex" / "superpowers",
        ]
        checked: set[Path] = set()
        for clone_root in clone_candidates:
            root_key = clone_root.resolve(strict=False)
            if root_key in checked:
                continue
            checked.add(root_key)
            if not _lexists(clone_root):
                continue
            # The observation receipt stays beside the clone so that the
            # audited Git worktree itself can remain byte-for-byte clean.
            receipt_path = clone_root.parent / f".{clone_root.name}.wuyong-provider.json"
            if _lexists(receipt_path):
                try:
                    observation = _validate_superpowers_receipt(
                        receipt_path,
                        expected_root=clone_root,
                        install_kind="legacy-official-clone",
                    )
                except (OSError, UnicodeError, ValueError) as exc:
                    result.update(
                        {
                            "status": "identity-conflict",
                            "identity_status": "present-unverified",
                            "install_kind": "legacy-official-clone",
                            "provider_root": str(clone_root.resolve(strict=False)),
                        }
                    )
                    result["warnings"].append(f"unverified Superpowers clone footprint: {exc}")
                    return result
            else:
                verification_error = self._verify_superpowers_clone(clone_root)
                if verification_error:
                    result.update(
                        {
                            "status": "identity-conflict",
                            "identity_status": "canonical-identity-mismatch",
                            "install_kind": "legacy-official-clone",
                            "provider_root": str(clone_root.resolve(strict=False)),
                        }
                    )
                    result["warnings"].append(verification_error)
                    return result
                try:
                    observation_receipt = _build_superpowers_provider_receipt(
                        clone_root, "legacy-official-clone"
                    )
                except (OSError, UnicodeError, ValueError) as exc:
                    result.update(
                        {
                            "status": "identity-conflict",
                            "identity_status": "present-unverified",
                            "install_kind": "legacy-official-clone",
                            "provider_root": str(clone_root.resolve(strict=False)),
                        }
                    )
                    result["warnings"].append(
                        f"Superpowers clone method catalog validation failed: {exc}"
                    )
                    return result
                result.update(
                    {
                        "status": "present-compatible",
                        "identity_status": "verified-compatible-unregistered",
                        "installed_version": TRUSTED_SUPERPOWERS_LEGACY_VERSION,
                        "version_status": "audited-equal",
                        "install_kind": "legacy-official-clone",
                        "provider_root": str(clone_root.resolve(strict=False)),
                        "registration_required": True,
                        "registration_status": "required",
                        "evidence": [
                            str(clone_root.resolve(strict=False)),
                            "git-clean-worktree",
                            "audited-method-catalog",
                            "registration-sidecar-missing",
                        ],
                        "provider_observation": observation_receipt,
                    }
                )
                return result
            verification_error = self._verify_superpowers_clone(clone_root)
            if verification_error:
                result.update(
                    {
                        "status": "identity-conflict",
                        "identity_status": "canonical-identity-mismatch",
                        "install_kind": "legacy-official-clone",
                        "provider_root": str(clone_root.resolve(strict=False)),
                    }
                )
                result["warnings"].append(verification_error)
                return result
            result.update(
                {
                    "status": "present",
                    "identity_status": "verified",
                    "installed_version": TRUSTED_SUPERPOWERS_LEGACY_VERSION,
                    "version_status": "audited-equal",
                    "install_kind": "legacy-official-clone",
                    "provider_root": str(clone_root.resolve(strict=False)),
                    "evidence": [str(clone_root), "git-clean-worktree", str(observation["receipt_path"])],
                    "provider_observation_receipt_path": str(observation["receipt_path"]),
                    "provider_observation_receipt_sha256": observation["receipt_sha256"],
                }
            )
            return result

        legacy_link = self.context.home / ".agents" / "skills" / "superpowers"
        if _lexists(legacy_link):
            result.update(
                {
                    "status": "identity-conflict",
                    "identity_status": "present-unverified",
                    "install_kind": "legacy-skill-footprint",
                }
            )
            result["warnings"].append(f"unverified Superpowers skill footprint: {legacy_link}")
            return result

        if offline:
            plugin_root = (
                self.context.codex_home
                / ".tmp"
                / "plugins"
                / "plugins"
                / "superpowers"
            )
            if _lexists(plugin_root):
                try:
                    observation = _validate_superpowers_plugin(
                        plugin_root,
                        codex_home=self.context.codex_home,
                    )
                except (OSError, UnicodeError, ValueError) as exc:
                    result.update(
                        {
                            "status": "identity-conflict",
                            "identity_status": "present-unverified",
                            "install_kind": "codex-plugin",
                            "plugin_query_status": "offline-local-only",
                        }
                    )
                    result["warnings"].append(
                        f"unverified offline Codex plugin observation: {exc}"
                    )
                    return result
                result.update(
                    {
                        "status": "present",
                        "identity_status": "verified",
                        "installed_version": TRUSTED_SUPERPOWERS_PLUGIN_VERSION,
                        "version_status": "audited-equal",
                        "install_kind": "codex-plugin",
                        "plugin_query_status": "offline-local-only",
                        "evidence": [
                            "fixed-local-plugin-root",
                            str(observation["root"]),
                            str(observation["receipt_path"]),
                        ],
                        "provider_observation_receipt_path": str(
                            observation["receipt_path"]
                        ),
                        "provider_observation_receipt_sha256": observation[
                            "receipt_sha256"
                        ],
                        "provider_observation": observation["observation"],
                    }
                )
                return result
            result["plugin_query_status"] = "offline-local-only"
            result["warnings"].append(
                "offline mode skipped Codex marketplace discovery"
            )
            return result

        query_failure = ""
        codex = self.context.executables.get("codex")
        if codex:
            command = [codex, "plugin", "list", "--available", "--json"]
            observed = self._run(command)
            if observed.returncode == 0:
                result["plugin_query_status"] = "available-list-read"
                try:
                    payload = json.loads(observed.stdout)
                    entries = list(payload.get("installed") or []) + list(payload.get("available") or [])
                    for item in entries:
                        if not isinstance(item, dict) or item.get("pluginId") != TRUSTED_PLUGIN_ID:
                            continue
                        install_policy = str(item.get("installPolicy") or "UNKNOWN")
                        result["plugin_policy_status"] = install_policy
                        result["plugin_available"] = install_policy == "AVAILABLE"
                        if item.get("installed") is True or item in list(payload.get("installed") or []):
                            source = item.get("source") if isinstance(item.get("source"), dict) else {}
                            try:
                                if str(item.get("version") or "") != TRUSTED_SUPERPOWERS_PLUGIN_VERSION:
                                    raise ValueError("Superpowers plugin list version is not the audited version")
                                observation = _validate_superpowers_plugin(
                                    source.get("path"),
                                    codex_home=self.context.codex_home,
                                )
                            except (OSError, UnicodeError, ValueError) as exc:
                                result.update(
                                    {
                                        "status": "identity-conflict",
                                        "identity_status": "present-unverified",
                                        "installed_version": str(item.get("version") or ""),
                                        "version_status": _version_status(
                                            str(item.get("version") or ""),
                                            TRUSTED_SUPERPOWERS_PLUGIN_VERSION,
                                        ),
                                        "install_kind": "codex-plugin",
                                        "evidence": ["codex-plugin-list-metadata-only"],
                                    }
                                )
                                result["warnings"].append(f"unverified Codex plugin live observation: {exc}")
                                return result
                            result.update(
                                {
                                    "status": "present",
                                    "identity_status": "verified",
                                    "installed_version": str(item.get("version") or ""),
                                    "version_status": _version_status(
                                        str(item.get("version") or ""),
                                        TRUSTED_SUPERPOWERS_PLUGIN_VERSION,
                                    ),
                                    "install_kind": "codex-plugin",
                                    "evidence": [
                                        "codex-plugin-list-source.path",
                                        str(observation["root"]),
                                        str(observation["receipt_path"]),
                                    ],
                                    "provider_observation_receipt_path": str(observation["receipt_path"]),
                                    "provider_observation_receipt_sha256": observation["receipt_sha256"],
                                    "provider_observation": observation["observation"],
                                }
                            )
                            return result
                        if install_policy != "AVAILABLE":
                            result["status"] = "policy-blocked"
                            result["identity_status"] = "policy-restricted"
                            result["warnings"].append(
                                f"Codex plugin policy does not allow {TRUSTED_PLUGIN_ID}: {install_policy}"
                            )
                            return result
                    result["plugin_query_status"] = (
                        "marketplace-available"
                        if result["plugin_available"]
                        else "marketplace-missing"
                    )
                except (TypeError, ValueError) as exc:
                    result["plugin_query_status"] = "query-failed"
                    query_failure = f"cannot parse Codex plugin list: {exc}"
                    result["warnings"].append(query_failure)
            else:
                error_text = (observed.stderr or observed.stdout).lower()
                if "unknown command" in error_text or "unrecognized" in error_text:
                    result["plugin_query_status"] = "plugin-cli-unsupported"
                    result["warnings"].append(
                        "Codex plugin command is unsupported; checking official legacy install"
                    )
                elif "codextool shim has no active profile" in error_text:
                    result["plugin_query_status"] = "host-profile-unavailable"
                    result["warnings"].append(
                        "Codex host profile is unavailable; checking the pinned official legacy install"
                    )
                else:
                    result["plugin_query_status"] = "query-failed"
                    query_failure = "Codex plugin list failed; new legacy installation is blocked"
                    result["warnings"].append(query_failure)
        else:
            result["plugin_query_status"] = "codex-cli-missing"

        if query_failure:
            result["status"] = "provider-query-failed"
            result["identity_status"] = "unverified-query-failure"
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
        install_kind: str | None = None,
        staging_root: Path | None = None,
    ) -> dict[str, Any]:
        if provider_id not in self.providers:
            raise ValueError(f"unknown provider: {provider_id}")
        commands: list[list[str]]
        metadata: dict[str, Any] = {}
        if provider_id == "superpowers":
            if install_kind == "legacy-official-copy":
                source = self.providers[provider_id]["source"]
                base = Path(staging_root or tempfile.gettempdir()).resolve(strict=False)
                checkout = base / f"superpowers-{str(source['git_commit'])[:12]}"
                git = self.context.executables.get("git") or "git"
                commands = [
                    [git, "clone", "--no-checkout", str(source["git_url"]), str(checkout)],
                    [git, "-C", str(checkout), "checkout", "--detach", str(source["git_commit"])],
                ]
                metadata = {
                    "checkout": str(checkout),
                    "expected_commit": str(source["git_commit"]),
                    "target": str(self.context.codex_home / "skills" / "superpowers"),
                    "install_kind": "legacy-official-copy",
                }
            else:
                codex = self.context.executables.get("codex") or "codex"
                commands = [[codex, "plugin", "add", TRUSTED_PLUGIN_ID, "--json"]]
        elif provider_id == "cli-anything":
            source = self.providers[provider_id]["source"]
            base = Path(staging_root or tempfile.gettempdir()).resolve(strict=False)
            checkout = base / f"cli-anything-{source['git_ref']}"
            git = self.context.executables.get("git") or "git"
            clone = [git, "clone", "--depth", "1", "--branch", str(source["git_ref"]), str(source["git_url"]), str(checkout)]
            if self.context.platform == "windows":
                powershell = self.context.executables.get("powershell") or "powershell"
                install = [
                    powershell,
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(checkout / "codex-skill" / "scripts" / "install.ps1"),
                ]
            else:
                bash = self.context.executables.get("bash") or "bash"
                install = [bash, str(checkout / "codex-skill" / "scripts" / "install.sh")]
            commands = [clone, install]
            metadata = {"checkout": str(checkout), "expected_commit": str(source["git_commit"])}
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

    def _execute_plan(self, provider_id: str, plan: dict[str, Any]) -> tuple[bool, str]:
        self._pending_install_rollbacks.pop(provider_id, None)
        self._last_install_rollback_status = ""
        self._last_install_rollback_error = ""
        commands = plan["commands"]
        env = _safe_install_environment(self.context)
        cli_target: Path | None = None
        cli_checkout: Path | None = None
        cli_installer: Path | None = None
        cli_installer_relative = ""
        cli_private_home: Path | None = None
        cli_staged_target: Path | None = None
        superpowers_target: Path | None = None
        ralph_environment_root: Path | None = None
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
            git = self.context.executables.get("git") or "git"
            expected_clone = [
                git,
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
            if self.context.platform == "windows":
                powershell = self.context.executables.get("powershell") or "powershell"
                expected_install = [
                    powershell,
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(cli_installer),
                ]
            else:
                bash = self.context.executables.get("bash") or "bash"
                expected_install = [bash, str(cli_installer)]
            if commands != [expected_clone, expected_install]:
                return False, "CLI-Anything plan contains a non-canonical command"
        if provider_id == "superpowers" and plan.get("install_kind") == "legacy-official-copy":
            superpowers_target = Path(str(plan.get("target") or "")).absolute()
            expected_target = (self.context.codex_home / "skills" / "superpowers").absolute()
            if superpowers_target.resolve(strict=False) != expected_target.resolve(strict=False):
                return False, "Superpowers target escaped the fixed Codex skill root"
            if _lexists(superpowers_target):
                return False, "Superpowers target already exists; overwrite_policy=never"
        elif provider_id == "superpowers":
            codex = self.context.executables.get("codex") or "codex"
            expected_plugin_install = [
                [codex, "plugin", "add", TRUSTED_PLUGIN_ID, "--json"]
            ]
            if commands != expected_plugin_install:
                return False, "Superpowers plugin plan contains a non-canonical command"
        if provider_id == "ralph-loop":
            ralph_environment_root = Path(str(plan.get("environment_root") or "")).resolve(strict=False)
            expected_root, _, _, _ = _ralph_environment_paths(self.context.codex_home, self.context.platform)
            if ralph_environment_root != expected_root.resolve(strict=False):
                return False, "Ralph Loop environment escaped the fixed Codex provider root"
            if _lexists(ralph_environment_root):
                return False, "Ralph Loop environment already exists; overwrite_policy=never"

        def fail(message: str) -> tuple[bool, str]:
            rollback_status, rollback_error = self._rollback_pending_install(provider_id)
            self._last_install_rollback_status = rollback_status
            self._last_install_rollback_error = rollback_error
            if rollback_status not in {"not-recorded", "completed"}:
                message = f"{message}; rollback_status={rollback_status}"
            if rollback_error and rollback_status != "not-recorded":
                message = f"{message}; {rollback_error}"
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
            git = self.context.executables.get("git") or "git"
            revision = self._run([git, "-C", str(checkout), "rev-parse", "HEAD"], env=env)
            if revision.returncode != 0 or revision.stdout.strip() != TRUSTED_CLI_COMMIT:
                return "CLI-Anything checkout commit did not match audited commit"
            clean = self._run(
                [git, "-C", str(checkout), "status", "--porcelain", "--untracked-files=all"],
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
            if provider_id == "cli-anything" and index == 1:
                if cli_checkout is None or cli_private_home is None:
                    return fail("CLI-Anything checkout or private install root is missing")
                try:
                    cli_private_home.mkdir(mode=0o700)
                    if _is_indirect(cli_private_home) or not cli_private_home.is_dir():
                        return fail("CLI-Anything private install root became indirect")
                    cli_env = dict(env)
                    cli_env["CODEX_HOME"] = str(cli_private_home)
                    with _pin_windows_checkout_tree(cli_checkout):
                        verification_error = verify_cli_checkout()
                        if verification_error:
                            return fail(verification_error)
                        observed = self._run(command, cwd=cli_checkout, env=cli_env)
                except (OSError, UnicodeError, ValueError) as exc:
                    return fail(f"CLI-Anything checkout pinning failed: {exc}")
            else:
                if (
                    provider_id == "superpowers"
                    and plan.get("install_kind") != "legacy-official-copy"
                    and index == 0
                ):
                    self._record_pending_plugin_preservation(provider_id)
                if (
                    provider_id == "ralph-loop"
                    and index == int(plan.get("download_command_count") or 0)
                    and ralph_environment_root is not None
                ):
                    try:
                        self._claim_pending_path_install(
                            "ralph-loop",
                            target=ralph_environment_root,
                            expected_parent=(
                                self.context.codex_home
                                / "external-providers"
                                / "ralph-loop"
                            ),
                        )
                    except (OSError, ValueError) as exc:
                        return fail(f"Ralph Loop atomic install claim failed: {exc}")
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
            if cli_staged_target is None or not cli_staged_target.is_dir():
                return fail("CLI-Anything installer did not materialize its private staged skill")
            try:
                # Validate the private installer result before publishing it.
                _build_cli_provider_receipt(cli_staged_target)
                self._claim_pending_path_install(
                    "cli-anything",
                    target=skill_root,
                    expected_parent=self.context.codex_home / "skills",
                )
                shutil.copytree(cli_staged_target, skill_root, dirs_exist_ok=True)
                receipt = _build_cli_provider_receipt(skill_root)
            except (OSError, UnicodeError, ValueError) as exc:
                return fail(str(exc))
            receipt_path = skill_root / ".wuyong-provider.json"
            try:
                _write_json_atomic(receipt_path, receipt)
            except OSError as exc:
                return fail(f"CLI-Anything receipt write failed: {exc}")
            try:
                validate_cli_provider_receipt(receipt_path, expected_root=skill_root)
            except (OSError, UnicodeError, ValueError) as exc:
                return fail(f"CLI-Anything canonical receipt validation failed: {exc}")
        if provider_id == "ralph-loop":
            environment_root = Path(plan["environment_root"]).resolve(strict=False)
            environment_executable = Path(plan["environment_executable"]).resolve(strict=False)
            receipt_path = Path(plan["receipt_path"]).resolve(strict=False)
            if not environment_executable.is_file() or receipt_path.parent != environment_root:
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
            except OSError as exc:
                return fail(f"Ralph Loop receipt write failed: {exc}")
        if provider_id == "superpowers" and plan.get("install_kind") == "legacy-official-copy":
            checkout = Path(plan["checkout"]).resolve(strict=False)
            target = Path(plan["target"]).resolve(strict=False)
            git = self.context.executables.get("git") or "git"
            revision = self._run([git, "-C", str(checkout), "rev-parse", "HEAD"], env=env)
            if revision.returncode != 0 or revision.stdout.strip() != plan["expected_commit"]:
                return fail("Superpowers checkout commit did not match audited commit")
            clean = self._run(
                [git, "-C", str(checkout), "status", "--porcelain", "--untracked-files=all"],
                env=env,
            )
            if clean.returncode != 0 or clean.stdout.strip():
                return fail("Superpowers checkout is not a clean audited worktree")
            try:
                _build_superpowers_provider_receipt(checkout, "legacy-official-clone")
            except (OSError, UnicodeError, ValueError) as exc:
                return fail(str(exc))
            source_skills = checkout / "skills"
            if _lexists(target):
                return fail("Superpowers target already exists; overwrite_policy=never")
            try:
                self._claim_pending_path_install(
                    "superpowers",
                    target=target,
                    expected_parent=self.context.codex_home / "skills",
                )
                shutil.copytree(source_skills, target, dirs_exist_ok=True)
            except (OSError, ValueError) as exc:
                return fail(str(exc))
            try:
                receipt = _build_superpowers_provider_receipt(target, "legacy-official-copy")
            except (OSError, UnicodeError, ValueError) as exc:
                return fail(str(exc))
            receipt_path = target / ".wuyong-provider.json"
            try:
                _write_json_atomic(receipt_path, receipt)
            except OSError as exc:
                return fail(f"Superpowers receipt write failed: {exc}")
            try:
                _validate_superpowers_receipt(
                    receipt_path,
                    expected_root=target,
                    install_kind="legacy-official-copy",
                )
            except (OSError, UnicodeError, ValueError) as exc:
                return fail(f"Superpowers canonical receipt validation failed: {exc}")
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

    def ensure(self, provider_ids: list[str] | None = None, *, offline: bool = False) -> dict[str, Any]:
        selected = provider_ids or list(DEFAULT_PROVIDER_IDS)
        unknown = [provider_id for provider_id in selected if provider_id not in self.providers]
        if unknown:
            raise ValueError(f"unknown provider: {unknown[0]}")
        leases: list[_ProviderInstallLease] = []
        try:
            for provider_id in sorted(set(selected)):
                lease = _ProviderInstallLease(
                    self.context.codex_home,
                    provider_id,
                    self.context.timeout_seconds,
                )
                lease.acquire()
                leases.append(lease)
        except (OSError, TimeoutError, ValueError) as exc:
            for lease in reversed(leases):
                lease.release()
            providers: list[dict[str, Any]] = []
            for provider_id in selected:
                result = self._base_result(provider_id)
                result.update(
                    {
                        "status": "install-lease-unavailable",
                        "install_attempted": False,
                        "error": str(exc),
                    }
                )
                providers.append(result)
            return {
                "status": "failed",
                "mode": "ensure",
                "providers": providers,
                "exit_code": 1,
                "upgrade_policy": "never",
            }
        try:
            return self._ensure_locked(selected, offline=offline)
        finally:
            for lease in reversed(leases):
                lease.release()

    def _ensure_locked(self, selected: list[str], *, offline: bool) -> dict[str, Any]:
        results: list[dict[str, Any]] = []
        failed = False
        for provider_id in selected:
            self._last_install_rollback_status = ""
            self._last_install_rollback_error = ""
            detected = self.detect(provider_id, offline=offline)
            if provider_id == "superpowers" and detected["status"] == "present-compatible":
                receipt_path, registration_error, registration_rollback = (
                    self._register_compatible_superpowers_clone(detected)
                )
                if receipt_path is None:
                    detected.update(
                        {
                            "status": "registration-failed",
                            "registration_attempted": True,
                            "registration_status": "failed",
                            "rollback_status": registration_rollback,
                            "error": registration_error,
                        }
                    )
                    results.append(detected)
                    failed = True
                    continue
                verified = self.detect(provider_id, offline=offline)
                if verified["status"] != "present" or verified.get("identity_status") != "verified":
                    try:
                        _remove_new_target(receipt_path, expected_parent=receipt_path.parent)
                        rollback_status = "completed"
                        rollback_error = ""
                    except (OSError, ValueError) as exc:
                        rollback_status = "failed"
                        rollback_error = f"; sidecar rollback failed: {exc}"
                    verified.update(
                        {
                            "status": "registration-verification-failed",
                            "install_attempted": False,
                            "registration_attempted": True,
                            "registration_status": "failed",
                            "rollback_status": rollback_status,
                            "error": "registered Superpowers clone failed post-registration verification"
                            + rollback_error,
                        }
                    )
                    results.append(verified)
                    failed = True
                    continue
                verified.update(
                    {
                        "install_attempted": False,
                        "registration_attempted": True,
                        "registration_status": "completed",
                    }
                )
                results.append(verified)
                continue
            if detected["status"] == "present":
                if provider_id == "ralph-loop":
                    runtime_ok, runtime_error = self._verify_existing_ralph_runtime(detected)
                    if not runtime_ok:
                        detected.update(
                            {
                                "status": "identity-conflict",
                                "identity_status": "runtime-smoke-failed",
                                "error": runtime_error,
                                "install_attempted": False,
                            }
                        )
                        results.append(detected)
                        failed = True
                        continue
                results.append(detected)
                continue
            if detected["status"] in {"identity-conflict", "policy-blocked", "provider-query-failed"}:
                detected["install_attempted"] = False
                results.append(detected)
                failed = True
                continue
            if offline:
                detected.update({"status": "missing-offline", "install_attempted": False})
                results.append(detected)
                failed = True
                continue
            if provider_id == "cli-anything":
                with tempfile.TemporaryDirectory(prefix="wuyong-cli-anything-") as temp_dir:
                    plan = self.plan_install(provider_id, staging_root=Path(temp_dir))
                    ok, error = self._execute_plan(provider_id, plan)
            elif provider_id == "ralph-loop":
                with tempfile.TemporaryDirectory(prefix="wuyong-ralph-loop-") as temp_dir:
                    plan = self.plan_install(provider_id, staging_root=Path(temp_dir))
                    ok, error = self._execute_plan(provider_id, plan)
            elif (
                provider_id == "superpowers"
                and not bool(detected.get("plugin_available"))
                and detected.get("plugin_query_status")
                in {
                    "plugin-cli-unsupported",
                    "marketplace-missing",
                    "codex-cli-missing",
                    "host-profile-unavailable",
                }
            ):
                with tempfile.TemporaryDirectory(prefix="wuyong-superpowers-") as temp_dir:
                    plan = self.plan_install(
                        provider_id,
                        install_kind="legacy-official-copy",
                        staging_root=Path(temp_dir),
                    )
                    ok, error = self._execute_plan(provider_id, plan)
            else:
                plan = self.plan_install(provider_id)
                ok, error = self._execute_plan(provider_id, plan)
            if not ok:
                detected.update({"status": "install-failed", "install_attempted": True, "error": error})
                if self._last_install_rollback_status not in {"", "not-recorded"}:
                    detected["rollback_status"] = self._last_install_rollback_status
                results.append(detected)
                failed = True
                continue
            if provider_id == "superpowers" and plan.get("install_kind") != "legacy-official-copy":
                # Codex does not expose a transaction identity that proves an
                # installed plugin belongs to this exact add call.  Preserve
                # the live plugin on verification failure instead of risking
                # removal of a concurrent install.
                self._record_pending_plugin_preservation(provider_id)
            detect_error = ""
            try:
                verified = self.detect(provider_id, offline=offline)
            except Exception as exc:  # validation must still trigger exact rollback
                verified = self._base_result(provider_id)
                verified.update(
                    {
                        "status": "identity-conflict",
                        "identity_status": "post-install-detect-error",
                    }
                )
                detect_error = f"post-install detect failed: {exc}"
            if verified["status"] != "present":
                rollback_status, rollback_error = self._rollback_pending_install(provider_id)
                error_parts = [
                    detect_error
                    or "provider remained missing or unverifiable after installer returned success"
                ]
                if rollback_error:
                    error_parts.append(rollback_error)
                verified.update(
                    {
                        "status": "post-install-verification-failed",
                        "install_attempted": True,
                        "rollback_status": rollback_status,
                        "error": "; ".join(error_parts),
                    }
                )
                results.append(verified)
                failed = True
                continue
            finalized, finalization_error = self._finalize_pending_install(provider_id)
            if not finalized:
                verified.update(
                    {
                        "status": "post-install-finalization-failed",
                        "install_attempted": True,
                        "error": finalization_error,
                    }
                )
                results.append(verified)
                failed = True
                continue
            verified["status"] = "installed"
            verified["install_attempted"] = True
            results.append(verified)
        return {
            "status": "failed" if failed else "ready",
            "mode": "ensure",
            "providers": results,
            "exit_code": 1 if failed else 0,
            "upgrade_policy": "never",
        }

    def run(
        self,
        *,
        mode: str = "ensure",
        provider_ids: list[str] | None = None,
        offline: bool = False,
    ) -> dict[str, Any]:
        if self.context.scope == "repo" and mode == "ensure":
            return {
                "status": "skipped-repo-scope",
                "mode": mode,
                "providers": [],
                "exit_code": 0,
                "reason": "repo scope cannot mutate user-level external providers",
            }
        selected = provider_ids or list(DEFAULT_PROVIDER_IDS)
        if mode == "ensure":
            return self.ensure(selected, offline=offline)
        detected = [self.detect(provider_id, offline=offline) for provider_id in selected]
        missing = [item for item in detected if item["status"] != "present"]
        if mode == "check":
            registration_only = bool(missing) and all(
                item["status"] == "present-compatible" for item in missing
            )
            return {
                "status": "registration-required" if registration_only else ("missing" if missing else "ready"),
                "mode": mode,
                "providers": detected,
                "exit_code": 2 if missing else 0,
            }
        if mode == "plan":
            blocked_statuses = {"identity-conflict", "policy-blocked", "provider-query-failed"}
            if any(item["status"] in blocked_statuses for item in missing):
                return {
                    "status": "blocked",
                    "mode": mode,
                    "providers": detected,
                    "plans": [],
                    "exit_code": 3,
                }
            plans: list[dict[str, Any]] = []
            for item in missing:
                if item["status"] == "present-compatible":
                    provider_root = Path(str(item.get("provider_root") or "")).resolve(strict=False)
                    plans.append(
                        {
                            "provider_id": "superpowers",
                            "action": "register-compatible-provider",
                            "install_kind": "legacy-official-clone",
                            "provider_root": str(provider_root),
                            "receipt_path": str(
                                provider_root.parent / f".{provider_root.name}.wuyong-provider.json"
                            ),
                            "commands": [],
                            "shell": False,
                            "upgrade": False,
                            "overwrite": False,
                        }
                    )
                    continue
                if item["status"] != "missing":
                    continue
                if (
                    item["provider_id"] == "superpowers"
                    and not bool(item.get("plugin_available"))
                    and item.get("plugin_query_status")
                    in {
                        "plugin-cli-unsupported",
                        "marketplace-missing",
                        "codex-cli-missing",
                        "host-profile-unavailable",
                    }
                ):
                    plans.append(self.plan_install("superpowers", install_kind="legacy-official-copy"))
                else:
                    plans.append(self.plan_install(item["provider_id"]))
            return {
                "status": "planned" if missing else "ready",
                "mode": mode,
                "providers": detected,
                "plans": plans,
                "exit_code": 0,
            }
        raise ValueError(f"unsupported mode: {mode}")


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
        "codex": shutil.which("codex"),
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


def main() -> int:
    args = build_parser().parse_args()
    if args.skip_external_dependencies:
        report = {"status": "skipped", "mode": "skip", "providers": [], "exit_code": 0}
    else:
        mode = "check" if args.check else "plan" if args.plan or args.dry_run else args.mode
        manifest = load_manifest(args.manifest)
        manager = ExternalDependencyManager(manifest, build_context(args))
        report = manager.run(mode=mode, provider_ids=args.provider, offline=args.offline)
    if args.format == "json":
        print(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2))
    else:
        print(f"external_dependencies_status={report['status']}")
        for item in report.get("providers", []):
            print(
                f"provider={item.get('provider_id')} status={item.get('status')} "
                f"identity={item.get('identity_status')} version={item.get('installed_version') or '-'}"
            )
    return int(report.get("exit_code", 1))


if __name__ == "__main__":
    raise SystemExit(main())
